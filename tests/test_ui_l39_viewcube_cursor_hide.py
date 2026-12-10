"""
tests/test_ui_l39_viewcube_cursor_hide.py
=========================================
L39 #64: the ViewCube cursor follows the camera too, and hiding or
disabling the cube forgets the pointer (QA2 #4057 FU1 / FU3, UI FU-1).

#4057 re-hits the resting pointer in ``paintEvent`` (``_sync_hover``),
so a snap moves the highlight. But on main ``_sync_hover`` left the
cursor alone: a snap that moved the cube out from under the pointer
cleared the highlight and kept a pointing hand until the next mouse
move. And ``hide()`` / ``setEnabled(False)`` without a Leave kept
``_hover_pos``, so a later paint re-highlighted the old spot. The
cursor now follows the highlight as ``mouseMoveEvent`` sets it (hand on
a hit, arrow off it), and hide / disable clear the hover. Colours, the
hit test and the click rule are unchanged; the hover label colour is
not touched (Lead ruled no style change).

Offscreen, a ViewCubeWidget on a QWidget host with a stub camera
(#4057's rig). Painted through ``render`` only to run ``paintEvent``;
no pixel is read.

Mutant table:

=====  ==========================================  ==============================
id     mutant                                      pin
=====  ==========================================  ==============================
C1     _sync_hover leaves the cursor (main)        ``test_snap_off_the_cube``
C2     cursor always a hand after a re-hit         ``test_snap_off_the_cube``
C3     no hideEvent clear (main)                   ``test_hide_forgets_the_pointer``
C4     no disable clear (main)                     ``test_disable_forgets_the_pointer``
=====  ==========================================  ==============================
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
HAND = Qt.CursorShape.PointingHandCursor
ARROW = Qt.CursorShape.ArrowCursor


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _make(show):
    az, el = home_angles()
    camera = SimpleNamespace(azimuth=az, elevation=el, view_up=None)
    host = QWidget()
    host._gl_widget = SimpleNamespace(_camera=camera)
    cube = ViewCubeWidget(host)
    cube.resize(SIZE, SIZE)
    host.resize(SIZE, SIZE)
    if show:
        host.show()
        QApplication.processEvents()
    return host, cube, camera


@pytest.fixture
def rig(qapp):
    host, cube, camera = _make(show=True)
    yield cube, camera
    host.deleteLater()
    QApplication.processEvents()


@pytest.fixture
def bare(qapp):
    """#4057's rig: the host is never shown, so a hide sends no Leave."""
    host, cube, camera = _make(show=False)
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


def _on_home_off_front():
    """A pixel on the cube at home angles and off it once snapped to Front."""
    home = home_angles()
    front = target_named('front')
    for y in range(SIZE):
        for x in range(SIZE):
            if (hit_test(x + 0.5, y + 0.5, RECT, *home) is not None
                    and hit_test(x + 0.5, y + 0.5, RECT,
                                 front.azimuth, front.elevation) is None):
                return x + 0.5, y + 0.5
    raise AssertionError('no pixel leaves the cube between home and Front')


def test_snap_off_the_cube(rig):
    cube, camera = rig
    x, y = _on_home_off_front()
    _move(cube, x, y)
    assert cube._hover is not None and cube.cursor().shape() == HAND
    _snap(camera, 'front')
    _paint(cube)
    assert cube._hover is None
    assert cube.cursor().shape() == ARROW


def test_snap_onto_another_face_keeps_the_hand(rig):
    cube, camera = rig
    x, y, _, _ = sample_point('front_top_right', RECT,
                              azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    _snap(camera, 'front')
    _paint(cube)
    assert cube._hover == 'front'
    assert cube.cursor().shape() == HAND


def test_hide_forgets_the_pointer(bare):
    cube, camera = bare
    x, y, _, _ = sample_point('top', RECT, azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    assert cube._hover == 'top'
    cube.hide()
    assert cube._hover is None and cube._hover_pos is None
    _snap(camera, 'front')
    _paint(cube)
    assert cube._hover is None


def test_disable_forgets_the_pointer(rig):
    cube, camera = rig
    x, y, _, _ = sample_point('top', RECT, azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    cube.setEnabled(False)
    assert cube._hover is None and cube._hover_pos is None
    _paint(cube)
    assert cube._hover is None
    cube.setEnabled(True)
    _move(cube, x, y)
    assert cube._hover == 'top' and cube.cursor().shape() == HAND


def test_move_and_leave_are_unchanged(rig):
    cube, camera = rig
    x, y, _, _ = sample_point('top', RECT, azimuth=camera.azimuth,
                              elevation=camera.elevation)
    _move(cube, x, y)
    assert cube._hover == 'top' and cube.cursor().shape() == HAND
    _move(cube, 0.5, 0.5)
    assert cube._hover is None and cube.cursor().shape() == ARROW
    QApplication.sendEvent(cube, QEvent(QEvent.Type.Leave))
    assert cube._hover is None and cube._hover_pos is None
