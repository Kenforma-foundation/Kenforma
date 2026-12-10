"""
tests/test_ui_l39_extrude_font_refit.py
=======================================
Extrude refits when the chrome font changes while it is open, as Fillet
(#4146), l39_149 and l39_152 do: the dialog equals a fresh open at the new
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

Grown dialogs keep the frame and OK / Cancel inside availableGeometry
on both axes, never past its origin, from the default and bottom-right
placements at 14 pt and 26 px. Placement is pinned, not only size().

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
from PyQt6.QtWidgets import QApplication, QDialogButtonBox  # noqa: E402

TRIPS = (('13px', '26px'), ('26px', '13px'), ('13px', '14pt'))
GROW_SPECS = ('14pt', '26px')
PLACEMENTS = ('default', 'bottom-right')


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
    from kenforma.ui.extrude_dialog import ExtrudeDialog
    dialog = ExtrudeDialog(window)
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


def _place_bottom_right(dialog):
    """Sit the frame's bottom-right on the available bottom-right.

    A width / height grow then overflows both axes unless the dialog
    moves left / up. Default (Qt-centred) placement can stay on a
    large screen; this leftover is the H1 / M1 pin.
    """
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    target_x = available.x() + available.width() - frame.width()
    target_y = available.y() + available.height() - frame.height()
    if target_x < available.x():
        target_x = available.x()
    if target_y < available.y():
        target_y = available.y()
    dx = target_x - frame.x()
    dy = target_y - frame.y()
    if dx or dy:
        dialog.move(dialog.x() + dx, dialog.y() + dy)


def _assert_on_screen(dialog):
    """The frame, OK / Cancel included, lies inside availableGeometry."""
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x(), (
        f'frame x {frame.x()} past available origin {available.x()}')
    assert frame.y() >= available.y(), (
        f'frame y {frame.y()} past available origin {available.y()}')
    assert frame.x() + frame.width() <= avail_right, (
        f'frame {frame.getRect()} outside available {available.getRect()}')
    assert frame.y() + frame.height() <= avail_bottom, (
        f'frame {frame.getRect()} outside available {available.getRect()}')
    buttons = dialog.findChild(QDialogButtonBox)
    assert buttons is not None
    top = buttons.mapToGlobal(buttons.rect().topLeft())
    assert top.x() >= available.x()
    assert top.y() >= available.y()
    assert top.x() + buttons.width() <= avail_right
    assert top.y() + buttons.height() <= avail_bottom
    assert buttons.y() + buttons.height() <= dialog.height()


def _assert_clamped_placement(dialog, opened_frame):
    """Qt kept the old top-left; we only moved left / up to stay on screen."""
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    assert frame.x() <= opened_frame.x()
    assert frame.y() <= opened_frame.y()
    assert frame.x() >= available.x()
    assert frame.y() >= available.y()
    unmoved_right = opened_frame.x() + frame.width()
    unmoved_bottom = opened_frame.y() + frame.height()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    if unmoved_right > avail_right:
        assert frame.x() < opened_frame.x(), (
            f'grew past the right edge but stayed at x={frame.x()} '
            f'(opened x={opened_frame.x()}, width {frame.width()}, '
            f'available {available.getRect()})')
    if unmoved_bottom > avail_bottom:
        assert frame.y() < opened_frame.y(), (
            f'grew past the bottom edge but stayed at y={frame.y()} '
            f'(opened y={opened_frame.y()}, height {frame.height()}, '
            f'available {available.getRect()})')
    _assert_on_screen(dialog)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('start,end', TRIPS, ids=[f'{a}-{b}' for a, b in TRIPS])
def test_a_live_font_change_fits_extrude_to_a_fresh_open(qapp, window, start, end):
    fresh = _fresh_size(window, qapp, end)
    _chrome(qapp, start)
    dialog = _open(window, qapp)
    try:
        opened = dialog.size()
        _chrome(qapp, end)
        live = dialog.size()
        _assert_on_screen(dialog)
        assert live == fresh, (
            f'Extrude opened at {start} ({opened.width()}x{opened.height()}) '
            f'is {live.width()}x{live.height()} after a live change to {end}; '
            f'a fresh {end} open is {fresh.width()}x{fresh.height()}')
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
        assert dialog.size() == fresh_26
        _assert_on_screen(dialog)
        _chrome(qapp, '13px')
        assert dialog.size() == fresh_13, (
            f'after 13 -> 26 -> 13 px Extrude is '
            f'{dialog.width()}x{dialog.height()}; a fresh 13 px open is '
            f'{fresh_13.width()}x{fresh_13.height()}')
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('font_spec', GROW_SPECS)
@pytest.mark.parametrize('placement', PLACEMENTS)
def test_a_grown_extrude_keeps_frame_and_buttons_on_screen(
        qapp, window, font_spec, placement):
    fresh = _fresh_size(window, qapp, font_spec)
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        if placement == 'bottom-right':
            _place_bottom_right(dialog)
            _settle(qapp)
        opened_frame = dialog.frameGeometry()
        _chrome(qapp, font_spec)
        assert dialog.size() == fresh, (
            f'Extrude opened at 13 px from {placement} is '
            f'{dialog.width()}x{dialog.height()} after a live change to '
            f'{font_spec}; a fresh {font_spec} open is '
            f'{fresh.width()}x{fresh.height()}')
        _assert_clamped_placement(dialog, opened_frame)
    finally:
        _close(dialog, qapp)
