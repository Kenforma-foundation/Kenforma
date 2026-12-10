"""#3391 — sketch origin is pickable for Add Relation / Coincident.

Display-marked and listed in QUICK_XVFB_EXTRA. Draws a line, selects
an endpoint and the origin, and writes Coincident through the canvas
Add Relation row. The origin cannot be dragged or deleted.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, QSettings, Qt  # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent  # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMenu, QWidget  # noqa: E402

from kenforma.ui.gl.camera import OrbitCamera  # noqa: E402
from kenforma.ui.context_menu import TIP_SKETCH_ORIGIN_DELETE  # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow  # noqa: E402
from kenforma.ui.sketch_constraint import (  # noqa: E402
    OverlayLine, OverlayPoint, is_overlay_origin, overlay_entities,
)
from kenforma.ui.sketch_dimension_infer import HoverChoice  # noqa: E402
from kenforma.ui.sketch_draw import TOOL_SELECT, SketchStroke  # noqa: E402
from kenforma.ui.sketch_entity_feedback import (  # noqa: E402
    DEFAULT_PX_PER_M, entity_hover_at,
)
from kenforma.solver.solver import ConstraintSolver  # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay  # noqa: E402
from kenforma.units import execute_kenforma_source  # noqa: E402

pytestmark = pytest.mark.display


class _CameraGL(QWidget):
    def __init__(self):
        super().__init__()
        self._camera = OrbitCamera()

    def load_part(self, part, *, keep_camera: bool = False):
        del part, keep_camera
        return False

    def load_assembly(self, assembly, *, keep_camera: bool = False):
        del assembly, keep_camera
        return False


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp, tmp_path, monkeypatch):
    del qapp
    settings_file = tmp_path / 'kenforma.ini'
    projects = tmp_path / 'projects'
    projects.mkdir()
    (projects / '.git').mkdir()

    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    home = tmp_path / 'home'
    home.mkdir()
    monkeypatch.setattr(Path, 'home', classmethod(lambda cls: home))
    monkeypatch.delenv('XDG_CACHE_HOME', raising=False)
    monkeypatch.delenv('LOCALAPPDATA', raising=False)
    with without_gl():
        w = KenformaMainWindow()
    gl = _CameraGL()
    w._viewport._gl_widget = gl
    w._viewport._get_or_create_gl = lambda: gl
    w._run_timer.stop()
    recovery = getattr(w, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()
    yield w
    closing(w, destroy=True)


def _new(window):
    window._dirty = False
    window.new_document()
    window._run_timer.stop()
    recovery = getattr(window, '_recovery_timer', None)
    if recovery is not None:
        recovery.stop()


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


def _sit_and_draw(window):
    _new(window)
    window._sketch_on_standard('xy')
    window._finish_sketch_entry_camera()
    assert window._viewport.sketch_plane is not None
    _ensure_overlay(window._viewport)
    window._on_sketch_drawn(SketchStroke('line', (0.01, 0.02), (0.03, 0.02)))
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    window._enter_sketch_select()
    window._refresh_overlay_lines()
    assert window._viewport.sketch_tool == TOOL_SELECT
    viewport = window._viewport
    viewport._sketch_px_per_m = lambda _uv, _pos=None: DEFAULT_PX_PER_M
    return viewport


def _mouse(kind, pos, button=Qt.MouseButton.NoButton,
           buttons=Qt.MouseButton.NoButton,
           mods=Qt.KeyboardModifier.NoModifier):
    return QMouseEvent(kind, pos, pos, button, buttons, mods)


def _click(viewport, uv, *, mods=Qt.KeyboardModifier.NoModifier, pos=None):
    if pos is None:
        pos = QPointF(80.0, 80.0)
    viewport._uv_at_event = lambda _event: uv
    gl = viewport._gl_widget
    press = _mouse(
        QEvent.Type.MouseButtonPress, pos, Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton, mods)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, pos, Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton, mods)
    assert viewport.eventFilter(gl, press) is True
    assert viewport.eventFilter(gl, release) is True


def _row_title(action):
    widget = action.defaultWidget() if hasattr(action, 'defaultWidget') else None
    if widget is None:
        return action.text().replace('&', '')
    for child in widget.findChildren(QLabel):
        text = child.text()
        if not text:
            continue
        if child.alignment() & Qt.AlignmentFlag.AlignRight:
            continue
        return text
    return ''


def _trigger_add_relation(window, label):
    target = window._menu_target()
    entries = window._entries_for_target(target)
    menu = QMenu(window)
    row_choice = []
    window._fill_context_menu(menu, entries, {}, row_choice)
    add = None
    for action in menu.actions():
        submenu = action.menu()
        if submenu is None:
            continue
        if action.text().replace('&', '') == 'Add relation':
            add = submenu
            break
    assert add is not None, 'Add relation submenu missing'
    picked = None
    for action in add.actions():
        if _row_title(action) == label:
            picked = action
            break
    assert picked is not None, f'{label!r} missing from Add relation'
    assert picked.isEnabled() is True, f'{label} is disabled'
    picked.trigger()
    assert row_choice, f'{label} trigger() wrote no row_choice'
    window._act_on_viewport_entry(row_choice[0], target)
    return row_choice[0]


def _named_point(window, name):
    entities = overlay_entities(
        window._editor.text(), window._viewport.sketch_plane)
    return next(
        item for item in entities
        if isinstance(item, OverlayPoint) and item.name == name)


def _named_line(window, name):
    entities = overlay_entities(
        window._editor.text(), window._viewport.sketch_plane)
    return next(
        item for item in entities
        if isinstance(item, OverlayLine) and item.name == name)


def _origin(window):
    entities = overlay_entities(
        window._editor.text(), window._viewport.sketch_plane)
    return next(item for item in entities if is_overlay_origin(item))


def _mid(entity):
    start, end = entity.start_uv, entity.end_uv
    return ((start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5)


def _status(window):
    return window._statusbar._msg_label.text()


def _dof(window):
    from kenforma.solver.solver import entity_dof

    ns = execute_kenforma_source(window._editor.text())
    fn = ns.get('sketch') or ns.get('profile')
    assert callable(fn)
    report = entity_dof(fn())
    assert int(report.total_dof) >= 0, report
    return int(report.total_dof)


def _solve(text):
    ns = execute_kenforma_source(text)
    fn = ns.get('sketch') or ns.get('profile')
    assert callable(fn)
    solved = ConstraintSolver().solve(fn())
    assert solved.converged
    return solved


def _add_relation_menu(window):
    target = window._menu_target()
    entries = window._entries_for_target(target)
    menu = QMenu(window)
    window._fill_context_menu(menu, entries, {}, [])
    for action in menu.actions():
        submenu = action.menu()
        if submenu is None:
            continue
        if action.text().replace('&', '') == 'Add relation':
            return submenu
    raise AssertionError('Add relation submenu missing')


def _add_relation_labels(window):
    return [_row_title(action) for action in _add_relation_menu(window).actions()]


def _delete_action(window):
    target = window._menu_target()
    entries = window._entries_for_target(target)
    menu = QMenu(window)
    window._fill_context_menu(menu, entries, {}, [])
    for action in menu.actions():
        if _row_title(action) == 'Delete':
            return action
    raise AssertionError('Delete row missing')


def _select(viewport, *items):
    for index, item in enumerate(items):
        uv = item.uv if getattr(item, 'uv', None) is not None else _mid(item)
        mods = (Qt.KeyboardModifier.NoModifier if index == 0
                else Qt.KeyboardModifier.ShiftModifier)
        _click(viewport, uv, mods=mods, pos=QPointF(80.0 + 24.0 * index, 80.0))


def _press_delete(window, qapp):
    from kenforma.ui.viewport_keys import focus_is_text_editing

    window.show()
    window._editor.clearFocus()
    window._viewport.setFocus(Qt.FocusReason.OtherFocusReason)
    for _ in range(6):
        qapp.processEvents()
        if not focus_is_text_editing():
            break
        held = QApplication.focusWidget()
        if held is not None and held is window._editor:
            held.clearFocus()
    assert focus_is_text_editing() is False
    window.keyPressEvent(QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Delete,
        Qt.KeyboardModifier.NoModifier))
    qapp.processEvents()


def test_add_relation_coincident_with_origin_writes_and_solves(window):
    """Draw a line, pick an endpoint and the origin, write Coincident."""
    viewport = _sit_and_draw(window)
    a = _named_point(window, 'A')
    origin = _origin(window)
    hover = entity_hover_at((0.0, 0.0), viewport.overlay_entities,
                            px_per_m=DEFAULT_PX_PER_M)
    assert hover is not None
    assert is_overlay_origin(hover.entity)
    assert hover.status == 'Origin'
    viewport.apply_entity_hover_uv((0.0, 0.0))
    assert is_overlay_origin(getattr(viewport.entity_hover, 'entity', None))

    _click(viewport, a.uv)
    _click(
        viewport, origin.uv,
        mods=Qt.KeyboardModifier.ShiftModifier, pos=QPointF(120.0, 80.0))
    names = {item.name for item in viewport.selected_overlay_lines}
    assert 'A' in names
    assert 'origin' in names
    viewport._last_menu_overlay = a
    _trigger_add_relation(window, 'Coincident')
    text = window._editor.text()
    assert 'sk.constrain(sk.coincident(A, sk.origin))' in text
    assert 'sk.coincident(sk.origin, A)' not in text
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    ns = execute_kenforma_source(text)
    fn = ns.get('sketch') or ns.get('profile')
    assert callable(fn)
    solved = ConstraintSolver().solve(fn())
    assert solved.converged
    ax, ay = solved.positions['A']
    bx, by = solved.positions['B']
    assert abs(float(ax)) < 1e-9
    assert abs(float(ay)) < 1e-9
    assert abs(float(bx) - 0.03) < 1e-6
    assert abs(float(by) - 0.02) < 1e-6


MOVED = (
    '✗ The sketch origin cannot be moved. '
    'Drag a sketched endpoint, not the origin.')
DELETED = (
    '✗ The sketch origin cannot be deleted. '
    'Select a sketched point, line, arc, or circle.')


def _aim(window, entity, selected):
    viewport = window._viewport
    viewport.set_selected_overlay_lines(tuple(selected))
    viewport._last_menu_overlay = entity


def _first_line(window):
    entities = overlay_entities(
        window._editor.text(), window._viewport.sketch_plane)
    return next(item for item in entities if isinstance(item, OverlayLine))


def _box_select(viewport, lo, hi):
    u0, u1 = (min(lo[0], hi[0]), max(lo[0], hi[0]))
    v0, v1 = (min(lo[1], hi[1]), max(lo[1], hi[1]))
    picked = []
    for item in viewport.overlay_entities or ():
        spots = []
        if getattr(item, 'uv', None) is not None:
            spots.append(item.uv)
        if getattr(item, 'start_uv', None) is not None:
            spots.append(item.start_uv)
            spots.append(item.end_uv)
        if any(u0 <= u <= u1 and v0 <= v <= v1 for u, v in spots):
            picked.append(item)
    viewport.set_selected_overlay_lines(tuple(picked))
    viewport._last_menu_overlay = None
    return picked


def test_origin_cannot_be_dragged(window):
    viewport = _sit_and_draw(window)
    before = window._editor.text()
    origin = _origin(window)
    _click(viewport, origin.uv)
    gl = viewport._gl_widget
    viewport._uv_at_event = lambda _event: (0.0, 0.0)
    start = QPointF(80.0, 80.0)
    end = QPointF(140.0, 140.0)
    press = _mouse(
        QEvent.Type.MouseButtonPress, start, Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton)
    move = _mouse(
        QEvent.Type.MouseMove, end, Qt.MouseButton.NoButton,
        Qt.MouseButton.LeftButton)
    release = _mouse(
        QEvent.Type.MouseButtonRelease, end, Qt.MouseButton.LeftButton,
        Qt.MouseButton.NoButton)
    viewport.eventFilter(gl, press)
    viewport._uv_at_event = lambda _event: (0.04, 0.04)
    viewport.eventFilter(gl, move)
    viewport.eventFilter(gl, release)
    assert window._editor.text() == before
    assert _status(window) == MOVED
    assert 'The sketch origin cannot be moved.' in _status(window)


def test_origin_cannot_be_deleted(window):
    viewport = _sit_and_draw(window)
    origin = _origin(window)
    _click(viewport, origin.uv)
    viewport._last_menu_overlay = origin
    before = window._editor.text()
    window._delete_sketch_entity()
    assert window._editor.text() == before
    assert _status(window) == DELETED
    delete = _delete_action(window)
    assert delete.toolTip() == TIP_SKETCH_ORIGIN_DELETE
    assert delete.isEnabled() is False
    assert 'sk.line' in before


@pytest.mark.parametrize('label, picks, needle', [
    ('Midpoint', ('origin', 'line'), 'sk.constrain(sk.midpoint(sk.origin, '),
    ('Distance', ('A', 'origin'), 'sk.distance('),
    ('Horizontal', ('origin', 'line'), 'sk.constrain(sk.horizontal('),
    ('Vertical', ('origin', 'line'), 'sk.constrain(sk.vertical('),
    ('Symmetric', ('origin', 'C', 'line'), 'sk.symmetric('),
])
def test_origin_relations_write_runnable_code(window, label, picks, needle):
    _sit_and_draw(window)
    if 'C' in picks:
        window._on_sketch_drawn(SketchStroke('line', (0.02, 0.04), (0.04, 0.04)))
        result = getattr(window, '_mate_result', None)
        assert result is not None and result.success
        window._refresh_overlay_lines()
    named = {
        'origin': _origin(window),
        'A': _named_point(window, 'A'),
        'line': _first_line(window),
    }
    if 'C' in picks:
        named['C'] = _named_point(window, 'C')
    selected = tuple(named[name] for name in picks)
    aim = named['line'] if label in ('Horizontal', 'Vertical') else selected[0]
    _aim(window, aim, selected)
    labels = _add_relation_labels(window)
    assert label in labels, labels
    _trigger_add_relation(window, label)
    text = window._editor.text()
    assert needle in text
    if label not in ('Horizontal', 'Vertical'):
        assert 'sk.origin' in text
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    _solve(text)


def test_fix_is_not_offered_for_the_origin_alone(window):
    _sit_and_draw(window)
    origin = _origin(window)
    a = _named_point(window, 'A')
    _aim(window, origin, (origin,))
    assert 'Fix' not in _add_relation_labels(window)
    _aim(window, origin, (origin, a))
    assert 'Fix' in _add_relation_labels(window)
    before = window._editor.text()
    _trigger_add_relation(window, 'Fix')
    text = window._editor.text()
    assert text != before
    assert 'sk.constrain(sk.fixed_point(A))' in text
    assert 'sk.fixed_point(sk.origin)' not in text
    assert text.count('sk.fixed_point') == 1
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    _solve(text)


def test_coincident_to_origin_drops_dof_by_two_and_undo_restores(window):
    _sit_and_draw(window)
    before = window._editor.text()
    before_dof = _dof(window)
    a = _named_point(window, 'A')
    origin = _origin(window)
    _aim(window, a, (a, origin))
    _trigger_add_relation(window, 'Coincident')
    text = window._editor.text()
    assert 'sk.constrain(sk.coincident(A, sk.origin))' in text
    assert _dof(window) == before_dof - 2
    assert window._apply_source_undo() is True
    assert window._editor.text() == before


def test_box_select_plus_delete_keeps_the_origin(window, qapp):
    viewport = _sit_and_draw(window)
    origin = _origin(window)
    picked = _box_select(viewport, (-0.01, -0.01), (0.05, 0.05))
    names = {getattr(item, 'name', '') for item in picked}
    assert origin in picked
    assert 'origin' in names
    assert any(isinstance(item, OverlayLine) for item in picked)
    assert viewport._last_menu_overlay is None
    _press_delete(window, qapp)
    text = window._editor.text()
    assert 'sk.line' not in text
    assert is_overlay_origin(_origin(window))
    assert 'cannot be deleted' not in _status(window).lower()
    entities = overlay_entities(text, viewport.sketch_plane)
    assert any(is_overlay_origin(item) for item in entities)
    assert not any(isinstance(item, OverlayLine) for item in entities)


def test_smart_dimension_endpoint_to_origin_writes_distance(window):
    viewport = _sit_and_draw(window)
    a = _named_point(window, 'A')
    origin = _origin(window)
    viewport.set_selected_overlay_lines((a, origin))
    assert window._start_smart_dimension() is True
    session = window._smart_session
    assert session.state == 'placing'
    session.press(HoverChoice(), (0.02, 0.03))
    assert session.state == 'value'
    window._smart_dimension_commit()
    text = window._editor.text()
    assert 'sk.distance(A, sk.origin)' in text or (
        'sk.distance(sk.origin, A)' in text)
    assert "name='origin'" not in text
    result = getattr(window, '_mate_result', None)
    assert result is not None and result.success
    _solve(text)
