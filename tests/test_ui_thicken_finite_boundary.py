"""
tests/test_ui_thicken_finite_boundary.py
=======================================
Non-finite and overflowing T / T2 stay in the Thicken form.

Offscreen Qt. Place/Edit commit is the production dialog plus a
recording callback — no duplicated validators, no mainwindow.py.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette, QStandardItemModel  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.part.face_ops import (  # noqa: E402
    BOTH_SIDE_LABEL, FACE_THICKEN_OUTWARD_ONLY, MIDPLANE_SIDE_LABEL,
)
from kenforma.ui.feature_edit import (  # noqa: E402
    ThickenEdit, apply_edit, thicken_edit_from_source,
)
from kenforma.ui._source_rewrite import (  # noqa: E402
    convert_magnitude, display_magnitude,
)
from kenforma.ui.hole_emit import replacement_span  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.source_undo import SourceUndoStack  # noqa: E402
from kenforma.ui.theme import PALETTE_A, contrast_ratio  # noqa: E402
from kenforma.ui.thicken_dialog import (  # noqa: E402
    THICKNESS2_NOT_FINITE, THICKNESS2_NOT_POSITIVE, THICKNESS2_OVERFLOWS,
    THICKNESS_NOT_FINITE, THICKNESS_NOT_POSITIVE, THICKNESS_OVERFLOWS,
    THICKNESS_TOTAL_OVERFLOWS, ThickenDialog, ask_thicken_edit,
    ask_thicken_place, unit_unresolved_reason, _finite_in_saved_mm,
)
from kenforma.ui.thicken_emit import (  # noqa: E402
    apply_placement as apply_thicken, call_text as thicken_call,
)
from kenforma.ui.thicken_place import ThickenPlacement  # noqa: E402


SHOTS = '/tmp'
PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
SHEET = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='sheet')

@part.sketch(part.XY_plane, name='sheet_profile')
def sheet_profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 20 * mm),
        (0 * mm, 20 * mm),
    ])
    return sk

part.thicken(sheet_profile, 2.0 * mm, side='both', name='Wall')
'''
INCH_PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=1.0 * inch, name='Box')
'''
INCH_SHEET = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='sheet')

@part.sketch(part.XY_plane, name='sheet_profile')
def sheet_profile(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (4 * inch, 0 * inch),
        (4 * inch, 2 * inch),
        (0 * inch, 2 * inch),
    ])
    return sk

part.thicken(sheet_profile, 0.1 * inch, side='both', name='Wall')
'''
METER_AS_M_PART = '''\
from kenforma.units import meter as m
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=0.01 * m, name='Box')
'''
METER_AS_M_SHEET = '''\
from kenforma.units import meter as m
from kenforma.part import Part

part = Part(name='sheet')

@part.sketch(part.XY_plane, name='sheet_profile')
def sheet_profile(sk):
    sk.polyline([
        (0 * m, 0 * m),
        (0.04 * m, 0 * m),
        (0.04 * m, 0.02 * m),
        (0 * m, 0.02 * m),
    ])
    return sk

part.thicken(sheet_profile, 0.002 * m, side='both', name='Wall')
'''
NONFINITE_T = ('nan', 'NaN', 'inf', '+inf', '-inf', '1e309')
NOT_POSITIVE_T = ('0', '-1', '', 'nope')
INVALID_T = NONFINITE_T + NOT_POSITIVE_T
LOCK_TIP = FACE_THICKEN_OUTWARD_ONLY.format(name='Thicken')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_message_literals():
    assert THICKNESS_NOT_FINITE == (
        'Thicken thickness must be a finite number. '
        'Type a positive thickness in {unit}.')
    assert THICKNESS2_NOT_FINITE == (
        'T2 must be a finite number. Type a positive thickness in {unit}, '
        'or leave T2 blank to use T.')
    assert THICKNESS_NOT_POSITIVE == (
        'Thicken needs a positive thickness in {unit}.')
    assert THICKNESS2_NOT_POSITIVE == (
        'T2 needs a positive thickness in {unit}.')
    assert THICKNESS_OVERFLOWS == (
        'Thicken thickness overflows when converted to millimetres. '
        'Type a smaller positive thickness in {unit}.')
    assert THICKNESS2_OVERFLOWS == (
        'T2 overflows when converted to millimetres. '
        'Type a smaller positive thickness in {unit}, '
        'or leave T2 blank to use T.')
    assert THICKNESS_TOTAL_OVERFLOWS == (
        'T and T2 together overflow when converted to millimetres. '
        'Type smaller positive thicknesses in {unit}.')
    assert THICKNESS_NOT_FINITE != THICKNESS_OVERFLOWS
    assert THICKNESS2_NOT_FINITE != THICKNESS2_OVERFLOWS
    assert 'must be a finite' not in THICKNESS_OVERFLOWS
    assert 'must be a finite' not in THICKNESS_TOTAL_OVERFLOWS
    assert THICKNESS_NOT_FINITE != THICKNESS_NOT_POSITIVE
    assert THICKNESS2_NOT_FINITE != THICKNESS2_NOT_POSITIVE
    assert THICKNESS_TOTAL_OVERFLOWS != THICKNESS_NOT_FINITE


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str = PART):
        self.source = source
        self.writes: list = []
        self.stack = SourceUndoStack()
        self.callbacks = 0

    def commit_placement(self, placement):
        self.callbacks += 1
        result = apply_thicken(self.source, placement)
        if not isinstance(result, SourceEdit):
            return result
        self.stack.as_feature().push(
            result.summary, self.source, result.text)
        self.source = result.text
        self.writes.append(result)
        return result

    def commit_edit(self, asked):
        self.callbacks += 1
        result = apply_edit(self.source, asked, unit='mm')
        if not isinstance(result, SourceEdit):
            return result
        self.stack.as_feature().push(
            result.summary, self.source, result.text)
        self.source = result.text
        self.writes.append(result)
        return result

    def undo(self):
        taken = self.stack.undo()
        if taken is None:
            return None
        self.source = taken.before
        if self.writes:
            self.writes.pop()
        return taken

    def redo(self):
        taken = self.stack.redo()
        if taken is None:
            return None
        self.source = taken.after
        self.writes.append(taken)
        return taken

    def snapshot(self):
        undo = self.stack.peek_undo()
        redo = self.stack.peek_redo()
        return (
            self.source,
            None if undo is None else (undo.label, undo.before, undo.after),
            None if redo is None else (redo.label, redo.before, redo.after),
            self.callbacks,
            len(self.writes),
        )


def _t_reason(raw: str, unit: str = 'mm') -> str:
    if raw.strip() and _looks_nonfinite(raw):
        return THICKNESS_NOT_FINITE.format(unit=unit)
    return THICKNESS_NOT_POSITIVE.format(unit=unit)


def _t2_reason(raw: str, unit: str = 'mm') -> str:
    if raw.strip() and _looks_nonfinite(raw):
        return THICKNESS2_NOT_FINITE.format(unit=unit)
    return THICKNESS2_NOT_POSITIVE.format(unit=unit)


def _looks_nonfinite(raw: str) -> bool:
    try:
        value = float(raw)
    except ValueError:
        return False
    return value != value or abs(value) == float('inf')


def _click_ok(dialog):
    box = dialog._buttons
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    assert ok is not None
    assert ok.isEnabled()
    ok.click()


def _side_index(dialog, key: str) -> int:
    return next(i for i in range(dialog._side.count())
                if dialog._side.itemData(i) == key)


def _shot(widget, name, qapp, *, adjust=True):
    widget.show()
    if adjust:
        widget.adjustSize()
    qapp.processEvents()
    path = os.path.join(SHOTS, f'batch_f_02_{name}.png')
    pix = widget.grab()
    assert not pix.isNull(), name
    assert pix.save(path), path
    assert os.path.isfile(path)
    return path


def _assert_visible_t_refusal(dialog, expected, typed, qapp):
    qapp.processEvents()
    assert dialog.isVisible()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._thickness_reason.isVisible()
    assert dialog._thickness_reason.text() == expected
    assert dialog._thickness.text() == typed
    sheet = dialog._thickness_reason.styleSheet()
    assert 'font-weight: 600' in sheet
    assert dialog._refusal_hex.lower() in sheet.lower()
    bg = dialog.palette().color(QPalette.ColorRole.Window).name()
    assert contrast_ratio(dialog._refusal_hex, bg) >= 3.0
    focused = dialog.focusWidget()
    assert dialog._thickness.hasFocus() or focused is dialog._thickness


def _assert_visible_t2_refusal(dialog, expected, typed, qapp, *, focused=True):
    qapp.processEvents()
    assert dialog.isVisible()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._thickness2_reason.isVisible()
    assert dialog._thickness2_reason.text() == expected
    assert dialog._thickness2.text() == typed
    sheet = dialog._thickness2_reason.styleSheet()
    assert 'font-weight: 600' in sheet
    assert dialog._refusal_hex.lower() in sheet.lower()
    bg = dialog.palette().color(QPalette.ColorRole.Window).name()
    assert contrast_ratio(dialog._refusal_hex, bg) >= 3.0
    if focused:
        current = dialog.focusWidget()
        assert (dialog._thickness2.hasFocus()
                or current is dialog._thickness2)


def _sheet_dialog(**kwargs):
    fields = dict(
        unit='mm', thickness=2.0, face='sheet_profile',
        side='both', host_is_solid_face=False,
    )
    fields.update(kwargs)
    return ThickenDialog(None, **fields)


def _solid_dialog(**kwargs):
    fields = dict(
        unit='mm', face='Box.top', host_is_solid_face=True,
    )
    fields.update(kwargs)
    return ThickenDialog(None, **fields)


def _sheet_edit(**kwargs):
    fields = dict(
        name='Wall', thickness=2.0, unit='mm',
        sketch='sheet_profile', side='both',
    )
    fields.update(kwargs)
    return ThickenEdit(**fields)


def _inch_solid_dialog(**kwargs):
    fields = dict(unit='inch', face='Box.top', host_is_solid_face=True)
    fields.update(kwargs)
    return ThickenDialog(None, **fields)


def _inch_sheet_dialog(**kwargs):
    fields = dict(
        unit='inch', thickness=0.1, face='sheet_profile',
        side='both', host_is_solid_face=False,
    )
    fields.update(kwargs)
    return ThickenDialog(None, **fields)


def _inch_sheet_edit(**kwargs):
    fields = dict(
        name='Wall', thickness=0.1, unit='inch',
        sketch='sheet_profile', side='both',
    )
    fields.update(kwargs)
    return ThickenEdit(**fields)


def _meter_as_m_solid(**kwargs):
    fields = dict(
        unit='m', face='Box.top', host_is_solid_face=True,
        source=METER_AS_M_PART,
    )
    fields.update(kwargs)
    return ThickenDialog(None, **fields)


def _meter_as_m_sheet(**kwargs):
    fields = dict(
        unit='m', thickness=0.002, face='sheet_profile',
        side='both', host_is_solid_face=False,
        source=METER_AS_M_SHEET,
    )
    fields.update(kwargs)
    return ThickenDialog(None, **fields)


def _meter_as_m_sheet_edit(**kwargs):
    fields = dict(
        name='Wall', thickness=0.002, unit='m',
        sketch='sheet_profile', side='both',
    )
    fields.update(kwargs)
    return ThickenEdit(**fields)


def _assert_never_emitted(host, before, *banned):
    assert host.snapshot() == before
    text = host.source
    lower = text.lower()
    assert 'inf' not in lower
    assert 'nan' not in lower
    for token in banned:
        assert token not in text


@pytest.mark.parametrize('raw', INVALID_T)
@pytest.mark.parametrize('path', ('dialog', 'modal_place'))
def test_invalid_t_refuses_accept(qapp, monkeypatch, raw, path):
    host = RecordingHost()
    before = host.snapshot()
    expected = _t_reason(raw)
    if path == 'dialog':
        dialog = _solid_dialog()
        dialog.show()
        qapp.processEvents()
        try:
            dialog._thickness.setText(raw)
            qapp.processEvents()
            _click_ok(dialog)
            qapp.processEvents()
            _assert_visible_t_refusal(dialog, expected, raw, qapp)
            assert dialog.thickness_magnitude() is None
            assert host.snapshot() == before
            assert LOCK_TIP in dialog._note.text()
            if raw == 'inf':
                _shot(dialog, 't_refusal', qapp)
                dialog.resize(280, max(dialog.sizeHint().height(), 220))
                qapp.processEvents()
                _shot(dialog, 'narrow', qapp, adjust=False)
                dialog._thickness.setFocus()
                qapp.processEvents()
                _shot(dialog, 'focused', qapp, adjust=False)
        finally:
            dialog.close()
        return

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText(raw)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_place(None, 'Box.top', unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t_refusal(dialog, expected, raw, qapp)
        assert host.snapshot() == before
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()


@pytest.mark.parametrize('raw', [item for item in INVALID_T if item.strip()])
def test_invalid_explicit_t2_refuses_both_side_accept(
        qapp, monkeypatch, raw):
    host = RecordingHost(SHEET)
    before = host.snapshot()
    expected = _t2_reason(raw)
    dialog = _sheet_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'both'
        assert dialog._thickness2.isEnabled()
        dialog._thickness.setText('2')
        dialog._thickness2.setText(raw)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t2_refusal(dialog, expected, raw, qapp)
        assert dialog._thickness_reason.text() == ''
        assert dialog._note.text() == BOTH_SIDE_LABEL
        assert dialog.thickness2_magnitude() is None
        assert host.snapshot() == before
        if raw == 'inf':
            _shot(dialog, 't2_refusal', qapp)
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('2')
        self._thickness2.setText(raw)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_edit(None, _sheet_edit(), unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t2_refusal(dialog, expected, raw, qapp)
        assert host.snapshot() == before
    finally:
        dialog.close()


def test_blank_t2_still_defaults_to_t(qapp, monkeypatch):
    host = RecordingHost(SHEET)
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('2')
        self._thickness2.setText('')
        self.accept()
        captured['dialog'] = self
        captured['t2'] = self.thickness2_magnitude()
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_edit(None, _sheet_edit(), unit='mm')
    dialog = captured['dialog']
    try:
        assert got is not None
        assert got.thickness == pytest.approx(2.0)
        assert got.thickness2 is None
        assert captured['t2'] is None
        assert got.side == 'both'
        written = host.commit_edit(got)
        assert isinstance(written, SourceEdit), written
        assert "side='both'" in host.source
        assert 'thickness2' not in host.source.split('part.thicken', 1)[1]
        text = thicken_call(
            'part',
            ThickenPlacement(
                face='sheet_outline', thickness=2.0, side='both'),
            'mm',
        )
        assert "side='both'" in text
        assert 'thickness2' not in text
    finally:
        dialog.close()


def test_inactive_t2_does_not_block_valid_one_side(qapp, monkeypatch):
    host = RecordingHost()
    dialog = _sheet_dialog(side='one', thickness=2.0)
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'one'
        assert not dialog._thickness2.isEnabled()
        dialog._thickness2.setText('inf')
        dialog._thickness.setText('2')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.thickness_magnitude() == pytest.approx(2.0)
        assert dialog.thickness2_magnitude() is None
        assert not dialog._thickness2_reason.isVisible()
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('2')
        self._thickness2.setText('NaN')
        one = _side_index(self, 'one')
        self._side.setCurrentIndex(one)
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_place(None, 'Box.top', unit='mm')
    dialog = captured['dialog']
    try:
        assert got is not None
        assert got.thickness == pytest.approx(2.0)
        assert got.thickness2 is None
        assert got.side == 'one'
        written = host.commit_placement(got)
        assert isinstance(written, SourceEdit), written
        assert "part.thicken('Box.top', 2.0 * mm)" in host.source
        taken = host.undo()
        assert taken is not None
        assert taken.before == PART
        assert host.source == PART
        span = replacement_span(PART, written.text)
        assert span is not None
    finally:
        dialog.close()


def test_solid_face_locks_remain_unchanged(qapp):
    dialog = _solid_dialog(side='midplane', flip=True)
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'one'
        assert not dialog.flip()
        assert not dialog._flip.isEnabled()
        assert dialog._flip.toolTip() == LOCK_TIP
        assert dialog._note.text() == LOCK_TIP
        assert not dialog._thickness2.isEnabled()
        model = dialog._side.model()
        assert isinstance(model, QStandardItemModel)
        for i in range(dialog._side.count()):
            item = model.item(i)
            key = dialog._side.itemData(i)
            if key in ('midplane', 'both'):
                assert not item.isEnabled()
                assert item.toolTip() == LOCK_TIP
            else:
                assert item.isEnabled()
        dialog._thickness.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(
            dialog, THICKNESS_NOT_FINITE.format(unit='mm'), 'inf', qapp)
        assert dialog._note.text() == LOCK_TIP
        assert not dialog._flip.isEnabled()
        assert not dialog._thickness2.isEnabled()
        for i in range(dialog._side.count()):
            item = model.item(i)
            key = dialog._side.itemData(i)
            if key in ('midplane', 'both'):
                assert not item.isEnabled()
            else:
                assert item.isEnabled()
        _shot(dialog, 'solid_face_lock', qapp)
    finally:
        dialog.close()


def test_refusal_ink_contrasts_on_kenforma_panels(qapp):
    """Palette A panels (#0E1A30) made the construct-time red 1.87:1."""
    dialog = _solid_dialog()
    pal = QPalette(dialog.palette())
    pal.setColor(QPalette.ColorRole.Window, QColor(PALETTE_A.panels))
    dialog.setPalette(pal)
    dialog._thickness_reason.setPalette(pal)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(
            dialog, THICKNESS_NOT_FINITE.format(unit='mm'), 'inf', qapp)
        assert contrast_ratio(dialog._refusal_hex, PALETTE_A.panels) >= 3.0
    finally:
        dialog.close()


def test_side_switch_retains_relevant_error(qapp):
    dialog = _sheet_dialog(side='one')
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText('inf')
        dialog._thickness2.setText('NaN')
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(
            dialog, THICKNESS_NOT_FINITE.format(unit='mm'), 'inf', qapp)
        assert not dialog._thickness2_reason.isVisible()
        dialog._side.setCurrentIndex(_side_index(dialog, 'midplane'))
        qapp.processEvents()
        assert dialog._thickness_reason.isVisible()
        assert dialog._thickness_reason.text() == (
            THICKNESS_NOT_FINITE.format(unit='mm'))
        assert dialog._thickness.text() == 'inf'
        assert dialog._note.text() == MIDPLANE_SIDE_LABEL
        assert dialog._note.text() != dialog._thickness_reason.text()
        assert not dialog._thickness2.isEnabled()
        assert not dialog._thickness2_reason.isVisible()
        dialog._side.setCurrentIndex(_side_index(dialog, 'both'))
        qapp.processEvents()
        assert dialog._thickness_reason.text() == (
            THICKNESS_NOT_FINITE.format(unit='mm'))
        assert dialog._note.text() == BOTH_SIDE_LABEL
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._thickness2_reason.isVisible()
        assert dialog._thickness2_reason.text() == (
            THICKNESS2_NOT_FINITE.format(unit='mm'))
        assert dialog._thickness2.text() == 'NaN'
        dialog._side.setCurrentIndex(_side_index(dialog, 'one'))
        qapp.processEvents()
        assert dialog._thickness_reason.text() == (
            THICKNESS_NOT_FINITE.format(unit='mm'))
        assert not dialog._thickness2_reason.isVisible()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog.thickness2_magnitude() is None
    finally:
        dialog.close()


def test_finite_correction_and_modal_helpers(qapp, monkeypatch):
    host = RecordingHost()
    dialog = _solid_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._thickness_reason.text() == (
            THICKNESS_NOT_FINITE.format(unit='mm'))
        dialog._thickness.setText('2')
        qapp.processEvents()
        assert dialog._thickness_reason.text() == ''
        assert not dialog._thickness_reason.isVisible()
        _shot(dialog, 'correction', qapp)
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.thickness_magnitude() == pytest.approx(2.0)
    finally:
        dialog.close()

    captured = {}

    def fake_place(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('+inf')
        self.accept()
        assert self.result() != QDialog.DialogCode.Accepted
        self._thickness.setText('2')
        qapp.processEvents()
        self.accept()
        captured['place'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_place)
    placed = ask_thicken_place(None, 'Box.top', unit='mm')
    try:
        assert placed is not None
        assert placed.thickness == pytest.approx(2.0)
        assert placed.side == 'one'
        assert placed.flip is False
        written = host.commit_placement(placed)
        assert isinstance(written, SourceEdit), written
        assert "part.thicken('Box.top', 2.0 * mm)" in host.source
        assert 'thickness2' not in host.source.split('part.thicken', 1)[1]
        taken = host.undo()
        assert taken is not None
        assert taken.before == PART
        assert host.source == PART
        assert host.redo() is not None
        assert "part.thicken('Box.top', 2.0 * mm)" in host.source
    finally:
        captured['place'].close()

    sheet_host = RecordingHost(SHEET)
    captured_edit = {}

    def fake_edit(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('2')
        self._thickness2.setText('1e309')
        self.accept()
        assert self.result() != QDialog.DialogCode.Accepted
        self._thickness2.setText('3')
        qapp.processEvents()
        self.accept()
        captured_edit['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_edit)
    asked = ask_thicken_edit(
        None, _sheet_edit(flip=True), unit='mm')
    try:
        assert asked is not None
        assert asked.thickness == pytest.approx(2.0)
        assert asked.thickness2 == pytest.approx(3.0)
        assert asked.side == 'both'
        assert asked.flip is True
        assert asked.sketch == 'sheet_profile'
        written = sheet_host.commit_edit(asked)
        assert isinstance(written, SourceEdit), written
        blob = sheet_host.source.split('part.thicken', 1)[1]
        assert "side='both'" in blob
        assert 'thickness2=3.0 * mm' in blob
        assert 'flip=True' in blob
        taken = sheet_host.undo()
        assert taken is not None
        assert taken.before == SHEET
        assert sheet_host.source == SHEET
        assert 'thickness2=3.0 * mm' not in sheet_host.source
        assert sheet_host.redo() is not None
        assert 'thickness2=3.0 * mm' in sheet_host.source
    finally:
        captured_edit['dialog'].close()


def test_cancel_escape_no_write(qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    dialog = _solid_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText('nan')
        dialog.reject()
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert host.snapshot() == before
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()

    dialog = _sheet_dialog()
    dialog.show()
    dialog.activateWindow()
    qapp.processEvents()
    try:
        dialog._thickness.setText('inf')
        dialog._thickness2.setText('1e309')
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert host.snapshot() == before
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('inf')
        self.reject()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_place(None, 'Box.top', unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        assert host.snapshot() == before
    finally:
        dialog.close()


def test_inch_1e308_t_refuses_and_is_never_emitted(qapp, monkeypatch):
    """1e308 inch is finite in the field, inf after pint mm conversion."""
    host = RecordingHost(INCH_PART)
    before = host.snapshot()
    expected = THICKNESS_OVERFLOWS.format(unit='inch')
    typed = '1e308'
    dialog = _inch_solid_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        assert dialog.thickness_magnitude() is None
        _assert_never_emitted(host, before, typed, '1e+308')
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_place(None, 'Box.top', unit='inch')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        _assert_never_emitted(host, before, typed, '1e+308')
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()


def test_inch_1e308_t2_refuses_and_is_never_emitted(qapp, monkeypatch):
    host = RecordingHost(INCH_SHEET)
    before = host.snapshot()
    expected = THICKNESS2_OVERFLOWS.format(unit='inch')
    typed = '1e308'
    dialog = _inch_sheet_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'both'
        dialog._thickness.setText('0.1')
        dialog._thickness2.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t2_refusal(dialog, expected, typed, qapp)
        assert dialog._thickness_reason.text() == ''
        assert dialog.thickness2_magnitude() is None
        _assert_never_emitted(host, before, typed, '1e+308')
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('0.1')
        self._thickness2.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_edit(None, _inch_sheet_edit(), unit='inch')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t2_refusal(dialog, expected, typed, qapp)
        _assert_never_emitted(host, before, typed, '1e+308')
    finally:
        dialog.close()


def test_combined_1e308_mm_t_and_t2_refuses_and_is_never_emitted(
        qapp, monkeypatch):
    """Each side is finite in mm; T+T2 overflows to inf."""
    import math

    host = RecordingHost(SHEET)
    before = host.snapshot()
    expected = THICKNESS_TOTAL_OVERFLOWS.format(unit='mm')
    typed = '1e308'
    t_mm = float(typed)
    t2_mm = float(typed)
    assert math.isfinite(t_mm) and math.isfinite(t2_mm)
    assert not math.isfinite(t_mm + t2_mm)
    dialog = _sheet_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'both'
        dialog._thickness.setText(typed)
        dialog._thickness2.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        _assert_visible_t2_refusal(
            dialog, expected, typed, qapp, focused=False)
        assert dialog.thickness_magnitude() == pytest.approx(t_mm)
        assert dialog.thickness2_magnitude() == pytest.approx(t2_mm)
        _assert_never_emitted(host, before, typed, '1e+308')
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText(typed)
        self._thickness2.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_edit(None, _sheet_edit(), unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        _assert_visible_t2_refusal(
            dialog, expected, typed, qapp, focused=False)
        _assert_never_emitted(host, before, typed, '1e+308')
    finally:
        dialog.close()


def test_unresolved_conversion_is_never_treated_as_safe():
    """Fail-open (`return True` when mm is None) must fail this pin."""
    assert _finite_in_saved_mm(2.0, 'not_a_unit') is False
    assert _finite_in_saved_mm(2.0, 'mm') is True
    assert _finite_in_saved_mm(1e308, 'm', METER_AS_M_PART) is False
    assert _finite_in_saved_mm(1e308, 'inch') is False
    reason = unit_unresolved_reason('not_a_unit')
    assert 'does not export' in reason
    assert 'meter, not m' in reason


def test_unknown_unit_is_refused_with_the_remedy_text(qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    expected = unit_unresolved_reason('not_a_unit')
    dialog = _solid_dialog(unit='not_a_unit')
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText('2')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(dialog, expected, '2', qapp)
        assert dialog.thickness_magnitude() is None
        _assert_never_emitted(host, before)
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('2')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_place(None, 'Box.top', unit='not_a_unit')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t_refusal(dialog, expected, '2', qapp)
        _assert_never_emitted(host, before)
    finally:
        dialog.close()


def test_meter_as_m_1e308_t_refuses_and_is_never_emitted(qapp, monkeypatch):
    host = RecordingHost(METER_AS_M_PART)
    before = host.snapshot()
    expected = THICKNESS_OVERFLOWS.format(unit='m')
    typed = '1e308'
    dialog = _meter_as_m_solid()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        assert dialog.thickness_magnitude() is None
        _assert_never_emitted(host, before, typed, '1e+308')
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_place(
        None, 'Box.top', unit='m', source=METER_AS_M_PART)
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        _assert_never_emitted(host, before, typed, '1e+308')
        assert 'part.thicken(' not in host.source
    finally:
        dialog.close()


def test_meter_as_m_1e308_t2_refuses_and_is_never_emitted(qapp, monkeypatch):
    host = RecordingHost(METER_AS_M_SHEET)
    before = host.snapshot()
    expected = THICKNESS2_OVERFLOWS.format(unit='m')
    typed = '1e308'
    dialog = _meter_as_m_sheet()
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'both'
        dialog._thickness.setText('0.002')
        dialog._thickness2.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t2_refusal(dialog, expected, typed, qapp)
        assert dialog._thickness_reason.text() == ''
        assert dialog.thickness2_magnitude() is None
        _assert_never_emitted(host, before, typed, '1e+308')
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('0.002')
        self._thickness2.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_edit(
        None, _meter_as_m_sheet_edit(), unit='m', source=METER_AS_M_SHEET)
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t2_refusal(dialog, expected, typed, qapp)
        _assert_never_emitted(host, before, typed, '1e+308')
    finally:
        dialog.close()


def test_meter_as_m_total_refuses_and_is_never_emitted(qapp, monkeypatch):
    """1e305 m is ~1e308 mm each; the two-sided sum overflows."""
    import math

    host = RecordingHost(METER_AS_M_SHEET)
    before = host.snapshot()
    expected = THICKNESS_TOTAL_OVERFLOWS.format(unit='m')
    typed = '1e305'
    t_m = float(typed)
    assert math.isfinite(t_m * 1000.0)
    assert not math.isfinite(t_m * 1000.0 + t_m * 1000.0)
    dialog = _meter_as_m_sheet()
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog.side() == 'both'
        dialog._thickness.setText(typed)
        dialog._thickness2.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        _assert_visible_t2_refusal(
            dialog, expected, typed, qapp, focused=False)
        assert dialog.thickness_magnitude() == pytest.approx(t_m)
        assert dialog.thickness2_magnitude() == pytest.approx(t_m)
        _assert_never_emitted(host, before, typed, '1e+305', '1e305')
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText(typed)
        self._thickness2.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    got = ask_thicken_edit(
        None, _meter_as_m_sheet_edit(), unit='m', source=METER_AS_M_SHEET)
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_t_refusal(dialog, expected, typed, qapp)
        _assert_visible_t2_refusal(
            dialog, expected, typed, qapp, focused=False)
        _assert_never_emitted(host, before, typed, '1e+305', '1e305')
    finally:
        dialog.close()


def test_side_switch_clears_stale_total_reason_under_t(qapp):
    dialog = _sheet_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._thickness.setText('1e308')
        dialog._thickness2.setText('1e308')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._thickness_reason.text() == (
            THICKNESS_TOTAL_OVERFLOWS.format(unit='mm'))
        dialog._side.setCurrentIndex(_side_index(dialog, 'one'))
        qapp.processEvents()
        assert dialog._thickness_reason.text() == ''
        assert not dialog._thickness_reason.isVisible()
        assert not dialog._thickness2_reason.isVisible()
        assert dialog.side() == 'one'
    finally:
        dialog.close()


MIXED_T2 = '''\
from kenforma.units import mm, inch
from kenforma.part import Part

part = Part(name='p')

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * mm, 0 * mm),
        (40 * mm, 0 * mm),
        (40 * mm, 20 * mm),
        (0 * mm, 20 * mm),
    ])
    return sk

part.thicken(profile, 2 * mm, side='both', thickness2=3 * inch, name='F')
'''
MIXED_T2_REVERSE = '''\
from kenforma.units import mm, inch
from kenforma.part import Part

part = Part(name='p')

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * inch, 0 * inch),
        (4 * inch, 0 * inch),
        (4 * inch, 2 * inch),
        (0 * inch, 2 * inch),
    ])
    return sk

part.thicken(profile, 2 * inch, side='both', thickness2=3 * mm, name='F')
'''


def test_thicken_prefill_uses_repr_not_g(qapp):
    dialog = ThickenDialog(
        None, unit='mm', thickness=1.23456789, thickness2=9.87654321,
        side='both')
    try:
        assert dialog._thickness.text() == '1.23456789'
        assert dialog._thickness2.text() == '9.87654321'
        assert f'{1.23456789:g}' == '1.23457'
        assert f'{9.87654321:g}' == '9.87654'
        assert dialog.thickness_unchanged() is True
        assert dialog.thickness2_unchanged() is True
    finally:
        dialog.close()


def test_ask_thicken_edit_mixed_t2_saves_entered_inch(qapp, monkeypatch):
    current = thicken_edit_from_source(MIXED_T2, 'F', unit='inch')
    assert isinstance(current, ThickenEdit), current
    assert current.source_unit2 == 'inch'
    typed = display_magnitude(convert_magnitude(3.0, 'mm', 'inch'))

    def fake_exec(self):
        assert self.thickness_unchanged() is True
        self._thickness2.setText(typed)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    asked = ask_thicken_edit(None, current, unit='inch', source=MIXED_T2)
    assert asked is not None
    assert asked.thickness_unchanged is True
    assert asked.thickness2_unchanged is False
    got = apply_edit(MIXED_T2, asked, unit='inch')
    assert isinstance(got, SourceEdit), got
    assert '2 * mm' in got.text
    assert f'thickness2={typed} * inch' in got.text
    assert 'thickness2=3 * inch' not in got.text


def test_ask_thicken_edit_mixed_t2_saves_entered_mm(qapp, monkeypatch):
    current = thicken_edit_from_source(MIXED_T2_REVERSE, 'F', unit='mm')
    assert isinstance(current, ThickenEdit), current
    typed = display_magnitude(convert_magnitude(3.0, 'inch', 'mm'))

    def fake_exec(self):
        self._thickness2.setText(typed)
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    asked = ask_thicken_edit(
        None, current, unit='mm', source=MIXED_T2_REVERSE)
    assert asked is not None
    assert asked.thickness_unchanged is True
    assert asked.thickness2_unchanged is False
    got = apply_edit(MIXED_T2_REVERSE, asked, unit='mm')
    assert isinstance(got, SourceEdit), got
    assert '2 * inch' in got.text
    assert f'thickness2={typed} * mm' in got.text
    assert 'thickness2=3 * mm' not in got.text


def test_ask_thicken_edit_mixed_t2_noop_keeps_bytes(qapp, monkeypatch):
    current = thicken_edit_from_source(MIXED_T2, 'F', unit='inch')
    assert isinstance(current, ThickenEdit), current

    def fake_exec(self):
        return QDialog.DialogCode.Accepted

    monkeypatch.setattr(ThickenDialog, 'exec', fake_exec)
    asked = ask_thicken_edit(None, current, unit='inch', source=MIXED_T2)
    assert asked is not None
    assert asked.thickness_unchanged is True
    assert asked.thickness2_unchanged is True
    got = apply_edit(MIXED_T2, asked, unit='inch')
    assert isinstance(got, SourceEdit), got
    assert got.text == MIXED_T2
