"""Extracted AIDL sketch constraint lowering helpers (part 3)."""

from __future__ import annotations

from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl import (
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_8 import _as_name


def _apply_sketch_equal_angle(sketch: Sketch, names: dict, args: list,
                              skipped: list[str]) -> None:
    """Four-line EqualAngle residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``EqualAngle(A1, B1, A2, B2)`` (deGravity/aidl) is
    ``sk.equal_angle`` when all four operands are lines.
    Two-line / point / circle / mixed / unary / valued
    EqualAngle is not a residual — do not invent Angle,
    Equal, EqualLength, EqualRadius, Parallel, Length,
    Diameter, or Hole Diameter. A two-line pair does
    not invent a numeric Angle. Six-point / eight-point
    forms refuse — unnamed lines are not invented. A
    fifth argument is refused (EqualAngle has no offset
    and is not Angle). AIDL emit stays ``Angle``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_angle_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'sketch EqualAngle mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_angle_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply EqualAngle: need four line operands'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'EqualAngle', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch EqualAngle mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch EqualAngle has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(entities) > 4:
        if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
            skipped.append(
                'sketch EqualAngle on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch EqualAngle has no offset '
            '(fifth argument is not invented; no AABB invent)'
        )
        return
    unwrapped = [_unwrap(entity) for entity in entities]
    if all(isinstance(entity, SketchLine) for entity in unwrapped):
        sketch.constrain(sketch.equal_angle(*entities))
        return
    skipped.append(_sketch_equal_angle_four_refuse(unwrapped))


def _sketch_equal_angle_unary_refuse(entity) -> str:
    """One-operand EqualAngle is not Angle / Length / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch EqualAngle on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch EqualAngle on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch EqualAngle on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch EqualAngle on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualAngle mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_equal_angle_four_refuse(entities) -> str:
    """Four-operand EqualAngle consume only when all four are lines."""
    if all(isinstance(entity, SketchPoint) for entity in entities):
        return (
            'sketch EqualAngle on points is not a residual '
            '(no AABB invent)'
        )
    if all(
        isinstance(entity, (SketchCircle, SketchArc)) for entity in entities
    ):
        return (
            'sketch EqualAngle on circles is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualAngle mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_equal_point_line_distance(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two point–line EqualPointLineDistance residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``EqualPointLineDistance(P1, L1, P2, L2)`` (deGravity/aidl)
    is ``sk.equal_point_line_distance`` when the operands
    are point, line, point, line. Two-arg / two-line /
    point / circle / mixed / unary / valued
    EqualPointLineDistance is not a residual — do not
    invent Distance, OnCurve, Equal, EqualLength,
    EqualRadius, EqualAngle, Length, Diameter, or Hole
    Diameter. A two-arg point–line pair does not invent
    Distance or OnCurve. Six-point forms refuse —
    unnamed lines are not invented. A fifth argument
    is refused (EqualPointLineDistance has no offset
    and is not Distance). AIDL emit stays
    ``Equation(Distance)``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_point_line_distance_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'sketch EqualPointLineDistance mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_point_line_distance_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply EqualPointLineDistance: '
            'need two point-line pairs'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'EqualPointLineDistance', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch EqualPointLineDistance mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch EqualPointLineDistance has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(entities) > 4:
        if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
            skipped.append(
                'sketch EqualPointLineDistance on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch EqualPointLineDistance has no offset '
            '(fifth argument is not invented; no AABB invent)'
        )
        return
    unwrapped = [_unwrap(entity) for entity in entities]
    if _is_equal_point_line_distance_operands(unwrapped):
        sketch.constrain(sketch.equal_point_line_distance(*entities))
        return
    skipped.append(_sketch_equal_point_line_distance_four_refuse(unwrapped))


def _is_equal_point_line_distance_operands(entities) -> bool:
    """Exact AIDL order: point, line, point, line."""
    return (
        len(entities) == 4
        and isinstance(entities[0], SketchPoint)
        and isinstance(entities[1], SketchLine)
        and isinstance(entities[2], SketchPoint)
        and isinstance(entities[3], SketchLine)
    )


def _sketch_equal_point_line_distance_unary_refuse(entity) -> str:
    """One-operand EqualPointLineDistance is not Distance / Length / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch EqualPointLineDistance on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch EqualPointLineDistance on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch EqualPointLineDistance on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch EqualPointLineDistance on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualPointLineDistance mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_equal_point_line_distance_four_refuse(entities) -> str:
    """Four-operand consume only for point, line, point, line."""
    if all(isinstance(entity, SketchPoint) for entity in entities):
        return (
            'sketch EqualPointLineDistance on points is not a residual '
            '(no AABB invent)'
        )
    if all(isinstance(entity, SketchLine) for entity in entities):
        return (
            'sketch EqualPointLineDistance on lines is not a residual '
            '(no AABB invent)'
        )
    if all(
        isinstance(entity, (SketchCircle, SketchArc)) for entity in entities
    ):
        return (
            'sketch EqualPointLineDistance on circles is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualPointLineDistance mixed is not a residual '
        '(no AABB invent)'
    )
