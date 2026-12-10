"""
kenforma.drawing.binding._frame
===============================
The sketch → world frame used when predicting a NamedFace's geometry.

Every prediction in :mod:`kenforma.drawing.binding.expected` starts
from a sketch: a circle's centre, a polyline's vertices, an extrude's
depth. Those live in the sketch's own 2D coordinates. The OCC faces
they must be matched against live in world millimetres. This module
owns the one conversion between them, so the predictor and the STEP
evaluator cannot drift apart.

The plane table itself is the kernel's, in
``kenforma.geometry.sketch_frame``. This module used to carry its own
copy; it now scales the kernel's origin from SI metres to the
millimetres OCC works in and adds the one rule the kernel has no reason
to know about — the extrusion direction rule from
``FeatureEvaluator._extrude``:
a feature's ``direction`` string is resolved *against the sketch
plane's normal*, not against world axes. ``'+Z'`` on a YZ-plane sketch
extrudes along world **+X**, because that is the plane's outward
normal. Anti-parallel flips the sign; perpendicular falls back to the
plane normal (the evaluator warns and builds it that way, so the
prediction has to agree).

Before this module existed the predictor assumed every sketch sat on
XY and every direction string named a world axis. That was right for
bracket and the flanges and wrong for everything else — coffee_mug's
YZ-plane handle was predicted 33 mm up the world z-axis when its
extrude actually runs along +x.

Units
-----
Everything here is millimetres, because everything downstream of it
compares against OCC. The kernel works in SI metres, so the one
conversion happens in ``sketch_frame`` and nowhere else.
"""

from __future__ import annotations

import math
from typing import NamedTuple, Optional, TYPE_CHECKING

from kenforma.geometry import sketch_frame_for_node

if TYPE_CHECKING:
    from kenforma.part import Part


class SketchFrame(NamedTuple):
    """A sketch's placement in world space, in millimetres.

    ``origin`` is the world point of sketch (0, 0) — the plane's own
    origin pushed out by its offset. ``ax_x`` / ``ax_y`` are the world
    directions of the sketch's x and y axes; ``normal`` is their cross
    product and the plane's outward normal.
    """

    origin: tuple
    ax_x:   tuple
    ax_y:   tuple
    normal: tuple


#: Direction strings → unit vectors, for resolving ``params['direction']``.
DIRECTION_VECTORS = {
    '+X': (1.0, 0.0, 0.0),  '-X': (-1.0, 0.0, 0.0),
    '+Y': (0.0, 1.0, 0.0),  '-Y': (0.0, -1.0, 0.0),
    '+Z': (0.0, 0.0, 1.0),  '-Z': (0.0, 0.0, -1.0),
}


def sketch_frame(sketch_name: str, part: 'Part') -> Optional[SketchFrame]:
    """The world frame of the sketch registered as ``sketch_name``, in mm.

    Thin wrapper over ``kenforma.geometry.sketch_frame_for_node``: it
    looks the node up by name and converts the kernel's SI-metre origin
    to millimetres. The axes are unit vectors and need no conversion.

    Returns ``None`` when the sketch isn't in the feature index, or when
    the kernel declines the plane — an unsupported plane, or an offset
    that isn't a finite number.
    """
    if not sketch_name:
        return None
    from kenforma.part.feature_names import lookup_sketch
    frame = sketch_frame_for_node(lookup_sketch(part, sketch_name))
    if frame is None:
        return None
    return SketchFrame(
        origin=tuple(c * 1000.0 for c in frame.origin),
        ax_x=frame.ax_x,
        ax_y=frame.ax_y,
        normal=frame.normal,
    )


def lift_point(frame: SketchFrame, sx_mm: float, sy_mm: float,
               along_normal_mm: float = 0.0) -> tuple:
    """Sketch-local (x, y) plus a normal offset → a world point, in mm."""
    return tuple(
        frame.origin[i]
        + sx_mm * frame.ax_x[i]
        + sy_mm * frame.ax_y[i]
        + along_normal_mm * frame.normal[i]
        for i in range(3)
    )


def lift_vector(frame: SketchFrame, vx: float, vy: float) -> tuple:
    """A sketch-local direction → a world direction (no translation)."""
    return tuple(
        vx * frame.ax_x[i] + vy * frame.ax_y[i]
        for i in range(3)
    )


def extrude_axis(frame: SketchFrame, direction: str) -> tuple:
    """The world direction a feature extrudes along, as a unit vector.

    Mirrors ``FeatureEvaluator._extrude``: the direction string is
    resolved against the plane normal, so the result is always ±normal.
    A direction perpendicular to the normal (or unrecognised) falls
    back to +normal, which is what the evaluator builds.
    """
    dir_vec = DIRECTION_VECTORS.get(direction)
    if dir_vec is None:
        return frame.normal
    dot = sum(n * d for n, d in zip(frame.normal, dir_vec))
    if dot < -0.5:
        return tuple(-c for c in frame.normal)
    return frame.normal


def polygon_signed_area(polygon_2d: list) -> float:
    """Shoelace signed area of a closed polygon given as N distinct
    vertices (the closing edge from the last back to the first is
    implied). Positive means counter-clockwise."""
    total = 0.0
    n = len(polygon_2d)
    for i in range(n):
        x0, y0 = polygon_2d[i]
        x1, y1 = polygon_2d[(i + 1) % n]
        total += x0 * y1 - x1 * y0
    return 0.5 * total


def outward_side_normal_2d(x0: float, y0: float, x1: float, y1: float,
                           ccw: bool) -> Optional[tuple]:
    """Unit outward normal, in sketch 2D, of the edge (x0,y0)→(x1,y1).

    For counter-clockwise winding the outward normal is the edge
    tangent rotated 90° clockwise; for clockwise winding, 90°
    counter-clockwise. Returns ``None`` for a zero-length edge.
    """
    tx, ty = x1 - x0, y1 - y0
    nx, ny = (ty, -tx) if ccw else (-ty, tx)
    mag = math.hypot(nx, ny)
    if mag < 1e-9:
        return None
    return (nx / mag, ny / mag)
