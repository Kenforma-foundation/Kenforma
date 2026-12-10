"""Replace a sketch entity and keep its downstream references. No Qt."""

from __future__ import annotations

import ast

from kenforma.sketch import Sketch
from kenforma.sketch._replace import (
    MSG_KIND,
    MSG_ORIGIN,
    MSG_SAME,
    MSG_TYPE,
    ReplaceError,
    apply_replace,
)
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_click import selection_key
from kenforma.ui.sketch_constraint import (
    OverlayCircle, OverlayLine, OverlayPoint, _sitting_function,
    is_overlay_origin,
)
from kenforma.ui.sketch_draw import can_author
from kenforma.ui.sketch_emit import (
    SourceEdit, _append_to_sketch, _parse, _part_name,
    reserved_sketch_names,
)
from kenforma.ui.context_menu import (
    TIP_SKETCH_REPLACE, TIP_SKETCH_REPLACE_EMPTY,
)
from kenforma.ui.sketch_mirror import _resolve_mirror_name
from kenforma.units import meter

MSG_EMPTY = TIP_SKETCH_REPLACE_EMPTY
_GONE = Refusal('The sketch disappeared while the replace was written.')
_KINDS = (OverlayLine, OverlayPoint, OverlayCircle)


def replace_targets(selection, aimed):
    """``(old, new)`` or a :class:`Refusal`.

    First distinct overlay entity is ``old``. The aimed entity, or
    the second selected entity, is ``new``.
    """
    seen, items = [], []
    for item in (*(selection or ()), aimed):
        if not isinstance(item, _KINDS):
            continue
        key = selection_key(item) or id(item)
        if key in seen:
            continue
        seen.append(key)
        items.append(item)
    if len(items) < 2:
        return Refusal(MSG_EMPTY)
    old, new = items[0], items[1]
    if is_overlay_origin(old):
        return Refusal(MSG_ORIGIN)
    if _overlay_kind(old) != _overlay_kind(new):
        return Refusal(MSG_KIND)
    return old, new


def commit_replace(source, placed, old, new):
    """Write ``sk.replace_entity`` into the sitting sketch. One SourceEdit."""
    if selection_key(old) == selection_key(new):
        return Refusal(MSG_SAME)
    if not can_author(placed):
        return Refusal('Sit the sketch on a plane, then replace.')
    preview = _dry_run(old, new)
    if isinstance(preview, Refusal):
        return preview
    tree = _parse(source)
    if isinstance(tree, Refusal):
        return tree
    part = _part_name(tree)
    if part is None:
        return Refusal('This file has no Part to replace in.')
    target = _sitting_function(tree, part, placed)
    if target is None:
        return Refusal('This plane has no sketch to replace in.')
    text, used = source, reserved_sketch_names(source, target)
    names = []
    for entity in (old, new):
        name, text, target, used = _resolve_mirror_name(
            text, target, entity, used)
        if isinstance(name, Refusal):
            return name
        names.append(name)
        target = _sitting_function(ast.parse(text), part, placed)
        if target is None:
            return _GONE
    call = f'sk.replace_entity({names[0]}, {names[1]})'
    text, call_line = _append_to_sketch(text, target, [call])
    return SourceEdit(
        text=text, call_line=call_line,
        summary=f'Replace {names[0]} with {names[1]}.', base=source,
    )


def _overlay_kind(entity) -> str:
    if isinstance(entity, OverlayPoint):
        return 'point'
    if isinstance(entity, OverlayLine):
        return 'line'
    if isinstance(entity, OverlayCircle):
        return 'arc' if getattr(entity, 'kind', '') == 'arc' else 'circle'
    return ''


def _dry_run(old, new):
    sketch = Sketch(name='replace_preview')
    cache = {}
    handles = []
    missing = Refusal('Those entities have no position this can replace yet.')
    for entity in (old, new):
        handle = _one(sketch, cache, entity, missing)
        if isinstance(handle, Refusal):
            return handle
        handles.append(handle)
    try:
        apply_replace(sketch, handles[0], handles[1])
    except (ReplaceError, TypeError, ValueError) as exc:
        return Refusal(str(exc))
    return handles[1]


def _pt(sketch, cache, uv):
    key = (round(float(uv[0]), 12), round(float(uv[1]), 12))
    if key not in cache:
        cache[key] = sketch.point(key[0] * meter, key[1] * meter)
    return cache[key]


def _one(sketch, cache, entity, missing):
    if isinstance(entity, OverlayPoint):
        return missing if entity.uv is None else _pt(sketch, cache, entity.uv)
    if isinstance(entity, OverlayLine):
        if entity.start_uv is None or entity.end_uv is None:
            return missing
        return sketch.line(
            _pt(sketch, cache, entity.start_uv),
            _pt(sketch, cache, entity.end_uv),
        )
    if (not isinstance(entity, OverlayCircle)
            or entity.center_uv is None or entity.radius is None):
        if isinstance(entity, OverlayCircle):
            return missing
        return Refusal(MSG_TYPE)
    center = _pt(sketch, cache, entity.center_uv)
    radius = float(entity.radius) * meter
    if getattr(entity, 'kind', '') == 'arc':
        from kenforma.units import degree
        return sketch.arc(center, radius, 0 * degree, 90 * degree)
    return sketch.circle(center, radius)
