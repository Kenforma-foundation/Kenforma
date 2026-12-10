"""
kenforma.ui.avg_place
=====================
What a Mark-as-average gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.avg_emit` turns it into a
``average=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1110 wrote named-face ``unit_basis=True`` on the last
size or location ``.dimension`` so a Y14.5 unit-basis
size or location could be authored. The leftover
Planner lock: Y14.5 **average** (AVG) — a size or
location specified as an average. The kernel
has no other AVG authoring form; this chrome writes
the flag on the last size or location ``.dimension``.
Declare dimension still writes the size without
the mark. ``reference=`` is refused —
informational parentheses are not an average
size. An angle is refused — average comes
from a size or location, not an included angle.
The flag is refused when the last dimension already
carries ``average=``. The Drawings average
furniture stays on Drawings Wave 177; this chrome
does not claim that glyph.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class AveragePlacement:
    """A Y14.5 average flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as average needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'average'
