"""
tests/test_suggest_dimensions_panel.py
======================================
Widget-tier tests for the "Suggest dimensions" panel.

Qt6 required, so the file carries the ``display`` marker and the
``require_qt()`` guard; the cloud python jobs deselect it and the
hardware runner runs it. The pipeline logic is tested without Qt in
tests/test_autodim_controller.py.

No test here runs the real auto-dim pipeline against a network: results
are synthesized and handed to the panel at its own contract boundary,
except the one end-to-end test that starts the worker on the repo's own
drawing and only asserts that a result comes back and the panel settles.
"""

from __future__ import annotations

import textwrap
import time
from pathlib import Path

import pytest

from ._qt import require_editor_qt, require_qt
from ._ui_window import closing

# Guards the submodules, not just the PyQt6 package: the C extensions are
# what dlopen the system Qt libraries, and a pip PyQt6 without libEGL
# imports at the top level and then fails right here. See tests/_qt.py.
require_qt()

from PyQt6.QtWidgets import QApplication                          # noqa: E402

from kenforma.drawing.autodim import format_autodim_output        # noqa: E402
from kenforma.drawing.autodim._rules import (                     # noqa: E402
    CatalogNote, DimensionIntent,
)
from kenforma.ui.autodim_controller import (                      # noqa: E402
    AutodimResult, blocks_from_run,
)
from kenforma.ui.suggest_dimensions_panel import (                # noqa: E402
    RERUN_DEBOUNCE_MS, RERUN_SETTING, SuggestDimensionsPanel,
)

#: Qt widgets only — no OpenGL context needed.

REPO_ROOT = Path(__file__).parent.parent


# ── Fixtures ──────────────────────────────────────────────────────────────────

def _intent(kind, refs, code):
    return DimensionIntent(
        kind=kind, feature_refs=refs, view_name='top', priority=1,
        suggested_pos=(0.0, 0.0), rationale='r', suggested_code=code,
    )


DIAMETRAL = _intent('diametral', ('Cut1.wall',), textwrap.dedent("""\
    d.annotate(DiametralDimension(
        circle = top.circle(part.named_face('Cut1.wall')),
    ))"""))

LINEAR = _intent('linear', ('Boss1.side_0', 'Boss1.side_2'), textwrap.dedent("""\
    d.annotate(LinearDimension(
        a = top.edge(part.named_face('Boss1.side_0')),
        b = top.edge(part.named_face('Boss1.side_2')),
    ))"""))

NOTE = CatalogNote(severity='info', message='side faces are not named',
                   feature_kind='linear')


class _Run:
    """A stand-in for AutodimRun, built with the real formatter so its
    text is exactly what the pipeline would have produced."""

    def __init__(self, intents, notes):
        self.intents = tuple(intents)
        self.notes = tuple(notes)
        self.classification = None
        self.errors = ()
        self.text = format_autodim_output(list(intents), list(notes),
                                          kendraw_path='bracket.kendraw')


def make_result(*, ok=True, warnings=(), error=''):
    run = _Run([DIAMETRAL, LINEAR], [NOTE])
    if not ok:
        return AutodimResult(ok=False, error=error or 'pipeline exploded',
                             warnings=tuple(warnings))
    return AutodimResult(
        ok=True, text=run.text.strip('\n'),
        blocks=tuple(blocks_from_run(run)),
        warnings=tuple(warnings),
    )


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolated_settings(qapp, tmp_path, monkeypatch):
    """Every panel in this file gets its own settings store.

    Autouse, and not optional. The panel *reads* settings for the API
    key and the rubric, which is harmless, but "Re-run after insert" is
    remembered, so building a panel and ticking that box writes to
    whatever store ``app_settings`` hands out — and
    ``kenforma.ui.settings.app_settings`` says in as many words that a
    test may not do that to a developer's machine.
    """
    from PyQt6.QtCore import QSettings
    import kenforma.ui.settings as settings_module

    store = QSettings(str(tmp_path / 'settings.ini'),
                      QSettings.Format.IniFormat)
    # Patched on ``kenforma.ui.settings`` rather than on the panel: the
    # panel imports the name inside ``__init__``, so it is resolved from
    # the settings module every time a panel is built.
    monkeypatch.setattr(settings_module, 'app_settings',
                        lambda *a, **k: store)
    return store


@pytest.fixture
def panel_factory(isolated_settings):
    """Builds panels that share one store, so "remembered" is testable."""
    built = []

    def make():
        p = SuggestDimensionsPanel()
        built.append(p)
        return p

    yield make
    for p in built:
        p.deleteLater()


@pytest.fixture
def panel(qapp):
    p = SuggestDimensionsPanel()
    yield p
    p.deleteLater()


@pytest.fixture
def drawing_panel(panel):
    panel.set_kendraw_path(REPO_ROOT / 'drawings' / 'bracket.kendraw')
    return panel


@pytest.fixture
def loaded(drawing_panel):
    drawing_panel._on_result(make_result())
    return drawing_panel


#: Seconds a worker may take before this file calls it **hung** rather
#: than slow. It is generous on purpose: it bounds being stuck, not the
#: work, and the work here is real OpenCASCADE face classification whose
#: wall-clock cost depends on what else the machine is doing.
HUNG_WORKER_SECONDS = 180.0

#: Seconds allowed for the worker's already-queued signals to be
#: delivered once the thread itself has ended. Microseconds of work, and
#: not machine-dependent — a second is three orders of magnitude of
#: headroom.
SIGNAL_DELIVERY_SECONDS = 1.0


def wait_ms(qapp, milliseconds: int) -> None:
    """Pump the event loop for ``milliseconds`` of wall clock.

    A fixed wait, and a safe one: what is being waited for here is a
    ``QTimer`` this file set, not work whose cost depends on the
    machine. That distinction is the whole of what
    ``docs/flake-register.md`` recorded against this file.
    """
    deadline = time.monotonic() + milliseconds / 1000.0
    while time.monotonic() < deadline:
        qapp.processEvents()


def settle(panel, qapp, *, timeout=HUNG_WORKER_SECONDS) -> None:
    """Wait for a started run to end, and for its signals to land.

    Two waits, bounding two different things, because conflating them is
    what made this file flaky (``docs/flake-register.md``). The old form
    was one ``QTimer.singleShot(60_000)`` around an event loop: a fixed
    wall-clock budget spent on real OCC work, which is a guess about the
    machine rather than a bound on anything, and it fired first whenever
    the suite was loaded enough.

    Here the *thread* is waited on directly, so a slow pipeline is never
    mistaken for a hung one; then the event loop is pumped only long
    enough to deliver the queued ``result_ready`` and ``finished``,
    which costs microseconds and does not vary with load.

    ``panel._worker`` going None is the signal that both have been
    delivered: ``_on_worker_finished`` clears it, and it runs after
    ``_on_result``.
    """
    worker = getattr(panel, '_worker', None)
    if worker is not None and hasattr(worker, 'wait'):
        assert worker.wait(int(timeout * 1000)), (
            f'the worker thread was still running after {timeout:.0f}s, '
            f'which is a hang rather than a slow machine')

    deadline = time.monotonic() + SIGNAL_DELIVERY_SECONDS
    while getattr(panel, '_worker', None) is not None \
            and time.monotonic() < deadline:
        qapp.processEvents()
    qapp.processEvents()


def _labels(panel):
    lw = panel._list
    return [lw.item(i).text() for i in range(lw.count())]


def _item_for(panel, label_fragment):
    lw = panel._list
    for i in range(lw.count()):
        if label_fragment in lw.item(i).text():
            return lw.item(i)
    raise AssertionError(f'no row matching {label_fragment!r} in {_labels(panel)}')


# ── Target document ───────────────────────────────────────────────────────────

class TestTargetDocument:

    def test_a_fresh_panel_has_no_target(self, panel):
        assert panel.kendraw_path is None
        assert not panel.can_run
        assert 'open a .kendraw' in panel._header.text()

    def test_a_kendraw_becomes_the_target(self, drawing_panel):
        assert drawing_panel.kendraw_path.name == 'bracket.kendraw'
        assert drawing_panel.can_run

    def test_a_kenforma_part_is_not_a_target(self, panel):
        panel.set_kendraw_path(REPO_ROOT / 'examples' / 'bracket.kenforma')
        assert panel.kendraw_path is None
        assert not panel.can_run

    def test_none_clears_the_target(self, drawing_panel):
        drawing_panel.set_kendraw_path(None)
        assert drawing_panel.kendraw_path is None

    def test_changing_document_drops_the_previous_suggestions(self, loaded):
        assert _labels(loaded)
        loaded.set_kendraw_path(REPO_ROOT / 'examples' / 'bracket.kenforma')
        assert _labels(loaded) == []
        assert loaded.result is None

    def test_setting_the_same_path_keeps_the_suggestions(self, loaded):
        loaded.set_kendraw_path(REPO_ROOT / 'drawings' / 'bracket.kendraw')
        assert loaded.result is not None

    def test_run_is_a_no_op_without_a_target(self, panel):
        started = []
        panel.run_started.connect(lambda: started.append(1))
        panel.run()
        assert started == []


# ── Listing a result ──────────────────────────────────────────────────────────

class TestResultListing:

    def test_every_block_is_listed(self, loaded):
        assert len(_labels(loaded)) == len(loaded.result.blocks)

    def test_dimension_rows_name_their_faces(self, loaded):
        assert 'diametral · Cut1.wall' in _labels(loaded)
        assert 'linear · Boss1.side_0 → Boss1.side_2' in _labels(loaded)

    def test_the_imports_row_is_listed(self, loaded):
        assert any(label.startswith('imports · ') for label in _labels(loaded))

    def test_notes_are_listed_too(self, loaded):
        assert any(label.startswith('note [info]') for label in _labels(loaded))

    def test_the_full_output_is_shown_read_only(self, loaded):
        assert loaded._text.isReadOnly()
        assert '# Auto-dim suggestions' in loaded._text.toPlainText()

    def test_the_header_summarises(self, loaded):
        assert '2 suggestions, 1 note' in loaded._header.text()

    def test_row_tooltips_carry_the_snippet(self, loaded):
        item = _item_for(loaded, 'diametral')
        assert 'DiametralDimension' in item.toolTip()

    def test_a_second_run_replaces_the_rows(self, loaded):
        before = len(_labels(loaded))
        loaded._on_result(make_result())
        assert len(_labels(loaded)) == before

    def test_clear_empties_the_panel(self, loaded):
        loaded.clear()
        assert _labels(loaded) == []
        assert loaded._text.toPlainText() == ''
        assert loaded.result is None


# ── Inserting ─────────────────────────────────────────────────────────────────

class TestInsert:

    def test_double_click_inserts_that_block(self, loaded):
        inserted = []
        loaded.insert_requested.connect(inserted.append)
        loaded._on_item_double_clicked(_item_for(loaded, 'diametral'))
        assert inserted and 'DiametralDimension' in inserted[0]
        assert 'LinearDimension' not in inserted[0]

    def test_inserted_text_ends_with_a_newline(self, loaded):
        inserted = []
        loaded.insert_requested.connect(inserted.append)
        loaded._on_item_double_clicked(_item_for(loaded, 'linear'))
        assert inserted[0].endswith('\n')

    def test_double_clicking_a_note_inserts_nothing(self, loaded):
        inserted = []
        messages = []
        loaded.insert_requested.connect(inserted.append)
        loaded.status_message.connect(messages.append)
        loaded._on_item_double_clicked(_item_for(loaded, 'note [info]'))
        assert inserted == []
        assert messages and 'not code' in messages[0]

    def test_insert_all_emits_every_insertable_block(self, loaded):
        inserted = []
        loaded.insert_requested.connect(inserted.append)
        loaded.insert_all()
        assert len(inserted) == 1
        for block in loaded.result.insertable_blocks:
            assert block.text in inserted[0]

    def test_insert_all_omits_notes_and_the_header(self, loaded):
        inserted = []
        loaded.insert_requested.connect(inserted.append)
        loaded.insert_all()
        assert 'side faces are not named' not in inserted[0]
        assert '# Auto-dim suggestions' not in inserted[0]

    def test_insert_all_output_parses_as_python(self, loaded):
        import ast
        inserted = []
        loaded.insert_requested.connect(inserted.append)
        loaded.insert_all()
        ast.parse(inserted[0])

    def test_insert_all_without_a_result_is_a_no_op(self, drawing_panel):
        inserted = []
        drawing_panel.insert_requested.connect(inserted.append)
        drawing_panel.insert_all()
        assert inserted == []

    def test_insert_all_status_names_the_natural_point(self, loaded):
        messages = []
        loaded.status_message.connect(messages.append)
        loaded.insert_all()
        assert messages and 'before d.export' in messages[0]
        assert 'cursor' not in messages[0]

    def test_selected_block_reflects_the_current_row(self, loaded):
        loaded._list.setCurrentItem(_item_for(loaded, 'diametral'))
        assert loaded.selected_block().kind == 'diametral'

    def test_selected_block_is_none_when_empty(self, drawing_panel):
        assert drawing_panel.selected_block() is None


class TestCopy:

    def test_copy_all_puts_the_whole_output_on_the_clipboard(self, loaded, qapp):
        loaded.copy_all()
        assert QApplication.clipboard().text() == loaded.result.text

    def test_copy_all_without_a_result_leaves_the_clipboard_alone(
            self, drawing_panel, qapp):
        QApplication.clipboard().setText('untouched')
        drawing_panel.copy_all()
        assert QApplication.clipboard().text() == 'untouched'


# ── Buttons ───────────────────────────────────────────────────────────────────

class TestButtonState:

    def test_run_is_disabled_without_a_drawing(self, panel):
        assert not panel._run_btn.isEnabled()

    def test_run_is_enabled_for_a_drawing(self, drawing_panel):
        assert drawing_panel._run_btn.isEnabled()

    def test_copy_and_insert_are_disabled_before_a_run(self, drawing_panel):
        assert not drawing_panel._copy_btn.isEnabled()
        assert not drawing_panel._insert_btn.isEnabled()

    def test_copy_and_insert_enable_after_a_result(self, loaded):
        loaded._on_worker_finished()          # what the thread's finish does
        assert loaded._copy_btn.isEnabled()
        assert loaded._insert_btn.isEnabled()

    def test_insert_all_does_not_promise_the_caret(self, loaded):
        """The backlog item: the button used to say 'at cursor'."""
        assert loaded._insert_btn.text() == 'Insert all'
        assert 'cursor' not in loaded._insert_btn.text().lower()
        assert 'd.export' in loaded._insert_btn.toolTip()


# ── Failures ──────────────────────────────────────────────────────────────────

class TestFailure:

    def test_a_failed_run_reports_to_the_error_channel(self, drawing_panel):
        errors = []
        drawing_panel.error_message.connect(errors.append)
        drawing_panel._on_result(make_result(ok=False, error='No module named OCC'))
        assert errors and 'No module named OCC' in errors[0]

    def test_a_failed_run_shows_the_message_instead_of_suggestions(
            self, drawing_panel):
        drawing_panel._on_result(make_result(ok=False, error='boom'))
        assert _labels(drawing_panel) == []
        assert drawing_panel._text.toPlainText() == 'boom'

    def test_a_failed_run_says_so_in_the_header(self, drawing_panel):
        drawing_panel._on_result(make_result(ok=False))
        assert 'failed' in drawing_panel._header.text()

    def test_a_failed_run_still_emits_run_finished(self, drawing_panel):
        seen = []
        drawing_panel.run_finished.connect(seen.append)
        drawing_panel._on_result(make_result(ok=False))
        assert len(seen) == 1


# ── Re-running after an insert ────────────────────────────────────────────────

class TestRerunAfterInsert:
    """The backlog item, and the trap in it.

    Inserting a suggestion changes the drawing, so the rest of the list
    is stale by one dimension. The trap is that ``run_autodim`` reads the
    ``.kendraw`` **off disk** and an insert only changes the editor's
    buffer — so a panel that re-ran itself would autodim the unchanged
    file and hand back the suggestion just inserted. The panel therefore
    *asks*; the window, which owns the document, saves and then runs.
    ``TestTheWindowSavesFirst`` is where that half is asserted.
    """

    def test_it_is_off_by_default(self, drawing_panel):
        """The pipeline takes seconds on a real part, so this is opt-in
        — the same call the editor's own Auto checkbox makes."""
        assert drawing_panel.rerun_after_insert is False

    def test_an_insert_with_it_off_asks_for_nothing(self, drawing_panel,
                                                    qapp):
        drawing_panel._on_result(make_result())
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        drawing_panel.insert_all()
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == []

    def test_an_insert_with_it_on_asks_after_the_debounce(self,
                                                          drawing_panel,
                                                          qapp):
        drawing_panel._on_result(make_result())
        drawing_panel.set_rerun_after_insert(True)
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        drawing_panel.insert_all()
        assert asked == [], 'it fired without waiting for the debounce'
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == [1]

    def test_a_burst_of_inserts_is_one_re_run(self, drawing_panel, qapp):
        """A user clicking rows is a burst, and one re-run per row would
        queue several runs of a pipeline that takes seconds."""
        drawing_panel._on_result(make_result())
        drawing_panel.set_rerun_after_insert(True)
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        for block in drawing_panel.result.insertable_blocks:
            drawing_panel.insert_block(block)
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == [1]

    def test_turning_it_off_drops_a_pending_re_run(self, drawing_panel,
                                                   qapp):
        drawing_panel._on_result(make_result())
        drawing_panel.set_rerun_after_insert(True)
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        drawing_panel.insert_all()
        drawing_panel.set_rerun_after_insert(False)
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == []

    def test_leaving_the_drawing_drops_a_pending_re_run(self,
                                                        drawing_panel,
                                                        qapp, tmp_path):
        """The one that would corrupt something. A timer surviving a path
        change would rebuild suggestions for the drawing just left — and
        the window would write the *new* file's buffer to disk to do
        it."""
        drawing_panel._on_result(make_result())
        drawing_panel.set_rerun_after_insert(True)
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        drawing_panel.insert_all()
        other = tmp_path / 'other.kendraw'
        other.write_text('d = 1\n', encoding='utf-8')
        drawing_panel.set_kendraw_path(other)
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == []

    def test_clearing_drops_a_pending_re_run(self, drawing_panel, qapp):
        drawing_panel._on_result(make_result())
        drawing_panel.set_rerun_after_insert(True)
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        drawing_panel.insert_all()
        drawing_panel.clear()
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == []

    def test_a_row_that_is_not_code_asks_for_nothing(self, drawing_panel,
                                                     qapp):
        """Insert refused, so nothing changed, so nothing is stale."""
        drawing_panel._on_result(make_result())
        drawing_panel.set_rerun_after_insert(True)
        asked = []
        drawing_panel.rerun_requested.connect(lambda: asked.append(1))

        note = next(b for b in drawing_panel.result.blocks
                    if not b.insertable)
        drawing_panel.insert_block(note)
        wait_ms(qapp, RERUN_DEBOUNCE_MS * 3)
        assert asked == []

    def test_the_choice_is_remembered(self, panel_factory):
        """A workflow preference, remembered across panels."""
        first = panel_factory()
        first.set_rerun_after_insert(True)
        assert panel_factory().rerun_after_insert is True


# ── A pipeline that raises ────────────────────────────────────────────────────

class TestAPipelineThatRaises:
    """The worker body used to have no ``try``.

    **An exception escaping a QThread\'s ``run()`` aborts the process** —
    PyQt calls ``qFatal`` on one — so a pipeline that raised did not fail
    the run, it killed the application. Measured before the fix on a
    one-line stub that raises: exit code 134, SIGABRT, with the
    traceback printed and nothing after it. Under pytest that is a dead
    worker and no failing test to explain it, which is what
    ``docs/flake-register.md`` records against this file.

    Every test below would have aborted this process before the fix, so
    the file dying is itself the regression signal.
    """

    def test_the_thread_body_turns_a_raise_into_a_failed_result(self,
                                                                monkeypatch):
        """Called directly, off any thread: the body must come back with
        a result rather than propagate."""
        import kenforma.ui.suggest_dimensions_panel as module

        def boom(*a, **k):
            raise RuntimeError('the pipeline blew up')

        monkeypatch.setattr(module, 'run_autodim', boom)
        worker = module._AutodimWorker('x.kendraw')
        seen = []
        worker.result_ready.connect(seen.append)
        worker.run()

        assert len(seen) == 1
        assert seen[0].ok is False
        assert 'RuntimeError' in seen[0].error
        assert 'the pipeline blew up' in seen[0].error

    def test_a_bare_exception_is_caught_too(self, monkeypatch):
        """``BaseException``, not ``Exception``: the alternative to
        catching everything in a thread body is aborting on everything,
        and a ``SystemExit`` raised down in a pipeline is not a reason to
        take the window with it."""
        import kenforma.ui.suggest_dimensions_panel as module

        def leave(*a, **k):
            raise SystemExit(2)

        monkeypatch.setattr(module, 'run_autodim', leave)
        worker = module._AutodimWorker('x.kendraw')
        seen = []
        worker.result_ready.connect(seen.append)
        worker.run()
        assert seen and seen[0].ok is False

    def test_the_panel_recovers_and_says_so(self, drawing_panel, qapp,
                                            monkeypatch):
        """Through the real thread. The panel's own docstring says the
        thing to avoid is being left stuck in 'working…'."""
        import kenforma.ui.suggest_dimensions_panel as module

        def boom(*a, **k):
            raise RuntimeError('the pipeline blew up')

        monkeypatch.setattr(module, 'run_autodim', boom)
        finished, errors = [], []
        drawing_panel.run_finished.connect(finished.append)
        drawing_panel.error_message.connect(errors.append)

        drawing_panel.run()
        settle(drawing_panel, qapp)

        assert len(finished) == 1
        assert finished[0].ok is False
        assert not drawing_panel.is_running
        assert drawing_panel._run_btn.isEnabled()
        assert 'working…' not in drawing_panel._header.text()
        assert 'failed' in drawing_panel._header.text()
        assert any('blew up' in e for e in errors)


class TestAWorkerThatEndsWithNothing:
    """The backstop. A thread can end without emitting for reasons the
    body cannot catch — it was never started, or it was killed — and the
    panel must not be left claiming to be working."""

    def test_a_finish_with_no_result_is_reported_as_one(self,
                                                        drawing_panel):
        finished = []
        drawing_panel.run_finished.connect(finished.append)
        drawing_panel._worker = object()          # a run was in flight
        drawing_panel._on_worker_finished()

        assert len(finished) == 1
        assert finished[0].ok is False
        assert 'without a result' in finished[0].error
        assert 'working…' not in drawing_panel._header.text()

    def test_a_finish_after_a_real_result_says_nothing_extra(self,
                                                             drawing_panel):
        """The normal path. ``_on_result`` runs first and has already
        reported; a second report would be a duplicate."""
        drawing_panel._on_result(make_result())
        finished = []
        drawing_panel.run_finished.connect(finished.append)
        drawing_panel._worker = object()
        drawing_panel._on_worker_finished()
        assert finished == []

    def test_a_finish_with_no_run_behind_it_says_nothing(self,
                                                         drawing_panel):
        finished = []
        drawing_panel.run_finished.connect(finished.append)
        drawing_panel._worker = None
        drawing_panel._on_worker_finished()
        assert finished == []


# ── End to end through the worker thread ──────────────────────────────────────

class TestWorkerRoundTrip:

    def test_run_produces_a_result_and_settles(self, drawing_panel, qapp):
        """Starts the real worker on the repo's own drawing.

        Without OpenCASCADE the pipeline fails and the panel reports the
        error; with it, suggestions come back. Either is a pass — what
        this asserts is that the thread completes, a result arrives, and
        the panel is left usable rather than stuck in 'working…'.

        Waits through :func:`settle` rather than a fixed 60-second
        budget. That budget is what ``docs/flake-register.md`` registered
        this test for: it was a guess about the machine, and a loaded
        machine sometimes exceeded it.
        """
        results = []
        drawing_panel.run_finished.connect(results.append)

        drawing_panel.run()
        assert drawing_panel.is_running or results
        settle(drawing_panel, qapp)

        assert len(results) == 1, (
            'the worker ended without reporting a result'
            if not drawing_panel.is_running else
            'the worker is still running')
        assert drawing_panel.result is results[0]
        assert not drawing_panel.is_running
        assert drawing_panel._run_btn.isEnabled()
        assert 'working…' not in drawing_panel._header.text()


# ── Main-window wiring ────────────────────────────────────────────────────────

class TestTheWindowSavesFirst:
    """The half that makes the feature work rather than look broken.

    ``run_autodim`` reads the ``.kendraw`` off disk. An insert only
    changes the editor's buffer. So a re-run that did not write first
    would autodim the file as it was and hand back the suggestion just
    inserted — which is why the panel asks and the window answers.
    """

    @pytest.fixture
    def window(self, qapp, tmp_path, monkeypatch):
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        w = KenformaMainWindow()
        path = tmp_path / 'sheet.kendraw'
        path.write_text('d = 1\n', encoding='utf-8')
        w._file_path = path
        w._editor.setText('d = 1\n')
        w._suggest_panel.set_kendraw_path(path)
        # No git repo under tmp_path, so _git_commit is already a no-op;
        # the write is what this cares about.
        yield w
        closing(w, destroy=True)

    def test_the_buffer_is_on_disk_before_the_run_starts(self, window):
        """Asserted at the moment ``run()`` is called, not afterwards:
        an order that happened to be right once is not the claim."""
        window._editor.setText('d = 1\nd.annotate(NEW)\n')
        window._auto_run_cb.setChecked(True)
        seen = []
        window._suggest_panel.run = lambda: seen.append(
            window._file_path.read_text(encoding='utf-8'))

        window._rerun_suggestions()

        assert len(seen) == 1
        assert 'd.annotate(NEW)' in seen[0], (
            'the run started against the file as it was before the insert')

    def test_it_does_nothing_without_a_drawing(self, window):
        window._suggest_panel.set_kendraw_path(None)
        seen = []
        window._suggest_panel.run = lambda: seen.append(1)
        window._rerun_suggestions()
        assert seen == []

    def test_it_does_nothing_while_a_run_is_already_going(self, window):
        seen = []
        window._suggest_panel.run = lambda: seen.append(1)
        monkey = type('W', (), {'isRunning': lambda self: True})()
        window._suggest_panel._worker = monkey
        window._rerun_suggestions()
        assert seen == []


class TestTheWindowInsertsBeforeExport:
    """The half that makes the insert land where a dimension belongs.

    The panel still emits the snippet. The window, which owns the
    buffer, writes it after the last ``d.annotate`` and before
    ``d.export`` — not at the caret. A buffer that does not parse
    still gets the old cursor insert.
    """

    @pytest.fixture
    def window(self, qapp, tmp_path):
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow

        w = KenformaMainWindow()
        path = tmp_path / 'sheet.kendraw'
        path.write_text(
            'from kenforma.drawing import Drawing\n'
            'd = Drawing()\n'
            'd.export("out.svg")\n',
            encoding='utf-8')
        w._file_path = path
        w._editor.setText(path.read_text(encoding='utf-8'))
        w._suggest_panel.set_kendraw_path(path)
        yield w
        closing(w, destroy=True)

    def test_a_suggestion_lands_before_d_export_not_at_the_caret(
            self, window):
        window._editor.setCursorPosition(0, 0)
        window._insert_suggestion(
            'd.annotate(LinearDimension())\n')
        text = window._editor.text()
        assert text.index('d.annotate') < text.index('d.export')
        assert text.index('d = Drawing') < text.index('d.annotate')
        assert 'before d.export' in window._statusbar._msg_label.text()

    def test_a_second_accept_groups_with_the_first(self, window):
        window._insert_suggestion('d.annotate(DiametralDimension())\n')
        window._insert_suggestion('d.annotate(LinearDimension())\n')
        text = window._editor.text()
        assert text.index('DiametralDimension') < text.index(
            'LinearDimension')
        assert text.index('LinearDimension') < text.index('d.export')

    def test_unparseable_source_still_inserts_at_the_caret(self, window):
        window._editor.setText('d = Drawing(\n')
        window._editor.setCursorPosition(0, 0)
        window._insert_suggestion('d.annotate(X())\n')
        assert window._editor.text().startswith('d.annotate(X())')


class TestMainWindowWiring:
    """Structural: constructing the window needs the editor and OpenGL
    stack, so assert the contract the panel depends on."""

    def test_mainwindow_declares_the_drawing_hooks(self):
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        for name in ('_setup_drawing_dock', '_update_drawing_target',
                     '_suggest_dimensions', '_on_suggest_error'):
            assert callable(getattr(KenformaMainWindow, name, None)), name

    def test_the_re_run_signal_is_connected(self):
        import inspect
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        source = inspect.getsource(KenformaMainWindow._setup_drawing_dock)
        assert 'rerun_requested' in source
        assert '_insert_suggestion' in source

    def test_open_dialog_offers_kendraw_files(self):
        import inspect
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        source = inspect.getsource(KenformaMainWindow.open_document)
        assert '*.kendraw' in source

    def test_save_dialog_offers_kendraw_files(self):
        import inspect
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        source = inspect.getsource(KenformaMainWindow.save_document_as)
        assert '*.kendraw' in source
