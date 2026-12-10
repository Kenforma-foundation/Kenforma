"""
tests/test_drawing_circle_crop_intersection_degeneracy.py
========================================================
#3803 QA2 N2 — direct sorted / reverse-hit, tangent / shared-vertex,
collinear, endpoint, and zero-length pins for circular-crop live-wave
intersection.

``_wave_hits_on_edge`` is the helper under test. A closed unit square
wave is independently stated; expected hit sequences are literal and
ordered along the directed query edge (not a set, not global x-sort).
Reversed winding, an open polyline, and a duplicate vertex are
representation controls on that same square.

``_clip_ring_to_live_wave`` guards are pinned on a genuine sampled
capsule SectionView cropped at the committed ``((28, 0), 8)`` circle.
Empty / degenerate / open / wholly-interior / endpoint-contact probes
must come back as the original list object. Containment of the owner
fixture (inward ``q``, tiny ``r``, crop-centre triangle) is checked
with a local even-odd / on-ring oracle, not assumed.

A second independently stated square-wave control classifies ordered
hit intervals by their own midpoints: a tangent / shared-vertex
contact does not toggle inside / outside parity, while an actual
exit / re-entry clips to the live wave edge. The committed public
lobe ``((18.7, 9.55), 4.0)`` is exercised through ``SectionView.crop``
on the same sampled capsule; at scale 0.5 the top stadium chord
``(20, 10)→(15.06, 10)`` is the two-hit outside-interval case.

No OCC. No production patching, skip, or xfail. No API, save-format,
or user-string change. These pins protect currently correct behaviour.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import HiddenLineData, SectionView
from kenforma.drawing.view.break_crop import (
    _clip_ring_to_live_wave,
    _live_wave_loop,
    _wave_hits_on_edge,
    validate_crop,
)


# ── Independently stated square wave ──────────────────────────────────────────

_SQUARE_CLOSED = [
    (-1.0, -1.0), (1.0, -1.0), (1.0, 1.0), (-1.0, 1.0), (-1.0, -1.0),
]
_SQUARE_CROP = ((0.0, 0.0), 2.0)
_ZERO_EDGE = 1e-12
_ORIENT_EPS = 1e-12
_ON_RING_TOL = 1e-8

# Capsule mixed-edge stand-in (32-sample HLR, matching cut_face_outline_3d).
# Crop values are the committed public curved-topology fixtures, used here
# as geometry inputs, not as expected-output oracles.
_CAP_HALF = 20.0
_CAP_R = 10.0
_SAMPLES = 32
_SCALES = (0.5, 1.0, 2.0)
_CROP_CAPSULE = ((28.0, 0.0), 8.0)
_CROP_CAPSULE_LOBE = ((18.7, 9.55), 4.0)
_LOBE_CHORD = ((20.0, 10.0), (15.06, 10.0))


class _MockPart:
    name = 'pad'


# ── Local oracles (not production _open_segments_cross / _point_on_or_in_ring)

def _open_loop(points):
    pts = list(points)
    if len(pts) >= 2 and pts[0] == pts[-1]:
        pts = pts[:-1]
    return pts


def _orient(p, q, r) -> float:
    return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])


def _segments_proper_cross(a1, a2, b1, b2) -> bool:
    """Strict proper intersection. Touch or collinear overlap is not."""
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


def _ring_edges(ring):
    pts = _open_loop(ring)
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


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


def _rings_proper_cross(ring, wave) -> bool:
    for a, b in _ring_edges(ring):
        for w1, w2 in _ring_edges(wave):
            if _segments_proper_cross(a, b, w1, w2):
                return True
    return False


def _even_odd(point, ring) -> bool:
    x, y = float(point[0]), float(point[1])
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


def _on_ring(point, ring, tol=_ON_RING_TOL) -> bool:
    for a, b in _ring_edges(ring):
        if _dist_point_to_seg(point, a, b) <= tol:
            return True
    return False


def _edge_t(point, a, b) -> float:
    dx = float(b[0]) - float(a[0])
    dy = float(b[1]) - float(a[1])
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return 0.0
    return (
        (float(point[0]) - float(a[0])) * dx
        + (float(point[1]) - float(a[1])) * dy
    ) / span


def _assert_hit_sequence(hits, expected, *, label):
    """Exact ordered sequence: count, finite positions, no duplicates."""
    assert len(hits) == len(expected), (
        f'{label}: expected {len(expected)} hits {expected!r}, got {hits!r}'
    )
    for i, hit in enumerate(hits):
        assert len(hit) == 2, f'{label}: hit {i} is not a point: {hit!r}'
        assert math.isfinite(hit[0]) and math.isfinite(hit[1]), (
            f'{label}: hit {i} is not finite: {hit!r}'
        )
        assert hit == expected[i], (
            f'{label}: hit {i} is {hit!r}, expected {expected[i]!r} '
            f'(full sequence {hits!r})'
        )
    for i, (p, q) in enumerate(zip(hits, hits[1:])):
        dist = math.hypot(q[0] - p[0], q[1] - p[1])
        assert dist > _ZERO_EDGE, (
            f'{label}: consecutive hits {i}/{i + 1} are a zero-length '
            f'duplicate {p!r} → {q!r}'
        )


def _ordered_intervals(wave, a, b):
    """Hits from the production helper; midpoints classified locally."""
    hits = _wave_hits_on_edge(wave, a, b)
    cuts = [(0.0, a)]
    for hit in hits:
        t = max(0.0, min(1.0, _edge_t(hit, a, b)))
        if t <= 1e-9 or t >= 1.0 - 1e-9:
            continue
        cuts.append((t, hit))
    cuts.append((1.0, b))
    intervals = []
    for (t0, _p0), (t1, _p1) in zip(cuts, cuts[1:]):
        if t1 - t0 <= 1e-9:
            continue
        tm = 0.5 * (t0 + t1)
        mid = (a[0] + tm * (b[0] - a[0]), a[1] + tm * (b[1] - a[1]))
        intervals.append((t0, t1, mid, _even_odd(mid, wave)))
    return hits, intervals


def _wave_variant(kind):
    closed = list(_SQUARE_CLOSED)
    if kind == 'closed':
        return closed
    if kind == 'open':
        return closed[:-1]
    if kind == 'dup_vertex':
        return [closed[0], closed[0], *closed[1:]]
    if kind == 'reversed':
        return list(reversed(closed))
    raise AssertionError(f'unknown wave kind {kind!r}')


def _sampled_stadium(half=_CAP_HALF, radius=_CAP_R, n=_SAMPLES):
    right = [
        (half + radius * math.cos(-math.pi / 2.0 + math.pi * i / n),
         radius * math.sin(-math.pi / 2.0 + math.pi * i / n))
        for i in range(n + 1)
    ]
    left = [
        (-half + radius * math.cos(math.pi / 2.0 + math.pi * i / n),
         radius * math.sin(math.pi / 2.0 + math.pi * i / n))
        for i in range(n + 1)
    ]
    pts = right + left
    pts.append(pts[0])
    return pts


def _make_capsule_view(scale, crop_circle):
    outer = _sampled_stadium()
    view = SectionView(part=_MockPart(), projection='top', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    view._source_cut_face_polylines_2d = [list(outer)]
    view._source_cut_face_regions_2d = [(list(outer), [])]
    data = HiddenLineData(visible_sharp=[list(outer)])
    data.recompute_bbox()
    view._hidden_line_data = data
    view._source_hlr = None
    view.crop(circle=crop_circle, style='freehand')
    return view


def _view_cut_marks(view):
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


def _capsule_live(scale, crop_circle=_CROP_CAPSULE):
    view = _make_capsule_view(scale, crop_circle)
    marks = _view_cut_marks(view)
    crop = view._crop
    _samples, _styled, live = _live_wave_loop(
        marks, crop, view.effective_scale)
    assert live and len(_open_loop(live)) >= 3, (
        f'scale={scale}: expected a live circular-crop wave, got {live!r}'
    )
    return view, crop, marks, live


def _assert_clean_closed(ring, *, label):
    opened = _open_loop(ring)
    assert len(opened) >= 3, f'{label}: ring has {len(opened)} vertices'
    for a, b in _ring_edges(ring):
        assert math.hypot(b[0] - a[0], b[1] - a[1]) > _ZERO_EDGE, (
            f'{label}: zero-length edge {a!r} → {b!r}'
        )
    hits = _self_crossings(ring)
    assert not hits, f'{label}: self-crossing {hits[0]!r}'


# ── Direct _wave_hits_on_edge pins ────────────────────────────────────────────

_HIT_CASES = (
    pytest.param(
        (-2.0, 0.0), (2.0, 0.0), [(-1.0, 0.0), (1.0, 0.0)],
        id='sorted',
    ),
    pytest.param(
        (2.0, 0.0), (-2.0, 0.0), [(1.0, 0.0), (-1.0, 0.0)],
        id='reverse',
    ),
    pytest.param(
        (-2.0, 0.0), (0.0, 2.0), [(-1.0, 1.0)],
        id='tangent',
    ),
    pytest.param(
        (-2.0, 1.0), (2.0, 1.0), [(-1.0, 1.0), (1.0, 1.0)],
        id='collinear',
    ),
    pytest.param(
        (-1.0, 0.0), (0.0, 0.0), [(-1.0, 0.0)],
        id='endpoint',
    ),
    pytest.param(
        (0.0, 0.0), (0.0, 0.0), [],
        id='zero',
    ),
)


def test_orientation_oracle_reports_a_bow_tie():
    bow = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)]
    hits = _self_crossings(bow)
    assert hits, 'bow-tie must be a non-adjacent self-crossing'


@pytest.mark.parametrize(
    'wave_kind',
    ('closed', 'open', 'dup_vertex', 'reversed'),
)
@pytest.mark.parametrize('a, b, expected', _HIT_CASES)
def test_wave_hits_order_and_degeneracy(wave_kind, a, b, expected):
    wave = _wave_variant(wave_kind)
    hits = _wave_hits_on_edge(wave, a, b)
    _assert_hit_sequence(
        hits, expected,
        label=f'{wave_kind} a={a!r} b={b!r}',
    )


# ── _clip_ring_to_live_wave guards on a genuine sampled capsule crop ──────────

def _owner_endpoint_fixture(live):
    """Owner probe: p = live_wave[0], q inward toward (28, 0), r = q+(0.01, 0.01)."""
    p = live[0]
    q = (28.0 + 0.5 * (p[0] - 28.0), 0.5 * p[1])
    r = (q[0] + 0.01, q[1] + 0.01)
    return p, q, r


@pytest.mark.parametrize('scale', _SCALES, ids=lambda s: f's{s:g}')
def test_clip_ring_guards_leave_noncrossing_probes_unchanged(scale):
    _view, crop, marks, live = _capsule_live(scale)
    p, q, r = _owner_endpoint_fixture(live)

    assert _on_ring(p, live), (
        f'scale={scale}: live_wave[0]={p!r} is not on the live wave'
    )
    assert _even_odd(q, live), (
        f'scale={scale}: inward q={q!r} is not inside the live wave'
    )
    assert _even_odd(r, live), (
        f'scale={scale}: r={r!r} is not inside the live wave'
    )

    interior = [
        (28.0, 0.0), (28.2, 0.0), (28.1, 0.2), (28.0, 0.0),
    ]
    for pt in _open_loop(interior):
        assert _even_odd(pt, live), (
            f'scale={scale}: interior vertex {pt!r} is not inside the live wave'
        )
    assert not _rings_proper_cross(interior, live), (
        f'scale={scale}: interior triangle properly crosses the live wave'
    )

    endpoint_tri = [p, q, r, p]
    assert not _rings_proper_cross(endpoint_tri, live), (
        f'scale={scale}: endpoint-contact triangle properly crosses the live wave'
    )

    probes = {
        'empty': [],
        'degenerate': [p, p],
        'open_chord': [p, q],
        'interior_triangle': list(interior),
        'interior_open': list(interior[:-1]),
        'endpoint_contact': list(endpoint_tri),
    }
    for name, ring in probes.items():
        original = list(ring)
        out = _clip_ring_to_live_wave(
            ring, crop, scale, marks)
        assert out is ring, (
            f'scale={scale} {name}: guard rebuilt the ring instead of '
            f'returning the original list'
        )
        assert out == original, (
            f'scale={scale} {name}: values changed {original!r} → {out!r}'
        )


@pytest.mark.parametrize('scale', _SCALES, ids=lambda s: f's{s:g}')
def test_zero_length_probe_on_live_wave_has_no_hits(scale):
    _view, _crop, _marks, live = _capsule_live(scale)
    p = live[0]
    hits = _wave_hits_on_edge(live, p, p)
    _assert_hit_sequence(hits, [], label=f'scale={scale} zero-length')


# ── Ordered-interval control: tangent does not toggle; exit/re-entry clips ────

@pytest.mark.parametrize(
    'wave_kind',
    ('closed', 'open', 'dup_vertex', 'reversed'),
)
def test_tangent_shared_vertex_does_not_toggle_interval_parity(wave_kind):
    wave = _wave_variant(wave_kind)
    a, b = (-2.0, 0.0), (0.0, 2.0)
    hits, intervals = _ordered_intervals(wave, a, b)
    _assert_hit_sequence(
        hits, [(-1.0, 1.0)],
        label=f'{wave_kind} tangent',
    )
    insides = [inside for _t0, _t1, _mid, inside in intervals]
    assert insides == [False, False], (
        f'{wave_kind}: tangent/shared-vertex toggled parity; '
        f'intervals={intervals!r}'
    )


@pytest.mark.parametrize(
    'wave_kind',
    ('closed', 'open', 'dup_vertex', 'reversed'),
)
def test_crossing_edge_intervals_are_outside_inside_outside(wave_kind):
    wave = _wave_variant(wave_kind)
    a, b = (-2.0, 0.0), (2.0, 0.0)
    hits, intervals = _ordered_intervals(wave, a, b)
    _assert_hit_sequence(
        hits, [(-1.0, 0.0), (1.0, 0.0)],
        label=f'{wave_kind} crossing',
    )
    insides = [inside for _t0, _t1, _mid, inside in intervals]
    assert insides == [False, True, False], (
        f'{wave_kind}: crossing intervals {intervals!r}'
    )

    ra, rb = (2.0, 0.0), (-2.0, 0.0)
    rhits, rintervals = _ordered_intervals(wave, ra, rb)
    _assert_hit_sequence(
        rhits, [(1.0, 0.0), (-1.0, 0.0)],
        label=f'{wave_kind} reverse-crossing',
    )
    rinsides = [inside for _t0, _t1, _mid, inside in rintervals]
    assert rinsides == [False, True, False], (
        f'{wave_kind}: reverse-crossing intervals {rintervals!r}'
    )


@pytest.mark.parametrize(
    'wave_kind',
    ('closed', 'open', 'dup_vertex', 'reversed'),
)
def test_clip_ring_keeps_tangent_contact_and_clips_exit_reentry(wave_kind):
    wave = _wave_variant(wave_kind)
    crop = validate_crop(circle=_SQUARE_CROP, style='freehand')
    marks = [wave]

    tangent = [(-1.0, 1.0), (-2.0, 2.0), (0.0, 2.0), (-1.0, 1.0)]
    assert not _rings_proper_cross(tangent, _SQUARE_CLOSED)
    tan_out = _clip_ring_to_live_wave(tangent, crop, 1.0, marks)
    assert tan_out is tangent
    assert tan_out == [
        (-1.0, 1.0), (-2.0, 2.0), (0.0, 2.0), (-1.0, 1.0),
    ]

    crossing = [
        (0.0, 0.0), (2.0, 0.0), (2.0, 0.5), (0.0, 0.5), (0.0, 0.0),
    ]
    assert _rings_proper_cross(crossing, _SQUARE_CLOSED)
    clipped = _clip_ring_to_live_wave(list(crossing), crop, 1.0, marks)
    expected = [
        (0.0, 0.0), (1.0, 0.0), (1.0, 0.5), (0.0, 0.5), (0.0, 0.0),
    ]
    assert clipped == expected, (
        f'{wave_kind}: exit/re-entry clip {clipped!r}, expected {expected!r}'
    )
    _assert_clean_closed(clipped, label=f'{wave_kind} clipped')


# ── Public lobe crop ((18.7, 9.55), 4.0) ──────────────────────────────────────

@pytest.mark.parametrize('scale', _SCALES, ids=lambda s: f's{s:g}')
def test_public_lobe_crop_produces_a_simple_region(scale):
    view, _crop, _marks, _live = _capsule_live(
        scale, crop_circle=_CROP_CAPSULE_LOBE)
    regions = view.cut_face_regions_2d()
    assert regions, f'scale={scale}: public lobe crop produced no region'
    outer, holes = regions[0]
    _assert_clean_closed(outer, label=f'lobe scale={scale} outer')
    for i, hole in enumerate(holes):
        _assert_clean_closed(hole, label=f'lobe scale={scale} hole {i}')


def test_public_lobe_scale05_chord_has_an_outside_interval_between_hits():
    """Scale 0.5: (20, 10)→(15.06, 10) has inside ends and an outside run.

    A single whole-chord midpoint test would keep the outside interval.
    Interval classification by each sub-chord midpoint must see it.
    """
    _view, _crop, _marks, live = _capsule_live(
        0.5, crop_circle=_CROP_CAPSULE_LOBE)
    a, b = _LOBE_CHORD
    hits, intervals = _ordered_intervals(live, a, b)
    assert len(hits) == 2, (
        f'expected two directed hits on {_LOBE_CHORD}, got {hits!r}'
    )
    for hit in hits:
        assert math.isfinite(hit[0]) and math.isfinite(hit[1])
        assert abs(hit[1] - 10.0) <= 1e-9
    assert hits[0][0] > hits[1][0], (
        f'directed edge (20,10)→(15.06,10) must hit decreasing x, got {hits!r}'
    )
    insides = [inside for _t0, _t1, _mid, inside in intervals]
    assert True in insides and False in insides, (
        f'expected mixed inside/outside intervals, got {intervals!r}'
    )
    whole_mid = (0.5 * (a[0] + b[0]), 0.5 * (a[1] + b[1]))
    assert _even_odd(whole_mid, live), (
        f'whole-chord midpoint {whole_mid!r} is not inside the live wave; '
        f'the naive single-midpoint test is not the failing case this pin '
        f'records. intervals={intervals!r}'
    )
    outside = [row for row in intervals if not row[3]]
    assert outside, f'no outside interval on {_LOBE_CHORD}: {intervals!r}'
    # The outside run sits between the two hits, not as a leftover end cap.
    t0, t1, mid, _inside = outside[0]
    assert 0.0 < t0 < t1 < 1.0, (
        f'outside interval [{t0}, {t1}] is not strictly interior; {outside!r}'
    )
    assert not _even_odd(mid, live)
