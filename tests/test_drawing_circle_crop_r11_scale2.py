"""
tests/test_drawing_circle_crop_r11_scale2.py
===========================================
#3782 B2 — circular freehand crop of a 200×20 bar, centre (100, 10)
r=11 at scale 2.

The wave meets y=20 twice, both near x≈99.9. Pairing those hits by
nearest original endpoint gave both to the left junction and left
the right clip vertex at (104.55, 20), a spike above the wave.
Hatch then crossed the live outline 0.43 view-mm from the nearest
endpoint (0.005 budget) with 0.59 view-mm of hatch outside.

This file uses the same independent orientation crossing oracle as
the live-outline suite (0.01 mm sheet endpoint budget) and an
independent even-odd containment check. Production
``_open_segments_cross`` is not the oracle.

Both ring windings, injected HLR and missing HLR. No OCC. No API,
save-format, or user-string change.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import HiddenLineData, SectionView
from kenforma.drawing.view._hatching import generate_hatch_segments


BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
_CROP_CENTER = (100.0, 10.0)
_CROP_RADIUS = 11.0
_SCALE = 2.0
_SHEET_ENDPOINT_TOL_MM = 0.01

_BAR = [
    (0.0, 0.0), (BAR_LENGTH, 0.0), (BAR_LENGTH, BAR_HEIGHT),
    (0.0, BAR_HEIGHT), (0.0, 0.0),
]


class _MockPart:
    name = 'pad'


def _open_loop(points):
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


def _endpoint_tol(scale) -> float:
    return _SHEET_ENDPOINT_TOL_MM / (float(scale) if scale else 1.0)


def _segments_interior_cross(a1, a2, b1, b2, *, endpoint_tol) -> bool:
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


def _polyline_edges(poly):
    pts = _open_loop(poly)
    if len(pts) < 2:
        return []
    edges = list(zip(pts, pts[1:]))
    if len(pts) < 3:
        return edges
    chords = [math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in edges]
    median = sorted(chords)[len(chords) // 2]
    gap = math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1])
    if median > 0.0 and gap <= 2.0 * median:
        edges.append((pts[-1], pts[0]))
    return edges


def _ring_edges(ring):
    pts = _open_loop(ring)
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


def _point_in_ring(point, ring) -> bool:
    x, y = point
    pts = _open_loop(ring)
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


def _dist_point_to_seg(point, a, b) -> float:
    x, y = float(point[0]), float(point[1])
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return math.hypot(x - a[0], y - a[1])
    t = max(0.0, min(1.0, ((x - a[0]) * dx + (y - a[1]) * dy) / span))
    return math.hypot(x - (a[0] + t * dx), y - (a[1] + t * dy))


def _dist_to_ring(point, ring) -> float:
    best = float('inf')
    for a, b in _ring_edges(ring):
        best = min(best, _dist_point_to_seg(point, a, b))
    return best


def _reverse_poly(poly):
    return list(reversed(list(poly)))


def _make_view(*, missing_hlr, reverse):
    outline = _reverse_poly(_BAR) if reverse else list(_BAR)
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    view.scale = _SCALE
    view._normalise_scale()
    view._source_cut_face_polylines_2d = [list(outline)]
    view._source_cut_face_regions_2d = [(list(outline), [])]
    if missing_hlr:
        assert view._hidden_line_data is None
    else:
        data = HiddenLineData(visible_sharp=[list(outline)])
        data.recompute_bbox()
        view._hidden_line_data = data
        view._source_hlr = None
    view.crop(circle=(_CROP_CENTER, _CROP_RADIUS), style='freehand')
    return view


def _wave_marks(view):
    data = view._hidden_line_data
    if data is not None:
        marks = (
            [list(p) for p in data.crop_outline]
            + [list(p) for p in data.break_marks]
            + [list(p) for p in data.break_marks_short]
        )
        if marks:
            return marks
    return [list(m) for m in view._hatch_cut_marks(view.effective_scale)]


def _closed_wave_outline(marks, center):
    """Drawn left/right waves closed along the part edges."""
    assert marks, 'expected drawn crop marks'
    if len(marks) == 1:
        ring = list(marks[0])
        if ring and ring[0] != ring[-1]:
            ring.append(ring[0])
        return ring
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
    if ring and ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring


def _live_crossings(subjects, outline_edges, *, scale):
    tol = _endpoint_tol(scale)
    hits = []
    for s1, s2, kind in subjects:
        for o1, o2 in outline_edges:
            if not _segments_interior_cross(
                    s1, s2, o1, o2, endpoint_tol=tol):
                continue
            hit = _hit_point(s1, s2, o1, o2)
            hits.append((kind, (s1, s2), (o1, o2), hit,
                         _nearest_endpoint(hit, s1, s2, o1, o2)))
    return hits


def _hatch_and_subjects(view):
    scale = view.effective_scale
    spacing = view.hatch_spacing_mm / (scale if scale else 1.0)
    regions = view.cut_face_regions_2d()
    assert regions
    subjects = []
    hatch = []
    for outer, holes in regions:
        for a, b in _ring_edges(outer):
            subjects.append((a, b, 'region'))
        for hole in holes:
            for a, b in _ring_edges(hole):
                subjects.append((a, b, 'region'))
        segs = generate_hatch_segments(
            outer, holes=holes, angle_deg=view.hatch_angle_deg,
            spacing_mm=spacing,
        )
        hatch.extend(segs)
        for a, b in segs:
            subjects.append((a, b, 'hatch'))
    assert hatch, 'expected generated hatch segments'
    return regions, hatch, subjects


def _hatch_samples(hatch):
    samples = []
    for a, b in hatch:
        samples.extend((a, b, ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)))
    return samples


@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
def test_r11_scale2_hatch_stays_inside_the_wave(missing_hlr, reverse):
    view = _make_view(missing_hlr=missing_hlr, reverse=reverse)
    regions, hatch, subjects = _hatch_and_subjects(view)
    marks = _wave_marks(view)
    assert marks, 'expected a drawn wave'
    outline_edges = []
    for mark in marks:
        outline_edges.extend(_polyline_edges(mark))
    assert outline_edges
    scale = view.effective_scale
    crossings = _live_crossings(
        subjects, outline_edges, scale=scale)
    assert not crossings, (
        f'{len(crossings)} live crossing(s) r=11 scale=2 '
        f'missing_hlr={missing_hlr} reverse={reverse}; first {crossings[0]!r}'
    )
    wave = _closed_wave_outline(marks, _CROP_CENTER)
    tol = _endpoint_tol(scale)
    outside = []
    for p in _hatch_samples(hatch):
        if _point_in_ring(p, wave):
            continue
        if _dist_to_ring(p, wave) <= tol:
            continue
        outside.append(p)
    assert not outside, (
        f'{len(outside)} hatch sample(s) outside the wave '
        f'(budget {tol} view-mm); first {outside[0]!r}'
    )
    assert regions
