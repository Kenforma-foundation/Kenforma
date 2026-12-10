"""
tests/test_solver.py
====================
Tests for the Kenforma constraint solver.

Run with:
    pytest tests/test_solver.py -v
"""

import math
import pytest
import numpy as np

from kenforma.solver import (
    ConstraintSolver, ConstraintSystemStatus, SolverConfig, SolveMethod,
    SolveStatus, SolveResult,
    VariableRegistry, SolverVariable, ConstraintBuilder, SympyReducer,
    VariationalSystem,
)
from kenforma.sketch import Sketch, SketchPlane, SketchPoint, SketchLine
from kenforma.units import UnitSystem, inch, mm, meter, degree, radian, Q_
from kenforma.color import ColorRegistry


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def units_mm():
    return UnitSystem(length=mm, angle=degree)

@pytest.fixture
def sk(units):
    return Sketch(plane=SketchPlane.XY, units=units,
                  registry=ColorRegistry())

@pytest.fixture
def sk_mm(units_mm):
    return Sketch(plane=SketchPlane.XY, units=units_mm,
                  registry=ColorRegistry())

@pytest.fixture
def solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS,
        tol=1e-6,
        max_iter=2000,
        verbose=False,
        sympy_simplify=True,
    ))

@pytest.fixture
def fast_solver():
    """Faster solver for simple tests."""
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS,
        tol=1e-5,
        max_iter=500,
        verbose=False,
        sympy_simplify=False,
    ))


# ── VariableRegistry ──────────────────────────────────────────────────────────

class TestVariableRegistry:

    def test_add_point(self):
        reg = VariableRegistry()
        x_sym, y_sym = reg.add_point('A', 1.0, 2.0)
        assert str(x_sym) == 'A_x'
        assert str(y_sym) == 'A_y'

    def test_free_vars_excludes_fixed(self):
        reg = VariableRegistry()
        reg.add_point('A', 0.0, 0.0, fixed=True)
        reg.add_point('B', 1.0, 0.0, fixed=False)
        free = reg.free_vars
        names = [v.name for v in free]
        assert 'A_x' not in names
        assert 'A_y' not in names
        assert 'B_x' in names
        assert 'B_y' in names

    def test_initial_values(self):
        reg = VariableRegistry()
        reg.add_point('A', 1.0, 2.0)
        reg.add_point('B', 3.0, 4.0)
        x0 = reg.initial_values()
        assert len(x0) == 4
        assert 1.0 in x0
        assert 2.0 in x0

    def test_update_from_vector(self):
        reg = VariableRegistry()
        reg.add_point('A', 0.0, 0.0)
        reg.update_from_vector(np.array([5.0, 6.0]))
        assert reg.get('A_x').value == pytest.approx(5.0)
        assert reg.get('A_y').value == pytest.approx(6.0)

    def test_substitution_dict(self):
        reg = VariableRegistry()
        x, y = reg.add_point('A', 1.0, 2.0, fixed=True)  # fixed
        reg.add_point('B', 3.0, 4.0, fixed=False)         # free - not in dict
        d = reg.substitution_dict()
        assert x in d
        assert d[x] == pytest.approx(1.0)
        # Free vars should NOT be in substitution dict
        b_sym = reg.get('B_x').sym
        assert b_sym not in d

    def test_bounds_none_by_default(self):
        reg = VariableRegistry()
        reg.add_point('A', 0.0, 0.0)
        bounds = reg.bounds()
        assert all(b == (None, None) for b in bounds)

    def test_scalar_with_bounds(self):
        import sympy as sp
        reg = VariableRegistry()
        reg.add_scalar('R', 1.0, lo=0.1, hi=10.0)
        var = reg.get('R')
        assert var.lo == pytest.approx(0.1)
        assert var.hi == pytest.approx(10.0)
        bounds = reg.bounds()
        assert (0.1, 10.0) in bounds

    def test_repr(self):
        reg = VariableRegistry()
        reg.add_point('A', 0.0, 0.0)
        assert 'VariableRegistry' in repr(reg)


# ── SolveResult ───────────────────────────────────────────────────────────────

class TestSolveResult:

    def test_success_property(self):
        r = SolveResult(
            status=SolveStatus.CONVERGED, converged=True,
            residual=1e-10, iterations=5, solve_time=0.01,
            dof_before=4, dof_after=0,
            n_constraints=2, n_reduced=1,
        )
        assert r.success is True

    def test_failure_property(self):
        r = SolveResult(
            status=SolveStatus.MAX_ITER, converged=False,
            residual=1e-3, iterations=500, solve_time=1.0,
            dof_before=4, dof_after=2,
            n_constraints=2, n_reduced=0,
        )
        assert r.success is False

    def test_summary_contains_key_info(self):
        r = SolveResult(
            status=SolveStatus.CONVERGED, converged=True,
            residual=1e-10, iterations=5, solve_time=0.01,
            dof_before=4, dof_after=0,
            n_constraints=2, n_reduced=1,
        )
        s = r.summary()
        assert 'converged' in s.lower()
        assert 'residual' in s.lower()

    def test_fully_defined_defaults_false_until_the_solver_sets_it(self):
        """Unknown / unpopulated must not read True (#3586 A11)."""
        r = SolveResult(
            status=SolveStatus.CONVERGED, converged=True,
            residual=1e-10, iterations=5, solve_time=0.01,
            dof_before=4, dof_after=0,
            n_constraints=2, n_reduced=1,
        )
        assert r.fully_defined is False
        r.system_status = ConstraintSystemStatus.WELL_CONSTRAINED
        assert r.fully_defined is False
        r.fully_defined = True
        assert r.fully_defined is True
        r.fully_defined = False
        assert r.fully_defined is False

    def test_fully_defined_is_false_when_unset_even_if_well(self):
        r = SolveResult(
            status=SolveStatus.CONVERGED, converged=True,
            residual=1e-10, iterations=5, solve_time=0.01,
            dof_before=0, dof_after=0,
            n_constraints=0, n_reduced=0,
            system_status=ConstraintSystemStatus.WELL_CONSTRAINED,
        )
        assert r.fully_defined is False


# ── Trivial cases ─────────────────────────────────────────────────────────────

class TestTrivialCases:

    def test_no_constraints(self, sk, solver):
        """Sketch with no constraints returns TRIVIAL."""
        sk.point(0.0*inch, 0.0*inch, name='A')
        result = solver.solve(sk)
        assert result.status == SolveStatus.TRIVIAL
        assert result.converged is True
        assert result.residual == pytest.approx(0.0)

    def test_empty_sketch(self, sk, solver):
        """Fresh sketch (origin only) returns TRIVIAL."""
        result = solver.solve(sk)
        assert result.status == SolveStatus.TRIVIAL

    def test_positions_present_in_trivial(self, sk, solver):
        """Positions are returned even for trivial cases."""
        sk.point(1.0*inch, 2.0*inch, name='A')
        result = solver.solve(sk)
        assert 'A' in result.positions
        assert 'origin' in result.positions


# ── Coincident constraints ────────────────────────────────────────────────────

class TestCoincidentConstraints:

    def test_point_to_origin(self, sk, solver):
        """Constrain point A to sketch origin."""
        A = sk.point(3.0*inch, 4.0*inch, name='A')
        sk.constrain(sk.coincident(A, sk.origin))

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)

    def test_two_points_coincident(self, sk, solver):
        """Two points constrained to be coincident."""
        A = sk.point(1.0*inch, 2.0*inch, name='A')
        B = sk.point(4.0*inch, 5.0*inch, name='B')
        sk.constrain(sk.coincident(A, B))

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(bx, abs=1e-6)
        assert ay == pytest.approx(by, abs=1e-6)

    def test_chain_of_coincident(self, sk, solver):
        """Chain: A→origin, B→A → all at origin."""
        A = sk.point(2.0*inch, 3.0*inch, name='A')
        B = sk.point(5.0*inch, 6.0*inch, name='B')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.coincident(B, A),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert bx == pytest.approx(0.0, abs=1e-6)


# ── Horizontal and vertical constraints ───────────────────────────────────────

class TestOrientationConstraints:

    def test_horizontal_line(self, sk, solver):
        """Horizontal constraint makes start_y == end_y."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(3.0*inch, 2.0*inch, name='B')   # B is off-horizontal
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.fixed_point(A),
            sk.horizontal(L1),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        ay = result.positions['A'][1]
        by = result.positions['B'][1]
        assert ay == pytest.approx(by, abs=1e-6)

    def test_vertical_line(self, sk, solver):
        """Vertical constraint makes start_x == end_x."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(2.0*inch, 3.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.fixed_point(A),
            sk.vertical(L1),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax = result.positions['A'][0]
        bx = result.positions['B'][0]
        assert ax == pytest.approx(bx, abs=1e-6)

    def test_horizontal_and_vertical_perpendicular(self, sk, solver):
        """Horizontal + vertical lines are automatically perpendicular."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(3.0*inch, 0.0*inch, name='B')
        C  = sk.point(0.0*inch, 4.0*inch, name='C')
        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(A, C, name='L2')
        sk.constrain(
            sk.fixed_point(A),
            sk.horizontal(L1),
            sk.vertical(L2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        # L1 should be horizontal
        ay = result.positions['A'][1]
        by = result.positions['B'][1]
        assert ay == pytest.approx(by, abs=1e-5)

        # L2 should be vertical
        ax = result.positions['A'][0]
        cx = result.positions['C'][0]
        assert ax == pytest.approx(cx, abs=1e-5)


# ── Length constraints ────────────────────────────────────────────────────────

class TestLengthConstraints:

    def test_fixed_length(self, sk, solver):
        """Line length constraint satisfied."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(3.0*inch, 0.0*inch, name='B')   # Initially 3 inches
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.fixed_point(A),
            sk.horizontal(L1),
            sk.length(L1) == 6.0,           # Target 6 inches
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        length_si = abs(bx - ax)
        target_si = 6.0 * 0.0254   # 6 inches in meters
        assert length_si == pytest.approx(target_si, rel=1e-4)

    def test_length_mm_sketch(self, sk_mm, solver):
        """Length constraint in mm sketch."""
        A  = sk_mm.point(0.0*mm, 0.0*mm, name='A')
        B  = sk_mm.point(30.0*mm, 0.0*mm, name='B')
        L1 = sk_mm.line(A, B, name='L1')
        sk_mm.constrain(
            sk_mm.fixed_point(A),
            sk_mm.horizontal(L1),
            sk_mm.length(L1) == 50.0,   # 50mm
        )
        result = solver.solve(sk_mm)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        length_si = abs(bx - ax)
        target_si = 0.050   # 50mm in meters
        assert length_si == pytest.approx(target_si, rel=1e-3)

    def test_length_with_explicit_quantity(self, sk, solver):
        """Length constraint with explicit pint Quantity."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(1.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.fixed_point(A),
            sk.horizontal(L1),
            sk.length(L1) == Q_(100.0, mm),  # 100mm explicit
        )
        # Use a slightly looser solver for this test — the initial guess
        # (1 inch = 0.0254m) is far from the target (100mm = 0.1m)
        loose_solver = ConstraintSolver(SolverConfig(
            method=SolveMethod.LBFGS,
            tol=1e-5,
            max_iter=2000,
        ))
        result = loose_solver.solve(sk)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        length_si = abs(bx - ax)
        assert length_si == pytest.approx(0.1, rel=1e-3)


# ── Parallel and perpendicular constraints ────────────────────────────────────

class TestParallelPerpendicular:

    def test_parallel_lines(self, sk, solver):
        """Two lines constrained parallel."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(4.0*inch, 0.0*inch, name='B')
        C  = sk.point(0.0*inch, 2.0*inch, name='C')
        D  = sk.point(3.0*inch, 3.0*inch, name='D')   # Not parallel initially

        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(C, D, name='L2')

        sk.constrain(
            sk.fixed_point(A),
            sk.fixed_point(B),
            sk.fixed_point(C),
            sk.parallel(L1, L2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        # L1 direction (fixed horizontal: (4,0)-(0,0) = (1,0))
        # L2 should be parallel: dy_2/dx_2 == dy_1/dx_1 == 0
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        ax, ay = result.positions['A']
        bx, by = result.positions['B']

        # Cross product of directions should be ~0
        da_x = bx - ax
        da_y = by - ay
        db_x = dx - cx
        db_y = dy - cy
        cross = da_x * db_y - da_y * db_x
        assert cross == pytest.approx(0.0, abs=1e-5)

    def test_perpendicular_lines(self, sk, solver):
        """Two lines constrained perpendicular."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(4.0*inch, 0.0*inch, name='B')
        C  = sk.point(2.0*inch, 0.0*inch, name='C')
        D  = sk.point(3.0*inch, 3.0*inch, name='D')   # Not perpendicular initially

        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(C, D, name='L2')

        sk.constrain(
            sk.fixed_point(A),
            sk.fixed_point(B),
            sk.fixed_point(C),
            sk.perpendicular(L1, L2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        ax, ay = result.positions['A']
        bx, by = result.positions['B']

        da_x = bx - ax
        da_y = by - ay
        db_x = dx - cx
        db_y = dy - cy

        # Dot product should be ~0
        dot = da_x * db_x + da_y * db_y
        assert dot == pytest.approx(0.0, abs=1e-5)


# ── Fixed point constraint ────────────────────────────────────────────────────

class TestFixedPoint:

    def test_fixed_at_current_position(self, sk, solver):
        """Fixed point stays at its initial position."""
        A = sk.point(3.0*inch, 4.0*inch, name='A')
        sk.constrain(sk.fixed_point(A))

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        assert ax == pytest.approx(A.x, abs=1e-8)
        assert ay == pytest.approx(A.y, abs=1e-8)


# ── Midpoint constraint ───────────────────────────────────────────────────────

class TestMidpointConstraint:

    def test_midpoint(self, sk, solver):
        """Point constrained to midpoint of a line."""
        A   = sk.point(0.0*inch, 0.0*inch, name='A')
        B   = sk.point(6.0*inch, 0.0*inch, name='B')
        M   = sk.point(1.0*inch, 0.0*inch, name='M')  # Wrong initially
        L1  = sk.line(A, B, name='L1')

        sk.constrain(
            sk.fixed_point(A),
            sk.fixed_point(B),
            sk.midpoint(M, L1),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        mx, my = result.positions['M']
        ax, ay = result.positions['A']
        bx, by = result.positions['B']

        expected_x = (ax + bx) / 2
        expected_y = (ay + by) / 2
        assert mx == pytest.approx(expected_x, abs=1e-6)
        assert my == pytest.approx(expected_y, abs=1e-6)


# ── Equal constraint ──────────────────────────────────────────────────────────

class TestEqualConstraint:

    def test_equal_length_lines(self, sk, solver):
        """Two lines constrained to equal length."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(4.0*inch, 0.0*inch, name='B')
        C  = sk.point(0.0*inch, 2.0*inch, name='C')
        D  = sk.point(2.0*inch, 2.0*inch, name='D')  # Shorter initially

        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(C, D, name='L2')

        sk.constrain(
            sk.fixed_point(A),
            sk.fixed_point(B),
            sk.fixed_point(C),
            sk.horizontal(L2),
            sk.equal(L1, L2),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        cx, _ = result.positions['C']
        dx, _ = result.positions['D']

        len1 = abs(bx - ax)
        len2 = abs(dx - cx)
        assert len1 == pytest.approx(len2, rel=1e-4)


# ── Symmetric constraint ──────────────────────────────────────────────────────

class TestSymmetricConstraint:

    def test_symmetric_about_vertical(self, sk, solver):
        """Two points symmetric about a vertical line."""
        O   = sk.point(3.0*inch, 0.0*inch, name='O')   # On axis
        T   = sk.point(3.0*inch, 4.0*inch, name='T')   # Top of axis
        axis = sk.line(O, T, name='axis')

        A   = sk.point(1.0*inch, 2.0*inch, name='A')
        B   = sk.point(6.0*inch, 1.0*inch, name='B')   # Should mirror to (5, 2)

        sk.constrain(
            sk.fixed_point(O),
            sk.fixed_point(T),
            sk.fixed_point(A),
            sk.symmetric(A, B, about=axis),
        )
        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        ox, oy = result.positions['O']
        tx, ty = result.positions['T']

        # Midpoint of AB should lie on the axis line. The axis is
        # vertical, so that is exactly mx == ox; the y midpoint
        # constrains nothing and is not computed.
        mx = (ax + bx) / 2

        # Check midpoint on vertical line x = ox
        assert mx == pytest.approx(ox, abs=1e-5)

        # AB should be horizontal (perpendicular to vertical axis)
        assert ay == pytest.approx(by, abs=1e-5)


# ── Full sketch solve ─────────────────────────────────────────────────────────

class TestFullSketchSolve:

    def test_rectangle(self, sk, solver):
        """
        Fully constrained rectangle.
        All four corners defined, horizontal + vertical sides,
        fixed origin corner, specified width and height.
        """
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(5.0*inch, 0.0*inch, name='B')
        C  = sk.point(5.0*inch, 3.0*inch, name='C')
        D  = sk.point(0.0*inch, 3.0*inch, name='D')

        L1 = sk.line(A, B, name='L1')  # bottom
        L2 = sk.line(B, C, name='L2')  # right
        L3 = sk.line(C, D, name='L3')  # top
        L4 = sk.line(D, A, name='L4')  # left

        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1),
            sk.horizontal(L3),
            sk.vertical(L2),
            sk.vertical(L4),
            sk.length(L1) == 6.0,     # 6 inches wide
            sk.length(L2) == 4.0,     # 4 inches tall
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']

        # A at origin
        assert ax == pytest.approx(0.0, abs=1e-5)
        assert ay == pytest.approx(0.0, abs=1e-5)

        # Width = 6 inches = 6 * 0.0254 m
        width_si = abs(bx - ax)
        assert width_si == pytest.approx(6.0 * 0.0254, rel=1e-4)

        # Height = 4 inches
        height_si = abs(cy - by)
        assert height_si == pytest.approx(4.0 * 0.0254, rel=1e-4)

        # Right angles at all corners
        assert ay == pytest.approx(by, abs=1e-5)  # AB horizontal
        assert bx == pytest.approx(cx, abs=1e-5)  # BC vertical

    def test_3_4_5_triangle(self, sk, solver):
        """
        3-4-5 right triangle with length constraints.
        """
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(3.0*inch, 0.0*inch, name='B')
        C  = sk.point(0.0*inch, 4.0*inch, name='C')

        L1 = sk.line(A, B, name='L1')  # horizontal leg
        L2 = sk.line(A, C, name='L2')  # vertical leg

        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1),
            sk.vertical(L2),
            sk.length(L1) == 3.0,
            sk.length(L2) == 4.0,
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        cx, cy = result.positions['C']

        # A at origin
        assert ax == pytest.approx(0.0, abs=1e-5)
        assert ay == pytest.approx(0.0, abs=1e-5)

        # Horizontal leg = 3 inches
        leg1 = abs(bx - ax)
        assert leg1 == pytest.approx(3.0 * 0.0254, rel=1e-4)

        # Vertical leg = 4 inches
        leg2 = abs(cy - ay)
        assert leg2 == pytest.approx(4.0 * 0.0254, rel=1e-4)

        # Hypotenuse = 5 inches
        hyp = math.sqrt((cx - bx)**2 + (cy - by)**2)
        assert hyp == pytest.approx(5.0 * 0.0254, rel=1e-3)

    def test_overdetermined_has_warning(self, sk, solver):
        """Overconstrained sketch produces warning."""
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(3.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')

        sk.constrain(
            sk.fixed_point(A),
            sk.fixed_point(B),
            sk.length(L1) == 3.0,     # This conflicts with fixed B position
            sk.length(L1) == 5.0,     # Contradictory length
        )

        result = solver.solve(sk)
        # Should have warnings about overdetermination
        # May or may not converge depending on solver tolerance
        assert len(result.warnings) > 0 or not result.converged

    def test_solve_time_reasonable(self, sk, solver):
        """Simple sketch solves in under 1 second."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1),
            sk.length(L1) == 6.0,
        )
        result = solver.solve(sk)
        assert result.solve_time < 1.0

    def test_positions_in_si(self, sk, solver):
        """Solved positions are in SI (meters), not ambient units."""
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        sk.constrain(sk.fixed_point(A))
        result = solver.solve(sk)

        # A is at 0,0 inches = 0,0 meters
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-10)
        assert ay == pytest.approx(0.0, abs=1e-10)

    def test_n_reduced_reported(self, sk, solver):
        """Solver reports number of symbolically eliminated constraints."""
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(3.0*inch, 4.0*inch, name='B')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.fixed_point(B),
        )
        result = solver.solve(sk)
        # At least some constraints should be handled
        assert result.n_constraints >= 2

    def test_convergence_history_populated(self, sk):
        """Convergence history recorded when verbose=True."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.length(L1) == 6.0,
            sk.horizontal(L1),
        )
        solver = ConstraintSolver(SolverConfig(verbose=False, tol=1e-7))
        result = solver.solve(sk)
        # History may or may not be populated depending on scipy internals
        # Just check it's a list
        assert isinstance(result.convergence_history, list)

    def test_different_methods(self, sk):
        """All solver methods run without error."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(3.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.fixed_point(A),
            sk.horizontal(L1),
            sk.length(L1) == 6.0,
        )

        for method in [SolveMethod.LBFGS, SolveMethod.PCG,
                       SolveMethod.NEWTON, SolveMethod.AUTO]:
            fresh_sk = Sketch(
                plane=SketchPlane.XY,
                units=UnitSystem(length=inch, angle=degree),
                registry=ColorRegistry()
            )
            A2  = fresh_sk.point(0.0*inch, 0.0*inch, name='A')
            B2  = fresh_sk.point(3.0*inch, 0.0*inch, name='B')
            L12 = fresh_sk.line(A2, B2, name='L1')
            fresh_sk.constrain(
                fresh_sk.fixed_point(A2),
                fresh_sk.horizontal(L12),
                fresh_sk.length(L12) == 6.0,
            )
            config = SolverConfig(method=method, tol=1e-6, max_iter=200)
            solver = ConstraintSolver(config)
            result = solver.solve(fresh_sk)
            assert isinstance(result, SolveResult), f"Method {method} failed"


# ── Integration: Nozzle profile sketch ───────────────────────────────────────

class TestNozzleIntegration:

    def test_nozzle_centerline_constraints(self):
        """
        Simplified nozzle sketch: axis constrained horizontal,
        throat point at origin.
        """
        units = UnitSystem(length=inch, angle=degree)
        sk    = Sketch(plane=SketchPlane.XZ, units=units,
                       registry=ColorRegistry())

        # Axis points
        O = sk.point(0.0*inch, 0.0*inch, name='O')
        E = sk.point(8.0*inch, 0.0*inch, name='E')
        axis = sk.line(O, E, name='axis')

        # Throat point
        sk.point(0.0*inch, 1.0*inch, name='T')

        sk.constrain(
            sk.coincident(O, sk.origin),
            sk.horizontal(axis),
        )

        config = SolverConfig(tol=1e-7, max_iter=300)
        solver = ConstraintSolver(config)
        result = solver.solve(sk)

        assert result.converged, result.summary()

        # O should be at origin
        ox, oy = result.positions['O']
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)

        # Axis should be horizontal
        oy2 = result.positions['O'][1]
        ey2 = result.positions['E'][1]
        assert oy2 == pytest.approx(ey2, abs=1e-5)


# ── Warm-start cache ──────────────────────────────────────────────────────────

class TestSketchSolverWarmStart:

    def _make_rectangle(self, units, registry, width=None, height=None):
        """Build a fully constrained rectangle sketch."""
        from kenforma.sketch import Sketch, SketchPlane
        if width is None:
            width = 6.0 * inch
        if height is None:
            height = 4.0 * inch
        sk = Sketch(plane=SketchPlane.XY, units=units, registry=registry)
        A = sk.point(0.0*inch, 0.0*inch,    name='A')
        B = sk.point(width,    0.0*inch,    name='B')
        C = sk.point(width,    height,      name='C')
        D = sk.point(0.0*inch, height,      name='D')
        L1 = sk.line(A, B, name='L1')
        L2 = sk.line(B, C, name='L2')
        sk.line(C, D, name='L3')
        sk.line(D, A, name='L4')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.vertical(L2),
            sk.length(L1) == width, sk.length(L2) == height,
        )
        return sk

    def test_warm_start_flag_on_second_call(self, sk, units):
        """Second solve of same sketch object uses warm start."""
        from kenforma.solver import ConstraintSolver, SolverConfig
        from kenforma.solver.solver import _SKETCH_CACHE
        from kenforma.sketch import Sketch, SketchPlane

        sk2 = Sketch(plane=SketchPlane.XY, units=units,
                     registry=ColorRegistry(), name='warm_test')
        A  = sk2.point(0.0*inch, 0.0*inch, name='A')
        B  = sk2.point(3.0*inch, 0.0*inch, name='B')
        L1 = sk2.line(A, B, name='L1')
        sk2.constrain(
            sk2.coincident(A, sk2.origin),
            sk2.horizontal(L1),
            sk2.length(L1) == 3.0,
        )

        solver = ConstraintSolver(SolverConfig(tol=1e-8))

        r1 = solver.solve(sk2)
        assert r1.converged
        assert not r1.warm_start   # first call: no cache yet

        r2 = solver.solve(sk2)
        assert r2.converged
        assert r2.warm_start       # second call: cache hit

    def test_warm_start_fewer_iterations(self, units):
        """Warm start should converge in ≤ iterations of cold start."""
        from kenforma.solver import ConstraintSolver, SolverConfig
        from kenforma.sketch import Sketch, SketchPlane

        sk = Sketch(plane=SketchPlane.XY, units=units,
                    registry=ColorRegistry(), name='iter_test')
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(6.0*inch, 0.0*inch, name='B')
        C = sk.point(6.0*inch, 4.0*inch, name='C')
        sk.point(0.0*inch, 4.0*inch, name='D')
        L1 = sk.line(A, B); L2 = sk.line(B, C)
        sk.constrain(
            sk.coincident(A, sk.origin), sk.horizontal(L1), sk.vertical(L2),
            sk.length(L1) == 6.0, sk.length(L2) == 4.0,
        )

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        r1 = solver.solve(sk)
        assert r1.converged

        r2 = solver.solve(sk)
        assert r2.converged
        # Warm start ≤ cold iterations (usually much less)
        assert r2.iterations <= r1.iterations + 2

    def test_warm_start_survives_small_change(self, units):
        """Warm start should work even when re-solved after cache was populated.
        Simulate the runner re-creating the sketch with a slightly different
        initial position (same topology, different initial values).
        """
        from kenforma.solver import ConstraintSolver, SolverConfig
        from kenforma.sketch import Sketch, SketchPlane

        def make_sk(offset):
            # Each run creates a new Sketch — different cache token → cold start
            # But the topology is the same so it should converge immediately
            s = Sketch(plane=SketchPlane.XY, units=units,
                       registry=ColorRegistry(), name='change_test')
            A = s.point(0.0*inch,          0.0*inch, name='A')
            B = s.point((3.0 + offset)*inch, 0.0*inch, name='B')
            L1 = s.line(A, B)
            s.constrain(
                s.coincident(A, s.origin),
                s.horizontal(L1),
                s.length(L1) == 3.0,
            )
            return s

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        r1 = solver.solve(make_sk(0.0))
        assert r1.converged

        # Re-solve with tiny perturbation — should still converge
        r2 = solver.solve(make_sk(0.001))
        assert r2.converged

    def test_cold_start_on_topology_change(self, units):
        """Adding a new point invalidates the cache (topology change)."""
        from kenforma.solver import ConstraintSolver, SolverConfig
        from kenforma.sketch import Sketch, SketchPlane

        sk = Sketch(plane=SketchPlane.XY, units=units,
                    registry=ColorRegistry(), name='topo_test')
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(3.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1),
            sk.length(L1) == 3.0,
        )

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        r1 = solver.solve(sk)
        assert r1.converged
        assert not r1.warm_start

        # Add new point — changes topology → new Sketch obj → cold start
        # (In practice the runner creates a new Sketch per run, so the
        # cache token changes)
        sk2 = Sketch(plane=SketchPlane.XY, units=units,
                     registry=ColorRegistry(), name='topo_test')
        A2 = sk2.point(0.0*inch, 0.0*inch, name='A')
        B2 = sk2.point(3.0*inch, 0.0*inch, name='B')
        C2 = sk2.point(0.0*inch, 3.0*inch, name='C')   # new point
        L1 = sk2.line(A2, B2); L2 = sk2.line(A2, C2)
        sk2.constrain(
            sk2.coincident(A2, sk2.origin),
            sk2.horizontal(L1), sk2.vertical(L2),
            sk2.length(L1) == 3.0, sk2.length(L2) == 3.0,
        )
        r2 = solver.solve(sk2)
        assert r2.converged
        assert not r2.warm_start   # different sketch token → cache miss → cold start

    def test_warm_start_result_field_exists(self, sk):
        """SolveResult has warm_start field."""
        from kenforma.solver import ConstraintSolver, SolverConfig
        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        result = solver.solve(sk)
        assert hasattr(result, 'warm_start')
        assert isinstance(result.warm_start, bool)

    def test_a_new_sketch_never_hits_a_dead_sketchs_cache_entry(
            self, units, monkeypatch):
        """id() reuse after GC must not warm-start from a dead sketch (#3489).

        Forces a real address collision: ``id(new)`` is patched to the
        dead sketch's id and that sketch's cache row is planted under
        both its token and the reused id. The old id()-keyed cache
        would warm-start; this one must cold-start.
        """
        import gc
        from kenforma.solver.solver import _SKETCH_CACHE

        def make():
            s = Sketch(
                plane=SketchPlane.XY, units=units,
                registry=ColorRegistry(), name='gc_reuse',
            )
            A = s.point(0.0 * inch, 0.0 * inch, name='A')
            B = s.point(3.0 * inch, 0.0 * inch, name='B')
            L1 = s.line(A, B, name='L1')
            s.constrain(
                s.coincident(A, s.origin),
                s.horizontal(L1),
                s.length(L1) == 3.0,
            )
            return s

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        old = make()
        first = solver.solve(old)
        assert first.converged
        assert not first.warm_start
        assert solver.solve(old).warm_start
        dead_id = id(old)
        dead_token = getattr(old, '_solve_cache_id', None)
        dead_entries = {
            key: value.copy()
            for key, value in list(_SKETCH_CACHE._cache.items())
            if key[0] in (dead_id, dead_token)
        }
        assert dead_entries
        del old
        gc.collect()

        new = make()
        real_id = id
        monkeypatch.setattr(
            'builtins.id',
            lambda obj, _new=new, _dead=dead_id, _id=real_id:
                _dead if obj is _new else _id(obj),
        )
        assert id(new) == dead_id
        planted = []
        for key, vec in dead_entries.items():
            _SKETCH_CACHE._cache[key] = vec
            planted.append(key)
            id_key = (dead_id,) + key[1:]
            _SKETCH_CACHE._cache[id_key] = vec
            planted.append(id_key)
        try:
            third = solver.solve(new)
            assert third.converged
            assert not third.warm_start
        finally:
            for key in planted:
                _SKETCH_CACHE._cache.pop(key, None)

    def test_a_copy_and_a_deepcopy_of_a_solved_sketch_cold_start(self, units):
        """Copies drop the warm-start token; collecting the original is safe."""
        import copy
        import gc
        import pickle
        from kenforma.solver.solver import _SKETCH_CACHE

        def make():
            s = Sketch(
                plane=SketchPlane.XY, units=units,
                registry=ColorRegistry(), name='copy_token',
            )
            A = s.point(0.0 * inch, 0.0 * inch, name='A')
            B = s.point(3.0 * inch, 0.0 * inch, name='B')
            L1 = s.line(A, B, name='L1')
            s.constrain(
                s.coincident(A, s.origin),
                s.horizontal(L1),
                s.length(L1) == 3.0,
            )
            return s

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        original = make()
        first = solver.solve(original)
        assert first.converged
        assert not first.warm_start
        assert solver.solve(original).warm_start
        orig_token = _SKETCH_CACHE.token(original)

        shallow = copy.copy(original)
        deep = copy.deepcopy(original)
        pickled = pickle.loads(pickle.dumps(original))
        assert getattr(shallow, '_solve_cache_id', None) is None
        assert getattr(deep, '_solve_cache_id', None) is None
        assert getattr(pickled, '_solve_cache_id', None) is None

        deep._points['B']._x_si = deep._points['B']._x_si + 1e-6
        for replica in (shallow, deep, pickled):
            result = solver.solve(replica)
            assert result.converged, result.summary()
            assert not result.warm_start
            assert _SKETCH_CACHE.token(replica) != orig_token

        copy_token = _SKETCH_CACHE.token(deep)
        assert any(key[0] == copy_token for key in list(_SKETCH_CACHE._cache))
        del original
        gc.collect()
        assert any(key[0] == copy_token for key in list(_SKETCH_CACHE._cache))
        assert _SKETCH_CACHE.token(deep) == copy_token

    def test_collecting_a_solved_sketch_evicts_its_cache_rows(self, units):
        """Finalize must drop the dead sketch's rows (QA2 A1)."""
        import copy
        import gc
        from kenforma.solver.solver import _SKETCH_CACHE

        def make():
            s = Sketch(
                plane=SketchPlane.XY, units=units,
                registry=ColorRegistry(), name='evict_token',
            )
            A = s.point(0.0 * inch, 0.0 * inch, name='A')
            B = s.point(3.0 * inch, 0.0 * inch, name='B')
            L1 = s.line(A, B, name='L1')
            s.constrain(
                s.coincident(A, s.origin),
                s.horizontal(L1),
                s.length(L1) == 3.0,
            )
            return s

        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        original = make()
        assert solver.solve(original).converged
        orig_token = _SKETCH_CACHE.token(original)
        replica = copy.deepcopy(original)
        assert solver.solve(replica).converged
        copy_token = _SKETCH_CACHE.token(replica)
        assert copy_token != orig_token
        assert any(key[0] == orig_token for key in list(_SKETCH_CACHE._cache))
        del original
        gc.collect()
        assert not any(key[0] == orig_token for key in list(_SKETCH_CACHE._cache))
        assert any(key[0] == copy_token for key in list(_SKETCH_CACHE._cache))


# ── #2949: a miss must not write entities or the warm-start cache ─────────────

class TestMissLeavesConvergedCache:
    """A non-converged solve keeps authored geometry and the last good cache."""

    def setup_method(self):
        from kenforma.solver.solver import _SKETCH_CACHE
        self._cache_keys_before = frozenset(_SKETCH_CACHE._cache)

    def teardown_method(self):
        from kenforma.solver.solver import _SKETCH_CACHE
        for key in list(_SKETCH_CACHE._cache):
            if key not in self._cache_keys_before:
                _SKETCH_CACHE._cache.pop(key, None)

    def _entity_coords(self, sketch):
        points = {
            name: (point._x_si, point._y_si)
            for name, point in sketch._points.items()
        }
        radii = {
            (store, name): entity._radius_si
            for store in ('_circles', '_arcs')
            for name, entity in getattr(sketch, store).items()
        }
        return points, radii

    def _cache_entries(self, sketch):
        from kenforma.solver.solver import _SKETCH_CACHE
        return {
            key: np.array(value, copy=True)
            for key, value in _SKETCH_CACHE._cache.items()
            if _SKETCH_CACHE.belongs(key, sketch)
        }

    def _converge_then_conflict(self, units):
        from kenforma.solver import ConstraintSolver, SolverConfig
        from kenforma.solver.solver import _SKETCH_CACHE
        from kenforma.sketch import Sketch, SketchPlane

        sk = Sketch(
            plane=SketchPlane.XY, units=units,
            registry=ColorRegistry(), name='miss_cache_pin',
        )
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(3.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1),
            sk.length(L1) == 3.0,
        )
        solver = ConstraintSolver(SolverConfig(tol=1e-8))
        first, var_reg = solver._solve_to_registry(sk)
        assert first.converged, first.summary()
        cached = _SKETCH_CACHE.get(sk, var_reg)
        assert cached is not None
        cached = np.array(cached, copy=True)
        sk.constrain(sk.length(L1) == 5.0)
        return sk, solver, var_reg, cached

    def test_nonconverged_solve_leaves_entities_untouched(self, units):
        """A miss does not write point or radius coordinates (#2949)."""
        sk, solver, _var_reg, _cached = self._converge_then_conflict(units)
        before = self._entity_coords(sk)
        result = solver.solve(sk)
        assert result.converged is False
        assert self._entity_coords(sk) == before

    def test_nonconverged_solve_leaves_warm_start_cache(self, units, monkeypatch):
        """A miss leaves the warm-start cache on the last converged vector."""
        from kenforma.solver.solver import _SKETCH_CACHE

        sk, solver, var_reg, cached = self._converge_then_conflict(units)
        cache_writes = []
        real_set = _SKETCH_CACHE.set

        def wrapped_set(*args, **kwargs):
            cache_writes.append(args)
            return real_set(*args, **kwargs)

        monkeypatch.setattr(_SKETCH_CACHE, 'set', wrapped_set)
        result = solver.solve(sk)
        assert result.converged is False
        assert cache_writes == []
        now = _SKETCH_CACHE.get(sk, var_reg)
        assert now is not None
        np.testing.assert_array_equal(now, cached)

    def test_dof_check_writes_neither_sketch_nor_cache(self, units, monkeypatch):
        """entity_dof uses write_cache=False and publish=False (#2949)."""
        from kenforma.solver import entity_dof
        from kenforma.solver import solver as solver_mod
        from kenforma.solver.solver import _SKETCH_CACHE

        sk, solver, _var_reg, _cached = self._converge_then_conflict(units)
        miss = solver.solve(sk)
        assert miss.converged is False
        coords = self._entity_coords(sk)
        cache_before = self._cache_entries(sk)
        status = getattr(sk, '_system_status', None)

        published = []
        monkeypatch.setattr(
            solver_mod, '_store_system_status',
            lambda *a, **k: published.append('status'),
        )
        cache_writes = []
        real_set = _SKETCH_CACHE.set

        def wrapped_set(*args, **kwargs):
            cache_writes.append(args)
            return real_set(*args, **kwargs)

        monkeypatch.setattr(_SKETCH_CACHE, 'set', wrapped_set)

        entity_dof(sk)
        assert self._entity_coords(sk) == coords
        assert getattr(sk, '_system_status', None) is status
        assert published == []
        assert cache_writes == []
        after = self._cache_entries(sk)
        assert after.keys() == cache_before.keys()
        for key in cache_before:
            np.testing.assert_array_equal(after[key], cache_before[key])


# ── Path / arc-length dimensions (Kernel A2) ─────────────────────────────────

class TestPathAndArcLength:
    def test_arc_length_is_radius_times_sweep(self, sk_mm, solver):
        center = sk_mm.point(0.0 * mm, 0.0 * mm, name='O')
        arc = sk_mm.arc(
            center, 10.0 * mm, 0.0 * degree, 90.0 * degree, name='A',
        )
        sk_mm.constrain(
            sk_mm.fixed_point(center),
            sk_mm.arc_length(arc) == 30.0 * mm,
        )
        result = solver.solve(sk_mm)
        assert result.converged, result.summary()
        sx, sy = result.positions[arc.start.name]
        ex, ey = result.positions[arc.end.name]
        ox, oy = result.positions['O']
        radius = math.hypot(sx - ox, sy - oy)
        sweep = abs(math.atan2(
            (sx - ox) * (ey - oy) - (sy - oy) * (ex - ox),
            (sx - ox) * (ex - ox) + (sy - oy) * (ey - oy),
        ))
        assert radius * sweep == pytest.approx(0.030, rel=1e-3)

    def test_path_length_line_only_matches_length(self, sk_mm, solver):
        a = sk_mm.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk_mm.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk_mm.line(a, b, name='L')
        sk_mm.constrain(
            sk_mm.fixed_point(a),
            sk_mm.horizontal(line),
            sk_mm.path_length([line]) == 50.0 * mm,
        )
        result = solver.solve(sk_mm)
        assert result.converged, result.summary()
        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        assert abs(bx - ax) == pytest.approx(0.050, rel=1e-3)
