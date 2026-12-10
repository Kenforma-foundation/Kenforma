"""
tests/test_ui_sketch_offset_visible_remedy.py
============================================
Offset Entities shows Refusal.fix under the reason, not only in
the reason label's tooltip.

Offscreen Qt. Copy pins are the literals written here. UXC reviews
the reason + remedy pair in futuristic_blue and ubuntu_purple at
the dialog's default and narrowest width; this file does not
author a UXC verdict.

Screenshots: /tmp/batch-l6-offset-remedy-*.png
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt  # noqa: E402
from PyQt6.QtGui import QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel  # noqa: E402

from kenforma.ui.app import application_stylesheet  # noqa: E402
from kenforma.ui.picking import Refusal  # noqa: E402
from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog  # noqa: E402
from kenforma.ui.theme import (  # noqa: E402
    PALETTE_A,
    PALETTE_A_NAME,
    PALETTE_B,
    PALETTE_B_NAME,
    current_theme,
    set_current_theme,
)


MSG_NOT_A_LENGTH = 'Offset distance must be a length.'
HINT_NOT_A_LENGTH = 'Enter a non-zero distance.'
MSG_ZERO_DISTANCE = 'Offset distance must be a non-zero finite length.'
HINT_ZERO_DISTANCE = 'Enter a distance greater than zero.'
COLLAPSE_MESSAGE = 'inward offset collapses a segment'
HINT_PREVIEW_REFUSAL = 'Change the distance or Reverse.'
DEFAULT_DISTANCE_M = 0.002
NARROW_WIDTH = 180
SELECTABLE = Qt.TextInteractionFlag.TextSelectableByMouse
SHOT = '/tmp/batch-l6-offset-remedy-{palette}{suffix}.png'


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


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


def _show(dialog) -> None:
    dialog.show()
    app = QApplication.instance()
    if app is not None:
        app.processEvents()


def _dialog(on_change=None, *, distance_m=DEFAULT_DISTANCE_M, side='outward'):
    return OffsetEntitiesDialog(
        None, distance_m=distance_m, side=side, unit='mm',
        on_change=on_change)


def _remedy(dialog) -> QLabel:
    label = dialog.findChild(QLabel, 'offsetRemedy')
    assert label is not None
    assert label is dialog._remedy
    return label


def _set_distance_text(dialog, text: str):
    editor = dialog._distance.lineEdit()
    assert editor is not None
    editor.blockSignals(True)
    editor.setText(text)
    editor.blockSignals(False)
    return dialog._emit_change()


def _assert_message_pins(dialog, message: str, fix: str) -> None:
    assert dialog._message.text() == message
    assert dialog._message.toolTip() == fix
    assert dialog._message.accessibleName() == message
    assert dialog._message.accessibleDescription() == fix
    assert dialog._message.isVisible() is True
    assert dialog._message.focusPolicy() == Qt.FocusPolicy.StrongFocus
    flags = dialog._message.textInteractionFlags()
    assert flags & Qt.TextInteractionFlag.TextSelectableByMouse
    assert flags & Qt.TextInteractionFlag.TextSelectableByKeyboard


def _assert_remedy_shown(dialog, text: str) -> None:
    remedy = _remedy(dialog)
    assert remedy.objectName() == 'offsetRemedy'
    assert remedy.wordWrap() is True
    assert remedy.textInteractionFlags() == SELECTABLE
    assert remedy.focusPolicy() == Qt.FocusPolicy.NoFocus
    assert remedy.styleSheet() == ''
    assert remedy.font().bold() is False
    assert remedy.text() == text
    assert remedy.isVisible() is True


def _assert_remedy_hidden(dialog) -> None:
    remedy = _remedy(dialog)
    assert remedy.text() == ''
    assert remedy.isVisible() is False
    assert remedy.styleSheet() == ''


def _assert_layout_order(dialog) -> None:
    layout = dialog.layout()
    message_at = remedy_at = buttons_at = None
    for index in range(layout.count()):
        widget = layout.itemAt(index).widget()
        if widget is dialog._message:
            message_at = index
        elif widget is dialog._remedy:
            remedy_at = index
        elif widget is dialog._buttons:
            buttons_at = index
    assert message_at is not None
    assert remedy_at == message_at + 1
    assert buttons_at is not None and buttons_at > remedy_at


def _shot(dialog, palette: str, suffix: str) -> str:
    app = QApplication.instance()
    if app is not None:
        app.processEvents()
    dialog.updateGeometry()
    dialog.repaint()
    if app is not None:
        app.processEvents()
    path = SHOT.format(palette=palette, suffix=suffix)
    grabbed = dialog.grab()
    assert not grabbed.isNull(), path
    assert grabbed.save(path), path
    assert os.path.isfile(path) and os.path.getsize(path) > 100
    return path


def test_empty_distance_shows_visible_remedy(qapp):
    dialog = _dialog()
    try:
        _show(dialog)
        _set_distance_text(dialog, '')
        qapp.processEvents()
        _assert_message_pins(dialog, MSG_NOT_A_LENGTH, HINT_NOT_A_LENGTH)
        _assert_remedy_shown(dialog, HINT_NOT_A_LENGTH)
        _assert_layout_order(dialog)
        assert dialog._ok.isEnabled() is False
    finally:
        _close(dialog)


def test_zero_distance_shows_visible_remedy(qapp):
    dialog = _dialog()
    try:
        _show(dialog)
        _set_distance_text(dialog, '0')
        qapp.processEvents()
        _assert_message_pins(dialog, MSG_ZERO_DISTANCE, HINT_ZERO_DISTANCE)
        _assert_remedy_shown(dialog, HINT_ZERO_DISTANCE)
        assert dialog._ok.isEnabled() is False
    finally:
        _close(dialog)


def test_collapse_refusal_shows_visible_remedy(qapp):
    def on_change(_distance_m, _side):
        return Refusal(COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)

    dialog = _dialog(on_change)
    try:
        _show(dialog)
        qapp.processEvents()
        _assert_message_pins(dialog, COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)
        _assert_remedy_shown(dialog, HINT_PREVIEW_REFUSAL)
        assert dialog._ok.isEnabled() is False
    finally:
        _close(dialog)


def test_preview_exception_shows_visible_remedy(qapp):
    def on_change(_distance_m, _side):
        raise RuntimeError('boom')

    dialog = _dialog(on_change)
    try:
        _show(dialog)
        qapp.processEvents()
        _assert_message_pins(dialog, 'boom', HINT_PREVIEW_REFUSAL)
        _assert_remedy_shown(dialog, HINT_PREVIEW_REFUSAL)
        assert dialog._ok.isEnabled() is False
    finally:
        _close(dialog)


def test_empty_fix_hides_remedy(qapp):
    def on_change(_distance_m, _side):
        return Refusal(COLLAPSE_MESSAGE, '')

    dialog = _dialog(on_change)
    try:
        _show(dialog)
        qapp.processEvents()
        _assert_message_pins(dialog, COLLAPSE_MESSAGE, '')
        _assert_remedy_hidden(dialog)
        assert dialog._ok.isEnabled() is False
    finally:
        _close(dialog)


def test_correction_hides_remedy_and_enables_ok(qapp):
    dialog = _dialog()
    try:
        _show(dialog)
        _set_distance_text(dialog, '')
        qapp.processEvents()
        _assert_remedy_shown(dialog, HINT_NOT_A_LENGTH)
        assert dialog._ok.isEnabled() is False
        _set_distance_text(dialog, '2')
        qapp.processEvents()
        _assert_remedy_hidden(dialog)
        assert dialog._ok.isEnabled() is True
        assert dialog._message.isVisible() is False
        assert dialog._message.text() == ''
    finally:
        _close(dialog)


@pytest.mark.xdist_group('real_display_focus')
def test_refusal_ink_unchanged_on_message_not_remedy(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dialog = None
    try:
        def on_change(_distance_m, _side):
            return Refusal(COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)

        set_current_theme(PALETTE_A, settings=None)
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        dialog = _dialog(on_change)
        _show(dialog)
        qapp.processEvents()
        _assert_message_pins(dialog, COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)
        _assert_remedy_shown(dialog, HINT_PREVIEW_REFUSAL)
        assert dialog._message.styleSheet().lower() == (
            'color: #ff8fae; font-weight: 600;')
        assert _remedy(dialog).styleSheet() == ''
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        _close(dialog)
        _restore_app(qapp, sheet, palette, theme)


def test_remedy_is_not_in_tab_order(qapp):
    def on_change(_distance_m, _side):
        return Refusal(COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)

    dialog = _dialog(on_change)
    try:
        _show(dialog)
        qapp.processEvents()
        remedy = _remedy(dialog)
        _assert_remedy_shown(dialog, HINT_PREVIEW_REFUSAL)
        assert dialog._message.focusPolicy() == Qt.FocusPolicy.StrongFocus
        assert remedy.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert not (int(remedy.focusPolicy()) & int(Qt.FocusPolicy.TabFocus))

        visited = []
        node = dialog
        for _ in range(64):
            node = node.nextInFocusChain()
            if node is None or node in visited:
                break
            visited.append(node)
        tabbable = [
            widget for widget in visited
            if widget.isEnabled()
            and widget.isVisible()
            and int(widget.focusPolicy()) & int(Qt.FocusPolicy.TabFocus)
        ]
        assert remedy not in tabbable
        assert all(widget.objectName() != 'offsetRemedy' for widget in tabbable)

        dialog._distance.setFocus(Qt.FocusReason.TabFocusReason)
        qapp.processEvents()
        first = dialog.focusWidget()
        focused = []
        for _ in range(24):
            dialog.focusNextChild()
            qapp.processEvents()
            current = dialog.focusWidget()
            focused.append(current)
            assert current is not remedy
            if current is first:
                break
        assert remedy not in focused
    finally:
        _close(dialog)


@pytest.mark.xdist_group('real_display_focus')
def test_refusal_after_show_applies_live_ink_without_plugin(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.setStyleSheet('')
        qapp.processEvents()
        set_current_theme(PALETTE_A, settings=None)

        def ok(_distance_m, _side):
            return None

        dialog = _dialog(ok)
        _show(dialog)
        qapp.processEvents()
        assert dialog._message.isVisible() is False
        assert dialog._ok.isEnabled() is True
        qapp.setStyleSheet(application_stylesheet(PALETTE_A))
        qapp.processEvents()
        dialog._on_change = lambda *_: Refusal(
            COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)
        dialog._distance.setValue(3.0)
        dialog._preview_timer.stop()
        dialog._emit_change()
        qapp.processEvents()
        _assert_message_pins(dialog, COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)
        _assert_remedy_shown(dialog, HINT_PREVIEW_REFUSAL)
        assert dialog._message.styleSheet().lower() == (
            'color: #ff8fae; font-weight: 600;')
        assert _remedy(dialog).styleSheet() == ''
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        _close(dialog)
        _restore_app(qapp, sheet, palette, theme)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('theme', (PALETTE_A, PALETTE_B), ids=('A', 'B'))
@pytest.mark.parametrize('narrow', (False, True), ids=('default', 'narrow'))
def test_remedy_not_clipped(qapp, theme, narrow):
    sheet, palette, previous = _snapshot_app(qapp)
    dialog = None
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(application_stylesheet(theme))
        dialog = OffsetEntitiesDialog(
            None, distance_m=DEFAULT_DISTANCE_M, side='inward', unit='mm',
            on_change=lambda *_: Refusal(
                COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL))
        _show(dialog)
        qapp.processEvents()
        dialog.adjustSize()
        qapp.processEvents()
        if narrow:
            dialog.resize(dialog.minimumSizeHint().width(), dialog.height())
            qapp.processEvents()
        remedy = _remedy(dialog)
        assert remedy.isVisible()
        needed = remedy.heightForWidth(remedy.width())
        assert remedy.height() >= needed
        assert dialog.rect().contains(remedy.geometry())
        _restore_app(qapp, sheet, palette, previous)
        _assert_app_unchanged(qapp, sheet, palette, previous)
    finally:
        _close(dialog)
        _restore_app(qapp, sheet, palette, previous)


@pytest.mark.xdist_group('app_chrome')
def test_reason_and_remedy_screenshots_both_palettes(qapp):
    sheet, palette, theme = _snapshot_app(qapp)
    dialogs = []
    try:
        qapp.setPalette(qapp.style().standardPalette())
        qapp.processEvents()

        def on_change(_distance_m, _side):
            return Refusal(COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)

        for name, kenforma_theme in (
                (PALETTE_A_NAME, PALETTE_A),
                (PALETTE_B_NAME, PALETTE_B)):
            set_current_theme(name, settings=None)
            qapp.setStyleSheet(application_stylesheet(kenforma_theme))
            dialog = _dialog(on_change)
            dialogs.append(dialog)
            _show(dialog)
            qapp.processEvents()
            _assert_message_pins(dialog, COLLAPSE_MESSAGE, HINT_PREVIEW_REFUSAL)
            _assert_remedy_shown(dialog, HINT_PREVIEW_REFUSAL)
            dialog.adjustSize()
            qapp.processEvents()
            _shot(dialog, name, '')
            dialog.resize(NARROW_WIDTH, dialog.sizeHint().height())
            qapp.processEvents()
            _shot(dialog, name, '-narrow')
        _restore_app(qapp, sheet, palette, theme)
        _assert_app_unchanged(qapp, sheet, palette, theme)
    finally:
        for dialog in dialogs:
            _close(dialog)
        _restore_app(qapp, sheet, palette, theme)
