"""
tests/test_sketch_taller_inside.py
==================================
``sk.taller`` / ``sk.inside`` hinge residuals after #763 / #811.

AIDL compositional inequalities (Jones et al., arXiv:2502.09819)
are not equalities. The residual is ``max(0, violation)`` — zero
when the relation already holds, the signed miss when it does not.

* Taller, two lines: ``|Δay| ≥ |Δby| + delta`` (Y-span, not chord).
* Taller, two circles: ``r_a ≥ r_b + delta``.
* Inside, two circles: ``d + r_inner + clearance ≤ r_outer``.

Two-arg is the flush size / nest. An authored length Quantity is
a min size-delta / clearance. The residual does not invent a
length. Already-satisfied hinges are inactive for rank diagnosis.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for
a residual that never sees a free variable. Each test starts the free
geometry *off* the inequality so a no-op residual leaves it where it
was.

Mixed / point taller and line-line Inside have no residual
(AIDL consume refuses; no AABB invent). Assembly Taller /
Inside consume as mates (see ``tests/test_aidl_solve_consume.py``).
Drawing consume walks Solid / Assembly children (no sheet
residual). Sketch Centered has its own residual tests. No live
LLM.
"""

from __future__ import annotations

import math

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


class TestTallerMovesGeometry:
    """Named inequality: a short line must grow its Y-span."""

    def test_a_short_line_grows_to_the_taller_span(self, sk, solver):
        """L2 is fixed at 4 in tall; L1 starts at 1 in.

        Taller pins ``|Δay| ≥ |Δby|``. A no-op residual leaves B
        at y = 1 in. Overshoot still counts — this is not an
        equality. Start with a non-zero span so the squared-height
        hinge has a gradient.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 4.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.taller(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        _cx, cy = result.positions['C']
        _dx, dy = result.positions['D']
        assert abs(dy - cy) == pytest.approx(4.0 * INCH, abs=1e-6)
        assert abs(by - ay) >= abs(dy - cy) - 1e-6
        assert abs(by - ay) != pytest.approx(1.0 * INCH, abs=1e-4)

    def test_already_taller_stays_put(self, sk, solver):
        """Satisfied inequality is inactive — do not shrink L1 to L2."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.taller(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert abs(by - ay) == pytest.approx(4.0 * INCH, rel=1e-9)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_taller_circles_grow_the_smaller_radius(self, sk, solver):
        """A starts at r = 1 in; B is pinned at r = 2 in.

        A rim point on A is tied with ``on_curve`` so the grown
        radius is measurable from positions (``{name}_r`` is not
        written back onto the entity).
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(6.0 * inch, 0.0 * inch, name='P')
        rim = sk.point(1.0 * inch, 0.0 * inch, name='R')
        a = sk.circle(o, 1.0 * inch, name='A')
        b = sk.circle(p, 2.0 * inch, name='B')
        spoke = sk.line(o, rim, name='Spoke')
        sk.constrain(
            sk.fixed_point(o),
            sk.fixed_point(p),
            sk.horizontal(spoke),
            sk.on_curve(rim, a),
            sk.radius(b) == 2.0 * inch,
            sk.taller(a, b),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ox, oy = result.positions['O']
        rx, ry = result.positions['R']
        dist = math.hypot(rx - ox, ry - oy)
        assert dist >= 2.0 * INCH - 1e-6
        assert dist != pytest.approx(1.0 * INCH, abs=1e-4)
        assert ry == pytest.approx(oy, abs=1e-5)

    def test_construction_lines_are_the_same_taller(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 4.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.taller(sk.construction(l1), sk.construction(l2)),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert abs(by - ay) >= 4.0 * INCH - 1e-6
        assert abs(by - ay) != pytest.approx(1.0 * INCH, abs=1e-4)

    def test_point_and_line_stay_empty(self, sk, solver):
        """A point has no height — emit-only, not a faked bbox."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 4.0 * inch, name='D')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.fixed_point(c), sk.fixed_point(d), sk.taller(a, l2))

        result = solver.solve(sk)
        assert any('produced no residuals' in w for w in result.warnings)
        ax, ay = result.positions['A']
        assert ax == pytest.approx(0.0, abs=1e-12)
        assert ay == pytest.approx(0.0, abs=1e-12)


class TestInsideMovesGeometry:
    """Named inequality: an outer-lying circle must enter the host."""

    def test_an_outside_circle_moves_inside(self, sk, solver):
        """Outer is fixed at the origin, r = 2 in. Inner starts at x = 3 in.

        Inside pins ``d + r_inner ≤ r_outer``. A no-op residual
        leaves the inner centre at 3 in. Radii are pinned so the
        solver cannot shrink the inner circle to zero.
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.inside(inner, outer),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        ox, oy = result.positions['O']
        d = math.hypot(px - ox, py - oy)
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert d <= (2.0 - 0.5) * INCH + 1e-6
        assert px != pytest.approx(3.0 * INCH, abs=1e-4)

    def test_already_inside_stays_put(self, sk, solver):
        """Satisfied containment is inactive — do not drag the inner centre."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.inside(inner, outer),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(1.0 * INCH, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_line_pair_stays_empty(self, sk, solver):
        """Line bbox is not this residual — emit-only, not faked."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.fixed_point(a), sk.inside(l2, l1))

        result = solver.solve(sk)
        assert any('produced no residuals' in w for w in result.warnings)
        _cx, cy = result.positions['C']
        assert cy == pytest.approx(0.0, abs=1e-12)


class TestAuthoredSizeDistance:
    """Named third-arg: hinge uses the authored Quantity, never invents."""

    def test_already_taller_but_short_of_delta_must_grow(self, sk, solver):
        """L1 is already taller than L2, but short of 0.375 in.

        Two-arg Taller would stay put (``|Δay| > |Δby|``). The
        authored size-delta must grow L1. A no-op residual leaves
        B at y = 1.1 in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.1 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.taller(l1, l2, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        _cx, cy = result.positions['C']
        _dx, dy = result.positions['D']
        assert abs(dy - cy) == pytest.approx(1.0 * INCH, abs=1e-6)
        assert abs(by - ay) >= abs(dy - cy) + 0.375 * INCH - 1e-6
        assert abs(by - ay) != pytest.approx(1.1 * INCH, abs=1e-4)

    def test_already_clearing_the_delta_stays_put(self, sk, solver):
        """Satisfied size-delta is inactive — do not shrink L1 to 1.375 in."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.taller(l1, l2, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert abs(by - ay) == pytest.approx(4.0 * INCH, rel=1e-9)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_taller_circles_grow_by_the_authored_delta(self, sk, solver):
        """A starts at r = 2.1 in; B is pinned at r = 2 in.

        Two-arg Taller would stay put. Authored 0.375 in must grow A.
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(6.0 * inch, 0.0 * inch, name='P')
        rim = sk.point(2.1 * inch, 0.0 * inch, name='R')
        a = sk.circle(o, 2.1 * inch, name='A')
        b = sk.circle(p, 2.0 * inch, name='B')
        spoke = sk.line(o, rim, name='Spoke')
        sk.constrain(
            sk.fixed_point(o),
            sk.fixed_point(p),
            sk.horizontal(spoke),
            sk.on_curve(rim, a),
            sk.radius(b) == 2.0 * inch,
            sk.taller(a, b, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ox, oy = result.positions['O']
        rx, ry = result.positions['R']
        dist = math.hypot(rx - ox, ry - oy)
        assert dist >= 2.375 * INCH - 1e-6
        assert dist != pytest.approx(2.1 * INCH, abs=1e-4)
        assert ry == pytest.approx(oy, abs=1e-5)

    def test_inside_short_of_clearance_must_move(self, sk, solver):
        """Inner is already inside, but short of 0.375 in clearance.

        Two-arg Inside would stay put (``d + r_inner < r_outer``).
        The authored clearance must pull the centre closer.
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(1.4 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.inside(inner, outer, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        px, py = result.positions['P']
        ox, oy = result.positions['O']
        d = math.hypot(px - ox, py - oy)
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert d <= (2.0 - 0.5 - 0.375) * INCH + 1e-6
        assert px != pytest.approx(1.4 * INCH, abs=1e-4)

    def test_already_clearing_inside_stays_put(self, sk, solver):
        """Satisfied clearance is inactive — do not drag the inner centre."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(0.5 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.inside(inner, outer, 0.375 * inch),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(0.5 * INCH, rel=1e-9)
        assert py == pytest.approx(0.0, abs=1e-12)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_two_arg_does_not_invent_the_size(self, sk, solver):
        """Missing third argument stays flush — already-taller stays put."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.1 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(c),
            sk.fixed_point(d),
            sk.vertical(l1),
            sk.taller(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        _ax, ay = result.positions['A']
        _bx, by = result.positions['B']
        assert abs(by - ay) == pytest.approx(1.1 * INCH, rel=1e-9)

    def test_bare_number_delta_is_refused(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        with pytest.raises(TypeError, match='length Quantity'):
            sk.taller(l1, l2, 0.375)

    def test_angle_delta_is_refused(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        with pytest.raises(TypeError, match='length Quantity'):
            sk.taller(l1, l2, 30.0 * degree)
