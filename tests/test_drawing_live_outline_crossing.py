"""
tests/test_drawing_live_outline_crossing.py
==========================================
#3487 N3/C1 — hatch segments and region edges must not cross the live
drawn crop/break outline.

``tests/test_drawing_view_break_crop.py`` already samples point
containment against a stitched outline. Its ``_no_proper_intersection``
helper is only invoked on a synthetic thin web, so the circular /
rectangular / broken section fixtures never assert segment crossing
against the HLR polylines that are actually drawn. Re-stitching also
makes the conformed region ring vertex-distinct from those marks; that
mismatch must not disable the check.

Oracle: independent orientation proper-intersection with a 0.01 mm
sheet-space endpoint allowance (divided by view scale) for shared
boundary contacts. No parallel-angle skip, no vertex-list identity
gate, and not the production conforming algorithm. A clear interior
crossing stays a failure under nearby resampling.

No OCC. Synthetic ``HiddenLineData`` is injected the same way the
break/crop tests already do. Production ``break_crop.py`` / ``section.py``
are not edited.
"""

from __future__ import annotations

import copy
import math
from dataclasses import dataclass

import pytest

from kenforma.drawing import HiddenLineData, SectionView
from kenforma.drawing.view._hatching import generate_hatch_segments


#: Sheet-millimetre endpoint budget for legitimate boundary numerical
#: noise. View-local allowance is this value divided by view scale.
_SHEET_ENDPOINT_TOL_MM = 0.01

_SCALES = (0.5, 1.0, 2.0)

BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
BREAK_START = 60.0
BREAK_END = 140.0
BREAK_GAP = 4.0

_SQUARE = [
    (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
    (0.0, 200.0), (0.0, 0.0),
]
_BAR = [
    (0.0, 0.0), (BAR_LENGTH, 0.0), (BAR_LENGTH, BAR_HEIGHT),
    (0.0, BAR_HEIGHT), (0.0, 0.0),
]

#: C opening right. A chord through the bay has both ends in material
#: and still crosses two outline edges.
_CONCAVE = [
    (0.0, 0.0), (10.0, 0.0), (10.0, 3.0), (3.0, 3.0),
    (3.0, 7.0), (10.0, 7.0), (10.0, 10.0), (0.0, 10.0),
    (0.0, 0.0),
]
_CONCAVE_CHORD = ((5.0, 1.5), (5.0, 8.5))


class _MockPart:
    name = 'pad'


# ── Independent geometry oracle ───────────────────────────────────────────────

def _endpoint_tol(scale) -> float:
    """View-local millimetres for the 0.01 mm sheet endpoint budget."""
    return _SHEET_ENDPOINT_TOL_MM / (float(scale) if scale else 1.0)


def _open_ring(points):
    pts = list(points)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _orient(p, q, r) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _hit_point(a1, a2, b1, b2):
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    den = ax * by - ay * bx
    if abs(den) <= 1e-18:
        return None
    t = ((b1[0] - a1[0]) * by - (b1[1] - a1[1]) * bx) / den
    return (a1[0] + t * ax, a1[1] + t * ay)


def _nearest_endpoint(hit, a1, a2, b1, b2) -> float:
    return min(
        math.hypot(hit[0] - a1[0], hit[1] - a1[1]),
        math.hypot(hit[0] - a2[0], hit[1] - a2[1]),
        math.hypot(hit[0] - b1[0], hit[1] - b1[1]),
        math.hypot(hit[0] - b2[0], hit[1] - b2[1]),
    )


def _segments_interior_cross(a1, a2, b1, b2, *, endpoint_tol) -> bool:
    """True when AB and CD cross away from every endpoint.

    Shared endpoints, T-junctions, tangency and collinear overlap are
    not crossings. There is no parallel-angle skip: a shallow pair that
    actually crosses is a crossing. ``endpoint_tol`` is view-local mm
    (sheet budget / scale) and only waives a hit near a vertex, not a
    mid-edge interior crossing.
    """
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    eps = 1e-12
    if not (
        ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps))
        and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps))
    ):
        return False
    hit = _hit_point(a1, a2, b1, b2)
    if hit is None:
        return False
    return _nearest_endpoint(hit, a1, a2, b1, b2) > endpoint_tol


@dataclass(frozen=True)
class _Crossing:
    subject: tuple
    outline: tuple
    hit: tuple
    nearest_end: float
    kind: str


@dataclass(frozen=True)
class _Scan:
    n_hatch: int
    n_subject: int
    n_outline: int
    n_pairs: int
    crossings: tuple


def _scan_crossings(subjects, outline_edges, *, scale) -> _Scan:
    """Compare every subject edge to every live outline edge."""
    tol = _endpoint_tol(scale)
    crossings = []
    n_pairs = 0
    n_hatch = 0
    for item in subjects:
        if len(item) == 3:
            s1, s2, kind = item
        else:
            s1, s2 = item
            kind = 'edge'
        if kind == 'hatch':
            n_hatch += 1
        for o1, o2 in outline_edges:
            n_pairs += 1
            if not _segments_interior_cross(
                    s1, s2, o1, o2, endpoint_tol=tol):
                continue
            hit = _hit_point(s1, s2, o1, o2)
            crossings.append(_Crossing(
                subject=(s1, s2),
                outline=(o1, o2),
                hit=hit,
                nearest_end=_nearest_endpoint(hit, s1, s2, o1, o2),
                kind=kind,
            ))
    return _Scan(
        n_hatch=n_hatch,
        n_subject=len(subjects),
        n_outline=len(outline_edges),
        n_pairs=n_pairs,
        crossings=tuple(crossings),
    )


def _polyline_edges(poly):
    """Consecutive edges, closing a sampled loop that was stored open.

    A full circular crop is 64 samples without repeating vertex 0; the
    first-to-last gap is one chord. Station marks (rectangle / break)
    span much more than a typical edge and stay open.
    """
    pts = _open_ring(poly)
    if len(pts) < 2:
        return []
    edges = list(zip(pts, pts[1:]))
    if len(pts) < 3:
        return edges
    chords = [
        math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in edges
    ]
    median = sorted(chords)[len(chords) // 2]
    gap = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
    if median > 0.0 and gap <= 2.0 * median:
        edges.append((pts[-1], pts[0]))
    return edges


def _ring_edges(ring):
    pts = _open_ring(ring)
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


def _point_in_ring(point, ring) -> bool:
    x, y = point
    pts = _open_ring(ring)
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


def _reverse_poly(poly):
    return list(reversed(list(poly)))


def _densify_edges(edges, *, at=(1.0 / 3.0, 2.0 / 3.0)):
    """Subdivide each edge at interior parameters. Vertices differ."""
    out = []
    for a, b in edges:
        prev = a
        for t in at:
            nxt = (a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]))
            out.append((prev, nxt))
            prev = nxt
        out.append((prev, b))
    return out


def _mid_edge_crossing(outline_edges, *, scale, length=2.0):
    """A chord through the middle of a long live outline edge."""
    a, b = max(
        outline_edges,
        key=lambda e: math.hypot(e[1][0] - e[0][0], e[1][1] - e[0][1]),
    )
    span = math.hypot(b[0] - a[0], b[1] - a[1])
    # Midpoint must sit outside the endpoint allowance, including after
    # 1/3–2/3 subdivision of a dense freehand wave.
    assert span > 2.0 * _endpoint_tol(scale), (
        f'longest live outline edge is only {span:.6f} mm '
        f'(endpoint tol {_endpoint_tol(scale):.6f} mm)'
    )
    mx, my = (a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5
    nx, ny = -(b[1] - a[1]) / span, (b[0] - a[0]) / span
    h = length * 0.5
    return ((mx - nx * h, my - ny * h), (mx + nx * h, my + ny * h))


# ── Live SectionView / HiddenLineData fixtures ────────────────────────────────

def _inject_hlr(view, outline):
    data = HiddenLineData(visible_sharp=[list(outline)])
    data.recompute_bbox()
    view._hidden_line_data = data
    view._source_hlr = None
    view._source_cut_face_polylines_2d = [list(outline)]
    view._source_cut_face_regions_2d = [(list(outline), [])]
    return view


def _section(outline, *, scale=1.0):
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    return _inject_hlr(view, outline)


def _apply_kind(view, kind):
    if kind == 'circle_freehand':
        view.crop(circle=((100.0, 100.0), 13.0), style='freehand')
    elif kind == 'circle_zigzag':
        view.crop(circle=((100.0, 100.0), 30.0), style='zigzag')
    elif kind == 'rect_freehand':
        view.crop(
            rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT), style='freehand')
    elif kind == 'rect_zigzag':
        view.crop(
            rectangle=(50.0, 0.0, 150.0, BAR_HEIGHT), style='zigzag')
    elif kind == 'break_freehand':
        view.add_break(
            'x', BREAK_START, BREAK_END, style='freehand', gap=BREAK_GAP)
    elif kind == 'break_zigzag':
        view.add_break(
            'x', BREAK_START, BREAK_END, style='zigzag', gap=BREAK_GAP)
    elif kind == 'bar_circle_freehand':
        view.crop(circle=((100.0, 10.0), 13.0), style='freehand')
    else:
        raise AssertionError(f'unknown live kind {kind!r}')
    return view


def _live_view(kind, scale):
    outline = _BAR if kind.startswith(('rect', 'break', 'bar_')) else _SQUARE
    return _apply_kind(_section(outline, scale=scale), kind)


def _live_cut_marks(view):
    """Polylines HLR already drew — not a restyled second phase."""
    data = view.hidden_line_data()
    marks = (
        [list(p) for p in data.crop_outline]
        + [list(p) for p in data.break_marks]
        + [list(p) for p in data.break_marks_short]
    )
    assert marks, 'expected live crop_outline / break marks'
    return marks


def _outline_edges_from_marks(marks):
    edges = []
    for mark in marks:
        edges.extend(_polyline_edges(mark))
    assert edges, 'live outline produced no edges'
    return edges


def _live_subjects(view):
    """Hatch segments plus closed region/hole edges from the live view."""
    scale = view.effective_scale
    spacing = view.hatch_spacing_mm / (scale if scale else 1.0)
    regions = view.cut_face_regions_2d()
    assert regions, 'expected nonempty cut-face regions'
    subjects = []
    hatch = []
    for outer, holes in regions:
        for a, b in _ring_edges(outer):
            subjects.append((a, b, 'region'))
        for hole in holes:
            for a, b in _ring_edges(hole):
                subjects.append((a, b, 'region'))
        segs = generate_hatch_segments(
            outer,
            holes=holes,
            angle_deg=view.hatch_angle_deg,
            spacing_mm=spacing,
        )
        hatch.extend(segs)
        for a, b in segs:
            subjects.append((a, b, 'hatch'))
    assert hatch, 'expected generated hatch segments'
    assert subjects, 'expected hatch/region subject edges'
    return regions, hatch, subjects


def _source_snapshot(view):
    data = view.hidden_line_data()
    return (
        id(view._source_cut_face_polylines_2d),
        id(view._source_cut_face_regions_2d),
        copy.deepcopy(view._source_cut_face_polylines_2d),
        copy.deepcopy(view._source_cut_face_regions_2d),
        [list(p) for p in data.crop_outline],
        [list(p) for p in data.break_marks],
        [list(p) for p in data.break_marks_short],
        copy.deepcopy(view.cut_face_regions_2d()),
    )


def _assert_source_unmutated(view, snap):
    pid, rid, polys, regions, crop, brk, brk_s, live_regions = snap
    data = view.hidden_line_data()
    assert id(view._source_cut_face_polylines_2d) == pid
    assert id(view._source_cut_face_regions_2d) == rid
    assert view._source_cut_face_polylines_2d == polys
    assert view._source_cut_face_regions_2d == regions
    assert [list(p) for p in data.crop_outline] == crop
    assert [list(p) for p in data.break_marks] == brk
    assert [list(p) for p in data.break_marks_short] == brk_s
    assert view.cut_face_regions_2d() == live_regions


def _assert_no_live_crossings(view) -> _Scan:
    marks = _live_cut_marks(view)
    outline_edges = _outline_edges_from_marks(marks)
    regions, hatch, subjects = _live_subjects(view)
    scan = _scan_crossings(
        subjects, outline_edges, scale=view.effective_scale)
    assert scan.n_hatch == len(hatch)
    assert scan.n_subject == len(subjects)
    assert scan.n_outline == len(outline_edges)
    assert scan.n_pairs > 0
    assert scan.n_pairs == scan.n_subject * scan.n_outline
    if scan.crossings:
        first = scan.crossings[0]
        n_hatch_x = sum(1 for c in scan.crossings if c.kind == 'hatch')
        n_region_x = sum(1 for c in scan.crossings if c.kind == 'region')
        raise AssertionError(
            f'{len(scan.crossings)} prohibited crossing(s) of the live '
            f'drawn outline at scale={view.effective_scale} '
            f'(pairs={scan.n_pairs}, hatch={scan.n_hatch}, '
            f'hatch_cross={n_hatch_x}, region_cross={n_region_x}, '
            f'sheet budget {_SHEET_ENDPOINT_TOL_MM} mm). '
            f'First kind={first.kind} subject={first.subject} '
            f'outline={first.outline} hit={first.hit} '
            f'nearest_end={first.nearest_end:.6f} view-mm'
        )
    assert not scan.crossings
    assert regions
    return scan


def _assert_injected_crossing_fails(subjects, outline_edges, *, scale):
    """Copy the subject set, splice one interior chord, expect failure."""
    original = list(subjects)
    chord = _mid_edge_crossing(outline_edges, scale=scale)
    injected = list(original)
    injected.append((chord[0], chord[1], 'hatch'))
    clean = _scan_crossings(original, outline_edges, scale=scale)
    dirty = _scan_crossings(injected, outline_edges, scale=scale)
    assert clean.n_pairs > 0
    assert not clean.crossings
    assert original == list(subjects)
    assert dirty.n_pairs == clean.n_pairs + len(outline_edges)
    assert dirty.crossings
    assert any(
        c.subject == chord for c in dirty.crossings
    ), dirty.crossings[:3]
    return clean, dirty


# ── Live fixtures ─────────────────────────────────────────────────────────────

#: Circular / rectangular / broken-section fixtures whose live marks
#: currently satisfy the 0.01 mm sheet endpoint budget.
_LIVE_KINDS = (
    'circle_freehand',
    'circle_zigzag',
    'rect_freehand',
    'rect_zigzag',
    'break_freehand',
    'break_zigzag',
)


class TestLiveOutlineNoCrossing:
    """Acceptance 1/4: real HLR marks, nonempty subjects, counted pairs."""

    @pytest.mark.parametrize('kind', _LIVE_KINDS)
    @pytest.mark.parametrize('scale', _SCALES)
    def test_hatch_and_region_do_not_cross_live_marks(self, kind, scale):
        view = _live_view(kind, scale)
        snap = _source_snapshot(view)
        regions, _hatch, subjects = _live_subjects(view)
        marks = _live_cut_marks(view)
        # Re-stitching / subdivision: vertex lists need not match.
        region_verts = [tuple(p) for p in regions[0][0]]
        mark_verts = [tuple(p) for m in marks for p in m]
        assert region_verts != mark_verts
        scan = _assert_no_live_crossings(view)
        _assert_injected_crossing_fails(
            subjects,
            _outline_edges_from_marks(marks),
            scale=view.effective_scale,
        )
        _assert_source_unmutated(view, snap)
        assert scan.n_pairs > 0
        assert scan.n_hatch > 0
        assert scan.n_outline > 0

    @pytest.mark.parametrize('kind', _LIVE_KINDS)
    @pytest.mark.parametrize('scale', _SCALES)
    def test_reversed_marks_keep_the_same_sheet_verdict(self, kind, scale):
        view = _live_view(kind, scale)
        marks = _live_cut_marks(view)
        _regions, _hatch, subjects = _live_subjects(view)
        forward = _outline_edges_from_marks(marks)
        reversed_marks = [_reverse_poly(m) for m in marks]
        backward = _outline_edges_from_marks(reversed_marks)
        assert [tuple(p) for m in marks for p in m] != [
            tuple(p) for m in reversed_marks for p in m
        ]
        a = _scan_crossings(subjects, forward, scale=scale)
        b = _scan_crossings(subjects, backward, scale=scale)
        assert a.n_pairs > 0 and b.n_pairs > 0
        assert a.n_pairs == b.n_pairs
        assert not a.crossings
        assert not b.crossings

    @pytest.mark.parametrize('kind', _LIVE_KINDS)
    @pytest.mark.parametrize('scale', _SCALES)
    def test_restitch_subdivision_does_not_disable_the_check(
            self, kind, scale):
        view = _live_view(kind, scale)
        marks = _live_cut_marks(view)
        _regions, _hatch, subjects = _live_subjects(view)
        outline = _outline_edges_from_marks(marks)
        dense = _densify_edges(outline)
        assert dense != outline
        assert len(dense) > len(outline)
        a = _scan_crossings(subjects, outline, scale=scale)
        b = _scan_crossings(subjects, dense, scale=scale)
        assert a.n_pairs > 0 and b.n_pairs > a.n_pairs
        assert not a.crossings
        assert not b.crossings
        # Injection still fails against the subdivided outline.
        _assert_injected_crossing_fails(subjects, dense, scale=scale)


# ── Adversarial oracle (independent of live product output) ───────────────────

class TestOracleInteriorAndContact:
    """Acceptance 2/3: sheet-mm budget, concave chord, contacts that pass."""

    def test_endpoint_allowance_is_sheet_budget_over_scale(self):
        assert _endpoint_tol(0.5) == pytest.approx(0.02)
        assert _endpoint_tol(1.0) == pytest.approx(0.01)
        assert _endpoint_tol(2.0) == pytest.approx(0.005)

    def test_concave_chord_with_interior_endpoints_is_rejected(self):
        a, b = _CONCAVE_CHORD
        assert _point_in_ring(a, _CONCAVE)
        assert _point_in_ring(b, _CONCAVE)
        outline = _ring_edges(_CONCAVE)
        scan = _scan_crossings([(a, b, 'hatch')], outline, scale=1.0)
        assert scan.n_pairs == len(outline) > 0
        assert scan.crossings
        crossed = {c.outline for c in scan.crossings}
        def _undirected(edge):
            return frozenset(edge)

        crossed_u = {_undirected(edge) for edge in crossed}
        assert _undirected(((3.0, 3.0), (10.0, 3.0))) in crossed_u
        assert _undirected(((3.0, 7.0), (10.0, 7.0))) in crossed_u

    def test_reversed_concave_outline_still_rejects_the_chord(self):
        a, b = _CONCAVE_CHORD
        reversed_outline = _ring_edges(_reverse_poly(_CONCAVE))
        scan = _scan_crossings(
            [(a, b, 'hatch')], reversed_outline, scale=1.0)
        assert scan.n_pairs > 0
        assert scan.crossings

    @pytest.mark.parametrize('scale', _SCALES)
    def test_sheet_interior_crossing_does_not_vanish(self, scale):
        """0.02 mm sheet from the hatch end still crosses at 0.5, 1, 2."""
        local = 0.02 / scale
        subject = ((5.0, local), (5.0, -1.0))
        outline = [((0.0, 0.0), (10.0, 0.0))]
        scan = _scan_crossings(
            [(subject[0], subject[1], 'hatch')], outline, scale=scale)
        assert scan.n_pairs == 1
        assert scan.crossings
        assert scan.crossings[0].nearest_end == pytest.approx(
            local, rel=1e-9, abs=1e-12)
        assert scan.crossings[0].nearest_end > _endpoint_tol(scale)

    @pytest.mark.parametrize('scale', _SCALES)
    def test_sub_budget_endpoint_contact_is_not_a_crossing(self, scale):
        """0.005 mm sheet from the hatch end is boundary noise, not a fail."""
        local = 0.005 / scale
        subject = ((5.0, local), (5.0, -1.0))
        outline = [((0.0, 0.0), (10.0, 0.0))]
        scan = _scan_crossings(
            [(subject[0], subject[1], 'hatch')], outline, scale=scale)
        assert scan.n_pairs == 1
        assert not scan.crossings
        hit = _hit_point(subject[0], subject[1], (0.0, 0.0), (10.0, 0.0))
        assert _nearest_endpoint(
            hit, subject[0], subject[1], (0.0, 0.0), (10.0, 0.0)
        ) == pytest.approx(local, rel=1e-9, abs=1e-12)

    @pytest.mark.parametrize('scale', _SCALES)
    def test_interior_crossing_survives_outline_subdivision(self, scale):
        """Resample at 1/3 and 2/3; the mid-edge 0.02 mm hit stays interior."""
        local = 0.02 / scale
        subject = ((5.0, local), (5.0, -1.0))
        outline = [((0.0, 0.0), (10.0, 0.0))]
        dense = _densify_edges(outline)
        assert dense != outline
        scan = _scan_crossings(
            [(subject[0], subject[1], 'hatch')], dense, scale=scale)
        assert scan.n_pairs == 3
        assert scan.crossings
        assert all(c.nearest_end > _endpoint_tol(scale) for c in scan.crossings)

    def test_shared_endpoint_is_not_a_crossing(self):
        scan = _scan_crossings(
            [((0.0, 0.0), (10.0, 0.0), 'region')],
            [((0.0, 0.0), (0.0, 10.0))],
            scale=1.0,
        )
        assert scan.n_pairs == 1
        assert not scan.crossings

    def test_t_junction_tangent_is_not_a_crossing(self):
        scan = _scan_crossings(
            [((5.0, 0.0), (5.0, 5.0), 'hatch')],
            [((0.0, 0.0), (10.0, 0.0))],
            scale=1.0,
        )
        assert scan.n_pairs == 1
        assert not scan.crossings

    def test_collinear_overlap_is_not_a_crossing(self):
        scan = _scan_crossings(
            [((0.0, 0.0), (10.0, 0.0), 'region')],
            [((5.0, 0.0), (15.0, 0.0))],
            scale=1.0,
        )
        assert scan.n_pairs == 1
        assert not scan.crossings

    def test_shallow_crossing_is_not_skipped_as_parallel(self):
        """~6° from parallel; a coarse angle skip would miss this."""
        scan = _scan_crossings(
            [((0.0, 0.5), (10.0, -0.5), 'hatch')],
            [((0.0, 0.0), (10.0, 0.0))],
            scale=1.0,
        )
        assert scan.n_pairs == 1
        assert scan.crossings
        assert scan.crossings[0].nearest_end > _endpoint_tol(1.0)


class TestAssertionIsNonVacuous:
    """Acceptance 4: live pair counts, and a copied injection fails."""

    def test_live_circle_reports_nonzero_compared_pairs(self):
        view = _live_view('circle_freehand', 1.0)
        scan = _assert_no_live_crossings(view)
        assert scan.n_pairs >= 100
        assert scan.n_hatch >= 1
        assert scan.n_outline >= 3

    def test_injected_crossing_does_not_mutate_live_geometry(self):
        view = _live_view('rect_freehand', 1.0)
        snap = _source_snapshot(view)
        marks = _live_cut_marks(view)
        _regions, hatch, subjects = _live_subjects(view)
        outline = _outline_edges_from_marks(marks)
        hatch_before = list(hatch)
        subjects_before = list(subjects)
        _assert_injected_crossing_fails(subjects, outline, scale=1.0)
        assert hatch == hatch_before
        assert subjects == subjects_before
        _assert_source_unmutated(view, snap)
        # Passing path still uses the original subjects, not the copy.
        scan = _scan_crossings(subjects, outline, scale=1.0)
        assert not scan.crossings
        assert scan.n_pairs > 0


class TestBarCircleLiveOutline:
    """Circular freehand crop of the 200×20 bar (main :1297 analogue).

    Square/disk circular crops pass. The partial circle ∩ bar case
    conforms the region to the live polyline and keeps part-edge
    junctions on the original bar edges.
    """

    @pytest.mark.parametrize('scale', _SCALES)
    def test_bar_circle_hatch_does_not_cross_live_marks(self, scale):
        view = _live_view('bar_circle_freehand', scale)
        snap = _source_snapshot(view)
        regions, _hatch, subjects = _live_subjects(view)
        marks = _live_cut_marks(view)
        region_verts = [tuple(p) for p in regions[0][0]]
        mark_verts = [tuple(p) for m in marks for p in m]
        assert region_verts != mark_verts
        scan = _assert_no_live_crossings(view)
        _assert_injected_crossing_fails(
            subjects,
            _outline_edges_from_marks(marks),
            scale=view.effective_scale,
        )
        _assert_source_unmutated(view, snap)
        assert scan.n_pairs > 0
