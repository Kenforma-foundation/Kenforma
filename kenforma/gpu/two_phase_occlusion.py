"""Two-Phase GPU Hi-Z Occlusion Culling with Temporal Coherence Telemetry.

Pure-NumPy two-phase GPU occlusion pipeline (Frostbite/Unreal-style) targeting
1M+ assembly instances:
- **Phase 1**: Frustum-cull all instances, then test previously-visible
  instances against the previous frame's Hi-Z pyramid to emit the fast Phase 1
  draw list immediately.
- **Phase 2**: After Phase 1 occluders update the current frame's Hi-Z depth
  pyramid, re-test all remaining frustum-visible candidates (newly disoccluded
  or previously unseen) against the updated Hi-Z pyramid and emit Phase 2 draws.
- Maintains per-instance temporal visibility bitmask and computes temporal
  coherence hit rate across frames.

Zero OpenGL, PyQt6, or OCC imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional
import numpy as np

from kenforma.gpu.hiz_mdi_culler import (
    HiZPyramid,
    build_hiz_pyramid,
    extract_frustum_planes,
    frustum_cull_spheres,
    hiz_cull_spheres,
)


@dataclass(frozen=True)
class TwoPhaseCullReport:
    frame_index: int
    total_instances: int
    frustum_survivors: int
    phase1_drawn_ids: np.ndarray        # (K1,) uint32
    phase2_disoccluded_ids: np.ndarray  # (K2,) uint32
    all_drawn_ids: np.ndarray           # (K1 + K2,) uint32
    culled_frustum: int
    culled_phase1_hiz: int
    culled_phase2_hiz: int
    temporal_hit_rate: float            # phase1_drawn / max(1, total_drawn)
    false_negative_recoveries: int      # phase2_disoccluded count

    @property
    def total_drawn(self) -> int:
        return int(self.all_drawn_ids.size)


class TwoPhaseOcclusionCuller:
    """Stateful two-phase Hi-Z occlusion culler tracking temporal visibility."""

    def __init__(self, instance_count: int, *, depth_bias: float = 1e-4) -> None:
        if instance_count < 0:
            raise ValueError("instance_count must be non-negative")
        self._n = int(instance_count)
        self._depth_bias = float(depth_bias)
        self._prev_visible = np.zeros((self._n,), dtype=bool)
        self._prev_hiz: Optional[HiZPyramid] = None
        self.frame_index: int = 0

    def reset_history(self) -> None:
        self._prev_visible[:] = False
        self._prev_hiz = None
        self.frame_index = 0

    def cull_frame(
        self,
        centers: np.ndarray,
        radii: np.ndarray,
        view_proj: np.ndarray,
        phase1_depth_buffer: np.ndarray,
        *,
        prev_hiz_override: Optional[HiZPyramid] = None,
    ) -> TwoPhaseCullReport:
        """Execute Phase 1 (temporal) + Phase 2 (disocclusion) culling for a frame."""
        c = np.asarray(centers, dtype=np.float32)
        r = np.asarray(radii, dtype=np.float32)
        if c.shape != (self._n, 3):
            raise ValueError(f"centers must have shape ({self._n}, 3), got {c.shape}")
        if r.shape != (self._n,):
            raise ValueError(f"radii must have shape ({self._n},), got {r.shape}")

        self.frame_index += 1
        planes = extract_frustum_planes(view_proj)
        frustum_mask = frustum_cull_spheres(c, r, planes)
        frustum_ids = np.flatnonzero(frustum_mask)
        n_frustum = int(frustum_ids.size)
        culled_frustum = self._n - n_frustum

        prev_pyr = prev_hiz_override if prev_hiz_override is not None else self._prev_hiz
        cur_pyr = build_hiz_pyramid(phase1_depth_buffer)

        if n_frustum == 0:
            self._prev_visible[:] = False
            self._prev_hiz = cur_pyr
            empty = np.zeros((0,), dtype=np.uint32)
            return TwoPhaseCullReport(self.frame_index, self._n, 0, empty, empty, empty, culled_frustum, 0, 0, 1.0, 0)

        # Phase 1: test instances that were visible in the previous frame
        prev_vis_in_frustum = frustum_ids[self._prev_visible[frustum_ids]]
        if prev_vis_in_frustum.size > 0 and prev_pyr is not None:
            p1_pass = hiz_cull_spheres(c[prev_vis_in_frustum], r[prev_vis_in_frustum], view_proj, prev_pyr, depth_bias=self._depth_bias)
            p1_drawn = prev_vis_in_frustum[p1_pass]
            culled_p1 = int(prev_vis_in_frustum.size - p1_drawn.size)
        elif prev_vis_in_frustum.size > 0:
            p1_drawn = prev_vis_in_frustum
            culled_p1 = 0
        else:
            p1_drawn = np.zeros((0,), dtype=np.int64)
            culled_p1 = 0

        # Phase 2: test all frustum survivors not already drawn in Phase 1 against updated Hi-Z
        drawn_mask = np.zeros((self._n,), dtype=bool)
        if p1_drawn.size > 0:
            drawn_mask[p1_drawn] = True
        p2_candidates = frustum_ids[~drawn_mask[frustum_ids]]

        if p2_candidates.size > 0:
            p2_pass = hiz_cull_spheres(c[p2_candidates], r[p2_candidates], view_proj, cur_pyr, depth_bias=self._depth_bias)
            p2_drawn = p2_candidates[p2_pass]
            culled_p2 = int(p2_candidates.size - p2_drawn.size)
        else:
            p2_drawn = np.zeros((0,), dtype=np.int64)
            culled_p2 = 0

        all_drawn = np.concatenate((p1_drawn, p2_drawn)).astype(np.uint32)
        self._prev_visible[:] = False
        if all_drawn.size > 0:
            self._prev_visible[all_drawn] = True
        self._prev_hiz = cur_pyr

        tot = int(all_drawn.size)
        hit_rate = (float(p1_drawn.size) / float(tot)) if tot > 0 else 1.0

        return TwoPhaseCullReport(
            frame_index=self.frame_index,
            total_instances=self._n,
            frustum_survivors=n_frustum,
            phase1_drawn_ids=p1_drawn.astype(np.uint32),
            phase2_disoccluded_ids=p2_drawn.astype(np.uint32),
            all_drawn_ids=all_drawn,
            culled_frustum=culled_frustum,
            culled_phase1_hiz=culled_p1,
            culled_phase2_hiz=culled_p2,
            temporal_hit_rate=hit_rate,
            false_negative_recoveries=int(p2_drawn.size),
        )
