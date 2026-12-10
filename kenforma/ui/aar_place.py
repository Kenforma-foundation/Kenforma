"""
kenforma.ui.aar_place
=====================
What a Mark-as-angular-arc gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.aar_emit` turns it into
``DimensionKind.ANGULAR`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1325 wrote the hole-callout leftover
(``DimensionKind.HOLE``) after DIAMETER,
ORDINATE, BASELINE, CHAIN, ORIGIN, every
letter flag, the FCF size-form duals, and the
letter+furniture pairs were already shipped.
Discovery after that row: every DeclaredDimension
boolean flag already has Mark-as chrome, the
two-face location-form kinds (ORIGIN / CHAIN /
BASELINE / ORDINATE) are shipped, through-line
diameter is shipped, and hole callout is
shipped. Walking unused overlay kind-forms
backward from #808 hole-callout: next is #806
angular-arc. The leftover: drawings already
paint the Y14.5 §1.8.1 **angular arc** when the
kind is ``ANGULAR`` (#806; vertex + rays +
tessellated arc + tangent arrows). ``LINEAR``
stays the #776 offset span; location stacks
stay ORDINATE / BASELINE / CHAIN / ORIGIN.
This row authors that arc on an existing
LINEAR — the kind is still
``DimensionKind.ANGULAR``, not a new author
switch. A plate stays live: any named face that
already carries a two-face ``LINEAR`` (with
``to=``) can take the mark. A size, a location
stack (``ORDINATE`` / ``BASELINE`` / ``CHAIN``
/ ``ORIGIN``), a circular size, a through-line
diameter, or a hole callout is refused. The
kind is refused when that last call is already
``ANGULAR``. Parallel faces omit the arc
rather than invent a chord — same as the
overlay. Not a redo of #1325 hole callout,
#1319 through-line diameter, #1309 ordinate
form, #1300 baseline form, #1295 chain form,
#1289 origin circle, or #806 angular-arc
overlay. DualBrep / CADFS parked; Decision 9
held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AngularArcPlacement:
    """A Y14.5 angular arc the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as angular arc needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The vertex-rays-arc furniture #806 paints."""
        return 'angular arc'
