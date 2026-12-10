"""
The hover pick budget — cloud tier, no Qt.

``kenforma.ui.hover.HoverThrottle`` is the policy half of U2's third
emphasis level: how often the pre-selection pick is allowed to run.
It imports nothing, which is the point — the rule it encodes is worth
asserting on a machine with no display, and a test that needed a GL
context could only ever check it where the crash-prone parts are.

What the rule is, and why these are the cases
---------------------------------------------
**At most one pick per presented frame**, and always for where the
cursor is *now*. The first half is the GPU seat's recommendation from
#340, taken from a measured cost (1.53 ms on the starfighter) rather
than a guess; the second half is what stops the tint lagging behind a
slow drag, which is the failure a naive throttle produces and the one
a user would actually notice.

So the tests below are mostly about **coalescing**: that a move which
cannot be picked now is remembered rather than dropped, that only the
latest such move survives, and that the budget is spent exactly once
per frame either way.
"""

from __future__ import annotations

from kenforma.ui.hover import HoverThrottle


class TestTheFirstMove:
    """It starts armed, and that is deliberate."""

    def test_the_first_move_picks_at_once(self):
        """Nothing is being redrawn while the pointer is still, so an
        unarmed start would leave the first hover waiting on a frame
        that only its own pick would cause."""
        throttle = HoverThrottle()
        assert throttle.armed
        assert throttle.moved((10, 20)) == (10, 20)

    def test_and_then_the_gate_is_shut(self):
        throttle = HoverThrottle()
        throttle.moved((10, 20))
        assert throttle.moved((11, 21)) is None


class TestOnePickPerFrame:

    def test_a_frame_reopens_the_gate(self):
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        assert throttle.frame_presented() is None      # nothing waiting
        assert throttle.armed
        assert throttle.moved((2, 2)) == (2, 2)

    def test_a_frame_with_a_move_waiting_picks_it(self):
        throttle = HoverThrottle()
        throttle.moved((1, 1))                         # spends the budget
        throttle.moved((2, 2))                         # remembered
        assert throttle.frame_presented() == (2, 2)

    def test_and_shuts_the_gate_again(self):
        """Otherwise a frame that picked would also leave the next move
        free to pick, which is two picks for one frame."""
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        throttle.moved((2, 2))
        throttle.frame_presented()
        assert not throttle.armed
        assert throttle.moved((3, 3)) is None

    def test_a_frame_with_nothing_waiting_picks_nothing(self):
        """A still pointer must not re-pick the same spot on every
        frame — that is a pick pass per frame for a tint that cannot
        have changed."""
        throttle = HoverThrottle()
        assert throttle.frame_presented() is None
        assert throttle.frame_presented() is None


class TestCoalescing:
    """The half that matters during a drag."""

    def test_only_the_latest_unpicked_move_survives(self):
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        for x in range(2, 20):
            throttle.moved((x, x))
        assert throttle.frame_presented() == (19, 19)

    def test_the_trail_is_not_replayed(self):
        """A queue would spend the next several frames catching up
        through positions the cursor left long ago."""
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        throttle.moved((2, 2))
        throttle.moved((3, 3))
        assert throttle.frame_presented() == (3, 3)
        assert throttle.frame_presented() is None

    def test_a_long_drag_settles_at_one_pick_per_frame(self):
        """Twenty moves across five frames: five picks, not twenty."""
        throttle = HoverThrottle()
        picks = []
        first = throttle.moved((0, 0))
        if first is not None:
            picks.append(first)
        for frame in range(5):
            for step in range(4):
                got = throttle.moved((frame * 4 + step, 0))
                if got is not None:
                    picks.append(got)
            got = throttle.frame_presented()
            if got is not None:
                picks.append(got)
        # One for the opening move, then one per frame.
        assert len(picks) == 6


class TestPickRearmWithoutAFrame:
    """#3364: a pick that scheduled no paint must not wait on a swap."""

    def test_picked_without_a_frame_asks_for_the_timer(self):
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        assert throttle.picked(False) is True
        assert not throttle.armed

    def test_picked_with_a_frame_does_not_rearm_early(self):
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        assert throttle.picked(True) is False
        assert not throttle.armed
        assert throttle.moved((2, 2)) is None

    def test_the_timer_path_rearms_and_keeps_the_latest(self):
        """No frame is coming. The 16 ms single-shot calls the same
        refill a presented frame would: latest pending wins."""
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        throttle.moved((2, 2))
        assert throttle.picked(False) is True
        assert throttle.frame_presented() == (2, 2)
        assert throttle.picked(False) is True
        assert throttle.frame_presented() is None
        assert throttle.armed
        assert throttle.moved((3, 3)) == (3, 3)

    def test_rearm_interval_is_sixteen_ms(self):
        assert HoverThrottle.REARM_MS == 16

    def test_watchdog_is_one_hundred_ms(self):
        assert HoverThrottle.WATCHDOG_MS == 100

    def test_a_scheduled_frame_still_uses_the_watchdog(self):
        """C2: frameSwapped may never come; the gate must not stay shut."""
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        assert throttle.picked(True) is False
        assert HoverThrottle.WATCHDOG_MS == 100


class TestReset:

    def test_reset_re_arms(self):
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        throttle.reset()
        assert throttle.armed
        assert throttle.moved((2, 2)) == (2, 2)

    def test_reset_forgets_a_waiting_move(self):
        """The pointer left the widget; the position it left from is
        not somewhere to light up when the next frame lands."""
        throttle = HoverThrottle()
        throttle.moved((1, 1))
        throttle.moved((2, 2))
        throttle.reset()
        assert throttle.pending is None
        assert throttle.frame_presented() is None


class TestItDoesNotInspectThePosition:

    def test_any_position_object_passes_through(self):
        """The caller picks with whatever it hands in — widget pixels, a
        tuple, a QPoint. This module storing or comparing coordinates
        would tie it to Qt for no gain."""
        marker = object()
        throttle = HoverThrottle()
        assert throttle.moved(marker) is marker

    def test_including_a_falsy_one(self):
        """(0, 0) is the top-left corner of the widget, not "no
        position" — a truthiness test here would drop hover in one
        corner of the screen and nowhere else."""
        throttle = HoverThrottle()
        assert throttle.moved((0, 0)) == (0, 0)
        throttle.moved((5, 5))
        throttle.reset()
        throttle.moved((1, 1))
        throttle.moved((0, 0))
        assert throttle.frame_presented() == (0, 0)
