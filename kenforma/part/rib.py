"""Authoring helpers for :meth:`Part.rib`.

Pure Python — no OCC. The evaluator builds the solid from the
params this module normalises.
"""

from __future__ import annotations

RIB_SIDES = ('one', 'both', 'midplane')
RIB_DIRECTIONS = ('parallel', 'normal')

_SIDE_ALIASES = {
    'one': 'one',
    'one_side': 'one',
    'first': 'one',
    'first_side': 'one',
    'both': 'both',
    'both_sides': 'both',
    'two': 'both',
    'two_side': 'both',
    'two_sides': 'both',
    'midplane': 'midplane',
    'mid_plane': 'midplane',
    'mid': 'midplane',
    'symmetric': 'midplane',
    'centre': 'midplane',
    'center': 'midplane',
}

_DIRECTION_ALIASES = {
    'parallel': 'parallel',
    'parallel_to_sketch': 'parallel',
    'in_plane': 'parallel',
    'normal': 'normal',
    'normal_to_sketch': 'normal',
    'perpendicular': 'normal',
}

#: Project minimum length (1e-3 mm). Thinner than this is a degenerate
#: strip the B-rep cannot thicken.
MIN_THICKNESS_MM = 1e-3
MIN_THICKNESS_SI = MIN_THICKNESS_MM * 1e-3

CLOSED_PROFILE = (
    'Part.rib needs an open sketch profile (a line, an open chain of '
    'lines, or an open arc). A closed loop is a section — use '
    'Part.extrude.'
)

TOO_THIN = (
    'Part.rib(thickness=...) must be at least '
    f'{MIN_THICKNESS_MM:g} mm.'
)

BAD_SIDE = (
    "Part.rib(thickness_side=...) must be 'one', 'both', or "
    "'midplane', got {value!r}."
)

BAD_DIRECTION = (
    "Part.rib(direction=...) must be 'parallel' or 'normal', got "
    "{value!r}."
)

NONPOSITIVE_THICKNESS = (
    'Part.rib(thickness=...) must be a positive length.'
)

NO_REACH = (
    "'{name}': rib profile does not reach a face of the existing "
    "body. The open sketch must extend to a bounding face, or the "
    "extrusion direction must hit the solid. This refuses rather "
    "than leaving the solid unchanged."
)

NO_BODY = (
    "'{name}': rib needs an existing solid to extend to. Add a pad "
    "or imported body before the rib."
)

NO_SKETCH = (
    "'{name}': rib sketch {sketch!r} was not found."
)

NO_STRIP = (
    "'{name}': rib thickness prism failed to build."
)

NO_TOOL = (
    "'{name}': rib tool failed to build."
)


def normalize_thickness_side(value) -> str:
    """``'one'``, ``'both'``, or ``'midplane'``."""
    key = str(value or 'midplane').strip().lower()
    side = _SIDE_ALIASES.get(key)
    if side is None:
        raise ValueError(BAD_SIDE.format(value=value))
    return side


def normalize_direction(value) -> str:
    """``'parallel'`` or ``'normal'`` (to the sketch plane)."""
    key = str(value or 'parallel').strip().lower()
    direction = _DIRECTION_ALIASES.get(key)
    if direction is None:
        raise ValueError(BAD_DIRECTION.format(value=value))
    return direction


def thickness_offsets_mm(thickness_mm: float, side: str, flip: bool
                         ) -> tuple[float, float]:
    """``(t_neg, t_pos)`` along the thickness axis, millimetres.

    ``one`` puts the whole thickness on the + side (or the − side
    when ``flip``). ``midplane`` splits the given thickness equally.
    ``both`` puts the given thickness on each side (total 2T).
    ``flip`` is the thickness-side offset only — it does not choose
    the fill direction.
    """
    t = float(thickness_mm)
    if side == 'one':
        if flip:
            return (t, 0.0)
        return (0.0, t)
    if side == 'both':
        return (t, t)
    return (t * 0.5, t * 0.5)


def choose_fill_direction(axis, hit_pos, hit_neg, fill_flip: bool = False,
                          reach: float = 1e-3):
    """``(chosen_axis, ambiguous)`` — the kernel fill-side rule.

    A ray along ``±axis`` from the profile midpoint chooses the
    closer hit. When both rays hit at the same distance, or neither
    hits, the choice is ambiguous and ``fill_flip`` is the tie-break.
    ``flip`` (thickness side) is not an input.
    """
    ax = tuple(float(c) for c in axis)
    neg = tuple(-c for c in ax)
    if hit_pos is not None and hit_neg is None:
        return ax, False
    if hit_neg is not None and hit_pos is None:
        return neg, False
    if hit_pos is not None and hit_neg is not None:
        if hit_neg < hit_pos - reach:
            return neg, False
        if hit_pos < hit_neg - reach:
            return ax, False
    chosen = ax
    if fill_flip:
        chosen = neg
    return chosen, True


def ray_aabb_hit_uv(origin, direction, boxes, eps: float = 5e-5):
    """Nearest forward hit of a UV ray against axis-aligned boxes, or None."""
    if not boxes:
        return None
    ox, oy = float(origin[0]), float(origin[1])
    dx, dy = float(direction[0]), float(direction[1])
    mag = (dx * dx + dy * dy) ** 0.5
    if mag <= 1e-15:
        return None
    dx, dy = dx / mag, dy / mag
    best = None
    for box in boxes:
        (xmin, ymin), (xmax, ymax) = box
        if xmin > xmax:
            xmin, xmax = xmax, xmin
        if ymin > ymax:
            ymin, ymax = ymax, ymin
        tmin, tmax = -1.0e30, 1.0e30
        miss = False
        for origin_c, dir_c, lo, hi in (
                (ox, dx, xmin, xmax), (oy, dy, ymin, ymax)):
            if abs(dir_c) <= 1e-18:
                if origin_c < lo or origin_c > hi:
                    miss = True
                    break
                continue
            t1 = (lo - origin_c) / dir_c
            t2 = (hi - origin_c) / dir_c
            if t1 > t2:
                t1, t2 = t2, t1
            tmin = max(tmin, t1)
            tmax = min(tmax, t2)
        if miss or tmin > tmax or tmax < eps:
            continue
        hit = tmin if tmin >= eps else tmax
        if hit >= eps and (best is None or hit < best):
            best = hit
    return best


def _sketch_profile_uv(sk):
    """Closed or open profile vertices in sketch UV, or ``None``."""
    if sk is None:
        return None
    from kenforma.geometry.sweep_path import _construction_entity_ids
    skip = _construction_entity_ids(sk)
    for poly in (getattr(sk, '_polylines', None) or {}).values():
        if id(poly) in skip:
            continue
        pts = [tuple(pt) for pt in (getattr(poly, 'points_si', None) or ())]
        if len(pts) >= 2:
            return pts
    lines = [
        ln for ln in (getattr(sk, '_lines', None) or {}).values()
        if id(ln) not in skip
    ]
    if not lines:
        return None
    segs = [
        ((float(ln.start.x), float(ln.start.y)),
         (float(ln.end.x), float(ln.end.y)))
        for ln in lines
    ]
    return _chain_open_segments(segs)


def _chain_open_segments(segments):
    """Chain line segments by matching endpoints, not dict order."""
    if not segments:
        return None

    def _close(a, b):
        return abs(a[0] - b[0]) <= 1e-12 and abs(a[1] - b[1]) <= 1e-12

    unused = list(segments)
    start, end = unused.pop(0)
    pts = [start, end]
    changed = True
    while changed and unused:
        changed = False
        for i, (a, b) in enumerate(unused):
            if _close(pts[-1], a):
                pts.append(b)
                unused.pop(i)
                changed = True
                break
            if _close(pts[-1], b):
                pts.append(a)
                unused.pop(i)
                changed = True
                break
            if _close(pts[0], b):
                pts.insert(0, a)
                unused.pop(i)
                changed = True
                break
            if _close(pts[0], a):
                pts.insert(0, b)
                unused.pop(i)
                changed = True
                break
    return pts if len(pts) >= 2 else None


#: The viewport can box only a prior ``extrude``. Every other
#: active solid-producing kind (box, cylinder, an earlier rib,
#: cut, revolve, loft, fillet, import, …) blocks the preview.
RIB_VIEWPORT_ALLOWED_SOLID_KINDS = frozenset({'extrude'})

VIEWPORT_PREVIEW_UNAVAILABLE = (
    'Rib built; viewport preview unavailable for this body'
)


def fill_ray_origin_uv(pts):
    """Kernel fill-ray origin: mean of every profile point.

    Matches ``_centroid`` in the OCC builder. The midpoint of the
    two endpoints disagrees for any profile of three or more points.
    """
    n = float(len(pts))
    return (
        sum(float(p[0]) for p in pts) / n,
        sum(float(p[1]) for p in pts) / n,
    )


def rib_viewport_preview_blocked(part, rib_node) -> bool:
    """True unless every earlier active solid is an ``extrude``.

    Allow-list: draw only when each earlier active solid-producing
    node is ``extrude``. Box, cylinder, an earlier rib, cut, fillet,
    and every other solid kind block, with
    :data:`VIEWPORT_PREVIEW_UNAVAILABLE`. ``direction='normal'``
    also blocks: the viewport prism is +normal only and unclipped.
    Sketches and planes do not count. Suppressed and rolled-back
    nodes are skipped (``active_feature_nodes``).
    """
    from kenforma.part.active import _NON_SOLID_KINDS, active_feature_nodes

    params = getattr(rib_node, 'params', None) or {}
    if str(params.get('direction') or 'parallel') == 'normal':
        return True
    rib_name = getattr(rib_node, 'name', None)
    try:
        active_ids = {id(node) for node in active_feature_nodes(part)}
    except Exception:
        active_ids = None
    for node in (getattr(part, 'features', ()) or ()):
        if getattr(node, 'name', None) == rib_name:
            break
        if active_ids is not None and id(node) not in active_ids:
            continue
        kind = getattr(node, 'kind', '')
        if kind in _NON_SOLID_KINDS:
            continue
        if kind not in RIB_VIEWPORT_ALLOWED_SOLID_KINDS:
            return True
    return False


def body_boxes_uv_for_rib(part, rib_node, frame):
    """UV AABBs of prior extrudes, in the rib sketch frame.

    Box approximation limit: each box is the sketch-plane projection
    of an earlier ``extrude`` only, without depth or later edits.
    A ray can hit a box where the B-rep has a hole or nothing. Callers
    that see any active solid other than ``extrude`` before the rib
    must leave the rib undrawn (:func:`rib_viewport_preview_blocked`)
    rather than guess. Box, cylinder, and an earlier rib are not
    extrudes. Suppressed and rolled-back extrudes are omitted
    (``active_feature_nodes``).
    """
    if part is None or frame is None:
        return []
    from kenforma.geometry.sketch_frame import sketch_frame_for_node
    from kenforma.part.active import active_feature_nodes
    from kenforma.part.feature_names import lookup_sketch

    ox, oy, oz = (float(c) for c in frame.origin)
    xx, xy, xz = (float(c) for c in frame.ax_x)
    yx, yy, yz = (float(c) for c in frame.ax_y)
    boxes = []
    rib_name = getattr(rib_node, 'name', None)
    try:
        active_ids = {id(node) for node in active_feature_nodes(part)}
    except Exception:
        active_ids = None
    for node in (getattr(part, 'features', ()) or ()):
        if getattr(node, 'name', None) == rib_name:
            break
        if active_ids is not None and id(node) not in active_ids:
            continue
        if getattr(node, 'kind', '') != 'extrude':
            continue
        sketch_node = lookup_sketch(part, (node.params or {}).get('sketch'))
        if sketch_node is None:
            continue
        src = sketch_frame_for_node(sketch_node)
        if src is None:
            continue
        uv_pts = _sketch_profile_uv((sketch_node.params or {}).get('sketch'))
        if not uv_pts:
            continue
        d1 = float((node.params or {}).get('depth_1_si')
                   or (node.params or {}).get('depth_si')
                   or 0.0)
        d2 = float((node.params or {}).get('depth_2_si') or 0.0)
        so = src.origin
        sx, sy, sn = src.ax_x, src.ax_y, src.normal
        projected = []
        for u, v in uv_pts:
            for w in (-d2, d1):
                wx = so[0] + u * sx[0] + v * sy[0] + w * sn[0]
                wy = so[1] + u * sx[1] + v * sy[1] + w * sn[1]
                wz = so[2] + u * sx[2] + v * sy[2] + w * sn[2]
                pu = (wx - ox) * xx + (wy - oy) * xy + (wz - oz) * xz
                pv = (wx - ox) * yx + (wy - oy) * yy + (wz - oz) * yz
                projected.append((pu, pv))
        if projected:
            xs = [p[0] for p in projected]
            ys = [p[1] for p in projected]
            boxes.append(((min(xs), min(ys)), (max(xs), max(ys))))
    return boxes


def rib_fill_polygon_uv(pts, body_boxes_uv=None, fill_flip: bool = False):
    """Closed UV polygon the viewport extrudes for a parallel rib.

    Fill side is the kernel ray-toward-body rule
    (:func:`choose_fill_direction`), including ``fill_flip``. The
    ray starts at the centroid of every profile point, the same
    origin the OCC builder uses. Thickness side is
    :func:`thickness_offsets_mm`. Without body boxes there is no
    kernel side to apply and this returns ``None``.
    """
    if pts is None or len(pts) < 2:
        return None
    (x0, y0) = pts[0]
    (x1, y1) = pts[-1]
    mx, my = fill_ray_origin_uv(pts)
    dx, dy = x1 - x0, y1 - y0
    length = (dx * dx + dy * dy) ** 0.5
    if length <= 1e-15:
        return None
    axis = (-dy / length, dx / length)
    hit_pos = ray_aabb_hit_uv((mx, my), axis, body_boxes_uv)
    hit_neg = ray_aabb_hit_uv(
        (mx, my), (-axis[0], -axis[1]), body_boxes_uv)
    if hit_pos is None and hit_neg is None and not body_boxes_uv:
        return None
    chosen, _ambiguous = choose_fill_direction(
        axis, hit_pos, hit_neg, fill_flip=fill_flip)
    corners = ((x0, y1), (x1, y0))

    def _area(corner):
        return abs((x1 - x0) * (corner[1] - y0) - (y1 - y0) * (corner[0] - x0))

    usable = [c for c in corners if _area(c) > 1e-18]
    if not usable:
        px, py = chosen[0] * length, chosen[1] * length
        return [pts[0], pts[-1], (mx + px, my + py)]
    corner = max(
        usable,
        key=lambda c: (c[0] - mx) * chosen[0] + (c[1] - my) * chosen[1],
    )
    if len(pts) == 2:
        return [pts[0], pts[1], corner]
    return list(pts) + [corner]


def rib_fill_direction_uv(pts, body_boxes_uv=None, fill_flip: bool = False):
    """Unit UV vector from the profile centroid toward the fill corner."""
    poly = rib_fill_polygon_uv(
        pts, body_boxes_uv=body_boxes_uv, fill_flip=fill_flip)
    if poly is None or len(poly) < 3:
        return None
    mx, my = fill_ray_origin_uv(pts)
    corner = poly[-1]
    dx, dy = corner[0] - mx, corner[1] - my
    mag = (dx * dx + dy * dy) ** 0.5
    if mag <= 1e-15:
        return None
    return (dx / mag, dy / mag)


def sketch_is_closed_rib_profile(sketch) -> bool:
    """True when the sketch is a closed section, not an open rib path.

    Kenforma treats a polyline of three or more points as a closed
    polygon only when ``sk.polyline(..., closed=True)`` (the default).
    An open polyline with three or more points (``closed=False``) is
    no longer treated as closed — it is a rib path. A two-point
    polyline is a line. Circles, ellipses, closed curves, and a
    closed ``sk.line`` cycle are sections.
    """
    if sketch is None:
        return False
    from kenforma.geometry.sweep_path import _construction_entity_ids
    from kenforma.sketch._spline_loop import lines_form_closed_cycle

    skip = _construction_entity_ids(sketch)
    for collection in ('_circles', '_ellipses'):
        for entity in (getattr(sketch, collection, None) or {}).values():
            if id(entity) not in skip:
                return True
    for poly in (getattr(sketch, '_polylines', None) or {}).values():
        if id(poly) in skip:
            continue
        pts = list(getattr(poly, 'points_si', None)
                   or getattr(poly, '_points_si', None)
                   or ())
        if getattr(poly, 'closed', True) and len(pts) >= 3:
            return True
    for curve in (getattr(sketch, '_curves', None) or {}).values():
        if id(curve) in skip:
            continue
        if getattr(curve, '_closed', False) or getattr(curve, 'closed', False):
            return True
    return bool(lines_form_closed_cycle(sketch))


def rib_n_sides(node, part) -> int:
    """Open-profile segment count for named-face ``side_i`` rows."""
    sketch_name = (getattr(node, 'params', None) or {}).get('sketch')
    if not sketch_name or sketch_name == 'unknown':
        return 1
    from kenforma.part.feature_names import lookup_sketch
    sketch_node = lookup_sketch(part, sketch_name)
    if sketch_node is None:
        return 1
    sk = (getattr(sketch_node, 'params', None) or {}).get('sketch')
    if sk is None:
        return 1
    from kenforma.geometry.sweep_path import _construction_entity_ids
    skip = _construction_entity_ids(sk)
    for poly in (getattr(sk, '_polylines', None) or {}).values():
        if id(poly) in skip:
            continue
        pts = list(getattr(poly, 'points_si', None)
                   or getattr(poly, '_points_si', None)
                   or ())
        return max(1, len(pts) - 1)
    lines = [
        ln for ln in (getattr(sk, '_lines', None) or {}).values()
        if id(ln) not in skip
    ]
    if lines:
        return max(1, len(lines))
    arcs = [
        arc for arc in (getattr(sk, '_arcs', None) or {}).values()
        if id(arc) not in skip
    ]
    if arcs:
        return max(1, len(arcs))
    return 1
