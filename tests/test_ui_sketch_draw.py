"""
U1 item 4, drawing half — the gesture, without Qt.

``kenforma.ui.sketch_draw`` decides whether a sitting frame can author,
where a ray hits the plane, and what a press / move / release means.
Writing the file is ``tests/test_ui_sketch_emit.py``. The window half
is ``tests/test_ui_sketch_on_plane_wiring.py``.
"""

from __future__ import annotations

import math

from kenforma.geometry.face_frame import FaceFrame
from kenforma.geometry.sketch_frame import sketch_plane_frame
from kenforma.ui.sketch_draw import (
    CLICK_PX, MIN_LENGTH_M, TOOL_ARC, TOOL_CENTER_RECTANGLE, TOOL_CENTER_SLOT,
    TOOL_CENTERLINE, TOOL_COPY, TOOL_ELLIPSE, TOOL_LINE, TOOL_MOVE,
    TOOL_POINT, TOOL_POLYGON,
    TOOL_RECTANGLE, TOOL_REGULAR_POLYGON,
    TOOL_JOG_LINE, TOOL_MIDPOINT_LINE, TOOL_PARALLELOGRAM, TOOL_PERIMETER_CIRCLE,
    TOOL_STRETCH,
    TOOL_TANGENT_ARC,
    TOOL_THREE_POINT_ARC,
    TOOL_THREE_POINT_CENTER,
    TOOL_THREE_POINT_CORNER,
    TOOL_SLOT, TOOL_SPLINE, TYPED_LENGTH_TOOLS, SketchDrawSession,
    SketchStroke, can_author,
    cannot_author_reason, center_rectangle_corners, center_slot_centres,
    ellipse_axes, ellipse_is_writable, ellipse_polyline, face_handle, hit_uv,
    plane_name, plane_offset_si, polygon_is_writable, polygon_signed_area,
    qt_pixel_ray, rectangle_corners, regular_polygon_vertices,
    slot_is_writable, slot_profile, slot_radius, spline_is_writable,
    spline_polyline, three_point_arc_locus,
    three_point_arc_refusal,
    unwrap_sweep, uv_at_pixel, world_from_uv,
)
from kenforma.ui.sketch_on_plane import (
    SketchOnPlane, place_on_identifier, place_on_offset, place_on_standard,
)


def _xy():
    return place_on_standard('xy')


def _face(monkeypatch):
    from kenforma.geometry import face_frame as ff

    top = FaceFrame('plane', (0.0, 0.0, 0.00635), normal=(0.0, 0.0, 1.0))
    monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: top)
    return place_on_identifier('Boss1.top', object())


# ── Who can author ────────────────────────────────────────────────────────────

class TestCanAuthor:

    def test_xy_can(self):
        assert can_author(_xy()) is True
        assert plane_name(_xy()) == 'XY'
        assert plane_offset_si(_xy()) == 0.0

    def test_an_offset_of_xy_can(self):
        placed = place_on_offset('xy', 0.00635)
        assert can_author(placed) is True
        assert plane_name(placed) == 'XY'
        assert abs(plane_offset_si(placed) - 0.00635) < 1e-12

    def test_a_named_planar_face_can(self, monkeypatch):
        placed = _face(monkeypatch)
        assert can_author(placed) is True
        assert face_handle(placed) == 'Boss1.top'
        assert plane_name(placed) is None

    def test_a_cylinder_cannot(self, monkeypatch):
        from kenforma.geometry import face_frame as ff

        wall = FaceFrame('cylinder', (0.0, 0.0, 0.0),
                         axis=(0.0, 0.0, 1.0), radius=0.005)
        monkeypatch.setattr(ff, 'named_face_frame', lambda part, ident: wall)
        got = place_on_identifier('Cyl.lateral', object())
        assert can_author(got) is False
        assert face_handle(got) is None

    def test_nothing_cannot(self):
        assert can_author(None) is False
        assert 'No sketch plane' in cannot_author_reason(None)


# ── Projection ────────────────────────────────────────────────────────────────

class TestHitUv:

    def test_a_ray_along_minus_z_hits_xy_at_the_origin(self):
        frame = sketch_plane_frame('XY')
        assert hit_uv((0.0, 0.0, 1.0), (0.0, 0.0, -1.0), frame) == (0.0, 0.0)

    def test_an_offset_hit_is_in_sketch_uv(self):
        frame = sketch_plane_frame('XY')
        uv = hit_uv((0.02, -0.01, 1.0), (0.0, 0.0, -1.0), frame)
        assert abs(uv[0] - 0.02) < 1e-12
        assert abs(uv[1] + 0.01) < 1e-12

    def test_a_ray_behind_the_camera_misses(self):
        frame = sketch_plane_frame('XY')
        assert hit_uv((0.0, 0.0, 1.0), (0.0, 0.0, 1.0), frame) is None

    def test_a_parallel_ray_misses(self):
        frame = sketch_plane_frame('XY')
        assert hit_uv((0.0, 0.0, 1.0), (1.0, 0.0, 0.0), frame) is None

    def test_world_from_uv_round_trips_on_xz(self):
        frame = sketch_plane_frame('XZ', 0.01)
        world = world_from_uv(frame, 0.03, 0.04)
        # XZ: origin (0, offset, 0); +x is +X; +y is +Z.
        assert abs(world[0] - 0.03) < 1e-12
        assert abs(world[1] - 0.01) < 1e-12
        assert abs(world[2] - 0.04) < 1e-12

    def test_a_centre_pixel_hits_the_camera_target(self):
        """Looking down −Z at the origin, the widget centre is (0, 0).

        ``qt_pixel_ray`` adds the same +0.5 that ``pick_at`` does
        (GL samples at pixel centres), so the integer pixel at
        (width/2, height/2) is half a pixel off the optical axis.
        The property is "near the origin", not the hair.
        """
        frame = sketch_plane_frame('XY')
        uv = uv_at_pixel(100.0, 50.0, 200.0, 100.0,
                         (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), 90.0, frame)
        assert uv is not None
        assert abs(uv[0]) < 0.01
        assert abs(uv[1]) < 0.01

    def test_qt_pixel_ray_flips_y_the_way_pick_at_does(self):
        """A pixel at the top of the widget is +Y in the camera."""
        top = qt_pixel_ray(100.0, 0.0, 200.0, 100.0,
                           (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), 90.0)
        bottom = qt_pixel_ray(100.0, 99.0, 200.0, 100.0,
                              (0.0, 0.0, 1.0), (0.0, 0.0, 0.0), 90.0)
        assert top is not None and bottom is not None
        # Camera at +Z looking at origin; +Y on screen is world +Y.
        assert top[1][1] > bottom[1][1]


# ── The gesture ───────────────────────────────────────────────────────────────

class TestTheSession:

    def test_a_drag_commits_a_line(self):
        s = SketchDrawSession()
        assert s.press((0.0, 0.0), (10.0, 10.0)) is None
        draft = s.move((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert draft is not None and draft.kind == 'line'
        stroke = s.release((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'line'
        assert stroke.start == (0.0, 0.0)
        assert stroke.end == (0.02, 0.0)
        assert s.pending is False

    def test_a_click_starts_a_circle_and_the_next_click_commits_it(self):
        s = SketchDrawSession()
        s.press((0.01, 0.02), (5.0, 5.0))
        assert s.release((0.01, 0.02), (5.0, 5.0)) is None
        assert s.pending is True
        assert s.draft is not None and s.draft.kind == 'circle'
        s.press((0.01, 0.05), (5.0, 40.0))
        stroke = s.release((0.01, 0.05), (5.0, 40.0))
        assert stroke.kind == 'circle'
        assert stroke.start == (0.01, 0.02)
        assert math.isclose(stroke.radius, 0.03)
        assert s.pending is False

    def test_esc_drops_an_in_progress_line(self):
        s = SketchDrawSession()
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False
        assert s.release((0.04, 0.0), (20.0, 0.0)) is None

    def test_esc_drops_a_circle_waiting_for_its_radius(self):
        s = SketchDrawSession()
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False

    def test_a_zero_length_drag_writes_nothing(self):
        s = SketchDrawSession()
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((MIN_LENGTH_M / 2, 0.0), (20.0, 0.0))
        assert s.release((MIN_LENGTH_M / 2, 0.0), (20.0, 0.0)) is None

    def test_a_zero_radius_click_stays_pending(self):
        s = SketchDrawSession()
        s.press((0.0, 0.0), (0.0, 0.0))
        s.release((0.0, 0.0), (0.0, 0.0))
        s.press((0.0, 0.0), (0.0, 0.0))
        assert s.release((0.0, 0.0), (0.0, 0.0)) is None
        assert s.pending is True

    def test_a_miss_does_not_start_a_stroke(self):
        s = SketchDrawSession()
        s.press(None, (0.0, 0.0))
        assert s.pending is False
        assert s.release(None, (0.0, 0.0)) is None

    def test_cancel_is_false_when_idle(self):
        assert SketchDrawSession().cancel() is False


class TestPointAndCenterline:

    def test_each_point_click_commits_one_point(self):
        s = SketchDrawSession(tool=TOOL_POINT)
        s.press((0.01, 0.02), (5.0, 5.0))
        first = s.release((0.01, 0.02), (5.0, 5.0))
        assert first.kind == 'point'
        assert first.start == (0.01, 0.02)
        assert s.pending is False
        s.press((0.04, 0.0), (20.0, 5.0))
        second = s.release((0.04, 0.0), (20.0, 5.0))
        assert second.kind == 'point'
        assert second.start == (0.04, 0.0)
        assert s.pending is False

    def test_a_release_without_a_press_writes_no_point(self):
        s = SketchDrawSession(tool=TOOL_POINT)
        assert s.release((0.01, 0.02), (5.0, 5.0)) is None
        assert s.pending is False

    def test_centerline_click_click_chains_two_segments(self):
        s = SketchDrawSession(tool=TOOL_CENTERLINE)
        s.press((0.0, 0.0), (0.0, 0.0))
        assert s.release((0.0, 0.0), (0.0, 0.0)) is None
        assert s.pending is True
        s.press((0.02, 0.0), (20.0, 0.0))
        first = s.release((0.02, 0.0), (20.0, 0.0))
        assert first.kind == 'centerline'
        assert first.start == (0.0, 0.0)
        assert first.end == (0.02, 0.0)
        assert s.pending is True
        s.press((0.02, 0.02), (20.0, 20.0))
        second = s.release((0.02, 0.02), (20.0, 20.0))
        assert second.kind == 'centerline'
        assert second.start == (0.02, 0.0)
        assert second.end == (0.02, 0.02)
        assert s.end_chain() is True
        assert s.pending is False

    def test_line_drag_commits_and_does_not_chain(self):
        s = SketchDrawSession(tool=TOOL_LINE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.03, 0.0), (0.0 + CLICK_PX + 2, 0.0))
        stroke = s.release((0.03, 0.0), (0.0 + CLICK_PX + 2, 0.0))
        assert stroke.kind == 'line'
        assert stroke.start == (0.0, 0.0)
        assert stroke.end == (0.03, 0.0)
        assert s.pending is False
        s.press((0.01, 0.02), (10.0, 20.0))
        s.move((0.04, 0.02), (10.0 + CLICK_PX + 2, 20.0))
        second = s.release((0.04, 0.02), (10.0 + CLICK_PX + 2, 20.0))
        assert second.kind == 'line'
        assert second.start == (0.01, 0.02)
        assert second.end == (0.04, 0.02)
        assert s.pending is False


def test_a_typed_length_sets_the_line():
    """Parity plan S4: a typed length writes that length; Esc writes nothing."""
    s = SketchDrawSession(tool=TOOL_LINE)
    assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
    s.move((0.03, 0.04), (30.0, 40.0))
    stroke = s.apply_number(0.010)
    assert stroke.kind == 'line'
    assert stroke.start == (0.0, 0.0)
    assert abs(stroke.end[0] - 0.006) < 1e-12
    assert abs(stroke.end[1] - 0.008) < 1e-12
    assert s.length_stage is True
    next_stroke = s.apply_number(0.010)
    assert next_stroke.kind == 'line'
    assert abs(next_stroke.start[0] - 0.006) < 1e-12
    assert abs(next_stroke.start[1] - 0.008) < 1e-12
    idle = SketchDrawSession(tool=TOOL_LINE)
    assert _click(idle, (0.0, 0.0), (0.0, 0.0)) is None
    assert idle.cancel() is True
    assert idle.pending is False
    assert idle.apply_number(0.010) is None


def test_a_typed_length_sets_the_centerline():
    s = SketchDrawSession(tool=TOOL_CENTERLINE)
    assert s.apply_number(0.010) is None
    assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
    s.move((0.03, 0.04), (30.0, 40.0))
    stroke = s.apply_number(0.010)
    assert stroke.kind == 'centerline'
    assert stroke.start == (0.0, 0.0)
    assert abs(stroke.end[0] - 0.006) < 1e-12
    assert abs(stroke.end[1] - 0.008) < 1e-12
    assert s.length_stage is True
    next_stroke = s.apply_number(0.010)
    assert next_stroke.kind == 'centerline'
    assert abs(next_stroke.start[0] - 0.006) < 1e-12
    assert abs(next_stroke.start[1] - 0.008) < 1e-12
    assert s.apply_number(MIN_LENGTH_M / 10) is None
    assert s.apply_number(float('nan')) is None
    assert s.apply_number(float('inf')) is None
    # Exhaustive catalog pin, not a Centerline behaviour check.
    # Centerline stays on LINE_CHAIN_TOOLS → _commit_line_chain;
    # a CLICK3 tool in this set does not change that path.
    assert TYPED_LENGTH_TOOLS == frozenset({
        TOOL_CENTER_RECTANGLE, TOOL_REGULAR_POLYGON, TOOL_SLOT,
        TOOL_CENTER_SLOT, TOOL_LINE, TOOL_CENTERLINE, TOOL_MIDPOINT_LINE,
        TOOL_THREE_POINT_CORNER, TOOL_THREE_POINT_CENTER, TOOL_PARALLELOGRAM,
        TOOL_THREE_POINT_ARC, TOOL_TANGENT_ARC, TOOL_PERIMETER_CIRCLE,
        TOOL_MOVE, TOOL_COPY, TOOL_STRETCH,
        TOOL_JOG_LINE,
    })
    from kenforma.ui.sketch_draw import CLICK3_TOOLS, LINE_CHAIN_TOOLS
    assert TOOL_CENTERLINE in LINE_CHAIN_TOOLS
    assert TOOL_CENTERLINE not in CLICK3_TOOLS
    assert TOOL_PERIMETER_CIRCLE in CLICK3_TOOLS
    assert TOOL_PERIMETER_CIRCLE not in LINE_CHAIN_TOOLS
    idle = SketchDrawSession(tool=TOOL_CENTERLINE)
    assert _click(idle, (0.0, 0.0), (0.0, 0.0)) is None
    assert idle.cancel() is True
    assert idle.pending is False


# ── Arc: centre-radius-sweep ──────────────────────────────────────────────────

class TestAnArc:

    def test_click_drag_then_click_commits_a_centre_radius_sweep(self):
        s = SketchDrawSession(tool=TOOL_ARC)
        assert s.press((0.0, 0.0), (10.0, 10.0)) is None
        draft = s.move((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert draft is not None and draft.kind == 'arc'
        assert s.release((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0)) is None
        assert s.pending is True
        s.press((0.0, 0.02), (10.0, 40.0))
        stroke = s.release((0.0, 0.02), (10.0, 40.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'arc'
        assert stroke.start == (0.0, 0.0)
        assert math.isclose(stroke.radius, 0.02)
        assert math.isclose(stroke.start_angle, 0.0)
        assert math.isclose(stroke.sweep_angle, math.pi / 2, rel_tol=1e-9)
        assert s.pending is False

    def test_three_clicks_also_commit(self):
        """A click names the centre; the next two lock start and end."""
        s = SketchDrawSession(tool=TOOL_ARC)
        s.press((0.0, 0.0), (0.0, 0.0))
        assert s.release((0.0, 0.0), (0.0, 0.0)) is None
        s.press((0.03, 0.0), (20.0, 0.0))
        assert s.release((0.03, 0.0), (20.0, 0.0)) is None
        s.press((0.0, -0.03), (0.0, 20.0))
        stroke = s.release((0.0, -0.03), (0.0, 20.0))
        assert stroke.kind == 'arc'
        assert math.isclose(stroke.sweep_angle, -math.pi / 2, rel_tol=1e-9)

    def test_esc_drops_an_in_progress_arc(self):
        s = SketchDrawSession(tool=TOOL_ARC)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        s.release((0.04, 0.0), (20.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False
        assert s.release((0.0, 0.04), (0.0, 20.0)) is None

    def test_a_zero_sweep_stays_pending(self):
        s = SketchDrawSession(tool=TOOL_ARC)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.02, 0.0), (20.0, 0.0))
        s.release((0.02, 0.0), (20.0, 0.0))
        s.press((0.02, 0.0), (20.0, 0.0))
        assert s.release((0.02, 0.0), (20.0, 0.0)) is None
        assert s.pending is True

    def test_unwrap_keeps_a_three_quarter_turn(self):
        start = 0.0
        sweep = 0.0
        for angle in (0.1, 1.0, 2.0, 3.0, 3.5, -2.5):
            sweep = unwrap_sweep(start, angle, sweep)
        # -2.5 rad from +X is ~217°, which continuing CCW past π
        # unwraps to ~3.78 rad, not the short clockwise hop.
        assert sweep > math.pi


def _arc_xy(centre, radius, angle):
    return (centre[0] + radius * math.cos(angle),
            centre[1] + radius * math.sin(angle))


def _assert_p3_on_sweep(centre, radius, start, sweep, p3):
    assert abs(math.hypot(p3[0] - centre[0], p3[1] - centre[1]) - radius) < 1e-9
    ang = math.atan2(p3[1] - centre[1], p3[0] - centre[0])
    two = 2.0 * math.pi
    if sweep >= 0.0:
        t = (ang - start) % two
        assert t <= sweep + 1e-9
    else:
        t = (start - ang) % two
        assert t <= -sweep + 1e-9


def test_three_point_arc_writes_center_radius_sweep():
    """Three clicks become one sk.arc. Geometry is independent of the helper."""
    p1, p2 = (0.0, 0.0), (0.02, 0.0)
    chord, half = 0.02, 0.01
    p3_below = (0.01, -0.005)
    sagitta = 0.005
    expect_r = chord * chord / (8.0 * sagitta) + sagitta / 2.0
    expect_sweep = 2.0 * math.asin(half / expect_r)
    s = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    assert _click(s, p1, (0.0, 0.0)) is None
    assert s.click_stage == 1
    assert _click(s, p2, (20.0, 0.0)) is None
    assert s.length_stage is True
    s.move(p3_below, (10.0, -5.0))
    assert s.draft is not None and s.draft.kind == 'arc'
    stroke = _click(s, p3_below, (10.0, -5.0))
    assert stroke.kind == 'arc'
    assert p3_below[1] < 0.0
    assert abs(stroke.radius - expect_r) < 1e-12
    assert abs(stroke.start[0] - half) < 1e-12
    assert stroke.start[1] > 0.0
    assert abs(stroke.start[1] - (expect_r - sagitta)) < 1e-12
    assert stroke.sweep_angle > 0.0
    assert stroke.sweep_angle < math.pi
    assert abs(stroke.sweep_angle - expect_sweep) < 1e-12
    start_xy = _arc_xy(stroke.start, stroke.radius, stroke.start_angle)
    end_xy = _arc_xy(
        stroke.start, stroke.radius,
        stroke.start_angle + stroke.sweep_angle)
    assert math.hypot(start_xy[0] - p1[0], start_xy[1] - p1[1]) < 1e-12
    assert math.hypot(end_xy[0] - p2[0], end_xy[1] - p2[1]) < 1e-12
    _assert_p3_on_sweep(
        stroke.start, stroke.radius, stroke.start_angle,
        stroke.sweep_angle, p3_below)
    assert s.pending is False
    p3_major = (0.01, 0.04)
    sag_major = 0.04
    major_r = chord * chord / (8.0 * sag_major) + sag_major / 2.0
    minor = 2.0 * math.asin(half / major_r)
    major = 2.0 * math.pi - minor
    major_s = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(major_s, p1, (0.0, 0.0))
    _click(major_s, p2, (20.0, 0.0))
    major_stroke = _click(major_s, p3_major, (10.0, 40.0))
    assert abs(major_stroke.radius - major_r) < 1e-12
    assert abs(major_stroke.sweep_angle) > math.pi
    assert abs(abs(major_stroke.sweep_angle) - major) < 1e-12
    major_start = _arc_xy(
        major_stroke.start, major_stroke.radius, major_stroke.start_angle)
    major_end = _arc_xy(
        major_stroke.start, major_stroke.radius,
        major_stroke.start_angle + major_stroke.sweep_angle)
    assert math.hypot(major_start[0] - p1[0], major_start[1] - p1[1]) < 1e-12
    assert math.hypot(major_end[0] - p2[0], major_end[1] - p2[1]) < 1e-12
    _assert_p3_on_sweep(
        major_stroke.start, major_stroke.radius, major_stroke.start_angle,
        major_stroke.sweep_angle, p3_major)
    assert three_point_arc_locus(p1, p2, (0.01, 0.0)) is None
    assert str(three_point_arc_refusal(p1, p2, (0.01, 0.0))) == (
        'The three points are in a line. Pick a point off the chord.')
    collinear = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(collinear, p1, (0.0, 0.0))
    _click(collinear, p2, (20.0, 0.0))
    assert _click(collinear, (0.01, 0.0), (10.0, 0.0)) is None
    assert collinear.pending is True
    assert collinear.status_hint == (
        'The three points are in a line. Pick a point off the chord.')
    coincident = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(coincident, p1, (0.0, 0.0))
    assert _click(coincident, p1, (0.0, 0.0)) is None
    assert coincident.click_stage == 1
    assert coincident.status_hint == (
        'The start and end are the same point. Pick a different end.')
    z1, z2, z3 = (0.0, 0.0), (0.02, 0.0), (0.01, 100.0)
    assert three_point_arc_locus(z1, z2, z3) is None
    assert str(three_point_arc_refusal(z1, z2, z3)) == (
        'That arc has no sweep. Pick a point that bends the chord.')
    zero = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(zero, z1, (0.0, 0.0))
    _click(zero, z2, (20.0, 0.0))
    assert _click(zero, z3, (10.0, 10.0)) is None
    assert zero.pending is True
    assert zero.status_hint == (
        'That arc has no sweep. Pick a point that bends the chord.')


def test_three_point_arc_typed_radius_bulge_both_sides():
    """Typed radius is not a semicircle; hover picks opposite centres."""
    p1, p2 = (0.0, 0.0), (0.02, 0.0)
    radius, half = 0.02, 0.01
    h = math.sqrt(radius * radius - half * half)
    expect_sweep = 2.0 * math.asin(half / radius)
    up = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(up, p1, (0.0, 0.0))
    _click(up, p2, (20.0, 0.0))
    up.move((0.01, 0.01), (10.0, 10.0))
    above = up.apply_number(radius)
    assert above is not None
    assert abs(above.radius - radius) < 1e-12
    assert abs(above.start[0] - half) < 1e-12
    assert above.start[1] < 0.0
    assert abs(above.start[1] + h) < 1e-12
    assert above.sweep_angle < 0.0
    assert abs(above.sweep_angle + expect_sweep) < 1e-12
    down = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(down, p1, (0.0, 0.0))
    _click(down, p2, (20.0, 0.0))
    down.move((0.01, -0.01), (10.0, -10.0))
    below = down.apply_number(radius)
    assert below is not None
    assert abs(below.start[0] - half) < 1e-12
    assert below.start[1] > 0.0
    assert abs(below.start[1] - h) < 1e-12
    assert below.sweep_angle > 0.0
    assert abs(below.sweep_angle - expect_sweep) < 1e-12
    assert above.sweep_angle * below.sweep_angle < 0.0
    short = SketchDrawSession(tool=TOOL_THREE_POINT_ARC)
    _click(short, p1, (0.0, 0.0))
    _click(short, p2, (20.0, 0.0))
    short.move((0.01, 0.01), (10.0, 10.0))
    assert short.apply_number(0.005) is None
    assert short.pending is True
    assert short.status_hint == (
        'That radius is shorter than half the chord. Type a larger radius.')


# ── Rectangle: opposite-corner click-drag ─────────────────────────────────────

class TestARectangle:

    def test_a_drag_commits_opposite_corners(self):
        s = SketchDrawSession(tool=TOOL_RECTANGLE)
        assert s.press((0.01, 0.02), (10.0, 10.0)) is None
        draft = s.move((0.04, 0.05), (10.0 + CLICK_PX + 1, 30.0))
        assert draft is not None and draft.kind == 'rectangle'
        stroke = s.release((0.04, 0.05), (10.0 + CLICK_PX + 1, 30.0))
        assert stroke.kind == 'rectangle'
        assert stroke.start == (0.01, 0.02)
        assert stroke.end == (0.04, 0.05)
        assert s.pending is False

    def test_a_click_writes_nothing(self):
        s = SketchDrawSession(tool=TOOL_RECTANGLE)
        s.press((0.0, 0.0), (0.0, 0.0))
        assert s.release((0.0, 0.0), (0.0, 0.0)) is None
        assert s.pending is False

    def test_a_zero_height_drag_writes_nothing(self):
        s = SketchDrawSession(tool=TOOL_RECTANGLE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        assert s.release((0.04, 0.0), (20.0, 0.0)) is None

    def test_esc_drops_an_in_progress_rectangle(self):
        s = SketchDrawSession(tool=TOOL_RECTANGLE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.03), (20.0, 15.0))
        assert s.cancel() is True
        assert s.release((0.04, 0.03), (20.0, 15.0)) is None

    def test_corners_walk_start_then_u_then_opposite_then_v(self):
        assert rectangle_corners((0.0, 0.0), (0.02, 0.01)) == (
            (0.0, 0.0), (0.02, 0.0), (0.02, 0.01), (0.0, 0.01))

    def test_switching_tool_drops_the_draft(self):
        s = SketchDrawSession()
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        assert s.pending is True
        s.set_tool(TOOL_RECTANGLE)
        assert s.pending is False
        assert s.tool == TOOL_RECTANGLE


class TestACentreRectangle:

    def test_two_clicks_are_four_lines_about_the_first_click(self):
        s = SketchDrawSession(tool=TOOL_CENTER_RECTANGLE)
        assert _click(s, (0.02, 0.01), (10.0, 10.0)) is None
        assert s.pending is True
        draft = s.move((0.04, 0.03), (40.0, 40.0))
        assert draft is not None and draft.kind == 'center_rectangle'
        stroke = _click(s, (0.04, 0.03), (40.0, 40.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'center_rectangle'
        assert stroke.start == (0.02, 0.01)
        assert stroke.end == (0.04, 0.03)
        corners = center_rectangle_corners(stroke.start, stroke.end)
        assert corners[2] == (0.04, 0.03)
        assert math.isclose(corners[0][0], 0.0)
        assert math.isclose(corners[0][1], -0.01)
        assert s.pending is False

    def test_click_drag_also_commits(self):
        s = SketchDrawSession(tool=TOOL_CENTER_RECTANGLE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.02, 0.01), (10.0 + CLICK_PX + 1, 10.0))
        stroke = s.release((0.02, 0.01), (10.0 + CLICK_PX + 1, 10.0))
        assert stroke.kind == 'center_rectangle'
        assert stroke.start == (0.0, 0.0)

    def test_typed_length_commits_a_square(self):
        s = SketchDrawSession(tool=TOOL_CENTER_RECTANGLE)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        stroke = s.apply_number(0.02)
        assert stroke.kind == 'center_rectangle'
        assert stroke.end == (0.01, 0.01)

    def test_esc_drops_an_in_progress_centre_rectangle(self):
        s = SketchDrawSession(tool=TOOL_CENTER_RECTANGLE)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        s.move((0.02, 0.01), (20.0, 10.0))
        assert s.cancel() is True
        assert s.pending is False


# ── Polygon: click vertices, click the first again to close ───────────────────

def _click(session, uv, px):
    session.press(uv, px)
    return session.release(uv, px)


class TestAPolygon:

    def test_three_clicks_then_the_first_commits(self):
        s = SketchDrawSession(tool=TOOL_POLYGON)
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        assert s.pending is True
        draft = s.move((0.02, 0.0), (40.0, 10.0))
        assert draft is not None and draft.kind == 'polygon'
        assert _click(s, (0.02, 0.0), (40.0, 10.0)) is None
        assert _click(s, (0.01, 0.02), (25.0, 40.0)) is None
        stroke = _click(s, (0.0, 0.0), (10.0, 10.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'polygon'
        assert stroke.points == ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))
        assert s.pending is False

    def test_five_sides_commit(self):
        s = SketchDrawSession(tool=TOOL_POLYGON)
        verts = (
            (0.0, 0.0), (0.02, 0.0), (0.03, 0.015),
            (0.01, 0.03), (-0.01, 0.015),
        )
        pixels = (
            (10.0, 10.0), (50.0, 10.0), (60.0, 40.0),
            (30.0, 60.0), (0.0, 40.0),
        )
        for uv, px in zip(verts, pixels):
            assert _click(s, uv, px) is None
        stroke = _click(s, verts[0], pixels[0])
        assert stroke.kind == 'polygon'
        assert stroke.points == verts
        assert len(stroke.points) == 5

    def test_closing_with_two_vertices_writes_nothing(self):
        s = SketchDrawSession(tool=TOOL_POLYGON)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        assert s.pending is True
        assert len(s.draft.points) == 2

    def test_a_zero_length_side_is_ignored(self):
        s = SketchDrawSession(tool=TOOL_POLYGON)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        assert _click(s, (0.02, 0.0), (40.0, 10.0)) is None
        assert len(s.draft.points) == 2

    def test_esc_drops_an_in_progress_polygon(self):
        s = SketchDrawSession(tool=TOOL_POLYGON)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        _click(s, (0.01, 0.02), (25.0, 40.0))
        assert s.cancel() is True
        assert s.pending is False
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        assert s.draft.points == ((0.0, 0.0),)

    def test_switching_tool_drops_the_vertices(self):
        s = SketchDrawSession(tool=TOOL_POLYGON)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        s.set_tool(TOOL_RECTANGLE)
        assert s.pending is False
        assert s.tool == TOOL_RECTANGLE

    def test_collinear_three_is_not_writable(self):
        pts = ((0.0, 0.0), (0.02, 0.0), (0.04, 0.0))
        assert polygon_is_writable(pts) is False
        assert abs(polygon_signed_area(pts)) < 1e-18

    def test_a_triangle_is_writable(self):
        pts = ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))
        assert polygon_is_writable(pts) is True
        assert polygon_signed_area(pts) > 0.0

    def test_auto_is_still_the_default(self):
        s = SketchDrawSession()
        assert s.tool == 'auto'
        s.press((0.0, 0.0), (10.0, 10.0))
        s.move((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        stroke = s.release((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert stroke.kind == 'line'


# ── Slot: centre-to-centre, then width ────────────────────────────────────────

class TestASlot:

    def test_click_drag_then_click_commits_two_centres_and_a_width(self):
        s = SketchDrawSession(tool=TOOL_SLOT)
        assert s.press((0.0, 0.0), (10.0, 10.0)) is None
        draft = s.move((0.04, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert draft is not None and draft.kind == 'slot'
        assert s.release((0.04, 0.0), (10.0 + CLICK_PX + 1, 10.0)) is None
        assert s.pending is True
        s.press((0.02, 0.01), (30.0, 40.0))
        stroke = s.release((0.02, 0.01), (30.0, 40.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'slot'
        assert stroke.start == (0.0, 0.0)
        assert stroke.end == (0.04, 0.0)
        assert math.isclose(stroke.radius, 0.01)
        assert s.pending is False

    def test_three_clicks_also_commit(self):
        s = SketchDrawSession(tool=TOOL_SLOT)
        assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
        assert _click(s, (0.03, 0.0), (20.0, 0.0)) is None
        stroke = _click(s, (0.0, 0.02), (0.0, 20.0))
        assert stroke.kind == 'slot'
        assert stroke.start == (0.0, 0.0)
        assert stroke.end == (0.03, 0.0)
        assert math.isclose(stroke.radius, 0.02)

    def test_esc_drops_an_in_progress_slot(self):
        s = SketchDrawSession(tool=TOOL_SLOT)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        s.release((0.04, 0.0), (20.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False
        assert s.release((0.0, 0.02), (0.0, 20.0)) is None

    def test_a_zero_width_stays_pending(self):
        s = SketchDrawSession(tool=TOOL_SLOT)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        s.release((0.04, 0.0), (20.0, 0.0))
        s.press((0.02, 0.0), (10.0, 0.0))
        assert s.release((0.02, 0.0), (10.0, 0.0)) is None
        assert s.pending is True

    def test_a_zero_length_centre_line_does_not_lock(self):
        s = SketchDrawSession(tool=TOOL_SLOT)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((MIN_LENGTH_M / 2, 0.0), (20.0, 0.0))
        assert s.release((MIN_LENGTH_M / 2, 0.0), (20.0, 0.0)) is None
        assert s.pending is False

    def test_switching_tool_drops_the_draft(self):
        s = SketchDrawSession(tool=TOOL_SLOT)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        assert s.pending is True
        s.set_tool(TOOL_RECTANGLE)
        assert s.pending is False
        assert s.tool == TOOL_RECTANGLE

    def test_profile_is_two_semicircles_and_two_tangents(self):
        geo = slot_profile((0.0, 0.0), (0.04, 0.0), 0.01)
        assert geo is not None
        assert math.isclose(geo.sweep, math.pi)
        assert math.isclose(geo.start_angle_1, math.pi / 2)
        assert math.isclose(geo.start_angle_2, -math.pi / 2)
        assert math.isclose(geo.plus_1[0], 0.0) and math.isclose(geo.plus_1[1], 0.01)
        assert math.isclose(geo.plus_2[0], 0.04) and math.isclose(geo.plus_2[1], 0.01)
        assert math.isclose(geo.minus_1[0], 0.0) and math.isclose(geo.minus_1[1], -0.01)
        assert math.isclose(geo.minus_2[0], 0.04) and math.isclose(geo.minus_2[1], -0.01)
        assert slot_is_writable((0.0, 0.0), (0.04, 0.0), 0.01) is True
        assert slot_is_writable((0.0, 0.0), (0.0, 0.0), 0.01) is False
        assert slot_is_writable((0.0, 0.0), (0.04, 0.0), 0.0) is False
        assert math.isclose(slot_radius((0.0, 0.0), (0.04, 0.0), (0.02, -0.015)), 0.015)


# ── Spline: click interpolation points ────────────────────────────────────────

class TestASpline:

    def test_three_clicks_then_the_last_commits_open(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        assert s.pending is True
        draft = s.move((0.02, 0.0), (40.0, 10.0))
        assert draft is not None and draft.kind == 'spline'
        assert _click(s, (0.02, 0.0), (40.0, 10.0)) is None
        assert _click(s, (0.01, 0.02), (25.0, 40.0)) is None
        stroke = _click(s, (0.01, 0.02), (25.0, 40.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'spline'
        assert stroke.closed is False
        assert stroke.points == ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))
        assert s.pending is False

    def test_clicking_the_first_closes(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        _click(s, (0.01, 0.02), (25.0, 40.0))
        stroke = _click(s, (0.0, 0.0), (10.0, 10.0))
        assert stroke.kind == 'spline'
        assert stroke.closed is True
        assert stroke.points == ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))

    def test_two_points_then_the_last_commits(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        stroke = _click(s, (0.02, 0.0), (40.0, 10.0))
        assert stroke.kind == 'spline'
        assert stroke.closed is False
        assert stroke.points == ((0.0, 0.0), (0.02, 0.0))

    def test_closing_with_two_vertices_writes_nothing(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        assert s.pending is True
        assert len(s.draft.points) == 2

    def test_a_zero_length_node_is_ignored(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        # A new point that is not the last pixel and not the first,
        # but lands on the last node in UV, is a no-op add.
        assert _click(s, (0.02, 0.0), (55.0, 10.0)) is None
        assert len(s.draft.points) == 2

    def test_esc_drops_an_in_progress_spline(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        _click(s, (0.02, 0.0), (40.0, 10.0))
        _click(s, (0.01, 0.02), (25.0, 40.0))
        assert s.cancel() is True
        assert s.pending is False
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        assert s.draft.points == ((0.0, 0.0),)

    def test_switching_tool_drops_the_nodes(self):
        s = SketchDrawSession(tool=TOOL_SPLINE)
        _click(s, (0.0, 0.0), (10.0, 10.0))
        s.set_tool(TOOL_RECTANGLE)
        assert s.pending is False
        assert s.tool == TOOL_RECTANGLE

    def test_one_point_is_not_writable(self):
        assert spline_is_writable(((0.0, 0.0),), closed=False) is False
        assert spline_is_writable(((0.0, 0.0), (0.02, 0.0)),
                                  closed=True) is False

    def test_two_points_are_writable_open(self):
        pts = ((0.0, 0.0), (0.02, 0.0))
        assert spline_is_writable(pts, closed=False) is True

    def test_a_triangle_is_writable_closed(self):
        pts = ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))
        assert spline_is_writable(pts, closed=True) is True

    def test_collinear_three_is_still_writable(self):
        pts = ((0.0, 0.0), (0.02, 0.0), (0.04, 0.0))
        assert spline_is_writable(pts, closed=False) is True

    def test_the_polyline_passes_through_the_nodes(self):
        pts = ((0.0, 0.0), (0.02, 0.0), (0.01, 0.02))
        samples = spline_polyline(pts, closed=False)
        assert samples[0] == pts[0]
        assert samples[-1] == pts[-1]
        assert len(samples) > 3

    def test_auto_is_still_the_default(self):
        s = SketchDrawSession()
        assert s.tool == 'auto'
        s.press((0.0, 0.0), (10.0, 10.0))
        s.move((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        stroke = s.release((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert stroke.kind == 'line'


# ── Ellipse: centre-major-minor ───────────────────────────────────────────────

class TestAnEllipse:

    def test_click_drag_then_click_commits_centre_major_minor(self):
        s = SketchDrawSession(tool=TOOL_ELLIPSE)
        assert s.press((0.0, 0.0), (10.0, 10.0)) is None
        draft = s.move((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert draft is not None and draft.kind == 'ellipse'
        assert s.release((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0)) is None
        assert s.pending is True
        s.press((0.0, 0.01), (10.0, 40.0))
        stroke = s.release((0.0, 0.01), (10.0, 40.0))
        assert isinstance(stroke, SketchStroke)
        assert stroke.kind == 'ellipse'
        assert stroke.start == (0.0, 0.0)
        assert stroke.end == (0.02, 0.0)
        assert math.isclose(stroke.radius, 0.02)
        assert math.isclose(stroke.semi_minor, 0.01)
        assert math.isclose(stroke.start_angle, 0.0)
        assert s.pending is False

    def test_three_clicks_also_commit(self):
        s = SketchDrawSession(tool=TOOL_ELLIPSE)
        assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
        assert _click(s, (0.0, 0.02), (0.0, 20.0)) is None
        stroke = _click(s, (0.01, 0.0), (20.0, 0.0))
        assert stroke.kind == 'ellipse'
        assert math.isclose(stroke.radius, 0.02)
        assert math.isclose(stroke.semi_minor, 0.01)
        assert math.isclose(stroke.start_angle, math.pi / 2, rel_tol=1e-9)

    def test_a_zero_minor_click_stays_pending(self):
        s = SketchDrawSession(tool=TOOL_ELLIPSE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.02, 0.0), (20.0, 0.0))
        s.release((0.02, 0.0), (20.0, 0.0))
        s.press((0.02, 0.0), (20.0, 0.0))
        assert s.release((0.02, 0.0), (20.0, 0.0)) is None
        assert s.pending is True

    def test_a_zero_length_major_writes_nothing(self):
        s = SketchDrawSession(tool=TOOL_ELLIPSE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.0, 0.0), (CLICK_PX + 1, 0.0))
        assert s.release((0.0, 0.0), (CLICK_PX + 1, 0.0)) is None
        assert s.pending is False

    def test_esc_drops_an_in_progress_ellipse(self):
        s = SketchDrawSession(tool=TOOL_ELLIPSE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        s.release((0.04, 0.0), (20.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False
        assert s.release((0.0, 0.02), (0.0, 20.0)) is None

    def test_switching_tool_drops_the_draft(self):
        s = SketchDrawSession(tool=TOOL_ELLIPSE)
        s.press((0.0, 0.0), (0.0, 0.0))
        s.move((0.04, 0.0), (20.0, 0.0))
        assert s.pending is True
        s.set_tool(TOOL_RECTANGLE)
        assert s.pending is False
        assert s.tool == TOOL_RECTANGLE

    def test_auto_is_still_the_default(self):
        s = SketchDrawSession()
        assert s.tool == 'auto'
        s.press((0.0, 0.0), (10.0, 10.0))
        s.move((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        stroke = s.release((0.02, 0.0), (10.0 + CLICK_PX + 1, 10.0))
        assert stroke.kind == 'line'

    def test_axes_are_the_cad_half_width(self):
        major, minor, angle = ellipse_axes(
            (0.0, 0.0), (0.04, 0.0), (0.01, 0.015))
        assert math.isclose(major, 0.04)
        assert math.isclose(minor, 0.015)
        assert math.isclose(angle, 0.0)
        assert ellipse_is_writable(major, minor) is True
        assert ellipse_is_writable(0.02, 0.0) is False

    def test_polyline_closes_and_rotates(self):
        samples = ellipse_polyline((0.0, 0.0), 0.02, 0.01, 0.0, n=8)
        assert len(samples) == 9
        assert math.isclose(samples[0][0], samples[-1][0], abs_tol=1e-15)
        assert math.isclose(samples[0][1], samples[-1][1], abs_tol=1e-15)
        assert ellipse_polyline((0.0, 0.0), 0.0, 0.01, 0.0) == []


# ── Regular polygon and centre-point slot ─────────────────────────────────────

class TestARegularPolygon:

    def test_centre_then_vertex_commits_six_sides(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        assert s.n_sides == 6
        assert s.inscribed is True
        assert _click(s, (0.0, 0.0), (10.0, 10.0)) is None
        draft = s.move((0.02, 0.0), (40.0, 10.0))
        assert draft is not None and draft.kind == 'regular_polygon'
        assert len(draft.points) == 6
        stroke = _click(s, (0.02, 0.0), (40.0, 10.0))
        assert stroke.kind == 'regular_polygon'
        assert stroke.inscribed is True
        assert stroke.n_sides == 6
        assert len(stroke.points) == 6
        assert math.isclose(stroke.points[0][0], 0.02)
        assert s.pending is False

    def test_typed_count_and_tab_change_the_preview(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        s.move((0.02, 0.0), (20.0, 0.0))
        s.type_digit(8)
        assert s.n_sides == 8
        assert s.draft is not None and len(s.draft.points) == 8
        s.toggle_inscribed()
        assert s.inscribed is False
        verts = regular_polygon_vertices((0.0, 0.0), (0.02, 0.0), 8, False)
        assert len(verts) == 8
        assert polygon_is_writable(verts) is True

    def test_hexagon_vertices_sit_on_the_circle(self):
        centre = (0.0, 0.0)
        pointer = (0.02, 0.0)
        pts = regular_polygon_vertices(centre, pointer, 6, True)
        assert len(pts) == 6
        radii = [math.hypot(p[0] - centre[0], p[1] - centre[1]) for p in pts]
        assert all(math.isclose(r, 0.02, rel_tol=1e-9) for r in radii)
        sides = [
            math.hypot(pts[i][0] - pts[(i + 1) % 6][0],
                       pts[i][1] - pts[(i + 1) % 6][1])
            for i in range(6)]
        assert all(math.isclose(s, sides[0], rel_tol=1e-9) for s in sides)

    def test_pentagon_side_midpoints_sit_on_the_inradius(self):
        centre = (0.0, 0.0)
        pointer = (0.02, 0.0)
        n = 5
        pts = regular_polygon_vertices(centre, pointer, n, False)
        assert len(pts) == 5
        r_vertex = 0.02 / math.cos(math.pi / n)
        for p in pts:
            assert math.isclose(
                math.hypot(p[0] - centre[0], p[1] - centre[1]),
                r_vertex, rel_tol=1e-9)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            mid = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
            assert math.isclose(
                math.hypot(mid[0] - centre[0], mid[1] - centre[1]),
                0.02, rel_tol=1e-9)

    def test_retyping_a_single_digit_replaces_the_count(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        s.type_digit(5)
        s.type_digit(8)
        assert s.n_sides == 8

    def test_a_second_digit_replaces_unless_the_buffer_is_1_to_3(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        s.type_digit(5)
        s.type_digit(7)
        assert s.n_sides == 7
        s.type_digit(1)
        assert s.n_sides == 7
        s.type_digit(2)
        assert s.n_sides == 12
        s.type_digit(3)
        s.type_digit(4)
        assert s.n_sides == 4

    def test_one_and_two_leave_n_until_a_valid_count(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        assert s.n_sides == 6
        s.type_digit(1)
        assert s.n_sides == 6
        s.type_digit(2)
        assert s.n_sides == 12
        s.set_sides(2)
        assert s.n_sides == 3
        s.set_sides(99)
        assert s.n_sides == 32

    def test_n_and_inscribed_survive_cancel_and_a_tool_switch(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        s.type_digit(8)
        s.toggle_inscribed()
        _click(s, (0.0, 0.0), (0.0, 0.0))
        assert s.cancel() is True
        assert s.n_sides == 8
        assert s.inscribed is False
        s.set_tool(TOOL_SLOT)
        s.set_tool(TOOL_REGULAR_POLYGON)
        assert s.n_sides == 8
        assert s.inscribed is False

    def test_typed_radius_commits(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        s.move((0.01, 0.0), (10.0, 0.0))
        assert s.length_stage is True
        stroke = s.apply_number(0.03)
        assert stroke.kind == 'regular_polygon'
        assert math.isclose(stroke.radius, 0.03)

    def test_apply_number_refuses_a_tiny_or_non_finite_length(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        assert s.apply_number(MIN_LENGTH_M / 10) is None
        assert s.apply_number(float('nan')) is None
        assert s.apply_number(float('inf')) is None
        assert regular_polygon_vertices((0.0, 0.0), (0.0, 0.0), 6) == ()

    def test_esc_drops_an_in_progress_regular_polygon(self):
        s = SketchDrawSession(tool=TOOL_REGULAR_POLYGON)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False


class TestACentrePointSlot:

    def test_centre_then_end_then_width(self):
        s = SketchDrawSession(tool=TOOL_CENTER_SLOT)
        assert _click(s, (0.02, 0.0), (10.0, 10.0)) is None
        assert s.pending is True
        assert _click(s, (0.04, 0.0), (40.0, 10.0)) is None
        draft = s.move((0.02, 0.01), (10.0, 40.0))
        assert draft is not None and draft.kind == 'slot'
        stroke = _click(s, (0.02, 0.01), (10.0, 40.0))
        assert stroke.kind == 'slot'
        c1, c2 = center_slot_centres((0.02, 0.0), (0.04, 0.0))
        assert stroke.start == c1
        assert stroke.end == c2
        assert math.isclose(stroke.radius, 0.01)
        assert s.pending is False

    def test_typed_half_width_commits(self):
        s = SketchDrawSession(tool=TOOL_CENTER_SLOT)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        _click(s, (0.03, 0.0), (20.0, 0.0))
        assert s.length_stage is True
        stroke = s.apply_number(0.008)
        assert stroke.kind == 'slot'
        assert math.isclose(stroke.radius, 0.008)

    def test_zero_length_or_width_does_not_commit(self):
        s = SketchDrawSession(tool=TOOL_CENTER_SLOT)
        assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
        assert _click(s, (0.0, 0.0), (0.0, 0.0)) is None
        assert s.pending is True
        assert s.apply_number(0.0) is None
        s2 = SketchDrawSession(tool=TOOL_SLOT)
        s2.press((0.0, 0.0), (0.0, 0.0))
        assert s2.release((0.0, 0.0), (80.0, 0.0)) is None
        assert s2.length_stage is False

    def test_esc_drops_an_in_progress_centre_slot(self):
        s = SketchDrawSession(tool=TOOL_CENTER_SLOT)
        _click(s, (0.0, 0.0), (0.0, 0.0))
        assert s.cancel() is True
        assert s.pending is False
