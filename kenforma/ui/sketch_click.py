"""
kenforma.ui.sketch_click
========================
What a click on a sketch entity does to the selection. No Qt.

Left-click replaces. Ctrl+click toggles. Shift+click adds. A miss
clears, unless Ctrl or Shift is down. Right-click keeps the
selection when the aimed entity is already in it; otherwise the
selection becomes just that entity.
"""

from __future__ import annotations

from dataclasses import dataclass, replace

from kenforma.ui.dimension_drag import dimension_at
from kenforma.ui.sketch_dimension import DIMENSIONED_KINDS, dimension_boxes
from kenforma.ui.sketch_dimension_resolve import dimension_entries


@dataclass(frozen=True)
class OverlayDimension:
    """A dimensional constraint the canvas can select."""

    index: int
    lineno: int = 0
    label: str = ''
    key: str = ''
    name: str = ''

    @property
    def write_name(self) -> str:
        return ''


def selection_key(item):
    """Kind-qualified identity so a point and a line both named L0 differ."""
    key = getattr(item, 'key', None)
    if not key:
        return None
    return (type(item).__name__, key)


def clicked_selection(selected, clicked) -> tuple:
    """Keep ``selected`` when ``clicked`` is in it. Otherwise replace."""
    key = selection_key(clicked)
    if key and any(selection_key(item) == key for item in selected):
        return tuple(selected)
    return (clicked,)


def left_click_selection(selected, clicked, *, ctrl: bool = False,
                         shift: bool = False) -> tuple:
    """Plain click replaces. Ctrl toggles. Shift adds. A miss clears."""
    current = tuple(selected or ())
    if clicked is None:
        return current if ctrl or shift else ()
    key = selection_key(clicked)
    keys = [selection_key(item) for item in current]
    if ctrl:
        if key and key in keys:
            return tuple(
                item for item in current if selection_key(item) != key)
        return current + (clicked,)
    if shift:
        if key and key in keys:
            return current
        return current + (clicked,)
    return (clicked,)


def construction_alias(entity, entities):
    """The construction wrapper for ``entity``, or ``entity`` itself.

    ``overlay_entities`` keeps the underlying line and appends a
    construction alias that shares its lineno. A click on that
    stroke should select the centerline. Match the wrapped geometry,
    not lineno alone: two ``;``-joined statements share a lineno.
    """
    from kenforma.ui.sketch_entity_feedback import entity_is_construction

    if entity is None or entity_is_construction(entity):
        return entity
    kind = type(entity)
    for item in entities or ():
        if not isinstance(item, kind) or not entity_is_construction(item):
            continue
        try:
            if replace(item, name=entity.name, construction_name='') == entity:
                return item
        except (TypeError, ValueError):
            continue
    return entity


def mirror_ready(selected, aimed=None) -> bool:
    """True when Mirror Entities has one centerline plus other entities."""
    from kenforma.ui.sketch_constraint import (
        OverlayCircle, OverlayLine, OverlayPoint,
    )
    from kenforma.ui.sketch_entity_feedback import entity_is_construction

    seen = []
    keys = set()
    for item in (*(selected or ()), aimed):
        if not isinstance(item, (OverlayLine, OverlayPoint, OverlayCircle)):
            continue
        key = selection_key(item) or id(item)
        if key in keys:
            continue
        keys.add(key)
        seen.append(item)
    axes = [
        item for item in seen
        if isinstance(item, OverlayLine) and entity_is_construction(item)
    ]
    return len(axes) == 1 and any(item is not axes[0] for item in seen)


def dimension_under(sketch, source: str, placed, uv):
    """The dimension at sketch UV metres, or None.

    ``uv`` is the overlay's metre pair. Dimension boxes are millimetres,
    the same space ``dimension_at`` already uses.
    """
    if sketch is None or uv is None or placed is None:
        return None
    try:
        point = (float(uv[0]) * 1000.0, float(uv[1]) * 1000.0)
    except (TypeError, ValueError, IndexError):
        return None
    box = dimension_at(dimension_boxes(sketch), point[0], point[1])
    if box is None:
        return None
    lineno = _lineno(source, placed, sketch, int(box.index))
    label = str(getattr(box, 'label', '') or 'dimension')
    index = int(box.index)
    return OverlayDimension(
        index=index,
        lineno=lineno,
        label=label,
        key=f'dim@{index}',
        name='',
    )


def _lineno(source: str, placed, sketch, constraint_index: int) -> int:
    """Source line of the Nth dimensional constraint, or 0."""
    ordinal = 0
    for index, expr in enumerate(getattr(sketch, 'constraints', ()) or ()):
        kind = getattr(expr, 'kind', '')
        if kind not in DIMENSIONED_KINDS or getattr(expr, 'value', None) is None:
            continue
        if index == constraint_index:
            entries = dimension_entries(source or '', placed)
            if ordinal < len(entries):
                stmt = entries[ordinal].stmt
                return int(getattr(stmt, 'lineno', 0) or 0)
            return 0
        ordinal += 1
    return 0
