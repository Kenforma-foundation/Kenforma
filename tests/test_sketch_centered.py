"""
tests/test_sketch_centered.py
=============================
``sk.centered`` equality residual after #770 / #780.

AIDL planar ``Centered`` (Jones et al., arXiv:2502.09819) is
HorizontallyCentered + VerticallyCentered — an equality, not a
hinge. The residual is centre / midpoint coincidence:

* Two circles: ``ax = bx``, ``ay = by`` (same as concentric).
* Two lines: midpoints coincide (bbox midplanes).

**Why the tests measure geometry rather than inspect the expression.**
An assertion that ``build()`` returns a non-empty list would pass for
a residual that never sees a free variable. Each test starts the free
geometry *off* the alignment so a no-op residual leaves it where it
was.

Points and mixed pairs have no residual (AIDL consume
refuses; no AABB invent). Assembly Centered
consumes planar ``MIDPLANE`` mates (see ``tests/test_aidl_solve_consume.py``).
Drawing consume walks Solid / Assembly children (no sheet
residual). No live LLM.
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


class TestCenteredMovesGeometry:
    """Named equality: an off-centre circle must share a centre."""

    def test_an_offset_circle_moves_to_the_host_centre(self, sk, solver):
        """Outer is fixed at the origin. Inner starts at (2 in, 1 in).

        Centered pins ``ax = bx``, ``ay = by``. A no-op residual
        leaves the inner centre at (2, 1). Radii are not this
        residual — they stay whatever they were.
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.centered(inner, outer),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)

        px, py = result.positions['P']
        ox, oy = result.positions['O']
        assert ox == pytest.approx(0.0, abs=1e-6)
        assert oy == pytest.approx(0.0, abs=1e-6)
        assert px == pytest.approx(ox, abs=1e-6)
        assert py == pytest.approx(oy, abs=1e-6)
        assert px != pytest.approx(2.0 * INCH, abs=1e-4)

    def test_already_centered_stays_put(self, sk, solver):
        """Satisfied equality does not invent a new gap or offset.

        Radii are pinned so the only remaining DOF is the inner
        centre, which Centered consumes — unlike a hinge, this
        equality stays active for rank diagnosis.
        """
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(0.0 * inch, 0.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.radius(inner) == 0.5 * inch,
            sk.radius(outer) == 2.0 * inch,
            sk.centered(inner, outer),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-12)
        assert py == pytest.approx(0.0, abs=1e-12)
        assert diagnose_sketch(sk) is ConstraintSystemStatus.WELL_CONSTRAINED

    def test_line_midpoints_coincide(self, sk, solver):
        """L1 is a fixed vertical span; L2's free end must share the midplane.

        Midpoint of L1 is (0, 2 in). C is pinned at (4, 0); D starts
        at (4, 2). Centered drives D so the midpoints match.
        """
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(4.0 * inch, 0.0 * inch, name='C')
        d = sk.point(4.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.fixed_point(a),
            sk.fixed_point(b),
            sk.fixed_point(c),
            sk.centered(l1, l2),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        ax, ay = result.positions['A']
        bx, by = result.positions['B']
        cx, cy = result.positions['C']
        dx, dy = result.positions['D']
        mid1x = (ax + bx) / 2
        mid1y = (ay + by) / 2
        mid2x = (cx + dx) / 2
        mid2y = (cy + dy) / 2
        assert mid1x == pytest.approx(0.0, abs=1e-6)
        assert mid1y == pytest.approx(2.0 * INCH, abs=1e-6)
        assert mid2x == pytest.approx(mid1x, abs=1e-6)
        assert mid2y == pytest.approx(mid1y, abs=1e-6)
        assert dx != pytest.approx(4.0 * INCH, abs=1e-4)

    def test_construction_circles_are_the_same_centered(self, sk, solver):
        """Unwrap has to reach the underlying circle or this is a no-op."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(
            sk.fixed_point(o),
            sk.centered(sk.construction(inner), sk.construction(outer)),
        )

        result = solver.solve(sk)
        assert result.converged, result.summary()
        assert not any('produced no residuals' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(0.0, abs=1e-6)
        assert py == pytest.approx(0.0, abs=1e-6)

    def test_point_and_circle_stay_empty(self, sk, solver):
        """A point has no midplane — emit-only, not a faked bbox."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(sk.fixed_point(o), sk.centered(p, outer))

        result = solver.solve(sk)
        assert any('produced no residuals' in w for w in result.warnings)
        px, py = result.positions['P']
        assert px == pytest.approx(2.0 * INCH, rel=1e-9)
        assert py == pytest.approx(1.0 * INCH, rel=1e-9)

    def test_third_arg_is_refused(self, sk):
        """AIDL Centered is midplane equality — a size is not invented."""
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        inner = sk.circle(p, 0.5 * inch, name='inner')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        with pytest.raises(TypeError, match='size-distance is not invented'):
            sk.centered(inner, outer, 0.375 * inch)
