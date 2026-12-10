"""
kenforma.ui.sketch_split
========================
Split a sketch line, arc, or circle on the overlay.

No Qt. A click on a line or an arc is the split point: the projection
onto the curve, not a snap to a second cutter. A circle waits for a
second click (see :mod:`kenforma.ui.sketch_power_trim`) and then
becomes two ``sk.arc`` calls. There is no ``sk.split``.

An endpoint pick is ``not_interior``. A pick off an arc is
``not_on_curve``. One point on a circle, when this function is asked
to write, is ``needs_second_point`` and writes nothing.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass
from typing import Optional, Sequence

from kenforma.ui.picking import Refusal

from kenforma.ui.sketch_constraint import (
    HIT_M, OverlayCircle, OverlayLine, _sitting_function,
    overlay_entities, overlay_lines,
)
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import (
    SourceEdit, _angle_text, _ensure_angle_unit, _ensure_length_unit,
    _join, _next_point_names, _parse, _part_name, _point_text,
    reserved_sketch_names,
)
from kenforma.sketch._split import (
    NEEDS_SECOND, NO_LENGTH, NOT_INTERIOR, UNSUPPORTED,
)
from kenforma.ui.sketch_trim import (
    POINT_MATCH_M,
    _assignment_at, _ends, _is_arc, _match_arc, _match_line,
    _module_names, _param, _piece_name, _point_on, _rewrite_arc_call,
    _rewrite_line_call, _insert_point_before_line, _reuse_point,
    _unknown_constraint, _rewrite_fates, _uv, _where, hit_trim_target,
)

KIND_SPLIT = 'split'

NEEDS_RUN = (
    'Split needs the file to run first. Run it (F5), then split again.'
)


@dataclass(frozen=True)
class SplitEdit:
    """What a split will write.

    ``reuse_name`` is an existing point at ``point_uv``, or ``''``
    when a new ``sk.point`` must be minted. The original line
    becomes ``start → point`` and a new line ``point → end``.
    """

    line: OverlayLine
    point_uv: tuple
    reuse_name: str
    other_name: str


def prompt_for_split() -> str:
    """Status-bar text while split is waiting for a click."""
    return ('Split: click a line or an arc to break it in two. '
            'A circle takes two clicks. Esc cancels.')


def resolve_split(line: OverlayLine, others: Sequence,
                  uv) -> 'SplitEdit | Refusal':
    """The split ``line`` should take at the click's projection."""
    parsed = _uv(uv)
    ends = _ends(line)
    if parsed is None or ends is None:
        return Refusal(
            'That line has no position this can split yet.',
            'Run again (F5) so the overlay has live coordinates, then '
            'split once more.')
    start, end = ends
    t_click = _param(parsed, start, end)
    if t_click is None:
        return Refusal(NO_LENGTH, error_code='no_length')
    length = math.hypot(end[0] - start[0], end[1] - start[1])
    if (t_click <= 0.0 or t_click >= 1.0
            or t_click * length <= 1e-9
            or (1.0 - t_click) * length <= 1e-9):
        return Refusal(NOT_INTERIOR, error_code='not_interior')
    foot = _point_on(start, end, t_click)
    return SplitEdit(
        line=line,
        point_uv=foot,
        reuse_name=_reuse_at_uv(others, line, foot),
        other_name='the click',
    )


def apply_split(source: str, placed, uv, line=None, *, run=None
                ) -> 'SourceEdit | Refusal':
    """Split the clicked curve at the click, or at two circle clicks."""
    pair = _point_pair(uv)
    if pair is not None:
        uv, uv_b = pair
    else:
        uv_b = None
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
        line = hit_trim_target(uv, entities, tolerance_m=HIT_M)
    if line is None:
        return Refusal(
            'That click did not hit a sketch line.',
            prompt_for_split())
    if _is_arc(line):
        return _apply_arc_split(source, placed, uv, line, run=run)
    if isinstance(line, OverlayCircle) and line.kind == 'circle':
        if uv_b is None:
            return Refusal(NEEDS_SECOND, error_code='needs_second_point')
        return _apply_circle_split(source, placed, uv, uv_b, line, run=run)
    if not isinstance(line, OverlayLine):
        return Refusal(UNSUPPORTED, error_code='unsupported_kind')
    if line.start_uv is None or line.end_uv is None:
        return Refusal(
            'That line has no position this can split yet.',
            'Run again (F5) so the overlay has live coordinates, then '
            'split once more.')

    others = [
        item for item in entities
        if isinstance(item, OverlayLine) and item is not line
    ]
    planned = resolve_split(line, others, uv)
    if isinstance(planned, Refusal):
        return planned

    if min(_half_lengths(planned)) <= 1e-9:
        return Refusal(NO_LENGTH, error_code='no_length')
    blocked = _unknown_constraint(source, placed, line)
    if blocked is not None:
        return blocked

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
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(
            'This plane has no sketch with geometry on it yet.',
            'Draw on the overlay first, then split it.')

    # Re-find the line after a possible unit-import insert.
    refreshed = overlay_lines(source, placed)
    if isinstance(refreshed, Refusal):
        return refreshed
    live = _match_line(refreshed, planned.line)
    if live is None:
        return Refusal(
            'That line disappeared while the edit was written.',
            'Run again (F5) and split once more.')
    planned = SplitEdit(
        line=live,
        point_uv=planned.point_uv,
        reuse_name=planned.reuse_name,
        other_name=planned.other_name,
    )
    kernel_plan = _plan_split_on_source(
        source, live, planned.point_uv, placed=placed, run=run)
    if isinstance(kernel_plan, Refusal):
        return kernel_plan
    fate_plan = kernel_plan

    reuse = planned.reuse_name or _reuse_point(
        entities, planned.point_uv, live)
    used = reserved_sketch_names(source, target)
    used |= _module_names(tree)
    original_ends = (live.start_name, live.end_name)
    assigned = _assignment_at(source, live.lineno, 'sk.line(')
    keeper = assigned
    if not keeper:
        keeper = _piece_name('L', used)
        if isinstance(keeper, Refusal):
            return keeper
    second = _piece_name('L', used)
    if isinstance(second, Refusal):
        return second
    text = source
    if not reuse:
        reuse = _next_point_names(used, 1)[0]
        point_line = _point_text(reuse, planned.point_uv, unit)
        text, live = _insert_point_before_line(text, live, point_line)
        if isinstance(text, Refusal):
            return text

    if reuse == live.start_name or reuse == live.end_name:
        return Refusal(
            'That split would collapse one half onto one point.',
            'Click a different crossing.')

    text, _call_line = _rewrite_line_call(
        text, live, live.start_name, reuse)
    if isinstance(text, Refusal):
        return text
    if not assigned:
        text = _bind_assigned_line(text, live, keeper)
    text, call_line = _insert_line_after(
        text, live, f'{second} = sk.line({reuse}, {live.end_name})')
    if isinstance(text, Refusal):
        return text
    named = live if assigned else _renamed(live, keeper)
    text = _rewrite_fates(
        text, placed, named, mode='split',
        piece_names=(keeper, second), ends=original_ends,
        plan=fate_plan)
    if isinstance(text, Refusal):
        return text
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            'That edit would leave the file unparseable.',
            'Fix the sketch by hand and run again (F5).')
    where = _where(placed)
    label = keeper or 'the line'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Split {label} on {where}.',
    )


def _bind_assigned_line(source: str, line: OverlayLine, name: str) -> str:
    lines = source.splitlines()
    original = lines[line.lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    if stripped.startswith('sk.line('):
        lines[line.lineno - 1] = f'{indent}{name} = {stripped}'
    return _join(source, lines)


def _renamed(line: OverlayLine, name: str) -> OverlayLine:
    return OverlayLine(
        name=name,
        start_name=line.start_name,
        end_name=line.end_name,
        start_uv=line.start_uv,
        end_uv=line.end_uv,
        lineno=line.lineno,
        construction_name=line.construction_name,
    )


def _reuse_at_uv(others, line: OverlayLine, uv) -> str:
    """An existing endpoint that already sits on the split."""
    banned = {line.start_name, line.end_name}
    for other in others:
        if not isinstance(other, OverlayLine):
            continue
        for name, point in (
                (other.start_name, other.start_uv),
                (other.end_name, other.end_uv),
        ):
            if not name or name in banned:
                continue
            parsed = _uv(point)
            if parsed is None:
                continue
            if math.hypot(parsed[0] - uv[0], parsed[1] - uv[1]) <= POINT_MATCH_M:
                return name
    return ''


def _point_pair(uv):
    """Two sketch points, not one ``(x, y)``."""
    if not isinstance(uv, (tuple, list)) or len(uv) != 2:
        return None
    first, second = uv
    if (isinstance(first, (tuple, list)) and len(first) == 2
            and isinstance(second, (tuple, list)) and len(second) == 2
            and not isinstance(first[0], (tuple, list))):
        try:
            float(first[0])
            float(second[0])
        except (TypeError, ValueError):
            return None
        return (tuple(first), tuple(second))
    return None


def _apply_arc_split(source, placed, uv, arc, *, run=None):
    from kenforma.ui.sketch_trim import _call_sources, _insert_call_after

    blocked = _unknown_constraint(source, placed, arc)
    if blocked is not None:
        return blocked
    kernel_plan = _plan_split_on_source(
        source, arc, uv, placed=placed, run=run)
    if isinstance(kernel_plan, Refusal):
        return kernel_plan
    plan = kernel_plan
    fate_plan = kernel_plan
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    angle_unit, source, tree = _ensure_angle_unit(source, tree)
    refreshed = overlay_entities(source, placed)
    if isinstance(refreshed, Refusal):
        return refreshed
    live = _match_arc([item for item in refreshed if _is_arc(item)], arc)
    if live is None:
        return Refusal(
            'That arc disappeared while the edit was written.',
            'Run again (F5) and split once more.')
    parts = _call_sources(source, live, 'sk.arc(')
    if isinstance(parts, Refusal):
        return parts
    start_a, sweep_a = plan.pieces[0]
    start_b, sweep_b = plan.pieces[1]
    text, call_line = _rewrite_arc_call(
        source, live, start_a, sweep_a, angle_unit)
    if isinstance(text, Refusal):
        return text
    tree = ast.parse(text)
    target = _sitting_function(tree, _part_name(tree), placed)
    used = reserved_sketch_names(text, target) if target is not None else set()
    used |= _module_names(tree)
    assigned = _assignment_at(text, live.lineno, 'sk.arc(')
    keeper = assigned
    if not keeper:
        keeper = _piece_name('A', used)
        if isinstance(keeper, Refusal):
            return keeper
        text = _bind_assigned_call(text, live, keeper, 'sk.arc(')
    second_name = _piece_name('A', used)
    if isinstance(second_name, Refusal):
        return second_name
    second = (
        f'{second_name} = sk.arc({parts[0]}, {parts[1]}, '
        f'{_angle_text(start_b, angle_unit)}, '
        f'{_angle_text(sweep_b, angle_unit)})')
    text, call_line = _insert_call_after(text, live.lineno, second)
    if isinstance(text, Refusal):
        return text
    named = live if assigned else _renamed_circle(live, keeper)
    text = _rewrite_fates(
        text, placed, named, mode='split',
        piece_names=(keeper, second_name), plan=fate_plan)
    if isinstance(text, Refusal):
        return text
    return _parsed_edit(text, call_line, named, placed, 'arc')


def _apply_circle_split(source, placed, uv, uv_b, circle, *, run=None):
    from kenforma.ui.sketch_trim import (
        _insert_call_after, _rewrite_circle_call,
    )

    blocked = _unknown_constraint(source, placed, circle)
    if blocked is not None:
        return blocked
    kernel_plan = _plan_split_on_source(
        source, circle, uv, uv_b, placed=placed, run=run)
    if isinstance(kernel_plan, Refusal):
        return kernel_plan
    plan = kernel_plan
    fate_plan = kernel_plan
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    angle_unit, source, tree = _ensure_angle_unit(source, tree)
    refreshed = overlay_entities(source, placed)
    if isinstance(refreshed, Refusal):
        return refreshed
    live = None
    for item in refreshed:
        if isinstance(item, OverlayCircle) and item.kind == 'circle':
            if circle.name and item.name == circle.name:
                live = item
                break
            if item.lineno == circle.lineno:
                live = item
    if live is None:
        return Refusal(
            'That circle disappeared while the edit was written.',
            'Run again (F5) and split once more.')
    start_a, sweep_a = plan.pieces[0]
    start_b, sweep_b = plan.pieces[1]
    text, call_line = _rewrite_circle_call(
        source, live, start_a, sweep_a, angle_unit)
    if isinstance(text, Refusal):
        return text
    from kenforma.ui.sketch_trim import _call_sources
    parts = _call_sources(text, live, 'sk.arc(')
    if isinstance(parts, Refusal):
        return parts
    tree = ast.parse(text)
    target = _sitting_function(tree, _part_name(tree), placed)
    used = reserved_sketch_names(text, target) if target is not None else set()
    used |= _module_names(tree)
    assigned = _assignment_at(text, live.lineno, 'sk.arc(')
    keeper = assigned
    if not keeper:
        keeper = _piece_name('A', used)
        if isinstance(keeper, Refusal):
            return keeper
        text = _bind_assigned_call(text, live, keeper, 'sk.arc(')
    second_name = _piece_name('A', used)
    if isinstance(second_name, Refusal):
        return second_name
    second = (
        f'{second_name} = sk.arc({parts[0]}, {parts[1]}, '
        f'{_angle_text(start_b, angle_unit)}, '
        f'{_angle_text(sweep_b, angle_unit)})')
    text, call_line = _insert_call_after(text, live.lineno, second)
    if isinstance(text, Refusal):
        return text
    named = live if assigned else _renamed_circle(live, keeper)
    text = _rewrite_fates(
        text, placed, named, mode='split',
        piece_names=(keeper, second_name), plan=fate_plan)
    if isinstance(text, Refusal):
        return text
    return _parsed_edit(text, call_line, named, placed, 'circle')


def _bind_assigned_call(source: str, curve, name: str, marker: str) -> str:
    lines = source.splitlines()
    original = lines[curve.lineno - 1]
    stripped = original.lstrip()
    indent = original[:len(original) - len(stripped)]
    if stripped.startswith(marker):
        lines[curve.lineno - 1] = f'{indent}{name} = {stripped}'
    return _join(source, lines)


def _renamed_circle(curve, name: str):
    return OverlayCircle(
        name=name,
        center_name=curve.center_name,
        radius=curve.radius,
        center_uv=curve.center_uv,
        lineno=curve.lineno,
        construction_name=curve.construction_name,
        kind=curve.kind,
        start_angle=curve.start_angle,
        sweep_angle=curve.sweep_angle,
    )


def _needs_run() -> Refusal:
    return Refusal(NEEDS_RUN, error_code='needs_run')


def _plan_split_on_source(source, curve, point, point_b=None, *, placed=None,
                          run=None):
    """``plan_split`` on the sketch from the last successful run.

    The line, arc, and circle writers all come through here. This does
    not execute the buffer. ``run`` is that run of this exact text.
    The sketch is the one for the sitting function and the plane of
    the click, not the first geometry match in the part. A feature
    the run registered wins. Otherwise the idle map on that run is
    used: the window built each uncalled ``@part.sketch`` once, after
    the exec, without registering it.

    A missing run, a sketch the idle build did not produce (the body
    raised), or a curve that is not on that sketch is ``needs_run``,
    and the file is left unchanged. The click does not call the
    function, does not build the idle sketch, and does not execute
    the buffer. There is no source-table serializer. A kernel
    ``SplitError`` is a :class:`Refusal`. ``SystemExit`` propagates.
    """
    from kenforma.sketch._split import SplitError, plan_split

    if (run is None or not getattr(run, 'success', False)
            or getattr(run, 'part', None) is None):
        return _needs_run()
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return _needs_run()
    part_name = _part_name(tree)
    func = None if part_name is None else _sitting_function(
        tree, part_name, placed)
    if func is None:
        return _needs_run()
    sketch = _sketch_for_sitting(run.part, func.name, placed, run)
    if sketch is None:
        return _needs_run()
    kernel = _kernel_curve(sketch, curve)
    if kernel is None:
        return _needs_run()
    second = None if point_b is None else _qty(point_b)
    try:
        return plan_split(sketch, kernel, _qty(point), second)
    except SplitError as exc:
        return Refusal(exc.args[0], error_code=exc.code)


def _sketch_for_sitting(part, func_name, placed, run=None):
    """The sketch for ``func_name`` on ``placed``.

    The last registered sketch feature wins. When the run never
    registered one, the idle map on ``run`` is the fallback. That
    map is not a feature.
    """
    from kenforma.ui.sketch_draw import face_handle, plane_name, plane_offset_si

    handle = face_handle(placed)
    want_plane = plane_name(placed)
    want_offset = plane_offset_si(placed)
    found = None
    for feature in getattr(part, '_features', ()):
        if getattr(feature, 'kind', '') != 'sketch':
            continue
        params = getattr(feature, 'params', None) or {}
        if params.get('function') != func_name:
            continue
        plane_obj = params.get('plane_obj')
        if handle is not None:
            if getattr(plane_obj, 'source_face', None) != handle:
                continue
        else:
            got = getattr(getattr(plane_obj, 'plane', None), 'value', None)
            if got != want_plane:
                continue
            offset = float(getattr(plane_obj, 'offset', 0.0) or 0.0)
            if abs(offset - want_offset) > 1e-9:
                continue
        sketch = params.get('sketch')
        if sketch is not None:
            found = sketch
    if found is not None:
        return found
    from kenforma.ui.runner import idle_sketch_for
    return idle_sketch_for(run, func_name, placed)


def _kernel_curve(sketch, curve):
    """The file's entity for this overlay curve, matched by geometry."""
    if isinstance(curve, OverlayLine) and not _is_arc(curve):
        ends = _ends(curve)
        hits = [] if ends is None else [
            line for line in sketch._lines.values()
            if _same_segment(line, ends)
        ]
    elif _is_arc(curve):
        hits = [
            arc for arc in sketch._arcs.values() if _same_arc(arc, curve)
        ]
    elif isinstance(curve, OverlayCircle) and getattr(curve, 'kind', '') == 'circle':
        hits = [
            item for item in sketch._circles.values()
            if _same_circle_geom(item, curve)
        ]
    else:
        return None
    if not hits:
        return None
    if getattr(curve, 'name', ''):
        for item in hits:
            if item.name == curve.name:
                return item
    return hits[0]


def _near_uv(left, right) -> bool:
    return math.hypot(left[0] - right[0], left[1] - right[1]) <= 1e-6


def _same_segment(line, ends) -> bool:
    start = (line.start.x, line.start.y)
    finish = (line.end.x, line.end.y)
    forward = _near_uv(start, ends[0]) and _near_uv(finish, ends[1])
    backward = _near_uv(start, ends[1]) and _near_uv(finish, ends[0])
    return forward or backward


def _same_arc(arc, curve) -> bool:
    centre = _uv(curve.center_uv)
    if centre is None or not curve.radius:
        return False
    if not _near_uv((arc.center.x, arc.center.y), centre):
        return False
    if abs(float(arc.radius) - float(curve.radius)) > 1e-6:
        return False
    if curve.start_angle is None or curve.sweep_angle is None:
        return True
    return (
        abs(float(arc.start_angle) - float(curve.start_angle)) < 1e-5
        and abs(float(arc.sweep_angle) - float(curve.sweep_angle)) < 1e-5
    )


def _same_circle_geom(circle, curve) -> bool:
    centre = _uv(curve.center_uv)
    if centre is None or not curve.radius:
        return False
    return (
        _near_uv((circle.center.x, circle.center.y), centre)
        and abs(float(circle.radius) - float(curve.radius)) <= 1e-6
    )


def _qty(uv):
    from kenforma.units import Q_
    parsed = _uv(uv)
    if parsed is None:
        return uv
    return (Q_(parsed[0], 'meter'), Q_(parsed[1], 'meter'))


def _parsed_edit(text, call_line, live, placed, what: str):
    try:
        ast.parse(text)
    except SyntaxError:
        return Refusal(
            'That edit would leave the file unparseable.',
            'Fix the sketch by hand and run again (F5).')
    label = live.write_name or live.name or f'the {what}'
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Split {label} on {_where(placed)}.',
    )


def _half_lengths(planned: SplitEdit) -> tuple[float, float]:
    ends = _ends(planned.line)
    if ends is None:
        return (0.0, 0.0)
    start, end = ends
    return (
        math.hypot(planned.point_uv[0] - start[0],
                   planned.point_uv[1] - start[1]),
        math.hypot(planned.point_uv[0] - end[0],
                   planned.point_uv[1] - end[1]),
    )


def _insert_line_after(source: str, line: OverlayLine, call: str):
    lines = source.splitlines()
    if line.lineno < 1 or line.lineno > len(lines):
        return Refusal(
            'That line has no source this can edit.',
            'Give the line a name and run again (F5).'), 0
    original = lines[line.lineno - 1]
    indent = original[:len(original) - len(original.lstrip())]
    lines.insert(line.lineno, indent + call)
    return _join(source, lines), line.lineno + 1


__all__ = [
    'KIND_SPLIT', 'SplitEdit',
    'apply_split', 'prompt_for_split', 'resolve_split',
]
