"""
tests/test_ui_rib_draft_finite_boundary.py
=========================================
Non-finite Rib thickness and Draft angle stay in the form.

Offscreen Qt. Place/Edit commit is the production dialog plus the
existing emitter/caller boundary — no duplicated validators, no
mainwindow.py, no second undo stack.
"""

from __future__ import annotations

import math
import os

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

from kenforma.ui.draft_dialog import (  # noqa: E402
    DraftDialog, ask_draft_edit, ask_draft_place,
)
from kenforma.ui.draft_emit import apply_placement as apply_draft_placement  # noqa: E402
from kenforma.ui.draft_place import DraftPlacement  # noqa: E402
from kenforma.ui.extrude_emit import bind_unique_sketch_def  # noqa: E402
from kenforma.ui.feature_edit import (  # noqa: E402
    DraftEdit, RibEdit, apply_edit,
)
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.rib_dialog import (  # noqa: E402
    RibDialog, ask_rib_edit, ask_rib_place, thickness_note,
)
from kenforma.ui.rib_emit import apply_placement as apply_rib_placement  # noqa: E402
from kenforma.ui.rib_place import RibPlacement  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, contrast_ratio, current_theme, set_current_theme,
)


SHOTS = '/tmp'
RIB_FINITE_REASON = 'Rib thickness must be a finite number.'
DRAFT_FINITE_REASON = 'Draft angle must be a finite number.'
RIB_NEEDED_MM = 'Rib needs a thickness in mm.'
DRAFT_NEEDED_DEGREE = (
    'Draft needs a non-zero angle in degree, inside ±90 degrees.')
DRAFT_NEEDED_RADIAN = (
    'Draft needs a non-zero angle in radian, inside ±90 degrees.')
NONFINITE_TEXTS = ('nan', 'NaN', 'inf', '+inf', '-inf', '1e309')

RIB_PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def rib_profile(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(10 * mm, 10 * mm)
    sk.line(a, b)
    return sk

part.extrude(pad, depth=8.0 * mm, name='Pad')
'''

INCH_PART = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def rib_profile(sk):
    a = sk.point(0 * inch, 0 * inch)
    b = sk.point(10 * inch, 10 * inch)
    sk.line(a, b)
    return sk

part.extrude(pad, depth=8.0 * inch, name='Pad')
'''

DRAFT_PART = '''\
from kenforma.units import mm
from kenforma.part import Part

THICK = 10.0 * mm

part = Part(name='box')
Box = part.extrude(profile, depth=THICK, name='Box')
'''

RIB_NAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')

@part.sketch(part.XY_plane)
def rib_profile(sk):
    a = sk.point(0 * mm, 0 * mm)
    b = sk.point(10 * mm, 10 * mm)
    sk.line(a, b)
    return sk

part.extrude(pad, depth=8.0 * mm, name='Pad')
part.rib(rib_profile, thickness=4.0 * mm, name='Gusset')
'''

DRAFT_NAMED = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='box')
Box = part.extrude(profile, depth=10.0 * mm, name='Box')
part.draft('Box.side_0', 2.0 * degree, name='Taper')
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str):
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

    def commit_rib_place(self, asked, *, sketch_lineno: int,
                         sketch_name: str):
        thickness, side, direction, flip = asked
        placement = RibPlacement(
            sketch_lineno=sketch_lineno,
            sketch_name=sketch_name,
            thickness=thickness,
            thickness_side=side,
            direction=direction,
            flip=flip,
        )
        return self._record(apply_rib_placement(self.source, placement))

    def commit_rib_edit(self, edit: RibEdit, *, unit: str = 'mm'):
        return self._record(apply_edit(self.source, edit, unit=unit))

    def commit_draft_place(self, placement: DraftPlacement):
        return self._record(apply_draft_placement(self.source, placement))

    def commit_draft_edit(self, edit: DraftEdit, *, unit: str = 'degree'):
        return self._record(apply_edit(self.source, edit, unit=unit))

    def undo(self) -> bool:
        self.undo_calls += 1
        if not self.undos:
            return False
        self.redos.append(self.source)
        self.source = self.undos.pop()
        if self.writes:
            self.writes.pop()
        return True

    def snapshot(self):
        return (
            self.source, tuple(self.undos), tuple(self.redos),
            self.commit_calls, self.undo_calls, len(self.writes),
        )


def _shot(widget, name, qapp, *, adjust=True):
    widget.show()
    if adjust:
        widget.adjustSize()
    qapp.processEvents()
    path = os.path.join(SHOTS, f'batch_f_01_{name}.png')
    pix = widget.grab()
    assert not pix.isNull(), name
    assert pix.save(path), path
    assert os.path.isfile(path)
    return path


def _assert_visible_refusal(dialog, field, expected, typed, qapp):
    qapp.processEvents()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.isVisible()
    assert dialog._note.text() == expected
    assert field.text() == typed
    assert dialog._note.accessibleDescription() == expected
    sheet = dialog._note.styleSheet()
    assert 'font-weight: 600' in sheet
    assert dialog._refusal_hex.lower() in sheet.lower()
    bg = dialog.palette().color(QPalette.ColorRole.Window).name()
    assert contrast_ratio(dialog._refusal_hex, bg) >= 3.0
    flags = dialog._note.textInteractionFlags()
    assert flags & Qt.TextInteractionFlag.TextSelectableByKeyboard
    if dialog.isVisible():
        assert field.hasFocus() or dialog.focusWidget() is field


def _rib_sketch_binding(source: str = RIB_PART):
    binding = bind_unique_sketch_def(source)
    assert not isinstance(binding, Refusal), binding
    return binding


@pytest.mark.parametrize('raw', NONFINITE_TEXTS)
def test_rib_nonfinite_never_accepts(qapp, raw):
    host = RecordingHost(RIB_PART)
    before = host.snapshot()
    dialog = RibDialog(
        None, unit='mm', thickness=4.0, sketch_name='rib_profile')
    try:
        dialog.show()
        qapp.processEvents()
        dialog._thickness.setText(raw)
        qapp.processEvents()
        dialog.accept()
        _assert_visible_refusal(
            dialog, dialog._thickness, RIB_FINITE_REASON, raw, qapp)
        assert dialog.thickness_magnitude() is None
        assert host.snapshot() == before
        if raw == 'nan':
            _shot(dialog, 'rib_refusal', qapp)
            dialog.resize(280, max(dialog.sizeHint().height(), 220))
            qapp.processEvents()
            _shot(dialog, 'rib_narrow', qapp, adjust=False)
            dialog._thickness.setFocus()
            qapp.processEvents()
            _shot(dialog, 'rib_focus', qapp, adjust=False)
    finally:
        dialog.close()


def test_rib_inch_1e308_never_emits(qapp, monkeypatch):
    host = RecordingHost(INCH_PART)
    before = host.snapshot()
    captured = {}

    def fake_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('1e308')
        qapp.processEvents()
        self.accept()
        captured['dialog'] = self
        return self.result()

    monkeypatch.setattr(RibDialog, 'exec', fake_exec)
    got = ask_rib_place(None, sketch_name='rib_profile', unit='inch')
    dialog = captured['dialog']
    try:
        assert got is None
        _assert_visible_refusal(
            dialog, dialog._thickness, RIB_FINITE_REASON, '1e308', qapp)
        assert dialog.thickness_magnitude() is None
        assert host.snapshot() == before
        assert 'part.rib(' not in host.source
        assert '1e+308' not in host.source
        assert '1e308' not in host.source
    finally:
        dialog.close()


@pytest.mark.parametrize('raw', (float('nan'), float('inf')))
def test_rib_emit_refuses_nonfinite_thickness(raw):
    host = RecordingHost(RIB_PART)
    before = host.snapshot()
    binding = _rib_sketch_binding(RIB_PART)
    placement = RibPlacement(
        sketch_lineno=binding.lineno,
        sketch_name='rib_profile',
        thickness=raw,
    )
    got = apply_rib_placement(RIB_PART, placement)
    assert isinstance(got, Refusal)
    assert host.snapshot() == before
    assert 'part.rib(' not in host.source


@pytest.mark.parametrize('unit', ('degree', 'radian'))
@pytest.mark.parametrize('raw', ('nan', 'NaN'))
def test_draft_nan_never_accepts(qapp, unit, raw):
    host = RecordingHost(DRAFT_PART)
    before = host.snapshot()
    dialog = DraftDialog(
        None, unit=unit, faces=('Box.side_0',), direction='+Z',
        neutral='Box.bottom', title='Draft face')
    try:
        dialog.show()
        qapp.processEvents()
        pull = dialog._direction.text()
        faces = dialog._faces.text()
        neutral = dialog._neutral.text()
        dialog._angle.setText(raw)
        qapp.processEvents()
        dialog.accept()
        _assert_visible_refusal(
            dialog, dialog._angle, DRAFT_FINITE_REASON, raw, qapp)
        assert dialog.angle_magnitude() is None
        assert dialog._faces.text() == faces
        assert dialog._direction.text() == pull
        assert dialog._neutral.text() == neutral
        assert host.snapshot() == before
        if unit == 'degree' and raw == 'nan':
            _shot(dialog, 'draft_refusal', qapp)
            dialog.resize(280, max(dialog.sizeHint().height(), 220))
            qapp.processEvents()
            _shot(dialog, 'draft_narrow', qapp, adjust=False)
            dialog._angle.setFocus()
            qapp.processEvents()
            _shot(dialog, 'draft_focus', qapp, adjust=False)
        dialog._angle.setText('inf')
        qapp.processEvents()
        dialog.accept()
        assert dialog.result() != QDialog.DialogCode.Accepted
        assert dialog._angle.text() == 'inf'
        assert dialog.angle_magnitude() is None
        assert host.snapshot() == before
    finally:
        dialog.close()


@pytest.mark.parametrize('unit, typed, expect_ok, expected_note', (
    ('degree', '90', False, DRAFT_NEEDED_DEGREE),
    ('degree', '-90', False, DRAFT_NEEDED_DEGREE),
    ('degree', '90.0', False, DRAFT_NEEDED_DEGREE),
    ('degree', '0', False, DRAFT_NEEDED_DEGREE),
    ('degree', '2', True, ''),
    ('degree', '-3', True, ''),
    ('degree', '45', True, ''),
    ('radian', repr(math.pi / 2.0), False, DRAFT_NEEDED_RADIAN),
    ('radian', repr(-math.pi / 2.0), False, DRAFT_NEEDED_RADIAN),
    ('radian', '0', False, DRAFT_NEEDED_RADIAN),
    ('radian', '0.2', True, ''),
    ('radian', '-0.2', True, ''),
))
def test_draft_existing_boundaries_and_negative_angles_unchanged(
        qapp, unit, typed, expect_ok, expected_note):
    dialog = DraftDialog(
        None, unit=unit, faces=('Box.side_0',), direction='+X',
        title='Draft face')
    try:
        dialog._angle.setText(typed)
        dialog.accept()
        if expect_ok:
            assert dialog.result() == QDialog.DialogCode.Accepted
            assert dialog.angle_magnitude() == pytest.approx(float(typed))
            assert dialog._note.text() == expected_note
        else:
            assert dialog.result() != QDialog.DialogCode.Accepted
            assert dialog.angle_magnitude() is None
            assert dialog._note.text() == expected_note
            assert dialog._angle.text() == typed
        assert dialog._faces.text()
        assert dialog._direction.text()
    finally:
        dialog.close()


def test_rib_invalid_feedback_survives_side_changes(qapp):
    dialog = RibDialog(
        None, unit='mm', thickness=4.0, thickness_side='both',
        sketch_name='rib_profile')
    try:
        dialog.show()
        qapp.processEvents()
        assert 'Each side (2T)' in [
            dialog._side.itemText(i) for i in range(dialog._side.count())]
        dialog._thickness.setText('NaN')
        dialog.accept()
        _assert_visible_refusal(
            dialog, dialog._thickness, RIB_FINITE_REASON, 'NaN', qapp)
        preview = thickness_note('one', 'mm', None)
        dialog._side.setCurrentIndex(dialog._side.findData('one'))
        qapp.processEvents()
        assert dialog.thickness_side() == 'one'
        assert dialog._note.text() == RIB_FINITE_REASON
        assert dialog._note.text() != preview
        assert 'Total thickness' not in dialog._note.text()
        assert dialog._thickness.text() == 'NaN'
        dialog._direction.setCurrentIndex(dialog._direction.findData('normal'))
        qapp.processEvents()
        assert dialog.direction() == 'normal'
        assert dialog._note.text() == RIB_FINITE_REASON
        parallel = dialog._direction.itemData(0, Qt.ItemDataRole.ToolTipRole)
        normal = dialog._direction.itemData(1, Qt.ItemDataRole.ToolTipRole)
        assert 'gusset' in str(parallel).lower()
        assert 'web' in str(normal).lower()
        dialog._side.setCurrentIndex(dialog._side.findData('both'))
        qapp.processEvents()
        assert dialog.thickness_side() == 'both'
        assert dialog._note.text() == RIB_FINITE_REASON
        assert dialog._thickness.text() == 'NaN'
    finally:
        dialog.close()


def test_valid_correction_clears_reason(qapp):
    inch = RibDialog(
        None, unit='inch', thickness=0.08, thickness_side='one',
        direction='parallel', flip=True, sketch_name='rib_profile')
    try:
        inch.show()
        qapp.processEvents()
        inch._thickness.setText('inf')
        inch.accept()
        assert inch._note.text() == RIB_FINITE_REASON
        inch._thickness.setText('0.08')
        qapp.processEvents()
        assert inch._note.text() != RIB_FINITE_REASON
        assert 'on one side' in inch._note.text()
        assert 'inch' in inch._note.text()
        assert 'font-weight: 600' not in inch._note.styleSheet()
        inch.accept()
        assert inch.result() == QDialog.DialogCode.Accepted
        assert inch.thickness_magnitude() == pytest.approx(0.08)
        assert inch.flip() is True
        _shot(inch, 'rib_corrected', qapp)
    finally:
        inch.close()

    rib_host = RecordingHost(RIB_PART)
    rib_before = rib_host.source
    rib = RibDialog(
        None, unit='mm', thickness=4.0, thickness_side='one',
        direction='parallel', flip=True, sketch_name='rib_profile')
    try:
        rib._thickness.setText('inf')
        rib.accept()
        assert rib._note.text() == RIB_FINITE_REASON
        rib._thickness.setText('4')
        qapp.processEvents()
        assert 'font-weight: 600' not in rib._note.styleSheet()
        rib.accept()
        assert rib.result() == QDialog.DialogCode.Accepted
        asked = (
            rib.thickness_magnitude(),
            rib.thickness_side(),
            rib.direction(),
            rib.flip(),
        )
        binding = _rib_sketch_binding(rib_host.source)
        got = rib_host.commit_rib_place(
            asked, sketch_lineno=binding.lineno, sketch_name='rib_profile')
        assert isinstance(got, SourceEdit)
        assert rib_host.commit_calls == 1
        assert 'part.rib(rib_profile, thickness=4.0 * mm' in rib_host.source
        assert "thickness_side='one'" in rib_host.source
        assert rib_host.undo() is True
        assert rib_host.source == rib_before
        assert rib_host.writes == []
    finally:
        rib.close()

    draft_host = RecordingHost(DRAFT_PART)
    draft_before = draft_host.source
    draft = DraftDialog(
        None, unit='degree', faces=('Box.side_0',), direction='+Z',
        title='Draft face')
    try:
        draft.show()
        qapp.processEvents()
        draft._angle.setText('nan')
        draft.accept()
        assert draft._note.text() == DRAFT_FINITE_REASON
        draft._angle.setText('-3')
        qapp.processEvents()
        assert draft._note.text() == ''
        draft.accept()
        assert draft.result() == QDialog.DialogCode.Accepted
        placement = DraftPlacement(
            face='Box.side_0',
            angle=draft.angle_magnitude(),
            direction='+Z',
            angle_unit='degree',
        )
        got = draft_host.commit_draft_place(placement)
        assert isinstance(got, SourceEdit)
        assert draft_host.commit_calls == 1
        assert "part.draft('Box.side_0', -3.0 * degree)" in draft_host.source
        assert draft_host.undo() is True
        assert draft_host.source == draft_before
        _shot(draft, 'draft_corrected', qapp)
    finally:
        draft.close()

    named_rib = RecordingHost(RIB_NAMED)
    named_before = named_rib.source
    edit_dialog = RibDialog(
        None, unit='mm', thickness=4.0, title='Edit Gusset',
        sketch_name='rib_profile')
    try:
        edit_dialog._thickness.setText('1e309')
        edit_dialog.accept()
        assert edit_dialog._note.text() == RIB_FINITE_REASON
        edit_dialog._thickness.setText('6')
        qapp.processEvents()
        edit_dialog.accept()
        assert edit_dialog.result() == QDialog.DialogCode.Accepted
        got = named_rib.commit_rib_edit(
            RibEdit(
                name='Gusset',
                thickness=edit_dialog.thickness_magnitude(),
                thickness_side=edit_dialog.thickness_side(),
                direction=edit_dialog.direction(),
                flip=edit_dialog.flip(),
                sketch='rib_profile',
            ),
            unit='mm',
        )
        assert isinstance(got, SourceEdit)
        assert 'thickness=6.0 * mm' in named_rib.source
        assert named_rib.undo() is True
        assert named_rib.source == named_before
        assert named_rib.undo_calls == 1
    finally:
        edit_dialog.close()


def test_modal_helpers_return_no_invalid_record(qapp, monkeypatch):
    rib_host = RecordingHost(RIB_PART)
    rib_before = rib_host.snapshot()
    captured = {}

    def rib_exec(self):
        self.show()
        qapp.processEvents()
        self._thickness.setText('+inf')
        self.accept()
        captured['rib'] = self
        return self.result()

    monkeypatch.setattr(RibDialog, 'exec', rib_exec)
    placed = ask_rib_place(None, sketch_name='rib_profile', unit='mm')
    edited = ask_rib_edit(
        None,
        RibEdit(name='Gusset', thickness=4.0, thickness_side='one',
                direction='parallel', flip=True, sketch='rib_profile'),
        unit='mm',
    )
    dialog = captured['rib']
    try:
        assert placed is None
        assert edited is None
        _assert_visible_refusal(
            dialog, dialog._thickness, RIB_FINITE_REASON, '+inf', qapp)
        assert rib_host.snapshot() == rib_before
    finally:
        dialog.close()

    draft_host = RecordingHost(DRAFT_PART)
    draft_before = draft_host.snapshot()

    def draft_exec(self):
        self.show()
        qapp.processEvents()
        self._angle.setText('NaN')
        self.accept()
        captured['draft'] = self
        return self.result()

    monkeypatch.setattr(DraftDialog, 'exec', draft_exec)
    placed = ask_draft_place(None, 'Box.side_0', unit='degree')
    edited = ask_draft_edit(
        None,
        DraftEdit(name='Taper', angle=5.0, angle_unit='degree',
                  faces=('Box.side_0',), direction='+Z',
                  neutral='Box.bottom'),
        unit='degree',
    )
    dialog = captured['draft']
    try:
        assert placed is None
        assert edited is None
        _assert_visible_refusal(
            dialog, dialog._angle, DRAFT_FINITE_REASON, 'NaN', qapp)
        assert dialog._faces.text() == 'Box.side_0'
        assert dialog._direction.text() == '+Z'
        assert 'Box.bottom' in dialog._neutral.text()
        assert draft_host.snapshot() == draft_before
    finally:
        dialog.close()


def test_cancel_escape_no_write(qapp, monkeypatch):
    rib_host = RecordingHost(RIB_PART)
    draft_host = RecordingHost(DRAFT_PART)
    rib_before = rib_host.snapshot()
    draft_before = draft_host.snapshot()

    rib = RibDialog(
        None, unit='mm', thickness=4.0, sketch_name='rib_profile')
    try:
        rib.show()
        qapp.processEvents()
        rib._thickness.setText('nan')
        rib.accept()
        assert rib._note.text() == RIB_FINITE_REASON
        QTest.keyClick(rib, Qt.Key.Key_Escape)
        qapp.processEvents()
        assert rib.result() == QDialog.DialogCode.Rejected
        assert rib._thickness.text() == 'nan'
        assert rib_host.snapshot() == rib_before
    finally:
        rib.close()

    draft = DraftDialog(
        None, unit='degree', faces=('Box.side_0',), title='Draft face')
    try:
        draft.show()
        qapp.processEvents()
        draft._angle.setText('nan')
        draft.accept()
        box = draft.findChild(QDialogButtonBox)
        cancel = box.button(QDialogButtonBox.StandardButton.Cancel)
        cancel.click()
        qapp.processEvents()
        assert draft.result() == QDialog.DialogCode.Rejected
        assert draft._angle.text() == 'nan'
        assert draft_host.snapshot() == draft_before
    finally:
        draft.close()

    monkeypatch.setattr(
        RibDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    monkeypatch.setattr(
        DraftDialog, 'exec', lambda self: QDialog.DialogCode.Rejected)
    assert ask_rib_place(None, sketch_name='rib_profile') is None
    assert ask_rib_edit(
        None,
        RibEdit(name='Gusset', thickness=4.0),
        unit='mm',
    ) is None
    assert ask_draft_place(None, 'Box.side_0') is None
    assert ask_draft_edit(
        None,
        DraftEdit(name='Taper', angle=2.0, faces=('Box.side_0',)),
        unit='degree',
    ) is None
    assert rib_host.snapshot() == rib_before
    assert draft_host.snapshot() == draft_before
    assert rib_host.commit_calls == 0
    assert draft_host.commit_calls == 0
    assert rib_host.undo_calls == 0
    assert draft_host.undo_calls == 0


@pytest.mark.xdist_group('real_display_focus')
def test_rib_refusal_ink_contrasts_on_kenforma_stylesheet_before_show(qapp):
    """Palette A panels (#0E1A30) made construct-time red 1.87:1."""
    from kenforma.ui.app import application_stylesheet

    previous_theme = current_theme()
    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        dialog = RibDialog(
            None, unit='mm', thickness=4.0, sketch_name='rib_profile')
        dialog._thickness.setText('nan')
        dialog.accept()
        assert dialog._note.text() == RIB_FINITE_REASON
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


@pytest.mark.xdist_group('real_display_focus')
def test_draft_refusal_ink_contrasts_on_kenforma_stylesheet_before_show(qapp):
    """Palette A panels (#0E1A30) made construct-time red 1.87:1."""
    from kenforma.ui.app import application_stylesheet

    previous_theme = current_theme()
    previous_sheet = qapp.styleSheet()
    previous_palette = QPalette(qapp.palette())
    dialog = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        dialog = DraftDialog(
            None, unit='degree', angle=2.0, faces=('Box.side_0',))
        dialog._angle.setText('nan')
        dialog.accept()
        assert dialog._note.text() == DRAFT_FINITE_REASON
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
