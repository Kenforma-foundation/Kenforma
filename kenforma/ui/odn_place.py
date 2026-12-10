"""
kenforma.ui.odn_place
=====================
What a Mark-as-ordinate-form gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.odn_emit` turns it into
``DimensionKind.ORDINATE`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1300 wrote the baseline-form leftover
(``DimensionKind.BASELINE``) after CHAIN, ORIGIN,
every letter flag, the FCF size-form duals, and
the letter+furniture pairs were already shipped.
Discovery after that row: every DeclaredDimension
boolean flag already has Mark-as chrome, ORIGIN,
CHAIN, and BASELINE are shipped, and Declare
already offers ``ORDINATE`` as a *new* dimension.
The leftover: drawings already paint the Y14.5
§1.8.16 **ordinate form** when the kind is
``ORDINATE`` (#821; feature leader, no arrow, no
dimension line, absolute printed value). §1.8.13
nX / TYP / EQ SP already have flags. §1.8.14
chain shipped in #1295. §1.8.15 baseline shipped
in #1300. This row authors that ordinate stack on
an existing LINEAR — the kind is still
``DimensionKind.ORDINATE``, not a new author
switch. A plate stays live: any named face that
already carries a two-face ``LINEAR`` (with
``to=``) can take the mark. A size, an angle, a
location stack (``BASELINE`` / ``CHAIN`` /
``ORIGIN``), or a hole callout is refused. The
kind is refused when that last call is already
``ORDINATE``. Not a redo of #1300 baseline form,
#1295 chain form, #1289 origin circle, or #821
ordinate overlay. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OrdinateFormPlacement:
    """A Y14.5 ordinate form the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as ordinate form needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The feature-to-value leader #821 paints with no arrow."""
        return 'ordinate form'
