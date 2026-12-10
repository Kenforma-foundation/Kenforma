"""
kenforma.ui.ub_place
====================
What a Mark-as-unit-basis gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ub_emit` turns it into a
``unit_basis=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1104 wrote named-face ``derived=True`` on the last
size or location ``.dimension`` so a Y14.5 derived
feature could be authored. The leftover Planner
lock: Y14.5 **unit basis** (UB) — a size or location
specified per unit of length or area. The kernel
has no other UB authoring form; this chrome writes
the flag on the last size or location ``.dimension``.
Declare dimension still writes the size without
the mark. ``reference=`` is refused —
informational parentheses are not a unit-basis
size. An angle is refused — unit basis comes
from a size or location, not an included angle.
The flag is refused when the last dimension already
carries ``unit_basis=``. The Drawings unit-basis
furniture stays on Drawings Wave 176; this chrome
does not claim that glyph.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class UnitBasisPlacement:
    """A Y14.5 unit-basis flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as unit-basis needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'unit_basis'
