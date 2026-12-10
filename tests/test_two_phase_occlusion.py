"""Tests for Two-Phase GPU Hi-Z Occlusion Culling with Temporal Coherence."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.two_phase_occlusion import TwoPhaseOcclusionCuller


def _ortho_vp() -> np.ndarray:
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = 0.1
    m[1, 1] = 0.1
    m[2, 2] = 0.02
    m[2, 3] = -1.0
    return m


def test_two_phase_temporal_coherence_and_disocclusion_recovery() -> None:
    vp = _ortho_vp()
    # 4 instances: 0 & 1 near (z=10 -> depth ~0.10), 2 mid (z=50 -> depth ~0.50), 3 outside frustum
    centers = np.array(
        [
            [0.0, 0.0, 10.0],
            [2.0, 0.0, 12.0],
            [0.0, 0.0, 50.0],
            [50.0, 0.0, 10.0],
        ],
        dtype=np.float32,
    )
    radii = np.full((4,), 0.5, dtype=np.float32)
    culler = TwoPhaseOcclusionCuller(4)

    # Frame 1 (cold history): occluder wall at depth 0.30 blocks instance 2
    depth_f1 = np.full((32, 32), 0.30, dtype=np.float32)
    r1 = culler.cull_frame(centers, radii, vp, depth_f1)
    assert r1.culled_frustum == 1
    assert r1.phase1_drawn_ids.size == 0
    assert r1.phase2_disoccluded_ids.tolist() == [0, 1]
    assert r1.culled_phase2_hiz == 1

    # Frame 2 (warm history, same depth): instances 0 & 1 served 100% in Phase 1!
    r2 = culler.cull_frame(centers, radii, vp, depth_f1)
    assert r2.phase1_drawn_ids.tolist() == [0, 1]
    assert r2.phase2_disoccluded_ids.size == 0
    assert r2.temporal_hit_rate == pytest.approx(1.0)

    # Frame 3: occluder moves back to depth 0.80 -> instance 2 disoccluded in Phase 2!
    depth_f3 = np.full((32, 32), 0.80, dtype=np.float32)
    r3 = culler.cull_frame(centers, radii, vp, depth_f3)
    assert r3.phase1_drawn_ids.tolist() == [0, 1]
    assert r3.phase2_disoccluded_ids.tolist() == [2]
    assert r3.total_drawn == 3
    assert r3.false_negative_recoveries == 1


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="non-negative"):
        TwoPhaseOcclusionCuller(-1)
