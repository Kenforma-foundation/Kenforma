"""Offscreen Qt: flyout menus, distinct variant icons, last-used face.

QT_QPA_PLATFORM=offscreen. A stub QMainWindow is enough for
``build_sketch_toolbar`` and a QMenu grab. The S1 overflow pin builds
a KenformaMainWindow (no GL) so Relations, Construction, and Search
layout the same as the sitting-sketch chrome.
"""
from __future__ import annotations

import os

from ._qt import require_editor_qt, shots_dir

require_editor_qt()

import pytest                                                  # noqa: E402
from PyQt6.QtCore import QPoint, QSettings, Qt                 # noqa: E402
from PyQt6.QtWidgets import QApplication, QMainWindow          # noqa: E402


@pytest.fixture
def qapp():
    yield QApplication.instance() or QApplication([])

from kenforma.ui.command_palette import BoundCommand, CommandPalette  # noqa: E402
from kenforma.ui.primary_chrome import command_by_id           # noqa: E402
from kenforma.ui.primary_icons import icon_for                 # noqa: E402
from kenforma.ui.qt_alive import toolbar_widget_for_action     # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow          # noqa: E402
from kenforma.ui.sketch_flyouts import (                       # noqa: E402
    DISABLED_TIP, FAMILY_LABELS, apply_flyout_button_style,
    build_sketch_toolbar, flyout_tool_button_style, remembered,
    sync_sketch_toolbar,
)
from ._ui_window import closing, without_gl                    # noqa: E402


class _Viewport:
    sketch_plane = object()
    sketch_tool = ''


class _Win(QMainWindow):
    def __init__(self, store):
        super().__init__()
        self._store = store
        self._last_part = object()
        self._mate_result = None
        self._viewport = _Viewport()
        self.picked = []

    def _set_sketch_tool(self, tool: str) -> None:
        self.picked.append(tool)
        self._viewport.sketch_tool = tool
        from kenforma.ui.sketch_flyouts import remember
        remember(tool, self._store)
        sync_sketch_toolbar(self)

    def _settings(self):
        return self._store


def test_shots_dir_falls_back_when_artifact_root_unwritable(tmp_path, monkeypatch):
    monkeypatch.delenv('KENFORMA_SHOTS_DIR', raising=False)

    def _boom(path, exist_ok=False):
        raise PermissionError(13, 'Permission denied', path)

    monkeypatch.setattr(os, 'makedirs', _boom)
    assert shots_dir(tmp_path) == str(tmp_path)


def _overflow_button(toolbar):
    from PyQt6.QtWidgets import QToolButton

    return toolbar.findChild(QToolButton, 'qt_toolbar_ext_button')


def _action_visible_on_bar(toolbar, action) -> bool:
    widget = toolbar_widget_for_action(toolbar, action)
    return widget is not None and widget.isVisible()


def test_offscreen_flyouts_distinct_icons_and_menu_grab(qapp, tmp_path):
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    w = _Win(store)
    w.resize(1400, 900)
    w.show()
    QApplication.processEvents()
    tb = build_sketch_toolbar(w)
    assert tb is w._sketch_toolbar
    assert tb.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextUnderIcon
    by = {b._flyout_family: b for b in w._sketch_flyout_buttons}
    assert by['line'].toolButtonStyle() == (
        Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    assert {family: by[family].text() for family in FAMILY_LABELS} == (
        FAMILY_LABELS)
    w.resize(1280, 900)
    QApplication.processEvents()
    apply_flyout_button_style(w)
    assert tb.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert by['rectangle'].toolButtonStyle() == (
        Qt.ToolButtonStyle.ToolButtonIconOnly)
    assert flyout_tool_button_style(1024) == Qt.ToolButtonStyle.ToolButtonIconOnly
    assert flyout_tool_button_style(1400) == (
        Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
    arc = by['arc'].menu()
    labels = {act.text(): act for act in arc.actions()}
    assert labels['Centerpoint Arc'].isEnabled() is True
    assert labels['3 Point Arc'].isEnabled() is True
    assert 'Tangent Arc' in labels
    assert labels['Tangent Arc'].isEnabled() is True
    assert labels['Tangent Arc'].toolTip() == (
        'Tangent Arc: endpoint of a line or arc, then the end')
    move = by['move'].menu()
    move_labels = [act.text() for act in move.actions() if act.text()]
    assert move_labels == [
        'Move Entities', 'Copy Entities', 'Rotate Entities',
        'Scale Entities', 'Stretch Entities']
    assert len(move_labels) == 5
    labels['3 Point Arc'].trigger()
    assert w.picked == ['three_point_arc']
    assert remembered('arc', store) == 'three_point_arc'
    assert by['arc'].defaultAction().text() == '3 Point Arc'
    keys = ('sketch_arc', 'sketch_three_point_arc', 'sketch_tangent_arc')
    images = [icon_for(k).pixmap(20, 20).toImage() for k in keys]
    assert images[0] != images[1]
    assert images[0] != images[2]
    assert images[1] != images[2]
    shots = shots_dir(tmp_path)
    for key in keys:
        assert icon_for(key).pixmap(40, 40).save(
            os.path.join(shots, f'{key}.png'))
    for family, name in (
            ('line', 'sketch_flyout_line_variants.png'),
            ('rectangle', 'sketch_flyout_rectangle_variants.png'),
            ('arc', 'sketch_flyout_arc_variants.png')):
        menu = by[family].menu()
        menu.popup(QPoint(40, 40))
        QApplication.processEvents()
        grabbed = menu.grab()
        assert grabbed.width() > 80 and grabbed.height() > 40
        assert grabbed.save(os.path.join(shots, name))
        menu.close()
    w.close()


def test_offscreen_tangent_arc_palette_row_is_live(qapp):
    """Tangent Arc is a live flyout row, not a greyed stub."""
    tangent = command_by_id('sketch_tangent_arc')
    assert tangent is not None
    pal = CommandPalette()
    pal.set_commands([BoundCommand(tangent, trigger=lambda: None)])
    pal._on_query('Tangent Arc')
    item = pal._list.item(0)
    assert item.text() == 'Tangent Arc'
    assert DISABLED_TIP not in item.text()
    assert item.toolTip() != DISABLED_TIP
    pal.close()


def test_sketch_toolbar_fits_1280_and_keeps_search_at_1024(
        qapp, tmp_path, monkeypatch):
    """S1: nothing in » at 1280; Search stays on primary at 1024."""
    store = QSettings(str(tmp_path / 'k.ini'), QSettings.Format.IniFormat)
    monkeypatch.setattr(KenformaMainWindow, '_settings', lambda self: store)
    with without_gl():
        w = KenformaMainWindow()
    try:
        w._last_part = object()
        w._run_now = lambda: None
        w._editor.setText(
            "from kenforma.units import mm\n"
            "from kenforma.part import Part\npart = Part(name='plate')\n")
        w.show()
        QApplication.processEvents()
        w._sketch_on_standard('xy')
        w._ensure_construction_on_sketch_toolbar()
        w._ensure_relations_on_sketch_toolbar()
        assert w._viewport.sketch_plane is not None
        tb = w._sketch_toolbar
        assert tb is not None and tb.isVisible()

        w.resize(1280, 900)
        QApplication.processEvents()
        apply_flyout_button_style(w)
        QApplication.processEvents()
        ext = _overflow_button(tb)
        assert ext is None or not ext.isVisible()
        assert _action_visible_on_bar(
            tb, w._display_delete_relations_action)
        assert _action_visible_on_bar(tb, w._sketch_construction_action)
        shots = shots_dir(tmp_path)
        assert w.grab().save(os.path.join(
            shots, 'sketch_toolbar_1280.png'))

        w.resize(1024, 900)
        QApplication.processEvents()
        apply_flyout_button_style(w)
        QApplication.processEvents()
        search = toolbar_widget_for_action(w._toolbar, w._search_action)
        assert search is not None and search.isVisible()
        assert w.grab().save(os.path.join(
            shots, 'sketch_toolbar_1024.png'))
    finally:
        closing(w, destroy=True)
