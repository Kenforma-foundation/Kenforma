"""Rational quadratic Bezier rho-conic & focus-vertex parabola solver + OCC B-spline export."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

_GL5_NODES = np.array(
    [0.0469100770306680, 0.2307653449471585, 0.5000000000000000, 0.7692346550528415, 0.9530899229693320],
    dtype=float,
)
_GL5_WEIGHTS = np.array(
    [0.1184634425280945, 0.2393143352496832, 0.2844444444444444, 0.2393143352496832, 0.1184634425280945],
    dtype=float,
)


@dataclass(frozen=True)
class RhoConicSpec:
    """Rational quadratic Bezier conic defined by endpoints (p0, p2), shoulder p1 & rho in (0, 1)."""

    p0_mm: tuple[float, float]
    p1_mm: tuple[float, float]
    p2_mm: tuple[float, float]
    rho: float = 0.5

    def __post_init__(self) -> None:
        if not (0.0 < self.rho < 1.0):
            raise ValueError("rho must be strictly in (0, 1)")
        a = np.asarray(self.p0_mm, dtype=float)
        b = np.asarray(self.p1_mm, dtype=float)
        c = np.asarray(self.p2_mm, dtype=float)
        area2 = abs((b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]))
        if area2 <= 1e-9:
            raise ValueError("Conic control triangle (p0, p1, p2) must be non-collinear")

    @property
    def weight_w1(self) -> float:
        return self.rho / (1.0 - self.rho)

    @property
    def conic_type(self) -> str:
        if abs(self.rho - 0.5) <= 1e-6:
            return "parabola"
        return "ellipse" if self.rho < 0.5 else "hyperbola"


@dataclass(frozen=True)
class FocusVertexParabolaSpec:
    """Focus-vertex parabola segment parameterized in local canonical coords."""

    vertex_mm: tuple[float, float]
    focus_mm: tuple[float, float]
    u_min_mm: float = -20.0
    u_max_mm: float = 20.0

    def __post_init__(self) -> None:
        dx = self.focus_mm[0] - self.vertex_mm[0]
        dy = self.focus_mm[1] - self.vertex_mm[1]
        if math.hypot(dx, dy) <= 1e-9:
            raise ValueError("focus_mm and vertex_mm must be distinct")
        if self.u_max_mm <= self.u_min_mm:
            raise ValueError("u_max_mm must exceed u_min_mm")

    @property
    def focal_length_mm(self) -> float:
        return math.hypot(self.focus_mm[0] - self.vertex_mm[0], self.focus_mm[1] - self.vertex_mm[1])

    def to_rho_conic(self) -> RhoConicSpec:
        """Convert exact parabola arc [u_min, u_max] into a rho=0.5 quadratic Bezier."""
        v = np.asarray(self.vertex_mm, dtype=float)
        f = np.asarray(self.focus_mm, dtype=float)
        p = float(np.linalg.norm(f - v))
        axis_y = (f - v) / p
        axis_x = np.array([axis_y[1], -axis_y[0]], dtype=float)

        def _pt(u: float) -> np.ndarray:
            y_loc = (u * u) / (4.0 * p)
            return v + u * axis_x + y_loc * axis_y

        p0 = _pt(self.u_min_mm)
        p2 = _pt(self.u_max_mm)
        # Intersection of tangents at u_min and u_max lies at u_mid, y = (u_min * u_max)/(4p)
        u_mid = 0.5 * (self.u_min_mm + self.u_max_mm)
        y_int = (self.u_min_mm * self.u_max_mm) / (4.0 * p)
        p1 = v + u_mid * axis_x + y_int * axis_y
        return RhoConicSpec(
            p0_mm=(float(p0[0]), float(p0[1])),
            p1_mm=(float(p1[0]), float(p1[1])),
            p2_mm=(float(p2[0]), float(p2[1])),
            rho=0.5,
        )


@dataclass(frozen=True)
class ConicSample:
    """Point, tangent, curvature and arc-length sample on a conic."""

    t: float
    point_mm: tuple[float, float]
    tangent: tuple[float, float]
    curvature_per_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "t": float(self.t),
            "point_mm": [float(self.point_mm[0]), float(self.point_mm[1])],
            "tangent": [float(self.tangent[0]), float(self.tangent[1])],
            "curvature_per_mm": float(self.curvature_per_mm),
        }


@dataclass(frozen=True)
class ConicAnalysisResult:
    """Summary of a rho-conic curve: classification, shoulder point, arc length & curvature."""

    conic_type: str
    rho: float
    weight_w1: float
    shoulder_point_mm: tuple[float, float]
    arc_length_mm: float
    shoulder_curvature_per_mm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "conic_type": self.conic_type,
            "rho": float(self.rho),
            "weight_w1": float(self.weight_w1),
            "shoulder_point_mm": [float(self.shoulder_point_mm[0]), float(self.shoulder_point_mm[1])],
            "arc_length_mm": float(self.arc_length_mm),
            "shoulder_curvature_per_mm": float(self.shoulder_curvature_per_mm),
        }


def evaluate_rho_conic(spec: RhoConicSpec, t: float) -> ConicSample:
    """Evaluate point, unit tangent & signed curvature of a rational quadratic Bezier conic."""
    p0 = np.asarray(spec.p0_mm, dtype=float)
    p1 = np.asarray(spec.p1_mm, dtype=float)
    p2 = np.asarray(spec.p2_mm, dtype=float)
    w1 = spec.weight_w1
    u = 1.0 - t

    # Homogeneous numerator A(t) and denominator W(t)
    a0 = (u * u) * p0 + 2.0 * u * t * w1 * p1 + (t * t) * p2
    w0 = u * u + 2.0 * u * t * w1 + t * t

    a1 = -2.0 * u * p0 + 2.0 * (1.0 - 2.0 * t) * w1 * p1 + 2.0 * t * p2
    w1_d = -2.0 * u + 2.0 * (1.0 - 2.0 * t) * w1 + 2.0 * t

    a2 = 2.0 * p0 - 4.0 * w1 * p1 + 2.0 * p2
    w2_d = 2.0 - 4.0 * w1 + 2.0

    c0 = a0 / w0
    c1 = (a1 - w1_d * c0) / w0
    c2 = (a2 - 2.0 * w1_d * c1 - w2_d * c0) / w0

    speed = float(np.linalg.norm(c1))
    tan = c1 / max(1e-12, speed)
    kappa = float(c1[0] * c2[1] - c1[1] * c2[0]) / max(1e-12, speed ** 3)
    return ConicSample(
        t=float(t),
        point_mm=(float(c0[0]), float(c0[1])),
        tangent=(float(tan[0]), float(tan[1])),
        curvature_per_mm=float(kappa),
    )


def conic_arc_length_mm(spec: RhoConicSpec) -> float:
    """Compute rational conic arc length via 5-point Gauss-Legendre quadrature."""
    p0 = np.asarray(spec.p0_mm, dtype=float)
    p1 = np.asarray(spec.p1_mm, dtype=float)
    p2 = np.asarray(spec.p2_mm, dtype=float)
    w1 = spec.weight_w1
    total = 0.0
    for node, weight in zip(_GL5_NODES, _GL5_WEIGHTS):
        t = float(node)
        u = 1.0 - t
        a0 = (u * u) * p0 + 2.0 * u * t * w1 * p1 + (t * t) * p2
        w0 = u * u + 2.0 * u * t * w1 + t * t
        a1 = -2.0 * u * p0 + 2.0 * (1.0 - 2.0 * t) * w1 * p1 + 2.0 * t * p2
        w1_d = -2.0 * u + 2.0 * (1.0 - 2.0 * t) * w1 + 2.0 * t
        c1 = (a1 - w1_d * (a0 / w0)) / w0
        total += float(weight) * float(np.linalg.norm(c1))
    return total


def analyze_rho_conic(spec: RhoConicSpec) -> ConicAnalysisResult:
    """Compute conic classification, shoulder point, arc length & shoulder curvature."""
    mid = evaluate_rho_conic(spec, 0.5)
    return ConicAnalysisResult(
        conic_type=spec.conic_type,
        rho=float(spec.rho),
        weight_w1=float(spec.weight_w1),
        shoulder_point_mm=mid.point_mm,
        arc_length_mm=float(conic_arc_length_mm(spec)),
        shoulder_curvature_per_mm=float(mid.curvature_per_mm),
    )


def point_on_parabola_residual(spec: FocusVertexParabolaSpec, pt_mm: tuple[float, float]) -> float:
    """Exact geometric residual |P - F| - dist(P, directrix) (zero on parabola)."""
    v = np.asarray(spec.vertex_mm, dtype=float)
    f = np.asarray(spec.focus_mm, dtype=float)
    p_len = float(np.linalg.norm(f - v))
    axis_y = (f - v) / p_len
    pt = np.asarray(pt_mm, dtype=float)
    dist_focus = float(np.linalg.norm(pt - f))
    # Directrix is line perpendicular to axis_y at v - p * axis_y
    dist_directrix = float(np.dot(pt - (v - p_len * axis_y), axis_y))
    return dist_focus - dist_directrix


def export_conic_to_occ_edge(spec: RhoConicSpec, *, z_mm: float = 0.0) -> Any:
    """Export a RhoConicSpec as a rational degree-2 OCC B-spline TopoDS_Edge (lazy OCC import)."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeEdge
    from OCC.Core.Geom import Geom_BSplineCurve
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.TColgp import TColgp_Array1OfPnt
    from OCC.Core.TColStd import TColStd_Array1OfInteger, TColStd_Array1OfReal

    poles = TColgp_Array1OfPnt(1, 3)
    poles.SetValue(1, gp_Pnt(spec.p0_mm[0], spec.p0_mm[1], z_mm))
    poles.SetValue(2, gp_Pnt(spec.p1_mm[0], spec.p1_mm[1], z_mm))
    poles.SetValue(3, gp_Pnt(spec.p2_mm[0], spec.p2_mm[1], z_mm))

    weights = TColStd_Array1OfReal(1, 3)
    weights.SetValue(1, 1.0)
    weights.SetValue(2, float(spec.weight_w1))
    weights.SetValue(3, 1.0)

    knots = TColStd_Array1OfReal(1, 2)
    knots.SetValue(1, 0.0)
    knots.SetValue(2, 1.0)

    mults = TColStd_Array1OfInteger(1, 2)
    mults.SetValue(1, 3)
    mults.SetValue(2, 3)

    curve = Geom_BSplineCurve(poles, weights, knots, mults, 2)
    return BRepBuilderAPI_MakeEdge(curve).Edge()
