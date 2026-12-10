"""
tests/test_aidl_emit.py
=======================
Pin the AIDL-ish constraint DSL emit (Jones et al., arXiv:2502.09819).

#672 spelled coincident, parallel, equal, distance. #681 added
horizontal, vertical, perpendicular, and nests two or more disjoint
groups as Structure children. #706 added AtMidpoint, Symmetric,
Tangent, on_curve-as-Coincident, concentric-as-centre-Coincident, and
Circle declarations. This slice spells ``sk.fixed_point`` as Geometry
``fixed=True`` on the Point (deGravity/aidl) and ``sk.radius`` on a
circle as ``Diameter`` (2r). Authored ``OnCurve`` / ``PointOn``
consume lives on the solve path — emit of ``sk.on_curve`` stays
``Coincident(point, curve)`` and does not invent those ctors.
Isolated pins participate in grouping.
``parse_aidl`` pins emit → Structure-tree shape. #722 added
Lead-named Structure constructors (``Hole`` from ``Part.hole``,
``Assembly`` from ``kenforma.assembly.Assembly``) and compositional
``Above`` / ``LeftOf`` / ``Taller``. #725 nests Assembly-of-Assemblies
and the Lead-named ``Drawing`` Structure. #731 spelled
``sk.length`` as ``Length`` and ``sk.angle`` as ``Angle``. This
slice derives ``Above`` / ``LeftOf`` / ``Taller`` / ``Wider`` /
``Inside`` / ``Centered`` / ``InFront`` from author-written
coincident / distance mates on canonical faces (not inferred AABB).
``Inside`` / ``Centered`` are planar combos (X and Z). ``InFront``
is opposing ``+Y``/``-Y``. Sketch InFront is an honest
refuse (assembly longitudinal +Y/−Y placement; no XY
residual — no AABB invent); consume lives in
``tests/test_aidl_solve.py``. Higher is not invented from
Above / Taller or AABB / pose — authored Higher is an
honest refuse (AIDL Further+ vertical bbox-center
compare) in ``tests/test_aidl_solve.py``. Lower is not
invented from Below / Shorter or AABB / pose — authored
Lower is an honest refuse (AIDL Further- vertical
bbox-center compare) in ``tests/test_aidl_solve.py``.
FurtherForward is not invented from InFront / Deeper
or AABB / pose — authored FurtherForward is an
honest refuse (AIDL Further+ longitudinal
bbox-center compare) in ``tests/test_aidl_solve.py``.
FurtherBackward is not invented from Behind / Shallower
or AABB / pose — authored FurtherBackward is an
honest refuse (AIDL Further- longitudinal
bbox-center compare) in ``tests/test_aidl_solve.py``.
ForwardOf is not invented from InFront / Deeper
or AABB / pose — authored ForwardOf is an
honest refuse (AIDL Further+ longitudinal alias of
FurtherForward) in ``tests/test_aidl_solve.py``.
BackwardOf is not invented from Behind / Shallower
or AABB / pose — authored BackwardOf is an
honest refuse (AIDL Further- longitudinal alias of
FurtherBackward) in ``tests/test_aidl_solve.py``. Behind is not invented from AABB or
pose — consume of authored Behind lives in
``tests/test_aidl_solve.py``. Below is not invented from AABB
or pose — consume of authored Below (inverse Above on
``+Z``/``-Z``) lives there too. RightOf is not invented from
AABB or pose — consume of authored RightOf (inverse LeftOf
on ``+X``/``-X``) lives there too. ToTheRightOf is not
invented from AABB or pose — consume of authored
ToTheRightOf (AIDL Beyond+ horizontal; same ``+X``/``-X``
as RightOf) lives there too. FullyRightOf is not
invented from AABB or pose — consume of authored
FullyRightOf (AIDL Beyond+ horizontal alias of
ToTheRightOf; same ``+X``/``-X`` as RightOf) lives
there too. ToTheLeftOf is not
invented from AABB or pose — consume of authored
ToTheLeftOf (AIDL Beyond- horizontal; same ``+X``/``-X``
as LeftOf) lives there too. FullyLeftOf is not
invented from AABB or pose — consume of authored
FullyLeftOf (AIDL Beyond- horizontal alias of
ToTheLeftOf; same ``+X``/``-X`` as LeftOf) lives
there too. FullyAbove is not
invented from AABB or pose — consume of authored
FullyAbove (AIDL Beyond- vertical alias of
Above; same ``+Z``/``-Z`` as Above) lives
there too. FullyInFront is not
invented from AABB or pose — consume of authored
FullyInFront (AIDL Beyond- longitudinal alias of
InFront; same ``+Y``/``-Y`` as InFront) lives
there too. FullyBelow is not
invented from AABB or pose — consume of authored
FullyBelow (AIDL Beyond- vertical alias of
Below; same ``+Z``/``-Z`` as Below) lives
there too. FullyBehind is not
invented from AABB or pose — consume of authored
FullyBehind (AIDL Beyond+ longitudinal alias of
Behind; same ``+Y``/``-Y`` as Behind) lives
there too. RightAligned is not
invented from AABB or pose — consume of authored
RightAligned (AIDL Aligned+ horizontal; same-side
``+X``/``+X``) lives there too. AtRight is not
invented from AABB or pose — consume of authored
AtRight (AIDL Aligned+ horizontal alias of
RightAligned; same-side ``+X``/``+X``) lives
there too. LeftAligned is not
invented from AABB or pose — consume of authored
LeftAligned (AIDL Aligned- horizontal; same-side
``-X``/``-X``) lives there too. AtLeft is not
invented from AABB or pose — consume of authored
AtLeft (AIDL Aligned- horizontal alias of
LeftAligned; same-side ``-X``/``-X``) lives
there too. TopAligned is not
invented from AABB or pose — consume of authored
TopAligned (AIDL Aligned+ vertical; same-side
``+Z``/``+Z``) lives there too. AtTop is not
invented from AABB or pose — consume of authored
AtTop (AIDL Aligned+ vertical alias of
TopAligned; same-side ``+Z``/``+Z``) lives
there too. BottomAligned is not
invented from AABB or pose — consume of authored
BottomAligned (AIDL Aligned- vertical; same-side
``-Z``/``-Z``) lives there too. AtBottom is not
invented from AABB or pose — consume of authored
AtBottom (AIDL Aligned- vertical alias of
BottomAligned; same-side ``-Z``/``-Z``) lives
there too. FrontAligned is not
invented from AABB or pose — consume of authored
FrontAligned (AIDL Aligned+ depth; same-side
``+Y``/``+Y``) lives there too. AtFront is not
invented from AABB or pose — consume of authored
AtFront (AIDL Aligned+ depth alias of
FrontAligned; same-side ``+Y``/``+Y``) lives
there too. BackAligned is not
invented from AABB or pose — consume of authored
BackAligned (AIDL Aligned- depth; same-side
``-Y``/``-Y``) lives there too. AtBack is not
invented from AABB or pose — consume of authored
AtBack (AIDL Aligned- depth alias of
BackAligned; same-side ``-Y``/``-Y``) lives
there too. Shorter is not invented from
AABB or pose — consume of authored Shorter (inverse Taller on
``-Z``/``+Z``) lives there too. Narrower is not invented from
AABB or pose — consume of authored Narrower (inverse Wider on
``-X``/``+X``) lives there too. Sketch Wider is an honest
refuse (assembly horizontal size; no X-span residual —
no AABB invent); consume lives in
``tests/test_aidl_solve.py``. Same-sign ``+Y``/``-Y`` extents
write ``Deeper`` from authored mates — Shallower is not
invented from AABB or pose. Consume of authored
Shallower (inverse Deeper on ``-Y``/``+Y``) lives in
``tests/test_aidl_solve.py``. Contains is not invented from
AABB or pose — consume of authored Contains (inverse
Inside on ``±X``/``±Z``) lives there too. HorizontallyCentered
is not invented from one-axis extents or AABB — consume
of authored HorizontallyCentered (one-axis ``+X`` midplane)
lives there too. HorizontallyAligned is not invented from
one-axis extents or AABB — consume of authored
HorizontallyAligned (AIDL Aligned horizontal midplane
alias of HorizontallyCentered; same ``+X`` midplane)
lives there too. CenteredHorizontally is not invented from
one-axis extents or AABB — consume of authored
CenteredHorizontally (AIDL Centered horizontal midplane
alias of HorizontallyCentered; same ``+X`` midplane)
lives there too. CenteredVertically is not invented from
one-axis extents or AABB — consume of authored
CenteredVertically (AIDL Centered vertical midplane
alias of VerticallyCentered; same ``+Y`` midplane)
lives there too. AlignedHorizontally is not invented from
one-axis extents or AABB — consume of authored
AlignedHorizontally (AIDL Aligned horizontal midplane
word-order alias of HorizontallyAligned; same ``+X``
midplane) lives there too. AlignedVertically is not invented from
one-axis extents or AABB — consume of authored
AlignedVertically (AIDL Aligned vertical midplane
word-order alias of VerticallyAligned; same ``+Y``
midplane) lives there too. AlignedLongitudinally is not invented from
one-axis extents or AABB — consume of authored
AlignedLongitudinally (AIDL Aligned longitudinal midplane
word-order alias of LongitudinallyAligned; same ``+Z``
midplane) lives there too. CenteredLongitudinally is not invented from
one-axis extents or AABB — consume of authored
CenteredLongitudinally (AIDL Centered longitudinal midplane
alias of LongitudinallyCentered; same ``+Z``
midplane) lives there too. CenteredWith is not invented from
planar Centered or AABB — consume of authored
CenteredWith (AIDL Centered planar combo
alias of Centered; same ``+X``/``+Z``
midplanes) lives there too. VerticallyCentered is not invented from
one-axis extents or AABB — consume of authored
VerticallyCentered (one-axis ``+Y`` midplane) lives there
too. VerticallyAligned is not invented from
one-axis extents or AABB — consume of authored
VerticallyAligned (AIDL Aligned vertical midplane
alias of VerticallyCentered; same ``+Y`` midplane)
lives there too. LongitudinallyCentered is not invented from
one-axis extents or AABB — consume of authored
LongitudinallyCentered (one-axis ``+Z`` midplane) lives
there too. LongitudinallyAligned is not invented from
one-axis extents or AABB — consume of authored
LongitudinallyAligned (AIDL Aligned longitudinal midplane
alias of LongitudinallyCentered; same ``+Z`` midplane)
lives there too. HorizontallyInside is not invented from one-axis
extents or AABB — consume of authored HorizontallyInside
(one-axis ``±X`` nest) lives there too. VerticallyInside
is not invented from one-axis extents or AABB — consume
of authored VerticallyInside (one-axis ``±Y`` nest)
lives there too. LongitudinallyInside
is not invented from one-axis extents or AABB — consume
of authored LongitudinallyInside (one-axis ``±Z`` nest)
lives there too. HorizontallyContains is not invented
from one-axis extents or AABB — consume of authored
HorizontallyContains (inverse HorizontallyInside on
``±X``) lives there too. VerticallyContains is not
invented from one-axis extents or AABB — consume of
authored VerticallyContains (inverse VerticallyInside
on ``±Y``) lives there too. LongitudinallyContains is not
invented from one-axis extents or AABB — consume of
authored LongitudinallyContains (inverse LongitudinallyInside
on ``±Z``) lives there too. Arcs and equation
curves stay omitted. Solid
Length / Angle consume and Assembly placement consume (Above /
LeftOf / InFront / Behind / Below / RightOf / ToTheRightOf / FullyRightOf / ToTheLeftOf / FullyLeftOf / FullyAbove / FullyInFront / FullyBelow / FullyBehind / RightAligned / AtRight / LeftAligned / AtLeft / TopAligned / AtTop / BottomAligned / AtBottom / FrontAligned / AtFront / BackAligned / AtBack via ``solve_assembly``) live in
``tests/test_aidl_solve.py``. Point–point sketch Above / LeftOf
consume as a hinge (mixed / line-circle refuse); sketch Taller
/ Inside consume the named size / combo hinge when kinds match
a residual (mixed / point Taller and line-line Inside refuse);
sketch Centered consumes the planar-combo equality (mixed /
point Centered refuse). Sketch Tangent consumes the
circle–line / circle–circle residual (mixed / point /
line refuse); consume lives in ``tests/test_aidl_solve.py``.
Sketch Length consumes the unary line residual
(circle / point refuse — Length is not Diameter /
Tangent / Equal); consume lives in
``tests/test_aidl_solve.py``.
Sketch Equal consumes the two-line residual
(mixed / point / circle refuse — Equal is not Length /
Diameter / Tangent); consume lives in
``tests/test_aidl_solve.py``.
Authored EqualLength consumes as that same
two-line residual — emit of ``sk.equal`` stays
``Equal`` and does not invent ``EqualLength``.
Authored EqualRadius consumes as the two-circle
/ circle–arc residual — emit of ``sk.equal``
stays ``Equal`` and does not invent
``EqualRadius``.
Authored EqualPointLineDistance consumes as the
two point–line residual — emit of
``sk.distance`` stays ``Equation(Distance)``
and does not invent ``EqualPointLineDistance``.
Emit of ``sk.equal_point_line_distance`` stays
skipped.
Authored LengthRatio consumes as the two-line
ratio residual — emit of ``sk.equal`` stays
``Equal`` and ``sk.length`` stays ``Length``
and does not invent ``LengthRatio``. Emit of
``sk.length_ratio`` stays skipped.
Authored LengthDifference consumes as the
two-line difference residual — emit of
``sk.equal`` stays ``Equal`` and ``sk.length``
stays ``Length`` and does not invent
``LengthDifference``. Emit of
``sk.length_difference`` stays skipped.
Authored Equation consumes as the two-point
Distance residual when the form is
``Equation(Distance(A, B) == span)`` — emit of
``sk.distance`` stays ``Equation(Distance)``
and does not invent ``Equation(Length)`` /
``Equation(Equal)`` / ``Equation(LengthRatio)``.
Emit of ``sk.length`` stays ``Length``.
Sketch Coincident consumes the two-point /
point-on-curve residual (line / circle refuse —
Coincident is not Equal / Length / Tangent);
consume lives in ``tests/test_aidl_solve.py``.
Sketch Angle consumes the unary line heading
(from +X) and the two-line residual (value is
theta; construction unwraps) when the operands
are lines (point / circle refuse — Angle is not
AtMidpoint / Coincident / Length / Equal);
consume lives in ``tests/test_aidl_solve.py``.
Sketch Fixed consumes the unary point residual
(``sk.fixed_point``; construction unwraps) when
the operand is a point (line / circle refuse —
Fixed is not Angle / AtMidpoint / Length /
Equal / Coincident);
consume lives in ``tests/test_aidl_solve.py``.
Sketch Concentric consumes the two-circle
centre-coincidence residual (point / line refuse
— Concentric is not Fixed / Length / Angle /
Distance / Coincident (point-line) / Equal /
AtMidpoint). AIDL has no Concentric ctor — emit
stays ``Coincident`` of the centres; consume of
authored ``Concentric`` lives in
``tests/test_aidl_solve.py``.
Sketch Radius consumes the unary circle / arc
residual (value is r; line / point refuse —
Radius is not Concentric / Coincident / Length /
Diameter / Fixed / Distance / Equal / Angle /
Tangent). AIDL has no Radius ctor — emit
stays ``Diameter`` (2r); consume of authored
``Radius`` lives in
``tests/test_aidl_solve.py``.
``Part.hole`` emit stays ``Hole`` + ``Diameter``
(bore / tapped tap-drill from ``hole_diameter_si``;
cbore / csk from the pocket stamps). Spotface is
not stamped — a spotface Diameter is not invented.
Authored Hole-child ``Diameter`` consume lives in
``tests/test_aidl_solve.py`` — OnCurve / Radius /
Coincident / Length / Fixed / Distance / Equal /
Angle / Tangent / Concentric / thread-major
Diameter are not invented from Hole Diameter.
Drawing-root Hole consume (Wave 202) lives there
too — emit of a Drawing never invents a
Drawing-root Hole() (Hole stays a Solid child).
Authored ``Arc(center, start, end)`` consume lives
in ``tests/test_aidl_solve.py``. Kenforma
``SketchArc`` emit stays skipped — start / end
are not named points, and minting them or a
Circle / Diameter / Hole Diameter would invent
geometry. Spotface is not a ``Part.hole`` kind.
Assembly Hole stays skipped (not a mate).
Assembly Taller / Wider / Deeper / Shallower consume the shared minus-face
datum; an authored span difference writes a third-arg plus-face
size-delta (never invented). Shallower is inverse Deeper
(swapped operands). Inside consumes planar ``HINGE``
mates (two-arg flush nest; an authored third length is one
nest clearance — never invented from AABB or a min-of-four).
Contains is inverse Inside (swapped operands).
HorizontallyContains is inverse HorizontallyInside
(swapped operands; consume-only).
VerticallyContains is inverse VerticallyInside
(swapped operands; consume-only).
LongitudinallyContains is inverse LongitudinallyInside
(swapped operands; consume-only).
Centered consumes planar ``MIDPLANE`` mates and refuses a
third argument. HorizontallyCentered is not invented from
one-axis extents — consume of authored HorizontallyCentered
(one-axis ``+X`` midplane) lives in
``tests/test_aidl_solve.py``. HorizontallyAligned is not
invented from one-axis extents — consume of authored
HorizontallyAligned (AIDL Aligned horizontal midplane
alias of HorizontallyCentered) lives there too.
CenteredHorizontally is not invented from
one-axis extents — consume of authored
CenteredHorizontally (AIDL Centered horizontal midplane
alias of HorizontallyCentered) lives there too.
CenteredVertically is not invented from
one-axis extents — consume of authored
CenteredVertically (AIDL Centered vertical midplane
alias of VerticallyCentered) lives there too.
AlignedHorizontally is not invented from
one-axis extents — consume of authored
AlignedHorizontally (AIDL Aligned horizontal midplane
word-order alias of HorizontallyAligned) lives there too.
AlignedVertically is not invented from
one-axis extents — consume of authored
AlignedVertically (AIDL Aligned vertical midplane
word-order alias of VerticallyAligned) lives there too.
AlignedLongitudinally is not invented from
one-axis extents — consume of authored
AlignedLongitudinally (AIDL Aligned longitudinal midplane
word-order alias of LongitudinallyAligned) lives there too.
CenteredLongitudinally is not invented from
one-axis extents — consume of authored
CenteredLongitudinally (AIDL Centered longitudinal midplane
alias of LongitudinallyCentered) lives there too.
CenteredWith is not invented from
planar Centered — consume of authored
CenteredWith (AIDL Centered planar combo
alias of Centered) lives there too.
VerticallyCentered is not
invented from one-axis extents — consume of authored
VerticallyCentered (one-axis ``+Y`` midplane) lives there
too. VerticallyAligned is not
invented from one-axis extents — consume of authored
VerticallyAligned (AIDL Aligned vertical midplane
alias of VerticallyCentered) lives there too.
LongitudinallyCentered is not invented from
one-axis extents — consume of authored
LongitudinallyCentered (one-axis ``+Z`` midplane) lives
there too. LongitudinallyAligned is not
invented from one-axis extents — consume of authored
LongitudinallyAligned (AIDL Aligned longitudinal midplane
alias of LongitudinallyCentered) lives there too.
HorizontallyInside is not invented from one-axis
extents — consume of authored HorizontallyInside
(one-axis ``±X`` nest) lives there too. VerticallyInside
is not invented from one-axis extents — consume of
authored VerticallyInside (one-axis ``±Y`` nest) lives
there too. LongitudinallyInside is not invented from
one-axis extents — consume of authored
LongitudinallyInside (one-axis ``±Z`` nest) lives
there too. HorizontallyContains is not invented
from one-axis extents — consume of authored
HorizontallyContains (inverse HorizontallyInside)
lives there too. VerticallyContains is not invented
from one-axis extents — consume of authored
VerticallyContains (inverse VerticallyInside)
lives there too. LongitudinallyContains is not invented
from one-axis extents — consume of authored
LongitudinallyContains (inverse LongitudinallyInside)
lives there too.
AIDL ``Width`` / ``Height`` / ``Depth`` are
not emitted (honest refuse; no AABB invent).
Assembly placement distance: two-arg Above / LeftOf / InFront
is flush; a nonzero authored ``mate_distance`` writes a third
length argument (never invented). Sketch Above / LeftOf write
an optional authored min-gap the same way (two-arg flush; never
invented). Sketch Taller / Inside write an optional authored
size-delta / clearance the same way. Sketch Centered stays
two-arg (midplane equality; a size is not invented). Drawing
consume walks Solid / Assembly children
(no sheet residual). No live LLM.
Rank diagnosis (#655) and overlay chrome (#649) stay where they
are — emit does not diagnose, solve, or import the UI.
"""

from __future__ import annotations

import ast
from pathlib import Path

from kenforma.assembly import (
    Assembly,
    FaceRef,
    MateConstraint,
    MateType,
    PartInstance,
)
from kenforma.color import ColorRegistry
from kenforma.drawing.document import Drawing, PartRef
from kenforma.drawing.sheet import Sheet
from kenforma.part import Material, Part
from kenforma.sketch import ConstraintExpr, Sketch, SketchPlane
from kenforma.solver import (
    ConstraintSystemStatus,
    diagnose_sketch,
    emit_aidl,
    parse_aidl,
)
from kenforma.ui.sketch_status import status_for_sketch
from kenforma.units import UnitSystem, degree, inch, mm

REPO = Path(__file__).resolve().parents[1]


def _sketch():
    return Sketch(
        plane=SketchPlane.XY,
        units=UnitSystem('inch', 'degree'),
        registry=ColorRegistry(),
    )


def _golden_coincident(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 2.0 * inch, name='B')
    sk.constrain(sk.fixed_point(a), sk.coincident(a, b))
    return sk


def _golden_parallel(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(3.0 * inch, 3.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.fixed_point(c),
        sk.parallel(l1, l2),
    )
    return sk


def _golden_equal(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(2.0 * inch, 2.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.fixed_point(c),
        sk.horizontal(l2),
        sk.equal(l1, l2),
    )
    return sk


def _golden_distance(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(2.0 * inch, 0.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.distance(a, b) == 5.0 * inch,
    )
    return sk


def _golden_combined(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(1.0 * inch, 1.0 * inch, name='B')
    c = sk.point(3.0 * inch, 0.5 * inch, name='C')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.coincident(b, c),
        sk.horizontal(line),
        sk.distance(a, b) == 4.0 * inch,
    )
    return sk


def _golden_horizontal(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 2.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk


def _golden_vertical(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(2.0 * inch, 4.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.fixed_point(a), sk.vertical(line))
    return sk


def _golden_perpendicular(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(1.0 * inch, 3.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.fixed_point(c),
        sk.horizontal(l1),
        sk.perpendicular(l1, l2),
    )
    return sk


def _disjoint_hv(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 1.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(1.0 * inch, 5.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(sk.horizontal(l1), sk.vertical(l2))
    return sk


def _golden_midpoint(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    m = sk.point(1.0 * inch, 1.0 * inch, name='M')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.fixed_point(a), sk.fixed_point(b), sk.midpoint(m, line))
    return sk


def _golden_symmetric(sk):
    o = sk.point(3.0 * inch, 0.0 * inch, name='O')
    t = sk.point(3.0 * inch, 4.0 * inch, name='T')
    axis = sk.line(o, t, name='axis')
    a = sk.point(1.0 * inch, 2.0 * inch, name='A')
    b = sk.point(6.0 * inch, 1.0 * inch, name='B')
    sk.constrain(
        sk.fixed_point(o),
        sk.fixed_point(t),
        sk.fixed_point(a),
        sk.symmetric(a, b, about=axis),
    )
    return sk


def _golden_concentric(sk):
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(3.0 * inch, 2.0 * inch, name='P')
    c1 = sk.circle(o, 1.0 * inch, name='C1')
    c2 = sk.circle(p, 2.0 * inch, name='C2')
    sk.constrain(sk.fixed_point(o), sk.concentric(c1, c2))
    return sk


def _golden_tangent(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(6.0 * inch, 0.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    centre = sk.point(3.0 * inch, 2.0 * inch, name='O')
    circle = sk.circle(centre, 1.0 * inch, name='C')
    sk.constrain(sk.tangent(circle, line))
    return sk


def _golden_on_curve_line(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    p = sk.point(2.0 * inch, 1.0 * inch, name='P')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.on_curve(p, line))
    return sk


def _golden_on_curve_circle(sk):
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    p = sk.point(2.0 * inch, 0.0 * inch, name='P')
    circle = sk.circle(o, 1.0 * inch, name='C')
    sk.constrain(sk.on_curve(p, circle))
    return sk


def _disjoint_midpoint_concentric(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    m = sk.point(1.0 * inch, 1.0 * inch, name='M')
    line = sk.line(a, b, name='L')
    o = sk.point(8.0 * inch, 0.0 * inch, name='O')
    p = sk.point(10.0 * inch, 2.0 * inch, name='P')
    c1 = sk.circle(o, 1.0 * inch, name='C1')
    c2 = sk.circle(p, 2.0 * inch, name='C2')
    sk.constrain(sk.midpoint(m, line), sk.concentric(c1, c2))
    return sk


def _golden_fixed_point(sk):
    a = sk.point(1.0 * inch, 2.0 * inch, name='A')
    sk.constrain(sk.fixed_point(a))
    return sk


def _disjoint_fixed_points(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 2.0 * inch, name='B')
    sk.constrain(sk.fixed_point(a), sk.fixed_point(b))
    return sk


def _disjoint_fixed_and_horizontal(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    c = sk.point(8.0 * inch, 0.0 * inch, name='C')
    d = sk.point(10.0 * inch, 0.0 * inch, name='D')
    line = sk.line(c, d, name='L')
    sk.constrain(sk.fixed_point(a), sk.horizontal(line))
    return sk


def _golden_radius(sk):
    o = sk.point(0.0 * inch, 0.0 * inch, name='O')
    circle = sk.circle(o, 1.0 * inch, name='C')
    sk.constrain(sk.fixed_point(o), sk.radius(circle) == 2.0 * inch)
    return sk


def _golden_length(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(
        sk.fixed_point(a),
        sk.horizontal(line),
        sk.length(line) == 5.0 * inch,
    )
    return sk


def _golden_angle(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(0.0 * inch, 2.0 * inch, name='C')
    d = sk.point(1.0 * inch, 3.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.fixed_point(a),
        sk.fixed_point(b),
        sk.fixed_point(c),
        sk.horizontal(l1),
        sk.angle(l1, l2) == 45.0 * degree,
    )
    return sk


def _golden_angle_from_x(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(3.0 * inch, 3.0 * inch, name='B')
    line = sk.line(a, b, name='L')
    sk.constrain(sk.fixed_point(a), sk.angle(line) == 30.0 * degree)
    return sk


def _disjoint_lengths(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    c = sk.point(8.0 * inch, 0.0 * inch, name='C')
    d = sk.point(11.0 * inch, 0.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(
        sk.length(l1) == 5.0 * inch,
        sk.length(l2) == 3.0 * inch,
    )
    return sk


def _golden_above(sk):
    a = sk.point(0.0 * inch, 4.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    sk.constrain(sk.above(a, b))
    return sk


def _golden_left_of(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(4.0 * inch, 0.0 * inch, name='B')
    sk.constrain(sk.left_of(a, b))
    return sk


def _golden_taller(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(0.0 * inch, 4.0 * inch, name='B')
    c = sk.point(2.0 * inch, 0.0 * inch, name='C')
    d = sk.point(2.0 * inch, 1.0 * inch, name='D')
    l1 = sk.line(a, b, name='L1')
    l2 = sk.line(c, d, name='L2')
    sk.constrain(sk.taller(l1, l2))
    return sk


def _golden_inside(sk):
    a = sk.point(1.0 * inch, 1.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    inner = sk.circle(a, 0.5 * inch, name='inner')
    outer = sk.circle(b, 2.0 * inch, name='outer')
    sk.constrain(sk.inside(inner, outer))
    return sk


def _golden_centered(sk):
    a = sk.point(0.0 * inch, 0.0 * inch, name='A')
    b = sk.point(0.0 * inch, 0.0 * inch, name='B')
    inner = sk.circle(a, 0.5 * inch, name='inner')
    outer = sk.circle(b, 2.0 * inch, name='outer')
    sk.constrain(sk.centered(inner, outer))
    return sk


def _disjoint_hv_above(sk):
    """Two Structure groups plus a parent-level Above (does not union)."""
    _disjoint_hv(sk)
    l1 = sk.get_entity('L1')
    l2 = sk.get_entity('L2')
    sk.constrain(sk.above(l2, l1))
    return sk


def _disjoint_hv_inside(sk):
    """Two Structure groups plus a parent-level Inside (does not union)."""
    _disjoint_hv(sk)
    l1 = sk.get_entity('L1')
    l2 = sk.get_entity('L2')
    sk.constrain(sk.inside(l2, l1))
    return sk


def _plate_with_hole():
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='simple', size='M8', through=True, name='Hole1',
    )
    return part


def _plate_with_counterbore():
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='counterbore', size='M8', through=True, name='CBore1',
    )
    return part


def _plate_with_countersink():
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='countersink', size='M8', through=True, name='CSink1',
    )
    return part


def _plate_with_tapped():
    """``Part.hole`` tapped used by Hole-child tap-drill Diameter emit."""
    part = Part(name='plate', units=UnitSystem('mm', 'degree'),
                material=Material.aluminum(), registry=ColorRegistry())

    @part.sketch(part.XY_plane, name='disc')
    def disc(sk):
        centre = sk.point(0 * mm, 0 * mm, name='o')
        sk.circle(centre, 30 * mm, name='c')
        return sk

    part.extrude(disc, depth=10.0 * mm, name='Slab')
    top = part.offset_plane(part.XY_plane, offset=10.0 * mm)
    part.hole(
        plane=top, center=(0 * mm, 0 * mm),
        kind='tapped', size='M8', through=True, name='Tap1',
    )
    return part


def _stack_assembly():
    units = UnitSystem('inch', 'degree')
    assembly = Assembly(name='stack', units=units)
    assembly._instances.append(PartInstance(
        'bracket', Path('bracket.kenforma'), None, units))
    assembly._instances.append(PartInstance(
        'plate', Path('plate.kenforma'), None, units))
    return assembly


def _named_instance(name, payload, units):
    return PartInstance(name, Path(f'{name}.kenforma'), payload, units)


def _nested_product_assembly():
    """Assembly-of-Assemblies: product → sub(a, b) + c."""
    units = UnitSystem('inch', 'degree')
    sub = Assembly(name='sub', units=units)
    sub._instances.append(_named_instance('a', None, units))
    sub._instances.append(_named_instance('b', None, units))
    product = Assembly(name='product', units=units)
    product._instances.append(_named_instance('sub', sub, units))
    product._instances.append(_named_instance('c', None, units))
    return product


def _three_level_assembly():
    """top → mid(inner(a), b) + c."""
    units = UnitSystem('inch', 'degree')
    inner = Assembly(name='inner', units=units)
    inner._instances.append(_named_instance('a', None, units))
    mid = Assembly(name='mid', units=units)
    mid._instances.append(_named_instance('inner', inner, units))
    mid._instances.append(_named_instance('b', None, units))
    top = Assembly(name='top', units=units)
    top._instances.append(_named_instance('mid', mid, units))
    top._instances.append(_named_instance('c', None, units))
    return top


def _sheet_drawing(part=None, title='sheet'):
    drawing = Drawing(sheet=Sheet.B())
    drawing.metadata.title = title
    if part is not None:
        drawing.part_refs.append(PartRef(
            path=Path(f'{part.name}.kenforma'), part=part))
    return drawing


def _two_solids(name='stack', left='bracket', right='plate'):
    """Part-less instances so emit cannot read a real AABB."""
    units = UnitSystem('inch', 'degree')
    assembly = Assembly(name=name, units=units)
    a = PartInstance(left, Path(f'{left}.kenforma'), None, units)
    b = PartInstance(right, Path(f'{right}.kenforma'), None, units)
    assembly._instances.append(a)
    assembly._instances.append(b)
    return assembly, a, b


def _stack_above_from_mates():
    """Author wrote +Z of bracket against −Z of plate — plate is Above."""
    assembly, bracket, plate = _two_solids()
    assembly.mate_distance(
        bracket.face('+Z'), plate.face('-Z'),
        distance=0.375 * inch, name='gap',
    )
    return assembly


def _flush_above_from_mates():
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('+Z'), plate.face('-Z'), name='flush',
    )
    return assembly


def _left_of_from_mates():
    assembly, left, right = _two_solids(left='left', right='right')
    assembly.mate_distance(
        left.face('+X'), right.face('-X'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _taller_from_mates():
    """Shared −Z floors plus offset +Z tops — plate is Taller."""
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('-Z'), plate.face('-Z'), name='floor',
    )
    assembly.mate_distance(
        bracket.face('+Z'), plate.face('+Z'),
        distance=1.0 * inch, name='tops',
    )
    return assembly


def _wider_from_mates():
    """Shared −X sides plus offset +X faces — plate is Wider."""
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('-X'), plate.face('-X'), name='left',
    )
    assembly.mate_distance(
        bracket.face('+X'), plate.face('+X'),
        distance=1.0 * inch, name='rights',
    )
    return assembly


def _deeper_from_mates():
    """Shared −Y backs plus offset +Y faces — plate is Deeper."""
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('-Y'), plate.face('-Y'), name='back',
    )
    assembly.mate_distance(
        bracket.face('+Y'), plate.face('+Y'),
        distance=1.0 * inch, name='fronts',
    )
    return assembly


def _in_front_from_mates():
    """Author wrote +Y of back against −Y of front — front is InFront."""
    assembly, back, front = _two_solids(left='back', right='front')
    assembly.mate_distance(
        back.face('+Y'), front.face('-Y'),
        distance=0.25 * inch, name='gap',
    )
    return assembly


def _inside_from_mates():
    """Asymmetric ±X and ±Z offsets nest plate strictly inside bracket."""
    assembly, bracket, plate = _two_solids()
    assembly.mate_distance(
        bracket.face('+Z'), plate.face('+Z'),
        distance=-2.0 * inch, name='tops',
    )
    assembly.mate_distance(
        bracket.face('-Z'), plate.face('-Z'),
        distance=-0.5 * inch, name='floors',
    )
    assembly.mate_distance(
        bracket.face('+X'), plate.face('+X'),
        distance=-1.5 * inch, name='rights',
    )
    assembly.mate_distance(
        bracket.face('-X'), plate.face('-X'),
        distance=-0.25 * inch, name='lefts',
    )
    return assembly


def _centered_from_mates():
    """Equal ±X and ±Z extents — midplanes align, spans match."""
    assembly, bracket, plate = _two_solids()
    assembly.mate_coincident(
        bracket.face('+Z'), plate.face('+Z'), name='tops',
    )
    assembly.mate_coincident(
        bracket.face('-Z'), plate.face('-Z'), name='floors',
    )
    assembly.mate_coincident(
        bracket.face('+X'), plate.face('+X'), name='rights',
    )
    assembly.mate_coincident(
        bracket.face('-X'), plate.face('-X'), name='lefts',
    )
    return assembly


def _inside_and_centered_from_mates():
    """Symmetric nest on X and Z — plate is Inside and Centered."""
    assembly, bracket, plate = _two_solids()
    for axis, plus, minus in (
        ('Z', '+Z', '-Z'),
        ('X', '+X', '-X'),
    ):
        assembly.mate_distance(
            bracket.face(plus), plate.face(plus),
            distance=-1.0 * inch, name=f'{axis}_plus',
        )
        assembly.mate_distance(
            bracket.face(minus), plate.face(minus),
            distance=-1.0 * inch, name=f'{axis}_minus',
        )
    return assembly


# ── golden emit pins ──────────────────────────────────────────────────────────


class TestGoldenEmit:

    def test_coincident_golden(self):
        text = emit_aidl(_golden_coincident(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'AddConstraint(Coincident(A, B))\n'
        )

    def test_parallel_golden(self):
        text = emit_aidl(_golden_parallel(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((3.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Parallel(L1, L2))\n'
        )

    def test_equal_golden(self):
        text = emit_aidl(_golden_equal(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L2))\n'
            'AddConstraint(Equal(L1, L2))\n'
        )

    def test_distance_golden(self):
        text = emit_aidl(_golden_distance(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n'
        )

    def test_combined_coincident_then_distance(self):
        text = emit_aidl(_golden_combined(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((1.0 * inch, 1.0 * inch))\n'
            'C = Point((3.0 * inch, 0.5 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Coincident(B, C))\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Equation(Distance(A, B) == 4.0 * inch))\n'
        )


class TestNewKinds:

    def test_horizontal_golden(self):
        text = emit_aidl(_golden_horizontal(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 2.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
        )

    def test_vertical_golden(self):
        text = emit_aidl(_golden_vertical(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 4.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Vertical(L))\n'
        )

    def test_perpendicular_golden(self):
        text = emit_aidl(_golden_perpendicular(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((1.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L1))\n'
            'AddConstraint(Perpendicular(L1, L2))\n'
        )

    def test_construction_line_unwraps_for_horizontal(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 2.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        sk.constrain(sk.horizontal(sk.construction(raw)))
        text = emit_aidl(sk)
        assert 'AddConstraint(Horizontal(L))\n' in text
        assert 'construction' not in text


class TestRemainingKinds:
    """Residual kinds that map onto AIDL constructors (deGravity/aidl)."""

    def test_midpoint_golden(self):
        text = emit_aidl(_golden_midpoint(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'M = Point((1.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(AtMidpoint(M, L))\n'
        )

    def test_symmetric_golden(self):
        text = emit_aidl(_golden_symmetric(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Symmetric(A, B, axis))\n'
        )

    def test_concentric_is_coincident_centres(self):
        text = emit_aidl(_golden_concentric(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((3.0 * inch, 2.0 * inch))\n'
            'C1 = Circle(O, 1.0 * inch)\n'
            'C2 = Circle(P, 2.0 * inch)\n'
            'AddConstraint(Coincident(O, P))\n'
        )
        assert 'Concentric' not in text

    def test_tangent_circle_line_golden(self):
        text = emit_aidl(_golden_tangent(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((6.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'O = Point((3.0 * inch, 2.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Tangent(C, L))\n'
        )

    def test_tangent_circle_circle_golden(self):
        sk = _sketch()
        o1 = sk.point(0.0 * inch, 0.0 * inch, name='O1')
        o2 = sk.point(4.0 * inch, 0.0 * inch, name='O2')
        c1 = sk.circle(o1, 1.0 * inch, name='C1')
        c2 = sk.circle(o2, 1.0 * inch, name='C2')
        sk.constrain(sk.tangent(c1, c2))
        text = emit_aidl(sk)
        assert 'AddConstraint(Tangent(C1, C2))\n' in text

    def test_on_curve_line_is_coincident(self):
        text = emit_aidl(_golden_on_curve_line(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'P = Point((2.0 * inch, 1.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Coincident(P, L))\n'
        )
        assert 'OnCurve' not in text
        assert 'PointOn' not in text

    def test_on_curve_circle_is_coincident(self):
        text = emit_aidl(_golden_on_curve_circle(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch))\n'
            'P = Point((2.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Coincident(P, C))\n'
        )
        assert 'OnCurve' not in text
        assert 'PointOn' not in text

    def test_construction_unwraps_for_midpoint(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        m = sk.point(1.0 * inch, 1.0 * inch, name='M')
        raw = sk.line(a, b, name='L')
        sk.constrain(sk.midpoint(m, sk.construction(raw)))
        text = emit_aidl(sk)
        assert 'AddConstraint(AtMidpoint(M, L))\n' in text
        assert 'construction' not in text

    def test_construction_unwraps_for_symmetric_about(self):
        sk = _sketch()
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        axis = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(5.0 * inch, 2.0 * inch, name='B')
        sk.constrain(sk.symmetric(
            sk.construction(a), sk.construction(b),
            about=sk.construction(axis),
        ))
        text = emit_aidl(sk)
        assert 'AddConstraint(Symmetric(A, B, axis))\n' in text
        assert 'construction' not in text

    def test_construction_unwraps_for_concentric(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 2.0 * inch, name='P')
        c1 = sk.circle(o, 1.0 * inch, name='C1')
        c2 = sk.circle(p, 2.0 * inch, name='C2')
        sk.constrain(sk.concentric(sk.construction(c1), sk.construction(c2)))
        text = emit_aidl(sk)
        assert 'AddConstraint(Coincident(O, P))\n' in text
        assert 'construction' not in text

    def test_skips_arc_tangent(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        arc = sk.arc(o, 1.0 * inch, name='R')
        sk.constrain(sk.tangent(arc, line))
        text = emit_aidl(sk)
        assert 'Tangent' not in text
        assert 'Arc' not in text
        assert 'R =' not in text

    def test_skips_equation_on_curve(self):
        sk = _sketch()
        p = sk.point(1.0 * inch, 1.0 * inch, name='P')
        curve = sk.curve_parametric(
            x=lambda t: t,
            y=lambda t: t,
            t=(0.0, 1.0),
            n=8,
            name='E1',
        )
        sk.constrain(sk.on_curve(p, curve))
        text = emit_aidl(sk)
        assert 'E1' not in text
        assert 'AddConstraint' not in text

    def test_skips_arc_concentric(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(3.0 * inch, 0.0 * inch, name='P')
        c = sk.circle(o, 1.0 * inch, name='C')
        arc = sk.arc(p, 1.0 * inch, name='R')
        sk.constrain(sk.concentric(c, arc))
        text = emit_aidl(sk)
        assert 'AddConstraint' not in text
        assert 'C = Circle(O, 1.0 * inch)\n' in text

    def test_unused_circle_is_emitted(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        sk.circle(o, 1.0 * inch, name='C')
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch))\n'
            'C = Circle(O, 1.0 * inch)\n'
        )


class TestStructureTree:

    def test_disjoint_groups_nest_as_structures(self):
        text = emit_aidl(_disjoint_hv(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch))\n'
            '    B = Point((4.0 * inch, 1.0 * inch))\n'
            '    L1 = Line(A, B)\n'
            '    AddConstraint(Horizontal(L1))\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    C = Point((0.0 * inch, 2.0 * inch))\n'
            '    D = Point((1.0 * inch, 5.0 * inch))\n'
            '    L2 = Line(C, D)\n'
            '    AddConstraint(Vertical(L2))\n'
        )

    def test_single_group_stays_flat(self):
        text = emit_aidl(_golden_horizontal(_sketch()))
        assert 'Structure' not in text
        assert 'with ' not in text

    def test_unconstrained_point_stays_on_the_solid(self):
        sk = _disjoint_hv(_sketch())
        sk.point(9.0 * inch, 9.0 * inch, name='E')
        text = emit_aidl(sk)
        assert text.startswith(
            'Solid("sketch")\n'
            'E = Point((9.0 * inch, 9.0 * inch))\n'
            'g0 = Structure("g0")\n'
        )
        assert '    E =' not in text

    def test_disjoint_midpoint_and_concentric_nest(self):
        text = emit_aidl(_disjoint_midpoint_concentric(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch))\n'
            '    B = Point((4.0 * inch, 0.0 * inch))\n'
            '    M = Point((1.0 * inch, 1.0 * inch))\n'
            '    L = Line(A, B)\n'
            '    AddConstraint(AtMidpoint(M, L))\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    O = Point((8.0 * inch, 0.0 * inch))\n'
            '    P = Point((10.0 * inch, 2.0 * inch))\n'
            '    C1 = Circle(O, 1.0 * inch)\n'
            '    C2 = Circle(P, 2.0 * inch)\n'
            '    AddConstraint(Coincident(O, P))\n'
        )

    def test_two_isolated_fixed_points_nest_as_structures(self):
        text = emit_aidl(_disjoint_fixed_points(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    B = Point((4.0 * inch, 2.0 * inch), fixed=True)\n'
        )

    def test_single_fixed_point_stays_flat(self):
        text = emit_aidl(_golden_fixed_point(_sketch()))
        assert 'Structure' not in text
        assert 'with ' not in text
        assert 'fixed=True' in text

    def test_disjoint_fixed_and_horizontal_nest(self):
        text = emit_aidl(_disjoint_fixed_and_horizontal(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    C = Point((8.0 * inch, 0.0 * inch))\n'
            '    D = Point((10.0 * inch, 0.0 * inch))\n'
            '    L = Line(C, D)\n'
            '    AddConstraint(Horizontal(L))\n'
        )


class TestDiameter:
    """``sk.radius`` on a circle → AIDL Diameter (unary; value is 2r)."""

    def test_radius_is_diameter(self):
        text = emit_aidl(_golden_radius(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Diameter(C, 4.0 * inch))\n'
        )

    def test_construction_unwraps_for_radius(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        raw = sk.circle(o, 1.0 * inch, name='C')
        sk.constrain(sk.radius(sk.construction(raw)) == 1.5 * inch)
        text = emit_aidl(sk)
        assert 'AddConstraint(Diameter(C, 3.0 * inch))\n' in text
        assert 'construction' not in text

    def test_skips_arc_radius(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        arc = sk.arc(o, 1.0 * inch, name='R')
        sk.constrain(sk.radius(arc) == 2.0 * inch)
        text = emit_aidl(sk)
        assert 'Diameter' not in text
        assert 'Arc' not in text
        assert 'R =' not in text


class TestLengthAngle:
    """``sk.length`` / ``sk.angle`` → AIDL Length / Angle (Jones et al.)."""

    def test_length_golden(self):
        text = emit_aidl(_golden_length(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Horizontal(L))\n'
            'AddConstraint(Length(L, 5.0 * inch))\n'
        )

    def test_angle_golden(self):
        text = emit_aidl(_golden_angle(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((1.0 * inch, 3.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Horizontal(L1))\n'
            'AddConstraint(Angle(L1, L2, 45.0 * degree))\n'
        )

    def test_unary_angle_from_x(self):
        text = emit_aidl(_golden_angle_from_x(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L, 30.0 * degree))\n'
        )

    def test_construction_unwraps_for_length(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        raw = sk.line(a, b, name='L')
        sk.constrain(sk.length(sk.construction(raw)) == 6.0 * inch)
        text = emit_aidl(sk)
        assert 'AddConstraint(Length(L, 6.0 * inch))\n' in text
        assert 'construction' not in text

    def test_construction_unwraps_for_angle(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(1.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(
            sk.angle(sk.construction(l1), sk.construction(l2)) == 90.0 * degree,
        )
        text = emit_aidl(sk)
        assert 'AddConstraint(Angle(L1, L2, 90.0 * degree))\n' in text
        assert 'construction' not in text

    def test_skips_length_without_value(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.length(line))
        text = emit_aidl(sk)
        assert 'Length' not in text
        assert 'L = Line(A, B)\n' in text

    def test_skips_angle_without_value(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(1.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.angle(l1, l2))
        text = emit_aidl(sk)
        assert 'Angle' not in text

    def test_length_uses_ambient_mm(self):
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        a = sk.point(0.0 * mm, 0.0 * mm, name='A')
        b = sk.point(10.0 * mm, 0.0 * mm, name='B')
        line = sk.line(a, b, name='L')
        sk.constrain(sk.length(line) == 25.0 * mm)
        text = emit_aidl(sk)
        assert 'AddConstraint(Length(L, 25.0 * mm))\n' in text
        assert 'inch' not in text

    def test_disjoint_lengths_nest_as_structures(self):
        text = emit_aidl(_disjoint_lengths(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch))\n'
            '    B = Point((4.0 * inch, 0.0 * inch))\n'
            '    L1 = Line(A, B)\n'
            '    AddConstraint(Length(L1, 5.0 * inch))\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    C = Point((8.0 * inch, 0.0 * inch))\n'
            '    D = Point((11.0 * inch, 0.0 * inch))\n'
            '    L2 = Line(C, D)\n'
            '    AddConstraint(Length(L2, 3.0 * inch))\n'
        )

    def test_does_not_solve_length_or_angle(self):
        for factory in (_golden_length, _golden_angle, _golden_angle_from_x):
            sk = factory(_sketch())
            assert getattr(sk, '_system_status', None) is None
            emit_aidl(sk)
            assert getattr(sk, '_system_status', None) is None


class TestStructureRoundTrip:
    """emit → parse_aidl shape. No exec. Pins the Structure tree."""

    def test_disjoint_hv_shape(self):
        shape = parse_aidl(emit_aidl(_disjoint_hv(_sketch())))
        assert shape['kind'] == 'Solid'
        assert shape['name'] == 'sketch'
        assert shape['entities'] == []
        assert shape['constraints'] == []
        assert [child['name'] for child in shape['children']] == ['g0', 'g1']
        g0, g1 = shape['children']
        assert g0['kind'] == 'Structure'
        assert [e['name'] for e in g0['entities']] == ['A', 'B', 'L1']
        assert [e['fixed'] for e in g0['entities']] == [False, False, False]
        assert g0['constraints'] == [{'ctor': 'Horizontal', 'args': ['L1']}]
        assert [e['name'] for e in g1['entities']] == ['C', 'D', 'L2']
        assert g1['constraints'] == [{'ctor': 'Vertical', 'args': ['L2']}]

    def test_disjoint_fixed_points_shape(self):
        shape = parse_aidl(emit_aidl(_disjoint_fixed_points(_sketch())))
        assert shape['kind'] == 'Solid'
        assert shape['constraints'] == []
        assert [child['name'] for child in shape['children']] == ['g0', 'g1']
        g0, g1 = shape['children']
        assert g0['entities'] == [{
            'kind': 'Point',
            'name': 'A',
            'fixed': True,
            'args': ['(0.0 * inch, 0.0 * inch)'],
        }]
        assert g0['constraints'] == []
        assert g1['entities'] == [{
            'kind': 'Point',
            'name': 'B',
            'fixed': True,
            'args': ['(4.0 * inch, 2.0 * inch)'],
        }]
        assert g1['constraints'] == []

    def test_disjoint_fixed_and_horizontal_shape(self):
        shape = parse_aidl(emit_aidl(_disjoint_fixed_and_horizontal(_sketch())))
        assert [child['name'] for child in shape['children']] == ['g0', 'g1']
        g0, g1 = shape['children']
        assert g0['entities'][0]['name'] == 'A'
        assert g0['entities'][0]['fixed'] is True
        assert g0['constraints'] == []
        assert [e['name'] for e in g1['entities']] == ['C', 'D', 'L']
        assert g1['constraints'] == [{'ctor': 'Horizontal', 'args': ['L']}]

    def test_flat_fixed_and_diameter_shape(self):
        shape = parse_aidl(emit_aidl(_golden_radius(_sketch())))
        assert shape['children'] == []
        assert [e['name'] for e in shape['entities']] == ['O', 'C']
        assert shape['entities'][0]['fixed'] is True
        assert shape['entities'][1]['kind'] == 'Circle'
        assert shape['entities'][1]['fixed'] is False
        assert shape['constraints'] == [{
            'ctor': 'Diameter',
            'args': ['C', '4.0 * inch'],
        }]

    def test_flat_length_shape(self):
        shape = parse_aidl(emit_aidl(_golden_length(_sketch())))
        assert shape['children'] == []
        assert [e['name'] for e in shape['entities']] == ['A', 'B', 'L']
        assert shape['constraints'] == [
            {'ctor': 'Horizontal', 'args': ['L']},
            {'ctor': 'Length', 'args': ['L', '5.0 * inch']},
        ]

    def test_flat_angle_shape(self):
        shape = parse_aidl(emit_aidl(_golden_angle(_sketch())))
        assert shape['children'] == []
        assert shape['constraints'] == [
            {'ctor': 'Horizontal', 'args': ['L1']},
            {'ctor': 'Angle', 'args': ['L1', 'L2', '45.0 * degree']},
        ]

    def test_disjoint_lengths_shape(self):
        shape = parse_aidl(emit_aidl(_disjoint_lengths(_sketch())))
        assert [child['name'] for child in shape['children']] == ['g0', 'g1']
        g0, g1 = shape['children']
        assert g0['constraints'] == [{
            'ctor': 'Length',
            'args': ['L1', '5.0 * inch'],
        }]
        assert g1['constraints'] == [{
            'ctor': 'Length',
            'args': ['L2', '3.0 * inch'],
        }]

    def test_construction_fixed_point_unwraps(self):
        """Factory refuses a wrapper; emit still unwraps a constructed expr."""
        sk = _sketch()
        a = sk.point(1.0 * inch, 0.0 * inch, name='A')
        sk.constrain(ConstraintExpr(kind='fixed_point', lhs=sk.construction(a)))
        text = emit_aidl(sk)
        assert 'A = Point((1.0 * inch, 0.0 * inch), fixed=True)\n' in text
        assert 'construction' not in text
        shape = parse_aidl(text)
        assert shape['entities'][0]['fixed'] is True
        assert shape['children'] == []


class TestEmitScope:

    def test_empty_sketch_is_just_the_solid(self):
        assert emit_aidl(_sketch()) == 'Solid("sketch")\n'

    def test_fixed_point_is_geometry_fixed(self):
        text = emit_aidl(_golden_fixed_point(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
        )
        assert 'AddConstraint(Fixed' not in text
        assert 'fixed_point' not in text

    def test_supporting_goldens_spell_fixed_on_the_point(self):
        text = emit_aidl(_golden_equal(_sketch()))
        assert 'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n' in text
        assert 'AddConstraint(Fixed' not in text
        assert 'fixed_point' not in text
        assert 'Horizontal' in text
        mid = emit_aidl(_golden_midpoint(_sketch()))
        assert 'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n' in mid
        assert 'AtMidpoint' in mid

    def test_does_not_diagnose_or_solve(self):
        sk = _golden_coincident(_sketch())
        assert getattr(sk, '_system_status', None) is None
        emit_aidl(sk)
        assert getattr(sk, '_system_status', None) is None

    def test_rank_diagnosis_on_the_goldens_is_unchanged(self):
        """#655 still owns under/over/well. Emit does not move the enum."""
        assert diagnose_sketch(_golden_coincident(_sketch())) is (
            ConstraintSystemStatus.WELL_CONSTRAINED)
        assert diagnose_sketch(_golden_distance(_sketch())) is (
            ConstraintSystemStatus.WELL_CONSTRAINED)
        # Horizontal / vertical pin one axis; the other coord stays free.
        assert diagnose_sketch(_golden_horizontal(_sketch())) is (
            ConstraintSystemStatus.UNDERCONSTRAINED)
        assert diagnose_sketch(_golden_vertical(_sketch())) is (
            ConstraintSystemStatus.UNDERCONSTRAINED)
        free = _sketch()
        free.point(1.0 * inch, 0.0 * inch, name='A')
        assert diagnose_sketch(free) is ConstraintSystemStatus.UNDERCONSTRAINED
        over = _sketch()
        a = over.point(0.0 * inch, 0.0 * inch, name='A')
        b = over.point(2.0 * inch, 0.0 * inch, name='B')
        over.constrain(
            over.fixed_point(a), over.fixed_point(b), over.coincident(a, b),
        )
        assert diagnose_sketch(over) is ConstraintSystemStatus.OVERCONSTRAINED

    def test_chrome_still_consumes_diagnose(self):
        """Overlay chrome reads diagnose_sketch, not the DSL string."""
        well = _golden_distance(_sketch())
        assert status_for_sketch(well) is ConstraintSystemStatus.WELL_CONSTRAINED
        assert diagnose_sketch(well) is ConstraintSystemStatus.WELL_CONSTRAINED
        text = emit_aidl(well)
        assert 'Horizontal' in text
        assert 'Distance' in text
        assert status_for_sketch(well) is ConstraintSystemStatus.WELL_CONSTRAINED

        under = _golden_horizontal(_sketch())
        assert status_for_sketch(under) is (
            ConstraintSystemStatus.UNDERCONSTRAINED)
        emit_aidl(under)
        assert status_for_sketch(under) is (
            ConstraintSystemStatus.UNDERCONSTRAINED)


class TestCompositional:
    """Above / LeftOf / Taller / Inside / Centered (Jones et al.)."""

    def test_above_golden(self):
        text = emit_aidl(_golden_above(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 4.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch))\n'
            'AddConstraint(Above(A, B))\n'
        )

    def test_left_of_golden(self):
        text = emit_aidl(_golden_left_of(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'AddConstraint(LeftOf(A, B))\n'
        )

    def test_above_min_gap_golden(self):
        """Authored third-arg is the Quantity in sketch units."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(a, b, 0.375 * inch))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 4.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch))\n'
            'AddConstraint(Above(A, B, 0.375 * inch))\n'
        )

    def test_left_of_min_gap_golden(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.left_of(a, b, 0.25 * inch))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((4.0 * inch, 0.0 * inch))\n'
            'AddConstraint(LeftOf(A, B, 0.25 * inch))\n'
        )

    def test_zero_min_gap_stays_two_arg(self):
        """A zero authored gap is flush — do not write a fake 0.0 * inch."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(a, b, 0.0 * inch))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 4.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch))\n'
            'AddConstraint(Above(A, B))\n'
        )

    def test_mm_min_gap_emits_sketch_units(self):
        sk = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        a = sk.point(0.0 * mm, 10.0 * mm, name='A')
        b = sk.point(0.0 * mm, 0.0 * mm, name='B')
        sk.constrain(sk.above(a, b, 5.0 * mm))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * mm, 10.0 * mm))\n'
            'B = Point((0.0 * mm, 0.0 * mm))\n'
            'AddConstraint(Above(A, B, 5.0 * mm))\n'
        )

    def test_taller_golden(self):
        text = emit_aidl(_golden_taller(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Taller(L1, L2))\n'
        )

    def test_taller_size_delta_golden(self):
        """Authored third-arg is the Quantity in sketch units."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.taller(l1, l2, 0.375 * inch))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 4.0 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 1.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Taller(L1, L2, 0.375 * inch))\n'
        )

    def test_inside_golden(self):
        text = emit_aidl(_golden_inside(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 1.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch))\n'
            'inner = Circle(A, 0.5 * inch)\n'
            'outer = Circle(B, 2.0 * inch)\n'
            'AddConstraint(Inside(inner, outer))\n'
        )

    def test_inside_clearance_golden(self):
        sk = _sketch()
        a = sk.point(1.0 * inch, 1.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        inner = sk.circle(a, 0.5 * inch, name='inner')
        outer = sk.circle(b, 2.0 * inch, name='outer')
        sk.constrain(sk.inside(inner, outer, 0.25 * inch))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((1.0 * inch, 1.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch))\n'
            'inner = Circle(A, 0.5 * inch)\n'
            'outer = Circle(B, 2.0 * inch)\n'
            'AddConstraint(Inside(inner, outer, 0.25 * inch))\n'
        )

    def test_zero_taller_delta_stays_two_arg(self):
        """A zero authored size-delta is flush — do not write 0.0 * inch."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.taller(l1, l2, 0.0 * inch))
        text = emit_aidl(sk)
        assert 'AddConstraint(Taller(L1, L2))\n' in text
        assert '0.0 * inch' not in text.split('AddConstraint')[-1]

    def test_centered_golden(self):
        text = emit_aidl(_golden_centered(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'B = Point((0.0 * inch, 0.0 * inch))\n'
            'inner = Circle(A, 0.5 * inch)\n'
            'outer = Circle(B, 2.0 * inch)\n'
            'AddConstraint(Centered(inner, outer))\n'
        )

    def test_construction_unwraps_for_above(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(sk.construction(a), sk.construction(b)))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(A, B))\n' in text
        assert 'construction' not in text

    def test_skips_arc_above(self):
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(0.0 * inch, 4.0 * inch, name='P')
        arc = sk.arc(o, 1.0 * inch, name='R')
        sk.constrain(sk.above(p, arc))
        text = emit_aidl(sk)
        assert 'Above' not in text
        assert 'Arc' not in text

    def test_does_not_union_disjoint_groups(self):
        text = emit_aidl(_disjoint_hv_above(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch))\n'
            '    B = Point((4.0 * inch, 1.0 * inch))\n'
            '    L1 = Line(A, B)\n'
            '    AddConstraint(Horizontal(L1))\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    C = Point((0.0 * inch, 2.0 * inch))\n'
            '    D = Point((1.0 * inch, 5.0 * inch))\n'
            '    L2 = Line(C, D)\n'
            '    AddConstraint(Vertical(L2))\n'
            'AddConstraint(Above(g1, g0))\n'
        )

    def test_inside_does_not_union_disjoint_groups(self):
        text = emit_aidl(_disjoint_hv_inside(_sketch()))
        assert text == (
            'Solid("sketch")\n'
            'g0 = Structure("g0")\n'
            'with g0:\n'
            '    A = Point((0.0 * inch, 0.0 * inch))\n'
            '    B = Point((4.0 * inch, 1.0 * inch))\n'
            '    L1 = Line(A, B)\n'
            '    AddConstraint(Horizontal(L1))\n'
            'g1 = Structure("g1")\n'
            'with g1:\n'
            '    C = Point((0.0 * inch, 2.0 * inch))\n'
            '    D = Point((1.0 * inch, 5.0 * inch))\n'
            '    L2 = Line(C, D)\n'
            '    AddConstraint(Vertical(L2))\n'
            'AddConstraint(Inside(g1, g0))\n'
        )

    def test_does_not_solve_compositional(self):
        sk = _golden_above(_sketch())
        assert getattr(sk, '_system_status', None) is None
        emit_aidl(sk)
        assert getattr(sk, '_system_status', None) is None
        assert diagnose_sketch(sk) is ConstraintSystemStatus.UNDERCONSTRAINED

    def test_authored_point_taller_still_emits(self):
        """Author-written mixed/point Taller is written — not invented."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 4.0 * inch, name='D')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.taller(a, l2))
        text = emit_aidl(sk)
        assert text == (
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch))\n'
            'C = Point((2.0 * inch, 0.0 * inch))\n'
            'D = Point((2.0 * inch, 4.0 * inch))\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(Taller(A, L2))\n'
        )

    def test_authored_line_line_inside_still_emits(self):
        """Author-written line-line Inside is written — not an AABB nest."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.inside(l2, l1))
        text = emit_aidl(sk)
        assert 'AddConstraint(Inside(L2, L1))\n' in text

    def test_authored_point_centered_still_emits(self):
        """Author-written mixed/point Centered is written — not a bbox centre."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 1.0 * inch, name='P')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(sk.centered(p, outer))
        text = emit_aidl(sk)
        assert 'AddConstraint(Centered(P, outer))\n' in text

    def test_authored_line_circle_above_still_emits(self):
        """Author-written mixed/line-circle Above is written — not an AABB hinge."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 1.0 * inch, name='B')
        o = sk.point(3.0 * inch, 4.0 * inch, name='O')
        l1 = sk.line(a, b, name='L1')
        outer = sk.circle(o, 2.0 * inch, name='outer')
        sk.constrain(sk.above(l1, outer))
        text = emit_aidl(sk)
        assert 'AddConstraint(Above(L1, outer))\n' in text
        assert 'Above' in text

    def test_authored_point_circle_leftof_still_emits(self):
        """Author-written mixed point/circle LeftOf is written — not a bbox."""
        sk = _sketch()
        a = sk.point(4.0 * inch, 0.0 * inch, name='A')
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        outer = sk.circle(o, 1.0 * inch, name='outer')
        sk.constrain(sk.left_of(a, outer))
        text = emit_aidl(sk)
        assert 'AddConstraint(LeftOf(A, outer))\n' in text


class TestHoleConstructor:
    """``Part.hole`` → AIDL ``Hole`` (Jones et al.; deGravity/aidl)."""

    def test_hole_golden(self):
        text = emit_aidl(_plate_with_hole())
        assert text == (
            'Solid("plate")\n'
            'o = Point((0.0 * mm, 0.0 * mm))\n'
            'c = Circle(o, 30.0 * mm)\n'
            'Hole1 = Hole("Hole1")\n'
            'with Hole1:\n'
            '    Hole1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    Hole1_circ = Circle(Hole1_ctr, 4.5 * mm)\n'
            '    AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n'
        )

    def test_hole_shape(self):
        shape = parse_aidl(emit_aidl(_plate_with_hole()))
        assert shape['kind'] == 'Solid'
        assert shape['name'] == 'plate'
        assert [e['name'] for e in shape['entities']] == ['o', 'c']
        assert [child['kind'] for child in shape['children']] == ['Hole']
        hole = shape['children'][0]
        assert hole['name'] == 'Hole1'
        assert [e['name'] for e in hole['entities']] == [
            'Hole1_ctr', 'Hole1_circ']
        assert hole['constraints'] == [{
            'ctor': 'Diameter',
            'args': ['Hole1_circ', '9.0 * mm'],
        }]

    def test_part_without_holes_is_just_the_solid(self):
        part = Part(name='bare', units=UnitSystem('mm', 'degree'),
                    material=Material.aluminum(), registry=ColorRegistry())
        assert emit_aidl(part) == 'Solid("bare")\n'


class TestHoleCboreCskDiameterHonesty:
    """``Part.hole`` cbore/csk emit stays Hole + Diameter — no sibling invent.

    Wave 200 pins the established #722 / #1297 Hole ctor (one
    node per ``Part.hole``). Counterbore / countersink circles
    fold into that Hole as sibling ``Diameter`` from the pocket
    stamps. A second ``Hole()`` ctor is not invented. OnCurve /
    Radius / Coincident / Length / Fixed / Distance / Equal /
    Angle / Tangent / Concentric / bore Diameter-on-the-pocket
    are not invented. Consume lives in ``tests/test_aidl_solve.py``.
    """

    def test_counterbore_emits_pocket_diameter_on_the_same_hole(self):
        text = emit_aidl(_plate_with_counterbore())
        assert text == (
            'Solid("plate")\n'
            'o = Point((0.0 * mm, 0.0 * mm))\n'
            'c = Circle(o, 30.0 * mm)\n'
            'CBore1 = Hole("CBore1")\n'
            'with CBore1:\n'
            '    CBore1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    CBore1_circ = Circle(CBore1_ctr, 4.5 * mm)\n'
            '    AddConstraint(Diameter(CBore1_circ, 9.0 * mm))\n'
            '    CBore1_counterbore_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    CBore1_counterbore_circ = Circle('
            'CBore1_counterbore_ctr, 7.0 * mm)\n'
            '    AddConstraint(Diameter(CBore1_counterbore_circ, 14.0 * mm))\n'
        )

    def test_countersink_emits_pocket_diameter_on_the_same_hole(self):
        text = emit_aidl(_plate_with_countersink())
        assert text == (
            'Solid("plate")\n'
            'o = Point((0.0 * mm, 0.0 * mm))\n'
            'c = Circle(o, 30.0 * mm)\n'
            'CSink1 = Hole("CSink1")\n'
            'with CSink1:\n'
            '    CSink1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    CSink1_circ = Circle(CSink1_ctr, 4.5 * mm)\n'
            '    AddConstraint(Diameter(CSink1_circ, 9.0 * mm))\n'
            '    CSink1_countersink_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    CSink1_countersink_circ = Circle('
            'CSink1_countersink_ctr, 8.0 * mm)\n'
            '    AddConstraint(Diameter(CSink1_countersink_circ, 16.0 * mm))\n'
        )

    def test_counterbore_shape_is_one_hole_two_diameters(self):
        shape = parse_aidl(emit_aidl(_plate_with_counterbore()))
        assert [child['kind'] for child in shape['children']] == ['Hole']
        hole = shape['children'][0]
        assert hole['name'] == 'CBore1'
        assert [e['name'] for e in hole['entities']] == [
            'CBore1_ctr', 'CBore1_circ',
            'CBore1_counterbore_ctr', 'CBore1_counterbore_circ',
        ]
        assert hole['constraints'] == [
            {'ctor': 'Diameter', 'args': ['CBore1_circ', '9.0 * mm']},
            {'ctor': 'Diameter',
             'args': ['CBore1_counterbore_circ', '14.0 * mm']},
        ]
        assert [e['name'] for e in shape['entities']] == ['o', 'c']

    def test_countersink_shape_is_one_hole_two_diameters(self):
        shape = parse_aidl(emit_aidl(_plate_with_countersink()))
        assert [child['kind'] for child in shape['children']] == ['Hole']
        hole = shape['children'][0]
        assert hole['constraints'] == [
            {'ctor': 'Diameter', 'args': ['CSink1_circ', '9.0 * mm']},
            {'ctor': 'Diameter',
             'args': ['CSink1_countersink_circ', '16.0 * mm']},
        ]

    def test_simple_bore_emit_is_unchanged_sibling_of_1297(self):
        """#1297 / #722 simple Hole + Diameter stays one circle."""
        text = emit_aidl(_plate_with_hole())
        assert text == (
            'Solid("plate")\n'
            'o = Point((0.0 * mm, 0.0 * mm))\n'
            'c = Circle(o, 30.0 * mm)\n'
            'Hole1 = Hole("Hole1")\n'
            'with Hole1:\n'
            '    Hole1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    Hole1_circ = Circle(Hole1_ctr, 4.5 * mm)\n'
            '    AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n'
        )
        assert 'counterbore' not in text
        assert 'countersink' not in text


class TestHoleTappedDiameterHonesty:
    """``Part.hole`` tapped emit stays Hole + tap-drill Diameter.

    Wave 201 leftover after #1301 cbore/csk: tapped is the
    remaining stamped ``HOLE_KINDS`` child. Spotface is not
    a ``Part.hole`` kind and is not invented. Emit stays
    one ``Hole()`` + ``Diameter`` from tap-drill
    ``hole_diameter_si`` — not clearance, thread major,
    thread minor, or a second ctor. Consume lives in
    ``tests/test_aidl_solve.py``.
    """

    def test_tapped_emits_tap_drill_diameter_on_the_bore_circle(self):
        text = emit_aidl(_plate_with_tapped())
        assert text == (
            'Solid("plate")\n'
            'o = Point((0.0 * mm, 0.0 * mm))\n'
            'c = Circle(o, 30.0 * mm)\n'
            'Tap1 = Hole("Tap1")\n'
            'with Tap1:\n'
            '    Tap1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '    Tap1_bore = Circle(Tap1_ctr, 3.4 * mm)\n'  # re-pinned for ISO tap drill D-P
            '    AddConstraint(Diameter(Tap1_bore, 6.8 * mm))\n'  # re-pinned for ISO tap drill D-P
        )

    def test_tapped_shape_is_one_hole_one_tap_drill_diameter(self):
        shape = parse_aidl(emit_aidl(_plate_with_tapped()))
        assert [child['kind'] for child in shape['children']] == ['Hole']
        hole = shape['children'][0]
        assert hole['name'] == 'Tap1'
        assert [e['name'] for e in hole['entities']] == [
            'Tap1_ctr', 'Tap1_bore']
        assert hole['constraints'] == [
            {'ctor': 'Diameter', 'args': ['Tap1_bore', '6.8 * mm']},  # re-pinned for ISO tap drill D-P
        ]
        assert [e['name'] for e in shape['entities']] == ['o', 'c']

    def test_simple_and_cbore_csk_emit_stay_siblings(self):
        """#1297 / #1301 / #722 emit stay put beside the tapped leftover."""
        simple = emit_aidl(_plate_with_hole())
        assert 'AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in simple
        assert 'Tap1_bore' not in simple
        cbore = emit_aidl(_plate_with_counterbore())
        assert (
            'AddConstraint(Diameter(CBore1_counterbore_circ, 14.0 * mm))\n'
            in cbore)
        csk = emit_aidl(_plate_with_countersink())
        assert (
            'AddConstraint(Diameter(CSink1_countersink_circ, 16.0 * mm))\n'
            in csk)


class TestDrawingRootHoleDiameterHonesty:
    """Drawing emit never invents a Drawing-root Hole().

    Wave 202 leftover after #1310 tapped: ``HOLE_KINDS`` Diameter
    seats are closed. Drawing-root Hole is the first unused
    leftover — consume of authored Drawing-root Hole
    ``Diameter`` lives in ``tests/test_aidl_solve.py``. Emit
    of a Kenforma Drawing stays Solid-child Hole (established
    #725 / #722). A second Hole() on the Drawing root, OnCurve,
    Radius, Length, Angle, or mates are not invented.
    """

    def test_drawing_of_a_part_keeps_hole_under_solid(self):
        """#725 Drawing + #722 Hole stay Solid-child — no root Hole()."""
        text = emit_aidl(_sheet_drawing(_plate_with_hole()))
        assert text == (
            'Drawing("sheet")\n'
            'plate = Solid("plate")\n'
            'with plate:\n'
            '    o = Point((0.0 * mm, 0.0 * mm))\n'
            '    c = Circle(o, 30.0 * mm)\n'
            '    Hole1 = Hole("Hole1")\n'
            '    with Hole1:\n'
            '        Hole1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '        Hole1_circ = Circle(Hole1_ctr, 4.5 * mm)\n'
            '        AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n'
        )
        assert text.count(' = Hole(') == 1
        assert not text.startswith('Drawing("sheet")\nHole1 = Hole(')

    def test_drawing_of_tapped_keeps_hole_under_solid(self):
        """#1310 tapped Diameter stays under the Solid, not the Drawing."""
        text = emit_aidl(_sheet_drawing(_plate_with_tapped()))
        assert 'plate = Solid("plate")\n' in text
        assert 'Tap1 = Hole("Tap1")\n' in text
        assert 'AddConstraint(Diameter(Tap1_bore, 6.8 * mm))\n' in text
        shape = parse_aidl(text)
        assert [child['kind'] for child in shape['children']] == ['Solid']
        assert [c['kind'] for c in shape['children'][0]['children']] == [
            'Hole']


class TestArcHonesty:
    """Kenforma SketchArc emit stays skipped — no invented Arc().

    Wave 203 leftover after #1321 Drawing-root Hole Diameter:
    ``HOLE_KINDS`` Diameter seats are closed. Spotface is not
    a ``Part.hole`` kind. Assembly Hole stays skipped.
    Arc is the first unused leftover (Jones et al.;
    deGravity/aidl ``Arc(center, start, end)``). Consume of
    authored Arc lives in ``tests/test_aidl_solve.py``.
    Emit of ``sk.arc`` does not invent named start / end
    points, ``Arc()``, Circle, Diameter, Radius, OnCurve,
    or Hole Diameter.
    """

    def test_sk_arc_emit_stays_skipped(self):
        """Kenforma SketchArc has no named start/end — do not invent Arc()."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        arc = sk.arc(o, 1.0 * inch, name='R')
        sk.constrain(sk.radius(arc) == 2.0 * inch)
        text = emit_aidl(sk)
        assert 'Arc(' not in text
        assert 'R =' not in text
        assert 'AddConstraint(Radius' not in text
        assert 'OnCurve' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_on_curve_arc_does_not_invent_oncurve_or_arc(self):
        """Emit of sk.on_curve(arc) stays skip — Coincident/OnCurve not invented."""
        sk = _sketch()
        o = sk.point(0.0 * inch, 0.0 * inch, name='O')
        p = sk.point(2.0 * inch, 0.0 * inch, name='P')
        arc = sk.arc(o, 1.0 * inch, name='R')
        sk.constrain(sk.on_curve(p, arc))
        text = emit_aidl(sk)
        assert 'Arc(' not in text
        assert 'AddConstraint(OnCurve' not in text
        assert 'AddConstraint(PointOn' not in text
        assert 'AddConstraint(Coincident' not in text
        assert 'Hole(' not in text


class TestEqualLengthHonesty:
    """Kenforma sk.equal emit stays Equal — no invented EqualLength.

    Wave 204 leftover after #1328 Arc: EqualLength is the
    first unused deGravity/aidl constraint leftover.
    Consume of authored EqualLength lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.equal``
    does not invent ``EqualLength``, Length, Diameter,
    Tangent, Radius, or Hole Diameter. Spotface is not
    a ``Part.hole`` kind.
    """

    def test_sk_equal_emit_stays_equal_not_equallength(self):
        """Kenforma sk.equal spells Equal — do not invent EqualLength()."""
        text = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in text
        assert 'EqualLength' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text


class TestEqualRadiusHonesty:
    """Kenforma sk.equal emit stays Equal — no invented EqualRadius.

    Wave 205 leftover after #1332 EqualLength: EqualRadius is
    the first unused deGravity/aidl constraint leftover.
    Consume of authored EqualRadius lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.equal``
    does not invent ``EqualRadius``, EqualLength, Length,
    Diameter, Tangent, Radius, or Hole Diameter. Spotface
    is not a ``Part.hole`` kind.
    """

    def test_sk_equal_emit_stays_equal_not_equalradius(self):
        """Kenforma sk.equal spells Equal — do not invent EqualRadius()."""
        text = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in text
        assert 'EqualRadius' not in text
        assert 'EqualLength' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_parse_recovers_authored_equalradius_without_alias_invent(self):
        """Authored EqualRadius is parsed; Equal / Radius / Diameter stay uninvented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'P = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C1 = Circle(O, 2.0 * inch)\n'
            'C2 = Circle(P, 1.0 * inch)\n'
            'AddConstraint(EqualRadius(C1, C2))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'EqualRadius',
            'args': ['C1', 'C2'],
        }]
        emitted = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in emitted
        assert 'EqualRadius' not in emitted


class TestEqualAngleHonesty:
    """Kenforma sk.angle emit stays Angle — no invented EqualAngle.

    Wave 206 leftover after #1340 EqualRadius: EqualAngle is
    the first unused deGravity/aidl constraint leftover.
    Consume of authored EqualAngle lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.angle``
    does not invent ``EqualAngle``, Equal, EqualLength,
    EqualRadius, Length, or Hole Diameter. Emit of
    ``sk.equal_angle`` stays skipped. Spotface is not
    a ``Part.hole`` kind.
    """

    def test_sk_angle_emit_stays_angle_not_equalangle(self):
        """Kenforma sk.angle spells Angle — do not invent EqualAngle()."""
        text = emit_aidl(_golden_angle(_sketch()))
        assert 'AddConstraint(Angle(L1, L2, 45.0 * degree))\n' in text
        assert 'EqualAngle' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_equal_angle_emit_stays_skipped(self):
        """Kenforma sk.equal_angle has no AIDL emit — do not invent EqualAngle()."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 4.0 * inch, name='C')
        d = sk.point(0.0 * inch, 1.0 * inch, name='D')
        e = sk.point(4.0 * inch, 1.0 * inch, name='E')
        f = sk.point(0.0 * inch, 5.0 * inch, name='F')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(a, c, name='L2')
        l3 = sk.line(d, e, name='L3')
        l4 = sk.line(d, f, name='L4')
        sk.constrain(sk.equal_angle(l1, l2, l3, l4))
        text = emit_aidl(sk)
        assert 'EqualAngle' not in text
        assert 'AddConstraint(Angle' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_parse_recovers_authored_equalangle_without_alias_invent(self):
        """Authored EqualAngle is parsed; Angle / Equal stay uninvented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'D = Point((0.0 * inch, 1.0 * inch), fixed=True)\n'
            'E = Point((4.0 * inch, 1.0 * inch), fixed=True)\n'
            'F = Point((0.0 * inch, 5.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(A, C)\n'
            'L3 = Line(D, E)\n'
            'L4 = Line(D, F)\n'
            'AddConstraint(EqualAngle(L1, L2, L3, L4))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'EqualAngle',
            'args': ['L1', 'L2', 'L3', 'L4'],
        }]
        emitted = emit_aidl(_golden_angle(_sketch()))
        assert 'AddConstraint(Angle(L1, L2, 45.0 * degree))\n' in emitted
        assert 'EqualAngle' not in emitted


class TestEqualPointLineDistanceHonesty:
    """Kenforma sk.distance emit stays Equation(Distance) — no invented EPLD.

    Wave 207 leftover after #1350 EqualAngle: EqualPointLineDistance
    is the first unused deGravity/aidl constraint leftover.
    Consume of authored EqualPointLineDistance lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.distance``
    does not invent ``EqualPointLineDistance``, Equal,
    EqualLength, EqualRadius, EqualAngle, Length, or Hole
    Diameter. Emit of ``sk.equal_point_line_distance``
    stays skipped. Spotface is not a ``Part.hole`` kind.
    """

    def test_sk_distance_emit_stays_equation_not_epld(self):
        """Kenforma sk.distance spells Equation(Distance) — do not invent EPLD."""
        text = emit_aidl(_golden_distance(_sketch()))
        assert 'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n' in text
        assert 'EqualPointLineDistance' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_equal_point_line_distance_emit_stays_skipped(self):
        """Kenforma sk.equal_point_line_distance has no AIDL emit."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 4.0 * inch, name='C')
        d = sk.point(4.0 * inch, 4.0 * inch, name='D')
        p = sk.point(1.0 * inch, 3.0 * inch, name='P')
        q = sk.point(2.0 * inch, 5.0 * inch, name='Q')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.equal_point_line_distance(p, l1, q, l2))
        text = emit_aidl(sk)
        assert 'EqualPointLineDistance' not in text
        assert 'AddConstraint(Equation(Distance' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_parse_recovers_authored_epld_without_alias_invent(self):
        """Authored EqualPointLineDistance is parsed; Distance / Equal stay uninvented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L1 = Line(A, B)\n'
            'C = Point((0.0 * inch, 4.0 * inch), fixed=True)\n'
            'D = Point((4.0 * inch, 4.0 * inch), fixed=True)\n'
            'L2 = Line(C, D)\n'
            'P = Point((1.0 * inch, 3.0 * inch))\n'
            'Q = Point((2.0 * inch, 5.0 * inch), fixed=True)\n'
            'AddConstraint(EqualPointLineDistance(P, L1, Q, L2))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'EqualPointLineDistance',
            'args': ['P', 'L1', 'Q', 'L2'],
        }]
        emitted = emit_aidl(_golden_distance(_sketch()))
        assert 'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n' in emitted
        assert 'EqualPointLineDistance' not in emitted


class TestLengthRatioHonesty:
    """Kenforma sk.equal / sk.length emit stay Equal / Length — no invented LengthRatio.

    Wave 208 leftover after #1356 EqualPointLineDistance: LengthRatio
    is the first unused deGravity/aidl constraint leftover.
    Consume of authored LengthRatio lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.equal``
    and ``sk.length`` does not invent ``LengthRatio``,
    EqualLength, EqualRadius, EqualAngle, Distance, or
    Hole Diameter. Emit of ``sk.length_ratio`` stays
    skipped. Spotface is not a ``Part.hole`` kind.
    """

    def test_sk_equal_emit_stays_equal_not_lengthratio(self):
        """Kenforma sk.equal spells Equal — do not invent LengthRatio()."""
        text = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in text
        assert 'LengthRatio' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_length_emit_stays_length_not_lengthratio(self):
        """Kenforma sk.length spells Length — do not invent LengthRatio()."""
        text = emit_aidl(_golden_length(_sketch()))
        assert 'AddConstraint(Length(L, 5.0 * inch))\n' in text
        assert 'LengthRatio' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_length_ratio_emit_stays_skipped(self):
        """Kenforma sk.length_ratio has no AIDL emit — do not invent LengthRatio()."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.length_ratio(l1, l2, 2.0))
        text = emit_aidl(sk)
        assert 'LengthRatio' not in text
        assert 'AddConstraint(Equal' not in text
        assert 'AddConstraint(Length' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_parse_recovers_authored_lengthratio_without_alias_invent(self):
        """Authored LengthRatio is parsed; Equal / Length stay uninvented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Point((0.0 * inch, 2.0 * inch), fixed=True)\n'
            'D = Point((2.0 * inch, 2.0 * inch))\n'
            'L1 = Line(A, B)\n'
            'L2 = Line(C, D)\n'
            'AddConstraint(LengthRatio(L1, L2, 2.0))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'LengthRatio',
            'args': ['L1', 'L2', '2.0'],
        }]
        emitted = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in emitted
        assert 'LengthRatio' not in emitted


class TestEquationHonesty:
    """Kenforma sk.distance emit stays Equation(Distance) — no invented leftovers.

    Wave 210 leftover after #1365 LengthRatio: Equation is
    the unused ``_SOLVE_CTORS`` leftover (``Equation not
    consumed this slice``). Consume of authored
    ``Equation(Distance == span)`` lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.distance``
    stays ``Equation(Distance)`` and does not invent
    ``Equation(Length)``, ``Equation(Equal)``,
    ``Equation(LengthRatio)``, EqualLength, EqualRadius,
    EqualAngle, or Hole Diameter. Emit of ``sk.length``
    stays ``Length``. Spotface is not a ``Part.hole`` kind.
    """

    def test_sk_distance_emit_stays_equation_distance(self):
        """Kenforma sk.distance spells Equation(Distance) — do not invent leftovers."""
        text = emit_aidl(_golden_distance(_sketch()))
        assert 'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n' in text
        assert 'Equation(Length' not in text
        assert 'Equation(Equal' not in text
        assert 'LengthRatio' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_length_emit_stays_length_not_equation(self):
        """Kenforma sk.length spells Length — do not invent Equation(Length)."""
        text = emit_aidl(_golden_length(_sketch()))
        assert 'AddConstraint(Length(L, 5.0 * inch))\n' in text
        assert 'Equation(Length' not in text
        assert 'Equation(' not in text
        assert 'LengthRatio' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_equal_emit_stays_equal_not_equation(self):
        """Kenforma sk.equal spells Equal — do not invent Equation(Equal)."""
        text = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in text
        assert 'Equation(Equal' not in text
        assert 'LengthRatio' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_length_ratio_emit_stays_skipped_not_equation(self):
        """Kenforma sk.length_ratio has no AIDL emit — do not invent Equation(LengthRatio)."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.length_ratio(l1, l2, 2.0))
        text = emit_aidl(sk)
        assert 'Equation(' not in text
        assert 'LengthRatio' not in text
        assert 'AddConstraint(Equal' not in text
        assert 'AddConstraint(Length' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_parse_recovers_authored_equation_without_alias_invent(self):
        """Authored Equation is parsed; Length / Equal stay uninvented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((2.0 * inch, 0.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Equation(Distance(A, B) == 5.0 * inch))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'Equation',
            'args': ['Distance(A, B) == 5.0 * inch'],
        }]
        emitted = emit_aidl(_golden_length(_sketch()))
        assert 'AddConstraint(Length(L, 5.0 * inch))\n' in emitted
        assert 'Equation(Length' not in emitted


class TestHorizontallySymmetricHonesty:
    """Kenforma sk.symmetric emit stays Symmetric — no invented HorizontallySymmetric.

    Wave 211 leftover after #1380 Equation: HorizontallySymmetric
    is the next unused deGravity/aidl constraint leftover.
    Consume of authored HorizontallySymmetric lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.symmetric``
    does not invent ``HorizontallySymmetric``, Coincident,
    Horizontal, Vertical, or Hole Diameter. Emit of
    ``sk.horizontally_symmetric`` stays skipped. Spotface
    is not a ``Part.hole`` kind.
    """

    def test_sk_symmetric_emit_stays_symmetric_not_hs(self):
        """Kenforma sk.symmetric spells Symmetric — do not invent HorizontallySymmetric()."""
        sk = _sketch()
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        axis = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        sk.constrain(sk.symmetric(a, b, about=axis))
        text = emit_aidl(sk)
        assert 'AddConstraint(Symmetric(A, B, axis))\n' in text
        assert 'HorizontallySymmetric' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_horizontally_symmetric_emit_stays_skipped(self):
        """Kenforma sk.horizontally_symmetric has no AIDL emit — do not invent it."""
        sk = _sketch()
        a = sk.point(2.0 * inch, 1.0 * inch, name='A')
        b = sk.point(3.0 * inch, 3.0 * inch, name='B')
        sk.constrain(sk.horizontally_symmetric(a, b))
        text = emit_aidl(sk)
        assert 'HorizontallySymmetric' not in text
        assert 'AddConstraint(Symmetric' not in text
        assert 'AddConstraint(Coincident' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text


class TestVerticallySymmetricHonesty:
    """Kenforma sk.symmetric emit stays Symmetric — no invented VerticallySymmetric.

    Wave 212 leftover after #1385 HorizontallySymmetric:
    VerticallySymmetric is the next unused deGravity/aidl
    constraint leftover (before Orthogonal / LengthDifference).
    Consume of authored VerticallySymmetric lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.symmetric``
    does not invent ``VerticallySymmetric``, Coincident,
    Horizontal, Vertical, HorizontallySymmetric, or Hole
    Diameter. Emit of ``sk.vertically_symmetric`` stays
    skipped. Spotface is not a ``Part.hole`` kind.
    """

    def test_sk_symmetric_emit_stays_symmetric_not_vs(self):
        """Kenforma sk.symmetric spells Symmetric — do not invent VerticallySymmetric()."""
        sk = _sketch()
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        axis = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        sk.constrain(sk.symmetric(a, b, about=axis))
        text = emit_aidl(sk)
        assert 'AddConstraint(Symmetric(A, B, axis))\n' in text
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_vertically_symmetric_emit_stays_skipped(self):
        """Kenforma sk.vertically_symmetric has no AIDL emit — do not invent it."""
        sk = _sketch()
        a = sk.point(2.0 * inch, 1.0 * inch, name='A')
        b = sk.point(3.0 * inch, 3.0 * inch, name='B')
        sk.constrain(sk.vertically_symmetric(a, b))
        text = emit_aidl(sk)
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'AddConstraint(Symmetric' not in text
        assert 'AddConstraint(Coincident' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text


class TestOrthogonalHonesty:
    """Kenforma sk.perpendicular emit stays Perpendicular — no invented Orthogonal.

    Wave 213 leftover after #1391 VerticallySymmetric:
    Orthogonal is the next unused deGravity/aidl
    constraint leftover (before LengthDifference).
    Consume of authored Orthogonal lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.perpendicular``
    does not invent ``Orthogonal``, Symmetric, Coincident,
    Horizontal, Vertical, HorizontallySymmetric,
    VerticallySymmetric, or Hole Diameter. Spotface is
    not a ``Part.hole`` kind.
    """

    def test_sk_perpendicular_emit_stays_perpendicular_not_orthogonal(self):
        """Kenforma sk.perpendicular spells Perpendicular — do not invent Orthogonal()."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(3.0 * inch, 3.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.perpendicular(l1, l2))
        text = emit_aidl(sk)
        assert 'AddConstraint(Perpendicular(L1, L2))\n' in text
        assert 'Orthogonal' not in text
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_symmetric_emit_stays_symmetric_not_orthogonal(self):
        """Kenforma sk.symmetric spells Symmetric — do not invent Orthogonal()."""
        sk = _sketch()
        o = sk.point(3.0 * inch, 0.0 * inch, name='O')
        t = sk.point(3.0 * inch, 4.0 * inch, name='T')
        axis = sk.line(o, t, name='axis')
        a = sk.point(1.0 * inch, 2.0 * inch, name='A')
        b = sk.point(6.0 * inch, 1.0 * inch, name='B')
        sk.constrain(sk.symmetric(a, b, about=axis))
        text = emit_aidl(sk)
        assert 'AddConstraint(Symmetric(A, B, axis))\n' in text
        assert 'Orthogonal' not in text
        assert 'VerticallySymmetric' not in text
        assert 'HorizontallySymmetric' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text


class TestLengthDifferenceHonesty:
    """Kenforma sk.equal / sk.length emit stay Equal / Length — no invented LengthDifference.

    Wave 214 leftover after #1401 Orthogonal: LengthDifference
    is the next unused deGravity/aidl constraint leftover.
    Consume of authored LengthDifference lives in
    ``tests/test_aidl_solve.py``. Emit of ``sk.equal``
    and ``sk.length`` does not invent ``LengthDifference``,
    EqualLength, LengthRatio, Orthogonal, Symmetric,
    Coincident, Horizontal, Vertical, or Hole Diameter.
    Emit of ``sk.length_difference`` stays skipped.
    Spotface is not a ``Part.hole`` kind.
    """

    def test_sk_equal_emit_stays_equal_not_lengthdifference(self):
        """Kenforma sk.equal spells Equal — do not invent LengthDifference()."""
        text = emit_aidl(_golden_equal(_sketch()))
        assert 'AddConstraint(Equal(L1, L2))\n' in text
        assert 'LengthDifference' not in text
        assert 'Orthogonal' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_length_emit_stays_length_not_lengthdifference(self):
        """Kenforma sk.length spells Length — do not invent LengthDifference()."""
        text = emit_aidl(_golden_length(_sketch()))
        assert 'AddConstraint(Length(L, 5.0 * inch))\n' in text
        assert 'LengthDifference' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text

    def test_sk_length_difference_emit_stays_skipped(self):
        """Kenforma sk.length_difference has no AIDL emit — do not invent LengthDifference()."""
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(4.0 * inch, 0.0 * inch, name='B')
        c = sk.point(0.0 * inch, 2.0 * inch, name='C')
        d = sk.point(2.0 * inch, 2.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.length_difference(l2, l1, 2.0 * inch))
        text = emit_aidl(sk)
        assert 'LengthDifference' not in text
        assert 'AddConstraint(Equal' not in text
        assert 'AddConstraint(Length' not in text
        assert 'Orthogonal' not in text
        assert 'Hole(' not in text
        assert 'spotface' not in text


class TestAbuttingRightHonesty:
    """Kenforma emit stays LeftOf / Centered / Taller — no invented AbuttingRight.

    Wave 236 leftover after d059652c leftover-slot:
    AbuttingRight is the next unused first-class leftover
    (AIDL Abutting+ horizontal; same ``+X``/``-X`` as
    RightOf after the Centered / Aligned / Inside /
    Contains leftover-slot closed). Consume of authored
    AbuttingRight lives in ``tests/test_aidl_solve.py``.
    Emit of LeftOf / RightOf / Centered / Taller /
    CenteredWith does not invent ``AbuttingRight``.
    OnRight is the next leftover after AbuttingRight
    (AIDL Abutting+ horizontal alias) — Wave 237 consumes
    it. AbuttingTop is the leftover after OnRight
    (AIDL Abutting+ vertical; same ``+Z``/``-Z`` as
    Above) — Wave 238 consumes it. OnTop is the leftover
    after AbuttingTop (AIDL Abutting+ vertical alias) —
    Wave 239 consumes it. Atop is the leftover after
    OnTop (AIDL third Abutting+ vertical alias) —
    Wave 240 consumes it. Wave 241 leftover-slot after
    Atop is empty — STATUS/AIDL list no first-class
    leftover name after Atop (do not invent).
    TransverselyAligned is not a first-class leftover.
    """

    def test_assembly_left_of_does_not_invent_abutting_right(self):
        """Mate-derived LeftOf stays LeftOf — no AABB AbuttingRight."""
        text = emit_aidl(_left_of_from_mates())
        assert 'AddConstraint(LeftOf(left, right' in text
        assert 'AbuttingRight' not in text
        assert 'OnRight' not in text
        assert 'TransverselyAligned' not in text


class TestAtopHonesty:
    """Kenforma emit stays Above / LeftOf / Centered / Taller — no invented Atop.

    Wave 240 leftover after 2191f36b OnTop:
    Atop is the next unused first-class leftover
    (AIDL third Abutting+ vertical alias of AbuttingTop;
    same ``+Z``/``-Z`` as Above). Consume of authored
    Atop lives in ``tests/test_aidl_solve.py``. Emit of
    Above / LeftOf / Centered / Taller / AbuttingTop /
    OnTop / OnRight does not invent ``Atop``.
    Wave 241 leftover-slot after Atop is empty —
    STATUS/AIDL list no first-class leftover name after
    Atop (do not invent). TransverselyAligned is
    not a first-class leftover.
    """

    def test_assembly_above_does_not_invent_atop(self):
        """Mate-derived Above stays Above — no AABB Atop."""
        text = emit_aidl(_flush_above_from_mates())
        assert 'AddConstraint(Above(plate, bracket' in text
        assert 'Atop' not in text
        assert 'OnTop' not in text
        assert 'TransverselyAligned' not in text


class TestOnFrontHonesty:
    """Kenforma emit stays InFront / Above / LeftOf / Centered / Taller — no invented OnFront.

    Wave 243 leftover after 1751fa66 AbuttingFront:
    OnFront is the next unused first-class leftover
    (AIDL Abutting+ longitudinal alias of AbuttingFront;
    same ``+Y``/``-Y`` as InFront). Consume of authored
    OnFront lives in ``tests/test_aidl_solve.py``. Emit of
    InFront / Above / LeftOf / Centered / Taller / Atop /
    AbuttingFront does not invent ``OnFront``. Wave 243
    leftover-slot after OnFront is empty — STATUS/AIDL
    list no first-class leftover name after OnFront in
    the Abutting+ family (do not invent).
    TransverselyAligned is not a first-class leftover.
    """

    def test_parse_recovers_authored_abutting_front_without_emit_invent(self):
        """Authored AbuttingFront parses; leftover-slot does not invent OnFront."""
        authored = parse_aidl(
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(AbuttingFront(front, back))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'AbuttingFront',
            'args': ['front', 'back'],
        }]
        emitted = emit_aidl(_in_front_from_mates())
        assert 'OnFront' not in emitted
        assert 'AbuttingFront' not in emitted
        assert 'AddConstraint(InFront(front, back' in emitted


class TestAssemblyConstructor:
    """``Assembly`` → AIDL ``Assembly`` (Jones et al.; deGravity/aidl)."""

    def test_assembly_golden(self):
        text = emit_aidl(_stack_assembly())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
        )

    def test_assembly_shape(self):
        shape = parse_aidl(emit_aidl(_stack_assembly()))
        assert shape['kind'] == 'Assembly'
        assert shape['name'] == 'stack'
        assert shape['entities'] == []
        assert shape['constraints'] == []
        assert [child['kind'] for child in shape['children']] == [
            'Solid', 'Solid']
        assert [child['name'] for child in shape['children']] == [
            'bracket', 'plate']

    def test_empty_assembly_is_just_the_root(self):
        units = UnitSystem('inch', 'degree')
        assert emit_aidl(Assembly(name='empty', units=units)) == (
            'Assembly("empty")\n')

    def test_instance_with_a_hole_nests_the_hole(self):
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='stack', units=units)
        assembly._instances.append(PartInstance(
            'plate', Path('plate.kenforma'), _plate_with_hole(), units))
        text = emit_aidl(assembly)
        assert text.startswith('Assembly("stack")\n')
        assert 'plate = Solid("plate")\n' in text
        assert '    Hole1 = Hole("Hole1")\n' in text
        assert '        Hole1_circ = Circle(Hole1_ctr, 4.5 * mm)\n' in text
        assert '        AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        shape = parse_aidl(text)
        assert shape['kind'] == 'Assembly'
        plate = shape['children'][0]
        assert plate['kind'] == 'Solid'
        assert plate['children'][0]['kind'] == 'Hole'


class TestNestedAssembly:
    """Assembly-of-Assemblies (Jones et al., arXiv:2502.09819)."""

    def test_nested_assembly_golden(self):
        text = emit_aidl(_nested_product_assembly())
        assert text == (
            'Assembly("product")\n'
            'sub = Assembly("sub")\n'
            'with sub:\n'
            '    a = Solid("a")\n'
            '    b = Solid("b")\n'
            'c = Solid("c")\n'
        )

    def test_nested_assembly_shape(self):
        shape = parse_aidl(emit_aidl(_nested_product_assembly()))
        assert shape['kind'] == 'Assembly'
        assert shape['name'] == 'product'
        assert [child['kind'] for child in shape['children']] == [
            'Assembly', 'Solid']
        assert [child['name'] for child in shape['children']] == [
            'sub', 'c']
        sub = shape['children'][0]
        assert [c['kind'] for c in sub['children']] == ['Solid', 'Solid']
        assert [c['name'] for c in sub['children']] == ['a', 'b']

    def test_three_level_assembly_golden(self):
        text = emit_aidl(_three_level_assembly())
        assert text == (
            'Assembly("top")\n'
            'mid = Assembly("mid")\n'
            'with mid:\n'
            '    inner = Assembly("inner")\n'
            '    with inner:\n'
            '        a = Solid("a")\n'
            '    b = Solid("b")\n'
            'c = Solid("c")\n'
        )

    def test_three_level_assembly_shape(self):
        shape = parse_aidl(emit_aidl(_three_level_assembly()))
        mid = shape['children'][0]
        inner = mid['children'][0]
        assert shape['kind'] == 'Assembly'
        assert mid['kind'] == 'Assembly'
        assert inner['kind'] == 'Assembly'
        assert inner['children'][0]['name'] == 'a'
        assert mid['children'][1]['name'] == 'b'
        assert shape['children'][1]['name'] == 'c'

    def test_nested_assembly_with_hole_keeps_the_bore(self):
        units = UnitSystem('mm', 'degree')
        sub = Assembly(name='sub', units=units)
        sub._instances.append(_named_instance(
            'plate', _plate_with_hole(), units))
        product = Assembly(name='product', units=units)
        product._instances.append(_named_instance('sub', sub, units))
        text = emit_aidl(product)
        assert text.startswith('Assembly("product")\n')
        assert 'sub = Assembly("sub")\n' in text
        assert '    plate = Solid("plate")\n' in text
        assert '        Hole1 = Hole("Hole1")\n' in text
        assert '            AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n' in text
        shape = parse_aidl(text)
        plate = shape['children'][0]['children'][0]
        assert plate['kind'] == 'Solid'
        assert plate['children'][0]['kind'] == 'Hole'

    def test_cycle_emits_the_child_without_reentering(self):
        units = UnitSystem('inch', 'degree')
        product = Assembly(name='product', units=units)
        product._instances.append(_named_instance('again', product, units))
        text = emit_aidl(product)
        assert text == (
            'Assembly("product")\n'
            'again = Assembly("again")\n'
        )


class TestDrawingConstructor:
    """``Drawing`` Structure (Jones et al.; deGravity/aidl)."""

    def test_empty_drawing_is_just_the_root(self):
        assert emit_aidl(_sheet_drawing()) == 'Drawing("sheet")\n'

    def test_drawing_of_a_part_golden(self):
        text = emit_aidl(_sheet_drawing(_plate_with_hole()))
        assert text == (
            'Drawing("sheet")\n'
            'plate = Solid("plate")\n'
            'with plate:\n'
            '    o = Point((0.0 * mm, 0.0 * mm))\n'
            '    c = Circle(o, 30.0 * mm)\n'
            '    Hole1 = Hole("Hole1")\n'
            '    with Hole1:\n'
            '        Hole1_ctr = Point((0.0 * mm, 0.0 * mm), fixed=True)\n'
            '        Hole1_circ = Circle(Hole1_ctr, 4.5 * mm)\n'
            '        AddConstraint(Diameter(Hole1_circ, 9.0 * mm))\n'
        )

    def test_drawing_of_a_part_shape(self):
        shape = parse_aidl(emit_aidl(_sheet_drawing(_plate_with_hole())))
        assert shape['kind'] == 'Drawing'
        assert shape['name'] == 'sheet'
        assert [child['kind'] for child in shape['children']] == ['Solid']
        plate = shape['children'][0]
        assert plate['name'] == 'plate'
        assert [e['name'] for e in plate['entities']] == ['o', 'c']
        assert plate['children'][0]['kind'] == 'Hole'

    def test_drawing_of_an_assembly(self):
        drawing = _sheet_drawing(title='stack')
        drawing.assembly = _stack_assembly()
        text = emit_aidl(drawing)
        assert text == (
            'Drawing("stack")\n'
            'stack = Assembly("stack")\n'
            'with stack:\n'
            '    bracket = Solid("bracket")\n'
            '    plate = Solid("plate")\n'
        )
        shape = parse_aidl(text)
        assert shape['kind'] == 'Drawing'
        assert shape['children'][0]['kind'] == 'Assembly'
        assert [c['name'] for c in shape['children'][0]['children']] == [
            'bracket', 'plate']

    def test_assembly_can_hold_a_drawing_child(self):
        units = UnitSystem('inch', 'degree')
        product = Assembly(name='product', units=units)
        product._instances.append(_named_instance(
            'label', _sheet_drawing(title='label'), units))
        product._instances.append(_named_instance('box', None, units))
        text = emit_aidl(product)
        assert text == (
            'Assembly("product")\n'
            'label = Drawing("label")\n'
            'box = Solid("box")\n'
        )
        shape = parse_aidl(text)
        assert [child['kind'] for child in shape['children']] == [
            'Drawing', 'Solid']


class TestCompositionalRoundTrip:

    def test_flat_above_shape(self):
        shape = parse_aidl(emit_aidl(_golden_above(_sketch())))
        assert shape['children'] == []
        assert shape['constraints'] == [{
            'ctor': 'Above',
            'args': ['A', 'B'],
        }]

    def test_flat_above_min_gap_shape(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 4.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        sk.constrain(sk.above(a, b, 0.375 * inch))
        shape = parse_aidl(emit_aidl(sk))
        assert shape['constraints'] == [{
            'ctor': 'Above',
            'args': ['A', 'B', '0.375 * inch'],
        }]

    def test_parent_above_names_structure_children(self):
        shape = parse_aidl(emit_aidl(_disjoint_hv_above(_sketch())))
        assert [child['name'] for child in shape['children']] == ['g0', 'g1']
        assert shape['constraints'] == [{
            'ctor': 'Above',
            'args': ['g1', 'g0'],
        }]
        assert shape['children'][0]['constraints'] == [{
            'ctor': 'Horizontal',
            'args': ['L1'],
        }]

    def test_flat_inside_shape(self):
        shape = parse_aidl(emit_aidl(_golden_inside(_sketch())))
        assert shape['constraints'] == [{
            'ctor': 'Inside',
            'args': ['inner', 'outer'],
        }]

    def test_flat_taller_size_delta_shape(self):
        sk = _sketch()
        a = sk.point(0.0 * inch, 0.0 * inch, name='A')
        b = sk.point(0.0 * inch, 4.0 * inch, name='B')
        c = sk.point(2.0 * inch, 0.0 * inch, name='C')
        d = sk.point(2.0 * inch, 1.0 * inch, name='D')
        l1 = sk.line(a, b, name='L1')
        l2 = sk.line(c, d, name='L2')
        sk.constrain(sk.taller(l1, l2, 0.375 * inch))
        shape = parse_aidl(emit_aidl(sk))
        assert shape['constraints'] == [{
            'ctor': 'Taller',
            'args': ['L1', 'L2', '0.375 * inch'],
        }]

    def test_flat_inside_clearance_shape(self):
        sk = _sketch()
        a = sk.point(1.0 * inch, 1.0 * inch, name='A')
        b = sk.point(0.0 * inch, 0.0 * inch, name='B')
        inner = sk.circle(a, 0.5 * inch, name='inner')
        outer = sk.circle(b, 2.0 * inch, name='outer')
        sk.constrain(sk.inside(inner, outer, 0.25 * inch))
        shape = parse_aidl(emit_aidl(sk))
        assert shape['constraints'] == [{
            'ctor': 'Inside',
            'args': ['inner', 'outer', '0.25 * inch'],
        }]

    def test_parent_inside_names_structure_children(self):
        shape = parse_aidl(emit_aidl(_disjoint_hv_inside(_sketch())))
        assert shape['constraints'] == [{
            'ctor': 'Inside',
            'args': ['g1', 'g0'],
        }]


class TestMatesCompositional:
    """Above / LeftOf / Taller / Wider / Inside / Centered / InFront."""

    def test_distance_plusz_minusz_is_above(self):
        text = emit_aidl(_stack_above_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket, 0.375 * inch))\n'
        )

    def test_coincident_plusz_minusz_is_above(self):
        text = emit_aidl(_flush_above_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )

    def test_mm_gap_emits_assembly_units(self):
        """The third arg is the authored Quantity in assembly units."""
        units = UnitSystem('mm', 'degree')
        assembly = Assembly(name='stack', units=units)
        bracket = PartInstance('bracket', Path('bracket.kenforma'), None, units)
        plate = PartInstance('plate', Path('plate.kenforma'), None, units)
        assembly._instances.append(bracket)
        assembly._instances.append(plate)
        assembly.mate_distance(
            bracket.face('+Z'), plate.face('-Z'),
            distance=10.0 * mm, name='gap',
        )
        text = emit_aidl(assembly)
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket, 10.0 * mm))\n'
        )

    def test_zero_distance_stays_two_arg_flush(self):
        """A zero mate_distance is flush — do not write a fake 0.0 * inch."""
        assembly, bracket, plate = _two_solids()
        assembly.mate_distance(
            bracket.face('+Z'), plate.face('-Z'),
            distance=0.0 * inch, name='zero',
        )
        text = emit_aidl(assembly)
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Above(plate, bracket))\n'
        )

    def test_distance_plusx_minusx_is_left_of(self):
        text = emit_aidl(_left_of_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(LeftOf(left, right, 0.25 * inch))\n'
        )

    def test_taller_from_aligned_floors_and_offset_tops(self):
        text = emit_aidl(_taller_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(plate, bracket, 1.0 * inch))\n'
        )

    def test_wider_from_aligned_sides_and_offset_faces(self):
        text = emit_aidl(_wider_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Wider(plate, bracket, 1.0 * inch))\n'
        )
        assert 'HorizontallyCentered' not in text
        assert 'VerticallyCentered' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'HorizontallyInside' not in text
        assert 'HorizontallyContains' not in text
        assert 'VerticallyInside' not in text
        assert 'VerticallyContains' not in text
        assert 'LongitudinallyInside' not in text
        assert 'LongitudinallyContains' not in text

    def test_deeper_from_aligned_backs_and_offset_fronts(self):
        text = emit_aidl(_deeper_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Deeper(plate, bracket, 1.0 * inch))\n'
        )
        assert 'Shallower' not in text
        assert 'VerticallyCentered' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'VerticallyInside' not in text
        assert 'VerticallyContains' not in text
        assert 'LongitudinallyInside' not in text
        assert 'LongitudinallyContains' not in text

    def test_distance_plusy_minusy_is_in_front(self):
        text = emit_aidl(_in_front_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'back = Solid("back")\n'
            'front = Solid("front")\n'
            'AddConstraint(InFront(front, back, 0.25 * inch))\n'
        )

    def test_asymmetric_xz_extents_are_inside(self):
        """Differing per-face offsets stay two-arg — no min/AABB invent."""
        text = emit_aidl(_inside_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(bracket, plate, 2.5 * inch))\n'
            'AddConstraint(Wider(bracket, plate, 1.75 * inch))\n'
            'AddConstraint(Inside(plate, bracket))\n'
        )
        assert 'Centered' not in text
        assert 'Contains' not in text
        assert 'HorizontallyContains' not in text
        assert 'VerticallyContains' not in text
        assert 'LongitudinallyContains' not in text
        assert 'HorizontallyCentered' not in text
        assert 'VerticallyCentered' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'HorizontallyInside' not in text
        assert 'VerticallyInside' not in text
        assert 'LongitudinallyInside' not in text

    def test_equal_xz_extents_are_centered_not_inside(self):
        text = emit_aidl(_centered_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Centered(bracket, plate))\n'
        )
        assert 'Inside' not in text
        assert 'Taller' not in text
        assert 'Wider' not in text
        assert 'HorizontallyCentered' not in text
        assert 'VerticallyCentered' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'HorizontallyInside' not in text
        assert 'VerticallyInside' not in text
        assert 'LongitudinallyInside' not in text

    def test_symmetric_nest_is_inside_and_centered(self):
        """Equal inward offsets are one authored nest clearance."""
        text = emit_aidl(_inside_and_centered_from_mates())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Taller(bracket, plate, 2.0 * inch))\n'
            'AddConstraint(Wider(bracket, plate, 2.0 * inch))\n'
            'AddConstraint(Inside(plate, bracket, 1.0 * inch))\n'
            'AddConstraint(Centered(bracket, plate))\n'
        )

    def test_parse_recovers_mate_above(self):
        shape = parse_aidl(emit_aidl(_stack_above_from_mates()))
        assert shape['kind'] == 'Assembly'
        assert [child['name'] for child in shape['children']] == [
            'bracket', 'plate']
        assert shape['constraints'] == [{
            'ctor': 'Above',
            'args': ['plate', 'bracket', '0.375 * inch'],
        }]

    def test_parse_recovers_taller_and_wider(self):
        taller = parse_aidl(emit_aidl(_taller_from_mates()))
        assert taller['constraints'] == [{
            'ctor': 'Taller',
            'args': ['plate', 'bracket', '1.0 * inch'],
        }]
        wider = parse_aidl(emit_aidl(_wider_from_mates()))
        assert wider['constraints'] == [{
            'ctor': 'Wider',
            'args': ['plate', 'bracket', '1.0 * inch'],
        }]
        deeper = parse_aidl(emit_aidl(_deeper_from_mates()))
        assert deeper['constraints'] == [{
            'ctor': 'Deeper',
            'args': ['plate', 'bracket', '1.0 * inch'],
        }]

    def test_pose_does_not_override_authored_faces(self):
        """Mate face names win; a contradictory translate is ignored."""
        assembly, bracket, plate = _two_solids()
        plate.translate(0.0 * inch, 0.0 * inch, -4.0 * inch)
        assembly.mate_distance(
            bracket.face('+Z'), plate.face('-Z'),
            distance=0.375 * inch, name='gap',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint(Above(plate, bracket, 0.375 * inch))\n' in text
        assert 'Below' not in text
        assert 'RightOf' not in text
        assert 'Shorter' not in text
        assert 'Narrower' not in text
        assert 'Deeper' not in text
        assert 'Shallower' not in text

    def test_named_face_is_skipped(self):
        """Non-canonical names are not inferred from normals."""
        assembly, bracket, plate = _two_solids()
        assembly._mates.append(MateConstraint(
            kind=MateType.OFFSET,
            entity_a=FaceRef(instance=bracket, name='Boss.top'),
            entity_b=FaceRef(instance=plate, name='Boss.bottom'),
            offset_si=0.01,
            name='named',
        ))
        text = emit_aidl(assembly)
        assert 'Above' not in text
        assert 'AddConstraint' not in text

    def test_y_faces_do_not_invent_above_or_left_of(self):
        """+Y/−Y is InFront, not Above / LeftOf / an inferred AABB."""
        assembly, a, b = _two_solids()
        assembly.mate_distance(
            a.face('+Y'), b.face('-Y'),
            distance=0.25 * inch, name='front',
        )
        text = emit_aidl(assembly)
        assert 'Above' not in text
        assert 'LeftOf' not in text
        assert 'Behind' not in text
        assert 'Below' not in text
        assert 'RightOf' not in text
        assert 'Shorter' not in text
        assert 'Narrower' not in text
        assert 'Deeper' not in text
        assert 'Shallower' not in text
        assert 'AddConstraint(InFront(plate, bracket, 0.25 * inch))\n' in text

    def test_one_axis_nest_is_not_planar_inside(self):
        """Inside needs authored X and Z; Z alone is Taller, not Inside."""
        assembly, bracket, plate = _two_solids()
        assembly.mate_distance(
            bracket.face('+Z'), plate.face('+Z'),
            distance=-1.0 * inch, name='tops',
        )
        assembly.mate_distance(
            bracket.face('-Z'), plate.face('-Z'),
            distance=-1.0 * inch, name='floors',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint(Taller(bracket, plate, 2.0 * inch))\n' in text
        assert 'Inside' not in text
        assert 'Centered' not in text
        assert 'VerticallyCentered' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'HorizontallyInside' not in text
        assert 'VerticallyInside' not in text
        assert 'LongitudinallyInside' not in text
        assert 'LongitudinallyContains' not in text

    def test_one_axis_x_nest_is_not_horizontally_inside(self):
        """HorizontallyInside is consume-only; X nest extents stay Wider."""
        assembly, bracket, plate = _two_solids()
        assembly.mate_distance(
            bracket.face('+X'), plate.face('+X'),
            distance=-1.0 * inch, name='rights',
        )
        assembly.mate_distance(
            bracket.face('-X'), plate.face('-X'),
            distance=-1.0 * inch, name='lefts',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint(Wider(bracket, plate, 2.0 * inch))\n' in text
        assert 'Inside' not in text
        assert 'HorizontallyInside' not in text
        assert 'HorizontallyContains' not in text
        assert 'VerticallyInside' not in text
        assert 'LongitudinallyInside' not in text
        assert 'Centered' not in text

    def test_one_axis_y_nest_is_not_vertically_inside(self):
        """VerticallyInside is consume-only; Y nest extents stay Deeper."""
        assembly, bracket, plate = _two_solids()
        assembly.mate_distance(
            bracket.face('+Y'), plate.face('+Y'),
            distance=-1.0 * inch, name='fronts',
        )
        assembly.mate_distance(
            bracket.face('-Y'), plate.face('-Y'),
            distance=-1.0 * inch, name='backs',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint(Deeper(bracket, plate, 2.0 * inch))\n' in text
        assert 'Inside' not in text
        assert 'VerticallyInside' not in text
        assert 'VerticallyContains' not in text
        assert 'HorizontallyInside' not in text
        assert 'LongitudinallyInside' not in text
        assert 'LongitudinallyContains' not in text
        assert 'Centered' not in text

    def test_one_axis_z_nest_is_not_longitudinally_inside(self):
        """LongitudinallyInside is consume-only; Z nest extents stay Taller."""
        assembly, bracket, plate = _two_solids()
        assembly.mate_distance(
            bracket.face('+Z'), plate.face('+Z'),
            distance=-1.0 * inch, name='tops',
        )
        assembly.mate_distance(
            bracket.face('-Z'), plate.face('-Z'),
            distance=-1.0 * inch, name='floors',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint(Taller(bracket, plate, 2.0 * inch))\n' in text
        assert 'Inside' not in text
        assert 'LongitudinallyInside' not in text
        assert 'LongitudinallyContains' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'VerticallyInside' not in text
        assert 'HorizontallyInside' not in text
        assert 'Centered' not in text

    def test_parse_recovers_inside_centered_in_front(self):
        nested = parse_aidl(emit_aidl(_inside_from_mates()))
        assert {
            (row['ctor'], tuple(row['args']))
            for row in nested['constraints']
        } == {
            ('Taller', ('bracket', 'plate', '2.5 * inch')),
            ('Wider', ('bracket', 'plate', '1.75 * inch')),
            ('Inside', ('plate', 'bracket')),
        }
        centered = parse_aidl(emit_aidl(_centered_from_mates()))
        assert centered['constraints'] == [{
            'ctor': 'Centered',
            'args': ['bracket', 'plate'],
        }]
        front = parse_aidl(emit_aidl(_in_front_from_mates()))
        assert front['constraints'] == [{
            'ctor': 'InFront',
            'args': ['front', 'back', '0.25 * inch'],
        }]

    def test_assembly_leftof_does_not_invent_to_the_right_of(self):
        """Mate-derived LeftOf stays LeftOf — no AABB ToTheRightOf."""
        text = emit_aidl(_left_of_from_mates())
        assert 'AddConstraint(LeftOf(left, right, 0.25 * inch))\n' in text
        assert 'ToTheRightOf' not in text

    def test_parse_recovers_authored_bottom_aligned_without_emit_invent(self):
        """Authored BottomAligned is parsed; +Z/−Z emit stays Above."""
        authored = parse_aidl(
            'Assembly("stack")\n'
            'left = Solid("left")\n'
            'right = Solid("right")\n'
            'AddConstraint(BottomAligned(left, right, 0.25 * inch))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'BottomAligned',
            'args': ['left', 'right', '0.25 * inch'],
        }]
        emitted = emit_aidl(_flush_above_from_mates())
        assert 'BottomAligned' not in emitted
        assert 'AddConstraint(Above(' in emitted

    def test_assembly_inside_does_not_invent_centered(self):
        """Mate-derived asymmetric nest stays Inside — no AABB Centered."""
        text = emit_aidl(_inside_from_mates())
        assert 'AddConstraint(Inside(plate, bracket))\n' in text
        assert 'AddConstraint(Centered(' not in text

    def test_assembly_centered_does_not_invent_inside(self):
        """Mate-derived midplanes stay Centered — no AABB Inside."""
        text = emit_aidl(_centered_from_mates())
        assert 'AddConstraint(Centered(bracket, plate))\n' in text
        assert 'AddConstraint(Inside(' not in text

    def test_assembly_above_does_not_invent_perpendicular(self):
        """Opposing +Z/−Z stays Above — no AABB Perpendicular."""
        text = emit_aidl(_flush_above_from_mates())
        assert 'AddConstraint(Above(plate, bracket))\n' in text
        assert 'Perpendicular' not in text

    def test_sketch_perpendicular_does_not_invent_horizontal_alias(self):
        """Perpendicular emit keeps Horizontal only where authored."""
        text = emit_aidl(_golden_perpendicular(_sketch()))
        assert 'AddConstraint(Horizontal(L1))\n' in text
        assert 'AddConstraint(Perpendicular(L1, L2))\n' in text
        assert 'Horizontal(L2)' not in text
        assert 'Vertical' not in text

    def test_parse_recovers_authored_symmetric_without_alias_invent(self):
        """Authored Symmetric is parsed; Vertical is not invented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'O = Point((3.0 * inch, 0.0 * inch), fixed=True)\n'
            'T = Point((3.0 * inch, 4.0 * inch), fixed=True)\n'
            'axis = Line(O, T)\n'
            'A = Point((1.0 * inch, 2.0 * inch), fixed=True)\n'
            'B = Point((6.0 * inch, 1.0 * inch))\n'
            'AddConstraint(Symmetric(A, B, axis))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'Symmetric',
            'args': ['A', 'B', 'axis'],
        }]
        emitted = emit_aidl(_golden_symmetric(_sketch()))
        assert 'AddConstraint(Symmetric(A, B, axis))\n' in emitted
        assert 'Vertical' not in emitted
        assert 'Tangent' not in emitted
        assert 'Horizontal' not in emitted
        assert 'Parallel' not in emitted
        assert 'Perpendicular' not in emitted
        assert 'LeftOf' not in emitted

    def test_parse_recovers_authored_at_midpoint_without_alias_invent(self):
        """Authored AtMidpoint is parsed; Coincident / Equal / Length are not invented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((4.0 * inch, 0.0 * inch), fixed=True)\n'
            'L = Line(A, B)\n'
            'M = Point((1.0 * inch, 2.0 * inch))\n'
            'AddConstraint(AtMidpoint(M, L))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'AtMidpoint',
            'args': ['M', 'L'],
        }]
        emitted = emit_aidl(_golden_midpoint(_sketch()))
        assert 'AddConstraint(AtMidpoint(M, L))\n' in emitted
        assert 'Coincident' not in emitted
        assert 'Equal' not in emitted
        assert 'Length' not in emitted
        assert 'Diameter' not in emitted
        assert 'LeftOf' not in emitted

    def test_parse_recovers_authored_angle_without_alias_invent(self):
        """Authored Angle is parsed; AtMidpoint / Coincident / Length / Equal are not invented."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'A = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'B = Point((3.0 * inch, 3.0 * inch))\n'
            'L = Line(A, B)\n'
            'AddConstraint(Angle(L, 30.0 * degree))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'Angle',
            'args': ['L', '30.0 * degree'],
        }]
        emitted = emit_aidl(_golden_angle_from_x(_sketch()))
        assert 'AddConstraint(Angle(L, 30.0 * degree))\n' in emitted
        assert 'AtMidpoint' not in emitted
        assert 'Coincident' not in emitted
        assert 'Length' not in emitted
        assert 'Equal' not in emitted
        assert 'Diameter' not in emitted
        assert 'LeftOf' not in emitted

    def test_parse_recovers_authored_radius_without_alias_invent(self):
        """Authored Radius is parsed; Diameter / Length / Tangent are not invented from parse."""
        authored = parse_aidl(
            'Solid("sketch")\n'
            'O = Point((0.0 * inch, 0.0 * inch), fixed=True)\n'
            'C = Circle(O, 1.0 * inch)\n'
            'AddConstraint(Radius(C, 2.0 * inch))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'Radius',
            'args': ['C', '2.0 * inch'],
        }]
        emitted = emit_aidl(_golden_radius(_sketch()))
        assert 'AddConstraint(Diameter(C, 4.0 * inch))\n' in emitted
        assert 'AddConstraint(Radius' not in emitted
        assert 'Concentric' not in emitted
        assert 'Coincident' not in emitted
        assert 'Length' not in emitted
        assert 'AddConstraint(Fixed' not in emitted
        assert 'Distance' not in emitted
        assert 'Equal' not in emitted
        assert 'Angle' not in emitted
        assert 'Tangent' not in emitted
        assert 'LeftOf' not in emitted

    def test_parse_recovers_authored_narrower_without_emit_invent(self):
        """Authored Narrower is parsed; ±X emit stays Wider."""
        authored = parse_aidl(
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
            'AddConstraint(Narrower(bracket, plate, 1.0 * inch))\n'
        )
        assert authored['constraints'] == [{
            'ctor': 'Narrower',
            'args': ['bracket', 'plate', '1.0 * inch'],
        }]
        emitted = emit_aidl(_wider_from_mates())
        assert 'Narrower' not in emitted
        assert 'AddConstraint(Wider(plate, bracket, 1.0 * inch))\n' in emitted

    def test_assembly_infront_and_deeper_do_not_invent_forward_of(self):
        """Mate-derived InFront / Deeper stay those names — no AABB ForwardOf."""
        in_front = emit_aidl(_in_front_from_mates())
        assert 'AddConstraint(InFront(front, back, 0.25 * inch))\n' in in_front
        assert 'ForwardOf' not in in_front
        deeper = emit_aidl(_deeper_from_mates())
        assert 'AddConstraint(Deeper(plate, bracket, 1.0 * inch))\n' in deeper
        assert 'ForwardOf' not in deeper

    def test_assembly_infront_and_deeper_do_not_invent_backward_of(self):
        """Mate-derived InFront / Deeper stay those names — no AABB BackwardOf."""
        in_front = emit_aidl(_in_front_from_mates())
        assert 'AddConstraint(InFront(front, back, 0.25 * inch))\n' in in_front
        assert 'BackwardOf' not in in_front
        deeper = emit_aidl(_deeper_from_mates())
        assert 'AddConstraint(Deeper(plate, bracket, 1.0 * inch))\n' in deeper
        assert 'BackwardOf' not in deeper

    def test_concentric_is_skipped(self):
        assembly, a, b = _two_solids()
        assembly.mate_concentric(a.axis('Z'), b.axis('Z'), name='bore')
        text = emit_aidl(assembly)
        assert 'AddConstraint' not in text

    def test_same_height_mates_do_not_emit_taller(self):
        assembly, a, b = _two_solids()
        assembly.mate_coincident(a.face('-Z'), b.face('-Z'), name='floor')
        assembly.mate_coincident(a.face('+Z'), b.face('+Z'), name='tops')
        text = emit_aidl(assembly)
        assert 'Taller' not in text
        assert 'VerticallyCentered' not in text
        assert 'LongitudinallyCentered' not in text
        assert 'AddConstraint' not in text

    def test_top_offset_alone_is_not_taller(self):
        """Taller needs both extents from mates, not an AABB height."""
        assembly, a, b = _two_solids()
        assembly.mate_distance(
            a.face('+Z'), b.face('+Z'),
            distance=1.0 * inch, name='tops',
        )
        text = emit_aidl(assembly)
        assert 'Taller' not in text
        assert 'AddConstraint' not in text

    def test_same_depth_mates_do_not_emit_deeper(self):
        assembly, a, b = _two_solids()
        assembly.mate_coincident(a.face('-Y'), b.face('-Y'), name='back')
        assembly.mate_coincident(a.face('+Y'), b.face('+Y'), name='fronts')
        text = emit_aidl(assembly)
        assert 'Deeper' not in text
        assert 'Shallower' not in text
        assert 'AddConstraint' not in text

    def test_front_offset_alone_is_not_deeper(self):
        """Deeper needs both extents from mates, not an AABB depth."""
        assembly, a, b = _two_solids()
        assembly.mate_distance(
            a.face('+Y'), b.face('+Y'),
            distance=1.0 * inch, name='fronts',
        )
        text = emit_aidl(assembly)
        assert 'Deeper' not in text
        assert 'Shallower' not in text
        assert 'AddConstraint' not in text

    def test_same_instance_is_skipped(self):
        assembly, a, _b = _two_solids()
        assembly.mate_distance(
            a.face('+Z'), a.face('-Z'),
            distance=1.0 * inch, name='self',
        )
        text = emit_aidl(assembly)
        assert 'AddConstraint' not in text

    def test_non_ident_instance_names_use_sN(self):
        assembly, a, b = _two_solids(left='my-bracket', right='my-plate')
        assembly.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
        text = emit_aidl(assembly)
        assert text == (
            'Assembly("stack")\n'
            's0 = Solid("my-bracket")\n'
            's1 = Solid("my-plate")\n'
            'AddConstraint(Above(s1, s0))\n'
        )
        shape = parse_aidl(text)
        assert shape['constraints'] == [{
            'ctor': 'Above',
            'args': ['s1', 's0'],
        }]

    def test_nested_assembly_mates_stay_on_the_child(self):
        units = UnitSystem('inch', 'degree')
        sub, a, b = _two_solids(name='sub', left='a', right='b')
        sub.mate_coincident(a.face('+Z'), b.face('-Z'), name='flush')
        product = Assembly(name='product', units=units)
        product._instances.append(_named_instance('sub', sub, units))
        product._instances.append(_named_instance('c', None, units))
        text = emit_aidl(product)
        assert text == (
            'Assembly("product")\n'
            'sub = Assembly("sub")\n'
            'with sub:\n'
            '    a = Solid("a")\n'
            '    b = Solid("b")\n'
            '    AddConstraint(Above(b, a))\n'
            'c = Solid("c")\n'
        )
        shape = parse_aidl(text)
        assert shape['constraints'] == []
        assert shape['children'][0]['constraints'] == [{
            'ctor': 'Above',
            'args': ['b', 'a'],
        }]

    def test_drawing_of_assembly_keeps_mate_constraints(self):
        drawing = _sheet_drawing(title='stack')
        drawing.assembly = _stack_above_from_mates()
        text = emit_aidl(drawing)
        assert text == (
            'Drawing("stack")\n'
            'stack = Assembly("stack")\n'
            'with stack:\n'
            '    bracket = Solid("bracket")\n'
            '    plate = Solid("plate")\n'
            '    AddConstraint(Above(plate, bracket, 0.375 * inch))\n'
        )
        shape = parse_aidl(text)
        assert shape['kind'] == 'Drawing'
        assert shape['children'][0]['constraints'] == [{
            'ctor': 'Above',
            'args': ['plate', 'bracket', '0.375 * inch'],
        }]

    def test_does_not_solve_mates(self):
        assembly = _stack_above_from_mates()
        assert getattr(assembly, '_system_status', None) is None
        emit_aidl(assembly)
        assert getattr(assembly, '_system_status', None) is None

    def test_existing_stack_without_mates_is_unchanged(self):
        text = emit_aidl(_stack_assembly())
        assert text == (
            'Assembly("stack")\n'
            'bracket = Solid("bracket")\n'
            'plate = Solid("plate")\n'
        )


class TestEmitIsolation:

    def test_module_stays_offline(self):
        text = (REPO / 'kenforma' / 'solver' / 'aidl.py').read_text(
            encoding='utf-8')
        assert 'kenforma.ai' not in text
        assert 'Provider' not in text
        assert 'ToolLoop' not in text
        assert 'DualBrep' not in text
        assert 'CADFS' not in text
        assert 'exec(' not in text

    def test_loop_and_chrome_still_do_not_emit(self):
        """#634 / #649 / #655 surfaces stay emit-free."""
        banned = []
        for rel in (
            'kenforma/solver/hierarchical.py',
            'kenforma/ui/sketch_status.py',
            'kenforma/ui/sketch_overlay.py',
        ):
            text = (REPO / rel).read_text(encoding='utf-8')
            if 'emit_aidl' in text or 'aidl_dsl' in text:
                banned.append(rel)
        assert banned == []

    def test_aidl_module_has_emit_aidl(self):
        path = REPO / 'kenforma' / 'solver' / 'aidl.py'
        tree = ast.parse(path.read_text(encoding='utf-8'))
        names = {node.name for node in ast.walk(tree)
                 if isinstance(node, ast.FunctionDef)}
        assert 'emit_aidl' in names
        assert 'parse_aidl' in names
        assert 'diagnose_sketch' not in names
