"""Extracted helper module `_aidl_core_11` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _apply_assembly_size(assembly, names, ctor: str, args: list,
                         skipped: list[str]) -> None:
    """Taller / Wider / Shorter / Narrower / Deeper / Shallower / Inside / Contains / Centered / HorizontallyCentered / HorizontallyAligned / CenteredHorizontally / VerticallyCentered / VerticallyAligned / CenteredVertically / AlignedHorizontally / AlignedVertically / AlignedLongitudinally / CenteredLongitudinally / CenteredWith / LongitudinallyCentered / LongitudinallyAligned / HorizontallyInside / VerticallyInside / LongitudinallyInside / HorizontallyContains / VerticallyContains / LongitudinallyContains → named assembly mates.

    Taller / Wider / Deeper: two-arg is the shared minus-face coincident
    (plus-face gap is not invented). An authored third-arg length
    is the plus-face size-delta (``mate_distance`` on ``+Z`` /
    ``+X`` / ``+Y``). Shorter is inverse Taller (same ``-Z``/``+Z``,
    swapped operands). Narrower is inverse Wider (same
    ``-X``/``+X``, swapped operands). Deeper is longitudinal
    (same ``-Y``/``+Y``). Shallower is inverse Deeper (same
    ``-Y``/``+Y``, swapped operands). Paper AIDL Taller / Wider /
    Shorter / Narrower / Deeper / Shallower are
    two-ref (``has_val=False``) — Kenforma carries the authored
    Quantity only.

    Inside: two-arg is the flush planar ``HINGE`` nest. An
    authored third-arg length is one nest clearance on all
    four hinges (``offset = −clearance``). Differing per-face
    offsets are not collapsed into a min / AABB. Contains is
    inverse Inside (same ``±X``/``±Z``, swapped operands).
    Centered stays two-arg ``MIDPLANE`` on ``+X`` / ``+Z``.
    HorizontallyCentered is the one-axis ``+X`` midplane.
    HorizontallyAligned is AIDL's Aligned horizontal
    midplane alias of HorizontallyCentered (same ``+X``).
    CenteredHorizontally is AIDL's Centered horizontal
    midplane alias of HorizontallyCentered (same ``+X``).
    VerticallyCentered is the one-axis ``+Y`` midplane.
    VerticallyAligned is AIDL's Aligned vertical
    midplane alias of VerticallyCentered (same ``+Y``).
    CenteredVertically is AIDL's Centered vertical
    midplane alias of VerticallyCentered (same ``+Y``).
    AlignedHorizontally is AIDL's Aligned horizontal
    midplane word-order alias of HorizontallyAligned
    (same ``+X`` as HorizontallyCentered).
    AlignedVertically is AIDL's Aligned vertical
    midplane word-order alias of VerticallyAligned
    (same ``+Y`` as VerticallyCentered).
    AlignedLongitudinally is AIDL's Aligned longitudinal
    midplane word-order alias of LongitudinallyAligned
    (same ``+Z`` as LongitudinallyCentered).
    CenteredLongitudinally is AIDL's Centered longitudinal
    midplane alias of LongitudinallyCentered
    (same ``+Z`` as LongitudinallyCentered).
    CenteredWith is AIDL's Centered planar combo
    alias of Centered
    (same ``+X``/``+Z`` as Centered).
    LongitudinallyCentered is the one-axis ``+Z`` midplane.
    LongitudinallyAligned is AIDL's Aligned longitudinal
    midplane alias of LongitudinallyCentered (same ``+Z``).
    A third argument on any of these is refused.
    HorizontallyInside is the one-axis ``±X`` nest
    (two-arg flush; an authored third length is nest
    clearance on both X hinges — Z is not invented).
    VerticallyInside is the one-axis ``±Y`` nest
    (two-arg flush; an authored third length is nest
    clearance on both Y hinges — X and Z are not invented).
    LongitudinallyInside is the one-axis ``±Z`` nest
    (two-arg flush; an authored third length is nest
    clearance on both Z hinges — X and Y are not invented).
    HorizontallyContains is inverse HorizontallyInside
    (same ``±X`` hinges, swapped operands).
    VerticallyContains is inverse VerticallyInside
    (same ``±Y`` hinges, swapped operands).
    LongitudinallyContains is inverse LongitudinallyInside
    (same ``±Z`` hinges, swapped operands).
    """
    if ctor in ('Centered', 'CenteredWith') or ctor in _aidl._AXIS_CENTERED_CONSUME:
        if len(args) > 2:
            skipped.append(
                f'{ctor} has no size / nest-clearance argument '
                f'(plus-face gap is not invented)'
            )
            return
        pair = _aidl._assembly_operand_pair(ctor, args, names, skipped)
        if pair is None:
            return
        left_inst, right_inst = pair
        left_name = left_inst.name
        right_name = right_inst.name
        faces = _aidl._AXIS_CENTERED_CONSUME.get(ctor, _aidl._CENTERED_FACES)
        for face in faces:
            assembly.mate_midplane(
                left_inst.face(face), right_inst.face(face),
                name=f'aidl_{ctor}_{left_name}_{right_name}_{face}',
            )
        return
    if ctor in ('Inside', 'Contains') or ctor in _aidl._AXIS_INSIDE_CONSUME:
        gap, ok = _aidl._optional_ctor_length(
            ctor, args, skipped, kind='nest clearance',
        )
        if not ok:
            return
        pair = _aidl._assembly_operand_pair(ctor, args, names, skipped)
        if pair is None:
            return
        left_inst, right_inst = pair
        authored_left = left_inst.name
        authored_right = right_inst.name
        if ctor in _aidl._NEST_INVERSE:
            left_inst, right_inst = right_inst, left_inst
        # left sits inside right. Outer face is a; inner face is b.
        faces = _aidl._AXIS_INSIDE_CONSUME.get(ctor, _aidl._INSIDE_FACES)
        for face in faces:
            assembly.mate_hinge(
                right_inst.face(face), left_inst.face(face),
                name=f'aidl_{ctor}_{authored_left}_{authored_right}_{face}',
                clearance=gap,
            )
        return
    gap, ok = _aidl._optional_ctor_length(
        ctor, args, skipped, kind='plus-face size',
    )
    if not ok:
        return
    pair = _aidl._assembly_operand_pair(ctor, args, names, skipped)
    if pair is None:
        return
    left_inst, right_inst = pair
    authored_left = left_inst.name
    authored_right = right_inst.name
    if ctor in _aidl._SPAN_INVERSE:
        left_inst, right_inst = right_inst, left_inst
    minus = _aidl._SPAN_CONSUME[ctor]
    name = f'aidl_{ctor}_{authored_left}_{authored_right}'
    assembly.mate_coincident(
        left_inst.face(minus), right_inst.face(minus), name=name,
    )
    if gap is None:
        return
    plus = _aidl._SPAN_PLUS[ctor]
    assembly.mate_distance(
        right_inst.face(plus), left_inst.face(plus),
        distance=gap, name=f'{name}_plus',
    )


def _refuse_aidl_fix_size(ctor: str, skipped: list[str]) -> None:
    """AIDL Width / Height / Depth — Kenforma does not author AABB size."""
    skipped.append(
        f'{ctor} is an AIDL unary size ctor (has_val=True); '
        f'Kenforma does not author absolute Width/Height/Depth '
        f'(no AABB invent)'
    )


def _refuse_assembly_parallel(skipped: list[str]) -> None:
    """Assembly Parallel has no residual — Parallel is sketch two-line."""
    skipped.append(
        'Parallel is not an assembly residual '
        '(Parallel is a sketch two-line residual; '
        'not mate_parallel; no AABB invent)'
    )


def _refuse_assembly_perpendicular(skipped: list[str]) -> None:
    """Assembly Perpendicular has no residual — Perpendicular is sketch two-line."""
    skipped.append(
        'Perpendicular is not an assembly residual '
        '(Perpendicular is a sketch two-line residual; '
        'not mate_perpendicular; no AABB invent)'
    )


def _refuse_assembly_horizontal(skipped: list[str]) -> None:
    """Assembly Horizontal has no residual — Horizontal is sketch one-line."""
    skipped.append(
        'Horizontal is not an assembly residual '
        '(Horizontal is a sketch one-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_vertical(skipped: list[str]) -> None:
    """Assembly Vertical has no residual — Vertical is sketch one-line."""
    skipped.append(
        'Vertical is not an assembly residual '
        '(Vertical is a sketch one-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_symmetric(skipped: list[str]) -> None:
    """Assembly Symmetric has no residual — Symmetric is sketch two-point."""
    skipped.append(
        'Symmetric is not an assembly residual '
        '(Symmetric is a sketch two-point residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_tangent(skipped: list[str]) -> None:
    """Assembly Tangent has no residual — Tangent is sketch circle–line."""
    skipped.append(
        'Tangent is not an assembly residual '
        '(Tangent is a sketch circle-line / circle-circle residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_diameter(skipped: list[str]) -> None:
    """Assembly Diameter has no residual — Diameter is sketch unary circle."""
    skipped.append(
        'Diameter is not an assembly residual '
        '(Diameter is a sketch unary circle residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_length(skipped: list[str]) -> None:
    """Assembly Length has no residual — Length is sketch unary line."""
    skipped.append(
        'Length is not an assembly residual '
        '(Length is a sketch unary line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_equal(skipped: list[str]) -> None:
    """Assembly Equal has no residual — Equal is sketch two-line."""
    skipped.append(
        'Equal is not an assembly residual '
        '(Equal is a sketch two-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_equal_length(skipped: list[str]) -> None:
    """Assembly EqualLength has no residual — EqualLength is sketch two-line."""
    skipped.append(
        'EqualLength is not an assembly residual '
        '(EqualLength is a sketch two-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_equal_radius(skipped: list[str]) -> None:
    """Assembly EqualRadius has no residual — EqualRadius is sketch two-circle."""
    skipped.append(
        'EqualRadius is not an assembly residual '
        '(EqualRadius is a sketch two-circle residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_equal_angle(skipped: list[str]) -> None:
    """Assembly EqualAngle has no residual — EqualAngle is sketch four-line."""
    skipped.append(
        'EqualAngle is not an assembly residual '
        '(EqualAngle is a sketch four-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_equal_point_line_distance(skipped: list[str]) -> None:
    """Assembly EqualPointLineDistance has no residual — sketch two point–line."""
    skipped.append(
        'EqualPointLineDistance is not an assembly residual '
        '(EqualPointLineDistance is a sketch two point-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_length_ratio(skipped: list[str]) -> None:
    """Assembly LengthRatio has no residual — sketch two-line ratio."""
    skipped.append(
        'LengthRatio is not an assembly residual '
        '(LengthRatio is a sketch two-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_length_difference(skipped: list[str]) -> None:
    """Assembly LengthDifference has no residual — sketch two-line difference."""
    skipped.append(
        'LengthDifference is not an assembly residual '
        '(LengthDifference is a sketch two-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_equation(skipped: list[str]) -> None:
    """Assembly Equation has no residual — sketch two-point Distance."""
    skipped.append(
        'Equation is not an assembly residual '
        '(Equation is a sketch two-point Distance residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_horizontally_symmetric(skipped: list[str]) -> None:
    """Assembly HorizontallySymmetric has no residual — sketch two-point."""
    skipped.append(
        'HorizontallySymmetric is not an assembly residual '
        '(HorizontallySymmetric is a sketch two-point residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_vertically_symmetric(skipped: list[str]) -> None:
    """Assembly VerticallySymmetric has no residual — sketch two-point."""
    skipped.append(
        'VerticallySymmetric is not an assembly residual '
        '(VerticallySymmetric is a sketch two-point residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_orthogonal(skipped: list[str]) -> None:
    """Assembly Orthogonal has no residual — sketch two-line Perpendicular."""
    skipped.append(
        'Orthogonal is not an assembly residual '
        '(Orthogonal is a sketch two-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_coincident(skipped: list[str]) -> None:
    """Assembly Coincident has no residual — Coincident is sketch."""
    skipped.append(
        'Coincident is not an assembly residual '
        '(Coincident is a sketch two-point / point-on-curve residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_at_midpoint(skipped: list[str]) -> None:
    """Assembly AtMidpoint has no residual — AtMidpoint is sketch."""
    skipped.append(
        'AtMidpoint is not an assembly residual '
        '(AtMidpoint is a sketch point-on-line-midpoint residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_angle(skipped: list[str]) -> None:
    """Assembly Angle has no residual — Angle is sketch heading / two-line."""
    skipped.append(
        'Angle is not an assembly residual '
        '(Angle is a sketch unary-line / two-line residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_fixed(skipped: list[str]) -> None:
    """Assembly Fixed has no residual — Fixed is sketch unary-point."""
    skipped.append(
        'Fixed is not an assembly residual '
        '(Fixed is a sketch unary-point residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_distance(skipped: list[str]) -> None:
    """Assembly Distance has no residual — Distance is sketch two-point."""
    skipped.append(
        'Distance is not an assembly residual '
        '(Distance is a sketch two-point residual; '
        'not a mate; no AABB invent)'
    )
