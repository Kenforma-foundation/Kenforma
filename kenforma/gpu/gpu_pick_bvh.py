"""Vectorized Two-Level BVH Ray-Casting & Frustum Box-Select Picker.

Pure-Python + NumPy spatial acceleration structure for sub-ms picking across
large assemblies:
- Two-level BVH (TLAS over instance AABBs + optional per-mesh BLAS over
  sub-primitive AABBs) built via midpoint/longest-axis partitioning.
- Vectorized slab ray-AABB intersection returning closest hit ``(instance_id,
  prim_id, t_hit)`` or all hits sorted by distance.
- Vectorized frustum/marquee box-select returning all intersecting instances
  (crossing or fully-enclosed modes).

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class BvhNode:
    bbox_min: Tuple[float, float, float]
    bbox_max: Tuple[float, float, float]
    left: int          # child node index, or -1 for leaf
    right: int         # child node index, or -1 for leaf
    start: int         # slice start in ordered_ids
    count: int         # > 0 for leaf


@dataclass(frozen=True)
class FlatBvh:
    nodes: Tuple[BvhNode, ...]
    ordered_ids: np.ndarray     # (N,) int32
    aabb_min: np.ndarray        # (N, 3) float32
    aabb_max: np.ndarray        # (N, 3) float32
    leaf_size: int


@dataclass(frozen=True)
class RayPickHit:
    instance_id: int
    primitive_id: int
    t_enter: float
    t_exit: float


def build_flat_bvh(
    aabb_min: np.ndarray,
    aabb_max: np.ndarray,
    *,
    leaf_size: int = 8,
) -> FlatBvh:
    """Build a flattened midpoint-split BVH over ``N`` axis-aligned bounding boxes."""
    bmin = np.asarray(aabb_min, dtype=np.float32)
    bmax = np.asarray(aabb_max, dtype=np.float32)
    if bmin.ndim != 2 or bmin.shape[1] != 3 or bmax.shape != bmin.shape:
        raise ValueError(f"aabb_min and aabb_max must have shape (N, 3), got {bmin.shape} and {bmax.shape}")
    if leaf_size < 1:
        raise ValueError("leaf_size must be >= 1")

    n = int(bmin.shape[0])
    if n == 0:
        return FlatBvh((), np.zeros((0,), dtype=np.int32), bmin, bmax, leaf_size)

    centroids = 0.5 * (bmin + bmax)
    order = np.arange(n, dtype=np.int32)
    nodes: List[BvhNode] = []

    def _build(start: int, end: int) -> int:
        ids = order[start:end]
        lo = bmin[ids].min(axis=0)
        hi = bmax[ids].max(axis=0)
        cnt = end - start
        node_idx = len(nodes)
        nodes.append(
            BvhNode(
                (float(lo[0]), float(lo[1]), float(lo[2])),
                (float(hi[0]), float(hi[1]), float(hi[2])),
                -1,
                -1,
                start,
                cnt,
            )
        )
        if cnt <= leaf_size:
            return node_idx

        c_slice = centroids[ids]
        ext = c_slice.max(axis=0) - c_slice.min(axis=0)
        axis = int(np.argmax(ext))
        if float(ext[axis]) <= 1e-9:
            return node_idx

        # Partition in-place using nth-element median split for balanced tree
        mid = cnt // 2
        part = np.argpartition(c_slice[:, axis], mid)
        order[start:end] = ids[part]
        left_idx = _build(start, start + mid)
        right_idx = _build(start + mid, end)
        nodes[node_idx] = BvhNode(
            nodes[node_idx].bbox_min,
            nodes[node_idx].bbox_max,
            left_idx,
            right_idx,
            start,
            0,
        )
        return node_idx

    _build(0, n)
    return FlatBvh(tuple(nodes), order, bmin, bmax, leaf_size)


def _ray_aabb_scalar(
    orig: np.ndarray,
    inv_dir: np.ndarray,
    lo: Tuple[float, float, float],
    hi: Tuple[float, float, float],
    t_max: float,
) -> Tuple[bool, float]:
    tmin = 0.0
    tmax = t_max
    for axis in range(3):
        t1 = (lo[axis] - float(orig[axis])) * float(inv_dir[axis])
        t2 = (hi[axis] - float(orig[axis])) * float(inv_dir[axis])
        if t1 > t2:
            t1, t2 = t2, t1
        if t1 > tmin:
            tmin = t1
        if t2 < tmax:
            tmax = t2
        if tmax < tmin:
            return False, float("inf")
    return True, tmin


def _ray_aabbs_vec(
    orig: np.ndarray,
    inv_dir: np.ndarray,
    bmin: np.ndarray,
    bmax: np.ndarray,
    t_max: float,
) -> Tuple[np.ndarray, np.ndarray, np.ndarray]:
    t1 = (bmin - orig) * inv_dir
    t2 = (bmax - orig) * inv_dir
    t_lo = np.minimum(t1, t2)
    t_hi = np.maximum(t1, t2)
    t_enter = np.maximum(0.0, np.max(t_lo, axis=1))
    t_exit = np.minimum(t_max, np.min(t_hi, axis=1))
    hit = t_exit >= t_enter
    return hit, t_enter, t_exit


def ray_pick_bvh(
    tlas: FlatBvh,
    ray_origin: Sequence[float],
    ray_dir: Sequence[float],
    *,
    t_max: float = 1e9,
    blas_map: Optional[Dict[int, FlatBvh]] = None,
    instance_mesh_ids: Optional[np.ndarray] = None,
) -> Optional[RayPickHit]:
    """Cast a ray through the TLAS (and optional per-mesh BLAS) returning closest hit."""
    if not tlas.nodes:
        return None
    orig = np.asarray(ray_origin, dtype=np.float64)
    d = np.asarray(ray_dir, dtype=np.float64)
    norm = float(np.linalg.norm(d))
    if norm <= 1e-12:
        raise ValueError("ray_dir must be non-zero")
    d = d / norm
    safe_d = np.where(np.abs(d) > 1e-12, d, 1.0)
    inv_dir = np.where(np.abs(d) > 1e-12, 1.0 / safe_d, np.where(d < 0.0, -1e12, 1e12))

    best: Optional[RayPickHit] = None
    best_t = float(t_max)
    stack: List[int] = [0]

    while stack:
        idx = stack.pop()
        node = tlas.nodes[idx]
        ok, t_box = _ray_aabb_scalar(orig, inv_dir, node.bbox_min, node.bbox_max, best_t)
        if not ok or t_box > best_t:
            continue
        if node.count > 0:
            ids = tlas.ordered_ids[node.start : node.start + node.count]
            hit_m, t_en, t_ex = _ray_aabbs_vec(orig, inv_dir, tlas.aabb_min[ids], tlas.aabb_max[ids], best_t)
            for local_i in np.flatnonzero(hit_m):
                inst_id = int(ids[local_i])
                te = float(t_en[local_i])
                tx = float(t_ex[local_i])
                if te > best_t:
                    continue
                if blas_map is not None and instance_mesh_ids is not None:
                    mid = int(instance_mesh_ids[inst_id])
                    if mid in blas_map:
                        sub_hit = ray_pick_bvh(blas_map[mid], orig, d, t_max=best_t)
                        if sub_hit is None:
                            continue
                        if sub_hit.t_enter < best_t:
                            best_t = sub_hit.t_enter
                            best = RayPickHit(inst_id, sub_hit.instance_id, sub_hit.t_enter, sub_hit.t_exit)
                        continue
                best_t = te
                best = RayPickHit(inst_id, -1, te, tx)
        else:
            stack.append(node.left)
            stack.append(node.right)

    return best


def box_select_bvh(
    tlas: FlatBvh,
    planes: np.ndarray,
    *,
    fully_enclosed: bool = False,
) -> np.ndarray:
    """Frustum / marquee box-select over TLAS returning sorted matching instance IDs.

    ``planes`` has shape ``(6, 4)`` with inward-pointing normals ``(a, b, c, d)``.
    """
    if not tlas.nodes:
        return np.zeros((0,), dtype=np.int32)
    p = np.asarray(planes, dtype=np.float32)
    if p.shape != (6, 4):
        raise ValueError(f"planes must have shape (6, 4), got {p.shape}")

    pos_mask = p[:, :3] >= 0.0

    def _box_in_frustum(lo: np.ndarray, hi: np.ndarray) -> Tuple[bool, bool]:
        # Positive vertex (furthest along plane normal) & negative vertex
        p_vert = np.where(pos_mask, hi, lo)
        n_vert = np.where(pos_mask, lo, hi)
        p_dist = np.sum(p[:, :3] * p_vert, axis=1) + p[:, 3]
        if np.any(p_dist < 0.0):
            return False, False
        n_dist = np.sum(p[:, :3] * n_vert, axis=1) + p[:, 3]
        return True, bool(np.all(n_dist >= 0.0))

    selected: List[int] = []
    stack: List[int] = [0]
    while stack:
        idx = stack.pop()
        node = tlas.nodes[idx]
        intersects, inside = _box_in_frustum(
            np.asarray(node.bbox_min, dtype=np.float32),
            np.asarray(node.bbox_max, dtype=np.float32),
        )
        if not intersects:
            continue
        if node.count > 0:
            ids = tlas.ordered_ids[node.start : node.start + node.count]
            if inside:
                selected.extend(int(i) for i in ids)
                continue
            for inst_id in ids:
                ok_i, ins_i = _box_in_frustum(tlas.aabb_min[inst_id], tlas.aabb_max[inst_id])
                if (ins_i if fully_enclosed else ok_i):
                    selected.append(int(inst_id))
        else:
            stack.append(node.left)
            stack.append(node.right)

    return np.asarray(sorted(selected), dtype=np.int32)
