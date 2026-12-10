"""
tests/test_sketch_symmetric_distance.py
=======================================
``sk.symmetric`` and ``sk.distance`` after #535/#541.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for a
residual that never sees a free variable, and the whole failure mode
being repaired is a constraint that exists on paper and does not move
the sketch. Each test starts the free point *off* the constraint so a
no-op residual leaves it where it was.

Two-point symmetry about a line (midpoint on the line, AB
perpendicular to it) and two-point distance (squared length =
target²) are the pins. Construction unwraps so a centreline /
construction-point spelling is the same residual. Mixed line/circle
is not a residual. ``sk.horizontal`` / ``sk.vertical`` / ``sk.equal``
/ ``sk.parallel`` / ``sk.perpendicular`` / ``sk.midpoint`` /
``sk.coincident`` / ``sk.tangent`` / ``sk.on_curve`` / ``{name}_r``
/ ``{name}_t`` stay as #499/#518/#532/#535/#541.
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


# ── symmetric ────────────────────────────────────────────────────────────────


class TestSymmetricMovesGeometry:

    def _fixed_and_free(self, sk, symmetric_args):
        """Axis is a fixed vertical at x = 3 in; A is fixed; B starts off-mirror."""
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        axis = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        first, second = (a, b) if symmetric_args == 'fixed_free' else (b, a)
        sk.constrain(
            sk.fixed_point(o),
            sk.fixed_point(t),
            sk.fixed_point(a),
            sk.symmetric(first, second, about=axis),
        )
        return sk

    def test_a_free_point_mirrors_across_a_fixed_axis(self, sk, solver):
        """A is fixed at (1, 2) in; the axis is x = 3 in; B starts at (6, 1) in.

        The reflection of A is (5, 2) in. A no-op residual leaves B
        at (6, 1) in.
        """
        self._fixed_and_free(sk, 'fixed_free')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        ox, _ = result.positions['O']
        mx = (ax + bx) / 2
        assert mx == pytest.approx(ox, abs=1e-5)
        assert ay == pytest.approx(by, abs=1e-5)
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)
        assert by == pytest.approx(2.0 * INCH, abs=1e-5)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.symmetric(free, fixed, about=axis)`` is the same residual."""
        self._fixed_and_free(sk, 'free_fixed')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        bx, by = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)
        assert by == pytest.approx(2.0 * INCH, abs=1e-5)

    def test_a_construction_axis_is_the_same_symmetric(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        raw = sk.line(o, t, name='axis')
        centreline = sk.construction(raw, name='CL')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        sk.constrain(
            sk.fixed_point(o),
            sk.fixed_point(t),
            sk.fixed_point(a),
            sk.symmetric(a, b, about=centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        bx, by = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)
        assert by == pytest.approx(2.0 * INCH, abs=1e-5)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A line and a circle have no symmetric residual.

        B starts off-mirror. A no-op leaves it at (6, 1) in and the
        solver warns that symmetric produced nothing.
        """
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        axis = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        centre = sk.point(1.0 * inch, 1.0 * inch, name='C0')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(o),
            sk.fixed_point(t),
            sk.fixed_point(a),
            sk.fixed_point(centre),
            sk.symmetric(line, circle, about=axis),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        bx, by = result.positions['B']
        assert bx == pytest.approx(6.0 * INCH, abs=1e-8)
        assert by == pytest.approx(1.0 * INCH, abs=1e-8)


# ── distance ─────────────────────────────────────────────────────────────────


class TestDistanceMovesGeometry:

    def _fixed_and_free(self, sk, distance_args):
        """A is a fixed origin; B starts 2 in along +X, already horizontal."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        first, second = (a, b) if distance_args == 'fixed_free' else (b, a)
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.distance(first, second) == 5.0 * inch,
        )
        return sk

    def test_a_free_point_moves_to_the_target_distance(self, sk, solver):
        """A is fixed at the origin; B starts at (2, 0) in.

        Distance 5 in along a horizontal pins B.x to 5 in. A no-op
        residual leaves B at x = 2 in.
        """
        self._fixed_and_free(sk, 'fixed_free')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        span = ((bx - ax)**2 + (by - ay)**2) ** 0.5
        assert span == pytest.approx(5.0 * INCH, rel=1e-4)
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)
        assert by == pytest.approx(0.0, abs=1e-6)
        assert ax == pytest.approx(0.0, abs=1e-6)
        assert ay == pytest.approx(0.0, abs=1e-6)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.distance(free, fixed) == 5*inch`` is the same residual."""
        self._fixed_and_free(sk, 'free_fixed')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        bx, by = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)
        assert by == pytest.approx(0.0, abs=1e-6)

    def test_a_construction_point_is_the_same_distance(self, sk, solver):
        """Unwrap has to reach the underlying point or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        mark = sk.construction(b, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
            sk.distance(a, mark) == 5.0 * inch,
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        bx, _ = result.positions['B']
        assert bx == pytest.approx(5.0 * INCH, abs=1e-5)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A line and a circle have no distance residual.

        D starts 3 in from C. A no-op leaves it at (3, 3) in and the
        solver warns that distance produced nothing.
        """
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        line = sk.line(c, d, name='L')
        centre = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(c),
            sk.fixed_point(centre),
            sk.distance(line, circle) == 5.0 * inch,
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        dx, dy = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH, abs=1e-8)
        assert dy == pytest.approx(3.0 * INCH, abs=1e-8)
