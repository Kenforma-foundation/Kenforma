"""Unit tests for vectorized 3-axis Sweep-and-Prune + SIMD AABB sweeper."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.assembly.simd_aabb_sweeper import (
    choose_best_sweep_axis,
    sweep_and_prune_aabb_overlaps,
)


def _brute_force_overlaps(lo: np.ndarray, hi: np.ndarray) -> set[tuple[int, int]]:
    n = lo.shape[0]
    hits: set[tuple[int, int]] = set()
    for i in range(n):
        for j in range(i + 1, n):
            if np.all(lo[i] <= hi[j]) and np.all(hi[i] >= lo[j]):
                hits.add((i, j))
    return hits


def test_sap_matches_brute_force_exactly() -> None:
    rng = np.random.default_rng(142)
    centers = rng.uniform(-25.0, 25.0, size=(250, 3))
    extents = rng.uniform(0.5, 3.0, size=(250, 3))
    lo = centers - extents
    hi = centers + extents

    report = sweep_and_prune_aabb_overlaps(lo, hi)
    expected = _brute_force_overlaps(lo, hi)
    actual = {(int(r[0]), int(r[1])) for r in report.pairs}
    assert actual == expected
    assert report.overlap_count == len(expected)
    assert report.n_boxes == 250


def test_sap_100k_sparse_boxes_and_padding() -> None:
    n = 100_000
    x = np.arange(n, dtype=np.float64) * 10.0
    lo = np.column_stack((x, np.zeros(n), np.zeros(n)))
    hi = lo + np.array([2.0, 2.0, 2.0])
    # Force exactly 2 overlaps on box 100 <-> 101 and 50000 <-> 50001
    hi[100, 0] = lo[101, 0] + 0.5
    hi[50_000, 0] = lo[50_001, 0] + 0.5

    assert choose_best_sweep_axis(lo, hi) == 0
    rep = sweep_and_prune_aabb_overlaps(lo, hi)
    assert rep.sweep_axis == 0
    assert rep.pairs.tolist() == [[100, 101], [50_000, 50_001]]

    # Padding of 4.0 bridges the 8.0 gap between every adjacent pair
    rep_pad = sweep_and_prune_aabb_overlaps(lo[:10], hi[:10], padding=4.0)
    assert rep_pad.overlap_count == 9


def test_sap_edge_cases_and_validation() -> None:
    rep0 = sweep_and_prune_aabb_overlaps(np.empty((0, 3)), np.empty((0, 3)))
    assert rep0.overlap_count == 0

    with pytest.raises(ValueError):
        sweep_and_prune_aabb_overlaps(np.zeros((4, 2)), np.ones((4, 2)))
    with pytest.raises(ValueError):
        sweep_and_prune_aabb_overlaps(np.zeros((4, 3)), np.ones((4, 3)), padding=-1.0)
