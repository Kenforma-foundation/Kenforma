"""
tests/test_ui_l39_rounding_wrap_rows.py
=======================================
Fillet and Chamfer (Insert) put every caption above its field when the
rows side by side are wider than the screen (l39_445).

At 26 px chrome on a DPI 144 screen (533 logical wide) Edge Chamfer's
least width was 545 on box fonts and Edge Fillet's 620 ('Setback (not
available)' beside a combo), so the frame ran past the right edge and
OK / Cancel with it; the row-fit helper kept the minimum width by design.
The shared fit now
wraps the form (QFormLayout WrapAllRows) only when side by side does not
fit, and goes back to side by side when it does (13 px, or a wider
screen). A screen stub of 533 x 533 makes every DPI cell exercise the
Edge Fillet wrap; Edge Chamfer's side-by-side width depends on the font
(545 on box fonts, 506-510 on the probe runners), so its wrap is pinned on
a 480-wide stub that every font overflows; the real screen pins the
on-screen frame and live == fresh.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QFont, QPalette  # noqa: E402
from PyQt6.QtWidgets import QApplication, QFormLayout  # noqa: E402

WRAP = QFormLayout.RowWrapPolicy.WrapAllRows
SIDE = QFormLayout.RowWrapPolicy.DontWrapRows
CASES = (('chamfer', 0), ('chamfer', 1), ('fillet', 0), ('fillet', 1))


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


def _dialog_class(kind):
    if kind == 'chamfer':
        from kenforma.ui.chamfer_dialog import ChamferDialog
        return ChamferDialog
    from kenforma.ui.fillet_dialog import FilletDialog
    return FilletDialog


def _open(window, qapp, kind, index, screen=None):
    dialog = _dialog_class(kind)(window, for_place=True)
    if screen is not None:
        dialog.screen = lambda: screen
    dialog._type.setCurrentIndex(index)
    dialog.show()
    qapp.processEvents()
    qapp.processEvents()
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


class _Screen533:
    """A 533 x 533 available screen (DPI 144 offscreen), any cell."""

    side = 533

    def availableGeometry(self):
        return QRect(0, 0, self.side, self.side)


class _Screen480(_Screen533):
    """A 480 x 480 screen: narrower than Edge Chamfer side by side at 26 px
    on every font seen (box 545, runners 506-510)."""

    side = 480


def _side_by_side_least(dialog):
    """The least frame width with captions beside their fields."""
    form = dialog._form
    keep = form.rowWrapPolicy()
    form.setRowWrapPolicy(SIDE)
    form.invalidate()
    dialog.layout().invalidate()
    least = dialog.minimumSizeHint().width()
    form.setRowWrapPolicy(keep)
    form.invalidate()
    dialog.layout().invalidate()
    chrome = max(0, dialog.frameGeometry().width() - dialog.width())
    return least + chrome


def _assert_on_screen(dialog):
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    assert frame.x() >= available.x()
    assert frame.x() + frame.width() <= available.x() + available.width()
    assert frame.y() >= available.y()
    assert frame.y() + frame.height() <= available.y() + available.height()
    buttons = dialog._buttons
    right = buttons.mapToGlobal(buttons.rect().topRight()).x()
    assert right <= available.x() + available.width()


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,index', CASES)
def test_a_533_screen_wraps_captions_only_when_side_by_side_is_too_wide(
        qapp, window, kind, index):
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, kind, index, _Screen533())
    try:
        too_wide = _side_by_side_least(dialog) > 533
        assert dialog._form.rowWrapPolicy() == (WRAP if too_wide else SIDE)
        chrome = max(0, dialog.frameGeometry().width() - dialog.width())
        assert dialog.minimumSizeHint().width() + chrome <= 533, (
            kind, index, dialog.minimumSizeHint())
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,screen', (('fillet', _Screen533),
                                          ('chamfer', _Screen480)))
def test_edge_rows_wrap_when_side_by_side_overflows_at_26px(
        qapp, window, kind, screen):
    # The defect this fixes is real at every cell: side by side, Edge
    # Fillet at 26 px is wider than 533, and Edge Chamfer than 480 (it is
    # past 533 only on some fonts, which the conditional test above covers).
    _chrome(qapp, '26px')
    stub = screen()
    dialog = _open(window, qapp, kind, 0, stub)
    try:
        assert _side_by_side_least(dialog) > stub.side
        assert dialog._form.rowWrapPolicy() == WRAP
        chrome = max(0, dialog.frameGeometry().width() - dialog.width())
        assert dialog.minimumSizeHint().width() + chrome <= stub.side, (
            kind, dialog.minimumSizeHint())
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,index', CASES)
def test_13px_keeps_captions_beside_their_fields(qapp, window, kind, index):
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind, index, _Screen533())
    try:
        assert dialog._form.rowWrapPolicy() == SIDE
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,index', CASES)
def test_26px_frame_and_buttons_stay_on_the_real_screen(
        qapp, window, kind, index):
    _chrome(qapp, '26px')
    dialog = _open(window, qapp, kind, index)
    try:
        _assert_on_screen(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,index', CASES)
def test_live_13_26_13_matches_a_fresh_open(qapp, window, kind, index):
    screen = _Screen533()
    fresh = {}
    for spec in ('13px', '26px'):
        _chrome(qapp, spec)
        dialog = _open(window, qapp, kind, index, screen)
        try:
            fresh[spec] = (dialog._form.rowWrapPolicy(),
                           dialog.minimumSizeHint().width())
        finally:
            _close(dialog, qapp)
    _chrome(qapp, '13px')
    dialog = _open(window, qapp, kind, index, screen)
    try:
        for spec in ('26px', '13px'):
            _chrome(qapp, spec)
            qapp.processEvents()
            qapp.processEvents()
            live = (dialog._form.rowWrapPolicy(),
                    dialog.minimumSizeHint().width())
            assert live == fresh[spec], (kind, index, spec)
    finally:
        _close(dialog, qapp)


class _ScreenWide(_Screen533):
    """A screen whose width a test sets (offscreen frame chrome is 0)."""

    side = 1600


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind,index', CASES)
def test_the_frame_chrome_counts_in_the_wrap_decision(
        qapp, window, kind, index):
    # Offscreen window chrome is 0 px, so nothing above can tell the wrap
    # decision with chrome from one without (#4461 QA2 LOW: chrome = 0 in
    # _wrap_rows_to_screen survived). A frameGeometry stub adds a 20 px
    # border each side: a screen exactly as wide as side by side plus
    # that chrome keeps the captions beside their fields, and a screen
    # wide enough for the client alone (but not the chrome) wraps them.
    _chrome(qapp, '13px')
    screen = _ScreenWide()
    dialog = _open(window, qapp, kind, index, screen)
    try:
        assert dialog._form.rowWrapPolicy() == SIDE
        dialog.frameGeometry = lambda: dialog.geometry().adjusted(
            -20, -20, 20, 20)
        assert dialog.frameGeometry().width() == dialog.width() + 40
        need = _side_by_side_least(dialog)
        assert need == dialog.minimumSizeHint().width() + 40, need
        for side, policy in ((need, SIDE), (need - 1, WRAP),
                             (need - 40, WRAP), (need + 1, SIDE)):
            screen.side = side
            dialog._wrap_rows_to_screen()
            assert dialog._form.rowWrapPolicy() == policy, (
                kind, index, side, need)
    finally:
        _close(dialog, qapp)
