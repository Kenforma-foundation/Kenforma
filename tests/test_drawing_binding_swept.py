"""
tests/test_drawing_binding_swept.py
====================================
Prediction tests for the two swept feature kinds.

A ``sweep`` is a frustum — start radius, end radius, length, z-offset —
so its three faces are exact. A ``revolve`` turns a profile about an
axis, which makes one OCC face per profile segment under a single
``.lateral`` name; the prediction picks the outermost segment, which is
the part's outer skin.

Pure Python; no OCC. The end-to-end counterpart, which asserts these
faces bind to the real ``TopoDS_Face`` on shipped parts, is in
``tests/test_drawing_binding_occ.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pytest

from kenforma.drawing.binding.expected import (
    _frustum_lateral,
    _profile_points_mm,
    expected_attrs,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

@dataclass
class _MockPlane:
    plane: str = 'XZ'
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


class _Polyline:
    def __init__(self, points_si):
        self.points_si = list(points_si)
        self.n_points = len(self.points_si)


@dataclass
class _Sketch:
    _circles:   dict = field(default_factory=dict)
    _polylines: dict = field(default_factory=dict)
    _lines:     dict = field(default_factory=dict)
    _ellipses:  dict = field(default_factory=dict)
    _curves:    dict = field(default_factory=dict)


class _MockPart:
    def __init__(self):
        self._feature_index: dict = {}
        self._features: list = []

    def add_sketch(self, name, sketch, plane='XZ', offset_si=0.0):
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


def _sweep_part(r_start=0.030, r_end=0.030, length=0.025, z_offset=0.0,
                name='Stub'):
    part = _MockPart()
    part.add(name, 'sweep', {'r_start': r_start, 'r_end': r_end,
                             'length_si': length, 'z_offset': z_offset})
    return part


def _revolve_part(points_si, name='Body', kind='revolve', plane='XZ'):
    """A revolve about world Z of a profile drawn on the XZ plane, which
    is the shape every shipped revolve takes: sketch-x is radius,
    sketch-y is height."""
    part = _MockPart()
    part.add_sketch('profile_sk', _Sketch(_polylines={'p': _Polyline(points_si)}),
                    plane=plane)
    part.add(name, kind, {'sketch': 'profile_sk',
                          'axis_point': [0.0, 0.0, 0.0],
                          'axis_dir': [0.0, 0.0, 1.0],
                          'angle_rad': 2 * math.pi})
    return part


#: coffee_mug's MugBody profile, in SI metres: a slightly flared wall.
MUG_BODY = [(0.0, 0.0), (0.0381, 0.0), (0.04445, 0.1016), (0.0, 0.1016)]

#: b165_flange's revolve profile: a stepped disc whose widest part is an
#: axial segment at r = 114.3 mm. Hub r / hub-back z re-pinned for #3908:
#: slip-on bore B per B16.5, and hub-back z again for l39_565 (Class
#: 150/300 RF total length is B16.5-2020 Y + RF) (live ``Flange`` body
#: sketch).
FLANGE_BODY = [
    (0.0, -0.009398000000000002), (0.067437, -0.009398000000000002),
    (0.067437, 0.0),
    (0.1143, 0.0), (0.1143, 0.0222885), (0.078613, 0.0222885),
    (0.078613, 0.023875999999999998), (0.0, 0.023875999999999998),
]


# ── The frustum helper ────────────────────────────────────────────────────────

class TestFrustumLateral:
    AXIS = (0.0, 0.0, 1.0)
    ORIGIN = (0.0, 0.0, 0.0)

    def _lateral(self, r0, t0, r1, t1):
        return _frustum_lateral(r0, t0, r1, t1,
                                axis_point=self.ORIGIN, axis=self.AXIS)

    def test_constant_radius_is_a_cylinder(self):
        attrs = self._lateral(30.0, 0.0, 30.0, 25.0)
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(30.0)
        assert attrs['extent'] == pytest.approx(25.0)
        assert attrs['point'] == pytest.approx((0.0, 0.0, 0.0))

    def test_constant_axial_position_is_an_annular_plane(self):
        attrs = self._lateral(10.0, 5.0, 30.0, 5.0)
        assert attrs['kind'] == 'plane'
        assert attrs['normal'] == self.AXIS
        assert attrs['point'] == pytest.approx((0.0, 0.0, 5.0))

    def test_changing_radius_is_a_cone(self):
        assert self._lateral(30.0, 0.0, 20.0, 50.0)['kind'] == 'cone'

    def test_cone_apex_is_where_the_radius_reaches_zero(self):
        # 30 mm shrinking to 20 mm over 50 mm keeps shrinking at the same
        # rate, so it reaches the axis 150 mm from the start.
        attrs = self._lateral(30.0, 0.0, 20.0, 50.0)
        assert attrs['apex'] == pytest.approx((0.0, 0.0, 150.0))

    def test_cone_apex_for_pipe_reducers_taper(self):
        # The real numbers, checked against what OCC builds: r 30.1625 at
        # z 25.4 down to 24.13 at z 114.3 gives an apex at z 469.9.
        attrs = self._lateral(30.1625, 25.4, 24.13, 114.3)
        assert attrs['apex'] == pytest.approx((0.0, 0.0, 469.9))
        assert attrs['half_angle'] == pytest.approx(-0.067753, abs=1e-6)

    def test_a_growing_cone_has_a_positive_half_angle(self):
        # gp_Cone.SemiAngle signs by whether the radius grows along +axis.
        assert self._lateral(20.0, 0.0, 30.0, 50.0)['half_angle'] > 0

    def test_a_shrinking_cone_has_a_negative_half_angle(self):
        assert self._lateral(30.0, 0.0, 20.0, 50.0)['half_angle'] < 0

    def test_apex_below_the_start_when_the_radius_grows(self):
        attrs = self._lateral(20.0, 0.0, 30.0, 50.0)
        assert attrs['apex'][2] == pytest.approx(-100.0)

    def test_the_axis_frame_places_the_surface(self):
        attrs = _frustum_lateral(30.0, 0.0, 30.0, 25.0,
                                 axis_point=(1.0, 2.0, 3.0), axis=(0.0, 1.0, 0.0))
        assert attrs['point'] == pytest.approx((1.0, 2.0, 3.0))
        assert attrs['axis'] == (0.0, 1.0, 0.0)


# ── sweep ─────────────────────────────────────────────────────────────────────

class TestSweepFaces:
    def test_equal_radii_give_a_cylindrical_lateral(self):
        attrs = expected_attrs(_MockNamedFace('Stub.lateral'),
                               _sweep_part(r_start=0.030, r_end=0.030))
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(30.0)

    def test_unequal_radii_give_a_conical_lateral(self):
        attrs = expected_attrs(_MockNamedFace('Stub.lateral'),
                               _sweep_part(r_start=0.030, r_end=0.024))
        assert attrs['kind'] == 'cone'

    def test_lateral_carries_the_axis(self):
        attrs = expected_attrs(_MockNamedFace('Stub.lateral'), _sweep_part())
        assert attrs['axis'] == (0.0, 0.0, 1.0)

    def test_bottom_sits_at_the_z_offset(self):
        attrs = expected_attrs(_MockNamedFace('Stub.bottom'),
                               _sweep_part(z_offset=0.0254))
        assert attrs['kind'] == 'plane'
        assert attrs['normal'] == (0.0, 0.0, -1.0)
        assert attrs['point'] == pytest.approx((0.0, 0.0, 25.4))

    def test_top_sits_a_length_above_the_offset(self):
        attrs = expected_attrs(_MockNamedFace('Stub.top'),
                               _sweep_part(length=0.0889, z_offset=0.0254))
        assert attrs['normal'] == (0.0, 0.0, 1.0)
        assert attrs['point'] == pytest.approx((0.0, 0.0, 114.3))

    def test_missing_radii_are_unknown(self):
        part = _MockPart()
        part.add('Stub', 'sweep', {'length_si': 0.01})
        attrs = expected_attrs(_MockNamedFace('Stub.lateral'), part)
        assert attrs['kind'] == 'unknown'
        assert 'r_start' in attrs['reason']

    def test_non_positive_length_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('Stub.top'),
                               _sweep_part(length=0.0))
        assert attrs['kind'] == 'unknown'

    def test_non_numeric_parameters_are_unknown(self):
        part = _MockPart()
        part.add('Stub', 'sweep', {'r_start': 'wide', 'r_end': 0.02,
                                   'length_si': 0.01})
        assert expected_attrs(_MockNamedFace('Stub.lateral'),
                              part)['kind'] == 'unknown'

    def test_unknown_suffix_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('Stub.side_0'), _sweep_part())
        assert attrs['kind'] == 'unknown'


# ── revolve ───────────────────────────────────────────────────────────────────

class TestRevolveLateral:
    def test_a_flared_wall_predicts_a_cone(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(MUG_BODY))
        assert attrs['kind'] == 'cone'

    def test_the_flared_wall_apex_matches_what_occ_builds(self):
        # coffee_mug's MugBody: 38.1 mm at the base flaring to 44.45 mm
        # over 101.6 mm of height puts the apex 609.6 mm below the base.
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(MUG_BODY))
        assert attrs['apex'] == pytest.approx((0.0, 0.0, -609.6))
        assert attrs['half_angle'] == pytest.approx(0.062419, abs=1e-6)

    def test_a_stepped_disc_predicts_its_outer_cylinder(self):
        # The B16.5 flange's widest point, 114.3 mm, is reached by two
        # segments: the disc face running out to the rim, and the rim
        # itself. The rim is the outer skin, so it wins.
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(FLANGE_BODY))
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(114.3)

    def test_the_outer_cylinder_carries_its_extent(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(FLANGE_BODY))
        assert attrs['extent'] == pytest.approx(22.2885)  # re-pinned for #3908: slip-on bore B per B16.5

    def test_a_plain_cylinder_profile_predicts_a_cylinder(self):
        square = [(0.0, 0.0), (0.020, 0.0), (0.020, 0.050), (0.0, 0.050)]
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(square))
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(20.0)
        assert attrs['point'] == pytest.approx((0.0, 0.0, 0.0))

    def test_the_lateral_is_the_outer_surface_not_an_inner_one(self):
        # A profile with a step: the prediction must take the far radius,
        # not the first segment it happens to walk.
        stepped = [(0.0, 0.0), (0.010, 0.0), (0.010, 0.020),
                   (0.040, 0.020), (0.040, 0.050), (0.0, 0.050)]
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(stepped))
        assert attrs['radius'] == pytest.approx(40.0)

    def test_cut_revolve_uses_the_lateral_inner_name(self):
        # propagate_cut_revolve emits '.lateral_inner', not '.lateral' —
        # a prediction keyed only to '.lateral' never matched anything.
        attrs = expected_attrs(_MockNamedFace('Body.lateral_inner'),
                               _revolve_part(MUG_BODY, kind='cut_revolve'))
        assert attrs['kind'] == 'cone'

    def test_cut_revolve_still_accepts_lateral(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(MUG_BODY, kind='cut_revolve'))
        assert attrs['kind'] == 'cone'

    def test_a_profile_on_the_axis_is_unknown(self):
        degenerate = [(0.0, 0.0), (0.0, 0.010), (0.0, 0.020)]
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(degenerate))
        assert attrs['kind'] == 'unknown'
        assert 'axis' in attrs['reason']

    def test_a_missing_axis_is_unknown(self):
        part = _MockPart()
        part.add_sketch('profile_sk', _Sketch(_polylines={'p': _Polyline(MUG_BODY)}))
        part.add('Body', 'revolve', {'sketch': 'profile_sk'})
        attrs = expected_attrs(_MockNamedFace('Body.lateral'), part)
        assert attrs['kind'] == 'unknown'

    def test_a_zero_length_axis_is_unknown(self):
        part = _MockPart()
        part.add_sketch('profile_sk', _Sketch(_polylines={'p': _Polyline(MUG_BODY)}))
        part.add('Body', 'revolve', {'sketch': 'profile_sk',
                                     'axis_point': [0.0, 0.0, 0.0],
                                     'axis_dir': [0.0, 0.0, 0.0]})
        assert expected_attrs(_MockNamedFace('Body.lateral'),
                              part)['kind'] == 'unknown'

    def test_an_unreadable_profile_is_unknown(self):
        part = _MockPart()
        part.add_sketch('profile_sk', _Sketch(_curves={'c': object()}))
        part.add('Body', 'revolve', {'sketch': 'profile_sk',
                                     'axis_point': [0.0, 0.0, 0.0],
                                     'axis_dir': [0.0, 0.0, 1.0]})
        attrs = expected_attrs(_MockNamedFace('Body.lateral'), part)
        assert attrs['kind'] == 'unknown'
        assert 'polyline' in attrs['reason']

    def test_unknown_revolve_suffix_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('Body.rim'), _revolve_part(MUG_BODY))
        assert attrs['kind'] == 'unknown'


class TestProfilePoints:
    def test_reads_a_single_polyline(self):
        part = _revolve_part(MUG_BODY)
        assert len(_profile_points_mm('profile_sk', part)) == 4

    def test_converts_to_millimetres(self):
        part = _revolve_part(MUG_BODY)
        assert _profile_points_mm('profile_sk', part)[1][0] == pytest.approx(38.1)

    def test_declines_a_profile_with_curves(self):
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_circles={'c': object()}))
        assert _profile_points_mm('sk', part) == []

    def test_declines_a_missing_sketch(self):
        assert _profile_points_mm('nope', _MockPart()) == []

    def test_declines_an_empty_name(self):
        assert _profile_points_mm('', _MockPart()) == []


# ── Indexed revolve laterals ─────────────────────────────────────────────────

#: A stepped profile whose segments are, in walk order:
#:   0  (0,0)      -> (20,0)     radial, sweeps an annulus
#:   1  (20,0)     -> (20,10)    axial,  sweeps a cylinder r=20
#:   2  (20,10)    -> (40,30)    slanted, sweeps a cone
#:   3  (40,30)    -> (0,30)     radial, sweeps an annulus
#:   4  (0,30)     -> (0,0)      on the axis, sweeps nothing
STEPPED = [(0.0, 0.0), (0.020, 0.0), (0.020, 0.010),
           (0.040, 0.030), (0.0, 0.030)]


class TestIndexedRevolveLaterals:
    """``.lateral_N`` names the Nth face-producing segment, in the
    profile's own walk order, skipping segments that sweep nothing."""

    def test_the_first_segment_is_the_base_annulus(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral_0'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'plane'
        assert attrs['point'] == pytest.approx((0.0, 0.0, 0.0))

    def test_the_second_segment_is_the_cylinder(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral_1'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(20.0)
        assert attrs['extent'] == pytest.approx(10.0)

    def test_the_third_segment_is_the_cone(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral_2'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'cone'

    def test_the_fourth_segment_is_the_top_annulus(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral_3'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'plane'
        assert attrs['point'] == pytest.approx((0.0, 0.0, 30.0))

    def test_the_axis_segment_is_not_indexed(self):
        # Five profile points, but the return leg along the axis sweeps
        # nothing, so there are four names and lateral_4 is past the end.
        attrs = expected_attrs(_MockNamedFace('Body.lateral_4'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'unknown'
        assert 'past the last one' in attrs['reason']

    def test_an_index_far_past_the_end_is_unknown(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral_99'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'unknown'

    def test_the_deprecated_alias_still_names_the_widest(self):
        # '.lateral' is kept for one release as the outermost segment —
        # here the cone, which reaches r = 40.
        attrs = expected_attrs(_MockNamedFace('Body.lateral'),
                               _revolve_part(STEPPED))
        assert attrs['kind'] == 'cone'

    def test_each_index_is_a_different_surface(self):
        part = _revolve_part(STEPPED)
        seen = []
        for i in range(4):
            a = expected_attrs(_MockNamedFace(f'Body.lateral_{i}'), part)
            seen.append((a['kind'],
                         tuple(round(c, 6) for c in
                               (a.get('point') or a.get('apex') or ()))))
        assert len(set(seen)) == 4

    def test_a_profile_the_kernel_cannot_index_is_unknown(self):
        # Indexed names only exist for a single closed polyline, so a
        # profile the kernel declines has no index to answer to.
        part = _MockPart()
        part.add_sketch('sk', _Sketch(_circles={'c': object()}))
        part.add('Body', 'revolve', {'sketch': 'sk',
                                     'axis_point': [0.0, 0.0, 0.0],
                                     'axis_dir': [0.0, 0.0, 1.0]})
        attrs = expected_attrs(_MockNamedFace('Body.lateral_0'), part)
        assert attrs['kind'] == 'unknown'

    def test_cut_revolve_indexes_the_same_way(self):
        attrs = expected_attrs(_MockNamedFace('Body.lateral_1'),
                               _revolve_part(STEPPED, kind='cut_revolve'))
        assert attrs['kind'] == 'cylinder'
        assert attrs['radius'] == pytest.approx(20.0)


class TestConeHalfAngleSign:
    """``gp_Cone.SemiAngle`` is the acute angle between the axis and the
    surface. ``atan2`` returns a second-quadrant angle when a profile
    walks against the axis, which is what made every one of nozzle's
    cones miss."""

    AXIS = (0.0, 0.0, 1.0)
    ORIGIN = (0.0, 0.0, 0.0)

    def _lateral(self, r0, t0, r1, t1):
        return _frustum_lateral(r0, t0, r1, t1,
                                axis_point=self.ORIGIN, axis=self.AXIS)

    def test_a_segment_walking_against_the_axis_stays_acute(self):
        attrs = self._lateral(20.0, 0.0, 30.0, -50.0)
        assert abs(attrs['half_angle']) < math.pi / 2

    def test_walking_either_way_gives_the_same_cone(self):
        # The same segment traversed in reverse is the same surface: the
        # apex and the magnitude of the half-angle must agree.
        forward = self._lateral(20.0, 0.0, 30.0, 50.0)
        backward = self._lateral(30.0, 50.0, 20.0, 0.0)
        assert forward['apex'] == pytest.approx(backward['apex'])
        assert abs(forward['half_angle']) == pytest.approx(
            abs(backward['half_angle']))

    def test_a_shallow_cone_walking_backwards_is_still_shallow(self):
        # A nozzle contour segment: barely off parallel. atan2 reported
        # this as ~172 degrees against OCC's ~53.
        attrs = self._lateral(26.0, -8.0, 26.4, -10.5)
        assert abs(attrs['half_angle']) < 0.2
