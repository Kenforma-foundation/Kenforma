"""
Regular polygon and centre-point slot on a window.

Display-marked so hardware quick's xvfb step runs the toolbar actions
and a committed regular polygon. Does not import KenformaGLViewport.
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
from PyQt6.QtWidgets import QApplication, QLineEdit         # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.sketch_constraint import (                 # noqa: E402
    OverlayLine, overlay_entities,
)
from kenforma.ui.sketch_draw import (                       # noqa: E402
    TOOL_CENTER_SLOT, TOOL_REGULAR_POLYGON, TOOL_SLOT,
)
from kenforma.ui.sketch_emit import apply_regular_polygon   # noqa: E402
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


POLYGON_TIP = (
    'Click the centre, then a vertex (inscribed) or a side '
    '(circumscribed). Type 3–32 for sides; Tab toggles the circle'
)
CENTER_SLOT_TIP = (
    'Click the slot centre, then one end, then the half-width'
)
POLYGON_STATUS = (
    'Regular polygon: click the centre, then a vertex or side. '
    'Type 3–32 for sides. Tab toggles inscribed/circumscribed. '
    'Type . then a length and Enter for the radius. Esc cancels.'
)
CENTER_SLOT_STATUS = (
    'Centre-point slot: click the centre, then one end, then '
    'the half-width. Type a length and Enter. Esc cancels.'
)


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


def test_shape_tools_are_next_to_the_draw_tools(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        by_key = dict(window._sketch_tool_actions)
        keys = [key for key, _action in window._sketch_tool_actions]
        assert keys.index('regular_polygon') == keys.index('polygon') + 1
        assert keys.index('center_slot') == keys.index('slot') + 1
        assert by_key['regular_polygon'].text() == 'Draw Regular Pol&ygon'
        assert by_key['center_slot'].text() == 'Draw Centre-point Slo&t'
        assert by_key['regular_polygon'].toolTip() == POLYGON_TIP
        assert by_key['center_slot'].toolTip() == CENTER_SLOT_TIP
        for key in ('regular_polygon', 'center_slot'):
            icon = by_key[key].icon()
            assert icon.isNull() is False, key
            assert icon.pixmap(20, 20).isNull() is False, key
        by_key['regular_polygon'].trigger()
        assert window._viewport.sketch_tool == 'regular_polygon'
        assert window._statusbar._msg_label.text() == POLYGON_STATUS
        by_key['center_slot'].trigger()
        assert window._viewport.sketch_tool == 'center_slot'
        assert window._statusbar._msg_label.text() == CENTER_SLOT_STATUS
    finally:
        closing(window, destroy=True)


def test_a_regular_polygon_writes_construction_and_six_sides(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        before = window._editor.text()
        placed = place_on_standard('xy')
        got = apply_regular_polygon(
            before, placed, (0.0, 0.0), (0.02, 0.0), n=6, inscribed=True)
        assert getattr(got, 'text', None)
        window._editor.setText(got.text)
        construction = [
            line for line in window._editor.text().splitlines()
            if 'sk.construction' in line]
        assert construction == ['    CL1 = sk.construction(C1)']
        lines = [
            line for line in window._editor.text().splitlines()
            if line.startswith('    L') and 'sk.line(' in line]
        assert lines == [
            '    L1 = sk.line(B, C)',
            '    L2 = sk.line(C, D)',
            '    L3 = sk.line(D, E)',
            '    L4 = sk.line(E, F)',
            '    L5 = sk.line(F, G)',
            '    L6 = sk.line(G, B)',
        ]
        window._editor.setText(before)
        assert [
            line for line in window._editor.text().splitlines()
            if 'sk.construction' in line] == []
    finally:
        closing(window, destroy=True)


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


def test_one_undo_restores_the_pre_commit_source(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        assert session.press((0.0, 0.0), (10.0, 10.0)) is None
        assert session.release((0.0, 0.0), (10.0, 10.0)) is None
        session.move((0.02, 0.0), (40.0, 10.0))
        stroke = session.release((0.02, 0.0), (40.0, 10.0))
        assert stroke is not None and stroke.kind == 'regular_polygon'
        _commit_via_window(window, stroke)

        window._set_sketch_tool(TOOL_CENTER_SLOT)
        session = window._viewport._draw_session
        session.press((0.02, 0.0), (10.0, 10.0))
        session.release((0.02, 0.0), (10.0, 10.0))
        session.press((0.04, 0.0), (40.0, 10.0))
        session.release((0.04, 0.0), (40.0, 10.0))
        session.move((0.02, 0.01), (10.0, 40.0))
        stroke = session.release((0.02, 0.01), (10.0, 40.0))
        assert stroke is not None and stroke.kind == 'slot'
        _commit_via_window(window, stroke)
    finally:
        closing(window, destroy=True)


def test_main_row_digits_set_n_and_keypad_stays_viewcube(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    snaps = []
    window._snap_numpad_view = snaps.append
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        assert _press_key(window, Qt.Key.Key_8) is True
        assert session.n_sides == 8
        session.set_sides(6)
        assert _press_key(window, Qt.Key.Key_5) is True
        assert _press_key(window, Qt.Key.Key_7) is True
        assert session.n_sides == 7
        assert _press_key(window, Qt.Key.Key_5) is True
        assert _press_key(window, Qt.Key.Key_8) is True
        assert session.n_sides == 8
        assert _press_key(
            window, Qt.Key.Key_1, Qt.KeyboardModifier.KeypadModifier) is True
        assert session.n_sides == 8
        assert snaps == ['front']
        assert _press_key(window, Qt.Key.Key_Tab) is True
        assert session.inscribed is False
        window._viewport.set_smart_dimension(True)
        assert _press_key(window, Qt.Key.Key_5) is False
        assert session.n_sides == 8
        window._viewport.set_smart_dimension(False)
        window._set_sketch_tool(TOOL_SLOT)
        assert _press_key(window, Qt.Key.Key_5) is False
        assert _press_key(window, Qt.Key.Key_Tab) is False
        field = QLineEdit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        assert _press_key(window, Qt.Key.Key_4, watched=field) is False
        assert session.n_sides == 8
    finally:
        closing(window, destroy=True)


def test_typed_file_unit_length_commits_through_enter(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert _press_key(window, Qt.Key.Key_Period) is True
        assert _press_key(window, Qt.Key.Key_2) is True
        assert _press_key(window, Qt.Key.Key_0) is True
        assert session.n_sides == 6
        before = window._editor.text()
        assert _press_key(window, Qt.Key.Key_Return) is True
        written = window._editor.text().splitlines()
        assert [
            line for line in written if 'sk.circle' in line
        ] == ['    C1 = sk.circle(A, 20.0 * mm)']
        assert [
            line for line in written if 'sk.construction' in line
        ] == ['    CL1 = sk.construction(C1)']
        assert window._editor.text() != before
        window._undo()
        assert window._editor.text() == before

        window._set_sketch_tool(TOOL_CENTER_SLOT)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        session.press((0.03, 0.0), (20.0, 0.0))
        session.release((0.03, 0.0), (20.0, 0.0))
        assert _press_key(window, Qt.Key.Key_8) is True
        before = window._editor.text()
        assert _press_key(window, Qt.Key.Key_Return) is True
        arcs = [
            line for line in window._editor.text().splitlines()
            if 'sk.arc(' in line]
        assert len(arcs) == 2
        assert all('8.0 * mm' in line for line in arcs)
        window._undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_draw_tools_keep_the_cross_and_lock_a_snap(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window, LINE)
        viewport = window._viewport
        line = _line()
        viewport.set_overlay_lines((line,))
        for tool in (TOOL_REGULAR_POLYGON, TOOL_CENTER_SLOT):
            window._set_sketch_tool(tool)
            viewport._apply_entity_hover_cursor(None)
            assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
            _uv, target = viewport._snap_uv(line.start_uv)
            assert target is not None
            assert snap_indicator_kind(overlay.snap_lock) == 'point'
            assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_held_non_shape_key_passes_through(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        held = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Left,
            Qt.KeyboardModifier.NoModifier, '', True, 1)
        assert window._viewport_key_filter.eventFilter(
            window._viewport, held) is False
        held_digit = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_5,
            Qt.KeyboardModifier.NoModifier, '', True, 1)
        assert window._viewport_key_filter.eventFilter(
            window._viewport, held_digit) is True
        assert window._viewport._draw_session.n_sides == 6
    finally:
        closing(window, destroy=True)


def test_tool_change_and_sketch_exit_clear_the_draft(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        session.move((0.02, 0.0), (40.0, 0.0))
        window._viewport._show_sketch_draft(session.draft)
        assert session.draft is not None
        assert overlay.draft is not None
        window._set_sketch_tool(TOOL_SLOT)
        assert window._viewport._draw_session.draft is None
        assert overlay.draft is None
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        window._viewport._show_sketch_draft(session.draft)
        assert session.draft is not None
        window._clear_sketch_on_plane()
        assert overlay.draft is None
    finally:
        closing(window, destroy=True)


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def test_regular_polygon_click_to_place_through_the_event_filter(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        viewport.set_sketch_snap(False)
        viewport.set_sketch_plane_picking(False)
        strokes = []
        viewport.sketchDrawn.connect(strokes.append)
        current = [(0.0, 0.0)]
        viewport._uv_at_event = lambda _event: current[0]
        viewport._snap_uv = lambda uv, skip=False, start_uv=None: (uv, None)
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(20.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        release = _mouse(
            QEvent.Type.MouseButtonRelease, QPointF(20.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.eventFilter(gl, release) is True
        current[0] = (0.02, 0.0)
        move = _mouse(QEvent.Type.MouseMove, QPointF(80.0, 80.0))
        assert viewport.eventFilter(gl, move) is True
        assert overlay.draft is not None
        assert overlay.draft.kind == 'regular_polygon'
        press2 = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(80.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        release2 = _mouse(
            QEvent.Type.MouseButtonRelease, QPointF(80.0, 80.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        assert viewport.eventFilter(gl, press2) is True
        assert viewport.eventFilter(gl, release2) is True
        assert len(strokes) == 1
        assert strokes[0].kind == 'regular_polygon'
        assert window._shape_length_buf == ''
        assert window._shape_length_mode is False
    finally:
        closing(window, destroy=True)


def test_length_buffer_clears_on_mouse_commit_and_does_not_steal_n(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert _press_key(window, Qt.Key.Key_Period) is True
        assert _press_key(window, Qt.Key.Key_5) is True
        assert window._shape_length_buf == '5'
        assert session.n_sides == 6
        stroke = session.release((0.02, 0.0), (40.0, 0.0))
        assert stroke is not None
        window._on_sketch_drawn(stroke)
        assert window._shape_length_buf == ''
        assert window._shape_length_mode is False

        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.release((0.0, 0.0), (0.0, 0.0))
        assert _press_key(window, Qt.Key.Key_Period) is True
        window._exit_sketch()
        _sit(window)
        window._set_sketch_tool(TOOL_REGULAR_POLYGON)
        session = window._viewport._draw_session
        assert window._shape_length_buf == ''
        assert window._shape_length_mode is False
        assert _press_key(window, Qt.Key.Key_5) is True
        assert _press_key(window, Qt.Key.Key_8) is True
        assert session.n_sides == 8
        assert window._shape_length_buf == ''
    finally:
        closing(window, destroy=True)
