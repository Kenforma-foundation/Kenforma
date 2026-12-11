"""Extracted helper module `_aidl_core_5` (Wave 6A monolith burn-down)."""

from __future__ import annotations

from typing import Optional

from kenforma.solver import aidl as _aidl


def _emit_mate_compositional(assembly) -> list[str]:
    """Above / LeftOf / InFront / Taller / Wider / Deeper / Inside / Centered.

    Face names only. No transform, no ``bbox_si``, no residual.
    Below is not invented from AABB or pose — authored Below
    is a consume spelling (inverse Above). RightOf is not
    invented from AABB or pose — authored RightOf is a
    consume spelling (inverse LeftOf). AbuttingRight is
    not invented from AABB or pose — authored
    AbuttingRight is a consume spelling (AIDL Abutting+
    horizontal; same ``+X``/``-X`` as RightOf). OnRight is
    not invented from AABB or pose — authored
    OnRight is a consume spelling (AIDL Abutting+
    horizontal alias of AbuttingRight; same ``+X``/``-X``
    as RightOf). AbuttingTop is
    not invented from AABB or pose — authored
    AbuttingTop is a consume spelling (AIDL Abutting+
    vertical; same ``+Z``/``-Z`` as Above). OnTop is
    not invented from AABB or pose — authored
    OnTop is a consume spelling (AIDL Abutting+
    vertical alias of AbuttingTop; same ``+Z``/``-Z``
    as Above).     Atop is not invented from AABB or
    pose — authored Atop is a consume spelling
    (AIDL third Abutting+ vertical alias of
    AbuttingTop; same ``+Z``/``-Z`` as Above).
    AbuttingFront is not invented
    from AABB or pose — authored AbuttingFront is
    a consume spelling (AIDL Abutting+ longitudinal;
    same ``+Y``/``-Y`` as InFront). OnFront is
    not invented from AABB or pose — authored
    OnFront is a consume spelling (AIDL Abutting+
    longitudinal alias of AbuttingFront; same
    ``+Y``/``-Y`` as InFront).
    The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
    ToTheRightOf is
    not invented from AABB or pose — authored
    ToTheRightOf is a consume spelling (AIDL Beyond+
    horizontal; same ``+X``/``-X`` as RightOf). FullyRightOf is
    not invented from AABB or pose — authored
    FullyRightOf is a consume spelling (AIDL Beyond+
    horizontal alias of ToTheRightOf; same ``+X``/``-X``
    as RightOf). ToTheLeftOf is
    not invented from AABB or pose — authored
    ToTheLeftOf is a consume spelling (AIDL Beyond-
    horizontal; same ``+X``/``-X`` as LeftOf). FullyLeftOf is
    not invented from AABB or pose — authored
    FullyLeftOf is a consume spelling (AIDL Beyond-
    horizontal alias of ToTheLeftOf; same ``+X``/``-X``
    as LeftOf).     FullyAbove is
    not invented from AABB or pose — authored
    FullyAbove is a consume spelling (AIDL Beyond-
    vertical alias of Above; same ``+Z``/``-Z``
    as Above). FullyInFront is
    not invented from AABB or pose — authored
    FullyInFront is a consume spelling (AIDL Beyond-
    longitudinal alias of InFront; same ``+Y``/``-Y``
    as InFront). FullyBelow is
    not invented from AABB or pose — authored
    FullyBelow is a consume spelling (AIDL Beyond-
    vertical alias of Below; same ``+Z``/``-Z``
    as Below). FullyBehind is
    not invented from AABB or pose — authored
    FullyBehind is a consume spelling (AIDL Beyond+
    longitudinal alias of Behind; same ``+Y``/``-Y``
    as Behind). RightAligned is
    not invented from AABB or pose — authored
    RightAligned is a consume spelling (AIDL Aligned+
    horizontal; same-side ``+X``/``+X``). AtRight is
    not invented from AABB or pose — authored
    AtRight is a consume spelling (AIDL Aligned+
    horizontal alias of RightAligned; same-side
    ``+X``/``+X``). LeftAligned is
    not invented from AABB or pose — authored
    LeftAligned is a consume spelling (AIDL Aligned-
    horizontal; same-side ``-X``/``-X``). AtLeft is
    not invented from AABB or pose — authored
    AtLeft is a consume spelling (AIDL Aligned-
    horizontal alias of LeftAligned; same-side
    ``-X``/``-X``). TopAligned is
    not invented from AABB or pose — authored
    TopAligned is a consume spelling (AIDL Aligned+
    vertical; same-side ``+Z``/``+Z``). AtTop is
    not invented from AABB or pose — authored
    AtTop is a consume spelling (AIDL Aligned+
    vertical alias of TopAligned; same-side
    ``+Z``/``+Z``). BottomAligned is
    not invented from AABB or pose — authored
    BottomAligned is a consume spelling (AIDL Aligned-
    vertical; same-side ``-Z``/``-Z``). AtBottom is
    not invented from AABB or pose — authored
    AtBottom is a consume spelling (AIDL Aligned-
    vertical alias of BottomAligned; same-side
    ``-Z``/``-Z``). FrontAligned is
    not invented from AABB or pose — authored
    FrontAligned is a consume spelling (AIDL Aligned+
    depth; same-side ``+Y``/``+Y``). AtFront is
    not invented from AABB or pose — authored
    AtFront is a consume spelling (AIDL Aligned+
    depth alias of FrontAligned; same-side
    ``+Y``/``+Y``). BackAligned is
    not invented from AABB or pose — authored
    BackAligned is a consume spelling (AIDL Aligned-
    depth; same-side ``-Y``/``-Y``). AtBack is
    not invented from AABB or pose — authored
    AtBack is a consume spelling (AIDL Aligned-
    depth alias of BackAligned; same-side
    ``-Y``/``-Y``). Shorter is not
    invented from AABB or pose — authored Shorter is a
    consume spelling (inverse Taller). Narrower is not
    invented from AABB or pose — authored Narrower is a
    consume spelling (inverse Wider). Shallower is not
    invented from AABB or pose — authored Shallower is a
    consume spelling (inverse Deeper). Same-sign
    ``+Y``/``-Y`` extents stay ``Deeper``. Contains is not
    invented from AABB or pose — authored Contains is a
    consume spelling (inverse Inside). Planar nest extents
    stay ``Inside``. HorizontallyCentered is not invented
    from one-axis extents or AABB — authored
    HorizontallyCentered is a consume spelling (one-axis
    ``+X`` midplane). HorizontallyAligned is not invented
    from one-axis extents or AABB — authored
    HorizontallyAligned is a consume spelling (AIDL
    Aligned horizontal midplane alias of
    HorizontallyCentered; same ``+X`` midplane).
    CenteredHorizontally is not invented
    from one-axis extents or AABB — authored
    CenteredHorizontally is a consume spelling (AIDL
    Centered horizontal midplane alias of
    HorizontallyCentered; same ``+X`` midplane).
    VerticallyCentered is not invented
    from one-axis extents or AABB — authored
    VerticallyCentered is a consume spelling (one-axis
    ``+Y`` midplane). VerticallyAligned is not invented
    from one-axis extents or AABB — authored
    VerticallyAligned is a consume spelling (AIDL
    Aligned vertical midplane alias of
    VerticallyCentered; same ``+Y`` midplane).
    CenteredVertically is not invented
    from one-axis extents or AABB — authored
    CenteredVertically is a consume spelling (AIDL
    Centered vertical midplane alias of
    VerticallyCentered; same ``+Y`` midplane).
    AlignedHorizontally is not invented
    from one-axis extents or AABB — authored
    AlignedHorizontally is a consume spelling (AIDL
    Aligned horizontal midplane word-order alias of
    HorizontallyAligned; same ``+X`` midplane).
    AlignedVertically is not invented
    from one-axis extents or AABB — authored
    AlignedVertically is a consume spelling (AIDL
    Aligned vertical midplane word-order alias of
    VerticallyAligned; same ``+Y`` midplane).
    AlignedLongitudinally is not invented
    from one-axis extents or AABB — authored
    AlignedLongitudinally is a consume spelling (AIDL
    Aligned longitudinal midplane word-order alias of
    LongitudinallyAligned; same ``+Z`` midplane).
    CenteredLongitudinally is not invented
    from one-axis extents or AABB — authored
    CenteredLongitudinally is a consume spelling (AIDL
    Centered longitudinal midplane alias of
    LongitudinallyCentered; same ``+Z`` midplane).
    CenteredWith is not invented
    from planar Centered or AABB — authored
    CenteredWith is a consume spelling (AIDL
    Centered planar combo alias of
    Centered; same ``+X``/``+Z`` midplanes).
    LongitudinallyCentered is not invented
    from one-axis extents or AABB — authored
    LongitudinallyCentered is a consume spelling (one-axis
    ``+Z`` midplane). LongitudinallyAligned is not invented
    from one-axis extents or AABB — authored
    LongitudinallyAligned is a consume spelling (AIDL
    Aligned longitudinal midplane alias of
    LongitudinallyCentered; same ``+Z`` midplane).
    Two-axis midplanes stay ``Centered``.
    HorizontallyInside is not invented from one-axis
    extents or AABB — authored HorizontallyInside is a
    consume spelling (one-axis ``±X`` nest). VerticallyInside
    is not invented from one-axis extents or AABB —
    authored VerticallyInside is a consume spelling
    (one-axis ``±Y`` nest).     LongitudinallyInside is not
    invented from one-axis extents or AABB — authored
    LongitudinallyInside is a consume spelling
    (one-axis ``±Z`` nest).     HorizontallyContains is not
    invented from one-axis extents or AABB — authored
    HorizontallyContains is a consume spelling
    (inverse HorizontallyInside on ``±X``).
    VerticallyContains is not invented from one-axis
    extents or AABB — authored VerticallyContains is
    a consume spelling (inverse VerticallyInside on
    ``±Y``). LongitudinallyContains is not invented
    from one-axis extents or AABB — authored
    LongitudinallyContains is a consume spelling
    (inverse LongitudinallyInside on ``±Z``). Two-axis
    nest extents stay ``Inside``.
    A nonzero opposing ``mate_distance`` writes a third length
    argument on placement ctors; flush coincident stays two-arg.
    A nonzero authored span difference writes a third length on
    Taller / Wider / Deeper; two-arg stays the minus-face datum. One
    authored nest clearance writes a third length on Inside
    when all four planar inward offsets agree; differing
    per-face offsets stay two-arg.
    """
    idents = _aidl._assembly_child_idents(assembly)
    if not idents:
        return []
    units = getattr(assembly, '_units', None)
    order = {id(inst): i for i, inst in enumerate(
        getattr(assembly, 'instances', ()) or ())}
    placed: list[str] = []
    seen_place: set[tuple[str, str, str]] = set()
    # (axis, id_first, id_second) → {'+': delta, '-': delta}
    extents: dict[tuple[str, int, int], dict[str, float]] = {}

    for mate in getattr(assembly, 'mates', ()) or ():
        pair = _aidl._mate_face_pair(mate)
        if pair is None:
            continue
        a, b = pair
        inst_a, _na, sign_a, axis = a
        inst_b, _nb, sign_b, _axb = b
        id_a, id_b = id(inst_a), id(inst_b)
        if id_a not in idents or id_b not in idents:
            continue
        placement = _aidl._placement_from_opposing(a, b)
        if placement is not None:
            ctor, left, right = placement
            left_id, right_id = idents[id(left)], idents[id(right)]
            key = (ctor, left_id, right_id)
            if key not in seen_place:
                seen_place.add(key)
                placed.append(
                    _aidl._placement_constraint(
                        ctor, left_id, right_id, mate, units,
                    )
                )
        if sign_a != sign_b:
            continue
        first, second = ((inst_a, inst_b)
                         if order[id_a] < order[id_b]
                         else (inst_b, inst_a))
        delta = _aidl._normalized_delta(first, second, a, b, _aidl._mate_offset_si(mate))
        if delta is None:
            continue
        slot = extents.setdefault((axis, id(first), id(second)), {})
        slot.setdefault(sign_a, delta)

    sized: list[str] = []
    seen_size: set[tuple[str, str, str]] = set()
    for (axis, id_first, id_second), slot in extents.items():
        ctor = _aidl._SIZE_FROM_AXIS.get(axis)
        if ctor is None or '+' not in slot or '-' not in slot:
            continue
        who = _aidl._size_from_extents(slot['+'], slot['-'])
        if who is None:
            continue
        first_id, second_id = idents[id_first], idents[id_second]
        left, right = ((second_id, first_id) if who == 'second'
                       else (first_id, second_id))
        key = (ctor, left, right)
        if key in seen_size:
            continue
        seen_size.add(key)
        sized.append(_aidl._size_constraint(
            ctor, left, right, slot['+'], slot['-'], units,
        ))
    return placed + sized + _aidl._planar_from_extents(
        extents, idents, assembly, units,
    )


def _inward_nest_gaps(slot, who: str) -> tuple[float, float]:
    """Authored inward gaps on one axis (plus face, minus face)."""
    plus, minus = slot['+'], slot['-']
    if who == 'first':
        return plus, -minus
    return -plus, minus


def _authored_nest_clearance(axes, who: str, units) -> Optional[str]:
    """One third-arg when all four planar inward offsets agree.

    Paper AIDL Inside is two-ref (``has_val=False``). Kenforma
    writes the authored nest clearance only when ±X and ±Z
    inward offsets are the same nonzero distance. Differing
    per-face offsets stay two-arg — a min / AABB is never
    invented.
    """
    gaps: list[float] = []
    for slot in axes.values():
        gaps.extend(_aidl._inward_nest_gaps(slot, who))
    if len(gaps) != 4:
        return None
    first = gaps[0]
    if first <= _aidl._SIZE_EPS_SI:
        return None
    if any(abs(gap - first) > _aidl._SIZE_EPS_SI for gap in gaps[1:]):
        return None
    if units is None:
        units = _aidl.UnitSystem(_aidl.inch, _aidl.degree)
    return _aidl._format_si_length(first, units)
