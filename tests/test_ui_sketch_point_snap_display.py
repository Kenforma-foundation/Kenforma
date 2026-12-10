"""
Point-snap status-bar toggle and overlay cue, on a window.

Display-marked and listed in QUICK_XVFB_EXTRA so hardware quick's
xvfb step runs the button and the snap glyph. Does not import
KenformaGLViewport. Does not touch H/V snap (#3107).
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QSettings, Qt              # noqa: E402
from PyQt6.QtGui import QKeyEvent, QPainter                 # noqa: E402
from PyQt6.QtWidgets import QApplication, QToolButton       # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_draw import TOOL_LINE, TOOL_SELECT  # noqa: E402
from kenforma.ui.sketch_entity_feedback import (            # noqa: E402
    snap_indicator_anchor, snap_indicator_kind,
)
from kenforma.ui.sketch_on_plane import place_on_standard   # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402
from kenforma.ui.sketch_snap import (                       # noqa: E402
    KIND_CENTRE, KIND_ENDPOINT, KIND_MIDPOINT, SnapTarget,
)

pytestmark = pytest.mark.display


LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
'''

SNAP_TOOLTIP = (
    'Snap to endpoints, points, centres, the origin, midpoints '
    'and horizontal/vertical (S). '
    'Ctrl-click skips the snap for one click.'
)


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _isolate_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)

    def _settings(self):
        return store

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    return settings_file


def _make_window():
    window = KenformaMainWindow()
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    return window


def _ensure_overlay(viewport):
    overlay = viewport._sketch_overlay()
    if overlay is not None:
        return overlay
    overlay = SketchOverlay()
    gl = getattr(viewport, '_gl_widget', None)
    if gl is None:
        class _GL:
            pass
        gl = _GL()
        viewport._gl_widget = gl
    gl._overlay = overlay
    return overlay


def _sit(window, source=LINE):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    return _ensure_overlay(window._viewport)


def _line(source, name='L1'):
    placed = place_on_standard('xy')
    return next(
        item for item in overlay_entities(source, placed)
        if isinstance(item, OverlayLine) and item.name == name)


def _press_s(window):
    filt = window._viewport_key_filter
    press = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_S,
        Qt.KeyboardModifier.NoModifier)
    assert filt.eventFilter(window._viewport, press) is True


def _lock_kind(overlay):
    return snap_indicator_kind(getattr(overlay, 'snap_lock', None))


def test_snap_defaults_on_with_empty_store(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        assert window._sketch_snap_action.isChecked() is True
        assert window._viewport.sketch_snap is True
    finally:
        closing(window, destroy=True)


def test_status_bar_snap_button_and_s_key_stay_in_sync(
        qapp, tmp_path, monkeypatch):
    settings_file = _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        button = window.findChild(QToolButton, 'sketchSnapButton')
        assert button is not None
        assert button.isHidden() is True
        assert button.defaultAction() is window._sketch_snap_action
        assert button.text() == 'Snap (S)'
        assert window._sketch_snap_action.toolTip() == SNAP_TOOLTIP
        _sit(window)
        window._refresh_sketch_on_plane_actions()
        assert button.isHidden() is False
        assert window._sketch_snap_action.isChecked() is True
        assert button.isChecked() is True
        _press_s(window)
        assert window._sketch_snap_action.isChecked() is False
        assert button.isChecked() is False
        assert window._viewport.sketch_snap is False
        assert window._statusbar._msg_label.text() == 'Snap off (S)'
        overlay = _ensure_overlay(window._viewport)
        assert overlay.snap_off is True
        window._settings().sync()
        assert 'sketchSnap=false' in settings_file.read_text(encoding='utf-8')
        button.click()
        assert window._sketch_snap_action.isChecked() is True
        assert window._viewport.sketch_snap is True
        window._clear_sketch_on_plane()
        window._refresh_sketch_on_plane_actions()
        assert button.isHidden() is True
    finally:
        closing(window, destroy=True)


def test_snap_round_trips_off_through_the_store(qapp, tmp_path, monkeypatch):
    settings_file = _isolate_settings(tmp_path, monkeypatch)
    first = _make_window()
    try:
        _sit(first)
        first._toggle_sketch_snap(False)
        assert first._sketch_snap_action.isChecked() is False
        assert first._viewport.sketch_snap is False
        first._settings().sync()
        assert 'sketchSnap=false' in settings_file.read_text(encoding='utf-8')
    finally:
        closing(first, destroy=True)
    second = _make_window()
    try:
        assert second._sketch_snap_action.isChecked() is False
        assert second._viewport.sketch_snap is False
    finally:
        closing(second, destroy=True)


def test_menu_and_status_bar_share_the_snap_action(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        action = window._sketch_snap_action
        assert action.text() == '&Snap (S)'
        assert action.isCheckable() is True
        assert not action.icon().isNull()
        assert action.toolTip() == SNAP_TOOLTIP
        button = window._sketch_snap_button
        assert button.defaultAction() is action
        assert button.text() == 'Snap (S)'
        found = []
        for bar_action in window.menuBar().actions():
            menu = bar_action.menu()
            if menu is None:
                continue
            for child in menu.actions():
                submenu = child.menu()
                if submenu is None:
                    continue
                if action in submenu.actions():
                    found.append(submenu.title())
        assert found == ['Sketch on &Plane'], found
    finally:
        closing(window, destroy=True)


def test_plain_hover_does_not_lock_a_snap_glyph(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        overlay = _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._toggle_sketch_snap(False)
        viewport.apply_entity_hover_uv(line.start_uv)
        assert _lock_kind(overlay) == ''
        window._toggle_sketch_snap(True)
        window._set_sketch_tool(TOOL_SELECT)
        viewport.apply_entity_hover_uv(line.start_uv)
        assert _lock_kind(overlay) == ''
    finally:
        closing(window, destroy=True)


def test_snap_off_and_ctrl_leave_the_raw_uv(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        overlay = _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool(TOOL_LINE)
        window._toggle_sketch_snap(False)
        uv, target = viewport._snap_uv(line.start_uv)
        assert uv == line.start_uv
        assert target is None
        assert _lock_kind(overlay) == ''
        window._toggle_sketch_snap(True)
        uv, target = viewport._snap_uv(line.start_uv, skip=True)
        assert uv == line.start_uv
        assert target is None
        assert _lock_kind(overlay) == ''
    finally:
        closing(window, destroy=True)


def test_locked_endpoint_clears_on_off_exit_and_miss(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        overlay = _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool(TOOL_LINE)
        uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert target.kind == 'endpoint'
        assert _lock_kind(overlay) == 'point'
        viewport.set_sketch_snap(False)
        assert _lock_kind(overlay) == ''
        viewport.set_sketch_snap(True)
        uv, target = viewport._snap_uv(line.start_uv)
        assert _lock_kind(overlay) == 'point'
        uv, target = viewport._snap_uv((10.0, 10.0))
        assert target is None
        assert _lock_kind(overlay) == ''
        uv, target = viewport._snap_uv(line.start_uv)
        assert _lock_kind(overlay) == 'point'
        window._clear_sketch_on_plane()
        assert _lock_kind(overlay) == ''
    finally:
        closing(window, destroy=True)


def test_snap_glyph_clears_on_tool_leave_draw_off_and_select_release(
        qapp, tmp_path, monkeypatch):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    _isolate_settings(tmp_path, monkeypatch)
    window = _make_window()
    try:
        overlay = _sit(window)
        viewport = window._viewport
        line = _line(LINE)
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool(TOOL_LINE)

        def _lock():
            uv, target = viewport._snap_uv(line.start_uv)
            assert target is not None
            assert _lock_kind(overlay) == 'point'
            return target

        _lock()
        viewport.set_sketch_tool(TOOL_SELECT)
        assert _lock_kind(overlay) == ''

        _lock()
        gl = viewport._gl_widget
        viewport.eventFilter(gl, QEvent(QEvent.Type.Leave))
        assert _lock_kind(overlay) == ''

        _lock()
        viewport.set_sketch_draw_mode(False)
        assert _lock_kind(overlay) == ''
        viewport.set_sketch_draw_mode(True)

        _lock()
        viewport._endpoint_drag = (None, False, (0.0, 0.0))
        viewport._uv_at_event = lambda event: line.start_uv
        pos = QPointF(80.0, 80.0)
        release = QMouseEvent(
            QEvent.Type.MouseButtonRelease, pos, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, release)
        assert _lock_kind(overlay) == ''
    finally:
        closing(window, destroy=True)


class _RecordingPainter:
    """Stand-in that records glyph strokes from ``_paint_labels``."""

    RenderHint = QPainter.RenderHint
    last = None

    def __init__(self, *args, **kwargs):
        self.ellipses = []
        self.polygons = []
        type(self).last = self

    def setRenderHint(self, *args, **kwargs):
        return None

    def setPen(self, *args, **kwargs):
        return None

    def setBrush(self, *args, **kwargs):
        return None

    def setFont(self, *args, **kwargs):
        return None

    def drawEllipse(self, *args):
        self.ellipses.append(args)

    def drawPolygon(self, poly, *args, **kwargs):
        pts = []
        count = poly.count() if hasattr(poly, 'count') else len(poly)
        for i in range(count):
            p = poly.point(i) if hasattr(poly, 'point') else poly[i]
            pts.append((int(p.x()), int(p.y())))
        self.polygons.append(pts)

    def drawLine(self, *args, **kwargs):
        return None

    def drawPolyline(self, *args, **kwargs):
        return None

    def drawText(self, *args, **kwargs):
        return None

    def drawRect(self, *args, **kwargs):
        return None

    def fillRect(self, *args, **kwargs):
        return None

    def drawPath(self, *args, **kwargs):
        return None

    def save(self):
        return None

    def restore(self):
        return None

    def translate(self, *args, **kwargs):
        return None

    def rotate(self, *args, **kwargs):
        return None

    def scale(self, *args, **kwargs):
        return None

    def fontMetrics(self):
        class _M:
            def horizontalAdvance(self, _t):
                return 10

            def ascent(self):
                return 8

            def descent(self):
                return 4

            def height(self):
                return 12

        return _M()

    def end(self):
        return None

    def __getattr__(self, name):
        return lambda *args, **kwargs: None


class _PaintCamera:
    def __init__(self):
        import numpy as np
        self._pos = np.array([0.02, -0.12, 0.16], dtype=np.float64)
        self.target = np.array([0.02, 0.0, 0.0], dtype=np.float64)
        self.fov = 35.0
        self.distance = 0.22

    def position(self):
        return self._pos


def _expected_anchor(overlay, uv):
    import numpy as np

    from kenforma.ui.sketch_draw import world_from_uv
    from kenforma.ui.sketch_overlay import _build_projection, _project

    w, h = overlay.width(), overlay.height()
    mvp = _build_projection(overlay._camera, w, h)
    world = world_from_uv(overlay._active_frame, float(uv[0]), float(uv[1]))
    return snap_indicator_anchor(_project(np.array(world), mvp, w, h))


def _paint_locked(overlay, monkeypatch, lock):
    import kenforma.ui.sketch_overlay as overlay_mod

    overlay.set_snap_lock(lock)
    _RecordingPainter.last = None
    monkeypatch.setattr(overlay_mod, 'QPainter', _RecordingPainter)
    overlay._paint_labels(None)
    return _RecordingPainter.last


def test_draw_snap_indicator_paints_only_when_locked(
        qapp, tmp_path, monkeypatch):
    """QA2 A3 / #3122: the glyph paints iff ``_snap_lock`` is set."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.sketch_overlay import _build_projection

    overlay = SketchOverlay()
    overlay.resize(800, 600)
    overlay.set_camera(_PaintCamera())
    overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
    try:
        w, h = overlay.width(), overlay.height()
        mvp = _build_projection(overlay._camera, w, h)
        overlay.set_snap_lock(None)
        empty = _RecordingPainter()
        overlay._draw_snap_indicator(empty, mvp, w, h)
        assert empty.ellipses == []
        assert empty.polygons == []
        overlay.set_snap_lock(SnapTarget(kind=KIND_ENDPOINT, uv=(0.0, 0.0)))
        locked = _RecordingPainter()
        overlay._draw_snap_indicator(locked, mvp, w, h)
        assert locked.ellipses
        overlay.set_snap_lock(None)
        cleared = _RecordingPainter()
        overlay._draw_snap_indicator(cleared, mvp, w, h)
        assert cleared.ellipses == []
        assert cleared.polygons == []
    finally:
        overlay.deleteLater()


def test_paint_labels_draws_snap_glyphs_at_the_anchor(
        qapp, tmp_path, monkeypatch):
    overlay = SketchOverlay()
    overlay.resize(800, 600)
    overlay.set_camera(_PaintCamera())
    from kenforma.geometry.sketch_frame import sketch_plane_frame

    overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
    try:
        end = SnapTarget(kind=KIND_ENDPOINT, uv=(0.0, 0.0))
        rec = _paint_locked(overlay, monkeypatch, end)
        assert rec is not None
        anchor = _expected_anchor(overlay, end.uv)
        assert anchor is not None
        centres = [
            (int(args[0] + args[2] / 2), int(args[1] + args[3] / 2))
            for args in rec.ellipses if len(args) >= 4
        ]
        assert anchor in centres, (anchor, centres, rec.ellipses)

        mid = SnapTarget(kind=KIND_MIDPOINT, uv=(0.020, 0.0))
        rec = _paint_locked(overlay, monkeypatch, mid)
        assert rec is not None
        anchor = _expected_anchor(overlay, mid.uv)
        diamonds = []
        for pts in rec.polygons:
            if len(pts) != 4:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            diamonds.append((sum(xs) // len(xs), sum(ys) // len(ys)))
        assert anchor in diamonds, (anchor, diamonds, rec.polygons)

        centre = SnapTarget(kind=KIND_CENTRE, uv=(0.020, 0.015))
        rec = _paint_locked(overlay, monkeypatch, centre)
        assert rec is not None
        anchor = _expected_anchor(overlay, centre.uv)
        centres = [
            (int(args[0] + args[2] / 2), int(args[1] + args[3] / 2))
            for args in rec.ellipses if len(args) >= 4
        ]
        assert anchor in centres, (anchor, centres, rec.ellipses)
    finally:
        overlay.deleteLater()
