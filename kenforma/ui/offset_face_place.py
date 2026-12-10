"""
kenforma.ui.offset_face_place
=============================
What a Place-offset-face gesture asked for, as a plain record.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class OffsetFacePlacement:
    """An offset-face the user asked to write on a named face."""

    face: str
    distance: float
    name: str = ''

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Place offset face needs a named face.')
        object.__setattr__(self, 'face', face)
        try:
            distance = float(self.distance)
        except (TypeError, ValueError, OverflowError) as exc:
            raise ValueError(
                'Offset face needs a non-zero distance.') from exc
        if not math.isfinite(distance) or distance == 0.0:
            raise ValueError('Offset face needs a non-zero distance.')
        object.__setattr__(self, 'distance', distance)
