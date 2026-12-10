"""
tests/test_ui_offset_face_finite_boundary.py
===========================================
Non-finite and overflowing signed Offset Face distances stay in the form.

Offscreen Qt. Place/Edit commit is the production dialog plus a
recording callback — no duplicated validators, no mainwindow.py.
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.feature_edit import OffsetFaceEdit, apply_edit  # noqa: E402
from kenforma.ui.hole_emit import replacement_span  # noqa: E402
from kenforma.ui.offset_face_dialog import (  # noqa: E402
    DISTANCE_NEEDED, DISTANCE_NOT_FINITE, NORMAL_GUIDANCE,
    OffsetFaceDialog, ask_offset_face_edit, ask_offset_face_place,
)
from kenforma.ui.offset_face_emit import (  # noqa: E402
    apply_placement as apply_offset,
)
from kenforma.ui.offset_face_place import OffsetFacePlacement  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.source_undo import SourceUndoStack  # noqa: E402
from kenforma.ui.theme import PALETTE_A, contrast_ratio  # noqa: E402


SHOTS = '/tmp'
PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
'''
RAISED = PART + "\npart.offset_face('Box.top', 2.0 * mm, name='Raise')\n"
INCH_PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=1.0 * inch, name='Box')
'''
NONFINITE = ('nan', 'NaN', 'inf', '+inf', '-inf', '1e309')
DUPLICATE_NAME = "A feature named 'Pad' already exists in this part."
EMPTY_NAME = 'A feature name cannot be empty.'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_message_literals():
    assert NORMAL_GUIDANCE == 'Positive is along the face normal.'
    assert DISTANCE_NOT_FINITE == (
        'Offset face distance must be a finite number. '
        'Type a non-zero distance in {unit}.')
    assert DISTANCE_NEEDED == (
        'Offset face needs a non-zero distance in {unit}.')
    assert DISTANCE_NOT_FINITE != DISTANCE_NEEDED
    assert '{unit}' in DISTANCE_NOT_FINITE
    assert '{unit}' in DISTANCE_NEEDED


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str = PART):
        self.source = source
        self.writes: list = []
        self.stack = SourceUndoStack()
        self.callbacks = 0

    def commit_placement(self, placement):
        self.callbacks += 1
        result = apply_offset(self.source, placement)
        if not isinstance(result, SourceEdit):
            return result
        self.stack.as_feature().push(
            result.summary, self.source, result.text)
        self.source = result.text
        self.writes.append(result)
        return result

    def commit_edit(self, asked, *, unit: str = 'mm'):
        self.callbacks += 1
        result = apply_edit(self.source, asked, unit=unit)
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


def _distance_reason(raw: str, unit: str = 'mm') -> str:
    if raw.strip() and _looks_nonfinite(raw):
        return DISTANCE_NOT_FINITE.format(unit=unit)
    return DISTANCE_NEEDED.format(unit=unit)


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


def _shot(widget, name, qapp, *, adjust=True):
    widget.show()
    if adjust:
        widget.adjustSize()
    qapp.processEvents()
    path = os.path.join(SHOTS, f'batch_g_01_{name}.png')
    pix = widget.grab()
    assert not pix.isNull(), name
    assert pix.save(path), path
    assert os.path.isfile(path)
    return path


def _assert_visible_distance_refusal(dialog, expected, typed, qapp):
    qapp.processEvents()
    assert dialog.isVisible()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._distance_reason.isVisible()
    assert dialog._distance_reason.text() == expected
    assert dialog._distance.text() == typed
    assert dialog._note.text() == NORMAL_GUIDANCE
    assert dialog._note.isVisible()
    assert dialog._note.text() != dialog._distance_reason.text()
    sheet = dialog._distance_reason.styleSheet()
    assert 'font-weight: 600' in sheet
    assert dialog._refusal_hex.lower() in sheet.lower()
    bg = dialog.palette().color(QPalette.ColorRole.Window).name()
    assert contrast_ratio(dialog._refusal_hex, bg) >= 3.0
    flags = dialog._distance_reason.textInteractionFlags()
    selectable = (
        Qt.TextInteractionFlag.TextSelectableByKeyboard
        | Qt.TextInteractionFlag.TextSelectableByMouse)
    assert flags & selectable == selectable
    assert dialog._distance_reason.accessibleName() == (
        'Offset face distance reason')
    assert dialog._distance_reason.accessibleDescription() == expected
    focused = dialog.focusWidget()
    assert dialog._distance.hasFocus() or focused is dialog._distance
    assert dialog.distance_magnitude() is None


def _dialog(**kwargs):
    fields = dict(unit='mm', face='Box.top')
    fields.update(kwargs)
    return OffsetFaceDialog(None, **fields)


def _inch_dialog(**kwargs):
    fields = dict(unit='inch', face='Box.top')
    fields.update(kwargs)
    return OffsetFaceDialog(None, **fields)


def _edit(**kwargs):
    fields = dict(
        name='Raise', distance=2.0, unit='mm', faces=('Box.top',),
    )
    fields.update(kwargs)
    return OffsetFaceEdit(**fields)


def _assert_never_emitted(host, before, *banned):
    assert host.snapshot() == before
    text = host.source
    assert text == before[0]
    assert text.count('offset_face') == before[0].count('offset_face')
    for token in banned:
        if token not in before[0]:
            assert token not in text
    assert host.callbacks == before[3]
    assert len(host.writes) == before[4]


@pytest.mark.parametrize('raw', NONFINITE)
@pytest.mark.parametrize('path', ('dialog', 'modal_place', 'modal_edit'))
def test_nonfinite_signed_distance_does_not_accept(
        qapp, monkeypatch, raw, path):
    host = RecordingHost()
    before = host.snapshot()
    expected = _distance_reason(raw)
    if path == 'dialog':
        dialog = _dialog()
        dialog.show()
        qapp.processEvents()
        try:
            dialog._distance.setText(raw)
            qapp.processEvents()
            _click_ok(dialog)
            qapp.processEvents()
            _assert_visible_distance_refusal(dialog, expected, raw, qapp)
            assert host.snapshot() == before
            if raw == 'inf':
                _shot(dialog, 'invalid', qapp)
                dialog.resize(280, max(dialog.sizeHint().height(), 220))
                qapp.processEvents()
                _shot(dialog, 'narrow', qapp, adjust=False)
                dialog._distance.setFocus()
                qapp.processEvents()
                _shot(dialog, 'keyboard_focus', qapp, adjust=False)
        finally:
            dialog.close()
        return

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._distance.setText(raw)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    if path == 'modal_place':
        got = ask_offset_face_place(None, 'Box.top', unit='mm')
    else:
        got = ask_offset_face_edit(None, _edit(), unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_distance_refusal(dialog, expected, raw, qapp)
        _assert_never_emitted(host, before, raw)
        assert 'part.offset_face(' not in host.source
    finally:
        dialog.close()


def test_positive_negative_and_zero_policies_unchanged(qapp, monkeypatch):
    host = RecordingHost()
    dialog = _dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('2')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.distance_magnitude() == pytest.approx(2.0)
        assert dialog._note.text() == NORMAL_GUIDANCE
        assert not dialog._distance_reason.isVisible()
    finally:
        dialog.close()

    dialog = _dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('-1.5')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.distance_magnitude() == pytest.approx(-1.5)
        assert dialog._note.text() == NORMAL_GUIDANCE
    finally:
        dialog.close()

    for raw in ('0', '0.0', '-0', '', 'nope'):
        dialog = _dialog()
        dialog.show()
        qapp.processEvents()
        try:
            dialog._distance.setText(raw)
            qapp.processEvents()
            dialog.accept()
            qapp.processEvents()
            expected = DISTANCE_NEEDED.format(unit='mm')
            _assert_visible_distance_refusal(dialog, expected, raw, qapp)
            assert dialog.distance_magnitude() is None
            assert host.snapshot() == (
                PART, None, None, 0, 0)
        finally:
            dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._distance.setText('-1.5')
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    placed = ask_offset_face_place(None, 'Box.top', unit='mm')
    try:
        assert placed is not None
        assert placed.distance == pytest.approx(-1.5)
        written = host.commit_placement(placed)
        assert isinstance(written, SourceEdit), written
        assert "part.offset_face('Box.top', -1.5 * mm)" in host.source
        assert replacement_span(PART, written.text) is not None
        taken = host.undo()
        assert taken is not None
        assert taken.before == PART
        assert host.source == PART
        assert host.redo() is not None
        assert "part.offset_face('Box.top', -1.5 * mm)" in host.source
    finally:
        captured['dialog'].close()


def test_finite_correction_restores_normal_guidance(qapp, monkeypatch):
    host = RecordingHost(RAISED)
    dialog = _dialog(distance=2.0)
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog._note.text() == NORMAL_GUIDANCE
        dialog._distance.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        expected = DISTANCE_NOT_FINITE.format(unit='mm')
        _assert_visible_distance_refusal(dialog, expected, 'inf', qapp)
        dialog._distance.setText('-4')
        qapp.processEvents()
        assert dialog._distance_reason.text() == ''
        assert not dialog._distance_reason.isVisible()
        assert dialog._note.text() == NORMAL_GUIDANCE
        assert dialog._note.isVisible()
        _shot(dialog, 'corrected', qapp)
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.distance_magnitude() == pytest.approx(-4.0)
    finally:
        dialog.close()

    captured = {}

    def fake_edit(self):
        self.show()
        qapp.processEvents()
        self._distance.setText('NaN')
        self.accept()
        assert self.result() != QDialog.DialogCode.Accepted
        assert self._note.text() == NORMAL_GUIDANCE
        self._distance.setText('-4')
        qapp.processEvents()
        assert self._note.text() == NORMAL_GUIDANCE
        assert not self._distance_reason.isVisible()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_edit)
    asked = ask_offset_face_edit(None, _edit(), unit='mm')
    try:
        assert asked is not None
        assert asked.distance == pytest.approx(-4.0)
        assert asked.name == 'Raise'
        written = host.commit_edit(asked)
        assert isinstance(written, SourceEdit), written
        assert '-4.0 * mm' in host.source
        assert "name='Raise'" in host.source
        taken = host.undo()
        assert taken is not None
        assert taken.before == RAISED
        assert host.source == RAISED
        assert '-4.0 * mm' not in host.source
        assert host.redo() is not None
        assert '-4.0 * mm' in host.source
        assert host.callbacks == 1
        assert len(host.writes) == 1
    finally:
        captured['dialog'].close()


def test_place_and_edit_helpers_never_return_nonfinite_record(
        qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    for raw in NONFINITE:
        opened = []

        def fake_exec(self, typed=raw):
            self.show()
            qapp.processEvents()
            self._distance.setText(typed)
            qapp.processEvents()
            self.accept()
            opened.append(self)
            return self.result()

        monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
        placed = ask_offset_face_place(None, 'Box.top', unit='mm')
        edited = ask_offset_face_edit(None, _edit(), unit='mm')
        try:
            assert placed is None
            assert edited is None
            assert len(opened) == 2
            for dialog in opened:
                assert dialog.result() != QDialog.DialogCode.Accepted
                assert dialog.distance_magnitude() is None
                assert dialog._distance.text() == raw
            _assert_never_emitted(host, before, raw)
        finally:
            for dialog in opened:
                dialog.close()


def test_cancel_escape_no_write(qapp, monkeypatch):
    host = RecordingHost()
    before = host.snapshot()
    dialog = _dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('nan')
        dialog.reject()
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert host.snapshot() == before
        assert 'part.offset_face(' not in host.source
    finally:
        dialog.close()

    dialog = _dialog()
    dialog.show()
    dialog.activateWindow()
    qapp.processEvents()
    try:
        dialog._distance.setText('inf')
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Rejected
        assert host.snapshot() == before
        assert 'part.offset_face(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._distance.setText('inf')
        self.reject()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    got = ask_offset_face_place(None, 'Box.top', unit='mm')
    dialog = captured['dialog']
    try:
        assert got is None
        assert host.snapshot() == before
    finally:
        dialog.close()


def test_name_validation_unchanged(qapp):
    dialog = _dialog(taken_names=('Pad',))
    dialog.show()
    qapp.processEvents()
    try:
        assert dialog._name_field is not None
        dialog._distance.setText('2')
        dialog._name_field.edit.setText('Pad')
        assert dialog._name_field._ok.isEnabled() is False
        dialog.accept()
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._name_field.note.text() == DUPLICATE_NAME
        assert dialog._name_field.edit.selectedText() == 'Pad'
        assert dialog._note.text() == NORMAL_GUIDANCE
        assert not dialog._distance_reason.isVisible()
        dialog._name_field.edit.setText('   ')
        dialog.accept()
        qapp.processEvents()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._name_field.note.text() == EMPTY_NAME
        dialog._name_field.edit.setText('')
        dialog.accept()
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog._chosen_name() == ''
        assert dialog.distance_magnitude() == pytest.approx(2.0)
    finally:
        dialog.close()

    dialog = _dialog(taken_names=('Pad',))
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('2')
        dialog._name_field.edit.setText('Raise')
        assert dialog._name_field._ok.isEnabled() is True
        dialog.accept()
        qapp.processEvents()
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog._chosen_name() == 'Raise'
    finally:
        dialog.close()

    edit_dialog = _dialog(title='Edit Raise', distance=2.0)
    try:
        assert edit_dialog._name_field is None
    finally:
        edit_dialog.close()


def test_inch_1e308_refuses_and_is_never_emitted(qapp, monkeypatch):
    """1e308 inch is finite in the field, inf after pint mm conversion."""
    host = RecordingHost(INCH_PART)
    before = host.snapshot()
    expected = DISTANCE_NOT_FINITE.format(unit='inch')
    typed = '1e308'
    assert float(typed) != float('inf')
    dialog = _inch_dialog()
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText(typed)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_distance_refusal(dialog, expected, typed, qapp)
        assert dialog.distance_magnitude() is None
        _assert_never_emitted(host, before, typed, '1e+308')
        assert 'part.offset_face(' not in host.source
    finally:
        dialog.close()

    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._distance.setText(typed)
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(OffsetFaceDialog, 'exec', fake_exec)
    got = ask_offset_face_place(None, 'Box.top', unit='inch')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_distance_refusal(dialog, expected, typed, qapp)
        _assert_never_emitted(host, before, typed, '1e+308')
        assert 'part.offset_face(' not in host.source
    finally:
        dialog.close()


def test_placement_and_emit_refuse_nonfinite_from_non_dialog_caller():
    host = RecordingHost()
    before = host.snapshot()
    for distance in (float('nan'), float('inf'), float('-inf')):
        with pytest.raises(ValueError, match='non-zero distance'):
            OffsetFacePlacement(face='Box.top', distance=distance)
        payload = SimpleNamespace(
            face='Box.top', distance=distance, name='')
        got = apply_offset(PART, payload)
        assert isinstance(got, Refusal), got
        assert got.message == 'Offset face needs a non-zero distance.'
        assert got.fix == 'Type a finite non-zero distance.'
        assert not isinstance(got, SourceEdit)
        _assert_never_emitted(host, before)
        assert 'part.offset_face(' not in host.source

    inch_host = RecordingHost(INCH_PART)
    inch_before = inch_host.snapshot()
    overflow = OffsetFacePlacement(face='Box.top', distance=1e308)
    got = apply_offset(INCH_PART, overflow)
    assert isinstance(got, Refusal), got
    assert got.message == 'Offset face needs a non-zero distance.'
    _assert_never_emitted(inch_host, inch_before, '1e308', '1e+308')
    assert 'part.offset_face(' not in inch_host.source


def test_refusal_ink_contrasts_on_kenforma_panels(qapp):
    """Palette A panels (#0E1A30) made the construct-time red 1.87:1."""
    dialog = _dialog()
    pal = QPalette(dialog.palette())
    pal.setColor(QPalette.ColorRole.Window, QColor(PALETTE_A.panels))
    dialog.setPalette(pal)
    dialog._distance_reason.setPalette(pal)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._distance.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_distance_refusal(
            dialog, DISTANCE_NOT_FINITE.format(unit='mm'), 'inf', qapp)
        assert contrast_ratio(dialog._refusal_hex, PALETTE_A.panels) >= 3.0
    finally:
        dialog.close()
