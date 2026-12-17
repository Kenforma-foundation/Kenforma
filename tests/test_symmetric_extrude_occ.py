"""OCC pins for ``symmetric=True`` on ``FeatureEvaluator._extrude``.

The prism is centred on the sketch plane: ``±depth/2`` along the
extrusion axis, not ``[0, depth]``. Volume cannot see a half-depth
shift of a pad that stays the same size, so each case pins the
bounding box and the centroid. A one-directional control must stay
where it was. Caps and side faces have to bind after the face is
translated back by half the depth.
"""

from __future__ import annotations

from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip(
    'OCC.Core', reason='pythonocc-core required for symmetric extrude')

from kenforma.drawing.binding import assign_matches, expected_attrs
from kenforma.drawing.binding.occ_attrs import (
    occ_face_attrs, seam_split_groups,
)
from kenforma.export.step import FeatureBuildError, FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


_ABS_MM = 0.02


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


def _assert_box(shape, *, x, y, z, centre):
    xmin, ymin, zmin, xmax, ymax, zmax = _bbox(shape)
    assert (xmin, xmax) == pytest.approx(x, abs=_ABS_MM)
    assert (ymin, ymax) == pytest.approx(y, abs=_ABS_MM)
    assert (zmin, zmax) == pytest.approx(z, abs=_ABS_MM)
    assert _centroid(shape) == pytest.approx(centre, abs=_ABS_MM)


def _cap_z(bound, name):
    z0, z1 = bound[name]['bbox'][2], bound[name]['bbox'][5]
    assert z0 == pytest.approx(z1, abs=_ABS_MM)
    return z0


class TestSymmetricPad:
    """A 20 mm square pad, 20 mm deep, centred on the profile."""

    def test_bbox_and_centroid_span_both_sides(self):
        part = _part('pad')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, symmetric=True, name='Pad',
        )
        _evaluator, _solid = _evaluate(part)
        _assert_box(
            _seed(_evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-10, 10),
            centre=(0.0, 0.0, 0.0),
        )

    def test_reversed_direction_uses_the_same_span(self):
        """``-Z`` flips which cap is the far end. The box does not."""
        part = _part('pad_rev')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, direction='-Z', symmetric=True, name='Pad',
        )
        _evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(_evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-10, 10),
            centre=(0.0, 0.0, 0.0),
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(10.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(-10.0, abs=_ABS_MM)

    def test_offset_plane_is_the_midplane(self):
        part = _part('pad_off')
        plane = part.offset_plane(part.XY_plane, offset=25 * mm)
        part.extrude(
            _square(part, plane, 'pad'),
            depth=10 * mm, symmetric=True, name='Pad',
        )
        evaluator, _solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(20, 30),
            centre=(0.0, 0.0, 25.0),
        )

    def test_perpendicular_direction_centres_on_the_normal(self):
        """Off-axis extrude is still the plane-normal fallback.

        The warning is the same one a one-directional extrude emits.
        Symmetric follows that axis instead of ignoring the flag.
        """
        part = _part('pad_offaxis')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, direction='+X', symmetric=True, name='Pad',
        )
        evaluator, _solid = _evaluate(part)
        assert any('non-axial' in warning for warning in evaluator._warnings)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-10, 10),
            centre=(0.0, 0.0, 0.0),
        )

    def test_caps_and_sides_bind_after_the_shift(self):
        part = _part('pad_names')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, symmetric=True, name='Pad',
        )
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        assert set(bound) >= {
            'Pad.top', 'Pad.bottom',
            'Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3',
        }
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(-10.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(10.0, abs=_ABS_MM)

    def test_a_circular_lateral_binds(self):
        part = _part('pad_round')
        part.extrude(
            _circle(part, part.XY_plane, 'pad'),
            depth=20 * mm, symmetric=True, name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-4, 4), y=(-4, 4), z=(-10, 10),
            centre=(0.0, 0.0, 0.0),
        )
        bound = _bind(part, solid)
        assert 'Pad.lateral' in bound
        assert bound['Pad.lateral']['kind'] == 'cylinder'
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(-10.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(10.0, abs=_ABS_MM)

    def test_a_line_chain_still_binds_its_sides(self):
        """The kernel's line-chain predictor, not the polyline one."""
        part = _part('pad_lines')
        h = 10 * mm

        @part.sketch(part.XY_plane, name='pad_sk')
        def profile(sk):
            a = sk.point(-h, -h, name='a')
            b = sk.point(h, -h, name='b')
            c = sk.point(h, h, name='c')
            d = sk.point(-h, h, name='d')
            sk.line(a, b, name='ab')
            sk.line(b, c, name='bc')
            sk.line(c, d, name='cd')
            sk.line(d, a, name='da')
            return sk

        part.extrude(profile, depth=20 * mm, symmetric=True, name='Pad')
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        assert set(bound) >= {
            'Pad.top', 'Pad.bottom',
            'Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3',
        }

    def test_a_chamfered_top_keeps_the_side_point_inside_the_face(self):
        """Station +depth/2 is the top edge. A chamfer of that edge
        pulls the side face's box inward, and a point parked on the
        edge falls off it. The sketch-plane sample stays on the face."""
        from kenforma.geometry._propagation import resolve_extrude_side_plane

        part = _part('pad_chamfer')
        h = 10 * mm

        @part.sketch(part.XY_plane, name='pad_sk')
        def profile(sk):
            a = sk.point(-h, -h, name='a')
            b = sk.point(h, -h, name='b')
            c = sk.point(h, h, name='c')
            d = sk.point(-h, h, name='d')
            sk.line(a, b, name='ab')
            sk.line(b, c, name='bc')
            sk.line(c, d, name='cd')
            sk.line(d, a, name='da')
            return sk

        pad = part.extrude(profile, depth=20 * mm, symmetric=True, name='Pad')
        part.chamfer(part.named_face('Pad.top'), distance=2 * mm,
                     name='TopChamfer')
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        for name in ('Pad.side_0', 'Pad.side_1', 'Pad.side_2', 'Pad.side_3'):
            assert name in bound, name
        point = resolve_extrude_side_plane(pad, part, 0)['point']
        assert point[2] == pytest.approx(0.0, abs=_ABS_MM)
        zmin = bound['Pad.side_0']['bbox'][2]
        zmax = bound['Pad.side_0']['bbox'][5]
        assert zmax < 9.0
        assert zmin < point[2] < zmax


class TestOneSidedControl:
    """The flag left unset must keep the old one-directional prism."""

    def test_positive_pad_stays_on_the_positive_side(self):
        part = _part('control')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(0, 20),
            centre=(0.0, 0.0, 10.0),
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(0.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(20.0, abs=_ABS_MM)

    def test_reversed_pad_stays_on_the_negative_side(self):
        part = _part('control_rev')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, direction='-Z', name='Pad',
        )
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Pad'),
            x=(-10, 10), y=(-10, 10), z=(-20, 0),
            centre=(0.0, 0.0, -10.0),
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Pad.bottom') == pytest.approx(0.0, abs=_ABS_MM)
        assert _cap_z(bound, 'Pad.top') == pytest.approx(-20.0, abs=_ABS_MM)


class TestSymmetricCut:
    """A blind bore centred in a block that covers both sides."""

    def _host(self, name, *, symmetric, direction):
        part = _part(name)
        plane = part.offset_plane(part.XY_plane, offset=-20 * mm)
        part.extrude(
            _square(part, plane, 'host', half_mm=20.0),
            depth=40 * mm, name='Host',
        )
        part.cut_extrude(
            _circle(part, part.XY_plane, 'hole'),
            depth=16 * mm, direction=direction, symmetric=symmetric,
            name='Hole',
        )
        return part

    def test_tool_bbox_centroid_and_both_sides_are_void(self):
        part = self._host('cut', symmetric=True, direction='+Z')
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Hole'),
            x=(-4, 4), y=(-4, 4), z=(-8, 8),
            centre=(0.0, 0.0, 0.0),
        )
        bound = _bind(part, solid)
        assert 'Hole.wall' in bound
        assert _cap_z(bound, 'Hole.bottom') == pytest.approx(8.0, abs=_ABS_MM)
        assert _state(solid, (0, 0, 4)) == 'out'
        assert _state(solid, (0, 0, -4)) == 'out'
        assert _state(solid, (0, 0, 12)) == 'in'
        assert _state(solid, (0, 0, -12)) == 'in'

    def test_reversed_floor_is_the_negative_cap(self):
        part = self._host('cut_rev', symmetric=True, direction='-Z')
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Hole'),
            x=(-4, 4), y=(-4, 4), z=(-8, 8),
            centre=(0.0, 0.0, 0.0),
        )
        bound = _bind(part, solid)
        assert 'Hole.wall' in bound
        assert _cap_z(bound, 'Hole.bottom') == pytest.approx(-8.0, abs=_ABS_MM)
        assert _state(solid, (0, 0, 4)) == 'out'
        assert _state(solid, (0, 0, -4)) == 'out'

    def test_one_sided_control_stays_positive(self):
        part = self._host('cut_control', symmetric=False, direction='+Z')
        evaluator, solid = _evaluate(part)
        _assert_box(
            _seed(evaluator, 'Hole'),
            x=(-4, 4), y=(-4, 4), z=(0, 16),
            centre=(0.0, 0.0, 8.0),
        )
        bound = _bind(part, solid)
        assert _cap_z(bound, 'Hole.bottom') == pytest.approx(16.0, abs=_ABS_MM)
        assert _state(solid, (0, 0, 4)) == 'out'
        assert _state(solid, (0, 0, -4)) == 'in'


class TestEndConditions:
    def test_symmetric_through_all_is_refused(self):
        part = _part('upto')
        part.extrude(
            _square(part, part.XY_plane, 'pad'),
            depth=20 * mm, symmetric=True, up_to='all', name='Pad',
        )
        with pytest.raises(FeatureBuildError, match='up_to'):
            FeatureEvaluator(part).evaluate()

    def test_symmetric_up_to_face_is_refused(self):
        part = _part('upto_face')
        part.cut_extrude(
            _circle(part, part.XY_plane, 'hole'),
            depth=10 * mm, symmetric=True, up_to='Host.top', name='Hole',
        )
        with pytest.raises(FeatureBuildError, match='up_to'):
            FeatureEvaluator(part).evaluate()

    def test_symmetric_countersink_is_refused(self):
        part = _part('csink')
        cut = part.cut_extrude(
            _circle(part, part.XY_plane, 'hole'),
            depth=5 * mm, symmetric=True, name='CSink',
        )
        cut.params['hole_role'] = 'countersink'
        with pytest.raises(FeatureBuildError, match='countersink'):
            FeatureEvaluator(part).evaluate()


def _state(solid, point_mm):
    from OCC.Core.BRepClass3d import BRepClass3d_SolidClassifier
    from OCC.Core.TopAbs import TopAbs_IN, TopAbs_OUT
    from OCC.Core.gp import gp_Pnt

    probe = BRepClass3d_SolidClassifier(
        solid, gp_Pnt(*point_mm), 1e-6)
    state = probe.State()
    if state == TopAbs_IN:
        return 'in'
    if state == TopAbs_OUT:
        return 'out'
    return f'other:{state}'


class TestSymmetricThroughRules:
    """The two through-cut shortcuts that still assumed a one-sided span."""

    def test_equal_depth_leaves_a_floor_at_half(self):
        """Host [0, 10], symmetric cut depth 10 along +Z. The tool
        is [−5, 5], so material remains above z = 5 and the named
        floor is that plane."""
        part = _part('equal_depth')
        part.extrude(
            _square(part, part.XY_plane, 'host', half_mm=15.0),
            depth=10 * mm, direction='+Z', name='Host',
        )
        part.cut_extrude(
            _circle(part, part.XY_plane, 'hole', radius_mm=3.0),
            depth=10 * mm, direction='+Z', symmetric=True, name='Hole',
        )
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        assert 'Hole.bottom' in bound
        assert _cap_z(bound, 'Hole.bottom') == pytest.approx(5.0, abs=_ABS_MM)
        assert _state(solid, (0.0, 0.0, 2.0)) == 'out'
        assert _state(solid, (0.0, 0.0, 7.0)) == 'in'

    def test_a_symmetric_bore_clears_a_revolve_below_the_plane(self):
        """Disc z ∈ [−8, 0]. The centred prism of depth 20 covers it.
        A one-sided +Z prism would leave the disc solid."""
        part = _part('sym_revolve')

        @part.sketch(part.XZ_plane, name='body_sk')
        def body_sk(sk):
            sk.polyline([
                (0.0 * mm, -8.0 * mm),
                (20.0 * mm, -8.0 * mm),
                (20.0 * mm, 0.0 * mm),
                (0.0 * mm, 0.0 * mm),
            ], name='body')
            return sk

        part.revolve(body_sk, axis=part.axis.Z, angle=360 * degree,
                     name='Disc')
        part.cut_extrude(
            _circle(part, part.XY_plane, 'hole', radius_mm=4.0),
            depth=20 * mm, direction='+Z', symmetric=True, name='Hole',
        )
        _evaluator, solid = _evaluate(part)
        bound = _bind(part, solid)
        assert 'Hole.bottom' not in bound
        assert _state(solid, (0.0, 0.0, -4.0)) == 'out'
        assert _state(solid, (12.0, 0.0, -4.0)) == 'in'


class TestCoffeeMugFingerHole:
    """The shipped handle bore is the feature that asked for the flag."""

    def test_the_bore_clears_both_halves_of_the_handle(self):
        from kenforma.units import execute_kenforma_source

        source = (Path(__file__).parent.parent / 'examples'
                  / 'coffee_mug.kenforma').read_text(encoding='utf-8')
        part = execute_kenforma_source(source)['part']
        evaluator, solid = _evaluate(part)
        # depth = 0.60 in = 15.24 mm, centred on the XZ plane.
        _assert_box(
            _seed(evaluator, 'FingerHole'),
            x=(57.15 - 8.255, 57.15 + 8.255),
            y=(-7.62, 7.62),
            z=(50.8 - 8.255, 50.8 + 8.255),
            centre=(57.15, 0.0, 50.8),
        )
        # Handle slab is 0.40 in thick, y in [-5.08, +5.08]. Both
        # halves of that interval on the hole axis are void. A point
        # in the handle, outside the hole, is still material.
        assert _state(solid, (57.15, 3.0, 50.8)) == 'out'
        assert _state(solid, (57.15, -3.0, 50.8)) == 'out'
        assert _state(solid, (57.15, 0.0, 62.0)) == 'in'
        bound = _bind(part, solid)
        assert 'FingerHole.wall' in bound
        assert bound['FingerHole.wall']['radius'] == pytest.approx(
            8.255, rel=1e-4)
        assert {f'Handle.side_{i}' for i in range(4)} <= set(bound)
        assert 'Handle.top' in bound
