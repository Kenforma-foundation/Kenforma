"""
tests/test_sketch_hv_equal.py
=============================
``sk.horizontal``, ``sk.vertical``, and ``sk.equal`` after #499/#518.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for a
residual that never sees a free variable, and the whole failure mode
being repaired is a constraint that exists on paper and does not move
the sketch. Each test starts the free point *off* the constraint so a
no-op residual leaves it where it was.

A sloped line marked horizontal, a sloped line marked vertical, and
two unequal-length lines are the pins. Construction unwraps so a
centreline spelling is the same residual. ``sk.tangent`` /
``sk.on_curve`` / ``{name}_r`` / ``{name}_t`` stay as #499/#518.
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


# ── horizontal ───────────────────────────────────────────────────────────────


class TestHorizontalMovesGeometry:

    def test_a_sloped_line_becomes_horizontal(self, sk, solver):
        """A is fixed at the origin; B starts at (4, 2) in.

        Horizontal pins y only. A no-op residual leaves B at y = 2 in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(line),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ay == pytest.approx(by, abs=1e-6)
        assert by == pytest.approx(0.0, abs=1e-6)
        assert bx == pytest.approx(4.0 * INCH, abs=1e-5)
        assert ax == pytest.approx(0.0, abs=1e-6)

    def test_a_construction_line_is_the_same_horizontal(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.horizontal(centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        _, by = result.positions['B']
        assert by == pytest.approx(0.0, abs=1e-6)


# ── vertical ─────────────────────────────────────────────────────────────────


class TestVerticalMovesGeometry:

    def test_a_sloped_line_becomes_vertical(self, sk, solver):
        """A is fixed at the origin; B starts at (2, 4) in.

        Vertical pins x only. A no-op residual leaves B at x = 2 in.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 4.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(
            sk.fixed_point(a),
            sk.vertical(line),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        assert ax == pytest.approx(bx, abs=1e-6)
        assert bx == pytest.approx(0.0, abs=1e-6)
        assert by == pytest.approx(4.0 * INCH, abs=1e-5)
        assert ay == pytest.approx(0.0, abs=1e-6)

    def test_a_construction_line_is_the_same_vertical(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(2.0 * inch, 4.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.vertical(centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        bx, _ = result.positions['B']
        assert bx == pytest.approx(0.0, abs=1e-6)


# ── equal ────────────────────────────────────────────────────────────────────


class TestEqualMovesGeometry:

    def _fixed_and_free_lines(self, sk, equal_args):
        """L1 is a fixed 4 in span; L2 starts 2 in, already horizontal."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        first, second = (l1, l2) if equal_args == 'long_short' else (l2, l1)
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(l2),
            sk.equal(first, second),
        )
        return sk

    def test_a_shorter_line_grows_to_equal_length(self, sk, solver):
        """L1 is fixed at 4 in; L2 starts at 2 in on y = 2 in.

        Horizontal holds L2's y, so the only thing equal can move is
        D.x. A no-op residual leaves D at x = 2 in.
        """
        self._fixed_and_free_lines(sk, 'long_short')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        len1 = abs(bx - ax)
        len2 = abs(dx - cx)
        assert len1 == pytest.approx(len2, rel=1e-4)
        assert len2 == pytest.approx(4.0 * INCH, rel=1e-4)
        assert dy == pytest.approx(2.0 * INCH, abs=1e-5)
        assert cy == pytest.approx(2.0 * INCH, abs=1e-5)
        # Either side of C satisfies equal length; the no-op left x = 2 in.
        assert abs(dx - cx) == pytest.approx(4.0 * INCH, rel=1e-4)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.equal(short, long)`` is the same residual."""
        self._fixed_and_free_lines(sk, 'short_long')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        ax, _ = result.positions['A']
        bx, _ = result.positions['B']
        cx, _ = result.positions['C']
        dx, _ = result.positions['D']
        assert abs(bx - ax) == pytest.approx(abs(dx - cx), rel=1e-4)

    def test_a_construction_line_is_the_same_equal(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        raw = sk.line(c, d, name='L2')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.horizontal(raw),
            sk.equal(l1, centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        cx, _ = result.positions['C']
        dx, _ = result.positions['D']
        assert abs(dx - cx) == pytest.approx(4.0 * INCH, rel=1e-4)
