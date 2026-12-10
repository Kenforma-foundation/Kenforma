"""Tests for vectorized frustum + Hi-Z occlusion culler and MDI command compaction."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.hiz_mdi_culler import (
    MeshDrawTemplate,
    build_hiz_pyramid,
    cull_and_compact_instances,
    extract_frustum_planes,
    frustum_cull_spheres,
)


def _ortho_vp(left: float = -10.0, right: float = 10.0, bottom: float = -10.0, top: float = 10.0, near: float = 0.0, far: float = 100.0) -> np.ndarray:
    """Simple orthographic VP mapping x,y in [-10,10], z in [0,100] -> NDC [-1,1]."""
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = 2.0 / (right - left)
    m[0, 3] = -(right + left) / (right - left)
    m[1, 1] = 2.0 / (top - bottom)
    m[1, 3] = -(top + bottom) / (top - bottom)
    m[2, 2] = 2.0 / (far - near)
    m[2, 3] = -(far + near) / (far - near)
    return m


def test_frustum_culling_accepts_inside_and_rejects_outside() -> None:
    vp = _ortho_vp()
    planes = extract_frustum_planes(vp)
    centers = np.array(
        [
            [0.0, 0.0, 50.0],    # inside
            [9.5, 0.0, 20.0],    # intersecting right plane (visible)
            [25.0, 0.0, 50.0],   # outside right
            [0.0, -30.0, 50.0],  # outside bottom
            [0.0, 0.0, 150.0],   # behind far
        ],
        dtype=np.float32,
    )
    radii = np.array([1.0, 1.0, 1.0, 1.0, 1.0], dtype=np.float32)
    mask = frustum_cull_spheres(centers, radii, planes)
    assert mask.tolist() == [True, True, False, False, False]


def test_hiz_pyramid_and_occlusion_culling() -> None:
    vp = _ortho_vp()
    # Occluder wall at depth 0.25 across the entire screen
    depth = np.full((64, 64), 0.25, dtype=np.float32)
    pyr = build_hiz_pyramid(depth)
    assert len(pyr.levels) == 7  # 64 -> 32 -> 16 -> 8 -> 4 -> 2 -> 1
    assert pyr.levels[-1].shape == (1, 1)
    assert float(pyr.levels[-1][0, 0]) == pytest.approx(0.25)

    # z=10 -> depth ~0.10 (in front of wall -> visible)
    # z=60 -> depth ~0.60 (behind wall -> occluded)
    centers = np.array(
        [
            [0.0, 0.0, 10.0],
            [1.0, 1.0, 12.0],
            [0.0, 0.0, 60.0],
            [2.0, -2.0, 80.0],
            [50.0, 0.0, 10.0],  # frustum culled
        ],
        dtype=np.float32,
    )
    radii = np.full((5,), 0.5, dtype=np.float32)
    mesh_ids = np.array([10, 20, 10, 20, 10], dtype=np.int32)
    templates = {
        10: MeshDrawTemplate(mesh_id=10, index_count=36, first_index=0, base_vertex=0),
        20: MeshDrawTemplate(mesh_id=20, index_count=120, first_index=36, base_vertex=24),
    }

    res = cull_and_compact_instances(centers, radii, mesh_ids, templates, vp, hiz_pyramid=pyr)
    assert res.total_instances == 5
    assert res.culled_frustum == 1
    assert res.culled_hiz == 2
    assert res.hiz_survivors == 2
    assert res.visible_indices.tolist() == [0, 1]
    assert res.mdi_commands.size == 2
    assert int(res.mdi_commands[0]["count"]) == 36
    assert int(res.mdi_commands[0]["instance_count"]) == 1
    assert int(res.mdi_commands[1]["count"]) == 120
    assert int(res.mdi_commands[1]["base_instance"]) == 1


def test_mdi_compaction_groups_multiple_instances_per_mesh() -> None:
    vp = _ortho_vp()
    rng = np.random.default_rng(42)
    n = 5000
    centers = rng.uniform(low=[-15.0, -15.0, -10.0], high=[15.0, 15.0, 110.0], size=(n, 3)).astype(np.float32)
    radii = np.full((n,), 0.5, dtype=np.float32)
    mesh_ids = rng.integers(0, 4, size=(n,), dtype=np.int32)
    templates = {i: MeshDrawTemplate(i, index_count=30 + i * 12, first_index=i * 100) for i in range(4)}

    res = cull_and_compact_instances(centers, radii, mesh_ids, templates, vp)
    assert 0 < res.hiz_survivors < n
    assert int(res.mdi_commands["instance_count"].sum()) == res.hiz_survivors
    assert res.compacted_instance_ids.size == res.hiz_survivors
    assert 0.0 < res.cull_ratio < 1.0


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="shape"):
        extract_frustum_planes(np.eye(3))
    with pytest.raises(ValueError, match="2D array"):
        build_hiz_pyramid(np.zeros((4,)))
