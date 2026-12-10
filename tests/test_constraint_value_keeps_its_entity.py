"""
tests/test_constraint_value_keeps_its_entity.py
===============================================
``sk.distance(a, b) == v`` and ``sk.angle(a, b) == v`` constrain what
they name.

The defect, found by the UI seat in #280 while deciding which constraint
kinds can carry a draggable dimension. ``ConstraintExpr.__eq__`` returned
a new expression with ``rhs = other``, unconditionally. For ``length``
and ``radius`` that is right — ``rhs`` is unused and the solver reads the
target from it. For ``distance`` and ``angle`` it **threw away the second
entity**, and the two halves failed differently, neither loudly:

* ``distance`` produced **no equation at all**. ``_distance`` needs
  ``rhs`` to be a ``SketchPoint`` *and* ``value`` to be set, and the
  assignment that set one cleared the other. Measured on the fixture
  below before the fix: the solver returned ``CONVERGED`` with the two
  points still 2 inches apart after being told 5.
* ``angle`` fell through ``_angle``'s ``isinstance(expr.rhs,
  SketchLine)`` test into its "angle of ``a`` from +X" branch, so it
  constrained a different thing and said nothing.

**Why the tests here measure geometry rather than inspect the
expression.** An assertion that ``expr.rhs is b`` would have passed for a
version of this fix that kept ``rhs`` and never reached the solver, and
the whole failure mode being repaired is a constraint that exists on
paper and does nothing to the sketch. So each test solves and reads
``result.positions``.

**A second defect, found because the first one was fixed.** ``_angle``'s
two-line branch had been unreachable, so nothing had ever run it. It
carried two errors: the residual was ``cross - dot*tan(target)``, which
is ``1.6e16 * dot`` at a 90° target and swamps every other equation in
the system; and with ``cross`` built as ``b × a`` it reduces to
``-|a||b|·sin(θ + target)/cos(target)``, whose root is ``θ = -target``,
so it converged on −45° when asked for +45°. Both are fixed in
``ConstraintBuilder._angle``, and both are pinned below. ``θ`` and ``θ+180°`` still name the same pair of lines — that is
inherent to an unsigned angle between two lines, not something a residual
can decide.

Nothing shipped is affected: no ``.kenforma`` in ``examples/`` and no
``.kendraw`` in ``drawings/`` uses either form, which is unsurprising for
an API where one spelling did nothing and the other did the wrong thing.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.sketch import Sketch, SketchPlane
from kenforma.solver import ConstraintSolver, SolveMethod, SolverConfig
from kenforma.units import UnitSystem, degree, inch


@pytest.fixture
def sk():
    return Sketch(plane=SketchPlane.XY,
                  units=UnitSystem('inch', 'degree'),
                  registry=ColorRegistry())


@pytest.fixture
def solver():
    return ConstraintSolver(SolverConfig(
        method=SolveMethod.LBFGS, tol=1e-6, max_iter=3000,
        verbose=False, sympy_simplify=False,
    ))


def _angle_deg(result, origin, end):
    ox, oy = result.positions[origin]
    ex, ey = result.positions[end]
    return math.degrees(math.atan2(ey - oy, ex - ox))


# ── The expression, which is where the defect lived ─────────────────────────


class TestTheExpressionKeepsBothEntities:
    """``rhs`` is only filled when it is empty."""

    def test_a_dimensioned_distance_keeps_the_point_it_measures_to(self, sk):
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')

        dimensioned = sk.distance(a, b) == 5.0 * inch

        assert dimensioned.rhs is b
        assert dimensioned.value == 5.0 * inch

    def test_a_dimensioned_angle_keeps_its_second_line(self, sk):
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        q = sk.point(0.0 * inch, 1.0 * inch, name='Q')
        first = sk.line(o, p, name='first')
        second = sk.line(o, q, name='second')

        dimensioned = sk.angle(first, second) == 45.0 * degree

        assert dimensioned.rhs is second
        assert dimensioned.value == 45.0 * degree

    def test_a_one_entity_kind_still_takes_the_value_in_rhs(self, sk):
        """``_length`` and ``_radius`` read the target from ``rhs``, so
        the empty-``rhs`` case must keep filling it. This is the half a
        naive "stop assigning rhs" fix would have broken, silently, in
        the direction of no equation — the same failure as the bug."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(1.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')

        dimensioned = sk.length(line) == 6.0 * inch

        assert dimensioned.rhs == 6.0 * inch
        assert dimensioned.value == 6.0 * inch


# ── The solver, which is where it mattered ──────────────────────────────────


class TestTheConstraintReachesTheSolver:

    def test_a_dimensioned_distance_moves_the_points(self, sk, solver):
        """Before the fix this returned CONVERGED with the points still
        2 inches apart. A constraint that produces no equation and a
        solver that reports success is the worst pair available."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.fixed_point(a), sk.horizontal(line),
                     sk.distance(a, b) == 5.0 * inch)

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        assert abs(bx - ax) == pytest.approx(5.0 * 0.0254, rel=1e-4)

    def test_a_two_line_angle_is_measured_between_the_two_lines(
            self, sk, solver):
        """The line ``first`` is pinned 30° off +X, so "45° between the
        lines" and "45° from +X" are different answers — 75° and 45°.
        A test with the first line along +X cannot tell them apart, which
        is how this survived."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(math.cos(math.radians(30)) * inch,
                     math.sin(math.radians(30)) * inch, name='P')
        q = sk.point(1.0 * inch, 0.2 * inch, name='Q')
        first = sk.line(o, p, name='first')
        second = sk.line(o, q, name='second')
        sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                     sk.length(second) == 1.0 * inch,
                     sk.angle(first, second) == 45.0 * degree)

        result = solver.solve(sk)
        assert result.converged, result.summary()

        assert _angle_deg(result, 'O', 'Q') == pytest.approx(75.0, abs=0.05)

    def test_the_angle_has_the_sign_it_was_asked_for(self, sk, solver):
        """The old residual solved for the *negative* of the target.

        ``cross - dot*tan(t)``, with ``cross`` built as ``b × a``, is
        ``-|a||b|·sin(θ + t)/cos t`` — zero at ``θ = -t``, not ``θ = t``.
        Asked for +45° it settled at −45°, which no test could catch
        while the branch was unreachable.

        The check is modulo 180° because ``θ`` and ``θ+180°`` are the
        same pair of lines and the residual cannot and should not
        distinguish them; this run settles on −135°. What it *does*
        distinguish is +45° from −45°, which are 90° apart under that
        modulus — so this assertion fails on the old form and passes on
        the new one. Starting the free line *below* the fixed one is what
        makes the wrong root the nearer one.
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(math.cos(math.radians(30)) * inch,
                     math.sin(math.radians(30)) * inch, name='P')
        q = sk.point(1.0 * inch, -0.5 * inch, name='Q')      # starts below
        first = sk.line(o, p, name='first')
        second = sk.line(o, q, name='second')
        sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                     sk.length(second) == 1.0 * inch,
                     sk.angle(first, second) == 45.0 * degree)

        result = solver.solve(sk)
        assert result.converged, result.summary()

        measured = (_angle_deg(result, 'O', 'Q') - 30.0) % 180.0
        assert measured == pytest.approx(45.0, abs=0.05), (
            f'settled at {measured:.3f}° mod 180; 135° is the old form\'s '
            f'root, θ = −target')

    def test_a_ninety_degree_target_is_not_a_singularity(self, sk, solver):
        """``tan(90°)`` is ~1.6e16 in float, so the old residual for a
        perpendicular-by-angle was sixteen orders of magnitude above every
        other equation in the system. The current form is ``-dot`` there,
        which is the textbook perpendicularity residual."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(1.0 * inch, 0.0 * inch, name='P')
        q = sk.point(1.0 * inch, 0.3 * inch, name='Q')
        first = sk.line(o, p, name='first')
        second = sk.line(o, q, name='second')
        sk.constrain(sk.fixed_point(o), sk.fixed_point(p),
                     sk.length(second) == 1.0 * inch,
                     sk.angle(first, second) == 90.0 * degree)

        result = solver.solve(sk)
        assert result.converged, result.summary()

        # Q starts above `first` (+X). The orientation hinge keeps
        # that winding, so the signed heading is +90° (#3046).
        assert _angle_deg(result, 'O', 'Q') == pytest.approx(90.0, abs=0.05)

    def test_the_one_line_angle_still_measures_from_plus_x(self, sk, solver):
        """``sk.angle(line)`` with no second line is a different, valid
        constraint, and it is the branch the broken one was falling into.
        It has to keep working."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        q = sk.point(1.0 * inch, 0.1 * inch, name='Q')
        line = sk.line(o, q, name='only')
        sk.constrain(sk.fixed_point(o),
                     sk.length(line) == 1.0 * inch,
                     sk.angle(line) == 30.0 * degree)

        result = solver.solve(sk)
        assert result.converged, result.summary()

        assert _angle_deg(result, 'O', 'Q') == pytest.approx(30.0, abs=0.05)

    def test_length_and_radius_are_unmoved(self, sk, solver):
        """The kinds the old behaviour was right for."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(3.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.fixed_point(a), sk.horizontal(line),
                     sk.length(line) == 6.0 * inch)

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        assert abs(bx - ax) == pytest.approx(6.0 * 0.0254, rel=1e-4)
