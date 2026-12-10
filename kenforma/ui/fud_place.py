"""
kenforma.ui.fud_place
=====================
What a Mark-as-FCF-unequally-disposed gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.fud_emit` turns it into an
``unequally_disposed=True`` keyword on the last
``part.named_face(...).tolerance`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1074 wrote named-face ``unequally_disposed=True`` from
a right-click so a size or angle can carry the Y14.5
unequally-disposed note. The leftover Planner lock: the
same flag on ``NamedFace.tolerance`` — FCF / tolerance
authoring. This row writes ``unequally_disposed=True``
on the last tolerance. Declare tolerance still writes
the frame without the flag. D7 FCF-cell Ⓤ already
ships (#1156); this chrome does not claim that glyph.
The flag composes with the furniture the call already
uses — ``datums=``, ``composite=``, ``tangent_plane=True``,
``translation=True``, and the rest — and is refused when
the face has no tolerance yet, or when the last
tolerance already carries ``unequally_disposed=``.
Mark as unequally disposed (#1074, size-or-angle),
Mark as unequally disposed offset (#1154), and
Mark as FCF translation (#1085) are not this row.
DualBrep / CADFS parked; Decision 9 held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FcfUnequallyDisposedPlacement:
    """A Y14.5 FCF/tolerance unequally-disposed flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as FCF unequally disposed needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'unequally_disposed'
