"""
kenforma.ui.ref_place
=====================
What a Mark-as-reference gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.ref_emit` turns it into a
``reference=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1085 wrote named-face ``translation=True`` on the last
``NamedFace.tolerance`` so FCF/tolerance translation
could be authored. The leftover Planner lock: Y14.5
§1.7.6 **reference** parentheses — the informational
value. ``NamedFace.tolerance`` does not take
``reference=`` (a datum / tolerance is never
reference); the sibling pattern writes the flag on
the last size or location ``.dimension``. Declare
dimension still writes the size without the
parentheses. ``basic=``, ``limit=``,
``not_to_scale=``, ``maximum=`` / ``minimum=``,
``statistical=``, and a plus-minus band are refused
— the kernel will not stack those forms with
§1.7.6. The flag is refused when the last dimension
already carries ``reference=``. Mark as basic
(Y14.5 §1.3.23 theoretically exact) is not this
row. D7 sheet parentheses stay on Drawings
Wave 173; this chrome does not claim that glyph.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReferencePlacement:
    """A Y14.5 §1.7.6 reference flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as reference needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings glyph."""
        return 'reference'
