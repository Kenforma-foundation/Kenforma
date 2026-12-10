"""
kenforma.ui.sth_place
=====================
What a Mark-as-ST-hexagon gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.sth_emit` turns it into a
``statistical=True`` keyword on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#887 wrote named-face ``statistical=True`` from a
right-click so the #883 ``ST`` letters paint.
#1013 wrote the CF hexagon furniture leftover
that cites the same elongated-hexagon grammar.
The leftover after #1274 MMC / LMC size: every
``DeclaredDimension`` letter flag already has
Mark-as chrome, and the FCF size-form duals
(diametral / MMC / LMC) are shipped. Drawings
already paint the Y14.5 §2.17 **hexagonal
enclosure around ST** when ``statistical=True``
(#883; ``ROLE_STATISTICAL``, pointed ends,
0.8 mm pad along the letters / 0.4 mm pad
above and below — the grammar #1013 copied
for CF). #887 already writes that same flag
for the ``ST`` note. This row authors the
hexagon furniture — the flag is still
``statistical=``, not a new author switch,
and not the ``ST`` letters alone. Declare
dimension still writes the size without the
hexagon. The mark needs a plus-minus band
and is refused when that last dimension
already carries ``statistical=``. Not a redo
of #887 Mark as ST, #1013 CF hexagon,
#1274 MMC / LMC size, #1252 diametral size,
#1122 FCF MMC / LMC, or #1128 FCF diametral.
DualBrep / CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StatisticalHexagonPlacement:
    """A Y14.5 ST hexagon the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as ST hexagon needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The elongated hexagon #883 paints around ST."""
        return 'ST hexagon'
