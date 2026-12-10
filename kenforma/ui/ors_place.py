"""
kenforma.ui.ors_place
=====================
What a Mark-as-opposite-rim-span gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ors_emit` turns it into
``DimensionKind.DIAMETER`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1423 wrote the shared-origin-stack leftover
(``DimensionKind.BASELINE``) after ORDINATE,
#1414 wrote the adjacent-feature-line leftover
after BASELINE, #1407 wrote the origin-arrowhead
leftover after CHAIN, #1402 wrote the
linear-span leftover after ANGULAR, #1392
wrote the circular-leader leftover after HOLE,
#1384 wrote the rim-leader leftover after
DIAMETER, #1379 wrote the arrowed-span leftover
after ORDINATE, #1372 wrote the dimension-line
leftover after BASELINE, #1364 wrote the
offset-span leftover after CHAIN, and #1353
wrote linear form after ORIGIN. Discovery after
that row: every DeclaredDimension boolean flag
already has Mark-as chrome, every
``DimensionKind`` already has a Mark-as kind
rewrite, and the two same-overlay pairs
(ORIGIN ↔ LINEAR on #776; RADIAL ↔ DIAMETRAL
on #799) plus every specialized → generic
reverse are closed — including angular arc's
reverse (#1402). Walking unused sibling reverse
kind-forms in the same order the forward series
shipped: origin circle has no previous
specialized kind; chain form's unused reverse
(not ``CHAIN`` → ``LINEAR``, which stays #1364
offset span) is ``CHAIN`` → ``ORIGIN`` (#1407
origin arrowhead); baseline form's unused
reverse (not ``BASELINE`` → ``LINEAR``, which
stays #1372 dimension line) is ``BASELINE`` →
``CHAIN`` (#1414 adjacent-feature line);
ordinate form's unused reverse (not
``ORDINATE`` → ``LINEAR``, which stays #1379
arrowed span) is ``ORDINATE`` → ``BASELINE``
(#1423 shared-origin stack). Through-line
diameter's unused reverse is not
``DIAMETER`` → ``ORDINATE`` (a single-face
circular size is not a two-face location —
that rewrite would invent ``to=``).
``DIAMETER`` → ``DIAMETRAL`` stays #1384 rim
leader. Through-line diameter is the first
circular specialized kind (no previous circular
specialized kind). Next unused honest leftover
is hole callout's unused reverse (not
``HOLE`` → ``DIAMETRAL``, which stays #1392
circular leader): ``HOLE`` → ``DIAMETER``.
``HOLE`` stays the #808 hole-callout stack;
``DIAMETER`` is the #815 opposite-rim span
(opposite-rim arrows, dimension line through
the axis, ``⌀`` prefix). ``DIAMETRAL`` →
``DIAMETER`` stays #1319 through-line diameter;
``HOLE`` → ``DIAMETRAL`` stays #1392;
``DIAMETER`` → ``DIAMETRAL`` stays #1384;
``DIAMETRAL`` → ``HOLE`` stays #1325. This row
authors that opposite-rim span on an existing
single-face ``HOLE`` (no ``to=``) — the kind
is still ``DimensionKind.DIAMETER``, not a new
author switch. A cylinder stays live: any
named face that already carries a single-face
``HOLE`` without ``to=`` can take the mark. A
linear location, an angle, a location stack
(``LINEAR`` / ``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN``), a radial size, a
diametral rim leader, or a through-line
already marked is refused. The kind is refused
when that last call is already ``DIAMETER``.
Not a redo of #1423 shared-origin stack
(ORDINATE → BASELINE), #1414 adjacent-feature
line (BASELINE → CHAIN), #1407 origin
arrowhead (CHAIN → ORIGIN), #1402 linear span
(ANGULAR → LINEAR), #1392 circular leader
(HOLE → DIAMETRAL), #1384 rim leader
(DIAMETER → DIAMETRAL), #1379 arrowed span,
#1372 dimension line, #1364 offset span,
#1353 linear form, #1348 diametral form,
#1339 radial, #1331 angular arc, #1325 hole
callout (DIAMETRAL → HOLE), #1319 through-line
diameter (DIAMETRAL → DIAMETER), #1309
ordinate form, #1300 baseline form, #1295
chain form, #1289 origin circle, #1252
diametral size, #1128 FCF diametral, #815
through-line overlay, or #808 hole-callout
overlay. DualBrep / CADFS parked; Decision 9
held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OppositeRimSpanPlacement:
    """A Y14.5 opposite-rim span the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as opposite-rim span needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The opposite-rim through-line #815 paints."""
        return 'opposite-rim span'
