"""
kenforma.ui.crl_place
=====================
What a Mark-as-circular-leader gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.crl_emit` turns it into
``DimensionKind.DIAMETRAL`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1384 wrote the rim-leader leftover
(``DimensionKind.DIAMETRAL``) after DIAMETER,
#1379 wrote the arrowed-span leftover
after ORDINATE, #1372 wrote the
dimension-line leftover after BASELINE,
#1364 wrote the offset-span leftover
after CHAIN, and #1353 wrote linear
form after ORIGIN. Discovery after that
row: every DeclaredDimension boolean
flag already has Mark-as chrome, every
``DimensionKind`` already has a Mark-as
kind rewrite, and the two same-overlay
pairs (ORIGIN ↔ LINEAR on #776; RADIAL ↔
DIAMETRAL on #799) plus chain form's
reverse plus baseline form's reverse
plus ordinate form's reverse plus
through-line diameter's reverse are
closed. Walking unused reverse
kind-forms in the same order the
forward series shipped: origin circle's
reverse is linear form (#1353); chain
form's reverse is offset span (#1364);
baseline form's reverse is dimension
line (#1372); ordinate form's reverse
is arrowed span (#1379); through-line
diameter's reverse is rim leader
(#1384). Next unused honest reverse is
hole callout's reverse —
``HOLE`` → ``DIAMETRAL``.
``HOLE`` stays the #808 hole-callout
stack (rim arrow + ``format_hole_callout``);
``DIAMETRAL`` is the #799 circular
leader (rim arrow + ``⌀`` prefix).
``DIAMETER`` → ``DIAMETRAL`` stays #1384
rim leader (through-line becomes a rim
leader); ``RADIAL`` → ``DIAMETRAL``
stays #1348 diametral form (same #799
overlay, ``R`` becomes ``⌀``); an angle
is refused (degrees are not
millimetres). This row authors that
circular leader on an existing
single-face ``HOLE`` (no ``to=``) —
the kind is still
``DimensionKind.DIAMETRAL``, not a new
author switch. A cylinder stays live:
any named face that already carries a
single-face ``HOLE`` (no ``to=``)
can take the mark. A linear location,
an angle, a location stack
(``ORDINATE`` / ``BASELINE`` / ``CHAIN``
/ ``ORIGIN``), a through-line diameter,
or a radial size is refused. The kind
is refused when that last call is
already ``DIAMETRAL``. Not a redo of
#1384 rim leader (DIAMETER →
DIAMETRAL), #1379 arrowed span
(ORDINATE → LINEAR), #1372 dimension
line, #1364 offset span, #1353 linear
form, #1348 diametral form (RADIAL →
DIAMETRAL), #1339 radial, #1331
angular arc, #1325 hole callout,
#1319 through-line diameter, #1309
ordinate form, #1300 baseline form,
#1295 chain form, #1289 origin
circle, #1252 diametral size, #1128
FCF diametral, #808 hole-callout
overlay, or #799 circular-leader
overlay. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CircularLeaderPlacement:
    """A Y14.5 circular-leader circular size the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as circular leader needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The rim-arrow diameter-prefix furniture #799 paints."""
        return 'circular leader'
