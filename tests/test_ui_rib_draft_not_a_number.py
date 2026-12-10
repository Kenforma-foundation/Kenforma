"""
tests/test_ui_rib_draft_not_a_number.py
======================================
Non-numeric Rib thickness and Draft angle get their own refusal,
including a decimal-comma remedy. The typed value is never converted.

Offscreen Qt. Copy pins are the literals written here. UXC reviews
wording in futuristic_blue and ubuntu_purple; this file does not
author a UXC verdict.

Screenshots: /tmp/batch-l6-rib-draft-nan-text-*.png
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QFontMetrics, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QDialog, QDialogButtonBox,
)

from kenforma.ui.draft_dialog import DraftDialog  # noqa: E402
from kenforma.ui.rib_dialog import RibDialog  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A, PALETTE_B, current_theme, set_current_theme,
)


SHOT = '/tmp/batch-l6-rib-draft-nan-text-{kind}-{palette}.png'
RIB_COMMA = 'Use a point for decimals: 2.5, not 2,5.'
RIB_ABC_MM = 'Rib thickness must be a number in mm, such as 2.5.'
RIB_ABC_INCH = 'Rib thickness must be a number in inch, such as 2.5.'
RIB_NEEDED_MM = 'Rib needs a thickness in mm.'
RIB_FINITE = 'Rib thickness must be a finite number.'
DRAFT_COMMA = 'Use a point for decimals: 3.5, not 3,5.'
DRAFT_SIGNED_COMMA = 'Use a point for decimals: -3.5, not -3,5.'
DRAFT_ABC_DEGREE = 'Draft angle must be a number in degree, such as 3.'
DRAFT_ABC_RADIAN = 'Draft angle must be a number in radian, such as 0.5.'
DRAFT_NEEDED_DEGREE = (
    'Draft needs a non-zero angle in degree, inside ±90 degrees.')
DRAFT_FINITE = 'Draft angle must be a finite number.'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _rib(unit: str = 'mm', thickness=4.0):
    return RibDialog(
        None, unit=unit, thickness=thickness, sketch_name='rib_profile')


def _draft(unit: str = 'degree', angle=2.0):
    return DraftDialog(
        None, unit=unit, faces=('Box.side_0',), direction='+Z',
        title='Draft face')


def _click_ok(dialog, qapp) -> None:
    box = dialog.findChild(QDialogButtonBox)
    ok = box.button(QDialogButtonBox.StandardButton.Ok)
    ok.click()
    qapp.processEvents()


def _close(dialog) -> None:
    if dialog is None:
        return
    try:
        dialog.close()
        dialog.deleteLater()
    except RuntimeError:
        return
    QApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete.value)


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _restore_app(app, sheet, palette, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme().name == theme.name


def _assert_refused(dialog, field, expected, typed, qapp, *, focus=False):
    qapp.processEvents()
    assert dialog.result() != QDialog.DialogCode.Accepted
    assert dialog._note.text() == expected
    assert field.text() == typed
    assert dialog._note.accessibleDescription() == expected
    if focus:
        assert field.hasFocus() or dialog.focusWidget() is field


def test_rib_decimal_comma_mm_ok_refuses_and_focuses(qapp):
    dialog = _rib()
    try:
        dialog.show()
        qapp.processEvents()
        dialog._thickness.setText('2,5')
        _click_ok(dialog, qapp)
        _assert_refused(
            dialog, dialog._thickness, RIB_COMMA, '2,5', qapp, focus=True)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_abc_mm(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('abc')
        _click_ok(dialog, qapp)
        _assert_refused(dialog, dialog._thickness, RIB_ABC_MM, 'abc', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_signed_decimal_comma_falls_back_when_hint_would_be_refused(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('-1,25')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        _assert_refused(
            dialog, dialog._thickness, RIB_ABC_MM, '-1,25', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_multiple_commas(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('1,2,3')
        _click_ok(dialog, qapp)
        _assert_refused(dialog, dialog._thickness, RIB_ABC_MM, '1,2,3', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_decimal_comma_stripped_spaces(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText(' 2,5 ')
        _click_ok(dialog, qapp)
        _assert_refused(
            dialog, dialog._thickness, RIB_COMMA, ' 2,5 ', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_abc_inch(qapp):
    dialog = _rib(unit='inch', thickness=0.08)
    try:
        dialog._thickness.setText('abc')
        _click_ok(dialog, qapp)
        _assert_refused(dialog, dialog._thickness, RIB_ABC_INCH, 'abc', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_draft_decimal_comma_degree(qapp):
    dialog = _draft()
    try:
        dialog._angle.setText('3,5')
        _click_ok(dialog, qapp)
        _assert_refused(dialog, dialog._angle, DRAFT_COMMA, '3,5', qapp)
        assert dialog.angle_magnitude() is None
    finally:
        _close(dialog)


def test_draft_abc_degree(qapp):
    dialog = _draft()
    try:
        dialog._angle.setText('abc')
        _click_ok(dialog, qapp)
        _assert_refused(
            dialog, dialog._angle, DRAFT_ABC_DEGREE, 'abc', qapp)
        assert dialog.angle_magnitude() is None
    finally:
        _close(dialog)


def test_draft_abc_radian(qapp):
    dialog = _draft(unit='radian')
    try:
        dialog._angle.setText('abc')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Draft angle must be a number in radian, such as 0.5.')
        _assert_refused(
            dialog, dialog._angle, DRAFT_ABC_RADIAN, 'abc', qapp)
        assert dialog.angle_magnitude() is None
        dialog._angle.setText('0.5')
        qapp.processEvents()
        _click_ok(dialog, qapp)
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.angle_magnitude() == pytest.approx(0.5)
    finally:
        _close(dialog)


def test_rib_thousands_separator_is_not_a_decimal_comma(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('1,000')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        _assert_refused(
            dialog, dialog._thickness, RIB_ABC_MM, '1,000', qapp)
        assert 'Use a point for decimals' not in dialog._note.text()
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_thousands_separator_1500(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('1,500')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        _assert_refused(
            dialog, dialog._thickness, RIB_ABC_MM, '1,500', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_draft_thousands_separator_1500(qapp):
    dialog = _draft()
    try:
        dialog._angle.setText('1,500')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Draft angle must be a number in degree, such as 3.')
        _assert_refused(
            dialog, dialog._angle, DRAFT_ABC_DEGREE, '1,500', qapp)
        assert dialog.angle_magnitude() is None
    finally:
        _close(dialog)


def test_rib_negative_fraction_comma_uses_generic_copy(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('-0,25')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        _assert_refused(
            dialog, dialog._thickness, RIB_ABC_MM, '-0,25', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_rib_zero_decimal_comma_uses_generic_copy(qapp):
    dialog = _rib()
    try:
        dialog._thickness.setText('0,0')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Rib thickness must be a number in mm, such as 2.5.')
        _assert_refused(
            dialog, dialog._thickness, RIB_ABC_MM, '0,0', qapp)
        assert dialog.thickness_magnitude() is None
    finally:
        _close(dialog)


def test_draft_zero_decimal_comma_uses_generic_copy(qapp):
    dialog = _draft()
    try:
        dialog._angle.setText('0,0')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Draft angle must be a number in degree, such as 3.')
        _assert_refused(
            dialog, dialog._angle, DRAFT_ABC_DEGREE, '0,0', qapp)
        assert dialog.angle_magnitude() is None
    finally:
        _close(dialog)


def test_draft_signed_decimal_comma_degree(qapp):
    dialog = _draft()
    try:
        dialog._angle.setText('-3,5')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == (
            'Use a point for decimals: -3.5, not -3,5.')
        _assert_refused(
            dialog, dialog._angle, DRAFT_SIGNED_COMMA, '-3,5', qapp)
        assert dialog.angle_magnitude() is None
    finally:
        _close(dialog)


def test_empty_copy_unchanged(qapp):
    rib = RibDialog(None, unit='mm', sketch_name='rib_profile')
    draft = DraftDialog(
        None, unit='degree', faces=('Box.side_0',), title='Draft face')
    try:
        _click_ok(rib, qapp)
        _assert_refused(rib, rib._thickness, RIB_NEEDED_MM, '', qapp)
        assert rib.thickness_magnitude() is None
        _click_ok(draft, qapp)
        _assert_refused(
            draft, draft._angle, DRAFT_NEEDED_DEGREE, '', qapp)
        assert draft.angle_magnitude() is None
    finally:
        _close(rib)
        _close(draft)


def test_nonfinite_copy_unchanged(qapp):
    rib = _rib()
    draft = _draft()
    try:
        rib._thickness.setText('inf')
        _click_ok(rib, qapp)
        _assert_refused(rib, rib._thickness, RIB_FINITE, 'inf', qapp)
        assert rib.thickness_magnitude() is None
        draft._angle.setText('nan')
        _click_ok(draft, qapp)
        _assert_refused(draft, draft._angle, DRAFT_FINITE, 'nan', qapp)
        assert draft.angle_magnitude() is None
    finally:
        _close(rib)
        _close(draft)


@pytest.mark.xdist_group('real_display_focus')
def test_not_a_number_ink_contrasts_on_kenforma_stylesheet_before_show(qapp):
    from kenforma.ui.app import application_stylesheet

    sheet, palette, theme = _snapshot_app(qapp)
    rib = None
    draft = None
    try:
        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        rib = _rib()
        rib._thickness.setText('2,5')
        _click_ok(rib, qapp)
        assert rib._note.text() == RIB_COMMA
        rib.show()
        qapp.processEvents()
        assert rib._refusal_hex.lower() == '#ff8fae'
        draft = _draft()
        draft._angle.setText('abc')
        _click_ok(draft, qapp)
        assert draft._note.text() == DRAFT_ABC_DEGREE
        draft.show()
        qapp.processEvents()
        assert draft._refusal_hex.lower() == '#ff8fae'
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        _close(rib)
        _close(draft)
        _restore_app(qapp, sheet, palette, theme)


def test_rib_live_correction_comma_then_point_accepts(qapp):
    dialog = _rib()
    try:
        dialog.show()
        qapp.processEvents()
        dialog._thickness.setText('2,5')
        _click_ok(dialog, qapp)
        assert dialog._note.text() == RIB_COMMA
        dialog._thickness.setText('2.5')
        qapp.processEvents()
        assert 'Use a point for decimals' not in dialog._note.text()
        assert 'font-weight: 600' not in dialog._note.styleSheet()
        _click_ok(dialog, qapp)
        assert dialog.result() == QDialog.DialogCode.Accepted
        assert dialog.thickness_magnitude() == pytest.approx(2.5)
    finally:
        _close(dialog)


def _assert_note_unclipped(dialog, qapp) -> None:
    qapp.processEvents()
    note = dialog._note
    assert note.isVisible() is True
    assert note.width() > 0
    needed = note.heightForWidth(max(note.width(), 1))
    assert needed > 0
    assert note.height() >= needed
    flags = int(Qt.TextFlag.TextWordWrap)
    bounds = QFontMetrics(note.font()).boundingRect(
        note.contentsRect(), flags, note.text())
    assert note.height() >= bounds.height()
    visible = note.visibleRegion().boundingRect()
    assert visible.height() >= note.height()


@pytest.mark.xdist_group('app_chrome')
def test_refusal_note_not_clipped_at_12pt_minimum_width(qapp):
    rib = _rib()
    draft = _draft()
    try:
        for dialog, field, typed, expected in (
            (rib, rib._thickness, '2,5', RIB_COMMA),
            (draft, draft._angle, '2,5',
             'Use a point for decimals: 2.5, not 2,5.'),
        ):
            font = QFont(dialog.font())
            font.setPointSize(12)
            dialog.setFont(font)
            dialog.show()
            qapp.processEvents()
            field.setText(typed)
            _click_ok(dialog, qapp)
            assert dialog._note.text() == expected
            min_w = dialog.minimumSizeHint().width()
            dialog.resize(
                min_w, max(dialog.height(), dialog.minimumSizeHint().height()))
            qapp.processEvents()
            _assert_note_unclipped(dialog, qapp)
            assert dialog.width() <= max(min_w, dialog.minimumSizeHint().width())
    finally:
        _close(rib)
        _close(draft)


@pytest.mark.xdist_group('app_chrome')
def test_not_a_number_screenshots_both_palettes(qapp):
    from kenforma.ui.app import application_stylesheet

    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        for pal in (PALETTE_A, PALETTE_B):
            set_current_theme(pal, settings=None)
            qapp.setStyleSheet(application_stylesheet(pal))
            rib = _rib()
            dialogs.append(rib)
            rib.show()
            qapp.processEvents()
            rib._thickness.setText('2,5')
            _click_ok(rib, qapp)
            assert rib._note.text() == RIB_COMMA
            rib.adjustSize()
            qapp.processEvents()
            pix = rib.grab()
            assert not pix.isNull(), pal.name
            path = SHOT.format(kind='rib', palette=pal.name)
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100
            draft = _draft()
            dialogs.append(draft)
            draft.show()
            qapp.processEvents()
            draft._angle.setText('abc')
            _click_ok(draft, qapp)
            assert draft._note.text() == DRAFT_ABC_DEGREE
            draft.adjustSize()
            qapp.processEvents()
            pix = draft.grab()
            assert not pix.isNull(), pal.name
            path = SHOT.format(kind='draft', palette=pal.name)
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dialog in dialogs:
            _close(dialog)
        _assert_app_unchanged(qapp, sheet, palette, theme)
        _restore_app(qapp, sheet, palette, theme)
