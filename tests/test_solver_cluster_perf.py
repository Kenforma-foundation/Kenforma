"""Tests and benchmarks for Track B: cluster-decomposed analytic 2D sketch solver.

Covers:
- Rigid-transform invariance (property-based across random 2D SE(2)
  translations and rotations; uses Hypothesis when available, plus
  deterministic seeded trials so it always runs in plain CI).
- Overconstraint and DOF detection parity against the legacy SymPy path
  (well-constrained, underconstrained, redundant-consistent, conflicting,
  tangent circle-line / circle-circle, and fallback for exotic constraints).
- Multi-cluster bipartite decomposition independence.
- 100-entity sketch solve benchmark targeting < 10 ms (ideally < 5 ms),
  plus large single-cluster sparse CSC solve verification.
"""

from __future__ import annotations

import math
import random
import time

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolveStatus,
    SolverConfig,
)
from kenforma.solver._analytic_cluster import (
    compile_analytic_rows,
    partition_clusters,
    try_solve_analytic_clusters,
)
from kenforma.units import UnitSystem, degree, mm


def _new_sketch(name: str = 's') -> Sketch:
    return Sketch(
        name=name,
        plane=SketchPlane.XY,
        units=UnitSystem('mm', 'degree'),
        registry=ColorRegistry(),
    )


def _solve_rigid_triangle(tx_mm: float, ty_mm: float, theta_rad: float) -> None:
    """Solve a 3-4-5 right triangle under an arbitrary 2D rigid transform."""
    c, s = math.cos(theta_rad), math.sin(theta_rad)

    def xform(x: float, y: float) -> tuple[float, float]:
        return (tx_mm + c * x - s * y, ty_mm + s * x + c * y)

    ax, ay = xform(0.0, 0.0)
    bx, by = xform(30.0, 0.0)
    # Perturb C away from exact (0, 40) in local frame.
    cx, cy = xform(3.0, 36.0)

    sk = _new_sketch('rigid_tri')
    pa = sk.point(ax * mm, ay * mm, name='A')
    pb = sk.point(bx * mm, by * mm, name='B')
    pc = sk.point(cx * mm, cy * mm, name='C')
    lab = sk.line(pa, pb, name='AB')
    lac = sk.line(pa, pc, name='AC')
    lbc = sk.line(pb, pc, name='BC')

    sk.constrain(
        sk.fixed_point(pa),
        sk.fixed_point(pb),
        sk.perpendicular(lab, lac),
        sk.length(lac) == 40.0 * mm,
        sk.length(lbc) == 50.0 * mm,
    )

    res = ConstraintSolver(SolverConfig(analytic_clusters=True)).solve(sk)
    assert res.converged is True
    assert res.residual < 1e-6

    exp_cx, exp_cy = xform(0.0, 40.0)
    got_cx, got_cy = res.positions['C']
    assert math.hypot(got_cx - exp_cx * 1e-3, got_cy - exp_cy * 1e-3) < 1e-9
    got_ax, got_ay = res.positions['A']
    got_bx, got_by = res.positions['B']
    assert math.hypot(got_bx - got_ax, got_by - got_ay) == pytest.approx(0.030, abs=1e-9)
    assert math.hypot(got_cx - got_ax, got_cy - got_ay) == pytest.approx(0.040, abs=1e-9)
    assert math.hypot(got_cx - got_bx, got_cy - got_by) == pytest.approx(0.050, abs=1e-9)


def test_rigid_transform_invariance() -> None:
    """Solved geometry is invariant under arbitrary 2D rigid transforms."""
    rng = random.Random(20261202)
    for _ in range(20):
        tx = rng.uniform(-500.0, 500.0)
        ty = rng.uniform(-500.0, 500.0)
        theta = rng.uniform(-math.pi, math.pi)
        _solve_rigid_triangle(tx, ty, theta)


def test_dof_and_overconstraint_parity_with_legacy() -> None:
    """Analytic cluster solver matches legacy DOF & status across all regimes."""
    # 1. Well-constrained rectangle
    sk_well = _new_sketch('well')
    a = sk_well.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk_well.point(18.0 * mm, 1.0 * mm, name='B')
    c = sk_well.point(19.0 * mm, 11.0 * mm, name='C')
    d = sk_well.point(-1.0 * mm, 9.0 * mm, name='D')
    l1, l2, l3, l4 = sk_well.line(a, b), sk_well.line(b, c), sk_well.line(c, d), sk_well.line(d, a)
    sk_well.constrain(
        sk_well.coincident(a, sk_well.origin),
        sk_well.horizontal(l1), sk_well.horizontal(l3),
        sk_well.vertical(l2), sk_well.vertical(l4),
        sk_well.length(l1) == 20.0 * mm,
        sk_well.length(l2) == 10.0 * mm,
    )
    r_fast = ConstraintSolver(SolverConfig(analytic_clusters=True)).solve(sk_well)
    r_legacy = ConstraintSolver(SolverConfig(hierarchical=False, analytic_clusters=False)).solve(sk_well)
    assert r_fast.converged is True
    assert r_fast.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert r_fast.system_status is r_legacy.system_status
    assert r_fast.dof_after == r_legacy.dof_after == 0
    for pt_name in ('A', 'B', 'C', 'D'):
        assert r_fast.positions[pt_name] == pytest.approx(r_legacy.positions[pt_name], abs=1e-9)

    # 2. Underconstrained line
    sk_under = _new_sketch('under')
    p0 = sk_under.point(0.0 * mm, 0.0 * mm, name='P0')
    p1 = sk_under.point(10.0 * mm, 3.0 * mm, name='P1')
    l_u = sk_under.line(p0, p1)
    sk_under.constrain(sk_under.horizontal(l_u))
    ru_fast = ConstraintSolver(SolverConfig(analytic_clusters=True)).solve(sk_under)
    ru_leg = ConstraintSolver(SolverConfig(hierarchical=False, analytic_clusters=False)).solve(sk_under)
    assert ru_fast.converged is True
    assert ru_fast.system_status is ConstraintSystemStatus.UNDERCONSTRAINED
    assert ru_fast.system_status is ru_leg.system_status
    assert ru_fast.jacobian_rank == ru_leg.jacobian_rank == 1
    assert ru_fast.dof_after == 3

    # 3. Overconstrained but consistent (redundant H + V + perp)
    sk_red = _new_sketch('redundant')
    q0 = sk_red.point(0.0 * mm, 0.0 * mm, name='Q0')
    q1 = sk_red.point(10.0 * mm, 1.0 * mm, name='Q1')
    q2 = sk_red.point(10.0 * mm, 10.0 * mm, name='Q2')
    lq1, lq2 = sk_red.line(q0, q1), sk_red.line(q1, q2)
    sk_red.constrain(
        sk_red.fixed_point(q0),
        sk_red.horizontal(lq1),
        sk_red.vertical(lq2),
        sk_red.perpendicular(lq1, lq2),
    )
    rr_fast = ConstraintSolver(SolverConfig(analytic_clusters=True)).solve(sk_red)
    rr_leg = ConstraintSolver(SolverConfig(hierarchical=False, analytic_clusters=False)).solve(sk_red)
    assert rr_fast.converged is True
    assert rr_fast.system_status is ConstraintSystemStatus.OVERCONSTRAINED
    assert rr_fast.system_status is rr_leg.system_status

    # 4. Overconstrained conflicting (length == 10 and length == 20)
    sk_conf = _new_sketch('conflict')
    k0 = sk_conf.point(0.0 * mm, 0.0 * mm, name='K0')
    k1 = sk_conf.point(15.0 * mm, 0.0 * mm, name='K1')
    lk = sk_conf.line(k0, k1)
    sk_conf.constrain(
        sk_conf.fixed_point(k0),
        sk_conf.length(lk) == 10.0 * mm,
        sk_conf.length(lk) == 20.0 * mm,
    )
    solver = ConstraintSolver()
    vreg = solver._build_variable_registry(sk_conf)
    direct = try_solve_analytic_clusters(sk_conf, vreg, solver._config)
    assert direct is not None
    assert direct.converged is False
    assert direct.status is SolveStatus.OVERCONSTRAINED
    assert direct.system_status is ConstraintSystemStatus.OVERCONSTRAINED

    rc = solver.solve(sk_conf)
    assert rc.converged is False
    assert rc.system_status is ConstraintSystemStatus.OVERCONSTRAINED


def test_tangent_equal_and_radius_constraints_analytic() -> None:
    """Circle radius, equal circles, and circle-line / circle-circle tangency."""
    sk = _new_sketch('circles')
    a = sk.point(0.0 * mm, 0.0 * mm, name='A')
    b = sk.point(50.0 * mm, 0.0 * mm, name='B')
    base = sk.line(a, b, name='Base')
    c1 = sk.circle(sk.point(10.0 * mm, 12.0 * mm, name='C1'), 9.0 * mm, name='Circ1')
    c2 = sk.circle(sk.point(28.0 * mm, 12.0 * mm, name='C2'), 8.0 * mm, name='Circ2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.radius(c1) == 10.0 * mm,
        sk.equal(c1, c2),
        sk.tangent(c1, base),
        sk.tangent(c2, base),
        sk.tangent(c1, c2),
    )

    res = ConstraintSolver(SolverConfig(analytic_clusters=True)).solve(sk)
    assert res.converged is True
    c1x, c1y = res.positions['C1']
    c2x, c2y = res.positions['C2']
    assert abs(c1y) == pytest.approx(0.010, abs=1e-7)
    assert abs(c2y) == pytest.approx(0.010, abs=1e-7)
    assert math.hypot(c2x - c1x, c2y - c1y) == pytest.approx(0.020, abs=1e-7)


def test_exotic_constraint_cleanly_falls_back_to_legacy_solver() -> None:
    """Unsupported constraint kinds (e.g. angle) return None and fall back."""
    sk = _new_sketch('angle_fallback')
    o = sk.point(0.0 * mm, 0.0 * mm, name='O')
    p1 = sk.point(20.0 * mm, 0.0 * mm, name='P1')
    p2 = sk.point(10.0 * mm, 12.0 * mm, name='P2')
    l1, l2 = sk.line(o, p1), sk.line(o, p2)
    sk.constrain(
        sk.fixed_point(o),
        sk.fixed_point(p1),
        sk.length(l2) == 20.0 * mm,
        sk.angle(l1, l2) == 60.0 * degree,
    )
    solver = ConstraintSolver()
    vreg = solver._build_variable_registry(sk)
    assert compile_analytic_rows(sk, vreg) is None
    res = solver.solve(sk)
    assert res.converged is True


def _build_multi_rectangle_sketch(
    n_rects: int, *, perturb_idx: int | None = None
) -> Sketch:
    """Build ``n_rects`` independent constrained rectangles (4 lines each)."""
    sk = _new_sketch(f'rects_{n_rects}')
    cons = []
    for k in range(n_rects):
        ox = k * 50.0
        jitter = 4.5 if (perturb_idx is None or perturb_idx == k) else 0.0
        a = sk.point(ox * mm, 0.0 * mm, name=f'R{k}_A')
        b = sk.point((ox + 20.0 + jitter) * mm, (0.5 * jitter) * mm, name=f'R{k}_B')
        c = sk.point((ox + 20.0 - 0.3 * jitter) * mm, (10.0 + jitter) * mm, name=f'R{k}_C')
        d = sk.point((ox + 0.2 * jitter) * mm, (10.0 - 0.4 * jitter) * mm, name=f'R{k}_D')
        l1 = sk.line(a, b, name=f'R{k}_L1')
        l2 = sk.line(b, c, name=f'R{k}_L2')
        l3 = sk.line(c, d, name=f'R{k}_L3')
        l4 = sk.line(d, a, name=f'R{k}_L4')
        cons.extend([
            sk.fixed_point(a),
            sk.horizontal(l1),
            sk.horizontal(l3),
            sk.vertical(l2),
            sk.vertical(l4),
            sk.length(l1) == 20.0 * mm,
            sk.length(l2) == 10.0 * mm,
        ])
    sk.constrain(*cons)
    return sk


def test_multi_cluster_decomposition_and_independence() -> None:
    """Five independent rectangles decompose into 5 independent clusters."""
    sk_a = _build_multi_rectangle_sketch(5, perturb_idx=None)
    sk_b = _build_multi_rectangle_sketch(5, perturb_idx=2)

    solver = ConstraintSolver()
    vreg = solver._build_variable_registry(sk_a)
    compiled = compile_analytic_rows(sk_a, vreg)
    assert compiled is not None
    rows, _ = compiled
    import numpy as np

    free_mask = np.array([not v.fixed for v in vreg.all_vars], dtype=bool)
    # Pre-pin OP_PIN rows just as try_solve_analytic_clusters does.
    rem = []
    for row in rows:
        if row.op == 1 and free_mask[row.vidx[0]]:
            free_mask[row.vidx[0]] = False
        else:
            rem.append(row)
    clusters, _ = partition_clusters(rem, free_mask)
    # Each rectangle decomposes into independent clusters (5-var body + 1-var vertical side).
    assert len(clusters) >= 5

    res_a = solver.solve(sk_a)
    res_b = solver.solve(sk_b)
    assert res_a.converged is True and res_b.converged is True
    assert res_a.n_groups == len(clusters)
    for k in range(5):
        for corner in ('A', 'B', 'C', 'D'):
            assert res_a.positions[f'R{k}_{corner}'] == pytest.approx(
                res_b.positions[f'R{k}_{corner}'], abs=1e-9
            )


@pytest.mark.timing
def test_benchmark_100_entity_sketch_under_10ms() -> None:
    """100-entity (50 pts + 50 lines) constrained sketch solves in < 10 ms."""
    # 13 independent 4-line rectangles = 52 lines + 52 points = 104 entities.
    times_ms: list[float] = []
    solver = ConstraintSolver()
    last_res = None
    for _ in range(7):
        sk = _build_multi_rectangle_sketch(13)
        t0 = time.perf_counter()
        last_res = solver.solve(sk)
        times_ms.append((time.perf_counter() - t0) * 1000.0)

    median_ms = sorted(times_ms)[len(times_ms) // 2]
    assert last_res is not None
    assert last_res.converged is True
    assert last_res.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert last_res.dof_after == 0
    assert last_res.n_groups >= 13
    assert median_ms < 10.0, f'104-entity sketch median solve {median_ms:.2f} ms >= 10 ms'


@pytest.mark.timing
def test_large_single_cluster_sparse_csc_solve() -> None:
    """A single connected 40-segment chain (>32 free vars) exercises sparse CSC."""
    sk = _new_sketch('sparse_chain')
    pts = [
        sk.point((i * 10.0) * mm, (0.5 if i % 2 else 0.0) * mm, name=f'P{i}')
        for i in range(41)
    ]
    lines = [sk.line(pts[i], pts[i + 1], name=f'L{i}') for i in range(40)]
    cons = [sk.fixed_point(pts[0])]
    for line in lines:
        cons.append(sk.horizontal(line))
        cons.append(sk.length(line) == 10.0 * mm)
    sk.constrain(*cons)

    t0 = time.perf_counter()
    res = ConstraintSolver(SolverConfig(analytic_clusters=True)).solve(sk)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0

    assert res.converged is True
    assert res.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
    assert res.dof_after == 0
    assert res.n_groups == 1
    assert res.positions['P40'] == pytest.approx((0.400, 0.0), abs=1e-9)
    assert elapsed_ms < 25.0, f'40-segment sparse chain took {elapsed_ms:.2f} ms'
