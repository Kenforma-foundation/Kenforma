"""Tests for O(N) Spatial-Hash & Sweep-and-Prune Broadphase Clash Detector."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.assembly.spatial_hash_broadphase import (
    spatial_hash_broadphase,
    sweep_and_prune_broadphase,
)


def test_spatial_hash_and_sap_agree_on_exact_overlapping_pairs() -> None:
    bmin = np.array(
        [
            [0.0, 0.0, 0.0],
            [1.5, 0.0, 0.0],   # overlaps 0
            [10.0, 0.0, 0.0],  # disjoint
            [11.0, 1.0, 0.0],  # overlaps 2
            [50.0, 50.0, 50.0],
        ],
        dtype=np.float32,
    )
    bmax = bmin + np.array([2.0, 2.0, 2.0], dtype=np.float32)

    sh = spatial_hash_broadphase(bmin, bmax, cell_size=4.0)
    sap = sweep_and_prune_broadphase(bmin, bmax)
    assert sh.pairs.tolist() == [[0, 1], [2, 3]]
    assert sap.pairs.tolist() == [[0, 1], [2, 3]]
    assert sh.pair_count == 2


def test_broadphase_scales_cleanly_on_large_sparse_assembly() -> None:
    # 20,000 non-overlapping parts spaced on a 3D lattice + 5 injected clashes
    n = 20_000
    idx = np.arange(n, dtype=np.float32)
    x = (idx % 100) * 10.0
    y = ((idx // 100) % 100) * 10.0
    z = (idx // 10_000) * 10.0
    bmin = np.column_stack((x, y, z))
    bmax = bmin + 2.0
    # Inject 5 intentional overlaps
    for k in range(5):
        bmin[k * 2 + 1] = bmin[k * 2] + 0.5
        bmax[k * 2 + 1] = bmin[k * 2 + 1] + 2.0

    res = spatial_hash_broadphase(bmin, bmax, cell_size=4.0)
    assert res.part_count == n
    assert res.pair_count == 5
    assert res.pairs.tolist() == [[0, 1], [2, 3], [4, 5], [6, 7], [8, 9]]


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="shape"):
        spatial_hash_broadphase(np.zeros((2, 2)), np.ones((2, 2)))
    with pytest.raises(ValueError, match="positive"):
        spatial_hash_broadphase(np.zeros((3, 3)), np.ones((3, 3)), cell_size=0.0)
