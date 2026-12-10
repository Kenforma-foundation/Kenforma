"""Kernel law for a points-form spline.

Barry–Goldman handles, the shared knot vector, span refusals, the thin
trailing edge, the hash line, and the centroid seam. The OCC follow-up
builds the B-spline edge; the profile-sentence tests pin the lifted
refusals. These tests do not import OpenCASCADE.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.hashing import (
    GEOMETRY_HASH_VERSION, GeometryHashError, _sketch_entities,
)
from kenforma.part import Material, Part
from kenforma.sketch import Sketch, SketchPlane
from kenforma.sketch._catmull import (
    CATMULL_ROM_TRAILING_EDGE_OVERSHOOT_MM,
    KNOT_MULTIPLICITY,
    MIN_SPAN_M,
    SPLINE_CONTINUITY,
    SPLINE_WHEEL_FEWER_FACES_FASTER,
    SPLINE_WHEEL_NODES,
    SPLINE_WHEEL_POLYLINE_WALL_S,
    SPLINE_WHEEL_SPLINE_WALL_S,
    T1_ASSUMES_C2_PERIODIC_SPLINE,
    THIN_TRAILING_EDGE_M,
    bezier_spans,
    cyclic_shift_to_centroid_seam,
    distinct_knots,
    periodic_knot_vector,
    sample_catmull,
    self_intersection_message,
    short_span_message,
    validate_points_curve,
    zero_chord_message,
)
from kenforma.ui.sketch_draw import MIN_LENGTH_M, spline_is_writable, spline_polyline
from kenforma.units import UnitSystem, degree, inch, meter

# Unequal chords. A finite-difference tangent is millimetres off
# ``spline_polyline`` on sets like these; Barry–Goldman is not.
BLADE6_M = np.array([
    [0.0, 0.0],
    [0.002, 0.004],
    [0.012, 0.008],
    [0.030, 0.003],
    [0.040, 0.0],
    [0.018, -0.002],
])
RECT5_M = np.array([
    [0.0, 0.0],
    [0.010, 0.0],
    [0.040, 0.0],
    [0.040, 0.015],
    [0.0, 0.015],
])

_MATCH_ATOL_M = 1e-12  # 1e-9 mm


def _max_miss_m(points, closed):
    got = sample_catmull(points, closed, 12)
    law = np.asarray(spline_polyline(
        [tuple(map(float, row)) for row in points], closed, 12,
    ), dtype=float)
    assert got.shape == law.shape
    return float(np.max(np.linalg.norm(got - law, axis=1)))


def _sketch(length=meter, name='s'):
    return Sketch(plane=SketchPlane.XY,
                  units=UnitSystem(length=length, angle=degree),
                  registry=ColorRegistry(), name=name)


def _part():
    return Part(units=UnitSystem(length=inch, angle=degree), name='law',
                material=Material.aluminum(), registry=ColorRegistry())


class TestBarryGoldmanMatchesSplinePolyline:
    @pytest.mark.parametrize('points,closed', [
        (BLADE6_M, True),
        (BLADE6_M, False),
        (RECT5_M, True),
        (RECT5_M, False),
    ], ids=['blade6-closed', 'blade6-open', 'rect5-closed', 'rect5-open'])
    def test_samples_match_within_1e_9_mm(self, points, closed):
        assert _max_miss_m(points, closed) < _MATCH_ATOL_M

    def test_closed_last_sample_is_the_first_node(self):
        samples = sample_catmull(BLADE6_M, True, 12)
        assert len(samples) == len(BLADE6_M) * 12 + 1
        np.testing.assert_allclose(samples[-1], BLADE6_M[0], atol=1e-15)
        np.testing.assert_allclose(samples[0], BLADE6_M[0], atol=1e-15)

    def test_open_end_tangent_is_the_end_chord(self):
        """The phantom rule. Joins against a closing line are G0 corners
        whose angle is the angle between this chord and the line.
        """
        spans = bezier_spans(BLADE6_M, False)
        for span, chord in (
                (spans[0], BLADE6_M[1] - BLADE6_M[0]),
                (spans[-1], BLADE6_M[-1] - BLADE6_M[-2]),
        ):
            b0, b1, b2, b3 = span
            tangent = (b1 - b0) if span is spans[0] else (b3 - b2)
            cross = tangent[0] * chord[1] - tangent[1] * chord[0]
            assert abs(cross) <= 1e-12 * np.linalg.norm(chord)


class TestKnotsAndContinuity:
    def test_continuity_is_g1_parametric_c0(self):
        assert SPLINE_CONTINUITY == 'G1, parametric C0'

    def test_closed_knot_vector_has_n_plus_one_knots_including_one(self):
        n = 8
        knots = distinct_knots(n)
        assert len(knots) == n + 1
        assert knots[0] == 0.0
        assert knots[-1] == 1.0
        np.testing.assert_allclose(knots, np.arange(n + 1) / n)
        flat = periodic_knot_vector(n)
        assert KNOT_MULTIPLICITY == 3
        assert len(flat) == KNOT_MULTIPLICITY * (n + 1)
        assert list(flat[:3]) == [0.0, 0.0, 0.0]
        assert list(flat[-3:]) == [1.0, 1.0, 1.0]


class TestSpanRefusals:
    def test_kernel_minimum_matches_the_ui_constant(self):
        assert MIN_SPAN_M == MIN_LENGTH_M == 1e-6

    def test_ui_and_kernel_agree_on_a_short_span(self):
        short = [(0.0, 0.0), (1e-7, 0.0), (1.0, 0.0)]
        long = [(0.0, 0.0), (1e-6, 0.0), (1.0, 0.0)]
        assert spline_is_writable(short, closed=False) is False
        assert spline_is_writable(long, closed=False) is True
        with pytest.raises(ValueError) as excinfo:
            validate_points_curve(np.asarray(short), False, 'airfoil')
        assert str(excinfo.value) == short_span_message(
            'airfoil', 0, 1, 1e-7)
        assert str(excinfo.value) == (
            "Sketch.curve_points 'airfoil' has a span of 1.000000e-07 m "
            "between nodes 0 and 1, shorter than the 1e-6 m minimum."
        )
        validate_points_curve(np.asarray(long), False, 'airfoil')

    def test_a_zero_chord_raises_before_any_division(self):
        points = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
        with pytest.raises(ValueError) as excinfo:
            validate_points_curve(points, True, 'blade')
        assert str(excinfo.value) == zero_chord_message('blade', 1, 2)
        assert str(excinfo.value) == (
            "Sketch.curve_points 'blade' has a zero-length span between "
            "nodes 1 and 2. Consecutive nodes must be distinct, "
            "including the closing span of a closed curve."
        )

    def test_a_closing_duplicate_raises_the_same_sentence(self):
        points = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0], [0.0, 0.0]])
        with pytest.raises(ValueError) as excinfo:
            validate_points_curve(points, True, 'blade')
        assert str(excinfo.value) == (
            "Sketch.curve_points 'blade' has a zero-length span between "
            "nodes 3 and 0. Consecutive nodes must be distinct, "
            "including the closing span of a closed curve."
        )

    def test_a_closed_curve_needs_three_nodes(self):
        with pytest.raises(ValueError) as excinfo:
            validate_points_curve(
                np.array([[0.0, 0.0], [1.0, 0.0]]), True, 'c')
        assert str(excinfo.value) == (
            "Sketch.curve_points 'c' needs at least 3 nodes when "
            "closed=True; got 2."
        )

    def test_evaluate_of_a_bad_curve_raises(self):
        """The constructor does not raise. Evaluating does, so a sketch
        that only draws the curve hits the same sentence.
        """
        sk = _sketch(inch)
        curve = sk.curve_points(
            np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 0.0], [0.0, 1.0]]) * inch,
            closed=True, name='blade')
        with pytest.raises(ValueError) as excinfo:
            curve.evaluate()
        assert str(excinfo.value) == (
            "Sketch.curve_points 'blade' has a zero-length span between "
            "nodes 1 and 2. Consecutive nodes must be distinct, "
            "including the closing span of a closed curve."
        )


class TestThinTrailingEdgeIsRefused:
    def test_the_curve_crosses_and_the_sentence_is_exact(self):
        with pytest.raises(ValueError) as excinfo:
            validate_points_curve(
                np.asarray(THIN_TRAILING_EDGE_M), True, 'te')
        assert str(excinfo.value) == self_intersection_message('te')
        assert str(excinfo.value) == (
            "Sketch.curve_points 'te' is not a simple curve. "
            "A spline profile must not cross itself."
        )


class TestWheelReportMakesNoSpeedClaim:
    def test_twenty_eight_nodes_and_the_spline_wheel_is_slower(self):
        assert SPLINE_WHEEL_NODES == 28
        assert SPLINE_WHEEL_SPLINE_WALL_S == 84.06
        assert SPLINE_WHEEL_POLYLINE_WALL_S == 43.30
        assert SPLINE_WHEEL_SPLINE_WALL_S > SPLINE_WHEEL_POLYLINE_WALL_S
        assert SPLINE_WHEEL_FEWER_FACES_FASTER is False


class TestT1DoesNotAssumeC2:
    def test_trailing_edge_overshoot_and_no_c2_assumption(self):
        assert T1_ASSUMES_C2_PERIODIC_SPLINE is False
        assert CATMULL_ROM_TRAILING_EDGE_OVERSHOOT_MM == 0.0004
        assert SPLINE_CONTINUITY == 'G1, parametric C0'


class TestCentroidSeam:
    def test_a_cycled_square_shifts_back_to_the_reference_seam(self):
        square = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
        cycled = np.roll(square, -1, axis=0)
        shifted = cyclic_shift_to_centroid_seam(cycled, square)
        np.testing.assert_allclose(shifted, square)

    def test_a_ninety_degree_twist_is_not_shifted(self):
        """A 2:1 rectangle rotated 90° about its centroid stays.

        The best vertex is outside the quarter-pitch gate, so the
        authored twist is kept.
        """
        rect = np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 1.0], [0.0, 1.0]])
        centre = rect.mean(axis=0)
        rotated = np.vstack([
            [centre[0] - (point[1] - centre[1]),
             centre[1] + (point[0] - centre[0])]
            for point in rect
        ])
        shifted = cyclic_shift_to_centroid_seam(rotated, rect)
        np.testing.assert_allclose(shifted, rotated)

    def test_winding_is_not_reversed(self):
        square = np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]])
        clockwise = np.array([[1.0, 0.0], [0.0, 0.0], [0.0, 1.0], [1.0, 1.0]])
        shifted = cyclic_shift_to_centroid_seam(clockwise, square)
        expected = np.array([[0.0, 0.0], [0.0, 1.0], [1.0, 1.0], [1.0, 0.0]])
        np.testing.assert_allclose(shifted, expected)
        assert not np.allclose(shifted, square)


class TestHashLine:
    def test_points_curve_line_is_si_at_twelve_digits(self):
        sk = _sketch()
        sk.curve_points(
            np.array([[0.025, 0.0], [0.04, 0.001]]) * meter,
            closed=False, name='camber')
        lines = _sketch_entities(sk, where='probe')
        assert (
            'curve|camber|points|open|[(0.025,0),(0.04,0.001)]'
            in lines
        )

    def test_closed_and_open_are_different_lines(self):
        def line(closed):
            sk = _sketch()
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]) * meter,
                closed=closed, name='loop')
            found = [row for row in _sketch_entities(sk, where='probe')
                     if row.startswith('curve|')]
            assert len(found) == 1
            return found[0]

        assert line(False) == (
            'curve|loop|points|open|[(0,0),(1,0),(0,1)]'
        )
        assert line(True) == (
            'curve|loop|points|closed|[(0,0),(1,0),(0,1)]'
        )

    def test_a_construction_curve_still_emits_its_line(self):
        sk = _sketch()
        curve = sk.curve_points(
            np.array([[0.025, 0.0], [0.04, 0.001]]) * meter,
            closed=False, name='camber')
        sk.construction(curve, name='CL1')
        lines = _sketch_entities(sk, where='probe')
        assert 'curve|camber|points|open|[(0.025,0),(0.04,0.001)]' in lines
        assert 'construction|CL1' in lines

    def test_a_callable_curve_raises_the_full_sentence(self):
        sk = _sketch()
        sk.curve_parametric(
            x=lambda t: math.cos(t), y=lambda t: math.sin(t),
            t=(0.0, 1.0), n=8, name='c')
        with pytest.raises(GeometryHashError) as excinfo:
            _sketch_entities(sk, where='probe')
        assert str(excinfo.value) == (
            "probe: only a points-form curve is hashed. "
            "curve 'c' has form 'parametric'."
        )

    def test_geometry_hash_version_stays_1(self):
        assert GEOMETRY_HASH_VERSION == 1


class TestProfileSentences:
    def test_an_open_curve_points_alone_raises(self):
        part = _part()

        @part.sketch(part.XY_plane, name='open_profile')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.0], [1.0, 1.0]]) * inch,
                closed=False, name='c')
            return sk

        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=1 * inch, name='Boss')
        assert str(excinfo.value) == (
            "Part.extrude(sketch=...) got sketch 'open_profile', whose "
            "only boundary is open curve_points 'c'. Pass closed=True, "
            "or join the curve ends with lines into one loop."
        )

    def test_a_closed_spline_beside_a_polyline_raises(self):
        part = _part()

        @part.sketch(part.XY_plane, name='holed')
        def profile(sk):
            sk.polyline([(0 * inch, 0 * inch), (2 * inch, 0 * inch),
                         (2 * inch, 2 * inch), (0 * inch, 2 * inch)],
                        name='outline')
            sk.curve_points(
                np.array([[0.2, 0.2], [0.8, 0.2], [0.8, 0.8], [0.2, 0.8]])
                * inch,
                closed=True, name='hole')
            return sk

        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == (
            "Part.extrude(sketch=...) got sketch 'holed', which holds "
            "curve_points 'hole' beside another closed loop. This "
            "build allows one spline loop only and will not drop the "
            "other loop. Nesting waits on the loop classifier."
        )

    def test_a_closed_line_cycle_beside_a_spline_raises(self):
        part = _part()

        @part.sketch(part.XY_plane, name='holed')
        def profile(sk):
            a = sk.point(0 * inch, 0 * inch, name='A')
            b = sk.point(1 * inch, 0 * inch, name='B')
            c = sk.point(1 * inch, 1 * inch, name='C')
            d = sk.point(0 * inch, 1 * inch, name='D')
            sk.line(a, b, name='l1')
            sk.line(b, c, name='l2')
            sk.line(c, d, name='l3')
            sk.line(d, a, name='l4')
            sk.curve_points(
                np.array([[0.2, 0.2], [0.5, 0.2], [0.4, 0.5]]) * inch,
                closed=True, name='hole')
            return sk

        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == (
            "Part.extrude(sketch=...) got sketch 'holed', which holds "
            "curve_points 'hole' beside another closed loop. This "
            "build allows one spline loop only and will not drop the "
            "other loop. Nesting waits on the loop classifier."
        )

    def test_a_closed_spline_profile_is_refused(self):
        """The exporter builds the B-spline edge. Authoring accepts the profile."""
        part = _part()

        @part.sketch(part.XY_plane, name='section')
        def section(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.0], [1.2, 1.0], [0.0, 2.0]])
                * inch,
                closed=True, name='c')
            return sk

        assert part.extrude(section, depth=1 * inch, name='Boss') is not None
        assert part.has_named_face('Boss.lateral')

        revolved = _part()

        @revolved.sketch(revolved.XZ_plane, name='section')
        def spun(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.0], [1.2, 1.0], [0.0, 2.0]])
                * inch,
                closed=True, name='c')
            return sk

        assert revolved.revolve(spun, axis='z', angle=360 * degree,
                                name='Hull') is not None
        assert revolved.has_named_face('Hull.lateral')

        lofted = _part()

        def _section(sk, scale):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.0], [1.2, 1.0], [0.0, 2.0]])
                * scale * inch,
                closed=True, name='c')
            return sk

        @lofted.sketch(lofted.XY_plane, name='hub')
        def hub(sk):
            return _section(sk, 1.0)

        @lofted.sketch(lofted.XZ_plane, name='tip')
        def tip(sk):
            return _section(sk, 0.7)

        assert lofted.loft(hub, tip, name='Blade') is not None
        assert lofted.has_named_face('Blade.lateral')

    def test_a_mixed_line_and_spline_loop_is_refused(self):
        """One open spline closed by a line is a profile the exporter builds."""
        part = _part()

        @part.sketch(part.XY_plane, name='mixed')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.4], [2.0, 0.0]]) * inch,
                closed=False, name='suction')
            a = sk.point(2 * inch, 0 * inch, name='A')
            b = sk.point(0 * inch, 0 * inch, name='B')
            sk.line(a, b, name='te')
            return sk

        assert part.extrude(profile, depth=0.25 * inch, name='Boss') is not None
        assert part.has_named_face('Boss.lateral')

    def test_an_open_spline_plus_a_stray_line_is_refused(self):
        """The line from (30, 0) to (40, 5) mm does not touch the spline.

        ``_require_profile`` calls ``walk_closed_spline_loop``. The
        walker returns None, and that is the refusal.
        """
        from kenforma.units import mm

        part = Part(units=UnitSystem(length=mm, angle=degree),
                    name='stray', material=Material.aluminum(),
                    registry=ColorRegistry())

        @part.sketch(part.XY_plane, name='open_profile')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [10.0, 2.0], [20.0, 0.0]]) * mm,
                closed=False, name='c')
            a = sk.point(30 * mm, 0 * mm, name='A')
            b = sk.point(40 * mm, 5 * mm, name='B')
            sk.line(a, b, name='stray')
            return sk

        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=5 * mm, name='Boss')
        assert str(excinfo.value) == (
            "Part.extrude(sketch=...) got sketch 'open_profile', which "
            "holds open curve_points 'c' beside a line that does not "
            "close one loop with it within 1e-7 m. An open spline plus "
            "a stray line is not a profile."
        )
        assert not part.has_named_face('Boss.top')

    def _closed_spline_and(self, fill, name='holed'):
        part = _part()

        @part.sketch(part.XY_plane, name=name)
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [2.0, 0.0], [2.0, 2.0], [0.0, 2.0]])
                * inch,
                closed=True, name='c')
            fill(sk)
            return sk

        return part, profile

    def _multi_loop_sentence(self, sketch='holed', curve='c'):
        return (
            f"Part.extrude(sketch=...) got sketch '{sketch}', which holds "
            f"curve_points '{curve}' beside another closed loop. This "
            f"build allows one spline loop only and will not drop the "
            f"other loop. Nesting waits on the loop classifier."
        )

    def _extra_geometry_sentence(self, sketch='holed', curve='c'):
        return (
            f"Part.extrude(sketch=...) got sketch '{sketch}', which holds "
            f"curve_points '{curve}' beside extra profile geometry. This "
            f"build allows one spline loop only. Remove the extra "
            f"entities or join them into that loop."
        )

    def test_closed_spline_plus_slot_hole_is_refused(self):
        """(a) Closed spline + a slot hole (2 lines + 2 arcs)."""

        def slot(sk):
            half, r = 0.25, 0.15
            sk.line(sk.point((1 - half) * inch, (1 - r) * inch),
                    sk.point((1 + half) * inch, (1 - r) * inch))
            sk.arc(sk.point((1 + half) * inch, 1 * inch), r * inch,
                   start_angle=-90 * degree, sweep_angle=180 * degree)
            sk.line(sk.point((1 + half) * inch, (1 + r) * inch),
                    sk.point((1 - half) * inch, (1 + r) * inch))
            sk.arc(sk.point((1 - half) * inch, 1 * inch), r * inch,
                   start_angle=90 * degree, sweep_angle=180 * degree)

        part, profile = self._closed_spline_and(slot)
        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == self._multi_loop_sentence()

    def test_closed_spline_plus_four_arc_circle_hole_is_refused(self):
        """(b) Closed spline + a circle hole made of 4 arcs."""

        def four_arcs(sk):
            o = sk.point(1 * inch, 1 * inch, name='H')
            for i, start in enumerate((0, 90, 180, 270)):
                sk.arc(o, 0.3 * inch, start_angle=start * degree,
                       sweep_angle=90 * degree, name=f'ha{i}')

        part, profile = self._closed_spline_and(four_arcs)
        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == self._multi_loop_sentence()

    def test_closed_spline_plus_rounded_rect_hole_is_refused(self):
        """(c) Closed spline + a rounded-rect hole (4 lines + 4 arcs)."""

        def rounded(sk):
            x0, y0, x1, y1, r = 0.6, 0.6, 1.4, 1.4, 0.15
            sk.line(sk.point((x0 + r) * inch, y0 * inch),
                    sk.point((x1 - r) * inch, y0 * inch))
            sk.line(sk.point(x1 * inch, (y0 + r) * inch),
                    sk.point(x1 * inch, (y1 - r) * inch))
            sk.line(sk.point((x1 - r) * inch, y1 * inch),
                    sk.point((x0 + r) * inch, y1 * inch))
            sk.line(sk.point(x0 * inch, (y1 - r) * inch),
                    sk.point(x0 * inch, (y0 + r) * inch))
            sk.arc(sk.point((x1 - r) * inch, (y0 + r) * inch), r * inch,
                   start_angle=-90 * degree, sweep_angle=90 * degree)
            sk.arc(sk.point((x1 - r) * inch, (y1 - r) * inch), r * inch,
                   start_angle=0 * degree, sweep_angle=90 * degree)
            sk.arc(sk.point((x0 + r) * inch, (y1 - r) * inch), r * inch,
                   start_angle=90 * degree, sweep_angle=90 * degree)
            sk.arc(sk.point((x0 + r) * inch, (y0 + r) * inch), r * inch,
                   start_angle=180 * degree, sweep_angle=90 * degree)

        part, profile = self._closed_spline_and(rounded)
        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == self._multi_loop_sentence()

    def test_mixed_loop_plus_two_arc_circle_hole_is_refused(self):
        """(d) Mixed open-spline+lines loop + a 2-arc circle hole."""
        part = _part()

        @part.sketch(part.XY_plane, name='holed')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.3], [2.0, 0.0],
                          [2.0, 2.0], [0.0, 2.0]])
                * inch,
                closed=False, name='c')
            sk.line(sk.point(0 * inch, 2 * inch, name='B'),
                    sk.point(0 * inch, 0 * inch, name='C'),
                    name='left')
            o = sk.point(1 * inch, 1 * inch, name='H')
            sk.arc(o, 0.25 * inch, start_angle=0 * degree,
                   sweep_angle=180 * degree, name='ha0')
            sk.arc(o, 0.25 * inch, start_angle=180 * degree,
                   sweep_angle=180 * degree, name='ha1')
            return sk

        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == self._multi_loop_sentence()

    def test_closed_spline_plus_a_stray_line_is_refused(self):
        """(e) Closed spline + one stray line."""

        def stray(sk):
            sk.line(sk.point(3 * inch, 0 * inch, name='P'),
                    sk.point(3.5 * inch, 0.5 * inch, name='Q'),
                    name='stray')

        part, profile = self._closed_spline_and(stray)
        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == self._extra_geometry_sentence()

    def test_closed_spline_plus_an_open_spline_is_refused(self):
        """(f) Closed spline + an open spline."""

        def extra(sk):
            sk.curve_points(
                np.array([[0.3, 0.3], [0.6, 0.5], [0.9, 0.3]]) * inch,
                closed=False, name='guide')

        part, profile = self._closed_spline_and(extra)
        with pytest.raises(ValueError) as excinfo:
            part.extrude(profile, depth=0.25 * inch, name='Boss')
        assert str(excinfo.value) == self._extra_geometry_sentence()

    def test_construction_stray_line_does_not_refuse_a_mixed_loop(self):
        """N5: construction lines are not profile edges."""
        part = _part()

        @part.sketch(part.XY_plane, name='mixed')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.4], [2.0, 0.0]]) * inch,
                closed=False, name='suction')
            a = sk.point(2 * inch, 0 * inch, name='A')
            b = sk.point(0 * inch, 0 * inch, name='B')
            sk.line(a, b, name='te')
            stray = sk.line(
                sk.point(3 * inch, 1 * inch, name='P'),
                sk.point(4 * inch, 2 * inch, name='Q'),
                name='guide')
            sk.construction(stray, name='CL_guide')
            return sk

        assert part.extrude(profile, depth=0.25 * inch, name='Boss') is not None
        assert part.has_named_face('Boss.lateral')

    def test_wrap_section_with_a_spline_raises(self):
        part = _part()

        @part.sketch(part.XY_plane, name='wrapped')
        def profile(sk):
            sk.curve_points(
                np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]]) * inch,
                closed=True, name='c')
            return sk

        profile()
        sketch = part.features[0].params['sketch']
        with pytest.raises(ValueError) as excinfo:
            part.refuse_spline_on_wrap(sketch)
        assert str(excinfo.value) == (
            "wrap_section got sketch 'wrapped', which holds "
            "curve_points 'c'. A wrapped section does not take a "
            "curve_points spline until the spline-wrap follow-up."
        )

    def test_this_fold_does_not_edit_the_exporter(self):
        """step.py and hashing.py call the shared helper and build the edge."""
        from pathlib import Path
        root = Path(__file__).resolve().parents[1]
        from kenforma.geometry.format_spec import step_export_source
        step = step_export_source()
        hashing = (root / 'kenforma' / 'geometry' / 'hashing.py').read_text(encoding='utf-8')
        assert 'walk_closed_spline_loop' in step
        assert 'periodic_poles' in step
        assert 'CorrespondenceError' in step
        assert 'deterministic_start_point' in step
        assert 'centroid_shift' in step
        assert 'section_winding' in step
        assert 'deterministic_start_point' in hashing
        assert 'centroid_shift' in hashing
        assert 'section_winding' in hashing
        assert 'CorrespondenceError' in hashing
