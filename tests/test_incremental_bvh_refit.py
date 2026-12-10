"""Tests for O(K log N) Selective Bottom-Up Incremental BVH Refit."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.incremental_bvh_refit import IncrementalBvh


def test_selective_refit_touches_only_ancestors_and_maintains_invariant() -> None:
    rng = np.random.default_rng(131)
    n = 2048
    centers = rng.uniform(-500.0, 500.0, size=(n, 3)).astype(np.float32)
    bmin = centers - 2.0
    bmax = centers + 2.0

    bvh = IncrementalBvh(bmin, bmax, leaf_size=8, bloat_rebuild_threshold=1.5)
    ok0, msg0 = bvh.verify_bounds_invariant()
    assert ok0 is True and msg0 == "ok"

    # Move only 4 instances out of 2,048 by +20 mm in X
    moved = [0, 17, 512, 1024]
    stats = bvh.refit_instances(moved, bmin[moved] + np.array([20.0, 0.0, 0.0], dtype=np.float32), bmax[moved] + np.array([20.0, 0.0, 0.0], dtype=np.float32))
    assert stats.moved_instances == 4
    assert stats.leaves_updated <= 4
    assert stats.internal_nodes_updated < bvh.node_count // 4
    ok1, _ = bvh.verify_bounds_invariant()
    assert ok1 is True

    # Moving the same instances to identical bounds triggers 100% early-stops!
    same = bvh.refit_instances(moved, bmin[moved] + np.array([20.0, 0.0, 0.0], dtype=np.float32), bmax[moved] + np.array([20.0, 0.0, 0.0], dtype=np.float32))
    assert same.leaves_updated == 0
    assert same.internal_nodes_updated == 0
    assert same.early_stops >= 1


def test_huge_displacement_flags_bloat_rebuild_recommended() -> None:
    bmin = np.array([[i * 10.0, 0.0, 0.0] for i in range(32)], dtype=np.float32)
    bmax = bmin + 2.0
    bvh = IncrementalBvh(bmin, bmax, leaf_size=4, bloat_rebuild_threshold=1.5)
    stats = bvh.refit_instances([0], np.array([[5000.0, 5000.0, 5000.0]], dtype=np.float32), np.array([[5002.0, 5002.0, 5002.0]], dtype=np.float32))
    assert stats.rebuild_recommended is True
    assert stats.surface_area_bloat_ratio > 1.5
    assert bvh.verify_bounds_invariant()[0] is True


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="shape"):
        IncrementalBvh(np.zeros((4, 2)), np.ones((4, 2)))
    with pytest.raises(ValueError, match="leaf_size"):
        IncrementalBvh(np.zeros((4, 3)), np.ones((4, 3)), leaf_size=0)
