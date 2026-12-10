"""OCC build: instance positions, n × seed volume, BRepCheck, save/load."""

from __future__ import annotations

import math
import pickle

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.export.step import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _part(name='driven_occ'):
    return Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
    )


def _cube(part, *, x=0.0, y=0.0, size=5.0, name='Pad'):
    @part.sketch(part.XY_plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline([
            (x * mm, y * mm),
            ((x + size) * mm, y * mm),
            ((x + size) * mm, (y + size) * mm),
            (x * mm, (y + size) * mm),
        ], name=f'{name}_outline')
        return sk

    return part.extrude(profile, depth=size * mm, name=name)


def _brepcheck(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    return bool(BRepCheck_Analyzer(shape).IsValid())


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _evaluate(part):
    compound, solids = FeatureEvaluator(part).evaluate()
    assert solids
    return compound, solids[0]


class TestPatternCurveOcc:
    def test_line_volume_positions_and_brepcheck(self):
        part = _part()
        _cube(part, size=5.0)
        @part.sketch(part.XY_plane, name='guide')
        def guide(sk):
            a = sk.point(0.0 * mm, 0.0 * mm)
            b = sk.point(60.0 * mm, 0.0 * mm)
            sk.line(a, b, name='C1')
            return sk

        part.pattern_curve(part.get_feature('Pad'), guide(), count=4, name='Along')
        _compound, solid = _evaluate(part)
        volume = FeatureEvaluator._solid_volume(solid)
        assert volume == pytest.approx(4 * 125.0, rel=1e-6)
        assert _brepcheck(solid)
        xmin, ymin, zmin, xmax, ymax, zmax = _bbox(solid)
        assert xmin == pytest.approx(0.0, abs=1e-6)
        assert xmax == pytest.approx(65.0, abs=1e-6)
        assert ymin == pytest.approx(0.0, abs=1e-6)
        assert ymax == pytest.approx(5.0, abs=1e-6)
        assert zmin == pytest.approx(0.0, abs=1e-6)
        assert zmax == pytest.approx(5.0, abs=1e-6)

    def test_pickle_then_evaluate(self):
        part = _part()
        _cube(part, size=5.0)
        @part.sketch(part.XY_plane, name='guide')
        def guide(sk):
            a = sk.point(0.0 * mm, 0.0 * mm)
            b = sk.point(60.0 * mm, 0.0 * mm)
            sk.line(a, b, name='C1')
            return sk

        part.pattern_curve(part.get_feature('Pad'), guide(), count=4, name='Along')
        loaded = pickle.loads(pickle.dumps(part))
        _compound, solid = _evaluate(loaded)
        assert FeatureEvaluator._solid_volume(solid) == pytest.approx(
            500.0, rel=1e-6)
        assert _brepcheck(solid)

    def test_tangent_align_quarter_circle(self):
        part = _part()
        _cube(part, x=27.5, y=-2.5, size=5.0)
        @part.sketch(part.XY_plane, name='arc_guide')
        def guide(sk):
            c = sk.point(0.0 * mm, 0.0 * mm, name='C')
            sk.arc(c, 30.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
            return sk

        part.pattern_curve(
            part.get_feature('Pad'), guide(), count=3,
            align='tangent', name='Along')
        _compound, solid = _evaluate(part)
        volume = FeatureEvaluator._solid_volume(solid)
        assert volume == pytest.approx(3 * 125.0, rel=1e-3)
        assert _brepcheck(solid)


class TestPatternSketchOcc:
    def test_three_points_volume(self):
        part = _part()
        _cube(part, size=5.0)

        @part.sketch(part.XY_plane, name='spots')
        def spots(sk):
            sk.point(0.0 * mm, 0.0 * mm, name='A')
            sk.point(20.0 * mm, 0.0 * mm, name='B')
            sk.point(40.0 * mm, 0.0 * mm, name='C')
            return sk

        part.pattern_sketch(part.get_feature('Pad'), spots(), name='AtPts')
        _compound, solid = _evaluate(part)
        assert FeatureEvaluator._solid_volume(solid) == pytest.approx(
            375.0, rel=1e-6)
        assert _brepcheck(solid)
        xmin, _ymin, _zmin, xmax, _ymax, _zmax = _bbox(solid)
        assert xmin == pytest.approx(0.0, abs=1e-6)
        assert xmax == pytest.approx(45.0, abs=1e-6)


class TestPatternFillOcc:
    def test_square_fill_volume(self):
        part = _part()
        _cube(part, size=5.0)

        @part.sketch(part.XY_plane, name='region')
        def region(sk):
            sk.polyline([
                (0.0 * mm, 0.0 * mm),
                (40.0 * mm, 0.0 * mm),
                (40.0 * mm, 40.0 * mm),
                (0.0 * mm, 40.0 * mm),
            ], name='box')
            return sk

        part.pattern_fill(
            part.get_feature('Pad'), region(), spacing=20 * mm, name='Fill')
        _compound, solid = _evaluate(part)
        assert FeatureEvaluator._solid_volume(solid) == pytest.approx(
            9 * 125.0, rel=1e-6)
        assert _brepcheck(solid)
        xmin, ymin, _zmin, xmax, ymax, _zmax = _bbox(solid)
        assert xmin == pytest.approx(0.0, abs=1e-6)
        assert xmax == pytest.approx(45.0, abs=1e-6)
        assert ymin == pytest.approx(0.0, abs=1e-6)
        assert ymax == pytest.approx(45.0, abs=1e-6)
