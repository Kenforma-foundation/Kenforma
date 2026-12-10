"""Tests for Screen-Space 16x16 Tiled Frustum Binner."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.tiled_frustum_binner import bin_aabbs_to_screen_tiles


def _ortho_vp() -> np.ndarray:
    # Maps x, y in [-16, 16], z in [-10, 10] to NDC [-1, 1]
    m = np.eye(4, dtype=np.float32)
    m[0, 0] = 1.0 / 16.0
    m[1, 1] = 1.0 / 16.0
    m[2, 2] = 1.0 / 10.0
    return m


def test_tiled_frustum_binner_places_instances_in_exact_16x16_tiles() -> None:
    vp = _ortho_vp()
    # In [-16, 16] with 16 tiles, each tile spans 2.0 units: tile 0 is [-16,-14), tile 15 is [14,16]
    bmin = np.array(
        [
            [-15.5, -15.5, 0.0],  # tile (0, 0)
            [14.5, 14.5, 0.0],    # tile (15, 15)
            [-0.5, -0.5, 0.0],    # spans center tiles (7..8, 7..8)
            [50.0, 50.0, 0.0],    # off-screen -> culled
        ],
        dtype=np.float32,
    )
    bmax = bmin + np.array([1.0, 1.0, 1.0], dtype=np.float32)

    bins = bin_aabbs_to_screen_tiles(bmin, bmax, vp, tile_cols=16, tile_rows=16)
    assert bins.total_instances == 4
    assert bins.visible_instances == 3
    assert bins.instances_in_tile(0, 0).tolist() == [0]
    assert bins.instances_in_tile(15, 15).tolist() == [1]
    assert 2 in bins.instances_in_tile(7, 7).tolist()
    assert 2 in bins.instances_in_tile(8, 8).tolist()
    assert bins.non_empty_tiles == 6


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="view_proj"):
        bin_aabbs_to_screen_tiles(np.zeros((2, 3)), np.ones((2, 3)), np.eye(3))
    with pytest.raises(ValueError, match="tile_cols"):
        bin_aabbs_to_screen_tiles(np.zeros((2, 3)), np.ones((2, 3)), np.eye(4), tile_cols=0)
