"""A4 sketch relations: merge, equal curve length, and G2 curvature.

Factories live on ``Sketch``. Residuals live in
``ConstraintBuilder``. This module holds the shared refusals,
ownership / projection, curve-length, and G0/G1 contact checks.

Style splines are not on main — ``equal_curve_length`` accepts the
points / parametric / explicit ``SketchCurve`` forms that are.
"""

from __future__ import annotations

import math

import numpy as np

from kenforma.sketch._base import SketchPlane
from kenforma.sketch._entities_curve import (
    SketchConstruction, SketchCurve,
)
from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint
from kenforma.sketch._unresolved import UnresolvedOperand

CONTACT_TOL_M = 1e-9
TANGENT_TOL = 1e-9

MERGE_SELF = (
    'sk.merge needs two distinct points; '
    'the same point twice is not a residual'
)
MERGE_TYPES = (
    'sk.merge needs two points; '
    'got {lhs} and {rhs}'
)
MERGE_FIRST_OWNED = (
    'sk.merge pins the first point; it must belong to this sketch'
)
EQUAL_SELF = (
    'sk.equal_curve_length needs two distinct curves '
    '(line, arc, or spline); the same curve twice is not a residual'
)
EQUAL_TYPES = (
    'sk.equal_curve_length needs a line, arc, or spline; '
    'got {lhs} and {rhs}'
)
CURVATURE_TYPES = (
    'sk.curvature needs a spline and a curve '
    '(line, arc, or spline); got {lhs} and {rhs}'
)
CURVATURE_SELF = (
    'sk.curvature cannot constrain a curve to itself'
)
CURVATURE_CONTACT = (
    'sk.curvature needs endpoint contact; '
    'the spline and curve do not touch at an end'
)
CURVATURE_TANGENT = (
    'sk.curvature needs tangency at the contact end; '
    'the pair is not already tangent'
)

_LENGTH_CURVES = (SketchLine, SketchArc, SketchCurve)
_CURVATURE_CURVES = (SketchLine, SketchArc, SketchCurve)


def unwrap(entity):
    """Unwrap construction wrappers. Same walk as ConstraintBuilder._geom."""
    while isinstance(entity, SketchConstruction):
        entity = entity.underlying
    return entity


def is_unresolved(entity) -> bool:
    raw = unwrap(entity)
    return isinstance(raw, UnresolvedOperand)


def _type_name(entity) -> str:
    raw = unwrap(entity)
    return type(raw).__name__


def require_point_pair(a, b):
    """Return unwrapped points, or raise for self-merge / wrong types.

    ``UnresolvedOperand`` is left for the dangling path.
    """
    if is_unresolved(a) or is_unresolved(b):
        return unwrap(a), unwrap(b)
    lhs, rhs = unwrap(a), unwrap(b)
    if not (isinstance(lhs, SketchPoint) and isinstance(rhs, SketchPoint)):
        raise ValueError(MERGE_TYPES.format(
            lhs=_type_name(a), rhs=_type_name(b),
        ))
    if lhs is rhs:
        raise ValueError(MERGE_SELF)
    return lhs, rhs


def require_length_pair(a, b):
    """Return unwrapped length-capable curves, or raise."""
    if is_unresolved(a) or is_unresolved(b):
        return unwrap(a), unwrap(b)
    lhs, rhs = unwrap(a), unwrap(b)
    if not (
        isinstance(lhs, _LENGTH_CURVES) and isinstance(rhs, _LENGTH_CURVES)
    ):
        raise ValueError(EQUAL_TYPES.format(
            lhs=_type_name(a), rhs=_type_name(b),
        ))
    if lhs is rhs:
        raise ValueError(EQUAL_SELF)
    return lhs, rhs


def require_curvature_pair(spline, curve):
    """Return unwrapped (spline, curve), or raise."""
    if is_unresolved(spline) or is_unresolved(curve):
        return unwrap(spline), unwrap(curve)
    lhs, rhs = unwrap(spline), unwrap(curve)
    if not (
        isinstance(lhs, SketchCurve) and isinstance(rhs, _CURVATURE_CURVES)
    ):
        raise ValueError(CURVATURE_TYPES.format(
            lhs=_type_name(spline), rhs=_type_name(curve),
        ))
    if lhs is rhs:
        raise ValueError(CURVATURE_SELF)
    return lhs, rhs


def owns_point(sketch, point) -> bool:
    """True when ``point`` is registered on ``sketch`` (or is its origin)."""
    raw = unwrap(point)
    if not isinstance(raw, SketchPoint):
        return False
    if raw is getattr(sketch, '_origin', None):
        return True
    points = getattr(sketch, '_points', None) or {}
    if raw in points.values():
        return True
    for line in (getattr(sketch, '_lines', None) or {}).values():
        if raw is line.start or raw is line.end:
            return True
    for arc in (getattr(sketch, '_arcs', None) or {}).values():
        if raw is arc.center or raw is arc.start or raw is arc.end:
            return True
    for circle in (getattr(sketch, '_circles', None) or {}).values():
        if raw is getattr(circle, 'center', None):
            return True
    return False


def _uv_to_xyz(plane, u: float, v: float) -> tuple[float, float, float]:
    if plane is SketchPlane.XZ:
        return u, 0.0, v
    if plane is SketchPlane.YZ:
        return 0.0, u, v
    return u, v, 0.0


def _xyz_to_uv(plane, x: float, y: float, z: float) -> tuple[float, float]:
    if plane is SketchPlane.XZ:
        return x, z
    if plane is SketchPlane.YZ:
        return y, z
    return x, y


def project_point_uv(sketch, point) -> tuple[float, float]:
    """``point`` in ``sketch``'s plane (SI metres).

    A foreign point is lifted from the plane stored on it (or XY)
    and projected onto this sketch. Same-plane is the identity.
    """
    u = float(point.x)
    v = float(point.y)
    src = getattr(point, '_plane', None)
    dst = getattr(sketch, '_plane', None)
    if src is None or dst is None or src is dst:
        return u, v
    x, y, z = _uv_to_xyz(src, u, v)
    return _xyz_to_uv(dst, x, y, z)


def point_pair_key(a, b) -> frozenset:
    return frozenset((id(unwrap(a)), id(unwrap(b))))


def merge_pair_already_coincident(sketch, expr) -> bool:
    """True when an earlier coincident / merge already names this pair."""
    pair = point_pair_key(expr.lhs, expr.rhs)
    if len(pair) != 2:
        return False
    for item in getattr(sketch, 'constraints', ()):
        if item is expr:
            break
        if getattr(item, 'is_reference', False):
            continue
        if getattr(item, 'kind', None) not in ('coincident', 'merge'):
            continue
        if point_pair_key(item.lhs, item.rhs) == pair:
            return True
    return False


def polyline_length(points) -> float:
    pts = np.asarray(points, dtype=float)
    if len(pts) < 2:
        return 0.0
    deltas = np.diff(pts, axis=0)
    return float(np.sum(np.hypot(deltas[:, 0], deltas[:, 1])))


def curve_length_si(entity) -> float:
    """Authored SI length of a line, arc, or spline."""
    geom = unwrap(entity)
    if isinstance(geom, SketchLine):
        return float(geom.length)
    if isinstance(geom, SketchArc):
        return float(abs(geom.radius * geom.sweep_angle))
    if isinstance(geom, SketchCurve):
        return polyline_length(geom.evaluate())
    raise TypeError(
        f'curve_length_si expected a line, arc, or spline, '
        f'got {type(geom).__name__}'
    )


def _unit(dx: float, dy: float) -> tuple[float, float]:
    mag = math.hypot(dx, dy)
    if mag < 1e-15:
        raise ValueError(
            'end tangent is undefined: the built curve is '
            'stationary at that end'
        )
    return (dx / mag, dy / mag)


def _signed_kappa(d1, d2) -> float:
    """Signed curvature from first and second derivatives (1/metres).

    κ = (x′y″ − y′x″) / |v|³. CCW positive. A vanishing first
    derivative is a degenerate built curve, not a flat end.
    """
    speed2 = float(d1[0]) ** 2 + float(d1[1]) ** 2
    if speed2 < 1e-30:
        raise ValueError(
            'end curvature is undefined: the built curve has a '
            'vanishing derivative at that end'
        )
    cross = float(d1[0]) * float(d2[1]) - float(d1[1]) * float(d2[0])
    return cross / (speed2 ** 1.5)


def _bezier_end_frame(span, *, at_start: bool):
    """Position, interior tangent, signed κ of a cubic Bézier end."""
    b0, b1, b2, b3 = (np.asarray(p, dtype=float) for p in span)
    if at_start:
        pos = b0
        d1 = 3.0 * (b1 - b0)
        d2 = 6.0 * (b2 - 2.0 * b1 + b0)
        tan = _unit(float(d1[0]), float(d1[1]))
    else:
        pos = b3
        d1 = 3.0 * (b3 - b2)
        d2 = 6.0 * (b3 - 2.0 * b2 + b1)
        tan = _unit(float(-d1[0]), float(-d1[1]))
    return ((float(pos[0]), float(pos[1])), tan, _signed_kappa(d1, d2))


def _polyline_end_frame(samples, *, at_start: bool):
    """κ of the built polyline from end derivatives, not raw nodes."""
    pts = np.asarray(samples, dtype=float)
    if len(pts) < 3:
        raise ValueError(
            'end curvature needs the built curve to have at least '
            'three samples'
        )
    if at_start:
        p0, p1, p2 = pts[0], pts[1], pts[2]
        d1 = p1 - p0
        d2 = p2 - 2.0 * p1 + p0
        tan = _unit(float(d1[0]), float(d1[1]))
    else:
        p0, p1, p2 = pts[-3], pts[-2], pts[-1]
        d1 = p2 - p1
        d2 = p2 - 2.0 * p1 + p0
        tan = _unit(float(-d1[0]), float(-d1[1]))
    return (
        (float((pts[0] if at_start else pts[-1])[0]),
         float((pts[0] if at_start else pts[-1])[1])),
        tan,
        _signed_kappa(d1, d2),
    )


def _spline_end_frames(curve: SketchCurve):
    """Start/end frames of the curve that ``evaluate`` actually builds."""
    if curve.form == 'points' and getattr(curve, '_points', None) is not None:
        scale = curve._length_to_si(1.0)
        pts = np.asarray(curve._points, dtype=float) * scale
        if len(pts) < 2:
            raise ValueError(
                'end frames need a built curve with at least two nodes'
            )
        if len(pts) == 2:
            tx, ty = _unit(
                float(pts[1, 0] - pts[0, 0]),
                float(pts[1, 1] - pts[0, 1]),
            )
            start = ((float(pts[0, 0]), float(pts[0, 1])), (tx, ty), 0.0)
            end = ((float(pts[-1, 0]), float(pts[-1, 1])), (-tx, -ty), 0.0)
            return start, end
        from kenforma.sketch._catmull import bezier_spans
        spans = bezier_spans(pts, bool(curve.closed))
        if not spans:
            raise ValueError('end frames need a built curve with a span')
        return (
            _bezier_end_frame(spans[0], at_start=True),
            _bezier_end_frame(spans[-1], at_start=False),
        )
    samples = np.asarray(curve.evaluate(), dtype=float)
    if len(samples) < 3:
        raise ValueError(
            'end frames need the built curve to have at least '
            'three samples'
        )
    return (
        _polyline_end_frame(samples, at_start=True),
        _polyline_end_frame(samples, at_start=False),
    )


def curve_end_frames(entity) -> tuple[tuple, tuple]:
    """``((xy, tangent, kappa), (xy, tangent, kappa))`` at start and end.

    Tangent is the unit direction along the curve from that end
    toward the interior. Kappa is signed (CCW positive).
    """
    geom = unwrap(entity)
    if isinstance(geom, SketchLine):
        sx, sy = float(geom.start.x), float(geom.start.y)
        ex, ey = float(geom.end.x), float(geom.end.y)
        tx, ty = _unit(ex - sx, ey - sy)
        start = ((sx, sy), (tx, ty), 0.0)
        end = ((ex, ey), (-tx, -ty), 0.0)
        return start, end
    if isinstance(geom, SketchArc):
        sx, sy = float(geom.start.x), float(geom.start.y)
        ex, ey = float(geom.end.x), float(geom.end.y)
        cx, cy = float(geom.center.x), float(geom.center.y)
        sweep = float(geom.sweep_angle)
        sign = 1.0 if sweep >= 0.0 else -1.0
        radius = abs(float(geom.radius))
        kappa = sign / radius if radius > 1e-15 else 0.0
        # Interior tangent: CCW is (-sin θ, cos θ) at the start.
        stx, sty = _unit(sign * -(sy - cy), sign * (sx - cx))
        etx, ety = _unit(sign * (ey - cy), sign * -(ex - cx))
        return (((sx, sy), (stx, sty), kappa),
                ((ex, ey), (etx, ety), kappa))
    if isinstance(geom, SketchCurve):
        return _spline_end_frames(geom)
    raise TypeError(
        f'curve_end_frames expected a line, arc, or spline, '
        f'got {type(geom).__name__}'
    )


def _existing_contact_or_tangent(sketch, a, b, *, kind: str) -> bool:
    """True when an earlier coincident/merge or tangent names this pair."""
    pair = frozenset((id(unwrap(a)), id(unwrap(b))))
    want = ('coincident', 'merge') if kind == 'contact' else ('tangent',)
    for item in getattr(sketch, 'constraints', ()):
        if getattr(item, 'is_reference', False):
            continue
        if getattr(item, 'kind', None) not in want:
            continue
        if point_pair_key(item.lhs, item.rhs) == pair:
            return True
    return False


def contact_and_tangency(sketch, spline, curve):
    """Closest end-pair, or raise if the pair is not already G0+G1.

    Curvature does **not** invent coincident or tangent. The pair
    must already touch at an end and already be tangent there
    (geometric G0/G1, or an authored coincident / merge / tangent).
    """
    spline, curve = unwrap(spline), unwrap(curve)
    s_frames = curve_end_frames(spline)
    c_frames = curve_end_frames(curve)
    best = None
    best_dist = None
    for s_end, s_frame in enumerate(s_frames):
        for c_end, c_frame in enumerate(c_frames):
            dist = math.hypot(
                s_frame[0][0] - c_frame[0][0],
                s_frame[0][1] - c_frame[0][1],
            )
            if best_dist is None or dist < best_dist:
                best_dist = dist
                best = (s_end, c_end, s_frame, c_frame)

    has_constraint_contact = _existing_contact_or_tangent(
        sketch, spline, curve, kind='contact',
    )
    if best is None:
        raise ValueError(CURVATURE_CONTACT)
    s_end, c_end, s_frame, c_frame = best
    if best_dist > CONTACT_TOL_M and not has_constraint_contact:
        raise ValueError(CURVATURE_CONTACT)

    stx, sty = s_frame[1]
    ctx, cty = c_frame[1]
    # Interior tangents at a joint face opposite ways when G1;
    # also accept the same-direction spelling.
    aligned = abs(abs(stx * ctx + sty * cty) - 1.0)
    has_tangent = _existing_contact_or_tangent(
        sketch, spline, curve, kind='tangent',
    )
    if aligned > TANGENT_TOL and not has_tangent:
        raise ValueError(CURVATURE_TANGENT)
    return {
        'spline_end': 'start' if s_end == 0 else 'end',
        'curve_end': 'start' if c_end == 0 else 'end',
        'spline_kappa': float(s_frame[2]),
        'curve_kappa': float(c_frame[2]),
    }
