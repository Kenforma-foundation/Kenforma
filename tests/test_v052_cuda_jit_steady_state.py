"""Tests for Wave 13A steady-state @jax.jit device-resident GPU kernels."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

from kenforma.gpu._cuda_compute_kernels import (
    benchmark_gpu_steady_state,
    detect_compute_backend,
)

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_benchmark_gpu_steady_state_schema_and_parity():
    """Verify steady-state benchmark returns all 4 kernels with valid parity & schema."""
    res = benchmark_gpu_steady_state(
        n_instances=4_096,
        n_verts=16_384,
        sdf_res=16,
        n_iters=3,
        warmup=1,
        backend="auto",
    )
    assert res["backend"] in ("jax_jit", "cupy", "jax", "torch", "numpy")
    assert "numpy" in res["available_backends"]
    assert res["n_iters"] == 3
    assert res["warmup"] == 1
    assert res["scale"] == {
        "n_instances": 4_096,
        "n_verts": 16_384,
        "sdf_res": 16,
        "sdf_voxels": 4_096,
    }
    kernels = res["kernels"]
    assert len(kernels) == 4
    assert {k["kernel"] for k in kernels} == {
        "aabb_refit",
        "hiz_mdi_cull",
        "quantize_mesh_16bit",
        "narrowband_sdf_boolean",
    }
    for k in kernels:
        assert k["n_items"] > 0
        assert k["steady_gpu_ms"] >= 0.0
        assert k["cpu_ms"] >= 0.0
        assert k["speedup_x"] > 0.0
        assert k["throughput_melems_s"] > 0.0
        tol = 1.0 if k["kernel"] == "quantize_mesh_16bit" else 1e-4
        assert k["max_abs_err"] <= tol


def test_benchmark_gpu_steady_state_cpu_numpy_baseline():
    """Explicit backend='numpy' runs CPU baseline with exact 0.0 error and 1.0x speedup."""
    res = benchmark_gpu_steady_state(
        n_instances=2_048,
        n_verts=8_192,
        sdf_res=16,
        n_iters=2,
        backend="numpy",
    )
    assert res["backend"] == "numpy"
    assert res["is_gpu"] is False
    for k in res["kernels"]:
        assert k["active_backend"] == "numpy"
        assert k["speedup_x"] == 1.0
        assert k["max_abs_err"] == 0.0


def test_bench_scale_gpu_steady_state_helper_rows():
    """Verify scripts/_bench_scale_gpu.py bench_gpu_steady_state_kernels emits 4 rows."""
    p = REPO_ROOT / "scripts" / "_bench_scale_gpu.py"
    spec = importlib.util.spec_from_file_location("_bench_scale_gpu_jit_test", p)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    rows = mod.bench_gpu_steady_state_kernels(
        n_instances=2_048,
        n_verts=8_192,
        sdf_res=16,
        n_iters=2,
    )
    assert len(rows) == 4
    for r in rows:
        assert r["category"] == "GPU Steady-State JIT Kernels"
        assert r["cold_ms"] >= 0.0
        assert "M-elems/s" in r["detail"]
        assert "backend=" in r["detail"]


@pytest.mark.gpu
def test_cuda_jax_jit_steady_state_100k_1m_128_parity():
    """Live CUDA steady-state @jax.jit benchmark at 100k / 1M / 128^3 scale."""
    info = detect_compute_backend("auto")
    if not (info.name == "jax" and info.is_gpu):
        pytest.skip(f"JAX CUDA GPU backend not active on this host (active={info.name}, gpu={info.is_gpu})")

    res = benchmark_gpu_steady_state(
        n_instances=100_000,
        n_verts=1_000_000,
        sdf_res=128,
        n_iters=10,
        warmup=1,
        backend="jax",
    )
    assert res["is_gpu"] is True
    assert res["backend"] == "jax_jit"
    by_name = {k["kernel"]: k for k in res["kernels"]}
    assert by_name["aabb_refit"]["max_abs_err"] <= 1e-4
    assert by_name["hiz_mdi_cull"]["max_abs_err"] <= 1e-4
    assert by_name["quantize_mesh_16bit"]["max_abs_err"] <= 1.0
    assert by_name["narrowband_sdf_boolean"]["max_abs_err"] <= 1e-4
