"""
kenforma.ui.lnf_place
=====================
What a Mark-as-linear-form gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.lnf_emit` turns it into
``DimensionKind.LINEAR`` on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1348 wrote the diametral-form leftover
(``DimensionKind.DIAMETRAL``) after RADIAL,
ANGULAR, HOLE, DIAMETER, ORDINATE, BASELINE,
CHAIN, ORIGIN, every letter flag, the FCF
size-form duals, and the letter+furniture
pairs were already shipped. Discovery after
that row: every DeclaredDimension boolean
flag already has Mark-as chrome, the
two-face location-form kinds (ORIGIN /
CHAIN / BASELINE / ORDINATE) are shipped,
through-line diameter is shipped, hole
callout is shipped, angular arc is shipped,
radial is shipped, and diametral form is
shipped. Walking unused overlay kind-forms
after #799 circular-leader ``DIAMETRAL``:
the leftover is #776 offset-span when the
kind is ``LINEAR`` (sheet-style dimension
line off the features). ``ORIGIN`` stays
the same #776 offset span with the #846
open circle at the origin-end tip;
``CHAIN`` stays the #834 adjacent-feature
line; ``BASELINE`` stays the #830
shared-origin stack; ``ORDINATE`` stays
the #821 feature leader; ``DIAMETER``
stays the #815 through-line; ``HOLE``
stays the #808 stack; ``RADIAL`` /
``DIAMETRAL`` stay the #799 rim leader.
This row authors that offset span on an
existing two-face ``ORIGIN`` (needs
``to=``) — the kind is still
``DimensionKind.LINEAR``, not a new
author switch. A two-face location stays
live: any named face that already carries
an ``ORIGIN`` with ``to=`` can take the
mark. A circular size, an angle, a
location stack (``CHAIN`` / ``BASELINE``
/ ``ORDINATE``), a through-line diameter,
or a hole callout is refused. The kind is
refused when that last call is already
``LINEAR``. Not a redo of #1348 diametral
form, #1339 radial, #1331 angular arc,
#1325 hole callout, #1319 through-line
diameter, #1309 ordinate form, #1300
baseline form, #1295 chain form, #1289
origin circle, #1252 diametral size
(the ``diametral=True`` flag), #1128 FCF
diametral, #846 origin overlay, or #776
offset-span overlay. DualBrep / CADFS
parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LinearFormPlacement:
    """A Y14.5 offset-span linear location the user asked to write on a named face."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as linear form needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The offset-span furniture #776 paints."""
        return 'linear form'
