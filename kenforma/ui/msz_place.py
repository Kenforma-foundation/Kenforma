"""
kenforma.ui.msz_place
=====================
What a Mark-as-MMC/LMC-size gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.msz_emit` turns it into an
``mmc=True`` or ``lmc=True`` keyword on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1122 wrote ``modifier=Modifier.MMC`` /
``Modifier.LMC`` on the last FCF
``ToleranceZone``. #1252 wrote the diametral-size
``diametral=True`` stamp on the last
``DeclaredDimension``. The leftover Planner lock:
Y14.5 **MMC / LMC size** (Ⓜ / Ⓛ) on that last
``DeclaredDimension``. The kernel already records
``DeclaredDimension.mmc`` / ``DeclaredDimension.lmc``;
Declare dimension still writes the size without
the mark unless the author ticks Ⓜ / Ⓛ. This
chrome writes the material-condition note. A
plate stays live: any named face that already
carries a ``.dimension`` can take the mark when
the kind is a size or angle (``LINEAR`` /
``RADIAL`` / ``DIAMETER`` / ``DIAMETRAL`` /
``ANGULAR``). A location stack or a hole callout
is refused. The flag is refused when that last
dimension already carries ``mmc=`` or ``lmc=``.
The Drawings Ⓜ / Ⓛ furniture stays on
Drawings; this chrome does not claim that glyph.
Not a redo of #1122 Mark as MMC / LMC on FCF
zone, #1252 diametral size, #1239 asymmetric
plus/minus, or #1225 plus-minus. DualBrep /
CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


#: Kernel keywords this chrome authors on ``.dimension``.
KINDS = ('mmc', 'lmc')

#: What the dialog and the status bar show.
KIND_LABELS = {
    'mmc': 'MMC size',
    'lmc': 'LMC size',
}

#: Dialog letters and kernel names both land on a keyword.
KIND_ALIASES = {
    'mmc': 'mmc',
    'lmc': 'lmc',
    'm': 'mmc',
    'l': 'lmc',
    'maximum': 'mmc',
    'least': 'lmc',
}


@dataclass(frozen=True)
class MmcSizePlacement:
    """A Y14.5 MMC / LMC size flag the user asked to write."""

    face: str
    kind: str = 'mmc'

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as MMC / LMC size needs a named face.')
        object.__setattr__(self, 'face', face)
        kind = KIND_ALIASES.get((self.kind or '').strip().lower(), '')
        if kind not in KINDS:
            raise ValueError(
                'Mark as MMC / LMC size needs MMC or LMC — '
                'Y14.5 letters one circled material condition '
                'on the size.')
        object.__setattr__(self, 'kind', kind)

    @property
    def label(self) -> str:
        """MMC size or LMC size — not the FCF zone modifier."""
        return KIND_LABELS[self.kind]
