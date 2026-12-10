"""
kenforma.ui.dmmc_place
======================
What a Mark-as-datum-MMC/LMC gesture asked for,
as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dmmc_emit` turns it into a
``DatumReference(..., Modifier.MMC)`` or
``DatumReference(..., Modifier.LMC)`` on the last
FCF datum of the last ``part.named_face(...).tolerance``
on that face. The viewport is an editor for the
file, so this is the payload, not a second model.

#1122 wrote named-face ``modifier=Modifier.MMC``
/ ``Modifier.LMC`` on the last FCF *zone*. #1128
wrote ``diametral=True`` on that same zone. The
leftover Planner lock: Y14.5 **datum MMC / LMC**
(Ⓜ / Ⓛ) on the last FCF datum — independent of
the zone modifier. The kernel already records
``DatumReference('B', Modifier.MMC)`` /
``Modifier.LMC``; Declare tolerance still writes
bare letters. This chrome writes the datum
modifier. A plate stays live: any named face that
already carries a tolerance with a ``datums=``
tuple the editor can read can take the mark. The
flag is refused when that last datum already
carries ``modifier=`` MMC or LMC. The Drawings
Ⓜ / Ⓛ furniture stays on Drawings; this chrome
does not claim that glyph. Not a redo of #1122
zone MMC / LMC or #1128 diametral.
"""

from __future__ import annotations

from dataclasses import dataclass


#: Kernel Modifier members this chrome authors.
KINDS = ('MMC', 'LMC')

#: What the dialog and the status bar show.
KIND_LABELS = {
    'MMC': 'datum MMC',
    'LMC': 'datum LMC',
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
class DatumMmcPlacement:
    """A Y14.5 datum MMC / LMC modifier the user asked to write."""

    face: str
    kind: str = 'MMC'

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as datum MMC / LMC needs a named face.')
        object.__setattr__(self, 'face', face)
        kind = KIND_ALIASES.get((self.kind or '').strip().lower(), '')
        if kind not in KINDS:
            raise ValueError(
                'Mark as datum MMC / LMC needs MMC or LMC — '
                'Y14.5 letters one material modifier on the last datum.')
        object.__setattr__(self, 'kind', kind)

    @property
    def label(self) -> str:
        """datum MMC or datum LMC — distinct from the zone mark."""
        return KIND_LABELS[self.kind]
