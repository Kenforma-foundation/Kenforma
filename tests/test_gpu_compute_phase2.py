"""Tests for Wave 15 PR 3/3: GPU-Native Compute Phase 2 engineering kernels & bridges."""
from __future__ import annotations

import subprocess
import sys

import numpy as np
import pytest

from kenforma.analysis._gpu_clearance import analyze_assembly_clearance_gpu
from kenforma.fem._gpu_solver_bridge import solve_fem_stiffness_gpu
from kenforma.gpu._cuda_engineering_kernels import (
    benchmark_gpu_engineering_kernels,
    detect_jax_cuda,
    gpu_batch_clearance_aabb,
    gpu_pcg_solve,
    gpu_sdf_isosurface_extract,
)


def test_import_hygiene_zero_occ_qt_opengl() -> None:
    code = (
        "import sys; "
        "import kenforma.gpu._cuda_engineering_kernels, "
        "kenforma.fem._gpu_solver_bridge, "
        "kenforma.analysis._gpu_clearance; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden eager imports: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_fem_gpu_solver_bridge_matches_direct_solve_cpu_fallback() -> None:
    # 1D elastic bar with 32 nodes, fixed at node 0, axial tip load at node 31
    n = 32
    k_mat = np.zeros((n, n), dtype=np.float64)
    for i in range(n - 1):
        k_mat[i, i] += 100.0
        k_mat[i + 1, i + 1] += 100.0
        k_mat[i, i + 1] -= 100.0
        k_mat[i + 1, i] -= 100.0
    force = np.zeros((n,), dtype=np.float64)
    force[-1] = 250.0

    res = solve_fem_stiffness_gpu(k_mat, force, fixed_dofs=(0,), max_iter=400, tol=1e-9, use_gpu=False)
    assert res.converged is True
    assert res.backend == "numpy-cpu"
    assert res.displacements[0] == pytest.approx(0.0, abs=1e-12)

    # Exact reference with Dirichlet BC at node 0
    k_ref = k_mat.copy()
    k_ref[0, :] = 0.0
    k_ref[:, 0] = 0.0
    k_ref[0, 0] = 1.0
    u_ref = np.linalg.solve(k_ref, force)
    np.testing.assert_allclose(res.displacements, u_ref, atol=1e-6, rtol=1e-5)

    # Direct COO path parity
    nz_r, nz_c = np.nonzero(k_ref)
    pcg = gpu_pcg_solve(nz_r, nz_c, k_ref[nz_r, nz_c], np.diag(k_ref), force, max_iter=400, tol=1e-9, use_gpu=False)
    assert pcg.converged is True
    np.testing.assert_allclose(pcg.solution, u_ref, atol=1e-6, rtol=1e-5)


def test_gpu_clearance_bridge_detects_interference_and_near_miss_cpu_fallback() -> None:
    names = ["frame", "bracket", "bolt_head", "sensor"]
    mins = np.array(
        [
            [0.0, 0.0, 0.0],
            [8.0, 0.0, 0.0],    # overlaps frame by 2.0 mm in X -> clearance = -2.0
            [20.2, 0.0, 0.0],   # 0.2 mm gap from bracket [8..20] -> violation (< 0.5)
            [100.0, 0.0, 0.0],  # well separated
        ],
        dtype=np.float32,
    )
    maxs = np.array(
        [
            [10.0, 10.0, 10.0],
            [20.0, 10.0, 10.0],
            [25.0, 10.0, 10.0],
            [110.0, 10.0, 10.0],
        ],
        dtype=np.float32,
    )
    rep = analyze_assembly_clearance_gpu(names, mins, maxs, min_clearance_mm=0.5, use_gpu=False)
    assert rep.passed is False
    assert rep.interference_count == 1
    assert rep.violation_count == 2
    assert rep.global_min_clearance_mm == pytest.approx(-2.0, abs=1e-5)
    assert rep.violations[0].body_a == "frame"
    assert rep.violations[0].body_b == "bracket"
    assert rep.violations[0].is_interference is True
    assert rep.violations[1].clearance_mm == pytest.approx(0.2, abs=1e-5)
    assert rep.violations[1].is_interference is False

    # Batched non-overlapping check
    raw = gpu_batch_clearance_aabb(mins[:1], maxs[:1], mins[3:4], maxs[3:4], use_gpu=False)
    assert raw.global_min_clearance == pytest.approx(90.0, abs=1e-5)


def test_gpu_sdf_isosurface_extract_sphere_accuracy_cpu_fallback() -> None:
    n = 32
    lo, hi = -20.0, 20.0
    vs = (hi - lo) / (n - 1)
    lin = np.linspace(lo, hi, n, dtype=np.float32)
    gx, gy, gz = np.meshgrid(lin, lin, lin, indexing="ij")
    radius = 12.0
    sdf = (np.sqrt(gx * gx + gy * gy + gz * gz) - np.float32(radius)).astype(np.float32)

    iso = gpu_sdf_isosurface_extract(sdf, origin=(lo, lo, lo), voxel_size=vs, iso_level=0.0, use_gpu=False)
    assert iso.active_cell_count > 100
    assert iso.points.shape == (iso.active_cell_count, 3)
    assert iso.normals.shape == (iso.active_cell_count, 3)

    radii = np.linalg.norm(iso.points, axis=1)
    assert float(np.max(np.abs(radii - radius))) < 0.25 * vs
    radial_dirs = iso.points / np.maximum(radii[:, None], 1e-12)
    dots = np.sum(iso.normals * radial_dirs, axis=1)
    assert float(np.min(dots)) > 0.98


@pytest.mark.gpu
def test_live_cuda_engineering_kernels_steady_state_parity() -> None:
    has_gpu, _ = detect_jax_cuda()
    if not has_gpu:
        pytest.skip("CUDA GPU device not available")

    bench = benchmark_gpu_engineering_kernels(n_dof=2048, n_bodies=1024, sdf_res=128, n_iters=5, warmup=1)
    assert bench["is_gpu"] is True
    assert len(bench["kernels"]) == 3
    for entry in bench["kernels"]:
        assert entry["max_abs_err"] <= 1e-3, f"GPU parity error on {entry['kernel']}: {entry}"
        assert entry["steady_gpu_ms"] > 0.0
