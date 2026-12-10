"""
tests/test_drawing_binding_curve_sketch.py
===========================================
Prediction tests for the profile shapes that ``expected_attrs`` learned
to handle: an extrude of a single circle (its ``.lateral`` is one
cylinder) and an extrude of an ``sk.polyline`` (its ``.side_N`` faces
are the polygon's edges).

Pure Python; no OCC. Mock parts follow the shape ``expected_attrs``
reads — ``_feature_index`` mapping names to nodes with ``.kind`` and
``.params``, sketch nodes carrying a ``plane_obj`` and a sketch object.
The end-to-end counterpart, which asserts these faces actually bind to
real OCC faces on shipped parts, is in
``tests/test_drawing_binding_occ.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pytest

from kenforma.drawing.binding.expected import expected_attrs


# ── Fixtures ──────────────────────────────────────────────────────────────────

@dataclass
class _MockPlane:
    plane: str = 'XY'
    offset: float = 0.0     # SI metres


@dataclass
class _MockNode:
    kind: str
    params: dict
    name: str = 'feat'


@dataclass
class _MockNamedFace:
    identifier: str
    created_by: str = 'feat'


class _Point:
    def __init__(self, x, y):
        self.x, self.y = x, y           # SI metres, like SketchPoint
        self._x_si, self._y_si = x, y


class _Circle:
    def __init__(self, cx, cy, r):
        self.center = _Point(cx, cy)
        self.radius = r                 # SI metres


class _Ellipse:
    def __init__(self, cx, cy, semi_major, semi_minor, angle_rad=0.0):
        self.center = _Point(cx, cy)
        self.semi_major = semi_major      # SI metres
        self.semi_minor = semi_minor
        self.angle_rad = angle_rad


class _Line:
    def __init__(self, x0, y0, x1, y1):
        self.start = _Point(x0, y0)
        self.end = _Point(x1, y1)


class _Polyline:
    def __init__(self, points_si):
        self.points_si = list(points_si)
        self.n_points = len(self.points_si)


@dataclass
class _Sketch:
    """Stand-in for Sketch: the entity dicts ``expected`` inspects."""
    _circles:   dict = field(default_factory=dict)
    _polylines: dict = field(default_factory=dict)
    _lines:     dict = field(default_factory=dict)
    _ellipses:  dict = field(default_factory=dict)
    _curves:    dict = field(default_factory=dict)


class _MockPart:
    def __init__(self):
        self._feature_index: dict = {}
        self._features: list = []

    def add_sketch(self, name, sketch, plane='XY', offset_si=0.0):
        self._feature_index[name] = _MockNode(
            kind='sketch', name=name,
            params={'plane_obj': _MockPlane(plane, offset_si),
                    'sketch': sketch})
        return self

    def add(self, name, kind, params):
        node = _MockNode(kind=kind, name=name, params=params)
        self._feature_index[name] = node
        self._features.append(node)
        return self


def _circle_extrude(radius_si=0.030, cx=0.0, cy=0.0, depth_si=0.008,
                    direction='+Z', plane='XY', offset_si=0.0):
    part = _MockPart()
    part.add_sketch('disc_sk', _Sketch(_circles={'c': _Circle(cx, cy, radius_si)}),
                    plane=plane, offset_si=offset_si)
    part.add('Disc', 'extrude', {'sketch': 'disc_sk', 'depth_si': depth_si,
                                 'direction': direction})
    return part


def _polyline_extrude(points_si, depth_si=0.010, direction='+Z',
                      plane='XY', offset_si=0.0):
    part = _MockPart()
    part.add_sketch('outline_sk', _Sketch(_polylines={'p': _Polyline(points_si)}),
                    plane=plane, offset_si=offset_si)
    part.add('Block', 'extrude', {'sketch': 'outline_sk', 'depth_si': depth_si,
                                  'direction': direction})
    return part


# A 20 × 10 mm rectangle, counter-clockwise, in SI metres.
CCW_RECT = [(0.0, 0.0), (0.020, 0.0), (0.020, 0.010), (0.0, 0.010)]


# ── Extrude of a single circle → a cylinder ──────────────────────────────────

class TestCircleExtrudeLateral:
    def test_lateral_is_a_cylinder(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'), _circle_extrude())
        assert attrs['kind'] == 'cylinder'

    def test_radius_comes_from_the_profile_in_mm(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(radius_si=0.030))
        assert attrs['radius'] == pytest.approx(30.0)

    def test_axis_follows_the_extrusion(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(direction='+Z'))
        assert attrs['axis'] == (0.0, 0.0, 1.0)

    def test_axis_flips_for_a_downward_extrude(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(direction='-Z'))
        assert attrs['axis'] == (0.0, 0.0, -1.0)

    def test_extent_is_the_extrusion_depth(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(depth_si=0.008))
        assert attrs['extent'] == pytest.approx(8.0)

    def test_anchor_is_the_profile_centre_on_the_sketch_plane(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(cx=0.019, cy=-0.005))
        assert attrs['point'] == pytest.approx((19.0, -5.0, 0.0))

    def test_anchor_includes_the_plane_offset(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(offset_si=0.00635))
        assert attrs['point'][2] == pytest.approx(6.35)

    def test_on_a_yz_sketch_the_axis_is_world_x(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(plane='YZ'))
        assert attrs['axis'] == (1.0, 0.0, 0.0)

    def test_on_an_xz_sketch_the_centre_lifts_into_x_and_z(self):
        attrs = expected_attrs(_MockNamedFace('Disc.lateral'),
                               _circle_extrude(plane='XZ', cx=0.007, cy=0.003))
        assert attrs['point'] == pytest.approx((7.0, 0.0, 3.0))


class TestCircleExtrudeCaps:
    def test_bottom_sits_on_the_sketch_plane(self):
        attrs = expected_attrs(_MockNamedFace('Disc.bottom'),
                               _circle_extrude(offset_si=0.002))
        assert attrs['kind'] == 'plane'
        assert attrs['normal'] == (0.0, 0.0, -1.0)
        assert attrs['point'][2] == pytest.approx(2.0)

    def test_top_sits_a_full_depth_along_the_extrusion(self):
        attrs = expected_attrs(_MockNamedFace('Disc.top'),
                               _circle_extrude(depth_si=0.008, offset_si=0.002))
        assert attrs['point'][2] == pytest.approx(10.0)

    def test_caps_of_a_yz_extrude_are_normal_to_world_x(self):
        attrs = expected_attrs(_MockNamedFace('Disc.top'),
                               _circle_extrude(plane='YZ', depth_si=0.033))
        assert attrs['normal'] == (1.0, 0.0, 0.0)
        assert attrs['point'] == pytest.approx((33.0, 0.0, 0.0))


class TestLateralStaysUnknownWhenNotOneCircle:
    def _unknown(self, sketch):
        part = _MockPart()
        part.add_sketch('sk', sketch)
        part.add('Body', 'extrude',
                 {'sketch': 'sk', 'depth_si': 0.01, 'direction': '+Z'})
        return expected_attrs(_MockNamedFace('Body.lateral'), part)

    def test_two_circles_is_unknown(self):
        # An annulus has its own two names, .lateral_outer and
        # .lateral_inner; a bare .lateral over both is still not
        # something one OCC face answers to.
        attrs = self._unknown(_Sketch(_circles={
            'o': _Circle(0.0, 0.0, 0.030), 'i': _Circle(0.0, 0.0, 0.020)}))
        assert attrs['kind'] == 'unknown'
        assert 'more than one profile entity' in attrs['reason']

    def test_circle_plus_lines_is_unknown(self):
        attrs = self._unknown(_Sketch(
            _circles={'c': _Circle(0.0, 0.0, 0.01)},
            _lines={'l': _Line(0.0, 0.0, 0.01, 0.0)}))
        assert attrs['kind'] == 'unknown'

    def test_two_ellipses_are_unknown(self):
        # One ellipse is predictable; two in a profile are not.
        attrs = self._unknown(_Sketch(_ellipses={
            'a': _Ellipse(0.0, 0.0, 0.02, 0.003),
            'b': _Ellipse(0.01, 0.0, 0.02, 0.003)}))
        assert attrs['kind'] == 'unknown'

    def test_an_ellipse_mixed_with_a_circle_is_unknown(self):
        attrs = self._unknown(_Sketch(
            _ellipses={'e': _Ellipse(0.0, 0.0, 0.02, 0.003)},
            _circles={'c': _Circle(0.0, 0.0, 0.01)}))
        assert attrs['kind'] == 'unknown'

    def test_free_curve_is_unknown(self):
        attrs = self._unknown(_Sketch(_curves={'c': object()}))
        assert attrs['kind'] == 'unknown'

    def test_unknown_carries_a_reason(self):
        assert self._unknown(_Sketch())['reason']


# ── Extrude of a polyline → side_N planes ────────────────────────────────────

class TestPolylineSides:
    def test_each_side_is_a_plane(self):
        part = _polyline_extrude(CCW_RECT)
        for i in range(4):
            attrs = expected_attrs(_MockNamedFace(f'Block.side_{i}'), part)
            assert attrs['kind'] == 'plane', f'side_{i}'

    def test_side_0_is_the_first_edge(self):
        # Edge 0 runs (0,0) → (20,0); with the interior above, its
        # outward normal is -y and it passes through y = 0.
        attrs = expected_attrs(_MockNamedFace('Block.side_0'),
                               _polyline_extrude(CCW_RECT))
        assert attrs['normal'] == pytest.approx((0.0, -1.0, 0.0))
        assert attrs['point'][0] == pytest.approx(10.0)
        assert attrs['point'][1] == pytest.approx(0.0)

    def test_side_2_is_the_opposite_edge(self):
        attrs = expected_attrs(_MockNamedFace('Block.side_2'),
                               _polyline_extrude(CCW_RECT))
        assert attrs['normal'] == pytest.approx((0.0, 1.0, 0.0))
        assert attrs['point'][1] == pytest.approx(10.0)

    def test_the_last_side_closes_the_polygon(self):
        # SketchPolyline stores N distinct vertices and is always
        # closed, so edge N-1 runs from the last vertex back to the
        # first: (0,10) → (0,0), outward normal -x.
        attrs = expected_attrs(_MockNamedFace('Block.side_3'),
                               _polyline_extrude(CCW_RECT))
        assert attrs['normal'] == pytest.approx((-1.0, 0.0, 0.0))
        assert attrs['point'][0] == pytest.approx(0.0)

    def test_point_sits_at_mid_depth(self):
        attrs = expected_attrs(_MockNamedFace('Block.side_0'),
                               _polyline_extrude(CCW_RECT, depth_si=0.010))
        assert attrs['point'][2] == pytest.approx(5.0)

    def test_clockwise_winding_still_points_outward(self):
        cw = list(reversed(CCW_RECT))
        attrs = expected_attrs(_MockNamedFace('Block.side_0'),
                               _polyline_extrude(cw))
        # Edge 0 of the reversed rectangle runs (0,10) → (20,10);
        # outward is +y whichever way the profile was drawn.
        assert attrs['normal'] == pytest.approx((0.0, 1.0, 0.0))

    def test_sides_lift_onto_a_yz_sketch_plane(self):
        attrs = expected_attrs(_MockNamedFace('Block.side_0'),
                               _polyline_extrude(CCW_RECT, plane='YZ'))
        # Sketch x → world y, so the edge normal -y_sketch is -z_world…
        assert attrs['normal'] == pytest.approx((0.0, 0.0, -1.0))
        # …and the prism runs along world +x.
        assert attrs['point'][0] == pytest.approx(5.0)

    def test_index_past_the_last_edge_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('Block.side_9'),
                               _polyline_extrude(CCW_RECT))
        assert attrs['kind'] == 'unknown'

    def test_degenerate_polygon_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('Block.side_0'),
                               _polyline_extrude([(0.0, 0.0), (0.001, 0.001),
                                                  (0.002, 0.002)]))
        assert attrs['kind'] == 'unknown'

    def test_polyline_mixed_with_a_circle_is_unknown(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_polylines={'p': _Polyline(CCW_RECT)},
                                      _circles={'c': _Circle(0.0, 0.0, 0.001)}))
        part.add('Block', 'extrude',
                 {'sketch': 'sk', 'depth_si': 0.01, 'direction': '+Z'})
        attrs = expected_attrs(_MockNamedFace('Block.side_0'), part)
        assert attrs['kind'] == 'unknown'

    def test_every_side_normal_points_away_from_the_profile_centre(self):
        part = _polyline_extrude(CCW_RECT)
        cx = sum(x for x, _ in CCW_RECT) / len(CCW_RECT) * 1000.0
        cy = sum(y for _, y in CCW_RECT) / len(CCW_RECT) * 1000.0
        for i in range(4):
            a = expected_attrs(_MockNamedFace(f'Block.side_{i}'), part)
            dx, dy = a['point'][0] - cx, a['point'][1] - cy
            assert dx * a['normal'][0] + dy * a['normal'][1] > 0, f'side_{i}'


# ── Sketches on planes the frame doesn't know ────────────────────────────────

class TestUnsupportedPlane:
    def test_extrude_on_an_unknown_plane_is_unknown(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_circles={'c': _Circle(0.0, 0.0, 0.01)}),
                        plane='ISO')
        part.add('Body', 'extrude',
                 {'sketch': 'sk', 'depth_si': 0.01, 'direction': '+Z'})
        attrs = expected_attrs(_MockNamedFace('Body.top'), part)
        assert attrs['kind'] == 'unknown'
        assert 'supported plane' in attrs['reason']

    def test_cut_extrude_on_an_unknown_plane_is_unknown(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_circles={'c': _Circle(0.0, 0.0, 0.01)}),
                        plane='ISO')
        part.add('Cut1', 'cut_extrude',
                 {'sketch': 'sk', 'depth_si': 0.01, 'direction': '-Z'})
        attrs = expected_attrs(_MockNamedFace('Cut1.wall'), part)
        assert attrs['kind'] == 'unknown'


# ── cut_extrude, now frame-aware ─────────────────────────────────────────────

class TestCutExtrudeOnANonXYPlane:
    def _mug_finger_hole(self):
        # coffee_mug's finger hole: a circle on the XZ plane cut along
        # the plane normal, i.e. along world y — not world z.
        part = _MockPart()
        part.add_sketch('hole_sk', _Sketch(
            _circles={'c': _Circle(0.05715, 0.0508, 0.008255)}), plane='XZ')
        part.add('FingerHole', 'cut_extrude',
                 {'sketch': 'hole_sk', 'depth_si': 0.01524, 'direction': '-Z'})
        return part

    def test_wall_axis_is_the_sketch_plane_normal(self):
        attrs = expected_attrs(_MockNamedFace('FingerHole.wall'),
                               self._mug_finger_hole())
        assert attrs['kind'] == 'cylinder'
        assert attrs['axis'] == (0.0, 1.0, 0.0)

    def test_wall_anchor_lifts_through_the_sketch_frame(self):
        attrs = expected_attrs(_MockNamedFace('FingerHole.wall'),
                               self._mug_finger_hole())
        # sketch (57.15, 50.8) on XZ → world (57.15, 0, 50.8)
        assert attrs['point'] == pytest.approx((57.15, 0.0, 50.8))

    def test_wall_radius_is_unchanged_by_the_frame(self):
        attrs = expected_attrs(_MockNamedFace('FingerHole.wall'),
                               self._mug_finger_hole())
        assert attrs['radius'] == pytest.approx(8.255)

    def test_blind_bottom_is_a_depth_along_the_cut_axis(self):
        attrs = expected_attrs(_MockNamedFace('FingerHole.bottom'),
                               self._mug_finger_hole())
        assert attrs['kind'] == 'plane'
        assert attrs['point'] == pytest.approx((57.15, 15.24, 50.8))
        assert attrs['normal'] == pytest.approx((0.0, -1.0, 0.0))


# ── Annular profiles: one name each for two cylinders ────────────────────────

def _annulus_sketch(cx=0.0, cy=0.0, r_outer=0.1016, r_inner=0.0381):
    return _Sketch(_circles={'o': _Circle(cx, cy, r_outer),
                             'i': _Circle(cx, cy, r_inner)})


def _annular_extrude(depth_si=0.01905, direction='+Z', plane='XY', **kw):
    part = _MockPart()
    part.add_sketch('ring_sk', _annulus_sketch(**kw), plane=plane)
    part.add('Ring', 'extrude', {'sketch': 'ring_sk', 'depth_si': depth_si,
                                 'direction': direction})
    return part


def _annular_cut(depth_si=0.005, direction='-Z', **kw):
    part = _MockPart()
    part.add_sketch('trench_sk', _annulus_sketch(**kw))
    part.add('Trench', 'cut_extrude', {'sketch': 'trench_sk',
                                       'depth_si': depth_si,
                                       'direction': direction})
    return part


class TestAnnularExtrudeLaterals:
    """An annular profile really does extrude to two cylinders, and the
    registry names both. Before the kernel split the name, one
    ``.lateral`` stood for both and neither could bind."""

    def test_outer_takes_the_outer_radius(self):
        attrs = expected_attrs(_MockNamedFace('Ring.lateral_outer'),
                               _annular_extrude())
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(101.6)

    def test_inner_takes_the_inner_radius(self):
        attrs = expected_attrs(_MockNamedFace('Ring.lateral_inner'),
                               _annular_extrude())
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(38.1)

    def test_both_share_the_extrusion_axis(self):
        part = _annular_extrude()
        for suffix in ('lateral_outer', 'lateral_inner'):
            attrs = expected_attrs(_MockNamedFace(f'Ring.{suffix}'), part)
            assert attrs['axis'] == (0.0, 0.0, 1.0), suffix

    def test_both_carry_the_extrusion_depth_as_extent(self):
        part = _annular_extrude(depth_si=0.01905)
        for suffix in ('lateral_outer', 'lateral_inner'):
            assert expected_attrs(_MockNamedFace(f'Ring.{suffix}'),
                                  part)['extent'] == pytest.approx(19.05)

    def test_the_anchor_is_the_shared_centre(self):
        attrs = expected_attrs(_MockNamedFace('Ring.lateral_outer'),
                               _annular_extrude(cx=0.010, cy=-0.020))
        assert attrs['point'] == pytest.approx((10.0, -20.0, 0.0))

    def test_the_frame_places_an_annulus_on_a_yz_sketch(self):
        attrs = expected_attrs(_MockNamedFace('Ring.lateral_outer'),
                               _annular_extrude(plane='YZ'))
        assert attrs['axis'] == (1.0, 0.0, 0.0)

    def test_a_plain_lateral_on_an_annulus_is_unknown(self):
        # The registry doesn't emit '.lateral' for an annular profile,
        # but if something asks for it the answer is still no.
        attrs = expected_attrs(_MockNamedFace('Ring.lateral'),
                               _annular_extrude())
        assert attrs['kind'] == 'unknown'

    def test_a_single_circle_cannot_answer_an_annular_name(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_circles={'c': _Circle(0.0, 0.0, 0.03)}))
        part.add('Disc', 'extrude', {'sketch': 'sk', 'depth_si': 0.01,
                                     'direction': '+Z'})
        attrs = expected_attrs(_MockNamedFace('Disc.lateral_outer'), part)
        assert attrs['kind'] == 'unknown'
        assert 'concentric' in attrs['reason']

    def test_non_concentric_circles_are_not_an_annulus(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_circles={'a': _Circle(0.0, 0.0, 0.01),
                                                'b': _Circle(0.05, 0.0, 0.01)}))
        part.add('Pair', 'extrude', {'sketch': 'sk', 'depth_si': 0.01,
                                     'direction': '+Z'})
        assert expected_attrs(_MockNamedFace('Pair.lateral_outer'),
                              part)['kind'] == 'unknown'


class TestAnnularCutWalls:
    def test_outer_wall_takes_the_outer_radius(self):
        attrs = expected_attrs(_MockNamedFace('Trench.wall_outer'),
                               _annular_cut())
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(101.6)

    def test_inner_wall_takes_the_inner_radius(self):
        attrs = expected_attrs(_MockNamedFace('Trench.wall_inner'),
                               _annular_cut())
        assert attrs['radius'] == pytest.approx(38.1)

    def test_walls_follow_the_cut_direction(self):
        attrs = expected_attrs(_MockNamedFace('Trench.wall_outer'),
                               _annular_cut(direction='-Z'))
        assert attrs['axis'] == (0.0, 0.0, -1.0)

    def test_walls_carry_the_cut_depth_as_extent(self):
        attrs = expected_attrs(_MockNamedFace('Trench.wall_inner'),
                               _annular_cut(depth_si=0.005))
        assert attrs['extent'] == pytest.approx(5.0)


# ── Polygonal cuts: indexed walls and a floor ────────────────────────────────

#: gearbox_flange's keyway: a 19.05 × 9.525 mm rectangle out at r = 38.1.
KEYWAY = [(-0.00952, 0.0381), (0.00952, 0.0381),
          (0.00952, 0.04762), (-0.00952, 0.04762)]


def _keyway_cut(depth_si=0.005, host_depth_si=0.01905):
    part = _MockPart()
    part.add_sketch('host_sk', _Sketch(_polylines={'p': _Polyline(
        [(-0.05, -0.05), (0.05, -0.05), (0.05, 0.05), (-0.05, 0.05)])}))
    part.add('Host', 'extrude', {'sketch': 'host_sk',
                                 'depth_si': host_depth_si, 'direction': '+Z'})
    part.add_sketch('key_sk', _Sketch(_polylines={'p': _Polyline(KEYWAY)}))
    part.add('KeyCut', 'cut_extrude', {'sketch': 'key_sk',
                                       'depth_si': depth_si,
                                       'direction': '-Z'})
    return part


class TestPolygonalCutWalls:
    def test_each_indexed_wall_is_a_plane(self):
        part = _keyway_cut()
        for i in range(4):
            assert expected_attrs(_MockNamedFace(f'KeyCut.wall_{i}'),
                                  part)['kind'] == 'plane', i

    def test_wall_0_stands_on_the_first_edge(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.wall_0'), _keyway_cut())
        assert attrs['point'][1] == pytest.approx(38.1)

    def test_a_cut_wall_looks_into_the_cavity(self):
        # The opposite of an extrude's side, which looks out of the
        # material. Edge 0 runs along y = 38.1 with the slot above it,
        # so the wall there faces +y.
        attrs = expected_attrs(_MockNamedFace('KeyCut.wall_0'), _keyway_cut())
        assert attrs['normal'] == pytest.approx((0.0, 1.0, 0.0))

    def test_the_facing_wall_looks_the_other_way(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.wall_2'), _keyway_cut())
        assert attrs['normal'] == pytest.approx((0.0, -1.0, 0.0))

    def test_walls_sit_at_mid_depth_along_the_cut(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.wall_0'),
                               _keyway_cut(depth_si=0.005))
        assert attrs['point'][2] == pytest.approx(-2.5)

    def test_every_wall_normal_points_into_the_slot(self):
        part = _keyway_cut()
        cx = sum(x for x, _ in KEYWAY) / len(KEYWAY) * 1000.0
        cy = sum(y for _, y in KEYWAY) / len(KEYWAY) * 1000.0
        for i in range(4):
            a = expected_attrs(_MockNamedFace(f'KeyCut.wall_{i}'), part)
            dx, dy = cx - a['point'][0], cy - a['point'][1]
            assert dx * a['normal'][0] + dy * a['normal'][1] > 0, f'wall_{i}'

    def test_an_index_past_the_last_edge_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.wall_9'), _keyway_cut())
        assert attrs['kind'] == 'unknown'

    def test_a_malformed_index_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.wall_left'), _keyway_cut())
        assert attrs['kind'] == 'unknown'

    def test_a_blind_polygonal_cut_has_a_floor(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.bottom'),
                               _keyway_cut(depth_si=0.005))
        assert attrs['kind'] == 'plane'
        assert attrs['point'][2] == pytest.approx(-5.0)
        assert attrs['normal'] == pytest.approx((0.0, 0.0, 1.0))

    def test_the_floor_anchors_on_the_profile_centre(self):
        attrs = expected_attrs(_MockNamedFace('KeyCut.bottom'), _keyway_cut())
        assert attrs['point'][1] == pytest.approx(42.86, abs=0.01)

    def test_a_through_polygonal_cut_has_no_floor(self):
        # Same test as for a circular cut: a cut as deep as the host is
        # thick has no floor of its own.
        attrs = expected_attrs(_MockNamedFace('KeyCut.bottom'),
                               _keyway_cut(depth_si=0.01905))
        assert attrs['kind'] == 'nonexistent'

    def test_a_floor_with_no_readable_profile_is_unknown(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_ellipses={'e': object()}))
        part.add('GapCut', 'cut_extrude', {'sketch': 'sk', 'depth_si': 0.005,
                                           'direction': '-Z'})
        attrs = expected_attrs(_MockNamedFace('GapCut.bottom'), part)
        assert attrs['kind'] == 'unknown'
        assert 'read' in attrs['reason']


# ── A single ellipse extrudes to one predictable face ────────────────────────

def _ellipse_extrude(semi_major=0.02286, semi_minor=0.002794, angle_rad=0.0,
                     cx=0.0, cy=0.0, depth_si=0.01778, direction='+Z',
                     plane='XY'):
    part = _MockPart()
    part.add_sketch('vane_sk', _Sketch(_ellipses={
        'e': _Ellipse(cx, cy, semi_major, semi_minor, angle_rad)}), plane=plane)
    part.add('Vane', 'extrude', {'sketch': 'vane_sk', 'depth_si': depth_si,
                                 'direction': direction})
    return part


class TestEllipseExtrudeLateral:
    def test_the_lateral_is_an_extruded_ellipse(self):
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude())
        assert attrs['kind'] == 'extruded_ellipse'

    def test_the_semi_axes_come_through_in_mm(self):
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude())
        assert attrs['major'] == pytest.approx(22.86)
        assert attrs['minor'] == pytest.approx(2.794)

    def test_the_axis_follows_the_extrusion(self):
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude(direction='-Z'))
        assert attrs['axis'] == (0.0, 0.0, -1.0)

    def test_the_centre_lifts_through_the_frame(self):
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude(cx=0.02375, cy=-0.0411,
                                                plane='XZ'))
        # sketch (23.75, -41.1) on XZ -> world (23.75, 0, -41.1)
        assert attrs['center'] == pytest.approx((23.75, 0.0, -41.1))

    def test_the_major_direction_follows_the_rotation(self):
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude(angle_rad=math.pi / 2))
        assert attrs['major_dir'] == pytest.approx((0.0, 1.0, 0.0), abs=1e-9)

    def test_axes_authored_in_the_wrong_order_are_normalised(self):
        # gp_Elips requires major >= minor; spur_gear's gap profile is
        # authored the other way round. Swapping them turns the rotation
        # a quarter turn, which is the same ellipse.
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude(semi_major=0.0015708,
                                                semi_minor=0.00325,
                                                angle_rad=math.pi / 2))
        assert attrs['major'] == pytest.approx(3.25)
        assert attrs['minor'] == pytest.approx(1.5708)
        # pi/2 + pi/2 = pi: the major axis points along -x.
        assert attrs['major_dir'] == pytest.approx((-1.0, 0.0, 0.0), abs=1e-9)

    def test_the_extent_is_the_extrusion_depth(self):
        attrs = expected_attrs(_MockNamedFace('Vane.lateral'),
                               _ellipse_extrude(depth_si=0.012))
        assert attrs['extent'] == pytest.approx(12.0)

    def test_an_elliptical_cut_wall_is_predicted_too(self):
        part = _MockPart()
        part.add_sketch('gap_sk', _Sketch(_ellipses={
            'e': _Ellipse(0.02475, 0.0, 0.0015708, 0.00325)}))
        part.add('GapCut', 'cut_extrude', {'sketch': 'gap_sk',
                                           'depth_si': 0.02,
                                           'direction': '-Z'})
        attrs = expected_attrs(_MockNamedFace('GapCut.wall'), part)
        assert attrs['kind'] == 'extruded_ellipse'
        assert attrs['axis'] == (0.0, 0.0, -1.0)
