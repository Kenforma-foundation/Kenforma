"""
tests/test_ui_l39_normal_to_tween_wiring.py
===========================================
The live Normal To / sketch-entry tween is wired to its gate and its
cancel (QA2 / UI / UXC follow-up on #4071).

#4071 pinned the roll-aware snap gate (``_tween_span_deg``) and the
user-moved abort (``_abort_entry_tween_if_user_moved``) as helpers only.
Reverting ``_start_camera_animation`` to the view-angle-only gate, or
dropping the cancel from its ``lerp`` / ``finished`` callbacks, left
every official test green (UI mutants R2 / R3 / R5). These tests start
the real ``QVariantAnimation`` through ``_start_camera_animation`` on a
stub window with a live viewport and step it by ``setCurrentTime``
(no timer, no event loop). Offscreen; no GL.

Not a mutant: ``finished`` skipping its own ``apply_look_pose(end)``.
Qt emits the end value (t = 1.0) before ``finished``, and
``_lerp_pose(start, end, 1.0) is end``, so the untouched tween still
lands; ``test_an_untouched_*`` pins that landing.

=====  ==============================================  ===========================
id     mutant (sketch_normal_to.py)                    killed by
=====  ==============================================  ===========================
R2     snap gate back to ``_view_angle_deg <= 1``      ``test_a_large_roll_*``
R3     no per-frame cancel in ``lerp``                 ``test_a_user_move_mid_*``
R5     no end-of-tween abort in ``finished``           ``test_a_user_move_before_*``
W2     snap gate never snaps                           ``test_a_matching_pose_*``
=====  ==============================================  ===========================
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from ._qt import require_qt  # noqa: E402

require_qt()

from PyQt6.QtCore import QAbstractAnimation               # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget          # noqa: E402

from kenforma.ui.safe_camera import CameraPose, read_pose  # noqa: E402
from kenforma.ui.sketch_normal_to import (                 # noqa: E402
    ENTRY_ANIM_MS,
    EntrySession,
    _start_camera_animation,
    look_pose_for_plane,
    poses_equivalent,
)


class _Cam:
    def __init__(self, pose: CameraPose):
        self.azimuth = pose.azimuth
        self.elevation = pose.elevation
        self.distance = pose.distance
        self.target = list(pose.target)
        self.view_up = pose.up


def _xy_end(distance: float = 0.3) -> CameraPose:
    frame = SimpleNamespace(ax_x=(1.0, 0.0, 0.0), ax_y=(0.0, 1.0, 0.0),
                            normal=(0.0, 0.0, 1.0), origin=(0.0, 0.0, 0.0))
    return look_pose_for_plane(frame, distance=distance)


def _free(azimuth: float, elevation: float) -> CameraPose:
    return CameraPose(azimuth=azimuth, elevation=elevation, distance=0.3,
                      target=(0.0, 0.0, 0.0), up=None)


@pytest.fixture(scope='module')
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def rig(qapp, monkeypatch):
    monkeypatch.delenv('KENFORMA_REDUCE_MOTION', raising=False)
    viewport = QWidget()
    made = []

    def make(start: CameraPose):
        cam = _Cam(start)
        window = SimpleNamespace(
            _viewport=viewport,
            _gl=lambda: SimpleNamespace(_camera=cam),
            _sketch_entry_session=EntrySession(),
        )
        made.append(window)
        return window, cam

    yield make
    for window in made:
        anim = window._sketch_entry_session.anim
        if anim is not None:
            anim.stop()
    viewport.deleteLater()
    qapp.processEvents()


def _pose(cam) -> CameraPose:
    return read_pose(cam)


def _orbit(cam) -> CameraPose:
    cam.azimuth, cam.elevation = 20.0, 10.0
    cam.view_up = None
    return read_pose(cam)


@pytest.mark.parametrize('case', ['az180_el89', 'same_look_180_roll'])
def test_a_large_roll_on_a_tiny_look_tweens_live(rig, case):
    end = _xy_end()
    if case == 'az180_el89':
        start = _free(180.0, 89.0)
    else:
        start = CameraPose(azimuth=end.azimuth, elevation=end.elevation,
                           distance=end.distance, target=end.target,
                           up=tuple(-c for c in end.up))
    window, cam = rig(start)
    _start_camera_animation(window, start, end)
    anim = window._sketch_entry_session.anim
    assert anim is not None, 'snapped instead of tweening a ~180 deg roll'
    assert anim.state() == QAbstractAnimation.State.Running
    assert anim.duration() == int(ENTRY_ANIM_MS)
    anim.setCurrentTime(int(ENTRY_ANIM_MS) // 2)
    mid = _pose(cam)
    assert mid.up is not None
    assert max(abs(a - b) for a, b in zip(mid.up, end.up)) > 0.1


def test_a_matching_pose_still_snaps(rig):
    end = _xy_end()
    window, cam = rig(_free(10.0, 20.0))
    _start_camera_animation(window, end, end)
    assert window._sketch_entry_session.anim is None
    assert poses_equivalent(_pose(cam), end)


def test_an_untouched_tween_lands_on_the_end_pose(rig):
    start, end = _free(45.0, 35.26), _xy_end()
    window, cam = rig(start)
    _start_camera_animation(window, start, end)
    session = window._sketch_entry_session
    anim = session.anim
    anim.setCurrentTime(120)
    anim.setCurrentTime(int(ENTRY_ANIM_MS))
    assert anim.state() == QAbstractAnimation.State.Stopped
    assert session.anim is None
    assert session.user_adjusted is False
    assert poses_equivalent(_pose(cam), end)
    assert tuple(cam.view_up) == pytest.approx(end.up, abs=1e-9)


def test_a_user_move_mid_tween_stops_it_on_the_next_frame(rig):
    start, end = _free(45.0, 35.26), _xy_end()
    window, cam = rig(start)
    _start_camera_animation(window, start, end)
    session = window._sketch_entry_session
    anim = session.anim
    anim.setCurrentTime(120)
    user = _orbit(cam)
    anim.setCurrentTime(150)
    assert poses_equivalent(_pose(cam), user), 'the frame overwrote the orbit'
    assert session.user_adjusted is True
    assert session.anim is None
    assert anim.state() == QAbstractAnimation.State.Stopped


def test_a_user_move_before_the_end_keeps_the_users_pose(rig):
    start, end = _free(45.0, 35.26), _xy_end()
    window, cam = rig(start)
    _start_camera_animation(window, start, end)
    session = window._sketch_entry_session
    anim = session.anim
    anim.setCurrentTime(120)
    user = _orbit(cam)
    anim.finished.emit()
    assert poses_equivalent(_pose(cam), user), 'finished() snapped to the end'
    assert session.user_adjusted is True
    assert session.anim is None
