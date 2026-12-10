"""
tests/test_ui_refusal_followups_l7.py
====================================
L7 follow-ups: Shell override refusals survive picks; Rib/Draft
notes stay above OK/Cancel at minimum width; Offset Entities
remedy is fully visible without adjustSize().

Offscreen Qt. Copy pins are the literals written here. UXC reviews
the reflow screenshots in futuristic_blue; this file does not
author a UXC verdict.

Screenshots: /tmp/batch-l7-followups-{draft,rib}-{216,259,365}-{12,14}pt.png
             /tmp/batch-l7-followups-offset-*.png
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialogButtonBox,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.draft_dialog import DraftDialog  # noqa: E402
from kenforma.ui.feature_edit import ShellEdit  # noqa: E402
from kenforma.ui.pick_session import (  # noqa: E402
    active, close_for_run, offer_pick,
)
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.rib_dialog import RibDialog  # noqa: E402
from kenforma.ui.shell_dialog import open_shell_edit, open_shell_place  # noqa: E402
from kenforma.ui.shell_emit import apply_placement  # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, current_theme, set_current_theme,
)


OVERRIDE_TOO_SMALL = (
    'Override thickness is too small to save at this precision.')
OVERRIDE_NOT_A_NUMBER = 'Override thickness is not a number.'
THICKNESS_FINITE = 'Shell thickness must be a finite number.'
COMPUTED_COPY = 'Openings are computed in the file — edit them there.'
DRAFT_ABC_DEGREE = 'Draft angle must be a number in degree, such as 3.'
DRAFT_ABC_RADIAN = 'Draft angle must be a number in radian, such as 0.5.'
RIB_ABC_MM = 'Rib thickness must be a number in mm, such as 2.5.'
RIB_COMMA_12_50 = 'Use a point for decimals: 12.50, not 12,50.'
COLLAPSE_MESSAGE = 'inward offset collapses a segment'
HINT_PREVIEW_REFUSAL = 'Change the distance or Reverse.'
PART = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='box')
part.extrude(profile, depth=10.0 * mm, name='Box')
'''
SHOT_DRAFT_RIB = '/tmp/batch-l7-followups-{kind}-{width}-{pt}pt.png'
SHOT_OFFSET = '/tmp/batch-l7-followups-offset-{palette}-{when}.png'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_pick_session_leak():
    yield
    close_for_run()
    assert active() is None


class RecordingHost:
    """Production emit/undo boundary without constructing the window."""

    def __init__(self, source: str = PART):
        self.source = source
        self.writes: list = []
        self.callbacks = 0

    def commit(self, placement):
        self.callbacks += 1
        result = apply_placement(self.source, placement)
        if not isinstance(result, SourceEdit):
            return result
        self.source = result.text
        self.writes.append(result)
        return result


def _click_ok(dialog, qapp=None) -> None:
    box = dialog.findChild(QDialogButtonBox)
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    ok.click()
    if qapp is not None:
        qapp.processEvents()


def _snapshot_app(app):
    return (
        app.styleSheet(),
        QPalette(app.palette()),
        QFont(app.font()),
        current_theme(),
    )


def _assert_app_unchanged(app, sheet, palette, font, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert app.font() == font
    assert current_theme() is theme


def _restore_app(app, sheet, palette, font, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setFont(font)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _close_dialog(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _cleanup(dialog, app, sheet, palette, font, theme) -> None:
    close_for_run()
    assert active() is None
    _close_dialog(dialog)
    _assert_app_unchanged(app, sheet, palette, font, theme)
    _restore_app(app, sheet, palette, font, theme)


def _refusal_style(dialog) -> str:
    return f'color: {dialog._refusal_hex}; font-weight: 600;'


def _rib(unit: str = 'mm', thickness=4.0):
    return RibDialog(
        None, unit=unit, thickness=thickness, sketch_name='rib_profile')


def _draft(unit: str = 'degree', angle=2.0):
    return DraftDialog(
        None, unit=unit, faces=('Box.side_0',), direction='+Z',
        title='Draft face')


def _shot(dialog, path: str) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    pix = dialog.grab()
    assert not pix.isNull(), path
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100


def _assert_note_above_buttons(dialog, qapp) -> None:
    qapp.processEvents()
    note = dialog._note
    buttons = dialog.findChild(QDialogButtonBox)
    assert note.isVisible() is True
    assert note.width() > 0
    assert note.height() >= note.heightForWidth(note.width())
    note_bottom = note.mapTo(dialog, note.rect().bottomRight()).y()
    button_top = buttons.mapTo(dialog, buttons.rect().topLeft()).y()
    assert note_bottom < button_top


def _resize_widths(dialog, requested):
    min_w = dialog.minimumSizeHint().width()
    widths = list(requested)
    if min_w not in widths:
        widths.append(min_w)
    return widths


# --- A. Shell override recheck ---------------------------------------------


def test_override_too_small_survives_opening_pick(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('0.00001 mm')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_TOO_SMALL
        assert dialog._note.text() == (
            'Override thickness is too small to save at this precision.')
        focused = dialog.focusWidget()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_TOO_SMALL
        assert dialog._note.styleSheet() == _refusal_style(dialog)
        assert dialog.focusWidget() is focused
        assert host.callbacks == 0
        assert host.writes == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_override_not_a_number_survives_opening_pick(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('thick')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        assert dialog._note.text() == 'Override thickness is not a number.'
        focused = dialog.focusWidget()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        assert dialog.focusWidget() is focused
        assert host.callbacks == 0
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_stored_row_too_small_survives_opening_pick(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    committed = []
    edit = ShellEdit(
        name='Skin', thickness=2.0,
        face_thickness=(('Box.bottom', 0.00001, 'mm'),),
    )
    dialog = open_shell_edit(
        None, edit, unit='mm', on_commit=committed.append)
    try:
        assert dialog._override_field_is_untouched()
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_TOO_SMALL
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_TOO_SMALL
        assert committed == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_remove_after_computed_openings_restores_thickness_refusal(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    committed = []
    edit = ShellEdit(
        name='Skin', thickness=float('inf'),
        openings=('FACES',), openings_writable=False,
        face_thickness=(('Box.bottom', 3.0, 'mm'),),
    )
    dialog = open_shell_edit(
        None, edit, unit='mm', on_commit=committed.append)
    try:
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == THICKNESS_FINITE
        assert dialog._note.text() == 'Shell thickness must be a finite number.'
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == COMPUTED_COPY
        assert dialog._note.text() == (
            'Openings are computed in the file — edit them there.')
        dialog._override_list.setCurrentRow(0)
        dialog._remove_override.click()
        qapp.processEvents()
        assert dialog._note.text() == THICKNESS_FINITE
        assert dialog._override_list.count() == 0
        assert committed == []
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_valid_override_row_does_not_show_override_refusal(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        qapp.processEvents()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog._override_recheck() is None
        assert dialog._override_list.count() == 1
        offer_pick('Box.side_1')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog._note.styleSheet() == ''
        assert host.callbacks == 0
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_thick_then_valid_value_clears_note_on_first_pick(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('thick')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        assert dialog._note.text() == 'Override thickness is not a number.'
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        qapp.processEvents()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog._override_recheck() is None
        assert host.callbacks == 0
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_non_finite_stored_row_still_refuses_on_recheck(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        qapp.processEvents()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == ''
        dialog._overrides.append(['Box.bottom', float('nan'), 'mm'])
        dialog._serialized_quantity_refusal = lambda *a, **k: None
        result = dialog._override_recheck()
        assert result is not None
        assert result[0] == 'Override thickness must be a finite number.'
        assert result[0] == (
            'Override thickness must be a finite number.')
        assert host.callbacks == 0
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_override_not_a_number_correction_clears_on_next_pick(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    host = RecordingHost()
    dialog = open_shell_place(
        None, 'Box.top', unit='mm', on_commit=host.commit)
    try:
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('thick')
        _click_ok(dialog)
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        dialog._override_thickness.setText('3 mm')
        dialog._override_thickness.textEdited.emit('3 mm')
        qapp.processEvents()
        offer_pick('Box.side_1')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert host.callbacks == 0
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


# --- B. Rib / Draft reflow and missing copy pins ---------------------------


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', (12, 14), ids=('12pt', '14pt'))
def test_draft_abc_note_above_buttons_at_min_widths(qapp, point_size):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        app_font = QFont(qapp.font())
        app_font.setPointSize(point_size)
        qapp.setFont(app_font)
        dialog = _draft()
        dialog.show()
        qapp.processEvents()
        pre_h = dialog.minimumSizeHint().height()
        dialog._angle.setText('abc')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == DRAFT_ABC_DEGREE
        assert dialog._note.text() == (
            'Draft angle must be a number in degree, such as 3.')
        for width in _resize_widths(dialog, (216, 259, 365)):
            target = max(width, dialog.minimumSizeHint().width())
            dialog.resize(
                target,
                max(dialog.height(), dialog.minimumSizeHint().height()))
            qapp.processEvents()
            assert dialog._note.text() == DRAFT_ABC_DEGREE
            _assert_note_above_buttons(dialog, qapp)
            _shot(
                dialog,
                SHOT_DRAFT_RIB.format(
                    kind='draft', width=width, pt=point_size))
        dialog._angle.setText('3')
        qapp.processEvents()
        assert dialog._note.text() == ''
        assert dialog.minimumSizeHint().height() == pre_h
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('point_size', (12, 14), ids=('12pt', '14pt'))
def test_rib_abc_note_above_buttons_at_365(qapp, point_size):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        app_font = QFont(qapp.font())
        app_font.setPointSize(point_size)
        qapp.setFont(app_font)
        dialog = _rib()
        dialog.show()
        qapp.processEvents()
        pre_h = dialog.minimumSizeHint().height()
        dialog._thickness.setText('abc')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == RIB_ABC_MM
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        for width in _resize_widths(dialog, (216, 259, 365)):
            target = max(width, dialog.minimumSizeHint().width())
            dialog.resize(
                target,
                max(dialog.height(), dialog.minimumSizeHint().height()))
            qapp.processEvents()
            assert dialog._note.text() == RIB_ABC_MM
            _assert_note_above_buttons(dialog, qapp)
            _shot(
                dialog,
                SHOT_DRAFT_RIB.format(
                    kind='rib', width=width, pt=point_size))
        dialog._thickness.setText('4')
        qapp.processEvents()
        assert dialog._refusal == ''
        assert 'font-weight: 600' not in dialog._note.styleSheet()
        assert dialog.minimumSizeHint().height() == pre_h
        _restore_app(qapp, sheet, palette, font, theme)
        _assert_app_unchanged(qapp, sheet, palette, font, theme)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


def test_draft_radian_comma_2_5_uses_generic_copy(qapp):
    dialog = _draft(unit='radian')
    try:
        dialog._angle.setText('2,5')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == DRAFT_ABC_RADIAN
        assert dialog._note.text() == (
            'Draft angle must be a number in radian, such as 0.5.')
        assert dialog.angle_magnitude() is None
    finally:
        _close_dialog(dialog)


def test_rib_2_5_mm_uses_generic_copy(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('2,5 mm')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == RIB_ABC_MM
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        assert dialog.thickness_magnitude() is None
    finally:
        _close_dialog(dialog)


def test_rib_12_50_uses_decimal_comma_remedy(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('12,50')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == RIB_COMMA_12_50
        assert dialog._note.text() == (
            'Use a point for decimals: 12.50, not 12,50.')
        assert dialog.thickness_magnitude() is None
    finally:
        _close_dialog(dialog)


# --- C. Offset post-show / as-shown, no adjustSize() -----------------------


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', (PALETTE_A, PALETTE_B), ids=('A', 'B'))
@pytest.mark.parametrize('when', ('construct', 'post_show'))
def test_offset_remedy_visible_without_adjust_size(qapp, theme, when):
    sheet, palette, font, previous = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(application_stylesheet(theme))
        held = {'r': when != 'post_show'}
        dialog = OffsetEntitiesDialog(
            None, distance_m=0.002, side='inward', unit='mm',
            on_change=lambda *_: (
                Refusal(COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)
                if held['r'] else None))
        dialog.show()
        qapp.processEvents()
        if when == 'post_show':
            held['r'] = True
            dialog._distance.setValue(3.0)
            dialog._preview_timer.stop()
            dialog._emit_change()
        qapp.processEvents()
        qapp.processEvents()
        remedy = dialog._remedy
        assert remedy.isVisible()
        assert remedy.height() >= remedy.heightForWidth(remedy.width())
        assert dialog.rect().contains(remedy.geometry())
        assert remedy.text() == HINT_PREVIEW_REFUSAL
        assert remedy.text() == 'Change the distance or Reverse.'
        assert dialog._message.text() == COLLAPSE_MESSAGE
        assert dialog._message.text() == (
            'inward offset collapses a segment')
        _shot(
            dialog,
            SHOT_OFFSET.format(palette=theme.name, when=when))
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, previous)
