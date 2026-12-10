"""Vectorized Frustum + Hi-Z Occlusion Culler & MDI Command-Buffer Compactor.

Pure-NumPy GPU-culling reference & CPU-prepass engine supporting:
- Gribb-Hartmann 6-plane frustum extraction from 4x4 view-projection matrices.
- Vectorized bounding-sphere frustum culling across 1M+ instances.
- Hierarchical-Z (Hi-Z) max-depth mip pyramid construction & screen-space
  occlusion culling.
- Multi-Draw Indirect (MDI) DrawElementsIndirectCommand buffer compaction
  grouped by mesh_id.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import numpy as np


MDI_COMMAND_DTYPE = np.dtype(
    [
        ("count", np.uint32),
        ("instance_count", np.uint32),
        ("first_index", np.uint32),
        ("base_vertex", np.int32),
        ("base_instance", np.uint32),
    ]
)


@dataclass(frozen=True)
class MeshDrawTemplate:
    mesh_id: int
    index_count: int
    first_index: int = 0
    base_vertex: int = 0


@dataclass(frozen=True)
class HiZPyramid:
    levels: Tuple[np.ndarray, ...]
    base_width: int
    base_height: int


@dataclass(frozen=True)
class CullResult:
    visible_mask: np.ndarray
    visible_indices: np.ndarray
    total_instances: int
    frustum_survivors: int
    hiz_survivors: int
    culled_frustum: int
    culled_hiz: int
    mdi_commands: np.ndarray
    compacted_instance_ids: np.ndarray

    @property
    def cull_ratio(self) -> float:
        if self.total_instances == 0:
            return 0.0
        return 1.0 - (self.hiz_survivors / float(self.total_instances))


def extract_frustum_planes(view_proj: np.ndarray) -> np.ndarray:
    """Extract 6 normalized inward-facing frustum planes (6, 4) from 4x4 VP matrix.

    Assumes OpenGL/Vulkan clip-space convention with column-vector multiply ``VP @ p``.
    Each plane row ``(a, b, c, d)`` satisfies ``a*x + b*y + c*z + d >= 0`` inside.
    """
    m = np.asarray(view_proj, dtype=np.float64)
    if m.shape != (4, 4):
        raise ValueError(f"view_proj must have shape (4, 4), got {m.shape}")

    planes = np.stack(
        [
            m[3] + m[0],  # left
            m[3] - m[0],  # right
            m[3] + m[1],  # bottom
            m[3] - m[1],  # top
            m[3] + m[2],  # near
            m[3] - m[2],  # far
        ],
        axis=0,
    )
    norms = np.linalg.norm(planes[:, :3], axis=1, keepdims=True)
    norms = np.where(norms > 1e-12, norms, 1.0)
    return (planes / norms).astype(np.float32)


def build_hiz_pyramid(depth_buffer: np.ndarray) -> HiZPyramid:
    """Build a conservative max-depth Hi-Z pyramid from a 2D depth buffer ``(H, W)``.

    Depth convention: ``0.0`` = near plane, ``1.0`` = far plane. Each coarser mip
    takes the maximum depth of its 2x2 footprint (handling odd dimensions safely).
    """
    buf = np.asarray(depth_buffer, dtype=np.float32)
    if buf.ndim != 2 or buf.shape[0] < 1 or buf.shape[1] < 1:
        raise ValueError(f"depth_buffer must be non-empty 2D array, got shape {buf.shape}")

    levels: List[np.ndarray] = [buf]
    cur = buf
    while cur.shape[0] > 1 or cur.shape[1] > 1:
        h, w = cur.shape
        if h % 2 == 1 and h > 1:
            cur = np.concatenate([cur, cur[-1:, :]], axis=0)
            h += 1
        if w % 2 == 1 and w > 1:
            cur = np.concatenate([cur, cur[:, -1:]], axis=1)
            w += 1
        nh = max(1, h // 2)
        nw = max(1, w // 2)
        if h == 1:
            nxt = cur.reshape(1, nw, 2).max(axis=2)
        elif w == 1:
            nxt = cur.reshape(nh, 2, 1).max(axis=1)
        else:
            nxt = cur.reshape(nh, 2, nw, 2).max(axis=(1, 3))
        levels.append(nxt)
        cur = nxt
    return HiZPyramid(levels=tuple(levels), base_width=int(buf.shape[1]), base_height=int(buf.shape[0]))


def frustum_cull_spheres(
    centers: np.ndarray,
    radii: np.ndarray,
    planes: np.ndarray,
) -> np.ndarray:
    """Vectorized bounding-sphere frustum test returning boolean mask ``(N,)``."""
    c = np.asarray(centers, dtype=np.float32)
    r = np.asarray(radii, dtype=np.float32)
    p = np.asarray(planes, dtype=np.float32)
    if c.ndim != 2 or c.shape[1] != 3:
        raise ValueError(f"centers must have shape (N, 3), got {c.shape}")
    if r.shape != (c.shape[0],):
        raise ValueError(f"radii must have shape ({c.shape[0]},), got {r.shape}")
    if p.shape != (6, 4):
        raise ValueError(f"planes must have shape (6, 4), got {p.shape}")

    # Signed distances to all 6 planes: (N, 6)
    dist = c @ p[:, :3].T + p[:, 3]
    return np.all(dist >= -r[:, None], axis=1)


def hiz_cull_spheres(
    centers: np.ndarray,
    radii: np.ndarray,
    view_proj: np.ndarray,
    pyramid: HiZPyramid,
    depth_bias: float = 1e-4,
) -> np.ndarray:
    """Conservative Hi-Z occlusion test for candidate bounding spheres.

    Returns boolean visibility mask ``(M,)`` where ``True`` means potentially visible.
    """
    c = np.asarray(centers, dtype=np.float32)
    r = np.asarray(radii, dtype=np.float32)
    n = c.shape[0]
    if n == 0:
        return np.zeros((0,), dtype=bool)

    vp = np.asarray(view_proj, dtype=np.float32)
    clip = c @ vp[:, :3].T + vp[:, 3]
    w = clip[:, 3]

    # Spheres intersecting or behind the camera plane are conservatively kept visible.
    near_guard = w <= np.maximum(r, 1e-5)
    safe_w = np.where(near_guard, 1.0, w)
    ndc_x = clip[:, 0] / safe_w
    ndc_y = clip[:, 1] / safe_w
    # Approximate closest sphere depth in [0, 1] NDC (OpenGL [-1, 1] mapped to [0, 1])
    ndc_z_center = clip[:, 2] / safe_w
    proj_scale_z = np.linalg.norm(vp[2, :3])
    sphere_dz = (r * proj_scale_z) / safe_w
    min_depth = np.clip(0.5 * (ndc_z_center - sphere_dz) + 0.5, 0.0, 1.0)

    # Approximate screen-space radius in pixels to pick conservative Hi-Z mip level
    proj_scale_x = np.linalg.norm(vp[0, :3])
    proj_scale_y = np.linalg.norm(vp[1, :3])
    rad_px_x = (r * proj_scale_x / safe_w) * (0.5 * pyramid.base_width)
    rad_px_y = (r * proj_scale_y / safe_w) * (0.5 * pyramid.base_height)
    diam_px = np.maximum(1.0, 2.0 * np.maximum(rad_px_x, rad_px_y))
    max_mip = len(pyramid.levels) - 1
    mip_idx = np.clip(np.ceil(np.log2(diam_px)).astype(np.int32), 0, max_mip)

    u = np.clip(0.5 * ndc_x + 0.5, 0.0, 0.999999)
    v = np.clip(0.5 * ndc_y + 0.5, 0.0, 0.999999)

    visible = np.ones((n,), dtype=bool)
    for lvl in range(max_mip + 1):
        sel = (~near_guard) & (mip_idx == lvl)
        if not np.any(sel):
            continue
        tex = pyramid.levels[lvl]
        th, tw = tex.shape
        px = np.clip((u[sel] * tw).astype(np.int32), 0, tw - 1)
        py = np.clip((v[sel] * th).astype(np.int32), 0, th - 1)
        occ_depth = tex[py, px]
        visible[sel] = min_depth[sel] <= (occ_depth + depth_bias)

    return visible


def compact_mdi_commands(
    visible_indices: np.ndarray,
    mesh_ids: np.ndarray,
    templates: Dict[int, MeshDrawTemplate],
) -> Tuple[np.ndarray, np.ndarray]:
    """Group surviving instance IDs by mesh_id and emit packed MDI commands."""
    vis = np.asarray(visible_indices, dtype=np.uint32)
    if vis.size == 0:
        return np.zeros((0,), dtype=MDI_COMMAND_DTYPE), np.zeros((0,), dtype=np.uint32)

    mids = np.asarray(mesh_ids, dtype=np.int32)[vis]
    order = np.argsort(mids, kind="stable")
    sorted_vis = vis[order]
    sorted_mids = mids[order]

    unique_mids, start_idx, counts = np.unique(sorted_mids, return_index=True, return_counts=True)
    cmds = np.zeros((unique_mids.size,), dtype=MDI_COMMAND_DTYPE)
    for i, mid in enumerate(unique_mids):
        mid_int = int(mid)
        if mid_int not in templates:
            raise KeyError(f"Unknown mesh_id {mid_int} in MDI template table")
        tpl = templates[mid_int]
        cmds[i]["count"] = np.uint32(tpl.index_count)
        cmds[i]["instance_count"] = np.uint32(counts[i])
        cmds[i]["first_index"] = np.uint32(tpl.first_index)
        cmds[i]["base_vertex"] = np.int32(tpl.base_vertex)
        cmds[i]["base_instance"] = np.uint32(start_idx[i])
    return cmds, sorted_vis


def cull_and_compact_instances(
    centers: np.ndarray,
    radii: np.ndarray,
    mesh_ids: np.ndarray,
    templates: Dict[int, MeshDrawTemplate],
    view_proj: np.ndarray,
    hiz_pyramid: Optional[HiZPyramid] = None,
    depth_bias: float = 1e-4,
) -> CullResult:
    """Run frustum + optional Hi-Z culling and emit compacted MDI draw commands."""
    n = int(np.asarray(centers).shape[0])
    planes = extract_frustum_planes(view_proj)
    frustum_mask = frustum_cull_spheres(centers, radii, planes)
    frustum_idx = np.flatnonzero(frustum_mask)
    frustum_count = int(frustum_idx.size)

    if hiz_pyramid is not None and frustum_count > 0:
        hiz_sub = hiz_cull_spheres(
            np.asarray(centers)[frustum_idx],
            np.asarray(radii)[frustum_idx],
            view_proj,
            hiz_pyramid,
            depth_bias=depth_bias,
        )
        vis_idx = frustum_idx[hiz_sub]
        vis_mask = np.zeros((n,), dtype=bool)
        vis_mask[vis_idx] = True
    else:
        vis_idx = frustum_idx
        vis_mask = frustum_mask

    hiz_count = int(vis_idx.size)
    cmds, compacted = compact_mdi_commands(vis_idx, mesh_ids, templates)
    return CullResult(
        visible_mask=vis_mask,
        visible_indices=vis_idx.astype(np.uint32),
        total_instances=n,
        frustum_survivors=frustum_count,
        hiz_survivors=hiz_count,
        culled_frustum=n - frustum_count,
        culled_hiz=frustum_count - hiz_count,
        mdi_commands=cmds,
        compacted_instance_ids=compacted,
    )
