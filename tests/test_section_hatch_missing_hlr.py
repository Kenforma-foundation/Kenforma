"""
tests/test_section_hatch_missing_hlr.py
======================================
#3487 N4 — SectionView hatch outlines and filled regions must follow
one cut-mark policy when hidden-line data is unavailable.

``_apply_hatch_break_crop`` used to pass ``cut_marks=[]`` whenever
``_hidden_line_data`` was None. ``transform_polylines`` then skipped
conforming (exact clip) while ``transform_regions`` styled a circular
crop through ``_style_circle_loop``. An empty HLR mark list is a real
collection and stays exact; missing HLR rebuilds styled marks once
from the union of hatch sources so the two representations cannot
pick independent wave phases.

No OCC. Cut-face geometry is stored on the view the same way
``test_drawing_view_break_crop.py`` already does.

#3764 N2 — line/fill geometric alignment uses a 0.01 mm sheet-space
edge-distance budget. Chord / styled-amplitude slack stays 0.15 mm
and is not the alignment assertion.
"""

from __future__ import annotations

import copy
import math
import warnings

import pytest

from kenforma.drawing import EmptyCropWarning, HiddenLineData, SectionView
from kenforma.drawing.view.break_crop import (
    _FREEHAND_AMPLITUDE_MM,
    _ZIGZAG_AMPLITUDE_MM,
    transform_polylines,
    transform_regions,
    validate_crop,
)


#: Containment / chord slack, sheet millimetres — same budget as break-crop N2.
#: Distinct from line/fill alignment; do not reuse that check here.
_SHEET_TOL_MM = 0.15

#: Line/fill geometric alignment, sheet millimetres (#3764 N2).
_ALIGN_SHEET_TOL_MM = 0.01

_DISK_CENTER = (0.0, 0.0)
_DISK_RADIUS = 13.0

BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
BREAK_START = 60.0
BREAK_END = 140.0
BREAK_GAP = 4.0


class _MockPart:
    name = 'pad'


def _disk(center=_DISK_CENTER, radius=_DISK_RADIUS, n=64):
    cx, cy = center
    pts = [
        (cx + radius * math.cos(2.0 * math.pi * i / n),
         cy + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]
    pts.append(pts[0])
    return pts


def _bar_outline():
    return [
        (0.0, 0.0),
        (BAR_LENGTH, 0.0),
        (BAR_LENGTH, BAR_HEIGHT),
        (0.0, BAR_HEIGHT),
        (0.0, 0.0),
    ]


def _short_face():
    return [
        (50.0, 5.0), (80.0, 5.0), (80.0, 12.0),
        (50.0, 12.0), (50.0, 5.0),
    ]


def _holed_square():
    outline = [
        (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
        (0.0, 200.0), (0.0, 0.0),
    ]
    hole = [
        (40.0, 40.0), (160.0, 40.0), (160.0, 160.0),
        (40.0, 160.0), (40.0, 40.0),
    ]
    return outline, hole


def _section(polylines, regions, *, scale=1.0):
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    view._source_cut_face_polylines_2d = polylines
    view._source_cut_face_regions_2d = regions
    assert view._hidden_line_data is None
    return view


def _inject_hlr(view, visible):
    data = HiddenLineData(visible_sharp=[list(p) for p in visible if p])
    data.recompute_bbox()
    view._hidden_line_data = data
    view._source_hlr = None
    return data


def _open_ring(points):
    pts = list(points)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _dist_point_to_ring(point, ring) -> float:
    """Nearest distance from ``point`` to a ring, in view-local millimetres."""
    x, y = point
    pts = _open_ring(ring)
    if len(pts) < 2:
        return float('inf')
    closed = list(pts) + [pts[0]]
    best = float('inf')
    for a, b in zip(closed, closed[1:]):
        dx, dy = b[0] - a[0], b[1] - a[1]
        span = dx * dx + dy * dy
        if span <= 1e-18:
            dist = math.hypot(x - a[0], y - a[1])
        else:
            t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / span))
            dist = math.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy))
        if dist < best:
            best = dist
    return best


def _edge_samples(ring):
    """Vertices plus edge midpoints — segment distance, not vertex identity."""
    pts = _open_ring(ring)
    if len(pts) < 2:
        return list(pts)
    samples = list(pts)
    closed = pts + [pts[0]]
    for a, b in zip(closed, closed[1:]):
        samples.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5))
    return samples


def _rings_edge_distance(a, b) -> float:
    """Symmetric polyline edge distance in view-local millimetres."""
    if not a or not b:
        return float('inf')
    d_ab = max(_dist_point_to_ring(p, b) for p in _edge_samples(a))
    d_ba = max(_dist_point_to_ring(p, a) for p in _edge_samples(b))
    return max(d_ab, d_ba)


def _local_tol(scale, sheet_tol_mm=_SHEET_TOL_MM) -> float:
    return sheet_tol_mm / (float(scale) if scale else 1.0)


def _align_local_tol(scale) -> float:
    """View-local millimetres for the 0.01 mm sheet alignment budget."""
    return _local_tol(scale, _ALIGN_SHEET_TOL_MM)


def _sheet_translate(ring, sheet_mm, scale, *, dx=1.0, dy=0.0):
    """Translate ``ring`` by ``sheet_mm`` on the sheet (view-local / scale)."""
    mag = math.hypot(dx, dy) or 1.0
    local = sheet_mm / (float(scale) if scale else 1.0)
    ux, uy = dx / mag, dy / mag
    return [(p[0] + local * ux, p[1] + local * uy) for p in ring]


def _assert_rings_agree(line_ring, region_ring, *, scale):
    """Crop-boundary geometry follows one policy (sheet-mm edge distance)."""
    line_ring = list(line_ring)
    region_ring = list(region_ring)
    assert line_ring and region_ring
    dist = _rings_edge_distance(line_ring, region_ring)
    tol = _align_local_tol(scale)
    assert dist <= tol, (
        f'line/fill rings disagree by {dist:.6f} view-mm '
        f'(budget {tol:.6f} view-mm = {_ALIGN_SHEET_TOL_MM} sheet-mm '
        f'/ scale {scale})'
    )


def _radius_spread(ring, center) -> tuple:
    cx, cy = center
    radii = [math.hypot(p[0] - cx, p[1] - cy) for p in ring]
    return min(radii), max(radii)


def _amplitude_mm(style, scale) -> float:
    sheet = (
        _ZIGZAG_AMPLITUDE_MM if style == 'zigzag' else _FREEHAND_AMPLITUDE_MM
    )
    return sheet / (float(scale) if scale else 1.0)


def _assert_styled_circle(ring, center, radius, *, style, scale):
    lo, hi = _radius_spread(ring, center)
    amp = _amplitude_mm(style, scale)
    assert hi - lo > 0.7 * amp
    assert hi <= radius + _local_tol(scale)


def _assert_exact_circle(ring, center, radius, *, scale):
    lo, hi = _radius_spread(ring, center)
    tol = _local_tol(scale)
    assert hi - lo <= tol
    assert abs(lo - radius) <= tol
    assert abs(hi - radius) <= tol


def _disk_pair(*, extra_polylines=(), extra_regions=()):
    disk = _disk()
    polylines = [list(p) for p in extra_polylines] + [list(disk)]
    regions = list(extra_regions) + [(list(disk), [])]
    return polylines, regions, disk


def _longest_polyline(polylines):
    assert polylines
    return max(polylines, key=len)


def _snapshot_source(view):
    return (
        id(view._source_cut_face_polylines_2d),
        id(view._source_cut_face_regions_2d),
        copy.deepcopy(view._source_cut_face_polylines_2d),
        copy.deepcopy(view._source_cut_face_regions_2d),
    )


def _assert_source_unmutated(view, snapshot):
    pid, rid, polys, regions = snapshot
    assert id(view._source_cut_face_polylines_2d) == pid
    assert id(view._source_cut_face_regions_2d) == rid
    assert view._source_cut_face_polylines_2d == polys
    assert view._source_cut_face_regions_2d == regions


# ── Missing HLR: circular crop ────────────────────────────────────────────────

class TestMissingHlrCircleCrop:
    """Line hatch and filled regions share one styled crop boundary."""

    @pytest.mark.parametrize('style', ['freehand', 'zigzag'])
    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    def test_line_and_region_follow_one_styled_policy(self, style, scale):
        polylines, regions, disk = _disk_pair()
        view = _section(polylines, regions, scale=scale)
        snap = _snapshot_source(view)
        view.crop(circle=(_DISK_CENTER, _DISK_RADIUS), style=style)

        line = _longest_polyline(view.cut_face_polylines_2d())
        (outer, holes), = view.cut_face_regions_2d()
        assert holes == []
        _assert_styled_circle(
            line, _DISK_CENTER, _DISK_RADIUS, style=style, scale=scale)
        _assert_styled_circle(
            outer, _DISK_CENTER, _DISK_RADIUS, style=style, scale=scale)
        _assert_rings_agree(line, outer, scale=scale)
        _assert_source_unmutated(view, snap)

        first_line = [list(p) for p in view.cut_face_polylines_2d()]
        first_regions = copy.deepcopy(view.cut_face_regions_2d())
        view._apply_hatch_break_crop()
        assert [list(p) for p in view.cut_face_polylines_2d()] == first_line
        assert view.cut_face_regions_2d() == first_regions
        _assert_source_unmutated(view, snap)

    def test_asymmetric_extents_share_one_wave_phase(self):
        """A long bar in the polyline list must not phase-shift the disk."""
        bar = _bar_outline()
        polylines, regions, _disk = _disk_pair(extra_polylines=[bar])
        # Region list stays the tight disk; polyline list is the bar+disk
        # union. Independent fallback would rebuild marks from each list's
        # own bbox.
        assert max(p[0] for p in polylines[0]) == BAR_LENGTH
        assert max(p[0] for p in regions[0][0]) == pytest.approx(_DISK_RADIUS)
        view = _section(polylines, regions, scale=1.0)
        view.crop(circle=(_DISK_CENTER, _DISK_RADIUS), style='freehand')
        line = _longest_polyline(view.cut_face_polylines_2d())
        (outer, _holes), = view.cut_face_regions_2d()
        _assert_rings_agree(line, outer, scale=1.0)
        _assert_styled_circle(
            outer, _DISK_CENTER, _DISK_RADIUS,
            style='freehand', scale=1.0)

    def test_asymmetric_rectangle_uses_the_union_wave(self):
        """Short region + long polyline: both follow the long-span wave."""
        bar = _bar_outline()
        short = _short_face()
        view = _section(
            [list(bar), list(short)],
            [(list(short), [])],
        )
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT), style='freehand')
        short_polys = [
            p for p in view.cut_face_polylines_2d()
            if p and max(pt[1] for pt in p) <= 12.0 + 1e-6
            and min(pt[1] for pt in p) >= 5.0 - 1e-6
        ]
        (outer, _holes), = view.cut_face_regions_2d()
        assert short_polys
        on_cut = [p for p in outer if abs(p[0] - 50.0) < 3.0]
        assert on_cut
        xs = [p[0] for p in on_cut]
        amp = _FREEHAND_AMPLITUDE_MM
        assert max(xs) - min(xs) > 0.5 * amp
        for p in on_cut:
            assert min(
                _dist_point_to_ring(p, poly) for poly in short_polys
            ) <= _align_local_tol(1.0)


# ── HLR present ───────────────────────────────────────────────────────────────

class TestLiveHlrCutMarks:
    """Known live marks govern both representations; empty stays exact."""

    def test_nonempty_live_marks_govern_line_and_region(self):
        polylines, regions, disk = _disk_pair()
        view = _section(polylines, regions)
        _inject_hlr(view, [disk])
        view.crop(circle=(_DISK_CENTER, _DISK_RADIUS), style='freehand')
        data = view.hidden_line_data()
        live = (
            [list(p) for p in data.crop_outline]
            + [list(p) for p in data.break_marks]
            + [list(p) for p in data.break_marks_short]
        )
        assert live
        line = _longest_polyline(view.cut_face_polylines_2d())
        (outer, _holes), = view.cut_face_regions_2d()
        _assert_rings_agree(line, outer, scale=1.0)
        expect_line = _longest_polyline(transform_polylines(
            view._source_cut_face_polylines_2d, (), view._crop,
            scale=1.0, cut_marks=live))
        (expect_outer, _), = transform_regions(
            view._source_cut_face_regions_2d, (), view._crop,
            scale=1.0, cut_marks=live)
        _assert_rings_agree(line, expect_line, scale=1.0)
        _assert_rings_agree(outer, expect_outer, scale=1.0)

    def test_empty_live_marks_stay_exact_on_both(self):
        polylines, regions, disk = _disk_pair()
        view = _section(polylines, regions)
        _inject_hlr(view, [disk])
        assert view._hidden_line_data.crop_outline == []
        assert view._hidden_line_data.break_marks == []
        view._crop = validate_crop(
            circle=(_DISK_CENTER, _DISK_RADIUS), style='freehand')
        view._apply_hatch_break_crop()
        line = _longest_polyline(view.cut_face_polylines_2d())
        (outer, _holes), = view.cut_face_regions_2d()
        _assert_rings_agree(line, outer, scale=1.0)
        _assert_exact_circle(line, _DISK_CENTER, _DISK_RADIUS, scale=1.0)
        _assert_exact_circle(outer, _DISK_CENTER, _DISK_RADIUS, scale=1.0)


# ── Identity, empty crop, rectangular/break regressions ───────────────────────

class TestIdentityAndEmptyCrop:
    def test_no_break_no_crop_preserves_list_identity(self):
        disk = _disk()
        source_polylines = [list(disk)]
        source_regions = [(list(disk), []), list(disk), 'not-a-region']
        view = _section(source_polylines, source_regions)
        view._apply_hatch_break_crop()
        assert view._cut_face_polylines_2d is source_polylines
        assert view._cut_face_regions_2d is source_regions
        assert view.cut_face_polylines_2d() == source_polylines
        assert view.cut_face_regions_2d() == source_regions

    def test_crop_inside_a_convex_hole_stays_empty_and_warns_once(self):
        outline, hole = _holed_square()
        view = _section(
            [list(outline)],
            [(list(outline), [list(hole)])],
        )
        expected = (
            'SECTION A-A: the crop circle at (100.000, 100.000) '
            'r=20.000 sits inside a hole. The section has no cut-face '
            'hatch and no projected edge.'
        )
        with pytest.warns(EmptyCropWarning) as caught:
            view.crop(circle=((100.0, 100.0), 20.0))
        assert len(caught) == 1
        assert str(caught[0].message) == expected
        assert view.cut_face_regions_2d() == []
        n_before = len(caught)
        with warnings.catch_warnings(record=True) as again:
            warnings.simplefilter('always', EmptyCropWarning)
            view._apply_hatch_break_crop()
            view._reapply_break_crop()
        assert sum(
            1 for item in again if issubclass(item.category, EmptyCropWarning)
        ) == 0
        assert n_before == 1
        assert view.cut_face_regions_2d() == []

    def test_crop_outside_material_pins_the_no_material_sentence(self):
        outline, hole = _holed_square()
        view = _section(
            [list(outline)],
            [(list(outline), [list(hole)])],
        )
        expected = (
            'SECTION A-A: the crop circle at (300.000, 100.000) '
            'r=20.000 meets no cut-face material. The section has no '
            'cut-face hatch and no projected edge.'
        )
        with pytest.warns(EmptyCropWarning) as caught:
            view.crop(circle=((300.0, 100.0), 20.0))
        assert str(caught[0].message) == expected
        assert view.cut_face_regions_2d() == []


class TestRectangularCropAndBreakRegressions:
    """Shared caller behaviour already pinned on the HLR-present path."""

    def test_rectangle_crop_clips_hatch_to_the_box(self):
        bar = _bar_outline()
        view = _section([list(bar)], [(list(bar), [])])
        _inject_hlr(view, [bar])
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT), style='freehand')
        for poly in view.cut_face_polylines_2d():
            for x, y in poly:
                assert 50.0 - 1e-8 <= x <= 150.0 + 1e-8
                assert 0.0 - 1e-8 <= y <= BAR_HEIGHT + 1e-8
        for outer, _holes in view.cut_face_regions_2d():
            for x, y in outer:
                assert 50.0 - 1e-8 <= x <= 150.0 + 1e-8
                assert 0.0 - 1e-8 <= y <= BAR_HEIGHT + 1e-8
        assert view.cut_face_regions_2d()
        assert view.cut_face_polylines_2d()

    def test_break_splits_hatch_around_the_gap(self):
        bar = _bar_outline()
        view = _section([list(bar)], [(list(bar), [])])
        _inject_hlr(view, [bar])
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        gap_lo, gap_hi = BREAK_START, BREAK_START + BREAK_GAP
        for outer, _holes in view.cut_face_regions_2d():
            xs = [pt[0] for pt in outer]
            assert max(xs) <= gap_lo + 1e-8 or min(xs) >= gap_hi - 1e-8
        for poly in view.cut_face_polylines_2d():
            xs = [pt[0] for pt in poly]
            assert max(xs) <= gap_lo + 1e-8 or min(xs) >= gap_hi - 1e-8
        assert len(view.cut_face_regions_2d()) == 2


# ── #3764 N2: 0.01 mm sheet alignment budget ─────────────────────────────────

def _styled_generated_rings(scale, style='freehand'):
    polylines, regions, _disk = _disk_pair()
    view = _section(polylines, regions, scale=scale)
    view.crop(circle=(_DISK_CENTER, _DISK_RADIUS), style=style)
    line = _longest_polyline(view.cut_face_polylines_2d())
    (outer, holes), = view.cut_face_regions_2d()
    assert holes == []
    return line, outer


class TestLineFillAlignmentBudget:
    """Line/fill edge distance is 0.01 mm sheet; 0.02–0.10 mm offsets fail."""

    def test_chord_slack_stays_distinct_from_alignment(self):
        assert _SHEET_TOL_MM == pytest.approx(0.15)
        assert _ALIGN_SHEET_TOL_MM == pytest.approx(0.01)
        assert _local_tol(0.5) == pytest.approx(0.30)
        assert _local_tol(1.0) == pytest.approx(0.15)
        assert _local_tol(2.0) == pytest.approx(0.075)
        assert _align_local_tol(0.5) == pytest.approx(0.02)
        assert _align_local_tol(1.0) == pytest.approx(0.01)
        assert _align_local_tol(2.0) == pytest.approx(0.005)

    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    def test_align_tol_is_sheet_budget_over_scale(self, scale):
        assert _align_local_tol(scale) == pytest.approx(
            _ALIGN_SHEET_TOL_MM / scale)

    @pytest.mark.parametrize('style', ['freehand', 'zigzag'])
    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    def test_generated_marks_meet_align_budget(self, style, scale):
        line, outer = _styled_generated_rings(scale, style=style)
        dist = _rings_edge_distance(line, outer)
        assert dist <= _align_local_tol(scale)
        _assert_rings_agree(line, outer, scale=scale)

    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    @pytest.mark.parametrize('sheet_off', [0.02, 0.10])
    def test_sheet_space_offset_fails_through_the_helper(self, scale, sheet_off):
        """A 0.02 / 0.10 mm sheet offset is rejected at every view scale.

        The failure path is ``_assert_rings_agree`` reporting the measured
        edge distance, not a comparison against the tolerance constant.
        """
        line, outer = _styled_generated_rings(scale)
        _assert_rings_agree(line, outer, scale=scale)
        perturbed = _sheet_translate(outer, sheet_off, scale)
        dist = _rings_edge_distance(outer, perturbed)
        local_off = sheet_off / scale
        assert dist == pytest.approx(local_off, rel=1e-9, abs=1e-12)
        assert dist > _align_local_tol(scale)
        with pytest.raises(
                AssertionError, match='line/fill rings disagree by') as caught:
            _assert_rings_agree(outer, perturbed, scale=scale)
        msg = str(caught.value)
        assert f'{dist:.6f}' in msg
        assert f'{_align_local_tol(scale):.6f}' in msg

    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    def test_same_sheet_error_is_classified_the_same(self, scale):
        """0.02 mm sheet fails and 0.005 mm sheet passes at 0.5, 1, and 2."""
        square = [
            (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0),
        ]
        fail_ring = _sheet_translate(square, 0.02, scale)
        pass_ring = _sheet_translate(square, 0.005, scale)
        fail_dist = _rings_edge_distance(square, fail_ring)
        pass_dist = _rings_edge_distance(square, pass_ring)
        tol = _align_local_tol(scale)
        assert fail_dist == pytest.approx(0.02 / scale, rel=1e-9, abs=1e-12)
        assert pass_dist == pytest.approx(0.005 / scale, rel=1e-9, abs=1e-12)
        assert fail_dist > tol
        assert pass_dist <= tol
        with pytest.raises(AssertionError, match='line/fill rings disagree by'):
            _assert_rings_agree(square, fail_ring, scale=scale)
        _assert_rings_agree(square, pass_ring, scale=scale)

    @pytest.mark.parametrize('scale', [0.5, 1.0, 2.0])
    def test_sub_budget_numerical_noise_is_accepted(self, scale):
        line, outer = _styled_generated_rings(scale)
        noisy = _sheet_translate(outer, 1e-9, scale)
        dist = _rings_edge_distance(outer, noisy)
        assert dist == pytest.approx(1e-9 / scale, rel=1e-6, abs=1e-18)
        assert dist <= _align_local_tol(scale)
        _assert_rings_agree(outer, noisy, scale=scale)
        _assert_rings_agree(line, noisy, scale=scale)

    def test_collinear_resample_is_not_vertex_list_identity(self):
        """Extra edge midpoints change the vertex list; edge distance stays 0."""
        square = [
            (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0),
        ]
        denser = []
        pts = square[:-1]
        for a, b in zip(pts, pts[1:] + pts[:1]):
            denser.append(a)
            denser.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5))
        denser.append(denser[0])
        assert denser != square
        assert len(denser) != len(square)
        assert _rings_edge_distance(square, denser) == pytest.approx(0.0, abs=1e-12)
        _assert_rings_agree(square, denser, scale=1.0)

    def test_rotated_start_vertex_still_agrees(self):
        square = [
            (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0),
        ]
        rotated = [
            (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0), (10.0, 0.0),
        ]
        assert square != rotated
        assert _rings_edge_distance(square, rotated) == pytest.approx(
            0.0, abs=1e-12)
        _assert_rings_agree(square, rotated, scale=1.0)

    def test_mid_edge_sheet_bulge_is_rejected(self):
        """A 0.02 mm mid-edge offset fails even though endpoints coincide."""
        square = [
            (0.0, 0.0), (10.0, 0.0), (10.0, 10.0), (0.0, 10.0), (0.0, 0.0),
        ]
        bulged = [
            (0.0, 0.0), (5.0, 0.02), (10.0, 0.0),
            (10.0, 10.0), (0.0, 10.0), (0.0, 0.0),
        ]
        dist = _rings_edge_distance(square, bulged)
        assert dist == pytest.approx(0.02, rel=1e-6, abs=1e-9)
        assert dist > _align_local_tol(1.0)
        with pytest.raises(AssertionError, match='line/fill rings disagree by'):
            _assert_rings_agree(square, bulged, scale=1.0)
