"""OCC pins for two-sided ``Part.extrude(depth_1=, depth_2=)``.

The prism is ``[−d2, +d1]`` along the signed sketch normal, not a
one-sided ``[0, d1+d2]``. Volume sees the summed thickness; bbox and
cap faces see the split. The viewport field must sit inside that OCC
box, and a front-view render must show both throws.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for two-sided extrude')

from kenforma.drawing.binding import assign_matches, expected_attrs
from kenforma.drawing.binding.occ_attrs import (
    occ_face_attrs, seam_split_groups,
)
from kenforma.drawing import Drawing, OrthographicView, Sheet
from kenforma.drawing.backend import get_backend
from kenforma.export.step import FeatureEvaluator
from kenforma.gpu.glsl_eval import compile_part_field
from kenforma.part import Material, Part
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.units import UnitSystem, degree, mm


_ABS_MM = 0.02
_FIELD_TOL_M = 5e-4


def _part(name):
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
    )


def _square(part, plane, name, half_mm=10.0):
    h = half_mm * mm

    @part.sketch(plane, name=f'{name}_sk')
    def profile(sk):
        sk.polyline(
            [(-h, -h), (h, -h), (h, h), (-h, h)],
            name='outline',
        )
        return sk

    return profile


def _circle(part, plane, name, radius_mm=4.0, at=(0.0, 0.0)):
    cx, cy = at

    @part.sketch(plane, name=f'{name}_sk')
    def profile(sk):
        sk.circle(
            sk.point(cx * mm, cy * mm, name='c'),
            radius_mm * mm,
            name='disc',
        )
        return sk

    return profile


def _evaluate(part):
    evaluator = FeatureEvaluator(part)
    _compound, shapes = evaluator.evaluate(use_cache=False)
    assert shapes, f'{part.name} built no solid'
    return evaluator, shapes[0]


def _seed(evaluator, name):
    found = evaluator._lookup_seed(name)
    assert found is not None, name
    shape, _additive = found
    return shape


def _bbox(shape):
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    return box.Get()


def _volume(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _centroid(shape):
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    centre = props.CentreOfMass()
    return (centre.X(), centre.Y(), centre.Z())


def _bind(part, shape):
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    faces = []
    explorer = TopExp_Explorer(shape, TopAbs_FACE)
    while explorer.More():
        faces.append(topods.Face(explorer.Current()))
        explorer.Next()
    with_attrs = [(face, occ_face_attrs(face)) for face in faces]
    named = list(part._face_registry.active_faces())
    assignments = assign_matches(
        [(face, expected_attrs(face, part)) for face in named],
        with_attrs,
        groups=seam_split_groups(faces),
    )
    by_id = {id(face): attrs for face, attrs in with_attrs}
    return {
        face.identifier: by_id[id(occ)]
        for face, occ in assignments.items()
    }


def _assert_box(shape, *, x, y, z, centre, volume):
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shape)
    assert (xmin, xmax) == pytest.approx(x, abs=_ABS_MM)
    assert (ymin, ymax) == pytest.approx(y, abs=_ABS_MM)
    assert (zmin, zmax) == pytest.approx(z, abs=_ABS_MM)
    assert _centroid(shape) == pytest.approx(centre, abs=_ABS_MM)
    assert _volume(shape) == pytest.approx(volume, abs=1.0)


def _cap_z(bound, name):
    z0, z1 = bound[name]['bbox'][2], bound[name]['bbox'][5]
    assert z0 == pytest.approx(z1, abs=_ABS_MM)
    return z0


def _field_covers_occ_bbox(part, shape):
    """Viewport interior samples sit inside the OCC bbox; extents cover it."""
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shape)
    lo = np.array([xmin, ymin, zmin]) * 1e-3
    hi = np.array([xmax, ymax, zmax]) * 1e-3
    field = compile_part_field(part)
    pad = 0.002
    axes = [
        np.linspace(lo[0] - pad, hi[0] + pad, 15),
        np.linspace(lo[1] - pad, hi[1] + pad, 15),
        np.linspace(lo[2] - pad, hi[2] + pad, 15),
    ]
    pts = np.stack(np.meshgrid(*axes, indexing='ij'), axis=-1).reshape(-1, 3)
    inside = pts[field(pts) < 0.0]
    assert inside.size, 'viewport field has no interior around the OCC solid'
    assert inside[:, 0].min() >= lo[0] - _FIELD_TOL_M
    assert inside[:, 0].max() <= hi[0] + _FIELD_TOL_M
    assert inside[:, 1].min() >= lo[1] - _FIELD_TOL_M
    assert inside[:, 1].max() <= hi[1] + _FIELD_TOL_M
    assert inside[:, 2].min() >= lo[2] - _FIELD_TOL_M
    assert inside[:, 2].max() <= hi[2] + _FIELD_TOL_M
    ex = GlslSdfCompiler()._part_local_extents(part)
    assert ex[0] <= lo[0] + _FIELD_TOL_M
    assert ex[1] >= hi[0] - _FIELD_TOL_M
    assert ex[2] <= lo[1] + _FIELD_TOL_M
    assert ex[3] >= hi[1] - _FIELD_TOL_M
    assert ex[4] <= lo[2] + _FIELD_TOL_M
    assert ex[5] >= hi[2] - _FIELD_TOL_M


class TestTwoSidedBox:
    """20 mm square, d1=10 mm, d2=5 mm, along +Z."""

    def test_volume_bbox_and_faces(self):
        part = _part('box')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-5, 10),
            centre=(0.0, 0.0, 2.5),
            volume=20.0 * 20.0 * 15.0,
        )
        bound = _bind(part, solid)
        assert set(bound) >= {
            'Pad.top', 'Pad.bottom',
            'Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3',
        }
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(-5.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(10.0, abs=_ABS_MM)
        _field_covers_occ_bbox(part, solid)

    def test_zero_depth_2_is_one_sided_plus(self):
        part = _part('box_d2_zero')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=0 * mm, name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(0, 10),
            centre=(0.0, 0.0, 5.0),
            volume=20.0 * 20.0 * 10.0,
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(0.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(10.0, abs=_ABS_MM)

    def test_zero_depth_1_is_the_back_throw(self):
        part = _part('box_d1_zero')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=0 * mm, depth_2=5 * mm, name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-5, 0),
            centre=(0.0, 0.0, -2.5),
            volume=20.0 * 20.0 * 5.0,
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(-5.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(0.0, abs=_ABS_MM)

    def test_minus_z_flips_the_throws(self):
        part = _part('box_rev')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, direction='-Z', name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-10, 5),
            centre=(0.0, 0.0, -2.5),
            volume=20.0 * 20.0 * 15.0,
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(5.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(-10.0, abs=_ABS_MM)


class TestTwoSidedCylinder:
    def test_volume_bbox_and_lateral(self):
        part = _part('cyl')
        part.extrude(
            _circle(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-4, 4), y=(-4, 4), z=(-5, 10),
            centre=(0.0, 0.0, 2.5),
            volume=math.pi * 16.0 * 15.0,
        )
        bound = _bind(part, solid)
        assert 'Pad.lateral' in bound
        assert bound['Pad.lateral']['kind'] == 'cylinder'
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(-5.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(10.0, abs=_ABS_MM)
        _field_covers_occ_bbox(part, solid)


class TestPlacedTwoSided:
    def test_tilted_datum_volume_and_field(self):
        """30° through-Z datum, direction='-Y', d1=10 mm, d2=5 mm.

        Frame: ax_x = (cos 30, sin 30, 0), ax_y = Z, n = (sin 30, −cos 30, 0).
        −Y · n > 0.5 so the prism travels +n. Caps at w = −5 mm and +10 mm.
        """
        part = _part('tilted')
        plane = part.plane_through_axis(part.axis.Z, 30 * degree, name='Tilt')
        part.extrude(
            _square(part, plane, 'pad', half_mm=5.0),
            depth_1=10 * mm, depth_2=5 * mm, direction='-Y', name='Pad',
        )
        evaluator, solid = _evaluate(part)
        c30, s30 = math.cos(math.radians(30)), math.sin(math.radians(30))
        # u ∈ [−5, 5], w ∈ [−5, 10], v ∈ [−5, 5]
        xs, ys, zs = [], [], []
        for u in (-5.0, 5.0):
            for w in (-5.0, 10.0):
                xs.append(u * c30 + w * s30)
                ys.append(u * s30 + w * (-c30))
            zs.extend((-5.0, 5.0))
        centre_w = 2.5
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(min(xs), max(xs)), y=(min(ys), max(ys)), z=(-5.0, 5.0),
            centre=(centre_w * s30, centre_w * (-c30), 0.0),
            volume=10.0 * 10.0 * 15.0,
        )
        bound = _bind(part, solid)
        assert 'Pad.top' in bound
        assert 'Pad.bottom' in bound
        normal = np.array((s30, -c30, 0.0))
        top_pt = np.array(bound['Pad.top']['point'])
        bot_pt = np.array(bound['Pad.bottom']['point'])
        assert float(top_pt @ normal) == pytest.approx(10.0, abs=_ABS_MM)
        assert float(bot_pt @ normal) == pytest.approx(-5.0, abs=_ABS_MM)
        _field_covers_occ_bbox(part, solid)


class TestTwoSidedRender:
    """Front view of the asymmetric box. Thickness on the sheet is 15 mm."""

    def test_front_view_svg_shows_both_throws(self, tmp_path):
        part = _part('render')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        view = OrthographicView(part=part, projection='front', pos=(100.0, 100.0))
        data = view.hidden_line_data()
        assert data.bbox is not None
        xmin, ymin, xmax, ymax = data.bbox
        # Front looks along −Y: X across, Z up. Caps are edge-on;
        # HLR keys polylines by NamedFace, not by identifier string.
        # The sheet bbox is the two throws: x ±10 mm, z ∈ [−5, +10].
        assert (xmin, ymin, xmax, ymax) == pytest.approx(
            (-10.0, -5.0, 10.0, 10.0), abs=0.5)
        bound = {
            getattr(face, 'identifier', str(face))
            for face in data.face_to_occ_face
        }
        assert 'Pad.top' in bound
        assert 'Pad.bottom' in bound

        drawing = Drawing(sheet=Sheet.A(scale='1:1'))
        drawing.views.append(view)
        out = tmp_path / 'two_sided.svg'
        get_backend('svg').render(drawing, out)
        svg = out.read_text(encoding='utf-8')
        assert '<svg' in svg
        assert '<path' in svg or '<line' in svg


class TestTwoSidedHostCutFloor:
    """KR-A: cut z=0 depth 15 −Z into a (10, 5) pad is a blind floor at z=0."""

    def test_hole_bottom_binds_at_the_sketch_plane(self):
        part = _part('host_cut')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        part.cut_extrude(
            _circle(part, part.XY_plane, 'hole', radius_mm=3.0),
            depth=15 * mm, direction='-Z', name='Hole',
        )
        predicted = expected_attrs(part.named_face('Hole.bottom'), part)
        assert predicted['kind'] == 'plane'
        assert predicted['point'][2] == pytest.approx(0.0, abs=_ABS_MM)
        side = expected_attrs(part.named_face('Pad.side_0'), part)
        assert side['point'][2] == pytest.approx(2.5, abs=_ABS_MM)
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        assert 'Hole.bottom' in bound
        assert bound['Hole.bottom']['kind'] == 'plane'
        z0, z1 = bound['Hole.bottom']['bbox'][2], bound['Hole.bottom']['bbox'][5]
        assert z0 == pytest.approx(0.0, abs=_ABS_MM)
        assert z1 == pytest.approx(0.0, abs=_ABS_MM)

    def test_blind_from_the_top_face_is_not_offset_twice(self):
        """KR-A: cut on Pad.top (z=10) −Z depth 8 → OCC floor z=2, not 12."""
        part = _part('host_cut_top')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        part.cut_extrude(
            _circle(part, part.plane_from_face('Pad.top'), 'hole',
                    radius_mm=3.0),
            depth=8 * mm, direction='-Z', name='Hole',
        )
        predicted = expected_attrs(part.named_face('Hole.bottom'), part)
        assert predicted['kind'] == 'plane'
        assert predicted['point'][2] == pytest.approx(2.0, abs=_ABS_MM)
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        assert 'Hole.bottom' in bound
        z0, z1 = bound['Hole.bottom']['bbox'][2], bound['Hole.bottom']['bbox'][5]
        assert z0 == pytest.approx(2.0, abs=_ABS_MM)
        assert z1 == pytest.approx(2.0, abs=_ABS_MM)

    def test_shallower_blind_from_the_top_face(self):
        part = _part('host_cut_top_3')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        part.cut_extrude(
            _circle(part, part.plane_from_face('Pad.top'), 'hole',
                    radius_mm=3.0),
            depth=3 * mm, direction='-Z', name='Hole',
        )
        predicted = expected_attrs(part.named_face('Hole.bottom'), part)
        assert predicted['kind'] == 'plane'
        assert predicted['point'][2] == pytest.approx(7.0, abs=_ABS_MM)
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        z0, z1 = bound['Hole.bottom']['bbox'][2], bound['Hole.bottom']['bbox'][5]
        assert z0 == pytest.approx(7.0, abs=_ABS_MM)
        assert z1 == pytest.approx(7.0, abs=_ABS_MM)

    def test_blind_from_an_offset_below_the_sketch_plus_z(self):
        """KR-A ±offset: z=−5 +Z depth 8 into a (10, 5) pad → OCC floor z=3.

        ``offset_plane(XY, −5 mm)`` is the −offset pin. ``Pad.bottom``
        via ``plane_from_face`` is the same Z but a flipped normal, and
        that frame is a different span mix than this fold's double-offset
        defect.
        """
        part = _part('host_cut_bot')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth_1=10 * mm, depth_2=5 * mm, name='Pad',
        )
        part.cut_extrude(
            _circle(part, part.offset_plane(part.XY_plane, -5 * mm), 'hole',
                    radius_mm=3.0),
            depth=8 * mm, direction='+Z', name='Hole',
        )
        predicted = expected_attrs(part.named_face('Hole.bottom'), part)
        assert predicted['kind'] == 'plane'
        assert predicted['point'][2] == pytest.approx(3.0, abs=_ABS_MM)
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        z0, z1 = bound['Hole.bottom']['bbox'][2], bound['Hole.bottom']['bbox'][5]
        assert z0 == pytest.approx(3.0, abs=_ABS_MM)
        assert z1 == pytest.approx(3.0, abs=_ABS_MM)
