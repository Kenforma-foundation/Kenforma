"""
kenforma.ui.ori_place
=====================
What a Mark-as-origin-circle gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ori_emit` turns it into
``DimensionKind.ORIGIN`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1285 wrote the ST hexagon furniture leftover
(``statistical=True``) after every letter flag and
the FCF size-form duals were already shipped.
Discovery after that row: every DeclaredDimension
boolean flag already has Mark-as chrome, the
letter+furniture pairs (CF hexagon, ST hexagon,
leader-elbow, double-circle, between A/B) are
shipped, and Declare dimension still omits
``ORIGIN``. The leftover: drawings already paint
the Y14.5 §1.8.12 **dimension-origin circle**
when the kind is ``ORIGIN`` (#846; open circle
in place of the origin-end arrowhead, same
offset-span furniture as ``LINEAR``). This row
authors that circle — the kind is still
``DimensionKind.ORIGIN``, not a new author
switch. A plate stays live: any named face that
already carries a two-face ``LINEAR`` (with
``to=``) can take the mark. A size, an angle, a
location stack (``ORDINATE`` / ``BASELINE`` /
``CHAIN``), or a hole callout is refused. The
kind is refused when that last call is already
``ORIGIN``. Not a redo of #1285 ST hexagon,
#1274 MMC / LMC size, #887 Mark as ST, or
#1013 CF hexagon. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OriginCirclePlacement:
    """A Y14.5 origin circle the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as origin circle needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The open circle #846 paints at the origin-end tip."""
        return 'origin circle'
