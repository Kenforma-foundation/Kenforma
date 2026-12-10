"""
tests/test_ui_l39_revolve_font_refit.py
=======================================
Revolve (Insert > Revolve, product form) refits when the chrome font
changes while it is open, as Fillet (#4146), l39_149, l39_152 and l39_154
do: the dialog equals a fresh open at the new
font, both ways.

Before, a 13 px -> 26 px change kept the 13 px width (the Depth row and
note were squeezed into a dialog narrower than a fresh 26 px open), and
going back to 13 px kept the grown height; a grown dialog also kept its
old top-left, so at 26 px the frame and OK / Cancel ran 220 px past the
right edge of the screen. Real window at 1400x900 under
the application QSS, official typography; no pixel literals.

The window fixture saves the incoming app font / stylesheet / palette /
theme on entry and restores exactly those on teardown (never a hard-coded
13 px plus the application sheet).

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
E1     no changeEvent                                  every trip
E2     no adjustSize in _fit_to_font                   every trip
E3     fit runs synchronously in changeEvent           (equivalent offscreen)
E5     no move after the grow                          frame on screen
=====  ==============================================  ======================
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

TRIPS = (('13px', '26px'), ('26px', '13px'), ('13px', '14pt'))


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


def _settle(qapp):
    for _ in range(5):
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
    _settle(qapp)


def _open(window, qapp):
    from kenforma.ui.product_revolve_dialog import RevolveCreateDialog
    dialog = RevolveCreateDialog(window)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _fresh_size(window, qapp, font_spec):
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp)
    try:
        return dialog.size()
    finally:
        _close(dialog, qapp)



def _assert_on_screen(dialog):
    """The frame, OK / Cancel included, lies inside availableGeometry."""
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    assert available.contains(frame), (
        f'frame {frame.getRect()} outside available {available.getRect()}')


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('start,end', TRIPS, ids=[f'{a}-{b}' for a, b in TRIPS])
def test_a_live_font_change_fits_revolve_to_a_fresh_open(qapp, window, start, end):
    fresh = _fresh_size(window, qapp, end)
    _chrome(qapp, start)
    dialog = _open(window, qapp)
    try:
        opened = dialog.size()
        _chrome(qapp, end)
        live = dialog.size()
        _assert_on_screen(dialog)
        msg = (
            f'Revolve opened at {start} ({opened.width()}x{opened.height()}) '
            f'is {live.width()}x{live.height()} after a live change to {end}; '
            f'a fresh {end} open is {fresh.width()}x{fresh.height()}')
        if end == '13px':
            assert live == fresh, msg
        else:
            # Growing: as wide as a fresh open, no shorter than the
            # layout's minimum, and the note shows its whole text. (A
            # fresh 26 px open keeps the note height it measured at the
            # pre-show width, a few px taller than its text needs; that
            # is a separate fresh-open follow-up, not pinned here.)
            assert live.width() == fresh.width(), msg
            assert live.height() <= fresh.height(), msg
            assert live.height() >= dialog.minimumSizeHint().height(), msg
        note = dialog._note
        if note.isVisible() and note.text():
            assert note.height() >= note.heightForWidth(note.width())
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
def test_a_live_round_trip_shrinks_back_to_a_fresh_open(qapp, window):
    fresh_13 = _fresh_size(window, qapp, '13px')
    fresh_26 = _fresh_size(window, qapp, '26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _chrome(qapp, '26px')
        assert dialog.width() == fresh_26.width()
        assert dialog.height() >= dialog.minimumSizeHint().height()
        _assert_on_screen(dialog)
        _chrome(qapp, '13px')
        assert dialog.size() == fresh_13, (
            f'after 13 -> 26 -> 13 px Revolve is '
            f'{dialog.width()}x{dialog.height()}; a fresh 13 px open is '
            f'{fresh_13.width()}x{fresh_13.height()}')
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)
