"""Tests for 100k-1M GPU/CUDA compute kernel scale benchmark and parity."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu._cuda_compute_kernels import (
    benchmark_gpu_vs_cpu_kernels,
    detect_compute_backend,
    gpu_batched_aabb_refit,
    gpu_hiz_mdi_cull,
    gpu_narrowband_sdf_boolean,
    gpu_quantize_mesh_16bit,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_benchmark_gpu_vs_cpu_kernels_schema_and_parity():
    res = benchmark_gpu_vs_cpu_kernels(n_instances=4_096, n_verts=16_384, sdf_res=16, backend="auto")
    assert res["backend"] in ("cupy", "jax", "torch", "numpy")
    assert "numpy" in res["available_backends"]
    assert res["scale"] == {
        "n_instances": 4_096,
        "n_verts": 16_384,
        "sdf_res": 16,
        "sdf_voxels": 4_096,
    }
    kernels = res["kernels"]
    assert len(kernels) == 4
    expected_names = {
        "batched_aabb_refit",
        "hiz_mdi_cull",
        "quantize_mesh_16bit",
        "narrowband_sdf_union",
    }
    assert {k["kernel"] for k in kernels} == expected_names
    for k in kernels:
        assert k["n_items"] > 0
        assert k["active_ms"] >= 0.0
        assert k["cpu_ms"] >= 0.0
        assert k["speedup_x"] > 0.0
        assert k["throughput_melems_s"] > 0.0
        tol = 1.0 if k["kernel"] == "quantize_mesh_16bit" else 1e-3
        assert k["max_abs_err"] <= tol


def test_benchmark_gpu_vs_cpu_kernels_numpy_baseline():
    res = benchmark_gpu_vs_cpu_kernels(n_instances=2_048, n_verts=8_192, sdf_res=16, backend="numpy")
    assert res["backend"] == "numpy"
    assert res["device"] == "cpu"
    assert res["is_gpu"] is False
    for k in res["kernels"]:
        assert k["active_backend"] == "numpy"
        assert k["speedup_x"] == 1.0
        assert k["max_abs_err"] == 0.0


def test_bench_scale_gpu_script_helper_rows():
    p = REPO_ROOT / "scripts" / "_bench_scale_gpu.py"
    spec = importlib.util.spec_from_file_location("_bench_scale_gpu_test", p)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    rows = mod.bench_gpu_compute_kernels(n_pairs=2_048, n_spheres=2_048, n_verts=8_192, sdf_grid=16)
    assert len(rows) == 4
    for r in rows:
        assert r["category"] == "GPU Compute Kernels"
        assert r["cold_ms"] >= 0.0
        assert "M-elems/s" in r["detail"]
        assert "backend=" in r["detail"]


@pytest.mark.gpu
def test_cuda_gpu_backend_exact_parity_at_scale():
    info = detect_compute_backend("auto")
    if not info.is_gpu:
        pytest.skip(f"No CUDA GPU backend active on this host (active={info.name})")

    rng = np.random.default_rng(77)
    lo = rng.uniform(-50.0, 40.0, size=(20_000, 3)).astype(np.float32)
    hi = lo + rng.uniform(0.5, 5.0, size=(20_000, 3)).astype(np.float32)
    li = np.arange(0, 20_000, 2, dtype=np.int64)
    pmin_g, pmax_g, _ = gpu_batched_aabb_refit(lo, hi, li, li + 1, backend=info.name)
    pmin_c, pmax_c, _ = gpu_batched_aabb_refit(lo, hi, li, li + 1, backend="numpy")
    np.testing.assert_allclose(pmin_g, pmin_c, atol=1e-5)
    np.testing.assert_allclose(pmax_g, pmax_c, atol=1e-5)

    centers = rng.uniform(-20.0, 20.0, size=(10_000, 3)).astype(np.float32)
    radii = rng.uniform(0.2, 1.5, size=(10_000,)).astype(np.float32)
    vp = np.diag(np.array([0.04, 0.04, 0.04, 1.0], dtype=np.float32))
    c_g = gpu_hiz_mdi_cull(centers, radii, vp, backend=info.name)
    c_c = gpu_hiz_mdi_cull(centers, radii, vp, backend="numpy")
    np.testing.assert_array_equal(c_g.visible_mask, c_c.visible_mask)

    pos = rng.uniform(-50.0, 50.0, size=(50_000, 3)).astype(np.float32)
    nrm = rng.normal(size=(50_000, 3)).astype(np.float32)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-6)
    q_g = gpu_quantize_mesh_16bit(pos, nrm, backend=info.name)
    q_c = gpu_quantize_mesh_16bit(pos, nrm, backend="numpy")
    assert int(np.max(np.abs(q_g.quantized_positions.astype(np.int32) - q_c.quantized_positions.astype(np.int32)))) <= 1

    sa = rng.uniform(-5.0, 5.0, size=(32, 32, 32)).astype(np.float32)
    sb = rng.uniform(-5.0, 5.0, size=(32, 32, 32)).astype(np.float32)
    out_g, _ = gpu_narrowband_sdf_boolean(sa, sb, op="union", band_width=3.0, smooth_k=0.5, backend=info.name)
    out_c, _ = gpu_narrowband_sdf_boolean(sa, sb, op="union", band_width=3.0, smooth_k=0.5, backend="numpy")
    np.testing.assert_allclose(out_g, out_c, atol=1e-5)
