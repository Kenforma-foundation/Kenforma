"""
kenforma.sketch._split
======================
Split a sketch line, arc, or circle at a point. Pure geometry: no Qt.
``plan_split`` does not modify the sketch. ``Sketch.split`` applies
the plan and restores the sketch if apply raises.
"""

from __future__ import annotations

import math

from dataclasses import dataclass

from kenforma.units import Q_, meter, radian

from kenforma.sketch._base import ConstraintExpr
from kenforma.sketch._entities_curve import SketchCircle
from kenforma.sketch._entities_geom import (
    SketchArc, SketchLine, SketchPoint,
)
from kenforma.sketch._fates import (
    UNREPORTED, ConstraintFate, _ARC_ON_KEEPER, _LINE_ORIENTATION,
    _POINT_KINDS, known_kind, length_quantity, mentions, substitute,
)
from kenforma.sketch._trim import (
    POINT_MATCH_M, _MIN_PIECE_M, _TWO_PI, _arc_param, _arc_t_at,
    _dead_constraint, _forget_color, _line_ends, _order_stores, _param,
    _peek_free, _pick_xy, _piece_dest, _point_for, _point_on,
    _require_in_sketch, _snapshot, _span_length, _splice, _restore,
    _wrap_2pi, _wrappers_of,
)


class SplitError(ValueError):
    """A split that cannot be planned or applied."""

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code
        self.error_code = code


NOT_INTERIOR = "That click is on an end, not a point to split at."
NOT_ON_CURVE = "That click isn't on the curve."
NEEDS_SECOND = "A circle needs two points to split."
NO_LENGTH = "That edit would leave a curve with no length."
UNSUPPORTED = "That curve can't be trimmed or split."
NAME_COLLISION = "That name is already used, so nothing was changed."


@dataclass(frozen=True)
class SplitPlan:
    """What :meth:`Sketch.split` will do. Planning does not write."""

    removed: object
    pieces: tuple
    fates: tuple
    names: tuple


def plan_split(sketch, target, point, point_b=None) -> SplitPlan:
    """Describe a split. The sketch is unchanged."""
    _require_in_sketch(sketch, target)
    if isinstance(target, SketchLine):
        return _plan_line(sketch, target, point)
    if isinstance(target, SketchArc):
        return _plan_arc(sketch, target, point)
    if isinstance(target, SketchCircle):
        return _plan_circle(sketch, target, point, point_b)
    _fail(UNSUPPORTED, 'unsupported_kind')


def apply_split(sketch, target, point, point_b=None):
    """Apply :func:`plan_split` and return the new entities, in order."""
    plan = plan_split(sketch, target, point, point_b)
    _require_name(sketch, plan)
    snapshot = _snapshot(sketch)
    try:
        created = _apply(sketch, plan)
    except Exception:
        _restore(sketch, snapshot)
        raise
    return tuple(created)


def _plan_line(sketch, line: SketchLine, point) -> SplitPlan:
    xy = _pick_xy(point)
    start, end = _line_ends(line)
    length = _span_length(start, end)
    if length < _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    t = _param(xy, start, end)
    if t is None:
        _fail(NO_LENGTH, 'no_length')
    if t <= 0.0 or t >= 1.0:
        _fail(NOT_INTERIOR, 'not_interior')
    along_start = t * length
    along_end = (1.0 - t) * length
    if along_start <= POINT_MATCH_M or along_end <= POINT_MATCH_M:
        _fail(NOT_INTERIOR, 'not_interior')
    foot = _point_on(start, end, t)
    _reject_unknown(sketch, line)
    fates = _line_fates(sketch, line)
    return SplitPlan(removed=line, pieces=(foot,), fates=tuple(fates), names=())


def _plan_arc(sketch, arc: SketchArc, point) -> SplitPlan:
    xy = _pick_xy(point)
    t = _arc_t_at(arc, xy)
    if t is None:
        _fail(NOT_ON_CURVE, 'not_on_curve')
    sweep = float(arc.sweep_angle)
    radius = float(arc.radius)
    scale = abs(sweep) * radius
    if scale < _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    along_start = abs(t) * scale
    along_end = abs(1.0 - t) * scale
    if along_start <= POINT_MATCH_M or along_end <= POINT_MATCH_M:
        _fail(NOT_INTERIOR, 'not_interior')
    if t <= 0.0 or t >= 1.0:
        _fail(NOT_ON_CURVE, 'not_on_curve')
    sweep_1 = t * sweep
    sweep_2 = sweep - sweep_1
    if abs(sweep_1) <= _MIN_PIECE_M or abs(sweep_2) <= _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    if abs(sweep_1) >= abs(sweep) or abs(sweep_2) >= abs(sweep):
        _fail(NO_LENGTH, 'no_length')
    _reject_unknown(sketch, arc)
    start = float(arc.start_angle)
    pieces = (
        (start, sweep_1),
        (start + sweep_1, sweep_2),
    )
    return SplitPlan(
        removed=arc, pieces=pieces, fates=tuple(_arc_fates(sketch, arc)), names=(),
    )


def _plan_circle(sketch, circle: SketchCircle, point, point_b) -> SplitPlan:
    if point_b is None:
        _fail(NEEDS_SECOND, 'needs_second_point')
    a = _angle_on_circle(circle, point)
    b = _angle_on_circle(circle, point_b)
    lo, hi = (a, b) if a <= b else (b, a)
    sweep_1 = hi - lo
    sweep_2 = _TWO_PI - sweep_1
    if sweep_1 <= _MIN_PIECE_M or sweep_2 <= _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    if sweep_1 >= _TWO_PI - _MIN_PIECE_M or sweep_2 >= _TWO_PI - _MIN_PIECE_M:
        _fail(NO_LENGTH, 'no_length')
    _reject_unknown(sketch, circle)
    pieces = ((lo, sweep_1), (hi, sweep_2))
    return SplitPlan(
        removed=circle,
        pieces=pieces,
        fates=tuple(_arc_fates(sketch, circle)),
        names=(),
    )


def _angle_on_circle(circle: SketchCircle, point) -> float:
    """The pick's angle about the centre.

    Distance from the centre is not a refusal, except a pick on the
    centre or a circle with no radius. Line and arc picks are the
    same: the parameter is the projection or the sweep fraction, and
    a point off the stroke is still parameterised. The overlay's
    ``HIT_M`` is the UI gate. This kernel entry does not apply it.
    """
    xy = _pick_xy(point)
    centre = (circle.center.x, circle.center.y)
    radius = float(circle.radius)
    dist = math.hypot(xy[0] - centre[0], xy[1] - centre[1])
    if abs(dist - radius) > max(POINT_MATCH_M, 1e-6 * max(radius, 1.0)):
        if dist < POINT_MATCH_M or radius < _MIN_PIECE_M:
            _fail(NOT_ON_CURVE, 'not_on_curve')
    return _wrap_2pi(math.atan2(xy[1] - centre[1], xy[0] - centre[0]))


def _apply(sketch, plan: SplitPlan) -> list:
    original = list(sketch._entities)
    removed = plan.removed
    wrappers = _wrappers_of(sketch, removed)
    _reject_unknown(sketch, removed, wrappers)
    names, wrap_names, counters = _split_names(sketch, removed, wrappers)
    # Inside the caller's snapshot: a later failure restores the counters.
    sketch._counters.update(counters)
    if isinstance(removed, SketchLine):
        created = _build_line_pieces(sketch, removed, plan.pieces[0], names)
    else:
        created = _build_arc_pieces(sketch, removed, plan.pieces, names)
    wrapper_pairs = _rewrap(sketch, wrappers, created, wrap_names)
    _splice(sketch, original, removed, created, wrapper_pairs)
    _order_stores(sketch)
    fates = _commit_fates(sketch, removed, created, plan.fates, wrapper_pairs)
    if _dead_constraint(sketch) is not None:
        _fail(UNREPORTED, 'unreported_constraint')
    plan_fates = fates
    # The plan was built before the new entities existed. Replace it
    # on the sketch with fates whose ``results`` name those entities.
    sketch.constraint_report = tuple(plan_fates)
    return created


def _split_names(sketch, removed, wrappers) -> tuple:
    """Piece names, construction names, and the counters to commit.

    The prefix is the piece's own (``L`` or ``A``), and the peek
    starts at the sketch counter so a later ``sk.line`` or ``sk.arc``
    does not reuse a name this split just wrote.
    """
    prefix, store = _piece_dest(sketch, removed)
    reserved = {removed.name}
    counters = dict(sketch._counters)
    name, counters[prefix] = _peek_free(
        prefix, store, reserved, counters.get(prefix, 0))
    reserved.add(name)
    names = [removed.name, name]
    reserved_cl = {wrapper.name for wrapper in wrappers}
    wrap_names = []
    for wrapper in wrappers:
        born = [wrapper.name]
        extra, counters['CL'] = _peek_free(
            'CL', sketch._constructions, reserved_cl, counters.get('CL', 0))
        reserved_cl.add(extra)
        born.append(extra)
        wrap_names.append(born)
    return names, wrap_names, counters


def _build_line_pieces(sketch, line: SketchLine, foot, names) -> list:
    from kenforma.sketch._trim import _drop_stores

    start = line.start
    end = line.end
    # Same entity type and the same name: leave the colour index.
    # Forgetting it and registering again advances the palette.
    _drop_stores(sketch, {line})
    sketch._entities = [entity for entity in sketch._entities if entity is not line]
    mid = _point_for(sketch, foot, prefer=(), forbid=(start, end))
    first = sketch.line(start, mid, name=names[0])
    second = sketch.line(mid, end, name=names[1])
    return [first, second]


def _build_arc_pieces(sketch, removed, pieces, names) -> list:
    from kenforma.sketch._trim import _drop_stores

    centre = removed.center
    radius = float(removed.radius)
    # A circle becomes arcs, so its circle colour slot is finished.
    # An arc keeps its name and its colour index.
    if isinstance(removed, SketchCircle):
        _forget_color(removed)
    _drop_stores(sketch, {removed})
    sketch._entities = [
        entity for entity in sketch._entities if entity is not removed
    ]
    if names[0] in sketch._arcs and sketch._arcs[names[0]] is not removed:
        _fail(NAME_COLLISION, 'name_collision')
    created = []
    for name, (start, sweep) in zip(names, pieces):
        created.append(sketch.arc(
            centre,
            Q_(radius, meter),
            Q_(start, radian),
            Q_(sweep, radian),
            name=name,
        ))
    return created


def _rewrap(sketch, wrappers, created, wrap_names):
    """Every piece stays construction. The first keeps the wrapper name."""
    if not wrappers:
        return []
    from kenforma.sketch._trim import _drop_stores

    _drop_stores(sketch, set(wrappers))
    pairs = []
    for wrapper, born_names in zip(wrappers, wrap_names):
        born = [
            sketch.construction(piece, name=name)
            for piece, name in zip(created, born_names)
        ]
        pairs.append((wrapper, born))
    return pairs


def _require_name(sketch, plan: SplitPlan) -> None:
    removed = plan.removed
    if isinstance(removed, SketchCircle):
        if removed.name in sketch._arcs:
            _fail(NAME_COLLISION, 'name_collision')
        return
    store = sketch._lines if isinstance(removed, SketchLine) else sketch._arcs
    other = store.get(removed.name)
    if other is not None and other is not removed:
        _fail(NAME_COLLISION, 'name_collision')


def _reject_unknown(sketch, target, wrappers=()) -> None:
    named = {target, *wrappers}
    for expr in sketch._constraints:
        if expr.kind in _POINT_KINDS or expr.kind == 'on_curve':
            continue
        if not any(mentions(expr, item) for item in named):
            continue
        if not known_kind(expr.kind):
            _fail(UNREPORTED, 'unreported_constraint')


def _line_fates(sketch, line: SketchLine) -> list:
    """Fates recorded before the write. ``results`` is filled on apply."""
    fates = []
    saw_length = False
    for expr in sketch._constraints:
        if not _line_mentions(expr, line) and not _wrapper_mention(
                sketch, expr, line):
            fates.append(ConstraintFate(expr.kind, 'kept', expr, (expr,)))
            continue
        if not known_kind(expr.kind):
            _fail(UNREPORTED, 'unreported_constraint')
        action = _line_action(
            expr, line, names_wrapper=_wrapper_mention(sketch, expr, line))
        if expr.kind == 'length' and action == 'dropped':
            saw_length = True
        fates.append(ConstraintFate(expr.kind, action, expr, ()))
    fates.append(ConstraintFate('parallel', 'added', None, ()))
    if saw_length:
        fates.append(ConstraintFate('distance', 'added', None, ()))
    return fates


def _arc_fates(sketch, target) -> list:
    fates = []
    for expr in sketch._constraints:
        if not mentions(expr, target) and not _wrapper_mention(sketch, expr, target):
            fates.append(ConstraintFate(expr.kind, 'kept', expr, (expr,)))
            continue
        if not known_kind(expr.kind):
            _fail(UNREPORTED, 'unreported_constraint')
        action = _arc_action(expr)
        fates.append(ConstraintFate(expr.kind, action, expr, ()))
    fates.append(ConstraintFate('equal', 'added', None, ()))
    return fates


def _line_mentions(expr, line) -> bool:
    if mentions(expr, line):
        return True
    if mentions(expr, line.start) or mentions(expr, line.end):
        # ``midpoint(endpoint, other)`` does not name this line. Both
        # endpoints survive, so that call stays. ``midpoint`` that
        # names the line itself is dropped below.
        return expr.kind in _POINT_KINDS or expr.kind in {
            'distance', 'on_curve',
        }
    return False


def _wrapper_mention(sketch, expr, target) -> bool:
    for wrapper in _wrappers_of(sketch, target):
        if mentions(expr, wrapper):
            return True
    return False


def _line_action(expr, line, *, names_wrapper=False) -> str:
    kind = expr.kind
    if kind in _POINT_KINDS:
        return 'kept'
    if kind == 'on_curve':
        return 'followed'
    if kind == 'distance':
        if mentions(expr, line) or names_wrapper:
            return 'dropped'
        return 'kept'
    if kind in {'length', 'path_length'}:
        return 'dropped'
    if kind in {
        'equal', 'equal_curve_length', 'length_ratio',
        'length_difference', 'midpoint',
    }:
        if kind == 'equal' and not isinstance(line, SketchLine):
            return 'reanchored'
        return 'dropped'
    if kind in {'taller', 'centered'} and isinstance(line, SketchLine):
        return 'dropped'
    if kind == 'parallel' or kind in _LINE_ORIENTATION or kind == 'inside':
        return 'reanchored'
    if kind in _ARC_ON_KEEPER:
        return 'reanchored'
    return 'dropped'


def _arc_action(expr) -> str:
    kind = expr.kind
    if kind in _POINT_KINDS:
        return 'kept'
    if kind == 'on_curve':
        return 'followed'
    if kind == 'distance':
        return 'dropped'
    if kind == 'equal':
        return 'reanchored'
    if kind in {
        'length', 'path_length', 'arc_length',
        'length_ratio', 'length_difference',
        'equal_curve_length',
    }:
        return 'dropped'
    # ``midpoint`` that names the arc is reanchored onto the keeper,
    # the same label extend uses. The long kind set used to sit here
    # and then fall through to the same return.
    return 'reanchored'


def _commit_fates(sketch, removed, created, planned, wrapper_pairs) -> list:
    """Rewrite constraints to match ``planned`` and fill ``results``."""
    keeper = created[0]
    written = []
    out = []
    length_value = None
    length_ends = None
    if isinstance(removed, SketchLine):
        length_ends = (removed.start, removed.end)
    for fate in planned:
        if fate.action == 'added' and fate.source is None:
            continue
        expr = fate.source
        if expr is None:
            continue
        if fate.action == 'kept':
            written.append(expr)
            out.append(ConstraintFate(fate.kind, 'kept', expr, (expr,)))
            continue
        if fate.action == 'dropped':
            if expr.kind == 'length':
                length_value = length_quantity(expr)
            out.append(ConstraintFate(fate.kind, 'dropped', expr, ()))
            continue
        if fate.action in {'reanchored', 'followed'}:
            updated = expr
            updated = substitute(updated, removed, keeper)
            for old, born in wrapper_pairs:
                if born:
                    updated = substitute(updated, old, born[0])
            written.append(updated)
            out.append(ConstraintFate(
                fate.kind, fate.action, expr, (updated,),
            ))
            continue
        out.append(fate)
    if isinstance(removed, SketchLine) and len(created) == 2:
        added = ConstraintExpr(kind='parallel', lhs=created[0], rhs=created[1])
        written.append(added)
        out.append(ConstraintFate('parallel', 'added', None, (added,)))
        if length_value is not None and length_ends is not None:
            dist = ConstraintExpr(
                kind='distance',
                lhs=length_ends[0],
                rhs=length_ends[1],
                value=length_value,
            )
            written.append(dist)
            out.append(ConstraintFate('distance', 'added', None, (dist,)))
    elif len(created) == 2:
        added = ConstraintExpr(kind='equal', lhs=created[0], rhs=created[1])
        written.append(added)
        out.append(ConstraintFate('equal', 'added', None, (added,)))
    # Constraints that do not name the target were copied as ``kept``.
    # Constraints that were not in ``planned`` are not expected.
    sketch._constraints[:] = written
    return out


def _fail(message: str, code: str) -> None:
    raise SplitError(message, code=code)
