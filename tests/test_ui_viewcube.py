"""
tests/test_ui_viewcube.py
=========================
ViewCube on the viewport, offscreen, with a mocked GL widget.

The cube widget is a ``QPainter`` tool on the viewport overlay. Clicks
on the cube snap a stand-in camera. Pixels outside the tool are not
claimed. No OpenGL context, and no keyboard routing.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QPoint, Qt                           # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget             # noqa: E402

from kenforma.ui.gl.camera import OrbitCamera                 # noqa: E402
from kenforma.ui.safe_camera import VIEWCUBE_V1, read_pose, write_pose  # noqa: E402
from kenforma.ui.viewcube import (                            # noqa: E402
    ScreenRect,
    sample_point,
    target_named,
    up_vector,
    view_direction,
)
from kenforma.ui.viewport import KenformaViewport             # noqa: E402
from ._ui_window import closing, without_gl                   # noqa: E402
from .test_ui_named_view_animation import (                   # noqa: E402
    finish_named_view_animation,
)

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def viewport(qapp, monkeypatch):
    # This file pins the end pose, not the 200 ms tween.
    monkeypatch.setattr(KenformaViewport, 'NAMED_VIEW_ANIMATION_MS', 0)
    with without_gl():
        widget = KenformaViewport()
    widget.resize(1000, 800)
    widget.show()
    qapp.processEvents()
    yield widget
    closing(widget)


class _MockGL(QWidget):
    """Stand-in for ``KenformaGLViewport``. No GL calls."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._camera = OrbitCamera()
        self.updates = 0
        self.setVisible(False)
        self.resize(800, 600)

    def update(self):
        self.updates += 1


def _close(a, b, tol=1e-5):
    return all(abs(float(x) - float(y)) <= tol for x, y in zip(a, b))


class TestShown:
    def test_the_cube_is_visible_by_default(self, viewport):
        assert VIEWCUBE_V1 is True
        cube = viewport.findChild(QWidget, 'viewCube')
        assert cube is not None
        assert cube.isVisible()
        assert cube.width() == 128
        assert cube.height() == 128


class TestMockedClicks:
    def test_a_widget_click_sets_direction_and_up(self, qapp, viewport):
        gl = _MockGL()
        viewport._gl_widget = gl
        cube = viewport.findChild(QWidget, 'viewCube')
        item_name = 'right'
        item = target_named(item_name)
        # Drawn a little off the snap, the way a user orbits first.
        gl._camera.azimuth = (item.azimuth + 12.0) % 360.0
        gl._camera.elevation = item.elevation + 8.0
        distance = float(gl._camera.distance)
        target = tuple(float(v) for v in gl._camera.target)
        # The widget hit-tests in its own square, origin at 0.
        rect = ScreenRect(0.0, 0.0, float(cube.width()), float(cube.height()))
        x, y, _, _ = sample_point(
            item_name, rect,
            azimuth=gl._camera.azimuth,
            elevation=gl._camera.elevation,
        )
        assert cube.rect().contains(int(x), int(y))
        from PyQt6.QtTest import QTest
        QTest.mouseClick(
            cube, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(int(x), int(y)))
        qapp.processEvents()
        finish_named_view_animation(viewport)
        assert _close(view_direction(gl._camera.azimuth, gl._camera.elevation),
                      item.view_direction)
        assert _close(up_vector(gl._camera.azimuth, gl._camera.elevation),
                      item.up)
        assert float(gl._camera.distance) == distance
        assert tuple(float(v) for v in gl._camera.target) == target
        assert gl.updates >= 1

    def test_outside_the_cube_is_not_claimed(self, qapp, viewport):
        gl = _MockGL()
        viewport._gl_widget = gl
        gl._camera.azimuth = 30.0
        gl._camera.elevation = 25.0
        before = (gl._camera.azimuth, gl._camera.elevation)
        overlay = viewport.findChild(QWidget, 'viewportOverlay')
        assert overlay is not None
        assert overlay.claims(1.0, 1.0) is False
        from PyQt6.QtTest import QTest
        QTest.mouseClick(
            overlay, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier, QPoint(1, 1))
        qapp.processEvents()
        assert (gl._camera.azimuth, gl._camera.elevation) == before
        assert gl.updates == 0

    def test_padding_inside_the_cube_does_not_snap(self, qapp, viewport):
        gl = _MockGL()
        viewport._gl_widget = gl
        item = target_named('front_top_right')
        gl._camera.azimuth = item.azimuth + 12.0
        gl._camera.elevation = max(-80.0, min(80.0, item.elevation + 8.0))
        cube = viewport.findChild(QWidget, 'viewCube')
        rect = ScreenRect(0.0, 0.0, float(cube.width()), float(cube.height()))
        x, y, _, _ = sample_point(
            item.name, rect,
            azimuth=gl._camera.azimuth,
            elevation=gl._camera.elevation,
        )
        from PyQt6.QtTest import QTest
        QTest.mouseClick(
            cube, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(int(x), int(y)))
        qapp.processEvents()
        finish_named_view_animation(viewport)
        assert _close(
            view_direction(gl._camera.azimuth, gl._camera.elevation),
            item.view_direction,
        )
        assert _close(
            up_vector(gl._camera.azimuth, gl._camera.elevation),
            item.up,
        )
        snapped = (gl._camera.azimuth, gl._camera.elevation)
        QTest.mouseClick(
            cube, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
            QPoint(1, 1))
        qapp.processEvents()
        assert (gl._camera.azimuth, gl._camera.elevation) == snapped

    def test_overlay_claims_the_cube_and_a_future_triad(self, viewport):
        overlay = viewport.findChild(QWidget, 'viewportOverlay')
        cube = overlay.tool('viewCube')
        assert cube is not None
        assert overlay.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert cube.focusPolicy() == Qt.FocusPolicy.NoFocus
        assert 'keyPressEvent' not in type(overlay).__dict__
        centre = cube.geometry().center()
        assert overlay.claims(centre.x(), centre.y()) is True
        triad = QWidget()
        triad.setObjectName('futureTriad')
        overlay.add_tool(
            triad, anchor='top-left', width=40, height=40, margin=12)
        triad_box = triad.geometry()
        cube_box = cube.geometry()
        assert overlay.tool('futureTriad') is triad
        assert overlay.claims(triad_box.center().x(),
                              triad_box.center().y()) is True
        assert overlay.claims(cube_box.center().x(),
                              cube_box.center().y()) is True
        assert overlay.claims(1.0, 1.0) is False
        assert not triad_box.intersects(cube_box)

    def test_fit_keeps_the_snapped_orientation(self, viewport):
        gl = _MockGL()
        viewport._gl_widget = gl
        assert viewport._snap_viewcube('right') is True
        finish_named_view_animation(viewport)
        azimuth = gl._camera.azimuth
        elevation = gl._camera.elevation

        def hostile():
            gl._camera.azimuth = 5.0
            gl._camera.elevation = -40.0
            gl._camera.distance = 1.7
            gl._camera.target = [4.0, 5.0, 6.0]
            return True

        gl.fit_scene = hostile
        assert viewport.fit_view() is True
        assert gl._camera.azimuth == azimuth
        assert gl._camera.elevation == elevation
        assert gl._camera.distance == 1.7
        assert [float(v) for v in gl._camera.target] == [4.0, 5.0, 6.0]

    def test_home_still_restores_after_a_cube_snap(self, viewport):
        gl = _MockGL()
        viewport._gl_widget = gl
        assert viewport.remember_home_pose() is True
        home = read_pose(gl._camera)
        from kenforma.ui.viewcube import NAMED_VIEWS

        assert viewport._snap_viewcube('front') is True
        finish_named_view_animation(viewport)
        assert gl._camera.elevation == pytest.approx(0.0)
        assert gl._camera.azimuth == pytest.approx(NAMED_VIEWS['front'][0])
        assert viewport.go_home() is True
        assert read_pose(gl._camera) == home
        assert write_pose(gl._camera, home) is True
