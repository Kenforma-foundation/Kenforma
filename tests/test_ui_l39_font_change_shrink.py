"""
tests/test_ui_l39_font_change_shrink.py
=======================================
Boundary, Offset Entities and Sketch Corner (fillet) refit
when the chrome font changes while they are open, as Fillet (#4146) and
l39_149 do: the dialog equals a fresh open at the new font, both ways.

Before, a 13 px -> 26 px change grew them (the layout minimum pushed them
out), but going back to 13 px kept the 26 px size: Boundary 847x533 where a
fresh 13 px open is 537x533, Offset Entities 492x157 (271x105), Sketch
Corner 461x152 (255x99). Sketch Corner's chamfer kind pins its minimum to
the opening font's size and is not in this file. After that grow the
dialog moves left / up (never past the available origin) and then clamps
height so the frame and OK / Cancel sit inside availableGeometry on both
axes when the fitted size itself fits the screen. Real window at 1400x900
under the application QSS, official typography; no pixel literals.

The window fixture saves the incoming app font / stylesheet / palette /
theme on entry and restores exactly those on teardown (never a hard-coded
13 px plus the application sheet).

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
F1     no changeEvent (per dialog)                     that dialog's cases
F2     fit runs synchronously in changeEvent           that dialog's cases
H2     x-move removed (width grow keeps opening x)     14 pt / 26 px both-axes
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

DIALOGS = ('boundary', 'offset', 'corner_fillet')
TRIPS = (('13px', '26px'), ('26px', '13px'), ('13px', '14pt'))
GROW_SPECS = ('14pt', '26px')
PLACEMENTS = ('default', 'bottom_right')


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
    _settle(qapp)


def _settle(qapp):
    for _ in range(5):
        qapp.processEvents()


def _make(window, kind):
    if kind == 'boundary':
        from kenforma.ui.boundary_dialog import BoundaryDialog
        return BoundaryDialog(window)
    if kind == 'offset':
        from kenforma.ui.sketch_offset_dialog import OffsetEntitiesDialog
        return OffsetEntitiesDialog(window, distance_m=0.002, side='left')
    from kenforma.ui.sketch_corner_dialog import SketchCornerDialog
    return SketchCornerDialog(window, kind=kind.split('_')[1],
                              distance_m=0.002)


def _open(window, qapp, kind):
    dialog = _make(window, kind)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _fresh_size(window, qapp, kind, font_spec):
    _chrome(qapp, font_spec)
    dialog = _open(window, qapp, kind)
    try:
        return dialog.size()
    finally:
        _close(dialog, qapp)


def _buttons(dialog):
    buttons = getattr(dialog, '_buttons', None)
    if buttons is None:
        buttons = dialog.findChild(QDialogButtonBox)
    return buttons


def _place_bottom_right(dialog):
    """Put the open dialog at the available bottom-right leftover.

    Qt may already sit near the right edge of the 800-wide fixture; this
    also parks the bottom so a height grow is not an accident of a
    centred open.
    """
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    target_x = avail_right - frame.width()
    target_y = avail_bottom - frame.height()
    if target_x < available.x():
        target_x = available.x()
    if target_y < available.y():
        target_y = available.y()
    dx = target_x - frame.x()
    dy = target_y - frame.y()
    if dx or dy:
        dialog.move(dialog.x() + dx, dialog.y() + dy)


def _assert_on_both_axes(dialog):
    """Frame and button box lie inside availableGeometry on both axes.

    A fitted size that is itself wider or taller than the available
    rect is parked at the available origin (Hole #4150 r2: never past
    left / top). Right / bottom are required inside when the size fits.
    """
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x()
    assert frame.y() >= available.y()
    if frame.width() <= available.width():
        assert frame.x() + frame.width() <= avail_right
    if frame.height() <= available.height():
        assert frame.y() + frame.height() <= avail_bottom
    buttons = _buttons(dialog)
    top = buttons.mapToGlobal(buttons.rect().topLeft())
    assert top.x() >= available.x()
    assert top.y() >= available.y()
    if buttons.width() <= available.width():
        assert top.x() + buttons.width() <= avail_right
    if buttons.height() <= available.height():
        assert top.y() + buttons.height() <= avail_bottom
    assert buttons.y() + buttons.height() <= dialog.height()


@pytest.mark.parametrize('trip', TRIPS, ids=lambda t: '-'.join(t))
@pytest.mark.parametrize('kind', DIALOGS)
def test_a_live_font_change_equals_a_fresh_open(window, qapp, kind, trip):
    start, end = trip
    fresh = _fresh_size(window, qapp, kind, end)
    _chrome(qapp, start)
    dialog = _open(window, qapp, kind)
    try:
        assert dialog.size() != fresh
        _chrome(qapp, end)
        assert dialog.size() == fresh
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('placement', PLACEMENTS)
@pytest.mark.parametrize('font_spec', GROW_SPECS)
@pytest.mark.parametrize('kind', DIALOGS)
def test_a_live_font_grow_stays_on_the_screen(
        window, qapp, kind, font_spec, placement):
    # UXC / Hole #4150 r2: a grow from the default leftover x, or from
    # a bottom-right park, must move left / up so the frame and the
    # button box stay inside availableGeometry at 14 pt and 26 px.
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind)
    try:
        if placement == 'bottom_right':
            _place_bottom_right(dialog)
            qapp.processEvents()
        _chrome(qapp, font_spec)
        _assert_on_both_axes(dialog)
    finally:
        _close(dialog, qapp)
