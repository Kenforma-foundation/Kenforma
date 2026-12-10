"""Screen-Space Error LOD Selector, GPU LRU Residency Manager & Chunked Upload Queue.

Pure-Python + NumPy GPU streaming controller targeting 1M+ assembly instances:
- Vectorized Screen-Space Error (SSE) LOD tier selection from camera distance,
  bounding-sphere radius, viewport height & vertical FoV.
- Byte-budgeted GPU VRAM LRU residency cache with pinning and deterministic
  eviction telemetry.
- Per-frame byte-capped chunked upload queue prioritizing highest screen-space
  error (or closest) missing mesh LOD chunks.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import math
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np


@dataclass(frozen=True)
class LodTierSpec:
    lod_level: int
    geometric_error_mm: float
    byte_size: int
    triangle_count: int


@dataclass(frozen=True)
class LodSelectionResult:
    lod_levels: np.ndarray        # (N,) int32
    sse_pixels: np.ndarray        # (N,) float32
    tier_counts: Dict[int, int]
    total_instances: int


@dataclass(frozen=True)
class StreamingUploadChunk:
    asset_key: str
    lod_level: int
    byte_size: int
    priority: float


@dataclass(frozen=True)
class FrameStreamingPlan:
    uploaded: Tuple[StreamingUploadChunk, ...]
    deferred_count: int
    evicted_keys: Tuple[str, ...]
    bytes_uploaded: int
    resident_bytes: int
    budget_bytes: int


def select_lod_levels_sse(
    centers: np.ndarray,
    radii: np.ndarray,
    camera_pos: Sequence[float],
    *,
    viewport_height_px: int = 1080,
    fov_y_deg: float = 45.0,
    max_sse_px: float = 2.0,
    lod_errors_mm: Sequence[float] = (0.05, 0.25, 1.0, 4.0),
) -> LodSelectionResult:
    """Vectorized screen-space error LOD selection across N instances.

    Picks the coarsest LOD level whose projected screen-space error does not
    exceed ``max_sse_px`` (falling back to LOD 0 when very close to camera).
    """
    c = np.asarray(centers, dtype=np.float32)
    r = np.asarray(radii, dtype=np.float32)
    if c.ndim != 2 or c.shape[1] != 3:
        raise ValueError(f"centers must have shape (N, 3), got {c.shape}")
    if r.shape != (c.shape[0],):
        raise ValueError(f"radii must have shape ({c.shape[0]},), got {r.shape}")
    if viewport_height_px < 1 or not (1.0 <= fov_y_deg <= 175.0):
        raise ValueError("viewport_height_px must be >= 1 and fov_y_deg in [1, 175]")
    if max_sse_px <= 0.0:
        raise ValueError("max_sse_px must be positive")
    if not lod_errors_mm:
        raise ValueError("lod_errors_mm must be non-empty")

    cam = np.asarray(camera_pos, dtype=np.float32).reshape(1, 3)
    dists = np.linalg.norm(c - cam, axis=1)
    # Surface distance from camera clamped away from zero
    eff_dist = np.maximum(dists - r, 1e-3)
    proj_factor = float(viewport_height_px) / (2.0 * math.tan(math.radians(fov_y_deg) * 0.5))

    n = c.shape[0]
    chosen = np.zeros((n,), dtype=np.int32)
    chosen_sse = (float(lod_errors_mm[0]) * proj_factor) / eff_dist

    # Walk from finer to coarser; upgrade to coarser tier if SSE stays <= max_sse_px
    for lvl in range(1, len(lod_errors_mm)):
        err = float(lod_errors_mm[lvl])
        sse = (err * proj_factor) / eff_dist
        ok = sse <= max_sse_px
        chosen = np.where(ok, np.int32(lvl), chosen)
        chosen_sse = np.where(ok, sse, chosen_sse)

    counts: Dict[int, int] = {}
    for lvl in range(len(lod_errors_mm)):
        counts[lvl] = int(np.count_nonzero(chosen == lvl))

    return LodSelectionResult(
        lod_levels=chosen,
        sse_pixels=chosen_sse.astype(np.float32),
        tier_counts=counts,
        total_instances=n,
    )


class GpuResidencyManager:
    """Byte-budgeted GPU VRAM LRU residency cache with pinning & chunked upload queue."""

    def __init__(self, vram_budget_bytes: int, max_upload_bytes_per_frame: int = 8 * 1024 * 1024) -> None:
        if vram_budget_bytes < 1 or max_upload_bytes_per_frame < 1:
            raise ValueError("vram_budget_bytes and max_upload_bytes_per_frame must be positive")
        self._budget = int(vram_budget_bytes)
        self._frame_cap = int(max_upload_bytes_per_frame)
        self._resident: OrderedDict[str, int] = OrderedDict()
        self._pinned: set[str] = set()
        self._resident_bytes: int = 0
        self.total_evictions: int = 0
        self.total_uploads: int = 0

    @property
    def resident_bytes(self) -> int:
        return self._resident_bytes

    @property
    def budget_bytes(self) -> int:
        return self._budget

    def is_resident(self, key: str) -> bool:
        return key in self._resident

    def pin(self, key: str) -> None:
        self._pinned.add(key)

    def unpin(self, key: str) -> None:
        self._pinned.discard(key)

    def touch(self, key: str) -> bool:
        if key in self._resident:
            self._resident.move_to_end(key)
            return True
        return False

    def _evict_for(self, needed_bytes: int) -> List[str]:
        evicted: List[str] = []
        if needed_bytes > self._budget:
            return evicted
        for k in list(self._resident.keys()):
            if self._resident_bytes + needed_bytes <= self._budget:
                break
            if k in self._pinned:
                continue
            sz = self._resident.pop(k)
            self._resident_bytes -= sz
            self.total_evictions += 1
            evicted.append(k)
        return evicted

    def plan_frame_uploads(
        self,
        requests: Sequence[StreamingUploadChunk],
        *,
        frame_upload_cap_bytes: Optional[int] = None,
    ) -> FrameStreamingPlan:
        """Process LOD upload requests in priority order under per-frame & VRAM caps."""
        cap = self._frame_cap if frame_upload_cap_bytes is None else int(frame_upload_cap_bytes)
        if cap < 1:
            raise ValueError("frame_upload_cap_bytes must be positive")

        # Mark already-resident requests as recently used; collect missing ones
        missing: List[StreamingUploadChunk] = []
        seen_missing: set[str] = set()
        for req in requests:
            key = f"{req.asset_key}@L{req.lod_level}"
            if self.touch(key):
                continue
            if key not in seen_missing:
                seen_missing.add(key)
                missing.append(req)

        # Highest priority first, tie-break deterministically by asset_key & lod_level
        def _chunk_sort_key(r: StreamingUploadChunk) -> Tuple[float, str, int]:
            return (-r.priority, r.asset_key, r.lod_level)

        missing.sort(key=_chunk_sort_key)

        uploaded: List[StreamingUploadChunk] = []
        evicted_all: List[str] = []
        bytes_this_frame = 0
        deferred = 0

        for req in missing:
            key = f"{req.asset_key}@L{req.lod_level}"
            if req.byte_size > self._budget:
                deferred += 1
                continue
            if bytes_this_frame + req.byte_size > cap and len(uploaded) > 0:
                deferred += 1
                continue
            if bytes_this_frame + req.byte_size > cap and req.byte_size > cap:
                deferred += 1
                continue

            if self._resident_bytes + req.byte_size > self._budget:
                evicted_all.extend(self._evict_for(req.byte_size))
            if self._resident_bytes + req.byte_size > self._budget:
                deferred += 1
                continue

            self._resident[key] = req.byte_size
            self._resident.move_to_end(key)
            self._resident_bytes += req.byte_size
            bytes_this_frame += req.byte_size
            self.total_uploads += 1
            uploaded.append(req)

        return FrameStreamingPlan(
            uploaded=tuple(uploaded),
            deferred_count=deferred,
            evicted_keys=tuple(evicted_all),
            bytes_uploaded=bytes_this_frame,
            resident_bytes=self._resident_bytes,
            budget_bytes=self._budget,
        )
