"""
kenforma.ui.sketch_trim
=======================
Trim or extend a sketch line or arc on the overlay.

No Qt. The viewport is an editor for the file, never a second model:
a click on a line ends as a rewritten ``sk.line`` (and, when the
intersection is a new vertex, a new ``sk.point``) inside the sitting
``@part.sketch(...)``. A click on an arc rewrites that ``sk.arc``
start and sweep. The overlay calls ``plan_trim`` / ``plan_extend``
and writes that plan. There is no ``sk.trim`` / ``sk.extend`` in
the file — the sitting function stays ordinary sketch calls.

What this slice does, and what it does not
------------------------------------------
**Lines and arcs.** A line or an arc can be the clicked target.
The other may be the cutter: a finite line segment, or a finite
``sk.arc``. Circles, ellipses and splines are not cutters and
are not trimmed. A click that does not hit a line or an arc is
a miss, not a guess at a nearby ellipse.

**Trim** removes the clicked span of a line, arc, or circle.
A dangling end is cut back to the nearest finite crossing. A
click between two crossings calls ``plan_trim`` and writes the
outer pieces. A circle with two crossings is written as one
``sk.arc``. A shared corner is not a cut. A line, arc, or
circle that crosses nothing is deleted (``resolve_trim_or_delete``);
``apply_edit`` still refuses that click with ``no_intersection``.

**Extend** calls ``plan_extend`` and writes that plan. A line
grows along its infinite support; an arc along its circle. A
circle has no end (``no_end``). Parallel lines, an end that
already meets, and a wrap that would close the arc are refused.

A shared line endpoint is not rewritten in place: another
``sk.line`` may still use it. The write mints a new point at
the intersection (or reuses one that already sits there) and
changes only the clicked line's one end. An arc has no named
endpoints; trim/extend rewrites only its angles.

Esc never reaches here: the session drops the kind first.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Optional, Sequence, Union

from kenforma.ui.picking import Refusal

from kenforma.ui.sketch_constraint import (
    HIT_M, OverlayCircle, OverlayLine, OverlayPoint, _sitting_function,
    hit_entity, is_overlay_origin, overlay_entities,
)
from kenforma.ui.sketch_draw import MIN_LENGTH_M, MIN_SWEEP_RAD, can_author
from kenforma.ui.sketch_emit import (
    SourceEdit, _angle_text, _ensure_angle_unit, _ensure_length_unit,
    _join, _next_point_names, _parse, _part_name, _point_text,
    reserved_sketch_names,
)

KIND_TRIM = 'trim'
KIND_EXTEND = 'extend'
KIND_SPLIT = 'split'
TRIM_EXTEND_KINDS = (KIND_TRIM, KIND_EXTEND, KIND_SPLIT)

#: A parameter this close to 0 or 1 is an endpoint, not a crossing.
_END_T = 1e-9

#: Two UV points this close (SI metres) are the same vertex.
POINT_MATCH_M = MIN_LENGTH_M

#: Parallel / degenerate determinant.
_PARALLEL = 1e-14

_TWO_PI = 2.0 * math.pi

OverlayCurve = Union[OverlayLine, OverlayCircle]


@dataclass(frozen=True)
class Crossing:
    """An intersection of the target with ``other``, in the target's parameter."""

    t: float
    uv: tuple
    other: object
    other_t: float


@dataclass(frozen=True)
class LineEdit:
    """What a trim or extend will write on a line.

    ``replace`` is ``'start'`` or ``'end'`` — the endpoint that
    moves. ``reuse_name`` is an existing point at ``point_uv``, or
    ``''`` when a new ``sk.point`` must be minted.
    """

    kind: str
    line: OverlayLine
    replace: str
    point_uv: tuple
    reuse_name: str
    other_name: str
    other_lineno: int = 0


@dataclass(frozen=True)
class ArcEdit:
    """What a trim or extend will write on an arc.

    ``replace`` is ``'start'`` or ``'end'`` of the sweep. The file
    keeps the same centre and radius; only the angles change.
    """

    kind: str
    arc: OverlayCircle
    replace: str
    start_angle: float
    sweep_angle: float
    point_uv: tuple
    other_name: str


@dataclass(frozen=True)
class GapEdit:
    """A trim that removes a middle span. ``pieces`` come from ``plan_trim``."""

    kind: str
    target: object
    pieces: tuple


def prompt_for(kind: str) -> str:
    """Status-bar text while trim, extend or split is waiting for a click."""
    if kind == KIND_TRIM:
        return ('Trim: click a segment of a line or arc to trim it to '
                'the closest crossing, or drag across segments to Power '
                'Trim. An entity that crosses nothing is deleted when '
                'the sketch is only overlay lines and arcs. Esc cancels.')
    if kind == KIND_EXTEND:
        return ('Extend: click a line or arc near the end that should '
                'grow to the nearest other line or arc. Esc cancels.')
    if kind == KIND_SPLIT:
        from kenforma.ui.sketch_split import prompt_for_split
        return prompt_for_split()
    return 'Click a sketch line or arc on the overlay. Esc cancels.'


def hit_trim_target(uv, entities: Sequence, *,
                    tolerance_m: float = HIT_M):
    """The nearest line, arc, or circle to sketch-UV ``uv``, or None.

    Circles are returned so the write can refuse them by name.
    Ellipses and splines are not overlay entities here; a click
    on one is a miss.
    """
    candidates = [
        item for item in entities
        if isinstance(item, OverlayLine)
        or isinstance(item, OverlayCircle)
    ]
    return hit_entity(uv, candidates, tolerance_m=tolerance_m)


def resolve_trim(target: OverlayCurve, others: Sequence,
                 uv) -> 'LineEdit | ArcEdit | Refusal':
    """The end-trim ``target`` should take at click ``uv``, or why not."""
    if _is_arc(target):
        return _resolve_trim_arc(target, others, uv)
    if isinstance(target, OverlayLine):
        return _resolve_trim_line(target, others, uv)
    refused = _unsupported_target(target)
    if refused is not None:
        return refused
    return Refusal(
        "That curve can't be trimmed or split.",
        error_code='unsupported_kind')


def resolve_extend(target: OverlayCurve, others: Sequence,
                   uv) -> 'LineEdit | ArcEdit | Refusal':
    """The end-extend ``target`` should take at click ``uv``, or why not."""
    if _is_arc(target):
        return _resolve_extend_arc(target, others, uv)
    if isinstance(target, OverlayLine):
        return _resolve_extend_line(target, others, uv)
    if isinstance(target, OverlayCircle) and target.kind == 'circle':
        return Refusal(
            "A circle has no end to extend.",
            error_code='no_end')
    refused = _unsupported_target(target)
    if refused is not None:
        return refused
    return Refusal(
        "That curve can't be extended.",
        error_code='unsupported_kind')


def apply_trim(source: str, placed, uv, line: Optional[OverlayCurve] = None
               ) -> 'SourceEdit | Refusal':
    """Trim the clicked end of ``line`` (or the curve under ``uv``)."""
    return apply_edit(source, placed, KIND_TRIM, uv, line)


def apply_extend(source: str, placed, uv, line: Optional[OverlayCurve] = None
                 ) -> 'SourceEdit | Refusal':
    """Extend the clicked end of ``line`` (or the curve under ``uv``)."""
    return apply_edit(source, placed, KIND_EXTEND, uv, line)


def resolve_trim_or_delete(source: str, placed, uv,
                           line: Optional[OverlayCurve] = None, *, run=None
                           ) -> 'SourceEdit | Refusal':
    """Trim to the closest crossing, or delete a zero-crossing curve.

    Click-to-trim for a line, arc, or circle that already has a
    crossing is ``apply_edit`` unchanged. A ``no_intersection``
    refusal on a line, arc, or full circle becomes a whole-entity
    delete only when :func:`whole_delete_is_safe` is true (deny
    by default: every other entity is a provably literal line,
    arc, or circle). Anything else keeps the old refusal and
    leaves the source byte-identical. A circle crossed once
    stays ``one_crossing``. Extend and Split are not routed here.
    """
    planned = apply_edit(source, placed, KIND_TRIM, uv, line, run=run)
    if not isinstance(planned, Refusal):
        return planned
    if getattr(planned, 'error_code', '') != 'no_intersection':
        return planned
    target = line
    if target is None:
        entities = overlay_entities(source, placed)
        if isinstance(entities, Refusal):
            return planned
        target = hit_trim_target(uv, entities)
    if not _zero_crossing_delete_target(target):
        return planned
    if not whole_delete_is_safe(source, placed, target):
        return _unsafe_whole_delete_refusal(target)
    return _delete_zero_crossing(source, placed, target)


def apply_edit(source: str, placed, kind: str, uv,
               line: Optional[OverlayCurve] = None, *, run=None
               ) -> 'SourceEdit | Refusal':
    """Write a trim, extend or split, or say why it cannot be written."""
    if kind not in TRIM_EXTEND_KINDS:
        return Refusal(
            f'{kind!r} is not a sketch edit the overlay writes.',
            'Use trim, extend or split.')
    if kind == KIND_SPLIT:
        from kenforma.ui.sketch_split import apply_split
        return apply_split(source, placed, uv, line, run=run)
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face (part.plane_from_face). A cylinder has '
            'an axis, not a plane.')

    entities = overlay_entities(source, placed)
    if isinstance(entities, Refusal):
        return entities
    if line is None:
        line = hit_trim_target(uv, entities)
    if line is None:
        return Refusal(
            'That click did not hit a sketch line or arc.',
            'Trim and extend take a line or an arc. Ellipses and '
            'splines are not rewritten.')
    if isinstance(line, OverlayCircle) and line.kind == 'circle':
        if kind == KIND_EXTEND:
            return Refusal(
                "A circle has no end to extend.",
                error_code='no_end')
        blocked = _unknown_constraint(source, placed, line)
        if blocked is not None:
            return blocked
        return _trim_circle(source, placed, line, uv, entities)
    refused = _unsupported_target(line)
    if refused is not None:
        return refused

    others = _cutters(entities, line)
    if kind == KIND_EXTEND:
        others = _with_circles(entities, line, others)
    planned = (resolve_trim(line, others, uv) if kind == KIND_TRIM
               else resolve_extend(line, others, uv))
    if isinstance(planned, Refusal):
        return planned
    blocked = _unknown_constraint(source, placed, line)
    if blocked is not None:
        return blocked
    if isinstance(planned, GapEdit):
        return _commit_gap(source, placed, planned)

    remaining = _remaining_span(planned)
    min_span = MIN_SWEEP_RAD if isinstance(planned, ArcEdit) else MIN_LENGTH_M
    if remaining < min_span:
        return Refusal(
            "That edit would leave a curve with no length.",
            error_code='no_length')

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to edit a sketch on.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')

    unit, source, tree = _ensure_length_unit(source, tree)
    angle_unit = 'degree'
    if isinstance(planned, ArcEdit):
        angle_unit, source, tree = _ensure_angle_unit(source, tree)
    target_fn = _sitting_function(tree, part, placed)
    if target_fn is None:
        return Refusal(
            'This plane has no sketch with geometry on it yet.',
            'Draw on the overlay first, then trim, extend or split it.')

    refreshed = overlay_entities(source, placed)
    if isinstance(refreshed, Refusal):
        return refreshed
    if isinstance(planned, ArcEdit):
        return _write_arc(
            source, tree, planned, refreshed, angle_unit, placed, kind)
    return _write_line(
        source, tree, planned, refreshed, unit, placed, kind)


# ── Resolve: line ─────────────────────────────────────────────────────────────

def _resolve_trim_line(line: OverlayLine, others: Sequence,
                       uv) -> 'LineEdit | GapEdit | Refusal':
    parsed = _uv(uv)
    ends = _ends(line)
    if parsed is None or ends is None:
        return _no_geometry('trim', 'line')
    if _param(parsed, ends[0], ends[1]) is None:
        return Refusal(
            "That edit would leave a curve with no length.",
            error_code='no_length')
    return _from_plan_trim(line, others, parsed, 'line')


def _resolve_extend_line(line: OverlayLine, others: Sequence,
                         uv) -> 'LineEdit | Refusal':
    parsed = _uv(uv)
    ends = _ends(line)
    if parsed is None or ends is None:
        return _no_geometry('extend', 'line')
    if _param(parsed, ends[0], ends[1]) is None:
        return Refusal(
            "That edit would leave a curve with no length.",
            error_code='no_length')
    return _from_plan_extend(line, others, parsed, 'line')


# ── Resolve: arc ──────────────────────────────────────────────────────────────

def _resolve_trim_arc(arc: OverlayCircle, others: Sequence,
                      uv) -> 'ArcEdit | GapEdit | Refusal':
    parsed = _uv(uv)
    if parsed is None or not _arc_ready(arc):
        return _no_geometry('trim', 'arc')
    if _arc_t_at(arc, parsed) is None:
        return Refusal(
            "That click isn't on the curve.",
            error_code='not_on_curve')
    return _from_plan_trim(arc, others, parsed, 'arc')


def _resolve_extend_arc(arc: OverlayCircle, others: Sequence,
                        uv) -> 'ArcEdit | Refusal':
    parsed = _uv(uv)
    if parsed is None or not _arc_ready(arc):
        return _no_geometry('extend', 'arc')
    return _from_plan_extend(arc, others, parsed, 'arc')


# ── Write ─────────────────────────────────────────────────────────────────────

def _write_line(source, tree, planned: LineEdit, refreshed,
                unit, placed, kind):
    live = _match_line(
        [item for item in refreshed if isinstance(item, OverlayLine)],
        planned.line)
    if live is None:
        return Refusal(
            'That line disappeared while the edit was written.',
            'Run again (F5) and trim, extend or split once more.')
    planned = LineEdit(
        kind=planned.kind,
        line=live,
        replace=planned.replace,
        point_uv=planned.point_uv,
        reuse_name=planned.reuse_name,
        other_name=planned.other_name,
        other_lineno=planned.other_lineno,
    )

    reuse = planned.reuse_name or _reuse_point(
        refreshed, planned.point_uv, live)
    new_start = live.start_name
    new_end = live.end_name
    if planned.replace == 'start':
        new_start = reuse or ''
    else:
        new_end = reuse or ''

    target = _sitting_function(tree, _part_name(tree), placed)
    used = reserved_sketch_names(source, target) if target is not None else set()
    used |= _module_names(tree)
    text = source
    boundary = ''
    if kind == KIND_EXTEND and not planned.reuse_name and planned.other_lineno:
        # Bind before any inserted point, while ``other_lineno`` still
        # addresses the boundary call. A ``name=`` keyword is not a variable.
        text, boundary = _bound_call_name(text, planned.other_lineno, used)
        if isinstance(text, Refusal):
            return text
    if not reuse:
        minted = _next_point_names(used, 1)[0]
        if planned.replace == 'start':
            new_start = minted
        else:
            new_end = minted
        point_line = _point_text(minted, planned.point_uv, unit)
        text, live = _insert_point_before_line(text, live, point_line)
        if isinstance(text, Refusal):
            return text
        reuse = minted

    if planned.replace == 'start':
        new_start = reuse
    else:
        new_end = reuse
    if new_start == new_end:
        return Refusal(
            'That edit would collapse the line onto one point.',
            'Click a different end.')

    text, call_line = _rewrite_line_call(text, live, new_start, new_end)
    if isinstance(text, Refusal):
        return text
    tie = ()
    if kind == KIND_EXTEND and not planned.reuse_name:
        fresh = new_start if planned.replace == 'start' else new_end
        if fresh and boundary:
            tie = (fresh, boundary)
    text = _rewrite_fates(
        text, placed, live, mode='extend' if kind == KIND_EXTEND else 'shorten',
        piece_names=(live.name,), ends=(live.start_name, live.end_name), tie=tie)
    if isinstance(text, Refusal):
        return text
    return _finish_edit(text, call_line, kind, live, planned, placed)


def _write_arc(source, tree, planned: ArcEdit, refreshed, angle_unit,
               placed, kind):
    live = _match_arc(
        [item for item in refreshed if _is_arc(item)],
        planned.arc)
    if live is None:
        return Refusal(
            'That arc disappeared while the edit was written.',
            'Run again (F5) and trim or extend once more.')
    if abs(planned.sweep_angle) < MIN_SWEEP_RAD:
        return Refusal(
            "That edit would leave a curve with no length.",
            error_code='no_length')
    text, call_line = _rewrite_arc_call(
        source, live, planned.start_angle, planned.sweep_angle, angle_unit)
    if isinstance(text, Refusal):
        return text
    text = _rewrite_fates(
        text, placed, live,
        mode='extend' if kind == KIND_EXTEND else 'shorten',
        piece_names=(live.name,))
    if isinstance(text, Refusal):
        return text
    return _finish_edit(text, call_line, kind, live, planned, placed)


def _finish_edit(text, call_line, kind, live, planned, placed):
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            'That edit would leave the file unparseable.',
            'Fix the sketch by hand and run again (F5).')
    where = _where(placed)
    label = live.write_name or live.name or (
        'the arc' if isinstance(planned, ArcEdit) else 'the line')
    verb = 'Trimmed' if kind == KIND_TRIM else 'Extended'
    other = planned.other_name or 'another curve'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'{verb} {label} to meet {other} on {where}.',
    )


# ── Geometry ──────────────────────────────────────────────────────────────────

def _ends(line: OverlayLine):
    start = _uv(line.start_uv)
    end = _uv(line.end_uv)
    if start is None or end is None:
        return None
    return start, end


def _uv(uv) -> Optional[tuple]:
    if uv is None:
        return None
    try:
        px, py = float(uv[0]), float(uv[1])
    except (TypeError, ValueError, IndexError):
        return None
    if not math.isfinite(px) or not math.isfinite(py):
        return None
    return (px, py)


def _param(uv, start, end) -> Optional[float]:
    ax, ay = start
    dx, dy = end[0] - ax, end[1] - ay
    span2 = dx * dx + dy * dy
    if span2 < 1e-24:
        return None
    return ((uv[0] - ax) * dx + (uv[1] - ay) * dy) / span2


def _intersect_params(a0, a1, b0, b1):
    """``(t, u)`` on the supporting lines, or None if parallel."""
    ax, ay = a0
    bx, by = a1[0] - a0[0], a1[1] - a0[1]
    cx, cy = b0
    dx, dy = b1[0] - b0[0], b1[1] - b0[1]
    det = bx * dy - by * dx
    if abs(det) < _PARALLEL:
        return None
    t = ((cx - ax) * dy - (cy - ay) * dx) / det
    u = ((cx - ax) * by - (cy - ay) * bx) / det
    if not math.isfinite(t) or not math.isfinite(u):
        return None
    return t, u


def _point_on(start, end, t: float) -> tuple:
    return (start[0] + t * (end[0] - start[0]),
            start[1] + t * (end[1] - start[1]))


def _is_arc(item) -> bool:
    return isinstance(item, OverlayCircle) and item.kind == 'arc'


def _arc_ready(arc: OverlayCircle) -> bool:
    if _uv(arc.center_uv) is None:
        return False
    try:
        radius = float(arc.radius)
    except (TypeError, ValueError):
        return False
    if not math.isfinite(radius) or radius <= 0.0:
        return False
    if arc.start_angle is None or arc.sweep_angle is None:
        return False
    if not math.isfinite(arc.start_angle) or not math.isfinite(arc.sweep_angle):
        return False
    if abs(arc.sweep_angle) < 1e-14:
        return False
    return True


def _arc_ends(arc: OverlayCircle):
    centre = _uv(arc.center_uv)
    if centre is None or not _arc_ready(arc):
        return None
    radius = float(arc.radius)
    start = arc.start_angle
    end = arc.start_angle + arc.sweep_angle
    return (
        (centre[0] + radius * math.cos(start),
         centre[1] + radius * math.sin(start)),
        (centre[0] + radius * math.cos(end),
         centre[1] + radius * math.sin(end)),
    )


def _wrap_2pi(ang: float) -> float:
    wrapped = math.fmod(ang, _TWO_PI)
    if wrapped < 0.0:
        wrapped += _TWO_PI
    return wrapped


def _arc_param(angle: float, start: float, sweep: float) -> Optional[float]:
    """Parameter of ``angle`` along ``start`` + t·``sweep``, in ``[0, 2π/|sweep|)``."""
    if abs(sweep) < 1e-14:
        return None
    if sweep > 0.0:
        delta = _wrap_2pi(angle - start)
    else:
        delta = -_wrap_2pi(start - angle)
    return delta / sweep


def _arc_params_for_angle(angle: float, start: float, sweep: float) -> list:
    t = _arc_param(angle, start, sweep)
    if t is None:
        return []
    period = _TWO_PI / abs(sweep)
    return [t, t - period]


def _arc_t_at(arc: OverlayCircle, uv) -> Optional[float]:
    centre = _uv(arc.center_uv)
    parsed = _uv(uv)
    if centre is None or parsed is None or not _arc_ready(arc):
        return None
    ang = math.atan2(parsed[1] - centre[1], parsed[0] - centre[0])
    t = _arc_param(ang, arc.start_angle, arc.sweep_angle)
    if t is None:
        return None
    # A click on the stroke is on the finite arc; clamp tiny
    # wrap-around noise at the ends.
    if t > 1.0 and t < 1.0 + 1e-6:
        return 1.0
    return t


def _line_circle_ts(a0, a1, centre, radius: float) -> list:
    ax, ay = a0
    dx, dy = a1[0] - a0[0], a1[1] - a0[1]
    fx, fy = ax - centre[0], ay - centre[1]
    a = dx * dx + dy * dy
    if a < 1e-24:
        return []
    b = 2.0 * (dx * fx + dy * fy)
    c = fx * fx + fy * fy - radius * radius
    disc = b * b - 4.0 * a * c
    if disc < -1e-18:
        return []
    root = math.sqrt(max(disc, 0.0))
    ts = [(-b - root) / (2.0 * a), (-b + root) / (2.0 * a)]
    out = []
    for t in ts:
        if math.isfinite(t) and not any(abs(t - seen) < 1e-12 for seen in out):
            out.append(t)
    return out


def _circle_circle_uvs(c0, r0: float, c1, r1: float) -> list:
    dx, dy = c1[0] - c0[0], c1[1] - c0[1]
    dist = math.hypot(dx, dy)
    if dist < 1e-14:
        return []
    if dist > r0 + r1 + 1e-9 or dist < abs(r0 - r1) - 1e-9:
        return []
    a = (r0 * r0 - r1 * r1 + dist * dist) / (2.0 * dist)
    h2 = r0 * r0 - a * a
    if h2 < -1e-18:
        return []
    mx = c0[0] + a * dx / dist
    my = c0[1] + a * dy / dist
    h = math.sqrt(max(h2, 0.0))
    if h < 1e-14:
        return [(mx, my)]
    rx, ry = -dy / dist * h, dx / dist * h
    return [(mx + rx, my + ry), (mx - rx, my - ry)]


def _segment_crossings(line: OverlayLine, others: Sequence) -> list[Crossing]:
    ends = _ends(line)
    if ends is None:
        return []
    start, end = ends
    found = []
    for other in others:
        if _same_entity(line, other) or _same_geometry(line, other):
            continue
        if isinstance(other, OverlayLine):
            other_ends = _ends(other)
            if other_ends is None:
                continue
            got = _intersect_params(start, end, other_ends[0], other_ends[1])
            if got is None:
                continue
            t, u = got
            if t < -_END_T or t > 1.0 + _END_T:
                continue
            if u < -_END_T or u > 1.0 + _END_T:
                continue
            if _is_end(t) and _is_end(u):
                continue
            found.append(Crossing(
                t=t, uv=_point_on(start, end, t), other=other, other_t=u))
        elif _is_arc(other):
            found.extend(_line_arc_hits(
                line, other, finite_line=True, finite_arc=True, unwrap=False))
    return found


def _line_support_hits(line: OverlayLine, other) -> list[Crossing]:
    if isinstance(other, OverlayLine):
        hit = _line_intersection(line, other)
        return [] if hit is None else [hit]
    if isinstance(other, OverlayCircle) and other.kind == 'circle':
        return _line_full_circle_hits(line, other)
    if _is_arc(other):
        return _line_arc_hits(
            line, other, finite_line=False, finite_arc=True, unwrap=False)
    return []


def _line_intersection(line: OverlayLine, other: OverlayLine
                       ) -> Optional[Crossing]:
    ends = _ends(line)
    other_ends = _ends(other)
    if ends is None or other_ends is None:
        return None
    got = _intersect_params(ends[0], ends[1], other_ends[0], other_ends[1])
    if got is None:
        return None
    t, u = got
    return Crossing(
        t=t, uv=_point_on(ends[0], ends[1], t), other=other, other_t=u)


def _line_arc_hits(line: OverlayLine, arc: OverlayCircle, *,
                   finite_line: bool, finite_arc: bool,
                   unwrap: bool) -> list[Crossing]:
    ends = _ends(line)
    centre = _uv(arc.center_uv)
    if ends is None or centre is None or not _arc_ready(arc):
        return []
    radius = float(arc.radius)
    found = []
    for t in _line_circle_ts(ends[0], ends[1], centre, radius):
        if finite_line and (t < -_END_T or t > 1.0 + _END_T):
            continue
        uv = _point_on(ends[0], ends[1], t)
        ang = math.atan2(uv[1] - centre[1], uv[0] - centre[0])
        params = (_arc_params_for_angle(ang, arc.start_angle, arc.sweep_angle)
                  if unwrap else
                  [_arc_param(ang, arc.start_angle, arc.sweep_angle)])
        for u in params:
            if u is None:
                continue
            if finite_arc and (u < -_END_T or u > 1.0 + _END_T):
                continue
            if finite_line and finite_arc and _is_end(t) and _is_end(u):
                continue
            found.append(Crossing(t=t, uv=uv, other=arc, other_t=u))
    return found


def _arc_crossings(arc: OverlayCircle, others: Sequence, *,
                   finite: bool) -> list[Crossing]:
    found = []
    for other in others:
        if _same_entity(arc, other) or _same_geometry(arc, other):
            continue
        if isinstance(other, OverlayLine):
            found.extend(_arc_line_hits(
                arc, other, finite_arc=finite, finite_line=True, unwrap=False))
        elif _is_arc(other):
            found.extend(_arc_arc_hits(
                arc, other, finite_self=finite, finite_other=True,
                unwrap=False))
    return found


def _arc_support_hits(arc: OverlayCircle, other) -> list[Crossing]:
    if isinstance(other, OverlayLine):
        return _arc_line_hits(
            arc, other, finite_arc=False, finite_line=False, unwrap=True)
    if isinstance(other, OverlayCircle) and other.kind == 'circle':
        return _arc_full_circle_hits(arc, other)
    if _is_arc(other):
        return _arc_arc_hits(
            arc, other, finite_self=False, finite_other=True, unwrap=True)
    return []


def _arc_line_hits(arc: OverlayCircle, line: OverlayLine, *,
                   finite_arc: bool, finite_line: bool,
                   unwrap: bool) -> list[Crossing]:
    hits = _line_arc_hits(
        line, arc, finite_line=finite_line, finite_arc=False, unwrap=unwrap)
    found = []
    for hit in hits:
        u = hit.other_t
        if finite_arc and (u < -_END_T or u > 1.0 + _END_T):
            continue
        if finite_arc and finite_line and _is_end(u) and _is_end(hit.t):
            continue
        found.append(Crossing(
            t=u, uv=hit.uv, other=line, other_t=hit.t))
    return found


def _arc_arc_hits(arc: OverlayCircle, other: OverlayCircle, *,
                  finite_self: bool, finite_other: bool,
                  unwrap: bool) -> list[Crossing]:
    c0 = _uv(arc.center_uv)
    c1 = _uv(other.center_uv)
    if c0 is None or c1 is None or not _arc_ready(arc) or not _arc_ready(other):
        return []
    points = _circle_circle_uvs(
        c0, float(arc.radius), c1, float(other.radius))
    found = []
    for uv in points:
        ang0 = math.atan2(uv[1] - c0[1], uv[0] - c0[0])
        ang1 = math.atan2(uv[1] - c1[1], uv[0] - c1[0])
        self_ts = (_arc_params_for_angle(ang0, arc.start_angle, arc.sweep_angle)
                   if unwrap else
                   [_arc_param(ang0, arc.start_angle, arc.sweep_angle)])
        u = _arc_param(ang1, other.start_angle, other.sweep_angle)
        if u is None:
            continue
        if finite_other and (u < -_END_T or u > 1.0 + _END_T):
            continue
        for t in self_ts:
            if t is None:
                continue
            if finite_self and (t < -_END_T or t > 1.0 + _END_T):
                continue
            if finite_self and finite_other and _is_end(t) and _is_end(u):
                continue
            found.append(Crossing(t=t, uv=uv, other=other, other_t=u))
    return found


def _is_end(t: float) -> bool:
    return t <= _END_T or t >= 1.0 - _END_T


def _same_entity(a, b) -> bool:
    if a is b:
        return True
    if getattr(a, 'key', '') and a.key == b.key:
        return True
    if isinstance(a, OverlayLine) and isinstance(b, OverlayLine):
        if a.lineno and a.lineno == b.lineno and a.start_name == b.start_name \
                and a.end_name == b.end_name:
            return True
    if _is_arc(a) and _is_arc(b):
        if a.lineno and a.lineno == b.lineno \
                and a.center_name == b.center_name:
            return True
    return False


def _same_line(a: OverlayLine, b: OverlayLine) -> bool:
    return _same_entity(a, b)


def _same_geometry(a, b) -> bool:
    if isinstance(a, OverlayLine) and isinstance(b, OverlayLine):
        if a.start_name and a.end_name and a.start_name == b.start_name \
                and a.end_name == b.end_name:
            return True
        if a.start_name and a.end_name and a.start_name == b.end_name \
                and a.end_name == b.start_name:
            return True
        return False
    if _is_arc(a) and _is_arc(b):
        if a.center_name and a.center_name == b.center_name \
                and a.lineno and a.lineno == b.lineno:
            return True
        if a.center_name and a.center_name == b.center_name \
                and _angles_close(a, b):
            return True
    return False


def _angles_close(a: OverlayCircle, b: OverlayCircle) -> bool:
    if a.start_angle is None or b.start_angle is None:
        return False
    if a.sweep_angle is None or b.sweep_angle is None:
        return False
    return (abs(a.start_angle - b.start_angle) < 1e-12
            and abs(a.sweep_angle - b.sweep_angle) < 1e-12)


def _cutters(entities: Sequence, target) -> list:
    others = []
    for item in entities:
        if _same_entity(target, item) or _same_geometry(target, item):
            continue
        if isinstance(item, OverlayLine) or _is_arc(item):
            others.append(item)
    return others


def _line_edit(kind: str, line: OverlayLine, replace: str,
               hit: Crossing) -> LineEdit:
    reuse = ''
    if replace == 'start':
        kept = line.end_name
    else:
        kept = line.start_name
    # Prefer a cutter endpoint that already sits on the crossing.
    for name, uv in _named_ends(hit.other) + (
            (line.start_name, line.start_uv),
            (line.end_name, line.end_uv),
    ):
        if not name or name == kept:
            continue
        if replace == 'start' and name == line.start_name:
            continue
        if replace == 'end' and name == line.end_name:
            continue
        parsed = _uv(uv)
        if parsed is None:
            continue
        if math.hypot(parsed[0] - hit.uv[0], parsed[1] - hit.uv[1]) <= POINT_MATCH_M:
            reuse = name
            break
    return LineEdit(
        kind=kind,
        line=line,
        replace=replace,
        point_uv=hit.uv,
        reuse_name=reuse,
        other_name=_other_label(hit.other),
        other_lineno=int(getattr(hit.other, 'lineno', 0) or 0),
    )


def _arc_edit(kind: str, arc: OverlayCircle, replace: str,
              hit: Crossing) -> ArcEdit:
    start = float(arc.start_angle)
    sweep = float(arc.sweep_angle)
    if replace == 'start':
        new_start = start + hit.t * sweep
        new_sweep = sweep * (1.0 - hit.t)
    else:
        new_start = start
        new_sweep = sweep * hit.t
    return ArcEdit(
        kind=kind,
        arc=arc,
        replace=replace,
        start_angle=new_start,
        sweep_angle=new_sweep,
        point_uv=hit.uv,
        other_name=_other_label(hit.other),
    )


def _named_ends(other) -> tuple:
    if isinstance(other, OverlayLine):
        return (
            (other.start_name, other.start_uv),
            (other.end_name, other.end_uv),
        )
    return ()


def _other_label(other) -> str:
    name = getattr(other, 'write_name', '') or getattr(other, 'name', '')
    if name:
        return name
    if _is_arc(other):
        return 'another arc'
    return 'another line'


def _assignment_at(source: str, lineno: int, marker: str) -> str:
    """The ``Name =`` target on this call, or ``''`` for a bare or ``name=`` call."""
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines):
        return ''
    stripped = lines[lineno - 1].strip()
    idx = stripped.find(marker)
    if idx < 0:
        return ''
    prefix = stripped[:idx].strip()
    if not prefix.endswith('='):
        return ''
    name = prefix[:-1].strip()
    if name.isidentifier():
        return name
    return ''


def _marker_on(source: str, lineno: int) -> str:
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines):
        return ''
    stripped = lines[lineno - 1]
    for marker in ('sk.line(', 'sk.arc(', 'sk.circle('):
        if marker in stripped:
            return marker
    return ''


def _bind_call_at(source: str, lineno: int, name: str) -> str:
    lines = source.splitlines()
    original = lines[lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    lines[lineno - 1] = f'{indent}{name} = {stripped}'
    return _join(source, lines)


def _bound_call_name(source: str, lineno: int, used: set):
    """``(text, variable)`` for the call at ``lineno``.

    An assignment target is that variable. A bare call or a ``name=``
    keyword gets a fresh variable, and written calls use that variable
    rather than the keyword string.
    """
    marker = _marker_on(source, lineno)
    if not marker:
        return source, ''
    bound = _assignment_at(source, lineno, marker)
    if bound:
        return source, bound
    prefix = {'sk.line(': 'L', 'sk.arc(': 'A', 'sk.circle(': 'C'}[marker]
    name = _piece_name(prefix, used)
    if isinstance(name, Refusal):
        return name, ''
    return _bind_call_at(source, lineno, name), name


def _remaining_span(planned) -> float:
    if isinstance(planned, ArcEdit):
        return abs(planned.sweep_angle)
    ends = _ends(planned.line)
    if ends is None:
        return 0.0
    start, end = ends
    keep = end if planned.replace == 'start' else start
    return math.hypot(planned.point_uv[0] - keep[0],
                      planned.point_uv[1] - keep[1])


def _reuse_point(entities: Sequence, uv, line: OverlayLine) -> str:
    """An existing point already at ``uv``, not an end of ``line``.

    Rewriting a shared endpoint in place would drag every other
    ``sk.line`` that still names it. The dropped end is excluded
    even if it sits on ``uv`` — that would be a no-op rewrite.
    """
    banned = {line.start_name, line.end_name}
    best = ''
    best_d = POINT_MATCH_M
    for item in entities:
        if not isinstance(item, OverlayPoint) or is_overlay_origin(item):
            continue
        name = item.write_name
        if not name or name in banned:
            continue
        parsed = _uv(item.uv)
        if parsed is None:
            continue
        dist = math.hypot(parsed[0] - uv[0], parsed[1] - uv[1])
        if dist <= best_d:
            best = name
            best_d = dist
    return best


def _no_geometry(kind: str, what: str = 'line') -> Refusal:
    verb = 'trim' if kind == KIND_TRIM else 'extend'
    return Refusal(
        f'That {what} has no position this can {verb} yet.',
        'Run again (F5) so the overlay has live coordinates, then '
        f'{verb} once more.')


def _unsupported_target(target) -> Optional[Refusal]:
    if isinstance(target, OverlayLine) or isinstance(target, OverlayCircle):
        return None
    return Refusal(
        "That curve can't be trimmed or split.",
        'Ellipses and splines stay as they are.',
        error_code='unsupported_kind')


def _zero_crossing_delete_target(target) -> bool:
    """True for a line, arc, or circle Trim may delete when it crosses nothing."""
    if isinstance(target, OverlayLine):
        return True
    if isinstance(target, OverlayCircle) and target.kind in ('circle', 'arc'):
        return True
    return False


UNSAFE_WHOLE_DELETE = (
    "That {kind} crosses nothing, but Trim can't safely delete it "
    "in this sketch. Use Delete.")


def _unsafe_whole_delete_refusal(target) -> Refusal:
    """The deny-by-default gate blocked a zero-crossing whole-delete."""
    if isinstance(target, OverlayLine):
        kind = 'line'
    elif _is_arc(target):
        kind = 'arc'
    elif isinstance(target, OverlayCircle):
        kind = 'circle'
    else:
        kind = 'curve'
    return Refusal(
        UNSAFE_WHOLE_DELETE.format(kind=kind),
        error_code='no_intersection')


#: ``sk.<method>`` calls that do not hide a cutter from the overlay.
_KNOWN_SK_METHODS = frozenset({
    'point', 'line', 'arc', 'circle',
    'constrain', 'construction',
    'coincident', 'parallel', 'collinear', 'perpendicular', 'tangent',
    'horizontal', 'vertical', 'symmetric', 'horizontally_symmetric',
    'vertically_symmetric', 'concentric', 'length', 'distance', 'angle',
    'radius', 'path_length', 'arc_length', 'equal', 'equal_angle',
    'equal_point_line_distance',
    'length_ratio', 'length_difference', 'fixed_point', 'midpoint',
    'on_curve', 'above', 'left_of', 'taller', 'inside', 'centered',
})

#: Geometry ``sk`` can author. A call inside a loop / if / with is hidden.
_SK_GEOM_METHODS = frozenset({'point', 'line', 'arc', 'circle'})

_SK_CURVE_METHODS = frozenset({'line', 'arc', 'circle'})


def _is_literal_line_or_arc(item) -> bool:
    """True when ``item`` is a cutter ``resolve_trim`` already searched."""
    if isinstance(item, OverlayLine):
        return _ends(item) is not None
    return _is_arc(item) and _arc_ready(item)


def _is_literal_overlay_curve(item) -> bool:
    """True when the overlay entity is a literal line, arc, or circle."""
    if isinstance(item, OverlayLine):
        return _ends(item) is not None
    if isinstance(item, OverlayCircle) and item.kind == 'circle':
        centre = _uv(item.center_uv)
        try:
            radius = float(item.radius)
        except (TypeError, ValueError):
            return False
        return centre is not None and math.isfinite(radius) and radius > 0.0
    return _is_arc(item) and _arc_ready(item)


def _is_sk_attr_call(node) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and isinstance(node.func.value, ast.Name)
        and node.func.value.id == 'sk'
    )


def _call_passes_sk(node: ast.Call) -> bool:
    """True when a non-``sk.<method>`` call is given the sketch as ``sk``."""
    for arg in node.args:
        if isinstance(arg, ast.Name) and arg.id == 'sk':
            return True
        if (isinstance(arg, ast.Starred)
                and isinstance(arg.value, ast.Name)
                and arg.value.id == 'sk'):
            return True
    for kw in node.keywords:
        if isinstance(kw.value, ast.Name) and kw.value.id == 'sk':
            return True
    return False


def _defines_sk_param(node) -> bool:
    args = getattr(node, 'args', None)
    if args is None:
        return False
    names = []
    for field in ('posonlyargs', 'args', 'kwonlyargs'):
        names.extend(
            getattr(arg, 'arg', '') for arg in getattr(args, field, ()))
    if getattr(args, 'vararg', None) is not None:
        names.append(args.vararg.arg)
    if getattr(args, 'kwarg', None) is not None:
        names.append(args.kwarg.arg)
    return 'sk' in names


def _has_sk_geom(node) -> bool:
    for child in ast.walk(node):
        if _is_sk_attr_call(child) and child.func.attr in _SK_GEOM_METHODS:
            return True
    return False


def _tuple_assign_hides_geom(stmt) -> bool:
    if not isinstance(stmt, ast.Assign):
        return False
    if len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name):
        return False
    return _has_sk_geom(stmt.value)


def _sitting_hides_geometry(func) -> bool:
    """True when geometry sits in a loop, if, with, tuple-assign, or helper."""
    for stmt in func.body:
        if isinstance(stmt, ast.Assign):
            if _tuple_assign_hides_geom(stmt):
                return True
            continue
        if isinstance(stmt, (ast.Expr, ast.Return, ast.Pass)):
            continue
        if _has_sk_geom(stmt):
            return True
    for node in ast.walk(func):
        if node is func:
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
            if _defines_sk_param(node):
                return True
        if not isinstance(node, ast.Call) or _is_sk_attr_call(node):
            continue
        if _call_passes_sk(node):
            return True
    return False


def _overlay_curves(entities: Sequence) -> list:
    """Unique overlay lines, arcs, and circles (construction aliases skipped)."""
    seen = set()
    found = []
    for item in entities:
        if isinstance(item, OverlayPoint):
            continue
        if not isinstance(item, (OverlayLine, OverlayCircle)):
            continue
        key = (item.lineno, type(item), getattr(item, 'kind', ''))
        if key in seen:
            continue
        seen.add(key)
        found.append(item)
    return found


def _curve_calls_match_overlay(func, entities: Sequence) -> bool:
    """Every ``sk.line`` / ``sk.arc`` / ``sk.circle`` is a literal overlay entity."""
    calls = [
        node for node in ast.walk(func)
        if _is_sk_attr_call(node) and node.func.attr in _SK_CURVE_METHODS
    ]
    curves = _overlay_curves(entities)
    if len(calls) != len(curves):
        return False
    by_lineno: dict = {}
    for item in curves:
        if not _is_literal_overlay_curve(item):
            return False
        by_lineno.setdefault(item.lineno, []).append(item)
    for call in calls:
        matches = by_lineno.get(call.lineno, ())
        kind = call.func.attr
        if kind == 'line':
            if not any(isinstance(item, OverlayLine) for item in matches):
                return False
        elif kind == 'arc':
            if not any(_is_arc(item) for item in matches):
                return False
        elif kind == 'circle':
            if not any(isinstance(item, OverlayCircle) and item.kind == 'circle'
                       for item in matches):
                return False
        else:
            return False
    return True


def _sitting_is_closed_literal_world(source: str, placed, entities) -> bool:
    """True when the sitting sketch is only provably literal line/arc/circle."""
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return False
    part = _part_name(tree)
    if part is None:
        return False
    target = _sitting_function(tree, part, placed)
    if target is None:
        return False
    for node in ast.walk(target):
        if not _is_sk_attr_call(node):
            continue
        if node.func.attr not in _KNOWN_SK_METHODS:
            return False
    if _sitting_hides_geometry(target):
        return False
    return _curve_calls_match_overlay(target, entities)


def whole_delete_is_safe(source, placed, target) -> bool:
    """Deny-by-default gate for a zero-crossing whole-delete.

    Allowed only when every other entity is a provably literal line,
    arc, or circle: every ``sk.<method>`` is a known kind, every
    ``sk.line`` / ``sk.arc`` / ``sk.circle`` matches a literal overlay
    entity, there is no fillet or chamfer, no geometry inside a loop /
    if / with / tuple assignment, and ``sk`` is never passed to a
    helper. ``resolve_trim`` still only searches literal lines and
    arcs as cutters, so a circle (or a non-literal line) as another
    overlay curve also refuses. Hover preview uses this same function.
    """
    if not source or placed is None or target is None:
        return False
    entities = overlay_entities(source, placed)
    if isinstance(entities, Refusal):
        return False
    if not _sitting_is_closed_literal_world(source, placed, entities):
        return False
    for item in entities:
        if isinstance(item, OverlayPoint):
            continue
        if _same_entity(target, item) or _same_geometry(target, item):
            continue
        if not _is_literal_line_or_arc(item):
            return False
    return True


def _whole_delete_is_safe(source: str, placed, target) -> bool:
    """Private alias so one shared function serves delete and preview."""
    return whole_delete_is_safe(source, placed, target)


def _isolated_curve_noun(target) -> str:
    name = str(getattr(target, 'name', '') or getattr(target, 'write_name', '')
               or '')
    if isinstance(target, OverlayLine):
        kind = 'line'
    elif _is_arc(target):
        kind = 'arc'
    elif isinstance(target, OverlayCircle):
        kind = 'circle'
    else:
        kind = 'entity'
    return f'{kind} {name}' if name else kind


def _delete_zero_crossing(source: str, placed, target) -> 'SourceEdit | Refusal':
    """One-undo delete of a zero-crossing trim target, as Delete would write."""
    from kenforma.ui.sketch_delete import delete_entities

    deleted = delete_entities(source, placed, (target,))
    if isinstance(deleted, Refusal):
        return deleted
    noun = _isolated_curve_noun(target)
    return SourceEdit(
        text=deleted.text,
        call_line=deleted.call_line,
        summary=f'Trimmed: deleted {noun} (it crossed nothing).',
        edits=deleted.edits,
        base=deleted.base or source,
    )


# ── Source rewrite ────────────────────────────────────────────────────────────

def _match_line(lines: Sequence[OverlayLine],
                target: OverlayLine) -> Optional[OverlayLine]:
    for item in lines:
        if target.name and item.name == target.name:
            return item
        if item.start_name == target.start_name \
                and item.end_name == target.end_name:
            return item
    return None


def _match_arc(arcs: Sequence[OverlayCircle],
               target: OverlayCircle) -> Optional[OverlayCircle]:
    for item in arcs:
        if target.name and item.name == target.name:
            return item
        if item.center_name == target.center_name and _angles_close(item, target):
            return item
        if item.lineno == target.lineno and item.center_name == target.center_name:
            return item
    return None


def _module_names(tree) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if hasattr(node, 'name') and isinstance(getattr(node, 'name', None), str):
            names.add(node.name)
        targets = getattr(node, 'targets', ())
        for target in targets:
            if getattr(target, 'id', None):
                names.add(target.id)
    return names


def _insert_point_before_line(source: str, line: OverlayLine,
                              point_line: str):
    lines = source.splitlines()
    if line.lineno < 1 or line.lineno > len(lines):
        return Refusal(
            'That line has no source this can edit.',
            'Give the line a name and run again (F5).'), line
    original = lines[line.lineno - 1]
    indent = original[:len(original) - len(original.lstrip())]
    lines.insert(line.lineno - 1, indent + point_line)
    text = _join(source, lines)
    moved = OverlayLine(
        name=line.name,
        start_name=line.start_name,
        end_name=line.end_name,
        start_uv=line.start_uv,
        end_uv=line.end_uv,
        lineno=line.lineno + 1,
        construction_name=line.construction_name,
    )
    return text, moved


def _rewrite_line_call(source: str, line: OverlayLine,
                       new_start: str, new_end: str):
    lines = source.splitlines()
    if line.lineno < 1 or line.lineno > len(lines):
        return Refusal(
            'That line has no source this can edit.',
            'Give the line a name and run again (F5).'), 0
    original = lines[line.lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    idx = stripped.find('sk.line(')
    if idx < 0:
        return Refusal(
            'That line has no sk.line call this can rewrite.',
            'Write the endpoints by hand and run again (F5).'), 0
    prefix = stripped[:idx]
    rest = stripped[idx:]
    name_kw = _name_kwarg(rest)
    lines[line.lineno - 1] = (
        f'{indent}{prefix}sk.line({new_start}, {new_end}{name_kw})')
    return _join(source, lines), line.lineno


def _rewrite_arc_call(source: str, arc: OverlayCircle,
                      start_rad: float, sweep_rad: float, angle_unit: str):
    lines = source.splitlines()
    if arc.lineno < 1 or arc.lineno > len(lines):
        return Refusal(
            'That arc has no source this can edit.',
            'Give the arc a name and run again (F5).'), 0
    original = lines[arc.lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    idx = stripped.find('sk.arc(')
    if idx < 0:
        return Refusal(
            'That arc has no sk.arc call this can rewrite.',
            'Write the start and sweep by hand and run again (F5).'), 0
    prefix = stripped[:idx]
    try:
        stmt = ast.parse(stripped).body[0]
    except SyntaxError:
        return Refusal(
            'That arc has no sk.arc call this can rewrite.',
            'Write the start and sweep by hand and run again (F5).'), 0
    call = stmt.value if isinstance(stmt, ast.Assign) else getattr(stmt, 'value', None)
    if not isinstance(call, ast.Call) or len(call.args) < 2:
        return Refusal(
            'That arc has no sk.arc call this can rewrite.',
            'Write the start and sweep by hand and run again (F5).'), 0
    center_src = ast.get_source_segment(stripped, call.args[0]) or arc.center_name
    radius_src = ast.get_source_segment(stripped, call.args[1])
    if not center_src or not radius_src:
        return Refusal(
            'That arc has no sk.arc call this can rewrite.',
            'Write the start and sweep by hand and run again (F5).'), 0
    name_kw = _name_kwarg(stripped)
    start_txt = _angle_text(start_rad, angle_unit)
    sweep_txt = _angle_text(sweep_rad, angle_unit)
    lines[arc.lineno - 1] = (
        f'{indent}{prefix}sk.arc({center_src}, {radius_src}, '
        f'{start_txt}, {sweep_txt}{name_kw})')
    return _join(source, lines), arc.lineno


def _name_kwarg(call_text: str) -> str:
    """Keep ``, name='L1'`` when the original call had it."""
    marker = 'name='
    idx = call_text.find(marker)
    if idx < 0:
        return ''
    tail = call_text[idx + len(marker):].strip()
    if not tail:
        return ''
    quote = tail[0]
    if quote not in ('\'', '"'):
        return ''
    end = tail.find(quote, 1)
    if end < 0:
        return ''
    return f', name={quote}{tail[1:end]}{quote}'


def _where(placed) -> str:
    from kenforma.ui.sketch_draw import face_handle, plane_name
    return face_handle(placed) or plane_name(placed) or 'the plane'


def _qty_pair(uv):
    from kenforma.units import Q_
    return (Q_(float(uv[0]), 'meter'), Q_(float(uv[1]), 'meter'))


def _trim_sentence(code: str, what: str) -> str:
    if code == 'no_intersection':
        if what == 'arc':
            return "That arc doesn't cross anything to trim to."
        if what == 'circle':
            return "That circle doesn't cross anything to trim to."
        return "That line doesn't cross anything to trim to."
    return {
        'one_crossing': (
            "That circle is only crossed once. "
            "Trimming it needs two crossings."),
        'on_crossing': "That click is on a crossing, not on a piece to remove.",
        'not_on_curve': "That click isn't on the curve.",
        'no_length': "That edit would leave a curve with no length.",
        'unsupported_kind': "That curve can't be trimmed or split.",
        'name_collision': "That name is already used, so nothing was changed.",
        'unreported_constraint': (
            "That constraint can't be kept or moved, so nothing was changed."),
    }.get(code, "That curve can't be trimmed or split.")


def _extend_sentence(code: str, what: str) -> str:
    if code == 'no_intersection':
        if what == 'arc':
            return "That arc doesn't reach anything to extend to."
        return "That line doesn't reach anything to extend to."
    return {
        'parallel': (
            "Those lines are parallel, so this one can't extend to the other."),
        'already_meeting': "That end already meets the other curve.",
        'full_circle': "That extend would close the arc into a circle.",
        'no_end': "A circle has no end to extend.",
        'unsupported_kind': "That curve can't be extended.",
        'no_length': "That edit would leave a curve with no length.",
        'name_collision': "That name is already used, so nothing was changed.",
        'unreported_constraint': (
            "That constraint can't be kept or moved, so nothing was changed."),
    }.get(code, "That curve can't be extended.")


def _trim_refusal(exc, what: str) -> Refusal:
    code = getattr(exc, 'code', '') or 'unsupported_kind'
    return Refusal(_trim_sentence(code, what), error_code=code)


def _extend_refusal(exc, what: str) -> Refusal:
    code = getattr(exc, 'code', '') or 'unsupported_kind'
    return Refusal(_extend_sentence(code, what), error_code=code)


def _with_circles(entities, target, others) -> list:
    extra = list(others)
    for item in entities:
        if _same_entity(target, item) or _same_geometry(target, item):
            continue
        if isinstance(item, OverlayCircle) and item.kind == 'circle':
            extra.append(item)
    return extra


def _lines_parallel(line: OverlayLine, other: OverlayLine) -> bool:
    ends = _ends(line)
    other_ends = _ends(other)
    if ends is None or other_ends is None:
        return False
    return _intersect_params(ends[0], ends[1], other_ends[0], other_ends[1]) is None


def _dist_to_line(uv, start, end) -> float:
    dx, dy = end[0] - start[0], end[1] - start[1]
    span = math.hypot(dx, dy)
    if span < 1e-14:
        return math.hypot(uv[0] - start[0], uv[1] - start[1])
    return abs((uv[0] - start[0]) * dy - (uv[1] - start[1]) * dx) / span


def _on_boundary(uv, other) -> bool:
    if isinstance(other, OverlayLine):
        ends = _ends(other)
        if ends is None:
            return False
        return _dist_to_line(uv, ends[0], ends[1]) <= POINT_MATCH_M
    if not isinstance(other, OverlayCircle):
        return False
    centre = _uv(other.center_uv)
    if centre is None or not other.radius:
        return False
    if abs(math.hypot(uv[0] - centre[0], uv[1] - centre[1])
           - float(other.radius)) > POINT_MATCH_M:
        return False
    if other.kind != 'arc':
        return True
    if not _arc_ready(other):
        return False
    ang = math.atan2(uv[1] - centre[1], uv[0] - centre[0])
    param = _arc_param(ang, other.start_angle, other.sweep_angle)
    return param is not None and -_END_T <= param <= 1.0 + _END_T


def _end_already(curve, others, replace: str) -> bool:
    if isinstance(curve, OverlayLine):
        ends = _ends(curve)
        if ends is None:
            return False
        uv = ends[0] if replace == 'start' else ends[1]
    else:
        pair = _arc_ends(curve)
        if pair is None:
            return False
        uv = pair[0] if replace == 'start' else pair[1]
    return any(
        not _same_entity(curve, other) and _on_boundary(uv, other)
        for other in others
    )


def _line_full_circle_hits(line: OverlayLine, circle: OverlayCircle) -> list:
    ends = _ends(line)
    centre = _uv(circle.center_uv)
    if ends is None or centre is None or not circle.radius:
        return []
    found = []
    for t in _line_circle_ts(ends[0], ends[1], centre, float(circle.radius)):
        found.append(Crossing(
            t=t, uv=_point_on(ends[0], ends[1], t), other=circle, other_t=0.0))
    return found


def _arc_full_circle_hits(arc: OverlayCircle, circle: OverlayCircle) -> list:
    centre = _uv(arc.center_uv)
    other_centre = _uv(circle.center_uv)
    if centre is None or other_centre is None or not _arc_ready(arc):
        return []
    if not circle.radius:
        return []
    found = []
    for uv in _circle_circle_uvs(
            centre, float(arc.radius), other_centre, float(circle.radius)):
        ang = math.atan2(uv[1] - centre[1], uv[0] - centre[0])
        for param in _arc_params_for_angle(ang, arc.start_angle, arc.sweep_angle):
            found.append(Crossing(t=param, uv=uv, other=circle, other_t=0.0))
    return found


def _sketch_from_curves(curves):
    """A temporary sketch so ``plan_trim`` can name the pieces."""
    from kenforma.sketch import Sketch
    from kenforma.units import Q_

    sk = Sketch(name='overlay')
    points = {}
    counter = 0

    def pt(name, uv):
        nonlocal counter
        if name and name in points:
            return points[name]
        key = name
        if not key:
            counter += 1
            key = f'_p{counter}'
        made = sk.point(
            Q_(float(uv[0]), 'meter'), Q_(float(uv[1]), 'meter'), name=key)
        if name:
            points[name] = made
        return made

    built = {}
    for curve in curves:
        if isinstance(curve, OverlayLine):
            ends = _ends(curve)
            if ends is None:
                continue
            try:
                built[id(curve)] = sk.line(
                    pt(curve.start_name, ends[0]),
                    pt(curve.end_name, ends[1]),
                    name=curve.name or None)
            except ValueError:
                built[id(curve)] = sk.line(
                    pt(curve.start_name, ends[0]),
                    pt(curve.end_name, ends[1]))
        elif isinstance(curve, OverlayCircle):
            centre = _uv(curve.center_uv)
            if centre is None or not curve.radius:
                continue
            radius = Q_(float(curve.radius), 'meter')
            try:
                if curve.kind == 'arc' and _arc_ready(curve):
                    built[id(curve)] = sk.arc(
                        pt(curve.center_name, centre), radius,
                        Q_(float(curve.start_angle), 'radian'),
                        Q_(float(curve.sweep_angle), 'radian'),
                        name=curve.name or None)
                elif curve.kind == 'circle':
                    built[id(curve)] = sk.circle(
                        pt(curve.center_name, centre), radius,
                        name=curve.name or None)
            except ValueError:
                if curve.kind == 'circle':
                    built[id(curve)] = sk.circle(
                        pt(curve.center_name, centre), radius)
                elif _arc_ready(curve):
                    built[id(curve)] = sk.arc(
                        pt(curve.center_name, centre), radius,
                        Q_(float(curve.start_angle), 'radian'),
                        Q_(float(curve.sweep_angle), 'radian'))
    return sk, built


def _plan_others(target, others: Sequence, *, circles: bool) -> list:
    """Cutters the kernel plan should see, excluding the target.

    Tests and hover may rebuild the overlay list, so identity is not
    enough: skip ``_same_entity`` / ``_same_geometry`` copies. A full
    circle is a trim cutter only when the target is a circle.
    """
    found = []
    for item in others:
        if _same_entity(target, item) or _same_geometry(target, item):
            continue
        if isinstance(item, OverlayLine) or _is_arc(item):
            found.append(item)
            continue
        if circles and isinstance(item, OverlayCircle) and item.kind == 'circle':
            found.append(item)
    return found


def _trim_plan_others(target, others: Sequence) -> list:
    want_circles = (
        isinstance(target, OverlayCircle) and target.kind == 'circle')
    return _plan_others(target, others, circles=want_circles)


def _overlay_for(curves, built, kernel):
    if kernel is None:
        return None
    for curve in curves:
        if built.get(id(curve)) is kernel:
            return curve
    return None


def _line_edit_from_piece(kind, line, piece, curves, built):
    ends = _ends(line)
    if ends is None:
        return _no_geometry(kind, 'line')
    start, end = ends
    start_moved = math.hypot(
        piece.start[0] - start[0], piece.start[1] - start[1]) > POINT_MATCH_M
    end_moved = math.hypot(
        piece.end[0] - end[0], piece.end[1] - end[1]) > POINT_MATCH_M
    if start_moved and not end_moved:
        replace = 'start'
        point_uv = piece.start
        cutter = piece.start_cutter
    elif end_moved and not start_moved:
        replace = 'end'
        point_uv = piece.end
        cutter = piece.end_cutter
    else:
        return GapEdit(kind=KIND_TRIM, target=line, pieces=(piece,))
    other = _overlay_for(curves, built, cutter)
    t = _param(point_uv, start, end)
    return _line_edit(
        kind, line, replace,
        Crossing(
            t=0.0 if t is None else t,
            uv=point_uv,
            other=other,
            other_t=0.0,
        ),
    )


def _arc_edit_from_piece(kind, arc, piece):
    old_start = float(arc.start_angle)
    replace = (
        'start' if abs(float(piece.start_angle) - old_start) > 1e-9 else 'end')
    centre = _uv(arc.center_uv)
    radius = float(arc.radius)
    if replace == 'start':
        ang = float(piece.start_angle)
    else:
        ang = float(piece.start_angle) + float(piece.sweep_angle)
    point_uv = (
        (0.0, 0.0) if centre is None else
        (centre[0] + radius * math.cos(ang),
         centre[1] + radius * math.sin(ang)))
    return ArcEdit(
        kind=kind,
        arc=arc,
        replace=replace,
        start_angle=float(piece.start_angle),
        sweep_angle=float(piece.sweep_angle),
        point_uv=point_uv,
        other_name='',
    )


def _from_plan_trim(target, others, uv, what: str):
    """``plan_trim`` for a click. One piece is an end-trim; two is a gap."""
    from kenforma.sketch._trim import ArcPiece, LinePiece, TrimError, plan_trim

    curves = (target, *_trim_plan_others(target, others))
    sk, built = _sketch_from_curves(curves)
    kernel = built.get(id(target))
    if kernel is None:
        return _no_geometry('trim', what)
    try:
        plan = plan_trim(sk, kernel, _qty_pair(uv))
    except TrimError as exc:
        return _trim_refusal(exc, what)
    pieces = tuple(plan.pieces)
    if len(pieces) >= 2:
        return GapEdit(kind=KIND_TRIM, target=target, pieces=pieces)
    if len(pieces) != 1:
        return Refusal(
            "That edit would leave a curve with no length.",
            error_code='no_length')
    piece = pieces[0]
    if isinstance(target, OverlayLine) and isinstance(piece, LinePiece):
        return _line_edit_from_piece(KIND_TRIM, target, piece, curves, built)
    if _is_arc(target) and isinstance(piece, ArcPiece):
        return _arc_edit_from_piece(KIND_TRIM, target, piece)
    return GapEdit(kind=KIND_TRIM, target=target, pieces=pieces)


def _from_plan_extend(target, others, uv, what: str):
    """``plan_extend`` for a click, written as the existing end-edit."""
    from kenforma.sketch._extend import ExtendError, plan_extend

    curves = (target, *_plan_others(target, others, circles=True))
    sk, built = _sketch_from_curves(curves)
    kernel = built.get(id(target))
    if kernel is None:
        return _no_geometry('extend', what)
    try:
        plan = plan_extend(sk, kernel, _qty_pair(uv))
    except ExtendError as exc:
        return _extend_refusal(exc, what)
    other = _overlay_for(curves, built, plan.boundary)
    if isinstance(target, OverlayLine):
        ends = _ends(target)
        t = None if ends is None else _param(plan.hit, ends[0], ends[1])
        return _line_edit(
            KIND_EXTEND, target,
            'start' if plan.grow_start else 'end',
            Crossing(
                t=0.0 if t is None else t,
                uv=plan.hit,
                other=other,
                other_t=0.0,
            ),
        )
    new_start, new_sweep = plan.hit
    centre = _uv(target.center_uv)
    radius = float(target.radius or 0.0)
    ang = new_start if plan.grow_start else new_start + new_sweep
    point_uv = (
        (0.0, 0.0) if centre is None else
        (centre[0] + radius * math.cos(ang),
         centre[1] + radius * math.sin(ang)))
    return ArcEdit(
        kind=KIND_EXTEND,
        arc=target,
        replace='start' if plan.grow_start else 'end',
        start_angle=new_start,
        sweep_angle=new_sweep,
        point_uv=point_uv,
        other_name=_other_label(other) if other is not None else '',
    )


def _gap_from_plan(target, others, uv, what: str):
    return _from_plan_trim(target, others, uv, what)


def _trim_circle(source, placed, circle, uv, entities):
    from kenforma.sketch._trim import TrimError, plan_trim

    live = circle
    for item in entities:
        if isinstance(item, OverlayCircle) and item.kind == 'circle':
            if circle.name and item.name == circle.name:
                live = item
                break
            if item.lineno and item.lineno == circle.lineno:
                live = item
                break
    curves = [
        item for item in entities
        if isinstance(item, (OverlayLine, OverlayCircle))
    ]
    if live not in curves:
        curves = [live, *curves]
    sk, built = _sketch_from_curves(curves)
    kernel = built.get(id(live))
    if kernel is None:
        return Refusal(
            "That circle doesn't cross anything to trim to.",
            error_code='no_intersection')
    try:
        plan = plan_trim(sk, kernel, _qty_pair(uv))
    except TrimError as exc:
        return _trim_refusal(exc, 'circle')
    return _commit_gap(
        source, placed,
        GapEdit(kind=KIND_TRIM, target=circle, pieces=tuple(plan.pieces)))


def _commit_gap(source, placed, planned: GapEdit):
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to edit a sketch on.',
            'Sketches belong in the part file — the one with '
            'part = Part(...) — not in an assembly.')
    unit, source, tree = _ensure_length_unit(source, tree)
    angle_unit = 'degree'
    if planned.pieces and not hasattr(planned.pieces[0], 'start'):
        angle_unit, source, tree = _ensure_angle_unit(source, tree)
    refreshed = overlay_entities(source, placed)
    if isinstance(refreshed, Refusal):
        return refreshed
    if isinstance(planned.target, OverlayLine):
        return _write_line_pieces(
            source, tree, planned, refreshed, unit, placed)
    if isinstance(planned.target, OverlayCircle) and planned.target.kind == 'circle':
        return _write_circle_arc(
            source, planned, refreshed, angle_unit, placed)
    return _write_arc_pieces(
        source, planned, refreshed, angle_unit, placed)


def _name_at(entities, uv, used, assigned):
    for (px, py), name in assigned.items():
        if math.hypot(px - uv[0], py - uv[1]) <= POINT_MATCH_M:
            return name
    found = ''
    best = POINT_MATCH_M
    for item in entities:
        if (not isinstance(item, OverlayPoint) or not item.name
                or is_overlay_origin(item)):
            continue
        parsed = _uv(item.uv)
        if parsed is None:
            continue
        dist = math.hypot(parsed[0] - uv[0], parsed[1] - uv[1])
        if dist <= best:
            found = item.name
            best = dist
    if found:
        assigned[(uv[0], uv[1])] = found
        return found
    minted = _next_point_names(used, 1)[0]
    assigned[(uv[0], uv[1])] = minted
    return minted


def _write_line_pieces(source, tree, planned: GapEdit, refreshed, unit, placed):
    live = _match_line(
        [item for item in refreshed if isinstance(item, OverlayLine)],
        planned.target)
    if live is None:
        return Refusal(
            'That line disappeared while the edit was written.',
            'Run again (F5) and trim once more.')
    target = _sitting_function(tree, _part_name(tree), placed)
    used = reserved_sketch_names(source, target) if target is not None else set()
    used |= _module_names(tree)
    assigned = {}
    mints = []
    specs = []
    known = set()
    for item in refreshed:
        if (isinstance(item, OverlayPoint) and item.name
                and not is_overlay_origin(item)):
            known.add(item.name)
    for piece in planned.pieces:
        start_name = _name_at(refreshed, piece.start, used, assigned)
        end_name = _name_at(refreshed, piece.end, used, assigned)
        if start_name not in known:
            mints.append((start_name, piece.start))
            known.add(start_name)
        if end_name not in known:
            mints.append((end_name, piece.end))
            known.add(end_name)
        specs.append((start_name, end_name))
    if not specs:
        return Refusal(
            "That edit would leave a curve with no length.",
            error_code='no_length')
    text = source
    for name, uv in mints:
        text, live = _insert_point_before_line(
            text, live, _point_text(name, uv, unit))
        if isinstance(text, Refusal):
            return text
    text, call_line = _rewrite_line_call(text, live, specs[0][0], specs[0][1])
    if isinstance(text, Refusal):
        return text
    anchor = live.lineno
    names = [live.name]
    original_ends = (planned.target.start_name, planned.target.end_name)
    for start_name, end_name in specs[1:]:
        minted = _piece_name('L', used)
        if isinstance(minted, Refusal):
            return minted
        names.append(minted)
        text, anchor = _insert_call_after(
            text, anchor, f'{minted} = sk.line({start_name}, {end_name})')
        if isinstance(text, Refusal):
            return text
    text = _rewrite_fates(
        text, placed, planned.target, mode='gap',
        piece_names=tuple(names), ends=original_ends)
    if isinstance(text, Refusal):
        return text
    return _finish_pieces(text, call_line, live, placed, planned)


def _write_arc_pieces(source, planned: GapEdit, refreshed, angle_unit, placed):
    live = _match_arc(
        [item for item in refreshed if _is_arc(item)], planned.target)
    if live is None:
        return Refusal(
            'That arc disappeared while the edit was written.',
            'Run again (F5) and trim once more.')
    parts = _call_sources(source, live, 'sk.arc(')
    if isinstance(parts, Refusal):
        return parts
    first = planned.pieces[0]
    text, call_line = _rewrite_arc_call(
        source, live, first.start_angle, first.sweep_angle, angle_unit)
    if isinstance(text, Refusal):
        return text
    anchor = live.lineno
    names = [live.name]
    tree = ast.parse(text)
    target = _sitting_function(tree, _part_name(tree), placed)
    used = reserved_sketch_names(text, target) if target is not None else set()
    used |= _module_names(tree)
    for piece in planned.pieces[1:]:
        minted = _piece_name('A', used)
        if isinstance(minted, Refusal):
            return minted
        names.append(minted)
        call = (
            f'{minted} = sk.arc({parts[0]}, {parts[1]}, '
            f'{_angle_text(piece.start_angle, angle_unit)}, '
            f'{_angle_text(piece.sweep_angle, angle_unit)})')
        text, anchor = _insert_call_after(text, anchor, call)
        if isinstance(text, Refusal):
            return text
    text = _rewrite_fates(
        text, placed, planned.target, mode='gap', piece_names=tuple(names))
    if isinstance(text, Refusal):
        return text
    return _finish_pieces(text, call_line, live, placed, planned)


def _write_circle_arc(source, planned: GapEdit, refreshed, angle_unit, placed):
    live = None
    for item in refreshed:
        if isinstance(item, OverlayCircle) and item.kind == 'circle':
            if planned.target.name and item.name == planned.target.name:
                live = item
                break
            if item.lineno == planned.target.lineno:
                live = item
    if live is None:
        return Refusal(
            'That circle disappeared while the edit was written.',
            'Run again (F5) and trim once more.')
    piece = planned.pieces[0]
    text, call_line = _rewrite_circle_call(
        source, live, piece.start_angle, piece.sweep_angle, angle_unit)
    if isinstance(text, Refusal):
        return text
    text = _rewrite_fates(
        text, placed, live, mode='shorten', piece_names=(live.name,))
    if isinstance(text, Refusal):
        return text
    return _finish_pieces(text, call_line, live, placed, planned)


def _unknown_constraint(source, placed, curve):
    from kenforma.ui.sketch_source_fate import unknown_constraint
    return unknown_constraint(source, placed, curve)


def _piece_name(prefix, used):
    from kenforma.ui.sketch_source_fate import piece_name
    return piece_name(prefix, used)


def _rewrite_fates(source, placed, curve, **kwargs):
    from kenforma.ui.sketch_source_fate import rewrite_constraints
    return rewrite_constraints(source, placed, curve, **kwargs)


def _gap_cutter_labels(planned) -> tuple:
    """Named cutters on ``GapEdit.pieces``, in first-seen order."""
    labels = []
    seen = set()
    for piece in getattr(planned, 'pieces', ()) or ():
        for attr in ('start_cutter', 'end_cutter'):
            cutter = getattr(piece, attr, None)
            if cutter is None:
                continue
            name = getattr(cutter, 'write_name', '') or getattr(cutter, 'name', '')
            if not name or name in seen:
                continue
            seen.add(name)
            labels.append(name)
    return tuple(labels)


def _join_cutter_labels(labels) -> str:
    if len(labels) == 1:
        return labels[0]
    if len(labels) == 2:
        return f'{labels[0]} and {labels[1]}'
    return f'{", ".join(labels[:-1])}, and {labels[-1]}'


def _finish_pieces(text, call_line, live, placed, planned=None):
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            'That edit would leave the file unparseable.',
            'Fix the sketch by hand and run again (F5).')
    label = live.write_name or live.name or 'the curve'
    where = _where(placed)
    others = _gap_cutter_labels(planned)
    if others:
        summary = f'Trimmed {label} to meet {_join_cutter_labels(others)} on {where}.'
    else:
        summary = f'Trimmed middle of {label} on {where}.'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=summary,
    )


def _insert_call_after(source: str, lineno: int, call: str):
    lines = source.splitlines()
    if lineno < 1 or lineno > len(lines):
        return Refusal(
            'That curve has no source this can edit.',
            'Run again (F5).'), 0
    original = lines[lineno - 1]
    indent = original[:len(original) - len(original.lstrip())]
    lines.insert(lineno, indent + call)
    return _join(source, lines), lineno + 1


def _call_sources(source: str, curve, marker: str):
    lines = source.splitlines()
    if curve.lineno < 1 or curve.lineno > len(lines):
        return Refusal(
            'That curve has no source this can edit.',
            'Run again (F5).')
    stripped = lines[curve.lineno - 1].lstrip()
    try:
        stmt = ast.parse(stripped).body[0]
    except SyntaxError:
        return Refusal(
            'That curve has no call this can rewrite.',
            'Run again (F5).')
    call = stmt.value if isinstance(stmt, ast.Assign) else getattr(stmt, 'value', None)
    if not isinstance(call, ast.Call) or len(call.args) < 2:
        return Refusal(
            'That curve has no call this can rewrite.',
            'Run again (F5).')
    center = ast.get_source_segment(stripped, call.args[0])
    radius = ast.get_source_segment(stripped, call.args[1])
    if not center or not radius:
        return Refusal(
            'That curve has no call this can rewrite.',
            'Run again (F5).')
    return center, radius


def _rewrite_circle_call(source, circle, start_rad, sweep_rad, angle_unit):
    lines = source.splitlines()
    if circle.lineno < 1 or circle.lineno > len(lines):
        return Refusal(
            'That circle has no source this can edit.',
            'Run again (F5).'), 0
    original = lines[circle.lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    idx = stripped.find('sk.circle(')
    if idx < 0:
        return Refusal(
            'That circle has no sk.circle call this can rewrite.',
            'Run again (F5).'), 0
    parts = _call_sources(source, circle, 'sk.circle(')
    if isinstance(parts, Refusal):
        return parts, 0
    name_kw = _name_kwarg(stripped)
    prefix = stripped[:idx]
    lines[circle.lineno - 1] = (
        f'{indent}{prefix}sk.arc({parts[0]}, {parts[1]}, '
        f'{_angle_text(start_rad, angle_unit)}, '
        f'{_angle_text(sweep_rad, angle_unit)}{name_kw})')
    return _join(source, lines), circle.lineno


__all__ = [
    'KIND_EXTEND', 'KIND_SPLIT', 'KIND_TRIM', 'POINT_MATCH_M',
    'TRIM_EXTEND_KINDS',
    'ArcEdit', 'Crossing', 'GapEdit', 'LineEdit',
    'apply_edit', 'apply_extend', 'apply_trim',
    'hit_trim_target', 'prompt_for', 'resolve_extend',
    'resolve_trim', 'resolve_trim_or_delete',
    'whole_delete_is_safe',
]
