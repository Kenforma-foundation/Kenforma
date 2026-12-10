"""
Sketch entity feedback, phase A, through the window.

QT_QPA_PLATFORM=offscreen. Hover, the entity menu, right-click
selection, and one-``replace_spans`` writes go through the same
window methods a user click uses.
"""

from __future__ import annotations

from pathlib import Path
import hashlib

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QPoint, Qt                          # noqa: E402
from PyQt6.QtGui import QPixmap                              # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu              # noqa: E402

from kenforma.ui.context_menu import (                       # noqa: E402
    KEY_PROPERTIES, KEY_SKETCH_DELETE, KEY_SKETCH_RELATION_PREFIX,
    KEY_SKETCH_SMART_DIMENSION, KEY_SKETCH_TOGGLE_CONSTRUCTION,
    KEY_SKETCH_TRIM, SKETCH_ENTITY, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_constraint import (                  # noqa: E402
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_entity_feedback import (             # noqa: E402
    DEFAULT_PX_PER_M, DOT_CENTRE, DOT_MIDPOINT, EntityHover,
    entity_hover_at, menu_label_snapshot, menu_leaves,
)
from kenforma.ui.sketch_on_plane import place_on_standard    # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from ._ui_window import closing                              # noqa: E402

pytestmark = pytest.mark.display


SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(20.0 * mm, 15.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    A1 = sk.arc(O, 8.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    P = sk.point(10.0 * mm, 25.0 * mm, name='P')
    Q = sk.point(30.0 * mm, 25.0 * mm, name='Q')
    L2 = sk.line(P, Q, name='L2')
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _window():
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


def _sit(window):
    window._editor.setText(SOURCE)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)
    placed = place_on_standard('xy')
    entities = overlay_entities(SOURCE, placed)
    window._viewport.set_overlay_lines(entities)
    return entities


def _named(entities, cls, name):
    return next(
        item for item in entities
        if isinstance(item, cls) and item.name == name)


def test_hover_kinds_reach_the_overlay(qapp):
    window = _window()
    try:
        entities = _sit(window)
        window._set_sketch_tool('select')
        viewport = window._viewport
        overlay = viewport._sketch_overlay()
        line = _named(entities, OverlayLine, 'L1')
        circle = _named(entities, OverlayCircle, 'C1')
        point = _named(entities, OverlayPoint, 'P')

        mid = (
            (line.start_uv[0] + line.end_uv[0]) * 0.5,
            (line.start_uv[1] + line.end_uv[1]) * 0.5,
        )
        stroke = (line.start_uv[0] + 0.010, line.start_uv[1])
        kinds = {}
        viewport.set_overlay_lines((line,))
        kinds['line'] = viewport.apply_entity_hover_uv(
            stroke, px_per_m=DEFAULT_PX_PER_M)
        kinds['midpoint'] = viewport.apply_entity_hover_uv(
            mid, px_per_m=DEFAULT_PX_PER_M)
        viewport.set_overlay_lines((circle,))
        kinds['centre'] = viewport.apply_entity_hover_uv(
            circle.center_uv, px_per_m=DEFAULT_PX_PER_M)
        viewport.set_overlay_lines((point,))
        kinds['point'] = viewport.apply_entity_hover_uv(
            point.uv, px_per_m=DEFAULT_PX_PER_M)
        arc = _named(entities, OverlayCircle, 'A1')
        import math
        cx, cy = arc.center_uv
        r = float(arc.radius)
        ang = float(arc.start_angle) + 0.5 * float(arc.sweep_angle)
        viewport.set_overlay_lines((arc,))
        kinds['arc'] = viewport.apply_entity_hover_uv(
            (cx + r * math.cos(ang), cy + r * math.sin(ang)),
            px_per_m=DEFAULT_PX_PER_M)
        viewport.set_overlay_lines(entities)
        for hover in kinds.values():
            assert hover is not None
            assert overlay.hover_badge in (
                'line', 'arc', 'point', 'midpoint', 'centre')

        assert kinds['line'].badge == 'line'
        assert kinds['line'].status == 'Line L1: 40.0 mm'
        assert kinds['midpoint'].kind == DOT_MIDPOINT
        assert kinds['centre'].kind == DOT_CENTRE
        assert kinds['point'].badge == 'point'
        assert kinds['arc'].badge == 'arc'

        assert viewport.cursor().shape() == Qt.CursorShape.BitmapCursor
        from kenforma.ui.viewport import _entity_hover_cursor
        assert (
            _pixmap_digest(viewport.cursor().pixmap())
            == _pixmap_digest(_entity_hover_cursor(
                'arc', dpr=float(viewport.devicePixelRatioF())))
        )
        _assert_logical_badge_size(viewport)
        cleared = viewport.apply_entity_hover_uv(None)
        assert cleared is None
        assert overlay.hovered_name == ''
        assert entity_hover_at((1.0, 1.0), entities) is None
    finally:
        closing(window, destroy=True)


def test_right_clicking_an_unselected_entity_selects_it(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        other = _named(entities, OverlayLine, 'L2')
        viewport = window._viewport
        viewport.set_selected_overlay_lines((other,))
        viewport._last_menu_overlay = line
        target = Target(SKETCH_ENTITY, identifier=line.key)
        window._adopt_sketch_click(target)
        selected = viewport.selected_overlay_lines
        assert len(selected) == 1
        assert selected[0].name == 'L1'

        viewport.set_selected_overlay_lines((line, other))
        viewport._last_menu_overlay = line
        window._adopt_sketch_click(target)
        names = {item.name for item in viewport.selected_overlay_lines}
        assert names == {'L1', 'L2'}
    finally:
        closing(window, destroy=True)


def test_the_qmenu_hides_and_disables_by_kind(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        window._viewport._last_menu_overlay = line
        window._viewport._last_menu_hit_kind = 'curve'
        window._viewport.set_selected_overlay_lines((line,))
        target = Target(SKETCH_ENTITY, identifier=line.key)
        entries = window._entries_for_target(target)
        assert menu_label_snapshot(entries)[0:18] == (
            'Dimension', 'Move Entities', '  Move Entities',
            '  Copy Entities', '  Rotate Entities', '  Scale Entities',
            '  Stretch Entities', 'Modify', '  Mirror Entities',
            '  Offset Entities', '  Sketch Fillet', '  Sketch Chamfer',
            '  Trim here', '  Replace Entity', 'Delete',
            'Construction Geometry', 'Properties…', 'Add relation',
        )
        assert '  Concentric' not in menu_label_snapshot(entries)
        menu = QMenu(window)
        actions = {}
        window._fill_context_menu(menu, entries, actions, [])
        titles = [action.text().replace('&', '')
                  for action in menu.actions()
                  if action.menu() is not None]
        assert titles == ['Move Entities', 'Modify', 'Add relation']
        by_title = {action.text().replace('&', ''): action.menu()
                    for action in menu.actions() if action.menu() is not None}
        assert by_title['Modify'].isEnabled() is True
        assert by_title['Add relation'].isEnabled() is True

        calls = []
        window._start_smart_dimension = lambda entity=None: calls.append(
            'dimension')
        window._trim_here_at_menu = lambda: calls.append('trim-here')
        window._delete_sketch_entity = lambda: calls.append('delete')
        window._show_properties = lambda target: calls.append(
            f'properties:{getattr(target, "kind", "")}')
        window._set_sketch_constraint_kind = lambda kind: calls.append(
            f'relation:{kind}')

        window._act_on_viewport_entry(
            next(item for item in menu_leaves(entries)
                 if item.key == KEY_SKETCH_SMART_DIMENSION),
            target)
        window._act_on_viewport_entry(
            next(item for item in menu_leaves(entries)
                 if item.key == KEY_SKETCH_TRIM),
            target)
        window._act_on_viewport_entry(
            next(item for item in menu_leaves(entries)
                 if item.key == KEY_SKETCH_DELETE),
            target)
        window._act_on_viewport_entry(
            next(item for item in menu_leaves(entries)
                 if item.key == KEY_PROPERTIES),
            target)
        window._act_on_viewport_entry(
            next(item for item in menu_leaves(entries)
                 if item.key == KEY_SKETCH_RELATION_PREFIX + 'horizontal'),
            target)
        assert calls == [
            'dimension', 'trim-here', 'delete',
            f'properties:{SKETCH_ENTITY}', 'relation:horizontal',
        ]

        construction = next(
            item for item in menu_leaves(entries)
            if item.key == KEY_SKETCH_TOGGLE_CONSTRUCTION)
        assert construction.enabled is True
        assert construction.checkable is True
        assert construction.checked is False
        window._act_on_viewport_entry(construction, target)
        assert 'sk.construction(L1' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_each_write_is_one_replace_spans_call(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        window._viewport._last_menu_overlay = line
        window._viewport.set_selected_overlay_lines((line,))
        window._delete_sketch_entity()
        assert len(writes) == 1

        window._editor.setText(SOURCE)
        writes.clear()
        window._viewport.set_overlay_lines(overlay_entities(
            SOURCE, place_on_standard('xy')))
        window._viewport._last_menu_overlay = line
        window._viewport.set_selected_overlay_lines((line,))
        window._set_sketch_constraint_kind('horizontal')
        assert len(writes) == 1
    finally:
        closing(window, destroy=True)


def test_preselection_colour_matches_the_gl_hover_face_token(qapp):
    from kenforma.ui.gl.viewport import KenformaGLViewport
    from kenforma.ui.sketch_overlay import preselection_color

    token = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS['hover_face']
    color = preselection_color()
    assert color.red() == int(round(float(token[0]) * 255.0))
    assert color.green() == int(round(float(token[1]) * 255.0))
    assert color.blue() == int(round(float(token[2]) * 255.0))
    original = KenformaGLViewport.DEFAULT_EMPHASIS_COLORS
    KenformaGLViewport.DEFAULT_EMPHASIS_COLORS = {
        **original, 'hover_face': (1.0, 0.0, 0.0),
    }
    try:
        changed = preselection_color()
        assert changed.red() == 255
        assert changed.green() == 0
        assert changed.blue() == 0
    finally:
        KenformaGLViewport.DEFAULT_EMPHASIS_COLORS = original


def test_mark_sizes_ignore_device_pixel_ratio(qapp):
    import inspect

    source = inspect.getsource(SketchOverlay._draw_one_mark)
    assert 'devicePixelRatio' not in source
    assert '_mark_dpr' not in source
    assert 'size * 0.5' in source


def test_hover_leaves_the_line_tool_cursor_alone(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        window._set_sketch_tool('line')
        viewport = window._viewport
        before = viewport.cursor().shape()
        assert before != Qt.CursorShape.BitmapCursor
        stroke = (line.start_uv[0] + 0.010, line.start_uv[1])
        hover = viewport.apply_entity_hover_uv(
            stroke, px_per_m=DEFAULT_PX_PER_M)
        assert hover is not None
        assert hover.entity.name == 'L1'
        assert viewport.cursor().shape() == before
        assert viewport.cursor().shape() != Qt.CursorShape.BitmapCursor
    finally:
        closing(window, destroy=True)


def test_hover_does_not_clear_a_tool_prompt(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        window._set_sketch_tool('line')
        prompt = window._statusbar._msg_label.text()
        assert 'Line:' in prompt
        viewport = window._viewport
        stroke = (line.start_uv[0] + 0.010, line.start_uv[1])
        viewport.apply_entity_hover_uv(stroke, px_per_m=DEFAULT_PX_PER_M)
        assert window._statusbar._msg_label.text() == prompt
        viewport.apply_entity_hover_uv(None)
        assert window._statusbar._msg_label.text() == prompt
        assert 'Line L1' not in window._statusbar._msg_label.text()
    finally:
        closing(window, destroy=True)


def test_hover_cursors_are_svg_assets(qapp):
    from importlib.resources import files

    from kenforma.ui.viewport import (
        _HOVER_CURSOR_CACHE, _entity_hover_cursor, _hover_cursor_svg,
    )

    root = files('kenforma.ui').joinpath('cursors')
    for kind in ('line', 'arc', 'point', 'midpoint', 'centre'):
        svg = _hover_cursor_svg(kind)
        packed = root.joinpath(f'hover_{kind}.svg').read_text(encoding='utf-8')
        assert svg == packed
        assert 'width="32"' in svg
    first = _entity_hover_cursor('line', dpr=2.0)
    second = _entity_hover_cursor('line', dpr=2.0)
    assert first is second
    assert first is _HOVER_CURSOR_CACHE[('line', 2.0)]
    assert abs(first.devicePixelRatio() - 2.0) < 1e-6
    digests = {
        kind: _pixmap_digest(_entity_hover_cursor(kind, dpr=1.0))
        for kind in ('line', 'arc', 'point', 'midpoint', 'centre')
    }
    assert len(set(digests.values())) == 5


def test_dimension_uses_the_right_clicked_entity_as_the_first_pick(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        other = _named(entities, OverlayLine, 'L2')
        viewport = window._viewport
        viewport.set_selected_overlay_lines((other,))
        viewport._last_menu_overlay = line
        window._act_on_sketch_canvas(KEY_SKETCH_SMART_DIMENSION)
        session = window._smart_session
        assert session is not None
        assert session.picks
        assert session.picks[0].name == 'L1'
        assert session.picks[0] is line
    finally:
        closing(window, destroy=True)


def test_mouse_move_over_l1_sets_hover_through_the_event_path(qapp):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    from kenforma.ui.sketch_snap import SNAP_HIT_PX

    window = _window()
    try:
        entities = _sit(window)
        window._set_sketch_tool('select')
        line = _named(entities, OverlayLine, 'L1')
        viewport = window._viewport
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        start = (float(line.start_uv[0]), float(line.start_uv[1]))
        end = (float(line.end_uv[0]), float(line.end_uv[1]))
        # Interior of the span (0.30), not the midpoint mark and not
        # inside SNAP_HIT_PX of either end at the pinned scale.
        stroke = (
            start[0] + 0.30 * (end[0] - start[0]),
            start[1] + 0.30 * (end[1] - start[1]),
        )
        span = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        assert 0.30 * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
        viewport.set_overlay_lines((line,))
        viewport._uv_at_event = lambda event: stroke
        gl = viewport._gl_widget
        pos = QPointF(80.0, 80.0)
        event = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, event)
        hover = viewport.entity_hover
        assert hover is not None
        assert hover.entity.name == 'L1'
        assert hover.kind == 'line'
        assert hover.badge == 'line'
    finally:
        closing(window, destroy=True)


def test_mousemove_each_kind_then_leave_and_line_tool_clears_the_badge(qapp):
    """T1: real MouseMove per kind, Leave, Line tool — no stuck badge/cursor."""
    import math

    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    from kenforma.ui.sketch_snap import SNAP_HIT_PX
    from kenforma.ui.viewport import _entity_hover_cursor

    window = _window()
    try:
        entities = _sit(window)
        window._set_sketch_tool('select')
        viewport = window._viewport
        overlay = viewport._sketch_overlay()
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        # xvfb camera + stubbed UV yields ~0 px/m. Drop it so the
        # pinned scale (and SNAP_HIT_PX distances) apply.
        viewport._gl_widget._camera = None
        gl = viewport._gl_widget
        line = _named(entities, OverlayLine, 'L1')
        circle = _named(entities, OverlayCircle, 'C1')
        point = _named(entities, OverlayPoint, 'P')
        arc = _named(entities, OverlayCircle, 'A1')
        start = (float(line.start_uv[0]), float(line.start_uv[1]))
        end = (float(line.end_uv[0]), float(line.end_uv[1]))
        # Interior of the span (0.30), not the midpoint mark and not
        # inside SNAP_HIT_PX of either end at the pinned scale.
        stroke = (
            start[0] + 0.30 * (end[0] - start[0]),
            start[1] + 0.30 * (end[1] - start[1]),
        )
        span = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        assert 0.30 * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
        mid = (
            (start[0] + end[0]) * 0.5,
            (start[1] + end[1]) * 0.5,
        )
        cx, cy = arc.center_uv
        r = float(arc.radius)
        ang = float(arc.start_angle) + 0.5 * float(arc.sweep_angle)
        arc_uv = (cx + r * math.cos(ang), cy + r * math.sin(ang))

        def _move(uv, pos):
            viewport._uv_at_event = lambda event: uv
            event = QMouseEvent(
                QEvent.Type.MouseMove, pos, pos,
                Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
                Qt.KeyboardModifier.NoModifier)
            viewport.eventFilter(gl, event)

        # Isolate overlay_lines per kind so endpoint/centre/mid marks
        # cannot steal the curve hit (priority: point > centre > mid
        # > curve). Distinct widget pixels so Qt treats each as a move.
        cases = (
            ('line', (line,), stroke, 'line'),
            ('arc', (arc,), arc_uv, 'arc'),
            ('point', (point,), point.uv, 'point'),
            ('midpoint', (line,), mid, 'midpoint'),
            ('centre', (circle,), circle.center_uv, 'centre'),
        )
        for i, (kind, isolated, uv, badge) in enumerate(cases):
            viewport.set_overlay_lines(isolated)
            pos = QPointF(80.0 + 24.0 * i, 80.0 + 16.0 * i)
            _move(uv, pos)
            hover = viewport.entity_hover
            assert hover is not None, kind
            assert hover.badge == badge
            assert overlay.hover_badge == badge
            assert viewport.cursor().shape() == Qt.CursorShape.BitmapCursor
            assert viewport.cursor().hotSpot() == QPoint(1, 1)
            assert (
                _pixmap_digest(viewport.cursor().pixmap())
                == _pixmap_digest(_entity_hover_cursor(
                    badge, dpr=float(viewport.devicePixelRatioF())))
            )
            _assert_logical_badge_size(viewport)

        viewport.set_overlay_lines(entities)
        viewport.eventFilter(gl, QEvent(QEvent.Type.Leave))
        assert viewport.entity_hover is None
        assert overlay.hovered_name == ''
        assert overlay.hover_badge == ''
        assert viewport.cursor().shape() != Qt.CursorShape.BitmapCursor

        window._set_sketch_tool('line')
        assert viewport.entity_hover is None
        assert overlay.hover_badge == ''
        assert viewport.cursor().shape() != Qt.CursorShape.BitmapCursor
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        assert viewport._entity_hover_select_state() is False
    finally:
        closing(window, destroy=True)


def test_dimension_mousemove_keeps_hover_highlight_and_cross_cursor(qapp):
    """Hover highlight stays live; select-state/cursor path stays False/Cross."""
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    from kenforma.ui.sketch_snap import SNAP_HIT_PX

    window = _window()
    try:
        entities = _sit(window)
        window._set_sketch_tool('select')
        line = _named(entities, OverlayLine, 'L1')
        viewport = window._viewport
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        assert window._start_smart_dimension() is True
        assert viewport.smart_dimension is True
        assert viewport._entity_hover_select_state() is False
        assert viewport._entity_hover_highlight_live() is True
        start = (float(line.start_uv[0]), float(line.start_uv[1]))
        end = (float(line.end_uv[0]), float(line.end_uv[1]))
        # Interior of the span (0.30), not the midpoint mark and not
        # inside SNAP_HIT_PX of either end at the pinned scale.
        stroke = (
            start[0] + 0.30 * (end[0] - start[0]),
            start[1] + 0.30 * (end[1] - start[1]),
        )
        span = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        assert 0.30 * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
        viewport.set_overlay_lines((line,))
        viewport._apply_entity_hover_cursor(None)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        viewport._uv_at_event = lambda event: stroke
        gl = viewport._gl_widget
        pos = QPointF(80.0, 80.0)
        event = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, event)
        hover = viewport.entity_hover
        assert hover is not None
        assert hover.entity.name == 'L1'
        assert hover.badge == 'line'
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        _uv, target = viewport._snap_uv(stroke)
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
        # Same QPointF is not a move. Miss at a far UV and a distinct
        # widget pixel so hover actually leaves L1.
        miss_uv = (10.0, 10.0)
        miss_pos = QPointF(240.0, 20.0)
        viewport._uv_at_event = lambda event: miss_uv
        miss = QMouseEvent(
            QEvent.Type.MouseMove, miss_pos, miss_pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, miss)
        assert viewport.entity_hover is None
        assert viewport.cursor().shape() == Qt.CursorShape.CrossCursor
    finally:
        closing(window, destroy=True)


def test_dimension_hover_stays_live_before_draw_mode_gate(qapp):
    """QA2 A1 hover path + UI R1: highlight live, select-state False."""
    window = _window()
    try:
        _sit(window)
        viewport = window._viewport
        assert viewport.sketch_draw_mode is True
        assert str(viewport.sketch_tool or 'auto') == 'auto'
        assert viewport._entity_hover_select_state() is False
        assert viewport._entity_hover_highlight_live() is True
        assert window._start_smart_dimension() is True
        assert viewport.smart_dimension is True
        assert viewport.sketch_draw_mode is True
        assert str(viewport.sketch_tool or 'auto') == 'auto'
        assert viewport._entity_hover_select_state() is False
        assert viewport._entity_hover_highlight_live() is True
    finally:
        closing(window, destroy=True)


def test_dimension_mousemove_ghosts_length_without_writing_or_clearing_prompt(qapp):
    from PyQt6.QtCore import QEvent, QPointF
    from PyQt6.QtGui import QMouseEvent

    from kenforma.ui.sketch_snap import SNAP_HIT_PX

    window = _window()
    try:
        entities = _sit(window)
        window._set_sketch_tool('select')
        line = _named(entities, OverlayLine, 'L1')
        viewport = window._viewport
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        # xvfb camera + stubbed UV yields ~0 px/m, so a far miss still
        # hits L1. Drop the camera so the pinned scale applies.
        viewport._gl_widget._camera = None
        overlay = viewport._sketch_overlay()
        assert window._start_smart_dimension() is True
        prompt = window._statusbar._msg_label.text()
        assert prompt == (
            'Dimension (L / R / C / A / D / T / E). Esc leaves the tool.')
        before = window._editor.text()
        start = (float(line.start_uv[0]), float(line.start_uv[1]))
        end = (float(line.end_uv[0]), float(line.end_uv[1]))
        # Interior of the span (0.30), not the midpoint mark and not
        # inside SNAP_HIT_PX of either end at the pinned scale.
        stroke = (
            start[0] + 0.30 * (end[0] - start[0]),
            start[1] + 0.30 * (end[1] - start[1]),
        )
        span = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
        assert 0.30 * span * DEFAULT_PX_PER_M > SNAP_HIT_PX
        viewport.set_overlay_lines((line,))
        viewport._uv_at_event = lambda event: stroke
        gl = viewport._gl_widget
        pos = QPointF(80.0, 80.0)
        event = QMouseEvent(
            QEvent.Type.MouseMove, pos, pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, event)
        session = window._smart_session
        preview = session.preview_state()
        assert session.picks == []
        assert session.intent.kind == 'length'
        assert preview.label == '40.00'
        assert overlay._dimension_preview is not None
        assert overlay._dimension_preview.intent.kind == 'length'
        assert overlay._dimension_preview.label == '40.00'
        assert window._editor.text() == before
        assert window._statusbar._msg_label.text() == prompt
        assert 'Line L1' not in window._statusbar._msg_label.text()
        # Same QPointF is not a move. Miss at a far UV and a distinct
        # widget pixel so the length ghost actually clears.
        miss_uv = (10.0, 10.0)
        miss_pos = QPointF(240.0, 20.0)
        viewport._uv_at_event = lambda event: miss_uv
        miss = QMouseEvent(
            QEvent.Type.MouseMove, miss_pos, miss_pos,
            Qt.MouseButton.NoButton, Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier)
        viewport.eventFilter(gl, miss)
        cleared = session.preview_state()
        assert cleared.label == ''
        assert overlay._dimension_preview is not None
        assert overlay._dimension_preview.label == ''
        assert window._editor.text() == before
        assert window._statusbar._msg_label.text() == prompt
    finally:
        closing(window, destroy=True)


def test_ghost_clears_on_esc_tool_change_and_sketch_exit(qapp):
    from kenforma.ui.sketch_dimension_infer import HoverChoice, HoverHit

    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        hit = HoverChoice(hit=HoverHit('L1', 'line', 1.0, line), badge='↔')
        cursor = (line.start_uv[0] + 0.010, line.start_uv[1] + 0.004)

        assert window._start_smart_dimension() is True
        session = window._smart_session
        session.move(hit, cursor)
        window._push_dimension_preview()
        assert session.preview_state().label
        window._smart_dimension_escape()
        assert session.preview_state().label == ''

        assert window._start_smart_dimension() is True
        session = window._smart_session
        session.move(hit, cursor)
        window._push_dimension_preview()
        assert session.preview_state().label
        window._set_sketch_tool('line')
        assert session.preview_state().label == ''

        assert window._start_smart_dimension() is True
        session = window._smart_session
        session.move(hit, cursor)
        window._push_dimension_preview()
        assert session.preview_state().label
        window._clear_sketch_on_plane()
        assert session.preview_state().label == ''
    finally:
        closing(window, destroy=True)


CROSS = '''\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
'''


def test_trim_here_is_one_replace_spans_call(qapp):
    window = _window()
    try:
        window._editor.setText(CROSS)
        window._sketch_on_standard('xy')
        assert window._viewport.sketch_plane is not None
        _ensure_overlay(window._viewport)
        entities = overlay_entities(CROSS, place_on_standard('xy'))
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities
            if isinstance(item, OverlayLine)
            and (item.name == 'L1' or item.write_name == 'L1'))
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        window._viewport._last_menu_overlay = line
        window._viewport._last_menu_uv = (1.5 * 0.0254, 0.0)
        window._trim_here_at_menu()
        assert len(writes) == 1
        assert 'sk.line(A, B)' not in window._editor.text()
        assert 'sk.line(A, ' in window._editor.text()
    finally:
        closing(window, destroy=True)


class _ProofCamera:
    """OrbitCamera surface the overlay paint path needs."""

    def __init__(self, pos=(0.020, 0.012, 0.10), target=(0.020, 0.012, 0.0),
                 fov=45.0, distance=0.10):
        import numpy as np

        self._pos = np.array(pos, dtype=np.float64)
        self.target = np.array(target, dtype=np.float64)
        self.fov = fov
        self.distance = distance

    def position(self):
        return self._pos


def _proof_dir(tmp_path):
    shots = tmp_path / 'proof'
    shots.mkdir(exist_ok=True)
    return shots


def _save_proof(pixmap, name, tmp_path):
    shots = _proof_dir(tmp_path)
    path = shots / name
    assert pixmap.save(str(path))
    assert path.is_file() and path.stat().st_size > 0
    # Best-effort only: copy when the walkthrough dir already exists.
    # Do not mkdir /opt/cursor/artifacts from the suite (QA2 N5).
    artifact = Path('/opt/cursor/artifacts/screenshots')
    if artifact.is_dir():
        try:
            (artifact / name).write_bytes(path.read_bytes())
        except OSError:
            pass
    return path


def _paint_overlay(overlay):
    pixmap = QPixmap(overlay.size())
    pixmap.fill()
    overlay.render(pixmap)
    return pixmap


def _pixmap_digest(pixmap):
    image = pixmap.toImage()
    payload = bytes(image.constBits().asarray(image.sizeInBytes()))
    return hashlib.sha1(payload).hexdigest()


def _assert_logical_badge_size(viewport):
    """Literal pin (#4608 QA2 LOW): the digest compare above checks the
    product's cached pixmap against itself, so pin the size on its own:
    the pixmap's ratio is the viewport's and the badge is 32 logical px.
    """
    got = viewport.cursor().pixmap()
    dpr = float(viewport.devicePixelRatioF())
    assert got.devicePixelRatio() == dpr
    assert round(got.width() / got.devicePixelRatio()) == 32
    assert round(got.height() / got.devicePixelRatio()) == 32


def test_hover_dots_and_entity_menu_are_painted(qapp, tmp_path):
    """Headless proof: always-on marks, hover stroke, per-entity menu."""
    from kenforma.geometry.sketch_frame import sketch_plane_frame
    from kenforma.ui.viewport import _entity_hover_cursor

    window = _window()
    overlay = None
    menu = None
    try:
        entities = _sit(window)
        window._set_sketch_tool('select')
        line = _named(entities, OverlayLine, 'L1')
        overlay = SketchOverlay()
        overlay.resize(640, 480)
        overlay.set_camera(_ProofCamera())
        overlay.set_sketch_frame(sketch_plane_frame('XY'), 'XY')
        overlay._sketch_relations_visible = False
        overlay.set_committed_entities(entities)
        idle = _paint_overlay(overlay)
        assert not idle.isNull()
        assert idle.width() == 640 and idle.height() == 480
        _save_proof(idle, 'sketch_entity_dots.png', tmp_path)

        overlay.set_entity_hover(EntityHover(
            entity=line, badge='line', kind='line'))
        hovered = _paint_overlay(overlay)
        assert not hovered.isNull()
        # Hover stroke changes the paint without a 640×480 pixelColor loop.
        assert _pixmap_digest(hovered) != _pixmap_digest(idle)
        _save_proof(hovered, 'sketch_entity_hover.png', tmp_path)

        viewport = window._viewport
        viewport.set_overlay_lines(entities)
        viewport.set_selected_overlay_lines((line,))
        viewport._last_menu_overlay = line
        viewport._last_menu_hit_kind = 'curve'
        target = Target(SKETCH_ENTITY, identifier=line.key)
        entries = window._entries_for_target(target)
        labels = menu_label_snapshot(entries)
        assert labels[0] == 'Dimension'
        assert 'Trim here' in labels or '  Trim here' in labels
        assert 'Delete' in labels
        assert 'Construction Geometry' in labels
        assert 'Properties…' in labels
        assert 'Add relation' in labels
        menu = QMenu(window)
        menu.setStyleSheet(
            'QMenu { background-color: #181825; color: #cdd6f4;'
            ' border: 1px solid #45475a; }'
            'QMenu::item:selected { background-color: #313244; }'
            'QMenu::separator { height: 1px; background: #313244;'
            ' margin: 3px 8px; }'
        )
        window._fill_context_menu(menu, entries, {}, [])
        menu.popup(QPoint(80, 80))
        QApplication.processEvents()
        holders = [action for action in menu.actions()
                   if not action.isSeparator()]
        if holders:
            menu.setActiveAction(holders[0])
            QApplication.processEvents()
        grabbed = menu.grab()
        assert grabbed.width() > 80
        assert grabbed.height() > 80
        _save_proof(grabbed, 'sketch_entity_menu.png', tmp_path)
        menu.close()

        viewport._apply_entity_hover_cursor(EntityHover(
            entity=line, badge='line', kind='line'))
        assert viewport.cursor().shape() == Qt.CursorShape.BitmapCursor
        assert viewport.cursor().hotSpot() == QPoint(1, 1)
        checksums = []
        for kind in ('line', 'arc', 'point', 'midpoint', 'centre'):
            pix = _entity_hover_cursor(kind, dpr=1.0)
            checksums.append(_pixmap_digest(pix))
            _save_proof(pix, f'sketch_hover_cursor_{kind}.png', tmp_path)
        assert len(set(checksums)) == 5
    finally:
        if menu is not None:
            menu.close()
        if overlay is not None:
            overlay.deleteLater()
        closing(window, destroy=True)
