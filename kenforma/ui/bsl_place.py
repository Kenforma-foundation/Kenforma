"""
kenforma.ui.bsl_place
=====================
What a Mark-as-baseline-form gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.bsl_emit` turns it into
``DimensionKind.BASELINE`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1295 wrote the chain-form leftover
(``DimensionKind.CHAIN``) after ORIGIN and every
letter flag, the FCF size-form duals, and the
letter+furniture pairs were already shipped.
Discovery after that row: every DeclaredDimension
boolean flag already has Mark-as chrome, ORIGIN
and CHAIN are shipped, and Declare already offers
``BASELINE`` as a *new* dimension. The leftover:
drawings already paint the Y14.5 §1.8.15 **baseline
form** when the kind is ``BASELINE`` (#830;
shared-origin stack, inward arrows, absolute
printed value; no sheet ``BaselineDimension`` class
yet — the same "no sheet class" leftover class as
CHAIN / ORIGIN). §1.8.13 nX / TYP / EQ SP already
have flags. §1.8.14 chain shipped in #1295. This
row authors that shared-origin stack on an existing
LINEAR — the kind is still ``DimensionKind.BASELINE``,
not a new author switch. A plate stays live: any
named face that already carries a two-face
``LINEAR`` (with ``to=``) can take the mark. A
size, an angle, a location stack (``ORDINATE`` /
``CHAIN`` / ``ORIGIN``), or a hole callout is
refused. The kind is refused when that last call
is already ``BASELINE``. Not a redo of #1295
chain form, #1289 origin circle, #834 chain
overlay, or #830 baseline overlay. DualBrep /
CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BaselineFormPlacement:
    """A Y14.5 baseline form the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as baseline form needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The shared-origin stack #830 paints from one origin."""
        return 'baseline form'
