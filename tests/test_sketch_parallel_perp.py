"""
tests/test_sketch_parallel_perp.py
==================================
``sk.parallel`` and ``sk.perpendicular`` after #532.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for a
residual that never sees a free variable, and the whole failure mode
being repaired is a constraint that exists on paper and does not move
the sketch. Each test starts the free point *off* the constraint so a
no-op residual leaves it where it was.

Two-line parallel (cross ~ 0) and perpendicular (dot ~ 0) are the
pins. Construction unwraps so a centreline spelling is the same
residual. Mixed line/circle is not a residual. ``sk.horizontal`` /
``sk.vertical`` / ``sk.equal`` / ``sk.tangent`` / ``sk.on_curve`` /
``{name}_r`` / ``{name}_t`` stay as #499/#518/#532.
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


def _dir(result, start, end):
    sx, sy = result.positions[start]
    ex, ey = result.positions[end]
    return ex - sx, ey - sy


def _cross(da, db):
    return da[0] * db[1] - da[1] * db[0]


def _dot(da, db):
    return da[0] * db[0] + da[1] * db[1]


# ── parallel ─────────────────────────────────────────────────────────────────


class TestParallelMovesGeometry:

    def _fixed_and_sloped(self, sk, parallel_args):
        """L1 is a fixed 4 in horizontal; L2 starts sloped from C."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        first, second = (l1, l2) if parallel_args == 'fixed_free' else (l2, l1)
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.parallel(first, second),
        )
        return sk

    def test_a_sloped_line_becomes_parallel(self, sk, solver):
        """L1 is fixed on the x-axis; D starts at (3, 3) in.

        Parallel to a horizontal line pins D.y to C.y. A no-op residual
        leaves D at y = 3 in.
        """
        self._fixed_and_sloped(sk, 'fixed_free')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        da = _dir(result, 'A', 'B')
        db = _dir(result, 'C', 'D')
        assert _cross(da, db) == pytest.approx(0.0, abs=1e-5)

        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dy == pytest.approx(cy, abs=1e-6)
        assert dy == pytest.approx(2.0 * INCH, abs=1e-6)
        assert dx == pytest.approx(3.0 * INCH, abs=1e-5)
        assert cx == pytest.approx(0.0, abs=1e-6)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.parallel(sloped, fixed)`` is the same residual."""
        self._fixed_and_sloped(sk, 'free_fixed')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        da = _dir(result, 'A', 'B')
        db = _dir(result, 'C', 'D')
        assert _cross(da, db) == pytest.approx(0.0, abs=1e-5)
        _, dy = result.positions['D']
        assert dy == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_construction_line_is_the_same_parallel(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        raw = sk.line(c, d, name='L2')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.parallel(l1, centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        _, dy = result.positions['D']
        assert dy == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A line and a circle have no parallel residual.

        D starts off-horizontal. A no-op leaves it at y = 3 in and the
        solver warns that parallel produced nothing.
        """
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        line = sk.line(c, d, name='L')
        centre = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(c),
            sk.fixed_point(centre),
            sk.parallel(line, circle),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        _, dy = result.positions['D']
        assert dy == pytest.approx(3.0 * INCH, abs=1e-8)


# ── perpendicular ────────────────────────────────────────────────────────────


class TestPerpendicularMovesGeometry:

    def _fixed_and_sloped(self, sk, perp_args):
        """L1 is a fixed 4 in horizontal; L2 starts at ~45° from C."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        first, second = (l1, l2) if perp_args == 'fixed_free' else (l2, l1)
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.perpendicular(first, second),
        )
        return sk

    def test_a_sloped_line_becomes_perpendicular(self, sk, solver):
        """L1 is fixed on the x-axis; D starts at (3, 3) in.

        Perpendicular to a horizontal line pins D.x to C.x. A no-op
        residual leaves D at x = 3 in.
        """
        self._fixed_and_sloped(sk, 'fixed_free')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        da = _dir(result, 'A', 'B')
        db = _dir(result, 'C', 'D')
        assert _dot(da, db) == pytest.approx(0.0, abs=1e-5)

        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        assert dx == pytest.approx(cx, abs=1e-6)
        assert dx == pytest.approx(2.0 * INCH, abs=1e-6)
        assert dy == pytest.approx(3.0 * INCH, abs=1e-5)
        assert cy == pytest.approx(0.0, abs=1e-6)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.perpendicular(sloped, fixed)`` is the same residual."""
        self._fixed_and_sloped(sk, 'free_fixed')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        da = _dir(result, 'A', 'B')
        db = _dir(result, 'C', 'D')
        assert _dot(da, db) == pytest.approx(0.0, abs=1e-5)
        dx, _ = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_a_construction_line_is_the_same_perpendicular(self, sk, solver):
        """Unwrap has to reach the underlying line or this is a no-op."""
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        raw = sk.line(c, d, name='L2')
        centreline = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.perpendicular(l1, centreline),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        dx, _ = result.positions['D']
        assert dx == pytest.approx(2.0 * INCH, abs=1e-6)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A line and a circle have no perpendicular residual.

        D starts off-vertical. A no-op leaves it at x = 3 in and the
        solver warns that perpendicular produced nothing.
        """
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        line = sk.line(c, d, name='L')
        centre = sk.point(1.0 * inch, 1.0 * inch, name='O')
        circle = sk.circle(centre, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(c),
            sk.fixed_point(centre),
            sk.perpendicular(line, circle),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        dx, _ = result.positions['D']
        assert dx == pytest.approx(3.0 * INCH, abs=1e-8)
