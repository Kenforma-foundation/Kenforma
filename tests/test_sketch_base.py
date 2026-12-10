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

class TestPoint2D:

    def test_basic(self):
        p = Point2D(1.0, 2.0)
        assert p.x == 1.0
        assert p.y == 2.0

    def test_distance_to(self):
        a = Point2D(0.0, 0.0)
        b = Point2D(3.0, 4.0)
        assert a.distance_to(b) == pytest.approx(5.0)

    def test_distance_symmetric(self):
        a = Point2D(1.0, 2.0)
        b = Point2D(4.0, 6.0)
        assert a.distance_to(b) == pytest.approx(b.distance_to(a))

    def test_midpoint(self):
        a = Point2D(0.0, 0.0)
        b = Point2D(2.0, 4.0)
        m = a.midpoint(b)
        assert m.x == pytest.approx(1.0)
        assert m.y == pytest.approx(2.0)

    def test_add(self):
        a = Point2D(1.0, 2.0)
        b = Point2D(3.0, 4.0)
        c = a + b
        assert c.x == pytest.approx(4.0)
        assert c.y == pytest.approx(6.0)

    def test_sub(self):
        a = Point2D(3.0, 4.0)
        b = Point2D(1.0, 2.0)
        c = a - b
        assert c.x == pytest.approx(2.0)
        assert c.y == pytest.approx(2.0)

    def test_mul(self):
        p = Point2D(2.0, 3.0)
        q = p * 2.0
        assert q.x == pytest.approx(4.0)
        assert q.y == pytest.approx(6.0)

    def test_as_array(self):
        p   = Point2D(1.5, 2.5)
        arr = p.as_array()
        assert arr.shape == (2,)
        assert arr[0] == pytest.approx(1.5)
        assert arr[1] == pytest.approx(2.5)

    def test_origin(self):
        o = Point2D.origin()
        assert o.x == 0.0
        assert o.y == 0.0

    def test_repr(self):
        p = Point2D(1.0, 2.0)
        assert 'Point2D' in repr(p)


# ── SketchPoint ───────────────────────────────────────────────────────────────

