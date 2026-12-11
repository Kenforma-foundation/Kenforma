"""Extracted AIDL sketch constraint lowering helpers (part 8)."""

from __future__ import annotations

import ast
from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.units import Q_
from kenforma.solver.aidl import (
    _EQUATION_WRAPPED_CTORS,
    _UNIT_BY_NAME,
    _sketch_kind_refuse,
    _unwrap,
)


def _apply_sketch_horizontally_symmetric(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-point HorizontallySymmetric residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``HorizontallySymmetric(A, B)`` (deGravity/aidl) is
    ``sk.horizontally_symmetric`` when both operands are
    points. The pair mirrors across the sketch v-axis
    (Kenforma Y-axis / ``x=0``). Line / circle / mixed /
    unary / valued HorizontallySymmetric is not a
    residual — do not invent Symmetric, Coincident,
    Horizontal, Vertical, Equal, Length, Diameter, or
    Hole Diameter. A two-point pair does not invent an
    about-line — that is Symmetric. A third argument
    is refused (HorizontallySymmetric has no offset
    and is not Symmetric). AIDL emit stays
    ``Symmetric``.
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
                _sketch_horizontally_symmetric_unary_refuse(entities[0])
            )
            return
        if len(entities) == 2:
            skipped.append(
                'sketch HorizontallySymmetric has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        skipped.append(
            'sketch HorizontallySymmetric mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_horizontally_symmetric_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply HorizontallySymmetric: '
            'need two operands'
        )
        return
    if len(entities) > 2:
        if len(entities) == 3:
            skipped.append(
                'sketch HorizontallySymmetric has no about-line '
                '(HorizontallySymmetric is not Symmetric; no AABB invent)'
            )
            return
        skipped.append(
            'sketch HorizontallySymmetric has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(
        'HorizontallySymmetric', entities[0], entities[1],
    )
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.horizontally_symmetric(entities[0], entities[1]))


def _sketch_horizontally_symmetric_unary_refuse(entity) -> str:
    """One-operand HorizontallySymmetric is not Coincident / Horizontal."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch HorizontallySymmetric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch HorizontallySymmetric on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch HorizontallySymmetric on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch HorizontallySymmetric on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch HorizontallySymmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_vertically_symmetric(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-point VerticallySymmetric residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``VerticallySymmetric(A, B)`` (deGravity/aidl) is
    ``sk.vertically_symmetric`` when both operands are
    points. The pair mirrors across the sketch h-axis
    (Kenforma X-axis / ``y=0``). Line / circle / mixed /
    unary / valued VerticallySymmetric is not a
    residual — do not invent Symmetric, Coincident,
    Horizontal, Vertical, Equal, Length, Diameter,
    Hole Diameter, or HorizontallySymmetric. A
    two-point pair does not invent an about-line —
    that is Symmetric. A third argument is refused
    (VerticallySymmetric has no offset and is not
    Symmetric). AIDL emit stays ``Symmetric``.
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
                _sketch_vertically_symmetric_unary_refuse(entities[0])
            )
            return
        if len(entities) == 2:
            skipped.append(
                'sketch VerticallySymmetric has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        skipped.append(
            'sketch VerticallySymmetric mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_vertically_symmetric_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply VerticallySymmetric: '
            'need two operands'
        )
        return
    if len(entities) > 2:
        if len(entities) == 3:
            skipped.append(
                'sketch VerticallySymmetric has no about-line '
                '(VerticallySymmetric is not Symmetric; no AABB invent)'
            )
            return
        skipped.append(
            'sketch VerticallySymmetric has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(
        'VerticallySymmetric', entities[0], entities[1],
    )
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.vertically_symmetric(entities[0], entities[1]))


def _sketch_vertically_symmetric_unary_refuse(entity) -> str:
    """One-operand VerticallySymmetric is not Coincident / Vertical."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch VerticallySymmetric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch VerticallySymmetric on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch VerticallySymmetric on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch VerticallySymmetric on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch VerticallySymmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_orthogonal(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-line Orthogonal residual (Perpendicular synonym), or honest refuse.

    Construction wrappers unwrap. Authored
    ``Orthogonal(A, B)`` (Jones et al.; deGravity/aidl) is
    ``sk.perpendicular`` when both operands are lines
    (dot = 0). Point / circle / mixed / unary / valued
    Orthogonal is not a residual — do not invent
    Symmetric, Coincident, Horizontal, Vertical, Equal,
    Length, Diameter, Hole Diameter, HorizontallySymmetric,
    or VerticallySymmetric. A two-line pair does not
    invent an about-line — that is Symmetric. A third
    argument is refused (Orthogonal has no offset and
    is not Symmetric). AIDL emit stays ``Perpendicular``.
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
                _sketch_orthogonal_unary_refuse(entities[0])
            )
            return
        if len(entities) == 2:
            skipped.append(
                'sketch Orthogonal has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        skipped.append(
            'sketch Orthogonal mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_orthogonal_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply Orthogonal: '
            'need two operands'
        )
        return
    if len(entities) > 2:
        if len(entities) == 3:
            skipped.append(
                'sketch Orthogonal has no about-line '
                '(Orthogonal is not Symmetric; no AABB invent)'
            )
            return
        skipped.append(
            'sketch Orthogonal has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(
        'Orthogonal', entities[0], entities[1],
    )
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.perpendicular(entities[0], entities[1]))


def _sketch_orthogonal_unary_refuse(entity) -> str:
    """One-operand Orthogonal is not Coincident / Horizontal / Vertical."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Orthogonal on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Orthogonal on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch Orthogonal on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Orthogonal on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Orthogonal mixed is not a residual '
        '(no AABB invent)'
    )


def _as_name(text: str) -> str:
    value = _eval_aidl_expr(text)
    if not isinstance(value, str) or not value:
        raise ValueError(f'expected an entity name, got {text!r}')
    return value


def _eval_aidl_expr(text: str):
    """Whitelist-eval one emit fragment. No ``exec``, no live names."""
    tree = ast.parse(text, mode='eval')
    return _eval_node(tree.body)


def _eval_node(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _UNIT_BY_NAME:
            return _UNIT_BY_NAME[node.id]
        return node.id
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _eval_node(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(left, (int, float)) and right in _UNIT_BY_NAME.values():
            return Q_(float(left), right)
        if isinstance(right, (int, float)) and left in _UNIT_BY_NAME.values():
            return Q_(float(right), left)
        raise ValueError('unsupported AIDL product')
    if isinstance(node, ast.Tuple):
        return tuple(_eval_node(elt) for elt in node.elts)
    if (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.Eq)
        and len(node.comparators) == 1
    ):
        return ('eq', _eval_node(node.left), _eval_node(node.comparators[0]))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id == 'Distance' and len(node.args) == 2:
            return (
                'Distance',
                _eval_node(node.args[0]),
                _eval_node(node.args[1]),
            )
        if node.func.id in _EQUATION_WRAPPED_CTORS:
            return (node.func.id,) + tuple(
                _eval_node(arg) for arg in node.args
            )
        raise ValueError(f'unsupported AIDL call: {node.func.id}')
    raise ValueError(f'unsupported AIDL expression: {type(node).__name__}')
