"""
kenforma.ui.ftp_place
=====================
What a Mark-as-FCF-tangent-plane gesture asked
for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ftp_emit` turns it into a
``tangent_plane=True`` keyword on the last
``part.named_face(...).tolerance`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1069 wrote named-face ``tangent_plane=True`` from a
right-click so a size or angle can carry the Y14.5
tangent-plane note. The leftover Planner lock: the
same flag on ``NamedFace.tolerance`` — FCF / tolerance
authoring. This row writes ``tangent_plane=True`` on
the last tolerance. Declare tolerance still writes
the frame without the flag. Drawings D7 FCF
tangent-plane furniture is the sibling seat; this
chrome does not claim that glyph. The flag composes
with the furniture the call already uses —
``datums=``, ``composite=``, ``translation=True``,
``unequally_disposed=True``, and the rest — and is
refused when the face has no tolerance yet, or when
the last tolerance already carries ``tangent_plane=``.
Mark as tangent plane (#1069, size-or-angle) and
Mark as FCF unequally disposed offset (#1166) are
not this row. DualBrep / CADFS parked; Decision 9
held.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FcfTangentPlanePlacement:
    """A Y14.5 FCF/tolerance tangent-plane flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as FCF tangent plane needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'tangent_plane'
