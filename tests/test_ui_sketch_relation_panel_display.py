"""
Display/Delete Relations panel through a real KenformaMainWindow.

Display-marked and listed in QUICK_XVFB_EXTRA. Does not import
KenformaGLViewport. Chunk 4: Delete all, skip-and-count, Over-defining
filter, panel Delete-key multi-select, event-filter teardown.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, without_gl

require_editor_qt()

from PyQt6.QtCore import QEvent, QPointF, Qt                         # noqa: E402
from PyQt6.QtGui import QKeyEvent, QMouseEvent                      # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget                   # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow               # noqa: E402
from kenforma.ui.sketch_draw import TOOL_LINE                        # noqa: E402
from kenforma.ui.sketch_overlay import SketchOverlay                 # noqa: E402
from kenforma.ui.sketch_relation_panel import (                      # noqa: E402
    SketchRelationsPanel,
)
from kenforma.ui.sketch_dimension import WARNING_BADGE               # noqa: E402
from kenforma.ui.sketch_relations import (                           # noqa: E402
    DELETE_ALL_LABEL, DELETE_LABEL, DISPLAY_DELETE_RELATIONS_LABEL,
    EMPTY_ALL, EMPTY_DANGLING, EMPTY_SELECTED, EMPTY_SUPPRESSED,
    KEY_SHOW_IN_RELATIONS,
    KIND_DANGLING, KIND_OVER_DEFINING, KIND_SUPPRESSED, PANEL_TITLE,
    REPLACE_LABEL,
    SCOPE_ALL, SCOPE_SELECTED, SHOW_IN_RELATIONS_LABEL, STATUS_ALL,
    STATUS_SUPPRESSED, RESTORE_LABEL, SUPPRESS_LABEL, TIP_DELETE,
    TIP_DELETE_ALL, TIP_REPLACE, TIP_REPLACE_NEED_PICK, TIP_RESTORE,
    TIP_SUPPRESS,
    TYPE_ALL, TYPE_OVER_DEFINING, RelationEntity, RelationRow,
    relation_letter, relation_title, spec_relation_kind,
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
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L3 = sk.line(C, D, name='L3')
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.parallel(L1, L3))
    return sk
'''


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


def _window():
    window = KenformaMainWindow()
    window.resize(900, 640)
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
        gl = QWidget()
        viewport._gl_widget = gl
    gl._overlay = overlay
    return overlay


def _sit(window, source=SOURCE):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_plane is not None
    return _ensure_overlay(window._viewport)


def _isolate(monkeypatch, settings_file, tmp_path):
    from PyQt6.QtWidgets import QDialog, QFileDialog, QMessageBox

    def _settings(self):
        from PyQt6.QtCore import QSettings
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    monkeypatch.setattr(QDialog, 'exec', lambda self: 0)
    monkeypatch.setattr(
        QMessageBox, 'question',
        staticmethod(lambda *a, **k: QMessageBox.StandardButton.Yes))
    for name in ('warning', 'critical', 'information', 'about'):
        monkeypatch.setattr(
            QMessageBox, name, staticmethod(lambda *a, **k: None))
    monkeypatch.setattr(
        QFileDialog, 'getOpenFileName', staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(
        QFileDialog, 'getSaveFileName', staticmethod(lambda *a, **k: ('', '')))
    monkeypatch.setattr(
        QFileDialog, 'getExistingDirectory', staticmethod(lambda *a, **k: ''))
    from PyQt6.QtCore import QSettings
    stored = QSettings(str(settings_file), QSettings.Format.IniFormat)
    if not stored.contains('projectsDir'):
        projects = tmp_path / 'projects'
        projects.mkdir(exist_ok=True)
        (projects / '.git').mkdir(exist_ok=True)
        stored.setValue('projectsDir', str(projects))
        stored.sync()


def _mouse(kind, pos, button=Qt.MouseButton.NoButton):
    return QMouseEvent(
        kind, pos, pos, button, button, Qt.KeyboardModifier.NoModifier)


def _chip(relation_id=0, x=40.0, y=40.0, names=('L1', 'L3'), lineno=14,
          kind='parallel', column=4, call_index=0, arg_index=0,
          warning=False):
    from kenforma.ui.sketch_relations import PlacedGlyph, RelationGlyph
    glyph = RelationGlyph(
        relation_id=relation_id,
        kind=kind,
        entity_name=names[0],
        entity_names=names,
        lineno=lineno,
        warning=warning,
        letter=relation_letter(kind),
        title=relation_title(kind),
        anchor_uv=(0.02, 0.0),
        role='line',
        stack_uv=(1.0, 0.0),
        offset_uv=(0.0, 1.0),
        arg_index=arg_index,
        column=column,
        call_index=call_index,
    )
    return PlacedGlyph(glyph=glyph, x=x, y=y, size=15.0)


def _row(relation_id, kind, names, lineno=14, column=-1, call_index=-1,
         warning=False, arg_index=0, dangling=False, entities=(),
         suppressed=False):
    if not entities:
        entities = tuple(
            RelationEntity(name=name, role='line', missing=False)
            for name in names)
    return RelationRow(
        relation_id=relation_id,
        kind=kind,
        title=relation_title(kind),
        entity_names=names,
        lineno=lineno,
        warning=warning,
        letter=relation_letter(kind),
        arg_index=arg_index,
        column=column,
        call_index=call_index,
        dangling=dangling,
        entities=entities,
        suppressed=suppressed,
    )


def _clear_modifiers(qapp):
    """Drop leftover Control after a sendEvent Ctrl+Z (xcb)."""
    from PyQt6.QtWidgets import QApplication
    app = qapp or QApplication.instance()
    if app is None:
        return
    mods = app.keyboardModifiers()
    sink = QWidget()
    try:
        pairs = (
            (Qt.Key.Key_Control, Qt.KeyboardModifier.ControlModifier),
            (Qt.Key.Key_Alt, Qt.KeyboardModifier.AltModifier),
            (Qt.Key.Key_Shift, Qt.KeyboardModifier.ShiftModifier),
            (Qt.Key.Key_Meta, Qt.KeyboardModifier.MetaModifier),
        )
        for key, bit in pairs:
            if mods & bit:
                app.sendEvent(sink, QKeyEvent(QEvent.Type.KeyPress, key, bit))
                app.sendEvent(sink, QKeyEvent(
                    QEvent.Type.KeyRelease, key, Qt.KeyboardModifier.NoModifier))
        if not mods:
            app.sendEvent(sink, QKeyEvent(
                QEvent.Type.KeyRelease, Qt.Key.Key_Control,
                Qt.KeyboardModifier.NoModifier))
    finally:
        sink.close()
        sink.deleteLater()
        app.processEvents()


def _ctrl_z(window):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            window._editor,
            QKeyEvent(kind, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier,
                      '', False, 1))


def _ctrl_y(window):
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            window._editor,
            QKeyEvent(kind, Qt.Key.Key_Y, Qt.KeyboardModifier.ControlModifier,
                      '', False, 1))


def _f5(window):
    """F5 is Run. Tests replace ``_run_now``; the QAction still holds the original."""
    window._run_now()


def _hits_from_source(source, warning_kinds=()):
    """Chips from authored ``sk.constrain`` lines. Origins match the buffer."""
    marked = frozenset(warning_kinds or ())
    return tuple(
        _chip(
            index, x=40.0 + 20.0 * index, names=row.entity_names,
            kind=row.kind, lineno=row.lineno, column=row.column,
            call_index=row.call_index, arg_index=row.arg_index,
            warning=row.kind in marked)
        for index, row in enumerate(_rows_from_source(source))
    )


def _rows_from_source(source):
    """One ``RelationRow`` per ``sk.constrain`` argument, via ast."""
    import ast

    tree = ast.parse(source)
    calls = []
    for node in ast.walk(tree):
        func = getattr(node, 'func', None)
        if not isinstance(node, ast.Call) or not isinstance(func, ast.Attribute):
            continue
        value = getattr(func, 'value', None)
        if (isinstance(value, ast.Name) and value.id == 'sk'
                and func.attr == 'constrain'):
            calls.append(node)
    calls.sort(key=lambda node: (
        int(getattr(node, 'lineno', 0) or 0),
        int(getattr(node, 'col_offset', 0) or 0),
    ))
    by_line = {}
    for call in calls:
        by_line.setdefault(int(call.lineno), []).append(call)
    rows = []
    rid = 0
    for lineno, line_calls in by_line.items():
        for call_index, call in enumerate(line_calls):
            column = int(getattr(call, 'col_offset', -1))
            for arg_index, arg in enumerate(getattr(call, 'args', ()) or ()):
                target = arg.left if isinstance(arg, ast.Compare) else arg
                if not isinstance(target, ast.Call):
                    continue
                fn = target.func
                if not (isinstance(fn, ast.Attribute)
                        and isinstance(fn.value, ast.Name)
                        and fn.value.id == 'sk'):
                    continue
                kind = spec_relation_kind(fn.attr) or fn.attr
                if not kind:
                    continue
                names = []
                for item in target.args:
                    if isinstance(item, ast.Name):
                        names.append(item.id)
                rows.append(_row(
                    rid, kind, tuple(names), lineno=lineno,
                    column=column, call_index=call_index,
                    arg_index=arg_index))
                rid += 1
    return rows


def _sync_hits(window, overlay, warning_kinds=()):
    overlay._relation_hits = _hits_from_source(
        window._editor.text(), warning_kinds=warning_kinds)
    window._refresh_relations_panel(keep_scope=True)


def _item_caption(item):
    row = item.data(Qt.ItemDataRole.UserRole)
    if isinstance(row, RelationRow):
        return row.caption
    text = item.data(Qt.ItemDataRole.AccessibleTextRole)
    if text:
        return str(text)
    return item.text()


def _captions(panel):
    return [_item_caption(item) for item in _items(panel)]


def _undo_len(window):
    stack = getattr(window, '_source_undo', None)
    return len(getattr(stack, '_undo', ()) or ())


def _select_rows(panel, rows):
    panel._list.clearSelection()
    for index, row in enumerate(rows):
        panel.select_relation(row, additive=index > 0)
    panel.selection_changed.emit(tuple(panel.selected_rows()))


def _list_item_pos(panel, item):
    rect = panel._list.visualItemRect(item)
    return QPointF(rect.center())


def _mouse_on_list_item(panel, item, kind, button=Qt.MouseButton.NoButton):
    vp = panel._list.viewport()
    pos = _list_item_pos(panel, item)
    event = _mouse(kind, pos, button)
    app = QApplication.instance()
    if app is not None:
        app.notify(vp, event)
    else:
        QApplication.sendEvent(vp, event)
    filt = getattr(panel, '_list_filter', None)
    if filt is not None:
        filt.eventFilter(vp, event)


def _click_list_item(panel, item, modifier=Qt.KeyboardModifier.NoModifier):
    vp = panel._list.viewport()
    pos = _list_item_pos(panel, item)
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseButtonRelease):
        QApplication.sendEvent(
            vp,
            QMouseEvent(
                kind, pos, pos, Qt.MouseButton.LeftButton,
                Qt.MouseButton.LeftButton, modifier),
        )


def _delete_key_on_list(panel):
    panel._list.setFocus(Qt.FocusReason.OtherFocusReason)
    _delete_key_on(panel._list)


def _delete_key_on(widget):
    widget.setFocus(Qt.FocusReason.OtherFocusReason)
    for kind in (QEvent.Type.KeyPress, QEvent.Type.KeyRelease):
        QApplication.sendEvent(
            widget,
            QKeyEvent(kind, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier,
                      '', False, 1),
        )


def _save_proof(pixmap, name, tmp_path):
    shots = tmp_path / 'proof'
    shots.mkdir(exist_ok=True)
    path = shots / name
    assert pixmap.save(str(path))
    assert path.is_file() and path.stat().st_size > 0
    artifact = Path('/opt/cursor/artifacts/screenshots')
    if artifact.is_dir():
        try:
            (artifact / name).write_bytes(path.read_bytes())
        except OSError:
            pass
    return path


def test_action_strings_menu_toolbar_and_disabled_without_sketch(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    with without_gl():
        window = KenformaMainWindow()
    try:
        action = window._display_delete_relations_action
        assert action.text() == DISPLAY_DELETE_RELATIONS_LABEL
        assert action.toolTip() == DISPLAY_DELETE_RELATIONS_LABEL
        assert action.shortcut().isEmpty()
        assert action.isEnabled() is False
        assert window._relations_dock.windowTitle() == PANEL_TITLE
        assert window._relations_dock.isHidden() is True

        sketch_menu = None
        view = next(
            item.menu() for item in window.menuBar().actions()
            if item.text().replace('&', '') == 'View')
        for item in view.actions():
            if item.text().replace('&', '') == 'Sketch on Plane':
                sketch_menu = item.menu()
                break
        assert sketch_menu is not None
        assert action in sketch_menu.actions()
        tb = window._sketch_toolbar
        assert action in tb.actions()

        from kenforma.ui.command_palette import bind_catalog, harvest_menu_commands
        titles = [row.spec.title for row in bind_catalog(
            window, harvest_menu_commands(window))]
        assert DISPLAY_DELETE_RELATIONS_LABEL in titles
        assert titles.count(DISPLAY_DELETE_RELATIONS_LABEL) == 1

        panel = window._relations_panel
        assert panel._delete.text() == DELETE_LABEL
        assert panel._delete.toolTip() == TIP_DELETE
        assert panel._delete_all.text() == DELETE_ALL_LABEL
        assert panel._delete_all.toolTip() == TIP_DELETE_ALL
        assert panel._delete_all.isEnabled() is False
        assert panel._suppress.text() == SUPPRESS_LABEL
        assert panel._suppress.toolTip() == TIP_SUPPRESS
        assert panel._suppress.isEnabled() is False
        assert panel._replace.text() == REPLACE_LABEL
        assert panel._replace.toolTip() == TIP_REPLACE_NEED_PICK
        assert panel._replace.isEnabled() is False
        assert panel._type.itemText(0) == TYPE_ALL
        assert panel._type.count() == 17
        assert panel._type.itemText(1) != TYPE_OVER_DEFINING
        assert KIND_OVER_DEFINING not in [
            panel._type.itemData(i) for i in range(panel._type.count())]
        assert panel._status.itemText(0) == STATUS_ALL
        assert panel._status.itemText(1) == TYPE_OVER_DEFINING
        assert panel._status.itemData(1) == KIND_OVER_DEFINING
        assert panel._status.itemText(2) == 'Dangling'
        assert panel._status.itemData(2) == KIND_DANGLING
        assert panel._status.itemText(3) == STATUS_SUPPRESSED
        assert panel._status.itemData(3) == KIND_SUPPRESSED
        assert panel._status.count() == 4
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_scope_toggle_filters_and_empty_states(qapp):
    panel = SketchRelationsPanel()
    try:
        rows = (
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13),
        )
        panel.set_rows(rows, selected_names=())
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        assert panel._delete_all.isEnabled() is True
        assert panel._delete_all.text() == 'Delete all (2)'
        assert _captions(panel) == [
            'Horizontal: L1', 'Parallel: L1, L3']
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert panel._list.count() == 0
        assert panel._delete_all.isEnabled() is False
        assert panel._delete_all.text() == DELETE_ALL_LABEL
        assert panel._empty.text() == 'No over-defining relations.'
        panel.set_findings_stale(True, overconstrained=True)
        qapp.processEvents()
        assert panel._empty.text() == (
            'Over-defining status out of date: press F5')
        panel.set_findings_stale(False, overconstrained=False)
        panel.set_status_kind(KIND_DANGLING)
        qapp.processEvents()
        assert panel._empty.text() == EMPTY_DANGLING
        assert panel._empty.text() == 'No dangling relations.'
        panel.set_status_kind(KIND_SUPPRESSED)
        qapp.processEvents()
        assert panel._empty.text() == EMPTY_SUPPRESSED
        assert panel._empty.text() == 'No suppressed relations.'
        panel.set_status_kind('')
        panel.set_type_kind('')
        panel.set_scope(SCOPE_SELECTED)
        panel.set_selected_names(())
        qapp.processEvents()
        assert panel._list.count() == 0
        assert panel._empty.text() == EMPTY_SELECTED
        panel.set_selected_names(('L3',))
        qapp.processEvents()
        assert _captions(panel) == ['Parallel: L1, L3']
        panel.set_scope(SCOPE_ALL)
        panel.set_type_kind('horizontal')
        qapp.processEvents()
        assert _captions(panel) == ['Horizontal: L1']
        panel.set_rows(())
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        assert panel._empty.text() == EMPTY_ALL
        assert panel._delete_all.isEnabled() is False
        assert panel._delete_all.toolTip() == TIP_DELETE_ALL
        assert panel._status.itemText(1) == TYPE_OVER_DEFINING
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def _items(panel):
    return [panel._list.item(i) for i in range(panel._list.count())]


def test_panel_hover_and_select_sync_with_canvas(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        horiz = _chip(0, x=40.0, y=40.0, names=('L1',), kind='horizontal',
                      lineno=12)
        para = _chip(1, x=120.0, y=40.0, names=('L1', 'L3'), kind='parallel',
                     lineno=13)
        overlay._relation_hits = (horiz, para)
        before = window._editor.text()
        window._show_relations_panel()
        qapp.processEvents()
        dock = window._relations_dock
        assert dock.isHidden() is False
        panel = window._relations_panel
        captions = _captions(panel)
        assert 'Horizontal: L1' in captions
        assert 'Parallel: L1, L3' in captions

        para_item = next(
            item for item in _items(panel) if 'Parallel' in _item_caption(item))
        rect = panel._list.visualItemRect(para_item)
        assert rect.isValid() and rect.width() > 0 and rect.height() > 0
        assert panel._list.itemAt(rect.center()) is para_item
        _mouse_on_list_item(panel, para_item, QEvent.Type.MouseMove)
        qapp.processEvents()
        assert overlay.relation_hover_id == 1
        assert overlay._relation_hover_names == {'L1', 'L3'}

        window._relations_syncing = False
        _click_list_item(panel, para_item)
        qapp.processEvents()
        assert window._viewport.selected_relation is not None
        assert window._viewport.selected_relation.relation_id == 1
        assert overlay._relation_selected_id == 1
        assert 1 in overlay._relation_selected_ids
        assert window._editor.text() == before

        window._on_sketch_relation_selected(horiz)
        qapp.processEvents()
        selected = panel.selected_rows()
        assert selected and selected[0].relation_id == 0
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_glyph_click_selects_panel_row_through_event_filter(
        qapp, tmp_path, monkeypatch):
    """Window-route: a real viewport click selects the matching panel row."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        window._viewport.set_sketch_tool('select')
        chip = _chip(1, x=80.0, y=60.0, names=('L1', 'L3'), kind='parallel',
                     lineno=13, column=4, call_index=0)
        partner = _chip(1, x=160.0, y=60.0, names=('L1', 'L3'),
                        kind='parallel', lineno=13, column=4, call_index=0)
        overlay._relation_hits = (chip, partner)
        gl = window._viewport._gl_widget
        if gl is None:
            gl = QWidget()
            window._viewport._gl_widget = gl
        gl._overlay = overlay
        window._show_relations_panel()
        qapp.processEvents()
        before = window._editor.text()

        press = _mouse(
            QEvent.Type.MouseButtonPress, QPointF(chip.x, chip.y),
            Qt.MouseButton.LeftButton)
        assert window._viewport.eventFilter(gl, press) is True
        qapp.processEvents()
        assert window._viewport.selected_relation is not None
        rows = window._relations_panel.selected_rows()
        assert rows and rows[0].kind == 'parallel'
        assert rows[0].column == 4
        assert rows[0].call_index == 0
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_panel_closes_on_sketch_exit_and_does_not_write(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=12),
            _chip(1, names=('L1', 'L3'), kind='parallel', lineno=13),
        )
        before = window._editor.text()
        window._show_relations_panel()
        qapp.processEvents()
        assert window._relations_dock.isHidden() is False
        panel = window._relations_panel
        panel._delete.click()
        qapp.processEvents()
        assert window._editor.text() == before
        window._exit_sketch()
        qapp.processEvents()
        assert window._viewport.sketch_plane is None
        assert window._relations_dock.isHidden() is True
        assert panel._list.count() == 0
        assert window._display_delete_relations_action.isEnabled() is False
        assert window._editor.text() == before
        window._show_relations_panel()
        assert window._relations_dock.isHidden() is True
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_show_in_relations_panel_from_glyph_menu(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        chip = _chip(1, names=('L1', 'L3'), kind='parallel', lineno=13)
        overlay._relation_hits = (chip,)
        window._viewport._last_menu_relation = chip
        window._viewport.set_selected_relation(chip)
        entries = window._entries_for_target(window._menu_target())
        keys = [getattr(item, 'key', '') for item in entries]
        labels = [getattr(item, 'label', '') for item in entries]
        assert KEY_SHOW_IN_RELATIONS in keys
        assert SHOW_IN_RELATIONS_LABEL in labels
        assert window._act_on_sketch_canvas(KEY_SHOW_IN_RELATIONS) is True
        qapp.processEvents()
        assert window._relations_dock.isHidden() is False
        rows = window._relations_panel.selected_rows()
        assert rows and rows[0].kind == 'parallel'
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_proof_panel_lists_relations_with_a_selected_row(
        qapp, tmp_path):
    panel = SketchRelationsPanel()
    panel.resize(320, 420)
    panel.show()
    qapp.processEvents()
    try:
        panel.set_rows((
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13),
            _row(2, 'vertical', ('L3',), lineno=14, warning=True),
        ), selected_names=())
        panel.set_scope(SCOPE_ALL)
        panel.select_relation(_row(1, 'parallel', ('L1', 'L3'), lineno=13))
        qapp.processEvents()
        captions = _captions(panel)
        assert captions[0] == 'Horizontal: L1'
        assert captions[1] == 'Parallel: L1, L3'
        selected = panel.selected_rows()
        assert selected and selected[0].kind == 'parallel'
        grabbed = panel.grab()
        assert not grabbed.isNull()
        path = _save_proof(grabbed, 'sketch_relations_panel.png', tmp_path)
        assert path.is_file()
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


HORIZONTAL = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    sk.constrain(sk.horizontal(L1))
    return sk
'''

# Issue #3495 fixture: one constrain() with H(L1), H(L3), Parallel, V(L4).
# L5 is free geometry so entity_dof is 9 after dropping the over-defining
# Parallel (or H(L1)); the runner's dof_after is 0 for Parallel-only.
ISSUE_OVERDEFINED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(40.0 * mm, 20.0 * mm, name='C')
    D = sk.point(0.0 * mm, 20.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(B, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(D, A, name='L4')
    E = sk.point(10.0 * mm, 5.0 * mm, name='E')
    F = sk.point(20.0 * mm, 5.0 * mm, name='F')
    L5 = sk.line(E, F, name='L5')
    sk.constrain(sk.horizontal(L1), sk.horizontal(L3), sk.parallel(L1, L3), sk.vertical(L4))
    return sk
'''


def test_panel_delete_is_one_undo_and_ctrl_z_restores_bytes(
        qapp, tmp_path, monkeypatch):
    """Gap B + T3: one undo; panel rows/selection after undo, redo, F5."""
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        overlay._relation_hits = _hits_from_source(HORIZONTAL)
        before = window._editor.text()
        expected = before.replace('    sk.constrain(sk.horizontal(L1))\n', '')
        assert expected != before
        solved = []

        def _rerun():
            solved.append(True)
            _sync_hits(window, overlay)

        window._run_now = _rerun
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        listed = panel.visible_rows()
        assert listed and listed[0].kind == 'horizontal'
        panel.select_relation(listed[0])
        panel.selection_changed.emit(tuple(panel.selected_rows()))
        qapp.processEvents()
        stack_n = _undo_len(window)
        panel._delete.click()
        qapp.processEvents()
        assert window._editor.text() == expected
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)
        assert panel_deleted_status(1) == (
            'Deleted 1 relation. Ctrl+Z to undo.')
        assert solved
        assert _undo_len(window) == stack_n + 1
        assert _captions(panel) == []
        assert panel.selected_rows() == []
        assert panel._delete.isEnabled() is False
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        assert _captions(panel) == ['Horizontal: L1']
        assert panel.selected_rows() == []
        assert panel._delete.isEnabled() is False
        _ctrl_y(window)
        qapp.processEvents()
        assert window._editor.text() == expected
        assert _captions(panel) == []
        assert panel.selected_rows() == []
        assert panel._delete.isEnabled() is False
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        hand = before.replace('    sk.constrain(sk.horizontal(L1))\n', '')
        window._editor.setText(hand)
        qapp.processEvents()
        _f5(window)
        qapp.processEvents()
        assert window._editor.text() == hand
        assert _captions(panel) == []
        assert panel.selected_rows() == []
        assert panel._delete.isEnabled() is False
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


ADJACENT = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    sk.constrain(sk.horizontal(L1))
    sk.constrain(sk.horizontal(L2))
    return sk
'''


SEMICOLON = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))
    return sk
'''


MULTI_ARG = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(A, C, name='L2')
    sk.constrain(sk.horizontal(L1), sk.vertical(L2))
    return sk
'''


LOOP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    L1 = sk.line(A, B, name='L1')
    for line in (L1,):
        sk.constrain(sk.horizontal(line))
    return sk
'''


DOUBLE_LOOP = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    for line in (L1,):
        sk.constrain(sk.horizontal(line))
    for line in (L2,):
        sk.constrain(sk.horizontal(line))
    return sk
'''


PARTIAL_M2 = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    E = sk.point(0.0 * mm, 20.0 * mm, name='E')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    L3 = sk.line(C, E, name='L3')
    sk.constrain(sk.horizontal(L1))
    for line in (L2,):
        sk.constrain(sk.horizontal(line))
    for line in (L3,):
        sk.constrain(sk.vertical(line))
    return sk
'''


def _delete_selected(window, panel, overlay, rows):
    _select_rows(panel, rows)
    stack_n = _undo_len(window)
    before = window._editor.text()
    panel._delete.click()
    return before, stack_n


def test_multi_row_delete_is_one_undo_and_restores_bytes(
        qapp, tmp_path, monkeypatch):
    """T1: adjacent same-kind, ';'-joined one then both, multi-arg."""
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun

        overlay._relation_hits = _hits_from_source(ADJACENT)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        adjacent = list(panel.visible_rows())
        assert [row.kind for row in adjacent] == ['horizontal', 'horizontal']
        before, stack_n = _delete_selected(window, panel, overlay, adjacent)
        qapp.processEvents()
        gone = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n'
            '    sk.constrain(sk.horizontal(L2))\n',
            '')
        assert window._editor.text() == gone
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n

        window._editor.setText(SEMICOLON)
        qapp.processEvents()
        _sync_hits(window, overlay)
        joined = list(panel.visible_rows())
        assert len(joined) == 2
        by_name = {row.entity_names: row for row in joined}
        first = by_name[('L1',)]
        second = by_name[('L2',)]
        assert first.call_index == 0
        assert second.call_index == 1
        before, stack_n = _delete_selected(window, panel, overlay, (first,))
        qapp.processEvents()
        only_second = before.replace(
            '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n',
            '    sk.constrain(sk.horizontal(L2))\n')
        assert window._editor.text() == only_second
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        _sync_hits(window, overlay)
        both = list(panel.visible_rows())
        before, stack_n = _delete_selected(window, panel, overlay, both)
        qapp.processEvents()
        none = before.replace(
            '    sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))\n',
            '')
        assert window._editor.text() == none
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before

        window._editor.setText(MULTI_ARG)
        qapp.processEvents()
        _sync_hits(window, overlay)
        args = list(panel.visible_rows())
        assert {row.kind for row in args} == {'horizontal', 'vertical'}
        before, stack_n = _delete_selected(window, panel, overlay, args)
        qapp.processEvents()
        empty_call = before.replace(
            '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n',
            '')
        assert window._editor.text() == empty_call
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_all_refused_loop_and_stale_leave_source_and_undo(
        qapp, tmp_path, monkeypatch):
    """T2: all-refused Delete pins MSG_LOOP and MSG_CHANGED with ==."""
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_relation_delete import MSG_CHANGED, MSG_LOOP

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, LOOP)
        window._enter_sketch_select()
        ran = []
        window._run_now = lambda: ran.append(True)
        lineno = next(
            index for index, line in enumerate(LOOP.splitlines(), 1)
            if 'sk.horizontal' in line)
        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=lineno),)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        before = window._editor.text()
        dirty = window._dirty
        stack_n = _undo_len(window)
        listed = panel.visible_rows()
        assert listed
        _select_rows(panel, listed)
        panel._delete.click()
        qapp.processEvents()
        loop_refusal = Refusal(
            MSG_LOOP, 'Delete that constrain() call by hand.')
        assert MSG_LOOP == (
            'That relation was generated in a loop; nothing was deleted.')
        assert window._statusbar._msg_label.text() == f'✗ {loop_refusal}'
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        assert window._dirty == dirty
        assert ran == []

        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=3),)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        stale = panel.visible_rows()
        assert stale
        _select_rows(panel, stale)
        panel._delete.click()
        qapp.processEvents()
        stale_refusal = Refusal(
            MSG_CHANGED, 'Run again (F5), then delete it.')
        assert MSG_CHANGED == (
            'The constrain() line no longer matches; nothing was deleted.')
        assert window._statusbar._msg_label.text() == f'✗ {stale_refusal}'
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        assert window._dirty == dirty
        assert ran == []
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_line_tool_still_draws_when_panel_is_open(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        _sit(window)
        window._show_relations_panel()
        window._set_sketch_tool(TOOL_LINE)
        assert window._viewport.sketch_tool == TOOL_LINE
        assert window._relations_dock.isHidden() is False
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_over_defining_filter_keeps_warning_rows(qapp):
    panel = SketchRelationsPanel()
    panel.show()
    qapp.processEvents()
    try:
        rows = (
            _row(0, 'horizontal', ('L1',), lineno=12, warning=True),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13, warning=True),
            _row(2, 'vertical', ('L3',), lineno=14),
        )
        panel.set_rows(rows, selected_names=())
        panel.set_scope(SCOPE_ALL)
        panel.select_relation(rows[1])
        qapp.processEvents()
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert panel._status.currentText() == TYPE_OVER_DEFINING
        assert _captions(panel) == [
            f'Horizontal: L1 {WARNING_BADGE}',
            f'Parallel: L1, L3 {WARNING_BADGE}']
        selected = panel.selected_rows()
        assert len(selected) == 1 and selected[0].kind == 'parallel'
        assert panel._delete_all.isEnabled() is True
        panel.set_selected_names(('L3',))
        panel.set_scope(SCOPE_SELECTED)
        qapp.processEvents()
        assert _captions(panel) == [
            f'Parallel: L1, L3 {WARNING_BADGE}']
        selected = panel.selected_rows()
        assert len(selected) == 1 and selected[0].kind == 'parallel'
        panel.set_type_kind('horizontal')
        qapp.processEvents()
        assert panel.visible_rows() == []
        assert panel.selected_rows() == []
        panel.set_scope(SCOPE_ALL)
        panel.set_status_kind('')
        panel.set_type_kind('')
        qapp.processEvents()
        assert _captions(panel) == [
            f'Horizontal: L1 {WARNING_BADGE}',
            f'Parallel: L1, L3 {WARNING_BADGE}',
            'Vertical: L3']
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_suppressed_status_filter_and_restore_label(qapp):
    panel = SketchRelationsPanel()
    panel.show()
    qapp.processEvents()
    try:
        rows = (
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13, suppressed=True),
            _row(2, 'vertical', ('L4',), lineno=14, dangling=True,
                 entities=(RelationEntity('L4', 'line', missing=True),)),
        )
        panel.set_rows(rows)
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        assert [row.kind for row in panel.visible_rows()] == [
            'horizontal', 'parallel', 'vertical']
        panel.set_status_kind(KIND_SUPPRESSED)
        qapp.processEvents()
        assert panel._status.currentText() == STATUS_SUPPRESSED
        assert [row.kind for row in panel.visible_rows()] == ['parallel']
        assert all(row.suppressed for row in panel.visible_rows())
        assert _status_texts(panel) == [STATUS_SUPPRESSED]
        panel.select_relation(rows[1])
        qapp.processEvents()
        assert panel._suppress.text() == RESTORE_LABEL
        assert panel._suppress.toolTip() == TIP_RESTORE
        panel.set_status_kind('')
        qapp.processEvents()
        panel.select_relation(rows[0])
        qapp.processEvents()
        assert panel._suppress.text() == SUPPRESS_LABEL
        panel.set_rows(())
        panel.set_status_kind(KIND_SUPPRESSED)
        qapp.processEvents()
        assert panel._empty.text() == EMPTY_SUPPRESSED
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_selection_survives_relation_id_renumber(qapp):
    """N7: keep_selection keys on identity, not relation_id."""
    panel = SketchRelationsPanel()
    panel.show()
    qapp.processEvents()
    try:
        first = _row(0, 'horizontal', ('L1',), lineno=12, column=4)
        second = _row(1, 'parallel', ('L1', 'L3'), lineno=13, column=4)
        panel.set_rows((first, second))
        panel.select_relation(first)
        qapp.processEvents()
        assert panel.selected_rows()[0].kind == 'horizontal'
        renumbered = _row(7, 'horizontal', ('L1',), lineno=12, column=4)
        other = _row(8, 'parallel', ('L1', 'L3'), lineno=13, column=4)
        panel.set_rows((renumbered, other), keep_selection=True)
        qapp.processEvents()
        selected = panel.selected_rows()
        assert len(selected) == 1
        assert selected[0].kind == 'horizontal'
        assert selected[0].entity_names == ('L1',)
        assert selected[0].relation_id == 7
        assert panel._delete.isEnabled() is True
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_filter_change_clears_canvas_when_row_drops(
        qapp, tmp_path, monkeypatch):
    """N2: a filter that drops the selected row emits selection_changed."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        horiz = _chip(0, x=40.0, y=40.0, names=('L1',), kind='horizontal',
                      lineno=12)
        para = _chip(1, x=120.0, y=40.0, names=('L1', 'L3'), kind='parallel',
                     lineno=13)
        overlay._relation_hits = (horiz, para)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        para_item = next(
            item for item in _items(panel) if 'Parallel' in _item_caption(item))
        _click_list_item(panel, para_item)
        qapp.processEvents()
        assert window._viewport.selected_relation is not None
        assert window._viewport.selected_relation.kind == 'parallel'
        panel.set_type_kind('horizontal')
        qapp.processEvents()
        assert _captions(panel) == ['Horizontal: L1']
        assert panel.selected_rows() == []
        assert window._viewport.selected_relation is None
        assert overlay._relation_selected_id is None
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


MIXED = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(C, D, name='L2')
    sk.constrain(sk.horizontal(L1))
    for line in (L2,):
        sk.constrain(sk.horizontal(line))
    return sk
'''


THREE_AND_SEMI = '''\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def profile(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name='A')
    B = sk.point(40.0 * mm, 0.0 * mm, name='B')
    C = sk.point(0.0 * mm, 10.0 * mm, name='C')
    D = sk.point(40.0 * mm, 10.0 * mm, name='D')
    E = sk.point(0.0 * mm, 20.0 * mm, name='E')
    L1 = sk.line(A, B, name='L1')
    L2 = sk.line(A, C, name='L2')
    L3 = sk.line(C, D, name='L3')
    L4 = sk.line(C, E, name='L4')
    sk.constrain(sk.horizontal(L1), sk.vertical(L2), sk.horizontal(L3)); sk.constrain(sk.parallel(L1, L4))
    return sk
'''


def test_delete_all_is_one_undo_and_respects_filter(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(SOURCE)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_type_kind('horizontal')
        qapp.processEvents()
        assert [row.kind for row in panel.visible_rows()] == ['horizontal']
        before = window._editor.text()
        stack_n = _undo_len(window)
        assert panel._delete_all.isEnabled() is True
        panel._delete_all.click()
        qapp.processEvents()
        only_para = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n', '')
        assert window._editor.text() == only_para
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)
        assert panel_deleted_status(1) == (
            'Deleted 1 relation. Ctrl+Z to undo.')
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        _sync_hits(window, overlay)
        panel.set_type_kind('')
        qapp.processEvents()
        before, stack_n = window._editor.text(), _undo_len(window)
        panel._delete_all.click()
        qapp.processEvents()
        gone = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n'
            '    sk.constrain(sk.parallel(L1, L3))\n',
            '')
        assert window._editor.text() == gone
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert panel_deleted_status(2) == (
            'Deleted 2 relations. Ctrl+Z to undo.')
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_all_refused_leaves_source_and_undo(
        qapp, tmp_path, monkeypatch):
    """T1(a): 0 removed + M refused. Delete all writes nothing."""
    from kenforma.ui.picking import Refusal
    from kenforma.ui.sketch_relation_delete import MSG_LOOP

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, DOUBLE_LOOP)
        window._enter_sketch_select()
        ran = []
        window._run_now = lambda: ran.append(True)
        overlay._relation_hits = _hits_from_source(DOUBLE_LOOP)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        listed = panel.visible_rows()
        assert len(listed) >= 2
        before = window._editor.text()
        dirty = window._dirty
        stack_n = _undo_len(window)
        panel._delete_all.click()
        qapp.processEvents()
        loop_refusal = Refusal(
            MSG_LOOP, 'Delete that constrain() call by hand.')
        assert MSG_LOOP == (
            'That relation was generated in a loop; nothing was deleted.')
        assert window._statusbar._msg_label.text() == f'✗ {loop_refusal}'
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        assert window._dirty == dirty
        assert ran == []
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_over_defining_deletes_only_warning_rows(
        qapp, tmp_path, monkeypatch):
    """T1(b): Delete all under Over-defining leaves non-warning rows."""
    from dataclasses import replace

    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(SOURCE)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        listed = _rows_from_source(SOURCE)
        warned = tuple(
            replace(row, warning=(row.kind == 'parallel')) for row in listed)
        panel.set_rows(warned)
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert [row.kind for row in panel.visible_rows()] == ['parallel']
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._delete_all.click()
        qapp.processEvents()
        only_h = before.replace(
            '    sk.constrain(sk.parallel(L1, L3))\n', '')
        assert window._editor.text() == only_h
        assert 'sk.constrain(sk.horizontal(L1))' in window._editor.text()
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)
        assert panel_deleted_status(1) == (
            'Deleted 1 relation. Ctrl+Z to undo.')
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_skip_and_count_partial_m_gt_one(
        qapp, tmp_path, monkeypatch):
    """T1(c): window-route partial with M>1."""
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, PARTIAL_M2)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(PARTIAL_M2)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        listed = panel.visible_rows()
        assert len(listed) >= 3
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._delete_all.click()
        qapp.processEvents()
        expected = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n', '')
        assert window._editor.text() == expected
        assert 'for line in (L2,):' in window._editor.text()
        assert 'for line in (L3,):' in window._editor.text()
        assert window._statusbar._msg_label.text() == panel_deleted_status(1, 2)
        assert panel_deleted_status(1, 2) == (
            'Deleted 1 relation. 2 could not be removed.')
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_skip_and_count_partial(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, MIXED)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(MIXED)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        listed = panel.visible_rows()
        assert len(listed) >= 2
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._delete_all.click()
        qapp.processEvents()
        expected = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n', '')
        assert window._editor.text() == expected
        assert 'for line in (L2,):' in window._editor.text()
        assert window._statusbar._msg_label.text() == panel_deleted_status(1, 1)
        assert panel_deleted_status(1, 1) == (
            'Deleted 1 relation. 1 could not be removed.')
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_key_on_list_deletes_selected_rows(
        qapp, tmp_path, monkeypatch):
    """Window-route: real list clicks + Delete key, one undo."""
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(ADJACENT)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        items = _items(panel)
        assert len(items) == 2
        _click_list_item(panel, items[0])
        _click_list_item(
            panel, items[1], Qt.KeyboardModifier.ControlModifier)
        qapp.processEvents()
        selected = panel.selected_rows()
        assert len(selected) == 2
        ids = getattr(overlay, '_relation_selected_ids', set())
        assert len(ids) == 2
        before = window._editor.text()
        stack_n = _undo_len(window)
        _delete_key_on_list(panel)
        qapp.processEvents()
        gone = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n'
            '    sk.constrain(sk.horizontal(L2))\n',
            '')
        assert window._editor.text() == gone
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_key_does_nothing_without_list_focus_or_selection(
        qapp, tmp_path, monkeypatch):
    """T2: Delete with no selection, or focus on the type combo, writes nothing."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        window._enter_sketch_select()
        window._run_now = lambda: None
        overlay._relation_hits = _hits_from_source(SOURCE)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        assert panel.visible_rows()
        panel._list.clearSelection()
        qapp.processEvents()
        assert panel.selected_rows() == []
        before = window._editor.text()
        stack_n = _undo_len(window)
        _delete_key_on_list(panel)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n

        listed = panel.visible_rows()
        panel.select_relation(listed[0])
        qapp.processEvents()
        assert panel.selected_rows()
        clearer = getattr(window._viewport, 'clear_relation_selection', None)
        if callable(clearer):
            clearer()
        panel._type.setFocus(Qt.FocusReason.OtherFocusReason)
        qapp.processEvents()
        assert panel._list.hasFocus() is False
        _delete_key_on(panel._type)
        _delete_key_on(panel)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        assert [row.kind for row in panel.visible_rows()] == [
            row.kind for row in listed]
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_three_arg_partial_keeps_semicolon_neighbour(
        qapp, tmp_path, monkeypatch):
    """N10: two of three args plus a ';' neighbour stay put."""
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, THREE_AND_SEMI)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(THREE_AND_SEMI)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        listed = _rows_from_source(THREE_AND_SEMI)
        panel.set_rows(listed)
        qapp.processEvents()
        assert len(listed) == 4
        by = {(row.kind, row.entity_names): row for row in listed}
        first = by[('horizontal', ('L1',))]
        third = by[('horizontal', ('L3',))]
        neighbour = by[('parallel', ('L1', 'L4'))]
        assert neighbour.call_index == 1
        before = window._editor.text()
        stack_n = _undo_len(window)
        _select_rows(panel, (first, third))
        panel._delete.click()
        qapp.processEvents()
        expected = before.replace(
            '    sk.constrain(sk.horizontal(L1), sk.vertical(L2), '
            'sk.horizontal(L3)); sk.constrain(sk.parallel(L1, L4))\n',
            '    sk.constrain(sk.vertical(L2)); '
            'sk.constrain(sk.parallel(L1, L4))\n')
        assert window._editor.text() == expected
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert _undo_len(window) == stack_n + 1
        remaining = [row.kind for row in panel.visible_rows()]
        assert 'parallel' in remaining
        assert 'vertical' in remaining
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def _poke_list_events(panel):
    """Real MouseMove + Delete on the list/viewport. Does not call eventFilter."""
    vp = panel._list.viewport()
    QApplication.sendEvent(vp, _mouse(QEvent.Type.MouseMove, QPointF(2, 2)))
    QApplication.sendEvent(
        panel._list,
        QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete,
                  Qt.KeyboardModifier.NoModifier, '', False, 1))


def _assert_filter_tracks_visibility(panel, qapp):
    """Hide stops filter events; show reinstalls the same object."""
    from PyQt6.QtGui import QHideEvent, QShowEvent

    filt = panel._list_filter
    assert filt is not None
    assert panel._filter_installed is True
    shown = filt._n_events
    _poke_list_events(panel)
    qapp.processEvents()
    assert filt._n_events > shown
    panel.hide()
    panel.hideEvent(QHideEvent())
    qapp.processEvents()
    assert panel._filter_installed is False
    live = filt._n_events
    _poke_list_events(panel)
    qapp.processEvents()
    assert filt._n_events == live
    panel.show()
    panel.showEvent(QShowEvent())
    panel._list.show()
    qapp.processEvents()
    assert panel._filter_installed is True
    _poke_list_events(panel)
    qapp.processEvents()
    assert filt._n_events > live
    assert panel._list_filter is filt


def test_panel_event_filter_survives_create_destroy_loop(
        qapp, tmp_path, monkeypatch):
    """T3: hide/close stops filter events; show reinstalls. No wall-clock."""
    panel = SketchRelationsPanel()
    panel.show()
    qapp.processEvents()
    try:
        panel.set_rows((
            _row(0, 'horizontal', ('L1',), lineno=12),
        ), selected_names=())
        qapp.processEvents()
        _assert_filter_tracks_visibility(panel, qapp)
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    for _ in range(4):
        window = _window()
        try:
            overlay = _sit(window)
            overlay._relation_hits = _hits_from_source(SOURCE)
            window._show_relations_panel()
            qapp.processEvents()
            _assert_filter_tracks_visibility(window._relations_panel, qapp)
        finally:
            _clear_modifiers(qapp)
            closing(window, destroy=True)
            qapp.processEvents()


def test_proof_over_defining_filter_and_delete_all_result(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import panel_deleted_status

    panel = SketchRelationsPanel()
    panel.resize(320, 420)
    panel.show()
    qapp.processEvents()
    try:
        panel.set_rows((
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13, warning=True),
        ), selected_names=())
        panel.set_scope(SCOPE_ALL)
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert panel._status.currentText() == TYPE_OVER_DEFINING
        assert panel._delete_all.isEnabled() is True
        grabbed = panel.grab()
        assert not grabbed.isNull()
        path = _save_proof(
            grabbed, 'sketch_relations_over_defining.png', tmp_path)
        assert path.is_file()
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        window._enter_sketch_select()

        def _rerun():
            _sync_hits(window, overlay)

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(SOURCE)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        panel._delete_all.click()
        qapp.processEvents()
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert panel._status.currentText() == TYPE_OVER_DEFINING
        window.show()
        qapp.processEvents()
        grabbed = window.grab()
        assert not grabbed.isNull()
        path = _save_proof(
            grabbed, 'sketch_relations_delete_all.png', tmp_path)
        assert path.is_file()
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_and_undo_request_sitting_findings(
        qapp, tmp_path, monkeypatch):
    """#3464 S1: SourceEdit and undo call the real note_dof_remove."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        noted = []
        real_note = window._viewport.note_dof_remove

        def _note():
            noted.append(True)
            return real_note()

        window._viewport.note_dof_remove = _note
        window._run_now = lambda: _sync_hits(window, overlay)
        overlay._relation_hits = _hits_from_source(HORIZONTAL)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._delete.click()
        qapp.processEvents()
        assert noted == [True]
        noted.clear()
        _ctrl_z(window)
        qapp.processEvents()
        assert noted == [True]
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_stale_overconstrained_empty_says_press_f5(
        qapp, tmp_path, monkeypatch):
    """#3464 S1: empty Over-defining while overconstrained is not EMPTY_ALL."""
    from kenforma.ui.sketch_relations import EMPTY_STALE

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        window._enter_sketch_select()
        window._run_now = lambda: None
        overlay._relation_hits = _hits_from_source(SOURCE)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        window._sitting_live_sketch = lambda: object()
        window._relations_findings = lambda sketch: None
        window._relations_for_panel = lambda: list(panel._all_rows)
        window._sketch_status_overconstrained = lambda: True
        window._relations_findings_obj = None
        window._refresh_relations_panel(keep_scope=True)
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert panel._list.count() == 0
        assert panel._empty.text() == EMPTY_STALE
        assert panel._delete_all.text() == DELETE_ALL_LABEL
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_edit_undo_stale_all_types_then_findings_refill(
        qapp, tmp_path, monkeypatch):
    """#3464 S1 real path: request, All-types stale copy, callback refill."""
    from types import SimpleNamespace

    from kenforma.color import ColorRegistry
    from kenforma.sketch import Sketch, SketchPlane
    from kenforma.ui.sketch_relations import EMPTY_ALL, EMPTY_STALE
    from kenforma.units import UnitSystem

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        noted = []
        real_note = window._viewport.note_dof_remove

        def _note():
            noted.append(True)
            return real_note()

        window._viewport.note_dof_remove = _note
        window._run_now = lambda: _sync_hits(window, overlay)
        overlay._relation_hits = _hits_from_source(HORIZONTAL)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_type_kind('')
        qapp.processEvents()
        assert [row.kind for row in panel.visible_rows()] == ['horizontal']
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._delete.click()
        qapp.processEvents()
        assert noted == [True]
        assert 'sk.horizontal(L1)' not in window._editor.text()

        sitting = Sketch(
            plane=SketchPlane.XY,
            units=UnitSystem('mm', 'degree'),
            registry=ColorRegistry(),
        )
        window._sitting_live_sketch = lambda: sitting
        window._statusbar.show_message('Sketch may be overconstrained')
        assert window._sketch_status_overconstrained() is True
        overlay._relation_hits = ()
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        assert panel.scope() == SCOPE_ALL
        assert panel.type_kind() == ''
        assert panel._list.count() == 0
        assert panel._empty.text() == EMPTY_STALE

        window._statusbar.show_message('OK')
        window._sketch_run = None
        assert window._sketch_status_overconstrained() is False
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        assert panel._empty.text() == EMPTY_ALL

        noted.clear()
        _ctrl_z(window)
        qapp.processEvents()
        assert noted == [True]
        assert 'sk.horizontal(L1)' in window._editor.text()

        from kenforma.units import execute_kenforma_source
        runnable = window._editor.text().rstrip() + '\n\nprofile()\n'
        live = execute_kenforma_source(runnable)['part'].get_feature(
            'profile').params['sketch']
        assert live is not None
        window._sitting_live_sketch = lambda: live
        findings = ()

        def _lookup(sketch, suppressed=False):
            return (
                SimpleNamespace(sketch=sketch),
                SimpleNamespace(findings=findings),
            )

        overlay._sketch_dof_lookup = _lookup
        overlay._relation_hits = _hits_from_source(window._editor.text())
        callback = window._viewport._relations_findings_callback
        assert callback is not None
        assert callback.__func__ is type(window)._on_relations_findings_chrome
        callback()
        qapp.processEvents()
        assert [row.kind for row in panel.visible_rows()] == ['horizontal']
        assert panel._empty.isVisible() is False
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_error_does_not_block_overconstrained_dof_line(
        qapp, tmp_path, monkeypatch):
    """#3464 A1: only the Deleted clock hold blocks DOF chrome."""
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        _sit(window, HORIZONTAL)
        bar = window._statusbar
        viewport = window._viewport
        over = '⚠ Sketch may be overconstrained'

        bar.show_message('Drew a line on XY.')
        bar.hold_message()
        assert bar._held is True
        assert viewport._dof_status_may_replace() is True
        viewport.status_message.emit(over)
        qapp.processEvents()
        assert bar._msg_label.text() == over

        bar.show_error('run exploded')
        assert bar._hold_error is True
        assert bar._msg_label.text().startswith('✗ ')
        assert viewport._dof_status_may_replace() is True
        viewport.status_message.emit(over)
        qapp.processEvents()
        assert bar._msg_label.text() == over
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_confirms_when_filtered_and_many(
        qapp, tmp_path, monkeypatch):
    """#3464 S2: count on the button; confirm when a filter would drop >1."""
    from PyQt6.QtWidgets import QMessageBox

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    answers = []

    def _question(*_args, **_kwargs):
        answers.append(_kwargs or _args)
        return (
            QMessageBox.StandardButton.Yes if len(answers) > 1
            else QMessageBox.StandardButton.No)

    monkeypatch.setattr(QMessageBox, 'question', staticmethod(_question))
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        window._enter_sketch_select()
        window._run_now = lambda: _sync_hits(window, overlay)
        overlay._relation_hits = _hits_from_source(ADJACENT)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_type_kind('horizontal')
        qapp.processEvents()
        assert [row.kind for row in panel.visible_rows()] == [
            'horizontal', 'horizontal']
        assert panel._delete_all.text() == 'Delete all (2)'
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._delete_all.click()
        qapp.processEvents()
        assert len(answers) == 1
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        panel._delete_all.click()
        qapp.processEvents()
        assert len(answers) == 2
        gone = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n'
            '    sk.constrain(sk.horizontal(L2))\n',
            '')
        assert window._editor.text() == gone
        assert _undo_len(window) == stack_n + 1
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_deleted_message_holds_over_dof_status(
        qapp, tmp_path, monkeypatch):
    """#3464 N1: Deleted hold lasts ~3s, then the DOF line may replace it."""
    from kenforma.ui.sketch_relations import (
        dof_remaining_status, panel_deleted_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        window._enter_sketch_select()
        window._run_now = lambda: _sync_hits(window, overlay)
        overlay._relation_hits = _hits_from_source(HORIZONTAL)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._delete.click()
        qapp.processEvents()
        summary = panel_deleted_status(1)
        assert window._statusbar._msg_label.text() == summary
        assert window._statusbar.holds_over_dof() is True
        assert window._viewport._dof_status_may_replace() is False
        window._statusbar.release_hold()
        assert window._statusbar._msg_label.text() == summary
        assert window._statusbar.holds_over_dof() is True
        assert window._viewport._dof_status_may_replace() is False
        window._statusbar._stop_over_dof_timer()
        window._statusbar._hold_over_dof_until = 0.0
        assert window._statusbar.holds_over_dof() is False
        assert window._viewport._dof_status_may_replace() is True
        window._viewport.status_message.emit(dof_remaining_status(9))
        qapp.processEvents()
        assert window._statusbar._msg_label.text() == dof_remaining_status(9)
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_status_returns_to_dof_after_hold(
        qapp, tmp_path, monkeypatch):
    """#3495: after 3 s the bar is the DOF line, not the Deleted sentence."""
    from PyQt6.QtTest import QTest

    from kenforma.ui.sketch_relations import (
        KIND_OVER_DEFINING, PANEL_DELETED_HOLD_S, dof_remaining_status,
        panel_deleted_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ISSUE_OVERDEFINED)
        window._enter_sketch_select()
        real_run = KenformaMainWindow._run_now.__get__(
            window, KenformaMainWindow)

        def _rerun():
            real_run()
            _sync_hits(
                window, overlay, warning_kinds=('parallel',))

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(
            ISSUE_OVERDEFINED, warning_kinds=('parallel',))
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        visible = panel.visible_rows()
        assert [row.kind for row in visible] == ['parallel']
        panel._delete_all.click()
        qapp.processEvents()
        summary = panel_deleted_status(1)
        assert window._statusbar._msg_label.text() == summary
        assert 'sk.parallel(L1, L3)' not in window._editor.text()
        QTest.qWait(int((PANEL_DELETED_HOLD_S + 0.5) * 1000))
        qapp.processEvents()
        text = window._statusbar._msg_label.text()
        assert text != summary
        assert not text.startswith('Deleted ')
        assert text == dof_remaining_status(9)
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_viewport_delete_h_and_parallel_same_dof_wording(
        qapp, tmp_path, monkeypatch):
    """#3495 M1 / #3504: dock hidden; hold the Deleted sentence, then one DOF line."""
    from PyQt6.QtTest import QTest

    from kenforma.ui.sketch_relations import (
        PANEL_DELETED_HOLD_S, dof_remaining_status, panel_deleted_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    expected = dof_remaining_status(9)
    deleted = panel_deleted_status(1)

    def _delete_kind(kind, names):
        window = _window()
        try:
            overlay = _sit(window, ISSUE_OVERDEFINED)
            window._enter_sketch_select()
            real_run = KenformaMainWindow._run_now.__get__(
                window, KenformaMainWindow)

            def _rerun():
                real_run()
                overlay._relation_hits = _hits_from_source(
                    window._editor.text())

            window._run_now = _rerun
            overlay._relation_hits = _hits_from_source(ISSUE_OVERDEFINED)
            window._show_relations_panel()
            qapp.processEvents()
            window._relations_dock.hide()
            qapp.processEvents()
            assert window._dock_is_open(window._relations_dock) is False
            chip = next(
                hit for hit in overlay._relation_hits
                if hit.kind == kind and tuple(hit.entity_names) == names)
            setter = getattr(
                window._viewport, 'set_selected_overlay_lines', None)
            if callable(setter):
                setter(())
            window._viewport.set_selected_relation(chip)
            window._viewport._last_menu_relation = chip
            qapp.processEvents()
            window._delete_sketch_entity()
            qapp.processEvents()
            text = window._statusbar._msg_label.text()
            assert text == deleted
            assert window._statusbar.holds_over_dof() is True
            QTest.qWait(int((PANEL_DELETED_HOLD_S + 0.5) * 1000))
            qapp.processEvents()
            after = window._statusbar._msg_label.text()
            assert after == expected
            assert after != 'OK'
            return after
        finally:
            _clear_modifiers(qapp)
            closing(window, destroy=True)

    horizontal = _delete_kind('horizontal', ('L1',))
    parallel = _delete_kind('parallel', ('L1', 'L3'))
    assert horizontal != 'OK'
    assert parallel != 'OK'
    assert horizontal == parallel
    assert horizontal == expected


def test_viewport_delete_keeps_refusal_and_held_error(
        qapp, tmp_path, monkeypatch):
    """#3495 A1: hidden-dock Delete must not overwrite ✗ or a held error."""
    from PyQt6.QtTest import QTest

    from kenforma.ui.mainwindow import ERROR_PANEL_SYNC_MS
    from kenforma.ui.sketch_relations import dof_remaining_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    refusal = '✗ relation not added'
    held = 'held error'
    settle_ms = 500 + ERROR_PANEL_SYNC_MS + 150

    def _delete_with_rerun(kind, names, after_run):
        window = _window()
        try:
            overlay = _sit(window, ISSUE_OVERDEFINED)
            window._enter_sketch_select()

            def _rerun():
                after_run(window)

            window._run_now = _rerun
            overlay._relation_hits = _hits_from_source(ISSUE_OVERDEFINED)
            window._show_relations_panel()
            qapp.processEvents()
            window._relations_dock.hide()
            qapp.processEvents()
            assert window._dock_is_open(window._relations_dock) is False
            chip = next(
                hit for hit in overlay._relation_hits
                if hit.kind == kind and tuple(hit.entity_names) == names)
            setter = getattr(
                window._viewport, 'set_selected_overlay_lines', None)
            if callable(setter):
                setter(())
            window._viewport.set_selected_relation(chip)
            window._viewport._last_menu_relation = chip
            qapp.processEvents()
            window._delete_sketch_entity()
            qapp.processEvents()
            text = window._statusbar._msg_label.text()
            QTest.qWait(settle_ms)
            qapp.processEvents()
            settled = window._statusbar._msg_label.text()
            return text, settled
        finally:
            _clear_modifiers(qapp)
            closing(window, destroy=True)

    def _refusal(window):
        # show_error sets both guards; clear _hold_error so only ✗ holds.
        # Dropping the prefix guard must overwrite this with the DOF line.
        window._statusbar.show_error('relation not added')
        window._statusbar._hold_error = False

    def _held_error(window):
        # Held error without the ✗ prefix so only _hold_error holds.
        bar = window._statusbar
        bar._hold_error = True
        bar._msg_label.setText(held)

    after, settled = _delete_with_rerun('horizontal', ('L1',), _refusal)
    assert after == refusal
    assert settled == refusal
    assert after != dof_remaining_status(9)

    after, settled = _delete_with_rerun('horizontal', ('L1',), _held_error)
    assert after == held
    assert settled == held
    assert after != dof_remaining_status(9)


def test_viewport_delete_uses_panel_rows_only_when_dock_visible(
        qapp, tmp_path, monkeypatch):
    """#3464 T1: panel.selected_rows() only when the Relations dock is open."""
    from kenforma.ui.sketch_relations import panel_deleted_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)

    def _prep(window):
        overlay = _sit(window, ADJACENT)
        window._enter_sketch_select()
        window._run_now = lambda: _sync_hits(window, overlay)
        overlay._relation_hits = _hits_from_source(ADJACENT)
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        listed = panel.visible_rows()
        assert len(listed) == 2
        setter = getattr(window._viewport, 'set_selected_overlay_lines', None)
        if callable(setter):
            setter(())
        qapp.processEvents()
        _select_rows(panel, listed)
        qapp.processEvents()
        assert len(panel.selected_rows()) == 2
        assert tuple(window._viewport.selected_overlay_lines or ()) == ()
        return panel

    window = _window()
    try:
        _prep(window)
        before = window._editor.text()
        stack_n = _undo_len(window)
        window._delete_sketch_entity()
        qapp.processEvents()
        gone = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n'
            '    sk.constrain(sk.horizontal(L2))\n',
            '')
        assert window._editor.text() == gone
        assert window._statusbar._msg_label.text() == panel_deleted_status(2)
        assert _undo_len(window) == stack_n + 1
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)

    window = _window()
    try:
        panel = _prep(window)
        dock = window._relations_dock
        dock.hide()
        qapp.processEvents()
        assert window._dock_is_open(dock) is False
        assert len(panel.selected_rows()) == 2
        before = window._editor.text()
        stack_n = _undo_len(window)
        window._delete_sketch_entity()
        qapp.processEvents()
        one = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n',
            '')
        assert window._editor.text() == one
        assert 'sk.horizontal(L2)' in window._editor.text()
        from kenforma.ui.sketch_relations import panel_deleted_status
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)
        assert _undo_len(window) == stack_n + 1
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def _status_texts(panel):
    from PyQt6.QtWidgets import QLabel

    texts = []
    for item in _items(panel):
        widget = panel._list.itemWidget(item)
        label = (
            widget.findChild(QLabel, 'relationsRowStatus')
            if widget is not None else None)
        texts.append(label.text() if label is not None else '')
    return texts


def _mouse_on_entities_item(panel, item, kind, button=Qt.MouseButton.NoButton):
    vp = panel._entities.viewport()
    rect = panel._entities.visualItemRect(item)
    pos = QPointF(rect.center())
    event = _mouse(kind, pos, button)
    app = QApplication.instance()
    if app is not None:
        app.notify(vp, event)
    else:
        QApplication.sendEvent(vp, event)
    filt = getattr(panel, '_entities_filter', None)
    if filt is not None:
        filt.eventFilter(vp, event)


def test_status_column_and_status_combo_on_three_rows(qapp):
    panel = SketchRelationsPanel()
    panel.show()
    qapp.processEvents()
    try:
        rows = (
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13, warning=True),
            _row(2, 'vertical', ('L4',), lineno=14, dangling=True,
                 entities=(RelationEntity('L4', 'line', missing=True),)),
        )
        panel.set_rows(rows)
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        assert [row.status for row in panel.visible_rows()] == [
            'Satisfied', 'Over-defining', 'Dangling']
        assert _status_texts(panel) == [
            'Satisfied', 'Over-defining', 'Dangling']
        panel.set_status_kind(KIND_OVER_DEFINING)
        qapp.processEvents()
        assert _status_texts(panel) == ['Over-defining']
        panel.set_status_kind(KIND_DANGLING)
        qapp.processEvents()
        assert _status_texts(panel) == ['Dangling']
        assert panel._empty.isVisible() is False
        panel.set_rows(())
        qapp.processEvents()
        assert panel._empty.text() == EMPTY_DANGLING
        assert panel._empty.text() == 'No dangling relations.'
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_row_caption_is_painted_once(qapp, tmp_path):
    """B1: item display text is empty; the row widget owns the caption."""
    from PyQt6.QtWidgets import QLabel

    panel = SketchRelationsPanel()
    panel.resize(320, 280)
    panel.show()
    qapp.processEvents()
    try:
        rows = (
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13, warning=True),
            _row(2, 'vertical', ('L4',), lineno=14, dangling=True,
                 entities=(RelationEntity('L4', 'line', missing=True),)),
        )
        panel.set_rows(rows)
        panel.set_scope(SCOPE_ALL)
        qapp.processEvents()
        assert panel._list.count() == 3
        for index, expected in enumerate((
                'Horizontal: L1',
                f'Parallel: L1, L3 {WARNING_BADGE}',
                'Vertical: L4')):
            item = panel._list.item(index)
            assert item.text() == ''
            assert item.data(Qt.ItemDataRole.AccessibleTextRole) == expected
            widget = panel._list.itemWidget(item)
            assert widget is not None
            captions = widget.findChildren(QLabel, 'relationsRowCaption')
            assert len(captions) == 1
            assert captions[0].text() == expected
        grabbed = panel.grab()
        assert not grabbed.isNull()
        path = _save_proof(
            grabbed, 'relations_panel_status_column.png', tmp_path)
        assert path.is_file()
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_entities_list_only_on_single_selection(qapp):
    panel = SketchRelationsPanel()
    panel.show()
    qapp.processEvents()
    try:
        rows = (
            _row(0, 'horizontal', ('L1',), lineno=12),
            _row(1, 'parallel', ('L1', 'L3'), lineno=13,
                 entities=(
                     RelationEntity('L1', 'line', missing=False),
                     RelationEntity('L3', 'line', missing=True),
                 )),
        )
        panel.set_rows(rows)
        qapp.processEvents()
        assert panel._entities.isVisible() is False
        panel.select_relation(rows[1])
        qapp.processEvents()
        assert panel._entities.isVisible() is True
        captions = [
            panel._entities.item(i).text()
            for i in range(panel._entities.count())]
        assert captions == ['L1 line', 'L3 line Missing']
        panel.select_relation(rows[0], additive=True)
        qapp.processEvents()
        assert len(panel.selected_rows()) == 2
        assert panel._entities.isVisible() is False
        panel.select_relation(None)
        qapp.processEvents()
        assert panel._entities.isVisible() is False
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_icon_kind_row_pixmap_is_not_the_letter(qapp):
    panel = SketchRelationsPanel()
    try:
        row = _row(0, 'horizontal', ('L1',))
        icon_pm = panel._row_pixmap(row)
        letter_pm = panel._letter_pixmap(row.letter)
        assert icon_pm.toImage() != letter_pm.toImage()
        stroke_kind = _row(1, 'midpoint', ('L1',))
        stroke = panel._row_pixmap(stroke_kind)
        assert stroke.toImage() != panel._letter_pixmap(
            relation_letter('midpoint')).toImage()
        unknown = _row(2, 'not_a_kind', ('L1',))
        fallback = panel._row_pixmap(unknown)
        other = _row(3, 'also_unknown', ('L1',))
        assert fallback.toImage() == panel._row_pixmap(other).toImage()
        assert fallback.toImage() != panel._letter_pixmap(
            relation_letter('not_a_kind')).toImage()
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_entities_hover_highlights_only_that_entity(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        from kenforma.ui.sketch_relations import list_relations
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(SOURCE.rstrip() + '\n\nprofile()\n')
        sketch = ns['part'].get_feature('profile').params['sketch']
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_rows(list_relations(sketch))
        qapp.processEvents()
        para = next(
            row for row in panel.visible_rows() if row.kind == 'parallel')
        before = window._editor.text()
        panel.select_relation(para)
        qapp.processEvents()
        assert panel._entities.count() == 2
        l3 = next(
            panel._entities.item(i) for i in range(panel._entities.count())
            if panel._entities.item(i).data(Qt.ItemDataRole.UserRole) == 'L3')
        _mouse_on_entities_item(panel, l3, QEvent.Type.MouseMove)
        qapp.processEvents()
        assert overlay._relation_hover_names == {'L3'}
        assert overlay.relation_hover_id is None
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_dangling_delete_is_one_undo_and_restores_source(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import list_relations
    from kenforma.units import execute_kenforma_source

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        window._enter_sketch_select()
        window._run_now = lambda: _sync_hits(window, overlay)
        overlay._relation_hits = _hits_from_source(SOURCE)
        window._show_relations_panel()
        qapp.processEvents()
        ns = execute_kenforma_source(SOURCE.rstrip() + '\n\nprofile()\n')
        sketch = ns['part'].get_feature('profile').params['sketch']
        assert any(expr.kind == 'parallel' for expr in sketch.constraints)
        del sketch._lines['L3']
        assert sketch.get_entity('L3') is None
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_rows(list_relations(sketch))
        qapp.processEvents()
        dangling = next(
            row for row in panel.visible_rows() if row.kind == 'parallel')
        assert dangling.status == 'Dangling'
        assert dangling.entity_names == ('L1', 'L3')
        assert any(
            ent.name == 'L3' and ent.missing for ent in dangling.entities)
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel.select_relation(dangling)
        qapp.processEvents()
        panel._delete.click()
        qapp.processEvents()
        assert 'sk.parallel(L1, L3)' not in window._editor.text()
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_no_source_write_on_status_filter_or_entities_hover(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window)
        window._enter_sketch_select()
        from kenforma.ui.sketch_relations import list_relations
        from kenforma.units import execute_kenforma_source
        ns = execute_kenforma_source(SOURCE.rstrip() + '\n\nprofile()\n')
        sketch = ns['part'].get_feature('profile').params['sketch']
        window._show_relations_panel()
        qapp.processEvents()
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_rows(list_relations(sketch))
        qapp.processEvents()
        before = window._editor.text()
        panel.set_status_kind(KIND_DANGLING)
        qapp.processEvents()
        panel.set_status_kind('')
        panel.set_type_kind('parallel')
        qapp.processEvents()
        para = next(
            row for row in panel.visible_rows() if row.kind == 'parallel')
        panel.select_relation(para)
        qapp.processEvents()
        if panel._entities.count():
            _mouse_on_entities_item(
                panel, panel._entities.item(0), QEvent.Type.MouseMove)
            qapp.processEvents()
        assert window._editor.text() == before
        assert overlay is not None
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_badge_and_marker_paint_probes_differ_by_shape(qapp):
    from PyQt6.QtCore import QRectF
    from PyQt6.QtGui import QColor, QImage, QPainter, QPixmap

    from kenforma.ui.icon_ink import SURFACE
    from kenforma.ui.sketch_relations import paint_relation_chip

    def _paint(*, warning=False, dangling=False, suppressed=False):
        pm = QPixmap(32, 32)
        pm.fill(QColor(SURFACE))
        painter = QPainter(pm)
        paint_relation_chip(
            painter, QRectF(8, 8, 15, 15),
            kind='horizontal', letter='H',
            warning=warning, dangling=dangling, suppressed=suppressed)
        painter.end()
        return pm.toImage()

    def _region(image: QImage, x0, y0, x1, y1):
        return tuple(
            image.pixel(x, y)
            for y in range(y0, y1)
            for x in range(x0, x1)
        )

    satisfied = _paint()
    over = _paint(warning=True)
    dangling = _paint(dangling=True)
    muted = _paint(suppressed=True)
    center = (10, 14, 18, 18)
    corner = (20, 8, 24, 13)
    assert _region(satisfied, *center) == _region(over, *center)
    assert _region(satisfied, *corner) != _region(over, *corner)
    assert _region(over, *corner) != _region(dangling, *corner)
    assert _region(satisfied, *corner) != _region(dangling, *corner)
    assert _region(satisfied, 8, 8, 24, 24) != _region(muted, 8, 8, 24, 24)


def _line(name):
    return type('OverlayLine', (), {
        'write_name': name, 'name': name, 'kernel_name': '',
    })()


def _arm_replace(window, panel, name):
    """Canvas-pick ``name`` so Replace enables without changing the row."""
    window._viewport._selected_overlay = (_line(name),)
    window._sync_relations_replacement_pick(panel)


def _open_panel(window, overlay, source):
    window._enter_sketch_select()
    window._run_now = lambda: _sync_hits(window, overlay)
    overlay._relation_hits = _hits_from_source(source)
    window._show_relations_panel()


def test_suppress_is_one_undo_and_restores_source(
        qapp, tmp_path, monkeypatch):
    from kenforma.runner import Classification, RunResult
    from kenforma.ui.sketch_relations import (
        MSG_PANEL_SUPPRESSED_ONE, panel_suppress_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        listed = panel.visible_rows()
        assert listed
        panel.select_relation(listed[0])
        qapp.processEvents()
        assert panel._suppress.isEnabled() is True
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._suppress.click()
        qapp.processEvents()
        assert '    # sk.constrain(sk.horizontal(L1))\n' in window._editor.text()
        assert window._editor.text() != before
        expected = panel_suppress_status(1, 0)
        assert expected == MSG_PANEL_SUPPRESSED_ONE
        assert expected == 'Suppressed 1 relation. Ctrl+Z to undo.'
        assert window._statusbar._msg_label.text() == expected
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            warnings=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == expected
        assert window._statusbar.holds_over_dof() is True
        assert window._viewport._dof_status_may_replace() is False
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        _ctrl_y(window)
        qapp.processEvents()
        assert '    # sk.constrain(sk.horizontal(L1))\n' in window._editor.text()
        assert _undo_len(window) == stack_n + 1
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_unsuppress_restores_statement_byte_identical(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        before = window._editor.text()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        commented = window._editor.text()
        assert commented != before
        suppressed = [row for row in panel.visible_rows() if row.suppressed]
        assert suppressed
        panel.select_relation(suppressed[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        assert window._editor.text() == before
        from kenforma.runner import Classification, RunResult
        from kenforma.ui.sketch_relations import MSG_PANEL_RESTORED_ONE
        assert MSG_PANEL_RESTORED_ONE == 'Restored 1 relation. Ctrl+Z to undo.'
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_ONE
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=False,
            errors=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_ONE
        assert window._statusbar.holds_over_dof() is True
        assert '    sk.constrain(sk.horizontal(L1))\n' in before
        assert before[before.index('    sk.constrain(sk.horizontal(L1))\n'):].startswith(
            '    sk.constrain(sk.horizontal(L1))\n')
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppressed_filter_restore_holds_over_dof(
        qapp, tmp_path, monkeypatch):
    from kenforma.runner import Classification, RunResult
    from kenforma.ui.sketch_relations import MSG_PANEL_RESTORED_ONE

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        _open_panel(window, overlay, SOURCE)
        qapp.processEvents()
        panel = window._relations_panel
        horiz = next(
            row for row in panel.visible_rows() if row.kind == 'horizontal')
        panel.select_relation(horiz)
        qapp.processEvents()
        assert panel._suppress.text() == SUPPRESS_LABEL
        panel._suppress.click()
        qapp.processEvents()
        panel.set_status_kind(KIND_SUPPRESSED)
        qapp.processEvents()
        visible = panel.visible_rows()
        assert len(visible) == 1
        assert visible[0].suppressed is True
        assert visible[0].kind == 'horizontal'
        panel.select_relation(visible[0])
        qapp.processEvents()
        assert panel._suppress.text() == RESTORE_LABEL
        assert panel._suppress.toolTip() == TIP_RESTORE
        panel._suppress.click()
        qapp.processEvents()
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_ONE
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            warnings=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_ONE
        assert window._statusbar.holds_over_dof() is True
        assert window._viewport._dof_status_may_replace() is False
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppressed_row_stays_listed_and_is_excluded_from_solve(
        qapp, tmp_path, monkeypatch):
    from kenforma.solver.solver import entity_dof
    from kenforma.units import execute_kenforma_source

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        before_ns = execute_kenforma_source(
            HORIZONTAL.rstrip() + '\n\nprofile()\n')
        before_sk = before_ns['part'].get_feature('profile').params['sketch']
        before_dof = entity_dof(before_sk).total_dof
        assert any(expr.kind == 'horizontal' for expr in before_sk.constraints)
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        rows = panel.visible_rows()
        assert any(row.suppressed and row.kind == 'horizontal' for row in rows)
        access = [
            item.data(Qt.ItemDataRole.AccessibleTextRole)
            for item in _items(panel)]
        assert any('suppressed' in str(text).lower() for text in access)
        after_ns = execute_kenforma_source(
            window._editor.text().rstrip() + '\n\nprofile()\n')
        after_sk = after_ns['part'].get_feature('profile').params['sketch']
        assert not any(expr.kind == 'horizontal' for expr in after_sk.constraints)
        after_dof = entity_dof(after_sk).total_dof
        assert after_dof > before_dof
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_semicolon_joined_targets_call_index(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SEMICOLON)
        _open_panel(window, overlay, SEMICOLON)
        qapp.processEvents()
        panel = window._relations_panel
        rows = panel.visible_rows()
        second = next(row for row in rows if row.entity_names == ('L2',))
        assert second.call_index == 1
        panel.select_relation(second)
        qapp.processEvents()
        before = window._editor.text()
        panel._suppress.click()
        qapp.processEvents()
        text = window._editor.text()
        assert 'sk.constrain(sk.horizontal(L1))' in text
        assert '# sk.constrain(sk.horizontal(L2))' in text
        assert 'sk.constrain(sk.horizontal(L1)); sk.constrain(sk.horizontal(L2))' not in text
        assert text != before
        suppressed = [row for row in panel.visible_rows() if row.suppressed]
        assert suppressed
        panel.select_relation(suppressed[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        assert window._editor.text() == before
        from kenforma.ui.sketch_relations import MSG_PANEL_RESTORED_ONE
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_ONE
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_multi_arg_round_trip_restores_source(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import MSG_PANEL_RESTORED_ONE

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, MULTI_ARG)
        _open_panel(window, overlay, MULTI_ARG)
        qapp.processEvents()
        panel = window._relations_panel
        first = next(
            row for row in panel.visible_rows() if row.kind == 'horizontal')
        panel.select_relation(first)
        qapp.processEvents()
        before = window._editor.text()
        panel._suppress.click()
        qapp.processEvents()
        assert before != window._editor.text()
        suppressed = [row for row in panel.visible_rows() if row.suppressed]
        assert suppressed
        panel.select_relation(suppressed[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        assert window._editor.text() == before
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_ONE
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_replace_operand_rewrites_only_that_statement(
        qapp, tmp_path, monkeypatch):
    from kenforma.runner import Classification, RunResult
    from kenforma.ui.sketch_relations import panel_replaced_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        _open_panel(window, overlay, ADJACENT)
        qapp.processEvents()
        panel = window._relations_panel
        first = next(
            row for row in panel.visible_rows() if row.entity_names == ('L1',))
        panel.select_relation(first)
        qapp.processEvents()
        assert panel._replace.isEnabled() is False
        assert panel._replace.toolTip() == TIP_REPLACE_NEED_PICK
        _arm_replace(window, panel, 'L2')
        assert panel._replace.isEnabled() is True
        assert panel._replace.toolTip() == TIP_REPLACE
        panel._replace.click()
        qapp.processEvents()
        text = window._editor.text()
        assert 'sk.constrain(sk.horizontal(L2))' in text
        assert 'sk.constrain(sk.horizontal(L2))\n    sk.constrain(sk.horizontal(L2))' in text
        assert text.count('sk.constrain(sk.horizontal(L2))') == 2
        assert 'sk.constrain(sk.horizontal(L1))' not in text
        expected = panel_replaced_status('L1', 'L2')
        assert expected == 'Replaced L1 with L2. Ctrl+Z to undo.'
        assert window._statusbar._msg_label.text() == expected
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            warnings=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == expected
        assert window._statusbar.holds_over_dof() is True
        assert window._viewport._dof_status_may_replace() is False
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_replace_is_one_undo_and_restores_source(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        _open_panel(window, overlay, ADJACENT)
        qapp.processEvents()
        panel = window._relations_panel
        first = next(
            row for row in panel.visible_rows() if row.entity_names == ('L1',))
        panel.select_relation(first)
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        _arm_replace(window, panel, 'L2')
        panel._replace.click()
        qapp.processEvents()
        assert window._editor.text() != before
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        _ctrl_y(window)
        qapp.processEvents()
        assert 'sk.constrain(sk.horizontal(L2))' in window._editor.text()
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_replace_multi_arg_rewrites_only_that_operand(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, MULTI_ARG)
        _open_panel(window, overlay, MULTI_ARG)
        qapp.processEvents()
        panel = window._relations_panel
        first = next(row for row in panel.visible_rows() if row.kind == 'horizontal')
        panel.select_relation(first)
        qapp.processEvents()
        before = window._editor.text()
        _arm_replace(window, panel, 'L2')
        panel._replace.click()
        qapp.processEvents()
        text = window._editor.text()
        assert text == before.replace(
            'sk.constrain(sk.horizontal(L1), sk.vertical(L2))',
            'sk.constrain(sk.horizontal(L2), sk.vertical(L2))')
        assert text.count('sk.vertical(L2)') == 1
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_replace_incompatible_operand_refuses_and_writes_nothing(
        qapp, tmp_path, monkeypatch):
    from kenforma.runner import Classification, RunResult
    from kenforma.ui.sketch_relation_edit import MSG_INCOMPATIBLE

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        _arm_replace(window, panel, 'A')
        panel._replace.click()
        qapp.processEvents()
        assert MSG_INCOMPATIBLE == (
            'That entity is the wrong type for this relation; nothing was replaced.')
        refused = (
            '✗ That entity is the wrong type for this relation; nothing was replaced. '
            'Pick an entity of the same type.')
        assert window._statusbar._msg_label.text() == refused
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            warnings=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == refused
        assert window._statusbar.holds_over_dof() is True
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_replace_same_row_pick_refuses_and_writes_nothing(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relation_edit import MSG_NO_REPLACEMENT

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        _open_panel(window, overlay, SOURCE)
        qapp.processEvents()
        panel = window._relations_panel
        row = next(
            item for item in panel.visible_rows() if item.kind == 'parallel')
        panel.select_relation(row)
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        _arm_replace(window, panel, 'L3')
        assert panel._replace.isEnabled() is False
        assert panel._replace.toolTip() == TIP_REPLACE_NEED_PICK
        window._replace_panel_relation()
        qapp.processEvents()
        assert MSG_NO_REPLACEMENT == (
            'Select a sketch entity to replace that operand.')
        refused = f'✗ {MSG_NO_REPLACEMENT}'
        assert window._statusbar._msg_label.text() == refused
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
        assert 'sk.parallel(L3, L3)' not in before
        assert 'sk.parallel(L3, L3)' not in window._editor.text()
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_stale_line_refuses_and_writes_nothing(
        qapp, tmp_path, monkeypatch):
    from kenforma.runner import Classification, RunResult
    from kenforma.ui.sketch_relation_delete import (
        MSG_CHANGED, MSG_LOOP, MSG_NOT_FOUND, MSG_PARSE,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=3),)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        stale = panel.visible_rows()
        assert stale
        panel.select_relation(stale[0])
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._suppress.click()
        qapp.processEvents()
        assert MSG_CHANGED == (
            'The constrain() line no longer matches; nothing was deleted.')
        assert MSG_LOOP == (
            'That relation was generated in a loop; nothing was deleted.')
        assert MSG_NOT_FOUND == 'That relation is not in the file.'
        assert MSG_PARSE == (
            'The edited file would not parse; nothing was deleted.')
        refused = (
            '✗ The constrain() line no longer matches; nothing was deleted. '
            'Run again (F5), then delete it.')
        assert window._statusbar._msg_label.text() == refused
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            warnings=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == refused
        assert window._statusbar.holds_over_dof() is True
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_refusal_preserves_held_error(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        bar = window._statusbar
        bar.show_error('run exploded')
        held = bar._msg_label.text()
        assert held.startswith('✗ ')
        assert bar._hold_error is True
        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=3),)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        before = window._editor.text()
        panel._suppress.click()
        qapp.processEvents()
        assert window._editor.text() == before
        assert bar._msg_label.text() == held
        assert bar._hold_error is True
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_second_refusal_shows_after_clean_solve(
        qapp, tmp_path, monkeypatch):
    from kenforma.runner import Classification, RunResult

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, LOOP)
        _open_panel(window, overlay, LOOP)
        qapp.processEvents()
        panel = window._relations_panel
        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=3),)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        first = (
            '✗ The constrain() line no longer matches; nothing was deleted. '
            'Run again (F5), then delete it.')
        assert window._statusbar._msg_label.text() == first
        window._statusbar.update_from_result(RunResult(
            file_path='plate.kenforma',
            classification=Classification.UNCONTROLLED,
            success=True,
            warnings=['Sketch may be overconstrained'],
            run_time=0.01,
        ))
        assert window._statusbar._msg_label.text() == first
        assert window._statusbar._hold_error is False
        assert window._statusbar.holds_over_dof() is True
        overlay._relation_hits = _hits_from_source(LOOP)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        second = (
            '✗ That relation was generated in a loop; nothing was deleted. '
            'Delete that constrain() call by hand.')
        assert second != first
        assert window._statusbar._msg_label.text() == second
        assert window._statusbar._hold_error is False
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_replace_refusal_preserves_prior_refusal_status(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relation_edit import MSG_INCOMPATIBLE

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, HORIZONTAL)
        _open_panel(window, overlay, HORIZONTAL)
        qapp.processEvents()
        panel = window._relations_panel
        overlay._relation_hits = (
            _chip(0, names=('L1',), kind='horizontal', lineno=3),)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        stale = (
            '✗ The constrain() line no longer matches; nothing was deleted. '
            'Run again (F5), then delete it.')
        assert window._statusbar._msg_label.text() == stale
        overlay._relation_hits = _hits_from_source(HORIZONTAL)
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        _arm_replace(window, panel, 'A')
        panel._replace.click()
        qapp.processEvents()
        assert MSG_INCOMPATIBLE == (
            'That entity is the wrong type for this relation; nothing was replaced.')
        refused = (
            '✗ That entity is the wrong type for this relation; nothing was replaced. '
            'Pick an entity of the same type.')
        assert window._statusbar._msg_label.text() == refused
        assert 'sk.constrain(sk.horizontal(L1))' in window._editor.text()
        bar = window._statusbar
        bar.show_error('run exploded')
        held = bar._msg_label.text()
        assert bar._hold_error is True
        panel._replace.click()
        qapp.processEvents()
        assert bar._msg_label.text() == held
        assert bar._hold_error is True
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_no_source_write_on_suppress_or_replace_hover_select(
        qapp, tmp_path, monkeypatch):
    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        _open_panel(window, overlay, SOURCE)
        qapp.processEvents()
        panel = window._relations_panel
        before = window._editor.text()
        rows = panel.visible_rows()
        assert rows
        item = panel._list.item(0)
        _mouse_on_list_item(panel, item, QEvent.Type.MouseMove)
        qapp.processEvents()
        _select_rows(panel, rows[:2] if len(rows) > 1 else rows)
        qapp.processEvents()
        panel.set_type_kind('horizontal')
        qapp.processEvents()
        panel.set_type_kind('')
        qapp.processEvents()
        assert window._editor.text() == before
        listed = panel.visible_rows()
        if len(listed) > 1:
            _select_rows(panel, listed[:2])
            qapp.processEvents()
            assert panel._suppress.isEnabled() is True
            assert panel._replace.isEnabled() is False
        panel._list.clearSelection()
        panel.select_relation(panel.visible_rows()[0])
        qapp.processEvents()
        assert panel._replace.isEnabled() is False
        assert panel._replace.toolTip() == TIP_REPLACE_NEED_PICK
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_on_dangling_row_keeps_dangling_status(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import list_relations
    from kenforma.units import execute_kenforma_source

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        _open_panel(window, overlay, SOURCE)
        qapp.processEvents()
        ns = execute_kenforma_source(SOURCE.rstrip() + '\n\nprofile()\n')
        sketch = ns['part'].get_feature('profile').params['sketch']
        del sketch._lines['L3']
        window._sitting_live_sketch = lambda: sketch
        panel = window._relations_panel
        panel.set_scope(SCOPE_ALL)
        panel.set_rows(list_relations(sketch, source=SOURCE, placed=window._viewport.sketch_plane))
        qapp.processEvents()
        dangling = next(
            row for row in panel.visible_rows() if row.kind == 'parallel')
        assert dangling.status == 'Dangling'
        panel.select_relation(dangling)
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        rows = panel.visible_rows()
        marked = [row for row in rows if row.suppressed]
        assert marked
        assert marked[0].kind == 'parallel'
        assert marked[0].status == 'Dangling'
        assert marked[0].dangling is True
        assert '# sk.constrain(sk.parallel(L1, L3))' in window._editor.text()
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_two_separate_statements_is_one_undo(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import panel_suppress_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        _open_panel(window, overlay, ADJACENT)
        qapp.processEvents()
        panel = window._relations_panel
        rows = panel.visible_rows()
        assert len(rows) == 2
        _select_rows(panel, rows)
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._suppress.click()
        qapp.processEvents()
        expected = before.replace(
            '    sk.constrain(sk.horizontal(L1))\n',
            '    # sk.constrain(sk.horizontal(L1))\n',
        ).replace(
            '    sk.constrain(sk.horizontal(L2))\n',
            '    # sk.constrain(sk.horizontal(L2))\n',
        )
        assert window._editor.text() == expected
        assert window._statusbar._msg_label.text() == panel_suppress_status(2, 0)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_both_args_of_one_constrain_is_one_undo(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import panel_suppress_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, MULTI_ARG)
        _open_panel(window, overlay, MULTI_ARG)
        qapp.processEvents()
        panel = window._relations_panel
        rows = panel.visible_rows()
        assert len(rows) == 2
        _select_rows(panel, rows)
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._suppress.click()
        qapp.processEvents()
        expected = before.replace(
            '    sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n',
            '    # sk.constrain(sk.horizontal(L1), sk.vertical(L2))\n',
        )
        assert window._editor.text() == expected
        assert window._statusbar._msg_label.text() == panel_suppress_status(2, 0)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_two_semicolon_calls_is_one_undo(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import panel_suppress_status

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SEMICOLON)
        _open_panel(window, overlay, SEMICOLON)
        qapp.processEvents()
        panel = window._relations_panel
        rows = panel.visible_rows()
        assert len(rows) == 2
        _select_rows(panel, rows)
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._suppress.click()
        qapp.processEvents()
        assert window._editor.text() != before
        assert window._statusbar._msg_label.text() == panel_suppress_status(2, 0)
        assert _undo_len(window) == stack_n + 1
        _ctrl_z(window)
        qapp.processEvents()
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_mixed_selection_suppresses_only_live_rows(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import (
        MSG_PANEL_RESTORED_MANY, panel_suppress_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, SOURCE)
        _open_panel(window, overlay, SOURCE)
        qapp.processEvents()
        panel = window._relations_panel
        original = window._editor.text()
        horiz = next(
            row for row in panel.visible_rows() if row.kind == 'horizontal')
        panel.select_relation(horiz)
        qapp.processEvents()
        panel._suppress.click()
        qapp.processEvents()
        rows = panel.visible_rows()
        assert any(row.suppressed for row in rows)
        assert any(not row.suppressed for row in rows)
        assert [row.kind for row in rows] == ['horizontal', 'parallel']
        _select_rows(panel, rows)
        qapp.processEvents()
        assert panel._suppress.text() == SUPPRESS_LABEL
        panel._suppress.click()
        qapp.processEvents()
        expected = original.replace(
            '    sk.constrain(sk.horizontal(L1))\n',
            '    # sk.constrain(sk.horizontal(L1))\n',
        ).replace(
            '    sk.constrain(sk.parallel(L1, L3))\n',
            '    # sk.constrain(sk.parallel(L1, L3))\n',
        )
        assert window._editor.text() == expected
        assert window._statusbar._msg_label.text() == panel_suppress_status(1, 0)
        _select_rows(panel, panel.visible_rows())
        qapp.processEvents()
        assert panel._suppress.text() == RESTORE_LABEL
        panel._suppress.click()
        qapp.processEvents()
        assert window._editor.text() == original
        assert window._statusbar._msg_label.text() == MSG_PANEL_RESTORED_MANY.format(
            n=2)
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_suppress_partial_refusal_writes_nothing(
        qapp, tmp_path, monkeypatch):
    from kenforma.ui.sketch_relations import MSG_PANEL_SUPPRESS_REFUSED_ONE

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        _open_panel(window, overlay, ADJACENT)
        qapp.processEvents()
        live = _hits_from_source(ADJACENT)[0]
        overlay._relation_hits = (
            live,
            _chip(1, names=('L2',), kind='horizontal', lineno=3),
        )
        window._refresh_relations_panel(keep_scope=True)
        qapp.processEvents()
        panel = window._relations_panel
        rows = panel.visible_rows()
        assert len(rows) == 2
        _select_rows(panel, rows)
        qapp.processEvents()
        before = window._editor.text()
        stack_n = _undo_len(window)
        panel._suppress.click()
        qapp.processEvents()
        refused = f'✗ {MSG_PANEL_SUPPRESS_REFUSED_ONE}'
        assert window._statusbar._msg_label.text() == refused
        assert window._editor.text() == before
        assert _undo_len(window) == stack_n
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_delete_all_always_confirms(qapp, tmp_path, monkeypatch):
    from PyQt6.QtWidgets import QMessageBox

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    answers = []

    def _question(*_args, **_kwargs):
        answers.append(True)
        return QMessageBox.StandardButton.No

    monkeypatch.setattr(QMessageBox, 'question', staticmethod(_question))
    window = _window()
    try:
        overlay = _sit(window, ADJACENT)
        _open_panel(window, overlay, ADJACENT)
        qapp.processEvents()
        panel = window._relations_panel
        assert panel._delete_all.text() == 'Delete all (2)'
        before = window._editor.text()
        panel._delete_all.click()
        qapp.processEvents()
        assert len(answers) == 1
        assert window._editor.text() == before
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_footer_buttons_fit_default_dock_width(qapp):
    panel = SketchRelationsPanel()
    try:
        panel.resize(280, 400)
        panel.show()
        qapp.processEvents()
        panel._delete_all.setText('Delete all (2)')
        qapp.processEvents()
        bounds = panel.rect()
        for button in (
                panel._delete, panel._delete_all, panel._suppress,
                panel._replace):
            geo = button.geometry()
            assert geo.width() > 0
            assert geo.height() > 0
            assert geo.left() >= 0
            assert geo.right() <= bounds.width()
            assert geo.bottom() <= bounds.height()
    finally:
        panel.close()
        panel.deleteLater()
        qapp.processEvents()


def test_hidden_dock_delete_holds_deleted_sentence(
        qapp, tmp_path, monkeypatch):
    """#3504: hidden-dock Delete keeps the panel sentence for ~3 s."""
    from PyQt6.QtTest import QTest

    from kenforma.ui.sketch_relations import (
        PANEL_DELETED_HOLD_S, dof_remaining_status, panel_deleted_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ISSUE_OVERDEFINED)
        window._enter_sketch_select()
        real_run = KenformaMainWindow._run_now.__get__(
            window, KenformaMainWindow)

        def _rerun():
            real_run()
            overlay._relation_hits = _hits_from_source(window._editor.text())

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(ISSUE_OVERDEFINED)
        window._show_relations_panel()
        qapp.processEvents()
        window._relations_dock.hide()
        qapp.processEvents()
        assert window._dock_is_open(window._relations_dock) is False
        chip = next(
            hit for hit in overlay._relation_hits
            if hit.kind == 'horizontal' and tuple(hit.entity_names) == ('L1',))
        setter = getattr(window._viewport, 'set_selected_overlay_lines', None)
        if callable(setter):
            setter(())
        window._viewport.set_selected_relation(chip)
        window._viewport._last_menu_relation = chip
        qapp.processEvents()
        window._delete_sketch_entity()
        qapp.processEvents()
        summary = panel_deleted_status(1)
        assert window._statusbar._msg_label.text() == summary
        assert window._statusbar.holds_over_dof() is True
        assert window._viewport._dof_status_may_replace() is False
        QTest.qWait(int((PANEL_DELETED_HOLD_S + 0.5) * 1000))
        qapp.processEvents()
        text = window._statusbar._msg_label.text()
        assert text != summary
        assert text == dof_remaining_status(9)
        assert text != 'OK'
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)


def test_run_and_undo_share_overconstrained_wording(
        qapp, tmp_path, monkeypatch):
    """#3504: over-defining wording is one string on Run and after undo."""
    from kenforma.ui.sketch_relations import (
        overconstrained_status, panel_deleted_status,
    )

    _isolate(monkeypatch, tmp_path / 'settings.ini', tmp_path)
    window = _window()
    try:
        overlay = _sit(window, ISSUE_OVERDEFINED)
        window._enter_sketch_select()
        real_run = KenformaMainWindow._run_now.__get__(
            window, KenformaMainWindow)

        def _rerun():
            real_run()
            _sync_hits(window, overlay, warning_kinds=('parallel',))

        window._run_now = _rerun
        overlay._relation_hits = _hits_from_source(
            ISSUE_OVERDEFINED, warning_kinds=('parallel',))
        window._show_relations_panel()
        qapp.processEvents()
        expected = overconstrained_status()
        window._run_now()
        qapp.processEvents()
        assert window._statusbar._msg_label.text() == expected
        assert window._statusbar._msg_label.text() != 'OK'

        window._relations_dock.hide()
        qapp.processEvents()
        chip = next(
            hit for hit in overlay._relation_hits
            if hit.kind == 'parallel' and tuple(hit.entity_names) == (
                'L1', 'L3'))
        setter = getattr(window._viewport, 'set_selected_overlay_lines', None)
        if callable(setter):
            setter(())
        window._viewport.set_selected_relation(chip)
        window._viewport._last_menu_relation = chip
        qapp.processEvents()
        window._delete_sketch_entity()
        qapp.processEvents()
        assert window._statusbar._msg_label.text() == panel_deleted_status(1)

        _ctrl_z(window)
        qapp.processEvents()
        deliver = getattr(window._viewport, '_deliver_dof', None)
        if callable(deliver):
            deliver()
        publish = getattr(window._viewport, '_publish_dof_chrome', None)
        if callable(publish):
            window._viewport._dof_chrome_key = None
            window._viewport._dof_status_sent = None
            publish()
        qapp.processEvents()
        text = window._statusbar._msg_label.text()
        assert text == expected
        assert ': redundant' not in text
        assert text != 'OK'
    finally:
        _clear_modifiers(qapp)
        closing(window, destroy=True)
