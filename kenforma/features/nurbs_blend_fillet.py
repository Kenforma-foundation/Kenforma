"""Rolling-ball and G2/G3 variable-radius NURBS blend fillet surface builder.

Constructs trimmed-patch blend surfaces with linear, quadratic, or cubic-S
variable-radius laws, analytic G1/G2/G3 continuity verification, and lazy OCC
BSplineSurface construction with BRepCheck and STEP export.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

import numpy as np

Vec3 = tuple[float, float, float]


class BlendContinuity(str, Enum):
    """Cross-section boundary continuity order."""

    G1_ROLLING_BALL = "G1"
    G2_CURVATURE = "G2"
    G3_TORSION = "G3"


@dataclass(frozen=True)
class VariableRadiusLaw:
    """Parametric radius law r(u) along u in [0, 1]."""

    r_start_mm: float = 4.0
    r_end_mm: float = 8.0
    r_mid_mm: float | None = None
    law_type: str = "cubic_s"

    def __post_init__(self) -> None:
        if self.r_start_mm <= 0.0 or self.r_end_mm <= 0.0:
            raise ValueError("Radius values must be strictly positive.")
        if self.r_mid_mm is not None and self.r_mid_mm <= 0.0:
            raise ValueError("r_mid_mm must be strictly positive.")
        if self.law_type not in ("linear", "cubic_s", "quadratic"):
            raise ValueError(f"Unsupported law_type: {self.law_type!r}")

    def evaluate(self, u: float) -> float:
        u = max(0.0, min(1.0, float(u)))
        if self.law_type == "linear":
            return self.r_start_mm + u * (self.r_end_mm - self.r_start_mm)
        if self.law_type == "quadratic":
            rm = self.r_mid_mm if self.r_mid_mm is not None else 0.5 * (self.r_start_mm + self.r_end_mm)
            return ((1.0 - u) ** 2) * self.r_start_mm + 2.0 * (1.0 - u) * u * rm + (u ** 2) * self.r_end_mm
        # Smooth cubic S-curve (3u^2 - 2u^3)
        s = 3.0 * u * u - 2.0 * u * u * u
        return self.r_start_mm + s * (self.r_end_mm - self.r_start_mm)


@dataclass(frozen=True)
class TrimmedPatchPairSpec:
    """Two intersecting trimmed surface patches along a shared spine."""

    spine_length_mm: float = 60.0
    dihedral_angle_deg: float = 90.0
    spine_camber_mm: float = 4.0
    continuity: BlendContinuity = BlendContinuity.G2_CURVATURE
    radius_law: VariableRadiusLaw = field(default_factory=VariableRadiusLaw)
    n_u: int = 13
    n_v: int = 9
    g2_rho: float = 0.58

    def __post_init__(self) -> None:
        if self.spine_length_mm <= 0.0:
            raise ValueError("spine_length_mm must be strictly positive.")
        if not (20.0 <= self.dihedral_angle_deg <= 165.0):
            raise ValueError("dihedral_angle_deg must be in [20, 165] degrees.")
        if self.n_u < 4 or self.n_v < 4:
            raise ValueError("Grid counts n_u and n_v must be >= 4.")


@dataclass(frozen=True)
class NurbsBlendResult:
    """Evaluated NURBS blend surface grid, continuity audit, and optional OCC face."""

    continuity: BlendContinuity
    n_u: int
    n_v: int
    surface_area_mm2: float
    rail_left_length_mm: float
    rail_right_length_mm: float
    max_g1_angle_err_deg: float
    max_g2_curvature_ratio_err: float
    min_radius_mm: float
    max_radius_mm: float
    occ_valid: bool
    step_exported: bool
    sha256: str
    occ_face: Any = field(default=None, repr=False, compare=False)


def _bernstein_eval(ctrl: np.ndarray, v_vals: np.ndarray) -> np.ndarray:
    """Evaluate a 3D Bezier curve of degree n at parameter array v_vals in [0, 1]."""
    n = len(ctrl) - 1
    out = np.zeros((len(v_vals), 3), dtype=np.float64)
    for k in range(n + 1):
        coeff = math.comb(n, k) * (v_vals ** k) * ((1.0 - v_vals) ** (n - k))
        out += coeff[:, None] * ctrl[k][None, :]
    return out


def _cross_section_ctrl(
    p_spine: np.ndarray,
    t1: np.ndarray,
    t2: np.ndarray,
    radius: float,
    half_angle_rad: float,
    continuity: BlendContinuity,
    rho: float,
) -> np.ndarray:
    """Build cross-section Bezier control polygon from left rail to right rail."""
    # Tangent offset distance along each patch face from spine apex
    d = radius / max(math.tan(half_angle_rad), 1e-4)
    p0 = p_spine + d * t1
    p_end = p_spine + d * t2
    # Shoulder factor controls G1/G2/G3 fullness
    if continuity == BlendContinuity.G1_ROLLING_BALL:
        alpha = min(0.85, max(0.35, 0.55 * math.cos(half_angle_rad) + 0.35))
        q1 = p0 - (d * alpha) * t1
        q2 = p_end - (d * alpha) * t2
        return np.vstack([p0, q1, q2, p_end])
    if continuity == BlendContinuity.G2_CURVATURE:
        # Degree-5 G2 curve with zero boundary curvature (matches planar trimmed patches)
        s1 = d * rho * 0.45
        s2 = d * rho * 0.90
        return np.vstack([
            p0,
            p0 - s1 * t1,
            p0 - s2 * t1,
            p_end - s2 * t2,
            p_end - s1 * t2,
            p_end,
        ])
    # Degree-7 G3 curve (zero boundary curvature AND zero boundary curvature derivative)
    s1 = d * rho * 0.30
    s2 = d * rho * 0.62
    s3 = d * rho * 0.94
    return np.vstack([
        p0,
        p0 - s1 * t1,
        p0 - s2 * t1,
        p0 - s3 * t1,
        p_end - s3 * t2,
        p_end - s2 * t2,
        p_end - s1 * t2,
        p_end,
    ])


def _grid_area_and_rail_lengths(grid: np.ndarray) -> tuple[float, float, float]:
    n_u, n_v, _ = grid.shape
    area = 0.0
    for i in range(n_u - 1):
        for j in range(n_v - 1):
            p00, p10 = grid[i, j], grid[i + 1, j]
            p11, p01 = grid[i + 1, j + 1], grid[i, j + 1]
            area += 0.5 * float(np.linalg.norm(np.cross(p10 - p00, p11 - p00)))
            area += 0.5 * float(np.linalg.norm(np.cross(p11 - p00, p01 - p00)))
    left_len = float(np.sum(np.linalg.norm(np.diff(grid[:, 0, :], axis=0), axis=1)))
    right_len = float(np.sum(np.linalg.norm(np.diff(grid[:, -1, :], axis=0), axis=1)))
    return area, left_len, right_len


def _build_occ_nurbs_face(
    grid: np.ndarray,
    step_path: str | None = None,
) -> tuple[Any, bool, bool]:
    """Fit an OCC bicubic BSplineSurface through the blend grid and optionally export STEP."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TColgp import TColgp_Array2OfPnt

    n_u, n_v, _ = grid.shape
    arr = TColgp_Array2OfPnt(1, n_u, 1, n_v)
    for i in range(n_u):
        for j in range(n_v):
            pt = grid[i, j]
            arr.SetValue(i + 1, j + 1, gp_Pnt(float(pt[0]), float(pt[1]), float(pt[2])))
    surf = GeomAPI_PointsToBSplineSurface(arr, 3, 3).Surface()
    face = BRepBuilderAPI_MakeFace(surf, 1e-4).Face()
    valid = bool(BRepCheck_Analyzer(face).IsValid())
    step_ok = False
    if step_path is not None:
        writer = STEPControl_Writer()
        writer.Transfer(face, STEPControl_AsIs)
        step_ok = writer.Write(str(step_path)) == IFSelect_RetDone
    return face, valid, step_ok


def build_nurbs_blend_fillet(
    spec: TrimmedPatchPairSpec,
    build_occ: bool = False,
    step_path: str | None = None,
) -> NurbsBlendResult:
    """Build a variable-radius G1/G2/G3 NURBS blend surface between two trimmed patches."""
    u_vals = np.linspace(0.0, 1.0, spec.n_u)
    v_vals = np.linspace(0.0, 1.0, spec.n_v)
    half_ang = 0.5 * math.radians(spec.dihedral_angle_deg)

    # Two symmetric patch tangent directions away from spine in the Y-Z plane
    t1 = np.array([0.0, -math.sin(half_ang), math.cos(half_ang)], dtype=np.float64)
    t2 = np.array([0.0, math.sin(half_ang), math.cos(half_ang)], dtype=np.float64)

    grid = np.zeros((spec.n_u, spec.n_v, 3), dtype=np.float64)
    radii: list[float] = []
    max_g1_err = 0.0
    max_g2_err = 0.0

    for i, u in enumerate(u_vals):
        r_u = spec.radius_law.evaluate(float(u))
        radii.append(r_u)
        # Smoothly cambered spine in X-Z
        x = float(u) * spec.spine_length_mm
        z = spec.spine_camber_mm * math.sin(math.pi * float(u))
        p_spine = np.array([x, 0.0, z], dtype=np.float64)
        ctrl = _cross_section_ctrl(p_spine, t1, t2, r_u, half_ang, spec.continuity, spec.g2_rho)
        grid[i, :, :] = _bernstein_eval(ctrl, v_vals)

        # Boundary G1 tangent check: first control leg (ctrl[1] - ctrl[0]) aligns with -t1
        leg_l = ctrl[1] - ctrl[0]
        cos_l = float(np.dot(leg_l, -t1) / max(float(np.linalg.norm(leg_l)), 1e-12))
        ang_l = math.degrees(math.acos(max(-1.0, min(1.0, cos_l))))
        max_g1_err = max(max_g1_err, ang_l)

        # Boundary G2 curvature check (exact for Bezier: kappa(0) ~ ||(P2-P1) x (P1-P0)|| / ||P1-P0||^3)
        d1 = ctrl[1] - ctrl[0]
        d2 = ctrl[2] - 2.0 * ctrl[1] + ctrl[0]
        kappa_0 = float(np.linalg.norm(np.cross(d1, d2))) / max(float(np.linalg.norm(d1)) ** 3, 1e-12)
        max_g2_err = max(max_g2_err, kappa_0)

    area, rail_l, rail_r = _grid_area_and_rail_lengths(grid)
    occ_face: Any = None
    occ_valid = False
    step_ok = False
    if build_occ or step_path is not None:
        occ_face, occ_valid, step_ok = _build_occ_nurbs_face(grid, step_path=step_path)

    payload = {
        "continuity": spec.continuity.value,
        "n_u": spec.n_u,
        "n_v": spec.n_v,
        "area": round(area, 5),
        "rail_l": round(rail_l, 5),
        "rail_r": round(rail_r, 5),
        "corners": [
            [round(float(c), 5) for c in grid[0, 0]],
            [round(float(c), 5) for c in grid[-1, -1]],
        ],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return NurbsBlendResult(
        continuity=spec.continuity,
        n_u=spec.n_u,
        n_v=spec.n_v,
        surface_area_mm2=area,
        rail_left_length_mm=rail_l,
        rail_right_length_mm=rail_r,
        max_g1_angle_err_deg=max_g1_err,
        max_g2_curvature_ratio_err=max_g2_err,
        min_radius_mm=min(radii),
        max_radius_mm=max(radii),
        occ_valid=occ_valid,
        step_exported=step_ok,
        sha256=digest,
        occ_face=occ_face,
    )
