"""
tests/test_drawing_crop_concave_hole.py
======================================
#3487 N5 — a rectangular crop whose four corners sit in a concave
hole must not drop the material that remains in the bay.

``_ring_contains_rect`` used to treat "all four corners on/in the
ring" as full containment. A C-shaped hole can cover every crop
corner and still leave a tongue of section hatch inside the window.
``transform_regions`` then returned ``[]`` for a cropped face that
is not empty.

No OCC. Geometry is the N5 fixture from the backlog nit, plus the
winding, closing-vertex, translate/scale, convex, disjoint, and
boundary-contact cases that must keep the existing hole-exclusion
semantics.
"""

from __future__ import annotations

import pytest

from kenforma.drawing.view._hatching import polygon_area
from kenforma.drawing.view.break_crop import (
    _point_on_or_in_ring,
    _ring_contains_rect,
    transform_regions,
    validate_crop,
)


# N5: outer square, C-shaped hole, crop window whose corners all sit
# in the hole while the bay x=4..6, y=4..8 is material (area 8).
_OUTER = [(-1.0, -1.0), (11.0, -1.0), (11.0, 11.0), (-1.0, 11.0)]
_HOLE = [
    (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (6.0, 10.0),
    (6.0, 4.0), (4.0, 4.0), (4.0, 10.0), (0.0, 10.0),
]
_CROP = (2.0, 2.0, 8.0, 8.0)
_BAY_AREA = 8.0
_BAY_POINT = (5.0, 6.0)
_HOLE_POINT = (3.0, 6.0)
_AREA_TOL = 1e-6

_CROP_CORNERS = (
    (2.0, 2.0), (8.0, 2.0), (8.0, 8.0), (2.0, 8.0),
)


def _map_pt(point, dx, dy, scale):
    return (dx + scale * point[0], dy + scale * point[1])


def _map_ring(ring, dx=0.0, dy=0.0, scale=1.0):
    return [_map_pt(p, dx, dy, scale) for p in ring]


def _close_ring(ring, mode):
    opened = list(ring)
    if mode == 'open':
        return opened
    closed = opened + [opened[0]]
    if mode == 'closed_twice':
        return closed + [opened[0]]
    return closed


def _oriented(ring, reverse):
    return list(reversed(ring)) if reverse else list(ring)


def _n5_hole(mode='open', *, reverse=False, dx=0.0, dy=0.0, scale=1.0):
    return _map_ring(_oriented(_close_ring(_HOLE, mode), reverse), dx, dy, scale)


def _n5_outer(mode='closed', *, reverse=False, dx=0.0, dy=0.0, scale=1.0):
    return _map_ring(
        _oriented(_close_ring(_OUTER, mode), reverse), dx, dy, scale)


def _n5_crop(dx=0.0, dy=0.0, scale=1.0):
    xmin, ymin, xmax, ymax = _CROP
    return (
        dx + scale * xmin,
        dy + scale * ymin,
        dx + scale * xmax,
        dy + scale * ymax,
    )


def _crop_of(box):
    return validate_crop(rectangle=box)


def _net_area(regions) -> float:
    total = 0.0
    for outer, holes in regions:
        total += abs(polygon_area(outer))
        for hole in holes:
            total -= abs(polygon_area(hole))
    return total


def _in_material(regions, point) -> bool:
    for outer, holes in regions:
        if not _point_on_or_in_ring(outer, point):
            continue
        if any(_point_on_or_in_ring(hole, point) for hole in holes):
            continue
        return True
    return False


def _cropped(outer, holes, box):
    return transform_regions(
        [(outer, holes)], (), _crop_of(box), scale=1.0, cut_marks=())


# ── N5 regression ─────────────────────────────────────────────────────────────

class TestConcaveHoleCropKeepsTheBay:
    """The verified N5 fixture: corners in the hole, bay still material."""

    def test_all_four_crop_corners_sit_in_the_hole(self):
        hole = _n5_hole()
        for corner in _CROP_CORNERS:
            assert _point_on_or_in_ring(hole, corner) is True
        assert _point_on_or_in_ring(hole, _BAY_POINT) is False
        assert _point_on_or_in_ring(hole, _HOLE_POINT) is True

    def test_containment_helper_does_not_treat_corners_as_the_whole_rect(self):
        assert _ring_contains_rect(_n5_hole(), *_CROP) is False

    def test_transform_regions_keeps_the_bay(self):
        regions = _cropped(_n5_outer(), [_n5_hole()], _CROP)
        assert regions != []
        assert _net_area(regions) == pytest.approx(_BAY_AREA, abs=_AREA_TOL)
        assert _in_material(regions, _BAY_POINT) is True
        assert _in_material(regions, _HOLE_POINT) is False

    def test_default_conform_path_also_keeps_the_bay(self):
        crop = _crop_of(_CROP)
        regions = transform_regions(
            [(_n5_outer(), [_n5_hole()])], (), crop, scale=1.0)
        assert regions != []
        assert _in_material(regions, _BAY_POINT) is True
        assert _in_material(regions, _HOLE_POINT) is False


@pytest.mark.parametrize('mode', ['open', 'closed', 'closed_twice'])
@pytest.mark.parametrize('reverse', [False, True])
@pytest.mark.parametrize(
    'dx, dy, scale',
    [(0.0, 0.0, 1.0), (100.0, 50.0, 2.0)],
)
class TestConcaveHoleCropVariants:
    """Reverse winding, repeated/omitted close, translate, and scale."""

    def test_topology_and_scaled_area(self, mode, reverse, dx, dy, scale):
        hole = _n5_hole(mode, reverse=reverse, dx=dx, dy=dy, scale=scale)
        outer = _n5_outer(mode, reverse=reverse, dx=dx, dy=dy, scale=scale)
        box = _n5_crop(dx, dy, scale)
        assert _ring_contains_rect(hole, *box) is False
        regions = _cropped(outer, [hole], box)
        assert regions != []
        assert _net_area(regions) == pytest.approx(
            _BAY_AREA * scale * scale, abs=_AREA_TOL)
        assert _in_material(regions, _map_pt(_BAY_POINT, dx, dy, scale)) is True
        assert _in_material(regions, _map_pt(_HOLE_POINT, dx, dy, scale)) is False


# ── Existing hole-exclusion semantics ─────────────────────────────────────────

class TestConvexAndDisjointHoles:
    """A crop that really sits in a hole stays empty; other holes do not steal hatch."""

    def test_convex_hole_fully_containing_the_crop_is_empty(self):
        hole = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        assert _ring_contains_rect(hole, *_CROP) is True
        assert _cropped(_n5_outer(), [hole], _CROP) == []

    def test_convex_hole_cw_and_closed_is_still_empty(self):
        hole = [
            (0.0, 0.0), (0.0, 10.0), (10.0, 10.0), (10.0, 0.0),
            (0.0, 0.0), (0.0, 0.0),
        ]
        assert _ring_contains_rect(hole, *_CROP) is True
        assert _cropped(_n5_outer(), [hole], _CROP) == []

    def test_concave_bore_away_from_the_bay_is_still_empty(self):
        # Same C-hole; the window sits in the thick left arm, not the bay.
        box = (1.0, 1.0, 3.0, 3.0)
        assert _ring_contains_rect(_n5_hole(), *box) is True
        assert _cropped(_n5_outer(), [_n5_hole()], box) == []

    def test_disjoint_hole_does_not_drop_the_crop(self):
        hole = [(12.0, 12.0), (16.0, 12.0), (16.0, 16.0), (12.0, 16.0)]
        outer = [(-1.0, -1.0), (21.0, -1.0), (21.0, 21.0), (-1.0, 21.0)]
        assert _ring_contains_rect(hole, *_CROP) is False
        regions = _cropped(outer, [hole], _CROP)
        assert regions != []
        assert _net_area(regions) == pytest.approx(36.0, abs=_AREA_TOL)
        assert _in_material(regions, (5.0, 5.0)) is True

    def test_notch_missing_the_crop_preserves_frame_hatch(self):
        # Material frame to the right of the hole, crop does not meet the bay.
        box = (10.2, 2.0, 10.8, 8.0)
        assert _ring_contains_rect(_n5_hole(), *box) is False
        regions = _cropped(_n5_outer(), [_n5_hole()], box)
        assert regions != []
        assert _net_area(regions) == pytest.approx(3.6, abs=_AREA_TOL)
        assert _in_material(regions, (10.5, 5.0)) is True
        assert _in_material(regions, _BAY_POINT) is False

    def test_circular_crop_inside_a_convex_hole_stays_empty(self):
        hole = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0)]
        crop = validate_crop(circle=((5.0, 5.0), 1.5))
        assert transform_regions(
            [(_n5_outer(mode='closed'), [hole])], (), crop,
            scale=1.0, cut_marks=(),
        ) == []


class TestDisconnectedBayPieces:
    """Two peninsulas inside one concave hole stay as two material pieces."""

    def test_two_bays_keep_both_islands(self):
        hole = [
            (0.0, 0.0), (4.0, 0.0), (4.0, 3.0), (6.0, 3.0), (6.0, 0.0),
            (10.0, 0.0), (10.0, 10.0), (6.0, 10.0), (6.0, 7.0), (4.0, 7.0),
            (4.0, 10.0), (0.0, 10.0),
        ]
        assert _ring_contains_rect(hole, *_CROP) is False
        regions = _cropped(_n5_outer(), [hole], _CROP)
        assert regions != []
        assert _net_area(regions) == pytest.approx(4.0, abs=_AREA_TOL)
        assert _in_material(regions, (5.0, 2.5)) is True
        assert _in_material(regions, (5.0, 7.5)) is True
        assert _in_material(regions, (5.0, 5.0)) is False


class TestBoundaryContact:
    """Touching a hole edge is not a sliver, and is not a false empty crop."""

    def test_crop_sharing_two_edges_of_a_containing_hole_is_empty(self):
        hole = [(0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0)]
        box = (0.0, 0.0, 8.0, 8.0)
        assert _ring_contains_rect(hole, *box) is True
        assert _cropped(_n5_outer(), [hole], box) == []

    def test_crop_flush_with_a_disjoint_hole_does_not_invent_sliver(self):
        hole = [(0.0, 0.0), (4.0, 0.0), (4.0, 10.0), (0.0, 10.0)]
        box = (4.0, 2.0, 8.0, 8.0)
        assert _ring_contains_rect(hole, *box) is False
        regions = _cropped(_n5_outer(), [hole], box)
        assert regions != []
        assert _net_area(regions) == pytest.approx(24.0, abs=_AREA_TOL)
        assert _in_material(regions, (6.0, 5.0)) is True
        assert _in_material(regions, (2.0, 5.0)) is False
        for _outer, holes in regions:
            for hole_ring in holes:
                assert abs(polygon_area(hole_ring)) == pytest.approx(
                    0.0, abs=_AREA_TOL)
