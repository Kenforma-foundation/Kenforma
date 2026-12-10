"""
kenforma.ui.tld_place
=====================
What a Mark-as-through-line-diameter gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.tld_emit` turns it into
``DimensionKind.DIAMETER`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1309 wrote the ordinate-form leftover
(``DimensionKind.ORDINATE``) after BASELINE, CHAIN,
ORIGIN, every letter flag, the FCF size-form duals,
and the letter+furniture pairs were already shipped.
Discovery after that row: every DeclaredDimension
boolean flag already has Mark-as chrome, the
two-face location-form kinds (ORIGIN / CHAIN /
BASELINE / ORDINATE) are shipped, and Declare
already offers ``DIAMETER`` as a *new* dimension.
Walking unused overlay kind-forms backward from
#821 ordinate: next is #815 through-line diameter.
The leftover: drawings already paint the Y14.5
§1.8.2 **through-line diameter** when the kind is
``DIAMETER`` (#815; opposite-rim arrows, dimension
line through the axis). ``DIAMETRAL`` / ``RADIAL``
stay the #799 rim leader. This row authors that
through-line on an existing DIAMETRAL — the kind
is still ``DimensionKind.DIAMETER``, not a new
author switch. A cylinder stays live: any named
face that already carries a single-face
``DIAMETRAL`` (no ``to=``) can take the mark. A
linear location, an angle, a location stack
(``ORDINATE`` / ``BASELINE`` / ``CHAIN`` /
``ORIGIN``), a radial size, or a hole callout is
refused. The kind is refused when that last call
is already ``DIAMETER``. Not a redo of #1309
ordinate form, #1300 baseline form, #1295 chain
form, #1289 origin circle, #1252 diametral size
(the ``diametral=True`` flag), #1128 FCF diametral,
or #815 through-line overlay. DualBrep / CADFS
parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ThroughLineDiameterPlacement:
    """A Y14.5 through-line diameter the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as through-line diameter needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The opposite-rim span #815 paints through the axis."""
        return 'through-line diameter'
