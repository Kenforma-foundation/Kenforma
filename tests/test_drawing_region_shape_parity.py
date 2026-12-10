"""
tests/test_drawing_region_shape_parity.py
========================================
Item 18 N1 — ``transform_regions`` and SectionView fallback source
extraction share one private region-shape parser.

The list/tuple decisions used to live twice (section._region_outer_holes
and an inline loop in transform_regions). Both paths must keep the
legacy interpretation: raw outer rings, ``(outer, [hole, ...])``,
``(outer, [])``, skipped/unsupported forms, and the ambiguous
two-element shapes that were never a documented region. Copy vs
alias behaviour is pinned, not redesigned.

No OCC. Fold-in from #3769: ``_outer_is_crop_disk`` on the full
clipper 64-gon (float tangency to every edge) at an offset centre.
"""

from __future__ import annotations

import inspect
import math

import pytest

from kenforma.drawing import __all__ as drawing_all
from kenforma.drawing.view import __all__ as drawing_view_all
from kenforma.drawing.view._hidden_line import HiddenLineData
from kenforma.drawing.view.break_crop import (
    _CIRCLE_SAMPLES,
    _circle_polygon,
    _outer_is_crop_disk,
    _parse_region_shape,
    transform_regions,
    validate_break,
    validate_crop,
)
from kenforma.drawing.view.section import (
    _hatch_source_polylines,
    _region_outer_holes,
)
from kenforma.part import PART_READER_VERSION


# ── Fixtures ──────────────────────────────────────────────────────────────────

P0 = (0.0, 0.0)
P1 = (10.0, 0.0)
P2 = (10.0, 8.0)
P3 = (0.0, 8.0)
OUTER = [P0, P1, P2, P3]
OUTER_CLOSED = OUTER + [P0]
HOLE = [(2.0, 2.0), (6.0, 2.0), (6.0, 5.0), (2.0, 5.0)]
HOLE2 = [(7.0, 2.0), (9.0, 2.0), (9.0, 4.0), (7.0, 4.0)]
# Wide, short face so fallback bbox is not a square.
ASYM = [(0.0, 0.0), (40.0, 0.0), (40.0, 5.0), (0.0, 5.0)]
INT_OUTER = [(0, 0), (10, 0), (10, 8), (0, 8)]

_SHAPE_NEEDLE = 'len(item) == 2 and item[1] and isinstance(item[1][0]'


def _bbox(polylines) -> tuple:
    xs, ys = [], []
    for poly in polylines:
        for pt in poly:
            xs.append(float(pt[0]))
            ys.append(float(pt[1]))
    return (min(xs), min(ys), max(xs), max(ys))


def _hatch_bbox(item) -> tuple | None:
    sharp = _hatch_source_polylines(None, [item])
    if not sharp:
        return None
    src = HiddenLineData(visible_sharp=sharp)
    src.recompute_bbox()
    return src.bbox


# ── Contract ──────────────────────────────────────────────────────────────────

class TestNoPublicApiChange:
    """The helper stays private; consumer signatures are unchanged."""

    def test_parse_helper_signature(self):
        assert tuple(inspect.signature(_parse_region_shape).parameters) == (
            'item',
        )

    def test_wrapper_and_transform_signatures_unchanged(self):
        assert tuple(inspect.signature(_region_outer_holes).parameters) == (
            'item',
        )
        params = inspect.signature(transform_regions).parameters
        assert tuple(params) == (
            'regions', 'breaks', 'crop', 'scale', 'cut_marks',
        )
        assert params['scale'].kind is inspect.Parameter.KEYWORD_ONLY
        assert params['cut_marks'].kind is inspect.Parameter.KEYWORD_ONLY
        assert tuple(inspect.signature(_outer_is_crop_disk).parameters) == (
            'outer', 'crop', 'scale',
        )

    def test_not_exported_from_drawing_packages(self):
        for name in (
            '_parse_region_shape', '_region_outer_holes',
            '_outer_is_crop_disk', '_hatch_source_polylines',
        ):
            assert name not in drawing_all
            assert name not in drawing_view_all

    def test_part_reader_version_unchanged(self):
        assert PART_READER_VERSION == 8

    def test_one_shape_decision_site(self):
        import kenforma.drawing.view.break_crop as break_crop
        import kenforma.drawing.view.section as section

        assert inspect.getsource(break_crop).count(_SHAPE_NEEDLE) == 1
        assert inspect.getsource(section).count(_SHAPE_NEEDLE) == 0
        assert '_parse_region_shape' in inspect.getsource(transform_regions)
        assert '_parse_region_shape' in inspect.getsource(_region_outer_holes)
        assert '_region_outer_holes' in inspect.getsource(_hatch_source_polylines)


# ── Table: parser identity, skip, refuse ──────────────────────────────────────

def _raw(item):
    return ('raw', item)


def _pair(item):
    return ('pair', item)


def _empty_holes(item):
    return ('empty_holes', item)


def _skip(item):
    return ('skip', item)


def _raise(item, exc):
    return ('raise', item, exc)


# Each case is (kind, item) or (kind, item, exc). Golden kind is the
# legacy result, not a newly accepted form.
_PARSE_CASES = [
    ('list_outer_open', _raw(OUTER)),
    ('list_outer_closed', _raw(OUTER_CLOSED)),
    ('tuple_outer_open', _raw(tuple(OUTER))),
    ('tuple_outer_closed', _raw(tuple(OUTER_CLOSED))),
    ('int_coords_outer', _raw(INT_OUTER)),
    ('asymmetric_outer', _raw(ASYM)),
    ('pair_tuple_one_hole', _pair((OUTER, [HOLE]))),
    ('pair_list_one_hole', _pair([OUTER, [HOLE]])),
    ('pair_tuple_holes_tuple', _pair((OUTER, (HOLE,)))),
    ('pair_multiple_holes', _pair((OUTER, [HOLE, HOLE2]))),
    ('pair_closed_outer', _pair((OUTER_CLOSED, [HOLE]))),
    ('empty_holes_tuple_outer', _empty_holes((tuple(OUTER), []))),
    ('pair_asymmetric_hole', _pair((ASYM, [HOLE]))),
    ('empty_holes_tuple', _empty_holes((OUTER, []))),
    ('empty_holes_list', _empty_holes([OUTER, []])),
    ('raw_two_point_list', _raw([P0, P1])),
    ('raw_two_point_tuple', _raw((P0, P1))),
    # Ambiguous two-element: second slot is a ring of points, so the
    # first ``[0]`` check treats it as holes (not ``[hole]``).
    ('ambiguous_two_rings_list', _pair([OUTER, HOLE])),
    ('ambiguous_outer_and_hole_ring', _pair((OUTER, HOLE))),
    ('empty_outer_list', _skip([])),
    ('empty_outer_holes', _empty_holes(([], []))),
    ('empty_hole_slot', _pair((OUTER, [[]]))),
    ('none_item', _skip(None)),
    ('scalar_int', _skip(5)),
    ('scalar_str', _skip('abc')),
    ('empty_tuple_holes_is_raw', _raw((OUTER, ()))),
    ('none_holes_is_raw', _raw((OUTER, None))),
    ('zero_holes_is_raw', _raw((OUTER, 0))),
    ('false_holes_is_raw', _raw((OUTER, False))),
    ('numeric_holes_is_raw', _raw((OUTER, [1, 2, 3]))),
    ('string_holes_is_raw', _raw((OUTER, 'ab'))),
    ('empty_string_holes_is_raw', _raw((OUTER, ''))),
    ('one_element_tuple_of_ring', _raw((OUTER,))),
    ('coord_lists_two_point', _raw([[0.0, 0.0], [10.0, 0.0]])),
    ('bool_holes_refused', _raise((OUTER, True), TypeError)),
]


def _parse_both(item):
    parsed = _parse_region_shape(item)
    wrapped = _region_outer_holes(item)
    assert wrapped[0] is parsed[0]
    assert wrapped[1] is parsed[1] or wrapped[1] == parsed[1] == []
    return parsed


@pytest.mark.parametrize('case_id, spec', _PARSE_CASES)
def test_parser_table_legacy_shapes(case_id, spec):
    kind = spec[0]
    item = spec[1]
    if kind == 'raise':
        exc = spec[2]
        with pytest.raises(exc):
            _parse_region_shape(item)
        with pytest.raises(exc):
            _region_outer_holes(item)
        with pytest.raises(exc):
            _hatch_source_polylines(None, [item])
        with pytest.raises(exc):
            transform_regions([item], (), None, cut_marks=())
        return

    outer, holes = _parse_both(item)
    if kind == 'skip':
        assert outer is None
        assert holes == []
        assert _hatch_source_polylines(None, [item]) == []
        assert transform_regions([item], (), None, cut_marks=()) == []
        return

    if kind == 'raw':
        assert outer is item
        assert holes == []
    elif kind == 'pair':
        assert outer is item[0]
        assert holes is item[1]
    elif kind == 'empty_holes':
        assert outer is item[0]
        assert holes == []
        assert holes is not item[1]
    else:
        raise AssertionError(case_id)

    collected = _hatch_source_polylines(None, [item])
    expected = []
    if outer:
        expected.append(list(outer))
    for hole in holes:
        if hole:
            expected.append(list(hole))
    assert collected == expected
    for copy, src in zip(collected, expected):
        assert copy is not src or src == []
        if copy:
            assert copy[0] is src[0]


class TestParserIdentityAndCopy:
    """Parser aliases the input rings; consumers copy the ring lists."""

    def test_raw_outer_alias_then_copy(self):
        item = list(OUTER)
        outer, holes = _parse_both(item)
        assert outer is item
        assert holes == []
        (copied,) = _hatch_source_polylines(None, [item])
        assert copied == item
        assert copied is not item
        assert copied[0] is P0
        (result,) = transform_regions([item], (), None, cut_marks=())
        result_outer, result_holes = result
        assert result_outer is not item
        assert result_outer[0] is P0
        assert result_holes == []
        assert item == list(OUTER)

    def test_pair_aliases_outer_and_holes_list(self):
        hole = list(HOLE)
        holes_list = [hole]
        item = (list(OUTER), holes_list)
        outer, holes = _parse_both(item)
        assert outer is item[0]
        assert holes is holes_list
        assert holes[0] is hole
        collected = _hatch_source_polylines(None, [item])
        assert collected[0] is not outer
        assert collected[1] is not hole
        assert collected[0][0] is P0
        assert collected[1][0] is hole[0]
        (result,) = transform_regions([item], (), None, cut_marks=())
        assert result[0] is not outer
        assert result[1] is not holes_list
        assert result[1][0] is not hole
        assert result[0][0] is P0
        assert item[0] == list(OUTER)
        assert hole == list(HOLE)

    def test_empty_holes_form_returns_a_fresh_empty_list(self):
        empty = []
        item = (list(OUTER), empty)
        outer, holes = _parse_both(item)
        assert outer is item[0]
        assert holes == []
        assert holes is not empty

    def test_multiple_holes_keep_order(self):
        item = (OUTER, [HOLE, HOLE2])
        outer, holes = _parse_both(item)
        assert holes[0] is HOLE
        assert holes[1] is HOLE2
        collected = _hatch_source_polylines(None, [item])
        assert collected[1] == list(HOLE)
        assert collected[2] == list(HOLE2)

    def test_winding_is_not_rewritten(self):
        cw = list(reversed(OUTER))
        outer, holes = _parse_both(cw)
        assert outer is cw
        assert list(outer) == list(reversed(OUTER))
        ccw_hole = list(reversed(HOLE))
        item = (OUTER, [ccw_hole])
        _, holes = _parse_both(item)
        assert holes[0] is ccw_hole


class TestSkippedAndEmptyInputs:
    def test_empty_and_none_regions(self):
        assert _hatch_source_polylines(None, []) == []
        assert _hatch_source_polylines(None, None) == []
        assert _hatch_source_polylines([], []) == []
        assert transform_regions([], (), None, cut_marks=()) == []
        assert transform_regions(None, (), None, cut_marks=()) == []

    def test_mixed_skipped_items_keep_supported_order(self):
        items = [None, 5, OUTER, 'x', (OUTER, [HOLE]), []]
        collected = _hatch_source_polylines([ASYM], items)
        assert collected[0] == list(ASYM)
        assert collected[1] == list(OUTER)
        assert collected[2] == list(OUTER)
        assert collected[3] == list(HOLE)
        out = transform_regions(items, (), None, cut_marks=())
        assert len(out) == 2
        assert out[0][1] == []
        assert out[1][1][0][0] is HOLE[0]


class TestAmbiguousTwoElementLegacy:
    """Pin the legacy split; do not accept a new ``(outer, hole)`` form."""

    def test_two_rings_as_list_is_not_normalized_to_one_hole(self):
        item = [OUTER, HOLE]
        outer, holes = _parse_both(item)
        assert outer is OUTER
        assert holes is HOLE
        # Hatch walks the "holes" sequence of points, so each point
        # becomes a two-number polyline — not ``list(HOLE)``.
        collected = _hatch_source_polylines(None, [item])
        assert collected[0] == list(OUTER)
        assert collected[1:] == [list(pt) for pt in HOLE]
        with pytest.raises(TypeError, match='not subscriptable'):
            transform_regions([item], (), None, cut_marks=())

    def test_outer_paired_with_unwrapped_hole_ring_refuses_transform(self):
        item = (OUTER, HOLE)
        outer, holes = _parse_both(item)
        assert outer is OUTER
        assert holes is HOLE
        with pytest.raises(TypeError, match='not subscriptable'):
            transform_regions([item], (), None, cut_marks=())

    def test_empty_tuple_holes_is_a_raw_two_slot_item(self):
        item = (OUTER, ())
        outer, holes = _parse_both(item)
        assert outer is item
        assert holes == []
        assert _hatch_source_polylines(None, [item]) == [list(item)]
        assert transform_regions([item], (), None, cut_marks=()) == []


# ── Supported shapes: fallback source vs transform source ─────────────────────

_SUPPORTED = [
    OUTER,
    tuple(OUTER),
    OUTER_CLOSED,
    (OUTER, []),
    [OUTER, []],
    (OUTER, [HOLE]),
    [OUTER, [HOLE]],
    (OUTER, [HOLE, HOLE2]),
    (OUTER_CLOSED, [HOLE]),
    (tuple(OUTER), []),
    ASYM,
    (ASYM, [HOLE]),
    INT_OUTER,
]


def _transform_source(item):
    """The list-copied rings ``transform_regions`` feeds the clipper."""
    outer, holes = _parse_region_shape(item)
    if outer is None:
        return None
    return list(outer), [list(h) for h in holes]


class TestFallbackSourceAgreesWithTransformSource:
    """Section fallback outlines are the copied transform source rings."""

    @pytest.mark.parametrize('item', _SUPPORTED)
    def test_outlines_match_copied_source_rings(self, item):
        src = _transform_source(item)
        assert src is not None
        src_outer, src_holes = src
        collected = _hatch_source_polylines(None, [item])
        expected = []
        if src_outer:
            expected.append(src_outer)
        expected.extend(h for h in src_holes if h)
        assert collected == expected
        wrap = _region_outer_holes(item)
        assert list(wrap[0]) == src_outer
        assert [list(h) for h in wrap[1]] == src_holes

    def test_asymmetric_extents_share_one_bbox(self):
        item = ASYM
        collected = _hatch_source_polylines(None, [item])
        src_outer, src_holes = _transform_source(item)
        assert src_holes == []
        assert _bbox(collected) == pytest.approx((0.0, 0.0, 40.0, 5.0))
        assert _bbox([src_outer]) == pytest.approx((0.0, 0.0, 40.0, 5.0))
        assert _hatch_bbox(item) == pytest.approx((0.0, 0.0, 40.0, 5.0))

    def test_asymmetric_with_nonempty_holes_collects_the_hole(self):
        item = (ASYM, [HOLE])
        collected = _hatch_source_polylines(None, [item])
        src_outer, src_holes = _transform_source(item)
        assert collected == [src_outer, src_holes[0]]
        assert collected[1] == list(HOLE)
        # Hole sits inside the outer, so the fallback bbox is the outer.
        assert _hatch_bbox(item) == pytest.approx((0.0, 0.0, 40.0, 5.0))
        assert _bbox([src_outer]) == pytest.approx((0.0, 0.0, 40.0, 5.0))
        assert _bbox(src_holes) == pytest.approx((2.0, 2.0, 6.0, 5.0))

    def test_closed_and_open_outers_keep_their_vertices(self):
        open_src = _transform_source(OUTER)
        closed_src = _transform_source(OUTER_CLOSED)
        assert open_src[0] == list(OUTER)
        assert closed_src[0] == list(OUTER_CLOSED)
        assert _hatch_source_polylines(None, [OUTER])[0] == list(OUTER)
        assert _hatch_source_polylines(None, [OUTER_CLOSED])[0] == list(
            OUTER_CLOSED)


# ── Transform geometry identity for representative crops / breaks ──────────────

_WIDE = [
    (0.0, 0.0), (40.0, 0.0), (40.0, 10.0), (0.0, 10.0), (0.0, 0.0),
]
_WIDE_HOLE = [
    (12.0, 3.0), (20.0, 3.0), (20.0, 7.0), (12.0, 7.0), (12.0, 3.0),
]
_HOLED = [(_WIDE, [_WIDE_HOLE])]


def _pts(regions):
    return [
        ([tuple(p) for p in outer], [[tuple(p) for p in h] for h in holes])
        for outer, holes in regions
    ]


class TestTransformGeometryUnchanged:
    """Clip/break results stay numerically identical on the shared parser."""

    def test_no_crop_closes_open_rings_and_keeps_holes(self):
        out = transform_regions(
            [(OUTER, [HOLE])], (), None, scale=1.0, cut_marks=())
        assert _pts(out) == _pts([
            (OUTER_CLOSED, [HOLE + [HOLE[0]]]),
        ])

    def test_list_and_tuple_outers_agree(self):
        a = transform_regions([OUTER], (), None, cut_marks=())
        b = transform_regions([tuple(OUTER)], (), None, cut_marks=())
        c = transform_regions([(OUTER, [])], (), None, cut_marks=())
        assert _pts(a) == _pts(b) == _pts(c)

    def test_rectangle_crop(self):
        crop = validate_crop(rectangle=(5.0, -1.0, 30.0, 12.0))
        out = transform_regions(_HOLED, (), crop, scale=1.0, cut_marks=())
        (outer, holes), = out
        xs, ys = [p[0] for p in outer], [p[1] for p in outer]
        assert min(xs) == pytest.approx(5.0)
        assert max(xs) == pytest.approx(30.0)
        assert min(ys) == pytest.approx(0.0)
        assert max(ys) == pytest.approx(10.0)
        assert holes
        hxs, hys = [p[0] for p in holes[0]], [p[1] for p in holes[0]]
        assert min(hxs) == pytest.approx(12.0)
        assert max(hxs) == pytest.approx(20.0)
        assert min(hys) == pytest.approx(3.0)
        assert max(hys) == pytest.approx(7.0)

    def test_circle_crop(self):
        crop = validate_crop(circle=((20.0, 5.0), 12.0))
        out = transform_regions(
            [(_WIDE, [])], (), crop, scale=1.0, cut_marks=())
        assert out
        xs = [p[0] for p in out[0][0]]
        ys = [p[1] for p in out[0][0]]
        assert min(xs) >= 8.0 - 1e-6
        assert max(xs) <= 32.0 + 1e-6
        assert min(ys) >= 0.0 - 1e-6
        assert max(ys) <= 10.0 + 1e-6

    def test_break_splits_the_face(self):
        brk = [validate_break('x', 15.0, 25.0, gap=3.0)]
        out = transform_regions(
            [(_WIDE, [])], brk, None, scale=1.0, cut_marks=())
        assert len(out) == 2
        left_xs = [p[0] for p in out[0][0]]
        right_xs = [p[0] for p in out[1][0]]
        assert max(left_xs) <= 15.0 + 1e-8
        assert min(right_xs) >= 18.0 - 1e-8


# ── #3769 fold-in: full clipper tangency vs a notched outer ───────────────────

class TestOuterIsCropDiskFullClipper:
    """The clipper 64-gon is tangent to its inscribed circle on every edge.

    An offset centre at ordinary sheet scales must still read as the
    full crop disk. A notch between neighbouring samples must not.
    """

    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    def test_full_clipper_offset_centre_is_the_crop_disk(self, scale):
        center = (10.0 * scale, -7.0 * scale)
        radius = 13.0 * scale
        crop = validate_crop(circle=(center, radius))
        outer = _circle_polygon(center, radius)
        assert len(outer) == _CIRCLE_SAMPLES
        assert _outer_is_crop_disk(outer, crop, scale) is True
        closed = list(outer) + [outer[0]]
        assert _outer_is_crop_disk(closed, crop, scale) is True

    def test_notched_outer_is_not_the_crop_disk(self):
        center = (10.0, -7.0)
        radius = 13.0
        crop = validate_crop(circle=(center, radius))
        outer = list(_circle_polygon(center, radius))
        theta = math.pi / _CIRCLE_SAMPLES
        cx, cy = center
        notch = (
            cx + 0.5 * radius * math.cos(theta),
            cy + 0.5 * radius * math.sin(theta),
        )
        notched = outer[:1] + [notch] + outer[1:]
        assert _outer_is_crop_disk(outer, crop, 1.0) is True
        assert _outer_is_crop_disk(notched, crop, 1.0) is False
        for scale in (0.5, 1.0, 2.0):
            assert _outer_is_crop_disk(notched, crop, scale) is False
