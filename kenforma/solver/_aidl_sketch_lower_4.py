"""Extracted AIDL sketch constraint lowering helpers (part 4)."""

from __future__ import annotations

import math
from kenforma.sketch import Sketch, SketchArc, SketchCircle, SketchLine, SketchPoint
from kenforma.units import meter
from kenforma.solver.aidl import (
    _LENGTH_UNITS,
    _is_line_pair,
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_8 import _as_name, _eval_aidl_expr


def _apply_sketch_length_ratio(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-line LengthRatio residual (unitless ratio), or honest refuse.

    Construction wrappers unwrap. Authored
    ``LengthRatio(L1, L2, ratio)`` (deGravity/aidl) is
    ``sk.length_ratio`` when both operands are lines and
    ratio is a positive unitless number. The length of
    L2 is ratio times the length of L1. Two-line
    without ratio / point / circle / mixed / unary /
    valued-length LengthRatio is not a residual — do
    not invent Equal, EqualLength, Length, Diameter,
    Distance, EqualRadius, EqualAngle, or Hole
    Diameter. A two-line pair does not invent Equal
    or EqualLength. Four-point forms refuse —
    unnamed lines are not invented. A fourth
    argument is refused (LengthRatio has no offset
    and is not Length). A length Quantity is not a
    ratio (LengthRatio is not Length). AIDL emit
    stays ``Equal`` / ``Length``.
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
            skipped.append(_sketch_length_ratio_unary_refuse(entities[0]))
            return
        if len(entities) == 2 and len(extras) == 1:
            unwrapped = [_unwrap(entity) for entity in entities]
            if not _is_line_pair(unwrapped[0], unwrapped[1]):
                skipped.append(
                    _sketch_kind_refuse(
                        'LengthRatio', entities[0], entities[1],
                    ) or (
                        'sketch LengthRatio mixed is not a residual '
                        '(no AABB invent)'
                    )
                )
                return
            try:
                ratio = _eval_aidl_expr(extras[0])
            except ValueError:
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            if getattr(ratio, 'units', None) is not None:
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            try:
                ratio_f = float(ratio)
            except (TypeError, ValueError):
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            if not math.isfinite(ratio_f) or ratio_f <= 0.0:
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            sketch.constrain(
                sketch.length_ratio(entities[0], entities[1], ratio_f)
            )
            return
        if len(entities) >= 4 and all(
            isinstance(_unwrap(entity), SketchPoint) for entity in entities
        ):
            skipped.append(
                'sketch LengthRatio on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch LengthRatio has no offset '
            '(fourth argument is not invented; no AABB invent)'
            if len(entities) >= 2 else
            'sketch LengthRatio mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(_sketch_length_ratio_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply LengthRatio: '
            'need two lines and a ratio'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'LengthRatio', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch LengthRatio mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch LengthRatio has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
        skipped.append(
            'sketch LengthRatio on points is not a residual '
            '(no AABB invent)'
        )
        return
    skipped.append(
        'sketch LengthRatio has no offset '
        '(fourth argument is not invented; no AABB invent)'
    )


def _apply_sketch_length_difference(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-line LengthDifference residual (length Quantity), or honest refuse.

    Construction wrappers unwrap. Authored
    ``LengthDifference(L1, L2, difference)`` (deGravity/aidl)
    is ``sk.length_difference`` when both operands are
    lines and difference is a nonzero length Quantity.
    The length of L1 minus the length of L2 is that
    difference. Two-line without difference / point /
    circle / mixed / unary / unitless / four-point /
    zero-difference LengthDifference is not a residual
    — do not invent Equal, EqualLength, Length,
    LengthRatio, Diameter, Distance, EqualRadius,
    EqualAngle, Orthogonal, or Hole Diameter. A
    two-line pair does not invent Equal or
    EqualLength. Four-point forms refuse — unnamed
    lines are not invented. A fourth argument is
    refused (LengthDifference has no offset and is
    not Length). A unitless number is not a
    difference (LengthDifference is not LengthRatio).
    A zero difference is not Equal. AIDL emit stays
    ``Equal`` / ``Length``.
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
            skipped.append(_sketch_length_difference_unary_refuse(entities[0]))
            return
        if len(entities) == 2 and len(extras) == 1:
            unwrapped = [_unwrap(entity) for entity in entities]
            if not _is_line_pair(unwrapped[0], unwrapped[1]):
                skipped.append(
                    _sketch_kind_refuse(
                        'LengthDifference', entities[0], entities[1],
                    ) or (
                        'sketch LengthDifference mixed is not a residual '
                        '(no AABB invent)'
                    )
                )
                return
            try:
                difference = _eval_aidl_expr(extras[0])
            except ValueError:
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            units = getattr(difference, 'units', None)
            if units not in _LENGTH_UNITS:
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            try:
                delta = float(difference.to(meter).magnitude)
            except (TypeError, ValueError, AttributeError):
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            if not math.isfinite(delta) or delta == 0.0:
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            sketch.constrain(
                sketch.length_difference(
                    entities[0], entities[1], difference,
                )
            )
            return
        if len(entities) >= 4 and all(
            isinstance(_unwrap(entity), SketchPoint) for entity in entities
        ):
            skipped.append(
                'sketch LengthDifference on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch LengthDifference has no offset '
            '(fourth argument is not invented; no AABB invent)'
            if len(entities) >= 2 else
            'sketch LengthDifference mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(_sketch_length_difference_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply LengthDifference: '
            'need two lines and a difference'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'LengthDifference', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch LengthDifference mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch LengthDifference has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
        skipped.append(
            'sketch LengthDifference on points is not a residual '
            '(no AABB invent)'
        )
        return
    skipped.append(
        'sketch LengthDifference has no offset '
        '(fourth argument is not invented; no AABB invent)'
    )


def _sketch_length_difference_unary_refuse(entity) -> str:
    """One-operand LengthDifference is not Length / Diameter / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch LengthDifference on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch LengthDifference on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch LengthDifference on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch LengthDifference on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch LengthDifference mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_length_ratio_unary_refuse(entity) -> str:
    """One-operand LengthRatio is not Length / Diameter / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch LengthRatio on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch LengthRatio on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch LengthRatio on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch LengthRatio on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch LengthRatio mixed is not a residual '
        '(no AABB invent)'
    )
