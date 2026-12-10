"""#4380 UXC LOW (standing on #4396): a short-first-open bare grow.

A Clear-family dialog first opened above 13 px (14 pt or 26 px) on a
533 px screen has no 13 px home, and its short-screen fit was not
recorded as narrowed, so a later bare availableGeometry grow kept the
529 fit (Inside Mate 529 vs a fresh 640). It now starts from the width
a fresh open starts from, capped by the new screen, so it equals a
fresh open on the bigger screen; a shrink back equals a fresh short
open.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QRect  # noqa: E402

from tests.test_ui_l39_clear_dialog_font import (  # noqa: E402
    CONSUMERS, _apply_app_typography,
)
from tests.test_ui_l39_clear_dialog_screen_refit import (  # noqa: E402,F401
    BIG, IDS, MID, SHORT, _close, _fresh_width, _grow, _open, _settle,
    avail, chrome, qapp,
)

INSIDE = dict(CONSUMERS)['Inside Mate']


def _short_first_open(builder, qapp, avail, typography):
    avail.side = SHORT
    _apply_app_typography(qapp, typography)
    _settle(qapp)
    return _open(builder, qapp)


@pytest.mark.parametrize('typography', ['14pt', '26px'])
@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_short_first_open_bare_grow_matches_fresh(
        name, builder, typography, qapp, chrome, avail):
    fresh_big = _fresh_width(builder, qapp, avail, BIG, typography)
    fresh_short = _fresh_width(builder, qapp, avail, SHORT, typography)
    dialog = _short_first_open(builder, qapp, avail, typography)
    try:
        assert dialog.width() == fresh_short
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == fresh_big, name
        assert QRect(0, 0, BIG, BIG).contains(dialog.frameGeometry())
        _grow(dialog, qapp, avail, SHORT)
        assert dialog.width() == fresh_short, name
        # A fresh 14 pt short open of Component Linear Pattern already
        # sits at y=131 with a 424 px frame under DejaVu 96/120 (bottom
        # 555 > 533; same on main), so pin the frame size, not position.
        frame = dialog.frameGeometry()
        assert frame.width() <= SHORT and frame.height() <= SHORT, name
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('typography', ['14pt', '26px'])
def test_short_first_open_grow_is_capped_by_the_new_screen(
        typography, qapp, chrome, avail):
    fresh_mid = _fresh_width(INSIDE, qapp, avail, MID, typography)
    dialog = _short_first_open(INSIDE, qapp, avail, typography)
    try:
        _grow(dialog, qapp, avail, MID)
        assert dialog.width() == fresh_mid
        assert dialog.width() < 640
        assert QRect(0, 0, MID, MID).contains(dialog.frameGeometry())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('typography', ['14pt', '26px'])
def test_short_first_open_grow_is_not_a_user_width(
        typography, qapp, chrome, avail):
    dialog = _short_first_open(INSIDE, qapp, avail, typography)
    try:
        _grow(dialog, qapp, avail, BIG)
        assert not int(getattr(dialog, '_user_width', 0) or 0)
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('typography', ['14pt', '26px'])
def test_short_first_open_user_width_is_not_widened_on_grow(
        typography, qapp, chrome, avail):
    dialog = _short_first_open(INSIDE, qapp, avail, typography)
    try:
        dialog.resize(500, dialog.height())
        _settle(qapp)
        before = dialog.width()
        _grow(dialog, qapp, avail, BIG)
        assert dialog.width() == before
    finally:
        _close(dialog, qapp)
