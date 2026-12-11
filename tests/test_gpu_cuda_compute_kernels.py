"""Tests for GPU/CUDA compute kernels and FirstPaintGpuPipeline telemetry."""
from __future__ import annotations

import numpy as np
import pytest

from kenforma.gpu._cuda_compute_kernels import (
    ComputeBackendInfo,
    detect_compute_backend,
    gpu_batched_aabb_refit,
    gpu_dequantize_mesh_16bit,
    gpu_hiz_mdi_cull,
    gpu_narrowband_sdf_boolean,
    gpu_quantize_mesh_16bit,
)
from kenforma.gpu.first_paint_lod import (
    FirstPaintGpuPipeline,
    first_paint_leaf_pack,
)


def _ortho_view_proj() -> np.ndarray:
    """Identity orthographic view-projection covering [-1, 1]^3."""
    return np.eye(4, dtype=np.float32)


def test_detect_compute_backend_auto_and_numpy():
    info_auto = detect_compute_backend("auto")
    assert isinstance(info_auto, ComputeBackendInfo)
    assert info_auto.name in ("cupy", "jax", "torch", "numpy")
    assert "numpy" in info_auto.available_backends

    info_np = detect_compute_backend("numpy")
    assert info_np.name == "numpy"
    assert info_np.device == "cpu"
    assert info_np.is_gpu is False

    with pytest.raises(ValueError, match="Unsupported compute backend"):
        detect_compute_backend("vulkan_fake")


def test_batched_aabb_refit_parity_and_telemetry():
    rng = np.random.default_rng(42)
    lo = rng.uniform(-10.0, 0.0, size=(64, 3)).astype(np.float32)
    hi = lo + rng.uniform(0.5, 5.0, size=(64, 3)).astype(np.float32)
    left = np.arange(0, 64, 2, dtype=np.int64)
    right = np.arange(1, 64, 2, dtype=np.int64)

    ref_min = np.minimum(lo[left], lo[right])
    ref_max = np.maximum(hi[left], hi[right])

    for backend in ("numpy", "auto"):
        out_min, out_max, tel = gpu_batched_aabb_refit(
            lo, hi, left, right, backend=backend
        )
        np.testing.assert_allclose(out_min, ref_min, atol=1e-6)
        np.testing.assert_allclose(out_max, ref_max, atol=1e-6)
        assert tel.kernel == "batched_aabb_refit"
        assert tel.n_items == 32
        assert tel.elapsed_ms >= 0.0


def test_hiz_mdi_cull_frustum_and_occlusion_parity():
    vp = _ortho_view_proj()
    centers = np.array(
        [
            [0.0, 0.0, 0.2],   # inside frustum, near
            [0.0, 0.0, 0.9],   # inside frustum, far (occluded by depth=0.3)
            [5.0, 0.0, 0.2],   # outside frustum
            [-0.5, 0.5, 0.1],  # inside frustum, near
        ],
        dtype=np.float32,
    )
    radii = np.array([0.05, 0.05, 0.1, 0.05], dtype=np.float32)

    res_no_hiz = gpu_hiz_mdi_cull(centers, radii, vp, backend="auto")
    assert res_no_hiz.frustum_survivors == 3
    assert res_no_hiz.hiz_survivors == 3
    assert res_no_hiz.used_hiz is False
    assert set(res_no_hiz.visible_indices.tolist()) == {0, 1, 3}
    assert res_no_hiz.telemetry.kernel == "hiz_mdi_cull"
    assert res_no_hiz.telemetry.n_items == 4

    depth = np.full((16, 16), 0.3, dtype=np.float32)
    res_hiz = gpu_hiz_mdi_cull(centers, radii, vp, hiz_depth=depth, backend="auto")
    res_hiz_np = gpu_hiz_mdi_cull(centers, radii, vp, hiz_depth=depth, backend="numpy")
    assert res_hiz.used_hiz is True
    assert res_hiz.frustum_survivors == 3
    assert res_hiz.hiz_survivors == 2
    assert set(res_hiz.visible_indices.tolist()) == {0, 3}
    np.testing.assert_array_equal(res_hiz.visible_indices, res_hiz_np.visible_indices)

    empty = gpu_hiz_mdi_cull(
        np.zeros((0, 3), dtype=np.float32),
        np.zeros((0,), dtype=np.float32),
        vp,
    )
    assert empty.hiz_survivors == 0
    assert empty.visible_indices.size == 0


def test_quantize_dequantize_mesh_16bit_roundtrip():
    rng = np.random.default_rng(7)
    positions = rng.uniform(-25.0, 50.0, size=(256, 3)).astype(np.float32)
    raw_normals = rng.normal(size=(256, 3)).astype(np.float32)
    normals = raw_normals / np.linalg.norm(raw_normals, axis=1, keepdims=True)

    qbuf = gpu_quantize_mesh_16bit(positions, normals, backend="auto")
    assert qbuf.quantized_positions.dtype == np.uint16
    assert qbuf.oct_normals.dtype == np.int16
    assert qbuf.compression_ratio > 2.0
    assert qbuf.telemetry.kernel == "quantize_mesh_16bit"
    assert qbuf.telemetry.n_items == 256

    rec_pos, rec_nrm, dtel = gpu_dequantize_mesh_16bit(
        qbuf.quantized_positions,
        qbuf.bbox_min,
        qbuf.bbox_max,
        qbuf.oct_normals,
        backend="auto",
    )
    assert dtel.kernel == "dequantize_mesh_16bit"
    assert dtel.n_items == 256
    np.testing.assert_allclose(rec_pos, positions, atol=2e-3)
    dots = np.sum(rec_nrm * normals, axis=1)
    assert float(np.min(dots)) > 0.999

    empty_q = gpu_quantize_mesh_16bit(
        np.zeros((0, 3), dtype=np.float32),
        np.zeros((0, 3), dtype=np.float32),
    )
    assert empty_q.quantized_positions.shape == (0, 3)


def test_narrowband_sdf_boolean_ops_and_clamping():
    x = np.linspace(-2.0, 2.0, 33, dtype=np.float32)
    gx, gy = np.meshgrid(x, x, indexing="ij")
    sdf_a = np.sqrt((gx + 0.5) ** 2 + gy ** 2) - 1.0
    sdf_b = np.sqrt((gx - 0.5) ** 2 + gy ** 2) - 1.0

    u, tel_u = gpu_narrowband_sdf_boolean(sdf_a, sdf_b, "union", backend="auto")
    np.testing.assert_allclose(u, np.minimum(sdf_a, sdf_b), atol=1e-6)
    assert tel_u.kernel == "narrowband_sdf_union"

    d, tel_d = gpu_narrowband_sdf_boolean(sdf_a, sdf_b, "difference", backend="auto")
    np.testing.assert_allclose(d, np.maximum(sdf_a, -sdf_b), atol=1e-6)
    assert tel_d.kernel == "narrowband_sdf_difference"

    inter, tel_i = gpu_narrowband_sdf_boolean(
        sdf_a, sdf_b, "intersection", band_width=0.5, backend="auto"
    )
    np.testing.assert_allclose(
        inter, np.clip(np.maximum(sdf_a, sdf_b), -0.5, 0.5), atol=1e-6
    )
    assert tel_i.kernel == "narrowband_sdf_intersection"

    smooth_u, _ = gpu_narrowband_sdf_boolean(
        sdf_a, sdf_b, "union", smooth_k=0.25, backend="auto"
    )
    assert float(np.min(smooth_u)) <= float(np.min(u)) + 1e-6

    with pytest.raises(ValueError, match="Unsupported SDF boolean op"):
        gpu_narrowband_sdf_boolean(sdf_a, sdf_b, "xor")
    with pytest.raises(ValueError, match="SDF shape mismatch"):
        gpu_narrowband_sdf_boolean(sdf_a, sdf_b[:10, :10], "union")


def test_first_paint_gpu_pipeline_reports_compute_backend_telemetry():
    pack = first_paint_leaf_pack(32)
    pipe = FirstPaintGpuPipeline.from_leaf_pack(pack)
    assert pipe.compute_backend_info.name in ("cupy", "jax", "torch", "numpy")

    new_min = pack.mins[:4] + 0.1
    new_max = pack.maxs[:4] + 0.1
    pipe.refit_moved_instances([0, 1, 2, 3], new_min, new_max)
    pipe.cull_frame(_ortho_view_proj())

    tel = pipe.telemetry()
    assert tel.n_instances == 32
    assert tel.refit_calls == 1
    assert tel.compute_backend == pipe.compute_backend_info.name
    assert tel.compute_device == pipe.compute_backend_info.device
    assert tel.compute_is_gpu == pipe.compute_backend_info.is_gpu
    assert tel.last_refit_ms >= 0.0
    assert tel.last_cull_ms >= 0.0
