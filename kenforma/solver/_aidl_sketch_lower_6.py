"""Extracted AIDL sketch constraint lowering helpers (part 6)."""

from __future__ import annotations

from typing import Optional
from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl import (
    _LENGTH_UNITS,
    _is_circle_pair,
    _is_line_circle_pair,
    _is_line_pair,
    _is_point_line_pair,
    _is_point_pair,
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_8 import _as_name, _eval_aidl_expr


def _apply_sketch_concentric(sketch: Sketch, names: dict, args: list,
                             skipped: list[str]) -> None:
    """Two-circle Concentric residual (centre coincidence), or honest refuse.

    Construction wrappers unwrap. AIDL has no Concentric ctor —
    emit stays ``Coincident`` of the centres. Authored
    ``Concentric(A, B)`` is ``sk.concentric`` when both
    operands are circles. Point / line Concentric is not a
    residual — do not invent AABB. Two-point Concentric is
    not Coincident / Distance. Point–line Concentric is not
    Coincident / AtMidpoint. Two-line Concentric is not
    Equal / Angle / Distance. Line–circle Concentric is not
    Tangent. Unary Concentric is not Fixed / Length /
    Diameter. A third argument is refused (Concentric has
    no offset and is not Distance / Equal / Length /
    Angle / AtMidpoint / Coincident / Fixed).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Concentric: need two circles'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_concentric_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply Concentric: need two circles'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Concentric mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse('Concentric', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Concentric has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.concentric(left, right))


def _sketch_concentric_unary_refuse(entity) -> str:
    """One-operand Concentric is not Fixed / Length / Diameter."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return (
            'sketch Concentric on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Concentric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Concentric on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Concentric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_radius(sketch: Sketch, names: dict, args: list,
                         skipped: list[str]) -> None:
    """Unary circle / arc Radius residual (value is r), or honest refuse.

    Construction wrappers unwrap. AIDL has no Radius ctor —
    emit stays ``Diameter`` (2r). Authored ``Radius(C, span)``
    is ``sk.radius`` when C is a circle or arc (value is r,
    not 2r). Line / point Radius is not a residual — do not
    invent AABB. Radius on a line is not Length. Radius on
    a point is not Fixed. Unary Radius is not Diameter /
    Fixed / Length. Two-entity Radius is not Tangent /
    Concentric / Coincident / Distance / Equal / Angle.
    A third argument is refused (Radius has no offset and
    is not Diameter / Distance / Equal / Length / Angle /
    AtMidpoint / Coincident / Fixed / Concentric / Tangent).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Radius: need a circle or arc and a span'
        )
        return
    try:
        entity = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Radius mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Radius has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(args) < 2:
        skipped.append(_sketch_radius_unary_refuse(entity))
        return
    extra = None
    try:
        extra = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        extra = None
    if extra is not None:
        skipped.append(_sketch_radius_two_arg_refuse(entity, extra))
        return
    reason = _sketch_radius_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    try:
        span = _eval_aidl_expr(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Radius: {exc}')
        return
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Radius: '
            'second argument must be a length Quantity '
            '(e.g. 2.0 * inch); the span is not invented; '
            'no AABB invent'
        )
        return
    sketch.constrain(sketch.radius(entity) == span)


def _is_radius_entity(entity) -> bool:
    """Kenforma radius residual is circle or arc."""
    a = _unwrap(entity)
    return isinstance(a, (SketchCircle, SketchArc))


def _sketch_radius_kind_refuse(entity) -> Optional[str]:
    """Unary Radius consume only when the operand is a circle or arc."""
    a = _unwrap(entity)
    if _is_radius_entity(a):
        return None
    if isinstance(a, SketchLine):
        return (
            'sketch Radius on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Radius on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Radius mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_radius_unary_refuse(entity) -> str:
    """One-operand Radius is not Diameter / Fixed / Length."""
    a = _unwrap(entity)
    if _is_radius_entity(a):
        return (
            'sketch Radius on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Radius on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Radius on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Radius mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_radius_two_arg_refuse(left, right) -> str:
    """Two-entity Radius is not Tangent / Concentric / Coincident."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_line_circle_pair(a, b):
        return (
            'sketch Radius mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Radius on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Radius on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_point_pair(a, b):
        return (
            'sketch Radius on points is not a residual '
            '(no AABB invent)'
        )
    if _is_point_line_pair(a, b):
        return (
            'sketch Radius mixed point/line is not a residual '
            '(no AABB invent)'
        )
    if (
        (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
        or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
    ):
        return (
            'sketch Radius mixed point/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Radius mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Radius mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_on_curve(sketch: Sketch, names: dict, args: list,
                           skipped: list[str], ctor: str = 'OnCurve') -> None:
    """Point-on-curve OnCurve / PointOn residual, or honest refuse.

    Construction wrappers unwrap. Authored ``OnCurve(P, curve)``
    / ``PointOn`` is ``sk.on_curve`` when the pair is a point
    and a line, circle, or reconstructed Arc. Two-point OnCurve is not Coincident
    / Distance. Two-line OnCurve is not Equal / Angle /
    Distance. Two-circle OnCurve is not Concentric / Tangent.
    Line–circle OnCurve is not Tangent. Unary OnCurve is not
    Fixed / Length / Diameter / Radius. A third argument is
    refused (OnCurve has no offset and is not Distance /
    Equal / Length / Angle / AtMidpoint / Coincident / Fixed
    / Radius / Diameter / Concentric / Tangent). AIDL emit
    stays ``Coincident(point, curve)`` — do not invent
    ``AddConstraint(OnCurve)`` / ``PointOn``.
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    f'solve_aidl could not apply {ctor}: '
                    'need a point and a curve'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_on_curve_unary_refuse(ctor, entities[0]))
            return
        skipped.append(
            f'solve_aidl could not apply {ctor}: need a point and a curve'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            f'sketch {ctor} mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(ctor, left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            f'sketch {ctor} has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    a = _unwrap(left)
    if isinstance(a, SketchPoint):
        sketch.constrain(sketch.on_curve(left, right))
        return
    sketch.constrain(sketch.on_curve(right, left))


def _sketch_on_curve_unary_refuse(ctor: str, entity) -> str:
    """One-operand OnCurve / PointOn is not Fixed / Length / Diameter / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            f'sketch {ctor} on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            f'sketch {ctor} on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            f'sketch {ctor} on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        f'sketch {ctor} mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_distance_unary_refuse(entity) -> str:
    """One-operand Distance is not Fixed / Length and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            'sketch Distance on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Distance on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Distance on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Distance mixed is not a residual '
        '(no AABB invent)'
    )
