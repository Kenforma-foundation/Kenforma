"""
Sketch snap, phase B, through the window.

QT_QPA_PLATFORM=offscreen. One ``replace_spans`` write per snap,
S toggle, Ctrl skip, over-define, DOF pending, and endpoint-drag.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_constraint import (                  # noqa: E402
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_draw import SketchStroke             # noqa: E402
from kenforma.ui.sketch_entity_feedback import DEFAULT_PX_PER_M  # noqa: E402
from kenforma.ui.sketch_on_plane import place_on_standard    # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay         # noqa: E402
from kenforma.ui.sketch_snap import (                        # noqa: E402
    KIND_INTERSECTION, KIND_ON_CURVE,
    SNAP_OFF_STATUS, SNAP_OVERDEFINE_STATUS, SNAP_PENDING_CHIP,
    SKETCH_SNAP_SETTING, EndpointDrag, LinkCheck, snap_target_at,
)
from ._ui_window import closing                              # noqa: E402


def _linked(_source=None, _placed=None, **_kwargs):
    return LinkCheck(linked=True, pending=False, overdefined=False)


SOURCE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(5.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(20.0 * mm, 15.0 * mm, name='O')
    C1 = sk.circle(O, 5.0 * mm, name='C1')
    return sk
'''

UNNAMED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    sk.line(A, B)
    return sk
'''

NAMED_LINE = '''\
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


@pytest.fixture(autouse=True)
def _isolate_sketch_snap_settings(tmp_path, monkeypatch):
    """#3460: do not share QSettings('Kenforma', 'Kenforma') across xdist."""
    from PyQt6.QtCore import QSettings

    settings_file = tmp_path / 'kenforma.ini'
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    store.setValue(SKETCH_SNAP_SETTING, True)
    store.sync()
    monkeypatch.setattr(
        KenformaMainWindow, '_settings', lambda self: store)
    monkeypatch.setattr(
        'kenforma.ui.settings.app_settings', lambda factory=None: store)
    return store


def _window():
    # Snap comes from construct-time ``_settings()``. The autouse
    # fixture seeds True on a tmp ini. Do not call set_sketch_snap
    # here: that hid the #3460 construct-time read (review T1).
    window = KenformaMainWindow()
    window.resize(800, 600)
    window._last_part = object()
    window._run_now = lambda: None
    # The live overlay refresh and DOF diagnosis paint the GL widget.
    # Offscreen that aborts the interpreter; the write path is the
    # contract these tests cover.
    window._refresh_overlay_lines = lambda: None
    window._snap_link_check = _linked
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


def _sit(window, source=SOURCE):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)
    placed = place_on_standard('xy')
    entities = overlay_entities(source, placed)
    window._viewport.set_overlay_lines(entities)
    return entities


def _named(entities, cls, name):
    return next(
        item for item in entities
        if isinstance(item, cls) and item.name == name)


def _last_form_a_line_var(source, func_name='profile'):
    import ast
    tree = ast.parse(source)
    func = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == func_name)
    var = None
    for stmt in func.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target, call = stmt.targets[0], stmt.value
        if not (isinstance(target, ast.Name)
                and isinstance(call, ast.Call)
                and isinstance(call.func, ast.Attribute)
                and call.func.attr == 'line'):
            continue
        if any(kw.arg == 'name' for kw in call.keywords):
            continue
        var = target.id
    return var


def _live_line_bound_by(source, variable, func_name='profile'):
    """Resolve ``variable`` to the live line via assignment lineno."""
    import ast
    from kenforma.ui.sketch_emit import _auto_names_in
    from kenforma.units import execute_kenforma_source

    tree = ast.parse(source)
    func = next(
        node for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name == func_name)
    autos = _auto_names_in(func)
    lineno = None
    for stmt in func.body:
        if not isinstance(stmt, ast.Assign) or len(stmt.targets) != 1:
            continue
        target = stmt.targets[0]
        if isinstance(target, ast.Name) and target.id == variable:
            lineno = int(
                getattr(stmt.value, 'lineno', 0) or stmt.lineno or 0)
            break
    assert lineno is not None
    kernel = autos[lineno]
    sketch = execute_kenforma_source(source)[func_name]()
    return sketch._lines[kernel], kernel


def _emit_line(window, start, end, *, start_target=None, end_target=None,
               skip_start=False, skip_end=False):
    writes = []
    real = window._editor.replace_spans

    def counted(spans, *args, **kwargs):
        writes.append(list(spans))
        return real(spans, *args, **kwargs)

    window._editor.replace_spans = counted
    viewport = window._viewport
    viewport._snap_skip_start = skip_start
    viewport._snap_skip_end = skip_end
    viewport._snap_start_target = start_target
    viewport._snap_end_target = end_target
    stroke = SketchStroke('line', start, end)
    viewport.sketchDrawn.emit(stroke)
    window._editor.replace_spans = real
    return writes


def test_endpoint_reuses_the_point_in_one_undo_step(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        before = window._editor.text()
        writes = _emit_line(
            window, target.uv, (0.010, 0.010), start_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert 'sk.line(B, ' in text
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def _foreign_false_store(tmp_path):
    from PyQt6.QtCore import QSettings

    foreign = QSettings(str(tmp_path / 'foreign.ini'), QSettings.Format.IniFormat)
    foreign.setValue(SKETCH_SNAP_SETTING, False)
    foreign.sync()
    return foreign


def test_window_helper_does_not_force_snap_on():
    """T1: ``_window()`` must not hide the construct-time snap read."""
    import inspect

    src = inspect.getsource(_window)
    assert 'set_sketch_snap(True)' not in src


def test_a_foreign_sketchsnap_false_does_not_unsnap_this_window(
        qapp, tmp_path):
    """#3460 pin: another store's False must not drop reuse.

    The autouse tmp ini is True. A second tmp ini is False and is
    not bound to this window. Mutant: bind construct to that False
    store (see ``test_dropping_the_isolated_store_unsnaps_the_write``).
    """
    _foreign_false_store(tmp_path)
    window = _window()
    try:
        assert window._viewport.sketch_snap is True
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, target.uv, (0.010, 0.010), start_target=target)
        assert len(writes) == 1
        assert 'sk.line(B, ' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_dropping_the_isolated_store_unsnaps_the_write(
        qapp, tmp_path, monkeypatch):
    """Mutant of the #3460 pin: construct from a False tmp store.

    Goes red if ``_window()`` still forces ``set_sketch_snap(True)``
    after construct (review T1). The isolated-store pin above would
    then stay green with the race still present.
    """
    foreign = _foreign_false_store(tmp_path)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: foreign)
    monkeypatch.setattr(
        'kenforma.ui.settings.app_settings', lambda factory=None: foreign)
    window = _window()
    try:
        assert window._viewport.sketch_snap is False
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        _emit_line(window, target.uv, (0.010, 0.010), start_target=target)
        assert 'sk.line(B, ' not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_relations_refresh_during_snap_write_still_reuses_the_point(qapp):
    """#3490/#3492 pin: panel refresh must not race the snap write.

    Forces ``_refresh_relations_panel`` and findings chrome to run
    inside ``replace_spans``. Mutant: a refresh that rewrites the
    buffer or drops the injected target loses ``sk.line(B, ``.
    """
    window = _window()
    try:
        entities = _sit(window)
        window._show_relations_panel()
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        real = window._editor.replace_spans
        seen = []

        def interleaved(spans, *args, **kwargs):
            seen.append('before')
            window._refresh_relations_panel(keep_scope=True)
            chrome = getattr(window, '_on_relations_findings_chrome', None)
            if callable(chrome):
                chrome()
            result = real(spans, *args, **kwargs)
            window._refresh_relations_panel(keep_scope=True)
            if callable(chrome):
                chrome()
            seen.append('after')
            return result

        window._editor.replace_spans = interleaved
        try:
            writes = _emit_line(
                window, target.uv, (0.010, 0.010), start_target=target)
        finally:
            window._editor.replace_spans = real
        assert writes
        assert seen == ['before', 'after']
        assert 'sk.line(B, ' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_centre_reuses_the_named_centre(qapp):
    window = _window()
    try:
        entities = _sit(window)
        circle = _named(entities, OverlayCircle, 'C1')
        target = snap_target_at(
            circle.center_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, (0.010, 0.010), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert 'O' in text.split('sk.line(')[-1]
        assert 'arc.center' not in text
    finally:
        closing(window, destroy=True)


def test_origin_writes_coincident(qapp):
    window = _window()
    try:
        entities = _sit(window)
        target = snap_target_at((0.0, 0.0), entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, (0.010, 0.010), (0.0, 0.0), end_target=target)
        assert len(writes) == 1
        assert 'sk.constrain(sk.coincident(' in window._editor.text()
        assert 'sk.origin)' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_midpoint_writes_the_relation_and_lands_exactly(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        mid = (
            (line.start_uv[0] + line.end_uv[0]) * 0.5,
            (line.start_uv[1] + line.end_uv[1]) * 0.5,
        )
        target = snap_target_at(mid, entities, px_per_m=DEFAULT_PX_PER_M)
        assert abs(target.uv[0] - mid[0]) < 1e-9
        writes = _emit_line(
            window, (0.010, 0.010), mid, end_target=target)
        assert len(writes) == 1
        assert 'sk.constrain(sk.midpoint(' in window._editor.text()
        assert 'L1)' in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_unnamed_line_is_named_in_a_non_overlapping_span(qapp):
    window = _window()
    try:
        entities = _sit(window, UNNAMED)
        line = next(item for item in entities if isinstance(item, OverlayLine))
        mid = (
            (line.start_uv[0] + line.end_uv[0]) * 0.5,
            (line.start_uv[1] + line.end_uv[1]) * 0.5,
        )
        target = snap_target_at(mid, entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, (0.010, 0.010), mid, end_target=target)
        assert len(writes) == 1
        spans = writes[0]
        assert len(spans) >= 2
        for i, left in enumerate(spans):
            for right in spans[i + 1:]:
                assert left[1] <= right[0] or right[1] <= left[0]
        text = window._editor.text()
        assert 'L0 = sk.line(A, B)' in text
        live, kernel = _live_line_bound_by(text, 'L0')
        assert live.name == 'L0'
        assert kernel == 'L0'
    finally:
        closing(window, destroy=True)


def test_ctrl_writes_raw_coordinates(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        raw = (line.end_uv[0] + 0.003, line.end_uv[1] + 0.003)
        writes = _emit_line(
            window, (0.010, 0.010), raw, end_target=None, skip_end=True)
        assert len(writes) == 1
        text = window._editor.text()
        body = text.split('def profile')[1]
        assert 'sk.constrain' not in body
        assert 'sk.line(B,' not in text
        assert ', B)' not in body
    finally:
        closing(window, destroy=True)


def test_s_toggles_and_snap_off_writes_no_relation(qapp):
    window = _window()
    try:
        entities = _sit(window)
        assert window._sketch_snap_action.isChecked() is True
        window._toggle_sketch_snap()
        assert window._sketch_snap_action.isChecked() is False
        assert window._viewport.sketch_snap is False
        assert window._statusbar._msg_label.text() == SNAP_OFF_STATUS
        overlay = _ensure_overlay(window._viewport)
        assert overlay.snap_off is True
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        _emit_line(window, (0.010, 0.010), target.uv, end_target=target)
        text = window._editor.text()
        body = text.split('def profile')[1]
        assert 'sk.constrain(sk.midpoint' not in body
        assert 'sk.constrain(sk.coincident' not in body
        assert 'sk.line(B,' not in text
        assert ', B)' not in body
        stored = window._settings().value(SKETCH_SNAP_SETTING)
        assert stored in (False, 'false')
        window._toggle_sketch_snap()
        assert window._sketch_snap_action.isChecked() is True
        window._toggle_sketch_snap()
        assert window._sketch_snap_action.isChecked() is False
        assert window._statusbar._msg_label.text() == SNAP_OFF_STATUS
    finally:
        closing(window, destroy=True)


def test_overdefine_writes_no_relation_and_shows_the_status(qapp):
    window = _window()
    try:
        entities = _sit(window)
        window._snap_link_check = lambda *_a, **_k: LinkCheck(
            linked=False, pending=False, overdefined=True)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        _emit_line(window, (0.010, 0.010), target.uv, end_target=target)
        assert window._statusbar._msg_label.text() == SNAP_OVERDEFINE_STATUS
        text = window._editor.text()
        # Reuse is dropped: a fresh point at the snapped coordinate.
        body = text.split('def profile')[1]
        assert 'sk.constrain(sk.coincident' not in body
        assert 'sk.line(B,' not in body
        assert ', B)' not in body
    finally:
        closing(window, destroy=True)


def test_a_stubbed_slow_check_shows_dof_pending(qapp):
    window = _window()
    try:
        entities = _sit(window)
        overlay = _ensure_overlay(window._viewport)
        window._snap_link_check = lambda *_a, **_k: LinkCheck(
            linked=True, pending=True, overdefined=False)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        _emit_line(window, (0.010, 0.010), target.uv, end_target=target)
        assert window._statusbar._msg_label.text() == SNAP_PENDING_CHIP
        assert overlay.snap_dof_pending is True
        text = window._editor.text()
        var = _last_form_a_line_var(text)
        assert var == 'line'
        assert f'{var} = sk.line(C, B)' in text
        live, kernel = _live_line_bound_by(text, var)
        assert live.name == 'L0'
        assert kernel == 'L0'
    finally:
        closing(window, destroy=True)


def test_dof_pending_clears_after_report_overdefine_unsnapped_and_drag(qapp):
    """§4.3: the pending chip hands back after the check or a non-pending write."""
    window = _window()
    try:
        entities = _sit(window)
        overlay = _ensure_overlay(window._viewport)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)

        window._snap_link_check = lambda *_a, **_k: LinkCheck(
            linked=True, pending=True, overdefined=False)
        _emit_line(window, (0.010, 0.010), target.uv, end_target=target)
        assert overlay.snap_dof_pending is True
        assert window._statusbar._msg_label.text() == SNAP_PENDING_CHIP
        # Wiring stubs ``_run_now``; the live path publishes 9c chrome
        # after that run, which must clear the pending chip.
        window._viewport._publish_dof_chrome()
        assert overlay.snap_dof_pending is False

        overlay.set_snap_dof_pending(True)
        window._editor.setText(SOURCE)
        window._snap_link_check = lambda *_a, **_k: LinkCheck(
            linked=False, pending=False, overdefined=True)
        _emit_line(window, (0.010, 0.010), target.uv, end_target=target)
        assert overlay.snap_dof_pending is False
        assert window._statusbar._msg_label.text() == SNAP_OVERDEFINE_STATUS

        overlay.set_snap_dof_pending(True)
        window._editor.setText(SOURCE)
        window._snap_link_check = _linked
        _emit_line(window, (0.010, 0.010), (0.020, 0.020))
        assert overlay.snap_dof_pending is False
        assert window._statusbar._msg_label.text() != SNAP_PENDING_CHIP

        overlay.set_snap_dof_pending(True)
        window._editor.setText(SOURCE)
        entities = overlay_entities(SOURCE, place_on_standard('xy'))
        line = _named(entities, OverlayLine, 'L1')
        point = _named(entities, OverlayPoint, 'O')
        target = snap_target_at(
            point.uv, entities, px_per_m=DEFAULT_PX_PER_M)
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        window._viewport.sketchSnapDragged.emit((drag, False))
        assert overlay.snap_dof_pending is False
        assert window._statusbar._msg_label.text() != SNAP_PENDING_CHIP
    finally:
        closing(window, destroy=True)


def test_endpoint_drag_snap(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        point = _named(entities, OverlayPoint, 'O')
        target = snap_target_at(
            point.uv, entities, px_per_m=DEFAULT_PX_PER_M)
        before = window._editor.text()
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        drag = EndpointDrag(
            line=line, role='end', point_name='B',
            from_uv=line.end_uv, target=target)
        window._viewport.sketchSnapDragged.emit((drag, False))
        assert len(writes) == 1
        assert 'sk.constrain(sk.coincident(B, O))' in window._editor.text()
        assert "sk.line(A, O" not in window._editor.text()
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_snap_action_is_checkable_with_a_magnet(qapp):
    window = _window()
    try:
        action = window._sketch_snap_action
        assert action.isCheckable() is True
        assert action.isChecked() is True
        assert not action.icon().isNull()
    finally:
        closing(window, destroy=True)


def test_s_toggles_snap_and_does_not_open_the_palette(qapp):
    from PyQt6.QtCore import QEvent, Qt
    from PyQt6.QtGui import QKeyEvent

    window = _window()
    try:
        _sit(window)
        opened = []
        window._open_command_palette = lambda: opened.append(True)
        palette = window._palette_s_shortcut
        assert palette is not None
        assert palette.isEnabled() is False
        filt = window._viewport_key_filter
        press = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_S,
            Qt.KeyboardModifier.NoModifier)
        assert filt.eventFilter(window._viewport, press) is True
        assert window._sketch_snap_action.isChecked() is False
        assert window._statusbar._msg_label.text() == SNAP_OFF_STATUS
        assert opened == []
        assert palette.isEnabled() is False
        press_again = QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_S,
            Qt.KeyboardModifier.NoModifier)
        assert filt.eventFilter(window._viewport, press_again) is True
        assert window._sketch_snap_action.isChecked() is True
        assert opened == []
    finally:
        closing(window, destroy=True)


def _mouse(kind, x, y, *, ctrl=False):
    from PyQt6.QtCore import QPointF, Qt
    from PyQt6.QtGui import QMouseEvent

    mods = (
        Qt.KeyboardModifier.ControlModifier if ctrl
        else Qt.KeyboardModifier.NoModifier)
    return QMouseEvent(
        kind, QPointF(x, y), QPointF(x, y),
        Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, mods)


def _drive_viewport_mouse(viewport, event):
    viewport._triad_press = lambda _e: False
    viewport._dof_chip_hit = lambda _e: False
    viewport._dof_remove_hit_index = lambda _e: None
    gl = getattr(viewport, '_gl_widget', None)
    assert gl is not None
    return viewport.eventFilter(gl, event)


def test_a_click_on_an_endpoint_is_not_a_drag(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        dot = type('Dot', (), {'role': 'end', 'uv': line.end_uv})()
        hover = type('Hover', (), {'entity': line, 'dot': dot})()
        viewport._endpoint_under = lambda _uv: hover
        viewport._uv_at_event = lambda _e: line.end_uv
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        before = window._editor.text()
        press = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        release = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 12.0, 12.0))
        # Select mode consumes the click. It must not start a drag write.
        assert press is True
        assert release is True
        assert writes == []
        assert window._editor.text() == before
        assert 'Snapped an endpoint.' not in window._statusbar._msg_label.text()
        assert [item.name for item in viewport.selected_overlay_lines] == ['B']
    finally:
        closing(window, destroy=True)


def test_endpoint_drag_through_real_events(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        point = _named(entities, OverlayPoint, 'O')
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        uvs = [line.end_uv]
        viewport._uv_at_event = lambda _e: uvs[-1]
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        uvs.append(point.uv)
        moved = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 24.0, 12.0))
        released = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 24.0, 12.0))
        assert moved is True
        assert released is True
        assert len(writes) == 1
        assert 'sk.constrain(sk.coincident(B, O))' in window._editor.text()
        assert "sk.line(A, O, name='L1')" not in window._editor.text()
        assert window._statusbar._msg_label.text() == 'Snapped an endpoint.'
    finally:
        closing(window, destroy=True)


def test_endpoint_drag_reaches_a_named_point_without_stubbing_hover(qapp):
    """Named point B sits on L1's end; the real hover must still start a drag."""
    from PyQt6.QtCore import QEvent
    from kenforma.ui.sketch_entity_feedback import entity_hover_at

    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        dest = _named(entities, OverlayPoint, 'O')
        hover = entity_hover_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        assert hover is not None
        assert getattr(hover.entity, 'name', '') == 'B'
        assert not isinstance(hover.entity, OverlayLine)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        uvs = [line.end_uv]
        viewport._uv_at_event = lambda _e: uvs[-1]
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        uvs.append(dest.uv)
        moved = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 24.0, 12.0))
        released = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 24.0, 12.0))
        assert moved is True
        assert released is True
        assert len(writes) == 1
        assert 'sk.constrain(sk.coincident(B, O))' in window._editor.text()
        assert "sk.line(A, O" not in window._editor.text()
    finally:
        closing(window, destroy=True)


def test_new_part_snap_links_without_calling_the_sketch(qapp):
    """File → New writes the sketch function but never calls it (QA #2947)."""
    from kenforma.ui.new_document import BLANK_PART_SOURCE

    window = _window()
    try:
        window._snap_link_check = None
        window._editor.setText(BLANK_PART_SOURCE)
        window._sketch_on_standard('xy')
        assert window._viewport.sketch_plane is not None
        _ensure_overlay(window._viewport)
        writes = _emit_line(window, (0.0, 0.0), (0.050, 0.020))
        assert len(writes) == 1
        first = window._editor.text()
        assert 'def sketch(' in first
        assert 'sketch()' not in first
        entities = overlay_entities(first, place_on_standard('xy'))
        assert not hasattr(entities, 'message')
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities if isinstance(item, OverlayLine))
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, (0.010, 0.010), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        body = text.split('def sketch')[1]
        var = _last_form_a_line_var(text, 'sketch')
        assert var == 'line_2'
        assert f'{var} = sk.line(C, B)' in body
        assert "D = sk.point(50.0 * mm, 20.0 * mm" not in text
        live, kernel = _live_line_bound_by(text, var, 'sketch')
        assert live.name == 'L1'
        assert kernel == 'L1'
    finally:
        closing(window, destroy=True)


def test_ctrl_skips_snap_through_real_events(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('line')
        uvs = [(0.010, 0.010)]
        viewport._uv_at_event = lambda _e: uvs[-1]
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        _drive_viewport_mouse(
            viewport,
            _mouse(QEvent.Type.MouseButtonPress, 10.0, 10.0, ctrl=True))
        uvs.append(line.end_uv)
        _drive_viewport_mouse(
            viewport,
            _mouse(QEvent.Type.MouseMove, 30.0, 10.0, ctrl=True))
        _drive_viewport_mouse(
            viewport,
            _mouse(QEvent.Type.MouseButtonRelease, 30.0, 10.0, ctrl=True))
        assert len(writes) == 1
        text = window._editor.text()
        body = text.split('def profile')[1]
        assert 'sk.constrain' not in body
        assert 'sk.line(B,' not in text
        assert ', B)' not in body
    finally:
        closing(window, destroy=True)


def test_window_covers_link_drag_and_zero_length_without_stubs(qapp):
    """One real window: snap link, named-point drag, and coord zero-length."""
    from PyQt6.QtCore import QEvent
    from kenforma.ui.new_document import BLANK_PART_SOURCE
    from kenforma.ui.sketch_entity_feedback import entity_hover_at

    window = _window()
    try:
        window._snap_link_check = None
        window._editor.setText(BLANK_PART_SOURCE)
        window._sketch_on_standard('xy')
        assert window._viewport.sketch_plane is not None
        _ensure_overlay(window._viewport)
        writes = _emit_line(window, (0.0, 0.0), (0.050, 0.020))
        assert len(writes) == 1
        first = window._editor.text()
        assert 'def sketch(' in first
        assert 'sketch()' not in first
        entities = overlay_entities(first, place_on_standard('xy'))
        assert not hasattr(entities, 'message')
        window._viewport.set_overlay_lines(entities)
        line = next(
            item for item in entities if isinstance(item, OverlayLine))
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, (0.010, 0.010), target.uv, end_target=target)
        assert len(writes) == 1
        linked = window._editor.text()
        body = linked.split('def sketch')[1]
        var = _last_form_a_line_var(linked, 'sketch')
        assert var == 'line_2'
        assert f'{var} = sk.line(C, B)' in body
        assert "D = sk.point(50.0 * mm, 20.0 * mm" not in linked
        live, kernel = _live_line_bound_by(linked, var, 'sketch')
        assert live.name == 'L1'
        assert kernel == 'L1'

        window._snap_link_check = _linked
        entities = _sit(window, SOURCE)
        line = _named(entities, OverlayLine, 'L1')
        dest = _named(entities, OverlayPoint, 'O')
        hover = entity_hover_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        assert hover is not None
        assert getattr(hover.entity, 'name', '') == 'B'
        assert not isinstance(hover.entity, OverlayLine)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        uvs = [line.end_uv]
        viewport._uv_at_event = lambda _e: uvs[-1]
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        writes = []
        real = window._editor.replace_spans

        def counted(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        uvs.append(dest.uv)
        moved = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 24.0, 12.0))
        released = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 24.0, 12.0))
        assert moved is True
        assert released is True
        assert len(writes) == 1
        assert 'sk.constrain(sk.coincident(B, O))' in window._editor.text()
        assert "sk.line(A, O" not in window._editor.text()
        window._editor.replace_spans = real

        on_origin = '''\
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
        entities = _sit(window, on_origin)
        line = _named(entities, OverlayLine, 'L1')
        origin = snap_target_at((0.0, 0.0), entities, px_per_m=DEFAULT_PX_PER_M)
        hover = entity_hover_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        assert not isinstance(getattr(hover, 'entity', None), OverlayLine)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        uvs = [line.end_uv]
        viewport._uv_at_event = lambda _e: uvs[-1]
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        writes = []

        def counted_zero(spans, *args, **kwargs):
            writes.append(list(spans))
            return real(spans, *args, **kwargs)

        window._editor.replace_spans = counted_zero
        before = window._editor.text()
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        uvs.append(origin.uv)
        moved = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 24.0, 12.0))
        released = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 24.0, 12.0))
        assert moved is True
        assert released is True
        assert writes == []
        assert window._editor.text() == before
        assert 'sk.constrain(sk.coincident(B, sk.origin))' not in before
        writes = _emit_line(
            window, origin.uv, origin.uv,
            start_target=origin, end_target=origin)
        assert writes == []
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_above_cap_chip_stays_pending_after_the_post_write_run(qapp):
    """Lead #2947: above the cap the point is linked and the chip stays pending."""
    from kenforma.ui.sketch_dof import (
        DOF_AUTO_DIAGNOSIS_MAX_ENTITIES, drawn_entity_count, sitting_sketch,
    )
    from kenforma.units import execute_kenforma_source

    lines = [
        'from kenforma.units import mm',
        'from kenforma.part import Part',
        "part = Part(name='plate')",
        '',
        '@part.sketch(part.XY_plane)',
        'def profile(sk):',
        "    A = sk.point(0.0 * mm, 0.0 * mm, name='A')",
        "    B = sk.point(40.0 * mm, 0.0 * mm, name='B')",
        "    L1 = sk.line(A, B, name='L1')",
    ]
    for i in range(DOF_AUTO_DIAGNOSIS_MAX_ENTITIES):
        lines.append(
            f'    sk.line(sk.point({i}.0 * mm, 10.0 * mm), '
            f'sk.point({i}.0 * mm, 11.0 * mm), name="E{i}")')
    lines += ['    return sk', 'profile()']
    source = '\n'.join(lines)

    window = _window()
    try:
        window._snap_link_check = None
        entities = _sit(window, source)
        overlay = _ensure_overlay(window._viewport)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        before = window._editor.text()
        writes = _emit_line(
            window, (0.010, 0.010), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        var = _last_form_a_line_var(text)
        assert var == 'line'
        assert f'{var} = sk.line(C, B)' in text
        runnable = text.replace('\nprofile()', '')
        live, kernel = _live_line_bound_by(runnable, var)
        assert live.name == 'L0'
        assert kernel == 'L0'
        assert window._statusbar._msg_label.text() == SNAP_PENDING_CHIP
        assert overlay.snap_dof_pending is True
        namespace = execute_kenforma_source(text)
        part = namespace['part']
        sketch = sitting_sketch(part, place_on_standard('xy'))
        assert sketch is not None
        assert drawn_entity_count(sketch) > DOF_AUTO_DIAGNOSIS_MAX_ENTITIES
        window._viewport._part = part
        window._viewport._dof.commit_stroke()
        window._viewport._dof.load_part(sketch)
        window._viewport._publish_dof_chrome()
        assert window._viewport._dof.chip_text() == SNAP_PENDING_CHIP
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_zero_length_snap_writes_nothing_through_the_window(qapp):
    window = _window()
    try:
        entities = _sit(window)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        before = window._editor.text()
        writes = _emit_line(
            window, target.uv, target.uv,
            start_target=target, end_target=target)
        assert writes == []
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


SHADOW = '''\
from kenforma.units import mm
from kenforma.part import Part

C = 40.0 * mm
part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    return sk
profile()
'''


def test_module_constant_is_not_shadowed_through_the_window(qapp):
    window = _window()
    try:
        entities = _sit(window, SHADOW)
        line = _named(entities, OverlayLine, 'L1')
        target = snap_target_at(
            line.end_uv, entities, px_per_m=DEFAULT_PX_PER_M)
        writes = _emit_line(
            window, (0.010, 0.010), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert '    C = sk.point(' not in text
        assert "    D = sk.point(10.0 * mm, 10.0 * mm, name='D')" in text
    finally:
        closing(window, destroy=True)


CROSS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(40.0 * mm, 10.0 * mm, name='B')
    C = sk.point(15.0 * mm, 0.0 * mm, name='C')
    D = sk.point(15.0 * mm, 35.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    return sk
'''

UNNAMED_CROSS = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(40.0 * mm, 10.0 * mm, name='B')
    C = sk.point(15.0 * mm, 0.0 * mm, name='C')
    D = sk.point(15.0 * mm, 35.0 * mm, name='D')
    sk.line(A, B)
    sk.line(C, D)
    return sk
'''


def test_intersection_writes_two_on_curve_in_one_undo_step(qapp):
    window = _window()
    try:
        entities = _sit(window, CROSS)
        target = snap_target_at(
            (0.015, 0.010), entities, px_per_m=DEFAULT_PX_PER_M)
        assert target is not None
        assert target.kind == KIND_INTERSECTION
        before = window._editor.text()
        writes = _emit_line(
            window, (0.010, 0.005), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert text.count('sk.on_curve(') == 2
        assert 'sk.on_curve(' in text and ', L1)' in text
        assert ', L2)' in text
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_on_curve_writes_one_relation_through_the_window(qapp):
    window = _window()
    try:
        entities = _sit(window, CROSS)
        target = snap_target_at(
            (0.028, 0.017), entities, px_per_m=DEFAULT_PX_PER_M)
        assert target is not None
        assert target.kind == KIND_ON_CURVE
        writes = _emit_line(
            window, (0.010, 0.005), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert text.count('sk.on_curve(') == 1
        assert ', L1)' in text
    finally:
        closing(window, destroy=True)


def test_unnamed_crossing_is_named_in_non_overlapping_spans(qapp):
    window = _window()
    try:
        entities = _sit(window, UNNAMED_CROSS)
        target = snap_target_at(
            (0.015, 0.010), entities, px_per_m=DEFAULT_PX_PER_M)
        assert target.kind == KIND_INTERSECTION
        writes = _emit_line(
            window, (0.010, 0.005), target.uv, end_target=target)
        assert len(writes) == 1
        spans = writes[0]
        assert len(spans) >= 2
        for i, left in enumerate(spans):
            for right in spans[i + 1:]:
                assert left[1] <= right[0] or right[1] <= left[0]
        text = window._editor.text()
        assert ' = sk.line(A, B)' in text
        assert ' = sk.line(C, D)' in text
        assert text.count('sk.on_curve(') == 2
    finally:
        closing(window, destroy=True)


def test_ctrl_skips_intersection(qapp):
    window = _window()
    try:
        _sit(window, CROSS)
        raw = (0.016, 0.011)
        writes = _emit_line(
            window, (0.010, 0.005), raw, end_target=None, skip_end=True)
        assert len(writes) == 1
        body = window._editor.text().split('def profile')[1]
        assert 'sk.on_curve' not in body
    finally:
        closing(window, destroy=True)


def test_overdefine_on_intersection_writes_no_relation(qapp):
    window = _window()
    try:
        entities = _sit(window, CROSS)
        window._snap_link_check = lambda *_a, **_k: LinkCheck(
            linked=False, pending=False, overdefined=True)
        target = snap_target_at(
            (0.015, 0.010), entities, px_per_m=DEFAULT_PX_PER_M)
        _emit_line(window, (0.010, 0.005), target.uv, end_target=target)
        assert window._statusbar._msg_label.text() == SNAP_OVERDEFINE_STATUS
        body = window._editor.text().split('def profile')[1]
        assert 'sk.on_curve' not in body
        assert '15.0 * mm, 10.0 * mm' in body
    finally:
        closing(window, destroy=True)


def _count_writes(window):
    writes = []
    real = window._editor.replace_spans

    def counted(spans, *args, **kwargs):
        writes.append(list(spans))
        return real(spans, *args, **kwargs)

    window._editor.replace_spans = counted
    return writes, real


def _arm_uv(viewport, start_uv):
    uvs = [start_uv]
    viewport._uv_at_event = lambda _e: uvs[-1]
    viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
    return uvs


def test_real_event_drag_own_interior_of_unnamed_line_moves_point(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        entities = _sit(window, UNNAMED)
        line = next(item for item in entities if isinstance(item, OverlayLine))
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        uvs = _arm_uv(viewport, line.end_uv)
        writes, _real = _count_writes(window)
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        uvs.append((0.010, 0.0))
        moved = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 24.0, 12.0))
        released = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 24.0, 12.0))
        assert moved is True
        assert released is True
        assert writes
        text = window._editor.text()
        assert ' = sk.line(A, B)' not in text
        assert 'sk.on_curve' not in text
        assert "B = sk.point(10.0 * mm, 0.0 * mm, name='B')" in text
    finally:
        closing(window, destroy=True)


def test_real_event_drag_own_interior_of_named_line_moves_point(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        entities = _sit(window, NAMED_LINE)
        line = _named(entities, OverlayLine, 'L1')
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('select')
        uvs = _arm_uv(viewport, line.end_uv)
        writes, _real = _count_writes(window)
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 12.0, 12.0))
        uvs.append((0.010, 0.0))
        moved = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 24.0, 12.0))
        released = _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 24.0, 12.0))
        assert moved is True
        assert released is True
        assert writes
        text = window._editor.text()
        assert "L1 = sk.line(A, B, name='L1')" in text
        assert 'sk.on_curve(B, L1)' not in text
        assert "B = sk.point(10.0 * mm, 0.0 * mm, name='B')" in text
    finally:
        closing(window, destroy=True)


def test_idle_line_body_is_not_an_on_curve_snap(qapp):
    window = _window()
    try:
        _sit(window, NAMED_LINE)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('line')
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
        viewport.set_sketch_tool('auto')
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
        viewport.set_sketch_tool('select')
        _uv, target = viewport._snap_uv((0.010, 0.0))
        assert target is None
    finally:
        closing(window, destroy=True)


def test_intersection_through_real_events(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        _sit(window, CROSS)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('line')
        uvs = _arm_uv(viewport, (0.030, 0.025))
        writes, _real = _count_writes(window)
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 10.0, 10.0))
        uvs.append((0.016, 0.011))
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 40.0, 10.0))
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 40.0, 10.0))
        assert len(writes) == 1
        text = window._editor.text()
        assert text.count('sk.on_curve(') == 2
        assert ', L1)' in text
        assert ', L2)' in text
    finally:
        closing(window, destroy=True)


def test_ctrl_skips_intersection_through_real_events(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        _sit(window, CROSS)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('line')
        uvs = _arm_uv(viewport, (0.030, 0.025))
        writes, _real = _count_writes(window)
        _drive_viewport_mouse(
            viewport,
            _mouse(QEvent.Type.MouseButtonPress, 10.0, 10.0, ctrl=True))
        uvs.append((0.016, 0.011))
        _drive_viewport_mouse(
            viewport,
            _mouse(QEvent.Type.MouseMove, 40.0, 10.0, ctrl=True))
        _drive_viewport_mouse(
            viewport,
            _mouse(QEvent.Type.MouseButtonRelease, 40.0, 10.0, ctrl=True))
        assert len(writes) == 1
        body = window._editor.text().split('def profile')[1]
        assert 'sk.on_curve' not in body
    finally:
        closing(window, destroy=True)


LINE_CIRCLE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 10.0 * mm, name='A')
    B = sk.point(60.0 * mm, 10.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    O = sk.point(30.0 * mm, 10.0 * mm, name='O')
    C1 = sk.circle(O, 12.0 * mm, name='C1')
    return sk
'''

ARC_ARC = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    O1 = sk.point(10.0 * mm, 20.0 * mm, name='O1')
    A1 = sk.arc(O1, 15.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    O2 = sk.point(30.0 * mm, 20.0 * mm, name='O2')
    A2 = sk.arc(O2, 15.0 * mm, 90.0 * degree, 90.0 * degree, name='A2')
    return sk
'''

LINE_CIRCLE_AT = (0.018, 0.010)
_CIRCLE_H = (0.015 ** 2 - 0.010 ** 2) ** 0.5
ARC_ARC_AT = (0.020, 0.020 + _CIRCLE_H)


def test_line_circle_writes_two_on_curve_in_one_undo_step(qapp):
    window = _window()
    try:
        entities = _sit(window, LINE_CIRCLE)
        target = snap_target_at(
            LINE_CIRCLE_AT, entities, px_per_m=DEFAULT_PX_PER_M)
        assert target is not None
        assert target.kind == KIND_INTERSECTION
        assert {target.line_name, target.other_name} == {'C1', 'L1'}
        before = window._editor.text()
        writes = _emit_line(
            window, (0.005, 0.025), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert text.count('sk.on_curve(') == 2
        assert ', L1)' in text and ', C1)' in text
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window, destroy=True)


def test_arc_arc_writes_two_on_curve_in_one_undo_step(qapp):
    window = _window()
    try:
        entities = _sit(window, ARC_ARC)
        target = snap_target_at(
            ARC_ARC_AT, entities, px_per_m=DEFAULT_PX_PER_M)
        assert target is not None
        assert target.kind == KIND_INTERSECTION
        assert {target.line_name, target.other_name} == {'A1', 'A2'}
        writes = _emit_line(
            window, (0.005, 0.005), target.uv, end_target=target)
        assert len(writes) == 1
        text = window._editor.text()
        assert text.count('sk.on_curve(') == 2
        assert ', A1)' in text and ', A2)' in text
    finally:
        closing(window, destroy=True)


def test_ctrl_skips_line_circle(qapp):
    window = _window()
    try:
        _sit(window, LINE_CIRCLE)
        raw = (LINE_CIRCLE_AT[0] + 0.001, LINE_CIRCLE_AT[1])
        writes = _emit_line(
            window, (0.005, 0.025), raw, end_target=None, skip_end=True)
        assert len(writes) == 1
        body = window._editor.text().split('def profile')[1]
        assert 'sk.on_curve' not in body
    finally:
        closing(window, destroy=True)


def test_overdefine_on_line_circle_writes_no_relation(qapp):
    window = _window()
    try:
        entities = _sit(window, LINE_CIRCLE)
        window._snap_link_check = lambda *_a, **_k: LinkCheck(
            linked=False, pending=False, overdefined=True)
        target = snap_target_at(
            LINE_CIRCLE_AT, entities, px_per_m=DEFAULT_PX_PER_M)
        _emit_line(window, (0.005, 0.025), target.uv, end_target=target)
        assert window._statusbar._msg_label.text() == SNAP_OVERDEFINE_STATUS
        body = window._editor.text().split('def profile')[1]
        assert 'sk.on_curve' not in body
        assert '18.0 * mm, 10.0 * mm' in body
    finally:
        closing(window, destroy=True)


def test_idle_circle_body_is_not_an_intersection_snap(qapp):
    window = _window()
    try:
        _sit(window, LINE_CIRCLE)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('line')
        viewport._sketch_px_per_m = lambda _uv: DEFAULT_PX_PER_M
        body = (0.030, 0.022)
        _uv, target = viewport._snap_uv(body)
        assert target is None or target.kind != KIND_INTERSECTION
        viewport.set_sketch_tool('auto')
        _uv, target = viewport._snap_uv(body)
        assert target is None or target.kind != KIND_INTERSECTION
        viewport.set_sketch_tool('select')
        _uv, target = viewport._snap_uv(body)
        assert target is None or target.kind != KIND_INTERSECTION
    finally:
        closing(window, destroy=True)


def test_line_circle_through_real_events(qapp):
    from PyQt6.QtCore import QEvent

    window = _window()
    try:
        _sit(window, LINE_CIRCLE)
        viewport = window._viewport
        viewport.set_sketch_draw_mode(True)
        viewport.set_sketch_tool('line')
        uvs = _arm_uv(viewport, (0.005, 0.025))
        writes, _real = _count_writes(window)
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonPress, 10.0, 10.0))
        uvs.append((LINE_CIRCLE_AT[0] + 0.001, LINE_CIRCLE_AT[1]))
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseMove, 40.0, 10.0))
        _drive_viewport_mouse(
            viewport, _mouse(QEvent.Type.MouseButtonRelease, 40.0, 10.0))
        assert len(writes) == 1
        text = window._editor.text()
        assert text.count('sk.on_curve(') == 2
        assert ', L1)' in text and ', C1)' in text
    finally:
        closing(window, destroy=True)
