"""Authoring helpers for ``Part.cut_extrude`` thin / draft.

Pure Python — no OCC. The evaluator builds the cut tool from the
params this module normalises. ``thin`` is a length Quantity (the
wall thickness), not the boolean ``Part.extrude`` uses with
``thickness=``.
"""

from __future__ import annotations

import math

from kenforma.part.rib import sketch_is_closed_rib_profile


CUT_EXTRUDE_THIN_NONPOSITIVE = (
    "Part.cut_extrude(thin=...) must be a positive length."
)

CUT_EXTRUDE_THIN_GE_HALF_WIDTH = (
    "Part.cut_extrude(thin=...) must be less than the profile half-width."
)

CUT_EXTRUDE_DRAFT_GE_90 = (
    "Part.cut_extrude(draft=...) must be inside ±90 degrees."
)

CUT_EXTRUDE_OPEN_WITHOUT_THIN = (
    "Part.cut_extrude refuses an open profile without thin."
)

CUT_EXTRUDE_THIN_DIR = (
    "Part.cut_extrude(thin_dir=...) must be 'inward', 'outward', or "
    "'both', got {value!r}."
)

CUT_EXTRUDE_DRAFT_DIR = (
    "Part.cut_extrude(draft_dir=...) must be 'outward' or 'inward', "
    "got {value!r}."
)

CUT_EXTRUDE_DRAFT_COLLAPSE = (
    "Part.cut_extrude refuses a draft that collapses or "
    "self-intersects the far profile."
)

CUT_EXTRUDE_MULTI_LOOP = (
    "Part.cut_extrude refuses thin or draft unless the sketch has "
    "exactly one profile loop."
)

CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED = (
    "Part.cut_extrude thin/draft needs a closed circle, ellipse, "
    "or polyline."
)

CUT_EXTRUDE_THIN_WITH_UP_TO = (
    "Part.cut_extrude refuses thin combined with up_to."
)

_THIN_DIRS = ('inward', 'outward', 'both')
_DRAFT_DIRS = ('outward', 'inward')


def _other_cut_boundary_collections():
    """Ordinary cut-section collections, from the sketch model.

    A leftover non-construction entity here means the sketch is not
    a text-only closed profile; closed circles / polylines /
    line+arc slots are decided first. The names come from
    :data:`kenforma.sketch._spline_loop._BOUNDARY_COLLECTIONS`, the
    sketch model's profile-bearing stores, minus ``_texts`` which
    this helper inspects on its own.
    """
    from kenforma.sketch._spline_loop import _BOUNDARY_COLLECTIONS
    return tuple(
        name for name in _BOUNDARY_COLLECTIONS if name != '_texts')


def normalize_thin_dir(value) -> str:
    """``'inward'``, ``'outward'``, or ``'both'``."""
    key = str(value or 'inward').strip().lower()
    if key not in _THIN_DIRS:
        raise ValueError(CUT_EXTRUDE_THIN_DIR.format(value=value))
    return key


def normalize_draft_dir(value) -> str:
    """``'outward'`` or ``'inward'``."""
    key = str(value or 'outward').strip().lower()
    if key not in _DRAFT_DIRS:
        raise ValueError(CUT_EXTRUDE_DRAFT_DIR.format(value=value))
    return key


def sketch_is_closed_cut_profile(sketch) -> bool:
    """True when the sketch is a closed cut section.

    :func:`sketch_is_closed_rib_profile` does not see a line+arc
    cycle (a slot) or multiple disjoint closed polygon loops. Those
    still cut as solid prisms, so they must not trip the
    open-without-thin refusal. Closed non-construction ``sk.text``
    glyph contours are the same family — they extrude and cut — but
    the rib helper does not look at ``_texts``.
    """
    if sketch_is_closed_rib_profile(sketch):
        return True
    from kenforma.sketch._corner import closed_profile
    if closed_profile(sketch) is not None:
        return True
    if _sketch_has_closed_text_cut_profiles(sketch):
        return True
    return _sketch_has_multi_closed_loops(sketch)


def _sketch_has_multi_closed_loops(sketch) -> bool:
    """True when every non-construction curve component in ``sketch`` is a closed loop."""
    if sketch is None:
        return False
    for pl in (getattr(sketch, '_polylines', None) or {}).values():
        if not getattr(pl, 'construction', False) and not getattr(pl, 'closed', True):
            return False
    try:
        from kenforma.export.sketch_loops import _collect_loops

        loops, open_groups, branching, zeros, duplicates = _collect_loops(sketch)
    except Exception:
        return False
    geom_loops = [lp for lp in loops if getattr(lp, 'kind', '') != 'text']
    return bool(geom_loops) and not open_groups and not branching and not zeros and not duplicates


def _sketch_has_closed_text_cut_profiles(sketch) -> bool:
    """True when a non-construction SketchText holds closed glyphs.

    Construction text, whitespace / no-outline text, and a sketch
    that also holds ordinary open geometry stay False. Circles,
    polylines, and line+arc slots are decided above this helper.
    """
    if sketch is None:
        return False
    from kenforma.geometry.sweep_path import _construction_entity_ids

    skip = _construction_entity_ids(sketch)
    for collection in _other_cut_boundary_collections():
        for entity in (getattr(sketch, collection, None) or {}).values():
            if id(entity) not in skip:
                return False
    for text in (getattr(sketch, '_texts', None) or {}).values():
        if id(text) in skip:
            continue
        if getattr(text, 'construction', False):
            continue
        for loop in getattr(text, 'profile_loops', None) or ():
            if _closed_ring(loop) is not None:
                return True
    return False


def refuse_open_profile_without_thin(sketch, thin) -> None:
    """Refuse an open path when ``thin`` is omitted."""
    if thin is not None:
        return
    if sketch_is_closed_cut_profile(sketch):
        return
    raise ValueError(CUT_EXTRUDE_OPEN_WITHOUT_THIN)


def refuse_nonpositive_thin(thin_si) -> None:
    if thin_si is None:
        return
    if not math.isfinite(float(thin_si)) or float(thin_si) <= 0.0:
        raise ValueError(CUT_EXTRUDE_THIN_NONPOSITIVE)


def refuse_draft_ge_90(draft_si) -> None:
    if draft_si is None:
        return
    if not math.isfinite(float(draft_si)):
        raise ValueError(CUT_EXTRUDE_DRAFT_GE_90)
    if abs(float(draft_si)) >= math.pi / 2.0:
        raise ValueError(CUT_EXTRUDE_DRAFT_GE_90)


def refuse_thin_ge_half_width(sketch, thin_si, thin_dir: str = 'inward') -> None:
    """Refuse a closed-profile wall that would collapse the offset."""
    if thin_si is None:
        return
    if not sketch_is_closed_rib_profile(sketch):
        return
    half = profile_half_width_si(sketch)
    inward = _inward_offset_si(float(thin_si), thin_dir)
    if half is not None and inward >= half:
        raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
    profile = cut_extrude_profile(sketch)
    if profile is None:
        return
    try:
        thin_profiles(profile, thin_si, thin_dir)
    except ValueError as exc:
        raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH) from exc


def refuse_draft_collapse(
        sketch, depth_si, draft_si, draft_dir: str = 'outward',
        thin_si=None, thin_dir: str = 'inward') -> None:
    """Refuse an inverted or self-twisted drafted far profile."""
    if draft_si is None or depth_si is None:
        return
    far_delta = draft_offset_si(depth_si, draft_si, draft_dir)
    if abs(far_delta) <= 1e-18:
        return
    profile = cut_extrude_profile(sketch)
    if profile is None:
        return
    try:
        outer, inner = thin_profiles(profile, thin_si, thin_dir)
    except ValueError as exc:
        if thin_si is not None:
            raise
        raise ValueError(CUT_EXTRUDE_DRAFT_COLLAPSE) from exc
    for loop in (outer, inner):
        if loop is None:
            continue
        if _far_profile_collapses(loop, far_delta):
            raise ValueError(CUT_EXTRUDE_DRAFT_COLLAPSE)


def refuse_multi_loop_thin_draft(sketch, thin, draft) -> None:
    """Refuse thin/draft when the sketch holds more than one loop."""
    if thin is None and draft is None:
        return
    if len(cut_extrude_profiles(sketch)) > 1:
        raise ValueError(CUT_EXTRUDE_MULTI_LOOP)


def refuse_thin_draft_needs_closed(sketch, thin, draft) -> None:
    """Refuse thin/draft when the extracted profile is not closed.

    An open path with ``thin`` is a mid-plane strip and is allowed.
    Draft of an open-extracted profile (a line+arc slot the
    polyline reader sees as open) must not reach ThruSections as
    kind ``'open'``.
    """
    if thin is None and draft is None:
        return
    try:
        profile = cut_extrude_profile(sketch)
    except ValueError:
        raise
    if profile is None:
        raise ValueError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)
    if profile[0] == 'open' and draft is not None and thin is None:
        raise ValueError(CUT_EXTRUDE_THIN_DRAFT_NEEDS_CLOSED)


def _inward_offset_si(thin_si: float, thin_dir: str) -> float:
    if thin_dir == 'both':
        return float(thin_si) * 0.5
    if thin_dir == 'inward':
        return float(thin_si)
    return 0.0


def profile_half_width_si(sketch) -> float | None:
    """Inward offset at which a closed profile collapses, in metres.

    A circle or ellipse is its smallest radius. A polygon is half
    its minimum supporting width (the true inset: a rectangle's
    shorter half-side, an L/U arm's half-thickness) — not the
    distance from the vertex centroid to an infinite edge.
    """
    profile = cut_extrude_profile(sketch)
    if profile is None:
        return None
    kind = profile[0]
    if kind == 'circle':
        return float(profile[3])
    if kind == 'ellipse':
        return float(min(profile[3], profile[4]))
    if kind != 'polygon':
        return None
    return _polygon_half_width_si(profile[1])


def cut_extrude_profiles(sketch):
    """Every circle, ellipse, polyline, or open path in ``sketch``.

    Each entry is ``('circle', cx, cy, r)``, ``('ellipse', ...)``,
    ``('polygon', pts)``, or ``('open', pts)``. Coordinates are
    sketch UV in SI metres. Construction entities are skipped.
    Does not drop a loop: a multi-loop sketch returns every loop.
    """
    if sketch is None:
        return ()
    from kenforma.geometry.sweep_path import _construction_entity_ids

    skip = _construction_entity_ids(sketch)
    found = []
    for circle in (getattr(sketch, '_circles', None) or {}).values():
        if id(circle) in skip:
            continue
        found.append((
            'circle',
            float(circle.center.x),
            float(circle.center.y),
            float(circle.radius),
        ))
    for ellipse in (getattr(sketch, '_ellipses', None) or {}).values():
        if id(ellipse) in skip:
            continue
        found.append((
            'ellipse',
            float(ellipse.center.x),
            float(ellipse.center.y),
            float(ellipse.semi_major),
            float(ellipse.semi_minor),
            float(ellipse.angle_rad),
        ))
    for poly in (getattr(sketch, '_polylines', None) or {}).values():
        if id(poly) in skip:
            continue
        pts = [tuple(map(float, pt)) for pt in (
            getattr(poly, 'points_si', None) or ())]
        if len(pts) < 2:
            continue
        if getattr(poly, 'closed', True) and len(pts) >= 3:
            found.append(('polygon', tuple(pts)))
        else:
            found.append(('open', tuple(pts)))
    if found:
        return tuple(found)
    from kenforma.part.rib import _sketch_profile_uv

    pts = _sketch_profile_uv(sketch)
    if pts is None or len(pts) < 2:
        return ()
    if sketch_is_closed_rib_profile(sketch) and len(pts) >= 3:
        return (('polygon', tuple(pts)),)
    return (('open', tuple(pts)),)


def cut_extrude_profile(sketch):
    """The single profile from :func:`cut_extrude_profiles`, or ``None``.

    A multi-loop sketch is refused rather than dropping every loop
    after the first. Callers that need every loop use
    :func:`cut_extrude_profiles`.
    """
    profiles = cut_extrude_profiles(sketch)
    if len(profiles) > 1:
        raise ValueError(CUT_EXTRUDE_MULTI_LOOP)
    return profiles[0] if profiles else None


def _closed_ring(pts):
    if pts is None or len(pts) < 3:
        return None
    ring = [(float(p[0]), float(p[1])) for p in pts]
    if ring[0] == ring[-1] and len(ring) > 3:
        ring = ring[:-1]
    if len(ring) < 3:
        return None
    return ring


def _polygon_min_width_si(pts) -> float | None:
    """Narrowest local width of a simple polygon, metres.

    For each edge, the width is the nearest *inward* vertex
    distance along that edge's inward normal (signed, not the
    infinite-line caliper). That is the arm thickness of an L or
    U, and the shorter side of a rectangle — the true inset
    distance is half of this.
    """
    ring = _closed_ring(pts)
    if ring is None:
        return None
    if _signed_area(ring) < 0.0:
        ring = list(reversed(ring))
    width = float('inf')
    n = len(ring)
    for i, (ax, ay) in enumerate(ring):
        bx, by = ring[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length <= 1e-15:
            continue
        nx, ny = -dy / length, dx / length
        nearest = None
        for px, py in ring:
            dist = (px - ax) * nx + (py - ay) * ny
            if dist <= 1e-15:
                continue
            if nearest is None or dist < nearest:
                nearest = dist
        if nearest is not None and nearest < width:
            width = nearest
    if width == float('inf') or width <= 0.0:
        return None
    return width


def _polygon_half_width_si(pts) -> float | None:
    width = _polygon_min_width_si(pts)
    if width is None:
        return None
    return 0.5 * width


def offset_closed_polygon(pts, delta_si: float):
    """Offset a closed polygon. Positive ``delta_si`` grows a CCW ring."""
    ring = list(pts)
    if len(ring) < 3:
        raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
    if ring[0] == ring[-1] and len(ring) > 3:
        ring = ring[:-1]
    if _signed_area(ring) < 0.0:
        ring = list(reversed(ring))
    n = len(ring)
    shifted = []
    for i in range(n):
        ax, ay = ring[i]
        bx, by = ring[(i + 1) % n]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        if length <= 1e-15:
            raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
        # Right normal is outward for a CCW ring (interior on the left).
        nx, ny = dy / length, -dx / length
        shifted.append((
            ax + nx * delta_si, ay + ny * delta_si,
            bx + nx * delta_si, by + ny * delta_si,
        ))
    out = []
    for i in range(n):
        hit = _line_intersect(shifted[i - 1], shifted[i])
        if hit is None:
            raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
        out.append(hit)
    if _polygon_offset_invalid(ring, out, delta_si):
        raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
    return tuple(out)


def offset_open_strip(pts, thickness_si: float):
    """Closed UV loop of a mid-plane strip around an open path."""
    if pts is None or len(pts) < 2:
        raise ValueError(CUT_EXTRUDE_THIN_NONPOSITIVE)
    half = float(thickness_si) * 0.5
    left = offset_open_polyline(pts, half)
    right = offset_open_polyline(pts, -half)
    return tuple(left + list(reversed(right)))


def offset_open_polyline(pts, dist_si: float):
    """Offset an open polyline to the left (negative = right)."""
    pts = [tuple(map(float, p)) for p in pts]
    if len(pts) < 2:
        return pts
    if abs(float(dist_si)) <= 1e-18:
        return pts

    def _normal(a, b):
        dx, dy = b[0] - a[0], b[1] - a[1]
        length = math.hypot(dx, dy)
        if length <= 1e-15:
            return (0.0, 0.0)
        return (-dy / length, dx / length)

    out = []
    for i, p in enumerate(pts):
        if i == 0:
            nx, ny = _normal(pts[0], pts[1])
        elif i == len(pts) - 1:
            nx, ny = _normal(pts[-2], pts[-1])
        else:
            n0 = _normal(pts[i - 1], p)
            n1 = _normal(p, pts[i + 1])
            sx, sy = n0[0] + n1[0], n0[1] + n1[1]
            mag = math.hypot(sx, sy)
            if mag <= 1e-15:
                nx, ny = n1
            else:
                nx, ny = sx / mag, sy / mag
        out.append((p[0] + nx * dist_si, p[1] + ny * dist_si))
    return out


def thin_profiles(profile, thin_si, thin_dir: str = 'inward'):
    """``(outer, inner)`` 2D profiles after the thin offset.

    ``inner`` is ``None`` for an open strip (one loop). Each closed
    profile is ``('circle', cx, cy, r)`` or ``('polygon', pts)``.
    """
    if thin_si is None:
        return profile, None
    kind = profile[0]
    if kind == 'open':
        return ('polygon', offset_open_strip(profile[1], thin_si)), None
    inward = _inward_offset_si(float(thin_si), thin_dir)
    outward = float(thin_si) - inward
    outer = _offset_profile(profile, outward)
    inner = _offset_profile(profile, -inward) if inward > 0.0 else None
    return outer, inner


def draft_offset_si(depth_si, draft_si, draft_dir: str = 'outward') -> float:
    """In-plane offset of the far profile, metres.

    Positive grows the far end (outward). ``draft_dir='inward'`` or a
    negative angle shrinks it.
    """
    if draft_si is None or abs(float(draft_si)) < 1e-16:
        return 0.0
    delta = float(depth_si) * math.tan(abs(float(draft_si)))
    if float(draft_si) < 0.0:
        delta = -delta
    if draft_dir == 'inward':
        delta = -delta
    return delta


def _offset_profile(profile, delta_si: float):
    if profile is None or abs(float(delta_si)) <= 1e-18:
        return profile
    kind = profile[0]
    if kind == 'circle':
        _kind, cx, cy, radius = profile
        grown = float(radius) + float(delta_si)
        if grown <= 0.0:
            raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
        return ('circle', cx, cy, grown)
    if kind == 'ellipse':
        _kind, cx, cy, a, b, ang = profile
        a2 = float(a) + float(delta_si)
        b2 = float(b) + float(delta_si)
        if a2 <= 0.0 or b2 <= 0.0:
            raise ValueError(CUT_EXTRUDE_THIN_GE_HALF_WIDTH)
        return ('ellipse', cx, cy, a2, b2, ang)
    if kind == 'polygon':
        return ('polygon', offset_closed_polygon(profile[1], delta_si))
    return profile


def _signed_area(pts) -> float:
    acc = 0.0
    n = len(pts)
    for i, (x0, y0) in enumerate(pts):
        x1, y1 = pts[(i + 1) % n]
        acc += x0 * y1 - x1 * y0
    return 0.5 * acc


def _line_intersect(a, b):
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    dxa, dya = ax1 - ax0, ay1 - ay0
    dxb, dyb = bx1 - bx0, by1 - by0
    den = dxa * dyb - dya * dxb
    if abs(den) <= 1e-18:
        return None
    t = ((bx0 - ax0) * dyb - (by0 - ay0) * dxb) / den
    return (ax0 + t * dxa, ay0 + t * dya)


def _far_profile_collapses(profile, far_delta) -> bool:
    """True when the drafted far loop inverts, folds, or pinches shut."""
    try:
        far = _offset_profile(profile, far_delta)
    except ValueError:
        return True
    if profile[0] == 'polygon' and far[0] == 'polygon':
        return _polygon_offset_invalid(profile[1], far[1], far_delta)
    if profile[0] == 'circle':
        return float(far[3]) <= 0.0
    if profile[0] == 'ellipse':
        return float(far[3]) <= 0.0 or float(far[4]) <= 0.0
    return False


def _polygon_offset_invalid(original, offset, delta_si) -> bool:
    """True when a miter offset inverted, reversed an edge, or folded."""
    src = _closed_ring(original)
    dst = _closed_ring(offset)
    if src is None or dst is None:
        return True
    if _signed_area(src) < 0.0:
        src = list(reversed(src))
    outer_area = _signed_area(src)
    inner_area = _signed_area(dst)
    if abs(inner_area) <= 1e-18:
        return True
    if (outer_area > 0.0) != (inner_area > 0.0):
        return True
    if float(delta_si) < 0.0 and abs(inner_area) >= abs(outer_area) - 1e-18:
        return True
    if float(delta_si) > 0.0 and abs(inner_area) <= abs(outer_area) + 1e-18:
        return True
    if _offset_edges_reversed(src, dst):
        return True
    return _polyline_self_intersects(dst)


def _offset_edges_reversed(original, inner) -> bool:
    """True when an offset edge runs anti-parallel to its source."""
    src = _closed_ring(original)
    dst = _closed_ring(inner)
    if src is None or dst is None or len(src) != len(dst):
        return True
    n = len(src)
    for i in range(n):
        a, b = src[i], src[(i + 1) % n]
        c, d = dst[i], dst[(i + 1) % n]
        if ((b[0] - a[0]) * (d[0] - c[0])
                + (b[1] - a[1]) * (d[1] - c[1])) < 0.0:
            return True
    return False


def _segments_properly_intersect(p, q, r, s) -> bool:
    """True when open segments ``pq`` and ``rs`` cross."""
    def orient(ax, ay, bx, by, cx, cy):
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    d1 = orient(p[0], p[1], q[0], q[1], r[0], r[1])
    d2 = orient(p[0], p[1], q[0], q[1], s[0], s[1])
    d3 = orient(r[0], r[1], s[0], s[1], p[0], p[1])
    d4 = orient(r[0], r[1], s[0], s[1], q[0], q[1])
    return (d1 * d2 < 0.0) and (d3 * d4 < 0.0)


def _polyline_self_intersects(points) -> bool:
    """True when a closed polyline has a proper non-adjacent crossing."""
    pts = _closed_ring(points)
    if pts is None or len(pts) < 4:
        return False
    n = len(pts)
    for i in range(n):
        a, b = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            adjacent = (j == i + 1) or (i == 0 and j == n - 1)
            if adjacent:
                continue
            c, d = pts[j], pts[(j + 1) % n]
            if _segments_properly_intersect(a, b, c, d):
                return True
    return False
