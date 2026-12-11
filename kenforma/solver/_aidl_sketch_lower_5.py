"""Extracted AIDL sketch constraint lowering helpers (part 5)."""

from __future__ import annotations

from typing import Optional
from kenforma.sketch import Sketch, SketchCircle, SketchLine, SketchPoint
from kenforma.solver.aidl import (
    _ANGLE_UNITS,
    _LENGTH_UNITS,
    _is_circle_pair,
    _is_line_circle_pair,
    _is_line_pair,
    _is_point_line_pair,
    _is_point_pair,
    _sketch_kind_refuse,
    _unwrap,
)
from kenforma.solver._aidl_sketch_lower_6 import _sketch_distance_unary_refuse
from kenforma.solver._aidl_sketch_lower_8 import _as_name, _eval_aidl_expr


def _apply_sketch_angle(sketch: Sketch, names: dict, args: list,
                         skipped: list[str]) -> None:
    """Unary heading or two-line Angle residual, or honest refuse.

    Construction wrappers unwrap. ``Angle(L, theta)`` is heading
    from +X (``dy·cosθ − dx·sinθ``). ``Angle(L1, L2, theta)`` is
    the signed angle from L1 to L2. Point / circle Angle is not
    a residual — do not invent AABB. Angle on points is not
    Coincident. Point–line Angle is not AtMidpoint. Two-line
    Angle without a value is not Equal. Unary Angle without a
    value is not Length. A length Quantity is not Length. A
    fourth argument is refused (Angle has no offset and is
    not Equal / Length).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Angle: need a line and a value'
        )
        return
    try:
        first = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Angle mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) == 1:
        skipped.append(_sketch_angle_unary_refuse(first))
        return
    second_entity = None
    try:
        second_entity = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        second_entity = None
    if second_entity is not None:
        reason = _sketch_kind_refuse('Angle', first, second_entity)
        if reason is not None:
            skipped.append(reason)
            return
        if len(args) < 3:
            skipped.append(
                'sketch Angle on lines is not a residual '
                '(no AABB invent)'
            )
            return
        if len(args) >= 4:
            skipped.append(
                'sketch Angle has no offset '
                '(fourth argument is not invented; no AABB invent)'
            )
            return
        extra = None
        try:
            extra = names[_as_name(args[2])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(
                'sketch Angle has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        theta = _sketch_angle_theta(args[2], skipped, which='third')
        if theta is None:
            return
        sketch.constrain(sketch.angle(first, second_entity) == theta)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Angle has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_angle_kind_refuse(first)
    if reason is not None:
        skipped.append(reason)
        return
    theta = _sketch_angle_theta(args[1], skipped, which='second')
    if theta is None:
        return
    sketch.constrain(sketch.angle(first) == theta)


def _sketch_angle_theta(text: str, skipped: list[str], *, which: str):
    """Parse an authored angle Quantity, or honest-refuse a span invent."""
    try:
        theta = _eval_aidl_expr(text)
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Angle: {exc}')
        return None
    units = getattr(theta, 'units', None)
    if units not in _ANGLE_UNITS:
        skipped.append(
            f'solve_aidl could not apply Angle: '
            f'{which} argument must be an angle Quantity '
            f'(e.g. 30.0 * degree); no AABB invent'
        )
        return None
    return theta


def _sketch_angle_kind_refuse(entity) -> Optional[str]:
    """Unary Angle consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchCircle):
        return (
            'sketch Angle on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Angle on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Angle mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_angle_unary_refuse(entity) -> str:
    """One-operand Angle is not Length / AtMidpoint and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Angle on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Angle on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Angle on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Angle mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_fixed(sketch: Sketch, names: dict, args: list,
                        skipped: list[str]) -> None:
    """Unary point Fixed residual, or honest refuse.

    Construction wrappers unwrap. ``Fixed(P)`` is
    ``sk.fixed_point`` (``px − x0``, ``py − y0``). Line /
    circle Fixed is not a residual — do not invent AABB.
    Fixed on a line is not Length / Angle. Fixed on a
    circle is not Diameter. Two-point Fixed is not
    Coincident. Point–line Fixed is not AtMidpoint.
    Two-line Fixed is not Equal / Angle. A second
    argument is refused (Fixed has no offset and is not
    Coincident / Length / Equal / Angle / AtMidpoint).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Fixed: need a point'
        )
        return
    try:
        first = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Fixed mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) >= 2:
        extra = None
        try:
            extra = names[_as_name(args[1])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(_sketch_fixed_extra_refuse(first, extra))
            return
        skipped.append(
            'sketch Fixed has no offset '
            '(second argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_fixed_kind_refuse(first)
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.fixed_point(_unwrap(first)))


def _sketch_fixed_kind_refuse(entity) -> Optional[str]:
    """Unary Fixed consume only when the operand is a point."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return None
    if isinstance(a, SketchLine):
        return (
            'sketch Fixed on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Fixed on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Fixed mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_fixed_extra_refuse(left, right) -> str:
    """Two-operand Fixed is not Coincident / AtMidpoint / Equal / Angle."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_point_pair(a, b):
        return (
            'sketch Fixed on points is not a residual '
            '(no AABB invent)'
        )
    if _is_point_line_pair(a, b):
        return (
            'sketch Fixed mixed point/line is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Fixed on lines is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Fixed on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Fixed mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if (
        (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
        or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
    ):
        return (
            'sketch Fixed mixed point/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Fixed mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Fixed mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_distance(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """Two-point Distance residual (value is the span), or honest refuse.

    Construction wrappers unwrap. ``Distance(A, B, span)`` is
    ``sk.distance`` (``dx² + dy² − target²``). Line / circle
    Distance is not a residual — do not invent AABB.
    Distance on a line is not Length. Distance on a
    circle is not Diameter. Two-line Distance is not
    Equal / Angle. Point–line Distance is not
    AtMidpoint. Two-point Distance without a value is
    not Coincident. Unary Distance is not Fixed. A
    fourth argument is refused (Distance has no offset
    and is not Length / Equal / Angle / AtMidpoint /
    Coincident / Fixed).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Distance: need two points and a span'
        )
        return
    try:
        first = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Distance mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) == 1:
        skipped.append(_sketch_distance_unary_refuse(first))
        return
    second_entity = None
    try:
        second_entity = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        second_entity = None
    if second_entity is not None:
        reason = _sketch_kind_refuse('Distance', first, second_entity)
        if reason is not None:
            skipped.append(reason)
            return
        if len(args) < 3:
            skipped.append(
                'sketch Distance on points is not a residual '
                '(no AABB invent)'
            )
            return
        if len(args) >= 4:
            skipped.append(
                'sketch Distance has no offset '
                '(fourth argument is not invented; no AABB invent)'
            )
            return
        extra = None
        try:
            extra = names[_as_name(args[2])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(
                'sketch Distance has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        try:
            span = _eval_aidl_expr(args[2])
        except ValueError as exc:
            skipped.append(f'solve_aidl could not apply Distance: {exc}')
            return
        units = getattr(span, 'units', None)
        if units not in _LENGTH_UNITS:
            skipped.append(
                'solve_aidl could not apply Distance: '
                'third argument must be a length Quantity '
                '(e.g. 5.0 * inch); no AABB invent'
            )
            return
        sketch.constrain(sketch.distance(first, second_entity) == span)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Distance has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    skipped.append(_sketch_distance_unary_refuse(first))
