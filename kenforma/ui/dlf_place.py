"""
kenforma.ui.dlf_place
=====================
What a Mark-as-diametral-form gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dlf_emit` turns it into
``DimensionKind.DIAMETRAL`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1339 wrote the radial leftover
(``DimensionKind.RADIAL``) after ANGULAR,
HOLE, DIAMETER, ORDINATE, BASELINE, CHAIN,
ORIGIN, every letter flag, the FCF size-form
duals, and the letter+furniture pairs were
already shipped. Discovery after that row:
every DeclaredDimension boolean flag already
has Mark-as chrome, the two-face location-form
kinds (ORIGIN / CHAIN / BASELINE / ORDINATE)
are shipped, through-line diameter is shipped,
hole callout is shipped, angular arc is
shipped, and radial is shipped. Walking unused
overlay kind-forms after #799 circular-leader
``RADIAL``: the leftover is the same #799 rim
leader when the kind is ``DIAMETRAL`` (rim
arrow + ``⌀`` prefix). ``RADIAL`` stays the
#799 rim leader with ``R``; ``DIAMETER`` stays
the #815 through-line; ``HOLE`` stays the #808
stack. This row authors that ``⌀``-prefix
circular leader on an existing RADIAL — the
kind is still ``DimensionKind.DIAMETRAL``, not
a new author switch. A cylinder stays live:
any named face that already carries a
single-face ``RADIAL`` (no ``to=``) can take
the mark. A linear location, an angle, a
location stack (``ORDINATE`` / ``BASELINE`` /
``CHAIN`` / ``ORIGIN``), a through-line
diameter, or a hole callout is refused. The
kind is refused when that last call is already
``DIAMETRAL``. Not a redo of #1339 radial,
#1331 angular arc, #1325 hole callout, #1319
through-line diameter, #1309 ordinate form,
#1300 baseline form, #1295 chain form, #1289
origin circle, #1252 diametral size
(the ``diametral=True`` flag), #1128 FCF
diametral, or #799 circular-leader overlay.
DualBrep / CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DiametralFormPlacement:
    """A Y14.5 circular-leader diameter the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as diametral form needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The rim-arrow diameter-prefix furniture #799 paints."""
        return 'diametral form'
