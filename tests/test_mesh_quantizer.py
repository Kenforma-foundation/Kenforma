"""Tests for Octahedral 16-Bit Normal & 16-Bit AABB Vertex Quantizer."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu.mesh_quantizer import (
    decode_normals_oct,
    dequantize_positions_u16,
    encode_normals_oct,
    quantize_mesh,
)


def test_mesh_quantizer_achieves_3x_gpu_vram_reduction_and_sub_0_01mm_error() -> None:
    rng = np.random.default_rng(77)
    n_verts = 4000
    # 200 mm CAD part envelope
    pos = rng.uniform(-100.0, 100.0, size=(n_verts, 3)).astype(np.float32)
    raw_n = rng.standard_normal(size=(n_verts, 3)).astype(np.float32)
    nrm = raw_n / np.linalg.norm(raw_n, axis=1, keepdims=True)
    idx = rng.integers(0, n_verts, size=(2000, 3), dtype=np.uint32)

    qm = quantize_mesh(pos, nrm, idx, normal_bits=16)
    assert qm.positions_u16.dtype == np.uint16
    assert qm.normals_oct.dtype == np.int16
    assert qm.indices.dtype == np.uint16
    assert qm.vertex_compression_ratio > 3.0
    assert qm.gpu_compression_ratio > 2.8
    assert qm.raw_compression_ratio > 2.2
    assert qm.max_position_error_mm < 0.01
    assert qm.max_normal_error_deg < 0.02

    rec_p = dequantize_positions_u16(qm.positions_u16, qm.bbox_min, qm.bbox_max)
    assert np.allclose(rec_p, pos, atol=0.01)


def test_octahedral_normal_handles_both_hemispheres_and_poles() -> None:
    poles = np.array(
        [[0, 0, 1], [0, 0, -1], [1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0]],
        dtype=np.float32,
    )
    enc = encode_normals_oct(poles, bits=16)
    dec = decode_normals_oct(enc)
    assert np.allclose(dec, poles, atol=1e-4)

    with pytest.raises(ValueError, match="bits"):
        encode_normals_oct(poles, bits=12)
