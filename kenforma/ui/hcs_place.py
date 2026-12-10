"""
kenforma.ui.hcs_place
=====================
What a Mark-as-hole-callout gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.hcs_emit` turns it into
``DimensionKind.HOLE`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1319 wrote the through-line-diameter leftover
(``DimensionKind.DIAMETER``) after ORDINATE,
BASELINE, CHAIN, ORIGIN, every letter flag, the
FCF size-form duals, and the letter+furniture
pairs were already shipped. Discovery after that
row: every DeclaredDimension boolean flag already
has Mark-as chrome, the two-face location-form
kinds (ORIGIN / CHAIN / BASELINE / ORDINATE) are
shipped, and through-line diameter is shipped.
Walking unused overlay kind-forms backward from
#815 through-line: next is #808 hole-callout
stack. The leftover: drawings already paint the
Y14.5 **hole-callout stack** when the kind is
``HOLE`` (#808; rim arrow + ``format_hole_callout``
on ``Part.hole`` walls). ``DIAMETRAL`` stays the
#799 rim leader; ``DIAMETER`` stays the #815
through-line. This row authors that stack on an
existing DIAMETRAL — the kind is still
``DimensionKind.HOLE``, not a new author switch.
A cylinder stays live: any named face that
already carries a single-face ``DIAMETRAL``
(no ``to=``) can take the mark. A linear
location, an angle, a location stack
(``ORDINATE`` / ``BASELINE`` / ``CHAIN`` /
``ORIGIN``), a radial size, a through-line
diameter, or an already-HOLE call is refused.
The overlay still omits the stack on a bare
cylinder (no ``hole_kind``) rather than invent
one — same as the sheet. Not a redo of #1319
through-line diameter, #1309 ordinate form,
#1300 baseline form, #1295 chain form, #1289
origin circle, #1252 diametral size
(the ``diametral=True`` flag), #1128 FCF
diametral, Place hole, Mark as thru /
counterbore / countersink / spotface, or #808
hole-callout overlay. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HoleCalloutPlacement:
    """A Y14.5 hole-callout stack the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as hole callout needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The stacked callout #808 paints from wizard stamps."""
        return 'hole callout'
