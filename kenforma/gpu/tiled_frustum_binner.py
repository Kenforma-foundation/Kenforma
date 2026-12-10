"""Screen-Space 16x16 Tiled Frustum Binner with Vectorized AABB Projection.

Pure-Python + NumPy screen-space tile binner (clustered/tiled rendering &
picking accelerator):
- Vectorized projection of all 8 corners of N 3D AABBs through a 4x4
  view-projection matrix into NDC ``[-1, 1]^2``.
- Clamps projected screen-space bounding rectangles onto a ``tile_cols x
  tile_rows`` grid (default 16x16 tiles).
- Emits compact CSR tile-instance lists (``tile_offsets``, ``tile_instances``)
  with O(1) per-tile lookup and load-balance telemetry.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import List
import numpy as np


_CORNER_BITS = np.array(
    [
        [0, 0, 0],
        [1, 0, 0],
        [0, 1, 0],
        [1, 1, 0],
        [0, 0, 1],
        [1, 0, 1],
        [0, 1, 1],
        [1, 1, 1],
    ],
    dtype=np.float32,
)


@dataclass(frozen=True)
class TiledFrustumBins:
    tile_cols: int
    tile_rows: int
    tile_offsets: np.ndarray     # (tile_cols * tile_rows + 1,) int32 CSR offsets
    tile_instances: np.ndarray   # (total_refs,) int32 instance IDs per tile
    total_instances: int
    visible_instances: int
    non_empty_tiles: int
    max_instances_per_tile: int

    def instances_in_tile(self, col: int, row: int) -> np.ndarray:
        if not (0 <= col < self.tile_cols and 0 <= row < self.tile_rows):
            raise IndexError(f"Tile ({col}, {row}) out of range ({self.tile_cols}x{self.tile_rows})")
        tid = row * self.tile_cols + col
        return self.tile_instances[self.tile_offsets[tid] : self.tile_offsets[tid + 1]]


def bin_aabbs_to_screen_tiles(
    aabb_min: np.ndarray,
    aabb_max: np.ndarray,
    view_proj: np.ndarray,
    *,
    tile_cols: int = 16,
    tile_rows: int = 16,
) -> TiledFrustumBins:
    """Project N 3D AABBs into NDC and bin surviving instances into screen tiles."""
    bmin = np.asarray(aabb_min, dtype=np.float32)
    bmax = np.asarray(aabb_max, dtype=np.float32)
    vp = np.asarray(view_proj, dtype=np.float32)
    if bmin.ndim != 2 or bmin.shape[1] != 3 or bmax.shape != bmin.shape:
        raise ValueError(f"aabb_min and aabb_max must have shape (N, 3), got {bmin.shape} and {bmax.shape}")
    if vp.shape != (4, 4):
        raise ValueError(f"view_proj must have shape (4, 4), got {vp.shape}")
    if tile_cols < 1 or tile_rows < 1:
        raise ValueError("tile_cols and tile_rows must be >= 1")

    n = int(bmin.shape[0])
    n_tiles = tile_cols * tile_rows
    if n == 0:
        return TiledFrustumBins(tile_cols, tile_rows, np.zeros((n_tiles + 1,), dtype=np.int32), np.zeros((0,), dtype=np.int32), 0, 0, 0, 0)

    # Generate all 8 corners per AABB: (N, 8, 3)
    ext = bmax - bmin
    corners = bmin[:, None, :] + _CORNER_BITS[None, :, :] * ext[:, None, :]

    # Transform to clip space: (N, 8, 4)
    clip = corners @ vp[:, :3].T + vp[:, 3]
    w = clip[:, :, 3]
    # Keep instances with at least one corner in front of camera (w > 1e-5)
    in_front = np.any(w > 1e-5, axis=1)
    safe_w = np.where(np.abs(w) > 1e-5, w, 1e-5)
    ndc_x = clip[:, :, 0] / safe_w
    ndc_y = clip[:, :, 1] / safe_w
    ndc_z = clip[:, :, 2] / safe_w

    min_x = ndc_x.min(axis=1)
    max_x = ndc_x.max(axis=1)
    min_y = ndc_y.min(axis=1)
    max_y = ndc_y.max(axis=1)
    min_z = ndc_z.min(axis=1)
    max_z = ndc_z.max(axis=1)

    # Frustum overlap test in NDC [-1, 1]^3
    vis = in_front & (max_x >= -1.0) & (min_x <= 1.0) & (max_y >= -1.0) & (min_y <= 1.0) & (max_z >= -1.0) & (min_z <= 1.0)
    vis_ids = np.flatnonzero(vis).astype(np.int32)
    if vis_ids.size == 0:
        return TiledFrustumBins(tile_cols, tile_rows, np.zeros((n_tiles + 1,), dtype=np.int32), np.zeros((0,), dtype=np.int32), n, 0, 0, 0)

    # Map NDC [-1, 1] -> tile coordinates [0, tile_cols-1] x [0, tile_rows-1]
    u0 = np.clip((0.5 * min_x[vis_ids] + 0.5) * tile_cols, 0.0, tile_cols - 1e-5).astype(np.int32)
    u1 = np.clip((0.5 * max_x[vis_ids] + 0.5) * tile_cols, 0.0, tile_cols - 1e-5).astype(np.int32)
    v0 = np.clip((0.5 * min_y[vis_ids] + 0.5) * tile_rows, 0.0, tile_rows - 1e-5).astype(np.int32)
    v1 = np.clip((0.5 * max_y[vis_ids] + 0.5) * tile_rows, 0.0, tile_rows - 1e-5).astype(np.int32)

    # Fast single-tile vectorized path vs multi-tile expansion
    buckets: List[List[int]] = [[] for _ in range(n_tiles)]
    for k in range(vis_ids.size):
        iid = int(vis_ids[k])
        c0, c1 = int(u0[k]), int(u1[k])
        r0, r1 = int(v0[k]), int(v1[k])
        for row in range(r0, r1 + 1):
            base = row * tile_cols
            for col in range(c0, c1 + 1):
                buckets[base + col].append(iid)

    offsets = np.zeros((n_tiles + 1,), dtype=np.int32)
    flat: List[int] = []
    non_empty = 0
    max_per = 0
    for tid, b in enumerate(buckets):
        cnt = len(b)
        if cnt > 0:
            non_empty += 1
            if cnt > max_per:
                max_per = cnt
            flat.extend(b)
        offsets[tid + 1] = len(flat)

    return TiledFrustumBins(
        tile_cols=tile_cols,
        tile_rows=tile_rows,
        tile_offsets=offsets,
        tile_instances=np.asarray(flat, dtype=np.int32),
        total_instances=n,
        visible_instances=int(vis_ids.size),
        non_empty_tiles=non_empty,
        max_instances_per_tile=max_per,
    )
