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


# ── SketchPoint ──────────────────────────────────────────────────────────────

class TestSketchPoint:

    def test_explicit_quantity(self, sk):
        """Explicit pint Quantity overrides ambient."""
        A = sk.point(Q_(100.0, mm), Q_(50.0, mm), name='A')
        assert A.x == pytest.approx(0.1, rel=1e-6)
        assert A.y == pytest.approx(0.05, rel=1e-6)

    def test_display_units(self, sk):
        """Display values in ambient (inch) units."""
        A = sk.point(6.0*inch, 3.0*inch, name='A')
        assert A.x_display.magnitude == pytest.approx(6.0, rel=1e-6)
        assert A.y_display.magnitude == pytest.approx(3.0, rel=1e-6)

    def test_position_property(self, sk):
        A = sk.point(1.0*inch, 2.0*inch, name='A')
        pos = A.position
        assert isinstance(pos, Point2D)
        assert pos.x == pytest.approx(A.x)
        assert pos.y == pytest.approx(A.y)

    def test_entity_type(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        assert A.entity_type == EntityType.POINT

    def test_color_registered(self, sk, registry):
        sk.point(0.0*inch, 0.0*inch, name='A')
        assert registry.is_registered('A', EntityType.POINT)

    def test_style_accessible(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        style = A.style
        assert style is not None

    def test_pin_unpin(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        assert not A.pinned
        A.pin()
        assert A.pinned
        A.unpin()
        assert not A.pinned

    def test_pin_returns_self(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        assert A.pin() is A

    def test_distance_to(self, sk):
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(3.0*inch, 4.0*inch, name='B')
        # 3,4,5 triangle in inches → SI
        d = A.distance_to(B)
        expected = 5.0 * 0.0254
        assert d == pytest.approx(expected, rel=1e-6)

    def test_duplicate_name_raises(self, sk):
        sk.point(0.0*inch, 0.0*inch, name='A')
        with pytest.raises(ValueError, match="already exists"):
            sk.point(1.0*inch, 0.0*inch, name='A')

    def test_auto_name(self, sk):
        p0 = sk.point(0.0*inch, 0.0*inch)
        p1 = sk.point(1.0*inch, 0.0*inch)
        assert p0.name == 'P0'
        assert p1.name == 'P1'

    def test_set_color(self, sk):
        from kenforma.color import Color
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        A.set_color(Color.RED)
        assert A.style.color == Color.RED

    def test_repr(self, sk):
        A = sk.point(6.0*inch, 3.0*inch, name='A')
        r = repr(A)
        assert 'SketchPoint' in r
        assert 'A' in r

    def test_to_dict(self, sk):
        A = sk.point(1.0*inch, 2.0*inch, name='A')
        d = A.to_dict()
        assert d['type'] == 'point'
        assert d['name'] == 'A'
        assert 'x_si' in d
        assert 'y_si' in d


# ── SketchLine ────────────────────────────────────────────────────────────────

class TestSketchLine:

    def test_basic(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert L1.start is A
        assert L1.end   is B

    def test_length_si(self, sk):
        """Line length in SI matches point distance."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        expected = 6.0 * 0.0254   # 6 inches in meters
        assert L1.length == pytest.approx(expected, rel=1e-6)

    def test_length_display(self, sk):
        """Length display returns ambient units."""
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert L1.length_display.magnitude == pytest.approx(6.0, rel=1e-6)

    def test_midpoint(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        m  = L1.midpoint
        assert m.x == pytest.approx(3.0 * 0.0254, rel=1e-6)
        assert m.y == pytest.approx(0.0)

    def test_direction_horizontal(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        d  = L1.direction
        assert d[0] == pytest.approx(1.0)
        assert d[1] == pytest.approx(0.0)

    def test_direction_vertical(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(0.0*inch, 4.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        d  = L1.direction
        assert d[0] == pytest.approx(0.0)
        assert d[1] == pytest.approx(1.0)

    def test_direction_diagonal(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(1.0*inch, 1.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        d  = L1.direction
        assert d[0] == pytest.approx(1.0 / math.sqrt(2), rel=1e-6)
        assert d[1] == pytest.approx(1.0 / math.sqrt(2), rel=1e-6)

    def test_normal_perpendicular_to_direction(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert np.dot(L1.direction, L1.normal()) == pytest.approx(0.0, abs=1e-10)

    def test_angle_horizontal(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert L1.angle == pytest.approx(0.0)

    def test_angle_vertical(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(0.0*inch, 6.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert L1.angle == pytest.approx(math.pi / 2)

    def test_angle_45(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(1.0*inch, 1.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert L1.angle == pytest.approx(math.pi / 4, rel=1e-6)

    def test_entity_type(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert L1.entity_type == EntityType.LINE

    def test_line_not_dashed(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert not L1.style.dashed

    def test_auto_name(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(1.0*inch, 0.0*inch, name='B')
        l0 = sk.line(A, B)
        assert l0.name == 'L0'

    def test_auto_name_skips_only_a_taken_line(self, sk):
        """Same-store skip only: a point named L0 must not steal line L0."""
        A = sk.point(0.0*inch, 0.0*inch, name='A')
        B = sk.point(1.0*inch, 0.0*inch, name='B')
        C = sk.point(1.0*inch, 1.0*inch, name='C')
        D = sk.point(0.0*inch, 1.0*inch, name='D')
        sk.point(2.0*inch, 0.0*inch, name='L0')
        sk.line(A, B, name='L1')
        assert sk.line(B, C).name == 'L0'
        assert sk.line(C, D).name == 'L2'

    def test_duplicate_name_raises(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(1.0*inch, 0.0*inch, name='B')
        sk.line(A, B, name='L1')
        with pytest.raises(ValueError, match="already exists"):
            sk.line(A, B, name='L1')

    def test_to_dict(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        d  = L1.to_dict()
        assert d['type']  == 'line'
        assert d['start'] == 'A'
        assert d['end']   == 'B'

    def test_repr(self, sk):
        A  = sk.point(0.0*inch, 0.0*inch, name='A')
        B  = sk.point(6.0*inch, 0.0*inch, name='B')
        L1 = sk.line(A, B, name='L1')
        assert 'SketchLine' in repr(L1)
        assert 'L1' in repr(L1)


# ── SketchArc ─────────────────────────────────────────────────────────────────

class TestSketchArc:

    def test_basic(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(center=O, radius=1.0*inch, start_angle=0.0*degree,
                    sweep_angle=90.0*degree, name='A1')
        assert A1.radius == pytest.approx(1.0 * 0.0254, rel=1e-6)

    def test_start_point(self, sk):
        """Arc start at (r, 0) for start_angle=0."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, start_angle=0.0*degree,
                    sweep_angle=90.0*degree, name='A1')
        sp = A1.start_point
        r  = 1.0 * 0.0254
        assert sp.x == pytest.approx(r, rel=1e-6)
        assert sp.y == pytest.approx(0.0, abs=1e-10)

    def test_end_point_90_sweep(self, sk):
        """Arc end at (0, r) for 90° sweep from 0°."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, start_angle=0.0*degree,
                    sweep_angle=90.0*degree, name='A1')
        ep = A1.end_point
        r  = 1.0 * 0.0254
        assert ep.x == pytest.approx(0.0, abs=1e-10)
        assert ep.y == pytest.approx(r, rel=1e-6)

    def test_arc_length(self, sk):
        """Arc length = r * sweep_angle_radians."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, start_angle=0.0*degree,
                    sweep_angle=90.0*degree, name='A1')
        r        = 1.0 * 0.0254
        expected = r * math.pi / 2
        assert A1.arc_length == pytest.approx(expected, rel=1e-6)

    def test_point_at(self, sk):
        """point_at(0) = start, point_at(1) = end."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, start_angle=0.0*degree,
                    sweep_angle=90.0*degree, name='A1')
        p0 = A1.point_at(0.0)
        p1 = A1.point_at(1.0)
        assert p0.x == pytest.approx(A1.start_point.x, rel=1e-6)
        assert p1.y == pytest.approx(A1.end_point.y, rel=1e-6)

    def test_to_polyline_shape(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, start_angle=0.0*degree,
                    sweep_angle=90.0*degree, name='A1')
        pts = A1.to_polyline(n=64)
        assert pts.shape == (65, 2)

    def test_entity_type(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, name='A1')
        assert A1.entity_type == EntityType.ARC

    def test_explicit_radian_angle(self, sk):
        """Explicit radian angle input."""
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch,
                    start_angle=Q_(0.0, radian),
                    sweep_angle=Q_(math.pi/2, radian),
                    name='A1')
        assert A1.sweep_angle == pytest.approx(math.pi / 2, rel=1e-6)

    def test_to_dict(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, name='A1')
        d  = A1.to_dict()
        assert d['type'] == 'arc'
        assert 'radius_si' in d

    def test_repr(self, sk):
        O  = sk.point(0.0*inch, 0.0*inch, name='O')
        A1 = sk.arc(O, radius=1.0*inch, name='A1')
        assert 'SketchArc' in repr(A1)


# ── SketchCircle ──────────────────────────────────────────────────────────────

