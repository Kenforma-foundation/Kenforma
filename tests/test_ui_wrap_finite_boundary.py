"""
tests/test_ui_wrap_finite_boundary.py
====================================
Non-finite Wrap depths stay in the form.

Offscreen Qt. Place commit is the production dialog plus the existing
emitter/caller boundary — no duplicated validators, no mainwindow.py,
no second undo stack.
"""

from __future__ import annotations

import ast
import math
import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox, QLabel,
)

from kenforma.part.wrap import NONPOSITIVE_DEPTH  # noqa: E402
from kenforma.ui.hole_emit import replacement_span  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.theme import PALETTE_A, contrast_ratio  # noqa: E402
from kenforma.ui._source_rewrite import (  # noqa: E402
    UNEXPORTED_UNIT, UNEXPORTED_UNIT_FIX,
)
from kenforma.ui.wrap_dialog import (  # noqa: E402
    DEPTH_NOT_FINITE, WrapDialog, _DEPTH_NOTE, _MODE_ROWS, _SCOPE_NOTICE,
    ask_wrap_place, default_wrap_depth, unit_unresolved_reason,
    _finite_in_saved_mm,
)
from kenforma.ui.wrap_emit import (  # noqa: E402
    NEED_FINITE_DEPTH, apply_placement,
)
from kenforma.ui.wrap_place import WrapPlacement  # noqa: E402


SHOTS = '/tmp'
NONFINITE_TEXTS = ('nan', 'NaN', 'inf', '+inf', '-inf', '1e309')
FINITE_REASON_MM = (
    'Wrap depth must be a finite number. Type a depth in mm.')
FINITE_REASON_INCH = (
    'Wrap depth must be a finite number. Type a depth in inch.')
EMIT_FINITE_MESSAGE = 'Wrap needs a finite depth.'
EMIT_FINITE_FIX = 'Enter a finite depth, then accept.'
DEPTH_NEEDED_MM = 'Wrap needs a depth in mm.'
SCOPE_SENTENCE = (
    'Emboss and deboss support cylindrical faces only.'
)
UNKNOWN_UNIT = 'not_a_unit'
UNKNOWN_UNIT_REASON = (
    "kenforma.units does not export 'not_a_unit'. "
    'Use a name kenforma.units actually exports '
    '(meter, not m; inch; mm; degree; radian).'
)

BOSS = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

part = Part(
    name='pipe',
    units=UnitSystem(length=mm, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='blank')
def blank(sk):
    sk.circle(sk.point(0 * mm, 0 * mm), 20 * mm)
    return sk

part.extrude(blank, depth=40 * mm, name='Boss')

@part.sketch(part.XY_plane, name='stamp')
def stamp(sk):
    sk.polyline([
        (2 * mm, 5 * mm), (12 * mm, 5 * mm),
        (12 * mm, 15 * mm), (2 * mm, 15 * mm),
    ])
    return sk
'''

METER_AS_M_BOSS = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, meter as m

part = Part(
    name='pipe',
    units=UnitSystem(length=m, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='blank')
def blank(sk):
    sk.circle(sk.point(0 * m, 0 * m), 0.02 * m)
    return sk

part.extrude(blank, depth=0.04 * m, name='Boss')

@part.sketch(part.XY_plane, name='stamp')
def stamp(sk):
    sk.polyline([
        (0.002 * m, 0.005 * m), (0.012 * m, 0.005 * m),
        (0.012 * m, 0.015 * m), (0.002 * m, 0.015 * m),
    ])
    return sk
'''

INCH_BOSS = '''\
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, inch

part = Part(
    name='pipe',
    units=UnitSystem(length=inch, angle=degree),
    material=Material.aluminum(),
)

@part.sketch(part.XY_plane, name='blank')
def blank(sk):
    sk.circle(sk.point(0 * inch, 0 * inch), 20 * inch)
    return sk

part.extrude(blank, depth=40 * inch, name='Boss')

@part.sketch(part.XY_plane, name='stamp')
def stamp(sk):
    sk.polyline([
        (2 * inch, 5 * inch), (12 * inch, 5 * inch),
        (12 * inch, 15 * inch), (2 * inch, 15 * inch),
    ])
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str = BOSS):
        self.source = source
        self.writes: list = []
        self.undos: list = []
        self.redos: list = []
        self.commit_calls = 0
        self.undo_calls = 0

    def _record(self, result) -> object:
        self.commit_calls += 1
        if not isinstance(result, SourceEdit):
            return result
        self.undos.append(self.source)
        self.redos.clear()
        self.source = result.text
        self.writes.append(result)
        return result

    def commit_place(self, asked, *, sketch_lineno: int, sketch_name: str,
                     face: str = 'Boss.lateral'):
        mode, depth, name = asked
        placement = WrapPlacement(
            sketch_lineno=sketch_lineno,
            sketch_name=sketch_name,
            face=face,
            depth=depth,
            mode=mode,
            name=name or '',
        )
        return self._record(apply_placement(self.source, placement))

    def undo(self) -> bool:
        self.undo_calls += 1
        if not self.undos:
            return False
        self.redos.append(self.source)
        self.source = self.undos.pop()
        if self.writes:
            self.writes.pop()
        return True

    def redo(self) -> bool:
        if not self.redos:
            return False
        self.undos.append(self.source)
        self.source = self.redos.pop()
        return True

    def snapshot(self):
        return (
            self.source, tuple(self.undos), tuple(self.redos),
            self.commit_calls, self.undo_calls, len(self.writes),
        )


def _lineno(source: str, name: str) -> int:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and node.name == name:
            return int(node.lineno)
    raise AssertionError(f'no sketch {name!r}')


def _shot(widget, name, qapp, *, adjust=True):
    widget.show()
    if adjust:
        widget.adjustSize()
    qapp.processEvents()
    path = os.path.join(SHOTS, f'batch_g_02_{name}.png')
    pix = widget.grab()
    assert not pix.isNull(), name
    assert pix.save(path), path
    assert os.path.isfile(path)
    return path


def _scope(dialog):
    label = dialog.findChild(QLabel, 'wrapScopeNote')
    assert label is not None
    return label


def _ok(dialog):
    box = dialog.findChild(QDialogButtonBox)
    assert box is not None
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None
    return ok


def _assert_visible_refusal(dialog, expected, typed, qapp):
    qapp.processEvents()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.isVisible()
    assert dialog._note.text() == expected
    assert dialog._depth.text() == typed
    assert dialog.depth_magnitude() is None
    assert dialog._note.accessibleDescription() == expected
    sheet = dialog._note.styleSheet()
    assert 'font-weight: 600' in sheet
    assert dialog._refusal_hex.lower() in sheet.lower()
    bg = dialog.palette().color(QPalette.ColorRole.Window).name()
    assert contrast_ratio(dialog._refusal_hex, bg) >= 3.0
    flags = dialog._note.textInteractionFlags()
    assert flags & Qt.TextInteractionFlag.TextSelectableByKeyboard
    if dialog.isVisible():
        focused = dialog.focusWidget()
        assert dialog._depth.hasFocus() or focused is dialog._depth


def _dialog(*, unit='mm', depth=1.0, mode='emboss', **kwargs):
    fields = dict(
        unit=unit, depth=depth, mode=mode,
        sketch_name='stamp', face='Boss.lateral',
    )
    fields.update(kwargs)
    return WrapDialog(None, **fields)


def test_refusal_literals_are_exact():
    assert DEPTH_NOT_FINITE == (
        'Wrap depth must be a finite number. Type a depth in {unit}.')
    assert NEED_FINITE_DEPTH == (
        'Wrap needs a finite depth.',
        'Enter a finite depth, then accept.',
    )
    assert NEED_FINITE_DEPTH[0] == 'Wrap needs a finite depth.'
    assert NEED_FINITE_DEPTH[1] == 'Enter a finite depth, then accept.'
    assert NEED_FINITE_DEPTH[0] == EMIT_FINITE_MESSAGE
    assert NEED_FINITE_DEPTH[1] == EMIT_FINITE_FIX
    assert DEPTH_NOT_FINITE.format(unit='mm') == FINITE_REASON_MM
    assert DEPTH_NOT_FINITE.format(unit='inch') == FINITE_REASON_INCH
    assert _DEPTH_NOTE == 'Wrap needs a depth in {unit}.'
    assert _DEPTH_NOTE.format(unit='mm') == DEPTH_NEEDED_MM
    assert UNEXPORTED_UNIT == 'kenforma.units does not export {name!r}.'
    assert UNEXPORTED_UNIT_FIX == (
        'Use a name kenforma.units actually exports '
        '(meter, not m; inch; mm; degree; radian).')
    assert unit_unresolved_reason(UNKNOWN_UNIT) == UNKNOWN_UNIT_REASON
    assert unit_unresolved_reason(UNKNOWN_UNIT) == (
        "kenforma.units does not export 'not_a_unit'. "
        'Use a name kenforma.units actually exports '
        '(meter, not m; inch; mm; degree; radian).')


@pytest.mark.parametrize('mode', ('emboss', 'deboss'))
@pytest.mark.parametrize('raw', NONFINITE_TEXTS)
def test_nonfinite_depth_stays_open_for_both_modes(qapp, mode, raw):
    host = RecordingHost()
    before = host.snapshot()
    dialog = _dialog(mode=mode)
    try:
        dialog.show()
        qapp.processEvents()
        assert dialog.mode() == mode
        dialog._depth.setText(raw)
        qapp.processEvents()
        dialog.accept()
        _assert_visible_refusal(dialog, FINITE_REASON_MM, raw, qapp)
        assert host.snapshot() == before
        _ok(dialog).click()
        qapp.processEvents()
        _assert_visible_refusal(dialog, FINITE_REASON_MM, raw, qapp)
        assert host.snapshot() == before
        if mode == 'emboss' and raw == 'nan':
            _shot(dialog, 'error', qapp)
            _shot(dialog, 'emboss', qapp, adjust=False)
            dialog.resize(280, max(dialog.sizeHint().height(), 220))
            qapp.processEvents()
            _shot(dialog, 'narrow', qapp, adjust=False)
            dialog._depth.setFocus()
            qapp.processEvents()
            _shot(dialog, 'focus', qapp, adjust=False)
        if mode == 'deboss' and raw == 'inf':
            _shot(dialog, 'deboss', qapp)
    finally:
        dialog.close()


def test_invalid_reason_survives_mode_switch_and_clears_on_correction(qapp):
    dialog = _dialog(mode='emboss')
    try:
        dialog.show()
        qapp.processEvents()
        dialog._depth.setText('NaN')
        dialog.accept()
        _assert_visible_refusal(dialog, FINITE_REASON_MM, 'NaN', qapp)
        dialog._mode.setCurrentIndex(dialog._mode.findData('deboss'))
        qapp.processEvents()
        assert dialog.mode() == 'deboss'
        assert dialog._mode.currentText() == 'Deboss'
        _assert_visible_refusal(dialog, FINITE_REASON_MM, 'NaN', qapp)
        dialog._mode.setCurrentIndex(dialog._mode.findData('emboss'))
        qapp.processEvents()
        assert dialog.mode() == 'emboss'
        assert dialog._note.text() == FINITE_REASON_MM
        assert dialog._depth.text() == 'NaN'
        dialog._depth.setText('1.5')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert 'font-weight: 600' not in dialog._note.styleSheet()
        assert dialog.depth_magnitude() == pytest.approx(1.5)
        _shot(dialog, 'correction', qapp)
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.depth_magnitude() == pytest.approx(1.5)
        assert dialog.mode() == 'emboss'
    finally:
        dialog.close()


def test_scope_notice_remains_visible_during_depth_error(qapp):
    dialog = _dialog()
    try:
        dialog.show()
        qapp.processEvents()
        notice = _scope(dialog)
        assert notice.text() == SCOPE_SENTENCE
        assert notice.text() == _SCOPE_NOTICE
        assert notice.isVisible() is True
        dialog._depth.setText('inf')
        dialog.accept()
        _assert_visible_refusal(dialog, FINITE_REASON_MM, 'inf', qapp)
        assert notice.text() == SCOPE_SENTENCE
        assert notice.isVisible() is True
        assert notice.accessibleName() == SCOPE_SENTENCE
        assert notice.foregroundRole() == QPalette.ColorRole.PlaceholderText
        assert dialog._note.objectName() == 'wrapDepthNote'
        assert notice.objectName() == 'wrapScopeNote'
        assert notice is not dialog._note
        dialog._mode.setCurrentIndex(dialog._mode.findData('deboss'))
        qapp.processEvents()
        assert notice.text() == SCOPE_SENTENCE
        assert notice.isVisible() is True
        assert dialog._note.text() == FINITE_REASON_MM
        _shot(dialog, 'scope', qapp)
    finally:
        dialog.close()


def test_modal_helper_never_returns_nonfinite(qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._depth.setText('+inf')
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
    got = ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral', unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_refusal(dialog, FINITE_REASON_MM, '+inf', qapp)
        assert host.snapshot() == before
        assert 'part.wrap(' not in host.source
    finally:
        dialog.close()

    leaked = {}

    def accepted_without_validate(self):
        self._depth.setText('nan')
        leaked['dialog'] = self
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(WrapDialog, 'exec', accepted_without_validate)
    got = ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral', unit='mm')
    dialog = leaked['dialog']
    try:
        assert got is None
        assert dialog.depth_magnitude() is None
        assert host.snapshot() == before
    finally:
        dialog.close()


def test_cancel_escape_no_write(qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    dialog = _dialog()
    try:
        dialog.show()
        qapp.processEvents()
        dialog._depth.setText('nan')
        dialog.accept()
        assert dialog._note.text() == FINITE_REASON_MM
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert dialog._depth.text() == 'nan'
        assert host.snapshot() == before
        assert 'part.wrap(' not in host.source
    finally:
        dialog.close()

    dialog = _dialog()
    try:
        dialog.show()
        dialog.activateWindow()
        qapp.processEvents()
        dialog._depth.setText('1e309')
        box = dialog.findChild(QDialogButtonBox)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.click()
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert host.snapshot() == before
    finally:
        dialog.close()

    monkeypatch.setattr(
        WrapDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    assert ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral') is None
    assert host.snapshot() == before
    assert host.commit_calls == 0
    assert host.undo_calls == 0


def test_finite_zero_and_sign_delegation_unchanged(qapp):
    host = RecordingHost()
    before = host.snapshot()
    dialog = _dialog()
    try:
        dialog._depth.setText('0')
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.depth_magnitude() == pytest.approx(0.0)
        assert dialog._note.text() == ''
    finally:
        dialog.close()

    dialog = _dialog()
    try:
        dialog._depth.setText('-1')
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.depth_magnitude() == pytest.approx(-1.0)
    finally:
        dialog.close()

    lineno = _lineno(BOSS, 'stamp')
    zero = WrapPlacement(
        sketch_lineno=lineno, sketch_name='stamp',
        face='Boss.lateral', depth=0.0)
    assert zero.depth == pytest.approx(0.0)
    got = apply_placement(BOSS, zero)
    assert isinstance(got, Refusal)
    assert got.message == NONPOSITIVE_DEPTH
    assert host.snapshot() == before
    assert 'part.wrap(' not in host.source

    negative = WrapPlacement(
        sketch_lineno=lineno, sketch_name='stamp',
        face='Boss.lateral', depth=-1.0)
    got = apply_placement(BOSS, negative)
    assert isinstance(got, Refusal)
    assert got.message == NONPOSITIVE_DEPTH
    assert host.snapshot() == before


def test_normal_emboss_deboss_units_name_defaults_unchanged(qapp, monkeypatch):
    assert _MODE_ROWS == (
        ('emboss', 'Emboss'),
        ('deboss', 'Deboss'),
    )
    assert default_wrap_depth('mm') == pytest.approx(1.0)
    assert default_wrap_depth('inch') == pytest.approx(0.04)
    dialog = _dialog(depth=default_wrap_depth('mm'))
    try:
        assert dialog.mode() == 'emboss'
        assert dialog._mode.currentText() == 'Emboss'
        assert dialog.depth_magnitude() == pytest.approx(1.0)
        assert dialog.feature_name() == ''
        assert dialog._name.placeholderText() == 'Auto (Wrap1)'
        assert dialog._depth.placeholderText() == 'Depth (mm)'
        assert dialog._sketch.text() == 'stamp'
        assert dialog._face.text() == 'Boss.lateral'
        assert dialog._sketch.toolTip() == (
            'Pick a closed sketch and a named cylindrical face, then Wrap.')
        assert [dialog._mode.itemText(i) for i in range(dialog._mode.count())] == [
            'Emboss', 'Deboss']
        dialog._mode.setCurrentIndex(dialog._mode.findData('deboss'))
        assert dialog.mode() == 'deboss'
        dialog._name.setText('Stamp')
        assert dialog.feature_name() == 'Stamp'
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.depth_magnitude() == pytest.approx(1.0)
    finally:
        dialog.close()

    def fake_exec(self):
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
    got = ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral', unit='inch')
    assert got is not None
    mode, depth, name = got
    assert mode == 'emboss'
    assert depth == pytest.approx(0.04)
    assert name == ''

    empty = _dialog(depth=None)
    try:
        empty.accept()
        assert empty.result() != QDialog.DialogCode.Accepted
        assert empty._note.text() == DEPTH_NEEDED_MM
        empty._depth.setText('nope')
        empty.accept()
        assert empty._note.text() == DEPTH_NEEDED_MM
        assert empty._depth.text() == 'nope'
    finally:
        empty.close()


def test_valid_correction_one_undo_redo(qapp):
    host = RecordingHost()
    before = host.source
    dialog = _dialog()
    try:
        dialog.show()
        qapp.processEvents()
        dialog._depth.setText('inf')
        dialog.accept()
        assert dialog._note.text() == FINITE_REASON_MM
        dialog._depth.setText('1')
        qapp.processEvents()
        assert dialog._note.text() == ''
        dialog._mode.setCurrentIndex(dialog._mode.findData('deboss'))
        dialog._name.setText('Stamp')
        dialog.accept()
        assert dialog.result() == QDialog.DialogCode.Accepted
        asked = (
            dialog.mode(),
            dialog.depth_magnitude(),
            dialog.feature_name(),
        )
        got = host.commit_place(
            asked, sketch_lineno=_lineno(BOSS, 'stamp'),
            sketch_name='stamp')
        assert isinstance(got, SourceEdit), got
        assert host.commit_calls == 1
        assert (
            "part.wrap(stamp, 'Boss.lateral', mode='deboss', "
            "depth=1.0 * mm, name='Stamp')"
        ) in host.source
        span = replacement_span(before, host.source)
        assert span is not None
        start, end, old, new = span
        assert before[:start] + new + before[end:] == host.source
        assert host.undo() is True
        assert host.source == before
        assert host.undo_calls == 1
        assert host.writes == []
        restored = before[:start] + old + host.source[start:]
        assert restored == before or host.source == before
        assert host.redo() is True
        assert (
            "part.wrap(stamp, 'Boss.lateral', mode='deboss', "
            "depth=1.0 * mm, name='Stamp')"
        ) in host.source
    finally:
        dialog.close()


def test_inch_1e308_never_emits(qapp, monkeypatch):
    host = RecordingHost(INCH_BOSS)
    before = host.snapshot()
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._depth.setText('1e308')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
    got = ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral', unit='inch')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_refusal(
            dialog, FINITE_REASON_INCH, '1e308', qapp)
        assert dialog.depth_magnitude() is None
        assert math.isfinite(1e308)
        assert not math.isfinite(1e308 * 25.4)
        assert host.snapshot() == before
        assert 'part.wrap(' not in host.source
        assert '1e+308' not in host.source
        assert '1e308' not in host.source
    finally:
        dialog.close()

    placement = WrapPlacement(
        sketch_lineno=_lineno(INCH_BOSS, 'stamp'),
        sketch_name='stamp',
        face='Boss.lateral',
        depth=1e308,
    )
    emitted = apply_placement(INCH_BOSS, placement)
    assert isinstance(emitted, Refusal)
    assert emitted.message == 'Wrap needs a finite depth.'
    assert emitted.message == EMIT_FINITE_MESSAGE
    assert emitted.fix == 'Enter a finite depth, then accept.'
    assert emitted.fix == EMIT_FINITE_FIX
    assert host.snapshot() == before
    assert 'part.wrap(' not in host.source


@pytest.mark.parametrize('raw', (float('nan'), float('inf'), float('-inf')))
def test_emit_refuses_nonfinite_depth(raw):
    host = RecordingHost()
    before = host.snapshot()
    placement = WrapPlacement(
        sketch_lineno=_lineno(BOSS, 'stamp'),
        sketch_name='stamp',
        face='Boss.lateral',
        depth=raw,
    )
    got = apply_placement(BOSS, placement)
    assert isinstance(got, Refusal)
    assert got.message == 'Wrap needs a finite depth.'
    assert got.message == EMIT_FINITE_MESSAGE
    assert got.fix == 'Enter a finite depth, then accept.'
    assert got.fix == EMIT_FINITE_FIX
    assert host.snapshot() == before
    assert 'part.wrap(' not in host.source
    assert 'nan' not in host.source.lower()
    assert 'inf' not in host.source.lower()


def test_refusal_ink_contrasts_on_live_palette(qapp):
    """Palette A panels (#0E1A30) made construct-time red 1.87:1."""
    dialog = _dialog()
    pal = QPalette(dialog.palette())
    pal.setColor(QPalette.ColorRole.Window, QColor(PALETTE_A.panels))
    dialog.setPalette(pal)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._depth.setText('inf')
        dialog.accept()
        qapp.processEvents()
        _assert_visible_refusal(dialog, FINITE_REASON_MM, 'inf', qapp)
        assert contrast_ratio(dialog._refusal_hex, PALETTE_A.panels) >= 3.0
    finally:
        dialog.close()


def test_return_key_does_not_accept_nonfinite(qapp):
    host = RecordingHost()
    before = host.snapshot()
    dialog = _dialog()
    try:
        dialog.show()
        qapp.processEvents()
        dialog._depth.setText('nan')
        dialog._depth.setFocus()
        qapp.processEvents()
        QTest.keyClick(dialog._depth, Qt.Key.Key_Return)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == FINITE_REASON_MM
        assert dialog._depth.text() == 'nan'
        assert host.snapshot() == before
    finally:
        dialog.close()


def test_unresolved_conversion_is_never_treated_as_safe():
    """Fail-open (`return True` / scale 1.0 when mm is None) must fail this pin."""
    assert _finite_in_saved_mm(2.0, 'not_a_unit') is False
    assert _finite_in_saved_mm(2.0, 'mm') is True
    assert _finite_in_saved_mm(1e308, 'm', METER_AS_M_BOSS) is False
    assert _finite_in_saved_mm(1e308, 'inch') is False
    reason = unit_unresolved_reason('not_a_unit')
    assert reason == (
        "kenforma.units does not export 'not_a_unit'. "
        'Use a name kenforma.units actually exports '
        '(meter, not m; inch; mm; degree; radian).')
    assert 'does not export' in reason
    assert 'meter, not m' in reason


def test_unknown_unit_is_refused_with_the_remedy_text(qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    expected = (
        "kenforma.units does not export 'not_a_unit'. "
        'Use a name kenforma.units actually exports '
        '(meter, not m; inch; mm; degree; radian).')
    dialog = _dialog(unit=UNKNOWN_UNIT, depth=2.0)
    try:
        dialog.show()
        qapp.processEvents()
        dialog._depth.setText('2')
        dialog.accept()
        qapp.processEvents()
        _assert_visible_refusal(dialog, expected, '2', qapp)
        assert dialog.depth_magnitude() is None
        assert host.snapshot() == before
        assert 'part.wrap(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._depth.setText('2')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
    got = ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral',
        unit=UNKNOWN_UNIT)
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_refusal(dialog, expected, '2', qapp)
        assert host.snapshot() == before
    finally:
        dialog.close()


def test_meter_as_m_1e308_never_emits(qapp, monkeypatch):
    host = RecordingHost(METER_AS_M_BOSS)
    before = host.snapshot()
    expected = (
        'Wrap depth must be a finite number. Type a depth in m.')
    typed = '1e308'
    dialog = _dialog(unit='m', depth=0.001, source=METER_AS_M_BOSS)
    try:
        dialog.show()
        qapp.processEvents()
        dialog._depth.setText(typed)
        dialog.accept()
        qapp.processEvents()
        _assert_visible_refusal(dialog, expected, typed, qapp)
        assert dialog.depth_magnitude() is None
        assert math.isfinite(1e308)
        assert not math.isfinite(1e308 * 1000.0)
        assert host.snapshot() == before
        assert 'part.wrap(' not in host.source
        assert '1e+308' not in host.source
        assert '1e308' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._depth.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(WrapDialog, 'exec', fake_exec)
    got = ask_wrap_place(
        None, sketch_name='stamp', face='Boss.lateral',
        unit='m', source=METER_AS_M_BOSS)
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_refusal(dialog, expected, typed, qapp)
        assert host.snapshot() == before
        assert 'part.wrap(' not in host.source
    finally:
        dialog.close()

    placement = WrapPlacement(
        sketch_lineno=_lineno(METER_AS_M_BOSS, 'stamp'),
        sketch_name='stamp',
        face='Boss.lateral',
        depth=1e308,
    )
    emitted = apply_placement(METER_AS_M_BOSS, placement)
    assert isinstance(emitted, Refusal)
    assert emitted.message == 'Wrap needs a finite depth.'
    assert emitted.fix == 'Enter a finite depth, then accept.'
    assert host.snapshot() == before
    assert 'part.wrap(' not in host.source

