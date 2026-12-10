"""
tests/test_ui_shell_finite_boundary.py
=====================================
Non-finite and overflowing wall sizes stay in the Shell form.

Offscreen Qt. Place/Edit commit is the production dialog plus a
recording callback — no duplicated validators, no mainwindow.py.
"""

from __future__ import annotations

import math
import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.feature_edit import (  # noqa: E402
    ShellEdit, apply_edit, shell_edit_from_source,
)
from kenforma.ui.pick_session import (  # noqa: E402
    active, close_for_run, commit, offer_pick,
)
from kenforma.ui.shell_dialog import (  # noqa: E402
    CLICK_TO_OVERRIDE,
    OPENING_HAS_NO_THICKNESS,
    OVERRIDE_EMPTY,
    OVERRIDE_INVALID_MARK,
    OVERRIDE_NEEDS_UNIT,
    OVERRIDE_NOT_A_NUMBER,
    OVERRIDE_NOT_FINITE,
    OVERRIDE_NOT_POSITIVE,
    OVERRIDE_TOO_SMALL,
    THICKNESS_NOT_FINITE,
    THICKNESS_TOO_SMALL,
    ShellDialog, ask_shell_edit, ask_shell_place,
    open_shell_edit, open_shell_place,
)
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.shell_emit import apply_placement  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, contrast_ratio, current_theme, set_current_theme,
)


SHOTS = '/tmp'
OVERFLOW_MM = '1' + ('0' * 309) + ' mm'
METER_OVERFLOW = '1' + ('0' * 308) + ' m'
THICKNESS_NEEDED = 'Shell needs a thickness in mm.'
THICKNESS_FINITE = 'Shell thickness must be a finite number.'
OVERRIDE_FINITE = 'Override thickness must be a finite number.'
THICKNESS_SMALL = (
    'Shell thickness is too small to save at this precision.')
OVERRIDE_SMALL = (
    'Override thickness is too small to save at this precision.')
INVALID_MARK = '(invalid)'
PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
part.extrude(profile, depth=10.0 * mm, name='Box')
'''

HIGH_PRECISION_MAG = 1.23456789

DEFAULT_CASES = (
    ('nan', 'Shell thickness must be a finite number.'),
    ('NaN', 'Shell thickness must be a finite number.'),
    ('inf', 'Shell thickness must be a finite number.'),
    ('+inf', 'Shell thickness must be a finite number.'),
    ('-inf', 'Shell thickness must be a finite number.'),
    ('1e309', 'Shell thickness must be a finite number.'),
    ('', 'Shell needs a thickness in mm.'),
    ('0', 'Shell needs a thickness in mm.'),
    ('-1', 'Shell needs a thickness in mm.'),
    ('nope', 'Shell needs a thickness in mm.'),
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def test_finite_message_literals():
    assert THICKNESS_NOT_FINITE == 'Shell thickness must be a finite number.'
    assert OVERRIDE_NOT_FINITE == 'Override thickness must be a finite number.'
    assert OVERRIDE_INVALID_MARK == '(invalid)'
    assert THICKNESS_FINITE == 'Shell thickness must be a finite number.'
    assert OVERRIDE_FINITE == 'Override thickness must be a finite number.'
    assert THICKNESS_TOO_SMALL == (
        'Shell thickness is too small to save at this precision.')
    assert OVERRIDE_TOO_SMALL == (
        'Override thickness is too small to save at this precision.')
    assert THICKNESS_SMALL == (
        'Shell thickness is too small to save at this precision.')
    assert OVERRIDE_SMALL == (
        'Override thickness is too small to save at this precision.')
    assert INVALID_MARK == '(invalid)'


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str = PART):
        self.source = source
        self.writes: list = []
        self.undos: list = []
        self.redos: list = []
        self.callbacks = 0

    def commit(self, placement):
        self.callbacks += 1
        result = apply_placement(self.source, placement)
        if not isinstance(result, SourceEdit):
            return result
        self.undos.append(self.source)
        self.redos.clear()
        self.source = result.text
        self.writes.append(result)
        return result

    def undo(self):
        if not self.undos:
            return False
        self.redos.append(self.source)
        self.source = self.undos.pop()
        if self.writes:
            self.writes.pop()
        return True

    def redo(self):
        if not self.redos:
            return False
        self.undos.append(self.source)
        self.source = self.redos.pop()
        return True

    def snapshot(self):
        return (
            self.source, tuple(self.undos), tuple(self.redos),
            self.callbacks, len(self.writes),
        )


def _click_ok(dialog):
    box = dialog.findChild(QDialogButtonBox)
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    ok.click()


def _shot(widget, name, qapp, *, adjust=True):
    widget.show()
    if adjust:
        widget.adjustSize()
    qapp.processEvents()
    path = os.path.join(SHOTS, f'be_02_{name}.png')
    pix = widget.grab()
    assert not pix.isNull(), name
    assert pix.save(path), path
    assert os.path.isfile(path)
    return path


def _assert_visible_refusal(dialog, field, expected, typed, qapp):
    qapp.processEvents()
    assert dialog.isVisible()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.isVisible()
    assert dialog._note.text() == expected
    assert field.text() == typed
    sheet = dialog._note.styleSheet()
    assert 'font-weight: 600' in sheet
    assert dialog._refusal_hex.lower() in sheet.lower()
    bg = dialog.palette().color(QPalette.ColorRole.Window).name()
    assert contrast_ratio(dialog._refusal_hex, bg) >= 3.0
    assert field.hasFocus() or dialog.focusWidget() is field


def _fill_thickness(dialog, raw):
    dialog._thickness.setText(raw)


@pytest.mark.parametrize('raw, expected', DEFAULT_CASES)
@pytest.mark.parametrize('path', ('modal', 'pick'))
def test_default_nonfinite_and_overflow_stays_open_without_commit(
        qapp, monkeypatch, path, raw, expected):
    host = RecordingHost()
    before = host.snapshot()
    if path == 'modal':
        captured = {}

        def fake_exec(self):
            self.show()
            qapp.processEvents()
            _fill_thickness(self, raw)
            qapp.processEvents()
            self.accept()
            captured['dialog'] = self
            return self.result()

        monkeypatch.setattr(ShellDialog, 'exec', fake_exec)
        got = ask_shell_place(None, 'Box.top', unit='mm')
        dialog = captured['dialog']
        try:
            assert got is None
            _assert_visible_refusal(
                dialog, dialog._thickness, expected, raw, qapp)
            assert host.snapshot() == before
            if raw == 'inf':
                _shot(dialog, 'default_refusal', qapp)
                dialog.resize(280, max(dialog.sizeHint().height(), 220))
                qapp.processEvents()
                _shot(dialog, 'narrow', qapp, adjust=False)
                dialog._thickness.setFocus()
                qapp.processEvents()
                _shot(dialog, 'focused', qapp, adjust=False)
        finally:
            dialog.close()
        return

    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        session = active()
        assert session is not None
        assert session.owner is dialog
        _fill_thickness(dialog, raw)
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        _assert_visible_refusal(
            dialog, dialog._thickness, expected, raw, qapp)
        assert host.snapshot() == before
        still = active()
        assert still is not None
        assert still.owner is dialog
        assert still is session
    finally:
        close_for_run()
        dialog.close()


def test_override_decimal_overflow_does_not_replace_existing_row(qapp):
    host = RecordingHost()
    before = host.snapshot()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        offer_pick('Box.bottom')
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        selected = dialog._override_list.currentRow()
        old_text = dialog._override_list.item(0).text()
        dialog._override_thickness.setText(OVERFLOW_MM)
        dialog._override_thickness.editingFinished.emit()
        qapp.processEvents()
        assert dialog._override_list.item(0).text() == old_text
        assert dialog._override_list.currentRow() == selected
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
        _assert_visible_refusal(
            dialog, dialog._override_thickness,
            'Override thickness must be a finite number.', OVERFLOW_MM, qapp)
        _shot(dialog, 'override_refusal', qapp)
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
        assert dialog._override_list.item(0).text() == old_text
        assert dialog._override_list.currentRow() == selected
        assert dialog._override_thickness.text() == OVERFLOW_MM
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        assert host.snapshot() == before
        assert active() is not None
    finally:
        close_for_run()
        dialog.close()


def test_invalid_override_cannot_be_added_by_face_pick(qapp):
    dialog = open_shell_place(None, 'Box.top', unit='mm')
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText(OVERFLOW_MM)
        dialog.arm_override()
        assert dialog._note.text() == CLICK_TO_OVERRIDE
        offer_pick('Box.bottom')
        qapp.processEvents()
        assert dialog.face_thickness() == ()
        assert dialog._override_list.count() == 0
        assert dialog._override_thickness.text() == OVERFLOW_MM
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        dialog.arm_override()
        assert dialog._note.text() == CLICK_TO_OVERRIDE
        offer_pick('Box.top')
        assert dialog.face_thickness() == ()
        assert dialog._note.text() == OPENING_HAS_NO_THICKNESS.format(
            face='Box.top')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        offer_pick('Box.bottom')
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
    finally:
        close_for_run()
        dialog.close()


def test_bad_editable_seed_cannot_silently_drop_authored_override(qapp):
    committed = []
    edit = ShellEdit(
        name='Skin', thickness=2.0, openings=('Box.top',),
        face_thickness=(('Box.bottom', float('inf'), 'mm'),),
    )
    dialog = open_shell_edit(None, edit, unit='mm', on_commit=committed.append)
    try:
        assert dialog._override_list.count() == 1
        row_text = dialog._override_list.item(0).text()
        assert row_text == 'Box.bottom = inf mm (invalid)'
        assert '(invalid)' in row_text
        assert not math.isfinite(dialog._overrides[0][1])
        assert dialog.face_thickness() == ()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._override_list.count() == 1
        assert dialog._override_list.item(0).text() == (
            'Box.bottom = inf mm (invalid)')
        assert committed == []
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._note.text() == (
            'Override thickness must be a finite number.')
        dialog._override_thickness.setText('3 mm')
        dialog._override_thickness.editingFinished.emit()
        qapp.processEvents()
        assert dialog.face_thickness() == (('Box.bottom', 3.0, 'mm'),)
        assert '(invalid)' not in dialog._override_list.item(0).text()
        _click_ok(dialog)
        qapp.processEvents()
        assert len(committed) == 1
        assert committed[0].name == 'Skin'
        assert committed[0].thickness == pytest.approx(2.0)
        assert committed[0].face_thickness == (('Box.bottom', 3.0, 'mm'),)
    finally:
        close_for_run()
        dialog.close()


def test_valid_units_and_small_positive_values_still_commit(qapp):
    host = RecordingHost()
    dialog = open_shell_place(
        None, '', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('0.001')
        for face, typed, mag, unit in (
                ('Box.bottom', '3 mm', 3.0, 'mm'),
                ('Box.side_0', '0.125 inch', 0.125, 'inch'),
                ('Box.side_1', '0.125 in', 0.125, 'inch'),
                ('Box.side_2', '1 cm', 1.0, 'cm'),
                ('Box.top', '0.001 m', 0.001, 'meter'),
        ):
            dialog._override_thickness.setText(typed)
            dialog.arm_override()
            offer_pick(face)
        rows = dialog.face_thickness()
        assert rows == (
            ('Box.bottom', 3.0, 'mm'),
            ('Box.side_0', 0.125, 'inch'),
            ('Box.side_1', 0.125, 'inch'),
            ('Box.side_2', 1.0, 'cm'),
            ('Box.top', 0.001, 'meter'),
        )
        before = host.source
        _click_ok(dialog)
        qapp.processEvents()
        assert host.callbacks == 1
        assert len(host.writes) == 1
        assert 'part.shell(0.001 * mm' in host.source
        assert "face_thickness={'Box.bottom': 3.0 * mm" in host.source
        assert host.undo() is True
        assert host.source == before
        assert host.writes == []
        assert host.redo() is True
        assert 'part.shell(0.001 * mm' in host.source
    finally:
        close_for_run()
        dialog.close()


def test_finite_correction_clears_reason(qapp):
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('inf')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == 'Shell thickness must be a finite number.'
        dialog._thickness.setText('2')
        dialog._thickness.textEdited.emit('2')
        qapp.processEvents()
        assert dialog._note.text() == ''
        _shot(dialog, 'corrected', qapp)
        _click_ok(dialog)
        qapp.processEvents()
        assert host.callbacks == 1
        assert 'part.shell(2.0 * mm' in host.source
        assert host.undo() is True
        assert 'part.shell(' not in host.source
    finally:
        close_for_run()
        dialog.close()


def test_refused_direct_pick_commit_keeps_session_for_one_later_write(qapp):
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('inf')
        qapp.processEvents()
        session = active()
        assert session is not None
        assert session.owner is dialog
        commit()
        qapp.processEvents()
        assert host.callbacks == 0
        assert host.writes == []
        assert len(host.undos) == 0
        still = active()
        assert still is not None
        assert still.owner is dialog
        assert dialog.isVisible()
        dialog._thickness.setText('2')
        dialog._thickness.textEdited.emit('2')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert host.callbacks == 1
        assert len(host.writes) == 1
        assert len(host.undos) == 1
        assert 'part.shell(2.0 * mm' in host.source
    finally:
        close_for_run()
        dialog.close()


def test_refused_direct_edit_pick_commit_keeps_session_for_one_later_write(qapp):
    committed = []
    edit = ShellEdit(name='Skin', thickness=2.0, openings=('Box.top',))
    dialog = open_shell_edit(None, edit, unit='mm', on_commit=committed.append)
    try:
        dialog._thickness.setText('nan')
        qapp.processEvents()
        session = active()
        assert session is not None
        assert session.owner is dialog
        commit()
        qapp.processEvents()
        assert committed == []
        still = active()
        assert still is not None
        assert still.owner is dialog
        dialog._thickness.setText('4')
        dialog._thickness.textEdited.emit('4')
        qapp.processEvents()
        _click_ok(dialog)
        qapp.processEvents()
        assert len(committed) == 1
        assert committed[0].thickness == pytest.approx(4.0)
        assert committed[0].name == 'Skin'
    finally:
        close_for_run()
        dialog.close()


def test_computed_fields_preserved(qapp, monkeypatch):
    original_openings = ('FACES',)
    original_overrides = (('Box.bottom', float('inf'), 'mm'),)
    edit = ShellEdit(
        name='Skin', thickness=2.0,
        openings=original_openings, openings_writable=False,
        face_thickness=original_overrides, face_thickness_writable=False,
    )
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        assert self._openings.isEnabled() is False
        assert self._override_list.isEnabled() is False
        assert self._override_thickness.isEnabled() is False
        self._thickness.setText('4')
        self._openings.setText('Box.side_0')
        self.accept()
        captured['dialog'] = self
        captured['openings'] = self.openings()
        captured['face_thickness'] = self.face_thickness()
        return self.result()

    monkeypatch.setattr(ShellDialog, 'exec', fake_exec)
    got = ask_shell_edit(None, edit, unit='mm')
    dialog = captured['dialog']
    try:
        assert got is not None
        assert got.name == 'Skin'
        assert got.thickness == pytest.approx(4.0)
        assert got.openings == original_openings
        assert got.openings_writable is False
        assert got.face_thickness == original_overrides
        assert got.face_thickness_writable is False
        assert captured['openings'] == ()
        assert captured['face_thickness'] == ()
    finally:
        dialog.close()


def test_cancel_escape_invalid_input_no_write(qapp):
    host = RecordingHost()
    before = host.snapshot()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('nan')
        dialog._override_thickness.setText(OVERFLOW_MM)
        dialog.cancel()
        qapp.processEvents()
        assert host.snapshot() == before
        assert active() is None
        assert 'part.shell(' not in host.source
    finally:
        close_for_run()
        dialog.close()

    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('inf')
        dialog.show()
        dialog.activateWindow()
        qapp.processEvents()
        QTest.keyClick(dialog, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert host.snapshot() == before
        assert active() is None
        assert 'part.shell(' not in host.source
    finally:
        close_for_run()
        dialog.close()


def test_existing_override_messages_stay_distinct(qapp):
    dialog = ShellDialog(None, unit='mm', thickness=2.0)
    dialog.show()
    qapp.processEvents()
    try:
        dialog._override_thickness.setText('')
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == OVERRIDE_EMPTY
        dialog._override_thickness.setText('thick')
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        dialog._override_thickness.setText('0 mm')
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == OVERRIDE_NOT_POSITIVE
        dialog._override_thickness.setText('3')
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == OVERRIDE_NEEDS_UNIT
        dialog._override_thickness.setText('inf mm')
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        dialog._override_thickness.setText(OVERFLOW_MM)
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        dialog._override_thickness.setText(METER_OVERFLOW)
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        dialog._override_thickness.setText('0.00001 mm')
        assert dialog.override_thickness_row() is None
        assert dialog._note.text() == (
            'Override thickness is too small to save at this precision.')
        assert OVERRIDE_NOT_FINITE == 'Override thickness must be a finite number.'
        assert THICKNESS_NOT_FINITE == 'Shell thickness must be a finite number.'
        assert OVERRIDE_TOO_SMALL == (
            'Override thickness is too small to save at this precision.')
        assert THICKNESS_TOO_SMALL == (
            'Shell thickness is too small to save at this precision.')
        assert OVERRIDE_INVALID_MARK == '(invalid)'
        assert OVERRIDE_NOT_FINITE != OVERRIDE_NOT_A_NUMBER
        assert OVERRIDE_NOT_FINITE != OVERRIDE_NOT_POSITIVE
        assert THICKNESS_NOT_FINITE != THICKNESS_NEEDED
        assert THICKNESS_TOO_SMALL != THICKNESS_NOT_FINITE
        assert OVERRIDE_TOO_SMALL != OVERRIDE_NOT_FINITE
    finally:
        dialog.close()


def _high_precision_shell_edit():
    mag = HIGH_PRECISION_MAG
    edit = ShellEdit(
        name='Skin', thickness=2.0, openings=('Box.top',),
        face_thickness=(('Box.bottom', mag, 'mm'),),
    )
    return mag, edit


def _assert_high_precision_commit(committed, mag):
    assert len(committed) == 1
    assert committed[0].face_thickness == (('Box.bottom', mag, 'mm'),)
    assert committed[0].face_thickness[0][1] == mag
    assert committed[0].face_thickness[0][1] == 1.23456789
    assert '1.23457' not in repr(committed[0].face_thickness[0][1])
    assert repr(committed[0].face_thickness[0][1]) == '1.23456789'


def test_untouched_high_precision_override_keeps_stored_magnitude(qapp):
    committed = []
    mag, edit = _high_precision_shell_edit()
    dialog = open_shell_edit(None, edit, unit='mm', on_commit=committed.append)
    try:
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        assert dialog._override_thickness.text() == f'{mag:g} mm'
        assert dialog._overrides[0][1] == mag
        _click_ok(dialog)
        qapp.processEvents()
        _assert_high_precision_commit(committed, mag)
    finally:
        close_for_run()
        dialog.close()


def test_untouched_override_survives_focus_then_ok(qapp):
    committed = []
    mag, edit = _high_precision_shell_edit()
    dialog = open_shell_edit(None, edit, unit='mm', on_commit=committed.append)
    try:
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        seeded = dialog._override_thickness.text()
        dialog._override_thickness.setFocus()
        dialog._override_thickness.selectAll()
        qapp.processEvents()
        assert dialog._override_thickness.text() == seeded
        assert dialog._overrides[0][1] == mag
        _click_ok(dialog)
        qapp.processEvents()
        _assert_high_precision_commit(committed, mag)
    finally:
        close_for_run()
        dialog.close()


def test_untouched_override_survives_focus_then_enter(qapp):
    committed = []
    mag, edit = _high_precision_shell_edit()
    dialog = open_shell_edit(None, edit, unit='mm', on_commit=committed.append)
    try:
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        seeded = dialog._override_thickness.text()
        dialog._override_thickness.setFocus()
        qapp.processEvents()
        QTest.keyClick(dialog._override_thickness, Qt.Key.Key_Return)
        qapp.processEvents()
        dialog._override_thickness.editingFinished.emit()
        qapp.processEvents()
        assert dialog._override_thickness.text() == seeded
        assert dialog._overrides[0][1] == mag
        _click_ok(dialog)
        qapp.processEvents()
        _assert_high_precision_commit(committed, mag)
    finally:
        close_for_run()
        dialog.close()


def test_untouched_override_focus_pass_through_keeps_emitted_magnitude(qapp):
    """editingFinished on an untouched override must not round it before OK."""
    committed = []
    mag, edit = _high_precision_shell_edit()
    dialog = open_shell_edit(None, edit, unit='mm', on_commit=committed.append)
    try:
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        seeded = dialog._override_thickness.text()
        stored_before = dialog._overrides[0][1]
        dialog._override_thickness.setFocus()
        qapp.processEvents()
        dialog._override_thickness.clearFocus()
        dialog._override_thickness.editingFinished.emit()
        qapp.processEvents()
        assert dialog._override_thickness.text() == seeded
        assert dialog._overrides[0][1] == stored_before
        assert dialog._overrides[0][1] == mag
        _click_ok(dialog)
        qapp.processEvents()
        _assert_high_precision_commit(committed, mag)
        emitted = committed[0].face_thickness[0][1]
        assert emitted is stored_before or emitted == mag
        assert emitted == 1.23456789
    finally:
        close_for_run()
        dialog.close()


def test_override_overflow_after_unit_conversion_does_not_emit_inf(qapp):
    host = RecordingHost()
    before = host.snapshot()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText(METER_OVERFLOW)
        dialog.arm_override()
        offer_pick('Box.bottom')
        qapp.processEvents()
        assert dialog.face_thickness() == ()
        assert dialog._note.text() == 'Override thickness must be a finite number.'
        _click_ok(dialog)
        qapp.processEvents()
        assert host.snapshot() == before
        assert 'inf' not in host.source
        assert 'inf * mm' not in host.source
        seed = ShellDialog(
            None, unit='mm', thickness=2.0,
            face_thickness=(('Box.bottom', 1e308, 'meter'),))
        seed.show()
        qapp.processEvents()
        try:
            _click_ok(seed)
            qapp.processEvents()
            assert seed.result() != QDialog.DialogCode.Accepted
            assert seed._note.text() == (
                'Override thickness must be a finite number.')
            assert seed._overrides[0][1] == 1e308
            from kenforma.ui.feature_edit import _format_override_literal
            assert _format_override_literal(1e308, 'meter', 'mm') == (
                'inf * mm')
        finally:
            seed.close()
    finally:
        close_for_run()
        dialog.close()


def test_too_small_thickness_refuses_zero_serialization(qapp):
    host = RecordingHost()
    before = host.snapshot()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('0.00001')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == (
            'Shell thickness is too small to save at this precision.')
        assert THICKNESS_TOO_SMALL == (
            'Shell thickness is too small to save at this precision.')
        assert host.snapshot() == before
        dialog._thickness.setText('2')
        dialog._thickness.textEdited.emit('2')
        dialog._override_thickness.setText('0.00001 mm')
        dialog.arm_override()
        offer_pick('Box.bottom')
        qapp.processEvents()
        assert dialog.face_thickness() == ()
        assert dialog._note.text() == (
            'Override thickness is too small to save at this precision.')
        assert OVERRIDE_TOO_SMALL == (
            'Override thickness is too small to save at this precision.')
        _click_ok(dialog)
        qapp.processEvents()
        assert host.snapshot() == before
        assert 'part.shell(' not in host.source
    finally:
        close_for_run()
        dialog.close()


def _shell_source(*, display: str, stored: str) -> str:
    return (
        'from kenforma.units import mm, inch\n'
        'from kenforma.part import Part\n'
        '\n'
        "part = Part(name='box')\n"
        f"part.extrude(profile, depth=10.0 * {display}, name='Box')\n"
        f"part.shell(2.0 * {stored}, name='Skin')\n"
    )


def _open_shell_edit_apply(source, display, on_write):
    initial = shell_edit_from_source(source, 'Skin', unit=display)
    assert isinstance(initial, ShellEdit), initial
    writes = []

    def save(asked):
        result = apply_edit(source, asked, unit=display)
        on_write(result)
        if isinstance(result, SourceEdit):
            writes.append(result)

    dialog = open_shell_edit(
        None, initial, unit=display, on_commit=save)
    return dialog, writes


def test_edit_save_unit_refuses_inf_mm_write(qapp):
    source = _shell_source(display='inch', stored='mm')
    captured = []
    dialog, writes = _open_shell_edit_apply(
        source, 'inch', captured.append)
    try:
        dialog._override_thickness.setText('1' + '0' * 307 + ' inch')
        dialog.arm_override()
        offer_pick('Box.bottom')
        qapp.processEvents()
        dialog.accept()
        qapp.processEvents()
        assert writes == []
        assert captured == []
        assert dialog.isVisible()
        assert dialog._note.text() == (
            'Override thickness must be a finite number.')
        assert OVERRIDE_NOT_FINITE == (
            'Override thickness must be a finite number.')
        from kenforma.ui.feature_edit import _format_override_literal
        assert _format_override_literal(float('1' + '0' * 307), 'inch', 'mm') == (
            'inf * mm')
    finally:
        close_for_run()
        dialog.close()


def test_edit_save_unit_refuses_zero_inch_write(qapp):
    source = _shell_source(display='mm', stored='inch')
    captured = []
    dialog, writes = _open_shell_edit_apply(
        source, 'mm', captured.append)
    try:
        dialog._override_thickness.setText('0.00001 inch')
        dialog.arm_override()
        offer_pick('Box.bottom')
        qapp.processEvents()
        dialog.accept()
        qapp.processEvents()
        assert writes == []
        assert captured == []
        assert dialog.isVisible()
        assert dialog._note.text() == (
            'Override thickness is too small to save at this precision.')
        assert OVERRIDE_TOO_SMALL == (
            'Override thickness is too small to save at this precision.')
        from kenforma.ui.feature_edit import _format_override_literal
        assert _format_override_literal(0.00001, 'inch', 'inch') == (
            '0.0 * inch')
    finally:
        close_for_run()
        dialog.close()


def test_edit_save_unit_accepts_mixed_mm_in_inch_dialog(qapp):
    source = _shell_source(display='inch', stored='inch')
    captured = []
    dialog, writes = _open_shell_edit_apply(
        source, 'inch', captured.append)
    try:
        dialog._override_thickness.setText('0.001 mm')
        dialog.arm_override()
        offer_pick('Box.bottom')
        qapp.processEvents()
        assert dialog.face_thickness() == (('Box.bottom', 0.001, 'mm'),)
        dialog.accept()
        qapp.processEvents()
        assert len(writes) == 1
        assert len(captured) == 1
        assert isinstance(captured[0], SourceEdit)
        text = writes[0].text
        assert "face_thickness={'Box.bottom': 0.000039370079 * inch}" in text
        assert 'inf' not in text
        number = text.split("'Box.bottom': ", 1)[1].split(' * ', 1)[0]
        assert float(number) > 0.0
    finally:
        close_for_run()
        dialog.close()


def test_apply_edit_guard_refuses_emitted_inf_mm():
    source = _shell_source(display='inch', stored='mm')
    got = apply_edit(
        source,
        ShellEdit(
            name='Skin', thickness=2.0,
            face_thickness=(
                ('Box.bottom', float('1' + '0' * 307), 'inch'),),
        ),
        unit='inch',
    )
    assert isinstance(got, Refusal), got
    assert not isinstance(got, SourceEdit)
    assert got.message == 'Override thickness must be a finite number.'
    assert got.fix == 'Choose a finite, saveable thickness.'


def test_apply_edit_guard_refuses_emitted_zero_inch():
    source = _shell_source(display='mm', stored='inch')
    got = apply_edit(
        source,
        ShellEdit(
            name='Skin', thickness=2.0,
            face_thickness=(('Box.bottom', 0.00001, 'inch'),),
        ),
        unit='mm',
    )
    assert isinstance(got, Refusal), got
    assert not isinstance(got, SourceEdit)
    assert got.message == (
        'Override thickness is too small to save at this precision.')
    assert got.fix == 'Choose a finite, saveable thickness.'


def test_apply_edit_guard_refuses_unsaveable_thickness():
    source = _shell_source(display='mm', stored='mm')
    got = apply_edit(
        source,
        ShellEdit(name='Skin', thickness=0.00001),
        unit='mm',
    )
    assert isinstance(got, Refusal), got
    assert not isinstance(got, SourceEdit)
    assert got.message == (
        'Shell thickness is too small to save at this precision.')
    assert got.fix == 'Choose a finite, saveable thickness.'


COMPUTED_TINY_WALLS = '''\
from kenforma.units import mm
from kenforma.part import Part

WALLS = {'Box.bottom': 0.00001 * mm}
part = Part(name='box')
part.extrude(profile, depth=10.0 * mm, name='Box')
part.shell(2.0 * mm, face_thickness=WALLS, name='Skin')
'''


def test_apply_edit_preserves_computed_tiny_override_on_thickness_edit():
    walls_span = "WALLS = {'Box.bottom': 0.00001 * mm}"
    assert walls_span in COMPUTED_TINY_WALLS
    feat = SimpleNamespace(
        name='Skin', kind='shell',
        params={
            'thickness_si': 0.002,
            'openings': (),
            'face_thickness': {'Box.bottom': 1e-8},
        },
    )
    initial = shell_edit_from_source(
        COMPUTED_TINY_WALLS, 'Skin', feat, unit='mm')
    assert isinstance(initial, ShellEdit), initial
    assert initial.face_thickness_writable is False
    assert initial.face_thickness == (('Box.bottom', 0.00001, 'mm'),)
    asked = ShellEdit(
        name='Skin', thickness=3.0,
        face_thickness=(('Box.bottom', 0.00001, 'mm'),),
        face_thickness_writable=False,
    )
    got = apply_edit(COMPUTED_TINY_WALLS, asked, unit='mm')
    assert isinstance(got, SourceEdit), got
    assert not isinstance(got, Refusal)
    assert 'part.shell(3.0 * mm' in got.text
    assert 'face_thickness=WALLS' in got.text
    assert walls_span in got.text
    assert got.text.count(walls_span) == COMPUTED_TINY_WALLS.count(walls_span)
    assert "0.0 * mm" not in got.text.split('part.shell', 1)[-1]


@pytest.mark.xdist_group('real_display_focus')
def test_refusal_ink_contrasts_on_kenforma_stylesheet_before_show(qapp):
    """Palette A panels (#0E1A30) made construct-time red 1.87:1."""
    from kenforma.ui.app import application_stylesheet

    previous_theme = current_theme()
    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        dialog = ShellDialog(
            None, unit='mm', thickness=2.0,
            face_thickness=(('Box.bottom', float('inf'), 'mm'),),
        )
        assert dialog._note.text() == OVERRIDE_NOT_FINITE
        dialog.show()
        qapp.processEvents()
        assert contrast_ratio(dialog._refusal_hex, PALETTE_A.panels) >= 3.0
        assert dialog._refusal_hex.lower() == '#ff8fae'
    finally:
        if dialog is not None:
            dialog.close()
        set_current_theme(previous_theme, settings=None)
        qapp.setStyleSheet(previous_sheet)
        qapp.setPalette(previous_palette)
