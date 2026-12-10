"""Vectorized Analytic CSG/SDF Evaluator & Surface-Nets Isosurface Preview Extractor.

Pure-NumPy signed-distance-field (SDF) modeling & interactive mesh extractor
targeting ``<8 ms`` live drag previews without invoking full B-Rep rebuilds:
- Analytic SDF primitives: ``SdfSphere``, ``SdfBox``, ``SdfCylinder``, ``SdfTorus``.
- CSG combinators: ``SdfUnion``, ``SdfSubtract``, ``SdfIntersect``, and
  polynomial ``SdfSmoothUnion`` (smooth fillet blend).
- Vectorized Surface-Nets isosurface extractor emitting indexed triangle meshes
  with finite-difference SDF gradient normals.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Tuple, Union
import numpy as np


@dataclass(frozen=True)
class SdfSphere:
    center: Tuple[float, float, float]
    radius: float


@dataclass(frozen=True)
class SdfBox:
    center: Tuple[float, float, float]
    half_extents: Tuple[float, float, float]


@dataclass(frozen=True)
class SdfCylinder:
    center: Tuple[float, float, float]
    radius: float
    half_height: float


@dataclass(frozen=True)
class SdfTorus:
    center: Tuple[float, float, float]
    major_radius: float
    minor_radius: float


@dataclass(frozen=True)
class SdfUnion:
    a: "SdfNode"
    b: "SdfNode"


@dataclass(frozen=True)
class SdfSubtract:
    a: "SdfNode"
    b: "SdfNode"


@dataclass(frozen=True)
class SdfIntersect:
    a: "SdfNode"
    b: "SdfNode"


@dataclass(frozen=True)
class SdfSmoothUnion:
    a: "SdfNode"
    b: "SdfNode"
    k: float = 2.0


SdfNode = Union[SdfSphere, SdfBox, SdfCylinder, SdfTorus, SdfUnion, SdfSubtract, SdfIntersect, SdfSmoothUnion]


@dataclass(frozen=True)
class SdfPreviewMesh:
    vertices: np.ndarray        # (V, 3) float32
    indices: np.ndarray         # (T, 3) uint32
    normals: np.ndarray         # (V, 3) float32
    active_cells: int
    grid_shape: Tuple[int, int, int]


def evaluate_sdf(node: SdfNode, pts: np.ndarray) -> np.ndarray:
    """Evaluate signed distance at points ``pts`` of shape ``(..., 3)``."""
    p = np.asarray(pts, dtype=np.float32)
    if isinstance(node, SdfSphere):
        c = np.asarray(node.center, dtype=np.float32)
        return np.linalg.norm(p - c, axis=-1) - float(node.radius)
    if isinstance(node, SdfBox):
        c = np.asarray(node.center, dtype=np.float32)
        b = np.asarray(node.half_extents, dtype=np.float32)
        q = np.abs(p - c) - b
        outside = np.linalg.norm(np.maximum(q, 0.0), axis=-1)
        inside = np.minimum(np.max(q, axis=-1), 0.0)
        return outside + inside
    if isinstance(node, SdfCylinder):
        c = np.asarray(node.center, dtype=np.float32)
        rel = p - c
        d_rad = np.hypot(rel[..., 0], rel[..., 1]) - float(node.radius)
        d_z = np.abs(rel[..., 2]) - float(node.half_height)
        outside = np.hypot(np.maximum(d_rad, 0.0), np.maximum(d_z, 0.0))
        inside = np.minimum(np.maximum(d_rad, d_z), 0.0)
        return outside + inside
    if isinstance(node, SdfTorus):
        c = np.asarray(node.center, dtype=np.float32)
        rel = p - c
        q_x = np.hypot(rel[..., 0], rel[..., 1]) - float(node.major_radius)
        return np.hypot(q_x, rel[..., 2]) - float(node.minor_radius)
    if isinstance(node, SdfUnion):
        return np.minimum(evaluate_sdf(node.a, p), evaluate_sdf(node.b, p))
    if isinstance(node, SdfSubtract):
        return np.maximum(evaluate_sdf(node.a, p), -evaluate_sdf(node.b, p))
    if isinstance(node, SdfIntersect):
        return np.maximum(evaluate_sdf(node.a, p), evaluate_sdf(node.b, p))
    if isinstance(node, SdfSmoothUnion):
        da = evaluate_sdf(node.a, p)
        db = evaluate_sdf(node.b, p)
        k = max(float(node.k), 1e-6)
        h = np.clip(0.5 + 0.5 * (db - da) / k, 0.0, 1.0)
        return db * (1.0 - h) + da * h - k * h * (1.0 - h)
    raise TypeError(f"Unsupported SdfNode type {type(node).__name__}")


def extract_sdf_preview_mesh(
    node: SdfNode,
    bounds_min: Tuple[float, float, float],
    bounds_max: Tuple[float, float, float],
    *,
    resolution: Tuple[int, int, int] = (24, 24, 24),
    iso_level: float = 0.0,
) -> SdfPreviewMesh:
    """Sample ``node`` on a 3D grid and extract a Surface-Nets triangle mesh."""
    nx, ny, nz = (int(resolution[0]), int(resolution[1]), int(resolution[2]))
    if nx < 3 or ny < 3 or nz < 3:
        raise ValueError("Grid resolution must be >= 3 along each axis")

    bmin = np.asarray(bounds_min, dtype=np.float32)
    bmax = np.asarray(bounds_max, dtype=np.float32)
    if np.any(bmax <= bmin):
        raise ValueError("bounds_max must be strictly greater than bounds_min")

    xs = np.linspace(bmin[0], bmax[0], nx, dtype=np.float32)
    ys = np.linspace(bmin[1], bmax[1], ny, dtype=np.float32)
    zs = np.linspace(bmin[2], bmax[2], nz, dtype=np.float32)
    gx, gy, gz = np.meshgrid(xs, ys, zs, indexing="ij")
    pts = np.stack((gx, gy, gz), axis=-1)
    field = evaluate_sdf(node, pts) - float(iso_level)

    # Identify cells (nx-1, ny-1, nz-1) whose 8 corners straddle iso_level
    c000 = field[:-1, :-1, :-1]
    c100 = field[1:, :-1, :-1]
    c010 = field[:-1, 1:, :-1]
    c110 = field[1:, 1:, :-1]
    c001 = field[:-1, :-1, 1:]
    c101 = field[1:, :-1, 1:]
    c011 = field[:-1, 1:, 1:]
    c111 = field[1:, 1:, 1:]

    corners = np.stack((c000, c100, c010, c110, c001, c101, c011, c111), axis=-1)
    c_min = corners.min(axis=-1)
    c_max = corners.max(axis=-1)
    active = (c_min <= 0.0) & (c_max > 0.0)
    active_coords = np.argwhere(active)
    n_active = int(active_coords.shape[0])

    if n_active == 0:
        empty_v = np.zeros((0, 3), dtype=np.float32)
        empty_i = np.zeros((0, 3), dtype=np.uint32)
        return SdfPreviewMesh(empty_v, empty_i, empty_v, 0, (nx, ny, nz))

    cell_to_vert = np.full((nx - 1, ny - 1, nz - 1), -1, dtype=np.int32)
    cell_to_vert[active] = np.arange(n_active, dtype=np.int32)

    # Surface-nets vertex position: inverse-distance weighted average of corners (fast & smooth)
    step = (bmax - bmin) / np.array([nx - 1, ny - 1, nz - 1], dtype=np.float32)
    ai, aj, ak = active_coords[:, 0], active_coords[:, 1], active_coords[:, 2]
    c_vals = corners[ai, aj, ak]  # (n_active, 8)
    w = 1.0 / (np.abs(c_vals) + 1e-4)
    w_sum = np.sum(w, axis=1, keepdims=True)
    corner_offsets = np.array(
        [[0, 0, 0], [1, 0, 0], [0, 1, 0], [1, 1, 0], [0, 0, 1], [1, 0, 1], [0, 1, 1], [1, 1, 1]],
        dtype=np.float32,
    )
    local_pos = (w @ corner_offsets) / w_sum  # (n_active, 3) in [0, 1]^3
    verts = bmin + (active_coords.astype(np.float32) + local_pos) * step

    # Emit 2 triangles for each interior sign-changing grid edge along X, Y, Z
    tris_list = []

    def _emit_axis_quads(axis: int) -> None:
        if axis == 0:
            v0 = field[:-1, 1:-1, 1:-1]
            v1 = field[1:, 1:-1, 1:-1]
            mask = (v0 <= 0.0) != (v1 <= 0.0)
            ii, jj, kk = np.nonzero(mask)
            if ii.size == 0:
                return
            q0 = cell_to_vert[ii, jj, kk]
            q1 = cell_to_vert[ii, jj + 1, kk]
            q2 = cell_to_vert[ii, jj + 1, kk + 1]
            q3 = cell_to_vert[ii, jj, kk + 1]
            flip = v0[ii, jj, kk] > 0.0
        elif axis == 1:
            v0 = field[1:-1, :-1, 1:-1]
            v1 = field[1:-1, 1:, 1:-1]
            mask = (v0 <= 0.0) != (v1 <= 0.0)
            ii, jj, kk = np.nonzero(mask)
            if ii.size == 0:
                return
            q0 = cell_to_vert[ii, jj, kk]
            q1 = cell_to_vert[ii, jj, kk + 1]
            q2 = cell_to_vert[ii + 1, jj, kk + 1]
            q3 = cell_to_vert[ii + 1, jj, kk]
            flip = v0[ii, jj, kk] > 0.0
        else:
            v0 = field[1:-1, 1:-1, :-1]
            v1 = field[1:-1, 1:-1, 1:]
            mask = (v0 <= 0.0) != (v1 <= 0.0)
            ii, jj, kk = np.nonzero(mask)
            if ii.size == 0:
                return
            q0 = cell_to_vert[ii, jj, kk]
            q1 = cell_to_vert[ii + 1, jj, kk]
            q2 = cell_to_vert[ii + 1, jj + 1, kk]
            q3 = cell_to_vert[ii, jj + 1, kk]
            flip = v0[ii, jj, kk] > 0.0

        valid = (q0 >= 0) & (q1 >= 0) & (q2 >= 0) & (q3 >= 0)
        q0, q1, q2, q3, flip = q0[valid], q1[valid], q2[valid], q3[valid], flip[valid]
        if q0.size == 0:
            return
        t1 = np.where(flip[:, None], np.stack((q0, q2, q1), axis=1), np.stack((q0, q1, q2), axis=1))
        t2 = np.where(flip[:, None], np.stack((q0, q3, q2), axis=1), np.stack((q0, q2, q3), axis=1))
        tris_list.append(t1.astype(np.uint32))
        tris_list.append(t2.astype(np.uint32))

    _emit_axis_quads(0)
    _emit_axis_quads(1)
    _emit_axis_quads(2)

    indices = np.concatenate(tris_list, axis=0) if tris_list else np.zeros((0, 3), dtype=np.uint32)

    # Central-difference SDF gradient normals at extracted vertices
    eps = float(np.min(step)) * 0.25
    dx = evaluate_sdf(node, verts + np.array([eps, 0, 0], dtype=np.float32)) - evaluate_sdf(node, verts - np.array([eps, 0, 0], dtype=np.float32))
    dy = evaluate_sdf(node, verts + np.array([0, eps, 0], dtype=np.float32)) - evaluate_sdf(node, verts - np.array([0, eps, 0], dtype=np.float32))
    dz = evaluate_sdf(node, verts + np.array([0, 0, eps], dtype=np.float32)) - evaluate_sdf(node, verts - np.array([0, 0, eps], dtype=np.float32))
    grad = np.stack((dx, dy, dz), axis=-1)
    gnorm = np.linalg.norm(grad, axis=-1, keepdims=True)
    normals = np.where(gnorm > 1e-8, grad / np.where(gnorm > 1e-8, gnorm, 1.0), np.array([0.0, 0.0, 1.0], dtype=np.float32))

    return SdfPreviewMesh(verts.astype(np.float32), indices, normals.astype(np.float32), n_active, (nx, ny, nz))
