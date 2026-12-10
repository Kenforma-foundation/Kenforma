"""
tests/test_ui_sketch_overlay_screen_pins_display.py
==================================================
#3037 display twin of ``test_ui_sketch_overlay_screen_pins``.

A real ``SketchOverlay`` widget lifts the sketch and strokes it.
The painted circle's screen centroid must land on the shader
projection of the hard-coded hole centre. Offscreen CI runs the
numpy pins in the sibling file; this file needs a widget, so it
carries the display marker. No skip, no xfail.
"""

from __future__ import annotations

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtWidgets import QApplication, QWidget  # noqa: E402

from kenforma.ui.sketch_overlay import (  # noqa: E402
    SketchOverlay, _build_projection,
)
from tests._ui_window import closing  # noqa: E402
from tests.test_ui_sketch_overlay_screen_pins import (  # noqa: E402
    FINGER_HOLE_WORLD, H, PIXEL_TOL, W, XY_HOLE_WORLD, YZ_HOLE_WORLD,
    _circle_part, _feat, _front_camera, _mug_part, _solid_screen,
)

pytestmark = pytest.mark.display


class _LineRecorder:
    """Test-only QPainter stand-in. A stroke is one ``drawLine``."""

    def __init__(self):
        self.strokes = []
        self._pen = None

    def setPen(self, pen):
        self._pen = pen

    def setBrush(self, *args):
        return None

    def setFont(self, *args):
        return None

    def setRenderHint(self, *args):
        return None

    def drawLine(self, *args):
        if len(args) == 4:
            x1, y1, x2, y2 = args
        elif len(args) == 2:
            a, b = args
            x1, y1 = a.x(), a.y()
            x2, y2 = b.x(), b.y()
        else:
            return
        self.strokes.append((float(x1), float(y1), float(x2), float(y2)))

    def drawPolyline(self, *args):
        return None

    def drawPolygon(self, *args):
        return None

    def drawEllipse(self, *args):
        return None

    def drawText(self, *args):
        return None

    def fontMetrics(self):
        class _M:
            def horizontalAdvance(self, _t):
                return 10

            def ascent(self):
                return 8

            def descent(self):
                return 4

        return _M()

    def end(self):
        return None


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _stroke_centroid(strokes):
    if not strokes:
        return None
    xs = []
    ys = []
    for x1, y1, x2, y2 in strokes:
        xs.extend((x1, x2))
        ys.extend((y1, y2))
    return (sum(xs) / len(xs), sum(ys) / len(ys))


def _paint_selected(qapp, part, sketch_name, camera):
    host = QWidget()
    overlay = SketchOverlay(host)
    overlay.set_camera(camera)
    overlay.load_part(part)
    overlay.resize(W, H)
    overlay.set_selected_sketches({sketch_name})
    qapp.processEvents()
    painter = _LineRecorder()
    overlay._draw_sketches(painter, _build_projection(camera, W, H), W, H)
    closing(host)
    return painter.strokes


def _assert_widget_matches_solid(qapp, part, sketch_name, solid_world, camera):
    strokes = _paint_selected(qapp, part, sketch_name, camera)
    assert strokes, f'{sketch_name}: overlay painted no strokes'
    painted = _stroke_centroid(strokes)
    solid = _solid_screen(solid_world, camera)
    assert painted is not None
    assert solid is not None
    dx = painted[0] - solid[0]
    dy = painted[1] - solid[1]
    assert abs(dx) <= PIXEL_TOL and abs(dy) <= PIXEL_TOL, (
        f'{sketch_name}: painted {painted} vs solid {solid} '
        f'(Δ={dx:.1f},{dy:.1f} px; tol {PIXEL_TOL})'
    )


def test_mug_finger_hole_widget_matches_hole_centre_in_front_view(qapp):
    part = _mug_part()
    assert _feat(part, 'finger_hole').name == 'finger_hole'
    _assert_widget_matches_solid(
        qapp, part, 'finger_hole', FINGER_HOLE_WORLD, _front_camera())


def test_xy_plane_widget_matches_solid_in_front_view(qapp):
    part = _circle_part('XY', 'xy_hole', 20.0, 10.0)
    camera = _front_camera(target=(0.0, 0.0, 0.0), distance=0.20)
    _assert_widget_matches_solid(
        qapp, part, 'xy_hole', XY_HOLE_WORLD, camera)


def test_yz_plane_widget_matches_solid_in_front_view(qapp):
    part = _circle_part('YZ', 'yz_hole', 20.0, 10.0)
    camera = _front_camera(target=(0.0, 0.0, 0.0), distance=0.20)
    _assert_widget_matches_solid(
        qapp, part, 'yz_hole', YZ_HOLE_WORLD, camera)
