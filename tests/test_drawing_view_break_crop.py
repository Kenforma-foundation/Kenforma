"""
tests/test_drawing_view_break_crop.py
=====================================
Broken views and cropped views — the 2D post-process on projected
edges. No OCC: synthetic ``HiddenLineData`` is injected the same way
``test_drawing_backend_svg.py`` already does.

A 200 mm bar with a break through 60–140 must draw shorter than 200 mm
and still print 200. A crop must clip edges at the profile. Invalid
breaks raise ``InvalidBreakError``, not a bare ``ValueError``.
"""

from __future__ import annotations

import inspect
import logging
import math
import warnings
from pathlib import Path

import pytest

from kenforma.drawing import (
    AssemblyView,
    AuxiliaryView,
    DetailView,
    Drawing,
    DrawingMetadata,
    EmptyCropWarning,
    HiddenLineData,
    InvalidBreakError,
    InvalidCropError,
    LinearDimension,
    OrthographicView,
    SectionView,
    Sheet,
    UnknownEndpointError,
)
from kenforma.drawing.annotation.dimension import _measured_length
from kenforma.drawing.annotation.ordinate import OrdinateDimension
from kenforma.drawing.annotation.tolerance import BilateralTol
from kenforma.drawing.view.break_crop import (
    DEFAULT_BREAK_GAP_MM,
    _FREEHAND_AMPLITUDE_MM,
    _clip_poly_axis,
    _point_on_or_in_ring,
    _ring_extent_at,
    apply_break_crop,
    display_point,
    source_point,
    transform_regions,
    validate_break,
    validate_crop,
)
from kenforma.drawing.view._hatching import generate_hatch_segments
from kenforma.drawing.view._hidden_line import ProjectedCurve, ProjectedPolyline

#: Containment slack, sheet millimetres (N2).
_SHEET_TOL_MM = 0.15


BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
BREAK_START = 60.0
BREAK_END = 140.0
BREAK_GAP = 4.0
REMOVED = BREAK_END - BREAK_START
DISPLAY_LENGTH = BAR_LENGTH - REMOVED + BREAK_GAP


class _MockPart:
    name = 'bar'


class _MockFace:
    def __init__(self, identifier='Bar.top'):
        self.identifier = identifier


def _bar_outline():
    return [
        (0.0, 0.0),
        (BAR_LENGTH, 0.0),
        (BAR_LENGTH, BAR_HEIGHT),
        (0.0, BAR_HEIGHT),
        (0.0, 0.0),
    ]


def _bar_view(*, hidden=None):
    left = _MockFace('Bar.left')
    right = _MockFace('Bar.right')
    view = OrthographicView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    data = HiddenLineData()
    outline = _bar_outline()
    data.visible_sharp = [list(outline)]
    # One face on each kept end so a dimension across the break can
    # resolve both anchors after the middle span is gone.
    data.face_to_polylines[left] = [[(0.0, 0.0), (0.0, BAR_HEIGHT)]]
    data.face_to_polylines[right] = [[(BAR_LENGTH, 0.0), (BAR_LENGTH, BAR_HEIGHT)]]
    if hidden:
        data.hidden_sharp = [list(hidden)]
    data.recompute_bbox()
    view._hidden_line_data = data
    return view, left, right


def _xs(polylines):
    return [pt[0] for poly in polylines for pt in poly]


def _outline_x_extents(polylines):
    groups = sorted(
        [pt[0] for pt in poly]
        for poly in polylines
    )
    return groups[0], groups[-1]


def _inject_hlr(view, data):
    view._hidden_line_data = data
    view._source_hlr = None


def _holed_section_view():
    """A 200 mm square cut face with a 120 mm square hole.

    A crop circle at the centre with r = 20 sits entirely in the
    bore — the QA1 F1 case from #3455 / #3469.
    """
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    outline = [
        (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
        (0.0, 200.0), (0.0, 0.0),
    ]
    hole = [
        (40.0, 40.0), (160.0, 40.0), (160.0, 160.0),
        (40.0, 160.0), (40.0, 40.0),
    ]
    data = HiddenLineData(visible_sharp=[list(outline)])
    data.recompute_bbox()
    _inject_hlr(view, data)
    view._source_cut_face_polylines_2d = [list(outline)]
    view._source_cut_face_regions_2d = [(list(outline), [list(hole)])]
    return view


def _holed_section_cached():
    """Production HLR leaves ``_source_hlr`` set so a later re-apply rebuilds.

    ``_inject_hlr`` used to leave it None. The first ``crop()`` then
    promotes the display copy, but a test that never crops first
    would invalidate instead of rebuilding from the source.
    """
    view = _holed_section_view()
    view._source_hlr = view._hidden_line_data
    return view


def _holed_section_source_only():
    """Cut-face hatch is stored; HLR has not run. B6 crop-before-HLR."""
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    outline = [
        (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
        (0.0, 200.0), (0.0, 0.0),
    ]
    hole = [
        (40.0, 40.0), (160.0, 40.0), (160.0, 160.0),
        (40.0, 160.0), (40.0, 40.0),
    ]
    view._source_cut_face_polylines_2d = [list(outline)]
    view._source_cut_face_regions_2d = [(list(outline), [list(hole)])]
    assert view._hidden_line_data is None
    return view


def _section_bar_view():
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    outline = _bar_outline()
    data = HiddenLineData(visible_sharp=[list(outline)])
    data.recompute_bbox()
    _inject_hlr(view, data)
    view._source_cut_face_polylines_2d = [list(outline)]
    view._source_cut_face_regions_2d = [(list(outline), [])]
    return view


def _crop_outline_span(data):
    xs = [pt[0] for poly in data.crop_outline for pt in poly]
    ys = [pt[1] for poly in data.crop_outline for pt in poly]
    return max(xs) - min(xs), max(ys) - min(ys)


def _assert_no_degenerate_polylines(data):
    categories = (
        'visible_sharp', 'visible_smooth', 'visible_outline',
        'hidden_sharp', 'hidden_smooth',
        'break_marks', 'break_marks_short', 'crop_outline',
    )
    for name in categories:
        for poly in getattr(data, name):
            pts = list(poly)
            assert len(pts) >= 2, f'{name} has a degenerate polyline'
            assert any(
                abs(pts[0][0] - p[0]) > 1e-12 or abs(pts[0][1] - p[1]) > 1e-12
                for p in pts[1:]
            ), f'{name} has a zero-length polyline'


def _assert_freehand_cut_edge(data):
    assert data.crop_outline
    assert all(len(mark) > 4 for mark in data.crop_outline)


def _assert_broken_beyond_width(view):
    """Marks, gap, and source round-trip — not only the display width."""
    data = view.hidden_line_data()
    assert data.bbox[2] - data.bbox[0] == pytest.approx(DISPLAY_LENGTH)
    gap_lo, gap_hi = BREAK_START, BREAK_START + BREAK_GAP
    for poly in data.visible_sharp:
        xs = [pt[0] for pt in poly]
        assert max(xs) <= gap_lo + 1e-8 or min(xs) >= gap_hi - 1e-8
    assert len(data.break_marks) == 2
    for mark, at in zip(data.break_marks, (BREAK_START, gap_hi)):
        assert mark[0][0] == pytest.approx(at)
        assert mark[-1][0] == pytest.approx(at)
    shown = view.to_display_local((BAR_LENGTH, 0.0))
    assert shown[0] == pytest.approx(DISPLAY_LENGTH)
    assert view.to_source_local(shown)[0] == pytest.approx(BAR_LENGTH)
    assert view.to_display_local((0.0, 0.0))[0] == pytest.approx(0.0)


def _dist_to_ring(point, ring) -> float:
    x, y = point
    pts = list(ring)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 2:
        return float('inf')
    best = float('inf')
    for a, b in zip(pts, pts[1:] + pts[:1]):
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


def _ring_samples(ring):
    pts = list(ring)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    out = list(pts)
    for a, b in zip(pts, pts[1:] + pts[:1]):
        out.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5))
        out.append((a[0] * 0.25 + b[0] * 0.75, a[1] * 0.25 + b[1] * 0.75))
    return out


def _points_inside_outline(points, outline, *, scale, sheet_tol_mm=_SHEET_TOL_MM):
    """Every point is inside the drawn outline, or within sheet-mm slack."""
    local_tol = sheet_tol_mm / (float(scale) if scale else 1.0)
    ring = list(outline)
    if ring and ring[0] != ring[-1]:
        ring = ring + [ring[0]]
    for p in points:
        if _point_in_ring(p, ring):
            continue
        if _dist_to_ring(p, ring) <= local_tol:
            continue
        return False
    return True


def _containment_samples(regions):
    samples = []
    for outer, holes in regions:
        samples.extend(_ring_samples(outer))
        for hole in holes:
            samples.extend(_ring_samples(hole))
        for a, b in generate_hatch_segments(
                outer, holes=holes, spacing_mm=1.0, angle_deg=45.0):
            samples.extend((a, b, ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)))
    return samples


def _drawn_cut_marks(view):
    data = view.hidden_line_data()
    return (
        [list(m) for m in data.crop_outline]
        + [list(m) for m in data.break_marks]
        + [list(m) for m in data.break_marks_short]
    )


def _closed_circle_outline(view, center, radius):
    """Drawn crop outline, closed."""
    marks = _drawn_cut_marks(view)
    assert marks
    if len(marks) == 1:
        ring = list(marks[0])
        if math.hypot(ring[0][0] - ring[-1][0], ring[0][1] - ring[-1][1]) < 2.0:
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            return ring
    # Partial runs (bar ∩ circle): stitch left/right waves through
    # the part edges that already close the hatched region.
    cx = center[0]
    left = [m for m in marks if sum(p[0] for p in m) / len(m) < cx]
    right = [m for m in marks if sum(p[0] for p in m) / len(m) >= cx]
    ring = []
    if left:
        pts = list(left[0])
        if pts[0][1] > pts[-1][1]:
            pts = list(reversed(pts))
        ring.extend(pts)
    if right:
        pts = list(right[0])
        if pts[0][1] < pts[-1][1]:
            pts = list(reversed(pts))
        ring.extend(pts)
    if not ring:
        ring = [q for m in marks for q in m]
    ring.append(ring[0])
    return ring


def _closed_rect_outline(view, crop):
    """Drawn left/right waves closed on the crop box."""
    marks = _drawn_cut_marks(view)
    assert marks
    return _stitch_rect_marks(marks, crop)


def _stitch_rect_marks(marks, crop):
    """Close drawn station marks against the crop rectangle corners."""
    left = [m for m in marks if abs(m[0][0] - crop.xmin) < 1.0
            and abs(m[-1][0] - crop.xmin) < 1.0]
    right = [m for m in marks if abs(m[0][0] - crop.xmax) < 1.0
             and abs(m[-1][0] - crop.xmax) < 1.0]
    ring = []
    if left:
        pts = list(left[0])
        if pts[0][1] > pts[-1][1]:
            pts = list(reversed(pts))
        ring.extend(pts)
    else:
        ring.extend([(crop.xmin, crop.ymin), (crop.xmin, crop.ymax)])
    if right:
        pts = list(right[0])
        if pts[0][1] < pts[-1][1]:
            pts = list(reversed(pts))
        ring.extend(pts)
    else:
        ring.extend([(crop.xmax, crop.ymax), (crop.xmax, crop.ymin)])
    ring.append(ring[0])
    return ring


def _ring_edges(ring):
    pts = list(ring)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


def _segments_properly_intersect(a1, a2, b1, b2, *, endpoint_tol=1e-9) -> bool:
    """Exact orientation. Touch or collinear overlap is not a crossing.

    No parallel filter: a shallow zigzag/freehand chord pair that
    actually crosses is a proper intersection (S1). Endpoint
    tolerance stays near 1e-9 so dense wave vertices are not
    swallowed.
    """
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a1, a2, b1)
    o2 = orient(a1, a2, b2)
    o3 = orient(b1, b2, a1)
    o4 = orient(b1, b2, a2)
    eps = 1e-12
    if not (
        ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps))
        and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps))
    ):
        return False
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    den = ax * by - ay * bx
    if abs(den) <= 1e-18:
        return False
    t = ((b1[0] - a1[0]) * by - (b1[1] - a1[1]) * bx) / den
    hit = (a1[0] + t * ax, a1[1] + t * ay)
    if min(
        math.hypot(hit[0] - a1[0], hit[1] - a1[1]),
        math.hypot(hit[0] - a2[0], hit[1] - a2[1]),
        math.hypot(hit[0] - b1[0], hit[1] - b1[1]),
        math.hypot(hit[0] - b2[0], hit[1] - b2[1]),
    ) <= endpoint_tol:
        return False
    return True


def _no_proper_intersection(regions, outline, *, scale=1.0) -> bool:
    """S1: no hatch segment or region edge crosses an outline edge."""
    _ = scale  # endpoint tolerance is 1e-9, not sheet-mm / scale
    outline_edges = _ring_edges(outline)
    subject = []
    for outer, holes in regions:
        subject.extend(_ring_edges(outer))
        for hole in holes:
            subject.extend(_ring_edges(hole))
        for a, b in generate_hatch_segments(
                outer, holes=holes, spacing_mm=1.0, angle_deg=45.0):
            subject.append((a, b))
    for s1, s2 in subject:
        for o1, o2 in outline_edges:
            if _segments_properly_intersect(s1, s2, o1, o2):
                return False
    return True


def _one_interior_point(regions):
    for outer, holes in regions:
        for a, b in generate_hatch_segments(
                outer, holes=holes, spacing_mm=1.0, angle_deg=45.0):
            return ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        pts = list(outer)
        if len(pts) >= 2 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if pts:
            return (
                sum(p[0] for p in pts) / len(pts),
                sum(p[1] for p in pts) / len(pts),
            )
    return None


def _ring_self_intersects(ring) -> bool:
    edges = _ring_edges(ring)
    n = len(edges)
    for i in range(n):
        a1, a2 = edges[i]
        for j in range(i + 1, n):
            # Adjacent edges share a vertex; the closing pair too.
            if abs(i - j) <= 1 or (i == 0 and j == n - 1):
                continue
            if _segments_properly_intersect(a1, a2, *edges[j]):
                return True
    return False


def _assert_inside_drawn_outline(view, outline, *, scale):
    regions = view.cut_face_regions_2d()
    assert regions
    samples = _containment_samples(regions)
    assert samples
    assert _points_inside_outline(samples, outline, scale=scale)
    interior = _one_interior_point(regions)
    assert interior is not None
    assert _points_inside_outline([interior], outline, scale=scale)


def _point_in_ring(point, ring) -> bool:
    x, y = point
    pts = list(ring)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    if len(pts) < 3:
        return False
    inside = False
    j = len(pts) - 1
    for i, (xi, yi) in enumerate(pts):
        xj, yj = pts[j]
        if (yi > y) != (yj > y):
            at = (xj - xi) * (y - yi) / (yj - yi) + xi
            if x < at:
                inside = not inside
        j = i
    return inside


# ── Geometry, no view ─────────────────────────────────────────────────────────

class TestBreakGeometry:

    def test_apply_break_crop_does_not_take_sheet(self):
        assert 'sheet' not in inspect.signature(apply_break_crop).parameters

    def test_a_break_shortens_a_200_mm_bar(self):
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        out = apply_break_crop(data, [brk], None)
        assert out.bbox is not None
        width = out.bbox[2] - out.bbox[0]
        assert width == pytest.approx(DISPLAY_LENGTH)
        assert width < BAR_LENGTH - 1.0

    def test_no_visible_edge_crosses_the_removed_span(self):
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        out = apply_break_crop(data, [brk], None)
        left_face = BREAK_START
        right_face = BREAK_START + BREAK_GAP
        for poly in out.visible_sharp:
            xs = [pt[0] for pt in poly]
            assert max(xs) <= left_face + 1e-9 or min(xs) >= right_face - 1e-9

    def test_hidden_edges_stay_hidden(self):
        hidden = [(10.0, 5.0), (190.0, 5.0)]
        data = HiddenLineData(
            visible_sharp=[_bar_outline()],
            hidden_sharp=[hidden],
        )
        data.recompute_bbox()
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        out = apply_break_crop(data, [brk], None)
        assert out.hidden_sharp
        assert not any(
            BREAK_START < pt[0] < BREAK_START + BREAK_GAP
            for poly in out.hidden_sharp for pt in poly
        )
        assert out.visible_sharp
        hidden_xs = sorted(
            (min(pt[0] for pt in poly), max(pt[0] for pt in poly))
            for poly in out.hidden_sharp
        )
        assert len(hidden_xs) == 2
        assert hidden_xs[0][0] == pytest.approx(10.0)
        assert hidden_xs[0][1] == pytest.approx(BREAK_START)
        assert hidden_xs[1][0] == pytest.approx(BREAK_START + BREAK_GAP)
        assert hidden_xs[1][1] == pytest.approx(114.0)

    def test_source_and_display_round_trip_the_kept_ends(self):
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        breaks = (brk,)
        assert display_point((0.0, 0.0), breaks) == (0.0, 0.0)
        shown = display_point((BAR_LENGTH, 0.0), breaks)
        assert shown[0] == pytest.approx(DISPLAY_LENGTH)
        back = source_point(shown, breaks)
        assert back[0] == pytest.approx(BAR_LENGTH)
        assert source_point((0.0, 0.0), breaks)[0] == pytest.approx(0.0)


class TestCropGeometry:

    def test_rectangle_clips_edges_at_the_profile(self):
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        from kenforma.drawing.view.break_crop import validate_crop

        crop = validate_crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        out = apply_break_crop(data, (), crop)
        assert out.visible_sharp
        for poly in out.visible_sharp:
            for x, y in poly:
                assert 50.0 - 1e-9 <= x <= 150.0 + 1e-9
                assert 0.0 - 1e-9 <= y <= BAR_HEIGHT + 1e-9
        xs = _xs(out.visible_sharp)
        assert min(xs) == pytest.approx(50.0)
        assert max(xs) == pytest.approx(150.0)
        assert out.crop_outline
        left_xs, right_xs = _outline_x_extents(out.crop_outline)
        assert min(left_xs) == pytest.approx(50.0, abs=2.1)
        assert max(right_xs) == pytest.approx(150.0, abs=2.1)

    def test_clip_poly_axis_keeps_an_edge_that_crosses_the_whole_slab(self):
        """S2: lo and hi are separate half-planes.

        A single pass with both bounds dropped the bar's long edges
        (both ends sit outside [50, 150] while the edge still
        crosses the window). Two passes keep them.
        """
        bar = [
            (0.0, 0.0), (200.0, 0.0), (200.0, 20.0),
            (0.0, 20.0), (0.0, 0.0),
        ]
        kept = _clip_poly_axis(bar, 0, lo=50.0, hi=150.0)
        assert kept
        xs = [p[0] for p in kept]
        ys = [p[1] for p in kept]
        assert min(xs) == pytest.approx(50.0)
        assert max(xs) == pytest.approx(150.0)
        assert min(ys) == pytest.approx(0.0)
        assert max(ys) == pytest.approx(20.0)
        assert any(
            abs(p[1] - 0.0) < 1e-9 and 50.0 - 1e-9 <= p[0] <= 150.0 + 1e-9
            for p in kept
        )
        assert any(
            abs(p[1] - 20.0) < 1e-9 and 50.0 - 1e-9 <= p[0] <= 150.0 + 1e-9
            for p in kept
        )

    def test_circle_clips_a_through_line_on_the_radius(self):
        from kenforma.drawing.view.break_crop import validate_crop

        line = [(-20.0, 0.0), (20.0, 0.0)]
        data = HiddenLineData(visible_sharp=[line])
        data.recompute_bbox()
        crop = validate_crop(circle=((0.0, 0.0), 10.0))
        out = apply_break_crop(data, (), crop)
        assert len(out.visible_sharp) == 1
        clipped = out.visible_sharp[0]
        assert len(clipped) == 2
        for x, y in clipped:
            assert math.hypot(x, y) == pytest.approx(10.0, abs=1e-8)
        assert out.bbox[0] == pytest.approx(-10.0)
        assert out.bbox[2] == pytest.approx(10.0)


# ── View API ──────────────────────────────────────────────────────────────────

class TestAddBreakOnAView:

    def test_add_break_returns_the_view_and_shortens_it(self):
        view, _left, _right = _bar_view()
        assert view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP) is view
        data = view.hidden_line_data()
        assert data.bbox[2] - data.bbox[0] == pytest.approx(DISPLAY_LENGTH)
        assert data.break_marks
        assert len(data.break_marks) == 2

    def test_dimension_across_a_break_prints_the_model_length(self):
        view, left, right = _bar_view()
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        drawn = _xs(view.hidden_line_data().visible_sharp)
        assert max(drawn) - min(drawn) == pytest.approx(DISPLAY_LENGTH)
        length = _measured_length(
            view.endpoint(left, at='centroid'),
            view.endpoint(right, at='centroid'),
        )
        assert length == pytest.approx(BAR_LENGTH)
        assert length != pytest.approx(DISPLAY_LENGTH)

    def test_dimension_uses_source_binding_when_display_drops_the_face(self):
        view, left, right = _bar_view()
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        view.hidden_line_data().face_to_polylines.clear()
        length = _measured_length(
            view.endpoint(left, at='centroid'),
            view.endpoint(right, at='centroid'),
        )
        assert length == pytest.approx(BAR_LENGTH)

    def test_two_applies_are_byte_identical(self):
        view, _left, _right = _bar_view()
        view.add_break('x', BREAK_START, BREAK_END, style='zigzag', gap=BREAK_GAP)
        first = [list(poly) for poly in view.hidden_line_data().visible_sharp]
        marks = [list(poly) for poly in view.hidden_line_data().break_marks]
        view._hidden_line_data = None
        view._store_projected(view._source_hlr)
        second = [list(poly) for poly in view.hidden_line_data().visible_sharp]
        marks2 = [list(poly) for poly in view.hidden_line_data().break_marks]
        assert first == second
        assert marks == marks2


class TestCropOnAView:

    def test_crop_rectangle_bounds_and_edge_count(self):
        view, _left, _right = _bar_view()
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        data = view.hidden_line_data()
        assert data.crop_outline
        for poly in data.visible_sharp:
            for x, y in poly:
                assert 50.0 - 1e-9 <= x <= 150.0 + 1e-9
                assert 0.0 - 1e-9 <= y <= BAR_HEIGHT + 1e-9
        # The long sides survive; the short ends sit outside the crop.
        assert len(data.visible_sharp) == 2

    def test_crop_circle_keeps_points_inside(self):
        view, _left, _right = _bar_view()
        view.crop(circle=((100.0, 10.0), 15.0))
        data = view.hidden_line_data()
        for poly in data.visible_sharp:
            for x, y in poly:
                assert math.hypot(x - 100.0, y - 10.0) <= 15.0 + 1e-8
        assert data.bbox[2] - data.bbox[0] <= 30.0 + 1e-8


class TestRefusals:

    def test_zero_width_is_invalid_break(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', 80.0, 80.0)
        assert caught.value.code == 'invalid_break'

    def test_outside_the_view_is_invalid_break(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', -40.0, -10.0)
        assert caught.value.code == 'invalid_break'

    def test_overlapping_breaks_are_invalid(self):
        view, _left, _right = _bar_view()
        view.add_break('x', 40.0, 80.0, gap=3.0)
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', 70.0, 120.0, gap=3.0)
        assert caught.value.code == 'invalid_break'

    def test_zero_area_crop_is_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidCropError) as caught:
            view.crop(rectangle=(10.0, 0.0, 10.0, 20.0))
        assert caught.value.code == 'invalid_crop'

    def test_zero_radius_crop_is_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidCropError) as caught:
            view.crop(circle=((10.0, 10.0), 0.0))
        assert caught.value.code == 'invalid_crop'

    def test_mixed_axes_are_invalid(self):
        view, _left, _right = _bar_view()
        view.add_break('x', 40.0, 80.0, gap=3.0)
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('y', 2.0, 10.0, gap=3.0)
        assert caught.value.code == 'invalid_break'

    def test_gap_not_smaller_than_span_is_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', 40.0, 50.0, gap=10.0)
        assert caught.value.code == 'invalid_break'

    def test_non_finite_values_are_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', float('nan'), 80.0)
        assert caught.value.code == 'invalid_break'
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', 40.0, float('inf'))
        assert caught.value.code == 'invalid_break'

    def test_bad_style_is_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('x', 40.0, 80.0, style='wavy')
        assert caught.value.code == 'invalid_break'

    def test_bad_direction_is_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidBreakError) as caught:
            view.add_break('z', 40.0, 80.0)
        assert caught.value.code == 'invalid_break'

    def test_both_crop_profiles_are_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidCropError) as caught:
            view.crop(rectangle=(10.0, 0.0, 40.0, 20.0),
                      circle=((20.0, 10.0), 5.0))
        assert caught.value.code == 'invalid_crop'

    def test_neither_crop_profile_is_invalid(self):
        view, _left, _right = _bar_view()
        with pytest.raises(InvalidCropError) as caught:
            view.crop()
        assert caught.value.code == 'invalid_crop'


# ── Rendered sheet ────────────────────────────────────────────────────────────

class TestRenderedSheet:

    def test_svg_draws_break_marks_and_prints_200(self, tmp_path):
        view, left, right = _bar_view()
        view.add_break('x', BREAK_START, BREAK_END, style='zigzag', gap=BREAK_GAP)
        drawing = Drawing(
            sheet=Sheet.A(scale='1:1'),
            metadata=DrawingMetadata(title='Broken bar'),
        )
        drawing.view(view)
        drawing.annotate(LinearDimension(
            from_=view.endpoint(left, at='centroid'),
            to_=view.endpoint(right, at='centroid'),
            pos=(160.0, 90.0),
            tolerance=BilateralTol(0.1),
            precision=3,
        ))
        path = tmp_path / 'broken_bar.svg'
        drawing.export(path, backend='svg')
        svg = path.read_text(encoding='utf-8')
        assert 'class="break_marks"' in svg
        assert '200.000' in svg
        assert 'class="view"' in svg

    def test_svg_draws_the_crop_outline(self, tmp_path):
        view, _left, _right = _bar_view()
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        drawing = Drawing(
            sheet=Sheet.A(scale='1:1'),
            metadata=DrawingMetadata(title='Cropped bar'),
        )
        drawing.view(view)
        path = tmp_path / 'cropped_bar.svg'
        drawing.export(path, backend='svg')
        svg = path.read_text(encoding='utf-8')
        assert 'class="crop_outline"' in svg

    def test_an_unbroken_view_does_not_emit_overlay_groups(self, tmp_path):
        view, _left, _right = _bar_view()
        drawing = Drawing(
            sheet=Sheet.A(scale='1:1'),
            metadata=DrawingMetadata(title='Plain bar'),
        )
        drawing.view(view)
        path = tmp_path / 'plain_bar.svg'
        drawing.export(path, backend='svg')
        svg = path.read_text(encoding='utf-8')
        assert 'class="break_marks"' not in svg
        assert 'class="crop_outline"' not in svg


class TestDefaultGap:

    def test_default_gap_is_the_module_constant(self):
        assert DEFAULT_BREAK_GAP_MM == 3.0
        built = validate_break('x', 10.0, 40.0)
        assert built.gap == 3.0


# ── Review pins (Drawings / OCC / QA2) ────────────────────────────────────────

BREAK_A_START, BREAK_A_END = 30.0, 70.0
BREAK_B_START, BREAK_B_END = 110.0, 150.0
TWO_GAP = 4.0
TWO_DISPLAY = BAR_LENGTH - (BREAK_A_END - BREAK_A_START) - (
    BREAK_B_END - BREAK_B_START) + TWO_GAP + TWO_GAP


class TestTwoBreaks:
    """QA2 A2 — accumulation, mark stations, round-trip, 200 mm."""

    def test_width_marks_round_trip_and_dimension(self):
        view, left, right = _bar_view()
        view.add_break('x', BREAK_A_START, BREAK_A_END, style='zigzag', gap=TWO_GAP)
        view.add_break('x', BREAK_B_START, BREAK_B_END, style='zigzag', gap=TWO_GAP)
        data = view.hidden_line_data()
        assert data.bbox[2] - data.bbox[0] == pytest.approx(TWO_DISPLAY)

        # Display stations: 30 / 34 and 74 / 78.
        stations = (30.0, 34.0, 74.0, 78.0)
        assert len(data.break_marks) == 4
        for mark, at in zip(data.break_marks, stations):
            ends = (mark[0], mark[-1])
            assert ends[0][0] == pytest.approx(at)
            assert ends[1][0] == pytest.approx(at)
            for x, _y in mark:
                assert abs(x - at) <= 1.5 + 1e-8

        breaks = tuple(view._breaks)
        assert display_point((0.0, 0.0), breaks)[0] == pytest.approx(0.0)
        assert display_point((70.0, 0.0), breaks)[0] == pytest.approx(34.0)
        assert display_point((110.0, 0.0), breaks)[0] == pytest.approx(74.0)
        shown = display_point((BAR_LENGTH, 0.0), breaks)
        assert shown[0] == pytest.approx(TWO_DISPLAY)
        assert source_point((0.0, 0.0), breaks)[0] == pytest.approx(0.0)
        assert source_point((34.0, 0.0), breaks)[0] == pytest.approx(70.0)
        assert source_point((74.0, 0.0), breaks)[0] == pytest.approx(110.0)
        assert source_point(shown, breaks)[0] == pytest.approx(BAR_LENGTH)

        length = _measured_length(
            view.endpoint(left, at='centroid'),
            view.endpoint(right, at='centroid'),
        )
        assert length == pytest.approx(BAR_LENGTH)


class TestInsideBreakRefusal:
    """Drawings S1 / OCC B2 / QA2 A1."""

    def test_centroid_inside_the_removed_span_is_unknown_endpoint(self):
        view, _left, _right = _bar_view()
        top = _MockFace('Bar.top')
        view.hidden_line_data().face_to_polylines[top] = [
            [(0.0, BAR_HEIGHT), (BAR_LENGTH, BAR_HEIGHT)],
        ]
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        with pytest.raises(UnknownEndpointError) as caught:
            view.endpoint(top, at='centroid').resolve()
        assert '60.000' in str(caught.value)
        assert '140.000' in str(caught.value)

    def test_autodim_logs_a_refused_break_anchor(self, caplog):
        from kenforma.drawing.autodim._layout import _anchor_for_intent
        from kenforma.drawing.autodim._rules import DimensionIntent

        view, _left, right = _bar_view()
        top = _MockFace('Bar.top')
        view.hidden_line_data().face_to_polylines[top] = [
            [(0.0, BAR_HEIGHT), (BAR_LENGTH, BAR_HEIGHT)],
        ]
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)

        class _Part:
            def named_face(self, ident):
                return {'Bar.top': top, 'Bar.right': right}[ident]

        intent = DimensionIntent(
            kind='linear',
            feature_refs=('Bar.top', 'Bar.right'),
            view_name='front',
            priority=1,
            suggested_pos=(160.0, 90.0),
            rationale='across the break',
            suggested_code=(
                "d.annotate(LinearDimension(\n"
                "    from_=view.endpoint(part.named_face('Bar.top'), at='centroid'),\n"
                "    to_  =view.endpoint(part.named_face('Bar.right'), at='centroid'),\n"
                "    pos=(160.000, 90.000),\n"
                "))"
            ),
        )
        with caplog.at_level(logging.WARNING, logger='kenforma.drawing.autodim._layout'):
            assert _anchor_for_intent(intent, view=view, part=_Part()) is None
        assert 'Suggest dimensions skipped an anchor inside a break' in caplog.text


class TestScaleInvariantMarks:
    """Drawings B1 — gap and marks stay constant in sheet mm."""

    def test_gap_and_amplitude_at_1_to_5_and_2_to_1(self):
        for scale, local_gap in (('1:5', 20.0), (2.0, 2.0)):
            view, _left, _right = _bar_view()
            view.scale = scale
            view._normalise_scale()
            view.add_break('x', BREAK_START, BREAK_END, style='zigzag', gap=4.0)
            data = view.hidden_line_data()
            width = data.bbox[2] - data.bbox[0]
            assert width == pytest.approx(BAR_LENGTH - REMOVED + local_gap)
            amp = 1.5 / view.effective_scale
            for mark in data.break_marks:
                xs = [pt[0] for pt in mark]
                mid = (min(xs) + max(xs)) / 2.0
                assert max(abs(x - mid) for x in xs) == pytest.approx(amp, abs=1e-6)
                ys = [pt[1] for pt in mark]
                assert min(ys) == pytest.approx(-2.0 / view.effective_scale)
                assert max(ys) == pytest.approx(
                    BAR_HEIGHT + 2.0 / view.effective_scale)

    def test_anchor_at_1_to_5_lands_on_the_drawn_right_end(self):
        view, _left, right = _bar_view()
        view.scale = '1:5'
        view._normalise_scale()
        view.add_break('x', BREAK_START, BREAK_END, gap=4.0)
        data = view.hidden_line_data()
        drawn_right = data.bbox[2]
        assert drawn_right == pytest.approx(BAR_LENGTH - REMOVED + 20.0)
        resolved = view.endpoint(right, at='centroid').resolve()
        assert resolved[0] == pytest.approx(drawn_right)
        assert view.to_source_local(resolved)[0] == pytest.approx(BAR_LENGTH)


class TestStationLocalMarks:
    """Drawings N1 — each cut face uses the profile at that station."""

    def test_stepped_bar_uses_the_end_station_for_the_right_mark(self):
        outline = [
            (0.0, 0.0), (200.0, 0.0), (200.0, 10.0), (80.0, 10.0),
            (80.0, 40.0), (0.0, 40.0), (0.0, 0.0),
        ]
        # At x=60 the profile is 0–40; at x=140 it is 0–10.
        data = HiddenLineData(visible_sharp=[outline])
        data.recompute_bbox()
        view = OrthographicView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        _inject_hlr(view, data)
        view.add_break('x', 60.0, 140.0, style='zigzag', gap=4.0)
        marks = view.hidden_line_data().break_marks
        assert len(marks) == 2
        left_ys = [pt[1] for pt in marks[0]]
        right_ys = [pt[1] for pt in marks[1]]
        assert min(left_ys) == pytest.approx(-2.0)
        assert max(left_ys) == pytest.approx(42.0)
        assert min(right_ys) == pytest.approx(-2.0)
        assert max(right_ys) == pytest.approx(12.0)


class TestCropOutlineAndCropPlusBreak:
    """QA2 N4 / N5."""

    def test_crop_outline_coordinates(self):
        view, _left, _right = _bar_view()
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        data = view.hidden_line_data()
        assert len(data.crop_outline) == 2
        stations = sorted(
            sum(pt[0] for pt in mark) / len(mark) for mark in data.crop_outline)
        assert stations[0] == pytest.approx(50.0, abs=0.5)
        assert stations[1] == pytest.approx(150.0, abs=0.5)
        for mark in data.crop_outline:
            ys = [pt[1] for pt in mark]
            assert min(ys) == pytest.approx(-2.0, abs=0.6)
            assert max(ys) == pytest.approx(BAR_HEIGHT + 2.0, abs=0.6)

    def test_crop_plus_break_does_not_draw_across_the_gap(self):
        view, _left, _right = _bar_view()
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        data = view.hidden_line_data()
        gap_lo, gap_hi = BREAK_START, BREAK_START + BREAK_GAP
        for poly in list(data.visible_sharp) + list(data.crop_outline) + list(
                data.break_marks):
            xs = [pt[0] for pt in poly]
            assert max(xs) <= gap_lo + 1.6 or min(xs) >= gap_hi - 1.6
        assert data.bbox[2] - data.bbox[0] == pytest.approx(150.0 - 50.0 - REMOVED + BREAK_GAP)
        stations = sorted(
            sum(pt[0] for pt in mark) / len(mark) for mark in data.crop_outline)
        assert stations[0] == pytest.approx(50.0, abs=0.5)
        assert stations[1] == pytest.approx(74.0, abs=0.5)


class TestEdgeEndpointsAndCurves:
    """Drawings S2 / OCC S1 / OCC B3."""

    def test_edge_endpoints_are_mapped_and_dropped_in_the_gap(self):
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.edge_endpoints = {
            'kept': (0.0, 10.0),
            'removed': (100.0, 10.0),
            'right': (BAR_LENGTH, 10.0),
        }
        data.recompute_bbox()
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        out = apply_break_crop(data, [brk], None)
        assert out.edge_endpoints['kept'][0] == pytest.approx(0.0)
        assert out.edge_endpoints['right'][0] == pytest.approx(DISPLAY_LENGTH)
        assert 'removed' not in out.edge_endpoints

    def test_unsplit_circle_keeps_a_shifted_curve(self):
        circle = ProjectedPolyline(
            [(170.0, 5.0), (180.0, 10.0), (170.0, 15.0), (160.0, 10.0), (170.0, 5.0)],
            curve=ProjectedCurve(kind='circle', center=(170.0, 10.0), radius=10.0),
        )
        data = HiddenLineData(visible_sharp=[_bar_outline(), circle])
        data.recompute_bbox()
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        out = apply_break_crop(data, [brk], None)
        circled = [p for p in out.visible_sharp if getattr(p, 'curve', None)]
        assert circled
        curve = circled[0].curve
        assert curve.kind == 'circle'
        assert curve.center[0] == pytest.approx(170.0 - REMOVED + BREAK_GAP)
        assert curve.radius == pytest.approx(10.0)

    def test_broken_crop_circle_does_not_keep_a_full_circle_curve(self):
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        crop = validate_crop(circle=((100.0, 10.0), 40.0))
        brk = validate_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        out = apply_break_crop(data, [brk], crop)
        for mark in list(out.crop_outline) + list(out.break_marks):
            assert getattr(mark, 'curve', None) is None


class TestOrdinateOnABrokenView:
    """Drawings S3."""

    def test_ordinate_past_the_break_prints_the_model_distance(self):
        view, left, right = _bar_view()
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        dim = OrdinateDimension(
            origin=view.endpoint(left, at='centroid'),
            feature=view.endpoint(right, at='centroid'),
            axis='x',
            pos=(160.0, 90.0),
        )
        assert dim._model_distance() == pytest.approx(BAR_LENGTH)


class TestSubclassViews:
    """QA2 A3 — each subclass is post-processed, not refused."""

    def test_section_hatch_is_identity_without_break_or_crop(self):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        outline = _bar_outline()
        source_polylines = [list(outline)]
        # A bare outer ring is what transform_regions would wrap as
        # (ring, []); a non-list item is what it would drop.
        source_regions = [(list(outline), []), list(outline), 'not-a-region']
        view._source_cut_face_polylines_2d = source_polylines
        view._source_cut_face_regions_2d = source_regions
        view._apply_hatch_break_crop()
        assert view._cut_face_polylines_2d is source_polylines
        assert view._cut_face_regions_2d is source_regions
        assert view.cut_face_polylines_2d() == source_polylines
        assert view.cut_face_regions_2d() == source_regions

    def test_section_hatch_is_broken_and_cropped(self):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        outline = _bar_outline()
        data = HiddenLineData(visible_sharp=[list(outline)])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view._source_cut_face_polylines_2d = [list(outline)]
        view._source_cut_face_regions_2d = [(list(outline), [])]
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        gap_lo, gap_hi = BREAK_START, BREAK_START + BREAK_GAP
        for outer, _holes in view.cut_face_regions_2d():
            xs = [pt[0] for pt in outer]
            assert max(xs) <= gap_lo + 1e-8 or min(xs) >= gap_hi - 1e-8
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        for outer, _holes in view.cut_face_regions_2d():
            for x, _y in outer:
                assert 50.0 - 1e-8 <= x <= 150.0 + 1e-8

    def test_circle_crop_keeps_a_hatch_hole(self):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        outline = _bar_outline()
        hole = [
            (90.0, 5.0), (110.0, 5.0), (110.0, 15.0),
            (90.0, 15.0), (90.0, 5.0),
        ]
        data = HiddenLineData(visible_sharp=[list(outline)])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view._source_cut_face_polylines_2d = [list(outline)]
        view._source_cut_face_regions_2d = [(list(outline), [list(hole)])]
        view.crop(circle=((100.0, 10.0), 40.0))
        holes = [h for _outer, hs in view.cut_face_regions_2d() for h in hs]
        assert holes
        assert any(_point_in_ring((100.0, 10.0), h) for h in holes)

    def test_circle_crop_marks_do_not_chord_across_angle_zero(self):
        view, _left, _right = _bar_view()
        view.crop(circle=((0.0, 10.0), 30.0))
        for mark in view.hidden_line_data().crop_outline:
            for a, b in zip(mark, mark[1:]):
                assert math.hypot(b[0] - a[0], b[1] - a[1]) < 12.0

    def test_crop_circle_inside_a_hole_emits_no_hatch(self):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        outline = [
            (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
            (0.0, 200.0), (0.0, 0.0),
        ]
        hole = [
            (40.0, 40.0), (160.0, 40.0), (160.0, 160.0),
            (40.0, 160.0), (40.0, 40.0),
        ]
        data = HiddenLineData(visible_sharp=[list(outline)])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view._source_cut_face_polylines_2d = [list(outline)]
        view._source_cut_face_regions_2d = [(list(outline), [list(hole)])]
        with pytest.warns(EmptyCropWarning):
            view.crop(circle=((100.0, 100.0), 20.0))
        assert view.cut_face_regions_2d() == []

    def test_crop_circle_inside_a_large_face_keeps_hatch(self):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        outline = [
            (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
            (0.0, 200.0), (0.0, 0.0),
        ]
        data = HiddenLineData(visible_sharp=[list(outline)])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view._source_cut_face_polylines_2d = [list(outline)]
        view._source_cut_face_regions_2d = [(list(outline), [])]
        with warnings.catch_warnings():
            warnings.simplefilter('error', EmptyCropWarning)
            view.crop(circle=((100.0, 100.0), 30.0))
        regions = view.cut_face_regions_2d()
        assert regions
        assert any(_point_in_ring((100.0, 100.0), outer) for outer, _holes in regions)
        for outer, _holes in regions:
            for x, y in outer:
                assert math.hypot(x - 100.0, y - 100.0) <= 30.0 + 1e-6

    def test_auxiliary_realigns_after_a_break(self):
        parent, _left, _right = _bar_view()
        aux = AuxiliaryView(
            part=_MockPart(), projection='front', pos=(160.0, 156.0),
            parent_view=parent, distance=36.0,
            fold_direction=(1.0, 0.0),
            placement_direction=(0.0, 1.0),
        )
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        _inject_hlr(aux, data)
        aux.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        assert aux.hidden_line_data().bbox[2] - aux.hidden_line_data().bbox[0] == (
            pytest.approx(DISPLAY_LENGTH))
        assert aux.pos == pytest.approx((122.0, 176.0))

    def test_auxiliary_realigns_when_the_parent_is_broken(self):
        parent, _left, _right = _bar_view()
        aux = AuxiliaryView(
            part=_MockPart(), projection='front', pos=(160.0, 156.0),
            parent_view=parent, distance=36.0,
            fold_direction=(1.0, 0.0),
            placement_direction=(0.0, 1.0),
        )
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        _inject_hlr(aux, data)
        aux.hidden_line_data()
        assert aux.pos == pytest.approx((160.0, 156.0))
        parent.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        assert aux.hidden_line_data().bbox[2] - aux.hidden_line_data().bbox[0] == (
            pytest.approx(BAR_LENGTH))
        assert aux.pos == pytest.approx((198.0, 176.0))

    def test_detail_inherits_the_store_hook(self):
        view = DetailView(
            part=_MockPart(), projection='front', pos=(160.0, 120.0),
            center_3d=(100.0, 10.0, 5.0), radius_3d=20.0,
        )
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        _assert_broken_beyond_width(view)

    def test_assembly_inherits_the_store_hook(self):
        view = AssemblyView(assembly=object(), projection='front', pos=(160.0, 120.0))
        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        _assert_broken_beyond_width(view)

    def test_exploded_assembly_applies_a_break(self, monkeypatch):
        from kenforma.drawing.view import assembly as drawing_asm

        data = HiddenLineData(visible_sharp=[_bar_outline()])
        data.recompute_bbox()
        seen = []

        def fake_project(assembly, look_dir, *, exploded=False,
                         explode_view=None, edge_samples=None):
            seen.append((exploded, explode_view))
            return data

        monkeypatch.setattr(drawing_asm, 'project_assembly', fake_project)
        view = AssemblyView(
            assembly=object(), projection='front', pos=(160.0, 120.0),
            exploded=True, explode_view='service',
        )
        view.add_break('x', BREAK_START, BREAK_END, gap=BREAK_GAP)
        _assert_broken_beyond_width(view)
        assert seen == [(True, 'service')]


class TestHatchStaysInsideFreehandOutline:
    """QA1 F2 / #3470 — hatch must not poke past the wavy cut edge."""

    def _section(self, outline, *, scale=1.0, regions=None, holes=None):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        view.scale = scale
        view._normalise_scale()
        data = HiddenLineData(visible_sharp=[list(outline)])
        data.recompute_bbox()
        _inject_hlr(view, data)
        view._source_cut_face_polylines_2d = [list(outline)]
        if regions is not None:
            view._source_cut_face_regions_2d = regions
        elif holes:
            view._source_cut_face_regions_2d = [(list(outline), [list(h) for h in holes])]
        else:
            view._source_cut_face_regions_2d = [(list(outline), [])]
        return view

    def _square(self):
        return [
            (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
            (0.0, 200.0), (0.0, 0.0),
        ]

    @pytest.mark.parametrize('scale', [1.0, 2.0, 0.5])
    def test_circle_crop_hatch_stays_inside_the_drawn_outline(self, scale):
        view = self._section(self._square(), scale=scale)
        center, radius = (100.0, 100.0), 13.0
        view.crop(circle=(center, radius))
        outline = _closed_circle_outline(view, center, radius)
        radii = [math.hypot(x - center[0], y - center[1]) for x, y in outline]
        amp = _FREEHAND_AMPLITUDE_MM / view.effective_scale
        assert max(radii) - min(radii) > 0.7 * amp
        _assert_inside_drawn_outline(view, outline, scale=view.effective_scale)
        for outer, _holes in view.cut_face_regions_2d():
            for x, y in outer:
                assert math.hypot(x - center[0], y - center[1]) <= radius + 1e-6

    def test_bar_circle_crop_hatch_stays_inside_the_drawn_outline(self):
        view = self._section(_bar_outline())
        center, radius = (100.0, 10.0), 13.0
        view.crop(circle=(center, radius))
        outline = _closed_circle_outline(view, center, radius)
        _assert_inside_drawn_outline(view, outline, scale=1.0)

    def test_exact_circle_hatch_would_overshoot_by_about_two_sheet_mm(self):
        """The pre-fix clip (exact crop circle) is the ~2.3 mm poke."""
        center, radius = (100.0, 100.0), 13.0
        n = 64
        exact = [
            (center[0] + radius * math.cos(2.0 * math.pi * i / n),
             center[1] + radius * math.sin(2.0 * math.pi * i / n))
            for i in range(n)
        ]
        view = self._section(self._square())
        view.crop(circle=(center, radius))
        outline = _closed_circle_outline(view, center, radius)
        old_samples = []
        for a, b in generate_hatch_segments(exact, spacing_mm=1.0, angle_deg=45.0):
            old_samples.extend((a, b, ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)))
        assert not _points_inside_outline(
            old_samples, outline, scale=1.0, sheet_tol_mm=_SHEET_TOL_MM)

    @pytest.mark.parametrize('style', ['freehand', 'zigzag'])
    def test_rectangle_crop_hatch_stays_inside_the_drawn_outline(self, style):
        view = self._section(_bar_outline())
        crop_box = (50.0, 0.0, 150.0, BAR_HEIGHT)
        view.crop(rectangle=crop_box, style=style)
        crop = view._crop
        outline = _closed_rect_outline(view, crop)
        _assert_inside_drawn_outline(view, outline, scale=1.0)

    def test_short_region_follows_the_drawn_mark_phase(self):
        """B1: a face shorter than the station uses the drawn mark, not its own span."""
        bar = _bar_outline()
        short = [
            (50.0, 5.0), (80.0, 5.0), (80.0, 12.0), (50.0, 12.0), (50.0, 5.0),
        ]
        view = self._section(
            bar,
            regions=[(list(bar), []), (list(short), [])],
        )
        view._source_cut_face_polylines_2d = [list(bar), list(short)]
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        crop = view._crop
        outline = _closed_rect_outline(view, crop)
        _assert_inside_drawn_outline(view, outline, scale=1.0)
        marks = [list(m) for m in view.hidden_line_data().crop_outline]
        left = min(marks, key=lambda m: sum(p[0] for p in m) / len(m))
        short_outers = [
            o for o, _ in view.cut_face_regions_2d()
            if max(p[1] for p in o) < 15.0
        ]
        assert short_outers
        on_cut = [p for p in short_outers[0] if abs(p[0] - 50.0) < 3.0]
        assert on_cut
        for x, y in on_cut:
            waved = None
            for a, b in zip(left, left[1:]):
                if min(a[1], b[1]) - 1e-6 <= y <= max(a[1], b[1]) + 1e-6:
                    if abs(b[1] - a[1]) < 1e-12:
                        waved = 0.5 * (a[0] + b[0])
                    else:
                        t = (y - a[1]) / (b[1] - a[1])
                        waved = a[0] + t * (b[0] - a[0])
                    break
            if waved is None:
                continue
            assert x + 1e-6 >= waved - _SHEET_TOL_MM

    @pytest.mark.parametrize('style', ['freehand', 'zigzag'])
    def test_break_hatch_stays_inside_the_drawn_marks(self, style):
        view = self._section(_bar_outline())
        view.add_break('x', BREAK_START, BREAK_END, style=style, gap=BREAK_GAP)
        data = view.hidden_line_data()
        marks = list(data.break_marks_short or data.break_marks)
        assert len(marks) == 2
        left_mark, right_mark = marks[0], marks[1]
        left_outline = (
            [(0.0, 0.0), (0.0, BAR_HEIGHT)]
            + list(reversed(list(left_mark)))
            + [(0.0, 0.0)]
        )
        right_outline = (
            list(right_mark)
            + [(DISPLAY_LENGTH, BAR_HEIGHT), (DISPLAY_LENGTH, 0.0),
               right_mark[0]]
        )
        regions = view.cut_face_regions_2d()
        assert len(regions) == 2
        left_region = min(regions, key=lambda item: min(p[0] for p in item[0]))
        right_region = max(regions, key=lambda item: max(p[0] for p in item[0]))
        assert _points_inside_outline(
            _containment_samples([left_region]), left_outline, scale=1.0)
        assert _points_inside_outline(
            _containment_samples([right_region]), right_outline, scale=1.0)

    @pytest.mark.parametrize('scale', [2.0, 0.5])
    def test_zigzag_circle_crop_at_non_unit_scale(self, scale):
        view = self._section(self._square(), scale=scale)
        center, radius = (100.0, 100.0), 30.0
        view.crop(circle=(center, radius), style='zigzag')
        outline = _closed_circle_outline(view, center, radius)
        _assert_inside_drawn_outline(view, outline, scale=view.effective_scale)

    def test_hole_on_a_freehand_cut_follows_the_outline(self):
        hole = [
            (90.0, 90.0), (130.0, 90.0), (130.0, 110.0),
            (90.0, 110.0), (90.0, 90.0),
        ]
        view = self._section(self._square(), holes=[hole])
        center, radius = (100.0, 100.0), 13.0
        view.crop(circle=(center, radius))
        outline = _closed_circle_outline(view, center, radius)
        _assert_inside_drawn_outline(view, outline, scale=1.0)
        holes = [h for _o, hs in view.cut_face_regions_2d() for h in hs]
        assert holes
        for h in holes:
            for x, y in h:
                if abs(math.hypot(x - center[0], y - center[1]) - radius) < 1.0:
                    assert math.hypot(x - center[0], y - center[1]) <= radius + 1e-6

    def test_cut_face_polylines_follow_the_same_outline(self):
        view = self._section(_bar_outline())
        center, radius = (100.0, 10.0), 13.0
        view.crop(circle=(center, radius))
        outline = _closed_circle_outline(view, center, radius)
        samples = []
        for poly in view.cut_face_polylines_2d():
            samples.extend(_ring_samples(poly))
        assert samples
        assert _points_inside_outline(samples, outline, scale=1.0)

    def test_conform_does_not_invent_a_region_from_an_empty_clip(self):
        """#3485 keys off transform_regions returning [] for a crop in a hole."""
        outline = self._square()
        hole = [
            (40.0, 40.0), (160.0, 40.0), (160.0, 160.0),
            (40.0, 160.0), (40.0, 40.0),
        ]
        crop = validate_crop(circle=((100.0, 100.0), 20.0), style='freehand')
        assert transform_regions([(outline, [hole])], (), crop, scale=1.0) == []

    def test_conform_does_not_drop_a_surviving_region(self):
        view = self._section(self._square())
        view.crop(circle=((100.0, 100.0), 30.0))
        before = transform_regions(
            view._source_cut_face_regions_2d, (), view._crop, scale=1.0)
        assert before
        assert len(view.cut_face_regions_2d()) == len(before)

    def test_transform_regions_pulls_circle_hatch_off_the_exact_radius(self):
        center, radius = (0.0, 0.0), 13.0
        n = 64
        disk = [
            (radius * math.cos(2.0 * math.pi * i / n),
             radius * math.sin(2.0 * math.pi * i / n))
            for i in range(n)
        ]
        disk.append(disk[0])
        crop = validate_crop(circle=(center, radius), style='freehand')
        (outer, _holes), = transform_regions([(disk, [])], (), crop, scale=1.0)
        radii = [math.hypot(x, y) for x, y in outer]
        assert min(radii) < radius - 1.0
        assert max(radii) <= radius + 1e-6

    def test_thin_web_at_one_to_two_does_not_self_intersect(self):
        """S3: 1.5 mm web at 1:2; freehand amplitude is ~4 mm local.

        S2 thin-web limitation: the wave is taller than the face, so
        the pull is skipped and hatch stays on the ruled station. That
        sliver is material the drawn wave marks as removed (pre-PR,
        not a regression). Containment is against the source face, not
        the drawn crop outline.
        """
        web = [
            (50.0, 0.0), (51.5, 0.0), (51.5, 40.0),
            (50.0, 40.0), (50.0, 0.0),
        ]
        view = self._section(self._square(), scale=0.5, regions=[(web, [])])
        view._source_cut_face_polylines_2d = [list(web)]
        view.crop(rectangle=(50.0, -10.0, 150.0, 50.0))
        amp = _FREEHAND_AMPLITUDE_MM / view.effective_scale
        assert amp > 1.5
        regions = view.cut_face_regions_2d()
        assert regions
        (outer, holes), = regions
        assert not _ring_self_intersects(outer)
        for x, y in outer:
            assert 50.0 - 1e-6 <= x <= 51.5 + 1e-6
            assert 0.0 - 1e-6 <= y <= 40.0 + 1e-6
        samples = _containment_samples(regions)
        assert _points_inside_outline(samples, web, scale=view.effective_scale)
        assert _no_proper_intersection(regions, web, scale=view.effective_scale)
        assert len(view.cut_face_regions_2d()) == 1
        # Ruled station: the left edge was not pulled onto the wave.
        on_cut = [p for p in outer if abs(p[0] - 50.0) < 1e-6]
        assert on_cut

    def test_segments_properly_intersect_uses_exact_orientation(self):
        """S1: exact orientation; touch/collinear allowed; no parallel skip."""
        assert _segments_properly_intersect(
            (0.0, 0.0), (2.0, 2.0), (0.0, 2.0), (2.0, 0.0))
        # T-junction / endpoint touch.
        assert not _segments_properly_intersect(
            (0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (1.0, 1.0))
        # Collinear overlap.
        assert not _segments_properly_intersect(
            (0.0, 0.0), (2.0, 0.0), (1.0, 0.0), (3.0, 0.0))
        # Shallow crossing (~18° from parallel, |cos| ≈ 0.95). The
        # old filter skipped this; exact orientation must keep it.
        assert _segments_properly_intersect(
            (0.0, 0.0), (10.0, 0.0),
            (0.0, 0.5), (10.0, -0.5),
        )

    def _u_section(self):
        """U opening right: 5 mm left web, slot, far leg at x=80."""
        return [
            (50.0, 0.0), (80.0, 0.0), (80.0, 10.0),
            (55.0, 10.0), (55.0, 30.0), (80.0, 30.0),
            (80.0, 40.0), (50.0, 40.0), (50.0, 0.0),
        ]

    def test_u_section_uses_the_first_interior_crossing(self):
        """S3: a U clamp stops at the near web, not the far leg."""
        u = self._u_section()
        assert _ring_extent_at(
            u, 0, 20.0, +1, station=50.0) == pytest.approx(55.0)
        assert _ring_extent_at(
            u, 0, 20.0, +1, station=50.0) < 80.0
        assert _ring_extent_at(
            u, 0, 5.0, +1, station=50.0) == pytest.approx(80.0)
        left = (50.0, 20.0)
        other_leg = (70.0, 5.0)
        assert _point_on_or_in_ring(u, other_leg)
        assert not _point_on_or_in_ring(u, other_leg, from_point=left)
        view = self._section(self._square(), regions=[(list(u), [])])
        view._source_cut_face_polylines_2d = [list(u)]
        view.crop(rectangle=(50.0, -5.0, 90.0, 45.0))
        regions = view.cut_face_regions_2d()
        assert regions
        (outer, _holes), = regions
        assert not _ring_self_intersects(outer)
        for x, y in outer:
            if 10.0 + 1e-6 < y < 30.0 - 1e-6:
                assert x <= 55.0 + 1e-6


class TestBackendsEmitOverlays:
    """Drawings B2 / QA2 N2."""

    def _drawing(self, view):
        drawing = Drawing(
            sheet=Sheet.A(scale='1:1'),
            metadata=DrawingMetadata(title='Broken bar'),
        )
        drawing.view(view)
        return drawing

    def test_pdf_emits_break_marks_and_crop_outline(self, tmp_path):
        pytest.importorskip('reportlab')
        from kenforma.drawing.backend import pdf as pdf_mod

        def n_paths(view, name):
            drawn = {'n': 0}
            orig = pdf_mod._draw_polyline

            def counted(canvas, polyline):
                drawn['n'] += 1
                return orig(canvas, polyline)

            pdf_mod._draw_polyline = counted
            try:
                self._drawing(view).export(tmp_path / f'{name}.pdf', backend='pdf')
            finally:
                pdf_mod._draw_polyline = orig
            return drawn['n']

        broken, _l, _r = _bar_view()
        broken.add_break('x', BREAK_START, BREAK_END, style='zigzag', gap=BREAK_GAP)
        cropped, _l, _r = _bar_view()
        cropped.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        plain, _l, _r = _bar_view()
        n_broken = n_paths(broken, 'broken')
        n_cropped = n_paths(cropped, 'cropped')
        n_plain = n_paths(plain, 'plain')
        assert n_broken > n_plain
        assert n_cropped > n_plain
        assert (tmp_path / 'broken.pdf').stat().st_size > (
            tmp_path / 'plain.pdf').stat().st_size
        assert (tmp_path / 'cropped.pdf').stat().st_size > (
            tmp_path / 'plain.pdf').stat().st_size

    def test_dxf_emits_break_marks_and_crop_outline(self, tmp_path):
        ezdxf = pytest.importorskip('ezdxf')

        def n_poly(path):
            doc = ezdxf.readfile(str(path))
            return len(list(doc.modelspace().query('POLYLINE')))

        broken, _l, _r = _bar_view()
        broken.add_break('x', BREAK_START, BREAK_END, style='zigzag', gap=BREAK_GAP)
        cropped, _l, _r = _bar_view()
        cropped.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        plain, _l, _r = _bar_view()
        for view, name in ((broken, 'broken'), (cropped, 'cropped'), (plain, 'plain')):
            self._drawing(view).export(tmp_path / f'{name}.dxf', backend='dxf')
        assert n_poly(tmp_path / 'broken.dxf') > n_poly(tmp_path / 'plain.dxf')
        assert n_poly(tmp_path / 'cropped.dxf') > n_poly(tmp_path / 'plain.dxf')
        doc = ezdxf.readfile(str(tmp_path / 'broken.dxf'))
        assert not list(doc.modelspace().query('CIRCLE'))

    def test_latex_emits_break_marks_and_crop_outline(self, tmp_path):
        broken, _l, _r = _bar_view()
        broken.add_break('x', BREAK_START, BREAK_END, style='zigzag', gap=BREAK_GAP)
        cropped, _l, _r = _bar_view()
        cropped.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        plain, _l, _r = _bar_view()
        for view, name in ((broken, 'broken'), (cropped, 'cropped'), (plain, 'plain')):
            self._drawing(view).export(tmp_path / f'{name}.tex', backend='latex')
        broken_tex = (tmp_path / 'broken.tex').read_text(encoding='utf-8')
        cropped_tex = (tmp_path / 'cropped.tex').read_text(encoding='utf-8')
        plain_tex = (tmp_path / 'plain.tex').read_text(encoding='utf-8')
        assert broken_tex.count('\\draw') > plain_tex.count('\\draw')
        assert cropped_tex.count('\\draw') > plain_tex.count('\\draw')

    def test_unbroken_view_emits_neither_overlay_in_svg(self, tmp_path):
        view, _l, _r = _bar_view()
        self._drawing(view).export(tmp_path / 'plain.svg', backend='svg')
        svg = (tmp_path / 'plain.svg').read_text(encoding='utf-8')
        assert 'class="break_marks"' not in svg
        assert 'class="break_marks_short"' not in svg
        assert 'class="crop_outline"' not in svg


class TestShortBreakStyle:
    """Lead 2 Q1 / Q2 — freehand short, zigzag long, crop default freehand."""

    def test_freehand_uses_the_short_break_category(self):
        view, _left, _right = _bar_view()
        view.add_break('x', BREAK_START, BREAK_END, style='freehand', gap=BREAK_GAP)
        data = view.hidden_line_data()
        assert data.break_marks_short
        assert not data.break_marks

    def test_crop_default_is_freehand_not_a_ruled_rectangle(self):
        view, _left, _right = _bar_view()
        view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        data = view.hidden_line_data()
        assert data.crop_outline
        assert all(len(mark) > 4 for mark in data.crop_outline)

    def test_short_break_width_follows_the_drawing_standard(self):
        from kenforma.drawing.backend._styles import (
            LINE_WIDTH_DIMENSION,
            LINE_WIDTH_VISIBLE_SHARP,
            short_break_width_mm,
        )
        asme_metric = Sheet.A4(scale='1:1', projection='third_angle')
        iso_metric = Sheet.A4(scale='1:1', projection='first_angle')
        asme_inch = Sheet.A(scale='1:1', projection='third_angle')
        # Sheet.A4() stays third_angle (ASME). A metric ISO sheet must
        # pass first_angle or the short break is the thick ASME stroke.
        assert Sheet.A4().projection == 'third_angle'
        assert short_break_width_mm(Sheet.A4()) == LINE_WIDTH_VISIBLE_SHARP
        assert short_break_width_mm(asme_metric) == LINE_WIDTH_VISIBLE_SHARP
        assert short_break_width_mm(asme_inch) == LINE_WIDTH_VISIBLE_SHARP
        assert short_break_width_mm(iso_metric) == LINE_WIDTH_DIMENSION


class TestCropInsideAHole:
    """QA1 F1 / #3469 — a crop inside a hole must not vanish silently.

    Hatch stays empty (already pinned). The view keeps a bbox so the
    freehand cut-edge and the section caption still land, and
    ``EmptyCropWarning`` names SECTION A-A. Orthographic views and a
    crop inside a large cut face stay quiet. F2/F3 are out of scope.
    """

    def test_crop_circle_inside_a_hole_warns(self):
        view = _holed_section_view()
        with pytest.warns(
                EmptyCropWarning,
                match=(
                    r'SECTION A-A: the crop circle at '
                    r'\(100\.000, 100\.000\) r=20\.000 sits inside a hole'
                ),
        ) as caught:
            view.crop(circle=((100.0, 100.0), 20.0))
        assert view.cut_face_regions_2d() == []
        assert Path(caught[0].filename).resolve() == Path(__file__).resolve()
        data = view.hidden_line_data()
        _assert_freehand_cut_edge(data)
        _assert_no_degenerate_polylines(data)

    def test_crop_circle_inside_a_hole_keeps_the_label(self):
        view = _holed_section_view()
        with pytest.warns(EmptyCropWarning):
            view.crop(circle=((100.0, 100.0), 20.0))
        data = view.hidden_line_data()
        assert data.bbox == pytest.approx((80.0, 80.0, 120.0, 120.0))
        _assert_freehand_cut_edge(data)
        _assert_no_degenerate_polylines(data)
        args = view.label_draw_args()
        assert args is not None
        assert args[2] == 'SECTION A-A'

    def test_crop_circle_inside_a_hole_still_draws_on_the_sheet(self, tmp_path):
        view = _holed_section_view()
        with pytest.warns(EmptyCropWarning):
            view.crop(circle=((100.0, 100.0), 20.0))
        drawing = Drawing(
            sheet=Sheet.A(scale='1:1'),
            metadata=DrawingMetadata(title='Crop in hole'),
        )
        drawing.view(view)
        path = tmp_path / 'crop_in_hole.svg'
        drawing.export(path, backend='svg')
        svg = path.read_text(encoding='utf-8')
        assert 'class="view"' in svg
        assert 'class="crop_outline"' in svg
        assert 'SECTION A-A' in svg
        start = svg.index('class="crop_outline"')
        chunk = svg[start:start + 2000]
        assert chunk.count(' L ') > 4

    def test_a_crop_that_keeps_geometry_does_not_warn(self):
        view, _left, _right = _bar_view()
        with warnings.catch_warnings():
            warnings.simplefilter('error', EmptyCropWarning)
            view.crop(rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT))
        assert view.hidden_line_data().visible_sharp

    def test_rectangle_crop_inside_a_hole_warns(self):
        view = _holed_section_view()
        with pytest.warns(
                EmptyCropWarning,
                match=(
                    r'SECTION A-A: the crop rectangle '
                    r'\(90\.000, 90\.000, 110\.000, 110\.000\) '
                    r'sits inside a hole'
                ),
        ):
            view.crop(rectangle=(90.0, 90.0, 110.0, 110.0))
        assert view.cut_face_regions_2d() == []
        data = view.hidden_line_data()
        assert data.bbox == pytest.approx((90.0, 90.0, 110.0, 110.0))
        _assert_freehand_cut_edge(data)
        _assert_no_degenerate_polylines(data)

    def test_empty_crop_keeps_bbox_after_break_and_1_2_sheet(self, tmp_path):
        view = _holed_section_cached()
        with pytest.warns(EmptyCropWarning, match='sits inside a hole'):
            view.crop(circle=((100.0, 100.0), 20.0))
        with warnings.catch_warnings():
            warnings.simplefilter('error', EmptyCropWarning)
            view.add_break('x', 170.0, 190.0, gap=4.0)
            drawing = Drawing(
                sheet=Sheet.A(scale='1:2'),
                metadata=DrawingMetadata(title='Crop in hole at 1:2'),
            )
            drawing.view(view)
            path = tmp_path / 'crop_in_hole_1_2.svg'
            drawing.export(path, backend='svg')
        data = view.hidden_line_data()
        assert data.bbox == pytest.approx((80.0, 80.0, 120.0, 120.0))
        _assert_freehand_cut_edge(data)
        svg = path.read_text(encoding='utf-8')
        assert 'class="view"' in svg
        assert 'class="crop_outline"' in svg
        assert 'SECTION A-A' in svg

    def test_empty_crop_outside_material_does_not_say_inside_a_hole(self):
        view = _holed_section_view()
        with pytest.warns(EmptyCropWarning) as caught:
            view.crop(circle=((300.0, 100.0), 20.0))
        message = str(caught[0].message)
        assert 'meets no cut-face material' in message
        assert 'inside a hole' not in message
        assert view.cut_face_regions_2d() == []
        data = view.hidden_line_data()
        assert data.bbox == pytest.approx((280.0, 80.0, 320.0, 120.0))

    def test_crop_before_hlr_warns_at_the_crop_call(self):
        view = _holed_section_source_only()
        with pytest.warns(EmptyCropWarning, match='sits inside a hole') as caught:
            view.crop(circle=((100.0, 100.0), 20.0))
        assert Path(caught[0].filename).resolve() == Path(__file__).resolve()
        assert view.cut_face_regions_2d() == []

    def test_empty_crop_warns_once_per_crop(self):
        view = _holed_section_view()
        with pytest.warns(EmptyCropWarning) as caught:
            view.crop(circle=((100.0, 100.0), 20.0))
            view._reapply_break_crop()
            view._apply_hatch_break_crop()
            view.hidden_line_data()
        assert len(caught) == 1
        assert view.hidden_line_data().bbox == pytest.approx(
            (80.0, 80.0, 120.0, 120.0))
        with pytest.warns(EmptyCropWarning) as caught_again:
            view.crop(circle=((100.0, 100.0), 20.0))
        assert len(caught_again) == 1

    def test_a_missed_plane_does_not_claim_inside_a_hole(self):
        view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
        view._source_cut_face_polylines_2d = []
        view._source_cut_face_regions_2d = []
        with warnings.catch_warnings():
            warnings.simplefilter('error', EmptyCropWarning)
            view.crop(circle=((100.0, 100.0), 20.0))

    def test_placement_at_a_new_scale_reapplies_cut_edge_and_gap(self):
        crop_rect = (50.0, 0.0, 150.0, BAR_HEIGHT)

        def apply(view):
            view.add_break('x', BREAK_START, BREAK_END, gap=4.0)
            view.crop(rectangle=crop_rect)

        early = _section_bar_view()
        apply(early)
        span_at_1 = _crop_outline_span(early.hidden_line_data())
        width_at_1 = (
            early.hidden_line_data().bbox[2] - early.hidden_line_data().bbox[0]
        )

        Drawing(
            sheet=Sheet.A(scale='1:2'),
            metadata=DrawingMetadata(title='crop then place'),
        ).view(early)
        after = early.hidden_line_data()

        late = _section_bar_view()
        Drawing(
            sheet=Sheet.A(scale='1:2'),
            metadata=DrawingMetadata(title='place then crop'),
        ).view(late)
        apply(late)
        late_data = late.hidden_line_data()

        assert after.bbox[2] - after.bbox[0] == pytest.approx(
            late_data.bbox[2] - late_data.bbox[0])
        assert _crop_outline_span(after) == pytest.approx(
            _crop_outline_span(late_data))
        assert after.bbox[2] - after.bbox[0] == pytest.approx(
            150.0 - 50.0 - REMOVED + 8.0)
        assert width_at_1 == pytest.approx(150.0 - 50.0 - REMOVED + 4.0)
        assert _crop_outline_span(after)[0] != pytest.approx(span_at_1[0])
