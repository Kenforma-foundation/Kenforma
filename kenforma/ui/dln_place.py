"""
kenforma.ui.dln_place
=====================
What a Mark-as-dimension-line gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dln_emit` turns it into
``DimensionKind.LINEAR`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1364 wrote the offset-span leftover
(``DimensionKind.LINEAR``) after CHAIN,
and #1353 wrote linear form after ORIGIN.
Discovery after that row: every
DeclaredDimension boolean flag already
has Mark-as chrome, every
``DimensionKind`` already has a Mark-as
kind rewrite, and the two same-overlay
pairs (ORIGIN ↔ LINEAR on #776; RADIAL ↔
DIAMETRAL on #799) plus chain form's
reverse are closed. Walking unused
reverse kind-forms in the same order the
forward series shipped: origin circle's
reverse is linear form (#1353); chain
form's reverse is offset span (#1364).
Next unused honest reverse is baseline
form's reverse — ``BASELINE`` →
``LINEAR``. ``BASELINE`` stays the #830
shared-origin stack; ``LINEAR`` is the
#776 offset span (sheet-style dimension
line off the features). ``ORIGIN`` stays
#1353 (circle becomes an arrowhead on
the same #776 span); ``CHAIN`` stays
#1364 (adjacent-feature line becomes the
same #776 span); ``ORDINATE`` stays the
#821 feature leader; an angle is refused
(degrees are not millimetres). This row
authors that dimension line on an
existing two-face ``BASELINE`` (needs
``to=``) — the kind is still
``DimensionKind.LINEAR``, not a new
author switch. A two-face location stays
live: any named face that already carries
a ``BASELINE`` with ``to=`` can take the
mark. A circular size, an angle, an
origin, a chain, an ordinate, a
through-line diameter, or a hole callout
is refused. The kind is refused when that
last call is already ``LINEAR``. Not a
redo of #1364 offset span (CHAIN →
LINEAR on the same #776 span), #1353
linear form (ORIGIN → LINEAR), #1348
diametral form, #1339 radial, #1331
angular arc, #1325 hole callout, #1319
through-line diameter, #1309 ordinate
form, #1300 baseline form, #1295 chain
form, #1289 origin circle, #1252
diametral size, #1128 FCF diametral,
#830 baseline overlay, or #776
offset-span overlay. DualBrep / CADFS
parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DimensionLinePlacement:
    """A Y14.5 dimension-line linear location the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as dimension line needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The dimension-line furniture #776 paints."""
        return 'dimension line'
