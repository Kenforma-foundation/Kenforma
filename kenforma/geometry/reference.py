"""User reference axis, point, and coordinate-system construction.

SolidWorks 2026 §23.7 reference geometry, on the kernel side:
an axis from two points, a line edge, two planes, a cylinder, or a
point plus a face normal; a point at an arc centre, a face centroid,
an intersection, a projection, or an offset along an edge; a
coordinate system from an origin plus axis directions.

The constructors here are pure vector algebra in SI metres. ``Part``
resolves handles (named faces, sketch arcs, datum planes) and then
calls these. No OpenCASCADE.
"""

from __future__ import annotations

import math
from typing import Optional, Sequence


_Vec = tuple[float, float, float]

# Absolute SI-metre tolerances. ``_ZERO`` is a direction length that is
# not a direction (below float noise for metre-scale coordinates).
# ``_COINCIDENT`` is 1 nm — two points or a skew-axis gap closer than
# that are the same place. ``_PARALLEL`` is a sin-angle (~5.7e-6 deg)
# on unit vectors, ~1e-7, so near-parallel planes refuse instead of
# producing an axis origin kilometres away.
_ZERO = 1e-15
_COINCIDENT = 1e-9
_PARALLEL = 1e-7
_FRAME_ORTHO = 1e-6


class ReferenceGeometryError(ValueError):
    """A user reference axis, point, or CSYS could not be built."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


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


def unit(a: Sequence[float], *, code: str = 'zero_direction') -> _Vec:
    """Unit vector, or ``ReferenceGeometryError`` when the length is ~0."""
    length = _norm(a)
    if length < _ZERO or not math.isfinite(length):
        raise ReferenceGeometryError(
            'direction length is below 1e-15.', code=code)
    return _scale(a, 1.0 / length)


def as_vec3(value, *, what: str) -> _Vec:
    """Three finite floats, or a construction error."""
    try:
        vec = (float(value[0]), float(value[1]), float(value[2]))
    except (TypeError, IndexError, ValueError) as exc:
        raise ReferenceGeometryError(
            f'{what} needs three finite numbers, got {value!r}.',
            code='bad_vector') from exc
    if not all(math.isfinite(c) for c in vec):
        raise ReferenceGeometryError(
            f'{what} needs three finite numbers, got {value!r}.',
            code='bad_vector')
    return vec


def axis_from_two_points(p1: Sequence[float], p2: Sequence[float]
                         ) -> tuple[_Vec, _Vec]:
    """``(origin, unit direction)`` from ``p1`` toward ``p2``."""
    a = as_vec3(p1, what='first point')
    b = as_vec3(p2, what='second point')
    delta = _sub(b, a)
    if _norm(delta) < _COINCIDENT:
        raise ReferenceGeometryError(
            'the two points are closer than 1e-9 m.',
            code='coincident_points')
    return a, unit(delta)


def axis_from_two_planes(
    origin1: Sequence[float], normal1: Sequence[float],
    origin2: Sequence[float], normal2: Sequence[float],
) -> tuple[_Vec, _Vec]:
    """Intersection line of two planes: ``(point_on_line, unit direction)``.

    The point is the unique point on the line closest to the world
    origin (the two planes intersected with the plane of their
    normals). Direction is ``n1 × n2``.
    """
    o1 = as_vec3(origin1, what='first plane origin')
    o2 = as_vec3(origin2, what='second plane origin')
    n1 = unit(as_vec3(normal1, what='first plane normal'), code='zero_normal')
    n2 = unit(as_vec3(normal2, what='second plane normal'), code='zero_normal')
    direction = _cross(n1, n2)
    if _norm(direction) < _PARALLEL:
        raise ReferenceGeometryError(
            'the two planes are parallel; they do not define an axis.',
            code='parallel_planes')
    direction = unit(direction)
    # Solve n1·x = n1·o1, n2·x = n2·o2 in the plane of the normals.
    # x = a n1 + b n2, then the 2×2 Gram system.
    d1 = _dot(n1, o1)
    d2 = _dot(n2, o2)
    gram = _dot(n1, n2)
    det = 1.0 - gram * gram
    if abs(det) < _PARALLEL:
        raise ReferenceGeometryError(
            'the two planes are parallel; they do not define an axis.',
            code='parallel_planes')
    a = (d1 - gram * d2) / det
    b = (d2 - gram * d1) / det
    point = _add(_scale(n1, a), _scale(n2, b))
    return point, direction


def axis_from_point_and_normal(point: Sequence[float],
                               normal: Sequence[float]) -> tuple[_Vec, _Vec]:
    """Axis through ``point`` along ``normal``."""
    origin = as_vec3(point, what='axis point')
    return origin, unit(as_vec3(normal, what='axis direction'))


def project_point_to_plane(point: Sequence[float], origin: Sequence[float],
                           normal: Sequence[float]) -> _Vec:
    p = as_vec3(point, what='projected point')
    o = as_vec3(origin, what='plane origin')
    n = unit(as_vec3(normal, what='plane normal'), code='zero_normal')
    return _sub(p, _scale(n, _dot(_sub(p, o), n)))


def project_point_to_axis(point: Sequence[float], origin: Sequence[float],
                          direction: Sequence[float]) -> _Vec:
    p = as_vec3(point, what='projected point')
    o = as_vec3(origin, what='axis origin')
    d = unit(as_vec3(direction, what='axis direction'))
    return _add(o, _scale(d, _dot(_sub(p, o), d)))


def intersect_axis_plane(
    axis_origin: Sequence[float], axis_dir: Sequence[float],
    plane_origin: Sequence[float], plane_normal: Sequence[float],
) -> _Vec:
    o = as_vec3(axis_origin, what='axis origin')
    d = unit(as_vec3(axis_dir, what='axis direction'))
    p0 = as_vec3(plane_origin, what='plane origin')
    n = unit(as_vec3(plane_normal, what='plane normal'), code='zero_normal')
    denom = _dot(d, n)
    if abs(denom) < _PARALLEL:
        raise ReferenceGeometryError(
            'the axis is parallel to the plane; they do not meet.',
            code='parallel_axis_plane')
    t = _dot(_sub(p0, o), n) / denom
    return _add(o, _scale(d, t))


def intersect_two_axes(
    o1: Sequence[float], d1: Sequence[float],
    o2: Sequence[float], d2: Sequence[float],
) -> _Vec:
    """Closest point of two axes (their midpoint when they skew)."""
    a = as_vec3(o1, what='first axis origin')
    b = as_vec3(o2, what='second axis origin')
    u = unit(as_vec3(d1, what='first axis direction'))
    v = unit(as_vec3(d2, what='second axis direction'))
    w = _sub(a, b)
    uu = 1.0
    vv = 1.0
    uv = _dot(u, v)
    uw = _dot(u, w)
    vw = _dot(v, w)
    det = uu * vv - uv * uv
    if abs(det) < _PARALLEL:
        raise ReferenceGeometryError(
            'the two axes are parallel; they do not define a point.',
            code='parallel_axes')
    t = (uv * vw - vv * uw) / det
    s = (uu * vw - uv * uw) / det
    p = _add(a, _scale(u, t))
    q = _add(b, _scale(v, s))
    gap = _norm(_sub(p, q))
    if gap > _COINCIDENT:
        raise ReferenceGeometryError(
            f'the two axes are skew by {gap:.3e} m; they do not meet.',
            code='skew_axes')
    return _scale(_add(p, q), 0.5)


def offset_along_axis(origin: Sequence[float], direction: Sequence[float],
                      distance: float) -> _Vec:
    o = as_vec3(origin, what='edge origin')
    d = unit(as_vec3(direction, what='edge direction'))
    return _add(o, _scale(d, float(distance)))


def orthonormal_frame(
    origin: Sequence[float],
    x_dir: Optional[Sequence[float]] = None,
    y_dir: Optional[Sequence[float]] = None,
    z_dir: Optional[Sequence[float]] = None,
) -> tuple[_Vec, _Vec, _Vec, _Vec]:
    """Right-handed orthonormal ``(origin, x, y, z)``.

    At least one axis is required. A missing axis is completed by
    cross product; a single axis is completed from world +X/+Y.
    """
    o = as_vec3(origin, what='coordinate-system origin')
    given = {
        'x': None if x_dir is None else unit(as_vec3(x_dir, what='x axis')),
        'y': None if y_dir is None else unit(as_vec3(y_dir, what='y axis')),
        'z': None if z_dir is None else unit(as_vec3(z_dir, what='z axis')),
    }
    if all(v is None for v in given.values()):
        raise ReferenceGeometryError(
            'coordinate_system needs at least one axis direction.',
            code='missing_axis')

    x, y, z = given['x'], given['y'], given['z']
    if x is not None and y is not None and z is None:
        z = unit(_cross(x, y), code='collinear_axes')
        y = unit(_cross(z, x), code='collinear_axes')
    elif x is not None and z is not None and y is None:
        y = unit(_cross(z, x), code='collinear_axes')
        z = unit(_cross(x, y), code='collinear_axes')
    elif y is not None and z is not None and x is None:
        x = unit(_cross(y, z), code='collinear_axes')
        y = unit(_cross(z, x), code='collinear_axes')
    elif x is not None and y is not None and z is not None:
        # Honour the supplied triple. A left-handed or skewed z is
        # refused, not replaced by x×y.
        if (abs(_dot(x, y)) > _FRAME_ORTHO
                or abs(_dot(y, z)) > _FRAME_ORTHO
                or abs(_dot(z, x)) > _FRAME_ORTHO):
            raise ReferenceGeometryError(
                'coordinate-system axes are not orthonormal.',
                code='not_orthonormal')
        handed = _dot(_cross(x, y), z)
        if handed < 0.0:
            raise ReferenceGeometryError(
                'coordinate-system axes are left-handed.',
                code='left_handed')
        if handed < 1.0 - _FRAME_ORTHO:
            raise ReferenceGeometryError(
                'coordinate-system z is inconsistent with x × y.',
                code='not_orthonormal')
    else:
        axis = x or y or z
        seed = (0.0, 1.0, 0.0) if abs(axis[0]) > 0.9 else (1.0, 0.0, 0.0)
        other = unit(_sub(seed, _scale(axis, _dot(seed, axis))),
                     code='collinear_axes')
        third = unit(_cross(axis, other), code='collinear_axes')
        if x is not None:
            y, z = other, third
        elif y is not None:
            z, x = other, third
        else:
            x, y = other, third
        z = unit(_cross(x, y), code='collinear_axes')
        y = unit(_cross(z, x), code='collinear_axes')

    if abs(_dot(x, y)) > 1e-6 or abs(_dot(y, z)) > 1e-6 or abs(_dot(z, x)) > 1e-6:
        raise ReferenceGeometryError(
            'coordinate-system axes are not orthonormal.',
            code='not_orthonormal')
    if _dot(_cross(x, y), z) < 0.0:
        raise ReferenceGeometryError(
            'coordinate-system axes are left-handed.',
            code='left_handed')
    return o, x, y, z


def frame_is_orthonormal(x: Sequence[float], y: Sequence[float],
                         z: Sequence[float], *, tol: float = 1e-9) -> bool:
    """True when ``(x, y, z)`` is a right-handed orthonormal triple."""
    try:
        xx = unit(as_vec3(x, what='x'))
        yy = unit(as_vec3(y, what='y'))
        zz = unit(as_vec3(z, what='z'))
    except ReferenceGeometryError:
        return False
    if abs(_norm(xx) - 1.0) > tol or abs(_norm(yy) - 1.0) > tol:
        return False
    if abs(_norm(zz) - 1.0) > tol:
        return False
    if abs(_dot(xx, yy)) > tol or abs(_dot(yy, zz)) > tol:
        return False
    if abs(_dot(zz, xx)) > tol:
        return False
    return abs(_dot(_cross(xx, yy), zz) - 1.0) <= tol
