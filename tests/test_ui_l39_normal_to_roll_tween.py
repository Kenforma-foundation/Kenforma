"""
tests/test_ui_l39_normal_to_roll_tween.py
=========================================
L39 #51: the 300 ms Normal To / sketch-entry tween turns the picture's
roll smoothly. From a free orbit (``up`` None, the picture's up derived
from azimuth and elevation) the tween used to lerp from a zero vector,
so the first frame already showed the sketch's end roll: entering an
XY sketch from the home iso rolled the picture about 60 degrees in one
frame. Pure math on the pose tween; no widget, no GL, no grab.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.gpu.view_basis import pole_safe_basis
from kenforma.ui.safe_camera import CameraPose
from kenforma.ui.sketch_normal_to import (
    EntrySession,
    _abort_entry_tween_if_user_moved,
    _camera_left_tween_pose,
    _lerp_pose,
    _tween_span_deg,
    _view_angle_deg,
    look_pose_for_plane,
)
from kenforma.ui.viewcube import home_angles, up_vector, view_direction

HOME_AZ, HOME_EL = home_angles()
START = CameraPose(azimuth=float(HOME_AZ), elevation=float(HOME_EL),
                   distance=0.3, target=(0.05, 0.05, 0.02), up=None)

C30, S30 = math.cos(math.radians(30.0)), math.sin(math.radians(30.0))
PLANES = {
    'XY': ((1.0, 0.0, 0.0), (0.0, 1.0, 0.0)),
    'XZ': ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)),
    'YZ': ((0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    'tilted': ((1.0, 0.0, 0.0), (0.0, C30, S30)),
}

#: The tween runs at display rate; 50 steps over t is finer than a
#: 300 ms tween at 60 Hz (18 frames). No step may roll the picture
#: more than this.
MAX_STEP_DEG = 8.0

#: 60 Hz sampling of the 300 ms entry look (UXC H1 / H2).
FRAME_MS = 16.7
ENTRY_MS = 300.0
MAX_FRAME_UP_DEG = 15.0


def _end(name):
    ax_x, ax_y = PLANES[name]
    frame = SimpleNamespace(ax_x=ax_x, ax_y=ax_y,
                            normal=tuple(np.cross(ax_x, ax_y)),
                            origin=(0.0, 0.0, 0.0))
    return look_pose_for_plane(frame, distance=START.distance)


def _screen_up(pose):
    """Screen up the picture shows for ``pose`` (the shader's basis)."""
    look = np.asarray(view_direction(pose.azimuth, pose.elevation))
    target = np.asarray(pose.target, dtype=np.float64)
    eye = target - look * float(pose.distance)
    up = pose.up if pose.up is not None else up_vector(
        pose.azimuth, pose.elevation)
    _fwd, _right, screen = pole_safe_basis(eye, target, up)
    return np.asarray(screen, dtype=np.float64)


def _angle(a, b):
    return math.degrees(math.acos(max(-1.0, min(1.0, float(np.dot(a, b))))))


@pytest.mark.parametrize('name', sorted(PLANES))
def test_entry_tween_never_jumps_the_roll(name):
    end = _end(name)
    previous = _screen_up(START)
    steps = []
    for k in range(1, 51):
        pose = _lerp_pose(START, end, k / 50.0)
        current = _screen_up(pose)
        steps.append(_angle(previous, current))
        previous = current
    assert max(steps) <= MAX_STEP_DEG, steps


@pytest.mark.parametrize('name', sorted(PLANES))
def test_first_frame_keeps_the_start_roll(name):
    end = _end(name)
    first = _lerp_pose(START, end, 0.01)
    assert first.up is not None
    assert math.isclose(float(np.linalg.norm(first.up)), 1.0, abs_tol=1e-9)
    assert _angle(_screen_up(START), _screen_up(first)) <= 2.0


def test_tween_ends_are_the_poses_themselves():
    end = _end('XY')
    assert _lerp_pose(START, end, 0.0) is START
    assert _lerp_pose(START, end, 1.0) is end


def test_free_orbit_to_free_orbit_stays_unrolled():
    other = CameraPose(azimuth=10.0, elevation=20.0, distance=0.5,
                       target=(0.0, 0.0, 0.0), up=None)
    assert _lerp_pose(START, other, 0.5).up is None


def test_two_rolls_still_lerp_between_them():
    a = CameraPose(azimuth=0.0, elevation=90.0, distance=0.3,
                   target=(0.0, 0.0, 0.0), up=(0.0, 1.0, 0.0))
    b = CameraPose(azimuth=0.0, elevation=90.0, distance=0.3,
                   target=(0.0, 0.0, 0.0), up=(1.0, 0.0, 0.0))
    up = _lerp_pose(a, b, 0.5).up
    half = 1.0 / math.sqrt(2.0)
    assert up == pytest.approx((half, half, 0.0), abs=1e-12)


def _free_orbit(azimuth: float, elevation: float) -> CameraPose:
    return CameraPose(azimuth=float(azimuth), elevation=float(elevation),
                      distance=0.3, target=(0.0, 0.0, 0.0), up=None)


def _step_tween_screen_up(start, end):
    """Sample ``_lerp_pose`` every 16.7 ms. Returns (max_delta_deg, last)."""
    previous = _screen_up(start)
    max_delta = 0.0
    last = start
    frames = int(math.ceil(ENTRY_MS / FRAME_MS))
    for k in range(1, frames + 1):
        t = min(1.0, k * FRAME_MS / ENTRY_MS)
        pose = _lerp_pose(start, end, t)
        current = _screen_up(pose)
        assert np.all(np.isfinite(current)), (t, current)
        max_delta = max(max_delta, _angle(previous, current))
        previous = current
        last = pose
    return max_delta, last


@pytest.mark.parametrize('elevation', [70.0, 85.0, 89.0])
def test_back_side_orbit_to_xy_screen_up_stays_smooth(elevation):
    """UXC H1: nlerp of nearly-opposite ups must not flip around t=0.5."""
    start = _free_orbit(180.0, elevation)
    end = _end('XY')
    max_delta, last = _step_tween_screen_up(start, end)
    assert max_delta <= MAX_FRAME_UP_DEG, max_delta
    assert _lerp_pose(start, end, 1.0) is end
    assert last is end or last.up == pytest.approx(end.up, abs=1e-12)


def test_stored_180_roll_to_xy_screen_up_stays_smooth():
    """UXC H1: a stored inverted roll must slerp, not nlerp through zero."""
    end = _end('XY')
    start = CameraPose(
        azimuth=end.azimuth, elevation=end.elevation,
        distance=end.distance, target=end.target,
        up=tuple(-c for c in end.up),
    )
    max_delta, last = _step_tween_screen_up(start, end)
    assert max_delta <= MAX_FRAME_UP_DEG, max_delta
    assert _lerp_pose(start, end, 1.0) is end
    assert last is end or last.up == pytest.approx(end.up, abs=1e-12)


def test_near_one_deg_view_with_180_roll_still_tweens():
    """UXC H2: az=180 at the 89 deg clamp to XY is 1.000 deg of view,
    ~179 deg of roll. The snap gate must see the roll."""
    start = _free_orbit(180.0, 89.0)
    end = _end('XY')
    view = _view_angle_deg(start, end)
    assert view == pytest.approx(1.0, abs=1e-3)
    assert _tween_span_deg(start, end) > 1.0
    assert _tween_span_deg(end, end) == 0.0
    matching = CameraPose(
        azimuth=end.azimuth, elevation=end.elevation,
        distance=end.distance, target=end.target, up=end.up,
    )
    assert _tween_span_deg(end, matching) == pytest.approx(0.0, abs=1e-9)


def test_user_move_stops_the_tween():
    """UXC M1: a live camera that left the last tween pose is an interrupt."""
    last = CameraPose(azimuth=10.0, elevation=20.0, distance=0.3,
                      target=(0.0, 0.0, 0.0), up=None)
    same = CameraPose(azimuth=10.0, elevation=20.0, distance=0.3,
                      target=(0.0, 0.0, 0.0), up=None)
    moved = CameraPose(azimuth=40.0, elevation=20.0, distance=0.3,
                       target=(0.0, 0.0, 0.0), up=None)
    assert _camera_left_tween_pose(same, last) is False
    assert _camera_left_tween_pose(moved, last) is True
    assert _camera_left_tween_pose(None, last) is False

    class _Cam:
        def __init__(self, pose):
            self.azimuth = pose.azimuth
            self.elevation = pose.elevation
            self.distance = pose.distance
            self.target = list(pose.target)
            self.view_up = pose.up

    stopped = []

    class _Anim:
        def stop(self):
            stopped.append(True)

    cam = _Cam(last)
    window = SimpleNamespace(
        _viewport=None,
        _gl=lambda: SimpleNamespace(_camera=cam),
        _sketch_entry_session=EntrySession(anim=_Anim()),
    )
    assert _abort_entry_tween_if_user_moved(window, last) is False
    assert window._sketch_entry_session.anim is not None
    assert stopped == []
    cam.azimuth = moved.azimuth
    assert _abort_entry_tween_if_user_moved(window, last) is True
    assert stopped == [True]
    assert window._sketch_entry_session.anim is None
    assert window._sketch_entry_session.user_adjusted is True
