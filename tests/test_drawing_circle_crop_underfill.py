"""
tests/test_drawing_circle_crop_underfill.py
==========================================
q_3 — half-scale circular freehand crop of a 200×20 bar must retain
the closed boundary of original material ∩ the inward crop envelope.

Dropping the unresolved top junctions (wave entirely below y=20) and
polar-splicing from those stale clip vertices underfilled a wedge:
about 0.062 view-mm² missing area and 0.049 sheet-mm Hausdorff, zero
excess. Keeping the old y=20 clip vertex spikes an outward ear.
This file measures completeness against an independent envelope built
from the authored 64-gon crop discretisation and the actually drawn
live wave — not from production conformance helpers and not from the
returned polygon.

Public SectionView crop only. Independent orientation, even-odd,
segment and closed-wave membership (N3). Production
``_open_segments_cross`` / ``_clip_ring_to_live_wave`` are not the
oracle. No OCC. No API, save-format, or user-string change.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import HiddenLineData, SectionView
from kenforma.drawing.view._hatching import generate_hatch_segments


BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
_CROP_CENTER = (100.0, 10.0)
_CROP_RADIUS = 13.0
_CIRCLE_SAMPLES = 64
_SCALES = (0.5, 0.6, 0.75, 1.0, 2.0)
_SHEET_ENDPOINT_TOL_MM = 0.01
_JUNCTION_Y_TOL = 1e-9
_ORIENT_EPS = 1e-12
_ZERO_EDGE = 1e-12

_BAR = [
    (0.0, 0.0), (BAR_LENGTH, 0.0), (BAR_LENGTH, BAR_HEIGHT),
    (0.0, BAR_HEIGHT), (0.0, 0.0),
]


class _MockPart:
    name = 'pad'


# ── Independent geometry ──────────────────────────────────────────────────────

def _endpoint_tol(scale) -> float:
    return _SHEET_ENDPOINT_TOL_MM / (float(scale) if scale else 1.0)


def _open_loop(points):
    pts = list(points)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _lerp(p, q, t):
    return (p[0] + t * (q[0] - p[0]), p[1] + t * (q[1] - p[1]))


def _orient(p, q, r) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _signed_area(ring) -> float:
    pts = _open_loop(ring)
    acc = 0.0
    for p, q in zip(pts, pts[1:] + pts[:1]):
        acc += p[0] * q[1] - p[1] * q[0]
    return 0.5 * acc


def _ring_edges(ring):
    pts = _open_loop(ring)
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


def _segments_proper_cross(a1, a2, b1, b2) -> bool:
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    return (
        ((o1 > _ORIENT_EPS and o2 < -_ORIENT_EPS)
         or (o1 < -_ORIENT_EPS and o2 > _ORIENT_EPS))
        and ((o3 > _ORIENT_EPS and o4 < -_ORIENT_EPS)
             or (o3 < -_ORIENT_EPS and o4 > _ORIENT_EPS))
    )


def _hit_point(a1, a2, b1, b2):
    ax, ay = a2[0] - a1[0], a2[1] - a1[1]
    bx, by = b2[0] - b1[0], b2[1] - b1[1]
    den = ax * by - ay * bx
    if abs(den) <= 1e-18:
        return None
    t = ((b1[0] - a1[0]) * by - (b1[1] - a1[1]) * bx) / den
    return (a1[0] + t * ax, a1[1] + t * ay)


def _self_crossings(ring):
    pts = _open_loop(ring)
    n = len(pts)
    if n < 4:
        return []
    hits = []
    for i in range(n):
        a1, a2 = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if min(j - i, n - (j - i)) <= 1:
                continue
            b1, b2 = pts[j], pts[(j + 1) % n]
            if _segments_proper_cross(a1, a2, b1, b2):
                hits.append(((a1, a2), (b1, b2)))
    return hits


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
            at = (xj - xi) * (y - yi) / ((yj - yi) or 1.0) + xi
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


def _on_or_in_ring(point, ring, tol=1e-8) -> bool:
    if _point_in_ring(point, ring):
        return True
    return _dist_to_ring(point, ring) <= tol


def _nearest_endpoint(hit, a1, a2, b1, b2) -> float:
    return min(
        math.hypot(hit[0] - a1[0], hit[1] - a1[1]),
        math.hypot(hit[0] - a2[0], hit[1] - a2[1]),
        math.hypot(hit[0] - b1[0], hit[1] - b1[1]),
        math.hypot(hit[0] - b2[0], hit[1] - b2[1]),
    )


def _segments_interior_cross(a1, a2, b1, b2, *, endpoint_tol) -> bool:
    if not _segments_proper_cross(a1, a2, b1, b2):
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


def _circle_gon(center, radius, n=_CIRCLE_SAMPLES):
    cx, cy = center
    return [
        (cx + radius * math.cos(2.0 * math.pi * i / n),
         cy + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]


def _closed_wave_from_marks(marks, center):
    """Independent closed outline of the drawn crop wave.

    One mark is closed on itself. Two (or more) runs — the usual
    left/right arcs when the wave meets the bar — are joined in
    polar order around the crop centre so the interior is the
    permitted crop, not a single open stroke.
    """
    runs = [list(m) for m in marks if len(m) >= 2]
    if not runs:
        return []
    if len(runs) == 1:
        ring = list(runs[0])
        if ring[0] != ring[-1]:
            ring.append(ring[0])
        return ring
    cx, cy = center

    def mean_ang(run):
        mx = sum(p[0] for p in run) / len(run)
        my = sum(p[1] for p in run) / len(run)
        return math.atan2(my - cy, mx - cx) % (2.0 * math.pi)

    def orient_ccw(run):
        a0 = math.atan2(run[0][1] - cy, run[0][0] - cx)
        a1 = math.atan2(run[-1][1] - cy, run[-1][0] - cx)
        sweep = (a1 - a0) % (2.0 * math.pi)
        return run if sweep <= math.pi else list(reversed(run))

    ordered = [orient_ccw(r) for r in sorted(runs, key=mean_ang)]
    ring = []
    for run in ordered:
        ring.extend(run)
    if ring and ring[0] != ring[-1]:
        ring.append(ring[0])
    return ring


def _in_bar(point, material=_BAR) -> bool:
    return _on_or_in_ring(point, material, tol=1e-8)


def _in_crop_gon(point, center, radius) -> bool:
    return _on_or_in_ring(point, _circle_gon(center, radius), tol=1e-8)


def _in_independent_expected(point, wave, center, radius, material=_BAR) -> bool:
    """Original material ∩ 64-gon crop discretisation ∩ live-wave interior.

    Outward freehand lobes that leave the authored circle are excluded
    by the gon/disk test; a wave entirely below y=20 still has no
    top-edge intersection.
    """
    if not _in_bar(point, material):
        return False
    if math.hypot(point[0] - center[0], point[1] - center[1]) > radius + 1e-8:
        return False
    if not _in_crop_gon(point, center, radius):
        return False
    return _on_or_in_ring(point, wave, tol=1e-8)


def _dist_to_generators(point, wave, gon, material) -> float:
    """Distance to ∂wave ∪ ∂64-gon ∪ ∂material (the envelope pieces)."""
    return min(
        _dist_to_ring(point, wave),
        _dist_to_ring(point, gon),
        _dist_to_ring(point, material),
    )


def _hausdorff_sheet_mm(actual, wave, center, radius, scale, material=_BAR):
    """Boundary distance in sheet-mm, not an area.

    Actual vertices and edge midpoints must lie on the generating
    pieces (a shortcut chord across an inward lobe is the pre-fix
    wedge). Generator samples that sit in material ∩ 64-gon ∩ wave
    must lie on the returned ring.
    """
    gon = _circle_gon(center, radius)
    gon_closed = gon + [gon[0]]
    opened = _open_loop(actual)
    if len(opened) < 2 or len(_open_loop(wave)) < 3:
        return float('inf'), float('inf'), float('inf')
    d_ae = 0.0
    for a, b in _ring_edges(actual):
        d_ae = max(
            d_ae,
            _dist_to_generators(a, wave, gon_closed, material),
            _dist_to_generators(_lerp(a, b, 0.5), wave, gon_closed, material),
        )
    d_ea = 0.0
    for p in _open_loop(wave):
        if _in_bar(p, material) and _in_crop_gon(p, center, radius):
            d_ea = max(d_ea, _dist_to_ring(p, actual))
    for p in gon:
        if _in_bar(p, material) and _on_or_in_ring(p, wave, tol=1e-8):
            d_ea = max(d_ea, _dist_to_ring(p, actual))
    for a, b in _ring_edges(material):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, int(math.ceil(length / 0.25)))
        for k in range(n + 1):
            p = _lerp(a, b, k / n)
            if (
                    _in_crop_gon(p, center, radius)
                    and _on_or_in_ring(p, wave, tol=1e-8)
            ):
                d_ea = max(d_ea, _dist_to_ring(p, actual))
    scale_f = float(scale) if scale else 1.0
    return max(d_ae, d_ea) * scale_f, d_ae * scale_f, d_ea * scale_f


def _grid_missing_excess(actual, wave, center, radius, material=_BAR, n=220):
    """Raster missing/excess area in view-mm². Missing ≠ sheet-mm."""
    pad = radius + 1.0
    xmin, xmax = center[0] - pad, center[0] + pad
    ymin, ymax = center[1] - pad, center[1] + pad
    dx = (xmax - xmin) / n
    dy = (ymax - ymin) / n
    miss = excess = 0
    for i in range(n):
        x = xmin + (i + 0.5) * dx
        for j in range(n):
            y = ymin + (j + 0.5) * dy
            p = (x, y)
            ie = _in_independent_expected(p, wave, center, radius, material)
            ia = _on_or_in_ring(p, actual, tol=1e-9)
            if ie and not ia:
                miss += 1
            elif ia and not ie:
                excess += 1
    cell = dx * dy
    return miss * cell, excess * cell


def _reverse_poly(poly):
    return list(reversed(list(poly)))


def _make_view(scale, *, missing_hlr, reverse):
    outline = _reverse_poly(_BAR) if reverse else list(_BAR)
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    view.scale = scale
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


def _bar_transitions(pts):
    hits = []
    for p in _open_loop(pts):
        if abs(p[1] - 0.0) <= _JUNCTION_Y_TOL:
            hits.append((0.0, p))
        elif abs(p[1] - BAR_HEIGHT) <= _JUNCTION_Y_TOL:
            hits.append((BAR_HEIGHT, p))
    return hits


def _rotate_to_bottom(hits):
    n = len(hits)
    if n == 0:
        return hits
    for i, (y, _p) in enumerate(hits):
        if y == 0.0:
            return hits[i:] + hits[:i]
    return hits


def _measure(actual, marks, scale, material=_BAR):
    wave = _closed_wave_from_marks(marks, _CROP_CENTER)
    miss, excess = _grid_missing_excess(
        actual, wave, _CROP_CENTER, _CROP_RADIUS, material)
    hd, d_ae, d_ea = _hausdorff_sheet_mm(
        actual, wave, _CROP_CENTER, _CROP_RADIUS, scale, material)
    return {
        'missing_view_mm2': miss,
        'excess_view_mm2': excess,
        'hausdorff_sheet_mm': hd,
        'actual_to_expected_sheet_mm': d_ae,
        'expected_to_actual_sheet_mm': d_ea,
        'area_actual_view_mm2': abs(_signed_area(actual)),
    }


# ── Oracle controls ───────────────────────────────────────────────────────────

def test_orientation_oracle_reports_a_bow_tie():
    bow = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)]
    assert _self_crossings(bow), 'bow-tie must be a non-adjacent self-crossing'


def test_independent_oracle_flags_a_chopped_top_wedge():
    """Pre-fix completeness failure: a shortcut across the top is missing area.

    The dropped-junction splice left a wedge of original material ∩
    inward envelope unfilled (~0.062 view-mm², ~0.049 sheet-mm, zero
    excess). Chopping the independent envelope the same way must
    report missing area in view-mm² and boundary distance in sheet mm,
    not the other way around.
    """
    view = _make_view(0.5, missing_hlr=False, reverse=False)
    regions = view.cut_face_regions_2d()
    assert regions
    complete = regions[0][0]
    marks = _wave_marks(view)
    opened = _open_loop(complete)
    chopped = [p for p in opened if p[1] < 18.5]
    assert len(chopped) >= 3
    chopped.append(chopped[0])
    stats = _measure(chopped, marks, 0.5)
    assert stats['missing_view_mm2'] > 0.02, (
        f'chopped top must be missing area in view-mm², got {stats!r}'
    )
    assert stats['excess_view_mm2'] <= 0.02, (
        f'chopped top must not invent excess, got {stats!r}'
    )
    assert stats['hausdorff_sheet_mm'] > 0.02, (
        f'chopped top boundary deficit is sheet-mm, got {stats!r}'
    )


# ── Public SectionView completeness ───────────────────────────────────────────

@pytest.mark.parametrize('scale', _SCALES)
@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
def test_bar_circle_crop_retains_independent_envelope(
        scale, missing_hlr, reverse):
    view = _make_view(scale, missing_hlr=missing_hlr, reverse=reverse)
    regions = view.cut_face_regions_2d()
    assert regions, (
        f'expected nonempty cropped material scale={scale} '
        f'missing_hlr={missing_hlr} reverse={reverse}'
    )
    actual, holes = regions[0]
    assert holes == []
    opened = _open_loop(actual)
    assert len(opened) >= 3
    assert abs(_signed_area(actual)) > 1.0
    hits = _self_crossings(actual)
    assert not hits, f'self-crossing {hits[0]!r}'
    zeros = [
        (a, b) for a, b in _ring_edges(actual)
        if math.hypot(b[0] - a[0], b[1] - a[1]) <= _ZERO_EDGE
    ]
    assert not zeros, f'zero-length edge {zeros[0]!r}'

    transitions = _rotate_to_bottom(_bar_transitions(actual))
    ys = [y for y, _p in transitions]
    wave_ys = [p[1] for m in _wave_marks(view) for p in m]
    wave_max_y = max(wave_ys) if wave_ys else None
    if scale == 0.5:
        assert ys == [0.0, 0.0], (
            f'scale=0.5: one bottom enter/leave pair, no top junction, '
            f'got {transitions!r} (wave_max_y={wave_max_y})'
        )
        assert all(
            abs(p[1] - BAR_HEIGHT) > _JUNCTION_Y_TOL for p in opened
        ), 'scale=0.5 must not fabricate a y=20 vertex'
        assert wave_max_y is not None and wave_max_y < BAR_HEIGHT
    elif wave_max_y is not None and wave_max_y > BAR_HEIGHT - 1e-9:
        assert ys == [0.0, 0.0, BAR_HEIGHT, BAR_HEIGHT], (
            f'scale={scale}: bottom then top enter/leave pairs, '
            f'got {transitions!r}'
        )

    marks = _wave_marks(view)
    assert marks, 'expected drawn crop marks'
    material = _reverse_poly(_BAR) if reverse else _BAR
    stats = _measure(actual, marks, view.effective_scale, material)
    budget = _SHEET_ENDPOINT_TOL_MM
    assert stats['hausdorff_sheet_mm'] <= budget, (
        f'scale={scale} missing_hlr={missing_hlr} reverse={reverse}: '
        f'boundary deficit {stats["hausdorff_sheet_mm"]:.6f} sheet-mm '
        f'exceeds {budget} sheet-mm budget; '
        f'missing={stats["missing_view_mm2"]:.6f} view-mm² '
        f'excess={stats["excess_view_mm2"]:.6f} view-mm² '
        f'(area_actual={stats["area_actual_view_mm2"]:.6f} view-mm²)'
    )
    assert stats['excess_view_mm2'] <= 0.02, (
        f'scale={scale}: excess {stats["excess_view_mm2"]:.6f} view-mm² '
        f'beyond numerical roundoff; stats={stats!r}'
    )
    assert stats['missing_view_mm2'] <= 0.02, (
        f'scale={scale}: missing {stats["missing_view_mm2"]:.6f} view-mm² '
        f'(pre-fix wedge was ~0.062 view-mm² at scale 0.5); stats={stats!r}'
    )

    scale_f = view.effective_scale
    spacing = view.hatch_spacing_mm / (scale_f if scale_f else 1.0)
    hatch = generate_hatch_segments(
        actual, holes=holes, angle_deg=view.hatch_angle_deg,
        spacing_mm=spacing,
    )
    assert hatch, 'expected hatch in retained material'
    outline_edges = []
    for mark in marks:
        outline_edges.extend(_polyline_edges(mark))
    tol = _endpoint_tol(scale_f)
    subjects = [(a, b, 'region') for a, b in _ring_edges(actual)]
    subjects.extend((a, b, 'hatch') for a, b in hatch)
    crossings = []
    for s1, s2, kind in subjects:
        for o1, o2 in outline_edges:
            if _segments_interior_cross(s1, s2, o1, o2, endpoint_tol=tol):
                hit = _hit_point(s1, s2, o1, o2)
                crossings.append((kind, hit))
    assert not crossings, (
        f'scale={scale}: {len(crossings)} live wave/hatch crossing(s); '
        f'first {crossings[0]!r}'
    )
