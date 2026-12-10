"""Tests for Vectorized Möller-Trumbore Batch Ray-Triangle Intersection."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.ray_triangle_simd import (
    intersect_ray_triangles,
    intersect_rays_triangles_batch,
    triangles_from_indexed_mesh,
)


def _two_stacked_quads():
    # Quad 0 at z=5 (facing +Z), Quad 1 at z=15 (facing +Z)
    verts = np.array(
        [
            [-2, -2, 5], [2, -2, 5], [2, 2, 5], [-2, 2, 5],
            [-2, -2, 15], [2, -2, 15], [2, 2, 15], [-2, 2, 15],
        ],
        dtype=np.float32,
    )
    idx = np.array([[0, 1, 2], [0, 2, 3], [4, 5, 6], [4, 6, 7]], dtype=np.int32)
    return triangles_from_indexed_mesh(verts, idx)


def test_single_ray_hits_closest_triangle_and_backface_culls() -> None:
    v0, v1, v2 = _two_stacked_quads()
    # Ray from (0.5, 0.2, 0.0) along +Z hits interior of z=5 quad first (1 tri per quad -> 2 hits)
    hit = intersect_ray_triangles((0.5, 0.2, 0.0), (0.0, 0.0, 1.0), v0, v1, v2, backface_cull=False)
    assert hit.hit is True
    assert hit.t == pytest.approx(5.0, abs=1e-5)
    assert hit.total_hits == 2
    assert hit.hit_point == pytest.approx((0.5, 0.2, 5.0), abs=1e-5)

    # With backface_cull=True, ray along +Z sees backfaces -> miss; ray from z=25 along -Z hits z=15!
    miss_bf = intersect_ray_triangles((0.5, 0.2, 0.0), (0.0, 0.0, 1.0), v0, v1, v2, backface_cull=True)
    assert miss_bf.hit is False
    hit_front = intersect_ray_triangles((0.5, 0.2, 25.0), (0.0, 0.0, -1.0), v0, v1, v2, backface_cull=True)
    assert hit_front.hit is True
    assert hit_front.t == pytest.approx(10.0, abs=1e-5)


def test_batch_rays_vs_triangles() -> None:
    v0, v1, v2 = _two_stacked_quads()
    origins = np.array([[0.0, 0.0, 0.0], [10.0, 0.0, 0.0], [0.5, 0.5, 25.0]], dtype=np.float32)
    dirs = np.array([[0.0, 0.0, 1.0], [0.0, 0.0, 1.0], [0.0, 0.0, -1.0]], dtype=np.float32)
    res = intersect_rays_triangles_batch(origins, dirs, v0, v1, v2)
    assert res.hit_mask.tolist() == [True, False, True]
    assert float(res.t_values[0]) == pytest.approx(5.0, abs=1e-5)
    assert float(res.t_values[2]) == pytest.approx(10.0, abs=1e-5)
    assert int(res.triangle_indices[1]) == -1
