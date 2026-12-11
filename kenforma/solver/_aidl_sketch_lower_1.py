"""Extracted AIDL sketch constraint lowering helpers (part 1)."""

from __future__ import annotations

from typing import Optional
from kenforma.sketch import Sketch, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl import (
    _is_circle_pair,
    _is_line_circle_pair,
    _is_line_pair,
    _is_point_pair,
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_8 import _as_name


def _sketch_horizontal_kind_refuse(entity) -> Optional[str]:
    """Unary Horizontal consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchPoint):
        return (
            'sketch Horizontal on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Horizontal on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Horizontal mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_horizontal_extra_refuse(left, right) -> str:
    """Two-operand Horizontal is not the one-line residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if isinstance(a, SketchLine) and isinstance(b, SketchLine):
        return (
            'sketch Horizontal on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Horizontal mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Horizontal mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Horizontal mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_vertical(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """One-line Vertical residual, or honest refuse.

    Construction wrappers unwrap. Point / circle / mixed Vertical
    is not a residual — do not invent AABB. A second argument is
    refused (Vertical has no offset and is not Symmetric).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Vertical: need one operand'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 2:
        extra = None
        try:
            extra = names[_as_name(args[1])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(_sketch_vertical_extra_refuse(entity, extra))
            return
        skipped.append(
            'sketch Vertical has no offset '
            '(second argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_vertical_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.vertical(entity))


def _sketch_vertical_kind_refuse(entity) -> Optional[str]:
    """Unary Vertical consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchPoint):
        return (
            'sketch Vertical on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Vertical on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Vertical mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_vertical_extra_refuse(left, right) -> str:
    """Two-operand Vertical is not the one-line residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if isinstance(a, SketchLine) and isinstance(b, SketchLine):
        return (
            'sketch Vertical on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Vertical mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Vertical mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Vertical mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_symmetric(sketch: Sketch, names: dict, args: list,
                            skipped: list[str]) -> None:
    """Two-point Symmetric residual about a line, or honest refuse.

    Construction wrappers unwrap. Mixed / line / circle Symmetric
    is not a residual — do not invent AABB. A fourth argument is
    refused (Symmetric has no offset and is not Tangent). Unary
    Symmetric is not Vertical.
    """
    if len(args) < 3:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Symmetric: need three operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_symmetric_unary_refuse(entities[0]))
            return
        if len(entities) == 2:
            skipped.append(
                _sketch_symmetric_two_arg_refuse(entities[0], entities[1])
            )
            return
        skipped.append(
            'solve_aidl could not apply Symmetric: need three operands'
        )
        return
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    about = names[_as_name(args[2])]
    reason = _sketch_symmetric_kind_refuse(left, right, about)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 4:
        skipped.append(
            'sketch Symmetric has no offset '
            '(fourth argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.symmetric(left, right, about))


def _sketch_symmetric_kind_refuse(left, right, about) -> Optional[str]:
    """Three-operand Symmetric consume only for two points about a line."""
    a = _unwrap(left)
    b = _unwrap(right)
    axis = _unwrap(about)
    if (
        isinstance(a, SketchPoint)
        and isinstance(b, SketchPoint)
        and isinstance(axis, SketchLine)
    ):
        return None
    if _is_line_circle_pair(a, b):
        return (
            'sketch Symmetric mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Symmetric on lines is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Symmetric on circles is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) and isinstance(b, SketchPoint):
        if isinstance(axis, SketchCircle):
            return (
                'sketch Symmetric about a circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(axis, SketchPoint):
            return (
                'sketch Symmetric about a point is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Symmetric mixed is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Symmetric mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Symmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_symmetric_unary_refuse(entity) -> str:
    """One-operand Symmetric is not Vertical and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Symmetric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Symmetric on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Symmetric on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Symmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_symmetric_two_arg_refuse(left, right) -> str:
    """Two-operand Symmetric is not Tangent and not a residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_point_pair(a, b):
        return (
            'sketch Symmetric needs an about-line '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Symmetric on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Symmetric mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Symmetric mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Symmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_tangent(sketch: Sketch, names: dict, args: list,
                          skipped: list[str]) -> None:
    """Circle–line or circle–circle Tangent residual, or honest refuse.

    Construction wrappers unwrap. Mixed / point / line Tangent
    is not a residual — do not invent AABB. A third argument is
    refused (Tangent has no offset and is not Symmetric).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Tangent: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_tangent_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply Tangent: need two operands'
        )
        return
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    reason = _sketch_kind_refuse('Tangent', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Tangent has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.tangent(left, right))


def _sketch_tangent_unary_refuse(entity) -> str:
    """One-operand Tangent is not Diameter and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return (
            'sketch Tangent on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Tangent on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Tangent on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Tangent mixed is not a residual '
        '(no AABB invent)'
    )
