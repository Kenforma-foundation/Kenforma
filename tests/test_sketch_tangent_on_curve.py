"""
tests/test_sketch_tangent_on_curve.py
=====================================
``sk.tangent`` and ``sk.on_curve`` used to be accepted and then silently
do nothing. ``ConstraintBuilder.build`` returned ``[]`` for both kinds,
the solver warned *"produced no residuals (unimplemented…)"*, and it
still reported CONVERGED with the geometry unmoved.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for a
residual that never sees a free variable, and the whole failure mode
being repaired is a constraint that exists on paper and does not move
the sketch. Each test starts the free point *off* the constraint so a
no-op residual leaves it where it was.

Circle–line is the required tangent pin. Point-on-line is the
``on_curve`` pin: it is linear, so the reducer can finish it
symbolically, and the bracket sketch already writes that form against a
construction centreline.
"""

from __future__ import annotations

import math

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


def _dist_point_to_line(result, point, start, end):
    px, py = result.positions[point]
    ax, ay = result.positions[start]
    bx, by = result.positions[end]
    cross = (px - ax) * (by - ay) - (py - ay) * (bx - ax)
    length = math.hypot(bx - ax, by - ay)
    return abs(cross) / length


# ── tangent ─────────────────────────────────────────────────────────────────


class TestTangentMovesGeometry:

    def _fixed_line_and_circle(self, sk, tangent_args):
        """Horizontal x-axis fixed; circle centre starts 2 in above it."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(6.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        centre = sk.point(3.0 * inch, 2.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C')
        first, second = (circle, line) if tangent_args == 'circle_line' else (line, circle)
        sk.constrain(
            sk.coincident(a, sk.origin),
            sk.fixed_point(b),
            sk.radius(circle) == 1.0 * inch,
            sk.tangent(first, second),
        )
        return sk

    def test_a_circle_moves_until_it_is_tangent_to_a_line(self, sk, solver):
        """A circle 2 inches above a fixed x-axis, radius 1 inch.

        The line is fully pinned and the radius is held at 1 in (it is
        now a free SI variable, not a stored constant), so the only
        thing the tangent residual can move is the centre. Before this
        residual existed the solver returned CONVERGED with the centre
        still at y = 2 in. After, the distance from the centre to the
        line is the radius. x is unconstrained by a horizontal line
        and stays at the start.
        """
        self._fixed_line_and_circle(sk, 'circle_line')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ox, oy = result.positions['O']
        assert ox == pytest.approx(3.0 * INCH, abs=1e-5)
        assert _dist_point_to_line(result, 'O', 'A', 'B') == pytest.approx(
            1.0 * INCH, rel=1e-3)
        # Either side of the line is tangent. The no-op left y at 2 in.
        assert abs(oy) == pytest.approx(1.0 * INCH, rel=1e-3)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.tangent(line, circle)`` is the same residual."""
        self._fixed_line_and_circle(sk, 'line_circle')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert _dist_point_to_line(result, 'O', 'A', 'B') == pytest.approx(
            1.0 * INCH, rel=1e-3)


# ── on_curve ────────────────────────────────────────────────────────────────


class TestOnCurveMovesGeometry:

    def test_a_point_moves_onto_a_line(self, sk, solver):
        """Point starts at (1, 2) in; the line is the vertical x = 3 in.

        y is pinned by a horizontal through a fixed point, so the only
        thing ``on_curve`` can move is x. A no-op residual leaves the
        point at x = 1 in.
        """
        a = sk.point(3.0 * inch, 0.0 * inch, name='A')
        b = sk.point(3.0 * inch, 4.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        point = sk.point(1.0 * inch, 2.0 * inch, name='P')
        pin = sk.point(0.0 * inch, 2.0 * inch, name='Pin')
        across = sk.line(pin, point, name='Across')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(pin),
            sk.vertical(line),
            sk.horizontal(across),
            sk.on_curve(point, line),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-6)
        assert py == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_point_on_a_construction_line_is_the_same_residual(self, sk, solver):
        """The bracket sketch writes ``on_curve`` against a construction
        centreline. Unwrap has to reach the underlying line or this is
        the old no-op again."""
        a = sk.point(3.0 * inch, 0.0 * inch, name='A')
        b = sk.point(3.0 * inch, 4.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        centreline = sk.construction(raw, name='CL')
        point = sk.point(1.0 * inch, 2.0 * inch, name='P')
        pin = sk.point(0.0 * inch, 2.0 * inch, name='Pin')
        across = sk.line(pin, point, name='Across')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(pin),
            sk.vertical(raw),
            sk.horizontal(across),
            sk.on_curve(point, centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-6)
        assert py == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_point_moves_onto_a_circle(self, sk, solver):
        """Point starts at (2, 0.3) in; circle is unit about the origin.

        A horizontal through the origin pins the point to the x-axis,
        so ``on_curve`` has to pull it in to |x| = 1 in. The nearer
        root from x = 2 in is +1 in.
        """
        origin = sk.origin
        centre = sk.point(0.0 * inch, 0.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C')
        point = sk.point(2.0 * inch, 0.3 * inch, name='P')
        across = sk.line(origin, point, name='Across')
        sk.constrain(
            sk.coincident(centre, origin),
            sk.horizontal(across),
            sk.radius(circle) == 1.0 * inch,
            sk.on_curve(point, circle),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()

        px, py = result.positions['P']
        ox, oy = result.positions['O']
        dist = math.hypot(px - ox, py - oy)
        assert dist == pytest.approx(1.0 * INCH, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-5)
        # Either intersection with the x-axis satisfies the residual;
        # the no-op left the point at x = 2 in.
        assert abs(px) == pytest.approx(1.0 * INCH, rel=1e-3)
