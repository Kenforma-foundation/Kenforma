"""
kenforma.ui.thicken_place
=========================
What a Place-thicken gesture asked for, as a plain record.

No Qt. The dialog fills one of these; ``thicken_emit`` writes
``part.thicken`` into the file.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.part.face_ops import normalize_thicken_side


@dataclass(frozen=True)
class ThickenPlacement:
    """A thicken the user asked to write on a named face."""

    face: str
    thickness: float
    side: str = 'one'
    flip: bool = False
    thickness2: Optional[float] = None
    name: str = ''

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError('Place thicken needs a named face.')
        object.__setattr__(self, 'face', face)
        object.__setattr__(self, 'side', normalize_thicken_side(self.side))
        try:
            thickness = float(self.thickness)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Thicken needs a positive thickness.') from exc
        if not math.isfinite(thickness) or thickness <= 0.0:
            raise ValueError('Thicken needs a positive thickness.')
        object.__setattr__(self, 'thickness', thickness)
        object.__setattr__(self, 'flip', bool(self.flip))
        t2 = self.thickness2
        if t2 is not None:
            try:
                t2 = float(t2)
            except (TypeError, ValueError) as exc:
                raise ValueError(
                    'Thicken T2 needs a positive thickness.') from exc
            if not math.isfinite(t2) or t2 <= 0.0:
                raise ValueError(
                    'Thicken T2 needs a positive thickness.')
            object.__setattr__(self, 'thickness2', t2)
