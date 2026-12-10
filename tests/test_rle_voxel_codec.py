"""Unit tests for RLE + delta-varint sparse voxel/SDF codec."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.rle_voxel_codec import decode_voxel_grid_rle, encode_voxel_grid_rle


def test_rle_codec_integer_lossless_roundtrip() -> None:
    grid = np.zeros((32, 32, 32), dtype=np.int32)
    grid[10:20, 12:18, 14:22] = 7
    grid[15, 15, 15] = -42

    pkt = encode_voxel_grid_rle(grid)
    assert pkt.compression_ratio > 20.0
    restored = decode_voxel_grid_rle(pkt.payload)
    assert restored.dtype == np.int32
    np.testing.assert_array_equal(restored, grid)


def test_rle_codec_sparse_narrow_band_sdf_exceeds_15x() -> None:
    n = 64
    axis = np.linspace(-16.0, 16.0, n, dtype=np.float32)
    x, y, z = np.meshgrid(axis, axis, axis, indexing="ij")
    sdf = np.sqrt(x * x + y * y + z * z) - 10.0
    # Clamp outside narrow band [-1.0, 1.0] (standard sparse SDF representation)
    clamped = np.clip(sdf, -1.0, 1.0).astype(np.float32)

    pkt = encode_voxel_grid_rle(clamped, quant_step=0.05)
    assert pkt.shape == (64, 64, 64)
    assert pkt.compression_ratio > 15.0

    restored = decode_voxel_grid_rle(pkt.payload)
    assert restored.dtype == np.float32
    assert restored.shape == (64, 64, 64)
    max_err = float(np.max(np.abs(restored - clamped)))
    assert max_err <= 0.0251


def test_rle_codec_empty_and_validation() -> None:
    empty = np.empty((0, 4, 4), dtype=np.int32)
    pkt = encode_voxel_grid_rle(empty)
    assert decode_voxel_grid_rle(pkt.payload).shape == (0, 4, 4)

    with pytest.raises(ValueError):
        encode_voxel_grid_rle(np.zeros((4, 4)))
    with pytest.raises(ValueError):
        decode_voxel_grid_rle(b"BADMAG" + b"\x00" * 40)
