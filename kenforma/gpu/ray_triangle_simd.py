"""Vectorized Möller-Trumbore Batch Ray-Triangle Intersection (Zero Python Loops).

Pure-NumPy SIMD-friendly ray-triangle intersection kernels:
- Single ray vs M triangles (`intersect_ray_triangles`) returning closest hit
  with barycentric ``(u, v)``, hit distance ``t``, and world hit point.
- Batched K rays vs M triangles (`intersect_rays_triangles_batch`) via 3D
  NumPy broadcasting with optional backface culling and ``t_max`` clipping.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class RayTriangleHit:
    hit: bool
    triangle_index: int
    t: float
    u: float
    v: float
    hit_point: Tuple[float, float, float]
    total_hits: int


@dataclass(frozen=True)
class BatchRayTriangleResult:
    hit_mask: np.ndarray        # (K,) bool
    triangle_indices: np.ndarray  # (K,) int32 (-1 if miss)
    t_values: np.ndarray        # (K,) float32 (inf if miss)
    bary_uv: np.ndarray         # (K, 2) float32


def triangles_from_indexed_mesh(
    vertices: np.ndarray,
    indices: np.ndarray,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Gather SoA triangle corner arrays ``(v0, v1, v2)`` each of shape ``(M, 3)``."""
    v = np.asarray(vertices, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.int32)
    if v.ndim != 2 or v.shape[1] != 3:
        raise ValueError(f"vertices must have shape (V, 3), got {v.shape}")
    if idx.ndim != 2 or idx.shape[1] != 3:
        raise ValueError(f"indices must have shape (M, 3), got {idx.shape}")
    return v[idx[:, 0]], v[idx[:, 1]], v[idx[:, 2]]


def intersect_ray_triangles(
    ray_origin: Sequence[float],
    ray_dir: Sequence[float],
    v0: np.ndarray,
    v1: np.ndarray,
    v2: np.ndarray,
    *,
    backface_cull: bool = False,
    t_min: float = 1e-6,
    t_max: float = 1e9,
    eps: float = 1e-7,
) -> RayTriangleHit:
    """Vectorized Möller-Trumbore intersection of 1 ray against M triangles."""
    orig = np.asarray(ray_origin, dtype=np.float32).reshape(1, 3)
    d = np.asarray(ray_dir, dtype=np.float32)
    dn = float(np.linalg.norm(d))
    if dn <= 1e-12:
        raise ValueError("ray_dir must be non-zero")
    d = (d / dn).reshape(1, 3)

    a = np.asarray(v0, dtype=np.float32)
    b = np.asarray(v1, dtype=np.float32)
    c = np.asarray(v2, dtype=np.float32)
    if a.shape[0] == 0:
        return RayTriangleHit(False, -1, float("inf"), 0.0, 0.0, (0.0, 0.0, 0.0), 0)

    e1 = b - a
    e2 = c - a
    pvec = np.cross(d, e2)
    det = np.sum(e1 * pvec, axis=1)

    valid = (det > eps) if backface_cull else (np.abs(det) > eps)
    safe_det = np.where(valid, det, 1.0)
    inv_det = 1.0 / safe_det

    tvec = orig - a
    u = np.sum(tvec * pvec, axis=1) * inv_det
    valid = valid & (u >= 0.0) & (u <= 1.0)

    qvec = np.cross(tvec, e1)
    v = np.sum(d * qvec, axis=1) * inv_det
    valid = valid & (v >= 0.0) & ((u + v) <= 1.0)

    t = np.sum(e2 * qvec, axis=1) * inv_det
    valid = valid & (t >= t_min) & (t <= t_max)

    hit_ids = np.flatnonzero(valid)
    if hit_ids.size == 0:
        return RayTriangleHit(False, -1, float("inf"), 0.0, 0.0, (0.0, 0.0, 0.0), 0)

    best_local = int(np.argmin(t[hit_ids]))
    best_idx = int(hit_ids[best_local])
    best_t = float(t[best_idx])
    hp = (orig[0] + d[0] * best_t).astype(np.float64)
    return RayTriangleHit(
        hit=True,
        triangle_index=best_idx,
        t=best_t,
        u=float(u[best_idx]),
        v=float(v[best_idx]),
        hit_point=(float(hp[0]), float(hp[1]), float(hp[2])),
        total_hits=int(hit_ids.size),
    )


def intersect_rays_triangles_batch(
    origins: np.ndarray,
    dirs: np.ndarray,
    v0: np.ndarray,
    v1: np.ndarray,
    v2: np.ndarray,
    *,
    backface_cull: bool = False,
    t_min: float = 1e-6,
    t_max: float = 1e9,
    eps: float = 1e-7,
) -> BatchRayTriangleResult:
    """Vectorized K-rays vs M-triangles Möller-Trumbore intersection (zero loops)."""
    orig = np.asarray(origins, dtype=np.float32)
    d = np.asarray(dirs, dtype=np.float32)
    if orig.ndim != 2 or orig.shape[1] != 3 or d.shape != orig.shape:
        raise ValueError("origins and dirs must both have shape (K, 3)")
    k = int(orig.shape[0])
    a = np.asarray(v0, dtype=np.float32)
    m = int(a.shape[0])
    if k == 0 or m == 0:
        return BatchRayTriangleResult(
            np.zeros((k,), dtype=bool),
            np.full((k,), -1, dtype=np.int32),
            np.full((k,), np.inf, dtype=np.float32),
            np.zeros((k, 2), dtype=np.float32),
        )

    dn = np.linalg.norm(d, axis=1, keepdims=True)
    if np.any(dn <= 1e-12):
        raise ValueError("All ray directions must be non-zero")
    d_unit = d / dn

    e1 = np.asarray(v1, dtype=np.float32) - a  # (M, 3)
    e2 = np.asarray(v2, dtype=np.float32) - a  # (M, 3)

    # Broadcast (K, 1, 3) x (1, M, 3) -> (K, M, 3)
    d3 = d_unit[:, None, :]
    e1_3 = e1[None, :, :]
    e2_3 = e2[None, :, :]

    pvec = np.cross(d3, e2_3)
    det = np.sum(e1_3 * pvec, axis=2)  # (K, M)
    valid = (det > eps) if backface_cull else (np.abs(det) > eps)
    inv_det = 1.0 / np.where(valid, det, 1.0)

    tvec = orig[:, None, :] - a[None, :, :]
    u = np.sum(tvec * pvec, axis=2) * inv_det
    valid = valid & (u >= 0.0) & (u <= 1.0)

    qvec = np.cross(tvec, e1_3)
    v = np.sum(d3 * qvec, axis=2) * inv_det
    valid = valid & (v >= 0.0) & ((u + v) <= 1.0)

    t = np.sum(e2_3 * qvec, axis=2) * inv_det
    valid = valid & (t >= t_min) & (t <= t_max)

    masked_t = np.where(valid, t, np.inf)
    best_m = np.argmin(masked_t, axis=1).astype(np.int32)
    row_ids = np.arange(k, dtype=np.int32)
    best_t = masked_t[row_ids, best_m].astype(np.float32)
    hit_mask = np.isfinite(best_t)
    tri_ids = np.where(hit_mask, best_m, -1).astype(np.int32)
    uv = np.zeros((k, 2), dtype=np.float32)
    if np.any(hit_mask):
        uv[hit_mask, 0] = u[row_ids[hit_mask], best_m[hit_mask]]
        uv[hit_mask, 1] = v[row_ids[hit_mask], best_m[hit_mask]]

    return BatchRayTriangleResult(hit_mask, tri_ids, best_t, uv)
