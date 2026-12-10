"""
kenforma.sketch.offset
======================
Offset lines, arcs, circles, and connected chains in a sketch.

The new curves are added through ``Sketch.point``, ``Sketch.line``,
``Sketch.arc``, and ``Sketch.circle``. Source entities are left in
place. This module does not import the UI, and it is not re-exported
from ``kenforma.sketch`` yet (that package init is owned by another
change).

Nothing on the sketch model records which source curve an offset
came from. The new entities are plain geometry, so a later edit of
the source does not move them. A source link belongs with the
re-export, once ``kenforma.sketch`` can carry it.
"""

from __future__ import annotations

import math

import pint

from kenforma.sketch._entities_curve import SketchCircle
from kenforma.sketch._entities_geom import SketchArc, SketchLine
from kenforma.units import meter, radian


# Endpoints closer than this are the same vertex. 1 nm, the same
# length the trim kernel uses for a shared corner.
POINT_TOL = 1e-9
# Offset curves that already meet, or a tangent joint.
JOIN_TOL = 1e-8
# A turn smaller than this is straight for the parallel-curve test.
# Collapse uses a length (:func:`_length_tol`), never this angle.
ANG_TOL = 1e-8
# Ordinary-model floor for a length that has been eaten. Huge models
# loosen it; models smaller than this do not use it as a floor.
COLLAPSE_EPS = 1e-9
# A corner arc shorter than this, on a turn below FILLET_TURN_MAX,
# is a sliver and is closed as a smooth join instead.
FILLET_SLIVER = 1.5e-6
FILLET_TURN_MAX = 1e-3

_CURVES = (SketchLine, SketchArc)
_SIDES = ('left', 'right', 'outward', 'inward')


class OffsetError(ValueError):
    """An offset that cannot be built.

    This is a :class:`ValueError`, so ``except ValueError`` still
    catches it. Every refusal from :func:`offset_entities` raises
    this class, including a bad ``side`` and an entity that is not
    on the sketch. ``code`` is stable. Tests assert the code, not
    the message.

    * ``collapse`` — the offset drops a segment or an arc to nothing
      (length or radius at or below the scale-aware tolerance), or
      the offset curves of a joint never meet. A short edge the
      offset legitimately eats raises this code; the edge is not
      dropped so the neighbours can join.
    * ``self_intersection`` — a non-adjacent pair, or an adjacent
      pair away from their shared joint, crosses. The local trims
      were fine; the chain still folds through itself.
    * ``open_chain_side`` — the curves are an open chain and ``side``
      does not say left or right. Outward and inward are defined for
      a closed chain and for a circle. The same code is used when a
      closed chain encloses no area.
    * ``unsupported_entity`` — not a line, an arc, or a circle, or the
      curves branch instead of forming one chain.
    * ``non_finite`` — ``distance`` is NaN or ±infinity.
    * ``zero_distance`` — ``distance`` is zero. The source is not copied.
    * ``bad_side`` — ``side`` is not left, right, outward, or inward.
    * ``not_in_sketch`` — the entity belongs to a different sketch.
    """

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code


def offset_entities(sketch, entities, distance, *, side=None):
    """Offset lines, arcs, circles, and connected chains.

    Convex corners — the chain turns away from the offset — are joined
    by an arc of radius ``|distance|`` centred on the original corner.
    Concave corners are trimmed where the two offset curves meet.
    A circle keeps its centre and its radius grows or shrinks by the
    offset. The new entities are added to ``sketch``; the originals
    stay. The return value is the new line, arc, and circle handles,
    in chain order.

    Offset lines share ``SketchPoint`` endpoints, de-duplicated at
    1 nm. An offset arc is placed by its centre, radius, and angles.
    Its endpoints are the same coordinates as the neighbouring
    curves, and they are not those curves' ``SketchPoint`` objects.
    A fillet reuses the original corner ``SketchPoint`` as its centre.

    ``distance`` is a signed length Quantity. The same rule applies
    to circles and to chains. A positive distance moves toward the
    requested side; a negative distance moves toward the opposite
    side. A bare float raises ``TypeError``. Pass a length Quantity
    such as ``2 * mm``; the sign rule applies to that Quantity.

    * With ``side`` omitted, positive is outward and negative is
      inward. That is defined for a closed chain and for a circle.
    * ``side='outward'`` or ``'inward'`` names the positive
      direction, so a negative distance flips it.
    * ``side='left'`` or ``'right'`` is relative to the chain
      direction. The first listed entity keeps its own direction,
      including when it sits in the middle of an open chain or was
      drawn reversed. On a circle, ``left`` is inward and ``right``
      is outward (a circle has no traversal).

    An open chain has no outward side: pass ``side='left'`` or
    ``side='right'``, or this raises :class:`OffsetError` with code
    ``open_chain_side``. A distance of zero raises code
    ``zero_distance``. NaN or ±infinity raises code ``non_finite``.
    An offset that eats a segment or an arc, or whose curves never
    meet, raises code ``collapse``. A legitimately eaten short edge
    raises ``collapse`` rather than being dropped. A result that
    crosses itself — non-adjacent pieces, including a line against
    an arc and an arc against an arc — raises code
    ``self_intersection`` before anything is written. Anything other
    than a line, an arc, or a circle raises code
    ``unsupported_entity``. A repeated circle is offset once, in its
    first position.

    Length checks use a tolerance that scales with the model:
    ``max(COLLAPSE_EPS, 1e-12 · extent)`` on an ordinary model, and
    a fraction of the extent when the whole model is smaller than
    ``COLLAPSE_EPS``. An arc is collapsed on its arc length
    (``|sweep| · radius``), not by comparing an angle to a length.
    A corner arc whose length ``|distance| · |turn|`` is below that
    tolerance (and below :data:`FILLET_SLIVER`) on a near-straight
    joint is omitted; the two curves are joined smoothly.

    Example
    -------
    A ``.kenforma`` file offsets a 40 mm by 20 mm rectangle outward
    by 2 mm. The corner arcs are centred on the original corners::

        from kenforma.units import UnitSystem, degree, mm
        from kenforma.part import Part, Material
        from kenforma.sketch.offset import offset_entities

        part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum())

        @part.sketch(part.XY_plane)
        def plate(sk):
            a = sk.point(0 * mm, 0 * mm)
            b = sk.point(40 * mm, 0 * mm)
            c = sk.point(40 * mm, 20 * mm)
            d = sk.point(0 * mm, 20 * mm)
            edges = [sk.line(a, b), sk.line(b, c),
                     sk.line(c, d), sk.line(d, a)]
            offset_entities(sk, edges, 2 * mm, side='outward')
            return sk
    """
    curves, circles = _accept(sketch, entities)
    _check_side(side)
    distance_m = _length_m(distance)
    side_name = _side_name(distance_m, side)
    tol = _length_tol(_extent([*curves, *circles]))
    pieces = []
    emitted = set()
    seen_circles = set()
    components = _components(curves) if curves else []
    comp_of = {}
    for index, comp in enumerate(components):
        for entity_index in comp:
            comp_of[entity_index] = index

    curve_pos = {id(ent): i for i, ent in enumerate(curves)}
    planned_comps = {}

    for ent in _as_list(entities):
        if isinstance(ent, SketchCircle):
            # Same object twice would write two identical circles.
            # Lines and arcs already collapse through components.
            if id(ent) in seen_circles:
                continue
            seen_circles.add(id(ent))
            pieces.append(_plan_circle(
                ent, distance_m, side, tol, side_name,
            ))
            continue
        comp_index = comp_of[curve_pos[id(ent)]]
        if comp_index in emitted:
            continue
        emitted.add(comp_index)
        if comp_index not in planned_comps:
            planned_comps[comp_index] = _plan_component(
                curves, components[comp_index], distance_m, side,
                tol, side_name,
            )
        pieces.extend(planned_comps[comp_index])

    cache = []
    return [_emit(sketch, piece, cache) for piece in pieces]


def _as_list(entities):
    if isinstance(entities, (SketchLine, SketchArc, SketchCircle)):
        return [entities]
    return list(entities)


def _accept(sketch, entities):
    """Split into curves and circles, or refuse before any write."""
    raw = _as_list(entities)
    seen = set()
    curves = []
    circles = []
    for ent in raw:
        if id(ent) in seen:
            continue
        seen.add(id(ent))
        if isinstance(ent, SketchCircle):
            _require_member(sketch, ent)
            circles.append(ent)
        elif isinstance(ent, _CURVES):
            _require_member(sketch, ent)
            curves.append(ent)
        else:
            kind = type(ent).__name__
            raise OffsetError(
                f"cannot offset {kind}; only a line, an arc, or a circle",
                code='unsupported_entity',
            )
    return curves, circles


def _require_member(sketch, entity):
    for store in (sketch._lines, sketch._arcs, sketch._circles):
        if any(existing is entity for existing in store.values()):
            return
    raise OffsetError(
        f"offset_entities: {getattr(entity, 'name', entity)!r} "
        f"is not an entity of this sketch",
        code='not_in_sketch',
    )


def _length_m(distance) -> float:
    if not isinstance(distance, pint.Quantity):
        raise TypeError(
            "offset_entities(distance=...) requires a length Quantity "
            f"(e.g. 2 * mm), got {type(distance).__name__}."
        )
    try:
        value = float(distance.to(meter).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            "offset_entities(distance=...) requires a length Quantity "
            "(e.g. 2 * mm); got a Quantity with non-length "
            "dimensionality."
        ) from None
    if not math.isfinite(value):
        raise OffsetError(
            "offset distance must be a finite length "
            "(not NaN or infinity)",
            code='non_finite',
        )
    if value == 0.0:
        raise OffsetError(
            "offset distance must be non-zero",
            code='zero_distance',
        )
    return value


class _End:
    def __init__(self, entity, which, xy):
        self.entity = entity
        self.which = which
        self.xy = xy


class _Seg:
    """One chain edge, oriented along the offset direction."""

    def __init__(self, kind, start_xy, end_xy, *, direction=None,
                 start_angle=0.0, sweep=0.0, center=None, radius=0.0,
                 center_point=None, start_pt=None, end_pt=None):
        self.kind = kind
        self.start_xy = start_xy
        self.end_xy = end_xy
        self.direction = direction
        self.start_angle = start_angle
        self.sweep = sweep
        self.center = center
        self.radius = radius
        self.center_point = center_point
        self.start_pt = start_pt
        self.end_pt = end_pt


class _Piece:
    """A curve to add, still in metres and radians."""

    def __init__(self, kind, **kwargs):
        self.kind = kind
        self.__dict__.update(kwargs)


def _plan_circle(circle, distance_m, side, tol, side_name):
    new_r = _circle_radius(circle.radius, distance_m, side)
    if new_r <= tol:
        raise OffsetError(
            f"{side_name} offset collapses the circle",
            code='collapse',
        )
    return _Piece('circle', center_point=circle.center, radius=new_r)


def _circle_radius(radius, distance_m, side):
    """Signed radius change. The sign convention matches a chain.

    Positive distance moves toward ``side``. ``right`` and
    ``outward`` grow the circle; ``left`` and ``inward`` shrink it.
    With ``side`` omitted, positive grows and negative shrinks.
    A negative distance flips that direction, on a circle and on a
    chain alike.
    """
    if side in (None, 'outward', 'right'):
        return radius + distance_m
    return radius - distance_m


def _check_side(side):
    if side not in (None, *_SIDES):
        _bad_side(side)


def _bad_side(side):
    raise OffsetError(
        f"offset_entities(side={side!r}) must be 'left', 'right', "
        f"'outward', or 'inward'.",
        code='bad_side',
    )


def _side_name(distance_m, side):
    """The direction a caller would read in an error message.

    A negative distance names the opposite of ``side``. With ``side``
    omitted, positive is outward.
    """
    if side in ('left', 'right'):
        if distance_m < 0.0:
            return 'right' if side == 'left' else 'left'
        return side
    if side == 'inward':
        return 'inward' if distance_m >= 0.0 else 'outward'
    return 'outward' if distance_m >= 0.0 else 'inward'


def _length_tol(extent):
    """Length tolerance for collapse, slivers, and crossings.

    ``max(COLLAPSE_EPS, 1e-12 · extent)`` on a model at least a
    nanometre across. Below that, the 1 nm floor would swallow a
    real radius, so the tolerance shrinks with the extent.
    """
    extent = abs(float(extent))
    relative = 1e-12 * extent
    if extent <= POINT_TOL:
        return max(relative, 1e-15)
    return max(COLLAPSE_EPS, relative)


def _extent(entities):
    """Width of the axis-aligned box, in metres. Zero when empty."""
    lo_x = lo_y = math.inf
    hi_x = hi_y = -math.inf
    for ent in entities:
        if isinstance(ent, (SketchCircle, SketchArc)):
            xs = (ent.center.x - ent.radius, ent.center.x + ent.radius)
            ys = (ent.center.y - ent.radius, ent.center.y + ent.radius)
        else:
            xs = (ent.start.x, ent.end.x)
            ys = (ent.start.y, ent.end.y)
        lo_x = min(lo_x, *xs)
        hi_x = max(hi_x, *xs)
        lo_y = min(lo_y, *ys)
        hi_y = max(hi_y, *ys)
    if lo_x is math.inf:
        return 0.0
    return max(hi_x - lo_x, hi_y - lo_y, 0.0)


def _plan_component(entities, comp, distance_m, side, tol, side_name):
    segs, closed = _orient(entities, comp, tol, side_name)
    area2 = _area2(segs)
    if closed and abs(area2) <= 1e-18 and side in (None, 'outward', 'inward'):
        raise OffsetError(
            "this closed chain encloses no area, so outward and "
            "inward are not defined; pass side='left' or side='right'",
            code='open_chain_side',
        )
    delta = _delta_left(distance_m, side, closed=closed, ccw=area2 > 0)
    if abs(delta) <= 1e-15:
        pieces = [_copy_piece(seg) for seg in segs]
    else:
        raws = [_offset_raw(seg, delta, tol, side_name) for seg in segs]
        pieces = _join_raws(
            segs, raws, delta, closed=closed, tol=tol, side_name=side_name,
        )
    _assert_simple(pieces, closed, tol, side_name)
    return pieces


def _delta_left(distance_m, side, *, closed, ccw):
    """Signed offset, positive to the left of the chain direction.

    The sign of ``distance_m`` is the same rule as
    :func:`_circle_radius`: positive moves toward ``side``, negative
    moves the other way. ``outward`` on a CCW loop is to the right.
    """
    if side in (None, 'outward', 'inward'):
        if not closed:
            raise OffsetError(
                "an open chain has no inward or outward side; "
                "pass side='left' or side='right'",
                code='open_chain_side',
            )
        if side == 'inward':
            outward = -distance_m
        else:
            outward = distance_m
        # A CCW loop has its interior on the left, so outward is right.
        return -outward if ccw else outward
    if side == 'left':
        return distance_m
    return -distance_m


def _copy_piece(seg):
    if seg.kind == 'line':
        return _Piece('line', a=seg.start_xy, b=seg.end_xy)
    return _Piece(
        'arc', center=seg.center, center_point=seg.center_point,
        radius=seg.radius, a0=seg.start_angle, sweep=seg.sweep,
    )


def _offset_raw(seg, delta, tol, side_name):
    if seg.kind == 'line':
        nx, ny = -seg.direction[1], seg.direction[0]
        shift = (delta * nx, delta * ny)
        return _Piece(
            'line',
            start=_add(seg.start_xy, shift),
            end=_add(seg.end_xy, shift),
            direction=seg.direction,
        )
    sign = 1.0 if seg.sweep >= 0.0 else -1.0
    new_r = seg.radius - delta * sign
    if new_r <= tol:
        raise OffsetError(
            f"{side_name} offset collapses an arc",
            code='collapse',
        )
    start = _on_circle(seg.center, new_r, seg.start_angle)
    end = _on_circle(seg.center, new_r, seg.start_angle + seg.sweep)
    return _Piece(
        'arc', start=start, end=end, center=seg.center,
        center_point=seg.center_point, radius=new_r,
        a0=seg.start_angle, sweep=seg.sweep,
    )


def _join_raws(segs, raws, delta, *, closed, tol, side_name):
    n = len(raws)
    starts = [raw.start for raw in raws]
    ends = [raw.end for raw in raws]
    fillets = [None] * n
    join_count = n if closed else n - 1
    for i in range(join_count):
        j = (i + 1) % n
        kind, data = _classify_join(
            segs[i], segs[j], raws[i], raws[j], delta, tol, side_name,
        )
        if kind == 'smooth':
            mid = _avg(raws[i].end, raws[j].start)
            ends[i] = mid
            starts[j] = mid
        elif kind == 'fillet':
            fillets[i] = data
        else:
            ends[i] = data
            starts[j] = data

    pieces = []
    for i, raw in enumerate(raws):
        pieces.append(_finalize(raw, starts[i], ends[i], tol, side_name))
        if fillets[i] is not None:
            pieces.append(fillets[i])
    return pieces


def _classify_join(seg_a, seg_b, raw_a, raw_b, delta, tol, side_name):
    gap = _dist(raw_a.end, raw_b.start)
    turn = _turn(seg_a, seg_b)
    # |d|·|turn| is the corner-arc length. A near-straight joint
    # whose arc would be shorter than the model tolerance is closed
    # by averaging the ends, not by emitting a sliver fillet.
    fillet_len = abs(delta) * abs(turn)
    sliver = (
        abs(turn) <= FILLET_TURN_MAX
        and fillet_len <= max(tol, FILLET_SLIVER)
    )
    if gap <= JOIN_TOL or (abs(turn) <= ANG_TOL and gap <= 1e-6) or sliver:
        return 'smooth', None
    if abs(turn) <= ANG_TOL:
        raise OffsetError(
            f"{side_name} offset curves are parallel and do not meet",
            code='collapse',
        )
    # turn * delta < 0: the chain turns away from the offset, so the
    # offset curves diverge and the gap is a circular corner.
    if turn * delta < 0.0:
        return 'fillet', _fillet(seg_a, seg_b, raw_a, raw_b, delta, turn)
    point = _trim_point(raw_a, raw_b)
    if point is None:
        raise OffsetError(
            f"{side_name} offset has no intersection to trim to",
            code='collapse',
        )
    return 'trim', point


def _fillet(seg_a, seg_b, raw_a, raw_b, delta, turn):
    center = seg_a.end_xy
    radius = abs(delta)
    start = raw_a.end
    end = raw_b.start
    a0 = math.atan2(start[1] - center[1], start[0] - center[0])
    a1 = math.atan2(end[1] - center[1], end[0] - center[0])
    sweep = _sweep_near(a0, a1, turn)
    return _Piece(
        'arc', center=center, center_point=seg_a.end_pt or seg_b.start_pt,
        radius=radius, a0=a0, sweep=sweep,
    )


def _trim_point(raw_a, raw_b):
    if raw_a.kind == 'line' and raw_b.kind == 'line':
        return _line_line(
            raw_a.start, raw_a.direction, raw_b.start, raw_b.direction,
        )
    if raw_a.kind == 'line' and raw_b.kind == 'arc':
        hits = _circle_line(
            raw_b.center, raw_b.radius, raw_a.start, raw_a.direction,
        )
        return _closest(hits, raw_a.end, raw_b.start)
    if raw_a.kind == 'arc' and raw_b.kind == 'line':
        hits = _circle_line(
            raw_a.center, raw_a.radius, raw_b.start, raw_b.direction,
        )
        return _closest(hits, raw_a.end, raw_b.start)
    if raw_a.kind == 'arc' and raw_b.kind == 'arc':
        hits = _circle_circle(
            raw_a.center, raw_a.radius, raw_b.center, raw_b.radius,
        )
        return _closest(hits, raw_a.end, raw_b.start)
    return None


def _finalize(raw, start, end, tol, side_name):
    if raw.kind == 'line':
        span = _sub(end, start)
        if _dot(span, raw.direction) <= tol:
            raise OffsetError(
                f"{side_name} offset collapses a segment",
                code='collapse',
            )
        return _Piece('line', a=start, b=end)
    a0 = raw.a0
    sweep = raw.sweep
    if _dist(start, raw.start) > tol or _dist(end, raw.end) > tol:
        a0 = math.atan2(start[1] - raw.center[1], start[0] - raw.center[0])
        a1 = math.atan2(end[1] - raw.center[1], end[0] - raw.center[0])
        sweep = _sweep_near(a0, a1, raw.sweep)
        # Arc length, not the sweep angle: COLLAPSE_EPS is metres.
        # A trim that runs past the other end comes back with the
        # opposite sign and a small positive length; that is a
        # collapse, not a reversed arc.
        if abs(sweep) * raw.radius <= tol or sweep * raw.sweep <= 0.0:
            raise OffsetError(
                f"{side_name} offset collapses an arc",
                code='collapse',
            )
        if abs(sweep) > abs(raw.sweep) + 1e-6:
            raise OffsetError(
                f"{side_name} offset collapses an arc",
                code='collapse',
            )
    return _Piece(
        'arc', center=raw.center, center_point=raw.center_point,
        radius=raw.radius, a0=a0, sweep=sweep,
    )


def _unused_name(sketch, prefix):
    """Next ``prefixN``, starting at and advancing ``sketch._counters``.

    The peek starts at the current counter so a later ``sk.line`` or
    ``sk.arc`` does not reuse a name this offset just wrote. Explicit
    names such as ``L1``–``L4`` are still skipped.
    """
    n = sketch._counters.get(prefix, 0)
    while sketch.get_entity(f'{prefix}{n}') is not None:
        n += 1
    sketch._counters[prefix] = n + 1
    return f'{prefix}{n}'


def _emit(sketch, piece, cache):
    if piece.kind == 'circle':
        return sketch.circle(
            piece.center_point, piece.radius * meter,
            name=_unused_name(sketch, 'C'))
    if piece.kind == 'line':
        return sketch.line(
            _point_at(sketch, piece.a, cache),
            _point_at(sketch, piece.b, cache),
            name=_unused_name(sketch, 'L'),
        )
    center = piece.center_point
    if center is None:
        center = _point_at(sketch, piece.center, cache)
    return sketch.arc(
        center,
        piece.radius * meter,
        piece.a0 * radian,
        piece.sweep * radian,
        name=_unused_name(sketch, 'A'),
    )


def _point_at(sketch, xy, cache):
    """Reuse a point this offset already dropped at ``xy``."""
    for cached_xy, point in cache:
        if _dist(cached_xy, xy) <= POINT_TOL:
            return point
    point = sketch.point(
        xy[0] * meter, xy[1] * meter, name=_unused_name(sketch, 'P'))
    cache.append((xy, point))
    return point


def _components(entities):
    """Connected components as lists of indexes into ``entities``."""
    if not entities:
        return []
    _ends, _node_of, groups = _cluster(entities)
    for members in groups.values():
        if len(members) > 2:
            raise OffsetError(
                "offset curves meet more than two at a time; "
                "only a single chain is supported",
                code='unsupported_entity',
            )
    n = len(entities)
    adj = [set() for _ in range(n)]
    for members in groups.values():
        ids = {member.entity for member in members}
        for left in ids:
            for right in ids:
                if left != right:
                    adj[left].add(right)
    seen = set()
    components = []
    for start in range(n):
        if start in seen:
            continue
        stack = [start]
        seen.add(start)
        comp = []
        while stack:
            current = stack.pop()
            comp.append(current)
            for nxt in adj[current]:
                if nxt not in seen:
                    seen.add(nxt)
                    stack.append(nxt)
        components.append(comp)
    # Stash the clustering on the function via the entities' identity
    # is awkward; _orient reclusters. The chains are short.
    return components


def _orient(entities, comp, tol, side_name):
    """Order one component. The earliest entity keeps its direction."""
    _ends, node_of, groups = _cluster(entities)
    comp_set = set(comp)
    first = min(comp)
    roots = set()
    for index in comp:
        roots.add(node_of[(index, 'start')])
        roots.add(node_of[(index, 'end')])
    degrees = {root: len(groups[root]) for root in roots}
    if any(degree > 2 for degree in degrees.values()):
        raise OffsetError(
            "offset curves meet more than two at a time; "
            "only a single chain is supported",
            code='unsupported_entity',
        )
    open_ends = sum(1 for degree in degrees.values() if degree == 1)
    if open_ends == 0:
        closed = True
    elif open_ends == 2:
        closed = False
    else:
        raise OffsetError(
            "offset curves do not form one chain",
            code='unsupported_entity',
        )

    def step(entity_index, which):
        root = node_of[(entity_index, which)]
        return [
            member for member in groups[root]
            if member.entity != entity_index and member.entity in comp_set
        ]

    chain_index = [first]
    chain_reverse = [False]
    visited = {first}
    current, exit_which = first, 'end'
    while True:
        candidates = step(current, exit_which)
        fresh = [member for member in candidates if member.entity not in visited]
        if not fresh:
            break
        member = fresh[0]
        reverse = member.which == 'end'
        chain_index.append(member.entity)
        chain_reverse.append(reverse)
        visited.add(member.entity)
        current = member.entity
        exit_which = 'start' if reverse else 'end'

    if not closed and len(visited) < len(comp):
        back_index = []
        back_reverse = []
        current, exit_which = first, 'start'
        while True:
            fresh = [
                member for member in step(current, exit_which)
                if member.entity not in visited
            ]
            if not fresh:
                break
            member = fresh[0]
            # The oriented end of this entity is the vertex we entered.
            reverse = member.which == 'start'
            back_index.append(member.entity)
            back_reverse.append(reverse)
            visited.add(member.entity)
            current = member.entity
            exit_which = 'end' if member.which == 'start' else 'start'
        back_index.reverse()
        back_reverse.reverse()
        chain_index = back_index + chain_index
        chain_reverse = back_reverse + chain_reverse

    if len(visited) != len(comp):
        raise OffsetError(
            "offset curves do not form one chain",
            code='unsupported_entity',
        )
    segs = [
        _make_seg(entities[index], reverse=reverse, tol=tol, side_name=side_name)
        for index, reverse in zip(chain_index, chain_reverse)
    ]
    return segs, closed


def _cluster(entities):
    ends = []
    for index, entity in enumerate(entities):
        if isinstance(entity, SketchLine):
            ends.append(_End(index, 'start', (entity.start.x, entity.start.y)))
            ends.append(_End(index, 'end', (entity.end.x, entity.end.y)))
        else:
            start = entity.start_point
            end = entity.end_point
            ends.append(_End(index, 'start', (start.x, start.y)))
            ends.append(_End(index, 'end', (end.x, end.y)))
    parent = list(range(len(ends)))

    def find(index):
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left, right):
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    for i in range(len(ends)):
        for j in range(i + 1, len(ends)):
            if _dist(ends[i].xy, ends[j].xy) <= POINT_TOL:
                union(i, j)

    groups = {}
    node_of = {}
    for index, end in enumerate(ends):
        root = find(index)
        groups.setdefault(root, []).append(end)
        node_of[(end.entity, end.which)] = root
    return ends, node_of, groups


def _make_seg(entity, *, reverse, tol, side_name):
    if isinstance(entity, SketchLine):
        start_pt, end_pt = entity.start, entity.end
        if reverse:
            start_pt, end_pt = end_pt, start_pt
        start_xy = (start_pt.x, start_pt.y)
        end_xy = (end_pt.x, end_pt.y)
        direction = _unit(_sub(end_xy, start_xy), what='segment', tol=tol,
                          side_name=side_name)
        return _Seg(
            'line', start_xy, end_xy, direction=direction,
            start_pt=start_pt, end_pt=end_pt,
        )
    start_angle = entity.end_angle if reverse else entity.start_angle
    sweep = -entity.sweep_angle if reverse else entity.sweep_angle
    arc_len = abs(sweep) * entity.radius
    if arc_len <= tol or entity.radius <= tol:
        raise OffsetError(
            f"{side_name} offset arc has no radius or no sweep",
            code='collapse',
        )
    center = (entity.center.x, entity.center.y)
    return _Seg(
        'arc',
        _on_circle(center, entity.radius, start_angle),
        _on_circle(center, entity.radius, start_angle + sweep),
        start_angle=start_angle,
        sweep=sweep,
        center=center,
        radius=entity.radius,
        center_point=entity.center,
    )


def _area2(segs):
    """Twice the signed area. Positive when the chain is CCW."""
    total = 0.0
    for seg in segs:
        if seg.kind == 'line':
            total += (
                seg.start_xy[0] * seg.end_xy[1]
                - seg.end_xy[0] * seg.start_xy[1]
            )
            continue
        steps = 16
        prev = seg.start_xy
        for step in range(1, steps + 1):
            angle = seg.start_angle + seg.sweep * step / steps
            point = _on_circle(seg.center, seg.radius, angle)
            total += prev[0] * point[1] - point[0] * prev[1]
            prev = point
    return total


def _end_tangent(seg):
    if seg.kind == 'line':
        return seg.direction
    angle = seg.start_angle + seg.sweep
    if seg.sweep >= 0.0:
        return (-math.sin(angle), math.cos(angle))
    return (math.sin(angle), -math.cos(angle))


def _start_tangent(seg):
    if seg.kind == 'line':
        return seg.direction
    angle = seg.start_angle
    if seg.sweep >= 0.0:
        return (-math.sin(angle), math.cos(angle))
    return (math.sin(angle), -math.cos(angle))


def _turn(seg_a, seg_b):
    incoming = _end_tangent(seg_a)
    outgoing = _start_tangent(seg_b)
    cross = incoming[0] * outgoing[1] - incoming[1] * outgoing[0]
    dot = incoming[0] * outgoing[0] + incoming[1] * outgoing[1]
    return math.atan2(cross, dot)


def _sweep_near(start_angle, end_angle, target):
    ccw = (end_angle - start_angle) % (2.0 * math.pi)
    candidates = (ccw, ccw - 2.0 * math.pi)
    return min(candidates, key=lambda sweep: abs(sweep - target))


def _line_line(origin_a, direction_a, origin_b, direction_b):
    cross = (
        direction_a[0] * direction_b[1]
        - direction_a[1] * direction_b[0]
    )
    if abs(cross) < 1e-14:
        return None
    delta = _sub(origin_b, origin_a)
    scale = (delta[0] * direction_b[1] - delta[1] * direction_b[0]) / cross
    return (
        origin_a[0] + scale * direction_a[0],
        origin_a[1] + scale * direction_a[1],
    )


def _circle_line(center, radius, origin, direction):
    relative = _sub(origin, center)
    beam = 2.0 * _dot(relative, direction)
    constant = _dot(relative, relative) - radius * radius
    disc = beam * beam - 4.0 * constant
    if disc < 0.0:
        return []
    if disc < 1e-18:
        scale = -beam / 2.0
        return [_add(origin, (scale * direction[0], scale * direction[1]))]
    root = math.sqrt(disc)
    hits = []
    for scale in ((-beam - root) / 2.0, (-beam + root) / 2.0):
        hits.append(_add(origin, (scale * direction[0], scale * direction[1])))
    return hits


def _circle_circle(center_a, radius_a, center_b, radius_b):
    delta = _sub(center_b, center_a)
    distance = math.hypot(delta[0], delta[1])
    if distance <= 1e-15:
        return []
    # No real intersection, or one circle inside the other without touching.
    span = radius_a + radius_b
    gap = abs(radius_a - radius_b)
    if distance > span + 1e-9 or distance < gap - 1e-9:
        return []
    along = (radius_a * radius_a - radius_b * radius_b + distance * distance) / (
        2.0 * distance
    )
    height_sq = radius_a * radius_a - along * along
    height = math.sqrt(height_sq) if height_sq > 0.0 else 0.0
    unit = (delta[0] / distance, delta[1] / distance)
    base = _add(center_a, (along * unit[0], along * unit[1]))
    offset = (-unit[1] * height, unit[0] * height)
    if height <= 1e-12:
        return [base]
    return [_add(base, offset), _sub(base, offset)]


def _closest(hits, *targets):
    if not hits:
        return None
    aim = _avg(*targets)
    return min(hits, key=lambda hit: _dist(hit, aim))


def _unit(vector, *, what, tol, side_name):
    length = math.hypot(vector[0], vector[1])
    if length <= tol:
        raise OffsetError(
            f"{side_name} offset {what} has no length",
            code='collapse',
        )
    return (vector[0] / length, vector[1] / length)


def _on_circle(center, radius, angle):
    return (
        center[0] + radius * math.cos(angle),
        center[1] + radius * math.sin(angle),
    )


def _add(left, right):
    return (left[0] + right[0], left[1] + right[1])


def _sub(left, right):
    return (left[0] - right[0], left[1] - right[1])


def _dot(left, right):
    return left[0] * right[0] + left[1] * right[1]


def _avg(*points):
    count = float(len(points))
    return (
        sum(point[0] for point in points) / count,
        sum(point[1] for point in points) / count,
    )


def _dist(left, right):
    return math.hypot(left[0] - right[0], left[1] - right[1])


def _assert_simple(pieces, closed, tol, side_name):
    """Refuse a chain whose offset curves cross away from a joint.

    Adjacent pieces are allowed to meet at the endpoint they share.
    A second hit, or any hit between pieces that do not share a
    vertex, is the chain folding through itself (an hourglass neck,
    a line running back into its own arc).
    """
    n = len(pieces)
    if n < 2:
        return
    joint = max(tol, 1e-7)
    for i in range(n):
        for j in range(i + 1, n):
            adjacent = j == i + 1 or (closed and i == 0 and j == n - 1)
            ends_i = _piece_ends(pieces[i])
            ends_j = _piece_ends(pieces[j])
            for hit in _intersections(pieces[i], pieces[j], joint):
                if adjacent and _near_joint(hit, ends_i, ends_j, joint):
                    continue
                raise OffsetError(
                    f"{side_name} offset crosses itself",
                    code='self_intersection',
                )


def _piece_ends(piece):
    if piece.kind == 'line':
        return (piece.a, piece.b)
    return (
        _on_circle(piece.center, piece.radius, piece.a0),
        _on_circle(piece.center, piece.radius, piece.a0 + piece.sweep),
    )


def _near_joint(hit, ends_a, ends_b, tol):
    for left in ends_a:
        if _dist(hit, left) > tol:
            continue
        for right in ends_b:
            if _dist(left, right) <= tol:
                return True
    return False


def _intersections(left, right, tol):
    if left.kind == 'line' and right.kind == 'line':
        return _segment_segment(left.a, left.b, right.a, right.b, tol)
    if left.kind == 'line' and right.kind == 'arc':
        return _segment_arc(left.a, left.b, right, tol)
    if left.kind == 'arc' and right.kind == 'line':
        return _segment_arc(right.a, right.b, left, tol)
    if left.kind == 'arc' and right.kind == 'arc':
        return _arc_arc(left, right, tol)
    return []


def _segment_segment(a, b, c, d, tol):
    ab = _sub(b, a)
    cd = _sub(d, c)
    lab = math.hypot(ab[0], ab[1])
    lcd = math.hypot(cd[0], cd[1])
    if lab <= tol or lcd <= tol:
        return []
    ua = (ab[0] / lab, ab[1] / lab)
    ub = (cd[0] / lcd, cd[1] / lcd)
    cross = ua[0] * ub[1] - ua[1] * ub[0]
    if abs(cross) < 1e-12:
        rel = _sub(c, a)
        if abs(rel[0] * ua[1] - rel[1] * ua[0]) > tol:
            return []
        def _proj(point):
            return _dot(_sub(point, a), ua)
        lo2, hi2 = sorted((_proj(c), _proj(d)))
        lo, hi = max(0.0, lo2), min(lab, hi2)
        if hi < lo - tol:
            return []
        mid = min(max((lo + hi) / 2.0, 0.0), lab)
        return [_add(a, (ua[0] * mid, ua[1] * mid))]
    rel = _sub(c, a)
    along_a = (rel[0] * ub[1] - rel[1] * ub[0]) / cross
    along_b = (rel[0] * ua[1] - rel[1] * ua[0]) / cross
    if -tol <= along_a <= lab + tol and -tol <= along_b <= lcd + tol:
        clamped = min(max(along_a, 0.0), lab)
        return [_add(a, (ua[0] * clamped, ua[1] * clamped))]
    return []


def _segment_arc(a, b, arc, tol):
    direction = _sub(b, a)
    length = math.hypot(direction[0], direction[1])
    if length <= tol:
        return []
    direction = (direction[0] / length, direction[1] / length)
    hits = []
    for hit in _circle_line(arc.center, arc.radius, a, direction):
        along = _dot(_sub(hit, a), direction)
        if -tol <= along <= length + tol and _hit_on_arc(arc, hit, tol):
            hits.append(hit)
    return hits


def _arc_arc(left, right, tol):
    hits = _circle_circle(
        left.center, left.radius, right.center, right.radius,
    )
    return [
        hit for hit in hits
        if _hit_on_arc(left, hit, tol) and _hit_on_arc(right, hit, tol)
    ]


def _hit_on_arc(piece, hit, tol):
    radial = math.hypot(hit[0] - piece.center[0], hit[1] - piece.center[1])
    if abs(radial - piece.radius) > max(tol, 1e-8):
        return False
    angle = math.atan2(hit[1] - piece.center[1], hit[0] - piece.center[0])
    ang_tol = tol / max(piece.radius, 1e-15)
    return _angle_on_sweep(piece.a0, piece.sweep, angle, ang_tol)


def _angle_on_sweep(start, sweep, angle, ang_tol):
    if sweep >= 0.0:
        delta = (angle - start) % (2.0 * math.pi)
        if delta <= sweep + ang_tol:
            return True
        return delta >= (2.0 * math.pi - ang_tol)
    delta = (start - angle) % (2.0 * math.pi)
    if delta <= -sweep + ang_tol:
        return True
    return delta >= (2.0 * math.pi - ang_tol)
