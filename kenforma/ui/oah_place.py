"""
kenforma.ui.oah_place
=====================
What a Mark-as-origin-arrowhead gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.oah_emit` turns it into
``DimensionKind.ORIGIN`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1402 wrote the linear-span leftover
(``DimensionKind.LINEAR``) after ANGULAR,
#1392 wrote the circular-leader leftover
after HOLE, #1384 wrote the rim-leader
leftover after DIAMETER, #1379 wrote the
arrowed-span leftover after ORDINATE,
#1372 wrote the dimension-line leftover
after BASELINE, #1364 wrote the
offset-span leftover after CHAIN, and
#1353 wrote linear form after ORIGIN.
Discovery after that row: every
DeclaredDimension boolean flag already
has Mark-as chrome, every
``DimensionKind`` already has a Mark-as
kind rewrite, and the two same-overlay
pairs (ORIGIN ↔ LINEAR on #776; RADIAL ↔
DIAMETRAL on #799) plus every specialized
→ generic reverse are closed — including
angular arc's reverse (#1402). Walking
unused sibling reverse kind-forms in the
same order the forward series shipped:
origin circle has no previous specialized
kind; chain form's unused reverse (not
``CHAIN`` → ``LINEAR``, which stays
#1364 offset span) is ``CHAIN`` →
``ORIGIN``. ``CHAIN`` stays the #834
adjacent-feature line; ``ORIGIN`` is the
#846 origin arrowhead (open circle at
the origin-end tip). ``LINEAR`` →
``ORIGIN`` stays #1289 origin circle;
``ORIGIN`` → ``LINEAR`` stays #1353
linear form; ``CHAIN`` → ``LINEAR``
stays #1364. This row authors that
origin arrowhead on an existing
two-face ``CHAIN`` (needs ``to=``) —
the kind is still
``DimensionKind.ORIGIN``, not a new
author switch. A two-face location
stays live: any named face that already
carries a ``CHAIN`` with ``to=`` can
take the mark. A circular size, an
angle, a different location stack
(``LINEAR`` / ``ORDINATE`` /
``BASELINE`` / ``ORIGIN``), a
through-line diameter, or a hole
callout is refused. The kind is
refused when that last call is already
``ORIGIN``. Not a redo of #1402
linear span (ANGULAR → LINEAR), #1392
circular leader, #1384 rim leader,
#1379 arrowed span, #1372 dimension
line, #1364 offset span (CHAIN →
LINEAR), #1353 linear form (ORIGIN →
LINEAR), #1348 diametral form, #1339
radial, #1331 angular arc, #1325 hole
callout, #1319 through-line diameter,
#1309 ordinate form, #1300 baseline
form, #1295 chain form (LINEAR →
CHAIN), #1289 origin circle (LINEAR →
ORIGIN), #1252 diametral size, #1128
FCF diametral, #846 origin overlay, or
#834 chain overlay. DualBrep / CADFS
parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OriginArrowheadPlacement:
    """A Y14.5 origin-arrowhead location the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as origin arrowhead needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The origin-arrowhead furniture #846 paints."""
        return 'origin arrowhead'
