"""64-Triangle Meshlet Decomposition, Normal-Cone Backface Culling & LOD DAG Selection.

Pure-Python + NumPy Nanite-style GPU cluster pipeline:
- Spatially sorted 64-triangle meshlet decomposition (Morton-order centroid
  bucketing for tight bounding spheres & narrow normal cones).
- Per-meshlet bounding-sphere + normal-cone computation (`axis`, `cutoff = sin(half_angle)`).
- Vectorized frustum + normal-cone backface culling across all meshlets.
- Multi-level LOD DAG cluster selection by screen-space error threshold.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Optional, Sequence
import numpy as np


@dataclass(frozen=True)
class MeshletClusterSet:
    triangle_order: np.ndarray    # (T,) int32 triangle indices grouped by meshlet
    meshlet_offsets: np.ndarray   # (M + 1,) int32 start/end into triangle_order
    centers: np.ndarray           # (M, 3) float32 bounding-sphere centers
    radii: np.ndarray             # (M,) float32 bounding-sphere radii
    cone_axes: np.ndarray         # (M, 3) float32 unit normal-cone axes
    cone_cutoffs: np.ndarray      # (M,) float32 sin(half_angle) or 1.0 if un-cullable
    lod_levels: np.ndarray        # (M,) int32 LOD tier per cluster
    cluster_errors: np.ndarray    # (M,) float32 geometric error in mm
    parent_errors: np.ndarray     # (M,) float32 parent cluster error (inf for root)

    @property
    def meshlet_count(self) -> int:
        return int(self.centers.shape[0])


@dataclass(frozen=True)
class ClusterCullResult:
    visible_meshlet_ids: np.ndarray  # (K,) int32
    total_meshlets: int
    culled_lod: int
    culled_frustum: int
    culled_normal_cone: int
    visible_triangles: int


def _morton3d_keys(points: np.ndarray) -> np.ndarray:
    """Compute 30-bit Morton Z-order keys for 3D points."""
    p = np.asarray(points, dtype=np.float64)
    lo = p.min(axis=0)
    span = np.maximum(p.max(axis=0) - lo, 1e-9)
    norm = np.clip(((p - lo) / span) * 1023.0, 0.0, 1023.0).astype(np.uint32)

    def _split3(v: np.ndarray) -> np.ndarray:
        x = v & np.uint32(0x3FF)
        x = (x | (x << np.uint32(16))) & np.uint32(0x030000FF)
        x = (x | (x << np.uint32(8))) & np.uint32(0x0300F00F)
        x = (x | (x << np.uint32(4))) & np.uint32(0x030C30C3)
        x = (x | (x << np.uint32(2))) & np.uint32(0x09249249)
        return x

    return (_split3(norm[:, 0]) << np.uint32(2)) | (_split3(norm[:, 1]) << np.uint32(1)) | _split3(norm[:, 2])


def decompose_meshlets(
    vertices: np.ndarray,
    indices: np.ndarray,
    *,
    max_tris_per_meshlet: int = 64,
    lod_level: int = 0,
    cluster_error_mm: float = 0.05,
    parent_error_mm: float = float("inf"),
) -> MeshletClusterSet:
    """Decompose an indexed triangle mesh into spatially coherent <=64-tri meshlets."""
    if max_tris_per_meshlet < 1:
        raise ValueError("max_tris_per_meshlet must be >= 1")
    v = np.asarray(vertices, dtype=np.float32)
    idx = np.asarray(indices, dtype=np.int32)
    if v.ndim != 2 or v.shape[1] != 3:
        raise ValueError(f"vertices must have shape (V, 3), got {v.shape}")
    if idx.ndim != 2 or idx.shape[1] != 3:
        raise ValueError(f"indices must have shape (T, 3), got {idx.shape}")

    n_tris = int(idx.shape[0])
    if n_tris == 0:
        z3 = np.zeros((0, 3), dtype=np.float32)
        z1 = np.zeros((0,), dtype=np.float32)
        zi = np.zeros((0,), dtype=np.int32)
        return MeshletClusterSet(zi, np.zeros((1,), dtype=np.int32), z3, z1, z3, z1, zi, z1, z1)

    v0 = v[idx[:, 0]]
    v1 = v[idx[:, 1]]
    v2 = v[idx[:, 2]]
    centroids = (v0 + v1 + v2) / 3.0

    # Compute unit face normals
    raw_n = np.cross(v1 - v0, v2 - v0)
    n_len = np.linalg.norm(raw_n, axis=1, keepdims=True)
    safe_l = np.where(n_len > 1e-12, n_len, 1.0)
    tri_normals = np.where(n_len > 1e-12, raw_n / safe_l, np.array([0.0, 0.0, 1.0], dtype=np.float32))

    # Sort triangles by 3D Morton code for tight spatial clustering
    keys = _morton3d_keys(centroids)
    order = np.argsort(keys, kind="stable").astype(np.int32)

    n_meshlets = (n_tris + max_tris_per_meshlet - 1) // max_tris_per_meshlet
    offsets = np.zeros((n_meshlets + 1,), dtype=np.int32)
    centers = np.zeros((n_meshlets, 3), dtype=np.float32)
    radii = np.zeros((n_meshlets,), dtype=np.float32)
    cone_axes = np.zeros((n_meshlets, 3), dtype=np.float32)
    cone_cutoffs = np.ones((n_meshlets,), dtype=np.float32)

    for m in range(n_meshlets):
        s = m * max_tris_per_meshlet
        e = min(s + max_tris_per_meshlet, n_tris)
        offsets[m + 1] = e
        t_ids = order[s:e]
        tri_pts = v[idx[t_ids]].reshape(-1, 3)
        c = 0.5 * (tri_pts.min(axis=0) + tri_pts.max(axis=0))
        r = float(np.max(np.linalg.norm(tri_pts - c, axis=1)))
        centers[m] = c
        radii[m] = r

        # Normal cone: average unit normal & max half-angle
        ns = tri_normals[t_ids]
        avg = ns.mean(axis=0)
        avg_norm = float(np.linalg.norm(avg))
        if avg_norm <= 1e-6:
            cone_axes[m] = np.array([0.0, 0.0, 1.0], dtype=np.float32)
            cone_cutoffs[m] = 1.0  # spans > hemisphere, never cone-culled
        else:
            axis = avg / avg_norm
            cone_axes[m] = axis
            min_dot = float(np.min(ns @ axis))
            if min_dot <= 0.0:
                cone_cutoffs[m] = 1.0
            else:
                # cutoff = cos(pi/2 - alpha) = sin(alpha) = sqrt(1 - min_dot^2)
                cone_cutoffs[m] = float(math.sqrt(max(0.0, 1.0 - min_dot * min_dot)))

    lods = np.full((n_meshlets,), int(lod_level), dtype=np.int32)
    errs = np.full((n_meshlets,), float(cluster_error_mm), dtype=np.float32)
    p_errs = np.full((n_meshlets,), float(parent_error_mm), dtype=np.float32)
    return MeshletClusterSet(order, offsets, centers, radii, cone_axes, cone_cutoffs, lods, errs, p_errs)


def build_lod_dag_clusters(levels: Sequence[MeshletClusterSet]) -> MeshletClusterSet:
    """Merge multi-level MeshletClusterSets into a unified LOD DAG cluster array."""
    if not levels:
        raise ValueError("levels must be non-empty")
    if len(levels) == 1:
        return levels[0]

    tri_ord = np.concatenate([lv.triangle_order for lv in levels], axis=0)
    # Build cumulative offsets across concatenated triangle_order
    off_list: List[np.ndarray] = [np.array([0], dtype=np.int32)]
    base = 0
    for lv in levels:
        off_list.append(lv.meshlet_offsets[1:] + base)
        base += int(lv.triangle_order.size)

    return MeshletClusterSet(
        triangle_order=tri_ord,
        meshlet_offsets=np.concatenate(off_list, axis=0),
        centers=np.concatenate([lv.centers for lv in levels], axis=0),
        radii=np.concatenate([lv.radii for lv in levels], axis=0),
        cone_axes=np.concatenate([lv.cone_axes for lv in levels], axis=0),
        cone_cutoffs=np.concatenate([lv.cone_cutoffs for lv in levels], axis=0),
        lod_levels=np.concatenate([lv.lod_levels for lv in levels], axis=0),
        cluster_errors=np.concatenate([lv.cluster_errors for lv in levels], axis=0),
        parent_errors=np.concatenate([lv.parent_errors for lv in levels], axis=0),
    )


def cull_meshlet_clusters(
    clusters: MeshletClusterSet,
    camera_pos: Sequence[float],
    *,
    frustum_planes: Optional[np.ndarray] = None,
    viewport_height_px: int = 1080,
    fov_y_deg: float = 45.0,
    max_sse_px: float = 1.5,
) -> ClusterCullResult:
    """Select LOD DAG cut + frustum cull + normal-cone backface cull meshlets."""
    m = clusters.meshlet_count
    if m == 0:
        return ClusterCullResult(np.zeros((0,), dtype=np.int32), 0, 0, 0, 0, 0)

    cam = np.asarray(camera_pos, dtype=np.float32).reshape(1, 3)
    to_cluster = clusters.centers - cam
    dists = np.linalg.norm(to_cluster, axis=1)
    eff_dist = np.maximum(dists - clusters.radii, 1e-3)
    proj_scale = float(viewport_height_px) / (2.0 * math.tan(math.radians(fov_y_deg) * 0.5))

    # 1. LOD DAG cut: cluster error <= threshold AND parent error > threshold
    self_sse = (clusters.cluster_errors * proj_scale) / eff_dist
    parent_sse = np.where(np.isinf(clusters.parent_errors), np.inf, (clusters.parent_errors * proj_scale) / eff_dist)
    lod_mask = (self_sse <= max_sse_px) & (parent_sse > max_sse_px)
    culled_lod = int(m - np.count_nonzero(lod_mask))

    # 2. Frustum culling (optional 6x4 inward planes)
    if frustum_planes is not None:
        p = np.asarray(frustum_planes, dtype=np.float32)
        if p.shape != (6, 4):
            raise ValueError(f"frustum_planes must have shape (6, 4), got {p.shape}")
        pdist = clusters.centers @ p[:, :3].T + p[:, 3]
        frustum_mask = lod_mask & np.all(pdist >= -clusters.radii[:, None], axis=1)
    else:
        frustum_mask = lod_mask
    culled_frustum = int(np.count_nonzero(lod_mask) - np.count_nonzero(frustum_mask))

    # 3. Normal-cone backface culling: cull if dot(view_dir, cone_axis) >= cutoff
    #    where view_dir = (center - cam) / dist and camera is outside sphere
    safe_d = np.where(dists > 1e-6, dists, 1.0)
    view_dir = to_cluster / safe_d[:, None]
    dot_vc = np.sum(view_dir * clusters.cone_axes, axis=1)
    # Conservative radius-compensated backface check when camera outside bounding sphere
    outside_sphere = dists > clusters.radii
    backfacing = outside_sphere & (clusters.cone_cutoffs < 0.999) & (dot_vc >= (clusters.cone_cutoffs + clusters.radii / safe_d))
    vis_mask = frustum_mask & (~backfacing)
    culled_cone = int(np.count_nonzero(frustum_mask) - np.count_nonzero(vis_mask))

    vis_ids = np.flatnonzero(vis_mask).astype(np.int32)
    tri_counts = clusters.meshlet_offsets[vis_ids + 1] - clusters.meshlet_offsets[vis_ids]
    vis_tris = int(tri_counts.sum()) if vis_ids.size > 0 else 0

    return ClusterCullResult(vis_ids, m, culled_lod, culled_frustum, culled_cone, vis_tris)
