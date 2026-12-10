"""
tests/test_ui_l39_fillet_type_refit.py
======================================
Fillet (Insert) fits itself to each Type, and to a chrome font change,
while open (#4136 FU2 probe).

A live Type change hid and showed rows but never refit the dialog: Edge
Fillet -> Full Round left it shorter than Full Round needs, and every
later switch only grew it; a live 13 -> 26 -> 13 px switch kept the
26 px size. Real window at 1400x900 under the application QSS, official
typography 13 px / 14 pt / 26 px. The expected size is the dialog's own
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
from PyQt6.QtGui import QFont  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

SPECS = ('13px', '14pt', '26px')
WALK = (1, 2, 0, 2, 1, 0)


@pytest.fixture(autouse=True)
def _restore_incoming_chrome():
    """Leave the app font and sheet as this test found them (l39_153).

    A later file on the same hw worker inherits whatever chrome a test
    leaves behind; restore the incoming font and sheet, not a default.
    """
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    font, sheet = QFont(app.font()), app.styleSheet()
    yield
    app.setStyleSheet(sheet)
    app.setFont(font)
    app.processEvents()


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    from kenforma.ui.mainwindow import KenformaMainWindow
    from ._ui_window import dispose_window
    win = KenformaMainWindow()
    win.resize(1400, 900)
    win.show()
    qapp.processEvents()
    yield win
    _chrome(qapp, '13px')
    dispose_window(win)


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
    from kenforma.ui.fillet_dialog import FilletDialog
    dialog = FilletDialog(window, radius=2.0, selector=('edges',),
                          for_place=True)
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
    # word-wrapped rows need at that width, never past the screen, as
    # Chamfer (fit_dialog_to_rows, l39_145).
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
        assert dialog._type.count() == 3
        opened = dialog.size()
        assert opened == _fitted(dialog)
        for step, index in enumerate(WALK):
            dialog._type.setCurrentIndex(index)
            qapp.processEvents()
            qapp.processEvents()
            assert dialog.size() == _fitted(dialog), (
                step, dialog._type.currentText())
        # Round trip back to Edge Fillet: no height left over.
        assert dialog.height() == opened.height()
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('index', (0, 1, 2))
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
