"""
tests/test_mirror_tilted_plane.py
=================================
A mirror about a tilted datum keeps the datum's normal.

Andrew's report (2026-12-01 05:33 CT, item 2b): a mirror across a
45 degree datum plane was stored as an XY offset of 14.14 mm, so the
copy landed reflected through z = 14.14 instead of through the datum.
``_store_datum`` keeps ``SketchPlane('XY')`` as a dummy enum for any
frame that is not principal, with ``offset = origin . normal``
(here 20 mm * cos 45 = 14.142 mm). ``Part.mirror`` read only that
enum and offset; the frame (the authority) was dropped.

The fixture: a 40 x 40 x 5 mm plate, a 10 x 10 x 10 mm boss at
x 25..35, y 2..12, and a datum through the vertical axis at x = 20,
at 45 degrees (the plane x - y = 20). The true copy is the box
x 22..32, y 5..15, z 5..15; it overlaps the boss by 7 x 7 x 10, so
the solid is 8000 + 1000 + 1000 - 490 = 9510 mm^3. Through the old
XY offset the copy sat at z 13.28..23.28: 9828.43 mm^3.

A plane taken from a face whose outward normal points down an axis
(``Boss.side_3``, normal -X at x = 25) had the same loss: the stored
offset was -25 mm, so the copy went to x -85..-75.
"""

from __future__ import annotations

import math

import pytest

from kenforma.geometry._propagation import (
    mirror_plane_frame,
    mirror_plane_spec,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

U = UnitSystem(length=mm, angle=degree)
PRINCIPAL_KEYS = {'feature', 'plane', 'plane_kind', 'plane_offset_si'}
FRAME_KEYS = {'plane_origin_si', 'plane_normal'}
ROOT_HALF = math.sqrt(0.5)


def plate():
    part = Part(units=U, name='tilted_mirror', material=Material.aluminum())

    @part.sketch(part.XY_plane, name='base_sk')
    def base_sk(sk):
        sk.polyline([(0 * mm, 0 * mm), (40 * mm, 0 * mm),
                     (40 * mm, 40 * mm), (0 * mm, 40 * mm)])
        return sk

    part.extrude(base_sk, depth=5 * mm, name='Base')
    top = part.offset_plane(part.XY_plane, offset=5 * mm)

    @part.sketch(top, name='boss_sk')
    def boss_sk(sk):
        sk.polyline([(25 * mm, 2 * mm), (35 * mm, 2 * mm),
                     (35 * mm, 12 * mm), (25 * mm, 12 * mm)])
        return sk

    boss = part.extrude(boss_sk, depth=10 * mm, name='Boss')
    return part, boss


def datum_45(part, angle=45):
    axis = part.reference_axis(
        points=((20 * mm, 0 * mm, 0 * mm), (20 * mm, 0 * mm, 10 * mm)),
        name='Axis_1')
    return part.plane_through_axis(axis, angle * degree, name='Datum_1')


def mirrored(plane_of):
    part, boss = plate()
    plane = plane_of(part)
    part.mirror(boss, plane=plane, name='Mir')
    return part, plane, part._feature_index['Mir'].params


# ── What Part.mirror stores ─────────────────────────────────────────────────


class TestTheStoredPlane:

    def test_the_datum_is_the_one_andrew_saw(self):
        """The input to the bug, pinned so the fixture cannot drift:
        a tilted datum carries the XY dummy enum and 14.142 mm."""
        part, _boss = plate()
        plane = datum_45(part)
        assert plane.plane.value == 'XY'
        assert plane.offset * 1000.0 == pytest.approx(10 * math.sqrt(2),
                                                      abs=1e-9)

    def test_the_normal_round_trips(self):
        _part, plane, params = mirrored(datum_45)
        assert params['plane_normal'] == tuple(plane.frame.normal)
        assert params['plane_normal'] == pytest.approx(
            (ROOT_HALF, -ROOT_HALF, 0.0), abs=1e-12)
        assert params['plane_origin_si'] == pytest.approx(
            (0.02, 0.0, 0.0), abs=1e-12)

    def test_the_frame_comes_back_out(self):
        _part, plane, params = mirrored(datum_45)
        origin, normal = mirror_plane_frame(params)
        assert origin == pytest.approx(plane.frame.origin, abs=1e-12)
        assert normal == pytest.approx(plane.frame.normal, abs=1e-12)

    def test_an_offset_of_the_datum_keeps_the_tilt(self):
        _part, plane, params = mirrored(
            lambda p: p.offset_plane(datum_45(p), offset=2 * mm))
        origin, normal = mirror_plane_frame(params)
        assert normal == pytest.approx((ROOT_HALF, -ROOT_HALF, 0.0),
                                       abs=1e-12)
        # 2 mm along the normal from (20, 0, 0) mm.
        assert origin == pytest.approx(
            (0.02 + 0.002 * ROOT_HALF, -0.002 * ROOT_HALF, 0.0), abs=1e-12)

    @pytest.mark.parametrize('plane_of', [
        lambda p: p.XY_plane,
        lambda p: p.YZ_plane,
        lambda p: p.XZ_plane,
        lambda p: p.offset_plane(p.YZ_plane, offset=5 * mm),
    ], ids=['XY', 'YZ', 'XZ', 'YZ+5'])
    def test_a_principal_plane_stores_no_frame(self, plane_of):
        """Principal mirrors keep the exact params they had, so their
        geometry hash and every reader of them are untouched."""
        _part, _plane, params = mirrored(plane_of)
        assert set(params) == PRINCIPAL_KEYS


# ── Reading the plane back ──────────────────────────────────────────────────


class TestReadingThePlane:

    def test_a_tilted_frame_is_not_a_principal_plane(self):
        _part, _plane, params = mirrored(datum_45)
        with pytest.raises(ValueError, match='tilted'):
            mirror_plane_spec(params)

    def test_a_face_whose_normal_points_down_x_is_the_face(self):
        part, boss = plate()
        plane = part.plane_from_face('Boss.side_3')
        assert plane.frame.normal == pytest.approx((-1.0, 0.0, 0.0))
        assert plane.offset == pytest.approx(-0.025)   # the stored loss
        part.mirror(boss, plane=plane, name='Mir')
        params = part._feature_index['Mir'].params
        kind, offset = mirror_plane_spec(params)
        assert kind == 'YZ'
        assert offset == pytest.approx(0.025, abs=1e-12)

    def test_legacy_principal_params_give_a_principal_frame(self):
        assert mirror_plane_frame(
            {'plane_kind': 'YZ', 'plane_offset_si': 0.01}) == (
                (0.01, 0.0, 0.0), (1.0, 0.0, 0.0))
        assert mirror_plane_frame({'plane': 'XY_plane'}) == (
            (0.0, 0.0, 0.0), (0.0, 0.0, 1.0))

    def test_a_stored_normal_is_made_unit(self):
        origin, normal = mirror_plane_frame({
            'plane_kind': 'XY', 'plane_offset_si': 0.0,
            'plane_origin_si': (0.0, 0.0, 0.0),
            'plane_normal': (2.0, -2.0, 0.0)})
        assert normal == pytest.approx((ROOT_HALF, -ROOT_HALF, 0.0))

    def test_a_zero_normal_is_refused(self):
        with pytest.raises(ValueError):
            mirror_plane_frame({
                'plane_kind': 'XY', 'plane_origin_si': (0.0, 0.0, 0.0),
                'plane_normal': (0.0, 0.0, 0.0)})

    def test_a_face_used_as_a_plane_is_still_refused(self):
        with pytest.raises(ValueError):
            mirror_plane_frame({'plane': "FeatureNode('Boss.top')"})


# ── The viewport draws the copy where the B-rep puts it ─────────────────────


def _eval_query(query: str, point):
    """Evaluate the emitted GLSL vector expression in numpy."""
    np = pytest.importorskip('numpy')
    env = {'vec3': lambda *a: np.array(a, dtype=float), 'dot': np.dot,
           'p': np.array(point, dtype=float)}
    return eval(query, {'__builtins__': {}}, env)   # noqa: S307


class TestTheViewport:

    def _shader(self, part):
        from kenforma.ui.gl.compiler import GlslSdfCompiler

        return GlslSdfCompiler().compile(part)

    def test_the_tilted_copy_is_emitted(self):
        part, _plane, _params = mirrored(datum_45)
        plain, _boss = plate()
        assert 'dot(p, vec3(0.707106781, -0.707106781, 0.000000000))' in (
            self._shader(part))
        assert 'dot(p, vec3(' not in self._shader(plain)

    def test_the_query_maps_the_true_copy_onto_the_seed(self):
        """The boss centre (30, 7, 10) mm reflects to (27, 10, 10) mm.
        Seen from there, the reflected query is the seed's own centre."""
        from kenforma.ui.gl.compiler import _tilted_mirror_query

        plane = ((0.02, 0.0, 0.0), (ROOT_HALF, -ROOT_HALF, 0.0))
        query = _tilted_mirror_query(plane, (0.030, 0.007, 0.010))
        assert _eval_query(query, (0.027, 0.010, 0.010)) == pytest.approx(
            (0.0, 0.0, 0.0), abs=1e-9)
        assert _eval_query(query, (0.030, 0.007, 0.010)) == pytest.approx(
            (-0.003, 0.003, 0.0), abs=1e-9)

    def test_reflected_points_cross_the_plane(self):
        from kenforma.ui.gl.compiler import _reflect_through

        plane = ((0.02, 0.0, 0.0), (ROOT_HALF, -ROOT_HALF, 0.0))
        assert _reflect_through(plane, (0.030, 0.007, 0.010)) == (
            pytest.approx((0.027, 0.010, 0.010), abs=1e-12))
        assert _reflect_through(plane, (0.020, 0.0, 0.5)) == (
            pytest.approx((0.020, 0.0, 0.5), abs=1e-12))


# ── Against the solid OpenCASCADE builds ────────────────────────────────────


@pytest.mark.occ
class TestTheSolid:

    def _solid(self, part):
        pytest.importorskip('OCC.Core', reason='needs the OCC evaluator')
        from kenforma.export.step import FeatureEvaluator

        return FeatureEvaluator(part).evaluate()[1][0]

    @staticmethod
    def _volume(shape):
        from OCC.Core.BRepGProp import brepgprop
        from OCC.Core.GProp import GProp_GProps

        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        return props.Mass()

    @staticmethod
    def _bounds(shape):
        from OCC.Core.Bnd import Bnd_Box
        from OCC.Core.BRepBndLib import brepbndlib

        box = Bnd_Box()
        brepbndlib.Add(shape, box)
        return box.Get()

    def _inside(self, solid, corner, size):
        from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
        from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
        from OCC.Core.gp import gp_Pnt

        probe = BRepPrimAPI_MakeBox(gp_Pnt(*corner), *size).Shape()
        return self._volume(BRepAlgoAPI_Common(solid, probe).Shape())

    def test_the_45_degree_mirror_is_9510(self):
        solid = self._solid(mirrored(datum_45)[0])
        assert self._volume(solid) == pytest.approx(9510.0, abs=1e-3)
        assert self._bounds(solid)[5] == pytest.approx(15.0, abs=1e-3)

    def test_the_copy_is_the_reflected_box(self):
        solid = self._solid(mirrored(datum_45)[0])
        assert self._inside(solid, (22, 5, 5), (10, 10, 10)) == (
            pytest.approx(1000.0, abs=1e-3))
        # Nothing above the boss: the old copy sat at z 13.28..23.28.
        assert self._inside(solid, (0, 0, 15.5), (40, 40, 10)) == (
            pytest.approx(0.0, abs=1e-6))

    def test_an_offset_of_the_datum_by_zero_builds_the_same(self):
        solid = self._solid(mirrored(
            lambda p: p.offset_plane(datum_45(p), offset=0 * mm))[0])
        assert self._volume(solid) == pytest.approx(9510.0, abs=1e-3)

    def test_the_face_plane_copy_stays_on_the_plate(self):
        part, boss = plate()
        part.mirror(boss, plane=part.plane_from_face('Boss.side_3'),
                    name='Mir')
        solid = self._solid(part)
        assert self._bounds(solid)[0] == pytest.approx(0.0, abs=1e-3)
        assert self._inside(solid, (15, 2, 5), (10, 10, 10)) == (
            pytest.approx(1000.0, abs=1e-3))
        assert self._volume(solid) == pytest.approx(10000.0, abs=1e-3)

    def test_a_principal_mirror_is_unchanged(self):
        """YZ through x = 20: the copy is x 5..15, free of the boss."""
        solid = self._solid(mirrored(
            lambda p: p.offset_plane(p.YZ_plane, offset=20 * mm))[0])
        assert self._volume(solid) == pytest.approx(10000.0, abs=1e-3)
        assert self._inside(solid, (5, 2, 5), (10, 10, 10)) == (
            pytest.approx(1000.0, abs=1e-3))
