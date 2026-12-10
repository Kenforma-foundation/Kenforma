"""Tests for Narrow-Band Sparse Octree SDF Grid (>10x Memory Reduction)."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.sparse_octree_sdf import (
    build_sparse_octree_sdf,
    query_sparse_octree,
)


def _sphere_sdf(pts: np.ndarray) -> np.ndarray:
    return np.linalg.norm(pts, axis=1) - 10.0


def test_sparse_octree_sdf_achieves_10x_memory_reduction_and_accurate_band_query() -> None:
    # 128^3 dense grid = 2,097,152 voxels (8 MB) vs narrow-band sparse octree (>15x reduction)
    octree = build_sparse_octree_sdf(_sphere_sdf, (-16.0, -16.0, -16.0), (16.0, 16.0, 16.0), max_depth=7, band_voxels=0.75)
    assert octree.grid_res == 128
    assert octree.leaf_count > 1000
    assert octree.memory_reduction_ratio > 10.0

    # Query points near the sphere surface (r=10) hit the narrow band accurately
    q_pts = np.array(
        [
            [10.0, 0.0, 0.0],   # on surface -> ~0
            [0.0, 0.0, 0.0],    # deep interior -> pruned (default inf)
            [15.5, 15.5, 15.5], # far exterior -> pruned (default inf)
        ],
        dtype=np.float32,
    )
    vals = query_sparse_octree(octree, q_pts)
    assert abs(float(vals[0])) < 0.6
    assert np.isinf(vals[1])
    assert np.isinf(vals[2])


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="max_depth"):
        build_sparse_octree_sdf(_sphere_sdf, (-1, -1, -1), (1, 1, 1), max_depth=0)
    with pytest.raises(ValueError, match="bounds_max"):
        build_sparse_octree_sdf(_sphere_sdf, (1, 1, 1), (0, 0, 0), max_depth=3)
