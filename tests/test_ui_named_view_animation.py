"""
tests/test_ui_named_view_animation.py
=====================================
200 ms named-view snap (90°). Cube, numpad, View menu, and Ctrl+K
all route through ``KenformaViewport._snap_viewcube``.

Pure tests cover ``named_view_tween``, up slerp, and angle-scaled
duration. Offscreen tests drive a real ``OrbitCamera`` on a shown
viewport. A hand azimuth change mid-tween cancels and leaves the
camera where the user put it; a zoom does not. Hide and close are
not a user orbit: they land az/el on the named view (#3568).

The not-yet-at-Front assert and the hand-orbit cancel assert fail on
the instant base. The tick-guard pin calls ``_tick_view_animation``
on a hidden viewport (even when ``KENFORMA_VIEW_ANIM_MS=0``) and
must fail if ``_view_anim_hosts_live`` is dropped from the tick —
the camera stays put; hide/close are what land on the named view.
"""

from __future__ import annotations

import math
import os

import pytest

from kenforma.ui.viewcube import (
    NAMED_POLE_ELEVATION_DEG,
    NAMED_VIEW_ANIMATION_MAX_MS,
    NAMED_VIEW_ANIMATION_MIN_MS,
    NAMED_VIEW_ANIMATION_MS,
    NAMED_VIEW_SNAPS,
    NAMED_VIEWS,
    VIEW_ANIM_MS_ENV,
    _slerp,
    named_view_angle_deg,
    named_view_duration_ms,
    named_view_ref_ms,
    named_view_roll_deg,
    named_view_tween,
    named_view_up_slerp,
    up_vector,
    view_direction,
)


def _signed_az(start, end) -> float:
    return (float(end) - float(start) + 180.0) % 360.0 - 180.0


def _unwrap(samples):
    out = [float(samples[0])]
    for az in samples[1:]:
        out.append(out[-1] + _signed_az(out[-1], az))
    return out


def _dot(a, b) -> float:
    return sum(float(x) * float(y) for x, y in zip(a, b))


def _angle_deg(a, b) -> float:
    cosine = max(-1.0, min(1.0, _dot(a, b)))
    return math.degrees(math.acos(cosine))


def _unit(v):
    length = math.sqrt(_dot(v, v))
    return tuple(float(c) / length for c in v)


def finish_named_view_animation(host) -> None:
    """Flush a running named-view tween so pose asserts see the end.

    After #3550, ``_snap_viewcube`` starts an 80–250 ms timer on a
    visible viewport. Tests that only ``processEvents()`` once still
    read the start pose (hardware-full 41146745815: 30.0 == 0.0).
    ``host`` is a ``KenformaViewport`` or a window with ``_viewport``.
    No-op when no tween is running (duration 0, reduce-motion, hidden).
    """
    viewport = getattr(host, '_viewport', host)
    if getattr(viewport, '_view_anim_name', None) is None:
        return
    finish = getattr(viewport, '_finish_view_animation', None)
    if finish is not None:
        finish()


def _rolled_up(az, el, degrees=45.0):
    fwd = view_direction(az, el)
    up = up_vector(az, el)
    right = (
        fwd[1] * up[2] - fwd[2] * up[1],
        fwd[2] * up[0] - fwd[0] * up[2],
        fwd[0] * up[1] - fwd[1] * up[0],
    )
    right = _unit(right)
    rad = math.radians(degrees)
    c, s = math.cos(rad), math.sin(rad)
    return _unit((
        c * up[0] + s * right[0],
        c * up[1] + s * right[1],
        c * up[2] + s * right[2],
    ))


class TestNamedViewTween:
    def test_duration_constant_is_200(self):
        assert NAMED_VIEW_ANIMATION_MS == 200

    def test_env_zero_disables_the_ref_ms(self, monkeypatch):
        monkeypatch.setenv(VIEW_ANIM_MS_ENV, '0')
        assert named_view_ref_ms() == 0.0
        assert named_view_duration_ms(90.0, named_view_ref_ms()) == 0.0

    def test_env_blank_falls_through_to_the_constant(self, monkeypatch):
        monkeypatch.setenv(VIEW_ANIM_MS_ENV, '  ')
        assert named_view_ref_ms() == NAMED_VIEW_ANIMATION_MS
        monkeypatch.delenv(VIEW_ANIM_MS_ENV, raising=False)
        assert named_view_ref_ms(0) == 0.0

    def test_display_tier_sets_view_anim_ms_zero(self):
        from types import SimpleNamespace

        from tests.conftest import apply_display_tier_view_anim

        previous = os.environ.pop(VIEW_ANIM_MS_ENV, None)
        try:
            apply_display_tier_view_anim(SimpleNamespace(
                option=SimpleNamespace(
                    markexpr='display and not occ and not gpu')))
            assert os.environ.get(VIEW_ANIM_MS_ENV) == '0'
            os.environ[VIEW_ANIM_MS_ENV] = '200'
            apply_display_tier_view_anim(SimpleNamespace(
                option=SimpleNamespace(
                    markexpr='display and not occ and not gpu')))
            assert os.environ.get(VIEW_ANIM_MS_ENV) == '200'
            os.environ.pop(VIEW_ANIM_MS_ENV, None)
            apply_display_tier_view_anim(SimpleNamespace(
                option=SimpleNamespace(
                    markexpr='not occ and not gpu and not display')))
            assert VIEW_ANIM_MS_ENV not in os.environ
        finally:
            os.environ.pop(VIEW_ANIM_MS_ENV, None)
            if previous is not None:
                os.environ[VIEW_ANIM_MS_ENV] = previous

    def test_viewcube_does_not_import_viewport(self):
        from pathlib import Path

        text = Path(__file__).resolve().parents[1].joinpath(
            'kenforma', 'ui', 'viewcube.py').read_text(encoding='utf-8')
        assert 'from kenforma.ui.viewport' not in text
        assert 'import kenforma.ui.viewport' not in text

    def test_t0_is_start_and_t1_is_named_views_exactly(self):
        start = (17.0, 11.0)
        for name, pair in NAMED_VIEWS.items():
            az0, el0 = named_view_tween(*start, pair[0], pair[1], 0.0)
            assert (az0, el0) == start, name
            az1, el1 = named_view_tween(*start, pair[0], pair[1], 1.0)
            assert az1 == pair[0], name
            assert el1 == pair[1], name
            assert (az1, el1) == pair, name
        az_lo, el_lo = named_view_tween(*start, *NAMED_VIEWS['front'], -0.5)
        assert (az_lo, el_lo) == start
        az_hi, el_hi = named_view_tween(*start, *NAMED_VIEWS['front'], 1.5)
        assert (az_hi, el_hi) == NAMED_VIEWS['front']

    def test_azimuth_170_to_minus_170_travels_20_deg(self):
        samples = [
            named_view_tween(170.0, 0.0, -170.0, 0.0, i / 10.0)[0]
            for i in range(11)
        ]
        path = _unwrap(samples)
        assert path[0] == pytest.approx(170.0)
        assert samples[-1] == -170.0
        assert path[-1] - path[0] == pytest.approx(20.0)
        assert path[-1] == pytest.approx(190.0)

    @pytest.mark.parametrize('name', NAMED_VIEW_SNAPS)
    def test_elevation_stays_inside_pole_clamp(self, name):
        end = NAMED_VIEWS[name]
        starts = (
            (0.0, 0.0),
            (0.0, 90.0),
            (0.0, -90.0),
            NAMED_VIEWS['front_top_right'],
        )
        for start in starts:
            for i in range(11):
                _az, el = named_view_tween(
                    start[0], start[1], end[0], end[1], i / 10.0)
                assert abs(el) <= NAMED_POLE_ELEVATION_DEG + 1e-12, (
                    name, start, i / 10.0, el)

    def test_midpoint_is_monotonic(self):
        start_az, start_el = 170.0, 10.0
        end_az, end_el = -170.0, 20.0
        mid_az, mid_el = named_view_tween(
            start_az, start_el, end_az, end_el, 0.5)
        assert mid_el == pytest.approx((start_el + end_el) / 2.0)
        assert 10.0 < mid_el < 20.0
        path = _unwrap([
            named_view_tween(start_az, start_el, end_az, end_el, t)[0]
            for t in (0.0, 0.5, 1.0)
        ])
        assert path[0] < path[1] < path[2]
        assert _signed_az(start_az, mid_az) > 0.0
        assert _signed_az(mid_az, end_az) > 0.0

    def test_roll_at_half_lies_strictly_between_start_and_end(self):
        start_up = _rolled_up(40.0, 25.0, 50.0)
        end_up = up_vector(*NAMED_VIEWS['front'])
        mid = named_view_up_slerp(start_up, end_up, 0.5)
        start_to_mid = _angle_deg(start_up, mid)
        mid_to_end = _angle_deg(mid, end_up)
        start_to_end = _angle_deg(start_up, end_up)
        assert start_to_mid > 1e-3
        assert mid_to_end > 1e-3
        assert start_to_mid + mid_to_end == pytest.approx(start_to_end, abs=1e-6)
        assert named_view_up_slerp(start_up, end_up, 0.0) == pytest.approx(start_up)
        assert named_view_up_slerp(start_up, end_up, 1.0) == pytest.approx(end_up)

    def test_obtuse_up_slerp_approaches_end_without_pop(self):
        """cos<0 must not flip toward -end_up. Fails on c9e7871a."""
        look = view_direction(*NAMED_VIEWS['front'])
        end_up = up_vector(*NAMED_VIEWS['front'])
        cases = (
            _rolled_up(0.0, 0.0, 135.0),
            (-end_up[0], -end_up[1], -end_up[2]),
        )
        for start_up in cases:
            assert _dot(start_up, end_up) < 0.0
            samples = [
                named_view_up_slerp(
                    start_up, end_up, i / 20.0, view_dir=look)
                for i in range(21)
            ]
            dots = [_dot(u, end_up) for u in samples]
            assert dots[0] == pytest.approx(_dot(start_up, end_up))
            assert dots[-1] == pytest.approx(1.0)
            for i in range(len(dots) - 1):
                assert dots[i] <= dots[i + 1] + 1e-9, (start_up, i, dots)
            assert _angle_deg(samples[-2], samples[-1]) < 20.0
            assert samples[-1] == pytest.approx(end_up)

    def test_near_antiparallel_slerp_ends_at_b_without_pop(self):
        """ω·s about view_dir⊥a. Fixed-π at 178.5° misses b."""
        start = (0.0, 0.0, 1.0)
        omega = math.radians(178.5)
        end = (math.sin(omega), 0.0, math.cos(omega))
        look = (0.0, 1.0, 0.0)
        assert _dot(start, end) < -0.9995
        samples = [_slerp(start, end, i / 20.0, view_dir=look) for i in range(21)]
        assert samples[-1] == pytest.approx(end, abs=1e-6)
        assert _angle_deg(samples[-1], end) < 1e-4
        assert _angle_deg(samples[-2], samples[-1]) < 15.0
        dots = [_dot(u, end) for u in samples]
        for i in range(len(dots) - 1):
            assert dots[i] <= dots[i + 1] + 1e-9, (i, dots)

    def test_antiparallel_non_perp_view_dir_ends_at_b(self):
        """Raw view_dir as axis misses −a; the ⊥a component lands on b."""
        start = (0.0, 0.0, 1.0)
        end = (0.0, 0.0, -1.0)
        look = (1.0, 0.0, 1.0)
        assert abs(_dot(_unit(look), start)) > 0.1
        samples = [_slerp(start, end, i / 20.0, view_dir=look) for i in range(21)]
        assert samples[-1] == pytest.approx(end, abs=1e-6)
        assert _angle_deg(samples[-1], end) < 1e-4
        assert _angle_deg(samples[-2], samples[-1]) < 15.0
        dots = [_dot(u, end) for u in samples]
        for i in range(len(dots) - 1):
            assert dots[i] <= dots[i + 1] + 1e-9, (i, dots)

    def test_duration_uses_max_of_look_and_roll(self):
        assert named_view_duration_ms(0.5, roll_deg=180.0) == (
            NAMED_VIEW_ANIMATION_MAX_MS)
        assert named_view_duration_ms(0.5, roll_deg=0.0) == 0.0
        assert named_view_duration_ms(90.0, roll_deg=180.0) == (
            NAMED_VIEW_ANIMATION_MAX_MS)
        assert named_view_duration_ms(45.0, roll_deg=90.0) == (
            NAMED_VIEW_ANIMATION_MS)
        start_up = (0.0, 0.0, -1.0)
        end_up = (0.0, 0.0, 1.0)
        assert named_view_roll_deg(start_up, end_up) == pytest.approx(180.0)

    def test_duration_scales_with_angle_and_is_instant_at_one_deg(self):
        assert named_view_duration_ms(90.0) == NAMED_VIEW_ANIMATION_MS
        assert named_view_duration_ms(1.0) == 0.0
        assert named_view_duration_ms(0.5) == 0.0
        assert named_view_duration_ms(0.0) == 0.0
        assert named_view_duration_ms(180.0) == NAMED_VIEW_ANIMATION_MAX_MS
        assert named_view_duration_ms(2.0) == NAMED_VIEW_ANIMATION_MIN_MS
        assert named_view_duration_ms(45.0) == 100.0
        assert named_view_duration_ms(90.0, ref_ms=0) == 0.0
        assert named_view_angle_deg(90.0, 0.0, *NAMED_VIEWS['front']) == (
            pytest.approx(90.0))


@pytest.mark.display
class TestNamedViewSnapAnimation:

    @pytest.fixture(autouse=True)
    def _keep_view_anim_enabled(self, monkeypatch):
        """Display-tier CI sets ``KENFORMA_VIEW_ANIM_MS=0``; this file
        is the tween. Restore the 200 ms path for these cases."""
        monkeypatch.delenv(VIEW_ANIM_MS_ENV, raising=False)

    @pytest.fixture
    def viewport(self, qtbot):
        from ._qt import require_qt
        from ._ui_window import closing, without_gl

        require_qt(allow_module_level=False)
        from PyQt6.QtWidgets import QWidget

        from kenforma.ui.gl.camera import OrbitCamera
        from kenforma.ui.viewport import KenformaViewport

        class _GL(QWidget):
            def __init__(self, parent=None):
                super().__init__(parent)
                self._camera = OrbitCamera()
                self.updates = 0

            def update(self):
                self.updates += 1

            def use_loft_orbit_program(self, _on):
                return None

        with without_gl():
            widget = KenformaViewport()
        gl = _GL()
        widget._gl_widget = gl
        widget.resize(800, 600)
        qtbot.addWidget(widget)
        widget.show()
        qtbot.waitExposed(widget)
        yield widget
        closing(widget)

    def test_viewport_duration_is_the_viewcube_constant(self, viewport):
        from kenforma.ui.viewport import KenformaViewport

        assert KenformaViewport.NAMED_VIEW_ANIMATION_MS is NAMED_VIEW_ANIMATION_MS
        assert viewport.NAMED_VIEW_ANIMATION_MS is NAMED_VIEW_ANIMATION_MS

    def test_front_is_not_there_yet_then_lands(self, qtbot, viewport):
        cam = viewport._gl_widget._camera
        front = NAMED_VIEWS['front']
        start = (float(cam.azimuth), float(cam.elevation))
        assert start != front
        distance = float(cam.distance)
        target = tuple(float(v) for v in cam.target)
        assert viewport._snap_viewcube('front') is True
        # Must fail on the instant base.
        assert (float(cam.azimuth), float(cam.elevation)) != front
        qtbot.wait(300)
        assert (float(cam.azimuth), float(cam.elevation)) == front
        assert float(cam.distance) == pytest.approx(distance)
        assert tuple(float(v) for v in cam.target) == target
        assert cam.view_up is None

    def test_finish_helper_lands_without_waiting(self, viewport):
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        distance = float(cam.distance)
        assert viewport._snap_viewcube('front') is True
        assert (float(cam.azimuth), float(cam.elevation)) != NAMED_VIEWS['front']
        finish_named_view_animation(viewport)
        assert (float(cam.azimuth), float(cam.elevation)) == NAMED_VIEWS['front']
        assert float(cam.distance) == pytest.approx(distance)
        assert viewport._view_anim_timer is None
        assert viewport._view_anim_name is None
        finish_named_view_animation(viewport)

    def test_duration_zero_is_instant(self, viewport, monkeypatch):
        monkeypatch.setattr(type(viewport), 'NAMED_VIEW_ANIMATION_MS', 0)
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        assert (cam.azimuth, cam.elevation) == NAMED_VIEWS['front']

    def test_reduce_motion_is_instant(self, viewport, monkeypatch):
        monkeypatch.setenv('KENFORMA_REDUCE_MOTION', '1')
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        assert (cam.azimuth, cam.elevation) == NAMED_VIEWS['front']
        assert viewport._view_anim_timer is None

    def test_one_degree_or_less_is_instant(self, viewport):
        cam = viewport._gl_widget._camera
        cam.azimuth = 0.5
        cam.elevation = 0.0
        assert named_view_angle_deg(
            cam.azimuth, cam.elevation, *NAMED_VIEWS['front']) <= 1.0
        assert viewport._snap_viewcube('front') is True
        assert (cam.azimuth, cam.elevation) == NAMED_VIEWS['front']
        assert viewport._view_anim_timer is None

    def test_large_roll_is_not_instant_on_tiny_look(self, viewport):
        cam = viewport._gl_widget._camera
        cam.azimuth = 0.5
        cam.elevation = 0.0
        cam.view_up = _rolled_up(0.5, 0.0, 180.0)
        assert named_view_angle_deg(
            cam.azimuth, cam.elevation, *NAMED_VIEWS['front']) <= 1.0
        assert named_view_roll_deg(
            cam.view_up, up_vector(*NAMED_VIEWS['front'])) == pytest.approx(
                180.0, abs=1.0)
        assert viewport._snap_viewcube('front') is True
        assert viewport._view_anim_timer is not None
        assert viewport._view_anim_duration_s == pytest.approx(0.250)
        assert (cam.azimuth, cam.elevation) != NAMED_VIEWS['front']

    def test_ninety_deg_snap_uses_200_ms(self, viewport):
        cam = viewport._gl_widget._camera
        cam.azimuth = 90.0
        cam.elevation = 0.0
        cam.view_up = None
        assert named_view_angle_deg(
            90.0, 0.0, *NAMED_VIEWS['front']) == pytest.approx(90.0)
        assert viewport._snap_viewcube('front') is True
        assert viewport._view_anim_duration_s == pytest.approx(0.200)
        assert (cam.azimuth, cam.elevation) != NAMED_VIEWS['front']

    def test_second_snap_mid_tween_ends_at_the_second_view(
            self, qtbot, viewport):
        cam = viewport._gl_widget._camera
        assert viewport._snap_viewcube('front') is True
        assert viewport._snap_viewcube('right') is True
        qtbot.wait(300)
        assert (float(cam.azimuth), float(cam.elevation)) == NAMED_VIEWS['right']

    def test_hand_azimuth_change_cancels_and_keeps_user_pose(
            self, qtbot, viewport):
        cam = viewport._gl_widget._camera
        start_el = float(cam.elevation)
        start_dist = float(cam.distance)
        seen = []
        viewport.status_message.connect(seen.append)
        assert (float(cam.azimuth), start_el) != NAMED_VIEWS['front']
        assert viewport._snap_viewcube('front') is True
        cam.azimuth = 55.0
        qtbot.wait(300)
        # Must fail on the instant base: that path already wrote Front
        # elevation 0 before the hand azimuth change.
        assert cam.azimuth == pytest.approx(55.0)
        assert cam.elevation == pytest.approx(start_el)
        assert (float(cam.azimuth), float(cam.elevation)) != NAMED_VIEWS['front']
        assert float(cam.distance) == pytest.approx(start_dist)
        assert seen == ['View snap cancelled']

    def test_zoom_mid_tween_still_lands_on_front(self, qtbot, viewport):
        cam = viewport._gl_widget._camera
        start_dist = float(cam.distance)
        assert viewport._snap_viewcube('front') is True
        cam.distance = start_dist * 1.5
        qtbot.wait(300)
        assert (float(cam.azimuth), float(cam.elevation)) == NAMED_VIEWS['front']
        assert float(cam.distance) == pytest.approx(start_dist * 1.5)

    def test_roll_is_not_cleared_at_start_and_mid_is_between(
            self, viewport):
        import time

        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        start_up = _rolled_up(40.0, 25.0, 50.0)
        cam.view_up = start_up
        end_up = up_vector(*NAMED_VIEWS['front'])
        assert viewport._snap_viewcube('front') is True
        assert cam.view_up is not None
        assert tuple(float(c) for c in cam.derived_up()) == pytest.approx(
            start_up)
        viewport._view_anim_t0 = (
            time.monotonic() - 0.5 * viewport._view_anim_duration_s)
        viewport._tick_view_animation()
        mid = tuple(float(c) for c in cam.derived_up())
        start_to_mid = _angle_deg(start_up, mid)
        mid_to_end = _angle_deg(mid, end_up)
        start_to_end = _angle_deg(start_up, end_up)
        assert start_to_mid > 1e-3
        assert mid_to_end > 1e-3
        assert start_to_mid + mid_to_end == pytest.approx(start_to_end, abs=1e-5)
        kept = mid
        cam.azimuth = 12.0
        viewport._tick_view_animation()
        assert cam.view_up is not None
        assert tuple(float(c) for c in cam.view_up) == pytest.approx(kept)

    def test_hidden_widget_snaps_instantly(self, viewport):
        viewport.hide()
        assert viewport.isVisible() is False
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        assert (cam.azimuth, cam.elevation) == NAMED_VIEWS['front']

    def test_env_zero_is_instant(self, viewport, monkeypatch):
        monkeypatch.setenv(VIEW_ANIM_MS_ENV, '0')
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        assert (cam.azimuth, cam.elevation) == NAMED_VIEWS['front']
        assert viewport._view_anim_timer is None

    def test_hide_stops_a_running_tween(self, viewport):
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        assert viewport._view_anim_timer is not None
        assert (float(cam.azimuth), float(cam.elevation)) != NAMED_VIEWS['front']
        viewport.hide()
        assert viewport._view_anim_timer is None
        assert viewport._view_anim_name is None
        assert (float(cam.azimuth), float(cam.elevation)) == NAMED_VIEWS['front']

    def test_close_stops_a_running_tween(self, viewport):
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        assert viewport._view_anim_timer is not None
        assert (float(cam.azimuth), float(cam.elevation)) != NAMED_VIEWS['front']
        viewport.close()
        assert viewport._view_anim_timer is None
        assert viewport._view_anim_name is None
        assert (float(cam.azimuth), float(cam.elevation)) == NAMED_VIEWS['front']

    def test_hide_mid_tween_lands_on_named_view(self, viewport):
        """Non-user stop jumps to the snap target, not the in-between pose."""
        import time

        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._snap_viewcube('front') is True
        viewport._view_anim_t0 = (
            time.monotonic() - 0.5 * viewport._view_anim_duration_s)
        viewport._tick_view_animation()
        mid = (float(cam.azimuth), float(cam.elevation))
        assert mid != (40.0, 25.0)
        assert mid != NAMED_VIEWS['front']
        viewport.hide()
        assert (float(cam.azimuth), float(cam.elevation)) == NAMED_VIEWS['front']
        assert viewport._view_anim_timer is None

    def test_tick_guard_hidden_leaves_camera_even_when_anim_ms_is_zero(
            self, viewport, monkeypatch):
        """N2: pin ``_view_anim_hosts_live`` by behaviour, not a substring.

        Display-tier CI sets ``KENFORMA_VIEW_ANIM_MS=0``, which skips
        the timer in ``_snap_viewcube``. Start the tween directly so
        the guard still runs. A tick-guard stop does not snap
        (hide/close do). A tick that skipped the guard would write
        the mid pose instead of leaving the start.
        """
        import time

        monkeypatch.setenv(VIEW_ANIM_MS_ENV, '0')
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        start = (40.0, 25.0)
        assert viewport._start_view_animation(
            'front', 40.0, 25.0, 200.0) is True
        assert viewport._view_anim_timer is not None
        viewport._view_anim_t0 = (
            time.monotonic() - 0.5 * viewport._view_anim_duration_s)
        monkeypatch.setattr(viewport, 'isVisible', lambda: False)
        assert viewport._view_anim_hosts_live() is False
        viewport._tick_view_animation()
        assert (float(cam.azimuth), float(cam.elevation)) == start
        assert viewport._view_anim_name is None

    def test_tick_guard_deleted_gl_does_not_write_even_when_anim_ms_is_zero(
            self, viewport, monkeypatch):
        """``_view_anim_hosts_live`` must refuse a sip-deleted GL child.

        Display-tier ``KENFORMA_VIEW_ANIM_MS=0`` is set on purpose; the
        timer is started directly. The destroyed hook cancels without
        landing, so ``pose`` is still the start (40, 25), not Front.
        The tween fields are restored so only the tick guard stops a
        write.
        """
        import time

        from PyQt6 import sip

        monkeypatch.setenv(VIEW_ANIM_MS_ENV, '0')
        cam = viewport._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        assert viewport._start_view_animation(
            'front', 40.0, 25.0, 200.0) is True
        sip.delete(viewport._gl_widget)
        viewport._view_anim_name = 'front'
        viewport._view_anim_start_az = 40.0
        viewport._view_anim_start_el = 25.0
        viewport._view_anim_duration_s = 0.2
        viewport._view_anim_t0 = time.monotonic() - 0.1
        viewport._view_anim_last_az = float(cam.azimuth)
        viewport._view_anim_last_el = float(cam.elevation)
        pose = (float(cam.azimuth), float(cam.elevation))
        assert viewport._view_anim_hosts_live() is False
        viewport._tick_view_animation()
        assert (float(cam.azimuth), float(cam.elevation)) == pose
        assert viewport._view_anim_name is None

    def test_tween_then_destroy_gl_widget_process_events_does_not_crash(
            self, qtbot):
        """#3568: delete only the GL child mid-tween.

        Pre-#3566 parented the 16 ms timer to the viewport, so
        ``sip.delete(viewport)`` hid the leak — that form passed on
        ``0eff2430^`` (``a09d85ae`` / ``5d516907``).
        ``sip.delete(_gl_widget)`` while the viewport stays alive
        fails there: the tick paints a deleted surface. #3566 parents
        the timer to the GL widget and guards the tick with
        ``_view_anim_hosts_live``.
        """
        from ._qt import require_qt
        from ._ui_window import closing, without_gl

        require_qt(allow_module_level=False)
        from PyQt6 import sip
        from PyQt6.QtWidgets import QApplication, QWidget

        from kenforma.ui.gl.camera import OrbitCamera
        from kenforma.ui.viewport import KenformaViewport

        class _GL(QWidget):
            def __init__(self, parent=None):
                super().__init__(parent)
                self._camera = OrbitCamera()
                self.updates = 0

            def update(self):
                self.updates += 1

            def use_loft_orbit_program(self, _on):
                return None

        with without_gl():
            widget = KenformaViewport()
        gl = _GL(widget)
        widget._gl_widget = gl
        widget.resize(800, 600)
        qtbot.addWidget(widget)
        widget.show()
        qtbot.waitExposed(widget)
        cam = widget._gl_widget._camera
        cam.azimuth = 40.0
        cam.elevation = 25.0
        start = (40.0, 25.0)
        assert widget._snap_viewcube('front') is True
        assert widget._view_anim_timer is not None
        sip.delete(gl)
        app = QApplication.instance()
        assert app is not None
        app.processEvents()
        qtbot.wait(50)
        for _ in range(8):
            app.processEvents()
        assert not sip.isdeleted(widget)
        # Pre-#3566 (5d516907) parented the timer to the viewport, so
        # these stay set after sip.delete(gl). That is the fail.
        assert widget._view_anim_timer is None
        assert widget._view_anim_name is None
        assert (float(cam.azimuth), float(cam.elevation)) == start
        widget._tick_view_animation()
        closing(widget)
