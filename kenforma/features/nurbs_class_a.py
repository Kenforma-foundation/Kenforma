"""Class-A NURBS zebra reflection, curvature combs, degree elevation, knot insertion & fairing (Sprint 111 Track 1).

Provides pure-Python Class-A surfacing algorithms plus lazy-OCC BSplineSurface
reconstruction:
- Exact Bézier degree elevation (`p -> p+1`) preserving geometry to machine precision
- Boehm B-spline knot insertion preserving curve identity
- G2/G3 curvature-energy control-polygon fairing (clamped endpoints & tangents)
- Tensor-product surface Gaussian (K) & Mean (H) curvature, combs & zebra reflection
- Lazy-OCC `Geom_BSplineSurface` / `TopoDS_Face` builder + `BRepCheck_Analyzer`

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


@dataclass(frozen=True)
class ClassASurfaceReport:
    """Class-A reflection, curvature comb, and fairness diagnostics."""

    grid_shape: tuple[int, int]
    surface_area_mm2: float
    min_gaussian_k: float
    max_gaussian_k: float
    min_mean_h: float
    max_mean_h: float
    zebra_stripe_count: int
    zebra_continuity_score: float
    max_comb_magnitude: float


@dataclass(frozen=True)
class ClassAOccResult:
    """OCC BSplineSurface build result for a Class-A patch."""

    shape: Any
    is_valid: bool
    surface_area_mm2: float
    u_degree: int
    v_degree: int
    report: ClassASurfaceReport


def elevate_bezier_degree(ctrl_pts: np.ndarray) -> np.ndarray:
    """Elevate a Bézier control polygon from degree ``p`` to ``p + 1`` exactly."""
    pts = np.asarray(ctrl_pts, dtype=float)
    if pts.ndim != 2 or pts.shape[0] < 2:
        raise ValueError('ctrl_pts must have shape (p+1 >= 2, D)')
    n = pts.shape[0] - 1  # current degree
    new_pts = np.zeros((n + 2, pts.shape[1]), dtype=float)
    new_pts[0] = pts[0]
    new_pts[-1] = pts[-1]
    for i in range(1, n + 1):
        alpha = i / float(n + 1)
        new_pts[i] = alpha * pts[i - 1] + (1.0 - alpha) * pts[i]
    return new_pts


def evaluate_bezier_curve(ctrl_pts: np.ndarray, t_vals: np.ndarray) -> np.ndarray:
    """Evaluate a Bézier curve via de Casteljau's algorithm at ``t_vals`` in [0, 1]."""
    pts = np.asarray(ctrl_pts, dtype=float)
    t_arr = np.asarray(t_vals, dtype=float)
    out = np.zeros((len(t_arr), pts.shape[1]), dtype=float)
    for idx, t in enumerate(t_arr):
        work = pts.copy()
        for r in range(1, len(pts)):
            work[:-r] = (1.0 - t) * work[:-r] + t * work[1 : len(pts) - r + 1]
        out[idx] = work[0]
    return out


def insert_bspline_knot(
    ctrl_pts: np.ndarray,
    knots: Sequence[float],
    degree: int,
    u_new: float,
) -> tuple[np.ndarray, tuple[float, ...]]:
    """Insert a single knot ``u_new`` into a B-spline curve using Boehm's algorithm."""
    pts = np.asarray(ctrl_pts, dtype=float)
    kv = list(float(x) for x in knots)
    p = int(degree)
    n_pts = pts.shape[0]
    if len(kv) != n_pts + p + 1:
        raise ValueError(f'Expected {n_pts + p + 1} knots for {n_pts} pts & degree {p}, got {len(kv)}')
    if not (kv[p] <= u_new <= kv[n_pts]):
        raise ValueError(f'u_new={u_new} outside valid domain [{kv[p]}, {kv[n_pts]}]')

    # Find knot span k such that kv[k] <= u_new < kv[k+1]
    k = p
    for idx in range(p, n_pts):
        if kv[idx] <= u_new < kv[idx + 1]:
            k = idx
            break
    else:
        k = n_pts - 1

    new_pts = np.zeros((n_pts + 1, pts.shape[1]), dtype=float)
    for i in range(n_pts + 1):
        if i <= k - p:
            new_pts[i] = pts[i]
        elif i >= k + 1:
            new_pts[i] = pts[i - 1]
        else:
            denom = kv[i + p] - kv[i]
            alpha = (u_new - kv[i]) / denom if abs(denom) > 1e-12 else 0.0
            new_pts[i] = (1.0 - alpha) * pts[i - 1] + alpha * pts[i]

    new_knots = tuple(kv[: k + 1] + [float(u_new)] + kv[k + 1 :])
    return new_pts, new_knots


def fair_control_polygon(
    ctrl_pts: np.ndarray,
    *,
    iterations: int = 8,
    alpha: float = 0.25,
    clamp_tangents: bool = True,
) -> tuple[np.ndarray, float, float]:
    """Apply G2/G3 biharmonic smoothing to interior control points.

    Returns ``(faired_pts, bending_energy_before, bending_energy_after)``.
    """
    pts = np.asarray(ctrl_pts, dtype=float).copy()
    if pts.ndim != 2 or pts.shape[0] < 5:
        raise ValueError('fair_control_polygon requires at least 5 control points')
    if not (0.0 < alpha <= 0.5):
        raise ValueError('alpha must be in (0, 0.5]')

    def _energy(arr: np.ndarray) -> float:
        d2 = arr[2:] - 2.0 * arr[1:-1] + arr[:-2]
        return float(np.sum(d2 * d2))

    e0 = _energy(pts)
    lo = 2 if clamp_tangents else 1
    hi = pts.shape[0] - (2 if clamp_tangents else 1)
    for _ in range(iterations):
        nxt = pts.copy()
        for i in range(lo, hi):
            avg = 0.5 * (pts[i - 1] + pts[i + 1])
            nxt[i] = (1.0 - alpha) * pts[i] + alpha * avg
        pts = nxt
    e1 = _energy(pts)
    return pts, e0, e1


def analyze_class_a_surface(
    surface_grid_xyz: np.ndarray,
    *,
    n_zebra_stripes: int = 12,
    view_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
) -> ClassASurfaceReport:
    """Compute Gaussian/mean curvature, curvature combs & zebra reflection continuity."""
    grid = np.asarray(surface_grid_xyz, dtype=float)
    if grid.ndim != 3 or grid.shape[2] != 3 or grid.shape[0] < 4 or grid.shape[1] < 4:
        raise ValueError('surface_grid_xyz must have shape (nu >= 4, nv >= 4, 3)')

    # Central finite-difference partials on interior grid
    ru = 0.5 * (grid[2:, 1:-1] - grid[:-2, 1:-1])
    rv = 0.5 * (grid[1:-1, 2:] - grid[1:-1, :-2])
    ruu = grid[2:, 1:-1] - 2.0 * grid[1:-1, 1:-1] + grid[:-2, 1:-1]
    rvv = grid[1:-1, 2:] - 2.0 * grid[1:-1, 1:-1] + grid[1:-1, :-2]
    ruv = 0.25 * (grid[2:, 2:] - grid[2:, :-2] - grid[:-2, 2:] + grid[:-2, :-2])

    cross = np.cross(ru, rv)
    cross_norm = np.linalg.norm(cross, axis=-1)
    safe_norm = np.maximum(cross_norm, 1e-12)
    normals = cross / safe_norm[..., None]

    # First & second fundamental form coefficients
    e_f = np.sum(ru * ru, axis=-1)
    f_f = np.sum(ru * rv, axis=-1)
    g_f = np.sum(rv * rv, axis=-1)
    l_s = np.sum(ruu * normals, axis=-1)
    m_s = np.sum(ruv * normals, axis=-1)
    n_s = np.sum(rvv * normals, axis=-1)

    denom = np.maximum(e_f * g_f - f_f * f_f, 1e-12)
    gauss_k = (l_s * n_s - m_s * m_s) / denom
    mean_h = 0.5 * (e_f * n_s - 2.0 * f_f * m_s + g_f * l_s) / denom

    # Surface area via quad triangles
    p00, p10 = grid[:-1, :-1], grid[1:, :-1]
    p01, p11 = grid[:-1, 1:], grid[1:, 1:]
    area = float(
        np.sum(
            0.5 * np.linalg.norm(np.cross(p10 - p00, p01 - p00), axis=-1)
            + 0.5 * np.linalg.norm(np.cross(p10 - p11, p01 - p11), axis=-1)
        )
    )

    # Zebra reflection vector R = 2(N.V)N - V -> stripe phase from R_z
    v_vec = np.asarray(view_dir, dtype=float)
    v_vec = v_vec / max(float(np.linalg.norm(v_vec)), 1e-12)
    ndotv = np.sum(normals * v_vec, axis=-1)
    refl = 2.0 * ndotv[..., None] * normals - v_vec
    zebra_phase = np.cos(2.0 * math.pi * n_zebra_stripes * refl[..., 2])
    # Smoothness metric: 1 / (1 + mean adjacent phase gradient)
    grad_z = float(np.mean(np.abs(np.diff(zebra_phase, axis=0)))) + float(
        np.mean(np.abs(np.diff(zebra_phase, axis=1)))
    )
    zebra_score = 1.0 / (1.0 + grad_z)

    return ClassASurfaceReport(
        grid_shape=(int(grid.shape[0]), int(grid.shape[1])),
        surface_area_mm2=area,
        min_gaussian_k=float(np.min(gauss_k)),
        max_gaussian_k=float(np.max(gauss_k)),
        min_mean_h=float(np.min(mean_h)),
        max_mean_h=float(np.max(mean_h)),
        zebra_stripe_count=n_zebra_stripes,
        zebra_continuity_score=zebra_score,
        max_comb_magnitude=float(np.max(np.abs(mean_h))),
    )


def build_class_a_occ_surface(surface_grid_xyz: np.ndarray) -> ClassAOccResult:
    """Build a valid OCC BSplineSurface face from a Class-A grid."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TColgp import TColgp_Array2OfPnt

    report = analyze_class_a_surface(surface_grid_xyz)
    grid = np.asarray(surface_grid_xyz, dtype=float)
    nu, nv, _ = grid.shape
    arr = TColgp_Array2OfPnt(1, nu, 1, nv)
    for i in range(nu):
        for j in range(nv):
            arr.SetValue(i + 1, j + 1, gp_Pnt(float(grid[i, j, 0]), float(grid[i, j, 1]), float(grid[i, j, 2])))

    bsurf = GeomAPI_PointsToBSplineSurface(arr, 3, 3).Surface()
    face = BRepBuilderAPI_MakeFace(bsurf, 1e-4).Face()
    valid = bool(BRepCheck_Analyzer(face).IsValid())

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(face, sp)
    area = float(sp.Mass())

    return ClassAOccResult(
        shape=face,
        is_valid=valid,
        surface_area_mm2=area,
        u_degree=int(bsurf.UDegree()),
        v_degree=int(bsurf.VDegree()),
        report=report,
    )
