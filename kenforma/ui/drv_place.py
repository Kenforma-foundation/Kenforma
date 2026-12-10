"""
kenforma.ui.drv_place
=====================
What a Mark-as-derived gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.drv_emit` turns it into a
``derived=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1097 wrote named-face ``basic=True`` on the last
size or location ``.dimension`` so Y14.5 §1.3.23
theoretically exact could be authored. The leftover
Planner lock: Y14.5 **derived feature** — the axis,
median plane, or center point obtained from a size
or location. ``NamedFace.tolerance`` does not take
``derived=`` (this chrome authors the size/location
sibling); the pattern writes the flag on the last
size or location ``.dimension``. Declare dimension
still writes the size without the mark.
``reference=`` is refused — informational
parentheses are not a feature to derive from.
An angle is refused — derived features come from
a size or location, not an included angle. The
flag is refused when the last dimension already
carries ``derived=``. Mark as unit-basis
(Y14.5 unit basis / UB) is not this
row. The Drawings derived-feature
furniture stays on Drawings Wave 175; this chrome
does not claim that glyph.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class DerivedPlacement:
    """A Y14.5 derived-feature flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as derived needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'derived'
