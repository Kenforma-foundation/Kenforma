"""Trim / Extend hover preview and T / E letters. QUICK_XVFB_EXTRA."""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt          # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent                   # noqa: E402
from PyQt6.QtWidgets import QApplication                         # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow            # noqa: E402
from kenforma.ui.shortcut_registry import (                      # noqa: E402
    SKETCH_ROW_ACTION, SKETCH_ROW_CHORD,
)
from kenforma.ui.shortcut_sheet import shortcut_sheet_rows       # noqa: E402
from kenforma.ui.sketch_constraint import overlay_entities       # noqa: E402
from kenforma.ui.sketch_emit import SourceEdit                   # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard        # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay             # noqa: E402
from kenforma.ui.sketch_power_trim import (                      # noqa: E402
    apply_power_trim, commit_source,
)
from kenforma.ui.sketch_trim import KIND_EXTEND, KIND_TRIM       # noqa: E402
from kenforma.ui.sketch_trim_preview import (                    # noqa: E402
    REMOVE_STROKE_RGBA, REMOVE_STROKE_WIDTH,
)
from tests.test_ui_sketch_power_trim import (                    # noqa: E402
    CROSS_PLUS_LONE, CROSS_PLUS_LONE_AFTER,
)
from tests.test_ui_sketch_trim import (                          # noqa: E402
    CROSS, CROSS_PLUS_HOLE, LONE_LINE, LONE_LINE_DELETED, RECTANGLE,
    RECTANGLE_SIDE_DELETED, SHORT, T_JUNCTION, T_STEM_DELETED, _runs,
)

pytestmark = pytest.mark.display


INCH = 0.0254

TRIM_TIP = (
    'Trim (T): click or drag across a span to remove it, '
    'back to the nearest crossing')
EXTEND_TIP = (
    'Extend (E): click a line or arc near the end that should '
    'grow to the nearest other line or arc')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    w = KenformaMainWindow()
    w.resize(800, 600)
    w._last_part = object()
    w._run_now = lambda: None
    yield w
    closing(w, destroy=True)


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


def _sit(window, source=CROSS):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    overlay = _ensure_overlay(window._viewport)
    placed = place_on_standard('xy')
    entities = overlay_entities(source, placed)
    window._viewport.set_overlay_lines(entities)
    window._viewport._overlay_source = source
    return overlay, entities


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _trim_action(window, key):
    return next(
        action for name, action in window._sketch_trim_actions if name == key)


def test_trim_hover_paints_the_red_remove_span(window):
    overlay, _entities = _sit(window)
    window._set_sketch_trim_kind(KIND_TRIM)
    assert window._viewport.trim_kind == KIND_TRIM
    preview = window._viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    assert preview is not None
    assert preview.action == 'remove'
    assert overlay.trim_preview is preview
    span = preview.spans[0]
    assert span.start[0] == pytest.approx(0.0)
    assert span.end[0] == pytest.approx(1.0 * INCH)
    pen = overlay._style_pen('trim_remove', REMOVE_STROKE_WIDTH)
    assert (pen.color().red(), pen.color().green(),
            pen.color().blue(), pen.color().alpha()) == REMOVE_STROKE_RGBA
    assert pen.widthF() == REMOVE_STROKE_WIDTH
    window._clear_sketch_on_plane()
    assert overlay.trim_preview is None


def test_t_and_e_arm_trim_and_extend(window):
    _sit(window)
    filt = window._viewport_key_filter
    watched = window._viewport._gl_widget or window._viewport
    t = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_T, Qt.KeyboardModifier.NoModifier)
    assert filt.eventFilter(watched, t) is True
    assert window._viewport.trim_kind == KIND_TRIM
    e = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_E, Qt.KeyboardModifier.NoModifier)
    assert filt.eventFilter(watched, e) is True
    assert window._viewport.trim_kind == KIND_EXTEND
    trim_action = _trim_action(window, 'trim')
    extend_action = _trim_action(window, 'extend')
    window._refresh_sketch_on_plane_actions()
    assert trim_action.isChecked() is False
    assert extend_action.isChecked() is True
    assert trim_action.text() == '&Trim Line (T)'
    assert extend_action.text() == 'E&xtend Line (E)'
    assert trim_action.toolTip() == TRIM_TIP
    assert extend_action.toolTip() == EXTEND_TIP
    assert SKETCH_ROW_CHORD == 'L / R / C / A / D / T / E'
    assert SKETCH_ROW_ACTION == (
        'Line, Rectangle, Circle, Arc, Dimension, Trim, Extend, '
        'while sketching')
    assert dict(shortcut_sheet_rows())[SKETCH_ROW_CHORD] == SKETCH_ROW_ACTION


def test_trim_preview_clears_when_dimension_or_constraint_takes_over(window):
    overlay, _entities = _sit(window)
    window._set_sketch_trim_kind(KIND_TRIM)
    window._viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    assert overlay.trim_preview is not None
    window._start_smart_dimension()
    assert overlay.trim_preview is None
    window._leave_smart_dimension_ui()
    window._set_sketch_trim_kind(KIND_TRIM)
    window._viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    assert overlay.trim_preview is not None
    window._set_sketch_constraint_kind('horizontal')
    assert overlay.trim_preview is None


def test_trim_preview_clears_on_esc_tool_and_hover_left(window):
    overlay, _entities = _sit(window)
    viewport = window._viewport
    window._set_sketch_trim_kind(KIND_TRIM)
    viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    assert overlay.trim_preview is not None
    viewport.set_trim_kind(None)
    assert overlay.trim_preview is None
    window._set_sketch_trim_kind(KIND_TRIM)
    viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    assert viewport.cancel_constraint_mode() is True
    assert overlay.trim_preview is None
    window._set_sketch_trim_kind(KIND_TRIM)
    viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    window._set_sketch_tool('line')
    assert overlay.trim_preview is None
    window._set_sketch_trim_kind(KIND_TRIM)
    viewport.apply_trim_preview_uv((0.5 * INCH, 0.0))
    viewport._hover_left()
    assert overlay.trim_preview is None


def test_mouse_move_sets_trim_preview_through_the_event_path(window):
    overlay, _entities = _sit(window)
    viewport = window._viewport
    gl = viewport._gl_widget
    pos = QPointF(80.0, 80.0)
    window._set_sketch_trim_kind(KIND_TRIM)
    viewport._uv_at_event = lambda event: (0.5 * INCH, 0.0)
    viewport.eventFilter(gl, _mouse(QEvent.Type.MouseMove, pos))
    preview = overlay.trim_preview
    assert preview is not None
    assert preview.action == 'remove'
    assert viewport.entity_hover is None
    _sit(window, SHORT)
    overlay = viewport._sketch_overlay()
    window._set_sketch_trim_kind(KIND_EXTEND)
    viewport._uv_at_event = lambda event: (0.4 * INCH, 0.0)
    viewport.eventFilter(gl, _mouse(QEvent.Type.MouseMove, pos))
    preview = overlay.trim_preview
    assert preview is not None
    assert preview.action == 'grow'
    assert viewport.entity_hover is None


def test_t_from_a_draw_tool_clears_snap_and_sets_preview(window):
    overlay, entities = _sit(window)
    viewport = window._viewport
    gl = viewport._gl_widget
    line = next(item for item in entities if getattr(item, 'name', '') == 'L1')
    window._set_sketch_tool('line')
    _uv, target = viewport._snap_uv(line.start_uv)
    assert target is not None and viewport._snap_lock is not None
    t = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_T, Qt.KeyboardModifier.NoModifier)
    assert window._viewport_key_filter.eventFilter(gl, t) is True
    assert viewport.trim_kind == KIND_TRIM
    assert viewport._snap_lock is None and overlay.snap_lock is None
    viewport._uv_at_event = lambda event: (0.5 * INCH, 0.0)
    viewport.eventFilter(gl, _mouse(QEvent.Type.MouseMove, QPointF(80.0, 80.0)))
    assert overlay.trim_preview is not None
    assert overlay.trim_preview.action == 'remove'
    assert viewport.entity_hover is None
    assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor


def test_power_trim_stroke_preview_follows_press_move_release(window):
    overlay, _entities = _sit(window)
    viewport = window._viewport
    gl = viewport._gl_widget
    window._set_sketch_trim_kind(KIND_TRIM)
    window._write_power_trim = lambda samples: None
    uvs = [
        (0.5 * INCH, 0.2 * INCH),
        (0.5 * INCH, -0.2 * INCH),
        (0.5 * INCH, -0.2 * INCH),
    ]

    def _uv(event):
        return uvs.pop(0) if uvs else (0.5 * INCH, -0.2 * INCH)

    viewport._uv_at_event = _uv
    press = _mouse(
        QEvent.Type.MouseButtonPress, QPointF(20.0, 20.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    move = _mouse(
        QEvent.Type.MouseMove, QPointF(20.0, 80.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, QPointF(20.0, 140.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, move) is True
    assert overlay.trim_preview is not None
    assert overlay.trim_preview.action == 'remove'
    assert viewport.eventFilter(gl, release) is True
    assert overlay.trim_preview is None


def test_power_trim_drag_deletes_an_isolated_line_and_ctrl_z_restores(window):
    overlay, _entities = _sit(window, LONE_LINE)
    viewport = window._viewport
    gl = viewport._gl_widget
    window._set_sketch_trim_kind(KIND_TRIM)
    before = window._editor.text()
    assert before == LONE_LINE
    uvs = [
        (0.5 * INCH, 0.2 * INCH),
        (0.5 * INCH, -0.2 * INCH),
        (0.5 * INCH, -0.2 * INCH),
    ]

    def _uv(event):
        return uvs.pop(0) if uvs else (0.5 * INCH, -0.2 * INCH)

    viewport._uv_at_event = _uv
    press = _mouse(
        QEvent.Type.MouseButtonPress, QPointF(20.0, 20.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    move = _mouse(
        QEvent.Type.MouseMove, QPointF(20.0, 80.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, QPointF(20.0, 140.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, move) is True
    assert overlay.trim_preview is not None
    assert overlay.trim_preview.action == 'remove'
    assert viewport.eventFilter(gl, release) is True
    after = window._editor.text()
    assert after == LONE_LINE_DELETED
    assert window._statusbar._msg_label.text() == 'Trimmed L1 on XY.'
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            window._editor,
            QKeyEvent(kind, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier,
                      '', False, 1),
        )
    assert window._editor.text() == LONE_LINE


def _ctrl_z(window):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            window._editor,
            QKeyEvent(kind, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier,
                      '', False, 1),
        )


def test_trim_click_on_an_isolated_line_writes_exact_source_and_undoes(window):
    _sit(window, LONE_LINE)
    viewport = window._viewport
    gl = viewport._gl_widget
    window._set_sketch_trim_kind(KIND_TRIM)
    assert window._editor.text() == LONE_LINE
    viewport._uv_at_event = lambda event: (0.5 * INCH, 0.0)
    press = _mouse(
        QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, QPointF(41.0, 40.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True
    assert window._editor.text() == LONE_LINE_DELETED
    assert window._statusbar._msg_label.text() == (
        'Trimmed: deleted line L1 (it crossed nothing).')
    _ctrl_z(window)
    assert window._editor.text() == LONE_LINE


def test_trim_click_on_a_rectangle_side_or_t_stem_deletes_only_that_side(window):
    viewport = window._viewport

    def _click(source, uv, expected):
        _sit(window, source)
        gl = viewport._gl_widget
        window._set_sketch_trim_kind(KIND_TRIM)
        viewport._uv_at_event = lambda event, point=uv: point
        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(40.0, 40.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        release = _mouse(
            QEvent.Type.MouseButtonRelease, QPointF(41.0, 40.0),
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.eventFilter(gl, release) is True
        assert window._editor.text() == expected
        _ctrl_z(window)
        assert window._editor.text() == source

    _click(RECTANGLE, (0.5 * INCH, 0.0), RECTANGLE_SIDE_DELETED)
    _click(T_JUNCTION, (1.0 * INCH, -0.5 * INCH), T_STEM_DELETED)


def test_mixed_stroke_undo_restores_the_exact_prior_text(window):
    samples = (
        (0.5 * INCH, -0.2 * INCH),
        (0.5 * INCH, 0.5 * INCH),
        (4.0 * INCH, 0.5 * INCH),
        (4.0 * INCH, -0.2 * INCH),
    )
    edit = apply_power_trim(CROSS_PLUS_LONE, place_on_standard('xy'), samples)
    assert isinstance(edit, SourceEdit), edit
    assert edit.text == CROSS_PLUS_LONE_AFTER
    window._editor.setText(CROSS_PLUS_LONE)
    assert commit_source(
        window._editor, CROSS_PLUS_LONE, edit.text, label=edit.summary) is None
    assert window._editor.text() == CROSS_PLUS_LONE_AFTER
    _ctrl_z(window)
    assert window._editor.text() == CROSS_PLUS_LONE


def test_a_mixed_stroke_with_one_refusal_paints_nothing_and_does_not_write(window):
    overlay, _entities = _sit(window, CROSS_PLUS_HOLE)
    viewport = window._viewport
    gl = viewport._gl_widget
    window._set_sketch_trim_kind(KIND_TRIM)
    assert window._editor.text() == CROSS_PLUS_HOLE
    uvs = [
        (0.5 * INCH, -0.2 * INCH),
        (0.5 * INCH, 0.5 * INCH),
        (4.0 * INCH, 0.5 * INCH),
        (4.0 * INCH, -0.2 * INCH),
    ]

    def _uv(event):
        return uvs.pop(0) if uvs else (4.0 * INCH, -0.2 * INCH)

    viewport._uv_at_event = _uv
    press = _mouse(
        QEvent.Type.MouseButtonPress, QPointF(20.0, 20.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    move1 = _mouse(
        QEvent.Type.MouseMove, QPointF(20.0, 80.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    move2 = _mouse(
        QEvent.Type.MouseMove, QPointF(200.0, 80.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    move3 = _mouse(
        QEvent.Type.MouseMove, QPointF(200.0, 140.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, QPointF(200.0, 140.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, move1) is True
    assert viewport.eventFilter(gl, move2) is True
    assert viewport.eventFilter(gl, move3) is True
    assert overlay.trim_preview is None
    assert viewport.eventFilter(gl, release) is True
    assert window._editor.text() == CROSS_PLUS_HOLE


def test_mixed_stroke_event_path_writes_status_and_undoes(window):
    overlay, _entities = _sit(window, CROSS_PLUS_LONE)
    viewport = window._viewport
    gl = viewport._gl_widget
    window._set_sketch_trim_kind(KIND_TRIM)
    assert window._editor.text() == CROSS_PLUS_LONE
    uvs = [
        (0.5 * INCH, -0.2 * INCH),
        (0.5 * INCH, 0.5 * INCH),
        (4.0 * INCH, 0.5 * INCH),
        (4.0 * INCH, -0.2 * INCH),
    ]

    def _uv(event):
        return uvs.pop(0) if uvs else (4.0 * INCH, -0.2 * INCH)

    viewport._uv_at_event = _uv
    press = _mouse(
        QEvent.Type.MouseButtonPress, QPointF(20.0, 20.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    move1 = _mouse(
        QEvent.Type.MouseMove, QPointF(20.0, 80.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    move2 = _mouse(
        QEvent.Type.MouseMove, QPointF(200.0, 80.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    move3 = _mouse(
        QEvent.Type.MouseMove, QPointF(200.0, 140.0),
        Qt.MouseButton.NoButton, Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, QPointF(200.0, 140.0),
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, move1) is True
    assert viewport.eventFilter(gl, move2) is True
    assert viewport.eventFilter(gl, move3) is True
    preview = overlay.trim_preview
    assert preview is not None
    assert preview.action == 'remove'
    assert len(preview.spans) == 3
    xs = sorted(
        (min(span.start[0], span.end[0]), max(span.start[0], span.end[0]))
        for span in preview.spans)
    assert xs[0][0] == pytest.approx(0.0)
    assert xs[0][1] == pytest.approx(1.0 * INCH)
    assert xs[2][0] == pytest.approx(4.0 * INCH)
    assert xs[2][1] == pytest.approx(4.0 * INCH)
    assert viewport.eventFilter(gl, release) is True
    assert window._editor.text() == CROSS_PLUS_LONE_AFTER
    assert window._statusbar._msg_label.text() == (
        'Trimmed L1, L2, and L3 on XY.')
    _ctrl_z(window)
    assert window._editor.text() == CROSS_PLUS_LONE
    _runs(CROSS_PLUS_LONE_AFTER)
