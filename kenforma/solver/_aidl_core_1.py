"""Extracted helper module `_aidl_core_1` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def emit_aidl(obj) -> str:
    """Emit an AIDL-ish constraint DSL string.

    ``Sketch`` → ``Solid`` with Point / Line / Circle and
    ``AddConstraint`` lines. Two or more disjoint groups nest as
    ``Structure`` children; a single group stays flat.

    ``Part`` → ``Solid`` plus ``Hole`` children for ``Part.hole``
    stamps.     ``Assembly`` → root ``Assembly`` with ``Solid`` children
    per instance; a nested ``Assembly`` payload becomes
    Assembly-of-Assemblies. Author-written coincident / distance
    mates on canonical faces emit ``Above`` / ``LeftOf`` / ``Taller``
    / ``Wider`` / ``Deeper`` / ``Inside`` / ``Centered`` / ``InFront`` on that
    Assembly (not inferred AABB). Y-axis opposing faces stay
    ``InFront`` — Behind is not invented from AABB or pose.
    Z-axis opposing faces stay ``Above`` — Below is not
    invented from AABB or pose. X-axis opposing faces stay
    ``LeftOf`` — RightOf is not invented from AABB or pose.
    AbuttingRight is not invented from AABB or pose —
    authored AbuttingRight is a consume spelling (AIDL
    Abutting+ horizontal; same ``+X``/``-X`` as RightOf).
    OnRight is not invented from AABB or pose —
    authored OnRight is a consume spelling (AIDL
    Abutting+ horizontal alias of AbuttingRight; same
    ``+X``/``-X`` as RightOf).
    AbuttingTop is not invented from AABB or pose —
    authored AbuttingTop is a consume spelling (AIDL
    Abutting+ vertical; same ``+Z``/``-Z`` as Above).
    OnTop is not invented from AABB or pose —
    authored OnTop is a consume spelling (AIDL
    Abutting+ vertical alias of AbuttingTop; same
    ``+Z``/``-Z`` as Above).
    Atop is not invented from AABB or pose —
    authored Atop is a consume spelling (AIDL
    third Abutting+ vertical alias of AbuttingTop;
    same ``+Z``/``-Z`` as Above).
    The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
    AbuttingFront is not invented from AABB or pose —
    authored AbuttingFront is a consume spelling (AIDL
    Abutting+ longitudinal; same ``+Y``/``-Y`` as InFront).
    OnFront is not invented from AABB or pose —
    authored OnFront is a consume spelling (AIDL
    Abutting+ longitudinal alias of AbuttingFront; same
    ``+Y``/``-Y`` as InFront).
    The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
    ToTheRightOf is not invented from AABB or pose —
    authored ToTheRightOf is a consume spelling (AIDL
    Beyond+ horizontal; same ``+X``/``-X`` as RightOf).
    FullyRightOf is not invented from AABB or pose —
    authored FullyRightOf is a consume spelling (AIDL
    Beyond+ horizontal alias of ToTheRightOf; same
    ``+X``/``-X`` as RightOf).
    ToTheLeftOf is not invented from AABB or pose —
    authored ToTheLeftOf is a consume spelling (AIDL
    Beyond- horizontal; same ``+X``/``-X`` as LeftOf).
    FullyLeftOf is not invented from AABB or pose —
    authored FullyLeftOf is a consume spelling (AIDL
    Beyond- horizontal alias of ToTheLeftOf; same
    ``+X``/``-X`` as LeftOf).
    FullyAbove is not invented from AABB or pose —
    authored FullyAbove is a consume spelling (AIDL
    Beyond- vertical alias of Above; same
    ``+Z``/``-Z`` as Above).
    FullyInFront is not invented from AABB or pose —
    authored FullyInFront is a consume spelling (AIDL
    Beyond- longitudinal alias of InFront; same
    ``+Y``/``-Y`` as InFront).
    FullyBelow is not invented from AABB or pose —
    authored FullyBelow is a consume spelling (AIDL
    Beyond- vertical alias of Below; same
    ``+Z``/``-Z`` as Below).
    FullyBehind is not invented from AABB or pose —
    authored FullyBehind is a consume spelling (AIDL
    Beyond+ longitudinal alias of Behind; same
    ``+Y``/``-Y`` as Behind).
    RightAligned is not invented from AABB or pose —
    authored RightAligned is a consume spelling (AIDL
    Aligned+ horizontal; same-side ``+X``/``+X``).
    AtRight is not invented from AABB or pose —
    authored AtRight is a consume spelling (AIDL
    Aligned+ horizontal alias of RightAligned; same-side
    ``+X``/``+X``).
    LeftAligned is not invented from AABB or pose —
    authored LeftAligned is a consume spelling (AIDL
    Aligned- horizontal; same-side ``-X``/``-X``).
    AtLeft is not invented from AABB or pose —
    authored AtLeft is a consume spelling (AIDL
    Aligned- horizontal alias of LeftAligned; same-side
    ``-X``/``-X``).
    TopAligned is not invented from AABB or pose —
    authored TopAligned is a consume spelling (AIDL
    Aligned+ vertical; same-side ``+Z``/``+Z``).
    AtTop is not invented from AABB or pose —
    authored AtTop is a consume spelling (AIDL
    Aligned+ vertical alias of TopAligned; same-side
    ``+Z``/``+Z``).
    BottomAligned is not invented from AABB or pose —
    authored BottomAligned is a consume spelling (AIDL
    Aligned- vertical; same-side ``-Z``/``-Z``).
    AtBottom is not invented from AABB or pose —
    authored AtBottom is a consume spelling (AIDL
    Aligned- vertical alias of BottomAligned; same-side
    ``-Z``/``-Z``).
    FrontAligned is not invented from AABB or pose —
    authored FrontAligned is a consume spelling (AIDL
    Aligned+ depth; same-side ``+Y``/``+Y``).
    AtFront is not invented from AABB or pose —
    authored AtFront is a consume spelling (AIDL
    Aligned+ depth alias of FrontAligned; same-side
    ``+Y``/``+Y``).
    BackAligned is not invented from AABB or pose —
    authored BackAligned is a consume spelling (AIDL
    Aligned- depth; same-side ``-Y``/``-Y``).
    AtBack is not invented from AABB or pose —
    authored AtBack is a consume spelling (AIDL
    Aligned- depth alias of BackAligned; same-side
    ``-Y``/``-Y``).
    Same-sign ``+Z``/``-Z`` extents stay ``Taller`` — Shorter
    is not invented from AABB or pose.     Same-sign ``+X``/``-X``
    extents stay ``Wider`` — Narrower is not invented from
    AABB or pose.
    Same-sign ``+Y``/``-Y`` extents stay ``Deeper`` —
    Shallower is not invented from AABB or pose.
    Authored Shallower is a consume spelling (inverse
    Deeper). Planar nest extents stay ``Inside`` —
    Contains is not invented from AABB or pose.
    Authored Contains is a consume spelling (inverse
    Inside).     Authored HorizontallyContains is a
    consume spelling (inverse HorizontallyInside) —
    HorizontallyContains is not invented from one-axis
    extents or AABB.     Authored VerticallyContains is a
    consume spelling (inverse VerticallyInside) —
    VerticallyContains is not invented from one-axis
    extents or AABB. Authored LongitudinallyContains is a
    consume spelling (inverse LongitudinallyInside) —
    LongitudinallyContains is not invented from one-axis
    extents or AABB.     Two-axis midplanes stay ``Centered`` —
    HorizontallyCentered / HorizontallyAligned /
    CenteredHorizontally /
    VerticallyCentered / VerticallyAligned /
    CenteredVertically /
    AlignedHorizontally /
    AlignedVertically /
    AlignedLongitudinally /
    CenteredLongitudinally /
    CenteredWith /
    LongitudinallyCentered / LongitudinallyAligned are not
    invented from one-axis extents or AABB.
    Two-axis nest extents stay ``Inside`` —
    HorizontallyInside / VerticallyInside /
    LongitudinallyInside are not
    invented from one-axis extents or AABB.
    A nonzero ``mate_distance`` on an opposing pair writes
    ``Above(a, b, span)`` (same for LeftOf / InFront); flush
    stays two-arg.     ``Drawing`` →
    root ``Drawing`` with ``Solid`` / ``Assembly`` children. Trailing
    newline. Does not solve — use ``solve_aidl`` to consume a Solid,
    an Assembly placement program, or a Drawing Structure (children
    only; no sheet residual). Higher is never invented from
    Above / Taller mates or AABB / pose (AIDL Further+
    vertical bbox-center compare). Lower is never invented
    from Below / Shorter mates or AABB / pose (AIDL
    Further- vertical bbox-center compare). FurtherForward is never invented
    from InFront / Deeper mates or AABB / pose (AIDL
    Further+ longitudinal bbox-center compare). FurtherBackward is never invented
    from Behind / Shallower mates or AABB / pose (AIDL
    Further- longitudinal bbox-center compare). ForwardOf is never invented
    from InFront / Deeper mates or AABB / pose (AIDL Further+
    longitudinal alias of FurtherForward). BackwardOf is never invented
    from Behind / Shallower mates or AABB / pose (AIDL Further-
    longitudinal alias of FurtherBackward).     AbuttingRight is never invented
    from LeftOf / RightOf mates or AABB / pose (AIDL Abutting+
    horizontal; authored AbuttingRight is a consume spelling).
    OnRight is never invented from those mates or AABB /
    pose (AIDL Abutting+ horizontal alias of AbuttingRight;
    authored OnRight is a consume spelling). AbuttingTop
    is never invented from those mates or AABB / pose
    (AIDL Abutting+ vertical; authored AbuttingTop is a
    consume spelling). OnTop is never invented from
    those mates or AABB / pose (AIDL Abutting+ vertical
    alias of AbuttingTop; authored OnTop is a consume
    spelling).     Atop is never invented from those mates
    or AABB / pose (AIDL third Abutting+ vertical alias
    of AbuttingTop; authored Atop is a consume
    spelling).
    AbuttingFront is never invented
    from those mates or AABB / pose (AIDL Abutting+
    longitudinal; authored AbuttingFront is a consume
    spelling). OnFront is never invented from those
    mates or AABB / pose (AIDL Abutting+ longitudinal
    alias of AbuttingFront; authored OnFront is a
    consume spelling).
    The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
    ToTheRightOf is never invented
    from LeftOf / RightOf mates or AABB / pose (AIDL Beyond+
    horizontal; authored ToTheRightOf is a consume spelling). FullyRightOf is never invented
    from LeftOf / RightOf / ToTheRightOf mates or AABB / pose
    (AIDL Beyond+ horizontal alias of ToTheRightOf;
    authored FullyRightOf is a consume spelling). ToTheLeftOf is never invented
    from LeftOf / RightOf / ToTheRightOf / FullyRightOf
    mates or AABB / pose (AIDL Beyond- horizontal;
    authored ToTheLeftOf is a consume spelling). FullyLeftOf is never invented
    from LeftOf / RightOf / ToTheRightOf / FullyRightOf /
    ToTheLeftOf mates or AABB / pose (AIDL Beyond-
    horizontal alias of ToTheLeftOf; authored FullyLeftOf
    is a consume spelling).     FullyAbove is never invented
    from Above / Below / Taller mates or AABB / pose
    (AIDL Beyond- vertical alias of Above; authored
    FullyAbove is a consume spelling).     FullyInFront is never invented
    from InFront / Behind / Deeper mates or AABB / pose
    (AIDL Beyond- longitudinal alias of InFront; authored
    FullyInFront is a consume spelling).     FullyBelow is never invented
    from Above / Below / Taller mates or AABB / pose
    (AIDL Beyond- vertical alias of Below; authored
    FullyBelow is a consume spelling). FullyBehind is never invented
    from Behind / InFront / FullyInFront mates or AABB / pose
    (AIDL Beyond+ longitudinal alias of Behind; authored
    FullyBehind is a consume spelling). RightAligned is never invented
    from LeftOf / RightOf / FullyRightOf / Wider /
    HorizontallyCentered mates or AABB / pose
    (AIDL Aligned+ horizontal; authored RightAligned
    is a consume spelling). AtRight is never invented
    from LeftOf / RightOf / RightAligned / Wider mates
    or AABB / pose (AIDL Aligned+ horizontal alias of
    RightAligned; authored AtRight is a consume
    spelling).     LeftAligned is never invented
    from LeftOf / RightOf / FullyLeftOf / Wider /
    HorizontallyCentered mates or AABB / pose
    (AIDL Aligned- horizontal; authored LeftAligned
    is a consume spelling). AtLeft is never invented
    from LeftOf / RightOf / LeftAligned / Wider mates
    or AABB / pose (AIDL Aligned- horizontal alias of
    LeftAligned; authored AtLeft is a consume
    spelling). TopAligned is never invented
    from Above / Below / FullyAbove / Taller /
    VerticallyCentered mates or AABB / pose
    (AIDL Aligned+ vertical; authored TopAligned
    is a consume spelling). AtTop is never invented
    from Above / Below / TopAligned / Taller mates
    or AABB / pose (AIDL Aligned+ vertical alias of
    TopAligned; authored AtTop is a consume
    spelling). BottomAligned is never invented
    from Above / Below / FullyBelow / Taller /
    VerticallyCentered mates or AABB / pose
    (AIDL Aligned- vertical; authored BottomAligned
    is a consume spelling). AtBottom is never invented
    from Above / Below / BottomAligned / Taller mates
    or AABB / pose (AIDL Aligned- vertical alias of
    BottomAligned; authored AtBottom is a consume
    spelling). FrontAligned is never invented
    from InFront / Behind / FullyInFront / Deeper /
    LongitudinallyCentered mates or AABB / pose
    (AIDL Aligned+ depth; authored FrontAligned
    is a consume spelling). AtFront is never invented
    from InFront / Behind / FrontAligned / Deeper mates
    or AABB / pose (AIDL Aligned+ depth alias of
    FrontAligned; authored AtFront is a consume
    spelling). BackAligned is never invented
    from InFront / Behind / FullyBehind / Deeper /
    LongitudinallyCentered mates or AABB / pose
    (AIDL Aligned- depth; authored BackAligned
    is a consume spelling).     AtBack is never invented
    from InFront / Behind / BackAligned / Deeper mates
    or AABB / pose (AIDL Aligned- depth alias of
    BackAligned; authored AtBack is a consume
    spelling).     HorizontallyAligned is never invented
    from Centered / Wider / HorizontallyCentered mates
    or AABB / pose (AIDL Aligned horizontal midplane
    alias of HorizontallyCentered; authored
    HorizontallyAligned is a consume spelling).
    CenteredHorizontally is never invented
    from Centered / Wider / HorizontallyCentered /
    HorizontallyAligned mates
    or AABB / pose (AIDL Centered horizontal midplane
    alias of HorizontallyCentered; authored
    CenteredHorizontally is a consume spelling).
    VerticallyAligned is never invented
    from Centered / Deeper / VerticallyCentered mates
    or AABB / pose (AIDL Aligned vertical midplane
    alias of VerticallyCentered; authored
    VerticallyAligned is a consume spelling).
    CenteredVertically is never invented
    from Centered / Deeper / VerticallyCentered /
    VerticallyAligned mates
    or AABB / pose (AIDL Centered vertical midplane
    alias of VerticallyCentered; authored
    CenteredVertically is a consume spelling).
    AlignedHorizontally is never invented
    from Centered / Wider / HorizontallyCentered /
    HorizontallyAligned / CenteredHorizontally mates
    or AABB / pose (AIDL Aligned horizontal midplane
    word-order alias of HorizontallyAligned; authored
    AlignedHorizontally is a consume spelling).
    AlignedVertically is never invented
    from Centered / Deeper / VerticallyCentered /
    VerticallyAligned / CenteredVertically mates
    or AABB / pose (AIDL Aligned vertical midplane
    word-order alias of VerticallyAligned; authored
    AlignedVertically is a consume spelling).
    AlignedLongitudinally is never invented
    from Centered / Taller / LongitudinallyCentered /
    LongitudinallyAligned / AlignedVertically mates
    or AABB / pose (AIDL Aligned longitudinal midplane
    word-order alias of LongitudinallyAligned; authored
    AlignedLongitudinally is a consume spelling).
    CenteredLongitudinally is never invented
    from Centered / Taller / LongitudinallyCentered /
    LongitudinallyAligned / AlignedLongitudinally mates
    or AABB / pose (AIDL Centered longitudinal midplane
    alias of LongitudinallyCentered; authored
    CenteredLongitudinally is a consume spelling).
    CenteredWith is never invented
    from Centered / Taller / CenteredLongitudinally /
    LongitudinallyCentered / LongitudinallyAligned /
    AlignedLongitudinally mates
    or AABB / pose (AIDL Centered planar combo
    alias of Centered; authored
    CenteredWith is a consume spelling).
    TransverselyAligned / AlignedWith /
    VerticalCenterAligned / HorizontalCenterAligned /
    InsideWith / ContainsWith are never invented
    from Centered / CenteredWith / Taller mates or
    AABB / pose (not a first-class leftover after
    CenteredWith; leftover-slot is empty).
    LongitudinallyAligned is never invented
    from Centered / Taller / LongitudinallyCentered mates
    or AABB / pose (AIDL Aligned longitudinal midplane
    alias of LongitudinallyCentered; authored
    LongitudinallyAligned is a consume spelling).
    Width / Height / Depth are never
    invented from AABB, extrude depth, or mate spans.
    """
    if _aidl._is_drawing(obj):
        return _aidl._emit_drawing(obj)
    if _aidl._is_assembly(obj):
        return _aidl._emit_assembly(obj)
    if _aidl._is_part(obj):
        return _aidl._emit_part(obj)
    return _aidl._emit_sketch(obj)


def _is_assembly(obj) -> bool:
    return type(obj).__name__ == 'Assembly' and hasattr(obj, 'instances')


def _is_part(obj) -> bool:
    return type(obj).__name__ == 'Part' and hasattr(obj, 'features')


def _is_drawing(obj) -> bool:
    """Kenforma ``Drawing`` (sheet + part_refs) or a duck-typed twin."""
    return type(obj).__name__ == 'Drawing' and (
        hasattr(obj, 'part_refs') or hasattr(obj, 'views')
    )
