"""
kenforma.ui.hover
=================
The rate limiter between mouse-move and the GPU seat's hover pick.

No Qt import and no OpenGL: this is the *policy* half of U2's third
emphasis level, so it is testable on the cloud tier. The widget half
lives in ``kenforma.ui.viewport``, which owns the events and the GL
widget; everything about *when* to pick is here.

Why a throttle at all
---------------------
``pick_face_at`` renders a pick pass and reads one pixel back. The GPU
seat measured it in #340: **1.53 ms** on the starfighter, 2.20 ms at
100 instances, 16.52 ms at 1000 — a fraction of a percent of the frame
in every case, but not free, and mouse-move arrives far faster than
frames do. Their recommendation, and the design note's requirement that
the throttle come from a number rather than a guess, is **at most one
pick per presented frame**; they rejected double-buffering because a
PBO round-trip costs a frame of latency, and latency is the one thing a
pre-selection cue cannot have.

So the rule is not "pick every N milliseconds". It is "pick, then wait
until the picture the user is looking at has caught up". A presented
frame re-opens the gate. When the pick scheduled no frame — the usual
case while the cursor stays on one face — :meth:`picked` tells the
widget to start a 16 ms single-shot instead, so hover cannot wait on
``frameSwapped`` for a paint that is not coming. The latest remembered
position still wins.

Coalescing, which is the part worth getting right
-------------------------------------------------
A naive throttle drops the moves that arrive while it is closed, and
then the hover tint sits wherever the cursor *was* when the gate last
opened. During a slow drag across a part that is every position but the
one the user is looking at.

So a move that cannot be picked now is **remembered, not dropped**, and
the next presented frame picks the latest remembered position. At most
one pick per frame, and the pick is always for where the cursor is now.

Both entry points answer the same question — *"a position to pick, or
None"* — so the caller has one branch and no state of its own.
"""

from __future__ import annotations


class HoverThrottle:
    """At most one hover pick per presented frame, always the latest.

    Two events go in — the cursor moved, and a frame reached the screen
    — and each answers with a position to pick now, or ``None``.

    Starts **armed**: the first move in a fresh viewport picks
    immediately rather than waiting for a frame that may not be coming.
    Nothing is being redrawn while the pointer is still, so an unarmed
    start would leave the very first hover waiting on an event that
    only its own pick would cause.
    """

    def __init__(self) -> None:
        self._armed = True
        #: The latest position that has *not* been picked yet, or None.
        self._pending = None

    # ── the two events ────────────────────────────────────────────────

    def moved(self, pos):
        """The cursor is at ``pos``. Returns it to pick now, or None.

        ``pos`` is whatever the caller picks with — this module never
        looks inside it, so widget pixels, a tuple or a QPoint are all
        the same to it.
        """
        if self._armed:
            self._armed = False
            self._pending = None
            return pos
        # Closed: remember, replacing any earlier unpicked position.
        # Replacing rather than queueing is the point — a queue would
        # replay a stale trail of positions one frame at a time.
        self._pending = pos
        return None

    def frame_presented(self):
        """A frame reached the screen. Returns a position to pick, or None.

        The gate opens. If the cursor moved while it was shut, that
        latest position is picked now and the gate shuts again — so a
        continuous drag settles into exactly one pick per frame without
        the caller tracking anything.
        """
        pending, self._pending = self._pending, None
        if pending is None:
            self._armed = True
            return None
        self._armed = False
        return pending

    #: When a pick scheduled no paint, the widget's single-shot uses
    #: this many milliseconds. Caps hover picks at about 60 / s.
    REARM_MS = 16

    #: When a pick did schedule a paint, still re-arm after this many
    #: milliseconds if ``frameSwapped`` never arrives (occluded or
    #: minimised window). Longer than one slow turbojet frame.
    WATCHDOG_MS = 100

    def picked(self, frame_scheduled) -> bool:
        """A pick just ran. Returns whether to start the 16 ms timer.

        ``frame_scheduled`` is True when that pick asked for a paint
        (``update()``). The presented frame then re-opens the gate.
        When no frame is coming, the caller starts a single-shot that
        calls :meth:`frame_presented` so the latest pending position
        still wins without a back-to-back render loop. A scheduled
        frame still starts :attr:`WATCHDOG_MS` so the gate cannot
        stay shut if the swap never comes.
        """
        return not bool(frame_scheduled)

    # ── housekeeping ──────────────────────────────────────────────────

    def reset(self) -> None:
        """Back to the initial state.

        For the moments a hover stops meaning anything: the pointer
        leaves the widget, a drag starts, the scene is replaced. The
        next move after one of those should pick at once rather than
        wait on a frame, which is what re-arming gives.
        """
        self._armed = True
        self._pending = None

    # ── inspection, for tests and for anyone debugging a stuck tint ───

    @property
    def armed(self) -> bool:
        """Whether the next move would pick immediately."""
        return self._armed

    @property
    def pending(self):
        """The position waiting for a frame, or None."""
        return self._pending


#: Sketch-entity hover cursor. No Qt here — the viewport maps a
#: badge token to the 32 px SVG cursor (arrow plus kind glyph) and
#: restores the sketch cross (or the arrow) when the pointer leaves.
SKETCH_HOVER_BADGES = frozenset({
    'line', 'arc', 'point', 'midpoint', 'centre',
})
SKETCH_HOVER_RESTORE = 'restore'
#: Legacy alias: any non-restore token is a badge cursor, not a hand.
SKETCH_HOVER_CURSOR = 'line'


def sketch_hover_cursor(hover) -> str:
    """Badge kind over a pickable sketch entity, else restore.

    Andrew's sketch-parity ask: the glyph differs for line, arc,
    point, midpoint and centre. The overlay stroke (orange, thicker)
    is the other half. Draw tools keep CrossCursor (#3118).
    """
    if hover is None:
        return SKETCH_HOVER_RESTORE
    badge = str(getattr(hover, 'badge', '') or '')
    if badge in SKETCH_HOVER_BADGES:
        return badge
    if badge == 'circle':
        return 'arc'
    return 'line'
