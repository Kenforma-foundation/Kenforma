"""3D model-curve reference used by Convert Entities and Pierce.

Convert Entities (#3581) projects a named model edge onto the sitting
sketch. Pierce reuses the same edge resolution — ``part.named_edge``
plus :class:`~kenforma.geometry.edge.EdgeFrame` for lines and circles
— and intersects the curve with the sketch plane.

Coordinates are SI metres. ``NamedEdge.start`` / ``end`` speak
millimetres; this module converts at the boundary.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Optional

from kenforma.geometry.sketch_frame import SketchPlaneFrame


# Direction·normal below this is parallel (same band as reference.py).
_PARALLEL = 1e-7
# A point this close to the plane is on it (1 nm).
_ON_PLANE = 1e-9
# Bounded-parameter slop so a hit at an endpoint is kept.
_PARAM_SLOP = 1e-9
_MM_TO_M = 1e-3
_SAMPLE_STEPS = 64

MSG_PARALLEL = 'sk.pierce: curve is parallel to the sketch plane'
MSG_NO_CROSS = 'sk.pierce: curve does not cross the sketch plane'


def _unresolved_message(ident) -> str:
    label = ident if ident not in (None, '') else 'that edge'
    return f'sk.pierce: edge reference {label!r} cannot be resolved'


class PierceError(ValueError):
    """A pierce relation could not be built."""

    def __init__(self, message: str, code: str):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ModelCurve:
    """A 3D model curve that can pierce a sketch plane, in SI metres.

    Tests construct these without OCC. The live path fills the same
    fields from a :class:`~kenforma.geometry.edge.NamedEdge` — the
    Convert Entities model-reference mechanism.
    """

    kind: str
    identifier: str = ''
    start: Optional[tuple] = None
    end: Optional[tuple] = None
    midpoint: Optional[tuple] = None
    center: Optional[tuple] = None
    axis: Optional[tuple] = None
    radius: Optional[float] = None
    closed: bool = False
    samples: Optional[tuple] = None


def resolve_model_curve(curve3d_or_edge, *, part=None) -> tuple[ModelCurve, str]:
    """``(ModelCurve, identifier)`` from a NamedEdge, id, or curve."""
    if isinstance(curve3d_or_edge, ModelCurve):
        ident = str(curve3d_or_edge.identifier or '')
        return curve3d_or_edge, ident
    if isinstance(curve3d_or_edge, str):
        ident = curve3d_or_edge.strip()
        if not ident:
            raise PierceError(_unresolved_message(ident), 'unresolved')
        if part is None:
            raise PierceError(_unresolved_message(ident), 'unresolved')
        try:
            edge = part.named_edge(ident)
        except Exception as exc:
            raise PierceError(_unresolved_message(ident), 'unresolved') from exc
        return curve_from_named_edge(edge), ident
    ident = str(getattr(curve3d_or_edge, 'identifier', '') or '')
    if _looks_like_named_edge(curve3d_or_edge):
        return curve_from_named_edge(curve3d_or_edge), ident
    if _looks_like_model_curve(curve3d_or_edge):
        curve = ModelCurve(
            kind=str(getattr(curve3d_or_edge, 'kind', '') or ''),
            identifier=ident,
            start=_xyz(getattr(curve3d_or_edge, 'start', None)),
            end=_xyz(getattr(curve3d_or_edge, 'end', None)),
            midpoint=_xyz(getattr(curve3d_or_edge, 'midpoint', None)),
            center=_xyz(getattr(curve3d_or_edge, 'center', None)),
            axis=_xyz(getattr(curve3d_or_edge, 'axis', None)),
            radius=_optional_float(getattr(curve3d_or_edge, 'radius', None)),
            closed=bool(getattr(curve3d_or_edge, 'closed', False)),
            samples=_as_samples(getattr(curve3d_or_edge, 'samples', None)),
        )
        return curve, ident
    raise PierceError(_unresolved_message(ident or curve3d_or_edge), 'unresolved')


def curve_from_named_edge(edge) -> ModelCurve:
    """Build a :class:`ModelCurve` the way Convert Entities reads an edge."""
    ident = str(getattr(edge, 'identifier', '') or '')
    frame = None
    getter = getattr(edge, 'frame', None)
    if callable(getter):
        try:
            frame = getter()
        except Exception:
            frame = None
    kind = str(getattr(frame, 'kind', '') or '')
    if kind == 'line':
        start = _mm_to_m(_safe_xyz(edge, 'start'))
        end = _mm_to_m(_safe_xyz(edge, 'end'))
        if start is None or end is None:
            raise PierceError(_unresolved_message(ident), 'unresolved')
        return ModelCurve(kind='line', identifier=ident, start=start, end=end)
    if kind == 'circle':
        start = _mm_to_m(_safe_xyz(edge, 'start'))
        end = _mm_to_m(_safe_xyz(edge, 'end'))
        mid = _mm_to_m(_safe_xyz(edge, 'midpoint'))
        center = _xyz(getattr(frame, 'point', None))
        axis = _xyz(getattr(frame, 'axis', None))
        radius = _optional_float(getattr(frame, 'radius', None))
        if center is None or axis is None or radius is None:
            raise PierceError(_unresolved_message(ident), 'unresolved')
        closed = (
            start is not None and end is not None
            and _span3(start, end) < _ON_PLANE
        )
        return ModelCurve(
            kind='circle', identifier=ident,
            start=start, end=end, midpoint=mid,
            center=center, axis=axis, radius=radius,
            closed=closed,
        )
    samples = _sample_occ_edge(edge)
    if samples:
        return ModelCurve(kind='samples', identifier=ident, samples=samples)
    raise PierceError(_unresolved_message(ident), 'unresolved')


def pierce_target_uv(
    curve: ModelCurve,
    frame: SketchPlaneFrame,
    *,
    near: tuple[float, float] = (0.0, 0.0),
) -> tuple[float, float]:
    """Sketch-UV of the pierce. Nearest hit when the curve crosses twice.

    Ties break toward the smaller curve parameter. That pick is
    deterministic; ambiguous multiple pierces are not a refusal.
    """
    if frame is None:
        raise PierceError(_unresolved_message(curve.identifier), 'unresolved')
    hits = pierce_hits(curve, frame)
    if not hits:
        if _curve_parallel_to_plane(curve, frame):
            raise PierceError(MSG_PARALLEL, 'parallel')
        raise PierceError(MSG_NO_CROSS, 'no_cross')
    return _pick_nearest(hits, near)[:2]


def pierce_hits(curve: ModelCurve, frame: SketchPlaneFrame) -> list[tuple]:
    """``(u, v, t)`` crossings, ``t`` in the curve's own parameter."""
    kind = str(getattr(curve, 'kind', '') or '')
    if kind == 'line':
        return _pierce_line(curve, frame)
    if kind == 'circle':
        return _pierce_circle(curve, frame)
    if kind == 'samples':
        return _pierce_samples(getattr(curve, 'samples', None) or (), frame)
    return []


def world_to_uv(frame: SketchPlaneFrame, xyz) -> Optional[tuple[float, float]]:
    point = _xyz(xyz)
    if point is None:
        return None
    rel = _sub(point, frame.origin)
    return (_dot(rel, frame.ax_x), _dot(rel, frame.ax_y))


# ── Line / circle / samples ───────────────────────────────────────────────────


def _pierce_line(curve: ModelCurve, frame: SketchPlaneFrame) -> list[tuple]:
    start = _xyz(curve.start)
    end = _xyz(curve.end)
    if start is None or end is None:
        return []
    direction = _sub(end, start)
    denom = _dot(frame.normal, direction)
    offset = _dot(frame.normal, _sub(start, frame.origin))
    if abs(denom) < _PARALLEL:
        return []
    t = -offset / denom
    if t < -_PARAM_SLOP or t > 1.0 + _PARAM_SLOP:
        return []
    t = min(1.0, max(0.0, t))
    hit = _add(start, _scale(direction, t))
    uv = world_to_uv(frame, hit)
    if uv is None:
        return []
    return [(uv[0], uv[1], t)]


def _pierce_circle(curve: ModelCurve, frame: SketchPlaneFrame) -> list[tuple]:
    center = _xyz(curve.center)
    axis = _unit(_xyz(curve.axis))
    radius = _optional_float(curve.radius)
    if center is None or axis is None or radius is None or radius <= 0.0:
        return []
    u_axis, v_axis = _circle_basis(axis, center)
    if u_axis is None or v_axis is None:
        return []
    a = _dot(frame.normal, u_axis)
    b = _dot(frame.normal, v_axis)
    c = _dot(frame.normal, _sub(center, frame.origin))
    amp = math.hypot(a, b)
    if amp < _PARALLEL:
        return []
    rhs = -c / (radius * amp)
    if abs(rhs) > 1.0 + 1e-12:
        return []
    rhs = min(1.0, max(-1.0, rhs))
    alpha = math.atan2(b, a)
    delta = math.acos(rhs)
    thetas = (alpha + delta, alpha - delta)
    if abs(delta) < 1e-12:
        thetas = (alpha,)
    hits = []
    for theta in thetas:
        theta = _wrap_pi(theta)
        if not _theta_on_arc(theta, curve):
            continue
        point = _add(center, _add(
            _scale(u_axis, radius * math.cos(theta)),
            _scale(v_axis, radius * math.sin(theta)),
        ))
        uv = world_to_uv(frame, point)
        if uv is None:
            continue
        hits.append((uv[0], uv[1], _wrap_0_2pi(theta)))
    return hits


def _pierce_samples(samples, frame: SketchPlaneFrame) -> list[tuple]:
    points = [_xyz(item) for item in samples]
    points = [item for item in points if item is not None]
    if len(points) < 2:
        return []
    hits = []
    n = len(points) - 1
    for index in range(n):
        a = points[index]
        b = points[index + 1]
        da = _dot(frame.normal, _sub(a, frame.origin))
        db = _dot(frame.normal, _sub(b, frame.origin))
        if abs(da) <= _ON_PLANE:
            uv = world_to_uv(frame, a)
            if uv is not None:
                hits.append((uv[0], uv[1], index / n))
            continue
        if da * db > 0.0:
            continue
        if abs(db - da) < _ON_PLANE:
            continue
        t_seg = -da / (db - da)
        t_seg = min(1.0, max(0.0, t_seg))
        hit = _add(a, _scale(_sub(b, a), t_seg))
        uv = world_to_uv(frame, hit)
        if uv is not None:
            hits.append((uv[0], uv[1], (index + t_seg) / n))
    return hits


def _curve_parallel_to_plane(curve: ModelCurve, frame: SketchPlaneFrame) -> bool:
    kind = str(getattr(curve, 'kind', '') or '')
    if kind == 'line':
        start = _xyz(curve.start)
        end = _xyz(curve.end)
        if start is None or end is None:
            return False
        return abs(_dot(frame.normal, _sub(end, start))) < _PARALLEL
    if kind == 'circle':
        axis = _unit(_xyz(curve.axis))
        if axis is None:
            return False
        # Axis aligned with the plane normal ⇒ the circle is parallel.
        return abs(abs(_dot(axis, frame.normal)) - 1.0) < _PARALLEL
    samples = [_xyz(item) for item in (getattr(curve, 'samples', None) or ())]
    samples = [item for item in samples if item is not None]
    if len(samples) < 2:
        return False
    return all(
        abs(_dot(frame.normal, _sub(samples[i + 1], samples[i]))) < _PARALLEL
        for i in range(len(samples) - 1)
    )


def _pick_nearest(hits, near) -> tuple[float, float, float]:
    nu, nv = float(near[0]), float(near[1])
    return min(
        hits,
        key=lambda item: (
            (item[0] - nu) ** 2 + (item[1] - nv) ** 2,
            item[2],
        ),
    )


# ── NamedEdge / OCC helpers ───────────────────────────────────────────────────


def _looks_like_named_edge(value) -> bool:
    return (
        hasattr(value, 'identifier')
        and (callable(getattr(value, 'frame', None))
             or callable(getattr(value, 'occ_edge', None)))
    )


def _looks_like_model_curve(value) -> bool:
    return hasattr(value, 'kind') and (
        getattr(value, 'start', None) is not None
        or getattr(value, 'center', None) is not None
        or getattr(value, 'samples', None) is not None
    )


def _safe_xyz(edge, attr: str):
    try:
        return getattr(edge, attr)
    except Exception:
        return None


def _sample_occ_edge(edge) -> tuple:
    occ = None
    getter = getattr(edge, 'occ_edge', None)
    if callable(getter):
        try:
            occ = getter()
        except Exception:
            occ = None
    if occ is None:
        occ = getattr(edge, '_occ_edge', None)
    if occ is None:
        return ()
    try:
        from OCC.Core.BRepAdaptor import BRepAdaptor_Curve
        curve = BRepAdaptor_Curve(occ)
        u0 = float(curve.FirstParameter())
        u1 = float(curve.LastParameter())
    except Exception:
        return ()
    if not math.isfinite(u0) or not math.isfinite(u1) or u1 == u0:
        return ()
    out = []
    for step in range(_SAMPLE_STEPS + 1):
        u = u0 + (u1 - u0) * step / _SAMPLE_STEPS
        try:
            pnt = curve.Value(u)
            out.append((
                float(pnt.X()) * _MM_TO_M,
                float(pnt.Y()) * _MM_TO_M,
                float(pnt.Z()) * _MM_TO_M,
            ))
        except Exception:
            continue
    return tuple(out)


def _circle_basis(axis, center):
    helper = (1.0, 0.0, 0.0)
    if abs(_dot(axis, helper)) > 0.9:
        helper = (0.0, 1.0, 0.0)
    u_axis = _unit(_cross(axis, helper))
    if u_axis is None:
        return None, None
    v_axis = _unit(_cross(axis, u_axis))
    return u_axis, v_axis


def _theta_on_arc(theta: float, curve: ModelCurve) -> bool:
    if bool(getattr(curve, 'closed', False)):
        return True
    start = _xyz(curve.start)
    end = _xyz(curve.end)
    center = _xyz(curve.center)
    axis = _unit(_xyz(curve.axis))
    if start is None or end is None or center is None or axis is None:
        return True
    u_axis, v_axis = _circle_basis(axis, center)
    if u_axis is None or v_axis is None:
        return True
    t0 = _theta_of(start, center, u_axis, v_axis)
    t1 = _theta_of(end, center, u_axis, v_axis)
    mid = _xyz(curve.midpoint)
    tmid = _theta_of(mid, center, u_axis, v_axis) if mid is not None else None
    if t0 is None or t1 is None:
        return True
    sweep = _signed_sweep(t0, t1, tmid)
    return _angle_in_sweep(theta, t0, sweep)


def _theta_of(point, center, u_axis, v_axis) -> Optional[float]:
    rel = _sub(point, center)
    return math.atan2(_dot(rel, v_axis), _dot(rel, u_axis))


def _signed_sweep(start: float, end: float, mid: Optional[float]) -> float:
    two_pi = 2.0 * math.pi
    ccw = end - start
    while ccw <= 0.0:
        ccw += two_pi
    while ccw > two_pi:
        ccw -= two_pi
    if mid is None:
        return ccw
    delta = mid - start
    while delta < 0.0:
        delta += two_pi
    while delta >= two_pi:
        delta -= two_pi
    return ccw if delta <= ccw + 1e-12 else ccw - two_pi


def _angle_in_sweep(theta: float, start: float, sweep: float) -> bool:
    two_pi = 2.0 * math.pi
    delta = theta - start
    while delta < 0.0:
        delta += two_pi
    while delta >= two_pi:
        delta -= two_pi
    if sweep >= 0.0:
        return delta <= sweep + 1e-9
    return delta >= (two_pi + sweep) - 1e-9 or delta <= 1e-9


# ── Vector crumbs ─────────────────────────────────────────────────────────────


def _xyz(point) -> Optional[tuple]:
    if point is None:
        return None
    try:
        triple = (float(point[0]), float(point[1]), float(point[2]))
    except (TypeError, ValueError, IndexError):
        return None
    if not all(math.isfinite(v) for v in triple):
        return None
    return triple


def _as_samples(value) -> Optional[tuple]:
    if not value:
        return None
    out = []
    for item in value:
        xyz = _xyz(item)
        if xyz is not None:
            out.append(xyz)
    return tuple(out) if out else None


def _optional_float(value) -> Optional[float]:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _mm_to_m(point) -> Optional[tuple]:
    triple = _xyz(point)
    if triple is None:
        return None
    return (triple[0] * _MM_TO_M, triple[1] * _MM_TO_M, triple[2] * _MM_TO_M)


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _sub(a, b) -> tuple:
    return (float(a[0]) - float(b[0]), float(a[1]) - float(b[1]),
            float(a[2]) - float(b[2]))


def _add(a, b) -> tuple:
    return (float(a[0]) + float(b[0]), float(a[1]) + float(b[1]),
            float(a[2]) + float(b[2]))


def _scale(a, k) -> tuple:
    return (float(a[0]) * k, float(a[1]) * k, float(a[2]) * k)


def _cross(a, b) -> tuple:
    return (
        float(a[1]) * float(b[2]) - float(a[2]) * float(b[1]),
        float(a[2]) * float(b[0]) - float(a[0]) * float(b[2]),
        float(a[0]) * float(b[1]) - float(a[1]) * float(b[0]),
    )


def _unit(vec) -> Optional[tuple]:
    if vec is None:
        return None
    length = math.sqrt(_dot(vec, vec))
    if length < 1e-15:
        return None
    return _scale(vec, 1.0 / length)


def _span3(a, b) -> float:
    return math.sqrt(_dot(_sub(a, b), _sub(a, b)))


def _wrap_pi(theta: float) -> float:
    while theta <= -math.pi:
        theta += 2.0 * math.pi
    while theta > math.pi:
        theta -= 2.0 * math.pi
    return theta


def _wrap_0_2pi(theta: float) -> float:
    two_pi = 2.0 * math.pi
    while theta < 0.0:
        theta += two_pi
    while theta >= two_pi:
        theta -= two_pi
    return theta
