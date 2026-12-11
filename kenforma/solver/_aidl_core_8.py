"""Extracted helper module `_aidl_core_8` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def sketch_from_aidl(text: str) -> tuple[_aidl.Sketch, list[str]]:
    """Reconstruct a Kenforma ``Sketch`` from an ``emit_aidl`` Solid.

    ``parse_aidl`` (ast only — no ``exec``). Structure children flatten
    into one sketch so the existing hierarchical loop can group them.
    Assembly / Drawing roots raise — use ``assembly_from_aidl`` /
    ``solve_aidl`` for Assembly placement and Drawing Structure
    consume. Solid-child Hole flattens so Hole-child
    ``Diameter`` reconstructs as the unary circle residual
    (value is the bore / tapped tap-drill / cbore / csk)
    when the operand is a circle. Line / point /
    two-entity Hole Diameter refuse (no AABB invent; a
    mismatched tapped / cbore / csk Diameter does not
    invent bore Diameter or thread-major Diameter). Nested
    Assembly children are skipped with a
    warning string. Sketch Parallel reconstructs as the two-line
    residual when both operands are lines (construction unwraps).
    Mixed / point / circle Parallel refuse (no AABB invent).
    Sketch Perpendicular reconstructs as the two-line residual
    when both operands are lines (construction unwraps). Mixed /
    point / circle Perpendicular refuse (no AABB invent).
    Sketch Horizontal reconstructs as the one-line residual
    when the operand is a line (construction unwraps). Point /
    circle / mixed Horizontal refuse (no AABB invent).
    Sketch Vertical reconstructs as the one-line residual
    when the operand is a line (construction unwraps). Point /
    circle / mixed Vertical refuse (no AABB invent).
    Sketch Symmetric reconstructs as the two-point residual
    when both operands are points and about is a line
    (construction unwraps). Mixed / line / circle
    Symmetric refuse (no AABB invent).
    Sketch Tangent reconstructs as the circle–line /
    circle–circle residual (construction unwraps). Mixed /
    point / line Tangent refuse (no AABB invent).
    Sketch Diameter reconstructs as the unary circle
    residual (value is 2r; construction unwraps). Line /
    point Diameter refuse (no AABB invent). Two-entity
    Diameter is not Tangent.     Solid-child Hole
    ``Diameter`` reconstructs the same residual (value
    is the bore / tapped tap-drill / cbore / csk). Line /
    point / two-entity Hole Diameter refuse — Hole
    Diameter is not OnCurve / Radius / Coincident /
    Length / Fixed / Distance / Equal / Angle / Tangent /
    Concentric, and a mismatched tapped / cbore / csk
    Diameter does not invent bore Diameter or
    thread-major Diameter.
    Sketch Length reconstructs as the unary line
    residual (value is the span; construction unwraps).
    Circle / point Length refuse (no AABB invent).
    Two-entity Length is not Tangent. Length is not
    Diameter / Equal.
    Sketch Equal reconstructs as the two-line
    residual (construction unwraps). Mixed / point /
    circle Equal refuse (no AABB invent). Unary Equal
    is not Length. Equal is not Diameter / Tangent /
    Length.
    Sketch EqualLength reconstructs as the same
    two-line residual (construction unwraps). Line–
    circle / line–arc / circle–circle / point
    EqualLength refuse (no AABB invent). Unary
    EqualLength is not Length. EqualLength is not
    Diameter / Tangent / Radius / Hole Diameter.
    Sketch EqualRadius reconstructs as the
    two-circle / circle–arc residual (construction
    unwraps). Line–line / line–circle / line–arc /
    point EqualRadius refuse (no AABB invent). Unary
    EqualRadius is not Radius / Diameter. EqualRadius
    is not EqualLength / Length / Tangent / Hole
    Diameter.
    Sketch EqualAngle reconstructs as the two
    line-pair residual (construction unwraps).
    Two-line / point / circle / mixed EqualAngle
    refuse (no AABB invent). Unary EqualAngle is
    not Angle / Length. EqualAngle is not Angle /
    Equal / EqualLength / EqualRadius / Parallel.
    Sketch EqualPointLineDistance reconstructs as
    the two point–line residual (construction
    unwraps). Two-arg / two-line / point / circle /
    mixed EqualPointLineDistance refuse (no AABB
    invent). Unary EqualPointLineDistance is not
    Distance / Length. EqualPointLineDistance is
    not Distance / OnCurve / Equal / EqualLength /
    EqualAngle.
    Sketch LengthRatio reconstructs as the two-line
    residual (construction unwraps; length of L2
    is ratio times L1). Two-line-without-ratio /
    point / circle / mixed LengthRatio refuse (no
    AABB invent). Unary LengthRatio is not Length.
    LengthRatio is not Equal / EqualLength /
    Length.
    Sketch LengthDifference reconstructs as the
    two-line residual (construction unwraps;
    ``|L1| − |L2|`` equals the authored nonzero
    length Quantity). Two-line-without-difference /
    point / circle / mixed / unitless /
    zero-difference LengthDifference refuse (no
    AABB invent). Unary LengthDifference is not
    Length. LengthDifference is not Equal /
    EqualLength / Length / LengthRatio /
    Orthogonal.
    Sketch Equation reconstructs as the two-point
    Distance residual when the authored form is
    ``Equation(Distance(A, B) == span)``
    (construction unwraps). Bare / entity-equality /
    valueless / Length / Angle / Equal* /
    LengthRatio Equation refuse (no AABB invent).
    Equation is not Length / Equal / LengthRatio /
    Coincident. ``Distance == Distance`` is not
    EqualPointLineDistance.
    Sketch HorizontallySymmetric reconstructs as
    the two-point residual across the sketch
    v-axis (Kenforma Y-axis / ``x=0``;
    construction unwraps). Line / circle /
    mixed HorizontallySymmetric refuse (no AABB
    invent). Unary HorizontallySymmetric is not
    Coincident / Horizontal. HorizontallySymmetric
    is not Symmetric / Coincident / Horizontal /
    Vertical. A two-point pair does not invent
    an about-line.
    Sketch VerticallySymmetric reconstructs as
    the two-point residual across the sketch
    h-axis (Kenforma X-axis / ``y=0``;
    construction unwraps). Line / circle /
    mixed VerticallySymmetric refuse (no AABB
    invent). Unary VerticallySymmetric is not
    Coincident / Vertical. VerticallySymmetric
    is not Symmetric / Coincident / Horizontal /
    Vertical / HorizontallySymmetric. A two-point
    pair does not invent an about-line.
    Sketch Orthogonal reconstructs as the two-line
    Perpendicular residual when both operands are
    lines (construction unwraps). Point / circle /
    mixed Orthogonal refuse (no AABB invent). Unary
    Orthogonal is not Coincident / Horizontal /
    Vertical. Orthogonal is not Symmetric /
    Coincident / Horizontal / Vertical / Equal /
    HorizontallySymmetric / VerticallySymmetric. A
    two-line pair does not invent an about-line.
    Sketch Coincident reconstructs as the two-point
    residual or the point-on-curve residual
    (construction unwraps). Line / circle Coincident
    refuse (no AABB invent). Unary Coincident is not
    Length. Coincident is not Equal / Length / Tangent.
    Sketch AtMidpoint reconstructs as the
    point-on-line-midpoint residual (construction
    unwraps). Point / circle AtMidpoint refuse (no
    AABB invent). Unary AtMidpoint is not Length.
    AtMidpoint is not Coincident / Equal / Length.
    Sketch Angle reconstructs as the unary line
    heading (from +X) or the two-line residual
    (construction unwraps). Point / circle Angle
    refuse (no AABB invent). Unary Angle is not
    Length. Two-line Angle without a value is not
    Equal. Angle is not AtMidpoint / Coincident /
    Length / Equal.
    Sketch Fixed reconstructs as the unary point
    residual (construction unwraps). Line / circle
    Fixed refuse (no AABB invent). Two-entity Fixed
    is not Coincident / AtMidpoint / Equal / Angle.
    Unary Fixed on a line is not Length / Angle.
    Sketch Distance reconstructs as the two-point
    residual (construction unwraps). Line / circle
    Distance refuse (no AABB invent). Unary Distance
    is not Fixed. Two-point Distance without a value
    is not Coincident. Distance on a line is not
    Length. Two-line Distance is not Equal / Angle.
    Point–line Distance is not AtMidpoint.
    Sketch Concentric reconstructs as the two-circle
    residual (construction unwraps). Point / line
    Concentric refuse (no AABB invent). Unary
    Concentric is not Fixed / Length / Diameter.
    Two-point Concentric is not Coincident /
    Distance.     Point–line Concentric is not
    Coincident / AtMidpoint. Two-line Concentric
    is not Equal / Angle / Distance.
    Sketch Radius reconstructs as the unary
    circle / arc residual (value is r;
    construction unwraps). Line / point Radius
    refuse (no AABB invent). Unary Radius is not
    Diameter / Fixed / Length. Two-entity Radius
    is not Tangent / Concentric / Coincident /
    Distance / Equal / Angle.
    Sketch OnCurve / PointOn reconstructs as
    the point-on-curve residual (construction
    unwraps). Two-point / two-line / two-circle
    / line-circle OnCurve refuse (no AABB
    invent). Two-point OnCurve is not
    Coincident / Distance. Two-line OnCurve
    is not Equal / Angle / Distance.
    Two-circle OnCurve is not Concentric /
    Tangent. Line–circle OnCurve is not
    Tangent. Unary OnCurve is not Fixed /
    Length / Diameter / Radius.
    Point–point Above / LeftOf and sketch Taller
    / Inside reconstruct as sketch constraints (hinge residual)
    when the geometry kinds match a residual. Mixed / line-circle
    Above / LeftOf, mixed / point Taller, and line-line Inside
    refuse. Sketch Centered reconstructs as the planar-combo
    equality (mixed / point refuse). Sketch InFront refuses
    (assembly longitudinal +Y/−Y placement; no XY residual).
    Sketch Behind refuses
    (assembly InFront inverse; no XY residual). Sketch
    Below refuses (assembly Above inverse; no XY residual).
    Sketch RightOf refuses (assembly LeftOf inverse; no
    XY residual). Sketch ToTheRightOf refuses (assembly
    Beyond+ horizontal; same ``+X``/``-X`` as RightOf; no
    XY residual). Sketch FullyRightOf refuses (assembly
    Beyond+ horizontal alias of ToTheRightOf; same
    ``+X``/``-X`` as RightOf; no XY residual). Sketch
    ToTheLeftOf refuses (assembly Beyond- horizontal;
    same ``+X``/``-X`` as LeftOf; no XY residual). Sketch
    FullyLeftOf refuses (assembly Beyond- horizontal
    alias of ToTheLeftOf; same ``+X``/``-X`` as LeftOf;
    no XY residual). Sketch FullyAbove refuses (assembly
    Beyond- vertical alias of Above; same ``+Z``/``-Z``
    as Above; no XY residual). Sketch FullyInFront refuses
    (assembly Beyond- longitudinal alias of InFront; same
    ``+Y``/``-Y`` as InFront; no XY residual). Sketch FullyBelow
    refuses (assembly Beyond- vertical alias of Below; same
    ``+Z``/``-Z`` as Below; no XY residual). Sketch FullyBehind
    refuses (assembly Beyond+ longitudinal alias of Behind; same
    ``+Y``/``-Y`` as Behind; no XY residual). Sketch RightAligned
    refuses (assembly Aligned+ horizontal; same-side
    ``+X``/``+X``; no XY residual). Sketch AtRight
    refuses (assembly Aligned+ horizontal alias of
    RightAligned; same-side ``+X``/``+X``; no XY
    residual). Sketch LeftAligned
    refuses (assembly Aligned- horizontal; same-side
    ``-X``/``-X``; no XY residual). Sketch AtLeft
    refuses (assembly Aligned- horizontal alias of
    LeftAligned; same-side ``-X``/``-X``; no XY
    residual). Sketch TopAligned
    refuses (assembly Aligned+ vertical; same-side
    ``+Z``/``+Z``; no XY residual). Sketch AtTop
    refuses (assembly Aligned+ vertical alias of
    TopAligned; same-side ``+Z``/``+Z``; no XY
    residual). Sketch BottomAligned
    refuses (assembly Aligned- vertical; same-side
    ``-Z``/``-Z``; no XY residual). Sketch AtBottom
    refuses (assembly Aligned- vertical alias of
    BottomAligned; same-side ``-Z``/``-Z``; no XY
    residual). Sketch FrontAligned
    refuses (assembly Aligned+ depth; same-side
    ``+Y``/``+Y``; no XY residual). Sketch AtFront
    refuses (assembly Aligned+ depth alias of
    FrontAligned; same-side ``+Y``/``+Y``; no XY
    residual). Sketch BackAligned
    refuses (assembly Aligned- depth; same-side
    ``-Y``/``-Y``; no XY residual). Sketch AtBack
    refuses (assembly Aligned- depth alias of
    BackAligned; same-side ``-Y``/``-Y``; no XY
    residual). Sketch Shorter refuses (assembly Taller)
    inverse; no Y-span residual). Sketch Wider refuses
    (assembly horizontal size; no X-span residual).
    Sketch Narrower refuses
    (assembly Wider inverse; no X-span residual).
    Sketch Deeper refuses (assembly longitudinal size;
    no sketch residual). Sketch Shallower refuses
    (assembly Deeper inverse; no sketch residual).
    Sketch Contains refuses (assembly Inside inverse;
    no sketch residual).
    Sketch HorizontallyCentered refuses (assembly one-axis
    +X midplane; no sketch residual).
    Sketch HorizontallyAligned refuses (AIDL Aligned
    horizontal midplane alias of HorizontallyCentered;
    no sketch residual).
    Sketch CenteredHorizontally refuses (AIDL Centered
    horizontal midplane alias of HorizontallyCentered;
    no sketch residual).
    Sketch VerticallyCentered refuses (assembly one-axis
    +Y midplane; no sketch residual).
    Sketch VerticallyAligned refuses (AIDL Aligned
    vertical midplane alias of VerticallyCentered;
    no sketch residual).
    Sketch CenteredVertically refuses (AIDL Centered
    vertical midplane alias of VerticallyCentered;
    no sketch residual).
    Sketch AlignedHorizontally refuses (AIDL Aligned
    horizontal midplane word-order alias of
    HorizontallyAligned; no sketch residual).
    Sketch AlignedVertically refuses (AIDL Aligned
    vertical midplane word-order alias of
    VerticallyAligned; no sketch residual).
    Sketch AlignedLongitudinally refuses (AIDL Aligned
    longitudinal midplane word-order alias of
    LongitudinallyAligned; no sketch residual).
    Sketch CenteredLongitudinally refuses (AIDL Centered
    longitudinal midplane alias of
    LongitudinallyCentered; no sketch residual).
    Sketch CenteredWith refuses (AIDL Centered
    planar combo alias of
    Centered; no distinct sketch residual).
    Sketch LongitudinallyCentered refuses (assembly one-axis)
    +Z midplane; no sketch residual).
    Sketch LongitudinallyAligned refuses (AIDL Aligned
    longitudinal midplane alias of LongitudinallyCentered;
    no sketch residual).
    Sketch HorizontallyInside refuses (assembly one-axis
    ±X nest; no sketch residual).
    Sketch VerticallyInside refuses (assembly one-axis
    ±Y nest; no sketch residual).
    Sketch LongitudinallyInside refuses (assembly one-axis
    ±Z nest; no sketch residual).
    Sketch HorizontallyContains refuses (assembly one-axis
    ±X nest inverse HorizontallyInside; no sketch residual).
    Sketch VerticallyContains refuses (assembly one-axis
    ±Y nest inverse VerticallyInside; no sketch residual).
    Sketch LongitudinallyContains refuses (assembly one-axis
    ±Z nest inverse LongitudinallyInside; no sketch residual).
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
    """
    shape = _aidl.parse_aidl(text)
    kind = shape.get('kind') or 'Solid'
    if kind != 'Solid':
        raise ValueError(
            f'sketch_from_aidl consumes Solid sketch programs, '
            f'not {kind} (Assembly placement is assembly_from_aidl; '
            f'Drawing Structure is solve_aidl)'
        )
    return _aidl._sketch_from_shape(shape)


def _sketch_from_shape(shape: dict) -> tuple[_aidl.Sketch, list[str]]:
    """Rebuild a Sketch from a parsed Solid node (already kind-checked)."""
    skipped: list[str] = []
    entities, constraints = _aidl._flatten_solid(shape, skipped)
    units = _aidl._infer_units(entities, constraints)
    sketch = _aidl.Sketch(
        plane=_aidl.SketchPlane.XY,
        units=units,
        registry=_aidl.ColorRegistry(),
        name=shape.get('name') or 'sketch',
    )
    names = _aidl._add_entities(sketch, entities, skipped)
    for entity in entities:
        if entity.get('kind') == 'Point' and entity.get('fixed'):
            point = names.get(entity.get('name') or '')
            if point is not None:
                sketch.constrain(sketch.fixed_point(point))
    for constraint in constraints:
        _aidl._apply_constraint(sketch, names, constraint, skipped)
    return sketch, skipped
