"""Vent / grille — SolidWorks Fastening Feature parity (first slice).

``part.vent(sketch, boundary, ribs, spars, depth)`` cuts a framed
grille through a closed sketch. ``boundary`` is the frame width
inward from the **sketch profile** (not its AABB). ``ribs`` and
``spars`` are integer slat counts (rib slats divide sketch-X; spar
slats divide sketch-Y). Slat thickness equals the frame width.
Holes are clipped to the inset profile so a non-rectangular
outline is not cut outside. Authoring refusals are pure Python.
"""

from __future__ import annotations

import math

from kenforma.geometry.mounting_boss import (
    face_outline_si,
    face_uv_frame,
    sketch_profile_si,
    world_to_uv,
    _dot,
    _unit,
    _vec_add,
)

NO_SKETCH = (
    "Part.vent(sketch=...) needs a closed sketch profile."
)
OPEN_PROFILE = (
    "'{name}': vent needs a closed sketch profile."
)
NONPOSITIVE_BOUNDARY = (
    "Part.vent(boundary=...) needs a positive frame width."
)
NONPOSITIVE_DEPTH = (
    "Part.vent(depth=...) needs a positive depth."
)
COUNT_NOT_INT = (
    "Part.vent({arg}=...) needs a non-negative integer count "
    "(e.g. {arg}=2), not a length."
)
COUNT_NEGATIVE = (
    "Part.vent({arg}=...) needs a non-negative integer count."
)
BOUNDARY_TOO_WIDE = (
    "'{name}': vent boundary fills the sketch — the opening vanished."
)
COLLINEAR_VERTEX = (
    "'{name}': vent outline has a collinear or zero-length vertex, "
    "so the frame cannot be inset."
)
SLATS_FILL = (
    "'{name}': vent {arg} fill the opening; reduce the count or "
    "the boundary width."
)
OFF_FACE = (
    "'{name}': vent is off the face."
)
PARTLY_OFF = (
    "'{name}': vent is partly off the face."
)
NO_OCC = "pythonocc-core is required for Part.vent."
NO_BODY = (
    "'{name}': vent needs a solid to cut. Add a body before this feature."
)
NO_TOOL = (
    "'{name}': vent contributed no cut."
)
NO_OUTLINE = (
    "'{name}': vent cannot resolve a host-face outline."
)
EMPTY_CUT = (
    "'{name}': vent cut removed no material."
)
DEGENERATE = (
    "'{name}': vent opening is degenerate after clipping."
)

#: Slat thickness equals the frame width (first-slice default).
SLAT_THICKNESS_IS_BOUNDARY = True


class VentBuildError(RuntimeError):
    """A vent failed to build and must not be skipped."""


class CollinearVertex(ValueError):
    """The outline has a collinear or zero-length vertex, so it cannot be inset."""


def require_occ() -> None:
    """Refuse when pythonocc-core is not importable."""
    try:
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError as exc:
        raise VentBuildError(NO_OCC) from exc


def occ_available() -> bool:
    try:
        import OCC.Core.BRepPrimAPI  # noqa: F401
    except ImportError:
        return False
    return True


def check_count(value, *, arg: str) -> int:
    """Return a non-negative slat count, or raise."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(COUNT_NOT_INT.format(arg=arg))
    if value < 0:
        raise ValueError(COUNT_NEGATIVE.format(arg=arg))
    return value


def check_lengths(boundary_si, depth_si) -> None:
    if (boundary_si is None or not math.isfinite(boundary_si)
            or float(boundary_si) <= 0.0):
        raise ValueError(NONPOSITIVE_BOUNDARY)
    if (depth_si is None or not math.isfinite(depth_si)
            or float(depth_si) <= 0.0):
        raise ValueError(NONPOSITIVE_DEPTH)


def _non_construction(sketch, attr):
    from kenforma.sketch._spline_loop import construction_entity_ids

    skip = construction_entity_ids(sketch)
    return [
        item for item in (getattr(sketch, attr, None) or {}).values()
        if id(item) not in skip
    ]


def sketch_aabb_si(sketch):
    """Axis-aligned sketch bbox in SI metres, or ``None``."""
    profile = sketch_profile_si(sketch)
    if profile is None:
        return _legacy_aabb(sketch)
    if profile[0] == 'polygon':
        xs = [p[0] for p in profile[1]]
        ys = [p[1] for p in profile[1]]
        if len(xs) < 2:
            return None
        return min(xs), min(ys), max(xs), max(ys)
    if profile[0] == 'disc':
        cx, cy, radius = profile[1]
        return cx - radius, cy - radius, cx + radius, cy + radius
    return None


def _legacy_aabb(sketch):
    if sketch is None:
        return None
    xs, ys = [], []
    for poly in _non_construction(sketch, '_polylines'):
        for x, y in getattr(poly, 'points_si', ()) or ():
            xs.append(float(x))
            ys.append(float(y))
    for line in _non_construction(sketch, '_lines'):
        for end in (getattr(line, 'start', None), getattr(line, 'end', None)):
            if end is None:
                continue
            xs.append(float(end.x))
            ys.append(float(end.y))
    for circ in _non_construction(sketch, '_circles'):
        centre = getattr(circ, 'center', None)
        radius = float(getattr(circ, 'radius', 0.0) or 0.0)
        if centre is None or radius <= 0.0:
            continue
        xs.extend([float(centre.x) - radius, float(centre.x) + radius])
        ys.extend([float(centre.y) - radius, float(centre.y) + radius])
    if len(xs) < 2:
        return None
    return min(xs), min(ys), max(xs), max(ys)


def inset_aabb(box, boundary_si):
    """Inset ``(x0, y0, x1, y1)`` by ``boundary_si``, or ``None`` if empty."""
    if box is None:
        return None
    x0, y0, x1, y1 = (float(v) for v in box)
    b = float(boundary_si)
    ix0, iy0, ix1, iy1 = x0 + b, y0 + b, x1 - b, y1 - b
    if ix1 - ix0 <= 0.0 or iy1 - iy0 <= 0.0:
        return None
    return ix0, iy0, ix1, iy1


def _poly_area(points):
    n = len(points)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        acc += x0 * y1 - x1 * y0
    return 0.5 * acc


def _seg_intersect(a, b, c, d) -> bool:
    """True when open segments ``ab`` and ``cd`` properly cross."""
    def _cross(u, v):
        return u[0] * v[1] - u[1] * v[0]

    def _sub(p, q):
        return (p[0] - q[0], p[1] - q[1])

    r, s = _sub(b, a), _sub(d, c)
    den = _cross(r, s)
    if abs(den) <= 1e-18:
        return False
    t = _cross(_sub(c, a), s) / den
    u = _cross(_sub(c, a), r) / den
    return 1e-9 < t < 1.0 - 1e-9 and 1e-9 < u < 1.0 - 1e-9


def _seg_collinear_overlap(a, b, c, d) -> bool:
    """True when ``ab`` and ``cd`` lie on one line and overlap in length."""
    def _cross(u, v):
        return u[0] * v[1] - u[1] * v[0]

    def _sub(p, q):
        return (p[0] - q[0], p[1] - q[1])

    ab = _sub(b, a)
    if abs(_cross(ab, _sub(c, a))) > 1e-15:
        return False
    if abs(_cross(ab, _sub(d, a))) > 1e-15:
        return False
    ab2 = ab[0] * ab[0] + ab[1] * ab[1]
    if ab2 <= 1e-30:
        return False
    tc = _dot2(_sub(c, a), ab) / ab2
    td = _dot2(_sub(d, a), ab) / ab2
    overlap = min(1.0, max(tc, td)) - max(0.0, min(tc, td))
    return overlap > 1e-9


def _ring_self_intersects(points) -> bool:
    n = len(points)
    if n < 4:
        return False
    for i in range(n):
        a, b = points[i], points[(i + 1) % n]
        for j in range(i + 2, n):
            if i == 0 and j == n - 1:
                continue
            c, d = points[j], points[(j + 1) % n]
            if _seg_intersect(a, b, c, d):
                return True
            if _seg_collinear_overlap(a, b, c, d):
                return True
    return False


#: A valid inset vertex must stay at least this fraction of ``margin``
#: away from every source edge. Collapsed miters (chevron, pinched
#: neck) fall well below it; a true offset sits at ``margin``.
_FRAME_MIN_FRACTION = 0.98


def _dot2(a, b) -> float:
    return a[0] * b[0] + a[1] * b[1]


def _dist_to_segment(px, py, a, b) -> float:
    """Distance from ``(px, py)`` to the closed segment ``a→b``."""
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    if length2 <= 0.0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def _point_in_ring(x, y, ring) -> bool:
    """Even-odd inclusion; the boundary is inside."""
    n = len(ring)
    if n < 3:
        return False
    for i in range(n):
        if _dist_to_segment(x, y, ring[i], ring[(i + 1) % n]) <= 1e-12:
            return True
    inside = False
    for i in range(n):
        x0, y0 = ring[i]
        x1, y1 = ring[(i + 1) % n]
        if (y0 > y) == (y1 > y):
            continue
        if abs(y1 - y0) <= 1e-18:
            continue
        xing = x0 + (x1 - x0) * (y - y0) / (y1 - y0)
        if x <= xing + 1e-15:
            inside = not inside
    return inside


def _inset_keeps_frame(source, inset, margin) -> bool:
    """False when the miter reversed, left the outline, or thinned the frame.

    ``inset[i]`` is the offset of ``source[(i + 1) % n]``. A collapsed
    concave feature (arrowhead, pinched neck) can reverse an offset
    edge without a proper self-crossing; those rings must not clip
    holes or drive the OCC prism.
    """
    n = len(source)
    if len(inset) != n or n < 3:
        return False
    min_dist = _FRAME_MIN_FRACTION * float(margin)
    for k in range(n):
        sx0, sy0 = source[k]
        sx1, sy1 = source[(k + 1) % n]
        src = (sx1 - sx0, sy1 - sy0)
        ix0, iy0 = inset[(k - 1) % n]
        ix1, iy1 = inset[k]
        ins = (ix1 - ix0, iy1 - iy0)
        if math.hypot(*src) <= 1e-18 or math.hypot(*ins) <= 1e-18:
            return False
        if _dot2(src, ins) <= 0.0:
            return False
    samples = list(inset)
    for k in range(n):
        a, b = inset[k], inset[(k + 1) % n]
        samples.append(((a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5))
    for pt in samples:
        if not _point_in_ring(pt[0], pt[1], source):
            return False
        for k in range(n):
            if _dist_to_segment(
                    pt[0], pt[1], source[k], source[(k + 1) % n]) < min_dist:
                return False
    return True


def _inset_polygon(points, margin):
    """Inset a simple ring by ``margin``, or ``None`` if empty.

    Offsets each edge inward and intersects neighbours. Works for
    convex and concave simple polygons (the L-frame is the
    concave case). A margin that pinches the waist, reverses an
    offset edge, or leaves a vertex outside the outline / closer
    than 0.98·margin to a source edge returns ``None``.
    """
    if points is None or len(points) < 3 or margin < 0.0:
        return None
    n = len(points)
    area = _poly_area(points)
    if abs(area) <= 1e-18:
        return None
    ccw = area > 0.0
    inset = []
    for i in range(n):
        x0, y0 = points[i]
        x1, y1 = points[(i + 1) % n]
        x2, y2 = points[(i + 2) % n]
        e1 = (x1 - x0, y1 - y0)
        e2 = (x2 - x1, y2 - y1)
        l1 = math.hypot(*e1)
        l2 = math.hypot(*e2)
        if l1 <= 1e-18 or l2 <= 1e-18:
            raise CollinearVertex()
        n1 = (-e1[1] / l1, e1[0] / l1) if ccw else (e1[1] / l1, -e1[0] / l1)
        n2 = (-e2[1] / l2, e2[0] / l2) if ccw else (e2[1] / l2, -e2[0] / l2)
        ox1, oy1 = x0 + n1[0] * margin, y0 + n1[1] * margin
        ox2, oy2 = x1 + n2[0] * margin, y1 + n2[1] * margin
        dx1, dy1 = e1
        dx2, dy2 = e2
        den = dx1 * dy2 - dy1 * dx2
        if abs(den) <= 1e-18:
            raise CollinearVertex()
        t = ((ox2 - ox1) * dy2 - (oy2 - oy1) * dx2) / den
        inset.append((ox1 + t * dx1, oy1 + t * dy1))
    if _poly_area(inset) * area <= 0.0:
        return None
    if abs(_poly_area(inset)) <= 1e-18:
        return None
    if _ring_self_intersects(inset):
        return None
    if not _inset_keeps_frame(points, inset, margin):
        return None
    return inset


def inset_profile(profile, boundary_si):
    """Inset a :func:`sketch_profile_si` result, or ``None`` if empty."""
    if profile is None:
        return None
    b = float(boundary_si)
    if profile[0] == 'disc':
        cx, cy, radius = profile[1]
        if radius - b <= 0.0:
            return None
        return 'disc', (cx, cy, radius - b)
    if profile[0] == 'polygon':
        inset = _inset_polygon(profile[1], b)
        if inset is None:
            return None
        return 'polygon', inset
    return None


def slat_layout(span, count, thickness):
    """``(gap, starts)`` for ``count`` slats of ``thickness`` in ``span``.

    ``starts`` are the low-side coordinates of each slat, measured from
    the opening's low edge. The ``count + 1`` gaps of width ``gap``
    sit around the slats.
    """
    span = float(span)
    thickness = float(thickness)
    used = int(count) * thickness
    if used >= span:
        return None
    gap = (span - used) / (int(count) + 1)
    if gap <= 0.0:
        return None
    starts = []
    cursor = gap
    for _ in range(int(count)):
        starts.append(cursor)
        cursor += thickness + gap
    return gap, starts


def hole_rects(inner, ribs, spars, thickness):
    """List of ``(x0, y0, x1, y1)`` hole rectangles in the inner opening."""
    if inner is None:
        return None
    ix0, iy0, ix1, iy1 = (float(v) for v in inner)
    width = ix1 - ix0
    height = iy1 - iy0
    x_layout = slat_layout(width, ribs, thickness)
    y_layout = slat_layout(height, spars, thickness)
    if x_layout is None or y_layout is None:
        return None
    gap_x, _x_starts = x_layout
    gap_y, _y_starts = y_layout
    holes = []
    y = iy0
    for _row in range(spars + 1):
        x = ix0
        for _col in range(ribs + 1):
            holes.append((x, y, x + gap_x, y + gap_y))
            x += gap_x + thickness
        y += gap_y + thickness
    return holes


def _clip_inside_edge(subject, x0, y0, x1, y1):
    """Sutherland–Hodgman against one clip edge (inside is left)."""
    if not subject:
        return []
    out = []
    dx, dy = x1 - x0, y1 - y0

    def _inside(pt):
        return (dx * (pt[1] - y0) - dy * (pt[0] - x0)) >= -1e-15

    def _intersect(a, b):
        ax, ay = a
        bx, by = b
        sx, sy = bx - ax, by - ay
        den = sx * dy - sy * dx
        if abs(den) <= 1e-18:
            return b
        t = ((x0 - ax) * dy - (y0 - ay) * dx) / den
        return (ax + t * sx, ay + t * sy)

    prev = subject[-1]
    prev_in = _inside(prev)
    for cur in subject:
        cur_in = _inside(cur)
        if cur_in:
            if not prev_in:
                out.append(_intersect(prev, cur))
            out.append(cur)
        elif prev_in:
            out.append(_intersect(prev, cur))
        prev, prev_in = cur, cur_in
    return out


#: Drop vertices closer than this (metres) after a clip. A hole
#: edge that passes through a 64-gon vertex otherwise emits a
#: zero-length MakeEdge.
_CLIP_DEDUP_SI = 1e-12


def _dedup_ring(points, tol=_CLIP_DEDUP_SI):
    """Drop near-coincident neighbours, including the close vertex."""
    if not points:
        return []
    out = [points[0]]
    for pt in points[1:]:
        prev = out[-1]
        if math.hypot(pt[0] - prev[0], pt[1] - prev[1]) > tol:
            out.append(pt)
    if (len(out) >= 2
            and math.hypot(out[0][0] - out[-1][0],
                           out[0][1] - out[-1][1]) <= tol):
        out.pop()
    return out


def clip_rect_to_polygon(rect, ring):
    """True intersection of hole ``rect`` with ``ring``.

    The clip window is the convex rectangle; the subject is the
    (possibly concave) inset profile. Sutherland–Hodgman is valid
    because the clip is convex, so a partial hole is the real
    clipped shape, not a corner triangle.
    """
    x0, y0, x1, y1 = (float(v) for v in rect)
    if ring is None or len(ring) < 3:
        return []
    subject = list(ring)
    if _poly_area(subject) < 0.0:
        subject = list(reversed(subject))
    for a, b in (
        ((x0, y0), (x1, y0)),
        ((x1, y0), (x1, y1)),
        ((x1, y1), (x0, y1)),
        ((x0, y1), (x0, y0)),
    ):
        subject = _clip_inside_edge(subject, a[0], a[1], b[0], b[1])
        if not subject:
            return []
    subject = _dedup_ring(subject)
    if len(subject) < 3 or abs(_poly_area(subject)) <= 1e-18:
        return []
    return subject


def clip_rect_to_profile(rect, profile):
    """Clip a hole rectangle to an inset profile."""
    if profile is None:
        return []
    if profile[0] == 'polygon':
        return clip_rect_to_polygon(rect, profile[1])
    if profile[0] == 'disc':
        cx, cy, radius = profile[1]
        n = 64
        ring = [
            (cx + radius * math.cos(2.0 * math.pi * i / n),
             cy + radius * math.sin(2.0 * math.pi * i / n))
            for i in range(n)
        ]
        return clip_rect_to_polygon(rect, ring)
    return []


def hole_polys(inner, ribs, spars, thickness, profile):
    """Hole polygons clipped to ``profile``, or ``None`` if the grid fails."""
    rects = hole_rects(inner, ribs, spars, thickness)
    if rects is None:
        return None
    polys = []
    for rect in rects:
        clipped = clip_rect_to_profile(rect, profile)
        if clipped:
            polys.append(clipped)
    return polys


def hole_volume_si(inner, ribs, spars, thickness, depth_si,
                   profile=None) -> float:
    """Cut volume in m³ for a grille, clipped to ``profile`` when given."""
    d = float(depth_si)
    if profile is not None:
        polys = hole_polys(inner, ribs, spars, thickness, profile)
        if not polys:
            return 0.0
        return sum(abs(_poly_area(p)) * d for p in polys)
    holes = hole_rects(inner, ribs, spars, thickness)
    if not holes:
        return 0.0
    total = 0.0
    for x0, y0, x1, y1 in holes:
        total += (x1 - x0) * (y1 - y0) * d
    return total


def check_grille(name, inner, ribs, spars, thickness, profile=None) -> list:
    """Return hole polygons (or rects), or raise an authoring refusal."""
    if inner is None:
        raise ValueError(BOUNDARY_TOO_WIDE.format(name=name))
    ix0, iy0, ix1, iy1 = inner
    width = ix1 - ix0
    height = iy1 - iy0
    if slat_layout(width, ribs, thickness) is None:
        raise ValueError(SLATS_FILL.format(name=name, arg='ribs'))
    if slat_layout(height, spars, thickness) is None:
        raise ValueError(SLATS_FILL.format(name=name, arg='spars'))
    if profile is None:
        holes = hole_rects(inner, ribs, spars, thickness)
        if not holes:
            raise ValueError(BOUNDARY_TOO_WIDE.format(name=name))
        return holes
    polys = hole_polys(inner, ribs, spars, thickness, profile)
    if not polys:
        raise ValueError(DEGENERATE.format(name=name))
    return polys


def _sketch_plane(part, sketch):
    for feat in getattr(part, '_features', ()) or ():
        if getattr(feat, 'kind', None) != 'sketch':
            continue
        params = getattr(feat, 'params', None) or {}
        if params.get('sketch') is sketch:
            return params.get('plane_obj')
    return getattr(sketch, 'plane', None)


def _coplanar(sketch_frame, face_frame) -> bool:
    n = _unit(sketch_frame.normal)
    fn = _unit(getattr(face_frame, 'normal', None))
    if n is None or fn is None:
        return False
    if abs(_dot(n, fn)) < math.cos(math.radians(5.0)):
        return False
    delta = _vec_add(face_frame.point, sketch_frame.origin, scale=-1.0)
    return abs(_dot(delta, n)) <= 1e-9


def _profile_in_uv(profile, src_frame, dst_frame):
    """Re-express ``profile`` from ``src_frame`` UV into ``dst_frame`` UV."""
    if profile is None or src_frame is None or dst_frame is None:
        return profile
    origin, ax_x, ax_y, _n = src_frame

    def _map_pt(x, y):
        world = _vec_add(origin, _vec_add(_vec_scale_xy(ax_x, x),
                                          _vec_scale_xy(ax_y, y)))
        return world_to_uv(dst_frame, world)

    if profile[0] == 'polygon':
        return 'polygon', [_map_pt(x, y) for x, y in profile[1]]
    if profile[0] == 'disc':
        cx, cy, radius = profile[1]
        return 'disc', (*_map_pt(cx, cy), radius)
    return profile


def _vec_scale_xy(a, scale):
    return (float(a[0]) * scale, float(a[1]) * scale, float(a[2]) * scale)


def host_profiles_in_sketch_uv(part, sketch_frame):
    """Active planar faces coplanar with ``sketch_frame``, in that UV.

    Each host uses **that face's** outline (side faces and later
    cuts included), not the creating sketch of the minting feature.
    """
    from kenforma.geometry.face_frame import named_face_frame

    hosts = []
    unresolved = False
    if sketch_frame is None:
        return hosts, unresolved
    for face in part.named_faces():
        ident = face.identifier
        face_frame = named_face_frame(part, ident)
        if face_frame is None or not face_frame.is_plane:
            continue
        if not _coplanar(sketch_frame, face_frame):
            continue
        uv = face_uv_frame(part, ident)
        profile = face_outline_si(part, ident)
        if profile is None or uv is None:
            unresolved = True
            continue
        hosts.append(_profile_in_uv(profile, uv, sketch_frame))
    return hosts, unresolved


def check_vent_on_face(name, part, sketch, plane) -> None:
    """Refuse a vent whose profile is fully or partly off a host face.

    Host containment uses each face's own outline. An unresolvable
    host outline is a refusal.
    """
    from kenforma.geometry._propagation import (
        _disc_in_polygon, _point_on_or_in_ring, _polygon_in_polygon,
    )
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    profile = sketch_profile_si(sketch)
    if profile is None:
        raise ValueError(OPEN_PROFILE.format(name=name))
    frame = sketch_plane_frame(plane)
    hosts, unresolved = host_profiles_in_sketch_uv(part, frame)
    if not hosts:
        if unresolved:
            raise ValueError(NO_OUTLINE.format(name=name))
        raise ValueError(OFF_FACE.format(name=name))

    def _inside_host(child, host) -> bool:
        if host[0] == 'disc':
            hx, hy, hr = host[1]
            if child[0] == 'disc':
                cx, cy, cr = child[1]
                return math.hypot(cx - hx, cy - hy) + cr <= hr + 1e-9
            if child[0] == 'polygon':
                return all(
                    math.hypot(x - hx, y - hy) <= hr + 1e-9
                    for x, y in child[1]
                )
            return False
        if host[0] != 'polygon':
            return False
        ring = host[1]
        if child[0] == 'polygon':
            return _polygon_in_polygon(child[1], ring)
        if child[0] == 'disc':
            return _disc_in_polygon(child[1], ring)
        return False

    def _touches_host(child, host) -> bool:
        if host[0] == 'polygon' and child[0] == 'polygon':
            return any(_point_on_or_in_ring(x, y, host[1]) for x, y in child[1])
        if host[0] == 'disc' and child[0] == 'polygon':
            hx, hy, hr = host[1]
            return any(math.hypot(x - hx, y - hy) <= hr + 1e-9
                       for x, y in child[1])
        if host[0] == 'polygon' and child[0] == 'disc':
            cx, cy, _cr = child[1]
            return _point_on_or_in_ring(cx, cy, host[1])
        if host[0] == 'disc' and child[0] == 'disc':
            hx, hy, hr = host[1]
            cx, cy, cr = child[1]
            return math.hypot(cx - hx, cy - hy) <= hr + cr + 1e-9
        return False

    if any(_inside_host(profile, host) for host in hosts):
        return
    if any(_touches_host(profile, host) for host in hosts):
        raise ValueError(PARTLY_OFF.format(name=name))
    raise ValueError(OFF_FACE.format(name=name))


def _shape_ok(shape) -> bool:
    if shape is None:
        return False
    try:
        if shape.IsNull():
            return False
    except Exception:
        return False
    return True


def _lift(plane, x, y):
    o, ax, ay = plane.origin, plane.ax_x, plane.ax_y
    return (
        o[0] + float(x) * ax[0] + float(y) * ay[0],
        o[1] + float(x) * ax[1] + float(y) * ay[1],
        o[2] + float(x) * ax[2] + float(y) * ay[2],
    )


def _make_poly_prism(plane, points, depth_si, normal):
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge, BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
    )
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec

    pts = [gp_Pnt(*(c * 1000.0 for c in _lift(plane, x, y)))
           for x, y in points]
    n = len(pts)
    maker = BRepBuilderAPI_MakeWire()
    for i in range(n):
        maker.Add(BRepBuilderAPI_MakeEdge(pts[i], pts[(i + 1) % n]).Edge())
    if not maker.IsDone():
        raise RuntimeError('vent profile wire failed')
    wire = maker.Wire()
    face = BRepBuilderAPI_MakeFace(wire, True).Face()
    travel = tuple(-float(depth_si) * 1000.0 * float(n) for n in normal)
    return BRepPrimAPI_MakePrism(face, gp_Vec(*travel)).Shape()


def _make_profile_prism(evaluator, plane, profile, depth_si, normal):
    """Prism of the (inset) sketch profile, used as an OCC clip."""
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Vec

    travel = tuple(-float(depth_si) * 1000.0 * float(n) for n in normal)
    if profile[0] == 'polygon':
        return _make_poly_prism(plane, profile[1], depth_si, normal)
    if profile[0] == 'disc':
        cx, cy, radius = profile[1]
        center_mm = tuple(c * 1000.0 for c in _lift(plane, cx, cy))
        wire = evaluator._circular_wire(center_mm, normal, radius * 1000.0)
        face = evaluator._checked_profile_face(
            wire, 'vent', 'vent', 'profile')
        return BRepPrimAPI_MakePrism(face, gp_Vec(*travel)).Shape()
    return None


def _common_shapes(evaluator, a, b):
    if not _shape_ok(a) or not _shape_ok(b):
        return None
    common = getattr(evaluator, '_common', None)
    if common is not None:
        return common(a, b)
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    op = BRepAlgoAPI_Common(a, b)
    op.Build()
    if not op.IsDone():
        return None
    return op.Shape()


def build_vent_solid(evaluator, node, params, current_solid):
    """OCC solid for ``kind='vent'``, in millimetres, or raise.

    Returns the accumulator after the grille cut. Holes are
    clipped to the inset sketch profile so a non-rectangular
    outline is not cut outside.
    """
    require_occ()
    name = getattr(node, 'name', 'vent')
    if current_solid is None:
        raise VentBuildError(NO_BODY.format(name=name))
    sk, plane_obj = evaluator._resolve_sketch(params)
    if sk is None:
        raise VentBuildError(OPEN_PROFILE.format(name=name))
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    plane = sketch_plane_frame(plane_obj)
    if plane is None:
        raise VentBuildError(OPEN_PROFILE.format(name=name))
    boundary_si = params.get('boundary_si')
    depth_si = params.get('depth_si')
    ribs = check_count(params.get('ribs', 0), arg='ribs')
    spars = check_count(params.get('spars', 0), arg='spars')
    try:
        check_lengths(boundary_si, depth_si)
    except ValueError as exc:
        raise VentBuildError(str(exc)) from exc
    profile = sketch_profile_si(sk)
    try:
        inset = inset_profile(profile, boundary_si)
    except CollinearVertex:
        raise VentBuildError(COLLINEAR_VERTEX.format(name=name)) from None
    if inset is None:
        raise VentBuildError(BOUNDARY_TOO_WIDE.format(name=name))
    box = sketch_aabb_si(sk)
    inner = inset_aabb(box, boundary_si)
    try:
        holes = check_grille(
            name, inner, ribs, spars, float(boundary_si), profile=inset)
    except ValueError as exc:
        raise VentBuildError(str(exc)) from exc
    tool = None
    normal = plane.normal
    try:
        clip = _make_profile_prism(
            evaluator, plane, inset, depth_si, normal)
    except Exception as exc:
        raise VentBuildError(
            f"'{name}': vent clip prism failed: "
            f"{type(exc).__name__}: {exc}."
        ) from exc
    if not _shape_ok(clip):
        raise VentBuildError(NO_TOOL.format(name=name))
    for hole in holes:
        try:
            if (isinstance(hole, (tuple, list)) and len(hole) == 4
                    and not isinstance(hole[0], (tuple, list))):
                x0, y0, x1, y1 = hole
                prism = _make_poly_prism(
                    plane, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)],
                    depth_si, normal)
            else:
                prism = _make_poly_prism(plane, hole, depth_si, normal)
        except Exception as exc:
            raise VentBuildError(
                f"'{name}': vent opening failed: "
                f"{type(exc).__name__}: {exc}."
            ) from exc
        if clip is not None:
            try:
                clipped = _common_shapes(evaluator, prism, clip)
            except Exception as exc:
                raise VentBuildError(
                    f"'{name}': vent clip failed: "
                    f"{type(exc).__name__}: {exc}."
                ) from exc
            if not _shape_ok(clipped):
                raise VentBuildError(NO_TOOL.format(name=name))
            prism = clipped
        if not _shape_ok(prism):
            raise VentBuildError(NO_TOOL.format(name=name))
        tool = prism if tool is None else evaluator._fuse(tool, prism)
    if not _shape_ok(tool):
        raise VentBuildError(NO_TOOL.format(name=name))
    evaluator._cache_seed_shape(name, tool, additive=False, node=node)
    cut = evaluator._cut(current_solid, tool)
    try:
        vol_before = evaluator._solid_volume(current_solid)
        vol_after = evaluator._solid_volume(cut)
    except Exception:
        vol_before = vol_after = None
    if (vol_before is not None and vol_after is not None
            and vol_before - vol_after <= 1e-6):
        raise VentBuildError(EMPTY_CUT.format(name=name))
    from kenforma.geometry.mounting_boss import _brep_valid, _n_solids

    if not _brep_valid(cut) or not _shape_ok(cut):
        raise VentBuildError(NO_TOOL.format(name=name))
    if _n_solids(cut) != 1:
        raise VentBuildError(NO_TOOL.format(name=name))
    evaluator._warn_if_cut_removed_nothing(node, current_solid, cut)
    return cut
