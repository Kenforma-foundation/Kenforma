"""Plain-tier tests for Wave 38 PR 1: Direct Analytic NumPy Residual & Jacobian Fast-Path."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

from kenforma.sketch import Sketch
from kenforma.solver import ConstraintSolver, SolveStatus, VariableRegistry
from kenforma.solver._analytic_numpy_jacobian import (
    ANALYTIC_SOLVER_ENV,
    AnalyticVariationalSystem,
    try_build_analytic_system,
)
from kenforma.solver.constraints import ConstraintBuilder
from kenforma.solver.hierarchical import constraint_jacobian, _evaluate_jacobian_rows
from kenforma.units import UnitSystem, degree, mm


def _sympy_r_and_j(sketch: Sketch, var_reg: VariableRegistry, *, rank_rows: bool = False):
    builder = ConstraintBuilder(var_reg, sketch, rank_rows=rank_rows)
    residuals = []
    for _expr, rows in builder.implicit_arc_equal_radius_residuals():
        residuals.extend(rows)
    for expr in sketch.constraints:
        residuals.extend(builder.build(expr))
    jac, vals, _ev = _evaluate_jacobian_rows(residuals, var_reg)
    return vals, jac


def _build_rich_sketch() -> Sketch:
    sk = Sketch(name='rich_parity', units=UnitSystem('mm', 'degree'))
    p0 = sk.point(0.0 * mm, 0.0 * mm, name='p0')
    p1 = sk.point(42.0 * mm, 3.0 * mm, name='p1')
    p2 = sk.point(45.0 * mm, 29.0 * mm, name='p2')
    p3 = sk.point(-2.0 * mm, 31.0 * mm, name='p3')
    p4 = sk.point(21.0 * mm, 16.0 * mm, name='p4')
    p5 = sk.point(10.0 * mm, 12.0 * mm, name='p5')
    p6 = sk.point(-9.0 * mm, 13.0 * mm, name='p6')
    p7 = sk.point(12.0 * mm, -11.0 * mm, name='p7')
    p8 = sk.point(55.0 * mm, 4.0 * mm, name='p8')
    p9 = sk.point(75.0 * mm, 6.0 * mm, name='p9')

    l1 = sk.line(p0, p1, name='l1')
    l2 = sk.line(p1, p2, name='l2')
    l3 = sk.line(p2, p3, name='l3')
    l4 = sk.line(p3, p0, name='l4')
    l5 = sk.line(p8, p9, name='l5')

    c1 = sk.circle(sk.point(20.0 * mm, 15.0 * mm, name='c1c'), 6.0 * mm, name='c1')
    c2 = sk.circle(sk.point(34.0 * mm, 18.0 * mm, name='c2c'), 5.0 * mm, name='c2')
    arc = sk.arc(
        sk.point(50.0 * mm, 25.0 * mm, name='ac'),
        8.0 * mm,
        0.0 * degree,
        90.0 * degree,
        name='arc1',
    )

    sk.constrain(
        sk.coincident(p0, sk.origin),
        sk.fixed_point(p8),
        sk.horizontal(l1),
        sk.vertical(l2),
        sk.length(l1) == 40.0 * mm,
        sk.distance(p1, p2) == 30.0 * mm,
        sk.parallel(l1, l3),
        sk.perpendicular(l1, l2),
        sk.equal(l1, l3),
        sk.equal(c1, c2),
        sk.equal(arc, c1),
        sk.radius(c1) == 7.0 * mm,
        sk.radius(arc) == 8.5 * mm,
        sk.midpoint(p4, l1),
        sk.concentric(c1, c2),
        sk.symmetric(p5, p6, about=l4),
        sk.horizontally_symmetric(p5, p6),
        sk.vertically_symmetric(p5, p7),
        sk.on_curve(p4, l3),
        sk.on_curve(p5, c1),
        sk.on_curve(p6, arc),
        sk.tangent(c1, l1),
        sk.tangent(arc, l2),
        sk.tangent(c1, c2),
        sk.tangent(arc, c2),
        sk.collinear(l1, l5),
        sk.centered(c1, c2),
        sk.centered(l1, l3),
    )
    return sk


def test_analytic_residual_and_jacobian_match_sympy_across_all_supported_constraints(monkeypatch):
    """Analytic NumPy r(x) and J(x) match SymPy to < 1e-11 for every supported constraint kind."""
    monkeypatch.delenv(ANALYTIC_SOLVER_ENV, raising=False)
    sk = _build_rich_sketch()
    var_reg = ConstraintSolver()._build_variable_registry(sk)

    from kenforma.sketch._base import ConstraintExpr
    arc_exprs = [ConstraintExpr(kind='arc_equal_radius', lhs=a) for a in sk._arcs.values()]
    analytic = try_build_analytic_system(arc_exprs + list(sk.constraints), var_reg, sk)
    assert analytic is not None

    r_sym, j_sym = _sympy_r_and_j(sk, var_reg)
    r_num, j_num = analytic.eval_residuals_and_jacobian(None, need_jacobian=True)

    assert r_num.shape == r_sym.shape
    assert j_num.shape == j_sym.shape
    assert np.allclose(r_num, r_sym, atol=1e-11, rtol=1e-11)
    assert np.allclose(j_num, j_sym, atol=1e-11, rtol=1e-11)

    # Also verify AnalyticVariationalSystem energy & gradient against finite differences
    from kenforma.solver.config import SolverConfig
    vsys = AnalyticVariationalSystem(analytic, var_reg, SolverConfig())
    x0 = var_reg.initial_values()
    g_analytic = vsys.gradient(x0)
    eps = 1e-7
    g_fd = np.zeros_like(x0)
    for i in range(len(x0)):
        xp = x0.copy(); xp[i] += eps
        xm = x0.copy(); xm[i] -= eps
        g_fd[i] = (vsys.energy(xp) - vsys.energy(xm)) / (2.0 * eps)
    assert np.allclose(g_analytic, g_fd, atol=1e-6, rtol=1e-5)


def test_end_to_end_solve_parity_and_env_opt_out(monkeypatch):
    """Solving with KENFORMA_ANALYTIC_SOLVER=1 vs 0 yields identical coordinates and status."""
    def _solve_rect(flag: str):
        monkeypatch.setenv(ANALYTIC_SOLVER_ENV, flag)
        sk = Sketch(name='rect_parity', units=UnitSystem('mm', 'degree'))
        a = sk.point(1.0 * mm, -2.0 * mm, name='a')
        b = sk.point(55.0 * mm, 4.0 * mm, name='b')
        c = sk.point(52.0 * mm, 33.0 * mm, name='c')
        d = sk.point(-3.0 * mm, 28.0 * mm, name='d')
        m = sk.point(25.0 * mm, 12.0 * mm, name='m')
        l1 = sk.line(a, b, name='l1')
        l2 = sk.line(b, c, name='l2')
        l3 = sk.line(c, d, name='l3')
        l4 = sk.line(d, a, name='l4')
        circ = sk.circle(m, 5.0 * mm, name='circ')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1),
            sk.horizontal(l3),
            sk.vertical(l2),
            sk.vertical(l4),
            sk.length(l1) == 60.0 * mm,
            sk.length(l2) == 35.0 * mm,
            sk.midpoint(m, l1),
            sk.radius(circ) == 8.0 * mm,
        )
        res = ConstraintSolver().solve(sk)
        return res, {p.name: (float(p.x), float(p.y)) for p in sk._points.values()}, float(circ.radius)

    res_on, pos_on, r_on = _solve_rect('1')
    res_off, pos_off, r_off = _solve_rect('0')
    assert res_on.converged and res_off.converged
    assert res_on.status == res_off.status
    assert res_on.dof_after == res_off.dof_after == 0
    assert res_on.jacobian_rank == res_off.jacobian_rank
    assert abs(r_on - r_off) < 1e-11
    for name in pos_on:
        assert abs(pos_on[name][0] - pos_off[name][0]) < 1e-9
        assert abs(pos_on[name][1] - pos_off[name][1]) < 1e-9


def test_overconstrained_conflict_and_bracket_example_parity(monkeypatch):
    """Overconstrained conflict detection and examples/bracket.kenforma match under analytic vs SymPy."""
    from kenforma.runner import KenformaRunner

    bracket_path = str(Path(__file__).resolve().parents[1] / 'examples' / 'bracket.kenforma')
    monkeypatch.setenv(ANALYTIC_SOLVER_ENV, '1')
    r_on = KenformaRunner().run(bracket_path)
    monkeypatch.setenv(ANALYTIC_SOLVER_ENV, '0')
    r_off = KenformaRunner().run(bracket_path)
    assert r_on.success and r_off.success

    def _solve_over(flag: str):
        monkeypatch.setenv(ANALYTIC_SOLVER_ENV, flag)
        sk = Sketch(name='over', units=UnitSystem('mm', 'degree'))
        a = sk.point(0.0 * mm, 0.0 * mm, name='a')
        b = sk.point(10.0 * mm, 0.0 * mm, name='b')
        l1 = sk.line(a, b, name='l1')
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.horizontal(l1),
            sk.length(l1) == 10.0 * mm,
            sk.length(l1) == 25.0 * mm,
        )
        return ConstraintSolver().solve(sk)

    ov_on = _solve_over('1')
    ov_off = _solve_over('0')
    assert ov_on.converged is False and ov_off.converged is False
    assert ov_on.status == ov_off.status


def test_unsupported_constraint_and_disable_env_fall_back_to_sympy(monkeypatch):
    """Unsupported constraints (e.g. angle) and KENFORMA_ANALYTIC_SOLVER=0 return None and fall back cleanly."""
    sk = Sketch(name='fallback', units=UnitSystem('mm', 'degree'))
    a = sk.point(0.0 * mm, 0.0 * mm, name='a')
    b = sk.point(20.0 * mm, 5.0 * mm, name='b')
    l1 = sk.line(a, b, name='l1')
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.length(l1) == 20.0 * mm,
        sk.angle(l1) == 30.0 * degree,
    )
    var_reg = ConstraintSolver()._build_variable_registry(sk)

    monkeypatch.setenv(ANALYTIC_SOLVER_ENV, '1')
    assert try_build_analytic_system(sk.constraints, var_reg, sk) is None
    res = ConstraintSolver().solve(sk)
    assert res.converged is True

    # Supported sketch returns non-None with flag=1, None with flag=0
    sk2 = Sketch(name='supported', units=UnitSystem('mm', 'degree'))
    p0 = sk2.point(0.0 * mm, 0.0 * mm, name='p0')
    p1 = sk2.point(10.0 * mm, 2.0 * mm, name='p1')
    line = sk2.line(p0, p1, name='line')
    sk2.constrain(sk2.coincident(p0, sk2.origin), sk2.horizontal(line))
    vr2 = ConstraintSolver()._build_variable_registry(sk2)
    monkeypatch.setenv(ANALYTIC_SOLVER_ENV, '1')
    assert try_build_analytic_system(sk2.constraints, vr2, sk2) is not None
    monkeypatch.setenv(ANALYTIC_SOLVER_ENV, '0')
    assert try_build_analytic_system(sk2.constraints, vr2, sk2) is None
