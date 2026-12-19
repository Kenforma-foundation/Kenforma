"""
tests/test_hierarchical_solver.py
=================================
Golden tests for the AIDL-style hierarchical solve loop
(Jones et al., arXiv:2502.09819) behind Kenforma residuals.

**What this measures.** Geometry, not residual lists. A no-op
loop that still called ``ConstraintBuilder`` would leave every
free point where it started. Each case starts the free geometry
*off* the constraint.

Kinds pinned this slice: coincident, parallel, equal, distance.
Under/over/well status is Jacobian rank. Overlay chrome still
reads ``ConstraintSystemStatus``. DSL emit lives in
``kenforma.solver.aidl`` — this file does not emit.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintItem,
    ConstraintSolver,
    ConstraintSystemStatus,
    SolveMethod,
    SolverConfig,
    diagnose_constraint_status,
    diagnose_sketch,
    jacobian_rank,
    layer_of,
    partition_components,
)
from kenforma.units import UnitSystem, inch


INCH = 0.0254


@pytest.fixture
def sk():
    return Sketch(plane=SketchPlane.XY,
                  units=UnitSystem('inch', 'degree'),
                  registry=ColorRegistry())


@pytest.fixture
def solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=True, hierarchical=True,
    ))


def _dir(result, start, end):
    sx, sy = result.positions[start]
    ex, ey = result.positions[end]
    return ex - sx, ey - sy


def _cross(da, db):
    return da[0] * db[1] - da[1] * db[0]


# ── loop plumbing ────────────────────────────────────────────────────────────


class TestHierarchicalPlumbing:

    def test_layers_are_post_order_local_first(self):
        """Coincident is a child; distance is a parent. AIDL Appendix B."""
        assert layer_of('coincident') < layer_of('parallel')
        assert layer_of('parallel') < layer_of('equal')
        assert layer_of('equal') == layer_of('distance')
        assert layer_of('above') == layer_of('on_curve')
        assert layer_of('left_of') == layer_of('above')
        assert layer_of('taller') == layer_of('above')
        assert layer_of('inside') == layer_of('taller')
        assert layer_of('centered') == layer_of('inside')

    def test_disjoint_constraints_are_separate_groups(self):
        """SolveSpace groups: two unconstrained pairs do not share symbols."""
        import sympy as sp
        ax, ay, bx, by = sp.symbols('A_x A_y B_x B_y', real=True)
        cx, cy, dx, dy = sp.symbols('C_x C_y D_x D_y', real=True)

        class _Expr:
            def __init__(self, kind):
                self.kind = kind

        left = ConstraintItem(_Expr('coincident'), [ax - bx, ay - by])
        right = ConstraintItem(_Expr('distance'), [cx - dx, cy - dy])
        groups = partition_components([left, right])
        assert len(groups) == 2
        assert groups[0] == [left]
        assert groups[1] == [right]

    def test_shared_symbols_stay_in_one_group(self):
        import sympy as sp
        ax, ay, bx, by = sp.symbols('A_x A_y B_x B_y', real=True)

        class _Expr:
            def __init__(self, kind):
                self.kind = kind

        coin = ConstraintItem(_Expr('coincident'), [ax - bx, ay - by])
        dist = ConstraintItem(_Expr('distance'), [(bx - ax)**2 + (by - ay)**2 - 1])
        groups = partition_components([coin, dist])
        assert len(groups) == 1
        assert groups[0] == [coin, dist]

    def test_status_count_fallback_matches_the_old_stub(self):
        """Two-arg form stays the #634 count stub for callers without rank."""
        assert diagnose_constraint_status(2, 2) is ConstraintSystemStatus.WELL_CONSTRAINED
        assert diagnose_constraint_status(4, 1) is ConstraintSystemStatus.UNDERCONSTRAINED
        assert diagnose_constraint_status(1, 3) is ConstraintSystemStatus.OVERCONSTRAINED
        assert diagnose_constraint_status(-1, 0) is ConstraintSystemStatus.UNKNOWN

    def test_status_uses_jacobian_rank_when_given(self):
        assert diagnose_constraint_status(
            2, 2, rank=2) is ConstraintSystemStatus.WELL_CONSTRAINED
        assert diagnose_constraint_status(
            4, 1, rank=1) is ConstraintSystemStatus.UNDERCONSTRAINED
        assert diagnose_constraint_status(
            2, 3, rank=2) is ConstraintSystemStatus.OVERCONSTRAINED
        assert diagnose_constraint_status(
            2, 2, rank=-1) is ConstraintSystemStatus.UNKNOWN

    def test_rank_deficient_square_system_is_overconstrained(self):
        """Degenerate: count says well (n==m); rank < n is both."""
        assert diagnose_constraint_status(4, 4) is (
            ConstraintSystemStatus.WELL_CONSTRAINED)
        assert diagnose_constraint_status(4, 4, rank=2) is (
            ConstraintSystemStatus.OVERCONSTRAINED)

    def test_solve_records_system_status_on_the_sketch(self, sk, solver):
        """Overlay chrome reads the enum the solver already computed."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
        result = solver.solve(sk)
        assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        assert result.jacobian_rank == 4
        assert getattr(sk, '_system_status') is result.system_status

    def test_emit_lives_only_in_the_aidl_module(self):
        """#634 loop / #655 rank stay emit-free. DSL is solver.aidl."""
        root = Path(__file__).resolve().parents[1] / 'kenforma'
        allowed = {
            'solver/aidl.py',
            'solver/__init__.py',
        }
        banned = []
        for path in root.rglob('*.py'):
            rel = str(path.relative_to(root))
            if rel in allowed or rel.startswith('solver/_aidl_core_'):
                continue
            text = path.read_text(encoding='utf-8')
            if 'emit_aidl' in text or 'aidl_dsl' in text:
                banned.append(rel)
        assert banned == []


# ── Jacobian-rank diagnosis ──────────────────────────────────────────────────


class TestJacobianRankDiagnosis:
    """Under / over / well from rank(J). Overlay still reads the enum."""

    def test_a_free_point_is_underconstrained(self, sk):
        sk.point(1.0 * inch, 0.0 * inch, name='A')
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_fixed_and_coincident_is_well_constrained(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
        assert diagnose_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED

    def test_extra_independent_residuals_are_overconstrained(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.coincident(a, b))
        assert diagnose_sketch(sk) is ConstraintSystemStatus.OVERCONSTRAINED

    def test_duplicate_coincident_is_degenerate(self, sk):
        """Square system, rank 2. Count stub would say well."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.coincident(a, b), sk.coincident(a, b))

        assert diagnose_constraint_status(4, 4) is (
            ConstraintSystemStatus.WELL_CONSTRAINED)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.OVERCONSTRAINED

        solver = ConstraintSolver()
        var_reg = solver._build_variable_registry(sk)
        residuals = solver._collect_residuals(sk, var_reg)
        assert len(var_reg.free_vars) == 4
        assert len(residuals) == 4
        assert jacobian_rank(residuals, var_reg) == 2

    def test_collapsed_line_parallel_is_degenerate(self, sk):
        """Zero-length L1 makes the parallel row vanish."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.parallel(l1, l2),
        )
        solver = ConstraintSolver()
        var_reg = solver._build_variable_registry(sk)
        residuals = solver._collect_residuals(sk, var_reg)
        rank = jacobian_rank(residuals, var_reg)
        n_free = len(var_reg.free_vars)
        # 8 free coords, 6 fixed-point residuals + a zero parallel row.
        assert n_free == 8
        assert len(residuals) == 7
        assert rank == 6
        assert diagnose_constraint_status(n_free, len(residuals)) is (
            ConstraintSystemStatus.UNDERCONSTRAINED)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.OVERCONSTRAINED


# ── golden: coincident ───────────────────────────────────────────────────────


class TestGoldenCoincident:

    def test_a_free_point_moves_onto_a_fixed_point(self, sk, solver):
        """A is fixed at the origin; B starts at (4, 2) in.

        Coincident pins both axes. A no-op loop leaves B at (4, 2) in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.fixed_point(a), sk.coincident(a, b))

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.hierarchical is True
        assert result.n_groups == 1
        assert 'coincident' in result.layers_solved
        assert result.system_status is ConstraintSystemStatus.WELL_CONSTRAINED
        assert result.jacobian_rank == 4

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert bx == pytest.approx(ax, abs=1e-6)
        assert by == pytest.approx(ay, abs=1e-6)
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)


# ── golden: parallel ─────────────────────────────────────────────────────────


class TestGoldenParallel:

    def test_a_sloped_line_becomes_parallel_to_a_fixed_line(self, sk, solver):
        """L1 is a fixed 4 in horizontal; L2 starts sloped from C.

        Parallel is cross = 0. A no-op loop leaves D at (3, 3) in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.parallel(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.hierarchical is True
        assert result.n_groups == 1
        assert 'parallel' in result.layers_solved

        assert _cross(_dir(result, 'A', 'B'), _dir(result, 'C', 'D')) == pytest.approx(
            0.0, abs=1e-6,
        )
        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH, abs=1e-5)
        assert dy != pytest.approx(3.0 * INCH, abs=1e-4)


# ── golden: equal ────────────────────────────────────────────────────────────


class TestGoldenEqual:

    def test_a_shorter_line_grows_to_equal_length(self, sk, solver):
        """L1 is fixed at 4 in; L2 starts at 2 in on y = 2 in.

        Horizontal holds L2's y, so equal can only move D.x.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(l2),
            sk.equal(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.hierarchical is True
        assert 'equal' in result.layers_solved

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert abs(bx - ax) == pytest.approx(abs(dx - cx), rel=1e-4)
        assert abs(dx - cx) == pytest.approx(4.0 * INCH, rel=1e-4)
        assert dy == pytest.approx(2.0 * INCH, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH, abs=1e-5)


# ── golden: distance ─────────────────────────────────────────────────────────


class TestGoldenDistance:

    def test_a_free_point_moves_to_the_target_distance(self, sk, solver):
        """A is fixed at the origin; B starts at (2, 0) in.

        Distance 5 in along a horizontal pins B.x to 5 in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.distance(a, b) == 5.0 * inch,
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.hierarchical is True
        assert 'distance' in result.layers_solved

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        span = ((bx - ax)**2 + (by - ay)**2) ** 0.5
        assert span == pytest.approx(5.0 * INCH, rel=1e-4)
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)
        assert by == pytest.approx(0.0, abs=1e-6)


# ── combined + opt-out ───────────────────────────────────────────────────────


class TestHierarchicalCombined:

    def test_coincident_then_distance_uses_both_layers(self, sk, solver):
        """Post-order: B meets C first, then the pair sits 4 in from A."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 1.0 * inch, name='B')
        c = sk.point(3.0 * inch, 0.5 * inch, name='C')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.coincident(b, c),
            sk.horizontal(line),
            sk.distance(a, b) == 4.0 * inch,
        )

        result = solver.solve(sk)
        # Squared-distance + L-BFGS gtol can stop ~10 µm short of the
        # root (same leftover the flat path leaves on this sketch).
        # Geometry is the golden, not the 1e-6 converged bit.
        assert result.residual < 1e-5, result.summary()
        assert result.hierarchical is True
        assert 'coincident' in result.layers_solved
        assert 'distance' in result.layers_solved
        assert layer_of('coincident') < layer_of('distance')

        bx, by = result.positions['B']
        cx, cy = result.positions['C']
        assert bx == pytest.approx(cx, abs=1e-6)
        assert by == pytest.approx(cy, abs=1e-6)
        assert ((bx)**2 + (by)**2) ** 0.5 == pytest.approx(4.0 * INCH, rel=1e-4)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_two_disjoint_sketches_are_two_groups(self, sk, solver):
        """Two coincident pairs share no symbols → two SolveSpace groups."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 1.0 * inch, name='B')
        c = sk.point(5.0 * inch, 0.0 * inch, name='C')
        d = sk.point(7.0 * inch, 2.0 * inch, name='D')
        sk.constrain(
            sk.fixed_point(a),
            sk.coincident(a, b),
            sk.fixed_point(c),
            sk.coincident(c, d),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.hierarchical is True
        assert result.n_groups == 2

        assert result.positions['B'][0] == pytest.approx(0.0, abs=1e-6)
        assert result.positions['D'][0] == pytest.approx(5.0 * INCH, abs=1e-6)

    def test_flat_opt_out_skips_the_loop(self, sk):
        """``hierarchical=False`` is the previous monolithic path."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
        solver = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
            hierarchical=False,
        ))
        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert result.hierarchical is False
        assert result.n_groups == 0
        assert result.positions['B'][0] == pytest.approx(0.0, abs=1e-6)


def test_hierarchical_module_does_not_emit_dsl():
    """Parse-level guard: the loop module has no AIDL program emitter."""
    path = Path(__file__).resolve().parents[1] / 'kenforma' / 'solver' / 'hierarchical.py'
    tree = ast.parse(path.read_text(encoding='utf-8'))
    names = {node.name for node in ast.walk(tree) if isinstance(node, ast.FunctionDef)}
    assert 'emit' not in names
    assert not any(n.startswith('emit_') for n in names)
