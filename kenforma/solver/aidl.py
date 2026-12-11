"""
kenforma.solver.aidl
====================
AIDL-ish constraint DSL emit (Jones et al., arXiv:2502.09819).

After #672 / #681 / #706: walk a Kenforma sketch and emit Point / Line /
Circle declarations plus ``AddConstraint`` lines for coincident,
parallel, equal, distance, horizontal, vertical, perpendicular, and
the residual kinds that map cleanly onto AIDL constructors:

* midpoint → ``AtMidpoint(point, line)``
* symmetric → ``Symmetric(a, b, about)``
* tangent (circle–line / circle–circle) → ``Tangent(a, b)``
* on_curve (point on line or circle) → ``Coincident(point, curve)``
  (AIDL's point-on-curve spelling). Authored
  ``AddConstraint(OnCurve(P, curve))`` / ``PointOn`` consumes
  as ``sk.on_curve`` when the pair is a point and a line,
  circle, or reconstructed Arc. Two-point / two-line /
  two-circle / line-circle /
  unary / valued OnCurve is an honest refuse — OnCurve is
  not Coincident / Radius / Length / Diameter / Fixed /
  Distance / Equal / Angle / Tangent / Concentric. AIDL
  emit stays ``Coincident`` — ``AddConstraint(OnCurve)`` /
  ``PointOn`` is not invented.
* concentric (two circles) → ``Coincident`` of the two centres
  (AIDL has no Concentric ctor; residual is centre coincidence).
  Authored ``AddConstraint(Concentric(A, B))`` consumes as
  ``sk.concentric`` when A and B are circles. Point / line /
  unary / valued Concentric is an honest refuse — Concentric
  is not Fixed / Length / Angle / Distance / Coincident
  (point-line) / Equal / AtMidpoint.
* ``sk.fixed_point`` → Geometry ``fixed=True`` on the Point
  (AIDL ``Geometry(fixed=)``; deGravity/aidl). Not ``AddConstraint(Fixed)``.
  Authored ``AddConstraint(Fixed(P))`` consumes as
  ``sk.fixed_point`` when P is a point. Line / circle /
  two-entity Fixed is an honest refuse — Fixed is not
  Angle / AtMidpoint / Length / Equal / Coincident.
* ``sk.distance(a, b) == span`` → ``Equation(Distance(a, b) == span)``.
  Authored ``AddConstraint(Distance(A, B, span))`` consumes as
  ``sk.distance`` when A and B are points (value is the
  span). Line / circle / unary / valueless Distance is
  an honest refuse — Distance is not Fixed / Coincident /
  Length / Angle / Equal / AtMidpoint.
* ``sk.radius`` on a circle → ``Diameter`` (AIDL unary; value is 2r).
  Authored ``AddConstraint(Radius(C, span))`` consumes as
  ``sk.radius`` when C is a circle or arc (value is r).
  Line / point / unary / two-entity Radius is an honest
  refuse — Radius is not Concentric / Coincident / Length /
  Diameter / Fixed / Distance / Equal / Angle / Tangent.
  AIDL has no Radius ctor — emit stays ``Diameter`` (2r).
* ``sk.length`` on a line → ``Length`` (unary; the span). AIDL has
  no Length ctor — Kenforma spells it like ``Diameter``.
  ``reference=True`` length / distance / angle / radius are not
  emitted (K4: a reference is measured, not a driving residual).
* ``sk.equal`` on two lines → ``Equal``. Authored
  ``AddConstraint(EqualLength(A, B))`` (deGravity/aidl) consumes
  as ``sk.equal`` when both operands are lines. Line–circle /
  line–arc / circle–circle / point / unary / valued
  EqualLength is an honest refuse — EqualLength is not
  Equal-on-circles / Length / Diameter / Tangent /
  Radius / Hole Diameter, and a line–circle pair does
  not invent circumference-as-length. Authored
  ``AddConstraint(EqualRadius(A, B))`` (deGravity/aidl)
  consumes as ``sk.equal`` when both operands are circles
  or arcs. Line–line / line–circle / line–arc / point /
  unary / valued EqualRadius is an honest refuse —
  EqualRadius is not EqualLength / Length / Diameter /
  Tangent / Radius / Hole Diameter, and a line–circle
  pair does not invent circumference-as-radius. AIDL
  emit stays ``Equal`` — ``AddConstraint(EqualLength)``
  / ``EqualRadius`` are not invented.
  Authored ``AddConstraint(EqualAngle(A1, B1, A2, B2))``
  (deGravity/aidl) consumes as ``sk.equal_angle`` when
  all four operands are lines. Two-line / point /
  circle / mixed / unary / valued EqualAngle is an
  honest refuse — EqualAngle is not Angle / Equal /
  EqualLength / EqualRadius / Length / Diameter /
  Hole Diameter, and a two-line pair does not invent
  Parallel or a numeric Angle. AIDL emit of
  ``sk.angle`` stays ``Angle`` — ``AddConstraint(EqualAngle)``
  is not invented. Emit of ``sk.equal_angle`` stays
  skipped (do not invent ``EqualAngle()``).
  Authored ``AddConstraint(EqualPointLineDistance(P1, L1, P2, L2))``
  (deGravity/aidl) consumes as ``sk.equal_point_line_distance``
  when the operands are point, line, point, line.
  Two-arg / two-line / point / circle / mixed / unary /
  valued EqualPointLineDistance is an honest refuse —
  EqualPointLineDistance is not Distance / OnCurve /
  Equal / EqualLength / EqualRadius / EqualAngle /
  Length / Diameter / Hole Diameter, and a two-arg
  point–line pair does not invent Distance or OnCurve.
  AIDL emit of ``sk.distance`` stays
  ``Equation(Distance)`` — ``AddConstraint(EqualPointLineDistance)``
  is not invented. Emit of ``sk.equal_point_line_distance``
  stays skipped (do not invent ``EqualPointLineDistance()``).
  Authored ``AddConstraint(LengthRatio(L1, L2, ratio))``
  (deGravity/aidl) consumes as ``sk.length_ratio`` when
  both operands are lines and ratio is a positive
  unitless number. The length of L2 is ratio times
  the length of L1. Two-line-without-ratio / point /
  circle / mixed / unary / valued-length / four-point
  LengthRatio is an honest refuse — LengthRatio is
  not Equal / EqualLength / Length / Diameter /
  Distance / EqualRadius / EqualAngle / Hole
  Diameter, and a two-line pair does not invent
  Equal or EqualLength. Four-point forms do not
  invent unnamed lines. AIDL emit of ``sk.equal``
  stays ``Equal`` and ``sk.length`` stays
  ``Length`` — ``AddConstraint(LengthRatio)`` is
  not invented. Emit of ``sk.length_ratio`` stays
  skipped (do not invent ``LengthRatio()``).
  Authored ``AddConstraint(LengthDifference(L1, L2, difference))``
  (deGravity/aidl) consumes as ``sk.length_difference``
  when both operands are lines and difference is a
  nonzero length Quantity. The length of L1 minus the
  length of L2 is that difference. Two-line-without-
  difference / point / circle / mixed / unary /
  unitless / four-point / zero-difference
  LengthDifference is an honest refuse —
  LengthDifference is not Equal / EqualLength /
  Length / LengthRatio / Diameter / Distance /
  EqualRadius / EqualAngle / Hole Diameter /
  Orthogonal, and a two-line pair does not invent
  Equal or EqualLength. A unitless number does not
  invent LengthRatio. A zero difference does not
  invent Equal. Four-point forms do not invent
  unnamed lines. AIDL emit of ``sk.equal`` stays
  ``Equal`` and ``sk.length`` stays ``Length`` —
  ``AddConstraint(LengthDifference)`` is not
  invented. Emit of ``sk.length_difference`` stays
  skipped (do not invent ``LengthDifference()``).
  Authored ``AddConstraint(Equation(Distance(A, B) == span))``
  (deGravity/aidl GeneralConstraint) consumes as
  ``sk.distance`` when both operands are points and
  span is a length Quantity. Bare / entity-equality /
  valueless / Length / Angle / Equal / EqualLength /
  EqualRadius / EqualAngle / EqualPointLineDistance /
  LengthRatio / extra-arg Equation is an honest
  refuse — Equation is not Length / Equal /
  LengthRatio / Coincident / Angle / Diameter /
  Radius, and ``Distance == Distance`` does not
  invent EqualPointLineDistance. AIDL emit of
  ``sk.distance`` stays ``Equation(Distance)`` —
  ``Equation(Length)`` / ``Equation(Equal)`` /
  ``Equation(LengthRatio)`` are not invented.
  Emit of ``sk.length`` stays ``Length``.
* ``sk.angle(a, b) == theta`` → ``Angle(a, b, theta)`` (Jones et al.;
  deGravity/aidl). Unary ``sk.angle(a) == theta`` (from +X) is
  ``Angle(a, theta)``.

Two or more disjoint emittable groups nest as ``Structure`` children.
One group stays flat. Isolated ``fixed_point`` constraints participate
in grouping, so two disjoint pins nest.

Lead-named Structure constructors (Jones et al.; deGravity/aidl):

* ``Part.hole`` stamps → ``Hole`` children (circle + ``Diameter``
  from ``hole_diameter_si`` — clearance bore, or the
  tapped tap-drill; counterbore / countersink sibling
  circles + ``Diameter`` from ``hole_counterbore_dia_si`` /
  ``hole_countersink_dia_si`` on the same Hole — a second
  Hole() ctor is not invented). Spotface is not a
  ``Part.hole`` kind and is not stamped — a spotface
  Diameter is not invented. Authored Hole-child
  ``Diameter`` consumes as the unary circle residual
  (value is the bore / tapped tap-drill / cbore / csk,
  2r) when the operand is a circle. Line / point /
  two-entity / unary / valued Hole Diameter is an honest
  refuse — Hole Diameter is not OnCurve / Radius /
  Coincident / Length / Fixed / Distance / Equal / Angle /
  Tangent / Concentric, and a mismatched tapped / cbore /
  csk Diameter does not invent bore Diameter or
  thread-major Diameter. Drawing-root Hole flattens
  so authored Hole-child ``Diameter`` can consume when
  the residual matches (unary circle; value is 2r).
  An empty Drawing-root Hole still skips (no residual
  — not a fake bore / tapped / cbore / csk). Assembly
  Hole stays skipped (not a mate; no AABB invent).
  Decision 9 unchanged — emit does not build a boolean.
* ``Assembly`` instances → root ``Assembly`` with ``Solid`` children.
  An instance whose payload is itself an ``Assembly`` nests as
  Assembly-of-Assemblies (Jones et al.; deGravity/aidl). A
  ``Drawing`` payload nests as a ``Drawing`` child.
* ``kenforma.drawing.Drawing`` → root ``Drawing`` with ``Solid`` /
  ``Assembly`` children from ``part_refs`` (and a duck-typed
  ``.assembly``). AIDL Drawing is a Structure, not a Kenforma sheet
  backend.

Compositional constraints (Jones et al.; deGravity/aidl):

* ``sk.above(a, b)`` → ``AddConstraint(Above(…))``
  (optional authored length: ``Above(a, b, 0.375 * inch)``)
* ``sk.left_of(a, b)`` → ``AddConstraint(LeftOf(…))``
  (same optional min-gap)
* ``sk.taller(a, b)`` → ``AddConstraint(Taller(…))``
* ``sk.inside(a, b)`` → ``AddConstraint(Inside(…))``
  (planar combo: HorizontallyInside + VerticallyInside)
* ``sk.centered(a, b)`` → ``AddConstraint(Centered(…))``
  (planar combo: HorizontallyCentered + VerticallyCentered)

These sit on the parent Solid and do not union SolveSpace groups.
When both operands live in different Structure children the line
names those children (``Above(g1, g0)``); otherwise entity names.

Assembly compositional-from-mates (not inferred AABB):

* ``mate_coincident`` / ``mate_distance`` on opposing canonical
  faces ``+Z``/``-Z`` → ``Above`` (the instance that named ``-Z``
  sits on the ``+Z`` side of the other). A nonzero authored
  ``mate_distance`` writes a third length argument
  (``Above(a, b, 0.375 * inch)``). Two-arg ``Above`` stays flush.
  Paper AIDL has no offset — Kenforma carries the authored gap
  and never invents one.
* Same kinds on opposing ``+X``/``-X`` → ``LeftOf`` (the instance
  that named ``+X`` sits left of the other). Same optional gap.
* Same kinds on opposing ``+Y``/``-Y`` → ``InFront`` (the instance
  that named ``-Y`` sits on the ``+Y`` side of the other; AIDL
  longitudinal ``InFront``, same operand rule as ``Above``).
  Same optional gap.
* Same-sign ``+Z``/``+Z`` plus ``-Z``/``-Z`` mates on one pair →
  ``Taller`` when the authored offsets make one Z-span larger.
  The span difference is an optional third length
  (``Taller(a, b, 1.0 * inch)``). Two-arg ``Taller`` stays the
  minus-face datum — the plus-face gap is never invented.
  Paper AIDL Taller is two-ref (``has_val=False``); Kenforma
  carries the authored Quantity only.
* Same-sign ``+X``/``+X`` plus ``-X``/``-X`` → ``Wider`` the same
  way (optional authored plus-face size-delta).
* Same-sign ``+Y``/``+Y`` plus ``-Y``/``-Y`` → ``Deeper`` the same
  way (optional authored plus-face size-delta). Shallower is
  not invented from AABB or pose — authored Shallower is a
  consume spelling (inverse Deeper).
* Same-sign ±X **and** ±Z extents on one pair → ``Inside`` when
  one instance is strictly enclosed on both axes (AIDL planar
  ``Inside``). Contains is not invented from AABB or pose —
  authored Contains is a consume spelling (inverse Inside).
  One authored nest clearance writes a third
  length when all four inward offsets agree; differing
  per-face offsets stay two-arg — a min / AABB is not
  invented. ``Centered`` when midplanes align on both axes
  (AIDL planar ``Centered``). One axis alone is not the combo.

Face names are the author-written signal. Named (non-canonical)
faces, axis mates, and instance transforms / ``bbox_si`` are
skipped — emit does not infer a relation from AABB or pose.
Point–point ``sk.above`` / ``sk.left_of`` have a hinge residual
(``max(0, ·)``; already-satisfied is inactive). An authored
third-arg length Quantity is a min-gap (``ay ≥ by + gap`` /
``ax + gap ≤ bx``); two-arg stays the flush hinge. Paper AIDL
has no offset — Kenforma carries the authored Quantity and
never invents one. Sketch ``sk.taller`` (two lines: Y-span;
two circles: radius) and ``sk.inside`` (two circles:
``d + r_inner ≤ r_outer``) use the same hinge. An authored
third-arg length is a min size-delta (``ha ≥ hb + delta`` /
``r_a ≥ r_b + delta``) or min nest clearance
(``d + r_inner + clearance ≤ r_outer``); two-arg stays the
flush size / nest. Paper AIDL Taller / Inside are two-ref
(``has_val=False``) — Kenforma carries the authored Quantity
and never invents one. Sketch ``sk.centered`` is an equality
(two circles: centres; two lines: midpoints). A third
argument is refused — AIDL Centered is midplane equality, not
a size ctor. Mixed / point Taller, line-line Inside, mixed /
point Centered, and mixed / line-circle Above / LeftOf
consume when the geometry kinds match a residual, or
honest-refuse (no AABB / invented size). Authored sketch
  ``InFront`` is an honest refuse — InFront is assembly
  longitudinal (opposing ``+Y``/``-Y``), not a
  sketch XY hinge (no AABB invent). Authored sketch
  ``Behind`` is an honest refuse — Behind is assembly
  longitudinal (inverse InFront on ``+Y``/``-Y``), not a
  sketch XY hinge (no AABB invent). Authored sketch
  ``Below`` is an honest refuse — Below is assembly
  vertical (inverse Above on ``+Z``/``-Z``), not a
  sketch XY hinge (no AABB invent).   Authored sketch
  ``RightOf`` is an honest refuse — RightOf is assembly
  horizontal (inverse LeftOf on ``+X``/``-X``), not a
  sketch XY hinge (no AABB invent).   Authored sketch
  ``AbuttingRight`` is an honest refuse — AbuttingRight is
  AIDL Abutting+ horizontal (same ``+X``/``-X`` as
  RightOf), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``OnRight`` is an honest refuse — OnRight is
  AIDL's Abutting+ horizontal alias of AbuttingRight
  (same ``+X``/``-X`` as RightOf), not a sketch XY
  hinge (no AABB invent).
  Authored sketch
  ``AbuttingTop`` is an honest refuse — AbuttingTop is
  AIDL Abutting+ vertical (same ``+Z``/``-Z`` as
  Above), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``OnTop`` is an honest refuse — OnTop is
  AIDL's Abutting+ vertical alias of AbuttingTop
  (same ``+Z``/``-Z`` as Above), not a sketch XY
  hinge (no AABB invent).
  Authored sketch
  ``Atop`` is an honest refuse — Atop is
  AIDL's third Abutting+ vertical alias of
  AbuttingTop (same ``+Z``/``-Z`` as Above), not a
  sketch XY hinge (no AABB invent).
  Authored sketch
  ``AbuttingFront`` is an honest refuse — AbuttingFront is
  AIDL Abutting+ longitudinal (same ``+Y``/``-Y`` as
  InFront), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``OnFront`` is an honest refuse — OnFront is
  AIDL's Abutting+ longitudinal alias of AbuttingFront
  (same ``+Y``/``-Y`` as InFront), not a sketch XY
  hinge (no AABB invent).
  Authored sketch
  ``ToTheRightOf`` is an honest refuse — ToTheRightOf is
  assembly Beyond+ horizontal (same ``+X``/``-X`` as
  RightOf), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``FullyRightOf`` is an honest refuse — FullyRightOf is
  AIDL's Beyond+ horizontal alias of ToTheRightOf (same
  ``+X``/``-X`` as RightOf), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``ToTheLeftOf`` is an honest refuse — ToTheLeftOf is
  assembly Beyond- horizontal (same ``+X``/``-X`` as
  LeftOf), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``FullyLeftOf`` is an honest refuse — FullyLeftOf is
  AIDL's Beyond- horizontal alias of ToTheLeftOf (same
  ``+X``/``-X`` as LeftOf), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``FullyAbove`` is an honest refuse — FullyAbove is
  AIDL's Beyond- vertical alias of Above (same
  ``+Z``/``-Z`` as Above), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``FullyInFront`` is an honest refuse — FullyInFront is
  AIDL's Beyond- longitudinal alias of InFront (same
  ``+Y``/``-Y`` as InFront), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``FullyBelow`` is an honest refuse — FullyBelow is
  AIDL's Beyond- vertical alias of Below (same
  ``+Z``/``-Z`` as Below), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``FullyBehind`` is an honest refuse — FullyBehind is
  AIDL's Beyond+ longitudinal alias of Behind (same
  ``+Y``/``-Y`` as Behind), not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``RightAligned`` is an honest refuse — RightAligned is
  AIDL Aligned+ horizontal (same-side ``+X``/``+X``),
  not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``AtRight`` is an honest refuse — AtRight is
  AIDL's Aligned+ horizontal alias of RightAligned
  (same-side ``+X``/``+X``), not a sketch XY hinge
  (no AABB invent).
  Authored sketch
  ``LeftAligned`` is an honest refuse — LeftAligned is
  AIDL Aligned- horizontal (same-side ``-X``/``-X``),
  not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``AtLeft`` is an honest refuse — AtLeft is
  AIDL's Aligned- horizontal alias of LeftAligned
  (same-side ``-X``/``-X``), not a sketch XY hinge
  (no AABB invent).
  Authored sketch
  ``TopAligned`` is an honest refuse — TopAligned is
  AIDL Aligned+ vertical (same-side ``+Z``/``+Z``),
  not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``AtTop`` is an honest refuse — AtTop is
  AIDL's Aligned+ vertical alias of TopAligned
  (same-side ``+Z``/``+Z``), not a sketch XY hinge
  (no AABB invent).
  Authored sketch
  ``BottomAligned`` is an honest refuse — BottomAligned is
  AIDL Aligned- vertical (same-side ``-Z``/``-Z``),
  not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``AtBottom`` is an honest refuse — AtBottom is
  AIDL's Aligned- vertical alias of BottomAligned
  (same-side ``-Z``/``-Z``), not a sketch XY hinge
  (no AABB invent).
  Authored sketch
  ``FrontAligned`` is an honest refuse — FrontAligned is
  AIDL Aligned+ depth (same-side ``+Y``/``+Y``),
  not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``AtFront`` is an honest refuse — AtFront is
  AIDL's Aligned+ depth alias of FrontAligned
  (same-side ``+Y``/``+Y``), not a sketch XY hinge
  (no AABB invent).
  Authored sketch
  ``BackAligned`` is an honest refuse — BackAligned is
  AIDL Aligned- depth (same-side ``-Y``/``-Y``),
  not a sketch XY hinge (no AABB invent).
  Authored sketch
  ``AtBack`` is an honest refuse — AtBack is
  AIDL's Aligned- depth alias of BackAligned
  (same-side ``-Y``/``-Y``), not a sketch XY hinge
  (no AABB invent).
  Authored sketch
  ``Shorter`` is an honest refuse — Shorter is assembly
  vertical size (inverse Taller on ``-Z``/``+Z``), not
  a sketch Y-span residual (no AABB invent). Authored sketch
  ``Wider`` is an honest refuse — Wider is assembly
  horizontal size (same-sign ``-X``/``+X``), not a
  sketch X-span residual (no AABB invent). Authored sketch
  ``Narrower`` is an honest refuse — Narrower is assembly
  horizontal size (inverse Wider on ``-X``/``+X``), not
  a sketch X-span residual (no AABB invent). Authored sketch
  ``Deeper`` is an honest refuse — Deeper is assembly
  longitudinal size (same-sign ``-Y``/``+Y``), not a
  sketch residual (no AABB invent). Authored sketch
  ``Shallower`` is an honest refuse — Shallower is assembly
  longitudinal size (inverse Deeper on ``-Y``/``+Y``), not
  a sketch residual (no AABB invent).   Authored sketch
  ``Contains`` is an honest refuse — Contains is assembly
  planar nest (inverse Inside on ``±X``/``±Z``), not a
  sketch residual (no AABB invent). Authored sketch
  ``HorizontallyCentered`` is an honest refuse —
  HorizontallyCentered is assembly one-axis midplane
  (``+X``), not the sketch planar-combo residual (no
  AABB invent). Authored sketch
  ``HorizontallyAligned`` is an honest refuse —
  HorizontallyAligned is AIDL's Aligned horizontal
  midplane alias of HorizontallyCentered (same
  ``+X`` midplane), not the sketch planar-combo
  residual (no AABB invent). Authored sketch
  ``CenteredHorizontally`` is an honest refuse —
  CenteredHorizontally is AIDL's Centered horizontal
  midplane alias of HorizontallyCentered (same
  ``+X`` midplane), not the sketch planar-combo
  residual (no AABB invent). Authored sketch
  ``VerticallyCentered`` is an honest refuse —
  VerticallyCentered is assembly one-axis midplane
  (``+Y``), not the sketch planar-combo residual (no
  AABB invent). Authored sketch
  ``VerticallyAligned`` is an honest refuse —
  VerticallyAligned is AIDL's Aligned vertical
  midplane alias of VerticallyCentered (same
  ``+Y`` midplane), not the sketch planar-combo
  residual (no AABB invent). Authored sketch
  ``CenteredVertically`` is an honest refuse —
  CenteredVertically is AIDL's Centered vertical
  midplane alias of VerticallyCentered (same
  ``+Y`` midplane), not the sketch planar-combo
  residual (no AABB invent). Authored sketch
  ``AlignedHorizontally`` is an honest refuse —
  AlignedHorizontally is AIDL's Aligned horizontal
  midplane word-order alias of HorizontallyAligned
  (same ``+X`` midplane as HorizontallyCentered),
  not the sketch planar-combo residual (no AABB
  invent). Authored sketch
  ``AlignedVertically`` is an honest refuse —
  AlignedVertically is AIDL's Aligned vertical
  midplane word-order alias of VerticallyAligned
  (same ``+Y`` midplane as VerticallyCentered),
  not the sketch planar-combo residual (no AABB
  invent). Authored sketch
  ``AlignedLongitudinally`` is an honest refuse —
  AlignedLongitudinally is AIDL's Aligned longitudinal
  midplane word-order alias of LongitudinallyAligned
  (same ``+Z`` midplane as LongitudinallyCentered),
  not the sketch planar-combo residual (no AABB
  invent). Authored sketch
  ``CenteredLongitudinally`` is an honest refuse —
  CenteredLongitudinally is AIDL's Centered longitudinal
  midplane alias of LongitudinallyCentered
  (same ``+Z`` midplane as LongitudinallyCentered),
  not the sketch planar-combo residual (no AABB
  invent). Authored sketch
  ``CenteredWith`` is an honest refuse —
  CenteredWith is AIDL's Centered planar combo
  alias of Centered (same ``+X``/``+Z`` midplanes as
  Centered), not a distinct sketch residual (no AABB
  invent). The leftover-slot after CenteredWith is
  empty — STATUS/AIDL list no first-class leftover
  name in the Centered / Aligned / Inside / Contains
  family. Invented TransverselyAligned / AlignedWith /
  VerticalCenterAligned / HorizontalCenterAligned /
  InsideWith / ContainsWith stay unknown constructors
  (do not invent consume). The next unused first-class
  leftover after leftover-slot is AbuttingRight (AIDL
  Abutting+ horizontal; same ``+X``/``-X`` as RightOf).
  OnRight is AIDL's Abutting+ horizontal alias of
  AbuttingRight (same ``+X``/``-X`` as RightOf).
  AbuttingTop is AIDL Abutting+ vertical (same
  ``+Z``/``-Z`` as Above). OnTop is AIDL's
  Abutting+ vertical alias of AbuttingTop (same
  ``+Z``/``-Z`` as Above).   Atop is AIDL's
  third Abutting+ vertical alias of AbuttingTop
  (same ``+Z``/``-Z`` as Above).
  AbuttingFront is AIDL Abutting+ longitudinal (same
  ``+Y``/``-Y`` as InFront). OnFront is AIDL's Abutting+
  longitudinal alias of AbuttingFront (same ``+Y``/``-Y``
  as InFront).
  The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
  Authored sketch
  ``LongitudinallyCentered`` is an honest refuse —
  LongitudinallyCentered is assembly one-axis midplane
  (``+Z``), not the sketch planar-combo residual (no
  AABB invent). Authored sketch
  ``LongitudinallyAligned`` is an honest refuse —
  LongitudinallyAligned is AIDL's Aligned longitudinal
  midplane alias of LongitudinallyCentered (same
  ``+Z`` midplane), not the sketch planar-combo
  residual (no AABB invent). Authored sketch
  ``HorizontallyInside`` is an honest refuse —
  HorizontallyInside is assembly one-axis nest
  (``±X``), not the sketch planar-combo residual (no
  AABB invent). Authored sketch
  ``VerticallyInside`` is an honest refuse —
  VerticallyInside is assembly one-axis nest
  (``±Y``), not the sketch planar-combo residual (no
  AABB invent). Authored sketch
  ``LongitudinallyInside`` is an honest refuse —
  LongitudinallyInside is assembly one-axis nest
  (``±Z``), not the sketch planar-combo residual (no
  AABB invent). Authored sketch
  ``HorizontallyContains`` is an honest refuse —
  HorizontallyContains is assembly one-axis nest
  (inverse HorizontallyInside on ``±X``), not the
  sketch planar-combo residual (no AABB invent).
  Authored sketch
  ``VerticallyContains`` is an honest refuse —
  VerticallyContains is assembly one-axis nest
  (inverse VerticallyInside on ``±Y``), not the
  sketch planar-combo residual (no AABB invent).
  Authored sketch
  ``LongitudinallyContains`` is an honest refuse —
  LongitudinallyContains is assembly one-axis nest
  (inverse LongitudinallyInside on ``±Z``), not the
  sketch planar-combo residual (no AABB invent).
  Authored ``Higher`` is an honest refuse on Solid /
  Assembly / Drawing — Higher is AIDL Further+ vertical
  bbox-center compare (deGravity/aidl), not Kenforma
  ``Above`` placement and not ``Taller`` size (no AABB
  invent).
  Authored ``Lower`` is an honest refuse on Solid /
  Assembly / Drawing — Lower is AIDL Further- vertical
  bbox-center compare (deGravity/aidl), not Kenforma
  ``Below`` placement and not ``Shorter`` size (no AABB
  invent).
  Authored ``FurtherForward`` is an honest refuse on Solid /
  Assembly / Drawing — FurtherForward is AIDL Further+
  longitudinal bbox-center compare (deGravity/aidl), not
  Kenforma ``InFront`` placement and not ``Deeper`` size
  (no AABB invent).
  Authored ``FurtherBackward`` is an honest refuse on Solid /
  Assembly / Drawing — FurtherBackward is AIDL Further-
  longitudinal bbox-center compare (deGravity/aidl), not
  Kenforma ``Behind`` placement and not ``Shallower`` size
  (no AABB invent).
  Authored ``ForwardOf`` is an honest refuse on Solid /
  Assembly / Drawing — ForwardOf is AIDL's Further+
  longitudinal alias of FurtherForward (deGravity/aidl), not
  Kenforma ``InFront`` placement and not ``Deeper`` size
  (no AABB invent).
  Authored ``BackwardOf`` is an honest refuse on Solid /
  Assembly / Drawing — BackwardOf is AIDL's Further-
  longitudinal alias of FurtherBackward (deGravity/aidl), not
  Kenforma ``Behind`` placement and not ``Shallower`` size
  (no AABB invent).
  Authored ``Arc(center, start, end)`` (Jones et al.;
  deGravity/aidl) reconstructs as ``sk.arc`` when the three
  operands are points and the start / end radii match.
  Line / circle / unary / two-arg / valued / extra-arg
  Arc is an honest refuse — Arc is not Circle /
  Diameter / Radius / Length / OnCurve / Hole Diameter
  (no AABB invent). A mismatched start / end radius
  does not invent a Circle or a Diameter. Coincident
  start / end does not invent a full Circle. Kenforma
  ``SketchArc`` emit stays skipped — start / end are
  not named points, and minting them would invent
  geometry. Kenforma ``sk.equal`` emit stays
  ``Equal`` — ``EqualLength`` / ``EqualRadius`` are
  not invented.   Kenforma ``sk.angle`` emit stays
  ``Angle`` — ``EqualAngle`` is not invented.
  Kenforma ``sk.equal_angle`` emit stays skipped.
  Kenforma ``sk.distance`` emit stays
  ``Equation(Distance)`` — ``EqualPointLineDistance``
  is not invented. Kenforma
  ``sk.equal_point_line_distance`` emit stays skipped.
  Kenforma ``sk.equal`` emit stays ``Equal`` and
  ``sk.length`` emit stays ``Length`` —
  ``LengthRatio`` is not invented. Kenforma
  ``sk.length_ratio`` emit stays skipped.
  Kenforma ``sk.equal`` emit stays ``Equal`` and
  ``sk.length`` emit stays ``Length`` —
  ``LengthDifference`` is not invented. Kenforma
  ``sk.length_difference`` emit stays skipped.
  Authored ``Equation(Distance(A, B) == span)`` consumes
  as ``sk.distance`` when both operands are points and
  span is a length Quantity. Bare / entity-equality /
  valueless / Length / Angle / Equal* / LengthRatio
  Equation is an honest refuse — Equation is not
  Length / Equal / LengthRatio / Coincident (no
  AABB invent). Kenforma ``sk.distance`` emit stays
  ``Equation(Distance)`` — ``Equation(Length)`` /
  ``Equation(Equal)`` / ``Equation(LengthRatio)``
  are not invented.
  Authored ``AddConstraint(HorizontallySymmetric(A, B))``
  (deGravity/aidl) consumes as ``sk.horizontally_symmetric``
  when both operands are points. The pair mirrors
  across the sketch v-axis (Kenforma Y-axis /
  ``x=0``). Line / circle / mixed / unary / valued /
  three-arg HorizontallySymmetric is an honest
  refuse — HorizontallySymmetric is not Symmetric /
  Coincident / Horizontal / Vertical / Equal /
  Length / Diameter / Hole Diameter, and a two-point
  pair does not invent an about-line (that is
  Symmetric). AIDL emit of ``sk.symmetric`` stays
  ``Symmetric`` — ``AddConstraint(HorizontallySymmetric)``
  is not invented. Emit of ``sk.horizontally_symmetric``
  stays skipped (do not invent ``HorizontallySymmetric()``).
  Authored ``AddConstraint(VerticallySymmetric(A, B))``
  (deGravity/aidl) consumes as ``sk.vertically_symmetric``
  when both operands are points. The pair mirrors
  across the sketch h-axis (Kenforma X-axis /
  ``y=0``). Line / circle / mixed / unary / valued /
  three-arg VerticallySymmetric is an honest
  refuse — VerticallySymmetric is not Symmetric /
  Coincident / Horizontal / Vertical / Equal /
  Length / Diameter / Hole Diameter /
  HorizontallySymmetric, and a two-point
  pair does not invent an about-line (that is
  Symmetric).   AIDL emit of ``sk.symmetric`` stays
  ``Symmetric`` — ``AddConstraint(VerticallySymmetric)``
  is not invented. Emit of ``sk.vertically_symmetric``
  stays skipped (do not invent ``VerticallySymmetric()``).
  Authored ``AddConstraint(Orthogonal(A, B))``
  (Jones et al.; deGravity/aidl) consumes as
  ``sk.perpendicular`` when both operands are
  lines. Orthogonal is AIDL's Perpendicular
  synonym (two-line residual; dot = 0). Point /
  circle / mixed / unary / valued / three-arg
  Orthogonal is an honest refuse — Orthogonal
  is not Symmetric / Coincident / Horizontal /
  Vertical / Equal / Length / Diameter / Hole
  Diameter / HorizontallySymmetric /
  VerticallySymmetric, and a two-line pair
  does not invent an about-line (that is
  Symmetric). AIDL emit of ``sk.perpendicular``
  stays ``Perpendicular`` — ``AddConstraint(Orthogonal)``
  is not invented.
  Authored ``AddConstraint(LengthDifference(A, B, difference))``
  (deGravity/aidl) consumes as ``sk.length_difference``
  when both operands are lines and difference is a
  nonzero length Quantity (``|L1| − |L2|``). Point /
  circle / mixed / unary / unitless / valued-without-
  two-lines / three-arg-entity / four-point /
  zero-difference LengthDifference is an honest
  refuse — LengthDifference is not Symmetric /
  Coincident / Horizontal / Vertical / Equal /
  EqualLength / Length / LengthRatio / Diameter /
  Hole Diameter / HorizontallySymmetric /
  VerticallySymmetric / Orthogonal, and a two-line
  pair does not invent Equal or an about-line
  (that is Symmetric). AIDL emit of ``sk.equal``
  stays ``Equal`` and ``sk.length`` stays
  ``Length`` — ``AddConstraint(LengthDifference)``
  is not invented. Emit of ``sk.length_difference``
  stays skipped (do not invent ``LengthDifference()``).
``SketchCurve`` and mixed unsupported pairs stay skipped.
No live LLM.

``parse_aidl`` recovers a Structure-tree shape from the emitted
program (``ast`` only — no ``exec``, no solve).

``solve_aidl`` consumes three roots:

* Solid — parse (ast only) → reconstruct a Kenforma ``Sketch``
  (Structure children flatten) → ``ConstraintSolver``. Length /
  Angle / Fixed / Distance / Concentric / Radius / OnCurve / PointOn / EqualLength / EqualRadius / EqualAngle / EqualPointLineDistance / LengthRatio / LengthDifference / Equation / HorizontallySymmetric / VerticallySymmetric / Orthogonal, other residual-backed kinds, the point–point Above /
  LeftOf hinge (two-arg flush; a third length argument is the
  authored min-gap, never invented), sketch Taller / Inside
  (line Y-span / circle radius; two-circle containment; two-arg
  flush size / nest; a third length is the authored size-delta
  or clearance, never invented; mixed / point Taller and
  line-line Inside refuse), sketch Centered (circle
  centres / line midpoints; a third argument is refused;
  mixed / point Centered refuse), and sketch Above / LeftOf
  (two points; mixed / line-circle refuse) run the real
  solver.
* Assembly — parse (ast only) → reconstruct a Kenforma
  ``Assembly`` of Solid children → placement mates from
  Above / LeftOf / InFront / Behind / Below / RightOf /
  ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf /
  FullyAbove / FullyInFront / FullyBelow / FullyBehind /
  RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack →
  ``solve_assembly``.
  Two-arg placement is flush coincident. A third length
  argument is the authored ``mate_distance`` (``OFFSET``
  residual); it is not invented when missing. Behind is
  the inverse of InFront (same ``+Y``/``-Y`` faces, swapped
  plus-side). Below is the inverse of Above (same
  ``+Z``/``-Z`` faces, swapped plus-side).   RightOf is
  the inverse of LeftOf (same ``+X``/``-X`` faces, swapped
  plus-side).   AbuttingRight is AIDL Abutting+ horizontal
  (deGravity/aidl; same ``+X``/``-X`` faces and plus-side
  as RightOf — authored consume, never invented from
  AABB). OnRight is AIDL's Abutting+ horizontal alias
  of AbuttingRight (same ``+X``/``-X`` faces and
  plus-side as RightOf — authored consume, never
  invented from AABB). AbuttingTop is AIDL Abutting+ vertical
  (deGravity/aidl; same ``+Z``/``-Z`` faces and plus-side
  as Above — authored consume, never invented from
  AABB). OnTop is AIDL's Abutting+ vertical alias
  of AbuttingTop (same ``+Z``/``-Z`` faces and
  plus-side as Above — authored consume, never
  invented from AABB). Atop is AIDL's third
  Abutting+ vertical alias of AbuttingTop (same
  ``+Z``/``-Z`` faces and plus-side as Above —
  authored consume, never invented from AABB).
  AbuttingFront is AIDL Abutting+
  longitudinal (deGravity/aidl; same ``+Y``/``-Y``
  faces and plus-side as InFront — authored consume,
  never invented from AABB). OnFront is AIDL's
  Abutting+ longitudinal alias of AbuttingFront
  (same ``+Y``/``-Y`` faces and plus-side as
  InFront — authored consume, never invented from
  AABB).
  The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
  ToTheRightOf is AIDL Beyond+ horizontal
  (deGravity/aidl; same ``+X``/``-X`` faces and plus-side
  as RightOf — authored consume, never invented from
  AABB). FullyRightOf is AIDL's Beyond+ horizontal
  alias of ToTheRightOf (same ``+X``/``-X`` faces and
  plus-side as RightOf — authored consume, never
  invented from AABB). ToTheLeftOf is AIDL Beyond-
  horizontal (deGravity/aidl; same ``+X``/``-X`` faces
  and plus-side as LeftOf — authored consume, never
  invented from AABB). FullyLeftOf is AIDL's Beyond-
  horizontal alias of ToTheLeftOf (same ``+X``/``-X``
  faces and plus-side as LeftOf — authored consume, never
  invented from AABB). FullyAbove is AIDL's Beyond-
  vertical alias of Above (same ``+Z``/``-Z`` faces and
  plus-side as Above — authored consume, never invented
  from AABB). FullyInFront is AIDL's Beyond-
  longitudinal alias of InFront (same ``+Y``/``-Y`` faces
  and plus-side as InFront — authored consume, never
  invented from AABB). FullyBelow is AIDL's Beyond-
  vertical alias of Below (same ``+Z``/``-Z`` faces
  and plus-side as Below — authored consume, never
  invented from AABB). FullyBehind is AIDL's Beyond+
  longitudinal alias of Behind (same ``+Y``/``-Y`` faces
  and plus-side as Behind — authored consume, never
  invented from AABB). RightAligned is AIDL Aligned+
  horizontal (same-side ``+X``/``+X`` — authored consume,
  never   invented from AABB). AtRight is AIDL's
  Aligned+ horizontal alias of RightAligned (same-side
  ``+X``/``+X`` — authored consume, never invented from
  AABB). LeftAligned is AIDL Aligned-
  horizontal (same-side ``-X``/``-X`` — authored consume,
  never invented from AABB). AtLeft is AIDL's
  Aligned- horizontal alias of LeftAligned (same-side
  ``-X``/``-X`` — authored consume, never invented from
  AABB). TopAligned is AIDL Aligned+
  vertical (same-side ``+Z``/``+Z`` — authored consume,
  never invented from AABB). AtTop is AIDL's
  Aligned+ vertical alias of TopAligned (same-side
  ``+Z``/``+Z`` — authored consume, never invented from
  AABB). BottomAligned is AIDL Aligned-
  vertical (same-side ``-Z``/``-Z`` — authored consume,
  never invented from AABB). AtBottom is AIDL's
  Aligned- vertical alias of BottomAligned (same-side
  ``-Z``/``-Z`` — authored consume, never invented from
  AABB). FrontAligned is AIDL Aligned+
  depth (same-side ``+Y``/``+Y`` — authored consume,
  never invented from AABB). AtFront is AIDL's
  Aligned+ depth alias of FrontAligned (same-side
  ``+Y``/``+Y`` — authored consume, never invented from
  AABB). BackAligned is AIDL Aligned-
  depth (same-side ``-Y``/``-Y`` — authored consume,
  never invented from AABB). AtBack is AIDL's
  Aligned- depth alias of BackAligned (same-side
  ``-Y``/``-Y`` — authored consume, never invented from
  AABB). Shorter is the inverse of Taller (same)
  ``-Z``/``+Z`` faces, swapped operands). Narrower is the
  inverse of Wider (same ``-X``/``+X`` faces, swapped
  operands). Deeper consumes the shared minus-face datum
  (``-Y`` coincident) the same way. Shallower is the inverse
  of Deeper (same ``-Y``/``+Y`` faces, swapped operands).
  Taller / Wider / Shorter / Narrower / Deeper / Shallower
  consume the shared
  minus-face datum (``-Z`` / ``-X`` / ``-Y`` coincident). Two-arg stays
  that datum — the plus-face gap is not invented. An authored
  third length is the plus-face size-delta (``mate_distance``
  on ``+Z`` / ``+X`` / ``+Y``).   Inside consumes planar containment as
  one-sided ``HINGE`` mates on ``±X`` / ``±Z`` (already-inside
  inactive; a miss drives to the touching boundary). Two-arg
  stays the flush nest. An authored third length is one nest
  clearance on all four hinges (never invented from AABB or
  a min-of-four). Contains is the inverse of Inside (same
  ``±X``/``±Z`` hinges, swapped operands).   Centered consumes planar midplanes as
  ``MIDPLANE`` mates on ``+X`` / ``+Z`` (spans stay free; a
  third argument is refused). HorizontallyCentered consumes
  the one-axis ``+X`` midplane (spans stay free; a third
  argument is refused). HorizontallyAligned consumes
  as AIDL's Aligned horizontal midplane alias of
  HorizontallyCentered (same ``+X`` midplane; a third
  argument is refused). CenteredHorizontally consumes
  as AIDL's Centered horizontal midplane alias of
  HorizontallyCentered (same ``+X`` midplane; a third
  argument is refused). VerticallyCentered consumes
  the one-axis ``+Y`` midplane (spans stay free; a third
  argument is refused).   VerticallyAligned consumes
  as AIDL's Aligned vertical midplane alias of
  VerticallyCentered (same ``+Y`` midplane; a third
  argument is refused). CenteredVertically consumes
  as AIDL's Centered vertical midplane alias of
  VerticallyCentered (same ``+Y`` midplane; a third
  argument is refused). AlignedHorizontally consumes
  as AIDL's Aligned horizontal midplane word-order
  alias of HorizontallyAligned (same ``+X`` midplane
  as HorizontallyCentered; a third argument is
  refused). AlignedVertically consumes
  as AIDL's Aligned vertical midplane word-order
  alias of VerticallyAligned (same ``+Y`` midplane
  as VerticallyCentered; a third argument is
  refused). AlignedLongitudinally consumes
  as AIDL's Aligned longitudinal midplane word-order
  alias of LongitudinallyAligned (same ``+Z`` midplane
  as LongitudinallyCentered; a third argument is
  refused). CenteredLongitudinally consumes
  as AIDL's Centered longitudinal midplane
  alias of LongitudinallyCentered (same ``+Z`` midplane
  as LongitudinallyCentered; a third argument is
  refused). CenteredWith consumes
  as AIDL's Centered planar combo
  alias of Centered (same ``+X``/``+Z`` midplanes
  as Centered; a third argument is
  refused). LongitudinallyCentered consumes
  the one-axis ``+Z`` midplane (spans stay free; a third
  argument is refused). LongitudinallyAligned consumes
  as AIDL's Aligned longitudinal midplane alias of
  LongitudinallyCentered (same ``+Z`` midplane; a third
  argument is refused).   HorizontallyInside consumes
  the one-axis ``±X`` nest (Z stays free). Two-arg
  stays the flush nest. An authored third length is
  one nest clearance on both X hinges (never invented).
  VerticallyInside consumes
  the one-axis ``±Y`` nest (X and Z stay free). Two-arg
  stays the flush nest. An authored third length is
  one nest clearance on both Y hinges (never invented).
  LongitudinallyInside consumes
  the one-axis ``±Z`` nest (X and Y stay free). Two-arg
  stays the flush nest. An authored third length is
  one nest clearance on both Z hinges (never invented).
  HorizontallyContains is the inverse of
  HorizontallyInside (same ``±X`` hinges, swapped
  operands). Two-arg stays the flush one-axis nest.
  An authored third length is one nest clearance on
  both X hinges (never invented). Z is not invented.
  VerticallyContains is the inverse of
  VerticallyInside (same ``±Y`` hinges, swapped
  operands). Two-arg stays the flush one-axis nest.
  An authored third length is one nest clearance on
  both Y hinges (never invented). X and Z are not
  invented.
  LongitudinallyContains is the inverse of
  LongitudinallyInside (same ``±Z`` hinges, swapped
  operands). Two-arg stays the flush one-axis nest.
  An authored third length is one nest clearance on
  both Z hinges (never invented). X and Y are not
  invented.
  Width /
  Height / Depth refuse
  (Kenforma does not author AABB size). Higher refuses
  (AIDL Further+ vertical bbox-center compare — not
  Above placement and not Taller size; no AABB invent).
  Lower refuses
  (AIDL Further- vertical bbox-center compare — not
  Below placement and not Shorter size; no AABB invent).
  FurtherForward refuses
  (AIDL Further+ longitudinal bbox-center compare — not
  InFront placement and not Deeper size; no AABB invent).
  FurtherBackward refuses
  (AIDL Further- longitudinal bbox-center compare — not
  Behind placement and not Shallower size; no AABB invent).
  ForwardOf refuses
  (AIDL Further+ longitudinal bbox-center alias of
  FurtherForward — not InFront placement and not Deeper
  size; no AABB invent).
  BackwardOf refuses
  (AIDL Further- longitudinal bbox-center alias of
  FurtherBackward — not Behind placement and not
  Shallower size; no AABB invent).
  Nested Assembly /
  Drawing children are skipped. Solid-child ``Hole``
  flattens so Hole-child ``Diameter`` can consume when
  the residual matches (unary circle; value is the
  bore / tapped tap-drill / cbore / csk).
  Assembly-child Hole stays skipped
  (not a mate). An Assembly *object* is
  emitted then rebound so current transforms are the start.
* Drawing — parse (ast only) → walk Solid / Hole / Assembly /
  nested Drawing children through those same solvers. AIDL Drawing is a
  Structure, not a Kenforma sheet: no view / annotation / title-block
  residual is invented. Width / Height / Depth on the Drawing
  root or a child refuse (no AABB invent). Higher on the
  Drawing root or a child refuses the same way (no AABB
  invent). Lower on the Drawing root or a child refuses
  the same way (no AABB   invent). FurtherForward on the
  Drawing root or a child refuses the same way (no AABB
  invent). FurtherBackward on the
  Drawing root or a child refuses the same way (no AABB
  invent). ForwardOf on the
  Drawing root or a child refuses the same way (no AABB
  invent). BackwardOf on the
  Drawing root or a child refuses the same way (no AABB
  invent). Drawing-root Hole children flatten so
  Hole-child ``Diameter`` can consume when the residual
  matches (unary circle; value is the bore / tapped
  tap-drill / cbore / csk). An empty Drawing-root Hole
  still skips (no residual — not a fake Solid-child
  bore). A Drawing-child Solid flattens its Hole
  children the same way. Assembly-child Hole stays
  skipped (not a mate).
  A Drawing *object* is emitted then walked so an
  attached Assembly's current transforms are the start.
  ``sketch_from_aidl`` / ``assembly_from_aidl`` still refuse a
  Drawing root.

Sketch compositional ``sk.above`` / ``sk.left_of`` consume through
the hinge residual (two points; optional authored min-gap) when
the geometry kinds match a residual. Mixed / line-circle Above
/ LeftOf refuse — a line or circle bbox is not a point hinge
(no AABB invent). Sketch ``Higher`` refuses — Higher is
AIDL Further+ vertical bbox-center compare, not the
sketch Above Y-up hinge and not Taller size
(no AABB invent). Sketch ``Lower`` refuses — Lower is
AIDL Further- vertical bbox-center compare, not a
sketch Y-down hinge and not Shorter size
(no AABB invent). Sketch ``FurtherForward`` refuses —
FurtherForward is AIDL Further+ longitudinal bbox-center
compare, not a sketch XY hinge and not Deeper size
(no AABB invent). Sketch ``FurtherBackward`` refuses —
FurtherBackward is AIDL Further- longitudinal bbox-center
compare, not a sketch XY hinge and not Shallower size
(no AABB invent). Sketch ``ForwardOf`` refuses —
ForwardOf is AIDL's Further+ longitudinal alias of
FurtherForward, not a sketch XY hinge and not Deeper size
(no AABB invent). Sketch ``BackwardOf`` refuses —
BackwardOf is AIDL's Further- longitudinal alias of
FurtherBackward, not a sketch XY hinge and not Shallower
size (no AABB invent). Sketch ``InFront`` refuses — InFront is
assembly longitudinal placement, not a sketch XY hinge
(no AABB invent). Sketch ``Behind`` refuses — there is no
sketch residual (no AABB invent). Sketch ``Below`` refuses
the same way — Below is assembly vertical (inverse Above),
not a sketch XY hinge (no AABB invent). Sketch ``RightOf``
refuses the same way — RightOf is assembly horizontal
(inverse LeftOf), not a sketch XY hinge (no AABB invent).
Sketch ``AbuttingRight`` refuses the same way —
AbuttingRight is AIDL Abutting+ horizontal (same
``+X``/``-X`` as RightOf), not a sketch XY hinge
(no AABB invent).
Sketch ``OnRight`` refuses the same way —
OnRight is AIDL's Abutting+ horizontal alias of
AbuttingRight (same ``+X``/``-X`` as RightOf),
not a sketch XY hinge (no AABB invent).
Sketch ``AbuttingTop`` refuses the same way —
AbuttingTop is AIDL Abutting+ vertical (same
``+Z``/``-Z`` as Above), not a sketch XY hinge
(no AABB invent).
Sketch ``OnTop`` refuses the same way —
OnTop is AIDL's Abutting+ vertical alias of
AbuttingTop (same ``+Z``/``-Z`` as Above),
not a sketch XY hinge (no AABB invent).
Sketch ``Atop`` refuses the same way —
Atop is AIDL's third Abutting+ vertical alias of
AbuttingTop (same ``+Z``/``-Z`` as Above),
not a sketch XY hinge (no AABB invent).
Sketch ``AbuttingFront`` refuses the same way —
AbuttingFront is AIDL Abutting+ longitudinal (same
``+Y``/``-Y`` as InFront), not a sketch XY hinge
(no AABB invent).
Sketch ``OnFront`` refuses the same way —
OnFront is AIDL's Abutting+ longitudinal alias of
AbuttingFront (same ``+Y``/``-Y`` as InFront),
not a sketch XY hinge (no AABB invent).
Sketch ``ToTheRightOf`` refuses the same way —
ToTheRightOf is assembly Beyond+ horizontal (same
``+X``/``-X`` as RightOf), not a sketch XY hinge
(no AABB invent).
Sketch ``FullyRightOf`` refuses the same way —
FullyRightOf is AIDL's Beyond+ horizontal alias of
ToTheRightOf (same ``+X``/``-X`` as RightOf), not a
sketch XY hinge (no AABB invent).
Sketch ``ToTheLeftOf`` refuses the same way —
ToTheLeftOf is assembly Beyond- horizontal (same
``+X``/``-X`` as LeftOf), not a sketch XY hinge
(no AABB invent).
Sketch ``FullyLeftOf`` refuses the same way —
FullyLeftOf is AIDL's Beyond- horizontal alias of
ToTheLeftOf (same ``+X``/``-X`` as LeftOf), not a
sketch XY hinge (no AABB invent).
Sketch ``FullyAbove`` refuses the same way —
FullyAbove is AIDL's Beyond- vertical alias of
Above (same ``+Z``/``-Z`` as Above), not a
sketch XY hinge (no AABB invent).
Sketch ``FullyInFront`` refuses the same way —
FullyInFront is AIDL's Beyond- longitudinal alias of
InFront (same ``+Y``/``-Y`` as InFront), not a
sketch XY hinge (no AABB invent).
Sketch ``FullyBelow`` refuses the same way —
FullyBelow is AIDL's Beyond- vertical alias of
Below (same ``+Z``/``-Z`` as Below), not a
sketch XY hinge (no AABB invent).
Sketch ``FullyBehind`` refuses the same way —
FullyBehind is AIDL's Beyond+ longitudinal alias of
Behind (same ``+Y``/``-Y`` as Behind), not a
sketch XY hinge (no AABB invent).
Sketch ``RightAligned`` refuses the same way —
RightAligned is AIDL Aligned+ horizontal (same-side
``+X``/``+X``), not a sketch XY hinge (no AABB invent).
Sketch ``AtRight`` refuses the same way —
AtRight is AIDL's Aligned+ horizontal alias of
RightAligned (same-side ``+X``/``+X``), not a
sketch XY hinge (no AABB invent).
Sketch ``LeftAligned`` refuses the same way —
LeftAligned is AIDL Aligned- horizontal (same-side
``-X``/``-X``), not a sketch XY hinge (no AABB invent).
Sketch ``AtLeft`` refuses the same way —
AtLeft is AIDL's Aligned- horizontal alias of
LeftAligned (same-side ``-X``/``-X``), not a
sketch XY hinge (no AABB invent).
Sketch ``TopAligned`` refuses the same way —
TopAligned is AIDL Aligned+ vertical (same-side
``+Z``/``+Z``), not a sketch XY hinge (no AABB invent).
Sketch ``AtTop`` refuses the same way —
AtTop is AIDL's Aligned+ vertical alias of
TopAligned (same-side ``+Z``/``+Z``), not a
sketch XY hinge (no AABB invent).
Sketch ``BottomAligned`` refuses the same way —
BottomAligned is AIDL Aligned- vertical (same-side
``-Z``/``-Z``), not a sketch XY hinge (no AABB invent).
Sketch ``AtBottom`` refuses the same way —
AtBottom is AIDL's Aligned- vertical alias of
BottomAligned (same-side ``-Z``/``-Z``), not a
sketch XY hinge (no AABB invent).
Sketch ``FrontAligned`` refuses the same way —
FrontAligned is AIDL Aligned+ depth (same-side
``+Y``/``+Y``), not a sketch XY hinge (no AABB invent).
Sketch ``AtFront`` refuses the same way —
AtFront is AIDL's Aligned+ depth alias of
FrontAligned (same-side ``+Y``/``+Y``), not a
sketch XY hinge (no AABB invent).
Sketch ``BackAligned`` refuses the same way —
BackAligned is AIDL Aligned- depth (same-side
``-Y``/``-Y``), not a sketch XY hinge (no AABB invent).
Sketch ``AtBack`` refuses the same way —
AtBack is AIDL's Aligned- depth alias of
BackAligned (same-side ``-Y``/``-Y``), not a
sketch XY hinge (no AABB invent).
Sketch ``Shorter`` refuses the same way — Shorter is
assembly Taller inverse, not a sketch Y-span residual
(no AABB invent). Sketch ``Wider`` refuses the same
way — Wider is assembly horizontal size, not a sketch
X-span residual (no AABB invent). Sketch ``Narrower`` refuses the same
way — Narrower is assembly Wider inverse, not a sketch
X-span residual (no AABB invent). Sketch ``Deeper`` refuses
the same way — Deeper is assembly longitudinal size,
not a sketch residual (no AABB invent). Sketch
``Shallower`` refuses the same way — Shallower is
assembly Deeper inverse, not a sketch residual
(no AABB invent). Sketch ``Contains`` refuses
the same way — Contains is assembly Inside inverse,
not a sketch nest residual (no AABB invent). Sketch
``HorizontallyCentered`` refuses the same way —
HorizontallyCentered is assembly one-axis midplane
(``+X``), not the sketch planar-combo residual
(no AABB invent). Sketch ``HorizontallyAligned`` refuses
the same way — HorizontallyAligned is AIDL's Aligned
horizontal midplane alias of HorizontallyCentered
(same ``+X`` midplane), not the sketch planar-combo
residual (no AABB invent). Sketch ``CenteredHorizontally`` refuses
the same way — CenteredHorizontally is AIDL's Centered
horizontal midplane alias of HorizontallyCentered
(same ``+X`` midplane), not the sketch planar-combo
residual (no AABB invent). Sketch ``VerticallyCentered`` refuses
the same way — VerticallyCentered is assembly one-axis
midplane (``+Y``), not the sketch planar-combo residual
(no AABB invent). Sketch ``VerticallyAligned`` refuses
the same way — VerticallyAligned is AIDL's Aligned
vertical midplane alias of VerticallyCentered
(same ``+Y`` midplane), not the sketch planar-combo
residual (no AABB invent). Sketch ``CenteredVertically`` refuses
the same way — CenteredVertically is AIDL's Centered
vertical midplane alias of VerticallyCentered
(same ``+Y`` midplane), not the sketch planar-combo
residual (no AABB invent). Sketch ``AlignedHorizontally`` refuses
the same way — AlignedHorizontally is AIDL's Aligned
horizontal midplane word-order alias of
HorizontallyAligned (same ``+X`` midplane as
HorizontallyCentered), not the sketch planar-combo
residual (no AABB invent). Sketch ``AlignedVertically`` refuses
the same way — AlignedVertically is AIDL's Aligned
vertical midplane word-order alias of
VerticallyAligned (same ``+Y`` midplane as
VerticallyCentered), not the sketch planar-combo
residual (no AABB invent). Sketch ``AlignedLongitudinally`` refuses
the same way — AlignedLongitudinally is AIDL's Aligned
longitudinal midplane word-order alias of
LongitudinallyAligned (same ``+Z`` midplane as
LongitudinallyCentered), not the sketch planar-combo
residual (no AABB invent). Sketch ``CenteredLongitudinally`` refuses
the same way — CenteredLongitudinally is AIDL's Centered
longitudinal midplane alias of
LongitudinallyCentered (same ``+Z`` midplane as
LongitudinallyCentered), not the sketch planar-combo
residual (no AABB invent). Sketch ``CenteredWith`` refuses
the same way — CenteredWith is AIDL's Centered
planar combo alias of
Centered (same ``+X``/``+Z`` midplanes as
Centered), not a distinct sketch residual
(no AABB invent). Sketch ``LongitudinallyCentered`` refuses
the same way — LongitudinallyCentered is assembly one-axis
midplane (``+Z``), not the sketch planar-combo residual
(no AABB invent). Sketch ``LongitudinallyAligned`` refuses
the same way — LongitudinallyAligned is AIDL's Aligned
longitudinal midplane alias of LongitudinallyCentered
(same ``+Z`` midplane), not the sketch planar-combo
residual (no AABB invent). Sketch ``HorizontallyInside`` refuses
the same way — HorizontallyInside is assembly one-axis
nest (``±X``), not the sketch planar-combo residual
(no AABB invent). Sketch ``VerticallyInside`` refuses
the same way — VerticallyInside is assembly one-axis
nest (``±Y``), not the sketch planar-combo residual
(no AABB invent). Sketch ``LongitudinallyInside`` refuses
the same way — LongitudinallyInside is assembly one-axis
nest (``±Z``), not the sketch planar-combo residual
(no AABB invent). Sketch ``HorizontallyContains``
refuses the same way — HorizontallyContains is
assembly one-axis nest (inverse HorizontallyInside
on ``±X``), not the sketch planar-combo residual
(no AABB invent). Sketch ``VerticallyContains``
refuses the same way — VerticallyContains is
assembly one-axis nest (inverse VerticallyInside
on ``±Y``), not the sketch planar-combo residual
(no AABB invent). Sketch ``LongitudinallyContains``
refuses the same way — LongitudinallyContains is
assembly one-axis nest (inverse LongitudinallyInside
on ``±Z``), not the sketch planar-combo residual
(no AABB invent). Sketch ``sk.taller`` stays the size
hinge. Sketch ``sk.taller`` /
``sk.inside`` consume the named size / combo hinge (lines /
circles as above; optional authored size-delta / clearance)
when the geometry kinds match a residual. Mixed / point Taller
and line-line Inside refuse (no AABB invent). Sketch
``sk.centered``
consumes the named planar-combo equality (circle centres /
line midpoints) and refuses a third argument — AIDL Centered
has no size. Mixed / point Centered refuse the same way.
``emit_aidl`` still does not solve.

Size / placement distances (supported vs remaining)
---------------------------------------------------
Supported (authored Quantity only; never invented):

* Sketch ``Above`` / ``LeftOf`` — third-arg min-gap (#811)
* Assembly ``Above`` / ``LeftOf`` / ``InFront`` / ``Behind`` /
  ``Below`` / ``RightOf`` / ``ToTheRightOf`` / ``FullyRightOf`` / ``ToTheLeftOf`` / ``FullyLeftOf`` / ``FullyAbove`` / ``FullyInFront`` / ``FullyBelow`` / ``FullyBehind`` / ``RightAligned`` / ``LeftAligned`` / ``TopAligned`` / ``BottomAligned`` / ``FrontAligned`` / ``BackAligned`` /   ``AtBack`` / ``AbuttingRight`` / ``OnRight`` / ``AbuttingTop`` / ``OnTop`` / ``Atop`` / ``AbuttingFront`` / ``OnFront`` — third-arg ``mate_distance``
  (#803; Behind inverse InFront; Below inverse Above;
  RightOf inverse LeftOf; AbuttingRight Abutting+ same ``+X``/``-X`` as RightOf;
  OnRight Abutting+ alias of AbuttingRight same ``+X``/``-X`` as RightOf;
  AbuttingTop Abutting+ same ``+Z``/``-Z`` as Above;
  OnTop Abutting+ alias of AbuttingTop same ``+Z``/``-Z`` as Above;
  Atop third Abutting+ alias of AbuttingTop same ``+Z``/``-Z`` as Above;
  Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``);
  AbuttingFront Abutting+ same ``+Y``/``-Y`` as InFront;
  OnFront Abutting+ alias of AbuttingFront same ``+Y``/``-Y`` as InFront;
  Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``);
  RightAligned Aligned+ same-side ``+X``;
  AtRight Aligned+ alias of RightAligned same-side ``+X``;
  LeftAligned Aligned- same-side ``-X``;
  AtLeft Aligned- alias of LeftAligned same-side ``-X``;
  TopAligned Aligned+ same-side ``+Z``;
  AtTop Aligned+ alias of TopAligned same-side ``+Z``;
  BottomAligned Aligned- same-side ``-Z``;
  AtBottom Aligned- alias of BottomAligned same-side ``-Z``;
  FrontAligned Aligned+ same-side ``+Y``;
  AtFront Aligned+ alias of FrontAligned same-side ``+Y``;
  BackAligned Aligned- same-side ``-Y``;
  AtBack Aligned- alias of BackAligned same-side ``-Y``)
* Sketch ``Taller`` — third-arg min size-delta (line Y-span /
  circle radius) (#817)
* Sketch ``Inside`` — third-arg min nest clearance (two circles)
  (#817)
* Assembly ``Taller`` / ``Wider`` / ``Shorter`` / ``Narrower`` /
  ``Deeper`` / ``Shallower`` — third-arg
  plus-face size-delta (span difference from authored ±
  extents; two-arg stays the minus-face datum) (#824;
  Shorter inverse Taller, swapped operands;
  Narrower inverse Wider, swapped operands;
  Deeper is longitudinal ``-Y``/``+Y``;
  Shallower inverse Deeper, swapped operands)
* Assembly ``Inside`` / ``Contains`` — third-arg nest clearance (one authored
  inward distance on all four planar hinges; two-arg stays
  the flush nest; differing per-face offsets stay two-arg)
  (#826; Contains inverse Inside, swapped operands)
* Assembly ``HorizontallyInside`` — third-arg nest clearance
  on the two ``±X`` hinges (two-arg stays the flush
  one-axis nest; Z is not invented)
* Assembly ``VerticallyInside`` — third-arg nest clearance
  on the two ``±Y`` hinges (two-arg stays the flush
  one-axis nest; X and Z are not invented)
* Assembly ``LongitudinallyInside`` — third-arg nest clearance
  on the two ``±Z`` hinges (two-arg stays the flush
  one-axis nest; X and Y are not invented)
* Assembly ``HorizontallyContains`` — third-arg nest clearance
  on the two ``±X`` hinges (inverse HorizontallyInside,
  swapped operands; two-arg stays the flush one-axis
  nest; Z is not invented)
* Assembly ``VerticallyContains`` — third-arg nest clearance
  on the two ``±Y`` hinges (inverse VerticallyInside,
  swapped operands; two-arg stays the flush one-axis
  nest; X and Z are not invented)
* Assembly ``LongitudinallyContains`` — third-arg nest clearance
  on the two ``±Z`` hinges (inverse LongitudinallyInside,
  swapped operands; two-arg stays the flush one-axis
  nest; X and Y are not invented)

Honest refuse (AIDL does not author a size, or Kenforma does
not author that Quantity):

* Sketch ``Centered`` — midplane equality; a third argument is
  refused
* Assembly ``Centered`` — midplane equality; a third argument
  is refused
* Sketch ``CenteredWith`` — CenteredWith is AIDL's Centered
  planar combo alias of Centered; a sketch pair is not a
  distinct residual (no AABB invent)
* Assembly ``CenteredWith`` — same planar midplanes as
  Centered; a third argument is refused
* Leftover-slot after CenteredWith — empty. Invented
  TransverselyAligned / AlignedWith /
  VerticalCenterAligned / HorizontalCenterAligned /
  InsideWith / ContainsWith stay unknown constructors
  (not a first-class leftover; do not invent)
* Assembly ``AbuttingRight`` — AIDL Abutting+ horizontal
  (same ``+X``/``-X`` as RightOf; two-arg flush;
  authored third-arg ``mate_distance``)
* Sketch ``AbuttingRight`` — AbuttingRight is assembly
  Abutting+ horizontal (same ``+X``/``-X`` as RightOf);
  a sketch XY pair is not a residual (no AABB invent)
* Assembly ``OnRight`` — AIDL's Abutting+ horizontal
  alias of AbuttingRight (same ``+X``/``-X`` as RightOf;
  two-arg flush; authored third-arg ``mate_distance``)
* Sketch ``OnRight`` — OnRight is assembly Abutting+
  horizontal alias of AbuttingRight (same ``+X``/``-X``
  as RightOf); a sketch XY pair is not a residual
  (no AABB invent)
* Assembly ``AbuttingTop`` — AIDL Abutting+ vertical
  (same ``+Z``/``-Z`` as Above; two-arg flush;
  authored third-arg ``mate_distance``)
* Sketch ``AbuttingTop`` — AbuttingTop is assembly
  Abutting+ vertical (same ``+Z``/``-Z`` as Above);
  a sketch XY pair is not a residual (no AABB invent)
* Assembly ``OnTop`` — AIDL's Abutting+ vertical
  alias of AbuttingTop (same ``+Z``/``-Z`` as Above;
  two-arg flush; authored third-arg ``mate_distance``)
* Sketch ``OnTop`` — OnTop is assembly Abutting+
  vertical alias of AbuttingTop (same ``+Z``/``-Z``
  as Above); a sketch XY pair is not a residual
  (no AABB invent)
* Assembly ``Atop`` — AIDL's third Abutting+ vertical
  alias of AbuttingTop (same ``+Z``/``-Z`` as Above;
  two-arg flush; authored third-arg ``mate_distance``).
* Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
* Assembly ``AbuttingFront`` — AIDL Abutting+ longitudinal
  (same ``+Y``/``-Y`` as InFront; two-arg flush;
  authored third-arg ``mate_distance``)
* Sketch ``AbuttingFront`` — AbuttingFront is assembly
  Abutting+ longitudinal (same ``+Y``/``-Y`` as InFront);
  a sketch XY pair is not a residual (no AABB invent)
* Assembly ``OnFront`` — AIDL's Abutting+ longitudinal
  alias of AbuttingFront (same ``+Y``/``-Y`` as InFront;
  two-arg flush; authored third-arg ``mate_distance``).
* Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
* Sketch ``OnFront`` — OnFront is assembly Abutting+
  longitudinal alias of AbuttingFront (same ``+Y``/``-Y``
  as InFront); a sketch XY pair is not a residual
  (no AABB invent)
* Sketch ``Atop`` — Atop is assembly Abutting+
  vertical alias of AbuttingTop (same ``+Z``/``-Z``
  as Above); a sketch XY pair is not a residual
  (no AABB invent)
* AIDL ``Width`` / ``Height`` / ``Depth`` — unary ``has_val=True``
  fix-size ctors (deGravity/aidl). Kenforma does not author
  absolute bbox sizes. Emit does not invent them from AABB,
  extrude depth, or mate spans. Consume is an honest refuse
  on Solid / Assembly / Drawing (#832).
* AIDL ``Higher`` — Further+ vertical bbox-center compare
  (deGravity/aidl). Kenforma has no center residual.
  ``Above`` stays opposing ``+Z``/``-Z`` placement.
  ``Taller`` stays vertical size. Emit does not invent
  Higher from those mates or from AABB / pose. Consume
  is an honest refuse on Solid / Assembly / Drawing.
* AIDL ``Lower`` — Further- vertical bbox-center compare
  (deGravity/aidl). Kenforma has no center residual.
  ``Below`` stays opposing ``+Z``/``-Z`` placement
  (inverse Above). ``Shorter`` stays vertical size
  (inverse Taller). Emit does not invent Lower from
  those mates or from AABB / pose. Consume is an honest
  refuse on Solid / Assembly / Drawing.
* AIDL ``FurtherForward`` — Further+ longitudinal
  bbox-center compare (deGravity/aidl). Kenforma has no
  center residual. ``InFront`` stays opposing ``+Y``/``-Y``
  placement. ``Deeper`` stays longitudinal size. Emit
  does not invent FurtherForward from those mates or
  from AABB / pose. Consume is an honest refuse on
  Solid / Assembly / Drawing.
* AIDL ``FurtherBackward`` — Further- longitudinal
  bbox-center compare (deGravity/aidl). Kenforma has no
  center residual. ``Behind`` stays opposing ``+Y``/``-Y``
  placement (inverse InFront). ``Shallower`` stays
  longitudinal size (inverse Deeper). Emit does not
  invent FurtherBackward from those mates or from AABB
  / pose. Consume is an honest refuse on Solid /
  Assembly / Drawing.
* AIDL ``ForwardOf`` — Further+ longitudinal bbox-center
  alias of FurtherForward (deGravity/aidl). Kenforma has
  no center residual. ``InFront`` stays opposing
  ``+Y``/``-Y`` placement. ``Deeper`` stays longitudinal
  size. Emit does not invent ForwardOf from those mates
  or from AABB / pose. Consume is an honest refuse on
  Solid / Assembly / Drawing.
* AIDL ``BackwardOf`` — Further- longitudinal bbox-center
  alias of FurtherBackward (deGravity/aidl). Kenforma has
  no center residual. ``Behind`` stays opposing
  ``+Y``/``-Y`` placement (inverse InFront). ``Shallower``
  stays longitudinal size (inverse Deeper). Emit does
  not invent BackwardOf from those mates or from AABB /
  pose. Consume is an honest refuse on Solid / Assembly /
  Drawing.
* Mixed / point ``Taller`` — a point has no height; a
  line–circle pair is not one size residual (no AABB invent).
* Line-line ``Inside`` — a line bbox is not a nest residual.
* Mixed / point ``Centered`` — a point has no midplane; a
  line–circle pair is not the planar combo.
* Mixed / line-circle ``Above`` / ``LeftOf`` — the hinge is
  two points; a line or circle bbox is not a hinge
  (no AABB invent).
* Sketch ``InFront`` — InFront is assembly longitudinal
  placement (opposing ``+Y``/``-Y``); a sketch XY pair is
  not that residual (no AABB invent). Sketch ``Above``
  stays the Y-up hinge. Sketch ``LeftOf`` stays the
  X-left hinge.
* Sketch ``Behind`` — Behind is assembly longitudinal
  (inverse InFront); a sketch XY pair is not that residual
  (no AABB invent).
* Sketch ``Below`` — Below is assembly vertical
  (inverse Above); a sketch XY pair is not that residual
  (no AABB invent). Sketch ``Above`` stays the Y-up hinge.
* Sketch ``RightOf`` — RightOf is assembly horizontal
  (inverse LeftOf); a sketch XY pair is not that residual
  (no AABB invent).
* Sketch ``ToTheRightOf`` — ToTheRightOf is assembly
  Beyond+ horizontal (same ``+X``/``-X`` as RightOf); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored ToTheRightOf uses the same
  faces as RightOf. Emit does not invent ToTheRightOf
  from LeftOf / RightOf mates or AABB / pose. Sketch ``LeftOf`` stays the X-left hinge.
* Sketch ``FullyRightOf`` — FullyRightOf is AIDL's
  Beyond+ horizontal alias of ToTheRightOf (same
  ``+X``/``-X`` as RightOf); a sketch XY pair is not
  that residual (no AABB invent). Assembly consume of
  authored FullyRightOf uses the same faces as RightOf.
  Emit does not invent FullyRightOf from LeftOf /
  RightOf / ToTheRightOf mates or AABB / pose.
* Sketch ``ToTheLeftOf`` — ToTheLeftOf is AIDL
  Beyond- horizontal (same ``+X``/``-X`` as LeftOf);
  a sketch XY pair is not that residual (no AABB
  invent). Assembly consume of authored ToTheLeftOf
  uses the same faces as LeftOf. Emit does not invent
  ToTheLeftOf from LeftOf / RightOf / ToTheRightOf /
  FullyRightOf / FullyLeftOf mates or AABB / pose. Sketch ``LeftOf``
  stays the X-left hinge.
* Sketch ``FullyLeftOf`` — FullyLeftOf is AIDL's
  Beyond- horizontal alias of ToTheLeftOf (same
  ``+X``/``-X`` as LeftOf); a sketch XY pair is not
  that residual (no AABB invent). Assembly consume of
  authored FullyLeftOf uses the same faces as LeftOf.
  Emit does not invent FullyLeftOf from LeftOf /
  RightOf / ToTheRightOf / FullyRightOf / ToTheLeftOf
  mates or AABB / pose.
* Sketch ``FullyAbove`` — FullyAbove is AIDL's
  Beyond- vertical alias of Above (same
  ``+Z``/``-Z`` as Above); a sketch XY pair is not
  that residual (no AABB invent). Assembly consume of
  authored FullyAbove uses the same faces as Above.
  Emit does not invent FullyAbove from Above /
  Below / Taller mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``FullyInFront`` — FullyInFront is AIDL's
  Beyond- longitudinal alias of InFront (same
  ``+Y``/``-Y`` as InFront); a sketch XY pair is not
  that residual (no AABB invent). Assembly consume of
  authored FullyInFront uses the same faces as InFront.
  Emit does not invent FullyInFront from InFront /
  Behind / Deeper mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``FullyBelow`` — FullyBelow is AIDL's
  Beyond- vertical alias of Below (same
  ``+Z``/``-Z`` as Below); a sketch XY pair is not
  that residual (no AABB invent). Assembly consume of
  authored FullyBelow uses the same faces as Below.
  Emit does not invent FullyBelow from Above /
  Below / Taller mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``FullyBehind`` — FullyBehind is AIDL's
  Beyond+ longitudinal alias of Behind (same
  ``+Y``/``-Y`` as Behind); a sketch XY pair is not
  that residual (no AABB invent). Assembly consume of
  authored FullyBehind uses the same faces as Behind.
  Emit does not invent FullyBehind from Behind /
  InFront / FullyInFront mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``RightAligned`` — RightAligned is AIDL
  Aligned+ horizontal (same-side ``+X``/``+X``); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored RightAligned mates both
  ``+X`` faces. Emit does not invent RightAligned from
  LeftOf / RightOf / FullyRightOf / Wider /
  HorizontallyCentered mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``AtRight`` — AtRight is AIDL's Aligned+
  horizontal alias of RightAligned (same-side
  ``+X``/``+X``); a sketch XY pair is not that
  residual (no AABB invent). Assembly consume of
  authored AtRight uses the same faces as RightAligned.
  Emit does not invent AtRight from LeftOf /
  RightOf / Wider mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``LeftAligned`` — LeftAligned is AIDL
  Aligned- horizontal (same-side ``-X``/``-X``); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored LeftAligned mates both
  ``-X`` faces. Emit does not invent LeftAligned from
  LeftOf / RightOf / FullyLeftOf / Wider /
  HorizontallyCentered mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``AtLeft`` — AtLeft is AIDL's Aligned-
  horizontal alias of LeftAligned (same-side
  ``-X``/``-X``); a sketch XY pair is not that
  residual (no AABB invent). Assembly consume of
  authored AtLeft uses the same faces as LeftAligned.
  Emit does not invent AtLeft from LeftOf /
  RightOf / Wider mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``TopAligned`` — TopAligned is AIDL
  Aligned+ vertical (same-side ``+Z``/``+Z``); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored TopAligned mates both
  ``+Z`` faces. Emit does not invent TopAligned from
  Above / Below / FullyAbove / Taller /
  VerticallyCentered mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``AtTop`` — AtTop is AIDL's Aligned+
  vertical alias of TopAligned (same-side
  ``+Z``/``+Z``); a sketch XY pair is not that
  residual (no AABB invent). Assembly consume of
  authored AtTop uses the same faces as TopAligned.
  Emit does not invent AtTop from Above /
  Below / Taller mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``BottomAligned`` — BottomAligned is AIDL
  Aligned- vertical (same-side ``-Z``/``-Z``); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored BottomAligned mates both
  ``-Z`` faces. Emit does not invent BottomAligned from
  Above / Below / FullyBelow / Taller /
  VerticallyCentered mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``AtBottom`` — AtBottom is AIDL's Aligned-
  vertical alias of BottomAligned (same-side
  ``-Z``/``-Z``); a sketch XY pair is not that
  residual (no AABB invent). Assembly consume of
  authored AtBottom uses the same faces as BottomAligned.
  Emit does not invent AtBottom from Above /
  Below / Taller mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``FrontAligned`` — FrontAligned is AIDL
  Aligned+ depth (same-side ``+Y``/``+Y``); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored FrontAligned mates both
  ``+Y`` faces. Emit does not invent FrontAligned from
  InFront / Behind / FullyInFront / Deeper /
  LongitudinallyCentered mates or AABB / pose. Sketch
  ``Above`` stays the Y-up hinge.
* Sketch ``AtFront`` — AtFront is AIDL's Aligned+
  depth alias of FrontAligned (same-side
  ``+Y``/``+Y``); a sketch XY pair is not that
  residual (no AABB invent). Assembly consume of
  authored AtFront uses the same faces as FrontAligned.
  Emit does not invent AtFront from InFront /
  Behind / Deeper mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``BackAligned`` — BackAligned is AIDL
  Aligned- depth (same-side ``-Y``/``-Y``); a
  sketch XY pair is not that residual (no AABB invent).
  Assembly consume of authored BackAligned mates both
  ``-Y`` faces. Emit does not invent BackAligned from
  InFront / Behind / FullyBehind / Deeper /
  LongitudinallyCentered mates or AABB / pose. Sketch
  ``Above`` stays the Y-up hinge.
* Sketch ``AtBack`` — AtBack is AIDL's Aligned-
  depth alias of BackAligned (same-side
  ``-Y``/``-Y``); a sketch XY pair is not that
  residual (no AABB invent). Assembly consume of
  authored AtBack uses the same faces as BackAligned.
  Emit does not invent AtBack from InFront /
  Behind / Deeper mates or AABB / pose. Sketch ``Above``
  stays the Y-up hinge.
* Sketch ``Shorter`` — Shorter is assembly vertical size
  (inverse Taller); a sketch pair is not that residual
  (no AABB invent). Sketch ``Taller`` stays the Y-span hinge.
* Sketch ``Wider`` — Wider is assembly horizontal size
  (same-sign ``-X``/``+X``); a sketch pair is not that
  residual (no AABB invent). Sketch ``Taller`` stays the
  Y-span hinge.
* Sketch ``Narrower`` — Narrower is assembly horizontal size
  (inverse Wider); a sketch pair is not that residual
  (no AABB invent). There is no sketch Wider residual.
* Sketch ``Deeper`` — Deeper is assembly longitudinal size
  (same-sign ``-Y``/``+Y``); a sketch pair is not that
  residual (no AABB invent).
* Sketch ``Shallower`` — Shallower is assembly longitudinal
  size (inverse Deeper); a sketch pair is not that
  residual (no AABB invent). Sketch ``Deeper`` stays the
  assembly consume spelling.
* Sketch ``Contains`` — Contains is assembly planar nest
  (inverse Inside); a sketch pair is not that residual
  (no AABB invent). Sketch ``Inside`` stays the two-circle
  nest hinge.
* Sketch ``HorizontallyCentered`` — HorizontallyCentered is
  assembly one-axis midplane (``+X``); a sketch pair is not
  that residual (no AABB invent). Sketch ``Centered`` stays
  the planar-combo equality.
* Sketch ``HorizontallyAligned`` — HorizontallyAligned is
  AIDL's Aligned horizontal midplane alias of
  HorizontallyCentered (same ``+X`` midplane); a sketch
  pair is not that residual (no AABB invent). Assembly
  consume of authored HorizontallyAligned uses the same
  midplane as HorizontallyCentered. Emit does not invent
  HorizontallyAligned from Centered / Wider /
  HorizontallyCentered mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``CenteredHorizontally`` — CenteredHorizontally is
  AIDL's Centered horizontal midplane alias of
  HorizontallyCentered (same ``+X`` midplane); a sketch
  pair is not that residual (no AABB invent). Assembly
  consume of authored CenteredHorizontally uses the same
  midplane as HorizontallyCentered. Emit does not invent
  CenteredHorizontally from Centered / Wider /
  HorizontallyCentered / HorizontallyAligned mates or
  AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``VerticallyCentered`` — VerticallyCentered is
  assembly one-axis midplane (``+Y``); a sketch pair is not
  that residual (no AABB invent). Sketch ``Centered`` stays
  the planar-combo equality.
* Sketch ``VerticallyAligned`` — VerticallyAligned is
  AIDL's Aligned vertical midplane alias of
  VerticallyCentered (same ``+Y`` midplane); a sketch
  pair is not that residual (no AABB invent). Assembly
  consume of authored VerticallyAligned uses the same
  midplane as VerticallyCentered. Emit does not invent
  VerticallyAligned from Centered / Deeper /
  VerticallyCentered mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``CenteredVertically`` — CenteredVertically is
  AIDL's Centered vertical midplane alias of
  VerticallyCentered (same ``+Y`` midplane); a sketch
  pair is not that residual (no AABB invent). Assembly
  consume of authored CenteredVertically uses the same
  midplane as VerticallyCentered. Emit does not invent
  CenteredVertically from Centered / Deeper /
  VerticallyCentered / VerticallyAligned mates or
  AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``AlignedHorizontally`` — AlignedHorizontally is
  AIDL's Aligned horizontal midplane word-order alias of
  HorizontallyAligned (same ``+X`` midplane as
  HorizontallyCentered); a sketch pair is not that
  residual (no AABB invent). Assembly consume of
  authored AlignedHorizontally uses the same midplane
  as HorizontallyCentered. Emit does not invent
  AlignedHorizontally from Centered / Wider /
  HorizontallyCentered / HorizontallyAligned /
  CenteredHorizontally mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``AlignedVertically`` — AlignedVertically is
  AIDL's Aligned vertical midplane word-order alias of
  VerticallyAligned (same ``+Y`` midplane as
  VerticallyCentered); a sketch pair is not that
  residual (no AABB invent). Assembly consume of
  authored AlignedVertically uses the same midplane
  as VerticallyCentered. Emit does not invent
  AlignedVertically from Centered / Deeper /
  VerticallyCentered / VerticallyAligned /
  CenteredVertically mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``AlignedLongitudinally`` — AlignedLongitudinally is
  AIDL's Aligned longitudinal midplane word-order alias of
  LongitudinallyAligned (same ``+Z`` midplane as
  LongitudinallyCentered); a sketch pair is not that
  residual (no AABB invent). Assembly consume of
  authored AlignedLongitudinally uses the same midplane
  as LongitudinallyCentered. Emit does not invent
  AlignedLongitudinally from Centered / Taller /
  LongitudinallyCentered / LongitudinallyAligned /
  AlignedVertically mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``CenteredLongitudinally`` — CenteredLongitudinally is
  AIDL's Centered longitudinal midplane alias of
  LongitudinallyCentered (same ``+Z`` midplane as
  LongitudinallyCentered); a sketch pair is not that
  residual (no AABB invent). Assembly consume of
  authored CenteredLongitudinally uses the same midplane
  as LongitudinallyCentered. Emit does not invent
  CenteredLongitudinally from Centered / Taller /
  LongitudinallyCentered / LongitudinallyAligned /
  AlignedLongitudinally mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``CenteredWith`` — CenteredWith is
  AIDL's Centered planar combo alias of
  Centered (same ``+X``/``+Z`` midplanes as
  Centered); a sketch pair is not a distinct
  residual (no AABB invent). Assembly consume of
  authored CenteredWith uses the same planar midplanes
  as Centered. Emit does not invent
  CenteredWith from Centered / Taller /
  CenteredLongitudinally / LongitudinallyCentered /
  LongitudinallyAligned / AlignedLongitudinally mates
  or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``LongitudinallyCentered`` — LongitudinallyCentered is
  assembly one-axis midplane (``+Z``); a sketch pair is not
  that residual (no AABB invent). Sketch ``Centered`` stays
  the planar-combo equality.
* Sketch ``LongitudinallyAligned`` — LongitudinallyAligned is
  AIDL's Aligned longitudinal midplane alias of
  LongitudinallyCentered (same ``+Z`` midplane); a sketch
  pair is not that residual (no AABB invent). Assembly
  consume of authored LongitudinallyAligned uses the same
  midplane as LongitudinallyCentered. Emit does not invent
  LongitudinallyAligned from Centered / Taller /
  LongitudinallyCentered mates or AABB / pose. Sketch
  ``Centered`` stays the planar-combo equality.
* Sketch ``HorizontallyInside`` — HorizontallyInside is
  assembly one-axis nest (``±X``); a sketch pair is not
  that residual (no AABB invent). Sketch ``Inside`` stays
  the two-circle nest hinge.
* Sketch ``VerticallyInside`` — VerticallyInside is
  assembly one-axis nest (``±Y``); a sketch pair is not
  that residual (no AABB invent). Sketch ``Inside`` stays
  the two-circle nest hinge.
* Sketch ``LongitudinallyInside`` — LongitudinallyInside is
  assembly one-axis nest (``±Z``); a sketch pair is not
  that residual (no AABB invent). Sketch ``Inside`` stays
  the two-circle nest hinge.
* Sketch ``HorizontallyContains`` — HorizontallyContains is
  assembly one-axis nest (inverse HorizontallyInside on
  ``±X``); a sketch pair is not that residual
  (no AABB invent). Sketch ``Inside`` stays
  the two-circle nest hinge.
* Sketch ``VerticallyContains`` — VerticallyContains is
  assembly one-axis nest (inverse VerticallyInside on
  ``±Y``); a sketch pair is not that residual
  (no AABB invent). Sketch ``Inside`` stays
  the two-circle nest hinge.
* Sketch ``LongitudinallyContains`` — LongitudinallyContains is
  assembly one-axis nest (inverse LongitudinallyInside on
  ``±Z``); a sketch pair is not that residual
  (no AABB invent). Sketch ``Inside`` stays
  the two-circle nest hinge.
* ``Higher`` — AIDL Further+ vertical bbox-center compare
  (deGravity/aidl). Kenforma has no center residual on
  Solid / Assembly / Drawing (no AABB invent). Sketch
  ``Above`` stays the Y-up hinge. Assembly ``Above`` stays
  opposing ``+Z``/``-Z`` placement. ``Taller`` stays
  vertical size.
* ``Lower`` — AIDL Further- vertical bbox-center compare
  (deGravity/aidl). Kenforma has no center residual on
  Solid / Assembly / Drawing (no AABB invent). Sketch
  ``Above`` stays the Y-up hinge. Assembly ``Below`` stays
  opposing ``+Z``/``-Z`` placement (inverse Above).
  ``Shorter`` stays vertical size (inverse Taller).
* ``FurtherForward`` — AIDL Further+ longitudinal
  bbox-center compare (deGravity/aidl). Kenforma has no
  center residual on Solid / Assembly / Drawing (no AABB
  invent). Sketch ``Above`` stays the Y-up hinge.
  Assembly ``InFront`` stays opposing ``+Y``/``-Y``
  placement. ``Deeper`` stays longitudinal size.
* ``FurtherBackward`` — AIDL Further- longitudinal
  bbox-center compare (deGravity/aidl). Kenforma has no
  center residual on Solid / Assembly / Drawing (no AABB
  invent). Sketch ``Above`` stays the Y-up hinge.
  Assembly ``Behind`` stays opposing ``+Y``/``-Y``
  placement (inverse InFront). ``Shallower`` stays
  longitudinal size (inverse Deeper).
* ``ForwardOf`` — AIDL Further+ longitudinal bbox-center
  alias of FurtherForward (deGravity/aidl). Kenforma has
  no center residual on Solid / Assembly / Drawing (no
  AABB invent). Sketch ``Above`` stays the Y-up hinge.
  Assembly ``InFront`` stays opposing ``+Y``/``-Y``
  placement. ``Deeper`` stays longitudinal size.
* ``BackwardOf`` — AIDL Further- longitudinal bbox-center
  alias of FurtherBackward (deGravity/aidl). Kenforma has
  no center residual on Solid / Assembly / Drawing (no
  AABB invent). Sketch ``Above`` stays the Y-up hinge.
  Assembly ``Behind`` stays opposing ``+Y``/``-Y``
  placement (inverse InFront). ``Shallower`` stays
  longitudinal size (inverse Deeper).
* ``ToTheRightOf`` — AIDL Beyond+ horizontal (deGravity/aidl;
  same ``+X``/``-X`` faces and plus-side as RightOf).
  Authored Assembly / Drawing ToTheRightOf consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch
  ``ToTheRightOf`` refuses — not a sketch XY hinge and
  not Wider size (no AABB invent). Emit stays
  ``LeftOf`` from opposing ``+X``/``-X`` — ToTheRightOf
  is not invented from AABB or pose.
* ``FullyRightOf`` — AIDL Beyond+ horizontal alias of
  ToTheRightOf (deGravity/aidl; same ``+X``/``-X`` faces
  and plus-side as RightOf). Authored Assembly / Drawing
  FullyRightOf consumes that placement (two-arg flush;
  third-arg authored ``mate_distance`` — never invented).
  Sketch ``FullyRightOf`` refuses — not a sketch XY hinge
  and not Wider size (no AABB invent). Emit stays
  ``LeftOf`` from opposing ``+X``/``-X`` — FullyRightOf
  is not invented from AABB or pose.
* ``ToTheLeftOf`` — AIDL Beyond- horizontal (deGravity/aidl;
  same ``+X``/``-X`` faces and plus-side as LeftOf).
  Authored Assembly / Drawing ToTheLeftOf consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch
  ``ToTheLeftOf`` refuses — not a sketch XY hinge and
  not Wider size (no AABB invent). Emit stays
  ``LeftOf`` from opposing ``+X``/``-X`` — ToTheLeftOf
  is not invented from AABB or pose.
* ``FullyLeftOf`` — AIDL Beyond- horizontal alias of
  ToTheLeftOf (deGravity/aidl; same ``+X``/``-X`` faces
  and plus-side as LeftOf). Authored Assembly / Drawing
  FullyLeftOf consumes that placement (two-arg flush;
  third-arg authored ``mate_distance`` — never invented).
  Sketch ``FullyLeftOf`` refuses — not a sketch XY hinge
  and not Wider size (no AABB invent). Emit stays
  ``LeftOf`` from opposing ``+X``/``-X`` — FullyLeftOf
  is not invented from AABB or pose.
* ``FullyAbove`` — AIDL Beyond- vertical alias of
  Above (deGravity/aidl; same ``+Z``/``-Z`` faces
  and plus-side as Above). Authored Assembly / Drawing
  FullyAbove consumes that placement (two-arg flush;
  third-arg authored ``mate_distance`` — never invented).
  Sketch ``FullyAbove`` refuses — not a sketch XY hinge
  and not Taller size (no AABB invent). Emit stays
  ``Above`` from opposing ``+Z``/``-Z`` — FullyAbove
  is not invented from AABB or pose.
* ``FullyInFront`` — AIDL Beyond- longitudinal alias of
  InFront (deGravity/aidl; same ``+Y``/``-Y`` faces
  and plus-side as InFront). Authored Assembly / Drawing
  FullyInFront consumes that placement (two-arg flush;
  third-arg authored ``mate_distance`` — never invented).
  Sketch ``FullyInFront`` refuses — not a sketch XY hinge
  and not Deeper size (no AABB invent). Emit stays
  ``InFront`` from opposing ``+Y``/``-Y`` — FullyInFront
  is not invented from AABB or pose.
* ``FullyBelow`` — AIDL Beyond- vertical alias of
  Below (deGravity/aidl; same ``+Z``/``-Z`` faces
  and plus-side as Below). Authored Assembly / Drawing
  FullyBelow consumes that placement (two-arg flush;
  third-arg authored ``mate_distance`` — never invented).
  Sketch ``FullyBelow`` refuses — not a sketch XY hinge
  and not Taller size (no AABB invent). Emit stays
  ``Above`` from opposing ``+Z``/``-Z`` — FullyBelow
  is not invented from AABB or pose.
* ``FullyBehind`` — AIDL Beyond+ longitudinal alias of
  Behind (deGravity/aidl; same ``+Y``/``-Y`` faces
  and plus-side as Behind). Authored Assembly / Drawing
  FullyBehind consumes that placement (two-arg flush;
  third-arg authored ``mate_distance`` — never invented).
  Sketch ``FullyBehind`` refuses — not a sketch XY hinge
  and not Deeper size (no AABB invent). Emit stays
  ``InFront`` from opposing ``+Y``/``-Y`` — FullyBehind
  is not invented from AABB or pose.
* ``RightAligned`` — AIDL Aligned+ horizontal
  (deGravity/aidl; same-side ``+X``/``+X``). Authored
  Assembly / Drawing RightAligned consumes that placement
  (two-arg flush; third-arg authored ``mate_distance`` —
  never invented). Sketch ``RightAligned`` refuses — not a
  sketch XY hinge and not Wider size (no AABB invent).
  Emit stays ``LeftOf`` from opposing ``+X``/``-X`` and
  ``Wider`` from same-sign extents — RightAligned is not
  invented from AABB or pose.
* ``AtRight`` — AIDL Aligned+ horizontal alias of
  RightAligned (deGravity/aidl; same-side ``+X``/``+X``).
  Authored Assembly / Drawing AtRight consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch ``AtRight``
  refuses — not a sketch XY hinge and not Wider size
  (no AABB invent). Emit stays ``LeftOf`` from opposing
  ``+X``/``-X`` and ``Wider`` from same-sign extents —
  AtRight is not invented from AABB or pose.
* ``LeftAligned`` — AIDL Aligned- horizontal
  (deGravity/aidl; same-side ``-X``/``-X``). Authored
  Assembly / Drawing LeftAligned consumes that placement
  (two-arg flush; third-arg authored ``mate_distance`` —
  never invented). Sketch ``LeftAligned`` refuses — not a
  sketch XY hinge and not Wider size (no AABB invent).
  Emit stays ``LeftOf`` from opposing ``+X``/``-X`` and
  ``Wider`` from same-sign extents — LeftAligned is not
  invented from AABB or pose.
* ``AtLeft`` — AIDL Aligned- horizontal alias of
  LeftAligned (deGravity/aidl; same-side ``-X``/``-X``).
  Authored Assembly / Drawing AtLeft consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch ``AtLeft``
  refuses — not a sketch XY hinge and not Wider size
  (no AABB invent). Emit stays ``LeftOf`` from opposing
  ``+X``/``-X`` and ``Wider`` from same-sign extents —
  AtLeft is not invented from AABB or pose.
* ``TopAligned`` — AIDL Aligned+ vertical
  (deGravity/aidl; same-side ``+Z``/``+Z``). Authored
  Assembly / Drawing TopAligned consumes that placement
  (two-arg flush; third-arg authored ``mate_distance`` —
  never invented). Sketch ``TopAligned`` refuses — not a
  sketch XY hinge and not Taller size (no AABB invent).
  Emit stays ``Above`` from opposing ``+Z``/``-Z`` and
  ``Taller`` from same-sign extents — TopAligned is not
  invented from AABB or pose.
* ``AtTop`` — AIDL Aligned+ vertical alias of
  TopAligned (deGravity/aidl; same-side ``+Z``/``+Z``).
  Authored Assembly / Drawing AtTop consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch ``AtTop``
  refuses — not a sketch XY hinge and not Taller size
  (no AABB invent). Emit stays ``Above`` from opposing
  ``+Z``/``-Z`` and ``Taller`` from same-sign extents —
  AtTop is not invented from AABB or pose.
* ``BottomAligned`` — AIDL Aligned- vertical
  (deGravity/aidl; same-side ``-Z``/``-Z``). Authored
  Assembly / Drawing BottomAligned consumes that placement
  (two-arg flush; third-arg authored ``mate_distance`` —
  never invented). Sketch ``BottomAligned`` refuses — not a
  sketch XY hinge and not Taller size (no AABB invent).
  Emit stays ``Above`` from opposing ``+Z``/``-Z`` and
  ``Taller`` from same-sign extents — BottomAligned is not
  invented from AABB or pose.
* ``AtBottom`` — AIDL Aligned- vertical alias of
  BottomAligned (deGravity/aidl; same-side ``-Z``/``-Z``).
  Authored Assembly / Drawing AtBottom consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch ``AtBottom``
  refuses — not a sketch XY hinge and not Taller size
  (no AABB invent). Emit stays ``Above`` from opposing
  ``+Z``/``-Z`` and ``Taller`` from same-sign extents —
  AtBottom is not invented from AABB or pose.
* ``FrontAligned`` — AIDL Aligned+ depth
  (deGravity/aidl; same-side ``+Y``/``+Y``). Authored
  Assembly / Drawing FrontAligned consumes that placement
  (two-arg flush; third-arg authored ``mate_distance`` —
  never invented). Sketch ``FrontAligned`` refuses — not a
  sketch XY hinge and not Deeper size (no AABB invent).
  Emit stays ``InFront`` from opposing ``+Y``/``-Y`` and
  ``Deeper`` from same-sign extents — FrontAligned is not
  invented from AABB or pose.
* ``AtFront`` — AIDL Aligned+ depth alias of
  FrontAligned (deGravity/aidl; same-side ``+Y``/``+Y``).
  Authored Assembly / Drawing AtFront consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch ``AtFront``
  refuses — not a sketch XY hinge and not Deeper size
  (no AABB invent). Emit stays ``InFront`` from opposing
  ``+Y``/``-Y`` and ``Deeper`` from same-sign extents —
  AtFront is not invented from AABB or pose.
* ``BackAligned`` — AIDL Aligned- depth
  (deGravity/aidl; same-side ``-Y``/``-Y``). Authored
  Assembly / Drawing BackAligned consumes that placement
  (two-arg flush; third-arg authored ``mate_distance`` —
  never invented). Sketch ``BackAligned`` refuses — not a
  sketch XY hinge and not Deeper size (no AABB invent).
  Emit stays ``InFront`` from opposing ``+Y``/``-Y`` and
  ``Deeper`` from same-sign extents — BackAligned is not
  invented from AABB or pose.
* ``AtBack`` — AIDL Aligned- depth alias of
  BackAligned (deGravity/aidl; same-side ``-Y``/``-Y``).
  Authored Assembly / Drawing AtBack consumes that
  placement (two-arg flush; third-arg authored
  ``mate_distance`` — never invented). Sketch ``AtBack``
  refuses — not a sketch XY hinge and not Deeper size
  (no AABB invent). Emit stays ``InFront`` from opposing
  ``+Y``/``-Y`` and ``Deeper`` from same-sign extents —
  AtBack is not invented from AABB or pose.

Rank diagnosis (``diagnose_sketch``) and overlay DOF chrome are
unchanged.
"""

from __future__ import annotations

import ast
import keyword
import math
from typing import Optional

from kenforma.color import ColorRegistry
from kenforma.sketch import (
    Sketch,
    SketchArc,
    SketchCircle,
    SketchConstruction,
    SketchLine,
    SketchPlane,
    SketchPoint,
)
from kenforma.units import (
    Q_,
    UnitSystem,
    cm,
    degree,
    ft,
    inch,
    meter,
    mm,
    radian,
)


#: Kinds this slice knows how to spell. Everything else is skipped.
EMITTABLE_KINDS = frozenset({
    'coincident',
    'parallel',
    'equal',
    'distance',
    'horizontal',
    'vertical',
    'perpendicular',
    'midpoint',
    'symmetric',
    'tangent',
    'on_curve',
    'concentric',
    'fixed_point',
    'radius',
    'length',
    'angle',
    'above',
    'left_of',
    'taller',
    'inside',
    'centered',
})

_UNARY = frozenset({'horizontal', 'vertical'})

#: AIDL compositional constructors (deGravity/aidl). Parent-level;
#: they do not join SolveSpace groups.
_COMPOSITIONAL = {
    'above':    'Above',
    'left_of':  'LeftOf',
    'taller':   'Taller',
    'inside':   'Inside',
    'centered': 'Centered',
}

_NESTABLE = frozenset({'Structure', 'Hole', 'Assembly', 'Solid', 'Drawing'})

_CTOR = {
    'coincident':    'Coincident',
    'parallel':      'Parallel',
    'equal':         'Equal',
    'perpendicular': 'Perpendicular',
    'horizontal':    'Horizontal',
    'vertical':      'Vertical',
    'tangent':       'Tangent',
}

_UNIT_TOKENS = (
    (inch,   'inch'),
    (mm,     'mm'),
    (cm,     'cm'),
    (meter,  'meter'),
    (ft,     'ft'),
    (degree, 'degree'),
    (radian, 'radian'),
)


#: Canonical face names an author wrote. Named faces are skipped —
#: emit does not read normals / AABB to invent an axis.
_CANONICAL_FACES = frozenset({'+X', '-X', '+Y', '-Y', '+Z', '-Z'})

#: Mate kinds that carry two face planes. Axis / angle / parallel
#: kinds do not encode Above / LeftOf / Taller / Wider / Deeper / InFront.
_FACE_MATE_KINDS = frozenset({'COINCIDENT', 'OFFSET'})

#: Placement constructors from an opposing-face pair on one axis.
#: InFront follows Above (minus-named instance is on the + side).
_PLACEMENT_FROM_AXIS = {
    'Z': 'Above',
    'X': 'LeftOf',
    'Y': 'InFront',
}

#: Placement ctors whose left operand named ``-axis`` (AIDL "beyond").
_PLACEMENT_MINUS_LEFT = frozenset({'Above', 'InFront'})

#: Planar combo Inside / Centered needs both of these axes.
_PLANAR_AXES = frozenset({'X', 'Z'})

#: Planar faces AIDL Inside uses (HorizontallyInside + VerticallyInside
#: mapped to X and Z, same axes emit already uses for LeftOf / Above).
_INSIDE_FACES = ('+X', '-X', '+Z', '-Z')

#: Size constructors from a same-sign pair of extents on one axis.
_SIZE_FROM_AXIS = {
    'Z': 'Taller',
    'X': 'Wider',
    'Y': 'Deeper',
}

#: SI metres; authored offsets at this scale are the same span.
_SIZE_EPS_SI = 1e-12


# ── Structure-tree parse (emit → shape; no exec) ──────────────────────────────


# ── Solve consume (Solid → ConstraintSolver; Assembly → solve_assembly) ───────

#: Residual-backed AIDL constructors the Solid path reconstructs and
#: solves. Sketch ``Parallel`` is the two-line residual (cross = 0;
#: construction unwraps). Mixed / point / circle Parallel refuse
#: (a point or circle bbox is not that residual; no AABB invent).
#: A third argument is refused — Parallel has no offset. Assembly
#: Parallel refuses (sketch two-line residual, not mate_parallel;
#: no AABB invent). Sketch ``Perpendicular`` is the two-line
#: residual (dot = 0; construction unwraps). Mixed / point /
#: circle Perpendicular refuse (a point or circle bbox is not
#: that residual; no AABB invent). A third argument is refused
#: — Perpendicular has no offset. Assembly Perpendicular refuses
#: (sketch two-line residual, not mate_perpendicular; no AABB
#: invent). Sketch ``Horizontal`` is the one-line residual
#: (start_y = end_y; construction unwraps). Point / circle /
#: mixed Horizontal refuse (a point or circle bbox is not
#: that residual; no AABB invent). A second argument is
#: refused — Horizontal has no offset and is not Vertical.
#: Assembly Horizontal refuses (sketch one-line residual,
#: not a mate; no AABB invent). Sketch ``Vertical`` is the one-line residual
#: (start_x = end_x; construction unwraps). Point / circle /
#: mixed Vertical refuse (a point or circle bbox is not
#: that residual; no AABB invent). A second argument is
#: refused — Vertical has no offset and is not Symmetric.
#: Assembly Vertical refuses (sketch one-line residual,
#: not a mate; no AABB invent). Sketch ``Symmetric`` is the
#: two-point residual (midpoint on the about-line, AB
#: perpendicular; construction unwraps). Mixed / line /
#: circle Symmetric refuse (a line or circle bbox is not
#: that residual; no AABB invent). A fourth argument is
#: refused — Symmetric has no offset and is not Tangent.
#: Unary Symmetric is not Vertical. Assembly Symmetric
#: refuses (sketch two-point residual, not a mate; no
#: AABB invent). Sketch ``Tangent`` is the circle–line /
#: circle–circle residual (dist² − R² / d² − (r1+r2)²;
#: construction unwraps). Mixed / point / line Tangent
#: refuse (a point or two-line bbox is not that residual;
#: no AABB invent). A third argument is refused — Tangent
#: has no offset and is not Symmetric. Assembly Tangent
#: refuses (sketch circle–line / circle–circle residual,
#: not a mate; no AABB invent). Sketch ``Diameter`` is the
#: unary circle residual (value is 2r; construction
#: unwraps). Line / point Diameter refuse (a line bbox
#: is not that residual — Diameter is not Length; no
#: AABB invent). Two-entity Diameter is not Tangent.
#: A third argument is refused — Diameter has no offset
#: and is not Symmetric. Assembly Diameter refuses
#: (sketch unary circle residual, not a mate; no AABB
#: invent). Solid-child Hole ``Diameter`` is the same
#: residual (value is the bore / tapped tap-drill /
#: cbore / csk). Line / point / two-entity Hole
#: Diameter refuse — Hole Diameter is not OnCurve /
#: Radius / Coincident / Length / Fixed / Distance /
#: Equal / Angle / Tangent / Concentric, and a
#: mismatched tapped / cbore / csk Diameter does not
#: invent bore Diameter or thread-major Diameter.
#: Drawing-root Hole flattens so Diameter can consume
#: when the residual matches. An empty Drawing-root
#: Hole still skips (no residual). Assembly Hole stays
#: skipped (not a mate). Sketch
#: ``Length`` is the unary line residual
#: (value is the span; construction unwraps). Circle /
#: point Length refuse (a circle bbox is not that
#: residual — Length is not Diameter; no AABB invent).
#: Two-entity Length is not Tangent. A third argument
#: is refused — Length has no offset and is not Equal.
#: Assembly Length refuses (sketch unary line residual,
#: not a mate; no AABB invent). Sketch ``Equal`` is the
#: two-line residual (squared lengths equal; construction
#: unwraps). Mixed / point / circle Equal refuse (a
#: point or circle bbox is not that residual — Equal is
#: not Length / Diameter / Tangent; no AABB invent).
#: Unary Equal is not Length. A third argument is
#: refused — Equal has no offset and is not Length.
#: Assembly Equal refuses (sketch two-line residual,
#: not a mate; no AABB invent). Sketch ``EqualLength``
#: (deGravity/aidl) is the same two-line residual
#: (construction unwraps). Line–circle / line–arc /
#: circle–circle / point EqualLength refuse — a
#: circumference is not a line length (no AABB invent;
#: Length / Diameter / Tangent / Radius / Hole
#: Diameter are not invented). Unary EqualLength is
#: not Length. A third argument is refused —
#: EqualLength has no offset and is not Length.
#: Assembly EqualLength refuses (sketch two-line
#: residual, not a mate; no AABB invent). Emit stays
#: ``Equal`` — ``EqualLength`` is not invented.
#: Sketch ``EqualRadius`` (deGravity/aidl) is the
#: two-circle / circle–arc residual (radii equal;
#: construction unwraps). Line–line / line–circle /
#: line–arc / point EqualRadius refuse — a line
#: length is not a radius (no AABB invent; EqualLength
#: / Length / Diameter / Tangent / Radius / Hole
#: Diameter are not invented). Unary EqualRadius is
#: not Radius / Diameter. A third argument is refused
#: — EqualRadius has no offset and is not Radius.
#: Assembly EqualRadius refuses (sketch two-circle
#: residual, not a mate; no AABB invent). Emit stays
#: ``Equal`` — ``EqualRadius`` is not invented.
#: Sketch ``EqualAngle`` (deGravity/aidl) is the
#: two line-pair residual (construction unwraps).
#: Two-line / point / circle / mixed EqualAngle
#: refuse — a two-line pair is not Angle /
#: Equal / EqualLength (no AABB invent; Parallel
#: and a numeric Angle are not invented). Unary
#: EqualAngle is not Angle / Length. A fifth
#: argument is refused — EqualAngle has no
#: offset and is not Angle. Six-point /
#: eight-point EqualAngle refuse — unnamed
#: lines are not invented. Assembly EqualAngle
#: refuses (sketch four-line residual, not a
#: mate). AIDL emit stays ``Angle`` —
#: ``EqualAngle`` is not invented.
#: Sketch ``EqualPointLineDistance`` (deGravity/aidl)
#: is the two point–line residual (signed distances
#: equal; construction unwraps). Two-arg / two-line /
#: point / circle / mixed EqualPointLineDistance
#: refuse — a two-arg point–line pair is not
#: Distance / OnCurve (no AABB invent; Equal /
#: EqualLength / EqualAngle / Length / Diameter /
#: Hole Diameter are not invented). Unary
#: EqualPointLineDistance is not Distance / Length.
#: A fifth argument is refused —
#: EqualPointLineDistance has no offset and is
#: not Distance. Six-point forms refuse — unnamed
#: lines are not invented. Assembly
#: EqualPointLineDistance refuses (sketch two
#: point–line residual, not a mate). AIDL emit
#: stays ``Equation(Distance)`` —
#: ``EqualPointLineDistance`` is not invented.
#: Sketch ``LengthRatio`` (deGravity/aidl) is the
#: two-line residual (length of L2 is ratio times
#: L1; construction unwraps). Two-line-without-
#: ratio / point / circle / mixed LengthRatio
#: refuse — a two-line pair is not Equal /
#: EqualLength (no AABB invent; Length /
#: Diameter / Distance / Hole Diameter are not
#: invented). Unary LengthRatio is not Length.
#: A length Quantity is not a ratio —
#: LengthRatio is not Length. Four-point forms
#: refuse — unnamed lines are not invented. A
#: fourth argument is refused — LengthRatio has
#: no offset and is not Length. Assembly
#: LengthRatio refuses (sketch two-line residual,
#: not a mate). AIDL emit stays ``Equal`` /
#: ``Length`` — ``LengthRatio`` is not invented.
#: Sketch ``Equation`` (deGravity/aidl
#: GeneralConstraint) is the two-point Distance
#: residual when the authored form is
#: ``Equation(Distance(A, B) == span)``
#: (construction unwraps). Bare / entity-equality /
#: valueless / Length / Angle / Equal /
#: EqualLength / EqualRadius / EqualAngle /
#: EqualPointLineDistance / LengthRatio Equation
#: refuse — Equation is not Length / Equal /
#: LengthRatio / Coincident (no AABB invent;
#: EqualPointLineDistance is not invented from
#: ``Distance == Distance``). A second argument
#: is refused — Equation has no extra residual.
#: Assembly Equation refuses (sketch two-point
#: Distance residual, not a mate). AIDL emit
#: stays ``Equation(Distance)`` —
#: ``Equation(Length)`` / ``Equation(Equal)`` /
#: ``Equation(LengthRatio)`` are not invented.
#: Sketch ``HorizontallySymmetric`` (deGravity/aidl)
#: is the two-point residual across the sketch
#: v-axis (Kenforma Y-axis / ``x=0``;
#: construction unwraps). Line / circle / mixed /
#: unary / valued HorizontallySymmetric refuse —
#: a line or circle bbox is not that residual
#: (no AABB invent; Symmetric / Coincident /
#: Horizontal / Vertical / Equal / Length /
#: Diameter / Hole Diameter are not invented).
#: A two-point pair does not invent an about-line
#: — that is Symmetric. A third argument is
#: refused — HorizontallySymmetric has no offset
#: and is not Symmetric. Assembly
#: HorizontallySymmetric refuses (sketch two-point
#: residual, not a mate). AIDL emit stays
#: ``Symmetric`` — ``HorizontallySymmetric`` is
#: not invented. Emit of
#: ``sk.horizontally_symmetric`` stays skipped.
#: Sketch ``VerticallySymmetric`` (deGravity/aidl)
#: is the two-point residual across the sketch
#: h-axis (Kenforma X-axis / ``y=0``;
#: construction unwraps). Line / circle / mixed /
#: unary / valued VerticallySymmetric refuse —
#: a line or circle bbox is not that residual
#: (no AABB invent; Symmetric / Coincident /
#: Horizontal / Vertical / Equal / Length /
#: Diameter / Hole Diameter /
#: HorizontallySymmetric are not invented).
#: A two-point pair does not invent an about-line
#: — that is Symmetric. A third argument is
#: refused — VerticallySymmetric has no offset
#: and is not Symmetric. Assembly
#: VerticallySymmetric refuses (sketch two-point
#: residual, not a mate). AIDL emit stays
#: ``Symmetric`` — ``VerticallySymmetric`` is
#: not invented. Emit of
#: ``sk.vertically_symmetric`` stays skipped.
#: Sketch ``Orthogonal`` (Jones et al.;
#: deGravity/aidl) is the two-line
#: Perpendicular synonym (dot = 0;
#: construction unwraps). Point / circle /
#: mixed / unary / valued Orthogonal refuse —
#: a point or circle bbox is not that residual
#: (no AABB invent; Symmetric / Coincident /
#: Horizontal / Vertical / Equal / Length /
#: Diameter / Hole Diameter /
#: HorizontallySymmetric / VerticallySymmetric
#: are not invented). A two-line pair does not
#: invent an about-line — that is Symmetric.
#: A third argument is refused — Orthogonal
#: has no offset and is not Symmetric.
#: Assembly Orthogonal refuses (sketch
#: two-line residual, not a mate). AIDL emit
#: stays ``Perpendicular`` — ``Orthogonal`` is
#: not invented.
#: Sketch ``LengthDifference`` (deGravity/aidl)
#: is the two-line residual (``|L1| − |L2|``
#: equals the authored nonzero length Quantity;
#: construction unwraps). Two-line-without-
#: difference / point / circle / mixed / unary /
#: unitless / four-point / zero-difference
#: LengthDifference refuse — a point or circle
#: bbox is not that residual (no AABB invent;
#: Equal / EqualLength / Length / LengthRatio /
#: Diameter / Hole Diameter / Orthogonal are
#: not invented). Unary LengthDifference is not
#: Length. A unitless number is not LengthRatio.
#: A zero difference is not Equal. Four-point
#: forms refuse — unnamed lines are not
#: invented. A fourth argument is refused —
#: LengthDifference has no offset and is not
#: Length. Assembly LengthDifference refuses
#: (sketch two-line residual, not a mate).
#: AIDL emit stays ``Equal`` / ``Length`` —
#: ``LengthDifference`` is not invented. Emit
#: of ``sk.length_difference`` stays skipped.
#: Sketch ``Coincident`` is the
#: two-point residual (Δx = 0, Δy = 0; construction
#: unwraps) or the point-on-curve residual (point +
#: line / circle). Line / circle Coincident refuse (a
#: line or circle bbox is not that residual —
#: Coincident is not Equal / Length / Tangent; no AABB
#: invent). Unary Coincident is not Length. A third
#: argument is refused — Coincident has no offset and
#: is not Equal / Length. Assembly Coincident refuses
#: (sketch two-point / point-on-curve residual, not a
#: mate; no AABB invent). Sketch ``AtMidpoint`` is the
#: point-on-line-midpoint residual (P = (A+B)/2;
#: construction unwraps). Point / circle AtMidpoint
#: refuse (a point pair or circle bbox is not that
#: residual — AtMidpoint is not Coincident / Equal /
#: Length; no AABB invent). Unary AtMidpoint is not
#: Length. A third argument is refused — AtMidpoint
#: has no offset and is not Coincident / Equal /
#: Length. Assembly AtMidpoint refuses (sketch
#: point-on-line-midpoint residual, not a mate; no
#: AABB invent). Sketch ``Angle`` is the unary line
#: heading (from +X) or two-line residual (value is
#: theta; construction unwraps). Point / circle Angle
#: refuse (a point pair or circle bbox is not that
#: residual — Angle is not AtMidpoint / Coincident /
#: Length / Equal; no AABB invent). Unary Angle
#: without a value is not Length. Two-line Angle
#: without a value is not Equal. A length Quantity
#: is not Length. A fourth argument is refused —
#: Angle has no offset and is not Equal / Length.
#: Assembly Angle refuses (sketch unary-line /
#: two-line residual, not a mate; no AABB invent).
#: Sketch Fixed reconstructs as the unary point
#: residual (construction unwraps). Line / circle
#: Fixed refuse (no AABB invent). Two-entity Fixed
#: is not Coincident / AtMidpoint / Equal / Angle.
#: Unary Fixed on a line is not Length / Angle.
#: Assembly Fixed refuses (sketch unary-point
#: residual, not a mate; no AABB invent).
#: Sketch ``Distance`` is the two-point residual
#: (dx² + dy² − target²; construction unwraps). Line /
#: circle Distance refuse (no AABB invent). Unary
#: Distance is not Fixed. Two-point Distance
#: without a value is not Coincident. Distance on a
#: line is not Length. Two-line Distance is not
#: Equal / Angle. Point–line Distance is not
#: AtMidpoint. A fourth argument is refused —
#: Distance has no offset and is not Length / Equal /
#: Angle / AtMidpoint / Coincident / Fixed. Assembly
#: Distance refuses (sketch two-point residual, not a
#: mate; no AABB invent).
#: Sketch ``Concentric`` is the two-circle residual
#: (centre coincidence; construction unwraps). Point /
#: line Concentric refuse (no AABB invent). Unary
#: Concentric is not Fixed / Length / Diameter.
#: Two-point Concentric is not Coincident / Distance.
#: Point–line Concentric is not Coincident /
#: AtMidpoint. Two-line Concentric is not Equal /
#: Angle / Distance. Line–circle Concentric is not
#: Tangent. A third argument is refused — Concentric
#: has no offset and is not Distance / Equal / Length /
#: Angle / AtMidpoint / Coincident / Fixed. Assembly
#: Concentric refuses (sketch two-circle centre
#: coincidence, not a mate; no AABB invent).
#: Sketch ``Radius`` is the unary circle / arc
#: residual (value is r; construction unwraps).
#: Line / point Radius refuse (no AABB invent).
#: Unary Radius is not Diameter / Fixed / Length.
#: Two-entity Radius is not Tangent / Concentric /
#: Coincident / Distance / Equal / Angle. A third
#: argument is refused — Radius has no offset and
#: is not Diameter / Distance / Equal / Length /
#: Angle / AtMidpoint / Coincident / Fixed /
#: Concentric / Tangent. Assembly Radius refuses
#: (sketch unary circle / arc residual, not a
#: mate; no AABB invent). AIDL has no Radius
#: ctor — emit stays ``Diameter`` (2r).
#: Sketch ``OnCurve`` / ``PointOn`` is the
#: point-on-curve residual (``sk.on_curve``;
#: construction unwraps). Two-point / two-line /
#: two-circle / line-circle OnCurve refuse (no
#: AABB invent). Two-point OnCurve is not
#: Coincident / Distance. Two-line OnCurve is
#: not Equal / Angle / Distance. Two-circle
#: OnCurve is not Concentric / Tangent.
#: Line–circle OnCurve is not Tangent. Unary
#: OnCurve is not Fixed / Length / Diameter /
#: Radius. A third argument is refused —
#: OnCurve has no offset and is not Distance /
#: Equal / Length / Angle / AtMidpoint /
#: Coincident / Fixed / Radius / Diameter /
#: Concentric / Tangent. Assembly OnCurve /
#: PointOn refuses (sketch point-on-curve
#: residual, not a mate; no AABB invent).
#: AIDL emit of ``sk.on_curve`` stays
#: ``Coincident(point, curve)`` —
#: ``AddConstraint(OnCurve)`` / ``PointOn``
#: is not invented.
#: Sketch ``Above`` / ``LeftOf`` are the named
#: inequality hinge (two points; two-arg flush; a third length
#: argument is the authored min-gap, never invented). Mixed /
#: line-circle Above / LeftOf refuse (a line or circle bbox is
#: not a hinge; no AABB invent). Sketch ``Taller`` / ``Inside`` are the
#: named size / combo hinge (two lines or two circles / two
#: circles; two-arg flush size / nest; a third length is the
#: authored size-delta / clearance, never invented). Mixed /
#: point Taller and line-line Inside refuse (no AABB invent).
#: Sketch ``Centered`` is the named planar-combo equality (two
#: circles: centres; two lines: midpoints); a third argument is
#: refused (AIDL has no size). Mixed / point Centered refuse.
#: Assembly
#: Taller / Wider consume the shared minus-face coincident;
#: an authored third length is the plus-face size-delta
#: (never invented). Assembly Inside consumes planar
#: containment as ``HINGE`` mates (two-arg flush nest; an
#: authored third length is one nest clearance, never
#: invented). Assembly Centered consumes planar midplanes as
#: ``MIDPLANE`` mates (a third argument is refused). Assembly
#: placement (Above / LeftOf / InFront / Behind / Below /
#: RightOf / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack) is consumed separately: two-arg is flush
#: coincident; a third length argument is the authored
#: ``mate_distance``. Behind is the inverse of InFront
#: (same ``+Y``/``-Y``, swapped plus-side). Below is the
#: inverse of Above (same ``+Z``/``-Z``, swapped plus-side).
#: RightOf is the inverse of LeftOf (same ``+X``/``-X``,
#: swapped plus-side). ToTheRightOf is AIDL Beyond+
#: horizontal (same ``+X``/``-X`` and plus-side as RightOf).
#: FullyRightOf is AIDL's Beyond+ horizontal alias of
#: ToTheRightOf (same ``+X``/``-X`` and plus-side as
#: RightOf). ToTheLeftOf is AIDL Beyond- horizontal
#: (same ``+X``/``-X`` and plus-side as LeftOf).
#: FullyLeftOf is AIDL's Beyond- horizontal alias of
#: ToTheLeftOf (same ``+X``/``-X`` and plus-side as
#: LeftOf). FullyAbove is AIDL's Beyond- vertical
#: alias of Above (same ``+Z``/``-Z`` and plus-side as
#: Above). FullyInFront is AIDL's Beyond-
#: longitudinal alias of InFront (same ``+Y``/``-Y``
#: and plus-side as InFront). FullyBelow is AIDL's
#: Beyond- vertical alias of Below (same ``+Z``/``-Z``
#: and plus-side as Below). FullyBehind is AIDL's
#: Beyond+ longitudinal alias of Behind (same ``+Y``/``-Y``
#: and plus-side as Behind). RightAligned is AIDL
#: Aligned+ horizontal (same-side ``+X``/``+X``).
#: AtRight is AIDL's Aligned+ horizontal alias of
#: RightAligned (same-side ``+X``/``+X``).
#: LeftAligned is AIDL Aligned- horizontal
#: (same-side ``-X``/``-X``). AtLeft is AIDL's
#: Aligned- horizontal alias of LeftAligned
#: (same-side ``-X``/``-X``). TopAligned is AIDL
#: Aligned+ vertical (same-side ``+Z``/``+Z``).
#: AtTop is AIDL's Aligned+ vertical alias of
#: TopAligned (same-side ``+Z``/``+Z``).
#: BottomAligned is AIDL Aligned- vertical
#: (same-side ``-Z``/``-Z``).
#: AtBottom is AIDL's Aligned- vertical alias of
#: BottomAligned (same-side ``-Z``/``-Z``).
#: FrontAligned is AIDL Aligned+ depth
#: (same-side ``+Y``/``+Y``).
#: AtFront is AIDL's Aligned+ depth alias of
#: FrontAligned (same-side ``+Y``/``+Y``).
#: BackAligned is AIDL Aligned- depth
#: (same-side ``-Y``/``-Y``).
#: AtBack is AIDL's Aligned- depth alias of
#: BackAligned (same-side ``-Y``/``-Y``).
#: Sketch InFront is an honest refuse
#: (assembly longitudinal +Y/−Y placement; no XY residual).
#: Sketch Behind / Below / RightOf / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack are honest refuses
#: (no XY residual). Sketch Shorter is
#: an honest refuse (assembly Taller inverse; no Y-span
#: residual). Sketch Wider is an honest refuse
#: (assembly horizontal size; no X-span residual).
#: Sketch Narrower is an honest refuse
#: (assembly Wider inverse; no X-span residual). Sketch
#: Deeper is an honest refuse (assembly longitudinal
#: size; no sketch residual). Sketch Shallower is
#: an honest refuse (assembly Deeper inverse; no
#: sketch residual). Sketch Contains is
#: an honest refuse (assembly Inside inverse; no
#: sketch residual). Sketch HorizontallyCentered is
#: an honest refuse (assembly one-axis +X midplane; no
#: sketch residual). Sketch HorizontallyAligned is
#: an honest refuse (AIDL Aligned horizontal midplane
#: alias of HorizontallyCentered; no sketch residual).
#: Sketch CenteredHorizontally is
#: an honest refuse (AIDL Centered horizontal midplane
#: alias of HorizontallyCentered; no sketch residual).
#: Sketch VerticallyCentered is
#: an honest refuse (assembly one-axis +Y midplane; no
#: sketch residual). Sketch VerticallyAligned is
#: an honest refuse (AIDL Aligned vertical midplane
#: alias of VerticallyCentered; no sketch residual).
#: Sketch CenteredVertically is
#: an honest refuse (AIDL Centered vertical midplane
#: alias of VerticallyCentered; no sketch residual).
#: Sketch AlignedHorizontally is
#: an honest refuse (AIDL Aligned horizontal midplane
#: word-order alias of HorizontallyAligned; no sketch residual).
#: Sketch AlignedVertically is
#: an honest refuse (AIDL Aligned vertical midplane
#: word-order alias of VerticallyAligned; no sketch residual).
#: Sketch AlignedLongitudinally is
#: an honest refuse (AIDL Aligned longitudinal midplane
#: word-order alias of LongitudinallyAligned; no sketch residual).
#: Sketch CenteredLongitudinally is
#: an honest refuse (AIDL Centered longitudinal midplane
#: alias of LongitudinallyCentered; no sketch residual).
#: Sketch CenteredWith is
#: an honest refuse (AIDL Centered planar combo
#: alias of Centered; no distinct sketch residual).
#: Sketch LongitudinallyCentered is
#: an honest refuse (assembly one-axis +Z midplane; no)
#: sketch residual). Sketch LongitudinallyAligned is
#: an honest refuse (AIDL Aligned longitudinal midplane
#: alias of LongitudinallyCentered; no sketch residual).
#: Sketch HorizontallyInside is
#: an honest refuse (assembly one-axis ±X nest; no
#: sketch residual). Sketch VerticallyInside is
#: an honest refuse (assembly one-axis ±Y nest; no
#: sketch residual). Sketch LongitudinallyInside is
#: an honest refuse (assembly one-axis ±Z nest; no
#: sketch residual). Sketch HorizontallyContains is
#: an honest refuse (assembly one-axis ±X nest inverse
#: HorizontallyInside; no sketch residual). Sketch
#: VerticallyContains is an honest refuse (assembly
#: one-axis ±Y nest inverse VerticallyInside; no
#: sketch residual). Sketch LongitudinallyContains is
#: an honest refuse (assembly one-axis ±Z nest inverse
#: LongitudinallyInside; no sketch residual). AIDL
#: ``Width`` / ``Height`` / ``Depth`` are an honest refuse —
#: Kenforma does not author absolute bbox sizes (no AABB invent).
#: Higher is an honest refuse (AIDL Further+ vertical
#: bbox-center compare; not Above placement and not
#: Taller size; no AABB invent).
#: Lower is an honest refuse (AIDL Further- vertical
#: bbox-center compare; not Below placement and not
#: Shorter size; no AABB invent).
#: FurtherForward is an honest refuse (AIDL Further+
#: longitudinal bbox-center compare; not InFront
#: placement and not Deeper size; no AABB invent).
#: FurtherBackward is an honest refuse (AIDL Further-
#: longitudinal bbox-center compare; not Behind
#: placement and not Shallower size; no AABB invent).
#: ForwardOf is an honest refuse (AIDL Further+
#: longitudinal alias of FurtherForward; not InFront
#: placement and not Deeper size; no AABB invent).
#: BackwardOf is an honest refuse (AIDL Further-
#: longitudinal alias of FurtherBackward; not Behind
#: placement and not Shallower size; no AABB invent).
#: ToTheRightOf consumes as AIDL Beyond+ horizontal
#: (same ``+X``/``-X`` and plus-side as RightOf). Sketch
#: ToTheRightOf is an honest refuse (no XY residual;
#: no AABB invent).
#: FullyRightOf consumes as AIDL's Beyond+ horizontal
#: alias of ToTheRightOf (same ``+X``/``-X`` and plus-side
#: as RightOf). Sketch FullyRightOf is an honest refuse
#: (no XY residual; no AABB invent).
#: ToTheLeftOf consumes as AIDL Beyond- horizontal
#: (same ``+X``/``-X`` and plus-side as LeftOf). Sketch
#: ToTheLeftOf is an honest refuse (no XY residual;
#: no AABB invent).
#: FullyLeftOf consumes as AIDL's Beyond- horizontal
#: alias of ToTheLeftOf (same ``+X``/``-X`` and plus-side
#: as LeftOf). Sketch FullyLeftOf is an honest refuse
#: (no XY residual; no AABB invent).
#: FullyAbove consumes as AIDL's Beyond- vertical
#: alias of Above (same ``+Z``/``-Z`` and plus-side
#: as Above). Sketch FullyAbove is an honest refuse
#: (no XY residual; no AABB invent).
#: FullyInFront consumes as AIDL's Beyond- longitudinal
#: alias of InFront (same ``+Y``/``-Y`` and plus-side
#: as InFront). Sketch FullyInFront is an honest refuse
#: (no XY residual; no AABB invent).
#: FullyBelow consumes as AIDL's Beyond- vertical
#: alias of Below (same ``+Z``/``-Z`` and plus-side
#: as Below). Sketch FullyBelow is an honest refuse
#: (no XY residual; no AABB invent).
#: FullyBehind consumes as AIDL's Beyond+ longitudinal
#: alias of Behind (same ``+Y``/``-Y`` and plus-side
#: as Behind). Sketch FullyBehind is an honest refuse
#: (no XY residual; no AABB invent).
#: RightAligned consumes as AIDL Aligned+ horizontal
#: (same-side ``+X``/``+X``). Sketch RightAligned is an
#: honest refuse (no XY residual; no AABB invent).
#: AtRight consumes as AIDL's Aligned+ horizontal
#: alias of RightAligned (same ``+X``/``+X`` and plus-side
#: as RightAligned). Sketch AtRight is an honest refuse
#: (no XY residual; no AABB invent).
#: LeftAligned consumes as AIDL Aligned- horizontal
#: (same-side ``-X``/``-X``). Sketch LeftAligned is an
#: honest refuse (no XY residual; no AABB invent).
#: AtLeft consumes as AIDL's Aligned- horizontal
#: alias of LeftAligned (same ``-X``/``-X`` and minus-side
#: as LeftAligned). Sketch AtLeft is an honest refuse
#: (no XY residual; no AABB invent).
#: TopAligned consumes as AIDL Aligned+ vertical
#: (same-side ``+Z``/``+Z``). Sketch TopAligned is an
#: honest refuse (no XY residual; no AABB invent).
#: AtTop consumes as AIDL's Aligned+ vertical
#: alias of TopAligned (same ``+Z``/``+Z`` and plus-side
#: as TopAligned). Sketch AtTop is an honest refuse
#: (no XY residual; no AABB invent).
#: BottomAligned consumes as AIDL Aligned- vertical
#: (same-side ``-Z``/``-Z``). Sketch BottomAligned is an
#: honest refuse (no XY residual; no AABB invent).
#: AtBottom consumes as AIDL's Aligned- vertical
#: alias of BottomAligned (same ``-Z``/``-Z`` and minus-side
#: as BottomAligned). Sketch AtBottom is an honest refuse
#: (no XY residual; no AABB invent).
#: FrontAligned consumes as AIDL Aligned+ depth
#: (same-side ``+Y``/``+Y``). Sketch FrontAligned is an
#: honest refuse (no XY residual; no AABB invent).
#: AtFront consumes as AIDL's Aligned+ depth
#: alias of FrontAligned (same ``+Y``/``+Y`` and plus-side
#: as FrontAligned). Sketch AtFront is an honest refuse
#: (no XY residual; no AABB invent).
#: BackAligned consumes as AIDL Aligned- depth
#: (same-side ``-Y``/``-Y``). Sketch BackAligned is an
#: honest refuse (no XY residual; no AABB invent).
#: AtBack consumes as AIDL's Aligned- depth
#: alias of BackAligned (same ``-Y``/``-Y`` and minus-side
#: as BackAligned). Sketch AtBack is an honest refuse
#: (no XY residual; no AABB invent).
#: Leftover Equation wrappers that parse so leftover forms can
#: honest-refuse (do not invent Length / Equal / LengthRatio /
#: Coincident from ``Equation(...)``). Only ``Distance(A, B)
#: == span`` consumes.
_EQUATION_WRAPPED_CTORS = frozenset({
    'Length',
    'Angle',
    'Diameter',
    'Radius',
    'Equal',
    'EqualLength',
    'EqualRadius',
    'EqualAngle',
    'EqualPointLineDistance',
    'LengthRatio',
    'LengthDifference',
    'Coincident',
    'Fixed',
    'Horizontal',
    'Vertical',
    'Parallel',
    'Perpendicular',
    'AtMidpoint',
    'Symmetric',
    'Tangent',
    'Concentric',
    'OnCurve',
    'PointOn',
})

_SOLVE_CTORS = frozenset({
    'Length',
    'Angle',
    'Horizontal',
    'Vertical',
    'Coincident',
    'Parallel',
    'Perpendicular',
    'Equal',
    'EqualLength',
    'EqualRadius',
    'EqualAngle',
    'EqualPointLineDistance',
    'LengthRatio',
    'LengthDifference',
    'AtMidpoint',
    'Fixed',
    'Distance',
    'Concentric',
    'Radius',
    'OnCurve',
    'PointOn',
    'Symmetric',
    'Tangent',
    'Diameter',
    'Equation',
    'HorizontallySymmetric',
    'VerticallySymmetric',
    'Orthogonal',
    'Above',
    'LeftOf',
    'Taller',
    'Inside',
    'Centered',
})

_COMPOSITIONAL_CTORS = frozenset({
    'Above', 'LeftOf', 'Taller', 'Wider',
    'Inside', 'Centered', 'InFront', 'Behind',
    'Below', 'RightOf', 'Shorter', 'Narrower',
    'Deeper', 'Shallower', 'Contains',
    'HorizontallyCentered', 'HorizontallyAligned',
    'CenteredHorizontally',
    'VerticallyCentered', 'VerticallyAligned',
    'CenteredVertically',
    'AlignedHorizontally',
    'AlignedVertically',
    'AlignedLongitudinally',
    'CenteredLongitudinally',
    'CenteredWith',
    'LongitudinallyCentered', 'LongitudinallyAligned',
    'HorizontallyInside', 'VerticallyInside',
    'LongitudinallyInside',
    'HorizontallyContains',
    'VerticallyContains',
    'LongitudinallyContains',
    'Higher',
    'Lower',
    'FurtherForward',
    'FurtherBackward',
    'ForwardOf',
    'BackwardOf',
    'ToTheRightOf',
    'FullyRightOf',
    'ToTheLeftOf',
    'FullyLeftOf',
    'FullyAbove',
    'FullyInFront',
    'FullyBelow',
    'FullyBehind',
    'RightAligned',
    'AtRight',
    'LeftAligned',
    'AtLeft',
    'TopAligned',
    'AtTop',
    'BottomAligned',
    'AtBottom',
    'FrontAligned',
    'AtFront',
    'BackAligned',
    'AtBack',
    'AbuttingRight',
    'OnRight',
    'AbuttingTop',
    'OnTop',
    'Atop',
    'AbuttingFront',
    'OnFront',
})

#: Placement constructors this slice consumes on canonical
#: faces. Two-arg is flush coincident. A third length
#: argument is authored ``mate_distance`` (never invented).
#: ``plus_side`` is which operand named ``+axis`` (emit's
#: ``_placement_from_opposing``). RightAligned is AIDL
#: Aligned+ horizontal: same-side ``+X``/``+X`` (not
#: opposing Beyond). AtRight is AIDL's Aligned+
#: horizontal alias of RightAligned: same-side
#: ``+X``/``+X`` (not opposing Beyond). LeftAligned is AIDL Aligned-
#: horizontal: same-side ``-X``/``-X`` (not opposing
#: Beyond). AtLeft is AIDL's Aligned-
#: horizontal alias of LeftAligned: same-side
#: ``-X``/``-X`` (not opposing Beyond). TopAligned is AIDL Aligned+ vertical:
#: same-side ``+Z``/``+Z`` (not opposing Beyond).
#: AtTop is AIDL's Aligned+
#: vertical alias of TopAligned: same-side
#: ``+Z``/``+Z`` (not opposing Beyond).
#: BottomAligned is AIDL Aligned- vertical:
#: same-side ``-Z``/``-Z`` (not opposing Beyond).
#: AtBottom is AIDL's Aligned-
#: vertical alias of BottomAligned: same-side
#: ``-Z``/``-Z`` (not opposing Beyond).
#: FrontAligned is AIDL Aligned+ depth:
#: same-side ``+Y``/``+Y`` (not opposing Beyond).
#: AtFront is AIDL's Aligned+
#: depth alias of FrontAligned: same-side
#: ``+Y``/``+Y`` (not opposing Beyond).
#: BackAligned is AIDL Aligned- depth:
#: same-side ``-Y``/``-Y`` (not opposing Beyond).
#: AtBack is AIDL's Aligned-
#: depth alias of BackAligned: same-side
#: ``-Y``/``-Y`` (not opposing Beyond).
_PLACEMENT_CONSUME = {
    'Above':   ('+Z', '-Z', 'right'),
    'Below':   ('+Z', '-Z', 'left'),
    'InFront': ('+Y', '-Y', 'right'),
    'Behind':  ('+Y', '-Y', 'left'),
    'LeftOf':  ('+X', '-X', 'left'),
    'RightOf': ('+X', '-X', 'right'),
    'ToTheRightOf': ('+X', '-X', 'right'),
    'FullyRightOf': ('+X', '-X', 'right'),
    'ToTheLeftOf': ('+X', '-X', 'left'),
    'FullyLeftOf': ('+X', '-X', 'left'),
    'FullyAbove': ('+Z', '-Z', 'right'),
    'FullyInFront': ('+Y', '-Y', 'right'),
    'FullyBelow': ('+Z', '-Z', 'left'),
    'FullyBehind': ('+Y', '-Y', 'left'),
    'RightAligned': ('+X', '+X', 'left'),
    'AtRight': ('+X', '+X', 'left'),
    'LeftAligned': ('-X', '-X', 'left'),
    'AtLeft': ('-X', '-X', 'left'),
    'TopAligned': ('+Z', '+Z', 'left'),
    'AtTop': ('+Z', '+Z', 'left'),
    'BottomAligned': ('-Z', '-Z', 'left'),
    'AtBottom': ('-Z', '-Z', 'left'),
    'FrontAligned': ('+Y', '+Y', 'left'),
    'AtFront': ('+Y', '+Y', 'left'),
    'BackAligned': ('-Y', '-Y', 'left'),
    'AtBack': ('-Y', '-Y', 'left'),
    'AbuttingRight': ('+X', '-X', 'right'),
    'OnRight': ('+X', '-X', 'right'),
    'AbuttingTop': ('+Z', '-Z', 'right'),
    'OnTop': ('+Z', '-Z', 'right'),
    'Atop': ('+Z', '-Z', 'right'),
    'AbuttingFront': ('+Y', '-Y', 'right'),
    'OnFront': ('+Y', '-Y', 'right'),
}

#: Closed Abutting+ family (G30 Path A). These are the first-class
#: names Kenforma already consumes or honestly refuses. The family
#: is frozen here — leftover-slot names and invented constructors
#: refuse with ``Abutting+ family is closed``. Jones et al.,
#: arXiv:2502.09819. Spec: docs/sc-g30-aidl.md on
#: cursor/g30-aidl-spec-03f5 (approved at 035735b1). Do not copy
#: that spec into this tree.
ABUTTING_PLUS_FAMILY = frozenset({
    'AbuttingRight',
    'OnRight',
    'AbuttingTop',
    'OnTop',
    'Atop',
    'AbuttingFront',
    'OnFront',
})

#: Stable refuse sentence. Every unknown leftover-slot / invented
#: name uses this exact text (Lead 2: same wording every time).
ABUTTING_PLUS_FAMILY_CLOSED = 'Abutting+ family is closed'


#: Placement constructors that are not Abutting+. Fallback consume
#: uses only this set, so a name dropped from ``ABUTTING_PLUS_FAMILY``
#: cannot sneak through ``_PLACEMENT_CONSUME.get``.
_NON_FAMILY_PLACEMENT = frozenset({
    'Above',
    'Below',
    'InFront',
    'Behind',
    'LeftOf',
    'RightOf',
    'ToTheRightOf',
    'FullyRightOf',
    'ToTheLeftOf',
    'FullyLeftOf',
    'FullyAbove',
    'FullyInFront',
    'FullyBelow',
    'FullyBehind',
    'RightAligned',
    'AtRight',
    'LeftAligned',
    'AtLeft',
    'TopAligned',
    'AtTop',
    'BottomAligned',
    'AtBottom',
    'FrontAligned',
    'AtFront',
    'BackAligned',
    'AtBack',
})


#: Assembly size constructors consumed as shared minus-face
#: coincident. An authored third-arg is the plus-face
#: ``mate_distance`` (never invented).
_SPAN_CONSUME = {
    'Taller': '-Z',
    'Wider':  '-X',
    'Shorter': '-Z',
    'Narrower': '-X',
    'Deeper': '-Y',
    'Shallower': '-Y',
}

#: Plus-face for an authored Taller / Wider / Shorter / Narrower /
#: Deeper / Shallower size-delta.
_SPAN_PLUS = {
    'Taller': '+Z',
    'Wider':  '+X',
    'Shorter': '+Z',
    'Narrower': '+X',
    'Deeper': '+Y',
    'Shallower': '+Y',
}

#: Size ctors that consume as the inverse of another (swapped operands).
_SPAN_INVERSE = frozenset({'Shorter', 'Narrower', 'Shallower'})

#: Nest ctors that consume as the inverse of Inside / one-axis
#: Inside (swapped operands).
_NEST_INVERSE = frozenset({
    'Contains', 'HorizontallyContains', 'VerticallyContains',
    'LongitudinallyContains',
})

#: AIDL unary fix-size ctors (``has_val=True``). Kenforma does
#: not author absolute Width / Height / Depth — consume refuses;
#: emit never invents them from AABB / extrude / mate spans.
_AIDL_FIX_SIZE_CTORS = frozenset({'Width', 'Height', 'Depth'})

#: Planar axes AIDL Centered uses (HorizontallyCentered +
#: VerticallyCentered mapped to X and Z). One mate per axis; the
#: residual re-reads both ± extents so a size gap is not invented.
_CENTERED_FACES = ('+X', '+Z')

#: One-axis Centered consume. Authored HorizontallyCentered is
#: the +X midplane only — Z stays free. Authored
#: HorizontallyAligned is AIDL's Aligned horizontal
#: midplane alias of HorizontallyCentered (same +X
#: midplane). Authored
#: CenteredHorizontally is AIDL's Centered horizontal
#: midplane alias of HorizontallyCentered (same +X
#: midplane). Authored
#: VerticallyCentered is the +Y midplane only — X and Z stay
#: free (not the planar Centered Z axis). Authored
#: VerticallyAligned is AIDL's Aligned vertical
#: midplane alias of VerticallyCentered (same +Y
#: midplane). Authored
#: CenteredVertically is AIDL's Centered vertical
#: midplane alias of VerticallyCentered (same +Y
#: midplane). Authored
#: AlignedHorizontally is AIDL's Aligned horizontal
#: midplane word-order alias of HorizontallyAligned
#: (same +X midplane as HorizontallyCentered). Authored
#: AlignedVertically is AIDL's Aligned vertical
#: midplane word-order alias of VerticallyAligned
#: (same +Y midplane as VerticallyCentered). Authored
#: AlignedLongitudinally is AIDL's Aligned longitudinal
#: midplane word-order alias of LongitudinallyAligned
#: (same +Z midplane as LongitudinallyCentered). Authored
#: CenteredLongitudinally is AIDL's Centered longitudinal
#: midplane alias of LongitudinallyCentered
#: (same +Z midplane as LongitudinallyCentered). Authored
#: CenteredWith is AIDL's Centered planar combo
#: alias of Centered (same +X / +Z midplanes as Centered).
#: Wave 235 leftover-slot after CenteredWith is empty —
#: STATUS/AIDL list no first-class leftover name in the
#: Centered / Aligned / Inside / Contains family.
#: TransverselyAligned / AlignedWith /
#: VerticalCenterAligned / HorizontalCenterAligned /
#: InsideWith / ContainsWith are not first-class (not in
#: deGravity/aidl compositional library). Do not invent.
#: Authored
#: LongitudinallyCentered is the +Z midplane only — X and Y
#: stay free (the leftover planar Centered axis). Authored
#: LongitudinallyAligned is AIDL's Aligned longitudinal
#: midplane alias of LongitudinallyCentered (same +Z
#: midplane). A third
#: argument is refused (AIDL midplane equality, no size).
#: Emit still writes Centered only when both planar axes
#: align. One-axis extents do not invent any of these
#: spellings.
_AXIS_CENTERED_CONSUME = {
    'HorizontallyCentered': ('+X',),
    'HorizontallyAligned': ('+X',),
    'CenteredHorizontally': ('+X',),
    'VerticallyCentered': ('+Y',),
    'VerticallyAligned': ('+Y',),
    'CenteredVertically': ('+Y',),
    'AlignedHorizontally': ('+X',),
    'AlignedVertically': ('+Y',),
    'AlignedLongitudinally': ('+Z',),
    'CenteredLongitudinally': ('+Z',),
    'LongitudinallyCentered': ('+Z',),
    'LongitudinallyAligned': ('+Z',),
}

#: One-axis Inside consume. Authored HorizontallyInside is
#: the ±X nest only — Z stays free. Authored
#: VerticallyInside is the ±Y nest only — X and Z stay
#: free (not the planar Inside Z axis). Two-arg is the flush
#: nest. An authored third length is one nest clearance on
#: both hinges of that axis (never invented). Emit still
#: writes Inside only when both planar axes nest. One-axis
#: extents do not invent HorizontallyInside /
#: VerticallyInside / LongitudinallyInside /
#: HorizontallyContains / VerticallyContains /
#: LongitudinallyContains.
#: Authored HorizontallyContains is inverse
#: HorizontallyInside (same ``±X``, swapped operands).
#: Authored VerticallyContains is inverse
#: VerticallyInside (same ``±Y``, swapped operands).
#: Authored LongitudinallyContains is inverse
#: LongitudinallyInside (same ``±Z``, swapped operands).
_AXIS_INSIDE_CONSUME = {
    'HorizontallyInside': ('+X', '-X'),
    'HorizontallyContains': ('+X', '-X'),
    'VerticallyInside': ('+Y', '-Y'),
    'VerticallyContains': ('+Y', '-Y'),
    'LongitudinallyInside': ('+Z', '-Z'),
    'LongitudinallyContains': ('+Z', '-Z'),
}

_INVENTED_CENTERED_FAMILY_CTORS = frozenset({
    'TransverselyAligned',
    'AlignedWith',
    'VerticalCenterAligned',
    'HorizontalCenterAligned',
    'InsideWith',
    'ContainsWith',
})


def _require_family_invariant(cond: bool, message: str) -> None:
    """Import-time partition. A raise, so ``python -O`` cannot strip it."""
    if not cond:
        raise RuntimeError(message)


_require_family_invariant(
    ABUTTING_PLUS_FAMILY.isdisjoint(_INVENTED_CENTERED_FAMILY_CTORS),
    'ABUTTING_PLUS_FAMILY overlaps invented Centered-family constructors',
)
_require_family_invariant(
    ABUTTING_PLUS_FAMILY <= frozenset(_PLACEMENT_CONSUME),
    'ABUTTING_PLUS_FAMILY is not a subset of _PLACEMENT_CONSUME',
)
_require_family_invariant(
    frozenset(_PLACEMENT_CONSUME) - ABUTTING_PLUS_FAMILY
    == _NON_FAMILY_PLACEMENT,
    '_NON_FAMILY_PLACEMENT must equal _PLACEMENT_CONSUME minus '
    'ABUTTING_PLUS_FAMILY',
)
_require_family_invariant(
    _NON_FAMILY_PLACEMENT.isdisjoint(ABUTTING_PLUS_FAMILY),
    '_NON_FAMILY_PLACEMENT overlaps ABUTTING_PLUS_FAMILY',
)


_UNIT_BY_NAME = {token: unit for unit, token in _UNIT_TOKENS}
_LENGTH_UNITS = frozenset({inch, mm, cm, meter, ft})
_ANGLE_UNITS = frozenset({degree, radian})


def _refuse_sketch_abutting_right(skipped: list[str]) -> None:
    """Sketch AbuttingRight has no residual — assembly Abutting+ horizontal."""
    skipped.append(
        'sketch AbuttingRight is not a residual '
        '(AbuttingRight is assembly Abutting+ horizontal '
        '+X/−X placement; no AABB invent)'
    )


def _refuse_sketch_on_right(skipped: list[str]) -> None:
    """Sketch OnRight has no residual — Abutting+ alias of AbuttingRight."""
    skipped.append(
        'sketch OnRight is not a residual '
        '(OnRight is assembly Abutting+ horizontal '
        'alias of AbuttingRight; no AABB invent)'
    )


def _refuse_sketch_abutting_top(skipped: list[str]) -> None:
    """Sketch AbuttingTop has no residual — assembly Abutting+ vertical."""
    skipped.append(
        'sketch AbuttingTop is not a residual '
        '(AbuttingTop is assembly Abutting+ vertical '
        '+Z/−Z placement; no AABB invent)'
    )


def _refuse_sketch_on_top(skipped: list[str]) -> None:
    """Sketch OnTop has no residual — Abutting+ alias of AbuttingTop."""
    skipped.append(
        'sketch OnTop is not a residual '
        '(OnTop is assembly Abutting+ vertical '
        'alias of AbuttingTop; no AABB invent)'
    )


def _refuse_sketch_atop(skipped: list[str]) -> None:
    """Sketch Atop has no residual — third Abutting+ alias of AbuttingTop."""
    skipped.append(
        'sketch Atop is not a residual '
        '(Atop is assembly Abutting+ vertical '
        'alias of AbuttingTop; no AABB invent)'
    )


def _refuse_sketch_abutting_front(skipped: list[str]) -> None:
    """Sketch AbuttingFront has no residual — assembly Abutting+ longitudinal."""
    skipped.append(
        'sketch AbuttingFront is not a residual '
        '(AbuttingFront is assembly Abutting+ longitudinal '
        '+Y/−Y placement; no AABB invent)'
    )


def _refuse_sketch_on_front(skipped: list[str]) -> None:
    """Sketch OnFront has no residual — Abutting+ alias of AbuttingFront."""
    skipped.append(
        'sketch OnFront is not a residual '
        '(OnFront is assembly Abutting+ longitudinal '
        'alias of AbuttingFront; no AABB invent)'
    )


#: Sketch refuse for each closed-family constructor. Keys equal
#: ``ABUTTING_PLUS_FAMILY`` — membership in that set is the
#: dispatch gate (``TestAidlAbuttingFamilyClosed``).
_SKETCH_ABUTTING_PLUS_REFUSE = {
    'AbuttingRight': _refuse_sketch_abutting_right,
    'OnRight': _refuse_sketch_on_right,
    'AbuttingTop': _refuse_sketch_abutting_top,
    'OnTop': _refuse_sketch_on_top,
    'Atop': _refuse_sketch_atop,
    'AbuttingFront': _refuse_sketch_abutting_front,
    'OnFront': _refuse_sketch_on_front,
}
_require_family_invariant(
    frozenset(_SKETCH_ABUTTING_PLUS_REFUSE) == ABUTTING_PLUS_FAMILY,
    '_SKETCH_ABUTTING_PLUS_REFUSE keys must equal ABUTTING_PLUS_FAMILY',
)


#: Sketch hinges that consume an optional authored length.
#: Above / LeftOf = min-gap. Taller / Inside = size-delta / clearance.
#: Centered stays two-arg (AIDL midplane equality; no size).
_SKETCH_MIN_GAP_CTORS = frozenset({'Above', 'LeftOf', 'Taller', 'Inside'})


def _sketch_kind_refuse(ctor: str, left, right) -> Optional[str]:
    """Honest consume only when geometry kinds match a residual.

    A point has no height / nest / midplane. A line bbox is not
    an Inside nest. A line–circle pair is not one Taller size
    or one Centered combo. Above / LeftOf are a two-point hinge
    — a line or circle bbox is not that hinge.     Parallel /
    Perpendicular / Orthogonal are two lines — a point or circle bbox is
    not that residual. Horizontal is one line — a point or
    circle bbox is not that residual. Vertical is one line —
    a point or circle bbox is not that residual. Symmetric
    is two points about a line — a line or circle bbox is
    not that residual. Tangent is circle–line or
    circle–circle — a point or two-line bbox is not that
    residual. Diameter is a unary circle (value is 2r)
    — a line or point bbox is not that residual
    (Diameter is not Length). Length is a unary line
    (value is the span) — a circle or point bbox is not
    that residual (Length is not Diameter).     Equal /
    EqualLength are two lines — a point or circle
    bbox is not that residual (EqualLength is not
    Length / Diameter / Tangent / Radius /
    Hole Diameter). EqualRadius is two circles
    or arcs — a line or point bbox is not that
    residual (EqualRadius is not EqualLength /
    Length / Diameter / Tangent / Radius /
    Hole Diameter).
    EqualAngle is two line-pairs — a two-line /
    point / circle bbox is not that residual
    (EqualAngle is not Angle / Equal /
    EqualLength / EqualRadius / Parallel).
    EqualPointLineDistance is two point–line
    pairs — a two-arg / two-line / point /
    circle bbox is not that residual
    (EqualPointLineDistance is not Distance /
    OnCurve / Equal / EqualLength / EqualAngle).
    LengthRatio is two lines plus a unitless
    ratio — a two-line-without-ratio / point /
    circle bbox is not that residual
    (LengthRatio is not Equal / EqualLength /
    Length).
    LengthDifference is two lines plus a
    nonzero length Quantity — a two-line-
    without-difference / point / circle /
    unitless / zero-difference bbox is not
    that residual (LengthDifference is not
    Equal / EqualLength / Length /
    LengthRatio / Orthogonal).
    Equation is ``Distance(A, B) == span`` —
    a bare / entity-equality / valueless /
    Length / Angle / Equal* / LengthRatio
    form is not that residual (Equation is
    not Length / Equal / LengthRatio /
    Coincident).
    HorizontallySymmetric is two points
    across the sketch v-axis (Kenforma
    Y-axis / ``x=0``) — a line or circle
    bbox is not that residual
    (HorizontallySymmetric is not
    Symmetric / Coincident / Horizontal /
    Vertical). A two-point pair does not
    invent an about-line.
    VerticallySymmetric is two points
    across the sketch h-axis (Kenforma
    X-axis / ``y=0``) — a line or circle
    bbox is not that residual
    (VerticallySymmetric is not
    Symmetric / Coincident / Horizontal /
    Vertical / HorizontallySymmetric). A
    two-point pair does not invent an
    about-line.
    Orthogonal is two lines
    (Perpendicular synonym; dot = 0)
    — a point or circle bbox is not that
    residual (Orthogonal is not
    Symmetric / Coincident / Horizontal /
    Vertical / Equal / HorizontallySymmetric /
    VerticallySymmetric). A two-line pair
    does not invent an about-line.
    Coincident is two points or a point and a curve
    — a line or circle bbox is not that residual
    (Coincident is not Equal / Length / Tangent).
    AtMidpoint is a point and a line (P = (A+B)/2)
    — a point pair or circle bbox is not that residual
    (AtMidpoint is not Coincident / Equal / Length).
    Angle is a unary line heading (from +X) or two
    lines plus a value — a point pair or circle bbox
    is not that residual (Angle is not AtMidpoint /
    Coincident / Length / Equal).
    Fixed is a unary point pin (px − x0, py − y0)
    — a line or circle bbox is not that residual
    (Fixed is not Angle / AtMidpoint / Length /
    Equal / Coincident).
    Distance is two points plus a span
    (dx² + dy² − target²) — a line or circle bbox
    is not that residual (Distance is not Fixed /
    Coincident / Length / Angle / Equal /
    AtMidpoint).
    Concentric is two circles (centre coincidence)
    — a point or line bbox is not that residual
    (Concentric is not Fixed / Length / Angle /
    Distance / Coincident / Equal / AtMidpoint).
    Radius is a unary circle / arc (value is r)
    — a line or point bbox is not that residual
    (Radius is not Diameter / Length / Fixed /
    Concentric / Coincident / Distance / Equal /
    Angle / Tangent).
    OnCurve / PointOn is a point and a line,
    circle, or reconstructed Arc (``sk.on_curve``)
    — a two-point / two-line / two-circle /
    line-circle bbox is not that residual
    (OnCurve is not Coincident / Distance /
    Equal / Angle / Concentric / Tangent /
    Fixed / Length / Diameter / Radius).
    Refuse those — do not invent AABB.
    """
    a = _unwrap(left)
    b = _unwrap(right)
    if ctor == 'Parallel':
        if _is_line_pair(a, b):
            return None
        if _is_line_circle_pair(a, b):
            return (
                'sketch Parallel mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                'sketch Parallel on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch Parallel on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Parallel mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Parallel mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Perpendicular':
        if _is_line_pair(a, b):
            return None
        if _is_line_circle_pair(a, b):
            return (
                'sketch Perpendicular mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                'sketch Perpendicular on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch Perpendicular on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Perpendicular mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Perpendicular mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor in {'Equal', 'EqualLength'}:
        if _is_line_pair(a, b):
            return None
        if _is_line_circle_pair(a, b):
            return (
                f'sketch {ctor} mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                f'sketch {ctor} on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                f'sketch {ctor} on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                f'sketch {ctor} mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchArc) or isinstance(b, SketchArc):
            return (
                f'sketch {ctor} mixed line/arc is not a residual '
                '(no AABB invent)'
            )
        return (
            f'sketch {ctor} mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'EqualRadius':
        if _is_circle_like_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch EqualRadius on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch EqualRadius mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch EqualRadius on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch EqualRadius mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchLine) or isinstance(b, SketchLine):
            return (
                'sketch EqualRadius mixed line/arc is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch EqualRadius mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'EqualAngle':
        if _is_line_pair(a, b):
            return (
                'sketch EqualAngle on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch EqualAngle mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch EqualAngle on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch EqualAngle on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch EqualAngle mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchLine) or isinstance(b, SketchLine):
            return (
                'sketch EqualAngle mixed line/arc is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch EqualAngle mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'EqualPointLineDistance':
        if _is_point_line_pair(a, b):
            return (
                'sketch EqualPointLineDistance mixed point/line is not a residual '
                '(no AABB invent)'
            )
        if _is_line_pair(a, b):
            return (
                'sketch EqualPointLineDistance on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch EqualPointLineDistance mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch EqualPointLineDistance on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch EqualPointLineDistance on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch EqualPointLineDistance mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchLine) or isinstance(b, SketchLine):
            return (
                'sketch EqualPointLineDistance mixed line/arc is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch EqualPointLineDistance mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'LengthRatio':
        if _is_line_pair(a, b):
            return (
                'sketch LengthRatio on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch LengthRatio mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch LengthRatio on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch LengthRatio on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch LengthRatio mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchLine) or isinstance(b, SketchLine):
            return (
                'sketch LengthRatio mixed line/arc is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch LengthRatio mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'LengthDifference':
        if _is_line_pair(a, b):
            return (
                'sketch LengthDifference on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch LengthDifference mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch LengthDifference on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch LengthDifference on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch LengthDifference mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchLine) or isinstance(b, SketchLine):
            return (
                'sketch LengthDifference mixed line/arc is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch LengthDifference mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'HorizontallySymmetric':
        if _is_point_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch HorizontallySymmetric on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch HorizontallySymmetric mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch HorizontallySymmetric on circles is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch HorizontallySymmetric mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch HorizontallySymmetric mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'VerticallySymmetric':
        if _is_point_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch VerticallySymmetric on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch VerticallySymmetric mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch VerticallySymmetric on circles is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch VerticallySymmetric mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch VerticallySymmetric mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Orthogonal':
        if _is_line_pair(a, b):
            return None
        if _is_line_circle_pair(a, b):
            return (
                'sketch Orthogonal mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b) or _is_circle_like_pair(a, b):
            return (
                'sketch Orthogonal on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch Orthogonal on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Orthogonal mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Orthogonal mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Coincident':
        if _is_point_pair(a, b) or _is_point_curve_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch Coincident on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                'sketch Coincident on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch Coincident mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Coincident mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Angle':
        if _is_line_pair(a, b):
            return None
        if _is_point_pair(a, b):
            return (
                'sketch Angle on points is not a residual '
                '(no AABB invent)'
            )
        if _is_point_line_pair(a, b):
            return (
                'sketch Angle mixed point/line is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                'sketch Angle on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch Angle mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if (
            (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
            or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
        ):
            return (
                'sketch Angle mixed point/circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Angle mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Angle mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'AtMidpoint':
        if _is_point_line_pair(a, b):
            return None
        if _is_point_pair(a, b):
            return (
                'sketch AtMidpoint on points is not a residual '
                '(no AABB invent)'
            )
        if _is_line_pair(a, b):
            return (
                'sketch AtMidpoint on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                'sketch AtMidpoint on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch AtMidpoint mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if (
            (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
            or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
        ):
            return (
                'sketch AtMidpoint mixed point/circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch AtMidpoint mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch AtMidpoint mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Distance':
        if _is_point_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch Distance on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                'sketch Distance on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_point_line_pair(a, b):
            return (
                'sketch Distance mixed point/line is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch Distance mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if (
            (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
            or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
        ):
            return (
                'sketch Distance mixed point/circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Distance mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Distance mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Concentric':
        if _is_circle_pair(a, b):
            return None
        if _is_point_pair(a, b):
            return (
                'sketch Concentric on points is not a residual '
                '(no AABB invent)'
            )
        if _is_line_pair(a, b):
            return (
                'sketch Concentric on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_point_line_pair(a, b):
            return (
                'sketch Concentric mixed point/line is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                'sketch Concentric mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        if (
            (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
            or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
        ):
            return (
                'sketch Concentric mixed point/circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Concentric mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Concentric mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor in ('OnCurve', 'PointOn'):
        if _is_point_curve_pair(a, b):
            return None
        if _is_point_pair(a, b):
            return (
                f'sketch {ctor} on points is not a residual '
                '(no AABB invent)'
            )
        if _is_line_pair(a, b):
            return (
                f'sketch {ctor} on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                f'sketch {ctor} on circles is not a residual '
                '(no AABB invent)'
            )
        if _is_line_circle_pair(a, b):
            return (
                f'sketch {ctor} mixed line/circle is not a residual '
                '(no AABB invent)'
            )
        return (
            f'sketch {ctor} mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor == 'Tangent':
        if _is_line_circle_pair(a, b) or _is_circle_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch Tangent on lines is not a residual '
                '(no AABB invent)'
            )
        if _is_point_pair(a, b):
            return (
                'sketch Tangent on points is not a residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Tangent mixed point/line-circle is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Tangent mixed is not a residual '
            '(no AABB invent)'
        )
    if ctor in ('Above', 'LeftOf'):
        if _is_point_pair(a, b):
            return None
        if _is_line_circle_pair(a, b):
            return (
                f'sketch {ctor} mixed line/circle is not a hinge residual '
                f'(no AABB invent)'
            )
        if _is_line_pair(a, b):
            return (
                f'sketch {ctor} on lines is not a hinge residual '
                f'(no AABB invent)'
            )
        if _is_circle_pair(a, b):
            return (
                f'sketch {ctor} on circles is not a hinge residual '
                f'(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                f'sketch {ctor} mixed point/line-circle is not a hinge '
                f'(no AABB invent)'
            )
        return (
            f'sketch {ctor} mixed is not a hinge residual '
            f'(no AABB invent)'
        )
    if ctor == 'Taller':
        if _is_line_pair(a, b) or _is_circle_pair(a, b):
            return None
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Taller on a point has no height '
                '(no AABB invent)'
            )
        return (
            'sketch Taller mixed line/circle is not a size residual '
            '(no AABB invent)'
        )
    if ctor == 'Inside':
        if _is_circle_pair(a, b):
            return None
        if _is_line_pair(a, b):
            return (
                'sketch Inside on lines is not a nest residual '
                '(no AABB invent)'
            )
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Inside on a point has no nest '
                '(no AABB invent)'
            )
        return (
            'sketch Inside mixed line/circle is not a nest residual '
            '(no AABB invent)'
        )
    if ctor == 'Centered':
        if _is_circle_pair(a, b) or _is_line_pair(a, b):
            return None
        if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
            return (
                'sketch Centered on a point has no midplane '
                '(no AABB invent)'
            )
        return (
            'sketch Centered mixed line/circle is not a midplane combo '
            '(no AABB invent)'
        )
    return None


# Wave 6A extracted helper modules (_aidl_core_*)
from kenforma.solver._aidl_core_1 import (  # noqa: E402, F401
    emit_aidl as _emit_aidl_impl,
    _is_assembly,
    _is_part,
    _is_drawing,
)
from kenforma.solver._aidl_core_2 import (  # noqa: E402, F401
    _emit_sketch,
    _emit_flat,
    _emit_structures,
    _append_entities,
    _referenced_names,
    _operand_entities,
    _operand_names,
    _names_for_grouping,
    _names_for_group,
    _attach_interior_lines,
    _attach_interior_circles,
    _is_grouping,
    _structure_groups,
    _fixed_point_names,
    _emit_point,
    _emit_line,
    _emit_circle,
    _is_emittable,
    _emit_constraint,
    _emit_distance,
    _emit_midpoint,
    _emit_symmetric,
    _emit_tangent,
)
from kenforma.solver._aidl_core_3 import (  # noqa: E402, F401
    _is_emittable_tangent_pair,
    _emit_on_curve,
    _emit_concentric,
    _emit_fixed_point,
    _emit_radius,
    _length_value,
    _emit_length,
    _angle_value,
    _angle_second_line,
    _emit_angle,
    _unwrap,
    _ref,
    _is_ident,
    _quote,
    _unit_token,
    _format_mag,
    _format_si_length,
    _format_quantity,
    _format_angle_quantity,
    _emit_compositional,
    _authored_sketch_gap,
    _is_compositional_entity,
    _compositional_ref,
    _emit_parent_compositional,
    _emit_part,
    _part_lines,
    _emit_assembly,
)
from kenforma.solver._aidl_core_4 import (  # noqa: E402, F401
    _assembly_lines,
    _instance_payload,
    _drop_root,
    _indent_child,
    _instance_ident,
    _assembly_child_idents,
    _append_assembly_members,
    _mate_kind_name,
    _canonical_face,
    _mate_face_pair,
    _mate_offset_si,
    _authored_placement_gap,
    _placement_constraint,
    _placement_from_opposing,
    _normalized_delta,
    _authored_span_length,
    _size_constraint,
    _size_from_extents,
    _inside_from_extents,
    _centered_from_extents,
)
from kenforma.solver._aidl_core_5 import (  # noqa: E402, F401
    _emit_mate_compositional,
    _inward_nest_gaps,
    _authored_nest_clearance,
)
from kenforma.solver._aidl_core_6 import (  # noqa: E402, F401
    _inside_from_hinges,
    _planar_from_extents,
    _drawing_name,
    _emit_drawing,
    _drawing_lines,
    _drawing_members,
    _append_drawing_members,
    _append_sketch_body,
    _part_sketches,
    _hole_bore_features,
    _hole_cbore_csk_features,
    _hole_child_sketch_names,
    _hole_role_diameter_si,
    _append_hole_child_sketches,
)
from kenforma.solver._aidl_core_7 import (  # noqa: E402, F401
    _emit_hole_diameter,
    parse_aidl as _parse_aidl_impl,
    _empty_node,
    _fill_block,
    _absorb_expr,
    _absorb_assign,
    _absorb_with,
    _entity_shape,
    _constraint_shape,
    _const_str,
    _abutting_plus_placement_spec,
    _placement_consume_spec,
    _unknown_constructor_skip,
)
from kenforma.solver._aidl_core_8 import (  # noqa: E402, F401
    sketch_from_aidl,
    _sketch_from_shape,
)
from kenforma.solver._aidl_core_9 import (  # noqa: E402, F401
    assembly_from_aidl,
)
from kenforma.solver._aidl_core_10 import (  # noqa: E402, F401
    solve_aidl,
    _assembly_from_shape,
    _assembly_operand_pair,
)
from kenforma.solver._aidl_core_11 import (  # noqa: E402, F401
    _apply_assembly_size,
    _refuse_aidl_fix_size,
    _refuse_assembly_parallel,
    _refuse_assembly_perpendicular,
    _refuse_assembly_horizontal,
    _refuse_assembly_vertical,
    _refuse_assembly_symmetric,
    _refuse_assembly_tangent,
    _refuse_assembly_diameter,
    _refuse_assembly_length,
    _refuse_assembly_equal,
    _refuse_assembly_equal_length,
    _refuse_assembly_equal_radius,
    _refuse_assembly_equal_angle,
    _refuse_assembly_equal_point_line_distance,
    _refuse_assembly_length_ratio,
    _refuse_assembly_length_difference,
    _refuse_assembly_equation,
    _refuse_assembly_horizontally_symmetric,
    _refuse_assembly_vertically_symmetric,
    _refuse_assembly_orthogonal,
    _refuse_assembly_coincident,
    _refuse_assembly_at_midpoint,
    _refuse_assembly_angle,
    _refuse_assembly_fixed,
    _refuse_assembly_distance,
)
from kenforma.solver._aidl_core_12 import (  # noqa: E402, F401
    _refuse_assembly_concentric,
    _refuse_assembly_radius,
    _refuse_assembly_on_curve,
    _refuse_assembly_point_on,
    _refuse_higher,
    _refuse_lower,
    _refuse_further_forward,
    _refuse_further_backward,
    _refuse_forward_of,
    _refuse_backward_of,
    _refuse_sketch_infront,
    _refuse_sketch_behind,
    _refuse_sketch_below,
    _refuse_sketch_rightof,
    _refuse_sketch_to_the_right_of,
    _refuse_sketch_fully_right_of,
    _refuse_sketch_to_the_left_of,
    _refuse_sketch_fully_left_of,
    _refuse_sketch_fully_above,
    _refuse_sketch_fully_in_front,
    _refuse_sketch_fully_below,
    _refuse_sketch_fully_behind,
    _refuse_sketch_right_aligned,
    _refuse_sketch_at_right,
    _refuse_sketch_left_aligned,
    _refuse_sketch_at_left,
    _refuse_sketch_top_aligned,
    _refuse_sketch_at_top,
    _refuse_sketch_bottom_aligned,
    _refuse_sketch_at_bottom,
    _refuse_sketch_front_aligned,
    _refuse_sketch_at_front,
    _refuse_sketch_back_aligned,
    _refuse_sketch_at_back,
    _refuse_sketch_shorter,
    _refuse_sketch_wider,
    _refuse_sketch_narrower,
    _refuse_sketch_deeper,
    _refuse_sketch_shallower,
    _refuse_sketch_contains,
    _refuse_sketch_horizontally_centered,
)
from kenforma.solver._aidl_core_13 import (  # noqa: E402, F401
    _refuse_sketch_horizontally_aligned,
    _refuse_sketch_centered_horizontally,
    _refuse_sketch_vertically_centered,
    _refuse_sketch_vertically_aligned,
    _refuse_sketch_centered_vertically,
    _refuse_sketch_aligned_horizontally,
    _refuse_sketch_aligned_vertically,
    _refuse_sketch_aligned_longitudinally,
    _refuse_sketch_centered_longitudinally,
    _refuse_sketch_centered_with,
    _refuse_sketch_longitudinally_centered,
    _refuse_sketch_longitudinally_aligned,
    _refuse_sketch_horizontally_inside,
    _refuse_sketch_vertically_inside,
    _refuse_sketch_longitudinally_inside,
    _refuse_sketch_horizontally_contains,
    _refuse_sketch_vertically_contains,
    _refuse_sketch_longitudinally_contains,
    _refuse_fix_size_constraints,
)
from kenforma.solver._aidl_core_14 import (  # noqa: E402, F401
    _apply_assembly_constraint,
)
from kenforma.solver._aidl_core_15 import (  # noqa: E402, F401
    _placement_gap_quantity,
    _optional_ctor_length,
    _solve_reconstructed_assembly,
    _solve_solid_shape,
    _solve_drawing_shape,
    _drawing_root_hole_has_residual,
    _drawing_assembly_source,
    _combine_drawing_results,
    _merge_named_maps,
    _flatten_solid,
    _infer_units,
    _quantity_texts,
    _walk_values,
    _add_entities,
)
from kenforma.solver._aidl_core_16 import (  # noqa: E402, F401
    _add_point,
    _line_names,
    _circle_args,
    _try_add_arc,
    _arc_arity_refuse,
    _arc_kind_refuse,
)
from kenforma.solver._aidl_core_17 import (  # noqa: E402, F401
    _apply_constraint,
    _apply_sketch_compositional,
    _apply_sketch_parallel,
)
from kenforma.solver._aidl_core_18 import (  # noqa: E402, F401
    _apply_sketch_perpendicular,
    _apply_sketch_horizontal,
    _is_line_pair,
    _is_circle_pair,
    _is_circle_like_pair,
    _is_point_pair,
    _is_line_circle_pair,
    _is_point_curve_pair,
    _is_point_line_pair,
)
# Extracted sketch constraint lowering & refusal helpers (Wave 2 monolith burn-down)
from kenforma.solver._aidl_sketch_lower_1 import (  # noqa: E402,F401
    _sketch_horizontal_kind_refuse,
    _sketch_horizontal_extra_refuse,
    _apply_sketch_vertical,
    _sketch_vertical_kind_refuse,
    _sketch_vertical_extra_refuse,
    _apply_sketch_symmetric,
    _sketch_symmetric_kind_refuse,
    _sketch_symmetric_unary_refuse,
    _sketch_symmetric_two_arg_refuse,
    _apply_sketch_tangent,
    _sketch_tangent_unary_refuse,
)
from kenforma.solver._aidl_sketch_lower_2 import (  # noqa: E402,F401
    _apply_sketch_diameter,
    _sketch_diameter_kind_refuse,
    _sketch_diameter_unary_refuse,
    _sketch_diameter_two_arg_refuse,
    _apply_sketch_length,
    _sketch_length_kind_refuse,
    _sketch_length_unary_refuse,
    _sketch_length_two_arg_refuse,
    _apply_sketch_equal,
    _sketch_equal_unary_refuse,
)
from kenforma.solver._aidl_sketch_lower_3 import (  # noqa: E402,F401
    _apply_sketch_equal_angle,
    _sketch_equal_angle_unary_refuse,
    _sketch_equal_angle_four_refuse,
    _apply_sketch_equal_point_line_distance,
    _is_equal_point_line_distance_operands,
    _sketch_equal_point_line_distance_unary_refuse,
    _sketch_equal_point_line_distance_four_refuse,
)
from kenforma.solver._aidl_sketch_lower_4 import (  # noqa: E402,F401
    _apply_sketch_length_ratio,
    _apply_sketch_length_difference,
    _sketch_length_difference_unary_refuse,
    _sketch_length_ratio_unary_refuse,
)
from kenforma.solver._aidl_sketch_lower_5 import (  # noqa: E402,F401
    _apply_sketch_angle,
    _sketch_angle_theta,
    _sketch_angle_kind_refuse,
    _sketch_angle_unary_refuse,
    _apply_sketch_fixed,
    _sketch_fixed_kind_refuse,
    _sketch_fixed_extra_refuse,
    _apply_sketch_distance,
)
from kenforma.solver._aidl_sketch_lower_6 import (  # noqa: E402,F401
    _apply_sketch_concentric,
    _sketch_concentric_unary_refuse,
    _apply_sketch_radius,
    _is_radius_entity,
    _sketch_radius_kind_refuse,
    _sketch_radius_unary_refuse,
    _sketch_radius_two_arg_refuse,
    _apply_sketch_on_curve,
    _sketch_on_curve_unary_refuse,
    _sketch_distance_unary_refuse,
)
from kenforma.solver._aidl_sketch_lower_7 import (  # noqa: E402,F401
    _apply_sketch_coincident,
    _sketch_coincident_unary_refuse,
    _apply_sketch_at_midpoint,
    _sketch_at_midpoint_unary_refuse,
    _apply_equation,
    _apply_equation_distance,
    _equation_leftover_refuse,
    _equation_entity_eq_refuse,
)
from kenforma.solver._aidl_sketch_lower_8 import (  # noqa: E402,F401
    _apply_sketch_horizontally_symmetric,
    _sketch_horizontally_symmetric_unary_refuse,
    _apply_sketch_vertically_symmetric,
    _sketch_vertically_symmetric_unary_refuse,
    _apply_sketch_orthogonal,
    _sketch_orthogonal_unary_refuse,
    _as_name,
    _eval_aidl_expr,
    _eval_node,
)
from kenforma.solver._aidl_ir_bridge import (  # noqa: E402,F401
    AidlGraph,
    NormalizedAidlResult,
    aidl_ir_from_json,
    normalize_sketch_aidl_ir,
    sketch_to_aidl_ir,
    sketch_to_aidl_json,
)

def emit_aidl(*args, **kwargs):
    return _emit_aidl_impl(*args, **kwargs)


def parse_aidl(*args, **kwargs):
    return _parse_aidl_impl(*args, **kwargs)
