"""Point and Centerline sketch tools. QUICK_XVFB_EXTRA.

Display-marked so hardware quick's xvfb step runs the real
QMouseEvent / QKeyEvent paths through ``viewport.eventFilter``.
Does not import KenformaGLViewport.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt     # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent              # noqa: E402
from PyQt6.QtWidgets import QApplication                    # noqa: E402

from kenforma.export.sketch_loops import (                  # noqa: E402
    _collect_loops, _construction_ids,
)
from kenforma.ui.command_palette import (                   # noqa: E402
    bind_catalog, harvest_menu_commands,
)
from kenforma.ui.mainwindow import KenformaMainWindow       # noqa: E402
from kenforma.ui.primary_chrome import filter_commands      # noqa: E402
from kenforma.ui.sketch_constraint import OverlayLine       # noqa: E402
from kenforma.ui.sketch_draw import (                       # noqa: E402
    TOOL_CENTERLINE, TOOL_LINE, TOOL_POINT,
)
from kenforma.ui.sketch_snap import LinkCheck               # noqa: E402
from kenforma.ui.sketch_entity_feedback import (            # noqa: E402
    CONSTRUCTION_PEN_STYLE, entity_is_construction,
    snap_indicator_kind,
)
from kenforma.ui.sketch_overlay import SketchOverlay        # noqa: E402
from kenforma.units import execute_kenforma_source          # noqa: E402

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


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _isolate_settings(tmp_path, monkeypatch):
    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)

    def _settings(self):
        return store

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)


def _window():
    window = KenformaMainWindow()
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: window._refresh_overlay_lines()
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
    viewport = window._viewport
    setter = getattr(viewport, 'set_sketch_plane_picking', None)
    if callable(setter):
        setter(False)
    return _ensure_overlay(viewport)


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, buttons, Qt.KeyboardModifier.NoModifier)


def _click(viewport, gl, uv, pos):
    viewport._uv_at_event = lambda _event: uv
    press = _mouse(
        QEvent.Type.MouseButtonPress, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, pos,
        Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True


def test_point_places_n_points_over_n_clicks_then_esc(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._set_sketch_tool(TOOL_POINT)
        viewport.set_sketch_snap(False)
        clicks = (
            ((0.000, 0.000), QPointF(20.0, 80.0)),
            ((0.010, 0.000), QPointF(40.0, 80.0)),
            ((0.020, 0.010), QPointF(60.0, 60.0)),
        )
        for uv, pos in clicks:
            _click(viewport, gl, uv, pos)
        text = window._editor.text()
        assert text.count('sk.point') == 3
        assert window._sketch_undo_depth == 3
        assert viewport.sketch_tool == 'point'
        esc = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(esc)
        assert viewport.sketch_tool == 'select'
    finally:
        closing(window, destroy=True)


def test_centerline_chains_two_construction_segments(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._set_sketch_tool(TOOL_CENTERLINE)
        viewport.set_sketch_snap(False)
        _click(viewport, gl, (0.0, 0.0), QPointF(20.0, 80.0))
        _click(viewport, gl, (0.03, 0.0), QPointF(80.0, 80.0))
        _click(viewport, gl, (0.03, 0.02), QPointF(80.0, 40.0))
        text = window._editor.text()
        assert text.count('sk.construction') == 2
        assert all(
            'name=' not in ln
            for ln in text.splitlines()
            if 'sk.construction(' in ln
        )
        assert window._sketch_undo_depth == 2
        ns = execute_kenforma_source(text)
        sketch_fn = ns.get('profile') or ns.get('sketch')
        sketch = sketch_fn()
        assert len(sketch._constructions) == 2
        assert _construction_ids(sketch)
        loops, open_groups, *_rest = _collect_loops(sketch)
        assert loops == []
        assert not open_groups
        window._refresh_overlay_lines()
        constructed = [
            item for item in viewport.overlay_entities
            if isinstance(item, OverlayLine) and entity_is_construction(item)
        ]
        assert constructed
        spans = {(item.start_uv, item.end_uv) for item in constructed}
        assert len(spans) == 2
        assert CONSTRUCTION_PEN_STYLE == 'dashdot'
        pen = overlay._style_pen('construction', 1.0, dashed=True)
        assert pen.style() == Qt.PenStyle.DashDotLine
    finally:
        closing(window, destroy=True)


def test_snapping_to_an_endpoint_writes_the_link(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window, LINE)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._refresh_overlay_lines()
        window._set_sketch_tool(TOOL_POINT)
        viewport.set_sketch_snap(True)
        end = (0.040, 0.0)
        viewport._uv_at_event = lambda _event: end
        _click(viewport, gl, end, QPointF(80.0, 80.0))
        text = window._editor.text()
        assert 'sk.constrain(sk.coincident(' in text
        assert ', B)' in text.split('sk.constrain(sk.coincident(')[1]
    finally:
        closing(window, destroy=True)


def test_rows_are_disabled_outside_a_sketch(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        window._refresh_sketch_on_plane_actions()
        assert window._sketch_point_action.isEnabled() is False
        assert window._sketch_centerline_action.isEnabled() is False
        _sit(window)
        window._refresh_sketch_on_plane_actions()
        assert window._sketch_point_action.isEnabled() is True
        assert window._sketch_centerline_action.isEnabled() is True
        by_key = dict(window._sketch_tool_actions)
        assert by_key['point'].toolTip() == 'Point: place a sketch point'
        assert by_key['centerline'].toolTip() == (
            'Centerline: draw a construction line (features ignore it)')
    finally:
        closing(window, destroy=True)


def test_palette_finds_point_centerline_and_construction(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        window._refresh_sketch_on_plane_actions()
        bound = bind_catalog(
            window, harvest_menu_commands(window, context='part'),
            context='part')
        specs = [row.spec for row in bound]
        titles = {cmd.title for cmd in filter_commands('point', specs)}
        assert 'Point' in titles
        titles = {cmd.title for cmd in filter_commands('centerline', specs)}
        assert 'Centerline' in titles
        titles = {cmd.title for cmd in filter_commands('construction', specs)}
        assert 'Centerline' in titles
    finally:
        closing(window, destroy=True)


def test_point_double_click_places_one_point(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._set_sketch_tool(TOOL_POINT)
        viewport.set_sketch_snap(False)
        pos = QPointF(20.0, 80.0)
        uv = (0.000, 0.000)
        viewport._uv_at_event = lambda _event: uv
        before_points = window._editor.text().count('sk.point')
        before_undo = window._sketch_undo_depth
        press = _mouse(
            QEvent.Type.MouseButtonPress, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        release = _mouse(
            QEvent.Type.MouseButtonRelease, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        dbl = _mouse(
            QEvent.Type.MouseButtonDblClick, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        trailing = _mouse(
            QEvent.Type.MouseButtonRelease, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.NoButton)
        assert viewport.eventFilter(gl, press) is True
        assert viewport.eventFilter(gl, release) is True
        assert viewport.eventFilter(gl, dbl) is True
        assert viewport.eventFilter(gl, trailing) is True
        text = window._editor.text()
        assert text.count('sk.point') == before_points + 1
        assert window._sketch_undo_depth == before_undo + 1
    finally:
        closing(window, destroy=True)


def test_snapped_click_click_chain_reuses_the_shared_point(
        qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window, LINE)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._refresh_overlay_lines()
        window._set_sketch_tool(TOOL_LINE)
        viewport.set_sketch_snap(True)
        window._snap_link_check = lambda *_a, **_k: LinkCheck(linked=True)
        start = (0.010, 0.020)
        end_b = (0.040, 0.0)
        next_uv = (0.040, 0.020)
        _click(viewport, gl, start, QPointF(40.0, 40.0))
        _click(viewport, gl, end_b, QPointF(80.0, 80.0))
        text = window._editor.text()
        assert 'That stroke has no length' not in text
        assert window._sketch_undo_depth == 1
        assert 'sk.line(C, B' in text
        _click(viewport, gl, next_uv, QPointF(80.0, 40.0))
        text = window._editor.text()
        assert window._sketch_undo_depth == 2
        assert 'sk.line(C, B' in text
        assert 'sk.line(B, D' in text
    finally:
        closing(window, destroy=True)


def test_double_click_ends_the_chain(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        gl = viewport._gl_widget
        window._set_sketch_tool(TOOL_CENTERLINE)
        viewport.set_sketch_snap(False)
        _click(viewport, gl, (0.0, 0.0), QPointF(20.0, 80.0))
        _click(viewport, gl, (0.03, 0.0), QPointF(80.0, 80.0))
        before = window._editor.text()
        assert before.count('sk.construction') == 1
        assert viewport._draw_session.pending is True
        pos = QPointF(80.0, 40.0)
        viewport._uv_at_event = lambda _event: (0.03, 0.02)
        dbl = _mouse(
            QEvent.Type.MouseButtonDblClick, pos,
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton)
        assert viewport.eventFilter(gl, dbl) is True
        assert window._editor.text() == before
        assert viewport._draw_session.pending is False
    finally:
        closing(window, destroy=True)


def test_snap_glyph_clears_on_esc(qapp, tmp_path, monkeypatch):
    _isolate_settings(tmp_path, monkeypatch)
    window = _window()
    try:
        overlay = _sit(window, LINE)
        viewport = window._viewport
        window._refresh_overlay_lines()
        window._set_sketch_tool(TOOL_LINE)
        line = next(
            item for item in viewport.overlay_entities
            if isinstance(item, OverlayLine))
        _uv, target = viewport._snap_uv(line.start_uv)
        assert target is not None
        assert snap_indicator_kind(overlay.snap_lock) == 'point'
        esc = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier)
        window.keyPressEvent(esc)
        assert viewport._snap_lock is None
        assert overlay.snap_lock is None
    finally:
        closing(window, destroy=True)
