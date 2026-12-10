"""
kenforma.ui.ftl_place
=====================
What a Mark-as-FCF-translation gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ftl_emit` turns it into a
``translation=True`` keyword on the last
``part.named_face(...).tolerance`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1081 wrote named-face ``translation=True`` from a
right-click so a size or angle can carry the Y14.5
translation modifier. The leftover Planner lock: the
same flag on ``NamedFace.tolerance`` — FCF / tolerance
authoring. This row writes ``translation=True`` on the
last tolerance. Declare tolerance still writes the
frame without the flag. The FCF-cell triangle itself
stays on Drawings Wave 172; this chrome does not
claim that glyph. The flag composes with the furniture
the call already uses — ``datums=``, ``composite=``,
``tangent_plane=True``, ``unequally_disposed=True``,
and the rest — and is refused when the face has no
tolerance yet, or when the last tolerance already
carries ``translation=``. Mark as reference
(Y14.5 §1.7.6) is not this row.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class FcfTranslationPlacement:
    """A Y14.5 FCF/tolerance translation flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as FCF translation needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'translation'
