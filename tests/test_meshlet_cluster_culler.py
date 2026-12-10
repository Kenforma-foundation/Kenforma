"""Tests for 64-Triangle Meshlet Decomposition, Normal-Cone Culling & LOD DAG."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.meshlet_cluster_culler import (
    build_lod_dag_clusters,
    cull_meshlet_clusters,
    decompose_meshlets,
)


def _planar_grid_mesh(nx: int = 16, ny: int = 16, normal_sign: float = 1.0):
    xs = np.linspace(-10.0, 10.0, nx + 1, dtype=np.float32)
    ys = np.linspace(-10.0, 10.0, ny + 1, dtype=np.float32)
    gx, gy = np.meshgrid(xs, ys, indexing="ij")
    verts = np.stack((gx, gy, np.zeros_like(gx)), axis=-1).reshape(-1, 3)
    tris = []
    stride = ny + 1
    for i in range(nx):
        for j in range(ny):
            a = i * stride + j
            b = (i + 1) * stride + j
            c = (i + 1) * stride + (j + 1)
            d = i * stride + (j + 1)
            if normal_sign > 0.0:
                tris.append([a, b, c])
                tris.append([a, c, d])
            else:
                tris.append([a, c, b])
                tris.append([a, d, c])
    return verts, np.asarray(tris, dtype=np.int32)


def test_meshlet_decomposition_caps_at_64_tris_and_backface_culls() -> None:
    verts, tris = _planar_grid_mesh(16, 16, normal_sign=1.0)  # 512 tris -> 8 meshlets
    clusters = decompose_meshlets(verts, tris, max_tris_per_meshlet=64, cluster_error_mm=0.01)
    assert clusters.meshlet_count == 8
    sizes = np.diff(clusters.meshlet_offsets)
    assert int(sizes.max()) <= 64
    assert int(sizes.sum()) == 512

    # Camera at +Z looking toward -Z sees +Z front-facing normals -> all 8 visible
    front = cull_meshlet_clusters(clusters, camera_pos=(0.0, 0.0, 100.0), max_sse_px=5.0)
    assert front.visible_meshlet_ids.size == 8
    assert front.culled_normal_cone == 0
    assert front.visible_triangles == 512

    # Camera at -Z looking toward +Z sees backfaces -> normal-cone culls all 8!
    back = cull_meshlet_clusters(clusters, camera_pos=(0.0, 0.0, -100.0), max_sse_px=5.0)
    assert back.culled_normal_cone == 8
    assert back.visible_meshlet_ids.size == 0


def test_lod_dag_selects_fine_near_and_coarse_far() -> None:
    v_fine, t_fine = _planar_grid_mesh(8, 8)
    v_coarse, t_coarse = _planar_grid_mesh(2, 2)
    c_fine = decompose_meshlets(v_fine, t_fine, lod_level=0, cluster_error_mm=0.02, parent_error_mm=0.5)
    c_coarse = decompose_meshlets(v_coarse, t_coarse, lod_level=1, cluster_error_mm=0.5, parent_error_mm=float("inf"))
    dag = build_lod_dag_clusters([c_fine, c_coarse])

    near = cull_meshlet_clusters(dag, camera_pos=(0.0, 0.0, 100.0), max_sse_px=1.5)
    far = cull_meshlet_clusters(dag, camera_pos=(0.0, 0.0, 5000.0), max_sse_px=1.5)
    assert np.all(dag.lod_levels[near.visible_meshlet_ids] == 0)
    assert np.all(dag.lod_levels[far.visible_meshlet_ids] == 1)


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="max_tris_per_meshlet"):
        decompose_meshlets(np.zeros((3, 3)), np.zeros((1, 3), dtype=np.int32), max_tris_per_meshlet=0)
