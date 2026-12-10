"""
tests/test_ui_l39_sweep_chrome_stub.py
======================================
Place Sweep counts the window frame in its fit on every platform (the
#4464 QA2 LOW and the l39_451 chrome mutants).

``_fitted_hint`` takes the screen less the frame chrome. Offscreen the
frame is a few pixels wide, and under xcb (xvfb, no window manager) it is
0, so there nothing told ``chrome_w = 0`` or ``chrome_h = 0`` from the real
code. A frameGeometry stub adds a 20 px border on each side, so the pins
below hold the same on every platform: a screen exactly as wide as the
rows plus the chrome keeps them side by side and one pixel less wraps
them; a screen exactly as tall as the body plus the chrome leaves the
width alone and one pixel less makes room for the vertical scroll bar.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
pytest.importorskip('PyQt6')

from PyQt6.QtCore import QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import (  # noqa: E402
    QApplication, QFormLayout, QScrollArea,
)

from kenforma.ui.sweep_dialog import SweepPlaceDialog  # noqa: E402

BORDER = 20  # stub chrome on each side
BIG = 4000


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _flush_deferred_delete():
    """Delete this test's deleteLater() dialogs before the next test.

    ``_close`` queues ``deleteLater`` and ``processEvents`` never runs
    ``DeferredDelete``, so each Place Sweep frame stayed a hidden zombie
    (816 live widgets at file end under xcb; #4591 QA2 LOW, same fix as
    test_ui_l39_sweep_live_fit.py). After the flush no frame this test
    opened may still be alive.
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
def screen(qapp, monkeypatch):
    size = {'w': BIG, 'h': BIG}
    monkeypatch.setattr(
        QScreen, 'availableGeometry',
        lambda self: QRect(0, 0, size['w'], size['h']))
    font = qapp.font()
    sheet = qapp.styleSheet()
    qapp.setStyleSheet('')
    yield size
    qapp.setStyleSheet(sheet)
    qapp.setFont(font)
    qapp.processEvents()


def _set_px(qapp, px):
    font = QApplication.font()
    font.setPixelSize(px)
    qapp.setFont(font)
    for _ in range(4):
        qapp.processEvents()


def _open(qapp, kind):
    form = SweepPlaceDialog(None, unit='meter', sketches=('a', 'p'))
    dialog = form._build()
    form._widgets['path_' + kind].setChecked(True)
    dialog.show()
    qapp.processEvents()
    qapp.processEvents()
    dialog.frameGeometry = lambda: dialog.geometry().adjusted(
        -BORDER, -BORDER, BORDER, BORDER)
    assert dialog.frameGeometry().width() == dialog.width() + 2 * BORDER
    assert dialog.frameGeometry().height() == dialog.height() + 2 * BORDER
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    qapp.processEvents()


def _wrapped(dialog):
    body = dialog.findChild(QScrollArea, 'sweepPlaceScroll').widget()
    policies = {f.rowWrapPolicy() for f in body.findChildren(QFormLayout)}
    assert len(policies) == 1, policies
    return policies.pop() == QFormLayout.RowWrapPolicy.WrapAllRows


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('px', [13, 26])
@pytest.mark.parametrize('kind', ['helix', 'poly'])
def test_the_frame_width_counts_in_the_wrap_decision(screen, qapp, kind, px):
    _set_px(qapp, px)
    dialog = _open(qapp, kind)
    try:
        assert not _wrapped(dialog)
        need = dialog.sizeHint().width() + 2 * BORDER
        for side, wrap in ((need, False), (need - 1, True),
                           (need - 2 * BORDER, True), (need + 1, False)):
            screen['w'] = side
            dialog._wrap_rows_to_screen()
            assert _wrapped(dialog) is wrap, (kind, px, side, need)
    finally:
        _close(dialog, qapp)


@pytest.mark.xdist_group('app_chrome')
@pytest.mark.parametrize('px', [13, 26])
@pytest.mark.parametrize('kind', ['helix', 'poly'])
def test_the_frame_height_counts_before_the_scroll_bar(screen, qapp, kind,
                                                       px):
    _set_px(qapp, px)
    dialog = _open(qapp, kind)
    try:
        hint = dialog.sizeHint()
        bar = dialog.findChild(QScrollArea, 'sweepPlaceScroll') \
            .verticalScrollBar().sizeHint().width()
        assert bar > 0
        need = hint.height() + 2 * BORDER
        for side, extra in ((need, 0), (need + 1, 0), (need - 1, bar),
                            (need - 2 * BORDER, bar)):
            screen['h'] = side
            fitted = dialog._fitted_hint(dialog.screen())
            assert fitted.width() == hint.width() + extra, (
                kind, px, side, need, fitted.width(), hint.width(), bar)
            assert fitted.height() == min(hint.height(), side - 2 * BORDER)
    finally:
        _close(dialog, qapp)
