"""
H/V snap toolbar toggle stays in sync with the S key.

QT_QPA_PLATFORM=offscreen. Stubbed GL — this file does not construct
``KenformaGLViewport``. Hardware quick's xvfb step collects it via
``quick_xvfb_files`` because it is display-marked.
"""

from __future__ import annotations

import math
from types import SimpleNamespace

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt      # noqa: E402
from PyQt6.QtGui import QMouseEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.gpu.projection import project_world_qt         # noqa: E402
from kenforma.ui.gl.viewport import KenformaGLViewport       # noqa: F401, E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_draw import TOOL_LINE, world_from_uv  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard    # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from kenforma.ui import sketch_snap as sketch_snap_mod       # noqa: E402
from kenforma.ui.sketch_overlay import (                     # noqa: E402
    _SKETCH_RGBA, hv_inference_glyph_offset,
)
from kenforma.ui.sketch_snap import (                        # noqa: E402
    SNAP_HIT_PX, SNAP_OFF_CHIP, SNAP_OFF_STATUS, SKETCH_SNAP_SETTING,
)

pytestmark = pytest.mark.display


SOURCE = '''\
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


def _window():
    window = KenformaMainWindow()
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    window._refresh_overlay_lines = lambda: None
    viewport = window._viewport
    viewport.note_dof_stroke = lambda: None
    viewport.note_dof_constraint = lambda: None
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


def _sit(window):
    window._editor.setText(SOURCE)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)
    window._viewport.set_overlay_lines(())
    return place_on_standard('xy')


def _press_s(window):
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent

    filt = window._viewport_key_filter
    press = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_S,
        Qt.KeyboardModifier.NoModifier)
    assert filt.eventFilter(window._viewport, press) is True


def test_hv_glyph_sets_and_clears(qapp):
    overlay = SketchOverlay()
    overlay.set_hv_inference('horizontal')
    assert overlay.hv_inference == 'H'
    overlay.set_hv_inference('vertical')
    assert overlay.hv_inference == 'V'
    overlay.clear_draft()
    assert overlay.hv_inference == ''


def test_inference_token_is_not_underconstrained_teal():
    assert _SKETCH_RGBA['inference'] != _SKETCH_RGBA['underconstrained']
    assert _SKETCH_RGBA['inference'] != _SKETCH_RGBA['active']
    dx, _dy = hv_inference_glyph_offset(620.0, 627.0)
    assert dx < 0.0


def test_toolbar_snap_and_s_key_stay_in_sync(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    with without_gl():
        window = _window()
        try:
            _sit(window)
            action = window._sketch_snap_action
            assert action.text() == '&Snap (S)'
            assert action.isCheckable() is True
            assert action.isChecked() is True
            assert window._viewport.sketch_snap is True
            tip = action.toolTip()
            assert '(S)' in tip
            assert 'horizontal' in tip.lower() or 'vertical' in tip.lower()

            action.trigger()
            assert action.isChecked() is False
            assert window._viewport.sketch_snap is False
            stored = window._settings().value(SKETCH_SNAP_SETTING)
            assert stored in (False, 'false')
            assert window._statusbar._msg_label.text() == SNAP_OFF_STATUS
            overlay = _ensure_overlay(window._viewport)
            assert overlay.snap_off is True
            window._statusbar.show_message('OK')
            assert overlay.snap_off is True
            assert overlay.snap_off and SNAP_OFF_CHIP == 'Snap off'

            _press_s(window)
            assert action.isChecked() is True
            assert window._viewport.sketch_snap is True
            stored = window._settings().value(SKETCH_SNAP_SETTING)
            assert stored in (True, 'true')

            _press_s(window)
            assert action.isChecked() is False
            assert window._viewport.sketch_snap is False
            assert window._statusbar._msg_label.text() == SNAP_OFF_STATUS
        finally:
            closing(window, destroy=True)


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton,
           mods=Qt.KeyboardModifier.NoModifier):
    return QMouseEvent(kind, pos, pos, button, buttons, mods)


def test_line_tool_event_filter_writes_horizontal_ctrl_writes_none(
        qapp, tmp_path, monkeypatch):
    """Press / ~2° move / release through the real viewport.eventFilter.

    Calls ``viewport.eventFilter`` directly (not ``QApplication.sendEvent``);
    the filter under test is the same one Qt would invoke.

    Freezes ``check_snap_link``'s ``perf_counter`` so the 200 ms budget
    cannot go pending on a loaded runner (#3073).
    """
    _isolate_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(
        sketch_snap_mod, 'time',
        SimpleNamespace(perf_counter=lambda: 0.0))
    with without_gl():
        window = _window()
        try:
            _sit(window)
            viewport = window._viewport
            overlay = _ensure_overlay(viewport)
            gl = viewport._gl_widget
            window._set_sketch_tool(TOOL_LINE)
            assert viewport.sketch_draw_mode is True
            assert viewport.sketch_tool == TOOL_LINE
            viewport.set_sketch_snap(True)
            viewport.set_sketch_plane_picking(False)

            start = (0.010, 0.020)
            length = 0.020
            off = math.radians(2.0)
            move_uv = (
                start[0] + length * math.cos(off),
                start[1] + length * math.sin(off),
            )
            current = [start]
            viewport._uv_at_event = lambda _event: current[0]
            press_pos = QPointF(20.0, 80.0)
            move_pos = QPointF(80.0, 80.0)

            def _gesture(mods):
                current[0] = start
                press = _mouse(
                    QEvent.Type.MouseButtonPress, press_pos,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton,
                    mods)
                assert viewport.eventFilter(gl, press) is True
                current[0] = move_uv
                move = _mouse(
                    QEvent.Type.MouseMove, move_pos,
                    Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton,
                    mods)
                assert viewport.eventFilter(gl, move) is True
                inference = overlay.hv_inference
                release = _mouse(
                    QEvent.Type.MouseButtonRelease, move_pos,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton,
                    mods)
                assert viewport.eventFilter(gl, release) is True
                return inference

            before = window._editor.text()
            during = _gesture(Qt.KeyboardModifier.NoModifier)
            assert during == 'H'
            assert overlay.hv_inference == ''
            text = window._editor.text()
            assert text != before
            assert 'sk.constrain(sk.horizontal(line))' in text

            window._editor.setText(before)
            during_ctrl = _gesture(Qt.KeyboardModifier.ControlModifier)
            assert during_ctrl == ''
            ctrl_text = window._editor.text()
            assert 'sk.constrain(sk.horizontal' not in ctrl_text
            assert 'sk.constrain(sk.vertical' not in ctrl_text
        finally:
            closing(window, destroy=True)


_SCALE_W = 800
_SCALE_H = 600
_SCALE_Z = 0.317
_SCALE_TARGET = 0.050


class _ScaleCamera:
    """Look-down XY camera pinned at about 6000 px/m on 800×600."""

    def __init__(self):
        self._pos = (_SCALE_TARGET, 0.0, _SCALE_Z)
        self.target = (_SCALE_TARGET, 0.0, 0.0)
        self.fov = 35.0

    def position(self):
        return self._pos


class _ScaleGL(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(_SCALE_W, _SCALE_H)
        self._camera = _ScaleCamera()
        self._part = None

    def load_part(self, part, *, keep_camera: bool = False):
        del keep_camera
        self._part = part
        return False

    def load_assembly(self, assembly, *, keep_camera: bool = False):
        del assembly, keep_camera
        return False


class _TextRecorder:
    def __init__(self):
        self.texts = []

    def setPen(self, *args):
        return None

    def drawText(self, *args):
        if args:
            self.texts.append(args[-1])

    def fontMetrics(self):
        class _M:
            def horizontalAdvance(self, text):
                return 8 * len(str(text))

            def ascent(self):
                return 10

            def height(self):
                return 14

        return _M()


def _attach_scale_gl(window):
    gl = _ScaleGL(window._viewport)
    overlay = SketchOverlay()
    overlay.set_camera(gl._camera)
    gl._overlay = overlay
    viewport = window._viewport
    viewport._gl_widget = gl
    viewport._get_or_create_gl = lambda: gl
    overlay._host_viewport = viewport
    return gl, overlay


def _pixel_of(gl, frame, uv):
    world = world_from_uv(frame, float(uv[0]), float(uv[1]))
    pixel = project_world_qt(
        world, float(gl.width()), float(gl.height()),
        gl._camera.position(), gl._camera.target, gl._camera.fov)
    assert pixel is not None
    return QPointF(float(pixel[0]), float(pixel[1]))


def _chip_texts(overlay):
    rec = _TextRecorder()
    overlay._draw_snap_off(rec)
    return rec.texts


def test_event_filter_screen_band_at_6000_px_per_m(
        qapp, tmp_path, monkeypatch):
    """QA2 A1: real press/move/release at ~6000 px/m, no UV/snap stubs."""
    _isolate_settings(tmp_path, monkeypatch)
    monkeypatch.setattr(
        sketch_snap_mod, 'time',
        SimpleNamespace(perf_counter=lambda: 0.0))
    with without_gl():
        window = _window()
        try:
            gl, overlay = _attach_scale_gl(window)
            _sit(window)
            gl._camera = _ScaleCamera()
            overlay.set_camera(gl._camera)
            viewport = window._viewport
            window._set_sketch_tool(TOOL_LINE)
            viewport.set_sketch_snap(True)
            viewport.set_sketch_plane_picking(False)
            frame = viewport.sketch_plane.frame
            start_uv = (0.0, 0.0)
            press_pos = _pixel_of(gl, frame, start_uv)
            scale = viewport._sketch_px_per_m(start_uv, press_pos)
            assert abs(scale - 6000.0) / 6000.0 <= 0.05
            assert scale > SNAP_HIT_PX

            def _stroke(end_uv):
                window._editor.setText(SOURCE)
                move_pos = _pixel_of(gl, frame, end_uv)
                press = _mouse(
                    QEvent.Type.MouseButtonPress, press_pos,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
                assert viewport.eventFilter(gl, press) is True
                move = _mouse(
                    QEvent.Type.MouseMove, move_pos,
                    Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
                assert viewport.eventFilter(gl, move) is True
                inference = overlay.hv_inference
                release = _mouse(
                    QEvent.Type.MouseButtonRelease, move_pos,
                    Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
                assert viewport.eventFilter(gl, release) is True
                return inference

            length = 0.100
            steep = (
                start_uv[0] + length,
                start_uv[1] + length * math.tan(math.radians(2.9)),
            )
            assert abs(steep[1]) * scale > SNAP_HIT_PX
            assert _stroke(steep) == ''
            assert 'sk.constrain(sk.horizontal' not in window._editor.text()

            inside = (start_uv[0] + length, start_uv[1] + 7.5 / scale)
            assert abs(inside[1]) * scale < SNAP_HIT_PX
            assert _stroke(inside) == 'H'
            assert 'sk.constrain(sk.horizontal' in window._editor.text()

            outside = (start_uv[0] + length, start_uv[1] + 8.5 / scale)
            assert abs(outside[1]) * scale > SNAP_HIT_PX
            assert _stroke(outside) == ''
            assert 'sk.constrain(sk.horizontal' not in window._editor.text()
        finally:
            closing(window, destroy=True)


def test_snap_off_chip_paints_while_sitting_survives_run_and_clears(
        qapp, tmp_path, monkeypatch):
    """QA2 A2: the Snap off chip is painted, not just the flag."""
    _isolate_settings(tmp_path, monkeypatch)
    with without_gl():
        window = KenformaMainWindow()
        window.resize(800, 600)
        try:
            window._run_timer.stop()
            recovery = getattr(window, '_recovery_timer', None)
            if recovery is not None:
                recovery.stop()
            gl, overlay = _attach_scale_gl(window)
            viewport = window._viewport

            assert overlay._active_frame is None
            overlay.set_snap_off(False)
            assert SNAP_OFF_CHIP not in _chip_texts(overlay)
            overlay._snap_off = None
            viewport.set_sketch_snap(False)
            assert SNAP_OFF_CHIP not in _chip_texts(overlay)

            window._editor.setText(SOURCE)
            window._run()
            result = getattr(window, '_mate_result', None)
            assert result is not None and result.success
            assert window._statusbar._msg_label.text() == 'OK'
            assert window._viewport.sketch_plane is None
            assert SNAP_OFF_CHIP not in _chip_texts(overlay)

            window._sketch_on_standard('xy')
            assert window._viewport.sketch_plane is not None
            gl._camera = _ScaleCamera()
            overlay = _ensure_overlay(viewport)
            overlay.set_camera(gl._camera)
            viewport.set_sketch_snap(False)
            assert overlay.snap_off is True
            assert overlay._active_frame is not None
            assert SNAP_OFF_CHIP in _chip_texts(overlay)

            window._run()
            result = getattr(window, '_mate_result', None)
            assert result is not None and result.success
            # Sitting Run used to print leftover OK (issue 3504). This
            # sketch is a free line: 4 leftover DOF, no constraints.
            assert window._statusbar._msg_label.text() == (
                '⚠ 4 degree(s) of freedom remaining — sketch is underconstrained')
            assert window._viewport.sketch_plane is not None
            overlay = _ensure_overlay(viewport)
            overlay.set_camera(gl._camera)
            assert overlay._active_frame is not None
            assert overlay.snap_off is True
            assert SNAP_OFF_CHIP in _chip_texts(overlay)

            _press_s(window)
            assert window._viewport.sketch_snap is True
            assert SNAP_OFF_CHIP not in _chip_texts(overlay)

            viewport.set_sketch_snap(False)
            assert SNAP_OFF_CHIP in _chip_texts(overlay)
            window._clear_sketch_on_plane()
            overlay = _ensure_overlay(viewport)
            assert overlay._active_frame is None
            assert SNAP_OFF_CHIP not in _chip_texts(overlay)
        finally:
            closing(window, destroy=True)
