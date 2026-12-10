"""
kenforma.ui.dsz_place
=====================
What a Mark-as-diametral-size gesture asked for, as
a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dsz_emit` turns it into a
``diametral=True`` keyword on the last
``part.named_face(...).dimension`` that names that
face. The viewport is an editor for the file, so
this is the payload, not a second model.

#1128 wrote ``diametral=True`` on the last FCF
``ToleranceZone``. #1239 wrote the asymmetric
``plus=`` / ``minus=`` stamp on the last
``DeclaredDimension``. The leftover Planner lock:
Y14.5 **diametral size** (⌀) on that last
``DeclaredDimension``. The kernel already records
``DeclaredDimension.diametral``; Declare dimension
still writes the size without the mark unless the
author ticks ⌀. This chrome writes the size-form
prefix. A plate stays live: any named face that
already carries a ``.dimension`` can take the mark
when the kind is a size or angle (``LINEAR`` /
``RADIAL`` / ``DIAMETER`` / ``DIAMETRAL`` /
``ANGULAR``). A location stack or a hole callout
is refused. The flag is refused when that last
dimension already carries ``diametral=``.
``DIAMETER`` / ``DIAMETRAL`` already letter this
prefix; the flag does not double-letter. The
Drawings ⌀ furniture stays on Drawings; this
chrome does not claim that glyph. Not a redo of
#1128 Mark as diametral on FCF zone, or #1239
asymmetric plus/minus. DualBrep / CADFS parked;
Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DiametralSizePlacement:
    """A Y14.5 diametral-size flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as diametral size needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The size-form stamp this chrome authors — not the FCF zone."""
        return 'diametral size'
