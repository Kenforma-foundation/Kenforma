"""
tests/test_drawing_view_hatching.py
====================================
Tests for ``kenforma.drawing.view._hatching`` — pure-Python hatching
geometry used by ``SectionView`` rendering.

Covers segment generation for convex/concave polygons, the 45° / 0° /
90° angle cases, the ``angle % 180°`` invariance, spacing scaling,
edge-case input (vertex-on-sweep-line, near-zero-area face), and
the validation paths.

All pure-Python; no OCC required.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest

from kenforma.drawing.view._hatching import (
    generate_hatch_segments,
    hatch_fill_plan,
    hatch_parts_for_region,
    hatch_segments_near,
    hatch_wall_clearance_deg,
    polygon_area,
    DEFAULT_HATCH_ANGLE_DEG,
    DEFAULT_HATCH_SPACING_MM,
    HATCH_WALL_CLEARANCE_DEG,
)

_REPO = Path(__file__).resolve().parent.parent


def _seg_dir(x0, y0, x1, y1) -> float:
    return math.degrees(math.atan2(y1 - y0, x1 - x0)) % 180.0


def _seg_delta(a, b) -> float:
    d = abs((a - b) % 180.0)
    return min(d, 180.0 - d)


#: sha256 of tests/_hatching_pre4226.py (frozen; #4226 FU1).
PRE_4226_SHA256 = '68e2cda0554f514e4da93e034df45ac04b964bb960af09d40a71cefe82fbe58c'


def _load_main_hatching():
    """``_hatching`` as before #4226: the frozen test-only copy.

    The SVG/PDF pins compare head strokes with this reference. Reading
    ``origin/main`` with git compared head with itself once #4226 was
    on main, and raised without a git checkout.
    """
    from tests import _hatching_pre4226

    return _hatching_pre4226


# ── Polygon area ──────────────────────────────────────────────────────────────

class TestPolygonArea:

    def test_unit_square_ccw(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        assert math.isclose(polygon_area(sq), 1.0)

    def test_unit_square_cw_returns_negative(self):
        sq = [(0, 0), (0, 1), (1, 1), (1, 0)]
        assert math.isclose(polygon_area(sq), -1.0)

    def test_triangle(self):
        tri = [(0, 0), (4, 0), (0, 3)]
        assert math.isclose(polygon_area(tri), 6.0)

    def test_degenerate_polygon_returns_zero(self):
        assert polygon_area([(0, 0), (1, 1)]) == 0.0
        assert polygon_area([]) == 0.0

    def test_closed_polygon_same_as_open(self):
        # An explicit trailing duplicate vertex shouldn't change the area.
        sq_open = [(0, 0), (1, 0), (1, 1), (0, 1)]
        sq_closed = sq_open + [(0, 0)]
        # The closed form has 5 vertices; shoelace sums one more edge
        # (the duplicate-to-first) which is zero-length, so areas match.
        assert math.isclose(polygon_area(sq_open), polygon_area(sq_closed))


# ── Hatching: validation ──────────────────────────────────────────────────────

class TestValidation:

    def test_zero_spacing_raises(self):
        with pytest.raises(ValueError, match='spacing_mm must be positive'):
            generate_hatch_segments([(0, 0), (1, 0), (0, 1)], spacing_mm=0)

    def test_negative_spacing_raises(self):
        with pytest.raises(ValueError, match='spacing_mm must be positive'):
            generate_hatch_segments([(0, 0), (1, 0), (0, 1)], spacing_mm=-1)

    def test_polygon_too_few_vertices(self):
        with pytest.raises(ValueError, match='at least 3 vertices'):
            generate_hatch_segments([(0, 0), (1, 0)], spacing_mm=1)

    def test_empty_polygon(self):
        with pytest.raises(ValueError, match='at least 3 vertices'):
            generate_hatch_segments([], spacing_mm=1)


# ── Hatching: simple geometry ────────────────────────────────────────────────

class TestHorizontalHatching:
    """Angle 0° → horizontal lines. Sweep direction is vertical;
    intersections are with the polygon's left and right edges at each
    sweep y. A unit square gives N segments where N = floor((y_max -
    y_min) / spacing); the first line sits at y_min + spacing/2."""

    def test_unit_square_0deg_spacing_0_25(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        segs = generate_hatch_segments(sq, angle_deg=0, spacing_mm=0.25)
        # First line at y=0.125, then 0.375, 0.625, 0.875 — four lines.
        assert len(segs) == 4
        ys = sorted(s[0][1] for s in segs)
        assert ys == [0.125, 0.375, 0.625, 0.875]
        # Each segment spans x=0 to x=1.
        for s in segs:
            assert math.isclose(s[0][0], 0.0, abs_tol=1e-9)
            assert math.isclose(s[1][0], 1.0, abs_tol=1e-9)

    def test_unit_square_0deg_spacing_1_0(self):
        # Spacing equal to polygon height → one segment at y=0.5.
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        segs = generate_hatch_segments(sq, angle_deg=0, spacing_mm=1.0)
        assert len(segs) == 1
        assert math.isclose(segs[0][0][1], 0.5)

    def test_unit_square_0deg_spacing_larger_than_polygon(self):
        # Spacing greater than polygon height → first line at spacing/2,
        # which falls outside the polygon → no segments.
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        segs = generate_hatch_segments(sq, angle_deg=0, spacing_mm=2.0)
        assert len(segs) == 0


class TestVerticalHatching:
    """Angle 90° → vertical lines. Same logic, transposed."""

    def test_unit_square_90deg_spacing_0_25(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        segs = generate_hatch_segments(sq, angle_deg=90, spacing_mm=0.25)
        assert len(segs) == 4
        xs = sorted(s[0][0] for s in segs)
        for got, expected in zip(xs, [0.125, 0.375, 0.625, 0.875]):
            assert math.isclose(got, expected, abs_tol=1e-9)


class TestDiagonalHatching:
    """Angle 45° → diagonals from lower-left to upper-right."""

    def test_unit_square_45deg_segment_count_makes_sense(self):
        # At 45°, the sweep direction is perpendicular (135°); the
        # rotated-frame bbox spans √2 in both axes, so the number of
        # segments at spacing 0.25 is around √2 / 0.25 ≈ 5.66 → 5 or 6.
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        segs = generate_hatch_segments(sq, angle_deg=45, spacing_mm=0.25)
        assert 5 <= len(segs) <= 6

    def test_segments_have_45deg_direction(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        segs = generate_hatch_segments(sq, angle_deg=45, spacing_mm=0.25)
        # Each segment should have dx == dy (45° slope).
        for (p0, p1) in segs:
            dx = p1[0] - p0[0]
            dy = p1[1] - p0[1]
            assert math.isclose(abs(dx), abs(dy), abs_tol=1e-9)


# ── Hatching: angle invariance ────────────────────────────────────────────────

class TestAngleInvariance:
    """Hatching is undirected: angles separated by 180° produce the same
    pattern. The implementation modulos by 180° to enforce this."""

    def test_45_and_225_match(self):
        sq = [(0, 0), (1, 0), (1, 1), (0, 1)]
        a = generate_hatch_segments(sq, angle_deg=45, spacing_mm=0.25)
        b = generate_hatch_segments(sq, angle_deg=225, spacing_mm=0.25)
        # Same set of segments (order may differ for fp reasons; compare sets).
        a_set = set((tuple(round(c, 8) for c in p0) + tuple(round(c, 8) for c in p1))
                    for (p0, p1) in a)
        b_set = set((tuple(round(c, 8) for c in p0) + tuple(round(c, 8) for c in p1))
                    for (p0, p1) in b)
        assert a_set == b_set


# ── Hatching: concave polygons ────────────────────────────────────────────────

class TestConcavePolygons:
    """Even–odd scan-line clipping handles concave polygons by emitting
    multiple disjoint segments per sweep line. A C-shape (3×3 outer
    square with a 1×1 bite removed from one side) tests this."""

    def test_c_shape_produces_disjoint_segments(self):
        # C-shape: outer 3×3, with a notch removed from the right side
        # between y=1 and y=2.
        #   y
        #   3 +---+
        #     |   |
        #   2 +---+--+
        #     |       |
        #   1 +---+--+
        #     |   |
        #   0 +---+
        #     0   1  3   x
        c = [
            (0, 0), (3, 0), (3, 1), (1, 1),
            (1, 2), (3, 2), (3, 3), (0, 3),
        ]
        # Horizontal hatching at spacing 0.5. Most sweep lines lie inside
        # the outer rectangle, but the ones at 1.25 and 1.75 cross the
        # notch — they should emit one segment from x=0 to x=1.
        segs = generate_hatch_segments(c, angle_deg=0, spacing_mm=0.5)
        # Bucket segments by their y-coordinate.
        by_y: dict = {}
        for ((x0, y0), (x1, y1)) in segs:
            by_y.setdefault(round(y0, 6), []).append((round(x0, 6), round(x1, 6)))
        # At y=1.25 and y=1.75, only one segment (0→1) — the notch
        # cuts the right half away.
        for y in (1.25, 1.75):
            assert y in by_y, f'expected hatching at y={y}'
            assert by_y[y] == [(0.0, 1.0)], (
                f'C-shape notch: at y={y} expected single segment 0→1, got {by_y[y]}'
            )
        # At y=0.25, 0.75, 2.25, 2.75 — full-width segments 0→3.
        for y in (0.25, 0.75, 2.25, 2.75):
            assert y in by_y
            assert by_y[y] == [(0.0, 3.0)]


# ── Hatching: spacing scales correctly ────────────────────────────────────────

class TestSpacingScaling:

    def test_doubling_spacing_halves_segments_approximately(self):
        sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
        a = generate_hatch_segments(sq, angle_deg=0, spacing_mm=1.0)
        b = generate_hatch_segments(sq, angle_deg=0, spacing_mm=2.0)
        # 10mm tall ÷ 1mm = 10 lines; ÷ 2mm = 5 lines.
        assert len(a) == 10
        assert len(b) == 5


# ── Hatching: defaults ────────────────────────────────────────────────────────

class TestDefaults:

    def test_default_angle_is_45(self):
        assert DEFAULT_HATCH_ANGLE_DEG == 45.0

    def test_default_spacing_is_2mm(self):
        assert DEFAULT_HATCH_SPACING_MM == 2.0

    def test_defaults_applied_when_no_kwargs(self):
        sq = [(0, 0), (10, 0), (10, 10), (0, 10)]
        # Just check it doesn't error and returns some segments.
        segs = generate_hatch_segments(sq)
        assert len(segs) > 0


# ── Holes ─────────────────────────────────────────────────────────────────────

class TestHolesAreNotHatched:
    """A hole in a cut face is air, and hatching it says the part is
    solid there.

    Needs no new algorithm: the sweep already pairs its crossings by the
    even-odd rule, so an inner loop contributes two more crossings on
    every line that meets it and the pairing closes the hatching either
    side of it. These pin that it is actually wired up, and that the
    arithmetic comes out where it should.
    """

    SQUARE = [(0.0, 0.0), (20.0, 0.0), (20.0, 20.0), (0.0, 20.0)]
    HOLE = [(8.0, 8.0), (12.0, 8.0), (12.0, 12.0), (8.0, 12.0)]

    def _length(self, segments):
        return sum(math.dist(a, b) for a, b in segments)

    def test_the_hole_costs_its_own_area_in_hatching(self):
        """At 1 mm spacing a 4x4 mm hole removes about 4x4 = 16 mm of
        line — the area, because spacing and length trade off exactly."""
        solid = generate_hatch_segments(self.SQUARE, spacing_mm=1.0)
        holed = generate_hatch_segments(self.SQUARE, holes=[self.HOLE],
                                        spacing_mm=1.0)
        removed = self._length(solid) - self._length(holed)
        assert removed == pytest.approx(16.0, abs=1.0)

    def test_nothing_is_drawn_across_the_hole(self):
        """The property the arithmetic above is a proxy for."""
        holed = generate_hatch_segments(self.SQUARE, holes=[self.HOLE],
                                        spacing_mm=1.0)
        centre = (10.0, 10.0)
        for (a, b) in holed:
            ax, ay = a
            bx, by = b
            dx, dy = bx - ax, by - ay
            t = max(0.0, min(1.0, ((centre[0] - ax) * dx
                                   + (centre[1] - ay) * dy)
                             / (dx * dx + dy * dy)))
            nearest = (ax + t * dx, ay + t * dy)
            assert math.dist(nearest, centre) > 1.5, (
                f'a hatch line passes through the hole at {nearest}')

    def test_the_outer_loop_still_bounds_the_sweep(self):
        """A hole cannot widen the hatched region. Guards against the
        sweep range being taken over every loop rather than the outer
        one — harmless here, wrong the moment a caller passes a loop
        that is not actually inside."""
        holed = generate_hatch_segments(self.SQUARE, holes=[self.HOLE],
                                        spacing_mm=1.0)
        for (a, b) in holed:
            for (x, y) in (a, b):
                assert -0.01 <= x <= 20.01 and -0.01 <= y <= 20.01

    def test_a_degenerate_hole_is_refused_like_a_degenerate_polygon(self):
        with pytest.raises(ValueError, match='hole 0'):
            generate_hatch_segments(self.SQUARE, holes=[[(1.0, 1.0)]],
                                    spacing_mm=1.0)


class TestHatchAlignsToWalls:
    """One angle per body from long straight edges; thin sections fill.

    45° already maximises the min angle to a rectangle, so those
    segments stay byte-identical. Circles are angle-neutral. A thin
    bar along 45° is re-angled, and a 1 mm bar at 2 mm spacing is
    filled solid.
    """

    SQUARE = [(0.0, 0.0), (40.0, 0.0), (40.0, 40.0), (0.0, 40.0)]

    def test_a_rectangle_at_45_is_byte_identical(self):
        a = generate_hatch_segments(self.SQUARE, angle_deg=45, spacing_mm=2.0)
        b = generate_hatch_segments(
            self.SQUARE, angle_deg=45, spacing_mm=2.0, align_to_walls=False)
        assert a == b
        parts = hatch_parts_for_region(self.SQUARE, [], 45.0)
        assert len(parts) == 1
        assert parts[0][2] == 45.0

    def test_a_diagonal_bar_is_not_hatched_along_the_wall(self):
        # 2 mm × 20 mm bar along 45°. 45° hatch would run with the wall.
        hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
        px, py = -hy, hx
        half_w, half_l = 1.0, 10.0
        corners = []
        for s_along, s_perp in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            corners.append((
                s_along * half_l * hx + s_perp * half_w * px,
                s_along * half_l * hy + s_perp * half_w * py,
            ))
        segs = generate_hatch_segments(corners, angle_deg=45, spacing_mm=1.0)
        assert segs
        clearance = hatch_wall_clearance_deg(corners, [], segs)
        assert clearance >= HATCH_WALL_CLEARANCE_DEG - 1.0, (
            f'diagonal bar hatch-to-wall {clearance:.1f}°'
        )
        parts = hatch_parts_for_region(corners, [], 45.0)
        assert len(parts) == 1
        assert all(abs(ang % 180.0 - 45.0) > 1.0 for _o, _h, ang in parts)

    def test_wall_aware_hatch_is_deterministic(self):
        segs_a = generate_hatch_segments(
            self.SQUARE, angle_deg=45, spacing_mm=2.0)
        segs_b = generate_hatch_segments(
            self.SQUARE, angle_deg=45, spacing_mm=2.0)
        assert segs_a == segs_b

    def test_a_circular_hole_in_a_plate_keeps_45(self):
        """A bolt hole is not a thin wall. 45° already clears."""
        hole = [
            (20.0 + 5.0 * math.cos(math.radians(i * 22.5)),
             20.0 + 5.0 * math.sin(math.radians(i * 22.5)))
            for i in range(16)
        ]
        a = generate_hatch_segments(
            self.SQUARE, holes=[hole], angle_deg=45, spacing_mm=2.0)
        b = generate_hatch_segments(
            self.SQUARE, holes=[hole], angle_deg=45, spacing_mm=2.0,
            align_to_walls=False)
        assert a == b
        parts = hatch_parts_for_region(self.SQUARE, [hole], 45.0)
        assert len(parts) == 1
        assert parts[0][2] == 45.0

    def test_a_one_mm_bar_still_gets_hatch_lines(self):
        hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
        px, py = -hy, hx
        half_w, half_l = 0.5, 12.0
        corners = []
        for s_along, s_perp in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            corners.append((
                s_along * half_l * hx + s_perp * half_w * px,
                s_along * half_l * hy + s_perp * half_w * py,
            ))
        segs = generate_hatch_segments(corners, angle_deg=45, spacing_mm=2.0)
        assert segs, '1 mm wall produced no hatch at 2 mm spacing'
        mid = (
            sum(p[0] for p in corners) / 4.0,
            sum(p[1] for p in corners) / 4.0,
        )
        near = hatch_segments_near(mid, segs, 0.7)
        assert len(near) >= 2, '1 mm wall was not solid-filled'
        parts = hatch_parts_for_region(corners, [], 45.0)
        assert len(parts) == 1

    def test_a_circular_annulus_stays_at_45(self):
        outer = [
            (20.0 * math.cos(math.radians(i * 11.25)),
             20.0 * math.sin(math.radians(i * 11.25)))
            for i in range(32)
        ]
        hole = [
            (16.0 * math.cos(math.radians(i * 11.25)),
             16.0 * math.sin(math.radians(i * 11.25)))
            for i in range(32)
        ]
        a = generate_hatch_segments(
            outer, holes=[hole], angle_deg=45, spacing_mm=2.0)
        b = generate_hatch_segments(
            outer, holes=[hole], angle_deg=45, spacing_mm=2.0,
            align_to_walls=False)
        assert a == b
        parts = hatch_parts_for_region(outer, [hole], 45.0)
        assert len(parts) == 1
        assert parts[0][2] == 45.0

    def test_hatch_parts_never_split_a_region(self):
        """Wedge-split mutant: more than one angle in one polygon."""
        c = [
            (0, 0), (30, 0), (30, 8), (8, 8), (8, 30), (0, 30),
        ]
        parts = hatch_parts_for_region(c, [], 45.0)
        assert len(parts) == 1

    def test_two_walls_of_one_body_share_one_angle(self):
        """Per-region mutant: a 0° wall would stay 45° and a 45° wall
        would flip; the body picks one angle for both."""
        from kenforma.drawing.view._hatching import (
            bind_body_hatch_angle,
            choose_hatch_angle_for_body,
        )
        hbar = [(0.0, 0.0), (40.0, 0.0), (40.0, 2.0), (0.0, 2.0)]
        hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
        px, py = -hy, hx
        half_w, half_l = 1.0, 12.0
        dbar = []
        for s_along, s_perp in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            dbar.append((
                50.0 + s_along * half_l * hx + s_perp * half_w * px,
                s_along * half_l * hy + s_perp * half_w * py,
            ))
        regions = [(hbar, ()), (dbar, ())]
        body = choose_hatch_angle_for_body(regions, 45.0)
        bind_body_hatch_angle(regions, 45.0)
        try:
            dirs = []
            for poly in (hbar, dbar):
                segs = generate_hatch_segments(
                    poly, angle_deg=45, spacing_mm=2.0)
                assert segs
                for (p0, p1) in segs:
                    dirs.append(math.degrees(math.atan2(
                        p1[1] - p0[1], p1[0] - p0[0])) % 180.0)
            assert dirs
            for ang in dirs:
                d = abs((ang - body) % 180.0)
                d = min(d, 180.0 - d)
                assert d < 2.0, f'hatch {ang:.1f}° is not body {body:.1f}°'
        finally:
            bind_body_hatch_angle([], 0.0)

    def test_hatch_fill_plan_is_generate_hatch_segments_own_plan(self):
        """R2013 must not invent an angle or a strip the strokes omit."""
        from kenforma.drawing.view._hatching import _hatch_plan

        hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
        px, py = -hy, hx
        half_w, half_l = 0.5, 12.0
        bar = []
        for s_along, s_perp in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            bar.append((
                s_along * half_l * hx + s_perp * half_w * px,
                s_along * half_l * hy + s_perp * half_w * py,
            ))
        for poly, holes, spacing in (
            (self.SQUARE, (), 2.0),
            (bar, (), 2.0),
        ):
            plan_angle, plan_quads = hatch_fill_plan(
                poly, holes, 45.0, spacing)
            shared_angle, shared_quads = _hatch_plan(
                poly, holes, 45.0, spacing, None)
            assert plan_angle == shared_angle
            assert plan_quads == shared_quads
            segs = generate_hatch_segments(
                poly, holes=holes, angle_deg=45, spacing_mm=spacing)
            assert segs
            stock = [s for s in segs
                     if _seg_delta(_seg_dir(*s[0], *s[1]), plan_angle) < 0.5]
            assert stock, 'stroke hatch is not at hatch_fill_plan angle'
            if plan_quads:
                mid = (
                    sum(p[0] for p in poly) / len(poly),
                    sum(p[1] for p in poly) / len(poly),
                )
                assert len(hatch_segments_near(mid, segs, 0.7)) >= 2

    def test_generate_hatch_segments_does_not_call_hatch_fill_plan(
            self, monkeypatch):
        """SVG/PDF import generate_hatch_segments, not the R2013 helper."""
        import kenforma.drawing.view._hatching as hatching

        def boom(*_args, **_kwargs):
            raise AssertionError('generate_hatch_segments called hatch_fill_plan')

        monkeypatch.setattr(hatching, 'hatch_fill_plan', boom)
        segs = generate_hatch_segments(
            self.SQUARE, angle_deg=45, spacing_mm=2.0)
        assert segs

    def test_hatch_fill_plan_is_not_a_public_view_export(self):
        import inspect

        import kenforma.drawing.view as view_pkg
        from kenforma.drawing.backend import dxf, latex, pdf, svg

        assert 'hatch_fill_plan' not in view_pkg.__all__
        assert not hasattr(view_pkg, 'hatch_fill_plan')
        for module in (svg, pdf, latex, dxf):
            assert 'hatch_fill_plan' not in inspect.getsource(module), (
                f'{module.__name__} imported hatch_fill_plan; SVG/PDF '
                f'must keep calling generate_hatch_segments'
            )

    def test_reference_is_the_frozen_pre_4226_copy(self):
        """#4226 FU1: the reference is not head and not read from git."""
        import hashlib

        ref = _load_main_hatching()
        assert not hasattr(ref, 'hatch_fill_plan'), (
            'reference hatching already has hatch_fill_plan: it is head '
            '(origin/main after #4226), not the pre-#4226 copy'
        )
        path = Path(ref.__file__).resolve()
        assert path == _REPO / 'tests' / '_hatching_pre4226.py', path
        assert hashlib.sha256(path.read_bytes()).hexdigest() == PRE_4226_SHA256

    def test_generate_hatch_segments_matches_main(self):
        """The helper adds no hatch rule: strokes equal the pre-#4226 copy."""
        main = _load_main_hatching()
        hx, hy = math.cos(math.radians(45)), math.sin(math.radians(45))
        px, py = -hy, hx
        half_w, half_l = 0.5, 12.0
        bar = []
        for s_along, s_perp in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            bar.append((
                s_along * half_l * hx + s_perp * half_w * px,
                s_along * half_l * hy + s_perp * half_w * py,
            ))
        cases = (
            (self.SQUARE, (), 45.0, 2.0),
            (bar, (), 45.0, 2.0),
        )
        for poly, holes, angle, spacing in cases:
            head = generate_hatch_segments(
                poly, holes=holes, angle_deg=angle, spacing_mm=spacing)
            stock = main.generate_hatch_segments(
                poly, holes=holes, angle_deg=angle, spacing_mm=spacing)
            assert head == stock, (
                f'stroke hatch diverged from the pre-#4226 copy on {len(poly)}-gon'
            )
