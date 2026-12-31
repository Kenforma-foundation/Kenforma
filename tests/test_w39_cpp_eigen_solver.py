"""Plain-tier tests for Wave 39 PR 2/3: C++20 + OpenMP + Eigen 2D Sketch LM Kernel."""

from __future__ import annotations

import importlib.util
import shutil
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma._native.solver_bridge import (
    NATIVE_ENV,
    SOLVER_LIB_ENV,
    compile_solver_native,
    eval_rj_native,
    is_solver_native_available,
    reset_solver_native_cache,
    solver_native_info,
)
from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver
from kenforma.solver._analytic_numpy_jacobian import try_build_analytic_system
from kenforma.units import UnitSystem, degree, mm


def _make_rect_circle_sketch() -> Sketch:
    sk = Sketch(name='w39_rect', units=UnitSystem('mm', 'degree'))
    a = sk.point(1.0 * mm, -2.0 * mm, name='a')
    b = sk.point(54.0 * mm, 3.0 * mm, name='b')
    c = sk.point(51.0 * mm, 31.0 * mm, name='c')
    d = sk.point(-3.0 * mm, 27.0 * mm, name='d')
    m = sk.point(22.0 * mm, 5.0 * mm, name='m')
    l1 = sk.line(a, b, name='l1')
    l2 = sk.line(b, c, name='l2')
    l3 = sk.line(c, d, name='l3')
    l4 = sk.line(d, a, name='l4')
    circ = sk.circle(m, 4.0 * mm, name='circ')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.vertical(l2),
        sk.vertical(l4),
        sk.length(l1) == 60.0 * mm,
        sk.length(l2) == 35.0 * mm,
        sk.midpoint(m, l1),
        sk.radius(circ) == 7.5 * mm,
    )
    return sk


def _make_all_ops_sketch() -> Sketch:
    sk = Sketch(name='w39_all_ops', units=UnitSystem('mm', 'degree'))
    p0 = sk.point(0.0 * mm, 0.0 * mm, name='p0')
    p1 = sk.point(42.0 * mm, 3.0 * mm, name='p1')
    p2 = sk.point(45.0 * mm, 29.0 * mm, name='p2')
    p3 = sk.point(-2.0 * mm, 31.0 * mm, name='p3')
    p4 = sk.point(21.0 * mm, 16.0 * mm, name='p4')
    p5 = sk.point(10.0 * mm, 12.0 * mm, name='p5')
    p6 = sk.point(-9.0 * mm, 13.0 * mm, name='p6')
    p7 = sk.point(55.0 * mm, 4.0 * mm, name='p7')
    p8 = sk.point(75.0 * mm, 6.0 * mm, name='p8')
    l1 = sk.line(p0, p1, name='l1')
    l2 = sk.line(p1, p2, name='l2')
    l3 = sk.line(p2, p3, name='l3')
    l4 = sk.line(p3, p0, name='l4')
    l5 = sk.line(p7, p8, name='l5')
    c1 = sk.circle(sk.point(20.0 * mm, 15.0 * mm, name='c1c'), 6.0 * mm, name='c1')
    c2 = sk.circle(sk.point(34.0 * mm, 18.0 * mm, name='c2c'), 5.0 * mm, name='c2')
    arc = sk.arc(sk.point(50.0 * mm, 25.0 * mm, name='ac'), 8.0 * mm, 0.0 * degree, 90.0 * degree, name='arc1')
    sk.constrain(
        sk.coincident(p0, sk.origin),
        sk.fixed_point(p7),
        sk.horizontal(l1),
        sk.vertical(l2),
        sk.length(l1) == 40.0 * mm,
        sk.distance(p1, p2) == 30.0 * mm,
        sk.parallel(l1, l3),
        sk.perpendicular(l1, l2),
        sk.equal(l1, l3),
        sk.equal(c1, c2),
        sk.radius(c1) == 7.0 * mm,
        sk.radius(arc) == 8.5 * mm,
        sk.midpoint(p4, l1),
        sk.concentric(c1, c2),
        sk.symmetric(p5, p6, about=l4),
        sk.on_curve(p4, l3),
        sk.on_curve(p5, c1),
        sk.tangent(c1, l1),
        sk.tangent(c1, c2),
        sk.collinear(l1, l5),
    )
    return sk


def test_solver_bridge_zero_eager_imports():
    """solver_bridge.py loads cleanly with zero SymPy, OCC, or PyQt6."""
    bridge_path = Path(__file__).resolve().parents[1] / 'kenforma' / '_native' / 'solver_bridge.py'
    saved = {k: sys.modules.get(k) for k in ('sympy', 'OCC', 'PyQt6')}
    try:
        for k in saved:
            sys.modules[k] = None  # type: ignore[assignment]
        spec = importlib.util.spec_from_file_location('_w39_bridge_probe', bridge_path)
        assert spec is not None and spec.loader is not None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        assert mod.NATIVE_ENV == 'KENFORMA_NATIVE'
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_native_disabled_and_uncompiled_fallback_to_numpy(tmp_path, monkeypatch):
    """KENFORMA_NATIVE=0 and missing binary fall back cleanly to NumPy LM."""
    monkeypatch.setenv(SOLVER_LIB_ENV, str(tmp_path / 'nonexistent_solver.so'))
    monkeypatch.setenv(NATIVE_ENV, '0')
    reset_solver_native_cache()
    assert is_solver_native_available() is False
    assert solver_native_info() is None

    sk = _make_rect_circle_sketch()
    vr = ConstraintSolver()._build_variable_registry(sk)
    sys_an = try_build_analytic_system(sk.constraints, vr, sk)
    assert sys_an is not None

    x_sol, rms, iters, conv = sys_an.solve_lm_fast(tol=1e-11)
    assert conv is True
    assert rms <= 1e-11
    assert iters > 0

    x0 = vr.initial_values()
    batch_x, batch_rms, _it, batch_conv = sys_an.batch_solve_fast(np.vstack([x0, x0 * 1.05]), tol=1e-11)
    assert batch_conv.all()
    assert np.all(batch_rms <= 1e-11)
    assert np.allclose(batch_x[0], x_sol, atol=1e-10)


def test_cpp20_openmp_kernel_eval_solve_and_32_batch_parity(tmp_path, monkeypatch):
    """Compile sketch_lm_kernel.cpp into tmp_path and verify < 1e-11 parity & 32-target OpenMP batch."""
    if not (shutil.which('g++') or shutil.which('clang++') or shutil.which('cl')):
        pytest.skip('No C++20 compiler on PATH')

    monkeypatch.delenv(NATIVE_ENV, raising=False)
    lib_path = compile_solver_native(out_dir=tmp_path)
    assert lib_path.is_file()

    info = solver_native_info(lib_path)
    assert info is not None
    assert info['max_threads'] >= 1

    # 1. Exact r(x) & J(x) parity across all supported opcodes
    sk_all = _make_all_ops_sketch()
    vr_all = ConstraintSolver()._build_variable_registry(sk_all)
    sys_all = try_build_analytic_system(sk_all.constraints, vr_all, sk_all)
    assert sys_all is not None
    packed_all = sys_all.pack_native_arrays()
    assert packed_all is not None
    ops_a, idx_a, consts_a, bv_a, f2a_a, a2f_a = packed_all
    x0_all = vr_all.initial_values()

    r_np, j_np = sys_all.eval_residuals_and_jacobian(x0_all, need_jacobian=True)
    res_cpp = eval_rj_native(ops_a, idx_a, consts_a, bv_a, f2a_a, a2f_a, x0_all, lib_path=lib_path)
    assert res_cpp is not None
    r_cpp, j_cpp = res_cpp
    assert np.allclose(r_cpp, r_np, atol=1e-12, rtol=1e-12)
    assert np.allclose(j_cpp, j_np, atol=1e-12, rtol=1e-12)

    # 2. Single LM solve parity vs NumPy fallback
    sk = _make_rect_circle_sketch()
    vr = ConstraintSolver()._build_variable_registry(sk)
    sys_an = try_build_analytic_system(sk.constraints, vr, sk)
    assert sys_an is not None
    x0 = vr.initial_values()

    x_cpp, rms_cpp, it_cpp, conv_cpp = sys_an.solve_lm_fast(x0, tol=1e-12, lib_path=lib_path)
    x_np, rms_np, _it_np, conv_np = sys_an._solve_lm_numpy(x0, tol=1e-12)
    assert conv_cpp is True and conv_np is True
    assert rms_cpp <= 1e-12 and rms_np <= 1e-12
    assert it_cpp > 0
    assert np.allclose(x_cpp, x_np, atol=1e-11, rtol=1e-11)

    # 3. 32-target OpenMP parallel parametric sweep parity & determinism
    packed = sys_an.pack_native_arrays()
    assert packed is not None
    _ops, _idx, base_consts, _bv, _f2a, _a2f = packed
    n_batch = 32
    consts_batch = np.repeat(base_consts[None, :, :], n_batch, axis=0)
    x_init_batch = np.repeat(x0[None, :], n_batch, axis=0)
    # Row 5 = length(l1), Row 6 = length(l2) -> sweep widths 40..71 mm, heights 20..51 mm
    for b in range(n_batch):
        w_m = (40.0 + float(b)) * 1e-3
        h_m = (20.0 + float(b)) * 1e-3
        consts_batch[b, 5, 0] = w_m * w_m
        consts_batch[b, 6, 0] = h_m * h_m
        x_init_batch[b] = x0 + (b - 16) * 1e-4

    bx_cpp, brms_cpp, _bit_cpp, bconv_cpp = sys_an.batch_solve_fast(
        x_init_batch, consts_batch, tol=1e-12, lib_path=lib_path,
    )
    bx_cpp2, brms_cpp2, _bit2, bconv2 = sys_an.batch_solve_fast(
        x_init_batch, consts_batch, tol=1e-12, lib_path=lib_path,
    )
    monkeypatch.setenv(NATIVE_ENV, '0')
    bx_np, brms_np, _bit_np, bconv_np = sys_an.batch_solve_fast(
        x_init_batch, consts_batch, tol=1e-12,
    )
    assert bconv_cpp.all() and bconv2.all() and bconv_np.all()
    assert np.all(brms_cpp <= 1e-12)
    assert np.array_equal(bx_cpp, bx_cpp2)  # 100% OpenMP deterministic
    assert np.allclose(bx_cpp, bx_np, atol=1e-11, rtol=1e-11)
