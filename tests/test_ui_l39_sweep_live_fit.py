"""
tests/test_ui_l39_sweep_live_fit.py
===================================
Place Sweep: a live font change fits the frame exactly like a fresh open
(l39_446, the #4458 UI MED and LOWs).

QScrollArea keeps the first hint it read from its body. A Place Sweep
opened at 13 px and re-zoomed to 26 px kept its 13 px width (447 wide on a
533 screen), while a fresh 26 px open read the side-by-side hint after the
rows had wrapped and filled the screen (529 wide around a 322-wide body);
on an 800 screen that stale side-by-side hint also wrapped rows that fit.
The frame now reads its body's hint each fit, both ways, and leaves room
for the vertical scroll bar when the height is cut, so a wrapped body
never scrolls sideways.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QBoxLayout, QComboBox, QFormLayout, QScrollArea,
)

from kenforma.ui.sweep_dialog import SweepPlaceDialog  # noqa: E402


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _flush_deferred_delete():
    """Delete this test's deleteLater() dialogs before the next test.

    ``_close`` queues ``deleteLater`` and ``processEvents`` never runs
    ``DeferredDelete``, so every Place Sweep dialog stayed a hidden
    zombie in ``QApplication.allWidgets()`` (~7.5k widgets by file
    end). The next file's app-wide ``setStyleSheet`` walked them and
    segfaulted the xdist worker (#4469 crash class; same fix as
    test_ui_l39_sweep_autoscale.py).

    The #4591 QA2 MED pin: after the flush no Place Sweep frame this
    test opened may still be alive, so dropping the flush fails here.
    """
    before = _live_place_frames()
    yield
    from PyQt6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    leftover = [w for w in _live_place_frames()
                if not any(w is old for old in before)]
    assert leftover == [], f'{len(leftover)} Place Sweep frame(s) still alive'


def _live_place_frames():
    """Live Place Sweep frames (deleted C++ objects are skipped)."""
    from kenforma.ui.sweep_dialog import _PlaceFrame
    return [w for w in QApplication.allWidgets()
            if isinstance(w, _PlaceFrame)]


@pytest.fixture
def screen_side(qapp, monkeypatch):
    side = {'v': 533}
    monkeypatch.setattr(
        QScreen, 'availableGeometry',
        lambda self: QRect(0, 0, side['v'], side['v']))
    font = qapp.font()
    # A leftover app QSS (QWidget { font-size: 13px }) would pin 13 px.
    sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    yield side
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.processEvents()


def _set_px(qapp, px):
    font = QApplication.font()
    font.setPixelSize(px)
    qapp.setFont(font)
    # The refit runs on a zero timer; the scroll bars settle one pass later.
    for _ in range(4):
        qapp.processEvents()


def _open(qapp, kind):
    form = SweepPlaceDialog(None, unit='meter', sketches=('a', 'p'))
    dialog = form._build()
    form._widgets['path_' + kind].setChecked(True)
    dialog.show()
    qapp.processEvents()
    qapp.processEvents()
    return form, dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _scroll(dialog):
    return dialog.findChild(QScrollArea, 'sweepPlaceScroll')


def _wrapped(dialog):
    body = _scroll(dialog).widget()
    policies = {f.rowWrapPolicy() for f in body.findChildren(QFormLayout)}
    assert len(policies) == 1, policies
    wrap = policies.pop() == QFormLayout.RowWrapPolicy.WrapAllRows
    row = body.findChild(QBoxLayout, 'sweepPathRow')
    assert wrap == (row.direction() == QBoxLayout.Direction.TopToBottom)
    return wrap


def _state(dialog):
    scroll = _scroll(dialog)
    return (_wrapped(dialog), dialog.size(),
            scroll.horizontalScrollBar().isVisible())


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', ['helix', 'poly'])
@pytest.mark.parametrize('side', [533, 640, 800, 1200])
def test_live_13_to_26_matches_a_fresh_26_open(screen_side, qapp, kind,
                                               side):
    screen_side['v'] = side
    _set_px(qapp, 26)
    form, fresh = _open(qapp, kind)
    want = _state(fresh)
    _close(fresh, qapp)
    _set_px(qapp, 13)
    form, live = _open(qapp, kind)
    try:
        _set_px(qapp, 26)
        assert _state(live) == want, (side, kind, _state(live), want)
    finally:
        _close(live, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', ['helix', 'poly'])
@pytest.mark.parametrize('side', [533, 640])
def test_wrapped_26px_is_sized_to_its_rows_not_the_screen(
        screen_side, qapp, kind, side):
    # Wrapped, the frame is its rows' width plus the vertical bar, and the
    # body never scrolls sideways (fresh and live).
    screen_side['v'] = side
    _set_px(qapp, 26)
    form, dialog = _open(qapp, kind)
    try:
        assert _wrapped(dialog)
        scroll = _scroll(dialog)
        body = scroll.widget()
        assert scroll.verticalScrollBar().isVisible()
        assert not scroll.horizontalScrollBar().isVisible()
        assert body.width() >= body.minimumSizeHint().width()
        assert scroll.viewport().width() >= body.sizeHint().width()
        assert dialog.width() < side - 20, (dialog.width(), side)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', ['helix', 'poly'])
@pytest.mark.parametrize('side', [533, 640, 800, 1200])
def test_rows_wrap_only_when_side_by_side_does_not_fit(
        screen_side, qapp, kind, side):
    # The decision reads the side-by-side hint now, not a cached one: on
    # an 800 screen 26 px stays side by side when its rows fit.
    screen_side['v'] = side
    _set_px(qapp, 26)
    form, dialog = _open(qapp, kind)
    try:
        wrapped = _wrapped(dialog)
        dialog._set_row_wrap(False)
        dialog.layout().activate()
        hint = dialog.sizeHint()
        scroll = _scroll(dialog)
        need_w = hint.width()
        if hint.height() > side:
            need_w += scroll.verticalScrollBar().sizeHint().width()
        assert wrapped == (need_w > side), (side, kind, need_w, wrapped)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', ['helix', 'poly'])
def test_the_frame_chrome_counts_in_the_wrap_decision(screen_side, qapp,
                                                       kind):
    # A screen exactly as wide as the side-by-side frame (chrome included)
    # keeps the rows side by side; two pixels less wraps them.
    screen_side['v'] = 1200
    _set_px(qapp, 26)
    form, dialog = _open(qapp, kind)
    try:
        assert not _wrapped(dialog)
        full = dialog.frameGeometry()
        chrome = full.width() - dialog.width()
        assert chrome >= 0
        need = full.width()
        assert full.height() < need - 2, full
    finally:
        _close(dialog, qapp)
    for side, wrap in ((need, False), (need - 2, True)):
        screen_side['v'] = side
        form, dialog = _open(qapp, kind)
        try:
            assert _wrapped(dialog) is wrap, (side, need, chrome)
        finally:
            _close(dialog, qapp)


def _fresh(qapp, kind, px):
    _set_px(qapp, px)
    form, dialog = _open(qapp, kind)
    try:
        return _state(dialog), dialog.frameGeometry().size()
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('side', [533, 1200])
@pytest.mark.parametrize('kind', ['helix', 'poly', 'sketch'])
def test_live_26_to_13_shrinks_the_height_like_a_fresh_13_open(
        screen_side, qapp, kind, side):
    # #4464 LOW: the body's hint is read both ways, so a 26 -> 13 px
    # re-zoom gives back the height too (a max(0) on the height delta
    # kept the 26 px height).
    screen_side['v'] = side
    fresh = _fresh(qapp, kind, 13)
    _set_px(qapp, 26)
    form, dialog = _open(qapp, kind)
    try:
        tall = dialog.size()
        _set_px(qapp, 13)
        assert (_state(dialog), dialog.frameGeometry().size()) == fresh, (
            side, kind, tall)
        assert dialog.height() < tall.height(), (tall, dialog.size())
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', ['helix', 'poly'])
def test_the_frame_chrome_counts_in_the_height_cut(screen_side, qapp,
                                                    monkeypatch, kind):
    # #4464 LOW: a screen exactly as tall as the frame (chrome included)
    # shows the whole body; two pixels less cuts the height, so the frame
    # keeps room for the vertical bar and never scrolls sideways.
    screen_side['v'] = 1600
    _set_px(qapp, 13)
    form, dialog = _open(qapp, kind)
    try:
        assert not _wrapped(dialog)
        full = dialog.frameGeometry().size()
        client = dialog.size()
        chrome_h = full.height() - client.height()
    finally:
        _close(dialog, qapp)
    for tall, cut in ((full.height(), False), (full.height() - 2, True)):
        monkeypatch.setattr(
            QScreen, 'availableGeometry',
            lambda self, h=tall: QRect(0, 0, 1600, h))
        form, dialog = _open(qapp, kind)
        try:
            bar = _scroll(dialog).verticalScrollBar()
            got = dialog.frameGeometry()
            assert got.height() <= tall, (tall, got, chrome_h)
            # A 2 px cut may fit in the body's slack (the poly page), so
            # the bar need not show; the frame still keeps its room.
            if not cut:
                assert not bar.isVisible(), (tall, full, chrome_h)
            assert not _scroll(dialog).horizontalScrollBar().isVisible()
            want_w = client.width() + (bar.sizeHint().width() if cut else 0)
            assert dialog.width() == want_w, (tall, dialog.size(), client)
        finally:
            _close(dialog, qapp)


def _combo_floors(dialog):
    return [c.minimumSizeHint() for c in
            _scroll(dialog).widget().findChildren(QComboBox)]


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('side', [640, 1200])
@pytest.mark.parametrize('kind', ['helix', 'poly', 'sketch'])
def test_live_26_to_20_matches_13_to_20_and_a_fresh_20_open(
        screen_side, qapp, kind, side):
    # #4464 LOW: QComboBox keeps its 26 px minimumSizeHint through a font
    # change; before the fix a 26 -> 20 px re-zoom at 1200 was 621x661
    # against 621x637 for 13 -> 20 and a fresh 20 px open.
    screen_side['v'] = side
    want = _fresh(qapp, kind, 20)
    got = {}
    for start in (13, 26):
        _set_px(qapp, start)
        form, dialog = _open(qapp, kind)
        try:
            _set_px(qapp, 20)
            got[start] = (_state(dialog), dialog.frameGeometry().size())
        finally:
            _close(dialog, qapp)
    assert got[13] == want, (side, kind, got, want)
    assert got[26] == want, (side, kind, got, want)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('kind', ['helix', 'poly', 'sketch'])
def test_a_re_zoom_gives_the_combos_a_fresh_floor(screen_side, qapp, kind):
    # #4464 LOW: before the fix the four combos kept 43/43/162/281 wide
    # floors at 13 px after a 26 px open (fresh 13 px: 37/37/96/156), so
    # a 26 -> 13 px re-zoom at 1200 stayed 447x547 (fresh 438x493).
    screen_side['v'] = 1200
    _set_px(qapp, 13)
    form, dialog = _open(qapp, kind)
    try:
        fresh = _combo_floors(dialog)
    finally:
        _close(dialog, qapp)
    _set_px(qapp, 26)
    form, dialog = _open(qapp, kind)
    try:
        big = _combo_floors(dialog)
        _set_px(qapp, 13)
        assert _combo_floors(dialog) == fresh, (kind, big, fresh)
        assert big != fresh
    finally:
        _close(dialog, qapp)
