"""
tests/test_ui_l39_chamfer_type_refit.py
=======================================
Chamfer (Insert) fits itself to each Type, and to a chrome font change,
while open (same defect as Fillet, l39_137).

A live Type change hid and showed rows but never refit the dialog: Edge
Chamfer -> Vertex Chamfer left it narrower and shorter than Vertex needs,
and switching back only grew it; a live 13 -> 26 -> 13 px switch kept the
26 px size. Real window at 1400x900 under the application QSS, official
typography 13 px / 14 pt / 26 px. Held to 2/3 of the screen (14 pt,
26 px) the dialog also takes the height its word-wrapped schematic note
needs at the width it got (never past the screen), so a switch cannot
crop the note the way #4146's first cut did (UXC M1). After that grow
the dialog moves up (never above the available top) and then clamps
height so the frame and OK / Cancel sit inside availableGeometry; if
the cap still cannot fit every row, the schematic shrinks before the
Vertex note is cropped. The expected size is the dialog's own
size hint, held to the screen the way Qt holds a fresh open (a top-level
never opens past 2/3 of the screen unless its minimum needs it); no pixel
literals.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QSize  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

SPECS = ('13px', '14pt', '26px')
WALK = (1, 0, 1, 0)


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from kenforma.ui.theme import current_theme, set_current_theme
    from ._ui_window import dispose_window
    theme = current_theme()
    saved = (qapp.styleSheet(), QPalette(qapp.palette()), QFont(qapp.font()))
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    try:
        yield win
    finally:
        dispose_window(win)
        set_current_theme(theme, settings=None)
        qapp.setStyleSheet(saved[0])
        qapp.setPalette(saved[1])
        qapp.setFont(saved[2])
        qapp.processEvents()


def _chrome(qapp, font_spec):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    font = QFont(qapp.font().family())
    if font_spec.endswith('px'):
        font.setPixelSize(int(font_spec[:-2]))
    else:
        font.setPointSize(int(font_spec[:-2]))
    qapp.setFont(font)
    qapp.setStyleSheet(sheet.replace('font-size: 13px;',
                                     f'font-size: {font_spec};'))
    qapp.processEvents()


def _open(window, qapp, index=0):
    from kenforma.ui.chamfer_dialog import ChamferDialog
    dialog = ChamferDialog(window, for_place=True)
    dialog._type.setCurrentIndex(index)
    dialog.show()
    qapp.processEvents()
    qapp.processEvents()
    return dialog


def _fitted(dialog):
    """The size Qt gives this dialog on a fresh open, from its own hint."""
    screen = dialog.screen().availableGeometry()
    # Qt's own cap (QWidget::adjustSize) is integer 2/3 per side;
    # QSize * 2 / 3 rounds (640 -> 427, Qt gives 426 at DPI 120).
    cap = QSize(screen.width() * 2 // 3, screen.height() * 2 // 3)
    size = dialog.sizeHint().boundedTo(cap).expandedTo(
        dialog.minimumSizeHint())
    # Held narrower than its hint, the dialog takes the height its
    # word-wrapped rows need at that width, never past the screen.
    # Window chrome is subtracted so the frame still fits.
    layout = dialog.layout()
    if layout.hasHeightForWidth():
        chrome = 0
        if dialog.isVisible():
            chrome = max(0, dialog.frameGeometry().height() - dialog.height())
        max_h = max(1, screen.height() - chrome)
        size.setHeight(max(size.height(), min(
            layout.totalHeightForWidth(size.width()), max_h)))
        # The uncropped minimum can pass the client height; the fit
        # holds OK / Cancel on screen (531 at DPI 144, not 535).
        size.setHeight(min(size.height(), max_h))
    return size


def _assert_on_screen(dialog):
    """Frame and button box lie inside availableGeometry (H1 / UXC M2)."""
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x()
    assert frame.y() >= available.y()
    assert frame.x() + frame.width() <= avail_right
    assert frame.y() + frame.height() <= avail_bottom
    buttons = dialog._buttons
    top = buttons.mapToGlobal(buttons.rect().topLeft())
    assert top.x() >= available.x()
    assert top.y() >= available.y()
    assert top.x() + buttons.width() <= avail_right
    assert top.y() + buttons.height() <= avail_bottom
    assert buttons.y() + buttons.height() <= dialog.height()


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', SPECS)
def test_a_live_type_change_fits_the_dialog_to_that_type(
        qapp, window, font_spec):
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, 0)
    try:
        assert dialog._type.count() == 2
        opened = dialog.size()
        assert opened == _fitted(dialog)
        for step, index in enumerate(WALK):
            dialog._type.setCurrentIndex(index)
            qapp.processEvents()
            qapp.processEvents()
            assert dialog.size() == _fitted(dialog), (
                step, dialog._type.currentText())
        # Round trip back to Edge Chamfer: no height left over.
        assert dialog.height() == opened.height()
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('index', (0, 1))
def test_a_live_font_change_fits_the_dialog_both_ways(qapp, window, index):
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, index)
    try:
        opened = dialog.size()
        for font_spec in ('26px', '13px', '14pt', '13px'):
            _chrome(qapp, font_spec)
            qapp.processEvents()
            assert dialog.size() == _fitted(dialog), font_spec
        assert dialog.height() == opened.height()
    finally:
        _close(dialog, qapp)


def _preview_shown(dialog):
    preview = dialog._preview
    assert preview.isVisible()
    capped = (dialog.height()
              >= dialog.screen().availableGeometry().height())
    return preview.height(), preview.heightForWidth(preview.width()), capped


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', SPECS)
def test_a_type_switch_shows_every_preview_line(qapp, window, font_spec):
    _chrome(qapp, font_spec)
    fresh = {}
    for index in (0, 1):
        dialog = _open(window, qapp, index)
        try:
            height, needed, capped = _preview_shown(dialog)
            assert height >= needed or capped, (font_spec, index)
            fresh[index] = (dialog.size(), height)
        finally:
            _close(dialog, qapp)
    for start, index in ((0, 1), (1, 0)):
        dialog = _open(window, qapp, start)
        try:
            dialog._type.setCurrentIndex(index)
            qapp.processEvents()
            qapp.processEvents()
            height, needed, capped = _preview_shown(dialog)
            assert height >= needed or capped, (font_spec, start, index)
            assert (dialog.size(), height) == fresh[index], (
                font_spec, start, index)
        finally:
            _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('index', (0, 1))
def test_a_26px_fit_keeps_the_dialog_on_the_screen(qapp, window, index):
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, index)
    try:
        _assert_on_screen(dialog)
        for step in WALK:
            dialog._type.setCurrentIndex(step)
            qapp.processEvents()
            qapp.processEvents()
            _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, index)
    try:
        _chrome(qapp, '26px')
        qapp.processEvents()
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
def test_a_26px_vertex_note_is_not_cropped(qapp, window):
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, 1)
    try:
        height, needed, _capped = _preview_shown(dialog)
        assert height >= needed, (height, needed, dialog.size())
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)
    dialog = _open(window, qapp, 0)
    try:
        dialog._type.setCurrentIndex(1)
        qapp.processEvents()
        qapp.processEvents()
        height, needed, _capped = _preview_shown(dialog)
        assert height >= needed, (height, needed, dialog.size())
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)
