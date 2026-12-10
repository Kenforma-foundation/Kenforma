"""
tests/test_drawing_binding_split_faces.py
========================================
Same-surface remnants of one predicted face bind together.

A boolean can leave one NamedFace as several OCC faces on the same
infinite surface: two coaxial bands of a cylinder after a host
swallows the middle, or a plane split at a boss footprint. Each
piece scores the same and the gap gate refuses both.
``_with_extent_split_pieces`` unions those pieces when each one
sits inside the predicted extent (cylinder) or region (plane).

Negative cases — #2819 item 1 — must not join, and must not bind:

- a disjoint coplanar face that merely contains the predicted point;
- a coaxial cylinder of a different radius;
- a coaxial band outside the predicted axial extent.

ACTIVE wins a shared face over INTERIOR / REMOVED. Synthetic attrs;
no OCC. The 18c solids are ``tests/test_propagation_boolean_occ.py``.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum

import pytest

from kenforma.drawing.binding.match import (
    GROUPING_AXIS_DOT,
    _MEMO_MISS,
    _match_cache,
    _memo_get,
    _memo_put,
    _pop_match_caches,
    _predicted_cylinder_aabb,
    _predicted_region_aabb,
    _push_match_caches,
    _representative_first,
    _scaled_pad_mm,
    _with_extent_split_pieces,
    assign_matches,
    assign_matches_multi,
)


@dataclass
class _NF:
    identifier: str
    status: object = None

    def __hash__(self):
        return hash(self.identifier)


class _Status(Enum):
    ACTIVE = 'active'
    INTERIOR = 'interior'
    REMOVED = 'removed'


# Pin.lateral after union with a 20 mm host: two r = 5 bands,
# predicted as one 30 mm cylinder from z = -5.
_CYL_EXPECTED = {
    'kind': 'cylinder',
    'point': (0.0, 0.0, -5.0),
    'axis': (0.0, 0.0, 1.0),
    'radius': 5.0,
    'extent': 30.0,
}
_BAND_LOW = {
    'kind': 'cylinder',
    'point': (0.0, 0.0, -5.0),
    'axis': (0.0, 0.0, -1.0),
    'radius': 5.0,
    'bbox': (-5.0, -5.0, -5.0, 5.0, 5.0, 0.0),
}
_BAND_HIGH = {
    'kind': 'cylinder',
    'point': (0.0, 0.0, -5.0),
    'axis': (0.0, 0.0, -1.0),
    'radius': 5.0,
    'bbox': (-5.0, -5.0, 20.0, 5.0, 5.0, 25.0),
}
_BAND_OUTSIDE = {
    'kind': 'cylinder',
    'point': (0.0, 0.0, 40.0),
    'axis': (0.0, 0.0, -1.0),
    'radius': 5.0,
    'bbox': (-5.0, -5.0, 40.0, 5.0, 5.0, 45.0),
}
_BAND_FAT = {
    'kind': 'cylinder',
    'point': (0.0, 0.0, -5.0),
    'axis': (0.0, 0.0, -1.0),
    'radius': 10.0,
    'bbox': (-10.0, -10.0, -5.0, 10.0, 10.0, 0.0),
}

# Pad.top after a coplanar difference: 10×10 split at a 6×6 footprint.
_PLANE_POLY = (
    (0.0, 0.0, 8.0), (10.0, 0.0, 8.0),
    (10.0, 10.0, 8.0), (0.0, 10.0, 8.0),
)
_PLANE_EXPECTED = {
    'kind': 'plane',
    'normal': (0.0, 0.0, 1.0),
    'point': (5.0, 5.0, 8.0),
    'region_bbox': (0.0, 0.0, 8.0, 10.0, 10.0, 8.0),
    'region_polygon': _PLANE_POLY,
}
_ANNULUS = {
    'kind': 'plane',
    'normal': (0.0, 0.0, 1.0),
    'point': (5.0, 5.0, 8.0),
    'bbox': (0.0, 0.0, 8.0, 10.0, 10.0, 8.0),
}
_INNER = {
    'kind': 'plane',
    'normal': (0.0, 0.0, 1.0),
    'point': (5.0, 5.0, 8.0),
    'bbox': (2.0, 2.0, 8.0, 8.0, 8.0, 8.0),
}
_DISJOINT = {
    'kind': 'plane',
    'normal': (0.0, 0.0, 1.0),
    'point': (100.0, 5.0, 8.0),
    'bbox': (90.0, 0.0, 8.0, 110.0, 10.0, 8.0),
}
_LARGE_COPLANAR = {
    'kind': 'plane',
    'normal': (0.0, 0.0, 1.0),
    'point': (5.0, 5.0, 8.0),
    'bbox': (-50.0, -50.0, 8.0, 50.0, 50.0, 8.0),
}


class TestPredictedRegionAabb:
    def test_cylinder_spans_the_tool_length(self):
        box = _predicted_cylinder_aabb(_CYL_EXPECTED, pad=0.0)
        assert box == pytest.approx((-5.0, -5.0, -5.0, 5.0, 5.0, 25.0))

    def test_plane_uses_region_bbox(self):
        box = _predicted_region_aabb(_PLANE_EXPECTED, pad=0.0)
        assert box == pytest.approx((0.0, 0.0, 8.0, 10.0, 10.0, 8.0))

    def test_a_cylinder_without_extent_has_no_region(self):
        e = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
             'axis': (0.0, 0.0, 1.0), 'radius': 5.0}
        assert _predicted_region_aabb(e) is None


class TestExtentSplitCylinder:
    def test_two_bands_inside_the_extent_become_one_candidate(self):
        these = _with_extent_split_pieces(
            _CYL_EXPECTED, [(('low',), _BAND_LOW), (('high',), _BAND_HIGH)])
        assert len(these) == 1
        faces, _attrs = these[0]
        assert set(faces) == {'low', 'high'}

    def test_the_name_binds_both_bands(self):
        nf = _NF('Pin.lateral')
        result = assign_matches_multi(
            [(nf, _CYL_EXPECTED)],
            [('low', _BAND_LOW), ('high', _BAND_HIGH)],
        )
        assert set(result[nf]) == {'low', 'high'}

    def test_a_different_radius_does_not_join_or_bind(self):
        these = _with_extent_split_pieces(
            _CYL_EXPECTED,
            [(('low',), _BAND_LOW), (('fat',), _BAND_FAT)],
        )
        assert len(these) == 2
        nf = _NF('Pin.lateral')
        result = assign_matches(
            [(nf, _CYL_EXPECTED)],
            [('low', _BAND_LOW), ('fat', _BAND_FAT)],
        )
        assert result.get(nf) != 'fat'
        multi = assign_matches_multi(
            [(nf, _CYL_EXPECTED)],
            [('low', _BAND_LOW), ('high', _BAND_HIGH), ('fat', _BAND_FAT)],
        )
        assert 'fat' not in multi[nf]
        assert set(multi[nf]) == {'low', 'high'}

    def test_a_band_outside_the_extent_does_not_join_or_bind(self):
        these = _with_extent_split_pieces(
            _CYL_EXPECTED,
            [(('low',), _BAND_LOW), (('out',), _BAND_OUTSIDE)],
        )
        assert len(these) == 2
        nf = _NF('Pin.lateral')
        multi = assign_matches_multi(
            [(nf, _CYL_EXPECTED)],
            [('low', _BAND_LOW), ('high', _BAND_HIGH),
             ('out', _BAND_OUTSIDE)],
        )
        assert 'out' not in multi[nf]
        assert set(multi[nf]) == {'low', 'high'}

    def test_without_extent_two_bands_stay_ambiguous(self):
        """chain_segments owns the no-extent case; this rule stays silent."""
        e = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
             'axis': (1.0, 0.0, 0.0), 'radius': 6.35}
        a0 = {'kind': 'cylinder', 'point': (0.0, 0.0, 0.0),
              'axis': (1.0, 0.0, 0.0), 'radius': 6.35,
              'bbox': (0.0, -6.35, -6.35, 25.4, 6.35, 6.35)}
        a1 = {'kind': 'cylinder', 'point': (50.0, 0.0, 0.0),
              'axis': (1.0, 0.0, 0.0), 'radius': 6.35,
              'bbox': (50.0, -6.35, -6.35, 75.4, 6.35, 6.35)}
        assert assign_matches([(_NF('Bend.lateral'), e)],
                              [('a', a0), ('b', a1)]) == {}


class TestExtentSplitPlane:
    def test_two_coplanar_pieces_inside_the_region_bind(self):
        nf = _NF('Pad.top')
        result = assign_matches_multi(
            [(nf, _PLANE_EXPECTED)],
            [('annulus', _ANNULUS), ('inner', _INNER)],
        )
        assert set(result[nf]) == {'annulus', 'inner'}

    def test_a_disjoint_coplanar_face_does_not_join_or_bind(self):
        these = _with_extent_split_pieces(
            _PLANE_EXPECTED,
            [(('annulus',), _ANNULUS), (('far',), _DISJOINT)],
        )
        assert not any('annulus' in faces and 'far' in faces
                       for faces, _ in these)
        nf = _NF('Pad.top')
        multi = assign_matches_multi(
            [(nf, _PLANE_EXPECTED)],
            [('annulus', _ANNULUS), ('inner', _INNER),
             ('far', _DISJOINT)],
        )
        assert 'far' not in multi[nf]
        assert set(multi[nf]) == {'annulus', 'inner'}

    def test_a_larger_coplanar_face_that_contains_the_point_does_not_join(self):
        these = _with_extent_split_pieces(
            _PLANE_EXPECTED,
            [(('annulus',), _ANNULUS), (('huge',), _LARGE_COPLANAR)],
        )
        assert not any('annulus' in faces and 'huge' in faces
                       for faces, _ in these)
        nf = _NF('Pad.top')
        multi = assign_matches_multi(
            [(nf, _PLANE_EXPECTED)],
            [('annulus', _ANNULUS), ('inner', _INNER),
             ('huge', _LARGE_COPLANAR)],
        )
        assert nf not in multi or 'huge' not in multi[nf]


class TestPolygonCapRegion:
    def test_a_polyline_cap_emits_region_bbox(self):
        from kenforma.color import ColorRegistry
        from kenforma.drawing.binding.expected import expected_attrs
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(
            name='block',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def outline(sk):
            sk.polyline([(0 * mm, 0 * mm), (10 * mm, 0 * mm),
                         (10 * mm, 10 * mm), (0 * mm, 10 * mm)])
            return sk

        part.extrude(outline, depth=8 * mm, name='Pad')
        attrs = expected_attrs(part.named_face('Pad.top'), part)
        assert attrs['kind'] == 'plane'
        assert 'outer_radius' not in attrs
        assert attrs['region_bbox'] == pytest.approx(
            (0.0, 0.0, 8.0, 10.0, 10.0, 8.0))
        for got, want in zip(attrs['region_polygon'], _PLANE_POLY):
            assert got == pytest.approx(want)

    def test_translate_moves_region_bbox(self):
        from kenforma.drawing.binding.expected import _translate_attrs
        moved = _translate_attrs(_PLANE_EXPECTED, (100.0, 0.0, 0.0))
        assert moved['region_bbox'] == pytest.approx(
            (100.0, 0.0, 8.0, 110.0, 10.0, 8.0))
        assert moved['point'] == pytest.approx((105.0, 5.0, 8.0))
        assert moved['region_polygon'][0] == pytest.approx((100.0, 0.0, 8.0))

    def test_symmetric_extrude_cylinder_is_centred_on_the_sketch_plane(self):
        """S1. ``symmetric=True`` is base ± depth/2, not base..base+depth."""
        from kenforma.color import ColorRegistry
        from kenforma.drawing.binding.expected import expected_attrs
        from kenforma.part import Material, Part
        from kenforma.units import UnitSystem, degree, mm

        part = Part(
            name='pin',
            units=UnitSystem(length=mm, angle=degree),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @part.sketch(part.XY_plane)
        def profile(sk):
            sk.circle(sk.point(0 * mm, 0 * mm), 5 * mm)
            return sk

        part.extrude(profile, depth=10 * mm, symmetric=True, name='Pin')
        attrs = expected_attrs(part.named_face('Pin.lateral'), part)
        assert attrs['kind'] == 'cylinder'
        assert attrs['point'] == pytest.approx((0.0, 0.0, -5.0))
        assert attrs['extent'] == pytest.approx(10.0)
        assert attrs['axis'] == pytest.approx((0.0, 0.0, 1.0))
        box = _predicted_cylinder_aabb(attrs, pad=0.0)
        assert box[2] == pytest.approx(-5.0)
        assert box[5] == pytest.approx(5.0)


class TestActiveBeatsRetired:
    def test_active_keeps_the_face_an_interior_name_also_scores(self):
        face = object()
        attrs = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (5.0, 5.0, 8.0),
            'bbox': (0.0, 0.0, 8.0, 10.0, 10.0, 8.0),
        }
        expected = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (5.0, 5.0, 8.0),
        }
        living = _NF('Pad.top', status=_Status.ACTIVE)
        retired = _NF('Boss.bottom', status=_Status.INTERIOR)
        result = assign_matches(
            [(retired, expected), (living, expected)],
            [(face, attrs)],
        )
        assert result == {living: face}

    def test_removed_does_not_inherit_a_same_side_partner(self):
        face = object()
        attrs = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 0.0),
            'bbox': (-10.0, -10.0, 0.0, 10.0, 10.0, 0.0),
        }
        living = _NF('Host.bottom', status=_Status.ACTIVE)
        retired = _NF('Child.bottom', status=_Status.REMOVED)
        result = assign_matches(
            [(living, {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                       'point': (0.0, 0.0, 0.0)}),
             (retired, {'kind': 'plane', 'normal': (0.0, 0.0, 1.0),
                        'point': (0.0, 0.0, 0.0),
                        'same_side_partner': 'Host.bottom'})],
            [(face, attrs)],
        )
        assert result == {living: face}


def _rz(point, deg=30.0):
    """Rotate ``(x, y, z)`` about +Z."""
    t = math.radians(deg)
    c, s = math.cos(t), math.sin(t)
    x, y, z = point
    return (x * c - y * s, x * s + y * c, z)


def _face(bbox, point, normal=(0.0, 0.0, 1.0)):
    return {
        'kind': 'plane',
        'normal': normal,
        'point': point,
        'bbox': bbox,
    }


def _plane_exp(polygon, point):
    xs = [p[0] for p in polygon]
    ys = [p[1] for p in polygon]
    zs = [p[2] for p in polygon]
    return {
        'kind': 'plane',
        'normal': (0.0, 0.0, 1.0),
        'point': point,
        'region_polygon': polygon,
        'region_bbox': (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs)),
    }


def _owners(bound):
    """``{face: [name, ...]}`` from an ``assign_matches_multi`` result."""
    out = {}
    for nf, faces in bound.items():
        for face in faces:
            out.setdefault(face, []).append(nf.identifier)
    return out


def _own_or_unbound(bound, name, face, foreign):
    """``name`` is unbound, or binds ``face`` and not ``foreign``."""
    if name not in bound:
        return True
    got = set(bound[name])
    return face in got and foreign not in got


class TestFailClosedAndSense:
    def test_without_polygon_plane_pieces_do_not_group(self):
        e = {k: v for k, v in _PLANE_EXPECTED.items()
             if k != 'region_polygon'}
        these = _with_extent_split_pieces(
            e, [(('annulus',), _ANNULUS), (('inner',), _INNER)])
        assert len(these) == 2

    def test_an_opposite_normal_does_not_join(self):
        flipped = dict(_INNER)
        flipped['normal'] = (0.0, 0.0, -1.0)
        these = _with_extent_split_pieces(
            _PLANE_EXPECTED,
            [(('annulus',), _ANNULUS), (('flip',), flipped)],
        )
        assert not any('annulus' in faces and 'flip' in faces
                       for faces, _ in these)
        assert len(these) == 2


class TestNeighborDoesNotJoin:
    """Flush neighbours must stay unbound or bind only their own face."""

    def test_pad_pocket_island_does_not_give_the_island_to_pad(self):
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (40.0, 0.0, 8.0),
             (40.0, 40.0, 8.0), (0.0, 40.0, 8.0)),
            (20.0, 20.0, 8.0),
        )
        island = _plane_exp(
            ((15.0, 15.0, 8.0), (25.0, 15.0, 8.0),
             (25.0, 25.0, 8.0), (15.0, 25.0, 8.0)),
            (20.0, 20.0, 8.0),
        )
        rim = _face((0.0, 0.0, 8.0, 40.0, 40.0, 8.0), (2.0, 20.0, 8.0))
        isle = _face((15.0, 15.0, 8.0, 25.0, 25.0, 8.0), (20.0, 20.0, 8.0))
        pad_nf = _NF('Pad.top', status=_Status.ACTIVE)
        isle_nf = _NF('Island.top', status=_Status.ACTIVE)
        bound = assign_matches_multi(
            [(pad_nf, pad), (isle_nf, island)],
            [('rim', rim), ('isle', isle)],
        )
        assert 'isle' not in bound.get(pad_nf, ())
        assert bound[isle_nf] == ('isle',)
        owners = _owners(bound)
        assert owners.get('isle') == ['Island.top']
        assert all(len(v) == 1 for v in owners.values())

    def test_l_pad_does_not_take_the_block_in_the_notch(self):
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (20.0, 0.0, 8.0), (20.0, 8.0, 8.0),
             (8.0, 8.0, 8.0), (8.0, 20.0, 8.0), (0.0, 20.0, 8.0)),
            (4.0, 4.0, 8.0),
        )
        block = _plane_exp(
            ((10.0, 10.0, 8.0), (18.0, 10.0, 8.0),
             (18.0, 18.0, 8.0), (10.0, 18.0, 8.0)),
            (14.0, 14.0, 8.0),
        )
        # L bar: bbox stays inside the L. The notch block's AABB sits
        # inside the L's AABB but its (18, 18) corner is outside the L.
        l_face = _face((0.0, 0.0, 8.0, 20.0, 8.0, 8.0), (4.0, 4.0, 8.0))
        blk = _face((10.0, 10.0, 8.0, 18.0, 18.0, 8.0), (14.0, 14.0, 8.0))
        pad_nf = _NF('Pad.top')
        blk_nf = _NF('Block.top')
        these = _with_extent_split_pieces(
            pad, [(('l',), l_face), (('blk',), blk)],
            peers=[(pad_nf, pad), (blk_nf, block)], self_face=pad_nf)
        assert not any('l' in faces and 'blk' in faces for faces, _ in these)
        bound = assign_matches_multi(
            [(pad_nf, pad), (blk_nf, block)],
            [('l', l_face), ('blk', blk)],
        )
        assert _own_or_unbound(bound, pad_nf, 'l', 'blk')
        assert bound[blk_nf] == ('blk',)
        assert all(len(v) == 1 for v in _owners(bound).values())

    def test_u_pad_does_not_take_the_free_stud(self):
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (20.0, 0.0, 8.0), (20.0, 20.0, 8.0),
             (14.0, 20.0, 8.0), (14.0, 6.0, 8.0), (6.0, 6.0, 8.0),
             (6.0, 20.0, 8.0), (0.0, 20.0, 8.0)),
            (3.0, 10.0, 8.0),
        )
        stud = _plane_exp(
            ((8.0, 10.0, 8.0), (12.0, 10.0, 8.0),
             (12.0, 16.0, 8.0), (8.0, 16.0, 8.0)),
            (10.0, 13.0, 8.0),
        )
        u_face = _face((0.0, 0.0, 8.0, 20.0, 6.0, 8.0), (10.0, 3.0, 8.0))
        stud_f = _face((8.0, 10.0, 8.0, 12.0, 16.0, 8.0), (10.0, 13.0, 8.0))
        pad_nf = _NF('Pad.top')
        stud_nf = _NF('Stud.top')
        bound = assign_matches_multi(
            [(pad_nf, pad), (stud_nf, stud)],
            [('u', u_face), ('stud', stud_f)],
        )
        assert _own_or_unbound(bound, pad_nf, 'u', 'stud')
        assert bound[stud_nf] == ('stud',)
        assert all(len(v) == 1 for v in _owners(bound).values())

    def test_ring_does_not_take_the_flush_inlay(self):
        ring = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 8.0),
            'outer_radius': 20.0,
        }
        inlay = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (0.0, 0.0, 8.0),
            'outer_radius': 10.0,
        }
        ring_f = _face((-20.0, -20.0, 8.0, 20.0, 20.0, 8.0), (15.0, 0.0, 8.0))
        inlay_f = _face((-10.0, -10.0, 8.0, 10.0, 10.0, 8.0), (0.0, 0.0, 8.0))
        ring_nf = _NF('Ring.top')
        inlay_nf = _NF('Inlay.top')
        these = _with_extent_split_pieces(
            ring, [(('ring',), ring_f), (('inlay',), inlay_f)])
        assert len(these) == 2
        bound = assign_matches_multi(
            [(ring_nf, ring), (inlay_nf, inlay)],
            [('ring', ring_f), ('inlay', inlay_f)],
        )
        assert 'inlay' not in bound.get(ring_nf, ())
        assert bound.get(inlay_nf) == ('inlay',) or inlay_nf not in bound
        assert all(len(v) == 1 for v in _owners(bound).values())

    def test_rotated_l_pad_does_not_overcover_the_notch(self):
        """A rotated AABB covers the notch; the polygon must not."""
        from kenforma.drawing.binding.expected import _rotate_attrs_around_axis
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (20.0, 0.0, 8.0), (20.0, 8.0, 8.0),
             (8.0, 8.0, 8.0), (8.0, 20.0, 8.0), (0.0, 20.0, 8.0)),
            (4.0, 4.0, 8.0),
        )
        block = _plane_exp(
            ((10.0, 10.0, 8.0), (18.0, 10.0, 8.0),
             (18.0, 18.0, 8.0), (10.0, 18.0, 8.0)),
            (14.0, 14.0, 8.0),
        )
        l_face = _face((0.0, 0.0, 8.0, 20.0, 8.0, 8.0), (4.0, 4.0, 8.0))
        blk = _face((10.0, 10.0, 8.0, 18.0, 18.0, 8.0), (14.0, 14.0, 8.0))
        theta = math.radians(30.0)
        pad_r = _rotate_attrs_around_axis(pad, (0.0, 0.0, 1.0), theta)
        block_r = _rotate_attrs_around_axis(block, (0.0, 0.0, 1.0), theta)

        def _rot_face(attrs):
            corners = (
                (attrs['bbox'][0], attrs['bbox'][1], attrs['bbox'][2]),
                (attrs['bbox'][3], attrs['bbox'][1], attrs['bbox'][2]),
                (attrs['bbox'][0], attrs['bbox'][4], attrs['bbox'][2]),
                (attrs['bbox'][3], attrs['bbox'][4], attrs['bbox'][5]),
            )
            mapped = [_rz(c, 30.0) for c in corners]
            xs, ys, zs = zip(*mapped)
            out = dict(attrs)
            out['bbox'] = (min(xs), min(ys), min(zs),
                           max(xs), max(ys), max(zs))
            out['point'] = _rz(attrs['point'], 30.0)
            out['normal'] = _rz(attrs['normal'], 30.0)
            return out

        l_r = _rot_face(l_face)
        blk_r = _rot_face(blk)
        pad_nf = _NF('Pad.top')
        blk_nf = _NF('Block.top')
        these = _with_extent_split_pieces(
            pad_r, [(('l',), l_r), (('blk',), blk_r)],
            peers=[(pad_nf, pad_r), (blk_nf, block_r)], self_face=pad_nf)
        assert not any('l' in faces and 'blk' in faces for faces, _ in these)
        bound = assign_matches_multi(
            [(pad_nf, pad_r), (blk_nf, block_r)],
            [('l', l_r), ('blk', blk_r)],
        )
        assert _own_or_unbound(bound, pad_nf, 'l', 'blk')
        assert bound[blk_nf] == ('blk',)


class TestCoaxialAxisDirection:
    def test_a_quarter_degree_tilt_does_not_group(self):
        """N2. Full axis direction, not just the anchor."""
        ang = math.radians(0.25)
        tilted = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 20.0),
            'axis': (math.sin(ang), 0.0, math.cos(ang)),
            'radius': 5.0,
            'bbox': (-5.0, -5.0, 20.0, 5.0, 5.0, 25.0),
        }
        assert abs(math.cos(ang)) < GROUPING_AXIS_DOT
        these = _with_extent_split_pieces(
            _CYL_EXPECTED, [(('low',), _BAND_LOW), (('tilt',), tilted)])
        assert len(these) == 2
        nf = _NF('Pin.lateral')
        bound = assign_matches_multi(
            [(nf, _CYL_EXPECTED)],
            [('low', _BAND_LOW), ('high', _BAND_HIGH), ('tilt', tilted)],
        )
        assert 'tilt' not in bound.get(nf, ())

    def test_opposite_axis_sense_still_groups(self):
        """Normalised axes; ``abs(dot)`` treats +Z and −Z as one line."""
        these = _with_extent_split_pieces(
            _CYL_EXPECTED, [(('low',), _BAND_LOW), (('high',), _BAND_HIGH)])
        assert len(these) == 1


class TestOverlappingClaims:
    def test_partial_overlap_is_one_contest(self):
        """Grouped ``{A, B}`` vs ``{B}`` — B keeps B, A keeps the rest."""
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (40.0, 0.0, 8.0),
             (40.0, 40.0, 8.0), (0.0, 40.0, 8.0)),
            (20.0, 20.0, 8.0),
        )
        island = _plane_exp(
            ((15.0, 15.0, 8.0), (25.0, 15.0, 8.0),
             (25.0, 25.0, 8.0), (15.0, 25.0, 8.0)),
            (20.0, 20.0, 8.0),
        )
        a = _face((0.0, 0.0, 8.0, 10.0, 40.0, 8.0), (5.0, 20.0, 8.0))
        b = _face((15.0, 15.0, 8.0, 25.0, 25.0, 8.0), (20.0, 20.0, 8.0))
        pad_nf = _NF('Pad.top', status=_Status.ACTIVE)
        isle_nf = _NF('Island.top', status=_Status.ACTIVE)
        bound = assign_matches_multi(
            [(pad_nf, pad), (isle_nf, island)],
            [('a', a), ('b', b)],
        )
        owners = _owners(bound)
        assert owners.get('b') == ['Island.top']
        assert 'b' not in bound.get(pad_nf, ())
        assert all(len(v) == 1 for v in owners.values())


class TestRepresentativeTieBreak:
    def test_tied_diagonals_do_not_follow_input_order(self):
        """N3. Same diagonal → rounded bbox, then point, then kind."""
        left = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (1.5, 2.0, 8.0),
            'bbox': (0.0, 0.0, 8.0, 3.0, 4.0, 8.0),
        }
        right = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (11.5, 2.0, 8.0),
            'bbox': (10.0, 0.0, 8.0, 13.0, 4.0, 8.0),
        }
        fwd = _representative_first([('right', right), ('left', left)])
        rev = _representative_first([('left', left), ('right', right)])
        assert [f for f, _ in fwd] == [f for f, _ in rev]
        assert fwd[0][0] == 'left'


class TestTighterPeerDoesNotJoin:
    def test_a_longer_cylinder_does_not_take_a_tighter_band(self):
        """A short ring on a long coaxial bore stays with the ring."""
        bore = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 60.0,
            'extent': 50.0,
        }
        ring = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 60.0,
            'extent': 8.0,
        }
        mid = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, -1.0),
            'radius': 60.0,
            'bbox': (-60.0, -60.0, 10.0, 60.0, 60.0, 40.0),
        }
        lip = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, -1.0),
            'radius': 60.0,
            'bbox': (-60.0, -60.0, 0.0, 60.0, 60.0, 8.0),
        }
        bore_nf = _NF('ImpellerBore.wall')
        ring_nf = _NF('FrontRing.lateral_inner')
        these = _with_extent_split_pieces(
            bore, [(('mid',), mid), (('lip',), lip)],
            peers=[(bore_nf, bore), (ring_nf, ring)], self_face=bore_nf)
        assert not any('mid' in faces and 'lip' in faces for faces, _ in these)
        bound = assign_matches_multi(
            [(bore_nf, bore), (ring_nf, ring)],
            [('mid', mid), ('lip', lip)],
        )
        assert 'lip' not in bound.get(bore_nf, ())
        assert bound[ring_nf] == ('lip',)
        assert all(len(v) == 1 for v in _owners(bound).values())

    def test_a_no_region_island_does_not_group_into_the_pad(self):
        """Line+arc / revolve-cap peer: plane + point, no region."""
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (40.0, 0.0, 8.0),
             (40.0, 40.0, 8.0), (0.0, 40.0, 8.0)),
            (20.0, 20.0, 8.0),
        )
        island = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (20.0, 20.0, 8.0),
        }
        rim = _face((0.0, 0.0, 8.0, 40.0, 40.0, 8.0), (2.0, 20.0, 8.0))
        isle = _face((15.0, 15.0, 8.0, 25.0, 25.0, 8.0), (20.0, 20.0, 8.0))
        pad_nf = _NF('Pad.top', status=_Status.ACTIVE)
        isle_nf = _NF('Island.top', status=_Status.ACTIVE)
        these = _with_extent_split_pieces(
            pad, [(('rim',), rim), (('isle',), isle)],
            peers=[(pad_nf, pad), (isle_nf, island)], self_face=pad_nf)
        assert not any('rim' in faces and 'isle' in faces for faces, _ in these)
        bound = assign_matches_multi(
            [(pad_nf, pad), (isle_nf, island)],
            [('rim', rim), ('isle', isle)],
        )
        assert 'isle' not in bound.get(pad_nf, ())
        assert all(len(v) == 1 for v in _owners(bound).values())

    def test_an_extentless_cylinder_peer_does_not_group(self):
        """A coaxial same-radius peer with no extent fails closed."""
        bore = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 5.0,
            'extent': 30.0,
        }
        peer = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 10.0),
            'axis': (0.0, 0.0, 1.0),
            'radius': 5.0,
        }
        low = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, -1.0),
            'radius': 5.0,
            'bbox': (-5.0, -5.0, 0.0, 5.0, 5.0, 5.0),
        }
        high = {
            'kind': 'cylinder',
            'point': (0.0, 0.0, 0.0),
            'axis': (0.0, 0.0, -1.0),
            'radius': 5.0,
            'bbox': (-5.0, -5.0, 20.0, 5.0, 5.0, 25.0),
        }
        bore_nf = _NF('Pin.lateral')
        peer_nf = _NF('Boss.lateral')
        these = _with_extent_split_pieces(
            bore, [(('low',), low), (('high',), high)],
            peers=[(bore_nf, bore), (peer_nf, peer)], self_face=bore_nf)
        assert not any('low' in faces and 'high' in faces for faces, _ in these)

    def test_a_polygon_pad_does_not_take_a_circular_island(self):
        """Circular ``outer_radius`` is a tighter ACTIVE region."""
        pad = _plane_exp(
            ((0.0, 0.0, 8.0), (40.0, 0.0, 8.0),
             (40.0, 40.0, 8.0), (0.0, 40.0, 8.0)),
            (20.0, 20.0, 8.0),
        )
        island = {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (20.0, 20.0, 8.0),
            'outer_radius': 5.0,
        }
        rim = _face((0.0, 0.0, 8.0, 40.0, 40.0, 8.0), (2.0, 20.0, 8.0))
        isle = _face((15.0, 15.0, 8.0, 25.0, 25.0, 8.0), (20.0, 20.0, 8.0))
        pad_nf = _NF('Tray.top')
        isle_nf = _NF('Bore.bottom')
        these = _with_extent_split_pieces(
            pad, [(('rim',), rim), (('isle',), isle)],
            peers=[(pad_nf, pad), (isle_nf, island)], self_face=pad_nf)
        assert not any('rim' in faces and 'isle' in faces for faces, _ in these)
        bound = assign_matches_multi(
            [(pad_nf, pad), (isle_nf, island)],
            [('rim', rim), ('isle', isle)],
        )
        assert 'isle' not in bound.get(pad_nf, ())
        assert bound[isle_nf] == ('isle',)
        assert all(len(v) == 1 for v in _owners(bound).values())


class TestIdMemoIdentity:
    def test_a_stale_id_memo_misses(self):
        """A leftover slot at ``id(query)`` for a different object misses.

        KR-B B1: CPython can reuse a freed address. The memo stores
        ``(obj, value)`` and accepts a hit only when ``stored is obj``.
        """
        table = {}
        query = object()
        leftover = object()
        table[id(query)] = (leftover, {'kind': 'unknown'})
        assert leftover is not query
        assert _memo_get(table, query) is _MEMO_MISS
        _memo_put(table, query, {'kind': 'plane'})
        assert _memo_get(table, query) == {'kind': 'plane'}

    def test_two_threads_do_not_share_match_memos(self):
        """Concurrent binds must not see each other's memo entries.

        KR-B B2: drawing preview and the GUI thread can both be in
        ``assign_matches_multi``. A ``ContextVar`` keeps their dicts
        apart; a module-global stack would not.
        """
        import threading

        barrier = threading.Barrier(2)
        errors: list = []
        objs = {'A': object(), 'B': object()}

        def worker(name, obj):
            token = _push_match_caches()
            try:
                cache = _match_cache()
                _memo_put(cache['expected'], obj, name)
                barrier.wait()
                if _memo_get(cache['expected'], obj) != name:
                    errors.append(f'{name} lost its own entry')
                other = objs['B' if name == 'A' else 'A']
                if _memo_get(cache['expected'], other) is not _MEMO_MISS:
                    errors.append(f'{name} saw the other thread\'s memo')
            finally:
                _pop_match_caches(token)

        threads = [
            threading.Thread(target=worker, args=('A', objs['A'])),
            threading.Thread(target=worker, args=('B', objs['B'])),
        ]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        assert errors == []


class TestScaledPad:
    def test_pad_shrinks_for_a_small_region(self):
        pad = _scaled_pad_mm(_PLANE_EXPECTED)
        assert pad < 0.5
        assert pad == pytest.approx(0.005 * (10.0 * math.sqrt(2.0)))

    def test_pad_caps_at_catalog_for_a_large_region(self):
        big = _plane_exp(
            ((0.0, 0.0, 0.0), (200.0, 0.0, 0.0),
             (200.0, 200.0, 0.0), (0.0, 200.0, 0.0)),
            (100.0, 100.0, 0.0),
        )
        assert _scaled_pad_mm(big) == 0.5

