"""
kenforma.sketch._trim
=====================
Trim a sketch line, arc, or circle. Pure geometry: no Qt, no source
rewrite. The overlay in :mod:`kenforma.ui.sketch_trim` still edits
the file on its own; step 19c points that tool at this module.
This module does not import it. The intersection kernels below are
a port of that file's line / arc / circle maths, aimed at sketch
entities instead of overlay records.

What a trim removes
-------------------
``plan_trim`` projects ``pick_point`` onto the target and deletes
the one span that contains it.

* **Line or arc, pick past the first or last crossing.** That
  dangling end is removed. One shorter curve replaces the target.
* **Line or arc, pick between two crossings.** Only that middle
  span is removed. The target splits into the two outer pieces;
  spans on the far side of those crossings stay attached to them.
* **Circle.** A circle has no end. Two or more crossings divide it
  into arcs; the one that contains the pick is removed and the
  complement stays as a single arc (same centre, same radius,
  positive CCW sweep). A circle between two cutting lines becomes
  that arc. One crossing is an error (:data:`ONE_CROSSING_MESSAGE`),
  not a silent no-op and not the no-intersection message.

Cutters are the sketch's other lines, arcs, and circles. Ellipses,
polylines, and free curves are neither cutters nor targets. A
shared corner — both curves merely ending on the same point — is
not a cut. A crossing has to land in the interior of the target,
and on the finite cutter (a full circle counts along its whole
circumference). Endpoint tests are lengths: a parameter is an end
when the arc length from that end is within :data:`POINT_MATCH_M`
(1 nm), on a line, an arc, or a circle, at either end. A tangency
is one intersection, classified in the same length units.

``plan_trim`` does not modify the sketch. ``Sketch.trim`` applies
the plan. If applying the plan raises, the sketch is restored:
names, points, constraints, and the colour registry are as they
were.

Names
-----
A single replacement inherits the target's name, so
``get_entity(name)`` still finds the curve. A split gives that
name to the first piece, in parameter order, and a fresh auto-name
to each further piece. The new entity has a new id. Pieces are
spliced into the target's place in registration order, so
``to_dict`` keeps the neighbours where they were. The
colour-registry entry for that name and entity type stays when the
replacement has the same type, so the colour does not jump. A
circle that becomes an arc drops the circle entry and registers
the arc. If another entity of the replacement's kind already has
the inherited name, :class:`TrimError` with code ``name_collision``
is raised and nothing is written.

Construction
------------
Trimming a curve that is wrapped as construction does not turn the
pieces into profile geometry. For each wrapper of the target, in
registration order, every created piece is wrapped again. The
wrapper on the first piece reuses the old wrapper's name; further
pieces get fresh construction names. Constraints that name the
wrapper follow the same re-anchor rule as constraints that name
the target.

Constraint rule
---------------
Applied in the constraint's registration order. The result is
deterministic: the same sketch, target, and pick always keep the
same constraints, in the same order.

1. **Untouched.** A constraint that does not reference the removed
   target, nor a construction wrapper dropped with it, is kept as
   the same object.
2. **One replacement, re-anchor.** When the target is replaced by
   exactly one curve of the same support, references to the target
   (and to each of its wrappers) are rewritten onto that
   replacement — and only for kinds that still mean the same thing:

   * line shortened at one end → ``horizontal``, ``vertical``,
     ``parallel``, ``perpendicular``, ``tangent``, ``angle``,
     ``symmetric``;
   * circle or arc replaced by one arc of the same centre and
     radius → ``radius``, ``concentric``, ``equal``, ``tangent``,
     ``angle``, ``symmetric``.

   ``tangent``, ``angle``, and ``symmetric`` are defined on the
   full supporting curve, not on the finite span, so they survive a
   single replacement. Dropping them would free a degree of freedom.
   ``equal`` here is the circle/arc form (equal radii). The
   rewritten constraint is a new ``ConstraintExpr``. ``value`` and
   every other operand stay as they were.
3. **``on_curve(P)`` follows P.** It is not tied to "the" replacement.
   Project P onto the finite pieces (within :data:`POINT_MATCH_M`).
   If one piece contains P, the constraint is rewritten onto that
   piece — a split included, so a point on an outer piece is not
   dropped. If P lies on the span that was removed, the constraint
   is dropped: it named material that is gone. If P is on the
   supporting curve but on neither a remaining piece nor the removed
   span (past an end of the original curve), it stays on the nearest
   remaining piece, because it was not on the material that went
   away. A point that is not on the supporting curve at all — an
   unsolved ``on_curve``, for example (1, 0.5) against a horizontal
   line — follows that same nearest piece. A constraint that named
   a construction wrapper is rewritten onto that wrapper's
   replacement for the same piece. ``on_curve(P, dest)`` is dropped
   when P is an endpoint of ``dest``: the residual is identically
   zero, and leaving it would still subtract one from the estimator.
4. **Otherwise drop.** A constraint that names the removed target
   or its wrapper is deleted when the kind is not in those lists,
   and — except ``on_curve`` — whenever the target was split into
   two pieces. A split does not copy ``horizontal`` or the
   full-curve kinds above onto either outer piece. Kinds that name
   the span rather than the support — ``length``, ``midpoint``,
   ``equal`` on a line, ``coincident``, ``distance``, ``inside``,
   ``taller``, and the rest — are dropped even for one replacement.

An outer piece reuses the removed line's own endpoint object when
that end survives, before any other point within
:data:`POINT_MATCH_M` — including the sketch origin, which shares
``(0, 0)`` with a line that starts there. A new intersection
reuses an existing point within that tolerance (earliest in
registration order on a tie), and a T-junction reuses the cutter's
endpoint when that is the point within tolerance. Otherwise a
point is minted.

A line end that a cutter produced is tied with
``on_curve(P, cutter)``. The tie is added for a reused point as
well as a minted one. It is skipped when P is already an endpoint
or the centre of that cutter — the T-junction, where the incidence
is the point itself — or when an equivalent ``on_curve(P, cutter)``
is already present. A self-referencing ``on_curve(P, own line)``
is the case dropped above.

The endpoint the trim cut away is deleted when nothing still
references it: no entity start, end, or centre, no constraint, no
construction wrapper, and it is not the sketch origin. Anything
that still names that point keeps it. With the orphan gone, an
ordinary crossing moves the kept line from 3 DOF to 2 (delta
**−1**): the free end (2) is replaced by a point tied to the
cutter (1). A T-junction is **−2**: the line shares the cutter's
endpoint, so the removed end's 2 DOF leave and no new point is
charged.

Arc ends stay untied. A circle or an arc stores a centre, a radius
and angles; it has no endpoint points, and the solver has no
arc-angle variables. Tying those ends needs endpoint points or
angle variables, a kernel extension, and that extension is waived
for backlog 19a. With the ends untied, circle → arc changes the
counts by **+2 geometric** (a circle is 3, a free arc is 5, and no
incidence is added), **+1 estimator**
(:meth:`Sketch.degrees_of_freedom` charges an arc 2 and a circle 1,
and does not charge the arc's radius — the 9a/9d miscount), and
**0 solver** (both get ``{name}_r``, and there are no arc-angle
variables).

Profile
-------
A trimmed circle leaves ``_circles`` and becomes an arc in
``_arcs``. ``_arcs`` is in ``Part._BUILDABLE_COLLECTIONS``, so that
arc is still a profile. Cutters that are themselves lines,
polylines, circles, ellipses, or arcs still count as a profile.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import pint

from kenforma.units import Q_, meter, radian

from kenforma.sketch._base import ConstraintExpr, Point2D, SketchEntity
from kenforma.sketch._entities_curve import (
    SketchCircle, SketchConstruction, SketchCurve, SketchEllipse,
    SketchPolyline,
)
from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint


#: Parallel when |det| / (|b| |d|) is at most this sine.
_PARALLEL_SINE = 1e-12

#: Two sketch positions this close (SI metres) are the same vertex.
#: 1 nm — the same coincident tolerance as polygon validation, so a
#: trim does not weld two vertices a real profile would keep apart.
#: Endpoint tests, tangency, and coincident circles use this length.
POINT_MATCH_M = 1e-9

#: A replacement shorter than this is refused rather than stored.
_MIN_PIECE_M = 1e-9
_MIN_SWEEP_RAD = 1e-9

_TWO_PI = 2.0 * math.pi

NO_INTERSECTION_MESSAGE = (
    'That curve does not cross another sketch line, arc, or circle.'
)
ONE_CROSSING_MESSAGE = (
    'That circle is crossed only once; trimming a circle needs two crossings.'
)
NOT_IN_SKETCH_MESSAGE = 'That entity is not in this sketch.'
NOT_ON_CURVE_MESSAGE = 'That pick is not on the curve.'
ON_CROSSING_MESSAGE = (
    'That pick is on a crossing, not on a portion to remove.'
)
NO_LENGTH_MESSAGE = 'That trim would leave a curve with no length.'


class TrimError(ValueError):
    """A trim that cannot be planned or applied.

    ``code`` is stable for the sketch Trim tool and for tests:

    * ``no_intersection`` — nothing crosses the target
      (:data:`NO_INTERSECTION_MESSAGE`)
    * ``one_crossing`` — a circle has only one crossing
      (:data:`ONE_CROSSING_MESSAGE`)
    * ``on_crossing`` — the pick lands on a crossing
    * ``not_on_curve`` — the pick's projection misses the finite curve
    * ``no_length`` — the target or a replacement has no length
    * ``unsupported_kind`` — not a line, arc, or circle, or the arc
      covers a full turn or more
    * ``not_in_sketch`` — the target is not in this sketch
    * ``name_collision`` — the inherited name is already used
    """

    def __init__(self, message, *, code):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class LinePiece:
    """A line that replaces part of the trimmed target, in SI metres.

    ``start_cutter`` / ``end_cutter`` are the curve that produced
    that end, or None when the end is an endpoint of the original
    line. An end with a cutter is tied with ``on_curve`` unless
    the point already belongs to that cutter or the tie exists.
    """

    start: tuple
    end: tuple
    start_cutter: object = None
    end_cutter: object = None


@dataclass(frozen=True)
class ArcPiece:
    """An arc that replaces part of the trimmed target.

    ``start_angle`` and ``sweep_angle`` are radians. A circle's
    replacement has a positive CCW sweep strictly less than 2π.
    """

    center: tuple
    radius: float
    start_angle: float
    sweep_angle: float


@dataclass(frozen=True)
class TrimPlan:
    """What :meth:`Sketch.trim` will do.

    ``removed`` is the clicked entity; it is deleted.
    ``pieces`` are the curves that take its place, in parameter
    order along the original curve. The span that contained the
    pick is the one that is absent.
    """

    removed: SketchEntity
    pieces: tuple


@dataclass(frozen=True)
class _Crossing:
    """An intersection, with ``t`` in the target's parameter."""

    t: float
    uv: tuple
    other: object
    other_t: float


# Kinds that still describe one replacement on the same support.
# A split (two pieces) re-anchors none of these. ``on_curve`` is
# not in the sets: it follows the point, including onto one piece
# of a split (see ``_reanchor_on_curve``). ``tangent``, ``angle``,
# and ``symmetric`` stay on a single replacement; dropping them
# would free a degree of freedom.
_LINE_REANCHOR = frozenset({
    'horizontal', 'vertical', 'parallel', 'collinear', 'perpendicular',
    'tangent', 'angle', 'symmetric',
})
_ARC_REANCHOR = frozenset({
    'radius', 'concentric', 'equal',
    'tangent', 'angle', 'symmetric',
})


# ── Public API ────────────────────────────────────────────────────────────────

def plan_trim(sketch, target, pick_point) -> TrimPlan:
    """The trim of ``target`` at ``pick_point``, without applying it.

    ``pick_point`` is a :class:`SketchPoint`, a :class:`Point2D`
    (SI metres), or a pair of length Quantities. It is projected
    onto the target: a line uses the parameter along the segment,
    an arc or a circle uses the direction from the centre. The
    point does not have to sit on the stroke, but its projection
    does have to land on the finite curve.
    """
    _require_in_sketch(sketch, target)
    xy = _pick_xy(pick_point)
    if isinstance(target, SketchLine):
        pieces = _plan_line(sketch, target, xy)
    elif isinstance(target, SketchArc):
        pieces = _plan_arc(sketch, target, xy)
    elif isinstance(target, SketchCircle):
        pieces = _plan_circle(sketch, target, xy)
    else:
        _refuse_kind(target)
    _reject_tiny(pieces)
    return TrimPlan(removed=target, pieces=tuple(pieces))


def apply_trim(sketch, target, pick_point):
    """Apply :func:`plan_trim` and return the new entities, in order.

    Planning errors leave the sketch untouched. If building the
    replacement raises, the sketch (entities, stores, constraints,
    name counters, colour registry) is restored.
    """
    plan = plan_trim(sketch, target, pick_point)
    _require_inherited_name(sketch, plan)
    snapshot = _snapshot(sketch)
    try:
        created = _apply_plan(sketch, plan)
    except Exception:
        _restore(sketch, snapshot)
        raise
    return tuple(created)


# ── Planning ──────────────────────────────────────────────────────────────────

def _plan_line(sketch, line: SketchLine, xy) -> list:
    start, end = _line_ends(line)
    scale = _span_length(start, end)
    t_click = _param(xy, start, end)
    if t_click is None:
        _fail('That line has no length to trim.', 'no_length')
    t_click = _accept_param(t_click, scale)
    if t_click is None:
        _fail(NOT_ON_CURVE_MESSAGE, 'not_on_curve')
    cuts = _unique(
        (
            hit for other in _cutters(sketch, line)
            for hit in _line_hits(line, other)
        ),
        scale,
    )
    return _open_spans(cuts, t_click, scale, _line_span(start, end, cuts, scale))


def _plan_arc(sketch, arc: SketchArc, xy) -> list:
    _require_arc(arc)
    scale = _arc_length(arc)
    t_click = _arc_t_at(arc, xy)
    if t_click is None:
        _fail(NOT_ON_CURVE_MESSAGE, 'not_on_curve')
    t_click = _accept_param(t_click, scale)
    if t_click is None:
        _fail(NOT_ON_CURVE_MESSAGE, 'not_on_curve')
    cuts = _unique(
        (
            hit for other in _cutters(sketch, arc)
            for hit in _arc_hits(arc, other)
        ),
        scale,
    )
    return _open_spans(cuts, t_click, scale, _arc_span(arc))


def _plan_circle(sketch, circle: SketchCircle, xy) -> list:
    radius = _require_radius(circle)
    centre = (circle.center.x, circle.center.y)
    pick = _direction(xy, centre, 'circle')
    cuts = []
    for other in _cutters(sketch, circle):
        cuts.extend(_circle_hits(circle, other))
    angles = _unique_angles(cuts, radius)
    if not angles:
        _fail(NO_INTERSECTION_MESSAGE, 'no_intersection')
    if len(angles) < 2:
        _fail(ONE_CROSSING_MESSAGE, 'one_crossing')
    if any(_ang_dist(angle, pick) * radius <= POINT_MATCH_M for angle in angles):
        _fail(ON_CROSSING_MESSAGE, 'on_crossing')
    gap_start, gap = _gap_containing(angles, pick, radius)
    # ``gap_start`` is the CCW-first bound of the removed gap; the
    # kept arc begins at the other bound.
    kept_start = _wrap_2pi(gap_start + gap)
    kept_sweep = _TWO_PI - gap
    return [ArcPiece(centre, radius, kept_start, kept_sweep)]


def _open_spans(cuts, t_click, scale, span_at) -> list:
    cuts = _unique(cuts, scale)
    if not cuts:
        _fail(NO_INTERSECTION_MESSAGE, 'no_intersection')
    if any(abs(hit.t - t_click) * scale <= POINT_MATCH_M for hit in cuts):
        _fail(ON_CROSSING_MESSAGE, 'on_crossing')
    bounds = [0.0] + [hit.t for hit in cuts] + [1.0]
    index = 0
    for i in range(len(bounds) - 1):
        if bounds[i] <= t_click <= bounds[i + 1]:
            index = i
            break
    if index == 0:
        ranges = ((bounds[1], 1.0),)
    elif index == len(bounds) - 2:
        ranges = ((0.0, bounds[-2]),)
    else:
        # The clicked middle span drops out. The two outer pieces
        # keep everything on either side of it, including further
        # crossings that were not the boundary of this span.
        ranges = ((0.0, bounds[index]), (bounds[index + 1], 1.0))
    return [span_at(t0, t1) for t0, t1 in ranges]


def _line_span(start, end, cuts, scale):
    def classify(t):
        if t * scale <= POINT_MATCH_M:
            return start, None
        if (1.0 - t) * scale <= POINT_MATCH_M:
            return end, None
        for hit in cuts:
            if abs(hit.t - t) * scale <= POINT_MATCH_M:
                return hit.uv, hit.other
        return _point_on(start, end, t), None

    def span(t0, t1):
        p0, c0 = classify(t0)
        p1, c1 = classify(t1)
        return LinePiece(p0, p1, c0, c1)

    return span


def _arc_span(arc: SketchArc):
    centre = (arc.center.x, arc.center.y)
    radius = float(arc.radius)
    start = float(arc.start_angle)
    sweep = float(arc.sweep_angle)

    def span(t0, t1):
        return ArcPiece(
            centre, radius,
            start + t0 * sweep,
            (t1 - t0) * sweep,
        )

    return span


def _gap_containing(angles, pick, radius):
    """``(start_angle, ccw_sweep)`` of the gap that holds ``pick``."""
    count = len(angles)
    for i in range(count):
        a0 = angles[i]
        a1 = angles[(i + 1) % count]
        gap = _ccw_delta(a0, a1)
        if gap * radius <= POINT_MATCH_M:
            continue
        rel = _ccw_delta(a0, pick)
        if POINT_MATCH_M < rel * radius < gap * radius - POINT_MATCH_M:
            return a0, gap
    _fail(ON_CROSSING_MESSAGE, 'on_crossing')


# ── Crossings ─────────────────────────────────────────────────────────────────

def _cutters(sketch, target) -> list:
    found = []
    for entity in sketch._entities:
        if entity is target:
            continue
        if isinstance(entity, (SketchLine, SketchArc, SketchCircle)):
            found.append(entity)
    return found


def _line_hits(line: SketchLine, other) -> list:
    if isinstance(other, SketchLine):
        return _line_line(line, other)
    if isinstance(other, SketchArc):
        return _line_with_arc(line, other, line_is_target=True)
    if isinstance(other, SketchCircle):
        return _line_with_circle(line, other, line_is_target=True)
    return []


def _arc_hits(arc: SketchArc, other) -> list:
    if isinstance(other, SketchLine):
        return _arc_with_line(arc, other)
    if isinstance(other, SketchArc):
        return _arc_with_arc(arc, other)
    if isinstance(other, SketchCircle):
        return _arc_with_circle(arc, other)
    return []


def _circle_hits(circle: SketchCircle, other) -> list:
    if isinstance(other, SketchLine):
        return _circle_with_line(circle, other)
    if isinstance(other, SketchArc):
        return _circle_with_arc(circle, other)
    if isinstance(other, SketchCircle):
        return _circle_with_circle(circle, other)
    return []


def _line_line(line: SketchLine, other: SketchLine) -> list:
    start, end = _line_ends(line)
    other_start, other_end = _line_ends(other)
    got = _intersect_params(start, end, other_start, other_end)
    if got is None:
        return []
    t, u = got
    scale = _span_length(start, end)
    other_scale = _span_length(other_start, other_end)
    t = _accept_param(t, scale)
    u = _accept_param(u, other_scale)
    if t is None or u is None:
        return []
    if _endpoint(t, scale) and _endpoint(u, other_scale):
        return []
    if not _interior(t, scale):
        return []
    return [_Crossing(t=t, uv=_point_on(start, end, t), other=other, other_t=u)]


def _line_with_circle(line, circle, *, line_is_target: bool) -> list:
    start, end = _line_ends(line)
    scale = _span_length(start, end)
    centre = (circle.center.x, circle.center.y)
    radius = _require_radius(circle)
    found = []
    for raw in _line_circle_ts(start, end, centre, radius):
        t = _accept_param(raw, scale)
        if t is None:
            continue
        uv = _point_on(start, end, t)
        ang = _wrap_2pi(math.atan2(uv[1] - centre[1], uv[0] - centre[0]))
        if line_is_target:
            if not _interior(t, scale):
                continue
            found.append(_Crossing(t=t, uv=uv, other=circle, other_t=ang))
        else:
            found.append(_Crossing(t=ang, uv=uv, other=line, other_t=t))
    return found


def _line_with_arc(line, arc, *, line_is_target: bool) -> list:
    if not _arc_ready(arc):
        return []
    start, end = _line_ends(line)
    scale = _span_length(start, end)
    arc_scale = _arc_length(arc)
    centre = (arc.center.x, arc.center.y)
    radius = _require_radius(arc)
    found = []
    for raw in _line_circle_ts(start, end, centre, radius):
        t = _accept_param(raw, scale)
        if t is None:
            continue
        uv = _point_on(start, end, t)
        ang = math.atan2(uv[1] - centre[1], uv[0] - centre[0])
        u = _accept_param(_arc_param(ang, arc.start_angle, arc.sweep_angle), arc_scale)
        if u is None:
            continue
        if _endpoint(t, scale) and _endpoint(u, arc_scale):
            continue
        if line_is_target:
            if not _interior(t, scale):
                continue
            found.append(_Crossing(t=t, uv=uv, other=arc, other_t=u))
        else:
            if not _interior(u, arc_scale):
                continue
            found.append(_Crossing(t=u, uv=uv, other=line, other_t=t))
    return found


def _arc_with_line(arc, line) -> list:
    return _line_with_arc(line, arc, line_is_target=False)


def _arc_with_circle(arc, circle) -> list:
    if not _arc_ready(arc):
        return []
    arc_scale = _arc_length(arc)
    points = _circle_circle_uvs(
        (arc.center.x, arc.center.y), _require_radius(arc),
        (circle.center.x, circle.center.y), _require_radius(circle),
    )
    found = []
    for uv in points:
        t = _arc_t_at(arc, uv)
        if t is None:
            continue
        t = _accept_param(t, arc_scale)
        if t is None or not _interior(t, arc_scale):
            continue
        ang = _direction(uv, (circle.center.x, circle.center.y), 'circle')
        found.append(_Crossing(t=t, uv=uv, other=circle, other_t=ang))
    return found


def _arc_with_arc(arc, other) -> list:
    if not _arc_ready(arc) or not _arc_ready(other):
        return []
    arc_scale = _arc_length(arc)
    other_scale = _arc_length(other)
    points = _circle_circle_uvs(
        (arc.center.x, arc.center.y), _require_radius(arc),
        (other.center.x, other.center.y), _require_radius(other),
    )
    found = []
    for uv in points:
        t = _arc_t_at(arc, uv)
        u = _arc_t_at(other, uv)
        if t is None or u is None:
            continue
        t = _accept_param(t, arc_scale)
        u = _accept_param(u, other_scale)
        if t is None or u is None:
            continue
        if not _interior(t, arc_scale):
            continue
        if _endpoint(t, arc_scale) and _endpoint(u, other_scale):
            continue
        found.append(_Crossing(t=t, uv=uv, other=other, other_t=u))
    return found


def _circle_with_line(circle, line) -> list:
    return _line_with_circle(line, circle, line_is_target=False)


def _circle_with_arc(circle, arc) -> list:
    if not _arc_ready(arc):
        return []
    arc_scale = _arc_length(arc)
    points = _circle_circle_uvs(
        (circle.center.x, circle.center.y), _require_radius(circle),
        (arc.center.x, arc.center.y), _require_radius(arc),
    )
    found = []
    for uv in points:
        u = _arc_t_at(arc, uv)
        if u is None:
            continue
        u = _accept_param(u, arc_scale)
        if u is None:
            continue
        ang = _direction(uv, (circle.center.x, circle.center.y), 'circle')
        found.append(_Crossing(t=ang, uv=uv, other=arc, other_t=u))
    return found


def _circle_with_circle(circle, other) -> list:
    points = _circle_circle_uvs(
        (circle.center.x, circle.center.y), _require_radius(circle),
        (other.center.x, other.center.y), _require_radius(other),
    )
    centre = (circle.center.x, circle.center.y)
    return [
        _Crossing(
            t=_direction(uv, centre, 'circle'),
            uv=uv,
            other=other,
            other_t=_direction(uv, (other.center.x, other.center.y), 'circle'),
        )
        for uv in points
    ]


# ── Apply ─────────────────────────────────────────────────────────────────────

def _require_inherited_name(sketch, plan: TrimPlan) -> None:
    """Refuse, before any write, when the inherited name is taken."""
    _prefix, store = _piece_dest(sketch, plan.removed)
    name = plan.removed.name
    if name in store and store[name] is not plan.removed:
        kind = 'arc' if store is sketch._arcs else 'line'
        _fail(
            f"Trim cannot reuse the name '{name}'; "
            f"another {kind} already has it.",
            'name_collision',
        )


def _apply_plan(sketch, plan: TrimPlan) -> list:
    wrappers = _wrappers_of(sketch, plan.removed)
    names, wrap_names, counters = _piece_names(sketch, plan, wrappers)
    original = list(sketch._entities)
    sketch._counters.update(counters)
    _drop_stores(sketch, {plan.removed, *wrappers})
    if isinstance(plan.removed, SketchCircle):
        _forget_color(plan.removed)
    created = []
    ties = []
    for piece, name in zip(plan.pieces, names):
        entity, piece_ties = _build_piece(sketch, plan, piece, name)
        created.append(entity)
        ties.extend(piece_ties)
    wrapper_pairs = []
    for wrapper, born_names in zip(wrappers, wrap_names):
        born = [
            sketch.construction(piece, name=name)
            for piece, name in zip(created, born_names)
        ]
        wrapper_pairs.append((wrapper, born))
    _splice(sketch, original, plan.removed, created, wrapper_pairs)
    _rewrite_constraints(sketch, plan, created, wrapper_pairs)
    _tie_new_line_ends(sketch, ties)
    _drop_unreferenced_line_ends(sketch, plan.removed)
    return created


def _piece_dest(sketch, removed):
    if isinstance(removed, SketchLine):
        return 'L', sketch._lines
    return 'A', sketch._arcs


def _piece_names(sketch, plan: TrimPlan, wrappers) -> tuple:
    """Names for pieces and for each wrapper's new pieces, plus counters.

    Pure aside from reading the sketch: the caller writes
    ``_counters`` only once it is committed to the edit.
    """
    prefix, store = _piece_dest(sketch, plan.removed)
    reserved = {plan.removed.name}
    counters = dict(sketch._counters)
    names = [plan.removed.name]
    for _piece in plan.pieces[1:]:
        name, counters[prefix] = _peek_free(
            prefix, store, reserved, counters.get(prefix, 0))
        reserved.add(name)
        names.append(name)
    wrap_names = []
    for wrapper in wrappers:
        reserved.add(wrapper.name)
        born = [wrapper.name]
        for _piece in plan.pieces[1:]:
            name, counters['CL'] = _peek_free(
                'CL', sketch._constructions, reserved,
                counters.get('CL', 0))
            reserved.add(name)
            born.append(name)
        wrap_names.append(born)
    return names, wrap_names, counters


def _peek_free(prefix, store, reserved, start) -> tuple:
    n = start
    while True:
        candidate = f'{prefix}{n}'
        n += 1
        if candidate not in store and candidate not in reserved:
            return candidate, n


def _build_piece(sketch, plan: TrimPlan, piece, name):
    prefer = []
    if isinstance(plan.removed, SketchLine):
        prefer = [plan.removed.start, plan.removed.end]
    if isinstance(piece, LinePiece):
        start = _point_for(sketch, piece.start, prefer, forbid=())
        end = _point_for(sketch, piece.end, prefer, forbid=(start,))
        span = math.hypot(end.x - start.x, end.y - start.y)
        if span < _MIN_PIECE_M:
            _fail(NO_LENGTH_MESSAGE, 'no_length')
        line = sketch.line(start, end, name=name)
        ties = []
        if piece.start_cutter is not None:
            ties.append((start, piece.start_cutter))
        if piece.end_cutter is not None:
            ties.append((end, piece.end_cutter))
        return line, ties
    if isinstance(piece, ArcPiece):
        centre = _arc_centre(sketch, plan.removed, piece)
        arc = sketch.arc(
            centre,
            Q_(piece.radius, meter),
            Q_(piece.start_angle, radian),
            Q_(piece.sweep_angle, radian),
            name=name,
        )
        # Arc ends stay untied: there is no endpoint point to constrain.
        return arc, []
    _fail(f'A trim plan cannot build a {type(piece).__name__}.', 'unsupported_kind')


def _arc_centre(sketch, removed, piece: ArcPiece) -> SketchPoint:
    """The replacement arc keeps the removed curve's centre point."""
    if isinstance(removed, (SketchArc, SketchCircle)):
        centre = removed.center
        if _close(centre, piece.center):
            return centre
    return _point_for(sketch, piece.center, prefer=(), forbid=())


def _wrappers_of(sketch, target) -> list:
    return [
        entity for entity in sketch._entities
        if isinstance(entity, SketchConstruction) and entity.underlying is target
    ]


def _drop_stores(sketch, removed: set) -> None:
    stores = (
        sketch._points, sketch._lines, sketch._arcs, sketch._circles,
        sketch._ellipses, sketch._polylines, sketch._constructions,
        sketch._curves,
    )
    for store in stores:
        for name, entity in list(store.items()):
            if entity in removed:
                del store[name]


def _forget_color(entity) -> None:
    entity._registry._registry.pop((entity.name, entity.entity_type), None)


def _order_stores(sketch) -> None:
    """Make each entity dict follow ``_entities``.

    ``sketch.line`` and ``sketch.arc`` append, so a replaced curve
    lands at the end of ``_lines`` or ``_arcs``. Face names walk that
    dict from the first key, so the name-keeping piece has to stay
    where it was registered. Trim does not call this: its store order
    is the #2514 behaviour.

    Only ``Sketch.split`` and ``Sketch.extend`` call this. A kernel
    ``trim`` that re-appended a line, followed by a split or extend
    in the same session, moves that trimmed line back to its
    ``_entities`` index, so an unrelated edit can shift its
    ``side_N``. Existing files never call the new API, and trim's
    own re-append stays the #2514 follow-up.
    """
    stores = (
        sketch._points, sketch._lines, sketch._arcs, sketch._circles,
        sketch._ellipses, sketch._polylines, sketch._constructions,
        sketch._curves,
    )
    snapshots = [
        {id(entity): name for name, entity in store.items()}
        for store in stores
    ]
    for store, ids in zip(stores, snapshots):
        ordered = {}
        for entity in sketch._entities:
            name = ids.get(id(entity))
            if name is None or name in ordered:
                continue
            ordered[name] = entity
        for name, entity in store.items():
            if name not in ordered:
                ordered[name] = entity
        store.clear()
        store.update(ordered)


def _splice(sketch, original, target, created, wrapper_pairs) -> None:
    """Put the new curves where the target sat, and new points just before them.

    ``sketch.point`` / ``sketch.line`` / ``sketch.construction`` append.
    The rebuilt list is the original registration order with the
    target and its wrappers replaced, so neighbours do not move.
    """
    born = {id(wrapper): pieces for wrapper, pieces in wrapper_pairs}
    placed = {id(piece) for piece in created}
    for pieces in born.values():
        placed.update(id(piece) for piece in pieces)
    original_ids = {id(entity) for entity in original}
    minted = [
        entity for entity in sketch._entities
        if id(entity) not in original_ids and id(entity) not in placed
    ]
    rebuilt = []
    for entity in original:
        if entity is target:
            rebuilt.extend(minted)
            rebuilt.extend(created)
        elif id(entity) in born:
            rebuilt.extend(born[id(entity)])
        else:
            rebuilt.append(entity)
    sketch._entities = rebuilt


def _tie_new_line_ends(sketch, ties) -> None:
    """``on_curve(P, cutter)`` for each line end a cutter produced.

    A reused point is tied the same way as a minted one. The tie is
    skipped when P is already an endpoint or the centre of that
    cutter, and when an equivalent ``on_curve`` is already present.
    """
    fresh = []
    seen = set()
    for point, cutter in ties:
        if cutter is None:
            continue
        key = (id(point), id(_underlying(cutter)))
        if key in seen or _incident_to_cutter(point, cutter):
            continue
        if _already_on_curve(sketch, point, cutter):
            continue
        seen.add(key)
        fresh.append(sketch.on_curve(point, cutter))
    if fresh:
        sketch.constrain(*fresh)


def _already_on_curve(sketch, point, cutter) -> bool:
    """True when some ``on_curve`` already puts ``point`` on ``cutter``."""
    geom = _underlying(cutter)
    for expr in sketch._constraints:
        if expr.kind != 'on_curve':
            continue
        held, curve = _on_curve_operands(expr)
        if held is point and curve is not None and _underlying(curve) is geom:
            return True
    return False


def _incident_to_cutter(point, cutter) -> bool:
    """True when ``point`` is an endpoint or the centre of ``cutter``."""
    geom = _underlying(cutter)
    if isinstance(geom, SketchLine):
        return point is geom.start or point is geom.end
    return getattr(geom, 'center', None) is point


def _underlying(entity):
    """The entity under any construction wrappers, or ``entity`` itself."""
    seen = set()
    current = entity
    while isinstance(current, SketchConstruction):
        if id(current) in seen:
            return current
        seen.add(id(current))
        current = current.underlying
    return current


def _drop_unreferenced_line_ends(sketch, removed) -> None:
    """Delete a trimmed-away line end that nothing still names.

    Kept when an entity uses it as a start, end, or centre, when a
    constraint or a construction wrapper names it, and when it is
    the sketch origin. The check runs after re-anchoring and tying,
    inside the same snapshot as the rest of the edit.
    """
    if not isinstance(removed, SketchLine):
        return
    for point in (removed.start, removed.end):
        if _point_still_needed(sketch, point):
            continue
        _forget_point(sketch, point)


def _point_still_needed(sketch, point) -> bool:
    if point is sketch._origin:
        return True
    for entity in sketch._entities:
        if entity is point:
            continue
        if _entity_uses_point(entity, point):
            return True
    return any(_mentions(expr, point) for expr in sketch._constraints)


def _entity_uses_point(entity, point) -> bool:
    if isinstance(entity, SketchConstruction):
        return entity.underlying is point
    if getattr(entity, 'start', None) is point or getattr(entity, 'end', None) is point:
        return True
    return getattr(entity, 'center', None) is point


def _forget_point(sketch, point) -> None:
    if point is getattr(sketch, 'origin', None):
        return
    for name, entity in list(sketch._points.items()):
        if entity is point:
            del sketch._points[name]
    sketch._entities = [
        entity for entity in sketch._entities if entity is not point
    ]
    _forget_color(point)


def _rewrite_constraints(sketch, plan: TrimPlan, created, wrapper_pairs) -> None:
    replacement = _reanchor_target(plan, created)
    kinds = _reanchor_kinds(plan, replacement)
    mapping = {}
    if replacement is not None:
        mapping[plan.removed] = replacement
        for old, born in wrapper_pairs:
            if born:
                mapping[old] = born[0]
    removed = {plan.removed, *(old for old, _born in wrapper_pairs)}
    kept = []
    for expr in sketch._constraints:
        if not any(_mentions(expr, item) for item in removed):
            kept.append(expr)
            continue
        if expr.kind == 'on_curve':
            updated = _reanchor_on_curve(plan, created, wrapper_pairs, expr)
            if updated is not None:
                kept.append(updated)
            continue
        if not mapping or expr.kind not in kinds:
            continue
        updated = expr
        for old, new in mapping.items():
            if _mentions(updated, old):
                updated = _substitute(updated, old, new)
        kept.append(updated)
    sketch._constraints[:] = kept


def _reanchor_on_curve(plan, created, wrapper_pairs, expr):
    """Move ``on_curve(P)`` onto the piece that contains P, or drop it.

    Dropped when P lies on the span this trim removed, and when P
    is an endpoint of the piece it would move onto (that
    ``on_curve`` is identically zero). A split keeps the constraint
    on the outer piece that contains P. A point on the supporting
    curve but outside the original span, and a point off the
    supporting curve entirely, stays on the nearest remaining piece.
    """
    point, curve = _on_curve_operands(expr)
    if not isinstance(point, SketchPoint) or curve is None:
        return None
    index = _on_curve_piece_index(plan, (point.x, point.y))
    if index is None:
        return None
    dest = created[index]
    for old, born in wrapper_pairs:
        if curve is old and index < len(born):
            dest = born[index]
            break
    if not _mentions(expr, curve):
        curve = plan.removed
    if _is_own_endpoint(point, dest):
        return None
    return _substitute(expr, curve, dest)


def _is_own_endpoint(point, dest) -> bool:
    """True when ``on_curve(point, dest)`` would name dest's own end."""
    line = _underlying(dest)
    return isinstance(line, SketchLine) and (
        point is line.start or point is line.end
    )


def _on_curve_operands(expr):
    if isinstance(expr.lhs, SketchPoint):
        return expr.lhs, expr.rhs
    if isinstance(expr.rhs, SketchPoint):
        return expr.rhs, expr.lhs
    return None, None


def _on_curve_piece_index(plan: TrimPlan, xy):
    hits = [
        i for i, piece in enumerate(plan.pieces)
        if _span_distance(piece, xy) <= POINT_MATCH_M
    ]
    if hits:
        return hits[0]
    if _on_removed_span(plan, xy):
        return None
    return _nearest_piece_index(plan, xy)


def _nearest_piece_index(plan: TrimPlan, xy) -> int:
    best_i = 0
    best_d = math.inf
    for i, piece in enumerate(plan.pieces):
        dist = _span_distance(piece, xy)
        if dist < best_d:
            best_d = dist
            best_i = i
    return best_i


def _on_removed_span(plan: TrimPlan, xy) -> bool:
    """True when ``xy`` lies on the original curve and on no piece."""
    removed = plan.removed
    if isinstance(removed, SketchLine):
        start = (removed.start.x, removed.start.y)
        end = (removed.end.x, removed.end.y)
        on_original = _dist_to_segment(start, end, xy) <= POINT_MATCH_M
    elif isinstance(removed, SketchCircle):
        centre = (removed.center.x, removed.center.y)
        on_original = (
            abs(math.hypot(xy[0] - centre[0], xy[1] - centre[1]) - float(removed.radius))
            <= POINT_MATCH_M
        )
    elif isinstance(removed, SketchArc):
        original = ArcPiece(
            (removed.center.x, removed.center.y),
            float(removed.radius),
            float(removed.start_angle),
            float(removed.sweep_angle),
        )
        on_original = _span_distance(original, xy) <= POINT_MATCH_M
    else:
        return False
    if not on_original:
        return False
    return all(_span_distance(piece, xy) > POINT_MATCH_M for piece in plan.pieces)


def _span_distance(piece, xy) -> float:
    """Distance from ``xy`` to the finite line or arc piece."""
    if isinstance(piece, LinePiece):
        return _dist_to_segment(piece.start, piece.end, xy)
    if not isinstance(piece, ArcPiece):
        return math.inf
    dx = xy[0] - piece.center[0]
    dy = xy[1] - piece.center[1]
    ang = math.atan2(dy, dx)
    t = _arc_param(ang, piece.start_angle, piece.sweep_angle)
    scale = abs(piece.sweep_angle) * piece.radius
    if _accept_param(t, scale) is not None:
        return abs(math.hypot(dx, dy) - piece.radius)
    ends = (
        _arc_end_xy(piece, 0.0),
        _arc_end_xy(piece, 1.0),
    )
    return min(math.hypot(xy[0] - px, xy[1] - py) for px, py in ends)


def _arc_end_xy(piece: ArcPiece, t: float) -> tuple:
    ang = piece.start_angle + t * piece.sweep_angle
    return (
        piece.center[0] + piece.radius * math.cos(ang),
        piece.center[1] + piece.radius * math.sin(ang),
    )


def _dist_to_segment(start, end, xy) -> float:
    t = _param(xy, start, end)
    if t is None:
        return math.hypot(xy[0] - start[0], xy[1] - start[1])
    foot = _point_on(start, end, min(1.0, max(0.0, t)))
    return math.hypot(xy[0] - foot[0], xy[1] - foot[1])


def _reanchor_target(plan: TrimPlan, created):
    if len(created) != 1 or len(plan.pieces) != 1:
        return None
    piece = plan.pieces[0]
    created_one = created[0]
    if isinstance(plan.removed, SketchLine) and isinstance(piece, LinePiece):
        return created_one
    if isinstance(plan.removed, (SketchArc, SketchCircle)) \
            and isinstance(piece, ArcPiece) \
            and isinstance(created_one, SketchArc):
        same_centre = _close(plan.removed.center, piece.center)
        same_radius = abs(float(plan.removed.radius) - piece.radius) <= _MIN_PIECE_M
        if same_centre and same_radius:
            return created_one
    return None


def _reanchor_kinds(plan: TrimPlan, replacement) -> frozenset:
    if replacement is None:
        return frozenset()
    if isinstance(plan.removed, SketchLine):
        return _LINE_REANCHOR
    return _ARC_REANCHOR


def _mentions(expr: ConstraintExpr, entity) -> bool:
    if expr.lhs is entity or expr.rhs is entity:
        return True
    return any(value is entity for value in expr.params.values())


def _substitute(expr: ConstraintExpr, old, new) -> ConstraintExpr:
    def swap(value):
        return new if value is old else value

    return ConstraintExpr(
        kind=expr.kind,
        lhs=swap(expr.lhs),
        rhs=swap(expr.rhs),
        value=expr.value,
        params={key: swap(value) for key, value in expr.params.items()},
        origin=expr.origin,
    )


def _point_for(sketch, xy, prefer, forbid) -> SketchPoint:
    banned = {id(point) for point in forbid}
    for point in prefer:
        if id(point) in banned:
            continue
        if _close(point, xy):
            return point
    best = None
    best_d = POINT_MATCH_M
    for point in sketch._points.values():
        if id(point) in banned:
            continue
        dist = math.hypot(point.x - xy[0], point.y - xy[1])
        if dist <= best_d and (best is None or dist < best_d):
            best = point
            best_d = dist
    if best is not None:
        return best
    return sketch.point(Q_(xy[0], meter), Q_(xy[1], meter))


def _reject_tiny(pieces) -> None:
    for piece in pieces:
        if isinstance(piece, LinePiece):
            span = math.hypot(
                piece.end[0] - piece.start[0],
                piece.end[1] - piece.start[1],
            )
            if span < _MIN_PIECE_M:
                _fail(NO_LENGTH_MESSAGE, 'no_length')
        elif isinstance(piece, ArcPiece):
            sweep = abs(piece.sweep_angle)
            if sweep < _MIN_SWEEP_RAD or sweep >= _TWO_PI - _MIN_SWEEP_RAD:
                _fail(NO_LENGTH_MESSAGE, 'no_length')


def _dead_constraint(sketch):
    """A constraint that names an entity the sketch no longer holds."""
    from kenforma.sketch._base import SketchEntity

    live = {id(entity) for entity in sketch._entities}
    for expr in sketch._constraints:
        values = (expr.lhs, expr.rhs, *expr.params.values())
        for value in values:
            if isinstance(value, SketchEntity) and id(value) not in live:
                return expr
    return None


def _snapshot(sketch) -> dict:
    registry = sketch._registry
    return {
        'entities': list(sketch._entities),
        'constraint_report': tuple(getattr(sketch, 'constraint_report', ())),
        'points': dict(sketch._points.items()),
        'lines': dict(sketch._lines),
        'arcs': dict(sketch._arcs),
        'circles': dict(sketch._circles),
        'ellipses': dict(sketch._ellipses),
        'polylines': dict(sketch._polylines),
        'constructions': dict(sketch._constructions),
        'curves': dict(sketch._curves),
        'texts': dict(getattr(sketch, '_texts', {})),
        'constraints': list(sketch._constraints),
        'counters': dict(sketch._counters),
        'registry': dict(registry._registry),
        'reg_counters': dict(registry._counters),
        'overrides': dict(registry._overrides),
    }


def _restore(sketch, snapshot: dict) -> None:
    sketch._entities = snapshot['entities']
    if 'constraint_report' in snapshot:
        sketch.constraint_report = snapshot['constraint_report']
    store = sketch._Points(sketch.bind_origin)
    for name, point in snapshot['points'].items():
        store[name] = point
    if store._datum is None and getattr(sketch, '_origin', None) is not None:
        store._datum = sketch._origin
    sketch._points = store
    sketch._lines = snapshot['lines']
    sketch._arcs = snapshot['arcs']
    sketch._circles = snapshot['circles']
    sketch._ellipses = snapshot['ellipses']
    sketch._polylines = snapshot['polylines']
    sketch._constructions = snapshot['constructions']
    sketch._curves = snapshot['curves']
    if 'texts' in snapshot:
        sketch._texts = snapshot['texts']
    sketch._constraints = snapshot['constraints']
    sketch._counters = snapshot['counters']
    registry = sketch._registry
    registry._registry = snapshot['registry']
    registry._counters = snapshot['reg_counters']
    registry._overrides = snapshot['overrides']


# ── Geometry (ported from kenforma.ui.sketch_trim; no UI import) ─────────────

def _span_length(start, end) -> float:
    return math.hypot(end[0] - start[0], end[1] - start[1])


def _arc_length(arc: SketchArc) -> float:
    return abs(float(arc.sweep_angle)) * float(arc.radius)


def _endpoint(t: float, scale: float) -> bool:
    """True when ``t`` is within 1 nm of either end of a curve of ``scale``."""
    return t * scale <= POINT_MATCH_M or (1.0 - t) * scale <= POINT_MATCH_M


def _interior(t: float, scale: float) -> bool:
    return t * scale > POINT_MATCH_M and (1.0 - t) * scale > POINT_MATCH_M


def _accept_param(t, scale: float):
    """Clamp ``t`` onto ``[0, 1]`` when it is within 1 nm, else None."""
    if t is None:
        return None
    if t < 0.0:
        if (-t) * scale > POINT_MATCH_M:
            return None
        return 0.0
    if t > 1.0:
        if (t - 1.0) * scale > POINT_MATCH_M:
            return None
        return 1.0
    return t


def _line_ends(line: SketchLine):
    start = (line.start.x, line.start.y)
    end = (line.end.x, line.end.y)
    if _span_length(start, end) < 1e-15:
        _fail('That line has no length to trim.', 'no_length')
    return start, end


def _param(uv, start, end):
    dx = end[0] - start[0]
    dy = end[1] - start[1]
    span2 = dx * dx + dy * dy
    if span2 < 1e-24:
        return None
    return ((uv[0] - start[0]) * dx + (uv[1] - start[1]) * dy) / span2


def _intersect_params(a0, a1, b0, b1):
    """``(t, u)`` on the supporting lines, or None if parallel.

    Parallel means the sine of the included angle is at most
    :data:`_PARALLEL_SINE`, so a long line is not treated differently
    from a short one.
    """
    ax, ay = a0
    bx, by = a1[0] - a0[0], a1[1] - a0[1]
    cx, cy = b0
    dx, dy = b1[0] - b0[0], b1[1] - b0[1]
    b_len = math.hypot(bx, by)
    d_len = math.hypot(dx, dy)
    if b_len == 0.0 or d_len == 0.0:
        return None
    det = bx * dy - by * dx
    if abs(det) <= _PARALLEL_SINE * b_len * d_len:
        return None
    t = ((cx - ax) * dy - (cy - ay) * dx) / det
    u = ((cx - ax) * by - (cy - ay) * bx) / det
    if not math.isfinite(t) or not math.isfinite(u):
        return None
    return t, u


def _point_on(start, end, t: float) -> tuple:
    return (
        start[0] + t * (end[0] - start[0]),
        start[1] + t * (end[1] - start[1]),
    )


def _line_circle_ts(a0, a1, centre, radius: float) -> list:
    """Parameters of the line–circle hits, in length units.

    ``p`` is the distance from the centre to the infinite line and
    ``tc`` is the foot of that perpendicular. A miss is ``p`` more
    than a nanometre outside the radius. A tangency
    (``|p − r|`` within a nanometre) is the single foot. A real
    secant is the two points ``sqrt(r² − p²)`` either side of it.
    """
    dx = a1[0] - a0[0]
    dy = a1[1] - a0[1]
    length = math.hypot(dx, dy)
    if length < 1e-15:
        return []
    cx = centre[0] - a0[0]
    cy = centre[1] - a0[1]
    p = abs(dx * cy - dy * cx) / length
    tc = (cx * dx + cy * dy) / (length * length)
    if not math.isfinite(tc):
        return []
    if p > radius + POINT_MATCH_M:
        return []
    if abs(p - radius) <= POINT_MATCH_M:
        return [tc]
    gap = radius * radius - p * p
    if gap <= 0.0:
        return [tc]
    offset = math.sqrt(gap) / length
    out = []
    for t in (tc - offset, tc + offset):
        if math.isfinite(t) and not any(
                abs(t - seen) * length <= POINT_MATCH_M for seen in out):
            out.append(t)
    return out


def _circle_circle_uvs(c0, r0: float, c1, r1: float) -> list:
    """Intersection points of two circles, in length units.

    Centres within 1 nm are coincident or concentric: no crossings,
    even when the radii match only up to solver noise. A separation
    within 1 nm of ``r0 + r1`` or ``|r0 − r1|`` is one tangent point
    on the centre line. Only a pair that clears that band on the
    inside produces two points.
    """
    dx = c1[0] - c0[0]
    dy = c1[1] - c0[1]
    dist = math.hypot(dx, dy)
    if dist <= POINT_MATCH_M:
        return []
    if (abs(dist - (r0 + r1)) <= POINT_MATCH_M
            or abs(dist - abs(r0 - r1)) <= POINT_MATCH_M):
        return [_centre_line_point(c0, r0, r1, dx, dy, dist)]
    if dist > r0 + r1 + POINT_MATCH_M or dist < abs(r0 - r1) - POINT_MATCH_M:
        return []
    point = _centre_line_point(c0, r0, r1, dx, dy, dist)
    a = (r0 * r0 - r1 * r1 + dist * dist) / (2.0 * dist)
    h2 = r0 * r0 - a * a
    if h2 <= 0.0:
        return [point]
    h = math.sqrt(h2)
    rx = -dy / dist * h
    ry = dx / dist * h
    return [(point[0] + rx, point[1] + ry), (point[0] - rx, point[1] - ry)]


def _centre_line_point(c0, r0, r1, dx, dy, dist) -> tuple:
    a = (r0 * r0 - r1 * r1 + dist * dist) / (2.0 * dist)
    return (c0[0] + a * dx / dist, c0[1] + a * dy / dist)


def _wrap_2pi(ang: float) -> float:
    wrapped = math.fmod(ang, _TWO_PI)
    if wrapped < 0.0:
        wrapped += _TWO_PI
    return wrapped


def _arc_param(angle, start: float, sweep: float):
    """Parameter of ``angle`` along ``start`` + t·``sweep``, or None.

    ``sweep`` covers at most one turn. A point on that turn is in
    ``[0, 1]``. A point just outside either end is a small step past
    1 or a small step below 0 — not a 1e-6 relative snap, and not
    only at the far end — so the caller can apply the same 1 nm
    length test at both ends. The ±π seam is the ordinary wrap, not
    a fold: a CCW arc uses the forward turn in ``[0, 2π)``.
    """
    if angle is None or abs(sweep) < 1e-14 or abs(sweep) >= _TWO_PI:
        return None
    if sweep > 0.0:
        delta = _wrap_2pi(angle - start)
        before = (delta - _TWO_PI) / sweep
    else:
        delta = -_wrap_2pi(start - angle)
        before = (delta + _TWO_PI) / sweep
    forward = delta / sweep
    if 0.0 <= forward <= 1.0:
        return forward
    if (forward - 1.0) <= (-before):
        return forward
    return before


def _arc_t_at(arc: SketchArc, uv):
    centre = (arc.center.x, arc.center.y)
    if not _arc_ready(arc):
        return None
    ang = math.atan2(uv[1] - centre[1], uv[0] - centre[0])
    return _arc_param(ang, arc.start_angle, arc.sweep_angle)


def _ccw_delta(a0: float, a1: float) -> float:
    return _wrap_2pi(a1 - a0)


def _ang_dist(a: float, b: float) -> float:
    delta = abs(_wrap_2pi(a) - _wrap_2pi(b))
    return min(delta, _TWO_PI - delta)


def _unique(cuts, scale: float) -> list:
    ordered = sorted(cuts, key=lambda hit: hit.t)
    out = []
    for hit in ordered:
        if out and abs(hit.t - out[-1].t) * scale <= POINT_MATCH_M:
            continue
        out.append(hit)
    return out


def _unique_angles(cuts, radius: float) -> list:
    ordered = sorted(_wrap_2pi(hit.t) for hit in cuts)
    out = []
    for angle in ordered:
        if out and _ang_dist(angle, out[-1]) * radius <= POINT_MATCH_M:
            continue
        out.append(angle)
    if len(out) >= 2 and _ang_dist(out[0], out[-1]) * radius <= POINT_MATCH_M:
        out.pop()
    return out


def _require_radius(entity) -> float:
    try:
        radius = float(entity.radius)
    except (TypeError, ValueError, AttributeError):
        _fail('That curve has no radius to trim.', 'no_length')
    if not math.isfinite(radius) or radius <= 0.0:
        _fail('That curve has no radius to trim.', 'no_length')
    return radius


def _arc_ready(arc: SketchArc) -> bool:
    try:
        radius = float(arc.radius)
        start = float(arc.start_angle)
        sweep = float(arc.sweep_angle)
    except (TypeError, ValueError, AttributeError):
        return False
    return (
        math.isfinite(radius) and radius > 0.0
        and math.isfinite(start) and math.isfinite(sweep)
        and 1e-14 <= abs(sweep) < _TWO_PI
    )


def _require_arc(arc: SketchArc) -> None:
    try:
        sweep = float(arc.sweep_angle)
    except (TypeError, ValueError, AttributeError):
        sweep = 0.0
    if math.isfinite(sweep) and abs(sweep) >= _TWO_PI:
        _fail(
            'That arc covers a full turn or more. Trim a line, a circle, '
            'or an arc of less than a full turn.',
            'unsupported_kind',
        )
    if not _arc_ready(arc):
        _fail('That arc has no sweep to trim.', 'no_length')


def _direction(uv, centre, what: str) -> float:
    dx = uv[0] - centre[0]
    dy = uv[1] - centre[1]
    if dx * dx + dy * dy < 1e-24:
        _fail(
            f'That pick does not identify a point on the {what}.',
            'not_on_curve',
        )
    return _wrap_2pi(math.atan2(dy, dx))


def _close(point, xy) -> bool:
    return math.hypot(point.x - xy[0], point.y - xy[1]) <= POINT_MATCH_M


def _require_in_sketch(sketch, target) -> None:
    if not isinstance(target, SketchEntity):
        raise TypeError(
            'trim(target=...) requires a sketch line, arc, or circle, '
            f'got {type(target).__name__}.'
        )
    if not any(entity is target for entity in sketch._entities):
        _fail(NOT_IN_SKETCH_MESSAGE, 'not_in_sketch')


def _refuse_kind(target) -> None:
    kind = {
        SketchEllipse: 'ellipse',
        SketchCurve: 'curve',
        SketchPolyline: 'polyline',
        SketchConstruction: 'construction',
        SketchPoint: 'point',
    }.get(type(target), type(target).__name__)
    if type(target).__name__ == 'SketchPicture':
        kind = 'picture'
    _fail(
        f'That {kind} cannot be trimmed. '
        f'Trim takes a line, an arc, or a circle.',
        'unsupported_kind',
    )


def _pick_xy(pick) -> tuple:
    if isinstance(pick, SketchPoint):
        return (pick.x, pick.y)
    if isinstance(pick, Point2D):
        return (float(pick.x), float(pick.y))
    if isinstance(pick, (tuple, list)) and len(pick) == 2:
        return (
            _meters(pick[0], 'pick_point[0]'),
            _meters(pick[1], 'pick_point[1]'),
        )
    raise TypeError(
        'pick_point must be a SketchPoint, a Point2D, or a pair of '
        f'length Quantities, got {type(pick).__name__}.'
    )


def _meters(value, what: str) -> float:
    if not isinstance(value, pint.Quantity):
        raise TypeError(
            f'{what} requires a length Quantity (e.g. 3 * meter), '
            f'got {type(value).__name__}.'
        )
    try:
        return float(value.to(meter).magnitude)
    except pint.DimensionalityError:
        raise TypeError(
            f'{what} requires a length Quantity (e.g. 3 * meter).'
        ) from None


def _fail(message: str, code: str) -> None:
    raise TrimError(message, code=code)


__all__ = [
    'POINT_MATCH_M',
    'NO_INTERSECTION_MESSAGE',
    'ONE_CROSSING_MESSAGE',
    'ArcPiece',
    'LinePiece',
    'TrimError',
    'TrimPlan',
    'apply_trim',
    'plan_trim',
]
