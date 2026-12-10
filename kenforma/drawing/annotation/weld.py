"""
kenforma.drawing.annotation.weld
=================================
Welding symbols — AWS A2.4, the other half of the D5 tail the D6
outline §5 recommended moving out of D6.

Same pattern as ``surface_finish.py`` and for the same reason: one
frozen geometry object in sheet mm, four thin emitters, four render
methods. Nothing new is invented here.

The one thing a reader must not get wrong
-----------------------------------------
**Which side of the reference line the weld symbol sits on is the
instruction.** A2.4: a symbol *below* the reference line means the weld
goes on the **arrow side** of the joint; *above* means the **other
side**; both means both. That is not a stylistic convention — putting a
fillet on the wrong side of a bracket is a part welded backwards, and
nothing else on the sheet contradicts it.

So :class:`WeldSide` is required, and the placement is asserted in
``tests/test_drawing_weld.py`` by comparing the symbol's y against the
reference line's rather than by trusting a sign in this module.

Note the asymmetry that trips people, this author included on the first
pass: **below the line is the arrow side**, not above. The mnemonic is
that the symbol sits on the side of the line the arrow is heading
toward.

What is drawn
-------------
The reference line, the arrow to the joint, and one weld symbol.
Around them: the size to the left of the symbol and the length–pitch to
its right, the field-weld flag and the weld-all-around circle at the
kink where the arrow meets the reference line, and a forked tail
carrying a process or specification.

**The groove family is now complete**: square, V, bevel, U, J, flare-V
and flare-bevel — A2.4's eight groove preparations less the scarf,
which is a brazing symbol — plus the fillet. D5.9 shipped the four with
straight sides and said the rest were "the same machinery with
different line segments", which turned out to be true of none of them:
a U, a J and the two flares are arcs, and an arc was a thing this
package could draw in exactly one backend.

So the geometry object grew an ``arcs`` field and the three backends
that had no arc primitive got one — ``svg_arc_path``, ``pdf_draw_arc``,
``tex_draw_arc``, beside the ``dxf_draw_arc`` that already existed —
all four on one convention: **counter-clockwise from start angle to end
angle**. An arc named the same way in four places cannot come out as
its own complement in one of them, which is the failure the angular
dimension's four inline copies of this arithmetic are each separately
careful about.

**Five of the non-groove types now ship too** — plug or slot, spot,
seam, back or backing, and surfacing — which is what the ``circles``
field on the geometry object is for. A groove symbol is an open profile
and three of these are not: a closed circle is not an arc with the same
start and end angle, because swept that way it has zero span and every
one of the four helpers correctly draws nothing.

Two A2.4 types are deliberately still missing, and this is the reason
rather than an omission
-----------------------------------------------------------------------
**Edge and stud.** For the eleven that ship, the symbol's *form* is not
in doubt — a fillet is a right triangle, a plug is a rectangle, a back
weld is a half-round — and only the proportions are this module's
choice, which it says where it makes them. For these two it is the form
itself that is uncertain here:

- the **edge weld** symbol is two parallel lines perpendicular to the
  reference line, which is the same figure this module already draws
  for a square groove; how A2.4 means a reader to tell them apart is
  the question, and drawing two symbols that look identical and mean
  different things is worse than drawing neither;
- the **stud weld** symbol the author could not establish with enough
  confidence to draw.

Both need somebody with the standard's text, which is the same shape of
open question ``surface_finish.py`` records about Y14.36M field
placement. A guessed weld symbol is the failure this module is most
careful about: it is read by a welder, and it is convincing.

Where a symbol may be placed is mostly not enforced
---------------------------------------------------
A2.4 restricts some of these to one side, and this module checks
**one** of those rules: a surfacing weld is arrow-side only, because
surfacing lays a bead onto a surface rather than joining two members
and there is no other side of a surface. The rest — a back weld sits
opposite the groove symbol it backs; resistance spot and seam symbols
are centred on the line with no side significance — are *relations
between symbols*, or a placement this module's one-symbol-reflected
layout cannot express, and are not enforced. Named so the gap is known.

Spot and seam are drawn tangent to the reference line on the side the
author asked for, which is the correct placement for arc spot and arc
seam welds; the resistance-welding placement, centred on the line, is
the one that is not available.

The vertical leg is always on the left
--------------------------------------
For a fillet, a bevel, a J and a flare-bevel, A2.4 puts the
perpendicular leg on the left regardless of which way the arrow points.
It is the detail most often drawn wrong and it costs nothing to get
right, so it is a constant here rather than a computation from the
arrow's direction.

One symbol, reflected
---------------------
The arrow-side and other-side symbols are not computed twice. The
symbol is laid out once above the line and reflected, so the two are a
mirror pair by construction rather than by two formulas agreeing. It
was already true of the straight-sided four — their arithmetic was
linear in the direction — and reflecting reproduces them exactly; it is
done explicitly so that the arcs, which mirror by negating and swapping
their angles, inherit it instead of getting it right four more times.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import Enum
from typing import TYPE_CHECKING, Optional

from kenforma.drawing._abc import Annotation
from kenforma.drawing.annotation.datum_symbol import _resolve_attachment
from kenforma.drawing.annotation.gdt import FCF_TEXT_HEIGHT_MM

if TYPE_CHECKING:
    from kenforma.drawing.backend.svg import SVGBackend
    from kenforma.drawing.document import Drawing


class WeldSide(Enum):
    """Which side of the joint the weld goes on.

    The values are what a backend prints if it ever needs the word; the
    drawn instruction is the symbol's position relative to the reference
    line, which is what a welder reads.
    """

    ARROW = 'ARROW SIDE'
    OTHER = 'OTHER SIDE'
    BOTH = 'BOTH SIDES'


class WeldType(Enum):
    """The shape drawn on the reference line.

    The groove family is complete: A2.4's eight groove preparations less
    the scarf, which is a brazing symbol. The four straight-sided ones
    shipped in D5.9; the four curved ones are the reason
    :class:`WeldGeometry` grew an ``arcs`` field.

    Five non-groove types sit below them, and they are the reason it
    then grew a ``circles`` one — a groove symbol is an open profile
    and three of these are not. **Two A2.4 types are deliberately still
    missing**: see the module docstring.
    """

    FILLET = 'FILLET'
    SQUARE = 'SQUARE GROOVE'
    VEE = 'V-GROOVE'
    BEVEL = 'BEVEL GROOVE'
    U_GROOVE = 'U-GROOVE'
    J_GROOVE = 'J-GROOVE'
    FLARE_V = 'FLARE-V-GROOVE'
    FLARE_BEVEL = 'FLARE-BEVEL-GROOVE'

    #: One symbol for two welds, which is A2.4's own arrangement rather
    #: than an economy here: a plug weld fills a round hole and a slot
    #: weld an elongated one, and the rectangle on the reference line
    #: says neither — the hole's shape is on the drawing, not on the
    #: symbol. Splitting it into two enum members would put a
    #: distinction on the sheet that the standard does not draw.
    PLUG_SLOT = 'PLUG OR SLOT WELD'
    SPOT = 'SPOT WELD'
    SEAM = 'SEAM WELD'
    BACK = 'BACK OR BACKING WELD'
    SURFACING = 'SURFACING WELD'


#: The eight that depict a groove's cross-section, and so open at the
#: reference line and narrow away from it. The five below them do not —
#: a plug's rectangle is the same width all the way — so the rule that
#: catches an inverted V is stated over this set rather than over
#: ``WeldType``, where it would be false.
GROOVE_WELD_TYPES: frozenset = frozenset({
    WeldType.FILLET, WeldType.SQUARE, WeldType.VEE, WeldType.BEVEL,
    WeldType.U_GROOVE, WeldType.J_GROOVE, WeldType.FLARE_V,
    WeldType.FLARE_BEVEL,
})


#: Lettering height, matching the frames and the finish symbols so a
#: sheet carrying all three prints alike.
WELD_TEXT_HEIGHT_MM: float = FCF_TEXT_HEIGHT_MM

#: Length of the reference line, before the tail.
WELD_REFERENCE_LENGTH_MM: float = 22.0

#: Size of a weld symbol — the leg of a fillet, the depth of a groove.
WELD_SYMBOL_SIZE_MM: float = 3.5

#: Clearance between a symbol and the text beside it, and between the
#: reference line and that text.
#:
#: There is deliberately **no** gap between the reference line and the
#: symbol itself. A2.4 puts the fillet's horizontal leg *on* the line
#: and the groove symbols' openings *on* it — the line is part of the
#: symbol, not a rail it sits near. A 0.4 mm gap was there in the first
#: version and is invisible at sheet scale, which is why the test that
#: caught it asserts the points touch rather than that the picture
#: looks right.
WELD_SYMBOL_CLEARANCE_MM: float = 0.4

#: The seam symbol's band, as fractions of the symbol. Half its height
#: is given as a fraction of the circle's radius, and how far it reaches
#: past the circle as a fraction of the symbol's width. Both are layout
#: choices — the *form* is A2.4's (a circle with a band through it, the
#: band reaching past on both sides); these two numbers are not, and say
#: so here rather than implying otherwise.
SEAM_BAND_HALF_HEIGHT: float = 0.45
SEAM_BAND_OVERHANG: float = 0.2

#: Radius of the weld-all-around circle at the kink.
WELD_ALL_AROUND_RADIUS_MM: float = 1.6

#: The field-weld flag: a right triangle on a staff at the kink.
WELD_FLAG_HEIGHT_MM: float = 4.5
WELD_FLAG_WIDTH_MM: float = 2.5

#: Length of each fork of the tail.
WELD_TAIL_LENGTH_MM: float = 3.0

#: Stroke width — the thin line, as the other symbols of this class.
WELD_STROKE_WIDTH_MM: float = 0.25

#: Gap between a weld symbol and the text beside it. Wider than the
#: other symbols' because the text sits alongside a shape rather
#: than under a line, and at 0.8 the size digit touched the
#: fillet's vertical leg in the first render.
WELD_TEXT_GAP_MM: float = 1.4

#: Where the symbol sits relative to its joint when the author gave no
#: ``pos``. Longer than a finish symbol's: a weld symbol is wider, and
#: a short leader would put the reference line on top of the joint.
WELD_DEFAULT_OFFSET_MM: tuple = (16.0, 12.0)


@dataclass(frozen=True)
class WeldGeometry:
    """A laid-out welding symbol, in sheet mm.

    ``kink`` is where the arrow meets the reference line; everything
    else is placed from there, so a renderer never decides anything.
    """

    reference:  tuple                 # (kink, far end)
    arrow:      Optional[tuple] = None    # (kink, joint) — tip at joint
    shapes:     tuple = ()            # runs of points, each a polyline
    arcs:       tuple = ()            # (centre, radius, start°, end°), CCW
    circles:    tuple = ()            # (centre, radius) — closed, part of
                                      # the symbol, unlike ``all_around``
    all_around: Optional[tuple] = None    # (centre, radius)
    flag:       Optional[tuple] = None    # three points, filled
    tail:       tuple = ()            # the two forks, as point pairs
    texts:      tuple = ()            # (x, y, text, anchor)

    @property
    def kink(self) -> tuple:
        return self.reference[0]

    def outline_points(self) -> tuple:
        """Every point the drawn symbol actually reaches.

        Polyline vertices, plus each arc's two ends **and its axis
        crossings** — the quarter points a sweep passes through, which
        are where a circular arc is furthest out and are invisible to
        anything that looks only at endpoints. A closed circle is the
        same question with no ends to fall back on: all four of its
        quarter points, which bound it exactly.

        This exists because the arcs arrived after the tests did.
        ``tests/test_drawing_weld.py`` asserts which side of the
        reference line the symbol sits on by comparing every drawn
        point's y against the line's, and that assertion is the one
        this module is most careful about — a fillet on the wrong side
        of a bracket is a part welded backwards. Had the curved grooves
        put their geometry somewhere the side check could not see, the
        check would have kept passing while covering less, which is the
        worst way for a test to fail.
        """
        points = [p for run in self.shapes for p in run if p is not None]
        for centre, radius, start_deg, end_deg in self.arcs:
            points.extend(_arc_extremes(centre, radius, start_deg, end_deg))
        for centre, radius in self.circles:
            points.extend(_circle_extremes(centre, radius))
        return tuple(points)

    @property
    def bbox(self) -> tuple:
        points = self.outline_points()
        xs = [p[0] for p in points] + [self.reference[0][0],
                                       self.reference[1][0]]
        ys = [p[1] for p in points] + [self.reference[0][1],
                                       self.reference[1][1]]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass
class WeldSymbol(Annotation):
    """A welding symbol, pointing at the joint it applies to.

    Parameters
    ----------
    weld
        A :class:`WeldType`.
    side
        A :class:`WeldSide`. Required — which side of the reference line
        the symbol sits on *is* the instruction, and a fillet on the
        wrong side of a bracket is a part welded backwards.
    size
        Leg length or groove depth, as the author wrote it: ``'6'``,
        ``'1/4'``. Drawn to the left of the symbol.
    length_pitch
        ``'50-100'`` for a 50 long weld on a 100 pitch. Drawn to its
        right.
    process
        Specification, process or reference, carried in the tail.
    field_weld
        The flag: this weld is made on site rather than in the shop.
    all_around
        The circle at the kink: the weld continues all the way round the
        joint.
    applies_to
        A ``ViewFace``, or an annotation with a ``pos``.
    pos
        Where the kink sits, sheet mm. Defaults to an offset from the
        attachment point.
    """

    weld:         WeldType = None
    side:         WeldSide = None
    size:         Optional[str] = None
    length_pitch: Optional[str] = None
    process:      Optional[str] = None
    field_weld:   bool = False
    all_around:   bool = False
    applies_to:   object = None
    pos:          Optional[tuple] = None

    def __post_init__(self):
        if self.weld is None or not isinstance(self.weld, WeldType):
            raise ValueError(
                f'WeldSymbol needs a weld type from WeldType, got '
                f'{self.weld!r}.')
        if self.side is None or not isinstance(self.side, WeldSide):
            raise ValueError(
                'WeldSymbol needs a side from WeldSide. Which side of the '
                'reference line the symbol sits on is the instruction '
                '(AWS A2.4) — a fillet on the wrong side of a bracket is a '
                'part welded backwards, so there is no default.')
        if self.weld is WeldType.SURFACING and self.side is not WeldSide.ARROW:
            raise ValueError(
                f'A surfacing weld symbol goes on the arrow side (AWS A2.4), '
                f'and got side={self.side.name}. Surfacing lays a bead onto '
                f'a surface rather than joining two members, so there is no '
                f'other side of it for the symbol to describe — an '
                f'other-side or both-sides surfacing symbol is an '
                f'instruction with no reading. Point the arrow at the '
                f'surface being built up and use WeldSide.ARROW.')
        if self.pos is not None:
            self.pos = tuple(self.pos)

    def uses_default_tolerance(self) -> bool:
        """False: a weld symbol carries no plus/minus tolerance."""
        return False

    def as_text(self, *, ascii_only: bool = False) -> str:
        parts = [self.weld.value, self.side.value]
        if self.size:
            parts.append(str(self.size))
        return f'<weld {" ".join(parts)}>'

    def render(self, backend: 'SVGBackend', drawing: 'Drawing') -> None:
        _emit_weld_svg(backend, compute_weld_geometry(self, drawing))

    def render_pdf(self, backend, drawing: 'Drawing') -> None:
        _emit_weld_pdf(backend, compute_weld_geometry(self, drawing))

    def render_latex(self, backend, drawing: 'Drawing') -> None:
        _emit_weld_latex(backend, compute_weld_geometry(self, drawing))

    def render_dxf(self, backend, drawing: 'Drawing') -> None:
        _emit_weld_dxf(backend, compute_weld_geometry(self, drawing))


def compute_weld_geometry(weld: WeldSymbol, drawing) -> WeldGeometry:
    """Lay the symbol out in sheet mm. Pure arithmetic, no backend."""
    if weld.applies_to is None and weld.pos is not None:
        kink = joint = weld.pos
    else:
        joint, kink = _resolve_attachment(
            weld, drawing,
            default_offset=WELD_DEFAULT_OFFSET_MM,
            needs='A weld symbol points at a joint (AWS A2.4) — pass '
                  'applies_to=view.face(<named face>), or a bare pos.')
    kink = tuple(kink)
    y = kink[1]
    far = (kink[0] + WELD_REFERENCE_LENGTH_MM, y)

    shapes: list = []
    arcs: list = []
    circles: list = []
    # Below the line is the ARROW side. The mnemonic is that the symbol
    # sits on the side of the line the arrow is heading toward, and
    # getting it backwards is the mistake this module is most careful
    # about.
    sides = {WeldSide.ARROW: (-1,), WeldSide.OTHER: (1,),
             WeldSide.BOTH: (-1, 1)}[weld.side]
    symbol_x = kink[0] + WELD_REFERENCE_LENGTH_MM / 2.0
    for direction in sides:
        points, side_arcs, side_circles = _weld_shape(
            weld.weld, symbol_x, y, direction)
        shapes.append(points)
        arcs.extend(side_arcs)
        circles.extend(side_circles)

    # The size and the length–pitch go to the left and the right of the
    # *symbol*, so both are measured from the symbol's own extent rather
    # than from ``WELD_SYMBOL_SIZE_MM``. Those were the same number while
    # every symbol was one width; the flare grooves are wider on the
    # right, and a constant there would have put ``50-100`` through the
    # middle of one. The left edge is the same lesson taken before it
    # bites: a seam's band reaches past its circle on both sides, so a
    # constant left edge would put the size digit inside the symbol.
    own_points = _first_side_points(shapes, arcs, circles, sides)
    left_edge = min(p[0] for p in own_points)
    right_edge = max(p[0] for p in own_points)
    texts: list = []
    if weld.size:
        texts.append((left_edge - WELD_TEXT_GAP_MM,
                      y + _text_offset(sides[0]), str(weld.size), 'end'))
    if weld.length_pitch:
        texts.append((right_edge + WELD_TEXT_GAP_MM,
                      y + _text_offset(sides[0]),
                      str(weld.length_pitch), 'start'))

    tail: tuple = ()
    if weld.process:
        tail = (
            (far, (far[0] + WELD_TAIL_LENGTH_MM, y + WELD_TAIL_LENGTH_MM)),
            (far, (far[0] + WELD_TAIL_LENGTH_MM, y - WELD_TAIL_LENGTH_MM)),
        )
        texts.append((far[0] + WELD_TAIL_LENGTH_MM + WELD_TEXT_GAP_MM,
                      y - WELD_TEXT_HEIGHT_MM / 3.0,
                      str(weld.process), 'start'))

    return WeldGeometry(
        reference=(kink, far),
        arrow=None if joint == kink else (kink, tuple(joint)),
        shapes=tuple(shapes),
        arcs=tuple(arcs),
        circles=tuple(circles),
        all_around=((kink, WELD_ALL_AROUND_RADIUS_MM)
                    if weld.all_around else None),
        flag=_flag(kink) if weld.field_weld else None,
        tail=tail,
        texts=tuple(texts),
    )


def _first_side_points(shapes, arcs, circles, sides) -> list:
    """Every point of the symbol drawn on the side the text sits on.

    ``BOTH`` draws two mirror images, and the text goes beside the first
    of them; both have the same x, so which one is read does not matter
    for a left or a right edge — it is taken from the first because that
    is the one the caller has already chosen for the baseline offset,
    and the two answers must not be allowed to come from different
    symbols.
    """
    points = [p for p in shapes[0] if p is not None]
    per_side = len(arcs) // len(sides) if arcs else 0
    for centre, radius, start_deg, end_deg in arcs[:per_side]:
        points.extend(_arc_extremes(centre, radius, start_deg, end_deg))
    per_side = len(circles) // len(sides) if circles else 0
    for centre, radius in circles[:per_side]:
        points.extend(_circle_extremes(centre, radius))
    return points


def _text_offset(direction: int) -> float:
    """Baseline offset for text beside a symbol on ``direction``'s side.

    Text sits on the same side as the symbol it dimensions, so a reader
    is never left pairing a number with the wrong one of two welds.
    """
    if direction < 0:
        return -(WELD_SYMBOL_CLEARANCE_MM + WELD_SYMBOL_SIZE_MM
                 + WELD_TEXT_HEIGHT_MM * 0.15)
    return WELD_SYMBOL_CLEARANCE_MM + WELD_TEXT_HEIGHT_MM * 0.2


def _arc_extremes(centre: tuple, radius: float,
                  start_deg: float, end_deg: float) -> list:
    """An arc's endpoints and the axis crossings inside its sweep.

    Where a circular arc reaches furthest out is either an end or a
    quarter point, so those five candidates bound it exactly. Used by
    ``WeldGeometry.outline_points`` — see there for why an arc must not
    be invisible to the side check.
    """
    cx, cy = centre
    span = (end_deg - start_deg) % 360.0
    angles = [start_deg, end_deg]
    angles += [axis for axis in (0.0, 90.0, 180.0, 270.0)
               if 0.0 < (axis - start_deg) % 360.0 < span]
    return [(cx + radius * math.cos(math.radians(a)),
             cy + radius * math.sin(math.radians(a))) for a in angles]


def _circle_extremes(centre: tuple, radius: float) -> list:
    """A closed circle's four quarter points.

    Not ``_arc_extremes(centre, r, 0, 360)``: a full turn has a span of
    zero under that function's modular arithmetic, so it would report
    the right-hand point twice and nothing else. A circle has no ends
    to fall back on, which is exactly why it needs its own.
    """
    cx, cy = centre
    return [(cx + radius, cy), (cx - radius, cy),
            (cx, cy + radius), (cx, cy - radius)]


def _weld_shape(weld: WeldType, x: float, y: float, direction: int) -> tuple:
    """One weld symbol, as ``(run of points, arcs)``, sitting on ``y``.

    ``direction`` is −1 below the line and +1 above. The symbol is laid
    out once in the **above** frame and *reflected* for the arrow side,
    rather than computed twice with a sign in the arithmetic. That makes
    the mirror property structural: an arrow-side fillet and an
    other-side fillet cannot come out different sizes, because there is
    only one of them and the other is its image. It was already true of
    the four straight-sided symbols — every one of their formulas was
    linear in ``direction`` — and reflecting reproduces them exactly.
    Doing it explicitly is what lets the curved grooves inherit it,
    because an arc mirrors by negating and swapping its angles and that
    is not something to get right in four separate shape branches.

    A ``None`` in the run breaks it into separate strokes, as it always
    has: a square groove is two lines, not one path doubling back.
    """
    points, arcs, circles = _weld_shape_above(weld, x, y)
    if direction > 0:
        return points, arcs, circles
    return (
        tuple(None if p is None else (p[0], 2.0 * y - p[1]) for p in points),
        # Reflecting a centre reflects its arc; the sweep is then
        # traced the other way round, so counter-clockwise from start
        # to end becomes counter-clockwise from −end to −start.
        tuple(((cx, 2.0 * y - cy), r, -end_deg, -start_deg)
              for (cx, cy), r, start_deg, end_deg in arcs),
        # A circle has no sweep to reverse: reflecting its centre is
        # the whole of it.
        tuple(((cx, 2.0 * y - cy), r) for (cx, cy), r in circles),
    )


def _weld_shape_above(weld: WeldType, x: float, base: float) -> tuple:
    """Every symbol, drawn above the reference line, as
    ``(points, arcs, circles)``.

    The eight in :data:`GROOVE_WELD_TYPES` **open at the line and
    narrow away from it**, because that is what those symbols depict:
    the groove's cross-section, wide where it meets the joint face and
    narrow at its root. The V and the bevel came out inverted in D5.9's
    first render and read as different symbols, which is why
    ``TestTheGrooveSymbolsOpenAtTheLine`` exists and why every groove
    added since is checked against the same rule. **The five below them
    are not grooves and the rule does not hold for them** — a plug's
    rectangle is the same width all the way — which is what
    ``GROOVE_WELD_TYPES`` is for.

    The vertical leg is always on the **left** — A2.4 puts it there
    whichever way the arrow points, for the bevel and its curved
    counterparts alike.
    """
    size = WELD_SYMBOL_SIZE_MM
    radius = size / 2.0
    root = base + size            # the far side of a full-depth groove
    mid = base + radius           # where a U's straight legs give way
    round_centre = (x + radius, mid)   # the U's round, and the J's half of it
    spot_centre = (x + radius, mid)    # a spot's circle, tangent to the line
    back_centre = (x + radius, base)   # a back weld's half-round, and one of
                                       # the surfacing weld's two

    if weld is WeldType.FILLET:
        # Right triangle, perpendicular leg on the LEFT.
        return ((x, base), (x, root), (x + size, base), (x, base)), (), ()
    if weld is WeldType.SQUARE:
        return ((x, base), (x, root), None,
                (x + size, base), (x + size, root)), (), ()
    if weld is WeldType.VEE:
        return ((x, base), (x + radius, root), (x + size, base)), (), ()
    if weld is WeldType.BEVEL:
        return ((x, base), (x, root), (x + size, base)), (), ()

    # ── The curved four ──────────────────────────────────────────────────
    # A U-groove symbol is the letter U: two straight legs down from the
    # line and a half-round root. A J-groove is that with its left half
    # replaced by a straight leg to full depth — the square member of the
    # joint — which is exactly how a bevel relates to a V, one radius
    # later. The two share ``round_centre`` and ``radius`` rather than
    # each deriving them, so a J cannot end up a different size from the
    # U it is half of.
    if weld is WeldType.U_GROOVE:
        return (((x, base), (x, mid), None, (x + size, mid), (x + size, base)),
                ((round_centre, radius, 0.0, 180.0),), ())
    if weld is WeldType.J_GROOVE:
        return (((x, base), (x, root), (x + radius, root), None,
                 (x + size, mid), (x + size, base)),
                ((round_centre, radius, 0.0, 90.0),), ())

    # The flare grooves are the gap left by rounded members — two bent
    # sheets back to back, a bar against a plate — so their faces are
    # the members' own surfaces, which bulge *into* the groove. Both
    # arcs are convex toward the groove, which is what distinguishes a
    # flare-V from a V on the sheet and is the whole content of the
    # symbol.
    #
    # Each is the exact tangent construction for its joint at the width
    # every symbol here shares, rather than a curve fitted to a box:
    #
    #   flare-V       two members of radius ``size``, tangent to each
    #                 other at the root and reaching the joint face at
    #                 their crowns — so the arcs leave the reference
    #                 line horizontally, meet in a cusp at depth
    #                 ``size``, and span ``2 * size``.
    #   flare-bevel   **exactly half of that**: one such member touching
    #                 a flat one, which is what the joint is and what
    #                 the name says. Same radius, same depth, half the
    #                 width — the arc is the flare-V's own, moved to
    #                 meet the straight member.
    #
    # Two things this went through before it was right, both caught by
    # looking at the rendered sheet rather than by any assertion. A
    # flare-bevel has **no flat at its root**: a round member touches a
    # flat one at a point, and a flat drawn there is a root face the
    # joint does not have. And the radius was ``size/2`` first, which is
    # the tangent construction that fits the width the other seven
    # share — but it draws the flares at half everything else's depth,
    # and beside a V-groove on the same sheet they read as faint marks
    # rather than as symbols. So the *depth* is what is held equal here
    # and the width follows, which is why these two are the only members
    # of the family that are not ``size`` wide.
    if weld is WeldType.FLARE_V:
        return ((), (((x, root), size, 270.0, 360.0),
                     ((x + 2.0 * size, root), size, 180.0, 270.0)), ())
    if weld is WeldType.FLARE_BEVEL:
        return (((x, base), (x, root)),
                (((x + size, root), size, 180.0, 270.0),), ())

    # ── The five non-groove types ────────────────────────────────────────
    # None of these depicts a groove's cross-section, so none of them
    # opens at the line and narrows away from it. That rule is stated
    # over ``GROOVE_WELD_TYPES`` rather than over ``WeldType`` for this
    # reason, and the tests follow it there.
    #
    # A plug weld fills a round hole through one member and a slot weld
    # an elongated one; A2.4 draws one rectangle for both, because the
    # hole's shape is on the drawing rather than on the symbol. The
    # rectangle is open at the reference line for the family's reason —
    # the line is part of the symbol, not a rail it sits near.
    if weld is WeldType.PLUG_SLOT:
        return (((x, base), (x, root), (x + size, root), (x + size, base)),
                (), ())

    # Spot and seam are the two closed ones, and the reason
    # ``WeldGeometry`` grew ``circles``: a circle is not an arc with the
    # same start and end angle — swept that way it has zero span, which
    # is what ``svg_arc_path`` and every other helper here correctly
    # refuse to draw.
    #
    # Drawn tangent to the reference line on the side the author asked
    # for. **A2.4's other placement is not drawn**: for resistance spot
    # and seam welding the symbol is centred *on* the line and has no
    # arrow-side or other-side significance, which this module cannot
    # express — ``WeldSide`` has no value meaning "neither", and the
    # layout machinery builds a symbol above the line and reflects it.
    # The tangent placement is the correct one for arc spot and arc seam
    # welds. Named here so the gap is a known one rather than a silence.
    if weld is WeldType.SPOT:
        return ((), (), ((spot_centre, radius),))

    # A seam is a continuous line of spots, and the symbol says so: the
    # spot's own circle, crossed by the band that makes it continuous.
    # The circle is shared with SPOT rather than rebuilt, so a seam
    # cannot come out a different size from the spot it is a run of.
    # The band's proportions are a layout choice and not a claim about
    # the standard's dimensions — the same disclosure
    # ``surface_finish.py`` makes about its field positions. What is
    # from the standard is the form: a circle with a band through it,
    # the band reaching past the circle on both sides.
    if weld is WeldType.SEAM:
        band = radius * SEAM_BAND_HALF_HEIGHT
        overhang = size * SEAM_BAND_OVERHANG
        return (((x - overhang, base + radius - band),
                 (x + size + overhang, base + radius - band), None,
                 (x - overhang, base + radius + band),
                 (x + size + overhang, base + radius + band)),
                (), ((spot_centre, radius),))

    # A back or backing weld is a half-round sitting on the line, convex
    # away from it: the bead deposited behind the joint. Its flat side
    # *is* the reference line, so there is no polyline — the same
    # arrangement every symbol here uses, one step further.
    if weld is WeldType.BACK:
        return ((), ((back_centre, radius, 0.0, 180.0),), ())

    # A surfacing weld is two of exactly that, side by side — the
    # scalloped bead of material laid onto a surface. They share
    # ``radius`` with the back weld rather than deriving their own, so
    # the two symbols cannot disagree about how tall a half-round is,
    # and the pair is the second member of the family that is not
    # ``size`` wide (the flare grooves are the first).
    if weld is WeldType.SURFACING:
        return ((), ((back_centre, radius, 0.0, 180.0),
                     ((x + size + radius, base), radius, 0.0, 180.0)), ())
    raise ValueError(f'no shape for {weld!r}')      # pragma: no cover


def _flag(kink: tuple) -> tuple:
    """The field-weld flag: a filled right triangle on a staff.

    Drawn above the kink, flying to the right — A2.4's orientation, and
    the one a welder reads as 'made on site' rather than as a stray
    triangle.
    """
    x, y = kink
    top = y + WELD_FLAG_HEIGHT_MM
    return ((x, y), (x, top), (x + WELD_FLAG_WIDTH_MM,
                               top - WELD_FLAG_HEIGHT_MM / 3.0))


# ── Emitters ──────────────────────────────────────────────────────────────────

def _runs(geom: WeldGeometry) -> list:
    """Every stroked run, as lists of points.

    ``None`` inside a shape breaks it into separate runs — a square
    groove is two strokes, not one path doubling back.
    """
    out = [[geom.reference[0], geom.reference[1]]]
    for shape in geom.shapes:
        current: list = []
        for point in shape:
            if point is None:
                if len(current) > 1:
                    out.append(current)
                current = []
            else:
                current.append(point)
        if len(current) > 1:
            out.append(current)
    for fork in geom.tail:
        out.append([fork[0], fork[1]])
    if geom.flag:
        out.append([geom.flag[0], geom.flag[1]])
    return out


def _emit_weld_svg(backend, geom: WeldGeometry) -> None:
    from kenforma.drawing.annotation._svg_helpers import svg_arc_path, svg_font_size
    from kenforma.drawing.annotation.datum_symbol import _emit_leader_svg
    from kenforma.drawing.backend._styles import fmt
    from kenforma.drawing.backend.svg import _xml_escape

    backend.emit_line(
        f'    <g class="weld-symbol" stroke="black" fill="none" '
        f'stroke-width="{fmt(WELD_STROKE_WIDTH_MM)}">')
    for run in _runs(geom):
        points = ' '.join(f'{fmt(x)},{fmt(y)}' for x, y in run)
        backend.emit_line(f'      <polyline points="{points}"/>')
    for (cx, cy), r, start_deg, end_deg in geom.arcs:
        path = svg_arc_path(cx, cy, r, start_deg, end_deg)
        if path:
            backend.emit_line(f'      <path d="{path}"/>')
    for (cx, cy), r in geom.circles + (
            (geom.all_around,) if geom.all_around else ()):
        backend.emit_line(
            f'      <circle cx="{fmt(cx)}" cy="{fmt(cy)}" r="{fmt(r)}"/>')
    if geom.flag:
        points = ' '.join(f'{fmt(x)},{fmt(y)}' for x, y in geom.flag)
        backend.emit_line(
            f'      <polygon points="{points}" fill="black"/>')
    for x, y, text, anchor in geom.texts:
        backend.emit_line(
            f'      <g transform="translate({fmt(x)},{fmt(y)}) scale(1,-1)">'
            f'<text x="0" y="0" font-size="{svg_font_size(WELD_TEXT_HEIGHT_MM)}" '
            f'font-family="DejaVu Sans, Helvetica, Arial, Liberation Sans, sans-serif" text-anchor="{anchor}" stroke="none" '
            f'fill="black">{_xml_escape(text)}</text></g>')
    # Inside the group, not after it. ``_line_svg`` emits a bare
    # ``<line>`` with no stroke of its own, so a leader emitted after
    # ``</g>`` inherits SVG's default ``stroke: none`` and does not
    # draw — while its arrowhead, a ``<polygon>`` with an explicit
    # fill, does. That is what shipped: an arrowhead sitting on the
    # joint with nothing joining it to the reference line, on the one
    # sheet added to prove weld symbols reach real output. A2.4's arrow
    # is what says which joint the symbol applies to and which side is
    # the arrow side, so a weld symbol without it is not a weaker
    # instruction, it is not one.
    if geom.arrow:
        _emit_leader_svg(backend, geom.arrow[0], geom.arrow[1])
    backend.emit_line('    </g>')


def _emit_weld_pdf(backend, geom: WeldGeometry) -> None:
    from kenforma.drawing.annotation._pdf_helpers import (
        pdf_draw_arc, pdf_draw_line, pdf_draw_text,
    )
    from kenforma.drawing.annotation.datum_symbol import _pdf_leader

    canvas = backend._canvas
    canvas.saveState()
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(WELD_STROKE_WIDTH_MM)
    for run in _runs(geom):
        for p0, p1 in zip(run, run[1:]):
            pdf_draw_line(canvas, p0, p1)
    for (cx, cy), r, start_deg, end_deg in geom.arcs:
        pdf_draw_arc(canvas, cx, cy, r, start_deg, end_deg)
    for (cx, cy), r in geom.circles + (
            (geom.all_around,) if geom.all_around else ()):
        canvas.circle(cx, cy, r, stroke=1, fill=0)
    if geom.flag:
        canvas.setFillColorRGB(0, 0, 0)
        path = canvas.beginPath()
        path.moveTo(*geom.flag[0])
        for point in geom.flag[1:]:
            path.lineTo(*point)
        path.close()
        canvas.drawPath(path, stroke=0, fill=1)
    canvas.restoreState()

    for x, y, text, anchor in geom.texts:
        pdf_draw_text(canvas, x, y, text, size=WELD_TEXT_HEIGHT_MM,
                      anchor=anchor)
    if geom.arrow:
        _pdf_leader(canvas, geom.arrow[0], geom.arrow[1])


def _emit_weld_latex(backend, geom: WeldGeometry) -> None:
    from kenforma.drawing.annotation._latex_helpers import (
        tex_draw_arc, tex_draw_circle, tex_draw_polygon, tex_draw_polyline,
        tex_draw_text,
    )
    from kenforma.drawing.annotation.datum_symbol import _latex_leader

    for run in _runs(geom):
        tex_draw_polyline(backend, run, width_mm=WELD_STROKE_WIDTH_MM)
    for (cx, cy), r, start_deg, end_deg in geom.arcs:
        tex_draw_arc(backend, cx, cy, r, start_deg, end_deg,
                     width_mm=WELD_STROKE_WIDTH_MM)
    for (cx, cy), r in geom.circles + (
            (geom.all_around,) if geom.all_around else ()):
        tex_draw_circle(backend, cx, cy, r, width_mm=WELD_STROKE_WIDTH_MM)
    if geom.flag:
        tex_draw_polygon(backend, geom.flag, fill=True)
    for x, y, text, anchor in geom.texts:
        tex_draw_text(backend, x, y, text, size=WELD_TEXT_HEIGHT_MM,
                      anchor=anchor)
    if geom.arrow:
        _latex_leader(backend, geom.arrow[0], geom.arrow[1])


def _emit_weld_dxf(backend, geom: WeldGeometry) -> None:
    from kenforma.drawing.annotation._dxf_helpers import (
        dxf_draw_arc, dxf_draw_circle, dxf_draw_polygon, dxf_draw_polyline,
        dxf_draw_text,
    )
    from kenforma.drawing.annotation.datum_symbol import _dxf_leader

    for run in _runs(geom):
        dxf_draw_polyline(backend, run, width_mm=WELD_STROKE_WIDTH_MM)
    for (cx, cy), r, start_deg, end_deg in geom.arcs:
        dxf_draw_arc(backend, cx, cy, r, start_deg, end_deg)
    for (cx, cy), r in geom.circles + (
            (geom.all_around,) if geom.all_around else ()):
        dxf_draw_circle(backend, cx, cy, r)
    if geom.flag:
        dxf_draw_polygon(backend, geom.flag, fill=True)
    for x, y, text, anchor in geom.texts:
        dxf_draw_text(backend, x, y, text, size=WELD_TEXT_HEIGHT_MM,
                      anchor=anchor)
    if geom.arrow:
        _dxf_leader(backend, geom.arrow[0], geom.arrow[1])
