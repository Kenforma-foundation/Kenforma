"""
tests/test_ui_l18_clear_tolerance.py
===================================
Ctrl+K Clear Tolerance… — discovery, emit, dialog, rebuild seam.

Qt-free pins run without a display. Qt tests drive the form under
``QT_QPA_PLATFORM=offscreen``. Fixtures are ordinary CAD source.
"""

from __future__ import annotations

import os
import subprocess
import sys
from types import SimpleNamespace

import pytest

from kenforma.drawing.annotation import Characteristic
from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import (
    COMMAND_REGISTRY,
    CommandSpec,
    filter_commands,
    spec_should_grey,
)
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_clear_tolerance import (
    CLEAR_TOLERANCE_CONTEXTS,
    CLEAR_TOLERANCE_GROUP,
    CLEAR_TOLERANCE_KEYWORDS,
    CLEAR_TOLERANCE_STEM,
    EVERY_ON_FACE_LABEL,
    KEY_CLEAR_TOLERANCE,
    NEED_TOLERANCE,
    PART_ONLY,
    TITLE_CLEAR_TOLERANCE,
    UNCHANGED,
    ClearToleranceSpec,
    added_status,
    apply_clear_tolerance,
    apply_clear_tolerance_to_window,
    bind_clear_tolerance,
    clear_tolerance_command_enabled,
    clear_tolerance_disabled_reason,
    emit_clear_tolerance_call,
    list_tolerance_rows,
    plan_clear_tolerance,
    preflight_clear_tolerance,
    summary_for,
    tolerance_row_label,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_clear_tolerance_dialog'
RUNNER_SEAM_ERROR = 'Execution error: l18 tolerance boom'
CLEAR_STATUS = (
    'The tolerance was not cleared: Execution error: l18 tolerance boom. '
    'The edit was rolled back. Close this dialog, then reopen Clear Tolerance…'
)
BOX_TOP_FLATNESS = 'Box.top — Flatness 0.05'
CLEAR_CALL = "part.clear_tolerance('Box.top', Characteristic.FLATNESS)"
CLEAR_EVERY_CALL = "part.clear_tolerance('Box.top')"
ADDED_FLATNESS = (
    "Added part.clear_tolerance('Box.top', Characteristic.FLATNESS) "
    'at line 31.'
)

BOX_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
from kenforma.drawing.annotation import Characteristic, ToleranceZone
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='box',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 40.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane)
def box_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(box_profile, depth=side, name='Box')
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS,
    ToleranceZone(0.05),
)
part.named_face('Box.side_0').tolerance(
    Characteristic.PERPENDICULARITY,
    ToleranceZone(0.1),
)
"""

_HEAD, _, _ = BOX_SOURCE.partition(
    "part.extrude(box_profile, depth=side, name='Box')\n")
_HEAD = _HEAD + "part.extrude(box_profile, depth=side, name='Box')\n"


def _body(extra: str) -> str:
    return _HEAD + extra


API_SOURCE = _HEAD.replace(
    "from kenforma.drawing.annotation import Characteristic, ToleranceZone\n",
    "",
) + """
def declare_top():
    import kenforma.drawing.annotation as ann
    part.named_face('Box.top').tolerance(
        ann.Characteristic.FLATNESS,
        ann.ToleranceZone(0.05),
    )

declare_top()
part.named_face('Box.side_0').as_datum('A')
"""

BARE_SOURCE = _HEAD

HELPER_LAST = _body("""
def declare_top():
    part.named_face('Box.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
declare_top()
""")

FOR_LAST = _body("""
for ch in (Characteristic.FLATNESS,):
    part.named_face('Box.top').tolerance(ch, ToleranceZone(0.05))
""")

IF_LAST = _body("""
if True:
    part.named_face('Box.top').tolerance(
        Characteristic.FLATNESS, ToleranceZone(0.05))
""")

MIXED_FACE = _body("""
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.05))
def extra():
    part.named_face('Box.top').tolerance(
        Characteristic.STRAIGHTNESS, ToleranceZone(0.02))
extra()
part.named_face('Box.side_0').tolerance(
    Characteristic.PERPENDICULARITY, ToleranceZone(0.1))
""")

PIN_G = _body("""
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.05))
for ch in (Characteristic.STRAIGHTNESS,):
    part.named_face('Box.top').tolerance(ch, ToleranceZone(0.02))
""")

SET_THEN_LATER = _body("""
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.05))
part.clear_tolerance('Box.top', Characteristic.FLATNESS)
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.1))
""")

ASSIGN_SOURCE = _body("""
x = part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.05))
""")

TWO_ON_FACE = _body("""
part.named_face('Box.top').tolerance(
    Characteristic.FLATNESS, ToleranceZone(0.05))
part.named_face('Box.top').tolerance(
    Characteristic.STRAIGHTNESS, ToleranceZone(0.02))
part.named_face('Box.side_0').tolerance(
    Characteristic.PERPENDICULARITY, ToleranceZone(0.1))
""")


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


def _spec(**kwargs) -> ClearToleranceSpec:
    values = dict(
        face_id='Box.top',
        characteristic=Characteristic.FLATNESS,
        every=False,
    )
    values.update(kwargs)
    return ClearToleranceSpec(**values)


def _ok_result(*, part=None, success=True, errors=()):
    return RunResult(
        file_path='',
        classification=Classification.UNCONTROLLED,
        success=success,
        run_time=0.0,
        part=part,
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


def _last_stmt(text: str) -> str:
    lines = [line for line in text.strip().split('\n') if line.strip()]
    return lines[-1] if lines else ''


def _leftover(line: int) -> str:
    return (
        f'Flatness on Box.top is still declared after line {line}. The edit '
        f'was rolled back. Check how Box.top declares Flatness in the editor, '
        f'then reopen Clear Tolerance…'
    )


class ClearHost:
    """Real SourceUndoStack plus the private host seams."""

    def __init__(self, source: str = BOX_SOURCE):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        messages, errors = [], []
        self._statusbar = SimpleNamespace(
            errors=errors,
            messages=messages,
            show_error=lambda m: errors.append(m),
            show_message=lambda m, **k: messages.append(m),
        )
        self._mate_result = None
        self._dirty = False

    def _replace_feature_source(self, after, *, label):
        if after == self._source:
            return True
        self.stack.as_feature().push(label, self._source, after)
        self._source = after
        self.writes.append(label)
        self._dirty = True
        return True

    def _run_now_after_edit(self):
        self.rebuilds += 1
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part

    def _feature_source_undo(self):
        return self.stack

    def undo(self):
        command = self.stack.undo()
        if command is None:
            return None
        self._source = command.before
        self._part = _run(self._source)
        self._last_part = self._part
        return command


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
    from ._ui_window import dispose_window, without_gl

    monkeypatch.setattr(
        KenformaMainWindow, '_settings',
        lambda self: QSettings(
            str(tmp_path / 'l18.ini'), QSettings.Format.IniFormat))
    with without_gl():
        built = KenformaMainWindow()
    built._auto_run_cb.setChecked(False)
    try:
        yield built
    finally:
        dispose_window(built)


def _load_source(window, source: str, part) -> str:
    window._editor.setText(source)
    window._last_part = part
    window._dirty = False
    window._update_title()
    return window._editor.text()


def _load_part(window, qapp, tmp_path, source, name='box.kenforma'):
    dest = tmp_path / name
    dest.write_text(source, encoding='utf-8')
    window.resize(1200, 800)
    window.show()
    _pump(qapp)
    window._load_file(dest)
    _pump(qapp)
    if getattr(window, '_last_part', None) is None:
        window._run_now_after_edit()
        _pump(qapp)
    return dest


def _arm_failing_runner(window, monkeypatch, before: str, part) -> None:
    def fake_run(src, **kwargs):
        if src != before:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)


def _pump(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


class TestLiterals:
    def test_spec_1_constants(self):
        assert KEY_CLEAR_TOLERANCE == 'clear_tolerance'
        assert TITLE_CLEAR_TOLERANCE == 'Clear Tolerance…'
        assert CLEAR_TOLERANCE_GROUP == 'Annotate'
        assert CLEAR_TOLERANCE_STEM == 'clear'
        assert CLEAR_TOLERANCE_CONTEXTS == frozenset(('part',))
        assert CLEAR_TOLERANCE_KEYWORDS == (
            'clear tolerance', 'remove tolerance', 'untolerance',
            'delete tolerance', 'gd&t', 'feature control frame',
        )
        assert EVERY_ON_FACE_LABEL == 'Every tolerance on this face'
        assert PART_ONLY == (
            'Clear Tolerance works on a part. Open the part file that '
            'declares the tolerance.')
        assert NEED_TOLERANCE == (
            'This part has no geometric tolerances. Declare one first '
            '(right-click a named face, Declare tolerance…).')
        assert UNCHANGED == (
            'The tolerance was not cleared: {error}. The edit was rolled back. '
            'Close this dialog, then reopen Clear Tolerance…')
        assert emit_clear_tolerance_call(_spec()) == CLEAR_CALL
        assert emit_clear_tolerance_call(_spec(every=True)) == CLEAR_EVERY_CALL
        assert summary_for(_spec()) == 'Cleared Flatness on Box.top'
        assert added_status(_spec(), 31) == ADDED_FLATNESS


class TestDiscovery:
    def test_exactly_one_clear_tolerance_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'clear_tolerance']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE_CLEAR_TOLERANCE
        assert cmd.spec.group == 'Annotate'
        assert cmd.spec.stem == 'clear'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == CLEAR_TOLERANCE_KEYWORDS
        assert cmd.origin.endswith('.cmd_48_clear_tolerance')
        specs = [row.spec for row in found] + list(COMMAND_REGISTRY)
        titles = [c.title for c in filter_commands('clear tolerance', specs)]
        assert titles[0] == 'Clear Tolerance…'
        ours = next(s for s in specs if s.key == KEY_CLEAR_TOLERANCE)
        recent = CommandSpec(
            'clear_recent', 'Clear Recent', ('clear recent',), group='File')
        ranked = [c.title for c in filter_commands('clear', (ours, recent))]
        assert ranked[0] == 'Clear Tolerance…'


class TestGreyRows:
    def test_part_only_need_tolerance_and_ready(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(),
        )
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(),
            _file_path=SimpleNamespace(suffix='.kendraw'))
        missing = SimpleNamespace(_last_part=None, _mate_result=None)
        bare = SimpleNamespace(_last_part=_run(BARE_SOURCE), _mate_result=None)
        ready = SimpleNamespace(_last_part=_run(BOX_SOURCE), _mate_result=None)
        assert clear_tolerance_disabled_reason(None) == PART_ONLY
        assert clear_tolerance_disabled_reason(assembly) == PART_ONLY
        assert clear_tolerance_disabled_reason(drawing) == PART_ONLY
        assert clear_tolerance_disabled_reason(missing) == NEED_TOLERANCE
        assert clear_tolerance_disabled_reason(bare) == NEED_TOLERANCE
        assert clear_tolerance_disabled_reason(ready) == ''
        assert clear_tolerance_command_enabled(ready) is True
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY_CLEAR_TOLERANCE)
        assert spec_should_grey(cmd.spec, assembly) is True
        assert spec_should_grey(cmd.spec, bare) is True
        assert spec_should_grey(cmd.spec, ready) is False
        from kenforma.ui.command_palette import bind_catalog
        drawing_rows = bind_catalog(SimpleNamespace(), context='drawing')
        assert all(row.spec.key != KEY_CLEAR_TOLERANCE for row in drawing_rows)


class TestEmit:
    def test_combo_row_and_always_append(self):
        part = _run(BOX_SOURCE)
        labels = [row[0] for row in list_tolerance_rows(part)]
        assert labels[0] == BOX_TOP_FLATNESS
        assert labels[1] == 'Box.side_0 — Perpendicularity 0.1'
        assert tolerance_row_label(part.tolerances[0]) == BOX_TOP_FLATNESS
        edit = apply_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert edit.summary == 'Cleared Flatness on Box.top'
        assert _last_stmt(edit.text) == CLEAR_CALL
        rebuilt = KenformaRunner().run_source(edit.text)
        assert [t.face_id for t in rebuilt.part.tolerances] == ['Box.side_0']

    def test_every_and_cases_c_g(self):
        every = apply_clear_tolerance(TWO_ON_FACE, _spec(every=True))
        assert isinstance(every, SourceEdit), every
        assert _last_stmt(every.text) == CLEAR_EVERY_CALL
        rebuilt = KenformaRunner().run_source(every.text)
        assert [t.face_id for t in rebuilt.part.tolerances] == ['Box.side_0']

        for source in (HELPER_LAST, FOR_LAST, IF_LAST):
            edit = apply_clear_tolerance(source, _spec())
            assert _last_stmt(edit.text) == CLEAR_CALL
            rebuilt = KenformaRunner().run_source(edit.text)
            assert list(rebuilt.part.tolerances) == []

        mixed = apply_clear_tolerance(MIXED_FACE, _spec(every=True))
        assert _last_stmt(mixed.text) == CLEAR_EVERY_CALL
        pin_g = apply_clear_tolerance(PIN_G, _spec(every=True))
        assert _last_stmt(pin_g.text) == CLEAR_EVERY_CALL
        rebuilt = KenformaRunner().run_source(pin_g.text)
        assert list(rebuilt.part.tolerances) == []

        later = apply_clear_tolerance(SET_THEN_LATER, _spec())
        assert later.text.rfind('ToleranceZone(0.1)') < later.text.rfind(
            CLEAR_CALL)
        assign = apply_clear_tolerance(ASSIGN_SOURCE, _spec())
        assert "x = part.named_face('Box.top').tolerance(" in assign.text

    def test_api_path_inserts_import(self):
        edit = apply_clear_tolerance(API_SOURCE, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert edit.text.count(CLEAR_CALL) == 1
        assert edit.text.count(
            'from kenforma.drawing.annotation import Characteristic') == 1
        rebuilt = KenformaRunner().run_source(edit.text)
        assert list(rebuilt.part.tolerances) == []


class TestPreflight:
    def test_reruns_edited_source_not_deepcopy(self, monkeypatch):
        seen = []
        real = KenformaRunner.run_source

        def spy(self, source, *a, **k):
            seen.append(source)
            return real(self, source, *a, **k)

        monkeypatch.setattr(KenformaRunner, 'run_source', spy)
        edit = apply_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(edit, SourceEdit), edit
        assert any(CLEAR_CALL in text for text in seen)
        assert preflight_clear_tolerance(BOX_SOURCE, _spec()) == ''

    def test_leftover_after_rerun_names_the_line(self, monkeypatch):
        part = _run(BOX_SOURCE)
        planned = plan_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(planned, SourceEdit)

        def stale(self, source, *a, **k):
            return _ok_result(part=part)

        monkeypatch.setattr(KenformaRunner, 'run_source', stale)
        result = apply_clear_tolerance(BOX_SOURCE, _spec())
        assert isinstance(result, Refusal)
        assert str(result) == (
            'Flatness on Box.top would still be declared. Nothing was written. '
            'Check how Box.top declares Flatness in the editor, then reopen '
            'Clear Tolerance…')
        assert 'line ' not in str(result)
        assert preflight_clear_tolerance(BOX_SOURCE, _spec()) == str(result)


class TestWindowSeam:
    def test_failed_rebuild_preserves_bytes_and_dirty(
            self, window, tmp_path, monkeypatch):
        from ._ui_auto_off_no_save import arm_dirty_named, count_saves

        part = _run(BOX_SOURCE)
        before = _load_source(window, BOX_SOURCE, part)
        _arm_failing_runner(window, monkeypatch, before, part)
        saves = count_saves(window, monkeypatch)
        refused = apply_clear_tolerance_to_window(window, _spec())
        assert isinstance(refused, Refusal)
        assert _status_error(window) == CLEAR_STATUS
        assert window._editor.text().encode() == before.encode()
        assert window._dirty is False
        assert saves == []

        arm_dirty_named(window, tmp_path, BOX_SOURCE, name='box.kenforma')
        window._last_part = part
        before = window._editor.text()
        _arm_failing_runner(window, monkeypatch, before, part)
        saves = count_saves(window, monkeypatch)
        refused = apply_clear_tolerance_to_window(window, _spec())
        assert isinstance(refused, Refusal)
        assert _status_error(window) == CLEAR_STATUS
        assert window._editor.text() == before
        assert window._dirty is True
        assert saves == []

    def test_leftover_after_rebuild_rolls_back(self, window, monkeypatch):
        part = _run(BOX_SOURCE)
        before = _load_source(window, BOX_SOURCE, part)
        planned = plan_clear_tolerance(BOX_SOURCE, _spec())

        def stale(src, **k):
            return _ok_result(part=part, success=True)

        monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', stale)
        refused = apply_clear_tolerance_to_window(window, _spec())
        assert isinstance(refused, Refusal)
        assert str(refused) == _leftover(planned.call_line)
        assert _status_error(window) == str(refused)
        assert window._editor.text() == before


def test_ctor_resize_is_not_a_user_width_request(qapp):
    """Fails if ClearToleranceDialog's ctor resize is left as a user
    width request (#4204 x #4199, same as Mounting Boss)."""
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    dlg = ClearToleranceDialog(source='', part=None)
    try:
        assert dlg._requested_width is None
    finally:
        _teardown(dlg)


def test_dialog_commit_one_undo(qapp):
    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    host = ClearHost()
    before = host._source.encode()
    dlg = ClearToleranceDialog(window=host)
    try:
        dlg.show()
        qapp.processEvents()
        assert dlg.selected_label() == BOX_TOP_FLATNESS
        assert dlg.every_on_face() is False
        assert dlg.commit() is True
        assert host.writes == ['Cleared Flatness on Box.top']
        assert host.rebuilds == 1
        assert [t.face_id for t in host._last_part.tolerances] == ['Box.side_0']
        assert any(m.startswith(
            "Added part.clear_tolerance('Box.top', Characteristic.FLATNESS) "
            'at line ') for m in host._statusbar.messages)
        host.undo()
        assert host._source.encode() == before
    finally:
        _teardown(dlg)


def test_note_shrinks_dialog_height(qapp):
    from PyQt6.QtGui import QFont

    from kenforma.ui.product_clear_tolerance_dialog import ClearToleranceDialog

    dlg = ClearToleranceDialog(source=BOX_SOURCE, part=_run(BOX_SOURCE))
    try:
        font = QFont(dlg.font())
        font.setPixelSize(16)
        dlg.setFont(font)
        dlg.show()
        dlg.resize(400, dlg.sizeHint().height())
        qapp.processEvents()
        baseline = dlg.height()
        dlg.set_status(NEED_TOLERANCE)
        qapp.processEvents()
        assert dlg.height() > baseline
        dlg.set_status('')
        qapp.processEvents()
        assert abs(dlg.height() - baseline) <= 2
        assert dlg._note.minimumHeight() == 0
        assert dlg._note.height() < 40

        font.setPointSize(14)
        dlg.setFont(font)
        dlg.resize(280, dlg.sizeHint().height())
        qapp.processEvents()
        dlg.set_status(NEED_TOLERANCE)
        qapp.processEvents()
        dlg.set_status('')
        qapp.processEvents()
        assert dlg._note.height() < 126
        assert dlg.height() < 200
    finally:
        _teardown(dlg)


@pytest.fixture
def _default_chrome(qapp):
    """The width pin starts from the platform font and no app sheet.

    The dialog's own sheet keeps its setFont(14 pt) off the combo, so the
    combo draws in the app font. An earlier app_chrome test on the same hw
    worker that leaves a 14 pt app font behind made the 280 px row elide
    ('Box.top — Fla…'). Put back what was found, not a default.
    """
    from PyQt6.QtGui import QFont, QFontDatabase

    font, sheet = QFont(qapp.font()), qapp.styleSheet()
    qapp.setFont(QFontDatabase.systemFont(
        QFontDatabase.SystemFont.GeneralFont))
    qapp.setStyleSheet('')
    try:
        yield
    finally:
        qapp.setStyleSheet(sheet)
        qapp.setFont(font)


@pytest.mark.parametrize('width', [520, 400, 280])
def test_combo_visible_width_at_14pt(
        _default_chrome, window, qapp, tmp_path, width):
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QFont, QFontMetrics
    from PyQt6.QtWidgets import QSizePolicy

    from kenforma.ui.product_clear_tolerance_dialog import (
        open_clear_tolerance_dialog,
    )

    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    dlg = open_clear_tolerance_dialog(window, exec_dialog=False)
    try:
        font = QFont(dlg.font())
        font.setPointSize(14)
        dlg.setFont(font)
        dlg.show()
        dlg.resize(width, max(dlg.height(), 220))
        qapp.processEvents()
        combo = dlg._combo
        assert combo.isVisible()
        assert combo.width() >= 120, combo.width()
        text = combo.currentText()
        metrics = QFontMetrics(combo.font())
        assert metrics.elidedText(
            text, Qt.TextElideMode.ElideRight, combo.width()) == text
        combo.setSizePolicy(
            QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        combo.updateGeometry()
        dlg.resize(width, dlg.height())
        qapp.processEvents()
        assert combo.width() < 120, combo.width()
    finally:
        _teardown(dlg, window)


# The leak the fixture exists for, planted before it runs: a class
# fixture is set up before the function-scoped _default_chrome, as a leak
# from another file on the worker is.
_CHROME_LEAKS = {
    'font_14pt': ('font', 14),
    'sheet_14pt': ('sheet', '* { font-size: 14pt; }'),
}


def _leak_in_place(app, kind, value):
    if kind == 'font':
        return app.font().pointSize() == value
    return app.styleSheet() == value


@pytest.fixture(scope='class', params=sorted(_CHROME_LEAKS))
def _leaked_chrome(request):
    _require_qt()
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    font, sheet = QFont(app.font()), app.styleSheet()
    kind, value = _CHROME_LEAKS[request.param]
    if kind == 'font':
        leaked = QFont(app.font())
        leaked.setPointSize(value)
        app.setFont(leaked)
    else:
        app.setStyleSheet(value)
    try:
        # A plant that does nothing cannot leave the pins green.
        assert _leak_in_place(app, kind, value)
        yield request.param
        # _default_chrome put back what it found.
        assert _leak_in_place(app, kind, value)
    finally:
        app.setStyleSheet(sheet)
        app.setFont(font)


class TestComboWidthAfterAChromeLeak:
    def test_combo_visible_width_at_14pt_280(
            self, _leaked_chrome, _default_chrome, window, qapp, tmp_path):
        test_combo_visible_width_at_14pt(
            _default_chrome, window, qapp, tmp_path, 280)

    def test_pin_starts_from_default_chrome(
            self, _leaked_chrome, _default_chrome, qapp):
        from PyQt6.QtGui import QFontDatabase

        assert qapp.styleSheet() == ''
        assert qapp.font() == QFontDatabase.systemFont(
            QFontDatabase.SystemFont.GeneralFont)


class TestImportHygiene:
    def test_cmd_48_import_leaves_dialog_qt_and_runner_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_48_clear_tolerance\n'
            'assert "kenforma.ui.product_clear_tolerance_dialog" '
            'not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
            'assert "kenforma.runner" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False,
        )
        assert proc.returncode == 0, proc.stderr

    def test_bind_does_not_import_dialog(self):
        sys.modules.pop(DIALOG, None)
        trigger = bind_clear_tolerance(SimpleNamespace())
        assert callable(trigger)
        assert DIALOG not in sys.modules


@pytest.mark.parametrize('cache', ['cache_ckpt_on', 'cache_off'])
def test_probe_e2e(window, qapp, tmp_path, monkeypatch, cache):
    from PyQt6.QtCore import QTimer, Qt
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QDialog
    import kenforma.ui.runner as kur
    from ._ui_auto_off_no_save import count_saves
    from ._ui_window import present_active, focus_for_keys

    if cache == 'cache_ckpt_on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
    _load_part(window, qapp, tmp_path, BOX_SOURCE)
    assert [t.face_id for t in window._last_part.tolerances] == [
        'Box.top', 'Box.side_0']
    before = window._editor.text()
    runs, writes, loads = [], [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    real_load = window._viewport.load_part
    window._viewport.load_part = (
        lambda *a, **k: (loads.append(1), real_load(*a, **k))[1])
    saves = count_saves(window, monkeypatch)
    window._open_command_palette()
    _pump(qapp)
    pal = window._command_palette
    QTest.keyClicks(pal._query, 'clear tolerance')
    _pump(qapp)
    assert pal.visible_titles()[0] == 'Clear Tolerance…'
    seen = {}

    def failsafe():
        for w in QApplication.topLevelWidgets():
            if isinstance(w, QDialog) and w.isVisible():
                seen['failsafe'] = type(w).__name__
                w.reject()

    def drive():
        dlg = getattr(window, '_clear_tolerance_dialog', None)
        seen['dlg'] = type(dlg).__name__ if dlg else None
        if dlg is None:
            return
        seen['rows'] = [
            dlg._combo.itemText(i) for i in range(dlg._combo.count())]
        dlg._combo.setFocus()
        QTest.keyClick(dlg._combo, Qt.Key.Key_Home)
        _pump(qapp, 2)
        seen['label'] = dlg.selected_label()
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['committed'] = dlg.committed
    from ._failsafe import owned_failsafe
    with owned_failsafe(failsafe):
        QTimer.singleShot(0, drive)
        QTest.keyClick(pal._query, Qt.Key.Key_Return)
        _pump(qapp, 20)
    assert seen.get('dlg') == 'ClearToleranceDialog' and 'failsafe' not in seen
    assert seen['rows'] == [
        'Box.top — Flatness 0.05', 'Box.side_0 — Perpendicularity 0.1']
    assert seen['label'] == BOX_TOP_FLATNESS and seen['committed'] is True
    assert writes == ['Cleared Flatness on Box.top']
    assert len(runs) == 1 and len(loads) >= 1 and saves == []
    text = window._editor.text()
    assert CLEAR_CALL in text and _last_stmt(text) == CLEAR_CALL
    assert [t.face_id for t in window._last_part.tolerances] == ['Box.side_0']
    present_active(window)
    focus_for_keys(window, window._viewport)
    window._refresh_undo_redo_actions()
    _pump(qapp)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp, 12)
    rows = [(t.face_id, t.characteristic.name)
            for t in window._last_part.tolerances]
    assert window._editor.text().encode() == before.encode()
    assert rows == [('Box.top', 'FLATNESS'), ('Box.side_0', 'PERPENDICULARITY')]


def test_probe_checkbox_every_on_face(window, qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    import kenforma.ui.runner as kur
    from kenforma.ui.product_clear_tolerance_dialog import (
        open_clear_tolerance_dialog,
    )
    from ._ui_auto_off_no_save import count_saves

    _load_part(window, qapp, tmp_path, TWO_ON_FACE, name='two.kenforma')
    before = window._editor.text()
    before_rows = [
        (t.face_id, t.characteristic.name) for t in window._last_part.tolerances]
    writes, runs = [], []
    real_run = kur.run_editor_buffer
    monkeypatch.setattr(
        kur, 'run_editor_buffer',
        lambda *a, **k: (runs.append(1), real_run(*a, **k))[1])
    real_write = window._replace_feature_source
    window._replace_feature_source = (
        lambda *a, **k: (writes.append(k.get('label')), real_write(*a, **k))[1]
    )
    saves = count_saves(window, monkeypatch)
    dlg = open_clear_tolerance_dialog(window, exec_dialog=False)
    try:
        dlg.show()
        _pump(qapp)
        assert dlg.every_on_face() is False
        dlg._every.setFocus()
        QTest.keyClick(dlg._every, Qt.Key.Key_Space)
        _pump(qapp, 2)
        assert dlg.every_on_face() is True
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp, 10)
        assert dlg.committed is True, dlg.last_error
        assert writes == ['Cleared every tolerance on Box.top']
        assert len(runs) == 1 and saves == []
        assert CLEAR_EVERY_CALL in window._editor.text()
        assert [t.face_id for t in window._last_part.tolerances] == ['Box.side_0']
        window._undo()
        _pump(qapp, 8)
        assert window._editor.text().encode() == before.encode()
        rows = [(t.face_id, t.characteristic.name)
                for t in window._last_part.tolerances]
        assert rows == before_rows
    finally:
        _teardown(dlg, window)


def test_probe_helper_last_clears(window, qapp, tmp_path):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from kenforma.ui.product_clear_tolerance_dialog import (
        open_clear_tolerance_dialog,
    )

    _load_part(window, qapp, tmp_path, HELPER_LAST, name='h.kenforma')
    dlg = open_clear_tolerance_dialog(window, exec_dialog=False)
    try:
        dlg.show()
        _pump(qapp)
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        _pump(qapp, 10)
        rows = [(t.face_id, t.characteristic.name)
                for t in window._last_part.tolerances]
        assert dlg.committed is True and rows == [], (dlg.last_error, rows)
        assert _last_stmt(window._editor.text()) == CLEAR_CALL
    finally:
        _teardown(dlg, window)
