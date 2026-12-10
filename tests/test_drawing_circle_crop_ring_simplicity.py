"""
tests/test_drawing_circle_crop_ring_simplicity.py
=================================================
#3782 B1 — circular freehand crop region rings must stay simple.

Splicing inward samples from the original clip junctions (before
relocation) emitted points that now sit past the moved vertex, so
non-adjacent region edges crossed. This file walks every pair of
non-adjacent region edges with an independent orientation predicate
(N3), not production ``_open_segments_cross``.

Coverage: 200×20 bar at 0.5 / 0.75 / 1 / 1.5 / 2, off-centre
``(100, 5) r=13``, tangent centres y=13 and y=7, both the injected-HLR
path and the missing-HLR path, both ring windings. Contained square
and disk crops must stay vertex-identical to an independently derived
min-radius envelope of a 64-gon wave, clipped to that gon.

No OCC. No API, save-format, or user-string change.
"""

from __future__ import annotations

import math

import pytest

from kenforma.drawing import HiddenLineData, SectionView


BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
_CROP_RADIUS = 13.0
_SCALES = (0.5, 0.75, 1.0, 1.5, 2.0)
_CENTERS = (
    (100.0, 10.0),   # bar middle
    (100.0, 5.0),    # off-centre
    (100.0, 13.0),   # tangent to y=0
    (100.0, 7.0),    # tangent to y=20
)
_CIRCLE_SAMPLES = 64
_FREEHAND_AMPLITUDE_MM = 2.0
_ZIGZAG_AMPLITUDE_MM = 1.5
_EPS = 1e-9

_BAR = [
    (0.0, 0.0), (BAR_LENGTH, 0.0), (BAR_LENGTH, BAR_HEIGHT),
    (0.0, BAR_HEIGHT), (0.0, 0.0),
]
_SQUARE = [
    (0.0, 0.0), (200.0, 0.0), (200.0, 200.0),
    (0.0, 200.0), (0.0, 0.0),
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


def _segments_proper_cross(a1, a2, b1, b2) -> bool:
    """Strict proper intersection. Touch or collinear overlap is not."""
    o1 = _orient(a1, a2, b1)
    o2 = _orient(a1, a2, b2)
    o3 = _orient(b1, b2, a1)
    o4 = _orient(b1, b2, a2)
    eps = 1e-12
    return (
        ((o1 > eps and o2 < -eps) or (o1 < -eps and o2 > eps))
        and ((o3 > eps and o4 < -eps) or (o3 < -eps and o4 > eps))
    )


def _self_crossings(ring):
    """Proper intersections between non-adjacent edges of ``ring``."""
    pts = _open_loop(ring)
    n = len(pts)
    if n < 4:
        return []
    hits = []
    for i in range(n):
        a1, a2 = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            dj = min(j - i, n - (j - i))
            if dj <= 1:
                continue
            b1, b2 = pts[j], pts[(j + 1) % n]
            if _segments_proper_cross(a1, a2, b1, b2):
                hits.append(((a1, a2), (b1, b2)))
    return hits


def _assert_simple(ring, *, label):
    hits = _self_crossings(ring)
    assert not hits, (
        f'{label}: {len(hits)} non-adjacent self-crossing(s); '
        f'first {hits[0]!r}'
    )


def _reverse_poly(poly):
    return list(reversed(list(poly)))


def _circle_gon(center, radius, n=_CIRCLE_SAMPLES):
    cx, cy = center
    return [
        (cx + radius * math.cos(2.0 * math.pi * i / n),
         cy + radius * math.sin(2.0 * math.pi * i / n))
        for i in range(n)
    ]


def _disk(center, radius, n=_CIRCLE_SAMPLES):
    pts = _circle_gon(center, radius, n)
    pts.append(pts[0])
    return pts


def _view_mm(sheet_mm, scale) -> float:
    scale_f = float(scale) if scale else 1.0
    return float(sheet_mm) / scale_f


def _zigzag_along(samples, scale):
    amp = _view_mm(_ZIGZAG_AMPLITUDE_MM, scale)
    points = []
    sign = 1.0
    n = len(samples)
    for i, (x, y) in enumerate(samples):
        if i in (0, n - 1):
            points.append((x, y))
            continue
        dx = samples[i][0] - samples[i - 1][0]
        dy = samples[i][1] - samples[i - 1][1]
        mag = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / mag, dx / mag
        points.append((x + sign * amp * nx, y + sign * amp * ny))
        sign = -sign
    return points


def _freehand_along(samples, scale):
    amp = _view_mm(_FREEHAND_AMPLITUDE_MM, scale)
    points = []
    n = max(len(samples) - 1, 1)
    for i, (x, y) in enumerate(samples):
        if i in (0, len(samples) - 1):
            points.append((x, y))
            continue
        dx = samples[i][0] - samples[i - 1][0]
        dy = samples[i][1] - samples[i - 1][1]
        mag = math.hypot(dx, dy) or 1.0
        nx, ny = -dy / mag, dx / mag
        offset = amp * math.sin(2.0 * math.pi * i / n)
        points.append((x + offset * nx, y + offset * ny))
    return points


def _wave_to_exact_styled(wave, center, radius):
    """Exact circle points at each wave sample's polar angle."""
    cx, cy = center
    exact, styled = [], []
    for p in wave:
        ang = math.atan2(p[1] - cy, p[0] - cx)
        exact.append((cx + radius * math.cos(ang),
                      cy + radius * math.sin(ang)))
        styled.append(p)
    return exact, styled


def _inward_envelope(exact, styled, center, radius):
    cx, cy = center
    out = []
    for e, w in zip(exact, styled):
        rs = math.hypot(w[0] - cx, w[1] - cy)
        out.append(w if rs < radius - _EPS else e)
    if out and out[0] != out[-1]:
        out.append(out[0])
    return out


def _clip_halfplane(points, a, b):
    """Keep the left side of directed edge ``a``→``b``."""
    pts = _open_loop(points)
    if not pts:
        return []

    def inside(p) -> bool:
        return ((b[0] - a[0]) * (p[1] - a[1])
                - (b[1] - a[1]) * (p[0] - a[0])) >= -_EPS

    def hit(p, q):
        dx, dy = q[0] - p[0], q[1] - p[1]
        ex, ey = b[0] - a[0], b[1] - a[1]
        den = dx * ey - dy * ex
        if abs(den) <= _EPS:
            return p
        t = ((a[0] - p[0]) * ey - (a[1] - p[1]) * ex) / den
        return (p[0] + t * dx, p[1] + t * dy)

    out = []
    prev = pts[-1]
    prev_in = inside(prev)
    for curr in pts:
        curr_in = inside(curr)
        if curr_in:
            if not prev_in:
                out.append(hit(prev, curr))
            out.append(curr)
        elif prev_in:
            out.append(hit(prev, curr))
        prev = curr
        prev_in = curr_in
    return out


def _clip_convex(subject, clipper):
    output = _open_loop(subject)
    n = len(clipper)
    for i in range(n):
        output = _clip_halfplane(output, clipper[i], clipper[(i + 1) % n])
        if not output:
            return []
    if output and output[0] != output[-1]:
        output.append(output[0])
    return output


def _ring_key(points, nd=9):
    """Rotation- and winding-invariant vertex key."""
    opened = _open_loop(points)
    keyed = [(round(p[0], nd), round(p[1], nd)) for p in opened]
    i = min(range(len(keyed)), key=lambda k: keyed[k])
    rot = keyed[i:] + keyed[:i]
    rev = list(reversed(keyed))
    j = min(range(len(rev)), key=lambda k: rev[k])
    return tuple(min(rot, rev[j:] + rev[:j]))


def _expected_disk_ring(center, radius, style, scale):
    """Min-radius envelope of a 64-gon wave, clipped to that gon."""
    gon = _circle_gon(center, radius)
    wave = (_zigzag_along if style == 'zigzag' else _freehand_along)(
        gon, scale)
    exact, styled = _wave_to_exact_styled(wave, center, radius)
    env = _inward_envelope(exact, styled, center, radius)
    return _clip_convex(env, gon)


def _make_view(outline, scale, center, radius, *, missing_hlr):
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
    view.crop(circle=(center, radius), style='freehand')
    return view


def test_orientation_oracle_reports_a_bow_tie():
    bow = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)]
    hits = _self_crossings(bow)
    assert hits, 'bow-tie must be a non-adjacent self-crossing'


@pytest.mark.parametrize('scale', _SCALES)
@pytest.mark.parametrize('center', _CENTERS)
@pytest.mark.parametrize('missing_hlr', (False, True), ids=('hlr', 'missing_hlr'))
@pytest.mark.parametrize('reverse', (False, True), ids=('ccw', 'cw'))
def test_bar_circle_region_ring_is_simple(scale, center, missing_hlr, reverse):
    outline = _reverse_poly(_BAR) if reverse else list(_BAR)
    view = _make_view(
        outline, scale, center, _CROP_RADIUS, missing_hlr=missing_hlr)
    regions = view.cut_face_regions_2d()
    assert regions, (
        f'expected a cropped region scale={scale} center={center}'
    )
    _assert_simple(
        regions[0][0],
        label=(
            f'scale={scale} center={center} '
            f'missing_hlr={missing_hlr} reverse={reverse}'
        ),
    )


@pytest.mark.parametrize('scale', (0.5, 1.0, 2.0))
@pytest.mark.parametrize('style', ('freehand', 'zigzag'))
@pytest.mark.parametrize('kind', ('square', 'disk'))
def test_contained_square_and_disk_match_inward_loop(scale, style, kind):
    """Full-disk crop matches an independently derived min-radius envelope."""
    center, radius = (100.0, 100.0), 13.0
    outline = _SQUARE if kind == 'square' else _disk(center, radius)
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    data = HiddenLineData(visible_sharp=[list(outline)])
    data.recompute_bbox()
    view._hidden_line_data = data
    view._source_hlr = None
    view._source_cut_face_polylines_2d = [list(outline)]
    view._source_cut_face_regions_2d = [(list(outline), [])]
    view.crop(circle=(center, radius), style=style)
    (outer, holes), = view.cut_face_regions_2d()
    assert holes == []
    expected = _expected_disk_ring(
        center, radius, style, view.effective_scale)
    assert _ring_key(outer) == _ring_key(expected)
