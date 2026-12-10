"""
kenforma.ui.mmc_place
=====================
What a Mark-as-MMC/LMC gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.mmc_emit` turns it into a
``modifier=Modifier.MMC`` or ``modifier=Modifier.LMC``
keyword on the last FCF ``ToleranceZone`` on that
face — the last ``part.named_face(...).tolerance``
zone. The viewport is an editor for the file, so
this is the payload, not a second model.

#1116 wrote named-face ``average=True`` on the last
size or location ``.dimension`` so a Y14.5 average
size or location could be authored. The leftover
Planner lock: Y14.5 **MMC / LMC** (Ⓜ / Ⓛ) on the
last FCF zone. The kernel already records
``ToleranceZone(..., modifier=Modifier.MMC)`` /
``Modifier.LMC``; Declare tolerance still writes
the zone at RFS (no ``modifier=``). This chrome
writes the material modifier. A plate stays live:
any named face that already carries a tolerance
with a ``ToleranceZone`` call can take the mark.
The flag is refused when that last zone already
carries ``modifier=`` MMC or LMC. The Drawings
Ⓜ / Ⓛ furniture stays on Drawings; this chrome
does not claim that glyph. Not a redo of #1116
average or #1110 unit-basis.
"""

from __future__ import annotations

from dataclasses import dataclass


#: Kernel Modifier members this chrome authors.
KINDS = ('MMC', 'LMC')

#: What the dialog and the status bar show.
KIND_LABELS = {
    'MMC': 'MMC',
    'LMC': 'LMC',
}

#: Dialog letters and kernel names both land on a member.
KIND_ALIASES = {
    'mmc': 'MMC',
    'lmc': 'LMC',
    'm': 'MMC',
    'l': 'LMC',
    'maximum': 'MMC',
    'least': 'LMC',
}


@dataclass(frozen=True)
class MmcPlacement:
    """A Y14.5 MMC / LMC modifier the user asked to write."""

    face: str
    kind: str = 'MMC'

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as MMC / LMC needs a named face.')
        object.__setattr__(self, 'face', face)
        kind = KIND_ALIASES.get((self.kind or '').strip().lower(), '')
        if kind not in KINDS:
            raise ValueError(
                'Mark as MMC / LMC needs MMC or LMC — '
                'Y14.5 letters one material modifier on the zone.')
        object.__setattr__(self, 'kind', kind)

    @property
    def label(self) -> str:
        """MMC or LMC — the letters the overlay paints."""
        return KIND_LABELS[self.kind]
