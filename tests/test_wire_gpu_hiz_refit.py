"""Integration tests for Wave 1 live GPU wiring in `kenforma.gpu.first_paint_lod`.

Verifies end-to-end integration of:
1. `kenforma.gpu.hiz_mdi_culler` (frustum + Hi-Z occlusion culling & MDI compaction)
2. `kenforma.gpu.incremental_bvh_refit` (O(K log N) selective refit for moving instances)
3. `kenforma.gpu.mesh_quantizer` (optional 16-bit packed vertices & octahedral normals)
"""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.first_paint_lod import (
    FirstPaintGpuPipeline,
    cull_first_paint_hiz_mdi,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    pack_first_paint_mesh_quantized,
)


def _ortho_view_proj(half_extent: float = 5.0, z_near: float = -10.0, z_far: float = 10.0) -> np.ndarray:
    """Simple orthographic projection matrix mapping [-half_extent, +half_extent] to NDC [-1, 1]."""
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = 1.0 / half_extent
    m[1, 1] = 1.0 / half_extent
    m[2, 2] = 2.0 / (z_far - z_near)
    m[2, 3] = -(z_far + z_near) / (z_far - z_near)
    return m


def _unit_cube_mesh() -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pos = np.array(
        [
            [-1.0, -1.0, -1.0],
            [1.0, -1.0, -1.0],
            [1.0, 1.0, -1.0],
            [-1.0, 1.0, -1.0],
            [-1.0, -1.0, 1.0],
            [1.0, -1.0, 1.0],
            [1.0, 1.0, 1.0],
            [-1.0, 1.0, 1.0],
        ],
        dtype=np.float32,
    )
    norms = pos / np.linalg.norm(pos, axis=1, keepdims=True)
    idx = np.array([0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7], dtype=np.uint32)
    return pos, norms, idx


def test_cull_first_paint_hiz_mdi_frustum_and_occlusion() -> None:
    # 4 boxes: 2 inside frustum (one near, one far), 2 outside frustum
    aabb_min = np.array(
        [
            [-0.5, -0.5, -8.0],   # near center (NDC z ~ 0.1)
            [-0.5, -0.5, 4.0],    # far center (NDC z ~ 0.7)
            [20.0, 20.0, 0.0],    # outside frustum
            [-25.0, 0.0, 0.0],    # outside frustum
        ],
        dtype=np.float32,
    )
    aabb_max = aabb_min + np.array([1.0, 1.0, 1.0], dtype=np.float32)
    vp = _ortho_view_proj(half_extent=5.0, z_near=-10.0, z_far=10.0)

    tel_no_hiz = cull_first_paint_hiz_mdi(aabb_min, aabb_max, vp)
    assert tel_no_hiz.total_instances == 4
    assert tel_no_hiz.frustum_survivors == 2
    assert tel_no_hiz.culled_frustum == 2
    assert tel_no_hiz.hiz_survivors == 2
    assert tel_no_hiz.used_hiz is False
    assert tel_no_hiz.mdi_draw_count == 1
    assert sorted(tel_no_hiz.visible_indices.tolist()) == [0, 1]

    # Uniform occluder wall at depth 0.35 culls the far box (id=1) while keeping near box (id=0)
    depth_buf = np.full((32, 32), 0.35, dtype=np.float32)
    tel_hiz = cull_first_paint_hiz_mdi(aabb_min, aabb_max, vp, depth_buffer=depth_buf)
    assert tel_hiz.used_hiz is True
    assert tel_hiz.frustum_survivors == 2
    assert tel_hiz.hiz_survivors == 1
    assert tel_hiz.culled_hiz == 1
    assert tel_hiz.visible_indices.tolist() == [0]


def test_first_paint_gpu_pipeline_refit_quantize_and_cull_from_leaf_pack() -> None:
    leaf_pack = first_paint_leaf_pack(125, pitch=0.4, half=0.05)
    pipe = FirstPaintGpuPipeline.from_leaf_pack(leaf_pack, leaf_size=8)

    pos, norms, idx = _unit_cube_mesh()
    qmesh = pipe.register_mesh(0, pos, norms, idx, quantize=True, normal_bits=16)
    assert qmesh is not None
    assert qmesh.vertex_compression_ratio > 1.5
    assert qmesh.max_position_error_mm < 0.01

    # Also test direct helper
    q2 = pack_first_paint_mesh_quantized(pos, norms, idx, normal_bits=16)
    assert q2.quantized_bytes == qmesh.quantized_bytes

    # Move 3 instances slightly and verify O(K log N) selective refit
    moved_ids = [0, 50, 124]
    new_min = pipe.aabb_min[moved_ids] + np.array([0.05, 0.0, 0.0], dtype=np.float32)
    new_max = pipe.aabb_max[moved_ids] + np.array([0.05, 0.0, 0.0], dtype=np.float32)
    refit_stats = pipe.refit_moved_instances(moved_ids, new_min, new_max)
    assert refit_stats.moved_instances == 3
    assert refit_stats.leaves_updated >= 1
    np.testing.assert_allclose(pipe.aabb_min[moved_ids], new_min)

    # Cull live refitted scene
    vp = _ortho_view_proj(half_extent=10.0, z_near=-10.0, z_far=10.0)
    cull_tel = pipe.cull_frame(vp)
    assert cull_tel.total_instances == 125
    assert cull_tel.hiz_survivors == 125
    assert cull_tel.mdi_draw_count == 1

    # Verify unified live telemetry
    snap = pipe.telemetry()
    assert snap.n_instances == 125
    assert snap.bvh_node_count > 0
    assert snap.refit_calls == 1
    assert snap.total_moved_instances == 3
    assert snap.quantized_mesh_count == 1
    assert snap.avg_vertex_compression_ratio > 1.5
    assert snap.last_cull_visible == 125
    assert snap.last_cull_mdi_draws == 1


def test_first_paint_gpu_pipeline_from_grid_handle() -> None:
    handle = first_paint_leaf_grid(64, pitch=0.35, half=0.05)
    pipe = FirstPaintGpuPipeline.from_grid_handle(handle)
    assert pipe.telemetry().n_instances == 64

    with pytest.raises(ValueError):
        from kenforma.gpu.first_paint_lod import FirstPaintGridHandle
        FirstPaintGpuPipeline.from_grid_handle(FirstPaintGridHandle())
