"""Extracted helper module `_aidl_core_18` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _apply_sketch_perpendicular(sketch: _aidl.Sketch, names: dict, args: list,
                                skipped: list[str]) -> None:
    """Two-line Perpendicular residual, or honest refuse.

    Construction wrappers unwrap. Mixed / point / circle Perpendicular
    is not a residual — do not invent AABB. A third argument is
    refused (Perpendicular has no offset).
    """
    if len(args) < 2:
        skipped.append(
            'solve_aidl could not apply Perpendicular: need two operands'
        )
        return
    left = names[_aidl._as_name(args[0])]
    right = names[_aidl._as_name(args[1])]
    reason = _aidl._sketch_kind_refuse('Perpendicular', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Perpendicular has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.perpendicular(left, right))


def _apply_sketch_horizontal(sketch: _aidl.Sketch, names: dict, args: list,
                             skipped: list[str]) -> None:
    """One-line Horizontal residual, or honest refuse.

    Construction wrappers unwrap. Point / circle / mixed Horizontal
    is not a residual — do not invent AABB. A second argument is
    refused (Horizontal has no offset and is not Vertical).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Horizontal: need one operand'
        )
        return
    entity = names[_aidl._as_name(args[0])]
    if len(args) >= 2:
        extra = None
        try:
            extra = names[_aidl._as_name(args[1])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(_aidl._sketch_horizontal_extra_refuse(entity, extra))
            return
        skipped.append(
            'sketch Horizontal has no offset '
            '(second argument is not invented; no AABB invent)'
        )
        return
    reason = _aidl._sketch_horizontal_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.horizontal(entity))


def _is_line_pair(a, b) -> bool:
    return isinstance(a, _aidl.SketchLine) and isinstance(b, _aidl.SketchLine)


def _is_circle_pair(a, b) -> bool:
    return isinstance(a, _aidl.SketchCircle) and isinstance(b, _aidl.SketchCircle)


def _is_circle_like_pair(a, b) -> bool:
    kinds = (_aidl.SketchCircle, _aidl.SketchArc)
    return isinstance(a, kinds) and isinstance(b, kinds)


def _is_point_pair(a, b) -> bool:
    return isinstance(a, _aidl.SketchPoint) and isinstance(b, _aidl.SketchPoint)


def _is_line_circle_pair(a, b) -> bool:
    return (
        (isinstance(a, _aidl.SketchLine) and isinstance(b, _aidl.SketchCircle))
        or (isinstance(a, _aidl.SketchCircle) and isinstance(b, _aidl.SketchLine))
    )


def _is_point_curve_pair(a, b) -> bool:
    """Point on a line, circle, or reconstructed Arc."""
    curves = (_aidl.SketchLine, _aidl.SketchCircle, _aidl.SketchArc)
    return (
        (isinstance(a, _aidl.SketchPoint) and isinstance(b, curves))
        or (isinstance(b, _aidl.SketchPoint) and isinstance(a, curves))
    )


def _is_point_line_pair(a, b) -> bool:
    return (
        (isinstance(a, _aidl.SketchPoint) and isinstance(b, _aidl.SketchLine))
        or (isinstance(b, _aidl.SketchPoint) and isinstance(a, _aidl.SketchLine))
    )
