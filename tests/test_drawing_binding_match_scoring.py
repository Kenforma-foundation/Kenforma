"""
tests/test_drawing_binding_match_scoring.py
============================================
Tests for the scoring terms ``kenforma.drawing.binding.match`` gained
alongside cylindrical prediction: tolerance-banded cylinder scoring,
the capped axial-extent tiebreaker, the on-face bounding-box test, and
one-name-per-face assignment.

Pure Python; no OCC. ``tests/test_drawing_binding_match.py`` covers the
scorer's original terms.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.autodim._catalog import (
    AXIS_PARALLEL_DOT,
    RADIUS_TOLERANCE_MM,
)
from kenforma.drawing.binding.match import (
    ABS_THRESHOLD,
    BBOX_PAD_MM,
    CONE_ANGLE_WEIGHT,
    EXTENT_TIEBREAK_CAP,
    GAP_THRESHOLD,
    _axis_disagreement,
    _bbox_extent_along_axis,
    _distance_outside_bbox,
    assign_matches,
    assign_matches_multi,
    score_match,
)


def _cyl(radius=5.0, axis=(0.0, 0.0, 1.0), point=(0.0, 0.0, 0.0), **extra):
    return dict(kind='cylinder', radius=radius, axis=axis, point=point, **extra)


def _plane(normal=(0.0, 0.0, 1.0), point=(0.0, 0.0, 0.0), **extra):
    return dict(kind='plane', normal=normal, point=point, **extra)


def _cone(apex=(0.0, 0.0, 100.0), axis=(0.0, 0.0, 1.0), half_angle=0.1, **extra):
    return dict(kind='cone', apex=apex, axis=axis, half_angle=half_angle, **extra)


class _NF:
    def __init__(self, name):
        self.identifier = name

    def __repr__(self):
        return f'<{self.identifier}>'


# ── Cylinder radius, banded by the catalog's tolerance ───────────────────────

class TestCylinderRadiusTolerance:
    def test_radius_within_tolerance_costs_nothing(self):
        # The feature catalog groups radii this close as one feature, so
        # the scorer must not charge for OCC's boolean noise either.
        noise = RADIUS_TOLERANCE_MM / 2
        assert score_match(_cyl(radius=5.0),
                           _cyl(radius=5.0 + noise)) == pytest.approx(0.0)

    def test_radius_outside_tolerance_is_charged(self):
        assert score_match(_cyl(radius=5.0), _cyl(radius=5.1)) > 0.0

    def test_a_wrong_size_hole_is_pushed_past_the_confidence_bar(self):
        # A 2 mm radius error is a different hole, not a noisy match.
        assert score_match(_cyl(radius=5.0), _cyl(radius=7.0)) > ABS_THRESHOLD


class TestCylinderAxisSense:
    def test_antiparallel_axis_is_the_same_axis(self):
        assert score_match(_cyl(axis=(0.0, 0.0, 1.0)),
                           _cyl(axis=(0.0, 0.0, -1.0))) == pytest.approx(0.0)

    def test_axis_parallel_within_tolerance_costs_nothing(self):
        # Just inside AXIS_PARALLEL_DOT: same axis, floating-point drift.
        tilt = (0.0, 0.001, 0.9999995)
        actual = _cyl(axis=tilt)
        assert abs(tilt[2]) >= AXIS_PARALLEL_DOT
        assert score_match(_cyl(), actual) == pytest.approx(0.0)

    def test_a_genuinely_different_axis_is_charged(self):
        assert score_match(_cyl(axis=(0.0, 0.0, 1.0)),
                           _cyl(axis=(0.0, 1.0, 0.0))) > 0.0


# ── Axial extent: a tiebreaker, never a veto ─────────────────────────────────

class TestExtentTiebreak:
    def test_matching_extent_costs_nothing(self):
        actual = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 10.0))
        assert score_match(_cyl(extent=10.0), actual) == pytest.approx(0.0)

    def test_differing_extent_separates_two_coaxial_cylinders(self):
        short = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 2.0))
        tall = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 10.0))
        expected = _cyl(extent=10.0)
        gap = score_match(expected, short) - score_match(expected, tall)
        assert gap >= GAP_THRESHOLD

    def test_extent_never_exceeds_its_cap(self):
        # A cut is routinely authored to over-pierce, so its predicted
        # extent can be far longer than the face that survives. That
        # must not veto an otherwise-perfect match.
        actual = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 1.0))
        assert score_match(_cyl(extent=500.0), actual) == pytest.approx(
            EXTENT_TIEBREAK_CAP)

    def test_a_huge_extent_error_still_leaves_the_match_confident(self):
        actual = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 1.0))
        assert score_match(_cyl(extent=500.0), actual) < ABS_THRESHOLD

    def test_no_extent_predicted_means_no_extent_term(self):
        actual = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 999.0))
        assert score_match(_cyl(), actual) == pytest.approx(0.0)

    def test_no_bbox_available_means_no_extent_term(self):
        assert score_match(_cyl(extent=10.0), _cyl()) == pytest.approx(0.0)


class TestBboxExtentAlongAxis:
    def test_measures_along_z(self):
        assert _bbox_extent_along_axis(
            (0.0, 0.0, 2.0, 1.0, 1.0, 9.0), (0.0, 0.0, 1.0)) == pytest.approx(7.0)

    def test_measures_along_a_negative_axis(self):
        assert _bbox_extent_along_axis(
            (0.0, 0.0, 2.0, 1.0, 1.0, 9.0), (0.0, 0.0, -1.0)) == pytest.approx(7.0)

    def test_declines_an_off_axis_direction(self):
        # An axis-aligned box over-states the extent along a diagonal,
        # and a wrong number is worse than none.
        assert _bbox_extent_along_axis(
            (0.0, 0.0, 0.0, 1.0, 1.0, 1.0), (0.577, 0.577, 0.577)) is None

    def test_declines_a_missing_bbox(self):
        assert _bbox_extent_along_axis(None, (0.0, 0.0, 1.0)) is None


# ── The on-face test ─────────────────────────────────────────────────────────

class TestDistanceOutsideBbox:
    BOX = (0.0, 0.0, 0.0, 10.0, 10.0, 10.0)

    def test_inside_is_zero(self):
        assert _distance_outside_bbox((5.0, 5.0, 5.0), self.BOX) == 0.0

    def test_on_the_face_is_zero(self):
        assert _distance_outside_bbox((0.0, 5.0, 5.0), self.BOX) == 0.0

    def test_within_the_pad_is_zero(self):
        assert _distance_outside_bbox(
            (-BBOX_PAD_MM / 2, 5.0, 5.0), self.BOX) == 0.0

    def test_outside_measures_the_gap_past_the_pad(self):
        assert _distance_outside_bbox((-5.0, 5.0, 5.0), self.BOX) == pytest.approx(
            5.0 - BBOX_PAD_MM)

    def test_outside_in_two_axes_measures_euclidean(self):
        d = _distance_outside_bbox((-3.0 - BBOX_PAD_MM, -4.0 - BBOX_PAD_MM, 5.0),
                                   self.BOX)
        assert d == pytest.approx(5.0)

    def test_missing_bbox_is_zero(self):
        assert _distance_outside_bbox((100.0, 100.0, 100.0), None) == 0.0


class TestOnFaceTestInScoring:
    def test_coplanar_faces_are_told_apart_by_position(self):
        # Both candidates are the same infinite plane (z = 0, +z normal).
        # Only the box says which one the predicted point is actually on.
        expected = _plane(point=(20.0, 0.0, 0.0))
        near = _plane(bbox=(15.0, -5.0, 0.0, 25.0, 5.0, 0.0))
        far = _plane(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 0.0))
        assert score_match(expected, near) == pytest.approx(0.0)
        assert score_match(expected, far) - score_match(expected, near) \
            >= GAP_THRESHOLD

    def test_a_predicted_face_outside_the_material_is_rejected(self):
        # A through-cut's phantom floor is coplanar with the host's real
        # underside but nowhere near it.
        expected = _plane(point=(67.0, 67.0, -24.8))
        host_underside = _plane(point=(0.0, 0.0, -24.8),
                                bbox=(-114.0, -114.0, -24.8, 114.0, 114.0, -24.8))
        assert score_match(expected, host_underside) == pytest.approx(0.0)
        outside = _plane(point=(0.0, 0.0, -24.8),
                         bbox=(-10.0, -10.0, -24.8, 10.0, 10.0, -24.8))
        assert score_match(expected, outside) > ABS_THRESHOLD

    def test_cylinders_are_not_charged_for_their_anchor(self):
        # A cylinder's predicted anchor is deliberately just "somewhere
        # on the axis", often the sketch plane above the material.
        expected = _cyl(point=(0.0, 0.0, 50.0))
        actual = _cyl(bbox=(-5.0, -5.0, 0.0, 5.0, 5.0, 10.0))
        assert score_match(expected, actual) == pytest.approx(0.0)


# ── One OCC face, one name ───────────────────────────────────────────────────

class TestExclusiveAssignment:
    def test_the_closest_claimant_keeps_a_contested_face(self):
        target = object()
        decoy = object()
        near = _NF('near')
        far = _NF('far')
        result = assign_matches(
            [(near, _cyl(radius=5.0)), (far, _cyl(radius=5.02))],
            [(target, _cyl(radius=5.0)), (decoy, _plane())],
        )
        assert result == {near: target}

    def test_losers_are_omitted_not_misassigned(self):
        target = object()
        winner, loser = _NF('winner'), _NF('loser')
        result = assign_matches(
            [(winner, _cyl(radius=5.0)), (loser, _cyl(radius=5.05))],
            [(target, _cyl(radius=5.0))],
        )
        assert list(result) == [winner]

    def test_distinct_faces_are_all_kept(self):
        a_face, b_face = object(), object()
        a, b = _NF('a'), _NF('b')
        result = assign_matches(
            [(a, _cyl(radius=5.0)), (b, _cyl(radius=20.0))],
            [(a_face, _cyl(radius=5.0)), (b_face, _cyl(radius=20.0))],
        )
        assert result == {a: a_face, b: b_face}

    def test_no_occ_face_is_awarded_twice(self):
        faces = [object() for _ in range(3)]
        names = [_NF(f'n{i}') for i in range(6)]
        result = assign_matches(
            [(nf, _cyl(radius=5.0 + i * 0.01)) for i, nf in enumerate(names)],
            [(f, _cyl(radius=5.0 + i * 3.0)) for i, f in enumerate(faces)],
        )
        targets = [id(v) for v in result.values()]
        assert len(targets) == len(set(targets))

    def test_a_role_shares_the_face_it_sits_on(self):
        """``Tap.bore`` and ``Tap.wall`` predict the same cylinder.

        Exclusive assignment would pick one and leave a drawing that
        named the role unbound. ``alongside`` is the mark that they
        are the same surface, so both keep it.
        """
        face = object()
        wall, bore = _NF('Tap.wall'), _NF('Tap.bore')
        result = assign_matches(
            [(wall, _cyl()), (bore, _cyl(alongside=True))],
            [(face, _cyl())],
        )
        assert result == {wall: face, bore: face}

    def test_the_hlr_invert_keeps_the_role_that_sorts_first(self):
        """``.bore`` < ``.wall`` in identifier order.

        ``active_faces()`` sorts that way, so the invert that polyline
        binning uses keeps the role and drops the geometric name.
        ViewCircle asked for ``.wall`` and skipped. Both names own the
        cylinder; ``occ_faces_by_assigned_name`` has to keep both.
        """
        from kenforma.drawing.binding.match import assign_matches_multi
        from kenforma.drawing.view._hidden_line import (
            alongside_bound_occ_face,
            alongside_bound_value,
            invert_face_assignments,
            occ_faces_by_assigned_name,
        )

        face = object()
        # Same order active_faces() hands the matcher.
        bore, wall = _NF('Clearance.bore'), _NF('Clearance.wall')
        assigned = assign_matches_multi(
            [(bore, _cyl(alongside=True)), (wall, _cyl())],
            [(face, _cyl())],
        )
        assert assigned[bore] == (face,)
        assert assigned[wall] == (face,)

        invert = invert_face_assignments(assigned, [face])
        assert invert == [(face, bore)]

        by_name = occ_faces_by_assigned_name(assigned)
        assert by_name[wall] is face
        assert by_name[bore] is face

        assert alongside_bound_occ_face({bore: face}, wall) is face
        assert alongside_bound_occ_face({wall: face}, bore) is face
        assert alongside_bound_occ_face({wall: face}, wall) is None
        assert alongside_bound_value({bore: ['pl']}, wall) == ['pl']
        assert alongside_bound_value({wall: ['pl']}, wall) is None

    def test_a_deprecated_lateral_stays_exclusive(self):
        """``.lateral`` vs ``.lateral_N`` is not a role pair.

        Both predict the widest segment; exactly one keeps the face.
        Sharing them would be the flange's ``Flange.lateral`` /
        ``Flange.lateral_6`` both binding, which
        ``test_the_deprecated_alias_still_binds_alongside_its_index``
        forbids.
        """
        face = object()
        result = assign_matches(
            [(_NF('Flange.lateral'), _cyl()),
             (_NF('Flange.lateral_6'), _cyl())],
            [(face, _cyl())],
        )
        assert len(result) == 1
        assert list(result.values()) == [face]

    def test_a_role_tie_binds_one_geometric_claimant(self):
        """Two laterals plus a role, all at the same score: one geometric.

        The second-pass share is for roles only. ``.lateral`` vs
        ``.lateral_N`` still loses one name. Claimants are already
        score-sorted with a stable key, so the first geometric in the
        input list is the closest claimant among equal scores.
        """
        face = object()
        lateral = _NF('FaceGroove.lateral')
        lateral_1 = _NF('FaceGroove.lateral_1')
        floor = _NF('FaceGroove.groove_floor')
        assigned = assign_matches_multi(
            [(floor, _cyl(alongside=True)),
             (lateral, _cyl()),
             (lateral_1, _cyl())],
            [(face, _cyl())],
        )
        assert list(assigned) == [floor, lateral]
        assert assigned[floor] == (face,)
        assert assigned[lateral] == (face,)
        assert lateral_1 not in assigned


# ── Cones ────────────────────────────────────────────────────────────────────

class TestConeScoring:
    def test_an_exact_cone_scores_zero(self):
        assert score_match(_cone(), _cone()) == pytest.approx(0.0)

    def test_a_cone_never_matches_a_cylinder(self):
        assert score_match(_cone(), _cyl()) == float('inf')

    def test_apex_distance_separates_two_coaxial_cones(self):
        # pipe_reducer's taper and its bore are coaxial and similar in
        # angle; their apexes are 172 mm apart, which is what tells them
        # apart. Before cones were scored at all, this pair tied at zero.
        taper = _cone(apex=(0.0, 0.0, 469.9), half_angle=-0.067753)
        bore = _cone(apex=(0.0, 0.0, 642.078), half_angle=-0.040781)
        assert score_match(taper, taper) == pytest.approx(0.0)
        assert score_match(taper, bore) - score_match(taper, taper) \
            >= GAP_THRESHOLD

    def test_half_angle_magnitude_is_what_counts(self):
        # gp_Cone signs SemiAngle by whether the radius grows along the
        # axis; the apex already carries that, so a sign flip alone must
        # not be charged.
        assert score_match(_cone(half_angle=0.1),
                           _cone(half_angle=-0.1)) == pytest.approx(0.0)

    def test_a_different_half_angle_is_charged(self):
        assert score_match(_cone(half_angle=0.1),
                           _cone(half_angle=0.2)) == pytest.approx(
                               0.1 * CONE_ANGLE_WEIGHT)

    def test_an_antiparallel_axis_is_the_same_axis(self):
        assert score_match(_cone(axis=(0.0, 0.0, 1.0)),
                           _cone(axis=(0.0, 0.0, -1.0))) == pytest.approx(0.0)

    def test_a_perpendicular_axis_is_charged(self):
        assert score_match(_cone(axis=(0.0, 0.0, 1.0)),
                           _cone(axis=(1.0, 0.0, 0.0))) > 0.0

    def test_a_missing_apex_on_either_side_is_not_charged(self):
        bare = {'kind': 'cone', 'axis': (0.0, 0.0, 1.0), 'half_angle': 0.1}
        assert score_match(bare, _cone()) == pytest.approx(0.0)


class TestAxisDisagreement:
    def test_identical_axes_agree(self):
        assert _axis_disagreement((0.0, 0.0, 1.0), (0.0, 0.0, 1.0)) == 0.0

    def test_antiparallel_axes_agree(self):
        assert _axis_disagreement((0.0, 0.0, 1.0), (0.0, 0.0, -1.0)) == 0.0

    def test_within_the_catalogs_tolerance_agrees(self):
        assert _axis_disagreement((0.0, 0.0, 1.0),
                                  (0.0, 0.001, 0.9999995)) == 0.0

    def test_perpendicular_axes_disagree_fully(self):
        assert _axis_disagreement((0.0, 0.0, 1.0),
                                  (1.0, 0.0, 0.0)) == pytest.approx(1.0)

    def test_a_missing_axis_is_not_charged(self):
        assert _axis_disagreement(None, (0.0, 0.0, 1.0)) == 0.0
        assert _axis_disagreement((0.0, 0.0, 1.0), None) == 0.0
