"""
kenforma.ui.rad_place
=====================
What a Mark-as-radial gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.rad_emit` turns it into
``DimensionKind.RADIAL`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1331 wrote the angular-arc leftover
(``DimensionKind.ANGULAR``) after HOLE,
DIAMETER, ORDINATE, BASELINE, CHAIN, ORIGIN,
every letter flag, the FCF size-form duals, and
the letter+furniture pairs were already shipped.
Discovery after that row: every DeclaredDimension
boolean flag already has Mark-as chrome, the
two-face location-form kinds (ORIGIN / CHAIN /
BASELINE / ORDINATE) are shipped, through-line
diameter is shipped, hole callout is shipped, and
angular arc is shipped. Walking unused overlay
kind-forms backward from #806 angular-arc: next
is #799 circular leader. The leftover: drawings
already paint the Y14.5 §1.8.2 **circular
leader** when the kind is ``RADIAL`` (#799; rim
arrow + ``R`` prefix). ``DIAMETRAL`` stays the
#799 rim leader with ``⌀``; ``DIAMETER`` stays
the #815 through-line; ``HOLE`` stays the #808
stack. This row authors that ``R``-prefix
circular leader on an existing DIAMETRAL — the
kind is still ``DimensionKind.RADIAL``, not a new
author switch. A cylinder stays live: any named
face that already carries a single-face
``DIAMETRAL`` (no ``to=``) can take the mark. A
linear location, an angle, a location stack
(``ORDINATE`` / ``BASELINE`` / ``CHAIN`` /
``ORIGIN``), a through-line diameter, or a hole
callout is refused. The kind is refused when that
last call is already ``RADIAL``. Not a redo of
#1331 angular arc, #1325 hole callout, #1319
through-line diameter, #1309 ordinate form,
#1300 baseline form, #1295 chain form, #1289
origin circle, #1252 diametral size
(the ``diametral=True`` flag), #1128 FCF
diametral, or #799 circular-leader overlay.
DualBrep / CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class RadialPlacement:
    """A Y14.5 circular-leader radius the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as radial needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The rim-arrow R-prefix furniture #799 paints."""
        return 'radial'
