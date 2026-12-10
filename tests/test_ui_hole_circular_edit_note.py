"""
tests/test_ui_hole_circular_edit_note.py
=======================================
Hole Wizard circular EDIT: a visible note under Type explains that
the hole stays circular, and how to place a slot instead.

Offscreen Qt. Copy pins are the literals written here, not the
imported CIRCULAR_EDIT_NOTE / SLOT_EDIT_READONLY constants. UXC
reviews wording and placement in futuristic_blue and ubuntu_purple;
this file does not author a UXC verdict.

Screenshots: /tmp/batch-l6-hole-circular-edit-*.png
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QColor, QPalette  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QFormLayout, QLabel, QScrollArea,
)

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.feature_edit import HoleEdit  # noqa: E402
from kenforma.ui.hole_dialog import HoleDialog, hole_dialog_for_edit  # noqa: E402
from kenforma.ui.pick_session import active as pick_session_active  # noqa: E402
from kenforma.ui.pick_session import close_for_run  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A,
    PALETTE_A_NAME,
    PALETTE_B,
    PALETTE_B_NAME,
    contrast_ratio,
    current_theme,
    set_current_theme,
)


FACE = 'Plate.top'
NOTE = (
    'Editing keeps this hole circular. To make a slot, place a new slot '
    'with Hole Wizard, then Delete this hole.'
)
SLOT_READONLY = (
    'This Hole Wizard form cannot edit a slot. Centre-to-centre length '
    'and angle are not on the circular edit path, so the type stays '
    'locked and Apply writes nothing. Place a new slot instead of '
    'converting this hole.'
)
KIND_TIP = (
    'Place offers circular holes and slots. Edit of a circular '
    'hole cannot convert it to a slot.'
)
SELECTABLE = (
    Qt.TextInteractionFlag.TextSelectableByMouse
    | Qt.TextInteractionFlag.TextSelectableByKeyboard
)
CIRCULAR_KINDS = ('simple', 'counterbore', 'countersink', 'tapped')
SHOT = '/tmp/batch-l6-hole-circular-edit-{palette}.png'
SLOT_EDIT_MAX_HEIGHT = 800
CONSTRUCT_INK = '#8B1A1A'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _no_pick_session_leak():
    yield
    close_for_run()
    assert pick_session_active() is None


def _note(dialog) -> QLabel:
    note = dialog.findChild(QLabel, 'holeCircularEditNote')
    assert note is not None
    return note


def _show(dialog, qtbot):
    dialog.show()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    qtbot.wait(10)
    return dialog


def _close(dialog) -> None:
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


def _snapshot_app(app):
    return app.styleSheet(), QPalette(app.palette()), current_theme()


def _assert_app_unchanged(app, sheet, palette, theme) -> None:
    assert app.styleSheet() == sheet
    assert app.palette() == palette
    assert current_theme().name == theme.name


def _restore_app(app, sheet, palette, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setStyleSheet(sheet)
    app.setPalette(palette)


def _circular_edit(kind: str):
    return HoleEdit(name='Mount', kind=kind, size='M8', through=True, face=FACE)


def _slot_edit():
    return SimpleNamespace(
        name='Slot', kind='slot', size='M8', through=True, depth=None,
        hand='right', face=FACE, fit=None, center=(0.0, 0.0),
        thread=None, length=16.0, angle=30.0)


def _ink_hex(label: QLabel) -> str:
    styled = label.styleSheet()
    start = styled.lower().index('#')
    return styled[start:start + 7]


def _live_surface(widget) -> str:
    return widget.palette().color(QPalette.ColorRole.Window).name()


def _apply_kenforma(app, theme) -> None:
    set_current_theme(theme, settings=None)
    app.setStyleSheet(application_stylesheet(theme))


def _assert_unclipped(widget, dialog, *, max_height=None) -> None:
    assert widget.isVisible() is True
    assert widget.width() > 0
    assert widget.height() >= widget.sizeHint().height()
    needed = widget.heightForWidth(max(widget.width(), 1))
    if needed > 0:
        assert widget.height() >= needed
    assert dialog.height() >= dialog.minimumSizeHint().height()
    visible = widget.visibleRegion().boundingRect()
    assert visible.height() >= widget.height()
    if max_height is not None:
        assert dialog.height() <= max_height


def _assert_circular_note_shown(dialog) -> None:
    note = _note(dialog)
    assert note is dialog._circular_edit_note
    assert note.objectName() == 'holeCircularEditNote'
    assert note.wordWrap() is True
    assert note.textInteractionFlags() == SELECTABLE
    assert note.styleSheet() == ''
    assert note.font().bold() is False
    assert note.isVisible() is True
    assert note.text() == NOTE
    assert dialog._kind.accessibleDescription() == NOTE
    assert dialog._kind.findData('slot') < 0
    assert dialog._warning.isVisible() is False
    assert dialog._kind.toolTip() == KIND_TIP


def test_circular_edit_note_is_not_in_all():
    import kenforma.ui.hole_dialog as hole_dialog

    assert 'CIRCULAR_EDIT_NOTE' not in getattr(hole_dialog, '__all__', ())


@pytest.mark.parametrize('kind', CIRCULAR_KINDS)
def test_circular_edit_shows_visible_note(qtbot, kind):
    dialog = hole_dialog_for_edit(
        None,
        HoleEdit(name='Mount', kind=kind, size='M8', through=True, face=FACE),
        unit='mm',
    )
    try:
        _show(dialog, qtbot)
        _assert_circular_note_shown(dialog)
    finally:
        _close(dialog)


def test_slot_edit_hides_note_and_keeps_readonly_warning(qtbot):
    dialog = hole_dialog_for_edit(None, _slot_edit(), unit='mm')
    try:
        _show(dialog, qtbot)
        note = _note(dialog)
        assert note.isVisible() is False
        assert dialog._kind.accessibleDescription() == ''
        assert dialog._warning.isVisible() is True
        assert dialog._warning.text() == SLOT_READONLY
        assert dialog._kind.toolTip() == KIND_TIP
    finally:
        _close(dialog)


def test_place_hides_note_and_clears_accessible_description(qtbot):
    dialog = HoleDialog(None, face=FACE, unit='mm')
    try:
        _show(dialog, qtbot)
        note = _note(dialog)
        assert note.isVisible() is False
        assert dialog._kind.accessibleDescription() == ''
        assert dialog._warning.isVisible() is False
        assert dialog._kind.findData('slot') >= 0
        assert dialog._kind.toolTip() == KIND_TIP
    finally:
        _close(dialog)


def test_circular_edit_note_is_the_form_row_under_type(qtbot):
    dialog = hole_dialog_for_edit(None, _circular_edit('simple'), unit='mm')
    try:
        _show(dialog, qtbot)
        note = _note(dialog)
        form = dialog._form
        kind_row, _kind_role = form.getWidgetPosition(dialog._kind)
        note_row, note_role = form.getWidgetPosition(note)
        assert kind_row >= 0
        assert note_row == kind_row + 1
        assert note_role == QFormLayout.ItemRole.FieldRole
        assert note.isVisible() is True
    finally:
        _close(dialog)


@pytest.mark.xdist_group('app_chrome')
def test_circular_edit_note_screenshots_both_palettes(qapp, qtbot):
    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        for name in (PALETTE_A_NAME, PALETTE_B_NAME):
            set_current_theme(name, settings=None)
            dialog = hole_dialog_for_edit(
                None, _circular_edit('simple'), unit='mm')
            dialogs.append(dialog)
            _show(dialog, qtbot)
            _assert_circular_note_shown(dialog)
            dialog.adjustSize()
            dialog.resize(max(dialog.width(), 440), max(dialog.height(), 560))
            qapp.processEvents()
            qtbot.wait(20)
            pix = dialog.grab()
            assert not pix.isNull(), name
            path = SHOT.format(palette=name)
            assert pix.save(path), path
            assert os.path.isfile(path) and os.path.getsize(path) > 100
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dialog in dialogs:
            _close(dialog)
        _restore_app(qapp, sheet, palette, theme)
        assert pick_session_active() is None


def test_circular_edit_note_is_not_clipped(qtbot):
    dialog = hole_dialog_for_edit(None, _circular_edit('simple'), unit='mm')
    try:
        _show(dialog, qtbot)
        _assert_circular_note_shown(dialog)
        _assert_unclipped(_note(dialog), dialog)
        assert dialog._kind.toolTip() == KIND_TIP
    finally:
        _close(dialog)


def test_slot_edit_fits_800px_without_clipping_warning(qtbot):
    dialog = hole_dialog_for_edit(None, _slot_edit(), unit='mm')
    try:
        _show(dialog, qtbot)
        warning = dialog._warning
        assert warning.isVisible() is True
        assert warning.text() == SLOT_READONLY
        scroll = dialog.findChild(QScrollArea, 'holeWizardScroll')
        assert scroll is not None
        assert scroll is dialog._scroll
        _assert_unclipped(warning, dialog, max_height=SLOT_EDIT_MAX_HEIGHT)
        assert dialog.maximumHeight() == SLOT_EDIT_MAX_HEIGHT
        assert dialog.height() <= 800
    finally:
        _close(dialog)


@pytest.mark.xdist_group('real_display_focus')
@pytest.mark.parametrize(
    'theme',
    (PALETTE_A, PALETTE_B),
    ids=(PALETTE_A_NAME, PALETTE_B_NAME),
)
def test_slot_edit_warning_contrasts_on_live_surface_after_show(
        qapp, qtbot, theme):
    sheet, palette, previous = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        _apply_kenforma(qapp, theme)
        qapp.processEvents()
        dialog = hole_dialog_for_edit(None, _slot_edit(), unit='mm')
        _show(dialog, qtbot)
        warning = dialog._warning
        assert warning.isVisible() is True
        assert warning.text() == SLOT_READONLY
        ink = _ink_hex(warning)
        assert ink.lower() == theme.error.lower()
        assert dialog._warning_hex.lower() == theme.error.lower()
        live = _live_surface(warning)
        assert contrast_ratio(ink, live) >= 4.5
        assert contrast_ratio(ink, theme.panels) >= 4.5
        _restore_app(qapp, sheet, palette, previous)
        _assert_app_unchanged(qapp, sheet, palette, previous)
    finally:
        _close(dialog)
        _restore_app(qapp, sheet, palette, previous)


@pytest.mark.xdist_group('real_display_focus')
def test_slot_edit_warning_repaints_ink_on_show(qapp, qtbot):
    sheet, palette, previous = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setStyleSheet('')
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        dialog = hole_dialog_for_edit(None, _slot_edit(), unit='mm')
        assert dialog._warning.text() == SLOT_READONLY
        construct = _ink_hex(dialog._warning)
        assert construct.lower() == CONSTRUCT_INK.lower()
        _apply_kenforma(qapp, PALETTE_A)
        pal = QPalette(dialog.palette())
        pal.setColor(QPalette.ColorRole.Window, QColor(PALETTE_A.panels))
        dialog.setPalette(pal)
        dialog._warning.setPalette(pal)
        _show(dialog, qtbot)
        live_ink = _ink_hex(dialog._warning)
        assert live_ink.lower() == PALETTE_A.error.lower()
        assert live_ink.lower() != construct.lower()
        live = _live_surface(dialog._warning)
        assert contrast_ratio(live_ink, live) >= 4.5
        assert contrast_ratio(live_ink, PALETTE_A.panels) >= 4.5
        _restore_app(qapp, sheet, palette, previous)
        _assert_app_unchanged(qapp, sheet, palette, previous)
    finally:
        _close(dialog)
        _restore_app(qapp, sheet, palette, previous)


@pytest.mark.xdist_group('real_display_focus')
def test_slot_edit_warning_contrasts_on_fusion_light_after_show(qapp, qtbot):
    sheet, palette, previous = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setStyleSheet('')
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        dialog = hole_dialog_for_edit(None, _slot_edit(), unit='mm')
        _show(dialog, qtbot)
        ink = _ink_hex(dialog._warning)
        assert ink.lower() == CONSTRUCT_INK.lower()
        live = _live_surface(dialog._warning)
        assert contrast_ratio(ink, live) >= 4.5
        _restore_app(qapp, sheet, palette, previous)
        _assert_app_unchanged(qapp, sheet, palette, previous)
    finally:
        _close(dialog)
        _restore_app(qapp, sheet, palette, previous)
