"""
kenforma.ui.chn_place
=====================
What a Mark-as-chain-form gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.chn_emit` turns it into
``DimensionKind.CHAIN`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1289 wrote the origin-circle leftover
(``DimensionKind.ORIGIN``) after every letter flag,
the FCF size-form duals, and the letter+furniture
pairs were already shipped. Discovery after that
row: every DeclaredDimension boolean flag already
has Mark-as chrome, ORIGIN (the only kind Declare
dimension omits) is shipped, and Declare already
offers ``CHAIN`` as a *new* dimension. The leftover:
drawings already paint the Y14.5 §1.8.14 **chain
form** when the kind is ``CHAIN`` (#834; end-to-end
siblings at one offset, incremental value, no sheet
``ChainDimension`` class yet — the same "no sheet
class" leftover class as ORIGIN). §1.8.13 nX / TYP /
EQ SP already have flags. This row authors that
adjacent-feature line on an existing LINEAR — the
kind is still ``DimensionKind.CHAIN``, not a new
author switch. A plate stays live: any named face
that already carries a two-face ``LINEAR`` (with
``to=``) can take the mark. A size, an angle, a
location stack (``ORDINATE`` / ``BASELINE`` /
``ORIGIN``), or a hole callout is refused. The
kind is refused when that last call is already
``CHAIN``. Not a redo of #1289 origin circle,
#1285 ST hexagon, #846 origin overlay, or #834
chain overlay. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ChainFormPlacement:
    """A Y14.5 chain form the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as chain form needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The adjacent-feature line #834 paints at one offset."""
        return 'chain form'
