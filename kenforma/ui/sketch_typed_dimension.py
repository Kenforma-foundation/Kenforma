"""
Optional driving dimension after a typed Line / Centerline / shape length.

No Qt. Toggle OFF writes nothing extra. Toggle ON appends one
``sk.constrain`` through Smart Dimension's ``_emit_new`` path, bound
only to the handle the stroke's emit returned — never by name, length
or coordinate matching across the sketch.
"""

from __future__ import annotations

import re

from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_constraint import OverlayCircle, OverlayLine
from kenforma.ui.sketch_dimension_infer import DimensionIntent
from kenforma.ui.sketch_smart_dimension import SmartDimensionSession

CREATE_DIMENSION_LABEL = 'Create dimension'
CREATE_DIMENSION_TIP = (
    'When on, a typed length also writes a driving length constraint.')
CREATE_DIMENSION_STATUS_ON = 'Create dimension on'
CREATE_DIMENSION_STATUS_OFF = 'Create dimension off'
CREATE_DIMENSION_NO_TARGET = 'Create dimension: not created (no target).'
CREATE_DIMENSION_PARSE_ERROR = 'Create dimension: not created (invalid number).'
CREATE_DIMENSION_OVERDEFINE = (
    'Create dimension: not created (over-defines the sketch).')

_LENGTH_KINDS = frozenset({
    'line', 'centerline', 'midpoint_line', 'center_rectangle',
    'three_point_corner_rectangle', 'three_point_center_rectangle',
    'parallelogram', 'rectangle',
})
_RADIUS_KINDS = frozenset({'regular_polygon', 'slot'})
_LEADING_ZERO = re.compile(r'^0\d+$')


def apply_typed_length_constraint(
        source: str, placed, stroke, value_text: str, created=()):
    """Append a driving dimension for the handle ``created`` names.

    ``source`` already has the geometry. ``created`` is
    ``SourceEdit.created`` from the stroke that just wrote it.
    ``value_text`` is the file-unit buffer (no unit suffix). Returns a
    ``SourceEdit``, a ``Refusal``, or ``None`` when there is no handle.
    """
    if _LEADING_ZERO.match((value_text or '').strip()):
        return Refusal(
            CREATE_DIMENSION_PARSE_ERROR,
            'Type a number without a leading zero.')
    handle = _handle(created)
    if not handle:
        return None
    factory = _factory(stroke)
    if not factory:
        return None
    if _has_driving(source, factory, handle):
        return Refusal(
            CREATE_DIMENSION_OVERDEFINE,
            'The new geometry is already dimensioned.')
    session = SmartDimensionSession(source, placed)
    session.intent = DimensionIntent(
        kind=factory,
        variant='aligned' if factory == 'length' else 'radius',
        factory=factory,
        args=(handle,),
        picks=(_pick(factory, handle),),
    )
    session.set_value(value_text, solve=False)
    if session.parsed.reason or not session.parsed.written:
        if _LEADING_ZERO.match((value_text or '').strip()):
            return Refusal(
                CREATE_DIMENSION_PARSE_ERROR,
                'Type a number without a leading zero.')
        return Refusal(
            session.parsed.reason or CREATE_DIMENSION_NO_TARGET,
            'Type a length greater than 0, then Enter.')
    return session._emit_new()


def _handle(created) -> str:
    if not created:
        return ''
    item = created[0]
    if isinstance(item, str):
        return item.strip()
    return ''


def _factory(stroke) -> str:
    kind = getattr(stroke, 'kind', '')
    if kind in _LENGTH_KINDS:
        return 'length'
    if kind in _RADIUS_KINDS:
        return 'radius'
    return ''


def _pick(factory: str, handle: str):
    if factory == 'radius':
        return OverlayCircle(name=handle, center_name='')
    return OverlayLine(name=handle, start_name='', end_name='')


def _has_driving(source: str, factory: str, handle: str) -> bool:
    needle = f'sk.{factory}({handle})'
    for line in source.splitlines():
        if needle in line and 'sk.constrain(' in line and 'reference=True' not in line:
            return True
    return False


__all__ = [
    'CREATE_DIMENSION_LABEL',
    'CREATE_DIMENSION_NO_TARGET',
    'CREATE_DIMENSION_OVERDEFINE',
    'CREATE_DIMENSION_PARSE_ERROR',
    'CREATE_DIMENSION_STATUS_OFF',
    'CREATE_DIMENSION_STATUS_ON',
    'CREATE_DIMENSION_TIP',
    'apply_typed_length_constraint',
]
