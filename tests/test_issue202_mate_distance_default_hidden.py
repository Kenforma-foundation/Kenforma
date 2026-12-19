"""Regression tests for Issue #202: hide unselected mate_distance marks by default."""

from __future__ import annotations

import numpy as np
import pytest

from kenforma.ui.mate_overlay import MateDistanceMark


class _RecordingPainter:
    """Minimal QPainter stand-in capturing drawLine and drawText calls."""

    def __init__(self) -> None:
        self.lines: list[tuple[float, float, float, float]] = []
        self.texts: list[str] = []

    def setFont(self, _font) -> None: ...
    def setPen(self, _pen) -> None: ...

    def drawLine(self, x1, y1, x2, y2) -> None:
        self.lines.append((float(x1), float(y1), float(x2), float(y2)))

    def drawText(self, _x, _y, text) -> None:
        self.texts.append(str(text))


def _sample_marks() -> tuple[MateDistanceMark, MateDistanceMark]:
    unselected = MateDistanceMark(
        name="gap_unselected", label="10.0 mm",
        face_a="plate.+Z", face_b="block.-Z",
        point_a=(0.0, 0.0, 0.0), point_b=(0.0, 0.0, 0.010), selected=False,
    )
    selected = MateDistanceMark(
        name="gap_selected", label="25.0 mm",
        face_a="plate.+Z", face_b="cap.-Z",
        point_a=(0.02, 0.0, 0.0), point_b=(0.02, 0.0, 0.025), selected=True,
    )
    return unselected, selected


def _make_overlay():
    pytest.importorskip("PyQt6")
    from PyQt6.QtWidgets import QApplication
    from kenforma.ui.sketch_overlay import SketchOverlay

    app = QApplication.instance() or QApplication([])
    assert app is not None
    return SketchOverlay()


def test_fresh_sketch_overlay_hides_mate_distance_by_default() -> None:
    overlay = _make_overlay()
    try:
        assert overlay._mate_distance_visible is False
    finally:
        overlay.deleteLater()


def test_draw_mate_distances_default_selected_and_toggle() -> None:
    overlay = _make_overlay()
    try:
        unselected, selected = _sample_marks()
        mvp = np.eye(4, dtype=np.float64)

        # Default (_mate_distance_visible=False): unselected-only draws nothing.
        overlay.set_mate_distance_marks((unselected,))
        painter = _RecordingPainter()
        overlay._draw_mate_distances(painter, mvp, 400, 300)
        assert painter.texts == []
        assert painter.lines == []

        # Default (_mate_distance_visible=False): selected mark still draws.
        overlay.set_mate_distance_marks((unselected, selected))
        painter = _RecordingPainter()
        overlay._draw_mate_distances(painter, mvp, 400, 300)
        assert painter.texts == ["25.0 mm"]
        assert len(painter.lines) >= 1

        # Explicit toggle True: all marks (selected + unselected) draw.
        overlay.set_mate_distance_visible(True)
        assert overlay._mate_distance_visible is True
        painter = _RecordingPainter()
        overlay._draw_mate_distances(painter, mvp, 400, 300)
        assert painter.texts == ["10.0 mm", "25.0 mm"]

        # Toggle back False: returns to drawing only selected marks.
        overlay.set_mate_distance_visible(False)
        assert overlay._mate_distance_visible is False
        painter = _RecordingPainter()
        overlay._draw_mate_distances(painter, mvp, 400, 300)
        assert painter.texts == ["25.0 mm"]
    finally:
        overlay.deleteLater()


def test_offscreen_render_paints_only_when_selected_or_toggled() -> None:
    pytest.importorskip("PyQt6")
    from PyQt6.QtCore import Qt
    from PyQt6.QtGui import QPixmap

    class _Camera:
        def __init__(self) -> None:
            self._pos = np.array([0.4, 0.4, 0.6], dtype=np.float64)
            self.target = np.array([0.0, 0.0, 0.0], dtype=np.float64)
            self.fov = 45.0
            self.distance = 0.8

        def position(self):
            return self._pos

    def _render_bytes(ov) -> bytes:
        pm = QPixmap(ov.size())
        pm.fill(Qt.GlobalColor.transparent)
        ov.render(pm)
        img = pm.toImage()
        ptr = img.constBits()
        ptr.setsize(img.sizeInBytes())
        return bytes(ptr)

    overlay = _make_overlay()
    try:
        overlay.resize(320, 240)
        overlay.set_camera(_Camera())
        blank = _render_bytes(overlay)

        unselected, selected = _sample_marks()
        overlay.set_mate_distance_marks((unselected,))
        assert _render_bytes(overlay) == blank

        overlay.set_mate_distance_marks((selected,))
        assert _render_bytes(overlay) != blank

        overlay.set_mate_distance_marks((unselected,))
        overlay.set_mate_distance_visible(True)
        assert _render_bytes(overlay) != blank
    finally:
        overlay.deleteLater()
