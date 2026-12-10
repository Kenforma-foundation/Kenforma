"""
kenforma.ui.dia_place
=====================
What a Mark-as-diametral gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dia_emit` turns it into a
``diametral=True`` keyword on the last FCF
``ToleranceZone`` on that face — the last
``part.named_face(...).tolerance`` zone. The
viewport is an editor for the file, so this is
the payload, not a second model.

#1122 wrote named-face ``modifier=Modifier.MMC``
/ ``Modifier.LMC`` on the last FCF zone so a
Y14.5 material condition could be authored.
The leftover Planner lock: Y14.5 **diametral**
(⌀) on the last FCF zone. The kernel already
records ``ToleranceZone(..., diametral=True)``;
Declare tolerance still writes the zone without
the mark unless the author ticks ⌀. This chrome
writes the zone prefix. A plate stays live: any
named face that already carries a tolerance
with a ``ToleranceZone`` call can take the mark
when the characteristic allows a diametral
zone (position, concentricity, axis
straightness). The flag is refused when that
last zone already carries ``diametral=``. The
Drawings ⌀ furniture stays on Drawings; this
chrome does not claim that glyph. Not a redo
of #1122 MMC / LMC or #1116 average.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DiametralPlacement:
    """A Y14.5 diametral-zone flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as diametral needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'diametral'
