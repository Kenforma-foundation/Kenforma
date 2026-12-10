"""Lead ruling for #3110: Exit restores the pre-entry camera only
when Auto Normal To moved it and the user has not orbited, panned
or zoomed. Plane visibility always restores.

Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step runs these pins on a PR.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QSettings, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.safe_camera import read_pose  # noqa: E402
from kenforma.ui.sketch_overlay import reset_plane_visibility  # noqa: E402

from tests.test_ui_sketch_normal_to import (  # noqa: E402
    StubGL,
    _assert_pose_restored,
    _finish,
    _live_part,
    _park_camera,
    _seed_visibility,
    _sit_standard,
    _visibility_of,
)

pytestmark = pytest.mark.display


def _key(window, key):
    window.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, key, Qt.KeyboardModifier.NoModifier))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    reset_plane_visibility()
    settings_file = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    w = KenformaMainWindow()
    part = _live_part()
    w._last_part = part
    w._mate_result = SimpleNamespace(part=part, assembly=None)
    stub = StubGL()
    w._viewport._gl_widget = stub
    w._viewport._axis_triad_pref = True
    yield w
    reset_plane_visibility()
    closing(w, destroy=True)


@pytest.fixture
def part(window):
    return window._last_part


class TestAutoNormalToExitCamera:

    def test_on_and_untouched_restores_the_pre_entry_camera(
            self, window, part):
        seeded = _seed_visibility(part)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        live = read_pose(window._gl()._camera)
        assert live is not None
        assert (live.azimuth, live.elevation) != (
            before.azimuth, before.elevation)
        _key(window, Qt.Key.Key_Return)
        after = read_pose(window._gl()._camera)
        _assert_pose_restored(after, before)
        assert _visibility_of(part) == seeded

    def test_on_then_user_orbit_keeps_the_orbit(self, window, part):
        seeded = _seed_visibility(part)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        cam = window._gl()._camera
        live = read_pose(cam)
        assert live is not None
        cam.azimuth = float(live.azimuth) + 30.0
        cam.elevation = float(live.elevation)
        cam.distance = float(live.distance) + 0.08
        orbited = read_pose(cam)
        assert (orbited.azimuth, orbited.distance) != (
            before.azimuth, before.distance)
        _key(window, Qt.Key.Key_Return)
        after = read_pose(cam)
        assert after is not None
        assert after.azimuth == pytest.approx(orbited.azimuth, abs=1e-6)
        assert after.elevation == pytest.approx(orbited.elevation, abs=1e-6)
        assert after.distance == pytest.approx(orbited.distance, abs=1e-6)
        assert (after.azimuth, after.distance) != (
            before.azimuth, before.distance)
        assert _visibility_of(part) == seeded

    def test_off_keeps_the_camera(self, window, part):
        window._auto_normal_to_action.setChecked(False)
        seeded = _seed_visibility(part)
        before = _park_camera(window)
        _sit_standard(window, 'xy')
        cam = window._gl()._camera
        cam.azimuth = float(before.azimuth) + 30.0
        cam.elevation = float(before.elevation)
        cam.distance = float(before.distance) + 0.08
        orbited = read_pose(cam)
        _key(window, Qt.Key.Key_Return)
        after = read_pose(cam)
        assert after is not None
        assert after.azimuth == pytest.approx(orbited.azimuth, abs=1e-6)
        assert after.elevation == pytest.approx(orbited.elevation, abs=1e-6)
        assert after.distance == pytest.approx(orbited.distance, abs=1e-6)
        assert (after.azimuth, after.distance) != (
            before.azimuth, before.distance)
        assert _visibility_of(part) == seeded
