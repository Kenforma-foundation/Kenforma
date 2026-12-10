"""
tests/test_sketch_concentric.py
===============================
``sk.concentric`` after #535/#541.

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for a
residual that never sees a free variable, and the whole failure mode
being repaired is a constraint that exists on paper and does not move
the sketch. Each test starts the free point *off* the constraint so a
no-op residual leaves it where it was.

Two-circle concentric (centers coincide: Δx = 0, Δy = 0) is the pin.
Construction unwraps so a construction-circle spelling is the same
residual. Mixed line/circle is not a residual. ``sk.horizontal`` /
``sk.vertical`` / ``sk.equal`` / ``sk.parallel`` / ``sk.perpendicular``
/ ``sk.midpoint`` / ``sk.coincident`` / ``sk.symmetric`` /
``sk.distance`` / ``sk.tangent`` / ``sk.on_curve`` / ``{name}_r`` /
``{name}_t`` stay as #499/#518/#532/#535/#541.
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


# ── concentric ───────────────────────────────────────────────────────────────


class TestConcentricMovesGeometry:

    def _fixed_and_offset(self, sk, concentric_args):
        """C1 is a fixed unit circle at the origin; C2 starts at (3, 2) in."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 2.0 * inch, name='P')
        c1 = sk.circle(o, 1.0 * inch, name='C1')
        c2 = sk.circle(p, 2.0 * inch, name='C2')
        first, second = (c1, c2) if concentric_args == 'fixed_free' else (c2, c1)
        sk.constrain(
            sk.fixed_point(o),
            sk.concentric(first, second),
        )
        return sk

    def test_an_offset_circle_moves_onto_a_fixed_center(self, sk, solver):
        """C1 is fixed at the origin; C2 starts at (3, 2) in.

        Concentric pins the two centres together. A no-op residual
        leaves P at (3, 2) in. Radii are not this residual.
        """
        self._fixed_and_offset(sk, 'fixed_free')

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        ox, oy = result.positions['O']
        px, py = result.positions['P']
        assert px == pytest.approx(ox, abs=1e-6)
        assert py == pytest.approx(oy, abs=1e-6)
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_argument_order_does_not_matter(self, sk, solver):
        """``sk.concentric(offset, fixed)`` is the same residual."""
        self._fixed_and_offset(sk, 'free_fixed')

        result = solver.solve(sk)
        assert result.converged, result.summary()

        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_a_construction_circle_is_the_same_concentric(self, sk, solver):
        """Unwrap has to reach the underlying circle or this is a no-op."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 2.0 * inch, name='P')
        c1 = sk.circle(o, 1.0 * inch, name='C1')
        raw = sk.circle(p, 2.0 * inch, name='C2')
        mark = sk.construction(raw, name='CL')
        sk.constrain(
            sk.fixed_point(o),
            sk.concentric(c1, mark),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_mixed_line_circle_is_not_a_residual(self, sk, solver):
        """A line and a circle have no concentric residual.

        P starts off the origin. A no-op leaves it at (3, 2) in and
        the solver warns that concentric produced nothing.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        p = sk.point(3.0 * inch, 2.0 * inch, name='P')
        circle = sk.circle(p, 1.0 * inch, name='C1')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.concentric(line, circle),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        assert px == pytest.approx(3.0 * INCH, abs=1e-8)
        assert py == pytest.approx(2.0 * INCH, abs=1e-8)
