"""Tests for the build-order checker (Tier 2.3)."""

from __future__ import annotations

import math

import pytest

from kenforma.units import UnitSystem, inch, degree
from kenforma.part  import Part, Material
from kenforma.color import ColorRegistry
from kenforma.build_order import (
    check_build_order, _is_additive, _is_subtractive, _bboxes_overlap,
)


def _make_part(name='test'):
    units = UnitSystem('inch', 'degree')
    reg   = ColorRegistry()
    return Part(
        name=name, units=units, material=Material.aluminum(),
        registry=reg, color_hue=200.0,
    )


# ── Feature classification tests ──────────────────────────────────────────────

class TestFeatureClassification:
    """Verify is_additive / is_subtractive correctly classify each kind."""

    def test_extrude_is_additive(self):
        part = _make_part()
        @part.sketch(part.XY_plane)
        def sk(sk_):
            sk_.polyline([(0, 0), (1, 0), (1, 1), (0, 1)] * inch)
            return sk_
        feat = part.extrude(sk, depth=1.0 * inch, name='ext')
        assert _is_additive(feat) is True
        assert _is_subtractive(feat) is False

    def test_cut_extrude_is_subtractive(self):
        part = _make_part()
        @part.sketch(part.XY_plane)
        def base(sk):
            sk.polyline([(0, 0), (1, 0), (1, 1), (0, 1)] * inch)
            return sk
        part.extrude(base, depth=1.0 * inch, name='base')

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(0.5 * inch, 0.5 * inch), 0.1 * inch)
            return sk
        cut = part.cut_extrude(hole, depth=1.0 * inch, name='cut')
        assert _is_subtractive(cut) is True
        assert _is_additive(cut) is False

    def test_revolve_is_additive_when_not_hollow(self):
        part = _make_part()
        @part.sketch(part.XZ_plane)
        def profile(sk):
            sk.polyline([(0, 0), (1, 0), (1, 1), (0, 1)] * inch)
            return sk
        feat = part.revolve(profile, axis=part.axis.Z,
                             angle=360 * degree, name='rev')
        assert _is_additive(feat) is True
        assert _is_subtractive(feat) is False

    def test_cut_revolve_is_subtractive(self):
        part = _make_part()
        @part.sketch(part.XZ_plane)
        def base(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch)
            return sk
        part.revolve(base, axis=part.axis.Z, angle=360 * degree, name='base')

        @part.sketch(part.XZ_plane)
        def inner(sk):
            sk.polyline([(0, 0.5), (1, 0.5), (1, 1.5), (0, 1.5)] * inch)
            return sk
        cut = part.cut_revolve(inner, axis=part.axis.Z,
                                angle=360 * degree, name='cut')
        assert _is_subtractive(cut) is True
        assert _is_additive(cut) is False


# ── AABB overlap helper ───────────────────────────────────────────────────────

class TestBboxOverlap:
    def test_overlapping_boxes_detected(self):
        b1 = ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
        b2 = ((0.5, 0.5, 0.5), (1.5, 1.5, 1.5))
        assert _bboxes_overlap(b1, b2) is True

    def test_disjoint_boxes_not_detected(self):
        b1 = ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
        b2 = ((2.0, 0.0, 0.0), (3.0, 1.0, 1.0))
        assert _bboxes_overlap(b1, b2) is False

    def test_face_touching_not_treated_as_overlap(self):
        # Two boxes sharing a face exactly — should NOT trigger.
        b1 = ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
        b2 = ((1.0, 0.0, 0.0), (2.0, 1.0, 1.0))
        assert _bboxes_overlap(b1, b2) is False

    def test_eps_tolerance(self):
        # Boxes overlap by less than eps → not flagged.
        b1 = ((0.0, 0.0, 0.0), (1.0, 1.0, 1.0))
        b2 = ((1.0 - 1e-9, 0.0, 0.0), (2.0, 1.0, 1.0))
        assert _bboxes_overlap(b1, b2) is False


# ── Integration: end-to-end build-order detection ─────────────────────────────

class TestBuildOrderCheck:
    """Verify check_build_order catches the cut-then-fill bug and ignores
    benign orderings."""

    def test_cut_then_fill_warns(self):
        """The classic bug: hole cut, then boss added in the same spot."""
        part = _make_part('cut_then_fill')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch, name='outline')
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.5 * inch, name='hole')
            return sk
        part.cut_extrude(hole, depth=0.6 * inch, direction='+Z', name='Hole')

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.25 * inch, name='boss')
            return sk
        part.extrude(boss, depth=0.5 * inch, name='Boss')

        warnings = check_build_order(part)
        assert len(warnings) == 1
        w = warnings[0]
        assert 'Hole' in w
        assert 'Boss' in w
        assert 'cut' in w.lower()
        assert 'additive' in w.lower()

    def test_disjoint_features_no_warning(self):
        """Cut on left, boss on right — bboxes don't overlap."""
        part = _make_part('disjoint')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (4, 0), (4, 2), (0, 2)] * inch, name='outline')
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.3 * inch, name='hole')
            return sk
        part.cut_extrude(hole, depth=0.6 * inch, direction='+Z', name='LeftHole')

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(3.0 * inch, 1.0 * inch), 0.3 * inch, name='boss')
            return sk
        part.extrude(boss, depth=0.2 * inch, name='RightBoss')

        warnings = check_build_order(part)
        assert warnings == []

    def test_additive_before_cut_no_warning(self):
        """Correct order: all adds, then the cut. Should not warn."""
        part = _make_part('correct_order')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch, name='outline')
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.25 * inch, name='boss')
            return sk
        part.extrude(boss, depth=0.3 * inch, name='Boss')   # additive before cut

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.1 * inch, name='hole')
            return sk
        part.cut_extrude(hole, depth=1.0 * inch, direction='+Z', name='Hole')

        warnings = check_build_order(part)
        assert warnings == []

    def test_two_cuts_no_warning_between_them(self):
        """Cuts following cuts is fine — no additive to back-fill."""
        part = _make_part('two_cuts')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch, name='outline')
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')

        @part.sketch(part.XY_plane)
        def hole_a(sk):
            sk.circle(sk.point(0.5 * inch, 1.0 * inch), 0.1 * inch, name='ha')
            return sk
        part.cut_extrude(hole_a, depth=1.0 * inch, direction='+Z', name='HoleA')

        @part.sketch(part.XY_plane)
        def hole_b(sk):
            sk.circle(sk.point(1.5 * inch, 1.0 * inch), 0.1 * inch, name='hb')
            return sk
        part.cut_extrude(hole_b, depth=1.0 * inch, direction='+Z', name='HoleB')

        warnings = check_build_order(part)
        assert warnings == []

    def test_shelf_meeting_a_round_wall_is_not_a_refill(self):
        """The castle dice tower's shelf, stripped to the geometry that
        the box test misread.

        A circular bore's bounding box is the square around the circle.
        A shelf that ends on the cylinder wall sits inside that square,
        so an overlap test against the square says the shelf back-fills
        the bore. The shelf meets the wall: it is the insert the bore
        was cut to hold, and moving it above the bore would erase it.
        """
        part = _make_part('round_shelf')

        @part.sketch(part.XY_plane)
        def stock(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 2.0 * inch)
            return sk
        part.extrude(stock, depth=3.0 * inch, name='Stock')

        top = part.offset_plane(part.XY_plane, offset=3.0 * inch)

        @part.sketch(top)
        def bore(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 1.0 * inch)
            return sk
        # From z = 3 down to z = 1. The shelf lives in that span.
        part.cut_extrude(bore, depth=2.0 * inch, direction='-Z', name='Bore')

        # hypot(0.6, 0.8) == 1, so the vertical edge is the bore wall.
        # Extrude ±0.6 in X and the corners of that edge lie on the
        # cylinder, inside the bore's square box.
        wall = part.offset_plane(part.YZ_plane, offset=-0.6 * inch)

        @part.sketch(wall)
        def shelf(sk):
            sk.polyline([
                (0.8 * inch, 1.2 * inch),
                (0.8 * inch, 1.8 * inch),
                (-0.2 * inch, 1.2 * inch),
            ])
            return sk
        part.extrude(shelf, depth=1.2 * inch, direction='+X', name='Shelf')

        assert check_build_order(part) == []

    def test_a_coaxial_plug_larger_than_the_hole_still_warns(self):
        """Covering the hole is still a refill when the plug is the
        larger of the two circles. The shelf test must not swallow it.
        """
        part = _make_part('oversized_plug')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch)
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.4 * inch)
            return sk
        part.cut_extrude(hole, depth=0.6 * inch, direction='+Z', name='Hole')

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.7 * inch)
            return sk
        part.extrude(boss, depth=0.5 * inch, name='Boss')

        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Boss' in warnings[0]

    def test_a_square_pocket_then_a_plug_still_warns(self):
        """A cut that is not a circle keeps the box test. Only the
        round-wall insert is the case the square was getting wrong.
        """
        part = _make_part('square_plug')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch)
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')

        @part.sketch(part.XY_plane)
        def pocket(sk):
            sk.polyline([(0.5, 0.5), (1.5, 0.5), (1.5, 1.5), (0.5, 1.5)] * inch)
            return sk
        part.cut_extrude(pocket, depth=0.6 * inch, direction='+Z', name='Pocket')

        @part.sketch(part.XY_plane)
        def plug(sk):
            sk.polyline([(0.7, 0.7), (1.3, 0.7), (1.3, 1.3), (0.7, 1.3)] * inch)
            return sk
        part.extrude(plug, depth=0.4 * inch, name='Plug')

        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Pocket' in warnings[0] and 'Plug' in warnings[0]

    def test_a_fillet_before_an_inset_extrude_does_not_warn(self):
        """The castle tray fillet, stripped down.

        The tower is fused on after the fillet because the two bottoms
        become one face once they share the plane. The tower stays
        inside the fillet, clear of the bottom seam, so the rounding
        warning does not fire.
        """
        part = _make_part('fillet_inset')

        @part.sketch(part.XY_plane)
        def tray(sk):
            sk.polyline([(-2, -2), (2, -2), (2, 2), (-2, 2)] * inch)
            return sk
        part.extrude(tray, depth=0.25 * inch, name='Tray')
        part.fillet(
            part.named_face('Tray.bottom'),
            radius=0.05 * inch,
            name='BaseFillet',
        )

        @part.sketch(part.XY_plane)
        def tower(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 1.0 * inch)
            return sk
        part.extrude(tower, depth=2.0 * inch, name='Tower')

        assert check_build_order(part) == []

    def test_examples_have_no_warnings(self):
        """Shipped examples must not trip the checker.

        The castle inlet chamfer sets ``later_features_ok`` because the
        crenels cut the rim and that is the order the viewport can draw.
        Anything else that warns is a detector bug, not an allow-list.
        """
        import os
        from kenforma.runner import KenformaRunner

        examples_dir = os.path.join(
            os.path.dirname(__file__), '..', 'examples'
        )
        examples_dir = os.path.abspath(examples_dir)
        if not os.path.isdir(examples_dir):
            pytest.skip(f"examples dir not found: {examples_dir}")

        false_positives = []
        for f in sorted(os.listdir(examples_dir)):
            if not f.endswith('.kenforma'):
                continue
            path = os.path.join(examples_dir, f)
            r = KenformaRunner()
            res = r.run(path)
            for w in res.warnings:
                if 'Build order:' in w:
                    false_positives.append((f, w))

        assert not false_positives, (
            "Build-order check produced warnings on shipped examples:\n"
            + "\n".join(f"  {f}: {w}" for f, w in false_positives)
        )


def _circular_hole(part, *, radius=0.4 * inch, depth=0.6 * inch,
                   center=(1.0, 1.0), plane=None, direction='+Z',
                   symmetric=False, name='Hole'):
    """A circular cut. Depth overshoots a 0.5 plate so a shorter plug's
    box does not contain the cut box."""
    plane = part.XY_plane if plane is None else plane

    @part.sketch(plane)
    def hole(sk):
        sk.circle(sk.point(center[0] * inch, center[1] * inch), radius)
        return sk

    kwargs = {'depth': depth, 'name': name}
    if symmetric:
        kwargs['symmetric'] = True
    else:
        kwargs['direction'] = direction
    return part.cut_extrude(hole, **kwargs)


class TestCircularProfileRefills:
    """Kernel's repros for polygon blankets, every profile, and construction."""

    def test_off_axis_boss_touching_the_rim_does_not_warn(self):
        """Strictly inside stops one micrometre short of the wall.
        Touching is not a plug."""
        part = _make_part('touch_rim')
        _circular_hole(part, radius=0.5 * inch, depth=0.5 * inch)

        @part.sketch(part.XY_plane)
        def boss(sk):
            # 0.15 + 0.35 = 0.50, so the boss meets the wall.
            sk.circle(sk.point(1.35 * inch, 1.0 * inch), 0.15 * inch)
            return sk
        part.extrude(boss, depth=0.3 * inch, name='Boss')
        assert check_build_order(part) == []

    def test_off_axis_boss_two_microns_clear_of_the_wall_warns(self):
        part = _make_part('clear_rim')
        _circular_hole(part, radius=0.5 * inch, depth=0.5 * inch)
        gap = (2e-6 / 0.0254) * inch
        offset = (0.5 - 0.15) * inch - gap

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.0 * inch + offset, 1.0 * inch), 0.15 * inch)
            return sk
        part.extrude(boss, depth=0.3 * inch, name='Boss')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Boss' in warnings[0]

    def test_boss_beside_a_circular_cut_does_not_warn(self):
        """The boss box overlaps the square around the hole. The boss
        itself is outside the cylinder."""
        part = _make_part('beside')
        _circular_hole(part, radius=0.4 * inch, depth=0.5 * inch)

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.5 * inch, 1.5 * inch), 0.2 * inch)
            return sk
        part.extrude(boss, depth=0.5 * inch, name='Boss')
        assert check_build_order(part) == []

    def test_blind_hole_with_a_boss_below_its_depth_does_not_warn(self):
        part = _make_part('blind')
        _circular_hole(part, radius=0.4 * inch, depth=0.25 * inch)
        below = part.offset_plane(part.XY_plane, offset=0.4 * inch)

        @part.sketch(below)
        def boss(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.3 * inch)
            return sk
        part.extrude(boss, depth=0.2 * inch, name='Boss')
        assert check_build_order(part) == []

    def test_yz_hole_with_a_plugging_boss_warns(self):
        part = _make_part('yz_hole')
        _circular_hole(
            part, center=(0.0, 0.0), plane=part.YZ_plane, direction='+X',
        )

        @part.sketch(part.YZ_plane)
        def boss(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 0.6 * inch)
            return sk
        part.extrude(boss, depth=0.4 * inch, direction='+X', name='Boss')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Boss' in warnings[0]

    def test_xz_hole_with_a_plugging_boss_warns(self):
        """XZ is left-handed. The plug is still the circle, not the square."""
        part = _make_part('xz_hole')
        _circular_hole(
            part, center=(0.0, 0.0), plane=part.XZ_plane, direction='+Y',
        )

        @part.sketch(part.XZ_plane)
        def boss(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 0.6 * inch)
            return sk
        part.extrude(boss, depth=0.4 * inch, direction='+Y', name='Boss')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Boss' in warnings[0]

    def test_face_plane_hole_with_a_plugging_boss_warns(self):
        part = _make_part('face_hole')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(-1, -1), (1, -1), (1, 1), (-1, 1)] * inch)
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')
        top = part.plane_from_face('Plate.top')
        _circular_hole(
            part, center=(0.0, 0.0), plane=top, direction='-Z',
        )

        @part.sketch(top)
        def boss(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 0.6 * inch)
            return sk
        part.extrude(boss, depth=0.4 * inch, direction='-Z', name='Boss')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Boss' in warnings[0]

    def test_symmetric_cut_with_a_plug_warns(self):
        part = _make_part('sym_cut')
        _circular_hole(part, symmetric=True, depth=0.6 * inch)

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.6 * inch)
            return sk
        part.extrude(boss, depth=0.2 * inch, name='Boss')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Boss' in warnings[0]

    def test_polygon_pad_over_an_overshooting_hole_warns(self):
        """2×2×0.5 plate, Ø0.8 hole cut +Z to 0.6, square pad
        (0.25..1.75)² extruded 0.5 from XY."""
        part = _make_part('poly_pad')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch)
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')
        _circular_hole(part, radius=0.4 * inch, depth=0.6 * inch)

        @part.sketch(part.XY_plane)
        def pad(sk):
            sk.polyline([
                (0.25, 0.25), (1.75, 0.25), (1.75, 1.75), (0.25, 1.75),
            ] * inch)
            return sk
        part.extrude(pad, depth=0.5 * inch, name='Pad')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Pad' in warnings[0]

    def test_polygon_cap_from_z_half_warns(self):
        part = _make_part('poly_cap')

        @part.sketch(part.XY_plane)
        def plate(sk):
            sk.polyline([(0, 0), (2, 0), (2, 2), (0, 2)] * inch)
            return sk
        part.extrude(plate, depth=0.5 * inch, name='Plate')
        _circular_hole(part, radius=0.4 * inch, depth=0.6 * inch)
        cap = part.offset_plane(part.XY_plane, offset=0.5 * inch)

        @part.sketch(cap)
        def pad(sk):
            sk.polyline([
                (0.25, 0.25), (1.75, 0.25), (1.75, 1.75), (0.25, 1.75),
            ] * inch)
            return sk
        part.extrude(pad, depth=0.25 * inch, name='Pad')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Pad' in warnings[0]

    def test_second_circle_of_a_two_circle_sketch_warns(self):
        part = _make_part('two_circles')
        _circular_hole(part)

        @part.sketch(part.XY_plane)
        def bosses(sk):
            sk.circle(sk.point(0.3 * inch, 0.3 * inch), 0.1 * inch, name='miss')
            sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.5 * inch, name='plug')
            return sk
        part.extrude(bosses, depth=0.5 * inch, name='Bosses')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Bosses' in warnings[0]

    def test_one_of_two_rectangles_plugging_warns(self):
        part = _make_part('two_rects')
        _circular_hole(part)

        @part.sketch(part.XY_plane)
        def pads(sk):
            sk.polyline([(0, 0), (0.3, 0), (0.3, 0.3), (0, 0.3)] * inch, name='miss')
            sk.polyline([
                (0.25, 0.25), (1.75, 0.25), (1.75, 1.75), (0.25, 1.75),
            ] * inch, name='plug')
            return sk
        part.extrude(pads, depth=0.5 * inch, name='Pads')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Pads' in warnings[0]

    def test_annulus_collar_with_an_open_bore_does_not_warn(self):
        """The inner circle contains the Ø0.8 hole, so the bore leaves
        it clear. Judging the outer circle alone would warn."""
        part = _make_part('collar')
        _circular_hole(part, radius=0.4 * inch)

        @part.sketch(part.XY_plane)
        def ring(sk):
            centre = sk.point(1.0 * inch, 1.0 * inch)
            sk.circle(centre, 0.8 * inch, name='outer')
            sk.circle(centre, 0.55 * inch, name='inner')
            return sk
        part.extrude(ring, depth=0.5 * inch, name='Collar')
        assert check_build_order(part) == []

    def test_annulus_whose_inner_circle_covers_the_hole_warns(self):
        """Same blanket test as a solid disc. The outer circle covers
        the hole and the inner circle is too small to leave it clear."""
        part = _make_part('covering_ring')
        _circular_hole(part, radius=0.4 * inch)

        @part.sketch(part.XY_plane)
        def ring(sk):
            centre = sk.point(1.0 * inch, 1.0 * inch)
            sk.circle(centre, 0.7 * inch, name='outer')
            sk.circle(centre, 0.15 * inch, name='inner')
            return sk
        part.extrude(ring, depth=0.5 * inch, name='Ring')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Ring' in warnings[0]

    def test_tube_floating_inside_the_hole_warns(self):
        """A tube strictly inside the hole is a refill, the same as a
        solid disc of the outer radius. Outer 0.3 in, inner 0.1 in,
        in a hole of radius 0.4 in."""
        part = _make_part('floating_tube')
        _circular_hole(part, radius=0.4 * inch)

        @part.sketch(part.XY_plane)
        def tube(sk):
            centre = sk.point(1.0 * inch, 1.0 * inch)
            sk.circle(centre, 0.3 * inch, name='outer')
            sk.circle(centre, 0.1 * inch, name='inner')
            return sk
        part.extrude(tube, depth=0.5 * inch, name='Tube')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Tube' in warnings[0]

    def test_tube_touching_the_hole_wall_does_not_warn(self):
        """The outer circle meets the wall (offset 0.1 in + radius
        0.3 in = hole radius 0.4 in). Touching is not strictly inside."""
        part = _make_part('touching_tube')
        _circular_hole(part, radius=0.4 * inch)

        @part.sketch(part.XY_plane)
        def tube(sk):
            centre = sk.point(1.1 * inch, 1.0 * inch)
            sk.circle(centre, 0.3 * inch, name='outer')
            sk.circle(centre, 0.1 * inch, name='inner')
            return sk
        part.extrude(tube, depth=0.5 * inch, name='Tube')
        assert check_build_order(part) == []

    def test_line_loop_cut_with_a_construction_circle_warns(self):
        """The construction circle is not the cavity. A boss outside
        that circle still overlaps the line-loop's box and warns."""
        part = _make_part('line_cut')

        @part.sketch(part.XY_plane)
        def pocket(sk):
            a = sk.point(0.5 * inch, 0.5 * inch)
            b = sk.point(1.5 * inch, 0.5 * inch)
            c = sk.point(1.5 * inch, 1.5 * inch)
            d = sk.point(0.5 * inch, 1.5 * inch)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            guide = sk.circle(sk.point(1.0 * inch, 1.0 * inch), 0.2 * inch)
            sk.construction(guide)
            return sk
        part.cut_extrude(pocket, depth=0.6 * inch, direction='+Z', name='Pocket')

        @part.sketch(part.XY_plane)
        def boss(sk):
            sk.circle(sk.point(1.25 * inch, 1.25 * inch), 0.1 * inch)
            return sk
        part.extrude(boss, depth=0.5 * inch, name='Boss')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Pocket' in warnings[0] and 'Boss' in warnings[0]

    def test_line_loop_additive_with_a_construction_circle_warns(self):
        """Lines make the additive unreadable, so the box answer stands.
        Reading only the construction circle would miss the refill."""
        part = _make_part('line_add')
        _circular_hole(part, center=(1.0, 1.0), radius=0.4 * inch)

        @part.sketch(part.XY_plane)
        def plug(sk):
            a = sk.point(0.5 * inch, 0.5 * inch)
            b = sk.point(1.5 * inch, 0.5 * inch)
            c = sk.point(1.5 * inch, 1.5 * inch)
            d = sk.point(0.5 * inch, 1.5 * inch)
            sk.line(a, b)
            sk.line(b, c)
            sk.line(c, d)
            sk.line(d, a)
            guide = sk.circle(sk.point(1.55 * inch, 1.0 * inch), 0.2 * inch)
            sk.construction(guide)
            return sk
        part.extrude(plug, depth=0.5 * inch, name='Plug')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Plug' in warnings[0]

    def test_polygon_plus_a_construction_circle_still_warns(self):
        """The construction circle is authored first and would not plug.
        The polygon does."""
        part = _make_part('const_poly')
        _circular_hole(part)

        @part.sketch(part.XY_plane)
        def pad(sk):
            guide = sk.circle(sk.point(0.2 * inch, 0.2 * inch), 0.05 * inch)
            sk.construction(guide)
            sk.polyline([
                (0.25, 0.25), (1.75, 0.25), (1.75, 1.75), (0.25, 1.75),
            ] * inch)
            return sk
        part.extrude(pad, depth=0.5 * inch, name='Pad')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Pad' in warnings[0]

    def test_tilted_circle_whose_rim_pokes_out_does_not_warn(self):
        """Sixteen samples catch a rim 22.5° off an eight-point ray.
        The true max radius is 1.01; eight samples stay under 1."""
        from kenforma.geometry.sketch_frame import SketchPlaneFrame
        from kenforma.part import ReferencePlane
        from kenforma.sketch import SketchPlane

        part = _make_part('tilt_poke')

        @part.sketch(part.XY_plane)
        def hole(sk):
            sk.circle(sk.point(0.0 * inch, 0.0 * inch), 1.0 * inch)
            return sk
        part.cut_extrude(hole, depth=1.0 * inch, direction='+Z', name='Hole')

        beta = math.radians(2.0)
        inch_m = 0.0254
        frame = SketchPlaneFrame(
            origin=(0.0, 0.0, 0.1 * inch_m),
            ax_x=(math.cos(beta), 0.0, -math.sin(beta)),
            ax_y=(0.0, 1.0, 0.0),
            normal=(math.sin(beta), 0.0, math.cos(beta)),
        )
        tilt = ReferencePlane('Tilt', SketchPlane.XY, 0.0, frame)
        alpha = math.radians(22.5)

        @part.sketch(tilt)
        def boss(sk):
            sk.circle(
                sk.point(
                    0.81 * math.cos(alpha) * inch,
                    0.81 * math.sin(alpha) * inch,
                ),
                0.2 * inch,
            )
            return sk
        part.extrude(boss, depth=0.05 * inch, name='Boss')
        assert check_build_order(part) == []

    def test_nonparallel_pad_that_covers_the_disc_warns(self):
        """Axes are not parallel, and the pad's box does not contain
        the hole's. The silhouette still covers the disc, so the box
        answer warns."""
        part = _make_part('tilt_pad')
        _circular_hole(part, center=(0.0, 0.0), radius=0.4 * inch, depth=1.0 * inch)
        wall = part.offset_plane(part.XZ_plane, offset=-0.5 * inch)

        @part.sketch(wall)
        def pad(sk):
            sk.polyline([
                (-1.0, 0.2), (1.0, 0.2), (1.0, 0.8), (-1.0, 0.8),
            ] * inch)
            return sk
        part.extrude(pad, depth=1.0 * inch, direction='+Y', name='Pad')
        warnings = check_build_order(part)
        assert len(warnings) == 1
        assert 'Hole' in warnings[0] and 'Pad' in warnings[0]
