"""Sketch fillet and sketch chamfer at a corner of two lines.

SolidWorks Sketch Fillet / Sketch Chamfer, kernel slice. The fillet
rounds the smaller wedge between two lines that share an endpoint or
cross, trims both lines back to the tangent points, and inserts a
tangent arc. Coincident constraints tie fresh arc-end points to those
trim points (coincident is point–point only). Tangent constraints keep
the arc against each supporting line. Two construction radii stay
perpendicular to the walls, so each trim point remains the tangent
point when a dimension changes. Arc start and sweep stay authored
constants, the same as every other arc — they are not solver columns.
The chamfer trims both lines and inserts a straight line: equal
distance, two distances, or a distance along the first line plus an
angle from that line toward the second. The corner point stays as a
construction point, the virtual sharp. Each trim lies on the
sharp-to-sharp line (``on_curve``, not coincident with the sharp).
Length, horizontal and vertical on that wall measure the sharps, so
the visible segment can be shorter without moving the dimension.
A chamfer also locks each trim with a distance from the sharp, so its
freedom matches a fillet. A wall that the trim consumes entirely is
removed. Its constraints stay, and they measure the virtual-sharp
pair, so a vertical wall is still vertical after it is gone. Two
fillets that consume that wall and share a centre become one arc:
a slot end, tangent to both remaining walls, with no second centre
and no radius dimension (the height is the diameter). A fillet that
does not share that centre, or a constraint that cannot move onto
the sharp pair, is refused and the sentence names the constraint.
A chamfer that consumes the wall meets the neighbour at one vertex.

Phase 1 is lines only. An arc as an input is refused; the sentence
says arcs are phase 2. The fillet is the smaller wedge (the angle
between the two rays that leave the corner along each kept side). A
reflex corner is not a separate mode.
"""

from __future__ import annotations

import math
from typing import Optional

import pint

from kenforma.sketch._entities_geom import SketchLine, SketchPoint
from kenforma.sketch._trim import (
    POINT_MATCH_M,
    _PARALLEL_SINE,
    _forget_color,
    _forget_point,
    _intersect_params,
    _mentions,
    _point_on,
    _point_still_needed,
)
from kenforma.units import Q_, meter, radian


class SketchCornerError(ValueError):
    """A fillet or chamfer that this sketch will not build.

    ``code`` is a stable token (``parallel``, ``too_large``,
    ``no_corner``, ``not_a_line``, ``bad_size``, ``bool``,
    ``not_a_length``, ``not_in_sketch``, ``both``, ``not_an_angle``,
    ``misses``). The sentence is ``str(exc)``.

    ``requested_m`` / ``max_m`` are SI metres on ``too_large``.
    ``requested_m`` is the length checked against ``max_m``: the typed
    size on ``_check_reach``, the derived trim along the second wall
    on an angle chamfer. Other codes leave both ``None``.
    """

    def __init__(
        self, message: str, code: str,
        requested_m: Optional[float] = None, max_m: Optional[float] = None,
    ):
        super().__init__(message)
        self.code = code
        self.requested_m = requested_m
        self.max_m = max_m

    def __reduce__(self):
        return (
            type(self),
            (str(self), self.code, self.requested_m, self.max_m),
        )


class ProfileEdge:
    """One oriented edge of a closed line-and-arc profile, in metres."""

    __slots__ = (
        'kind', 'p0', 'p1', 'center', 'radius', 'start', 'sweep', 'entity',
    )

    def __init__(
        self, kind, p0, p1, *, center=None, radius=None, start=None,
        sweep=None, entity=None,
    ):
        self.kind = kind
        self.p0 = p0
        self.p1 = p1
        self.center = center
        self.radius = radius
        self.start = start
        self.sweep = sweep
        self.entity = entity

    def reversed(self) -> 'ProfileEdge':
        if self.kind == 'line':
            return ProfileEdge(
                'line', self.p1, self.p0, entity=self.entity,
            )
        return ProfileEdge(
            'arc', self.p1, self.p0,
            center=self.center, radius=self.radius,
            start=self.start + self.sweep, sweep=-self.sweep,
            entity=self.entity,
        )


def apply_fillet(sketch, line_a, line_b, radius, name: Optional[str] = None):
    """Trim ``line_a`` and ``line_b`` and insert a tangent arc.

    Returns the new :class:`SketchArc`.
    """
    _require_line(sketch, line_a, 'fillet')
    _require_line(sketch, line_b, 'fillet')
    radius_m = _positive_length(radius, tool='fillet')
    corner = _corner(line_a, line_b, tool='fillet')
    _check_reach(sketch, corner, radius_m, radius_m, tool='fillet')
    pa_xy, pb_xy, centre_xy, start, sweep = _fillet_geometry(corner, radius_m)
    return _commit_fillet(
        sketch, corner, pa_xy, pb_xy, centre_xy, radius_m, start, sweep, name,
    )


def apply_chamfer(
    sketch, line_a, line_b, distance, distance2=None, angle=None,
    name: Optional[str] = None,
):
    """Trim ``line_a`` and ``line_b`` and insert the chamfer line.

    Returns the new :class:`SketchLine`.
    """
    _require_line(sketch, line_a, 'chamfer')
    _require_line(sketch, line_b, 'chamfer')
    if distance2 is not None and angle is not None:
        raise SketchCornerError(
            'Sketch chamfer takes a second distance or an angle, not both.',
            'both',
        )
    d1 = _positive_length(distance, tool='chamfer')
    if angle is not None:
        theta = _positive_angle(angle)
        d2 = None
    elif distance2 is not None:
        theta = None
        d2 = _positive_length(distance2, tool='chamfer')
    else:
        theta = None
        d2 = d1
    corner = _corner(line_a, line_b, tool='chamfer')
    if theta is None:
        _check_reach(sketch, corner, d1, d2, tool='chamfer')
        pa_xy, pb_xy = _chamfer_distances(corner, d1, d2)
    else:
        _check_reach(sketch, corner, d1, None, tool='chamfer')
        pa_xy, pb_xy = _chamfer_angle(sketch, corner, d1, theta)
    return _commit_chamfer(sketch, corner, pa_xy, pb_xy, name)


def closed_profile(sketch) -> Optional[list]:
    """The unique closed loop of lines and arcs, oriented CCW.

    ``None`` when the sketch holds a polyline, circle, ellipse, or
    free curve, or when the lines and arcs are not one simple cycle
    of degree-2 vertices. Coordinates are SI metres.
    """
    if (sketch._polylines or sketch._circles or sketch._ellipses
            or sketch._curves):
        return None
    hidden = _construction_ids(sketch)
    edges = []
    for line in sketch._lines.values():
        if id(line) in hidden:
            continue
        p0 = (float(line.start.x), float(line.start.y))
        p1 = (float(line.end.x), float(line.end.y))
        edges.append(ProfileEdge('line', p0, p1, entity=line))
    for arc in sketch._arcs.values():
        p0 = (float(arc.start_point.x), float(arc.start_point.y))
        p1 = (float(arc.end_point.x), float(arc.end_point.y))
        edges.append(ProfileEdge(
            'arc', p0, p1,
            center=(float(arc.center.x), float(arc.center.y)),
            radius=float(arc.radius),
            start=float(arc.start_angle),
            sweep=float(arc.sweep_angle),
            entity=arc,
        ))
    if len(edges) < 3:
        return None
    loop = _walk_cycle(edges)
    if loop is None:
        return None
    if _signed_area(loop) < 0.0:
        loop = [edge.reversed() for edge in reversed(loop)]
    return loop


def profile_area_m2(sketch) -> Optional[float]:
    """Absolute area of :func:`closed_profile`, in square metres.

    ``None`` when the sketch is not one closed line-and-arc loop.
    A line contributes ``½(x1 y2 − x2 y1)``. An arc contributes
    ``½ R [cx (sin θ1 − sin θ0) − cy (cos θ1 − cos θ0) + R sweep]``.
    """
    loop = closed_profile(sketch)
    if loop is None:
        return None
    return abs(_signed_area(loop))


def extruded_volume_m3(sketch, depth_m: float) -> Optional[float]:
    """``abs(area) * depth`` for a closed line-and-arc profile.

    This is the plain kernel volume. It does not ask the viewport
    compiler, which still falls back to a bounding box when a sketch
    holds an arc.
    """
    area = profile_area_m2(sketch)
    if area is None:
        return None
    return area * float(depth_m)


def profile_sdf_m(sketch, x: float, y: float) -> Optional[float]:
    """Signed distance in metres to a closed line-and-arc profile.

    Negative inside, positive outside, zero on the boundary (closer
    than a picometre). The sign is an even-odd ray cast along +x.
    ``None`` when the sketch is not one closed loop.
    """
    loop = closed_profile(sketch)
    if loop is None:
        return None
    dist = min(_edge_distance(edge, x, y) for edge in loop)
    if dist < 1e-12:
        return 0.0
    inside = _even_odd(loop, x, y)
    return -dist if inside else dist


# ── validation ────────────────────────────────────────────────────────────────


def _require_line(sketch, entity, tool: str) -> None:
    if not isinstance(entity, SketchLine):
        raise SketchCornerError(
            f'Sketch {tool} takes two lines, not a '
            f'{type(entity).__name__}. Arcs are phase 2.',
            'not_a_line',
        )
    if sketch._lines.get(entity.name) is not entity:
        raise SketchCornerError(
            'That line is not in this sketch.', 'not_in_sketch',
        )


def _positive_length(value, *, tool: str) -> float:
    noun = 'Fillet radius' if tool == 'fillet' else 'Chamfer distance'
    if isinstance(value, bool):
        raise SketchCornerError(
            f'{noun} must be a length, not a bool.', 'bool',
        )
    if not isinstance(value, pint.Quantity):
        example = '5 * mm' if tool == 'fillet' else '3 * mm'
        raise SketchCornerError(
            f'{noun} requires a length Quantity (for example {example}).',
            'not_a_length',
        )
    try:
        metres = float(value.to(meter).magnitude)
    except (pint.DimensionalityError, TypeError, ValueError):
        example = '5 * mm' if tool == 'fillet' else '3 * mm'
        raise SketchCornerError(
            f'{noun} requires a length Quantity (for example {example}).',
            'not_a_length',
        ) from None
    if not math.isfinite(metres) or metres <= 0.0:
        raise SketchCornerError(
            f'{noun} must be a positive finite length.', 'bad_size',
        )
    return metres


def _positive_angle(value) -> float:
    if isinstance(value, bool):
        raise SketchCornerError(
            'Chamfer angle must be an angle, not a bool.', 'bool',
        )
    if not isinstance(value, pint.Quantity):
        raise SketchCornerError(
            'Chamfer angle requires an angle Quantity '
            '(for example 30 * degree).',
            'not_an_angle',
        )
    try:
        rad = float(value.to(radian).magnitude)
    except (pint.DimensionalityError, TypeError, ValueError):
        raise SketchCornerError(
            'Chamfer angle requires an angle Quantity '
            '(for example 30 * degree).',
            'not_an_angle',
        ) from None
    if not math.isfinite(rad) or rad <= 0.0:
        raise SketchCornerError(
            'Chamfer angle must be a positive finite angle.', 'bad_size',
        )
    return rad


def _fmt_length(sketch, metres: float) -> str:
    unit = sketch._units.length
    mag = round(float(Q_(metres, meter).to(unit).magnitude), 9)
    if abs(mag - round(mag)) < 1e-9:
        text = str(int(round(mag)))
    else:
        text = f'{mag:.9f}'.rstrip('0').rstrip('.')
    return f'{text} {unit:~}'


def _too_large(sketch, line, requested_m: float, max_m: float, tool: str):
    noun = 'fillet' if tool == 'fillet' else 'chamfer'
    raise SketchCornerError(
        f"Line {line.name!r} cannot take a {_fmt_length(sketch, requested_m)} "
        f"{noun}; the longest {noun} on {line.name!r} is "
        f"{_fmt_length(sketch, max_m)}.",
        'too_large',
        requested_m=float(requested_m),
        max_m=float(max_m),
    )


def _parallel(tool: str):
    raise SketchCornerError(
        f'Those lines are parallel, so they have no corner to {tool}.',
        'parallel',
    )


def _no_corner(tool: str):
    raise SketchCornerError(
        'Those lines do not meet or share an endpoint, so there is no '
        f'corner to {tool}.',
        'no_corner',
    )


# ── corner geometry ───────────────────────────────────────────────────────────


class _Corner:
    __slots__ = ('line_a', 'line_b', 'vertex', 'move_a', 'move_b', 'u', 'v',
                 'len_a', 'len_b', 'phi')

    def __init__(self, **kwargs):
        for key, value in kwargs.items():
            setattr(self, key, value)


def _xy(point) -> tuple:
    return (float(point.x), float(point.y))


def _hypot(dx: float, dy: float) -> float:
    return math.hypot(dx, dy)


def _same_endpoint(a, b) -> bool:
    if a is b:
        return True
    return _hypot(a.x - b.x, a.y - b.y) <= POINT_MATCH_M


def _on_segment(t: float, length: float) -> bool:
    if length <= 0.0:
        return False
    slack = POINT_MATCH_M / length
    return -slack <= t <= 1.0 + slack


def _corner(line_a: SketchLine, line_b: SketchLine, *, tool: str) -> _Corner:
    a0, a1 = _xy(line_a.start), _xy(line_a.end)
    b0, b1 = _xy(line_b.start), _xy(line_b.end)
    shared = []
    for end_a, point_a in (('start', line_a.start), ('end', line_a.end)):
        for end_b, point_b in (('start', line_b.start), ('end', line_b.end)):
            if _same_endpoint(point_a, point_b):
                shared.append((end_a, end_b, point_a))
    if len(shared) >= 2:
        _parallel(tool)
    if len(shared) == 1:
        _end_a, _end_b, point = shared[0]
        vertex = _xy(point)
    else:
        hit = _intersect_params(a0, a1, b0, b1)
        if hit is None:
            _parallel(tool)
        t, u = hit
        len_a = _hypot(a1[0] - a0[0], a1[1] - a0[1])
        len_b = _hypot(b1[0] - b0[0], b1[1] - b0[1])
        if not _on_segment(t, len_a) or not _on_segment(u, len_b):
            _no_corner(tool)
        vertex = _point_on(a0, a1, t)

    move_a, dir_a, reach_a = _ray(line_a, vertex, tool)
    move_b, dir_b, reach_b = _ray(line_b, vertex, tool)
    cross = dir_a[0] * dir_b[1] - dir_a[1] * dir_b[0]
    dot = dir_a[0] * dir_b[0] + dir_a[1] * dir_b[1]
    if abs(cross) <= _PARALLEL_SINE:
        _parallel(tool)
    phi = math.atan2(abs(cross), max(-1.0, min(1.0, dot)))
    return _Corner(
        line_a=line_a, line_b=line_b, vertex=vertex,
        move_a=move_a, move_b=move_b, u=dir_a, v=dir_b,
        len_a=reach_a, len_b=reach_b, phi=phi,
    )


def _ray(line: SketchLine, vertex, tool: str):
    start, end = _xy(line.start), _xy(line.end)
    ds = _hypot(start[0] - vertex[0], start[1] - vertex[1])
    de = _hypot(end[0] - vertex[0], end[1] - vertex[1])
    if ds <= de:
        move = 'start'
        far = end
    else:
        move = 'end'
        far = start
    dx, dy = far[0] - vertex[0], far[1] - vertex[1]
    reach = _hypot(dx, dy)
    if reach < 1e-15:
        _parallel(tool)
    return move, (dx / reach, dy / reach), reach


def _check_reach(sketch, corner: _Corner, along_a, along_b, *, tool: str):
    """Refuse a trim longer than the kept side of either line.

    For a fillet, ``along_a`` / ``along_b`` are the radius and the
    limit is ``reach * tan(φ/2)``. For a chamfer they are distances
    along each ray and the limit is the ray length. ``along_b`` is
    ``None`` for a distance-angle chamfer, which checks the second
    line after the intersection is known.
    """
    if tool == 'fillet':
        limit_scale = math.tan(corner.phi / 2.0)
        max_a = corner.len_a * limit_scale
        max_b = corner.len_b * limit_scale
        requested_a = along_a
        requested_b = along_b
    else:
        max_a = corner.len_a
        max_b = corner.len_b
        requested_a = along_a
        requested_b = along_b
    if requested_a > max_a + 1e-12:
        _too_large(sketch, corner.line_a, requested_a, max_a, tool)
    if requested_b is not None and requested_b > max_b + 1e-12:
        _too_large(sketch, corner.line_b, requested_b, max_b, tool)


def _fillet_geometry(corner: _Corner, radius: float):
    half = corner.phi / 2.0
    trim = radius / math.tan(half)
    centre_dist = radius / math.sin(half)
    u, v = corner.u, corner.v
    bis_x, bis_y = u[0] + v[0], u[1] + v[1]
    bis_len = _hypot(bis_x, bis_y)
    bis = (bis_x / bis_len, bis_y / bis_len)
    vx, vy = corner.vertex
    pa = (vx + u[0] * trim, vy + u[1] * trim)
    pb = (vx + v[0] * trim, vy + v[1] * trim)
    centre = (vx + bis[0] * centre_dist, vy + bis[1] * centre_dist)
    ang_a = math.atan2(pa[1] - centre[1], pa[0] - centre[0])
    ang_b = math.atan2(pb[1] - centre[1], pb[0] - centre[0])
    sweep = (ang_b - ang_a) % (2.0 * math.pi)
    if sweep > math.pi:
        sweep -= 2.0 * math.pi
    return pa, pb, centre, ang_a, sweep


def _chamfer_distances(corner: _Corner, d1: float, d2: float):
    vx, vy = corner.vertex
    u, v = corner.u, corner.v
    return (
        (vx + u[0] * d1, vy + u[1] * d1),
        (vx + v[0] * d2, vy + v[1] * d2),
    )


def _chamfer_angle(sketch, corner: _Corner, distance: float, theta: float):
    u, v = corner.u, corner.v
    back = (-u[0], -u[1])
    turn = theta if (-u[0] * v[1] + u[1] * v[0]) >= 0.0 else -theta
    c, s = math.cos(turn), math.sin(turn)
    direction = (c * back[0] - s * back[1], s * back[0] + c * back[1])
    uv = u[0] * v[1] - u[1] * v[0]
    dv = direction[0] * v[1] - direction[1] * v[0]
    ud = u[0] * direction[1] - u[1] * direction[0]
    vd = v[0] * direction[1] - v[1] * direction[0]
    if abs(dv) < 1e-15 or abs(vd) < 1e-15:
        raise SketchCornerError(
            'That chamfer does not meet the second line.', 'misses',
        )
    t = -distance * uv / dv
    along_b = distance * ud / vd
    if t <= 1e-12 or along_b <= 1e-12:
        raise SketchCornerError(
            'That chamfer does not meet the second line.', 'misses',
        )
    if along_b > corner.len_b + 1e-12:
        _too_large(sketch, corner.line_b, along_b, corner.len_b, 'chamfer')
    vx, vy = corner.vertex
    return (
        (vx + u[0] * distance, vy + u[1] * distance),
        (vx + v[0] * along_b, vy + v[1] * along_b),
    )


# Kinds that still mean something once the wall is gone, because the
# residual reads the virtual-sharp pair (``_measured_line_ends``).
# A kind that is not here cannot move onto that pair.
_TRANSFERABLE = frozenset({
    'length', 'equal', 'length_ratio', 'length_difference',
    'horizontal', 'vertical', 'parallel', 'collinear', 'perpendicular',
    'angle',
    'equal_angle', 'equal_point_line_distance', 'midpoint',
    'symmetric', 'tangent', 'on_curve',
})

_BLOCKING_ORDER = (
    'vertical', 'horizontal', 'angle', 'parallel', 'collinear',
    'perpendicular',
    'length', 'equal', 'equal_angle', 'length_ratio', 'length_difference',
    'midpoint', 'symmetric', 'tangent', 'on_curve',
)


def _commit_fillet(
    sketch, corner, pa_xy, pb_xy, centre_xy, radius, start, sweep, name,
):
    _refuse_untransferable(sketch, corner, pa_xy, pb_xy)
    partner = _slot_partner(sketch, corner, pa_xy, pb_xy, centre_xy, radius)
    if partner is not None:
        return _merge_slot(
            sketch, corner, partner, pa_xy, pb_xy, start, sweep,
        )
    return _commit_new_fillet(
        sketch, corner, pa_xy, pb_xy, centre_xy, radius, start, sweep, name,
    )


def _commit_new_fillet(
    sketch, corner, pa_xy, pb_xy, centre_xy, radius, start, sweep, name,
):
    sharp = _virtual_sharp(sketch, corner)
    pa = _point_at(sketch, pa_xy, forbid=(sharp,))
    pb = _point_at(sketch, pb_xy, forbid=(sharp,))
    centre = _new_point(sketch, centre_xy)
    end_a = _new_point(sketch, pa_xy)
    end_b = _new_point(sketch, pb_xy)
    arc = sketch.arc(
        centre,
        Q_(radius, meter),
        Q_(start, radian),
        Q_(sweep, radian),
        name=name,
    )
    # Construction radii. perpendicular is first-order in the
    # trim-point error; on_curve alone leaves a squared residual
    # whose gradient vanishes at the root, and L-BFGS stops short
    # of the tangent point. These lines are not profile edges.
    radial_a = sketch.line(centre, pa)
    radial_b = sketch.line(centre, pb)
    sketch.construction(radial_a)
    sketch.construction(radial_b)
    gone = _finish_trim(sketch, corner, pa, pb, sharp)
    constraints = [
        sketch.coincident(pa, end_a),
        sketch.coincident(pb, end_b),
        sketch.radius(arc) == Q_(radius, meter),
    ]
    if not gone['a']:
        constraints.extend((
            sketch.tangent(corner.line_a, arc),
            sketch.perpendicular(radial_a, corner.line_a),
            sketch.on_curve(pa, corner.line_a),
        ))
    else:
        # The wall is gone. Tangency to its sharp-to-sharp support
        # keeps the arc against the virtual corner. The radius
        # dimension stays: this is one corner, not a slot end.
        constraints.append(sketch.tangent(corner.line_a, arc))
    if not gone['b']:
        constraints.extend((
            sketch.tangent(corner.line_b, arc),
            sketch.perpendicular(radial_b, corner.line_b),
            sketch.on_curve(pb, corner.line_b),
        ))
    else:
        constraints.append(sketch.tangent(corner.line_b, arc))
    sketch.constrain(*constraints)
    _drop_orphans(sketch, corner, keep=sharp)
    return arc


def _merge_slot(sketch, corner, partner, pa_xy, pb_xy, start, sweep):
    """Absorb this fillet into ``partner`` so the wall becomes one arc.

    The two centres are the same point. The consumed wall's tangency
    stays on that arc and reads the virtual sharps. The radius
    dimension is removed: tangency to the two remaining walls makes
    the diameter the distance between them.
    """
    arc, consumed_side = partner
    meeting = pa_xy if consumed_side == 'a' else pb_xy
    surviving_line = corner.line_b if consumed_side == 'a' else corner.line_a
    surviving_xy = pb_xy if consumed_side == 'a' else pa_xy
    centre = (arc.center.x, arc.center.y)
    union = _union_sweep(
        centre, arc.radius,
        arc.start_angle, arc.sweep_angle,
        start, sweep, meeting,
    )
    arc._set_angles(union[0], union[1])
    sharp = _virtual_sharp(sketch, corner)
    pa = _point_at(sketch, pa_xy, forbid=(sharp,))
    pb = _point_at(sketch, pb_xy, forbid=(sharp,))
    meeting_point = pa if consumed_side == 'a' else pb
    surviving_point = pb if consumed_side == 'a' else pa
    consumed = corner.line_a if consumed_side == 'a' else corner.line_b
    # The wall's ends before this trim. ``_finish_trim`` retargets
    # them, and a consumed wall then leaves the sketch.
    former_ends = (consumed.start, consumed.end)
    radial = sketch.line(arc.center, surviving_point)
    sketch.construction(radial)
    end = _new_point(sketch, surviving_xy)
    _finish_trim(sketch, corner, pa, pb, sharp)
    sketch.constrain(
        sketch.coincident(surviving_point, end),
        sketch.tangent(surviving_line, arc),
        sketch.perpendicular(radial, surviving_line),
        sketch.on_curve(surviving_point, surviving_line),
    )
    _drop_radius(sketch, arc)
    _drop_meeting(sketch, arc, meeting_point, former_ends=former_ends)
    _drop_orphans(sketch, corner, keep=sharp)
    return arc


def _slot_partner(sketch, corner, pa_xy, pb_xy, centre_xy, radius):
    """The arc this fillet joins, or None when the wall is not a slot.

    A wall that already ends on an arc of a different circle cannot
    become one arc. That refusal names the constraint the wall is
    carrying. A wall with no such constraint keeps two arcs.
    """
    partner = None
    for side, landing in (('a', pa_xy), ('b', pb_xy)):
        if not _side_consumed(corner, side, landing):
            continue
        arc = _arc_touching(sketch, landing)
        if arc is None:
            continue
        if not _same_circle(arc, centre_xy, radius):
            if _blocking_kind(sketch, _side_line(corner, side)) is not None:
                _refuse_blocked(sketch, _side_line(corner, side))
            continue
        partner = (arc, side)
    return partner


def _refuse_untransferable(sketch, corner, pa_xy, pb_xy):
    for side, landing in (('a', pa_xy), ('b', pb_xy)):
        if not _side_consumed(corner, side, landing):
            continue
        line = _side_line(corner, side)
        for expr in sketch._constraints:
            if _mentions(expr, line) and expr.kind not in _TRANSFERABLE:
                _refuse_blocked(sketch, line, kind=expr.kind)


def _refuse_blocked(sketch, line, kind=None):
    if kind is None:
        kind = _blocking_kind(sketch, line)
    raise SketchCornerError(
        f"Line '{line.name}' cannot be consumed; "
        f"{kind} on '{line.name}' blocks one arc.",
        'blocked',
    )


def _blocking_kind(sketch, line):
    found = [
        expr.kind for expr in sketch._constraints if _mentions(expr, line)
    ]
    for kind in _BLOCKING_ORDER:
        if kind in found:
            return kind
    return found[0] if found else None


def _side_line(corner, side):
    return corner.line_a if side == 'a' else corner.line_b


def _side_consumed(corner, side, landing) -> bool:
    line = _side_line(corner, side)
    move = corner.move_a if side == 'a' else corner.move_b
    far = line.end if move == 'start' else line.start
    return _hypot(far.x - landing[0], far.y - landing[1]) <= POINT_MATCH_M


def _arc_touching(sketch, xy):
    for arc in sketch._arcs.values():
        if _near_xy(arc.start_point, xy) or _near_xy(arc.end_point, xy):
            return arc
    return None


def _near_xy(point, xy) -> bool:
    return _hypot(point.x - xy[0], point.y - xy[1]) <= POINT_MATCH_M


def _same_circle(arc, centre_xy, radius) -> bool:
    return (
        abs(arc.radius - radius) <= POINT_MATCH_M
        and _hypot(arc.center.x - centre_xy[0], arc.center.y - centre_xy[1])
        <= POINT_MATCH_M
    )


def _union_sweep(centre, radius, old_start, old_sweep, new_start, new_sweep, meeting):
    """Start and sweep of one arc through both free ends and ``meeting``."""
    ends = (
        old_start,
        old_start + old_sweep,
        new_start,
        new_start + new_sweep,
    )
    free = [angle for angle in ends if not _angle_hits(centre, radius, angle, meeting)]
    if len(free) != 2:
        raise SketchCornerError(
            'Those fillets do not share a centre, so they have no single arc.',
            'blocked',
        )
    start, other = free
    sweep = (other - start) % (2.0 * math.pi)
    if sweep == 0.0:
        sweep = 2.0 * math.pi
    meeting_angle = math.atan2(meeting[1] - centre[1], meeting[0] - centre[0])
    if not _on_sweep(meeting_angle, start, sweep):
        sweep -= 2.0 * math.pi
    return start, sweep


def _angle_hits(centre, radius, angle, xy) -> bool:
    px = centre[0] + radius * math.cos(angle)
    py = centre[1] + radius * math.sin(angle)
    return _hypot(px - xy[0], py - xy[1]) <= POINT_MATCH_M


def _drop_radius(sketch, arc) -> None:
    sketch._constraints[:] = [
        expr for expr in sketch._constraints
        if not (expr.kind == 'radius' and _mentions(expr, arc))
    ]


def _drop_meeting(sketch, arc, meeting_point, former_ends=()) -> None:
    """Drop the radial that used to end on the consumed wall.

    The points that go with it are the ones this merge orphaned:
    the meeting, that radial's ends, the points the meeting
    constraints name, and the consumed wall's former trim points.
    A free point elsewhere was not touched, so it stays. The same
    limit is what ``_drop_orphans`` applies with ``_was_corner_point``.
    """
    centre = arc.center
    radials = []
    for line in list(sketch._lines.values()):
        if not _is_construction_line(sketch, line):
            continue
        if centre not in (line.start, line.end):
            continue
        other = line.end if line.start is centre else line.start
        if other is meeting_point:
            radials.append(line)
    orphaned = _points_this_merge_orphaned(
        sketch, radials, meeting_point, former_ends,
    )
    for line in radials:
        _forget_line(sketch, line)
    sketch._constraints[:] = [
        expr for expr in sketch._constraints
        if not _mentions(expr, meeting_point)
    ]
    for point in orphaned:
        if point is sketch._origin or point is centre:
            continue
        if not _point_still_needed(sketch, point):
            _forget_point(sketch, point)


def _points_this_merge_orphaned(sketch, radials, meeting_point, former_ends):
    """Points the merge touched, not every unused point in the sketch."""
    found = []
    seen = set()

    def take(point) -> None:
        if not isinstance(point, SketchPoint):
            return
        if id(point) in seen:
            return
        seen.add(id(point))
        found.append(point)

    take(meeting_point)
    for point in former_ends:
        take(point)
    for line in radials:
        take(line.start)
        take(line.end)
        for expr in sketch._constraints:
            if not _mentions(expr, line):
                continue
            take(expr.lhs)
            take(expr.rhs)
            for value in expr.params.values():
                take(value)
    for expr in sketch._constraints:
        if not _mentions(expr, meeting_point):
            continue
        take(expr.lhs)
        take(expr.rhs)
        for value in expr.params.values():
            take(value)
    return found


def _is_construction_line(sketch, line) -> bool:
    return any(
        wrapper.underlying is line
        for wrapper in sketch._constructions.values()
    )


def _forget_line(sketch, line) -> None:
    wrappers = [
        entity for entity in sketch._constructions.values()
        if entity.underlying is line
    ]
    for wrapper in wrappers:
        sketch._constructions.pop(wrapper.name, None)
        _forget_color(wrapper)
    if sketch._lines.get(line.name) is line:
        del sketch._lines[line.name]
    _forget_color(line)
    removed = {id(line), *(id(wrapper) for wrapper in wrappers)}
    sketch._entities = [
        entity for entity in sketch._entities if id(entity) not in removed
    ]
    sketch._constraints[:] = [
        expr for expr in sketch._constraints
        if not any(_mentions(expr, item) for item in (line, *wrappers))
    ]


def _commit_chamfer(sketch, corner, pa_xy, pb_xy, name):
    _refuse_untransferable(sketch, corner, pa_xy, pb_xy)
    sharp = _virtual_sharp(sketch, corner)
    pa = _point_at(sketch, pa_xy, forbid=(sharp,))
    pb = _point_at(sketch, pb_xy, forbid=(sharp,))
    chamfer = sketch.line(pa, pb, name=name)
    gone = _finish_trim(sketch, corner, pa, pb, sharp)
    constraints = []
    if not gone['a']:
        constraints.append(sketch.on_curve(pa, corner.line_a))
        constraints.append(
            sketch.distance(sharp, pa) == Q_(_span(sharp, pa), meter))
    if not gone['b']:
        constraints.append(sketch.on_curve(pb, corner.line_b))
        constraints.append(
            sketch.distance(sharp, pb) == Q_(_span(sharp, pb), meter))
    if constraints:
        sketch.constrain(*constraints)
    _drop_orphans(sketch, corner, keep=sharp)
    return chamfer


def _new_point(sketch, xy) -> SketchPoint:
    return sketch.point(Q_(xy[0], meter), Q_(xy[1], meter))


def _point_at(sketch, xy, forbid=()) -> SketchPoint:
    """The point already at ``xy``, or a new one.

    A trim that consumes a wall lands on the neighbour's endpoint.
    Reusing that point lets the arc or chamfer meet the neighbour.
    The virtual sharp is forbidden, so the trim never becomes the
    sharp.
    """
    banned = {id(point) for point in forbid}
    best = None
    best_d = POINT_MATCH_M
    for point in sketch._points.values():
        if id(point) in banned:
            continue
        dist = _hypot(point.x - xy[0], point.y - xy[1])
        if dist <= best_d and (best is None or dist < best_d):
            best = point
            best_d = dist
    if best is not None:
        return best
    return _new_point(sketch, xy)


def _span(a, b) -> float:
    return _hypot(a.x - b.x, a.y - b.y)


def _virtual_sharp(sketch, corner: _Corner) -> SketchPoint:
    """The corner point, kept. A crossing with no point there mints one."""
    for line in (corner.line_a, corner.line_b):
        for point in (line.start, line.end):
            if _hypot(point.x - corner.vertex[0], point.y - corner.vertex[1]) <= POINT_MATCH_M:
                return point
    return _new_point(sketch, corner.vertex)


def _remember_extent(line: SketchLine, which: str, sharp: SketchPoint) -> None:
    """Length on this wall measures to the virtual sharp at ``which`` end."""
    if which == 'start':
        line._extent_start = sharp
    else:
        line._extent_end = sharp


def _mark_construction_point(sketch, point: SketchPoint):
    for wrapper in sketch._constructions.values():
        if wrapper.underlying is point:
            return wrapper
    return sketch.construction(point)


def _finish_trim(sketch, corner: _Corner, pa, pb, sharp) -> dict:
    """Retarget the walls, record the sharp, and drop a consumed wall."""
    _retarget(corner.line_a, corner.move_a, pa)
    _retarget(corner.line_b, corner.move_b, pb)
    _remember_extent(corner.line_a, corner.move_a, sharp)
    _remember_extent(corner.line_b, corner.move_b, sharp)
    _mark_construction_point(sketch, sharp)
    return {
        'a': _drop_if_zero(sketch, corner.line_a),
        'b': _drop_if_zero(sketch, corner.line_b),
    }


def _drop_if_zero(sketch, line: SketchLine) -> bool:
    """Remove a wall the trim consumed. Its constraints measure the sharps."""
    if _span(line.start, line.end) > POINT_MATCH_M:
        return False
    wrappers = [
        entity for entity in sketch._constructions.values()
        if entity.underlying is line
    ]
    for wrapper in wrappers:
        sketch._constructions.pop(wrapper.name, None)
        _forget_color(wrapper)
    if sketch._lines.get(line.name) is line:
        del sketch._lines[line.name]
    _forget_color(line)
    removed = {id(line), *(id(wrapper) for wrapper in wrappers)}
    sketch._entities = [
        entity for entity in sketch._entities if id(entity) not in removed
    ]
    kept = []
    for expr in sketch._constraints:
        if any(_mentions(expr, item) for item in (line, *wrappers)):
            if expr.kind in _TRANSFERABLE:
                kept.append(expr)
            continue
        kept.append(expr)
    sketch._constraints[:] = kept
    return True


def _retarget(line: SketchLine, which: str, point: SketchPoint) -> None:
    if which == 'start':
        line._start = point
    else:
        line._end = point


def _drop_orphans(sketch, corner: _Corner, keep: SketchPoint) -> None:
    seen = set()
    for line in (corner.line_a, corner.line_b):
        if sketch._lines.get(line.name) is not line:
            continue
        for point in (line.start, line.end):
            seen.add(id(point))
    for point in list(sketch._points.values()):
        if point is keep or id(point) in seen:
            continue
        if point is sketch._origin:
            continue
        if _point_still_needed(sketch, point):
            continue
        # Only the corner we just left behind: a point that neither
        # line uses anymore and that no remaining entity uses.
        if _was_corner_point(point, corner):
            _forget_point(sketch, point)


def _was_corner_point(point, corner: _Corner) -> bool:
    return _hypot(point.x - corner.vertex[0], point.y - corner.vertex[1]) <= POINT_MATCH_M


# ── profile measure ───────────────────────────────────────────────────────────


def _construction_ids(sketch) -> set:
    return {
        id(wrapper.underlying)
        for wrapper in getattr(sketch, '_constructions', {}).values()
    }


def _key(xy) -> tuple:
    return (
        round(xy[0] / POINT_MATCH_M) * POINT_MATCH_M,
        round(xy[1] / POINT_MATCH_M) * POINT_MATCH_M,
    )


def _walk_cycle(edges: list) -> Optional[list]:
    adjacency: dict = {}
    for index, edge in enumerate(edges):
        k0, k1 = _key(edge.p0), _key(edge.p1)
        if k0 == k1:
            return None
        adjacency.setdefault(k0, []).append((index, 0))
        adjacency.setdefault(k1, []).append((index, 1))
    if any(len(neigh) != 2 for neigh in adjacency.values()):
        return None
    start = min(adjacency)
    index, end = min(adjacency[start])
    loop = []
    visited = set()
    key = start
    while index not in visited:
        edge = edges[index]
        visited.add(index)
        if end == 0:
            loop.append(edge)
            key = _key(edge.p1)
        else:
            loop.append(edge.reversed())
            key = _key(edge.p0)
        nxt = None
        for cand_index, cand_end in adjacency[key]:
            if cand_index in visited:
                continue
            nxt = (cand_index, cand_end)
            break
        if nxt is None:
            break
        index, end = nxt
    if len(visited) != len(edges) or key != start:
        return None
    return loop


def _signed_area(loop: list) -> float:
    area = 0.0
    for edge in loop:
        x1, y1 = edge.p0
        x2, y2 = edge.p1
        if edge.kind == 'line':
            area += 0.5 * (x1 * y2 - x2 * y1)
            continue
        theta0 = edge.start
        theta1 = edge.start + edge.sweep
        cx, cy = edge.center
        radius = edge.radius
        area += 0.5 * radius * (
            cx * (math.sin(theta1) - math.sin(theta0))
            - cy * (math.cos(theta1) - math.cos(theta0))
            + radius * edge.sweep
        )
    return area


def _edge_distance(edge: ProfileEdge, x: float, y: float) -> float:
    if edge.kind == 'line':
        return _segment_distance(edge.p0, edge.p1, x, y)
    cx, cy = edge.center
    radius = edge.radius
    ang = math.atan2(y - cy, x - cx)
    if _on_sweep(ang, edge.start, edge.sweep):
        return abs(_hypot(x - cx, y - cy) - radius)
    return min(
        _hypot(x - edge.p0[0], y - edge.p0[1]),
        _hypot(x - edge.p1[0], y - edge.p1[1]),
    )


def _segment_distance(p0, p1, x, y) -> float:
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    span2 = dx * dx + dy * dy
    if span2 < 1e-24:
        return _hypot(x - p0[0], y - p0[1])
    t = ((x - p0[0]) * dx + (y - p0[1]) * dy) / span2
    t = max(0.0, min(1.0, t))
    return _hypot(x - (p0[0] + t * dx), y - (p0[1] + t * dy))


def _on_sweep(theta: float, start: float, sweep: float) -> bool:
    if sweep >= 0.0:
        delta = (theta - start) % (2.0 * math.pi)
        return delta <= sweep + 1e-9
    delta = (start - theta) % (2.0 * math.pi)
    return delta <= -sweep + 1e-9


def _even_odd(loop: list, x: float, y: float) -> bool:
    hits = 0
    for edge in loop:
        if edge.kind == 'line':
            if _ray_hits_segment(x, y, edge.p0, edge.p1):
                hits += 1
        else:
            hits += _ray_hits_arc(x, y, edge)
    return (hits % 2) == 1


def _ray_hits_segment(x, y, p0, p1) -> bool:
    x1, y1 = p0
    x2, y2 = p1
    if (y1 > y) == (y2 > y):
        return False
    t = (y - y1) / (y2 - y1)
    return (x1 + t * (x2 - x1)) > x


def _ray_hits_arc(x, y, edge: ProfileEdge) -> int:
    cx, cy = edge.center
    radius = edge.radius
    dy = y - cy
    if abs(dy) > radius:
        return 0
    disc = radius * radius - dy * dy
    if disc < 0.0:
        return 0
    root = math.sqrt(max(0.0, disc))
    count = 0
    for xhit in (cx - root, cx + root):
        if xhit <= x:
            continue
        ang = math.atan2(y - cy, xhit - cx)
        if _on_sweep(ang, edge.start, edge.sweep):
            count += 1
    return count
