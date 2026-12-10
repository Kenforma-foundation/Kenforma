"""Constraint fates for trim, extend, and split.

The table in ``docs/u7-sketch-trim-extend-split.md`` is the rule.
``plan_*`` records fates and does not write them. Apply copies the
tuple onto ``sketch.constraint_report``.
"""

from __future__ import annotations

from dataclasses import dataclass

from kenforma.sketch._base import ConstraintExpr


@dataclass(frozen=True)
class ConstraintFate:
    """What happened to one constraint, or a constraint the edit added."""

    kind: str
    action: str
    source: object
    results: tuple


_KNOWN = frozenset({
    'coincident', 'horizontal', 'vertical', 'length', 'distance',
    'angle', 'radius', 'path_length', 'arc_length', 'parallel',
    'perpendicular', 'equal',
    'equal_angle', 'equal_point_line_distance', 'length_ratio',
    'length_difference', 'merge', 'equal_curve_length', 'curvature',
    'fixed_point', 'midpoint', 'concentric',
    'symmetric', 'horizontally_symmetric', 'vertically_symmetric',
    'tangent', 'on_curve', 'above', 'left_of', 'taller', 'inside',
    'centered',
})

_LINE_ORIENTATION = frozenset({
    'horizontal', 'vertical', 'angle', 'perpendicular',
    'equal_angle', 'equal_point_line_distance', 'tangent', 'symmetric',
})

_ARC_ON_KEEPER = frozenset({
    'radius', 'concentric', 'taller', 'inside', 'centered',
})

_POINT_KINDS = frozenset({
    'coincident', 'merge', 'fixed_point', 'above', 'left_of',
    'horizontally_symmetric', 'vertically_symmetric',
})

UNREPORTED = (
    "That constraint can't be kept or moved, so nothing was changed."
)


def known_kind(kind: str) -> bool:
    return kind in _KNOWN


def mentions(expr: ConstraintExpr, entity) -> bool:
    if expr is None or entity is None:
        return False

    def walk(value) -> bool:
        if value is entity:
            return True
        if isinstance(value, (list, tuple, set, frozenset)):
            return any(walk(item) for item in value)
        return False

    if walk(expr.lhs) or walk(expr.rhs):
        return True
    return any(walk(value) for value in expr.params.values())


def substitute(expr: ConstraintExpr, old, new) -> ConstraintExpr:
    def swap(value):
        if value is old:
            return new
        if isinstance(value, list):
            return [swap(item) for item in value]
        if isinstance(value, tuple):
            return tuple(swap(item) for item in value)
        return value

    return ConstraintExpr(
        kind=expr.kind,
        lhs=swap(expr.lhs),
        rhs=swap(expr.rhs),
        value=expr.value,
        params={key: swap(value) for key, value in expr.params.items()},
    )


def length_quantity(expr: ConstraintExpr):
    """The value carried by ``length == L``."""
    if expr.value is not None:
        return expr.value
    return expr.rhs
