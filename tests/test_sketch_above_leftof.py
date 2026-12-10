"""
tests/test_sketch_above_leftof.py
=================================
``sk.above`` / ``sk.left_of`` hinge residuals after #759.

AIDL compositional inequalities (Jones et al., arXiv:2502.09819)
are not equalities. The residual is ``max(0, violation)`` — zero
when the relation already holds, the signed miss when it does not.
The feasible set is ``ay ≥ by + gap`` / ``ax + gap ≤ bx``.
Two-arg is the flush hinge (gap = 0). An authored length
Quantity is a min-gap. Overshoot still satisfies the
inequality; the residual does not invent a gap.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for
a residual that never sees a free variable. Each test starts the free
point *off* the inequality so a no-op residual leaves it where it was.

Two points only. Line-or-circle bbox for Above / LeftOf have
no residual (AIDL consume refuses; no AABB invent). Taller /
Inside / Centered have their own residual tests. Drawing
consume walks Solid / Assembly children (no sheet residual).
No live LLM.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSolver,
    ConstraintSystemStatus,
    SolveMethod,
    SolverConfig,
    diagnose_sketch,
)
from kenforma.units import UnitSystem, degree, inch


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
        verbose=False, sympy_simplify=True,
    ))


class TestAboveMovesGeometry:
    """Named inequality: A starts below B and must rise."""

    def test_a_point_below_rises_to_the_boundary(self, sk, solver):
        """B is fixed at y = 4 in; A starts at y = 0.

        Above pins ``ay ≥ by``. A no-op residual leaves A at y = 0.
        Overshoot still counts — this is not an equality.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.above(a, b),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert by == pytest.approx(4.0 * INCH, abs=1e-6)
        assert ay >= by - 1e-6
        assert ay != pytest.approx(0.0, abs=1e-4)

    def test_already_above_stays_put(self, sk, solver):
        """Satisfied inequality is inactive — do not drag A down to B."""
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.above(a, b),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(4.0 * INCH, rel=1e-9)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_a_construction_point_is_the_same_above(self, sk, solver):
        """Unwrap has to reach the underlying point or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.above(sk.construction(a), sk.construction(b)),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert by == pytest.approx(4.0 * INCH, abs=1e-6)
        assert ay >= by - 1e-6
        assert ay != pytest.approx(0.0, abs=1e-4)

    def test_point_and_circle_stay_empty(self, sk, solver):
        """Circle bbox is not this residual — consume refuses, not faked."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        o = sk.point(0.0 * inch, 4.0 * inch, name='O')
        circle = sk.circle(o, 1.0 * inch, name='C')
        sk.constrain(sk.fixed_point(o), sk.above(a, circle))

        result = solver.solve(sk)
        assert any('produced no residuals' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(0.0, abs=1e-12)

    def test_line_and_circle_stay_empty(self, sk, solver):
        """Line–circle is not one hinge — consume refuses, not a bbox."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        o = sk.point(3.0 * inch, 4.0 * inch, name='O')
        line = sk.line(a, b, name='L1')
        circle = sk.circle(o, 2.0 * inch, name='C')
        sk.constrain(sk.fixed_point(a), sk.fixed_point(o), sk.above(line, circle))

        result = solver.solve(sk)
        assert any('produced no residuals' in w for w in result.warnings)
        _bx, by = result.positions['B']
        assert by == pytest.approx(INCH, rel=1e-9)


class TestLeftOfMovesGeometry:
    """Named inequality: A starts right of B and must move left."""

    def test_a_point_to_the_right_moves_to_the_boundary(self, sk, solver):
        """B is fixed at x = 0; A starts at x = 4 in.

        LeftOf pins ``ax ≤ bx``. A no-op residual leaves A at x = 4 in.
        """
        a = sk.point(4.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.left_of(a, b),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert ax <= bx + 1e-6
        assert ax != pytest.approx(4.0 * INCH, abs=1e-4)

    def test_already_left_of_stays_put(self, sk, solver):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.left_of(a, b),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        ax, _ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED


class TestAuthoredMinGap:
    """Named third-arg: hinge uses the authored Quantity, never invents."""

    def test_already_above_by_less_than_the_gap_must_rise(self, sk, solver):
        """A is already above B, but short of 0.375 in.

        Two-arg Above would stay put (``ay > by``). The authored
        min-gap must lift A. A no-op residual leaves A at 0.1 in.
        """
        a = sk.point(0.0 * inch, 0.1 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.above(a, b, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert by == pytest.approx(0.0, abs=1e-12)
        assert ay >= by + 0.375 * INCH - 1e-6
        assert ay != pytest.approx(0.1 * INCH, abs=1e-4)

    def test_already_clearing_the_gap_stays_put(self, sk, solver):
        """Satisfied min-gap is inactive — do not drag A down to 0.375 in."""
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.above(a, b, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(4.0 * INCH, rel=1e-9)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_left_of_gap_moves_a_that_is_already_left(self, sk, solver):
        """A is already left of B, but short of 0.375 in."""
        a = sk.point(3.8 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.left_of(a, b, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ax, _ay = result.positions['A']
        bx, _by = result.positions['B']
        assert bx == pytest.approx(4.0 * INCH, abs=1e-6)
        assert ax <= bx - 0.375 * INCH + 1e-6
        assert ax != pytest.approx(3.8 * INCH, abs=1e-4)

    def test_two_arg_does_not_invent_the_gap(self, sk, solver):
        """Missing third argument stays flush — A already above stays put."""
        a = sk.point(0.0 * inch, 0.1 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(b),
            sk.above(a, b),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        _ax, ay = result.positions['A']
        assert ay == pytest.approx(0.1 * INCH, rel=1e-9)

    def test_bare_number_gap_is_refused(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        with pytest.raises(TypeError, match='length Quantity'):
            sk.above(a, b, 0.375)

    def test_angle_gap_is_refused(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        with pytest.raises(TypeError, match='length Quantity'):
            sk.above(a, b, 30.0 * degree)
