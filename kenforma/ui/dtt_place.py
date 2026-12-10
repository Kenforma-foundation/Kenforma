"""
kenforma.ui.dtt_place
=====================
What a Mark-as-datum-target gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.dtt_emit` turns it into a
``part.named_face(...).datum_target`` insertion. The
viewport is an editor for the file, so this is the
payload, not a second model.

#833 wrote named-face ``as_datum`` from a right-click so
the #756 triangle + boxed letter paints. The leftover:
drawings already paint the Y14.5 §4.24 **datum-target
divided circle** when ``NamedFace.datum_target`` is set
(#1023; point ``A1`` + X, or ``A2`` plus a diameter).
Mark as datum still writes the letter alone. This
row authors the target — a one-based index, and an
optional circular area diameter in millimetres.
Omit the area for a target point. The face must
already carry ``as_datum``; a free-floating circle
is refused. A second target on the same face takes
the next index.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


def next_target_index(used) -> int:
    """The next unused one-based index, starting at 1."""
    taken = set()
    for item in used or ():
        try:
            number = int(item)
        except (TypeError, ValueError):
            continue
        if number >= 1:
            taken.add(number)
    index = 1
    while index in taken:
        index += 1
    return index


def as_target_index(index) -> int:
    """Y14.5 §4.24 one-based target index — A1 is the first.

    A bool is refused: ``True`` would silently become ``1``
    because ``bool`` is an ``int``.
    """
    if isinstance(index, bool) or not isinstance(index, int):
        raise ValueError(
            'Datum-target index must be an integer — Y14.5 '
            '§4.24 names A1, A2; the index is not a size.')
    if index < 1:
        raise ValueError(
            'Datum-target index is one-based — A1 is the first '
            f'target, not A0. Got {index}.')
    return index


def as_target_area(area) -> Optional[float]:
    """Circular target diameter in millimetres, or None for a point.

    Empty / None is a target point (the X). Zero and negatives
    are refused — omit the area rather than passing zero. A
    bool is refused: ``True`` would silently become ``1.0``.
    """
    if area is None:
        return None
    if isinstance(area, str) and not area.strip():
        return None
    if isinstance(area, bool) or not isinstance(area, (int, float)):
        raise ValueError(
            'Datum-target area must be a number of millimetres, '
            f'got {area!r}. Omit it for a target point.')
    if area <= 0:
        raise ValueError(
            f'Datum-target area must be positive, got {area}. '
            'Omit it for a target point rather than passing zero.')
    return float(area)


@dataclass(frozen=True)
class DatumTargetPlacement:
    """A Y14.5 §4.24 target the user asked to write on a named face."""

    face: str
    index: int = 1
    area: Optional[float] = None

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Mark as datum target needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'index', as_target_index(self.index))
        object.__setattr__(self, 'area', as_target_area(self.area))

    @property
    def is_point(self) -> bool:
        """True when no area was given: a target point, drawn as an X."""
        return self.area is None

    @property
    def label(self) -> str:
        """``1`` or ``2`` plus a diameter — the emit summary adds the letter."""
        if self.area is None:
            return str(self.index)
        return f'{self.index} \u2300{self.area:.3f}'
