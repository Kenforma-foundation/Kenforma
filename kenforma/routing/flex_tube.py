"""
kenforma.routing.flex_tube
==========================
Flexible 3D cubic B-spline hose/tube routing with exact arc-length calculation,
minimum bend-radius violation diagnostics, Route BOM (CSV/JSON), and lazy-OCC
swept tube solid generation. Zero ``OCC``/``scipy``/``networkx`` at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Optional, Sequence

import numpy as np


def _require_length_mm(val: Any, arg_name: str, *, positive: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{arg_name} requires a Pint length Quantity, got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('millimeter').magnitude)
    except Exception as exc:
        raise TypeError(f'{arg_name} must be convertible to millimeter, got {val!r}.') from exc
    if not math.isfinite(mag) or (positive and mag <= 0.0):
        raise ValueError(f'{arg_name} invalid value {val!r}.')
    return mag


def _extract_waypoints_mm(waypoints: Sequence[Any]) -> np.ndarray:
    if len(waypoints) < 2:
        raise ValueError('route_flex_tube requires at least 2 3D waypoints.')
    pts: list[tuple[float, float, float]] = []
    for i, wp in enumerate(waypoints):
        if not isinstance(wp, (tuple, list)) or len(wp) != 3:
            raise TypeError(f'waypoints[{i}] must be a 3-tuple of Pint length Quantities.')
        pts.append((
            _require_length_mm(wp[0], f'waypoints[{i}][0]'),
            _require_length_mm(wp[1], f'waypoints[{i}][1]'),
            _require_length_mm(wp[2], f'waypoints[{i}][2]'),
        ))
    return np.asarray(pts, dtype=float)


def _bspline_eval(ctrl: np.ndarray, knots: np.ndarray, degree: int, u: float) -> np.ndarray:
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


def _bspline_deriv_ctrl(ctrl: np.ndarray, knots: np.ndarray, deg: int) -> tuple[np.ndarray, np.ndarray]:
    q = np.array([
        (deg / (knots[i + deg + 1] - knots[i + 1])) * (ctrl[i + 1] - ctrl[i])
        if (knots[i + deg + 1] - knots[i + 1]) > 0 else np.zeros(3)
        for i in range(len(ctrl) - 1)
    ], dtype=float)
    return q, knots[1:-1]


@dataclass(frozen=True)
class FlexTubeSpec:
    """Flexible hose/tube dimensional and material specification (mm)."""

    outer_diameter_mm: float
    min_bend_radius_mm: float
    wall_thickness_mm: Optional[float] = None
    material: str = 'PTFE_BRAIDED'
    part_number: str = 'HOSE-001'

    @property
    def inner_diameter_mm(self) -> Optional[float]:
        if self.wall_thickness_mm is None:
            return None
        return self.outer_diameter_mm - 2.0 * self.wall_thickness_mm

    def as_dict(self) -> dict[str, Any]:
        return {
            'outer_diameter_mm': round(self.outer_diameter_mm, 6),
            'min_bend_radius_mm': round(self.min_bend_radius_mm, 6),
            'wall_thickness_mm': (
                None if self.wall_thickness_mm is None else round(self.wall_thickness_mm, 6)
            ),
            'inner_diameter_mm': (
                None if self.inner_diameter_mm is None else round(self.inner_diameter_mm, 6)
            ),
            'material': self.material,
            'part_number': self.part_number,
        }


@dataclass(frozen=True)
class BendViolation:
    """Sample point where local bend radius drops below ``min_bend_radius``."""

    t: float
    point_mm: tuple[float, float, float]
    actual_radius_mm: float
    min_bend_radius_mm: float

    def as_dict(self) -> dict[str, Any]:
        return {
            't': round(self.t, 6),
            'point_mm': [round(c, 6) for c in self.point_mm],
            'actual_radius_mm': round(self.actual_radius_mm, 6),
            'min_bend_radius_mm': round(self.min_bend_radius_mm, 6),
        }


@dataclass(frozen=True)
class FlexTubeRoute:
    """Evaluated 3D flexible tube route with bend-radius diagnostics and BOM."""

    spec: FlexTubeSpec
    waypoints_mm: tuple[tuple[float, float, float], ...]
    sampled_points_mm: tuple[tuple[float, float, float], ...]
    arc_length_mm: float
    min_actual_bend_radius_mm: Optional[float]
    violations: tuple[BendViolation, ...]

    @property
    def ok(self) -> bool:
        return len(self.violations) == 0

    def bom_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.spec.part_number,
            'material': self.spec.material,
            'outer_diameter_mm': round(self.spec.outer_diameter_mm, 4),
            'wall_thickness_mm': (
                None if self.spec.wall_thickness_mm is None else round(self.spec.wall_thickness_mm, 4)
            ),
            'cut_length_mm': round(self.arc_length_mm, 3),
            'min_bend_radius_spec_mm': round(self.spec.min_bend_radius_mm, 4),
            'min_actual_bend_radius_mm': (
                None if self.min_actual_bend_radius_mm is None else round(self.min_actual_bend_radius_mm, 4)
            ),
            'bend_ok': self.ok,
        }

    def bom_csv(self) -> str:
        b = self.bom_dict()
        cols = list(b.keys())
        vals = ['' if b[k] is None else str(b[k]) for k in cols]
        return ','.join(cols) + '\n' + ','.join(vals) + '\n'

    def to_dict(self) -> dict[str, Any]:
        return {
            'spec': self.spec.as_dict(),
            'waypoints_mm': [list(p) for p in self.waypoints_mm],
            'arc_length_mm': round(self.arc_length_mm, 6),
            'min_actual_bend_radius_mm': (
                None if self.min_actual_bend_radius_mm is None else round(self.min_actual_bend_radius_mm, 6)
            ),
            'ok': self.ok,
            'violation_count': len(self.violations),
            'violations': [v.as_dict() for v in self.violations],
            'bom': self.bom_dict(),
        }

    def build_solid(self) -> Any:
        """Lazily build a watertight OCC swept tube solid along the 3D spline."""
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
        from OCC.Core.BRepBuilderAPI import (
            BRepBuilderAPI_MakeEdge,
            BRepBuilderAPI_MakeFace,
            BRepBuilderAPI_MakeWire,
        )
        from OCC.Core.BRepOffsetAPI import BRepOffsetAPI_MakePipe
        from OCC.Core.GeomAPI import GeomAPI_PointsToBSpline
        from OCC.Core.TColgp import TColgp_Array1OfPnt
        from OCC.Core.gp import gp_Ax2, gp_Circ, gp_Dir, gp_Pnt

        pts = self.sampled_points_mm
        arr = TColgp_Array1OfPnt(1, len(pts))
        for idx, (x, y, z) in enumerate(pts, start=1):
            arr.SetValue(idx, gp_Pnt(x, y, z))
        curve = GeomAPI_PointsToBSpline(arr).Curve()
        spine = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(curve).Edge()).Wire()

        p0 = np.asarray(pts[0], dtype=float)
        t0 = np.asarray(pts[1], dtype=float) - p0
        t0 = t0 / max(float(np.linalg.norm(t0)), 1e-12)
        ax2 = gp_Ax2(gp_Pnt(*p0.tolist()), gp_Dir(*t0.tolist()))

        outer_face = BRepBuilderAPI_MakeFace(
            BRepBuilderAPI_MakeWire(
                BRepBuilderAPI_MakeEdge(gp_Circ(ax2, 0.5 * self.spec.outer_diameter_mm)).Edge()
            ).Wire()
        ).Face()
        outer_solid = BRepOffsetAPI_MakePipe(spine, outer_face).Shape()

        if self.spec.inner_diameter_mm is None or self.spec.inner_diameter_mm <= 0.0:
            return outer_solid

        inner_face = BRepBuilderAPI_MakeFace(
            BRepBuilderAPI_MakeWire(
                BRepBuilderAPI_MakeEdge(gp_Circ(ax2, 0.5 * self.spec.inner_diameter_mm)).Edge()
            ).Wire()
        ).Face()
        inner_solid = BRepOffsetAPI_MakePipe(spine, inner_face).Shape()
        return BRepAlgoAPI_Cut(outer_solid, inner_solid).Shape()


def route_flex_tube(
    waypoints: Sequence[Any],
    outer_diameter: Any,
    *,
    min_bend_radius: Any,
    wall_thickness: Any = None,
    material: str = 'PTFE_BRAIDED',
    part_number: str = 'HOSE-001',
    n_samples: int = 65,
) -> FlexTubeRoute:
    """Route a smooth 3D cubic B-spline flex tube and check bend-radius constraints."""
    if isinstance(n_samples, bool) or not isinstance(n_samples, int) or n_samples < 5:
        raise ValueError(f'n_samples must be an int >= 5, got {n_samples!r}.')
    ctrl = _extract_waypoints_mm(waypoints)
    od_mm = _require_length_mm(outer_diameter, 'outer_diameter', positive=True)
    r_min_mm = _require_length_mm(min_bend_radius, 'min_bend_radius', positive=True)
    wt_mm = None if wall_thickness is None else _require_length_mm(wall_thickness, 'wall_thickness', positive=True)
    if wt_mm is not None and 2.0 * wt_mm >= od_mm:
        raise ValueError('wall_thickness must be strictly less than outer_diameter / 2.')

    spec = FlexTubeSpec(
        outer_diameter_mm=od_mm,
        min_bend_radius_mm=r_min_mm,
        wall_thickness_mm=wt_mm,
        material=str(material),
        part_number=str(part_number),
    )
    deg = min(3, len(ctrl) - 1)
    n_int = max(0, len(ctrl) - deg - 1)
    knots = np.concatenate([np.zeros(deg + 1), np.linspace(0.0, 1.0, n_int + 2)[1:-1], np.ones(deg + 1)])
    q1, k1 = _bspline_deriv_ctrl(ctrl, knots, deg)
    q2, k2 = _bspline_deriv_ctrl(q1, k1, deg - 1) if deg >= 2 else (None, None)

    ts = np.linspace(0.0, 1.0, n_samples)
    sampled: list[tuple[float, float, float]] = []
    radii: list[float] = []
    violations: list[BendViolation] = []

    for t in ts:
        u = float(t)
        p = _bspline_eval(ctrl, knots, deg, u)
        d1 = _bspline_eval(q1, k1, deg - 1, u)
        d2 = _bspline_eval(q2, k2, deg - 2, u) if (q2 is not None and k2 is not None) else np.zeros(3)
        pt_tuple = (float(p[0]), float(p[1]), float(p[2]))
        sampled.append(pt_tuple)
        speed = float(np.linalg.norm(d1))
        cross_norm = float(np.linalg.norm(np.cross(d1, d2)))
        if speed > 1e-12 and cross_norm > 1e-12:
            kappa = cross_norm / (speed ** 3)
            r_cur = 1.0 / kappa
            radii.append(r_cur)
            if r_cur < r_min_mm:
                violations.append(BendViolation(t=u, point_mm=pt_tuple, actual_radius_mm=r_cur, min_bend_radius_mm=r_min_mm))

    arr = np.asarray(sampled, dtype=float)
    arc_len = float(np.sum(np.linalg.norm(np.diff(arr, axis=0), axis=1)))
    return FlexTubeRoute(
        spec=spec,
        waypoints_mm=tuple((float(p[0]), float(p[1]), float(p[2])) for p in ctrl),
        sampled_points_mm=tuple(sampled),
        arc_length_mm=arc_len,
        min_actual_bend_radius_mm=min(radii) if radii else None,
        violations=tuple(violations),
    )
