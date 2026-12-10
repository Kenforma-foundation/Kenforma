"""
Sketch tools from the canvas, on a window.

The right-click rows are dispatched by key. Nothing here opens the
menu bar, the toolbar, or the command palette. Screenshots of each
step are grabbed from the window.
"""

from __future__ import annotations

import os

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, mark_reusable, reset_main_window, unmark_reusable

require_editor_qt()

from PyQt6.QtCore import QEvent, Qt                       # noqa: E402
from PyQt6.QtGui import QKeyEvent                          # noqa: E402
from PyQt6.QtWidgets import QApplication, QLabel, QMenu    # noqa: E402

from kenforma.ui.context_menu import (                     # noqa: E402
    EMPTY, Target,
)
from kenforma.ui.mainwindow import KenformaMainWindow      # noqa: E402
from kenforma.ui.sketch_constraint import (                # noqa: E402
    OverlayCircle, OverlayLine, OverlayPoint, overlay_entities,
)
from kenforma.ui.sketch_dimension_infer import (           # noqa: E402
    HoverChoice, HoverHit,
)
from kenforma.ui.sketch_emit import SourceEdit             # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(autouse=True)
def _restore_incoming_chrome():
    """Leave the app font and sheet as this test found them (l39_153).

    A later file on the same hw worker inherits whatever chrome a test
    leaves behind; restore the incoming font and sheet, not a default.
    """
    from PyQt6.QtGui import QFont
    from PyQt6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    font, sheet = QFont(app.font()), app.styleSheet()
    yield
    app.setStyleSheet(sheet)
    app.setFont(font)
    app.processEvents()


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture(scope='module', autouse=True)
def _hold_shared_window(qapp):
    global _SHARED_WINDOW
    window = KenformaMainWindow()
    window.resize(1200, 800)
    mark_reusable(window)
    _SHARED_WINDOW = window
    yield
    unmark_reusable(window)
    closing(window)
    _SHARED_WINDOW = None


_SHARED_WINDOW = None


def _shots_dir(tmp_path):
    override = os.environ.get('KENFORMA_SHOTS_DIR', '').strip()
    if override:
        os.makedirs(override, exist_ok=True)
        return override
    return str(tmp_path)


PART = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name="plate")

@part.sketch(part.XY_plane)
def profile(sk):
    return sk
'''

LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(10.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    CL = sk.construction(L1, name='CL')
    return sk
'''

ALREADY_FIXED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    P1 = sk.point(5.0 * mm, 4.0 * mm, name='P1')
    P2 = sk.point(15.0 * mm, 4.0 * mm, name='P2')
    L1 = sk.line(P1, P2)
    sk.constrain(sk.fixed_point(P1))
    return sk
'''

ALREADY_FIXED_LINE = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    P1 = sk.point(5.0 * mm, 4.0 * mm, name='P1')
    P2 = sk.point(15.0 * mm, 4.0 * mm, name='P2')
    L1 = sk.line(P1, P2)
    sk.constrain(sk.fixed_point(P1))
    sk.constrain(sk.fixed_point(P2))
    return sk
'''

CIRCLE = '''\
from kenforma.units import mm, degree
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    O = sk.point(10.0 * mm, 8.0 * mm, name='O')
    C1 = sk.circle(O, 4.0 * mm, name='C1')
    A1 = sk.arc(O, 6.0 * mm, 0.0 * degree, 90.0 * degree, name='A1')
    return sk
'''


def _window():
    window = _SHARED_WINDOW
    reset_main_window(window)
    window.resize(1200, 800)
    window._last_part = object()
    window._run_now = lambda: None
    return window


def _sit(window, source=PART):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    assert window._menu_state().sketch_active is True


def _row_title(action):
    """The row's own title label, not the right-aligned shortcut cell."""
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
    """Build the canvas QMenu and ``trigger()`` Add relation › ``label``."""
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


def _entry(window, label):
    target = window._menu_target()
    if getattr(window._viewport, 'last_menu_overlay', None) is None:
        target = Target(EMPTY)
    entries = window._entries_for_target(target)
    return next(entry for entry in entries if entry.label == label)


def _shot(window, name, tmp_path):
    window.show()
    QApplication.processEvents()
    path = os.path.join(_shots_dir(tmp_path), name)
    assert window.grab().save(path)
    return path


def _drag(window, start, end):
    session = window._viewport._draw_session
    assert session is not None
    session.press(start, (0.0, 0.0))
    session.move(end, (80.0, 60.0))
    stroke = session.release(end, (80.0, 60.0))
    assert stroke is not None
    window._on_sketch_drawn(stroke)
    return stroke


_MENU_QSS = """
QWidget { background-color: #1e1e2e; color: #cdd6f4; }
QMenuBar { background-color: #181825; color: #cdd6f4; }
QMenu {
    background-color: #181825;
    color: #cdd6f4;
    border: 1px solid #45475a;
}
QMenu::item:selected { background-color: #313244; }
QMenu::separator { height: 1px; background: #313244; margin: 3px 8px; }
"""


def _apply_menu_style(qapp):
    if 'QMenu::separator' not in (qapp.styleSheet() or ''):
        qapp.setStyleSheet((qapp.styleSheet() or '') + _MENU_QSS)


def _visible_menu(window):
    from PyQt6.QtWidgets import QMenu

    for child in window.findChildren(QMenu):
        if child.isVisible():
            return child
    return None


def _sketch_plane_menu(window):
    for top in window.menuBar().actions():
        menu = top.menu()
        if menu is None:
            continue
        for action in menu.actions():
            text = action.text().replace('&', '')
            if text.startswith('Sketch on'):
                return action.menu()
    return None


def test_the_ring_and_the_menu_are_on_screen(qapp, tmp_path):
    """The compass, the real canvas QMenu, and the menubar Sketch menu."""
    from PyQt6.QtCore import QPoint
    from PyQt6.QtGui import QCursor
    from PyQt6.QtWidgets import QMenu, QToolButton

    from kenforma.ui.context_menu import toolbar_entries
    from kenforma.ui.radial_menu import RadialMenu

    _apply_menu_style(qapp)
    window = _window()
    try:
        _sit(window)
        window.show()
        QApplication.processEvents()
        entries = window._viewport_ring_entries()
        ring = RadialMenu(entries, window)
        QCursor.setPos(600, 400)
        ring.open_at(QPoint(600, 400))
        QApplication.processEvents()
        _shot(ring, 's2r-final-ring.png', tmp_path)
        ring.dismiss()

        target = window._menu_target()
        state = window._menu_state_for(target)
        bar = toolbar_entries(target, state)
        assert bar == []
        rows = window._entries_for_target(target)
        menu = QMenu(window)
        window._add_context_toolbar(menu, bar)
        window._fill_context_menu(menu, rows, {}, [])
        assert menu.findChildren(QToolButton) == []
        menu.popup(QPoint(80, 80))
        QApplication.processEvents()
        holders = [action for action in menu.actions()
                   if not action.isSeparator()]
        first = holders[0]
        menu.setActiveAction(first)
        row = first.defaultWidget()
        if row is not None:
            row.setStyleSheet('background: #313244;')
        QApplication.processEvents()
        grabbed = menu.grab()
        assert grabbed.width() > 100
        assert grabbed.height() > 100
        shots = _shots_dir(tmp_path)
        assert grabbed.save(os.path.join(shots, 's2r-final-canvas-menu-hover.png'))
        menu.close()

        sketch_menu = _sketch_plane_menu(window)
        assert sketch_menu is not None
        sketch_menu.popup(QPoint(200, 80))
        QApplication.processEvents()
        bar_grab = sketch_menu.grab()
        assert bar_grab.width() > 100
        assert bar_grab.height() > 100
        assert bar_grab.save(os.path.join(shots, 's2r-final-sketch-menubar.png'))
        sketch_menu.close()
    finally:
        closing(window)


def test_a_click_outside_the_selection_replaces_it(qapp):
    window = _window()
    try:
        _sit(window, LINE)
        placed = window._viewport.sketch_plane
        line = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        other = OverlayLine('L2', 'B', 'C', (0.01, 0.0), (0.02, 0.0))
        window._viewport.set_selected_overlay_lines((line, other))
        window._viewport._last_menu_overlay = line
        window._adopt_sketch_click(Target('sketch_entity', identifier=line.key))
        assert [item.key for item in window._viewport.selected_overlay_lines] == [
            line.key, other.key]
        window._viewport.set_selected_overlay_lines((other,))
        window._adopt_sketch_click(Target('sketch_entity', identifier=line.key))
        assert [item.key for item in window._viewport.selected_overlay_lines] == [
            line.key]
        assert window._viewport.sketch_plane is not None
    finally:
        closing(window)


def test_right_click_entries_draw_then_exit(qapp, tmp_path):
    """Rectangle, circle, one dimension, then Exit Sketch.

    Each tool is the canvas row, and it is still armed after the
    pick that used it.
    """
    window = _window()
    shots = []
    try:
        _sit(window)
        assert _entry(window, 'Line').enabled
        rectangle = _entry(window, 'Rectangle')
        window._act_on_viewport_entry(rectangle)
        assert window._viewport.sketch_tool == 'rectangle'
        _drag(window, (0.0, 0.0), (0.04, 0.03))
        assert window._viewport.sketch_tool == 'rectangle'
        assert window._viewport.smart_dimension is False
        assert window._viewport.trim_kind is None
        assert window._editor.text().count('sk.line(') == 4
        shots.append(_shot(window, 's2r-rectangle.png', tmp_path))

        window._act_on_viewport_entry(_entry(window, 'Circle'))
        assert window._viewport.sketch_tool == 'circle'
        _drag(window, (0.02, 0.02), (0.03, 0.02))
        assert window._viewport.sketch_tool == 'circle'
        assert 'sk.circle(' in window._editor.text()
        shots.append(_shot(window, 's2r-circle.png', tmp_path))

        window._act_on_viewport_entry(_entry(window, 'Smart Dimension'))
        assert window._viewport.smart_dimension is True
        line = next(
            entity for entity in window._viewport.overlay_entities
            if isinstance(entity, OverlayLine) and entity.start_uv
            and entity.end_uv)
        session = window._smart_session
        session.press(
            HoverChoice(hit=HoverHit(line.key, 'line', 1.0, line)),
            (0.02, 0.01))
        assert session.state == 'placing'
        session.press(HoverChoice(), (0.02, 0.02))
        assert session.state == 'value'
        window._smart_dimension_commit()
        assert 'sk.constrain(' in window._editor.text()
        assert window._viewport.smart_dimension is True
        shots.append(_shot(window, 's2r-dimension.png', tmp_path))

        window._act_on_viewport_entry(_entry(window, 'Exit Sketch'))
        assert window._viewport.sketch_plane is None
        assert window._viewport.smart_dimension is False
        assert window._menu_state().sketch_active is False
        labels = [
            entry.label for entry in window._entries_for_target(Target(EMPTY))]
        assert 'Line' not in labels
        assert labels[0] == 'Fit to view'
        text = window._editor.text()
        assert text.count('sk.line(') == 4
        assert 'sk.circle(' in text
        assert 'sk.constrain(' in text
        shots.append(_shot(window, 's2r-exit.png', tmp_path))
        assert len(shots) == 4
    finally:
        closing(window)


def test_trim_from_the_canvas_stays_until_esc(qapp, monkeypatch):
    window = _window()
    try:
        _sit(window, LINE)
        window._act_on_viewport_entry(_entry(window, 'Trim'))
        assert window._viewport.trim_kind == 'trim'

        def _trimmed(*_args, **_kwargs):
            return SourceEdit(
                text=window._editor.text(), call_line=1, summary='Trimmed.')

        monkeypatch.setattr(
            'kenforma.ui.sketch_trim.apply_edit', _trimmed)
        line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.01, 0.0))
        window._write_sketch_trim('trim', line, (0.0, 0.0))
        assert window._viewport.trim_kind == 'trim'
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.trim_kind is None
        assert window._viewport.sketch_plane is not None
    finally:
        closing(window)


def test_delete_is_one_undo_and_does_not_set_text(qapp):
    window = _window()
    try:
        _sit(window, LINE)
        placed = window._viewport.sketch_plane
        line = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        window._viewport._last_menu_overlay = line
        written = []
        real = window._editor.setText

        def trap(text):
            written.append(text)
            return real(text)

        window._editor.setText = trap
        before = window._editor.text()
        window._delete_sketch_entity()
        assert written == []
        after = window._editor.text()
        assert 'L1 = sk.line' not in after
        assert 'sk.construction' not in after
        assert 'sk.point' in after
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window)


def test_delete_cascades_constraints_in_one_undo(qapp):
    """B1. Constraints that name the entity go in the same replace_spans batch."""
    source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.length(L1) == 10.0 * mm)
    return sk
'''
    window = _window()
    try:
        _sit(window, source)
        placed = window._viewport.sketch_plane
        line = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        window._viewport._last_menu_overlay = line
        before = window._editor.text()
        window._delete_sketch_entity()
        after = window._editor.text()
        assert 'L1 = sk.line' not in after
        assert 'sk.horizontal' not in after
        assert 'sk.length' not in after
        assert "name='A'" in after
        assert window._statusbar._msg_label.text() == (
            'Deleted L1 and 2 constraints on it.')
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window)


def test_exit_mid_chain_drops_the_incomplete_and_keeps_the_line(qapp):
    """N1. Exit drops the stroke in progress. The line already written stays."""
    window = _window()
    try:
        _sit(window, LINE)
        before = window._editor.text()
        window._act_on_viewport_entry(_entry(window, 'Rectangle'))
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.04, 0.02), (40.0, 20.0))
        assert session.pending
        window._exit_sketch()
        assert window._editor.text() == before
        assert 'sk.line' in window._editor.text()
        assert window._viewport.sketch_plane is None
        assert window._viewport._draw_session is None or (
            not window._viewport._draw_session.pending)
    finally:
        closing(window)


def test_esc_keeps_the_tool_then_selects_and_stays(qapp):
    """First Esc cancels the stroke. Second returns to Select."""
    window = _window()
    try:
        _sit(window)
        window._act_on_viewport_entry(_entry(window, 'Rectangle'))
        session = window._viewport._draw_session
        session.press((0.0, 0.0), (0.0, 0.0))
        session.move((0.04, 0.03), (40.0, 30.0))
        assert session.pending
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.sketch_tool == 'rectangle'
        assert window._viewport._draw_session.pending is False
        assert window._viewport.sketch_plane is not None
        window.keyPressEvent(QKeyEvent(
            QEvent.Type.KeyPress, Qt.Key.Key_Escape,
            Qt.KeyboardModifier.NoModifier))
        assert window._viewport.sketch_tool == 'select'
        assert window._viewport.sketch_plane is not None
        assert window._menu_state().sketch_active is True
    finally:
        closing(window)


def test_end_chain_is_first_only_mid_chain(qapp):
    window = _window()
    try:
        _sit(window)
        labels = [entry.label for entry in window._entries_for_target(Target(EMPTY))]
        assert labels[0] == 'Line'
        assert 'End chain' not in labels
        window._act_on_viewport_entry(_entry(window, 'Line'))
        chained = [
            entry.label for entry in window._entries_for_target(Target(EMPTY))]
        assert chained[0] == 'End chain'
        window._act_on_viewport_entry(
            next(entry for entry in window._entries_for_target(Target(EMPTY))
                 if entry.label == 'End chain'))
        assert window._viewport.sketch_tool == 'select'
        assert window._viewport.sketch_plane is not None
        after = [
            entry.label for entry in window._entries_for_target(Target(EMPTY))]
        assert after[0] == 'Line'
        assert 'End chain' not in after
    finally:
        closing(window)


def test_ring_west_and_the_confirm_corner_are_one_exit(qapp):
    window = _window()
    try:
        _sit(window)
        calls = []
        window._exit_sketch = lambda: calls.append('exit')
        window._act_on_viewport_entry(_entry(window, 'Exit Sketch'))
        window._confirm_corner()
        assert calls == ['exit', 'exit']
        assert window._viewport.sketch_plane is not None
    finally:
        closing(window)


def test_add_relation_fix_on_a_point_is_one_undo(qapp):
    """Right-click a point → Add relation › Fix writes one undoable step."""
    window = _window()
    try:
        _sit(window, LINE)
        window._dirty = False
        window._update_title()
        placed = window._viewport.sketch_plane
        point = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayPoint) and entity.name == 'A')
        window._viewport._last_menu_overlay = point
        window._viewport.set_selected_overlay_lines((point,))
        before = window._editor.text()
        _trigger_add_relation(window, 'Fix')
        after = window._editor.text()
        assert 'sk.constrain(sk.fixed_point(A))' in after
        assert after != before
        assert window._dirty is True
        assert ' *' in window.windowTitle()
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window)


def test_add_relation_collinear_on_two_lines_is_one_undo(qapp):
    """Right-click two lines → Add relation › Collinear is one undoable step."""
    window = _window()
    try:
        _sit(window, LINE)
        window._dirty = False
        window._update_title()
        placed = window._viewport.sketch_plane
        entities = overlay_entities(window._editor.text(), placed)
        first = next(
            entity for entity in entities
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        second = next(
            entity for entity in entities
            if isinstance(entity, OverlayLine) and entity.name == 'L2')
        window._viewport._last_menu_overlay = first
        window._viewport.set_selected_overlay_lines((first, second))
        before = window._editor.text()
        _trigger_add_relation(window, 'Collinear')
        after = window._editor.text()
        assert 'sk.constrain(sk.collinear(L1, L2))' in after
        assert after != before
        assert window._dirty is True
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window)


def test_add_relation_fix_on_a_line_is_one_undo(qapp):
    """Right-click a line → Add relation › Fix fixes both ends, one undo."""
    window = _window()
    try:
        _sit(window, LINE)
        window._dirty = False
        window._update_title()
        placed = window._viewport.sketch_plane
        line = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        window._viewport._last_menu_overlay = line
        window._viewport.set_selected_overlay_lines((line,))
        before = window._editor.text()
        _trigger_add_relation(window, 'Fix')
        after = window._editor.text()
        assert 'sk.constrain(sk.fixed_point(A))' in after
        assert 'sk.constrain(sk.fixed_point(B))' in after
        assert after.count('sk.constrain(sk.fixed_point(') == 2
        assert after != before
        assert window._dirty is True
        assert ' *' in window.windowTitle()
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window)


def test_add_relation_fix_on_a_circle_is_one_undo(qapp):
    """Right-click a circle → Add relation › Fix pins the named centre."""
    window = _window()
    try:
        _sit(window, CIRCLE)
        window._dirty = False
        window._update_title()
        placed = window._viewport.sketch_plane
        circle = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayCircle) and entity.name == 'C1')
        window._viewport._last_menu_overlay = circle
        window._viewport.set_selected_overlay_lines((circle,))
        before = window._editor.text()
        _trigger_add_relation(window, 'Fix')
        after = window._editor.text()
        assert 'sk.constrain(sk.fixed_point(O))' in after
        assert 'arc.center' not in after
        assert after.count('sk.constrain(sk.fixed_point(') == 1
        assert after != before
        assert window._dirty is True
        window._editor.undo()
        assert window._editor.text() == before
    finally:
        closing(window)


def test_fix_on_already_fixed_line_does_not_dirty(qapp):
    """Fix on an already-fixed line writes nothing and stays clean."""
    window = _window()
    try:
        _sit(window, ALREADY_FIXED_LINE)
        window._dirty = False
        window._update_title()
        runs = []
        window._run_now = lambda: runs.append('run')
        placed = window._viewport.sketch_plane
        line = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        window._viewport._last_menu_overlay = line
        window._viewport.set_selected_overlay_lines((line,))
        before = window._editor.text()
        undo_before = (
            window._sketch_undo_depth,
            window._source_undo_available(),
        )
        title_before = window.windowTitle()
        _trigger_add_relation(window, 'Fix')
        assert window._editor.text() == before
        assert window._dirty is False
        assert ' *' not in window.windowTitle()
        assert window.windowTitle() == title_before
        assert window._statusbar._msg_label.text() == 'Already fixed on XY.'
        assert (
            window._sketch_undo_depth,
            window._source_undo_available(),
        ) == undo_before
        assert runs == []
    finally:
        closing(window)


def test_fix_on_already_fixed_point_does_not_dirty(qapp):
    """B1. Fix on an already-fixed point writes nothing and stays clean."""
    window = _window()
    try:
        _sit(window, ALREADY_FIXED)
        window._dirty = False
        window._update_title()
        runs = []
        window._run_now = lambda: runs.append('run')
        placed = window._viewport.sketch_plane
        point = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayPoint) and entity.name == 'P1')
        window._viewport._last_menu_overlay = point
        window._viewport.set_selected_overlay_lines((point,))
        before = window._editor.text()
        undo_before = (
            window._sketch_undo_depth,
            window._source_undo_available(),
        )
        title_before = window.windowTitle()
        _trigger_add_relation(window, 'Fix')
        assert window._editor.text() == before
        assert window._dirty is False
        assert ' *' not in window.windowTitle()
        assert window.windowTitle() == title_before
        assert window._statusbar._msg_label.text() == 'Already fixed on XY.'
        assert (
            window._sketch_undo_depth,
            window._source_undo_available(),
        ) == undo_before
        assert runs == []
    finally:
        closing(window)


def test_an_overlay_hit_is_the_entity_menu(qapp):
    window = _window()
    try:
        _sit(window, LINE)
        line = OverlayLine('L1', 'A', 'B', (0.0, 0.0), (0.01, 0.0))
        window._viewport._last_menu_overlay = line
        target = window._menu_target()
        assert target.kind == 'sketch_entity'
        from kenforma.ui.sketch_entity_feedback import menu_label_snapshot

        labels = menu_label_snapshot(window._entries_for_target(target))
        assert labels[0] == 'Dimension'
        assert labels[1:18] == (
            'Move Entities', '  Move Entities', '  Copy Entities',
            '  Rotate Entities', '  Scale Entities', '  Stretch Entities',
            'Modify', '  Mirror Entities', '  Offset Entities',
            '  Sketch Fillet', '  Sketch Chamfer', '  Trim here',
            '  Replace Entity',
            'Delete', 'Construction Geometry', 'Properties…',
            'Add relation')
    finally:
        closing(window)


@pytest.mark.real_qmenu_exec          # the QTimer below closes the real menu
def test_down_then_enter_starts_the_first_enabled_tool(qapp):
    """B1. Production menu has no toolbar strip. Down then Enter takes Line."""
    from PyQt6.QtCore import QPoint, QTimer
    from PyQt6.QtWidgets import QToolButton

    from kenforma.ui.context_menu import toolbar_entries

    window = _window()
    try:
        _sit(window)
        window._viewport._last_menu_overlay = None
        window._viewport._last_menu_pick = None
        target = window._menu_target()
        assert target.kind == EMPTY
        assert toolbar_entries(
            target, window._menu_state_for(target)) == []

        def press():
            menu = _visible_menu(window)
            if menu is None:
                return
            assert menu.findChildren(QToolButton) == []
            menu.setActiveAction(None)
            menu.keyPressEvent(QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Down,
                Qt.KeyboardModifier.NoModifier))
            menu.keyPressEvent(QKeyEvent(
                QEvent.Type.KeyPress, Qt.Key.Key_Return,
                Qt.KeyboardModifier.NoModifier))

        QTimer.singleShot(0, press)
        window._open_viewport_menu(QPoint(80, 80))
        assert window._viewport.sketch_tool == 'line'
    finally:
        closing(window)


def test_point_and_centerline_rows_are_live(qapp):
    """Point and Centerline fire the same starters as Line."""
    window = _window()
    try:
        _sit(window)
        entries = window._entries_for_target(Target(EMPTY))
        by_label = {entry.label: entry for entry in entries}
        assert by_label['Point'].enabled is True
        assert by_label['Centerline'].enabled is True
        assert by_label['Point'].tooltip == 'Point: place a sketch point'
        assert by_label['Centerline'].tooltip == (
            'Centerline: draw a construction line (features ignore it)')
        assert window._act_on_sketch_canvas('sketch_point') is True
        assert window._viewport.sketch_tool == 'point'
        assert window._act_on_sketch_canvas('sketch_centerline') is True
        assert window._viewport.sketch_tool == 'centerline'
    finally:
        closing(window)


def test_a_refused_ring_flick_keeps_the_armed_tool(qapp):
    """A disabled-slot flick shows the reason and leaves the tool."""
    from dataclasses import replace

    from PyQt6.QtCore import QPoint
    from PyQt6.QtWidgets import QToolTip

    from kenforma.ui.radial_menu_model import layout_slots, polar, ring_commit

    window = _window()
    try:
        _sit(window)
        window._act_on_viewport_entry(_entry(window, 'Line'))
        assert window._viewport.sketch_tool == 'line'
        slots = list(window._viewport_ring_entries())
        slots[1] = replace(
            slots[1], enabled=False,
            tooltip="Trim isn't in this build yet")
        action, _item, reason = ring_commit(
            layout_slots(slots), *polar(45.0, 90.0))
        assert action == 'refuse'
        assert reason == "Trim isn't in this build yet"
        window._show_sketch_ring_reason(reason, QPoint(120, 160))
        QApplication.processEvents()
        assert QToolTip.text() == "Trim isn't in this build yet"
        assert window._viewport.sketch_tool == 'line'
    finally:
        QToolTip.hideText()
        closing(window)


def test_the_sketch_menu_tools_use_the_canvas_glyphs(qapp):
    window = _window()
    try:
        by_key = dict(window._sketch_tool_actions)
        assert by_key['auto'].icon().isNull() is False
        assert by_key['rectangle'].icon().isNull() is False
        assert by_key['arc'].icon().isNull() is False
        assert window._sketch_dimension_action.icon().isNull() is False
        trim = dict(window._sketch_trim_actions)['trim']
        assert trim.icon().isNull() is False
        sizes = []
        for key, action in window._sketch_tool_actions:
            icon = action.icon()
            assert icon.isNull() is False, key
            pixmap = icon.pixmap(20, 20)
            assert pixmap.isNull() is False, key
            sizes.append((pixmap.width(), pixmap.height()))
        assert len(set(sizes)) == 1
    finally:
        closing(window)


def test_sketch_menu_offers_tangent(qapp):
    window = _window()
    try:
        by_key = dict(window._sketch_constraint_actions)
        assert 'tangent' in by_key
        assert by_key['tangent'].text() == '&Tangent'
    finally:
        closing(window)


def test_a_refused_delete_leaves_the_editor_text(qapp):
    source = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(10.0 * mm, 0.0 * mm, name='B')
    C = sk.point(10.0 * mm, 10.0 * mm, name='C')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    sk.constrain(sk.horizontal(L1))
    keep = L1
    return sk
'''
    window = _window()
    try:
        _sit(window, source)
        placed = window._viewport.sketch_plane
        first = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L1')
        second = next(
            entity for entity in overlay_entities(window._editor.text(), placed)
            if isinstance(entity, OverlayLine) and entity.name == 'L2')
        window._viewport.set_selected_overlay_lines((first, second))
        before = window._editor.text()
        window._delete_sketch_entity()
        assert window._editor.text() == before
        assert window._statusbar._msg_label.text() == (
            "✗ L1 is used in a way this edit can't follow. "
            "1 would go with it. Nothing was deleted. "
            "Change that use by hand, then delete it again.")
    finally:
        closing(window)
