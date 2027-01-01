"""Wave 44 tests: Trackpad orbit (Ctrl/Alt + two-finger scroll) and View → Trackpad Orbit mode."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest

QtCore = pytest.importorskip('PyQt6.QtCore')
Qt = QtCore.Qt
QPoint = QtCore.QPoint

from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport, camera_drag_for

REPO_ROOT = Path(__file__).resolve().parent.parent


class _FakeDelta:
    def __init__(self, x: int, y: int) -> None:
        self._x = int(x)
        self._y = int(y)

    def x(self) -> int:
        return self._x

    def y(self) -> int:
        return self._y


class _FakeWheelEvent:
    def __init__(self, dx: int, dy: int, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        self._angle = _FakeDelta(dx, dy)
        self._pixel = _FakeDelta(0, 0)
        self._mods = modifiers

    def angleDelta(self):
        return self._angle

    def pixelDelta(self):
        return self._pixel

    def modifiers(self):
        return self._mods


class _FakeMouseEvent:
    def __init__(self, x: int, y: int, button, modifiers=Qt.KeyboardModifier.NoModifier) -> None:
        self._pos = QPoint(int(x), int(y))
        self._button = button
        self._mods = modifiers

    def pos(self):
        return self._pos

    def button(self):
        return self._button

    def modifiers(self):
        return self._mods


def _make_stub_viewport():
    vp = KenformaGLViewport.__new__(KenformaGLViewport)
    vp._camera = OrbitCamera()
    vp._mouse_btn = None
    vp._last_mouse = QPoint(0, 0)
    vp._camera_drag = None
    vp._press_pos = None
    vp._box_current = None
    vp._lasso_points = None
    vp._overlay = None
    vp._trackpad_right_drag_orbit = False
    vp.updates = 0
    vp.update = lambda: setattr(vp, 'updates', vp.updates + 1)
    vp._refresh_overlay = lambda: None
    vp._log_wheel_pose = lambda _dy: None
    vp._wheel_cursor_anchor = lambda _e: (None, None)
    return vp


@pytest.mark.parametrize(
    'modifier',
    [Qt.KeyboardModifier.ControlModifier, Qt.KeyboardModifier.AltModifier],
)
def test_ctrl_and_alt_wheel_orbit_camera_preserving_distance(modifier) -> None:
    vp = _make_stub_viewport()
    az0 = vp._camera.azimuth
    el0 = vp._camera.elevation
    dist0 = vp._camera.distance

    ev = _FakeWheelEvent(dx=40, dy=-20, modifiers=modifier)
    KenformaGLViewport.wheelEvent(vp, ev)

    assert vp._camera.azimuth == pytest.approx(az0 + 40 * 0.25)
    assert vp._camera.elevation == pytest.approx(el0 + (-20) * 0.25)
    assert vp._camera.distance == pytest.approx(dist0)
    assert vp.updates == 1


def test_ctrl_wheel_zero_delta_is_noop() -> None:
    vp = _make_stub_viewport()
    ev = _FakeWheelEvent(dx=0, dy=0, modifiers=Qt.KeyboardModifier.ControlModifier)
    KenformaGLViewport.wheelEvent(vp, ev)
    assert vp.updates == 0


def test_plain_wheel_still_zooms_and_shift_wheel_still_pans() -> None:
    vp = _make_stub_viewport()
    az0, el0, dist0 = vp._camera.azimuth, vp._camera.elevation, vp._camera.distance
    KenformaGLViewport.wheelEvent(vp, _FakeWheelEvent(dx=0, dy=120))
    assert vp._camera.distance < dist0
    assert vp._camera.azimuth == pytest.approx(az0)
    assert vp._camera.elevation == pytest.approx(el0)

    vp2 = _make_stub_viewport()
    tgt0 = np.array(vp2._camera.target, dtype=np.float64, copy=True)
    dist2 = vp2._camera.distance
    KenformaGLViewport.wheelEvent(
        vp2, _FakeWheelEvent(dx=30, dy=-15, modifiers=Qt.KeyboardModifier.ShiftModifier)
    )
    assert not np.allclose(vp2._camera.target, tgt0)
    assert vp2._camera.distance == pytest.approx(dist2)


def test_trackpad_right_drag_orbit_mode_toggle_and_shift_pan() -> None:
    # Default mode (False): RightButton drags pan.
    assert camera_drag_for(Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier) == 'pan'
    assert camera_drag_for(
        Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, right_drag_orbit=False
    ) == 'pan'

    # Enabled mode (True): RightButton orbits, Shift+RightButton pans.
    assert camera_drag_for(
        Qt.MouseButton.RightButton, Qt.KeyboardModifier.NoModifier, right_drag_orbit=True
    ) == 'orbit'
    assert camera_drag_for(
        Qt.MouseButton.RightButton, Qt.KeyboardModifier.ShiftModifier, right_drag_orbit=True
    ) == 'pan'

    # End-to-end mousePressEvent + mouseMoveEvent on stub viewport.
    vp = _make_stub_viewport()
    assert vp.trackpad_right_drag_orbit() is False
    vp.set_trackpad_right_drag_orbit(True)
    assert vp.trackpad_right_drag_orbit() is True

    az0, el0 = vp._camera.azimuth, vp._camera.elevation
    KenformaGLViewport.mousePressEvent(
        vp, _FakeMouseEvent(100, 100, Qt.MouseButton.RightButton)
    )
    KenformaGLViewport.mouseMoveEvent(
        vp, _FakeMouseEvent(120, 110, Qt.MouseButton.RightButton)
    )
    assert vp._camera.azimuth == pytest.approx(az0 + 20 * 0.4)
    assert vp._camera.elevation == pytest.approx(el0 + 10 * 0.4)

    # Shift + Right-drag pans instead of orbiting.
    tgt0 = np.array(vp._camera.target, dtype=np.float64, copy=True)
    az1, el1 = vp._camera.azimuth, vp._camera.elevation
    KenformaGLViewport.mousePressEvent(
        vp, _FakeMouseEvent(100, 100, Qt.MouseButton.RightButton, Qt.KeyboardModifier.ShiftModifier)
    )
    KenformaGLViewport.mouseMoveEvent(
        vp, _FakeMouseEvent(130, 120, Qt.MouseButton.RightButton, Qt.KeyboardModifier.ShiftModifier)
    )
    assert not np.allclose(vp._camera.target, tgt0)
    assert vp._camera.azimuth == pytest.approx(az1)
    assert vp._camera.elevation == pytest.approx(el1)


def test_mainwindow_view_menu_wires_trackpad_orbit_action() -> None:
    mw_path = REPO_ROOT / 'kenforma' / 'ui' / 'mainwindow.py'
    src = mw_path.read_text(encoding='utf-8')
    assert mw_path.stat().st_size < 650_000
    assert "QAction('Trackpad Orbit (Right-Drag)', self)" in src
    assert 'def _on_trackpad_orbit_toggled' in src
    tree = ast.parse(src)
    fn = next(
        n for n in ast.walk(tree)
        if isinstance(n, ast.FunctionDef) and n.name == '_on_trackpad_orbit_toggled'
    )
    body_src = ast.get_source_segment(src, fn) or ''
    assert 'set_trackpad_right_drag_orbit' in body_src
