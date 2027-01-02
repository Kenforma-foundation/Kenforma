"""Vectorized NumPy Ray-AABB slab screening & Möller-Trumbore mesh picking.

Pre-packs contiguous ``(N, 3)`` ``float64`` AABB arrays once per mesh set so
hover/click picking over 190+ OCC meshes runs in one vectorized NumPy slab
pass with front-to-back early-out triangle intersection (zero Python loops
over all meshes on mouse move).

Zero eager OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np


def ray_aabb_slab_screen(
    ray_origin: np.ndarray,
    ray_dir: np.ndarray,
    mins: np.ndarray,
    maxs: np.ndarray,
    *,
    t_min: float = 0.0,
    t_max: float = float('inf'),
) -> tuple[np.ndarray, np.ndarray]:
    """Vectorized slab-test of one ray against ``N`` AABBs.

    Returns ``(hit_indices, t_enter)`` sorted ascending by ``t_enter`` so
    callers can test candidate meshes front-to-back with early-out.
    """
    n = int(mins.shape[0])
    if n == 0:
        return np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float64)

    orig = np.asarray(ray_origin, dtype=np.float64).reshape(3)
    d = np.asarray(ray_dir, dtype=np.float64).reshape(3)
    with np.errstate(divide='ignore', invalid='ignore'):
        inv_d = np.where(np.abs(d) > 1e-15, 1.0 / d, np.where(d >= 0.0, np.inf, -np.inf))
        t0 = (mins - orig) * inv_d
        t1 = (maxs - orig) * inv_d

    # Handle exact 0 * inf = NaN when ray origin lies on a slab plane with d_k == 0.
    parallel = np.abs(d) <= 1e-15
    if np.any(parallel):
        inside_par = (orig[parallel] >= mins[:, parallel]) & (orig[parallel] <= maxs[:, parallel])
        t0[:, parallel] = np.where(inside_par, -np.inf, np.inf)
        t1[:, parallel] = np.where(inside_par, np.inf, -np.inf)

    t_lo = np.minimum(t0, t1)
    t_hi = np.maximum(t0, t1)
    enter = np.maximum(np.max(t_lo, axis=1), float(t_min))
    exit_ = np.minimum(np.min(t_hi, axis=1), float(t_max))

    mask = exit_ >= enter
    if not np.any(mask):
        return np.empty(0, dtype=np.int32), np.empty(0, dtype=np.float64)

    hit_idx = np.nonzero(mask)[0].astype(np.int32)
    hit_t = enter[hit_idx]
    order = np.argsort(hit_t, kind='mergesort')
    return hit_idx[order], hit_t[order]


def _ray_triangles_nearest(
    ray_origin: np.ndarray,
    ray_dir: np.ndarray,
    verts: np.ndarray,
    indices: np.ndarray,
    t_best: float,
) -> float | None:
    """Vectorized Möller-Trumbore ray-triangle intersection for one mesh."""
    if indices.size == 0 or verts.size == 0:
        return None
    tris = indices.reshape(-1, 3)
    v0 = verts[tris[:, 0]]
    v1 = verts[tris[:, 1]]
    v2 = verts[tris[:, 2]]
    e1 = v1 - v0
    e2 = v2 - v0
    h = np.cross(ray_dir, e2)
    a = np.einsum('ij,ij->i', e1, h)
    valid = np.abs(a) > 1e-12
    if not np.any(valid):
        return None
    f = np.zeros_like(a)
    f[valid] = 1.0 / a[valid]
    s = ray_origin - v0
    u = f * np.einsum('ij,ij->i', s, h)
    valid &= (u >= 0.0) & (u <= 1.0)
    if not np.any(valid):
        return None
    q = np.cross(s[valid], e1[valid])
    v = f[valid] * np.dot(q, ray_dir)
    ok2 = (v >= 0.0) & (u[valid] + v <= 1.0)
    if not np.any(ok2):
        return None
    t = f[valid][ok2] * np.einsum('ij,ij->i', e2[valid][ok2], q[ok2])
    hits = t[(t >= 0.0) & (t < t_best)]
    if hits.size == 0:
        return None
    return float(np.min(hits))


@dataclass
class MeshPickIndex:
    """Pre-packed AABB & mesh reference table for fast viewport picking."""

    mins: np.ndarray   # (N, 3) float64
    maxs: np.ndarray   # (N, 3) float64
    meshes: tuple[Any, ...]

    @property
    def n_meshes(self) -> int:
        return int(self.mins.shape[0])

    def screen_ray(
        self,
        ray_origin: np.ndarray,
        ray_dir: np.ndarray,
        *,
        t_min: float = 0.0,
        t_max: float = float('inf'),
    ) -> tuple[np.ndarray, np.ndarray]:
        """Return ``(mesh_indices, t_enter)`` sorted by ascending entry distance."""
        return ray_aabb_slab_screen(
            ray_origin, ray_dir, self.mins, self.maxs, t_min=t_min, t_max=t_max,
        )

    def pick_ray(
        self,
        ray_origin: np.ndarray,
        ray_dir: np.ndarray,
        *,
        t_min: float = 0.0,
        t_max: float = float('inf'),
    ) -> tuple[int, float] | None:
        """Find nearest ``(mesh_index, t_hit)`` via vectorized AABB + early-out triangles."""
        cand_idx, cand_t = self.screen_ray(ray_origin, ray_dir, t_min=t_min, t_max=t_max)
        if cand_idx.size == 0:
            return None
        orig = np.asarray(ray_origin, dtype=np.float64).reshape(3)
        d = np.asarray(ray_dir, dtype=np.float64).reshape(3)
        best_t = float(t_max)
        best_idx = -1
        for k in range(int(cand_idx.size)):
            if float(cand_t[k]) >= best_t:
                break
            mi = int(cand_idx[k])
            mesh = self.meshes[mi]
            verts = np.asarray(getattr(mesh, 'positions', ()), dtype=np.float64).reshape(-1, 3)
            inds = np.asarray(getattr(mesh, 'indices', ()), dtype=np.int32).reshape(-1)
            hit_t = _ray_triangles_nearest(orig, d, verts, inds, best_t)
            if hit_t is not None and hit_t >= float(t_min) and hit_t < best_t:
                best_t = hit_t
                best_idx = mi
        if best_idx < 0:
            return None
        return best_idx, best_t


def build_mesh_pick_index(meshes: Sequence[Any]) -> MeshPickIndex:
    """Build a contiguous ``MeshPickIndex`` from an ``ImportedMeshSet`` or mesh sequence."""
    mesh_list = tuple(meshes) if meshes is not None else ()
    if not mesh_list:
        empty = np.empty((0, 3), dtype=np.float64)
        return MeshPickIndex(mins=empty, maxs=empty, meshes=())
    mins_out = np.empty((len(mesh_list), 3), dtype=np.float64)
    maxs_out = np.empty((len(mesh_list), 3), dtype=np.float64)
    for i, m in enumerate(mesh_list):
        pos = np.asarray(getattr(m, 'positions', ()), dtype=np.float64).reshape(-1, 3)
        if pos.shape[0] == 0:
            mins_out[i] = np.inf
            maxs_out[i] = -np.inf
        else:
            mins_out[i] = np.min(pos, axis=0)
            maxs_out[i] = np.max(pos, axis=0)
    return MeshPickIndex(mins=mins_out, maxs=maxs_out, meshes=mesh_list)


def pick_instanced_mesh_triangle(
    ray_origin: np.ndarray,
    ray_dir: np.ndarray,
    vertices: np.ndarray,
    indices: np.ndarray,
    instance_transforms: np.ndarray,
    *,
    bvh: Any | None = None,
    t_min: float = 0.0,
    t_max: float = float('inf'),
) -> Any:
    """Pick the closest triangle & nearest vertex across ``M`` instances of a mesh.

    Accepts ``instance_transforms`` as ``(M, 4, 4)`` world-space rigid/affine
    transforms (computes inverse transforms internally) and delegates to the
    C++20/OpenMP flat SAH Triangle-BVH (with exact NumPy fallback).
    Pass a pre-built ``TriangleBVH`` via ``bvh=`` to amortize build cost across
    mouse moves.
    """
    from kenforma._native.raycast_bridge import TriangleBVH

    mats = np.asarray(instance_transforms, dtype=np.float64).reshape(-1, 4, 4)
    if mats.shape[0] == 0:
        return TriangleBVH(np.empty((0, 3), dtype=np.float64), np.empty((0, 3), dtype=np.int32)).raycast_instances(
            ray_origin, ray_dir, mats, t_min=t_min, t_max=t_max,
        )
    inv_mats = np.linalg.inv(mats)
    if bvh is not None:
        return bvh.raycast_instances(ray_origin, ray_dir, inv_mats, t_min=t_min, t_max=t_max)
    with TriangleBVH(vertices, indices) as local_bvh:
        return local_bvh.raycast_instances(ray_origin, ray_dir, inv_mats, t_min=t_min, t_max=t_max)


__all__ = [
    'MeshPickIndex',
    'build_mesh_pick_index',
    'pick_instanced_mesh_triangle',
    'ray_aabb_slab_screen',
]
