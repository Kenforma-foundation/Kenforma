"""
tests/test_ui_l8_fix_followups.py
================================
L8 follow-ups: Draft/Rib re-fit after a refusal clears and cannot
shrink below the layout minimum; Shell keeps typed override text
through a pick and never seeds exponent forms such as 1e-05 mm.

Offscreen Qt. Copy pins are the literals written here.

Screenshots: /tmp/batch-l8-fix-{draft,rib}-after-clear-{palette}.png
             /tmp/batch-l8-fix-shell-typed-after-pick-{palette}.png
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
    QApplication, QCheckBox, QComboBox, QDialogButtonBox, QLabel,
    QLineEdit,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.draft_dialog import DraftDialog  # noqa: E402
from kenforma.ui.feature_edit import ShellEdit  # noqa: E402
from kenforma.ui.pick_session import (  # noqa: E402
    active, close_for_run, offer_pick,
)
from kenforma.ui.rib_dialog import RibDialog  # noqa: E402
from kenforma.ui.shell_dialog import (  # noqa: E402
    ShellDialog, open_shell_edit, open_shell_place,
)
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, current_theme, set_current_theme,
)


OVERRIDE_NOT_A_NUMBER = 'Override thickness is not a number.'
DRAFT_ABC_DEGREE = 'Draft angle must be a number in degree, such as 3.'
RIB_ABC_MM = 'Rib thickness must be a number in mm, such as 2.5.'
SHOT_AFTER_CLEAR = '/tmp/batch-l8-fix-{kind}-after-clear-{palette}.png'
SHOT_SHELL_TYPED = '/tmp/batch-l8-fix-shell-typed-after-pick-{palette}.png'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_pick_session_leak():
    yield
    close_for_run()
    assert active() is None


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


def _rib(unit: str = 'mm', thickness=4.0):
    return RibDialog(
        None, unit=unit, thickness=thickness, sketch_name='rib_profile')


def _draft(unit: str = 'degree', angle=2.0):
    return DraftDialog(
        None, unit=unit, faces=('Box.side_0',), direction='+Z',
        title='Draft face', angle=angle)


def _shot(dialog, path: str) -> None:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    pix = dialog.grab()
    assert not pix.isNull(), path
    assert pix.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100


def _apply_theme(qapp, theme) -> None:
    qapp.setPalette(qapp.style().standardPalette())
    qapp.processEvents()
    set_current_theme(theme, settings=None)
    qapp.setStyleSheet(application_stylesheet(theme))


def _assert_cannot_shrink_below_hint(dialog, qapp) -> None:
    qapp.processEvents()
    msh = dialog.minimumSizeHint().height()
    assert msh > 60
    dialog.resize(dialog.width(), 60)
    qapp.processEvents()
    assert dialog.height() >= msh
    assert dialog.height() >= dialog.minimumSizeHint().height()
    assert dialog.minimumHeight() > 0
    _assert_form_widgets_not_clipped(dialog)


def _assert_form_widgets_not_clipped(dialog) -> None:
    note = dialog._note
    if note.isVisible() and note.text():
        needed = note.heightForWidth(max(note.width(), 1))
        if needed > 0:
            assert note.height() >= needed
    kinds = (QLabel, QLineEdit, QComboBox, QCheckBox, QDialogButtonBox)
    for child in dialog.findChildren(kinds):
        if child is note or not child.isVisible():
            continue
        hint_h = child.minimumSizeHint().height()
        if hint_h > 0:
            assert child.height() >= hint_h, child.objectName() or type(child).__name__


def _refuse_draft(dialog, qapp) -> None:
    dialog._angle.setText('abc')
    _click_ok(dialog, qapp)
    assert dialog._note.text() == DRAFT_ABC_DEGREE
    assert dialog._note.text() == (
        'Draft angle must be a number in degree, such as 3.')


def _clear_draft(dialog, qapp) -> None:
    dialog._angle.setText('3')
    qapp.processEvents()
    assert dialog._note.text() == ''


def _refuse_rib(dialog, qapp) -> None:
    dialog._thickness.setText('abc')
    _click_ok(dialog, qapp)
    assert dialog._note.text() == RIB_ABC_MM
    assert dialog._note.text() == (
        'Rib thickness must be a number in mm, such as 2.5.')


def _clear_rib(dialog, qapp) -> None:
    dialog._thickness.setText('4')
    qapp.processEvents()
    assert dialog._refusal == ''
    assert 'font-weight: 600' not in dialog._note.styleSheet()


# --- F1 / F2: Draft and Rib re-fit and min size ----------------------------


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', (PALETTE_A, PALETTE_B), ids=('A', 'B'))
def test_draft_refits_to_pre_refusal_height_after_clear(qapp, theme):
    sheet, palette, font, previous = _snapshot_app(qapp)
    dialog = None
    try:
        _apply_theme(qapp, theme)
        dialog = _draft()
        dialog.show()
        qapp.processEvents()
        pre_h = dialog.height()
        _refuse_draft(dialog, qapp)
        assert dialog.height() >= pre_h
        _clear_draft(dialog, qapp)
        qapp.processEvents()
        assert abs(dialog.height() - pre_h) <= 2
        _shot(
            dialog,
            SHOT_AFTER_CLEAR.format(kind='draft', palette=theme.name))
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, previous)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', (PALETTE_A, PALETTE_B), ids=('A', 'B'))
def test_rib_refits_to_pre_refusal_height_after_clear(qapp, theme):
    sheet, palette, font, previous = _snapshot_app(qapp)
    dialog = None
    try:
        _apply_theme(qapp, theme)
        dialog = _rib()
        dialog.show()
        qapp.processEvents()
        pre_h = dialog.height()
        _refuse_rib(dialog, qapp)
        assert dialog.height() >= pre_h
        _clear_rib(dialog, qapp)
        qapp.processEvents()
        assert abs(dialog.height() - pre_h) <= 2
        _shot(
            dialog,
            SHOT_AFTER_CLEAR.format(kind='rib', palette=theme.name))
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, previous)


def test_draft_keeps_user_drag_after_refusal_clears(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        dialog = _draft()
        dialog.show()
        qapp.processEvents()
        _refuse_draft(dialog, qapp)
        grown = dialog.height()
        dialog.resize(dialog.width(), grown + 80)
        qapp.processEvents()
        dragged = dialog.height()
        assert dragged >= grown + 80 - 2
        _clear_draft(dialog, qapp)
        qapp.processEvents()
        assert abs(dialog.height() - dragged) <= 2
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


def test_rib_keeps_user_drag_after_refusal_clears(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        dialog = _rib()
        dialog.show()
        qapp.processEvents()
        _refuse_rib(dialog, qapp)
        grown = dialog.height()
        dialog.resize(dialog.width(), grown + 80)
        qapp.processEvents()
        dragged = dialog.height()
        assert dragged >= grown + 80 - 2
        _clear_rib(dialog, qapp)
        qapp.processEvents()
        assert abs(dialog.height() - dragged) <= 2
    finally:
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, theme)


@pytest.mark.xdist_group('app_chrome')
def test_draft_cannot_shrink_below_hint_refused_or_cleared(qapp):
    sheet, palette, font, previous = _snapshot_app(qapp)
    refused = None
    cleared = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        _apply_theme(qapp, PALETTE_A)
        refused = _draft()
        refused.show()
        qapp.processEvents()
        _refuse_draft(refused, qapp)
        qapp.processEvents()
        _assert_cannot_shrink_below_hint(refused, qapp)

        cleared = _draft()
        cleared.show()
        qapp.processEvents()
        pre_h = cleared.height()
        _refuse_draft(cleared, qapp)
        qapp.processEvents()
        assert cleared.height() > pre_h
        _clear_draft(cleared, qapp)
        qapp.processEvents()
        _assert_cannot_shrink_below_hint(cleared, qapp)
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        _close_dialog(refused)
        _close_dialog(cleared)
        _restore_app(qapp, sheet, palette, font, previous)


@pytest.mark.xdist_group('app_chrome')
def test_rib_cannot_shrink_below_hint_refused_or_cleared(qapp):
    sheet, palette, font, previous = _snapshot_app(qapp)
    refused = None
    cleared = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        _apply_theme(qapp, PALETTE_A)
        refused = _rib()
        refused.show()
        qapp.processEvents()
        _refuse_rib(refused, qapp)
        qapp.processEvents()
        _assert_cannot_shrink_below_hint(refused, qapp)

        cleared = _rib()
        cleared.show()
        qapp.processEvents()
        pre_h = cleared.height()
        _refuse_rib(cleared, qapp)
        qapp.processEvents()
        assert cleared.height() > pre_h
        _clear_rib(cleared, qapp)
        qapp.processEvents()
        _assert_cannot_shrink_below_hint(cleared, qapp)
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        _close_dialog(refused)
        _close_dialog(cleared)
        _restore_app(qapp, sheet, palette, font, previous)


# --- F3 / F5: Shell override pick and exponent display ---------------------


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', (PALETTE_A, PALETTE_B), ids=('A', 'B'))
def test_shell_keeps_typed_override_text_and_refusal_through_pick(qapp, theme):
    sheet, palette, font, previous = _snapshot_app(qapp)
    dialog = None
    try:
        _apply_theme(qapp, theme)
        dialog = open_shell_place(None, 'Box.top', unit='mm')
        dialog._thickness.setText('2')
        dialog._override_thickness.setText('3 mm')
        dialog.arm_override()
        qapp.processEvents()
        offer_pick('Box.side_0')
        qapp.processEvents()
        assert dialog._override_list.count() == 1
        dialog._override_thickness.setText('abc')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        assert dialog._note.text() == 'Override thickness is not a number.'
        note_before = dialog._note.text()
        offer_pick('Box.side_1')
        qapp.processEvents()
        assert dialog._override_thickness.text() == 'abc'
        assert dialog._note.text() == note_before
        assert dialog._note.text() == OVERRIDE_NOT_A_NUMBER
        _shot(
            dialog,
            SHOT_SHELL_TYPED.format(palette=theme.name))
        dialog.arm_override()
        dialog._override_thickness.setText('4 mm')
        qapp.processEvents()
        offer_pick('Box.bottom')
        qapp.processEvents()
        assert dialog._override_list.count() == 2
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        assert dialog._override_thickness.text() == '3 mm'
        _restore_app(qapp, sheet, palette, font, previous)
        _assert_app_unchanged(qapp, sheet, palette, font, previous)
    finally:
        close_for_run()
        _close_dialog(dialog)
        _restore_app(qapp, sheet, palette, font, previous)


def test_override_seed_formats_tiny_thickness_without_exponent(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    dialog = ShellDialog(None, unit='mm', thickness=1e-05)
    try:
        field = dialog._override_thickness.text()
        assert field == '0.00001 mm'
        assert 'e-' not in field.lower()
        assert 'e+' not in field.lower()
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_tiny_override_row_never_uses_exponent_and_remove_clears(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    committed = []
    edit = ShellEdit(
        name='Skin', thickness=2.0,
        face_thickness=(('Box.bottom', 0.00001, 'mm'),),
    )
    dialog = open_shell_edit(
        None, edit, unit='mm', on_commit=committed.append)
    try:
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        row_text = dialog._override_list.item(0).text()
        field = dialog._override_thickness.text()
        assert 'e-' not in row_text.lower()
        assert 'e+' not in row_text.lower()
        assert 'e-' not in field.lower()
        assert 'e+' not in field.lower()
        assert field == '0.00001 mm'
        assert row_text == 'Box.bottom = 0.00001 mm'
        dialog._remove_override.click()
        qapp.processEvents()
        assert dialog._override_thickness.text() == ''
        _click_ok(dialog, qapp)
        assert dialog._note.text() != OVERRIDE_NOT_A_NUMBER
        assert dialog._note.text() != 'Override thickness is not a number.'
        assert len(committed) == 1
        assert committed[0].face_thickness == ()
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)


def test_override_magnitude_1_5e_minus_7_is_positional(qapp):
    sheet, palette, font, theme = _snapshot_app(qapp)
    edit = ShellEdit(
        name='Skin', thickness=2.0,
        face_thickness=(('Box.bottom', 1.5e-7, 'mm'),),
    )
    dialog = open_shell_edit(None, edit, unit='mm')
    try:
        dialog._override_list.setCurrentRow(0)
        qapp.processEvents()
        field = dialog._override_thickness.text()
        row_text = dialog._override_list.item(0).text()
        assert 'e-' not in field.lower()
        assert 'e-' not in row_text.lower()
        assert field == '0.00000015 mm'
    finally:
        _cleanup(dialog, qapp, sheet, palette, font, theme)
