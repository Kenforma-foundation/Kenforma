"""
tests/test_gl_zoom_to_cursor.py
===============================
Wheel zoom moves toward the cursor and stops short of a surface.

No GPU. The scene is a CPU signed-distance field (a sphere, or a box
cut by a section plane). The hit under the cursor is a sphere-trace
of that field, the same number ``cursor_hit_point`` would hand to
``OrbitCamera.zoom`` from the pick pixel's depth.

The micro-turbojet file is not on this branch (it lives on
``examples/micro-turbojet``). Andrew's regression is the same pose
on a solid of that envelope: Fit, a section through the bbox centre,
twenty notches at the screen centre. That pixel is the centre of the
cut, because the plane passes through Fit's target.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.face_pick import camera_ray, encode_pick_pixel
from kenforma.gpu.sdf import sdf_box
from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.gl.camera import (
    DISTANCE_MAX_M,
    FIT_DISTANCE_MIN_M,
    ZOOM_DISTANCE_MIN_M,
    ZOOM_NOTCH_FRACTION,
    OrbitCamera,
)
from kenforma.ui.safe_camera import read_pose, write_pose


WIDTH = 201
HEIGHT = 201
#: Framebuffer centre, GL pixel centre. uv is zero, so the ray is the
#: view axis: the centre of a section cut through the orbit target.
CENTRE = (WIDTH * 0.5, HEIGHT * 0.5)


def _project(point, cam, width=WIDTH, height=HEIGHT):
    """Inverse of ``camera_ray``: framebuffer pixel of a world point."""
    eye = np.asarray(cam.position(), dtype=np.float64)
    fwd, right, up = pole_safe_basis(eye, cam.target)
    rel = np.asarray(point, dtype=np.float64) - eye
    depth = float(np.dot(rel, fwd))
    scale = math.tan(math.radians(float(cam.fov) * 0.5))
    uv_x = float(np.dot(rel, right)) / depth / scale
    uv_y = float(np.dot(rel, up)) / depth / scale
    return uv_x * height + width * 0.5, uv_y * height + height * 0.5


def _march(eye, direction, sdf, *, steps=80):
    """Sphere-trace. Returns the distance to the first surface, or None."""
    origin = np.asarray(eye, dtype=np.float64)
    rd = np.asarray(direction, dtype=np.float64)
    rd = rd / np.linalg.norm(rd)
    t = 0.0
    for _ in range(steps):
        dist = float(sdf(origin + rd * t))
        if dist < 1e-8:
            return t
        t += dist
        if t > 50.0:
            return None
    return None


def _cursor_ray(cam, px, py, width=WIDTH, height=HEIGHT):
    return camera_ray(px, py, width, height,
                      cam.position(), cam.target, cam.fov)


def _hit(cam, sdf, px, py):
    ro, rd = _cursor_ray(cam, px, py)
    t = _march(ro, rd, sdf)
    if t is None:
        return None
    return np.asarray(ro, dtype=np.float64) + np.asarray(rd, dtype=np.float64) * t


def _sphere(radius):
    def sdf(p):
        return float(np.linalg.norm(np.asarray(p, dtype=np.float64))) - radius
    return sdf


def _notch(cam, sdf, px, py, delta=1.0):
    anchor = _hit(cam, sdf, px, py) if delta > 0.0 else None
    cam.zoom(delta, anchor=anchor)


# ── empty space ───────────────────────────────────────────────────────────────

def _notch_factor(delta):
    """Remaining-gap scale for one zoom-in. One notch is 0.9."""
    return (1.0 - ZOOM_NOTCH_FRACTION) ** float(delta)


class TestEmptySpace:
    """No hit: the gap is the current target distance, and one notch is
    the historical 10 percent. A huge delta is three notches."""

    def test_one_notch_matches_today(self):
        cam = OrbitCamera()
        cam.distance = 1.25
        target = cam.target.copy()
        cam.zoom(1.0)
        assert cam.distance == pytest.approx(1.25 * (1.0 - ZOOM_NOTCH_FRACTION))
        np.testing.assert_allclose(cam.target, target)

    def test_fractional_notch_matches_today(self):
        cam = OrbitCamera()
        cam.distance = 2.0
        cam.zoom(0.25)
        assert cam.distance == pytest.approx(2.0 * _notch_factor(0.25))

    def test_a_large_delta_is_three_notches(self):
        cam = OrbitCamera()
        cam.distance = 2.0
        cam.zoom(8.0)
        assert cam.distance == pytest.approx(2.0 * _notch_factor(3.0))

    def test_a_centre_miss_stays_at_today(self):
        """Far empty space: the centre pick misses too, so the gap is
        the target distance and one notch is still exactly 0.9x."""
        cam = OrbitCamera()
        cam.distance = 1.25
        target = cam.target.copy()
        cam.zoom(1.0, surface_gap=None)
        assert cam.distance == pytest.approx(1.25 * (1.0 - ZOOM_NOTCH_FRACTION))
        assert cam.distance == 1.25 * (1.0 - ZOOM_NOTCH_FRACTION)
        np.testing.assert_allclose(cam.target, target)


def _box_sdf(lo, hi):
    lo = np.asarray(lo, dtype=np.float64)
    hi = np.asarray(hi, dtype=np.float64)
    centre = (lo + hi) * 0.5
    half = (hi - lo) * 0.5

    def sdf(p):
        p = np.asarray(p, dtype=np.float64)
        return float(sdf_box((p - centre).reshape(1, 3), half)[0])

    return sdf


class TestBackgroundCursor:
    """Cursor over empty space. The dolly still aims at the target,
    and the centre-pixel gap keeps the eye outside the front face."""

    # Narrow in x/y so a corner pixel misses, deep enough that the
    # old 0.9x dolly reaches the interior well inside fifty notches.
    LO = (-0.008, -0.008, -0.02)
    HI = (0.008, 0.008, 0.02)
    CURSOR = (1.5, 1.5)

    def _camera(self):
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.08
        return cam

    def _gap(self, cam, sdf):
        hit = _hit(cam, sdf, *CENTRE)
        if hit is None:
            return None
        return float(np.linalg.norm(hit - cam._eye_f64()))

    def test_fifty_notches_over_background_stay_outside(self):
        cam = self._camera()
        sdf = _box_sdf(self.LO, self.HI)
        assert sdf(cam.position()) > 0.0
        assert _hit(cam, sdf, *self.CURSOR) is None
        assert self._gap(cam, sdf) is not None

        historical = OrbitCamera()
        historical.target = cam.target.copy()
        historical.azimuth = cam.azimuth
        historical.elevation = cam.elevation
        historical.distance = cam.distance
        entered = False
        for _ in range(50):
            historical.zoom(1.0)
            if sdf(historical.position()) <= 0.0:
                entered = True
                break
        assert entered

        target = cam.target.copy()
        prev = cam.distance
        misses = 0
        for _ in range(50):
            assert sdf(cam.position()) > 0.0
            cursor = _hit(cam, sdf, *self.CURSOR)
            if cursor is None:
                misses += 1
                cam.zoom(1.0, surface_gap=self._gap(cam, sdf))
                np.testing.assert_allclose(cam.target, target)
            else:
                cam.zoom(1.0, anchor=cursor)
            assert sdf(cam.position()) > 0.0
            # The 0.1 mm floor is the only place a notch may stop.
            # Short of it, every notch still closes some distance.
            if cam.distance > ZOOM_DISTANCE_MIN_M:
                assert cam.distance < prev
            else:
                assert cam.distance <= prev
            prev = cam.distance
        assert misses >= 1
        assert sdf(cam.position()) > 0.0


class TestZoomOut:
    def test_one_notch_matches_today(self):
        cam = OrbitCamera()
        cam.distance = 1.25
        target = cam.target.copy()
        cam.zoom(-1.0)
        assert cam.distance == pytest.approx(
            1.25 / (1.0 - ZOOM_NOTCH_FRACTION))
        np.testing.assert_allclose(cam.target, target)

    def test_zoom_out_is_the_inverse_of_zoom_in(self):
        """In then out, and a fractional pair, return the distance."""
        cam = OrbitCamera()
        cam.distance = 1.0
        cam.zoom(1.0)
        cam.zoom(-1.0)
        assert cam.distance == pytest.approx(1.0)
        cam.zoom(0.5)
        cam.zoom(-0.5)
        assert cam.distance == pytest.approx(1.0)
        cam.zoom(2.0)
        cam.zoom(-2.0)
        assert cam.distance == pytest.approx(1.0)

    def test_a_close_surface_does_not_cap_zoom_out(self):
        """The gap cap is zoom-in only. A hit 1 mm in front must not
        shrink a zoom-out notch."""
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.05
        eye = cam._eye_f64()
        forward = cam.target - eye
        forward = forward / np.linalg.norm(forward)
        hit = eye + forward * 0.001
        cam.zoom(-1.0, anchor=hit)
        assert cam.distance == pytest.approx(
            0.05 / (1.0 - ZOOM_NOTCH_FRACTION))

    def test_zoom_out_still_stops_at_the_far_clip(self):
        cam = OrbitCamera()
        cam.distance = 19.0
        cam.zoom(-1.0)
        assert cam.distance == pytest.approx(DISTANCE_MAX_M)


# ── surface ───────────────────────────────────────────────────────────────────

class TestSurface:
    def test_one_notch_does_not_cross(self):
        """Andrew's mechanism: target inside, surface within 10% of the
        eye-target distance. The historical dolly steps inside; the
        capped step stays outside."""
        radius = 0.020
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.022
        sdf = _sphere(radius)
        assert sdf(cam.position()) > 0.0

        historical = 0.022 * (1.0 - ZOOM_NOTCH_FRACTION)
        assert historical - radius < 0.0

        _notch(cam, sdf, *CENTRE)
        assert sdf(cam.position()) > 0.0
        assert cam.distance < 0.022

    def test_fifty_notches_stay_outside_and_reach_sub_tenth_mm(self):
        """Eye outside a sphere, fifty wheel-in notches toward the
        surface. SDF stays positive, distance falls every step, and
        the eye passes the old 10 mm Fit floor without crossing —
        the historical 0.9×-of-distance dolly enters the body."""
        distance = 0.065
        radius = distance / 6.0
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = distance
        sdf = _sphere(radius)
        assert sdf(cam.position()) > 0.0

        historical = distance
        entered = False
        for _ in range(50):
            historical = min(max(historical * (1.0 - ZOOM_NOTCH_FRACTION),
                                 FIT_DISTANCE_MIN_M), DISTANCE_MAX_M)
            if historical - radius <= 0.0:
                entered = True
                break
        assert entered

        prev = cam.distance
        for _ in range(50):
            before = sdf(cam.position())
            assert before > 0.0
            _notch(cam, sdf, *CENTRE)
            assert sdf(cam.position()) > 0.0
            assert cam.distance < prev
            prev = cam.distance
        assert sdf(cam.position()) > 0.0
        assert cam.distance < FIT_DISTANCE_MIN_M
        assert cam.distance > ZOOM_DISTANCE_MIN_M

    def test_gap_steps_are_geometric_and_pass_the_old_wall(self):
        """Close to a surface each notch is 0.9 of the remaining gap,
        the eye gets well inside the old 10 mm clip without crossing
        or sticking there, and the pivot stays on the surface."""
        radius = 0.036
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.040
        sdf = _sphere(radius)
        gaps = []
        for _ in range(8):
            gaps.append(sdf(cam.position()))
            assert gaps[-1] > 0.0
            _notch(cam, sdf, *CENTRE)
        for earlier, later in zip(gaps, gaps[1:]):
            assert later < earlier
            assert later == pytest.approx(earlier * (1.0 - ZOOM_NOTCH_FRACTION),
                                          rel=0.05)
        assert cam.distance < FIT_DISTANCE_MIN_M
        for _ in range(40):
            assert sdf(cam.position()) > 0.0
            _notch(cam, sdf, *CENTRE)
        assert sdf(cam.position()) > 0.0
        assert sdf(cam.target) >= -1e-9
        assert cam.distance == pytest.approx(ZOOM_DISTANCE_MIN_M)

    def test_orbit_at_the_near_floor_stays_finite(self):
        cam = OrbitCamera()
        cam.distance = 0.002
        for _ in range(40):
            cam.zoom(1.0)
        assert cam.distance == pytest.approx(ZOOM_DISTANCE_MIN_M)
        cam.orbit(20.0, -10.0)
        eye = cam.position()
        assert np.all(np.isfinite(eye))
        # position() is float32 for the shader. At 0.1 mm that rounding
        # is a few nanometres, which is still the orbit radius.
        assert float(np.linalg.norm(np.asarray(eye, dtype=np.float64) - cam.target)) == pytest.approx(
            ZOOM_DISTANCE_MIN_M, abs=1e-8)


class TestZoomToCursor:
    def test_the_hit_stays_under_the_cursor(self):
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 15.0
        cam.elevation = 20.0
        cam.distance = 0.4
        px, py = 150.5, 70.5
        ro, rd = _cursor_ray(cam, px, py)
        hit = np.asarray(ro, dtype=np.float64) + np.asarray(rd) * 0.25
        before = _project(hit, cam)
        cam.zoom(1.0, anchor=hit)
        after = _project(hit, cam)
        assert abs(after[0] - before[0]) < 1.0
        assert abs(after[1] - before[1]) < 1.0
        assert abs(after[0] - px) < 1.0
        assert abs(after[1] - py) < 1.0

    def test_a_fractional_notch_keeps_the_hit(self):
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 10.0
        cam.distance = 0.5
        px, py = 40.5, 160.5
        ro, rd = _cursor_ray(cam, px, py)
        hit = np.asarray(ro, dtype=np.float64) + np.asarray(rd) * 0.3
        before = _project(hit, cam)
        cam.zoom(0.4, anchor=hit)
        after = _project(hit, cam)
        assert abs(after[0] - before[0]) < 1.0
        assert abs(after[1] - before[1]) < 1.0


class TestFitAndHome:
    def test_fit_is_unchanged(self):
        cam = OrbitCamera()
        cam.azimuth = 41.0
        cam.elevation = -7.0
        az, el = cam.azimuth, cam.elevation
        lo = (0.0, 0.0, -0.04)
        hi = (0.2, 0.1, 0.08)
        cam.fit(lo, hi)
        np.testing.assert_allclose(cam.target, [0.1, 0.05, 0.02])
        assert cam.distance == pytest.approx(0.2 * 2.2)
        assert cam.azimuth == az
        assert cam.elevation == el

        tiny = OrbitCamera()
        tiny.fit((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))
        assert tiny.distance == pytest.approx(FIT_DISTANCE_MIN_M)

    def test_home_restores_the_fit_pose(self):
        cam = OrbitCamera()
        cam.fit((0.0, 0.0, 0.0), (0.2, 0.1, 0.05))
        home = read_pose(cam)
        cam.zoom(1.0)
        cam.orbit(15.0, -10.0)
        assert write_pose(cam, home) is True
        restored = read_pose(cam)
        assert restored.azimuth == pytest.approx(home.azimuth)
        assert restored.elevation == pytest.approx(home.elevation)
        assert restored.distance == pytest.approx(home.distance)
        assert restored.target == pytest.approx(home.target)


def _section_sdf(lo, hi, normal, offset):
    """Box cut by ``dot(p, n) <= offset``. Both fields are true SDFs,
    and the max is the SDF of the kept solid."""
    lo = np.asarray(lo, dtype=np.float64)
    hi = np.asarray(hi, dtype=np.float64)
    centre = (lo + hi) * 0.5
    half = (hi - lo) * 0.5
    normal = np.asarray(normal, dtype=np.float64)
    normal = normal / np.linalg.norm(normal)

    def sdf(p):
        p = np.asarray(p, dtype=np.float64)
        box = float(sdf_box((p - centre).reshape(1, 3), half)[0])
        plane = float(np.dot(p, normal) - offset)
        return max(box, plane)

    return sdf


class TestMicroTurbojetSection:
    """Fit, section on, twenty notches at the centre of the cut.

    The envelope is the micro-turbojet's: 100 mm across the casing
    flange (``BCD_IF11``) and 120 mm along the shaft, from just ahead
    of the compressor to the turbine. The part file is not on this
    branch. The spot is the screen centre, which is the centre of the
    cut because the plane goes through the bbox centre Fit looks at.
    """

    LO = (-0.05, -0.05, -0.04)
    HI = (0.05, 0.05, 0.08)

    def _fitted(self):
        cam = OrbitCamera()
        cam.fit(self.LO, self.HI, margin=2.2, min_span=0.005)
        eye = cam._eye_f64()
        target = np.asarray(cam.target, dtype=np.float64)
        normal = eye - target
        normal = normal / np.linalg.norm(normal)
        offset = float(np.dot(target, normal))
        return cam, _section_sdf(self.LO, self.HI, normal, offset)

    def test_twenty_notches_at_the_cut_stay_outside(self):
        cam, sdf = self._fitted()
        assert sdf(cam.position()) > 0.0
        prev = cam.distance
        for _ in range(20):
            assert sdf(cam.position()) > 0.0
            _notch(cam, sdf, *CENTRE)
            assert cam.distance < prev
            prev = cam.distance
        assert sdf(cam.position()) > 0.0


# ── viewport wiring (no GL readback) ─────────────────────────────────────────

def _wheel(dy_angle=120, dy_pixel=None):
    class _Axis:
        def __init__(self, x, y):
            self._x, self._y = x, y

        def x(self):
            return self._x

        def y(self):
            return self._y

    class _Event:
        def angleDelta(self):
            if dy_pixel is None:
                return _Axis(0, dy_angle)
            return _Axis(0, 0)

        def pixelDelta(self):
            return _Axis(0, 0 if dy_pixel is None else dy_pixel)

        def modifiers(self):
            from kenforma.ui.gl import viewport as vp
            return vp.Qt.KeyboardModifier.NoModifier

        def position(self):
            return _Axis(40, 50)

    return _Event()


@pytest.fixture
def viewport():
    from kenforma.ui.gl import viewport as vp
    if not vp._GL_AVAILABLE or vp.Qt is None:
        pytest.skip('PyOpenGL / PyQt6 is not importable')
    return vp


class TestWheelWiring:
    def test_pixel_delta_is_a_fractional_notch(self, viewport):
        cam = OrbitCamera()
        cam.distance = 1.0

        class Host:
            _log_wheel_pose = viewport.KenformaGLViewport._log_wheel_pose

        host = Host()
        host._camera = cam
        host.framebuffer_size = lambda: (64, 64)
        host.update = lambda: None
        host._refresh_overlay = lambda: None
        viewport.KenformaGLViewport.wheelEvent(host, _wheel(dy_pixel=60))
        assert cam.distance == pytest.approx(1.0 * _notch_factor(0.5))

    def test_a_fractional_angle_delta_uses_the_same_scale(self, viewport):
        cam = OrbitCamera()
        cam.distance = 1.0

        class Host:
            _log_wheel_pose = viewport.KenformaGLViewport._log_wheel_pose

        host = Host()
        host._camera = cam
        host.framebuffer_size = lambda: (64, 64)
        host.update = lambda: None
        host._refresh_overlay = lambda: None
        viewport.KenformaGLViewport.wheelEvent(host, _wheel(dy_angle=30))
        assert cam.distance == pytest.approx(1.0 * _notch_factor(0.25))

    def test_zoom_in_passes_the_cursor_hit(self, viewport):
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 1.0
        ro, rd = _cursor_ray(cam, 140.5, 90.5)
        hit = np.asarray(ro, dtype=np.float64) + np.asarray(rd) * 0.4
        before = _project(hit, cam)

        class Host:
            _log_wheel_pose = viewport.KenformaGLViewport._log_wheel_pose

            def _wheel_cursor_anchor(self, event):
                return hit

        host = Host()
        host._camera = cam
        host.framebuffer_size = lambda: (WIDTH, HEIGHT)
        host.update = lambda: None
        host._refresh_overlay = lambda: None
        viewport.KenformaGLViewport.wheelEvent(host, _wheel())
        after = _project(hit, cam)
        assert abs(after[0] - before[0]) < 1.0
        assert abs(after[1] - before[1]) < 1.0

    def test_cursor_hit_point_uses_the_pick_depth(self, viewport):
        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.8
        distance = 0.35
        t_scale = 1.0
        pixel = encode_pick_pixel(0, distance, t_scale)

        class Host:
            _assembly_instances = [object()]

            def _read_pick_pixel(self, mx, my):
                return pixel

            def pick_depth_scale(self):
                return t_scale

            def devicePixelRatioF(self):
                return 1.0

            def framebuffer_size(self):
                return (WIDTH, HEIGHT)

            def height(self):
                return HEIGHT

        host = Host()
        host._camera = cam
        # Integer widget position: floor(mx)+0.5 is the pixel centre.
        mx, my = 40.0, 50.0
        point = viewport.KenformaGLViewport.cursor_hit_point(host, mx, my)
        px = math.floor(mx) + 0.5
        py = math.floor(HEIGHT - my - 1.0) + 0.5
        ro, rd = camera_ray(px, py, WIDTH, HEIGHT,
                            cam.position(), cam.target, cam.fov)
        from kenforma.gpu.face_pick import decode_pick_pixel
        _idx, decoded, _reason = decode_pick_pixel(pixel, t_scale)
        expected = np.asarray(ro) + np.asarray(rd) * decoded
        np.testing.assert_allclose(point, expected, atol=1e-9)

    def test_fractional_cursor_uses_the_picked_pixel(self, viewport):
        """``mx * dpr + 0.5`` is the next pixel over. The depth belongs
        to ``floor(mx * dpr)``, clamped, and the ray starts at its centre."""
        from kenforma.ui.gl.viewport import _pick_gl_pixel

        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.8
        distance = 0.35
        t_scale = 1.0
        pixel = encode_pick_pixel(0, distance, t_scale)
        dpr = 2.0
        mx, my = 40.8, 50.3

        class Host:
            _assembly_instances = [object()]

            def _read_pick_pixel(self, mx, my):
                return pixel

            def pick_depth_scale(self):
                return t_scale

            def devicePixelRatioF(self):
                return dpr

            def framebuffer_size(self):
                return (WIDTH, HEIGHT)

            def height(self):
                return HEIGHT

        host = Host()
        host._camera = cam
        gx, gy = _pick_gl_pixel(mx, my, dpr, HEIGHT, WIDTH, HEIGHT)
        assert (gx, gy) != (
            math.floor(mx * dpr + 0.5), math.floor((HEIGHT - my - 1.0) * dpr + 0.5))
        point = viewport.KenformaGLViewport.cursor_hit_point(host, mx, my)
        ro, rd = camera_ray(gx + 0.5, gy + 0.5, WIDTH, HEIGHT,
                            cam.position(), cam.target, cam.fov)
        from kenforma.gpu.face_pick import decode_pick_pixel
        _idx, decoded, _reason = decode_pick_pixel(pixel, t_scale)
        expected = np.asarray(ro) + np.asarray(rd) * decoded
        np.testing.assert_allclose(point, expected, atol=1e-9)
        other = camera_ray(mx * dpr + 0.5, (HEIGHT - my - 1.0) * dpr + 0.5,
                           WIDTH, HEIGHT, cam.position(), cam.target, cam.fov)
        drifted = np.asarray(other[0]) + np.asarray(other[1]) * decoded
        assert not np.allclose(point, drifted, atol=1e-6)

    def test_a_clamped_cursor_uses_the_edge_pixel(self, viewport):
        from kenforma.ui.gl.viewport import _pick_gl_pixel

        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.8
        t_scale = 1.0
        pixel = encode_pick_pixel(0, 0.2, t_scale)

        class Host:
            _assembly_instances = [object()]

            def _read_pick_pixel(self, mx, my):
                return pixel

            def pick_depth_scale(self):
                return t_scale

            def devicePixelRatioF(self):
                return 1.0

            def framebuffer_size(self):
                return (WIDTH, HEIGHT)

            def height(self):
                return HEIGHT

        host = Host()
        host._camera = cam
        mx, my = -30.0, HEIGHT + 40.0
        gx, gy = _pick_gl_pixel(mx, my, 1.0, HEIGHT, WIDTH, HEIGHT)
        assert (gx, gy) == (0, 0)
        point = viewport.KenformaGLViewport.cursor_hit_point(host, mx, my)
        ro, rd = camera_ray(0.5, 0.5, WIDTH, HEIGHT,
                            cam.position(), cam.target, cam.fov)
        from kenforma.gpu.face_pick import decode_pick_pixel
        _idx, decoded, _reason = decode_pick_pixel(pixel, t_scale)
        expected = np.asarray(ro) + np.asarray(rd) * decoded
        np.testing.assert_allclose(point, expected, atol=1e-9)

    def test_a_miss_is_empty_space(self, viewport):
        cam = OrbitCamera()

        class Host:
            _assembly_instances = [object()]

            def _read_pick_pixel(self, mx, my):
                return (255, 0, 0, 255)

            def pick_depth_scale(self):
                return 1.0

            def devicePixelRatioF(self):
                return 1.0

            def framebuffer_size(self):
                return (WIDTH, HEIGHT)

            def height(self):
                return HEIGHT

        host = Host()
        host._camera = cam
        assert viewport.KenformaGLViewport.cursor_hit_point(host, 10, 10) is None

    def test_a_background_cursor_picks_the_centre_once(self, viewport):
        """Cursor miss: one extra pick at the centre pixel, and the
        target dolly scales that remaining gap. A centre miss stays 0.9x."""
        from kenforma.ui.gl.viewport import _pick_gl_pixel

        cam = OrbitCamera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = 0.10
        eye = cam._eye_f64()
        forward = cam.target - eye
        forward = forward / np.linalg.norm(forward)
        centre_hit = eye + forward * 0.012
        calls = []

        class Host:
            _log_wheel_pose = viewport.KenformaGLViewport._log_wheel_pose
            _wheel_cursor_anchor = viewport.KenformaGLViewport._wheel_cursor_anchor
            _centre_surface_gap = viewport.KenformaGLViewport._centre_surface_gap

            def cursor_hit_point(self, mx, my):
                calls.append((mx, my))
                if abs(mx - 40.0) < 1.0 and abs(my - 50.0) < 1.0:
                    return None
                return centre_hit

            def width(self):
                return WIDTH

            def height(self):
                return HEIGHT

            def devicePixelRatioF(self):
                return 1.0

            def framebuffer_size(self):
                return (WIDTH, HEIGHT)

        host = Host()
        host._camera = cam
        host.update = lambda: None
        host._refresh_overlay = lambda: None
        viewport.KenformaGLViewport.wheelEvent(host, _wheel())
        assert len(calls) == 2
        gx, gy = _pick_gl_pixel(calls[1][0], calls[1][1], 1.0, HEIGHT, WIDTH, HEIGHT)
        assert (gx, gy) == (WIDTH // 2, HEIGHT // 2)
        assert cam.distance == pytest.approx(0.10 - 0.012 * ZOOM_NOTCH_FRACTION)
        np.testing.assert_allclose(cam.target, np.zeros(3))

        calls.clear()

        class MissHost(Host):
            def cursor_hit_point(self, mx, my):
                calls.append((mx, my))
                return None

        far = OrbitCamera()
        far.distance = 1.25
        target = far.target.copy()
        host = MissHost()
        host._camera = far
        host.update = lambda: None
        host._refresh_overlay = lambda: None
        viewport.KenformaGLViewport.wheelEvent(host, _wheel())
        assert len(calls) == 2
        assert far.distance == 1.25 * (1.0 - ZOOM_NOTCH_FRACTION)
        np.testing.assert_allclose(far.target, target)


# ── scale-invariant step, delta clamp, pivot stays outside ───────────────────

_BOX_LO = (-0.02, -0.02, -0.02)
_BOX_HI = (0.02, 0.02, 0.02)
_GAP_RATIOS = (0.05, 0.1, 0.2, 0.5, 1.0, 2.0, 3.0)
_ORBIT_STEP_DEG = 10.0
_ORBIT_HALF = 7


def _front_camera(distance=0.05):
    cam = OrbitCamera()
    cam.target = np.zeros(3)
    cam.azimuth = 0.0
    cam.elevation = 0.0
    cam.distance = float(distance)
    return cam


def _axis_hit(cam, gap):
    eye = cam._eye_f64()
    fwd = np.asarray(cam.target, dtype=np.float64) - eye
    fwd = fwd / float(np.linalg.norm(fwd))
    return eye + fwd * float(gap)


def _look_dir(cam):
    eye = cam._eye_f64()
    fwd = np.asarray(cam.target, dtype=np.float64) - eye
    return fwd / float(np.linalg.norm(fwd))


def _count_inside_orbit_poses(cam, sdf, step_deg=_ORBIT_STEP_DEG):
    """15×15 local azimuth/elevation grid about the current view.

    This is a pivot-park pin, not camera-collision: a rear orbit can
    still put the eye inside a solid once the pivot sits on a face.
    """
    n = 0
    az0 = cam.azimuth
    el0 = cam.elevation
    target0 = cam.target.copy()
    dist0 = cam.distance
    for i in range(-_ORBIT_HALF, _ORBIT_HALF + 1):
        for j in range(-_ORBIT_HALF, _ORBIT_HALF + 1):
            cam.azimuth = (az0 + i * step_deg) % 360.0
            cam.elevation = float(np.clip(el0 + j * step_deg, -89.0, 89.0))
            if sdf(cam.position()) <= 0.0:
                n += 1
    cam.azimuth = az0
    cam.elevation = el0
    cam.target = target0
    cam.distance = dist0
    return n


def _pin_one_notch_gap_ratio(Camera=OrbitCamera):
    """One notch leaves 0.9 of the gap at every gap/distance in 0.05..3."""
    distance = 1.0
    for ratio in _GAP_RATIOS:
        cam = Camera()
        cam.target = np.zeros(3)
        cam.azimuth = 0.0
        cam.elevation = 0.0
        cam.distance = distance
        gap = ratio * distance
        hit = _axis_hit(cam, gap)
        cam.zoom(1.0, anchor=hit)
        new_gap = float(np.linalg.norm(hit - cam._eye_f64()))
        assert new_gap / gap == pytest.approx(1.0 - ZOOM_NOTCH_FRACTION)


def _pin_delta_ten_equals_three(Camera=OrbitCamera):
    a = Camera()
    a.distance = 2.0
    b = Camera()
    b.distance = 2.0
    a.zoom(10.0)
    b.zoom(3.0)
    assert a.distance == pytest.approx(b.distance)
    assert a.distance == pytest.approx(2.0 * _notch_factor(3.0))


def _pin_pivot_outside_box(Camera=OrbitCamera, n=50):
    sdf = _box_sdf(_BOX_LO, _BOX_HI)
    cam = _front_camera(0.05)
    # Rebind onto a Camera() of the (possibly mutant) class.
    live = Camera()
    live.target = cam.target.copy()
    live.azimuth = cam.azimuth
    live.elevation = cam.elevation
    live.distance = cam.distance
    hit = _hit(live, sdf, *CENTRE)
    assert hit is not None
    for _ in range(n):
        live.zoom(1.0, anchor=hit)
        assert sdf(live.target) >= -1e-9
        assert sdf(live.position()) > 0.0
    return live


def _pin_orbit_inside_after_30(Camera=OrbitCamera, limit=10):
    """Parked-pivot local grid. Rear orbits that enter a solid are
    camera-collision and are not claimed here."""
    sdf = _box_sdf(_BOX_LO, _BOX_HI)
    cam = Camera()
    cam.target = np.zeros(3)
    cam.azimuth = 0.0
    cam.elevation = 0.0
    cam.distance = 0.05
    hit = _hit(cam, sdf, *CENTRE)
    assert hit is not None
    for _ in range(30):
        cam.zoom(1.0, anchor=hit)
    inside = _count_inside_orbit_poses(cam, sdf)
    assert inside <= limit, f'{inside} of 225 orbit poses have the eye inside'
    return inside


def _pin_zoom_out_restores_pre_park(Camera=OrbitCamera):
    sdf = _box_sdf(_BOX_LO, _BOX_HI)
    cam = Camera()
    cam.target = np.zeros(3)
    cam.azimuth = 0.0
    cam.elevation = 0.0
    cam.distance = 0.05
    t0 = cam.target.copy()
    d0 = cam.distance
    hit = _hit(cam, sdf, *CENTRE)
    assert hit is not None
    look0 = _look_dir(cam)
    for _ in range(20):
        cam.zoom(1.0, anchor=hit)
    assert sdf(cam.target) >= -1e-9
    assert float(np.linalg.norm(cam.target - t0)) > 1e-6
    for _ in range(80):
        if cam.distance >= d0:
            break
        cam.zoom(-1.0)
        np.testing.assert_allclose(_look_dir(cam), look0, atol=1e-9)
    else:
        raise AssertionError('zoom-out never passed the pre-park distance')
    np.testing.assert_allclose(cam.target, t0, atol=1e-8)
    cam.orbit(90.0, 0.0)
    np.testing.assert_allclose(cam.target, t0, atol=1e-8)
    offset = cam._eye_f64() - t0
    # 90° from Front about the pre-park pivot: the eye sits on −X.
    assert offset[0] < -0.01
    assert abs(float(np.linalg.norm(offset)) - cam.distance) < 1e-9


def _drive_wheel(viewport, cam, event, hit=None, surface_gap=None):
    class Host:
        _log_wheel_pose = viewport.KenformaGLViewport._log_wheel_pose

        def _wheel_cursor_anchor(self, event):
            return hit, surface_gap

    host = Host()
    host._camera = cam
    host.framebuffer_size = lambda: (WIDTH, HEIGHT)
    host.update = lambda: None
    host._refresh_overlay = lambda: None
    viewport.KenformaGLViewport.wheelEvent(host, event)


class TestScaleInvariantNotch:
    @pytest.mark.parametrize('ratio', _GAP_RATIOS)
    def test_one_notch_gap_ratio_is_nine_tenths(self, ratio):
        cam = _front_camera(1.0)
        gap = ratio * cam.distance
        hit = _axis_hit(cam, gap)
        cam.zoom(1.0, anchor=hit)
        new_gap = float(np.linalg.norm(hit - cam._eye_f64()))
        assert new_gap / gap == pytest.approx(1.0 - ZOOM_NOTCH_FRACTION)

    @pytest.mark.parametrize('n, want', ((1, 0.9), (2, 0.81), (3, 0.729)))
    def test_one_two_three_notches_are_cad_steps(self, n, want):
        """1/2/3 notches give 1.11×/1.23×/1.37× (remaining gap 0.9/0.81/0.729)."""
        cam = _front_camera(1.0)
        gap = 0.2
        hit = _axis_hit(cam, gap)
        for _ in range(n):
            cam.zoom(1.0, anchor=hit)
        new_gap = float(np.linalg.norm(hit - cam._eye_f64()))
        assert new_gap / gap == pytest.approx(want)
        assert (gap / new_gap) == pytest.approx(1.0 / want)

    def test_one_notch_gap_ratio_through_the_wheel(self, viewport):
        cam = _front_camera(1.0)
        gap = 0.2
        hit = _axis_hit(cam, gap)
        _drive_wheel(viewport, cam, _wheel(), hit=hit)
        new_gap = float(np.linalg.norm(hit - cam._eye_f64()))
        assert new_gap / gap == pytest.approx(1.0 - ZOOM_NOTCH_FRACTION)


class TestFractionalAndClampedDelta:
    def test_eight_eighth_notches_equal_one_full_notch(self, viewport):
        """pixelDelta 15 is 1/8 of a notch; eight of them match angleDelta 120."""
        full = _front_camera(1.0)
        parts = _front_camera(1.0)
        _drive_wheel(viewport, full, _wheel(dy_angle=120))
        for _ in range(8):
            _drive_wheel(viewport, parts, _wheel(dy_pixel=15))
        assert parts.distance == pytest.approx(full.distance)
        assert full.distance == pytest.approx(_notch_factor(1.0))

    def test_eight_eighth_notches_equal_one_full_notch_on_a_hit(self, viewport):
        full = _front_camera(1.0)
        gap = 0.15
        hit_full = _axis_hit(full, gap)
        parts = _front_camera(1.0)
        hit_parts = _axis_hit(parts, gap)
        _drive_wheel(viewport, full, _wheel(dy_angle=120), hit=hit_full)
        for _ in range(8):
            _drive_wheel(viewport, parts, _wheel(dy_pixel=15), hit=hit_parts)
        assert parts.distance == pytest.approx(full.distance)
        new_gap = float(np.linalg.norm(hit_full - full._eye_f64()))
        assert new_gap / gap == pytest.approx(1.0 - ZOOM_NOTCH_FRACTION)

    def test_delta_ten_matches_delta_three(self):
        _pin_delta_ten_equals_three()

    def test_delta_ten_matches_delta_three_through_the_wheel(self, viewport):
        three = _front_camera(2.0)
        ten = _front_camera(2.0)
        _drive_wheel(viewport, three, _wheel(dy_angle=360))
        _drive_wheel(viewport, ten, _wheel(dy_angle=1200))
        assert ten.distance == pytest.approx(three.distance)
        assert three.distance == pytest.approx(2.0 * _notch_factor(3.0))


class TestPivotStaysOutside:
    def test_first_zoom_parks_the_pivot_at_the_hit_depth(self):
        sdf = _box_sdf(_BOX_LO, _BOX_HI)
        cam = _front_camera(0.05)
        assert sdf(cam.target) < 0.0
        hit = _hit(cam, sdf, *CENTRE)
        assert hit is not None
        before = _look_dir(cam)
        az, el = cam.azimuth, cam.elevation
        cam.zoom(1.0, anchor=hit)
        assert sdf(cam.target) >= -1e-9
        after = _look_dir(cam)
        np.testing.assert_allclose(after, before, atol=1e-9)
        assert cam.azimuth == az
        assert cam.elevation == el

    def test_pivot_stays_outside_for_fifty_notches_toward_a_face(self):
        _pin_pivot_outside_box()

    def test_after_thirty_notches_local_orbit_stays_outside(self):
        inside = _pin_orbit_inside_after_30(limit=10)
        assert inside <= 7

    def test_zoom_out_past_park_restores_pre_park_pivot(self):
        _pin_zoom_out_restores_pre_park()


class TestZoomMutants:
    """Each listed revert must fail at least one of the new pins."""

    _MUTANTS = (
        (
            '0.1*dist step',
            '        gap = float(np.linalg.norm(point - eye))\n'
            '        if gap <= 0.0 or not math.isfinite(gap):\n'
            '            return\n'
            '        factor = (1.0 - ZOOM_NOTCH_FRACTION) ** delta\n',
            '        gap = float(np.linalg.norm(point - eye))\n'
            '        if gap <= 0.0 or not math.isfinite(gap):\n'
            '            return\n'
            '        step = min(ZOOM_NOTCH_FRACTION * distance * delta,'
            ' ZOOM_GAP_FRACTION * gap)\n'
            '        factor = 1.0 - step / gap\n',
        ),
        (
            'drop delta clamp',
            '        if delta > _ZOOM_DELTA_CLAMP:\n'
            '            delta = _ZOOM_DELTA_CLAMP\n'
            '        elif delta < -_ZOOM_DELTA_CLAMP:\n'
            '            delta = -_ZOOM_DELTA_CLAMP\n',
            '',
        ),
        (
            'drop pivot clamp',
            '        self._dolly_about(point, factor)\n'
            '        if self._keep_pivot_in_front_of_hit(point):\n'
            '            self._store_pre_park(saved_target, saved_distance)\n',
            '        self._dolly_about(point, factor)\n',
        ),
        (
            'drop pre-park restore',
            '            if self.distance > DISTANCE_MAX_M:\n'
            '                self.distance = float(DISTANCE_MAX_M)\n'
            '            self._restore_pre_park_pivot()\n'
            '            return\n',
            '            if self.distance > DISTANCE_MAX_M:\n'
            '                self.distance = float(DISTANCE_MAX_M)\n'
            '            return\n',
        ),
    )

    def _load(self, old, new, label):
        import kenforma.ui.gl.camera as cam_mod

        text = Path(cam_mod.__file__).read_text(encoding='utf-8')
        assert old in text, f'mutant anchor gone ({label}):\n{old!r}'
        mutated = text.replace(old, new, 1)
        assert mutated != text, f'mutant {label} made no change'
        name = f'camera_zoom_mutant_{label.replace(" ", "_")}'
        spec = importlib.util.spec_from_loader(name, loader=None)
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        exec(compile(mutated, name, 'exec'), module.__dict__)  # noqa: S102
        return module.OrbitCamera

    def test_each_mutant_fails_a_pin(self):
        pins = (
            ('gap ratio', _pin_one_notch_gap_ratio),
            ('delta clamp', _pin_delta_ten_equals_three),
            ('pivot outside', _pin_pivot_outside_box),
            ('orbit inside', _pin_orbit_inside_after_30),
            ('pre-park restore', _pin_zoom_out_restores_pre_park),
        )
        survivors = []
        killed = []
        for label, old, new in self._MUTANTS:
            Camera = self._load(old, new, label)
            failed = []
            for pin_name, pin in pins:
                try:
                    pin(Camera)
                except AssertionError:
                    failed.append(pin_name)
            if not failed:
                survivors.append(label)
            else:
                killed.append((label, failed))
        assert not survivors, f'mutants survived: {survivors}'
        # Keep the kill list in the assertion message so the PR can
        # record which pin caught which revert without a second run.
        assert killed, 'no mutants were loaded'
        TestZoomMutants.kill_log = killed
