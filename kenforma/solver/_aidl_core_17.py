"""Extracted helper module `_aidl_core_17` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _apply_constraint(sketch: _aidl.Sketch, names: dict, constraint: dict,
                      skipped: list[str]) -> None:
    ctor = constraint.get('ctor') or ''
    args = list(constraint.get('args') or [])
    if ctor in _aidl._AIDL_FIX_SIZE_CTORS:
        _aidl._refuse_aidl_fix_size(ctor, skipped)
        return
    if ctor == 'Higher':
        _aidl._refuse_higher(skipped)
        return
    if ctor == 'Lower':
        _aidl._refuse_lower(skipped)
        return
    if ctor == 'FurtherForward':
        _aidl._refuse_further_forward(skipped)
        return
    if ctor == 'FurtherBackward':
        _aidl._refuse_further_backward(skipped)
        return
    if ctor == 'ForwardOf':
        _aidl._refuse_forward_of(skipped)
        return
    if ctor == 'BackwardOf':
        _aidl._refuse_backward_of(skipped)
        return
    if ctor == 'InFront':
        _aidl._refuse_sketch_infront(skipped)
        return
    if ctor == 'Behind':
        _aidl._refuse_sketch_behind(skipped)
        return
    if ctor == 'Below':
        _aidl._refuse_sketch_below(skipped)
        return
    if ctor == 'RightOf':
        _aidl._refuse_sketch_rightof(skipped)
        return
    if ctor in _aidl.ABUTTING_PLUS_FAMILY:
        _aidl._SKETCH_ABUTTING_PLUS_REFUSE[ctor](skipped)
        return
    if ctor == 'ToTheRightOf':
        _aidl._refuse_sketch_to_the_right_of(skipped)
        return
    if ctor == 'FullyRightOf':
        _aidl._refuse_sketch_fully_right_of(skipped)
        return
    if ctor == 'ToTheLeftOf':
        _aidl._refuse_sketch_to_the_left_of(skipped)
        return
    if ctor == 'FullyLeftOf':
        _aidl._refuse_sketch_fully_left_of(skipped)
        return
    if ctor == 'FullyAbove':
        _aidl._refuse_sketch_fully_above(skipped)
        return
    if ctor == 'FullyInFront':
        _aidl._refuse_sketch_fully_in_front(skipped)
        return
    if ctor == 'FullyBelow':
        _aidl._refuse_sketch_fully_below(skipped)
        return
    if ctor == 'FullyBehind':
        _aidl._refuse_sketch_fully_behind(skipped)
        return
    if ctor == 'RightAligned':
        _aidl._refuse_sketch_right_aligned(skipped)
        return
    if ctor == 'AtRight':
        _aidl._refuse_sketch_at_right(skipped)
        return
    if ctor == 'LeftAligned':
        _aidl._refuse_sketch_left_aligned(skipped)
        return
    if ctor == 'AtLeft':
        _aidl._refuse_sketch_at_left(skipped)
        return
    if ctor == 'TopAligned':
        _aidl._refuse_sketch_top_aligned(skipped)
        return
    if ctor == 'AtTop':
        _aidl._refuse_sketch_at_top(skipped)
        return
    if ctor == 'BottomAligned':
        _aidl._refuse_sketch_bottom_aligned(skipped)
        return
    if ctor == 'AtBottom':
        _aidl._refuse_sketch_at_bottom(skipped)
        return
    if ctor == 'FrontAligned':
        _aidl._refuse_sketch_front_aligned(skipped)
        return
    if ctor == 'AtFront':
        _aidl._refuse_sketch_at_front(skipped)
        return
    if ctor == 'BackAligned':
        _aidl._refuse_sketch_back_aligned(skipped)
        return
    if ctor == 'AtBack':
        _aidl._refuse_sketch_at_back(skipped)
        return
    if ctor == 'Shorter':
        _aidl._refuse_sketch_shorter(skipped)
        return
    if ctor == 'Wider':
        _aidl._refuse_sketch_wider(skipped)
        return
    if ctor == 'Narrower':
        _aidl._refuse_sketch_narrower(skipped)
        return
    if ctor == 'Deeper':
        _aidl._refuse_sketch_deeper(skipped)
        return
    if ctor == 'Shallower':
        _aidl._refuse_sketch_shallower(skipped)
        return
    if ctor == 'Contains':
        _aidl._refuse_sketch_contains(skipped)
        return
    if ctor == 'HorizontallyCentered':
        _aidl._refuse_sketch_horizontally_centered(skipped)
        return
    if ctor == 'HorizontallyAligned':
        _aidl._refuse_sketch_horizontally_aligned(skipped)
        return
    if ctor == 'CenteredHorizontally':
        _aidl._refuse_sketch_centered_horizontally(skipped)
        return
    if ctor == 'VerticallyCentered':
        _aidl._refuse_sketch_vertically_centered(skipped)
        return
    if ctor == 'VerticallyAligned':
        _aidl._refuse_sketch_vertically_aligned(skipped)
        return
    if ctor == 'CenteredVertically':
        _aidl._refuse_sketch_centered_vertically(skipped)
        return
    if ctor == 'AlignedHorizontally':
        _aidl._refuse_sketch_aligned_horizontally(skipped)
        return
    if ctor == 'AlignedVertically':
        _aidl._refuse_sketch_aligned_vertically(skipped)
        return
    if ctor == 'AlignedLongitudinally':
        _aidl._refuse_sketch_aligned_longitudinally(skipped)
        return
    if ctor == 'CenteredLongitudinally':
        _aidl._refuse_sketch_centered_longitudinally(skipped)
        return
    if ctor == 'CenteredWith':
        _aidl._refuse_sketch_centered_with(skipped)
        return
    if ctor == 'LongitudinallyCentered':
        _aidl._refuse_sketch_longitudinally_centered(skipped)
        return
    if ctor == 'LongitudinallyAligned':
        _aidl._refuse_sketch_longitudinally_aligned(skipped)
        return
    if ctor == 'HorizontallyInside':
        _aidl._refuse_sketch_horizontally_inside(skipped)
        return
    if ctor == 'VerticallyInside':
        _aidl._refuse_sketch_vertically_inside(skipped)
        return
    if ctor == 'LongitudinallyInside':
        _aidl._refuse_sketch_longitudinally_inside(skipped)
        return
    if ctor == 'HorizontallyContains':
        _aidl._refuse_sketch_horizontally_contains(skipped)
        return
    if ctor == 'VerticallyContains':
        _aidl._refuse_sketch_vertically_contains(skipped)
        return
    if ctor == 'LongitudinallyContains':
        _aidl._refuse_sketch_longitudinally_contains(skipped)
        return
    if ctor in _aidl._COMPOSITIONAL_CTORS and ctor not in _aidl._SOLVE_CTORS:
        skipped.append(
            f'{ctor} is emit-only this slice (no residual; not solved)'
        )
        return
    if ctor not in _aidl._SOLVE_CTORS:
        skipped.append(_aidl._unknown_constructor_skip(ctor))
        return
    try:
        if ctor == 'Length':
            _aidl._apply_sketch_length(sketch, names, args, skipped)
        elif ctor == 'Angle':
            _aidl._apply_sketch_angle(sketch, names, args, skipped)
        elif ctor == 'Fixed':
            _aidl._apply_sketch_fixed(sketch, names, args, skipped)
        elif ctor == 'Distance':
            _aidl._apply_sketch_distance(sketch, names, args, skipped)
        elif ctor == 'Concentric':
            _aidl._apply_sketch_concentric(sketch, names, args, skipped)
        elif ctor == 'Radius':
            _aidl._apply_sketch_radius(sketch, names, args, skipped)
        elif ctor == 'OnCurve':
            _aidl._apply_sketch_on_curve(sketch, names, args, skipped)
        elif ctor == 'PointOn':
            _aidl._apply_sketch_on_curve(
                sketch, names, args, skipped, ctor='PointOn',
            )
        elif ctor == 'Horizontal':
            _aidl._apply_sketch_horizontal(sketch, names, args, skipped)
        elif ctor == 'Vertical':
            _aidl._apply_sketch_vertical(sketch, names, args, skipped)
        elif ctor == 'Coincident':
            _aidl._apply_sketch_coincident(sketch, names, args, skipped)
        elif ctor == 'Parallel':
            _aidl._apply_sketch_parallel(sketch, names, args, skipped)
        elif ctor == 'Perpendicular':
            _aidl._apply_sketch_perpendicular(sketch, names, args, skipped)
        elif ctor == 'Equal':
            _aidl._apply_sketch_equal(sketch, names, args, skipped)
        elif ctor == 'EqualLength':
            _aidl._apply_sketch_equal(
                sketch, names, args, skipped, ctor='EqualLength',
            )
        elif ctor == 'EqualRadius':
            _aidl._apply_sketch_equal(
                sketch, names, args, skipped, ctor='EqualRadius',
            )
        elif ctor == 'EqualAngle':
            _aidl._apply_sketch_equal_angle(sketch, names, args, skipped)
        elif ctor == 'EqualPointLineDistance':
            _aidl._apply_sketch_equal_point_line_distance(
                sketch, names, args, skipped,
            )
        elif ctor == 'LengthRatio':
            _aidl._apply_sketch_length_ratio(sketch, names, args, skipped)
        elif ctor == 'LengthDifference':
            _aidl._apply_sketch_length_difference(sketch, names, args, skipped)
        elif ctor == 'AtMidpoint':
            _aidl._apply_sketch_at_midpoint(sketch, names, args, skipped)
        elif ctor == 'Symmetric':
            _aidl._apply_sketch_symmetric(sketch, names, args, skipped)
        elif ctor == 'Tangent':
            _aidl._apply_sketch_tangent(sketch, names, args, skipped)
        elif ctor == 'Diameter':
            _aidl._apply_sketch_diameter(sketch, names, args, skipped)
        elif ctor == 'Equation':
            _aidl._apply_equation(sketch, names, args, skipped)
        elif ctor == 'HorizontallySymmetric':
            _aidl._apply_sketch_horizontally_symmetric(sketch, names, args, skipped)
        elif ctor == 'VerticallySymmetric':
            _aidl._apply_sketch_vertically_symmetric(sketch, names, args, skipped)
        elif ctor == 'Orthogonal':
            _aidl._apply_sketch_orthogonal(sketch, names, args, skipped)
        elif ctor == 'Above':
            _aidl._apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.above,
            )
        elif ctor == 'LeftOf':
            _aidl._apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.left_of,
            )
        elif ctor == 'Taller':
            _aidl._apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.taller,
            )
        elif ctor == 'Inside':
            _aidl._apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.inside,
            )
        elif ctor == 'Centered':
            _aidl._apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.centered,
            )
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')


def _apply_sketch_compositional(sketch: _aidl.Sketch, names: dict, args: list,
                                skipped: list[str], ctor: str, method) -> None:
    """Two-operand sketch hinge / equality.

    Above / LeftOf accept an optional authored length as a
    min-gap. Taller / Inside accept an optional authored length
    as a min size-delta / nest clearance. Two-arg stays the
    flush hinge — the length is never invented. Centered
    refuses a third argument (AIDL planar equality, no size).
    Mixed / line-circle Above / LeftOf, mixed / point Taller,
    line-line Inside, and mixed / point Centered refuse when
    the geometry kinds do not match a residual (no AABB invent).
    """
    left = names[_aidl._as_name(args[0])]
    right = names[_aidl._as_name(args[1])]
    reason = _aidl._sketch_kind_refuse(ctor, left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) < 3:
        sketch.constrain(method(left, right))
        return
    if ctor not in _aidl._SKETCH_MIN_GAP_CTORS:
        skipped.append(
            f'sketch {ctor} has no size-distance '
            f'(third argument is not invented)'
        )
        return
    kind = {
        'Above': 'sketch min-gap',
        'LeftOf': 'sketch min-gap',
        'Taller': 'sketch size-delta',
        'Inside': 'sketch clearance',
    }.get(ctor, 'sketch length')
    gap, ok = _aidl._optional_ctor_length(ctor, args, skipped, kind=kind)
    if not ok:
        return
    if gap is None:
        sketch.constrain(method(left, right))
        return
    sketch.constrain(method(left, right, gap))


def _apply_sketch_parallel(sketch: _aidl.Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """Two-line Parallel residual, or honest refuse.

    Construction wrappers unwrap. Mixed / point / circle Parallel
    is not a residual — do not invent AABB. A third argument is
    refused (Parallel has no offset).
    """
    if len(args) < 2:
        skipped.append(
            'solve_aidl could not apply Parallel: need two operands'
        )
        return
    left = names[_aidl._as_name(args[0])]
    right = names[_aidl._as_name(args[1])]
    reason = _aidl._sketch_kind_refuse('Parallel', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Parallel has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.parallel(left, right))
