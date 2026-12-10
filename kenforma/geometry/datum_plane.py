"""Angled datum-plane frames.

Right-handed placement for ``plane_through_axis``,
``plane_through_points``, and ``plane_normal_to_curve``. No
OpenCASCADE. The 5° canonical snap in ``axes_for_normal`` is not
used: a normal-to-curve plane keeps the tangent.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence

from kenforma.geometry.sketch_frame import SketchPlaneFrame


class PlaneConstructionError(ValueError):
    """A datum plane could not be built. ``code`` names the reason."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


_Vec = tuple[float, float, float]

#: ``|a · X|`` above this uses world +Y as the in-plane seed.
_U0_BAND = 0.9
_COINCIDENT_M = 1e-9
_COLLINEAR = 1e-9
_OFF_AXIS_M = 1e-9
_ZERO_DIR = 1e-15
_TANGENT_Z = 0.9


def _dot(a: Sequence[float], b: Sequence[float]) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(a[2]) * float(b[2])


def _cross(a: Sequence[float], b: Sequence[float]) -> _Vec:
    return (
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    )


def _sub(a: Sequence[float], b: Sequence[float]) -> _Vec:
    return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]), float(a[2]) - float(b[2]))


def _add(a: Sequence[float], b: Sequence[float]) -> _Vec:
    return (float(a[0]) + float(b[0]), float(a[1]) + float(b[1]), float(a[2]) + float(b[2]))


def _scale(a: Sequence[float], k: float) -> _Vec:
    return (float(a[0]) * k, float(a[1]) * k, float(a[2]) * k)


def _norm(a: Sequence[float]) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a: Sequence[float]) -> Optional[_Vec]:
    length = _norm(a)
    if length < _ZERO_DIR or not math.isfinite(length):
        return None
    return _scale(a, 1.0 / length)


def _project_perp(vector: _Vec, axis: _Vec) -> Optional[_Vec]:
    return _unit(_sub(vector, _scale(axis, _dot(vector, axis))))


def angle0_basis(axis: Sequence[float]) -> tuple[_Vec, _Vec, _Vec]:
    """``(u0, v0, a)`` at angle 0. ``|a · X| > 0.9`` seeds ``u0`` from +Y."""
    a = _unit(axis)
    if a is None:
        raise PlaneConstructionError(
            'datum axis length is below 1e-15.', code='zero_axis')
    seed = (0.0, 1.0, 0.0) if abs(a[0]) > _U0_BAND else (1.0, 0.0, 0.0)
    u0 = _project_perp(seed, a)
    if u0 is None:
        raise PlaneConstructionError(
            'datum axis length is below 1e-15.', code='zero_axis')
    v0 = _unit(_cross(a, u0))
    if v0 is None:
        raise PlaneConstructionError(
            'datum axis length is below 1e-15.', code='zero_axis')
    return u0, v0, a


def frame_through_axis(
    direction: Sequence[float],
    angle_rad: float,
    origin: Sequence[float],
) -> SketchPlaneFrame:
    """Right-handed frame. ``ax_y`` is the unit axis, angle about that axis."""
    u0, v0, a = angle0_basis(direction)
    cosine = math.cos(float(angle_rad))
    sine = math.sin(float(angle_rad))
    ax_x = _unit(tuple(cosine * u0[i] + sine * v0[i] for i in range(3)))
    if ax_x is None:
        raise PlaneConstructionError(
            'datum axis length is below 1e-15.', code='zero_axis')
    normal = _cross(ax_x, a)
    return SketchPlaneFrame(
        origin=tuple(float(c) for c in origin),
        ax_x=ax_x,
        ax_y=a,
        normal=normal,
    )


def closest_point_on_axis(point_on_axis: Sequence[float], direction: Sequence[float]) -> _Vec:
    """Point of the axis nearest the world origin."""
    a = _unit(direction)
    if a is None:
        raise PlaneConstructionError(
            'datum axis length is below 1e-15.', code='zero_axis')
    point = tuple(float(c) for c in point_on_axis)
    axial = _dot(point, a)
    return _sub(point, _scale(a, axial))


def distance_to_axis(
    point: Sequence[float],
    point_on_axis: Sequence[float],
    direction: Sequence[float],
) -> float:
    a = _unit(direction)
    if a is None:
        raise PlaneConstructionError(
            'datum axis length is below 1e-15.', code='zero_axis')
    offset = _sub(point, point_on_axis)
    along = _dot(offset, a)
    perp = _sub(offset, _scale(a, along))
    return _norm(perp)


def default_axis_origin(
    direction: Sequence[float],
    *,
    point_on_axis: Optional[Sequence[float]] = None,
    named_edge: bool = False,
) -> _Vec:
    """World origin when it lies on the axis; otherwise the closest point.

    A named edge uses the edge start.
    """
    anchor = (0.0, 0.0, 0.0) if point_on_axis is None else tuple(
        float(c) for c in point_on_axis)
    if named_edge:
        return anchor
    if distance_to_axis((0.0, 0.0, 0.0), anchor, direction) <= _OFF_AXIS_M:
        return (0.0, 0.0, 0.0)
    return closest_point_on_axis(anchor, direction)


def frame_through_points(
    p1: Sequence[float],
    p2: Sequence[float],
    p3: Sequence[float],
) -> SketchPlaneFrame:
    """Origin ``p1``, ``ax_x`` along ``p2 - p1``, normal ``ax_x × (p3 - p1)``."""
    a = tuple(float(c) for c in p1)
    b = tuple(float(c) for c in p2)
    c = tuple(float(c) for c in p3)
    pairs = ((a, b), (a, c), (b, c))
    for left, right in pairs:
        if _norm(_sub(left, right)) < _COINCIDENT_M:
            raise PlaneConstructionError(
                'datum points are closer than 1e-9 m.',
                code='coincident_points')
    along = _sub(b, a)
    other = _sub(c, a)
    ax_x = _unit(along)
    if ax_x is None:
        raise PlaneConstructionError(
            'datum points are closer than 1e-9 m.',
            code='coincident_points')
    normal_raw = _cross(ax_x, other)
    span = _norm(along) * _norm(other)
    if _norm(normal_raw) < _COLLINEAR * span:
        raise PlaneConstructionError(
            'datum points are collinear.', code='collinear_points')
    normal = _unit(normal_raw)
    if normal is None:
        raise PlaneConstructionError(
            'datum points are collinear.', code='collinear_points')
    ax_y = _unit(_cross(normal, ax_x))
    if ax_y is None:
        raise PlaneConstructionError(
            'datum points are collinear.', code='collinear_points')
    return SketchPlaneFrame(origin=a, ax_x=ax_x, ax_y=ax_y, normal=normal)


def frame_normal_to_tangent(
    origin: Sequence[float],
    tangent: Sequence[float],
) -> SketchPlaneFrame:
    """Tangent is the normal. Basis is ``hint × n``, never ``axes_for_normal``."""
    normal = _unit(tangent)
    if normal is None:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    hint = (0.0, 0.0, 1.0) if abs(normal[2]) <= _TANGENT_Z else (1.0, 0.0, 0.0)
    ax_x = _unit(_cross(hint, normal))
    if ax_x is None:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    ax_y = _unit(_cross(normal, ax_x))
    if ax_y is None:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    return SketchPlaneFrame(
        origin=tuple(float(c) for c in origin),
        ax_x=ax_x,
        ax_y=ax_y,
        normal=normal,
    )


def _unit2(dx: float, dy: float) -> Optional[tuple[float, float]]:
    length = math.hypot(dx, dy)
    if length < _ZERO_DIR or not math.isfinite(length):
        return None
    return (dx / length, dy / length)


def line_at(start: Sequence[float], end: Sequence[float], t: float) -> tuple[_Vec, tuple[float, float]]:
    """Point and unit tangent of a sketch line at parameter ``t``."""
    if t < 0.0 or t > 1.0:
        raise PlaneConstructionError(
            'curve parameter is outside [0, 1].', code='parameter_out_of_range')
    sx, sy = float(start[0]), float(start[1])
    ex, ey = float(end[0]), float(end[1])
    tangent = _unit2(ex - sx, ey - sy)
    if tangent is None:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    return ((sx + t * (ex - sx), sy + t * (ey - sy), 0.0), tangent)


def _polyline_segments(points: Sequence[Sequence[float]], closed: bool):
    pts = [(float(p[0]), float(p[1])) for p in points]
    if len(pts) < 2:
        return []
    pairs = list(zip(pts, pts[1:]))
    if closed:
        pairs.append((pts[-1], pts[0]))
    return [(a, b, math.hypot(b[0] - a[0], b[1] - a[1])) for a, b in pairs]


def polyline_at(points: Sequence[Sequence[float]], t: float, *,
                closed: bool) -> tuple[tuple[float, float], tuple[float, float]]:
    """Point and unit tangent. ``t`` is arc length on ``[0, 1]``."""
    if t < 0.0 or t > 1.0:
        raise PlaneConstructionError(
            'curve parameter is outside [0, 1].', code='parameter_out_of_range')
    segments = [(a, b, length) for a, b, length in _polyline_segments(points, closed)
                if length >= _ZERO_DIR]
    if not segments:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    if closed and (t == 0.0 or t == 1.0):
        a, b, _length = segments[0]
        return (a, _unit2(b[0] - a[0], b[1] - a[1]))
    total = sum(length for _a, _b, length in segments)
    target = t * total
    walked = 0.0
    for index, (a, b, length) in enumerate(segments):
        if walked + length < target - 1e-12 and index < len(segments) - 1:
            walked += length
            continue
        if not closed and t == 1.0 and index == len(segments) - 1:
            return ((b[0], b[1]), _unit2(b[0] - a[0], b[1] - a[1]))
        if abs(target - walked) <= 1e-12:
            return ((a[0], a[1]), _unit2(b[0] - a[0], b[1] - a[1]))
        span = (target - walked) / length
        point = (a[0] + span * (b[0] - a[0]), a[1] + span * (b[1] - a[1]))
        return (point, _unit2(b[0] - a[0], b[1] - a[1]))
    a, b, _length = segments[-1]
    return ((b[0], b[1]), _unit2(b[0] - a[0], b[1] - a[1]))


def nearest_on_segments(points: Sequence[Sequence[float]], query: Sequence[float], *,
                        closed: bool) -> tuple[float, float]:
    """``(t, distance)`` of the closest point. ``t`` is arc-length fraction."""
    segments = _polyline_segments(points, closed)
    usable = [(a, b, length) for a, b, length in segments if length >= _ZERO_DIR]
    if not usable:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    qx, qy = float(query[0]), float(query[1])
    total = sum(length for _a, _b, length in usable)
    best_d = None
    best_t = 0.0
    walked = 0.0
    for a, b, length in usable:
        vx, vy = b[0] - a[0], b[1] - a[1]
        frac = ((qx - a[0]) * vx + (qy - a[1]) * vy) / (length * length)
        frac = min(1.0, max(0.0, frac))
        px, py = a[0] + frac * vx, a[1] + frac * vy
        dist = math.hypot(qx - px, qy - py)
        if best_d is None or dist < best_d:
            best_d = dist
            best_t = (walked + frac * length) / total
        walked += length
    return best_t, float(best_d)


def arc_at(center: Sequence[float], radius: float, start_rad: float,
           sweep_rad: float, t: float) -> tuple[tuple[float, float], tuple[float, float]]:
    """Point and unit tangent. Increasing ``t`` follows the stored sweep."""
    if t < 0.0 or t > 1.0:
        raise PlaneConstructionError(
            'curve parameter is outside [0, 1].', code='parameter_out_of_range')
    if abs(float(radius)) < _ZERO_DIR or abs(float(sweep_rad)) < _ZERO_DIR:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    angle = float(start_rad) + float(t) * float(sweep_rad)
    sense = 1.0 if sweep_rad > 0.0 else -1.0
    tangent = _unit2(-math.sin(angle) * sense, math.cos(angle) * sense)
    if tangent is None:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    point = (float(center[0]) + float(radius) * math.cos(angle),
             float(center[1]) + float(radius) * math.sin(angle))
    return point, tangent


def nearest_on_arc(center: Sequence[float], radius: float, start_rad: float,
                   sweep_rad: float, query: Sequence[float]) -> tuple[float, float]:
    """``(t, distance)`` of the closest point on the stored sweep."""
    cx, cy = float(center[0]), float(center[1])
    qx, qy = float(query[0]), float(query[1])
    ang = math.atan2(qy - cy, qx - cx)
    # Parameter along start + t*sweep. Unwrap into the sweep.
    delta = ang - float(start_rad)
    sweep = float(sweep_rad)
    if sweep > 0.0:
        while delta < 0.0:
            delta += 2.0 * math.pi
        while delta > sweep and delta - 2.0 * math.pi >= 0.0:
            delta -= 2.0 * math.pi
    else:
        while delta > 0.0:
            delta -= 2.0 * math.pi
        while delta < sweep and delta + 2.0 * math.pi <= 0.0:
            delta += 2.0 * math.pi
    if sweep == 0.0:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    t = delta / sweep
    t = min(1.0, max(0.0, t))
    point, _tangent = arc_at(center, radius, start_rad, sweep_rad, t)
    dist = math.hypot(qx - point[0], qy - point[1])
    return t, dist


def lift_tangent(tangent_xy: Sequence[float], frame: SketchPlaneFrame) -> _Vec:
    """Sketch tangent to a world unit vector through the sketch frame."""
    dx, dy = float(tangent_xy[0]), float(tangent_xy[1])
    world = (
        dx * frame.ax_x[0] + dy * frame.ax_y[0],
        dx * frame.ax_x[1] + dy * frame.ax_y[1],
        dx * frame.ax_x[2] + dy * frame.ax_y[2],
    )
    lifted = _unit(world)
    if lifted is None:
        raise PlaneConstructionError(
            'curve tangent length is below 1e-15 m.', code='zero_tangent')
    return lifted


def lift_point(point_xy: Sequence[float], frame: SketchPlaneFrame) -> _Vec:
    x, y = float(point_xy[0]), float(point_xy[1])
    return (
        frame.origin[0] + x * frame.ax_x[0] + y * frame.ax_y[0],
        frame.origin[1] + x * frame.ax_x[1] + y * frame.ax_y[1],
        frame.origin[2] + x * frame.ax_x[2] + y * frame.ax_y[2],
    )


def plane_glyph_corners(frame: SketchPlaneFrame, size: float) -> list[_Vec]:
    """Quad ``origin ± size·ax_x ± size·ax_y``, in boundary order."""
    corners = []
    for sign_x, sign_y in ((1.0, 1.0), (1.0, -1.0), (-1.0, -1.0), (-1.0, 1.0)):
        corners.append(_add(
            frame.origin,
            _add(_scale(frame.ax_x, sign_x * size),
                 _scale(frame.ax_y, sign_y * size)),
        ))
    return corners
