"""#4371 MED pair: the short-screen fit is not a user width.

UI r879_ / UXC on #4371 (MEDIUM x2):
1. ``_fit_frame_on_screen_body`` resized through ``resize()`` while
   ``_fitting_frame`` was not an internal resize, so the 529 px fit was
   recorded as ``_user_width`` and overwrote a real user width
   (Linear resized to 300 read 529 after a 26 -> 13 hop).
2. When availableGeometry grows while a narrowed dialog is open
   (533 -> 1000), a live 13 -> 26 pass kept the 529 px fit instead of
   matching a fresh 26 px open on the bigger screen.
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
BIG = 1000
IDS = [name for name, _ in CONSUMERS]
LINEAR = dict(CONSUMERS)['Component Linear Pattern']


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def chrome(qapp):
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


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_short_open_records_no_user_width(name, builder, qapp, chrome, avail):
    _official_13px(qapp)
    dialog = _open(builder, qapp)
    try:
        assert dialog.frameGeometry().width() <= SHORT
        assert _uw(dialog) == 0, (name, _uw(dialog), dialog.width())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_short_round_trip_records_no_user_width(name, builder, qapp, chrome,
                                                avail):
    _official_13px(qapp)
    dialog = _open(builder, qapp)
    try:
        _apply_app_typography(qapp, '26px')
        _settle(qapp)
        _official_13px(qapp)
        _settle(qapp, 10)
        assert _uw(dialog) == 0, (name, _uw(dialog), dialog.width())
    finally:
        _close(dialog, qapp)


def test_user_width_survives_short_fit(qapp, chrome, avail):
    _official_13px(qapp)
    dialog = _open(LINEAR, qapp)
    try:
        dialog.resize(300, dialog.height())
        _settle(qapp)
        user = _uw(dialog)
        assert 0 < user < 529, user
        _apply_app_typography(qapp, '26px')
        _settle(qapp)
        _official_13px(qapp)
        _settle(qapp, 10)
        assert _uw(dialog) == user, (_uw(dialog), user)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_screen_grow_live_26_matches_fresh(name, builder, qapp, chrome, avail):
    avail.side = BIG
    _apply_app_typography(qapp, '26px')
    _settle(qapp)
    fresh = _open(builder, qapp)
    fresh_w = fresh.width()
    _close(fresh, qapp)
    _official_13px(qapp)
    _settle(qapp)
    avail.side = SHORT
    dialog = _open(builder, qapp)
    try:
        avail.side = BIG
        _apply_app_typography(qapp, '26px')
        _settle(qapp, 10)
        assert dialog.width() == fresh_w, (name, dialog.width(), fresh_w)
        assert QRect(0, 0, BIG, BIG).contains(dialog.frameGeometry())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_short_screen_live_26_still_fits(name, builder, qapp, chrome, avail):
    _official_13px(qapp)
    dialog = _open(builder, qapp)
    try:
        _apply_app_typography(qapp, '26px')
        _settle(qapp, 10)
        assert dialog.frameGeometry().width() <= SHORT, (
            name, dialog.frameGeometry().getRect())
    finally:
        _close(dialog, qapp)



COMBO = [c for c in CONSUMERS if c[0] in (
    'Clear Datum', 'Fix Component', 'Delete Feature', 'Delete Component',
    'Delete Mate', 'Clear Dimension', 'Clear Mate Override', 'Set Material')]


@pytest.mark.parametrize('name,builder', COMBO, ids=[c[0] for c in COMBO])
def test_user_width_holds_through_screen_grow_26(name, builder, qapp, chrome,
                                                 avail):
    _official_13px(qapp)
    _settle(qapp)
    dialog = _open(builder, qapp)
    try:
        dialog.resize(300, dialog.height())
        _settle(qapp)
        assert _uw(dialog) == 300
        avail.side = BIG
        _apply_app_typography(qapp, '26px')
        _settle(qapp, 10)
        # A user width is not a screen fit: no widening to the 640 home
        # (same as main d5b36a90). The 26 px minimum may exceed 300 under
        # DejaVu (Clear Datum 317/318), so floor at minimumSizeHint.
        assert _uw(dialog) == 300
        floor = max(300, dialog.minimumSizeHint().width())
        assert dialog.width() == floor, (name, dialog.width(), floor)
    finally:
        _close(dialog, qapp)
