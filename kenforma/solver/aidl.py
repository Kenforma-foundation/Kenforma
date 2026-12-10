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
    if _is_drawing(obj):
        return _emit_drawing(obj)
    if _is_assembly(obj):
        return _emit_assembly(obj)
    if _is_part(obj):
        return _emit_part(obj)
    return _emit_sketch(obj)


def _is_assembly(obj) -> bool:
    return type(obj).__name__ == 'Assembly' and hasattr(obj, 'instances')


def _is_part(obj) -> bool:
    return type(obj).__name__ == 'Part' and hasattr(obj, 'features')


def _is_drawing(obj) -> bool:
    """Kenforma ``Drawing`` (sheet + part_refs) or a duck-typed twin."""
    return type(obj).__name__ == 'Drawing' and (
        hasattr(obj, 'part_refs') or hasattr(obj, 'views')
    )


def _emit_sketch(sketch) -> str:
    units = sketch._units
    referenced = _referenced_names(sketch)
    fixed = _fixed_point_names(sketch)
    groups = _structure_groups(sketch)
    if len(groups) >= 2:
        return _emit_structures(sketch, units, referenced, groups, fixed)
    return _emit_flat(sketch, units, referenced, fixed)


def _emit_flat(sketch, units, referenced, fixed) -> str:
    lines = [f'Solid({_quote(sketch.name)})']
    _append_entities(lines, sketch, units, referenced, names=None,
                     fixed=fixed)
    for expr in sketch.constraints:
        emitted = _emit_constraint(expr, units)
        if emitted is not None:
            lines.append(emitted)
    return '\n'.join(lines) + '\n'


def _emit_structures(sketch, units, referenced, groups, fixed) -> str:
    grouped_names = [_names_for_group(group) for group in groups]
    _attach_interior_lines(sketch, grouped_names)
    _attach_interior_circles(sketch, grouped_names)
    claimed = set().union(*grouped_names) if grouped_names else set()

    lines = [f'Solid({_quote(sketch.name)})']
    _append_entities(lines, sketch, units, referenced, names=claimed,
                     invert=True, fixed=fixed)
    for i, group in enumerate(groups):
        ident = f'g{i}'
        lines.append(f'{ident} = Structure({_quote(ident)})')
        lines.append(f'with {ident}:')
        body: list[str] = []
        _append_entities(body, sketch, units, referenced,
                         names=grouped_names[i], fixed=fixed)
        for expr in group:
            emitted = _emit_constraint(expr, units)
            if emitted is not None:
                body.append(emitted)
        lines.extend(f'    {row}' for row in body)
    lines.extend(_emit_parent_compositional(sketch, grouped_names))
    return '\n'.join(lines) + '\n'


def _append_entities(lines, sketch, units, referenced, names, invert=False,
                     fixed=None):
    fixed = fixed or set()
    for entity in sketch.entities:
        if isinstance(entity, SketchPoint):
            if entity.name == 'origin' and 'origin' not in referenced:
                continue
            if names is not None and invert == (entity.name in names):
                continue
            lines.append(_emit_point(entity, units, entity.name in fixed))
        elif isinstance(entity, SketchLine):
            if names is not None and invert == (entity.name in names):
                continue
            lines.append(_emit_line(entity))
        elif isinstance(entity, SketchCircle):
            if names is not None and invert == (entity.name in names):
                continue
            lines.append(_emit_circle(entity, units))


def _referenced_names(sketch) -> set[str]:
    """Names a declaration or constraint operand will mention."""
    names: set[str] = set()
    for entity in sketch.entities:
        if isinstance(entity, SketchLine):
            names.add(_unwrap(entity.start).name)
            names.add(_unwrap(entity.end).name)
        elif isinstance(entity, SketchCircle):
            names.add(_unwrap(entity.center).name)
    for expr in sketch.constraints:
        if not _is_emittable(expr):
            continue
        names |= _names_for_grouping(expr)
    return names


def _operand_entities(expr):
    for side in (expr.lhs, expr.rhs):
        if side is not None:
            yield _unwrap(side)
    about = (expr.params or {}).get('about')
    if about is not None:
        yield _unwrap(about)


def _operand_names(expr) -> set[str]:
    names: set[str] = set()
    for entity in _operand_entities(expr):
        name = getattr(entity, 'name', None)
        if name:
            names.add(name)
    return names


def _names_for_grouping(expr) -> set[str]:
    """Operand names plus endpoints / centres of line or circle operands."""
    names = _operand_names(expr)
    for entity in _operand_entities(expr):
        if isinstance(entity, SketchLine):
            start = getattr(_unwrap(entity.start), 'name', None)
            end = getattr(_unwrap(entity.end), 'name', None)
            if start:
                names.add(start)
            if end:
                names.add(end)
        elif isinstance(entity, SketchCircle):
            center = getattr(_unwrap(entity.center), 'name', None)
            if center:
                names.add(center)
    return names


def _names_for_group(group) -> set[str]:
    names: set[str] = set()
    for expr in group:
        names |= _names_for_grouping(expr)
    return names


def _attach_interior_lines(sketch, grouped_names: list[set[str]]) -> None:
    """A line whose both ends sit in one group belongs to that group."""
    for names in grouped_names:
        for entity in sketch.entities:
            if not isinstance(entity, SketchLine):
                continue
            start = getattr(_unwrap(entity.start), 'name', None)
            end = getattr(_unwrap(entity.end), 'name', None)
            if start in names and end in names:
                names.add(entity.name)


def _attach_interior_circles(sketch, grouped_names: list[set[str]]) -> None:
    """A circle whose centre sits in one group belongs to that group."""
    for names in grouped_names:
        for entity in sketch.entities:
            if not isinstance(entity, SketchCircle):
                continue
            center = getattr(_unwrap(entity.center), 'name', None)
            if center in names:
                names.add(entity.name)


def _is_grouping(expr) -> bool:
    """True when this constraint joins a SolveSpace-style group.

    Compositional kinds sit on the parent Solid and name child
    Structures — they must not union the groups they relate.
    """
    return _is_emittable(expr) and expr.kind not in _COMPOSITIONAL


def _structure_groups(sketch) -> list[list]:
    """Connected components of grouping constraints (SolveSpace groups)."""
    emittable = [expr for expr in sketch.constraints if _is_grouping(expr)]
    if not emittable:
        return []

    parent: dict[str, str] = {}

    def find(x: str) -> str:
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i, expr in enumerate(emittable):
        node = f'#c{i}'
        find(node)
        names = _names_for_grouping(expr)
        if not names:
            continue
        first = next(iter(names))
        union(node, first)
        for name in names:
            union(first, name)

    groups: dict[str, list] = {}
    order: list[str] = []
    for i, expr in enumerate(emittable):
        key = find(f'#c{i}')
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append(expr)
    return [groups[k] for k in order]


def _fixed_point_names(sketch) -> set[str]:
    """Names of points pinned by ``sk.fixed_point`` (Geometry ``fixed=``)."""
    names: set[str] = set()
    for expr in sketch.constraints:
        if expr.kind != 'fixed_point' or expr.lhs is None:
            continue
        entity = _unwrap(expr.lhs)
        name = getattr(entity, 'name', None)
        if name and isinstance(entity, SketchPoint):
            names.add(name)
    return names


def _emit_point(point: SketchPoint, units, fixed: bool = False) -> str:
    x = _format_si_length(point.x, units)
    y = _format_si_length(point.y, units)
    suffix = ', fixed=True' if fixed else ''
    if _is_ident(point.name):
        return f'{point.name} = Point(({x}, {y}){suffix})'
    return f'Point({_quote(point.name)}, {x}, {y}{suffix})'


def _emit_line(line: SketchLine) -> str:
    start = _ref(line.start)
    end   = _ref(line.end)
    if _is_ident(line.name):
        return f'{line.name} = Line({start}, {end})'
    return f'Line({_quote(line.name)}, {start}, {end})'


def _emit_circle(circle: SketchCircle, units) -> str:
    center = _ref(circle.center)
    radius = _format_si_length(circle.radius, units)
    if _is_ident(circle.name):
        return f'{circle.name} = Circle({center}, {radius})'
    return f'Circle({_quote(circle.name)}, {center}, {radius})'


def _is_emittable(expr) -> bool:
    """True when this slice will write an ``AddConstraint`` line."""
    if getattr(expr, 'is_reference', False):
        return False
    kind = expr.kind
    if kind not in EMITTABLE_KINDS:
        return False
    if kind == 'distance':
        return (
            expr.lhs is not None
            and expr.rhs is not None
            and expr.value is not None
        )
    if kind == 'midpoint':
        return _emit_midpoint(expr) is not None
    if kind == 'symmetric':
        return _emit_symmetric(expr) is not None
    if kind == 'tangent':
        return _emit_tangent(expr) is not None
    if kind == 'on_curve':
        return _emit_on_curve(expr) is not None
    if kind == 'concentric':
        return _emit_concentric(expr) is not None
    if kind == 'fixed_point':
        return _emit_fixed_point(expr) is not None
    if kind == 'radius':
        return _emit_radius(expr, None) is not None
    if kind == 'length':
        return _emit_length(expr, None) is not None
    if kind == 'angle':
        return _emit_angle(expr, None) is not None
    if kind in _COMPOSITIONAL:
        return _emit_compositional(expr, None, None) is not None
    if kind in _UNARY:
        return expr.lhs is not None
    return expr.lhs is not None and expr.rhs is not None


def _emit_constraint(expr, units) -> Optional[str]:
    kind = expr.kind
    if not _is_emittable(expr):
        return None
    if kind == 'distance':
        return _emit_distance(expr, units)
    if kind == 'midpoint':
        return _emit_midpoint(expr)
    if kind == 'symmetric':
        return _emit_symmetric(expr)
    if kind == 'tangent':
        return _emit_tangent(expr)
    if kind == 'on_curve':
        return _emit_on_curve(expr)
    if kind == 'concentric':
        return _emit_concentric(expr)
    if kind == 'fixed_point':
        return None
    if kind == 'radius':
        return _emit_radius(expr, units)
    if kind == 'length':
        return _emit_length(expr, units)
    if kind == 'angle':
        return _emit_angle(expr, units)
    if kind in _COMPOSITIONAL:
        return _emit_compositional(expr, None, units)
    if kind in _UNARY:
        if expr.lhs is None:
            return None
        return f'AddConstraint({_CTOR[kind]}({_ref(expr.lhs)}))'
    if expr.lhs is None or expr.rhs is None:
        return None
    ctor = _CTOR[kind]
    return f'AddConstraint({ctor}({_ref(expr.lhs)}, {_ref(expr.rhs)}))'


def _emit_distance(expr, units) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None or expr.value is None:
        return None
    span = _format_quantity(expr.value, units)
    return (
        f'AddConstraint(Equation(Distance({_ref(expr.lhs)}, '
        f'{_ref(expr.rhs)}) == {span}))'
    )


def _emit_midpoint(expr) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None:
        return None
    point = _unwrap(expr.lhs)
    line = _unwrap(expr.rhs)
    if not (isinstance(point, SketchPoint) and isinstance(line, SketchLine)):
        return None
    return f'AddConstraint(AtMidpoint({_ref(point)}, {_ref(line)}))'


def _emit_symmetric(expr) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None:
        return None
    a = _unwrap(expr.lhs)
    b = _unwrap(expr.rhs)
    about = _unwrap((expr.params or {}).get('about'))
    if not (isinstance(a, SketchPoint) and
            isinstance(b, SketchPoint) and
            isinstance(about, SketchLine)):
        return None
    return (
        f'AddConstraint(Symmetric({_ref(a)}, {_ref(b)}, {_ref(about)}))'
    )


def _emit_tangent(expr) -> Optional[str]:
    if expr.lhs is None or expr.rhs is None:
        return None
    a = _unwrap(expr.lhs)
    b = _unwrap(expr.rhs)
    if _is_emittable_tangent_pair(a, b):
        return f'AddConstraint(Tangent({_ref(a)}, {_ref(b)}))'
    return None


def _is_emittable_tangent_pair(a, b) -> bool:
    """Circle–line or circle–circle. Arcs / equation curves stay skipped."""
    circle_line = (
        isinstance(a, SketchCircle) and isinstance(b, SketchLine)
    ) or (
        isinstance(a, SketchLine) and isinstance(b, SketchCircle)
    )
    circle_circle = (
        isinstance(a, SketchCircle) and isinstance(b, SketchCircle)
    )
    return circle_line or circle_circle


def _emit_on_curve(expr) -> Optional[str]:
    """AIDL spells point-on-curve as Coincident(point, curve).

    Do not invent ``AddConstraint(OnCurve)`` / ``PointOn`` —
    Coincident is the established emit shape. Authored
    OnCurve / PointOn consume lives on the solve path.
    """
    if expr.lhs is None or expr.rhs is None:
        return None
    point = _unwrap(expr.lhs)
    curve = _unwrap(expr.rhs)
    if not isinstance(point, SketchPoint):
        return None
    if not isinstance(curve, (SketchLine, SketchCircle)):
        return None
    # Kenforma SketchArc emit stays skipped — start / end
    # are not named points, and minting them would invent
    # geometry. Do not invent AddConstraint(OnCurve).
    return f'AddConstraint(Coincident({_ref(point)}, {_ref(curve)}))'


def _emit_concentric(expr) -> Optional[str]:
    """Two-circle concentric is coincident centres (AIDL has no ctor)."""
    if expr.lhs is None or expr.rhs is None:
        return None
    a = _unwrap(expr.lhs)
    b = _unwrap(expr.rhs)
    if not (isinstance(a, SketchCircle) and isinstance(b, SketchCircle)):
        return None
    return (
        f'AddConstraint(Coincident({_ref(a.center)}, {_ref(b.center)}))'
    )


def _emit_fixed_point(expr) -> Optional[str]:
    """True-shaped when Geometry ``fixed=True`` can be written.

    The AddConstraint line is omitted — AIDL pins the point on the
    Geometry constructor (Jones et al.; deGravity/aidl ``fixed=``).
    Returning a sentinel string lets ``_is_emittable`` share this check
    without emitting ``Fixed``.
    """
    if expr.lhs is None:
        return None
    point = _unwrap(expr.lhs)
    if not isinstance(point, SketchPoint):
        return None
    if not getattr(point, 'name', None):
        return None
    return 'fixed'


def _emit_radius(expr, units) -> Optional[str]:
    """Circle radius → AIDL ``Diameter`` (unary; value is 2r). Arcs skip.

    AIDL has no Radius ctor — do not invent
    ``AddConstraint(Radius)``. Authored Radius consume
    lives on the solve path.
    """
    if expr.lhs is None:
        return None
    value = expr.value if expr.value is not None else expr.rhs
    if value is None:
        return None
    entity = _unwrap(expr.lhs)
    if not isinstance(entity, SketchCircle):
        return None
    if units is None:
        return 'diameter'
    if hasattr(value, 'to'):
        si = float(value.to(meter).magnitude)
    else:
        si = float(units.wrap_float(float(value)).to(meter).magnitude)
    span = _format_si_length(2.0 * si, units)
    return f'AddConstraint(Diameter({_ref(entity)}, {span}))'


def _length_value(expr):
    """Dimensional target of ``sk.length(L) == value``.

    ``ConstraintExpr.__eq__`` lands the span in both ``rhs`` and
    ``value`` (rhs was unused). A line that slipped into ``rhs``
    is not a length.
    """
    value = expr.value if expr.value is not None else expr.rhs
    if value is None:
        return None
    if isinstance(_unwrap(value), (SketchPoint, SketchLine, SketchCircle)):
        return None
    return value


def _emit_length(expr, units) -> Optional[str]:
    """Line length → AIDL-ish ``Length`` (unary; value is the span).

    AIDL has no Length ctor (Jones et al.; deGravity/aidl). Kenforma
    spells it like ``Diameter``. Arcs and a missing ``== value`` skip.
    """
    if expr.lhs is None:
        return None
    value = _length_value(expr)
    if value is None:
        return None
    entity = _unwrap(expr.lhs)
    if not isinstance(entity, SketchLine):
        return None
    if units is None:
        return 'length'
    span = _format_quantity(value, units)
    return f'AddConstraint(Length({_ref(entity)}, {span}))'


def _angle_value(expr):
    """Dimensional target of ``sk.angle(...) == theta``.

    Two-line form keeps the second line in ``rhs`` and the angle in
    ``value``. Unary from-+X puts the angle in both (rhs was unused).
    """
    value = expr.value
    if value is None:
        rhs = expr.rhs
        if rhs is None:
            return None
        if isinstance(_unwrap(rhs), (SketchPoint, SketchLine, SketchCircle)):
            return None
        return rhs
    if isinstance(_unwrap(value), (SketchPoint, SketchLine, SketchCircle)):
        return None
    return value


def _angle_second_line(expr):
    """Second line of ``sk.angle(a, b)``, or None for unary from-+X."""
    if expr.rhs is None:
        return None
    line = _unwrap(expr.rhs)
    if isinstance(line, SketchLine):
        return line
    return None


def _emit_angle(expr, units) -> Optional[str]:
    """Two-line angle → AIDL ``Angle(L1, L2, theta)`` (Jones et al.).

    Unary ``sk.angle(L) == theta`` (from +X) is ``Angle(L, theta)``.
    A missing ``== value`` skips. Emit does not pick clockwise vs
    counter-clockwise — AIDL defers that to the solver.
    """
    if expr.lhs is None:
        return None
    line_a = _unwrap(expr.lhs)
    if not isinstance(line_a, SketchLine):
        return None
    value = _angle_value(expr)
    if value is None:
        return None
    if units is None:
        return 'angle'
    theta = _format_angle_quantity(value, units)
    line_b = _angle_second_line(expr)
    if line_b is not None:
        return (
            f'AddConstraint(Angle({_ref(line_a)}, {_ref(line_b)}, {theta}))'
        )
    return f'AddConstraint(Angle({_ref(line_a)}, {theta}))'


def _unwrap(entity):
    while isinstance(entity, SketchConstruction):
        entity = entity.underlying
    return entity


def _ref(entity) -> str:
    entity = _unwrap(entity)
    name = getattr(entity, 'name', None)
    if not name:
        raise TypeError(
            f'AIDL emit needs a named entity, got {type(entity).__name__}'
        )
    if _is_ident(name):
        return name
    return _quote(name)


def _is_ident(name: str) -> bool:
    return name.isidentifier() and not keyword.iskeyword(name)


def _quote(name: str) -> str:
    return '"' + name.replace('\\', '\\\\').replace('"', '\\"') + '"'


def _unit_token(unit) -> str:
    for candidate, token in _UNIT_TOKENS:
        if unit == candidate:
            return token
    return str(unit)


def _format_mag(value: float) -> str:
    if abs(value - round(value)) < 1e-9:
        return f'{float(round(value)):.1f}'
    return f'{value:.6g}'


def _format_si_length(si_meters: float, units) -> str:
    mag = float(Q_(si_meters, meter).to(units.length).magnitude)
    return f'{_format_mag(mag)} * {_unit_token(units.length)}'


def _format_quantity(value, units) -> str:
    if hasattr(value, 'to'):
        mag = float(value.to(units.length).magnitude)
    else:
        mag = float(units.wrap_float(float(value)).to(units.length).magnitude)
    return f'{_format_mag(mag)} * {_unit_token(units.length)}'


def _format_angle_quantity(value, units) -> str:
    """Angle Quantity (or bare number in the ambient angle unit)."""
    if hasattr(value, 'to'):
        mag = float(value.to(units.angle).magnitude)
    else:
        mag = float(Q_(float(value), units.angle).to(units.angle).magnitude)
    return f'{_format_mag(mag)} * {_unit_token(units.angle)}'


def _emit_compositional(expr, grouped_names, units=None) -> Optional[str]:
    """AIDL ``Above`` / ``LeftOf`` / ``Taller`` / ``Inside`` / ``Centered``.

    Sketch Above / LeftOf write an optional third length when the
    author supplied a nonzero min-gap. Sketch Taller / Inside
    write an optional third length when the author supplied a
    nonzero size-delta / clearance. Two-arg stays the flush
    hinge — the length is never invented. Centered stays two-arg
    (midplane equality; a size is not invented).
    """
    ctor = _COMPOSITIONAL.get(expr.kind)
    if ctor is None or expr.lhs is None or expr.rhs is None:
        return None
    a = _unwrap(expr.lhs)
    b = _unwrap(expr.rhs)
    if not _is_compositional_entity(a) or not _is_compositional_entity(b):
        return None
    left = _compositional_ref(a, grouped_names)
    right = _compositional_ref(b, grouped_names)
    if left == right:
        left = _ref(a)
        right = _ref(b)
    gap = _authored_sketch_gap(expr, units)
    if gap is None:
        return f'AddConstraint({ctor}({left}, {right}))'
    return f'AddConstraint({ctor}({left}, {right}, {gap}))'


def _authored_sketch_gap(expr, units) -> Optional[str]:
    """Optional third-arg length from an authored sketch min-gap.

    Paper AIDL Above / LeftOf / Taller / Inside are two-arg.
    Kenforma writes the authored Quantity only when it is a
    nonzero length (min-gap, size-delta, or nest clearance).
    A missing third argument stays the flush hinge — the length
    is never invented. Centered has no size-distance.
    """
    if expr.kind not in ('above', 'left_of', 'taller', 'inside'):
        return None
    value = expr.value
    if value is None or not hasattr(value, 'to'):
        return None
    try:
        si = float(value.to(meter).magnitude)
    except Exception:
        return None
    if abs(si) <= _SIZE_EPS_SI:
        return None
    if units is None:
        units = UnitSystem(inch, degree)
    return _format_quantity(value, units)


def _is_compositional_entity(entity) -> bool:
    """Named point / line / circle. Arcs and equation curves skip."""
    name = getattr(entity, 'name', None)
    if not name:
        return False
    return isinstance(entity, (SketchPoint, SketchLine, SketchCircle))


def _compositional_ref(entity, grouped_names) -> str:
    """Structure child ident when the operand lives in that group."""
    name = getattr(_unwrap(entity), 'name', None)
    if grouped_names and name:
        for i, names in enumerate(grouped_names):
            if name in names:
                return f'g{i}'
    return _ref(entity)


def _emit_parent_compositional(sketch, grouped_names) -> list[str]:
    """Compositional lines after Structure children, on the parent Solid."""
    lines: list[str] = []
    for expr in sketch.constraints:
        if expr.kind not in _COMPOSITIONAL:
            continue
        emitted = _emit_compositional(expr, grouped_names, sketch._units)
        if emitted is not None:
            lines.append(emitted)
    return lines


def _emit_part(part) -> str:
    """``Solid`` plus ``Hole`` children for ``Part.hole`` stamps."""
    return '\n'.join(_part_lines(part)) + '\n'


def _part_lines(part) -> list[str]:
    """Rows of a ``Solid`` program (root ctor included)."""
    units = part.units
    sketches = _part_sketches(part)
    holes = _hole_bore_features(part)
    hole_sketch_names = _hole_child_sketch_names(part, holes)

    lines = [f'Solid({_quote(part.name)})']
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        sk = feat.params.get('sketch')
        if sk is None or getattr(sk, 'name', None) in hole_sketch_names:
            continue
        _append_sketch_body(lines, sk, units)

    for i, feat in enumerate(holes):
        ident = feat.name if _is_ident(feat.name) else f'h{i}'
        lines.append(f'{ident} = Hole({_quote(feat.name)})')
        body: list[str] = []
        _append_hole_child_sketches(body, sketches, part, feat, units)
        if body:
            lines.append(f'with {ident}:')
            lines.extend(f'    {row}' for row in body)
    return lines


def _emit_assembly(assembly) -> str:
    """Root ``Assembly``; Solid / nested Assembly / Drawing children."""
    return '\n'.join(_assembly_lines(assembly)) + '\n'


def _assembly_lines(assembly, _seen=None) -> list[str]:
    """Rows of an ``Assembly`` program (root ctor included)."""
    lines = [f'Assembly({_quote(assembly.name)})']
    _append_assembly_members(lines, assembly, _seen)
    lines.extend(_emit_mate_compositional(assembly))
    return lines


def _instance_payload(inst):
    """The Structure an instance carries — Assembly, Drawing, or Part."""
    for attr in ('assembly', 'drawing', 'part'):
        payload = getattr(inst, attr, None)
        if payload is None:
            continue
        if (_is_assembly(payload) or _is_drawing(payload)
                or _is_part(payload)):
            return payload
    return getattr(inst, 'part', None)


def _drop_root(rows: list[str]) -> list[str]:
    """Drop a Structure's own ctor line; keep children / geometry."""
    return [row for row in rows[1:] if row]


def _indent_child(lines: list[str], ident: str, nested: list[str]) -> None:
    if not nested:
        return
    lines.append(f'with {ident}:')
    lines.extend(f'    {row}' for row in nested)


def _instance_ident(inst, index: int) -> str:
    """Child ident for an assembly instance (matches the Solid/Assembly name)."""
    name = getattr(inst, 'name', None) or ''
    if name and _is_ident(name):
        return name
    return f's{index}'


def _assembly_child_idents(assembly) -> dict[int, str]:
    """``id(instance) → emit ident`` in assembly instance order."""
    return {id(inst): _instance_ident(inst, i)
            for i, inst in enumerate(getattr(assembly, 'instances', ()) or ())}


def _append_assembly_members(lines, assembly, _seen=None) -> None:
    """Emit one child Structure per instance. Recurses into assemblies."""
    seen = set() if _seen is None else _seen
    marker = id(assembly)
    if marker in seen:
        return
    child_seen = seen | {marker}
    for i, inst in enumerate(assembly.instances):
        ident = _instance_ident(inst, i)
        payload = _instance_payload(inst)
        if _is_assembly(payload):
            lines.append(f'{ident} = Assembly({_quote(inst.name)})')
            _indent_child(lines, ident,
                          _drop_root(_assembly_lines(payload, child_seen)))
        elif _is_drawing(payload):
            lines.append(f'{ident} = Drawing({_quote(inst.name)})')
            _indent_child(lines, ident,
                          _drop_root(_drawing_lines(payload, child_seen)))
        else:
            lines.append(f'{ident} = Solid({_quote(inst.name)})')
            part = payload if _is_part(payload) else None
            if part is None or not _hole_bore_features(part):
                continue
            _indent_child(lines, ident, _drop_root(_part_lines(part)))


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


def _mate_kind_name(mate) -> str:
    kind = getattr(mate, 'kind', None)
    return getattr(kind, 'name', None) or ''


def _canonical_face(entity):
    """``(instance, name, sign, axis)`` for an author-written canonical face.

    Named faces and axes return None — no normal / AABB inference.
    """
    name = getattr(entity, 'name', None)
    if name not in _CANONICAL_FACES:
        return None
    inst = getattr(entity, 'instance', None)
    if inst is None:
        return None
    return inst, name, name[0], name[1]


def _mate_face_pair(mate):
    """Two canonical faces on different instances, or None."""
    if _mate_kind_name(mate) not in _FACE_MATE_KINDS:
        return None
    a = _canonical_face(getattr(mate, 'entity_a', None))
    b = _canonical_face(getattr(mate, 'entity_b', None))
    if a is None or b is None:
        return None
    if a[0] is b[0]:
        return None
    if a[3] != b[3]:
        return None
    return a, b


def _mate_offset_si(mate) -> float:
    try:
        return float(getattr(mate, 'offset_si', 0.0) or 0.0)
    except (TypeError, ValueError):
        return 0.0


def _authored_placement_gap(mate, units) -> Optional[str]:
    """Optional third-arg length from an authored OFFSET mate.

    Paper AIDL placement is two-arg (flush). Kenforma writes the
    authored ``mate_distance`` only when ``|offset_si|`` is nonzero.
    A missing third argument stays flush — the gap is never invented.
    """
    if _mate_kind_name(mate) != 'OFFSET':
        return None
    offset_si = _mate_offset_si(mate)
    if abs(offset_si) <= _SIZE_EPS_SI:
        return None
    if units is None:
        units = UnitSystem(inch, degree)
    return _format_si_length(offset_si, units)


def _placement_constraint(ctor: str, left_id: str, right_id: str,
                          mate, units) -> str:
    gap = _authored_placement_gap(mate, units)
    if gap is None:
        return f'AddConstraint({ctor}({left_id}, {right_id}))'
    return f'AddConstraint({ctor}({left_id}, {right_id}, {gap}))'


def _placement_from_opposing(a, b) -> Optional[tuple[str, object, object]]:
    """Above / LeftOf / InFront from opposing canonical faces on one axis.

    The instance that named ``-axis`` sits on the ``+axis`` side of
    the instance that named ``+axis``. ``Above`` and ``InFront`` put
    that minus-named instance on the left (AIDL "beyond"); ``LeftOf``
    puts the plus-named instance on the left.
    """
    inst_a, _name_a, sign_a, axis = a
    inst_b, _name_b, sign_b, _axis_b = b
    if sign_a == sign_b:
        return None
    ctor = _PLACEMENT_FROM_AXIS.get(axis)
    if ctor is None:
        return None
    plus = inst_a if sign_a == '+' else inst_b
    minus = inst_b if sign_a == '+' else inst_a
    if ctor in _PLACEMENT_MINUS_LEFT:
        return ctor, minus, plus
    return ctor, plus, minus


def _normalized_delta(first, second, a, b, offset_si: float) -> Optional[float]:
    """``second_face − first_face`` along ``+axis``, from the mate offset.

    ``offset_si`` is ``dot(b − a, n_a)``. Sign of ``n_a`` is the
    face sign the author wrote. Does not read world points.
    """
    inst_a, _name_a, sign_a, _axis = a
    inst_b, _name_b, sign_b, _axis_b = b
    if sign_a != sign_b:
        return None
    if inst_a is first and inst_b is second:
        a_is_first = True
    elif inst_b is first and inst_a is second:
        a_is_first = False
    else:
        return None
    if sign_a == '+':
        return offset_si if a_is_first else -offset_si
    return -offset_si if a_is_first else offset_si


def _authored_span_length(plus_delta, minus_delta, units) -> Optional[str]:
    """Optional third-arg from the authored plus/minus span difference.

    Paper AIDL Taller / Wider / Deeper are two-ref (``has_val=False``).
    Kenforma writes the authored size-delta only when the mate
    offsets make the spans differ. A missing third argument
    stays two-arg — the plus-face gap is never invented.
    """
    span = plus_delta - minus_delta
    if abs(span) <= _SIZE_EPS_SI:
        return None
    if units is None:
        units = UnitSystem(inch, degree)
    return _format_si_length(abs(span), units)


def _size_constraint(ctor: str, left: str, right: str,
                     plus_delta, minus_delta, units) -> str:
    """Taller / Wider / Deeper line; third-arg only when the span is authored."""
    delta = _authored_span_length(plus_delta, minus_delta, units)
    if delta is None:
        return f'AddConstraint({ctor}({left}, {right}))'
    return f'AddConstraint({ctor}({left}, {right}, {delta}))'


def _size_from_extents(plus_delta, minus_delta) -> Optional[str]:
    """Taller / Wider / Deeper when the authored spans differ.

    ``plus_delta`` / ``minus_delta`` are ``second − first`` along
    ``+axis`` at the ``+`` and ``−`` faces. Height/width/depth of second
    minus first is ``plus_delta − minus_delta``.
    """
    span = plus_delta - minus_delta
    if abs(span) <= _SIZE_EPS_SI:
        return None
    return 'second' if span > 0.0 else 'first'


def _inside_from_extents(plus_delta, minus_delta) -> Optional[str]:
    """Who is strictly inside the other on one authored axis.

    ``first`` is inside ``second`` when its ``+`` face is behind
    ``second``'s ``+`` face and its ``−`` face is ahead of
    ``second``'s ``−`` face (``plus_delta > 0`` and
    ``minus_delta < 0``). The opposite signs nest ``second``
    inside ``first``. Touching extents are not Inside.
    """
    if plus_delta > _SIZE_EPS_SI and minus_delta < -_SIZE_EPS_SI:
        return 'first'
    if plus_delta < -_SIZE_EPS_SI and minus_delta > _SIZE_EPS_SI:
        return 'second'
    return None


def _centered_from_extents(plus_delta, minus_delta) -> bool:
    """True when authored midplanes align on this axis.

    Midplane delta is ``(plus_delta + minus_delta) / 2``. Equal
    spans that share a midplane (both deltas ~0) still Centered.
    """
    return abs(plus_delta + minus_delta) <= _SIZE_EPS_SI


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
    idents = _assembly_child_idents(assembly)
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
        pair = _mate_face_pair(mate)
        if pair is None:
            continue
        a, b = pair
        inst_a, _na, sign_a, axis = a
        inst_b, _nb, sign_b, _axb = b
        id_a, id_b = id(inst_a), id(inst_b)
        if id_a not in idents or id_b not in idents:
            continue
        placement = _placement_from_opposing(a, b)
        if placement is not None:
            ctor, left, right = placement
            left_id, right_id = idents[id(left)], idents[id(right)]
            key = (ctor, left_id, right_id)
            if key not in seen_place:
                seen_place.add(key)
                placed.append(
                    _placement_constraint(
                        ctor, left_id, right_id, mate, units,
                    )
                )
        if sign_a != sign_b:
            continue
        first, second = ((inst_a, inst_b)
                         if order[id_a] < order[id_b]
                         else (inst_b, inst_a))
        delta = _normalized_delta(first, second, a, b, _mate_offset_si(mate))
        if delta is None:
            continue
        slot = extents.setdefault((axis, id(first), id(second)), {})
        slot.setdefault(sign_a, delta)

    sized: list[str] = []
    seen_size: set[tuple[str, str, str]] = set()
    for (axis, id_first, id_second), slot in extents.items():
        ctor = _SIZE_FROM_AXIS.get(axis)
        if ctor is None or '+' not in slot or '-' not in slot:
            continue
        who = _size_from_extents(slot['+'], slot['-'])
        if who is None:
            continue
        first_id, second_id = idents[id_first], idents[id_second]
        left, right = ((second_id, first_id) if who == 'second'
                       else (first_id, second_id))
        key = (ctor, left, right)
        if key in seen_size:
            continue
        seen_size.add(key)
        sized.append(_size_constraint(
            ctor, left, right, slot['+'], slot['-'], units,
        ))
    return placed + sized + _planar_from_extents(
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
        gaps.extend(_inward_nest_gaps(slot, who))
    if len(gaps) != 4:
        return None
    first = gaps[0]
    if first <= _SIZE_EPS_SI:
        return None
    if any(abs(gap - first) > _SIZE_EPS_SI for gap in gaps[1:]):
        return None
    if units is None:
        units = UnitSystem(inch, degree)
    return _format_si_length(first, units)


def _inside_from_hinges(assembly, idents, units, seen) -> list[str]:
    """Inside from authored HINGE mates (consume round-trip).

    Four planar hinges (``±X`` / ``±Z``) on one pair. Two-arg
    when all offsets are flush. One third-arg when all four
    carry the same authored clearance (``offset_si = −clearance``).
    Differing offsets stay two-arg — not a min-of-four invent.
    Two ``±X`` hinges alone are not ``HorizontallyInside`` —
    that spelling is consume-only (no one-axis emit invent).
    Two ``±Y`` hinges alone are not ``VerticallyInside`` —
    that spelling is consume-only (no one-axis emit invent).
    Two ``±Z`` hinges alone are not ``LongitudinallyInside`` —
    that spelling is consume-only (no one-axis emit invent).
    Two ``±X`` hinges alone are not ``HorizontallyContains``
    — that spelling is consume-only (inverse
    HorizontallyInside; no one-axis emit invent).
    Two ``±Y`` hinges alone are not ``VerticallyContains``
    — that spelling is consume-only (inverse
    VerticallyInside; no one-axis emit invent).
    Two ``±Z`` hinges alone are not ``LongitudinallyContains``
    — that spelling is consume-only (inverse
    LongitudinallyInside; no one-axis emit invent).
    """
    groups: dict[tuple[int, int], dict[str, float]] = {}
    for mate in getattr(assembly, 'mates', ()) or ():
        if _mate_kind_name(mate) != 'HINGE':
            continue
        a = _canonical_face(getattr(mate, 'entity_a', None))
        b = _canonical_face(getattr(mate, 'entity_b', None))
        if a is None or b is None or a[0] is b[0]:
            continue
        if a[2] != b[2] or a[3] != b[3]:
            continue
        face = a[1]
        if face not in _INSIDE_FACES:
            continue
        if id(a[0]) not in idents or id(b[0]) not in idents:
            continue
        groups.setdefault((id(b[0]), id(a[0])), {})[face] = (
            _mate_offset_si(mate)
        )

    lines: list[str] = []
    for (id_inner, id_outer), faces in groups.items():
        if set(faces) != set(_INSIDE_FACES):
            continue
        left, right = idents[id_inner], idents[id_outer]
        key = ('Inside', left, right)
        if key in seen:
            continue
        seen.add(key)
        offsets = list(faces.values())
        first = offsets[0]
        if (
            any(abs(offset - first) > _SIZE_EPS_SI for offset in offsets[1:])
            or first >= -_SIZE_EPS_SI
        ):
            lines.append(f'AddConstraint(Inside({left}, {right}))')
            continue
        if units is None:
            units = UnitSystem(inch, degree)
        gap = _format_si_length(-first, units)
        lines.append(f'AddConstraint(Inside({left}, {right}, {gap}))')
    return lines


def _planar_from_extents(extents, idents, assembly, units) -> list[str]:
    """Inside / Centered when both planar axes (X and Z) are authored.

    AIDL ``Inside`` is HorizontallyInside + VerticallyInside; Kenforma
    maps the planar combo to X and Z (the axes that already emit
    LeftOf / Above). One axis alone is not the combo — no inferred
    AABB on Y. HorizontallyInside is not invented from one-axis
    X extents. VerticallyInside is not invented from one-axis
    Y (or Z) extents — authored VerticallyInside is the
    one-axis ``±Y`` consume spelling (same axis as
    VerticallyCentered).     LongitudinallyInside is not
    invented from one-axis Z extents — authored
    LongitudinallyInside is the one-axis ``±Z`` consume
    spelling (the leftover planar Inside axis).
    HorizontallyContains is not invented from one-axis
    X extents — authored HorizontallyContains is the
    one-axis ``±X`` consume spelling (inverse
    HorizontallyInside).
    VerticallyContains is not invented from one-axis
    Y extents — authored VerticallyContains is the
    one-axis ``±Y`` consume spelling (inverse
    VerticallyInside).
    LongitudinallyContains is not invented from one-axis
    Z extents — authored LongitudinallyContains is the
    one-axis ``±Z`` consume spelling (inverse
    LongitudinallyInside).
    LongitudinallyCentered is not invented from one-axis
    Z extents — authored LongitudinallyCentered is the
    one-axis ``+Z`` consume spelling (the leftover planar
    Centered axis).
    LongitudinallyAligned is not invented from one-axis
    Z extents — authored LongitudinallyAligned is the
    Aligned longitudinal midplane alias of
    LongitudinallyCentered (same ``+Z`` consume spelling).
    CenteredHorizontally is not invented from one-axis
    X extents — authored CenteredHorizontally is the
    Centered horizontal midplane alias of
    HorizontallyCentered (same ``+X`` consume spelling).
    CenteredVertically is not invented from one-axis
    Y extents — authored CenteredVertically is the
    Centered vertical midplane alias of
    VerticallyCentered (same ``+Y`` consume spelling).
    AlignedHorizontally is not invented from one-axis
    X extents — authored AlignedHorizontally is the
    Aligned horizontal midplane word-order alias of
    HorizontallyAligned (same ``+X`` consume spelling).
    AlignedVertically is not invented from one-axis
    Y extents — authored AlignedVertically is the
    Aligned vertical midplane word-order alias of
    VerticallyAligned (same ``+Y`` consume spelling).
    AlignedLongitudinally is not invented from one-axis
    Z extents — authored AlignedLongitudinally is the
    Aligned longitudinal midplane word-order alias of
    LongitudinallyAligned (same ``+Z`` consume spelling).
    CenteredLongitudinally is not invented from one-axis
    Z extents — authored CenteredLongitudinally is the
    Centered longitudinal midplane alias of
    LongitudinallyCentered (same ``+Z`` consume spelling).
    CenteredWith is not invented from planar
    Centered — authored CenteredWith is the
    Centered planar combo alias of
    Centered (same ``+X``/``+Z`` consume spelling).
    TransverselyAligned / AlignedWith /
    VerticalCenterAligned / HorizontalCenterAligned /
    InsideWith / ContainsWith are not invented from
    planar Centered — leftover-slot after CenteredWith
    is empty (not first-class; do not invent).
    One authored nest clearance writes a third length when all four
    inward offsets agree.
    """
    by_pair: dict[tuple[int, int], dict[str, dict[str, float]]] = {}
    for (axis, id_first, id_second), slot in extents.items():
        if axis not in _PLANAR_AXES or '+' not in slot or '-' not in slot:
            continue
        by_pair.setdefault((id_first, id_second), {})[axis] = slot

    lines: list[str] = []
    seen: set[tuple[str, str, str]] = set()
    for (id_first, id_second), axes in by_pair.items():
        if not _PLANAR_AXES <= axes.keys():
            continue
        first_id, second_id = idents[id_first], idents[id_second]
        who = None
        for slot in axes.values():
            nest = _inside_from_extents(slot['+'], slot['-'])
            if nest is None or (who is not None and nest != who):
                who = None
                break
            who = nest
        if who is not None:
            left, right = ((second_id, first_id) if who == 'second'
                           else (first_id, second_id))
            key = ('Inside', left, right)
            if key not in seen:
                seen.add(key)
                clearance = _authored_nest_clearance(axes, who, units)
                if clearance is None:
                    lines.append(f'AddConstraint(Inside({left}, {right}))')
                else:
                    lines.append(
                        f'AddConstraint(Inside({left}, {right}, {clearance}))')
        if all(_centered_from_extents(slot['+'], slot['-'])
               for slot in axes.values()):
            key = ('Centered', first_id, second_id)
            if key not in seen:
                seen.add(key)
                lines.append(
                    f'AddConstraint(Centered({first_id}, {second_id}))')
    lines.extend(_inside_from_hinges(assembly, idents, units, seen))
    return lines


def _drawing_name(drawing) -> str:
    """Title-block title, else drawing number, else ``name``, else drawing."""
    meta = getattr(drawing, 'metadata', None)
    for attr in ('title', 'drawing_number'):
        value = getattr(meta, attr, None) if meta is not None else None
        if value:
            return str(value)
    name = getattr(drawing, 'name', None)
    if name:
        return str(name)
    return 'drawing'


def _emit_drawing(drawing) -> str:
    """Root ``Drawing`` (Jones et al.; deGravity/aidl Structure)."""
    return '\n'.join(_drawing_lines(drawing)) + '\n'


def _drawing_lines(drawing, _seen=None) -> list[str]:
    """Rows of a ``Drawing`` program (root ctor included)."""
    lines = [f'Drawing({_quote(_drawing_name(drawing))})']
    _append_drawing_members(lines, drawing, _seen)
    return lines


def _drawing_members(drawing):
    """Referenced models: ``part_refs`` first, then a duck-typed assembly."""
    refs = getattr(drawing, 'part_refs', None) or []
    for ref in refs:
        part = getattr(ref, 'part', None)
        if part is None:
            continue
        name = getattr(ref, 'name', None) or getattr(part, 'name', None)
        yield name, part
    assembly = getattr(drawing, 'assembly', None)
    if assembly is not None and _is_assembly(assembly):
        yield getattr(assembly, 'name', None), assembly


def _append_drawing_members(lines, drawing, _seen=None) -> None:
    """Solid / Assembly / nested Drawing children of a Drawing."""
    seen = set() if _seen is None else _seen
    marker = id(drawing)
    if marker in seen:
        return
    child_seen = seen | {marker}
    for i, (name, payload) in enumerate(_drawing_members(drawing)):
        label = name or getattr(payload, 'name', None) or f'c{i}'
        ident = label if _is_ident(label) else f'c{i}'
        if _is_assembly(payload):
            lines.append(f'{ident} = Assembly({_quote(label)})')
            _indent_child(lines, ident,
                          _drop_root(_assembly_lines(payload, child_seen)))
        elif _is_drawing(payload):
            lines.append(f'{ident} = Drawing({_quote(label)})')
            _indent_child(lines, ident,
                          _drop_root(_drawing_lines(payload, child_seen)))
        elif _is_part(payload):
            lines.append(f'{ident} = Solid({_quote(label)})')
            _indent_child(lines, ident, _drop_root(_part_lines(payload)))


def _append_sketch_body(lines, sketch, units) -> None:
    referenced = _referenced_names(sketch)
    fixed = _fixed_point_names(sketch)
    _append_entities(lines, sketch, units, referenced, names=None,
                     fixed=fixed)
    for expr in sketch.constraints:
        emitted = _emit_constraint(expr, units)
        if emitted is not None:
            lines.append(emitted)


def _part_sketches(part) -> dict:
    found = {}
    for feat in part.features:
        if feat.kind != 'sketch':
            continue
        sk = feat.params.get('sketch')
        if sk is not None and getattr(sk, 'name', None):
            found[sk.name] = sk
    return found


def _hole_bore_features(part) -> list:
    """One node per ``Part.hole`` — the stamped bore, not extra Hole ctors.

    Simple and tapped share this node (tapped Diameter is
    the tap-drill ``hole_diameter_si``, not thread major).
    Counterbore / countersink cuts fold into that same Hole
    as sibling circles + ``Diameter``. A second ``Hole()``
    ctor is not invented. Spotface is not stamped.
    """
    holes = []
    for feat in part.features:
        if not feat.params.get('hole_kind'):
            continue
        if feat.params.get('hole_role', 'bore') != 'bore':
            continue
        holes.append(feat)
    return holes


def _hole_cbore_csk_features(part, bore) -> list:
    """Counterbore / countersink cuts of the same ``Part.hole`` as ``bore``."""
    prefix = getattr(bore, 'name', None)
    if not prefix:
        return []
    from kenforma.part.feature_names import derived_companion_names
    wanted = set(derived_companion_names(prefix))
    found = []
    for feat in part.features:
        if feat.name not in wanted:
            continue
        if feat.params.get('hole_role') in {'counterbore', 'countersink'}:
            found.append(feat)
    return found


def _hole_child_sketch_names(part, holes) -> set:
    """Sketch names nested under Hole children (bore + cbore/csk)."""
    names = set()
    for feat in holes:
        name = feat.params.get('sketch')
        if name:
            names.add(name)
        for sib in _hole_cbore_csk_features(part, feat):
            sib_name = sib.params.get('sketch')
            if sib_name:
                names.add(sib_name)
    return names


def _hole_role_diameter_si(feat, bore):
    """Stamp that matches this circle — never the other sibling's Diameter.

    Tapped uses the tap-drill on ``hole_diameter_si``. Thread
    major / minor / clearance are not a second Diameter.
    Spotface is not a stamped role.
    """
    role = feat.params.get('hole_role', 'bore')
    if role == 'counterbore':
        return (feat.params.get('hole_counterbore_dia_si')
                or bore.params.get('hole_counterbore_dia_si'))
    if role == 'countersink':
        return (feat.params.get('hole_countersink_dia_si')
                or bore.params.get('hole_countersink_dia_si'))
    return feat.params.get('hole_diameter_si')


def _append_hole_child_sketches(body, sketches, part, bore, units) -> None:
    """Bore sketch first (established #722 / #1297), then cbore/csk."""
    nodes = [bore, *_hole_cbore_csk_features(part, bore)]
    for node in nodes:
        sk = sketches.get(node.params.get('sketch'))
        if sk is None:
            continue
        before = len(body)
        _append_sketch_body(body, sk, units)
        added = body[before:]
        if any('Diameter(' in row for row in added):
            continue
        dia = _emit_hole_diameter(
            sk, _hole_role_diameter_si(node, bore), units)
        if dia is not None:
            body.append(dia)


def _emit_hole_diameter(sketch, dia_si, units) -> Optional[str]:
    """``Diameter`` from the matching hole stamp (AIDL unary; value is 2r).

    Bore / tapped use ``hole_diameter_si`` (clearance, or the
    tap-drill). Counterbore / countersink use
    ``hole_counterbore_dia_si`` / ``hole_countersink_dia_si``.
    A pocket circle does not take the bore Diameter. Thread
    major / minor and spotface are not invented.
    """
    if dia_si is None:
        return None
    circle = next(
        (e for e in sketch.entities if isinstance(e, SketchCircle)),
        None,
    )
    if circle is None or not getattr(circle, 'name', None):
        return None
    span = _format_si_length(float(dia_si), units)
    return f'AddConstraint(Diameter({_ref(circle)}, {span}))'


# ── Structure-tree parse (emit → shape; no exec) ──────────────────────────────


def parse_aidl(text: str) -> dict:
    """Parse an ``emit_aidl`` program into a Structure-tree shape.

    ``ast`` only. No ``exec``, no solve, no live LLM. The shape is
    ``{kind, name, entities, constraints, children}`` so tests can
    pin emit → parse without string-equality on the whole program.
    """
    tree = ast.parse(text)
    root = _empty_node('Solid', '')
    _fill_block(root, list(tree.body))
    return root


def _empty_node(kind: str, name: str, ident: str = '') -> dict:
    return {
        'kind': kind,
        'name': name,
        'ident': ident or name,
        'entities': [],
        'constraints': [],
        'children': [],
    }


def _fill_block(node: dict, stmts: list) -> None:
    for stmt in stmts:
        if isinstance(stmt, ast.Expr):
            _absorb_expr(node, stmt.value)
        elif isinstance(stmt, ast.Assign):
            _absorb_assign(node, stmt)
        elif isinstance(stmt, ast.With):
            _absorb_with(node, stmt)
        else:
            raise ValueError(
                f'unexpected AIDL statement: {type(stmt).__name__}'
            )


def _absorb_expr(node: dict, value) -> None:
    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
        raise ValueError('unexpected AIDL expression')
    ctor = value.func.id
    if ctor in {'Solid', 'Assembly', 'Drawing'}:
        node['kind'] = ctor
        node['name'] = _const_str(value.args[0]) if value.args else ''
        return
    if ctor == 'AddConstraint':
        node['constraints'].append(_constraint_shape(value))
        return
    if ctor in {'Point', 'Line', 'Circle', 'Arc'}:
        node['entities'].append(_entity_shape(ctor, value, name=''))
        return
    raise ValueError(f'unexpected AIDL call: {ctor}')


def _absorb_assign(node: dict, stmt: ast.Assign) -> None:
    if len(stmt.targets) != 1 or not isinstance(stmt.targets[0], ast.Name):
        raise ValueError('unexpected AIDL assignment target')
    name = stmt.targets[0].id
    value = stmt.value
    if not isinstance(value, ast.Call) or not isinstance(value.func, ast.Name):
        raise ValueError('unexpected AIDL assignment value')
    ctor = value.func.id
    if ctor in _NESTABLE:
        child_name = _const_str(value.args[0]) if value.args else name
        node['children'].append(_empty_node(ctor, child_name, ident=name))
        return
    if ctor in {'Point', 'Line', 'Circle', 'Arc'}:
        node['entities'].append(_entity_shape(ctor, value, name=name))
        return
    raise ValueError(f'unexpected AIDL assignment: {ctor}')


def _absorb_with(node: dict, stmt: ast.With) -> None:
    if len(stmt.items) != 1:
        raise ValueError('AIDL with must have one item')
    ctx = stmt.items[0].context_expr
    if not isinstance(ctx, ast.Name):
        raise ValueError('AIDL with target must be a name')
    child = next(
        (c for c in node['children']
         if c['name'] == ctx.id or c.get('ident') == ctx.id),
        None,
    )
    if child is None:
        raise ValueError(f'AIDL with {ctx.id} has no nested Structure')
    _fill_block(child, list(stmt.body))


def _entity_shape(kind: str, call: ast.Call, name: str) -> dict:
    fixed = False
    for kw in call.keywords:
        if kw.arg == 'fixed':
            fixed = bool(ast.literal_eval(kw.value))
    return {
        'kind': kind,
        'name': name,
        'fixed': fixed,
        'args': [ast.unparse(arg) for arg in call.args],
    }


def _constraint_shape(call: ast.Call) -> dict:
    if not call.args:
        raise ValueError('AddConstraint needs a constructor')
    inner = call.args[0]
    if not isinstance(inner, ast.Call) or not isinstance(inner.func, ast.Name):
        raise ValueError('AddConstraint argument must be a call')
    return {
        'ctor': inner.func.id,
        'args': [ast.unparse(arg) for arg in inner.args],
    }


def _const_str(node) -> str:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    raise ValueError('expected a string literal')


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


def _abutting_plus_placement_spec(ctor: str):
    """Placement faces for a closed Abutting+ constructor, or None.

    Membership is ``ctor in ABUTTING_PLUS_FAMILY``. Path A S1
    (``TestAidlAbuttingFamilyClosed``): the frozen set gates
    family consume. A leftover-slot / invented name is not in
    the set and returns None. Non-family placement (``LeftOf``,
    ``Above``, ``InFront``, …) also returns None and stays on
    ``_NON_FAMILY_PLACEMENT``.
    """
    if ctor not in ABUTTING_PLUS_FAMILY:
        return None
    return _PLACEMENT_CONSUME[ctor]


def _placement_consume_spec(ctor: str):
    """Assembly placement spec, or None.

    Family names consume only through ``ABUTTING_PLUS_FAMILY``.
    Other placements consume only through ``_NON_FAMILY_PLACEMENT``.
    """
    spec = _abutting_plus_placement_spec(ctor)
    if spec is not None:
        return spec
    if ctor in _NON_FAMILY_PLACEMENT:
        return _PLACEMENT_CONSUME[ctor]
    return None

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


def _unknown_constructor_skip(ctor: str) -> str:
    """Unknown constructor skip — one stable Abutting+ family close."""
    return (
        f'solve_aidl skips unknown constructor {ctor} '
        f'(not a first-class leftover after CenteredWith; '
        f'{ABUTTING_PLUS_FAMILY_CLOSED}; do not invent)'
    )

_UNIT_BY_NAME = {token: unit for unit, token in _UNIT_TOKENS}
_LENGTH_UNITS = frozenset({inch, mm, cm, meter, ft})
_ANGLE_UNITS = frozenset({degree, radian})


def sketch_from_aidl(text: str) -> tuple[Sketch, list[str]]:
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
    shape = parse_aidl(text)
    kind = shape.get('kind') or 'Solid'
    if kind != 'Solid':
        raise ValueError(
            f'sketch_from_aidl consumes Solid sketch programs, '
            f'not {kind} (Assembly placement is assembly_from_aidl; '
            f'Drawing Structure is solve_aidl)'
        )
    return _sketch_from_shape(shape)


def _sketch_from_shape(shape: dict) -> tuple[Sketch, list[str]]:
    """Rebuild a Sketch from a parsed Solid node (already kind-checked)."""
    skipped: list[str] = []
    entities, constraints = _flatten_solid(shape, skipped)
    units = _infer_units(entities, constraints)
    sketch = Sketch(
        plane=SketchPlane.XY,
        units=units,
        registry=ColorRegistry(),
        name=shape.get('name') or 'sketch',
    )
    names = _add_entities(sketch, entities, skipped)
    for entity in entities:
        if entity.get('kind') == 'Point' and entity.get('fixed'):
            point = names.get(entity.get('name') or '')
            if point is not None:
                sketch.constrain(sketch.fixed_point(point))
    for constraint in constraints:
        _apply_constraint(sketch, names, constraint, skipped)
    return sketch, skipped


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
    shape = parse_aidl(text)
    return _assembly_from_shape(shape, source)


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
    if _is_assembly(obj):
        text = emit_aidl(obj)
        assembly, skipped = assembly_from_aidl(text, source=obj)
        return _solve_reconstructed_assembly(assembly, skipped, config)
    if _is_drawing(obj):
        return _solve_drawing_shape(parse_aidl(emit_aidl(obj)), config,
                                   source=obj)
    if not isinstance(obj, str):
        raise TypeError(
            f'solve_aidl expects AIDL text, an Assembly, or a Drawing, '
            f'got {type(obj).__name__}'
        )
    shape = parse_aidl(obj)
    kind = shape.get('kind') or 'Solid'
    if kind == 'Assembly':
        assembly, skipped = _assembly_from_shape(shape, None)
        return _solve_reconstructed_assembly(assembly, skipped, config)
    if kind == 'Drawing':
        return _solve_drawing_shape(shape, config, source=None)
    if kind != 'Solid':
        raise ValueError(
            f'solve_aidl consumes Solid sketch programs, Assembly '
            f'placement programs, or Drawing Structure programs, '
            f'not {kind}'
        )
    return _solve_solid_shape(shape, config)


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
        units = UnitSystem(inch, degree)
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
        _apply_assembly_constraint(assembly, names, constraint, skipped)
    return assembly, skipped


def _assembly_operand_pair(ctor: str, args: list, names, skipped: list[str]):
    """``(left_inst, right_inst)`` or None after recording a skip."""
    if len(args) < 2:
        skipped.append(
            f'solve_aidl could not apply {ctor}: need two operands'
        )
        return None
    try:
        left_name = _as_name(args[0])
        right_name = _as_name(args[1])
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
    if ctor in ('Centered', 'CenteredWith') or ctor in _AXIS_CENTERED_CONSUME:
        if len(args) > 2:
            skipped.append(
                f'{ctor} has no size / nest-clearance argument '
                f'(plus-face gap is not invented)'
            )
            return
        pair = _assembly_operand_pair(ctor, args, names, skipped)
        if pair is None:
            return
        left_inst, right_inst = pair
        left_name = left_inst.name
        right_name = right_inst.name
        faces = _AXIS_CENTERED_CONSUME.get(ctor, _CENTERED_FACES)
        for face in faces:
            assembly.mate_midplane(
                left_inst.face(face), right_inst.face(face),
                name=f'aidl_{ctor}_{left_name}_{right_name}_{face}',
            )
        return
    if ctor in ('Inside', 'Contains') or ctor in _AXIS_INSIDE_CONSUME:
        gap, ok = _optional_ctor_length(
            ctor, args, skipped, kind='nest clearance',
        )
        if not ok:
            return
        pair = _assembly_operand_pair(ctor, args, names, skipped)
        if pair is None:
            return
        left_inst, right_inst = pair
        authored_left = left_inst.name
        authored_right = right_inst.name
        if ctor in _NEST_INVERSE:
            left_inst, right_inst = right_inst, left_inst
        # left sits inside right. Outer face is a; inner face is b.
        faces = _AXIS_INSIDE_CONSUME.get(ctor, _INSIDE_FACES)
        for face in faces:
            assembly.mate_hinge(
                right_inst.face(face), left_inst.face(face),
                name=f'aidl_{ctor}_{authored_left}_{authored_right}_{face}',
                clearance=gap,
            )
        return
    gap, ok = _optional_ctor_length(
        ctor, args, skipped, kind='plus-face size',
    )
    if not ok:
        return
    pair = _assembly_operand_pair(ctor, args, names, skipped)
    if pair is None:
        return
    left_inst, right_inst = pair
    authored_left = left_inst.name
    authored_right = right_inst.name
    if ctor in _SPAN_INVERSE:
        left_inst, right_inst = right_inst, left_inst
    minus = _SPAN_CONSUME[ctor]
    name = f'aidl_{ctor}_{authored_left}_{authored_right}'
    assembly.mate_coincident(
        left_inst.face(minus), right_inst.face(minus), name=name,
    )
    if gap is None:
        return
    plus = _SPAN_PLUS[ctor]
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
        if ctor in _AIDL_FIX_SIZE_CTORS:
            _refuse_aidl_fix_size(ctor, skipped)
        elif ctor == 'Higher':
            _refuse_higher(skipped)
        elif ctor == 'Lower':
            _refuse_lower(skipped)
        elif ctor == 'FurtherForward':
            _refuse_further_forward(skipped)
        elif ctor == 'FurtherBackward':
            _refuse_further_backward(skipped)
        elif ctor == 'ForwardOf':
            _refuse_forward_of(skipped)
        elif ctor == 'BackwardOf':
            _refuse_backward_of(skipped)


def _apply_assembly_constraint(assembly, names, constraint: dict,
                               skipped: list[str]) -> None:
    """Above / LeftOf / InFront / Behind / Below / RightOf / AbuttingRight / OnRight / AbuttingTop / OnTop / Atop / AbuttingFront / OnFront / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack / Taller / Wider / Shorter / Narrower / Deeper / Shallower / Inside / Contains / Centered / HorizontallyCentered / HorizontallyAligned / CenteredHorizontally / VerticallyCentered / VerticallyAligned / CenteredVertically / AlignedHorizontally / AlignedVertically / AlignedLongitudinally / CenteredLongitudinally / CenteredWith / LongitudinallyCentered / LongitudinallyAligned / HorizontallyInside / VerticallyInside / LongitudinallyInside / HorizontallyContains / VerticallyContains / LongitudinallyContains.

    Behind is inverse InFront (same ``+Y``/``-Y``, swapped
    plus-side). Below is inverse Above (same ``+Z``/``-Z``,
    swapped plus-side). RightOf is inverse LeftOf (same
    ``+X``/``-X``, swapped plus-side). AbuttingRight is
    AIDL Abutting+ horizontal (same ``+X``/``-X`` and
    plus-side as RightOf). OnRight is AIDL's
    Abutting+ horizontal alias of AbuttingRight (same
    ``+X``/``-X`` and plus-side as RightOf). AbuttingTop is
    AIDL Abutting+ vertical (same ``+Z``/``-Z`` and
    plus-side as Above). OnTop is AIDL's
    Abutting+ vertical alias of AbuttingTop (same
    ``+Z``/``-Z`` and plus-side as Above).     Atop is
    AIDL's third Abutting+ vertical alias of
    AbuttingTop (same ``+Z``/``-Z`` and plus-side
    as Above).
    AbuttingFront is
    AIDL Abutting+ longitudinal (same ``+Y``/``-Y`` and
    plus-side as InFront). OnFront is AIDL's
    Abutting+ longitudinal alias of AbuttingFront (same
    ``+Y``/``-Y`` and plus-side as InFront).
    The Abutting+ family is closed (``ABUTTING_PLUS_FAMILY``). Unknown leftover-slot / invented names refuse with ``Abutting+ family is closed``.
    ToTheRightOf is
    AIDL Beyond+ horizontal (same ``+X``/``-X`` and
    plus-side as RightOf). FullyRightOf is AIDL's
    Beyond+ horizontal alias of ToTheRightOf (same
    ``+X``/``-X`` and plus-side as RightOf). ToTheLeftOf
    is AIDL Beyond- horizontal (same ``+X``/``-X`` and
    plus-side as LeftOf). FullyLeftOf is AIDL's
    Beyond- horizontal alias of ToTheLeftOf (same
    ``+X``/``-X`` and plus-side as LeftOf).     FullyAbove
    is AIDL's Beyond- vertical alias of Above (same
    ``+Z``/``-Z`` and plus-side as Above). FullyInFront
    is AIDL's Beyond- longitudinal alias of InFront (same
    ``+Y``/``-Y`` and plus-side as InFront). FullyBelow
    is AIDL's Beyond- vertical alias of Below (same
    ``+Z``/``-Z`` and plus-side as Below). FullyBehind
    is AIDL's Beyond+ longitudinal alias of Behind (same
    ``+Y``/``-Y`` and plus-side as Behind). RightAligned
    is AIDL Aligned+ horizontal (same-side ``+X``/``+X``).
    AtRight is AIDL's Aligned+ horizontal alias of
    RightAligned (same-side ``+X``/``+X``).
    LeftAligned is AIDL Aligned- horizontal
    (same-side ``-X``/``-X``). AtLeft is AIDL's
    Aligned- horizontal alias of LeftAligned
    (same-side ``-X``/``-X``). TopAligned is AIDL
    Aligned+ vertical (same-side ``+Z``/``+Z``).
    AtTop is AIDL's Aligned+ vertical alias of
    TopAligned (same-side ``+Z``/``+Z``).
    BottomAligned is AIDL Aligned- vertical
    (same-side ``-Z``/``-Z``).
    AtBottom is AIDL's Aligned- vertical alias of
    BottomAligned (same-side ``-Z``/``-Z``).
    FrontAligned is AIDL Aligned+ depth
    (same-side ``+Y``/``+Y``).
    AtFront is AIDL's Aligned+ depth alias of
    FrontAligned (same-side ``+Y``/``+Y``).
    BackAligned is AIDL Aligned- depth
    (same-side ``-Y``/``-Y``).
    AtBack is AIDL's Aligned- depth alias of
    BackAligned (same-side ``-Y``/``-Y``).
    Shorter is inverse
    Taller (same ``-Z``/``+Z``, swapped operands). Narrower
    is inverse Wider (same ``-X``/``+X``, swapped operands).
    Deeper is longitudinal size (same ``-Y``/``+Y``).
    Shallower is inverse Deeper (same ``-Y``/``+Y``,
    swapped operands). Contains is inverse Inside (same
    ``±X``/``±Z``, swapped operands).
    Width / Height / Depth refuse (no authored AABB size).
    Higher refuses (AIDL Further+ vertical bbox-center
    compare; not Above placement and not Taller size).
    Lower refuses (AIDL Further- vertical bbox-center
    compare; not Below placement and not Shorter size).
    FurtherForward refuses (AIDL Further+ longitudinal
    bbox-center compare; not InFront placement and not
    Deeper size).
    FurtherBackward refuses (AIDL Further- longitudinal
    bbox-center compare; not Behind placement and not
    Shallower size).
    ForwardOf refuses (AIDL Further+ longitudinal
    alias of FurtherForward; not InFront placement and
    not Deeper size).
    BackwardOf refuses (AIDL Further- longitudinal
    alias of FurtherBackward; not Behind placement and
    not Shallower size).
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
    HorizontallyCentered is one-axis ``+X`` midplane
    (a third argument is refused).
    HorizontallyAligned is AIDL's Aligned horizontal
    midplane alias of HorizontallyCentered (same ``+X``;
    a third argument is refused).
    CenteredHorizontally is AIDL's Centered horizontal
    midplane alias of HorizontallyCentered (same ``+X``;
    a third argument is refused).
    VerticallyCentered is one-axis ``+Y`` midplane
    (a third argument is refused).
    VerticallyAligned is AIDL's Aligned vertical
    midplane alias of VerticallyCentered (same ``+Y``;
    a third argument is refused).
    CenteredVertically is AIDL's Centered vertical
    midplane alias of VerticallyCentered (same ``+Y``;
    a third argument is refused).
    AlignedHorizontally is AIDL's Aligned horizontal
    midplane word-order alias of HorizontallyAligned
    (same ``+X`` as HorizontallyCentered; a third
    argument is refused).
    AlignedVertically is AIDL's Aligned vertical
    midplane word-order alias of VerticallyAligned
    (same ``+Y`` as VerticallyCentered; a third
    argument is refused).
    AlignedLongitudinally is AIDL's Aligned longitudinal
    midplane word-order alias of LongitudinallyAligned
    (same ``+Z`` as LongitudinallyCentered; a third
    argument is refused).
    CenteredLongitudinally is AIDL's Centered longitudinal
    midplane alias of LongitudinallyCentered
    (same ``+Z`` as LongitudinallyCentered; a third
    argument is refused).
    CenteredWith is AIDL's Centered planar combo
    alias of Centered
    (same ``+X``/``+Z`` as Centered; a third
    argument is refused).
    LongitudinallyCentered is one-axis ``+Z`` midplane
    (a third argument is refused).
    LongitudinallyAligned is AIDL's Aligned longitudinal
    midplane alias of LongitudinallyCentered (same ``+Z``;
    a third argument is refused).
    HorizontallyInside is one-axis ``±X`` nest
    (two-arg flush; authored third-arg nest clearance).
    VerticallyInside is one-axis ``±Y`` nest
    (two-arg flush; authored third-arg nest clearance).
    LongitudinallyInside is one-axis ``±Z`` nest
    (two-arg flush; authored third-arg nest clearance).
    HorizontallyContains is inverse HorizontallyInside
    (same ``±X`` nest, swapped operands).
    VerticallyContains is inverse VerticallyInside
    (same ``±Y`` nest, swapped operands).
    LongitudinallyContains is inverse LongitudinallyInside
    (same ``±Z`` nest, swapped operands).
    """
    ctor = constraint.get('ctor') or ''
    args = list(constraint.get('args') or [])
    if ctor in _AIDL_FIX_SIZE_CTORS:
        _refuse_aidl_fix_size(ctor, skipped)
        return
    if ctor == 'Higher':
        _refuse_higher(skipped)
        return
    if ctor == 'Lower':
        _refuse_lower(skipped)
        return
    if ctor == 'FurtherForward':
        _refuse_further_forward(skipped)
        return
    if ctor == 'FurtherBackward':
        _refuse_further_backward(skipped)
        return
    if ctor == 'ForwardOf':
        _refuse_forward_of(skipped)
        return
    if ctor == 'BackwardOf':
        _refuse_backward_of(skipped)
        return
    if ctor == 'Parallel':
        _refuse_assembly_parallel(skipped)
        return
    if ctor == 'Perpendicular':
        _refuse_assembly_perpendicular(skipped)
        return
    if ctor == 'Horizontal':
        _refuse_assembly_horizontal(skipped)
        return
    if ctor == 'Vertical':
        _refuse_assembly_vertical(skipped)
        return
    if ctor == 'Symmetric':
        _refuse_assembly_symmetric(skipped)
        return
    if ctor == 'Tangent':
        _refuse_assembly_tangent(skipped)
        return
    if ctor == 'Diameter':
        _refuse_assembly_diameter(skipped)
        return
    if ctor == 'Length':
        _refuse_assembly_length(skipped)
        return
    if ctor == 'Equal':
        _refuse_assembly_equal(skipped)
        return
    if ctor == 'EqualLength':
        _refuse_assembly_equal_length(skipped)
        return
    if ctor == 'EqualRadius':
        _refuse_assembly_equal_radius(skipped)
        return
    if ctor == 'EqualAngle':
        _refuse_assembly_equal_angle(skipped)
        return
    if ctor == 'EqualPointLineDistance':
        _refuse_assembly_equal_point_line_distance(skipped)
        return
    if ctor == 'LengthRatio':
        _refuse_assembly_length_ratio(skipped)
        return
    if ctor == 'LengthDifference':
        _refuse_assembly_length_difference(skipped)
        return
    if ctor == 'Equation':
        _refuse_assembly_equation(skipped)
        return
    if ctor == 'HorizontallySymmetric':
        _refuse_assembly_horizontally_symmetric(skipped)
        return
    if ctor == 'VerticallySymmetric':
        _refuse_assembly_vertically_symmetric(skipped)
        return
    if ctor == 'Orthogonal':
        _refuse_assembly_orthogonal(skipped)
        return
    if ctor == 'Coincident':
        _refuse_assembly_coincident(skipped)
        return
    if ctor == 'AtMidpoint':
        _refuse_assembly_at_midpoint(skipped)
        return
    if ctor == 'Angle':
        _refuse_assembly_angle(skipped)
        return
    if ctor == 'Fixed':
        _refuse_assembly_fixed(skipped)
        return
    if ctor == 'Distance':
        _refuse_assembly_distance(skipped)
        return
    if ctor == 'Concentric':
        _refuse_assembly_concentric(skipped)
        return
    if ctor == 'Radius':
        _refuse_assembly_radius(skipped)
        return
    if ctor == 'OnCurve':
        _refuse_assembly_on_curve(skipped)
        return
    if ctor == 'PointOn':
        _refuse_assembly_point_on(skipped)
        return
    if (
        ctor in _SPAN_CONSUME
        or ctor in ('Inside', 'Contains', 'Centered', 'CenteredWith')
        or ctor in _AXIS_CENTERED_CONSUME
        or ctor in _AXIS_INSIDE_CONSUME
    ):
        _apply_assembly_size(assembly, names, ctor, args, skipped)
        return
    spec = _placement_consume_spec(ctor)
    if spec is None:
        if ctor in _COMPOSITIONAL_CTORS:
            skipped.append(
                f'{ctor} is emit-only this slice (no residual; not solved)'
            )
            return
        skipped.append(_unknown_constructor_skip(ctor))
        return
    if len(args) < 2:
        skipped.append(
            f'solve_aidl could not apply {ctor}: need two operands'
        )
        return
    try:
        left_name = _as_name(args[0])
        right_name = _as_name(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')
        return
    if left_name not in names or right_name not in names:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'unknown instance {left_name!r} or {right_name!r}'
        )
        return
    plus_face, minus_face, plus_side = spec
    left_inst = names[left_name]
    right_inst = names[right_name]
    if plus_side == 'right':
        entity_a = right_inst.face(plus_face)
        entity_b = left_inst.face(minus_face)
    else:
        entity_a = left_inst.face(plus_face)
        entity_b = right_inst.face(minus_face)
    gap, ok = _optional_ctor_length(ctor, args, skipped, kind='placement')
    if not ok:
        return
    name = f'aidl_{ctor}_{left_name}_{right_name}'
    if gap is None:
        assembly.mate_coincident(entity_a, entity_b, name=name)
        return
    assembly.mate_distance(entity_a, entity_b, distance=gap, name=name)


def _placement_gap_quantity(ctor: str, args: list, skipped: list[str]):
    """Authored third-arg Quantity, or None for flush.

    A missing third argument is flush — the gap is never invented.
    A present argument that is not a length Quantity is refused.
    """
    return _optional_ctor_length(ctor, args, skipped, kind='placement')


def _optional_ctor_length(ctor: str, args: list, skipped: list[str],
                          *, kind: str):
    """Authored third-arg Quantity, or None when the ctor is two-arg.

    A missing third argument is flush — the gap is never invented.
    A present argument that is not a length Quantity is refused.
    """
    if len(args) < 3:
        return None, True
    if len(args) > 3:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'{kind} takes two operands and an optional length'
        )
        return None, False
    try:
        value = _eval_aidl_expr(args[2])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')
        return None, False
    units = getattr(value, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            f'solve_aidl could not apply {ctor}: '
            f'third argument must be a length Quantity '
            f'(e.g. 0.375 * inch); the gap is not invented'
        )
        return None, False
    return value, True


def _solve_reconstructed_assembly(assembly, skipped, config):
    """Run ``solve_assembly`` and wrap a ``SolveResult`` with translations."""
    from kenforma.assembly.solver import solve_assembly
    from kenforma.solver.config import SolveResult, SolveStatus

    kwargs = {}
    if config is not None:
        kwargs['tol'] = getattr(config, 'tol', 1e-8)
        kwargs['max_iter'] = getattr(config, 'max_iter', 500)
    mate = solve_assembly(assembly, **kwargs)
    translations = {
        inst.name: (
            float(inst.transform[0, 3]),
            float(inst.transform[1, 3]),
            float(inst.transform[2, 3]),
        )
        for inst in assembly.instances
    }
    result = SolveResult(
        status=(SolveStatus.CONVERGED if mate.converged
                else SolveStatus.MAX_ITER),
        converged=mate.converged,
        residual=mate.residual,
        iterations=mate.n_iter,
        solve_time=mate.solve_time_ms / 1000.0,
        dof_before=6 * mate.n_free_instances,
        dof_after=max(0, 6 * mate.n_free_instances - mate.n_constraints),
        n_constraints=mate.n_constraints,
        n_reduced=0,
        translations=translations,
        warnings=list(skipped),
        warm_start=mate.warm_start,
    )
    return result


def _solve_solid_shape(shape: dict, config):
    """ConstraintSolver on a parsed Solid node."""
    from kenforma.solver.solver import ConstraintSolver

    sketch, skipped = _sketch_from_shape(shape)
    result = ConstraintSolver(config).solve(sketch)
    if skipped:
        result.warnings.extend(skipped)
    return result


def _solve_drawing_shape(shape: dict, config, source=None):
    """Walk Drawing children through Solid / Hole / Assembly / Drawing consume.

    Drawing-root Hole flattens through the Solid sketch path so
    authored ``Diameter`` can consume when the residual matches
    (unary circle; value is 2r). An empty Drawing-root Hole
    still skips — there is no residual to consume, and a fake
    bore / tapped / cbore / csk Diameter is not invented.
    Assembly-child Hole stays skipped (not a mate).
    """
    kind = shape.get('kind') or 'Drawing'
    if kind != 'Drawing':
        raise ValueError(
            f'solve_aidl drawing slice consumes Drawing programs, not {kind}'
        )
    skipped: list[str] = []
    _refuse_fix_size_constraints(shape.get('constraints'), skipped)
    child_results: list[tuple[str, object]] = []
    for child in shape.get('children') or []:
        child_kind = child.get('kind')
        name = child.get('name') or ''
        ident = child.get('ident') or name
        if child_kind == 'Solid':
            child_results.append((ident, _solve_solid_shape(child, config)))
            continue
        if child_kind == 'Hole':
            if _drawing_root_hole_has_residual(child):
                child_results.append((ident, _solve_solid_shape(child, config)))
            else:
                skipped.append(
                    f'solve_aidl drawing slice skips {child_kind} child '
                    f'{name!r}'
                )
            continue
        if child_kind == 'Assembly':
            assembly, child_skipped = _assembly_from_shape(
                child, _drawing_assembly_source(source),
            )
            child_results.append((
                ident,
                _solve_reconstructed_assembly(assembly, child_skipped, config),
            ))
            continue
        if child_kind == 'Drawing':
            child_results.append((
                ident, _solve_drawing_shape(child, config, source=None),
            ))
            continue
        skipped.append(
            f'solve_aidl drawing slice skips {child_kind} child {name!r}'
        )
    return _combine_drawing_results(child_results, skipped)


def _drawing_root_hole_has_residual(node: dict) -> bool:
    """Drawing-root Hole consume only when a sketch residual can match.

    An empty Hole() is not a fake bore / tapped / cbore / csk.
    Nested Structure / Hole children count when they carry
    entities or constraints. Assembly / Drawing children do
    not invent a residual.
    """
    if node.get('entities') or node.get('constraints'):
        return True
    for child in node.get('children') or []:
        if child.get('kind') not in {'Structure', 'Hole'}:
            continue
        if _drawing_root_hole_has_residual(child):
            return True
    return False


def _drawing_assembly_source(source):
    """The Assembly a Drawing object carries, if emit nested one."""
    if source is None:
        return None
    assembly = getattr(source, 'assembly', None)
    if assembly is not None and _is_assembly(assembly):
        return assembly
    return None


def _combine_drawing_results(child_results, skipped):
    """One SolveResult from Drawing children. No sheet residual."""
    from kenforma.solver.config import (
        ConstraintSystemStatus,
        SolveResult,
        SolveStatus,
    )

    if not child_results:
        return SolveResult(
            status=SolveStatus.CONVERGED,
            converged=True,
            residual=0.0,
            iterations=0,
            solve_time=0.0,
            dof_before=0,
            dof_after=0,
            n_constraints=0,
            n_reduced=0,
            warnings=list(skipped),
        )
    if len(child_results) == 1:
        result = child_results[0][1]
        if skipped:
            result.warnings.extend(skipped)
        return result

    results = [item[1] for item in child_results]
    positions = {}
    translations = {}
    _merge_named_maps(
        positions,
        [(name, item.positions) for name, item in child_results
         if item.positions],
    )
    _merge_named_maps(
        translations,
        [(name, item.translations) for name, item in child_results
         if item.translations],
    )
    converged = all(item.converged for item in results)
    if converged:
        status = SolveStatus.CONVERGED
    else:
        status = next(
            (item.status for item in results if not item.converged),
            SolveStatus.MAX_ITER,
        )
    warnings = list(skipped)
    for item in results:
        warnings.extend(item.warnings)
    return SolveResult(
        status=status,
        converged=converged,
        residual=max(item.residual for item in results),
        iterations=sum(item.iterations for item in results),
        solve_time=sum(item.solve_time for item in results),
        dof_before=sum(item.dof_before for item in results),
        dof_after=sum(item.dof_after for item in results),
        n_constraints=sum(item.n_constraints for item in results),
        n_reduced=sum(item.n_reduced for item in results),
        positions=positions,
        translations=translations,
        warnings=warnings,
        system_status=ConstraintSystemStatus.UNKNOWN,
    )


def _merge_named_maps(dest: dict, named_maps: list) -> None:
    """Copy child maps. Prefix keys when more than one child contributes."""
    if len(named_maps) == 1:
        dest.update(named_maps[0][1])
        return
    for ident, mapping in named_maps:
        prefix = ident or 'child'
        for key, value in mapping.items():
            dest[f'{prefix}.{key}'] = value


def _flatten_solid(node: dict, skipped: list[str]) -> tuple[list, list]:
    """Entities and constraints of a Solid, flattening Structure / Hole children.

    Hole children carry the ``Part.hole`` bore / tapped
    tap-drill sketch plus cbore / csk sibling circles.
    Flattening them lets authored Hole-child ``Diameter``
    consume as the unary circle residual (value is the
    bore / tapped tap-drill / cbore / csk) when the
    operand is a circle. Mismatched Hole Diameter refuses
    through the existing Diameter honesty path — OnCurve /
    Radius / Coincident / Length / Fixed / Distance / Equal /
    Angle / Tangent / Concentric / bore Diameter / thread-major
    Diameter are not invented from a mismatched tapped /
    cbore / csk Diameter.     Nested Assembly / Drawing children
    still skip. Drawing-root Hole consume lives
    on the Drawing walk, not here.
    """
    entities = list(node.get('entities') or [])
    constraints = list(node.get('constraints') or [])
    for child in node.get('children') or []:
        kind = child.get('kind')
        if kind not in {'Structure', 'Hole'}:
            skipped.append(
                f'solve_aidl first slice skips {kind} child '
                f'{child.get("name")!r}'
            )
            continue
        child_entities, child_constraints = _flatten_solid(child, skipped)
        entities.extend(child_entities)
        constraints.extend(child_constraints)
    return entities, constraints


def _infer_units(entities: list, constraints: list) -> UnitSystem:
    """Ambient UnitSystem from the first length / angle quantities."""
    length = None
    angle = None
    for text in _quantity_texts(entities, constraints):
        try:
            value = _eval_aidl_expr(text)
        except ValueError:
            continue
        for qty in _walk_values(value):
            units = getattr(qty, 'units', None)
            if units is None:
                continue
            if length is None and units in _LENGTH_UNITS:
                length = units
            elif angle is None and units in _ANGLE_UNITS:
                angle = units
        if length is not None and angle is not None:
            break
    return UnitSystem(length or inch, angle or degree)


def _quantity_texts(entities: list, constraints: list):
    for entity in entities:
        for arg in entity.get('args') or ():
            yield arg
    for constraint in constraints:
        for arg in constraint.get('args') or ():
            yield arg


def _walk_values(value):
    if isinstance(value, tuple):
        for item in value:
            yield from _walk_values(item)
    else:
        yield value


def _add_entities(sketch: Sketch, entities: list, skipped: list[str]) -> dict:
    """Declare points first, then lines, circles, and arcs. Name → entity.

    Authored ``Arc(center, start, end)`` reconstructs as
    ``sk.arc`` when the three operands are points and the
    start / end radii match. Mismatched Arc refuses — do
    not invent Circle / Diameter / Radius / Length /
    OnCurve / Hole Diameter (no AABB invent).
    """
    names: dict = {}
    deferred: list = []
    for entity in entities:
        kind = entity.get('kind')
        if kind == 'Point':
            point = _add_point(sketch, entity)
            names[point.name] = point
        else:
            deferred.append(entity)
    for entity in deferred:
        kind = entity.get('kind')
        name = entity.get('name') or ''
        args = entity.get('args') or []
        if kind == 'Line':
            start_name, end_name = _line_names(args, name)
            line = sketch.line(names[start_name], names[end_name], name=name)
            names[line.name] = line
        elif kind == 'Circle':
            center_name, radius = _circle_args(args, name)
            circle = sketch.circle(
                names[center_name], radius, name=name,
            )
            names[circle.name] = circle
        elif kind == 'Arc':
            arc = _try_add_arc(sketch, names, entity, skipped)
            if arc is not None:
                names[arc.name] = arc
        else:
            raise ValueError(f'solve_aidl: unsupported entity {kind}')
    return names


def _add_point(sketch: Sketch, entity: dict) -> SketchPoint:
    name = entity.get('name') or ''
    args = list(entity.get('args') or [])
    if args:
        first = _eval_aidl_expr(args[0])
        if isinstance(first, str) and not name:
            name = first
            args = args[1:]
        elif isinstance(first, str) and name:
            # Unnamed emit: Point("name", x, y)
            args = args[1:]
    if len(args) == 1:
        xy = _eval_aidl_expr(args[0])
        if not (isinstance(xy, tuple) and len(xy) == 2):
            raise ValueError(f'solve_aidl: Point {name!r} needs (x, y)')
        x, y = xy
    elif len(args) >= 2:
        x = _eval_aidl_expr(args[0])
        y = _eval_aidl_expr(args[1])
    else:
        raise ValueError(f'solve_aidl: Point {name!r} has no coordinates')
    if not name:
        raise ValueError('solve_aidl: Point needs a name')
    return sketch.point(x, y, name=name)


def _line_names(args: list, name: str) -> tuple[str, str]:
    values = [_eval_aidl_expr(arg) for arg in args]
    if values and isinstance(values[0], str) and values[0] == name:
        values = values[1:]
    if len(values) < 2 or not all(isinstance(v, str) for v in values[:2]):
        raise ValueError(f'solve_aidl: Line {name!r} needs two point names')
    return values[0], values[1]


def _circle_args(args: list, name: str):
    values = [_eval_aidl_expr(arg) for arg in args]
    if values and isinstance(values[0], str) and values[0] == name:
        values = values[1:]
    if len(values) < 2 or not isinstance(values[0], str):
        raise ValueError(f'solve_aidl: Circle {name!r} needs centre and radius')
    return values[0], values[1]


def _try_add_arc(sketch: Sketch, names: dict, entity: dict,
                 skipped: list[str]):
    """Reconstruct ``sk.arc`` from authored ``Arc(center, start, end)``.

    Jones et al.; deGravity/aidl. Consume when the three
    operands are points and ``|start−center|`` matches
    ``|end−center|``. Sweep is CCW start→end. Line / circle
    / unary / two-arg / valued / extra-arg Arc refuse —
    Arc is not Circle / Diameter / Radius / Length /
    OnCurve / Hole Diameter (no AABB invent). A mismatched
    start / end radius does not invent a Circle. Coincident
    start / end does not invent a full Circle. Kenforma
    ``SketchArc`` emit stays skipped — named start / end
    points are not invented.
    """
    name = entity.get('name') or ''
    try:
        values = [_eval_aidl_expr(arg) for arg in entity.get('args') or []]
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Arc: {exc}')
        return None
    if values and isinstance(values[0], str) and values[0] == name:
        values = values[1:]
    elif values and isinstance(values[0], str) and not name:
        name = values[0]
        values = values[1:]
    if len(values) < 3:
        skipped.append(_arc_arity_refuse(values, names))
        return None
    if len(values) > 3:
        skipped.append(
            'sketch Arc has no offset '
            '(fourth argument is not invented; no AABB invent)'
        )
        return None
    if any(getattr(value, 'units', None) is not None for value in values):
        skipped.append(
            'sketch Arc valued is not a residual '
            '(no AABB invent)'
        )
        return None
    if not all(isinstance(value, str) for value in values):
        skipped.append(
            'sketch Arc mixed is not a residual '
            '(no AABB invent)'
        )
        return None
    try:
        center = names[values[0]]
        start = names[values[1]]
        end = names[values[2]]
    except KeyError:
        skipped.append(
            'sketch Arc mixed is not a residual '
            '(no AABB invent)'
        )
        return None
    reason = _arc_kind_refuse(center, start, end)
    if reason is not None:
        skipped.append(reason)
        return None
    center = _unwrap(center)
    start = _unwrap(start)
    end = _unwrap(end)
    dxs = start.x - center.x
    dys = start.y - center.y
    dxe = end.x - center.x
    dye = end.y - center.y
    r_start = math.hypot(dxs, dys)
    r_end = math.hypot(dxe, dye)
    if r_start <= _SIZE_EPS_SI:
        skipped.append(
            'sketch Arc zero radius is not a residual '
            '(no AABB invent)'
        )
        return None
    if abs(r_start - r_end) > max(_SIZE_EPS_SI, 1e-9 * max(r_start, r_end)):
        skipped.append(
            'sketch Arc mismatched start/end radius is not a residual '
            '(no AABB invent)'
        )
        return None
    start_ang = math.atan2(dys, dxs)
    end_ang = math.atan2(dye, dxe)
    sweep = end_ang - start_ang
    if sweep <= _SIZE_EPS_SI:
        sweep += 2.0 * math.pi
    if (
        abs(sweep) <= _SIZE_EPS_SI
        or abs(sweep - 2.0 * math.pi) <= 1e-9
    ):
        skipped.append(
            'sketch Arc coincident start/end is not a residual '
            '(no AABB invent)'
        )
        return None
    if not name:
        skipped.append(
            'solve_aidl could not apply Arc: need a name'
        )
        return None
    return sketch.arc(
        center,
        Q_(r_start, meter),
        Q_(start_ang, radian),
        Q_(sweep, radian),
        name=name,
    )


def _arc_arity_refuse(values: list, names: dict) -> str:
    """Unary / two-arg Arc is not Circle / Diameter / Radius / Length."""
    if not values:
        return (
            'solve_aidl could not apply Arc: need center, start, and end'
        )
    first = names.get(values[0]) if isinstance(values[0], str) else None
    entity = _unwrap(first) if first is not None else None
    if isinstance(entity, SketchLine):
        return (
            'sketch Arc on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(entity, SketchCircle):
        return (
            'sketch Arc on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(entity, SketchPoint) and len(values) == 1:
        return (
            'sketch Arc unary is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Arc two-arg is not a residual '
        '(no AABB invent)'
    )


def _arc_kind_refuse(center, start, end) -> Optional[str]:
    """Arc consume only when center / start / end are points."""
    a = _unwrap(center)
    b = _unwrap(start)
    c = _unwrap(end)
    if (
        isinstance(a, SketchPoint)
        and isinstance(b, SketchPoint)
        and isinstance(c, SketchPoint)
    ):
        return None
    if (
        isinstance(a, SketchLine)
        or isinstance(b, SketchLine)
        or isinstance(c, SketchLine)
    ):
        return (
            'sketch Arc on a line is not a residual '
            '(no AABB invent)'
        )
    if (
        isinstance(a, SketchCircle)
        or isinstance(b, SketchCircle)
        or isinstance(c, SketchCircle)
    ):
        return (
            'sketch Arc on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Arc mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_constraint(sketch: Sketch, names: dict, constraint: dict,
                      skipped: list[str]) -> None:
    ctor = constraint.get('ctor') or ''
    args = list(constraint.get('args') or [])
    if ctor in _AIDL_FIX_SIZE_CTORS:
        _refuse_aidl_fix_size(ctor, skipped)
        return
    if ctor == 'Higher':
        _refuse_higher(skipped)
        return
    if ctor == 'Lower':
        _refuse_lower(skipped)
        return
    if ctor == 'FurtherForward':
        _refuse_further_forward(skipped)
        return
    if ctor == 'FurtherBackward':
        _refuse_further_backward(skipped)
        return
    if ctor == 'ForwardOf':
        _refuse_forward_of(skipped)
        return
    if ctor == 'BackwardOf':
        _refuse_backward_of(skipped)
        return
    if ctor == 'InFront':
        _refuse_sketch_infront(skipped)
        return
    if ctor == 'Behind':
        _refuse_sketch_behind(skipped)
        return
    if ctor == 'Below':
        _refuse_sketch_below(skipped)
        return
    if ctor == 'RightOf':
        _refuse_sketch_rightof(skipped)
        return
    if ctor in ABUTTING_PLUS_FAMILY:
        _SKETCH_ABUTTING_PLUS_REFUSE[ctor](skipped)
        return
    if ctor == 'ToTheRightOf':
        _refuse_sketch_to_the_right_of(skipped)
        return
    if ctor == 'FullyRightOf':
        _refuse_sketch_fully_right_of(skipped)
        return
    if ctor == 'ToTheLeftOf':
        _refuse_sketch_to_the_left_of(skipped)
        return
    if ctor == 'FullyLeftOf':
        _refuse_sketch_fully_left_of(skipped)
        return
    if ctor == 'FullyAbove':
        _refuse_sketch_fully_above(skipped)
        return
    if ctor == 'FullyInFront':
        _refuse_sketch_fully_in_front(skipped)
        return
    if ctor == 'FullyBelow':
        _refuse_sketch_fully_below(skipped)
        return
    if ctor == 'FullyBehind':
        _refuse_sketch_fully_behind(skipped)
        return
    if ctor == 'RightAligned':
        _refuse_sketch_right_aligned(skipped)
        return
    if ctor == 'AtRight':
        _refuse_sketch_at_right(skipped)
        return
    if ctor == 'LeftAligned':
        _refuse_sketch_left_aligned(skipped)
        return
    if ctor == 'AtLeft':
        _refuse_sketch_at_left(skipped)
        return
    if ctor == 'TopAligned':
        _refuse_sketch_top_aligned(skipped)
        return
    if ctor == 'AtTop':
        _refuse_sketch_at_top(skipped)
        return
    if ctor == 'BottomAligned':
        _refuse_sketch_bottom_aligned(skipped)
        return
    if ctor == 'AtBottom':
        _refuse_sketch_at_bottom(skipped)
        return
    if ctor == 'FrontAligned':
        _refuse_sketch_front_aligned(skipped)
        return
    if ctor == 'AtFront':
        _refuse_sketch_at_front(skipped)
        return
    if ctor == 'BackAligned':
        _refuse_sketch_back_aligned(skipped)
        return
    if ctor == 'AtBack':
        _refuse_sketch_at_back(skipped)
        return
    if ctor == 'Shorter':
        _refuse_sketch_shorter(skipped)
        return
    if ctor == 'Wider':
        _refuse_sketch_wider(skipped)
        return
    if ctor == 'Narrower':
        _refuse_sketch_narrower(skipped)
        return
    if ctor == 'Deeper':
        _refuse_sketch_deeper(skipped)
        return
    if ctor == 'Shallower':
        _refuse_sketch_shallower(skipped)
        return
    if ctor == 'Contains':
        _refuse_sketch_contains(skipped)
        return
    if ctor == 'HorizontallyCentered':
        _refuse_sketch_horizontally_centered(skipped)
        return
    if ctor == 'HorizontallyAligned':
        _refuse_sketch_horizontally_aligned(skipped)
        return
    if ctor == 'CenteredHorizontally':
        _refuse_sketch_centered_horizontally(skipped)
        return
    if ctor == 'VerticallyCentered':
        _refuse_sketch_vertically_centered(skipped)
        return
    if ctor == 'VerticallyAligned':
        _refuse_sketch_vertically_aligned(skipped)
        return
    if ctor == 'CenteredVertically':
        _refuse_sketch_centered_vertically(skipped)
        return
    if ctor == 'AlignedHorizontally':
        _refuse_sketch_aligned_horizontally(skipped)
        return
    if ctor == 'AlignedVertically':
        _refuse_sketch_aligned_vertically(skipped)
        return
    if ctor == 'AlignedLongitudinally':
        _refuse_sketch_aligned_longitudinally(skipped)
        return
    if ctor == 'CenteredLongitudinally':
        _refuse_sketch_centered_longitudinally(skipped)
        return
    if ctor == 'CenteredWith':
        _refuse_sketch_centered_with(skipped)
        return
    if ctor == 'LongitudinallyCentered':
        _refuse_sketch_longitudinally_centered(skipped)
        return
    if ctor == 'LongitudinallyAligned':
        _refuse_sketch_longitudinally_aligned(skipped)
        return
    if ctor == 'HorizontallyInside':
        _refuse_sketch_horizontally_inside(skipped)
        return
    if ctor == 'VerticallyInside':
        _refuse_sketch_vertically_inside(skipped)
        return
    if ctor == 'LongitudinallyInside':
        _refuse_sketch_longitudinally_inside(skipped)
        return
    if ctor == 'HorizontallyContains':
        _refuse_sketch_horizontally_contains(skipped)
        return
    if ctor == 'VerticallyContains':
        _refuse_sketch_vertically_contains(skipped)
        return
    if ctor == 'LongitudinallyContains':
        _refuse_sketch_longitudinally_contains(skipped)
        return
    if ctor in _COMPOSITIONAL_CTORS and ctor not in _SOLVE_CTORS:
        skipped.append(
            f'{ctor} is emit-only this slice (no residual; not solved)'
        )
        return
    if ctor not in _SOLVE_CTORS:
        skipped.append(_unknown_constructor_skip(ctor))
        return
    try:
        if ctor == 'Length':
            _apply_sketch_length(sketch, names, args, skipped)
        elif ctor == 'Angle':
            _apply_sketch_angle(sketch, names, args, skipped)
        elif ctor == 'Fixed':
            _apply_sketch_fixed(sketch, names, args, skipped)
        elif ctor == 'Distance':
            _apply_sketch_distance(sketch, names, args, skipped)
        elif ctor == 'Concentric':
            _apply_sketch_concentric(sketch, names, args, skipped)
        elif ctor == 'Radius':
            _apply_sketch_radius(sketch, names, args, skipped)
        elif ctor == 'OnCurve':
            _apply_sketch_on_curve(sketch, names, args, skipped)
        elif ctor == 'PointOn':
            _apply_sketch_on_curve(
                sketch, names, args, skipped, ctor='PointOn',
            )
        elif ctor == 'Horizontal':
            _apply_sketch_horizontal(sketch, names, args, skipped)
        elif ctor == 'Vertical':
            _apply_sketch_vertical(sketch, names, args, skipped)
        elif ctor == 'Coincident':
            _apply_sketch_coincident(sketch, names, args, skipped)
        elif ctor == 'Parallel':
            _apply_sketch_parallel(sketch, names, args, skipped)
        elif ctor == 'Perpendicular':
            _apply_sketch_perpendicular(sketch, names, args, skipped)
        elif ctor == 'Equal':
            _apply_sketch_equal(sketch, names, args, skipped)
        elif ctor == 'EqualLength':
            _apply_sketch_equal(
                sketch, names, args, skipped, ctor='EqualLength',
            )
        elif ctor == 'EqualRadius':
            _apply_sketch_equal(
                sketch, names, args, skipped, ctor='EqualRadius',
            )
        elif ctor == 'EqualAngle':
            _apply_sketch_equal_angle(sketch, names, args, skipped)
        elif ctor == 'EqualPointLineDistance':
            _apply_sketch_equal_point_line_distance(
                sketch, names, args, skipped,
            )
        elif ctor == 'LengthRatio':
            _apply_sketch_length_ratio(sketch, names, args, skipped)
        elif ctor == 'LengthDifference':
            _apply_sketch_length_difference(sketch, names, args, skipped)
        elif ctor == 'AtMidpoint':
            _apply_sketch_at_midpoint(sketch, names, args, skipped)
        elif ctor == 'Symmetric':
            _apply_sketch_symmetric(sketch, names, args, skipped)
        elif ctor == 'Tangent':
            _apply_sketch_tangent(sketch, names, args, skipped)
        elif ctor == 'Diameter':
            _apply_sketch_diameter(sketch, names, args, skipped)
        elif ctor == 'Equation':
            _apply_equation(sketch, names, args, skipped)
        elif ctor == 'HorizontallySymmetric':
            _apply_sketch_horizontally_symmetric(sketch, names, args, skipped)
        elif ctor == 'VerticallySymmetric':
            _apply_sketch_vertically_symmetric(sketch, names, args, skipped)
        elif ctor == 'Orthogonal':
            _apply_sketch_orthogonal(sketch, names, args, skipped)
        elif ctor == 'Above':
            _apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.above,
            )
        elif ctor == 'LeftOf':
            _apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.left_of,
            )
        elif ctor == 'Taller':
            _apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.taller,
            )
        elif ctor == 'Inside':
            _apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.inside,
            )
        elif ctor == 'Centered':
            _apply_sketch_compositional(
                sketch, names, args, skipped,
                ctor, sketch.centered,
            )
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        skipped.append(f'solve_aidl could not apply {ctor}: {exc}')


#: Sketch hinges that consume an optional authored length.
#: Above / LeftOf = min-gap. Taller / Inside = size-delta / clearance.
#: Centered stays two-arg (AIDL midplane equality; no size).
_SKETCH_MIN_GAP_CTORS = frozenset({'Above', 'LeftOf', 'Taller', 'Inside'})


def _apply_sketch_compositional(sketch: Sketch, names: dict, args: list,
                                skipped: list[str], ctor: str, method) -> None:
    """Two-operand sketch hinge / equality.

    Above / LeftOf accept an optional authored length as a
    min-gap. Taller / Inside accept an optional authored length
    as a min size-delta / nest clearance. Two-arg stays the
    flush hinge — the length is never invented. Centered
    refuses a third argument (AIDL planar equality, no size).
    Mixed / line-circle Above / LeftOf, mixed / point Taller,
    line-line Inside, and mixed / point Centered refuse when
    the geometry kinds do not match a residual (no AABB invent).
    """
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    reason = _sketch_kind_refuse(ctor, left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) < 3:
        sketch.constrain(method(left, right))
        return
    if ctor not in _SKETCH_MIN_GAP_CTORS:
        skipped.append(
            f'sketch {ctor} has no size-distance '
            f'(third argument is not invented)'
        )
        return
    kind = {
        'Above': 'sketch min-gap',
        'LeftOf': 'sketch min-gap',
        'Taller': 'sketch size-delta',
        'Inside': 'sketch clearance',
    }.get(ctor, 'sketch length')
    gap, ok = _optional_ctor_length(ctor, args, skipped, kind=kind)
    if not ok:
        return
    if gap is None:
        sketch.constrain(method(left, right))
        return
    sketch.constrain(method(left, right, gap))


def _apply_sketch_parallel(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """Two-line Parallel residual, or honest refuse.

    Construction wrappers unwrap. Mixed / point / circle Parallel
    is not a residual — do not invent AABB. A third argument is
    refused (Parallel has no offset).
    """
    if len(args) < 2:
        skipped.append(
            'solve_aidl could not apply Parallel: need two operands'
        )
        return
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    reason = _sketch_kind_refuse('Parallel', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Parallel has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.parallel(left, right))


def _apply_sketch_perpendicular(sketch: Sketch, names: dict, args: list,
                                skipped: list[str]) -> None:
    """Two-line Perpendicular residual, or honest refuse.

    Construction wrappers unwrap. Mixed / point / circle Perpendicular
    is not a residual — do not invent AABB. A third argument is
    refused (Perpendicular has no offset).
    """
    if len(args) < 2:
        skipped.append(
            'solve_aidl could not apply Perpendicular: need two operands'
        )
        return
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    reason = _sketch_kind_refuse('Perpendicular', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Perpendicular has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.perpendicular(left, right))


def _apply_sketch_horizontal(sketch: Sketch, names: dict, args: list,
                             skipped: list[str]) -> None:
    """One-line Horizontal residual, or honest refuse.

    Construction wrappers unwrap. Point / circle / mixed Horizontal
    is not a residual — do not invent AABB. A second argument is
    refused (Horizontal has no offset and is not Vertical).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Horizontal: need one operand'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 2:
        extra = None
        try:
            extra = names[_as_name(args[1])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(_sketch_horizontal_extra_refuse(entity, extra))
            return
        skipped.append(
            'sketch Horizontal has no offset '
            '(second argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_horizontal_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.horizontal(entity))


def _is_line_pair(a, b) -> bool:
    return isinstance(a, SketchLine) and isinstance(b, SketchLine)


def _is_circle_pair(a, b) -> bool:
    return isinstance(a, SketchCircle) and isinstance(b, SketchCircle)


def _is_circle_like_pair(a, b) -> bool:
    kinds = (SketchCircle, SketchArc)
    return isinstance(a, kinds) and isinstance(b, kinds)


def _is_point_pair(a, b) -> bool:
    return isinstance(a, SketchPoint) and isinstance(b, SketchPoint)


def _is_line_circle_pair(a, b) -> bool:
    return (
        (isinstance(a, SketchLine) and isinstance(b, SketchCircle))
        or (isinstance(a, SketchCircle) and isinstance(b, SketchLine))
    )


def _is_point_curve_pair(a, b) -> bool:
    """Point on a line, circle, or reconstructed Arc."""
    curves = (SketchLine, SketchCircle, SketchArc)
    return (
        (isinstance(a, SketchPoint) and isinstance(b, curves))
        or (isinstance(b, SketchPoint) and isinstance(a, curves))
    )


def _is_point_line_pair(a, b) -> bool:
    return (
        (isinstance(a, SketchPoint) and isinstance(b, SketchLine))
        or (isinstance(b, SketchPoint) and isinstance(a, SketchLine))
    )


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


def _sketch_horizontal_kind_refuse(entity) -> Optional[str]:
    """Unary Horizontal consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchPoint):
        return (
            'sketch Horizontal on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Horizontal on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Horizontal mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_horizontal_extra_refuse(left, right) -> str:
    """Two-operand Horizontal is not the one-line residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if isinstance(a, SketchLine) and isinstance(b, SketchLine):
        return (
            'sketch Horizontal on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Horizontal mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Horizontal mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Horizontal mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_vertical(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """One-line Vertical residual, or honest refuse.

    Construction wrappers unwrap. Point / circle / mixed Vertical
    is not a residual — do not invent AABB. A second argument is
    refused (Vertical has no offset and is not Symmetric).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Vertical: need one operand'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 2:
        extra = None
        try:
            extra = names[_as_name(args[1])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(_sketch_vertical_extra_refuse(entity, extra))
            return
        skipped.append(
            'sketch Vertical has no offset '
            '(second argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_vertical_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.vertical(entity))


def _sketch_vertical_kind_refuse(entity) -> Optional[str]:
    """Unary Vertical consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchPoint):
        return (
            'sketch Vertical on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Vertical on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Vertical mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_vertical_extra_refuse(left, right) -> str:
    """Two-operand Vertical is not the one-line residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if isinstance(a, SketchLine) and isinstance(b, SketchLine):
        return (
            'sketch Vertical on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Vertical mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Vertical mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Vertical mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_symmetric(sketch: Sketch, names: dict, args: list,
                            skipped: list[str]) -> None:
    """Two-point Symmetric residual about a line, or honest refuse.

    Construction wrappers unwrap. Mixed / line / circle Symmetric
    is not a residual — do not invent AABB. A fourth argument is
    refused (Symmetric has no offset and is not Tangent). Unary
    Symmetric is not Vertical.
    """
    if len(args) < 3:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Symmetric: need three operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_symmetric_unary_refuse(entities[0]))
            return
        if len(entities) == 2:
            skipped.append(
                _sketch_symmetric_two_arg_refuse(entities[0], entities[1])
            )
            return
        skipped.append(
            'solve_aidl could not apply Symmetric: need three operands'
        )
        return
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    about = names[_as_name(args[2])]
    reason = _sketch_symmetric_kind_refuse(left, right, about)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 4:
        skipped.append(
            'sketch Symmetric has no offset '
            '(fourth argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.symmetric(left, right, about))


def _sketch_symmetric_kind_refuse(left, right, about) -> Optional[str]:
    """Three-operand Symmetric consume only for two points about a line."""
    a = _unwrap(left)
    b = _unwrap(right)
    axis = _unwrap(about)
    if (
        isinstance(a, SketchPoint)
        and isinstance(b, SketchPoint)
        and isinstance(axis, SketchLine)
    ):
        return None
    if _is_line_circle_pair(a, b):
        return (
            'sketch Symmetric mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Symmetric on lines is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Symmetric on circles is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) and isinstance(b, SketchPoint):
        if isinstance(axis, SketchCircle):
            return (
                'sketch Symmetric about a circle is not a residual '
                '(no AABB invent)'
            )
        if isinstance(axis, SketchPoint):
            return (
                'sketch Symmetric about a point is not a residual '
                '(no AABB invent)'
            )
        return (
            'sketch Symmetric mixed is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Symmetric mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Symmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_symmetric_unary_refuse(entity) -> str:
    """One-operand Symmetric is not Vertical and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Symmetric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Symmetric on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Symmetric on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Symmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_symmetric_two_arg_refuse(left, right) -> str:
    """Two-operand Symmetric is not Tangent and not a residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_point_pair(a, b):
        return (
            'sketch Symmetric needs an about-line '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Symmetric on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Symmetric mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Symmetric mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Symmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_tangent(sketch: Sketch, names: dict, args: list,
                          skipped: list[str]) -> None:
    """Circle–line or circle–circle Tangent residual, or honest refuse.

    Construction wrappers unwrap. Mixed / point / line Tangent
    is not a residual — do not invent AABB. A third argument is
    refused (Tangent has no offset and is not Symmetric).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Tangent: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_tangent_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply Tangent: need two operands'
        )
        return
    left = names[_as_name(args[0])]
    right = names[_as_name(args[1])]
    reason = _sketch_kind_refuse('Tangent', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Tangent has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.tangent(left, right))


def _sketch_tangent_unary_refuse(entity) -> str:
    """One-operand Tangent is not Diameter and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return (
            'sketch Tangent on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Tangent on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Tangent on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Tangent mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_diameter(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """Unary circle Diameter residual (value is 2r), or honest refuse.

    Construction wrappers unwrap. Line / point / mixed Diameter
    is not a residual — do not invent AABB. Diameter on a line
    is not Length. Two-entity Diameter is not Tangent. A third
    argument is refused (Diameter has no offset and is not
    Symmetric). Hole-child bore / tapped tap-drill /
    cbore / csk Diameter share this residual — a
    mismatched tapped / pocket Diameter does not invent
    bore Diameter, thread-major Diameter, or OnCurve /
    Radius / Coincident / Length / Fixed / Distance /
    Equal / Angle / Tangent / Concentric.
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Diameter: need a circle and a span'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 3:
        skipped.append(
            'sketch Diameter has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(args) < 2:
        skipped.append(_sketch_diameter_unary_refuse(entity))
        return
    extra = None
    try:
        extra = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        extra = None
    if extra is not None:
        skipped.append(_sketch_diameter_two_arg_refuse(entity, extra))
        return
    reason = _sketch_diameter_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    try:
        span = _eval_aidl_expr(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Diameter: {exc}')
        return
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Diameter: '
            'second argument must be a length Quantity '
            '(e.g. 4.0 * inch); the span is not invented'
        )
        return
    sketch.constrain(sketch.radius(entity) == span / 2)


def _sketch_diameter_kind_refuse(entity) -> Optional[str]:
    """Unary Diameter consume only when the operand is a circle."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return None
    if isinstance(a, SketchLine):
        return (
            'sketch Diameter on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Diameter on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Diameter mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_diameter_unary_refuse(entity) -> str:
    """One-operand Diameter is not Tangent and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return (
            'sketch Diameter on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Diameter on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Diameter on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Diameter mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_diameter_two_arg_refuse(left, right) -> str:
    """Two-entity Diameter is not Tangent and not a residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_line_circle_pair(a, b):
        return (
            'sketch Diameter mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Diameter on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Diameter on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_point_pair(a, b):
        return (
            'sketch Diameter on points is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Diameter mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Diameter mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_length(sketch: Sketch, names: dict, args: list,
                         skipped: list[str]) -> None:
    """Unary line Length residual (value is the span), or honest refuse.

    Construction wrappers unwrap. Circle / point / mixed Length
    is not a residual — do not invent AABB. Length on a circle
    is not Diameter. Two-entity Length is not Tangent. A third
    argument is refused (Length has no offset and is not Equal).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Length: need a line and a span'
        )
        return
    entity = names[_as_name(args[0])]
    if len(args) >= 3:
        skipped.append(
            'sketch Length has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(args) < 2:
        skipped.append(_sketch_length_unary_refuse(entity))
        return
    extra = None
    try:
        extra = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        extra = None
    if extra is not None:
        skipped.append(_sketch_length_two_arg_refuse(entity, extra))
        return
    reason = _sketch_length_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    try:
        span = _eval_aidl_expr(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Length: {exc}')
        return
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Length: '
            'second argument must be a length Quantity '
            '(e.g. 5.0 * inch); the span is not invented'
        )
        return
    sketch.constrain(sketch.length(entity) == span)


def _sketch_length_kind_refuse(entity) -> Optional[str]:
    """Unary Length consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchCircle):
        return (
            'sketch Length on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Length on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Length mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_length_unary_refuse(entity) -> str:
    """One-operand Length is not Diameter and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Length on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Length on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Length on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Length mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_length_two_arg_refuse(left, right) -> str:
    """Two-entity Length is not Tangent / Equal and not a residual."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_line_circle_pair(a, b):
        return (
            'sketch Length mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Length on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Length on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_point_pair(a, b):
        return (
            'sketch Length on points is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Length mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Length mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_equal(sketch: Sketch, names: dict, args: list,
                        skipped: list[str], ctor: str = 'Equal') -> None:
    """Two-line Equal / EqualLength or two-circle EqualRadius, or refuse.

    Construction wrappers unwrap. Authored ``EqualLength``
    (deGravity/aidl) is ``sk.equal`` when both operands are
    lines. Mixed / point / circle / line–arc EqualLength
    is not a residual — do not invent AABB, circumference-
    as-length, Diameter, Tangent, Radius, or Hole
    Diameter. Unary EqualLength is not Length. Authored
    ``EqualRadius`` is ``sk.equal`` when both operands are
    circles or arcs. Line–line / line–circle / line–arc /
    point EqualRadius is not a residual — do not invent
    EqualLength, Length, Diameter, Tangent, Radius, or
    Hole Diameter. Unary EqualRadius is not Radius /
    Diameter. A third argument is refused (EqualLength /
    EqualRadius have no offset and are not Length /
    Radius). AIDL emit stays ``Equal``.
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    f'solve_aidl could not apply {ctor}: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_equal_unary_refuse(ctor, entities[0]))
            return
        skipped.append(
            f'solve_aidl could not apply {ctor}: need two operands'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            f'sketch {ctor} mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(ctor, left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            f'sketch {ctor} has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.equal(left, right))


def _sketch_equal_unary_refuse(ctor: str, entity) -> str:
    """One-operand Equal / EqualLength / EqualRadius is not Length / Diameter."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            f'sketch {ctor} on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            f'sketch {ctor} on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            f'sketch {ctor} on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            f'sketch {ctor} on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        f'sketch {ctor} mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_equal_angle(sketch: Sketch, names: dict, args: list,
                              skipped: list[str]) -> None:
    """Four-line EqualAngle residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``EqualAngle(A1, B1, A2, B2)`` (deGravity/aidl) is
    ``sk.equal_angle`` when all four operands are lines.
    Two-line / point / circle / mixed / unary / valued
    EqualAngle is not a residual — do not invent Angle,
    Equal, EqualLength, EqualRadius, Parallel, Length,
    Diameter, or Hole Diameter. A two-line pair does
    not invent a numeric Angle. Six-point / eight-point
    forms refuse — unnamed lines are not invented. A
    fifth argument is refused (EqualAngle has no offset
    and is not Angle). AIDL emit stays ``Angle``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_angle_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'sketch EqualAngle mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_angle_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply EqualAngle: need four line operands'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'EqualAngle', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch EqualAngle mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch EqualAngle has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(entities) > 4:
        if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
            skipped.append(
                'sketch EqualAngle on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch EqualAngle has no offset '
            '(fifth argument is not invented; no AABB invent)'
        )
        return
    unwrapped = [_unwrap(entity) for entity in entities]
    if all(isinstance(entity, SketchLine) for entity in unwrapped):
        sketch.constrain(sketch.equal_angle(*entities))
        return
    skipped.append(_sketch_equal_angle_four_refuse(unwrapped))


def _sketch_equal_angle_unary_refuse(entity) -> str:
    """One-operand EqualAngle is not Angle / Length / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch EqualAngle on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch EqualAngle on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch EqualAngle on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch EqualAngle on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualAngle mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_equal_angle_four_refuse(entities) -> str:
    """Four-operand EqualAngle consume only when all four are lines."""
    if all(isinstance(entity, SketchPoint) for entity in entities):
        return (
            'sketch EqualAngle on points is not a residual '
            '(no AABB invent)'
        )
    if all(
        isinstance(entity, (SketchCircle, SketchArc)) for entity in entities
    ):
        return (
            'sketch EqualAngle on circles is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualAngle mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_equal_point_line_distance(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two point–line EqualPointLineDistance residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``EqualPointLineDistance(P1, L1, P2, L2)`` (deGravity/aidl)
    is ``sk.equal_point_line_distance`` when the operands
    are point, line, point, line. Two-arg / two-line /
    point / circle / mixed / unary / valued
    EqualPointLineDistance is not a residual — do not
    invent Distance, OnCurve, Equal, EqualLength,
    EqualRadius, EqualAngle, Length, Diameter, or Hole
    Diameter. A two-arg point–line pair does not invent
    Distance or OnCurve. Six-point forms refuse —
    unnamed lines are not invented. A fifth argument
    is refused (EqualPointLineDistance has no offset
    and is not Distance). AIDL emit stays
    ``Equation(Distance)``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_point_line_distance_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'sketch EqualPointLineDistance mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_equal_point_line_distance_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply EqualPointLineDistance: '
            'need two point-line pairs'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'EqualPointLineDistance', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch EqualPointLineDistance mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch EqualPointLineDistance has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(entities) > 4:
        if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
            skipped.append(
                'sketch EqualPointLineDistance on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch EqualPointLineDistance has no offset '
            '(fifth argument is not invented; no AABB invent)'
        )
        return
    unwrapped = [_unwrap(entity) for entity in entities]
    if _is_equal_point_line_distance_operands(unwrapped):
        sketch.constrain(sketch.equal_point_line_distance(*entities))
        return
    skipped.append(_sketch_equal_point_line_distance_four_refuse(unwrapped))


def _is_equal_point_line_distance_operands(entities) -> bool:
    """Exact AIDL order: point, line, point, line."""
    return (
        len(entities) == 4
        and isinstance(entities[0], SketchPoint)
        and isinstance(entities[1], SketchLine)
        and isinstance(entities[2], SketchPoint)
        and isinstance(entities[3], SketchLine)
    )


def _sketch_equal_point_line_distance_unary_refuse(entity) -> str:
    """One-operand EqualPointLineDistance is not Distance / Length / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch EqualPointLineDistance on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch EqualPointLineDistance on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch EqualPointLineDistance on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch EqualPointLineDistance on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualPointLineDistance mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_equal_point_line_distance_four_refuse(entities) -> str:
    """Four-operand consume only for point, line, point, line."""
    if all(isinstance(entity, SketchPoint) for entity in entities):
        return (
            'sketch EqualPointLineDistance on points is not a residual '
            '(no AABB invent)'
        )
    if all(isinstance(entity, SketchLine) for entity in entities):
        return (
            'sketch EqualPointLineDistance on lines is not a residual '
            '(no AABB invent)'
        )
    if all(
        isinstance(entity, (SketchCircle, SketchArc)) for entity in entities
    ):
        return (
            'sketch EqualPointLineDistance on circles is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch EqualPointLineDistance mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_length_ratio(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-line LengthRatio residual (unitless ratio), or honest refuse.

    Construction wrappers unwrap. Authored
    ``LengthRatio(L1, L2, ratio)`` (deGravity/aidl) is
    ``sk.length_ratio`` when both operands are lines and
    ratio is a positive unitless number. The length of
    L2 is ratio times the length of L1. Two-line
    without ratio / point / circle / mixed / unary /
    valued-length LengthRatio is not a residual — do
    not invent Equal, EqualLength, Length, Diameter,
    Distance, EqualRadius, EqualAngle, or Hole
    Diameter. A two-line pair does not invent Equal
    or EqualLength. Four-point forms refuse —
    unnamed lines are not invented. A fourth
    argument is refused (LengthRatio has no offset
    and is not Length). A length Quantity is not a
    ratio (LengthRatio is not Length). AIDL emit
    stays ``Equal`` / ``Length``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(_sketch_length_ratio_unary_refuse(entities[0]))
            return
        if len(entities) == 2 and len(extras) == 1:
            unwrapped = [_unwrap(entity) for entity in entities]
            if not _is_line_pair(unwrapped[0], unwrapped[1]):
                skipped.append(
                    _sketch_kind_refuse(
                        'LengthRatio', entities[0], entities[1],
                    ) or (
                        'sketch LengthRatio mixed is not a residual '
                        '(no AABB invent)'
                    )
                )
                return
            try:
                ratio = _eval_aidl_expr(extras[0])
            except ValueError:
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            if getattr(ratio, 'units', None) is not None:
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            try:
                ratio_f = float(ratio)
            except (TypeError, ValueError):
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            if not math.isfinite(ratio_f) or ratio_f <= 0.0:
                skipped.append(
                    'sketch LengthRatio mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            sketch.constrain(
                sketch.length_ratio(entities[0], entities[1], ratio_f)
            )
            return
        if len(entities) >= 4 and all(
            isinstance(_unwrap(entity), SketchPoint) for entity in entities
        ):
            skipped.append(
                'sketch LengthRatio on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch LengthRatio has no offset '
            '(fourth argument is not invented; no AABB invent)'
            if len(entities) >= 2 else
            'sketch LengthRatio mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(_sketch_length_ratio_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply LengthRatio: '
            'need two lines and a ratio'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'LengthRatio', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch LengthRatio mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch LengthRatio has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
        skipped.append(
            'sketch LengthRatio on points is not a residual '
            '(no AABB invent)'
        )
        return
    skipped.append(
        'sketch LengthRatio has no offset '
        '(fourth argument is not invented; no AABB invent)'
    )


def _apply_sketch_length_difference(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-line LengthDifference residual (length Quantity), or honest refuse.

    Construction wrappers unwrap. Authored
    ``LengthDifference(L1, L2, difference)`` (deGravity/aidl)
    is ``sk.length_difference`` when both operands are
    lines and difference is a nonzero length Quantity.
    The length of L1 minus the length of L2 is that
    difference. Two-line without difference / point /
    circle / mixed / unary / unitless / four-point /
    zero-difference LengthDifference is not a residual
    — do not invent Equal, EqualLength, Length,
    LengthRatio, Diameter, Distance, EqualRadius,
    EqualAngle, Orthogonal, or Hole Diameter. A
    two-line pair does not invent Equal or
    EqualLength. Four-point forms refuse — unnamed
    lines are not invented. A fourth argument is
    refused (LengthDifference has no offset and is
    not Length). A unitless number is not a
    difference (LengthDifference is not LengthRatio).
    A zero difference is not Equal. AIDL emit stays
    ``Equal`` / ``Length``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(_sketch_length_difference_unary_refuse(entities[0]))
            return
        if len(entities) == 2 and len(extras) == 1:
            unwrapped = [_unwrap(entity) for entity in entities]
            if not _is_line_pair(unwrapped[0], unwrapped[1]):
                skipped.append(
                    _sketch_kind_refuse(
                        'LengthDifference', entities[0], entities[1],
                    ) or (
                        'sketch LengthDifference mixed is not a residual '
                        '(no AABB invent)'
                    )
                )
                return
            try:
                difference = _eval_aidl_expr(extras[0])
            except ValueError:
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            units = getattr(difference, 'units', None)
            if units not in _LENGTH_UNITS:
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            try:
                delta = float(difference.to(meter).magnitude)
            except (TypeError, ValueError, AttributeError):
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            if not math.isfinite(delta) or delta == 0.0:
                skipped.append(
                    'sketch LengthDifference mixed is not a residual '
                    '(no AABB invent)'
                )
                return
            sketch.constrain(
                sketch.length_difference(
                    entities[0], entities[1], difference,
                )
            )
            return
        if len(entities) >= 4 and all(
            isinstance(_unwrap(entity), SketchPoint) for entity in entities
        ):
            skipped.append(
                'sketch LengthDifference on points is not a residual '
                '(no AABB invent)'
            )
            return
        skipped.append(
            'sketch LengthDifference has no offset '
            '(fourth argument is not invented; no AABB invent)'
            if len(entities) >= 2 else
            'sketch LengthDifference mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(_sketch_length_difference_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply LengthDifference: '
            'need two lines and a difference'
        )
        return
    if len(entities) == 2:
        reason = _sketch_kind_refuse(
            'LengthDifference', entities[0], entities[1],
        )
        skipped.append(
            reason or (
                'sketch LengthDifference mixed is not a residual '
                '(no AABB invent)'
            )
        )
        return
    if len(entities) == 3:
        skipped.append(
            'sketch LengthDifference has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if all(isinstance(_unwrap(entity), SketchPoint) for entity in entities):
        skipped.append(
            'sketch LengthDifference on points is not a residual '
            '(no AABB invent)'
        )
        return
    skipped.append(
        'sketch LengthDifference has no offset '
        '(fourth argument is not invented; no AABB invent)'
    )


def _sketch_length_difference_unary_refuse(entity) -> str:
    """One-operand LengthDifference is not Length / Diameter / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch LengthDifference on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch LengthDifference on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch LengthDifference on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch LengthDifference on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch LengthDifference mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_length_ratio_unary_refuse(entity) -> str:
    """One-operand LengthRatio is not Length / Diameter / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch LengthRatio on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch LengthRatio on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch LengthRatio on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch LengthRatio on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch LengthRatio mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_angle(sketch: Sketch, names: dict, args: list,
                         skipped: list[str]) -> None:
    """Unary heading or two-line Angle residual, or honest refuse.

    Construction wrappers unwrap. ``Angle(L, theta)`` is heading
    from +X (``dy·cosθ − dx·sinθ``). ``Angle(L1, L2, theta)`` is
    the signed angle from L1 to L2. Point / circle Angle is not
    a residual — do not invent AABB. Angle on points is not
    Coincident. Point–line Angle is not AtMidpoint. Two-line
    Angle without a value is not Equal. Unary Angle without a
    value is not Length. A length Quantity is not Length. A
    fourth argument is refused (Angle has no offset and is
    not Equal / Length).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Angle: need a line and a value'
        )
        return
    try:
        first = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Angle mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) == 1:
        skipped.append(_sketch_angle_unary_refuse(first))
        return
    second_entity = None
    try:
        second_entity = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        second_entity = None
    if second_entity is not None:
        reason = _sketch_kind_refuse('Angle', first, second_entity)
        if reason is not None:
            skipped.append(reason)
            return
        if len(args) < 3:
            skipped.append(
                'sketch Angle on lines is not a residual '
                '(no AABB invent)'
            )
            return
        if len(args) >= 4:
            skipped.append(
                'sketch Angle has no offset '
                '(fourth argument is not invented; no AABB invent)'
            )
            return
        extra = None
        try:
            extra = names[_as_name(args[2])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(
                'sketch Angle has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        theta = _sketch_angle_theta(args[2], skipped, which='third')
        if theta is None:
            return
        sketch.constrain(sketch.angle(first, second_entity) == theta)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Angle has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_angle_kind_refuse(first)
    if reason is not None:
        skipped.append(reason)
        return
    theta = _sketch_angle_theta(args[1], skipped, which='second')
    if theta is None:
        return
    sketch.constrain(sketch.angle(first) == theta)


def _sketch_angle_theta(text: str, skipped: list[str], *, which: str):
    """Parse an authored angle Quantity, or honest-refuse a span invent."""
    try:
        theta = _eval_aidl_expr(text)
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Angle: {exc}')
        return None
    units = getattr(theta, 'units', None)
    if units not in _ANGLE_UNITS:
        skipped.append(
            f'solve_aidl could not apply Angle: '
            f'{which} argument must be an angle Quantity '
            f'(e.g. 30.0 * degree); no AABB invent'
        )
        return None
    return theta


def _sketch_angle_kind_refuse(entity) -> Optional[str]:
    """Unary Angle consume only when the operand is a line."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return None
    if isinstance(a, SketchCircle):
        return (
            'sketch Angle on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Angle on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Angle mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_angle_unary_refuse(entity) -> str:
    """One-operand Angle is not Length / AtMidpoint and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Angle on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Angle on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Angle on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Angle mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_fixed(sketch: Sketch, names: dict, args: list,
                        skipped: list[str]) -> None:
    """Unary point Fixed residual, or honest refuse.

    Construction wrappers unwrap. ``Fixed(P)`` is
    ``sk.fixed_point`` (``px − x0``, ``py − y0``). Line /
    circle Fixed is not a residual — do not invent AABB.
    Fixed on a line is not Length / Angle. Fixed on a
    circle is not Diameter. Two-point Fixed is not
    Coincident. Point–line Fixed is not AtMidpoint.
    Two-line Fixed is not Equal / Angle. A second
    argument is refused (Fixed has no offset and is not
    Coincident / Length / Equal / Angle / AtMidpoint).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Fixed: need a point'
        )
        return
    try:
        first = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Fixed mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) >= 2:
        extra = None
        try:
            extra = names[_as_name(args[1])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(_sketch_fixed_extra_refuse(first, extra))
            return
        skipped.append(
            'sketch Fixed has no offset '
            '(second argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_fixed_kind_refuse(first)
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.fixed_point(_unwrap(first)))


def _sketch_fixed_kind_refuse(entity) -> Optional[str]:
    """Unary Fixed consume only when the operand is a point."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return None
    if isinstance(a, SketchLine):
        return (
            'sketch Fixed on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Fixed on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Fixed mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_fixed_extra_refuse(left, right) -> str:
    """Two-operand Fixed is not Coincident / AtMidpoint / Equal / Angle."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_point_pair(a, b):
        return (
            'sketch Fixed on points is not a residual '
            '(no AABB invent)'
        )
    if _is_point_line_pair(a, b):
        return (
            'sketch Fixed mixed point/line is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Fixed on lines is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Fixed on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_circle_pair(a, b):
        return (
            'sketch Fixed mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if (
        (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
        or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
    ):
        return (
            'sketch Fixed mixed point/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Fixed mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Fixed mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_distance(sketch: Sketch, names: dict, args: list,
                           skipped: list[str]) -> None:
    """Two-point Distance residual (value is the span), or honest refuse.

    Construction wrappers unwrap. ``Distance(A, B, span)`` is
    ``sk.distance`` (``dx² + dy² − target²``). Line / circle
    Distance is not a residual — do not invent AABB.
    Distance on a line is not Length. Distance on a
    circle is not Diameter. Two-line Distance is not
    Equal / Angle. Point–line Distance is not
    AtMidpoint. Two-point Distance without a value is
    not Coincident. Unary Distance is not Fixed. A
    fourth argument is refused (Distance has no offset
    and is not Length / Equal / Angle / AtMidpoint /
    Coincident / Fixed).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Distance: need two points and a span'
        )
        return
    try:
        first = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Distance mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) == 1:
        skipped.append(_sketch_distance_unary_refuse(first))
        return
    second_entity = None
    try:
        second_entity = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        second_entity = None
    if second_entity is not None:
        reason = _sketch_kind_refuse('Distance', first, second_entity)
        if reason is not None:
            skipped.append(reason)
            return
        if len(args) < 3:
            skipped.append(
                'sketch Distance on points is not a residual '
                '(no AABB invent)'
            )
            return
        if len(args) >= 4:
            skipped.append(
                'sketch Distance has no offset '
                '(fourth argument is not invented; no AABB invent)'
            )
            return
        extra = None
        try:
            extra = names[_as_name(args[2])]
        except (KeyError, TypeError, ValueError):
            extra = None
        if extra is not None:
            skipped.append(
                'sketch Distance has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        try:
            span = _eval_aidl_expr(args[2])
        except ValueError as exc:
            skipped.append(f'solve_aidl could not apply Distance: {exc}')
            return
        units = getattr(span, 'units', None)
        if units not in _LENGTH_UNITS:
            skipped.append(
                'solve_aidl could not apply Distance: '
                'third argument must be a length Quantity '
                '(e.g. 5.0 * inch); no AABB invent'
            )
            return
        sketch.constrain(sketch.distance(first, second_entity) == span)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Distance has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    skipped.append(_sketch_distance_unary_refuse(first))


def _apply_sketch_concentric(sketch: Sketch, names: dict, args: list,
                             skipped: list[str]) -> None:
    """Two-circle Concentric residual (centre coincidence), or honest refuse.

    Construction wrappers unwrap. AIDL has no Concentric ctor —
    emit stays ``Coincident`` of the centres. Authored
    ``Concentric(A, B)`` is ``sk.concentric`` when both
    operands are circles. Point / line Concentric is not a
    residual — do not invent AABB. Two-point Concentric is
    not Coincident / Distance. Point–line Concentric is not
    Coincident / AtMidpoint. Two-line Concentric is not
    Equal / Angle / Distance. Line–circle Concentric is not
    Tangent. Unary Concentric is not Fixed / Length /
    Diameter. A third argument is refused (Concentric has
    no offset and is not Distance / Equal / Length /
    Angle / AtMidpoint / Coincident / Fixed).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Concentric: need two circles'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_concentric_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply Concentric: need two circles'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Concentric mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse('Concentric', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Concentric has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    sketch.constrain(sketch.concentric(left, right))


def _sketch_concentric_unary_refuse(entity) -> str:
    """One-operand Concentric is not Fixed / Length / Diameter."""
    a = _unwrap(entity)
    if isinstance(a, SketchCircle):
        return (
            'sketch Concentric on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Concentric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Concentric on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Concentric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_radius(sketch: Sketch, names: dict, args: list,
                         skipped: list[str]) -> None:
    """Unary circle / arc Radius residual (value is r), or honest refuse.

    Construction wrappers unwrap. AIDL has no Radius ctor —
    emit stays ``Diameter`` (2r). Authored ``Radius(C, span)``
    is ``sk.radius`` when C is a circle or arc (value is r,
    not 2r). Line / point Radius is not a residual — do not
    invent AABB. Radius on a line is not Length. Radius on
    a point is not Fixed. Unary Radius is not Diameter /
    Fixed / Length. Two-entity Radius is not Tangent /
    Concentric / Coincident / Distance / Equal / Angle.
    A third argument is refused (Radius has no offset and
    is not Diameter / Distance / Equal / Length / Angle /
    AtMidpoint / Coincident / Fixed / Concentric / Tangent).
    """
    if len(args) < 1:
        skipped.append(
            'solve_aidl could not apply Radius: need a circle or arc and a span'
        )
        return
    try:
        entity = names[_as_name(args[0])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Radius mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Radius has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    if len(args) < 2:
        skipped.append(_sketch_radius_unary_refuse(entity))
        return
    extra = None
    try:
        extra = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        extra = None
    if extra is not None:
        skipped.append(_sketch_radius_two_arg_refuse(entity, extra))
        return
    reason = _sketch_radius_kind_refuse(entity)
    if reason is not None:
        skipped.append(reason)
        return
    try:
        span = _eval_aidl_expr(args[1])
    except ValueError as exc:
        skipped.append(f'solve_aidl could not apply Radius: {exc}')
        return
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Radius: '
            'second argument must be a length Quantity '
            '(e.g. 2.0 * inch); the span is not invented; '
            'no AABB invent'
        )
        return
    sketch.constrain(sketch.radius(entity) == span)


def _is_radius_entity(entity) -> bool:
    """Kenforma radius residual is circle or arc."""
    a = _unwrap(entity)
    return isinstance(a, (SketchCircle, SketchArc))


def _sketch_radius_kind_refuse(entity) -> Optional[str]:
    """Unary Radius consume only when the operand is a circle or arc."""
    a = _unwrap(entity)
    if _is_radius_entity(a):
        return None
    if isinstance(a, SketchLine):
        return (
            'sketch Radius on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Radius on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Radius mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_radius_unary_refuse(entity) -> str:
    """One-operand Radius is not Diameter / Fixed / Length."""
    a = _unwrap(entity)
    if _is_radius_entity(a):
        return (
            'sketch Radius on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Radius on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Radius on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Radius mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_radius_two_arg_refuse(left, right) -> str:
    """Two-entity Radius is not Tangent / Concentric / Coincident."""
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_line_circle_pair(a, b):
        return (
            'sketch Radius mixed line/circle is not a residual '
            '(no AABB invent)'
        )
    if _is_circle_pair(a, b):
        return (
            'sketch Radius on circles is not a residual '
            '(no AABB invent)'
        )
    if _is_line_pair(a, b):
        return (
            'sketch Radius on two lines is not a residual '
            '(no AABB invent)'
        )
    if _is_point_pair(a, b):
        return (
            'sketch Radius on points is not a residual '
            '(no AABB invent)'
        )
    if _is_point_line_pair(a, b):
        return (
            'sketch Radius mixed point/line is not a residual '
            '(no AABB invent)'
        )
    if (
        (isinstance(a, SketchPoint) and isinstance(b, SketchCircle))
        or (isinstance(b, SketchPoint) and isinstance(a, SketchCircle))
    ):
        return (
            'sketch Radius mixed point/circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint) or isinstance(b, SketchPoint):
        return (
            'sketch Radius mixed point/line-circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Radius mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_on_curve(sketch: Sketch, names: dict, args: list,
                           skipped: list[str], ctor: str = 'OnCurve') -> None:
    """Point-on-curve OnCurve / PointOn residual, or honest refuse.

    Construction wrappers unwrap. Authored ``OnCurve(P, curve)``
    / ``PointOn`` is ``sk.on_curve`` when the pair is a point
    and a line, circle, or reconstructed Arc. Two-point OnCurve is not Coincident
    / Distance. Two-line OnCurve is not Equal / Angle /
    Distance. Two-circle OnCurve is not Concentric / Tangent.
    Line–circle OnCurve is not Tangent. Unary OnCurve is not
    Fixed / Length / Diameter / Radius. A third argument is
    refused (OnCurve has no offset and is not Distance /
    Equal / Length / Angle / AtMidpoint / Coincident / Fixed
    / Radius / Diameter / Concentric / Tangent). AIDL emit
    stays ``Coincident(point, curve)`` — do not invent
    ``AddConstraint(OnCurve)`` / ``PointOn``.
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    f'solve_aidl could not apply {ctor}: '
                    'need a point and a curve'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_on_curve_unary_refuse(ctor, entities[0]))
            return
        skipped.append(
            f'solve_aidl could not apply {ctor}: need a point and a curve'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            f'sketch {ctor} mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(ctor, left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            f'sketch {ctor} has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    a = _unwrap(left)
    if isinstance(a, SketchPoint):
        sketch.constrain(sketch.on_curve(left, right))
        return
    sketch.constrain(sketch.on_curve(right, left))


def _sketch_on_curve_unary_refuse(ctor: str, entity) -> str:
    """One-operand OnCurve / PointOn is not Fixed / Length / Diameter / Radius."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            f'sketch {ctor} on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            f'sketch {ctor} on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            f'sketch {ctor} on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        f'sketch {ctor} mixed is not a residual '
        '(no AABB invent)'
    )


def _sketch_distance_unary_refuse(entity) -> str:
    """One-operand Distance is not Fixed / Length and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            'sketch Distance on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Distance on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Distance on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Distance mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_coincident(sketch: Sketch, names: dict, args: list,
                             skipped: list[str]) -> None:
    """Two-point or point-on-curve Coincident residual, or honest refuse.

    Construction wrappers unwrap. Point–circle is
    ``on_curve`` (``|P−O|² − r²``) — the radius stays a
    Diameter residual and is not invented here. Line /
    circle Coincident is not a residual — do not invent
    AABB. Coincident on lines is not Equal. Line–circle
    Coincident is not Tangent. Circle–circle Coincident
    is not Tangent / Diameter. Unary Coincident is not
    Length. A third argument is refused (Coincident has
    no offset and is not Equal / Length).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply Coincident: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_coincident_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply Coincident: need two operands'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch Coincident mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse('Coincident', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch Coincident has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    a = _unwrap(left)
    b = _unwrap(right)
    if _is_point_pair(a, b):
        sketch.constrain(sketch.coincident(left, right))
        return
    if isinstance(a, SketchPoint):
        sketch.constrain(sketch.on_curve(left, right))
        return
    sketch.constrain(sketch.on_curve(right, left))


def _sketch_coincident_unary_refuse(entity) -> str:
    """One-operand Coincident is not Length / Diameter and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            'sketch Coincident on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch Coincident on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Coincident on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Coincident mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_at_midpoint(sketch: Sketch, names: dict, args: list,
                              skipped: list[str]) -> None:
    """Point-on-line-midpoint residual, or honest refuse.

    Construction wrappers unwrap. ``sk.midpoint(P, line)`` is
    ``P = (A+B)/2`` — two residuals that pin P when the
    endpoints are held. Point / circle AtMidpoint is not a
    residual — do not invent AABB. AtMidpoint on points is
    not Coincident. AtMidpoint on lines is not Equal.
    Line–circle AtMidpoint is not Tangent. Point–circle
    AtMidpoint is not Coincident / Diameter. Unary
    AtMidpoint is not Length. A third argument is refused
    (AtMidpoint has no offset and is not Coincident /
    Equal / Length).
    """
    if len(args) < 2:
        entities = []
        for arg in args:
            try:
                entities.append(names[_as_name(arg)])
            except (KeyError, TypeError, ValueError):
                skipped.append(
                    'solve_aidl could not apply AtMidpoint: need two operands'
                )
                return
        if len(entities) == 1:
            skipped.append(_sketch_at_midpoint_unary_refuse(entities[0]))
            return
        skipped.append(
            'solve_aidl could not apply AtMidpoint: need two operands'
        )
        return
    try:
        left = names[_as_name(args[0])]
        right = names[_as_name(args[1])]
    except (KeyError, TypeError, ValueError):
        skipped.append(
            'sketch AtMidpoint mixed is not a residual '
            '(no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse('AtMidpoint', left, right)
    if reason is not None:
        skipped.append(reason)
        return
    if len(args) >= 3:
        skipped.append(
            'sketch AtMidpoint has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    a = _unwrap(left)
    b = _unwrap(right)
    if isinstance(a, SketchPoint) and isinstance(b, SketchLine):
        sketch.constrain(sketch.midpoint(a, b))
        return
    sketch.constrain(sketch.midpoint(b, a))


def _sketch_at_midpoint_unary_refuse(entity) -> str:
    """One-operand AtMidpoint is not Length / Coincident and not a residual."""
    a = _unwrap(entity)
    if isinstance(a, SketchPoint):
        return (
            'sketch AtMidpoint on a point is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchLine):
        return (
            'sketch AtMidpoint on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch AtMidpoint on a circle is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch AtMidpoint mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_equation(sketch: Sketch, names: dict, args: list,
                    skipped: list[str]) -> None:
    """Equation(Distance == span) residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``Equation(Distance(A, B) == span)`` (deGravity/aidl
    GeneralConstraint) is ``sk.distance`` when both
    operands are points and span is a length Quantity.
    Bare / entity-equality / valueless / Length / Angle /
    Equal / EqualLength / EqualRadius / EqualAngle /
    EqualPointLineDistance / LengthRatio Equation is not
    a residual — do not invent Length, Equal, EqualLength,
    EqualRadius, EqualAngle, EqualPointLineDistance,
    LengthRatio, Coincident, Angle, Diameter, or Radius.
    ``Distance == Distance`` is not EqualPointLineDistance.
    A second argument is refused (Equation has no extra
    residual and is not Length / Equal). AIDL emit stays
    ``Equation(Distance)``.
    """
    if not args:
        skipped.append(
            'sketch Equation mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(args) >= 2:
        skipped.append(
            'sketch Equation has no extra residual '
            '(second argument is not invented; no AABB invent)'
        )
        return
    try:
        parsed = _eval_aidl_expr(args[0])
    except ValueError:
        skipped.append(
            'sketch Equation mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if _apply_equation_distance(sketch, names, parsed, skipped):
        return
    skipped.append(_equation_leftover_refuse(parsed, names))


def _apply_equation_distance(
    sketch: Sketch, names: dict, parsed, skipped: list[str],
) -> bool:
    """Consume ``Equation(Distance(A, B) == span)``, or refuse mixed Distance.

    Returns True when the parsed form was Distance-equality (consumed
    or refused). Other leftovers return False so the caller can
    classify them.
    """
    if not (
        isinstance(parsed, tuple)
        and len(parsed) == 3
        and parsed[0] == 'eq'
        and isinstance(parsed[1], tuple)
        and parsed[1]
        and parsed[1][0] == 'Distance'
        and len(parsed[1]) == 3
    ):
        return False
    _kind, a, b = parsed[1]
    span = parsed[2]
    if isinstance(span, tuple) and span and span[0] == 'Distance':
        skipped.append(
            'sketch Equation wrapping Distance == Distance '
            'is not a residual (no AABB invent)'
        )
        return True
    try:
        left = names[a]
        right = names[b]
    except (KeyError, TypeError):
        skipped.append(
            'sketch Distance mixed is not a residual '
            '(no AABB invent)'
        )
        return True
    reason = _sketch_kind_refuse('Distance', left, right)
    if reason is not None:
        skipped.append(reason)
        return True
    units = getattr(span, 'units', None)
    if units not in _LENGTH_UNITS:
        skipped.append(
            'solve_aidl could not apply Distance: '
            'value must be a length Quantity '
            '(e.g. 5.0 * inch); no AABB invent'
        )
        return True
    sketch.constrain(sketch.distance(left, right) == span)
    return True


def _equation_leftover_refuse(parsed, names: dict) -> str:
    """Leftover Equation form — not Length / Equal* / LengthRatio / Coincident."""
    if isinstance(parsed, tuple) and parsed and parsed[0] == 'eq':
        left = parsed[1]
        if isinstance(left, tuple) and left:
            wrapped = left[0]
            return (
                f'sketch Equation wrapping {wrapped} is not a residual '
                '(no AABB invent)'
            )
        return _equation_entity_eq_refuse(left, parsed[2], names)
    if isinstance(parsed, tuple) and parsed:
        wrapped = parsed[0]
        if wrapped == 'Distance':
            return (
                'sketch Equation wrapping Distance without a span '
                'is not a residual (no AABB invent)'
            )
        return (
            f'sketch Equation wrapping {wrapped} is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Equation mixed is not a residual '
        '(no AABB invent)'
    )


def _equation_entity_eq_refuse(left, right, names: dict) -> str:
    """``Equation(A == B)`` is not Coincident / Equal / Length."""
    entities = []
    for name in (left, right):
        if not isinstance(name, str):
            return (
                'sketch Equation mixed is not a residual '
                '(no AABB invent)'
            )
        try:
            entities.append(_unwrap(names[name]))
        except (KeyError, TypeError):
            return (
                'sketch Equation mixed is not a residual '
                '(no AABB invent)'
            )
    if all(isinstance(entity, SketchPoint) for entity in entities):
        return (
            'sketch Equation on points is not a residual '
            '(no AABB invent)'
        )
    if all(isinstance(entity, SketchLine) for entity in entities):
        return (
            'sketch Equation on lines is not a residual '
            '(no AABB invent)'
        )
    if all(
        isinstance(entity, (SketchCircle, SketchArc)) for entity in entities
    ):
        return (
            'sketch Equation on circles is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Equation mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_horizontally_symmetric(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-point HorizontallySymmetric residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``HorizontallySymmetric(A, B)`` (deGravity/aidl) is
    ``sk.horizontally_symmetric`` when both operands are
    points. The pair mirrors across the sketch v-axis
    (Kenforma Y-axis / ``x=0``). Line / circle / mixed /
    unary / valued HorizontallySymmetric is not a
    residual — do not invent Symmetric, Coincident,
    Horizontal, Vertical, Equal, Length, Diameter, or
    Hole Diameter. A two-point pair does not invent an
    about-line — that is Symmetric. A third argument
    is refused (HorizontallySymmetric has no offset
    and is not Symmetric). AIDL emit stays
    ``Symmetric``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_horizontally_symmetric_unary_refuse(entities[0])
            )
            return
        if len(entities) == 2:
            skipped.append(
                'sketch HorizontallySymmetric has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        skipped.append(
            'sketch HorizontallySymmetric mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_horizontally_symmetric_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply HorizontallySymmetric: '
            'need two operands'
        )
        return
    if len(entities) > 2:
        if len(entities) == 3:
            skipped.append(
                'sketch HorizontallySymmetric has no about-line '
                '(HorizontallySymmetric is not Symmetric; no AABB invent)'
            )
            return
        skipped.append(
            'sketch HorizontallySymmetric has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(
        'HorizontallySymmetric', entities[0], entities[1],
    )
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.horizontally_symmetric(entities[0], entities[1]))


def _sketch_horizontally_symmetric_unary_refuse(entity) -> str:
    """One-operand HorizontallySymmetric is not Coincident / Horizontal."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch HorizontallySymmetric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch HorizontallySymmetric on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch HorizontallySymmetric on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch HorizontallySymmetric on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch HorizontallySymmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_vertically_symmetric(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-point VerticallySymmetric residual, or honest refuse.

    Construction wrappers unwrap. Authored
    ``VerticallySymmetric(A, B)`` (deGravity/aidl) is
    ``sk.vertically_symmetric`` when both operands are
    points. The pair mirrors across the sketch h-axis
    (Kenforma X-axis / ``y=0``). Line / circle / mixed /
    unary / valued VerticallySymmetric is not a
    residual — do not invent Symmetric, Coincident,
    Horizontal, Vertical, Equal, Length, Diameter,
    Hole Diameter, or HorizontallySymmetric. A
    two-point pair does not invent an about-line —
    that is Symmetric. A third argument is refused
    (VerticallySymmetric has no offset and is not
    Symmetric). AIDL emit stays ``Symmetric``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_vertically_symmetric_unary_refuse(entities[0])
            )
            return
        if len(entities) == 2:
            skipped.append(
                'sketch VerticallySymmetric has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        skipped.append(
            'sketch VerticallySymmetric mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_vertically_symmetric_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply VerticallySymmetric: '
            'need two operands'
        )
        return
    if len(entities) > 2:
        if len(entities) == 3:
            skipped.append(
                'sketch VerticallySymmetric has no about-line '
                '(VerticallySymmetric is not Symmetric; no AABB invent)'
            )
            return
        skipped.append(
            'sketch VerticallySymmetric has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(
        'VerticallySymmetric', entities[0], entities[1],
    )
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.vertically_symmetric(entities[0], entities[1]))


def _sketch_vertically_symmetric_unary_refuse(entity) -> str:
    """One-operand VerticallySymmetric is not Coincident / Vertical."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch VerticallySymmetric on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch VerticallySymmetric on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch VerticallySymmetric on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch VerticallySymmetric on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch VerticallySymmetric mixed is not a residual '
        '(no AABB invent)'
    )


def _apply_sketch_orthogonal(
    sketch: Sketch, names: dict, args: list, skipped: list[str],
) -> None:
    """Two-line Orthogonal residual (Perpendicular synonym), or honest refuse.

    Construction wrappers unwrap. Authored
    ``Orthogonal(A, B)`` (Jones et al.; deGravity/aidl) is
    ``sk.perpendicular`` when both operands are lines
    (dot = 0). Point / circle / mixed / unary / valued
    Orthogonal is not a residual — do not invent
    Symmetric, Coincident, Horizontal, Vertical, Equal,
    Length, Diameter, Hole Diameter, HorizontallySymmetric,
    or VerticallySymmetric. A two-line pair does not
    invent an about-line — that is Symmetric. A third
    argument is refused (Orthogonal has no offset and
    is not Symmetric). AIDL emit stays ``Perpendicular``.
    """
    entities: list = []
    extras: list[str] = []
    for arg in args:
        try:
            entities.append(names[_as_name(arg)])
        except (KeyError, TypeError, ValueError):
            extras.append(arg)
    if extras:
        if len(entities) == 1:
            skipped.append(
                _sketch_orthogonal_unary_refuse(entities[0])
            )
            return
        if len(entities) == 2:
            skipped.append(
                'sketch Orthogonal has no offset '
                '(third argument is not invented; no AABB invent)'
            )
            return
        skipped.append(
            'sketch Orthogonal mixed is not a residual '
            '(no AABB invent)'
        )
        return
    if len(entities) < 2:
        if len(entities) == 1:
            skipped.append(
                _sketch_orthogonal_unary_refuse(entities[0])
            )
            return
        skipped.append(
            'solve_aidl could not apply Orthogonal: '
            'need two operands'
        )
        return
    if len(entities) > 2:
        if len(entities) == 3:
            skipped.append(
                'sketch Orthogonal has no about-line '
                '(Orthogonal is not Symmetric; no AABB invent)'
            )
            return
        skipped.append(
            'sketch Orthogonal has no offset '
            '(third argument is not invented; no AABB invent)'
        )
        return
    reason = _sketch_kind_refuse(
        'Orthogonal', entities[0], entities[1],
    )
    if reason is not None:
        skipped.append(reason)
        return
    sketch.constrain(sketch.perpendicular(entities[0], entities[1]))


def _sketch_orthogonal_unary_refuse(entity) -> str:
    """One-operand Orthogonal is not Coincident / Horizontal / Vertical."""
    a = _unwrap(entity)
    if isinstance(a, SketchLine):
        return (
            'sketch Orthogonal on a line is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchCircle):
        return (
            'sketch Orthogonal on a circle is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchArc):
        return (
            'sketch Orthogonal on an arc is not a residual '
            '(no AABB invent)'
        )
    if isinstance(a, SketchPoint):
        return (
            'sketch Orthogonal on a point is not a residual '
            '(no AABB invent)'
        )
    return (
        'sketch Orthogonal mixed is not a residual '
        '(no AABB invent)'
    )


def _as_name(text: str) -> str:
    value = _eval_aidl_expr(text)
    if not isinstance(value, str) or not value:
        raise ValueError(f'expected an entity name, got {text!r}')
    return value


def _eval_aidl_expr(text: str):
    """Whitelist-eval one emit fragment. No ``exec``, no live names."""
    tree = ast.parse(text, mode='eval')
    return _eval_node(tree.body)


def _eval_node(node):
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in _UNIT_BY_NAME:
            return _UNIT_BY_NAME[node.id]
        return node.id
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -_eval_node(node.operand)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return _eval_node(node.operand)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult):
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(left, (int, float)) and right in _UNIT_BY_NAME.values():
            return Q_(float(left), right)
        if isinstance(right, (int, float)) and left in _UNIT_BY_NAME.values():
            return Q_(float(right), left)
        raise ValueError('unsupported AIDL product')
    if isinstance(node, ast.Tuple):
        return tuple(_eval_node(elt) for elt in node.elts)
    if (
        isinstance(node, ast.Compare)
        and len(node.ops) == 1
        and isinstance(node.ops[0], ast.Eq)
        and len(node.comparators) == 1
    ):
        return ('eq', _eval_node(node.left), _eval_node(node.comparators[0]))
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        if node.func.id == 'Distance' and len(node.args) == 2:
            return (
                'Distance',
                _eval_node(node.args[0]),
                _eval_node(node.args[1]),
            )
        if node.func.id in _EQUATION_WRAPPED_CTORS:
            return (node.func.id,) + tuple(
                _eval_node(arg) for arg in node.args
            )
        raise ValueError(f'unsupported AIDL call: {node.func.id}')
    raise ValueError(f'unsupported AIDL expression: {type(node).__name__}')

