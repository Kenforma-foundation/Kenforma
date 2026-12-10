"""
tests/test_drawing_weld.py
===========================
Welding symbols — AWS A2.4, the other half of the D5 tail the D6
outline §5 recommended moving out of D6.

The thing that must not be wrong
--------------------------------
**Which side of the reference line the symbol sits on is the
instruction.** A2.4: below the line means the weld goes on the *arrow
side* of the joint, above means the *other side*, both means both. A
fillet on the wrong side of a bracket is a part welded backwards, and
nothing else on the sheet contradicts it — so the side is asserted here
by comparing the symbol's y against the reference line's, not by
trusting a sign in the module.

What the render caught
----------------------
The V-groove and the bevel came out **upside down** in the first
version — a ∧ where the standard draws a V. Both symbols depict the
groove's cross-section, which is wide where it meets the joint face and
narrow at its root, so the opening belongs at the reference line and
the point away from it. Drawn the other way up it is a different symbol
and reads as one. Every test in ``TestTheGrooveSymbolsOpenAtTheLine``
exists because of that, and each asserts the opening rather than the
shape's outline, so a future inversion fails rather than merely looking
different.

The curved four cost two more renders. A flare-bevel came out with a
**flat at its root**, which is a root face the joint does not have — a
round member touches a flat one at a point. Widening it to match the
other seven then made its arc so shallow near the reference line that
the symbol read as a spike. Neither was visible in any assertion; both
were obvious in the picture. What is asserted here instead is the
property each mistake broke: ``test_a_flare_bevel_has_no_root_face``
and ``test_a_flare_bevel_is_half_a_flare_v``.

The side check had to be taught about arcs
------------------------------------------
``TestWhichSideTheSymbolSitsOn`` compares every drawn point's y against
the reference line's, and until the curved grooves arrived every drawn
point was a polyline vertex. Had the arcs stayed outside what that
check can see, it would have gone on passing while covering half the
symbols — a test that quietly stops testing, which is worse than one
that fails. So the geometry object grew ``outline_points()``, the
checks here read it rather than ``shapes``, and
``TestTheSideCheckSeesTheArcs`` asserts that it does.

A shipped sheet carries one now
-------------------------------
For four rounds this docstring explained why none did: the shipped
drawings were a machined aluminium plate, two views of the same, a
ceramic mug and a carbon-fibre wing, none of them welded, and putting a
weld symbol on one to buy sweep coverage would have put a false
instruction on a real drawing — the one thing this package is most
careful not to do. The answer was never to relax that; it was to want a
welded part, which the kernel seat built as
``examples/gusset_weldment.kenforma``.

``drawings/gusset_weldment.kendraw`` is that sheet, and the drawings
sweep exercises it through all four backends automatically. **The
coverage here stays anyway**, and is not redundant with it: the sweep
renders one drawing's two symbols, while this module drives all eight
weld types, both sides, every field and every refusal — the cases a
single honest sheet has no reason to carry.
"""

from __future__ import annotations

import pytest

from kenforma.drawing import Drawing, Sheet
from kenforma.drawing.annotation import (                # noqa: E402
    WeldSide,
    WeldSymbol,
    WeldType,
    compute_weld_geometry,
)
from kenforma.drawing.annotation.weld import (           # noqa: E402
    GROOVE_WELD_TYPES,
    WELD_REFERENCE_LENGTH_MM,
    _runs,
)


def _geom(**kwargs):
    kwargs.setdefault('weld', WeldType.FILLET)
    kwargs.setdefault('side', WeldSide.ARROW)
    kwargs.setdefault('pos', (0.0, 0.0))
    return compute_weld_geometry(WeldSymbol(**kwargs), None)


def _points(geom):
    """Every point the symbol is drawn through, arcs included.

    Reads ``outline_points`` rather than ``shapes`` on purpose: half the
    groove family is arcs, and a side check that could not see them
    would be checking four symbols while appearing to check eight.
    """
    return list(geom.outline_points())


CURVED = [WeldType.U_GROOVE, WeldType.J_GROOVE,
          WeldType.FLARE_V, WeldType.FLARE_BEVEL]

NON_GROOVE = [WeldType.PLUG_SLOT, WeldType.SPOT, WeldType.SEAM,
              WeldType.BACK, WeldType.SURFACING]

#: ``(weld, side, sign)`` for every combination A2.4 allows, where the
#: sign is which way from the reference line the symbol must lie. The
#: surfacing weld's two illegal cases are absent rather than skipped:
#: a parametrization that lists what exists reports a count that means
#: something, and a skip in a family sweep reads like a quarantine.
EVERY_LEGAL_SIDE = [
    (weld, side, ok)
    for weld in WeldType
    for side, ok in ((WeldSide.ARROW, -1), (WeldSide.OTHER, 1))
    if not (weld is WeldType.SURFACING and side is not WeldSide.ARROW)
]


# ── The side is the instruction ──────────────────────────────────────────────

class TestWhichSideTheSymbolSitsOn:

    def test_arrow_side_is_below_the_reference_line(self):
        geom = _geom(side=WeldSide.ARROW)
        line_y = geom.reference[0][1]

        assert _points(geom), 'nothing was drawn'
        assert all(y <= line_y for _x, y in _points(geom)), (
            'below the line is the arrow side — the mnemonic is that the '
            'symbol sits on the side the arrow is heading toward')

    def test_other_side_is_above(self):
        geom = _geom(side=WeldSide.OTHER)
        line_y = geom.reference[0][1]

        assert all(y >= line_y for _x, y in _points(geom))

    def test_both_sides_draws_two_symbols_one_each_way(self):
        geom = _geom(side=WeldSide.BOTH)
        line_y = geom.reference[0][1]

        assert len(geom.shapes) == 2
        below, above = geom.shapes
        assert all(y <= line_y for p in below if p for _x, y in [p])
        assert all(y >= line_y for p in above if p for _x, y in [p])

    def test_the_two_are_mirror_images_not_two_drawings(self):
        """An arrow-side fillet and an other-side fillet cannot come out
        different sizes, because one is the reflection of the other."""
        geom = _geom(side=WeldSide.BOTH)
        line_y = geom.reference[0][1]
        below, above = (tuple(p for p in s if p) for s in geom.shapes)

        assert len(below) == len(above)
        for (bx, by), (ax, ay) in zip(below, above):
            assert bx == pytest.approx(ax)
            assert by - line_y == pytest.approx(line_y - ay)

    def test_a_side_is_required(self):
        with pytest.raises(ValueError, match='WeldSide'):
            WeldSymbol(weld=WeldType.FILLET, pos=(0.0, 0.0))

    def test_a_weld_type_is_required(self):
        with pytest.raises(ValueError, match='WeldType'):
            WeldSymbol(side=WeldSide.ARROW, pos=(0.0, 0.0))


# ── The shapes ───────────────────────────────────────────────────────────────

class TestTheGrooveSymbolsOpenAtTheLine:
    """The inversion the first render caught, pinned four ways."""

    def _opening_and_point(self, weld):
        geom = _geom(weld=weld)
        line_y = geom.reference[0][1]
        points = _points(geom)
        at_line = [p for p in points if p[1] == pytest.approx(line_y)]
        away = [p for p in points if p[1] != pytest.approx(line_y)]
        return line_y, at_line, away

    @pytest.mark.parametrize('weld', [WeldType.VEE, WeldType.BEVEL])
    def test_two_points_touch_the_line_and_one_does_not(self, weld):
        _line_y, at_line, away = self._opening_and_point(weld)

        assert len(at_line) == 2, (
            'the groove is wide where it meets the joint face, so two '
            'points of the symbol sit on the reference line')
        assert len(away) == 1, 'and it narrows to one point at the root'

    def test_the_vee_narrows_to_a_point_between_its_legs(self):
        _line_y, at_line, away = self._opening_and_point(WeldType.VEE)
        (left, _), (right, _) = sorted(at_line)
        (px, _py), = away

        assert left < px < right

    def test_the_bevel_keeps_its_perpendicular_leg_on_the_left(self):
        """A2.4 puts it there whichever way the arrow points, and it is
        the detail most often drawn wrong."""
        _line_y, at_line, away = self._opening_and_point(WeldType.BEVEL)
        (left, _), _right = sorted(at_line)
        (px, _py), = away

        assert px == pytest.approx(left)

    def test_the_fillet_is_a_right_triangle_on_the_line(self):
        geom = _geom(weld=WeldType.FILLET)
        line_y = geom.reference[0][1]
        points = [p for p in geom.shapes[0] if p]
        on_line = [p for p in points if p[1] == pytest.approx(line_y)]

        assert len(set(on_line)) == 2, 'one leg lies along the line'
        off = [p for p in points if p[1] != pytest.approx(line_y)]
        assert off, 'and one goes away from it'
        assert off[0][0] == pytest.approx(min(x for x, _ in on_line)), (
            'the perpendicular leg is on the left')

    def test_the_square_groove_is_two_separate_strokes(self):
        """Two parallel lines, not one path doubling back — a square
        groove that came out as a Z would still be two lines' worth of
        ink and the wrong symbol."""
        geom = _geom(weld=WeldType.SQUARE)
        runs = [r for r in _runs(geom) if r != [geom.reference[0],
                                                geom.reference[1]]]

        assert len(runs) == 2
        for run in runs:
            assert len(run) == 2
            assert run[0][0] == pytest.approx(run[1][0]), 'vertical'


# ── The curved four ──────────────────────────────────────────────────────────

class TestTheCurvedGroovesOpenAtTheLineToo:
    """The same rule as the straight-sided four, on the half of the
    family that arrived as arcs.

    Asserted through ``outline_points`` rather than ``shapes``, so an
    arc that wandered onto the wrong side of the line is caught here
    and not only in a picture."""

    @pytest.mark.parametrize('weld', CURVED)
    def test_it_opens_at_the_line_and_narrows_away_from_it(self, weld):
        geom = _geom(weld=weld)
        line_y = geom.reference[0][1]
        points = _points(geom)
        at_line = {round(x, 9) for x, y in points
                   if y == pytest.approx(line_y)}
        away = [p for p in points if p[1] != pytest.approx(line_y)]

        assert len(at_line) == 2, (
            'the groove is wide where it meets the joint face, so the '
            'symbol reaches the reference line at two distinct x')
        assert away, 'and it goes somewhere away from the line'

    @pytest.mark.parametrize('weld', CURVED)
    def test_the_whole_outline_joins_up(self, weld):
        """Every free end of a run or an arc meets another one, or lies
        on the reference line where the symbol is meant to be open.

        This is the assertion form of looking at the picture. A curve
        that starts where nothing ended leaves a gap that no side check,
        bbox or mirror test can see, and that a reader reads as a
        different symbol."""
        geom = _geom(weld=weld)
        line_y = geom.reference[0][1]

        ends = []
        for run in _runs(geom):
            ends += [run[0], run[-1]]
        for centre, radius, start_deg, end_deg in geom.arcs:
            ends += [_polar(centre, radius, start_deg),
                     _polar(centre, radius, end_deg)]
        ends = [e for e in ends
                if (e[0], e[1]) not in (geom.reference[0], geom.reference[1])]

        for point in ends:
            if point[1] == pytest.approx(line_y):
                continue
            shared = [q for q in ends
                      if q[0] == pytest.approx(point[0])
                      and q[1] == pytest.approx(point[1])]
            assert len(shared) > 1, (
                f'{point} is a free end away from the reference line — '
                f'the outline has a gap in it')

    @pytest.mark.parametrize('weld', CURVED)
    def test_it_actually_draws_an_arc(self, weld):
        assert _geom(weld=weld).arcs, 'a curved groove with no curve in it'

    @pytest.mark.parametrize('weld', [WeldType.FILLET, WeldType.SQUARE,
                                      WeldType.VEE, WeldType.BEVEL])
    def test_the_straight_four_still_draw_none(self, weld):
        assert _geom(weld=weld).arcs == ()

    def test_a_j_groove_is_a_u_groove_with_a_squared_left_half(self):
        """Which is how a bevel relates to a V, one radius later — so
        the two share a centre and a radius rather than each deriving
        their own and drifting apart."""
        u_arc, = _geom(weld=WeldType.U_GROOVE).arcs
        j_arc, = _geom(weld=WeldType.J_GROOVE).arcs

        assert j_arc[0] == u_arc[0], 'same centre'
        assert j_arc[1] == pytest.approx(u_arc[1]), 'same radius'

    def test_a_j_groove_keeps_its_perpendicular_leg_on_the_left(self):
        """A2.4 puts it there whichever way the arrow points, for the
        curved preparations as for the bevel."""
        geom = _geom(weld=WeldType.J_GROOVE)
        line_y = geom.reference[0][1]
        points = _points(geom)
        left = min(x for x, _y in points)
        deepest = max(abs(y - line_y) for _x, y in points)
        on_the_left = [y for x, y in points if x == pytest.approx(left)]

        assert min(abs(y - line_y) for y in on_the_left) == \
            pytest.approx(0.0), 'the leg starts on the line'
        assert max(abs(y - line_y) for y in on_the_left) == \
            pytest.approx(deepest), 'and runs to the full depth'

    def test_a_flare_bevel_is_half_a_flare_v(self):
        """Same member, same radius, same depth — one of them against a
        flat instead of against another round one, which is what the
        name says and what the joint is."""
        flare_v = _geom(weld=WeldType.FLARE_V)
        flare_bevel = _geom(weld=WeldType.FLARE_BEVEL)
        line_y = flare_v.reference[0][1]

        assert len(flare_v.arcs) == 2
        assert len(flare_bevel.arcs) == 1
        assert flare_bevel.arcs[0][1] == pytest.approx(flare_v.arcs[0][1])
        depth = lambda g: max(abs(y - line_y)              # noqa: E731
                              for _x, y in _points(g))
        assert depth(flare_bevel) == pytest.approx(depth(flare_v))

    def test_a_flare_bevel_has_no_root_face(self):
        """A round member touches a flat one at a *point*. The first
        version drew a flat between them, which is a root face this
        joint does not have — invisible in every assertion, obvious in
        the render."""
        geom = _geom(weld=WeldType.FLARE_BEVEL)
        line_y = geom.reference[0][1]
        depth = max(abs(y - line_y) for _x, y in _points(geom))
        at_root = {round(x, 9) for x, y in _points(geom)
                   if abs(y - line_y) == pytest.approx(depth)}

        assert len(at_root) == 1, (
            f'the groove closes to a point at its root, not to a face '
            f'{sorted(at_root)} wide')

    def test_a_flare_v_meets_the_line_at_both_ends_of_its_width(self):
        geom = _geom(weld=WeldType.FLARE_V)
        line_y = geom.reference[0][1]
        on_line = sorted(x for x, y in _points(geom)
                         if y == pytest.approx(line_y))

        assert len(on_line) == 2
        assert on_line[1] > on_line[0]


class TestTheSideCheckSeesTheArcs:
    """``outline_points`` is what stops the side check from quietly
    covering half the family. These say it does."""

    def test_an_arcs_extremes_are_in_the_outline(self):
        """A U-groove's deepest point is the crown of its arc — a
        quarter point, not an endpoint. Anything that looked only at
        arc ends would miss it by the arc's whole radius."""
        geom = _geom(weld=WeldType.U_GROOVE)
        line_y = geom.reference[0][1]
        (_centre, radius, _s, _e), = geom.arcs
        deepest = max(abs(y - line_y) for _x, y in _points(geom))

        legs = [abs(y - line_y) for run in geom.shapes for p in run
                if p is not None for _x, y in [p]]
        assert deepest == pytest.approx(max(legs) + radius), (
            'the crown is one radius beyond where the straight legs stop')

    def test_the_bbox_covers_them(self):
        geom = _geom(weld=WeldType.U_GROOVE)
        _x0, y0, _x1, y1 = geom.bbox

        for _x, y in _points(geom):
            assert y0 - 1e-9 <= y <= y1 + 1e-9

    @pytest.mark.parametrize('weld', CURVED)
    def test_the_arcs_mirror_when_both_sides_are_asked_for(self, weld):
        """An arc reflects by negating and swapping its angles. Getting
        that wrong draws the complement — the same circle, the other
        three quarters of it — which is a different symbol, not a
        rotated one."""
        geom = _geom(weld=weld, side=WeldSide.BOTH)
        line_y = geom.reference[0][1]
        half = len(geom.arcs) // 2

        assert half and len(geom.arcs) == 2 * half
        for below, above in zip(geom.arcs[:half], geom.arcs[half:]):
            (bx, by), br, bs, be = below
            (ax, ay), ar, a_s, ae = above
            assert bx == pytest.approx(ax)
            assert by - line_y == pytest.approx(line_y - ay)
            assert br == pytest.approx(ar)
            assert bs == pytest.approx(-ae)
            assert be == pytest.approx(-a_s)

    @pytest.mark.parametrize('weld,side,ok', EVERY_LEGAL_SIDE)
    def test_no_type_puts_anything_on_the_wrong_side(self, weld, side, ok):
        """The whole family, every side it may legally take, one
        assertion. A fillet on the wrong side of a bracket is a part
        welded backwards.

        The one combination missing from the list is a surfacing weld
        anywhere but the arrow side, which A2.4 does not allow and this
        module refuses — built into ``EVERY_LEGAL_SIDE`` rather than
        skipped at run time, so the count here is the number of cases
        that exist rather than the number that ran. Its reflection is
        still checked, one layer down, by
        ``test_a_surfacing_welds_reflection_is_still_the_shared_one``.
        """
        geom = _geom(weld=weld, side=side)
        line_y = geom.reference[0][1]

        assert _points(geom)
        for _x, y in _points(geom):
            assert (y - line_y) * ok >= -1e-9


class TestTheNonGrooveTypes:
    """A2.4's types that do not depict a groove's cross-section.

    They are here rather than folded into the groove classes above
    because the rule those classes exist for — *opens at the line and
    narrows away from it* — is **false** of these, and quietly widening
    a parametrize list to include them would have made it false in a
    test too. ``GROOVE_WELD_TYPES`` is the boundary and the first test
    below is what keeps it honest.

    What they share with the groove family and must keep sharing: the
    side check (``test_no_type_puts_anything_on_the_wrong_side`` is
    parametrized over the whole of ``WeldType``, so these are already
    in it), the mirror-by-reflection construction, and the line being
    part of the symbol rather than a rail it sits near.
    """

    def test_the_groove_set_is_the_eight_and_only_the_eight(self):
        # If a later type is added to WeldType and not classified, this
        # says so — rather than the open-at-the-line rule silently
        # covering less of the family than it appears to.
        assert set(WeldType) - GROOVE_WELD_TYPES == set(NON_GROOVE)
        assert len(GROOVE_WELD_TYPES) == 8

    # ── Plug or slot ─────────────────────────────────────────────────────

    def test_a_plug_slot_is_a_rectangle_open_at_the_line(self):
        geom = _geom(weld=WeldType.PLUG_SLOT)
        line_y = geom.reference[0][1]
        points = _points(geom)
        at_line = sorted(x for x, y in points if y == pytest.approx(line_y))
        away = sorted(x for x, y in points if y != pytest.approx(line_y))

        assert len(at_line) == 2 and len(away) == 2
        assert at_line == pytest.approx(away), (
            'a plug symbol is the same width at the root as at the line — '
            'it is not a groove, and drawing it tapered would make it one')

    def test_a_plug_slot_is_one_unbroken_run(self):
        # Three sides of a rectangle, drawn as one stroke: the fourth
        # side is the reference line itself.
        shape, = _geom(weld=WeldType.PLUG_SLOT).shapes
        assert None not in shape
        assert len(shape) == 4

    # ── Spot and seam ────────────────────────────────────────────────────

    def test_a_spot_is_one_closed_circle(self):
        geom = _geom(weld=WeldType.SPOT)

        assert len(geom.circles) == 1
        assert geom.arcs == (), (
            'a circle is not an arc with equal start and end angles — '
            'swept that way it has zero span and draws nothing')

    def test_the_spot_circle_is_tangent_to_the_reference_line(self):
        geom = _geom(weld=WeldType.SPOT)
        line_y = geom.reference[0][1]
        ((_cx, cy), radius), = geom.circles

        assert abs(cy - line_y) == pytest.approx(radius), (
            'the circle touches the line rather than floating off it or '
            'straddling it')

    def test_a_seam_is_the_spot_circle_with_a_band_through_it(self):
        spot = _geom(weld=WeldType.SPOT)
        seam = _geom(weld=WeldType.SEAM)

        assert seam.circles == spot.circles, (
            'a seam is a run of spots and the symbol says so; sharing the '
            'circle is what stops the two coming out different sizes')
        assert len(seam.shapes[0]) == 5 and None in seam.shapes[0], (
            'the band is two separate horizontal strokes')

    def test_the_seam_band_reaches_past_its_circle_on_both_sides(self):
        geom = _geom(weld=WeldType.SEAM)
        ((cx, _cy), radius), = geom.circles
        band = [p for p in geom.shapes[0] if p is not None]

        assert min(x for x, _y in band) < cx - radius
        assert max(x for x, _y in band) > cx + radius

    def test_the_size_text_clears_a_symbol_wider_on_the_left(self):
        """The mirror of ``test_the_pitch_clears_a_symbol_wider_than_the
        _others``, and the reason the left edge stopped being a constant.
        A seam's band overhangs its circle both ways, so a size digit
        placed a fixed distance left of ``symbol_x`` would sit inside
        the symbol."""
        for weld in (WeldType.VEE, WeldType.SEAM):
            geom = _geom(weld=weld, size='6')
            size, = [t for t in geom.texts if t[2] == '6']
            left_edge = min(x for x, _y in _points(geom))

            assert size[0] < left_edge, (
                f'the size text starts inside the {weld.value} symbol')

    # ── Back and surfacing ───────────────────────────────────────────────

    def test_a_back_weld_is_a_half_round_sitting_on_the_line(self):
        geom = _geom(weld=WeldType.BACK)
        line_y = geom.reference[0][1]
        ((_cx, cy), _r, start, end), = geom.arcs

        assert cy == pytest.approx(line_y), (
            'the half-round is centred on the line: its flat side *is* '
            'the reference line, which is why there is no polyline')
        assert abs(end - start) == pytest.approx(180.0)

    def test_a_back_weld_draws_no_polyline_of_its_own(self):
        shape, = _geom(weld=WeldType.BACK).shapes
        assert shape == ()

    def test_a_surfacing_weld_is_two_of_the_back_welds_half_round(self):
        back = _geom(weld=WeldType.BACK)
        surfacing = _geom(weld=WeldType.SURFACING)
        (_bc, back_r, back_s, back_e), = back.arcs

        assert len(surfacing.arcs) == 2
        for (_c, r, start, end) in surfacing.arcs:
            assert r == pytest.approx(back_r), (
                'the two symbols must not disagree about how tall a '
                'half-round is')
            assert (start, end) == pytest.approx((back_s, back_e))

    def test_the_surfacing_half_rounds_sit_side_by_side_not_on_top(self):
        (c0, r, _s, _e), (c1, _r, _s1, _e1) = _geom(
            weld=WeldType.SURFACING).arcs

        assert c0[1] == pytest.approx(c1[1]), 'both on the line'
        assert c1[0] - c0[0] == pytest.approx(2.0 * r), (
            'touching at a point, neither overlapping nor gapped')

    # ── The machinery they arrived with ──────────────────────────────────

    def test_a_circles_quarter_points_are_in_the_outline(self):
        """The side check reads ``outline_points``. A circle whose only
        recorded point was its centre, or its rightmost point, would be
        invisible to it — which is how the arcs nearly slipped past the
        same check when they arrived."""
        geom = _geom(weld=WeldType.SPOT)
        ((cx, cy), r), = geom.circles
        points = _points(geom)

        for expected in ((cx + r, cy), (cx - r, cy),
                         (cx, cy + r), (cx, cy - r)):
            assert any(p == pytest.approx(expected) for p in points)

    def test_the_bbox_covers_a_circle(self):
        geom = _geom(weld=WeldType.SPOT)
        _x0, y0, _x1, y1 = geom.bbox
        ((_cx, cy), r), = geom.circles

        assert y0 - 1e-9 <= cy - r and cy + r <= y1 + 1e-9

    @pytest.mark.parametrize('weld', [WeldType.SPOT, WeldType.SEAM])
    def test_the_circles_mirror_when_both_sides_are_asked_for(self, weld):
        geom = _geom(weld=weld, side=WeldSide.BOTH)
        line_y = geom.reference[0][1]
        (below_c, below_r), (above_c, above_r) = geom.circles

        assert below_c[0] == pytest.approx(above_c[0])
        assert below_c[1] - line_y == pytest.approx(line_y - above_c[1])
        assert below_r == pytest.approx(above_r)

    # ── The one placement rule this module enforces ──────────────────────

    @pytest.mark.parametrize('side', [WeldSide.OTHER, WeldSide.BOTH])
    def test_a_surfacing_weld_is_refused_anywhere_but_the_arrow_side(
            self, side):
        """A2.4. Surfacing lays a bead onto a surface rather than
        joining two members, so there is no other side of it for a
        symbol to describe.

        This is the only placement rule the module checks, and the
        module docstring says which ones it does not and why — they are
        relations between symbols, or placements this layout cannot
        express. Refusing rather than drawing is the codebase's habit
        where the alternative is a convincing wrong picture."""
        with pytest.raises(ValueError, match='arrow side'):
            _geom(weld=WeldType.SURFACING, side=side)

    def test_a_surfacing_welds_reflection_is_still_the_shared_one(self):
        """The family-wide side check cannot reach a surfacing weld on
        the other side, so the reflection it would have exercised is
        checked here directly — against the same function every symbol
        goes through, one layer under the refusal."""
        from kenforma.drawing.annotation.weld import _weld_shape

        above = _weld_shape(WeldType.SURFACING, 10.0, 5.0, 1)
        below = _weld_shape(WeldType.SURFACING, 10.0, 5.0, -1)

        for (ac, ar, a_s, ae), (bc, br, bs, be) in zip(above[1], below[1]):
            assert ac[0] == pytest.approx(bc[0])
            assert ac[1] - 5.0 == pytest.approx(5.0 - bc[1])
            assert ar == pytest.approx(br)
            assert (a_s, ae) == pytest.approx((-be, -bs))

    @pytest.mark.parametrize('weld', NON_GROOVE)
    def test_every_one_of_them_draws_something(self, weld):
        # Cheap, and it is the check that would have caught a symbol
        # wired into the enum and never into ``_weld_shape_above``.
        assert _points(_geom(weld=weld))


def test_a_spot_reaches_the_output_as_a_real_circle(tmp_path):
    """Not as a many-sided polygon, and not as an arc that draws
    nothing. The same argument ``test_a_curved_groove_reaches_the_output
    _as_a_real_arc`` makes: a shop reads the DXF back."""
    from kenforma.drawing.backend import get_backend

    drawing = Drawing(sheet=Sheet.B())
    drawing.annotate(WeldSymbol(weld=WeldType.SPOT, side=WeldSide.ARROW,
                                pos=(100.0, 140.0)))

    svg = get_backend('svg').render(
        drawing, tmp_path / 'w.svg', strict=True).read_text(encoding='utf-8')
    assert '<circle ' in svg

    tex = get_backend('latex').render(
        drawing, tmp_path / 'w.tex', strict=True).read_text(encoding='utf-8')
    assert 'circle' in tex

    ezdxf = pytest.importorskip('ezdxf')
    out = get_backend('dxf').render(drawing, tmp_path / 'w.dxf', strict=True)
    doc = ezdxf.readfile(str(out))
    circles = [e for e in doc.modelspace() if e.dxftype() == 'CIRCLE']
    assert circles, "the spot weld's circle came out of the DXF as something else"


def _polar(centre, radius, degrees):
    import math

    return (centre[0] + radius * math.cos(math.radians(degrees)),
            centre[1] + radius * math.sin(math.radians(degrees)))


# ── Everything hung off the reference line ───────────────────────────────────

class TestTheFurniture:

    def test_the_reference_line_is_horizontal_and_starts_at_the_kink(self):
        geom = _geom(pos=(40.0, 60.0))
        (x0, y0), (x1, y1) = geom.reference

        assert (x0, y0) == (40.0, 60.0) == geom.kink
        assert y1 == pytest.approx(y0)
        assert x1 - x0 == pytest.approx(WELD_REFERENCE_LENGTH_MM)

    def test_the_size_goes_left_of_the_symbol_and_the_pitch_right(self):
        geom = _geom(size='6', length_pitch='50-100')
        sizes = [t for t in geom.texts if t[2] == '6']
        pitches = [t for t in geom.texts if t[2] == '50-100']

        assert sizes and pitches
        assert sizes[0][0] < pitches[0][0]

    def test_the_size_sits_on_the_same_side_as_the_symbol(self):
        """Or a reader pairs a number with the wrong one of two welds."""
        line_y = _geom().reference[0][1]

        below = _geom(side=WeldSide.ARROW, size='6')
        assert below.texts[0][1] < line_y

        above = _geom(side=WeldSide.OTHER, size='6')
        assert above.texts[0][1] > line_y

    def test_the_pitch_clears_a_symbol_wider_than_the_others(self):
        """``50-100`` sits to the right of the *symbol*, not a fixed
        distance right of where a symbol used to end. The two were the
        same number while every symbol was ``WELD_SYMBOL_SIZE_MM`` wide;
        a flare-V is twice that, and a constant would have run the text
        through the middle of it."""
        for weld in (WeldType.VEE, WeldType.FLARE_V):
            geom = _geom(weld=weld, length_pitch='50-100')
            pitch, = [t for t in geom.texts if t[2] == '50-100']
            right_edge = max(x for x, _y in _points(geom))

            assert pitch[0] > right_edge, (
                f'the pitch text starts inside the {weld.value} symbol')

    def test_a_flare_v_really_is_the_wide_one(self):
        """Guarding the test above: if every symbol were one width again
        it would pass while checking nothing."""
        width = lambda w: (max(x for x, _y in _points(_geom(weld=w)))    # noqa: E731
                           - min(x for x, _y in _points(_geom(weld=w))))

        assert width(WeldType.FLARE_V) > width(WeldType.VEE)

    def test_a_process_brings_out_the_forked_tail(self):
        geom = _geom(process='GMAW')

        assert len(geom.tail) == 2, 'a tail is two forks'
        far = geom.reference[1]
        for fork in geom.tail:
            assert fork[0] == far, 'both start at the far end'
        assert any(t[2] == 'GMAW' for t in geom.texts)

    def test_no_process_means_no_tail(self):
        assert _geom().tail == ()

    def test_weld_all_around_puts_a_circle_at_the_kink(self):
        geom = _geom(all_around=True)

        assert geom.all_around is not None
        centre, radius = geom.all_around
        assert centre == geom.kink
        assert radius > 0

    def test_a_field_weld_flies_a_flag_from_the_kink(self):
        geom = _geom(field_weld=True)

        assert geom.flag is not None
        staff_bottom, staff_top, tip = geom.flag
        assert staff_bottom == geom.kink
        assert staff_top[1] > staff_bottom[1], 'the staff rises'
        assert tip[0] > staff_top[0], 'and the flag flies to the right'

    def test_neither_is_drawn_unless_asked_for(self):
        geom = _geom()

        assert geom.all_around is None
        assert geom.flag is None


# ── Anchoring ────────────────────────────────────────────────────────────────

class TestAnchoring:

    def test_a_bare_pos_draws_no_arrow(self):
        assert _geom().arrow is None

    def test_no_applies_to_and_no_pos_is_refused(self):
        from kenforma.drawing.backend._backend_base import AnchorUnresolved

        with pytest.raises(AnchorUnresolved, match='A2.4'):
            compute_weld_geometry(
                WeldSymbol(weld=WeldType.FILLET, side=WeldSide.ARROW),
                Drawing(sheet=Sheet.B()))

    def test_an_anchored_symbol_draws_an_arrow_from_kink_to_joint(self):
        from kenforma.drawing import HiddenLineData, OrthographicView

        class _Part:
            name = 'p'

        class _Face:
            identifier = 'Plate.side_0'

        view = OrthographicView(part=_Part(), projection='front',
                                pos=(100.0, 100.0))
        data = HiddenLineData()
        face = _Face()
        polylines = [[(0, 0), (10, 0), (10, 4), (0, 4), (0, 0)]]
        data.face_to_polylines[face] = list(polylines)
        data.visible_sharp.extend(polylines)
        data.recompute_bbox()
        view._hidden_line_data = data

        drawing = Drawing(sheet=Sheet.B())
        drawing.views.append(view)
        geom = compute_weld_geometry(
            WeldSymbol(weld=WeldType.FILLET, side=WeldSide.ARROW,
                       applies_to=view.face(face)), drawing)

        assert geom.arrow is not None
        tail, tip = geom.arrow
        assert tail == geom.kink
        assert tip != tail, 'the arrow points somewhere'


# ── One geometry, four backends ──────────────────────────────────────────────

def test_every_backend_is_handed_the_same_geometry(monkeypatch):
    import kenforma.drawing.annotation.weld as module

    weld = WeldSymbol(weld=WeldType.FILLET, side=WeldSide.BOTH, size='6',
                      process='GMAW', field_weld=True, all_around=True,
                      pos=(50.0, 50.0))
    seen = {}
    for name in ('svg', 'pdf', 'latex', 'dxf'):
        monkeypatch.setattr(module, f'_emit_weld_{name}',
                            lambda b, g, _n=name: seen.__setitem__(_n, g))

    for method in ('render', 'render_pdf', 'render_latex', 'render_dxf'):
        getattr(weld, method)(object(), None)

    assert set(seen) == {'svg', 'pdf', 'latex', 'dxf'}
    assert seen['svg'] == seen['pdf'] == seen['latex'] == seen['dxf']


def test_a_curved_groove_reaches_the_output_as_a_real_arc(tmp_path):
    """Not as a sampled polyline. The geometry object carries arcs, and
    a backend that quietly flattened them would still render a symbol
    that looks about right at sheet scale and is wrong in a DXF a shop
    reads back — the same argument the D6 release gate makes about a
    circle."""
    from kenforma.drawing.backend import get_backend

    drawing = Drawing(sheet=Sheet.B())
    drawing.annotate(WeldSymbol(weld=WeldType.U_GROOVE, side=WeldSide.ARROW,
                                pos=(100.0, 140.0)))

    svg = get_backend('svg').render(
        drawing, tmp_path / 'w.svg', strict=True).read_text(encoding='utf-8')
    assert '<path d="M ' in svg and ' A ' in svg

    tex = get_backend('latex').render(
        drawing, tmp_path / 'w.tex', strict=True).read_text(encoding='utf-8')
    assert 'arc[start angle=' in tex

    ezdxf = pytest.importorskip('ezdxf')
    out = get_backend('dxf').render(drawing, tmp_path / 'w.dxf', strict=True)
    doc = ezdxf.readfile(str(out))
    arcs = [e for e in doc.modelspace() if e.dxftype() == 'ARC']
    assert arcs, 'the U-groove\'s round came out of the DXF as something else'


@pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                         ('latex', 'tex'), ('dxf', 'dxf')])
def test_a_sheet_carrying_one_renders_through_every_backend(backend, ext,
                                                            tmp_path):
    """No shipped drawing is a weldment, so the four-backend coverage
    lives here rather than being bought by putting a false instruction
    on one of them. See the module docstring."""
    pytest.importorskip('reportlab')
    if backend == 'dxf':
        pytest.importorskip('ezdxf')

    drawing = Drawing(sheet=Sheet.B())
    # A grid rather than a row: the family outgrew a B sheet's 432 mm
    # when the curved four arrived, and a symbol laid out past the sheet
    # edge still renders, so nothing here would have said so.
    for i, weld in enumerate(WeldType):
        # BOTH wherever it is legal, because two mirrored symbols is
        # the case a backend is most likely to render half of. A
        # surfacing weld is arrow-side only (A2.4) and refuses it.
        side = (WeldSide.ARROW if weld is WeldType.SURFACING
                else WeldSide.BOTH)
        drawing.annotate(WeldSymbol(
            weld=weld, side=side, size='6', length_pitch='50-100',
            process='GMAW', field_weld=True, all_around=True,
            pos=(30.0 + 100.0 * (i % 4), 200.0 - 60.0 * (i // 4))))

    from kenforma.drawing.backend import get_backend

    renderer = get_backend(backend)
    out = renderer.render(drawing, tmp_path / f'w.{ext}', strict=True)

    assert renderer.skipped == []
    assert out.stat().st_size > 0
    for annotation in drawing.annotations:
        x0, y0, x1, y1 = compute_weld_geometry(annotation, drawing).bbox
        assert 0 <= x0 and x1 <= drawing.sheet.width_mm, weld_off_sheet(x0, x1)
        assert 0 <= y0 and y1 <= drawing.sheet.height_mm


def weld_off_sheet(x0, x1):
    return f'a symbol spanning {x0:.1f}–{x1:.1f} mm is off the sheet'


# ── The shipped sheet ────────────────────────────────────────────────────────

@pytest.mark.occ
class TestTheShippedWeldmentSheet:
    """``drawings/gusset_weldment.kendraw`` — that a weld symbol reaches
    a real sheet, and that the sheet can be formally released.

    The rendering half is the drawings sweep's job and is not repeated
    here. What is here is the **release gate**, which the sweep does not
    touch: a sheet that renders is not a sheet that can be issued.

    Nothing asserted that any GD&T drawing *releases* before this.
    ``test_drawing_bracket_gdt.py`` pins the two refusals — SVG and PDF —
    and stops there, so "LaTeX is the one backend that can" was a claim
    the tests made only by omission.
    """

    @staticmethod
    def _sheet():
        # The ``occ`` marker says which tier this belongs to; it does
        # not make the test skip when pythonocc is absent, and
        # ``pytest.ini`` is explicit that a marker and a guard are two
        # different things — "every marked test keeps the importorskip
        # / skipif guard it already had, so a plain `pytest tests`
        # still skips rather than errors". This class had the marker
        # and no guard, so a plain run in a sandbox without OCC failed
        # all five of its tests on ``HLRUnavailableError`` from the
        # sheet's own HLR projection rather than skipping them. Every
        # test in the class comes through here, so one guard is the
        # whole fix.
        pytest.importorskip('OCC.Core',
                            reason='pythonocc-core required to render')

        import tempfile
        from pathlib import Path

        from kenforma.drawing._runner import draw_kendraw_file

        root = Path(__file__).parent.parent
        out = Path(tempfile.mkdtemp()) / 'preview.svg'
        result = draw_kendraw_file(root / 'drawings' / 'gusset_weldment.kendraw',
                                   out=out, backend='svg')
        assert result.success, result.errors
        return result.drawing

    def test_it_carries_the_weld_symbols_it_says_it_does(self):
        """Two symbols for three joints — the gusset's pair is one
        both-sides callout, not two symbols."""
        welds = [a for a in self._sheet().annotations
                 if isinstance(a, WeldSymbol)]

        assert len(welds) == 2
        assert {w.weld for w in welds} == {WeldType.VEE, WeldType.FILLET}
        fillet, = [w for w in welds if w.weld is WeldType.FILLET]
        assert fillet.side is WeldSide.BOTH, (
            'a fillet welded both sides of the gusset is one symbol above '
            'and below the reference line, not two callouts')

    def test_it_releases_through_latex(self, tmp_path):
        """The gate's positive case, which nothing had. A sheet carrying
        GD&T can be issued, and this is the backend it can be issued
        through."""
        out = self._sheet().release(tmp_path / 'weldment.tex',
                                    backend='latex')

        assert out.exists() and out.stat().st_size > 0

    @pytest.mark.parametrize('backend,ext', [('svg', 'svg'), ('pdf', 'pdf'),
                                             ('dxf', 'dxf')])
    def test_and_is_refused_everywhere_else(self, backend, ext, tmp_path):
        """It declares datums, so it carries GD&T, so the same rule that
        governs `bracket_gdt` governs it — asserted here rather than
        assumed to carry over."""
        from kenforma.drawing.document import ReleaseRefused

        with pytest.raises(ReleaseRefused):
            self._sheet().release(tmp_path / f'w.{ext}', backend=backend)
