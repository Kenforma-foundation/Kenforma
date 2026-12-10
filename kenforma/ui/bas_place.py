"""
kenforma.ui.bas_place
=====================
What a Mark-as-basic gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.bas_emit` turns it into a
``basic=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1091 wrote named-face ``reference=True`` on the last
size or location ``.dimension`` so Y14.5 §1.7.6
informational parentheses could be authored. The
leftover Planner lock: Y14.5 §1.3.23 **theoretically
exact** (basic / TED) — the boxed value.
``NamedFace.tolerance`` does not take ``basic=``
(a datum / tolerance is never theoretically exact);
the sibling pattern writes the flag on the last
size or location ``.dimension``. Declare dimension
still writes the size without the box.
``reference=``, ``limit=``, ``not_to_scale=``,
``maximum=`` / ``minimum=``, ``statistical=``,
and a plus-minus band are refused — the kernel
will not stack those forms with §1.3.23. The flag
is refused when the last dimension already carries
``basic=``. Mark as derived
(Y14.5 derived feature) is not this
row. The Drawings TED box glyph stays on
Drawings Wave 174; this chrome does not claim
that glyph.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class BasicPlacement:
    """A Y14.5 §1.3.23 theoretically exact flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as basic needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings TED glyph."""
        return 'basic'
