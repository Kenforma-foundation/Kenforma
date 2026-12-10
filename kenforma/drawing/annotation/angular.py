"""
kenforma.drawing.annotation.angular
===================================
``AngularDimension`` — measures the angle between two rays sharing a
vertex. Anchored symbolically via three ``ViewPoint``s.

Geometry
--------
The user supplies three ViewPoints:

  - ``vertex`` — the corner where the two rays meet
  - ``from_``  — a point along the first ray (anywhere on it)
  - ``to_``    — a point along the second ray (anywhere on it)

The dimension's ``pos`` (sheet mm) determines where the value text
sits and, implicitly, the arc's radius — the arc has radius
``dist(vertex, pos)`` so it passes through ``pos``.

Render layout
-------------

  ┌─────── extension from from_ ──────┐
  │                                   │
  vertex ─────from_ ray───•   from_   │     ← extension goes past arc
                          │           │
                          ╲───arc────╱
                          ╲ value°  ╱
                          ╲        ╱
                          ╲ from_ ╱
   vertex ────to_ ray─────•──to_──┘     ← extension on this side too
                          │
                          arrowheads
                          tangent to
                          the arc

  - **Extension lines**: from each of from_ and to_, perpendicular
    to its ray, extending past the arc by DIM_EXTENSION_OVERSHOOT.
  - **Arc**: drawn between the two ray-arc intersection points.
  - **Arrowheads**: at the arc's endpoints, tangent to the arc.
  - **Value text**: along the arc's midpoint, perpendicular-to-radial.

For B5, the value reads horizontally (matching radial's convention)
rather than along the arc's tangent. Following the arc would be more
Y14.5-correct but adds complexity; horizontal text reads cleanly for
the common case where the angle is moderate.

The rendered arc is the sweep from ``from_`` to ``to_`` that
contains ``pos``. A placement in the reflex sector is drawn and
lettered as that reflex (270°, not the complementary 90°). Ordering
``from_`` and ``to_`` still picks the arrowhead direction on that
arc.
"""

from __future__ import annotations

import functools
import math
import re
from dataclasses import dataclass
from typing import Optional, TYPE_CHECKING

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.tolerance import Tolerance
from kenforma.drawing.annotation._symbols import DEGREE_SYMBOL, glyph_for

if TYPE_CHECKING:
    from kenforma.drawing.view.orthographic import ViewPoint
    from kenforma.drawing.document import Drawing
    from kenforma.drawing.backend.svg import SVGBackend


def _signed_sweep_containing_pos(theta_a, theta_b, theta_pos):
    """Signed sweep from ray *a* to ray *b* that contains ``pos``.

    Radians, positive counter-clockwise. ``|sweep|`` may exceed π so a
    reflex placement is lettered and drawn as the reflex (#4211).
    ``pos`` exactly on a ray selects the CCW sector. Returns ``None``
    when the rays coincide.
    """
    two_pi = 2.0 * math.pi
    ccw = (theta_b - theta_a) % two_pi
    if ccw < 1e-12 or (two_pi - ccw) < 1e-12:
        return None
    pos_from_a = (theta_pos - theta_a) % two_pi
    if pos_from_a <= ccw + 1e-12:
        return ccw
    return ccw - two_pi


def _aabb_at_baseline(tx, ty, width, ascent, descent):
    """Axis-aligned ink box of middle-anchored horizontal text.

    Baseline at ``(tx, ty)``. Ascent is +Y in sheet millimetres (SVG
    nested ``scale(1,-1)`` and PDF/DXF/LaTeX Y-up agree).
    """
    half = 0.5 * width
    return (tx - half, ty - descent, tx + half, ty + ascent)


def _min_dist_to_aabb(origin, aabb):
    ox, oy = origin
    xmin, ymin, xmax, ymax = aabb
    cx = min(max(ox, xmin), xmax)
    cy = min(max(oy, ymin), ymax)
    return math.hypot(cx - ox, cy - oy)


def _aabb_in_signed_sweep(aabb, vertex, theta_a, sweep, eps=1e-9):
    """True when every corner of ``aabb`` lies in the pos-selected sector."""
    vx, vy = vertex
    xmin, ymin, xmax, ymax = aabb
    two_pi = 2.0 * math.pi
    span = abs(sweep)
    for px, py in ((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax)):
        dx, dy = px - vx, py - vy
        if math.hypot(dx, dy) < 1e-12:
            continue
        theta = math.atan2(dy, dx)
        if sweep >= 0:
            delta = (theta - theta_a) % two_pi
        else:
            delta = (theta_a - theta) % two_pi
        if delta > span + eps:
            return False
    return True


def _angular_text_metrics(text, backend):
    """Width / ascent / descent of dimension lettering, sheet millimetres.

    Width is the DejaVu advance table the four backends place from.
    Ascent/descent are slightly larger than DejaVu's Win metrics so
    the placed AABB covers the ink the UXC pin measures.
    """
    from kenforma.drawing.backend._styles import (
        dim_text_height, lettering_em_size,
    )
    from kenforma.drawing.layout.title_block import (
        title_block_glyph_advance_em,
    )

    height = dim_text_height(backend)
    em = lettering_em_size(height)
    width = em * sum(
        title_block_glyph_advance_em(ord(ch), bold=False)
        for ch in str(text)
    )
    return width, em, 0.25 * em


def _push_text_along_ray(vertex, ux, uy, radius, gap, width, ascent, descent):
    """Smallest baseline on ``(ux, uy)`` whose AABB clears ``radius + gap``."""
    vx, vy = vertex

    def _at(R):
        tx, ty = vx + R * ux, vy + R * uy
        aabb = _aabb_at_baseline(tx, ty, width, ascent, descent)
        return (tx, ty), aabb, _min_dist_to_aabb(vertex, aabb)

    lo = radius + gap
    hi = radius + gap + 0.5 * math.hypot(width, ascent + descent) + max(
        ascent, descent)
    _, _, d_hi = _at(hi)
    guard = 0
    while d_hi < radius + gap and guard < 16:
        hi += math.hypot(width, ascent + descent)
        _, _, d_hi = _at(hi)
        guard += 1
    for _ in range(32):
        mid = 0.5 * (lo + hi)
        _, _, d = _at(mid)
        if d >= radius + gap:
            hi = mid
        else:
            lo = mid
    pos, aabb, _ = _at(hi)
    return pos, aabb


def _outward_tangent(theta, sweep):
    """Unit tangent at ``theta`` pointing out of the signed sector."""
    s = 1.0 if sweep > 0 else -1.0
    return (-math.sin(theta) * s, math.cos(theta) * s)


def _closest_on_aabb(px, py, aabb):
    xmin, ymin, xmax, ymax = aabb
    return (min(max(px, xmin), xmax), min(max(py, ymin), ymax))


def _closest_on_segment(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-18:
        return a
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2
    t = min(max(t, 0.0), 1.0)
    return (ax + t * dx, ay + t * dy)


def _point_segment_dist(p, a, b):
    ax, ay = a
    dx, dy = b[0] - ax, b[1] - ay
    L2 = dx * dx + dy * dy
    if L2 < 1e-18:
        return math.hypot(p[0] - ax, p[1] - ay)
    t = ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2
    t = min(max(t, 0.0), 1.0)
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


def _segments_cross(p, q, r, s):
    """True when segments ``pq`` and ``rs`` share a point."""
    def _o(a, b, c):
        v = (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
        return 0 if abs(v) < 1e-12 else (1 if v > 0 else -1)

    def _on(a, b, c):
        return (min(a[0], b[0]) - 1e-12 <= c[0] <= max(a[0], b[0]) + 1e-12
                and min(a[1], b[1]) - 1e-12 <= c[1] <= max(a[1], b[1]) + 1e-12)

    o1, o2 = _o(p, q, r), _o(p, q, s)
    o3, o4 = _o(r, s, p), _o(r, s, q)
    if o1 != o2 and o3 != o4:
        return True
    return ((o1 == 0 and _on(p, q, r)) or (o2 == 0 and _on(p, q, s))
            or (o3 == 0 and _on(r, s, p)) or (o4 == 0 and _on(r, s, q)))


def _aabb_segment_dist(aabb, a, b):
    """Distance from an axis-aligned box to segment ``ab`` (0 if they meet)."""
    xmin, ymin, xmax, ymax = aabb
    corners = ((xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax))
    for pt in (a, b):
        if xmin <= pt[0] <= xmax and ymin <= pt[1] <= ymax:
            return 0.0
    for i in range(4):
        if _segments_cross(corners[i], corners[(i + 1) % 4], a, b):
            return 0.0
    return min(
        min(_point_segment_dist(c, a, b) for c in corners),
        _min_dist_to_aabb(a, aabb),
        _min_dist_to_aabb(b, aabb),
    )


def _outside_family(vertex, theta_a, sweep, radius, gap,
                    width, ascent, descent):
    """Place the value outside the ``to_`` ray, with a leader.

    The whole box sits ``gap`` on the far side of the ``to_`` ray line,
    so it clears the ``to_`` extension line and arrowhead (both lie on
    the sector side of that line). The leader starts at the ``to_``
    arrow tip — on the ray line — and runs to the box, so it never
    crosses that arrowhead or extension line (#4213 FU-B).

    The on-ray AABB's outward projection is independent of the radius
    along the ray, so one bisection per *lift* is enough; ``extra``
    then slides that already-cleared box further out.
    """
    vx, vy = vertex
    theta_b = theta_a + sweep
    rx, ry = math.cos(theta_b), math.sin(theta_b)
    ox, oy = _outward_tangent(theta_b, sweep)
    x0, y0, x1, y1 = _aabb_at_baseline(vx, vy, width, ascent, descent)
    m0 = min((cx - vx) * ox + (cy - vy) * oy
             for cx, cy in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))
    tip = (vx + radius * rx, vy + radius * ry)
    span = math.hypot(width, ascent + descent)
    need = radius + gap
    hi_at_lift = {}

    def _at(R, lift):
        shift = gap + lift - m0
        tx = vx + R * rx + shift * ox
        ty = vy + R * ry + shift * oy
        box = _aabb_at_baseline(tx, ty, width, ascent, descent)
        return (tx, ty), box, _min_dist_to_aabb(vertex, box)

    def _hi(lift):
        cached = hi_at_lift.get(lift)
        if cached is not None:
            return cached
        lo = 0.0
        hi = need + span
        _, _, d_hi = _at(hi, lift)
        guard = 0
        while d_hi < need and guard < 16:
            hi += span
            _, _, d_hi = _at(hi, lift)
            guard += 1
        for _ in range(32):
            mid = 0.5 * (lo + hi)
            _, _, d = _at(mid, lift)
            if d >= need:
                hi = mid
            else:
                lo = mid
        hi_at_lift[lift] = hi
        return hi

    def place(extra=0.0, lift=0.0):
        pos, aabb, _ = _at(_hi(lift) + extra, lift)
        end = _closest_on_aabb(tip[0], tip[1], aabb)
        if math.hypot(end[0] - tip[0], end[1] - tip[1]) < 0.5:
            return pos, aabb, None
        return pos, aabb, (tip, end)

    return place


def _outside_to_ray(vertex, theta_a, sweep, radius, gap,
                    width, ascent, descent, extra=0.0, lift=0.0):
    """Value box parked outside the ``to_`` ray, and its leader."""
    return _outside_family(
        vertex, theta_a, sweep, radius, gap, width, ascent, descent)(
        extra, lift)


_KEEP_OUT_STEP_MM = 0.25
_LEADER_GRID_MM = 1.0
_LEADER_GRID_MAX_N = 12
_LEADER_GRID_CROWD_N = 4
_LEADER_GRID_CROWD_RETRY_N = 8
_LEADER_GRID_CHEAP_REACH_N = 40
_GRID_CELL_MM = 8.0
_VERTEX_COINCIDE_MM = 1e-6
_CROWD_ARCS = 8
_INTERFERE_PAD_MM = 80.0
_NEARER_OWN_MARGIN_MM = 1.5


def _theta_in_sweep(theta, theta_a, sweep, eps=1e-12):
    two_pi = 2.0 * math.pi
    span = abs(sweep)
    if sweep >= 0:
        delta = (theta - theta_a) % two_pi
    else:
        delta = (theta_a - theta) % two_pi
    return delta <= span + eps


def _arc_aabb(center, radius, theta_a, sweep):
    vx, vy = center
    t1 = theta_a + sweep
    pts = [(vx + radius * math.cos(theta_a), vy + radius * math.sin(theta_a)),
           (vx + radius * math.cos(t1), vy + radius * math.sin(t1))]
    lo, hi = (theta_a, t1) if sweep >= 0 else (t1, theta_a)
    k0 = math.ceil(lo / (0.5 * math.pi) - 1e-12)
    k1 = math.floor(hi / (0.5 * math.pi) + 1e-12)
    for k in range(k0, k1 + 1):
        t = k * 0.5 * math.pi
        pts.append((vx + radius * math.cos(t), vy + radius * math.sin(t)))
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return (min(xs), min(ys), max(xs), max(ys))


def _point_arc_dist(p, center, radius, theta_a, sweep):
    dx, dy = p[0] - center[0], p[1] - center[1]
    d = math.hypot(dx, dy)
    if d < 1e-18:
        return radius
    theta = math.atan2(dy, dx)
    if _theta_in_sweep(theta, theta_a, sweep):
        return abs(d - radius)
    a0 = (center[0] + radius * math.cos(theta_a),
          center[1] + radius * math.sin(theta_a))
    t1 = theta_a + sweep
    a1 = (center[0] + radius * math.cos(t1),
          center[1] + radius * math.sin(t1))
    return min(math.hypot(p[0] - a0[0], p[1] - a0[1]),
               math.hypot(p[0] - a1[0], p[1] - a1[1]))


def _segment_circle_points(a, b, center, radius):
    ax, ay = a[0] - center[0], a[1] - center[1]
    dx, dy = b[0] - a[0], b[1] - a[1]
    A = dx * dx + dy * dy
    if A < 1e-18:
        return ()
    B = 2.0 * (ax * dx + ay * dy)
    C = ax * ax + ay * ay - radius * radius
    disc = B * B - 4.0 * A * C
    if disc < 0.0:
        return ()
    s = math.sqrt(disc)
    out = []
    for t in ((-B - s) / (2.0 * A), (-B + s) / (2.0 * A)):
        if -1e-12 <= t <= 1.0 + 1e-12:
            out.append((a[0] + t * dx, a[1] + t * dy))
    return out


def _aabb_arc_dist(aabb, center, radius, theta_a, sweep):
    """Distance from an AABB to a circular arc (0 if they meet).

    Corners alone miss an arc that approaches the interior of an edge
    (#4227 M1). Each edge's closest point to the centre is included,
    and a circle wholly inside the box is distance 0.
    """
    x0, y0, x1, y1 = aabb
    cx, cy = center
    if x0 <= cx <= x1 and y0 <= cy <= y1:
        d_edge = min(cx - x0, x1 - cx, cy - y0, y1 - cy)
        if radius <= d_edge + 1e-12:
            return 0.0
    t1 = theta_a + sweep
    samples = [theta_a, t1]
    lo, hi = (theta_a, t1) if sweep >= 0 else (t1, theta_a)
    k0 = math.ceil(lo / (0.5 * math.pi) - 1e-12)
    k1 = math.floor(hi / (0.5 * math.pi) + 1e-12)
    for k in range(k0, k1 + 1):
        samples.append(k * 0.5 * math.pi)
    for t in samples:
        px = cx + radius * math.cos(t)
        py = cy + radius * math.sin(t)
        if x0 <= px <= x1 and y0 <= py <= y1:
            return 0.0
    corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
    best = min(_point_arc_dist(p, center, radius, theta_a, sweep)
               for p in corners)
    for t in (theta_a, t1):
        p = (cx + radius * math.cos(t), cy + radius * math.sin(t))
        best = min(best, _min_dist_to_aabb(p, aabb))
        if best <= 0.0:
            return 0.0
    edges = (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)),
             ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)))
    for a, b in edges:
        for ip in _segment_circle_points(a, b, center, radius):
            th = math.atan2(ip[1] - cy, ip[0] - cx)
            if _theta_in_sweep(th, theta_a, sweep):
                return 0.0
        q = _closest_on_segment(center, a, b)
        best = min(best, _point_arc_dist(q, center, radius, theta_a, sweep))
        if best <= 0.0:
            return 0.0
    return best


def _segment_arc_hits(p, q, center, radius, theta_a, sweep):
    for ip in _segment_circle_points(p, q, center, radius):
        th = math.atan2(ip[1] - center[1], ip[0] - center[0])
        if _theta_in_sweep(th, theta_a, sweep):
            return True
    return False


def _foreign_prims(foreign):
    """Normalize keep-out furniture to ``('seg', ...)`` / ``('arc', ...)``."""
    prims = []
    for item in foreign:
        if len(item) == 5 and item[0] == 'arc':
            _tag, center, radius, theta_a, sweep = item
            aabb = _arc_aabb(center, radius, theta_a, sweep)
            prims.append(('arc', center, radius, theta_a, sweep, aabb))
        else:
            a, b, kind = item
            aabb = (min(a[0], b[0]), min(a[1], b[1]),
                    max(a[0], b[0]), max(a[1], b[1]))
            prims.append(('seg', a, b, kind, aabb))
    return prims


class _StrokeGrid:
    """Uniform grid over foreign strokes, for keep-out queries.

    A lone dim never builds one. Production furniture uses one compact
    arc per neighbour plus the two extension lines and two arrowheads.
    Synthetic tests still pass tessellated ``(a, b, kind)`` segments.
    """

    __slots__ = ('inv', 'prims', 'grid', 'n', '_stamp', '_seen')

    def __init__(self, foreign, cell=_GRID_CELL_MM):
        self.inv = 1.0 / cell
        self.prims = _foreign_prims(foreign)
        n = len(self.prims)
        self.n = n
        grid = {}
        for i, prim in enumerate(self.prims):
            aabb = prim[-1]
            i0 = math.floor(aabb[0] * self.inv)
            i1 = math.floor(aabb[2] * self.inv)
            j0 = math.floor(aabb[1] * self.inv)
            j1 = math.floor(aabb[3] * self.inv)
            for gi in range(i0, i1 + 1):
                for gj in range(j0, j1 + 1):
                    bucket = grid.get((gi, gj))
                    if bucket is None:
                        grid[gi, gj] = [i]
                    else:
                        bucket.append(i)
        self.grid = grid
        self._stamp = 0
        self._seen = [0] * n

    def iter_near(self, aabb, pad, skip_arc=False):
        x0, y0, x1, y1 = aabb
        i0 = math.floor((x0 - pad) * self.inv)
        i1 = math.floor((x1 + pad) * self.inv)
        j0 = math.floor((y0 - pad) * self.inv)
        j1 = math.floor((y1 + pad) * self.inv)
        ncells = (i1 - i0 + 1) * (j1 - j0 + 1)
        prims = self.prims
        if ncells <= 0:
            return
        if not self.grid or ncells >= len(self.grid):
            for prim in prims:
                if skip_arc and _prim_is_arc(prim):
                    continue
                yield prim
            return
        self._stamp += 1
        stamp = self._stamp
        seen = self._seen
        get = self.grid.get
        for gi in range(i0, i1 + 1):
            for gj in range(j0, j1 + 1):
                bucket = get((gi, gj))
                if not bucket:
                    continue
                for i in bucket:
                    if seen[i] == stamp:
                        continue
                    seen[i] = stamp
                    prim = prims[i]
                    if skip_arc and _prim_is_arc(prim):
                        continue
                    yield prim


def _prim_is_arc(prim):
    return prim[0] == 'arc' or (prim[0] == 'seg' and prim[3] == 'arc')


def _foreign_min_dist(grid, box, keep):
    """Min distance from *box* to a foreign stroke.

    Strokes whose AABBs sit more than *keep* from *box* are skipped, so
    a clear box returns ``inf`` (already ≥ *keep*). Hits at 0 return
    immediately.
    """
    x0, y0, x1, y1 = box
    best = math.inf
    for prim in grid.iter_near(box, keep):
        sx0, sy0, sx1, sy1 = prim[-1]
        dx = max(sx0 - x1, x0 - sx1, 0.0)
        dy = max(sy0 - y1, y0 - sy1, 0.0)
        if dx >= best or dy >= best or dx >= keep or dy >= keep:
            continue
        if prim[0] == 'arc':
            _tag, center, radius, theta_a, sweep, _aabb = prim
            d = _aabb_arc_dist(box, center, radius, theta_a, sweep)
        else:
            _tag, a, b, _kind, _aabb = prim
            d = _aabb_segment_dist(box, a, b)
        if d < best:
            best = d
            if best <= 0.0:
                return 0.0
    return best


def _nearer_own_arc(foreign, box, vertex, radius,
                    margin=_NEARER_OWN_MARGIN_MM):
    """True when *box* is at least *margin* closer to this dim's arc
    than to any foreign compact arc (#4227 B3 / UXC H2)."""
    own = _min_dist_to_aabb(vertex, box) - radius
    best = math.inf
    for item in foreign:
        if not (len(item) == 5 and item[0] == 'arc'):
            continue
        d = _aabb_arc_dist(box, item[1], item[2], item[3], item[4])
        if d < best:
            best = d
            if best - own < margin:
                return False
    return math.isinf(best) or best - own >= margin


def _leader_crosses_arrow_ext_items(foreign, leader):
    """True when *leader* properly crosses a foreign arrow or ext.

    No grid. Used to accept a crowded default leader without building
    ``_StrokeGrid`` (#4227 B3 perf).
    """
    (x0, y0), (x1, y1) = leader
    L = math.hypot(x1 - x0, y1 - y0)
    e = 1e-6 / L if L > 0 else 0.0
    sx = x0 + e * (x1 - x0)
    sy = y0 + e * (y1 - y0)
    start = (sx, sy)
    end = leader[1]
    minx, maxx = (sx, x1) if sx <= x1 else (x1, sx)
    miny, maxy = (sy, y1) if sy <= y1 else (y1, sy)
    for item in foreign:
        if len(item) != 3:
            continue
        a, b, kind = item
        if kind == 'arc':
            continue
        ax, ay = a
        bx, by = b
        if (ax if ax >= bx else bx) < minx or (ax if ax <= bx else bx) > maxx:
            continue
        if (ay if ay >= by else by) < miny or (ay if ay <= by else by) > maxy:
            continue
        if _segments_cross(start, end, a, b):
            return True
    return False


def _leader_hits(grid, leader, skip_arc):
    (x0, y0), (x1, y1) = leader
    L = math.hypot(x1 - x0, y1 - y0)
    e = 1e-6 / L if L > 0 else 0.0
    start = (x0 + e * (x1 - x0), y0 + e * (y1 - y0))
    end = leader[1]
    laabb = (min(start[0], end[0]), min(start[1], end[1]),
             max(start[0], end[0]), max(start[1], end[1]))
    for prim in grid.iter_near(laabb, 0.0, skip_arc=skip_arc):
        sx0, sy0, sx1, sy1 = prim[-1]
        if sx0 > laabb[2] or laabb[0] > sx1 or sy0 > laabb[3] or laabb[1] > sy1:
            continue
        if prim[0] == 'arc':
            _tag, center, radius, theta_a, sweep, _aabb = prim
            if _segment_arc_hits(start, end, center, radius, theta_a, sweep):
                return True
        else:
            _tag, a, b, _kind, _aabb = prim
            if _segments_cross(start, end, a, b):
                return True
    return False


def _place_angular_value_text(vertex, theta_a, sweep, radius, text, backend,
                              foreign=()):
    """Baseline of the value, and an optional leader ``((x0,y0),(x1,y1))``.

    Push the AABB out along the bisector until it clears the arc
    circle. If that box will not sit between the extension lines,
    park it outside the ``to_`` ray with a leader from the ``to_``
    arrow tip (#4213 FU-B).

    ``foreign`` is the furniture of nearby other angular dimensions
    (same-vertex, or vertices close enough that a stroke can sit
    within the placement search). A placement is accepted only when
    the box is at least twice the own-arc gap from every foreign
    stroke and nearer its own arc than any foreign one (#4213 UXC
    keep-out). The box steps outward along the bisector, then outside
    the ``to_`` ray. Eight or more compact arcs at this vertex use a
    coarser grid and the cheap ``skip_arc`` leader check; they still
    search. When nothing meets *keep*, the candidate with the largest
    foreign clearance (and a leader that misses arrowheads and
    extension lines) is kept.
    """
    width, ascent, descent = _angular_text_metrics(text, backend)
    return _place_angular_box(
        tuple(vertex), theta_a, sweep, radius, width, ascent, descent,
        tuple(foreign))


@functools.lru_cache(maxsize=512)
def _place_angular_box(vertex, theta_a, sweep, radius, width, ascent,
                       descent, foreign):
    """Placement for a measured box; cached, since every backend and
    every neighbour's render asks again for the same answer."""
    from kenforma.drawing.backend._styles import (
        DIM_TEXT_CLEARANCE, LINE_WIDTH_DIMENSION,
    )

    gap = LINE_WIDTH_DIMENSION / 2.0 + DIM_TEXT_CLEARANCE
    keep = 2.0 * gap
    vx, vy = vertex
    mid_theta = theta_a + sweep / 2.0
    ux, uy = math.cos(mid_theta), math.sin(mid_theta)

    pos, aabb = _push_text_along_ray(
        vertex, ux, uy, radius, gap, width, ascent, descent)
    inside = _aabb_in_signed_sweep(aabb, vertex, theta_a, sweep)
    outside = _outside_family(
        vertex, theta_a, sweep, radius, gap, width, ascent, descent)

    if not foreign:
        # Lone dim: the keep-out never runs. Same placement as before
        # the neighbouring-dims pass.
        if inside:
            return pos, None
        o_pos, _o_box, o_leader = outside()
        return o_pos, o_leader

    # Crowd cut-off is same-vertex compact arcs only (#4227 B1). A
    # distant 90° on the same sheet is not a crowd.
    n_same = 0
    for item in foreign:
        if len(item) == 5 and item[0] == 'arc':
            cx, cy = item[1]
            if math.hypot(cx - vx, cy - vy) <= _VERTEX_COINCIDE_MM:
                n_same += 1
    crowded = n_same >= _CROWD_ARCS

    def _own(box):
        return _min_dist_to_aabb(vertex, box) - radius

    if crowded and inside:
        # Same box, leader from the to_ tip so the value is not
        # orphaned (#4227 B3). A checked leader skips nearer-own
        # (drop is only required when we would omit the leader).
        tip = (vx + radius * math.cos(theta_a + sweep),
               vy + radius * math.sin(theta_a + sweep))
        end = _closest_on_aabb(tip[0], tip[1], aabb)
        if math.hypot(end[0] - tip[0], end[1] - tip[1]) >= 0.5:
            leader = (tip, end)
            if not _leader_crosses_arrow_ext_items(foreign, leader):
                return pos, leader
        if _nearer_own_arc(foreign, aabb, vertex, radius):
            return pos, None

    o_pos = o_box = o_leader = None
    if crowded:
        o_pos, o_box, o_leader = outside()
        if (o_leader is not None
                and not _leader_crosses_arrow_ext_items(foreign, o_leader)):
            return o_pos, o_leader
        other = _outside_family(
            vertex, theta_a + sweep, -sweep, radius, gap,
            width, ascent, descent)
        a_pos, _a_box, a_leader = other()
        if (a_leader is not None
                and not _leader_crosses_arrow_ext_items(foreign, a_leader)):
            return a_pos, a_leader
        tip = (vx + radius * math.cos(theta_a + sweep),
               vy + radius * math.sin(theta_a + sweep))
        R = radius + gap + _LEADER_GRID_MM
        tx, ty = vx + R * ux, vy + R * uy
        box = _aabb_at_baseline(tx, ty, width, ascent, descent)
        end = _closest_on_aabb(tip[0], tip[1], box)
        if math.hypot(end[0] - tip[0], end[1] - tip[1]) >= 0.5:
            leader = (tip, end)
            if not _leader_crosses_arrow_ext_items(foreign, leader):
                return (tx, ty), leader

    grid = _StrokeGrid(foreign)

    def _cheap_ok(leader):
        return leader is not None and not _leader_hits(
            grid, leader, skip_arc=True)

    def _grid_steps(n):
        return sorted(
            ((i, j) for i in range(n + 1) for j in range(n + 1)
             if i or j),
            key=lambda ij: (ij[0] ** 2 + ij[1] ** 2, ij[1], ij[0]))

    def _other_family():
        return _outside_family(
            vertex, theta_a + sweep, -sweep, radius, gap,
            width, ascent, descent)

    def _cheap_along(place, n_from, n_to):
        for i in range(n_from, n_to + 1):
            c_pos, _c_box, c_leader = place(i * _LEADER_GRID_MM, 0.0)
            if _cheap_ok(c_leader):
                return c_pos, c_leader
        return None

    def _from_side_cheap():
        other = _other_family()
        a_pos, _a_box, a_leader = other()
        if _cheap_ok(a_leader):
            return a_pos, a_leader
        return None

    def _bisector_cheap(n_to=8):
        tip = (vx + radius * math.cos(theta_a + sweep),
               vy + radius * math.sin(theta_a + sweep))
        for k in range(1, n_to + 1):
            R = radius + gap + k * _LEADER_GRID_MM
            tx, ty = vx + R * ux, vy + R * uy
            box = _aabb_at_baseline(tx, ty, width, ascent, descent)
            end = _closest_on_aabb(tip[0], tip[1], box)
            if math.hypot(end[0] - tip[0], end[1] - tip[1]) < 0.5:
                continue
            leader = (tip, end)
            if _cheap_ok(leader):
                return (tx, ty), leader
        return None

    def _last_cheap(n_from):
        # Non-crowded: extra along to_, then from_ ray, then a short
        # bisector-out leader (#4227 B3).
        found = _cheap_along(
            outside, n_from, _LEADER_GRID_CHEAP_REACH_N)
        if found is not None:
            return found
        found = _from_side_cheap()
        if found is not None:
            return found
        return _bisector_cheap()

    if crowded:
        # Above the cut-off still reject a leader that crosses a
        # foreign arrowhead or extension line (#4227 B2). 4×4 first;
        # 8×8 only when that finds no clean cell. Drop the leader
        # only when the leaderless box is nearer this arc by
        # _NEARER_OWN_MARGIN_MM (#4227 B3). Default already failed
        # the no-grid arrow/ext check.
        seen = {(0, 0)}
        for n_try in (_LEADER_GRID_CROWD_N, _LEADER_GRID_CROWD_RETRY_N):
            for i, j in _grid_steps(n_try):
                if (i, j) in seen:
                    continue
                seen.add((i, j))
                extra = i * _LEADER_GRID_MM
                lift = j * _LEADER_GRID_MM
                c_pos, _c_box, c_leader = outside(extra, lift)
                if _cheap_ok(c_leader):
                    return c_pos, c_leader
        if inside and _nearer_own_arc(foreign, aabb, vertex, radius):
            return pos, None
        if _nearer_own_arc(foreign, o_box, vertex, radius):
            return o_pos, None
        found = _from_side_cheap()
        if found is not None:
            return found
        found = _bisector_cheap()
        if found is not None:
            return found
        if inside:
            return pos, None
        return o_pos, None

    # Max-clearance fallback (#4227 M2). Below the cut-off a
    # keep-clear leader that still hits an arc is held for the
    # last-resort skip_arc pass. Drop a dirty leader only when the
    # box is nearer this arc (#4227 B3).
    best_d = -1.0
    best_any = None
    best_cheap_rank = None
    best_cheap = None

    def _note(c_pos, c_box, c_leader):
        nonlocal best_d, best_any, best_cheap_rank, best_cheap
        d = _foreign_min_dist(grid, c_box, keep)
        if d > best_d:
            best_d = d
            best_any = (c_pos, c_leader)
        if c_leader is None or _cheap_ok(c_leader):
            # Prefer a clean leader over a leaderless box (UXC H2).
            rank = (c_leader is not None, d)
            if best_cheap_rank is None or rank > best_cheap_rank:
                best_cheap_rank = rank
                best_cheap = (c_pos, c_leader)
        return d

    if inside:
        d = _note(pos, aabb, None)
        if d >= keep:
            return pos, None
        R0 = math.hypot(pos[0] - vx, pos[1] - vy)
        k = 1
        while True:
            R = R0 + k * _KEEP_OUT_STEP_MM
            tx, ty = vx + R * ux, vy + R * uy
            box = _aabb_at_baseline(tx, ty, width, ascent, descent)
            if _own(box) > keep or not _aabb_in_signed_sweep(
                    box, vertex, theta_a, sweep):
                break
            d = _note((tx, ty), box, None)
            if d >= keep:
                return (tx, ty), None
            k += 1

    o_pos, o_box, o_leader = outside()
    d = _note(o_pos, o_box, o_leader)
    if d >= keep and (o_leader is None
                      or not _leader_hits(grid, o_leader, skip_arc=False)):
        return o_pos, o_leader
    reach = 2.0 * keep + math.hypot(width, ascent + descent)
    n = min(_LEADER_GRID_MAX_N, int(math.ceil(reach / _LEADER_GRID_MM)))
    steps = sorted(((i, j) for i in range(n + 1) for j in range(n + 1)
                    if i or j), key=lambda ij: (ij[0] ** 2 + ij[1] ** 2,
                                                ij[1], ij[0]))
    spaced = []
    if d >= keep and _cheap_ok(o_leader):
        spaced.append((o_pos, o_leader))
    for i, j in steps:
        extra = i * _LEADER_GRID_MM
        lift = j * _LEADER_GRID_MM
        c_pos, c_box, c_leader = outside(extra, lift)
        d = _note(c_pos, c_box, c_leader)
        if d < keep:
            continue
        if c_leader is None or not _leader_hits(
                grid, c_leader, skip_arc=False):
            return c_pos, c_leader
        spaced.append((c_pos, c_leader))
    for c_pos, c_leader in spaced:
        if c_leader is None or not _leader_hits(
                grid, c_leader, skip_arc=True):
            return c_pos, c_leader
    if best_any is not None:
        c_pos, c_leader = best_any
        if _cheap_ok(c_leader):
            return c_pos, c_leader
        c_box = _aabb_at_baseline(
            c_pos[0], c_pos[1], width, ascent, descent)
        if _nearer_own_arc(foreign, c_box, vertex, radius):
            return c_pos, None
        if best_cheap is not None and best_cheap[1] is not None:
            return best_cheap
        if best_cheap is not None:
            b_pos = best_cheap[0]
            b_box = _aabb_at_baseline(
                b_pos[0], b_pos[1], width, ascent, descent)
            if _nearer_own_arc(foreign, b_box, vertex, radius):
                return best_cheap
        found = _last_cheap(_LEADER_GRID_MAX_N + 1)
        if found is not None:
            return found
        if best_cheap is not None:
            return best_cheap
        return c_pos, None
    if inside:
        return pos, None
    return o_pos, None


def _frame_extent_mm(frame):
    """Max distance from the vertex to an extension-line or arc end.

    Extension lines start at ``from_`` / ``to_``, which can sit far
    beyond the dimension arc (#4227 LOW). A vertex-distance filter
    that only uses ``arc_radius`` drops those strokes.
    """
    vx, vy = frame.vertex
    pts = (frame.ext_a_start, frame.ext_a_end,
           frame.ext_b_start, frame.ext_b_end,
           frame.arc_a, frame.arc_b)
    return max(math.hypot(p[0] - vx, p[1] - vy) for p in pts)


def _frame_furniture(frame):
    """Strokes another angular dim keeps clear of.

    Extension lines and arrowhead triangles are ``(a, b, kind)``
    segments (``kind`` ``'ext'`` or ``'arrow'``). The dimension arc is
    one compact ``('arc', vertex, radius, theta_a, sweep)`` so a
    crowded vertex is nine primitives per neighbour, not a 2° polyline.
    """
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH,
    )

    segs = [(frame.ext_a_start, frame.ext_a_end, 'ext'),
            (frame.ext_b_start, frame.ext_b_end, 'ext'),
            ('arc', frame.vertex, frame.arc_radius, frame.theta_a, frame.sweep)]
    for tip, u_in, u_perp in ((frame.arc_a, frame.ta_inward, frame.ta_perp),
                              (frame.arc_b, frame.tb_inward, frame.tb_perp)):
        bcx = tip[0] + DIM_ARROWHEAD_LENGTH * u_in[0]
        bcy = tip[1] + DIM_ARROWHEAD_LENGTH * u_in[1]
        c1 = (bcx + DIM_ARROWHEAD_HALF_WIDTH * u_perp[0],
              bcy + DIM_ARROWHEAD_HALF_WIDTH * u_perp[1])
        c2 = (bcx - DIM_ARROWHEAD_HALF_WIDTH * u_perp[0],
              bcy - DIM_ARROWHEAD_HALF_WIDTH * u_perp[1])
        segs.extend(((tip, c1, 'arrow'), (c1, c2, 'arrow'),
                     (c2, tip, 'arrow')))
    return segs


# ── AngularDimension ──────────────────────────────────────────────────────────

@dataclass
class AngularDimension(Annotation):
    """Angular dimension between two rays sharing a vertex.

    Wave 233 leftover: shop-sheet consume of
    ``DimensionKind.ANGULAR``. Same vertex +
    rays + tessellated-arc furniture this
    class already draws; the rail now marks
    ``class="angular"`` so a sheet that
    drops the token is not a view of the
    declaration. Overlay angular-arc stays
    #806; Mark as angular arc stays #1331.
    ``LINEAR`` stays the offset span.
    Hole stays ``a7636776``. Through-line
    stays ``cbbb972c``. Chain stays
    ``c7960e67``. Origin stays ``c7f04d1c``.
    Between extremities stay ``716ac921``.
    Composite stays ``d6e8273b``. This
    leftover is the sheet consume, not a
    second table. The rail gained no field.

    Parameters
    ----------
    vertex
        ViewPoint at the corner where the two rays meet.
    from_
        ViewPoint along the first ray, defining its direction
        from the vertex.
    to_
        ViewPoint along the second ray, defining its direction
        from the vertex.
    pos
        Sheet-mm point where the value text sits. The arc's radius
        is implicitly ``dist(vertex, pos)`` so the arc passes through
        ``pos``.
    tolerance
        Tolerance spec. An explicit band is lettered. So is a
        part-declared ``ANGULAR`` plus-minus (degrees). A drawing-
        level ``default_tolerance`` — shipped mm LimitTol or
        user-set — is never attached (Andrew 2026-11-19; Lead
        ruling on #4213 B1).
    precision
        Decimal places in the displayed angle. Default 1 (angles are
        typically less precise than linear dimensions; ``45.0°`` reads
        cleaner than ``45.000°``).

    Notes
    -----
    ``pos`` picks which of the two sweeps between the rays is drawn:
    the arc that contains it. A 270° placement is lettered 270° and
    sets the large-arc flag; the complementary 90° is the other side
    of the chord. Ordering ``from_`` and ``to_`` still picks the
    arrowhead direction on that arc.
    """

    vertex:    'ViewPoint' = None
    from_:     'ViewPoint' = None
    to_:       'ViewPoint' = None
    pos:       tuple = (0.0, 0.0)
    tolerance: Optional[Tolerance] = None
    precision: int = 1

    def __post_init__(self):
        for name, vp in (('vertex', self.vertex),
                         ('from_',  self.from_),
                         ('to_',    self.to_)):
            if vp is None:
                raise ValueError(
                    f'AngularDimension requires {name}. Construct via '
                    f'view.endpoint(named_face).'
                )
        if self.precision < 0:
            raise ValueError(
                f'AngularDimension precision must be >= 0, got '
                f'{self.precision}.'
            )
        self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        # Andrew 2026-11-19 / Lead #4213: skip Drawing.default_tolerance
        # (shipped or user-set mm band). A part-declared ANGULAR
        # plus-minus is not the drawing default; lettered_tolerance
        # still returns it.
        return False

    def lettered_tolerance(self, drawing):
        """The band this angular dim prints, or ``None``.

        Own ``tolerance`` wins; else the matching part
        ``declared_plus_minus_for``. A drawing-level
        ``default_tolerance`` is never the fallback.
        """
        if self.tolerance is not None:
            return self.tolerance
        from kenforma.geometry.dimension import declared_plus_minus_for
        return declared_plus_minus_for(self, drawing)

    # ── Render ──────────────────────────────────────────────────────────────

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        """Render the angular dimension."""
        geom, value_text = self._compute(backend, drawing)
        if geom is None:
            return
        _emit_angular_svg(backend, geom, value_text)

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        """PDF parallel to ``render`` — same geometry, reportlab emit."""
        geom, value_text = self._compute(backend, drawing)
        if geom is None:
            return
        _emit_angular_pdf(backend, geom, value_text)

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        """TikZ parallel to ``render`` — same geometry, TikZ emit."""
        geom, value_text = self._compute(backend, drawing)
        if geom is None:
            return
        _emit_angular_latex(backend, geom, value_text)


    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        """R12 parallel to ``render`` — same geometry, DXF emit."""
        geom, value_text = self._compute(backend, drawing)
        if geom is None:
            return
        _emit_angular_dxf(backend, geom, value_text)

    def _compute(self, backend, drawing):
        """Resolve ViewPoints, compute angular geometry, format value
        text. Returns (geom, value_text) or (None, None) if the
        geometry is degenerate."""
        frame = self._frame()
        if frame is None:
            return None, None
        angle_deg = math.degrees(abs(frame.sweep))

        # Value text. Own tolerance, else a part-declared ANGULAR
        # plus-minus. Drawing.default_tolerance is a millimetre band
        # and is not attached (Andrew 2026-11-19; Lead #4213 B1).
        backend_name = getattr(backend, 'name', 'svg')
        prefix = ''
        suffix_glyph = glyph_for(DEGREE_SYMBOL, backend_name)
        nominal = f'{angle_deg:.{self.precision}f}'
        tol = self.lettered_tolerance(drawing)
        tol_suffix = ''
        if tol is not None:
            tol_suffix = tol.render_suffix(angle_deg, self.precision)
        value_text = (
            f'{prefix}{nominal}{suffix_glyph} {tol_suffix}'
            if tol_suffix else f'{prefix}{nominal}{suffix_glyph}'
        )

        foreign = ()
        others = [
            other for other in getattr(drawing, 'annotations', ()) or ()
            if other is not self and isinstance(other, AngularDimension)
        ]
        if others:
            segs = []
            vx, vy = frame.vertex
            own_r = frame.arc_radius
            for other in others:
                of = other._frame()
                if of is None:
                    continue
                ovx, ovy = of.vertex
                dv = math.hypot(ovx - vx, ovy - vy)
                if dv > _VERTEX_COINCIDE_MM:
                    # Furniture lives near each vertex, but extension
                    # lines start at from_/to_ and can reach far past
                    # the arc (#4227 LOW). Include that extent.
                    reach = (own_r
                             + _frame_extent_mm(of)
                             + _LEADER_GRID_MAX_N * _LEADER_GRID_MM
                             + _INTERFERE_PAD_MM)
                    if dv > reach:
                        continue
                segs.extend(other._furniture())
            foreign = tuple(segs)

        text_pos, leader = _place_angular_value_text(
            frame.vertex, frame.theta_a, frame.sweep, frame.arc_radius,
            value_text, backend, foreign=foreign)

        geom = _AngGeometry(
            vertex=frame.vertex,
            arc_a=frame.arc_a,
            arc_b=frame.arc_b,
            arc_radius=frame.arc_radius,
            sweep_ccw=(frame.sweep > 0),
            sweep=frame.sweep,
            theta_a=frame.theta_a, theta_b=frame.theta_b,
            ext_a_start=frame.ext_a_start, ext_a_end=frame.ext_a_end,
            ext_b_start=frame.ext_b_start, ext_b_end=frame.ext_b_end,
            ta_inward=frame.ta_inward,
            tb_inward=frame.tb_inward,
            ta_perp=frame.ta_perp,
            tb_perp=frame.tb_perp,
            text_pos=text_pos,
            leader=leader,
            # Wave 233 leftover: shop-sheet consume of
            # DimensionKind.ANGULAR. Overlay angular-arc
            # stays #806; Mark as angular arc stays
            # #1331. The class token is the sheet
            # mark — a LinearDimension stays the
            # #776 offset span and does not invent
            # this token. Hole stays a7636776.
            # Through-line stays cbbb972c. Chain
            # stays c7960e67. Origin stays
            # c7f04d1c. The rail gained no field.
            angular=True,
        )
        return geom, value_text

    def _furniture(self):
        """Cached ``_frame_furniture`` for keep-out. Empty when degenerate."""
        frame = self._frame()
        if frame is None:
            return ()
        hit = getattr(self, '_furniture_memo', None)
        if hit is not None and hit[0] is frame:
            return hit[1]
        segs = tuple(_frame_furniture(frame))
        self._furniture_memo = (frame, segs)
        return segs

    def _frame(self):
        """Arc, extension lines and arrowheads; no text. ``None`` when
        degenerate. Text-free so a neighbour's keep-out can read it
        without placing that neighbour's value."""
        key = (self.pos, id(self.vertex), id(self.from_), id(self.to_))
        memo = getattr(self, '_frame_memo', None)
        if memo is not None and memo[0] == key:
            return memo[1]
        frame = self._build_frame()
        self._frame_memo = (key, frame)
        return frame

    def _build_frame(self):
        """Uncached ``_frame`` body."""
        # Import here to keep load-time circular deps clean.
        from kenforma.drawing.annotation.dimension import _view_point_to_sheet

        vx, vy = _view_point_to_sheet(self.vertex)
        ax, ay = _view_point_to_sheet(self.from_)
        bx, by = _view_point_to_sheet(self.to_)

        # Ray unit vectors from vertex.
        ax_dx, ax_dy = ax - vx, ay - vy
        bx_dx, bx_dy = bx - vx, by - vy
        a_len = math.hypot(ax_dx, ax_dy)
        b_len = math.hypot(bx_dx, bx_dy)
        if a_len < 1e-6 or b_len < 1e-6:
            return None
        ax_u, ay_u = ax_dx / a_len, ax_dy / a_len
        bx_u, by_u = bx_dx / b_len, bx_dy / b_len

        # Angle of each ray (CCW from +X in sheet millimetres).
        theta_a = math.atan2(ay_u, ax_u)
        theta_b = math.atan2(by_u, bx_u)

        # Arc radius = dist(vertex, pos).
        pos_dx = self.pos[0] - vx
        pos_dy = self.pos[1] - vy
        arc_radius = math.hypot(pos_dx, pos_dy)
        if arc_radius < 1e-6:
            return None

        # Two sweeps join the rays: CCW in (0, 2π) and its clockwise
        # complement. ``pos`` picks the one that contains it, so a
        # 270° placement is lettered 270° rather than folded to 90°.
        sweep = _signed_sweep_containing_pos(
            theta_a, theta_b, math.atan2(pos_dy, pos_dx))
        if sweep is None:
            return None

        # Arc endpoints.
        a_arc_x = vx + arc_radius * ax_u
        a_arc_y = vy + arc_radius * ay_u
        b_arc_x = vx + arc_radius * bx_u
        b_arc_y = vy + arc_radius * by_u

        # Extension-line endpoints.
        from kenforma.drawing.backend._styles import (
            DIM_EXTENSION_GAP, DIM_EXTENSION_OVERSHOOT,
        )
        ext_a_start = (ax + DIM_EXTENSION_GAP * ax_u,
                       ay + DIM_EXTENSION_GAP * ay_u)
        ext_a_end   = (a_arc_x + DIM_EXTENSION_OVERSHOOT * ax_u,
                       a_arc_y + DIM_EXTENSION_OVERSHOOT * ay_u)
        ext_b_start = (bx + DIM_EXTENSION_GAP * bx_u,
                       by + DIM_EXTENSION_GAP * by_u)
        ext_b_end   = (b_arc_x + DIM_EXTENSION_OVERSHOOT * bx_u,
                       b_arc_y + DIM_EXTENSION_OVERSHOOT * by_u)

        # Arrowhead tangent unit vectors.
        sign = 1.0 if sweep > 0 else -1.0
        ta_inward_x = -ay_u * sign
        ta_inward_y =  ax_u * sign
        tb_inward_x =  by_u * sign
        tb_inward_y = -bx_u * sign
        ta_perp = (-ax_u, -ay_u)
        tb_perp = (-bx_u, -by_u)

        return _AngFrame(
            vertex=(vx, vy),
            arc_a=(a_arc_x, a_arc_y),
            arc_b=(b_arc_x, b_arc_y),
            arc_radius=arc_radius,
            sweep=sweep,
            theta_a=theta_a, theta_b=theta_b,
            ext_a_start=ext_a_start, ext_a_end=ext_a_end,
            ext_b_start=ext_b_start, ext_b_end=ext_b_end,
            ta_inward=(ta_inward_x, ta_inward_y),
            tb_inward=(tb_inward_x, tb_inward_y),
            ta_perp=ta_perp,
            tb_perp=tb_perp,
        )


# ── Geometry record ───────────────────────────────────────────────────────────

@dataclass(frozen=True)
class _AngFrame:
    vertex:      tuple
    arc_a:       tuple
    arc_b:       tuple
    arc_radius:  float
    sweep:       float
    theta_a:     float
    theta_b:     float
    ext_a_start: tuple
    ext_a_end:   tuple
    ext_b_start: tuple
    ext_b_end:   tuple
    ta_inward:   tuple
    tb_inward:   tuple
    ta_perp:     tuple
    tb_perp:     tuple


@dataclass(frozen=True)
class _AngGeometry:
    vertex:      tuple
    arc_a:       tuple
    arc_b:       tuple
    arc_radius:  float
    sweep_ccw:   bool
    sweep:       float       # signed radians; |sweep| may exceed π
    theta_a:     float       # radians
    theta_b:     float       # radians (the to_ ray, unwrapped)
    ext_a_start: tuple
    ext_a_end:   tuple
    ext_b_start: tuple
    ext_b_end:   tuple
    ta_inward:   tuple       # arrowhead-tip-inward unit vector at arc_a
    tb_inward:   tuple
    ta_perp:     tuple
    tb_perp:     tuple
    text_pos:    tuple
    leader:      Optional[tuple] = None  # ((x0, y0), (x1, y1)) or None
    # Wave 233 leftover: sheet AngularDimension
    # consume of DimensionKind.ANGULAR. Overlay
    # angular-arc stays #806.
    angular: bool = False

    @property
    def arc_angles(self) -> tuple:
        """``(start°, end°)``, sweeping **counter-clockwise** from the
        first to the second.

        The one arc description the four backends share, and the reason
        this is a property rather than four blocks of arithmetic. It was
        written out once per emitter — each normalising the sweep the
        short way round and each deciding for itself what to do about a
        clockwise one — which is precisely the shape that lets one
        backend draw the *complementary* arc: the same circle, the other
        way round, which looks entirely deliberate in whichever emitter
        gets it wrong.

        A clockwise sweep is the same arc named from its other end, so
        it is returned that way. R12's ``ARC`` already required exactly
        this and did the swap itself; now every backend gets it.

        A reflex sweep is *not* folded to the minor arc: 270° CCW is
        ``(θ_a, θ_a+270)``, which is what lets the SVG large-arc flag
        and the lettered value agree (#4210).

        This module's own rule — a renderer never decides anything — is
        what the four copies were quietly breaking.
        """
        start = math.degrees(self.theta_a)
        end = start + math.degrees(self.sweep)
        return (end, start) if self.sweep < 0 else (start, end)


# Outer wrap from svg.py: ``<g transform="translate(0,{h}) scale(1,-1)">``.
# A ``<title>`` such as ``PLATE scale(1,1)`` must not match (#4213 FU1).
_SVG_OUTER_WRAP_RE = re.compile(
    r'<g transform="translate\(0,\s*[^)]+\)\s+'
    r'scale\(\s*([^,\s)]+)\s*,\s*([^)\s]+)\s*\)"')


def _sheet_output_orientation(backend) -> float:
    """Sign of det of the linear map from sheet millimetres to the
    coordinates the backend emits.

    SVG wraps the page in ``scale(1,-1)``, so this is −1. PDF, DXF and
    LaTeX keep engineering Y-up, so +1. The SVG arc's sweep flag is
    derived from this sign (#4210): a Y-flip inverts which elliptical-
    arc centre the flags pick.

    The sign is read from the outer ``<g transform="translate(0,…)
    scale(…)">`` already emitted on the backend. A first ``scale()``
    anywhere would take a title like ``PLATE scale(1,1)``. Before
    ``begin_drawing`` there is no wrap to read, so SVG still defaults
    to −1.
    """
    from kenforma.drawing.backend.svg import SVGBackend
    if not isinstance(backend, SVGBackend):
        return 1.0
    for line in getattr(backend, '_lines', ()) or ():
        m = _SVG_OUTER_WRAP_RE.search(line)
        if m is None:
            continue
        det = float(m.group(1)) * float(m.group(2))
        if det == 0.0:
            continue
        return -1.0 if det < 0.0 else 1.0
    return -1.0


# ── SVG emission ──────────────────────────────────────────────────────────────

def _emit_angular_svg(backend, geom, text):
    from kenforma.drawing.annotation._svg_helpers import svg_arc_path, svg_font_size
    from kenforma.drawing.backend._styles import (
        DIMENSION_LINE_STYLE,
        ARROWHEAD_FILL,
        DIM_ARROWHEAD_LENGTH,
        DIM_ARROWHEAD_HALF_WIDTH,
        dim_text_height,
        fmt,
    )
    from kenforma.drawing.backend.svg import _xml_escape
    from kenforma.drawing.annotation.dimension import _line_svg, _arrowhead_svg

    stroke = DIMENSION_LINE_STYLE['stroke']
    sw     = fmt(DIMENSION_LINE_STYLE['stroke_width'])

    extras = []
    if geom.angular:
        extras.append('angular')
    kind = f' {" ".join(extras)}' if extras else ''
    backend.emit_line(
        f'    <g class="angular-dimension{kind}" '
        f'stroke="{stroke}" stroke-width="{sw}" fill="none">'
    )

    # Extension lines.
    backend.emit_line(_line_svg(geom.ext_a_start, geom.ext_a_end))
    backend.emit_line(_line_svg(geom.ext_b_start, geom.ext_b_end))

    # The arc, through the shared primitive. The sweep flag is derived
    # from the orientation of sheet millimetres in this backend (SVG's
    # outer Y-flip has det < 0); the large-arc flag follows the span
    # in ``arc_angles``. See ``svg_arc_path``.
    start_deg, end_deg = geom.arc_angles
    path = svg_arc_path(
        *geom.vertex, geom.arc_radius, start_deg, end_deg,
        orientation=_sheet_output_orientation(backend),
    )
    if path:
        backend.emit_line(f'      <path d="{path}"/>')

    if geom.leader is not None:
        backend.emit_line(_line_svg(geom.leader[0], geom.leader[1]))

    # Arrowheads at arc endpoints. Each tip is at the arc endpoint;
    # the base extends in the inward-tangent direction (along the
    # arc, back toward the other endpoint).
    backend.emit_line(_arrowhead_svg(
        tip=geom.arc_a,
        u_inward=geom.ta_inward,
        u_perp=geom.ta_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
        fill=ARROWHEAD_FILL,
    ))
    backend.emit_line(_arrowhead_svg(
        tip=geom.arc_b,
        u_inward=geom.tb_inward,
        u_perp=geom.tb_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
        fill=ARROWHEAD_FILL,
    ))

    # Value text — horizontal at the mid-arc position.
    tx, ty = geom.text_pos
    backend.emit_line(
        f'      <g transform="translate({fmt(tx)},{fmt(ty)}) scale(1,-1)" '
        f'stroke="none" fill="black">'
    )
    backend.emit_line(
        f'        <text x="0" y="0" '
        f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" font-size="{svg_font_size(dim_text_height(backend))}" '
        f'text-anchor="middle">{_xml_escape(text)}</text>'
    )
    backend.emit_line('      </g>')

    backend.emit_line('    </g>')


def _emit_angular_pdf(backend, geom, text):
    """PDF parallel to ``_emit_angular_svg`` — extension lines, arc
    path, two tangent arrowheads, mid-arc horizontal text."""
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_LENGTH,
        DIM_ARROWHEAD_HALF_WIDTH,
        dim_text_height,
    )
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_arc,
        pdf_draw_line,
        pdf_draw_arrowhead,
        pdf_draw_text,
        pdf_setup_dimension_style,
    )

    c = backend._canvas
    c.saveState()
    pdf_setup_dimension_style(c)

    # Extension lines.
    pdf_draw_line(c, geom.ext_a_start, geom.ext_a_end)
    pdf_draw_line(c, geom.ext_b_start, geom.ext_b_end)

    # The arc. reportlab's bounding box and signed extent are
    # ``pdf_draw_arc``'s business now.
    pdf_draw_arc(c, *geom.vertex, geom.arc_radius, *geom.arc_angles)

    if geom.leader is not None:
        pdf_draw_line(c, geom.leader[0], geom.leader[1])

    # Arrowheads at arc endpoints.
    pdf_draw_arrowhead(
        c, tip=geom.arc_a,
        u_inward=geom.ta_inward, u_perp=geom.ta_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )
    pdf_draw_arrowhead(
        c, tip=geom.arc_b,
        u_inward=geom.tb_inward, u_perp=geom.tb_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )

    # Value text horizontal at mid-arc.
    pdf_draw_text(c, geom.text_pos[0], geom.text_pos[1], text,
                  size=dim_text_height(backend), anchor='middle')

    c.restoreState()


def _emit_angular_latex(backend, geom, text):
    """TikZ parallel to ``_emit_angular_pdf``.

    The arc is TikZ's own ``arc`` operation, given the start point and
    a signed sweep — the same start angle and sweep the reportlab path
    is given from ``arc_angles``, so the two draw the same arc rather
    than complementary ones.
    """
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_arc, tex_draw_arrowhead, tex_draw_line, tex_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH,
        DIM_ARROWHEAD_LENGTH,
        dim_text_height,
        fmt,
    )
    from kenforma.drawing.annotation._latex_helpers import dimension_stroke_mm

    tex_draw_line(backend, geom.ext_a_start, geom.ext_a_end)
    tex_draw_line(backend, geom.ext_b_start, geom.ext_b_end)

    tex_draw_arc(backend, *geom.vertex, geom.arc_radius, *geom.arc_angles,
                 width_mm=dimension_stroke_mm())

    if geom.leader is not None:
        tex_draw_line(backend, geom.leader[0], geom.leader[1])

    tex_draw_arrowhead(
        backend, tip=geom.arc_a,
        u_inward=geom.ta_inward, u_perp=geom.ta_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )
    tex_draw_arrowhead(
        backend, tip=geom.arc_b,
        u_inward=geom.tb_inward, u_perp=geom.tb_perp,
        length=DIM_ARROWHEAD_LENGTH,
        half_width=DIM_ARROWHEAD_HALF_WIDTH,
    )

    tex_draw_text(backend, geom.text_pos[0], geom.text_pos[1], text,
                  size=dim_text_height(backend), anchor='middle',
                  fill_background=True)


def _emit_angular_dxf(backend, geom, text):
    """R12 parallel to ``_emit_angular_latex``.

    The dimension arc is a true ``ARC`` entity rather than a sampled
    one — the same reason a hole is a ``CIRCLE`` here. Its sweep is
    ``arc_angles``, the same description the other emitters get, handed
    to R12's own CCW start/end convention.
    """
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_arc, dxf_draw_arrowhead, dxf_draw_line, dxf_draw_text,
    )
    from kenforma.drawing.backend._styles import (
        DIM_ARROWHEAD_HALF_WIDTH, DIM_ARROWHEAD_LENGTH, dim_text_height,
    )

    dxf_draw_line(backend, geom.ext_a_start, geom.ext_a_end)
    dxf_draw_line(backend, geom.ext_b_start, geom.ext_b_end)

    # R12's own CCW start/end convention is where ``arc_angles``' came
    # from, so this is now the same call the other three make. The
    # centre is the vertex; it used to be re-derived from ``arc_a`` and
    # ``theta_a``, which is the same point by construction.
    dxf_draw_arc(backend, *geom.vertex, geom.arc_radius, *geom.arc_angles)

    if geom.leader is not None:
        dxf_draw_line(backend, geom.leader[0], geom.leader[1])

    dxf_draw_arrowhead(backend, tip=geom.arc_a,
                       u_inward=geom.ta_inward, u_perp=geom.ta_perp,
                       length=DIM_ARROWHEAD_LENGTH,
                       half_width=DIM_ARROWHEAD_HALF_WIDTH)
    dxf_draw_arrowhead(backend, tip=geom.arc_b,
                       u_inward=geom.tb_inward, u_perp=geom.tb_perp,
                       length=DIM_ARROWHEAD_LENGTH,
                       half_width=DIM_ARROWHEAD_HALF_WIDTH)

    dxf_draw_text(backend, geom.text_pos[0], geom.text_pos[1], text,
                  size=dim_text_height(backend), anchor='middle')
