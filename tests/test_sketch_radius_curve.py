"""
tests/test_sketch_radius_curve.py
=================================
Leftover of #499: a circle radius was a stored SI constant, and
equation-driven ``SketchCurve`` produced no ``on_curve`` residual.

``_build_variable_registry`` now emits ``{name}_r`` (the lookup
``_radius`` already used) and ``{name}_t`` (the free curve parameter
``on_curve`` needed). Construction unwraps through ``_geom``. Mixed
unsupported pairs (``sk.tangent`` against an equation curve; a
callable that cannot take a Sympy symbol) stay non-residuals.
``sk.tangent`` / ``sk.on_curve`` for lines and circles stay as #499.

**Why the tests measure geometry rather than inspect the registry.**
An assertion that ``C_r`` is in the symbol dict would pass for a
variable that never enters a residual, and the whole failure mode
being repaired is a constraint that exists on paper and does not
move the sketch. Each test starts the geometry *off* the constraint
so a no-op residual leaves it where it was.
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


# ── radius ──────────────────────────────────────────────────────────────────


class TestRadiusMovesGeometry:

    def test_a_circle_shrinks_to_the_driven_radius(self, sk, solver):
        """Circle starts at radius 2 in; the dimension drives it to 1 in.

        A point on the +X axis is tied to the circle with ``on_curve``,
        so the only way the radius residual can be satisfied is by
        shrinking the circle (and the point with it). Before
        ``{name}_r`` was a free variable, ``_radius`` produced a
        constant ``stored − target`` and the solver reported CONVERGED
        with the point still at 2 in.
        """
        origin = sk.origin
        centre = sk.point(0.0 * inch, 0.0 * inch, name='O')
        circle = sk.circle(centre, 2.0 * inch, name='C')
        point = sk.point(2.0 * inch, 0.3 * inch, name='P')
        across = sk.line(origin, point, name='Across')
        sk.constrain(
            sk.coincident(centre, origin),
            sk.horizontal(across),
            sk.on_curve(point, circle),
            sk.radius(circle) == 1.0 * inch,
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        ox, oy = result.positions['O']
        dist = math.hypot(px - ox, py - oy)
        assert dist == pytest.approx(1.0 * INCH, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-5)
        # Either intersection with the x-axis satisfies on_curve; the
        # no-op left the point at x = 2 in.
        assert abs(px) == pytest.approx(1.0 * INCH, rel=1e-3)

    def test_a_radius_eq_spelling_is_the_same_residual(self, sk, solver):
        """``sk.radius(C) == v`` is how dimensions are written."""
        origin = sk.origin
        centre = sk.point(0.0 * inch, 0.0 * inch, name='O')
        circle = sk.circle(centre, 0.5 * inch, name='C')
        point = sk.point(0.5 * inch, 0.2 * inch, name='P')
        across = sk.line(origin, point, name='Across')
        sk.constrain(
            sk.coincident(centre, origin),
            sk.horizontal(across),
            sk.on_curve(point, circle),
            sk.radius(circle) == 1.5 * inch,
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()

        px, py = result.positions['P']
        assert abs(px) == pytest.approx(1.5 * INCH, rel=1e-3)
        assert py == pytest.approx(0.0, abs=1e-5)


# ── equation-driven SketchCurve ─────────────────────────────────────────────


class TestSketchCurveMovesGeometry:

    def test_a_point_moves_onto_a_parametric_curve(self, sk, solver):
        """Parametric line y = 2 in, x = 6t. Point starts at (3, 0.5) in.

        A vertical through a fixed pin at x = 3 in holds x, so the only
        thing ``on_curve`` can move is y. Before the curve residual
        existed, ``build()`` returned ``[]`` and the solver left the
        point at y = 0.5 in.
        """
        curve = sk.curve_parametric(
            x=lambda t: 6.0 * t,
            y=lambda t: 2.0,
            t=(0.0, 1.0),
            name='E',
        )
        point = sk.point(3.0 * inch, 0.5 * inch, name='P')
        pin = sk.point(3.0 * inch, 0.0 * inch, name='Pin')
        along = sk.line(pin, point, name='Along')
        sk.constrain(
            sk.fixed_point(pin),
            sk.vertical(along),
            sk.on_curve(point, curve),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-6)
        assert py == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_point_moves_onto_an_explicit_curve(self, sk, solver):
        """y = 2 (constant) for x ∈ [0, 6]. Point starts at (3, 0.5) in.

        Same pin as the parametric case. ``t`` is the ambient abscissa;
        a no-op residual leaves the point at y = 0.5 in.
        """
        curve = sk.curve_explicit(
            f=lambda x: 2.0,
            x=(0.0, 6.0),
            name='E',
        )
        point = sk.point(3.0 * inch, 0.5 * inch, name='P')
        pin = sk.point(3.0 * inch, 0.0 * inch, name='Pin')
        along = sk.line(pin, point, name='Along')
        sk.constrain(
            sk.fixed_point(pin),
            sk.vertical(along),
            sk.on_curve(point, curve),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-6)
        assert py == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_construction_curve_is_the_same_on_curve(self, sk, solver):
        """Unwrap has to reach the underlying SketchCurve or this is a no-op."""
        curve = sk.curve_parametric(
            x=lambda t: 6.0 * t,
            y=lambda t: 2.0,
            t=(0.0, 1.0),
            name='E',
        )
        mark = sk.construction(curve, name='CL')
        point = sk.point(3.0 * inch, 0.5 * inch, name='P')
        pin = sk.point(3.0 * inch, 0.0 * inch, name='Pin')
        along = sk.line(pin, point, name='Along')
        sk.constrain(
            sk.fixed_point(pin),
            sk.vertical(along),
            sk.on_curve(point, mark),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-6)
        assert py == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_point_moves_onto_an_implicit_curve(self, sk, solver):
        """``y - 2 = 0`` in ambient units. Point starts at (3, 0.5) in.

        Implicit residuals do not consume ``t``. A no-op leaves the
        point at y = 0.5 in.
        """
        curve = sk.curve_implicit(
            f=lambda x, y: y - 2.0,
            name='E',
        )
        point = sk.point(3.0 * inch, 0.5 * inch, name='P')
        pin = sk.point(3.0 * inch, 0.0 * inch, name='Pin')
        along = sk.line(pin, point, name='Along')
        sk.constrain(
            sk.fixed_point(pin),
            sk.vertical(along),
            sk.on_curve(point, curve),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-6)
        assert py == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_mixed_circle_curve_tangent_is_not_a_residual(self, sk, solver):
        """A circle and an equation curve have no tangent residual.

        The centre starts at (3, 2) in. A no-op leaves it there and
        the solver warns that tangent produced nothing.
        """
        curve = sk.curve_parametric(
            x=lambda t: 6.0 * t,
            y=lambda t: 0.0,
            t=(0.0, 1.0),
            name='E',
        )
        centre = sk.point(3.0 * inch, 2.0 * inch, name='C0')
        circle = sk.circle(centre, 1.0 * inch, name='C')
        sk.constrain(
            sk.tangent(circle, curve),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        ox, oy = result.positions['C0']
        assert ox == pytest.approx(3.0 * INCH, abs=1e-8)
        assert oy == pytest.approx(2.0 * INCH, abs=1e-8)

    def test_a_math_sin_curve_is_not_a_residual(self, sk, solver):
        """Callables that cannot take a Sympy symbol stay a no-op.

        ``math.sin`` raises on a symbol, so ``build()`` returns ``[]``
        rather than a residual the solver cannot differentiate. The
        point starts at y = 0.5 in and stays there.
        """
        curve = sk.curve_parametric(
            x=lambda t: 6.0 * t,
            y=lambda t: 2.0 * math.sin(t * math.pi),
            t=(0.0, 1.0),
            name='E',
        )
        point = sk.point(3.0 * inch, 0.5 * inch, name='P')
        pin = sk.point(3.0 * inch, 0.0 * inch, name='Pin')
        along = sk.line(pin, point, name='Along')
        sk.constrain(
            sk.fixed_point(pin),
            sk.vertical(along),
            sk.on_curve(point, curve),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-8)
        assert py == pytest.approx(0.5 * INCH, abs=1e-8)
