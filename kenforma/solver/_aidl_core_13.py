"""Extracted helper module `_aidl_core_13` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def _refuse_sketch_horizontally_aligned(skipped: list[str]) -> None:
    """Sketch HorizontallyAligned has no residual — alias of HorizontallyCentered."""
    skipped.append(
        'sketch HorizontallyAligned is not a residual '
        '(HorizontallyAligned is assembly Aligned horizontal '
        'midplane alias of HorizontallyCentered; no AABB invent)'
    )


def _refuse_sketch_centered_horizontally(skipped: list[str]) -> None:
    """Sketch CenteredHorizontally has no residual — alias of HorizontallyCentered."""
    skipped.append(
        'sketch CenteredHorizontally is not a residual '
        '(CenteredHorizontally is assembly Centered horizontal '
        'midplane alias of HorizontallyCentered; no AABB invent)'
    )


def _refuse_sketch_vertically_centered(skipped: list[str]) -> None:
    """Sketch VerticallyCentered has no residual — one-axis assembly midplane."""
    skipped.append(
        'sketch VerticallyCentered is not a residual '
        '(VerticallyCentered is assembly one-axis +Y midplane; '
        'no AABB invent)'
    )


def _refuse_sketch_vertically_aligned(skipped: list[str]) -> None:
    """Sketch VerticallyAligned has no residual — alias of VerticallyCentered."""
    skipped.append(
        'sketch VerticallyAligned is not a residual '
        '(VerticallyAligned is assembly Aligned vertical '
        'midplane alias of VerticallyCentered; no AABB invent)'
    )


def _refuse_sketch_centered_vertically(skipped: list[str]) -> None:
    """Sketch CenteredVertically has no residual — alias of VerticallyCentered."""
    skipped.append(
        'sketch CenteredVertically is not a residual '
        '(CenteredVertically is assembly Centered vertical '
        'midplane alias of VerticallyCentered; no AABB invent)'
    )


def _refuse_sketch_aligned_horizontally(skipped: list[str]) -> None:
    """Sketch AlignedHorizontally has no residual — word-order alias of HorizontallyAligned."""
    skipped.append(
        'sketch AlignedHorizontally is not a residual '
        '(AlignedHorizontally is assembly Aligned horizontal '
        'midplane word-order alias of HorizontallyAligned; no AABB invent)'
    )


def _refuse_sketch_aligned_vertically(skipped: list[str]) -> None:
    """Sketch AlignedVertically has no residual — word-order alias of VerticallyAligned."""
    skipped.append(
        'sketch AlignedVertically is not a residual '
        '(AlignedVertically is assembly Aligned vertical '
        'midplane word-order alias of VerticallyAligned; no AABB invent)'
    )


def _refuse_sketch_aligned_longitudinally(skipped: list[str]) -> None:
    """Sketch AlignedLongitudinally has no residual — word-order alias of LongitudinallyAligned."""
    skipped.append(
        'sketch AlignedLongitudinally is not a residual '
        '(AlignedLongitudinally is assembly Aligned longitudinal '
        'midplane word-order alias of LongitudinallyAligned; no AABB invent)'
    )


def _refuse_sketch_centered_longitudinally(skipped: list[str]) -> None:
    """Sketch CenteredLongitudinally has no residual — alias of LongitudinallyCentered."""
    skipped.append(
        'sketch CenteredLongitudinally is not a residual '
        '(CenteredLongitudinally is assembly Centered longitudinal '
        'midplane alias of LongitudinallyCentered; no AABB invent)'
    )


def _refuse_sketch_centered_with(skipped: list[str]) -> None:
    """Sketch CenteredWith has no distinct residual — alias of Centered."""
    skipped.append(
        'sketch CenteredWith is not a residual '
        '(CenteredWith is assembly Centered planar combo '
        'alias of Centered; no AABB invent)'
    )


def _refuse_sketch_longitudinally_centered(skipped: list[str]) -> None:
    """Sketch LongitudinallyCentered has no residual — one-axis assembly midplane."""
    skipped.append(
        'sketch LongitudinallyCentered is not a residual '
        '(LongitudinallyCentered is assembly one-axis +Z midplane; '
        'no AABB invent)'
    )


def _refuse_sketch_longitudinally_aligned(skipped: list[str]) -> None:
    """Sketch LongitudinallyAligned has no residual — alias of LongitudinallyCentered."""
    skipped.append(
        'sketch LongitudinallyAligned is not a residual '
        '(LongitudinallyAligned is assembly Aligned longitudinal '
        'midplane alias of LongitudinallyCentered; no AABB invent)'
    )


def _refuse_sketch_horizontally_inside(skipped: list[str]) -> None:
    """Sketch HorizontallyInside has no residual — one-axis assembly nest."""
    skipped.append(
        'sketch HorizontallyInside is not a residual '
        '(HorizontallyInside is assembly one-axis ±X nest; '
        'no AABB invent)'
    )


def _refuse_sketch_vertically_inside(skipped: list[str]) -> None:
    """Sketch VerticallyInside has no residual — one-axis assembly nest."""
    skipped.append(
        'sketch VerticallyInside is not a residual '
        '(VerticallyInside is assembly one-axis ±Y nest; '
        'no AABB invent)'
    )


def _refuse_sketch_longitudinally_inside(skipped: list[str]) -> None:
    """Sketch LongitudinallyInside has no residual — one-axis assembly nest."""
    skipped.append(
        'sketch LongitudinallyInside is not a residual '
        '(LongitudinallyInside is assembly one-axis ±Z nest; '
        'no AABB invent)'
    )


def _refuse_sketch_horizontally_contains(skipped: list[str]) -> None:
    """Sketch HorizontallyContains has no residual — one-axis nest inverse."""
    skipped.append(
        'sketch HorizontallyContains is not a residual '
        '(HorizontallyContains is assembly one-axis ±X nest '
        'inverse HorizontallyInside; no AABB invent)'
    )


def _refuse_sketch_vertically_contains(skipped: list[str]) -> None:
    """Sketch VerticallyContains has no residual — one-axis nest inverse."""
    skipped.append(
        'sketch VerticallyContains is not a residual '
        '(VerticallyContains is assembly one-axis ±Y nest '
        'inverse VerticallyInside; no AABB invent)'
    )


def _refuse_sketch_longitudinally_contains(skipped: list[str]) -> None:
    """Sketch LongitudinallyContains has no residual — one-axis nest inverse."""
    skipped.append(
        'sketch LongitudinallyContains is not a residual '
        '(LongitudinallyContains is assembly one-axis ±Z nest '
        'inverse LongitudinallyInside; no AABB invent)'
    )


def _refuse_fix_size_constraints(constraints, skipped: list[str]) -> None:
    """Honest refuse of unary Width / Height / Depth on a node."""
    for constraint in constraints or []:
        ctor = constraint.get('ctor') or ''
        if ctor in _aidl._AIDL_FIX_SIZE_CTORS:
            _aidl._refuse_aidl_fix_size(ctor, skipped)
        elif ctor == 'Higher':
            _aidl._refuse_higher(skipped)
        elif ctor == 'Lower':
            _aidl._refuse_lower(skipped)
        elif ctor == 'FurtherForward':
            _aidl._refuse_further_forward(skipped)
        elif ctor == 'FurtherBackward':
            _aidl._refuse_further_backward(skipped)
        elif ctor == 'ForwardOf':
            _aidl._refuse_forward_of(skipped)
        elif ctor == 'BackwardOf':
            _aidl._refuse_backward_of(skipped)
