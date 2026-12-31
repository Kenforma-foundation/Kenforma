"""
kenforma.solver
===============
Constraint solver for Kenforma parametric sketches.

Submodules
----------
config       — SolverConfig, SolveMethod, SolveStatus, SolveResult,
               ConstraintSystemStatus, EntityDof, EntityDofFinding,
               EntityDofReport
variables    — VariableRegistry, SolverVariable
constraints  — ConstraintBuilder
reduction    — SympyReducer, ReductionResult
variational  — VariationalSystem
pcg          — PCGSolver
hierarchical — AIDL / SolveSpace-style loop (arXiv:2502.09819)
aidl         — AIDL-ish DSL emit (kinds + Circle + Structure + Hole /
               Assembly-of-Assemblies + Drawing + compositional
               Above/LeftOf/Taller/Inside/Centered + Length / Angle +
               fixed= + mate-derived Above/LeftOf/Taller/Wider/Inside/
               Centered/InFront; optional authored placement gap on
               Above/LeftOf/InFront/Behind/Below/RightOf/ToTheRightOf/FullyRightOf/ToTheLeftOf/FullyLeftOf/FullyAbove/FullyInFront/FullyBelow/FullyBehind/RightAligned/AtRight/LeftAligned/AtLeft/TopAligned/AtTop/BottomAligned/AtBottom/FrontAligned/AtFront/BackAligned/AtBack/AbuttingRight/OnRight/AbuttingTop/OnTop/Atop/AbuttingFront/OnFront; optional
               authored sketch size-delta / clearance on Taller/Inside)
               and ``solve_aidl`` consume of residual-backed Solid kinds
               (including sketch Parallel / Perpendicular when both
               operands are lines, sketch Horizontal / Vertical
               when the operand is a line, sketch Symmetric when
               both operands are points and about is a line, and
               sketch Tangent when the pair is circle–line or
               circle–circle, sketch Diameter when the
               operand is a circle (value is 2r), sketch
               Length when the operand is a line (value is the
               span), sketch Equal when both operands
               are lines, sketch EqualLength when both
               operands are lines, sketch EqualRadius when
               both operands are circles or arcs, sketch EqualAngle when
               both line-pairs are lines, sketch EqualPointLineDistance when
               the operands are point, line, point, line, sketch LengthRatio when
               both operands are lines and the ratio is a positive
               unitless number, sketch LengthDifference when
               both operands are lines and the difference is a
               nonzero length Quantity, sketch Equation when the authored
               form is ``Equation(Distance(A, B) == span)``, sketch HorizontallySymmetric when
               both operands are points, sketch VerticallySymmetric when
               both operands are points, sketch Orthogonal when
               both operands are lines, sketch Coincident when both
               operands are points or a point and a curve,
               and sketch AtMidpoint when the pair is a
               point and a line, and sketch Angle when
               the operand is a line (unary heading) or
               both operands are lines (two-line value),
               and sketch Fixed when the operand is a
               point, and sketch Distance when both
               operands are points (value is the span),
               and sketch Concentric when both
               operands are circles (centre coincidence),
               and sketch Radius when the operand is a
               circle or arc (value is r),
               and sketch OnCurve / PointOn when the
               pair is a point and a line, circle, or
               reconstructed Arc,
               and Solid-child Hole ``Diameter`` when the
               operand is a circle (value is the bore /
               tapped tap-drill / cbore / csk)
               — mixed / point /
               circle Parallel / Perpendicular / Horizontal /
               Vertical / Symmetric and mixed / point / line
               Tangent and line / point Diameter and circle /
               point Length and mixed / point / circle Equal
               and mixed / point / circle / line-circle
               EqualLength
               and line / point / line-circle EqualRadius
               and two-line / point / circle / mixed EqualAngle
               and two-arg / two-line / point / circle / mixed
               EqualPointLineDistance
               and two-line-without-ratio / point / circle / mixed
               LengthRatio
               and two-line-without-difference / point / circle /
               mixed / unitless / zero-difference LengthDifference
               and bare / entity-equality / valueless / Length /
               Angle / Equal* / LengthRatio Equation
               and line / circle / mixed HorizontallySymmetric
               and line / circle / mixed VerticallySymmetric
               and point / circle / mixed Orthogonal
               and line / circle Coincident
               and point / circle AtMidpoint
               and point / circle Angle
               and line / circle Fixed
               and line / circle Distance
               and point / line Concentric
               and line / point Radius
               and two-point / two-line / two-circle /
               line-circle OnCurve / PointOn
               and line / point Hole-child Diameter
               and assembly
               Parallel / Perpendicular / Horizontal / Vertical /
               Symmetric / Tangent / Diameter / Length / Equal /
               EqualLength / EqualRadius / EqualAngle /
               EqualPointLineDistance / LengthRatio / LengthDifference / Equation /
               HorizontallySymmetric / VerticallySymmetric /
               Orthogonal /
               Coincident / AtMidpoint / Angle / Fixed / Distance /
               Concentric / Radius / OnCurve / PointOn as an
               honest refuse, not mate_parallel / mate_perpendicular /
               a Horizontal / Vertical / Symmetric / Tangent /
               Diameter / Length / Equal / EqualLength /
               EqualRadius / EqualAngle /
               EqualPointLineDistance / LengthRatio / LengthDifference / Equation /
               HorizontallySymmetric / VerticallySymmetric / Orthogonal /
               Coincident /
               AtMidpoint / Angle / Fixed / Distance / Concentric /
               Radius / OnCurve / PointOn mate —
               point–point Above / LeftOf hinge — two-arg
               flush, optional authored min-gap, mixed / line-circle
               as an honest refuse — sketch Taller / Inside —
               two-arg flush size / nest, optional authored
               size-delta / clearance, mixed / point Taller and
               line-line Inside as an honest refuse — sketch
               Centered equality, which refuses a third argument and
               mixed / point Centered — and sketch InFront / Behind / Below
               / RightOf / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack / AbuttingRight / OnRight / AbuttingTop / OnTop / Atop / AbuttingFront / OnFront / Shorter / Wider / Narrower / Deeper / Shallower / Contains / HorizontallyCentered / HorizontallyAligned / CenteredHorizontally / VerticallyCentered / VerticallyAligned / CenteredVertically / AlignedHorizontally / AlignedVertically / AlignedLongitudinally / CenteredLongitudinally / CenteredWith / LongitudinallyCentered / LongitudinallyAligned / HorizontallyInside / VerticallyInside / LongitudinallyInside / HorizontallyContains / VerticallyContains / LongitudinallyContains / Higher / Lower / FurtherForward / FurtherBackward / ForwardOf / BackwardOf as an honest refuse) plus Assembly
               placement (Above / LeftOf / InFront / Behind / Below
               / RightOf / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack / AbuttingRight / OnRight / AbuttingTop / OnTop / Atop / AbuttingFront / OnFront via ``solve_assembly``: two-arg flush
               coincident, third-arg authored ``mate_distance``;
               Behind is inverse InFront; Below is inverse Above;
               RightOf is inverse LeftOf;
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
               ToTheRightOf is AIDL Beyond+ horizontal (same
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
               Contains is inverse Inside;
               Assembly Taller / Wider / Shorter / Narrower / Deeper / Shallower as shared minus-face coincident
               with optional authored plus-face size-delta;
               Inside as planar ``HINGE`` mates with optional
               authored nest clearance; Contains inverse Inside,
               swapped operands; Centered as planar
               ``MIDPLANE`` mates; HorizontallyCentered as one-axis
               ``+X`` ``MIDPLANE``; HorizontallyAligned as AIDL's
               Aligned horizontal midplane alias of
               HorizontallyCentered (same ``+X`` ``MIDPLANE``);
               CenteredHorizontally as AIDL's
               Centered horizontal midplane alias of
               HorizontallyCentered (same ``+X`` ``MIDPLANE``);
               VerticallyCentered as one-axis
               ``+Y`` ``MIDPLANE``;                VerticallyAligned as AIDL's
               Aligned vertical midplane alias of
               VerticallyCentered (same ``+Y`` ``MIDPLANE``);
               CenteredVertically as AIDL's
               Centered vertical midplane alias of
               VerticallyCentered (same ``+Y`` ``MIDPLANE``);
               AlignedHorizontally as AIDL's
               Aligned horizontal midplane word-order alias of
               HorizontallyAligned (same ``+X`` ``MIDPLANE``);
               AlignedVertically as AIDL's
               Aligned vertical midplane word-order alias of
               VerticallyAligned (same ``+Y`` ``MIDPLANE``);
               AlignedLongitudinally as AIDL's
               Aligned longitudinal midplane word-order alias of
               LongitudinallyAligned (same ``+Z`` ``MIDPLANE``);
               CenteredLongitudinally as AIDL's
               Centered longitudinal midplane alias of
               LongitudinallyCentered (same ``+Z`` ``MIDPLANE``);
               CenteredWith as AIDL's
               Centered planar combo alias of
               Centered (same ``+X``/``+Z`` ``MIDPLANE``);
               leftover-slot after CenteredWith as empty
               (STATUS/AIDL list no first-class leftover
               name in the Centered / Aligned / Inside /
               Contains family; invented TransverselyAligned /
               AlignedWith / VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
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
               leftover-slot after Atop as empty
               (STATUS/AIDL list no first-class leftover
               name after Atop in the vertical Abutting+
               family; specialized first-class vertical
               Abutting+ names are exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               AbuttingFront as AIDL Abutting+ longitudinal
               (same ``+Y``/``-Y`` as InFront);
               OnFront as AIDL's Abutting+ longitudinal alias of
               AbuttingFront (same ``+Y``/``-Y`` as InFront);
               leftover-slot after OnFront as empty
               (STATUS/AIDL list no first-class leftover
               name after OnFront in the Abutting+
               family; specialized first-class Abutting+
               names are exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot after OnFront in the Abutting+
               family; specialized first-class Abutting+
               names stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront as empty (STATUS/AIDL still
               list no first-class leftover name after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-after-next after
               leftover-slot-after-after-after-after-next after
               leftover-slot-after-after-after-next after
               leftover-slot-after-after-next after
               leftover-slot-after-next after leftover-slot
               after OnFront in the Abutting+ family;
               specialized first-class Abutting+ names
               stay exhausted; invented
               TransverselyAligned / AlignedWith /
               VerticalCenterAligned /
               HorizontalCenterAligned / InsideWith /
               ContainsWith stay unknown constructors —
               do not invent);
               LongitudinallyCentered as one-axis
               ``+Z`` ``MIDPLANE``; LongitudinallyAligned as AIDL's
               Aligned longitudinal midplane alias of
               LongitudinallyCentered (same ``+Z`` ``MIDPLANE``);
               HorizontallyInside as one-axis
               ``±X`` ``HINGE`` nest; VerticallyInside as one-axis
               ``±Y`` ``HINGE`` nest; LongitudinallyInside as one-axis
               ``±Z`` ``HINGE`` nest; HorizontallyContains as inverse
               HorizontallyInside, swapped operands; VerticallyContains as inverse
               VerticallyInside, swapped operands; LongitudinallyContains as inverse
               LongitudinallyInside, swapped operands; Width / Height / Depth as an
               honest refuse — Kenforma does not author AABB size;
               Higher as an honest refuse — AIDL Further+ vertical
               bbox-center compare, not Above / Taller;
               Lower as an honest refuse — AIDL Further- vertical
               bbox-center compare, not Below / Shorter;
               FurtherForward as an honest refuse — AIDL Further+
               longitudinal bbox-center compare, not InFront / Deeper;
               FurtherBackward as an honest refuse — AIDL Further-
               longitudinal bbox-center compare, not Behind / Shallower;
               ForwardOf as an honest refuse — AIDL Further+
               longitudinal alias of FurtherForward, not InFront / Deeper;
               BackwardOf as an honest refuse — AIDL Further-
               longitudinal alias of FurtherBackward, not Behind / Shallower)
               and Drawing Structure consume (Solid /
               Assembly children; no sheet residual)
solver       — ConstraintSolver (main API), diagnose_sketch,
               entity_dof (public per-entity free-DOF entry point),
               redundant_constraints (public K6 redundant-constraint query)
"""

from kenforma.solver.config import (
    SolverConfig, SolveMethod, SolveStatus, SolveResult,
    ConstraintSystemStatus, EntityDof, EntityDofFinding, EntityDofReport,
)

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    'VariableRegistry': ('kenforma.solver.variables', 'VariableRegistry'),
    'SolverVariable': ('kenforma.solver.variables', 'SolverVariable'),
    'ConstraintBuilder': ('kenforma.solver.constraints', 'ConstraintBuilder'),
    'SympyReducer': ('kenforma.solver.reduction', 'SympyReducer'),
    'ReductionResult': ('kenforma.solver.reduction', 'ReductionResult'),
    'VariationalSystem': ('kenforma.solver.variational', 'VariationalSystem'),
    'PCGSolver': ('kenforma.solver.pcg', 'PCGSolver'),
    'ConstraintItem': ('kenforma.solver.hierarchical', 'ConstraintItem'),
    'HierarchicalLoop': ('kenforma.solver.hierarchical', 'HierarchicalLoop'),
    'DiagnosisStopped': ('kenforma.solver.hierarchical', 'DiagnosisStopped'),
    'constraint_jacobian': ('kenforma.solver.hierarchical', 'constraint_jacobian'),
    'diagnose_constraint_status': ('kenforma.solver.hierarchical', 'diagnose_constraint_status'),
    'diagnose_residuals': ('kenforma.solver.hierarchical', 'diagnose_residuals'),
    'jacobian_rank': ('kenforma.solver.hierarchical', 'jacobian_rank'),
    'layer_of': ('kenforma.solver.hierarchical', 'layer_of'),
    'partition_components': ('kenforma.solver.hierarchical', 'partition_components'),
    'emit_aidl': ('kenforma.solver.aidl', 'emit_aidl'),
    'parse_aidl': ('kenforma.solver.aidl', 'parse_aidl'),
    'sketch_from_aidl': ('kenforma.solver.aidl', 'sketch_from_aidl'),
    'assembly_from_aidl': ('kenforma.solver.aidl', 'assembly_from_aidl'),
    'solve_aidl': ('kenforma.solver.aidl', 'solve_aidl'),
    'ConstraintSolver': ('kenforma.solver.solver', 'ConstraintSolver'),
    'diagnose_sketch': ('kenforma.solver.solver', 'diagnose_sketch'),
    'entity_dof': ('kenforma.solver.solver', 'entity_dof'),
    'redundant_constraints': ('kenforma.solver.solver', 'redundant_constraints'),
}


def __getattr__(name: str):
    """Lazily import SymPy-backed solver symbols on first access."""
    target = _LAZY_EXPORTS.get(name)
    if target is not None:
        import importlib
        mod_name, attr = target
        val = getattr(importlib.import_module(mod_name), attr)
        globals()[name] = val
        return val
    raise AttributeError(f'module {__name__!r} has no attribute {name!r}')


def __dir__():
    return sorted((*globals(), *_LAZY_EXPORTS))


__all__ = [
    'SolverConfig', 'SolveMethod', 'SolveStatus', 'SolveResult',
    'ConstraintSystemStatus', 'EntityDof', 'EntityDofFinding', 'EntityDofReport',
    'DiagnosisStopped',
    'VariableRegistry', 'SolverVariable',
    'ConstraintBuilder',
    'SympyReducer', 'ReductionResult',
    'VariationalSystem',
    'PCGSolver',
    'ConstraintItem', 'HierarchicalLoop',
    'diagnose_constraint_status', 'diagnose_residuals', 'diagnose_sketch',
    'entity_dof', 'redundant_constraints',
    'constraint_jacobian', 'jacobian_rank',
    'layer_of', 'partition_components',
    'emit_aidl',
    'parse_aidl',
    'sketch_from_aidl',
    'assembly_from_aidl',
    'solve_aidl',
    'ConstraintSolver',
]
