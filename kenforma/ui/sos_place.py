"""
kenforma.ui.sos_place
=====================
What a Mark-as-shared-origin-stack gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.sos_emit` turns it into
``DimensionKind.BASELINE`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1414 wrote the adjacent-feature-line leftover
(``DimensionKind.CHAIN``) after BASELINE,
#1407 wrote the origin-arrowhead leftover
after CHAIN, #1402 wrote the linear-span leftover
after ANGULAR, #1392 wrote the
circular-leader leftover after HOLE,
#1384 wrote the rim-leader leftover
after DIAMETER, #1379 wrote the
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
``ORIGIN`` (#1407 origin arrowhead);
baseline form's unused reverse (not
``BASELINE`` → ``LINEAR``, which stays
#1372 dimension line) is ``BASELINE`` →
``CHAIN`` (#1414 adjacent-feature line).
Next unused honest leftover is ordinate
form's unused reverse (not ``ORDINATE``
→ ``LINEAR``, which stays #1379
arrowed span): ``ORDINATE`` →
``BASELINE``. ``ORDINATE`` stays the #821
feature-to-value leader; ``BASELINE`` is
the #830 shared-origin stack (level
offset, inward arrows, absolute printed
value). ``LINEAR`` → ``BASELINE`` stays
#1300 baseline form; ``BASELINE`` →
``LINEAR`` stays #1372; ``ORDINATE`` →
``LINEAR`` stays #1379; ``BASELINE`` →
``CHAIN`` stays #1414; ``CHAIN`` →
``ORIGIN`` stays #1407. This row authors
that shared-origin stack on an existing
two-face ``ORDINATE`` (needs ``to=``) —
the kind is still
``DimensionKind.BASELINE``, not a new
author switch. A two-face location
stays live: any named face that already
carries an ``ORDINATE`` with ``to=`` can
take the mark. A circular size, an
angle, a different location stack
(``LINEAR`` / ``CHAIN`` / ``ORIGIN`` /
``BASELINE``), a through-line diameter,
or a hole callout is refused. The kind
is refused when that last call is
already ``BASELINE``. Not a redo of
#1414 adjacent-feature line (BASELINE →
CHAIN), #1407 origin arrowhead (CHAIN →
ORIGIN), #1402 linear span (ANGULAR →
LINEAR), #1392 circular leader, #1384
rim leader, #1379 arrowed span
(ORDINATE → LINEAR), #1372 dimension
line (BASELINE → LINEAR), #1364 offset
span (CHAIN → LINEAR), #1353 linear form
(ORIGIN → LINEAR), #1348 diametral form,
#1339 radial, #1331 angular arc, #1325
hole callout, #1319 through-line
diameter, #1309 ordinate form (LINEAR →
ORDINATE), #1300 baseline form (LINEAR →
BASELINE), #1295 chain form, #1289
origin circle, #1252 diametral size,
#1128 FCF diametral, #846 origin overlay,
#834 chain overlay, #830 baseline
overlay, or #821 ordinate overlay.
DualBrep / CADFS parked; Decision 9
held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SharedOriginStackPlacement:
    """A Y14.5 shared-origin stack the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as shared-origin stack needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The shared-origin stack #830 paints."""
        return 'shared-origin stack'
