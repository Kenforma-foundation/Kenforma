"""
tests/test_through_cut_names_no_floor.py
========================================
A cut that goes clean through has no floor, so it names none.

**The flag**, raised by me at the end of #402 and measured in #415:
`propagate_cut_extrude` emitted `<cut>.bottom` for every cut, through or
blind. `docs/through-cut-floor-2026-09-09.md` is the measurement, and it
recorded that **the obvious fix is a net regression** — so the shape of
this file is mostly about why this spelling is not that one.

**The obvious test.** A cut is through when its span covers the union of
the prior extrudes' spans *on the same sketch plane*. Measured over the
shipped examples it would drop **86** names, and five of them are floors
that are on the B-rep and bind: `starfighter_wing`'s `HingeBore` spans
−52.07…52.07, the only XY-plane body is `Boss` at −45.72…45.72, so the
same-plane union says through — but the bore terminates inside `Panel`
and `Strake`, which are **XZ**-plane bodies that filter discards.
Material is material whichever sketch plane drew it.

**What this ships instead** is the footprint test the #415 write-up
asked for: every additive body whose box meets the cut's box *across*
the cut counts, whatever plane drew it, and the cut is through only if
it covers their union. Measured the same way: **55** names dropped,
**none** of them binding. `TestTheFootprintIsWhatMakesItSafe` pins the
difference on the part that separates the two.

**Boxes over-approximate, and that is the safe direction.** A body whose
box meets the cut when the body itself does not can only make the answer
"not through", which keeps a name that may not be needed. Nothing here
can drop a name for a floor that exists, and `_cut_reaches_through`
answers `None` — keep the name — for every case it cannot prove.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry._propagation import (
    _cut_reaches_through,
    _outline_bounds,
    _outline_points,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, inch

EXAMPLES = Path(__file__).resolve().parent.parent / 'examples'

THICKNESS = 0.5 * inch


def plate(*, depth) -> Part:
    """A 0.5-inch plate with one circular cut of the given depth."""
    part = Part(name='floor_probe', material=Material.steel(),
                units=UnitSystem(length=inch, angle=degree),
                registry=ColorRegistry())
    zero = 0 * inch

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline([(zero, zero), (4 * inch, zero),
                     (4 * inch, 3 * inch), (zero, 3 * inch)])
        return sk

    part.extrude(outline, depth=THICKNESS, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=THICKNESS)

    @part.sketch(top, name='hole_sk')
    def hole_sk(sk):
        sk.circle(sk.point(2 * inch, 1.5 * inch), 0.25 * inch, name='h')
        return sk

    part.cut_extrude(hole_sk, depth=depth, name='Hole')
    return part


def names(part: Part) -> list[str]:
    return sorted(f.identifier for f in part._face_registry.all_faces())


def bottoms(part: Part) -> list[str]:
    return [n for n in names(part) if n.endswith('.bottom')]


# ── The two cases the flag was about ─────────────────────────────────────────


class TestABlindCutKeepsItsFloorAndAThroughCutHasNone:

    def test_a_blind_hole_names_its_floor(self):
        assert 'Hole.bottom' in bottoms(plate(depth=0.25 * inch))

    def test_a_hole_cut_exactly_through_does_not(self):
        assert 'Hole.bottom' not in bottoms(plate(depth=THICKNESS))

    def test_nor_does_one_authored_to_over_pierce(self):
        """The `tapped_flange` case: a cut deeper than the material it
        goes through. Depth equality — the binder's old approximation —
        never fires here, which is why four M6 holes predicted a floor
        12.7 mm below the part, in mid-air."""
        assert 'Hole.bottom' not in bottoms(plate(depth=2 * THICKNESS))

    def test_the_wall_is_named_either_way(self):
        """Only the floor is in question. A through cut still has a
        wall, and dropping that too would be a different defect."""
        assert all('Hole.wall' in names(plate(depth=d))
                   for d in (0.25 * inch, THICKNESS, 2 * THICKNESS))

    def test_the_host_keeps_its_own_bottom(self):
        """`Plate.bottom` is the extrude's, not the cut's, and this
        change must not reach it."""
        assert 'Plate.bottom' in bottoms(plate(depth=THICKNESS))

    def test_asking_for_the_missing_floor_raises(self):
        """The user-visible half. Before this, `named_face` returned a
        face for a floor that is not on the solid."""
        with pytest.raises(KeyError):
            plate(depth=THICKNESS).named_face('Hole.bottom')


# ── The shipped part the lead named ──────────────────────────────────────────


class TestTheBracketHoles:
    """`bracket.kenforma` is the case to pin because its outline is four
    constrained `sk.line` calls rather than one `sk.polyline`, so the
    bounds have to be read through `_outline_points`. Reading only the
    polyline spelling left the bracket undecidable and dropped nothing
    on it — which is how this was caught."""

    def _bracket(self):
        return KenformaRunner().run(str(EXAMPLES / 'bracket.kenforma')).part

    def test_the_through_holes_name_no_floor(self):
        assert bottoms(self._bracket()) == ['Boss1.bottom']

    def test_the_pattern_instances_lose_it_too(self):
        """The instances clone the seed's names, so the seed losing
        `.bottom` is what takes it off all four — no separate rule, and
        no way for the two to disagree."""
        assert [n for n in names(self._bracket())
                if n.startswith('HolePattern.') and n.endswith('.bottom')] == []

    def test_the_walls_still_come_through_the_pattern(self):
        """So the test above is not passing because the pattern stopped
        naming anything."""
        walls = [n for n in names(self._bracket())
                 if n.startswith('HolePattern.') and n.endswith('.wall')]
        assert len(walls) == 3


# ── Why the footprint, and not the sketch plane ──────────────────────────────


class TestTheFootprintIsWhatMakesItSafe:

    def test_the_starfighter_bore_keeps_its_floor(self):
        """The five names #415's spelling destroyed.

        `HingeBore` is deeper than every XY-plane body, so a same-plane
        span union calls it through. It terminates inside `Panel` and
        `Strake`, which are XZ-plane bodies — and their boxes meet the
        bore's, so the footprint test sees them and answers `False`.
        """
        part = KenformaRunner().run(
            str(EXAMPLES / 'starfighter_wing.kenforma')).part
        assert 'HingeBore.bottom' in bottoms(part)
        assert _cut_reaches_through(
            part._feature_index['HingeBore'], part) is False

    def test_a_cut_that_meets_nothing_is_not_decided(self):
        """Placed off the plate: it removes no material, so "does it
        pass through" has no answer, and `None` keeps the name rather
        than inventing one."""
        part = Part(name='off', material=Material.steel(),
                    units=UnitSystem(length=inch, angle=degree),
                    registry=ColorRegistry())
        zero = 0 * inch

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(zero, zero), (4 * inch, zero),
                         (4 * inch, 3 * inch), (zero, 3 * inch)])
            return sk

        part.extrude(outline, depth=THICKNESS, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=THICKNESS)

        @part.sketch(top, name='hole_sk')
        def hole_sk(sk):
            sk.circle(sk.point(40 * inch, 1.5 * inch), 0.25 * inch, name='h')
            return sk

        part.cut_extrude(hole_sk, depth=THICKNESS, name='Hole')
        assert _cut_reaches_through(part._feature_index['Hole'], part) is None
        assert 'Hole.bottom' in bottoms(part)

    def test_a_non_circular_cut_is_not_decided(self):
        """Only a disc's footprint is certain enough to test. A slot
        keeps its floor rather than being guessed at."""
        part = Part(name='slot', material=Material.steel(),
                    units=UnitSystem(length=inch, angle=degree),
                    registry=ColorRegistry())
        zero = 0 * inch

        @part.sketch(part.XY_plane, name='outline')
        def outline(sk):
            sk.polyline([(zero, zero), (4 * inch, zero),
                         (4 * inch, 3 * inch), (zero, 3 * inch)])
            return sk

        part.extrude(outline, depth=THICKNESS, name='Plate')
        top = part.offset_plane(part.XY_plane, offset=THICKNESS)

        @part.sketch(top, name='slot_sk')
        def slot_sk(sk):
            sk.polyline([(1 * inch, 1 * inch), (3 * inch, 1 * inch),
                         (3 * inch, 2 * inch), (1 * inch, 2 * inch)])
            return sk

        part.cut_extrude(slot_sk, depth=THICKNESS, name='Slot')
        assert _cut_reaches_through(part._feature_index['Slot'], part) is None
        assert 'Slot.bottom' in bottoms(part)


# ── #3316: an sk.arc on the host outline must not poison through-cuts ────────


def d_plate():
    """A 0.5-inch D-plate: three lines and a true ``sk.arc`` crown.

    The semicircle bulges to u = −1.5 in. A chord-only reader would
    sit the left side on u = 0. The through-cut and the blind cut
    share this body.
    """
    part = Part(name='arc_outline', material=Material.steel(),
                units=UnitSystem(length=inch, angle=degree),
                registry=ColorRegistry())
    zero = 0 * inch
    width = 4 * inch
    height = 3 * inch
    radius = 1.5 * inch

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        a = sk.point(zero, zero)
        b = sk.point(width, zero)
        c = sk.point(width, height)
        d = sk.point(zero, height)
        sk.line(a, b)
        sk.line(b, c)
        sk.line(c, d)
        sk.arc(sk.point(zero, radius), radius,
               90 * degree, 180 * degree, name='crown')
        return sk

    part.extrude(outline, depth=THICKNESS, name='Plate')
    top = part.offset_plane(part.XY_plane, offset=THICKNESS)

    @part.sketch(top, name='through_sk')
    def through_sk(sk):
        sk.circle(sk.point(2 * inch, 1.5 * inch), 0.25 * inch, name='h')
        return sk

    part.cut_extrude(through_sk, depth=THICKNESS, name='Through')

    @part.sketch(top, name='blind_sk')
    def blind_sk(sk):
        sk.circle(sk.point(3 * inch, 1.5 * inch), 0.25 * inch, name='b')
        return sk

    part.cut_extrude(blind_sk, depth=0.25 * inch, name='Blind')
    return part


class TestAnArcOutlineDoesNotMintAThroughCutFloor:
    """#3316. ``_outline_points`` used to return ``None`` the moment
    ``sk._arcs`` was non-empty, so ``_cut_reaches_through`` refused
    every cut in the body and the predictor minted a phantom
    ``.bottom``. The through-cut here has no floor; the blind cut
    in the same body still does.
    """

    def test_the_through_cut_names_no_floor(self):
        assert 'Through.bottom' not in bottoms(d_plate())

    def test_the_blind_cut_in_the_same_body_keeps_its_floor(self):
        assert 'Blind.bottom' in bottoms(d_plate())

    def test_the_through_cut_is_decided_true(self):
        part = d_plate()
        assert _cut_reaches_through(
            part._feature_index['Through'], part) is True

    def test_the_blind_cut_is_decided_false(self):
        part = d_plate()
        assert _cut_reaches_through(
            part._feature_index['Blind'], part) is False

    def test_outline_points_refuse_an_arc_outline(self):
        """A1 / KR-A: the sampled ring is gone. Arc extent is a
        box question; a vertex ring would mint false side / rim /
        INTERIOR names. QA2's T5 becomes ``is None``."""
        part = d_plate()
        assert _outline_points(part._feature_index['Plate'], part) is None

    def test_outline_bounds_use_the_arc_extent(self):
        part = d_plate()
        bounds = _outline_bounds(part._feature_index['Plate'], part)
        assert bounds is not None
        inch_si = float((1 * inch).to('m').magnitude)
        u_lo, u_hi, v_lo, v_hi = bounds
        assert u_lo == pytest.approx(-1.5 * inch_si, abs=1e-9)
        assert u_hi == pytest.approx(4.0 * inch_si, abs=1e-9)
        assert v_lo == pytest.approx(0.0, abs=1e-9)
        assert v_hi == pytest.approx(3.0 * inch_si, abs=1e-9)

    def test_a_polyline_outline_without_arcs_is_unchanged(self):
        """Acceptance: no-arc outlines stay byte-identical."""
        part = plate(depth=THICKNESS)
        host = part._feature_index['Plate']
        points = _outline_points(host, part)
        assert points == [
            (0.0, 0.0),
            (float((4 * inch).to('m').magnitude), 0.0),
            (float((4 * inch).to('m').magnitude),
             float((3 * inch).to('m').magnitude)),
            (0.0, float((3 * inch).to('m').magnitude)),
        ]
