"""Extracted AIDL sketch constraint lowering helpers (part 7)."""

from __future__ import annotations

from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl import (
    _LENGTH_UNITS,
    _is_point_pair,
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_8 import _as_name, _eval_aidl_expr


def _apply_sketch_coincident(sketch: Sketch, names: dict, args: list,
                             skipped: list[str]) -> None:
    """Two-point or point-on-curve Coincident residual, or honest refuse.

    Construction wrappers unwrap. Point–circle is
    ``on_curve`` (``|P−O|² − r²``) — the radius stays a
    Diameter residual and is not invented here. Line /
    circle Coincident is not a residual — do not invent
    AABB. Coincident on lines is not Equal. Line–circle
    Coincident is not Tangent. Circle–circle Coincident
    is not Tangent / Diameter. Unary Coincident is not
    Length. A third argument is refused (Coincident has
    no offset and is not Equal / Length).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Coincident: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_coincident_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply Coincident: need two operands'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Coincident mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse('Coincident', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Coincident has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_point_pair(a, b):
        sketch.constrain(sketch.coincident(left, right))
        return
    if isinstance(a, SketchPoint):
        sketch.constrain(sketch.on_curve(left, right))
        return
    sketch.constrain(sketch.on_curve(right, left))


def _sketch_coincident_unary_refuse(entity) -> str:
    """One-operand Coincident is not Length / Diameter and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            'sketch Coincident on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Coincident on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Coincident on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Coincident mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_at_midpoint(sketch: Sketch, names: dict, args: list,
                              skipped: list[str]) -> None:
    """Point-on-line-midpoint residual, or honest refuse.

    Construction wrappers unwrap. ``sk.midpoint(P, line)`` is
    ``P = (A+B)/2`` — two residuals that pin P when the
    endpoints are held. Point / circle AtMidpoint is not a
    residual — do not invent AABB. AtMidpoint on points is
    not Coincident. AtMidpoint on lines is not Equal.
    Line–circle AtMidpoint is not Tangent. Point–circle
    AtMidpoint is not Coincident / Diameter. Unary
    AtMidpoint is not Length. A third argument is refused
    (AtMidpoint has no offset and is not Coincident /
    Equal / Length).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply AtMidpoint: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_at_midpoint_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply AtMidpoint: need two operands'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch AtMidpoint mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse('AtMidpoint', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch AtMidpoint has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    a = _unwrap(left)
    b = _unwrap(right)
    if isinstance(a, SketchPoint) and isinstance(b, SketchLine):
        sketch.constrain(sketch.midpoint(a, b))
        return
    sketch.constrain(sketch.midpoint(b, a))


def _sketch_at_midpoint_unary_refuse(entity) -> str:
    """One-operand AtMidpoint is not Length / Coincident and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            'sketch AtMidpoint on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch AtMidpoint on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch AtMidpoint on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch AtMidpoint mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_equation(sketch: Sketch, names: dict, args: list,
                    skipped: list[str]) -> None:
    """Equation(Distance == span) residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``Equation(Distance(A, B) == span)`` (deGravity/aidl
    GeneralConstraint) is ``sk.distance`` when both
    operands are points and span is a length Quantity.
    Bare / entity-equality / valueless / Length / Angle /
    Equal / EqualLength / EqualRadius / EqualAngle /
    EqualPointLineDistance / LengthRatio Equation is not
    a residual — do not invent Length, Equal, EqualLength,
    EqualRadius, EqualAngle, EqualPointLineDistance,
    LengthRatio, Coincident, Angle, Diameter, or Radius.
    ``Distance == Distance`` is not EqualPointLineDistance.
    A second argument is refused (Equation has no extra
    residual and is not Length / Equal). AIDL emit stays
    ``Equation(Distance)``.
    """
    if not args:
        skipped.append(
            'sketch Equation mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) >= 2:
        skipped.append(
            'sketch Equation has no extra residual '
            '(second argument is not invented; no AABB invent)'
        )
        return
    try:
        parsed = _eval_aidl_expr(args[0])
    except ValueError:
        skipped.append(
            'sketch Equation mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if _apply_equation_distance(sketch, names, parsed, skipped):
        return
    skipped.append(_equation_leftover_refuse(parsed, names))


def _apply_equation_distance(
    sketch: Sketch, names: dict, parsed, skipped: list[str],
) -> bool:
    """Consume ``Equation(Distance(A, B) == span)``, or refuse mixed Distance.

    Returns True when the parsed form was Distance-equality (consumed
    or refused). Other leftovers return False so the caller can
    classify them.
    """
    if not (
        isinstance(parsed, tuple)
        and len(parsed) == 3
        and parsed[0] == 'eq'
        and isinstance(parsed[1], tuple)
        and parsed[1]
        and parsed[1][0] == 'Distance'
        and len(parsed[1]) == 3
    ):
        return False
    _kind, a, b = parsed[1]
    span = parsed[2]
    if isinstance(span, tuple) and span and span[0] == 'Distance':
        skipped.append(
            'sketch Equation wrapping Distance == Distance '
            'is not a residual (no AABB invent)'
        )
        return True
    try:
        left = names[a]
        right = names[b]
    except (KeyError, TypeError):
        skipped.append(
            'sketch Distance mixed is not a residual '
            '(no AABB invent)'
        )
        return True
    reason = _sketch_kind_refuse('Distance', left, right)
    if reason is not None:
        skipped.append(reason)
        return True
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Distance: '
            'value must be a length Quantity '
            '(e.g. 5.0 * inch); no AABB invent'
        )
        return True
    sketch.constrain(sketch.distance(left, right) == span)
    return True


def _equation_leftover_refuse(parsed, names: dict) -> str:
    """Leftover Equation form — not Length / Equal* / LengthRatio / Coincident."""
    if isinstance(parsed, tuple) and parsed and parsed[0] == 'eq':
        left = parsed[1]
        if isinstance(left, tuple) and left:
            wrapped = left[0]
            return (
                f'sketch Equation wrapping {wrapped} is not a residual '
                '(no AABB invent)'
            )
        return _equation_entity_eq_refuse(left, parsed[2], names)
    if isinstance(parsed, tuple) and parsed:
        wrapped = parsed[0]
        if wrapped == 'Distance':
            return (
                'sketch Equation wrapping Distance without a span '
                'is not a residual (no AABB invent)'
            )
        return (
            f'sketch Equation wrapping {wrapped} is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Equation mixed is not a residual '
        '(no AABB invent)'
    )


def _equation_entity_eq_refuse(left, right, names: dict) -> str:
    """``Equation(A == B)`` is not Coincident / Equal / Length."""
    entities = []
    for name in (left, right):
        if not isinstance(name, str):
            return (
                'sketch Equation mixed is not a residual '
                '(no AABB invent)'
            )
        try:
            entities.append(_unwrap(names[name]))
        except (KeyError, TypeError):
            return (
                'sketch Equation mixed is not a residual '
                '(no AABB invent)'
            )
    if all(isinstance(entity, SketchPoint) for entity in entities):
        return (
            'sketch Equation on points is not a residual '
            '(no AABB invent)'
        )
    if all(isinstance(entity, SketchLine) for entity in entities):
        return (
            'sketch Equation on lines is not a residual '
            '(no AABB invent)'
        )
    if all(
        isinstance(entity, (SketchCircle, SketchArc)) for entity in entities
    ):
        return (
            'sketch Equation on circles is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Equation mixed is not a residual '
        '(no AABB invent)'
    )
