"""
kenforma.ui.aro_place
=====================
What a Mark-as-arrows-outside gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.aro_emit` turns it into a
``arrows_outside=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1133 wrote named-face
``DatumReference(..., Modifier.MMC)`` /
``Modifier.LMC`` on the last FCF datum. #1128
wrote ``diametral=True`` on the last FCF zone.
The leftover Planner lock: Y14.5 **arrows
outside** (§1.7.6) on the last
``DeclaredDimension``. Drawings already
records ``arrows_outside`` on a narrow-span
callout; Declare dimension still writes the
size without the mark. This chrome writes
the flag. A plate stays live: any named face
that already carries a ``.dimension`` can
take the mark. The flag is refused when the
last dimension already carries
``arrows_outside=``. The Drawings
narrow-span furniture stays on Drawings;
this chrome does not claim that glyph. Not
a redo of #1133 datum MMC / LMC or #1128
diametral.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ArrowsOutsidePlacement:
    """A Y14.5 arrows-outside flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as arrows outside needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'arrows_outside'
