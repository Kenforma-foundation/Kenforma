"""Extracted helper module `_aidl_core_10` (Wave 6A monolith burn-down)."""

from __future__ import annotations


from kenforma.solver import aidl as _aidl


def solve_aidl(obj, config=None):
    """Consume an ``emit_aidl`` Solid or Assembly through a real solver.

    ``ast`` only — no ``exec``, no live LLM.

    * Solid text → reconstruct a Kenforma ``Sketch`` and run
      ``ConstraintSolver`` (Length / Angle, residual-backed
      kinds including sketch Parallel / Perpendicular when
      both operands are lines and sketch Horizontal / Vertical
      when the operand is a line and sketch Symmetric when
      both operands are points and about is a line and sketch
      Tangent when the pair is circle–line or circle–circle and
      sketch Diameter when the operand is a circle (value is
      2r) and sketch Length when the operand is a line (value
      is the span) and sketch Equal when both operands are
      lines and sketch EqualLength when both operands
      are lines and sketch EqualRadius when both
      operands are circles or arcs and sketch EqualAngle when
      both line-pairs are lines and sketch EqualPointLineDistance when
      the operands are point, line, point, line and sketch LengthRatio when
      both operands are lines and the ratio is a positive
      unitless number and sketch LengthDifference when
      both operands are lines and the difference is a
      nonzero length Quantity and sketch Equation when the authored
      form is ``Equation(Distance(A, B) == span)`` and sketch HorizontallySymmetric when both
      operands are points and sketch VerticallySymmetric when both
      operands are points and sketch Orthogonal when both
      operands are lines and sketch Coincident when both operands are
      points or a point and a curve and sketch AtMidpoint
      when the pair is a point and a line and sketch
      Angle when the operand is a line (unary heading)
      or both operands are lines (two-line value) and
      sketch Fixed when the operand is a point and
      sketch Distance when both operands are points
      (value is the span) and
      sketch Concentric when both operands are
      circles (centre coincidence) and
      sketch Radius when the operand is a
      circle or arc (value is r) and
      sketch OnCurve / PointOn when the pair
      is a point and a line, circle, or reconstructed
      Arc and
      Solid-child Hole ``Diameter`` when the
      operand is a circle (value is the bore / tapped
      tap-drill / cbore / csk), the
      point–point Above / LeftOf
      hinge, sketch
      Taller / Inside when kinds match a residual, and sketch
      Centered; mixed / point / circle Parallel /
      Perpendicular / Horizontal / Vertical / Symmetric, mixed /
      point / line Tangent, line / point Diameter, circle /
      point Length,       mixed / point / circle Equal,
      mixed / point / circle / line-circle EqualLength,
      line / point / line-circle EqualRadius,
      two-line / point / circle / mixed EqualAngle,
      two-arg / two-line / point / circle / mixed
      EqualPointLineDistance, two-line-without-ratio /
      point / circle / mixed LengthRatio, two-line-without-
      difference / point / circle / mixed / unitless /
      zero-difference LengthDifference, bare /
      entity-equality / valueless / Length / Angle /
      Equal* / LengthRatio Equation, line /
      circle / mixed HorizontallySymmetric, line /
      circle / mixed VerticallySymmetric, point /
      circle / mixed Orthogonal, line /
      circle Coincident, point / circle AtMidpoint, point /
      circle Angle, line / circle Fixed, line /
      circle Distance, point / line
      Concentric, line / point
      Radius, two-point / two-line /
      two-circle / line-circle OnCurve /
      PointOn, line / point Hole-child
      Diameter, mixed /
      line-circle Above / LeftOf, mixed /
      point Taller, line-line Inside, mixed / point
      Centered, and sketch Behind / Below / RightOf /
      AbuttingRight / OnRight / AbuttingTop / OnTop / Atop /
      AbuttingFront / OnFront /
      ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack / Shorter
      / Narrower / Deeper / Shallower / Contains /
      HorizontallyCentered / HorizontallyAligned / CenteredHorizontally / VerticallyCentered /
      VerticallyAligned / CenteredVertically / AlignedHorizontally / AlignedVertically / AlignedLongitudinally / CenteredLongitudinally / CenteredWith /
      LongitudinallyCentered / LongitudinallyAligned /
      HorizontallyInside / VerticallyInside /
      LongitudinallyInside / HorizontallyContains /
      VerticallyContains / LongitudinallyContains /
      Higher / Lower / FurtherForward / FurtherBackward /
      ForwardOf / BackwardOf refuse).
    * Assembly text or ``Assembly`` object → reconstruct placement
      mates (Above / LeftOf / InFront / Behind / Below / RightOf /
      AbuttingRight / OnRight / AbuttingTop / OnTop / Atop /
      AbuttingFront / OnFront /
      ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf /
      FullyAbove / FullyInFront / FullyBelow / FullyBehind /
      RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack:
      two-arg flush coincident, third-arg authored
      ``mate_distance``; Behind is inverse InFront; Below is
      inverse Above; RightOf is inverse LeftOf;
      AbuttingRight is AIDL Abutting+ horizontal (same
      ``+X``/``-X`` as RightOf);
      OnRight is AIDL's Abutting+ horizontal alias of
      AbuttingRight (same ``+X``/``-X`` as RightOf);
      AbuttingTop is AIDL Abutting+ vertical (same
      ``+Z``/``-Z`` as Above);
      OnTop is AIDL's Abutting+ vertical alias of
      AbuttingTop (same ``+Z``/``-Z`` as Above);
      Atop is AIDL's third Abutting+ vertical alias of
      AbuttingTop (same ``+Z``/``-Z`` as Above);
      AbuttingFront is AIDL Abutting+ longitudinal (same
      ``+Y``/``-Y`` as InFront);
      OnFront is AIDL's Abutting+ longitudinal alias of
      AbuttingFront (same ``+Y``/``-Y`` as InFront);
      The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
      ToTheRightOf is AIDL Beyond+ horizontal (same)
      ``+X``/``-X`` as RightOf);
      FullyRightOf is AIDL's Beyond+ horizontal alias of
      ToTheRightOf (same ``+X``/``-X`` as RightOf);
      ToTheLeftOf is AIDL Beyond- horizontal (same
      ``+X``/``-X`` as LeftOf);
      FullyLeftOf is AIDL's Beyond- horizontal alias of
      ToTheLeftOf (same ``+X``/``-X`` as LeftOf);
      FullyAbove is AIDL's Beyond- vertical alias of
      Above (same ``+Z``/``-Z`` as Above);
      FullyInFront is AIDL's Beyond- longitudinal alias of
      InFront (same ``+Y``/``-Y`` as InFront);
      FullyBelow is AIDL's Beyond- vertical alias of
      Below (same ``+Z``/``-Z`` as Below);
      FullyBehind is AIDL's Beyond+ longitudinal alias of
      Behind (same ``+Y``/``-Y`` as Behind);
      RightAligned is AIDL Aligned+ horizontal (same-side
      ``+X``/``+X``);
      AtRight is AIDL's Aligned+ horizontal alias of
      RightAligned (same-side ``+X``/``+X``);
      LeftAligned is AIDL Aligned- horizontal (same-side
      ``-X``/``-X``);
      AtLeft is AIDL's Aligned- horizontal alias of
      LeftAligned (same-side ``-X``/``-X``);
      TopAligned is AIDL Aligned+ vertical (same-side
      ``+Z``/``+Z``);
      AtTop is AIDL's Aligned+ vertical alias of
      TopAligned (same-side ``+Z``/``+Z``);
      BottomAligned is AIDL Aligned- vertical (same-side
      ``-Z``/``-Z``);
      AtBottom is AIDL's Aligned- vertical alias of
      BottomAligned (same-side ``-Z``/``-Z``);
      FrontAligned is AIDL Aligned+ depth (same-side
      ``+Y``/``+Y``);
      AtFront is AIDL's Aligned+ depth alias of
      FrontAligned (same-side ``+Y``/``+Y``);
      BackAligned is AIDL Aligned- depth (same-side
      ``-Y``/``-Y``);
      AtBack is AIDL's Aligned- depth alias of
      BackAligned (same-side ``-Y``/``-Y``);
      Shorter is inverse Taller; Narrower is inverse Wider;
      Shallower is inverse Deeper;
      Taller / Wider / Shorter / Narrower / Deeper / Shallower as
      shared minus-face coincident, optional authored plus-face
      size-delta; Inside as planar ``HINGE`` mates, optional
      authored nest clearance; Contains inverse Inside,
      swapped operands; Centered as
      planar ``MIDPLANE`` mates; HorizontallyCentered as
      one-axis ``+X`` ``MIDPLANE``; HorizontallyAligned as
      the Aligned horizontal midplane alias of
      HorizontallyCentered (same ``+X`` ``MIDPLANE``);
      CenteredHorizontally as
      the Centered horizontal midplane alias of
      HorizontallyCentered (same ``+X`` ``MIDPLANE``);
      VerticallyCentered as
      one-axis ``+Y`` ``MIDPLANE``; VerticallyAligned as
      the Aligned vertical midplane alias of
      VerticallyCentered (same ``+Y`` ``MIDPLANE``);
      CenteredVertically as
      the Centered vertical midplane alias of
      VerticallyCentered (same ``+Y`` ``MIDPLANE``);
      AlignedHorizontally as
      the Aligned horizontal midplane word-order alias of
      HorizontallyAligned (same ``+X`` ``MIDPLANE``);
      AlignedVertically as
      the Aligned vertical midplane word-order alias of
      VerticallyAligned (same ``+Y`` ``MIDPLANE``);
      AlignedLongitudinally as
      the Aligned longitudinal midplane word-order alias of
      LongitudinallyAligned (same ``+Z`` ``MIDPLANE``);
      CenteredLongitudinally as
      the Centered longitudinal midplane alias of
      LongitudinallyCentered (same ``+Z`` ``MIDPLANE``);
      CenteredWith as
      the Centered planar combo alias of
      Centered (same ``+X``/``+Z`` ``MIDPLANE``);
      leftover-slot after CenteredWith as empty
      (invented TransverselyAligned / AlignedWith /
      VerticalCenterAligned / HorizontalCenterAligned /
      InsideWith / ContainsWith stay unknown constructors;
      do not invent);
      AbuttingRight as AIDL Abutting+ horizontal
      (same ``+X``/``-X`` as RightOf);
      OnRight as AIDL's Abutting+ horizontal alias of
      AbuttingRight (same ``+X``/``-X`` as RightOf);
      AbuttingTop as AIDL Abutting+ vertical
      (same ``+Z``/``-Z`` as Above);
      OnTop as AIDL's Abutting+ vertical alias of
      AbuttingTop (same ``+Z``/``-Z`` as Above);
      Atop as AIDL's third Abutting+ vertical alias of
      AbuttingTop (same ``+Z``/``-Z`` as Above);
      AbuttingFront as AIDL Abutting+ longitudinal
      (same ``+Y``/``-Y`` as InFront);
      OnFront as AIDL's Abutting+ longitudinal alias of
      AbuttingFront (same ``+Y``/``-Y`` as InFront);
      The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
      LongitudinallyCentered as
      one-axis ``+Z`` ``MIDPLANE``; LongitudinallyAligned as
      the Aligned longitudinal midplane alias of
      LongitudinallyCentered (same ``+Z`` ``MIDPLANE``);
      HorizontallyInside as
      one-axis ``±X`` ``HINGE`` nest; VerticallyInside as
      one-axis ``±Y`` ``HINGE`` nest;       LongitudinallyInside as
      one-axis ``±Z`` ``HINGE`` nest; HorizontallyContains as
      inverse HorizontallyInside, swapped operands;
      VerticallyContains as inverse VerticallyInside,
      swapped operands; LongitudinallyContains as inverse
      LongitudinallyInside, swapped operands) and run
      ``solve_assembly``. An object is emitted first; current
      transforms are the start. The source assembly is not mutated.
    * Drawing text or ``Drawing`` object → walk Solid / Hole /
      Assembly / nested Drawing children through those solvers.
      Drawing-root Hole flattens so Hole-child ``Diameter``
      consumes when the residual matches (unary circle; value
      is 2r). An empty Drawing-root Hole still skips (no
      residual). No sheet residual. An object is emitted first;
      an attached Assembly's current transforms are the start.
      The source drawing is not mutated.
    """
    if _aidl._is_assembly(obj):
        text = _aidl.emit_aidl(obj)
        assembly, skipped = _aidl.assembly_from_aidl(text, source=obj)
        return _aidl._solve_reconstructed_assembly(assembly, skipped, config)
    if _aidl._is_drawing(obj):
        return _aidl._solve_drawing_shape(_aidl.parse_aidl(_aidl.emit_aidl(obj)), config,
                                   source=obj)
    if not isinstance(obj, str):
        raise TypeError(
            f'solve_aidl expects AIDL text, an Assembly, or a Drawing, '
            f'got {type(obj).__name__}'
        )
    shape = _aidl.parse_aidl(obj)
    kind = shape.get('kind') or 'Solid'
    if kind == 'Assembly':
        assembly, skipped = _aidl._assembly_from_shape(shape, None)
        return _aidl._solve_reconstructed_assembly(assembly, skipped, config)
    if kind == 'Drawing':
        return _aidl._solve_drawing_shape(shape, config, source=None)
    if kind != 'Solid':
        raise ValueError(
            f'solve_aidl consumes Solid sketch programs, Assembly '
            f'placement programs, or Drawing Structure programs, '
            f'not {kind}'
        )
    return _aidl._solve_solid_shape(shape, config)


def _assembly_from_shape(shape: dict, source):
    """Build an Assembly from a parsed Assembly shape."""
    from pathlib import Path

    from kenforma.assembly import Assembly, PartInstance

    kind = shape.get('kind') or 'Assembly'
    if kind != 'Assembly':
        raise ValueError(
            f'assembly_from_aidl consumes Assembly programs, not {kind}'
        )
    skipped: list[str] = []
    units = getattr(source, '_units', None) if source is not None else None
    if units is None:
        units = _aidl.UnitSystem(_aidl.inch, _aidl.degree)
    assembly = Assembly(
        name=shape.get('name') or 'assembly',
        units=units,
    )
    source_by_name = {}
    if source is not None:
        for inst in getattr(source, 'instances', ()) or ():
            source_by_name[getattr(inst, 'name', None)] = inst
    names_by_ref = {}
    for child in shape.get('children') or []:
        child_kind = child.get('kind')
        name = child.get('name') or ''
        if child_kind != 'Solid':
            skipped.append(
                f'solve_aidl assembly slice skips {child_kind} child '
                f'{name!r}'
            )
            continue
        ident = child.get('ident') or name
        src = source_by_name.get(name) or source_by_name.get(ident)
        if src is not None:
            inst = PartInstance(
                name,
                getattr(src, 'source_path', Path(f'{name}.kenforma')),
                getattr(src, 'part', None),
                units,
            )
            inst.transform = src.transform.copy()
        else:
            inst = PartInstance(
                name, Path(f'{name}.kenforma'), None, units,
            )
        assembly._instances.append(inst)
        names_by_ref[inst.name] = inst
        if ident and ident not in names_by_ref:
            names_by_ref[ident] = inst
    names = names_by_ref
    for constraint in shape.get('constraints') or []:
        _aidl._apply_assembly_constraint(assembly, names, constraint, skipped)
    return assembly, skipped


def _assembly_operand_pair(ctor: str, args: list, names, skipped: list[str]):
    """``(left_inst, right_inst)`` or None after recording a skip."""
    if len(args) < 2:
        skipped.append(
            f'solve_aidl could not apply {ctor}: need two operands'
        )
        return None
    try:
        left_name = _aidl._as_name(args[0])
        right_name = _aidl._as_name(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')
        return None
    if left_name not in names or right_name not in names:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'unknown instance {left_name!r} or {right_name!r}'
        )
        return None
    return names[left_name], names[right_name]
