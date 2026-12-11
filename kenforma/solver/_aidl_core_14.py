"""Extracted helper module `_aidl_core_14` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _apply_assembly_constraint(assembly, names, constraint: dict,
                               skipped: list[str]) -> None:
    """Above / LeftOf / InFront / Behind / Below / RightOf / AbuttingRight / OnRight / AbuttingTop / OnTop / Atop / AbuttingFront / OnFront / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack / Taller / Wider / Shorter / Narrower / Deeper / Shallower / Inside / Contains / Centered / HorizontallyCentered / HorizontallyAligned / CenteredHorizontally / VerticallyCentered / VerticallyAligned / CenteredVertically / AlignedHorizontally / AlignedVertically / AlignedLongitudinally / CenteredLongitudinally / CenteredWith / LongitudinallyCentered / LongitudinallyAligned / HorizontallyInside / VerticallyInside / LongitudinallyInside / HorizontallyContains / VerticallyContains / LongitudinallyContains.

    Behind is inverse InFront (same ``+Y``/``-Y``, swapped
    plus-side). Below is inverse Above (same ``+Z``/``-Z``,
    swapped plus-side). RightOf is inverse LeftOf (same
    ``+X``/``-X``, swapped plus-side). AbuttingRight is
    AIDL Abutting+ horizontal (same ``+X``/``-X`` and
    plus-side as RightOf). OnRight is AIDL's
    Abutting+ horizontal alias of AbuttingRight (same
    ``+X``/``-X`` and plus-side as RightOf). AbuttingTop is
    AIDL Abutting+ vertical (same ``+Z``/``-Z`` and
    plus-side as Above). OnTop is AIDL's
    Abutting+ vertical alias of AbuttingTop (same
    ``+Z``/``-Z`` and plus-side as Above).     Atop is
    AIDL's third Abutting+ vertical alias of
    AbuttingTop (same ``+Z``/``-Z`` and plus-side
    as Above).
    AbuttingFront is
    AIDL Abutting+ longitudinal (same ``+Y``/``-Y`` and
    plus-side as InFront). OnFront is AIDL's
    Abutting+ longitudinal alias of AbuttingFront (same
    ``+Y``/``-Y`` and plus-side as InFront).
    The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
    ToTheRightOf is
    AIDL Beyond+ horizontal (same ``+X``/``-X`` and
    plus-side as RightOf). FullyRightOf is AIDL's
    Beyond+ horizontal alias of ToTheRightOf (same
    ``+X``/``-X`` and plus-side as RightOf). ToTheLeftOf
    is AIDL Beyond- horizontal (same ``+X``/``-X`` and
    plus-side as LeftOf). FullyLeftOf is AIDL's
    Beyond- horizontal alias of ToTheLeftOf (same
    ``+X``/``-X`` and plus-side as LeftOf).     FullyAbove
    is AIDL's Beyond- vertical alias of Above (same
    ``+Z``/``-Z`` and plus-side as Above). FullyInFront
    is AIDL's Beyond- longitudinal alias of InFront (same
    ``+Y``/``-Y`` and plus-side as InFront). FullyBelow
    is AIDL's Beyond- vertical alias of Below (same
    ``+Z``/``-Z`` and plus-side as Below). FullyBehind
    is AIDL's Beyond+ longitudinal alias of Behind (same
    ``+Y``/``-Y`` and plus-side as Behind). RightAligned
    is AIDL Aligned+ horizontal (same-side ``+X``/``+X``).
    AtRight is AIDL's Aligned+ horizontal alias of
    RightAligned (same-side ``+X``/``+X``).
    LeftAligned is AIDL Aligned- horizontal
    (same-side ``-X``/``-X``). AtLeft is AIDL's
    Aligned- horizontal alias of LeftAligned
    (same-side ``-X``/``-X``). TopAligned is AIDL
    Aligned+ vertical (same-side ``+Z``/``+Z``).
    AtTop is AIDL's Aligned+ vertical alias of
    TopAligned (same-side ``+Z``/``+Z``).
    BottomAligned is AIDL Aligned- vertical
    (same-side ``-Z``/``-Z``).
    AtBottom is AIDL's Aligned- vertical alias of
    BottomAligned (same-side ``-Z``/``-Z``).
    FrontAligned is AIDL Aligned+ depth
    (same-side ``+Y``/``+Y``).
    AtFront is AIDL's Aligned+ depth alias of
    FrontAligned (same-side ``+Y``/``+Y``).
    BackAligned is AIDL Aligned- depth
    (same-side ``-Y``/``-Y``).
    AtBack is AIDL's Aligned- depth alias of
    BackAligned (same-side ``-Y``/``-Y``).
    Shorter is inverse
    Taller (same ``-Z``/``+Z``, swapped operands). Narrower
    is inverse Wider (same ``-X``/``+X``, swapped operands).
    Deeper is longitudinal size (same ``-Y``/``+Y``).
    Shallower is inverse Deeper (same ``-Y``/``+Y``,
    swapped operands). Contains is inverse Inside (same
    ``±X``/``±Z``, swapped operands).
    Width / Height / Depth refuse (no authored AABB size).
    Higher refuses (AIDL Further+ vertical bbox-center
    compare; not Above placement and not Taller size).
    Lower refuses (AIDL Further- vertical bbox-center
    compare; not Below placement and not Shorter size).
    FurtherForward refuses (AIDL Further+ longitudinal
    bbox-center compare; not InFront placement and not
    Deeper size).
    FurtherBackward refuses (AIDL Further- longitudinal
    bbox-center compare; not Behind placement and not
    Shallower size).
    ForwardOf refuses (AIDL Further+ longitudinal
    alias of FurtherForward; not InFront placement and
    not Deeper size).
    BackwardOf refuses (AIDL Further- longitudinal
    alias of FurtherBackward; not Behind placement and
    not Shallower size).
    Parallel refuses (sketch two-line residual, not
    mate_parallel; no AABB invent).
    Perpendicular refuses (sketch two-line residual, not
    mate_perpendicular; no AABB invent).
    Horizontal refuses (sketch one-line residual, not a
    mate; no AABB invent).
    Vertical refuses (sketch one-line residual, not a
    mate; no AABB invent).
    Symmetric refuses (sketch two-point residual, not a
    mate; no AABB invent).
    Tangent refuses (sketch circle–line / circle–circle
    residual, not a mate; no AABB invent).
    Diameter refuses (sketch unary circle residual, not a
    mate; no AABB invent). Hole-child Diameter is that
    Solid residual, not a mate.
    Length refuses (sketch unary line residual, not a
    mate; no AABB invent).
    Equal refuses (sketch two-line residual, not a
    mate; no AABB invent).
    EqualLength refuses (sketch two-line residual, not a
    mate; no AABB invent).
    EqualRadius refuses (sketch two-circle residual, not a
    mate; no AABB invent).
    EqualAngle refuses (sketch four-line residual, not a
    mate; no AABB invent).
    EqualPointLineDistance refuses (sketch two
    point–line residual, not a mate; no AABB invent).
    LengthRatio refuses (sketch two-line residual, not a
    mate; no AABB invent).
    LengthDifference refuses (sketch two-line residual, not a
    mate; no AABB invent).
    Equation refuses (sketch two-point Distance
    residual, not a mate; no AABB invent).
    HorizontallySymmetric refuses (sketch two-point
    residual, not a mate; no AABB invent).
    VerticallySymmetric refuses (sketch two-point
    residual, not a mate; no AABB invent).
    Orthogonal refuses (sketch two-line residual, not a
    mate; no AABB invent).
    Coincident refuses (sketch two-point / point-on-curve)
    residual, not a mate; no AABB invent).
    AtMidpoint refuses (sketch point-on-line-midpoint
    residual, not a mate; no AABB invent).
    Angle refuses (sketch unary-line / two-line
    residual, not a mate; no AABB invent).
    Fixed refuses (sketch unary-point residual, not a
    mate; no AABB invent).
    Distance refuses (sketch two-point residual, not a
    mate; no AABB invent).
    Concentric refuses (sketch two-circle centre
    coincidence, not a mate; no AABB invent).
    Radius refuses (sketch unary circle / arc
    residual, not a mate; no AABB invent).
    OnCurve / PointOn refuses (sketch
    point-on-curve residual, not a mate; no
    AABB invent).
    HorizontallyCentered is one-axis ``+X`` midplane
    (a third argument is refused).
    HorizontallyAligned is AIDL's Aligned horizontal
    midplane alias of HorizontallyCentered (same ``+X``;
    a third argument is refused).
    CenteredHorizontally is AIDL's Centered horizontal
    midplane alias of HorizontallyCentered (same ``+X``;
    a third argument is refused).
    VerticallyCentered is one-axis ``+Y`` midplane
    (a third argument is refused).
    VerticallyAligned is AIDL's Aligned vertical
    midplane alias of VerticallyCentered (same ``+Y``;
    a third argument is refused).
    CenteredVertically is AIDL's Centered vertical
    midplane alias of VerticallyCentered (same ``+Y``;
    a third argument is refused).
    AlignedHorizontally is AIDL's Aligned horizontal
    midplane word-order alias of HorizontallyAligned
    (same ``+X`` as HorizontallyCentered; a third
    argument is refused).
    AlignedVertically is AIDL's Aligned vertical
    midplane word-order alias of VerticallyAligned
    (same ``+Y`` as VerticallyCentered; a third
    argument is refused).
    AlignedLongitudinally is AIDL's Aligned longitudinal
    midplane word-order alias of LongitudinallyAligned
    (same ``+Z`` as LongitudinallyCentered; a third
    argument is refused).
    CenteredLongitudinally is AIDL's Centered longitudinal
    midplane alias of LongitudinallyCentered
    (same ``+Z`` as LongitudinallyCentered; a third
    argument is refused).
    CenteredWith is AIDL's Centered planar combo
    alias of Centered
    (same ``+X``/``+Z`` as Centered; a third
    argument is refused).
    LongitudinallyCentered is one-axis ``+Z`` midplane
    (a third argument is refused).
    LongitudinallyAligned is AIDL's Aligned longitudinal
    midplane alias of LongitudinallyCentered (same ``+Z``;
    a third argument is refused).
    HorizontallyInside is one-axis ``±X`` nest
    (two-arg flush; authored third-arg nest clearance).
    VerticallyInside is one-axis ``±Y`` nest
    (two-arg flush; authored third-arg nest clearance).
    LongitudinallyInside is one-axis ``±Z`` nest
    (two-arg flush; authored third-arg nest clearance).
    HorizontallyContains is inverse HorizontallyInside
    (same ``±X`` nest, swapped operands).
    VerticallyContains is inverse VerticallyInside
    (same ``±Y`` nest, swapped operands).
    LongitudinallyContains is inverse LongitudinallyInside
    (same ``±Z`` nest, swapped operands).
    """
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
    if ctor == 'Parallel':
        _aidl._refuse_assembly_parallel(skipped)
        return
    if ctor == 'Perpendicular':
        _aidl._refuse_assembly_perpendicular(skipped)
        return
    if ctor == 'Horizontal':
        _aidl._refuse_assembly_horizontal(skipped)
        return
    if ctor == 'Vertical':
        _aidl._refuse_assembly_vertical(skipped)
        return
    if ctor == 'Symmetric':
        _aidl._refuse_assembly_symmetric(skipped)
        return
    if ctor == 'Tangent':
        _aidl._refuse_assembly_tangent(skipped)
        return
    if ctor == 'Diameter':
        _aidl._refuse_assembly_diameter(skipped)
        return
    if ctor == 'Length':
        _aidl._refuse_assembly_length(skipped)
        return
    if ctor == 'Equal':
        _aidl._refuse_assembly_equal(skipped)
        return
    if ctor == 'EqualLength':
        _aidl._refuse_assembly_equal_length(skipped)
        return
    if ctor == 'EqualRadius':
        _aidl._refuse_assembly_equal_radius(skipped)
        return
    if ctor == 'EqualAngle':
        _aidl._refuse_assembly_equal_angle(skipped)
        return
    if ctor == 'EqualPointLineDistance':
        _aidl._refuse_assembly_equal_point_line_distance(skipped)
        return
    if ctor == 'LengthRatio':
        _aidl._refuse_assembly_length_ratio(skipped)
        return
    if ctor == 'LengthDifference':
        _aidl._refuse_assembly_length_difference(skipped)
        return
    if ctor == 'Equation':
        _aidl._refuse_assembly_equation(skipped)
        return
    if ctor == 'HorizontallySymmetric':
        _aidl._refuse_assembly_horizontally_symmetric(skipped)
        return
    if ctor == 'VerticallySymmetric':
        _aidl._refuse_assembly_vertically_symmetric(skipped)
        return
    if ctor == 'Orthogonal':
        _aidl._refuse_assembly_orthogonal(skipped)
        return
    if ctor == 'Coincident':
        _aidl._refuse_assembly_coincident(skipped)
        return
    if ctor == 'AtMidpoint':
        _aidl._refuse_assembly_at_midpoint(skipped)
        return
    if ctor == 'Angle':
        _aidl._refuse_assembly_angle(skipped)
        return
    if ctor == 'Fixed':
        _aidl._refuse_assembly_fixed(skipped)
        return
    if ctor == 'Distance':
        _aidl._refuse_assembly_distance(skipped)
        return
    if ctor == 'Concentric':
        _aidl._refuse_assembly_concentric(skipped)
        return
    if ctor == 'Radius':
        _aidl._refuse_assembly_radius(skipped)
        return
    if ctor == 'OnCurve':
        _aidl._refuse_assembly_on_curve(skipped)
        return
    if ctor == 'PointOn':
        _aidl._refuse_assembly_point_on(skipped)
        return
    if (
        ctor in _aidl._SPAN_CONSUME
        or ctor in ('Inside', 'Contains', 'Centered', 'CenteredWith')
        or ctor in _aidl._AXIS_CENTERED_CONSUME
        or ctor in _aidl._AXIS_INSIDE_CONSUME
    ):
        _aidl._apply_assembly_size(assembly, names, ctor, args, skipped)
        return
    spec = _aidl._placement_consume_spec(ctor)
    if spec is None:
        if ctor in _aidl._COMPOSITIONAL_CTORS:
            skipped.append(
                f'{ctor} is emit-only this slice (no residual; not solved)'
            )
            return
        skipped.append(_aidl._unknown_constructor_skip(ctor))
        return
    if len(args) < 2:
        skipped.append(
            f'solve_aidl could not apply {ctor}: need two operands'
        )
        return
    try:
        left_name = _aidl._as_name(args[0])
        right_name = _aidl._as_name(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')
        return
    if left_name not in names or right_name not in names:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'unknown instance {left_name!r} or {right_name!r}'
        )
        return
    plus_face, minus_face, plus_side = spec
    left_inst = names[left_name]
    right_inst = names[right_name]
    if plus_side == 'right':
        entity_a = right_inst.face(plus_face)
        entity_b = left_inst.face(minus_face)
    else:
        entity_a = left_inst.face(plus_face)
        entity_b = right_inst.face(minus_face)
    gap, ok = _aidl._optional_ctor_length(ctor, args, skipped, kind='placement')
    if not ok:
        return
    name = f'aidl_{ctor}_{left_name}_{right_name}'
    if gap is None:
        assembly.mate_coincident(entity_a, entity_b, name=name)
        return
    assembly.mate_distance(entity_a, entity_b, distance=gap, name=name)
