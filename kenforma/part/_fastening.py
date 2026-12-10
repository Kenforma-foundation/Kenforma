"""
kenforma.part._fastening
========================
Snap-hook, lip/groove, mounting-boss, and vent fastening features.

Adds ``Part.snap_hook(face, at, ...)``,
``Part.lip_groove(body_a, body_b, face, ...)``,
``Part.mounting_boss(face, at, od, id, height, fins=4)``, and
``Part.vent(sketch, boundary, ribs, spars, depth)``. Each
registers a new feature kind. The evaluator builds the solid; this module is
authoring only and does not import OCC.

``lip_groove`` takes two body features. It does not grow a body map
— #3643 owns that. Operands are live feature handles, the same
way ``indent`` names a target and a tool.
"""

from __future__ import annotations

import math
from typing import Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from kenforma.part import FeatureNode


NONPOSITIVE_SIZE = (
    'Part.{op}({arg}=...) must be a positive length.'
)

NEGATIVE_GAP = (
    'Part.lip_groove(gap=...) must be a non-negative length.'
)

HOOK_TALLER_THAN_BODY = (
    'Part.snap_hook(hook_height=...) must be shorter than height.'
)

SNAP_HOOK_NOT_PLANAR = (
    "'{name}': snap_hook needs a planar face; {face!r} is not planar."
)

LIP_GROOVE_NOT_PLANAR = (
    "'{name}': lip_groove needs a planar face; {face!r} is not planar."
)

SNAP_HOOK_NEEDS_AT = (
    'Part.snap_hook(at=...) needs a 2-tuple or 3-tuple of '
    'length Quantities.'
)

SNAP_HOOK_NEEDS_FRAME = (
    'Part.snap_hook needs a framed planar face; {face!r} has no frame.'
)

SNAP_HOOK_OFF_FACE = (
    'Part.snap_hook(at=...) is not on face {face!r}.'
)

LIP_GROOVE_NEEDS_BODIES = (
    'Part.lip_groove needs two solid bodies.'
)

LIP_GROOVE_SAME_BODY = (
    'Part.lip_groove needs two distinct bodies; {body!r} was given twice.'
)

LIP_GROOVE_NEEDS_GAP = (
    'Part.lip_groove(gap=...) must be a non-negative length Quantity.'
)

LIP_GROOVE_BODIES_APART = (
    'Part.lip_groove needs bodies that touch; {a!r} and {b!r} do not.'
)

LIP_GROOVE_WRONG_FACE = (
    'Part.lip_groove face {face!r} is not on body {body!r}.'
)

LIP_GROOVE_NOT_SHARED = (
    'Part.lip_groove face {face!r} is not shared by {a!r} and {b!r}.'
)

LIP_GROOVE_NEEDS_LOOP = (
    'Part.lip_groove needs a bounded planar face loop; {face!r} has none.'
)

LIP_GROOVE_EDGE_CONTACT = (
    'Part.lip_groove needs overlapping shared faces; {face!r} '
    'meets {other!r} at an edge or corner only.'
)

LIP_GROOVE_GROOVE_OUTSIDE = (
    'Part.lip_groove groove must stay inside body {body!r}.'
)

LIP_GROOVE_SELF_INTERSECTS = (
    'Part.lip_groove width or lead produces a self-intersecting loop.'
)

LIP_GROOVE_BAD_LEAD = (
    'Part.lip_groove(lead=...) must be a non-negative angle.'
)

LIP_GROOVE_NO_LINEAGE = (
    'Part.lip_groove cannot find a live solid for {body!r}.'
)

LIP_GROOVE_AMBIGUOUS = (
    'Part.lip_groove body {body!r} matches more than one live solid.'
)

LIP_GROOVE_NOT_SEPARATE = (
    'Part.lip_groove needs {a!r} and {b!r} as separate solids; '
    'they are already fused.'
)

LIP_GROOVE_LIP_EMPTY = (
    'Part.lip_groove lip on {body!r} added no volume.'
)

OCC_REQUIRED = (
    'pythonocc-core is required for Part.{op}.'
)

#: Default lead (radians) so the lip is a tapered edge-loop, not a peg.
DEFAULT_LEAD_RAD = math.radians(5.0)

_BBOX_TOUCH_PAD_SI = 1e-9
_PLANE_COINCIDE_MM = 1e-3
_NORMAL_OPPOSE = -0.99
_PIP_EPS_MM = 1e-6
_OVERLAP_AREA_MM2 = 1e-3


def plane_basis(normal):
    """Orthonormal ``(U, V)`` in the plane of unit ``normal``."""
    nx, ny, nz = (float(c) for c in normal)
    if abs(nz) < 0.9:
        hx, hy, hz = -ny, nx, 0.0
    else:
        hx, hy, hz = 0.0, -nz, ny
    mag = (hx * hx + hy * hy + hz * hz) ** 0.5
    if mag < 1e-15:
        hx, hy, hz, mag = 1.0, 0.0, 0.0, 1.0
    ux, uy, uz = hx / mag, hy / mag, hz / mag
    vx = ny * uz - nz * uy
    vy = nz * ux - nx * uz
    vz = nx * uy - ny * ux
    return (ux, uy, uz), (vx, vy, vz)


def parse_at_components(at, *, to_si, method: str = 'Part.snap_hook'):
    """``at`` as a 2- or 3-tuple of SI metres, or raise TypeError."""
    if at is None:
        raise TypeError(SNAP_HOOK_NEEDS_AT)
    if hasattr(at, 'to') and hasattr(at, 'magnitude') and hasattr(at, 'units'):
        mag = at.magnitude
        try:
            n = len(mag)
        except TypeError as exc:
            raise TypeError(SNAP_HOOK_NEEDS_AT) from exc
        if n not in (2, 3):
            raise TypeError(SNAP_HOOK_NEEDS_AT)
        return [
            to_si(mag[i] * at.units, _arg_name=f'at[{i}]', _method=method)
            for i in range(n)
        ]
    try:
        n = len(at)
    except TypeError as exc:
        raise TypeError(SNAP_HOOK_NEEDS_AT) from exc
    if n not in (2, 3):
        raise TypeError(SNAP_HOOK_NEEDS_AT)
    values = []
    for i in range(n):
        values.append(to_si(at[i], _arg_name=f'at[{i}]', _method=method))
    return values


def _finite(value) -> bool:
    return value == value and value not in (float('inf'), float('-inf'))


def _dot(a, b) -> float:
    return float(a[0]) * float(b[0]) + float(a[1]) * float(b[1]) + float(
        a[2]) * float(b[2])


def _sub(a, b):
    return (float(a[0]) - float(b[0]),
            float(a[1]) - float(b[1]),
            float(a[2]) - float(b[2]))


def _add(a, b):
    return (float(a[0]) + float(b[0]),
            float(a[1]) + float(b[1]),
            float(a[2]) + float(b[2]))


def _scale(a, s):
    s = float(s)
    return (float(a[0]) * s, float(a[1]) * s, float(a[2]) * s)


def _unit3(vec):
    mag = math.sqrt(_dot(vec, vec))
    if mag < 1e-15 or not math.isfinite(mag):
        return None
    return (vec[0] / mag, vec[1] / mag, vec[2] / mag)


def _project_to_plane(point, origin, normal):
    n = _unit3(normal)
    if n is None:
        return tuple(float(c) for c in point)
    delta = _dot(_sub(point, origin), n)
    return _sub(point, _scale(n, delta))


def _close_poly(points):
    pts = [tuple(float(c) for c in p) for p in points]
    if len(pts) >= 2 and all(abs(a - b) < 1e-9 for a, b in zip(pts[0], pts[-1])):
        pts = pts[:-1]
    return pts


def _shoelace(poly2) -> float:
    total = 0.0
    n = len(poly2)
    for i in range(n):
        x0, y0 = poly2[i]
        x1, y1 = poly2[(i + 1) % n]
        total += x0 * y1 - x1 * y0
    return 0.5 * total


def _point_in_poly_2d(x, y, poly, eps: float = _PIP_EPS_MM) -> bool:
    n = len(poly)
    if n < 3:
        return False
    for i in range(n):
        x1, y1 = poly[i]
        x2, y2 = poly[(i + 1) % n]
        dx, dy = x2 - x1, y2 - y1
        length = math.hypot(dx, dy)
        if length < 1e-15:
            if math.hypot(x - x1, y - y1) <= eps:
                return True
            continue
        t = ((x - x1) * dx + (y - y1) * dy) / (length * length)
        if 0.0 <= t <= 1.0:
            px, py = x1 + t * dx, y1 + t * dy
            if math.hypot(x - px, y - py) <= eps:
                return True
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)
                and x < (xj - xi) * (y - yi) / ((yj - yi) or 1e-30) + xi):
            inside = not inside
        j = i
    return inside


def _line_intersect(p1, d1, p2, d2):
    """Intersection of lines ``p1 + s d1`` and ``p2 + t d2`` in 2D."""
    cross = d1[0] * d2[1] - d1[1] * d2[0]
    if abs(cross) < 1e-15:
        return None
    dx = p2[0] - p1[0]
    dy = p2[1] - p1[1]
    s = (dx * d2[1] - dy * d2[0]) / cross
    return (p1[0] + s * d1[0], p1[1] + s * d1[1])


def offset_polygon_2d(poly2, dist: float):
    """Offset a closed polygon in 2D. Positive ``dist`` is inward for CCW."""
    pts = _close_poly([(float(x), float(y)) for x, y in poly2])
    n = len(pts)
    if n < 3:
        return pts
    area = _shoelace(pts)
    sign = 1.0 if area >= 0.0 else -1.0
    dist = float(dist) * sign
    lines = []
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        tx, ty = x1 - x0, y1 - y0
        mag = math.hypot(tx, ty)
        if mag < 1e-15:
            continue
        ux, uy = tx / mag, ty / mag
        # CCW interior is to the left: rotate +90 → (-uy, ux).
        nx, ny = -uy, ux
        lines.append(((x0 + nx * dist, y0 + ny * dist), (ux, uy)))
    if len(lines) < 3:
        return pts
    out = []
    m = len(lines)
    for i in range(m):
        p_prev, d_prev = lines[i]
        p_next, d_next = lines[(i + 1) % m]
        hit = _line_intersect(p_prev, d_prev, p_next, d_next)
        out.append(hit if hit is not None else p_next)
    return out


def polygon_self_intersects(poly2) -> bool:
    """True when a closed 2D loop's non-adjacent edges cross."""
    pts = _close_poly([(float(x), float(y)) for x, y in poly2])
    n = len(pts)
    if n < 4:
        return False
    for i in range(n):
        a1, a2 = pts[i], pts[(i + 1) % n]
        for j in range(i + 1, n):
            if abs(i - j) % n <= 1 or (i == 0 and j == n - 1):
                continue
            b1, b2 = pts[j], pts[(j + 1) % n]
            if _segments_cross(a1, a2, b1, b2):
                return True
    return False


def _segments_cross(a1, a2, b1, b2) -> bool:
    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    o1 = orient(a1, a2, b1)
    o2 = orient(a1, a2, b2)
    o3 = orient(b1, b2, a1)
    o4 = orient(b1, b2, a2)
    return (o1 * o2 < -1e-12) and (o3 * o4 < -1e-12)


def polygon_overlap_area(poly_a, poly_b) -> float:
    """Intersection area of two simple 2D polygons (concave OK).

    Each polygon is ear-clipped to triangles; triangle pairs are
    clipped with Sutherland–Hodgman (triangles are convex).
    """
    total = 0.0
    for tri_a in _triangulate_simple(poly_a):
        for tri_b in _triangulate_simple(poly_b):
            total += _convex_overlap_area(tri_a, tri_b)
    return total


def _convex_overlap_area(poly_a, poly_b) -> float:
    """Overlap area of two convex 2D polygons (Sutherland–Hodgman)."""
    clip = _close_poly([(float(x), float(y)) for x, y in poly_b])
    out = _close_poly([(float(x), float(y)) for x, y in poly_a])
    if len(clip) < 3 or len(out) < 3:
        return 0.0
    if _shoelace(clip) < 0:
        clip = list(reversed(clip))
    for i in range(len(clip)):
        if len(out) < 3:
            return 0.0
        c1, c2 = clip[i], clip[(i + 1) % len(clip)]
        inp = out
        out = []
        prev = inp[-1]
        for cur in inp:
            cur_in = _left_of(c1, c2, cur)
            prev_in = _left_of(c1, c2, prev)
            if cur_in:
                if not prev_in:
                    hit = _line_intersect(prev, (cur[0] - prev[0], cur[1] - prev[1]),
                                          c1, (c2[0] - c1[0], c2[1] - c1[1]))
                    if hit is not None:
                        out.append(hit)
                out.append(cur)
            elif prev_in:
                hit = _line_intersect(prev, (cur[0] - prev[0], cur[1] - prev[1]),
                                      c1, (c2[0] - c1[0], c2[1] - c1[1]))
                if hit is not None:
                    out.append(hit)
            prev = cur
    return abs(_shoelace(out))


def _triangulate_simple(poly2):
    """Ear-clip a simple polygon into CCW triangles."""
    pts = _close_poly([(float(x), float(y)) for x, y in poly2])
    if len(pts) < 3:
        return []
    if _shoelace(pts) < 0:
        pts = list(reversed(pts))
    idx = list(range(len(pts)))
    tris = []
    guard = 0
    while len(idx) > 3 and guard < len(pts) * len(pts) + 8:
        guard += 1
        n = len(idx)
        clipped = False
        for i in range(n):
            i0, i1, i2 = idx[(i - 1) % n], idx[i], idx[(i + 1) % n]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if _orient2(a, b, c) <= 1e-12:
                continue
            if any(
                j not in (i0, i1, i2) and _point_in_tri(pts[j], a, b, c)
                for j in idx
            ):
                continue
            tris.append((a, b, c))
            idx.pop(i)
            clipped = True
            break
        if not clipped:
            break
    if len(idx) == 3:
        a, b, c = pts[idx[0]], pts[idx[1]], pts[idx[2]]
        if abs(_orient2(a, b, c)) > 1e-12:
            tris.append((a, b, c))
    return tris


def _orient2(a, b, c) -> float:
    return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])


def _point_in_tri(p, a, b, c) -> bool:
    o1 = _orient2(a, b, p)
    o2 = _orient2(b, c, p)
    o3 = _orient2(c, a, p)
    has_neg = (o1 < -1e-12) or (o2 < -1e-12) or (o3 < -1e-12)
    has_pos = (o1 > 1e-12) or (o2 > 1e-12) or (o3 > 1e-12)
    return not (has_neg and has_pos)


def _left_of(a, b, p) -> bool:
    return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= -1e-12


def polygon_inside(inner, outer) -> bool:
    """Inclusive containment of ``inner`` in ``outer``."""
    outer2 = _close_poly([(float(x), float(y)) for x, y in outer])
    inner2 = _close_poly([(float(x), float(y)) for x, y in inner])
    if len(outer2) < 3 or len(inner2) < 3:
        return False
    for x, y in inner2:
        if not _point_in_poly_2d(x, y, outer2):
            return False
    return True


def _bad_offset_loop(candidate, host) -> bool:
    """True when an offset loop crosses, flips, shrinks to nothing, or escapes."""
    cand = _close_poly([(float(x), float(y)) for x, y in candidate])
    host2 = _close_poly([(float(x), float(y)) for x, y in host])
    if len(cand) < 3 or polygon_self_intersects(cand) or abs(_shoelace(cand)) < 1e-6:
        return True
    if _shoelace(cand) * _shoelace(host2) <= 0:
        return True
    return not polygon_inside(cand, host2)


def _min_caliper_mm(poly2) -> float:
    """Minimum width of a convex loop (rotating-caliper edge normals)."""
    pts = _close_poly([(float(x), float(y)) for x, y in poly2])
    n = len(pts)
    if n < 3:
        return 0.0
    best = float('inf')
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        mag = math.hypot(dx, dy)
        if mag < 1e-15:
            continue
        nx, ny = -dy / mag, dx / mag
        dots = [p[0] * nx + p[1] * ny for p in pts]
        best = min(best, max(dots) - min(dots))
    return 0.0 if best == float('inf') else best


def _bboxes_touch(box_a, box_b, pad: float = _BBOX_TOUCH_PAD_SI) -> bool:
    if box_a is None or box_b is None:
        return False
    amin, amax = box_a
    bmin, bmax = box_b
    for i in range(3):
        if float(amax[i]) + pad < float(bmin[i]):
            return False
        if float(bmax[i]) + pad < float(amin[i]):
            return False
    return True


def _same_items(now, before) -> bool:
    """``now`` holds the very same objects as ``before``, in order."""
    return len(now) == len(before) and all(
        a is b for a, b in zip(now, before))


class FasteningMixin:
    """Adds ``snap_hook`` and ``lip_groove`` (``mounting_boss`` and ``vent``
    are self-registering ``@register_feature`` plugins in ``kenforma/features/``)."""

    # ``snap_hook`` and ``lip_groove`` are registered as self-contained
    # ``@register_feature`` plugins in ``kenforma/features/snap_hook.py`` and
    # ``kenforma/features/lip_groove.py``.

    def _resolve_fastening_body(self, body) -> FeatureNode:
        """A live feature handle from a node or a name."""
        from kenforma.part.feature_names import FeatureNameError

        if isinstance(body, str):
            try:
                return self._feature_index[body]
            except KeyError as exc:
                raise FeatureNameError(str(exc)) from exc
        self._require_live_feature(body)
        return body

    def _positive_length(self, val, *, op: str, arg: str) -> float:
        si = self._to_si_length(
            val, _method=f'Part.{op}', _arg_name=arg)
        if si is None or not _finite(si) or float(si) <= 0.0:
            raise ValueError(NONPOSITIVE_SIZE.format(op=op, arg=arg))
        return float(si)

    def _require_gap(self, gap) -> float:
        if gap is None or not hasattr(gap, 'to'):
            raise TypeError(LIP_GROOVE_NEEDS_GAP)
        gap_si = self._to_si_length(
            gap, _method='Part.lip_groove', _arg_name='gap')
        if gap_si is None or not _finite(gap_si) or float(gap_si) < 0.0:
            raise ValueError(NEGATIVE_GAP)
        return float(gap_si)

    def _resolve_lip_face(self, face):
        """Named face for lip_groove; INTERIOR is allowed, REMOVED is not."""
        from kenforma.geometry.face import FaceStatus
        from kenforma.geometry.rounding_select import identifier_of

        raw = identifier_of(face)
        self._ensure_face_registry()
        named = self._face_registry.find(raw)
        if named is None:
            return self.named_face(raw)
        if named.status is FaceStatus.REMOVED:
            return self.named_face(raw)
        return named

    def _require_lip_plane(self, named, feature_name):
        from kenforma.drawing.binding import expected_attrs

        attrs = expected_attrs(named, self)
        if attrs.get('kind') != 'plane':
            raise ValueError(LIP_GROOVE_NOT_PLANAR.format(
                name=feature_name, face=named.identifier))
        normal = _unit3(attrs.get('normal'))
        point = attrs.get('point')
        poly = attrs.get('region_polygon')
        if normal is None or point is None:
            raise ValueError(LIP_GROOVE_NOT_PLANAR.format(
                name=feature_name, face=named.identifier))
        loop = _close_poly(poly or ())
        if len(loop) < 3:
            raise ValueError(LIP_GROOVE_NEEDS_LOOP.format(
                face=named.identifier))
        return {
            'point_mm': tuple(float(c) for c in point),
            'normal': normal,
            'loop_mm': loop,
        }

    def _refuse_apart_bodies(self, body_a, body_b) -> None:
        box_a = self.feature_bbox_si(body_a, include_subtractive=False)
        box_b = self.feature_bbox_si(body_b, include_subtractive=False)
        if not _bboxes_touch(box_a, box_b):
            raise ValueError(LIP_GROOVE_BODIES_APART.format(
                a=body_a.name, b=body_b.name))

    def _refuse_wrong_or_unshared_face(
            self, named, plane, body_a, body_b):
        from kenforma.drawing.binding import expected_attrs
        from kenforma.geometry.face import FaceStatus

        if named.created_by != body_a.name:
            raise ValueError(LIP_GROOVE_WRONG_FACE.format(
                face=named.identifier, body=body_a.name))
        self._ensure_face_registry()
        origin = plane['loop_mm'][0]
        u_dir, v_dir = plane_basis(plane['normal'])
        a2 = [(_dot(_sub(p, origin), u_dir), _dot(_sub(p, origin), v_dir))
              for p in plane['loop_mm']]
        for other in self._face_registry.all_faces():
            if other.created_by != body_b.name:
                continue
            if other.status is FaceStatus.REMOVED:
                continue
            attrs = expected_attrs(other, self)
            if attrs.get('kind') != 'plane':
                continue
            other_n = _unit3(attrs.get('normal'))
            other_p = attrs.get('point')
            if other_n is None or other_p is None:
                continue
            if _dot(plane['normal'], other_n) > _NORMAL_OPPOSE:
                continue
            sep = abs(_dot(_sub(other_p, plane['point_mm']), plane['normal']))
            if sep > _PLANE_COINCIDE_MM:
                continue
            other_loop = _close_poly(attrs.get('region_polygon') or ())
            if len(other_loop) < 3:
                continue
            b2 = [(_dot(_sub(p, origin), u_dir), _dot(_sub(p, origin), v_dir))
                  for p in other_loop]
            area = polygon_overlap_area(a2, b2)
            if area <= _OVERLAP_AREA_MM2:
                raise ValueError(LIP_GROOVE_EDGE_CONTACT.format(
                    face=named.identifier, other=other.identifier))
            return {
                'identifier': other.identifier,
                'loop_mm': other_loop,
                'poly2': b2,
                'origin': origin,
                'u': u_dir,
                'v': v_dir,
            }
        raise ValueError(LIP_GROOVE_NOT_SHARED.format(
            face=named.identifier, a=body_a.name, b=body_b.name))

    def _refuse_bad_lip_loops(
            self, plane, mate, *, width_si, height_si, gap_si,
            lead_rad, body_b) -> None:
        origin = mate['origin']
        u_dir, v_dir = mate['u'], mate['v']
        loop2 = [(_dot(_sub(p, origin), u_dir), _dot(_sub(p, origin), v_dir))
                 for p in plane['loop_mm']]
        width_mm = float(width_si) * 1000.0
        height_mm = float(height_si) * 1000.0
        gap_mm = float(gap_si) * 1000.0
        span = _min_caliper_mm(loop2)
        if width_mm * 2.0 >= span - 1e-6:
            raise ValueError(LIP_GROOVE_SELF_INTERSECTS)
        inner = offset_polygon_2d(loop2, width_mm)
        if _bad_offset_loop(inner, loop2):
            raise ValueError(LIP_GROOVE_SELF_INTERSECTS)
        shrink = height_mm * math.tan(float(lead_rad)) if lead_rad else 0.0
        if shrink:
            if shrink * 2.0 >= span - 1e-6:
                raise ValueError(LIP_GROOVE_SELF_INTERSECTS)
            top_outer = offset_polygon_2d(loop2, shrink)
            top_inner = offset_polygon_2d(inner, -shrink)
            if (_bad_offset_loop(top_outer, loop2)
                    or _bad_offset_loop(top_inner, top_outer)
                    or abs(_shoelace(top_inner)) >= abs(_shoelace(top_outer)) - 1e-6):
                raise ValueError(LIP_GROOVE_SELF_INTERSECTS)
        groove_outer = offset_polygon_2d(loop2, -gap_mm) if gap_mm else list(loop2)
        if not polygon_inside(groove_outer, mate['poly2']):
            raise ValueError(LIP_GROOVE_GROOVE_OUTSIDE.format(body=body_b))

    def _snap_hook_frame(self, ident, feature_name):
        """Sketch-plane frame on ``ident``, or refuse frameless / non-planar."""
        from kenforma.drawing.binding import expected_attrs
        from kenforma.drawing.binding._frame import lift_point, sketch_frame
        from kenforma.geometry.face_frame import named_face_frame

        face_frame = named_face_frame(self, ident)
        if face_frame is None:
            raise ValueError(SNAP_HOOK_NEEDS_FRAME.format(face=ident))
        if not face_frame.is_plane or face_frame.normal is None:
            raise ValueError(SNAP_HOOK_NOT_PLANAR.format(
                name=feature_name, face=ident))

        named = self.named_face(ident)
        attrs = expected_attrs(named, self)
        if attrs.get('kind') != 'plane':
            raise ValueError(SNAP_HOOK_NOT_PLANAR.format(
                name=feature_name, face=ident))
        sketch_name = self._sketch_name_of(named.created_by)
        sk_frame = sketch_frame(sketch_name, self) if sketch_name else None
        if sk_frame is None:
            raise ValueError(SNAP_HOOK_NEEDS_FRAME.format(face=ident))

        face_point_mm = tuple(float(c) for c in attrs['point'])
        face_normal = _unit3(attrs.get('normal')) or tuple(
            float(c) for c in face_frame.normal)
        sketch_normal = _unit3(sk_frame.normal)
        if (sketch_normal is None
                or abs(_dot(sketch_normal, face_normal)) < 0.99):
            raise ValueError(SNAP_HOOK_NEEDS_FRAME.format(face=ident))
        origin_mm = _project_to_plane(
            lift_point(sk_frame, 0.0, 0.0), face_point_mm, face_normal)
        loop = _close_poly(attrs.get('region_polygon') or ())
        return {
            'origin_si': tuple(c * 1e-3 for c in origin_mm),
            'origin_mm': origin_mm,
            'u': tuple(float(c) for c in sk_frame.ax_x),
            'v': tuple(float(c) for c in sk_frame.ax_y),
            'normal': face_normal,
            'loop_mm': loop,
            'face_point_mm': face_point_mm,
        }

    def _at_world_from_frame(self, frame, at_si):
        if len(at_si) == 3:
            world_mm = (
                float(at_si[0]) * 1000.0,
                float(at_si[1]) * 1000.0,
                float(at_si[2]) * 1000.0,
            )
            projected = _project_to_plane(
                world_mm, frame['origin_mm'], frame['normal'])
            return tuple(c * 1e-3 for c in projected)
        u_m, v_m = float(at_si[0]), float(at_si[1])
        world_mm = _add(
            frame['origin_mm'],
            _add(_scale(frame['u'], u_m * 1000.0),
                 _scale(frame['v'], v_m * 1000.0)),
        )
        return tuple(c * 1e-3 for c in world_mm)

    def _refuse_off_face_hook(
            self, ident, feature_name, frame, at_si, *,
            width_si, depth_si) -> None:
        _ = feature_name
        loop = frame.get('loop_mm') or ()
        if len(loop) < 3:
            raise ValueError(SNAP_HOOK_OFF_FACE.format(face=ident))
        at_world_si = self._at_world_from_frame(frame, at_si)
        at_mm = _scale(at_world_si, 1000.0)
        hook = frame['u']
        width_dir = frame['v']
        depth_mm = float(depth_si) * 1000.0
        half_w = 0.5 * float(width_si) * 1000.0
        corners = []
        for along in (0.0, depth_mm):
            for side in (-half_w, half_w):
                corners.append(_add(
                    at_mm,
                    _add(_scale(hook, along), _scale(width_dir, side)),
                ))
        origin = frame['origin_mm']
        u, v = frame['u'], frame['v']
        poly2 = [(_dot(_sub(p, origin), u), _dot(_sub(p, origin), v))
                 for p in loop]
        for corner in corners:
            x = _dot(_sub(corner, origin), u)
            y = _dot(_sub(corner, origin), v)
            if not _point_in_poly_2d(x, y, poly2):
                raise ValueError(SNAP_HOOK_OFF_FACE.format(face=ident))

    def _sketch_name_of(self, feature_name):
        node = self._feature_index.get(feature_name)
        if node is None:
            return None
        sketch = (node.params or {}).get('sketch')
        if sketch is None:
            return None
        return sketch.name if hasattr(sketch, 'name') else sketch
