"""
Sketch right-click px/m must use GL-local pixels.

Face hover writes viewport (widget-parent) coordinates to
``_last_hover_pos`` for the HUD. The old scale path read that field,
so a right-click used a huge pick radius and snapped to the nearest
point. Display-marked; listed in QUICK_XVFB_EXTRA.
"""

from __future__ import annotations

import math

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, Qt          # noqa: E402
from PyQt6.QtGui import QMouseEvent                           # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget             # noqa: E402

from kenforma.gpu.projection import project_world_qt          # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow         # noqa: E402
from kenforma.ui.sketch_constraint import (                   # noqa: E402
    OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_dimension_infer import (              # noqa: E402
    px_per_m_from_steps,
)
from kenforma.ui.sketch_draw import uv_at_pixel, world_from_uv  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard     # noqa: E402

pytestmark = pytest.mark.display


SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name="A")
    B = sk.point(40.0 * mm, 0.0 * mm, name="B")
    L1 = sk.line(A, B, name="L1")
    return sk
'''

# Offset so mapTo(viewport, gl_local) is not the GL-local pixel.
_GL_X = 80
_GL_Y = 120
_GL_W = 800
_GL_H = 600


class _Camera:
    """Known zoom: look down −Z at the 40 mm line from 25 mm."""

    def __init__(self):
        self._pos = (0.020, 0.0, 0.025)
        self.target = (0.020, 0.0, 0.0)
        self.fov = 35.0

    def position(self):
        return self._pos


class _Pick:
    instance_index = 0
    face = 'Pad.top'
    instance_name = 'plate'


class _StubGL(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setGeometry(_GL_X, _GL_Y, _GL_W, _GL_H)
        self._camera = _Camera()
        self._pick = _Pick()

    def pick_face_at(self, mx, my):
        return self._pick

    def pick_edge_at(self, mx, my):
        return self._pick

    def set_hover_face(self, instance_idx, face=None):
        return face is not None

    def clear_hover_face(self):
        return True


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _mouse(kind, x, y, button=Qt.MouseButton.NoButton):
    pos = QPointF(float(x), float(y))
    buttons = (
        button if kind != QEvent.Type.MouseButtonRelease
        else Qt.MouseButton.NoButton)
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _xy(pos):
    return (float(pos.x()), float(pos.y()))


def _true_px_per_m(gl, frame, uv, x, y):
    camera = gl._camera
    width, height = float(gl.width()), float(gl.height())
    right = uv_at_pixel(
        float(x) + 1.0, float(y), width, height,
        camera.position(), camera.target, camera.fov, frame)
    down = uv_at_pixel(
        float(x), float(y) + 1.0, width, height,
        camera.position(), camera.target, camera.fov, frame)
    return px_per_m_from_steps(
        math.hypot(right[0] - uv[0], right[1] - uv[1]),
        math.hypot(down[0] - uv[0], down[1] - uv[1]))


def _sit(window):
    gl = _StubGL(window._viewport)
    gl.show()
    window._viewport._gl_widget = gl
    window._viewport._watch_for_context_menu(gl)
    window._editor.setText(SOURCE)
    window._viewport.set_sketch_plane(place_on_standard('xy'))
    assert window._viewport._last_gl_hover_pos is None
    placed = window._viewport.sketch_plane
    entities = overlay_entities(SOURCE, placed)
    window._viewport.set_overlay_lines(entities)
    assert placed is not None
    assert window._viewport.overlay_entities
    return gl, entities


def test_right_click_px_per_m_uses_gl_local_after_face_hover(qapp):
    """Face hover must not poison sketch scale; the line under the cursor wins."""
    with without_gl():
        window = KenformaMainWindow()
    try:
        window._run_now = lambda: None
        window._choose_from_menu = lambda *a, **k: None
        gl, entities = _sit(window)
        viewport = window._viewport
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine) and item.name == 'L1')
        point = next(
            item for item in entities
            if isinstance(item, OverlayPoint) and item.name == 'A')
        frame = viewport.sketch_plane.frame
        start = (float(line.start_uv[0]), float(line.start_uv[1]))
        end = (float(line.end_uv[0]), float(line.end_uv[1]))
        stroke = (
            start[0] + 0.30 * (end[0] - start[0]),
            start[1] + 0.30 * (end[1] - start[1]),
        )
        world = world_from_uv(frame, stroke[0], stroke[1])
        pixel = project_world_qt(
            world, float(gl.width()), float(gl.height()),
            gl._camera.position(), gl._camera.target, gl._camera.fov)
        assert pixel is not None
        click_x, click_y = float(pixel[0]), float(pixel[1])
        click_uv = viewport._uv_at_event(_mouse(
            QEvent.Type.MouseMove, click_x, click_y))
        assert click_uv is not None
        true_scale = _true_px_per_m(gl, frame, click_uv, click_x, click_y)
        assert true_scale > 5000.0
        span = math.hypot(end[0] - start[0], end[1] - start[1])
        assert 0.30 * span * true_scale > 6.0

        # Face hover at a corner: mapTo writes viewport coords that the
        # old ``_sketch_px_per_m`` would treat as GL-local.
        hover_x, hover_y = 8.0, 8.0
        viewport.hover_throttle.reset()
        viewport.eventFilter(
            gl, _mouse(QEvent.Type.MouseMove, hover_x, hover_y))
        mapped = viewport._map_hover_pos(gl, QPoint(int(hover_x), int(hover_y)))
        assert _xy(viewport._last_hover_pos) == _xy(mapped)
        assert _xy(mapped) != (hover_x, hover_y)

        press = _mouse(
            QEvent.Type.MouseButtonPress, click_x, click_y,
            Qt.MouseButton.RightButton)
        release = _mouse(
            QEvent.Type.MouseButtonRelease, click_x, click_y,
            Qt.MouseButton.RightButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.eventFilter(gl, release) is True

        measured = viewport._sketch_px_per_m(viewport.last_menu_uv)
        assert abs(measured - true_scale) / true_scale <= 0.05
        hit = viewport.last_menu_overlay
        assert isinstance(hit, OverlayLine)
        assert hit.name == 'L1'
        assert viewport.last_menu_hit_kind == 'line'
        assert hit is not point
    finally:
        closing(window, destroy=True)
