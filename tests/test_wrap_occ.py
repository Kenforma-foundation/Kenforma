"""
tests/test_wrap_occ.py
======================
B-rep for ``Part.wrap``: closed valid solids, emboss / deboss
volume, and OCC-time refusals.

Requires pythonocc-core.

Run with:
    pytest tests/test_wrap_occ.py -v
"""

from __future__ import annotations

import math

import pytest


pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required for wrap B-rep')


from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.part.wrap import (
    CAP_AREA_MISMATCH, NO_OCC, NOT_CYLINDRICAL, SKETCH_LARGER,
)
from kenforma.units import UnitSystem, degree, mm

from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeVertex
from OCC.Core.TopAbs import TopAbs_OUT


_RADIUS_MM = 20.0
_HEIGHT_MM = 40.0
_STAMP_W_MM = 10.0
_STAMP_H_MM = 10.0
_DEPTH_MM = 2.0
_STAMP_AREA_MM2 = _STAMP_W_MM * _STAMP_H_MM


def _cylinder(*, wrap=None, depth=_DEPTH_MM, face='Boss.lateral'):
    part = Part(
        name='pipe',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )

    @part.sketch(part.XY_plane, name='blank')
    def blank(sk):
        sk.circle(sk.point(0 * mm, 0 * mm), _RADIUS_MM * mm)
        return sk

    part.extrude(blank, depth=_HEIGHT_MM * mm, name='Boss')

    @part.sketch(part.XY_plane, name='stamp')
    def stamp(sk):
        sk.polyline([
            (2 * mm, 5 * mm),
            ((2 + _STAMP_W_MM) * mm, 5 * mm),
            ((2 + _STAMP_W_MM) * mm, (5 + _STAMP_H_MM) * mm),
            (2 * mm, (5 + _STAMP_H_MM) * mm),
        ])
        return sk

    if wrap is not None:
        part.wrap(stamp, face, mode=wrap, depth=depth * mm, name='Stamp')
    return part


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _is_valid(shape) -> bool:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    return bool(BRepCheck_Analyzer(shape).IsValid())


def _is_closed(shape) -> bool:
    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.TopAbs import TopAbs_SHELL
    from OCC.Core.TopExp import TopExp_Explorer
    walk = TopExp_Explorer(shape, TopAbs_SHELL)
    while walk.More():
        if not BRep_Tool.IsClosed(walk.Current()):
            return False
        walk.Next()
    return True


def _evaluate(part):
    shape, _solids = FeatureEvaluator(part).evaluate()
    assert shape is not None
    return shape


def _sector_volume(area_mm2, depth_mm, radius_mm, *, outward=True) -> float:
    """Added / removed volume of a wrap stamp on a cylinder of radius R.

    Developed area A at the host radius becomes a radial sector
    ``A (D ± D² / 2R)``. Emboss is the outer sign.
    """
    sign = 1.0 if outward else -1.0
    return float(area_mm2) * (
        float(depth_mm)
        + sign * (float(depth_mm) ** 2) / (2.0 * float(radius_mm)))


def _host_chart(part, face='Boss.lateral'):
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    solid = _evaluate(part)
    walk = TopExp_Explorer(solid, TopAbs_FACE)
    while walk.More():
        occ_face = topods.Face(walk.Current())
        surf = BRepAdaptor_Surface(occ_face)
        if surf.GetType() == GeomAbs_Cylinder:
            return (
                surf.Cylinder(),
                float(surf.FirstUParameter()),
                float(surf.LastUParameter()),
                float(surf.FirstVParameter()),
                float(surf.LastVParameter()),
            )
        walk.Next()
    raise AssertionError(f'no cylindrical face on {face!r}')


def _mapped_xyz(cyl, u0, v0, host_r_mm, x_mm, y_mm, radius_mm):
    from kenforma.export._step.wrap import _uv_of
    from OCC.Core.Geom import Geom_CylindricalSurface

    u, v = _uv_of(x_mm / 1000.0, y_mm / 1000.0, host_r_mm, u0, v0)
    return Geom_CylindricalSurface(cyl.Position(), float(radius_mm)).Value(u, v)


def _distance_to_solid(shape, point) -> float:
    vertex = BRepBuilderAPI_MakeVertex(point).Vertex()
    dist = BRepExtrema_DistShapeShape(vertex, shape)
    dist.Perform()
    return float(dist.Value())


def _outside(shape, point) -> bool:
    clf = BRepClass3d_SolidClassifier(shape, point, 1e-6)
    return clf.State() == TopAbs_OUT


class TestWrapBrep:

    def test_bare_cylinder_has_the_analytic_volume(self):
        shape = _evaluate(_cylinder())
        expected = math.pi * _RADIUS_MM ** 2 * _HEIGHT_MM
        assert _volume(shape) == pytest.approx(expected, rel=1e-4)

    def test_emboss_is_a_closed_valid_solid(self):
        shape = _evaluate(_cylinder(wrap='emboss'))
        assert _is_valid(shape)
        assert _is_closed(shape)

    def test_emboss_adds_about_area_times_depth(self):
        bare = _evaluate(_cylinder())
        raised = _evaluate(_cylinder(wrap='emboss'))
        delta = _volume(raised) - _volume(bare)
        expected = _sector_volume(
            _STAMP_AREA_MM2, _DEPTH_MM, _RADIUS_MM, outward=True)
        assert delta == pytest.approx(expected, rel=1e-3)
        assert delta > 0.0

    def test_a_circumferential_midspan_does_not_sag(self):
        """QA2 A1: the 10 mm stamp on R20 follows the cylinder, not a chord.

        A straight 3-D chord at r_far = 22 mm would sag
        ``22*(1-cos(0.25))`` ≈ 0.68 mm (34% of the 2 mm depth) and
        drop the emboss volume by about 20%. The wrapped edge must
        sit on the offset cylinder at mid-span.
        """
        shape = _evaluate(_cylinder(wrap='emboss'))
        cyl, u0, _u1, v0, _v1 = _host_chart(_cylinder())
        r_far = _RADIUS_MM + _DEPTH_MM
        outer = _mapped_xyz(
            cyl, u0, v0, _RADIUS_MM,
            2.0 + 0.5 * _STAMP_W_MM, 5.0, r_far)
        sag = _distance_to_solid(shape, outer)
        chord_sag = r_far * (1.0 - math.cos(
            (0.5 * _STAMP_W_MM) / _RADIUS_MM))
        assert sag == pytest.approx(0.0, abs=0.02)
        assert sag < 0.05 * chord_sag

    def test_deboss_is_a_closed_valid_solid(self):
        shape = _evaluate(_cylinder(wrap='deboss'))
        assert _is_valid(shape)
        assert _is_closed(shape)

    def test_deboss_removes_about_area_times_depth(self):
        bare = _evaluate(_cylinder())
        cut = _evaluate(_cylinder(wrap='deboss'))
        delta = _volume(bare) - _volume(cut)
        expected = _sector_volume(
            _STAMP_AREA_MM2, _DEPTH_MM, _RADIUS_MM, outward=False)
        assert delta == pytest.approx(expected, rel=1e-3)
        assert delta > 0.0


class TestWrapOccRefusals:

    def test_a_planar_face_is_refused(self):
        with pytest.raises(FeatureBuildError, match='not cylindrical') as exc:
            _evaluate(_cylinder(wrap='emboss', face='Boss.top'))
        assert str(exc.value) == NOT_CYLINDRICAL.format(
            name='Stamp', face='Boss.top')

    def test_a_sketch_larger_than_the_unwrapped_face_is_refused(self):
        part = _cylinder()

        @part.sketch(part.XY_plane, name='huge')
        def huge(sk):
            sk.polyline([
                (0 * mm, 0 * mm),
                (400 * mm, 0 * mm),
                (400 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ])
            return sk

        part.wrap(huge, 'Boss.lateral', depth=2 * mm, name='Stamp')
        with pytest.raises(FeatureBuildError, match='larger') as exc:
            _evaluate(part)
        assert str(exc.value) == SKETCH_LARGER.format(name='Stamp')

    def test_no_occ_is_refused(self, monkeypatch):
        from kenforma.export._step import wrap as wrap_mod

        monkeypatch.setattr(wrap_mod, '_occ_available', lambda: False)
        part = _cylinder(wrap='emboss')
        with pytest.raises(FeatureBuildError, match='pythonocc-core') as exc:
            FeatureEvaluator(part).evaluate()
        assert str(exc.value) == NO_OCC

    def test_an_offset_sketch_is_refused(self):
        part = _cylinder()

        @part.sketch(part.XY_plane, name='shifted')
        def shifted(sk):
            sk.polyline([
                (500 * mm, 5 * mm),
                (510 * mm, 5 * mm),
                (510 * mm, 15 * mm),
                (500 * mm, 15 * mm),
            ])
            return sk

        part.wrap(shifted, 'Boss.lateral', depth=2 * mm, name='Stamp')
        with pytest.raises(FeatureBuildError, match='larger') as exc:
            _evaluate(part)
        assert str(exc.value) == SKETCH_LARGER.format(name='Stamp')

    def test_a_cap_that_misses_expected_area_is_refused(self, monkeypatch):
        from kenforma.export._step import wrap as wrap_mod

        monkeypatch.setattr(wrap_mod, '_face_area_mm2', lambda _face: 0.0)
        with pytest.raises(FeatureBuildError, match='area') as exc:
            _evaluate(_cylinder(wrap='emboss'))
        assert str(exc.value) == CAP_AREA_MISMATCH.format(name='Stamp')


class TestWrapRingCutsTheHole:

    def test_a_ring_embosses_as_a_ring(self):
        outer_r, inner_r, depth = 8.0, 4.0, 2.0
        ring_area = math.pi * (outer_r ** 2 - inner_r ** 2)
        disk_area = math.pi * outer_r ** 2
        expected = _sector_volume(ring_area, depth, _RADIUS_MM)
        filled = _sector_volume(disk_area, depth, _RADIUS_MM)

        part = _cylinder()

        @part.sketch(part.XY_plane, name='ring')
        def ring(sk):
            sk.circle(sk.point(20 * mm, 20 * mm), outer_r * mm)
            sk.circle(sk.point(20 * mm, 20 * mm), inner_r * mm)
            return sk

        part.wrap(ring, 'Boss.lateral', mode='emboss',
                  depth=depth * mm, name='Ring')
        bare = _evaluate(_cylinder())
        raised = _evaluate(part)
        assert _is_valid(raised)
        assert _is_closed(raised)
        delta = _volume(raised) - _volume(bare)
        assert delta == pytest.approx(expected, rel=0.01)
        assert abs(delta - filled) > 0.25 * filled

        cyl, u0, _u1, v0, _v1 = _host_chart(_cylinder())
        hole = _mapped_xyz(
            cyl, u0, v0, _RADIUS_MM, 20.0, 20.0, _RADIUS_MM + depth / 2.0)
        assert _outside(raised, hole)
        ring_pt = _mapped_xyz(
            cyl, u0, v0, _RADIUS_MM, 20.0 + 6.0, 20.0,
            _RADIUS_MM + depth / 2.0)
        assert not _outside(raised, ring_pt)


class TestWrapArcsStayArcs:

    def test_an_arc_midpoint_lies_on_the_wrapped_surface(self):
        depth = 2.0
        cx, cy, radius = 26.0, 12.0, 4.0
        mid_x, mid_y = cx + radius, cy

        part = _cylinder()

        @part.sketch(part.XY_plane, name='slot')
        def slot(sk):
            sk.arc(sk.point(14 * mm, 12 * mm), 4 * mm,
                   270 * degree, -180 * degree)
            sk.line(sk.point(14 * mm, 16 * mm), sk.point(26 * mm, 16 * mm))
            sk.arc(sk.point(26 * mm, 12 * mm), 4 * mm,
                   90 * degree, -180 * degree)
            sk.line(sk.point(26 * mm, 8 * mm), sk.point(14 * mm, 8 * mm))
            return sk

        part.wrap(slot, 'Boss.lateral', mode='emboss',
                  depth=depth * mm, name='Slot')
        shape = _evaluate(part)
        assert _is_valid(shape)
        cyl, u0, _u1, v0, _v1 = _host_chart(_cylinder())
        expected = _mapped_xyz(
            cyl, u0, v0, _RADIUS_MM, mid_x, mid_y, _RADIUS_MM + depth)
        assert _distance_to_solid(shape, expected) == pytest.approx(
            0.0, abs=0.05)


class TestWrapLinesFollowTheCylinder:

    def test_a_wide_stamp_is_not_buried(self):
        width, height, depth = 60.0, 8.0, 2.0
        x0, y0 = 10.0, 5.0
        area = width * height
        expected = _sector_volume(area, depth, _RADIUS_MM)

        part = _cylinder()

        @part.sketch(part.XY_plane, name='wide')
        def wide(sk):
            sk.polyline([
                (x0 * mm, y0 * mm),
                ((x0 + width) * mm, y0 * mm),
                ((x0 + width) * mm, (y0 + height) * mm),
                (x0 * mm, (y0 + height) * mm),
            ])
            return sk

        part.wrap(wide, 'Boss.lateral', mode='emboss',
                  depth=depth * mm, name='Wide')
        bare = _evaluate(_cylinder())
        raised = _evaluate(part)
        assert _is_valid(raised)
        delta = _volume(raised) - _volume(bare)
        assert delta == pytest.approx(expected, rel=1e-3)
        assert delta > 0.0

        cyl, u0, _u1, v0, _v1 = _host_chart(_cylinder())
        mid_x = x0 + 0.5 * width
        mid_y = y0 + 0.5 * height
        outer = _mapped_xyz(
            cyl, u0, v0, _RADIUS_MM, mid_x, y0, _RADIUS_MM + depth)
        assert _distance_to_solid(raised, outer) == pytest.approx(
            0.0, abs=0.05)
        buried = _mapped_xyz(
            cyl, u0, v0, _RADIUS_MM, mid_x, mid_y, _RADIUS_MM + depth / 2.0)
        assert not _outside(raised, buried)
