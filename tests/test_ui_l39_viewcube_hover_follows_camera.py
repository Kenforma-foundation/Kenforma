"""
tests/test_ui_l39_viewcube_hover_follows_camera.py
==================================================
The ViewCube's hover highlight follows the camera, not only the mouse.

``ViewCubeWidget`` highlights the region under the pointer, but it only
re-read that region on ``mouseMoveEvent``. When the camera turned with
the pointer resting on the cube (a cube click that snaps the view, a
numpad view, an orbit), the viewport repainted the cube in the new
orientation and the old region name stayed highlighted, somewhere the
pointer no longer was. The cube now keeps the last pointer position and
re-hits it for the orientation it is about to paint; leaving the cube
clears both. The click rule, the colours and the hit test are unchanged.

Offscreen. The cube is painted into a QImage through ``render`` only to
run ``paintEvent``; no pixel is read (no grab).

Behaviour mutant table:

=====  ==============================================  ==============================================
id     mutant                                          pin
=====  ==============================================  ==============================================
V1     paint does not re-hit (main)                    ``test_snap_moves_the_highlight``
V2     leave keeps the pointer position                ``test_leaving_clears_the_highlight_for_good``
V3     re-hit ignores the camera (home angles)          ``test_snap_moves_the_highlight``
=====  ==============================================  ==============================================
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                  # noqa: E402
from PyQt6.QtGui import QImage, QMouseEvent                   # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget             # noqa: E402

from kenforma.ui.viewcube import (                            # noqa: E402
    ScreenRect, ViewCubeWidget, hit_test, home_angles, sample_point,
    target_named,
)

SIZE = 120
RECT = ScreenRect(0.0, 0.0, float(SIZE), float(SIZE))


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def rig(qapp):
    az, el = home_angles()
    camera = SimpleNamespace(azimuth=az, elevation=el, view_up=None)
    host = QWidget()
    host._gl_widget = SimpleNamespace(_camera=camera)
    cube = ViewCubeWidget(host)
    cube.resize(SIZE, SIZE)
    yield cube, camera
    host.deleteLater()
    QApplication.processEvents()


def _move(cube, x, y):
    QApplication.sendEvent(cube, QMouseEvent(
        QEvent.Type.MouseMove, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier))


def _paint(cube):
    image = QImage(SIZE, SIZE, QImage.Format.Format_ARGB32)
    cube.render(image)


def _snap(camera, name):
    target = target_named(name)
    camera.azimuth, camera.elevation = target.azimuth, target.elevation


def test_snap_moves_the_highlight(rig):
    cube, camera = rig
    x, y, _, _ = sample_point('front_top_right', RECT,
                              azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    assert cube._hover == 'front_top_right'
    _snap(camera, 'front')
    under = hit_test(x, y, RECT, camera.azimuth, camera.elevation)
    assert under == 'front'
    _paint(cube)
    assert cube._hover == 'front'


def test_unmoved_camera_keeps_the_highlight(rig):
    cube, camera = rig
    x, y, _, _ = sample_point('top', RECT, azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    _paint(cube)
    assert cube._hover == 'top'


def test_leaving_clears_the_highlight_for_good(rig):
    cube, camera = rig
    x, y, _, _ = sample_point('top', RECT, azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    QApplication.sendEvent(cube, QEvent(QEvent.Type.Leave))
    assert cube._hover is None
    _snap(camera, 'front')
    _paint(cube)
    assert cube._hover is None
