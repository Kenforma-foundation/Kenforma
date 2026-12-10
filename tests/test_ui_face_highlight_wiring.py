"""
Lighting up the face you just clicked — display tier.

The GPU seat's ``set_highlight_face`` landed in #230; this is the UI
half. Two callers: a mate pick, and a row in the Named faces panel
(U1 item 2's row→3D, which #229 left open for exactly this).

What is checked here is the wiring — that the right *index* and the
right identifier reach the widget, that the highlight is cleared at the
moments it should be, and that a widget which cannot draw one is not an
error. The drawing itself is the GPU seat's, and
``tests/test_gpu_face_highlight.py`` is where it is tested.

**A part run's index is None**, since #250 — one body, no instance
table. That is an index, not the absence of one, which is the whole
reason the window has a ``_NO_INDEX`` sentinel to say "no" with. The
distinction is worth a test each way and gets one below.

The GL widget is stubbed. A real one offscreen has no context and no
assembly loaded, so it answers False to everything — which would make
every assertion below pass for the wrong reason.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._qt import release_current_gl_context_after_test  # noqa: F401

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.face_inspect import instance_index          # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.picking import FacePick                     # noqa: E402
from ._ui_window import closing

from .test_mate_wiring import (                              # noqa: E402
    FakeAssembly, FakePart, FakeResult, FakeSolve,
)

pytestmark = pytest.mark.display

BRACKET = Path(__file__).parent.parent / 'examples' / 'bracket.kenforma'


class StubGL:
    """The two calls this feature makes, and what they were given."""

    def __init__(self, answer=True):
        self.calls = []
        self.cleared = 0
        self._answer = answer

    def set_highlight_face(self, instance_idx, face=None):
        self.calls.append((instance_idx, face))
        return self._answer

    def clear_highlight_face(self):
        self.cleared += 1


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._mate_result = FakeResult(assembly_solve_result=FakeSolve())
    w._mate_result.assembly = FakeAssembly()
    yield w
    closing(w, destroy=True)


@pytest.fixture
def gl(window):
    stub = StubGL()
    window._viewport._gl_widget = stub
    return stub


class PartRun:
    """A ``RunResult`` for a part run: one Part, and no assembly.

    Enough of one for the highlight path and for
    ``_update_named_faces``, which is the code that decides a panel row
    can exist at all — the two have to agree about what a part run is,
    and this is written to the same two attributes both of them read.
    """

    def __init__(self, part=None):
        self.part                  = part if part is not None else FakePart(
            'Plate.top', 'Plate.bottom')
        self.assembly              = None
        self.assembly_solve_result = None
        self.success               = True
        self.errors                = []


@pytest.fixture
def part_window(qapp):
    """A window showing a part run, with its panel listing that part."""
    w = KenformaMainWindow()
    w._mate_result = PartRun()
    w._named_face_panel.load_part(w._mate_result.part)
    yield w
    closing(w, destroy=True)


@pytest.fixture
def part_gl(part_window):
    stub = StubGL()
    part_window._viewport._gl_widget = stub
    return stub


# ── The one conversion: a name to an index ────────────────────────────────────

def test_the_index_is_the_position_in_the_assemblys_own_list(window):
    """The widget appends one entry per instance in order — its own
    comment says "so the index stays the instance index" — so this is
    derivable without reaching into it."""
    assembly = window._mate_result.assembly
    assert instance_index(assembly, 'plate_bottom') == 0
    assert instance_index(assembly, 'plate_top') == 1


def test_a_name_the_assembly_does_not_have_has_no_index(window):
    assert instance_index(window._mate_result.assembly, 'nope') is None


def test_no_assembly_and_no_name_are_both_None():
    assert instance_index(None, 'plate_top') is None
    assert instance_index(object(), '') is None


# ── A mate pick lights up ─────────────────────────────────────────────────────

def test_the_first_pick_is_highlighted(window, gl, monkeypatch):
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._mate.start()
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))

    assert gl.calls == [(0, 'Plate.top')]


def test_the_second_pick_replaces_the_first(window, gl, monkeypatch):
    """The latest, not both. set_highlight_face selects the instance
    before it sets the face, and selecting one clears any highlight — so
    one face on one instance is all the widget can hold, and the second
    pick necessarily drops the first."""
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._mate.start()
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))

    assert gl.calls == [(0, 'Plate.top'), (1, 'Plate.bottom')]


def test_a_refused_pick_leaves_the_highlight_where_it_was(window, gl,
                                                          monkeypatch):
    """A mis-click costs a message, not the emphasis on the face that
    was accepted — the same rule the session already follows for picks.

    And it costs no repaint either: the picks did not change, so the
    latest one is the same face, and asking for a highlight that is
    already up is skipped rather than re-sent."""
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._mate.start()
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    window._on_face_selected(FacePick('plate_bottom', 'Nope.top'))

    assert gl.calls == [(0, 'Plate.top')]
    assert gl.cleared == 0


def test_leaving_mate_mode_clears_the_highlight(window, gl, monkeypatch):
    monkeypatch.setattr(window, '_open_mate_palette', lambda: None)
    window._mate_action.setChecked(True)
    window._toggle_mate_mode()
    window._on_face_selected(FacePick('plate_bottom', 'Plate.top'))
    assert gl.cleared == 0

    window._mate_action.setChecked(False)
    window._toggle_mate_mode()
    assert gl.cleared == 1


def test_a_click_with_mate_mode_off_still_lights_the_face_up(window, gl):
    """U1 item 2's click goes through the panel's row selection rather
    than the mate path, and comes out at the same place. It needs the
    window to have taken the instance from the pick, which is why
    _report_face_identifier records it rather than waiting for
    partSelected to arrive from the same release."""
    window._on_face_selected(FacePick('plate_top', 'Plate.bottom'))
    assert window._selected_instance_name == 'plate_top'
    assert (1, 'Plate.bottom') in gl.calls


# ── A row in the panel lights up ──────────────────────────────────────────────

def test_selecting_a_row_highlights_that_face(window, gl):
    window._selected_instance_name = 'plate_top'
    window._highlight_selected_row('Plate.bottom')
    assert gl.calls == [(1, 'Plate.bottom')]


def test_clearing_the_selection_clears_the_highlight(window, gl):
    window._selected_instance_name = 'plate_top'
    window._highlight_selected_row('')
    assert gl.calls == []
    assert gl.cleared == 1


def test_a_row_naming_no_instance_of_this_assembly_draws_nothing(window, gl):
    """In an assembly the name is the only way to a face, so a row with
    no instance behind it has nothing to place the face against. The row
    still selects and copies."""
    window._selected_instance_name = ''
    window._highlight_selected_row('Plate.bottom')
    assert gl.calls == []


# ── A part run: one body, no instance table ───────────────────────────────────

def test_a_part_runs_row_lights_up_with_a_None_index(part_window, part_gl):
    """#250\'s half of this. A part run has no instance table, so there
    is no index to convert a name into — None *is* the index, and the
    widget reads its own loaded part.

    This is what the ui-backlog entry has been open on since
    2026-09-06: the row selected and copied, and lit nothing up.
    """
    part_window._highlight_selected_row('Plate.bottom')
    assert part_gl.calls == [(None, 'Plate.bottom')]


def test_a_stale_instance_name_does_not_reach_a_part_run(part_window,
                                                         part_gl):
    """An assembly run before this one leaves its last clicked instance
    named on the window. A part run must not convert it: there is no
    instance table to look it up in, and the answer is None either
    way."""
    part_window._selected_instance_name = 'plate_top'
    part_window._highlight_selected_row('Plate.bottom')
    assert part_gl.calls == [(None, 'Plate.bottom')]


def test_a_run_with_neither_part_nor_assembly_draws_nothing(part_window,
                                                            part_gl):
    """A failed run clears the panel, so there is no row to select — but
    the guard is here rather than assumed, because None as an index now
    means "a part run" and must not be what "no run" resolves to."""
    part_window._mate_result.part = None
    part_window._highlight_selected_row('Plate.bottom')
    assert part_gl.calls == []


def test_clearing_a_part_runs_selection_clears_the_highlight(part_window,
                                                             part_gl):
    part_window._highlight_selected_row('')
    assert part_gl.calls == []
    assert part_gl.cleared == 1


# ── A new run drops the last run\'s highlight ──────────────────────────────────

def test_running_again_clears_the_highlight(window, gl, monkeypatch):
    """A highlight is geometry resolved against the run it came from,
    and the widget\'s ``load_part`` / ``load_assembly`` do not drop it —
    they reset the selection and leave the face. So the window drops it,
    on both sides. Without that, the same row selected again after a run
    is skipped as "already up" against a scene no longer showing it.

    Driven through the real ``_run`` over a real example, with only the
    GL load stubbed: the clearing lives between the load and the panel
    refresh, and a test that called ``_clear_highlight`` itself would
    assert nothing about where it sits.
    """
    window._selected_instance_name = 'plate_top'
    window._highlight_selected_row('Plate.bottom')
    assert gl.calls == [(1, 'Plate.bottom')]

    monkeypatch.setattr(
        window._viewport, 'load_part',
        lambda part, *, keep_camera=False: None)
    window._file_path = None
    window._editor.setText(BRACKET.read_text(encoding='utf-8'))
    window._run()

    assert gl.cleared == 1
    assert window._named_face_panel._tree.topLevelItemCount() > 0

    # The run left a part on screen, so the panel\'s rows are that
    # part\'s and the index is None — the part-run path, reached the way
    # a user reaches it.
    window._mate_result.assembly = None
    window._highlight_selected_row(
        window._named_face_panel._tree.topLevelItem(0).text(0))
    assert len(gl.calls) == 2
    assert gl.calls[1][0] is None


def test_the_panel_announces_the_row_it_made_current(window):
    """The signal the wiring above hangs on."""
    panel = window._named_face_panel
    panel.load_part(FakePart('Plate.top', 'Plate.bottom'))

    seen = []
    panel.selection_changed.connect(seen.append)
    panel.select_identifier('Plate.bottom')

    assert seen and seen[-1] == 'Plate.bottom'


def test_repopulating_the_panel_is_not_a_deselection(window):
    """Qt emits currentItemChanged(None) when the tree is cleared, and a
    run that merely refreshed the list must not read as the user letting
    go of the row."""
    panel = window._named_face_panel
    panel.load_part(FakePart('Plate.top', 'Plate.bottom'))
    panel.select_identifier('Plate.top')

    seen = []
    panel.selection_changed.connect(seen.append)
    panel.refresh()
    assert seen == []


# ── Nothing here may raise ────────────────────────────────────────────────────

def test_a_build_with_no_gl_widget_is_not_an_error(window):
    window._viewport._gl_widget = None
    assert window._highlight_face('plate_top', 'Plate.bottom') is False
    window._clear_highlight()               # must not raise


def test_a_widget_without_the_api_is_not_an_error(window):
    window._viewport._gl_widget = object()
    assert window._highlight_face('plate_top', 'Plate.bottom') is False
    window._clear_highlight()


def test_a_widget_that_raises_is_swallowed(window):
    class Exploding:
        def set_highlight_face(self, idx, face=None):
            raise RuntimeError('no context')

        def clear_highlight_face(self):
            raise RuntimeError('no context')

    window._viewport._gl_widget = Exploding()
    assert window._highlight_face('plate_top', 'Plate.bottom') is False
    window._clear_highlight()


def test_a_face_the_widget_cannot_place_is_reported_as_false(window):
    """False is not an error: the whole-instance emphasis stays, which
    is what this refines rather than replaces."""
    window._viewport._gl_widget = StubGL(answer=False)
    assert window._highlight_face('plate_top', 'Plate.bottom') is False


def test_the_real_widget_answers_without_an_assembly_rather_than_raising(
        window):
    """Against the shipped widget, not the stub: no assembly is loaded
    offscreen, so this is the False path through real code."""
    from kenforma.ui.gl_viewport import KenformaGLViewport, _GL_AVAILABLE

    if not _GL_AVAILABLE:                       # pragma: no cover
        pytest.skip('no GL build')
    widget = KenformaGLViewport()
    try:
        assert widget.set_highlight_face(0, 'Plate.top') is False
        widget.clear_highlight_face()
        assert widget.highlight_face() is None
    finally:
        try:
            widget.doneCurrent()
        except Exception:
            pass
        widget.deleteLater()
