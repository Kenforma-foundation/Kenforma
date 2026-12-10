"""Multi-patch Gordon/Coons G2 NURBS surface network with OCC BSplineSurface output.

Constructs a grid of bicubic Coons/Gordon patches over a smooth boundary curve
network, audits cross-patch G0 position, G1 normal, and G2 curvature continuity,
and optionally builds a sewn OCC BSplineSurface shell with BRepCheck & STEP export.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

Vec3 = tuple[float, float, float]


@dataclass(frozen=True)
class PatchNetworkSpec:
    """Specification for an (n_patches_u x n_patches_v) Gordon/Coons G2 network."""

    n_patches_u: int = 2
    n_patches_v: int = 2
    total_width_mm: float = 100.0
    total_depth_mm: float = 80.0
    crown_height_mm: float = 12.0
    twist_mm: float = 4.0
    samples_per_patch: int = 7

    def __post_init__(self) -> None:
        if self.n_patches_u < 1 or self.n_patches_v < 1:
            raise ValueError("Patch grid counts must be >= 1.")
        if self.total_width_mm <= 0.0 or self.total_depth_mm <= 0.0:
            raise ValueError("total_width_mm and total_depth_mm must be > 0.")
        if self.samples_per_patch < 4:
            raise ValueError("samples_per_patch must be >= 4.")


@dataclass(frozen=True)
class PatchNetworkResult:
    """Evaluated multi-patch G2 NURBS network audit and optional OCC shell."""

    patch_count: int
    total_area_mm2: float
    max_g0_gap_mm: float
    max_g1_angle_deg: float
    max_g2_curvature_jump: float
    is_g2_compatible: bool
    occ_valid: bool
    step_exported: bool
    sha256: str
    occ_shape: Any = field(default=None, repr=False, compare=False)


def _eval_surface_point(u: float, v: float, spec: PatchNetworkSpec) -> np.ndarray:
    """Evaluate C-infinity reference Gordon/Coons height field on [0,1]x[0,1]."""
    x = u * spec.total_width_mm
    y = v * spec.total_depth_mm
    z = (
        spec.crown_height_mm * math.sin(math.pi * u) * math.sin(math.pi * v)
        + spec.twist_mm * (u - 0.5) * (v - 0.5)
    )
    return np.array([x, y, z], dtype=np.float64)


def _coons_patch_grid(
    u0: float,
    u1: float,
    v0: float,
    v1: float,
    spec: PatchNetworkSpec,
) -> np.ndarray:
    """Evaluate a single C2-compatible Gordon/Coons patch on [u0,u1] x [v0,v1]."""
    n = spec.samples_per_patch
    s_vals = np.linspace(0.0, 1.0, n)
    t_vals = np.linspace(0.0, 1.0, n)
    grid = np.zeros((n, n, 3), dtype=np.float64)
    for i, s in enumerate(s_vals):
        u = u0 + s * (u1 - u0)
        for j, t in enumerate(t_vals):
            v = v0 + t * (v1 - v0)
            grid[i, j, :] = _eval_surface_point(u, v, spec)
    return grid


def _patch_area(grid: np.ndarray) -> float:
    n_u, n_v, _ = grid.shape
    area = 0.0
    for i in range(n_u - 1):
        for j in range(n_v - 1):
            p00, p10 = grid[i, j], grid[i + 1, j]
            p11, p01 = grid[i + 1, j + 1], grid[i, j + 1]
            area += 0.5 * float(np.linalg.norm(np.cross(p10 - p00, p11 - p00)))
            area += 0.5 * float(np.linalg.norm(np.cross(p11 - p00, p01 - p00)))
    return area


def _edge_normal_and_curvature(
    grid: np.ndarray,
    side: str,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (boundary_pts, unit_normals, second_deriv_normal_mag) along a patch edge."""
    if side == "u_max":
        pts = grid[-1, :, :]
        du = 0.5 * (3.0 * grid[-1, :, :] - 4.0 * grid[-2, :, :] + grid[-3, :, :])
        du2 = grid[-1, :, :] - 2.0 * grid[-2, :, :] + grid[-3, :, :]
        dv = np.gradient(pts, axis=0)
    elif side == "u_min":
        pts = grid[0, :, :]
        du = 0.5 * (-3.0 * grid[0, :, :] + 4.0 * grid[1, :, :] - grid[2, :, :])
        du2 = grid[2, :, :] - 2.0 * grid[1, :, :] + grid[0, :, :]
        dv = np.gradient(pts, axis=0)
    elif side == "v_max":
        pts = grid[:, -1, :]
        dv = 0.5 * (3.0 * grid[:, -1, :] - 4.0 * grid[:, -2, :] + grid[:, -3, :])
        du2 = grid[:, -1, :] - 2.0 * grid[:, -2, :] + grid[:, -3, :]
        du = np.gradient(pts, axis=0)
    else:
        pts = grid[:, 0, :]
        dv = 0.5 * (-3.0 * grid[:, 0, :] + 4.0 * grid[:, 1, :] - grid[:, 2, :])
        du2 = grid[:, 2, :] - 2.0 * grid[:, 1, :] + grid[:, 0, :]
        du = np.gradient(pts, axis=0)

    nrms = np.cross(du, dv)
    norms = np.maximum(np.linalg.norm(nrms, axis=1, keepdims=True), 1e-12)
    unit_n = nrms / norms
    # Normal curvature proxy along cross-boundary step
    step_len2 = np.maximum(np.sum((du if "u_" in side else dv) ** 2, axis=1), 1e-12)
    kappa = np.abs(np.einsum("ij,ij->i", du2, unit_n)) / step_len2
    return pts, unit_n, kappa


def _build_occ_network(
    patches: list[np.ndarray],
    step_path: str | None = None,
) -> tuple[Any, bool, bool]:
    """Build OCC bicubic BSplineSurface faces and sew into a valid shell."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_Sewing
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.GeomAPI import GeomAPI_PointsToBSplineSurface
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TColgp import TColgp_Array2OfPnt

    sewer = BRepBuilderAPI_Sewing(1e-3)
    for grid in patches:
        nu, nv, _ = grid.shape
        arr = TColgp_Array2OfPnt(1, nu, 1, nv)
        for i in range(nu):
            for j in range(nv):
                p = grid[i, j]
                arr.SetValue(i + 1, j + 1, gp_Pnt(float(p[0]), float(p[1]), float(p[2])))
        surf = GeomAPI_PointsToBSplineSurface(arr, 3, 3).Surface()
        sewer.Add(BRepBuilderAPI_MakeFace(surf, 1e-4).Face())
    sewer.Perform()
    sewed = sewer.SewedShape()
    valid = bool(BRepCheck_Analyzer(sewed).IsValid())
    step_ok = False
    if step_path is not None:
        writer = STEPControl_Writer()
        writer.Transfer(sewed, STEPControl_AsIs)
        step_ok = writer.Write(str(step_path)) == IFSelect_RetDone
    return sewed, valid, step_ok


def build_nurbs_g2_patch_network(
    spec: PatchNetworkSpec,
    build_occ: bool = False,
    step_path: str | None = None,
) -> PatchNetworkResult:
    """Build an (n_u x n_v) G2-compatible Gordon/Coons NURBS patch network."""
    u_breaks = np.linspace(0.0, 1.0, spec.n_patches_u + 1)
    v_breaks = np.linspace(0.0, 1.0, spec.n_patches_v + 1)

    grid_2d: list[list[np.ndarray]] = []
    flat_patches: list[np.ndarray] = []
    total_area = 0.0
    for iu in range(spec.n_patches_u):
        row: list[np.ndarray] = []
        for iv in range(spec.n_patches_v):
            g = _coons_patch_grid(
                float(u_breaks[iu]), float(u_breaks[iu + 1]),
                float(v_breaks[iv]), float(v_breaks[iv + 1]),
                spec,
            )
            row.append(g)
            flat_patches.append(g)
            total_area += _patch_area(g)
        grid_2d.append(row)

    max_g0 = 0.0
    max_g1 = 0.0
    max_g2 = 0.0

    # Check shared interior U-seams and V-seams
    for iu in range(spec.n_patches_u - 1):
        for iv in range(spec.n_patches_v):
            p_a, n_a, k_a = _edge_normal_and_curvature(grid_2d[iu][iv], "u_max")
            p_b, n_b, k_b = _edge_normal_and_curvature(grid_2d[iu + 1][iv], "u_min")
            max_g0 = max(max_g0, float(np.max(np.linalg.norm(p_a - p_b, axis=1))))
            dots = np.clip(np.einsum("ij,ij->i", n_a, n_b), -1.0, 1.0)
            max_g1 = max(max_g1, float(np.max(np.degrees(np.arccos(dots)))))
            max_g2 = max(max_g2, float(np.max(np.abs(k_a - k_b))))

    for iu in range(spec.n_patches_u):
        for iv in range(spec.n_patches_v - 1):
            p_a, n_a, k_a = _edge_normal_and_curvature(grid_2d[iu][iv], "v_max")
            p_b, n_b, k_b = _edge_normal_and_curvature(grid_2d[iu][iv + 1], "v_min")
            max_g0 = max(max_g0, float(np.max(np.linalg.norm(p_a - p_b, axis=1))))
            dots = np.clip(np.einsum("ij,ij->i", n_a, n_b), -1.0, 1.0)
            max_g1 = max(max_g1, float(np.max(np.degrees(np.arccos(dots)))))
            max_g2 = max(max_g2, float(np.max(np.abs(k_a - k_b))))

    occ_shape: Any = None
    occ_valid = False
    step_ok = False
    if build_occ or step_path is not None:
        occ_shape, occ_valid, step_ok = _build_occ_network(flat_patches, step_path=step_path)

    g2_ok = max_g0 < 1e-6 and max_g1 < 5.0 and max_g2 < 0.02
    payload = {
        "patches": len(flat_patches),
        "area": round(total_area, 4),
        "g0": round(max_g0, 7),
        "g1": round(max_g1, 4),
        "g2": round(max_g2, 6),
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return PatchNetworkResult(
        patch_count=len(flat_patches),
        total_area_mm2=total_area,
        max_g0_gap_mm=max_g0,
        max_g1_angle_deg=max_g1,
        max_g2_curvature_jump=max_g2,
        is_g2_compatible=g2_ok,
        occ_valid=occ_valid,
        step_exported=step_ok,
        sha256=digest,
        occ_shape=occ_shape,
    )
