"""Tests for Screen-Space Error LOD Selector & GPU LRU Residency Manager."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.lod_streaming_manager import (
    GpuResidencyManager,
    StreamingUploadChunk,
    select_lod_levels_sse,
)


def test_sse_lod_selection_assigns_finer_lod_near_camera() -> None:
    centers = np.array(
        [
            [0.0, 0.0, 20.0],     # very close -> LOD 0
            [0.0, 0.0, 300.0],    # medium -> LOD 1 or 2
            [0.0, 0.0, 5000.0],   # far -> LOD 3 (coarsest)
        ],
        dtype=np.float32,
    )
    radii = np.array([2.0, 2.0, 2.0], dtype=np.float32)
    res = select_lod_levels_sse(
        centers,
        radii,
        camera_pos=(0.0, 0.0, 0.0),
        viewport_height_px=1080,
        fov_y_deg=45.0,
        max_sse_px=2.0,
        lod_errors_mm=(0.05, 0.25, 1.0, 4.0),
    )
    assert res.total_instances == 3
    assert int(res.lod_levels[0]) == 0
    assert int(res.lod_levels[2]) == 3
    assert int(res.lod_levels[0]) <= int(res.lod_levels[1]) <= int(res.lod_levels[2])
    assert sum(res.tier_counts.values()) == 3


def test_gpu_residency_manager_respects_frame_cap_and_lru_eviction() -> None:
    mgr = GpuResidencyManager(vram_budget_bytes=1000, max_upload_bytes_per_frame=600)
    reqs = [
        StreamingUploadChunk("bolt", 0, 300, priority=10.0),
        StreamingUploadChunk("flange", 0, 300, priority=9.0),
        StreamingUploadChunk("housing", 0, 300, priority=8.0),
    ]
    # Frame 1: uploads top 2 (600 B cap), defers 3rd
    p1 = mgr.plan_frame_uploads(reqs)
    assert [c.asset_key for c in p1.uploaded] == ["bolt", "flange"]
    assert p1.bytes_uploaded == 600
    assert p1.deferred_count == 1
    assert mgr.is_resident("bolt@L0") is True

    # Pin bolt, then request housing + shaft (600 B) -> flange must be evicted, bolt stays
    mgr.pin("bolt@L0")
    p2 = mgr.plan_frame_uploads(
        [
            StreamingUploadChunk("housing", 0, 300, priority=8.0),
            StreamingUploadChunk("shaft", 0, 300, priority=7.0),
        ]
    )
    assert len(p2.uploaded) == 2
    assert "flange@L0" in p2.evicted_keys
    assert mgr.is_resident("bolt@L0") is True
    assert mgr.resident_bytes <= mgr.budget_bytes


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="centers"):
        select_lod_levels_sse(np.zeros((3, 2)), np.ones((3,)), (0.0, 0.0, 0.0))
    with pytest.raises(ValueError, match="positive"):
        GpuResidencyManager(vram_budget_bytes=0)
