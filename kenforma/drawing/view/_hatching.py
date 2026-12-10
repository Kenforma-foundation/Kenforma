"""
kenforma.drawing.view._hatching
===============================
Generate hatching line segments for a closed 2D polygon — used to fill
section-cut faces in ``SectionView`` rendering.

The standard engineering hatching pattern (per Y14.2 §6.3.4 and ISO
128-50) is **parallel lines at 45° from horizontal, spaced 2–3 mm apart
in drawing-space coordinates** (independent of view scale). Y14.2 also
asks that hatch not run parallel or perpendicular to the outline.

One hatch angle per body (Andrew, 2026-11-19, round 4): maximize the
minimum angle to that body's **long straight** edges. Circles are
angle-neutral, so a plain tube stays at 45°. There is no per-region
wedge split. A cut region too thin to hold two hatch lines at the
stock spacing is filled solid (Y14.2 thin-section convention).

The geometry: sweep a family of parallel lines across the polygon's
bbox at the chosen angle and spacing, clip each line to the polygon,
return the resulting visible segments.

Pure-Python — no OCC. Polygon clipping uses a parametric scan: for each
sweep line, intersect with every polygon edge, sort the t-values along
the sweep line, and pair them up (even-odd rule). This handles convex
and concave polygons and holes (a hole is another loop; even-odd
closes the hatching on either side of it).

Coordinates throughout are millimetres in the SVG backend's drawing-mm
frame (post-projection, post-view-scale). The caller is responsible for
projecting the cut face's outline polygon into view-frame mm before
calling.
"""

from __future__ import annotations

import math
from contextvars import ContextVar
from typing import Sequence

from kenforma.drawing.layout.lead_rulings import CENTRELINE_RULES


# ── Public API ────────────────────────────────────────────────────────────────

#: Default hatching angle (degrees, measured CCW from horizontal).
#: 45° is the Y14.2 / ISO 128-50 standard.
DEFAULT_HATCH_ANGLE_DEG: float = 45.0

#: Line weight of a hatching line, in drawing mm. The thin weight in
#: ``CENTRELINE_RULES`` (project rule, standard citation pending).
#: Named here rather than in a backend because all four draw it.
#: Callers inside a scaled view divide by the view scale, as they do for
#: every other stroke width.
HATCH_LINE_WIDTH_MM: float = CENTRELINE_RULES.thin_width_mm

#: Default hatching spacing in millimetres. 2.0 mm is the standard for
#: medium-density cross-sections; thin sections (< 5 mm wide) reduce to
#: ~1 mm spacing in practice but that's a per-section override, not a
#: default.
DEFAULT_HATCH_SPACING_MM: float = 2.0

#: Minimum angle between hatch lines and a long straight edge, in
#: degrees, when a better angle exists. Andrew round 4: about 20°.
HATCH_WALL_CLEARANCE_DEG: float = 20.0

_MIN_WALL_EDGE_MM = 1e-9
_ALIGN_ANGLE_EPS_DEG = 1e-9
_LONG_STRAIGHT_MIN_MM = 8.0
_LONG_STRAIGHT_MERGE_DEG = 3.0
_LONG_STRAIGHT_ACCUM_DEG = 8.0
_LONG_STRAIGHT_CORNER_DEG = 45.0
_CORRIDOR_PARALLEL_DEG = 25.0

#: Body-wide hatch angle plus the region keys it applies to.
_body_hatch: ContextVar[tuple | None] = ContextVar(
    'kenforma_body_hatch', default=None)


def generate_hatch_segments(
    polygon: list,
    *,
    holes: Sequence = (),
    angle_deg: float = DEFAULT_HATCH_ANGLE_DEG,
    spacing_mm: float = DEFAULT_HATCH_SPACING_MM,
    align_to_walls: bool | None = None,
) -> list:
    """Compute parallel hatching segments inside a closed 2D polygon.

    Parameters
    ----------
    polygon
        Closed polygon as a list of ``(x, y)`` vertices. The polygon is
        treated as closed: the implied edge from the last vertex back to
        the first is included. An explicitly-closed polygon (last vertex
        equal to first) also works — the duplicate is harmless.
    holes
        Closed loops *enclosed* by ``polygon`` — a bolt hole through the
        web of a sectioned bracket, the finger hole through a mug's
        handle. Each is left unhatched, because it is not material and a
        drawing that hatches it says it is.

        This needs no new algorithm. The sweep already pairs its
        crossings by the even-odd rule, so an inner loop contributes two
        more crossings on every line that meets it and the pairing
        closes the hatching either side of it by itself. Winding
        direction does not matter, which is why nothing here asks about
        it: a crossing is a crossing.
    angle_deg
        Preferred hatch angle, CCW from positive X (horizontal).
        45° → lines run from lower-left to upper-right. Stock 45°
        (or ``align_to_walls=True``) uses one body-wide angle from
        long straight edges when ``cut_face_regions_2d`` has bound
        it; otherwise this polygon's own long straights. Circles
        are ignored, so a plain tube stays 45°.
    spacing_mm
        Perpendicular distance between adjacent hatching lines, in mm.
        Must be positive.
    align_to_walls
        ``None`` (the default) aligns when ``angle_deg`` is 45°, which
        is what every backend passes for a stock ``SectionView``.
        Explicit 0°/90° calls from the scan-line unit tests are left
        alone. ``True`` / ``False`` force the choice.

    Returns
    -------
    list of ``((x0, y0), (x1, y1))``
        Line segments fully inside the polygon. Order is "from one
        end of the bbox to the other along the sweep direction"; tests
        rely only on the set of segments, not the order.

    Raises
    ------
    ValueError
        ``spacing_mm <= 0``, or ``polygon`` or any hole has fewer than 3
        vertices.
    """
    if spacing_mm <= 0:
        raise ValueError(f'spacing_mm must be positive, got {spacing_mm}')
    if len(polygon) < 3:
        raise ValueError(
            f'polygon must have at least 3 vertices, got {len(polygon)}'
        )
    for index, hole in enumerate(holes):
        if len(hole) < 3:
            raise ValueError(
                f'hole {index} must have at least 3 vertices, '
                f'got {len(hole)}'
            )

    angle, strips = _hatch_plan(
        polygon, holes, angle_deg, spacing_mm, align_to_walls)
    segments = _hatch_scanline(polygon, holes, angle, spacing_mm)
    fill_spacing = _solid_fill_spacing(spacing_mm)
    for strip in strips:
        for seg in _hatch_scanline(strip, (), angle, fill_spacing):
            (p0, p1) = seg
            mid = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
            if _in_material(polygon, holes, mid):
                segments.append(seg)
    return segments


def choose_hatch_angle_for_body(
    regions: Sequence,
    preferred_deg: float = DEFAULT_HATCH_ANGLE_DEG,
) -> float:
    """One hatch angle for every cut region of a body.

    Maximises the minimum undirected angle to the body's long
    straight edges. No long straights (a plain tube) returns
    ``preferred_deg`` (45°). If 45° already clears ~20° from every
    long straight, it is kept. Otherwise integer degrees 0..179,
    ``preferred_deg`` wins remaining ties.
    """
    tangents = []
    for outer, holes in _iter_regions(regions):
        tangents.extend(_long_straight_tangents(outer, holes))
    return _maximin_angle(tangents, preferred_deg)


def bind_body_hatch_angle(
    regions: Sequence,
    preferred_deg: float = DEFAULT_HATCH_ANGLE_DEG,
    *,
    angle_regions: Sequence | None = None,
) -> float:
    """Record the body-wide angle so ``generate_hatch_segments`` shares it.

    ``angle_regions`` is the uncropped body when a crop/break has
    rewritten ``regions``; hatch keys still follow ``regions`` so
    every clipped piece shares the source body's angle.
    """
    if not _should_align_to_walls(preferred_deg, None):
        _body_hatch.set(None)
        return preferred_deg % 180.0
    src = regions if angle_regions is None else angle_regions
    angle = choose_hatch_angle_for_body(src, preferred_deg)
    keys = frozenset(_region_key(outer, holes)
                     for outer, holes in _iter_regions(regions))
    _body_hatch.set((angle, keys))
    return angle


def hatch_parts_for_region(
    polygon: list,
    holes: Sequence = (),
    preferred_deg: float = DEFAULT_HATCH_ANGLE_DEG,
) -> list:
    """``[(outer, holes, angle_deg)]`` — one part, never a wedge split."""
    angle = choose_hatch_angle_for_body(
        [(polygon, holes)], preferred_deg)
    return [(polygon, list(holes), angle)]


def hatch_fill_plan(
    polygon: list,
    holes: Sequence = (),
    angle_deg: float = DEFAULT_HATCH_ANGLE_DEG,
    spacing_mm: float = DEFAULT_HATCH_SPACING_MM,
) -> tuple:
    """``(angle_deg, solid_quads)`` from ``generate_hatch_segments``.

    The DXF R2013 backend writes one pattern ``HATCH`` per region rather
    than strokes, so it cannot emit the segment list. This returns that
    function's own two decisions — the angle (the body-wide one when
    ``cut_face_regions_2d`` has bound it, #4212) and the thin-wall
    quads the stroke backends fill with dense lines — and adds no
    geometry or hatch rule of its own. SVG and PDF keep calling
    ``generate_hatch_segments`` and are unchanged.

    ``spacing_mm`` is view-frame mm (sheet spacing / view scale), as
    the stroke backends pass it.
    """
    return _hatch_plan(polygon, holes, angle_deg, spacing_mm, None)


def hatch_wall_clearance_deg(polygon, holes, segments) -> float:
    """Smallest angle (0–90°) between a hatch segment and a long straight.

    Used by the #4209 pin. A wall with no hatch within 3 mm is skipped.
    Circular tessellation is not a long straight.
    """
    runs = _long_straight_runs(polygon, holes)
    if not segments or not runs:
        return 90.0
    best = 90.0
    for run in runs:
        a, b, tangent, _length = run['span']
        mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        nearest = None
        nearest_d = 3.0
        for (p0, p1) in segments:
            d = _dist_point_to_segment(mid, p0, p1)
            if d < nearest_d:
                nearest_d = d
                nearest = (p0, p1)
        if nearest is None:
            continue
        (p0, p1) = nearest
        hatch = math.degrees(math.atan2(p1[1] - p0[1], p1[0] - p0[0]))
        delta = _line_angle_delta_deg(hatch, tangent)
        if delta < best:
            best = delta
    return best


def hatch_segments_near(point, segments, radius_mm) -> list:
    """Hatch segments whose closest point is within ``radius_mm``."""
    hits = []
    for (p0, p1) in segments:
        if _dist_point_to_segment(point, p0, p1) <= radius_mm:
            hits.append((p0, p1))
    return hits


# ── One angle per body; thin-section solid fill ───────────────────────────────

def _hatch_plan(polygon, holes, angle_deg, spacing_mm, align_to_walls):
    """Angle and thin-wall quads ``generate_hatch_segments`` itself uses."""
    angle = _resolve_hatch_angle(polygon, holes, angle_deg, align_to_walls)
    strips = [list(strip)
              for strip in _thin_straight_strips(polygon, holes, spacing_mm)
              if len(strip) >= 3]
    return angle, strips


def _should_align_to_walls(angle_deg, align_to_walls) -> bool:
    if align_to_walls is False:
        return False
    if align_to_walls is True:
        return True
    wrapped = angle_deg % 180.0
    return abs(wrapped - DEFAULT_HATCH_ANGLE_DEG) < _ALIGN_ANGLE_EPS_DEG


def _line_angle_delta_deg(a, b) -> float:
    """Angle between two undirected lines, in [0, 90]."""
    d = abs((a - b) % 180.0)
    if d > 90.0:
        d = 180.0 - d
    return d


def _directed_turn_deg(a, b) -> float:
    """Absolute heading change between directed edges, in [0, 180]."""
    return abs((b - a + 180.0) % 360.0 - 180.0)


def _region_key(polygon, holes):
    def _key(loop):
        return tuple((round(float(x), 6), round(float(y), 6)) for x, y in loop)
    return (_key(polygon), tuple(_key(h) for h in holes or ()))


def _iter_regions(items):
    """Yield ``(outer, holes)`` pairs; skip crop-identity junk entries."""
    for item in items or ():
        if not isinstance(item, (tuple, list)) or not item:
            continue
        outer = item[0]
        if not isinstance(outer, (list, tuple)) or not outer:
            continue
        if not isinstance(outer[0], (tuple, list)):
            continue
        holes = ()
        if len(item) > 1 and isinstance(item[1], (list, tuple)):
            holes = item[1]
            if holes and not isinstance(holes[0], (tuple, list)):
                holes = ()
        yield outer, holes


def _resolve_hatch_angle(polygon, holes, angle_deg, align_to_walls) -> float:
    ctx = _body_hatch.get()
    if ctx is not None:
        body_angle, keys = ctx
        if _region_key(polygon, holes) in keys:
            return body_angle
    if not _should_align_to_walls(angle_deg, align_to_walls):
        return angle_deg % 180.0
    return choose_hatch_angle_for_body([(polygon, holes)], angle_deg)


def _maximin_angle(tangents, preferred_deg) -> float:
    preferred = preferred_deg % 180.0
    dirs = [t for t, _length in tangents]
    if not dirs:
        return preferred

    def score(ang):
        return min(_line_angle_delta_deg(ang, t) for t in dirs)

    best = preferred
    best_s = score(preferred)
    if best_s + 1e-9 >= HATCH_WALL_CLEARANCE_DEG:
        return preferred
    for a in range(180):
        s = score(float(a))
        if s > best_s + 1e-9:
            best_s = s
            best = float(a)
    return best


def _wall_edges(polygon):
    pts = _open_loop(polygon)
    n = len(pts)
    if n < 2:
        return []
    edges = []
    for i in range(n):
        a = pts[i]
        b = pts[(i + 1) % n]
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length < _MIN_WALL_EDGE_MM:
            continue
        tangent = math.degrees(math.atan2(dy, dx))
        edges.append((a, b, tangent, length))
    return edges


def _point_in_polygon(polygon, point) -> bool:
    x, y = point
    inside = False
    pts = _open_loop(polygon)
    n = len(pts)
    if n < 3:
        return False
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        if (y0 > y) != (y1 > y):
            denom = y1 - y0
            if abs(denom) < 1e-18:
                continue
            crossing = x0 + (y - y0) * (x1 - x0) / denom
            if x < crossing:
                inside = not inside
    return inside


def _in_material(polygon, holes, point) -> bool:
    if not _point_in_polygon(polygon, point):
        return False
    return not any(_point_in_polygon(hole, point) for hole in holes or ())


def _ray_segment_t(ox, oy, dx, dy, a, b):
    sx, sy = b[0] - a[0], b[1] - a[1]
    denom = dx * sy - dy * sx
    if abs(denom) < 1e-18:
        return None
    qx, qy = a[0] - ox, a[1] - oy
    t = (qx * sy - qy * sx) / denom
    u = (qx * dy - qy * dx) / denom
    if t >= 0.0 and 0.0 <= u <= 1.0:
        return t
    return None


def _ray_hit_edge(origin, direction, polygon, holes):
    ox, oy = origin
    dx, dy = direction
    best = None
    best_edge = None
    edges = _wall_edges(polygon)
    for hole in holes or ():
        edges.extend(_wall_edges(hole))
    for edge in edges:
        a, b, _tangent, _length = edge
        hit = _ray_segment_t(ox, oy, dx, dy, a, b)
        if hit is None or hit < 1e-4:
            continue
        if best is None or hit < best:
            best = hit
            best_edge = edge
    return best, best_edge


def _inward_normal(a, b, polygon, holes):
    dx, dy = b[0] - a[0], b[1] - a[1]
    span = math.hypot(dx, dy)
    if span < 1e-18:
        return None
    n1 = (-dy / span, dx / span)
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    probe = 0.05
    p1 = (mid[0] + n1[0] * probe, mid[1] + n1[1] * probe)
    if _in_material(polygon, holes, p1):
        return n1
    n2 = (-n1[0], -n1[1])
    p2 = (mid[0] + n2[0] * probe, mid[1] + n2[1] * probe)
    if _in_material(polygon, holes, p2):
        return n2
    return None


def _corridor_thickness(a, b, polygon, holes):
    n = _inward_normal(a, b, polygon, holes)
    if n is None:
        return None, None
    mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
    probe = 0.05
    start = (mid[0] + n[0] * probe, mid[1] + n[1] * probe)
    hit, opposite = _ray_hit_edge(start, n, polygon, holes)
    if hit is None or opposite is None:
        return None, None
    if _line_angle_delta_deg(
            math.degrees(math.atan2(b[1] - a[1], b[0] - a[0])),
            opposite[2]) > _CORRIDOR_PARALLEL_DEG:
        return None, None
    return hit + probe, n


def _end_turn_deg(edges, first_i, last_i):
    n = len(edges)
    if n < 2:
        return 90.0, 90.0
    prev_i = (first_i - 1) % n
    next_i = (last_i + 1) % n
    t0 = edges[first_i][2]
    t1 = edges[last_i][2]
    before = _line_angle_delta_deg(edges[prev_i][2], t0)
    after = _line_angle_delta_deg(t1, edges[next_i][2])
    return before, after


def _long_straight_runs(polygon, holes=()):
    """Runs of collinear outline whose length is a real wall, not a chord."""
    runs = []
    loops = [polygon] + list(holes or ())
    for loop in loops:
        edges = _wall_edges(loop)
        n = len(edges)
        if n == 0:
            continue
        breaks = [
            i for i in range(n)
            if _directed_turn_deg(
                edges[(i - 1) % n][2], edges[i][2]) > _LONG_STRAIGHT_MERGE_DEG
        ]
        origin = breaks[0] if breaks else 0
        used = [False] * n
        for k in range(n):
            start = (origin + k) % n
            if used[start]:
                continue
            run_idx = [start]
            used[start] = True
            j = (start + 1) % n
            while j != start and not used[j]:
                if _directed_turn_deg(
                        edges[run_idx[-1]][2],
                        edges[j][2]) > _LONG_STRAIGHT_MERGE_DEG:
                    break
                run_idx.append(j)
                used[j] = True
                j = (j + 1) % n
            length = sum(edges[i][3] for i in run_idx)
            if length < _LONG_STRAIGHT_MIN_MM:
                continue
            if len(run_idx) == n:
                continue
            if _directed_turn_deg(
                    edges[run_idx[0]][2],
                    edges[run_idx[-1]][2]) > _LONG_STRAIGHT_ACCUM_DEG:
                continue
            a = edges[run_idx[0]][0]
            b = edges[run_idx[-1]][1]
            if math.hypot(b[0] - a[0], b[1] - a[1]) < 0.92 * length:
                continue
            before, after = _end_turn_deg(edges, run_idx[0], run_idx[-1])
            # Tessellated circle chords and crop-wave clips have a
            # gentle turn on at least one end. A real wall meets a
            # corner at both ends.
            if before < _LONG_STRAIGHT_CORNER_DEG \
                    or after < _LONG_STRAIGHT_CORNER_DEG:
                continue
            tangent = edges[run_idx[0]][2]
            runs.append({
                'span': (a, b, tangent, length),
                'edges': [edges[i] for i in run_idx],
            })
    return runs


def _long_straight_tangents(polygon, holes=()):
    return [(run['span'][2], run['span'][3])
            for run in _long_straight_runs(polygon, holes)]


def _solid_fill_spacing(spacing_mm) -> float:
    fill = spacing_mm * (HATCH_LINE_WIDTH_MM / DEFAULT_HATCH_SPACING_MM)
    return max(fill, 1e-3)


def _thin_straight_strips(polygon, holes, spacing_mm):
    """Quads covering long-straight corridors too thin for two hatch lines."""
    # Two stock hatch lines need about two spacings of width. A 1 mm
    # branch wall is filled; a 2.5 mm tube wall is not (plain-tube
    # identity). Threshold is one spacing, between those two.
    max_t = spacing_mm
    strips = []
    seen = []
    for run in _long_straight_runs(polygon, holes):
        a, b, _tangent, _length = run['span']
        probe_edge = run['edges'][len(run['edges']) // 2]
        thickness, normal = _corridor_thickness(
            probe_edge[0], probe_edge[1], polygon, holes)
        if thickness is None or thickness >= max_t or normal is None:
            continue
        mid = ((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5)
        if any(math.hypot(mid[0] - sx, mid[1] - sy) < 0.4 for sx, sy in seen):
            continue
        seen.append(mid)
        nx, ny = normal
        t = thickness
        strips.append([
            a,
            b,
            (b[0] + nx * t, b[1] + ny * t),
            (a[0] + nx * t, a[1] + ny * t),
        ])
    return strips


def _open_loop(polygon):
    pts = list(polygon)
    if len(pts) >= 2 and _close(pts[0], pts[-1], 1e-12):
        pts = pts[:-1]
    return pts


def _dist_point_to_segment(point, a, b) -> float:
    x, y = point
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    span = dx * dx + dy * dy
    if span <= 1e-18:
        return math.hypot(x - ax, y - ay)
    t = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / span))
    return math.hypot(x - (ax + t * dx), y - (ay + t * dy))


# ── Scan-line hatch ───────────────────────────────────────────────────────────

def _hatch_scanline(polygon, holes, angle_deg, spacing_mm) -> list:
    """Parallel hatch at a fixed angle. No wall alignment."""
    if len(polygon) < 3:
        return []
    # Hatching direction. Wrap angle into [0°, 180°) since hatching lines
    # are undirected — 45° and 225° produce the same pattern.
    angle_rad = math.radians(angle_deg % 180.0)
    cos_a = math.cos(angle_rad)
    sin_a = math.sin(angle_rad)

    # Rotate every polygon vertex into the hatching frame. In this frame
    # the hatching lines are horizontal (constant rotated-y), and we
    # sweep along the rotated-y axis. Transformation:
    #     u =  x·cos_a + y·sin_a    (along hatch direction)
    #     v = -x·sin_a + y·cos_a    (perpendicular to hatch direction)
    # The inverse is symmetric:
    #     x =  u·cos_a - v·sin_a
    #     y =  u·sin_a + v·cos_a
    def _rotate(loop):
        return [(x * cos_a + y * sin_a, -x * sin_a + y * cos_a)
                for (x, y) in loop]

    rotated_loops = [_rotate(polygon)] + [_rotate(hole) for hole in holes]

    # Bbox in rotated frame — determines sweep range. Taken from the
    # outer loop alone: a hole is inside it by definition, so it cannot
    # widen the sweep, and a caller who passes something that does has
    # given us a hole that is not one.
    v_min = min(p[1] for p in rotated_loops[0])
    v_max = max(p[1] for p in rotated_loops[0])

    # First sweep line: nudge inside the bbox so a line *exactly on*
    # the lower bound doesn't degenerate to a single intersection
    # point. The half-spacing offset is the conventional engineering
    # convention (hatching starts inset from the boundary).
    v0 = v_min + spacing_mm / 2.0

    segments: list = []
    eps = 1e-9

    # Build one edge list in the rotated frame, over every loop. The
    # sweep below does not care which loop an edge came from; that is
    # the whole reason holes cost nothing here.
    edges = []
    for loop in rotated_loops:
        n = len(loop)
        # Drop a trailing closing-vertex if present, since the edge loop
        # adds the closing edge implicitly via modulo.
        if n >= 2 and _close(loop[0], loop[-1], eps):
            loop = loop[:-1]
            n = len(loop)
        edges.extend((loop[i], loop[(i + 1) % n]) for i in range(n))

    v = v0
    while v < v_max:
        # Find every intersection of the horizontal line v=const with
        # the polygon edges. For each edge from (u1, v1) to (u2, v2):
        #   - skip if both endpoints are on the same side of the line
        #   - skip horizontal edges (v1 == v2) — they don't cross
        #   - otherwise parametric intersection: t = (v - v1) / (v2 - v1)
        crossings = []
        for ((u1, v1), (u2, v2)) in edges:
            if abs(v2 - v1) < eps:
                # Horizontal edge in rotated frame — never a crossing
                # (and treating it as one would produce duplicates).
                continue
            # Half-open interval [v1, v2) so a vertex exactly on the
            # sweep is counted once, not twice. This is the standard
            # scan-line convention for handling vertex-on-edge cases.
            if v1 <= v2:
                if v < v1 - eps or v >= v2 - eps:
                    continue
            else:
                if v < v2 - eps or v >= v1 - eps:
                    continue
            t = (v - v1) / (v2 - v1)
            u = u1 + t * (u2 - u1)
            crossings.append(u)

        if len(crossings) < 2:
            v += spacing_mm
            continue

        crossings.sort()

        # Even–odd rule: pair (0, 1), (2, 3), … and emit each pair.
        for i in range(0, len(crossings) - 1, 2):
            u0, u1 = crossings[i], crossings[i + 1]
            if u1 - u0 < eps:
                # Zero-length segment from tangent contact — skip.
                continue
            # Transform back to original (x, y) frame.
            p0 = (u0 * cos_a - v * sin_a, u0 * sin_a + v * cos_a)
            p1 = (u1 * cos_a - v * sin_a, u1 * sin_a + v * cos_a)
            segments.append((p0, p1))

        v += spacing_mm

    return segments


# ── Helpers ───────────────────────────────────────────────────────────────────

def _close(a: tuple, b: tuple, eps: float) -> bool:
    """True if two 2D points are within ``eps`` of each other (Chebyshev
    distance — fast and good enough for vertex-deduplication)."""
    return abs(a[0] - b[0]) < eps and abs(a[1] - b[1]) < eps


def polygon_area(polygon: list) -> float:
    """Signed area of a 2D polygon by the shoelace formula. Positive
    for counter-clockwise winding, negative for clockwise.

    Used by ``SectionView`` to detect degenerate (zero-area) cut faces
    and skip hatching them. Public so tests can verify hatching density
    against face area.
    """
    if len(polygon) < 3:
        return 0.0
    n = len(polygon)
    s = 0.0
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return s / 2.0
