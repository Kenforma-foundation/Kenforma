"""#4375 follow-ups: a bare screen change refits an open Clear dialog.

UXC on #4375 (r882_):
1. A bare availableGeometry change (533 -> 1000) with no font pass left a
   narrowed dialog at the 529 px screen fit; only the next live
   typography pass restored home. Now the screen change itself refits,
   the same as a fresh open on the new screen.
2. LOW: a user ``resize(800)`` on the 533 screen is remembered as
   ``_user_width`` 800 but was never re-applied when the screen grew.
   Now it comes back as ``min(800, cap)``.
The unnarrow stays capped by the current screen (UI mB/mG mutants).
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QCoreApplication, QEvent, QRect  # noqa: E402
from PyQt6.QtGui import QScreen  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    CONSUMERS, _apply_app_typography, _official_13px,
)

SHORT = 533
MID = 600
BIG = 1000
IDS = [name for name, _ in CONSUMERS]
LINEAR = dict(CONSUMERS)['Component Linear Pattern']


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def chrome(qapp):
    _official_13px(qapp)
    yield qapp
    _official_13px(qapp)


class _Avail:
    side = SHORT


@pytest.fixture
def avail(monkeypatch):
    state = _Avail()
    monkeypatch.setattr(QScreen, 'availableGeometry',
                        lambda self: QRect(0, 0, state.side, state.side))
    return state


def _settle(qapp, n=8):
    for _ in range(n):
        qapp.processEvents()


def _open(builder, qapp):
    dialog = builder()
    dialog.show()
    _settle(qapp)
    return dialog


def _close(dialog, qapp):
    dialog.close()
    dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    _settle(qapp)


def _uw(dialog):
    return int(getattr(dialog, '_user_width', 0) or 0)


def _grow(dialog, qapp, avail, side):
    avail.side = side
    dialog.screen().availableGeometryChanged.emit(QRect(0, 0, side, side))
    _settle(qapp, 10)


def _fresh_width(builder, qapp, avail, side, typography):
    avail.side = side
    if typography:
        _apply_app_typography(qapp, typography)
    else:
        _official_13px(qapp)
    _settle(qapp)
    fresh = _open(builder, qapp)
    width = fresh.width()
    _close(fresh, qapp)
    return width


@pytest.mark.parametrize('typography', [None, '26px'], ids=['13px', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_bare_screen_grow_matches_fresh(name, builder, typography, qapp,
                                        chrome, avail):
    fresh_w = _fresh_width(builder, qapp, avail, BIG, typography)
    _official_13px(qapp)
    _settle(qapp)
    avail.side = SHORT
    dialog = _open(builder, qapp)
    try:
        if typography:
            # Opened at 13 px on the short screen (the 529 fit), then a
            # live pass while still short; the grow comes later, bare.
            _apply_app_typography(qapp, typography)
            _settle(qapp, 10)
        assert dialog.frameGeometry().width() <= SHORT
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == fresh_w, (name, dialog.width(), fresh_w)
        assert QRect(0, 0, BIG, BIG).contains(dialog.frameGeometry())
        assert _uw(dialog) == 0, (name, _uw(dialog))
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('typography', [None, '26px'], ids=['13px', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_bare_screen_grow_stays_capped(name, builder, typography, qapp,
                                       chrome, avail):
    dialog = _open(builder, qapp)
    try:
        if typography:
            _apply_app_typography(qapp, typography)
            _settle(qapp, 10)
        _grow(dialog, qapp, avail, MID)
        assert dialog.frameGeometry().width() <= MID, (
            name, dialog.frameGeometry().getRect())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_screen_changed_signal_refits(name, builder, qapp, chrome, avail):
    fresh_w = _fresh_width(builder, qapp, avail, BIG, None)
    avail.side = SHORT
    dialog = _open(builder, qapp)
    try:
        avail.side = BIG
        handle = dialog.windowHandle()
        handle.screenChanged.emit(handle.screen())
        _settle(qapp, 10)
        assert dialog.width() == fresh_w, (name, dialog.width(), fresh_w)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('typography', [None, '26px'], ids=['13px', '26px'])
@pytest.mark.parametrize('side,want', [(BIG, 800), (700, None)],
                         ids=['big', 'mid'])
def test_user_800_comes_back_on_grow(side, want, typography, qapp, chrome,
                                     avail):
    dialog = _open(LINEAR, qapp)
    try:
        dialog.resize(800, dialog.height())
        _settle(qapp)
        assert _uw(dialog) == 800
        assert dialog.frameGeometry().width() <= SHORT
        avail.side = side
        if typography:
            _apply_app_typography(qapp, typography)
            _settle(qapp, 10)
        else:
            _grow(dialog, qapp, avail, side)
        if want is None:
            want = side - (dialog.frameGeometry().width() - dialog.width())
        assert dialog.width() == want, (dialog.width(), want)
        assert dialog.frameGeometry().width() <= side
        assert _uw(dialog) == 800
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_roomy_screen_change_is_a_no_op(name, builder, qapp, chrome, avail):
    avail.side = BIG
    dialog = _open(builder, qapp)
    try:
        before = dialog.size()
        _grow(dialog, qapp, avail, BIG)
        assert dialog.size() == before, (name, dialog.size(), before)
        assert _uw(dialog) == 0
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('typography', [None, '26px'], ids=['13px', '26px'])
def test_user_800_comes_back_in_two_steps(typography, qapp, chrome, avail):
    # 533 -> 700 -> 1000: the capped step must not forget the 800.
    dialog = _open(LINEAR, qapp)
    try:
        dialog.resize(800, dialog.height())
        _settle(qapp)
        if typography:
            _apply_app_typography(qapp, typography)
            _settle(qapp, 10)
        _grow(dialog, qapp, avail, 700)
        assert dialog.frameGeometry().width() <= 700
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == 800, dialog.width()
        assert _uw(dialog) == 800
    finally:
        _close(dialog, qapp)
