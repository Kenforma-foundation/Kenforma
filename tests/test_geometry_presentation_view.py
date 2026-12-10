"""
tests/test_geometry_presentation_view.py
========================================
First 3D presentation-viewer slice — drawable callouts from
``PresentationPlacement``.

#721 pinned the annotation plane and text point. This file pins the
*viewer consume*: a leader from the face to the text, an optional
span for a two-face location, an ASCII label, and SI metres at the
overlay boundary so a 10 mm offset cannot be painted as 10 metres.

What this file is not
---------------------
A STEP writer (``test_step_presentation_pmi``). Binary DWG /
ODA. DualBrep / CADFS. Full D7.

Pure Python: ``named_face_frame`` is a feature-tree prediction.
"""

from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.dimension import DimensionKind
from kenforma.geometry.presentation import (
    TEXT_OFFSET_MM,
    in_plane_x,
    placement_for_dimension,
    placement_for_faces,
)
from kenforma.geometry.presentation_view import (
    ANGULAR_DEGREE_SUFFIX,
    ARROWHEAD_HALF_WIDTH_MM,
    ARROWHEAD_LENGTH_MM,
    CIRCULAR_DIAMETER_PREFIX,
    CIRCULAR_RADIUS_PREFIX,
    SPHERICAL_DIAMETER_PREFIX,
    SPHERICAL_RADIUS_PREFIX,
    CONTROLLED_RADIUS_PREFIX,
    SQUARE_PREFIX,
    DEPTH_PREFIX,
    COUNTERBORE_PREFIX,
    COUNTERSINK_PREFIX,
    SPOTFACE_PREFIX,
    TAPER_PREFIX,
    SLOPE_PREFIX,
    CHAMFER_NOTE,
    THRU_NOTE,
    TYPICAL_NOTE,
    EQUALLY_SPACED_NOTE,
    CONTINUOUS_FEATURE_NOTE,
    CONTINUOUS_FEATURE_LETTERS,
    BETWEEN_NOTE,
    BETWEEN_EXTREMITY_SEP,
    between_extremities_note,
    is_between_extremities,
    ALL_AROUND_NOTE,
    ALL_OVER_NOTE,
    ENVELOPE_NOTE,
    FREE_STATE_NOTE,
    PROJECTED_NOTE,
    INDEPENDENCY_NOTE,
    TANGENT_PLANE_NOTE,
    UNEQUALLY_DISPOSED_NOTE,
    TRANSLATION_NOTE,
    DERIVED_NOTE,
    UNIT_BASIS_NOTE,
    AVERAGE_NOTE,
    MMC_NOTE,
    LMC_NOTE,
    ORDINATE_LEADER_MM,
    BASELINE_BASE_OFFSET_MM,
    BASELINE_LEVEL_STEP_MM,
    BASELINE_TEXT_GAP_MM,
    CHAIN_BASE_OFFSET_MM,
    CHAIN_TEXT_GAP_MM,
    BASIC_BOX_PAD_X_MM,
    BASIC_BOX_PAD_Y_MM,
    ORIGIN_CIRCLE_DIAMETER_MM,
    LEADER_ELBOW_LANDING_MM,
    LEADER_ELBOW_CIRCLE_DIAMETER_MM,
    LEADER_ELBOW_DOUBLE_OUTER_DIAMETER_MM,
    LEADER_ELBOW_DOUBLE_INNER_DIAMETER_MM,
    REFERENCE_PAREN_PAD_X_MM,
    REFERENCE_PAREN_PAD_Y_MM,
    REFERENCE_PAREN_SWEEP_DEG,
    LIMIT_STACK_PAD_X_MM,
    NOT_TO_SCALE_PAD_X_MM,
    NOT_TO_SCALE_GAP_MM,
    DATUM_BOX_SIZE_MM,
    DATUM_TRIANGLE_HEIGHT_MM,
    DATUM_TRIANGLE_SIDE_MM,
    EXTENSION_GAP_MM,
    EXTENSION_OVERSHOOT_MM,
    KIND_DATUM,
    KIND_DATUM_TARGET,
    KIND_DIMENSION,
    KIND_TOLERANCE,
    PLUS_MINUS_HEIGHT_MM,
    PLUS_MINUS_OFFSET_MM,
    ROLE_ARC,
    ROLE_BASIC_BOX,
    ROLE_ORIGIN,
    ROLE_REFERENCE,
    ROLE_LIMIT,
    ROLE_NOT_TO_SCALE,
    ROLE_STATISTICAL,
    ROLE_ARC_LENGTH,
    ROLE_LEADER_ELBOW,
    ROLE_CONTINUOUS_FEATURE,
    ROLE_LEADER_ELBOW_DOUBLE,
    ROLE_DATUM,
    ROLE_DATUM_BOX,
    ROLE_DATUM_TARGET,
    ROLE_MOVABLE_DATUM_TARGET,
    ROLE_EXTENSION,
    ROLE_FCF,
    ROLE_LEADER,
    ROLE_PLUS_MINUS,
    ROLE_SPAN,
    PresentationCallout,
    arrowhead_mm,
    arrows_from_callout,
    callout_from_record,
    callouts_from_drawing,
    callouts_from_part,
    callouts_from_placements,
    callouts_from_run,
    angular_arc_from_callout,
    angular_ends_mm,
    angular_vertex_mm,
    circular_leader_from_callout,
    circular_rim_mm,
    datum_box_from_callout,
    datum_box_mm,
    datum_target_center_mm,
    datum_target_circle_mm,
    datum_target_from_callout,
    datum_target_x_mm,
    datum_triangle_from_callout,
    datum_triangle_mm,
    DATUM_TARGET_DIAMETER_MM,
    DATUM_TARGET_GAP_MM,
    DATUM_TARGET_X_ARM_MM,
    is_datum_target,
    is_datum_target_point,
    is_movable_datum_target,
    movable_datum_target_base_mm,
    movable_datum_target_from_callout,
    world_datum_target,
    world_movable_datum_target,
    MOVABLE_DATUM_TARGET_GAP_MM,
    dimension_line_from_callout,
    drawn_text_point_mm,
    is_angular_arc,
    is_angular_kind,
    is_circular_leader,
    is_hole_callout,
    is_narrow_span,
    is_through_line_diameter,
    is_ordinate,
    ordinate_ends_mm,
    ordinate_leader_from_callout,
    assign_baseline_levels,
    baseline_ends_mm,
    baseline_offset_mm,
    baseline_span_from_callout,
    is_baseline,
    assign_chain_alignment,
    chain_ends_mm,
    chain_offset_mm,
    chain_span_from_callout,
    is_chain,
    basic_box_from_callout,
    basic_box_mm,
    is_basic,
    world_basic_box,
    is_origin,
    origin_center_mm,
    origin_circle_from_callout,
    origin_circle_mm,
    world_origin_circle,
    is_reference,
    reference_parens_from_callout,
    reference_parens_mm,
    world_reference_parens,
    is_limit,
    limit_stack_from_callout,
    limit_stack_mm,
    world_limit_stack,
    is_not_to_scale,
    not_to_scale_underline_from_callout,
    not_to_scale_underline_mm,
    world_not_to_scale_underline,
    is_maximum,
    is_minimum,
    is_single_limit,
    is_repetitive,
    repetitive_prefix,
    REPETITIVE_TIMES,
    is_statistical,
    statistical_hexagon_from_callout,
    statistical_hexagon_mm,
    world_statistical_hexagon,
    STATISTICAL_LETTERS,
    STATISTICAL_SUFFIX,
    is_arc_length,
    arc_length_mark_from_callout,
    arc_length_mark_mm,
    world_arc_length_mark,
    is_spherical,
    is_controlled_radius,
    is_square,
    is_depth,
    is_counterbore,
    is_countersink,
    is_spotface,
    is_taper,
    is_slope,
    is_chamfer,
    is_thru,
    is_typical,
    is_equally_spaced,
    is_continuous_feature,
    continuous_feature_hexagon_from_callout,
    continuous_feature_hexagon_mm,
    world_continuous_feature_hexagon,
    is_between,
    is_all_around,
    is_all_over,
    is_envelope,
    is_free_state,
    is_projected,
    is_independency,
    is_tangent_plane,
    is_unequally_disposed,
    is_translation,
    is_derived,
    is_unit_basis,
    is_average,
    is_mmc,
    is_lmc,
    is_diametral,
    is_arrows_outside,
    uses_arrows_outside,
    is_leader_elbow,
    is_leader_elbow_double,
    leader_elbow_mm,
    leader_elbow_double_mm,
    leader_elbow_circle_from_callout,
    leader_elbow_circle_mm,
    leader_elbow_double_circle_mm,
    leader_elbow_double_from_callout,
    world_leader_elbow_circle,
    world_leader_elbow_double,
    through_line_ends_mm,
    through_line_from_callout,
    extension_mm,
    extensions_from_callout,
    fcf_box_mm,
    fcf_from_callout,
    fcf_layout_of,
    fcf_strokes_mm,
    is_composite,
    offset_span_from_callout,
    offset_span_from_points,
    offset_span_mm,
    plus_minus_from_callout,
    plus_minus_mm,
    value_leader_from_callout,
    world_arrows,
    world_datum_box,
    world_datums,
    world_extensions,
    world_fcf,
    world_label,
    world_offset_span,
    world_plus_minus,
    world_strokes,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def _plate(name='view_plate') -> Part:
    part = Part(name=name, units=UnitSystem('mm', 'degree'),
                material=Material.steel(), registry=ColorRegistry())

    @part.sketch(part.XY_plane)
    def base(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(40.0 * mm, 0.0 * mm)
        C = sk.point(40.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 40.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(base, depth=5.0 * mm, name='Boss1')
    return part


def _plate_with_hole() -> Part:
    part = _plate('view_hole')
    part.hole(
        plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
        center=(20.0 * mm, 20.0 * mm),
        kind='simple',
        size='M8',
        through=True,
        name='Clearance',
    )
    return part


def _height(part=None) -> Part:
    part = part or _plate()
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
    return part


def _corner(part=None) -> Part:
    """90° at the origin edge — ``side_0`` (y=0) meets ``side_3`` (x=0)."""
    part = part or _plate()
    part.named_face('Boss1.side_0').dimension(
        DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3')
    return part


class TestAHeightDimension:
    def test_one_callout_on_the_top_face(self):
        part = _height()
        (callout,) = callouts_from_part(part)

        assert callout.kind == KIND_DIMENSION
        assert callout.face_id == 'Boss1.top–Boss1.bottom'
        assert 'LINEAR' in callout.label
        assert '5' in callout.label
        assert callout.origin[2] == pytest.approx(5.0)
        assert callout.origin[2] > 0.1, 'looks like metres'

    def test_text_sits_the_named_offset_in_the_plane(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        x_dir = in_plane_x(callout.normal)
        expected = (
            callout.origin[0] + TEXT_OFFSET_MM * x_dir[0],
            callout.origin[1] + TEXT_OFFSET_MM * x_dir[1],
            callout.origin[2] + TEXT_OFFSET_MM * x_dir[2],
        )
        assert callout.text_point == pytest.approx(expected)
        assert callout.text_point[1] == pytest.approx(
            callout.origin[1] + TEXT_OFFSET_MM)

    def test_the_leader_is_origin_to_text(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert callout.leader() == (callout.origin, callout.text_point)

    def test_the_span_is_top_to_bottom(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert callout.span() == (callout.origin, callout.point2)
        assert callout.point2[2] == pytest.approx(0.0)


class TestMetresAreForTheOverlay:
    def test_as_metres_divides_by_a_thousand(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        drawn = callout.as_metres()

        assert drawn.origin[2] == pytest.approx(0.005)
        assert drawn.text_point[1] == pytest.approx(
            callout.text_point[1] / 1000.0)
        # A forgotten conversion would put the text ~10 m from the face.
        assert abs(drawn.text_point[1] - drawn.origin[1]) < 0.05
        assert drawn.label == callout.label
        assert drawn.normal == callout.normal

    def test_world_strokes_are_metres(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        strokes = world_strokes(callout)
        leader = next(s for s in strokes if s.role == ROLE_LEADER
                      and s.start == pytest.approx(callout.as_metres().origin))
        spans = [s for s in strokes if s.role == ROLE_SPAN]

        assert math.dist(leader.start, leader.end) == pytest.approx(
            TEXT_OFFSET_MM / 1000.0)
        assert leader.start[2] == pytest.approx(0.005)
        # 5.000 is wider than the 5 mm height — two outer stubs.
        assert len(spans) == 2
        for span in spans:
            assert span.start[1] == pytest.approx(
                callout.as_metres().origin[1] + TEXT_OFFSET_MM / 1000.0)
            assert math.dist(span.start, span.end) == pytest.approx(
                ARROWHEAD_LENGTH_MM / 1000.0)
            assert math.dist(span.start, span.end) < 0.01

    def test_world_label_leaves_the_narrow_span(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        label = world_label(callout)

        assert label.text == callout.label
        assert is_narrow_span(callout)
        # Placement attach stays; the letters move past the stub.
        assert callout.text_point == pytest.approx(
            (callout.origin[0],
             callout.origin[1] + TEXT_OFFSET_MM,
             callout.origin[2]))
        assert label.point != pytest.approx(callout.as_metres().text_point)


class TestAToleranceUsesTheSamePlane:
    def test_flatness_on_the_top_is_the_top_plane(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        height = placement_for_faces(part, ('Boss1.top',))

        assert callout.kind == KIND_TOLERANCE
        assert callout.face_id == 'Boss1.top'
        assert 'FLATNESS' in callout.label
        assert callout.origin == pytest.approx(height.origin)
        assert callout.span() is None


class TestTolerancesComeBeforeDimensions:
    def test_order_matches_the_inspector(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _height()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        kinds = [c.kind for c in callouts_from_part(part)]
        assert kinds == [KIND_TOLERANCE, KIND_DIMENSION]


class TestACylinder:
    def test_text_sits_outside_the_radius(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        radial = math.dist(callout.origin, callout.text_point)

        assert radial == pytest.approx(4.5 + TEXT_OFFSET_MM)
        assert radial > 1.0, 'looks like metres'
        assert callout.kind == KIND_DIMENSION
        assert 'DIAMETRAL' in callout.label


class TestRefusals:
    def test_a_part_that_declares_nothing_lists_none(self):
        assert callouts_from_part(_plate()) == ()

    def test_none_is_empty(self):
        assert callouts_from_part(None) == ()
        assert callouts_from_drawing(None) == ()
        assert callouts_from_run() == ()

    def test_a_missing_placement_is_omitted(self):
        part = _height()
        assert callout_from_record(part.dimensions[0], None) is None
        assert callouts_from_placements([(part.dimensions[0], None)]) == ()

    def test_an_unpredictable_face_is_omitted_not_invented(self):
        assert placement_for_faces(_plate(), ('NoSuch.face',)) is None


class TestTheRunPrefersTheDrawing:
    def test_a_drawing_walks_the_same_placements(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))

        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        from_run = callouts_from_run(part=part, drawing=drawing)

        assert from_drawing == from_part
        assert from_run == from_drawing
        assert callouts_from_run(part=part) == from_part


class TestCalloutConstruction:
    def test_in_plane_x_matches_the_placement(self):
        part = _height()
        placement = placement_for_dimension(part, part.dimensions[0])
        callout = callout_from_record(part.dimensions[0], placement)
        assert callout.in_plane_x == pytest.approx(in_plane_x(placement.normal))

    def test_a_hand_built_callout_keeps_its_points(self):
        callout = PresentationCallout(
            kind=KIND_DIMENSION,
            label='LINEAR 5',
            face_id='Boss1.top',
            origin=(0.0, 20.0, 5.0),
            text_point=(0.0, 30.0, 5.0),
            normal=(0.0, 0.0, 1.0),
            in_plane_x=(0.0, 1.0, 0.0),
        )
        assert callout.leader()[1][1] == pytest.approx(30.0)
        assert callout.as_metres().origin == pytest.approx((0.0, 0.02, 0.005))


class TestAuthorPresentAt:
    """Author text rides the same viewer seam. Not full D7."""

    def test_the_leader_ends_at_the_author_text(self):
        part = _height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)

        assert callout.text_point == pytest.approx((35.0, 10.0, 15.0))
        assert callout.leader()[1] == pytest.approx((35.0, 10.0, 15.0))
        strokes = world_strokes(callout)
        assert strokes[0].end == pytest.approx((0.035, 0.010, 0.015))
        assert strokes[0].role == ROLE_LEADER
        assert any(s.role == ROLE_SPAN for s in strokes)
        # Face-attach stays at the author point; letters leave the span.
        assert world_label(callout).point != pytest.approx(
            (0.035, 0.010, 0.015))
        leader = next(a for a in arrows_from_callout(callout)
                      if a.role == ROLE_LEADER)
        assert leader.tip == pytest.approx(callout.origin)
        assert leader.tip != pytest.approx(callout.text_point)


class TestFilledArrows:
    """First filled 3D arrows / tessellated draughting. Not full D7."""

    def test_the_y14_2_triangle_matches_the_sheet(self):
        tip, a, b = arrowhead_mm(
            (0.0, 20.0, 5.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        assert tip == pytest.approx((0.0, 20.0, 5.0))
        # Base sits 3 mm along +Y; half-width 0.8 mm along −X
        # (normal +Z × inward +Y).
        assert a[1] == pytest.approx(20.0 + ARROWHEAD_LENGTH_MM)
        assert b[1] == pytest.approx(20.0 + ARROWHEAD_LENGTH_MM)
        width = math.dist(a, b)
        assert width == pytest.approx(2.0 * ARROWHEAD_HALF_WIDTH_MM)
        assert ARROWHEAD_LENGTH_MM == 3.0
        assert ARROWHEAD_HALF_WIDTH_MM == 0.8

    def test_a_zero_shaft_is_omitted_not_invented(self):
        assert arrowhead_mm((0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
                            (0.0, 0.0, 1.0)) is None

    def test_a_height_gets_a_leader_and_a_span_pair(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        arrows = arrows_from_callout(callout)
        roles = [a.role for a in arrows]
        assert roles.count(ROLE_LEADER) == 1
        assert roles.count(ROLE_SPAN) == 2
        leader = next(a for a in arrows if a.role == ROLE_LEADER)
        assert leader.tip == pytest.approx(callout.origin)
        span_tips = [a.tip for a in arrows if a.role == ROLE_SPAN]
        drawn = offset_span_mm(callout)
        assert drawn is not None
        assert any(tip == pytest.approx(drawn[0]) for tip in span_tips)
        assert any(tip == pytest.approx(drawn[1]) for tip in span_tips)
        # Tips left the features — that is the furniture this slice ships.
        assert all(tip != pytest.approx(callout.origin) for tip in span_tips)
        assert all(tip != pytest.approx(callout.point2) for tip in span_tips)

    def test_a_tolerance_gets_only_the_leader_head(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        arrows = arrows_from_callout(callout)
        assert len(arrows) == 1
        assert arrows[0].role == ROLE_LEADER
        assert arrows[0].tip == pytest.approx(callout.origin)

    def test_world_arrows_are_metres(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        drawn = world_arrows(callout)
        leader = next(a for a in drawn if a.role == ROLE_LEADER)
        assert leader.tip[2] == pytest.approx(0.005)
        length = math.dist(leader.tip, _mid(leader.base_a, leader.base_b))
        assert length == pytest.approx(ARROWHEAD_LENGTH_MM / 1000.0)
        # A forgotten conversion would paint a 3 m wedge.
        assert length < 0.01

    def test_the_triangle_sits_in_the_annotation_plane(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        leader = next(a for a in arrows_from_callout(callout)
                      if a.role == ROLE_LEADER)
        for vertex in leader.vertices():
            offset = (
                vertex[0] - callout.origin[0],
                vertex[1] - callout.origin[1],
                vertex[2] - callout.origin[2],
            )
            assert (offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]) == pytest.approx(0.0)


def _mid(a, b):
    return ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0, (a[2] + b[2]) / 2.0)


class TestPlusMinusGraphics:
    """Denser-sheet plus-minus band + 3D ± glyph. Not full D7."""

    def test_the_label_carries_the_bilateral_suffix(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)

        assert callout.plus_minus is part.dimensions[0].plus_minus
        assert '±0.100' in callout.label or '+/-0.100' in callout.label
        assert 'LINEAR' in callout.label
        assert '5' in callout.label

    def test_a_declaration_without_a_band_has_no_glyph(self):
        (callout,) = callouts_from_part(_height())
        assert callout.plus_minus is None
        assert plus_minus_from_callout(callout) == ()
        assert world_plus_minus(callout) == ()

    def test_the_glyph_is_three_strokes_in_the_plane(self):
        origin = (0.0, 20.0, 5.0)
        strokes = plus_minus_mm(origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        assert strokes is not None
        assert len(strokes) == 3
        plus_v, plus_h, minus_h = strokes
        assert math.dist(plus_v[0], plus_v[1]) == pytest.approx(
            PLUS_MINUS_HEIGHT_MM)
        assert plus_h[0][2] == pytest.approx(5.0)
        assert minus_h[0][1] < origin[1]
        assert plus_v[0][2] == pytest.approx(origin[2])

    def test_a_height_with_a_band_gets_the_glyph_off_the_text(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        strokes = plus_minus_from_callout(callout)
        assert len(strokes) == 3
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}
        centers = [
            _mid(s.start, s.end) for s in strokes
        ]
        plus_center = centers[0]
        drawn = drawn_text_point_mm(callout)
        offset = math.dist(drawn, plus_center)
        assert offset == pytest.approx(PLUS_MINUS_OFFSET_MM)
        # Glyph follows the relocated value; its strokes stay in the
        # annotation-plane axes through that point, not the face origin.
        for stroke in strokes:
            for point in (stroke.start, stroke.end):
                rel = (
                    point[0] - drawn[0],
                    point[1] - drawn[1],
                    point[2] - drawn[2],
                )
                assert (rel[0] * callout.normal[0]
                        + rel[1] * callout.normal[1]
                        + rel[2] * callout.normal[2]) == pytest.approx(0.0)

    def test_world_plus_minus_is_metres(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        drawn = world_plus_minus(callout)
        plus_v = drawn[0]
        height = math.dist(plus_v.start, plus_v.end)
        assert height == pytest.approx(PLUS_MINUS_HEIGHT_MM / 1000.0)
        # A forgotten conversion would paint a 3 m glyph.
        assert height < 0.01
        text_z = drawn_text_point_mm(callout)[2] / 1000.0
        assert plus_v.start[2] == pytest.approx(text_z, abs=0.01)
        assert abs(plus_v.start[2]) < 0.1


class TestDatumTriangles:
    """Remaining 3D draughting: Y14.5 datum triangle + boxed letter.

    Not full D7. FCF boxes and witness / extension lines ride
    their own callout kinds; a datum is neither.
    """

    def test_the_triangle_matches_the_sheet(self):
        from kenforma.drawing.annotation.datum_symbol import (
            DATUM_TRIANGLE_HEIGHT_MM as SHEET_HEIGHT,
            DATUM_TRIANGLE_SIDE_MM as SHEET_SIDE,
            DATUM_BOX_SIZE_MM as SHEET_BOX,
        )

        left, right, apex = datum_triangle_mm(
            (0.0, 20.0, 5.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0))
        assert math.dist(left, right) == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert math.dist(left, apex) == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert math.dist(right, apex) == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert apex[1] == pytest.approx(20.0 + DATUM_TRIANGLE_HEIGHT_MM)
        assert left[2] == pytest.approx(5.0)
        assert DATUM_TRIANGLE_SIDE_MM == SHEET_SIDE
        assert DATUM_TRIANGLE_HEIGHT_MM == pytest.approx(SHEET_HEIGHT)
        assert DATUM_BOX_SIZE_MM == SHEET_BOX

    def test_a_zero_outward_is_omitted_not_invented(self):
        assert datum_triangle_mm((0.0, 0.0, 0.0), (0.0, 0.0, 0.0),
                                 (0.0, 0.0, 1.0)) is None

    def test_a_declared_datum_is_a_callout(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)

        assert callout.kind == KIND_DATUM
        assert callout.face_id == 'Boss1.top'
        assert callout.label == 'A'
        assert callout.origin[2] == pytest.approx(5.0)
        assert callout.span() is None
        assert arrows_from_callout(callout) == ()

    def test_the_triangle_sits_on_the_face(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        (triangle,) = datum_triangle_from_callout(callout)
        assert triangle.role == ROLE_DATUM
        base_mid = _mid(triangle.base_a, triangle.base_b)
        assert base_mid == pytest.approx(callout.origin)
        assert math.dist(triangle.base_a, triangle.base_b) == pytest.approx(
            DATUM_TRIANGLE_SIDE_MM)
        for vertex in triangle.vertices():
            offset = (
                vertex[0] - callout.origin[0],
                vertex[1] - callout.origin[1],
                vertex[2] - callout.origin[2],
            )
            assert (offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]) == pytest.approx(0.0)

    def test_the_box_is_a_square_on_the_text(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        edges = datum_box_from_callout(callout)
        assert len(edges) == 4
        assert {s.role for s in edges} == {ROLE_DATUM_BOX}
        for stroke in edges:
            assert math.dist(stroke.start, stroke.end) == pytest.approx(
                DATUM_BOX_SIZE_MM)
        corners = [s.start for s in edges]
        center = (
            sum(p[0] for p in corners) / 4.0,
            sum(p[1] for p in corners) / 4.0,
            sum(p[2] for p in corners) / 4.0,
        )
        assert center == pytest.approx(callout.text_point)

    def test_the_box_helper_is_square(self):
        edges = datum_box_mm(
            (0.0, 20.0, 5.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0))
        assert edges is not None
        assert len(edges) == 4
        assert math.dist(edges[0][0], edges[0][1]) == pytest.approx(
            DATUM_BOX_SIZE_MM)

    def test_datums_come_before_tolerances_and_dimensions(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _height()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        kinds = [c.kind for c in callouts_from_part(part)]
        assert kinds == [KIND_DATUM, KIND_TOLERANCE, KIND_DIMENSION]

    def test_a_dimension_has_no_datum_furniture(self):
        (callout,) = callouts_from_part(_height())
        assert callout.kind == KIND_DIMENSION
        assert datum_triangle_from_callout(callout) == ()
        assert datum_box_from_callout(callout) == ()
        assert world_datums(callout) == ()
        assert world_datum_box(callout) == ()

    def test_world_datums_are_metres(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        (triangle,) = world_datums(callout)
        side = math.dist(triangle.base_a, triangle.base_b)
        assert side == pytest.approx(DATUM_TRIANGLE_SIDE_MM / 1000.0)
        # A forgotten conversion would paint a 3.5 m triangle.
        assert side < 0.01
        assert triangle.base_a[2] == pytest.approx(0.005)
        assert triangle.tip[2] == pytest.approx(0.005)
        box = world_datum_box(callout)
        assert len(box) == 4
        assert math.dist(box[0].start, box[0].end) == pytest.approx(
            DATUM_BOX_SIZE_MM / 1000.0)

    def test_the_drawing_walks_the_same_datum(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))

        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert from_drawing[0].kind == KIND_DATUM
        assert from_drawing[0].label == 'A'


class TestFcfBoxes:
    """3D FCF box furniture — same millimetres as the sheet.

    Not full D7. A datum still uses the Y14.5 triangle, not a
    dimension arrowhead and not a frame. Witness / extension
    lines ride two-face locations only.
    """

    def test_the_box_matches_the_sheet_geometry(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, FCF_ROW_HEIGHT_MM,
            ToleranceZone, compute_frame_geometry,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        sheet = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )

        assert callout.kind == KIND_TOLERANCE
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert callout.fcf.height == pytest.approx(sheet.height)
        assert callout.fcf.height == pytest.approx(FCF_ROW_HEIGHT_MM)
        assert fcf_layout_of(part.tolerances[0]) == callout.fcf

    def test_a_flatness_gets_the_outer_box_and_one_divider(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        strokes = fcf_from_callout(callout)

        assert len(strokes) == 5
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(callout.fcf.verticals) == 1
        assert callout.fcf.horizontals == ()

    def test_the_box_is_centred_on_the_text(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        outer = fcf_from_callout(callout)[:4]
        corners = [s.start for s in outer]
        center = (
            sum(p[0] for p in corners) / 4.0,
            sum(p[1] for p in corners) / 4.0,
            sum(p[2] for p in corners) / 4.0,
        )
        assert center == pytest.approx(callout.text_point)
        for stroke in fcf_from_callout(callout):
            for point in (stroke.start, stroke.end):
                rel = (
                    point[0] - callout.origin[0],
                    point[1] - callout.origin[1],
                    point[2] - callout.origin[2],
                )
                assert (rel[0] * callout.normal[0]
                        + rel[1] * callout.normal[1]
                        + rel[2] * callout.normal[2]) == pytest.approx(0.0)

    def test_a_position_frame_has_a_divider_per_compartment(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, Modifier, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.100, diametral=True, modifier=Modifier.MMC),
            datums=('A', 'B', 'C'))
        callout = next(
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE)
        # |POS| D0.100(M) | A | B | C | → four verticals (after the head).
        assert len(callout.fcf.verticals) == 4
        strokes = fcf_from_callout(callout)
        assert len(strokes) == 4 + 4
        assert {s.role for s in strokes} == {ROLE_FCF}

    def test_the_helper_is_the_named_rectangle(self):
        edges = fcf_box_mm(
            (0.0, 20.0, 5.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=20.0, height=6.5)
        assert edges is not None
        assert len(edges) == 4
        assert math.dist(edges[0][0], edges[0][1]) == pytest.approx(20.0)
        assert math.dist(edges[1][0], edges[1][1]) == pytest.approx(6.5)

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        from kenforma.geometry.presentation_view import FcfLayout

        layout = FcfLayout(width=20.0, height=6.5, verticals=((10.0, 0.0, 6.5),))
        assert fcf_strokes_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            layout) is None
        assert fcf_layout_of(None) is None
        assert fcf_from_callout(None) == ()
        assert world_fcf(None) == ()

    def test_a_datum_is_not_a_frame_and_has_no_dimension_arrow(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)

        assert callout.kind == KIND_DATUM
        assert callout.fcf is None
        assert fcf_from_callout(callout) == ()
        assert world_fcf(callout) == ()
        assert arrows_from_callout(callout) == ()
        assert datum_triangle_from_callout(callout)

    def test_a_dimension_has_no_fcf_furniture(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert callout.kind == KIND_DIMENSION
        assert callout.fcf is None
        assert fcf_from_callout(callout) == ()
        assert world_fcf(callout) == ()
        assert fcf_layout_of(part.dimensions[0]) is None

    def test_world_fcf_is_metres(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FCF_ROW_HEIGHT_MM, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        drawn = world_fcf(callout)
        assert len(drawn) == 5
        # The first four strokes are the outer box; the short side is
        # the row height.
        heights = [math.dist(s.start, s.end) for s in drawn[:4]]
        assert min(heights) == pytest.approx(FCF_ROW_HEIGHT_MM / 1000.0)
        # A forgotten conversion would paint a 6.5 m slab.
        assert min(heights) < 0.01
        assert drawn[0].start[2] == pytest.approx(0.005)
        assert {s.role for s in drawn} == {ROLE_FCF}

    def test_the_drawing_walks_the_same_frame(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))

        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert from_drawing[0].kind == KIND_TOLERANCE
        assert from_drawing[0].fcf == from_part[0].fcf
        assert fcf_from_callout(from_drawing[0]) == fcf_from_callout(
            from_part[0])


class TestCompositeFcf:
    """3D Y14.5 composite FCF — two stacked segments. Not full D7.

    A declared ``composite=`` paints the sheet's two-row box
    on the presentation overlay. A single-row tolerance stays
    #765. DualBrep / CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def _composite_plate(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.POSITION,
            ToleranceZone(0.5, diametral=True),
            datums=('A', 'B', 'C'),
            composite=ToleranceZone(0.1, diametral=True),
            composite_datums=('A',),
        )
        return part

    def test_a_composite_paints_two_rows_and_the_divider(self):
        from kenforma.drawing.annotation.gdt import (
            FCF_ROW_HEIGHT_MM, CompositeFrame, compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = self._composite_plate()
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )

        assert is_composite(callout)
        assert callout.fcf is not None
        assert callout.fcf.height == pytest.approx(2 * FCF_ROW_HEIGHT_MM)
        assert callout.fcf.height == pytest.approx(sheet.height)
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert len(callout.fcf.horizontals) == 1
        assert fcf_layout_of(part.tolerances[0]) == callout.fcf
        assert isinstance(frame_for_tolerance(part.tolerances[0]),
                          CompositeFrame)
        strokes = fcf_from_callout(callout)
        assert len(strokes) == 4 + len(callout.fcf.verticals) + 1
        assert {s.role for s in strokes} == {ROLE_FCF}

    def test_the_divider_sits_in_the_annotation_plane(self):
        part = self._composite_plate()
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        for stroke in fcf_from_callout(callout):
            for point in (stroke.start, stroke.end):
                rel = (
                    point[0] - callout.text_point[0],
                    point[1] - callout.text_point[1],
                    point[2] - callout.text_point[2],
                )
                assert (rel[0] * callout.normal[0]
                        + rel[1] * callout.normal[1]
                        + rel[2] * callout.normal[2]) == pytest.approx(0.0)

    def test_a_single_frame_is_not_composite(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FCF_ROW_HEIGHT_MM, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = callouts_from_part(part)
        assert is_composite(callout) is False
        assert callout.fcf.horizontals == ()
        assert callout.fcf.height == pytest.approx(FCF_ROW_HEIGHT_MM)

    def test_a_datum_is_not_a_composite_frame(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        assert is_composite(callout) is False
        assert fcf_from_callout(callout) == ()

    def test_a_dimension_is_not_a_composite_frame(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_composite(callout) is False
        assert fcf_from_callout(callout) == ()

    def test_world_fcf_is_metres(self):
        from kenforma.drawing.annotation.gdt import FCF_ROW_HEIGHT_MM

        part = self._composite_plate()
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        drawn = world_fcf(callout)
        sides = [math.dist(s.start, s.end) for s in drawn[:4]]
        # Outer box: two widths and two stacked-row heights.
        # Width is the long side (five compartments); height is
        # two FCF rows. A forgotten conversion would paint a
        # 13 m slab.
        assert min(sides) == pytest.approx(2 * FCF_ROW_HEIGHT_MM / 1000.0)
        assert min(sides) < 0.02
        assert max(sides) > min(sides)
        assert {s.role for s in drawn} == {ROLE_FCF}

    def test_the_drawing_walks_the_same_composite(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = self._composite_plate()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        from_drawing = [
            c for c in callouts_from_drawing(drawing)
            if c.kind == KIND_TOLERANCE]
        assert from_drawing == from_part
        assert is_composite(from_drawing[0])
        assert fcf_from_callout(from_drawing[0]) == fcf_from_callout(
            from_part[0])
        assert world_fcf(from_drawing[0]) == world_fcf(from_part[0])


class TestExtensionFurniture:
    """3D Y14.2 witness / extension lines. Not full D7.

    A two-face location gets a pair of witnesses: gap off each
    feature, overshoot past the annotation offset. Datums keep
    the Y14.5 triangle. Tolerances keep the FCF box.     The drawn span sits at the annotation offset —
    sheet-style, not origin → point2 on the features.
    """

    def test_the_gap_and_overshoot_match_the_sheet(self):
        from kenforma.drawing.backend._styles import (
            DIM_EXTENSION_GAP, DIM_EXTENSION_OVERSHOOT,
        )

        start, end = extension_mm(
            (0.0, 20.0, 5.0), (0.0, 1.0, 0.0), offset=TEXT_OFFSET_MM)
        assert start == pytest.approx((0.0, 20.0 + EXTENSION_GAP_MM, 5.0))
        assert end == pytest.approx(
            (0.0, 20.0 + TEXT_OFFSET_MM + EXTENSION_OVERSHOOT_MM, 5.0))
        assert math.dist(start, end) == pytest.approx(
            TEXT_OFFSET_MM + EXTENSION_OVERSHOOT_MM - EXTENSION_GAP_MM)
        assert EXTENSION_GAP_MM == DIM_EXTENSION_GAP
        assert EXTENSION_OVERSHOOT_MM == DIM_EXTENSION_OVERSHOOT

    def test_a_zero_outward_is_omitted_not_invented(self):
        assert extension_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), offset=TEXT_OFFSET_MM) is None

    def test_an_offset_shorter_than_the_gap_is_omitted(self):
        assert extension_mm(
            (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            offset=EXTENSION_GAP_MM) is None

    def test_a_height_gets_two_parallel_witnesses(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        strokes = extensions_from_callout(callout)

        assert len(strokes) == 2
        assert {s.role for s in strokes} == {ROLE_EXTENSION}
        first, second = strokes
        assert first.start[2] == pytest.approx(callout.origin[2])
        assert second.start[2] == pytest.approx(callout.point2[2])
        # Parallel, same in-plane direction as the leader.
        for stroke in strokes:
            direction = (
                stroke.end[0] - stroke.start[0],
                stroke.end[1] - stroke.start[1],
                stroke.end[2] - stroke.start[2],
            )
            leader = (
                callout.text_point[0] - callout.origin[0],
                callout.text_point[1] - callout.origin[1],
                callout.text_point[2] - callout.origin[2],
            )
            # Same direction (not anti): both point toward the text.
            assert (direction[0] * leader[0]
                    + direction[1] * leader[1]
                    + direction[2] * leader[2]) > 0.0
        assert math.dist(first.start, first.end) == pytest.approx(
            TEXT_OFFSET_MM + EXTENSION_OVERSHOOT_MM - EXTENSION_GAP_MM)

    def test_the_gap_keeps_the_line_off_the_feature(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        first, second = extensions_from_callout(callout)
        assert math.dist(callout.origin, first.start) == pytest.approx(
            EXTENSION_GAP_MM)
        assert math.dist(callout.point2, second.start) == pytest.approx(
            EXTENSION_GAP_MM)
        # Perpendicular to the measured span (height along Z).
        span = (
            callout.point2[0] - callout.origin[0],
            callout.point2[1] - callout.origin[1],
            callout.point2[2] - callout.origin[2],
        )
        for stroke in (first, second):
            direction = (
                stroke.end[0] - stroke.start[0],
                stroke.end[1] - stroke.start[1],
                stroke.end[2] - stroke.start[2],
            )
            assert (direction[0] * span[0]
                    + direction[1] * span[1]
                    + direction[2] * span[2]) == pytest.approx(0.0)

    def test_a_datum_and_a_tolerance_have_no_extensions(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        datum, tolerance = callouts_from_part(part)

        assert datum.kind == KIND_DATUM
        assert tolerance.kind == KIND_TOLERANCE
        assert extensions_from_callout(datum) == ()
        assert extensions_from_callout(tolerance) == ()
        assert world_extensions(datum) == ()
        assert world_extensions(tolerance) == ()
        # #756 / #765 stay correct beside the new furniture.
        assert datum_triangle_from_callout(datum)
        assert fcf_from_callout(tolerance)

    def test_a_single_face_size_has_no_extensions(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert callout.kind == KIND_DIMENSION
        assert callout.point2 is None
        assert extensions_from_callout(callout) == ()
        assert world_extensions(callout) == ()

    def test_the_drawn_span_leaves_the_features(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        leader = world_strokes(callout)[0]
        spans = [s for s in world_strokes(callout) if s.role == ROLE_SPAN]
        overlay = world_offset_span(callout)[0]
        assert leader.role == ROLE_LEADER
        assert len(spans) == 2
        metres = callout.as_metres()
        # Tips still sit on the #776 offset line, not on the features.
        tips = [spans[0].end, spans[1].start]
        assert all(tip != pytest.approx(metres.origin) for tip in tips)
        assert all(tip != pytest.approx(metres.point2) for tip in tips)
        assert any(tip == pytest.approx(overlay.start) for tip in tips)
        assert any(tip == pytest.approx(overlay.end) for tip in tips)

    def test_world_extensions_are_metres(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        drawn = world_extensions(callout)
        assert len(drawn) == 2
        length = math.dist(drawn[0].start, drawn[0].end)
        expected = (
            TEXT_OFFSET_MM + EXTENSION_OVERSHOOT_MM - EXTENSION_GAP_MM
        ) / 1000.0
        assert length == pytest.approx(expected)
        # A forgotten conversion would paint an 11.5 m stick.
        assert length < 0.02
        assert drawn[0].start[2] == pytest.approx(0.005)
        assert drawn[1].start[2] == pytest.approx(0.0)
        assert {s.role for s in drawn} == {ROLE_EXTENSION}

    def test_author_present_at_still_gets_the_pair(self):
        part = _height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        strokes = extensions_from_callout(callout)
        assert len(strokes) == 2
        assert {s.role for s in strokes} == {ROLE_EXTENSION}
        # Outward is perpendicular to the height, so Z is stripped
        # from the author text and both lines stay parallel.
        d0 = (
            strokes[0].end[0] - strokes[0].start[0],
            strokes[0].end[1] - strokes[0].start[1],
            strokes[0].end[2] - strokes[0].start[2],
        )
        d1 = (
            strokes[1].end[0] - strokes[1].start[0],
            strokes[1].end[1] - strokes[1].start[1],
            strokes[1].end[2] - strokes[1].start[2],
        )
        assert d0 == pytest.approx(d1)
        assert d0[2] == pytest.approx(0.0)

    def test_the_drawing_walks_the_same_witnesses(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))

        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert extensions_from_callout(from_drawing[0]) == (
            extensions_from_callout(from_part[0]))


class TestOffsetSpan:
    """3D sheet-style offset dimension line. Not full D7.

    A two-face location draws the span at the annotation offset,
    parallel to the measured extent. Witnesses from #774 still
    meet that line. Datums keep the Y14.5 triangle. Tolerances
    keep the FCF box. Unshown / multi-sheet coverage refuse
    is the sheet gate, not more furniture. Narrow-span 3D
    form rides the same consume.
    """

    def test_the_helper_matches_the_sheet_construction(self):
        start, end = offset_span_from_points(
            (0.0, 20.0, 5.0), (0.0, 20.0, 0.0), (0.0, 30.0, 5.0))
        assert start == pytest.approx((0.0, 30.0, 5.0))
        assert end == pytest.approx((0.0, 30.0, 0.0))
        assert math.dist(start, end) == pytest.approx(5.0)

    def test_a_zero_outward_is_omitted_not_invented(self):
        # Leader lies on the measured span — no perpendicular offset.
        assert offset_span_from_points(
            (0.0, 20.0, 5.0), (0.0, 20.0, 0.0), (0.0, 20.0, 15.0)) is None

    def test_a_height_draws_the_span_at_the_text(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        drawn = offset_span_mm(callout)

        assert drawn is not None
        start, end = drawn
        assert start == pytest.approx(callout.text_point)
        assert end[2] == pytest.approx(callout.point2[2])
        assert math.dist(start, end) == pytest.approx(
            math.dist(callout.origin, callout.point2))
        # Parallel to the measured height (Z), offset in +Y.
        assert start[0] == pytest.approx(callout.origin[0])
        assert start[1] == pytest.approx(
            callout.origin[1] + TEXT_OFFSET_MM)
        assert end[1] == pytest.approx(start[1])

    def test_the_span_meets_the_witnesses_at_the_offset(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        start, end = offset_span_mm(callout)
        first, second = extensions_from_callout(callout)

        def _along(point, stroke):
            direction = (
                stroke.end[0] - stroke.start[0],
                stroke.end[1] - stroke.start[1],
                stroke.end[2] - stroke.start[2],
            )
            rel = (
                point[0] - stroke.start[0],
                point[1] - stroke.start[1],
                point[2] - stroke.start[2],
            )
            length = math.dist(stroke.start, stroke.end)
            return (rel[0] * direction[0]
                    + rel[1] * direction[1]
                    + rel[2] * direction[2]) / length

        # Each endpoint sits on its witness, after the gap, before
        # the overshoot — not on the feature.
        assert _along(start, first) == pytest.approx(
            TEXT_OFFSET_MM - EXTENSION_GAP_MM)
        assert _along(end, second) == pytest.approx(
            TEXT_OFFSET_MM - EXTENSION_GAP_MM)
        assert math.dist(callout.origin, start) == pytest.approx(
            TEXT_OFFSET_MM)
        assert math.dist(callout.origin, first.start) == pytest.approx(
            EXTENSION_GAP_MM)

    def test_a_datum_and_a_tolerance_have_no_offset_span(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        datum, tolerance = callouts_from_part(part)

        assert datum.kind == KIND_DATUM
        assert tolerance.kind == KIND_TOLERANCE
        assert offset_span_mm(datum) is None
        assert offset_span_mm(tolerance) is None
        assert offset_span_from_callout(datum) == ()
        assert offset_span_from_callout(tolerance) == ()
        assert world_offset_span(datum) == ()
        assert world_offset_span(tolerance) == ()
        # #756 / #765 / #774 stay correct beside the new furniture.
        assert datum_triangle_from_callout(datum)
        assert fcf_from_callout(tolerance)
        assert extensions_from_callout(datum) == ()
        assert extensions_from_callout(tolerance) == ()

    def test_a_single_face_size_has_no_offset_span(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert callout.kind == KIND_DIMENSION
        assert callout.point2 is None
        assert offset_span_mm(callout) is None
        assert world_offset_span(callout) == ()
        leader, = world_strokes(callout)
        assert leader.role == ROLE_LEADER

    def test_world_offset_span_is_metres(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        (drawn,) = world_offset_span(callout)
        length = math.dist(drawn.start, drawn.end)
        assert length == pytest.approx(5.0 / 1000.0)
        # A forgotten conversion would paint a 5 m rod.
        assert length < 0.01
        assert drawn.start[2] == pytest.approx(0.005)
        assert drawn.end[2] == pytest.approx(0.0)
        assert drawn.role == ROLE_SPAN
        assert drawn.start[1] == pytest.approx(
            callout.origin[1] / 1000.0 + TEXT_OFFSET_MM / 1000.0)

    def test_author_present_at_still_offsets(self):
        part = _height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        drawn = offset_span_mm(callout)
        assert drawn is not None
        start, end = drawn
        assert math.dist(start, end) == pytest.approx(
            math.dist(callout.origin, callout.point2))
        # Still parallel to the height; Z is the measured axis.
        assert start[2] == pytest.approx(callout.origin[2])
        assert end[2] == pytest.approx(callout.point2[2])
        assert start != pytest.approx(callout.origin)
        assert end != pytest.approx(callout.point2)

    def test_the_drawing_walks_the_same_offset_span(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))

        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert offset_span_mm(from_drawing[0]) == offset_span_mm(from_part[0])
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])


def _callout_with_span(span_mm, *, value_text, text_along=None,
                       offset_mm=TEXT_OFFSET_MM, arrows_outside=False):
    """Hand-built two-face location along +Z, offset in +Y."""
    origin = (0.0, 20.0, span_mm)
    point2 = (0.0, 20.0, 0.0)
    along = 0.5 * span_mm if text_along is None else text_along
    text_point = (0.0, 20.0 + offset_mm, span_mm - along)
    return PresentationCallout(
        kind=KIND_DIMENSION,
        label=f'LINEAR {value_text}',
        face_id='Boss1.top–Boss1.bottom',
        origin=origin,
        text_point=text_point,
        normal=(1.0, 0.0, 0.0),
        in_plane_x=(0.0, 1.0, 0.0),
        point2=point2,
        value_text=value_text,
        arrows_outside=arrows_outside,
    )


class TestNarrowSpan:
    """3D Y14.5 §1.7.2 / §1.7.6 form. Not full D7.

    When the printed value is wider than the offset span: arrows
    outside pointing in, the dimension line becomes two stubs,
    and the value sits past the nearer end on a leader. Automatic
    #792 still fires without the author flag. Wave 181 leftover
    ``arrows_outside=True`` is ``TestArrowsOutside``. The #776
    tip line stays the full offset; this is what the overlay
    paints. Coverage refuse stays the sheet gate. DualBrep /
    CADFS / Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_value_wider_than_the_span_is_narrow(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert callout.value_text == '5.000'
        assert is_narrow_span(callout)

    def test_a_value_that_fits_stays_inside(self):
        callout = _callout_with_span(40.0, value_text='40.000')
        assert is_narrow_span(callout) is False
        segments = dimension_line_from_callout(callout)
        assert len(segments) == 1
        assert value_leader_from_callout(callout) == ()
        assert drawn_text_point_mm(callout) == pytest.approx(
            callout.text_point)
        start, end = offset_span_mm(callout)
        assert segments[0].start == pytest.approx(start)
        assert segments[0].end == pytest.approx(end)

    def test_no_value_text_means_the_original_layout(self):
        callout = _callout_with_span(2.54, value_text=None)
        # Frozen dataclass default is None; the helper still accepts it.
        assert callout.value_text is None
        assert is_narrow_span(callout) is False
        assert len(dimension_line_from_callout(callout)) == 1
        assert value_leader_from_callout(callout) == ()

    def test_equal_width_fits(self):
        from kenforma.drawing.annotation.dimension import (
            _estimated_text_width_mm,
        )
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT

        text = '5.000'
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        exact = _callout_with_span(width, value_text=text)
        over = _callout_with_span(width - 0.01, value_text=text)
        assert is_narrow_span(exact) is False
        assert is_narrow_span(over) is True

    def test_the_threshold_is_text_against_span_not_text_plus_arrows(self):
        from kenforma.drawing.annotation.dimension import (
            _estimated_text_width_mm,
        )
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT

        text = '5.000'
        width = _estimated_text_width_mm(text, DIM_TEXT_HEIGHT)
        span = width + 1.0
        assert span < width + 2 * ARROWHEAD_LENGTH_MM
        callout = _callout_with_span(span, value_text=text)
        assert is_narrow_span(callout) is False

    def test_arrow_bodies_sit_outside(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        start, end = offset_span_mm(callout)
        arrows = [a for a in arrows_from_callout(callout)
                  if a.role == ROLE_SPAN]
        assert len(arrows) == 2
        by_tip = {arrow.tip: arrow for arrow in arrows}

        def _inward(arrow):
            mid = _mid(arrow.base_a, arrow.base_b)
            return (mid[0] - arrow.tip[0],
                    mid[1] - arrow.tip[1],
                    mid[2] - arrow.tip[2])

        first = by_tip[start]
        second = by_tip[end]
        # Bodies past the extensions, tips still on them.
        first_in = _inward(first)
        second_in = _inward(second)
        span = (end[0] - start[0], end[1] - start[1], end[2] - start[2])
        assert (first_in[0] * span[0] + first_in[1] * span[1]
                + first_in[2] * span[2]) < 0.0
        assert (second_in[0] * span[0] + second_in[1] * span[1]
                + second_in[2] * span[2]) > 0.0

    def test_the_dimension_line_becomes_two_stubs(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        start, end = offset_span_mm(callout)
        stub_a, stub_b = dimension_line_from_callout(callout)
        assert stub_a.end == pytest.approx(start)
        assert stub_b.start == pytest.approx(end)
        assert math.dist(stub_a.start, stub_a.end) == pytest.approx(
            ARROWHEAD_LENGTH_MM)
        assert math.dist(stub_b.start, stub_b.end) == pytest.approx(
            ARROWHEAD_LENGTH_MM)
        # Overlay paints the stubs; #776 furniture is still the full line.
        (full,) = offset_span_from_callout(callout)
        assert math.dist(full.start, full.end) == pytest.approx(5.0)

    def test_text_leaves_the_span(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        start, end = offset_span_mm(callout)
        drawn = drawn_text_point_mm(callout)
        span_u = (
            (end[0] - start[0]) / 5.0,
            (end[1] - start[1]) / 5.0,
            (end[2] - start[2]) / 5.0,
        )
        along = ((drawn[0] - start[0]) * span_u[0]
                 + (drawn[1] - start[1]) * span_u[1]
                 + (drawn[2] - start[2]) * span_u[2])
        assert along < 0.0 or along > 5.0

    def test_a_leader_runs_to_the_value(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        (leader,) = value_leader_from_callout(callout)
        drawn = drawn_text_point_mm(callout)
        stub_a, _stub_b = dimension_line_from_callout(callout)
        # Derived attach sits at the A end → leader prefers A.
        assert leader.start == pytest.approx(stub_a.start)
        # Lands on the near edge of the value, not past it.
        assert math.dist(leader.end, drawn) < math.dist(
            leader.start, drawn)

    def test_pos_nearer_b_sends_the_leader_to_the_b_end(self):
        callout = _callout_with_span(
            2.54, value_text='2.540', text_along=2.4)
        assert is_narrow_span(callout)
        (leader,) = value_leader_from_callout(callout)
        _stub_a, stub_b = dimension_line_from_callout(callout)
        assert leader.start == pytest.approx(stub_b.end)

    def test_a_plus_minus_band_is_in_the_string_the_switch_sees(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert callout.value_text.startswith('5.000')
        assert '±0.100' in callout.value_text
        assert is_narrow_span(callout)

    def test_automatic_narrow_span_does_not_set_the_author_flag(self):
        import dataclasses as dc
        names = [f.name for f in dc.fields(PresentationCallout)]
        # Wave 181 leftover: an authored flag exists, but the
        # automatic #792 switch still fires without setting it.
        assert 'arrows_outside' in names
        assert 'narrow' not in names
        assert 'text_outside' not in names
        assert 'value_text' in names
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_narrow_span(callout)
        assert is_arrows_outside(callout) is False
        assert callout.arrows_outside is False
        assert uses_arrows_outside(callout)

    def test_a_datum_and_a_tolerance_are_not_narrow(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        datum, tolerance = callouts_from_part(part)
        assert is_narrow_span(datum) is False
        assert is_narrow_span(tolerance) is False
        assert dimension_line_from_callout(datum) == ()
        assert value_leader_from_callout(tolerance) == ()
        assert datum_triangle_from_callout(datum)
        assert fcf_from_callout(tolerance)

    def test_a_single_face_size_is_not_narrow(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert callout.value_text == '⌀9.000'
        assert is_narrow_span(callout) is False
        assert dimension_line_from_callout(callout) == ()
        assert value_leader_from_callout(callout) == ()

    def test_world_narrow_form_is_metres(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        spans = [s for s in world_strokes(callout) if s.role == ROLE_SPAN]
        value = next(s for s in world_strokes(callout)[1:]
                     if s.role == ROLE_LEADER)
        label = world_label(callout)
        assert len(spans) == 2
        assert math.dist(spans[0].start, spans[0].end) == pytest.approx(
            ARROWHEAD_LENGTH_MM / 1000.0)
        assert math.dist(spans[0].start, spans[0].end) < 0.01
        assert math.dist(value.start, value.end) < 0.05
        assert abs(label.point[1] - callout.origin[1] / 1000.0) < 0.05

    def test_author_present_at_still_picks_the_end(self):
        part = _height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_narrow_span(callout)
        (leader,) = value_leader_from_callout(callout)
        stub_a, stub_b = dimension_line_from_callout(callout)
        assert (
            leader.start == pytest.approx(stub_a.start)
            or leader.start == pytest.approx(stub_b.end)
        )

    def test_the_drawing_walks_the_same_narrow_form(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_narrow_span(from_drawing[0])
        assert dimension_line_from_callout(from_drawing[0]) == (
            dimension_line_from_callout(from_part[0]))
        assert drawn_text_point_mm(from_drawing[0]) == pytest.approx(
            drawn_text_point_mm(from_part[0]))


class TestCircularLeader:
    """3D Y14.5 §1.8.3 / §1.8.4 circular leader. Not full D7.

    Arrow tip on the cylinder rim, pointing at the axis; leader
    runs outward to the value; printed string carries ``R`` /
    ``⌀``. Linear furniture (#774 / #776 / #792), coverage
    refuse (#786), and the hole-callout stack stay on
    their own forms. DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_a_diametral_size_is_circular(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_circular_leader(callout)
        assert is_hole_callout(callout) is False
        assert is_narrow_span(callout) is False
        assert callout.dimension_kind is DimensionKind.DIAMETRAL
        assert callout.circular_radius == pytest.approx(4.5)
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'
        assert 'DIAMETRAL' in callout.label

    def test_the_rim_sits_on_the_cylinder(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        rim = circular_rim_mm(callout)
        assert rim is not None
        assert math.dist(callout.origin, rim) == pytest.approx(4.5)
        # Along the same ray as the derived text.
        outward = (
            callout.text_point[0] - callout.origin[0],
            callout.text_point[1] - callout.origin[1],
            callout.text_point[2] - callout.origin[2],
        )
        along = (
            (rim[0] - callout.origin[0]) * outward[0]
            + (rim[1] - callout.origin[1]) * outward[1]
            + (rim[2] - callout.origin[2]) * outward[2]
        )
        assert along > 0.0
        assert math.dist(callout.origin, callout.text_point) == pytest.approx(
            4.5 + TEXT_OFFSET_MM)

    def test_the_leader_starts_on_the_rim_not_the_axis(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        (leader,) = circular_leader_from_callout(callout)
        (drawn,) = world_strokes(callout)
        rim = circular_rim_mm(callout)
        assert leader.role == ROLE_LEADER
        assert leader.start == pytest.approx(rim)
        assert leader.end == pytest.approx(callout.text_point)
        assert leader.start != pytest.approx(callout.origin)
        # Placement attach is still the axis → text ray.
        assert callout.leader() == (callout.origin, callout.text_point)
        assert drawn.role == ROLE_LEADER
        assert drawn.start == pytest.approx(tuple(c / 1000.0 for c in rim))
        assert drawn.end == pytest.approx(
            tuple(c / 1000.0 for c in callout.text_point))
        assert math.dist(drawn.start, drawn.end) == pytest.approx(
            TEXT_OFFSET_MM / 1000.0)
        assert math.dist(drawn.start, drawn.end) < 0.02

    def test_the_arrow_points_in_from_the_rim(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        (arrow,) = arrows_from_callout(callout)
        rim = circular_rim_mm(callout)
        mid = (
            0.5 * (arrow.base_a[0] + arrow.base_b[0]),
            0.5 * (arrow.base_a[1] + arrow.base_b[1]),
            0.5 * (arrow.base_a[2] + arrow.base_b[2]),
        )
        assert arrow.role == ROLE_LEADER
        assert arrow.tip == pytest.approx(rim)
        assert arrow.tip != pytest.approx(callout.origin)
        # Body sits toward the axis (inward).
        assert math.dist(mid, callout.origin) < math.dist(
            arrow.tip, callout.origin)
        assert math.dist(arrow.tip, mid) == pytest.approx(ARROWHEAD_LENGTH_MM)

    def test_a_radial_uses_r_and_the_nominal_as_radius(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_circular_leader(callout)
        assert callout.dimension_kind is DimensionKind.RADIAL
        assert callout.circular_radius == pytest.approx(4.5)
        assert callout.value_text == f'{CIRCULAR_RADIUS_PREFIX}4.500'
        assert world_label(callout).text == callout.value_text
        assert 'RADIAL' in callout.label
        assert math.dist(callout.origin, circular_rim_mm(callout)
                         ) == pytest.approx(4.5)

    def test_a_diameter_kind_is_not_the_rim_leader(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_circular_leader(callout) is False
        assert is_through_line_diameter(callout)
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'
        assert callout.circular_radius == pytest.approx(4.5)

    def test_the_overlay_letters_the_prefixed_value(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        label = world_label(callout)
        assert label.text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'
        assert label.text != callout.label
        assert label.point == pytest.approx(callout.as_metres().text_point)

    def test_plus_minus_still_follows_the_value(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm, plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_circular_leader(callout)
        assert callout.value_text.startswith(
            f'{CIRCULAR_DIAMETER_PREFIX}9.000')
        assert '±0.100' in callout.value_text
        strokes = plus_minus_from_callout(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}

    def test_a_hole_callout_is_not_the_r_diameter_form(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_circular_leader(callout) is False
        assert is_hole_callout(callout)
        assert callout.value_text != '9.000'
        assert 'THRU' in callout.value_text

    def test_a_linear_location_is_not_circular(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_circular_leader(callout) is False
        assert is_narrow_span(callout)
        assert callout.value_text == '5.000'
        assert circular_rim_mm(callout) is None
        assert circular_leader_from_callout(callout) == ()
        # Narrow-span furniture still painted.
        assert len([s for s in world_strokes(callout)
                    if s.role == ROLE_SPAN]) == 2

    def test_a_datum_and_a_tolerance_are_not_circular(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        datum, tolerance = callouts_from_part(part)
        assert is_circular_leader(datum) is False
        assert is_circular_leader(tolerance) is False
        assert circular_leader_from_callout(datum) == ()
        assert datum_triangle_from_callout(datum)
        assert fcf_from_callout(tolerance)

    def test_author_present_at_still_lands_on_the_rim(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        part.named_face('Clearance.wall').present_at((35.0, 20.0, 2.5))
        (callout,) = callouts_from_part(part)
        rim = circular_rim_mm(callout)
        (leader,) = circular_leader_from_callout(callout)
        (arrow,) = arrows_from_callout(callout)
        assert is_circular_leader(callout)
        assert callout.text_point == pytest.approx((35.0, 20.0, 2.5))
        assert math.dist(callout.origin, rim) == pytest.approx(4.5)
        assert leader.start == pytest.approx(rim)
        assert leader.end == pytest.approx(callout.text_point)
        assert arrow.tip == pytest.approx(rim)

    def test_the_drawing_walks_the_same_circular_form(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_circular_leader(from_drawing[0])
        assert circular_leader_from_callout(from_drawing[0]) == (
            circular_leader_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}9.000')


class TestAngularArc:
    """3D Y14.5 §1.8.1 angular arc. Not full D7.

    Vertex on the two-plane intersection, rays along the
    faces, tessellated arc + tangent arrows, value with
    ``°``. Linear furniture (#774 / #776 / #792), circular
    leader (#799), coverage refuse (#786), and the
    hole-callout stack stay on their own forms.
    DualBrep / CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_corner_is_angular(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        assert is_angular_kind(callout)
        assert is_angular_arc(callout)
        assert is_circular_leader(callout) is False
        assert is_narrow_span(callout) is False
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == f'90.0{ANGULAR_DEGREE_SUFFIX}'
        assert 'ANGULAR' in callout.label

    def test_the_vertex_sits_on_the_origin_edge(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        vertex = angular_vertex_mm(callout)
        assert vertex is not None
        assert vertex[0] == pytest.approx(0.0)
        assert vertex[1] == pytest.approx(0.0)
        assert vertex[2] == pytest.approx(2.5)
        layout = callout.angular
        assert layout.ray_from == pytest.approx((1.0, 0.0, 0.0))
        assert layout.ray_to == pytest.approx((0.0, 1.0, 0.0))
        assert abs(layout.sweep) == pytest.approx(math.pi / 2.0)

    def test_the_arc_lands_on_the_rays(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        ends = angular_ends_mm(callout)
        vertex = angular_vertex_mm(callout)
        layout = callout.angular
        assert ends is not None
        start, finish = ends
        assert math.dist(vertex, start) == pytest.approx(layout.radius)
        assert math.dist(vertex, finish) == pytest.approx(layout.radius)
        assert start == pytest.approx(_offset_expected(
            vertex, layout.ray_from, layout.radius))
        assert finish == pytest.approx(_offset_expected(
            vertex, layout.ray_to, layout.radius))
        chords = angular_arc_from_callout(callout)
        assert len(chords) >= 4
        assert {s.role for s in chords} == {ROLE_ARC}
        assert chords[0].start == pytest.approx(start)
        assert chords[-1].end == pytest.approx(finish)

    def test_the_overlay_paints_the_arc_not_a_linear_span(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        strokes = world_strokes(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_ARC}
        assert offset_span_mm(callout) is None
        assert dimension_line_from_callout(callout) == ()
        metres = callout.as_metres()
        for stroke in strokes:
            assert math.dist(stroke.start, metres.angular.vertex) == (
                pytest.approx(metres.angular.radius))
            assert math.dist(stroke.end, metres.angular.vertex) == (
                pytest.approx(metres.angular.radius))
            assert math.dist(stroke.start, stroke.end) < 0.01

    def test_the_arrows_sit_on_the_arc_ends(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        arrows = arrows_from_callout(callout)
        ends = angular_ends_mm(callout)
        assert len(arrows) == 2
        assert {a.role for a in arrows} == {ROLE_ARC}
        tips = {tuple(round(c, 6) for c in a.tip) for a in arrows}
        expected = {tuple(round(c, 6) for c in end) for end in ends}
        assert tips == expected
        vertex = angular_vertex_mm(callout)
        for arrow in arrows:
            mid = (
                0.5 * (arrow.base_a[0] + arrow.base_b[0]),
                0.5 * (arrow.base_a[1] + arrow.base_b[1]),
                0.5 * (arrow.base_a[2] + arrow.base_b[2]),
            )
            assert math.dist(arrow.tip, vertex) == pytest.approx(
                callout.angular.radius)
            # Tangent: body sits off the radial, not back at the vertex.
            assert math.dist(mid, vertex) > math.dist(arrow.tip, vertex)
            assert math.dist(arrow.tip, mid) == pytest.approx(
                ARROWHEAD_LENGTH_MM)

    def test_the_overlay_letters_the_degree_value(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        label = world_label(callout)
        assert label.text == f'90.0{ANGULAR_DEGREE_SUFFIX}'
        assert label.text != callout.label
        mid = drawn_text_point_mm(callout)
        assert mid is not None
        # Derived text sits on the bisector, not on one ray.
        assert mid != pytest.approx(callout.text_point)
        assert math.dist(angular_vertex_mm(callout), mid) == pytest.approx(
            callout.angular.radius)

    def test_plus_minus_still_follows_the_value(self):
        part = _plate()
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            plus_minus=0.5 * degree)
        (callout,) = callouts_from_part(part)
        assert is_angular_arc(callout)
        assert callout.value_text.startswith(f'90.0{ANGULAR_DEGREE_SUFFIX}')
        assert '±0.500' in callout.value_text
        strokes = plus_minus_from_callout(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}

    def test_extensions_run_along_the_rays(self):
        part = _corner()
        (callout,) = callouts_from_part(part)
        edges = extensions_from_callout(callout)
        assert len(edges) == 2
        assert {s.role for s in edges} == {ROLE_EXTENSION}
        vertex = angular_vertex_mm(callout)
        layout = callout.angular
        for stroke, ray in zip(edges, (layout.ray_from, layout.ray_to)):
            assert math.dist(vertex, stroke.start) == pytest.approx(
                EXTENSION_GAP_MM)
            assert math.dist(vertex, stroke.end) == pytest.approx(
                layout.radius + EXTENSION_OVERSHOOT_MM)
            along = (
                (stroke.end[0] - vertex[0]) * ray[0]
                + (stroke.end[1] - vertex[1]) * ray[1]
                + (stroke.end[2] - vertex[2]) * ray[2]
            )
            assert along == pytest.approx(layout.radius + EXTENSION_OVERSHOOT_MM)

    def test_a_linear_location_is_not_angular(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_angular_kind(callout) is False
        assert is_angular_arc(callout) is False
        assert angular_vertex_mm(callout) is None
        assert angular_arc_from_callout(callout) == ()
        assert is_narrow_span(callout)
        assert len([s for s in world_strokes(callout)
                    if s.role == ROLE_SPAN]) == 2

    def test_a_circular_size_is_not_angular(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_angular_kind(callout) is False
        assert is_angular_arc(callout) is False
        assert is_circular_leader(callout)

    def test_a_datum_and_a_tolerance_are_not_angular(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        datum, tolerance = callouts_from_part(part)
        assert is_angular_kind(datum) is False
        assert is_angular_arc(tolerance) is False
        assert angular_arc_from_callout(datum) == ()
        assert datum_triangle_from_callout(datum)
        assert fcf_from_callout(tolerance)

    def test_parallel_faces_do_not_invent_an_arc(self):
        part = _plate()
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 180.0 * degree, to='Boss1.side_2')
        (callout,) = callouts_from_part(part)
        assert is_angular_kind(callout)
        assert is_angular_arc(callout) is False
        assert callout.angular is None
        assert angular_arc_from_callout(callout) == ()
        assert offset_span_mm(callout) is None
        assert callout.value_text == f'180.0{ANGULAR_DEGREE_SUFFIX}'
        # Placement leader only — no invented chord between the sides.
        (leader,) = world_strokes(callout)
        metres = callout.as_metres()
        assert leader.role == ROLE_LEADER
        assert leader.start == pytest.approx(metres.origin)
        assert leader.end == pytest.approx(metres.text_point)

    def test_author_present_at_sets_the_radius(self):
        part = _corner()
        part.named_face('Boss1.side_0').present_at((20.0, 20.0, 2.5))
        (callout,) = callouts_from_part(part)
        vertex = angular_vertex_mm(callout)
        assert is_angular_arc(callout)
        assert callout.text_point == pytest.approx((20.0, 20.0, 2.5))
        assert callout.angular.author_text is True
        assert callout.angular.radius == pytest.approx(
            math.dist(vertex, callout.text_point))
        assert drawn_text_point_mm(callout) == pytest.approx(callout.text_point)

    def test_the_drawing_walks_the_same_angular_form(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _corner()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_angular_arc(from_drawing[0])
        assert angular_arc_from_callout(from_drawing[0]) == (
            angular_arc_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}')


class TestHoleCallout:
    """3D Y14.5 hole-callout stack. Not full D7.

    Rim arrow + the same ``format_hole_callout`` line the
    sheet already letters. Linear furniture (#774 / #776 /
    #792), circular leader (#799), angular arc (#806), and
    coverage refuse (#786) stay put. The through-line
    diameter form is its own consume. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_simple_through_is_the_stack(self):
        from kenforma.drawing.annotation.hole_callout import format_hole_callout

        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        expected = format_hole_callout(
            part.get_feature('Clearance').params, backend='svg')
        assert is_hole_callout(callout)
        assert is_circular_leader(callout) is False
        assert is_narrow_span(callout) is False
        assert is_angular_kind(callout) is False
        assert callout.dimension_kind is DimensionKind.HOLE
        assert callout.circular_radius == pytest.approx(4.5)
        assert callout.value_text == expected
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9 THRU'
        assert 'M8' not in callout.value_text
        assert 'HOLE' in callout.label

    def test_the_rim_sits_on_the_bore(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        rim = circular_rim_mm(callout)
        assert rim is not None
        assert math.dist(callout.origin, rim) == pytest.approx(4.5)
        outward = (
            callout.text_point[0] - callout.origin[0],
            callout.text_point[1] - callout.origin[1],
            callout.text_point[2] - callout.origin[2],
        )
        along = (
            (rim[0] - callout.origin[0]) * outward[0]
            + (rim[1] - callout.origin[1]) * outward[1]
            + (rim[2] - callout.origin[2]) * outward[2]
        )
        assert along > 0.0

    def test_the_leader_starts_on_the_rim_not_the_axis(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        (leader,) = circular_leader_from_callout(callout)
        (drawn,) = world_strokes(callout)
        rim = circular_rim_mm(callout)
        assert leader.role == ROLE_LEADER
        assert leader.start == pytest.approx(rim)
        assert leader.end == pytest.approx(callout.text_point)
        assert leader.start != pytest.approx(callout.origin)
        assert callout.leader() == (callout.origin, callout.text_point)
        assert drawn.role == ROLE_LEADER
        assert drawn.start == pytest.approx(tuple(c / 1000.0 for c in rim))
        assert drawn.end == pytest.approx(
            tuple(c / 1000.0 for c in callout.text_point))
        assert math.dist(drawn.start, drawn.end) == pytest.approx(
            TEXT_OFFSET_MM / 1000.0)
        assert math.dist(drawn.start, drawn.end) < 0.02

    def test_the_arrow_points_in_from_the_rim(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        (arrow,) = arrows_from_callout(callout)
        rim = circular_rim_mm(callout)
        mid = (
            0.5 * (arrow.base_a[0] + arrow.base_b[0]),
            0.5 * (arrow.base_a[1] + arrow.base_b[1]),
            0.5 * (arrow.base_a[2] + arrow.base_b[2]),
        )
        assert arrow.role == ROLE_LEADER
        assert arrow.tip == pytest.approx(rim)
        assert arrow.tip != pytest.approx(callout.origin)
        assert math.dist(mid, callout.origin) < math.dist(
            arrow.tip, callout.origin)
        assert math.dist(arrow.tip, mid) == pytest.approx(ARROWHEAD_LENGTH_MM)

    def test_the_overlay_letters_the_stack_not_the_walk(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        label = world_label(callout)
        assert label.text == f'{CIRCULAR_DIAMETER_PREFIX}9 THRU'
        assert label.text != callout.label
        assert 'HOLE' in callout.label
        assert label.point == pytest.approx(callout.as_metres().text_point)

    def test_plus_minus_does_not_ride_the_stack(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm, plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_hole_callout(callout)
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9 THRU'
        assert '±' not in callout.value_text
        assert plus_minus_from_callout(callout) == ()

    def test_tapped_prints_the_thread_spec_not_the_tap_drill(self):
        part = _plate('view_tap')
        part.hole(
            plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
            center=(20.0 * mm, 20.0 * mm),
            kind='tapped',
            size='M8',
            through=True,
            name='Tap',
        )
        part.named_face('Tap.wall').dimension(
            DimensionKind.HOLE, 6.8 * mm)
        (callout,) = callouts_from_part(part)
        assert is_hole_callout(callout)
        assert callout.value_text == 'M8 THRU'
        assert '6.8' not in callout.value_text
        assert CIRCULAR_DIAMETER_PREFIX not in callout.value_text
        assert 'LH' not in callout.value_text

    def test_tapped_left_hand_letters_lh(self):
        part = _plate('view_tap_lh')
        part.hole(
            plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
            center=(20.0 * mm, 20.0 * mm),
            kind='tapped',
            size='M8',
            through=True,
            name='Tap',
        )
        part.get_feature('Tap').params['thread_hand'] = 'left'
        part.named_face('Tap.wall').dimension(
            DimensionKind.HOLE, 6.8 * mm)
        (callout,) = callouts_from_part(part)
        assert is_hole_callout(callout)
        assert callout.value_text == 'M8 LH THRU'
        assert '6.8' not in callout.value_text

    def test_counterbore_stacks_the_pocket(self):
        from kenforma.drawing.annotation.hole_callout import format_hole_callout
        from kenforma.drawing.annotation._symbols import (
            COUNTERBORE_SYMBOL, DEPTH_SYMBOL,
        )

        part = _plate('view_cbore')
        part.hole(
            plane=part.offset_plane(part.XY_plane, offset=5.0 * mm),
            center=(20.0 * mm, 20.0 * mm),
            kind='counterbore',
            size='M8',
            through=True,
            name='Cbore',
        )
        part.named_face('Cbore.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        expected = format_hole_callout(
            part.get_feature('Cbore').params, backend='svg')
        assert is_hole_callout(callout)
        assert callout.value_text == expected
        assert COUNTERBORE_SYMBOL['svg'] in callout.value_text
        assert DEPTH_SYMBOL['svg'] in callout.value_text
        assert 'THRU' in callout.value_text

    def test_a_plain_face_stays_the_old_leader(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_hole_callout(callout) is False
        assert is_circular_leader(callout) is False
        assert callout.value_text == '9.000'
        assert CIRCULAR_DIAMETER_PREFIX not in callout.value_text
        (leader,) = world_strokes(callout)
        metres = callout.as_metres()
        assert leader.start == pytest.approx(metres.origin)
        assert leader.end == pytest.approx(metres.text_point)

    def test_a_diametral_size_is_not_the_stack(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_hole_callout(callout) is False
        assert is_circular_leader(callout)
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'

    def test_author_present_at_still_lands_on_the_rim(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        part.named_face('Clearance.wall').present_at((35.0, 20.0, 2.5))
        (callout,) = callouts_from_part(part)
        rim = circular_rim_mm(callout)
        (leader,) = circular_leader_from_callout(callout)
        (arrow,) = arrows_from_callout(callout)
        assert is_hole_callout(callout)
        assert callout.text_point == pytest.approx((35.0, 20.0, 2.5))
        assert math.dist(callout.origin, rim) == pytest.approx(4.5)
        assert leader.start == pytest.approx(rim)
        assert leader.end == pytest.approx(callout.text_point)
        assert arrow.tip == pytest.approx(rim)

    def test_the_drawing_walks_the_same_stack(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_hole_callout(from_drawing[0])
        assert circular_leader_from_callout(from_drawing[0]) == (
            circular_leader_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}9 THRU')


class TestThroughLineDiameter:
    """3D Y14.5 §1.8.2 through-line diameter. Not full D7.

    Opposite-rim arrows + a dimension line through the
    axis. Circular leader (#799), hole-callout stack
    (#808), angular arc (#806), and linear furniture
    (#774 / #776 / #792) stay on their own forms. The
    sheet ``DiametralDimension`` through-line B-followup
    stays parked. DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_a_diameter_kind_is_the_through_line(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_through_line_diameter(callout)
        assert is_circular_leader(callout) is False
        assert is_hole_callout(callout) is False
        assert is_angular_kind(callout) is False
        assert callout.dimension_kind is DimensionKind.DIAMETER
        assert callout.circular_radius == pytest.approx(4.5)
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'
        assert 'DIAMETER' in callout.label

    def test_the_rims_sit_on_opposite_sides(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        ends = through_line_ends_mm(callout)
        assert ends is not None
        far, near = ends
        assert math.dist(callout.origin, far) == pytest.approx(4.5)
        assert math.dist(callout.origin, near) == pytest.approx(4.5)
        assert math.dist(far, near) == pytest.approx(9.0)
        mid = (
            0.5 * (far[0] + near[0]),
            0.5 * (far[1] + near[1]),
            0.5 * (far[2] + near[2]),
        )
        assert mid == pytest.approx(callout.origin)
        # Near rim is the one toward the derived text.
        outward = (
            callout.text_point[0] - callout.origin[0],
            callout.text_point[1] - callout.origin[1],
            callout.text_point[2] - callout.origin[2],
        )
        along = (
            (near[0] - callout.origin[0]) * outward[0]
            + (near[1] - callout.origin[1]) * outward[1]
            + (near[2] - callout.origin[2]) * outward[2]
        )
        assert along > 0.0

    def test_the_span_runs_through_the_axis_not_a_leader(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        drawn = through_line_from_callout(callout)
        strokes = world_strokes(callout)
        far, near = through_line_ends_mm(callout)
        assert circular_leader_from_callout(callout) == ()
        assert circular_rim_mm(callout) is None
        assert {s.role for s in drawn} <= {ROLE_SPAN, ROLE_LEADER}
        assert any(s.role == ROLE_SPAN for s in drawn)
        # Narrow 9 mm span: overlay paints 3 mm stubs in SI metres,
        # not a rim-to-rim chord and not the axis-to-text leader.
        spans = [s for s in strokes if s.role == ROLE_SPAN]
        assert len(spans) == 2
        for span in spans:
            assert math.dist(span.start, span.end) == pytest.approx(
                ARROWHEAD_LENGTH_MM / 1000.0)
        metres_origin = callout.as_metres().origin
        assert all(s.start != pytest.approx(metres_origin) for s in strokes)
        rims_m = (
            tuple(c / 1000.0 for c in far),
            tuple(c / 1000.0 for c in near),
        )
        for rim in rims_m:
            assert any(
                s.start == pytest.approx(rim) or s.end == pytest.approx(rim)
                for s in spans
            )
        # Placement attach is still the axis → text ray.
        assert callout.leader() == (callout.origin, callout.text_point)

    def test_both_arrows_sit_on_the_rims(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        arrows = arrows_from_callout(callout)
        far, near = through_line_ends_mm(callout)
        tips = {a.tip for a in arrows}
        assert len(arrows) == 2
        assert {a.role for a in arrows} == {ROLE_SPAN}
        assert far in tips or any(
            tip == pytest.approx(far) for tip in tips)
        assert any(tip == pytest.approx(far) for tip in (a.tip for a in arrows))
        assert any(tip == pytest.approx(near) for tip in (a.tip for a in arrows))
        for arrow in arrows:
            mid = (
                0.5 * (arrow.base_a[0] + arrow.base_b[0]),
                0.5 * (arrow.base_a[1] + arrow.base_b[1]),
                0.5 * (arrow.base_a[2] + arrow.base_b[2]),
            )
            # Narrow 9 mm span: arrows sit outside, pointing in.
            assert math.dist(mid, callout.origin) > math.dist(
                arrow.tip, callout.origin)
            assert math.dist(arrow.tip, mid) == pytest.approx(
                ARROWHEAD_LENGTH_MM)

    def test_a_narrow_value_leaves_the_span(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_narrow_span(callout)
        label = world_label(callout)
        assert label.text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'
        assert label.text != callout.label
        assert 'DIAMETER' in callout.label
        # Letters sit past a stub, not on the axis.
        assert label.point != pytest.approx(callout.as_metres().origin)
        leaders = [s for s in world_strokes(callout) if s.role == ROLE_LEADER]
        assert leaders

    def test_plus_minus_still_follows_the_value(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm, plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_through_line_diameter(callout)
        assert callout.value_text.startswith(
            f'{CIRCULAR_DIAMETER_PREFIX}9.000')
        assert '±0.100' in callout.value_text
        strokes = plus_minus_from_callout(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}

    def test_a_wide_span_letters_on_the_axis(self):
        callout = PresentationCallout(
            kind=KIND_DIMENSION,
            label='DIAMETER Boss.lateral 40',
            face_id='Boss.lateral',
            origin=(0.0, 0.0, 5.0),
            text_point=(30.0, 0.0, 5.0),
            normal=(0.0, 0.0, 1.0),
            in_plane_x=(1.0, 0.0, 0.0),
            value_text=f'{CIRCULAR_DIAMETER_PREFIX}40.000',
            dimension_kind=DimensionKind.DIAMETER,
            circular_radius=20.0,
        )
        assert is_through_line_diameter(callout)
        assert is_narrow_span(callout) is False
        far, near = through_line_ends_mm(callout)
        assert far == pytest.approx((-20.0, 0.0, 5.0))
        assert near == pytest.approx((20.0, 0.0, 5.0))
        (span,) = dimension_line_from_callout(callout)
        assert span.role == ROLE_SPAN
        assert span.start == pytest.approx(far)
        assert span.end == pytest.approx(near)
        assert drawn_text_point_mm(callout) == pytest.approx(callout.origin)
        assert world_label(callout).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}40.000')
        arrows = arrows_from_callout(callout)
        assert len(arrows) == 2
        for arrow in arrows:
            mid = (
                0.5 * (arrow.base_a[0] + arrow.base_b[0]),
                0.5 * (arrow.base_a[1] + arrow.base_b[1]),
                0.5 * (arrow.base_a[2] + arrow.base_b[2]),
            )
            # Value fits: arrows sit inside, pointing out-to-in.
            assert math.dist(mid, callout.origin) < math.dist(
                arrow.tip, callout.origin)

    def test_a_diametral_size_is_not_the_through_line(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_through_line_diameter(callout) is False
        assert is_circular_leader(callout)
        assert through_line_ends_mm(callout) is None
        assert through_line_from_callout(callout) == ()

    def test_a_hole_callout_is_not_the_through_line(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.HOLE, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_through_line_diameter(callout) is False
        assert is_hole_callout(callout)
        assert through_line_from_callout(callout) == ()

    def test_a_linear_location_is_not_the_through_line(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_through_line_diameter(callout) is False
        assert through_line_ends_mm(callout) is None

    def test_author_present_at_still_aims_the_diameter(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        part.named_face('Clearance.wall').present_at((35.0, 20.0, 2.5))
        (callout,) = callouts_from_part(part)
        far, near = through_line_ends_mm(callout)
        assert is_through_line_diameter(callout)
        assert callout.text_point == pytest.approx((35.0, 20.0, 2.5))
        assert math.dist(callout.origin, near) == pytest.approx(4.5)
        assert math.dist(callout.origin, far) == pytest.approx(4.5)
        # Author point is past the near rim; letters stay there.
        assert drawn_text_point_mm(callout) != pytest.approx(callout.origin)

    def test_the_drawing_walks_the_same_through_line(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETER, 9.0 * mm)
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_through_line_diameter(from_drawing[0])
        assert through_line_from_callout(from_drawing[0]) == (
            through_line_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}9.000')


class TestOrdinate:
    """3D Y14.5 §1.8.16 ordinate form. Not full D7.

    Feature leader, no arrow, no dimension line.
    Linear furniture (#774 / #776 / #792), circular
    leader (#799), hole-callout stack (#808), angular
    arc (#806), and through-line diameter (#815) stay
    on their own forms. 3D ``BASELINE`` is the
    shared-origin stack (Y14.5 §1.8.15), not this
    leader. DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_an_ordinate_kind_is_the_feature_leader(self):
        part = _ordinate_width()
        (callout,) = callouts_from_part(part)
        assert is_ordinate(callout)
        assert is_circular_leader(callout) is False
        assert is_hole_callout(callout) is False
        assert is_angular_kind(callout) is False
        assert is_through_line_diameter(callout) is False
        assert is_narrow_span(callout) is False
        assert callout.dimension_kind is DimensionKind.ORDINATE
        assert callout.point2 is not None
        assert callout.value_text == '40.000'
        assert 'ORDINATE' in callout.label

    def test_the_leader_starts_on_the_feature_not_the_origin(self):
        part = _ordinate_width()
        (callout,) = callouts_from_part(part)
        ends = ordinate_ends_mm(callout)
        (leader,) = ordinate_leader_from_callout(callout)
        (drawn,) = world_strokes(callout)
        assert ends is not None
        start, end = ends
        assert start == pytest.approx(callout.point2)
        assert start != pytest.approx(callout.origin)
        assert math.dist(start, end) == pytest.approx(ORDINATE_LEADER_MM)
        assert leader.role == ROLE_LEADER
        assert leader.start == pytest.approx(start)
        assert leader.end == pytest.approx(end)
        assert drawn.role == ROLE_LEADER
        assert drawn.start == pytest.approx(
            tuple(c / 1000.0 for c in start))
        assert drawn.end == pytest.approx(tuple(c / 1000.0 for c in end))
        # Placement attach is still the origin → derived-text ray.
        assert callout.leader() == (callout.origin, callout.text_point)

    def test_there_is_no_arrow_and_no_span(self):
        part = _ordinate_width()
        (callout,) = callouts_from_part(part)
        assert arrows_from_callout(callout) == ()
        assert world_arrows(callout) == ()
        assert extensions_from_callout(callout) == ()
        assert world_extensions(callout) == ()
        assert offset_span_mm(callout) is None
        assert offset_span_from_callout(callout) == ()
        assert dimension_line_from_callout(callout) == ()
        assert value_leader_from_callout(callout) == ()
        assert {s.role for s in world_strokes(callout)} == {ROLE_LEADER}

    def test_the_overlay_letters_the_absolute_value(self):
        part = _ordinate_width()
        (callout,) = callouts_from_part(part)
        label = world_label(callout)
        assert label.text == '40.000'
        assert label.text != callout.label
        assert 'ORDINATE' in callout.label
        assert label.point == pytest.approx(
            tuple(c / 1000.0 for c in drawn_text_point_mm(callout)))
        assert drawn_text_point_mm(callout) == pytest.approx(
            ordinate_ends_mm(callout)[1])

    def test_a_synthetic_span_pins_the_leader(self):
        callout = PresentationCallout(
            kind=KIND_DIMENSION,
            label='ORDINATE A–B 40',
            face_id='A–B',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(40.0, 20.0, 2.5),
            value_text='40.000',
            dimension_kind=DimensionKind.ORDINATE,
        )
        assert is_ordinate(callout)
        start, end = ordinate_ends_mm(callout)
        assert start == pytest.approx((40.0, 20.0, 2.5))
        assert end == pytest.approx((40.0, 28.0, 2.5))
        assert drawn_text_point_mm(callout) == pytest.approx(end)
        assert world_label(callout).text == '40.000'

    def test_a_negative_declaration_letters_absolute(self):
        part = _plate('view_ord_neg')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.ORDINATE, -40.0 * mm, to='Boss1.side_1')
        (callout,) = callouts_from_part(part)
        assert is_ordinate(callout)
        assert callout.value_text == '40.000'
        assert '-' not in callout.value_text

    def test_plus_minus_still_follows_the_value(self):
        part = _plate('view_ord_pm')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.ORDINATE, 40.0 * mm, to='Boss1.side_1',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_ordinate(callout)
        assert callout.value_text.startswith('40.000')
        assert '±0.100' in callout.value_text
        strokes = plus_minus_from_callout(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}

    def test_a_linear_location_is_not_the_ordinate(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_ordinate(callout) is False
        assert ordinate_ends_mm(callout) is None
        assert ordinate_leader_from_callout(callout) == ()
        assert arrows_from_callout(callout)

    def test_a_baseline_is_not_the_ordinate(self):
        part = _plate('view_base_not_ord')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.BASELINE, 40.0 * mm, to='Boss1.side_1')
        (callout,) = callouts_from_part(part)
        assert is_ordinate(callout) is False
        assert is_baseline(callout)
        assert callout.dimension_kind is DimensionKind.BASELINE
        assert ordinate_leader_from_callout(callout) == ()
        assert arrows_from_callout(callout)
        assert dimension_line_from_callout(callout)

    def test_author_present_at_runs_the_leader_to_the_letters(self):
        part = _ordinate_width()
        part.named_face('Boss1.side_3').present_at((20.0, 40.0, 2.5))
        (callout,) = callouts_from_part(part)
        ends = ordinate_ends_mm(callout)
        (leader,) = ordinate_leader_from_callout(callout)
        assert is_ordinate(callout)
        assert callout.text_point == pytest.approx((20.0, 40.0, 2.5))
        assert ends is not None
        assert ends[0] == pytest.approx(callout.point2)
        assert ends[1] == pytest.approx(callout.text_point)
        assert leader.end == pytest.approx(callout.text_point)
        assert drawn_text_point_mm(callout) == pytest.approx(callout.text_point)

    def test_the_drawing_walks_the_same_ordinate(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _ordinate_width()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_ordinate(from_drawing[0])
        assert ordinate_leader_from_callout(from_drawing[0]) == (
            ordinate_leader_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == '40.000'


def _ordinate_width(part=None) -> Part:
    """40 mm X ordinate — left (side_3) origin, right (side_1) feature."""
    part = part or _plate('view_ord')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.ORDINATE, 40.0 * mm, to='Boss1.side_1')
    return part


class TestBaseline:
    """3D Y14.5 §1.8.15 baseline stack. Not full D7.

    Shared-origin level offset, extensions, dimension
    line, inward arrows. Linear furniture (#774 / #776
    / #792), circular leader (#799), hole-callout
    stack (#808), angular arc (#806), through-line
    diameter (#815), ordinate (#821), and chain
    (Y14.5 §1.8.14) stay on their own forms.
    DualBrep / CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_baseline_kind_is_the_level_offset_span(self):
        part = _baseline_width()
        (callout,) = callouts_from_part(part)
        assert is_baseline(callout)
        assert is_ordinate(callout) is False
        assert is_circular_leader(callout) is False
        assert is_hole_callout(callout) is False
        assert is_angular_kind(callout) is False
        assert is_through_line_diameter(callout) is False
        assert is_chain(callout) is False
        assert is_narrow_span(callout) is False
        assert callout.dimension_kind is DimensionKind.BASELINE
        assert callout.baseline_level == 0
        assert callout.point2 is not None
        assert callout.value_text == '40.000'
        assert 'BASELINE' in callout.label
        assert baseline_offset_mm(callout) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)

    def test_the_span_sits_at_the_sheet_base_offset(self):
        part = _baseline_width()
        (callout,) = callouts_from_part(part)
        ends = baseline_ends_mm(callout)
        (drawn,) = baseline_span_from_callout(callout)
        (world,) = world_strokes(callout)
        assert ends is not None
        a, b = ends
        outward = _baseline_outward_of(callout)
        assert math.dist(a, callout.origin) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert math.dist(b, callout.point2) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert a == pytest.approx(_offset_expected(
            callout.origin, outward, BASELINE_BASE_OFFSET_MM))
        assert b == pytest.approx(_offset_expected(
            callout.point2, outward, BASELINE_BASE_OFFSET_MM))
        assert drawn.role == ROLE_SPAN
        assert drawn.start == pytest.approx(a)
        assert drawn.end == pytest.approx(b)
        assert world.role == ROLE_SPAN
        assert world.start == pytest.approx(tuple(c / 1000.0 for c in a))
        assert world.end == pytest.approx(tuple(c / 1000.0 for c in b))
        # Placement attach is still the origin → derived-text ray.
        assert callout.leader() == (callout.origin, callout.text_point)
        assert callout.leader() != (a, b)

    def test_extensions_and_inward_arrows_follow_the_stack(self):
        part = _baseline_width()
        (callout,) = callouts_from_part(part)
        extensions = extensions_from_callout(callout)
        arrows = arrows_from_callout(callout)
        assert len(extensions) == 2
        assert {s.role for s in extensions} == {ROLE_EXTENSION}
        assert len(arrows) == 2
        assert {a.role for a in arrows} == {ROLE_SPAN}
        ends = baseline_ends_mm(callout)
        tips = {a.tip for a in arrows}
        assert ends[0] in tips or any(
            pytest.approx(ends[0]) == tip for tip in tips)
        assert any(pytest.approx(ends[0]) == a.tip for a in arrows)
        assert any(pytest.approx(ends[1]) == a.tip for a in arrows)
        for stroke in extensions:
            length = math.dist(stroke.start, stroke.end)
            assert length == pytest.approx(
                BASELINE_BASE_OFFSET_MM + EXTENSION_OVERSHOOT_MM
                - EXTENSION_GAP_MM)
        assert {s.role for s in world_strokes(callout)} == {ROLE_SPAN}
        assert value_leader_from_callout(callout) == ()

    def test_the_overlay_letters_the_absolute_value(self):
        part = _baseline_width()
        (callout,) = callouts_from_part(part)
        label = world_label(callout)
        point = drawn_text_point_mm(callout)
        ends = baseline_ends_mm(callout)
        outward = _baseline_outward_of(callout)
        mid = (
            0.5 * (ends[0][0] + ends[1][0]),
            0.5 * (ends[0][1] + ends[1][1]),
            0.5 * (ends[0][2] + ends[1][2]),
        )
        assert label.text == '40.000'
        assert label.text != callout.label
        assert 'BASELINE' in callout.label
        assert point == pytest.approx(_offset_expected(
            mid, outward, BASELINE_TEXT_GAP_MM))
        assert label.point == pytest.approx(
            tuple(c / 1000.0 for c in point))

    def test_siblings_on_the_same_axis_stack_by_span(self):
        near = PresentationCallout(
            kind=KIND_DIMENSION,
            label='BASELINE A–B 20',
            face_id='Boss1.side_3–Step1.side_1',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(20.0, 20.0, 2.5),
            value_text='20.000',
            dimension_kind=DimensionKind.BASELINE,
            baseline_level=0,
        )
        far = PresentationCallout(
            kind=KIND_DIMENSION,
            label='BASELINE A–C 40',
            face_id='Boss1.side_3–Boss1.side_1',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(40.0, 20.0, 2.5),
            value_text='40.000',
            dimension_kind=DimensionKind.BASELINE,
            baseline_level=0,
        )
        ranked = assign_baseline_levels((far, near))
        assert ranked[0].face_id == far.face_id
        assert ranked[1].face_id == near.face_id
        assert ranked[1].baseline_level == 0
        assert ranked[0].baseline_level == 1
        assert baseline_offset_mm(ranked[1]) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert baseline_offset_mm(ranked[0]) == pytest.approx(
            BASELINE_BASE_OFFSET_MM + BASELINE_LEVEL_STEP_MM)
        near_ends = baseline_ends_mm(ranked[1])
        far_ends = baseline_ends_mm(ranked[0])
        assert math.dist(near_ends[0], ranked[1].origin) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert math.dist(far_ends[0], ranked[0].origin) == pytest.approx(
            BASELINE_BASE_OFFSET_MM + BASELINE_LEVEL_STEP_MM)

    def test_a_stepped_part_ranks_same_axis_siblings(self):
        part = _stepped_baseline()
        callouts = callouts_from_part(part)
        assert len(callouts) == 2
        assert all(is_baseline(c) for c in callouts)
        by_face = {c.face_id: c for c in callouts}
        near = by_face['Boss1.side_3–Step1.side_1']
        far = by_face['Boss1.side_3–Boss1.side_1']
        assert near.baseline_level == 0
        assert far.baseline_level == 1
        assert baseline_offset_mm(near) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert baseline_offset_mm(far) == pytest.approx(
            BASELINE_BASE_OFFSET_MM + BASELINE_LEVEL_STEP_MM)
        assert math.dist(baseline_ends_mm(far)[0], far.origin) == pytest.approx(
            BASELINE_BASE_OFFSET_MM + BASELINE_LEVEL_STEP_MM)

    def test_a_different_axis_does_not_share_the_stack(self):
        along_x = PresentationCallout(
            kind=KIND_DIMENSION,
            label='BASELINE X 40',
            face_id='Boss1.side_3–Boss1.side_1',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(40.0, 20.0, 2.5),
            value_text='40.000',
            dimension_kind=DimensionKind.BASELINE,
        )
        along_y = PresentationCallout(
            kind=KIND_DIMENSION,
            label='BASELINE Y 40',
            face_id='Boss1.side_3–Boss1.side_2',
            origin=(0.0, 20.0, 2.5),
            text_point=(10.0, 20.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(0.0, 40.0, 2.5),
            value_text='40.000',
            dimension_kind=DimensionKind.BASELINE,
        )
        ranked = assign_baseline_levels((along_x, along_y))
        assert ranked[0].baseline_level == 0
        assert ranked[1].baseline_level == 0
        assert baseline_offset_mm(ranked[0]) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert baseline_offset_mm(ranked[1]) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)

    def test_a_negative_declaration_letters_absolute(self):
        part = _plate('view_base_neg')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.BASELINE, -40.0 * mm, to='Boss1.side_1')
        (callout,) = callouts_from_part(part)
        assert is_baseline(callout)
        assert callout.value_text == '40.000'
        assert '-' not in callout.value_text

    def test_plus_minus_still_follows_the_value(self):
        part = _plate('view_base_pm')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.BASELINE, 40.0 * mm, to='Boss1.side_1',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_baseline(callout)
        assert callout.value_text.startswith('40.000')
        assert '±0.100' in callout.value_text
        strokes = plus_minus_from_callout(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}

    def test_a_linear_location_is_not_the_baseline(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_baseline(callout) is False
        assert baseline_ends_mm(callout) is None
        assert baseline_span_from_callout(callout) == ()
        assert baseline_offset_mm(callout) is None

    def test_an_ordinate_is_not_the_baseline(self):
        part = _ordinate_width()
        (callout,) = callouts_from_part(part)
        assert is_baseline(callout) is False
        assert is_ordinate(callout)
        assert baseline_span_from_callout(callout) == ()

    def test_author_present_at_keeps_the_letters(self):
        part = _baseline_width()
        part.named_face('Boss1.side_3').present_at((20.0, 40.0, 2.5))
        (callout,) = callouts_from_part(part)
        assert is_baseline(callout)
        assert callout.text_point == pytest.approx((20.0, 40.0, 2.5))
        assert drawn_text_point_mm(callout) == pytest.approx(
            callout.text_point)
        ends = baseline_ends_mm(callout)
        assert ends is not None
        assert math.dist(ends[0], callout.origin) == pytest.approx(
            BASELINE_BASE_OFFSET_MM)
        assert world_label(callout).text == '40.000'

    def test_the_drawing_walks_the_same_baseline(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _baseline_width()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_baseline(from_drawing[0])
        assert baseline_span_from_callout(from_drawing[0]) == (
            baseline_span_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == '40.000'


class TestChain:
    """3D Y14.5 §1.8.14 chain form. Not full D7.

    End-to-end siblings at one offset, extensions,
    dimension line, inward arrows, incremental value.
    Linear furniture (#774 / #776 / #792), circular
    leader (#799), hole-callout stack (#808), angular
    arc (#806), through-line diameter (#815),
    ordinate (#821), and baseline stack (#830) stay
    on their own forms. DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_chain_kind_is_the_shared_offset_span(self):
        part = _chain_width()
        (callout,) = callouts_from_part(part)
        assert is_chain(callout)
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert is_circular_leader(callout) is False
        assert is_hole_callout(callout) is False
        assert is_angular_kind(callout) is False
        assert is_through_line_diameter(callout) is False
        assert is_narrow_span(callout) is False
        assert callout.dimension_kind is DimensionKind.CHAIN
        assert callout.point2 is not None
        assert callout.value_text == '40.000'
        assert 'CHAIN' in callout.label
        assert chain_offset_mm(callout) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)

    def test_the_span_sits_at_the_sheet_base_offset(self):
        part = _chain_width()
        (callout,) = callouts_from_part(part)
        ends = chain_ends_mm(callout)
        (drawn,) = chain_span_from_callout(callout)
        (world,) = world_strokes(callout)
        assert ends is not None
        a, b = ends
        outward = _chain_outward_of(callout)
        assert math.dist(a, callout.origin) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        assert math.dist(b, callout.point2) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        assert a == pytest.approx(_offset_expected(
            callout.origin, outward, CHAIN_BASE_OFFSET_MM))
        assert b == pytest.approx(_offset_expected(
            callout.point2, outward, CHAIN_BASE_OFFSET_MM))
        assert drawn.role == ROLE_SPAN
        assert drawn.start == pytest.approx(a)
        assert drawn.end == pytest.approx(b)
        assert world.role == ROLE_SPAN
        assert world.start == pytest.approx(tuple(c / 1000.0 for c in a))
        assert world.end == pytest.approx(tuple(c / 1000.0 for c in b))
        # Placement attach is still the origin → derived-text ray.
        assert callout.leader() == (callout.origin, callout.text_point)
        assert callout.leader() != (a, b)

    def test_extensions_and_inward_arrows_follow_the_line(self):
        part = _chain_width()
        (callout,) = callouts_from_part(part)
        extensions = extensions_from_callout(callout)
        arrows = arrows_from_callout(callout)
        assert len(extensions) == 2
        assert {s.role for s in extensions} == {ROLE_EXTENSION}
        assert len(arrows) == 2
        assert {a.role for a in arrows} == {ROLE_SPAN}
        ends = chain_ends_mm(callout)
        assert any(pytest.approx(ends[0]) == a.tip for a in arrows)
        assert any(pytest.approx(ends[1]) == a.tip for a in arrows)
        for stroke in extensions:
            length = math.dist(stroke.start, stroke.end)
            assert length == pytest.approx(
                CHAIN_BASE_OFFSET_MM + EXTENSION_OVERSHOOT_MM
                - EXTENSION_GAP_MM)
        assert {s.role for s in world_strokes(callout)} == {ROLE_SPAN}
        assert value_leader_from_callout(callout) == ()

    def test_the_overlay_letters_the_incremental_value(self):
        part = _chain_width()
        (callout,) = callouts_from_part(part)
        label = world_label(callout)
        point = drawn_text_point_mm(callout)
        ends = chain_ends_mm(callout)
        outward = _chain_outward_of(callout)
        mid = (
            0.5 * (ends[0][0] + ends[1][0]),
            0.5 * (ends[0][1] + ends[1][1]),
            0.5 * (ends[0][2] + ends[1][2]),
        )
        assert label.text == '40.000'
        assert label.text != callout.label
        assert 'CHAIN' in callout.label
        assert point == pytest.approx(_offset_expected(
            mid, outward, CHAIN_TEXT_GAP_MM))
        assert label.point == pytest.approx(
            tuple(c / 1000.0 for c in point))

    def test_siblings_on_the_same_axis_share_one_offset(self):
        near = PresentationCallout(
            kind=KIND_DIMENSION,
            label='CHAIN A–B 20',
            face_id='Boss1.side_3–Step1.side_1',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(20.0, 20.0, 2.5),
            value_text='20.000',
            dimension_kind=DimensionKind.CHAIN,
        )
        far = PresentationCallout(
            kind=KIND_DIMENSION,
            label='CHAIN B–C 20',
            face_id='Step1.side_1–Boss1.side_1',
            origin=(20.0, 20.0, 2.5),
            text_point=(20.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(40.0, 20.0, 2.5),
            value_text='20.000',
            dimension_kind=DimensionKind.CHAIN,
        )
        assert chain_offset_mm(near) == pytest.approx(CHAIN_BASE_OFFSET_MM)
        assert chain_offset_mm(far) == pytest.approx(CHAIN_BASE_OFFSET_MM)
        near_ends = chain_ends_mm(near)
        far_ends = chain_ends_mm(far)
        assert math.dist(near_ends[0], near.origin) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        assert math.dist(far_ends[0], far.origin) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        # End-to-end: the near feature tip meets the far origin tip.
        assert near_ends[1] == pytest.approx(far_ends[0])
        # Not the #830 stack — both rows sit at the same offset.
        assert baseline_offset_mm(near) is None
        assert baseline_offset_mm(far) is None
        aligned = assign_chain_alignment((near, far))
        assert aligned[0].chain_outward == pytest.approx(aligned[1].chain_outward)
        assert chain_ends_mm(aligned[0])[1] == pytest.approx(
            chain_ends_mm(aligned[1])[0])

    def test_a_stepped_part_keeps_adjacent_siblings_on_one_line(self):
        part = _stepped_chain()
        callouts = callouts_from_part(part)
        assert len(callouts) == 2
        assert all(is_chain(c) for c in callouts)
        assert all(is_baseline(c) is False for c in callouts)
        by_face = {c.face_id: c for c in callouts}
        first = by_face['Boss1.side_3–Step1.side_1']
        second = by_face['Step1.side_1–Boss1.side_1']
        assert first.value_text == '20.000'
        assert second.value_text == '20.000'
        assert chain_offset_mm(first) == pytest.approx(CHAIN_BASE_OFFSET_MM)
        assert chain_offset_mm(second) == pytest.approx(CHAIN_BASE_OFFSET_MM)
        assert math.dist(chain_ends_mm(first)[0], first.origin) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        assert math.dist(
            chain_ends_mm(second)[0], second.origin) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        # Same-axis siblings share one outward — they meet
        # at the intermediate feature instead of flipping.
        assert first.chain_outward == pytest.approx(second.chain_outward)
        first_ends = chain_ends_mm(first)
        second_ends = chain_ends_mm(second)
        assert first_ends[1] == pytest.approx(second_ends[0])
        # Baseline would have stacked the farther span.
        assert first.baseline_level is None
        assert second.baseline_level is None

    def test_a_shared_origin_pair_still_does_not_stack(self):
        """Same origin, two features — chain still shares one offset."""
        near = PresentationCallout(
            kind=KIND_DIMENSION,
            label='CHAIN A–B 20',
            face_id='Boss1.side_3–Step1.side_1',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(20.0, 20.0, 2.5),
            value_text='20.000',
            dimension_kind=DimensionKind.CHAIN,
        )
        far = PresentationCallout(
            kind=KIND_DIMENSION,
            label='CHAIN A–C 40',
            face_id='Boss1.side_3–Boss1.side_1',
            origin=(0.0, 20.0, 2.5),
            text_point=(0.0, 30.0, 2.5),
            normal=(-1.0, 0.0, 0.0),
            in_plane_x=(0.0, 1.0, 0.0),
            point2=(40.0, 20.0, 2.5),
            value_text='40.000',
            dimension_kind=DimensionKind.CHAIN,
        )
        ranked = assign_baseline_levels((far, near))
        assert ranked[0].baseline_level is None
        assert ranked[1].baseline_level is None
        assert chain_offset_mm(ranked[0]) == pytest.approx(CHAIN_BASE_OFFSET_MM)
        assert chain_offset_mm(ranked[1]) == pytest.approx(CHAIN_BASE_OFFSET_MM)

    def test_a_negative_declaration_letters_absolute(self):
        part = _plate('view_chain_neg')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.CHAIN, -40.0 * mm, to='Boss1.side_1')
        (callout,) = callouts_from_part(part)
        assert is_chain(callout)
        assert callout.value_text == '40.000'
        assert '-' not in callout.value_text

    def test_plus_minus_still_follows_the_value(self):
        part = _plate('view_chain_pm')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.CHAIN, 40.0 * mm, to='Boss1.side_1',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_chain(callout)
        assert callout.value_text.startswith('40.000')
        assert '±0.100' in callout.value_text
        strokes = plus_minus_from_callout(callout)
        assert strokes
        assert {s.role for s in strokes} == {ROLE_PLUS_MINUS}

    def test_a_linear_location_is_not_the_chain(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_chain(callout) is False
        assert chain_ends_mm(callout) is None
        assert chain_span_from_callout(callout) == ()
        assert chain_offset_mm(callout) is None

    def test_a_baseline_is_not_the_chain(self):
        part = _baseline_width()
        (callout,) = callouts_from_part(part)
        assert is_chain(callout) is False
        assert is_baseline(callout)
        assert chain_span_from_callout(callout) == ()

    def test_an_ordinate_is_not_the_chain(self):
        part = _ordinate_width()
        (callout,) = callouts_from_part(part)
        assert is_chain(callout) is False
        assert is_ordinate(callout)
        assert chain_span_from_callout(callout) == ()

    def test_author_present_at_keeps_the_letters(self):
        part = _chain_width()
        part.named_face('Boss1.side_3').present_at((20.0, 40.0, 2.5))
        (callout,) = callouts_from_part(part)
        assert is_chain(callout)
        assert callout.text_point == pytest.approx((20.0, 40.0, 2.5))
        assert drawn_text_point_mm(callout) == pytest.approx(
            callout.text_point)
        ends = chain_ends_mm(callout)
        assert ends is not None
        assert math.dist(ends[0], callout.origin) == pytest.approx(
            CHAIN_BASE_OFFSET_MM)
        assert world_label(callout).text == '40.000'

    def test_the_drawing_walks_the_same_chain(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _chain_width()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_chain(from_drawing[0])
        assert chain_span_from_callout(from_drawing[0]) == (
            chain_span_from_callout(from_part[0]))
        assert world_strokes(from_drawing[0]) == world_strokes(from_part[0])
        assert world_label(from_drawing[0]).text == '40.000'


class TestBasic:
    """3D Y14.5 §1.3.23 theoretically exact box. Not full D7.

    A ``basic=True`` linear location keeps the existing
    offset-span furniture and adds a rectangle around the
    printed value. Chain (#834), baseline (#830), ordinate
    (#821), through-line diameter (#815), and hole-callout
    (#808) stay on their own forms. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_basic_kind_is_boxed_on_the_printed_value(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert is_through_line_diameter(callout) is False
        assert is_hole_callout(callout) is False
        assert callout.basic is True
        assert callout.value_text == '5.000'
        assert 'BASIC' in callout.label
        assert world_label(callout).text == '5.000'
        edges = basic_box_from_callout(callout)
        assert len(edges) == 4
        assert {s.role for s in edges} == {ROLE_BASIC_BOX}

    def test_the_box_is_centred_on_the_letters(self):
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT

        part = _basic_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        edges = basic_box_from_callout(callout)
        xs = [p[0] for s in edges for p in (s.start, s.end)]
        ys = [p[1] for s in edges for p in (s.start, s.end)]
        zs = [p[2] for s in edges for p in (s.start, s.end)]
        assert origin is not None
        assert sum(xs) / len(xs) == pytest.approx(origin[0])
        assert sum(ys) / len(ys) == pytest.approx(origin[1])
        assert sum(zs) / len(zs) == pytest.approx(origin[2])
        width = math.dist(edges[0].start, edges[0].end)
        height = math.dist(edges[1].start, edges[1].end)
        from kenforma.geometry.presentation_view import _estimated_value_width_mm
        assert width == pytest.approx(
            _estimated_value_width_mm(callout.value_text)
            + 2.0 * BASIC_BOX_PAD_X_MM)
        assert height == pytest.approx(
            float(DIM_TEXT_HEIGHT) + 2.0 * BASIC_BOX_PAD_Y_MM)

    def test_the_box_sits_in_the_annotation_plane(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        for stroke in basic_box_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - origin[0],
                    point[1] - origin[1],
                    point[2] - origin[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_the_helper_is_the_named_rectangle(self):
        origin = (0.0, 0.0, 0.0)
        edges = basic_box_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, height=4.0)
        assert edges is not None
        assert len(edges) == 4
        assert edges[0][0] == pytest.approx((-5.0, -2.0, 0.0))
        assert edges[0][1] == pytest.approx((5.0, -2.0, 0.0))
        assert edges[2][0] == pytest.approx((5.0, 2.0, 0.0))
        assert edges[2][1] == pytest.approx((-5.0, 2.0, 0.0))

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert basic_box_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, height=4.0) is None
        assert basic_box_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0, height=4.0) is None

    def test_a_linear_without_basic_has_no_box(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_basic(callout) is False
        assert callout.basic is False
        assert basic_box_from_callout(callout) == ()
        assert world_basic_box(callout) == ()
        assert 'BASIC' not in callout.label

    def test_a_datum_and_a_tolerance_have_no_basic_box(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_basic_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_basic(callout) is False
            assert basic_box_from_callout(callout) == ()

    def test_a_chain_without_basic_is_not_boxed(self):
        part = _chain_width()
        (callout,) = callouts_from_part(part)
        assert is_chain(callout)
        assert is_basic(callout) is False
        assert basic_box_from_callout(callout) == ()

    def test_world_basic_box_is_metres(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        drawn = basic_box_from_callout(callout)
        world = world_basic_box(callout)
        assert len(world) == 4
        assert world[0].role == ROLE_BASIC_BOX
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_boxes_the_letters(self):
        part = _basic_height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert callout.text_point == pytest.approx((35.0, 10.0, 15.0))
        origin = drawn_text_point_mm(callout)
        # 5 mm height is a narrow span — letters leave the
        # measured extent. The box follows that drawn point,
        # not the author attach.
        assert origin is not None
        edges = basic_box_from_callout(callout)
        assert len(edges) == 4
        xs = [p[0] for s in edges for p in (s.start, s.end)]
        ys = [p[1] for s in edges for p in (s.start, s.end)]
        zs = [p[2] for s in edges for p in (s.start, s.end)]
        assert sum(xs) / len(xs) == pytest.approx(origin[0])
        assert sum(ys) / len(ys) == pytest.approx(origin[1])
        assert sum(zs) / len(zs) == pytest.approx(origin[2])

    def test_the_drawing_walks_the_same_box(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _basic_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_basic(from_drawing[0])
        assert basic_box_from_callout(from_drawing[0]) == (
            basic_box_from_callout(from_part[0]))
        assert world_basic_box(from_drawing[0]) == world_basic_box(from_part[0])
        assert world_label(from_drawing[0]).text == '5.000'


def _basic_height(part=None) -> Part:
    """5 mm height declared theoretically exact."""
    part = part or _plate('view_basic')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom', basic=True)
    return part


def _chain_width(part=None) -> Part:
    """40 mm X chain — left (side_3) to right (side_1)."""
    part = part or _plate('view_chain')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.CHAIN, 40.0 * mm, to='Boss1.side_1')
    return part


def _stepped_chain() -> Part:
    """20 mm step + 20 mm remainder, adjacent faces."""
    part = _plate('view_chain_step')

    @part.sketch(part.offset_plane(part.XY_plane, offset=5.0 * mm))
    def step(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(20.0 * mm, 0.0 * mm)
        C = sk.point(20.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 20.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(step, depth=5.0 * mm, name='Step1')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.CHAIN, 20.0 * mm, to='Step1.side_1')
    part.named_face('Step1.side_1').dimension(
        DimensionKind.CHAIN, 20.0 * mm, to='Boss1.side_1')
    return part


def _chain_outward_of(callout):
    from kenforma.geometry.presentation_view import _outward_offset
    resolved = _outward_offset(
        callout.origin, callout.point2, callout.text_point)
    if resolved is not None:
        return resolved[0]
    raise AssertionError('chain fixture lost its perpendicular')


def _baseline_width(part=None) -> Part:
    """40 mm X baseline — left (side_3) origin, right (side_1) feature."""
    part = part or _plate('view_base')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.BASELINE, 40.0 * mm, to='Boss1.side_1')
    return part


def _stepped_baseline() -> Part:
    """20 mm step + 40 mm plate wall, shared left origin."""
    part = _plate('view_base_step')

    @part.sketch(part.offset_plane(part.XY_plane, offset=5.0 * mm))
    def step(sk):
        A = sk.point(0.0 * mm,  0.0 * mm)
        B = sk.point(20.0 * mm, 0.0 * mm)
        C = sk.point(20.0 * mm, 40.0 * mm)
        D = sk.point(0.0 * mm,  40.0 * mm)
        L1, L2 = sk.line(A, B), sk.line(B, C)
        L3, L4 = sk.line(C, D), sk.line(D, A)
        sk.constrain(
            sk.coincident(A, sk.origin),
            sk.horizontal(L1), sk.horizontal(L3),
            sk.vertical(L2),   sk.vertical(L4),
            sk.length(L1) == 20.0 * mm,
            sk.length(L2) == 40.0 * mm,
        )
        return sk

    part.extrude(step, depth=5.0 * mm, name='Step1')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.BASELINE, 20.0 * mm, to='Step1.side_1')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.BASELINE, 40.0 * mm, to='Boss1.side_1')
    return part


def _baseline_outward_of(callout):
    from kenforma.geometry.presentation_view import _outward_offset
    resolved = _outward_offset(
        callout.origin, callout.point2, callout.text_point)
    if resolved is not None:
        return resolved[0]
    raise AssertionError('baseline fixture lost its perpendicular')


def _offset_expected(origin, direction, distance):
    return (
        origin[0] + distance * direction[0],
        origin[1] + distance * direction[1],
        origin[2] + distance * direction[2],
    )


class TestOrigin:
    """3D Y14.5 §1.8.12 dimension-origin circle. Not full D7.

    An ``ORIGIN`` two-face location keeps the existing
    offset-span furniture and replaces the origin-end
    arrowhead with an open circle. Chain (#834), baseline
    (#830), ordinate (#821), through-line diameter (#815),
    and the basic box (#841) stay on their own forms.
    DualBrep / CADFS / Decision 9 / binary DWG+ODA unchanged.
    """

    def test_an_origin_kind_paints_the_circle_not_an_arrow(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert is_through_line_diameter(callout) is False
        assert is_basic(callout) is False
        assert callout.dimension_kind is DimensionKind.ORIGIN
        assert callout.value_text == '40.000'
        assert 'ORIGIN' in callout.label
        assert world_label(callout).text == '40.000'
        edges = origin_circle_from_callout(callout)
        assert len(edges) >= 3
        assert {s.role for s in edges} == {ROLE_ORIGIN}
        arrows = arrows_from_callout(callout)
        assert len(arrows) == 1
        assert arrows[0].role == ROLE_SPAN

    def test_the_circle_is_centred_on_the_origin_tip(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        center = origin_center_mm(callout)
        ends = offset_span_mm(callout)
        assert center is not None
        assert ends is not None
        assert center == pytest.approx(ends[0])
        radius = 0.5 * ORIGIN_CIRCLE_DIAMETER_MM
        for stroke in origin_circle_from_callout(callout):
            assert math.dist(stroke.start, center) == pytest.approx(radius)
            assert math.dist(stroke.end, center) == pytest.approx(radius)
        arrows = arrows_from_callout(callout)
        assert arrows[0].tip == pytest.approx(ends[1])
        assert math.dist(arrows[0].tip, center) > radius

    def test_the_circle_sits_in_the_annotation_plane(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        center = origin_center_mm(callout)
        for stroke in origin_circle_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - center[0],
                    point[1] - center[1],
                    point[2] - center[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_the_circle_is_closed(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        edges = origin_circle_from_callout(callout)
        assert edges[0].start == pytest.approx(edges[-1].end)

    def test_the_helper_is_the_named_circle(self):
        origin = (0.0, 0.0, 0.0)
        edges = origin_circle_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            diameter=4.0)
        assert edges is not None
        assert len(edges) >= 3
        for start, end in edges:
            assert math.dist(start, origin) == pytest.approx(2.0)
            assert math.dist(end, origin) == pytest.approx(2.0)
        assert edges[0][0] == pytest.approx(edges[-1][1])

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert origin_circle_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            diameter=4.0) is None
        assert origin_circle_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            diameter=0.0) is None

    def test_a_linear_has_no_origin_circle(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_origin(callout) is False
        assert origin_circle_from_callout(callout) == ()
        assert world_origin_circle(callout) == ()
        assert origin_center_mm(callout) is None

    def test_a_datum_and_a_tolerance_have_no_origin_circle(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_origin_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_origin(callout) is False
            assert origin_circle_from_callout(callout) == ()

    def test_a_chain_is_not_an_origin(self):
        part = _chain_width()
        (callout,) = callouts_from_part(part)
        assert is_chain(callout)
        assert is_origin(callout) is False
        assert origin_circle_from_callout(callout) == ()

    def test_world_origin_circle_is_metres(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        drawn = origin_circle_from_callout(callout)
        world = world_origin_circle(callout)
        assert len(world) == len(drawn)
        assert world[0].role == ROLE_ORIGIN
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_marks_the_origin_face(self):
        part = _origin_width()
        part.named_face('Boss1.side_3').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert callout.text_point == pytest.approx((35.0, 10.0, 15.0))
        center = origin_center_mm(callout)
        ends = offset_span_mm(callout)
        assert center == pytest.approx(ends[0])
        edges = origin_circle_from_callout(callout)
        assert len(edges) >= 3

    def test_the_drawing_walks_the_same_circle(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _origin_width()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_origin(from_drawing[0])
        assert origin_circle_from_callout(from_drawing[0]) == (
            origin_circle_from_callout(from_part[0]))
        assert world_origin_circle(from_drawing[0]) == (
            world_origin_circle(from_part[0]))
        assert world_label(from_drawing[0]).text == '40.000'

    def test_a_negative_nominal_still_letters_the_span(self):
        part = _plate('view_origin_signed')
        part.named_face('Boss1.side_3').dimension(
            DimensionKind.ORIGIN, -40.0 * mm, to='Boss1.side_1')
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert callout.value_text == '40.000'
        assert world_label(callout).text == '40.000'


def _origin_width(part=None) -> Part:
    """40 mm X origin — left (side_3) is the marked end."""
    part = part or _plate('view_origin')
    part.named_face('Boss1.side_3').dimension(
        DimensionKind.ORIGIN, 40.0 * mm, to='Boss1.side_1')
    return part


class TestReference:
    """3D Y14.5 §1.7.6 informational parentheses. Not full D7.

    A ``reference=True`` linear location keeps the existing
    offset-span furniture and adds parentheses around the
    printed value. Origin (#846), basic box (#841), chain
    (#834), baseline (#830), and ordinate (#821) stay on
    their own forms. DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_a_reference_kind_is_parenthesised_on_the_printed_value(self):
        part = _reference_height()
        (callout,) = callouts_from_part(part)
        assert is_reference(callout)
        assert is_basic(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.reference is True
        assert callout.basic is False
        assert callout.value_text == '5.000'
        assert 'REF' in callout.label
        assert world_label(callout).text == '(5.000)'
        edges = reference_parens_from_callout(callout)
        assert len(edges) >= 6
        assert {s.role for s in edges} == {ROLE_REFERENCE}
        assert plus_minus_from_callout(callout) == ()

    def test_the_parens_sit_outside_the_letters(self):
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
        from kenforma.geometry.presentation_view import (
            _estimated_value_width_mm,
        )

        part = _reference_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        edges = reference_parens_from_callout(callout)
        assert origin is not None
        width = (
            _estimated_value_width_mm(callout.value_text)
            + 2.0 * REFERENCE_PAREN_PAD_X_MM)
        height = float(DIM_TEXT_HEIGHT) + 2.0 * REFERENCE_PAREN_PAD_Y_MM
        radius = 0.5 * height
        half_w = 0.5 * width
        x_u = callout.in_plane_x
        left_center = (
            origin[0] - (half_w + radius) * x_u[0],
            origin[1] - (half_w + radius) * x_u[1],
            origin[2] - (half_w + radius) * x_u[2],
        )
        right_center = (
            origin[0] + (half_w + radius) * x_u[0],
            origin[1] + (half_w + radius) * x_u[1],
            origin[2] + (half_w + radius) * x_u[2],
        )
        mid = len(edges) // 2
        for stroke in edges[:mid]:
            assert math.dist(stroke.start, left_center) == pytest.approx(
                radius)
            assert math.dist(stroke.end, left_center) == pytest.approx(
                radius)
        for stroke in edges[mid:]:
            assert math.dist(stroke.start, right_center) == pytest.approx(
                radius)
            assert math.dist(stroke.end, right_center) == pytest.approx(
                radius)

    def test_the_parens_sit_in_the_annotation_plane(self):
        part = _reference_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        for stroke in reference_parens_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - origin[0],
                    point[1] - origin[1],
                    point[2] - origin[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_the_helper_is_the_named_pair(self):
        origin = (0.0, 0.0, 0.0)
        edges = reference_parens_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, height=4.0)
        assert edges is not None
        assert len(edges) >= 6
        radius = 2.0
        left_center = (-7.0, 0.0, 0.0)
        right_center = (7.0, 0.0, 0.0)
        mid = len(edges) // 2
        for start, end in edges[:mid]:
            assert math.dist(start, left_center) == pytest.approx(radius)
            assert math.dist(end, left_center) == pytest.approx(radius)
        for start, end in edges[mid:]:
            assert math.dist(start, right_center) == pytest.approx(radius)
            assert math.dist(end, right_center) == pytest.approx(radius)
        # Left paren opens +x (bulge is the leftmost point).
        left_xs = [p[0] for s in edges[:mid] for p in s]
        assert min(left_xs) == pytest.approx(left_center[0] - radius)
        assert REFERENCE_PAREN_SWEEP_DEG == 140.0

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert reference_parens_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, height=4.0) is None
        assert reference_parens_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0, height=4.0) is None

    def test_a_linear_without_reference_has_no_parens(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_reference(callout) is False
        assert callout.reference is False
        assert reference_parens_from_callout(callout) == ()
        assert world_reference_parens(callout) == ()
        assert 'REF' not in callout.label
        assert world_label(callout).text != '(5.000)'

    def test_a_datum_and_a_tolerance_have_no_reference_parens(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_ref_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_reference(callout) is False
            assert reference_parens_from_callout(callout) == ()

    def test_a_basic_is_not_a_reference(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert is_reference(callout) is False
        assert reference_parens_from_callout(callout) == ()
        assert world_label(callout).text == '5.000'

    def test_an_origin_is_not_a_reference(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert is_reference(callout) is False
        assert reference_parens_from_callout(callout) == ()

    def test_world_reference_parens_are_metres(self):
        part = _reference_height()
        (callout,) = callouts_from_part(part)
        drawn = reference_parens_from_callout(callout)
        world = world_reference_parens(callout)
        assert len(world) == len(drawn)
        assert world[0].role == ROLE_REFERENCE
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_parentheses_the_letters(self):
        part = _reference_height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_reference(callout)
        assert callout.text_point == pytest.approx((35.0, 10.0, 15.0))
        origin = drawn_text_point_mm(callout)
        assert origin is not None
        edges = reference_parens_from_callout(callout)
        assert len(edges) >= 6
        assert world_label(callout).text == '(5.000)'

    def test_the_drawing_walks_the_same_parens(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _reference_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_reference(from_drawing[0])
        assert reference_parens_from_callout(from_drawing[0]) == (
            reference_parens_from_callout(from_part[0]))
        assert world_reference_parens(from_drawing[0]) == (
            world_reference_parens(from_part[0]))
        assert world_label(from_drawing[0]).text == '(5.000)'


def _reference_height(part=None) -> Part:
    """5 mm height declared informational (reference)."""
    part = part or _plate('view_ref')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        reference=True)
    return part


class TestLimit:
    """3D Y14.5 §1.7.5 high-low limit stack. Not full D7.

    A ``limit=True`` linear location keeps the existing
    offset-span furniture, letters the high-low dash, and
    paints a divider at the text point. Origin (#846),
    basic box (#841), chain (#834), baseline (#830),
    reference (#852), and the ± glyph (#745) stay on
    their own forms. DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_a_limit_kind_letters_the_high_low_dash(self):
        part = _limit_height()
        (callout,) = callouts_from_part(part)
        assert is_limit(callout)
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.limit is True
        assert callout.basic is False
        assert callout.reference is False
        assert callout.value_text == '5.100-4.900'
        assert 'LIMIT' in callout.label
        assert '5.100-4.900' in callout.label
        assert world_label(callout).text == '5.100-4.900'
        edges = limit_stack_from_callout(callout)
        assert len(edges) == 1
        assert {s.role for s in edges} == {ROLE_LIMIT}
        assert plus_minus_from_callout(callout) == ()

    def test_the_divider_sits_on_the_letters(self):
        from kenforma.geometry.presentation_view import (
            _estimated_value_width_mm,
        )

        part = _limit_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        (stroke,) = limit_stack_from_callout(callout)
        assert origin is not None
        width = (
            _estimated_value_width_mm(callout.value_text)
            + 2.0 * LIMIT_STACK_PAD_X_MM)
        assert math.dist(stroke.start, stroke.end) == pytest.approx(width)
        mid = _mid(stroke.start, stroke.end)
        assert mid == pytest.approx(origin)

    def test_the_divider_sits_in_the_annotation_plane(self):
        part = _limit_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        for stroke in limit_stack_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - origin[0],
                    point[1] - origin[1],
                    point[2] - origin[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_the_helper_is_the_named_rail(self):
        origin = (0.0, 0.0, 0.0)
        edges = limit_stack_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0)
        assert edges is not None
        assert len(edges) == 1
        start, end = edges[0]
        assert start == pytest.approx((-5.0, 0.0, 0.0))
        assert end == pytest.approx((5.0, 0.0, 0.0))

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert limit_stack_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0) is None
        assert limit_stack_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0) is None

    def test_a_linear_without_limit_has_no_divider(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_limit(callout) is False
        assert callout.limit is False
        assert limit_stack_from_callout(callout) == ()
        assert world_limit_stack(callout) == ()
        assert 'LIMIT' not in callout.label
        assert world_label(callout).text != '5.100-4.900'

    def test_a_plus_minus_without_limit_keeps_the_glyph(self):
        part = _plate('view_limit_pm')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_limit(callout) is False
        assert callout.limit is False
        assert '±0.100' in callout.value_text
        assert plus_minus_from_callout(callout)
        assert limit_stack_from_callout(callout) == ()

    def test_a_datum_and_a_tolerance_have_no_limit_stack(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_limit_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_limit(callout) is False
            assert limit_stack_from_callout(callout) == ()

    def test_a_basic_is_not_a_limit(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert is_limit(callout) is False
        assert limit_stack_from_callout(callout) == ()
        assert world_label(callout).text == '5.000'

    def test_a_reference_is_not_a_limit(self):
        part = _reference_height()
        (callout,) = callouts_from_part(part)
        assert is_reference(callout)
        assert is_limit(callout) is False
        assert limit_stack_from_callout(callout) == ()
        assert world_label(callout).text == '(5.000)'

    def test_an_origin_is_not_a_limit(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert is_limit(callout) is False
        assert limit_stack_from_callout(callout) == ()

    def test_world_limit_stack_is_metres(self):
        part = _limit_height()
        (callout,) = callouts_from_part(part)
        drawn = limit_stack_from_callout(callout)
        world = world_limit_stack(callout)
        assert len(world) == 1
        assert world[0].role == ROLE_LIMIT
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_divides_the_letters(self):
        part = _limit_height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_limit(callout)
        assert callout.text_point == pytest.approx((35.0, 10.0, 15.0))
        origin = drawn_text_point_mm(callout)
        assert origin is not None
        edges = limit_stack_from_callout(callout)
        assert len(edges) == 1
        assert world_label(callout).text == '5.100-4.900'

    def test_the_drawing_walks_the_same_stack(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _limit_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_limit(from_drawing[0])
        assert limit_stack_from_callout(from_drawing[0]) == (
            limit_stack_from_callout(from_part[0]))
        assert world_limit_stack(from_drawing[0]) == (
            world_limit_stack(from_part[0]))
        assert world_label(from_drawing[0]).text == '5.100-4.900'


def _limit_height(part=None) -> Part:
    """5 mm height declared as Y14.5 §1.7.5 limits."""
    part = part or _plate('view_limit')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        plus_minus=0.1 * mm, limit=True)
    return part


class TestNotToScale:
    """3D Y14.5 §1.7.12 not-to-scale underline. Not full D7.

    A ``not_to_scale=True`` linear location keeps the
    existing offset-span furniture and adds an underline
    under the printed value. Origin (#846), basic box
    (#841), chain (#834), baseline (#830), reference
    (#852), limit (#858), and the ± glyph (#745) stay
    on their own forms. DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_a_not_to_scale_kind_is_underlined_on_the_printed_value(self):
        part = _not_to_scale_height()
        (callout,) = callouts_from_part(part)
        assert is_not_to_scale(callout)
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.not_to_scale is True
        assert callout.basic is False
        assert callout.reference is False
        assert callout.limit is False
        assert callout.value_text == '5.000'
        assert 'NTS' in callout.label
        assert world_label(callout).text == '5.000'
        edges = not_to_scale_underline_from_callout(callout)
        assert len(edges) == 1
        assert {s.role for s in edges} == {ROLE_NOT_TO_SCALE}

    def test_the_underline_sits_under_the_letters(self):
        from kenforma.drawing.backend._styles import DIM_TEXT_HEIGHT
        from kenforma.geometry.presentation_view import (
            _estimated_value_width_mm,
        )

        part = _not_to_scale_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        (stroke,) = not_to_scale_underline_from_callout(callout)
        assert origin is not None
        width = (
            _estimated_value_width_mm(callout.value_text)
            + 2.0 * NOT_TO_SCALE_PAD_X_MM)
        drop = 0.5 * float(DIM_TEXT_HEIGHT) + NOT_TO_SCALE_GAP_MM
        assert math.dist(stroke.start, stroke.end) == pytest.approx(width)
        mid = _mid(stroke.start, stroke.end)
        y_dir = (
            callout.normal[1] * callout.in_plane_x[2]
            - callout.normal[2] * callout.in_plane_x[1],
            callout.normal[2] * callout.in_plane_x[0]
            - callout.normal[0] * callout.in_plane_x[2],
            callout.normal[0] * callout.in_plane_x[1]
            - callout.normal[1] * callout.in_plane_x[0],
        )
        length = math.sqrt(sum(v * v for v in y_dir))
        y_u = tuple(v / length for v in y_dir)
        expected = (
            origin[0] - drop * y_u[0],
            origin[1] - drop * y_u[1],
            origin[2] - drop * y_u[2],
        )
        assert mid == pytest.approx(expected)

    def test_the_underline_sits_in_the_annotation_plane(self):
        part = _not_to_scale_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        for stroke in not_to_scale_underline_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - origin[0],
                    point[1] - origin[1],
                    point[2] - origin[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_the_helper_is_the_named_underline(self):
        origin = (0.0, 0.0, 0.0)
        edges = not_to_scale_underline_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, drop=2.0)
        assert edges is not None
        assert len(edges) == 1
        start, end = edges[0]
        assert start == pytest.approx((-5.0, -2.0, 0.0))
        assert end == pytest.approx((5.0, -2.0, 0.0))

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert not_to_scale_underline_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, drop=2.0) is None
        assert not_to_scale_underline_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0, drop=2.0) is None
        assert not_to_scale_underline_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=10.0, drop=0.0) is None

    def test_a_linear_without_not_to_scale_has_no_underline(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_not_to_scale(callout) is False
        assert callout.not_to_scale is False
        assert not_to_scale_underline_from_callout(callout) == ()
        assert world_not_to_scale_underline(callout) == ()
        assert 'NTS' not in callout.label

    def test_a_plus_minus_with_not_to_scale_keeps_the_glyph(self):
        part = _plate('view_nts_pm')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm, not_to_scale=True)
        (callout,) = callouts_from_part(part)
        assert is_not_to_scale(callout)
        assert callout.not_to_scale is True
        assert '±0.100' in callout.value_text
        assert plus_minus_from_callout(callout)
        assert not_to_scale_underline_from_callout(callout)
        assert limit_stack_from_callout(callout) == ()

    def test_a_datum_and_a_tolerance_have_no_underline(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_nts_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_not_to_scale(callout) is False
            assert not_to_scale_underline_from_callout(callout) == ()

    def test_a_basic_is_not_not_to_scale(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert is_not_to_scale(callout) is False
        assert not_to_scale_underline_from_callout(callout) == ()
        assert world_label(callout).text == '5.000'

    def test_a_reference_is_not_not_to_scale(self):
        part = _reference_height()
        (callout,) = callouts_from_part(part)
        assert is_reference(callout)
        assert is_not_to_scale(callout) is False
        assert not_to_scale_underline_from_callout(callout) == ()
        assert world_label(callout).text == '(5.000)'

    def test_a_limit_is_not_not_to_scale(self):
        part = _limit_height()
        (callout,) = callouts_from_part(part)
        assert is_limit(callout)
        assert is_not_to_scale(callout) is False
        assert not_to_scale_underline_from_callout(callout) == ()
        assert world_label(callout).text == '5.100-4.900'

    def test_an_origin_is_not_not_to_scale(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert is_not_to_scale(callout) is False
        assert not_to_scale_underline_from_callout(callout) == ()

    def test_world_not_to_scale_underline_is_metres(self):
        part = _not_to_scale_height()
        (callout,) = callouts_from_part(part)
        drawn = not_to_scale_underline_from_callout(callout)
        world = world_not_to_scale_underline(callout)
        assert len(world) == 1
        assert world[0].role == ROLE_NOT_TO_SCALE
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_underlines_the_letters(self):
        part = _not_to_scale_height()
        part.named_face('Boss1.top').present_at((35.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_not_to_scale(callout)
        assert callout.text_point == pytest.approx((35.0, 10.0, 15.0))
        origin = drawn_text_point_mm(callout)
        assert origin is not None
        edges = not_to_scale_underline_from_callout(callout)
        assert len(edges) == 1
        assert world_label(callout).text == '5.000'

    def test_the_drawing_walks_the_same_underline(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _not_to_scale_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_not_to_scale(from_drawing[0])
        assert not_to_scale_underline_from_callout(from_drawing[0]) == (
            not_to_scale_underline_from_callout(from_part[0]))
        assert world_not_to_scale_underline(from_drawing[0]) == (
            world_not_to_scale_underline(from_part[0]))
        assert world_label(from_drawing[0]).text == '5.000'


class TestSingleLimit:
    """3D Y14.5 §5.5 single-limit MAX/MIN. Not full D7.

    A ``maximum=True`` / ``minimum=True`` linear location
    keeps the existing offset-span furniture and letters
    MAX or MIN after the printed value. Origin (#846),
    basic box (#841), chain (#834), baseline (#830),
    reference (#852), limit (#858), not-to-scale
    (#864), and the ± glyph (#745) stay on their own
    forms. DualBrep / CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_maximum_kind_letters_max_on_the_printed_value(self):
        part = _maximum_height()
        (callout,) = callouts_from_part(part)
        assert is_maximum(callout)
        assert is_minimum(callout) is False
        assert is_single_limit(callout)
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.maximum is True
        assert callout.minimum is False
        assert callout.basic is False
        assert callout.reference is False
        assert callout.limit is False
        assert callout.not_to_scale is False
        assert callout.value_text == '5.000 MAX'
        assert 'MAX' in callout.label
        assert world_label(callout).text == '5.000 MAX'
        assert plus_minus_from_callout(callout) == ()
        assert limit_stack_from_callout(callout) == ()
        assert not_to_scale_underline_from_callout(callout) == ()
        assert reference_parens_from_callout(callout) == ()
        assert basic_box_from_callout(callout) == ()
        assert offset_span_from_callout(callout)

    def test_a_minimum_kind_letters_min_on_the_printed_value(self):
        part = _minimum_height()
        (callout,) = callouts_from_part(part)
        assert is_minimum(callout)
        assert is_maximum(callout) is False
        assert is_single_limit(callout)
        assert callout.minimum is True
        assert callout.maximum is False
        assert callout.value_text == '5.000 MIN'
        assert 'MIN' in callout.label
        assert world_label(callout).text == '5.000 MIN'
        assert plus_minus_from_callout(callout) == ()
        assert limit_stack_from_callout(callout) == ()
        assert not_to_scale_underline_from_callout(callout) == ()

    def test_a_linear_without_single_limit_has_no_suffix(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_single_limit(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert callout.maximum is False
        assert callout.minimum is False
        assert callout.value_text == '5.000'
        assert not world_label(callout).text.endswith(' MAX')
        assert not world_label(callout).text.endswith(' MIN')
        assert 'MAX' not in callout.label
        assert 'MIN' not in callout.label

    def test_a_plus_minus_without_single_limit_keeps_the_glyph(self):
        part = _plate('view_sl_pm')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_single_limit(callout) is False
        assert '±0.100' in callout.value_text
        assert plus_minus_from_callout(callout)

    def test_a_datum_and_a_tolerance_have_no_single_limit(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_sl_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_single_limit(callout) is False
            assert is_maximum(callout) is False
            assert is_minimum(callout) is False

    def test_a_basic_is_not_a_single_limit(self):
        part = _basic_height()
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert is_single_limit(callout) is False
        assert world_label(callout).text == '5.000'

    def test_a_reference_is_not_a_single_limit(self):
        part = _reference_height()
        (callout,) = callouts_from_part(part)
        assert is_reference(callout)
        assert is_single_limit(callout) is False
        assert world_label(callout).text == '(5.000)'

    def test_a_limit_is_not_a_single_limit(self):
        part = _limit_height()
        (callout,) = callouts_from_part(part)
        assert is_limit(callout)
        assert is_single_limit(callout) is False
        assert world_label(callout).text == '5.100-4.900'

    def test_a_not_to_scale_is_not_a_single_limit(self):
        part = _not_to_scale_height()
        (callout,) = callouts_from_part(part)
        assert is_not_to_scale(callout)
        assert is_single_limit(callout) is False
        assert world_label(callout).text == '5.000'

    def test_an_origin_is_not_a_single_limit(self):
        part = _origin_width()
        (callout,) = callouts_from_part(part)
        assert is_origin(callout)
        assert is_single_limit(callout) is False

    def test_the_drawing_walks_the_same_maximum(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _maximum_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_maximum(from_drawing[0])
        assert world_label(from_drawing[0]).text == '5.000 MAX'
        assert offset_span_from_callout(from_drawing[0]) == (
            offset_span_from_callout(from_part[0]))


def _not_to_scale_height(part=None) -> Part:
    """5 mm height declared not-to-scale (Y14.5 §1.7.12)."""
    part = part or _plate('view_nts')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        not_to_scale=True)
    return part


def _maximum_height(part=None) -> Part:
    """5 mm height declared MAX (Y14.5 §5.5)."""
    part = part or _plate('view_max')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        maximum=True)
    return part


def _minimum_height(part=None) -> Part:
    """5 mm height declared MIN (Y14.5 §5.5)."""
    part = part or _plate('view_min')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        minimum=True)
    return part


def _places_height(part=None, *, places=4, **flags) -> Part:
    """5 mm height declared nX (Y14.5 §1.8.13)."""
    part = part or _plate('view_nx')
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        places=places, **flags)
    return part


class TestRepetitive:
    """3D Y14.5 §1.8.13 nX prefix. Not full D7.

    A ``places=4`` linear location keeps the existing
    offset-span furniture and letters ``4X`` before the
    printed value. Origin (#846), basic box (#841),
    chain (#834), baseline (#830), reference (#852),
    limit (#858), not-to-scale (#864), single-limit
    (#869), and the ± glyph (#745) stay on their own
    forms; the count composes with them. DualBrep /
    CADFS / Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_places_kind_letters_nx_on_the_printed_value(self):
        part = _places_height()
        (callout,) = callouts_from_part(part)
        assert is_repetitive(callout)
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.places == 4
        assert repetitive_prefix(callout) == f'4{REPETITIVE_TIMES} '
        assert callout.value_text == '4X 5.000'
        assert world_label(callout).text == '4X 5.000'
        assert plus_minus_from_callout(callout) == ()
        assert limit_stack_from_callout(callout) == ()
        assert not_to_scale_underline_from_callout(callout) == ()
        assert reference_parens_from_callout(callout) == ()
        assert basic_box_from_callout(callout) == ()
        assert offset_span_from_callout(callout)

    def test_a_linear_without_places_has_no_prefix(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_repetitive(callout) is False
        assert callout.places is None
        assert repetitive_prefix(callout) == ''
        assert callout.value_text == '5.000'
        assert not world_label(callout).text.startswith('4X ')
        assert 'X 5.000' not in (callout.value_text or '')

    def test_places_sits_outside_reference_parentheses(self):
        part = _places_height(
            part=_plate('view_nx_ref'), reference=True)
        (callout,) = callouts_from_part(part)
        assert is_repetitive(callout)
        assert is_reference(callout)
        assert callout.value_text == '4X 5.000'
        assert world_label(callout).text == '4X (5.000)'
        assert reference_parens_from_callout(callout)

    def test_places_sits_outside_the_basic_box(self):
        part = _places_height(part=_plate('view_nx_basic'), basic=True)
        (callout,) = callouts_from_part(part)
        assert is_repetitive(callout)
        assert is_basic(callout)
        assert callout.value_text == '4X 5.000'
        assert world_label(callout).text == '4X 5.000'
        boxed = basic_box_from_callout(callout)
        plain = _basic_height()
        (plain_callout,) = callouts_from_part(plain)
        plain_box = basic_box_from_callout(plain_callout)
        assert boxed and plain_box
        boxed_w = math.dist(boxed[0].start, boxed[0].end)
        plain_w = math.dist(plain_box[0].start, plain_box[0].end)
        assert boxed_w == pytest.approx(plain_w, abs=1e-9)

    def test_a_datum_and_a_tolerance_have_no_places(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_nx_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_repetitive(callout) is False
            assert callout.places is None

    def test_a_maximum_without_places_is_not_repetitive(self):
        part = _maximum_height()
        (callout,) = callouts_from_part(part)
        assert is_maximum(callout)
        assert is_repetitive(callout) is False
        assert world_label(callout).text == '5.000 MAX'

    def test_the_drawing_walks_the_same_places(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _places_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_repetitive(from_drawing[0])
        assert world_label(from_drawing[0]).text == '4X 5.000'
        assert offset_span_from_callout(from_drawing[0]) == (
            offset_span_from_callout(from_part[0]))


def _statistical_height(part=None, **flags) -> Part:
    """5 mm height declared statistical (Y14.5 §2.17)."""
    part = part or _plate('view_st')
    kwargs = dict(plus_minus=0.1 * mm, statistical=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestStatistical:
    """3D Y14.5 §2.17 ST hexagon. Not full D7.

    A ``statistical=True`` linear location keeps the
    existing offset-span furniture, letters ST after
    the plus-minus band, and paints an elongated
    hexagon around those two letters. Origin (#846),
    basic box (#841), chain (#834), baseline (#830),
    reference (#852), limit (#858), not-to-scale
    (#864), single-limit (#869), and nX (#876) stay
    on their own forms; ST composes with nX, limit,
    and not-to-scale. DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_statistical_kind_letters_st_after_the_band(self):
        part = _statistical_height()
        (callout,) = callouts_from_part(part)
        assert is_statistical(callout)
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.statistical is True
        assert callout.value_text == f'5.000 ±0.100{STATISTICAL_SUFFIX}'
        assert world_label(callout).text == f'5.000 ±0.100{STATISTICAL_SUFFIX}'
        assert world_label(callout).text.endswith(STATISTICAL_LETTERS)
        assert plus_minus_from_callout(callout)
        hexagon = statistical_hexagon_from_callout(callout)
        assert len(hexagon) == 6
        assert {stroke.role for stroke in hexagon} == {ROLE_STATISTICAL}
        assert offset_span_from_callout(callout)

    def test_a_linear_without_statistical_has_no_suffix(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_statistical(callout) is False
        assert callout.statistical is False
        assert callout.value_text == '5.000'
        assert not (callout.value_text or '').endswith(STATISTICAL_SUFFIX)
        assert statistical_hexagon_from_callout(callout) == ()
        assert world_statistical_hexagon(callout) == ()

    def test_a_plus_minus_without_statistical_has_no_hexagon(self):
        part = _plate('view_st_pm')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            plus_minus=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_statistical(callout) is False
        assert '±0.100' in callout.value_text
        assert not callout.value_text.endswith(STATISTICAL_SUFFIX)
        assert plus_minus_from_callout(callout)
        assert statistical_hexagon_from_callout(callout) == ()

    def test_the_hexagon_sits_to_the_right_of_the_text(self):
        part = _statistical_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        hexagon = statistical_hexagon_from_callout(callout)
        assert origin is not None and hexagon
        x_dir = callout.in_plane_x

        def along_x(pt):
            return (
                (pt[0] - origin[0]) * x_dir[0]
                + (pt[1] - origin[1]) * x_dir[1]
                + (pt[2] - origin[2]) * x_dir[2]
            )

        xs = [along_x(pt) for stroke in hexagon
              for pt in (stroke.start, stroke.end)]
        assert sum(xs) / len(xs) > 0.0

    def test_statistical_composes_with_limit(self):
        part = _statistical_height(part=_plate('view_st_lim'), limit=True)
        (callout,) = callouts_from_part(part)
        assert is_statistical(callout)
        assert is_limit(callout)
        assert callout.value_text == f'5.100-4.900{STATISTICAL_SUFFIX}'
        assert world_label(callout).text == f'5.100-4.900{STATISTICAL_SUFFIX}'
        assert statistical_hexagon_from_callout(callout)
        assert plus_minus_from_callout(callout) == ()
        assert limit_stack_from_callout(callout)

    def test_a_datum_and_a_tolerance_have_no_statistical(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_st_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_statistical(callout) is False
            assert statistical_hexagon_from_callout(callout) == ()

    def test_a_maximum_is_not_statistical(self):
        part = _maximum_height()
        (callout,) = callouts_from_part(part)
        assert is_maximum(callout)
        assert is_statistical(callout) is False
        assert world_label(callout).text == '5.000 MAX'
        assert statistical_hexagon_from_callout(callout) == ()

    def test_a_places_without_statistical_is_not_statistical(self):
        part = _places_height()
        (callout,) = callouts_from_part(part)
        assert is_repetitive(callout)
        assert is_statistical(callout) is False
        assert world_label(callout).text == '4X 5.000'

    def test_world_statistical_hexagon_is_metres(self):
        part = _statistical_height()
        (callout,) = callouts_from_part(part)
        drawn = statistical_hexagon_from_callout(callout)
        world = world_statistical_hexagon(callout)
        assert len(drawn) == len(world) == 6
        for raw, converted in zip(drawn, world):
            assert converted.role == ROLE_STATISTICAL
            assert converted.start == pytest.approx(
                tuple(c / 1000.0 for c in raw.start))
            assert converted.end == pytest.approx(
                tuple(c / 1000.0 for c in raw.end))

    def test_a_degenerate_plane_omits_the_hexagon(self):
        edges = statistical_hexagon_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=4.0, height=3.0)
        assert edges is None
        edges = statistical_hexagon_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0, height=3.0)
        assert edges is None

    def test_the_drawing_walks_the_same_statistical(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _statistical_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_statistical(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000 ±0.100{STATISTICAL_SUFFIX}')
        assert statistical_hexagon_from_callout(from_drawing[0]) == (
            statistical_hexagon_from_callout(from_part[0]))
        assert offset_span_from_callout(from_drawing[0]) == (
            offset_span_from_callout(from_part[0]))


def _arc_length_height(part=None, **flags) -> Part:
    """5 mm height declared arc-length (Y14.5 §1.8.11)."""
    part = part or _plate('view_arc')
    kwargs = dict(arc_length=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestArcLength:
    """3D Y14.5 §1.8.11 arc-length mark. Not full D7.

    An ``arc_length=True`` linear location keeps the
    existing offset-span furniture and paints a
    circular-segment mark above the printed value.
    Origin (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit (#858),
    not-to-scale (#864), single-limit (#869), nX
    (#876), and ST (#883) stay on their own forms;
    the mark composes with them. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_an_arc_length_kind_paints_the_mark(self):
        part = _arc_length_height()
        (callout,) = callouts_from_part(part)
        assert is_arc_length(callout)
        assert is_statistical(callout) is False
        assert is_repetitive(callout) is False
        assert is_maximum(callout) is False
        assert is_minimum(callout) is False
        assert is_single_limit(callout) is False
        assert is_basic(callout) is False
        assert is_reference(callout) is False
        assert is_limit(callout) is False
        assert is_not_to_scale(callout) is False
        assert is_origin(callout) is False
        assert is_chain(callout) is False
        assert is_baseline(callout) is False
        assert is_ordinate(callout) is False
        assert callout.arc_length is True
        assert callout.value_text == '5.000'
        assert world_label(callout).text == '5.000'
        mark = arc_length_mark_from_callout(callout)
        assert len(mark) >= 8
        assert {stroke.role for stroke in mark} == {ROLE_ARC_LENGTH}
        assert offset_span_from_callout(callout)

    def test_a_linear_without_arc_length_has_no_mark(self):
        part = _height()
        (callout,) = callouts_from_part(part)
        assert is_arc_length(callout) is False
        assert callout.arc_length is False
        assert callout.value_text == '5.000'
        assert arc_length_mark_from_callout(callout) == ()
        assert world_arc_length_mark(callout) == ()

    def test_the_mark_sits_above_the_text(self):
        part = _arc_length_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        mark = arc_length_mark_from_callout(callout)
        assert origin is not None and mark
        y_dir = _unit_cross(callout)

        def along_y(pt):
            return (
                (pt[0] - origin[0]) * y_dir[0]
                + (pt[1] - origin[1]) * y_dir[1]
                + (pt[2] - origin[2]) * y_dir[2]
            )

        ys = [along_y(pt) for stroke in mark
              for pt in (stroke.start, stroke.end)]
        assert min(ys) > 0.0
        assert max(ys) > min(ys)

    def test_a_datum_and_a_tolerance_have_no_arc_length(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_arc_other')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        callouts = callouts_from_part(part)
        assert {c.kind for c in callouts} == {KIND_DATUM, KIND_TOLERANCE}
        for callout in callouts:
            assert is_arc_length(callout) is False
            assert arc_length_mark_from_callout(callout) == ()

    def test_a_statistical_without_arc_length_is_not_arc_length(self):
        part = _statistical_height()
        (callout,) = callouts_from_part(part)
        assert is_statistical(callout)
        assert is_arc_length(callout) is False
        assert world_label(callout).text == f'5.000 ±0.100{STATISTICAL_SUFFIX}'
        assert arc_length_mark_from_callout(callout) == ()

    def test_world_arc_length_mark_is_metres(self):
        part = _arc_length_height()
        (callout,) = callouts_from_part(part)
        drawn = arc_length_mark_from_callout(callout)
        world = world_arc_length_mark(callout)
        assert len(drawn) == len(world) >= 8
        for raw, converted in zip(drawn, world):
            assert converted.role == ROLE_ARC_LENGTH
            assert converted.start == pytest.approx(
                tuple(c / 1000.0 for c in raw.start))
            assert converted.end == pytest.approx(
                tuple(c / 1000.0 for c in raw.end))

    def test_a_degenerate_plane_omits_the_mark(self):
        edges = arc_length_mark_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=8.0, rise=1.2, lift=2.0)
        assert edges is None
        edges = arc_length_mark_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0, rise=1.2, lift=2.0)
        assert edges is None

    def test_the_drawing_walks_the_same_arc_length(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _arc_length_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_arc_length(from_drawing[0])
        assert world_label(from_drawing[0]).text == '5.000'
        assert arc_length_mark_from_callout(from_drawing[0]) == (
            arc_length_mark_from_callout(from_part[0]))
        assert offset_span_from_callout(from_drawing[0]) == (
            offset_span_from_callout(from_part[0]))


def _spherical_hole(part=None, kind=DimensionKind.DIAMETRAL,
                    nominal=None, **flags) -> Part:
    """Hole wall declared spherical (Y14.5 §1.8.1 / §1.8.2.5)."""
    part = part or _plate_with_hole()
    kwargs = dict(spherical=True)
    kwargs.update(flags)
    value = 4.5 * mm if kind is DimensionKind.RADIAL else 9.0 * mm
    if nominal is not None:
        value = nominal
    part.named_face('Clearance.wall').dimension(kind, value, **kwargs)
    return part


class TestSpherical:
    """3D Y14.5 §1.8.1 / §1.8.2.5 spherical size. Not full D7.

    A ``spherical=True`` diametral / radial / through-line
    size keeps the existing circular furniture and letters
    ``S⌀`` or ``SR`` in place of ``⌀`` / ``R``. Origin
    (#846), basic box (#841), chain (#834), baseline
    (#830), reference (#852), limit (#858), not-to-scale
    (#864), single-limit (#869), nX (#876), ST (#883),
    and arc length (#888) stay on their own forms; the
    prefix composes with them. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_diametral_kind_letters_spherical_diameter(self):
        part = _spherical_hole()
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_circular_leader(callout)
        assert is_arc_length(callout) is False
        assert callout.spherical is True
        assert callout.value_text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'
        assert world_label(callout).text == callout.value_text
        assert world_label(callout).text.startswith('S')
        assert CIRCULAR_DIAMETER_PREFIX in callout.value_text
        assert circular_leader_from_callout(callout)

    def test_a_diametral_without_spherical_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 9.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout) is False
        assert callout.spherical is False
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}9.000'
        assert not callout.value_text.startswith('S')

    def test_a_radial_kind_letters_spherical_radius(self):
        part = _spherical_hole(kind=DimensionKind.RADIAL)
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_circular_leader(callout)
        assert callout.dimension_kind is DimensionKind.RADIAL
        assert callout.value_text == f'{SPHERICAL_RADIUS_PREFIX}4.500'
        assert world_label(callout).text == 'SR4.500'

    def test_a_through_line_diameter_letters_spherical_diameter(self):
        part = _spherical_hole(kind=DimensionKind.DIAMETER)
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_through_line_diameter(callout)
        assert is_circular_leader(callout) is False
        assert callout.value_text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'
        assert world_label(callout).text == callout.value_text
        assert through_line_from_callout(callout)

    def test_a_datum_and_a_tolerance_are_not_spherical(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_spherical(callout) is False

    def test_a_linear_without_spherical_is_not_spherical(self):
        (callout,) = callouts_from_part(_height())
        assert is_spherical(callout) is False
        assert getattr(callout, 'spherical', False) is False

    def test_the_drawing_walks_the_same_spherical(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _spherical_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_spherical(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{SPHERICAL_DIAMETER_PREFIX}9.000')
        assert from_drawing[0].value_text == from_part[0].value_text


def _controlled_radius_hole(part=None, **flags) -> Part:
    """Hole wall declared controlled radius (Y14.5 §1.8.2.1)."""
    part = part or _plate_with_hole()
    kwargs = dict(controlled_radius=True)
    kwargs.update(flags)
    part.named_face('Clearance.wall').dimension(
        DimensionKind.RADIAL, 4.5 * mm, **kwargs)
    return part


class TestControlledRadius:
    """3D Y14.5 §1.8.2.1 controlled radius. Not full D7.

    A ``controlled_radius=True`` radial size keeps the
    existing circular-leader furniture and letters
    ``CR`` in place of ``R``. Origin (#846), basic
    box (#841), chain (#834), baseline (#830),
    reference (#852), limit (#858), not-to-scale
    (#864), single-limit (#869), nX (#876), ST
    (#883), arc length (#888), and spherical
    (#894) stay on their own forms; the prefix
    composes with them (except spherical, which
    is refused — ``SR`` is not ``CR``). DualBrep
    / CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_radial_kind_letters_controlled_radius(self):
        part = _controlled_radius_hole()
        (callout,) = callouts_from_part(part)
        assert is_controlled_radius(callout)
        assert is_circular_leader(callout)
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.controlled_radius is True
        assert callout.spherical is False
        assert callout.dimension_kind is DimensionKind.RADIAL
        assert callout.value_text == f'{CONTROLLED_RADIUS_PREFIX}4.500'
        assert world_label(callout).text == 'CR4.500'
        assert circular_leader_from_callout(callout)

    def test_a_radial_without_controlled_radius_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_controlled_radius(callout) is False
        assert callout.controlled_radius is False
        assert callout.value_text == f'{CIRCULAR_RADIUS_PREFIX}4.500'
        assert world_label(callout).text == 'R4.500'
        assert not callout.value_text.startswith('CR')

    def test_a_spherical_radius_is_not_controlled_radius(self):
        part = _spherical_hole(kind=DimensionKind.RADIAL)
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_controlled_radius(callout) is False
        assert callout.value_text == f'{SPHERICAL_RADIUS_PREFIX}4.500'
        assert world_label(callout).text == 'SR4.500'

    def test_a_datum_and_a_tolerance_are_not_controlled_radius(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_controlled_radius(callout) is False

    def test_a_linear_without_controlled_radius_is_not(self):
        (callout,) = callouts_from_part(_height())
        assert is_controlled_radius(callout) is False
        assert getattr(callout, 'controlled_radius', False) is False

    def test_the_drawing_walks_the_same_controlled_radius(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _controlled_radius_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_controlled_radius(from_drawing[0])
        assert world_label(from_drawing[0]).text == 'CR4.500'
        assert from_drawing[0].value_text == from_part[0].value_text


def _square_height(part=None, **flags) -> Part:
    """5 mm height declared square (Y14.5 §6.3.16)."""
    part = part or _plate('view_square')
    kwargs = dict(square=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestSquare:
    """3D Y14.5 §6.3.16 square size. Not full D7.

    A ``square=True`` linear size keeps the
    existing offset-span furniture and letters
    ``□`` before the printed value. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), and controlled
    radius (#899) stay on their own forms; the
    prefix composes with them (except
    spherical / controlled radius, which are
    refused — ``S⌀`` / ``SR`` / ``CR`` are
    not ``□``). DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_square(self):
        part = _square_height()
        (callout,) = callouts_from_part(part)
        assert is_square(callout)
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.square is True
        assert callout.controlled_radius is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'{SQUARE_PREFIX}5.000'
        assert world_label(callout).text == f'{SQUARE_PREFIX}5.000'
        assert offset_span_from_callout(callout)

    def test_a_linear_without_square_stays_plain(self):
        (callout,) = callouts_from_part(_height())
        assert is_square(callout) is False
        assert callout.square is False
        assert callout.value_text == '5.000'
        assert SQUARE_PREFIX not in (callout.value_text or '')
        assert SQUARE_PREFIX not in world_label(callout).text

    def test_a_controlled_radius_is_not_square(self):
        part = _controlled_radius_hole()
        (callout,) = callouts_from_part(part)
        assert is_controlled_radius(callout)
        assert is_square(callout) is False
        assert callout.value_text == f'{CONTROLLED_RADIUS_PREFIX}4.500'

    def test_a_datum_and_a_tolerance_are_not_square(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_square(callout) is False

    def test_a_radial_without_square_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_square(callout) is False
        assert getattr(callout, 'square', False) is False

    def test_the_drawing_walks_the_same_square(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _square_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_square(from_drawing[0])
        assert world_label(from_drawing[0]).text == f'{SQUARE_PREFIX}5.000'
        assert from_drawing[0].value_text == from_part[0].value_text


def _depth_height(part=None, **flags) -> Part:
    """5 mm height declared depth (Y14.5 §1.8.7)."""
    part = part or _plate('view_depth')
    kwargs = dict(depth=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestDepth:
    """3D Y14.5 §1.8.7 depth / deep. Not full D7.

    A ``depth=True`` linear size keeps the
    existing offset-span furniture and letters
    ``↧`` before the printed value. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), and square (#907) stay
    on their own forms; the prefix composes
    with them (except square / spherical /
    controlled radius, which are refused —
    ``□`` / ``S⌀`` / ``SR`` / ``CR`` are
    not ``↧``). DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_depth(self):
        part = _depth_height()
        (callout,) = callouts_from_part(part)
        assert is_depth(callout)
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.depth is True
        assert callout.square is False
        assert callout.controlled_radius is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'{DEPTH_PREFIX}5.000'
        assert world_label(callout).text == f'{DEPTH_PREFIX}5.000'
        assert offset_span_from_callout(callout)

    def test_a_linear_without_depth_stays_plain(self):
        (callout,) = callouts_from_part(_height())
        assert is_depth(callout) is False
        assert callout.depth is False
        assert callout.value_text == '5.000'
        assert DEPTH_PREFIX not in (callout.value_text or '')
        assert DEPTH_PREFIX not in world_label(callout).text

    def test_a_square_is_not_depth(self):
        part = _square_height()
        (callout,) = callouts_from_part(part)
        assert is_square(callout)
        assert is_depth(callout) is False
        assert callout.value_text == f'{SQUARE_PREFIX}5.000'

    def test_a_datum_and_a_tolerance_are_not_depth(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_depth(callout) is False

    def test_a_radial_without_depth_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_depth(callout) is False
        assert getattr(callout, 'depth', False) is False

    def test_the_drawing_walks_the_same_depth(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _depth_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_depth(from_drawing[0])
        assert world_label(from_drawing[0]).text == f'{DEPTH_PREFIX}5.000'
        assert from_drawing[0].value_text == from_part[0].value_text


def _counterbore_hole(part=None, kind=DimensionKind.DIAMETRAL,
                      nominal=None, **flags) -> Part:
    """Hole wall declared counterbore (Y14.5 §6.3.12)."""
    part = part or _plate_with_hole()
    kwargs = dict(counterbore=True)
    kwargs.update(flags)
    value = 14.0 * mm if nominal is None else nominal
    part.named_face('Clearance.wall').dimension(kind, value, **kwargs)
    return part


class TestCounterbore:
    """3D Y14.5 §6.3.12 counterbore. Not full D7.

    A ``counterbore=True`` diametral /
    through-line size keeps the existing
    circular furniture and letters ``⌴``
    before the diameter symbol. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), square (#907), and depth
    (#911) stay on their own forms; the
    prefix composes with them (except
    spherical / square / depth / controlled
    radius, which are refused — ``S⌀`` /
    ``SR`` / ``□`` / ``↧`` / ``CR`` are
    not ``⌴``). DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_diametral_kind_letters_counterbore(self):
        part = _counterbore_hole()
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout)
        assert is_circular_leader(callout)
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.counterbore is True
        assert callout.depth is False
        assert callout.dimension_kind is DimensionKind.DIAMETRAL
        assert callout.value_text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.startswith(COUNTERBORE_PREFIX)
        assert CIRCULAR_DIAMETER_PREFIX in callout.value_text
        assert circular_leader_from_callout(callout)

    def test_a_diametral_without_counterbore_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout) is False
        assert callout.counterbore is False
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}14.000'
        assert COUNTERBORE_PREFIX not in (callout.value_text or '')
        assert COUNTERBORE_PREFIX not in world_label(callout).text

    def test_a_spherical_is_not_counterbore(self):
        part = _spherical_hole()
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_counterbore(callout) is False
        assert callout.value_text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'

    def test_a_through_line_kind_letters_counterbore(self):
        part = _counterbore_hole(kind=DimensionKind.DIAMETER)
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout)
        assert is_through_line_diameter(callout)
        assert callout.value_text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_counterbore(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_counterbore(callout) is False

    def test_a_radial_without_counterbore_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout) is False
        assert getattr(callout, 'counterbore', False) is False

    def test_the_drawing_walks_the_same_counterbore(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _counterbore_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_counterbore(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert from_drawing[0].value_text == from_part[0].value_text


def _countersink_hole(part=None, kind=DimensionKind.DIAMETRAL,
                      nominal=None, **flags) -> Part:
    """Hole wall declared countersink (Y14.5 §6.3.13)."""
    part = part or _plate_with_hole()
    kwargs = dict(countersink=True)
    kwargs.update(flags)
    value = 16.0 * mm if nominal is None else nominal
    part.named_face('Clearance.wall').dimension(kind, value, **kwargs)
    return part


class TestCountersink:
    """3D Y14.5 §6.3.13 countersink. Not full D7.

    A ``countersink=True`` diametral /
    through-line size keeps the existing
    circular furniture and letters ``⌵``
    before the diameter symbol. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), square (#907), depth
    (#911), and counterbore (#918) stay on
    their own forms; the prefix composes
    with them (except spherical / square /
    depth / controlled radius / counterbore,
    which are refused — ``S⌀`` / ``SR`` /
    ``□`` / ``↧`` / ``CR`` / ``⌴`` are
    not ``⌵``). DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_diametral_kind_letters_countersink(self):
        part = _countersink_hole()
        (callout,) = callouts_from_part(part)
        assert is_countersink(callout)
        assert is_circular_leader(callout)
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.countersink is True
        assert callout.counterbore is False
        assert callout.dimension_kind is DimensionKind.DIAMETRAL
        assert callout.value_text == (
            f'{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.startswith(COUNTERSINK_PREFIX)
        assert CIRCULAR_DIAMETER_PREFIX in callout.value_text
        assert circular_leader_from_callout(callout)

    def test_a_diametral_without_countersink_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_countersink(callout) is False
        assert callout.countersink is False
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}16.000'
        assert COUNTERSINK_PREFIX not in (callout.value_text or '')
        assert COUNTERSINK_PREFIX not in world_label(callout).text

    def test_a_spherical_is_not_countersink(self):
        part = _spherical_hole()
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_countersink(callout) is False
        assert callout.value_text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'

    def test_a_counterbore_is_not_countersink(self):
        part = _counterbore_hole()
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout)
        assert is_countersink(callout) is False
        assert callout.value_text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert COUNTERSINK_PREFIX not in (callout.value_text or '')

    def test_a_through_line_kind_letters_countersink(self):
        part = _countersink_hole(kind=DimensionKind.DIAMETER)
        (callout,) = callouts_from_part(part)
        assert is_countersink(callout)
        assert is_through_line_diameter(callout)
        assert callout.value_text == (
            f'{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_countersink(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_countersink(callout) is False

    def test_a_radial_without_countersink_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_countersink(callout) is False
        assert getattr(callout, 'countersink', False) is False

    def test_the_drawing_walks_the_same_countersink(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _countersink_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_countersink(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert from_drawing[0].value_text == from_part[0].value_text


def _spotface_hole(part=None, kind=DimensionKind.DIAMETRAL,
                   nominal=None, **flags) -> Part:
    """Hole wall declared spotface (Y14.5 hole-callout SF)."""
    part = part or _plate_with_hole()
    kwargs = dict(spotface=True)
    kwargs.update(flags)
    value = 14.0 * mm if nominal is None else nominal
    part.named_face('Clearance.wall').dimension(kind, value, **kwargs)
    return part


class TestSpotface:
    """3D Y14.5 hole-callout SF. Not full D7.

    A ``spotface=True`` diametral /
    through-line size keeps the existing
    circular furniture and letters ``SF``
    before the diameter symbol. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), square (#907), depth
    (#911), counterbore (#918), and
    countersink (#920) stay on their own
    forms; the prefix composes with them
    (except spherical / square / depth /
    controlled radius / counterbore /
    countersink, which are refused —
    ``S⌀`` / ``SR`` / ``□`` / ``↧`` /
    ``CR`` / ``⌴`` / ``⌵`` are not
    ``SF``). DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_diametral_kind_letters_spotface(self):
        part = _spotface_hole()
        (callout,) = callouts_from_part(part)
        assert is_spotface(callout)
        assert is_circular_leader(callout)
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.spotface is True
        assert callout.countersink is False
        assert callout.counterbore is False
        assert callout.dimension_kind is DimensionKind.DIAMETRAL
        assert callout.value_text == (
            f'{SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.startswith(SPOTFACE_PREFIX)
        assert CIRCULAR_DIAMETER_PREFIX in callout.value_text
        assert circular_leader_from_callout(callout)
        assert SPOTFACE_PREFIX == 'SF'

    def test_a_diametral_without_spotface_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 14.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_spotface(callout) is False
        assert callout.spotface is False
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}14.000'
        assert SPOTFACE_PREFIX not in (callout.value_text or '')
        assert SPOTFACE_PREFIX not in world_label(callout).text

    def test_a_spherical_is_not_spotface(self):
        part = _spherical_hole()
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_spotface(callout) is False
        assert callout.value_text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'

    def test_a_counterbore_is_not_spotface(self):
        part = _counterbore_hole()
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout)
        assert is_spotface(callout) is False
        assert callout.value_text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert not callout.value_text.startswith(SPOTFACE_PREFIX)

    def test_a_countersink_is_not_spotface(self):
        part = _countersink_hole()
        (callout,) = callouts_from_part(part)
        assert is_countersink(callout)
        assert is_spotface(callout) is False
        assert callout.value_text == (
            f'{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert SPOTFACE_PREFIX not in (callout.value_text or '')

    def test_a_through_line_kind_letters_spotface(self):
        part = _spotface_hole(kind=DimensionKind.DIAMETER)
        (callout,) = callouts_from_part(part)
        assert is_spotface(callout)
        assert is_through_line_diameter(callout)
        assert callout.value_text == (
            f'{SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_spotface(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_spotface(callout) is False

    def test_a_radial_without_spotface_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_spotface(callout) is False
        assert getattr(callout, 'spotface', False) is False

    def test_the_prefix_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import SPOTFACE_SYMBOL

        assert SPOTFACE_PREFIX == SPOTFACE_SYMBOL['svg']
        assert SPOTFACE_PREFIX == SPOTFACE_SYMBOL['latex']

    def test_the_drawing_walks_the_same_spotface(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _spotface_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_spotface(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert from_drawing[0].value_text == from_part[0].value_text


def _taper_hole(part=None, kind=DimensionKind.DIAMETRAL,
                nominal=None, **flags) -> Part:
    """Hole wall declared taper (Y14.5 §2.13)."""
    part = part or _plate_with_hole()
    kwargs = dict(taper=True)
    kwargs.update(flags)
    value = 16.0 * mm if nominal is None else nominal
    part.named_face('Clearance.wall').dimension(kind, value, **kwargs)
    return part


class TestTaper:
    """3D Y14.5 §2.13 conical taper. Not full D7.

    A ``taper=True`` diametral /
    through-line size keeps the existing
    circular furniture and letters ``⌲``
    before the diameter symbol. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), square (#907), depth
    (#911), counterbore (#918), countersink
    (#920), and spotface (#932) stay on
    their own forms; the prefix composes
    with them (except spherical / square /
    depth / controlled radius / counterbore
    / countersink / spotface, which are
    refused — ``S⌀`` / ``SR`` / ``□`` /
    ``↧`` / ``CR`` / ``⌴`` / ``⌵`` /
    ``SF`` are not ``⌲``). DualBrep /
    CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_diametral_kind_letters_taper(self):
        part = _taper_hole()
        (callout,) = callouts_from_part(part)
        assert is_taper(callout)
        assert is_circular_leader(callout)
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.taper is True
        assert callout.spotface is False
        assert callout.countersink is False
        assert callout.counterbore is False
        assert callout.dimension_kind is DimensionKind.DIAMETRAL
        assert callout.value_text == (
            f'{TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.startswith(TAPER_PREFIX)
        assert CIRCULAR_DIAMETER_PREFIX in callout.value_text
        assert circular_leader_from_callout(callout)
        assert TAPER_PREFIX == '\u2332'

    def test_a_diametral_without_taper_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 16.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_taper(callout) is False
        assert callout.taper is False
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}16.000'
        assert TAPER_PREFIX not in (callout.value_text or '')
        assert TAPER_PREFIX not in world_label(callout).text

    def test_a_spherical_is_not_taper(self):
        part = _spherical_hole()
        (callout,) = callouts_from_part(part)
        assert is_spherical(callout)
        assert is_taper(callout) is False
        assert callout.value_text == f'{SPHERICAL_DIAMETER_PREFIX}9.000'

    def test_a_counterbore_is_not_taper(self):
        part = _counterbore_hole()
        (callout,) = callouts_from_part(part)
        assert is_counterbore(callout)
        assert is_taper(callout) is False
        assert callout.value_text == (
            f'{COUNTERBORE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert TAPER_PREFIX not in (callout.value_text or '')

    def test_a_countersink_is_not_taper(self):
        part = _countersink_hole()
        (callout,) = callouts_from_part(part)
        assert is_countersink(callout)
        assert is_taper(callout) is False
        assert callout.value_text == (
            f'{COUNTERSINK_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert TAPER_PREFIX not in (callout.value_text or '')

    def test_a_spotface_is_not_taper(self):
        part = _spotface_hole()
        (callout,) = callouts_from_part(part)
        assert is_spotface(callout)
        assert is_taper(callout) is False
        assert callout.value_text == (
            f'{SPOTFACE_PREFIX}{CIRCULAR_DIAMETER_PREFIX}14.000')
        assert TAPER_PREFIX not in (callout.value_text or '')

    def test_a_through_line_kind_letters_taper(self):
        part = _taper_hole(kind=DimensionKind.DIAMETER)
        (callout,) = callouts_from_part(part)
        assert is_taper(callout)
        assert is_through_line_diameter(callout)
        assert callout.value_text == (
            f'{TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_taper(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_taper(callout) is False

    def test_a_radial_without_taper_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_taper(callout) is False
        assert getattr(callout, 'taper', False) is False

    def test_the_prefix_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import CONICAL_TAPER_SYMBOL

        assert TAPER_PREFIX == CONICAL_TAPER_SYMBOL['svg']
        assert TAPER_PREFIX == CONICAL_TAPER_SYMBOL['latex']

    def test_the_drawing_walks_the_same_taper(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _taper_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_taper(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert from_drawing[0].value_text == from_part[0].value_text


def _slope_height(part=None, **flags) -> Part:
    """5 mm height declared slope (Y14.5 §2.14)."""
    part = part or _plate('view_slope')
    kwargs = dict(slope=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestSlope:
    """3D Y14.5 §2.14 slope. Not full D7.

    A ``slope=True`` linear size keeps the
    existing offset-span furniture and letters
    ``⌓`` before the printed value. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), square (#907), depth
    (#911), counterbore (#918), countersink
    (#920), spotface (#932), and taper
    (#937) stay on their own forms; the
    prefix composes with them (except
    square / depth / spherical / controlled
    radius / counterbore / countersink /
    spotface / taper, which are refused —
    ``□`` / ``↧`` / ``S⌀`` / ``SR`` /
    ``CR`` / ``⌴`` / ``⌵`` / ``SF`` /
    ``⌲`` are not ``⌓``). DualBrep /
    CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_linear_kind_letters_slope(self):
        part = _slope_height()
        (callout,) = callouts_from_part(part)
        assert is_slope(callout)
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.slope is True
        assert callout.taper is False
        assert callout.square is False
        assert callout.depth is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'{SLOPE_PREFIX}5.000'
        assert world_label(callout).text == f'{SLOPE_PREFIX}5.000'
        assert offset_span_from_callout(callout)
        assert SLOPE_PREFIX == '\u2333'

    def test_a_linear_without_slope_stays_plain(self):
        (callout,) = callouts_from_part(_height())
        assert is_slope(callout) is False
        assert callout.slope is False
        assert callout.value_text == '5.000'
        assert SLOPE_PREFIX not in (callout.value_text or '')
        assert SLOPE_PREFIX not in world_label(callout).text

    def test_a_square_is_not_slope(self):
        part = _square_height()
        (callout,) = callouts_from_part(part)
        assert is_square(callout)
        assert is_slope(callout) is False
        assert callout.value_text == f'{SQUARE_PREFIX}5.000'
        assert SLOPE_PREFIX not in (callout.value_text or '')

    def test_a_depth_is_not_slope(self):
        part = _depth_height()
        (callout,) = callouts_from_part(part)
        assert is_depth(callout)
        assert is_slope(callout) is False
        assert callout.value_text == f'{DEPTH_PREFIX}5.000'
        assert SLOPE_PREFIX not in (callout.value_text or '')

    def test_a_taper_is_not_slope(self):
        part = _taper_hole()
        (callout,) = callouts_from_part(part)
        assert is_taper(callout)
        assert is_slope(callout) is False
        assert callout.value_text == (
            f'{TAPER_PREFIX}{CIRCULAR_DIAMETER_PREFIX}16.000')
        assert SLOPE_PREFIX not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_slope(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_slope(callout) is False

    def test_a_radial_without_slope_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_slope(callout) is False
        assert getattr(callout, 'slope', False) is False

    def test_the_prefix_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import SLOPE_SYMBOL

        assert SLOPE_PREFIX == SLOPE_SYMBOL['svg']
        assert SLOPE_PREFIX == SLOPE_SYMBOL['latex']

    def test_the_drawing_walks_the_same_slope(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _slope_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_slope(from_drawing[0])
        assert world_label(from_drawing[0]).text == f'{SLOPE_PREFIX}5.000'
        assert from_drawing[0].value_text == from_part[0].value_text


def _chamfer_height(part=None, **flags) -> Part:
    """2 mm height declared chamfer (Y14.5 §4.5.16.1)."""
    part = part or _plate('view_chamfer')
    kwargs = dict(chamfer=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 2.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestChamfer:
    """3D Y14.5 §4.5.16.1 45° chamfer note. Not full D7.

    A ``chamfer=True`` linear size keeps the
    existing offset-span furniture and letters
    ``× 45°`` after the printed value. Origin
    (#846), basic box (#841), chain (#834),
    baseline (#830), reference (#852), limit
    (#858), not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc length
    (#888), spherical (#894), controlled
    radius (#899), square (#907), depth
    (#911), counterbore (#918), countersink
    (#920), spotface (#932), taper
    (#937), and slope
    (#942) stay on their own forms; the
    note composes with them (except
    square / depth / spherical / controlled
    radius / counterbore / countersink /
    spotface / taper / slope, which are
    refused — ``□`` / ``↧`` / ``S⌀`` /
    ``SR`` / ``CR`` / ``⌴`` / ``⌵`` /
    ``SF`` / ``⌲`` / ``⌓`` are not
    ``× 45°``). DualBrep / CADFS /
    Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_linear_kind_letters_chamfer(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.chamfer is True
        assert callout.slope is False
        assert callout.taper is False
        assert callout.square is False
        assert callout.depth is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'2.000{CHAMFER_NOTE}'
        assert world_label(callout).text == f'2.000{CHAMFER_NOTE}'
        assert offset_span_from_callout(callout)
        assert CHAMFER_NOTE == ' \u00D7 45\u00B0'

    def test_a_linear_without_chamfer_stays_plain(self):
        (callout,) = callouts_from_part(_height())
        assert is_chamfer(callout) is False
        assert callout.chamfer is False
        assert callout.value_text == '5.000'
        assert CHAMFER_NOTE not in (callout.value_text or '')
        assert CHAMFER_NOTE not in world_label(callout).text

    def test_a_square_is_not_chamfer(self):
        part = _square_height()
        (callout,) = callouts_from_part(part)
        assert is_square(callout)
        assert is_chamfer(callout) is False
        assert callout.value_text == f'{SQUARE_PREFIX}5.000'
        assert CHAMFER_NOTE not in (callout.value_text or '')

    def test_a_depth_is_not_chamfer(self):
        part = _depth_height()
        (callout,) = callouts_from_part(part)
        assert is_depth(callout)
        assert is_chamfer(callout) is False
        assert callout.value_text == f'{DEPTH_PREFIX}5.000'
        assert CHAMFER_NOTE not in (callout.value_text or '')

    def test_a_slope_is_not_chamfer(self):
        part = _slope_height()
        (callout,) = callouts_from_part(part)
        assert is_slope(callout)
        assert is_chamfer(callout) is False
        assert callout.value_text == f'{SLOPE_PREFIX}5.000'
        assert CHAMFER_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_chamfer(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_chamfer(callout) is False

    def test_a_radial_without_chamfer_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout) is False
        assert getattr(callout, 'chamfer', False) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import CHAMFER_NOTE as REG

        assert CHAMFER_NOTE == REG['svg']
        assert CHAMFER_NOTE == REG['latex']

    def test_the_drawing_walks_the_same_chamfer(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _chamfer_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_chamfer(from_drawing[0])
        assert world_label(from_drawing[0]).text == f'2.000{CHAMFER_NOTE}'
        assert from_drawing[0].value_text == from_part[0].value_text


def _thru_hole(part=None, kind=DimensionKind.DIAMETRAL,
               nominal=None, **flags) -> Part:
    """Hole wall declared thru (Y14.5 hole-callout THRU)."""
    part = part or _plate_with_hole()
    kwargs = dict(thru=True)
    kwargs.update(flags)
    value = 8.0 * mm if nominal is None else nominal
    part.named_face('Clearance.wall').dimension(kind, value, **kwargs)
    return part


class TestThru:
    """3D Y14.5 hole-callout THRU. Not full D7.

    A ``thru=True`` diametral /
    through-line size keeps the existing
    circular furniture and letters
    ``THRU`` after the printed value.
    Origin (#846), basic box (#841),
    chain (#834), baseline (#830),
    reference (#852), limit (#858),
    not-to-scale (#864), single-limit
    (#869), nX (#876), ST (#883), arc
    length (#888), spherical (#894),
    controlled radius (#899), square
    (#907), depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), and chamfer
    (#950) stay on their own forms;
    the note composes with them
    (except square / depth / spherical /
    controlled radius / counterbore /
    countersink / spotface / taper /
    slope / chamfer, which are
    refused — ``□`` / ``↧`` / ``S⌀`` /
    ``SR`` / ``CR`` / ``⌴`` / ``⌵`` /
    ``SF`` / ``⌲`` / ``⌓`` /
    ``× 45°`` are not ``THRU``).
    DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def test_a_diametral_kind_letters_thru(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_circular_leader(callout)
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.thru is True
        assert callout.chamfer is False
        assert callout.spotface is False
        assert callout.taper is False
        assert callout.dimension_kind is DimensionKind.DIAMETRAL
        assert callout.value_text == (
            f'{CIRCULAR_DIAMETER_PREFIX}8.000{THRU_NOTE}')
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(THRU_NOTE)
        assert CIRCULAR_DIAMETER_PREFIX in callout.value_text
        assert circular_leader_from_callout(callout)
        assert THRU_NOTE == ' THRU'

    def test_a_diametral_without_thru_stays_plain(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm)
        (callout,) = callouts_from_part(part)
        assert is_thru(callout) is False
        assert callout.thru is False
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}8.000'
        assert THRU_NOTE not in (callout.value_text or '')
        assert THRU_NOTE not in world_label(callout).text

    def test_a_spotface_is_not_thru(self):
        part = _spotface_hole()
        (callout,) = callouts_from_part(part)
        assert is_spotface(callout)
        assert is_thru(callout) is False
        assert THRU_NOTE not in (callout.value_text or '')

    def test_a_taper_is_not_thru(self):
        part = _taper_hole()
        (callout,) = callouts_from_part(part)
        assert is_taper(callout)
        assert is_thru(callout) is False
        assert THRU_NOTE not in (callout.value_text or '')

    def test_a_chamfer_is_not_thru(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_thru(callout) is False
        assert THRU_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_thru(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_thru(callout) is False

    def test_a_radial_without_thru_is_not(self):
        part = _plate_with_hole()
        part.named_face('Clearance.wall').dimension(
            DimensionKind.RADIAL, 4.5 * mm)
        (callout,) = callouts_from_part(part)
        assert is_thru(callout) is False
        assert getattr(callout, 'thru', False) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import THRU_TEXT

        assert THRU_NOTE.strip() == THRU_TEXT['svg']
        assert THRU_NOTE.strip() == THRU_TEXT['latex']

    def test_the_drawing_walks_the_same_thru(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _thru_hole()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_thru(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}8.000{THRU_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text


def _typical_height(part=None, **flags) -> Part:
    """5 mm height declared typical (Y14.5 §1.8.13)."""
    part = part or _plate('view_typical')
    kwargs = dict(typical=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestTypical:
    """3D Y14.5 §1.8.13 typical. Not full D7.

    A ``typical=True`` size or angle
    keeps the existing furniture and
    letters ``TYP`` after the printed
    value. Origin (#846), basic box
    (#841), chain (#834), baseline
    (#830), reference (#852), limit
    (#858), not-to-scale (#864),
    single-limit (#869), nX (#876),
    ST (#883), arc length (#888),
    spherical (#894), controlled
    radius (#899), square (#907),
    depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), chamfer (#950),
    and thru (#955) stay on their
    own forms; the note composes
    with them (``⌀8.000 THRU TYP``,
    ``2.000 × 45° TYP``,
    ``4X 5.000 TYP``). DualBrep /
    CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_typical(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.typical is True
        assert callout.thru is False
        assert callout.chamfer is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{TYPICAL_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(TYPICAL_NOTE)
        assert TYPICAL_NOTE == ' TYP'

    def test_a_linear_without_typical_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_typical(callout) is False
        assert callout.typical is False
        assert callout.value_text == '5.000'
        assert TYPICAL_NOTE not in (callout.value_text or '')
        assert TYPICAL_NOTE not in world_label(callout).text

    def test_a_thru_without_typical_is_not_typical(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_typical(callout) is False
        assert TYPICAL_NOTE not in (callout.value_text or '')

    def test_a_chamfer_without_typical_is_not_typical(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_typical(callout) is False
        assert TYPICAL_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_typical(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_typical(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import TYP_TEXT

        assert TYPICAL_NOTE.strip() == TYP_TEXT['svg']
        assert TYPICAL_NOTE.strip() == TYP_TEXT['latex']

    def test_the_drawing_walks_the_same_typical(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _typical_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_typical(from_drawing[0])
        assert world_label(from_drawing[0]).text == f'5.000{TYPICAL_NOTE}'
        assert from_drawing[0].value_text == from_part[0].value_text


def _equally_spaced_height(part=None, **flags) -> Part:
    """5 mm height declared equally spaced (Y14.5 §1.8.13)."""
    part = part or _plate('view_eq_sp')
    kwargs = dict(equally_spaced=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestEquallySpaced:
    """3D Y14.5 §1.8.13 equally spaced. Not full D7.

    An ``equally_spaced=True`` size or
    angle keeps the existing furniture
    and letters ``EQ SP`` after the
    printed value. Origin (#846),
    basic box (#841), chain (#834),
    baseline (#830), reference
    (#852), limit (#858),
    not-to-scale (#864),
    single-limit (#869), nX (#876),
    ST (#883), arc length (#888),
    spherical (#894), controlled
    radius (#899), square (#907),
    depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), chamfer (#950),
    thru (#955), and typical
    (#961) stay on their own
    forms; the note composes with
    them (``4X 5.000 EQ SP``,
    ``⌀8.000 THRU EQ SP``,
    ``5.000 EQ SP TYP``). DualBrep
    / CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_equally_spaced(self):
        part = _equally_spaced_height()
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout)
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.equally_spaced is True
        assert callout.typical is False
        assert callout.thru is False
        assert callout.chamfer is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{EQUALLY_SPACED_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(EQUALLY_SPACED_NOTE)
        assert EQUALLY_SPACED_NOTE == ' EQ SP'

    def test_a_linear_without_equally_spaced_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout) is False
        assert callout.equally_spaced is False
        assert callout.value_text == '5.000'
        assert EQUALLY_SPACED_NOTE not in (callout.value_text or '')
        assert EQUALLY_SPACED_NOTE not in world_label(callout).text

    def test_a_typical_without_equally_spaced_is_not_equally_spaced(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_equally_spaced(callout) is False
        assert EQUALLY_SPACED_NOTE not in (callout.value_text or '')

    def test_a_thru_without_equally_spaced_is_not_equally_spaced(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_equally_spaced(callout) is False
        assert EQUALLY_SPACED_NOTE not in (callout.value_text or '')

    def test_a_chamfer_without_equally_spaced_is_not_equally_spaced(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_equally_spaced(callout) is False
        assert EQUALLY_SPACED_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_equally_spaced(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_equally_spaced(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import EQ_SP_TEXT

        assert EQUALLY_SPACED_NOTE.strip() == EQ_SP_TEXT['svg']
        assert EQUALLY_SPACED_NOTE.strip() == EQ_SP_TEXT['latex']

    def test_the_drawing_walks_the_same_equally_spaced(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _equally_spaced_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_equally_spaced(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{EQUALLY_SPACED_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text


def _continuous_feature_height(part=None, **flags) -> Part:
    """5 mm height declared continuous feature (Y14.5 §2.7.5)."""
    part = part or _plate('view_cf')
    kwargs = dict(continuous_feature=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestContinuousFeature:
    """3D Y14.5 §2.7.5 continuous feature. Not full D7.

    A ``continuous_feature=True`` size or
    angle keeps the existing furniture
    and letters ``CF`` after the
    printed value, inside the
    hexagonal enclosure. Origin (#846),
    basic box (#841), chain (#834),
    baseline (#830), reference
    (#852), limit (#858),
    not-to-scale (#864),
    single-limit (#869), nX (#876),
    ST (#883), arc length (#888),
    spherical (#894), controlled
    radius (#899), square (#907),
    depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), chamfer (#950),
    thru (#955), typical (#961),
    and equally spaced (#968)
    stay on their own forms; the
    note composes with them
    (``4X 5.000 CF``,
    ``⌀8.000 THRU CF``,
    ``5.000 EQ SP CF``,
    ``5.000 CF TYP``). DualBrep
    / CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_continuous_feature(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout)
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.continuous_feature is True
        assert callout.equally_spaced is False
        assert callout.typical is False
        assert callout.thru is False
        assert callout.chamfer is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{CONTINUOUS_FEATURE_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(CONTINUOUS_FEATURE_NOTE)
        assert CONTINUOUS_FEATURE_NOTE == ' CF'
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert len(hexagon) == 6
        assert {stroke.role for stroke in hexagon} == {ROLE_CONTINUOUS_FEATURE}

    def test_a_linear_without_continuous_feature_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout) is False
        assert callout.continuous_feature is False
        assert callout.value_text == '5.000'
        assert CONTINUOUS_FEATURE_NOTE not in (callout.value_text or '')
        assert CONTINUOUS_FEATURE_NOTE not in world_label(callout).text
        assert continuous_feature_hexagon_from_callout(callout) == ()
        assert world_continuous_feature_hexagon(callout) == ()

    def test_an_equally_spaced_without_cf_is_not_continuous_feature(self):
        part = _equally_spaced_height()
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout)
        assert is_continuous_feature(callout) is False
        assert CONTINUOUS_FEATURE_NOTE not in (callout.value_text or '')

    def test_a_typical_without_cf_is_not_continuous_feature(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_continuous_feature(callout) is False
        assert CONTINUOUS_FEATURE_NOTE not in (callout.value_text or '')

    def test_a_thru_without_cf_is_not_continuous_feature(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_continuous_feature(callout) is False
        assert CONTINUOUS_FEATURE_NOTE not in (callout.value_text or '')

    def test_a_chamfer_without_cf_is_not_continuous_feature(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_continuous_feature(callout) is False
        assert CONTINUOUS_FEATURE_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_continuous_feature(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_continuous_feature(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import CF_TEXT

        assert CONTINUOUS_FEATURE_NOTE.strip() == CF_TEXT['svg']
        assert CONTINUOUS_FEATURE_NOTE.strip() == CF_TEXT['latex']

    def test_the_drawing_walks_the_same_continuous_feature(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _continuous_feature_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_continuous_feature(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{CONTINUOUS_FEATURE_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text
        assert continuous_feature_hexagon_from_callout(from_drawing[0]) == (
            continuous_feature_hexagon_from_callout(from_part[0]))
        assert world_continuous_feature_hexagon(from_drawing[0]) == (
            world_continuous_feature_hexagon(from_part[0]))


class TestContinuousFeatureHexagon:
    """3D Y14.5 §2.7.5 hexagonal enclosure around CF. Not full D7.

    A ``continuous_feature=True`` size or
    angle keeps the ``CF`` note (#975)
    and paints an elongated hexagon
    around those two letters. Origin
    (#846), statistical ST (#883),
    typical (#961), equally spaced
    (#968), between (#980), and the
    rest of the note / prefix furniture
    stay on their own forms; the
    enclosure wraps ``CF`` only.
    DualBrep / CADFS / Decision 9 /
    binary DWG+ODA unchanged.
    """

    def _along_x(self, origin, x_dir, pt):
        return (
            (pt[0] - origin[0]) * x_dir[0]
            + (pt[1] - origin[1]) * x_dir[1]
            + (pt[2] - origin[2]) * x_dir[2]
        )

    def _centroid_x(self, origin, x_dir, hexagon):
        xs = [self._along_x(origin, x_dir, pt)
              for stroke in hexagon
              for pt in (stroke.start, stroke.end)]
        return sum(xs) / len(xs)

    def test_the_hexagon_has_six_edges_around_cf(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert is_continuous_feature(callout)
        assert len(hexagon) == 6
        assert {stroke.role for stroke in hexagon} == {ROLE_CONTINUOUS_FEATURE}
        assert CONTINUOUS_FEATURE_LETTERS == 'CF'
        assert callout.value_text.endswith(CONTINUOUS_FEATURE_NOTE)
        assert offset_span_from_callout(callout)

    def test_the_hexagon_sits_to_the_right_of_the_value(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        origin = drawn_text_point_mm(callout)
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert origin is not None and hexagon
        assert self._centroid_x(origin, callout.in_plane_x, hexagon) > 0.0

    def test_the_hexagon_is_closed_and_in_the_annotation_plane(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert hexagon[0].start == pytest.approx(hexagon[-1].end)
        origin = drawn_text_point_mm(callout)
        for stroke in hexagon:
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - origin[0],
                    point[1] - origin[1],
                    point[2] - origin[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_typical_leaves_the_enclosure_on_cf(self):
        plain = callouts_from_part(_continuous_feature_height())[0]
        typed = callouts_from_part(
            _continuous_feature_height(typical=True))[0]
        assert is_typical(typed)
        assert typed.value_text.endswith(TYPICAL_NOTE)
        p_origin = drawn_text_point_mm(plain)
        t_origin = drawn_text_point_mm(typed)
        p_hex = continuous_feature_hexagon_from_callout(plain)
        t_hex = continuous_feature_hexagon_from_callout(typed)
        assert p_hex and t_hex
        # Drawn text-point is the centre of the string.
        # ``TYP`` after ``CF`` pulls that centre right, so
        # the enclosure sits left of centre on the typed
        # callout and right of centre on the plain one.
        assert self._centroid_x(p_origin, plain.in_plane_x, p_hex) > 0.0
        assert self._centroid_x(
            t_origin, typed.in_plane_x, t_hex) < self._centroid_x(
                p_origin, plain.in_plane_x, p_hex)

    def test_places_shifts_the_enclosure_with_the_letters(self):
        plain = callouts_from_part(_continuous_feature_height())[0]
        counted = callouts_from_part(_continuous_feature_height(
            part=_plate('view_cf_hex_nx'), places=4))[0]
        assert is_repetitive(counted)
        assert counted.value_text.startswith('4X ')
        p_origin = drawn_text_point_mm(plain)
        c_origin = drawn_text_point_mm(counted)
        p_hex = continuous_feature_hexagon_from_callout(plain)
        c_hex = continuous_feature_hexagon_from_callout(counted)
        assert p_hex and c_hex
        assert self._centroid_x(c_origin, counted.in_plane_x, c_hex) > (
            self._centroid_x(p_origin, plain.in_plane_x, p_hex))

    def test_equally_spaced_keeps_the_enclosure_on_cf(self):
        part = _continuous_feature_height(equally_spaced=True)
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout)
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert hexagon
        origin = drawn_text_point_mm(callout)
        assert self._centroid_x(
            origin, callout.in_plane_x, hexagon) > 0.0

    def test_statistical_keeps_both_hexagons(self):
        part = _continuous_feature_height(
            plus_minus=0.1 * mm, statistical=True)
        (callout,) = callouts_from_part(part)
        cf_hex = continuous_feature_hexagon_from_callout(callout)
        st_hex = statistical_hexagon_from_callout(callout)
        assert is_statistical(callout)
        assert cf_hex and st_hex
        assert {s.role for s in cf_hex} == {ROLE_CONTINUOUS_FEATURE}
        assert {s.role for s in st_hex} == {ROLE_STATISTICAL}
        origin = drawn_text_point_mm(callout)
        assert self._centroid_x(origin, callout.in_plane_x, cf_hex) < (
            self._centroid_x(origin, callout.in_plane_x, st_hex))

    def test_between_keeps_the_enclosure_on_cf(self):
        part = _continuous_feature_height(between=True)
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert BETWEEN_NOTE in callout.value_text
        assert continuous_feature_hexagon_from_callout(callout)

    def test_a_circular_kind_paints_the_hexagon(self):
        part = _plate('view_cf_hex_radial')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, continuous_feature=True)
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout)
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert len(hexagon) == 6
        assert CONTINUOUS_FEATURE_NOTE in callout.value_text

    def test_an_angular_kind_paints_the_hexagon(self):
        part = _plate('view_cf_hex_ang')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            continuous_feature=True)
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout)
        hexagon = continuous_feature_hexagon_from_callout(callout)
        assert len(hexagon) == 6

    def test_basic_and_reference_keep_the_hexagon(self):
        boxed = callouts_from_part(
            _continuous_feature_height(basic=True))[0]
        parenthed = callouts_from_part(
            _continuous_feature_height(reference=True))[0]
        assert is_basic(boxed)
        assert is_reference(parenthed)
        assert continuous_feature_hexagon_from_callout(boxed)
        assert continuous_feature_hexagon_from_callout(parenthed)
        assert basic_box_from_callout(boxed)
        assert reference_parens_from_callout(parenthed)

    def test_a_datum_and_a_tolerance_have_no_hexagon(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert continuous_feature_hexagon_from_callout(callout) == ()
            assert world_continuous_feature_hexagon(callout) == ()

    def test_world_continuous_feature_hexagon_is_metres(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        drawn = continuous_feature_hexagon_from_callout(callout)
        world = world_continuous_feature_hexagon(callout)
        assert len(drawn) == len(world) == 6
        for raw, converted in zip(drawn, world):
            assert converted.role == ROLE_CONTINUOUS_FEATURE
            assert converted.start == pytest.approx(
                tuple(c / 1000.0 for c in raw.start))
            assert converted.end == pytest.approx(
                tuple(c / 1000.0 for c in raw.end))

    def test_a_degenerate_plane_omits_the_hexagon(self):
        edges = continuous_feature_hexagon_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=4.0, height=3.0)
        assert edges is None
        edges = continuous_feature_hexagon_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=0.0, height=3.0)
        assert edges is None

    def test_the_helper_is_the_named_hexagon(self):
        origin = (0.0, 0.0, 0.0)
        edges = continuous_feature_hexagon_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            width=4.0, height=2.0)
        assert edges is not None
        assert len(edges) == 6
        assert edges[0][0] == pytest.approx(edges[-1][1])
        xs = [pt[0] for start, end in edges for pt in (start, end)]
        assert min(xs) == pytest.approx(-2.0)
        assert max(xs) == pytest.approx(2.0)


def _between_height(part=None, **flags) -> Part:
    """5 mm height declared between (Y14.5 §3.3.19)."""
    part = part or _plate('view_between')
    kwargs = dict(between=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestBetween:
    """3D Y14.5 §3.3.19 between. Not full D7.

    A ``between=True`` size or
    angle keeps the existing furniture
    and letters ``↔`` after the
    printed value. Origin (#846),
    basic box (#841), chain (#834),
    baseline (#830), reference
    (#852), limit (#858),
    not-to-scale (#864),
    single-limit (#869), nX (#876),
    ST (#883), arc length (#888),
    spherical (#894), controlled
    radius (#899), square (#907),
    depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), chamfer (#950),
    thru (#955), typical (#961),
    equally spaced (#968),
    and continuous feature (#975)
    stay on their own forms; the
    note composes with them
    (``4X 5.000 ↔``,
    ``⌀8.000 THRU ↔``,
    ``5.000 EQ SP CF ↔``,
    ``5.000 ↔ TYP``). DualBrep
    / CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_between(self):
        part = _between_height()
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.between is True
        assert callout.continuous_feature is False
        assert callout.equally_spaced is False
        assert callout.typical is False
        assert callout.thru is False
        assert callout.chamfer is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{BETWEEN_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(BETWEEN_NOTE)
        assert BETWEEN_NOTE == ' \u2194'

    def test_a_linear_without_between_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_between(callout) is False
        assert callout.between is False
        assert callout.value_text == '5.000'
        assert BETWEEN_NOTE not in (callout.value_text or '')
        assert BETWEEN_NOTE not in world_label(callout).text

    def test_a_continuous_feature_without_between_is_not_between(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout)
        assert is_between(callout) is False
        assert BETWEEN_NOTE not in (callout.value_text or '')

    def test_an_equally_spaced_without_between_is_not_between(self):
        part = _equally_spaced_height()
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout)
        assert is_between(callout) is False
        assert BETWEEN_NOTE not in (callout.value_text or '')

    def test_a_typical_without_between_is_not_between(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_between(callout) is False
        assert BETWEEN_NOTE not in (callout.value_text or '')

    def test_a_thru_without_between_is_not_between(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_between(callout) is False
        assert BETWEEN_NOTE not in (callout.value_text or '')

    def test_a_chamfer_without_between_is_not_between(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_between(callout) is False
        assert BETWEEN_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_between(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_between(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import BETWEEN_SYMBOL

        assert BETWEEN_NOTE.strip() == BETWEEN_SYMBOL['svg']
        assert BETWEEN_NOTE.strip() == BETWEEN_SYMBOL['latex']

    def test_the_drawing_walks_the_same_between(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _between_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_between(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{BETWEEN_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text


class TestBetweenExtremities:
    """3D Y14.5 §3.3.19 named extremities after ↔. Not full D7.

    ``between_from`` / ``between_to`` letter
    ``↔ A/B`` after the between symbol. A
    bare ``between=True`` stays the #980
    ``↔`` note. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_named_extremities_letter_after_the_symbol(self):
        part = _between_height(between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert is_between_extremities(callout)
        assert callout.between_from == 'A'
        assert callout.between_to == 'B'
        assert callout.value_text == (
            f'5.000{between_extremities_note("A", "B")}')
        assert callout.value_text == f'5.000{BETWEEN_NOTE} A/B'
        assert world_label(callout).text == callout.value_text
        assert BETWEEN_EXTREMITY_SEP == '/'
        assert offset_span_from_callout(callout)

    def test_bare_between_is_not_named_extremities(self):
        part = _between_height()
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert is_between_extremities(callout) is False
        assert callout.between_from is None
        assert callout.between_to is None
        assert callout.value_text == f'5.000{BETWEEN_NOTE}'
        assert 'A/B' not in callout.value_text

    def test_the_pair_implies_between_on_the_overlay(self):
        part = _plate('view_between_pair')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert is_between_extremities(callout)
        assert callout.value_text == f'5.000{BETWEEN_NOTE} A/B'

    def test_extremities_compose_with_plus_minus(self):
        part = _between_height(
            plus_minus=0.1 * mm, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert callout.value_text.endswith(f'{BETWEEN_NOTE} A/B')
        assert '±0.100' in callout.value_text
        assert plus_minus_from_callout(callout)

    def test_extremities_compose_with_places(self):
        part = _between_height(
            part=_plate('view_between_ab_nx'), places=4,
            between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert is_repetitive(callout)
        assert callout.value_text == f'4X 5.000{BETWEEN_NOTE} A/B'

    def test_extremities_compose_with_continuous_feature(self):
        part = _between_height(
            continuous_feature=True, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert is_continuous_feature(callout)
        assert callout.value_text == (
            f'5.000{CONTINUOUS_FEATURE_NOTE}{BETWEEN_NOTE} A/B')
        assert continuous_feature_hexagon_from_callout(callout)

    def test_extremities_compose_with_typical(self):
        part = _between_height(
            typical=True, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert is_typical(callout)
        assert callout.value_text == (
            f'5.000{BETWEEN_NOTE} A/B{TYPICAL_NOTE}')

    def test_extremities_compose_with_all_around(self):
        part = _between_height(
            all_around=True, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert is_all_around(callout)
        assert callout.value_text == (
            f'5.000{BETWEEN_NOTE} A/B{ALL_AROUND_NOTE}')

    def test_extremities_compose_with_all_over(self):
        part = _between_height(
            all_over=True, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert is_all_over(callout)
        assert callout.value_text == (
            f'5.000{BETWEEN_NOTE} A/B{ALL_OVER_NOTE}')

    def test_extremities_sit_inside_a_basic_box(self):
        part = _between_height(
            basic=True, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_basic(callout)
        assert is_between_extremities(callout)
        assert callout.value_text == f'5.000{BETWEEN_NOTE} A/B'
        assert basic_box_from_callout(callout)

    def test_extremities_sit_inside_reference_parens(self):
        part = _between_height(
            reference=True, between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_reference(callout)
        assert is_between_extremities(callout)
        assert f'(5.000{BETWEEN_NOTE} A/B)' in world_label(callout).text
        assert reference_parens_from_callout(callout)

    def test_a_circular_kind_letters_the_pair(self):
        part = _plate('view_between_ab_dia')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm,
            between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert callout.value_text == (
            f'{CIRCULAR_DIAMETER_PREFIX}8.000{BETWEEN_NOTE} A/B')

    def test_an_angular_kind_letters_the_pair(self):
        part = _plate('view_between_ab_ang')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            between_from='C', between_to='D')
        (callout,) = callouts_from_part(part)
        assert is_between_extremities(callout)
        assert callout.between_from == 'C'
        assert callout.between_to == 'D'
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{BETWEEN_NOTE} C/D')

    def test_a_datum_and_a_tolerance_are_not_named_extremities(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_between_extremities(callout) is False

    def test_the_helper_matches_the_slash_form(self):
        assert between_extremities_note('A', 'B') == f'{BETWEEN_NOTE} A/B'
        assert between_extremities_note('A', None) == ''
        assert between_extremities_note(None, 'B') == ''
        assert BETWEEN_EXTREMITY_SEP == '/'

    def test_metres_copy_keeps_the_letters(self):
        part = _between_height(between_from='A', between_to='B')
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert converted.between is True
        assert converted.between_from == 'A'
        assert converted.between_to == 'B'
        assert is_between_extremities(converted)


def _all_around_height(part=None, **flags) -> Part:
    """5 mm height declared all around (Y14.5 §3.3.17)."""
    part = part or _plate('view_all_around')
    kwargs = dict(all_around=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestAllAround:
    """3D Y14.5 §3.3.17 all around. Not full D7.

    An ``all_around=True`` size or
    angle keeps the existing furniture
    and letters ``↻`` after the
    printed value. Origin (#846),
    basic box (#841), chain (#834),
    baseline (#830), reference
    (#852), limit (#858),
    not-to-scale (#864),
    single-limit (#869), nX (#876),
    ST (#883), arc length (#888),
    spherical (#894), controlled
    radius (#899), square (#907),
    depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), chamfer (#950),
    thru (#955), typical (#961),
    equally spaced (#968),
    continuous feature (#975),
    and between (#980)
    stay on their own forms; the
    note composes with them
    (``4X 5.000 ↻``,
    ``⌀8.000 THRU ↻``,
    ``5.000 ↔ ↻``,
    ``5.000 ↻ TYP``). DualBrep
    / CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_all_around(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.all_around is True
        assert callout.between is False
        assert callout.continuous_feature is False
        assert callout.equally_spaced is False
        assert callout.typical is False
        assert callout.thru is False
        assert callout.chamfer is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{ALL_AROUND_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(ALL_AROUND_NOTE)
        assert ALL_AROUND_NOTE == ' \u21BB'

    def test_a_linear_without_all_around_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout) is False
        assert callout.all_around is False
        assert callout.value_text == '5.000'
        assert ALL_AROUND_NOTE not in (callout.value_text or '')
        assert ALL_AROUND_NOTE not in world_label(callout).text

    def test_a_between_without_all_around_is_not_all_around(self):
        part = _between_height()
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in (callout.value_text or '')

    def test_a_continuous_feature_without_all_around_is_not_all_around(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout)
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in (callout.value_text or '')

    def test_an_equally_spaced_without_all_around_is_not_all_around(self):
        part = _equally_spaced_height()
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout)
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in (callout.value_text or '')

    def test_a_typical_without_all_around_is_not_all_around(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in (callout.value_text or '')

    def test_a_thru_without_all_around_is_not_all_around(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in (callout.value_text or '')

    def test_a_chamfer_without_all_around_is_not_all_around(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_all_around(callout) is False
        assert ALL_AROUND_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_all_around(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_all_around(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import ALL_AROUND_SYMBOL

        assert ALL_AROUND_NOTE.strip() == ALL_AROUND_SYMBOL['svg']
        assert ALL_AROUND_NOTE.strip() == ALL_AROUND_SYMBOL['latex']

    def test_the_drawing_walks_the_same_all_around(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _all_around_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_all_around(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{ALL_AROUND_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text


def _all_over_height(part=None, **flags) -> Part:
    """5 mm height declared all over (Y14.5 §3.3.18)."""
    part = part or _plate('view_all_over')
    kwargs = dict(all_over=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestAllOver:
    """3D Y14.5 §3.3.18 all over. Not full D7.

    An ``all_over=True`` size or
    angle keeps the existing furniture
    and letters ``◎`` after the
    printed value. Origin (#846),
    basic box (#841), chain (#834),
    baseline (#830), reference
    (#852), limit (#858),
    not-to-scale (#864),
    single-limit (#869), nX (#876),
    ST (#883), arc length (#888),
    spherical (#894), controlled
    radius (#899), square (#907),
    depth (#911), counterbore
    (#918), countersink (#920),
    spotface (#932), taper (#937),
    slope (#942), chamfer (#950),
    thru (#955), typical (#961),
    equally spaced (#968),
    continuous feature (#975),
    between (#980),
    and all around (#985)
    stay on their own forms; the
    note composes with them
    (``4X 5.000 ◎``,
    ``⌀8.000 THRU ◎``,
    ``5.000 ↻ ◎``,
    ``5.000 ◎ TYP``). DualBrep
    / CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_all_over(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert is_slope(callout) is False
        assert is_taper(callout) is False
        assert is_spotface(callout) is False
        assert is_countersink(callout) is False
        assert is_counterbore(callout) is False
        assert is_depth(callout) is False
        assert is_square(callout) is False
        assert is_controlled_radius(callout) is False
        assert is_spherical(callout) is False
        assert is_arc_length(callout) is False
        assert callout.all_over is True
        assert callout.all_around is False
        assert callout.between is False
        assert callout.continuous_feature is False
        assert callout.equally_spaced is False
        assert callout.typical is False
        assert callout.thru is False
        assert callout.chamfer is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{ALL_OVER_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(ALL_OVER_NOTE)
        assert ALL_OVER_NOTE == ' \u25CE'

    def test_a_linear_without_all_over_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout) is False
        assert callout.all_over is False
        assert callout.value_text == '5.000'
        assert ALL_OVER_NOTE not in (callout.value_text or '')
        assert ALL_OVER_NOTE not in world_label(callout).text

    def test_an_all_around_without_all_over_is_not_all_over(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_a_between_without_all_over_is_not_all_over(self):
        part = _between_height()
        (callout,) = callouts_from_part(part)
        assert is_between(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_a_continuous_feature_without_all_over_is_not_all_over(self):
        part = _continuous_feature_height()
        (callout,) = callouts_from_part(part)
        assert is_continuous_feature(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_an_equally_spaced_without_all_over_is_not_all_over(self):
        part = _equally_spaced_height()
        (callout,) = callouts_from_part(part)
        assert is_equally_spaced(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_a_typical_without_all_over_is_not_all_over(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_a_thru_without_all_over_is_not_all_over(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_a_chamfer_without_all_over_is_not_all_over(self):
        part = _chamfer_height()
        (callout,) = callouts_from_part(part)
        assert is_chamfer(callout)
        assert is_all_over(callout) is False
        assert ALL_OVER_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_all_over(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_all_over(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import ALL_OVER_SYMBOL

        assert ALL_OVER_NOTE.strip() == ALL_OVER_SYMBOL['svg']
        assert ALL_OVER_NOTE.strip() == ALL_OVER_SYMBOL['latex']

    def test_the_drawing_walks_the_same_all_over(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _all_over_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_all_over(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{ALL_OVER_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text


def _envelope_height(part=None, **flags) -> Part:
    """5 mm height declared envelope (Y14.5 §2.7.1)."""
    part = part or _plate('view_envelope')
    kwargs = dict(envelope=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestEnvelope:
    """3D Y14.5 §2.7.1 envelope. Not full D7.

    An ``envelope=True`` feature of
    size keeps the existing furniture
    and letters ``Ⓔ`` after the
    printed value. Origin (#846),
    basic box (#841), all over
    (#991), all around (#985),
    between (#980), continuous
    feature (#975), equally spaced
    (#968), typical (#961), thru
    (#955), and the rest of the
    note / prefix furniture stay
    on their own forms; the note
    composes with them
    (``4X 5.000 Ⓔ``,
    ``⌀8.000 THRU Ⓔ``,
    ``5.000 Ⓔ ◎``,
    ``5.000 Ⓔ TYP``). An
    angle is refused (Rule #1
    is a feature of size).
    Independency ``Ⓘ`` stays
    later. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_linear_kind_letters_envelope(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout)
        assert is_all_over(callout) is False
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert callout.envelope is True
        assert callout.all_over is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{ENVELOPE_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(ENVELOPE_NOTE)
        assert ENVELOPE_NOTE == ' \u24BA'

    def test_a_linear_without_envelope_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout) is False
        assert callout.envelope is False
        assert callout.value_text == '5.000'
        assert ENVELOPE_NOTE not in (callout.value_text or '')
        assert ENVELOPE_NOTE not in world_label(callout).text

    def test_an_all_over_without_envelope_is_not_envelope(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_envelope(callout) is False
        assert ENVELOPE_NOTE not in (callout.value_text or '')

    def test_a_typical_without_envelope_is_not_envelope(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_envelope(callout) is False
        assert ENVELOPE_NOTE not in (callout.value_text or '')

    def test_a_thru_without_envelope_is_not_envelope(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_envelope(callout) is False
        assert ENVELOPE_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_envelope(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_envelope(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import ENVELOPE_SYMBOL

        assert ENVELOPE_NOTE.strip() == ENVELOPE_SYMBOL['svg']
        assert ENVELOPE_NOTE.strip() == ENVELOPE_SYMBOL['latex']

    def test_the_drawing_walks_the_same_envelope(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _envelope_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_envelope(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{ENVELOPE_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_envelope_flag(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_envelope(converted)
        assert converted.envelope is True
        assert converted.value_text == f'5.000{ENVELOPE_NOTE}'


def _free_state_height(part=None, **flags) -> Part:
    """5 mm height declared free-state (Y14.5 circled F)."""
    part = part or _plate('view_free_state')
    kwargs = dict(free_state=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestFreeState:
    """3D Y14.5 free-state. Not full D7.

    A ``free_state=True`` size or
    angle keeps the existing
    furniture and letters ``Ⓕ``
    after the printed value.
    Envelope (#1038), origin
    (#846), basic box (#841),
    all over (#991), all around
    (#985), between (#980),
    continuous feature (#975),
    equally spaced (#968),
    typical (#961), thru
    (#955), and the rest of the
    note / prefix furniture stay
    on their own forms; the note
    composes with them
    (``4X 5.000 Ⓕ``,
    ``⌀8.000 THRU Ⓕ``,
    ``5.000 Ⓔ Ⓕ``,
    ``5.000 Ⓕ ◎``,
    ``5.000 Ⓕ TYP``). A
    location stack or a hole
    callout is refused.
    Independency ``Ⓘ`` stays
    later. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_linear_kind_letters_free_state(self):
        part = _free_state_height()
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout)
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert callout.free_state is True
        assert callout.envelope is False
        assert callout.all_over is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{FREE_STATE_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(FREE_STATE_NOTE)
        assert FREE_STATE_NOTE == ' \u24BB'

    def test_a_linear_without_free_state_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout) is False
        assert callout.free_state is False
        assert callout.value_text == '5.000'
        assert FREE_STATE_NOTE not in (callout.value_text or '')
        assert FREE_STATE_NOTE not in world_label(callout).text

    def test_an_envelope_without_free_state_is_not_free_state(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout)
        assert is_free_state(callout) is False
        assert FREE_STATE_NOTE not in (callout.value_text or '')

    def test_an_all_over_without_free_state_is_not_free_state(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_free_state(callout) is False
        assert FREE_STATE_NOTE not in (callout.value_text or '')

    def test_a_typical_without_free_state_is_not_free_state(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_free_state(callout) is False
        assert FREE_STATE_NOTE not in (callout.value_text or '')

    def test_a_thru_without_free_state_is_not_free_state(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_free_state(callout) is False
        assert FREE_STATE_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_free_state(self):
        part = _plate('view_free_state_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            free_state=True)
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{FREE_STATE_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_free_state(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_free_state(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import FREE_STATE_SYMBOL

        assert FREE_STATE_NOTE.strip() == FREE_STATE_SYMBOL['svg']
        assert FREE_STATE_NOTE.strip() == FREE_STATE_SYMBOL['latex']

    def test_the_drawing_walks_the_same_free_state(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _free_state_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_free_state(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{FREE_STATE_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_free_state_flag(self):
        part = _free_state_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_free_state(converted)
        assert converted.free_state is True
        assert converted.value_text == f'5.000{FREE_STATE_NOTE}'


def _projected_height(part=None, **flags) -> Part:
    """5 mm height declared projected (Y14.5 circled P)."""
    part = part or _plate('view_projected')
    kwargs = dict(projected=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestProjected:
    """3D Y14.5 projected tolerance zone. Not full D7.

    A ``projected=True`` size or
    angle keeps the existing
    furniture and letters ``Ⓟ``
    after the printed value.
    Free state (#1046), envelope
    (#1038), origin (#846),
    basic box (#841), all over
    (#991), all around (#985),
    between (#980), continuous
    feature (#975), equally
    spaced (#968), typical
    (#961), thru (#955), and
    the rest of the note /
    prefix furniture stay on
    their own forms; the note
    composes with them
    (``4X 5.000 Ⓟ``,
    ``⌀8.000 THRU Ⓟ``,
    ``5.000 Ⓔ Ⓟ``,
    ``5.000 Ⓕ Ⓟ``,
    ``5.000 Ⓟ EQ SP``,
    ``5.000 Ⓟ CF``,
    ``5.000 Ⓟ ↔``,
    ``5.000 Ⓟ ↻``,
    ``5.000 Ⓟ ◎``,
    ``5.000 Ⓟ TYP``). A
    location stack or a hole
    callout is refused.
    Independency ``Ⓘ`` stays
    later. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_linear_kind_letters_projected(self):
        part = _projected_height()
        (callout,) = callouts_from_part(part)
        assert is_projected(callout)
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert callout.projected is True
        assert callout.free_state is False
        assert callout.envelope is False
        assert callout.all_over is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{PROJECTED_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(PROJECTED_NOTE)
        assert PROJECTED_NOTE == ' \u24C5'

    def test_a_linear_without_projected_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_projected(callout) is False
        assert callout.projected is False
        assert callout.value_text == '5.000'
        assert PROJECTED_NOTE not in (callout.value_text or '')
        assert PROJECTED_NOTE not in world_label(callout).text

    def test_a_free_state_without_projected_is_not_projected(self):
        part = _free_state_height()
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout)
        assert is_projected(callout) is False
        assert PROJECTED_NOTE not in (callout.value_text or '')

    def test_an_envelope_without_projected_is_not_projected(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout)
        assert is_projected(callout) is False
        assert PROJECTED_NOTE not in (callout.value_text or '')

    def test_an_all_over_without_projected_is_not_projected(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_projected(callout) is False
        assert PROJECTED_NOTE not in (callout.value_text or '')

    def test_a_typical_without_projected_is_not_projected(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_projected(callout) is False
        assert PROJECTED_NOTE not in (callout.value_text or '')

    def test_a_thru_without_projected_is_not_projected(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_projected(callout) is False
        assert PROJECTED_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_projected(self):
        part = _plate('view_projected_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            projected=True)
        (callout,) = callouts_from_part(part)
        assert is_projected(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{PROJECTED_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_projected(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_projected(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import PROJECTED_SYMBOL

        assert PROJECTED_NOTE.strip() == PROJECTED_SYMBOL['svg']
        assert PROJECTED_NOTE.strip() == PROJECTED_SYMBOL['latex']

    def test_the_drawing_walks_the_same_projected(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _projected_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_projected(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{PROJECTED_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_projected_flag(self):
        part = _projected_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_projected(converted)
        assert converted.projected is True
        assert converted.value_text == f'5.000{PROJECTED_NOTE}'


def _independency_height(part=None, **flags) -> Part:
    """5 mm height declared independency (Y14.5 circled I)."""
    part = part or _plate('view_independency')
    kwargs = dict(independency=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestIndependency:
    """3D Y14.5 independency. Not full D7.

    A ``independency=True`` feature
    of size keeps the existing
    furniture and letters ``Ⓘ``
    after the printed value.
    Projected (#1052), free state
    (#1046), envelope (#1038),
    origin (#846), basic box
    (#841), all over (#991), all
    around (#985), between (#980),
    continuous feature (#975),
    equally spaced (#968), typical
    (#961), thru (#955), and the
    rest of the note / prefix
    furniture stay on their own
    forms; the note composes with
    them (``4X 5.000 Ⓘ``,
    ``⌀8.000 THRU Ⓘ``,
    ``5.000 Ⓔ Ⓘ``,
    ``5.000 Ⓕ Ⓘ``,
    ``5.000 Ⓟ Ⓘ``,
    ``5.000 Ⓘ EQ SP``,
    ``5.000 Ⓘ CF``,
    ``5.000 Ⓘ ↔``,
    ``5.000 Ⓘ ↻``,
    ``5.000 Ⓘ ◎``,
    ``5.000 Ⓘ TYP``). An
    angle, a location stack, or
    a hole callout is refused.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_independency(self):
        part = _independency_height()
        (callout,) = callouts_from_part(part)
        assert is_independency(callout)
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert callout.independency is True
        assert callout.projected is False
        assert callout.free_state is False
        assert callout.envelope is False
        assert callout.all_over is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{INDEPENDENCY_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(INDEPENDENCY_NOTE)
        assert INDEPENDENCY_NOTE == ' \u24BE'

    def test_a_linear_without_independency_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_independency(callout) is False
        assert callout.independency is False
        assert callout.value_text == '5.000'
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')
        assert INDEPENDENCY_NOTE not in world_label(callout).text

    def test_a_projected_without_independency_is_not_independency(self):
        part = _projected_height()
        (callout,) = callouts_from_part(part)
        assert is_projected(callout)
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')

    def test_a_free_state_without_independency_is_not_independency(self):
        part = _free_state_height()
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout)
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')

    def test_an_envelope_without_independency_is_not_independency(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout)
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')

    def test_an_all_over_without_independency_is_not_independency(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')

    def test_a_typical_without_independency_is_not_independency(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')

    def test_a_thru_without_independency_is_not_independency(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_independency(callout) is False
        assert INDEPENDENCY_NOTE not in (callout.value_text or '')

    def test_a_datum_and_a_tolerance_are_not_independency(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_independency(callout) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import INDEPENDENCY_SYMBOL

        assert INDEPENDENCY_NOTE.strip() == INDEPENDENCY_SYMBOL['svg']
        assert INDEPENDENCY_NOTE.strip() == INDEPENDENCY_SYMBOL['latex']

    def test_the_drawing_walks_the_same_independency(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _independency_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_independency(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{INDEPENDENCY_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_independency_flag(self):
        part = _independency_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_independency(converted)
        assert converted.independency is True
        assert converted.value_text == f'5.000{INDEPENDENCY_NOTE}'


def _tangent_plane_height(part=None, **flags) -> Part:
    """5 mm height declared tangent-plane (Y14.5 circled T)."""
    part = part or _plate('view_tangent_plane')
    kwargs = dict(tangent_plane=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestTangentPlane:
    """3D Y14.5 tangent plane. Not full D7.

    A ``tangent_plane=True`` size or
    angle keeps the existing
    furniture and letters ``Ⓣ``
    after the printed value.
    Independency (#1057), projected
    (#1052), free state (#1046),
    envelope (#1038), origin (#846),
    basic box (#841), all over
    (#991), all around (#985),
    between (#980), continuous
    feature (#975), equally spaced
    (#968), typical (#961), thru
    (#955), and the rest of the
    note / prefix furniture stay
    on their own forms; the note
    composes with them
    (``4X 5.000 Ⓣ``,
    ``⌀8.000 THRU Ⓣ``,
    ``5.000 Ⓔ Ⓣ``,
    ``5.000 Ⓕ Ⓣ``,
    ``5.000 Ⓟ Ⓣ``,
    ``5.000 Ⓘ Ⓣ``,
    ``5.000 Ⓣ EQ SP``,
    ``5.000 Ⓣ CF``,
    ``5.000 Ⓣ ↔``,
    ``5.000 Ⓣ ↻``,
    ``5.000 Ⓣ ◎``,
    ``5.000 Ⓣ TYP``). A
    location stack or a hole
    callout is refused.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_tangent_plane(self):
        part = _tangent_plane_height()
        (callout,) = callouts_from_part(part)
        assert is_tangent_plane(callout)
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert callout.tangent_plane is True
        assert callout.independency is False
        assert callout.projected is False
        assert callout.free_state is False
        assert callout.envelope is False
        assert callout.all_over is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{TANGENT_PLANE_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(TANGENT_PLANE_NOTE)
        assert TANGENT_PLANE_NOTE == ' \u24C9'

    def test_a_linear_without_tangent_plane_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_tangent_plane(callout) is False
        assert callout.tangent_plane is False
        assert callout.value_text == '5.000'
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')
        assert TANGENT_PLANE_NOTE not in world_label(callout).text

    def test_an_independency_without_tangent_plane_is_not_tangent_plane(self):
        part = _independency_height()
        (callout,) = callouts_from_part(part)
        assert is_independency(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_a_projected_without_tangent_plane_is_not_tangent_plane(self):
        part = _projected_height()
        (callout,) = callouts_from_part(part)
        assert is_projected(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_a_free_state_without_tangent_plane_is_not_tangent_plane(self):
        part = _free_state_height()
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_an_envelope_without_tangent_plane_is_not_tangent_plane(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_an_all_over_without_tangent_plane_is_not_tangent_plane(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_a_typical_without_tangent_plane_is_not_tangent_plane(self):
        part = _typical_height()
        (callout,) = callouts_from_part(part)
        assert is_typical(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_a_thru_without_tangent_plane_is_not_tangent_plane(self):
        part = _thru_hole()
        (callout,) = callouts_from_part(part)
        assert is_thru(callout)
        assert is_tangent_plane(callout) is False
        assert TANGENT_PLANE_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_tangent_plane(self):
        part = _plate('view_tangent_plane_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            tangent_plane=True)
        (callout,) = callouts_from_part(part)
        assert is_tangent_plane(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{TANGENT_PLANE_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_tangent_plane(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_tangent_plane(callout) is False

    def test_a_tolerance_zone_letters_tangent_plane_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_tangent_plane_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, tangent_plane=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_tangent_plane(callout) is False
        assert fcf_tangent_plane_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓣ'
        assert 'Ⓣ' in (callout.label or '')
        assert world_label(callout).text
        assert 'Ⓣ' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_t_in_the_fcf_cell(self):
        """Wave 186: NamedFace.tolerance(..., tangent_plane=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import (
            fcf_layout_of, fcf_tangent_plane_of,
        )

        part = _plate('view_fcf_tpl_kwarg')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            tangent_plane=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_tangent_plane(callout) is False
        assert fcf_tangent_plane_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.tangent_plane is True
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓣ'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '0.050(T)'
        assert 'Ⓣ' in (callout.label or '')
        assert 'Ⓣ' in world_label(callout).text
        plain = _plate('view_fcf_tpl_plain')
        plain.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_layout_of(part.tolerances[0]).width > (
            fcf_layout_of(plain.tolerances[0]).width)

    def test_a_plain_tolerance_is_not_fcf_tangent_plane(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_tangent_plane_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_tangent_plane_of(part.tolerances[0]) is False
        assert fcf_tangent_plane_of(None) is False
        assert fcf_tangent_plane_of(object()) is False

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import TANGENT_PLANE_SYMBOL

        assert TANGENT_PLANE_NOTE.strip() == TANGENT_PLANE_SYMBOL['svg']
        assert TANGENT_PLANE_NOTE.strip() == TANGENT_PLANE_SYMBOL['latex']

    def test_the_drawing_walks_the_same_tangent_plane(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _tangent_plane_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_tangent_plane(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{TANGENT_PLANE_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_tangent_plane_flag(self):
        part = _tangent_plane_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_tangent_plane(converted)
        assert converted.tangent_plane is True
        assert converted.value_text == f'5.000{TANGENT_PLANE_NOTE}'


def _unequally_disposed_height(part=None, **flags) -> Part:
    """5 mm height declared unequally-disposed (Y14.5 circled U)."""
    part = part or _plate('view_unequally_disposed')
    kwargs = dict(unequally_disposed=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestUnequallyDisposed:
    """3D Y14.5 unequally disposed. Not full D7.

    A ``unequally_disposed=True`` size or
    angle keeps the existing
    furniture and letters ``Ⓤ``
    after the printed value.
    Tangent plane (#1062 / #1070),
    independency (#1057), projected
    (#1052), free state (#1046),
    envelope (#1038), and the rest of
    the note / prefix furniture stay
    on their own forms; the note
    composes with them
    (``4X 5.000 Ⓤ``,
    ``⌀8.000 THRU Ⓤ``,
    ``5.000 Ⓔ Ⓤ``,
    ``5.000 Ⓕ Ⓤ``,
    ``5.000 Ⓟ Ⓤ``,
    ``5.000 Ⓘ Ⓤ``,
    ``5.000 Ⓣ Ⓤ``,
    ``5.000 Ⓤ EQ SP``,
    ``5.000 Ⓤ CF``,
    ``5.000 Ⓤ ↔``,
    ``5.000 Ⓤ ↻``,
    ``5.000 Ⓤ ◎``,
    ``5.000 Ⓤ TYP``). A
    location stack or a hole
    callout is refused. The
    offset value after ``Ⓤ``
    is not this slice.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_unequally_disposed(self):
        part = _unequally_disposed_height()
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout)
        assert is_tangent_plane(callout) is False
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert is_all_over(callout) is False
        assert is_all_around(callout) is False
        assert is_between(callout) is False
        assert is_continuous_feature(callout) is False
        assert is_equally_spaced(callout) is False
        assert is_typical(callout) is False
        assert is_thru(callout) is False
        assert is_chamfer(callout) is False
        assert callout.unequally_disposed is True
        assert callout.tangent_plane is False
        assert callout.independency is False
        assert callout.projected is False
        assert callout.free_state is False
        assert callout.envelope is False
        assert callout.all_over is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(UNEQUALLY_DISPOSED_NOTE)
        assert UNEQUALLY_DISPOSED_NOTE == ' \u24CA'

    def test_a_linear_without_unequally_disposed_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout) is False
        assert callout.unequally_disposed is False
        assert callout.value_text == '5.000'
        assert UNEQUALLY_DISPOSED_NOTE not in (callout.value_text or '')
        assert UNEQUALLY_DISPOSED_NOTE not in world_label(callout).text

    def test_a_tangent_plane_without_unequally_disposed_is_not_unequally_disposed(self):
        part = _tangent_plane_height()
        (callout,) = callouts_from_part(part)
        assert is_tangent_plane(callout)
        assert is_unequally_disposed(callout) is False
        assert UNEQUALLY_DISPOSED_NOTE not in (callout.value_text or '')

    def test_an_independency_without_unequally_disposed_is_not_unequally_disposed(self):
        part = _independency_height()
        (callout,) = callouts_from_part(part)
        assert is_independency(callout)
        assert is_unequally_disposed(callout) is False
        assert UNEQUALLY_DISPOSED_NOTE not in (callout.value_text or '')

    def test_a_projected_without_unequally_disposed_is_not_unequally_disposed(self):
        part = _projected_height()
        (callout,) = callouts_from_part(part)
        assert is_projected(callout)
        assert is_unequally_disposed(callout) is False
        assert UNEQUALLY_DISPOSED_NOTE not in (callout.value_text or '')

    def test_a_free_state_without_unequally_disposed_is_not_unequally_disposed(self):
        part = _free_state_height()
        (callout,) = callouts_from_part(part)
        assert is_free_state(callout)
        assert is_unequally_disposed(callout) is False
        assert UNEQUALLY_DISPOSED_NOTE not in (callout.value_text or '')

    def test_an_envelope_without_unequally_disposed_is_not_unequally_disposed(self):
        part = _envelope_height()
        (callout,) = callouts_from_part(part)
        assert is_envelope(callout)
        assert is_unequally_disposed(callout) is False
        assert UNEQUALLY_DISPOSED_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_unequally_disposed(self):
        part = _plate('view_unequally_disposed_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            unequally_disposed=True)
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{UNEQUALLY_DISPOSED_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_a_datum_and_a_tolerance_are_not_unequally_disposed(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_unequally_disposed(callout) is False

    def test_a_tolerance_zone_letters_unequally_disposed_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, unequally_disposed=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unequally_disposed(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓤ'
        assert 'Ⓤ' in (callout.label or '')
        assert world_label(callout).text
        assert 'Ⓤ' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_u_in_the_fcf_cell(self):
        """Wave 183: NamedFace.tolerance(..., unequally_disposed=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unequally_disposed(callout) is False
        assert part.tolerances[0].zone.unequally_disposed is True
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓤ'
        assert 'Ⓤ' in (callout.label or '')
        assert 'Ⓤ' in world_label(callout).text

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import (
            UNEQUALLY_DISPOSED_SYMBOL,
        )

        assert UNEQUALLY_DISPOSED_NOTE.strip() == UNEQUALLY_DISPOSED_SYMBOL['svg']
        assert UNEQUALLY_DISPOSED_NOTE.strip() == UNEQUALLY_DISPOSED_SYMBOL['latex']

    def test_the_drawing_walks_the_same_unequally_disposed(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _unequally_disposed_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_unequally_disposed(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{UNEQUALLY_DISPOSED_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_unequally_disposed_flag(self):
        part = _unequally_disposed_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_unequally_disposed(converted)
        assert converted.unequally_disposed is True
        assert converted.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE}'


class TestUnequallyDisposedOffset:
    """3D Y14.5 amount after Ⓤ. Not full D7.

    ``unequally_disposed_offset=`` keeps the #1076
    circled U and letters the authored amount after
    it (``5.000 Ⓤ 0.100``). Glyph-only
    ``unequally_disposed=True`` stays ``Ⓤ``.
    DualBrep / CADFS / Decision 9 / binary DWG+ODA
    unchanged.
    """

    def test_a_linear_kind_letters_the_offset_after_u(self):
        part = _unequally_disposed_height(
            unequally_disposed_offset=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout)
        assert callout.unequally_disposed is True
        assert callout.unequally_disposed_offset == pytest.approx(0.1)
        assert callout.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE} 0.100'
        assert world_label(callout).text == callout.value_text

    def test_offset_without_the_flag_still_letters_u(self):
        part = _plate('view_u_offset_only')
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
            unequally_disposed_offset=0.1 * mm)
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout)
        assert callout.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE} 0.100'

    def test_glyph_only_has_no_offset_amount(self):
        part = _unequally_disposed_height()
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout)
        assert callout.unequally_disposed_offset is None
        assert callout.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE}'
        assert not callout.value_text.endswith('0.100')

    def test_zero_letters_after_u(self):
        part = _unequally_disposed_height(unequally_disposed_offset=0.0)
        (callout,) = callouts_from_part(part)
        assert callout.unequally_disposed_offset == pytest.approx(0.0)
        assert callout.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE} 0.000'

    def test_a_tolerance_zone_offset_letters_in_the_fcf_label(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import KIND_TOLERANCE

        part = _plate('view_u_offset_fcf')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, unequally_disposed_offset=0.1))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unequally_disposed(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓤ 0.100'
        assert 'Ⓤ' in (callout.label or '')
        assert '0.100' in (callout.label or '')

    def test_named_face_tolerance_kwarg_letters_the_offset_in_the_fcf_cell(self):
        """Wave 184: NamedFace.tolerance(..., unequally_disposed_offset=)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate('view_u_offset_kwarg_fcf')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unequally_disposed_offset=0.1)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unequally_disposed(callout) is False
        assert part.tolerances[0].zone.unequally_disposed is True
        assert part.tolerances[0].zone.unequally_disposed_offset == pytest.approx(0.1)
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓤ 0.100'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '0.050(U)0.100'
        assert 'Ⓤ' in (callout.label or '')
        assert '0.100' in (callout.label or '')
        assert 'Ⓤ' in world_label(callout).text
        assert '0.100' in world_label(callout).text

    def test_metres_copy_keeps_the_offset(self):
        part = _unequally_disposed_height(
            unequally_disposed_offset=0.1 * mm)
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_unequally_disposed(converted)
        assert converted.unequally_disposed_offset == pytest.approx(0.1)
        assert converted.value_text == f'5.000{UNEQUALLY_DISPOSED_NOTE} 0.100'


def _translation_height(part=None, **flags) -> Part:
    """5 mm height declared translation (Y14.5 filled triangle)."""
    part = part or _plate('view_translation')
    kwargs = dict(translation=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestTranslation:
    """3D Y14.5 translation. Not full D7.

    A ``translation=True`` size or
    angle keeps the existing
    furniture and letters ``▶``
    after the printed value.
    Unequally disposed (#1076 /
    #1082), tangent plane (#1062 /
    #1070), independency (#1057),
    projected (#1052), free state
    (#1046), envelope (#1038), and
    the rest of the note / prefix
    furniture stay on their own
    forms; the note composes with
    them (``4X 5.000 ▶``,
    ``⌀8.000 THRU ▶``,
    ``5.000 Ⓔ ▶``,
    ``5.000 Ⓕ ▶``,
    ``5.000 Ⓟ ▶``,
    ``5.000 Ⓘ ▶``,
    ``5.000 Ⓣ ▶``,
    ``5.000 Ⓤ ▶``,
    ``5.000 Ⓤ 0.100 ▶``,
    ``5.000 ▶ EQ SP``,
    ``5.000 ▶ CF``,
    ``5.000 ▶ ↔``,
    ``5.000 ▶ ↻``,
    ``5.000 ▶ ◎``,
    ``5.000 ▶ TYP``). A
    location stack or a hole
    callout is refused.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_translation(self):
        part = _translation_height()
        (callout,) = callouts_from_part(part)
        assert is_translation(callout)
        assert is_unequally_disposed(callout) is False
        assert is_tangent_plane(callout) is False
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert callout.translation is True
        assert callout.unequally_disposed is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{TRANSLATION_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(TRANSLATION_NOTE)
        assert TRANSLATION_NOTE == ' \u25B6'

    def test_a_linear_without_translation_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_translation(callout) is False
        assert callout.translation is False
        assert callout.value_text == '5.000'
        assert TRANSLATION_NOTE not in (callout.value_text or '')
        assert TRANSLATION_NOTE not in world_label(callout).text

    def test_an_unequally_disposed_without_translation_is_not_translation(self):
        part = _unequally_disposed_height()
        (callout,) = callouts_from_part(part)
        assert is_unequally_disposed(callout)
        assert is_translation(callout) is False
        assert TRANSLATION_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_translation(self):
        part = _plate('view_translation_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            translation=True)
        (callout,) = callouts_from_part(part)
        assert is_translation(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{TRANSLATION_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_a_tolerance_zone_letters_translation_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, translation=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_translation(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050 ▶'
        assert '▶' in (callout.label or '')
        assert world_label(callout).text
        assert '▶' in world_label(callout).text

    def test_the_fcf_box_widens_for_the_translation_triangle(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            translation=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.translation is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '0.050(>)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import TRANSLATION_SYMBOL

        assert TRANSLATION_NOTE.strip() == TRANSLATION_SYMBOL['svg']
        assert TRANSLATION_NOTE.strip() == TRANSLATION_SYMBOL['latex']

    def test_the_drawing_walks_the_same_translation(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _translation_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_translation(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{TRANSLATION_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_translation_flag(self):
        part = _translation_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_translation(converted)
        assert converted.translation is True
        assert converted.value_text == f'5.000{TRANSLATION_NOTE}'


class TestReferenceParenthesesFcf:
    """FCF-cell / overlay consume of ``reference=True``. Not full D7.

    Overlay size-dim parentheses stay #852. Sheet
    LinearDimension consume stays #1092. This leftover
    letters Y14.5 §1.7.6 parentheses in the FCF cell and
    widens the overlay box from the ASCII form. A
    tolerance is never ``is_reference`` overlay strokes.
    ``fcf_reference_of`` reads the zone flag.
    """

    def test_a_tolerance_zone_letters_parentheses_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_reference_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, reference=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_reference(callout) is False
        assert fcf_reference_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.as_text() == '(0.050)'
        assert '(' in (callout.label or '')
        assert ')' in (callout.label or '')
        assert world_label(callout).text
        assert '(0.050)' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_reference_in_the_fcf_cell(self):
        """Wave 190: NamedFace.tolerance(..., reference=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import (
            fcf_layout_of, fcf_reference_of,
        )

        part = _plate('view_fcf_ref_kwarg')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            reference=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_reference(callout) is False
        assert fcf_reference_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.reference is True
        assert part.tolerances[0].zone.as_text() == '(0.050)'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '(0.050)'
        assert '(' in (callout.label or '')
        assert ')' in (callout.label or '')
        assert '(0.050)' in world_label(callout).text
        plain = _plate('view_fcf_ref_plain')
        plain.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_layout_of(part.tolerances[0]).width > (
            fcf_layout_of(plain.tolerances[0]).width)

    def test_a_plain_tolerance_is_not_fcf_reference(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_reference_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_reference_of(part.tolerances[0]) is False
        assert fcf_reference_of(None) is False
        assert fcf_reference_of(object()) is False

    def test_the_fcf_box_widens_for_reference_parentheses(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            reference=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.reference is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '(0.050)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_a_plain_tolerance_does_not_invent_parentheses(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_reference(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050'
        assert '(0.050)' not in (callout.label or '')


class TestBasicTedBoxFcf:
    """FCF-cell / overlay consume of ``basic=True``. Not full D7.

    Overlay size-dim TED box strokes stay #841. Sheet
    LinearDimension consume stays #1098. This leftover
    letters Y14.5 §1.3.23 ``[`` ``]`` in the FCF cell and
    widens the overlay box from the ASCII form. A
    tolerance is never ``is_basic`` overlay strokes.
    ``fcf_basic_of`` reads the zone flag.
    """

    def test_a_tolerance_zone_letters_the_ted_box_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_basic_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, basic=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_basic(callout) is False
        assert fcf_basic_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.as_text() == '[0.050]'
        assert '[' in (callout.label or '')
        assert ']' in (callout.label or '')
        assert world_label(callout).text
        assert '[0.050]' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_basic_in_the_fcf_cell(self):
        """Wave 191: NamedFace.tolerance(..., basic=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import (
            fcf_basic_of, fcf_layout_of,
        )

        part = _plate('view_fcf_basic_kwarg')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            basic=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_basic(callout) is False
        assert fcf_basic_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.basic is True
        assert part.tolerances[0].zone.as_text() == '[0.050]'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '[0.050]'
        assert '[' in (callout.label or '')
        assert ']' in (callout.label or '')
        assert '[0.050]' in world_label(callout).text
        plain = _plate('view_fcf_basic_plain')
        plain.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_layout_of(part.tolerances[0]).width > (
            fcf_layout_of(plain.tolerances[0]).width)

    def test_a_plain_tolerance_is_not_fcf_basic(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_basic_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_basic_of(part.tolerances[0]) is False
        assert fcf_basic_of(None) is False
        assert fcf_basic_of(object()) is False

    def test_the_fcf_box_widens_for_the_ted_box(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            basic=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.basic is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '[0.050]'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_a_plain_tolerance_does_not_invent_a_ted_box(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_basic(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050'
        assert '[0.050]' not in (callout.label or '')


def _derived_height(part=None, **flags) -> Part:
    """5 mm height declared derived (Y14.5 circled D)."""
    part = part or _plate('view_derived')
    kwargs = dict(derived=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestDerived:
    """3D Y14.5 derived-feature furniture. Not full D7.

    A ``derived=True`` size or
    angle keeps the existing
    furniture and letters ``Ⓓ``
    after the printed value.
    Translation (#1088), TED box
    (#1098), unequally disposed,
    and the rest of the note /
    prefix furniture stay on
    their own forms; the note
    composes with them.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_derived(self):
        part = _derived_height()
        (callout,) = callouts_from_part(part)
        assert is_derived(callout)
        assert is_translation(callout) is False
        assert is_unequally_disposed(callout) is False
        assert is_tangent_plane(callout) is False
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert callout.derived is True
        assert callout.translation is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{DERIVED_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(DERIVED_NOTE)
        assert DERIVED_NOTE == ' \u24B9'

    def test_a_linear_without_derived_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_derived(callout) is False
        assert callout.derived is False
        assert callout.value_text == '5.000'
        assert DERIVED_NOTE not in (callout.value_text or '')
        assert DERIVED_NOTE not in world_label(callout).text

    def test_translation_without_derived_is_not_derived(self):
        part = _translation_height()
        (callout,) = callouts_from_part(part)
        assert is_translation(callout)
        assert is_derived(callout) is False
        assert DERIVED_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_derived(self):
        part = _plate('view_derived_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            derived=True)
        (callout,) = callouts_from_part(part)
        assert is_derived(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{DERIVED_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import DERIVED_SYMBOL

        assert DERIVED_NOTE.strip() == DERIVED_SYMBOL['svg']
        assert DERIVED_NOTE.strip() == DERIVED_SYMBOL['latex']

    def test_the_drawing_walks_the_same_derived(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _derived_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_derived(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{DERIVED_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_derived_flag(self):
        part = _derived_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_derived(converted)
        assert converted.derived is True
        assert converted.value_text == f'5.000{DERIVED_NOTE}'


class TestDerivedFeatureFcf:
    """FCF-cell / overlay consume of ``derived=True``. Not full D7.

    Overlay size-dim ``Ⓓ`` is this leftover's 3D
    note. The FCF leftover letters the same
    circled D in the zone cell and widens the
    overlay box from the ASCII form. A
    tolerance is never ``is_derived`` overlay
    strokes.
    """

    def test_a_tolerance_zone_letters_derived_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_derived_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, derived=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_derived(callout) is False
        assert fcf_derived_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓓ'
        assert 'Ⓓ' in (callout.label or '')
        assert world_label(callout).text
        assert 'Ⓓ' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_d_in_the_fcf_cell(self):
        """Wave 187: NamedFace.tolerance(..., derived=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import (
            fcf_derived_of, fcf_layout_of,
        )

        part = _plate('view_fcf_drv_kwarg')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            derived=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_derived(callout) is False
        assert fcf_derived_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.derived is True
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓓ'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '0.050(D)'
        assert 'Ⓓ' in (callout.label or '')
        assert 'Ⓓ' in world_label(callout).text
        plain = _plate('view_fcf_drv_plain')
        plain.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_layout_of(part.tolerances[0]).width > (
            fcf_layout_of(plain.tolerances[0]).width)

    def test_a_plain_tolerance_is_not_fcf_derived(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_derived_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_derived_of(part.tolerances[0]) is False
        assert fcf_derived_of(None) is False
        assert fcf_derived_of(object()) is False

    def test_the_fcf_box_widens_for_the_derived_note(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            derived=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.derived is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '0.050(D)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_a_plain_tolerance_does_not_invent_derived(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_derived(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050'
        assert 'Ⓓ' not in (callout.label or '')
        assert '(D)' not in (callout.label or '')


def _unit_basis_height(part=None, **flags) -> Part:
    """5 mm height declared unit-basis (Y14.5 UB)."""
    part = part or _plate('view_unit_basis')
    kwargs = dict(unit_basis=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestUnitBasis:
    """3D Y14.5 unit-basis furniture. Not full D7.

    A ``unit_basis=True`` size or
    angle keeps the existing
    furniture and letters ``UB``
    after the printed value.
    Derived (#1105), TED box
    (#1098), translation, unequally
    disposed, and the rest of the
    note / prefix furniture stay on
    their own forms; the note
    composes with them.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_unit_basis(self):
        part = _unit_basis_height()
        (callout,) = callouts_from_part(part)
        assert is_unit_basis(callout)
        assert is_derived(callout) is False
        assert is_translation(callout) is False
        assert is_unequally_disposed(callout) is False
        assert is_tangent_plane(callout) is False
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert callout.unit_basis is True
        assert callout.derived is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{UNIT_BASIS_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(UNIT_BASIS_NOTE)
        assert UNIT_BASIS_NOTE == ' UB'

    def test_a_linear_without_unit_basis_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_unit_basis(callout) is False
        assert callout.unit_basis is False
        assert callout.value_text == '5.000'
        assert UNIT_BASIS_NOTE not in (callout.value_text or '')
        assert UNIT_BASIS_NOTE not in world_label(callout).text

    def test_derived_without_unit_basis_is_not_unit_basis(self):
        part = _derived_height()
        (callout,) = callouts_from_part(part)
        assert is_derived(callout)
        assert is_unit_basis(callout) is False
        assert UNIT_BASIS_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_unit_basis(self):
        part = _plate('view_unit_basis_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            unit_basis=True)
        (callout,) = callouts_from_part(part)
        assert is_unit_basis(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{UNIT_BASIS_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import UNIT_BASIS_SYMBOL

        assert UNIT_BASIS_NOTE.strip() == UNIT_BASIS_SYMBOL['svg']
        assert UNIT_BASIS_NOTE.strip() == UNIT_BASIS_SYMBOL['latex']

    def test_the_drawing_walks_the_same_unit_basis(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _unit_basis_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_unit_basis(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{UNIT_BASIS_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_unit_basis_flag(self):
        part = _unit_basis_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_unit_basis(converted)
        assert converted.unit_basis is True
        assert converted.value_text == f'5.000{UNIT_BASIS_NOTE}'


class TestUnitBasisFcf:
    """FCF-cell / overlay consume of ``unit_basis=True``. Not full D7.

    Overlay size-dim ``UB`` is this leftover's 3D
    note. The FCF leftover letters the same
    UB in the zone cell and widens the
    overlay box from the ASCII form. A
    tolerance is never ``is_unit_basis`` overlay
    strokes.
    """

    def test_a_tolerance_zone_letters_unit_basis_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_unit_basis_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, unit_basis=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unit_basis(callout) is False
        assert fcf_unit_basis_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.as_text() == '0.050 UB'
        assert 'UB' in (callout.label or '')
        assert world_label(callout).text
        assert 'UB' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_ub_in_the_fcf_cell(self):
        """Wave 188: NamedFace.tolerance(..., unit_basis=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import (
            fcf_layout_of, fcf_unit_basis_of,
        )

        part = _plate('view_fcf_ub_kwarg')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unit_basis=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unit_basis(callout) is False
        assert fcf_unit_basis_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.unit_basis is True
        assert part.tolerances[0].zone.as_text() == '0.050 UB'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '0.050(UB)'
        assert 'UB' in (callout.label or '')
        assert 'UB' in world_label(callout).text
        plain = _plate('view_fcf_ub_plain')
        plain.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_layout_of(part.tolerances[0]).width > (
            fcf_layout_of(plain.tolerances[0]).width)

    def test_a_plain_tolerance_is_not_fcf_unit_basis(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_unit_basis_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_unit_basis_of(part.tolerances[0]) is False
        assert fcf_unit_basis_of(None) is False
        assert fcf_unit_basis_of(object()) is False

    def test_the_fcf_box_widens_for_the_unit_basis_note(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            unit_basis=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.unit_basis is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '0.050(UB)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_a_plain_tolerance_does_not_invent_unit_basis(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_unit_basis(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050'
        assert 'UB' not in (callout.label or '')
        assert '(UB)' not in (callout.label or '')


def _average_height(part=None, **flags) -> Part:
    """5 mm height declared average (Y14.5 AVG)."""
    part = part or _plate('view_average')
    kwargs = dict(average=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestAverage:
    """3D Y14.5 average furniture. Not full D7.

    An ``average=True`` size or
    angle keeps the existing
    furniture and letters ``AVG``
    after the printed value.
    Unit basis (#1111), derived
    (#1105), TED box (#1098),
    translation, unequally
    disposed, and the rest of the
    note / prefix furniture stay on
    their own forms; the note
    composes with them.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_average(self):
        part = _average_height()
        (callout,) = callouts_from_part(part)
        assert is_average(callout)
        assert is_unit_basis(callout) is False
        assert is_derived(callout) is False
        assert is_translation(callout) is False
        assert is_unequally_disposed(callout) is False
        assert is_tangent_plane(callout) is False
        assert is_independency(callout) is False
        assert is_projected(callout) is False
        assert is_free_state(callout) is False
        assert is_envelope(callout) is False
        assert callout.average is True
        assert callout.unit_basis is False
        assert callout.derived is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{AVERAGE_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(AVERAGE_NOTE)
        assert AVERAGE_NOTE == ' AVG'

    def test_a_linear_without_average_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_average(callout) is False
        assert callout.average is False
        assert callout.value_text == '5.000'
        assert AVERAGE_NOTE not in (callout.value_text or '')
        assert AVERAGE_NOTE not in world_label(callout).text

    def test_unit_basis_without_average_is_not_average(self):
        part = _unit_basis_height()
        (callout,) = callouts_from_part(part)
        assert is_unit_basis(callout)
        assert is_average(callout) is False
        assert AVERAGE_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_average(self):
        part = _plate('view_average_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            average=True)
        (callout,) = callouts_from_part(part)
        assert is_average(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{AVERAGE_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import AVERAGE_SYMBOL

        assert AVERAGE_NOTE.strip() == AVERAGE_SYMBOL['svg']
        assert AVERAGE_NOTE.strip() == AVERAGE_SYMBOL['latex']

    def test_the_drawing_walks_the_same_average(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _average_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_average(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{AVERAGE_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_average_flag(self):
        part = _average_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_average(converted)
        assert converted.average is True
        assert converted.value_text == f'5.000{AVERAGE_NOTE}'


class TestAverageFcf:
    """FCF-cell / overlay consume of ``average=True``. Not full D7.

    Overlay size-dim ``AVG`` is this leftover's 3D
    note. The FCF leftover letters the same
    AVG in the zone cell and widens the
    overlay box from the ASCII form. A
    tolerance is never ``is_average`` overlay
    strokes.
    """

    def test_a_tolerance_zone_letters_average_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_average_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, average=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_average(callout) is False
        assert fcf_average_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.as_text() == '0.050 AVG'
        assert 'AVG' in (callout.label or '')
        assert world_label(callout).text
        assert 'AVG' in world_label(callout).text

    def test_named_face_tolerance_kwarg_letters_avg_in_the_fcf_cell(self):
        """Wave 189: NamedFace.tolerance(..., average=True)."""
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import (
            fcf_average_of, fcf_layout_of,
        )

        part = _plate('view_fcf_avg_kwarg')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            average=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_average(callout) is False
        assert fcf_average_of(part.tolerances[0]) is True
        assert part.tolerances[0].zone.average is True
        assert part.tolerances[0].zone.as_text() == '0.050 AVG'
        assert part.tolerances[0].zone.as_text(ascii_only=True) == '0.050(AVG)'
        assert 'AVG' in (callout.label or '')
        assert 'AVG' in world_label(callout).text
        plain = _plate('view_fcf_avg_plain')
        plain.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_layout_of(part.tolerances[0]).width > (
            fcf_layout_of(plain.tolerances[0]).width)

    def test_a_plain_tolerance_is_not_fcf_average(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )
        from kenforma.geometry.presentation_view import fcf_average_of

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        assert fcf_average_of(part.tolerances[0]) is False
        assert fcf_average_of(None) is False
        assert fcf_average_of(object()) is False

    def test_the_fcf_box_widens_for_the_average_note(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            average=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.average is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '0.050(AVG)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_a_plain_tolerance_does_not_invent_average(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_average(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050'
        assert 'AVG' not in (callout.label or '')
        assert '(AVG)' not in (callout.label or '')


def _mmc_height(part=None, **flags) -> Part:
    """5 mm height declared MMC (Y14.5 Ⓜ)."""
    part = part or _plate('view_mmc')
    kwargs = dict(mmc=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


def _lmc_height(part=None, **flags) -> Part:
    """5 mm height declared LMC (Y14.5 Ⓛ)."""
    part = part or _plate('view_lmc')
    kwargs = dict(lmc=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestMmc:
    """3D Y14.5 MMC furniture. Not full D7.

    An ``mmc=True`` size or
    angle keeps the existing
    furniture and letters ``Ⓜ``
    after the printed value.
    Average (#1117), unit basis
    (#1111), derived (#1105),
    and the rest of the note /
    prefix furniture stay on
    their own forms; the note
    composes with them.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_mmc(self):
        part = _mmc_height()
        (callout,) = callouts_from_part(part)
        assert is_mmc(callout)
        assert is_lmc(callout) is False
        assert is_average(callout) is False
        assert is_unit_basis(callout) is False
        assert is_derived(callout) is False
        assert is_envelope(callout) is False
        assert callout.mmc is True
        assert callout.lmc is False
        assert callout.average is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'5.000{MMC_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.endswith(MMC_NOTE)
        assert MMC_NOTE == ' Ⓜ'

    def test_a_linear_without_mmc_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_mmc(callout) is False
        assert is_lmc(callout) is False
        assert callout.mmc is False
        assert callout.value_text == '5.000'
        assert MMC_NOTE not in (callout.value_text or '')
        assert LMC_NOTE not in (callout.value_text or '')
        assert MMC_NOTE not in world_label(callout).text

    def test_average_without_mmc_is_not_mmc(self):
        part = _average_height()
        (callout,) = callouts_from_part(part)
        assert is_average(callout)
        assert is_mmc(callout) is False
        assert MMC_NOTE not in (callout.value_text or '')

    def test_an_angular_kind_letters_mmc(self):
        part = _plate('view_mmc_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            mmc=True)
        (callout,) = callouts_from_part(part)
        assert is_mmc(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'90.0{ANGULAR_DEGREE_SUFFIX}{MMC_NOTE}')
        assert world_label(callout).text == callout.value_text

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import MMC_SYMBOL

        assert MMC_NOTE.strip() == MMC_SYMBOL['svg']
        assert MMC_NOTE.strip() == MMC_SYMBOL['latex']

    def test_the_drawing_walks_the_same_mmc(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _mmc_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_mmc(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'5.000{MMC_NOTE}')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_mmc_flag(self):
        part = _mmc_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_mmc(converted)
        assert converted.mmc is True
        assert converted.value_text == f'5.000{MMC_NOTE}'


class TestLmc:
    """3D Y14.5 LMC furniture. Not full D7."""

    def test_a_linear_kind_letters_lmc(self):
        part = _lmc_height()
        (callout,) = callouts_from_part(part)
        assert is_lmc(callout)
        assert is_mmc(callout) is False
        assert callout.lmc is True
        assert callout.value_text == f'5.000{LMC_NOTE}'
        assert world_label(callout).text == callout.value_text
        assert LMC_NOTE == ' Ⓛ'

    def test_the_note_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import LMC_SYMBOL

        assert LMC_NOTE.strip() == LMC_SYMBOL['svg']
        assert LMC_NOTE.strip() == LMC_SYMBOL['latex']

    def test_metres_copy_keeps_the_lmc_flag(self):
        part = _lmc_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_lmc(converted)
        assert converted.lmc is True


def _diametral_height(part=None, **flags) -> Part:
    """5 mm height declared diametral (Y14.5 ⌀)."""
    part = part or _plate('view_diametral')
    kwargs = dict(diametral=True)
    kwargs.update(flags)
    part.named_face('Boss1.top').dimension(
        DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom',
        **kwargs)
    return part


class TestDiametral:
    """3D Y14.5 diametral-zone furniture. Not full D7.

    A ``diametral=True`` size or
    angle keeps the existing
    furniture and letters ``⌀``
    before the printed value.
    MMC (#1123), average (#1117),
    and the rest of the note /
    prefix furniture stay on
    their own forms; the prefix
    composes with them.
    DualBrep / CADFS / Decision 9
    / binary DWG+ODA unchanged.
    """

    def test_a_linear_kind_letters_diametral(self):
        part = _diametral_height()
        (callout,) = callouts_from_part(part)
        assert is_diametral(callout)
        assert is_mmc(callout) is False
        assert is_lmc(callout) is False
        assert is_average(callout) is False
        assert is_unit_basis(callout) is False
        assert is_derived(callout) is False
        assert is_envelope(callout) is False
        assert callout.diametral is True
        assert callout.mmc is False
        assert callout.average is False
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == f'{CIRCULAR_DIAMETER_PREFIX}5.000'
        assert world_label(callout).text == callout.value_text
        assert callout.value_text.startswith(CIRCULAR_DIAMETER_PREFIX)
        assert callout.value_text.count(CIRCULAR_DIAMETER_PREFIX) == 1
        assert CIRCULAR_DIAMETER_PREFIX == '⌀'

    def test_a_linear_without_diametral_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_diametral(callout) is False
        assert callout.diametral is False
        assert callout.value_text == '5.000'
        assert CIRCULAR_DIAMETER_PREFIX not in (callout.value_text or '')
        assert CIRCULAR_DIAMETER_PREFIX not in world_label(callout).text

    def test_mmc_without_diametral_is_not_diametral(self):
        part = _mmc_height()
        (callout,) = callouts_from_part(part)
        assert is_mmc(callout)
        assert is_diametral(callout) is False
        assert not (callout.value_text or '').startswith(
            CIRCULAR_DIAMETER_PREFIX)

    def test_diametral_does_not_double_letter_a_circular_kind(self):
        part = _thru_hole(diametral=True)
        (callout,) = callouts_from_part(part)
        assert is_diametral(callout)
        assert is_thru(callout)
        assert callout.value_text == (
            f'{CIRCULAR_DIAMETER_PREFIX}8.000{THRU_NOTE}')
        assert callout.value_text.count(CIRCULAR_DIAMETER_PREFIX) == 1
        assert world_label(callout).text == callout.value_text

    def test_an_angular_kind_letters_diametral(self):
        part = _plate('view_diametral_angle')
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.ANGULAR, 90.0 * degree, to='Boss1.side_3',
            diametral=True)
        (callout,) = callouts_from_part(part)
        assert is_diametral(callout)
        assert callout.dimension_kind is DimensionKind.ANGULAR
        assert callout.value_text == (
            f'{CIRCULAR_DIAMETER_PREFIX}90.0{ANGULAR_DEGREE_SUFFIX}')
        assert world_label(callout).text == callout.value_text

    def test_the_prefix_matches_the_symbol_registry(self):
        from kenforma.drawing.annotation._symbols import DIAMETER_SYMBOL

        assert CIRCULAR_DIAMETER_PREFIX == DIAMETER_SYMBOL['svg']

    def test_the_drawing_walks_the_same_diametral(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _diametral_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('hole.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_diametral(from_drawing[0])
        assert world_label(from_drawing[0]).text == (
            f'{CIRCULAR_DIAMETER_PREFIX}5.000')
        assert from_drawing[0].value_text == from_part[0].value_text

    def test_metres_copy_keeps_the_diametral_flag(self):
        part = _diametral_height()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_diametral(converted)
        assert converted.diametral is True
        assert converted.value_text == f'{CIRCULAR_DIAMETER_PREFIX}5.000'


class TestMmcFcf:
    """FCF-cell / overlay consume of ``mmc=True``. Not full D7."""

    def test_a_tolerance_zone_letters_mmc_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, mmc=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_mmc(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓜ'
        assert 'Ⓜ' in (callout.label or '')
        assert world_label(callout).text
        assert 'Ⓜ' in world_label(callout).text

    def test_a_tolerance_zone_letters_lmc_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS,
            ToleranceZone(0.05, lmc=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_lmc(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050 Ⓛ'
        assert 'Ⓛ' in (callout.label or '')

    def test_the_fcf_box_widens_for_the_mmc_note(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05),
            mmc=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.FLATNESS,
                zone=ToleranceZone(0.05),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.mmc is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == '0.050(M)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_a_plain_tolerance_does_not_invent_mmc(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_mmc(callout) is False
        assert is_lmc(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.050'
        assert 'Ⓜ' not in (callout.label or '')
        assert '(M)' not in (callout.label or '')
        assert 'Ⓛ' not in (callout.label or '')


class TestDiametralFcf:
    """FCF-cell / overlay consume of ``diametral=True``. Not full D7."""

    def test_a_tolerance_zone_letters_diametral_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.STRAIGHTNESS,
            ToleranceZone(0.1, diametral=True))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_diametral(callout) is False
        assert part.tolerances[0].zone.as_text() == '⌀0.100'
        assert '⌀' in (callout.label or '')
        assert world_label(callout).text
        assert '⌀' in world_label(callout).text

    def test_named_face_diametral_sets_the_zone(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, FeatureControlFrame, ToleranceZone,
            compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.STRAIGHTNESS, ToleranceZone(0.1),
            diametral=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.STRAIGHTNESS,
                zone=ToleranceZone(0.1),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].zone.diametral is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][0].text == 'D0.100'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_diametral_does_not_double_letter_on_the_overlay(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.STRAIGHTNESS,
            ToleranceZone(0.1, diametral=True),
            diametral=True)
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert part.tolerances[0].zone.as_text() == '⌀0.100'
        assert (callout.label or '').count('⌀') == 1

    def test_a_plain_tolerance_does_not_invent_diametral(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').tolerance(
            Characteristic.STRAIGHTNESS, ToleranceZone(0.1))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_diametral(callout) is False
        assert part.tolerances[0].zone.as_text() == '0.100'
        assert '⌀' not in (callout.label or '')
        assert 'D0.' not in (callout.label or '')


class TestDatumMmcFcf:
    """FCF-cell / overlay consume of datum-letter MMC / LMC. Not full D7."""

    def test_a_datum_letters_mmc_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',), datum_mmc='A')
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_mmc(callout) is False
        assert part.tolerances[0].datums[0].as_text() == 'AⓂ'
        assert 'AⓂ' in (callout.label or '')
        assert world_label(callout).text
        assert 'AⓂ' in world_label(callout).text

    def test_a_datum_letters_lmc_in_the_fcf_cell(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',), datum_lmc='A')
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_lmc(callout) is False
        assert part.tolerances[0].datums[0].as_text() == 'AⓁ'
        assert 'AⓁ' in (callout.label or '')

    def test_the_fcf_box_widens_for_the_datum_mmc_note(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, DatumReference, FeatureControlFrame,
            ToleranceZone, compute_frame_geometry,
        )
        from kenforma.geometry.tolerance import frame_for_tolerance

        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',), datum_mmc='A')
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        sheet = compute_frame_geometry(
            frame_for_tolerance(part.tolerances[0]),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        plain = compute_frame_geometry(
            FeatureControlFrame(
                characteristic=Characteristic.PERPENDICULARITY,
                zone=ToleranceZone(0.05),
                datums=(DatumReference('A'),),
            ),
            origin=(0.0, 0.0),
            ascii_only=True,
        )
        assert part.tolerances[0].datums[0].mmc is True
        assert callout.fcf is not None
        assert callout.fcf.width == pytest.approx(sheet.width)
        assert sheet.width > plain.width
        assert sheet.rows[0][-1].text == 'A(M)'
        strokes = fcf_from_callout(callout)
        assert {s.role for s in strokes} == {ROLE_FCF}
        assert len(strokes) == 4 + len(callout.fcf.verticals)

    def test_datum_mmc_does_not_double_letter_on_the_overlay(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, DatumReference, Modifier, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=(DatumReference('A', Modifier.MMC, mmc=True),))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert part.tolerances[0].datums[0].as_text() == 'AⓂ'
        assert (callout.label or '').count('Ⓜ') == 1

    def test_a_plain_datum_does_not_invent_mmc(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.bottom').tolerance(
            Characteristic.PERPENDICULARITY, ToleranceZone(0.05),
            datums=('A',))
        (callout,) = [
            c for c in callouts_from_part(part) if c.kind == KIND_TOLERANCE]
        assert is_mmc(callout) is False
        assert is_lmc(callout) is False
        assert part.tolerances[0].datums[0].as_text() == 'A'
        assert 'Ⓜ' not in (callout.label or '')
        assert '(M)' not in (callout.label or '')
        assert 'Ⓛ' not in (callout.label or '')


class TestLeaderElbow:
    """3D Y14.5 §3.3.17 circle on the leader elbow. Not full D7.

    An ``all_around=True`` size or
    angle keeps the ``↻`` note (#985)
    and paints an open circle on the
    land from the letters toward the
    feature. Origin (#846), all over
    (#991), all around (#985),
    between (#980), and the rest of
    the note / prefix furniture stay
    on their own forms. DualBrep /
    CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_an_all_around_linear_paints_the_circle(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_leader_elbow(callout)
        assert is_all_over(callout) is False
        edges = leader_elbow_circle_from_callout(callout)
        assert len(edges) >= 3
        assert {s.role for s in edges} == {ROLE_LEADER_ELBOW}
        assert world_label(callout).text == f'5.000{ALL_AROUND_NOTE}'

    def test_the_circle_is_centred_on_the_elbow(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        center = leader_elbow_mm(callout)
        attach = callout.origin
        text = drawn_text_point_mm(callout)
        assert center is not None
        assert text is not None
        assert math.dist(attach, center) + math.dist(center, text) == (
            pytest.approx(math.dist(attach, text)))
        land = min(LEADER_ELBOW_LANDING_MM, 0.5 * math.dist(attach, text))
        assert math.dist(center, text) == pytest.approx(land)
        radius = 0.5 * LEADER_ELBOW_CIRCLE_DIAMETER_MM
        for stroke in leader_elbow_circle_from_callout(callout):
            assert math.dist(stroke.start, center) == pytest.approx(radius)
            assert math.dist(stroke.end, center) == pytest.approx(radius)

    def test_the_circle_sits_in_the_annotation_plane(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        center = leader_elbow_mm(callout)
        for stroke in leader_elbow_circle_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - center[0],
                    point[1] - center[1],
                    point[2] - center[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_the_circle_is_closed(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        edges = leader_elbow_circle_from_callout(callout)
        assert edges[0].start == pytest.approx(edges[-1].end)

    def test_the_helper_is_the_named_circle(self):
        origin = (0.0, 0.0, 0.0)
        edges = leader_elbow_circle_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            diameter=4.0)
        assert edges is not None
        assert len(edges) >= 3
        for start, end in edges:
            assert math.dist(start, origin) == pytest.approx(2.0)
            assert math.dist(end, origin) == pytest.approx(2.0)
        assert edges[0][0] == pytest.approx(edges[-1][1])

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert leader_elbow_circle_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            diameter=4.0) is None
        assert leader_elbow_circle_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            diameter=0.0) is None

    def test_a_linear_without_all_around_has_no_circle(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_leader_elbow(callout) is False
        assert leader_elbow_mm(callout) is None
        assert leader_elbow_circle_from_callout(callout) == ()
        assert world_leader_elbow_circle(callout) == ()

    def test_an_all_over_without_all_around_has_no_circle(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_all_around(callout) is False
        assert is_leader_elbow(callout) is False
        assert leader_elbow_circle_from_callout(callout) == ()

    def test_all_around_plus_all_over_still_paints_the_single_circle(self):
        part = _all_around_height(all_over=True)
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_all_over(callout)
        assert is_leader_elbow(callout)
        edges = leader_elbow_circle_from_callout(callout)
        assert len(edges) >= 3
        assert {s.role for s in edges} == {ROLE_LEADER_ELBOW}
        assert ALL_AROUND_NOTE in callout.value_text
        assert ALL_OVER_NOTE in callout.value_text

    def test_a_circular_kind_paints_the_circle_on_the_rim_leader(self):
        part = _plate('view_elbow_radial')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, all_around=True)
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_circular_leader(callout)
        center = leader_elbow_mm(callout)
        rim = circular_rim_mm(callout)
        text = drawn_text_point_mm(callout)
        assert center is not None and rim is not None and text is not None
        assert math.dist(rim, center) + math.dist(center, text) == (
            pytest.approx(math.dist(rim, text)))
        edges = leader_elbow_circle_from_callout(callout)
        assert len(edges) >= 3

    def test_a_datum_and_a_tolerance_have_no_elbow_circle(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_leader_elbow(callout) is False
            assert leader_elbow_circle_from_callout(callout) == ()

    def test_world_leader_elbow_circle_is_metres(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        drawn = leader_elbow_circle_from_callout(callout)
        world = world_leader_elbow_circle(callout)
        assert len(world) == len(drawn)
        assert world[0].role == ROLE_LEADER_ELBOW
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_lands_the_circle_on_the_leader(self):
        part = _all_around_height()
        part.named_face('Boss1.top').present_at((20.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_leader_elbow(callout)
        assert callout.text_point == pytest.approx((20.0, 10.0, 15.0))
        center = leader_elbow_mm(callout)
        text = drawn_text_point_mm(callout)
        assert math.dist(center, text) == pytest.approx(
            min(LEADER_ELBOW_LANDING_MM,
                0.5 * math.dist(callout.origin, text)))
        edges = leader_elbow_circle_from_callout(callout)
        assert len(edges) >= 3

    def test_the_drawing_walks_the_same_circle(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _all_around_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_leader_elbow(from_drawing[0])
        assert leader_elbow_circle_from_callout(from_drawing[0]) == (
            leader_elbow_circle_from_callout(from_part[0]))
        assert world_leader_elbow_circle(from_drawing[0]) == (
            world_leader_elbow_circle(from_part[0]))
        assert world_label(from_drawing[0]).text == (
            f'5.000{ALL_AROUND_NOTE}')


class TestLeaderElbowDouble:
    """3D Y14.5 §3.3.18 double circle on the leader elbow. Not full D7.

    An ``all_over=True`` size or
    angle keeps the ``◎`` note (#991)
    and paints two concentric circles
    on the land from the letters toward
    the feature. Origin (#846), all
    around (#985), the single
    leader-elbow circle (#998),
    between (#980), and the rest of
    the note / prefix furniture stay
    on their own forms. DualBrep /
    CADFS / Decision 9 / binary
    DWG+ODA unchanged.
    """

    def test_an_all_over_linear_paints_the_double_circle(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_leader_elbow_double(callout)
        assert is_all_around(callout) is False
        assert is_leader_elbow(callout) is False
        edges = leader_elbow_double_from_callout(callout)
        assert len(edges) >= 6
        assert {s.role for s in edges} == {ROLE_LEADER_ELBOW_DOUBLE}
        assert world_label(callout).text == f'5.000{ALL_OVER_NOTE}'

    def test_the_rings_are_concentric_on_the_elbow(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        center = leader_elbow_double_mm(callout)
        attach = callout.origin
        text = drawn_text_point_mm(callout)
        assert center is not None
        assert text is not None
        assert math.dist(attach, center) + math.dist(center, text) == (
            pytest.approx(math.dist(attach, text)))
        land = min(LEADER_ELBOW_LANDING_MM, 0.5 * math.dist(attach, text))
        assert math.dist(center, text) == pytest.approx(land)
        radii = {
            round(math.dist(stroke.start, center), 9)
            for stroke in leader_elbow_double_from_callout(callout)
        }
        assert radii == {
            round(0.5 * LEADER_ELBOW_DOUBLE_INNER_DIAMETER_MM, 9),
            round(0.5 * LEADER_ELBOW_DOUBLE_OUTER_DIAMETER_MM, 9),
        }
        for stroke in leader_elbow_double_from_callout(callout):
            assert math.dist(stroke.start, center) == pytest.approx(
                math.dist(stroke.end, center))

    def test_the_rings_sit_in_the_annotation_plane(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        center = leader_elbow_double_mm(callout)
        for stroke in leader_elbow_double_from_callout(callout):
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - center[0],
                    point[1] - center[1],
                    point[2] - center[2],
                )
                assert (
                    offset[0] * callout.normal[0]
                    + offset[1] * callout.normal[1]
                    + offset[2] * callout.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_each_ring_is_closed(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        edges = leader_elbow_double_from_callout(callout)
        mid = len(edges) // 2
        outer, inner = edges[:mid], edges[mid:]
        assert outer[0].start == pytest.approx(outer[-1].end)
        assert inner[0].start == pytest.approx(inner[-1].end)

    def test_the_helper_is_the_named_double_circle(self):
        origin = (0.0, 0.0, 0.0)
        edges = leader_elbow_double_circle_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            outer=4.0, inner=2.0)
        assert edges is not None
        assert len(edges) >= 6
        radii = {
            round(math.dist(start, origin), 9)
            for start, end in edges
        }
        assert radii == {2.0, 1.0}
        mid = len(edges) // 2
        assert edges[0][0] == pytest.approx(edges[mid - 1][1])
        assert edges[mid][0] == pytest.approx(edges[-1][1])

    def test_a_degenerate_plane_is_omitted_not_invented(self):
        assert leader_elbow_double_circle_mm(
            (0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            outer=4.0, inner=2.0) is None
        assert leader_elbow_double_circle_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            outer=0.0, inner=0.0) is None
        assert leader_elbow_double_circle_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            outer=2.0, inner=2.0) is None
        assert leader_elbow_double_circle_mm(
            (0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0),
            outer=1.0, inner=2.0) is None

    def test_a_linear_without_all_over_has_no_double_circle(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_leader_elbow_double(callout) is False
        assert leader_elbow_double_mm(callout) is None
        assert leader_elbow_double_from_callout(callout) == ()
        assert world_leader_elbow_double(callout) == ()

    def test_an_all_around_without_all_over_has_no_double_circle(self):
        part = _all_around_height()
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_all_over(callout) is False
        assert is_leader_elbow(callout)
        assert is_leader_elbow_double(callout) is False
        assert leader_elbow_double_from_callout(callout) == ()
        assert leader_elbow_circle_from_callout(callout)

    def test_all_over_plus_all_around_shares_the_land(self):
        part = _all_over_height(all_around=True)
        (callout,) = callouts_from_part(part)
        assert is_all_around(callout)
        assert is_all_over(callout)
        assert is_leader_elbow(callout)
        assert is_leader_elbow_double(callout)
        single = leader_elbow_mm(callout)
        double = leader_elbow_double_mm(callout)
        assert single == pytest.approx(double)
        outer = {
            s for s in leader_elbow_double_from_callout(callout)
            if math.dist(s.start, double) == pytest.approx(
                0.5 * LEADER_ELBOW_DOUBLE_OUTER_DIAMETER_MM)
        }
        assert outer
        assert leader_elbow_circle_from_callout(callout)
        assert ALL_AROUND_NOTE in callout.value_text
        assert ALL_OVER_NOTE in callout.value_text

    def test_a_circular_kind_paints_the_double_circle_on_the_rim_leader(self):
        part = _plate('view_double_radial')
        part.named_face('Boss1.top').dimension(
            DimensionKind.DIAMETRAL, 8.0 * mm, all_over=True)
        (callout,) = callouts_from_part(part)
        assert is_all_over(callout)
        assert is_circular_leader(callout)
        center = leader_elbow_double_mm(callout)
        rim = circular_rim_mm(callout)
        text = drawn_text_point_mm(callout)
        assert center is not None and rim is not None and text is not None
        assert math.dist(rim, center) + math.dist(center, text) == (
            pytest.approx(math.dist(rim, text)))
        edges = leader_elbow_double_from_callout(callout)
        assert len(edges) >= 6

    def test_a_datum_and_a_tolerance_have_no_double_circle(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        for callout in callouts_from_part(part):
            assert is_leader_elbow_double(callout) is False
            assert leader_elbow_double_from_callout(callout) == ()

    def test_world_leader_elbow_double_is_metres(self):
        part = _all_over_height()
        (callout,) = callouts_from_part(part)
        drawn = leader_elbow_double_from_callout(callout)
        world = world_leader_elbow_double(callout)
        assert len(world) == len(drawn)
        assert world[0].role == ROLE_LEADER_ELBOW_DOUBLE
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))
        assert world[0].end == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].end))

    def test_author_present_at_still_lands_the_double_circle_on_the_leader(self):
        part = _all_over_height()
        part.named_face('Boss1.top').present_at((20.0, 10.0, 15.0))
        (callout,) = callouts_from_part(part)
        assert is_leader_elbow_double(callout)
        assert callout.text_point == pytest.approx((20.0, 10.0, 15.0))
        center = leader_elbow_double_mm(callout)
        text = drawn_text_point_mm(callout)
        assert math.dist(center, text) == pytest.approx(
            min(LEADER_ELBOW_LANDING_MM,
                0.5 * math.dist(callout.origin, text)))
        edges = leader_elbow_double_from_callout(callout)
        assert len(edges) >= 6

    def test_the_drawing_walks_the_same_double_circle(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _all_over_height()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_leader_elbow_double(from_drawing[0])
        assert leader_elbow_double_from_callout(from_drawing[0]) == (
            leader_elbow_double_from_callout(from_part[0]))
        assert world_leader_elbow_double(from_drawing[0]) == (
            world_leader_elbow_double(from_part[0]))
        assert world_label(from_drawing[0]).text == (
            f'5.000{ALL_OVER_NOTE}')


def _plate_with_datum_target(*, area=None, extra=False) -> Part:
    """Datum A plus one (or two) Y14.5 §4.24 targets on the top face."""
    part = _plate('view_datum_target')
    part.named_face('Boss1.top').as_datum('A')
    part.named_face('Boss1.top').datum_target(1, area=area)
    if extra:
        part.named_face('Boss1.top').datum_target(2, area=6.0)
    return part


class TestDatumTarget:
    """3D Y14.5 §4.24 datum-target divided circle. Not full D7.

    A declared target paints the sheet's divided
    circle on the presentation overlay. Point
    targets add the X on the feature. The boxed
    datum letter stays #756. DualBrep / CADFS /
    Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_point_target_paints_the_divided_circle_and_x(self):
        part = _plate_with_datum_target()
        callouts = callouts_from_part(part)
        kinds = [c.kind for c in callouts]
        assert KIND_DATUM in kinds
        assert KIND_DATUM_TARGET in kinds
        target = next(c for c in callouts if is_datum_target(c))
        assert is_datum_target_point(target)
        assert target.label == 'A1'
        assert target.datum_target_index == 1
        assert target.datum_target_area is None
        edges = datum_target_from_callout(target)
        assert len(edges) >= 5
        assert {s.role for s in edges} == {ROLE_DATUM_TARGET}
        assert world_label(target).text == 'A1'
        # circle + divider + two X arms
        assert len(datum_target_from_callout(target)) > len(
            datum_target_circle_mm(
                datum_target_center_mm(target),
                target.in_plane_x,
                _unit_cross(target),
            )
        )
        assert arrows_from_callout(target) == ()
        assert datum_triangle_from_callout(target) == ()

    def test_an_area_target_omits_the_x_and_letters_the_diameter(self):
        part = _plate_with_datum_target(area=6.0)
        target = next(c for c in callouts_from_part(part) if is_datum_target(c))
        assert is_datum_target_point(target) is False
        assert target.datum_target_area == pytest.approx(6.0)
        assert world_label(target).text == 'A1 ⌀6.000'
        center = datum_target_center_mm(target)
        x_edges = datum_target_x_mm(
            target.origin, target.in_plane_x, _unit_cross(target))
        painted = datum_target_from_callout(target)
        assert x_edges is not None
        assert all(
            stroke.start != x_edges[0][0] or stroke.end != x_edges[0][1]
            for stroke in painted
        )
        radii = {
            round(math.dist(stroke.start, center), 9)
            for stroke in painted
            if math.dist(stroke.start, center) == pytest.approx(
                math.dist(stroke.end, center), abs=1e-9)
        }
        assert round(0.5 * DATUM_TARGET_DIAMETER_MM, 9) in radii

    def test_the_circle_sits_in_the_annotation_plane(self):
        part = _plate_with_datum_target()
        target = next(c for c in callouts_from_part(part) if is_datum_target(c))
        center = datum_target_center_mm(target)
        for stroke in datum_target_from_callout(target):
            if math.dist(stroke.start, target.origin) < DATUM_TARGET_X_ARM_MM * 2:
                continue
            for point in (stroke.start, stroke.end):
                offset = (
                    point[0] - center[0],
                    point[1] - center[1],
                    point[2] - center[2],
                )
                assert (
                    offset[0] * target.normal[0]
                    + offset[1] * target.normal[1]
                    + offset[2] * target.normal[2]
                ) == pytest.approx(0.0, abs=1e-9)

    def test_a_second_target_steps_off_the_first(self):
        part = _plate_with_datum_target(extra=True)
        targets = [c for c in callouts_from_part(part) if is_datum_target(c)]
        assert len(targets) == 2
        first = next(c for c in targets if c.datum_target_index == 1)
        second = next(c for c in targets if c.datum_target_index == 2)
        a = datum_target_center_mm(first)
        b = datum_target_center_mm(second)
        assert math.dist(a, b) == pytest.approx(
            DATUM_TARGET_DIAMETER_MM + DATUM_TARGET_GAP_MM)
        assert world_label(second).text == 'A2 ⌀6.000'

    def test_the_helper_is_the_named_divided_circle(self):
        origin = (0.0, 0.0, 0.0)
        edges = datum_target_circle_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), diameter=10.0)
        assert edges is not None
        assert len(edges) >= 4
        divider = edges[-1]
        assert divider[0] == pytest.approx((-5.0, 0.0, 0.0))
        assert divider[1] == pytest.approx((5.0, 0.0, 0.0))
        assert datum_target_circle_mm(
            origin, (0.0, 0.0, 0.0), (0.0, 1.0, 0.0)) is None
        cross = datum_target_x_mm(
            origin, (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), arm=1.5)
        assert cross == (
            ((-1.5, 0.0, 0.0), (1.5, 0.0, 0.0)),
            ((0.0, -1.5, 0.0), (0.0, 1.5, 0.0)),
        )

    def test_a_dimension_is_not_a_datum_target(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_datum_target(callout) is False
        assert datum_target_from_callout(callout) == ()
        assert world_datum_target(callout) == ()

    def test_a_datum_letter_is_not_a_datum_target(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        assert callout.kind == KIND_DATUM
        assert is_datum_target(callout) is False
        assert datum_target_from_callout(callout) == ()
        assert datum_triangle_from_callout(callout)

    def test_targets_walk_after_datums_before_tolerances(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate_with_datum_target()
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        kinds = [c.kind for c in callouts_from_part(part)]
        assert kinds == [KIND_DATUM, KIND_DATUM_TARGET, KIND_TOLERANCE]

    def test_the_drawing_walks_the_same_target(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _plate_with_datum_target()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = [
            c for c in callouts_from_part(part) if is_datum_target(c)]
        from_drawing = [
            c for c in callouts_from_drawing(drawing) if is_datum_target(c)]
        assert from_drawing == from_part
        assert datum_target_from_callout(from_drawing[0]) == (
            datum_target_from_callout(from_part[0]))
        assert world_datum_target(from_drawing[0]) == (
            world_datum_target(from_part[0]))

    def test_world_datum_target_is_metres(self):
        part = _plate_with_datum_target()
        target = next(c for c in callouts_from_part(part) if is_datum_target(c))
        drawn = datum_target_from_callout(target)
        world = world_datum_target(target)
        assert len(world) == len(drawn)
        assert world[0].start == pytest.approx(
            tuple(c / 1000.0 for c in drawn[0].start))

    def test_metres_copy_keeps_the_target_fields(self):
        part = _plate_with_datum_target(area=6.0)
        target = next(c for c in callouts_from_part(part) if is_datum_target(c))
        converted = target.as_metres()
        assert is_datum_target(converted)
        assert converted.datum_target_index == 1
        assert converted.datum_target_area == pytest.approx(6.0)
        assert converted.datum_target_movable is False


class TestMovableDatumTarget:
    """3D Y14.5 §4.24 movable datum-target triangle. Not full D7.

    ``movable=True`` paints a filled triangle on the
    leader, just outside the divided circle toward the
    feature. A fixed target stays #1023. DualBrep /
    CADFS / Decision 9 / binary DWG+ODA unchanged.
    """

    def _movable_plate(self, *, area=None):
        part = _plate('view_movable_datum_target')
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').datum_target(
            1, area=area, movable=True)
        return part

    def test_a_movable_target_paints_the_leader_triangle(self):
        part = self._movable_plate()
        target = next(
            c for c in callouts_from_part(part) if is_datum_target(c))
        assert is_movable_datum_target(target)
        assert target.datum_target_movable is True
        triangles = movable_datum_target_from_callout(target)
        assert len(triangles) == 1
        assert triangles[0].role == ROLE_MOVABLE_DATUM_TARGET
        # The divided circle is still #1023 furniture.
        edges = datum_target_from_callout(target)
        assert {s.role for s in edges} == {ROLE_DATUM_TARGET}
        assert world_label(target).text == 'A1'
        # The boxed-letter triangle stays #756.
        assert datum_triangle_from_callout(target) == ()
        assert arrows_from_callout(target) == ()

    def test_the_triangle_sits_on_the_leader_outside_the_circle(self):
        part = self._movable_plate()
        target = next(
            c for c in callouts_from_part(part) if is_datum_target(c))
        center = datum_target_center_mm(target)
        base = movable_datum_target_base_mm(target)
        (triangle,) = movable_datum_target_from_callout(target)
        radius = 0.5 * DATUM_TARGET_DIAMETER_MM
        assert math.dist(base, center) == pytest.approx(
            radius + MOVABLE_DATUM_TARGET_GAP_MM)
        # Apex points at the feature (origin).
        assert math.dist(triangle.tip, target.origin) < math.dist(
            base, target.origin)
        # Equilateral side matches the #756 triangle.
        side_a = math.dist(triangle.base_a, triangle.base_b)
        side_b = math.dist(triangle.tip, triangle.base_a)
        side_c = math.dist(triangle.tip, triangle.base_b)
        assert side_a == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert side_b == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        assert side_c == pytest.approx(DATUM_TRIANGLE_SIDE_MM)
        # In the annotation plane.
        for point in triangle.vertices():
            rel = (
                point[0] - center[0],
                point[1] - center[1],
                point[2] - center[2],
            )
            assert (rel[0] * target.normal[0]
                    + rel[1] * target.normal[1]
                    + rel[2] * target.normal[2]) == pytest.approx(
                        0.0, abs=1e-9)

    def test_a_fixed_target_is_not_movable(self):
        part = _plate_with_datum_target()
        target = next(
            c for c in callouts_from_part(part) if is_datum_target(c))
        assert is_movable_datum_target(target) is False
        assert movable_datum_target_from_callout(target) == ()
        assert world_movable_datum_target(target) == ()
        assert target.datum_target_movable is False

    def test_a_datum_letter_is_not_a_movable_target(self):
        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        (callout,) = callouts_from_part(part)
        assert is_movable_datum_target(callout) is False
        assert movable_datum_target_from_callout(callout) == ()

    def test_a_dimension_is_not_a_movable_target(self):
        part = _plate()
        part.named_face('Boss1.top').dimension(
            DimensionKind.LINEAR, 5.0 * mm, to='Boss1.bottom')
        (callout,) = callouts_from_part(part)
        assert is_movable_datum_target(callout) is False
        assert movable_datum_target_from_callout(callout) == ()

    def test_an_area_target_can_be_movable(self):
        part = self._movable_plate(area=6.0)
        target = next(
            c for c in callouts_from_part(part) if is_datum_target(c))
        assert is_movable_datum_target(target)
        assert is_datum_target_point(target) is False
        assert world_label(target).text == 'A1 ⌀6.000'
        assert movable_datum_target_from_callout(target)

    def test_world_movable_is_metres(self):
        part = self._movable_plate()
        target = next(
            c for c in callouts_from_part(part) if is_datum_target(c))
        drawn = movable_datum_target_from_callout(target)[0]
        world = world_movable_datum_target(target)[0]
        assert world.role == ROLE_MOVABLE_DATUM_TARGET
        assert world.tip == pytest.approx(
            tuple(c / 1000.0 for c in drawn.tip))
        side = math.dist(world.base_a, world.base_b)
        assert side == pytest.approx(DATUM_TRIANGLE_SIDE_MM / 1000.0)
        assert side < 0.01

    def test_the_drawing_walks_the_same_movable(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = self._movable_plate()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = [
            c for c in callouts_from_part(part) if is_datum_target(c)]
        from_drawing = [
            c for c in callouts_from_drawing(drawing) if is_datum_target(c)]
        assert from_drawing == from_part
        assert is_movable_datum_target(from_drawing[0])
        assert movable_datum_target_from_callout(from_drawing[0]) == (
            movable_datum_target_from_callout(from_part[0]))
        assert world_movable_datum_target(from_drawing[0]) == (
            world_movable_datum_target(from_part[0]))

    def test_metres_copy_keeps_the_movable_flag(self):
        part = self._movable_plate()
        target = next(
            c for c in callouts_from_part(part) if is_datum_target(c))
        converted = target.as_metres()
        assert is_movable_datum_target(converted)
        assert converted.datum_target_movable is True


def _unit_cross(callout):
    n = callout.normal
    x = callout.in_plane_x
    y = (
        n[1] * x[2] - n[2] * x[1],
        n[2] * x[0] - n[0] * x[2],
        n[0] * x[1] - n[1] * x[0],
    )
    mag = math.sqrt(y[0] * y[0] + y[1] * y[1] + y[2] * y[2])
    return (y[0] / mag, y[1] / mag, y[2] / mag)


def _arrows_outside_width(part=None, **flags) -> Part:
    """40 mm width declared arrows-outside (fits; author forces the form)."""
    part = part or _plate('view_arrows_out')
    kwargs = dict(arrows_outside=True)
    kwargs.update(flags)
    part.named_face('Boss1.side_0').dimension(
        DimensionKind.LINEAR, 40.0 * mm, to='Boss1.side_2',
        **kwargs)
    return part


class TestArrowsOutside:
    """3D Y14.5 §1.7.2 / §1.7.6 authored arrows-outside. Not full D7.

    A ``arrows_outside=True`` size or angle keeps the existing
    furniture and forces the automatic narrow-span form even
    when the printed value fits. Automatic #792 stays the
    width switch; this leftover is the author flag.
    DualBrep / CADFS / Decision 9 / binary DWG+ODA unchanged.
    """

    def test_a_wide_span_without_the_flag_stays_inside(self):
        callout = _callout_with_span(40.0, value_text='40.000')
        assert is_narrow_span(callout) is False
        assert is_arrows_outside(callout) is False
        assert uses_arrows_outside(callout) is False
        assert len(dimension_line_from_callout(callout)) == 1
        assert value_leader_from_callout(callout) == ()

    def test_a_wide_span_with_the_flag_is_outside(self):
        callout = _callout_with_span(
            40.0, value_text='40.000', arrows_outside=True)
        assert is_narrow_span(callout) is False
        assert is_arrows_outside(callout)
        assert uses_arrows_outside(callout)
        assert callout.arrows_outside is True
        start, end = offset_span_mm(callout)
        arrows = [a for a in arrows_from_callout(callout)
                  if a.role == ROLE_SPAN]
        assert len(arrows) == 2
        stubs = dimension_line_from_callout(callout)
        assert len(stubs) == 2
        assert stubs[0].end == pytest.approx(start)
        assert stubs[1].start == pytest.approx(end)
        assert value_leader_from_callout(callout)

    def test_the_part_walk_letters_the_same_form(self):
        part = _arrows_outside_width()
        (callout,) = callouts_from_part(part)
        assert is_arrows_outside(callout)
        assert is_narrow_span(callout) is False
        assert uses_arrows_outside(callout)
        assert callout.arrows_outside is True
        assert callout.dimension_kind is DimensionKind.LINEAR
        assert callout.value_text == '40.000'
        assert len(dimension_line_from_callout(callout)) == 2
        assert value_leader_from_callout(callout)
        assert world_label(callout).text == '40.000'

    def test_a_linear_without_arrows_outside_stays_plain(self):
        part = _plate()
        part.named_face('Boss1.side_0').dimension(
            DimensionKind.LINEAR, 40.0 * mm, to='Boss1.side_2')
        (callout,) = callouts_from_part(part)
        assert is_arrows_outside(callout) is False
        assert callout.arrows_outside is False
        assert is_narrow_span(callout) is False
        assert len(dimension_line_from_callout(callout)) == 1

    def test_diametral_without_arrows_outside_is_not_arrows_outside(self):
        part = _diametral_height()
        (callout,) = callouts_from_part(part)
        assert is_diametral(callout)
        assert is_arrows_outside(callout) is False

    def test_a_datum_and_a_tolerance_are_not_arrows_outside(self):
        from kenforma.drawing.annotation.gdt import (
            Characteristic, ToleranceZone,
        )

        part = _plate()
        part.named_face('Boss1.top').as_datum('A')
        part.named_face('Boss1.top').tolerance(
            Characteristic.FLATNESS, ToleranceZone(0.05))
        datum, tolerance = callouts_from_part(part)
        assert is_arrows_outside(datum) is False
        assert is_arrows_outside(tolerance) is False
        assert uses_arrows_outside(datum) is False
        assert uses_arrows_outside(tolerance) is False

    def test_the_drawing_walks_the_same_arrows_outside(self):
        from kenforma.drawing.document import Drawing, PartRef
        from kenforma.drawing.sheet import Sheet
        from pathlib import Path

        part = _arrows_outside_width()
        drawing = Drawing(sheet=Sheet.B())
        drawing.add_part_ref(PartRef(path=Path('plate.kenforma'), part=part))
        from_part = callouts_from_part(part)
        from_drawing = callouts_from_drawing(drawing)
        assert from_drawing == from_part
        assert is_arrows_outside(from_drawing[0])
        assert dimension_line_from_callout(from_drawing[0]) == (
            dimension_line_from_callout(from_part[0]))

    def test_metres_copy_keeps_the_arrows_outside_flag(self):
        part = _arrows_outside_width()
        (callout,) = callouts_from_part(part)
        converted = callout.as_metres()
        assert is_arrows_outside(converted)
        assert converted.arrows_outside is True
        assert converted.value_text == '40.000'
