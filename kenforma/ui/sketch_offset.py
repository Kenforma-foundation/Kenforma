"""
kenforma.ui.sketch_offset
=========================
Offset a selected sketch chain. No Qt.

A commit writes ``offset_entities(...)`` into the sitting sketch.
That call is the parametric relation: edit the distance and run
again. No new solver residual and no public sketch API.
"""

from __future__ import annotations

import ast
import math
from dataclasses import dataclass

from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine
from kenforma.sketch.offset import OffsetError, offset_entities
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, _sitting_function,
)
from kenforma.ui.sketch_construction import _ensure_geom_name
from kenforma.ui.sketch_draw import arc_polyline, can_author
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _ensure_length_unit, _imported_names,
    _join, _last_import_line, _length_text, _parse, _part_name,
    reserved_sketch_names,
)
from kenforma.ui._source_rewrite import (
    display_length_unit,
    finish_candidate,
    first_unit_conflict,
    misleading_unit_refusal,
    safe_rewrite,
)
from kenforma.units import meter, radian

DEFAULT_DISTANCE_M = 0.002
WINDOW_TITLE = 'Offset Entities'
ACTION_TEXT = '&Offset Entities'
REVERSE_LABEL = 'Reverse'
MSG_EMPTY_SELECTION = (
    'Select a sketch line, arc, or circle chain first.')
HINT_EMPTY_SELECTION = 'Click the entities, then Offset Entities.'
MSG_NOT_A_LENGTH = 'Offset distance must be a length.'
HINT_NOT_A_LENGTH = 'Enter a non-zero distance.'
MSG_ZERO_DISTANCE = (
    'Offset distance must be a non-zero finite length.')
HINT_ZERO_DISTANCE = 'Enter a distance greater than zero.'
HINT_PREVIEW_REFUSAL = 'Change the distance or Reverse.'
_CLOSED_SIDES = ('outward', 'inward')
_OPEN_SIDES = ('left', 'right')
_POINT_TOL = 1e-9


def distance_label(unit: str) -> str:
    """Form label for the distance spin box, e.g. ``Distance (mm)``."""
    return f'Distance ({unit})'


@dataclass(frozen=True)
class OffsetPlan:
    """Distance (SI metres) and the kernel ``side`` for one commit."""

    distance_m: float
    side: str


def offset_targets(entities) -> tuple:
    """Lines, arcs, and circles from a selection. Points are dropped."""
    found = []
    for item in entities or ():
        if isinstance(item, OverlayPoint):
            continue
        if isinstance(item, (OverlayLine, OverlayCircle)):
            found.append(item)
    return tuple(found)


def default_side(entities) -> str:
    """``outward`` on a closed chain or circle; ``left`` on an open chain."""
    return 'outward' if _is_closed(entities) else 'left'


def flip_side(side: str) -> str:
    """The opposite offset side. Unknown names become ``inward``."""
    return {
        'outward': 'inward', 'inward': 'outward',
        'left': 'right', 'right': 'left',
    }.get(side, 'inward')


def file_length_unit(source: str) -> str:
    """The file's length unit, or ``mm`` when none is imported.

    Display labels use the canonical kind, so ``inch as mm`` is labelled
    inch rather than the local alias.
    """
    return display_length_unit(source)


def preview_polylines(entities, distance_m: float, side: str):
    """UV polylines of a live offset, or a :class:`Refusal`."""
    targets = offset_targets(entities)
    if not targets:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    try:
        distance = float(distance_m)
    except (TypeError, ValueError):
        return Refusal(MSG_NOT_A_LENGTH, HINT_NOT_A_LENGTH)
    if not math.isfinite(distance) or distance == 0.0:
        return Refusal(MSG_ZERO_DISTANCE, HINT_ZERO_DISTANCE)
    built = _throwaway(targets)
    if isinstance(built, Refusal):
        return built
    sketch, handles = built
    try:
        made = offset_entities(sketch, handles, abs(distance) * meter, side=side)
    except OffsetError as exc:
        return Refusal(str(exc), HINT_PREVIEW_REFUSAL)
    except (TypeError, ValueError) as exc:
        return Refusal(str(exc), HINT_PREVIEW_REFUSAL)
    return tuple(_entity_polyline(item) for item in made if _entity_polyline(item))


def commit_offset(source: str, placed, entities, distance_m: float, side: str):
    """Write ``offset_entities`` into the sitting sketch. One SourceEdit."""
    return safe_rewrite(
        _commit_offset, source, placed, entities, distance_m, side)


def _commit_offset(source: str, placed, entities, distance_m: float, side: str):
    targets = offset_targets(entities)
    if not targets:
        return Refusal(MSG_EMPTY_SELECTION, HINT_EMPTY_SELECTION)
    if not can_author(placed):
        name = getattr(placed, 'identifier', 'that face') if placed else 'nothing'
        return Refusal(
            f'{name} is not a planar face or reference plane a sketch '
            f'can sit on.',
            'Sit the sketch on XY, XZ, YZ, an offset of those, or a '
            'named planar face, then offset.')
    try:
        distance = float(distance_m)
    except (TypeError, ValueError):
        return Refusal(MSG_NOT_A_LENGTH, HINT_NOT_A_LENGTH)
    if not math.isfinite(distance) or distance == 0.0:
        return Refusal(MSG_ZERO_DISTANCE, HINT_ZERO_DISTANCE)
    if side not in (*_CLOSED_SIDES, *_OPEN_SIDES):
        return Refusal(
            f'offset side {side!r} must be left, right, outward, or inward.',
            'Reverse, then offset again.')

    preview = preview_polylines(targets, distance, side)
    if isinstance(preview, Refusal):
        return preview

    conflict = first_unit_conflict(source)
    if isinstance(conflict, Refusal):
        return conflict
    aliased = misleading_unit_refusal(source)
    if isinstance(aliased, Refusal):
        return aliased

    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal(
            'This file has no Part to offset in.',
            'Open the part file — the one with part = Part(...) — '
            'and offset there.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal(
            'This plane has no sketch to offset in.',
            'Draw on the overlay first.')

    text, tree = source, tree
    target = _sitting_function(tree, part, placed)
    if target is None:                                         # pragma: no cover
        return Refusal(
            'The sketch disappeared while the offset was written.',
            'Run again (F5) and offset once more.')
    used = reserved_sketch_names(text, target)
    names = []
    for entity in targets:
        name, text, target, used = _ensure_geom_name(
            text, target, entity, used)
        if isinstance(name, Refusal):
            return name
        names.append(name)
        tree = ast.parse(text)
        target = _sitting_function(tree, part, placed)
        if target is None:                                     # pragma: no cover
            return Refusal(
                'The sketch disappeared while the offset was written.',
                'Run again (F5) and offset once more.')
        used = reserved_sketch_names(text, target) | set(used)

    emit_unit, text, tree = _ensure_length_unit(text, ast.parse(text))
    text, tree = _ensure_offset_import(text, tree)
    target = _sitting_function(tree, part, placed)
    if target is None:                                         # pragma: no cover
        return Refusal(
            'The sketch disappeared while the offset was written.',
            'Run again (F5) and offset once more.')

    listed = ', '.join(names)
    length = _length_text(abs(distance), emit_unit, text)
    call = (
        f'offset_entities(sk, [{listed}], {length}, '
        f'side={side!r})'
    )
    text, call_line = _append_to_sketch(text, target, [call])
    label = names[0] if len(names) == 1 else f'{len(names)} entities'
    finished = finish_candidate(
        source, text, call_line=call_line,
        summary=f'Offset {label} {side} by {length}.',
    )
    if isinstance(finished, Refusal):
        return finished
    return SourceEdit(
        text=finished.text,
        call_line=call_line,
        summary=finished.summary,
        base=source,
    )


def _ensure_offset_import(source: str, tree):
    """Add ``from kenforma.sketch.offset import offset_entities`` once."""
    if 'offset_entities' in _imported_names(tree):
        return source, tree
    after = _last_import_line(tree)
    lines = source.splitlines()
    block = 'from kenforma.sketch.offset import offset_entities'
    if after <= 0:
        new = [block, ''] + lines
    else:
        insert = [block]
        if after <= len(lines) and lines[after - 1].strip():
            insert = [''] + insert
        new = lines[:after] + insert + lines[after:]
    text = _join(source, new)
    return text, ast.parse(text)


def _is_closed(entities) -> bool:
    items = offset_targets(entities)
    if any(isinstance(item, OverlayCircle) and item.kind != 'arc' for item in items):
        return True
    if len(items) < 2:
        return False
    ends = [_curve_ends(item) for item in items]
    if any(pair[0] is None or pair[1] is None for pair in ends):
        return False
    for index, (_start, end) in enumerate(ends):
        nxt = ends[(index + 1) % len(ends)][0]
        if math.hypot(end[0] - nxt[0], end[1] - nxt[1]) > _POINT_TOL:
            return False
    return True


def _curve_ends(entity):
    if isinstance(entity, OverlayLine):
        return entity.start_uv, entity.end_uv
    if not isinstance(entity, OverlayCircle) or entity.kind != 'arc':
        return None, None
    center, radius = entity.center_uv, entity.radius
    start, sweep = entity.start_angle, entity.sweep_angle
    if center is None or radius is None or start is None or sweep is None:
        return None, None
    try:
        cx, cy, radius = float(center[0]), float(center[1]), float(radius)
        start, sweep = float(start), float(sweep)
    except (TypeError, ValueError, IndexError):
        return None, None
    return (
        (cx + radius * math.cos(start), cy + radius * math.sin(start)),
        (cx + radius * math.cos(start + sweep),
         cy + radius * math.sin(start + sweep)),
    )


def _throwaway(entities):
    sketch = Sketch(name='offset_preview')
    handles = []
    for entity in entities:
        if isinstance(entity, OverlayLine):
            if entity.start_uv is None or entity.end_uv is None:
                return Refusal(
                    'Those lines have no position this can offset yet.',
                    'Run again (F5) so the overlay has live coordinates.')
            start = sketch.point(
                float(entity.start_uv[0]) * meter,
                float(entity.start_uv[1]) * meter)
            end = sketch.point(
                float(entity.end_uv[0]) * meter,
                float(entity.end_uv[1]) * meter)
            handles.append(sketch.line(start, end))
            continue
        if not isinstance(entity, OverlayCircle):
            return Refusal(
                'Offset Entities needs a line, an arc, or a circle.',
                'Select those entities, then offset.')
        if entity.center_uv is None or entity.radius is None:
            return Refusal(
                'That arc or circle has no position this can offset yet.',
                'Run again (F5) so the overlay has live coordinates.')
        center = sketch.point(
            float(entity.center_uv[0]) * meter,
            float(entity.center_uv[1]) * meter)
        radius = float(entity.radius) * meter
        if entity.kind == 'arc':
            if entity.start_angle is None or entity.sweep_angle is None:
                return Refusal(
                    'That arc has no sweep this can offset yet.',
                    'Run again (F5) so the overlay has live coordinates.')
            handles.append(sketch.arc(
                center, radius,
                float(entity.start_angle) * radian,
                float(entity.sweep_angle) * radian))
            continue
        handles.append(sketch.circle(center, radius))
    return sketch, handles


def _entity_polyline(entity):
    if isinstance(entity, SketchLine):
        return (
            (float(entity.start.x), float(entity.start.y)),
            (float(entity.end.x), float(entity.end.y)),
        )
    if isinstance(entity, SketchArc):
        samples = arc_polyline(
            (float(entity.center.x), float(entity.center.y)),
            float(entity.radius),
            float(entity.start_angle),
            float(entity.sweep_angle))
        return tuple(samples)
    if isinstance(entity, SketchCircle):
        cx, cy = float(entity.center.x), float(entity.center.y)
        radius = float(entity.radius)
        return tuple(
            (cx + radius * math.cos(2.0 * math.pi * k / 32),
             cy + radius * math.sin(2.0 * math.pi * k / 32))
            for k in range(33)
        )
    return ()
