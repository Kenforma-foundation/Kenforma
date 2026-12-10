"""
tests/test_drawing_binding_seam.py
====================================
One surface, several OCC faces: the seam-split binding rule.

A cylinder is one OCC face with a seam edge at u = 0 ≡ 2π. Cut a
keyway into it and the seam stops being interior, so OCC hands back two
faces on the same infinite cylinder whose attributes agree to the last
digit. The registry has one name for the bore. Before this rule the
matcher rejected both candidates — correctly, on its own terms: it
cannot choose between two things that are identical. There was nothing
to choose. The name means the whole bore.

This file is the *candidate* half of the rule, which needs no OCC:
grouped candidates are scored once, the representative is the largest
piece, and the group's attrs describe the group. Detection — deciding
which faces form a group — is geometry, and lives in
``tests/test_drawing_binding_seam_occ.py``. They are separate files
because a module-level ``importorskip`` skips everything after it, and
these tests should run in the sandbox where most of the binder does.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.binding.match import (
    _candidates,
    _merged_attrs,
    _representative_first,
    assign_matches,
    assign_matches_multi,
)
from kenforma.drawing.binding.occ_attrs import _surface_identity_key


def _ellipse(center=(0.0, 20.0, 0.0), major=3.25, minor=1.571,
             major_dir=(1.0, 0.0, 0.0), axis=(0.0, 0.0, 1.0)) -> dict:
    return {'kind': 'extruded_ellipse', 'center': center, 'major': major,
            'minor': minor, 'major_dir': major_dir, 'axis': axis,
            'bbox': (0, 0, 0, 1, 1, 1)}


class TestTheSurfaceIdentityKey:
    """Which faces are even *candidates* to be one surface.

    Pure dict arithmetic, so it runs without OCC — which matters,
    because this is the half of the rule that decides what the
    topology walk is allowed to consider at all.
    """

    def test_two_pieces_of_one_cylinder_share_a_key(self):
        a = _cyl(38.1, (0, 0, 0, 38.1, 38.1, 19.05))
        b = _cyl(38.1, (-38.1, -38.1, 0, 38.1, 38.1, 19.05))
        assert _surface_identity_key(a) == _surface_identity_key(b)

    def test_a_different_radius_is_a_different_surface(self):
        assert (_surface_identity_key(_cyl(38.1, (0, 0, 0, 1, 1, 1)))
                != _surface_identity_key(_cyl(26.0, (0, 0, 0, 1, 1, 1))))

    def test_an_opposite_axis_sense_is_the_same_surface(self):
        # OCC is free to hand back either sense for the same cylinder.
        a = _cyl(10.0, (0, 0, 0, 1, 1, 1))
        b = dict(a, axis=(0.0, 0.0, -1.0))
        assert _surface_identity_key(a) == _surface_identity_key(b)

    def test_two_pieces_of_one_swept_ellipse_share_a_key(self):
        assert (_surface_identity_key(_ellipse())
                == _surface_identity_key(_ellipse()))

    def test_a_rotated_ellipse_is_a_different_surface(self):
        assert (_surface_identity_key(_ellipse())
                != _surface_identity_key(_ellipse(major_dir=(0.0, 1.0, 0.0))))

    def test_an_ellipse_elsewhere_is_a_different_surface(self):
        # 24 tooth gaps around a bolt circle differ only in where they
        # are and which way they point.
        assert (_surface_identity_key(_ellipse())
                != _surface_identity_key(_ellipse(center=(0.0, -20.0, 0.0))))

    def test_an_opposite_major_direction_is_the_same_ellipse(self):
        assert (_surface_identity_key(_ellipse())
                == _surface_identity_key(_ellipse(major_dir=(-1.0, 0.0, 0.0))))

    def test_a_plane_has_no_key(self):
        # A seam belongs to a periodic surface. Two coplanar faces
        # sharing an edge are a different phenomenon.
        assert _surface_identity_key(
            {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
             'point': (0.0, 0.0, 0.0)}) is None

    def test_an_unrecognised_kind_has_no_key(self):
        assert _surface_identity_key({'kind': 'other'}) is None

    @pytest.mark.parametrize('kind', ['cylinder', 'cone', 'extruded_ellipse'])
    def test_every_periodic_kind_has_a_key(self, kind):
        attrs = {'cylinder': _cyl(1.0, (0, 0, 0, 1, 1, 1)),
                 'cone': {'kind': 'cone', 'apex': (0.0, 0.0, 0.0),
                          'axis': (0.0, 0.0, 1.0), 'half_angle': 0.3},
                 'extruded_ellipse': _ellipse()}[kind]
        assert _surface_identity_key(attrs) is not None


def _cyl(radius: float, bbox: tuple, extent: float = None) -> dict:
    attrs = {'kind': 'cylinder', 'radius': radius, 'axis': (0.0, 0.0, 1.0),
             'point': (0.0, 0.0, 0.0), 'bbox': bbox}
    if extent is not None:
        attrs['extent'] = extent
    return attrs


class TestCandidatesWithoutGroups:
    """No groups means exactly what it meant before the parameter."""

    def test_every_face_is_its_own_candidate(self):
        faces = [('a', _cyl(1.0, (0, 0, 0, 1, 1, 1))),
                 ('b', _cyl(2.0, (0, 0, 0, 2, 2, 2)))]
        assert _candidates(faces, None) == [(('a',), faces[0][1]),
                                            (('b',), faces[1][1])]

    def test_an_empty_group_list_is_the_same_as_none(self):
        faces = [('a', _cyl(1.0, (0, 0, 0, 1, 1, 1)))]
        assert _candidates(faces, []) == _candidates(faces, None)


class TestCandidatesWithGroups:
    def test_a_group_is_one_candidate(self):
        faces = [('a', _cyl(1.0, (0, 0, 0, 1, 1, 1))),
                 ('b', _cyl(1.0, (0, 0, 0, 1, 1, 1))),
                 ('c', _cyl(9.0, (0, 0, 0, 9, 9, 9)))]
        out = _candidates(faces, [(0, 1)])
        assert len(out) == 2
        assert {tuple(sorted(f for f in faces_)) for faces_, _ in out} == {
            ('a', 'b'), ('c',)}

    def test_ungrouped_faces_keep_their_place(self):
        faces = [('a', _cyl(1.0, (0, 0, 0, 1, 1, 1))),
                 ('b', _cyl(9.0, (0, 0, 0, 9, 9, 9))),
                 ('c', _cyl(1.0, (0, 0, 0, 1, 1, 1)))]
        out = _candidates(faces, [(0, 2)])
        assert [f for f, _ in out] == [('a', 'c'), ('b',)]

    def test_a_group_given_as_a_list_still_works(self):
        # The detector returns tuples; a caller writing them by hand
        # should not have to know that.
        faces = [('a', _cyl(1.0, (0, 0, 0, 1, 1, 1))),
                 ('b', _cyl(1.0, (0, 0, 0, 1, 1, 1)))]
        assert len(_candidates(faces, [[0, 1]])) == 1

    def test_three_pieces_are_still_one_candidate(self):
        faces = [('a', _cyl(1.0, (0, 0, 0, 1, 1, 1))) for _ in 'abc']
        faces = [(name, attrs) for name, (_, attrs) in zip('abc', faces)]
        out = _candidates(faces, [(0, 1, 2)])
        assert len(out) == 1
        assert len(out[0][0]) == 3


class TestTheRepresentative:
    def test_the_largest_piece_leads(self):
        small = ('small', _cyl(1.0, (0, 0, 0, 1, 1, 1)))
        big = ('big', _cyl(1.0, (0, 0, 0, 10, 10, 10)))
        assert [f for f, _ in _representative_first([small, big])] == ['big',
                                                                       'small']

    def test_a_tie_keeps_input_order(self):
        one = ('one', _cyl(1.0, (0, 0, 0, 1, 1, 1)))
        two = ('two', _cyl(1.0, (0, 0, 0, 1, 1, 1)))
        assert [f for f, _ in _representative_first([one, two])] == ['one',
                                                                     'two']

    def test_a_face_with_no_bbox_sorts_last(self):
        boxless = ('boxless', {'kind': 'cylinder', 'radius': 1.0,
                               'axis': (0.0, 0.0, 1.0), 'point': (0, 0, 0)})
        boxed = ('boxed', _cyl(1.0, (0, 0, 0, 1, 1, 1)))
        assert [f for f, _ in
                _representative_first([boxless, boxed])] == ['boxed',
                                                             'boxless']

    def test_assign_matches_returns_the_representative(self):
        expected = {'kind': 'cylinder', 'radius': 1.0, 'axis': (0.0, 0.0, 1.0),
                    'point': (0.0, 0.0, 0.0)}
        faces = [('small', _cyl(1.0, (0, 0, 0, 1, 1, 1))),
                 ('big', _cyl(1.0, (0, 0, 0, 1, 1, 10)))]
        got = assign_matches([('bore', expected)], faces, groups=[(0, 1)])
        assert got['bore'] == 'big'


class TestMergedAttrs:
    def test_the_bbox_covers_every_piece(self):
        merged = _merged_attrs([_cyl(1.0, (0, 0, 0, 1, 1, 5)),
                                _cyl(1.0, (-3, -2, 0, 0, 0, 5))])
        assert merged['bbox'] == (-3, -2, 0, 1, 1, 5)

    def test_the_surface_parameters_are_the_representative_s(self):
        merged = _merged_attrs([_cyl(7.0, (0, 0, 0, 1, 1, 1)),
                                _cyl(7.0, (0, 0, 0, 1, 1, 1))])
        assert merged['radius'] == 7.0
        assert merged['axis'] == (0.0, 0.0, 1.0)

    def test_extent_is_dropped_rather_than_summed(self):
        # The pieces of a circumferential split span the *same* axial
        # range, so summing would double it. The scorer reads a missing
        # extent as "no opinion", which is the honest answer here.
        merged = _merged_attrs([_cyl(1.0, (0, 0, 0, 1, 1, 5), extent=5.0),
                                _cyl(1.0, (0, 0, 0, 1, 1, 5), extent=5.0)])
        assert 'extent' not in merged


class TestGroupingBreaksTheDeadlock:
    """The behaviour the whole rule exists for."""

    EXPECTED = {'kind': 'cylinder', 'radius': 38.1, 'axis': (0.0, 0.0, 1.0),
                'point': (0.0, 0.0, 0.0)}

    def _split_bore(self) -> list:
        # Two pieces of one cylinder: identical surface, different spans.
        return [('quarter', _cyl(38.1, (0, 0, 0, 38.1, 38.1, 19.05))),
                ('rest', _cyl(38.1, (-38.1, -38.1, 0, 38.1, 38.1, 19.05)))]

    def test_ungrouped_the_name_binds_nothing(self):
        # Not a bug being pinned — this is the gap test working. Two
        # identical candidates are two the matcher cannot choose between.
        assert assign_matches([('bore', self.EXPECTED)],
                              self._split_bore()) == {}

    def test_grouped_the_name_binds_the_surface(self):
        got = assign_matches_multi([('bore', self.EXPECTED)],
                                   self._split_bore(), groups=[(0, 1)])
        assert set(got['bore']) == {'quarter', 'rest'}

    def test_the_multi_form_agrees_with_the_single_form(self):
        args = ([('bore', self.EXPECTED)], self._split_bore())
        single = assign_matches(*args, groups=[(0, 1)])
        multi = assign_matches_multi(*args, groups=[(0, 1)])
        assert single['bore'] == multi['bore'][0]

    def test_an_unsplit_face_comes_back_as_a_one_tuple(self):
        faces = [('bore', _cyl(38.1, (0, 0, 0, 38.1, 38.1, 19.05)))]
        got = assign_matches_multi([('bore', self.EXPECTED)], faces)
        assert got['bore'] == ('bore',)

    def test_grouping_does_not_let_a_bad_match_through(self):
        # The absolute threshold still applies to a group: merging says
        # "these are one thing", not "score this one leniently".
        wrong = {'kind': 'cylinder', 'radius': 1.0, 'axis': (0.0, 0.0, 1.0),
                 'point': (0.0, 0.0, 500.0)}
        assert assign_matches([('bore', wrong)], self._split_bore(),
                              groups=[(0, 1)]) == {}

    def test_two_names_still_cannot_share_one_surface(self):
        faces = self._split_bore()
        got = assign_matches_multi(
            [('bore', self.EXPECTED), ('other', dict(self.EXPECTED))],
            faces, groups=[(0, 1)])
        assert len(got) == 1
