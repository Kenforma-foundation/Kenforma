"""
kenforma.ui.draft_place
=======================
What a Place-draft gesture asked for, as a plain record.

No Qt. The dialog (or a test) fills one of these;
:mod:`kenforma.ui.draft_emit` turns it into a ``part.draft``
insertion. The viewport is an editor for the file, so this is
the payload, not a second model.

#814 wrote whole-face fillet / chamfer from a named-face
right-click. Edit draft already names the faces it leaves put.
The leftover: the kernel already builds ``part.draft`` from a
face handle, and the menu had no row that wrote that call.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


#: Kernel default pull. Written only when the placement asked
#: for something else — ``part.draft(face, angle)`` is the
#: form the examples use.
DEFAULT_DIRECTION = '+Z'


@dataclass(frozen=True)
class DraftPlacement:
    """A draft the user asked to write on a named face."""

    face: str
    angle: float
    direction: str = DEFAULT_DIRECTION
    angle_unit: str = 'degree'
    name: str = ''          # blank → kernel auto-name

    def __post_init__(self) -> None:
        face = (self.face or '').strip()
        if not face:
            raise ValueError(
                'Place draft needs a named face.')
        object.__setattr__(self, 'face', face)

        direction = (self.direction or DEFAULT_DIRECTION).strip() or (
            DEFAULT_DIRECTION)
        object.__setattr__(self, 'direction', direction)

        unit = (self.angle_unit or 'degree').strip() or 'degree'
        object.__setattr__(self, 'angle_unit', unit)

        try:
            angle = float(self.angle)
        except (TypeError, ValueError) as exc:
            raise ValueError(
                'Draft needs a non-zero angle inside ±90 degrees.'
            ) from exc
        if angle == 0.0:
            raise ValueError(
                'Draft needs a non-zero angle inside ±90 degrees.')
        if unit in ('radian', 'rad'):
            if abs(angle) >= math.pi / 2.0:
                raise ValueError(
                    'Draft needs a non-zero angle inside ±90 degrees.')
        elif abs(angle) >= 90.0:
            raise ValueError(
                'Draft needs a non-zero angle inside ±90 degrees.')
        object.__setattr__(self, 'angle', angle)

    @property
    def writes_direction(self) -> bool:
        """True when the pull is not the kernel default."""
        return self.direction != DEFAULT_DIRECTION
