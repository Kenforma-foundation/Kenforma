"""Tests for Content-Addressed Solved-Cluster Memoization Cache."""

from __future__ import annotations

from typing import List
import numpy as np
import pytest

from kenforma.solver.cluster_memo_cache import (
    ClusterConstraintDesc,
    SketchCluster,
    SketchClusterMemoCache,
    partition_sketch_clusters,
)


def test_cluster_memo_reuses_unchanged_clusters_during_drag() -> None:
    # 5 independent 2-point horizontal segments (10 points total, 5 clusters)
    def _build_cons(drag_len: float) -> List[ClusterConstraintDesc]:
        out: List[ClusterConstraintDesc] = []
        for k in range(5):
            a, b = 2 * k, 2 * k + 1
            length = drag_len if k == 2 else 10.0
            out.append(ClusterConstraintDesc("fix", (a,), (k * 20.0, 0.0)))
            out.append(ClusterConstraintDesc("distance", (a, b), (length,)))
        return out

    init = np.zeros((10, 2), dtype=np.float64)
    solved_calls: List[int] = []

    def _dummy_solver(cl: SketchCluster, _local: np.ndarray) -> np.ndarray:
        solved_calls.append(cl.cluster_id)
        x0 = cl.constraints[0].params[0]
        d = cl.constraints[1].params[0]
        return np.array([[x0, 0.0], [x0 + d, 0.0]], dtype=np.float64)

    cache = SketchClusterMemoCache(max_entries=128)
    r1 = cache.solve_with_memo(init, _build_cons(10.0), _dummy_solver)
    assert r1.cluster_count == 5
    assert r1.cache_hits == 0
    assert r1.cache_misses == 5

    # Drag only cluster 2 length from 10.0 -> 14.0 -> 4/5 clusters hit cache in O(1)!
    solved_calls.clear()
    r2 = cache.solve_with_memo(init, _build_cons(14.0), _dummy_solver)
    assert r2.cache_hits == 4
    assert r2.cache_misses == 1
    assert r2.hit_rate == pytest.approx(0.8)
    assert solved_calls == [2]
    assert r2.positions[5, 0] == pytest.approx(40.0 + 14.0)


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="n_points"):
        partition_sketch_clusters(0, [])
    with pytest.raises(ValueError, match="max_entries"):
        SketchClusterMemoCache(max_entries=0)
