"""Wave 50 PR 3/3 tests: C++20 + Eigen + OpenMP SE(3) assembly mate solver."""

from __future__ import annotations

import math
from pathlib import Path
import re
import shutil
import time

import numpy as np
import pytest

from kenforma._native.mate_solver_bridge import (
    DISABLE_NATIVE_ENV,
    NATIVE_LIB_ENV,
    is_mate_solver_native_available,
    mate_solver_native_info,
    reset_mate_solver_native_cache,
)
from kenforma.assembly import Assembly, PartInstance
from kenforma.assembly.solver import _GLOBAL_CACHE, solve_assembly
from kenforma.units import UnitSystem, degree, mm
from scripts.build_native import build_native_library

REPO_ROOT = Path(__file__).resolve().parent.parent
MATE_KERNEL_SRC = REPO_ROOT / 'kenforma' / '_native' / 'src' / 'assembly_mate_kernel.cpp'
_UNITS = UnitSystem('mm', 'degree')


@pytest.fixture(scope='module')
def compiled_native_lib(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if not (shutil.which('g++') or shutil.which('clang++') or shutil.which('cl')):
        pytest.skip('No C++20 compiler available on PATH')
    out_dir = tmp_path_factory.mktemp('w50_native_mate')
    return build_native_library(out_dir=out_dir)


def _inst(name: str) -> PartInstance:
    return PartInstance(name=name, source_path=Path(f'{name}.kenforma'), part=None, units=_UNITS)


def _perturbed_pose(tx: float, ty: float, tz: float, rx: float, ry: float, rz: float) -> np.ndarray:
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    Rx = np.array([[1, 0, 0], [0, cx, -sx], [0, sx, cx]], dtype=np.float64)
    Ry = np.array([[cy, 0, sy], [0, 1, 0], [-sy, 0, cy]], dtype=np.float64)
    Rz = np.array([[cz, -sz, 0], [sz, cz, 0], [0, 0, 1]], dtype=np.float64)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = Rz @ Ry @ Rx
    T[:3, 3] = [tx, ty, tz]
    return T


def _build_chain_assembly(n_bodies: int, name: str, *, clock_x: bool = True) -> Assembly:
    asm = Assembly(name, _UNITS, base_path=Path('/tmp'))
    insts = [_inst(f'b{i}') for i in range(n_bodies)]
    asm._instances.extend(insts)
    asm.mate_fixed(insts[0], name='ground')
    for i in range(1, n_bodies):
        insts[i].transform = _perturbed_pose(
            0.004 * math.sin(i * 0.7),
            -0.003 * math.cos(i * 1.1),
            i * 0.012 + 0.002,
            0.08 * math.sin(i),
            -0.06 * math.cos(i),
            0.12 * math.sin(i * 0.5),
        )
        asm.mate_concentric(
            insts[i - 1].axis('Z', point=np.array([0.015, 0.0, 0.0])),
            insts[i].axis('Z', point=np.array([0.015, 0.0, 0.0])),
            name=f'conc_{i}',
        )
        asm.mate_distance(
            insts[i - 1].face('+Z', point=np.array([0.0, 0.0, 0.005])),
            insts[i].face('-Z', point=np.array([0.0, 0.0, -0.005])),
            distance=2.0 * mm,
            name=f'off_{i}',
        )
        if clock_x:
            asm.mate_aligned(insts[i - 1].axis('X'), insts[i].axis('X'), name=f'align_{i}')
    return asm


def test_assembly_mate_kernel_openmp_loops_use_msvc_int() -> None:
    text = MATE_KERNEL_SRC.read_text(encoding='utf-8')
    omp_loops = re.findall(r'#pragma\s+omp\s+parallel\s+for[^\n]*\n\s*for\s*\(([^;]+);', text)
    assert len(omp_loops) >= 1
    for init_clause in omp_loops:
        assert init_clause.strip().startswith('int '), (
            f'MSVC OpenMP 2.0 requires signed int loop variable, got: {init_clause!r}'
        )


def test_native_mate_kernel_info_and_disable_env(
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_mate_solver_native_cache()
    try:
        assert is_mate_solver_native_available() is True
        info = mate_solver_native_info()
        assert info is not None
        assert info['max_threads'] >= 1

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_mate_solver_native_cache()
        assert is_mate_solver_native_available() is False

        asm = _build_chain_assembly(2, 'w50_disable_fallback')
        _GLOBAL_CACHE.clear(asm)
        res = solve_assembly(asm, backend='auto')
        assert res.converged is True
        assert res.gradient_backend != 'native-se3'
    finally:
        reset_mate_solver_native_cache()


@pytest.mark.parametrize(
    'case_name',
    ['coincident', 'distance', 'concentric', 'parallel', 'perpendicular', 'angle_45', 'angle_180'],
)
def test_native_mate_parity_across_mate_types(
    case_name: str,
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _make(tag: str) -> Assembly:
        asm = Assembly(f'w50_{case_name}_{tag}', _UNITS, base_path=Path('/tmp'))
        a, b = _inst('a'), _inst('b')
        asm._instances.extend((a, b))
        asm.mate_fixed(a, name='ground')
        b.transform = _perturbed_pose(0.012, -0.008, 0.019, 0.25, -0.18, 0.30)

        if case_name == 'coincident':
            asm.mate_coincident(
                a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
                b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
                name='c1',
            )
            asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='c2')
            asm.mate_aligned(a.axis('X'), b.axis('X'), name='c3')
        elif case_name == 'distance':
            asm.mate_distance(
                a.face('+Z', point=np.array([0.0, 0.0, 0.005])),
                b.face('-Z', point=np.array([0.0, 0.0, -0.005])),
                distance=10.0 * mm,
                name='d1',
            )
            asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='d2')
            asm.mate_aligned(a.axis('X'), b.axis('X'), name='d3')
        elif case_name == 'concentric':
            asm.mate_concentric(a.axis('Z'), b.axis('Z'), name='conc1')
            asm.mate_distance(a.face('+Z'), b.face('-Z'), distance=5.0 * mm, name='off1')
            asm.mate_aligned(a.axis('X'), b.axis('X'), name='aln1')
        elif case_name == 'parallel':
            asm.mate_parallel(a.face('+Z'), b.face('+Z'), name='par1')
        elif case_name == 'perpendicular':
            asm.mate_perpendicular(a.face('+Z'), b.face('+Z'), name='perp1')
        elif case_name == 'angle_45':
            asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=45.0 * degree, name='ang45')
        elif case_name == 'angle_180':
            asm.mate_angle(a.face('+Z'), b.face('+Z'), angle=180.0 * degree, name='ang180')
        return asm

    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_mate_solver_native_cache()
    try:
        asm_nat = _make('nat')
        _GLOBAL_CACHE.clear(asm_nat)
        res_nat = solve_assembly(asm_nat, backend='auto')
        assert res_nat.converged is True
        assert res_nat.gradient_backend == 'native-se3'
        assert res_nat.residual < 1e-7

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_mate_solver_native_cache()
        asm_py = _make('py')
        _GLOBAL_CACHE.clear(asm_py)
        res_py = solve_assembly(asm_py, backend='numpy')
        assert res_py.converged is True
        assert res_py.residual < 1e-6

        # Well-constrained cases must match exact 4x4 pose matrices
        if case_name in ('coincident', 'distance', 'concentric'):
            np.testing.assert_allclose(
                asm_nat.instances[1].transform,
                asm_py.instances[1].transform,
                atol=1e-5,
            )
    finally:
        reset_mate_solver_native_cache()


def test_native_chain_under_and_over_constrained(
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_mate_solver_native_cache()
    try:
        # 6-body well-constrained chain: exact pose parity vs Python
        chain_nat = _build_chain_assembly(6, 'w50_chain6_nat', clock_x=True)
        _GLOBAL_CACHE.clear(chain_nat)
        res_nat = solve_assembly(chain_nat, backend='auto')
        assert res_nat.converged is True
        assert res_nat.gradient_backend == 'native-se3'
        assert res_nat.residual < 1e-7

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_mate_solver_native_cache()
        chain_py = _build_chain_assembly(6, 'w50_chain6_py', clock_x=True)
        _GLOBAL_CACHE.clear(chain_py)
        res_py = solve_assembly(chain_py, backend='numpy')
        assert res_py.converged is True
        for ia, ib in zip(chain_nat.instances, chain_py.instances):
            np.testing.assert_allclose(ia.transform, ib.transform, atol=1e-5)

        # Under-constrained: single offset mate (5 free DOFs)
        monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
        reset_mate_solver_native_cache()
        under = Assembly('w50_under', _UNITS, base_path=Path('/tmp'))
        ua, ub = _inst('ua'), _inst('ub')
        under._instances.extend((ua, ub))
        under.mate_fixed(ua, name='ground')
        ub.transform = _perturbed_pose(0.01, 0.02, 0.05, 0.0, 0.0, 0.0)
        under.mate_distance(ua.face('+Z'), ub.face('-Z'), distance=15.0 * mm, name='off_only')
        _GLOBAL_CACHE.clear(under)
        res_u = solve_assembly(under, backend='auto')
        assert res_u.converged is True
        assert res_u.gradient_backend == 'native-se3'
        assert res_u.residual < 1e-8

        # Over-constrained conflicting offsets (10 mm vs 50 mm on same faces): must not converge
        over = Assembly('w50_over', _UNITS, base_path=Path('/tmp'))
        oa, ob = _inst('oa'), _inst('ob')
        over._instances.extend((oa, ob))
        over.mate_fixed(oa, name='ground')
        ob.transform = _perturbed_pose(0.0, 0.0, 0.03, 0.0, 0.0, 0.0)
        over.mate_distance(oa.face('+Z'), ob.face('-Z'), distance=10.0 * mm, name='off_10')
        over.mate_distance(oa.face('+Z'), ob.face('-Z'), distance=50.0 * mm, name='off_50')
        _GLOBAL_CACHE.clear(over)
        res_o = solve_assembly(over, backend='auto')
        assert res_o.converged is False
    finally:
        reset_mate_solver_native_cache()


def test_native_50_body_mated_chain_speedup_benchmark(
    compiled_native_lib: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(NATIVE_LIB_ENV, str(compiled_native_lib))
    monkeypatch.delenv(DISABLE_NATIVE_ENV, raising=False)
    reset_mate_solver_native_cache()
    try:
        asm_nat = _build_chain_assembly(50, 'w50_chain50_nat', clock_x=True)
        _GLOBAL_CACHE.clear(asm_nat)
        t0 = time.perf_counter()
        res_nat = solve_assembly(asm_nat, backend='auto')
        nat_ms = (time.perf_counter() - t0) * 1000.0
        assert res_nat.converged is True
        assert res_nat.gradient_backend == 'native-se3'
        assert res_nat.residual < 1e-7

        monkeypatch.setenv(DISABLE_NATIVE_ENV, '1')
        reset_mate_solver_native_cache()
        asm_py = _build_chain_assembly(50, 'w50_chain50_py', clock_x=True)
        _GLOBAL_CACHE.clear(asm_py)
        t1 = time.perf_counter()
        res_py = solve_assembly(asm_py, backend='numpy')
        py_ms = (time.perf_counter() - t1) * 1000.0
        assert res_py.converged is True
        assert res_py.residual < 1e-6

        np.testing.assert_allclose(
            asm_nat.instances[-1].transform[:3, 3],
            asm_py.instances[-1].transform[:3, 3],
            atol=1e-4,
        )
        speedup = py_ms / max(nat_ms, 1e-6)
        print(
            f'\n[Wave 50 Benchmark] 50-body mated chain (294 DOF, 148 mates): '
            f'native C++20/Eigen={nat_ms:.2f} ms ({res_nat.n_iter} iters) vs '
            f'Python/SciPy={py_ms:.2f} ms ({res_py.n_iter} iters) -> {speedup:.1f}x speedup'
        )
    finally:
        reset_mate_solver_native_cache()
