"""
kenforma.ui.mate_mode
=====================
Mate-by-clicking, as a mode the main window turns on and off.

No Qt import. The main window owns one :class:`MateMode`, turns it on
from the View menu, feeds it the viewport's ``faceSelected`` payloads,
pops a palette when it says it is ready, and writes the file when the
preview comes back acceptable. Everything decidable without a display —
whether a pick is taken, what the status bar says, whether the palette
should open, what the accept actually writes — is here, so the flow can
be driven end to end offscreen through a stub picker.

The pieces this sits on all landed separately: ``picking`` (payloads),
``mate_controller`` (the two-click state machine and palette),
``mate_emit`` (writing the call into the source) and ``mate_preview``
(solving the assembly before anything is written). This module is the
wiring between them and the window, and holds no geometry of its own.

Off by default
--------------
Clicking in the viewport already means "select this part". Mate mode
takes that click over, so it is a mode the user turns on deliberately.
A hard latch stays on after a write so the next pair does not need a
full re-latch — Esc / Done is the named exit. Hold-M still leaves
when the key comes up.

Bet #2 (Sellen/Buxton): the mode is a *kinesthetic* state — hard
latch (Ctrl+M) and/or hold-M — with loud chrome (cursor, chip, tint)
owned by :mod:`kenforma.ui.mate_chrome`. This module still decides
the pick-two loop; it does not invent a solver.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from kenforma.ui.mate_chrome import (
    FOCUS_HINT,
    HOLD_STARTED,
    LATCH_HARD,
    LATCH_HOLD,
    LATCH_OFF,
    MATE_AGAIN,
    STARTED,
    STOPPED,
    chrome_for,
)
from kenforma.ui.mate_controller import (
    KIND_COINCIDENT,
    KIND_DISTANCE,
    PLANAR,
    MateRequest,
    MateSession,
)
from kenforma.ui.named_face_model import UNKNOWN_KIND
from kenforma.ui.mate_emit import (
    existing_constants, existing_mate_names, file_length_unit,
)
from kenforma.ui.mate_preview import PreviewOutcome, busy_message, preview
from kenforma.ui.mate_snap import PAIR_CLEARED, SNAP_NEEDS_WORLD, MateSnapSession
from kenforma.ui.picking import Refusal

#: When mate mode is on but the file is not an assembly.
NOT_AN_ASSEMBLY = ('Mate mode needs an assembly — open the .kenforma that '
                   'inserts the parts, not a part file.')


@dataclass
class Written:
    """What the window should do once a mate has been accepted."""

    source:  str        #: the whole new file, for the editor
    message: str        #: one line for the status bar
    line:    int = 0    #: 1-based line of the new call, to move the cursor to


class MateMode:
    """One mate gesture, from the menu entry to the written file.

    The window drives it:

    ``toggle()`` from the menu, ``pick(payload)`` from the viewport's
    ``faceSelected``, ``palette()`` when :attr:`ready` to build the menu,
    ``run_preview(key, value)`` on a choice, and :meth:`accept` when the
    user keeps it. Every one of those returns text for the status bar,
    so the window never composes a message itself.
    """

    def __init__(self, *, face_lookup=None):
        self._session = MateSession(face_lookup=face_lookup)
        self._snap = MateSnapSession()
        self._active = False
        self._latch = LATCH_OFF
        self._outcome: Optional[PreviewOutcome] = None
        self._request: Optional[MateRequest] = None
        self._last_refusal: Optional[Refusal] = None

    # ── The mode ──────────────────────────────────────────────────────────────

    @property
    def active(self) -> bool:
        return self._active

    @property
    def latch(self) -> str:
        """``off``, ``latch`` (Ctrl+M) or ``hold`` (key held)."""
        return self._latch if self._active else LATCH_OFF

    @property
    def ready(self) -> bool:
        """True when two faces are picked and a kind (or snap) can proceed."""
        return self._active and self._session.state == 'ready'

    @property
    def snapping(self) -> bool:
        """True during the gap scrubber, before the write."""
        return self._active and self._snap.active

    @property
    def snap(self) -> MateSnapSession:
        return self._snap

    def can_snap(self) -> bool:
        """Planar (or unknown) pairs ride corridors; mixed pairs keep the palette."""
        if not self.ready:
            return False
        kinds = [p.kind for p in self._session.picks]
        return all(k in (PLANAR, UNKNOWN_KIND) for k in kinds)

    def can_commit_snap(self) -> bool:
        """True only when the scrubber sits on both faces in world."""
        return self.snapping and self._snap.has_world

    @property
    def outcome(self) -> Optional[PreviewOutcome]:
        return self._outcome

    @property
    def session(self) -> MateSession:
        return self._session

    def chrome(self, *, sketch: bool = False):
        """Viewport chip / cursor / tint for this mode plus sketch sit."""
        return chrome_for(mate_latch=self.latch, sketch=sketch,
                          snapping=self.snapping)

    def toggle(self) -> str:
        return self.stop() if self._active else self.start()

    def start(self, kind: str = LATCH_HARD) -> str:
        """Enter mate mode. ``kind`` is ``latch`` (default) or ``hold``."""
        self._active = True
        self._latch = kind if kind in (LATCH_HARD, LATCH_HOLD) else LATCH_HARD
        self._reset()
        return HOLD_STARTED if self._latch == LATCH_HOLD else STARTED

    def start_hold(self) -> str:
        """Kinesthetic pedal: on while the key is held.

        A latch already in progress is left alone — releasing M must
        not cancel a Ctrl+M the user meant to keep.
        """
        if self._active:
            return (HOLD_STARTED if self._latch == LATCH_HOLD
                    else STARTED)
        return self.start(LATCH_HOLD)

    def release_hold(self) -> str:
        """Leave only a hold. A hard latch survives the key coming up."""
        if not self._active or self._latch != LATCH_HOLD:
            return ''
        return self.stop()

    def promote_to_latch(self) -> str:
        """Ctrl+M while holding sticks the mode until Esc / Done."""
        if not self._active:
            return self.start(LATCH_HARD)
        self._latch = LATCH_HARD
        return STARTED

    def stop(self) -> str:
        self._active = False
        self._latch = LATCH_OFF
        self._reset()
        return STOPPED

    def hold_unaimed(self) -> str:
        """Hold-M arrived while the 3D view was not aimed.

        Does not start a hold — that would steal M from a panel the
        user was not mating in. The window flashes the chip and
        paints this sentence.
        """
        return FOCUS_HINT

    def _reset(self) -> None:
        self._session.reset()
        self._snap.reset()
        self._outcome = None
        self._request = None
        self._last_refusal = None

    def _reset_gesture(self) -> None:
        """Forget the pair and the snap; keep the latch (mate again)."""
        self._session.reset()
        self._snap.reset()
        self._outcome = None
        self._request = None
        self._last_refusal = None

    def cancel_pair(self) -> str:
        """Esc / right-click while scrubbing: drop the pair, keep the latch."""
        if not self._active:
            return ''
        self._reset_gesture()
        return PAIR_CLEARED

    @property
    def last_refusal(self) -> Optional[Refusal]:
        """The refuse from the latest :meth:`pick`, or None on success."""
        return self._last_refusal

    # ── Picking ───────────────────────────────────────────────────────────────

    def pick(self, payload) -> str:
        """Take one ``faceSelected`` payload. Returns the status line.

        Silent when the mode is off — the click belongs to plain part
        selection then, and saying anything would be noise.
        """
        if not self._active:
            return ''
        self._last_refusal = None
        refusal = self._session.pick(payload)
        if isinstance(refusal, Refusal):
            self._last_refusal = refusal
            return str(refusal)
        if self._snap.active:
            self._snap.reset()
        return self._session.prompt()

    def palette(self):
        return self._session.palette()

    # ── Gap scrubber ──────────────────────────────────────────────────────────

    def begin_snap(self, *, kind: str = '', anchors=(),
                   length_unit: str = '', bbox=None) -> str:
        """Enter the gap scrubber after the second face, or after a kind."""
        if not self._active:
            return ''
        if kind in (KIND_COINCIDENT, KIND_DISTANCE) and self._snap.active:
            return self._snap.pin_kind(kind)
        unit = length_unit or 'inch'
        return self._snap.begin(
            self._session.picks, kind=kind, anchors=anchors,
            length_unit=unit, bbox=bbox)

    def drag_snap(self, delta_mm: float):
        """One numeric step. Prefer :meth:`aim_snap` for a pointer ray."""
        return self._snap.drag(delta_mm)

    def aim_snap(self, ray_origin, ray_direction):
        """Map a world pointer ray onto the corridor axis or face plane."""
        return self._snap.map_ray(ray_origin, ray_direction)

    def snap_preview(self):
        return self._snap.preview()

    def snap_request(self, source: str) -> MateRequest | Refusal:
        """The inferred (or pinned) kind, ready for the existing preview."""
        preview = self._snap.preview()
        value = preview.value
        if preview.kind == KIND_COINCIDENT:
            value = ''
        elif not value:
            value = '0.0 * inch'
        return self.build_request(preview.kind, source, value=value)

    # ── Choosing and previewing ───────────────────────────────────────────────

    def build_request(self, key: str, source: str, *,
                      value: str = '') -> MateRequest | Refusal:
        """The palette choice, with names that will not collide.

        The existing names come from the file rather than from anything
        remembered, so a mate added by hand between two clicks is still
        taken into account.
        """
        return self._session.choose(
            key, value=value,
            existing_names=existing_mate_names(source),
            existing_constants=existing_constants(source),
            length_unit=file_length_unit(source))

    def busy_message(self, request: MateRequest) -> str:
        return busy_message(request)

    def run_preview(self, request: MateRequest, source: str, path,
                    runner, before=None) -> PreviewOutcome:
        """Solve the assembly with the mate in it. Slow, and meant to be:
        the window shows a busy cursor around this call."""
        self._request = request
        self._outcome = preview(source, request, path, runner, before)
        return self._outcome

    # ── Accepting ─────────────────────────────────────────────────────────────

    def accept(self) -> Written | Refusal:
        """Hand the window the file to write, or say why there is none.

        A hard latch (and a hold still down) stays on so the next pair
        does not need a full re-latch — Esc / Done is the named exit.
        """
        outcome, request = self._outcome, self._request
        if outcome is None or request is None:
            return Refusal('Nothing to accept yet.',
                           'Pick two faces and choose a mate kind first.')
        if not outcome.acceptable:
            return Refusal(f'{request.name} was not written.',
                           outcome.message)

        line = self._call_line(outcome, request)
        latch = self._latch
        self._reset_gesture()
        if latch in (LATCH_HARD, LATCH_HOLD):
            self._active = True
            self._latch = latch
        else:
            self.stop()
        note = f'Wrote {request.name}.'
        if outcome.regressed:
            note += ' ' + outcome.message
        if self._active:
            note = f'{note} {MATE_AGAIN}'
        return Written(source=outcome.source, message=note, line=line)

    @staticmethod
    def _call_line(outcome: PreviewOutcome, request: MateRequest) -> int:
        """1-based line of the written call, so the editor can go there.

        Recomputed from the accepted text rather than carried along: the
        preview's own line numbers came from a candidate that has since
        been thrown away, and a cursor put on the wrong line of someone's
        file is worse than a cursor left where it was.
        """
        needle = f'name={request.name!r}'
        for n, text in enumerate(outcome.source.split('\n'), start=1):
            if needle in text:
                return n
        return 0
