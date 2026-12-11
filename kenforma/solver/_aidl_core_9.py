"""Extracted helper module `_aidl_core_9` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def assembly_from_aidl(text: str, *, source=None):
    """Reconstruct a Kenforma ``Assembly`` from an ``emit_aidl`` program.

    ``parse_aidl`` (ast only — no ``exec``). Root-level Solid children
    become part-less instances (or copies of ``source`` instances of
    the same name, including current transforms). Above / LeftOf /
    InFront / Behind / Below / RightOf / ToTheRightOf /
    FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack become mates on the
    canonical faces emit used: two-arg is flush
    coincident; a third length argument is ``mate_distance``.
    RightAligned is same-side ``+X``/``+X`` (Aligned+).
    AtRight is AIDL's Aligned+ horizontal alias of
    RightAligned (same-side ``+X``/``+X``).
    LeftAligned is same-side ``-X``/``-X`` (Aligned-).
    AtLeft is AIDL's Aligned- horizontal alias of
    LeftAligned (same-side ``-X``/``-X``).
    TopAligned is same-side ``+Z``/``+Z`` (Aligned+).
    AtTop is AIDL's Aligned+ vertical alias of
    TopAligned (same-side ``+Z``/``+Z``).
    BottomAligned is same-side ``-Z``/``-Z`` (Aligned-).
    AtBottom is AIDL's Aligned- vertical alias of
    BottomAligned (same-side ``-Z``/``-Z``).
    FrontAligned is same-side ``+Y``/``+Y`` (Aligned+).
    AtFront is AIDL's Aligned+ depth alias of
    FrontAligned (same-side ``+Y``/``+Y``).
    BackAligned is same-side ``-Y``/``-Y`` (Aligned-).
    AtBack is AIDL's Aligned- depth alias of
    BackAligned (same-side ``-Y``/``-Y``).
    Behind is the inverse of InFront (same ``+Y``/``-Y``,
    swapped plus-side). Below is the inverse of Above (same
    ``+Z``/``-Z``, swapped plus-side). RightOf is the inverse
    of LeftOf (same ``+X``/``-X``, swapped plus-side).
    ToTheRightOf is AIDL Beyond+ horizontal (same
    ``+X``/``-X`` and plus-side as RightOf). FullyRightOf
    is AIDL's Beyond+ horizontal alias of ToTheRightOf
    (same ``+X``/``-X`` and plus-side as RightOf).
    ToTheLeftOf is AIDL Beyond- horizontal (same
    ``+X``/``-X`` and plus-side as LeftOf). FullyLeftOf
    is AIDL's Beyond- horizontal alias of ToTheLeftOf
    (same ``+X``/``-X`` and plus-side as LeftOf).
    FullyAbove is AIDL's Beyond- vertical alias of
    Above (same ``+Z``/``-Z`` and plus-side as Above).
    FullyInFront is AIDL's Beyond- longitudinal alias of
    InFront (same ``+Y``/``-Y`` and plus-side as InFront).
    FullyBelow is AIDL's Beyond- vertical alias of
    Below (same ``+Z``/``-Z`` and plus-side as Below).
    FullyBehind is AIDL's Beyond+ longitudinal alias of
    Behind (same ``+Y``/``-Y`` and plus-side as Behind).
    RightAligned is AIDL Aligned+ horizontal (same-side
    ``+X``/``+X``). AtRight is AIDL's Aligned+
    horizontal alias of RightAligned (same-side
    ``+X``/``+X``). LeftAligned is AIDL Aligned-
    horizontal (same-side ``-X``/``-X``). AtLeft is
    AIDL's Aligned- horizontal alias of LeftAligned
    (same-side ``-X``/``-X``). TopAligned
    is AIDL Aligned+ vertical (same-side ``+Z``/``+Z``).
    AtTop is AIDL's Aligned+ vertical alias of
    TopAligned (same-side ``+Z``/``+Z``).
    BottomAligned is AIDL Aligned- vertical (same-side
    ``-Z``/``-Z``).
    AtBottom is AIDL's Aligned- vertical alias of
    BottomAligned (same-side ``-Z``/``-Z``).
    FrontAligned is AIDL Aligned+ depth (same-side
    ``+Y``/``+Y``).
    AtFront is AIDL's Aligned+ depth alias of
    FrontAligned (same-side ``+Y``/``+Y``).
    BackAligned is AIDL Aligned- depth (same-side
    ``-Y``/``-Y``).
    AtBack is AIDL's Aligned- depth alias of
    BackAligned (same-side ``-Y``/``-Y``).
    Shorter
    is the inverse of Taller (same ``-Z``/``+Z``, swapped)
    operands). Narrower is the inverse of Wider (same
    ``-X``/``+X``, swapped     operands). Deeper consumes
    same-sign ``-Y``/``+Y`` the same way Taller / Wider do.
    Shallower is the inverse of Deeper (same ``-Y``/``+Y``,
    swapped operands).
    Taller / Wider / Shorter / Narrower / Deeper / Shallower become shared minus-face
    coincident (``-Z`` / ``-X`` / ``-Y``). Two-arg stays that datum —
    the plus-face gap is not invented. An authored third length
    is plus-face ``mate_distance`` on ``+Z`` / ``+X`` / ``+Y``. Inside
    becomes four ``HINGE`` mates on ``±X`` / ``±Z``. Two-arg
    stays the flush nest. An authored third length is one
    nest clearance on all four hinges. Contains is the inverse
    of Inside (same ``±X``/``±Z``, swapped operands). Centered becomes two
    ``MIDPLANE`` mates on ``+X`` / ``+Z`` (a third argument
    is refused). HorizontallyCentered becomes one
    ``MIDPLANE`` mate on ``+X`` (a third argument is
    refused). HorizontallyAligned becomes one
    ``MIDPLANE`` mate on ``+X`` (AIDL Aligned horizontal
    midplane alias of HorizontallyCentered; a third
    argument is refused). CenteredHorizontally becomes one
    ``MIDPLANE`` mate on ``+X`` (AIDL Centered horizontal
    midplane alias of HorizontallyCentered; a third
    argument is refused). VerticallyCentered becomes one
    ``MIDPLANE`` mate on ``+Y`` (a third argument is
    refused). VerticallyAligned becomes one
    ``MIDPLANE`` mate on ``+Y`` (AIDL Aligned vertical
    midplane alias of VerticallyCentered; a third
    argument is refused). CenteredVertically becomes one
    ``MIDPLANE`` mate on ``+Y`` (AIDL Centered vertical
    midplane alias of VerticallyCentered; a third
    argument is refused). AlignedHorizontally becomes one
    ``MIDPLANE`` mate on ``+X`` (AIDL Aligned horizontal
    midplane word-order alias of HorizontallyAligned; a
    third argument is refused). AlignedVertically becomes one
    ``MIDPLANE`` mate on ``+Y`` (AIDL Aligned vertical
    midplane word-order alias of VerticallyAligned; a
    third argument is refused). AlignedLongitudinally becomes one
    ``MIDPLANE`` mate on ``+Z`` (AIDL Aligned longitudinal
    midplane word-order alias of LongitudinallyAligned; a
    third argument is refused). CenteredLongitudinally becomes one
    ``MIDPLANE`` mate on ``+Z`` (AIDL Centered longitudinal
    midplane alias of LongitudinallyCentered; a
    third argument is refused). CenteredWith becomes the
    planar ``MIDPLANE`` mates on ``+X`` / ``+Z`` (AIDL
    Centered planar combo alias of Centered; a
    third argument is refused). LongitudinallyCentered becomes one
    ``MIDPLANE`` mate on ``+Z`` (a third argument is
    refused). LongitudinallyAligned becomes one
    ``MIDPLANE`` mate on ``+Z`` (AIDL Aligned longitudinal
    midplane alias of LongitudinallyCentered; a third
    argument is refused). HorizontallyInside becomes two
    ``HINGE`` mates on ``±X`` (two-arg flush nest; an
    authored third length is one nest clearance).
    VerticallyInside becomes two
    ``HINGE`` mates on ``±Y`` (two-arg flush nest; an
    authored third length is one nest clearance).
    LongitudinallyInside becomes two
    ``HINGE`` mates on ``±Z`` (two-arg flush nest; an
    authored third length is one nest clearance).
    HorizontallyContains is the inverse of
    HorizontallyInside (same ``±X`` hinges, swapped
    operands; two-arg flush nest; an authored third
    length is one nest clearance).
    VerticallyContains is the inverse of
    VerticallyInside (same ``±Y`` hinges, swapped
    operands; two-arg flush nest; an authored third
    length is one nest clearance).
    LongitudinallyContains is the inverse of
    LongitudinallyInside (same ``±Z`` hinges, swapped
    operands; two-arg flush nest; an authored third
    length is one nest clearance).
    Width / Height / Depth refuse (Kenforma)
    does not author AABB size — no invent).
    Higher refuses (AIDL Further+ vertical bbox-center
    compare; not Above placement and not Taller size;
    no AABB invent).
    Lower refuses (AIDL Further- vertical bbox-center
    compare; not Below placement and not Shorter size;
    no AABB invent).
    FurtherForward refuses (AIDL Further+ longitudinal
    bbox-center compare; not InFront placement and not
    Deeper size; no AABB invent).
    FurtherBackward refuses (AIDL Further- longitudinal
    bbox-center compare; not Behind placement and not
    Shallower size; no AABB invent).
    ForwardOf refuses (AIDL Further+ longitudinal
    alias of FurtherForward; not InFront placement and
    not Deeper size; no AABB invent).
    BackwardOf refuses (AIDL Further- longitudinal
    alias of FurtherBackward; not Behind placement and
    not Shallower size; no AABB invent).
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
    Nested Assembly / Drawing / Hole children are skipped with a
    warning (Hole Diameter is a Solid-child bore / tapped
    tap-drill / cbore / csk residual, not a mate; no AABB
    invent). Drawing roots
    raise — use ``solve_aidl`` to walk a Drawing Structure's
    children.
    """
    shape = _aidl.parse_aidl(text)
    return _aidl._assembly_from_shape(shape, source)
