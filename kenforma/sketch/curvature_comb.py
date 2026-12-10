"""
kenforma.sketch.curvature_comb
==============================
Parametric curvature comb and diagnostics for 2-D sketch curves (arcs, circles,
polylines, cubic/general Beziers, and B-splines). Pure Python + NumPy — zero
``OCC`` imports.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Optional, Sequence

import numpy as np


def _require_qty(val: Any, unit: str, arg_name: str, *, positive: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{arg_name} requires a Pint Quantity ({unit}), got {type(val).__name__}.')
    try:
        mag = float(val.to(unit).magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be convertible to {unit}, got {val!r}.') from exc
    if not math.isfinite(mag) or (positive and mag <= 0.0):
        raise ValueError(f'{arg_name} invalid value {val!r}.')
    return mag


def _as_mm(val: Any) -> float:
    return float(val.to('millimeter').magnitude) if hasattr(val, 'to') else float(val) * 1000.0


def _as_rad(val: Any) -> float:
    return float(val.to('radian').magnitude) if hasattr(val, 'to') else float(val)


def _extract_points_mm(pts: Sequence[Any], label: str) -> np.ndarray:
    if len(pts) < 2:
        raise ValueError(f'{label} requires at least 2 points.')
    coords: list[tuple[float, float]] = []
    for i, p in enumerate(pts):
        if hasattr(p, 'x') and hasattr(p, 'y'):
            coords.append((_as_mm(p.x), _as_mm(p.y)))
        elif isinstance(p, (tuple, list)) and len(p) == 2:
            coords.append((
                _require_qty(p[0], 'millimeter', f'{label}[{i}][0]'),
                _require_qty(p[1], 'millimeter', f'{label}[{i}][1]'),
            ))
        else:
            raise TypeError(f'{label}[{i}] must be a (x, y) Pint tuple or SketchPoint.')
    return np.asarray(coords, dtype=float)


@dataclass(frozen=True)
class CurvatureSample:
    """Curvature sample at parameter ``t`` with unit tangent, normal, and comb tip."""

    t: float
    x: float
    y: float
    tx: float
    ty: float
    nx: float
    ny: float
    curvature: float
    radius: Optional[float]
    comb_x: float
    comb_y: float

    def as_dict(self) -> dict[str, Any]:
        return {
            't': round(self.t, 6), 'x': round(self.x, 6), 'y': round(self.y, 6),
            'tx': round(self.tx, 6), 'ty': round(self.ty, 6),
            'nx': round(self.nx, 6), 'ny': round(self.ny, 6),
            'curvature': round(self.curvature, 9),
            'radius': None if self.radius is None else round(self.radius, 6),
            'comb_x': round(self.comb_x, 6), 'comb_y': round(self.comb_y, 6),
        }


@dataclass(frozen=True)
class CurvatureCombResult:
    """Curvature comb teeth, inflection parameters, and minimum radius diagnostics."""

    curve_kind: str
    samples: tuple[CurvatureSample, ...]
    inflection_params: tuple[float, ...]
    min_radius: Optional[float]
    max_abs_curvature: float

    def as_dict(self) -> dict[str, Any]:
        return {
            'curve_kind': self.curve_kind, 'n_samples': len(self.samples),
            'inflection_params': [round(u, 6) for u in self.inflection_params],
            'min_radius': None if self.min_radius is None else round(self.min_radius, 6),
            'max_abs_curvature': round(self.max_abs_curvature, 9),
            'samples': [s.as_dict() for s in self.samples],
        }


def _eval_bezier(ctrl: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    n = len(ctrl) - 1
    def _bern(pts: np.ndarray, u: float) -> np.ndarray:
        m = len(pts) - 1
        return sum(
            (math.comb(m, i) * ((1.0 - u) ** (m - i)) * (u ** i) * pts[i] for i in range(m + 1)),
            np.zeros(2, dtype=float),
        )
    d1_ctrl = n * (ctrl[1:] - ctrl[:-1])
    d2 = np.zeros(2, dtype=float) if n < 2 else _bern((n - 1) * (d1_ctrl[1:] - d1_ctrl[:-1]), t)
    return _bern(ctrl, t), _bern(d1_ctrl, t), d2


def _bspline_basis(ctrl: np.ndarray, knots: np.ndarray, degree: int, u: float) -> np.ndarray:
    n_ctrl = len(ctrl)
    if u >= knots[-1]:
        u = float(knots[-1]) - 1e-12
    N = np.array([1.0 if knots[i] <= u < knots[i + 1] else 0.0 for i in range(n_ctrl)], dtype=float)
    for k in range(1, degree + 1):
        N_next = np.zeros(n_ctrl, dtype=float)
        for i in range(n_ctrl):
            d1, d2 = knots[i + k] - knots[i], knots[i + k + 1] - knots[i + 1]
            t1 = ((u - knots[i]) / d1) * N[i] if d1 > 0 else 0.0
            t2 = ((knots[i + k + 1] - u) / d2) * N[i + 1] if (i + 1 < n_ctrl and d2 > 0) else 0.0
            N_next[i] = t1 + t2
        N = N_next
    return N @ ctrl


def _eval_bspline(ctrl: np.ndarray, knots: np.ndarray, degree: int, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    u = float(knots[degree]) + t * float(knots[-degree - 1] - knots[degree])
    def _deriv(pts: np.ndarray, knts: np.ndarray, deg: int) -> tuple[np.ndarray, np.ndarray]:
        q = np.array([
            (deg / (knts[i + deg + 1] - knts[i + 1])) * (pts[i + 1] - pts[i])
            if (knts[i + deg + 1] - knts[i + 1]) > 0 else np.zeros(2)
            for i in range(len(pts) - 1)
        ], dtype=float)
        return q, knts[1:-1]
    q1, k1 = _deriv(ctrl, knots, degree)
    d2 = np.zeros(2, dtype=float)
    if degree >= 2:
        q2, k2 = _deriv(q1, k1, degree - 1)
        d2 = _bspline_basis(q2, k2, degree - 2, u)
    return _bspline_basis(ctrl, knots, degree, u), _bspline_basis(q1, k1, degree - 1, u), d2


def _make_sample(t: float, p: np.ndarray, d1: np.ndarray, d2: np.ndarray, comb_scale: float) -> CurvatureSample:
    speed = float(np.hypot(d1[0], d1[1]))
    if speed < 1e-12:
        tx, ty, nx, ny, kappa = 1.0, 0.0, 0.0, 1.0, 0.0
    else:
        tx, ty = float(d1[0] / speed), float(d1[1] / speed)
        nx, ny = -ty, tx
        kappa = float((d1[0] * d2[1] - d1[1] * d2[0]) / (speed ** 3))
    radius = None if abs(kappa) < 1e-12 else 1.0 / abs(kappa)
    return CurvatureSample(
        t=t, x=float(p[0]), y=float(p[1]), tx=tx, ty=ty, nx=nx, ny=ny,
        curvature=kappa, radius=radius,
        comb_x=float(p[0] - comb_scale * kappa * nx),
        comb_y=float(p[1] - comb_scale * kappa * ny),
    )


def _find_inflections(samples: Sequence[CurvatureSample], eps: float = 1e-12) -> tuple[float, ...]:
    inflections: list[float] = []
    prev_idx: Optional[int] = None
    for i, s in enumerate(samples):
        if abs(s.curvature) <= eps:
            continue
        if prev_idx is not None and samples[prev_idx].curvature * s.curvature < 0.0:
            a = samples[prev_idx]
            frac = abs(a.curvature) / (abs(a.curvature) + abs(s.curvature))
            inflections.append(a.t + frac * (s.t - a.t))
        prev_idx = i
    return tuple(inflections)


def compute_curvature_comb(
    curve: Any,
    *,
    n_samples: int = 33,
    comb_scale: float = 10.0,
) -> CurvatureCombResult:
    """Compute parametric curvature comb, inflection points, and min radius."""
    if isinstance(n_samples, bool) or not isinstance(n_samples, int) or n_samples < 3:
        raise ValueError(f'n_samples must be an int >= 3, got {n_samples!r}.')
    ts = np.linspace(0.0, 1.0, n_samples)
    samples: list[CurvatureSample] = []

    if isinstance(curve, dict):
        kind = str(curve.get('kind', '')).strip().lower()
    elif hasattr(curve, 'center') and hasattr(curve, 'radius'):
        kind = 'arc' if hasattr(curve, 'sweep_angle') else 'circle'
    else:
        raise TypeError('curve must be a curve spec dict or SketchArc/SketchCircle.')

    if kind in ('arc', 'circle'):
        if isinstance(curve, dict):
            cx = _require_qty(curve['center'][0], 'millimeter', 'arc.center[0]')
            cy = _require_qty(curve['center'][1], 'millimeter', 'arc.center[1]')
            r = _require_qty(curve['radius'], 'millimeter', 'arc.radius', positive=True)
            a0 = 0.0 if kind == 'circle' else _require_qty(curve['start_angle'], 'radian', 'arc.start_angle')
            sweep = 2.0 * math.pi if kind == 'circle' else (_require_qty(curve['end_angle'], 'radian', 'arc.end_angle') - a0)
        else:
            cx, cy, r = _as_mm(curve.center.x), _as_mm(curve.center.y), _as_mm(curve.radius)
            a0 = 0.0 if kind == 'circle' else _as_rad(curve.start_angle)
            sweep = 2.0 * math.pi if kind == 'circle' else _as_rad(curve.sweep_angle)
        for t in ts:
            ang = a0 + float(t) * sweep
            p = np.array([cx + r * math.cos(ang), cy + r * math.sin(ang)])
            d1 = np.array([-r * math.sin(ang) * sweep, r * math.cos(ang) * sweep])
            d2 = np.array([-r * math.cos(ang) * (sweep ** 2), -r * math.sin(ang) * (sweep ** 2)])
            samples.append(_make_sample(float(t), p, d1, d2, comb_scale))
    elif kind == 'bezier':
        ctrl = _extract_points_mm(curve['control_points'], 'bezier.control_points')
        samples = [_make_sample(float(t), *_eval_bezier(ctrl, float(t)), comb_scale) for t in ts]
    elif kind == 'bspline':
        ctrl = _extract_points_mm(curve['control_points'], 'bspline.control_points')
        deg = int(curve.get('degree', min(3, len(ctrl) - 1)))
        if curve.get('knots') is not None:
            knots = np.asarray(curve['knots'], dtype=float)
        else:
            n_int = max(0, len(ctrl) - deg - 1)
            knots = np.concatenate([np.zeros(deg + 1), np.linspace(0.0, 1.0, n_int + 2)[1:-1], np.ones(deg + 1)])
        samples = [_make_sample(float(t), *_eval_bspline(ctrl, knots, deg, float(t)), comb_scale) for t in ts]
    elif kind == 'polyline':
        pts = _extract_points_mm(curve['points'], 'polyline.points')
        cum = np.concatenate([[0.0], np.cumsum(np.hypot(np.diff(pts[:, 0]), np.diff(pts[:, 1])))])
        u_pts = cum / cum[-1] if cum[-1] > 0 else np.linspace(0.0, 1.0, len(pts))
        xs, ys = np.interp(ts, u_pts, pts[:, 0]), np.interp(ts, u_pts, pts[:, 1])
        d1x, d1y = np.gradient(xs, ts), np.gradient(ys, ts)
        d2x, d2y = np.gradient(d1x, ts), np.gradient(d1y, ts)
        samples = [
            _make_sample(float(t), np.array([xs[i], ys[i]]), np.array([d1x[i], d1y[i]]), np.array([d2x[i], d2y[i]]), comb_scale)
            for i, t in enumerate(ts)
        ]
    else:
        raise ValueError(f"Unsupported curve kind {kind!r}; expected 'arc', 'circle', 'bezier', 'bspline', or 'polyline'.")

    radii = [s.radius for s in samples if s.radius is not None]
    return CurvatureCombResult(
        curve_kind=kind, samples=tuple(samples),
        inflection_params=_find_inflections(samples),
        min_radius=min(radii) if radii else None,
        max_abs_curvature=max(abs(s.curvature) for s in samples),
    )
