"""Extracted helper module `_aidl_core_16` (Wave 6A monolith burn-down)."""

from __future__ import annotations

import math
from typing import Optional

from kenforma.solver import aidl as _aidl


def _add_point(sketch: _aidl.Sketch, entity: dict) -> _aidl.SketchPoint:
    name = entity.get('name') or ''
    args = list(entity.get('args') or [])
    if args:
        first = _aidl._eval_aidl_expr(args[0])
        if isinstance(first, str) and not name:
            name = first
            args = args[1:]
        elif isinstance(first, str) and name:
            # Unnamed emit: Point("name", x, y)
            args = args[1:]
    if len(args) == 1:
        xy = _aidl._eval_aidl_expr(args[0])
        if not (isinstance(xy, tuple) and len(xy) == 2):
            raise ValueError(f'solve_aidl: Point {name!r} needs (x, y)')
        x, y = xy
    elif len(args) >= 2:
        x = _aidl._eval_aidl_expr(args[0])
        y = _aidl._eval_aidl_expr(args[1])
    else:
        raise ValueError(f'solve_aidl: Point {name!r} has no coordinates')
    if not name:
        raise ValueError('solve_aidl: Point needs a name')
    return sketch.point(x, y, name=name)


def _line_names(args: list, name: str) -> tuple[str, str]:
    values = [_aidl._eval_aidl_expr(arg) for arg in args]
    if values and isinstance(values[0], str) and values[0] == name:
        values = values[1:]
    if len(values) < 2 or not all(isinstance(v, str) for v in values[:2]):
        raise ValueError(f'solve_aidl: Line {name!r} needs two point names')
    return values[0], values[1]


def _circle_args(args: list, name: str):
    values = [_aidl._eval_aidl_expr(arg) for arg in args]
    if values and isinstance(values[0], str) and values[0] == name:
        values = values[1:]
    if len(values) < 2 or not isinstance(values[0], str):
        raise ValueError(f'solve_aidl: Circle {name!r} needs centre and radius')
    return values[0], values[1]


def _try_add_arc(sketch: _aidl.Sketch, names: dict, entity: dict,
                 skipped: list[str]):
    """Reconstruct ``sk.arc`` from authored ``Arc(center, start, end)``.

    Jones et al.; deGravity/aidl. Consume when the three
    operands are points and ``|start−center|`` matches
    ``|end−center|``. Sweep is CCW start→end. Line / circle
    / unary / two-arg / valued / extra-arg Arc refuse —
    Arc is not Circle / Diameter / Radius / Length /
    OnCurve / Hole Diameter (no AABB invent). A mismatched
    start / end radius does not invent a Circle. Coincident
    start / end does not invent a full Circle. Kenforma
    ``SketchArc`` emit stays skipped — named start / end
    points are not invented.
    """
    name = entity.get('name') or ''
    try:
        values = [_aidl._eval_aidl_expr(arg) for arg in entity.get('args') or []]
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Arc: {exc}')
        return None
    if values and isinstance(values[0], str) and values[0] == name:
        values = values[1:]
    elif values and isinstance(values[0], str) and not name:
        name = values[0]
        values = values[1:]
    if len(values) < 3:
        skipped.append(_aidl._arc_arity_refuse(values, names))
        return None
    if len(values) > 3:
        skipped.append(
            'sketch Arc has no offset '
            '(fourth argument is not invented; no AABB invent)'
        )
        return None
    if any(getattr(value, 'units', None) is not None for value in values):
        skipped.append(
            'sketch Arc valued is not a residual '
            '(no AABB invent)'
        )
        return None
    if not all(isinstance(value, str) for value in values):
        skipped.append(
            'sketch Arc mixed is not a residual '
            '(no AABB invent)'
        )
        return None
    try:
        center = names[values[0]]
        start = names[values[1]]
        end = names[values[2]]
    except KeyError:
        skipped.append(
            'sketch Arc mixed is not a residual '
            '(no AABB invent)'
        )
        return None
    reason = _aidl._arc_kind_refuse(center, start, end)
    if reason is not None:
        skipped.append(reason)
        return None
    center = _aidl._unwrap(center)
    start = _aidl._unwrap(start)
    end = _aidl._unwrap(end)
    dxs = start.x - center.x
    dys = start.y - center.y
    dxe = end.x - center.x
    dye = end.y - center.y
    r_start = math.hypot(dxs, dys)
    r_end = math.hypot(dxe, dye)
    if r_start <= _aidl._SIZE_EPS_SI:
        skipped.append(
            'sketch Arc zero radius is not a residual '
            '(no AABB invent)'
        )
        return None
    if abs(r_start - r_end) > max(_aidl._SIZE_EPS_SI, 1e-9 * max(r_start, r_end)):
        skipped.append(
            'sketch Arc mismatched start/end radius is not a residual '
            '(no AABB invent)'
        )
        return None
    start_ang = math.atan2(dys, dxs)
    end_ang = math.atan2(dye, dxe)
    sweep = end_ang - start_ang
    if sweep <= _aidl._SIZE_EPS_SI:
        sweep += 2.0 * math.pi
    if (
        abs(sweep) <= _aidl._SIZE_EPS_SI
        or abs(sweep - 2.0 * math.pi) <= 1e-9
    ):
        skipped.append(
            'sketch Arc coincident start/end is not a residual '
            '(no AABB invent)'
        )
        return None
    if not name:
        skipped.append(
            'solve_aidl could not apply Arc: need a name'
        )
        return None
    return sketch.arc(
        center,
        _aidl.Q_(r_start, _aidl.meter),
        _aidl.Q_(start_ang, _aidl.radian),
        _aidl.Q_(sweep, _aidl.radian),
        name=name,
    )


def _arc_arity_refuse(values: list, names: dict) -> str:
    """Unary / two-arg Arc is not Circle / Diameter / Radius / Length."""
    if not values:
        return (
            'solve_aidl could not apply Arc: need center, start, and end'
        )
    first = names.get(values[0]) if isinstance(values[0], str) else None
    entity = _aidl._unwrap(first) if first is not None else None
    if isinstance(entity, _aidl.SketchLine):
        return (
            'sketch Arc on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(entity, _aidl.SketchCircle):
        return (
            'sketch Arc on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(entity, _aidl.SketchPoint) and len(values) == 1:
        return (
            'sketch Arc unary is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Arc two-arg is not a residual '
        '(no AABB invent)'
    )


def _arc_kind_refuse(center, start, end) -> Optional[str]:
    """Arc consume only when center / start / end are points."""
    a = _aidl._unwrap(center)
    b = _aidl._unwrap(start)
    c = _aidl._unwrap(end)
    if (
        isinstance(a, _aidl.SketchPoint)
        and isinstance(b, _aidl.SketchPoint)
        and isinstance(c, _aidl.SketchPoint)
    ):
        return None
    if (
        isinstance(a, _aidl.SketchLine)
        or isinstance(b, _aidl.SketchLine)
        or isinstance(c, _aidl.SketchLine)
    ):
        return (
            'sketch Arc on a line is not a residual '
            '(no AABB invent)'
        )
    if (
        isinstance(a, _aidl.SketchCircle)
        or isinstance(b, _aidl.SketchCircle)
        or isinstance(c, _aidl.SketchCircle)
    ):
        return (
            'sketch Arc on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Arc mixed is not a residual '
        '(no AABB invent)'
    )
