"""
tests/test_ui_l39_face_moves_font_refit.py
=========================================
Move Face (Insert > Face > Move) refits when the chrome font changes
while it is open, as Extrude (l39_154) and Revolve (l39_156) do: the
dialog equals a fresh open at the new font, both ways, and a live grow
keeps OK / Cancel inside availableGeometry (H1).

Before, a 13 px -> 26 px change kept the 13 px height (the rows and
note were cropped into a dialog shorter than a fresh 26 px open). A
position-only park then left the 26 px button box 17 px past an 800 px
screen. Real window at 1400x900 under the application QSS, official
typography; no pixel literals.

The window fixture saves the incoming app font / stylesheet / palette /
theme on entry and restores exactly those on teardown (never a
hard-coded 13 px plus the application sheet).

=====  ==============================================  ======================
id     mutant                                          pin
=====  ==============================================  ======================
F1     no FontChange branch                            every trip
F2     no resize / _fit_caption in _fit_to_font        every trip
F5     no move after the grow                          frame on screen
Fx     no x move after the grow                        live-grow frame right
Fs     no shrink-to-hint / no unscroll                 round trip
Fc     no cap / scroll                                 global button box
Ff     wrap/unwrap drops Distance focus                round trip
F6     no FocusIn ensureWidgetVisible filter           Tab Move radio in view
Fn     note.geometry() vs buttons (unclipped)          at_dpi 14 pt crop
Fsela  wrap does not restore Distance selectAll        Tab / wrap selection
Ff1    no post-cap / deferred Faces re-ensure          faces-first wrap in view
Fm2    ensureWidgetVisible without a 2 px full-rect    Tab Distance unclipped
Fm3    FocusIn filter not removed on unwrap            unwrap FocusIn silent
Fm4    no re-ensure of an already-focused Move radio   13→14 pt Move in view
Fm5    margin = 0 (flush full-rect correction)         Tab Distance m_bot >= 1
Fw1    no _fit_body_width (Rotate body > viewport)     Rotate hbar max 0
Fw2    axis radios never stacked                       Rotate hbar max 0
Fw3    Rotate form rows never wrapped                  stack-not-enough WrapLongRows
Fh     shrink-to-hint uses only a stale widget sizeHint  stale sizeHint 20/20
Fw4    no refit on a Move -> Rotate switch             grow/Move-then-Rotate hbar 0
Fw5    unwrap keeps the stacked / wrapped rows         unwrap restores rows
Fn1    no tail-row ensure on a Move -> Rotate switch   grow then Rotate Name in view
Ff6    mode switch jumps to Name and hides Faces        grow/Faces/Rotate Faces in view
=====  ==============================================  ======================
"""

from __future__ import annotations

import hashlib
import os
import subprocess
import sys

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QEvent, QRect, QSize, Qt  # noqa: E402
from PyQt6.QtGui import QFont, QFontDatabase, QImage, QPalette  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QBoxLayout, QDialog, QDialogButtonBox, QFormLayout)

TRIPS = (('13px', '26px'), ('26px', '13px'), ('13px', '14pt'))
ON_SCREEN_SPECS = ('14pt', '26px')
PLACEMENTS = ('default', 'bottom_right')
FAMILIES = ('box', 'dejavu')
DPIS = (96, 120, 144)
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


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


def _chrome(qapp, font_spec, family=None):
    from kenforma.ui.app import application_stylesheet
    from kenforma.ui.theme import PALETTE_A, set_current_theme
    set_current_theme(PALETTE_A, settings=None)
    sheet = application_stylesheet(PALETTE_A)
    assert 'font-size: 13px;' in sheet
    if family == 'dejavu':
        names = [f for f in QFontDatabase.families()
                 if f.lower().startswith('dejavu sans')
                 and 'mono' not in f.lower()]
        assert names, 'DejaVu Sans is required for the DejaVu-only pin'
        font = QFont(names[0])
    else:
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


def _open(window, qapp):
    from kenforma.ui.product_face_moves_dialog import FaceMovesDialog
    dialog = FaceMovesDialog(window, window=window)
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _grab_sha16(dialog):
    image = dialog.grab().toImage().convertToFormat(QImage.Format.Format_ARGB32)
    ptr = image.bits()
    ptr.setsize(image.sizeInBytes())
    return hashlib.sha256(bytes(ptr)).hexdigest()[:16]


def _assert_focus_on_distance(dialog, qapp, when):
    focused = qapp.focusWidget()
    name = focused.objectName() if focused is not None else None
    assert dialog._distance.hasFocus() or focused is dialog._distance, (
        f'{when}: focus is {name!r} not Distance')


def _fresh_size(window, qapp, font_spec, family=None):
    _chrome(qapp, font_spec, family=family)
    dialog = _open(window, qapp)
    try:
        return dialog.size()
    finally:
        _close(dialog, qapp)


def _assert_buttons_in_available(dialog):
    """The button box's GLOBAL rect sits inside availableGeometry (H1)."""
    available = dialog.screen().availableGeometry()
    buttons = dialog.findChild(QDialogButtonBox)
    assert buttons is not None
    top = buttons.mapToGlobal(buttons.rect().topLeft())
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert top.x() >= available.x(), (top, available)
    assert top.y() >= available.y(), (top, available)
    assert top.x() + buttons.width() <= avail_right, (top, buttons.size(), available)
    assert top.y() + buttons.height() <= avail_bottom, (
        top, buttons.size(), available)
    assert buttons.y() + buttons.height() <= dialog.height()


def _assert_on_screen(dialog):
    """Frame stays in availableGeometry; OK / Cancel globally on screen.

    2 px of frame-chrome slack is only for the frame (Lead OK for
    l39_145 / l39_154 / l39_156). The button box has no slack: that is
    the H1 pin the parked-at-top check missed.
    """
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    slack = 2
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    assert frame.x() >= available.x() - slack, (frame.x(), available.x())
    assert frame.y() >= available.y() - slack, (frame.y(), available.y())
    assert frame.x() + frame.width() <= avail_right + slack
    assert frame.y() + frame.height() <= avail_bottom + slack
    _assert_buttons_in_available(dialog)


def _rect_in(widget, target):
    """``widget.rect()`` mapped into ``target``'s coordinates."""
    top = widget.mapTo(target, widget.rect().topLeft())
    return QRect(top, widget.rect().size())


def _assert_no_note_crop_or_intersections(dialog):
    note = getattr(dialog, '_note', None)
    buttons = dialog.findChild(QDialogButtonBox)
    assert buttons is not None
    scroll = getattr(dialog, '_body_scroll', None)
    if note is not None and note.isVisible():
        needed = max(int(note.heightForWidth(max(int(note.width()), 1)) or 0),
                     1)
        assert int(note.height()) >= needed, (note.height(), needed)
        if scroll is not None:
            # After wrap, note.geometry() is in the body, buttons in the
            # dialog; compare the viewport-clipped note to the buttons
            # in dialog coordinates (#4161 QA2).
            viewport = scroll.viewport()
            visible = _rect_in(note, viewport).intersected(viewport.rect())
            if not visible.isEmpty():
                vis_dialog = QRect(
                    viewport.mapTo(dialog, visible.topLeft()),
                    visible.size())
                btn_dialog = _rect_in(buttons, dialog)
                assert not vis_dialog.intersects(btn_dialog), (
                    vis_dialog, btn_dialog)
        else:
            assert not note.geometry().intersects(buttons.geometry()), (
                note.geometry(), buttons.geometry())
    if scroll is not None:
        assert not scroll.geometry().intersects(buttons.geometry()), (
            scroll.geometry(), buttons.geometry())


def _in_scroll_viewport(widget, scroll) -> bool:
    """True when ``widget``'s rect lies inside the scroller viewport."""
    viewport = scroll.viewport()
    mapped = _rect_in(widget, viewport)
    return viewport.rect().contains(mapped)


def _assert_live_grow_clamped(dialog, opened_frame):
    """A live grow moved left / up when the unmoved frame would overflow."""
    available = dialog.screen().availableGeometry()
    frame = dialog.frameGeometry()
    avail_right = available.x() + available.width()
    avail_bottom = available.y() + available.height()
    unmoved_right = opened_frame.x() + frame.width()
    unmoved_bottom = opened_frame.y() + frame.height()
    if unmoved_right > avail_right:
        assert frame.x() < opened_frame.x(), (
            f'grew past the right edge but stayed at x={frame.x()} '
            f'(opened x={opened_frame.x()}, width {frame.width()}, '
            f'available {available.getRect()})')
    if unmoved_bottom > avail_bottom:
        assert frame.y() < opened_frame.y() or frame.height() < opened_frame.height(), (
            f'grew past the bottom edge but stayed at y={frame.y()} '
            f'(opened y={opened_frame.y()}, height {frame.height()}, '
            f'available {available.getRect()})')
    _assert_on_screen(dialog)
    _assert_no_note_crop_or_intersections(dialog)


def _place_bottom_right(dialog):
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


def _natural_fits(dialog, natural_size):
    available = dialog.screen().availableGeometry()
    chrome_w = max(0, dialog.frameGeometry().width() - dialog.width())
    chrome_h = max(0, dialog.frameGeometry().height() - dialog.height())
    return (
        natural_size.width() + chrome_w <= available.width()
        and natural_size.height() + chrome_h <= available.height())


def _process_dpi():
    return int(os.environ.get('QT_FONT_DPI') or '96')


def _relaunch_at_dpi(dpi, nodeid):
    env = os.environ.copy()
    env['QT_FONT_DPI'] = str(dpi)
    env['QT_QPA_PLATFORM'] = os.environ.get('QT_QPA_PLATFORM') or 'offscreen'
    env['PYTHONDONTWRITEBYTECODE'] = '1'
    proc = subprocess.run(
        [sys.executable, '-m', 'pytest', '-q', '--tb=line',
         '-p', 'no:cacheprovider', '-p', 'no:randomly', '-p', 'no:xdist',
         nodeid],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=180)
    out = proc.stdout + proc.stderr
    assert proc.returncode == 0, out[-4000:]


@pytest.mark.parametrize('trip', TRIPS, ids=lambda t: '-'.join(t))
def test_a_live_font_change_equals_a_fresh_open(window, qapp, trip):
    start, end = trip
    fresh = _fresh_size(window, qapp, end)
    _chrome(qapp, start)
    dialog = _open(window, qapp)
    try:
        opened = dialog.size()
        assert opened != fresh
        _chrome(qapp, end)
        if _natural_fits(dialog, fresh):
            assert dialog.size() == fresh, (
                f'after {start} -> {end} Move Face is '
                f'{dialog.width()}x{dialog.height()}; a fresh {end} open is '
                f'{fresh.width()}x{fresh.height()}')
        else:
            assert dialog.height() != opened.height(), (
                f'after {start} -> {end} Move Face stayed '
                f'{dialog.width()}x{dialog.height()}')
            assert dialog.height() < fresh.height(), (
                f'after {start} -> {end} Move Face is '
                f'{dialog.width()}x{dialog.height()}; a fresh {end} open is '
                f'{fresh.width()}x{fresh.height()} (uncapped)')
        _assert_on_screen(dialog)
        _assert_no_note_crop_or_intersections(dialog)
    finally:
        _close(dialog, qapp)


def test_a_live_round_trip_shrinks_back_to_a_fresh_open(qapp, window):
    fresh_13 = _fresh_size(window, qapp, '13px')
    fresh_26 = _fresh_size(window, qapp, '26px')
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        dialog._distance.setFocus()
        qapp.processEvents()
        _assert_focus_on_distance(dialog, qapp, 'open 13 px')
        _chrome(qapp, '26px')
        if _natural_fits(dialog, fresh_26):
            assert dialog.size() == fresh_26
        else:
            assert dialog.height() < fresh_26.height()
        _assert_on_screen(dialog)
        _assert_focus_on_distance(dialog, qapp, 'after 13 -> 26 px')
        _chrome(qapp, '13px')
        assert dialog.size() == fresh_13, (
            f'after 13 -> 26 -> 13 px Move Face is '
            f'{dialog.width()}x{dialog.height()}; a fresh 13 px open is '
            f'{fresh_13.width()}x{fresh_13.height()}')
        assert getattr(dialog, '_body_scroll', None) is None
        _assert_focus_on_distance(dialog, qapp, 'after 13 -> 26 -> 13 px')
        _assert_on_screen(dialog)
        _assert_no_note_crop_or_intersections(dialog)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('placement', PLACEMENTS)
@pytest.mark.parametrize('font_spec', ON_SCREEN_SPECS)
@pytest.mark.parametrize('family', FAMILIES)
def test_a_live_grow_keeps_the_button_box_on_the_screen(
        window, qapp, font_spec, placement, family):
    _chrome(qapp, '13px', family=family)
    dialog = _open(window, qapp)
    try:
        if placement == 'bottom_right':
            _place_bottom_right(dialog)
            qapp.processEvents()
        opened_frame = dialog.frameGeometry()
        _chrome(qapp, font_spec, family=family)
        _assert_live_grow_clamped(dialog, opened_frame)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('dpi', DPIS)
@pytest.mark.parametrize('placement', PLACEMENTS)
@pytest.mark.parametrize('font_spec', ON_SCREEN_SPECS)
@pytest.mark.parametrize('family', FAMILIES)
def test_a_live_grow_keeps_buttons_on_screen_at_dpi(
        window, qapp, dpi, font_spec, placement, family, request):
    if _process_dpi() != dpi:
        _relaunch_at_dpi(dpi, request.node.nodeid)
        return
    _chrome(qapp, '13px', family=family)
    dialog = _open(window, qapp)
    try:
        if placement == 'bottom_right':
            _place_bottom_right(dialog)
            qapp.processEvents()
        opened_frame = dialog.frameGeometry()
        _chrome(qapp, font_spec, family=family)
        _assert_live_grow_clamped(dialog, opened_frame)
        _chrome(qapp, '13px', family=family)
        live_size = dialog.size()
        live_sha = _grab_sha16(dialog)
        fresh = _open(window, qapp)
        try:
            assert live_size == fresh.size(), (
                f'after 13 -> {font_spec} -> 13 px at DPI {dpi} Move Face is '
                f'{live_size.width()}x{live_size.height()}; a fresh 13 px open is '
                f'{fresh.width()}x{fresh.height()}')
            assert live_sha == _grab_sha16(fresh), (
                f'after 13 -> {font_spec} -> 13 px at DPI {dpi} Move Face '
                f'grab does not match a fresh 13 px open')
        finally:
            _close(fresh, qapp)
        assert getattr(dialog, '_body_scroll', None) is None
        # A fresh 13 px open is 520x673; at DPI 120 / 144 that frame is
        # taller than the offscreen screen. Matching it is the pin;
        # capping it would differ from main.
        if _natural_fits(dialog, live_size):
            _assert_on_screen(dialog)
            _assert_no_note_crop_or_intersections(dialog)
    finally:
        _close(dialog, qapp)



def _tab_next(dialog, qapp):
    """Tab from the focused body field, including an empty Faces list."""
    fw = qapp.focusWidget()
    if fw is None and dialog._faces.hasFocus():
        fw = dialog._faces
    QTest.keyClick(fw or dialog, Qt.Key.Key_Tab)
    _settle(qapp)


def _grow_to_scroller_at_dpi_144(window, qapp, request):
    """Open at 13 px, live-grow to 26 px at DPI 144, return the dialog."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return None
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    dialog._distance.setText('2.25')
    dialog._distance.setFocus()
    dialog._distance.selectAll()
    qapp.processEvents()
    assert dialog._distance.selectedText() == '2.25'
    _chrome(qapp, '26px')
    scroll = getattr(dialog, '_body_scroll', None)
    assert scroll is not None, (
        'live 13 px -> 26 px at DPI 144 must wrap a body scroller')
    return dialog, scroll


def test_tab_after_a_live_grow_scrolls_the_move_radio_into_view(
        window, qapp, request):
    """#4161 F6: at DPI 144 after 13→26, Tab to Move is inside the viewport."""
    grown = _grow_to_scroller_at_dpi_144(window, qapp, request)
    if grown is None:
        return
    dialog, scroll = grown
    try:
        for _ in range(24):
            if dialog._mode_move.hasFocus():
                break
            target = qapp.focusWidget() or dialog
            QTest.keyClick(target, Qt.Key.Key_Tab)
            qapp.processEvents()
        assert dialog._mode_move.hasFocus(), (
            'Tab did not reach the Move radio; focus is %r' % (
                qapp.focusWidget().objectName() if qapp.focusWidget() else None,))
        assert _in_scroll_viewport(dialog._mode_move, scroll), (
            _rect_in(dialog._mode_move, scroll.viewport()),
            scroll.viewport().rect())
    finally:
        _close(dialog, qapp)


def test_a_live_grow_keeps_distance_select_all(window, qapp, request):
    """#4161 NIT: selectAll on Distance survives the wrap."""
    grown = _grow_to_scroller_at_dpi_144(window, qapp, request)
    if grown is None:
        return
    dialog, scroll = grown
    try:
        assert dialog._distance.selectedText() == '2.25', (
            'Distance lost its selectAll highlight across the wrap')
    finally:
        _close(dialog, qapp)


def test_a_faces_first_live_grow_keeps_the_faces_list_in_view(
        window, qapp, request):
    """#4165 FU: faces-first 13→26 at DPI 144 keeps the Faces list in view."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        dialog._faces.setFocus()
        _settle(qapp)
        assert dialog._faces.hasFocus(), (
            'Faces list did not take focus before the live grow')
        _chrome(qapp, '26px')
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, (
            'live 13 px -> 26 px at DPI 144 must wrap a body scroller')
        mapped = _rect_in(dialog._faces, scroll.viewport())
        assert scroll.viewport().rect().contains(mapped), (
            'after a faces-first 13 px -> 26 px wrap at DPI 144 the Faces '
            'list maps to %s in a %s viewport' % (
                mapped.getRect(), scroll.viewport().rect().getRect()))
    finally:
        _close(dialog, qapp)


def test_tab_onto_distance_is_not_clipped_after_a_live_grow(
        window, qapp, request):
    """#4165 FU: at DPI 144 / 26 px, Tab onto Distance stays in the viewport."""
    grown = _grow_to_scroller_at_dpi_144(window, qapp, request)
    if grown is None:
        return
    dialog, scroll = grown
    try:
        scroll.verticalScrollBar().setValue(0)
        dialog._mode_move.setFocus()
        _settle(qapp)
        for _ in range(8):
            if dialog._distance.hasFocus():
                break
            _tab_next(dialog, qapp)
        assert dialog._distance.hasFocus(), (
            'Tab from Move did not reach Distance; focus is %r' % (
                qapp.focusWidget().objectName() if qapp.focusWidget() else None,))
        mapped = _rect_in(dialog._distance, scroll.viewport())
        assert scroll.viewport().rect().contains(mapped), (
            'after Tab onto Distance the field maps to %s in a %s viewport '
            '(clipped %s px past the bottom)' % (
                mapped.getRect(),
                scroll.viewport().rect().getRect(),
                mapped.y() + mapped.height() - scroll.viewport().height()))
        m_bot = scroll.viewport().height() - (mapped.y() + mapped.height())
        assert m_bot >= 1, (
            'after Tab onto Distance the field is flush with the viewport '
            'bottom (margin %s px); the full-rect correction keeps a margin'
            % m_bot)
    finally:
        _close(dialog, qapp)


def test_the_focus_scroll_filter_is_removed_on_unwrap(window, qapp, request):
    """#4165 FU: the FocusIn filter is dropped from descendants on unwrap."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        dialog._distance.setFocus()
        _settle(qapp)
        _chrome(qapp, '26px')
        assert getattr(dialog, '_body_scroll', None) is not None, (
            'live 13 px -> 26 px at DPI 144 must wrap a body scroller')
        _chrome(qapp, '13px')
        assert getattr(dialog, '_body_scroll', None) is None, (
            '13 px -> 26 px -> 13 px must unwrap the body scroller')
        calls = []
        real = type(dialog).eventFilter

        def spy(self, obj, event):
            if event.type() == QEvent.Type.FocusIn:
                calls.append(
                    obj.objectName() if hasattr(obj, 'objectName')
                    else type(obj).__name__)
            return real(self, obj, event)

        dialog.eventFilter = spy.__get__(dialog, type(dialog))
        dialog._mode_move.setFocus()
        _settle(qapp)
        dialog._distance.setFocus()
        _settle(qapp)
        assert calls == [], (
            'FocusIn filter still attached after unwrap: %r' % (calls,))
    finally:
        _close(dialog, qapp)


def test_a_live_grow_keeps_an_already_focused_move_radio_in_view(
        window, qapp, request):
    """#4165 FU: 13→14 pt at DPI 144 keeps an already-focused Move radio in view."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        dialog._mode_move.setFocus()
        _settle(qapp)
        assert dialog._mode_move.hasFocus(), (
            'Move radio did not take focus before the live grow')
        _chrome(qapp, '14pt')
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, (
            'live 13 px -> 14 pt at DPI 144 must wrap a body scroller')
        assert dialog._mode_move.hasFocus(), (
            'Move radio lost focus across the 13 px -> 14 pt grow')
        mapped = _rect_in(dialog._mode_move, scroll.viewport())
        assert scroll.viewport().rect().contains(mapped), (
            'after 13 px -> 14 pt at DPI 144 with Move already focused, '
            'the radio maps to %s in a %s viewport' % (
                mapped.getRect(), scroll.viewport().rect().getRect()))
        assert not dialog._mode_move.visibleRegion().isEmpty(), (
            'Move radio visibleRegion is empty after the 13 px -> 14 pt grow')
    finally:
        _close(dialog, qapp)


ROTATE_ORDERS = ('rotate_first', 'grow_then_rotate', 'rotate_move_rotate')


@pytest.mark.parametrize('order', ROTATE_ORDERS)
@pytest.mark.parametrize('font_spec', ON_SCREEN_SPECS)
def test_a_rotate_body_is_no_wider_than_its_viewport(
        window, qapp, request, font_spec, order):
    """#4167 UXC1: Rotate after a live grow at DPI 144 has no hidden right edge.

    The horizontal bar is AlwaysOff. Before, the 'World axis through a
    point' row made the body 10 px wider than the viewport, so the Name
    field's right edge (and, on main, every label's first letters) was
    cut off with no way to scroll to it.
    """
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        if order != 'grow_then_rotate':
            dialog._mode_rotate.setChecked(True)
            _settle(qapp)
        _chrome(qapp, font_spec)
        if order == 'rotate_move_rotate':
            dialog._mode_move.setChecked(True)
            _settle(qapp)
        if order != 'rotate_first':
            dialog._mode_rotate.setChecked(True)
            _settle(qapp)
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, (
            'live 13 px -> %s at DPI 144 must wrap a body scroller' % font_spec)
        viewport = scroll.viewport()
        body = dialog._body
        assert scroll.horizontalScrollBar().maximum() == 0, (
            'Rotate body %s px (minimum %s) in a %s px viewport: the right '
            '%s px are hidden behind an AlwaysOff horizontal bar' % (
                body.width(), body.minimumSizeHint().width(),
                viewport.width(), scroll.horizontalScrollBar().maximum()))
        assert body.minimumSizeHint().width() <= viewport.width()
        for name in ('_axis_edge', '_axis_world', '_edge', '_origin_z',
                     '_angle', '_name'):
            widget = getattr(dialog, name)
            if not widget.isVisible():
                continue
            mapped = _rect_in(widget, viewport)
            assert mapped.x() >= 0 and (
                mapped.x() + mapped.width() <= viewport.width()), (
                '%s maps to %s in a %s viewport' % (
                    name, mapped.getRect(), viewport.rect().getRect()))
        dialog._name.setFocus()
        _settle(qapp)
        assert scroll.horizontalScrollBar().value() == 0
    finally:
        _close(dialog, qapp)


def test_unwrap_puts_the_rotate_rows_back(window, qapp, request):
    """#4167 UXC1: 13 → 26 → 13 px in Rotate restores the open row layout."""
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)

    def side_by_side():
        edge, world = dialog._axis_edge, dialog._axis_world
        return (world.geometry().top() == edge.geometry().top()
                and world.geometry().left() > edge.geometry().left())

    try:
        dialog._mode_rotate.setChecked(True)
        _settle(qapp)
        assert side_by_side()
        origin = dialog._origin_z.parentWidget()
        opened = origin.geometry().left()
        assert opened > 0, 'the Origin fields open beside their label'
        _chrome(qapp, '26px')
        assert getattr(dialog, '_body_scroll', None) is not None
        assert not side_by_side(), (
            'the wrapped 26 px Rotate body keeps the axis radios side by side '
            '(%s and %s)' % (dialog._axis_edge.geometry().getRect(),
                             dialog._axis_world.geometry().getRect()))
        _chrome(qapp, '13px')
        assert getattr(dialog, '_body_scroll', None) is None, (
            '13 px -> 26 px -> 13 px must unwrap the body scroller')
        _settle(qapp)
        assert side_by_side(), 'unwrap left the axis radios stacked'
        assert origin.geometry().left() == opened, (
            'unwrap left the Origin fields under their label')
    finally:
        _close(dialog, qapp)


def test_a_stale_size_hint_does_not_hold_the_768_cap_on_shrink_back(
        window, qapp):
    """#4167 QA2 MEDIUM: shrink-back must not keep a stale 26 px sizeHint.

    Hardware att2 landed a live 13→26→13 dialog at the 768 px
    `_fit_caption` cap because `sizeHint` still reported the 26 px
    height. The later shrink-to-hint only shrinks when height > hint,
    so a stale hint above the cap leaves the dialog at 768. This pin
    forces that event order (the instance `sizeHint` keeps returning
    the 26 px height) rather than relying on timing luck, 20 times.
    """
    fresh = _fresh_size(window, qapp, '13px')
    for i in range(20):
        _chrome(qapp, '13px')
        dialog = _open(window, qapp)
        try:
            _chrome(qapp, '26px')
            stale_h = int(QDialog.sizeHint(dialog).height())
            if stale_h <= 768:
                pytest.skip(
                    f'26 px sizeHint {stale_h} px is not above the 768 px '
                    '_fit_caption cap on this screen / DPI')

            def stale_size_hint(_stale_h=stale_h, _dialog=dialog):
                real = QDialog.sizeHint(_dialog)
                if real.height() < _stale_h:
                    return QSize(real.width(), _stale_h)
                return real

            dialog.sizeHint = stale_size_hint
            _chrome(qapp, '13px')
            assert dialog.height() != 768, (
                f'iteration {i + 1}/20: a stale sizeHint of {stale_h} px held '
                f'the 768 px cap; a fresh 13 px open is '
                f'{fresh.width()}x{fresh.height()}')
            # Box typography: the layout hint equals a fresh open (673)
            # even with this hook, so the size must match. Under DejaVu
            # the hook inflates the layout hint (725 vs a fresh 643 at
            # DPI 96); the unforced round-trip pin already requires an
            # exact DejaVu match. Never undershoot a fresh open, and
            # never stay at the cap.
            if dialog.size() != fresh:
                assert dialog.width() == fresh.width()
                assert fresh.height() <= dialog.height() < 768, (
                    f'iteration {i + 1}/20: after a forced stale sizeHint '
                    f'shrink-back Move Face is {dialog.width()}x{dialog.height()}; '
                    f'a fresh 13 px open is {fresh.width()}x{fresh.height()}')
            assert getattr(dialog, '_body_scroll', None) is None
            _assert_on_screen(dialog)
            _assert_no_note_crop_or_intersections(dialog)
        finally:
            try:
                del dialog.sizeHint
            except Exception:
                pass
            _close(dialog, qapp)


def test_rotate_wraps_long_rows_when_stack_is_not_enough(window, qapp):
    """#4177 FU-2: WrapLongRows is taken under official typography when stack is not enough.

    The official width pins at DPI 144 leave Fw3 (never wrap) green on
    box fonts because stacking alone already fits. This pin shrinks the
    viewport below the stacked width so the wrap step is required, then
    asserts the wrap policy was applied.
    """
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _chrome(qapp, '26px')
        if getattr(dialog, '_body_scroll', None) is None:
            pytest.skip(
                'this typography / screen does not wrap a body scroller '
                'at 26 px; the wrap pin runs where a live grow already scrolls')
        dialog._mode_rotate.setChecked(True)
        _settle(qapp)
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, 'Rotate after a live 26 px grow kept a scroller'
        row, form, body = dialog._axis_row, dialog._rotate_form, dialog._body

        def stack_only_width():
            row.setDirection(QBoxLayout.Direction.TopToBottom)
            form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.DontWrapRows)
            body.layout().activate()
            _settle(qapp)
            return (int(body.minimumSizeHint().width()),
                    int(scroll.viewport().width()))

        stacked, viewport = stack_only_width()
        if viewport >= stacked:
            # 520 px is the usual design width; drop the minimum so the
            # viewport can go below the stacked row width.
            chrome_w = max(0, int(dialog.width()) - viewport)
            target = max(200, stacked - 24 + chrome_w)
            dialog.setMinimumWidth(0)
            dialog.setMaximumWidth(target)
            dialog.resize(target, dialog.height())
            _settle(qapp)
            stacked, viewport = stack_only_width()
        assert viewport < stacked, (
            'need a viewport narrower than the stacked Rotate rows '
            f'(viewport {viewport}, stacked {stacked}, width {dialog.width()})')
        dialog._fit_body_width()
        _settle(qapp)
        scroll = dialog._body_scroll
        body = dialog._body
        form = dialog._rotate_form
        # Wrap cannot shrink below the stacked radio floor, so this pin
        # checks the wrap policy (QA2: assert WrapLongRows when stack
        # alone is not enough) rather than hbar == 0.
        assert form.rowWrapPolicy() == QFormLayout.RowWrapPolicy.WrapLongRows, (
            'stack alone is not enough but WrapLongRows was not applied '
            f'(viewport {scroll.viewport().width()}, '
            f'body minimum {body.minimumSizeHint().width()})')
    finally:
        _close(dialog, qapp)


def test_a_live_grow_then_rotate_keeps_name_and_note_in_view(window, qapp):
    """#4183 N1: after a live 13→26, Move→Rotate keeps Name and the note in view.

    Before, Name sat 4 px past the viewport bottom and the note
    overlapped the button box. The clip is a vertical layout issue;
    hbar == 0 and body-vs-viewport width can still hold.
    """
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        _chrome(qapp, '26px')
        dialog._mode_rotate.setChecked(True)
        _settle(qapp)
        scroll = getattr(dialog, '_body_scroll', None)
        if scroll is not None:
            viewport = scroll.viewport()
            mapped = _rect_in(dialog._name, viewport)
            assert viewport.rect().contains(mapped), (
                'after a live 13 px -> 26 px Move→Rotate, Name maps to %s '
                'in a %s viewport' % (mapped.getRect(), viewport.rect().getRect()))
            nmap = _rect_in(dialog._note, viewport)
            assert viewport.rect().contains(nmap), (
                'after a live 13 px -> 26 px Move→Rotate, the note maps to %s '
                'in a %s viewport' % (nmap.getRect(), viewport.rect().getRect()))
        else:
            # DejaVu at DPI 96 does not wrap a body scroller at 26 px
            # (same typography gate as test_rotate_wraps_long_rows_...).
            # Name and the note must still sit fully in the dialog.
            name_d = _rect_in(dialog._name, dialog)
            note_in = _rect_in(dialog._note, dialog)
            assert dialog.rect().contains(name_d), (
                'after a live 13 px -> 26 px Move→Rotate, Name maps to %s '
                'in a %s dialog' % (name_d.getRect(), dialog.rect().getRect()))
            assert dialog.rect().contains(note_in), (
                'after a live 13 px -> 26 px Move→Rotate, the note maps to %s '
                'in a %s dialog' % (note_in.getRect(), dialog.rect().getRect()))
        buttons = dialog.findChild(QDialogButtonBox)
        assert buttons is not None
        note_d = _rect_in(dialog._note, dialog)
        btn_d = _rect_in(buttons, dialog)
        assert not note_d.intersects(btn_d), (
            'after a live 13 px -> 26 px Move→Rotate, the note %s '
            'overlaps the button box %s' % (
                note_d.getRect(), btn_d.getRect()))
    finally:
        _close(dialog, qapp)


def test_a_faces_focused_mode_switch_keeps_the_faces_list_in_view(
        window, qapp, request):
    """#4187 F1: Faces-focused Move→Rotate after a live grow keeps Faces in view.

    At DPI 144 (533×533 available) the tail-row ensure used to scroll
    to Name / the note on the switch (vbar 373→488) and map Faces at
    y=-113 in a 490×460 viewport. Main keeps Faces visible. Process
    the delay-0 timer so both passes have run.
    """
    if _process_dpi() != 144:
        _relaunch_at_dpi(144, request.node.nodeid)
        return
    _chrome(qapp, '13px')
    dialog = _open(window, qapp)
    try:
        dialog._faces.setFocus()
        _settle(qapp)
        assert dialog._faces.hasFocus(), (
            'Faces list did not take focus before the live grow')
        _chrome(qapp, '26px')
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, (
            'live 13 px -> 26 px at DPI 144 must wrap a body scroller')
        assert dialog._faces.hasFocus(), (
            'Faces list lost focus across the 13 px -> 26 px grow')
        dialog._mode_rotate.setChecked(True)
        _settle(qapp)
        timer = getattr(dialog, '_tail_rows_timer', None)
        for _ in range(10):
            if timer is None or not timer.isActive():
                break
            qapp.processEvents()
        scroll = getattr(dialog, '_body_scroll', None)
        assert scroll is not None, (
            'Move→Rotate after a live 26 px grow kept a body scroller')
        viewport = scroll.viewport()
        focused = dialog._faces if dialog._faces.hasFocus() else qapp.focusWidget()
        assert focused is not None, (
            'no focused widget after Faces-focused Move→Rotate')
        mapped = _rect_in(focused, viewport)
        assert viewport.rect().contains(mapped), (
            'after a Faces-focused 13 px -> 26 px Move→Rotate at DPI 144 '
            'the focused widget maps to %s in a %s viewport' % (
                mapped.getRect(), viewport.rect().getRect()))
    finally:
        _close(dialog, qapp)
