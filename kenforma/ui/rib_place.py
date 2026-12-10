"""
kenforma.ui.rib_place
=====================
What a Place-rib gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.rib_emit` turns it into a ``part.rib``
insertion. The viewport is an editor for the file, so this is
the payload, not a second model.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.part.rib import normalize_direction, normalize_thickness_side


@dataclass(frozen=True)
class RibPlacement:
    """A rib the user asked to write on an open sketch."""

    sketch_lineno: int
    sketch_name: str
    thickness: float
    thickness_side: str = 'midplane'
    direction: str = 'parallel'
    flip: bool = False
    name: str = ''

    def __post_init__(self) -> None:
        if int(self.sketch_lineno or 0) < 1:
            raise ValueError(
                'Place rib needs a sketch.')
        try:
            thickness = float(self.thickness)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Rib needs a positive thickness.'
            ) from exc
        if thickness <= 0.0:
            raise ValueError(
                'Rib needs a positive thickness.')
        object.__setattr__(self, 'thickness', thickness)
        object.__setattr__(
            self, 'thickness_side',
            normalize_thickness_side(self.thickness_side))
        object.__setattr__(
            self, 'direction', normalize_direction(self.direction))
        object.__setattr__(self, 'flip', bool(self.flip))
        object.__setattr__(self, 'name', (self.name or '').strip())
        object.__setattr__(
            self, 'sketch_name', (self.sketch_name or '').strip())
