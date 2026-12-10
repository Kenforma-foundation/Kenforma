"""
tests/test_gl_camera.py
=======================
Tests for kenforma/ui/gl/camera.py — the orbit camera the GL viewport
drives, and which every mouse gesture in the 3D view goes through.

Listed in docs/coverage-2026-09-06.md §4 item 1 as one of the two cheapest
real coverage gaps in the repo: 31 statements, 32.3% covered, and
`OrbitCamera` imports `math` and `numpy` only — no Qt, no GL, no display.
So none of this is marked, and it runs on the cloud tier.

What is worth pinning here is the *convention*, not the arithmetic. The
camera's output is one 3-vector that goes straight into the ray-marching
shader as the eye position, so a sign error in the spherical formula or a
swapped basis vector in pan() does not raise — it renders a picture that is
subtly wrong from one direction and fine from another. These tests state
the convention (Z-up, azimuth measured from −Y toward −X) in a form that
fails if anyone changes it by accident.

Run with:
    pytest tests/test_gl_camera.py -v
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from kenforma.ui.box_select import project_aabb
from kenforma.ui.gl.camera import (
    DISTANCE_MAX_M,
    FIT_DISTANCE_MIN_M,
    ZOOM_DISTANCE_MIN_M,
    OrbitCamera,
    fit_distance_for_viewport,
    frame_in_viewport,
)
from kenforma.ui.viewcube import home_angles


@pytest.fixture
def cam():
    """Azimuth 0, elevation 0: the eye on −Y, looking at the origin."""
    c = OrbitCamera()
    c.target = np.array([0.0, 0.0, 0.0])
    c.azimuth = 0.0
    c.elevation = 0.0
    c.distance = 1.0
    return c


# ── Defaults ──────────────────────────────────────────────────────────────────

class TestDefaults:

    def test_defaults_are_a_usable_pose(self):
        c = OrbitCamera()
        assert 0.0 < c.distance < 20.0
        assert -89.0 <= c.elevation <= 89.0
        assert 0.0 < c.fov < 180.0
        assert c.target.shape == (3,)

    def test_default_position_is_finite_and_off_target(self):
        c = OrbitCamera()
        p = c.position()
        assert np.all(np.isfinite(p))
        assert np.linalg.norm(p - c.target) > 0.0

    def test_position_is_float32_for_the_shader(self):
        """The viewport hands this straight to a GL uniform; float64 would
        either fail the upload or silently narrow."""
        assert OrbitCamera().position().dtype == np.float32


# ── position(): the spherical convention ─────────────────────────────────────

class TestPositionConvention:
    """Azimuth is measured from −Y toward −X, elevation from the XY plane
    toward +Z, and the camera sits `distance` from `target`. Each of these
    is one line in position(), and each has a sign that could flip."""

    def test_azimuth_zero_is_front_on_negative_y(self, cam):
        np.testing.assert_allclose(cam.position(), [0.0, -1.0, 0.0], atol=1e-6)

    def test_azimuth_90_is_left_on_negative_x(self, cam):
        cam.azimuth = 90.0
        np.testing.assert_allclose(cam.position(), [-1.0, 0.0, 0.0], atol=1e-6)

    def test_azimuth_180_is_back_on_positive_y(self, cam):
        cam.azimuth = 180.0
        np.testing.assert_allclose(cam.position(), [0.0, 1.0, 0.0], atol=1e-6)

    def test_azimuth_270_is_right_on_positive_x(self, cam):
        cam.azimuth = 270.0
        np.testing.assert_allclose(cam.position(), [1.0, 0.0, 0.0], atol=1e-6)

    def test_positive_elevation_is_up(self, cam):
        cam.elevation = 90.0
        np.testing.assert_allclose(cam.position(), [0.0, 0.0, 1.0], atol=1e-6)

    def test_negative_elevation_is_down(self, cam):
        cam.elevation = -90.0
        np.testing.assert_allclose(cam.position(), [0.0, 0.0, -1.0], atol=1e-6)

    def test_elevation_45(self, cam):
        """Front tilted up: the eye is in the −Y/+Z plane."""
        cam.elevation = 45.0
        s = math.sqrt(0.5)
        np.testing.assert_allclose(cam.position(), [0.0, -s, s], atol=1e-6)

    @pytest.mark.parametrize('az', [0.0, 37.0, 90.0, 173.0, 240.0, 359.0])
    @pytest.mark.parametrize('el', [-80.0, -30.0, 0.0, 25.0, 80.0])
    def test_distance_from_target_is_always_the_distance(self, cam, az, el):
        """The invariant that makes it an *orbit* camera: whatever the two
        angles, the eye is exactly `distance` from `target`."""
        cam.azimuth, cam.elevation = az, el
        cam.distance = 0.37
        assert abs(float(np.linalg.norm(cam.position() - cam.target))
                   - 0.37) < 1e-6

    def test_target_translates_the_whole_orbit(self, cam):
        before = cam.position()
        cam.target = cam.target + np.array([1.0, 2.0, 3.0])
        np.testing.assert_allclose(cam.position() - before,
                                   [1.0, 2.0, 3.0], atol=1e-6)

    def test_distance_scales_the_offset(self, cam):
        cam.azimuth, cam.elevation = 41.0, 17.0
        unit = cam.position() - cam.target
        cam.distance = 3.0
        np.testing.assert_allclose(cam.position() - cam.target,
                                   unit * 3.0, atol=1e-6)

    def test_position_does_not_mutate_the_camera(self, cam):
        before = (cam.azimuth, cam.elevation, cam.distance, cam.target.copy())
        cam.position()
        assert (cam.azimuth, cam.elevation, cam.distance) == before[:3]
        np.testing.assert_array_equal(cam.target, before[3])


# ── orbit() ───────────────────────────────────────────────────────────────────

class TestOrbit:

    def test_azimuth_accumulates(self, cam):
        cam.orbit(30.0, 0.0)
        assert cam.azimuth == pytest.approx(30.0)
        cam.orbit(15.0, 0.0)
        assert cam.azimuth == pytest.approx(45.0)

    def test_azimuth_wraps_at_360(self, cam):
        cam.azimuth = 350.0
        cam.orbit(20.0, 0.0)
        assert cam.azimuth == pytest.approx(10.0)

    def test_azimuth_wraps_below_zero(self, cam):
        """Python's % on a negative left operand returns a positive result,
        which is what keeps a leftward drag from producing -10°."""
        cam.azimuth = 5.0
        cam.orbit(-20.0, 0.0)
        assert cam.azimuth == pytest.approx(345.0)

    def test_elevation_clamps_at_the_top(self, cam):
        cam.orbit(0.0, 1000.0)
        assert cam.elevation == pytest.approx(89.0)

    def test_elevation_clamps_at_the_bottom(self, cam):
        cam.orbit(0.0, -1000.0)
        assert cam.elevation == pytest.approx(-89.0)

    def test_the_clamp_keeps_the_pole_out_of_reach(self, cam):
        """At exactly ±90° the azimuth stops meaning anything and the view
        up-vector degenerates. The ±89 clamp is what prevents it, so this
        checks the consequence rather than the constant."""
        cam.orbit(0.0, 1e6)
        p_a = cam.position()
        cam.azimuth = 90.0
        p_b = cam.position()
        assert float(np.linalg.norm(p_a - p_b)) > 1e-3

    def test_elevation_stays_float(self, cam):
        cam.orbit(0.0, 10.0)
        assert isinstance(cam.elevation, float)

    def test_zero_orbit_is_a_no_op(self, cam):
        before = cam.position()
        cam.orbit(0.0, 0.0)
        np.testing.assert_allclose(cam.position(), before, atol=1e-9)

    def test_a_full_turn_returns_to_the_start(self, cam):
        before = cam.position()
        for _ in range(36):
            cam.orbit(10.0, 0.0)
        np.testing.assert_allclose(cam.position(), before, atol=1e-6)


# ── pan() ─────────────────────────────────────────────────────────────────────

class TestPan:
    """pan() moves the target in the camera's screen plane.

    At elevation 0 the right vector comes from the azimuth and up is
    world +Z. At named Top, up is the rendered screen-up, so a
    vertical drag does not travel along the look.
    """

    def test_pan_moves_the_target_not_the_angles(self, cam):
        cam.pan(10.0, 10.0)
        assert cam.azimuth == 0.0
        assert cam.elevation == 0.0
        assert cam.distance == 1.0

    def test_right_is_plus_x_at_front(self, cam):
        """Azimuth 0 is named Front, so screen-right is +X."""
        cam.pan(1.0, 0.0)
        assert cam.target[0] > 0.0
        assert abs(cam.target[1]) < 1e-12
        assert abs(cam.target[2]) < 1e-12

    def test_right_rotates_with_the_azimuth(self, cam):
        """Azimuth 90 sits on −X (named Left), so screen-right is −Y."""
        cam.azimuth = 90.0
        cam.pan(1.0, 0.0)
        assert cam.target[1] < 0.0
        assert abs(cam.target[0]) < 1e-7
        assert abs(cam.target[2]) < 1e-7

    def test_dy_is_inverted_so_dragging_down_moves_the_model_down(self, cam):
        """Screen Y grows downward; the camera negates it, which is what
        makes a downward drag pull the model down, along −Z."""
        cam.pan(0.0, 1.0)
        assert cam.target[2] < 0.0
        assert abs(cam.target[0]) < 1e-12
        assert abs(cam.target[1]) < 1e-12

    def test_pan_scales_with_distance(self, cam):
        """Panning a zoomed-out view has to cover more world per pixel, or
        it feels stuck."""
        cam.distance = 1.0
        cam.pan(100.0, 0.0)
        near = float(cam.target[0])

        far = OrbitCamera()
        far.target = np.array([0.0, 0.0, 0.0])
        far.azimuth = 0.0
        far.distance = 10.0
        far.pan(100.0, 0.0)
        assert float(far.target[0]) == pytest.approx(near * 10.0, rel=1e-5)

    def test_pan_is_additive(self, cam):
        cam.pan(5.0, 0.0)
        once = cam.target.copy()
        cam.pan(5.0, 0.0)
        np.testing.assert_allclose(cam.target, once * 2.0, atol=1e-9)

    def test_zero_pan_is_a_no_op(self, cam):
        before = cam.target.copy()
        cam.pan(0.0, 0.0)
        np.testing.assert_allclose(cam.target, before, atol=1e-12)

    def test_target_keeps_float64(self, cam):
        """The right and up vectors are float32; the target must not be
        narrowed to match, or repeated panning accumulates visible error."""
        for _ in range(50):
            cam.pan(1.0, 1.0)
        assert cam.target.dtype == np.float64
        assert np.all(np.isfinite(cam.target))


# ── zoom() ────────────────────────────────────────────────────────────────────

class TestZoom:

    def test_positive_delta_moves_closer(self, cam):
        cam.zoom(1.0)
        assert cam.distance < 1.0

    def test_negative_delta_moves_away(self, cam):
        cam.zoom(-1.0)
        assert cam.distance > 1.0

    def test_zoom_is_multiplicative(self, cam):
        cam.zoom(1.0)
        once = cam.distance
        cam.zoom(1.0)
        assert cam.distance == pytest.approx(once * 0.9)

    def test_zoom_out_inverts_zoom_in(self, cam):
        cam.zoom(1.0)
        cam.zoom(-1.0)
        assert cam.distance == pytest.approx(1.0)
        cam.zoom(2.0)
        cam.zoom(-2.0)
        assert cam.distance == pytest.approx(1.0)

    def test_clamped_at_the_near_end(self, cam):
        """The zoom floor is 0.1 mm, not Fit's 10 mm, so a long zoom-in
        can reach sub-millimetre detail instead of stopping inside a part."""
        for _ in range(500):
            cam.zoom(1.0)
        assert cam.distance == pytest.approx(ZOOM_DISTANCE_MIN_M)

    def test_clamped_at_the_far_end(self, cam):
        for _ in range(500):
            cam.zoom(-1.0)
        assert cam.distance == pytest.approx(DISTANCE_MAX_M)

    def test_an_absurd_delta_cannot_invert_the_camera(self, cam):
        """One event is at most three notches. The old ``1 - 0.1*delta``
        went negative for delta > 10 and relied on the clip to keep the
        radius positive; the 50% gap cap was the previous bound."""
        before = cam.distance
        cam.zoom(1000.0)
        assert cam.distance > 0.0
        assert cam.distance == pytest.approx(
            before * (1.0 - 0.1) ** 3)

    def test_zoom_does_not_move_the_target(self, cam):
        before = cam.target.copy()
        cam.zoom(0.5)
        np.testing.assert_array_equal(cam.target, before)

    def test_distance_stays_float(self, cam):
        cam.zoom(0.3)
        assert isinstance(cam.distance, float)


# ── fit() ─────────────────────────────────────────────────────────────────────

class TestFit:
    """fit() frames a real bounding box: target at its centre, distance from
    its longest side.

    It used to take a single `bbox_size` float and put the target at
    `(size/2, size/4, size/4)`, which assumes the model occupies the positive
    octant with one corner on the origin. `bracket.kenforma` does; most parts
    do not. The two cases below — a part modelled about the origin, and one
    extruded downward from Z=0 — are the ones that framing produced a camera
    pointing at empty space beside the part."""

    def test_target_is_the_box_centre(self):
        c = OrbitCamera()
        c.fit((0.0, 0.0, 0.0), (0.2, 0.4, 0.6))
        np.testing.assert_allclose(c.target, [0.1, 0.2, 0.3], atol=1e-12)

    def test_a_part_modelled_about_the_origin_is_centred(self):
        """A part symmetric about the origin — a flange, a shaft, anything
        turned. The old fit put the target at a positive corner offset and
        looked past it."""
        c = OrbitCamera()
        c.fit((-0.05, -0.05, -0.01), (0.05, 0.05, 0.01))
        np.testing.assert_allclose(c.target, [0.0, 0.0, 0.0], atol=1e-12)

    def test_a_part_below_z_zero_is_centred(self):
        """Extruded downward from the sketch plane — negative Z throughout.
        The old fit could not express a negative target at all."""
        c = OrbitCamera()
        c.fit((0.0, 0.0, -0.30), (0.10, 0.10, 0.0))
        np.testing.assert_allclose(c.target, [0.05, 0.05, -0.15], atol=1e-12)
        assert c.target[2] < 0.0

    def test_a_box_far_from_the_origin_is_centred_on_itself(self):
        c = OrbitCamera()
        c.fit((10.0, -4.0, 2.0), (10.2, -3.8, 2.2))
        np.testing.assert_allclose(c.target, [10.1, -3.9, 2.1], atol=1e-12)

    def test_distance_scales_with_the_longest_side(self):
        c = OrbitCamera()
        c.fit((0.0, 0.0, 0.0), (0.2, 0.05, 0.05))
        assert c.distance == pytest.approx(0.2 * 2.2)

    def test_the_longest_side_wins_whichever_axis_it_is(self):
        for lo, hi in (((0, 0, 0), (0.3, 0.01, 0.01)),
                       ((0, 0, 0), (0.01, 0.3, 0.01)),
                       ((0, 0, 0), (0.01, 0.01, 0.3))):
            c = OrbitCamera()
            c.fit(lo, hi)
            assert c.distance == pytest.approx(0.3 * 2.2)

    def test_bigger_box_backs_further_off(self):
        a, b = OrbitCamera(), OrbitCamera()
        a.fit((0, 0, 0), (0.1, 0.1, 0.1))
        b.fit((0, 0, 0), (1.0, 1.0, 1.0))
        assert b.distance > a.distance

    def test_the_whole_box_is_inside_the_view_distance(self):
        """The property that makes it a fit at all: the camera is further
        from the centre than the box's own half-diagonal, so no corner is
        behind the eye."""
        for size in (0.005, 0.05, 0.5, 5.0):
            c = OrbitCamera()
            c.fit((0, 0, 0), (size, size, size))
            assert c.distance > size * math.sqrt(3) / 2

    def test_margin_is_honoured(self):
        c = OrbitCamera()
        c.fit((0, 0, 0), (0.5, 0.5, 0.5), margin=2.0)
        assert c.distance == pytest.approx(1.0)

    def test_min_span_floors_a_nearly_flat_part(self):
        """A sheet-metal blank is ~0 thick in one axis; without a floor on
        the span a plate 1 mm thick would be framed from 2 mm away."""
        c = OrbitCamera()
        c.fit((0, 0, 0), (0.0, 0.0, 0.0), min_span=0.005, margin=2.2)
        assert c.distance == pytest.approx(0.005 * 2.2)

    def test_min_distance_floors_the_result(self):
        c = OrbitCamera()
        c.fit((0, 0, 0), (0.001, 0.001, 0.001), margin=2.0, min_distance=0.05)
        assert c.distance == pytest.approx(0.05)

    def test_distance_is_clamped_to_the_zoom_range(self):
        """fit() writes distance directly. The far clip is the one zoom
        uses, so a large assembly cannot be framed somewhere the first
        scroll would snap it back from. The near clip stays Fit's 10 mm
        even though zoom itself may approach closer."""
        c = OrbitCamera()
        c.fit((0, 0, 0), (100.0, 100.0, 100.0))
        assert c.distance == pytest.approx(20.0)

        c2 = OrbitCamera()
        c2.fit((0, 0, 0), (0.0, 0.0, 0.0))
        assert c2.distance >= FIT_DISTANCE_MIN_M

    def test_a_degenerate_box_does_not_produce_a_nan(self):
        c = OrbitCamera()
        c.fit((0.02, 0.02, 0.02), (0.02, 0.02, 0.02))
        assert np.all(np.isfinite(c.position()))
        assert np.all(np.isfinite(c.target))

    def test_an_inverted_box_still_centres(self):
        """min and max passed the wrong way round: the centre is the same
        point, and the span comes out negative, so the floors are what keep
        the distance sane rather than an exception nobody catches."""
        c = OrbitCamera()
        c.fit((0.1, 0.1, 0.1), (0.0, 0.0, 0.0), min_distance=0.05)
        np.testing.assert_allclose(c.target, [0.05, 0.05, 0.05], atol=1e-12)
        assert c.distance >= FIT_DISTANCE_MIN_M
        assert np.all(np.isfinite(c.position()))

    def test_accepts_numpy_arrays_and_tuples_alike(self):
        a, b = OrbitCamera(), OrbitCamera()
        a.fit(np.array([0.0, 0.0, 0.0]), np.array([0.2, 0.2, 0.2]))
        b.fit((0.0, 0.0, 0.0), (0.2, 0.2, 0.2))
        np.testing.assert_allclose(a.target, b.target, atol=1e-12)
        assert a.distance == pytest.approx(b.distance)

    def test_fit_does_not_touch_the_orbit_angles(self):
        """Framing is where the camera looks from, not which way round it
        is. ``load_part`` sets the home iso, and fit() must not undo
        those angles."""
        c = OrbitCamera()
        c.orbit(41.0, 17.0)
        az, el = c.azimuth, c.elevation
        c.fit((0, 0, 0), (0.1, 0.1, 0.1))
        assert c.azimuth == pytest.approx(az)
        assert c.elevation == pytest.approx(el)

    def test_fit_returns_self_for_chaining(self):
        c = OrbitCamera()
        assert c.fit((0, 0, 0), (0.1, 0.1, 0.1)) is c

    def test_fit_then_orbit_stays_finite(self):
        c = OrbitCamera()
        c.fit((0, 0, 0), (2.0, 2.0, 2.0))
        c.orbit(45.0, 30.0)
        assert np.all(np.isfinite(c.position()))

    def test_the_part_stays_in_frame_from_every_orbit_angle(self):
        """The point of framing: wherever the user then orbits to, the box
        is still in front of the camera and within its distance."""
        lo, hi = np.array([-0.05, -0.05, -0.20]), np.array([0.05, 0.05, 0.0])
        c = OrbitCamera()
        c.fit(lo, hi)
        half_diagonal = float(np.linalg.norm(hi - lo)) / 2
        for az in range(0, 360, 30):
            for el in (-80.0, -25.0, 0.0, 25.0, 80.0):
                c.azimuth, c.elevation = float(az), el
                eye = c.position()
                assert float(np.linalg.norm(eye - c.target)) > half_diagonal


# ── #3284: fit must honour a narrow viewport aspect ──────────────────────────

#: QA1 laptop proof, editor open: viewport 692×818, offset 40 mm pad.
_QA1_VIEW_W = 692
_QA1_VIEW_H = 818
_OFFSET_PAD_LO = (0.40, 0.00, 0.00)
_OFFSET_PAD_HI = (0.44, 0.04, 0.008)


def _aabb_fully_framed(cam, lo, hi, width, height, *, slop=1.5) -> bool:
    """True when every AABB corner projects inside the widget.

    ``slop`` is one Qt pixel plus a hair: ``project_point`` flips Y
    with ``height - 1``. The #3284 spill is hundreds of pixels.
    """
    box = project_aabb(
        lo, hi, cam.position(), cam.target, float(cam.fov),
        float(width), float(height), up=cam.derived_up())
    if box is None:
        return False
    x0, y0, x1, y1 = box
    return (x0 >= -slop and x1 <= float(width) + slop
            and y0 >= -slop and y1 <= float(height) + slop)


def _qa1_iso_camera():
    cam = OrbitCamera()
    az, el = home_angles()
    cam.azimuth, cam.elevation = float(az), float(el)
    cam.view_up = None
    return cam


class TestFitViewportAspect:
    """#3284: span × margin centres the pad but a tall widget clips L/R."""

    def test_span_margin_fit_spills_on_the_qa1_viewport(self):
        """Fails the full-frame check on main ``65df6d99`` (0.088 m)."""
        cam = _qa1_iso_camera()
        cam.fit(_OFFSET_PAD_LO, _OFFSET_PAD_HI, margin=2.2, min_span=0.005)
        assert cam.distance == pytest.approx(0.04 * 2.2)
        assert _aabb_fully_framed(
            cam, _OFFSET_PAD_LO, _OFFSET_PAD_HI,
            _QA1_VIEW_W, _QA1_VIEW_H) is False

    def test_fit_with_widget_size_frames_the_qa1_viewport(self):
        cam = _qa1_iso_camera()
        cam.fit(
            _OFFSET_PAD_LO, _OFFSET_PAD_HI, margin=2.2, min_span=0.005,
            width=_QA1_VIEW_W, height=_QA1_VIEW_H)
        assert cam.distance > 0.04 * 2.2
        assert _aabb_fully_framed(
            cam, _OFFSET_PAD_LO, _OFFSET_PAD_HI,
            _QA1_VIEW_W, _QA1_VIEW_H) is True

    def test_frame_in_viewport_raises_a_span_margin_fit(self):
        cam = _qa1_iso_camera()
        cam.fit(_OFFSET_PAD_LO, _OFFSET_PAD_HI, margin=2.2, min_span=0.005)
        before = float(cam.distance)
        assert frame_in_viewport(
            cam, _OFFSET_PAD_LO, _OFFSET_PAD_HI,
            _QA1_VIEW_W, _QA1_VIEW_H) is True
        assert float(cam.distance) > before
        assert tuple(cam.target) == pytest.approx(
            (0.42, 0.02, 0.004), abs=1e-12)
        assert _aabb_fully_framed(
            cam, _OFFSET_PAD_LO, _OFFSET_PAD_HI,
            _QA1_VIEW_W, _QA1_VIEW_H) is True

    def test_fit_distance_for_viewport_is_larger_than_span_margin(self):
        cam = _qa1_iso_camera()
        cam.fit(_OFFSET_PAD_LO, _OFFSET_PAD_HI, margin=2.2)
        needed = fit_distance_for_viewport(
            cam, _OFFSET_PAD_LO, _OFFSET_PAD_HI,
            _QA1_VIEW_W, _QA1_VIEW_H)
        assert needed is not None
        assert needed > cam.distance

    def test_omitting_widget_size_keeps_the_historical_distance(self):
        cam = _qa1_iso_camera()
        cam.fit((0.0, 0.0, 0.0), (0.2, 0.05, 0.05))
        assert cam.distance == pytest.approx(0.2 * 2.2)


# ── Gestures composed, as the viewport composes them ─────────────────────────

class TestGestureSequences:

    def test_a_long_random_gesture_stream_stays_valid(self):
        """The viewport feeds these from mouse events in any order. Nothing
        in the sequence may produce a NaN, a negative distance, or an
        elevation past the clamp."""
        rng = np.random.default_rng(20260906)
        c = OrbitCamera()
        for _ in range(500):
            c.orbit(float(rng.uniform(-90, 90)), float(rng.uniform(-90, 90)))
            c.pan(float(rng.uniform(-50, 50)), float(rng.uniform(-50, 50)))
            c.zoom(float(rng.uniform(-2, 2)))
            assert ZOOM_DISTANCE_MIN_M <= c.distance <= DISTANCE_MAX_M
            assert -89.0 <= c.elevation <= 89.0
            assert 0.0 <= c.azimuth < 360.0
            assert np.all(np.isfinite(c.position()))

    def test_orbit_and_zoom_are_independent(self, cam):
        """Orbiting must not change the radius, and zooming must not change
        the direction — the two gestures are separable or the view drifts."""
        cam.azimuth, cam.elevation = 31.0, 12.0
        direction = (cam.position() - cam.target) / cam.distance
        cam.zoom(0.5)
        after = (cam.position() - cam.target) / cam.distance
        np.testing.assert_allclose(after, direction, atol=1e-6)

    def test_pan_does_not_change_the_view_direction(self, cam):
        cam.azimuth, cam.elevation = 31.0, 12.0
        before = (cam.position() - cam.target) / cam.distance
        cam.pan(20.0, -5.0)
        after = (cam.position() - cam.target) / cam.distance
        np.testing.assert_allclose(after, before, atol=1e-6)

    def test_two_cameras_do_not_share_state(self):
        """`target` is a numpy array built in __init__; if it were a class
        attribute or a shared default, panning one view would move the
        other."""
        a, b = OrbitCamera(), OrbitCamera()
        a.pan(100.0, 100.0)
        assert not np.allclose(a.target, b.target)


def _screen(cam):
    from kenforma.gpu.view_basis import pole_safe_basis

    forward, right, up = pole_safe_basis(
        cam.position(), cam.target, cam.derived_up())
    return forward, right, up


def _signed_roll(cam) -> float:
    """Signed degrees from the unrolled up to ``derived_up`` about the look."""
    from kenforma.ui.viewcube import up_vector

    look = np.asarray(cam.target, dtype=np.float64) - np.asarray(
        cam.position(), dtype=np.float64)
    look = look / np.linalg.norm(look)
    up = np.asarray(cam.derived_up(), dtype=np.float64)
    ref = np.asarray(up_vector(cam.azimuth, cam.elevation), dtype=np.float64)
    sine = float(np.dot(np.cross(ref, up), look))
    cosine = float(np.dot(ref, up))
    return math.degrees(math.atan2(sine, cosine))


class TestZUpTurntable:
    """Real poses. Azimuth spins about +Z. Elevation clamps and holds."""

    def _front(self):
        from kenforma.ui.viewcube import apply_named_view

        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.distance = 1.0
        assert apply_named_view(cam, 'front') is True
        return cam

    def test_launch_puts_plus_z_on_screen_up(self):
        cam = OrbitCamera()
        _forward, right, up = _screen(cam)
        assert abs(float(np.dot(right, (0.0, 0.0, 1.0)))) < 1e-6
        assert float(np.dot(up, (0.0, 0.0, 1.0))) > 0.5

    def test_a_horizontal_drag_spins_about_z_without_roll(self, cam):
        cam.azimuth = 20.0
        cam.elevation = 35.0
        z0 = float(cam.position()[2])
        _forward, right0, up0 = _screen(cam)
        cam.orbit(25.0, 0.0)
        assert float(cam.position()[2]) == pytest.approx(z0)
        _forward, right1, up1 = _screen(cam)
        assert abs(float(np.dot(right0, (0.0, 0.0, 1.0)))) < 1e-6
        assert abs(float(np.dot(right1, (0.0, 0.0, 1.0)))) < 1e-6
        assert float(np.dot(up0, (0.0, 0.0, 1.0))) > 0.5
        assert float(np.dot(up1, (0.0, 0.0, 1.0))) > 0.5

    def test_a_downward_drag_from_front_pitches_toward_screen_up(self):
        """Positive elevation moves the eye toward the current screen-up.

        At Front that direction is world +Z. The step stops at the
        ±89° pole instead of passing it.
        """
        cam = self._front()
        _forward, _right, up = _screen(cam)
        before = cam.position().copy()
        cam.orbit(0.0, 20.0)
        delta = np.asarray(cam.position()) - before
        assert float(np.dot(delta, up)) > 0.0
        assert cam.elevation == pytest.approx(20.0)
        cam.orbit(0.0, 80.0)
        assert cam.elevation == pytest.approx(89.0)

    def test_a_vertical_drag_reaches_the_clamp_and_holds(self, cam):
        previous = cam.elevation
        for _step in range(300):
            cam.orbit(0.0, 1.0)
            assert cam.elevation + 1e-9 >= previous
            previous = cam.elevation
        assert cam.elevation == pytest.approx(89.0)
        parked = cam.position().copy()
        cam.orbit(0.0, 1.0)
        assert cam.elevation == pytest.approx(89.0)
        np.testing.assert_allclose(cam.position(), parked, atol=1e-8)

    def test_a_drag_from_the_clamp_toward_the_equator_moves(self, cam):
        """A small step back from the clamp moves. So does one from just past it.

        The old bisection returned 0 for a start just past ±89° and a
        short drag toward the equator. Explicit elevation does not.
        """
        cam.elevation = 89.0
        before = cam.position().copy()
        cam.orbit(0.0, -0.4)
        assert cam.elevation == pytest.approx(88.6)
        assert float(np.linalg.norm(cam.position() - before)) > 1e-4
        for start, step, expect in (
                (89.2, -0.3, 88.9),
                (-89.2, 0.3, -88.9),
                (-89.0, 0.4, -88.6)):
            cam.elevation = start
            before = cam.position().copy()
            cam.orbit(0.0, step)
            assert cam.elevation == pytest.approx(expect)
            assert float(np.linalg.norm(cam.position() - before)) > 1e-5

    @pytest.mark.parametrize('step', [0.4, 0.8, -0.4, -0.8])
    def test_slow_drags_move_on_every_event(self, cam, step):
        moved = 0
        for _event in range(25):
            before = cam.position().copy()
            cam.orbit(step, 0.0)
            if float(np.linalg.norm(cam.position() - before)) > 1e-8:
                moved += 1
        assert moved == 25

    def test_pan_after_front_moves_up_and_down_without_dollying(self):
        cam = self._front()
        distance = cam.distance
        direction = cam.position() - cam.target
        cam.pan(0.0, -8.0)
        assert cam.target[2] > 0.0
        assert abs(float(cam.target[0])) < 1e-12
        assert abs(float(cam.target[1])) < 1e-12
        from kenforma.ui.viewcube import NAMED_VIEWS

        assert cam.distance == distance
        assert cam.azimuth == pytest.approx(NAMED_VIEWS['front'][0])
        assert cam.elevation == pytest.approx(0.0)
        np.testing.assert_allclose(
            cam.position() - cam.target, direction, atol=1e-6)
        cam.pan(0.0, 8.0)
        assert abs(float(cam.target[2])) < 1e-8

    def test_vertical_pan_in_named_top_moves_the_target_not_the_distance(self):
        """A downward drag in Top slides the target. It does not dolly.

        World +Z is the look, so the old unrolled pan moved the target
        along the view. The rendered screen-up is +Y.
        """
        cam = self._unrolled('top')
        distance = cam.distance
        look = np.asarray(cam.target, dtype=np.float64) - cam.position()
        look = look / np.linalg.norm(look)
        before = np.asarray(cam.target, dtype=np.float64).copy()
        cam.pan(0.0, -8.0)
        delta = np.asarray(cam.target, dtype=np.float64) - before
        assert float(np.linalg.norm(delta)) > 1e-6
        assert abs(float(np.dot(delta, look))) < 1e-4
        assert cam.distance == distance
        assert float(delta[1]) > 0.0
        assert abs(float(delta[2])) < 1e-4

    def test_an_old_rolled_pose_has_no_roll_after_orbit(self):
        from kenforma.ui.safe_camera import CameraPose, write_pose
        from kenforma.ui.viewcube import up_vector

        cam = self._front()
        pose = CameraPose(
            azimuth=40.0, elevation=20.0, distance=1.0,
            target=(0.0, 0.0, 0.0),
            up=(0.2, 0.3, 0.9),
        )
        assert write_pose(cam, pose) is True
        assert cam.view_up is None
        cam.orbit(12.0, 4.0)
        assert cam.view_up is None
        _forward, right, up = _screen(cam)
        expect = np.asarray(up_vector(cam.azimuth, cam.elevation))
        assert float(np.dot(up, expect)) > 0.99
        assert abs(float(np.dot(right, (0.0, 0.0, 1.0)))) < 1e-5

    def _unrolled(self, name: str) -> OrbitCamera:
        from kenforma.ui.viewcube import apply_named_view

        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.distance = 1.0
        if name == 'home':
            return cam
        assert apply_named_view(cam, name) is True
        return cam

    def test_horizontal_drag_from_front_right_top_and_home_spins_about_z(self):
        """Yaw keeps elevation, eye Z, and a level horizon.

        Front is the eye on −Y at elevation 0. Right is the eye on +X.
        Top is the +Z snap at 89.9°, already past the free-orbit clamp,
        so a horizontal drag must not pull it back to 89°.
        """
        from kenforma.ui.viewcube import _LABEL, facing_name

        for name in ('front', 'right', 'top', 'home'):
            cam = self._unrolled(name)
            face = facing_name(cam.azimuth, cam.elevation)
            if name == 'home':
                assert face == 'front_top_right'
            else:
                assert face == name
                assert _LABEL[face] == name[:1].upper() + name[1:]
            elevation = cam.elevation
            eye_z = float(cam.position()[2] - cam.target[2])
            before = cam.position().copy()
            cam.orbit(25.0, 0.0)
            assert cam.elevation == pytest.approx(elevation)
            assert float(cam.position()[2] - cam.target[2]) == pytest.approx(eye_z)
            assert float(np.linalg.norm(cam.position() - before)) > 1e-4
            _forward, right, up = _screen(cam)
            roll = math.degrees(math.asin(float(np.clip(
                np.dot(right, (0.0, 0.0, 1.0)), -1.0, 1.0))))
            assert abs(roll) < 0.05, (name, roll)
            assert float(np.dot(up, (0.0, 0.0, 1.0))) > 0.0, name

    def test_a_rolled_orbit_yaws_about_world_plus_z(self):
        """A horizontal drag at a rolled Top stays on +Z.

        Yaw about screen-up would tumble the eye onto the horizon and
        put +Z screen-right. Yaw about world +Z keeps the eye at the
        pole so orbit under the roll stays Z-up. The stored up yaws
        with the eye, or look and up go parallel at rolled Front.
        """
        from kenforma.ui.viewcube import up_vector

        top = self._unrolled('top')
        top.view_up = (1.0, 0.0, 0.0)
        eye0 = np.asarray(top.position(), dtype=np.float64).copy()
        assert eye0[2] > 0.9
        top.orbit(90.0, 0.0)
        eye1 = np.asarray(top.position(), dtype=np.float64)
        assert eye1[2] > 0.9
        assert abs(float(eye1[2] - eye0[2])) < 0.05
        assert abs(float(eye1[0])) < 0.2
        assert abs(float(eye1[1])) < 0.2
        look_top = np.asarray(top.target, dtype=np.float64) - np.asarray(
            top.position(), dtype=np.float64)
        look_top = look_top / np.linalg.norm(look_top)
        up_top = np.asarray(top.derived_up(), dtype=np.float64)
        assert abs(float(np.dot(look_top, up_top))) < 1e-9
        # (1, 0, 0) yawed −90° about +Z is (0, −1, 0): the picture spins.
        np.testing.assert_allclose(up_top, (0.0, -1.0, 0.0), atol=1e-6)

        front = self._front()
        front.view_up = (1.0, 0.0, 0.0)
        elevation = front.elevation
        eye_z = float(front.position()[2] - front.target[2])
        roll0 = _signed_roll(front)
        front.orbit(90.0, 0.0)
        assert front.elevation == pytest.approx(elevation)
        assert float(front.position()[2] - front.target[2]) == pytest.approx(
            eye_z)
        # Same turntable as the unrolled yaw: Front goes toward Left.
        assert float(front.position()[0] - front.target[0]) < -0.9
        look_front = np.asarray(front.target, dtype=np.float64) - np.asarray(
            front.position(), dtype=np.float64)
        look_front = look_front / np.linalg.norm(look_front)
        up_front = np.asarray(front.derived_up(), dtype=np.float64)
        assert abs(float(np.dot(look_front, up_front))) < 1e-9
        np.testing.assert_allclose(up_front, (0.0, -1.0, 0.0), atol=1e-6)
        assert _signed_roll(front) == pytest.approx(roll0, abs=1e-6)
        unrolled = np.asarray(
            up_vector(front.azimuth, front.elevation), dtype=np.float64)
        assert abs(float(np.dot(up_front, unrolled))) < 0.2

    def test_vertical_drag_holds_past_the_clamp_including_named_top(self):
        """Pushing past ±89° does not move. A step back from Top does."""
        for name in ('front', 'right', 'home'):
            cam = self._unrolled(name)
            previous = cam.elevation
            for _step in range(300):
                cam.orbit(0.0, 1.0)
                assert cam.elevation + 1e-9 >= previous
                previous = cam.elevation
            assert cam.elevation == pytest.approx(89.0)
            parked = cam.position().copy()
            cam.orbit(0.0, 1.0)
            np.testing.assert_allclose(cam.position(), parked, atol=1e-8)

        top = self._unrolled('top')
        assert top.elevation == pytest.approx(89.9)
        parked = top.position().copy()
        top.orbit(0.0, 1.0)
        assert top.elevation == pytest.approx(89.9)
        np.testing.assert_allclose(top.position(), parked, atol=1e-8)
        top.orbit(0.0, -0.4)
        assert top.elevation == pytest.approx(89.5)
        assert float(np.linalg.norm(top.position() - parked)) > 1e-4

    def test_overlay_look_at_stays_finite_when_up_is_plus_z(self):
        """A straight-down look does not divide by a zero cross.

        Named Top's screen-up is nearly world +Y, and an exact +Z
        look is parallel to the default up. The overlay matrix uses
        the same pole-safe basis as the shader.
        """
        from kenforma.ui.sketch_overlay import _build_projection

        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.distance = 1.0
        cam.azimuth = 0.0
        for elevation in (89.9, 90.0, -90.0):
            cam.elevation = elevation
            matrix = _build_projection(cam, 200, 200)
            assert np.all(np.isfinite(matrix)), elevation
