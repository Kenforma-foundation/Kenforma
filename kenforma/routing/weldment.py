"""
kenforma.routing.weldment
=========================
Pure-Python geometry for an arc-filleted (G1) 3D pipe centerline.

``fillet_route(points_si, radius_si)`` turns a waypoint polyline into
straight legs joined by circular bends of one radius. Each bend is
tangent to both legs, so the wire is G1 everywhere. The OCC side
(``FeatureEvaluator``) builds the edges from these segments with
``GC_MakeArcOfCircle``; nothing here imports OCC.

``elbow_radius(nps, kind)`` is the ASME B16.9 90-degree elbow
center-to-end dimension A (long radius) or 1.0 x NPS (short radius),
in inches. For a 90-degree butt-weld elbow, A is the bend radius.
"""

from __future__ import annotations

import math
from typing import NamedTuple, Optional

# ASME B16.9 Table 6.1-1, 90 deg long-radius elbow, center-to-end A (in).
_B16_9_LR_A_IN = {
    0.5: 1.50, 0.75: 1.50, 1.0: 1.50, 1.25: 1.88, 1.5: 2.25,
    2.0: 3.00, 2.5: 3.75, 3.0: 4.50, 3.5: 5.25, 4.0: 6.00,
    5.0: 7.50, 6.0: 9.00, 8.0: 12.00, 10.0: 15.00, 12.0: 18.00,
    14.0: 21.00, 16.0: 24.00, 18.0: 27.00, 20.0: 30.00,
    22.0: 33.00, 24.0: 36.00,
}

# Below this deflection (rad) a corner is straight and gets no bend.
_STRAIGHT_RAD = 1e-9
# Above pi minus this a corner doubles back on itself.
_REVERSAL_RAD = 1e-6
_LEN_TOL_SI = 1e-12


class RouteError(ValueError):
    """A route that cannot be filleted. ``code`` names the reason."""

    def __init__(self, message: str, *, code: str):
        super().__init__(message)
        self.code = code


class RouteSegment(NamedTuple):
    """One piece of the centerline, SI metres.

    ``kind`` is ``'line'`` or ``'arc'``. A line uses ``start``/``end``;
    an arc also carries ``mid`` (a point on the arc), ``center`` and
    ``angle_rad`` (the bend angle).
    """

    kind: str
    start: tuple
    end: tuple
    mid: Optional[tuple] = None
    center: Optional[tuple] = None
    angle_rad: float = 0.0

    @property
    def length_si(self) -> float:
        if self.kind == 'arc':
            return _dist(self.center, self.start) * self.angle_rad
        return _dist(self.start, self.end)


def elbow_radius(nps: float, kind: str = 'LR') -> float:
    """ASME B16.9 90-degree elbow bend radius for ``nps``, in inches.

    ``kind='LR'`` reads the long-radius center-to-end table (NPS 1/2
    to 24). ``kind='SR'`` is 1.0 x NPS, tabulated for NPS 1 to 24.
    """
    key = float(nps)
    kind_up = str(kind).upper()
    if kind_up == 'LR':
        if key not in _B16_9_LR_A_IN:
            raise RouteError(
                f"elbow_radius: NPS {nps} has no ASME B16.9 long-radius "
                f"elbow (NPS 1/2 to 24).", code='elbow_size')
        return _B16_9_LR_A_IN[key]
    if kind_up == 'SR':
        if key not in _B16_9_LR_A_IN or key < 1.0:
            raise RouteError(
                f"elbow_radius: NPS {nps} has no ASME B16.9 short-radius "
                f"elbow (NPS 1 to 24).", code='elbow_size')
        return key
    raise RouteError(
        f"elbow_radius: kind must be 'LR' or 'SR', got {kind!r}.",
        code='elbow_kind')


def _sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _add(a, b, s=1.0):
    return (a[0] + s * b[0], a[1] + s * b[1], a[2] + s * b[2])


def _norm(v):
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _dist(a, b):
    return _norm(_sub(a, b))


def _unit(v):
    n = _norm(v)
    return (v[0] / n, v[1] / n, v[2] / n)


def _dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def fillet_route(points_si, radius_si: float) -> tuple:
    """Straight legs plus tangent circular bends through ``points_si``.

    ``points_si`` is two or more ``(x, y, z)`` in metres; ``radius_si``
    is the centerline bend radius in metres. Straight-through corners
    get no bend. Raises :class:`RouteError` for a zero-length leg, a
    corner that doubles back, or a radius whose bends overrun a leg.
    """
    pts = [tuple(float(c) for c in p) for p in points_si]
    if len(pts) < 2:
        raise RouteError(
            'fillet_route: needs at least two points.', code='too_few')
    radius = float(radius_si)
    if not math.isfinite(radius) or radius <= 0.0:
        raise RouteError(
            f'fillet_route: bend radius must be > 0, got {radius_si!r}.',
            code='radius')
    legs = []
    for i in range(len(pts) - 1):
        length = _dist(pts[i], pts[i + 1])
        if length <= _LEN_TOL_SI:
            raise RouteError(
                f'fillet_route: leg {i + 1} (points {i} to {i + 1}) has '
                f'zero length.', code='zero_leg')
        legs.append((_unit(_sub(pts[i + 1], pts[i])), length))
    # Setback (tangent length) at each interior corner.
    corners = {}
    for i in range(1, len(pts) - 1):
        d_in, d_out = legs[i - 1][0], legs[i][0]
        cos_t = max(-1.0, min(1.0, _dot(d_in, d_out)))
        theta = math.acos(cos_t)
        if theta < _STRAIGHT_RAD:
            continue
        if theta > math.pi - _REVERSAL_RAD:
            raise RouteError(
                f'fillet_route: the route doubles back at point {i}.',
                code='reversal')
        corners[i] = (theta, radius * math.tan(theta / 2.0))
    for i, (_, length) in enumerate(legs):
        used = corners.get(i, (0.0, 0.0))[1] + corners.get(i + 1, (0.0, 0.0))[1]
        if used > length + _LEN_TOL_SI:
            raise RouteError(
                f'fillet_route: leg {i + 1} is {length * 1000.0:.3f} mm but '
                f'its bends need {used * 1000.0:.3f} mm at a '
                f'{radius * 1000.0:.3f} mm bend radius.', code='leg_short')
    segments = []
    cursor = pts[0]
    for i in range(1, len(pts)):
        corner = corners.get(i)
        if corner is None:
            if i == len(pts) - 1:
                if _dist(cursor, pts[i]) > _LEN_TOL_SI:
                    segments.append(RouteSegment('line', cursor, pts[i]))
            continue
        theta, setback = corner
        d_in, d_out = legs[i - 1][0], legs[i][0]
        a = _add(pts[i], d_in, -setback)
        b = _add(pts[i], d_out, setback)
        if _dist(cursor, a) > _LEN_TOL_SI:
            segments.append(RouteSegment('line', cursor, a))
        bis = _unit(_sub(d_out, d_in))
        center = _add(pts[i], bis, radius / math.cos(theta / 2.0))
        mid = _add(center, _unit(_sub(pts[i], center)), radius)
        segments.append(RouteSegment(
            'arc', a, b, mid=mid, center=center, angle_rad=theta))
        cursor = b
    return tuple(segments)
