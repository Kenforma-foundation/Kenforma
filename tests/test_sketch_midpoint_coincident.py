"""
tests/test_sketch_midpoint_coincident.py
=======================================
``sk.midpoint`` and ``sk.coincident`` after #532/#535.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for a
residual that never sees a free variable, and the whole failure mode
being repaired is a constraint that exists on paper and does not move
the sketch. Each test starts the free point *off* the constraint so a
no-op residual leaves it where it was.

Two-point coincident (Δx = 0, Δy = 0) and point-at-segment-midpoint
(average of the endpoints) are the pins. Construction unwraps so a
centreline / construction-point spelling is the same residual. Mixed
line/circle is not a residual. ``sk.horizontal`` / ``sk.vertical`` /
``sk.equal`` / ``sk.parallel`` / ``sk.perpendicular`` / ``sk.tangent``
/ ``sk.on_curve`` / ``{name}_r`` / ``{name}_t`` stay as
#499/#518/#532/#535.
"""

from __future__ import annotations

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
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
        verbose=False, sympy_simplify=True,
    ))


# ── coincident ───────────────────────────────────────────────────────────────


class TestCoincidentMovesGeometry:

    def _fixed_and_free(self, sk, coincident_args):
        """A is a fixed origin; B starts at (4, 2) in."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        first, second = (a, b) if coincident_args == 'fixed_free' else (b, a)
        sk.constrain(
            sk.fixed_point(a),
            sk.coincident(first, second),
        )
        return sk

    def test_a_free_point_moves_onto_a_fixed_point(self, sk, solver):
        """A is fixed at the origin; B starts at (4, 2) in.

        Coincident pins both axes. A no-op residual leaves B at
        (4, 2) in.
        """
        self._fixed_and_free(sk, 'fixed_free')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert bx == pytest.approx(ax, abs=1e-6)
        assert by == pytest.approx(ay, abs=1e-6)
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.coincident(free, fixed)`` is the same residual."""
        self._fixed_and_free(sk, 'free_fixed')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_a_construction_point_is_the_same_coincident(self, sk, solver):
        """Unwrap has to reach the underlying point or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        mark = sk.construction(b, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.coincident(a, mark),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        bx, by = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A line and a circle have no coincident residual.

        D starts off the origin. A no-op leaves it at (3, 3) in and
        the solver warns that coincident produced nothing.
        """
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        line = sk.line(c, d, name='L')
        centre = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(c),
            sk.fixed_point(centre),
            sk.coincident(line, circle),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH, abs=1e-8)
        assert dy == pytest.approx(3.0 * INCH, abs=1e-8)


# ── midpoint ─────────────────────────────────────────────────────────────────


class TestMidpointMovesGeometry:

    def test_a_point_moves_to_the_segment_midpoint(self, sk, solver):
        """A–B is a fixed 4 in span; M starts at (1, 2) in.

        Midpoint is the average of the endpoints, so M must land at
        (2, 0) in. A no-op residual leaves it at (1, 2) in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        m = sk.point(1.0 * inch, 2.0 * inch, name='M')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.midpoint(m, line),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        mx, my = result.positions['M']
        assert mx == pytest.approx((ax + bx) / 2, abs=1e-6)
        assert my == pytest.approx((ay + by) / 2, abs=1e-6)
        assert mx == pytest.approx(2.0 * INCH, abs=1e-6)
        assert my == pytest.approx(0.0, abs=1e-6)

    def test_a_construction_line_is_the_same_midpoint(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        m = sk.point(1.0 * inch, 2.0 * inch, name='M')
        raw = sk.line(a, b, name='L')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.midpoint(m, centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        mx, my = result.positions['M']
        assert mx == pytest.approx(2.0 * INCH, abs=1e-6)
        assert my == pytest.approx(0.0, abs=1e-6)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A point and a circle have no midpoint residual.

        M starts off the would-be midpoint. A no-op leaves it at
        (1, 2) in and the solver warns that midpoint produced nothing.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        m = sk.point(1.0 * inch, 2.0 * inch, name='M')
        centre = sk.point(2.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(centre),
            sk.midpoint(m, circle),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        mx, my = result.positions['M']
        assert mx == pytest.approx(1.0 * INCH, abs=1e-8)
        assert my == pytest.approx(2.0 * INCH, abs=1e-8)
