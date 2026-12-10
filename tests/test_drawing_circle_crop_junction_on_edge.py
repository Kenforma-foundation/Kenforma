"""
tests/test_drawing_circle_crop_junction_on_edge.py
=================================================
Circular freehand crop of a 200×20 bar: part-edge junctions stay on
the bar.

``_pull_circle_vertex`` used to apply the styled radius at the
original vertex angle, which walked the circle/bar intersections off
the part edges (scale 2: y=0 became (91.699, 0)–(107.959, 0.413)).
The conformed region must intersect the drawn wave with those edges
instead. Walking the ring, the bar-edge transitions are the vertices
that sit on y=0 or y=20; they come in enter/leave pairs. At scale
0.5 the wave never reaches y=20, so that pair is absent.

Intersection oracle is orientation arithmetic local to this file
(N3), not production ``_open_segments_cross``.

No OCC. The live-outline crossing file only drops its xfails; this
file owns the junction pin. No API, save-format, or user-string change.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import HiddenLineData, SectionView


BAR_LENGTH = 200.0
BAR_HEIGHT = 20.0
_CROP_CENTER = (100.0, 10.0)
_CROP_RADIUS = 13.0
_SCALES = (0.5, 1.0, 2.0)
_JUNCTION_Y_TOL = 1e-9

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


def _bar_circle_view(scale):
    view = SectionView(part=_MockPart(), projection='front', pos=(160.0, 120.0))
    view.scale = scale
    view._normalise_scale()
    data = HiddenLineData(visible_sharp=[list(_BAR)])
    data.recompute_bbox()
    view._hidden_line_data = data
    view._source_hlr = None
    view._source_cut_face_polylines_2d = [list(_BAR)]
    view._source_cut_face_regions_2d = [(list(_BAR), [])]
    view.crop(circle=(_CROP_CENTER, _CROP_RADIUS), style='freehand')
    return view


def _bar_transitions(pts):
    """Bar-edge junctions in ring order: ``(y, point)`` on y=0 or y=20."""
    opened = _open_loop(pts)
    hits = []
    for p in opened:
        if abs(p[1] - 0.0) <= _JUNCTION_Y_TOL:
            hits.append((0.0, p))
        elif abs(p[1] - BAR_HEIGHT) <= _JUNCTION_Y_TOL:
            hits.append((BAR_HEIGHT, p))
    return hits


def _rotate_to_bottom(hits):
    """Canonicalize so the sequence starts at the first y=0 pair."""
    n = len(hits)
    if n == 0:
        return hits
    for i, (y, _p) in enumerate(hits):
        if y == 0.0:
            return hits[i:] + hits[:i]
    return hits


def test_orientation_oracle_reports_a_bow_tie():
    bow = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0), (1.0, 0.0)]
    hits = _self_crossings(bow)
    assert hits, 'bow-tie must be a non-adjacent self-crossing'


@pytest.mark.parametrize('scale', _SCALES)
def test_bar_circle_junction_endpoint_y_stays_on_the_part_edge(scale):
    view = _bar_circle_view(scale)
    regions = view.cut_face_regions_2d()
    assert regions, 'expected a cropped cut-face region'
    pts = regions[0][0]
    opened = _open_loop(pts)
    assert len(opened) >= 3
    transitions = _rotate_to_bottom(_bar_transitions(pts))
    ys = [y for y, _p in transitions]
    if scale == 0.5:
        assert ys == [0.0, 0.0], (
            f'scale=0.5: one bottom enter/leave pair, no top junction, '
            f'got {transitions!r}'
        )
        assert all(
            abs(p[1] - BAR_HEIGHT) > _JUNCTION_Y_TOL for p in opened
        ), 'scale=0.5 must not emit a y=20 vertex'
    else:
        assert ys == [0.0, 0.0, BAR_HEIGHT, BAR_HEIGHT], (
            f'scale={scale}: bottom then top enter/leave pairs, '
            f'got {transitions!r}'
        )
    for y, p in transitions:
        assert p[1] == pytest.approx(y, abs=_JUNCTION_Y_TOL), (scale, p)
        assert 0.0 < p[0] < BAR_LENGTH, (scale, p)
    bottoms = [p for y, p in transitions if y == 0.0]
    assert abs(bottoms[0][0] - bottoms[1][0]) > _JUNCTION_Y_TOL
    hits = _self_crossings(pts)
    assert not hits, f'scale={scale}: self-crossing {hits[0]!r}'
