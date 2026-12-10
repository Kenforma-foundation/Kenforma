"""Containing (r, z) shells for a clash pre-check.

A shell is a set in the half-plane of some axis that contains the
face. Two shells are at least ``hypot(radial gap, axial gap)`` apart
in 3D. An over-wide shell fails to prove a gap. It does not invent one.

A cylinder or cone contributes its exact radius only when its axis is
the query axis, with no angular tolerance. A tilt uses the face
bounding box instead. Near-parallel and near-coincident snaps are not
widened here because they are not taken.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np


def interval_gap(a0: float, a1: float, b0: float, b1: float) -> float:
    """Gap between two closed intervals. 0 when they meet or overlap."""
    if a1 < b0:
        return b0 - a1
    if b1 < a0:
        return a0 - b1
    return 0.0


def shell_gap(a, b) -> float:
    """Lower bound from two containing ``(r0, r1, z0, z1)`` boxes."""
    return math.hypot(
        interval_gap(a[0], a[1], b[0], b[1]),
        interval_gap(a[2], a[3], b[2], b[3]),
    )


def _dot(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def _cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def _norm(a) -> float:
    return math.sqrt(_dot(a, a))


def _unit(a):
    n = _norm(a)
    if n == 0.0:
        return (0.0, 0.0, 1.0)
    return (a[0] / n, a[1] / n, a[2] / n)


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def _scale(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


@dataclass(frozen=True)
class Axis:
    origin: tuple
    direction: tuple

    def frame(self):
        z = self.direction
        helper = (1.0, 0.0, 0.0) if abs(z[0]) < 0.9 else (0.0, 1.0, 0.0)
        x = _unit(_cross(helper, z))
        y = _cross(z, x)
        return x, y, z

    def rz(self, p) -> tuple[float, float]:
        v = _sub(p, self.origin)
        z = _dot(v, self.direction)
        radial = _sub(v, _scale(self.direction, z))
        return math.sqrt(_dot(radial, radial)), z

    def point_at(self, r: float, z: float, theta: float):
        x, y, _z = self.frame()
        radial = _add(_scale(x, math.cos(theta)), _scale(y, math.sin(theta)))
        return _add(self.origin, _add(_scale(radial, r), _scale(self.direction, z)))


def canonical_axis(origin, direction):
    """Axis line plus a key that matches only that same line.

    The key is the exact direction and foot. It is not rounded, so two
    lines a fraction of a millimetre apart stay different axes.
    """
    d = _unit(direction)
    if (d[2] < 0.0
            or (d[2] == 0.0 and d[1] < 0.0)
            or (d[2] == 0.0 and d[1] == 0.0 and d[0] < 0.0)):
        d = _scale(d, -1.0)
    foot = _add(origin, _scale(d, -_dot(origin, d)))
    axis = Axis(foot, d)
    return axis, (d, foot)


def _on_axis(loc, direction, axis: Axis) -> bool:
    """True when ``direction`` through ``loc`` is exactly ``axis``.

    Equality is bitwise after normalising. A tilt of a few microradians
    is not this axis, and its shell is the face box.
    """
    d = _unit(direction)
    if d != axis.direction and _scale(d, -1.0) != axis.direction:
        return False
    return axis.rz(loc)[0] == 0.0


def face_shell(face, axis: Axis):
    """A containing ``(r0, r1, z0, z1)`` box for one face."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cone, GeomAbs_Cylinder, GeomAbs_Plane

    surf = BRepAdaptor_Surface(face)
    kind = surf.GetType()
    u0, u1, v0, v1 = breptools.UVBounds(face)
    if kind == GeomAbs_Cylinder:
        got = _cylinder_shell(surf, u0, u1, v0, v1, axis)
        if got is not None:
            return got
    elif kind == GeomAbs_Cone:
        got = _cone_shell(surf, v0, v1, axis)
        if got is not None:
            return got
    elif kind == GeomAbs_Plane:
        got = _plane_shell(face, surf, axis)
        if got is not None:
            return got
    return _aabb_shell(face, axis)


def _xyz(p):
    return (p.X(), p.Y(), p.Z())


def _dir(d):
    return (d.X(), d.Y(), d.Z())


def _cylinder_shell(surf, _u0, _u1, v0, v1, axis: Axis):
    cyl = surf.Cylinder()
    loc = _xyz(cyl.Location())
    direction = _dir(cyl.Axis().Direction())
    if not _on_axis(loc, direction, axis):
        return None
    radius = float(cyl.Radius())
    d = _unit(direction)
    z0 = axis.rz(_add(loc, _scale(d, v0)))[1]
    z1 = axis.rz(_add(loc, _scale(d, v1)))[1]
    # The UV rectangle contains the trimmed face, so this z span
    # contains the face. The radius is exact on that axis.
    lo, hi = (z0, z1) if z0 <= z1 else (z1, z0)
    return (radius, radius, lo, hi)


def _cone_shell(surf, v0, v1, axis: Axis):
    cone = surf.Cone()
    loc = _xyz(cone.Location())
    direction = _dir(cone.Axis().Direction())
    if not _on_axis(loc, direction, axis):
        return None
    semi = float(cone.SemiAngle())
    ref = float(cone.RefRadius())
    d = _unit(direction)

    def end(v):
        rad = ref + v * math.sin(semi)
        point = _add(loc, _scale(d, v * math.cos(semi)))
        # Radius is absolute. The point on the axis is only the centre.
        return abs(rad), axis.rz(point)[1]

    r_a, z_a = end(v0)
    r_b, z_b = end(v1)
    if (ref + v0 * math.sin(semi)) * (ref + v1 * math.sin(semi)) < 0.0:
        r0 = 0.0
    else:
        r0 = min(r_a, r_b)
    return (r0, max(r_a, r_b), min(z_a, z_b), max(z_a, z_b))


def _plane_shell(face, surf, axis: Axis):
    plane = surf.Plane()
    normal = _unit(_dir(plane.Axis().Direction()))
    if normal != axis.direction and _scale(normal, -1.0) != axis.direction:
        return None
    boundary = _boundary_rz(face, axis)
    if boundary is None:
        return None
    r0, r1, _z0, _z1 = boundary
    origin = _xyz(plane.Location())
    z_plane = axis.rz(origin)[1]
    pierce = axis.point_at(0.0, z_plane, 0.0)
    if _point_on_face(face, pierce):
        r0 = min(r0, 0.0)
    return (min(r0, r1), max(r0, r1), z_plane, z_plane)


def _point_on_face(face, point) -> bool:
    from OCC.Core.BRepClass import BRepClass_FaceClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_ON
    from OCC.Core.gp import gp_Pnt

    clf = BRepClass_FaceClassifier()
    clf.Perform(
        face, gp_Pnt(float(point[0]), float(point[1]), float(point[2])), 1e-7,
    )
    state = clf.State()
    return state == TopAbs_IN or state == TopAbs_ON


def _boundary_rz(face, axis: Axis):
    """Exact (r, z) of the boundary, or None if an edge is not exact."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
    from OCC.Core.GeomAbs import GeomAbs_Circle, GeomAbs_Line
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    r0 = float('inf')
    r1 = 0.0
    z0 = float('inf')
    z1 = float('-inf')
    found = False
    walk = TopExp_Explorer(face, TopAbs_EDGE)
    while walk.More():
        edge = topods.Edge(walk.Current())
        curve = BRepAdaptor_Curve(edge)
        t_a, t_b = curve.FirstParameter(), curve.LastParameter()
        kind = curve.GetType()
        if kind == GeomAbs_Line:
            lin = curve.Line()
            rr0, rr1, zz0, zz1 = line_rz_extrema(
                _xyz(lin.Location()), _dir(lin.Direction()), t_a, t_b, axis,
            )
        elif kind == GeomAbs_Circle:
            circ = curve.Circle()
            pos = circ.Position()
            rr0, rr1, zz0, zz1 = circle_rz_extrema(
                _xyz(circ.Location()), float(circ.Radius()),
                _unit(_dir(pos.XDirection())),
                _unit(_dir(pos.YDirection())),
                axis, t_a, t_b,
            )
        else:
            return None
        r0 = min(r0, rr0)
        r1 = max(r1, rr1)
        z0 = min(z0, zz0)
        z1 = max(z1, zz1)
        found = True
        walk.Next()
    if not found:
        return None
    return r0, r1, z0, z1


def _aabb_shell(face, axis: Axis):
    """(r, z) box of the face AABB. Contains the face."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(face, box)
    if box.IsVoid():
        return (0.0, 0.0, 0.0, 0.0)
    x0, y0, z0, x1, y1, z1 = box.Get()
    corners = [
        (x0, y0, z0), (x0, y0, z1), (x0, y1, z0), (x0, y1, z1),
        (x1, y0, z0), (x1, y0, z1), (x1, y1, z0), (x1, y1, z1),
    ]
    r_max = 0.0
    z_min = float('inf')
    z_max = float('-inf')
    for corner in corners:
        r, z = axis.rz(corner)
        r_max = max(r_max, r)
        z_min = min(z_min, z)
        z_max = max(z_max, z)
    r_min = _axis_to_aabb_distance(axis, (x0, y0, z0, x1, y1, z1))
    return (r_min, max(r_max, r_min), z_min, z_max)


def _axis_to_aabb_distance(axis: Axis, box) -> float:
    """Minimum distance from an axis line to an AABB."""
    if _line_hits_aabb(axis, box):
        return 0.0
    x0, y0, z0, x1, y1, z1 = box
    corners = [
        (x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
        (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1),
    ]
    edges = (
        (0, 1), (1, 2), (2, 3), (3, 0),
        (4, 5), (5, 6), (6, 7), (7, 4),
        (0, 4), (1, 5), (2, 6), (3, 7),
    )
    best = float('inf')
    for i, j in edges:
        best = min(best, _segment_axis_distance(corners[i], corners[j], axis))
    return best


def _line_hits_aabb(axis: Axis, box) -> bool:
    origin = axis.origin
    direction = axis.direction
    t_min = float('-inf')
    t_max = float('inf')
    bmin = box[:3]
    bmax = box[3:]
    for i in range(3):
        if abs(direction[i]) < 1e-15:
            if origin[i] < bmin[i] or origin[i] > bmax[i]:
                return False
            continue
        inv = 1.0 / direction[i]
        t1 = (bmin[i] - origin[i]) * inv
        t2 = (bmax[i] - origin[i]) * inv
        if t1 > t2:
            t1, t2 = t2, t1
        t_min = max(t_min, t1)
        t_max = min(t_max, t2)
        if t_min > t_max:
            return False
    return True


def _segment_axis_distance(p, q, axis: Axis) -> float:
    direction = _sub(q, p)
    offset = _sub(p, axis.origin)
    along = axis.direction
    axz = _cross(offset, along)
    bxz = _cross(direction, along)
    aa = _dot(bxz, bxz)
    bb = 2.0 * _dot(axz, bxz)
    if aa < 1e-18:
        t = 0.0
    else:
        t = min(1.0, max(0.0, -bb / (2.0 * aa)))
    return axis.rz(_add(p, _scale(direction, t)))[0]


def line_rz_extrema(p0, d, t0, t1, axis: Axis):
    """Exact r, z range of point = p0 + t d for t in [t0, t1]."""
    def at(t):
        return axis.rz(_add(p0, _scale(d, t)))

    ts = [t0, t1]
    xhat, yhat, _zhat = axis.frame()
    v0 = _sub(p0, axis.origin)
    x0, y0 = _dot(v0, xhat), _dot(v0, yhat)
    dx, dy = _dot(d, xhat), _dot(d, yhat)
    quad = dx * dx + dy * dy
    if quad > 1e-18:
        # d/dt r^2 = 0 at t = -(x0 dx + y0 dy) / (dx^2 + dy^2).
        t = -(x0 * dx + y0 * dy) / quad
        if t0 <= t <= t1:
            ts.append(t)
    rs = []
    zs = []
    for t in ts:
        r, z = at(t)
        rs.append(r)
        zs.append(z)
    return min(rs), max(rs), min(zs), max(zs)


def circle_rz_extrema(center, radius, x_dir, y_dir, axis: Axis, t0, t1):
    """Exact r and z range of a circular arc about ``axis``."""
    samples = [t0, t1]
    cx, cy, _cz = _local_xy(center, axis)
    px = radius * _dot(x_dir, axis.frame()[0])
    py = radius * _dot(x_dir, axis.frame()[1])
    qx = radius * _dot(y_dir, axis.frame()[0])
    qy = radius * _dot(y_dir, axis.frame()[1])
    for t in _r2_critical_ts(cx, cy, px, py, qx, qy):
        if _in_angle_range(t, t0, t1):
            samples.append(t)
    zx = radius * _dot(x_dir, axis.direction)
    zy = radius * _dot(y_dir, axis.direction)
    for t in _z_critical_ts(zx, zy):
        if _in_angle_range(t, t0, t1):
            samples.append(t)
    rs = []
    zs = []
    for t in samples:
        point = _add(center, _add(
            _scale(x_dir, radius * math.cos(t)),
            _scale(y_dir, radius * math.sin(t)),
        ))
        r, z = axis.rz(point)
        rs.append(r)
        zs.append(z)
    return min(rs), max(rs), min(zs), max(zs)


def _local_xy(p, axis: Axis):
    v = _sub(p, axis.origin)
    x, y, z = axis.frame()
    return _dot(v, x), _dot(v, y), _dot(v, z)


def _r2_critical_ts(cx, cy, px, py, qx, qy):
    """Angles where r^2 about Z is stationary for a circle in local XY."""
    p_coeff = px * qx + py * qy
    q_coeff = 0.5 * ((qx * qx - px * px) + (qy * qy - py * py))
    a_coeff = cx * qx + cy * qy
    b_coeff = -(cx * px + cy * py)
    coeffs = [
        p_coeff - a_coeff,
        -4.0 * q_coeff + 2.0 * b_coeff,
        -6.0 * p_coeff,
        4.0 * q_coeff + 2.0 * b_coeff,
        p_coeff + a_coeff,
    ]
    scale = max(abs(c) for c in coeffs)
    if scale < 1e-18:
        return [math.pi, -math.pi]
    normed = [c / scale for c in coeffs]
    while len(normed) > 1 and abs(normed[0]) < 1e-12:
        normed.pop(0)
    ts = []
    for root in np.roots(normed):
        if abs(root.imag) > 1e-8:
            continue
        ts.append(2.0 * math.atan(float(root.real)))
    ts.append(math.pi)
    ts.append(-math.pi)
    return ts


def _z_critical_ts(zx, zy):
    """Angles where z = zx cos t + zy sin t is stationary."""
    if math.hypot(zx, zy) < 1e-15:
        return []
    ang = math.atan2(zy, zx)
    return [ang, ang + math.pi]


def _in_angle_range(t, t0, t1) -> bool:
    span = t1 - t0
    if span >= 2.0 * math.pi - 1e-8:
        return True
    rel = (t - t0) % (2.0 * math.pi)
    return -1e-7 <= rel <= span + 1e-7
