"""
kenforma.ui._inside_facing
==========================
Shared facing test for Inside Mate… and the mate-palette Inside row.

Qt-free. The angle is :data:`kenforma.ui.picking.NORMAL_TOLERANCE_DEG`;
do not re-type that number here.
"""

from __future__ import annotations

import math

from kenforma.ui.picking import NORMAL_TOLERANCE_DEG

FACING_COS = math.cos(math.radians(NORMAL_TOLERANCE_DEG))

NOT_FACING = (
    '{face_b} on {inst_b} does not face {face_a} on {inst_a}. '
    'Choose a Moving face that points back at the Fixed face, '
    'such as -Z against +Z.'
)
INSIDE_NEEDS_FACING = (
    'Inside needs two faces that face each other. Pick a face on the '
    'second part that points back at the first, such as a bottom face '
    'against a top face.'
)


def _unit3(normal):
    """Unit vector, or ``None`` when *normal* has no direction."""
    if normal is None:
        return None
    try:
        x, y, z = float(normal[0]), float(normal[1]), float(normal[2])
    except (TypeError, ValueError, IndexError):
        return None
    mag = math.sqrt(x * x + y * y + z * z)
    if mag <= 0.0 or not math.isfinite(mag):
        return None
    return (x / mag, y / mag, z / mag)


def faces_facing(na, nb) -> bool:
    """True when *na* and *nb* point at each other within the pick tolerance.

    ``na·nb <= -cos(NORMAL_TOLERANCE_DEG)`` after both are unit length.
    A missing or zero vector is not facing.
    """
    ua = _unit3(na)
    ub = _unit3(nb)
    if ua is None or ub is None:
        return False
    return (ua[0] * ub[0] + ua[1] * ub[1] + ua[2] * ub[2]) <= -FACING_COS


__all__ = (
    'FACING_COS',
    'INSIDE_NEEDS_FACING',
    'NOT_FACING',
    'faces_facing',
)
