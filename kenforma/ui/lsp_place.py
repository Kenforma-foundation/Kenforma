"""
kenforma.ui.lsp_place
=====================
What a Mark-as-linear-span gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.lsp_emit` turns it into
``DimensionKind.LINEAR`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1392 wrote the circular-leader leftover
(``DimensionKind.DIAMETRAL``) after HOLE,
#1384 wrote the rim-leader leftover after
DIAMETER, #1379 wrote the arrowed-span
leftover after ORDINATE, #1372 wrote the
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
through-line diameter's reverse plus
hole callout's reverse are closed.
Walking unused reverse kind-forms in
the same order the forward series
shipped: origin circle's reverse is
linear form (#1353); chain form's
reverse is offset span (#1364);
baseline form's reverse is dimension
line (#1372); ordinate form's reverse
is arrowed span (#1379); through-line
diameter's reverse is rim leader
(#1384); hole callout's reverse is
circular leader (#1392). Next unused
honest reverse is angular arc's reverse
— ``ANGULAR`` → ``LINEAR``. ``ANGULAR``
stays the #806 vertex-rays arc (Y14.5
§1.8.1); ``LINEAR`` is the #776 offset
span (arrowed linear span off the
features). #1331 already rewrites
LINEAR → ANGULAR leaving the author's
numeric token; this row is that kind
rewrite the other way — the overlay
consumes the kind, not a unit
conversion. ``ORDINATE`` → ``LINEAR``
stays #1379 arrowed span; ``BASELINE``
stays #1372; ``CHAIN`` stays #1364;
``ORIGIN`` stays #1353; ``HOLE`` stays
#1392; ``DIAMETER`` stays #1384;
``RADIAL`` → ``DIAMETRAL`` stays #1348.
This row authors that linear span on
an existing two-face ``ANGULAR`` (needs
``to=``) — the kind is still
``DimensionKind.LINEAR``, not a new
author switch. A two-face location
stays live: any named face that already
carries an ``ANGULAR`` with ``to=`` can
take the mark. A circular size, a
location stack (``ORDINATE`` /
``BASELINE`` / ``CHAIN`` / ``ORIGIN``),
a through-line diameter, or a hole
callout is refused. The kind is
refused when that last call is already
``LINEAR``. Not a redo of #1392
circular leader (HOLE → DIAMETRAL),
#1384 rim leader (DIAMETER →
DIAMETRAL), #1379 arrowed span
(ORDINATE → LINEAR), #1372 dimension
line, #1364 offset span, #1353 linear
form, #1348 diametral form, #1339
radial, #1331 angular arc, #1325 hole
callout, #1319 through-line diameter,
#1309 ordinate form, #1300 baseline
form, #1295 chain form, #1289 origin
circle, #1252 diametral size, #1128
FCF diametral, #806 angular-arc
overlay, or #776 offset-span overlay.
DualBrep / CADFS parked; Decision 9
held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LinearSpanPlacement:
    """A Y14.5 linear-span location the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as linear span needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The linear-span furniture #776 paints."""
        return 'linear span'
