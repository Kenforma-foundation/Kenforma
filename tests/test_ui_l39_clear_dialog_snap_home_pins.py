"""#4445 FUs: pins for the two ``_snap_width_to_home`` lines it left open.

UI r1041_ (#4445 review) found two survivors in
``ClearDialogBase._snap_width_to_home``:

* the non-user path cap, ``min(int(home[0]), _max_available_width())``:
  dropping the ``min`` survived every test. The final width is the same
  either way, because the resize's own screen fit clamps it back. What
  the cap prevents is a transient frame wider than the screen (a
  Resize event at the uncapped home width) and a resize on every snap
  of a frame already at the cap;
* the 13 px floor over a user width,
  ``max(home_w, minimumSizeHint().width())``: only DejaVu Clear Datum's
  194 px floor killed a drop, so box cells had no pin.

Test-only (l39_435). These pins hold the helper's own contract on every
consumer, in every font cell: with no user width the home snap is capped
by the screen, and a stored user width under the 13 px floor snaps to the
floor, never under it. ``_user_width`` is never rewritten by the snap.
Offscreen only; no display mark.
"""

from __future__ import annotations

import os

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from tests.test_ui_l39_clear_dialog_user_width_26px_floor import (  # noqa: E402,F401,E501
    CONSUMERS, IDS, _cap, _close, _floor, _open_at, _settle, _uw,
    avail, chrome, qapp,
)

WIDE_HOME = 800
SHORT = 533


class _Resizes:
    """Record the width of every Resize event the dialog receives."""

    def __init__(self, dialog):
        from PyQt6.QtCore import QEvent, QObject

        widths = self.widths = []

        class _Filter(QObject):
            def eventFilter(self, obj, event):  # noqa: N802
                if obj is dialog and event.type() == QEvent.Type.Resize:
                    widths.append(int(event.size().width()))
                return False

        self._filter = _Filter()
        self._dialog = dialog
        dialog.installEventFilter(self._filter)

    def close(self):
        self._dialog.removeEventFilter(self._filter)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_home_snap_without_a_user_width_is_capped_by_the_screen(
        name, builder, qapp, chrome, avail):
    dialog = _open_at(builder, qapp, avail, '13px')
    try:
        assert _uw(dialog) == 0, (name, _uw(dialog))
        # A home recorded on a big screen; the screen then shrinks.
        dialog._home_geom = (WIDE_HOME, int(dialog.height()))
        avail.side = SHORT
        cap = _cap(dialog)
        assert cap < WIDE_HOME, (name, cap)
        seen = _Resizes(dialog)
        try:
            dialog._snap_width_to_home()
            assert dialog.width() == cap, (name, dialog.width(), cap)
            # Never a frame wider than the screen, even for one event.
            assert seen.widths and max(seen.widths) <= cap, (
                name, seen.widths, cap)
            # A frame already at the capped home is left alone.
            del seen.widths[:]
            dialog._snap_width_to_home()
            assert seen.widths == [], (name, seen.widths)
            _settle(qapp)
        finally:
            seen.close()
        assert dialog.width() == cap, (name, dialog.width(), cap)
        assert _uw(dialog) == 0, (name, _uw(dialog))
    finally:
        avail.side = 1000
        _close(dialog, qapp)


@pytest.mark.parametrize('name,builder', CONSUMERS, ids=IDS)
def test_user_width_under_the_13px_floor_snaps_to_the_floor(
        name, builder, qapp, chrome, avail):
    dialog = _open_at(builder, qapp, avail, '13px')
    try:
        floor = _floor(dialog)
        dialog.resize(floor + 60, dialog.height())
        _settle(qapp)
        assert dialog.width() == floor + 60, (name, dialog.width())
        # A stored user width under today's floor (e.g. a width set
        # before a font or content change raised the floor).
        stale = floor - 40
        dialog._user_width = stale
        dialog._snap_width_to_home()
        assert dialog.width() == floor, (name, dialog.width(), floor)
        _settle(qapp)
        assert dialog.width() == floor, (name, dialog.width(), floor)
        assert _uw(dialog) == stale, (name, _uw(dialog))
    finally:
        _close(dialog, qapp)
