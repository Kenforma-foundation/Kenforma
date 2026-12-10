"""Insert reference axis / point / CSys / datum plane into a part file.

No Qt. Each row writes one existing kernel call — ``reference_axis``,
``reference_point``, ``coordinate_system``, ``plane_through_points``,
or ``plane_normal_to_curve`` — the same way datum plane writes
``plane_through_axis``. The viewport is an editor for the file.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Optional

from kenforma.ui.dimension_drag import format_magnitude
from kenforma.ui.hole_emit import _last_part_line
from kenforma.ui.picking import Refusal
from kenforma.ui.sketch_emit import (
    SourceEdit,
    _ensure_length_unit,
    _parse,
    _part_name,
)


KIND_AXIS = 'axis'
KIND_POINT = 'point'
KIND_CSYS = 'coordinate_system'
KIND_PLANE_POINTS = 'plane_through_points'
KIND_PLANE_CURVE = 'plane_normal_to_curve'

KINDS = (
    KIND_AXIS, KIND_POINT, KIND_CSYS, KIND_PLANE_POINTS, KIND_PLANE_CURVE,
)

KIND_TITLES = {
    KIND_AXIS: 'Axis…',
    KIND_POINT: 'Point…',
    KIND_CSYS: 'Coordinate System…',
    KIND_PLANE_POINTS: 'Plane Through 3 Points…',
    KIND_PLANE_CURVE: 'Plane Normal to Curve…',
}

NAME_PREFIX = {
    KIND_AXIS: 'Axis',
    KIND_POINT: 'Point',
    KIND_CSYS: 'CSys',
    KIND_PLANE_POINTS: 'Plane',
    KIND_PLANE_CURVE: 'Plane',
}

#: Status-bar / menu tooltip when the buffer is not a part.
PART_REFUSAL = (
    'Reference geometry belongs on a part. Open the part, then place one.'
)

#: Dialog OK stays off until this is empty. ``n`` is the slot shortfall.
PICK_MORE = 'Pick {n} more'

_PRINCIPAL_PLANES = frozenset({'XY_plane', 'XZ_plane', 'YZ_plane'})
_PRINCIPAL_AXES = frozenset({'X', 'Y', 'Z'})
_DEFAULT_AT = 0.5

_NAME_RES = {
    'Axis': re.compile(r'^Axis_([1-9]\d*)$'),
    'Point': re.compile(r'^Point_([1-9]\d*)$'),
    'CSys': re.compile(r'^CSys_([1-9]\d*)$'),
    'Plane': re.compile(r'^Plane_([1-9]\d*)$'),
}


@dataclass(frozen=True)
class ReferenceGeometryPlacement:
    """What the dialog kept — one kernel construction plus a name."""

    kind: str
    picks: dict = field(default_factory=dict)
    name: str = ''


def pick_more_message(n: int) -> str:
    """Pinned shortfall sentence. Empty when the form is full."""
    if n <= 0:
        return ''
    return PICK_MORE.format(n=n)


def slots_missing(kind: str, picks: Optional[dict] = None) -> int:
    """How many slots the chosen form still needs."""
    picks = picks or {}
    have, need = _filled_and_needed(kind, picks)
    return max(0, need - have)


def next_reference_name(kind: str, source: str = '', taken=()) -> str:
    """Smallest ``Axis_N`` / ``Point_N`` / ``CSys_N`` / ``Plane_N`` free."""
    prefix = NAME_PREFIX[kind]
    pattern = _NAME_RES[prefix]
    held: set[int] = set()
    tree = _parse(source or '')
    if not isinstance(tree, Refusal):
        for node in ast.walk(tree):
            if isinstance(node, ast.keyword) and node.arg == 'name':
                _take(held, pattern, _constant_str(node.value))
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store):
                _take(held, pattern, node.id)
    for item in taken or ():
        _take(held, pattern, str(item or ''))
    number = 1
    while number in held:
        number += 1
    return f'{prefix}_{number}'


def reference_source_line(kind: str, picks, name: str, units: str,
                          part: str = 'part') -> str:
    """One kernel call. ``units`` is the file's length unit (``mm``)."""
    picks = dict(picks or {})
    form = _form_of(kind, picks)
    if kind == KIND_AXIS:
        return _axis_line(part, form, picks, name, units)
    if kind == KIND_POINT:
        return _point_line(part, form, picks, name, units)
    if kind == KIND_CSYS:
        return _csys_line(part, picks, name, units)
    if kind == KIND_PLANE_POINTS:
        return _plane_points_line(part, picks, name, units)
    if kind == KIND_PLANE_CURVE:
        return _plane_curve_line(part, picks, name)
    raise ValueError(f'unknown reference geometry kind {kind!r}')


def insert_reference_geometry_line(
    source: str, kind: str, picks, *, name: str | None = None,
) -> 'SourceEdit | Refusal':
    """Insert the call after the last ``part.*`` use, or say why not."""
    if kind not in KINDS:
        return Refusal(f'unknown reference geometry kind {kind!r}.')
    picks = dict(picks or {})
    missing = slots_missing(kind, picks)
    if missing:
        return Refusal(pick_more_message(missing))

    tree = _parse(source or '')
    if isinstance(tree, Refusal):
        return tree

    part = _part_name(tree)
    if part is None:
        return Refusal(PART_REFUSAL)

    unit, source, tree = _ensure_length_unit(source, tree)
    after = _last_part_line(tree, part)
    if after <= 0:
        return Refusal(
            f'{part} = Part(...) was not found as a top-level assignment.',
            'Give the Part its own variable, then place the reference.')

    chosen = name or next_reference_name(kind, source)
    block = reference_source_line(kind, picks, chosen, unit, part=part)
    lines = source.split('\n')
    new = [block]
    if after > 0 and after <= len(lines) and lines[after - 1].strip():
        new = [''] + new
    out = lines[:after] + new + lines[after:]
    call_line = after + 1 + (1 if new and new[0] == '' else 0)
    text = '\n'.join(out)
    if source.endswith('\n') and not text.endswith('\n'):
        text += '\n'
    title = KIND_TITLES[kind].rstrip('…')
    return SourceEdit(
        text=text,
        call_line=call_line,
        summary=f'Placed {title.lower()} {chosen}',
    )


def picks_from_selection(kind: str, *, faces=(), edges=(), points=(),
                         curves=()) -> dict:
    """Fill the default form of ``kind`` from the current named picks."""
    faces = [item for item in (faces or ()) if item]
    edges = [item for item in (edges or ()) if item]
    points = [item for item in (points or ()) if item]
    curves = [item for item in (curves or ()) if item]
    if kind == KIND_AXIS:
        return _axis_from_selection(faces, edges, points)
    if kind == KIND_POINT:
        return _point_from_selection(faces, edges, points, curves)
    if kind == KIND_CSYS:
        origin = points[0] if points else None
        picks = {'form': 'origin', 'z_axis': 'Z'}
        if origin is not None:
            picks['origin'] = origin
        return picks
    if kind == KIND_PLANE_POINTS:
        triple = list(points[:3])
        picks = {'form': 'points'}
        if len(triple) >= 1:
            picks['p1'] = triple[0]
        if len(triple) >= 2:
            picks['p2'] = triple[1]
        if len(triple) >= 3:
            picks['p3'] = triple[2]
        return picks
    if kind == KIND_PLANE_CURVE:
        picks = {'form': 'curve', 'at': _DEFAULT_AT}
        if curves:
            picks['curve'] = curves[0]
        return picks
    return {}


def _axis_from_selection(faces, edges, points) -> dict:
    if len(points) >= 2:
        return {'form': 'points', 'points': list(points[:2])}
    if len(edges) >= 1:
        return {'form': 'edge', 'edge': edges[0]}
    if len(faces) >= 2:
        return {'form': 'planes', 'planes': list(faces[:2])}
    if points and faces:
        return {'form': 'point_normal', 'point': points[0], 'face': faces[0]}
    if len(faces) >= 1:
        return {'form': 'face', 'face': faces[0]}
    picks = {'form': 'points'}
    if points:
        picks['points'] = list(points[:1])
    return picks


def _point_from_selection(faces, edges, points, curves) -> dict:
    if curves:
        return {'form': 'arc', 'arc': curves[0]}
    if len(faces) >= 1:
        return {'form': 'face', 'face': faces[0]}
    if len(edges) >= 1:
        return {'form': 'offset', 'edge': edges[0], 'distance': 0.0}
    if len(points) >= 1 and faces:
        return {'form': 'projection', 'source': points[0], 'onto': faces[0]}
    return {'form': 'face'}


def _form_of(kind: str, picks: dict) -> str:
    form = str((picks or {}).get('form') or '')
    if form:
        return form
    if kind == KIND_AXIS:
        if picks.get('points') is not None:
            return 'points'
        if picks.get('edge') is not None:
            return 'edge'
        if picks.get('planes') is not None:
            return 'planes'
        if picks.get('point') is not None:
            return 'point_normal'
        if picks.get('face') is not None:
            return 'face'
        return 'points'
    if kind == KIND_POINT:
        for key in ('arc', 'face', 'intersection', 'projection', 'offset'):
            if picks.get(key) is not None:
                return key
        if picks.get('edge') is not None:
            return 'offset'
        return 'face'
    if kind == KIND_CSYS:
        return 'origin'
    if kind == KIND_PLANE_POINTS:
        return 'points'
    return 'curve'


def _filled_and_needed(kind: str, picks: dict) -> tuple[int, int]:
    form = _form_of(kind, picks)
    if kind == KIND_AXIS:
        return _axis_filled(form, picks)
    if kind == KIND_POINT:
        return _point_filled(form, picks)
    if kind == KIND_CSYS:
        origin = 1 if _present(picks.get('origin')) else 0
        axes = sum(
            1 for key in ('x_axis', 'y_axis', 'z_axis')
            if _present(picks.get(key))
        )
        # Origin is required; at least one axis completes the frame.
        have = origin + (1 if axes else 0)
        return have, 2
    if kind == KIND_PLANE_POINTS:
        have = sum(
            1 for key in ('p1', 'p2', 'p3') if _present(picks.get(key))
        )
        extra = picks.get('points') or ()
        if have == 0 and extra:
            have = sum(1 for item in extra if _present(item))
        return have, 3
    # ``at`` defaults to 0.5 when omitted; only the curve is required.
    return (1 if _present(picks.get('curve')) else 0), 1


def _axis_filled(form: str, picks: dict) -> tuple[int, int]:
    if form == 'edge':
        return (1 if _present(picks.get('edge')) else 0), 1
    if form == 'planes':
        items = list(picks.get('planes') or ())
        return sum(1 for item in items if _present(item)), 2
    if form == 'face':
        return (1 if _present(picks.get('face')) else 0), 1
    if form == 'point_normal':
        have = (1 if _present(picks.get('point')) else 0) + (
            1 if _present(picks.get('face')) else 0)
        return have, 2
    items = list(picks.get('points') or ())
    have = sum(1 for item in items if _present(item))
    if have == 0:
        have = (1 if _present(picks.get('p1')) else 0) + (
            1 if _present(picks.get('p2')) else 0)
    return have, 2


def _point_filled(form: str, picks: dict) -> tuple[int, int]:
    if form == 'arc':
        return (1 if _present(picks.get('arc')) else 0), 1
    if form == 'face':
        return (1 if _present(picks.get('face')) else 0), 1
    if form == 'intersection':
        items = list(picks.get('intersection') or ())
        return sum(1 for item in items if _present(item)), 2
    if form == 'projection':
        items = list(picks.get('projection') or ())
        if items:
            return sum(1 for item in items if _present(item)), 2
        have = (1 if _present(picks.get('source')) else 0) + (
            1 if _present(picks.get('onto')) else 0)
        return have, 2
    # offset
    have = 1 if _present(picks.get('edge')) else 0
    items = list(picks.get('offset') or ())
    if items:
        have = sum(1 for item in items[:1] if _present(item))
    # distance may be 0
    dist = picks.get('distance', None)
    if dist is None and len(items) >= 2:
        dist = items[1]
    if dist is not None:
        have += 1
        return have, 2
    return have, 1


def _present(value) -> bool:
    if value is None:
        return False
    if isinstance(value, str):
        return bool(value.strip())
    if isinstance(value, (list, tuple)):
        return all(_present(item) for item in value) if value else False
    return True


def _axis_line(part, form, picks, name, unit) -> str:
    if form == 'edge':
        return (
            f'{part}.reference_axis(edge={picks["edge"]!r}, name={name!r})'
        )
    if form == 'planes':
        planes = ', '.join(
            _plane_expr(part, item) for item in picks['planes'][:2]
        )
        return (
            f'{part}.reference_axis(planes=({planes}), name={name!r})'
        )
    if form == 'face':
        return (
            f'{part}.reference_axis(face={picks["face"]!r}, name={name!r})'
        )
    if form == 'point_normal':
        return (
            f'{part}.reference_axis('
            f'point={_point_expr(picks["point"], unit)}, '
            f'face={picks["face"]!r}, name={name!r})'
        )
    pts = list(picks.get('points') or ())
    if len(pts) < 2:
        pts = [picks.get('p1'), picks.get('p2')]
    return (
        f'{part}.reference_axis(points=('
        f'{_point_expr(pts[0], unit)}, {_point_expr(pts[1], unit)}), '
        f'name={name!r})'
    )


def _point_line(part, form, picks, name, unit) -> str:
    if form == 'arc':
        return (
            f'{part}.reference_point('
            f'arc={_curve_expr(part, picks["arc"])}, name={name!r})'
        )
    if form == 'intersection':
        items = list(picks.get('intersection') or ())
        return (
            f'{part}.reference_point(intersection=('
            f'{_axis_or_plane(part, items[0])}, '
            f'{_axis_or_plane(part, items[1])}), name={name!r})'
        )
    if form == 'projection':
        items = list(picks.get('projection') or ())
        source = items[0] if items else picks.get('source')
        onto = items[1] if len(items) > 1 else picks.get('onto')
        return (
            f'{part}.reference_point(projection=('
            f'{_point_expr(source, unit)}, '
            f'{_axis_or_plane(part, onto)}), name={name!r})'
        )
    if form == 'offset':
        items = list(picks.get('offset') or ())
        edge = items[0] if items else picks.get('edge')
        dist = items[1] if len(items) > 1 else picks.get('distance', 0.0)
        return (
            f'{part}.reference_point(offset=({edge!r}, '
            f'{_length_expr(dist, unit)}), name={name!r})'
        )
    return (
        f'{part}.reference_point(face={picks["face"]!r}, name={name!r})'
    )


def _csys_line(part, picks, name, unit) -> str:
    args = [_point_expr(picks['origin'], unit)]
    for key in ('x_axis', 'y_axis', 'z_axis'):
        value = picks.get(key)
        if not _present(value):
            continue
        args.append(f'{key}={_axis_or_plane(part, value)}')
    args.append(f'name={name!r}')
    return f'{part}.coordinate_system({", ".join(args)})'


def _plane_points_line(part, picks, name, unit) -> str:
    pts = list(picks.get('points') or ())
    if len(pts) < 3:
        pts = [picks.get('p1'), picks.get('p2'), picks.get('p3')]
    return (
        f'{part}.plane_through_points('
        f'{_point_expr(pts[0], unit)}, {_point_expr(pts[1], unit)}, '
        f'{_point_expr(pts[2], unit)}, name={name!r})'
    )


def _plane_curve_line(part, picks, name) -> str:
    at = picks.get('at', _DEFAULT_AT)
    if at is None or at == '':
        at = _DEFAULT_AT
    if isinstance(at, str) and not at.strip().replace('.', '', 1).isdigit():
        at_expr = at
    else:
        at_expr = format_magnitude(float(at))
    return (
        f'{part}.plane_normal_to_curve('
        f'{_curve_expr(part, picks["curve"])}, {at_expr}, name={name!r})'
    )


def _point_expr(point, unit: str) -> str:
    if isinstance(point, str):
        text = point.strip()
        if not text:
            raise ValueError('point slot is empty')
        if text.startswith('(') or '*' in text or '.' in text[:8]:
            return text
        return repr(text)
    if isinstance(point, (list, tuple)) and len(point) == 3:
        comps = ', '.join(_length_expr(c, unit) for c in point)
        return f'({comps})'
    raise TypeError(
        f'point needs three length values, got {type(point).__name__}')


def _length_expr(value, unit: str) -> str:
    if isinstance(value, str):
        return value
    return f'{format_magnitude(float(value))} * {unit}'


def _plane_expr(part: str, value) -> str:
    text = str(value).strip()
    if text in _PRINCIPAL_PLANES:
        return f'{part}.{text}'
    if text.startswith(f'{part}.'):
        return text
    return repr(text)


def _axis_or_plane(part: str, value) -> str:
    text = str(value).strip()
    if text in _PRINCIPAL_AXES:
        return f'{part}.axis.{text}'
    if text in _PRINCIPAL_PLANES or text.startswith(f'{part}.'):
        return _plane_expr(part, text)
    if text.startswith('(') or '*' in text:
        return text
    return repr(text)


def _curve_expr(part: str, value) -> str:
    if isinstance(value, dict):
        sketch = value.get('sketch') or ''
        entity = value.get('entity') or ''
        collection = value.get('collection') or '_lines'
        return (
            f'{part}.get_feature({sketch!r}).params[\'sketch\']'
            f'.{collection}[{entity!r}]'
        )
    text = str(value).strip()
    if not text:
        raise ValueError('curve slot is empty')
    if text.startswith(part) or '.' in text or '[' in text:
        return text
    return repr(text)


def _constant_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return ''


def _take(taken: set[int], pattern, text: str) -> None:
    match = pattern.match(text or '')
    if match:
        taken.add(int(match.group(1)))
