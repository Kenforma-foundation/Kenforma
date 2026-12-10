"""Unit tests for 30-bit Morton encoder and 8-bit LSD radix sorter."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.morton_radix_sorter import (
    encode_morton_3d,
    expand_bits_10,
    lsd_radix_sort_uint32,
    sort_points_morton,
)


def test_expand_bits_10_known_patterns() -> None:
    arr = np.array([0, 1, 2, 3, 1023], dtype=np.uint32)
    out = expand_bits_10(arr)
    assert out.tolist() == [0, 1, 8, 9, 0x09249249]


def test_morton_encode_and_radix_sort_exact_stability() -> None:
    rng = np.random.default_rng(141)
    pts = rng.uniform(-50.0, 50.0, size=(50_000, 3))
    codes, lo, hi = encode_morton_3d(pts)
    assert codes.dtype == np.uint32
    assert codes.shape == (50_000,)
    assert np.all(lo <= hi)

    sorted_codes, sorted_idx, passes = lsd_radix_sort_uint32(codes, bits=30)
    expected_idx = np.argsort(codes, kind="stable").astype(np.int32)
    np.testing.assert_array_equal(sorted_codes, codes[expected_idx])
    np.testing.assert_array_equal(sorted_idx, expected_idx)
    assert 1 <= passes <= 4


def test_sort_points_morton_large_batch_and_edge_cases() -> None:
    rng = np.random.default_rng(2026)
    pts = rng.uniform(0.0, 100.0, size=(200_000, 3)).astype(np.float32)
    res = sort_points_morton(pts)
    assert res.n_points == 200_000
    assert np.all(res.sorted_codes[:-1] <= res.sorted_codes[1:])
    assert res.sorted_indices.shape == (200_000,)

    empty = sort_points_morton(np.empty((0, 3), dtype=np.float64))
    assert empty.n_points == 0
    assert empty.radix_passes == 0

    with pytest.raises(ValueError):
        encode_morton_3d(np.zeros((10, 2)))
