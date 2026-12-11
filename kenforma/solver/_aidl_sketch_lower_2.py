"""Extracted AIDL sketch constraint lowering helpers (part 2)."""

from __future__ import annotations

from typing import Optional
from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl import (
    _LENGTH_UNITS,
    _is_circle_pair,
    _is_line_circle_pair,
    _is_line_pair,
    _is_point_pair,
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_8 import _as_name, _eval_aidl_expr


def _apply_sketch_diameter(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """Unary circle Diameter residual (value is 2r), or honest refuse.

    Construction wrappers unwrap. Line / point / mixed Diameter
    is not a residual — do not invent AABB. Diameter on a line
    is not Length. Two-entity Diameter is not Tangent. A third
    argument is refused (Diameter has no offset and is not
    Symmetric). Hole-child bore / tapped tap-drill /
    cbore / csk Diameter share this residual — a
    mismatched tapped / pocket Diameter does not invent
    bore Diameter, thread-major Diameter, or OnCurve /
    Radius / Coincident / Length / Fixed / Distance /
    Equal / Angle / Tangent / Concentric.
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Diameter: need a circle and a span'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 3:
        skipped.append(
            'sketch Diameter has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(args) < 2:
        skipped.append(_sketch_diameter_unary_refuse(entity))
        return
    extra = None
    try:
        extra = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        extra = None
    if extra is not None:
        skipped.append(_sketch_diameter_two_arg_refuse(entity, extra))
        return
    reason = _sketch_diameter_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    try:
        span = _eval_aidl_expr(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Diameter: {exc}')
        return
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Diameter: '
            'second argument must be a length Quantity '
            '(e.g. 4.0 * inch); the span is not invented'
        )
        return
    sketch.constrain(sketch.radius(entity) == span / 2)


def _sketch_diameter_kind_refuse(entity) -> Optional[str]:
    """Unary Diameter consume only when the operand is a circle."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return None
    if isinstance(a, SketchLine):
        return (
            'sketch Diameter on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Diameter on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Diameter mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_diameter_unary_refuse(entity) -> str:
    """One-operand Diameter is not Tangent and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return (
            'sketch Diameter on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Diameter on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Diameter on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Diameter mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_diameter_two_arg_refuse(left, right) -> str:
    """Two-entity Diameter is not Tangent and not a residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_line_circle_pair(a, b):
        return (
            'sketch Diameter mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Diameter on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Diameter on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_point_pair(a, b):
        return (
            'sketch Diameter on points is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Diameter mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Diameter mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_length(sketch: Sketch, names: dict, args: list,
                         skipped: list[str]) -> None:
    """Unary line Length residual (value is the span), or honest refuse.

    Construction wrappers unwrap. Circle / point / mixed Length
    is not a residual — do not invent AABB. Length on a circle
    is not Diameter. Two-entity Length is not Tangent. A third
    argument is refused (Length has no offset and is not Equal).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Length: need a line and a span'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 3:
        skipped.append(
            'sketch Length has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(args) < 2:
        skipped.append(_sketch_length_unary_refuse(entity))
        return
    extra = None
    try:
        extra = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        extra = None
    if extra is not None:
        skipped.append(_sketch_length_two_arg_refuse(entity, extra))
        return
    reason = _sketch_length_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    try:
        span = _eval_aidl_expr(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Length: {exc}')
        return
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Length: '
            'second argument must be a length Quantity '
            '(e.g. 5.0 * inch); the span is not invented'
        )
        return
    sketch.constrain(sketch.length(entity) == span)


def _sketch_length_kind_refuse(entity) -> Optional[str]:
    """Unary Length consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchCircle):
        return (
            'sketch Length on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Length on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Length mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_length_unary_refuse(entity) -> str:
    """One-operand Length is not Diameter and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Length on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Length on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Length on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Length mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_length_two_arg_refuse(left, right) -> str:
    """Two-entity Length is not Tangent / Equal and not a residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_line_circle_pair(a, b):
        return (
            'sketch Length mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Length on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Length on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_point_pair(a, b):
        return (
            'sketch Length on points is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Length mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Length mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_equal(sketch: Sketch, names: dict, args: list,
                        skipped: list[str], ctor: str = 'Equal') -> None:
    """Two-line Equal / EqualLength or two-circle EqualRadius, or refuse.

    Construction wrappers unwrap. Authored ``EqualLength``
    (deGravity/aidl) is ``sk.equal`` when both operands are
    lines. Mixed / point / circle / line–arc EqualLength
    is not a residual — do not invent AABB, circumference-
    as-length, Diameter, Tangent, Radius, or Hole
    Diameter. Unary EqualLength is not Length. Authored
    ``EqualRadius`` is ``sk.equal`` when both operands are
    circles or arcs. Line–line / line–circle / line–arc /
    point EqualRadius is not a residual — do not invent
    EqualLength, Length, Diameter, Tangent, Radius, or
    Hole Diameter. Unary EqualRadius is not Radius /
    Diameter. A third argument is refused (EqualLength /
    EqualRadius have no offset and are not Length /
    Radius). AIDL emit stays ``Equal``.
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    f'solve_aidl could not apply {ctor}: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_equal_unary_refuse(ctor, entities[0]))
            return
        skipped.append(
            f'solve_aidl could not apply {ctor}: need two operands'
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
    sketch.constrain(sketch.equal(left, right))


def _sketch_equal_unary_refuse(ctor: str, entity) -> str:
    """One-operand Equal / EqualLength / EqualRadius is not Length / Diameter."""
    a = _unwrap(entity)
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
    if isinstance(a, SketchArc):
        return (
            f'sketch {ctor} on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            f'sketch {ctor} on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        f'sketch {ctor} mixed is not a residual '
        '(no AABB invent)'
    )
