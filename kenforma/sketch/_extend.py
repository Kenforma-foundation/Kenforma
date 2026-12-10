"""
kenforma.sketch._extend
=======================
Extend a sketch line or arc to the nearest boundary. Pure geometry.
Line boundaries are the infinite supporting line. Arc boundaries are
the finite arc. Circle boundaries are the whole circle. A co-circular
arc stops growth at its nearer end. ``already_meeting`` for a line is
the finite segment, not that infinite line.
"""

from __future__ import annotations

import math

from dataclasses import dataclass

from kenforma.solver.config import SolverConfig
from kenforma.units import Q_, meter, radian

from kenforma.sketch._base import ConstraintExpr
from kenforma.sketch._entities_curve import (
    SketchCircle, SketchCurve, SketchEllipse, SketchPolyline,
)
from kenforma.sketch._entities_geom import SketchArc, SketchLine
from kenforma.sketch._fates import (
    UNREPORTED, ConstraintFate, known_kind, mentions, substitute,
)
from kenforma.sketch._trim import (
    POINT_MATCH_M, _MIN_PIECE_M, _PARALLEL_SINE, _TWO_PI,
    _arc_param, _dead_constraint, _forget_point, _line_circle_ts,
    _line_ends, _param, _pick_xy, _point_for, _point_on,
    _order_stores, _point_still_needed, _require_in_sketch, _snapshot,
    _span_length, _splice, _restore, _wrappers_of,
)

# ``SolverConfig.tol``, in metres. Not a second literal. A centre gap
# or a radius gap inside this, past ``POINT_MATCH_M``, is still one
# circle (solver noise). A wider gap is concentric.
_SOLVER_LENGTH_M = SolverConfig.__dataclass_fields__['tol'].default


_FULL_CIRCLE_MARGIN_RAD = 1e-3


class ExtendError(ValueError):
    """An extend that cannot be planned or applied."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code
        self.error_code = code


NO_END = "A circle has no end to extend."
UNSUPPORTED = "That curve can't be extended."
PARALLEL = "Those lines are parallel, so this one can't extend to the other."
NO_LINE = "That line doesn't reach anything to extend to."
NO_ARC = "That arc doesn't reach anything to extend to."
ALREADY = "That end already meets the other curve."
FULL_CIRCLE = "That extend would close the arc into a circle."
NO_LENGTH = "That edit would leave a curve with no length."
NAME_COLLISION = "That name is already used, so nothing was changed."


@dataclass(frozen=True)
class ExtendPlan:
    """What :meth:`Sketch.extend` will do. Planning does not write."""

    removed: object
    grow_start: bool
    hit: tuple
    boundary: object
    fates: tuple


def plan_extend(sketch, target, pick) -> ExtendPlan:
    """Describe an extend. The sketch is unchanged."""
    _require_in_sketch(sketch, target)
    if isinstance(target, SketchCircle):
        _fail(NO_END, 'no_end')
    if isinstance(target, (SketchEllipse, SketchPolyline, SketchCurve)):
        _fail(UNSUPPORTED, 'unsupported_kind')
    if isinstance(target, SketchLine):
        return _plan_line(sketch, target, pick)
    if isinstance(target, SketchArc):
        return _plan_arc(sketch, target, pick)
    _fail(UNSUPPORTED, 'unsupported_kind')


def apply_extend(sketch, target, pick):
    """Apply :func:`plan_extend` and return the new entity."""
    plan = plan_extend(sketch, target, pick)
    snapshot = _snapshot(sketch)
    try:
        created = _apply(sketch, plan)
    except Exception:
        _restore(sketch, snapshot)
        raise
    return created


def _plan_line(sketch, line: SketchLine, pick) -> ExtendPlan:
    xy = _pick_xy(pick)
    start, end = _line_ends(line)
    length = _span_length(start, end)
    if length < _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    t_pick = _param(xy, start, end)
    if t_pick is None:
        _fail(NO_LENGTH, 'no_length')
    grow_start = t_pick < 0.5
    end_xy = start if grow_start else end
    end_point = line.start if grow_start else line.end
    boundaries = _boundaries(sketch, line)
    if _already(end_xy, boundaries):
        _fail(ALREADY, 'already_meeting')
    hit = _nearest_line_hit(start, end, length, grow_start, boundaries)
    if hit is None:
        if _any_parallel(start, end, boundaries):
            _fail(PARALLEL, 'parallel')
        _fail(NO_LINE, 'no_intersection')
    _reject_unknown(sketch, line)
    fates = _extend_fates(sketch, line, end_point)
    return ExtendPlan(
        removed=line,
        grow_start=grow_start,
        hit=hit[0],
        boundary=hit[1],
        fates=tuple(fates),
    )


def _plan_arc(sketch, arc: SketchArc, pick) -> ExtendPlan:
    xy = _pick_xy(pick)
    centre = (arc.center.x, arc.center.y)
    radius = float(arc.radius)
    start = float(arc.start_angle)
    sweep = float(arc.sweep_angle)
    if radius < _MIN_PIECE_M or abs(sweep) < _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    t_pick = _arc_param(
        math.atan2(xy[1] - centre[1], xy[0] - centre[0]), start, sweep,
    )
    if t_pick is None:
        t_pick = 0.0 if _toward_start(xy, centre, start, sweep) else 1.0
    grow_start = t_pick < 0.5
    end_angle = start if grow_start else start + sweep
    end_xy = (
        centre[0] + radius * math.cos(end_angle),
        centre[1] + radius * math.sin(end_angle),
    )
    boundaries = _boundaries(sketch, arc)
    if _already(end_xy, boundaries):
        _fail(ALREADY, 'already_meeting')
    hit = _nearest_arc_hit(centre, radius, start, sweep, grow_start, boundaries)
    if hit is None:
        _fail(NO_ARC, 'no_intersection')
    delta, boundary, new_start, new_sweep = hit
    if abs(new_sweep) >= _TWO_PI - _FULL_CIRCLE_MARGIN_RAD:
        _fail(FULL_CIRCLE, 'full_circle')
    _reject_unknown(sketch, arc)
    return ExtendPlan(
        removed=arc,
        grow_start=grow_start,
        hit=(new_start, new_sweep),
        boundary=boundary,
        fates=tuple(_extend_fates(sketch, arc, None)),
    )


def _apply(sketch, plan: ExtendPlan):
    from kenforma.sketch._trim import _drop_stores

    original = list(sketch._entities)
    removed = plan.removed
    wrappers = _wrappers_of(sketch, removed)
    # The replacement keeps the name, so the colour index stays.
    _drop_stores(sketch, {removed, *wrappers})
    sketch._entities = [
        entity for entity in sketch._entities
        if entity is not removed and entity not in wrappers
    ]
    if isinstance(removed, SketchLine):
        created = _build_line(sketch, removed, plan)
        moved = removed.start if plan.grow_start else removed.end
    else:
        created = _build_arc(sketch, removed, plan)
        moved = None
    wrapper_pairs = []
    for wrapper in wrappers:
        born = sketch.construction(created, name=wrapper.name)
        wrapper_pairs.append((wrapper, [born]))
    _splice(sketch, original, removed, [created], wrapper_pairs)
    _order_stores(sketch)
    _commit(sketch, removed, created, plan, wrapper_pairs)
    if _dead_constraint(sketch) is not None:
        _fail(UNREPORTED, 'unreported_constraint')
    if moved is not None and not _point_still_needed(sketch, moved):
        _forget_point(sketch, moved)
    return created


def _build_line(sketch, line: SketchLine, plan: ExtendPlan):
    hit = plan.hit
    boundary = plan.boundary
    reused = _point_for(sketch, hit, prefer=_boundary_points(boundary), forbid=())
    if plan.grow_start:
        start, end = reused, line.end
    else:
        start, end = line.start, reused
    if math.hypot(end.x - start.x, end.y - start.y) < _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    return sketch.line(start, end, name=line.name)


def _build_arc(sketch, arc: SketchArc, plan: ExtendPlan):
    new_start, new_sweep = plan.hit
    return sketch.arc(
        arc.center,
        Q_(float(arc.radius), meter),
        Q_(new_start, radian),
        Q_(new_sweep, radian),
        name=arc.name,
    )


def _tie_expr(point, boundary):
    """``on_curve`` for a new line end, or None when the tie is redundant."""
    if boundary is None or point is None:
        return None
    if isinstance(boundary, SketchLine):
        if point is boundary.start or point is boundary.end:
            return None
    centre = getattr(boundary, 'center', None)
    if centre is point:
        return None
    return ConstraintExpr(kind='on_curve', lhs=point, rhs=boundary)


def _boundary_points(boundary):
    if isinstance(boundary, SketchLine):
        return [boundary.start, boundary.end]
    return []


def _boundaries(sketch, target):
    found = []
    for line in sketch._lines.values():
        if line is not target:
            found.append(line)
    for arc in sketch._arcs.values():
        if arc is not target:
            found.append(arc)
    for circle in sketch._circles.values():
        if circle is not target:
            found.append(circle)
    return found


def _already(xy, boundaries) -> bool:
    for other in boundaries:
        if _on_boundary(xy, other):
            return True
    return False


def _on_boundary(xy, other) -> bool:
    if isinstance(other, SketchLine):
        # The infinite line is the hit. Meeting is the finite segment:
        # a collinear piece the extension does not reach is not a stop.
        return _on_segment(xy, *_line_ends(other))
    centre = (other.center.x, other.center.y)
    radius = float(other.radius)
    if abs(math.hypot(xy[0] - centre[0], xy[1] - centre[1]) - radius) > POINT_MATCH_M:
        return False
    if isinstance(other, SketchCircle):
        return True
    angle = math.atan2(xy[1] - centre[1], xy[0] - centre[0])
    t = _arc_param(angle, float(other.start_angle), float(other.sweep_angle))
    if t is None:
        return False
    # Membership in metres, not a fraction of the sweep.
    scale = abs(float(other.sweep_angle)) * radius
    tol = POINT_MATCH_M / max(scale, _MIN_PIECE_M)
    return -tol <= t <= 1.0 + tol


def _nearest_line_hit(start, end, length, grow_start, boundaries):
    best = None
    best_dist = math.inf
    for other in boundaries:
        for uv in _line_hits_on(start, end, other):
            t = _param(uv, start, end)
            if t is None:
                continue
            if grow_start:
                if t >= -POINT_MATCH_M / max(length, _MIN_PIECE_M):
                    continue
                dist = -t * length
            else:
                if t <= 1.0 + POINT_MATCH_M / max(length, _MIN_PIECE_M):
                    continue
                dist = (t - 1.0) * length
            if dist <= POINT_MATCH_M:
                continue
            if dist < best_dist:
                best_dist = dist
                best = (uv, other)
    return best


def _line_hits_on(start, end, other):
    if isinstance(other, SketchLine):
        t = _infinite_t(start, end, *_line_ends(other))
        if t == 'parallel' or t is None:
            return []
        return [_point_on(start, end, t)]
    centre = (other.center.x, other.center.y)
    radius = float(other.radius)
    ts = _line_circle_ts(start, end, centre, radius)
    hits = []
    for t in ts:
        uv = _point_on(start, end, t)
        if isinstance(other, SketchArc) and not _on_boundary(uv, other):
            continue
        hits.append(uv)
    return hits


def _any_parallel(start, end, boundaries) -> bool:
    for other in boundaries:
        if isinstance(other, SketchLine):
            if _infinite_t(start, end, *_line_ends(other)) == 'parallel':
                return True
    return False


def _infinite_t(a0, a1, b0, b1):
    dx, dy = a1[0] - a0[0], a1[1] - a0[1]
    ex, ey = b1[0] - b0[0], b1[1] - b0[1]
    cross = dx * ey - dy * ex
    scale = math.hypot(dx, dy) * math.hypot(ex, ey)
    if scale < _MIN_PIECE_M or abs(cross) <= _PARALLEL_SINE * scale:
        return 'parallel'
    wx, wy = b0[0] - a0[0], b0[1] - a0[1]
    return (wx * ey - wy * ex) / cross


def _on_segment(xy, start, end) -> bool:
    t = _param(xy, start, end)
    if t is None:
        return math.hypot(xy[0] - start[0], xy[1] - start[1]) <= POINT_MATCH_M
    t = min(1.0, max(0.0, t))
    foot = _point_on(start, end, t)
    return math.hypot(xy[0] - foot[0], xy[1] - foot[1]) <= POINT_MATCH_M


def _nearest_arc_hit(centre, radius, start, sweep, grow_start, boundaries):
    best = None
    best_delta = math.inf
    for other in boundaries:
        for angle in _arc_hit_angles(centre, radius, other):
            delta = _growth_delta(angle, start, sweep, grow_start, radius)
            if delta is None:
                continue
            if delta < best_delta:
                best_delta = delta
                if grow_start:
                    new_start = start - math.copysign(delta, sweep)
                    new_sweep = sweep + math.copysign(delta, sweep)
                else:
                    new_start = start
                    new_sweep = sweep + math.copysign(delta, sweep)
                best = (delta, other, new_start, new_sweep)
    return best


def _arc_hit_angles(centre, radius, other):
    if isinstance(other, SketchLine):
        start, end = _line_ends(other)
        # Intersections of the circle with the infinite line.
        ts = _line_circle_ts(start, end, centre, radius)
        angles = []
        for t in ts:
            uv = _point_on(start, end, t)
            angles.append(math.atan2(uv[1] - centre[1], uv[0] - centre[0]))
        return angles
    if isinstance(other, SketchArc) and _same_circle(centre, radius, other):
        # Coincident circles have no crossing. The other arc's ends
        # are the stops, so this one does not grow across it.
        start = float(other.start_angle)
        return [start, start + float(other.sweep_angle)]
    other_c = (other.center.x, other.center.y)
    other_r = float(other.radius)
    from kenforma.sketch._trim import _circle_circle_uvs
    angles = []
    for uv in _circle_circle_uvs(centre, radius, other_c, other_r):
        if isinstance(other, SketchArc) and not _on_boundary(uv, other):
            continue
        angles.append(math.atan2(uv[1] - centre[1], uv[0] - centre[0]))
    return angles


def _same_circle(centre, radius, other) -> bool:
    """True when the two arcs are one circle up to solver noise.

    Centre distance within ``max(POINT_MATCH_M, _SOLVER_LENGTH_M)`` and
    a radius gap no larger than ``max(POINT_MATCH_M, 1e-9·r,
    _SOLVER_LENGTH_M)`` are co-circular, so an extend stops at the
    sibling's end. A wider gap is concentric: the arcs do not meet,
    and this returns False.
    """
    other_c = (other.center.x, other.center.y)
    centre_tol = max(POINT_MATCH_M, _SOLVER_LENGTH_M)
    if math.hypot(centre[0] - other_c[0], centre[1] - other_c[1]) > centre_tol:
        return False
    other_r = float(other.radius)
    delta = abs(float(radius) - other_r)
    span = max(abs(float(radius)), abs(other_r), _MIN_PIECE_M)
    return delta <= max(POINT_MATCH_M, 1e-9 * span, _SOLVER_LENGTH_M)


def _growth_delta(angle, start, sweep, grow_start, radius):
    """Radians to travel from the grown end to ``angle``, or None.

    A step shorter than ``POINT_MATCH_M`` along the arc is not growth.
    """
    if sweep >= 0.0:
        if grow_start:
            # Backward: decreasing from start, so angle is before start.
            delta = _ccw_back(angle, start)
        else:
            delta = _ccw_forward(start + sweep, angle)
    else:
        if grow_start:
            delta = _ccw_forward(start, angle)
        else:
            delta = _ccw_back(angle, start + sweep)
    floor = POINT_MATCH_M / max(float(radius), _MIN_PIECE_M)
    if delta <= floor or delta >= _TWO_PI - 1e-9:
        return None
    return delta


def _ccw_forward(a0, a1) -> float:
    return (a1 - a0) % _TWO_PI


def _ccw_back(angle, origin) -> float:
    """Positive clockwise travel from ``origin`` to ``angle``."""
    return (origin - angle) % _TWO_PI


def _toward_start(xy, centre, start, sweep) -> bool:
    angle = math.atan2(xy[1] - centre[1], xy[0] - centre[0])
    to_start = abs((angle - start + math.pi) % _TWO_PI - math.pi)
    to_end = abs((angle - (start + sweep) + math.pi) % _TWO_PI - math.pi)
    return to_start <= to_end


def _extend_fates(sketch, target, moved):
    from kenforma.sketch._split import _wrapper_mention

    fates = []
    for expr in sketch._constraints:
        on_target = mentions(expr, target) or _wrapper_mention(sketch, expr, target)
        on_moved = moved is not None and mentions(expr, moved)
        if not on_target and not on_moved:
            fates.append(ConstraintFate(expr.kind, 'kept', expr, (expr,)))
            continue
        if not known_kind(expr.kind):
            _fail(UNREPORTED, 'unreported_constraint')
        if on_moved and not on_target and expr.kind == 'symmetric':
            # The point operand stays on the old end. ``reanchored``
            # would rename a line this constraint does not name.
            fates.append(ConstraintFate(
                expr.kind, 'kept_on_old_end', expr, (expr,)))
            continue
        if on_moved and expr.kind in {
            'fixed_point', 'coincident', 'merge', 'distance', 'midpoint',
            'on_curve',
            'horizontally_symmetric', 'vertically_symmetric', 'above', 'left_of',
        }:
            fates.append(ConstraintFate(expr.kind, 'kept_on_old_end', expr, (expr,)))
            continue
        if expr.kind == 'distance' and on_target and not on_moved:
            fates.append(ConstraintFate(expr.kind, 'dropped', expr, ()))
            continue
        if expr.kind in {
            'length', 'path_length', 'arc_length',
            'length_ratio', 'length_difference',
            'equal_curve_length',
        }:
            fates.append(ConstraintFate(expr.kind, 'dropped', expr, ()))
            continue
        if expr.kind in {'equal', 'midpoint'} and isinstance(target, SketchLine):
            fates.append(ConstraintFate(expr.kind, 'dropped', expr, ()))
            continue
        if expr.kind in {'taller', 'centered'} and isinstance(target, SketchLine):
            fates.append(ConstraintFate(expr.kind, 'dropped', expr, ()))
            continue
        if expr.kind == 'on_curve':
            fates.append(ConstraintFate(expr.kind, 'followed', expr, ()))
            continue
        fates.append(ConstraintFate(expr.kind, 'reanchored', expr, ()))
    if isinstance(target, SketchLine):
        fates.append(ConstraintFate('on_curve', 'added', None, ()))
    return fates


def _commit(sketch, removed, created, plan, wrapper_pairs) -> None:
    written = []
    out = []
    moved = None
    if isinstance(removed, SketchLine):
        moved = removed.start if plan.grow_start else removed.end
    for fate in plan.fates:
        if fate.action == 'added' and fate.source is None:
            continue
        expr = fate.source
        if expr is None:
            continue
        if fate.action in {'kept', 'kept_on_old_end'}:
            written.append(expr)
            out.append(ConstraintFate(fate.kind, fate.action, expr, (expr,)))
            continue
        if fate.action == 'dropped':
            out.append(ConstraintFate(fate.kind, 'dropped', expr, ()))
            continue
        updated = substitute(expr, removed, created)
        for old, born in wrapper_pairs:
            if born:
                updated = substitute(updated, old, born[0])
        written.append(updated)
        out.append(ConstraintFate(fate.kind, fate.action, expr, (updated,)))
    if isinstance(removed, SketchLine):
        new_end = created.start if plan.grow_start else created.end
        tie = None if new_end is moved else _tie_expr(new_end, plan.boundary)
        if tie is not None and not any(
            item.kind == 'on_curve' and mentions(item, new_end)
            and mentions(item, plan.boundary)
            for item in written
        ):
            written.append(tie)
            out.append(ConstraintFate('on_curve', 'added', None, (tie,)))
    sketch._constraints[:] = written
    sketch.constraint_report = tuple(out)


def _reject_unknown(sketch, target) -> None:
    from kenforma.sketch._split import _wrapper_mention

    for expr in sketch._constraints:
        named = mentions(expr, target) or _wrapper_mention(sketch, expr, target)
        if named and not known_kind(expr.kind):
            _fail(UNREPORTED, 'unreported_constraint')


def _fail(message: str, code: str) -> None:
    raise ExtendError(message, code=code)
