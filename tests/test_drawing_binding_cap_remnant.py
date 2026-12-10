"""
tests/test_drawing_binding_cap_remnant.py
========================================
Boolean-split circular extrude cap: one name, two coplanar remnants.

A host that cuts through a disc (the starfighter hinge boss through
the wing panel) leaves two pieces of the start cap. Each remnant's
bbox misses the predicted centre, so they score identically and the
gap gate refuses both. The name means the whole cap — D1 already lets
one name own several faces — and ``_with_plane_cap_remnants`` unions
them for that prediction.

This file is the candidate half: synthetic attrs, no OCC. The shipped
wing is ``tests/test_drawing_binding_cap_remnant_occ.py``.

What it must refuse, each against a real part the rule without it
gets wrong:

- no ``outer_radius`` — volute ``ScrollBody.bottom`` is two coplanar
  undersides, not a split cap;
- the predicted point already on a piece — that piece *is* the cap
  (InletEye's centre on the fused z = 0 face);
- a coplanar neighbour outside the predicted circle — a wing-tip
  rib is not the boss cap.
"""

from __future__ import annotations

from dataclasses import dataclass

import pytest

from kenforma.drawing.binding.match import (
    _bbox_contained,
    _on_predicted_plane,
    _predicted_circle_aabb,
    _with_plane_cap_remnants,
    assign_matches,
    assign_matches_multi,
)


@dataclass
class _NF:
    identifier: str

    def __hash__(self):
        return hash(self.identifier)


# Numbers from the measured starfighter_wing Boss.bottom split.
# Two proud remnants, panel occupying y = 0 .. 13.97, centre in the gap.
_POINT = (22.86, 6.985, -45.72)
_NORMAL = (0.0, 0.0, -1.0)
_RADIUS = 20.32
_EXPECTED = {
    'kind': 'plane',
    'normal': _NORMAL,
    'point': _POINT,
    'outer_radius': _RADIUS,
}
_BELOW = {
    'kind': 'plane',
    'normal': _NORMAL,
    'point': _POINT,
    'bbox': (3.778, -13.335, -45.720, 41.942, 0.0, -45.720),
}
_ABOVE = {
    'kind': 'plane',
    'normal': _NORMAL,
    'point': _POINT,
    'bbox': (3.778, 13.970, -45.720, 41.942, 27.305, -45.720),
}


class TestPredictedCircleAabb:
    def test_z_normal_disc_spans_xy(self):
        box = _predicted_circle_aabb((0.0, 0.0, 5.0), (0.0, 0.0, 1.0), 10.0,
                                     pad=0.0)
        assert box == pytest.approx((-10.0, -10.0, 5.0, 10.0, 10.0, 5.0))

    def test_pad_inflates_every_axis(self):
        box = _predicted_circle_aabb((0.0, 0.0, 0.0), (0.0, 0.0, 1.0), 10.0,
                                     pad=0.5)
        assert box == pytest.approx((-10.5, -10.5, -0.5, 10.5, 10.5, 0.5))


class TestBboxContained:
    def test_equal_boxes_are_contained(self):
        box = (0.0, 0.0, 0.0, 1.0, 1.0, 1.0)
        assert _bbox_contained(box, box)

    def test_a_larger_box_is_not_inside_a_smaller_one(self):
        assert not _bbox_contained(
            (0.0, 0.0, 0.0, 10.0, 10.0, 0.0),
            (0.0, 0.0, 0.0, 1.0, 1.0, 0.0),
        )


class TestOnPredictedPlane:
    def test_same_plane(self):
        assert _on_predicted_plane(_EXPECTED, _BELOW)

    def test_antiparallel_normal_is_the_same_plane(self):
        flipped = dict(_BELOW, normal=(0.0, 0.0, 1.0))
        assert _on_predicted_plane(_EXPECTED, flipped)

    def test_a_parallel_plane_elsewhere_is_not(self):
        shifted = dict(_BELOW, point=(22.86, 6.985, 0.0))
        assert not _on_predicted_plane(_EXPECTED, shifted)


class TestCapRemnantUnion:
    def test_two_gap_pieces_become_one_candidate(self):
        these = _with_plane_cap_remnants(
            _EXPECTED, [(('below',), _BELOW), (('above',), _ABOVE)])
        assert len(these) == 1
        faces, attrs = these[0]
        assert set(faces) == {'below', 'above'}
        assert attrs['bbox'][1] == pytest.approx(-13.335)
        assert attrs['bbox'][4] == pytest.approx(27.305)

    def test_the_name_binds_both_pieces(self):
        nf = _NF('Boss.bottom')
        result = assign_matches_multi(
            [(nf, _EXPECTED)],
            [('below', _BELOW), ('above', _ABOVE)],
        )
        assert set(result[nf]) == {'below', 'above'}

    def test_assign_matches_returns_the_representative(self):
        nf = _NF('Boss.bottom')
        result = assign_matches(
            [(nf, _EXPECTED)],
            [('below', _BELOW), ('above', _ABOVE)],
        )
        # Equal-span remnants keep input order; the representative
        # is whichever piece _representative_first puts first.
        assert result[nf] in ('below', 'above')

    def test_without_outer_radius_the_rule_does_not_fire(self):
        """Polygon caps stay silent — volute ScrollBody is this."""
        nf = _NF('ScrollBody.bottom')
        expected = {'kind': 'plane', 'normal': _NORMAL, 'point': _POINT}
        result = assign_matches(
            [(nf, expected)],
            [('below', _BELOW), ('above', _ABOVE)],
        )
        assert result == {}

    def test_a_piece_that_already_owns_the_centre_is_left_alone(self):
        """InletEye: the predicted point sits on a fused underside."""
        nf = _NF('InletEye.bottom')
        owned = {
            'kind': 'plane',
            'normal': _NORMAL,
            'point': _POINT,
            'bbox': (2.54, -13.335, -45.720, 43.18, 27.305, -45.720),
        }
        neighbour = dict(_ABOVE)
        result = assign_matches(
            [(nf, _EXPECTED)],
            [('owned', owned), ('neighbour', neighbour)],
        )
        assert result == {nf: 'owned'}

    def test_a_coplanar_face_outside_the_circle_is_not_grouped(self):
        """A wing-tip rib at the same station is not the boss cap."""
        far = {
            'kind': 'plane',
            'normal': _NORMAL,
            'point': (400.0, 0.0, -45.72),
            'bbox': (390.0, -1.0, -45.720, 410.0, 15.0, -45.720),
        }
        these = _with_plane_cap_remnants(
            _EXPECTED, [(('below',), _BELOW), (('far',), far)])
        assert len(these) == 2

    def test_a_single_remnant_does_not_invent_a_group(self):
        these = _with_plane_cap_remnants(
            _EXPECTED, [(('below',), _BELOW)])
        assert these == [(('below',), _BELOW)]

    def test_same_side_partner_shares_the_bound_face(self):
        """ScrollBody never clears the gap gate (two coplanar
        candidates, no outer_radius). FrontRing does. The third
        pass shares the face the partner won."""
        ring = _NF('FrontRing.bottom')
        scroll = _NF('ScrollBody.bottom')
        fused = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (-120.0, -120.0, 0.0, 120.0, 120.0, 0.0),
        }
        other = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (-10.0, -10.0, 0.0, 10.0, 10.0, 0.0),
        }
        result = assign_matches_multi(
            [(ring, {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                     'point': (0.0, 0.0, 0.0), 'outer_radius': 120.0,
                     'alongside': True,
                     'same_side_partner': 'ScrollBody.bottom'}),
             (scroll, {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                       'point': (0.0, 0.0, 0.0),
                       'alongside': True,
                       'same_side_partner': 'FrontRing.bottom'})],
            [('fused', fused), ('other', other)],
        )
        assert result[ring] == ('fused',)
        assert result[scroll] == ('fused',)

    def test_an_unrelated_off_plane_face_stays_a_candidate(self):
        other = {
            'kind': 'plane',
            'normal': (0.0, 1.0, 0.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (0.0, 0.0, 0.0, 1.0, 0.0, 1.0),
        }
        these = _with_plane_cap_remnants(
            _EXPECTED,
            [(('below',), _BELOW), (('above',), _ABOVE), (('other',), other)],
        )
        kinds = [attrs['normal'] for _, attrs in these]
        assert (0.0, 1.0, 0.0) in kinds
        assert len(these) == 2
