"""
kenforma.ui.triad_math
======================
Drag constraints, snap, and numeric entry for the assembly triad.

No Qt. Hit targets are the screen primitives ``triad_draw`` already
projected. This module does not project a second time.
"""

from __future__ import annotations

import math

import numpy as np

#: Translation snap, millimetres. On unless Shift is held.
TRANSLATION_SNAP_MM = 1.0

#: Rotation snap, degrees.
ROTATION_SNAP_DEG = 5.0

ARROW_KEYS = ('x', 'y', 'z')
RING_KEYS = ('rx', 'ry', 'rz')
PLANE_KEYS = ('xy', 'yz', 'zx')
HANDLE_KEYS = ARROW_KEYS + RING_KEYS + PLANE_KEYS

AXIS = {
    'x': np.array((1.0, 0.0, 0.0)),
    'y': np.array((0.0, 1.0, 0.0)),
    'z': np.array((0.0, 0.0, 1.0)),
    'rx': np.array((1.0, 0.0, 0.0)),
    'ry': np.array((0.0, 1.0, 0.0)),
    'rz': np.array((0.0, 0.0, 1.0)),
}

PLANE_NORMAL = {
    'xy': np.array((0.0, 0.0, 1.0)),
    'yz': np.array((1.0, 0.0, 0.0)),
    'zx': np.array((0.0, 1.0, 0.0)),
}

PLANE_AXES = {
    'xy': ('x', 'y'),
    'yz': ('y', 'z'),
    'zx': ('z', 'x'),
}


def snap_translation_mm(value: float, *, enabled: bool) -> float:
    """1.0 mm grid. ``enabled`` is false while Shift is held."""
    if not enabled:
        return float(value)
    step = TRANSLATION_SNAP_MM
    return float(round(float(value) / step) * step)


def snap_rotation_deg(value: float, *, enabled: bool) -> float:
    """5.0 degree grid. ``enabled`` is false while Shift is held."""
    if not enabled:
        return float(value)
    step = ROTATION_SNAP_DEG
    return float(round(float(value) / step) * step)


def parse_numeric(text: str) -> float | None:
    """``12``, ``-12.5``, and ``15.5``. Incomplete text is None."""
    body = (text or '').strip()
    if body in ('', '-', '.', '-.', '+', '+.'):
        return None
    try:
        value = float(body)
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    return value


def readout(handle: str, primary: float, secondary: float = 0.0) -> str:
    """The status line for one handle."""
    if handle in ARROW_KEYS:
        return f'Move {handle.upper()}: {primary:.1f} mm'
    if handle in RING_KEYS:
        axis = handle[1].upper()
        return f'Rotate {axis}: {primary:.1f}°'
    if handle in PLANE_KEYS:
        return f'Move {handle.upper()}: {primary:.1f} mm, {secondary:.1f} mm'
    return ''


def _unit(vector) -> np.ndarray:
    arr = np.asarray(vector, dtype=np.float64).reshape(3)
    length = float(np.linalg.norm(arr))
    if length < 1e-15:
        return arr
    return arr / length


def axis_parameter(origin, axis, ray_origin, ray_dir) -> float:
    """Metres along ``axis`` where the ray passes closest to the axis."""
    origin = np.asarray(origin, dtype=np.float64).reshape(3)
    axis = _unit(axis)
    eye = np.asarray(ray_origin, dtype=np.float64).reshape(3)
    direction = _unit(ray_dir)
    cosine = float(np.dot(axis, direction))
    denom = 1.0 - cosine * cosine
    offset = eye - origin
    if abs(denom) < 1e-12:
        return float(np.dot(offset, axis))
    return float(
        (np.dot(axis, offset) - cosine * np.dot(direction, offset)) / denom)


def ray_plane_hit(origin, normal, ray_origin, ray_dir):
    """World point where the ray meets the plane, or None."""
    origin = np.asarray(origin, dtype=np.float64).reshape(3)
    normal = _unit(normal)
    eye = np.asarray(ray_origin, dtype=np.float64).reshape(3)
    direction = np.asarray(ray_dir, dtype=np.float64).reshape(3)
    denom = float(np.dot(normal, direction))
    if abs(denom) < 1e-12:
        return None
    distance = float(np.dot(normal, origin - eye) / denom)
    if not math.isfinite(distance):
        return None
    return eye + distance * direction


def _plane_angle(point, origin, axis) -> float:
    """Degrees of ``point`` about ``axis`` through ``origin``."""
    axis = _unit(axis)
    helper = np.array((1.0, 0.0, 0.0))
    if abs(float(np.dot(helper, axis))) > 0.9:
        helper = np.array((0.0, 1.0, 0.0))
    tangent = _unit(np.cross(axis, helper))
    bitangent = _unit(np.cross(axis, tangent))
    delta = np.asarray(point, dtype=np.float64).reshape(3) - np.asarray(
        origin, dtype=np.float64).reshape(3)
    return math.degrees(math.atan2(
        float(np.dot(delta, bitangent)), float(np.dot(delta, tangent))))


def arrow_delta_mm(origin, handle, ray_origin, ray_dir, start_m: float,
                   *, snap: bool) -> tuple[float, float, float]:
    """World millimetres along one axis. The other two stay zero."""
    along = axis_parameter(origin, AXIS[handle], ray_origin, ray_dir)
    delta_mm = snap_translation_mm((along - start_m) * 1000.0, enabled=snap)
    out = [0.0, 0.0, 0.0]
    out[ARROW_KEYS.index(handle)] = delta_mm
    return (out[0], out[1], out[2])


def ring_delta_deg(origin, handle, ray_origin, ray_dir, start_deg: float,
                   *, snap: bool) -> float:
    """Degrees about the ring axis, in the ring plane."""
    hit = ray_plane_hit(origin, AXIS[handle], ray_origin, ray_dir)
    if hit is None:
        return snap_rotation_deg(0.0, enabled=snap)
    angle = _plane_angle(hit, origin, AXIS[handle])
    return snap_rotation_deg(_wrap_delta(angle - start_deg), enabled=snap)


def _wrap_delta(degrees: float) -> float:
    return (float(degrees) + 180.0) % 360.0 - 180.0


def plane_delta_mm(origin, handle, ray_origin, ray_dir, start_mm,
                   *, snap: bool) -> tuple[float, float]:
    """The two in-plane components, in millimetres."""
    hit = ray_plane_hit(origin, PLANE_NORMAL[handle], ray_origin, ray_dir)
    if hit is None:
        return (0.0, 0.0)
    delta = (np.asarray(hit, dtype=np.float64).reshape(3)
             - np.asarray(origin, dtype=np.float64).reshape(3))
    first, second = PLANE_AXES[handle]
    a = snap_translation_mm(
        float(np.dot(delta, AXIS[first])) * 1000.0 - start_mm[0],
        enabled=snap)
    b = snap_translation_mm(
        float(np.dot(delta, AXIS[second])) * 1000.0 - start_mm[1],
        enabled=snap)
    return (a, b)


def pick_handle(primitives, x: float, y: float, radius: float = 10.0):
    """The hittable handle under a logical pixel, or None.

    Arrows are the shaft segment. Rings are the polyline between
    consecutive samples, including the closing segment when both of
    those samples are in front of the eye. Planes are the quad. An
    arrow or a ring within ``radius`` wins over a plane; the plane
    gets the click only when nothing else is that close.
    """
    best = None
    best_d = float(radius)
    for primitive in primitives:
        if getattr(primitive, 'kind', '') == 'plane':
            continue
        if not getattr(primitive, 'hittable', False):
            continue
        distance = _stroke_distance(primitive, x, y)
        if distance is None or distance > best_d:
            continue
        best = primitive
        best_d = distance
    if best is not None:
        return best
    for primitive in primitives:
        if getattr(primitive, 'kind', '') != 'plane':
            continue
        if not getattr(primitive, 'hittable', False):
            continue
        if _point_in_quad(x, y, getattr(primitive, 'screen', ())):
            return primitive
    return None


def _stroke_distance(primitive, x: float, y: float):
    points = [
        point for point in (getattr(primitive, 'screen', ()) or ())
    ]
    kind = getattr(primitive, 'kind', '')
    if kind == 'arrow':
        if len(points) < 2 or points[0] is None or points[1] is None:
            return None
        return _segment_distance(x, y, points[0], points[1])
    if kind == 'ring':
        return _polyline_distance(points, x, y)
    return None


def _polyline_distance(points, x: float, y: float):
    """Distance to the ring. A missing sample breaks the strip there."""
    count = len(points)
    if count < 2:
        return None
    best = None
    for index in range(count):
        start = points[index]
        end = points[(index + 1) % count]
        if start is None or end is None:
            continue
        distance = _segment_distance(x, y, start, end)
        if best is None or distance < best:
            best = distance
    return best


def _segment_distance(x, y, start, end) -> float:
    ax, ay = float(start[0]), float(start[1])
    bx, by = float(end[0]), float(end[1])
    if not all(math.isfinite(v) for v in (ax, ay, bx, by, x, y)):
        return float('inf')
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 1e-18:
        return math.hypot(x - ax, y - ay)
    along = ((x - ax) * dx + (y - ay) * dy) / length2
    along = max(0.0, min(1.0, along))
    return math.hypot(x - (ax + along * dx), y - (ay + along * dy))


def _point_in_quad(x: float, y: float, corners) -> bool:
    points = []
    for corner in list(corners)[:4]:
        if corner is None or len(corner) < 2:
            return False
        px, py = float(corner[0]), float(corner[1])
        if not math.isfinite(px) or not math.isfinite(py):
            return False
        points.append((px, py))
    if len(points) < 4:
        return False
    signs = []
    for index in range(4):
        ox, oy = points[index]
        ax, ay = points[(index + 1) % 4]
        cross = (ax - ox) * (y - oy) - (ay - oy) * (x - ox)
        if abs(cross) <= 1e-6:
            continue
        signs.append(cross > 0.0)
    return bool(signs) and all(sign == signs[0] for sign in signs)
