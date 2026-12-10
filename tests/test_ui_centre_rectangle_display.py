"""
Centre rectangle on a window.

Display-marked so hardware quick's xvfb step runs the toolbar action.
Does not import KenformaGLViewport.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import (
    closing, hold_reusable_main_window, reset_main_window,
)

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt     # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent              # noqa: E402
from PyQt6.QtWidgets import QApplication                    # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_draw import (                       # noqa: E402
    TOOL_CENTERLINE, TOOL_CENTER_RECTANGLE, TOOL_LINE, TOOL_RECTANGLE,
)
from kenforma.ui.sketch_emit import apply_center_rectangle  # noqa: E402
from kenforma.ui.sketch_entity_feedback import (            # noqa: E402
    snap_indicator_kind,
)
from kenforma.ui.sketch_on_plane import place_on_standard   # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402

pytestmark = pytest.mark.display


BLANK = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')
'''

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

CENTRE_RECT_TIP = 'Click the centre, then a corner'
CENTRE_RECT_STATUS = (
    'Center rectangle: click the centre, then a corner. '
    'Type a length for a square. Esc cancels.'
)
CENTRE_RECT_REFUSAL = 'Click the centre, then a corner.'
LINE_STATUS = (
    'Line: click-click or drag. Type a length and Enter. '
    'Esc or double-click ends the chain.')
CENTERLINE_STATUS = (
    'Centerline: click-click or drag a construction line. '
    'Type a length and Enter. Esc or double-click ends the chain.')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _hold_shared_window(qapp, tmp_path_factory):
    global _SHARED_WINDOW
    with hold_reusable_main_window(
            settings_dir=tmp_path_factory.mktemp('kf')) as window:
        _SHARED_WINDOW = window
        yield
    _SHARED_WINDOW = None


_SHARED_WINDOW = None


def _isolate_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)

    def _settings(self):
        return store

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    return settings_file


def _window():
    window = _SHARED_WINDOW
    reset_main_window(window)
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


def _sit(window, source=BLANK):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    return _ensure_overlay(window._viewport)


def _key(key, mods=Qt.KeyboardModifier.NoModifier):
    return QKeyEvent(QEvent.Type.KeyPress, key, mods)


def _press_key(window, key, mods=Qt.KeyboardModifier.NoModifier, watched=None):
    target = window._viewport if watched is None else watched
    return window._viewport_key_filter.eventFilter(target, _key(key, mods))


def _line(source=LINE, name='L1'):
    placed = place_on_standard('xy')
    return next(
        item for item in overlay_entities(source, placed)
        if isinstance(item, OverlayLine) and item.name == name)


def _commit_via_window(window, stroke):
    before = window._editor.text()
    calls = []
    orig = window._editor.replace_spans

    def wrapped(*args, **kwargs):
        calls.append(1)
        return orig(*args, **kwargs)

    window._editor.replace_spans = wrapped
    try:
        window._on_sketch_drawn(stroke)
        assert len(calls) == 1
        assert window._editor.text() != before
        window._undo()
        assert window._editor.text() == before
    finally:
        window._editor.replace_spans = orig


def test_centre_rectangle_is_next_to_rectangle(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        by_key = dict(window._sketch_tool_actions)
        keys = [key for key, _action in window._sketch_tool_actions]
        assert keys.index('center_rectangle') == keys.index('rectangle') + 1
        assert by_key['center_rectangle'].text() == 'Draw Center Rec&tangle'
        assert by_key['center_rectangle'].toolTip() == CENTRE_RECT_TIP
        icon = by_key['center_rectangle'].icon()
        assert icon.isNull() is False
        assert icon.pixmap(20, 20).isNull() is False
        by_key['center_rectangle'].trigger()
        assert window._viewport.sketch_tool == 'center_rectangle'
        assert window._statusbar._msg_label.text() == CENTRE_RECT_STATUS
    finally:
        closing(window, destroy=True)


def test_a_centre_rectangle_writes_midpoint_sides(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        before = window._editor.text()
        placed = place_on_standard('xy')
        got = apply_center_rectangle(
            before, placed, (0.02, 0.01), (0.04, 0.03))
        assert getattr(got, 'text', None)
        window._editor.setText(got.text)
        assert [
            line for line in window._editor.text().splitlines()
            if 'sk.construction' in line
        ] == [
            '    CL1 = sk.construction(D1)',
            '    CL2 = sk.construction(D2)',
        ]
        assert [
            line for line in window._editor.text().splitlines()
            if 'sk.midpoint' in line
        ] == [
            '    sk.constrain(sk.midpoint(A, CL1))',
        ]
        window._editor.setText(before)
        assert [
            line for line in window._editor.text().splitlines()
            if 'sk.construction' in line] == []
    finally:
        closing(window, destroy=True)


def test_one_undo_restores_the_pre_commit_source(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        session = window._viewport._draw_session
        assert session.press((0.02, 0.01), (10.0, 10.0)) is None
        assert session.release((0.02, 0.01), (10.0, 10.0)) is None
        session.move((0.04, 0.03), (40.0, 40.0))
        stroke = session.release((0.04, 0.03), (40.0, 40.0))
        assert stroke is not None and stroke.kind == 'center_rectangle'
        _commit_via_window(window, stroke)
    finally:
        closing(window, destroy=True)


def test_typed_file_unit_length_commits_through_enter(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert session.length_stage is True
        assert _press_key(window, Qt.Key.Key_2) is True
        assert _press_key(window, Qt.Key.Key_0) is True
        before = window._editor.text()
        assert _press_key(window, Qt.Key.Key_Return) is True
        written = window._editor.text().splitlines()
        assert [
            line for line in written if "name='A'" in line and 'sk.point' in line
        ] == ["    A = sk.point(0.0 * mm, 0.0 * mm, name='A')"]
        assert [
            line for line in written if "name='D'" in line and 'sk.point' in line
        ] == ["    D = sk.point(10.0 * mm, 10.0 * mm, name='D')"]
        assert window._editor.text() != before
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_draw_tool_keeps_the_cross_and_locks_a_snap(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window, LINE)
        viewport = window._viewport
        line = _line()
        viewport.set_overlay_lines((line,))
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert snap_indicator_kind(overlay.snap_lock) == 'point'
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_tool_change_and_sketch_exit_clear_the_draft(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window)
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        session.move((0.02, 0.01), (20.0, 10.0))
        window._viewport._show_sketch_draft(session.draft)
        assert session.draft is not None
        assert overlay.draft is not None
        window._set_sketch_tool(TOOL_RECTANGLE)
        assert session.draft is None
        assert overlay.draft is None
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        session.move((0.02, 0.01), (20.0, 10.0))
        window._viewport._show_sketch_draft(session.draft)
        window._clear_sketch_on_plane()
        session = window._viewport._draw_session
        assert session is None or session.draft is None
        assert overlay.draft is None
    finally:
        closing(window, destroy=True)


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def test_typed_digits_clear_on_mouse_commit(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert _press_key(window, Qt.Key.Key_2) is True
        assert _press_key(window, Qt.Key.Key_0) is True
        assert window._shape_length_buf == '20'
        stroke = session.release((0.02, 0.01), (40.0, 20.0))
        assert stroke is not None and stroke.kind == 'center_rectangle'
        window._on_sketch_drawn(stroke)
        assert window._shape_length_buf == ''
        assert window._shape_length_mode is False
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert window._shape_commit_length() is False
        assert window._shape_length_buf == ''
    finally:
        closing(window, destroy=True)


def test_typed_file_unit_length_commits_a_line_through_enter(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_LINE)
        assert window._statusbar._msg_label.text() == LINE_STATUS
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert session.length_stage is True
        assert _press_key(window, Qt.Key.Key_2) is True
        assert _press_key(window, Qt.Key.Key_5) is True
        before = window._editor.text()
        assert _press_key(window, Qt.Key.Key_Return) is True
        written = window._editor.text().splitlines()
        assert [
            line for line in written if 'sk.line(' in line
        ] == ['    line = sk.line(A, B)']
        assert [
            line for line in written
            if "name='B'" in line and 'sk.point' in line
        ] == ["    B = sk.point(25.0 * mm, 0.0 * mm, name='B')"]
        assert window._editor.text() != before
        # Typed commit continues the chain; drop the pending start so
        # Undo hits the source edit, one step, like a finished stroke.
        assert session.end_chain() is True
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_typed_length_after_a_snapped_endpoint_click_writes_one_line(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window, LINE)
        viewport = window._viewport
        gl = viewport._gl_widget
        line = _line()
        viewport.set_overlay_lines((line,))
        viewport.set_sketch_snap(True)
        setter = getattr(viewport, 'set_sketch_plane_picking', None)
        if callable(setter):
            setter(False)
        window._set_sketch_tool(TOOL_CENTERLINE)
        assert window._statusbar._msg_label.text() == CENTERLINE_STATUS
        window._set_sketch_tool(TOOL_LINE)
        assert window._statusbar._msg_label.text() == LINE_STATUS
        viewport._uv_at_event = lambda _event: line.start_uv
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(20.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        release = _mouse(
            QEvent.Type.MouseButtonRelease, QPointF(20.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.eventFilter(gl, release) is True
        session = viewport._draw_session
        assert session.length_stage is True
        assert viewport._snap_end_target is not None
        before = window._editor.text()
        assert before.count('sk.line(') == 1
        assert _press_key(window, Qt.Key.Key_2) is True
        assert _press_key(window, Qt.Key.Key_5) is True
        assert _press_key(window, Qt.Key.Key_Return) is True
        status = window._statusbar._msg_label.text()
        assert 'That stroke has no length' not in status
        written = window._editor.text()
        assert written != before
        assert written.count('sk.line(') == 2
        assert [
            line for line in written.splitlines()
            if "name='C'" in line and 'sk.point' in line
        ] == ["    C = sk.point(25.0 * mm, 0.0 * mm, name='C')"]
        assert [
            line for line in written.splitlines() if 'sk.line(' in line
        ][-1] == '    line = sk.line(A, C)'
        assert abs(session._line_start[0] - 0.025) < 1e-12
        assert abs(session._line_start[1] - 0.0) < 1e-12
        assert _press_key(window, Qt.Key.Key_2) is True
        assert _press_key(window, Qt.Key.Key_5) is True
        assert _press_key(window, Qt.Key.Key_Return) is True
        again = window._editor.text()
        assert 'That stroke has no length' not in window._statusbar._msg_label.text()
        assert again.count('sk.line(') == 3
        assert abs(session._line_start[0] - 0.050) < 1e-12
        assert abs(session._line_start[1] - 0.0) < 1e-12
    finally:
        closing(window, destroy=True)


def test_centre_rectangle_click_to_place_through_the_event_filter(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._set_sketch_tool(TOOL_CENTER_RECTANGLE)
        viewport.set_sketch_snap(False)
        viewport.set_sketch_plane_picking(False)
        viewport._snap_uv = lambda uv, skip=False, start_uv=None: (uv, None)
        current = [(0.0, 0.0)]
        viewport._uv_at_event = lambda _event: current[0]
        strokes = []
        viewport.sketchDrawn.connect(strokes.append)
        before = window._editor.text()
        calls = []
        orig = window._editor.replace_spans

        def wrapped(*args, **kwargs):
            calls.append(1)
            return orig(*args, **kwargs)

        window._editor.replace_spans = wrapped
        try:
            press = _mouse(
                QEvent.Type.MouseButtonPress, QPointF(20.0, 80.0),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
            release = _mouse(
                QEvent.Type.MouseButtonRelease, QPointF(20.0, 80.0),
                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
            assert viewport.eventFilter(gl, press) is True
            assert viewport.eventFilter(gl, release) is True
            current[0] = (0.02, 0.01)
            press2 = _mouse(
                QEvent.Type.MouseButtonPress, QPointF(80.0, 80.0),
                Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
            release2 = _mouse(
                QEvent.Type.MouseButtonRelease, QPointF(80.0, 80.0),
                Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
            assert viewport.eventFilter(gl, press2) is True
            assert viewport.eventFilter(gl, release2) is True
            assert len(strokes) == 1
            assert strokes[0].kind == 'center_rectangle'
            assert len(calls) == 1
            assert window._editor.text() != before
            window._undo()
            assert window._editor.text() == before
        finally:
            window._editor.replace_spans = orig
    finally:
        closing(window, destroy=True)
