"""Tests for Two-Level BVH Ray-Casting & Frustum Box-Select Picker."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.gpu_pick_bvh import box_select_bvh, build_flat_bvh, ray_pick_bvh


def _grid_aabbs(nx: int, ny: int, spacing: float = 10.0, half: float = 2.0):
    mins = []
    maxs = []
    for ix in range(nx):
        for iy in range(ny):
            cx, cy = ix * spacing, iy * spacing
            mins.append([cx - half, cy - half, -half])
            maxs.append([cx + half, cy + half, half])
    return np.asarray(mins, dtype=np.float32), np.asarray(maxs, dtype=np.float32)


def test_bvh_ray_pick_finds_closest_instance_and_miss() -> None:
    bmin, bmax = _grid_aabbs(20, 20, spacing=10.0, half=2.0)
    tlas = build_flat_bvh(bmin, bmax, leaf_size=4)
    assert len(tlas.nodes) > 1

    # Ray along +X at y=30, z=0 hits ix=0, iy=3 first (instance_id = 3)
    hit = ray_pick_bvh(tlas, ray_origin=(-10.0, 30.0, 0.0), ray_dir=(1.0, 0.0, 0.0))
    assert hit is not None
    assert hit.instance_id == 3
    assert hit.t_enter == pytest.approx(8.0, abs=1e-4)

    # Ray at z=50 misses everything
    miss = ray_pick_bvh(tlas, ray_origin=(-10.0, 30.0, 50.0), ray_dir=(1.0, 0.0, 0.0))
    assert miss is None


def test_two_level_tlas_plus_blas_picking() -> None:
    # Single instance spanning [0, 10]^3 with a 2-primitive BLAS inside
    tlas = build_flat_bvh(
        np.array([[0.0, 0.0, 0.0]], dtype=np.float32),
        np.array([[10.0, 10.0, 10.0]], dtype=np.float32),
    )
    blas = build_flat_bvh(
        np.array([[1.0, 1.0, 1.0], [6.0, 1.0, 1.0]], dtype=np.float32),
        np.array([[3.0, 3.0, 3.0], [8.0, 3.0, 3.0]], dtype=np.float32),
        leaf_size=1,
    )
    hit = ray_pick_bvh(
        tlas,
        ray_origin=(12.0, 2.0, 2.0),
        ray_dir=(-1.0, 0.0, 0.0),
        blas_map={0: blas},
        instance_mesh_ids=np.array([0], dtype=np.int32),
    )
    assert hit is not None
    assert hit.instance_id == 0
    assert hit.primitive_id == 1  # closer to x=12 is [6, 8]


def test_frustum_box_select_crossing_vs_enclosed() -> None:
    bmin, bmax = _grid_aabbs(5, 5, spacing=10.0, half=2.0)
    tlas = build_flat_bvh(bmin, bmax, leaf_size=4)
    # Axis-aligned box x in [-1, 11], y in [-1, 11], z in [-5, 5]
    # Center (0,0) has x in [-2, 2] -> crosses x=-1; center (10,10) has x in [8, 12] -> crosses x=11
    planes = np.array(
        [
            [1.0, 0.0, 0.0, 1.0],   # x >= -1
            [-1.0, 0.0, 0.0, 11.0], # x <= 11
            [0.0, 1.0, 0.0, 1.0],   # y >= -1
            [0.0, -1.0, 0.0, 11.0], # y <= 11
            [0.0, 0.0, 1.0, 5.0],   # z >= -5
            [0.0, 0.0, -1.0, 5.0],  # z <= 5
        ],
        dtype=np.float32,
    )
    crossing = box_select_bvh(tlas, planes, fully_enclosed=False)
    enclosed = box_select_bvh(tlas, planes, fully_enclosed=True)
    assert crossing.tolist() == [0, 1, 5, 6]
    assert enclosed.size == 0
