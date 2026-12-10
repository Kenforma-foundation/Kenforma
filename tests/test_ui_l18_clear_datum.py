"""
tests/test_ui_l18_clear_datum.py
================================
Ctrl+K Clear Datum… — discovery, emit, dialog, rebuild seam.

Always-append ``part.clear_datum`` at end of script. Qt-free pins run
without a display. Real-window e2e uses Ctrl+K / OK / Ctrl+Z.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.runner import Classification, KenformaRunner, RunResult
from kenforma.ui.picking import Refusal
from kenforma.ui.primary_chrome import spec_should_grey
from kenforma.ui.product_command_loader import (
    _clear_product_command_cache,
    discover_product_commands,
)
from kenforma.ui.product_clear_datum import (
    ADDED_LINE,
    CTX,
    GROUP,
    KEY_CLEAR_DATUM,
    KEYWORDS,
    NEED_DATUM,
    PART_ONLY,
    STILL_PRESENT,
    TARGETS_LEFT,
    TITLE,
    UNCHANGED,
    added_line_message,
    apply_clear_datum,
    apply_clear_datum_to_window,
    clear_datum_command_enabled,
    clear_datum_disabled_reason,
    datum_combo_label,
    emit_clear_datum_call,
    letter_key,
    preflight_clear_datum,
    rebuild_failed_message,
    remaining_after_clear,
    targets_note,
    used_by_tolerance_message,
)
from kenforma.ui.sketch_emit import SourceEdit
from kenforma.ui.source_undo import SourceUndoStack


DIALOG = 'kenforma.ui.product_clear_datum_dialog'
RUNNER_SEAM_ERROR = 'Execution error: l18 datum boom'
USED_A_BOX_SIDE_1 = (
    'Datum A is used by the Perpendicularity tolerance on Box.side_1. '
    'Clear that tolerance first, then clear the datum.'
)
USED_A_TWO = (
    'Datum A is used by the Perpendicularity tolerance on Box.side_1 and '
    'the Position tolerance on Box.top. '
    'Clear those tolerances first, then clear the datum.'
)
TOL_IMPORT = (
    'from kenforma.drawing.annotation import Characteristic, ToleranceZone\n'
)

BOX_SOURCE = """\
# Classification: UNCONTROLLED
from kenforma.color import ColorRegistry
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
part.named_face('Box.top').as_datum('A')
part.named_face('Box.top').datum_target(1)
part.named_face('Box.side_0').as_datum('B')
"""

BARE_SOURCE = BOX_SOURCE.split("part.named_face('Box.top').as_datum('A')")[0]


def _run(source: str):
    result = KenformaRunner().run_source(source)
    assert result.success and result.part is not None, list(result.errors or [])
    return result.part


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
    return raw[2:] if raw.startswith('✗ ') else raw


def _teardown(dialog, window=None) -> None:
    from ._ui_window import teardown_dialog
    teardown_dialog(dialog, window)


def _append_line(source: str, call: str = "part.clear_datum('A')") -> int:
    body = source if source.endswith('\n') else source + '\n'
    return body.count('\n') + 1


def _with_tol(datums, extra=''):
    src = BOX_SOURCE.replace(
        'from kenforma.units import UnitSystem, mm\n',
        'from kenforma.units import UnitSystem, mm\n' + TOL_IMPORT)
    return src + (
        "part.named_face('Box.side_1').tolerance(\n"
        '    Characteristic.PERPENDICULARITY, ToleranceZone(0.1), '
        f'datums={datums!r})\n' + extra)


class ClearHost:
    def __init__(self, source: str = BOX_SOURCE):
        self._source = source
        self._part = _run(source)
        self._last_part = self._part
        self.stack = SourceUndoStack()
        self.rebuilds = 0
        self.writes: list[str] = []
        self.replace_ok = True
        self._editor = SimpleNamespace(
            text=lambda: self._source,
            setText=lambda t: setattr(self, '_source', t),
        )
        self._statusbar = SimpleNamespace(
            errors=[],
            messages=[],
            show_error=lambda m: self._statusbar.errors.append(m),
            show_message=lambda m, error=False: self._statusbar.messages.append(m),
        )
        self._mate_result = None
        self._file_path = None
        self._dirty = False

    def _update_title(self):
        return None

    def _feature_source_undo(self):
        return self.stack

    def _replace_feature_source(self, after, *, label):
        if not self.replace_ok:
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
        result = KenformaRunner().run_source(self._source)
        if not result.success or result.part is None:
            raise ValueError('\n'.join(result.errors or ['rebuild failed']))
        self._part = result.part
        self._last_part = result.part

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
    from ._qt import require_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_qt(allow_module_level=False)
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    from ._qt import require_editor_qt
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window, without_gl

    def _settings(self):
        return QSettings(
            str(tmp_path / 'l18-clear-datum.ini'), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda source, **k: _ok_result())
    with without_gl():
        built = KenformaMainWindow()
    built._refresh_overlay_lines = lambda: None
    built._auto_run_cb.setChecked(False)
    viewport = built._viewport
    viewport.load_part = lambda *a, **k: None
    yield built
    dispose_window(built)


def _pump(qapp, n=5):
    for _ in range(n):
        qapp.processEvents()


def _row_item(pal, key: str):
    for index, row in enumerate(pal._visible):
        if row.spec.key == key:
            return pal._list.item(index), row
    raise AssertionError(f'no row {key!r}')


class TestLiterals:
    def test_spec_constants(self):
        assert KEY_CLEAR_DATUM == 'clear_datum'
        assert TITLE == 'Clear Datum…'
        assert KEYWORDS == (
            'clear datum', 'remove datum', 'delete datum',
            'undeclare datum', 'datum',
        )
        assert 'delete datum' in KEYWORDS and 'remove datum' in KEYWORDS
        assert GROUP == 'Annotate' and CTX == 'part'
        assert PART_ONLY == (
            'Clear Datum works on a part. Open the part file that declares the datum.')
        assert NEED_DATUM == (
            'This part has no datums. Mark a face as a datum first '
            '(right-click a named face, Mark as datum…).')
        assert UNCHANGED == 'The datum was not cleared.'
        assert ADDED_LINE == 'Added {call} at line {line}.'
        assert STILL_PRESENT == (
            'The datum was not cleared. {call} at line {line} did not remove '
            'datum {letter}.')
        assert TARGETS_LEFT == (
            'The datum was not cleared. {call} at line {line} did not remove '
            'the datum target(s) for {letter}.')
        assert 'Added {' not in STILL_PRESENT
        assert 'Added {' not in TARGETS_LEFT
        assert emit_clear_datum_call('A') == "part.clear_datum('A')"
        assert emit_clear_datum_call('a') == "part.clear_datum('A')"
        assert letter_key('a') == 'A'
        assert datum_combo_label('A', 'Box.top') == 'A — Box.top'
        assert USED_A_BOX_SIDE_1 == (
            'Datum A is used by the Perpendicularity tolerance on Box.side_1. '
            'Clear that tolerance first, then clear the datum.')


class TestDiscovery:
    def test_exactly_one_clear_datum_row(self):
        _clear_product_command_cache()
        found = discover_product_commands(force=True)
        rows = [cmd for cmd in found if cmd.spec.key == 'clear_datum']
        assert len(rows) == 1
        cmd = rows[0]
        assert cmd.spec.title == TITLE
        assert cmd.spec.group == 'Annotate'
        assert cmd.spec.contexts == frozenset(('part',))
        assert cmd.spec.keywords == KEYWORDS
        assert cmd.origin.endswith('.cmd_47_clear_datum')


def test_hidden_in_assembly_and_drawing():
    from kenforma.ui.command_palette import bind_catalog

    drawing = bind_catalog(SimpleNamespace(), context='drawing')
    assert all(row.spec.key != KEY_CLEAR_DATUM for row in drawing)
    assembly_window = SimpleNamespace(
        _mate_result=SimpleNamespace(assembly=object()),
        _last_part=object(),
        _file_path=None,
    )
    assembly = bind_catalog(assembly_window, context='assembly')
    rows = [row for row in assembly if row.spec.key == KEY_CLEAR_DATUM]
    if rows:
        assert spec_should_grey(rows[0].spec, assembly_window) is True
        assert clear_datum_disabled_reason(assembly_window) == PART_ONLY


class TestGreyRows:
    def test_assembly_drawing_and_need_datum(self):
        assembly = SimpleNamespace(
            _mate_result=SimpleNamespace(assembly=object()),
            _last_part=object(), _file_path=None)
        drawing = SimpleNamespace(
            _mate_result=None, _last_part=object(), _file_path='sheet.kendraw')
        bare = SimpleNamespace(
            _last_part=_run(BARE_SOURCE), _mate_result=None, _file_path=None)
        ready = SimpleNamespace(
            _last_part=_run(BOX_SOURCE), _mate_result=None, _file_path=None)
        assert clear_datum_disabled_reason(None) == PART_ONLY
        assert clear_datum_disabled_reason(assembly) == PART_ONLY
        assert clear_datum_disabled_reason(drawing) == PART_ONLY
        assert clear_datum_disabled_reason(bare) == NEED_DATUM
        assert clear_datum_command_enabled(bare) is False
        assert clear_datum_disabled_reason(ready) == ''
        cmd = next(
            c for c in discover_product_commands()
            if c.spec.key == KEY_CLEAR_DATUM)
        assert spec_should_grey(cmd.spec, ready) is False


class TestEmit:
    def test_appends_at_end_keeps_literals(self):
        source = BOX_SOURCE
        part = _run(source)
        line = _append_line(source)
        edit = apply_clear_datum(source, 'A', part=part)
        assert isinstance(edit, SourceEdit), edit
        assert edit.call_line == line
        assert edit.summary == added_line_message("part.clear_datum('A')", line)
        assert edit.summary == f"Added part.clear_datum('A') at line {line}."
        assert edit.text.endswith("part.clear_datum('A')\n")
        assert "as_datum('A')" in edit.text
        assert 'datum_target(1)' in edit.text
        assert "as_datum('B')" in edit.text
        rebuilt = _run(edit.text)
        assert sorted(rebuilt.datums) == ['B']
        assert rebuilt.datum_targets == ()
        assert remaining_after_clear(
            rebuilt, 'A', call="part.clear_datum('A')", line=line) == ''

    def test_literal_plus_later_loop(self):
        source = BOX_SOURCE + (
            "for face in ('Box.top',):\n"
            "    part.named_face(face).as_datum('A')\n")
        part = _run(source)
        edit = apply_clear_datum(source, 'A', part=part)
        assert isinstance(edit, SourceEdit)
        assert edit.text.endswith("part.clear_datum('A')\n")
        rebuilt = _run(edit.text)
        assert 'A' not in rebuilt.datums
        assert sorted(rebuilt.datums) == ['B']

    def test_set_clear_set(self):
        source = (
            BARE_SOURCE
            + "part.named_face('Box.top').as_datum('A')\n"
            + "part.clear_datum('A')\n"
            + "part.named_face('Box.side_0').as_datum('A')\n"
            + "part.named_face('Box.top').as_datum('B')\n")
        part = _run(source)
        assert sorted(part.datums) == ['A', 'B']
        assert part.datums['A'].face_id == 'Box.side_0'
        edit = apply_clear_datum(source, 'A', part=part)
        rebuilt = _run(edit.text)
        assert sorted(rebuilt.datums) == ['B']

    def test_later_datums_read(self):
        source = BOX_SOURCE + "_held = part.datums['A']\n"
        part = _run(source)
        edit = apply_clear_datum(source, 'A', part=part)
        rebuilt = _run(edit.text)
        assert 'A' not in rebuilt.datums
        assert "_held = part.datums['A']" in edit.text

    def test_as_datum_semicolon_same_line(self):
        source = (
            BARE_SOURCE
            + "part.named_face('Box.top').as_datum('A'); "
            + "part.named_face('Box.side_0').as_datum('B')\n")
        part = _run(source)
        edit = apply_clear_datum(source, 'A', part=part)
        assert "as_datum('A'); part.named_face('Box.side_0').as_datum('B')" in edit.text
        rebuilt = _run(edit.text)
        assert sorted(rebuilt.datums) == ['B']

    def test_assignment_as_datum(self):
        source = (
            BARE_SOURCE
            + "face = part.named_face('Box.top').as_datum('A')\n"
            + "part.named_face('Box.side_0').as_datum('B')\n")
        part = _run(source)
        edit = apply_clear_datum(source, 'A', part=part)
        assert "face = part.named_face('Box.top').as_datum('A')" in edit.text
        assert edit.text.endswith("part.clear_datum('A')\n")
        assert sorted(_run(edit.text).datums) == ['B']

    def test_targets_on_other_faces_and_per_face_count(self):
        source = (
            BOX_SOURCE
            + "part.named_face('Box.top').datum_target(2)\n"
            + "part.named_face('Box.side_0').datum_target(1)\n")
        part = _run(source)
        assert targets_note(part, 'A') == (
            'Also clears 2 datum target(s) on Box.top: A1, A2')
        assert targets_note(part, 'B') == (
            'Also clears 1 datum target(s) on Box.side_0: B1')
        edit = apply_clear_datum(source, 'A', part=part)
        rebuilt = _run(edit.text)
        assert 'A' not in rebuilt.datums
        assert [t.label for t in rebuilt.datum_targets] == ['B1']

    def test_lower_case_normalised(self):
        part = _run(BOX_SOURCE)
        edit = apply_clear_datum(BOX_SOURCE, 'a', part=part)
        assert isinstance(edit, SourceEdit)
        assert "part.clear_datum('A')" in edit.text
        assert "part.clear_datum('a')" not in edit.text
        assert _run(edit.text).datums.get('A') is None


def test_ctor_resize_is_not_a_user_width_request(qapp):
    """Fails if ClearDatumDialog's ctor resize is left as a user width
    request (#4204 x #4199, same as Mounting Boss)."""
    from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog

    dlg = ClearDatumDialog(source='', part=None)
    try:
        assert dlg._requested_width is None
    finally:
        _teardown(dlg)


class TestUsedByTolerance:
    def test_literal_and_ok_disabled(self, qapp):
        from kenforma.drawing.annotation import Characteristic
        from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog

        fake = SimpleNamespace(
            face_id='Box.side_1',
            datums=(SimpleNamespace(letter='A'),),
            composite_datums=(),
            characteristic=Characteristic.PERPENDICULARITY,
        )
        assert used_by_tolerance_message('A', (fake,)) == USED_A_BOX_SIDE_1
        host = ClearHost()
        host._last_part = SimpleNamespace(
            datums={'A': SimpleNamespace(letter='A', face_id='Box.top')},
            datum_targets=(),
            tolerances=(fake,),
        )
        before = host._source.encode()
        dlg = ClearDatumDialog(window=host, part=host._last_part)
        dlg.show()
        qapp.processEvents()
        assert dlg.last_error == USED_A_BOX_SIDE_1
        assert dlg._ok.isEnabled() is False
        assert dlg.commit() is False
        assert host._source.encode() == before
        _teardown(dlg)

    def test_real_part_then_remove_tolerance(self):
        from kenforma.drawing.annotation import Characteristic, ToleranceZone

        source = _with_tol(('A',))
        part = _run(source)
        msg = used_by_tolerance_message('A', part.tolerances)
        assert msg == USED_A_BOX_SIDE_1
        assert preflight_clear_datum(part, 'A') == USED_A_BOX_SIDE_1
        refused = apply_clear_datum(source, 'A', part=part)
        assert isinstance(refused, Refusal)
        assert str(refused) == USED_A_BOX_SIDE_1
        fixed = source.split("part.named_face('Box.side_1').tolerance(")[0]
        rebuilt = _run(fixed)
        assert rebuilt.tolerances == ()
        edit = apply_clear_datum(fixed, 'A', part=rebuilt)
        assert isinstance(edit, SourceEdit)
        assert 'A' not in _run(edit.text).datums

    def test_plural_and_composite(self):
        from kenforma.drawing.annotation import Characteristic, ToleranceZone

        perp = SimpleNamespace(
            face_id='Box.side_1',
            datums=(SimpleNamespace(letter='A'),),
            composite_datums=(),
            characteristic=Characteristic.PERPENDICULARITY,
        )
        pos = SimpleNamespace(
            face_id='Box.top',
            datums=(SimpleNamespace(letter='B'),),
            composite_datums=(SimpleNamespace(letter='A'),),
            characteristic=Characteristic.POSITION,
        )
        assert used_by_tolerance_message('A', (perp, pos)) == USED_A_TWO
        source = (
            BOX_SOURCE.replace(
                'from kenforma.units import UnitSystem, mm\n',
                'from kenforma.units import UnitSystem, mm\n' + TOL_IMPORT)
            + "part.named_face('Box.side_1').tolerance(\n"
            "    Characteristic.PERPENDICULARITY, ToleranceZone(0.1), datums=('A',))\n"
            + "part.named_face('Box.top').tolerance(\n"
            "    Characteristic.POSITION, ToleranceZone(0.2, diametral=True),\n"
            "    datums=('A', 'B'), composite=ToleranceZone(0.1, diametral=True),\n"
            "    composite_datums=('A',))\n")
        part = _run(source)
        assert 'A' in used_by_tolerance_message('A', part.tolerances)
        assert 'composite' in source


class TestPreflightFailClosed:
    def test_noop_clear_and_deepcopy_raise(self):
        class Stuck:
            datums = {'A': SimpleNamespace(letter='A', face_id='Box.top')}
            datum_targets = ()
            tolerances = ()

            def clear_datum(self, letter):
                return None

        stuck = Stuck()
        before = BOX_SOURCE.encode()
        refused = apply_clear_datum(BOX_SOURCE, 'A', part=stuck)
        assert isinstance(refused, Refusal)
        assert str(refused) == UNCHANGED
        assert BOX_SOURCE.encode() == before
        assert preflight_clear_datum(stuck, 'A') == UNCHANGED

        class Boom:
            datums = {'A': SimpleNamespace(letter='A', face_id='Box.top')}
            tolerances = ()

            def __deepcopy__(self, memo):
                raise RuntimeError('l18 deepcopy boom')

        msg = preflight_clear_datum(Boom(), 'A')
        assert msg == f'{UNCHANGED} l18 deepcopy boom'
        boom_refused = apply_clear_datum(BOX_SOURCE, 'A', part=Boom())
        assert isinstance(boom_refused, Refusal)
        assert BOX_SOURCE.encode() == before


class TestApply:
    def test_write_one_undo_and_status_line(self):
        host = ClearHost()
        before = host._source
        line = _append_line(before)
        edit = apply_clear_datum_to_window(host, 'A')
        assert not isinstance(edit, Refusal), edit
        assert host.writes == [f"Added part.clear_datum('A') at line {line}."]
        assert host.rebuilds == 1
        assert sorted(host._last_part.datums) == ['B']
        assert host._last_part.datum_targets == ()
        assert host._statusbar.messages == [
            f"Added part.clear_datum('A') at line {line}."]
        taken = host.undo()
        assert taken is not None
        assert host._source.encode() == before.encode()


def test_failed_rebuild_names_line_and_exception(window, monkeypatch):
    part = _run(BOX_SOURCE)
    window._editor.setText(BOX_SOURCE)
    window._last_part = part
    window._dirty = False
    line = _append_line(BOX_SOURCE)
    call = "part.clear_datum('A')"

    def fake_run(src, **kwargs):
        if src != BOX_SOURCE:
            return _ok_result(success=False, errors=[RUNNER_SEAM_ERROR])
        return _ok_result(part=part)

    monkeypatch.setattr('kenforma.ui.runner.run_editor_buffer', fake_run)
    refused = apply_clear_datum_to_window(window, 'A')
    assert isinstance(refused, Refusal)
    want = rebuild_failed_message(call, line, RUNNER_SEAM_ERROR)
    assert str(refused) == want
    assert want == (
        f"The datum was not cleared. {call} at line {line} did not rebuild. "
        f'{RUNNER_SEAM_ERROR}')
    assert 'Added ' not in str(refused)
    assert 'Fix the error that follows' not in str(refused)
    assert _status_error(window) == want
    assert window._editor.text().encode() == BOX_SOURCE.encode()


def test_verify_still_present_rolls_back(window, monkeypatch):
    part = _run(BOX_SOURCE)
    window._editor.setText(BOX_SOURCE)
    window._last_part = part
    window._dirty = False
    before = window._editor.text()
    line = _append_line(BOX_SOURCE)
    call = "part.clear_datum('A')"
    monkeypatch.setattr(
        'kenforma.ui.runner.run_editor_buffer',
        lambda src, **k: _ok_result(part=part))
    refused = apply_clear_datum_to_window(window, 'A')
    assert isinstance(refused, Refusal)
    want = STILL_PRESENT.format(call=call, line=line, letter='A')
    assert str(refused) == want
    assert 'Added ' not in str(refused)
    assert window._editor.text().encode() == before.encode()


def test_verify_targets_left_rolls_back():
    host = ClearHost()
    before = host._source
    leftover = SimpleNamespace(
        datums={'B': SimpleNamespace(letter='B', face_id='Box.side_0')},
        datum_targets=(
            SimpleNamespace(letter='A', index=1, label='A1', face_id='Box.top'),
        ),
    )
    line = _append_line(before)
    call = "part.clear_datum('A')"

    def fake_run():
        host.rebuilds += 1
        host._last_part = leftover

    host._run_now_after_edit = fake_run
    refused = apply_clear_datum_to_window(host, 'A')
    assert isinstance(refused, Refusal)
    want = TARGETS_LEFT.format(call=call, line=line, letter='A')
    assert str(refused) == want
    assert 'Added ' not in str(refused)
    assert host._source.encode() == before.encode()
    assert host._source == before


class TestImportHygiene:
    def test_cmd_47_leaves_dialog_and_qtwidgets_out(self):
        script = (
            'import sys\n'
            'import kenforma.ui.product_commands.cmd_47_clear_datum\n'
            'from types import SimpleNamespace\n'
            'from kenforma.ui.product_clear_datum import bind_clear_datum\n'
            'bind_clear_datum(SimpleNamespace())\n'
            'assert "kenforma.ui.product_clear_datum_dialog" not in sys.modules\n'
            'assert "PyQt6.QtWidgets" not in sys.modules\n'
        )
        proc = subprocess.run(
            [sys.executable, '-c', script],
            capture_output=True, text=True, check=False)
        assert proc.returncode == 0, proc.stderr


@pytest.mark.xdist_group('app_chrome')
def test_need_datum_grey_row_fits_at_520px_12px(window, qapp, tmp_path):
    from PyQt6.QtGui import QFont, QPalette
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._qt import shots_dir

    _clear_product_command_cache()
    app = qapp
    app.setPalette(app.style().standardPalette())
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    pal = None
    try:
        window._last_part = _run(BARE_SOURCE)
        window._mate_result = None
        window.resize(1200, 800)
        window.show()
        _pump(qapp)
        window._open_command_palette()
        _pump(qapp)
        pal = window._command_palette
        pal.resize(520, pal.height())
        font = QFont(pal._list.font())
        font.setPixelSize(12)
        pal._list.setFont(font)
        pal._query.setText('clear datum')
        _pump(qapp)
        item, _row = _row_item(pal, KEY_CLEAR_DATUM)
        assert item.toolTip() == NEED_DATUM
        shot = Path(shots_dir(tmp_path)) / 'clear-datum-palette-520-12px.png'
        pal.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert current_theme() is previous_theme
    finally:
        if pal is not None:
            pal.hide()
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.mark.xdist_group('app_chrome')
def test_used_by_note_uncropped_and_shrinks(qapp, tmp_path):
    from PyQt6.QtGui import QFont, QPalette
    from PyQt6.QtWidgets import QLayout
    from kenforma.drawing.annotation import Characteristic
    from kenforma.ui.product_clear_datum_dialog import ClearDatumDialog
    from kenforma.ui.theme import PALETTE_A, current_theme, set_current_theme
    from ._qt import shots_dir

    app = qapp
    previous_sheet, previous_palette = app.styleSheet(), QPalette(app.palette())
    previous_theme = current_theme()
    app.setPalette(app.style().standardPalette())
    dialog = empty = None
    try:
        app.setStyleSheet('')
        app.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        empty_part = SimpleNamespace(
            datums={'A': SimpleNamespace(letter='A', face_id='Box.top'),
                    'B': SimpleNamespace(letter='B', face_id='Box.side_0')},
            datum_targets=(),
            tolerances=(),
        )
        fake = SimpleNamespace(
            face_id='Box.side_1',
            datums=(SimpleNamespace(letter='A'),),
            composite_datums=(),
            characteristic=Characteristic.PERPENDICULARITY,
        )
        pos = SimpleNamespace(
            face_id='Box.top',
            datums=(SimpleNamespace(letter='B'),),
            composite_datums=(SimpleNamespace(letter='A'),),
            characteristic=Characteristic.POSITION,
        )
        used_part = SimpleNamespace(
            datums={'A': SimpleNamespace(letter='A', face_id='Box.top')},
            datum_targets=(),
            tolerances=(fake, pos),
        )
        empty = ClearDatumDialog(part=empty_part)
        dialog = ClearDatumDialog(part=used_part)
        empty.show()
        dialog.show()
        qapp.processEvents()
        assert dialog.layout().sizeConstraint() == QLayout.SizeConstraint.SetMinimumSize
        note, ok = dialog._note, dialog._ok
        for size in (12, 14):
            font = QFont(dialog.font())
            font.setPointSize(size)
            empty.setFont(font)
            dialog.setFont(font)
            empty.resize(220, max(empty.height(), 1))
            dialog.resize(220, max(dialog.height(), 1))
            qapp.processEvents()
            empty_h = empty.height()
            for text in (USED_A_BOX_SIDE_1, USED_A_TWO):
                dialog.set_status(text)
                qapp.processEvents()
                dialog._fit_note()
                qapp.processEvents()
                note_bottom = note.mapTo(dialog, note.rect().bottomLeft()).y()
                ok_top = ok.mapTo(dialog, ok.rect().topLeft()).y()
                assert note_bottom <= ok_top, (
                    size, text, note_bottom, ok_top)
            dialog.set_status('')
            qapp.processEvents()
            assert abs(dialog.height() - empty_h) <= 2, (
                size, dialog.height(), empty_h)
            assert dialog._note.minimumHeight() == 0
        shot = Path(shots_dir(tmp_path)) / 'clear-datum-dialog.png'
        dialog.grab().save(str(shot))
        assert shot.is_file() and shot.stat().st_size > 0
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
    finally:
        _teardown(dialog)
        _teardown(empty)
        assert app.styleSheet() == previous_sheet
        assert app.palette() == previous_palette
        assert current_theme() is previous_theme
        set_current_theme(previous_theme, settings=None)
        app.setStyleSheet(previous_sheet)
        app.setPalette(previous_palette)


@pytest.fixture
def probe_win(qapp, tmp_path, monkeypatch, request):
    from PyQt6.QtCore import QSettings
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.product_command_loader import _clear_product_command_cache
    import kenforma.ui.runner as R
    from ._qt import require_editor_qt
    from ._ui_window import dispose_window, without_gl

    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    require_editor_qt(allow_module_level=False)
    if getattr(request, 'param', 'on') == 'on':
        monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'brep'))
        monkeypatch.setenv('KENFORMA_FEATURE_CHECKPOINTS', '1')
    else:
        monkeypatch.delenv('KENFORMA_BREP_CACHE_DIR', raising=False)
        monkeypatch.delenv('KENFORMA_FEATURE_CHECKPOINTS', raising=False)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: QSettings(
        str(tmp_path / 'p.ini'), QSettings.Format.IniFormat))
    counts = {'runs': 0, 'writes': 0, 'loads': 0}
    real_run = R.run_editor_buffer

    def counted(src, **k):
        counts['runs'] += 1
        return real_run(src, **k)
    monkeypatch.setattr(R, 'run_editor_buffer', counted)
    _clear_product_command_cache()
    with without_gl():
        w = KenformaMainWindow()
    w._refresh_overlay_lines = lambda: None
    w._auto_run_cb.setChecked(False)
    real_replace = w._replace_feature_source

    def rep(after, **k):
        counts['writes'] += 1
        return real_replace(after, **k)
    w._replace_feature_source = rep
    vp = w._viewport
    real_load = vp.load_part

    def load(*a, **k):
        counts['loads'] += 1
        return real_load(*a, **k)
    vp.load_part = load
    w._probe_counts = counts
    w._probe_path = tmp_path / 'box.kenforma'
    yield w
    w._dirty = False
    dispose_window(w)


def _probe_load(win, qapp, src):
    win._file_path = win._probe_path
    win._probe_path.write_text(src, encoding='utf-8')
    win._editor.setText(src)
    win._dirty = False
    win._run_now()
    _pump(qapp)
    assert win._last_part is not None


def _ctrl_k_clear_datum(win, qapp, action):
    from PyQt6.QtCore import Qt, QTimer
    from PyQt6.QtTest import QTest
    from ._ui_window import focus_for_keys, present_active
    present_active(win)
    focus_for_keys(win, win._editor)
    QTest.keyClick(win._editor, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)
    pal = win._command_palette
    seen = {'pal_visible': pal.isVisible()}
    if not pal.isVisible():
        return seen
    QTest.keyClicks(pal._query, 'clear datum')
    _pump(qapp)
    seen['first'] = pal.visible_titles()[0] if pal.visible_titles() else None

    def inside():
        dlg = getattr(win, '_clear_datum_dialog', None)
        seen['dlg'] = dlg is not None
        if dlg is None:
            return
        seen['label'] = dlg.current_datum_label()
        seen['ok_enabled'] = dlg._ok.isEnabled()
        seen['note'] = dlg._note.text()
        action(dlg, seen)
    QTimer.singleShot(50, inside)
    QTest.keyClick(pal._query, Qt.Key.Key_Return)
    _pump(qapp, 20)
    return seen


def _click_ok(dlg, seen):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    if dlg._ok.isEnabled():
        QTest.mouseClick(dlg._ok, Qt.MouseButton.LeftButton)
        seen['clicked'] = True
    else:
        seen['clicked'] = False
        QTest.mouseClick(dlg._cancel, Qt.MouseButton.LeftButton)
    seen['note_after'] = dlg._note.text()


def _ctrl_z(win, qapp):
    from PyQt6.QtCore import Qt
    from PyQt6.QtTest import QTest
    from ._ui_window import focus_for_keys, present_active
    present_active(win)
    focus_for_keys(win, win._editor)
    QTest.keyClick(win._editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    _pump(qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('probe_win', ['on', 'off'], indirect=True)
def test_success_e2e(probe_win, qapp, monkeypatch):
    from ._ui_auto_off_no_save import count_saves

    win = probe_win
    _probe_load(win, qapp, BOX_SOURCE)
    c = win._probe_counts
    saves = count_saves(win, monkeypatch)
    c.update(runs=0, writes=0, loads=0)
    seen = _ctrl_k_clear_datum(win, qapp, _click_ok)
    text = win._editor.text()
    assert seen.get('pal_visible') is True
    assert seen.get('first') == TITLE
    assert seen.get('label') == 'A — Box.top'
    assert seen.get('clicked') is True
    assert dict(c) == {'runs': 1, 'writes': 1, 'loads': 1}
    assert sorted(win._last_part.datums) == ['B']
    assert win._last_part.datum_targets == ()
    assert "as_datum('A')" in text
    assert 'datum_target(1)' in text
    assert "part.clear_datum('A')" in text
    assert saves == []
    c.update(runs=0, writes=0, loads=0)
    _ctrl_z(win, qapp)
    assert win._editor.text() == BOX_SOURCE
    win._run_now()
    _pump(qapp)
    assert sorted(win._last_part.datums) == ['A', 'B']


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('probe_win', ['on', 'off'], indirect=True)
def test_remedy_delete_tolerance_then_clear(probe_win, qapp):
    win = probe_win
    start = _with_tol(('A',))
    _probe_load(win, qapp, start)
    s1 = _ctrl_k_clear_datum(win, qapp, _click_ok)
    assert s1.get('ok_enabled') is False
    assert s1.get('note') == USED_A_BOX_SIDE_1
    assert s1.get('clicked') is False
    assert win._editor.text() == start
    fixed = start.split("part.named_face('Box.side_1').tolerance(")[0]
    win._editor.setText(fixed)
    win._run_now()
    _pump(qapp)
    assert win._last_part.tolerances == ()
    s2 = _ctrl_k_clear_datum(win, qapp, _click_ok)
    assert s2.get('clicked') is True
    assert sorted(win._last_part.datums) == ['B']
    assert 'clear_datum(' in win._editor.text()
