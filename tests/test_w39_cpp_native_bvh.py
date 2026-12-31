"""Wave 39 Phase 1A tests: C++20 + OpenMP native core & AABB/BVH broadphase."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma._native import (
    aabb_overlap_pairs_native,
    is_native_available,
    native_info,
    reset_native_cache,
)
from kenforma.assembly._part_eval_cache import gpu_aabb_overlap_pairs
from kenforma.assembly.simd_aabb_sweeper import sweep_and_prune_aabb_overlaps

REPO_ROOT = Path(__file__).resolve().parent.parent


def _numpy_reference_overlaps(
    mins: np.ndarray, maxs: np.ndarray, margin: float = 0.0
) -> np.ndarray:
    """Exact O(N^2) vectorized NumPy ground truth for AABB overlap pairs."""
    n = int(mins.shape[0])
    if n < 2:
        return np.empty((0, 2), dtype=np.int32)
    tri_i, tri_j = np.triu_indices(n, k=1)
    overlap = (
        np.all(mins[tri_i] <= maxs[tri_j] + margin, axis=1)
        & np.all(mins[tri_j] <= maxs[tri_i] + margin, axis=1)
    )
    if not np.any(overlap):
        return np.empty((0, 2), dtype=np.int32)
    return np.column_stack((tri_i[overlap], tri_j[overlap])).astype(np.int32)


def _compile_native_into_tmp(tmp_path: Path) -> Path:
    sys.path.insert(0, str(REPO_ROOT / 'scripts'))
    try:
        from build_native import build_native_library, detect_cxx_compiler
    finally:
        sys.path.pop(0)

    if detect_cxx_compiler() is None:
        pytest.skip('No C++20 compiler available on PATH')
    return build_native_library(out_dir=tmp_path)


def test_zero_eager_occ_qt_sympy_imports() -> None:
    code = (
        'import sys, kenforma._native; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL", "sympy"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr


def test_kenforma_native_zero_opt_out_and_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv('KENFORMA_NATIVE', '0')
    reset_native_cache()
    try:
        assert is_native_available() is False
        info = native_info()
        assert info['available'] is False
        assert info['disabled_by_env'] is True

        mins = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]], dtype=np.float64)
        maxs = np.array([[2.0, 2.0, 2.0], [3.0, 3.0, 3.0]], dtype=np.float64)
        assert aabb_overlap_pairs_native(mins, maxs) is None

        rep = sweep_and_prune_aabb_overlaps(mins, maxs)
        assert rep.pairs.tolist() == [[0, 1]]

        boxes = [
            (0.0, 0.0, 0.0, 2.0, 2.0, 2.0),
            (1.0, 1.0, 1.0, 3.0, 3.0, 3.0),
            (10.0, 0.0, 0.0, 12.0, 2.0, 2.0),
        ]
        pairs, backend = gpu_aabb_overlap_pairs(boxes, tolerance_mm=0.0, use_gpu=True)
        assert pairs == [(0, 1)]
        assert backend != 'cpp-openmp'
    finally:
        reset_native_cache()


def test_cpp_native_bvh_exact_parity_edge_cases_and_scale(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lib_path = _compile_native_into_tmp(tmp_path)
    monkeypatch.delenv('KENFORMA_NATIVE', raising=False)
    monkeypatch.setenv('KENFORMA_NATIVE_LIB', str(lib_path))
    reset_native_cache()

    try:
        assert is_native_available() is True
        info = native_info()
        assert info['available'] is True
        assert info['api_version'] == 1
        assert info['max_threads'] >= 1
        assert Path(info['library_path']) == lib_path

        # Empty and single-box edge cases.
        empty_lo = np.empty((0, 3), dtype=np.float64)
        empty_hi = np.empty((0, 3), dtype=np.float64)
        assert aabb_overlap_pairs_native(empty_lo, empty_hi).shape == (0, 2)

        single_lo = np.array([[0.0, 0.0, 0.0]], dtype=np.float64)
        single_hi = np.array([[1.0, 1.0, 1.0]], dtype=np.float64)
        assert aabb_overlap_pairs_native(single_lo, single_hi).shape == (0, 2)

        # Edge-touching boxes (gap == 0.0) and margin-bridged boxes (gap == 0.5).
        touch_lo = np.array([
            [0.0, 0.0, 0.0],
            [10.0, 0.0, 0.0],   # touches 0 at x=10
            [20.5, 0.0, 0.0],   # 0.5 gap from 1 (hi_x=20)
        ], dtype=np.float64)
        touch_hi = np.array([
            [10.0, 10.0, 10.0],
            [20.0, 10.0, 10.0],
            [30.5, 10.0, 10.0],
        ], dtype=np.float64)
        assert aabb_overlap_pairs_native(touch_lo, touch_hi, margin=0.0).tolist() == [[0, 1]]
        assert aabb_overlap_pairs_native(touch_lo, touch_hi, margin=0.5).tolist() == [[0, 1], [1, 2]]

        # 200-box dense scene across auto axis + all 3 explicit axes + margin.
        rng = np.random.default_rng(2026)
        c200 = rng.uniform(-30.0, 30.0, size=(200, 3))
        e200 = rng.uniform(0.5, 4.0, size=(200, 3))
        lo200, hi200 = c200 - e200, c200 + e200
        ref200 = _numpy_reference_overlaps(lo200, hi200, margin=0.0)
        for ax in (-1, 0, 1, 2):
            got = aabb_overlap_pairs_native(lo200, hi200, margin=0.0, axis=ax)
            assert np.array_equal(got, ref200)

        ref200_m = _numpy_reference_overlaps(lo200, hi200, margin=1.25)
        got200_m = aabb_overlap_pairs_native(lo200, hi200, margin=1.25)
        assert np.array_equal(got200_m, ref200_m)

        # 500-box scene exact parity.
        c500 = rng.uniform(-80.0, 80.0, size=(500, 3))
        e500 = rng.uniform(0.25, 3.5, size=(500, 3))
        lo500, hi500 = c500 - e500, c500 + e500
        ref500 = _numpy_reference_overlaps(lo500, hi500, margin=0.0)
        got500 = aabb_overlap_pairs_native(lo500, hi500, margin=0.0)
        assert np.array_equal(got500, ref500)

        # Wired assembly broadphase parity (gpu_aabb_overlap_pairs + sweep_and_prune_aabb_overlaps).
        boxes_200 = [
            (float(lo200[i, 0]), float(lo200[i, 1]), float(lo200[i, 2]),
             float(hi200[i, 0]), float(hi200[i, 1]), float(hi200[i, 2]))
            for i in range(200)
        ]
        pairs_native, backend_native = gpu_aabb_overlap_pairs(
            boxes_200, tolerance_mm=0.0, use_gpu=True
        )
        assert backend_native == 'cpp-openmp'
        pairs_cpu, backend_cpu = gpu_aabb_overlap_pairs(
            boxes_200, tolerance_mm=0.0, use_gpu=False
        )
        assert backend_cpu == 'numpy-cpu'
        assert pairs_native == pairs_cpu

        rep_native = sweep_and_prune_aabb_overlaps(lo200, hi200, padding=0.5)
        monkeypatch.setenv('KENFORMA_NATIVE', '0')
        reset_native_cache()
        rep_numpy = sweep_and_prune_aabb_overlaps(lo200, hi200, padding=0.5)
        assert np.array_equal(rep_native.pairs, rep_numpy.pairs)
    finally:
        reset_native_cache()


def test_openmp_multithread_determinism(tmp_path: Path) -> None:
    lib_path = _compile_native_into_tmp(tmp_path)

    script = (
        'import json, numpy as np; '
        'from kenforma._native import aabb_overlap_pairs_native; '
        'rng = np.random.default_rng(777); '
        'c = rng.uniform(-40.0, 40.0, size=(300, 3)); '
        'e = rng.uniform(0.5, 4.5, size=(300, 3)); '
        'pairs = aabb_overlap_pairs_native(c - e, c + e, margin=0.2); '
        'print(json.dumps(pairs.tolist()))'
    )

    outputs: list[str] = []
    for n_threads in ('1', '4'):
        env = os.environ.copy()
        env.pop('KENFORMA_NATIVE', None)
        env['KENFORMA_NATIVE_LIB'] = str(lib_path)
        env['OMP_NUM_THREADS'] = n_threads
        proc = subprocess.run(
            [sys.executable, '-c', script],
            cwd=str(REPO_ROOT),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
        outputs.append(proc.stdout.strip())

    parsed_1 = json.loads(outputs[0])
    parsed_4 = json.loads(outputs[1])
    assert len(parsed_1) > 0
    assert parsed_1 == parsed_4
