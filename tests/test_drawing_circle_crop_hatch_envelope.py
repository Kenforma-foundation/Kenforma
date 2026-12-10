"""
tests/test_drawing_circle_crop_hatch_envelope.py
===============================================
q_3 — hatch on a circular freehand crop must stay inside the drawn
live wave. Fourteen pre-existing hatch-only escapes survived #3803's
region-interval clip because tessellated chords sat both endpoints on
the wave and cut an inward lobe without a proper ring crossing.

Public SectionView path with the sampled annulus/capsule fixtures
from ``test_drawing_circle_crop_curved_topology.py`` (read-only
constants: Ø40 disk, Ø16 hole, capsule caps r=10 at x=±20, 32-gon
HLR stand-in). Hatch is ``generate_hatch_segments`` at the view's
angle/spacing, matching the SVG/PDF/DXF/LaTeX backends.

Independent orientation, distance and membership oracles — not
production ``_open_segments_cross``. Hatch vs wave keeps the 0.01 mm
sheet endpoint budget (view-local = sheet / scale). Region sagitta
is not a hatch allowance. No OCC. No API, save-format, or generator
change.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import HiddenLineData, SectionView
from kenforma.drawing.view._hatching import generate_hatch_segments


# Fixture constants — must match test_drawing_circle_crop_curved_topology.py.
ORIGIN = (0.0, 0.0)
DISK_R = 20.0
HOLE_R = 8.0
CAP_HALF = 20.0
CAP_R = 10.0
_SAMPLES = 32
_SHEET_ENDPOINT_TOL_MM = 0.01
_ZERO_EDGE = 1e-12
_ORIENT_EPS = 1e-12

# Recorded hatch-only rows (zero-based seeded-row id; exact float inputs).
_HATCH_ROWS = (
    (28, 'annulus', (0.6285891167403386, 16.0742251466567), 6, 0.5, False, False, True),
    (29, 'capsule', (15.961319534899237, 0.5302591514745312), 13, 0.5, False, False, True),
    (62, 'annulus', (-4.267850674838092, 12.973318069686815), 8, 1, False, False, False),
    (224, 'annulus', (3.8236262472641025, 6.722757313642105), 13, 2, False, False, False),
    (427, 'capsule', (19.50581444866724, 4.504220570809332), 8, 0.5, False, False, True),
    (428, 'annulus', (4.240428807752171, 6.932716624053177), 13, 1, False, False, False),
    (432, 'annulus', (-1.4386426139837123, 7.760597613098614), 13, 2, True, False, False),
    (468, 'annulus', (2.5017473994790436, 16.185003069523045), 6, 0.5, True, False, True),
    (500, 'annulus', (8.522548475561832, 9.060394605585833), 8, 2, False, True, False),
    (511, 'capsule', (17.609688551735793, 7.912145588225642), 4, 1, False, False, True),
    (669, 'capsule', (17.4670365276166, -8.274460103426842), 4, 1, True, False, True),
    (849, 'capsule', (16.38146531216195, 1.8865804141475369), 11, 0.5, True, False, True),
    (871, 'capsule', (26.85015618389147, -7.866333166139563), 4, 2, False, False, True),
    (880, 'annulus', (4.971861562480978, 5.604416086042023), 13, 2, False, True, False),
)

_WITNESS_ANNULUS = _HATCH_ROWS[0]
_WITNESS_CAPSULE = _HATCH_ROWS[1]


class _MockPart:
    name = 'pad'


def _endpoint_tol(scale) -> float:
    return _SHEET_ENDPOINT_TOL_MM / (float(scale) if scale else 1.0)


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


def _segments_interior_cross(a1, a2, b1, b2, *, endpoint_tol) -> bool:
    if not _segments_proper_cross(a1, a2, b1, b2):
        return False
    hit = _hit_point(a1, a2, b1, b2)
    if hit is None:
        return False
    return _nearest_endpoint(hit, a1, a2, b1, b2) > endpoint_tol


def _ring_edges(ring):
    pts = _open_loop(ring)
    if len(pts) < 2:
        return []
    return list(zip(pts, pts[1:] + pts[:1]))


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


def _in_disk(point, center, radius) -> bool:
    return math.hypot(point[0] - center[0], point[1] - center[1]) <= radius


def _in_stadium(point, half, radius) -> bool:
    x, y = point
    if abs(x) <= half:
        return abs(y) <= radius
    cap = half if x > 0.0 else -half
    return math.hypot(x - cap, y) <= radius


def _authored_in_exterior(point, kind, *, slack=0.0) -> bool:
    if kind == 'annulus':
        return _in_disk(point, ORIGIN, DISK_R + slack)
    return _in_stadium(point, CAP_HALF, CAP_R + slack)


def _authored_in_hole(point, kind, *, slack=0.0) -> bool:
    if kind != 'annulus':
        return False
    return math.hypot(point[0], point[1]) < HOLE_R - slack


def _sagitta(radius, n=_SAMPLES) -> float:
    return float(radius) * (1.0 - math.cos(math.pi / n))


def _sampled_circle(center, radius, n=_SAMPLES):
    cx, cy = center
    pts = [
        (cx + radius * math.cos(2.0 * math.pi * i / n),
         cy + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]
    pts.append(pts[0])
    return pts


def _sampled_stadium(half, radius, n=_SAMPLES):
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


def _fixture_rings(kind, *, reverse):
    if kind == 'annulus':
        outer = _sampled_circle(ORIGIN, DISK_R)
        holes = [_sampled_circle(ORIGIN, HOLE_R)]
    else:
        outer = _sampled_stadium(CAP_HALF, CAP_R)
        holes = []
    if reverse:
        outer = list(reversed(list(outer)))
        holes = [list(reversed(list(h))) for h in holes]
    return outer, holes


def _make_view(outer, holes, scale, *, missing_hlr):
    view = SectionView(part=_MockPart(), projection='top', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    view._source_cut_face_polylines_2d = [list(outer)]
    view._source_cut_face_regions_2d = [(list(outer), [list(h) for h in holes])]
    if missing_hlr:
        assert view._hidden_line_data is None
    else:
        visible = [list(outer)] + [list(h) for h in holes]
        data = HiddenLineData(visible_sharp=visible)
        data.recompute_bbox()
        view._hidden_line_data = data
        view._source_hlr = None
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


def _is_material(point, regions) -> bool:
    for outer, holes in regions:
        if not _point_in_ring(point, outer):
            continue
        if any(_point_in_ring(point, hole) for hole in holes):
            continue
        return True
    return False


def _hatch_and_outline(view):
    scale = view.effective_scale
    spacing = view.hatch_spacing_mm / (scale if scale else 1.0)
    regions = view.cut_face_regions_2d()
    hatch = []
    for outer, holes in regions:
        segs = generate_hatch_segments(
            outer, holes=holes, angle_deg=view.hatch_angle_deg,
            spacing_mm=spacing,
        )
        hatch.extend(segs)
    marks = _wave_marks(view)
    outline_edges = []
    for mark in marks:
        outline_edges.extend(_polyline_edges(mark))
    return regions, hatch, outline_edges, spacing


def _hatch_wave_crossings(hatch, outline_edges, *, scale):
    tol = _endpoint_tol(scale)
    hits = []
    for a, b in hatch:
        if math.hypot(b[0] - a[0], b[1] - a[1]) <= _ZERO_EDGE:
            continue
        for o1, o2 in outline_edges:
            if not _segments_interior_cross(a, b, o1, o2, endpoint_tol=tol):
                continue
            hit = _hit_point(a, b, o1, o2)
            d = _nearest_endpoint(hit, a, b, o1, o2)
            hits.append((hit, d, (a, b), (o1, o2)))
    return hits


def _assert_hatch_straight(hatch, angle_deg, spacing):
    angle_rad = math.radians(angle_deg % 180.0)
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)
    scan = []
    for a, b in hatch:
        vx, vy = b[0] - a[0], b[1] - a[1]
        mag = math.hypot(vx, vy)
        assert mag > _ZERO_EDGE, f'zero-length hatch {a!r}→{b!r}'
        cross = abs(vx * sin_a - vy * cos_a)
        assert cross / mag <= 1e-8, (
            f'hatch {a!r}→{b!r} is not at {angle_deg}° (cross={cross})'
        )
        scan.append(-a[0] * sin_a + a[1] * cos_a)
    uniq = sorted({round(v, 8) for v in scan})
    if len(uniq) < 2:
        return
    for lo, hi in zip(uniq, uniq[1:]):
        step = hi - lo
        n = max(1, int(round(step / spacing)))
        assert abs(step - n * spacing) <= 1e-6, (
            f'hatch scanlines {lo}→{hi} step {step} is not '
            f'{n}×spacing {spacing}'
        )


def _assert_hatch_in_authored(hatch, kind, scale):
    slack = _sagitta(DISK_R if kind == 'annulus' else CAP_R) + _endpoint_tol(scale)
    hole_slack = _sagitta(HOLE_R) + _endpoint_tol(scale)
    samples = []
    for a, b in hatch:
        samples.extend((a, b, ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)))
    for p in samples:
        assert _authored_in_exterior(p, kind, slack=slack), (
            f'hatch sample {p!r} is outside authored {kind} material'
        )
        assert not _authored_in_hole(p, kind, slack=hole_slack), (
            f'hatch sample {p!r} intrudes the authored hole'
        )


def _run_case(kind, center, radius, scale, *, reverse, missing_hlr, label):
    outer, holes = _fixture_rings(kind, reverse=reverse)
    view = _make_view(outer, holes, scale, missing_hlr=missing_hlr)
    view.crop(circle=(center, radius), style='freehand')
    regions, hatch, outline_edges, spacing = _hatch_and_outline(view)
    assert regions, f'{label}: expected cropped material'
    assert hatch, f'{label}: expected nonempty hatch'
    assert outline_edges, f'{label}: expected drawn crop outline'
    _assert_hatch_straight(hatch, view.hatch_angle_deg, spacing)
    _assert_hatch_in_authored(hatch, kind, view.effective_scale)
    crossings = _hatch_wave_crossings(
        hatch, outline_edges, scale=view.effective_scale)
    assert not crossings, (
        f'{label}: {len(crossings)} hatch×wave crossing(s) beyond '
        f'{_SHEET_ENDPOINT_TOL_MM} sheet-mm / scale; first {crossings[0]!r}'
    )
    for p in (
        (DISK_R + 5.0, 0.0) if kind == 'annulus'
        else (0.0, CAP_R + 5.0),
    ):
        assert not _is_material(p, regions), (
            f'{label}: authored non-material {p!r} is filled'
        )
    if kind == 'annulus':
        assert not _is_material((0.0, 0.0), regions), (
            f'{label}: hole centre is filled'
        )
    return regions, hatch, crossings


def test_orientation_oracle_reports_a_bow_tie():
    bow = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)]
    assert _segments_proper_cross(bow[0], bow[1], bow[2], bow[3])


def test_fixture_constants_match_curved_topology_module():
    from tests.test_drawing_circle_crop_curved_topology import (
        CAP_HALF as REF_CAP_HALF,
        CAP_R as REF_CAP_R,
        DISK_R as REF_DISK_R,
        HOLE_R as REF_HOLE_R,
        ORIGIN as REF_ORIGIN,
        _SAMPLES as REF_SAMPLES,
        _SHEET_ENDPOINT_TOL_MM as REF_SHEET,
    )
    assert ORIGIN == REF_ORIGIN
    assert (DISK_R, HOLE_R, CAP_HALF, CAP_R) == (
        REF_DISK_R, REF_HOLE_R, REF_CAP_HALF, REF_CAP_R)
    assert _SAMPLES == REF_SAMPLES
    assert _SHEET_ENDPOINT_TOL_MM == REF_SHEET


def test_witness_annulus_hatch_stays_inside_the_wave():
    """Raw-valid annulus: hatch met the live outline 0.1816 view-mm from
    every segment endpoint (0.0908 sheet-mm), over the 0.01 sheet-mm budget.
    """
    _rid, kind, center, radius, scale, reverse, missing_hlr, _valid = (
        _WITNESS_ANNULUS)
    _run_case(
        kind, center, radius, scale, reverse=reverse,
        missing_hlr=missing_hlr,
        label='witness annulus row 28',
    )


def test_witness_capsule_hatch_stays_inside_the_wave():
    """Raw-valid capsule: three hatch-only crossings at 0.111 / 0.230 /
    0.328 view-mm, negligible material excess.
    """
    _rid, kind, center, radius, scale, reverse, missing_hlr, _valid = (
        _WITNESS_CAPSULE)
    _run_case(
        kind, center, radius, scale, reverse=reverse,
        missing_hlr=missing_hlr,
        label='witness capsule row 29',
    )


@pytest.mark.parametrize(
    'row_id,kind,center,radius,scale,reverse,missing_hlr,raw_valid',
    _HATCH_ROWS,
    ids=[f'row{r[0]}-{r[1]}' for r in _HATCH_ROWS],
)
def test_recorded_hatch_only_rows_stay_inside_the_wave(
        row_id, kind, center, radius, scale, reverse, missing_hlr, raw_valid):
    _run_case(
        kind, center, radius, scale, reverse=reverse,
        missing_hlr=missing_hlr,
        label=(
            f'row {row_id} {kind} r={radius} scale={scale} '
            f'reverse={reverse} missing_hlr={missing_hlr} '
            f'raw_valid={raw_valid}'
        ),
    )


@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
@pytest.mark.parametrize('scale', (0.5, 1.0, 2.0))
def test_annulus_witness_winding_hlr_scale_controls(
        missing_hlr, reverse, scale):
    _rid, kind, center, radius, _s, _rev, _miss, _valid = _WITNESS_ANNULUS
    _run_case(
        kind, center, radius, scale, reverse=reverse,
        missing_hlr=missing_hlr,
        label=(
            f'annulus witness controls scale={scale} '
            f'reverse={reverse} missing_hlr={missing_hlr}'
        ),
    )


@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
@pytest.mark.parametrize('scale', (0.5, 1.0, 2.0))
def test_capsule_witness_winding_hlr_scale_controls(
        missing_hlr, reverse, scale):
    _rid, kind, center, radius, _s, _rev, _miss, _valid = _WITNESS_CAPSULE
    _run_case(
        kind, center, radius, scale, reverse=reverse,
        missing_hlr=missing_hlr,
        label=(
            f'capsule witness controls scale={scale} '
            f'reverse={reverse} missing_hlr={missing_hlr}'
        ),
    )
