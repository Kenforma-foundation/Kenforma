"""
tests/test_ui_l17_drawing_revision.py
=====================================
Drawing Revise — discovery, emit, dialog, rebuild seam.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Screenshots land under ``tmp_path``.
Fixtures are ordinary drawing source.
"""

from __future__ import annotations

import os
import subprocess
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import filter_commands
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_drawing_revision import (
    BAD_DATE,
    BAD_LETTER,
    DATE_NAME_BOUND,
    DRAWING_ONLY,
    DUPLICATE_LETTER,
    NEED_DESCRIPTION,
    NEED_DRAWING,
    UNCHANGED,
    DrawingRevisionSpec,
    apply_drawing_revision,
    apply_drawing_revision_to_window,
    drawing_revision_disabled_reason,
    emit_revise_call,
    recorded_revision_letters,
    seed_revision_letter,
    validate_drawing_revision_input,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_drawing_revision_dialog'
REPO = Path(__file__).resolve().parents[1]
RUNNER_SEAM_ERROR = 'Execution error: l17 revision boom'
FAILED_STATUS = (
    'The revision was not added. Fix the error that follows, then press OK again. '
    'Execution error: l17 revision boom'
)
FULLWIDTH_A = '\uff21'
REV_BLOCK = (
    'from kenforma.drawing.annotation.revision_block import RevisionBlock as _RevisionBlock\n'
    'd.annotate(_RevisionBlock(\n'
    '    revisions=d.revisions,\n'
    '    pos=(d.sheet.width_mm - 140.0, d.sheet.height_mm - 12.0)))\n')

BLANK_SOURCE = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Blank sheet'),
)
"""

BLANK_WITH_DATE_IMPORT = """\
from datetime import date
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Blank sheet'),
)
"""

AB_SOURCE = """\
from datetime import date
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Blank sheet'),
)
d.revise('A', 'Initial release')
d.revise('B', 'Second issue')
d.annotate(None)
"""

Y_SOURCE = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Blank sheet'),
)
d.revise('Y', 'Last single letter')
"""

DATE_BOUND_SOURCE = """\
from kenforma.drawing import Drawing, Sheet, DrawingMetadata
date = 'already taken'

d = Drawing(
    sheet=Sheet.A(scale='1:1'),
    metadata=DrawingMetadata(title='Blank sheet'),
)
"""


def _spec(**kwargs) -> DrawingRevisionSpec:
    values = dict(letter='A', description='Initial release')
    values.update(kwargs)
    return DrawingRevisionSpec(**values)


def _blank_drawing(*rows):
    from kenforma.drawing import Drawing, DrawingMetadata, Sheet

    drawing = Drawing(
        sheet=Sheet.A(scale='1:1'),
        metadata=DrawingMetadata(title='Blank sheet'),
    )
    for letter, description in rows:
        drawing.revise(letter, description)
    return drawing


def _ok_result(*, drawing=None, success=True, errors=()):
    return RunResult(
        file_path='blank.kendraw',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        drawing=drawing,
        errors=list(errors),
    )


def _status_error(window) -> str:
    raw = str(window._statusbar._msg_label.text() or '')
    if raw.startswith('✗ '):
        return raw[2:]
    return raw


def _require_qt():
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)


def _require_editor_qt():
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _revise_lines(text: str) -> list[str]:
    return [
        line.strip()
        for line in text.splitlines()
        if '.revise(' in line and not line.lstrip().startswith('#')
    ]


def _import_count(text: str) -> int:
    return text.count('from datetime import date')


def _poison_run(src: str, path: str):
    poisoned = src.rstrip('\n') + "\nraise ValueError('l17 revision boom')\n"
    return KenformaRunner().run(path, source=poisoned)


def _arm_real_failing_rebuild(window, monkeypatch, before: str) -> None:
    path = str(window._file_path) if window._file_path else 'blank.kendraw'
    real = KenformaRunner()

    def runner(src, **kwargs):
        file_path = kwargs.get('file_path') or path
        if src != before and window._editor.text() == src:
            return _poison_run(src, file_path)
        return real.run(file_path, source=src)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', runner)


def _revision_titles(titles) -> list[str]:
    return [title for title in titles if 'revis' in title.casefold()]


class DrawingHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = BLANK_SOURCE, *, drawing=None):
        self._source = source
        self._drawing = drawing if drawing is not None else _blank_drawing()
        self._file_path = 'blank.kendraw'
        self._warm_document_id = 'doc-draw'
        self._last_part = None
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self.fail_rebuild = False
        self._last_source_replace_error = None
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            show_error=lambda m: self._statusbar.errors.append(m),
        )
        self._mate_result = SimpleNamespace(
            drawing=self._drawing, part=None, assembly=None, success=True,
        )
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
            self._last_source_replace_error = 'replace refused'
            return False
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        if self.fail_rebuild:
            result = _ok_result(
                success=False, errors=[RUNNER_SEAM_ERROR])
            self._last_run = result
            self._mate_result = result
            return result
        result = KenformaRunner().run('blank.kendraw', source=self._source)
        self._last_run = result
        self._mate_result = result
        if result.success:
            self._drawing = result.drawing
        return result

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        return command


class TestLiterals:
    def test_spec_constants_and_refusal_pins(self):
        assert DRAWING_ONLY == (
            'Revise works on a drawing. Open a .kendraw document first.')
        assert NEED_DRAWING == 'Run the drawing first.'
        assert BAD_LETTER == (
            'Use ASCII letters A–Z only, or - for the original issue. '
            'Y14.35 skips I, O, Q, S, X and Z.')
        assert DUPLICATE_LETTER == (
            'Revision {letter} is already recorded. Pick the next letter, {next}.')
        assert NEED_DESCRIPTION == 'Type what changed in this revision.'
        assert BAD_DATE == 'Enter the date as YYYY-MM-DD, or leave it blank.'
        assert UNCHANGED == (
            'The revision was not added. Fix the error that follows, then press OK again.')
        assert DATE_NAME_BOUND == (
            "The name 'date' is already used in this drawing, so the date "
            'could not be written. Clear the Date field, or rename that binding.')


class TestValidate:
    def test_letter_i_is_bad_letter(self):
        refused = validate_drawing_revision_input('I', 'Initial release')
        assert isinstance(refused, Refusal)
        assert str(refused) == BAD_LETTER
        assert refused.message == BAD_LETTER

    def test_accented_and_fullwidth_are_bad_letter(self):
        for letter in ('É', FULLWIDTH_A):
            refused = validate_drawing_revision_input(letter, 'Initial release')
            assert isinstance(refused, Refusal)
            assert refused.message == BAD_LETTER
            assert str(refused) == BAD_LETTER

    def test_empty_description(self):
        refused = validate_drawing_revision_input('A', '   ')
        assert isinstance(refused, Refusal)
        assert str(refused) == NEED_DESCRIPTION

    def test_bad_date(self):
        refused = validate_drawing_revision_input(
            'A', 'Initial release', date_text='11/12/2026')
        assert isinstance(refused, Refusal)
        assert str(refused) == BAD_DATE

    def test_blank_date_is_omitted(self):
        spec = validate_drawing_revision_input('A', 'Initial release', date_text='')
        assert isinstance(spec, DrawingRevisionSpec)
        assert spec.date is None
        assert spec.author is None


class TestEmit:
    def test_without_date_or_author(self):
        text = emit_revise_call(_spec(letter='B', description='Hole pattern moved 2 mm aft'))
        assert text == "d.revise('B', 'Hole pattern moved 2 mm aft')"
        assert 'date=' not in text
        assert 'author=' not in text

    def test_with_date_and_author(self):
        text = emit_revise_call(_spec(
            letter='B',
            description='Hole pattern moved 2 mm aft',
            date=date(2026, 11, 12),
            author='Andrew Duggleby',
        ))
        assert text == (
            "d.revise('B', 'Hole pattern moved 2 mm aft', "
            "date=date(2026, 11, 12), author='Andrew Duggleby')"
        )

    def test_datetime_import_added_once(self):
        spec = _spec(date=date(2026, 11, 12))
        first = apply_drawing_revision(BLANK_SOURCE, spec)
        assert isinstance(first, SourceEdit)
        assert _import_count(first.text) == 1
        assert 'from datetime import date' in first.text
        second = apply_drawing_revision(first.text, _spec(
            letter='B', description='Next', date=date(2026, 11, 13)))
        assert isinstance(second, SourceEdit)
        assert _import_count(second.text) == 1

    def test_existing_import_is_not_duplicated(self):
        spec = _spec(date=date(2026, 11, 12))
        edit = apply_drawing_revision(BLANK_WITH_DATE_IMPORT, spec)
        assert isinstance(edit, SourceEdit)
        assert _import_count(edit.text) == 1

    def test_date_name_bound_refuses(self):
        spec = _spec(date=date(2026, 11, 12))
        refused = apply_drawing_revision(DATE_BOUND_SOURCE, spec)
        assert isinstance(refused, Refusal)
        assert refused.message == UNCHANGED
        assert DATE_NAME_BOUND in str(refused)

    def test_insert_after_last_revise_before_annotate(self):
        spec = _spec(letter='C', description='Third')
        edit = apply_drawing_revision(AB_SOURCE, spec)
        assert isinstance(edit, SourceEdit)
        lines = _revise_lines(edit.text)
        assert lines[-1] == "d.revise('C', 'Third')"
        assert edit.text.index("d.revise('C', 'Third')") > edit.text.index(
            "d.revise('B', 'Second issue')")
        assert edit.text.index("d.revise('C', 'Third')") < edit.text.index(
            'd.annotate(')
        assert edit.summary == 'Revision C'


class TestSeed:
    def test_seed_c_after_a_and_b(self):
        drawing = _blank_drawing(('A', 'one'), ('B', 'two'))
        assert recorded_revision_letters(drawing) == ('A', 'B')
        assert seed_revision_letter(drawing) == 'C'

    def test_seed_aa_after_y(self):
        drawing = _blank_drawing(('Y', 'last'))
        assert seed_revision_letter(drawing) == 'AA'
        assert seed_revision_letter(source=Y_SOURCE) == 'AA'

    def test_seed_skips_already_recorded_out_of_order(self):
        drawing = _blank_drawing(('B', 'two'), ('A', 'one'))
        assert seed_revision_letter(drawing) == 'C'
        drawing = _blank_drawing(('C', 'third'), ('A', 'first'))
        assert seed_revision_letter(drawing) == 'B'
        assert seed_revision_letter(drawing) != 'C'

    def test_seed_skips_illegal_recorded_letter(self):
        drawing = _blank_drawing(('É', 'accented'))
        assert seed_revision_letter(drawing) == 'A'


class TestDuplicate:
    def test_duplicate_b_names_next_c(self):
        drawing = _blank_drawing(('A', 'one'), ('B', 'two'))
        refused = apply_drawing_revision(
            AB_SOURCE, _spec(letter='B', description='again'), drawing=drawing)
        assert isinstance(refused, Refusal)
        assert str(refused) == 'Revision B is already recorded. Pick the next letter, C.'
        assert str(refused) == DUPLICATE_LETTER.format(letter='B', next='C')

    def test_duplicate_y_with_aa_names_ab(self):
        drawing = _blank_drawing(('Y', 'last'), ('AA', 'double'))
        refused = apply_drawing_revision(
            BLANK_SOURCE, _spec(letter='Y', description='again'), drawing=drawing)
        assert isinstance(refused, Refusal)
        assert str(refused) == (
            'Revision Y is already recorded. Pick the next letter, AB.')
        assert str(refused) == DUPLICATE_LETTER.format(letter='Y', next='AB')

    def test_duplicate_remedy_matches_seed_out_of_order(self):
        drawing = _blank_drawing(('C', 'third'), ('A', 'first'))
        assert seed_revision_letter(drawing) == 'B'
        refused = apply_drawing_revision(
            BLANK_SOURCE, _spec(letter='A', description='again'), drawing=drawing)
        assert isinstance(refused, Refusal)
        assert str(refused) == DUPLICATE_LETTER.format(letter='A', next='B')

    def test_duplicate_remedy_skips_illegal_recorded_letter(self):
        drawing = _blank_drawing(('A', 'one'), ('É', 'bad'))
        refused = apply_drawing_revision(
            BLANK_SOURCE, _spec(letter='A', description='again'), drawing=drawing)
        assert isinstance(refused, Refusal)
        assert str(refused) == DUPLICATE_LETTER.format(letter='A', next='B')


class TestApplyHost:
    def test_one_write_and_undo(self):
        host = DrawingHost()
        before = host._source.encode()
        edit = apply_drawing_revision_to_window(
            host, _spec(description='Initial release'))
        assert not isinstance(edit, Refusal), edit
        assert host.writes == ['Revision A']
        assert _revise_lines(host._source) == [
            "d.revise('A', 'Initial release')",
        ]
        assert host.rebuilds == 1
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before

    def test_drawing_only_and_need_drawing(self):
        host = DrawingHost()
        host._file_path = 'part.kenforma'
        host._mate_result = SimpleNamespace(
            drawing=None, part=object(), assembly=None)
        refused = apply_drawing_revision_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert str(refused) == DRAWING_ONLY
        host._file_path = 'blank.kendraw'
        refused = apply_drawing_revision_to_window(host, _spec())
        assert isinstance(refused, Refusal)
        assert str(refused) == NEED_DRAWING


class TestImportHygiene:
    def test_cmd_46_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_46_drawing_revision\n'
            'assert kenforma.ui.product_commands.cmd_46_drawing_revision'
            '.PRODUCT_COMMANDS == ()\n'
            'assert "kenforma.ui.product_drawing_revision_dialog" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr
        assert 'kenforma.ui.product_drawing_revision_dialog' not in proc.stdout
        assert 'PyQt6.QtWidgets' not in proc.stdout

    def test_discover_adds_no_palette_row(self):
        _clear_product_command_cache()
        sys.modules.pop(DIALOG, None)
        found = discover_product_commands(force=True)
        assert all(c.spec.title != 'Add Revision…' for c in found)
        from kenforma.ui.product_commands import cmd_46_drawing_revision as cmd46
        assert cmd46.PRODUCT_COMMANDS == ()
        assert DIALOG not in sys.modules

    def test_hidden_in_part_and_assembly(self):
        from kenforma.ui.command_palette import bind_catalog

        _clear_product_command_cache()
        for context in ('part', 'assembly'):
            rows = bind_catalog(SimpleNamespace(), context=context)
            assert all(row.spec.title != 'Add Revision…' for row in rows)
            assert all(row.spec.title != 'Revise…' for row in rows)


def _arm_failsafe(callback):
    """The shared owned failsafe (tests/_failsafe.py, 8 s, object name
    ``e2e_dialog_failsafe``); pass it to _disarm. Kept as a module-level
    name so the recording test below can wrap it."""
    from ._failsafe import arm_failsafe
    return arm_failsafe(callback)


def _disarm(guard):
    """Stop and delete a failsafe once its drive has returned."""
    from ._failsafe import disarm_failsafe
    disarm_failsafe(guard)


@pytest.fixture
def qapp():
    _require_qt()
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings

    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import without_gl

    settings_file = tmp_path / 'l17-drawing-revision.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)

    def fake_run(source, **kwargs):
        return _ok_result()

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._refresh_sketch_on_plane_actions = lambda: None
    built._render_drawing_preview = lambda *a, **k: None
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    viewport.load_assembly = lambda *a, **k: None
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
    built._auto_run_cb.setChecked(False)
    yield built
    _close_main_window(built)


def _close_main_window(window) -> None:
    """Close, flush DeferredDelete, collect — H-7 teardown after e2e."""
    from tests._ui_window import dispose_window

    dispose_window(window)


def _load_drawing_source(window, source: str, drawing, tmp_path) -> str:
    path = tmp_path / 'blank.kendraw'
    path.write_text(source, encoding='utf-8')
    window._file_path = path
    window._editor.setText(source)
    window._mate_result = _ok_result(drawing=drawing)
    window._dirty = False
    window._update_title()
    return window._editor.text()


def test_dialog_live_validation_and_seed(qapp):
    from kenforma.ui.product_drawing_revision_dialog import DrawingRevisionDialog

    drawing = _blank_drawing(('A', 'one'), ('B', 'two'))
    dlg = DrawingRevisionDialog(drawing=drawing, source=AB_SOURCE)
    dlg.show()
    qapp.processEvents()
    assert dlg.letter_text() == 'C'
    assert dlg._ok.isEnabled() is False
    assert dlg.last_error == NEED_DESCRIPTION
    dlg.set_description('Third')
    qapp.processEvents()
    assert dlg._ok.isEnabled() is True
    dlg.set_letter('I')
    qapp.processEvents()
    assert dlg.last_error == BAD_LETTER
    assert dlg._ok.isEnabled() is False
    dlg.set_letter('B')
    dlg.set_description('again')
    qapp.processEvents()
    assert dlg.last_error == 'Revision B is already recorded. Pick the next letter, C.'
    dlg.set_letter('C')
    dlg.set_date('not-a-date')
    qapp.processEvents()
    assert dlg.last_error == BAD_DATE
    _teardown(dlg)

    y_drawing = _blank_drawing(('Y', 'last'))
    dlg = DrawingRevisionDialog(drawing=y_drawing, source=Y_SOURCE)
    dlg.show()
    qapp.processEvents()
    assert dlg.letter_text() == 'AA'
    _teardown(dlg)

    bad = _blank_drawing(('É', 'accented'))
    dlg = DrawingRevisionDialog(drawing=bad, source=BLANK_SOURCE)
    dlg.show()
    qapp.processEvents()
    assert dlg.letter_text() == 'A'
    _teardown(dlg)


def test_date_bound_live_validation_typist_and_focus(qapp, monkeypatch):
    from PyQt6.QtTest import QTest

    from kenforma.ui.product_drawing_revision_dialog import DrawingRevisionDialog
    import kenforma.ui.product_drawing_revision_dialog as dlg_mod

    drawing = _blank_drawing()
    dlg = DrawingRevisionDialog(drawing=drawing, source=DATE_BOUND_SOURCE)
    dlg.show()
    qapp.processEvents()
    dlg.set_description('Initial release')
    qapp.processEvents()
    assert dlg.last_error == DATE_NAME_BOUND
    assert dlg._ok.isEnabled() is False
    dlg.set_date('')
    qapp.processEvents()
    assert DATE_NAME_BOUND not in dlg.last_error
    QTest.keyClicks(dlg._date, '2026-11-12')
    qapp.processEvents()
    assert dlg.last_error == DATE_NAME_BOUND
    assert dlg._ok.isEnabled() is False

    monkeypatch.setattr(dlg_mod, 'ensure_datetime_date_import', lambda source: source)
    dlg._refresh_validity()
    qapp.processEvents()
    try:
        assert dlg.last_error == DATE_NAME_BOUND
        assert dlg._ok.isEnabled() is False
        live_mutant_failed = False
    except AssertionError:
        live_mutant_failed = True
    monkeypatch.undo()
    assert live_mutant_failed is True

    dlg._refresh_validity()
    qapp.processEvents()
    assert dlg.last_error == DATE_NAME_BOUND
    dlg._description.setFocus()
    qapp.processEvents()
    assert dlg.focusWidget() is dlg._description
    monkeypatch.setattr(dlg, '_focus_field', lambda field: None)
    dlg.commit()
    qapp.processEvents()
    try:
        assert dlg.focusWidget() is dlg._date
        focus_mutant_failed = False
    except AssertionError:
        focus_mutant_failed = True
    monkeypatch.undo()
    assert focus_mutant_failed is True

    dlg._description.setFocus()
    qapp.processEvents()
    assert dlg.focusWidget() is dlg._description
    dlg.commit()
    qapp.processEvents()
    assert dlg.focusWidget() is dlg._date
    _teardown(dlg)


def test_field_min_widths_from_contents_at_12pt_and_14pt(qapp, monkeypatch):
    from kenforma.ui.product_drawing_revision_dialog import (
        DrawingRevisionDialog,
        capped_content_min_width,
        field_contents_min_width,
        fixed_text_min_width,
    )

    dlg = DrawingRevisionDialog(drawing=_blank_drawing(), source=BLANK_SOURCE)
    dlg.set_letter('AA')
    dlg.set_description('Initial release')
    dlg.set_date('2026-11-12')
    dlg.set_author('Andrew Duggleby')
    dlg.show()
    qapp.processEvents()
    dlg._apply_field_min_widths()
    qapp.processEvents()

    assert dlg._letter.minimumWidth() == capped_content_min_width(
        dlg._letter, dlg.letter_text())
    assert dlg._date.minimumWidth() == capped_content_min_width(
        dlg._date, dlg.date_text())
    floor = fixed_text_min_width(dlg._description)
    assert dlg._description.minimumWidth() == floor
    assert dlg._author.minimumWidth() == floor
    assert dlg._letter.minimumWidth() <= field_contents_min_width(
        dlg._letter, dlg.letter_text())

    monkeypatch.setattr(dlg, '_apply_field_min_widths', lambda: None)
    dlg._letter.setMinimumWidth(0)
    dlg._refresh_validity()
    try:
        assert dlg._letter.minimumWidth() == capped_content_min_width(
            dlg._letter, dlg.letter_text())
        width_mutant_failed = False
    except AssertionError:
        width_mutant_failed = True
    monkeypatch.undo()
    assert width_mutant_failed is True
    dlg._apply_field_min_widths()
    assert dlg._letter.minimumWidth() == capped_content_min_width(
        dlg._letter, dlg.letter_text())
    _teardown(dlg)


def test_long_description_keeps_dialog_on_a_1280_screen(qapp):
    from kenforma.ui.product_drawing_revision_dialog import (
        DIALOG_WIDTH_CAP,
        DrawingRevisionDialog,
        field_contents_min_width,
    )

    dlg = DrawingRevisionDialog(drawing=_blank_drawing(), source=BLANK_SOURCE)
    dlg.set_description('x' * 400)
    dlg.set_letter('A')
    dlg.set_date('2026-11-12')
    dlg.show()
    qapp.processEvents()
    dlg.adjustSize()
    qapp.processEvents()
    assert dlg.width() <= 1280
    assert dlg.width() <= DIALOG_WIDTH_CAP
    assert dlg._description.minimumWidth() < field_contents_min_width(
        dlg._description, dlg.description_text())
    ok_br = dlg._ok.mapTo(dlg, dlg._ok.rect().bottomRight())
    cancel_br = dlg._cancel.mapTo(dlg, dlg._cancel.rect().bottomRight())
    assert dlg._ok.isVisible()
    assert dlg._cancel.isVisible()
    assert 0 <= ok_br.x() <= 1280
    assert 0 <= ok_br.y() <= 800
    assert 0 <= cancel_br.x() <= 1280
    assert 0 <= cancel_br.y() <= 800
    _teardown(dlg)


def test_failed_rebuild_rolls_back_and_keeps_dirty(window, tmp_path, monkeypatch):
    from ._ui_auto_off_no_save import arm_dirty_named, count_saves

    drawing = _blank_drawing()
    before = _load_drawing_source(window, BLANK_SOURCE, drawing, tmp_path)
    _arm_real_failing_rebuild(window, monkeypatch, before)
    saves = count_saves(window, monkeypatch)
    refused = apply_drawing_revision_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert UNCHANGED == (
        'The revision was not added. Fix the error that follows, then press OK again.')
    assert _status_error(window) == FAILED_STATUS
    assert _status_error(window) == (
        'The revision was not added. Fix the error that follows, then press OK again. '
        'Execution error: l17 revision boom')
    assert window._editor.text() == before
    assert window._dirty is False
    assert saves == []

    arm_dirty_named(window, tmp_path, BLANK_SOURCE, name='rev.kendraw')
    window._mate_result = _ok_result(drawing=_blank_drawing())
    before = window._editor.text()
    _arm_real_failing_rebuild(window, monkeypatch, before)
    saves = count_saves(window, monkeypatch)
    refused = apply_drawing_revision_to_window(window, _spec())
    assert isinstance(refused, Refusal)
    assert _status_error(window) == FAILED_STATUS
    assert window._editor.text() == before
    assert window._dirty is True
    assert saves == []


@pytest.mark.parametrize('with_block', [False, True])
def test_e2e_palette_revise(qapp, tmp_path, monkeypatch, with_block):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings, QTimer, Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.mainwindow import KenformaMainWindow
    from tests._ui_window import without_gl
    from tests._ui_auto_off_no_save import count_saves

    ini = tmp_path / 's.ini'
    monkeypatch.setattr(KenformaMainWindow, '_settings',
                        lambda self: QSettings(str(ini), QSettings.Format.IniFormat))
    (tmp_path / 'drawings').mkdir()
    (tmp_path / 'examples').mkdir()
    src = (REPO / 'drawings' / 'bracket.kendraw').read_text(encoding='utf-8')
    if with_block:
        marker = '\nd.export(' if '\nd.export(' in src else None
        src = src.replace(marker, '\n' + REV_BLOCK + marker, 1) if marker else src + REV_BLOCK
    dest = tmp_path / 'drawings' / 'bracket.kendraw'
    dest.write_text(src, encoding='utf-8')
    (tmp_path / 'examples' / 'bracket.kenforma').write_text(
        (REPO / 'examples' / 'bracket.kenforma').read_text(encoding='utf-8'), encoding='utf-8')
    with without_gl():
        window = KenformaMainWindow()
    try:
        window._auto_run_cb.setChecked(False)
        window.show()
        qapp.processEvents()
        window._load_file(dest)
        qapp.processEvents()
        assert window._mate_result.drawing is not None, window._mate_result.errors
        before = window._editor.text()
        writes, runs = [], []
        real_replace = window._replace_feature_source

        def counting_replace(after, *, label):
            writes.append(label)
            return real_replace(after, label=label)

        window._replace_feature_source = counting_replace
        real_run = window._run_now_after_edit

        def counting_run():
            runs.append(1)
            return real_run()

        window._run_now_after_edit = counting_run
        saves = count_saves(window, monkeypatch)
        window._open_command_palette()
        qapp.processEvents()
        pal = window._command_palette
        for query in ('revision', 'add revision', 'ecn'):
            pal._query.clear()
            QTest.keyClicks(pal._query, query)
            qapp.processEvents()
            shown = list(pal.visible_titles())
            assert shown, query
            assert shown[0] == 'Revise…', (query, shown[:6])
            assert 'Add Revision…' not in shown
        pal._query.clear()
        QTest.keyClicks(pal._query, 'revise')
        qapp.processEvents()
        assert _revision_titles(list(pal.visible_titles())) == ['Revise…']
        seen = {}

        def reject_modals():
            from PyQt6.QtWidgets import QApplication, QDialog, QInputDialog
            for widget in QApplication.topLevelWidgets():
                if not widget.isVisible():
                    continue
                if isinstance(widget, QInputDialog):
                    widget.reject()
                elif isinstance(widget, QDialog) and widget.objectName() == (
                        'drawingRevisionDialog'):
                    if not getattr(widget, 'committed', False):
                        widget.reject()

        def drive():
            dlg = getattr(window, '_drawing_revision_dialog', None)
            seen['dlg'] = dlg
            if dlg is None:
                return
            seen['letter'] = dlg.letter_text()
            QTest.keyClicks(dlg._description, 'Initial release')
            dlg._date.clear()
            QTest.keyClicks(dlg._date, '2026-11-12')
            QTest.keyClicks(dlg._author, 'Andrew Duggleby')
            qapp.processEvents()
            seen['ok_enabled'] = dlg._ok.isEnabled()
            QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)

        # An owned failsafe, stopped when the drive returns: a bare
        # singleShot(5000) outlived this case and rejected a later
        # case's dialog on the same worker.
        guard = _arm_failsafe(reject_modals)
        QTimer.singleShot(0, drive)
        try:
            QTest.keyClick(pal._query, Qt.Key.Key_Return)
            for _ in range(30):
                qapp.processEvents()
        finally:
            _disarm(guard)
        dlg = seen.get('dlg')
        assert dlg is not None
        assert dlg.committed is True
        assert seen.get('letter') == 'A'
        assert seen.get('ok_enabled') is True
        assert writes == ['Revision A']
        assert len(runs) == 1
        assert saves == []
        after = window._editor.text()
        assert after.count(
            "d.revise('A', 'Initial release', date=date(2026, 11, 12), author='Andrew Duggleby')") == 1
        assert after.count('from datetime import date') == 1
        live = window._mate_result.drawing
        rows = [(r.letter, r.description, r.date, r.author) for r in live.revisions]
        assert rows == [('A', 'Initial release', date(2026, 11, 12), 'Andrew Duggleby')]
        assert window._dirty is True
        from kenforma.ui.drawing_preview_controller import render_drawing
        out = tmp_path / 'render.svg'
        rendered = render_drawing(str(dest), drawing=live, out=str(out))
        svg = getattr(rendered, 'svg_text', None) or (
            out.read_text(encoding='utf-8') if out.exists() else '')
        if with_block:
            try:
                import OCC  # noqa: F401
            except ImportError:
                OCC = None
            if OCC is None:
                assert rendered.ok is False
            else:
                assert 'Initial release' in svg
        window._undo()
        for _ in range(10):
            qapp.processEvents()
        assert window._editor.text().encode() == before.encode()
        rows_after = [r.letter for r in window._mate_result.drawing.revisions]
        assert rows_after == []
    finally:
        _close_main_window(window)


def test_palette_one_revise_command(window, qapp, tmp_path):
    from kenforma.ui.command_palette import bind_catalog, harvest_menu_commands
    from kenforma.ui.drawing_buckets import DRAWING_PALETTE_COUNT

    _clear_product_command_cache()
    drawing = _blank_drawing()
    _load_drawing_source(window, BLANK_SOURCE, drawing, tmp_path)
    window._update_drawing_target()
    window.show()
    qapp.processEvents()
    bound = bind_catalog(
        window, harvest_menu_commands(window, context='drawing'),
        context='drawing',
    )
    assert len(bound) == DRAWING_PALETTE_COUNT
    assert all(row.spec.title != 'Add Revision…' for row in bound)
    specs = [row.spec for row in bound]
    hits = filter_commands('revise', specs)
    assert _revision_titles(hit.title for hit in hits) == ['Revise…']
    assert hits[0].title == 'Revise…'
    for query in ('revision', 'add revision', 'ecn'):
        ranked = filter_commands(query, specs)
        assert ranked, query
        assert ranked[0].title == 'Revise…', (query, [row.title for row in ranked[:5]])
    block = filter_commands('revision block', specs)
    assert block, 'revision block'
    assert block[0].title == 'Revision history', [row.title for row in block[:5]]
    assert drawing_revision_disabled_reason(window) == ''

    window._file_path = tmp_path / 'part.kenforma'
    window._mate_result = _ok_result(drawing=None)
    window._update_drawing_target()
    bound_part = bind_catalog(
        window, harvest_menu_commands(window, context='part'),
        context='part',
    )
    assert all(row.spec.title != 'Add Revision…' for row in bound_part)


def test_revise_ranking_survives_command_palette_reload(window, qapp, tmp_path):
    drawing = _blank_drawing()
    _load_drawing_source(window, BLANK_SOURCE, drawing, tmp_path)
    window._update_drawing_target()
    window.show()
    qapp.processEvents()
    sys.modules.pop('kenforma.ui.command_palette', None)
    from kenforma.ui.command_palette import bind_catalog, harvest_menu_commands

    bound = bind_catalog(
        window, harvest_menu_commands(window, context='drawing'),
        context='drawing',
    )
    specs = [row.spec for row in bound]
    for query in ('revision', 'add revision', 'ecn'):
        ranked = filter_commands(query, specs)
        assert ranked, query
        assert ranked[0].title == 'Revise…', (query, [row.title for row in ranked[:5]])
    block = filter_commands('revision block', specs)
    assert block, 'revision block'
    assert block[0].title == 'Revision history'


@pytest.mark.parametrize('via', ['menu', 'context'])
def test_fresh_window_revise_opens_dialog(qapp, tmp_path, monkeypatch, via):
    _require_editor_qt()
    from PyQt6.QtCore import QSettings, QTimer
    from PyQt6.QtWidgets import QApplication, QDialog, QInputDialog
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.product_drawing_revision_dialog import DrawingRevisionDialog
    from tests._ui_window import without_gl

    ini = tmp_path / 's.ini'
    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(str(ini), QSettings.Format.IniFormat))
    (tmp_path / 'drawings').mkdir()
    (tmp_path / 'examples').mkdir()
    dest = tmp_path / 'drawings' / 'bracket.kendraw'
    dest.write_text(
        (REPO / 'drawings' / 'bracket.kendraw').read_text(encoding='utf-8'),
        encoding='utf-8')
    (tmp_path / 'examples' / 'bracket.kenforma').write_text(
        (REPO / 'examples' / 'bracket.kenforma').read_text(encoding='utf-8'),
        encoding='utf-8')
    seen = {}

    def reject_modals():
        for widget in QApplication.topLevelWidgets():
            if not widget.isVisible():
                continue
            if isinstance(widget, QInputDialog):
                seen['input'] = widget.windowTitle()
                widget.reject()
            elif isinstance(widget, QDialog) and widget.objectName() == (
                    'drawingRevisionDialog'):
                widget.reject()

    with without_gl():
        window = KenformaMainWindow()
    try:
        window._auto_run_cb.setChecked(False)
        window.show()
        qapp.processEvents()
        window._load_file(dest)
        qapp.processEvents()
        assert window._mate_result.drawing is not None, window._mate_result.errors
        if via == 'context':
            import time
            deadline = time.monotonic() + 15
            while (getattr(window._viewport, 'drawing_preview', None) is None
                   and time.monotonic() < deadline):
                qapp.processEvents()
                time.sleep(0.01)

        def drive():
            dlg = getattr(window, '_drawing_revision_dialog', None)
            seen['dlg'] = dlg
            if dlg is not None:
                dlg.reject()
            else:
                reject_modals()

        guard = _arm_failsafe(reject_modals)
        QTimer.singleShot(0, drive)
        try:
            if via == 'menu':
                action = window._drawing_verb_actions['revise']
                assert action.text().replace('&', '') == 'Revise…'
                action.trigger()
            else:
                preview = getattr(window._viewport, 'drawing_preview', None)
                assert preview is not None
                preview.verb_requested.emit('revise')
            for _ in range(30):
                qapp.processEvents()
        finally:
            _disarm(guard)
        dlg = seen.get('dlg')
        assert dlg is not None, seen
        assert isinstance(dlg, DrawingRevisionDialog)
        assert 'input' not in seen
    finally:
        _close_main_window(window)


@pytest.mark.xdist_group('app_chrome')
def test_dialog_screenshot_theme_no_leak(qapp, tmp_path):
    from PyQt6.QtCore import QEvent
    from PyQt6.QtGui import QPalette
    from PyQt6.QtWidgets import QApplication

    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.product_drawing_revision_dialog import DrawingRevisionDialog
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    from ._qt import shots_dir

    app = qapp
    previous_sheet = app.styleSheet()
    previous_palette = QPalette(app.palette())
    previous_theme = current_theme()
    dialog = None
    probe_sheet = previous_sheet
    try:
        app.setPalette(app.style().standardPalette())
        app.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        probe_sheet = application_stylesheet(PALETTE_A)
        app.setStyleSheet(probe_sheet)
        app.processEvents()
        dialog = DrawingRevisionDialog(drawing=_blank_drawing(), source=BLANK_SOURCE)
        dialog.set_description('Initial release')
        dialog.show()
        dialog.resize(420, max(dialog.height(), 1))
        qapp.processEvents()
        shot = Path(shots_dir(tmp_path)) / 'l17-add-revision-dialog.png'
        grabbed = dialog.grab()
        assert not grabbed.isNull()
        assert grabbed.save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        artifacts = Path('/opt/cursor/artifacts')
        try:
            artifacts.mkdir(parents=True, exist_ok=True)
            grabbed.save(str(artifacts / 'l17-add-revision-dialog.png'))
        except OSError:
            pass
    finally:
        snapshot_sheet = app.styleSheet()
        snapshot_palette = QPalette(app.palette())
        snapshot_theme = current_theme()
        _teardown(dialog)
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        app.processEvents()
        QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
        assert snapshot_sheet == probe_sheet
        assert snapshot_theme is PALETTE_A
        assert snapshot_palette == QPalette(app.style().standardPalette())
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme


@pytest.mark.parametrize('case', ['palette', 'menu'])
def test_a_finished_revise_leaves_no_failsafe_for_the_next_dialog(
        qapp, tmp_path, monkeypatch, case):
    """The failsafe a revise drive arms is stopped and gone when it returns.

    Checked on the guard itself (#4144 FU1), not through a dialog left open
    past the delay: another file's leftover on the same worker could close
    such a dialog, and the wait cost 5.5 s per case.
    """
    from PyQt6 import sip
    from PyQt6.QtCore import QEvent
    from PyQt6.QtWidgets import QApplication

    arm = _arm_failsafe
    armed = []

    def recording_arm(callback):
        guard = arm(callback)
        armed.append(guard)
        return guard

    disarm = _disarm
    disarmed = []

    def recording_disarm(guard):
        disarm(guard)
        # Before any event loop runs: deleteLater alone would leave the
        # timer running until DeferredDelete is flushed (#4149 FU-1).
        disarmed.append((guard, guard.isActive()))

    monkeypatch.setattr(sys.modules[__name__], '_arm_failsafe', recording_arm)
    monkeypatch.setattr(sys.modules[__name__], '_disarm', recording_disarm)
    if case == 'palette':
        test_e2e_palette_revise(qapp, tmp_path, monkeypatch, False)
    else:
        test_fresh_window_revise_opens_dialog(
            qapp, tmp_path, monkeypatch, 'menu')
    assert len(armed) == 1, 'the drive arms exactly one failsafe'
    guard = armed[0]
    assert [g for g, _ in disarmed] == [guard], (
        'the drive disarms its own failsafe exactly once')
    assert disarmed[0][1] is False, (
        'the failsafe was still running when its drive returned')
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    assert sip.isdeleted(guard) or not guard.isActive(), (
        'the failsafe is still armed after the drive returned')
    assert sip.isdeleted(guard), 'the app still owns the finished failsafe'
