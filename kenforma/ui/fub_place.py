"""
kenforma.ui.fub_place
=====================
What a Mark-as-FCF-unit-basis gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.fub_emit` turns it into a
``unit_basis=True`` keyword on the last
``part.named_face(...).tolerance`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1110 wrote named-face ``unit_basis=True`` from a
right-click so a size or location can carry the Y14.5
unit-basis note. The leftover Planner lock: the
same flag on ``NamedFace.tolerance`` — FCF / tolerance
authoring. This row writes ``unit_basis=True`` on
the last tolerance. Declare tolerance still writes
the frame without the flag. Drawings D7 FCF
unit-basis furniture is the sibling seat; this
chrome does not claim that glyph. The flag composes
with the furniture the call already uses —
``datums=``, ``composite=``, ``translation=True``,
``unequally_disposed=True``, ``tangent_plane=True``,
``derived=True``, and the rest — and is refused
when the face has no tolerance yet, or when the
last tolerance already carries ``unit_basis=``.
Mark as unit-basis (#1110, size-or-location) and
Mark as FCF derived (#1179) are not this row.
DualBrep / CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FcfUnitBasisPlacement:
    """A Y14.5 FCF/tolerance unit-basis flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as FCF unit-basis needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'unit_basis'
