"""
kenforma.ui.lim_place
=====================
What a Mark-as-limit gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.lim_emit` turns it into a
``limit=True`` keyword on the last
``part.named_face(...).dimension`` that names that face.
The viewport is an editor for the file, so this is the
payload, not a second model.

#1142 wrote named-face ``arrows_outside=True``
on the last ``DeclaredDimension``. The leftover
Planner lock: Y14.5 §1.7.5 **limit** (high-low)
on that same last dimension. D7 overlay #858
already paints the high-low dash; Declare
dimension still writes the size without the
stack. This chrome writes the flag. A plate
stays live: any named face that already
carries a plus-minus ``.dimension`` can take
the mark. A plus-minus band is required.
``basic=`` / ``reference=`` / ``not_to_scale=``
/ ``maximum=`` / ``minimum=`` are refused —
the kernel will not stack those forms with
§1.7.5. ``places=`` / ``statistical=`` /
``arrows_outside=`` compose. The flag is
refused when the last dimension already
carries ``limit=``. Not MAX/MIN #875
(single-limit suffix). Not a redo of
arrows-outside #1142. The Drawings high-low
furniture stays on Drawings; this chrome
does not claim that glyph.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class LimitPlacement:
    """A Y14.5 §1.7.5 high-low limit flag the user asked to write."""

    face: str

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as limit needs a named face.')
        object.__setattr__(self, 'face', face)

    @property
    def label(self) -> str:
        """The keyword this chrome authors — not the Drawings high-low dash."""
        return 'limit'
