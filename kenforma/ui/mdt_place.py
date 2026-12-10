"""
kenforma.ui.mdt_place
=====================
What a Mark-as-movable-datum-target gesture asked for, as a
plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.mdt_emit` turns it into a
``part.named_face(...).datum_target(..., movable=True)``
insertion. The viewport is an editor for the file, so this
is the payload, not a second model.

#1026 wrote named-face ``datum_target(index, area=)`` from
a right-click so the #1023 divided circle paints. The
leftover: drawings already paint the Y14.5 §4.24 **movable
datum-target triangle** on the leader when
``NamedFace.datum_target(..., movable=True)`` is set
(#1034; filled equilateral triangle, apex toward the
feature, 3.5 mm side — the same grammar as the #756
datum-feature triangle). Mark as datum target still
writes the fixed circle. This row authors the movable
form — the same one-based index and optional circular
area, plus ``movable=True``. The face must already carry
``as_datum``; a free-floating triangle is refused. A
fixed target at that index stays the #1023 circle; this
chrome does not flip it. A second target on the same
face takes the next index.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from kenforma.ui.dtt_place import as_target_area, as_target_index


@dataclass(frozen=True)
class MovableDatumTargetPlacement:
    """A Y14.5 §4.24 movable target the user asked to write."""

    face: str
    index: int = 1
    area: Optional[float] = None

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Mark as movable datum target needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'index', as_target_index(self.index))
        object.__setattr__(self, 'area', as_target_area(self.area))

    @property
    def movable(self) -> bool:
        """Always True — this chrome authors the #1034 triangle."""
        return True

    @property
    def is_point(self) -> bool:
        """True when no area was given: a target point, drawn as an X."""
        return self.area is None

    @property
    def label(self) -> str:
        """``1 movable`` or ``2 ⌀6.000 movable`` — emit adds the letter."""
        if self.area is None:
            return f'{self.index} movable'
        return f'{self.index} \u2300{self.area:.3f} movable'
