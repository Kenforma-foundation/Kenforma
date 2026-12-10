"""
tests/test_drawing_binding_segment_placement.py
===============================================
Which segment of a revolved profile a prediction describes.

A profile that steps in and out crosses the same radius, or the same
station along the axis, more than once. Every face it makes there agrees
on kind, normal, axis, radius and perpendicular distance — so the scorer
saw 0.0 against 0.0 and the ambiguity gate refused to guess, which was
the right call on the information it had. ``outer_radius`` and
``axial_center`` are that missing information: not what surface the
segment lies on, but *which* segment it is.

Both are capped in the scorer. The cap is the load-bearing part and has
its own tests below: a boolean can trim a segment, so a correct match
must never be rejected for sitting where the profile did not quite
predict. That is the ``EXTENT_TIEBREAK_CAP`` lesson — uncapped, an
extent term cost turbine_vane all 18 of its correctly-matched cooling
holes — applied to a term with the same failure mode.

Nothing here needs OCC: the predictor is pure Python and the scorer
reads dicts.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing.binding.expected import _frustum_lateral
from kenforma.drawing.binding.match import (
    ABS_THRESHOLD,
    GAP_THRESHOLD,
    SEGMENT_PLACEMENT_CAP,
    _axial_offset,
    _bbox_outer_radius,
    score_match,
)


Z = (0.0, 0.0, 1.0)
ORIGIN = (0.0, 0.0, 0.0)


def _segment(r0, t0, r1, t1):
    return _frustum_lateral(r0, t0, r1, t1, axis_point=ORIGIN, axis=Z)


class TestThePredictionSaysWhichSegmentItIs:
    def test_an_annulus_carries_how_far_it_reaches_from_the_axis(self):
        """A radial segment from r = 47.5 to r = 70 at one station."""
        attrs = _segment(47.5, -40.0, 70.0, -40.0)
        assert attrs['kind'] == 'plane'
        assert attrs['outer_radius'] == pytest.approx(70.0)

    def test_a_cylinder_carries_where_along_the_axis_it_sits(self):
        """A band from t = -12 to t = -10 is centred at -11, not at
        either end: the ends are where the profile turned, and the
        centre is what compares against a face's own box."""
        attrs = _segment(10.0, -12.0, 10.0, -10.0)
        assert attrs['kind'] == 'cylinder'
        assert attrs['axial_center'] == pytest.approx((0.0, 0.0, -11.0))

    def test_a_cone_carries_neither(self):
        """Its apex already places it uniquely — that is the term §2.4
        measured as better than the alternative, and adding a redundant
        one would only give a trimmed cone something else to lose on."""
        attrs = _segment(10.0, 0.0, 20.0, 10.0)
        assert attrs['kind'] == 'cone'
        assert 'outer_radius' not in attrs
        assert 'axial_center' not in attrs

    def test_the_radius_is_taken_from_whichever_end_is_further_out(self):
        """A profile walks both ways round its own outline, so the same
        ring arrives as (47.5 → 70) on one part and (70 → 47.5) on
        another. Both are the same face and must predict the same."""
        outward = _segment(47.5, -40.0, 70.0, -40.0)
        inward = _segment(70.0, -40.0, 47.5, -40.0)
        assert outward['outer_radius'] == inward['outer_radius']


class TestTheBboxHelpers:
    def test_the_outer_radius_of_a_ring_is_half_its_wider_span(self):
        bbox = (-70.0, -70.0, -40.0, 70.0, 70.0, -40.0)
        assert _bbox_outer_radius(bbox, Z) == pytest.approx(70.0)

    def test_a_tilted_axis_gets_no_answer_rather_than_a_wrong_one(self):
        """The box is axis-aligned in world terms, so for an axis that is
        not one of its directions this would be an over-estimate. An
        over-estimate scored as though exact charges a correct match for
        the scorer's own imprecision, so it declines instead."""
        bbox = (-70.0, -70.0, -40.0, 70.0, 70.0, -40.0)
        assert _bbox_outer_radius(bbox, (0.0, 0.6, 0.8)) is None

    def test_the_axial_offset_ignores_everything_off_the_axis(self):
        """Only the component along the axis matters — the other terms
        already score the rest, and double-scoring it would let one
        disagreement veto twice."""
        bbox = (-10.0, -10.0, -12.0, 10.0, 10.0, -10.0)   # centre z = -11
        assert _axial_offset((0.0, 0.0, -11.0), bbox, Z) == pytest.approx(0.0)
        assert _axial_offset((500.0, -500.0, -11.0), bbox, Z) == pytest.approx(0.0)
        assert _axial_offset((0.0, 0.0, -1.0), bbox, Z) == pytest.approx(10.0)

    @pytest.mark.parametrize('bbox,axis', [
        (None, Z), ((0.0,) * 6, None), (None, None),
    ])
    def test_missing_inputs_give_none(self, bbox, axis):
        assert _bbox_outer_radius(bbox, axis) is None
        assert _axial_offset(ORIGIN, bbox, axis) is None


def _ring_face(outer, z):
    return {'kind': 'plane', 'normal': Z, 'point': (0.0, 0.0, z),
            'bbox': (-outer, -outer, z, outer, outer, z)}


def _band_face(radius, z_lo, z_hi):
    return {'kind': 'cylinder', 'point': (0.0, 0.0, z_lo), 'axis': Z,
            'radius': radius,
            'bbox': (-radius, -radius, z_lo, radius, radius, z_hi)}


class TestTheTermSeparatesWhatWasIndistinguishable:
    def test_coplanar_rings_of_different_radius(self):
        """turbopump_impeller's back face, in miniature: rings at one
        station differing only in how far out they reach. Before, both
        scored 0.0 and the gate refused both."""
        expected = _segment(47.5, -40.0, 70.0, -40.0)
        mine = score_match(expected, _ring_face(70.0, -40.0))
        theirs = score_match(expected, _ring_face(62.5, -40.0))
        assert mine == pytest.approx(0.0)
        assert theirs - mine >= GAP_THRESHOLD

    def test_coaxial_bands_of_equal_radius_at_different_stations(self):
        """The impeller's hub: nine r = 10 mm bands, identical in
        radius, axis and extent, differing only in position."""
        expected = _segment(10.0, -12.0, 10.0, -10.0)
        mine = score_match(expected, _band_face(10.0, -12.0, -10.0))
        theirs = score_match(expected, _band_face(10.0, -2.0, 0.0))
        assert mine == pytest.approx(0.0)
        assert theirs - mine >= GAP_THRESHOLD


#: A cylinder prediction carries ``extent`` as well, capped separately,
#: so a badly displaced band can lose that much again. Both are capped;
#: the sum is still nowhere near the bar.
EXTENT_HEADROOM = 1.0


class TestTheCapIsWhatMakesThisSafe:
    """A boolean can trim a segment. The face that survives is then
    narrower or shorter than the profile said, and it is still the right
    face — so these terms must be able to break a tie and never to
    reject a match."""

    def test_a_badly_trimmed_ring_is_still_well_inside_the_bar(self):
        expected = _segment(47.5, -40.0, 70.0, -40.0)
        trimmed = score_match(expected, _ring_face(5.0, -40.0))
        assert trimmed <= SEGMENT_PLACEMENT_CAP
        assert trimmed < ABS_THRESHOLD

    def test_a_band_at_the_far_end_of_the_part_is_too(self):
        expected = _segment(10.0, -12.0, 10.0, -10.0)
        far = score_match(expected, _band_face(10.0, 900.0, 902.0))
        assert far <= SEGMENT_PLACEMENT_CAP + EXTENT_HEADROOM
        assert far < ABS_THRESHOLD

    def test_the_cap_sits_between_the_two_thresholds(self):
        """Above the gap so a saturated wrong candidate still loses by a
        clear margin; far below the absolute bar so it can never veto a
        match that is right on everything else."""
        assert GAP_THRESHOLD < SEGMENT_PLACEMENT_CAP < ABS_THRESHOLD



class TestNothingWithoutTheKeysIsAffected:
    def test_a_prediction_that_carries_no_placement_scores_as_before(self):
        """Only ``_frustum_lateral`` emits these, so every extrude,
        cut and pattern prediction in the tree is untouched. A term that
        engaged on a missing key would silently rescore the whole
        registry."""
        plain = {'kind': 'plane', 'normal': Z, 'point': (0.0, 0.0, -40.0)}
        assert score_match(plain, _ring_face(70.0, -40.0)) == pytest.approx(
            score_match(plain, _ring_face(5.0, -40.0)))

        plain_cyl = {'kind': 'cylinder', 'point': (0.0, 0.0, -12.0),
                     'axis': Z, 'radius': 10.0}
        assert score_match(plain_cyl, _band_face(10.0, -12.0, -10.0)) == (
            pytest.approx(score_match(plain_cyl, _band_face(10.0, 90.0, 92.0))))


class TestTheGeometryItself:
    def test_a_ring_and_a_band_from_one_profile_agree_with_the_solid(self):
        """A sanity check on the frame arithmetic rather than on the
        scorer: the placement a segment predicts is where that segment
        actually is, in world coordinates, for an axis that is not +z."""
        attrs = _frustum_lateral(10.0, 4.0, 10.0, 8.0,
                                 axis_point=(1.0, 2.0, 3.0),
                                 axis=(0.0, 1.0, 0.0))
        assert attrs['axial_center'] == pytest.approx((1.0, 8.0, 3.0))
        assert math.isclose(attrs['radius'], 10.0)


class TestAnExtrudeCarriesItsPlacementToo:
    """The same two terms, one derivation over.

    ``volute_casing``'s rings are *extrudes*, not revolves, so they
    reached the scorer with no placement at all: BackRing and FrontRing
    share both radii and differ only in station, and their caps are
    coplanar rings differing only in how far they reach out. Identical
    on every other term, exactly as the revolve stacks were.
    """

    def _annular_extrude(self, r_outer=120.0, r_inner=60.0, depth=8.0,
                         offset=0.0):
        """One annular extrude, as ``expected_attrs`` reads a part."""
        from tests.test_drawing_binding_expected import (
            _MockNode, _MockPart, _MockPlane,
        )

        class _Q:
            def __init__(self, v): self.magnitude = v
            def __float__(self): return self.magnitude

        class _Pt:
            # Plain floats: the kernel's concentricity check subtracts
            # these directly, so a bare magnitude stand-in would not do.
            def __init__(self, x, y):
                self.x, self.y = x, y

        class _Circle:
            def __init__(self, r):
                self.center = _Pt(0.0, 0.0)
                self.radius = _Q(r / 1000.0)

        class _Sketch:
            def __init__(self):
                self._circles = {'outer': _Circle(r_outer),
                                 'inner': _Circle(r_inner)}

        part = _MockPart()
        part._feature_index['sk'] = _MockNode(
            name='sk', kind='sketch',
            params={'plane_obj': _MockPlane('XY', offset / 1000.0),
                    'sketch': _Sketch()})
        part.add('Ring', 'extrude', {'depth_si': depth / 1000.0,
                                     'direction': '+Z', 'sketch': 'sk'})
        return part

    def test_an_annular_wall_says_where_along_the_axis_it_sits(self):
        from kenforma.drawing.binding.expected import expected_attrs
        from tests.test_drawing_binding_expected import _MockNamedFace

        attrs = expected_attrs(_MockNamedFace('Ring.lateral_outer'),
                               self._annular_extrude(offset=42.0))
        assert attrs['kind'] == 'cylinder'
        assert attrs['axial_center'] == pytest.approx((0.0, 0.0, 46.0))

    def test_a_ring_cap_says_how_far_out_it_reaches(self):
        from kenforma.drawing.binding.expected import expected_attrs
        from tests.test_drawing_binding_expected import _MockNamedFace

        for suffix in ('top', 'bottom'):
            attrs = expected_attrs(_MockNamedFace(f'Ring.{suffix}'),
                                   self._annular_extrude())
            assert attrs['kind'] == 'plane'
            assert attrs['outer_radius'] == pytest.approx(120.0)

    def test_a_polygon_cap_says_nothing(self):
        """The discipline the helper exists for. ``outer_radius`` is
        compared against half a face's lateral bounding-box span, and
        for a disc or ring those are the same number. For a square they
        are a factor of root two apart, so emitting it would charge a
        correct match for the mismatch rather than measure anything."""
        from kenforma.drawing.binding.expected import expected_attrs
        from tests.test_drawing_binding_expected import (
            _MockNamedFace, _MockNode, _MockPart, _MockPlane,
        )

        class _Polyline:
            points_si = [(0.0, 0.0), (0.01, 0.0), (0.01, 0.01), (0.0, 0.01)]

        class _Sketch:
            _polylines = {'p': _Polyline()}

        part = _MockPart()
        part._feature_index['sk'] = _MockNode(
            name='sk', kind='sketch',
            params={'plane_obj': _MockPlane('XY', 0.0), 'sketch': _Sketch()})
        part.add('Block', 'extrude', {'depth_si': 0.005, 'direction': '+Z',
                                      'sketch': 'sk'})

        attrs = expected_attrs(_MockNamedFace('Block.top'), part)
        assert attrs['kind'] == 'plane'
        assert 'outer_radius' not in attrs
