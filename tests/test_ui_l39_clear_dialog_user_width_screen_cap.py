"""#4437 QA2 FU-1: the user-width snap is capped at the screen (l39_429).

#4437 (l39_421) made ``_snap_width_to_home`` snap a stored user width
back at 13 px, as ``min(user, _max_available_width())``. Its official
tests use a 1000 screen and user widths under it, so dropping the
``min`` (``home_w = user``) survived every test (UXC r1014_).

On the live 26 -> 13 path ``_fit_frame_on_screen`` runs right after the
snap, so the shipped frame stays capped either way. These pins hold the
helper's own contract: a user width wider than a screen that shrank
under it snaps to the cap (and never under the 13 px floor), while
``_user_width`` keeps the stored 800. Offscreen only; no display mark.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from tests.test_ui_l39_clear_dialog_user_width_26px_floor import (  # noqa: E402,F401,E501
    CONSUMERS, IDS, _cap, _close, _floor, _live, _open_at, _settle, _uw,
    avail, chrome, qapp,
)

USER = 800
SHORT = 533


def _user_800(builder, qapp, avail):
    dialog = _open_at(builder, qapp, avail, '13px')
    dialog.resize(USER, dialog.height())
    _settle(qapp)
    assert dialog.width() == USER and _uw(dialog) == USER
    return dialog


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_snap_caps_a_user_width_wider_than_the_screen(
        name, builder, qapp, chrome, avail):
    dialog = _user_800(builder, qapp, avail)
    try:
        # The screen shrinks under the dialog with no refit yet.
        avail.side = SHORT
        assert dialog.width() == USER
        dialog._snap_width_to_home()
        _settle(qapp)
        want = max(_cap(dialog), _floor(dialog))
        assert want < USER
        assert dialog.width() == want, (name, dialog.width(), want)
        assert _uw(dialog) == USER, (name, _uw(dialog))
    finally:
        avail.side = 1000
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_snap_within_the_screen_keeps_the_user_width(
        name, builder, qapp, chrome, avail):
    dialog = _user_800(builder, qapp, avail)
    try:
        dialog._snap_width_to_home()
        _settle(qapp)
        assert dialog.width() == USER, (name, dialog.width())
    finally:
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_live_cycle_on_a_short_screen_stays_capped(
        name, builder, qapp, chrome, avail):
    dialog = _user_800(builder, qapp, avail)
    try:
        avail.side = SHORT
        for spec in ('26px', '13px', '26px', '13px'):
            _live(qapp, spec)
            assert dialog.width() <= _cap(dialog), (name, spec,
                                                    dialog.width())
            assert _uw(dialog) == USER, (name, spec, _uw(dialog))
    finally:
        avail.side = 1000
        _live(qapp, '13px')
        _close(dialog, qapp)
