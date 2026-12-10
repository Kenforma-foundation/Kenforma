"""
Middle-drag orbits; plain left-drag does not. Alt+left-drag
orbits for a trackpad. Display tier.

Andrew's 2026-09-13 decision 3a: orbit moves to middle-drag (NX /
SolidWorks). Left-drag box-selects and is no
longer the orbit gesture. PR #333 found that the brief's assumption
"middle-button already means orbit" did not match what shipped, so
this pins the *new* default bind, not the old one.

#3283: the same middle-drag must reach the camera while a sketch
draw tool (auto, line, …) is active. ``_sketch_draw_event`` used to
consume every mouse move, so orbit ran 0 times inside a sketch.

The GL widget is stubbed the way ``tests/test_gpu_face_highlight.py``
stubs ``set_emphasis_colors``: the handlers are the real methods, the
camera is a recorder. A real ``QOpenGLWidget`` offscreen has no
context and is the wrong instrument for a Python bind.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt          # noqa: E402
from PyQt6.QtGui import QMouseEvent                           # noqa: E402

from kenforma.ui.gl.viewport import (                         # noqa: E402
    KenformaGLViewport, camera_drag_for,
)
from kenforma.ui.sketch_on_plane import place_on_standard     # noqa: E402
from kenforma.ui.viewport import KenformaViewport             # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    from PyQt6.QtWidgets import QApplication
    yield QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _release_stuck_modifier_keys(qapp):
    """Release modifier keys left down by an earlier test on this worker.

    The stub calls the handlers directly, so QApplication.keyboardModifiers()
    is whatever the last real input event on the worker left. A Ctrl+Z test
    earlier in the display step leaves Ctrl, Alt|Ctrl reads as Ctrl+left
    selection, and the Alt-drag pins record no orbit (main hw 44026484388).
    In the app a real press sets it before the handler runs.

    Do not stub kenforma.ui.gl.viewport._application_modifiers: that is
    the product path under test. Clear the stuck keys instead.
    """
    from PyQt6.QtTest import QTest
    from PyQt6.QtWidgets import QApplication, QWidget

    def _release():
        host = QApplication.focusWidget()
        sink = host if host is not None else QWidget()
        owned = host is None
        if owned:
            sink.show()
            qapp.processEvents()
        try:
            for key in (
                Qt.Key.Key_Control,
                Qt.Key.Key_Alt,
                Qt.Key.Key_Shift,
                Qt.Key.Key_Meta,
            ):
                QTest.keyRelease(sink, key)
            qapp.processEvents()
        finally:
            if owned:
                sink.hide()
                sink.deleteLater()
                qapp.processEvents()

    _release()
    yield
    _release()


class RecordingCamera:
    def __init__(self):
        self.orbits = []
        self.pans = []

    def orbit(self, daz, del_):
        self.orbits.append((daz, del_))

    def pan(self, dx, dy):
        self.pans.append((dx, dy))


class StubViewport:
    """Enough of the widget for the mouse handlers to run."""

    mousePressEvent = KenformaGLViewport.mousePressEvent
    mouseMoveEvent = KenformaGLViewport.mouseMoveEvent
    _drag_exceeds_click = KenformaGLViewport._drag_exceeds_click
    _show_box_band = KenformaGLViewport._show_box_band
    _ensure_box_band = KenformaGLViewport._ensure_box_band
    _CLICK_VS_DRAG_TOLERANCE_PX_SQ = (
        KenformaGLViewport._CLICK_VS_DRAG_TOLERANCE_PX_SQ)

    def __init__(self):
        self._camera = RecordingCamera()
        self._last_mouse = QPoint()
        self._mouse_btn = None
        self._press_pos = None
        self._box_current = None
        self._box_band = None
        self._overlay = None
        self.updates = 0

    def update(self):
        self.updates += 1


def mouse(kind, x, y, button, buttons=None, modifiers=None):
    pos = QPointF(float(x), float(y))
    if buttons is None:
        buttons = button if kind != QEvent.Type.MouseMove \
            else Qt.MouseButton.NoButton
    if modifiers is None:
        modifiers = Qt.KeyboardModifier.NoModifier
    return QMouseEvent(kind, pos, pos, button, buttons, modifiers)


def drag(stub, button, x0, y0, x1, y1, modifiers=None):
    stub.mousePressEvent(mouse(QEvent.Type.MouseButtonPress, x0, y0, button,
                               modifiers=modifiers))
    stub.mouseMoveEvent(mouse(QEvent.Type.MouseMove, x1, y1,
                              Qt.MouseButton.NoButton, button,
                              modifiers=modifiers))


# ── The table ─────────────────────────────────────────────────────────────────

def test_middle_drag_is_orbit():
    assert camera_drag_for(Qt.MouseButton.MiddleButton) == 'orbit'


def test_right_drag_is_pan():
    assert camera_drag_for(Qt.MouseButton.RightButton) == 'pan'


def test_left_drag_does_not_move_the_camera():
    """Box-select. Not orbit. Not pan."""
    assert camera_drag_for(Qt.MouseButton.LeftButton) is None


def test_alt_left_drag_is_orbit():
    """Trackpad orbit. Alt is free; middle-drag (decision 3a) stays."""
    assert camera_drag_for(
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.AltModifier) == 'orbit'


def test_ctrl_left_stays_selection_even_with_alt():
    """Ctrl+Left adds to / toggles selection. Alt does not override it."""
    ctrl = Qt.KeyboardModifier.ControlModifier
    assert camera_drag_for(Qt.MouseButton.LeftButton, ctrl) is None
    assert camera_drag_for(
        Qt.MouseButton.LeftButton,
        ctrl | Qt.KeyboardModifier.AltModifier) is None


def test_shift_alt_left_still_orbits():
    """Shift+scroll pans. Shift is not a left-drag selection chord."""
    assert camera_drag_for(
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.AltModifier | Qt.KeyboardModifier.ShiftModifier,
    ) == 'orbit'


def test_alt_does_not_retarget_middle_or_right():
    alt = Qt.KeyboardModifier.AltModifier
    assert camera_drag_for(Qt.MouseButton.MiddleButton, alt) == 'orbit'
    assert camera_drag_for(Qt.MouseButton.RightButton, alt) == 'pan'


# ── The handlers honour the table ─────────────────────────────────────────────

def test_a_middle_drag_orbits_the_camera(qapp):
    stub = StubViewport()
    drag(stub, Qt.MouseButton.MiddleButton, 100, 100, 140, 80)
    assert stub._camera.orbits
    assert stub._camera.pans == []


def test_a_left_drag_does_not_orbit(qapp):
    """The shipped bind this decision replaces."""
    stub = StubViewport()
    drag(stub, Qt.MouseButton.LeftButton, 100, 100, 140, 80)
    assert stub._camera.orbits == []
    assert stub._camera.pans == []


def test_a_right_drag_still_pans(qapp):
    stub = StubViewport()
    drag(stub, Qt.MouseButton.RightButton, 100, 100, 140, 80)
    assert stub._camera.pans
    assert stub._camera.orbits == []


def test_a_left_drag_does_not_repaint(qapp):
    """No camera motion, no frame. A wasted update would be the old
    orbit path still running and then discarding the result."""
    stub = StubViewport()
    drag(stub, Qt.MouseButton.LeftButton, 100, 100, 140, 80)
    assert stub.updates == 0


def test_a_middle_drag_repaints(qapp):
    stub = StubViewport()
    drag(stub, Qt.MouseButton.MiddleButton, 100, 100, 140, 80)
    assert stub.updates == 1


def test_an_alt_left_drag_orbits_the_camera(qapp):
    """The trackpad chord. Same camera path as middle-drag."""
    stub = StubViewport()
    drag(stub, Qt.MouseButton.LeftButton, 100, 100, 140, 80,
         modifiers=Qt.KeyboardModifier.AltModifier)
    assert stub._camera.orbits
    assert stub._camera.pans == []
    assert stub.updates == 1


def test_alt_lifted_mid_drag_keeps_orbiting(qapp):
    """The gesture is locked at press, so a dropped Alt does not
    turn the rest of the drag into a box-select."""
    stub = StubViewport()
    stub.mousePressEvent(mouse(
        QEvent.Type.MouseButtonPress, 100, 100,
        Qt.MouseButton.LeftButton,
        modifiers=Qt.KeyboardModifier.AltModifier))
    stub.mouseMoveEvent(mouse(
        QEvent.Type.MouseMove, 140, 80,
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton))
    assert stub._camera.orbits
    assert stub._camera.pans == []


def test_alt_after_a_plain_press_does_not_steal_the_drag(qapp):
    """Pressing Alt once a box-select has started leaves it a box-select."""
    stub = StubViewport()
    stub.mousePressEvent(mouse(
        QEvent.Type.MouseButtonPress, 100, 100, Qt.MouseButton.LeftButton))
    stub.mouseMoveEvent(mouse(
        QEvent.Type.MouseMove, 140, 80,
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
        modifiers=Qt.KeyboardModifier.AltModifier))
    assert stub._camera.orbits == []
    assert stub._camera.pans == []
    assert stub.updates == 0


def test_app_alt_orbits_when_the_event_dropped_the_flag(qapp, monkeypatch):
    """A menu bar can strip AltModifier off the mouse event."""
    from kenforma.ui.gl import viewport as viewport_mod

    monkeypatch.setattr(
        viewport_mod, '_application_modifiers',
        lambda: Qt.KeyboardModifier.AltModifier)
    stub = StubViewport()
    drag(stub, Qt.MouseButton.LeftButton, 100, 100, 140, 80)
    assert stub._camera.orbits
    assert stub._camera.pans == []


# ── #3283: sketch draw mode must not swallow middle-drag orbit ────────────────

def _sitting_draw(tool='auto'):
    """A viewport in sketch edit with a draw tool, GL stub attached."""
    viewport = KenformaViewport()
    stub = StubViewport()
    viewport._gl_widget = stub
    placed = place_on_standard('xy')
    assert getattr(placed, 'kind', None) == 'plane'
    viewport.set_sketch_plane(placed)
    viewport.set_sketch_tool(tool)
    viewport.set_sketch_draw_mode(True)
    assert viewport.sketch_draw_mode is True
    assert viewport.sketch_tool == tool
    return viewport, stub


def _drive_if_free(viewport, stub, event):
    """Qt delivers the event to the GL widget only when the filter lets go."""
    taken = viewport.eventFilter(stub, event)
    if not taken:
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            stub.mousePressEvent(event)
        elif kind == QEvent.Type.MouseMove:
            stub.mouseMoveEvent(event)
    return taken


@pytest.mark.parametrize('tool', ['auto', 'line', 'circle'])
def test_middle_drag_orbits_while_a_draw_tool_is_active(qapp, tool):
    """#3283: sketch draw mode + middle-drag calls camera orbit.

    Fails on main: ``_sketch_draw_event`` returned True on every move,
    so the GL widget never saw the drag and orbit ran 0 times.
    """
    viewport = None
    try:
        viewport, stub = _sitting_draw(tool)
        press = mouse(
            QEvent.Type.MouseButtonPress, 100, 100,
            Qt.MouseButton.MiddleButton)
        move = mouse(
            QEvent.Type.MouseMove, 140, 80,
            Qt.MouseButton.NoButton, Qt.MouseButton.MiddleButton)
        assert _drive_if_free(viewport, stub, press) is False
        assert _drive_if_free(viewport, stub, move) is False
        assert stub._camera.orbits
        assert stub._camera.pans == []
    finally:
        if viewport is not None:
            viewport.close()


def test_left_drag_still_draws_while_auto_is_active(qapp):
    """Left-button draw is unchanged: the filter still consumes it."""
    viewport = None
    try:
        viewport, stub = _sitting_draw('auto')
        press = mouse(
            QEvent.Type.MouseButtonPress, 100, 100,
            Qt.MouseButton.LeftButton)
        move = mouse(
            QEvent.Type.MouseMove, 140, 80,
            Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
        assert _drive_if_free(viewport, stub, press) is True
        assert _drive_if_free(viewport, stub, move) is True
        assert stub._camera.orbits == []
        assert stub._camera.pans == []
    finally:
        if viewport is not None:
            viewport.close()
