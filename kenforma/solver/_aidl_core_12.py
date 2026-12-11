"""Extracted helper module `_aidl_core_12` (Wave 6A monolith burn-down)."""

from __future__ import annotations



def _refuse_assembly_concentric(skipped: list[str]) -> None:
    """Assembly Concentric has no residual — Concentric is sketch two-circle."""
    skipped.append(
        'Concentric is not an assembly residual '
        '(Concentric is a sketch two-circle centre coincidence; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_radius(skipped: list[str]) -> None:
    """Assembly Radius has no residual — Radius is sketch unary circle / arc."""
    skipped.append(
        'Radius is not an assembly residual '
        '(Radius is a sketch unary circle / arc residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_on_curve(skipped: list[str]) -> None:
    """Assembly OnCurve has no residual — OnCurve is sketch point-on-curve."""
    skipped.append(
        'OnCurve is not an assembly residual '
        '(OnCurve is a sketch point-on-curve residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_assembly_point_on(skipped: list[str]) -> None:
    """Assembly PointOn has no residual — PointOn aliases sketch OnCurve."""
    skipped.append(
        'PointOn is not an assembly residual '
        '(PointOn is a sketch point-on-curve residual; '
        'not a mate; no AABB invent)'
    )


def _refuse_higher(skipped: list[str]) -> None:
    """Higher has no residual — AIDL Further+ vertical bbox-center compare."""
    skipped.append(
        'Higher is not a residual '
        '(AIDL Further+ vertical bbox-center compare; '
        'not a placement hinge and not a size residual; no AABB invent)'
    )


def _refuse_lower(skipped: list[str]) -> None:
    """Lower has no residual — AIDL Further- vertical bbox-center compare."""
    skipped.append(
        'Lower is not a residual '
        '(AIDL Further- vertical bbox-center compare; '
        'not a placement hinge and not a size residual; no AABB invent)'
    )


def _refuse_further_forward(skipped: list[str]) -> None:
    """FurtherForward has no residual — AIDL Further+ longitudinal compare."""
    skipped.append(
        'FurtherForward is not a residual '
        '(AIDL Further+ longitudinal bbox-center compare; '
        'not a placement hinge and not a size residual; no AABB invent)'
    )


def _refuse_further_backward(skipped: list[str]) -> None:
    """FurtherBackward has no residual — AIDL Further- longitudinal compare."""
    skipped.append(
        'FurtherBackward is not a residual '
        '(AIDL Further- longitudinal bbox-center compare; '
        'not a placement hinge and not a size residual; no AABB invent)'
    )


def _refuse_forward_of(skipped: list[str]) -> None:
    """ForwardOf has no residual — AIDL Further+ longitudinal alias."""
    skipped.append(
        'ForwardOf is not a residual '
        '(AIDL Further+ longitudinal bbox-center compare; '
        'not a placement hinge and not a size residual; no AABB invent)'
    )


def _refuse_backward_of(skipped: list[str]) -> None:
    """BackwardOf has no residual — AIDL Further- longitudinal alias."""
    skipped.append(
        'BackwardOf is not a residual '
        '(AIDL Further- longitudinal bbox-center compare; '
        'not a placement hinge and not a size residual; no AABB invent)'
    )


def _refuse_sketch_infront(skipped: list[str]) -> None:
    """Sketch InFront has no residual — InFront is assembly longitudinal."""
    skipped.append(
        'sketch InFront is not a residual '
        '(InFront is assembly longitudinal +Y/−Y placement; no AABB invent)'
    )


def _refuse_sketch_behind(skipped: list[str]) -> None:
    """Sketch Behind has no residual — Behind is assembly InFront inverse."""
    skipped.append(
        'sketch Behind is not a residual '
        '(Behind is assembly InFront inverse; no AABB invent)'
    )


def _refuse_sketch_below(skipped: list[str]) -> None:
    """Sketch Below has no residual — Below is assembly Above inverse."""
    skipped.append(
        'sketch Below is not a residual '
        '(Below is assembly Above inverse; no AABB invent)'
    )


def _refuse_sketch_rightof(skipped: list[str]) -> None:
    """Sketch RightOf has no residual — RightOf is assembly LeftOf inverse."""
    skipped.append(
        'sketch RightOf is not a residual '
        '(RightOf is assembly LeftOf inverse; no AABB invent)'
    )


def _refuse_sketch_to_the_right_of(skipped: list[str]) -> None:
    """Sketch ToTheRightOf has no residual — assembly Beyond+ horizontal."""
    skipped.append(
        'sketch ToTheRightOf is not a residual '
        '(ToTheRightOf is assembly Beyond+ horizontal '
        '+X/−X placement; no AABB invent)'
    )


def _refuse_sketch_fully_right_of(skipped: list[str]) -> None:
    """Sketch FullyRightOf has no residual — Beyond+ alias of ToTheRightOf."""
    skipped.append(
        'sketch FullyRightOf is not a residual '
        '(FullyRightOf is assembly Beyond+ horizontal '
        'alias of ToTheRightOf; no AABB invent)'
    )


def _refuse_sketch_to_the_left_of(skipped: list[str]) -> None:
    """Sketch ToTheLeftOf has no residual — assembly Beyond- horizontal."""
    skipped.append(
        'sketch ToTheLeftOf is not a residual '
        '(ToTheLeftOf is assembly Beyond- horizontal '
        '+X/−X placement; no AABB invent)'
    )


def _refuse_sketch_fully_left_of(skipped: list[str]) -> None:
    """Sketch FullyLeftOf has no residual — Beyond- alias of ToTheLeftOf."""
    skipped.append(
        'sketch FullyLeftOf is not a residual '
        '(FullyLeftOf is assembly Beyond- horizontal '
        'alias of ToTheLeftOf; no AABB invent)'
    )


def _refuse_sketch_fully_above(skipped: list[str]) -> None:
    """Sketch FullyAbove has no residual — Beyond- alias of Above."""
    skipped.append(
        'sketch FullyAbove is not a residual '
        '(FullyAbove is assembly Beyond- vertical '
        'alias of Above; no AABB invent)'
    )


def _refuse_sketch_fully_in_front(skipped: list[str]) -> None:
    """Sketch FullyInFront has no residual — Beyond- alias of InFront."""
    skipped.append(
        'sketch FullyInFront is not a residual '
        '(FullyInFront is assembly Beyond- longitudinal '
        'alias of InFront; no AABB invent)'
    )


def _refuse_sketch_fully_below(skipped: list[str]) -> None:
    """Sketch FullyBelow has no residual — Beyond- alias of Below."""
    skipped.append(
        'sketch FullyBelow is not a residual '
        '(FullyBelow is assembly Beyond- vertical '
        'alias of Below; no AABB invent)'
    )


def _refuse_sketch_fully_behind(skipped: list[str]) -> None:
    """Sketch FullyBehind has no residual — Beyond+ alias of Behind."""
    skipped.append(
        'sketch FullyBehind is not a residual '
        '(FullyBehind is assembly Beyond+ longitudinal '
        'alias of Behind; no AABB invent)'
    )


def _refuse_sketch_right_aligned(skipped: list[str]) -> None:
    """Sketch RightAligned has no residual — Aligned+ horizontal."""
    skipped.append(
        'sketch RightAligned is not a residual '
        '(RightAligned is assembly Aligned+ horizontal '
        'same-side +X/+X; no AABB invent)'
    )


def _refuse_sketch_at_right(skipped: list[str]) -> None:
    """Sketch AtRight has no residual — Aligned+ alias of RightAligned."""
    skipped.append(
        'sketch AtRight is not a residual '
        '(AtRight is assembly Aligned+ horizontal '
        'same-side +X/+X alias; no AABB invent)'
    )


def _refuse_sketch_left_aligned(skipped: list[str]) -> None:
    """Sketch LeftAligned has no residual — Aligned- horizontal."""
    skipped.append(
        'sketch LeftAligned is not a residual '
        '(LeftAligned is assembly Aligned- horizontal '
        'same-side -X/-X; no AABB invent)'
    )


def _refuse_sketch_at_left(skipped: list[str]) -> None:
    """Sketch AtLeft has no residual — Aligned- alias of LeftAligned."""
    skipped.append(
        'sketch AtLeft is not a residual '
        '(AtLeft is assembly Aligned- horizontal '
        'same-side -X/-X alias; no AABB invent)'
    )


def _refuse_sketch_top_aligned(skipped: list[str]) -> None:
    """Sketch TopAligned has no residual — Aligned+ vertical."""
    skipped.append(
        'sketch TopAligned is not a residual '
        '(TopAligned is assembly Aligned+ vertical '
        'same-side +Z/+Z; no AABB invent)'
    )


def _refuse_sketch_at_top(skipped: list[str]) -> None:
    """Sketch AtTop has no residual — Aligned+ alias of TopAligned."""
    skipped.append(
        'sketch AtTop is not a residual '
        '(AtTop is assembly Aligned+ vertical '
        'same-side +Z/+Z alias; no AABB invent)'
    )


def _refuse_sketch_bottom_aligned(skipped: list[str]) -> None:
    """Sketch BottomAligned has no residual — Aligned- vertical."""
    skipped.append(
        'sketch BottomAligned is not a residual '
        '(BottomAligned is assembly Aligned- vertical '
        'same-side -Z/-Z; no AABB invent)'
    )


def _refuse_sketch_at_bottom(skipped: list[str]) -> None:
    """Sketch AtBottom has no residual — Aligned- alias of BottomAligned."""
    skipped.append(
        'sketch AtBottom is not a residual '
        '(AtBottom is assembly Aligned- vertical '
        'same-side -Z/-Z alias; no AABB invent)'
    )


def _refuse_sketch_front_aligned(skipped: list[str]) -> None:
    """Sketch FrontAligned has no residual — Aligned+ depth."""
    skipped.append(
        'sketch FrontAligned is not a residual '
        '(FrontAligned is assembly Aligned+ depth '
        'same-side +Y/+Y; no AABB invent)'
    )


def _refuse_sketch_at_front(skipped: list[str]) -> None:
    """Sketch AtFront has no residual — Aligned+ alias of FrontAligned."""
    skipped.append(
        'sketch AtFront is not a residual '
        '(AtFront is assembly Aligned+ depth '
        'same-side +Y/+Y alias; no AABB invent)'
    )


def _refuse_sketch_back_aligned(skipped: list[str]) -> None:
    """Sketch BackAligned has no residual — Aligned- depth."""
    skipped.append(
        'sketch BackAligned is not a residual '
        '(BackAligned is assembly Aligned- depth '
        'same-side -Y/-Y; no AABB invent)'
    )


def _refuse_sketch_at_back(skipped: list[str]) -> None:
    """Sketch AtBack has no residual — Aligned- alias of BackAligned."""
    skipped.append(
        'sketch AtBack is not a residual '
        '(AtBack is assembly Aligned- depth '
        'same-side -Y/-Y alias; no AABB invent)'
    )


def _refuse_sketch_shorter(skipped: list[str]) -> None:
    """Sketch Shorter has no residual — Shorter is assembly Taller inverse."""
    skipped.append(
        'sketch Shorter is not a residual '
        '(Shorter is assembly Taller inverse; no AABB invent)'
    )


def _refuse_sketch_wider(skipped: list[str]) -> None:
    """Sketch Wider has no residual — Wider is assembly horizontal size."""
    skipped.append(
        'sketch Wider is not a residual '
        '(Wider is assembly horizontal size; no AABB invent)'
    )


def _refuse_sketch_narrower(skipped: list[str]) -> None:
    """Sketch Narrower has no residual — Narrower is assembly Wider inverse."""
    skipped.append(
        'sketch Narrower is not a residual '
        '(Narrower is assembly Wider inverse; no AABB invent)'
    )


def _refuse_sketch_deeper(skipped: list[str]) -> None:
    """Sketch Deeper has no residual — Deeper is assembly longitudinal size."""
    skipped.append(
        'sketch Deeper is not a residual '
        '(Deeper is assembly longitudinal size; no AABB invent)'
    )


def _refuse_sketch_shallower(skipped: list[str]) -> None:
    """Sketch Shallower has no residual — Shallower is assembly Deeper inverse."""
    skipped.append(
        'sketch Shallower is not a residual '
        '(Shallower is assembly Deeper inverse; no AABB invent)'
    )


def _refuse_sketch_contains(skipped: list[str]) -> None:
    """Sketch Contains has no residual — Contains is assembly Inside inverse."""
    skipped.append(
        'sketch Contains is not a residual '
        '(Contains is assembly Inside inverse; no AABB invent)'
    )


def _refuse_sketch_horizontally_centered(skipped: list[str]) -> None:
    """Sketch HorizontallyCentered has no residual — one-axis assembly midplane."""
    skipped.append(
        'sketch HorizontallyCentered is not a residual '
        '(HorizontallyCentered is assembly one-axis +X midplane; '
        'no AABB invent)'
    )
