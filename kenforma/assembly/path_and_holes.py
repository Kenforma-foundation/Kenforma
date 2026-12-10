"""
kenforma.assembly.path_and_holes
================================
Phase 2 Assembly features:

1. **True curve-following ``mate_path``** (:class:`PathCurve`): 2D/3D
   polylines, circular arcs, and smooth C2 cubic splines with arc-length
   parameterization, closest-point projection, and optional tangent frame
   alignment (``pitch_control='follow_tangent'|'free'``).
2. **Assembly Hole Series** (:class:`HoleSeries`, :func:`build_hole_series`):
   top-down multi-part aligned hole stack across mated components
   (start counterbore/countersink -> middle clearance -> end tapped/blind)
   with strict Pint quantity validation and per-component local frames.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Optional, Sequence

import numpy as np
import pint
from scipy.interpolate import CubicSpline

from kenforma.units import meter, radian


_EPS = 1e-12
_VALID_PITCH_CONTROLS = frozenset({'free', 'follow_tangent'})
_VALID_START_TYPES = frozenset({'counterbore', 'countersink', 'clearance'})
_VALID_END_TYPES = frozenset({'tapped', 'blind', 'clearance'})


def _unit(v: np.ndarray, label: str = 'vector') -> np.ndarray:
    arr = np.asarray(v, dtype=np.float64).reshape(3)
    if not np.isfinite(arr).all():
        raise ValueError(f'{label} must be finite')
    n = float(np.linalg.norm(arr))
    if n <= _EPS:
        raise ValueError(f'{label} must be non-zero')
    return arr / n


def _require_length_si(value, *, method: str, arg_name: str,
                       allow_zero: bool = False) -> float:
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f'{method}: {arg_name} requires a length Quantity (e.g. 5 * mm), '
            f'got {type(value).__name__}'
        )
    try:
        si = float(value.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{method}: {arg_name} requires a length Quantity') from exc
    if not math.isfinite(si):
        raise ValueError(f'{method}: {arg_name} must be finite')
    if allow_zero:
        if si < 0.0:
            raise ValueError(f'{method}: {arg_name} must be >= 0')
    elif si <= 0.0:
        raise ValueError(f'{method}: {arg_name} must be > 0')
    return si


def _require_angle_rad(value, *, method: str, arg_name: str) -> float:
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f'{method}: {arg_name} requires an angle Quantity (e.g. 90 * degree), '
            f'got {type(value).__name__}'
        )
    try:
        rad = float(value.to(radian).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{method}: {arg_name} requires an angle Quantity') from exc
    if not math.isfinite(rad):
        raise ValueError(f'{method}: {arg_name} must be finite')
    return rad


def _coerce_point3_si(pt, *, method: str, arg_name: str,
                      require_quantities: bool = False) -> np.ndarray:
    seq = tuple(pt)
    if len(seq) == 2:
        seq = (seq[0], seq[1], None)
    elif len(seq) != 3:
        raise ValueError(f'{method}: {arg_name} must have 2 or 3 coordinates')
    out = np.zeros(3, dtype=np.float64)
    for i, c in enumerate(seq):
        if c is None:
            out[i] = 0.0
            continue
        if require_quantities or isinstance(c, pint.Quantity):
            if not isinstance(c, pint.Quantity):
                raise TypeError(
                    f'{method}: {arg_name}[{i}] requires a length Quantity, '
                    f'got {type(c).__name__}'
                )
            try:
                out[i] = float(c.to(meter).magnitude)
            except pint.DimensionalityError as exc:
                raise TypeError(
                    f'{method}: {arg_name}[{i}] requires a length Quantity'
                ) from exc
        else:
            out[i] = float(c)
    if not np.isfinite(out).all():
        raise ValueError(f'{method}: {arg_name} coordinates must be finite')
    return out


def _ortho_normal(tangent: np.ndarray) -> np.ndarray:
    t = _unit(tangent, 'tangent')
    ref = np.array([0.0, 0.0, 1.0]) if abs(t[2]) < 0.9 else np.array([1.0, 0.0, 0.0])
    n = np.cross(t, ref)
    return n / float(np.linalg.norm(n))


# ── PathCurve ────────────────────────────────────────────────────────────────

class PathCurve:
    """Arc-length parameterized 2D/3D path curve for ``Assembly.mate_path``.

    Supports ``'polyline'``, ``'arc'``, and ``'spline'`` (natural C2 cubic
    spline) geometries in local SI metres.
    """

    def __init__(
        self,
        kind: str,
        *,
        points: Optional[np.ndarray] = None,
        center: Optional[np.ndarray] = None,
        radius_si: float = 0.0,
        normal: Optional[np.ndarray] = None,
        u_axis: Optional[np.ndarray] = None,
        start_angle_rad: float = 0.0,
        sweep_angle_rad: float = 0.0,
        spline_samples: int = 256,
    ) -> None:
        self.kind = kind
        self._points: Optional[np.ndarray] = None
        self._cum_s: Optional[np.ndarray] = None
        self._spline: Optional[CubicSpline] = None
        self._sample_u: Optional[np.ndarray] = None
        self._sample_s: Optional[np.ndarray] = None
        self._sample_pts: Optional[np.ndarray] = None
        self._center = center
        self._radius_si = float(radius_si)
        self._normal = normal
        self._u_axis = u_axis
        self._v_axis: Optional[np.ndarray] = None
        self._start_angle = float(start_angle_rad)
        self._sweep_angle = float(sweep_angle_rad)

        if kind == 'polyline':
            pts = np.asarray(points, dtype=np.float64)
            if pts.ndim != 2 or pts.shape[0] < 2 or pts.shape[1] != 3:
                raise ValueError('PathCurve polyline needs shape (K, 3) with K >= 2')
            if not np.isfinite(pts).all():
                raise ValueError('PathCurve points must be finite')
            segs = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            if float(np.sum(segs)) <= _EPS:
                raise ValueError('PathCurve polyline has zero total length')
            self._points = pts.copy()
            self._cum_s = np.concatenate([[0.0], np.cumsum(segs)])
            self._total_length = float(self._cum_s[-1])

        elif kind == 'arc':
            if self._radius_si <= _EPS or abs(self._sweep_angle) <= _EPS:
                raise ValueError('PathCurve arc needs positive radius and non-zero sweep')
            self._center = np.asarray(center, dtype=np.float64).reshape(3)
            self._normal = _unit(normal, 'arc normal')
            u = np.asarray(u_axis, dtype=np.float64).reshape(3)
            u = u - float(np.dot(u, self._normal)) * self._normal
            self._u_axis = _unit(u, 'arc start_dir')
            self._v_axis = np.cross(self._normal, self._u_axis)
            self._total_length = float(self._radius_si * abs(self._sweep_angle))

        elif kind == 'spline':
            pts = np.asarray(points, dtype=np.float64)
            if pts.ndim != 2 or pts.shape[0] < 2 or pts.shape[1] != 3:
                raise ValueError('PathCurve spline needs shape (K, 3) with K >= 2')
            if not np.isfinite(pts).all():
                raise ValueError('PathCurve spline points must be finite')
            segs = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            if float(np.sum(segs)) <= _EPS:
                raise ValueError('PathCurve spline has zero total length')
            # Drop consecutive duplicate points to keep chord parameter strictly increasing
            keep = [0] + [i + 1 for i, d in enumerate(segs) if d > _EPS]
            pts = pts[keep]
            if len(pts) < 2:
                raise ValueError('PathCurve spline needs at least 2 distinct points')
            segs = np.linalg.norm(np.diff(pts, axis=0), axis=1)
            u_knots = np.concatenate([[0.0], np.cumsum(segs)])
            u_knots /= u_knots[-1]
            self._points = pts.copy()
            self._spline = CubicSpline(u_knots, pts, axis=0, bc_type='natural')
            us = np.linspace(0.0, 1.0, max(64, int(spline_samples)))
            s_pts = self._spline(us)
            ds = np.linalg.norm(np.diff(s_pts, axis=0), axis=1)
            self._sample_u = us
            self._sample_pts = s_pts
            self._sample_s = np.concatenate([[0.0], np.cumsum(ds)])
            self._total_length = float(self._sample_s[-1])
        else:
            raise ValueError(f'Unknown PathCurve kind: {kind!r}')

    @classmethod
    def from_polyline(cls, points: Sequence) -> 'PathCurve':
        arr = np.vstack([
            _coerce_point3_si(p, method='PathCurve.from_polyline', arg_name='points')
            for p in points
        ])
        return cls('polyline', points=arr)

    @classmethod
    def from_spline(cls, points: Sequence, *, samples: int = 256) -> 'PathCurve':
        arr = np.vstack([
            _coerce_point3_si(p, method='PathCurve.from_spline', arg_name='points')
            for p in points
        ])
        return cls('spline', points=arr, spline_samples=samples)

    @classmethod
    def from_arc(
        cls,
        center: Sequence,
        radius,
        *,
        normal: Sequence[float] = (0.0, 0.0, 1.0),
        start_dir: Optional[Sequence[float]] = None,
        start_angle=None,
        sweep_angle=None,
    ) -> 'PathCurve':
        c = _coerce_point3_si(center, method='PathCurve.from_arc', arg_name='center')
        r_si = (
            _require_length_si(radius, method='PathCurve.from_arc', arg_name='radius')
            if hasattr(radius, 'units') else float(radius)
        )
        n = _unit(np.asarray(normal, dtype=np.float64), 'arc normal')
        if start_dir is None:
            ref = np.array([1.0, 0.0, 0.0]) if abs(n[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
            u = ref - float(np.dot(ref, n)) * n
        else:
            u = np.asarray(start_dir, dtype=np.float64)
        sa = (
            0.0 if start_angle is None
            else (_require_angle_rad(start_angle, method='PathCurve.from_arc', arg_name='start_angle')
                  if hasattr(start_angle, 'units') else float(start_angle))
        )
        sw = (
            0.5 * math.pi if sweep_angle is None
            else (_require_angle_rad(sweep_angle, method='PathCurve.from_arc', arg_name='sweep_angle')
                  if hasattr(sweep_angle, 'units') else float(sweep_angle))
        )
        return cls(
            'arc', center=c, radius_si=r_si, normal=n, u_axis=u,
            start_angle_rad=sa, sweep_angle_rad=sw,
        )

    @classmethod
    def from_helix(
        cls,
        radius,
        pitch,
        turns: float = 1.0,
        *,
        center: Sequence = (0.0, 0.0, 0.0),
        samples_per_turn: int = 32,
    ) -> 'PathCurve':
        c = _coerce_point3_si(center, method='PathCurve.from_helix', arg_name='center')
        r_si = (
            _require_length_si(radius, method='PathCurve.from_helix', arg_name='radius')
            if hasattr(radius, 'units') else float(radius)
        )
        p_si = (
            _require_length_si(pitch, method='PathCurve.from_helix', arg_name='pitch')
            if hasattr(pitch, 'units') else float(pitch)
        )
        n_pts = max(16, int(math.ceil(abs(float(turns)) * samples_per_turn)) + 1)
        thetas = np.linspace(0.0, 2.0 * math.pi * float(turns), n_pts)
        pts = np.column_stack([
            c[0] + r_si * np.cos(thetas),
            c[1] + r_si * np.sin(thetas),
            c[2] + p_si * (thetas / (2.0 * math.pi)),
        ])
        return cls('spline', points=pts, spline_samples=max(256, n_pts * 4))

    @property
    def total_length(self) -> float:
        return self._total_length

    @property
    def control_points(self) -> np.ndarray:
        if self._points is not None:
            return self._points.copy()
        return self.sample_points(33)

    def sample_points(self, n: int = 64) -> np.ndarray:
        ss = np.linspace(0.0, self._total_length, max(2, int(n)))
        return np.vstack([self.evaluate(float(s))[0] for s in ss])

    def evaluate(self, s_si: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Return ``(point, unit_tangent, unit_normal)`` at arc-length *s_si*."""
        s = min(max(float(s_si), 0.0), self._total_length)
        if self.kind == 'arc':
            sign = 1.0 if self._sweep_angle >= 0.0 else -1.0
            theta = self._start_angle + sign * (s / self._radius_si)
            ct, st = math.cos(theta), math.sin(theta)
            radial = ct * self._u_axis + st * self._v_axis
            pt = self._center + self._radius_si * radial
            tan = sign * (-st * self._u_axis + ct * self._v_axis)
            return pt, tan, -radial

        if self.kind == 'polyline':
            idx = int(np.searchsorted(self._cum_s, s, side='right')) - 1
            idx = min(max(idx, 0), len(self._points) - 2)
            s0, s1 = float(self._cum_s[idx]), float(self._cum_s[idx + 1])
            seg = self._points[idx + 1] - self._points[idx]
            seg_len = max(s1 - s0, _EPS)
            t = (s - s0) / seg_len
            pt = self._points[idx] + t * seg
            tan = seg / seg_len
            return pt, tan, _ortho_normal(tan)

        # Spline: invert arc-length table -> parameter u -> analytic derivatives
        u = float(np.interp(s, self._sample_s, self._sample_u))
        pt = np.asarray(self._spline(u), dtype=np.float64)
        d1 = np.asarray(self._spline(u, 1), dtype=np.float64)
        d2 = np.asarray(self._spline(u, 2), dtype=np.float64)
        tan = _unit(d1, 'spline tangent')
        n_vec = d2 - float(np.dot(d2, tan)) * tan
        norm = n_vec / float(np.linalg.norm(n_vec)) if float(np.linalg.norm(n_vec)) > 1e-9 else _ortho_normal(tan)
        return pt, tan, norm

    def evaluate_percent(self, u: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        return self.evaluate(min(max(float(u), 0.0), 1.0) * self._total_length)

    def closest_point(
        self, p_local: np.ndarray,
    ) -> tuple[float, np.ndarray, np.ndarray, np.ndarray]:
        """Return ``(s_si, point, unit_tangent, unit_normal)`` closest to *p_local*."""
        p = np.asarray(p_local, dtype=np.float64).reshape(3)
        if self.kind == 'arc':
            rel = p - self._center
            px = float(np.dot(rel, self._u_axis))
            py = float(np.dot(rel, self._v_axis))
            ang = math.atan2(py, px)
            sign = 1.0 if self._sweep_angle >= 0.0 else -1.0
            # Unwrap angle relative to start_angle along sweep direction
            delta = (ang - self._start_angle) * sign
            delta = (delta + math.pi) % (2.0 * math.pi) - math.pi
            sweep_abs = abs(self._sweep_angle)
            if delta < 0.0:
                # Check if wrapping by +2pi lands closer to sweep_abs than 0
                alt = delta + 2.0 * math.pi
                if alt <= sweep_abs or abs(alt - sweep_abs) < abs(delta):
                    delta = min(alt, sweep_abs)
                else:
                    delta = 0.0
            else:
                delta = min(delta, sweep_abs)
            s = delta * self._radius_si
            pt, tan, norm = self.evaluate(s)
            return s, pt, tan, norm

        if self.kind == 'polyline':
            best_d2 = math.inf
            best_s = 0.0
            for i in range(len(self._points) - 1):
                a, b = self._points[i], self._points[i + 1]
                ab = b - a
                ab2 = float(np.dot(ab, ab))
                if ab2 <= _EPS * _EPS:
                    continue
                t = min(max(float(np.dot(p - a, ab)) / ab2, 0.0), 1.0)
                q = a + t * ab
                d2 = float(np.dot(p - q, p - q))
                if d2 < best_d2:
                    best_d2 = d2
                    best_s = float(self._cum_s[i]) + t * math.sqrt(ab2)
            pt, tan, norm = self.evaluate(best_s)
            return best_s, pt, tan, norm

        # Spline: coarse sample search + damped Newton refinement on u in [0, 1]
        diffs = self._sample_pts - p[None, :]
        idx = int(np.argmin(np.einsum('ij,ij->i', diffs, diffs)))
        u = float(self._sample_u[idx])
        for _ in range(12):
            q = np.asarray(self._spline(u), dtype=np.float64)
            d1 = np.asarray(self._spline(u, 1), dtype=np.float64)
            d2 = np.asarray(self._spline(u, 2), dtype=np.float64)
            diff = q - p
            g = float(np.dot(diff, d1))
            h = float(np.dot(d1, d1) + np.dot(diff, d2))
            if h <= 1e-12:
                break
            du = -g / h
            u_new = min(max(u + du, 0.0), 1.0)
            if abs(u_new - u) < 1e-12:
                u = u_new
                break
            u = u_new
        s = float(np.interp(u, self._sample_u, self._sample_s))
        pt, tan, norm = self.evaluate(s)
        return s, pt, tan, norm


def curve_path_residual_vector(
    point_w: np.ndarray,
    path_T: np.ndarray,
    point_T: np.ndarray,
    curve: PathCurve,
    lock: int,
    target: float,
    *,
    pitch_control: str = 'free',
    follower_axis_local: Optional[np.ndarray] = None,
) -> np.ndarray:
    """Evaluate 3-row (free pitch) or 6-row (follow_tangent) path residual."""
    R_path = path_T[:3, :3]
    t_path = path_T[:3, 3]
    p_w = np.asarray(point_w, dtype=np.float64).reshape(3)
    if int(lock) == 0:
        p_loc = R_path.T @ (p_w - t_path)
        _, q_loc, tan_loc, _ = curve.closest_point(p_loc)
    elif int(lock) == 2:
        q_loc, tan_loc, _ = curve.evaluate(float(target))
    else:
        q_loc, tan_loc, _ = curve.evaluate_percent(float(target))

    q_w = R_path @ q_loc + t_path
    r_pos = p_w - q_w
    if pitch_control != 'follow_tangent':
        return r_pos

    axis_loc = (
        np.array([1.0, 0.0, 0.0], dtype=np.float64)
        if follower_axis_local is None
        else _unit(follower_axis_local, 'follower_axis')
    )
    a_w = point_T[:3, :3] @ axis_loc
    t_w = R_path @ tan_loc
    return np.concatenate([r_pos, a_w - t_w])


# ── Assembly Hole Series ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class HoleStageSpec:
    """Hole specification for one component stage in a :class:`HoleSeries`."""

    hole_type: str
    diameter_si: float
    depth_si: Optional[float] = None
    cbore_diameter_si: Optional[float] = None
    cbore_depth_si: Optional[float] = None
    csink_diameter_si: Optional[float] = None
    csink_angle_rad: Optional[float] = None
    thread_spec: Optional[str] = None


@dataclass(frozen=True)
class ComponentHoleEntry:
    """Resolved hole placement and parameters in one component's local frame."""

    instance_name: str
    role: str
    stage: HoleStageSpec
    entry_point_local: np.ndarray
    axis_local: np.ndarray
    entry_point_world: np.ndarray
    axis_world: np.ndarray
    span_si: float


@dataclass(frozen=True)
class HoleSeries:
    """Top-down multi-part aligned hole stack across mated components."""

    name: str
    origin_world: np.ndarray
    axis_world: np.ndarray
    entries: tuple[ComponentHoleEntry, ...]

    def entry_for(self, instance_name: str) -> ComponentHoleEntry:
        for e in self.entries:
            if e.instance_name == instance_name:
                return e
        raise KeyError(f'Instance {instance_name!r} not in HoleSeries {self.name!r}')

    def to_dict(self) -> dict:
        return {
            'name': self.name,
            'origin_world_m': self.origin_world.tolist(),
            'axis_world': self.axis_world.tolist(),
            'entries': [
                {
                    'instance': e.instance_name,
                    'role': e.role,
                    'hole_type': e.stage.hole_type,
                    'diameter_m': e.stage.diameter_si,
                    'depth_m': e.stage.depth_si,
                    'span_m': e.span_si,
                    'entry_local_m': e.entry_point_local.tolist(),
                    'axis_local': e.axis_local.tolist(),
                    'thread_spec': e.stage.thread_spec,
                }
                for e in self.entries
            ],
        }


def _estimate_component_span_si(inst, axis_world: np.ndarray) -> float:
    """Estimate thickness of *inst* along *axis_world* from part bounds if available."""
    part = getattr(inst, 'part', None)
    if part is not None and hasattr(part, 'bounding_box'):
        try:
            bmin, bmax = part.bounding_box()
            ext = np.asarray(bmax, dtype=np.float64) - np.asarray(bmin, dtype=np.float64)
            a_loc = inst.transform[:3, :3].T @ axis_world
            span = float(np.dot(np.abs(a_loc), np.abs(ext)))
            if span > _EPS:
                return span
        except Exception:  # noqa: BLE001
            pass
    return 0.010  # 10 mm default span when no part bbox is attached


def build_hole_series(
    components: Sequence,
    *,
    origin: Sequence,
    axis: Sequence[float] = (0.0, 0.0, -1.0),
    start_diameter,
    start_type: str = 'counterbore',
    cbore_diameter=None,
    cbore_depth=None,
    csink_diameter=None,
    csink_angle=None,
    middle_diameter=None,
    end_diameter=None,
    end_type: str = 'tapped',
    end_depth=None,
    thread_spec: Optional[str] = None,
    component_thicknesses: Optional[Sequence] = None,
    name: str = 'HoleSeries1',
) -> HoleSeries:
    """Build a top-down aligned :class:`HoleSeries` across ``>= 2`` components."""
    method = 'Assembly.hole_series'
    comps = list(components)
    if len(comps) < 2:
        raise ValueError(f'{method}: needs at least 2 components, got {len(comps)}')
    if start_type not in _VALID_START_TYPES:
        raise ValueError(f'{method}: invalid start_type {start_type!r}')
    if end_type not in _VALID_END_TYPES:
        raise ValueError(f'{method}: invalid end_type {end_type!r}')

    origin_w = _coerce_point3_si(
        origin, method=method, arg_name='origin', require_quantities=True)
    axis_w = _unit(np.asarray(axis, dtype=np.float64), 'hole_series axis')

    d_start = _require_length_si(start_diameter, method=method, arg_name='start_diameter')
    d_mid = (
        d_start if middle_diameter is None
        else _require_length_si(middle_diameter, method=method, arg_name='middle_diameter')
    )
    d_end = (
        d_start if end_diameter is None
        else _require_length_si(end_diameter, method=method, arg_name='end_diameter')
    )

    cb_d = cb_h = cs_d = cs_a = None
    if start_type == 'counterbore':
        if cbore_diameter is None or cbore_depth is None:
            raise ValueError(f'{method}: counterbore requires cbore_diameter and cbore_depth')
        cb_d = _require_length_si(cbore_diameter, method=method, arg_name='cbore_diameter')
        cb_h = _require_length_si(cbore_depth, method=method, arg_name='cbore_depth')
        if cb_d <= d_start:
            raise ValueError(f'{method}: cbore_diameter must exceed start_diameter')
    elif start_type == 'countersink':
        if csink_diameter is None:
            raise ValueError(f'{method}: countersink requires csink_diameter')
        cs_d = _require_length_si(csink_diameter, method=method, arg_name='csink_diameter')
        if cs_d <= d_start:
            raise ValueError(f'{method}: csink_diameter must exceed start_diameter')
        cs_a = (
            math.radians(90.0) if csink_angle is None
            else _require_angle_rad(csink_angle, method=method, arg_name='csink_angle')
        )

    e_depth = (
        None if end_depth is None
        else _require_length_si(end_depth, method=method, arg_name='end_depth')
    )
    if end_type == 'blind' and e_depth is None:
        raise ValueError(f'{method}: blind end_type requires end_depth')

    spans: list[float] = []
    if component_thicknesses is not None:
        if len(component_thicknesses) != len(comps):
            raise ValueError(
                f'{method}: component_thicknesses length ({len(component_thicknesses)}) '
                f'must match components ({len(comps)})'
            )
        for i, thk in enumerate(component_thicknesses):
            spans.append(_require_length_si(
                thk, method=method, arg_name=f'component_thicknesses[{i}]'))
    else:
        spans = [_estimate_component_span_si(inst, axis_w) for inst in comps]

    entries: list[ComponentHoleEntry] = []
    cursor_w = origin_w.copy()
    n_comp = len(comps)
    for i, inst in enumerate(comps):
        T = np.asarray(inst.transform, dtype=np.float64)
        R_inv = T[:3, :3].T
        t = T[:3, 3]
        entry_loc = R_inv @ (cursor_w - t)
        axis_loc = _unit(R_inv @ axis_w, 'component hole axis')
        span = spans[i]

        if i == 0:
            role = 'start'
            stage = HoleStageSpec(
                hole_type=start_type,
                diameter_si=d_start,
                depth_si=span,
                cbore_diameter_si=cb_d,
                cbore_depth_si=cb_h,
                csink_diameter_si=cs_d,
                csink_angle_rad=cs_a,
            )
        elif i == n_comp - 1:
            role = 'end'
            stage = HoleStageSpec(
                hole_type=end_type,
                diameter_si=d_end,
                depth_si=e_depth if e_depth is not None else span,
                thread_spec=thread_spec,
            )
        else:
            role = 'middle'
            stage = HoleStageSpec(
                hole_type='clearance',
                diameter_si=d_mid,
                depth_si=span,
            )

        entries.append(ComponentHoleEntry(
            instance_name=inst.name,
            role=role,
            stage=stage,
            entry_point_local=entry_loc,
            axis_local=axis_loc,
            entry_point_world=cursor_w.copy(),
            axis_world=axis_w.copy(),
            span_si=span,
        ))
        cursor_w = cursor_w + span * axis_w

    return HoleSeries(
        name=name,
        origin_world=origin_w,
        axis_world=axis_w,
        entries=tuple(entries),
    )
