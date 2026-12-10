"""
tests/test_sketch.py
====================
Tests for the Kenforma sketch entity system.

Run with:
    pytest tests/test_sketch.py -v
"""

import math
import pytest
import numpy as np
import pint

from kenforma.sketch import (
    Sketch, SketchPlane, SketchEntity, SketchPoint, SketchLine,
    SketchArc, SketchCircle, SketchConstruction, SketchCurve,
    ConstraintExpr, Point2D,
)
from kenforma.units import UnitSystem, inch, mm, meter, degree, radian, Q_
from kenforma.color import ColorRegistry, EntityType, Palette


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture
def units_inch():
    return UnitSystem(length=inch, angle=degree)

@pytest.fixture
def units_mm():
    return UnitSystem(length=mm, angle=degree)

@pytest.fixture
def registry():
    return ColorRegistry(palette=Palette.PLASMA)

@pytest.fixture
def sk(units_inch, registry):
    return Sketch(plane=SketchPlane.XY, units=units_inch, registry=registry)

@pytest.fixture
def sk_mm(units_mm, registry):
    return Sketch(plane=SketchPlane.XY, units=units_mm, registry=registry)


# ── Point2D ───────────────────────────────────────────────────────────────────


    def test_bare_float_uses_ambient(self, sk, units_inch):
        """Bare float coordinates use ambient (inch) units."""
        A = sk.point(6.0, 0.0, name='A')
        # SI: 6 inches = 0.1524 m
        assert A.x == pytest.approx(6.0 * 0.0254, rel=1e-6)
        assert A.y == pytest.approx(0.0)

    def test_explicit_quantity(self, sk):
        """Explicit pint Quantity overrides ambient."""
        A = sk.point(Q_(100.0, mm), Q_(50.0, mm), name='A')
        assert A.x == pytest.approx(0.1, rel=1e-6)
        assert A.y == pytest.approx(0.05, rel=1e-6)

    def test_display_units(self, sk):
        """Display values in ambient (inch) units."""
        A = sk.point(6.0, 3.0, name='A')
        assert A.x_display.magnitude == pytest.approx(6.0, rel=1e-6)
        assert A.y_display.magnitude == pytest.approx(3.0, rel=1e-6)

    def test_mm_ambient(self, sk_mm):
        """mm ambient system wraps correctly."""
        A = sk_mm.point(50.0, 25.0, name='A')
        assert A.x == pytest.approx(0.05, rel=1e-6)
        assert A.y == pytest.approx(0.025, rel=1e-6)

    def test_position_property(self, sk):
        A = sk.point(1.0, 2.0, name='A')
        pos = A.position
        assert isinstance(pos, Point2D)
        assert pos.x == pytest.approx(A.x)
        assert pos.y == pytest.approx(A.y)

    def test_entity_type(self, sk):
        A = sk.point(0.0, 0.0, name='A')
        assert A.entity_type == EntityType.POINT

    def test_color_registered(self, sk, registry):
        sk.point(0.0, 0.0, name='A')
        assert registry.is_registered('A', EntityType.POINT)

    def test_style_accessible(self, sk):
        A = sk.point(0.0, 0.0, name='A')
        style = A.style
        assert style is not None

    def test_pin_unpin(self, sk):
        A = sk.point(0.0, 0.0, name='A')
        assert not A.pinned
        A.pin()
        assert A.pinned
        A.unpin()
        assert not A.pinned

    def test_pin_returns_self(self, sk):
        A = sk.point(0.0, 0.0, name='A')
        assert A.pin() is A

    def test_distance_to(self, sk):
        A = sk.point(0.0, 0.0, name='A')
        B = sk.point(3.0, 4.0, name='B')
        # 3,4,5 triangle in inches → SI
        d = A.distance_to(B)
        expected = 5.0 * 0.0254
        assert d == pytest.approx(expected, rel=1e-6)

    def test_duplicate_name_raises(self, sk):
        sk.point(0.0, 0.0, name='A')
        with pytest.raises(ValueError, match="already exists"):
            sk.point(1.0, 0.0, name='A')

    def test_auto_name(self, sk):
        p0 = sk.point(0.0, 0.0)
        p1 = sk.point(1.0, 0.0)
        assert p0.name == 'P0'
        assert p1.name == 'P1'

    def test_set_color(self, sk):
        from kenforma.color import Color
        A = sk.point(0.0, 0.0, name='A')
        A.set_color(Color.RED)
        assert A.style.color == Color.RED

    def test_repr(self, sk):
        A = sk.point(6.0, 3.0, name='A')
        r = repr(A)
        assert 'SketchPoint' in r
        assert 'A' in r

    def test_to_dict(self, sk):
        A = sk.point(1.0, 2.0, name='A')
        d = A.to_dict()
        assert d['type'] == 'point'
        assert d['name'] == 'A'
        assert 'x_si' in d
        assert 'y_si' in d


# ── SketchLine ────────────────────────────────────────────────────────────────

class TestSketchCircle:

    def test_basic(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        assert C1.radius == pytest.approx(1.0 * 0.0254, rel=1e-6)

    def test_diameter(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        assert C1.diameter == pytest.approx(2.0 * 1.0 * 0.0254, rel=1e-6)

    def test_area(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        r  = 1.0 * 0.0254
        assert C1.area == pytest.approx(math.pi * r**2, rel=1e-6)

    def test_circumference(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        r  = 1.0 * 0.0254
        assert C1.circumference == pytest.approx(2 * math.pi * r, rel=1e-6)

    def test_contains_point_inside(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        assert C1.contains_point(Point2D(0.0, 0.0))

    def test_contains_point_outside(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        # 10 inches away — well outside 1-inch radius circle
        assert not C1.contains_point(Point2D(10.0 * 0.0254, 0.0))

    def test_to_polyline_shape(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        pts = C1.to_polyline(n=128)
        assert pts.shape == (128, 2)

    def test_to_polyline_on_circle(self, sk):
        """All polyline points lie on the circle."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        pts = C1.to_polyline(n=64)
        r   = C1.radius
        for pt in pts:
            dist = math.sqrt(pt[0]**2 + pt[1]**2)
            assert dist == pytest.approx(r, rel=1e-6)

    def test_entity_type(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        assert C1.entity_type == EntityType.CIRCLE

    def test_explicit_mm_radius(self, sk):
        """Explicit mm radius in inch-ambient sketch."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=Q_(25.4, mm), name='C1')
        assert C1.radius == pytest.approx(0.0254, rel=1e-6)

    def test_radius_display(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        assert C1.radius_display.magnitude == pytest.approx(1.0, rel=1e-6)

    def test_auto_name(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        c0 = sk.circle(O, radius=1.0*inch)
        assert c0.name == 'C0'

    def test_to_dict(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        d  = C1.to_dict()
        assert d['type'] == 'circle'
        assert 'radius_si' in d

    def test_repr(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        C1 = sk.circle(O, radius=1.0*inch, name='C1')
        assert 'SketchCircle' in repr(C1)


# ── SketchConstruction ────────────────────────────────────────────────────────

class TestSketchConstruction:

    def test_wraps_line(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L_raw')
        CL = sk.construction(L, name='CL1')
        assert CL.underlying is L

    def test_entity_type_construction(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L_raw')
        CL = sk.construction(L, name='CL1')
        assert CL.entity_type == EntityType.CONSTRUCTION

    def test_dashed_style(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L_raw')
        CL = sk.construction(L, name='CL1')
        assert CL.style.dashed is True

    def test_construction_lighter_than_line(self, sk, registry):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L1')
        CL = sk.construction(L, name='CL1')
        lum_line  = L.style.color.luminance()
        lum_const = CL.style.color.luminance()
        assert lum_const > lum_line

    def test_auto_name(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(1.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L_raw')
        cl = sk.construction(L)
        assert cl.name == 'CL0'

    def test_to_dict(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L_raw')
        CL = sk.construction(L, name='CL1')
        d  = CL.to_dict()
        assert d['type'] == 'construction'
        assert 'underlying' in d

    def test_repr(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L  = sk.line(A, B, name='L_raw')
        CL = sk.construction(L, name='CL1')
        assert 'SketchConstruction' in repr(CL)


# ── SketchCurve ───────────────────────────────────────────────────────────────

class TestSketchCurve:

    def test_parametric_basic(self, sk):
        """Parametric circle via lambda."""
        R  = 1.0   # inch
        E1 = sk.curve_parametric(
            x = lambda t: R * math.cos(t),
            y = lambda t: R * math.sin(t),
            t = (0, 2*math.pi),
            n = 64,
            name = 'E1',
        )
        assert E1.form == 'parametric'
        pts = E1.evaluate()
        assert pts.shape == (64, 2)

    def test_parametric_on_circle(self, sk):
        """Parametric circle points all at correct radius."""
        R   = 1.0  # inch → 0.0254 m
        E1  = sk.curve_parametric(
            x = lambda t: R * math.cos(t),
            y = lambda t: R * math.sin(t),
            t = (0, 2*math.pi),
            n = 128,
            name = 'E1',
        )
        pts  = E1.evaluate()
        r_si = 1.0 * 0.0254
        for pt in pts:
            dist = math.sqrt(pt[0]**2 + pt[1]**2)
            assert dist == pytest.approx(r_si, rel=1e-4)

    def test_explicit_parabola(self, sk):
        """y = x² explicit curve."""
        E2 = sk.curve_explicit(
            f = lambda x: x**2,
            x = (0.0, 2.0),
            n = 32,
            name = 'E2',
        )
        pts = E2.evaluate()
        assert pts.shape == (32, 2)
        # At x=0: y=0; at x=2: y=4 (in ambient inches → SI)
        # First point near x=0
        assert pts[0, 0] == pytest.approx(0.0, abs=1e-4)

    def test_implicit_ellipse(self, sk):
        """Implicit ellipse x²/a² + y²/b² - 1 = 0."""
        a, b = 2.0, 1.0
        E3 = sk.curve_implicit(
            f    = lambda x, y: x**2/a**2 + y**2/b**2 - 1,
            n    = 256,
            name = 'E3',
        )
        pts = E3.evaluate()
        assert pts.ndim == 2
        assert pts.shape[1] == 2

    def test_points_curve(self, sk):
        """curve_points from numpy array."""
        pts_in = np.array([
            [0.0, 0.0],
            [1.0, 1.0],
            [2.0, 0.0],
            [3.0, 1.0],
        ]) * inch
        E4 = sk.curve_points(pts_in, name='E4')
        pts_si = E4.evaluate()
        # Three spans, 12 samples each, plus the end node.
        assert pts_si.shape == (3 * 12 + 1, 2)
        assert pts_si[0, 0] == pytest.approx(0.0)
        # Node 1 is sample 12. One inch is 0.0254 m.
        assert pts_si[12, 0] == pytest.approx(0.0254, rel=1e-5)
        assert pts_si[-1, 0] == pytest.approx(3 * 0.0254, rel=1e-5)

    def test_cache(self, sk):
        """Evaluate caches result."""
        E1 = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), n=64, name='E1'
        )
        pts1 = E1.evaluate()
        pts2 = E1.evaluate()
        assert pts1 is pts2  # same object

    def test_invalidate_cache(self, sk):
        """Invalidating cache forces re-evaluation."""
        E1 = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), n=64, name='E1'
        )
        pts1 = E1.evaluate()
        E1.invalidate_cache()
        pts2 = E1.evaluate()
        assert pts1 is not pts2  # different objects after invalidate

    def test_start_end_points(self, sk):
        E1 = sk.curve_parametric(
            x = lambda t: math.cos(t),
            y = lambda t: math.sin(t),
            t = (0, math.pi/2),
            n = 64, name='E1',
        )
        sp = E1.start_point()
        ep = E1.end_point()
        r  = 1.0 * 0.0254
        assert sp.x == pytest.approx(r, rel=1e-4)
        assert sp.y == pytest.approx(0.0, abs=1e-6)
        assert ep.x == pytest.approx(0.0, abs=1e-5)
        assert ep.y == pytest.approx(r,   rel=1e-4)

    def test_entity_type_curve(self, sk):
        E1 = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), name='E1'
        )
        assert E1.entity_type == EntityType.CURVE

    def test_closed_flag(self, sk):
        pts = np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) * inch
        E4  = sk.curve_points(pts, closed=True, name='E4')
        assert E4.closed is True

    def test_auto_name(self, sk):
        e0 = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t, t=(0,1)
        )
        assert e0.name == 'E0'

    def test_to_dict(self, sk):
        E1 = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), name='E1'
        )
        d = E1.to_dict()
        assert d['type'] == 'curve'
        assert d['form'] == 'parametric'

    def test_repr(self, sk):
        E1 = sk.curve_parametric(
            x=lambda t: t, y=lambda t: t,
            t=(0, 1), name='E1'
        )
        assert 'SketchCurve' in repr(E1)
        assert 'parametric' in repr(E1)


# ── Sketch (container) ────────────────────────────────────────────────────────

