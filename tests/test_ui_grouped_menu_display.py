"""
Grouped right-click menus, on a real QMenu.

A right-click on a face and on a tree feature fills the same helper.
``QMenu.exec`` is not called — that would hang an offscreen job.
QSettings go to an ini under ``tmp_path``.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import QEvent, QPoint, QPointF, QSettings, Qt  # noqa: E402
from PyQt6.QtGui import QContextMenuEvent, QMouseEvent       # noqa: E402
from PyQt6.QtWidgets import QApplication, QMenu              # noqa: E402

from kenforma.part import Material, Part                     # noqa: E402
from kenforma.units import UnitSystem, inch, degree          # noqa: E402
from kenforma.ui.context_menu import (                       # noqa: E402
    FACE_IN_PART, MenuState, Target, entries_for,
)
from kenforma.ui.feature_tree import FeatureTreePanel        # noqa: E402
from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from ._ui_window import closing                              # noqa: E402

pytestmark = pytest.mark.display


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def settings_file(tmp_path):
    return tmp_path / 'settings.ini'


@pytest.fixture
def isolated_settings(settings_file, monkeypatch):
    """KenformaMainWindow QSettings live under tmp_path (#3089 class)."""
    def _settings(self):
        return QSettings(str(settings_file), QSettings.Format.IniFormat)

    monkeypatch.setattr(KenformaMainWindow, '_settings', _settings)
    store = QSettings(str(settings_file), QSettings.Format.IniFormat)
    store.sync()
    return settings_file


def _part():
    part = Part(units=UnitSystem(length=inch, angle=degree), name='bracket',
                material=Material.aluminum())

    @part.sketch(part.XY_plane, name='profile')
    def profile(sk):
        sk.polyline([
            (0 * inch, 0 * inch), (2 * inch, 0 * inch),
            (2 * inch, 1 * inch), (0 * inch, 1 * inch),
        ])
        return sk
    part.extrude(profile, depth=0.5 * inch, name='Boss1')
    return part


def _row_for(panel, name):
    for i in range(panel._tree.topLevelItemCount()):
        item = panel._tree.topLevelItem(i)
        data = item.data(0, Qt.ItemDataRole.UserRole)
        if data and data[0] == 'feature' and data[1].name == name:
            return item, data[1]
    raise AssertionError(f'no row for {name!r}')


def _menu_snapshot(menu):
    """Labels and separators, skipping disabled headers."""
    rows = []
    for action in menu.actions():
        if action.isSeparator():
            rows.append('separator')
            continue
        rows.append(action.text())
    return rows


def _action_for(actions, key):
    for action_key, action in actions:
        if action_key == key:
            return action
    raise AssertionError(f'no action {key!r}')


class TestAFaceRightClickIsGrouped:
    """The viewport fill: frequent rows, then one separator, then groups."""

    def test_copy_insert_then_modify_view(self, qapp, isolated_settings):
        window = KenformaMainWindow()
        try:
            entries = entries_for(
                Target(FACE_IN_PART, None, 'Plate.top'),
                MenuState(has_part=True))
            menu = QMenu(window)
            window._fill_context_menu(menu, entries, {}, [])
            assert _menu_snapshot(menu) == [
                'Sketch on this face',
                'separator',
                'Features',
                'View',
                'Appearance',
                'Notes',
                'separator',
                'Properties…',
            ]
            assert len([
                row for row in _menu_snapshot(menu) if row != 'separator'
            ]) == 6
        finally:
            closing(window, destroy=True)


class TestATreeFeatureRightClickIsGrouped:
    """Edit / Suppress first, moves next, rebuild last, behind separators."""

    def test_an_extrude_has_common_then_order_then_rebuild(
            self, qapp, isolated_settings):
        panel = FeatureTreePanel()
        try:
            panel.load_part(_part())
            _, feature = _row_for(panel, 'Boss1')
            menu = QMenu(panel)
            panel._fill_tree_menu(
                menu, panel._context_menu_sections(feature), feature)
            assert _menu_snapshot(menu) == [
                'Edit extrude "Boss1"…',
                'Suppress "Boss1"',
                'Rename "Boss1"…',
                'separator',
                'Move "Boss1" up',
                'Move "Boss1" down',
                'separator',
                '⏸ Rebuild from "Boss1"',
            ]
        finally:
            panel.deleteLater()

    def test_a_sketch_offers_hide_with_edit(self, qapp, isolated_settings):
        panel = FeatureTreePanel()
        try:
            panel.load_part(_part())
            _, feature = _row_for(panel, 'profile')
            menu = QMenu(panel)
            panel._fill_tree_menu(
                menu, panel._context_menu_sections(feature), feature)
            assert _menu_snapshot(menu) == [
                'Edit Sketch "profile"',
                'Hide',
                'Suppress "profile"',
                'Rename "profile"…',
                'Import DXF…',
                'separator',
                'Move "profile" up',
                'Move "profile" down',
                'separator',
                '⏸ Rebuild from "profile"',
            ]
        finally:
            panel.deleteLater()

    def test_hide_is_a_single_checkable_toggle(self, qapp, isolated_settings):
        panel = FeatureTreePanel()
        try:
            panel.load_part(_part())
            _, feature = _row_for(panel, 'profile')

            def hide_action():
                menu = QMenu(panel)
                actions = panel._fill_tree_menu(
                    menu, panel._context_menu_sections(feature), feature)
                return _action_for(actions, 'hide')

            feature.visible = True
            shown = hide_action()
            assert shown.text() == 'Hide'
            assert shown.isCheckable() is True
            assert shown.isChecked() is False
            btn = panel._eye_button_for(feature)
            panel._toggle_visibility(feature, btn)
            hidden = hide_action()
            assert hidden.text() == 'Hide'
            assert hidden.isCheckable() is True
            assert hidden.isChecked() is True
            panel._toggle_visibility(feature, btn)
            again = hide_action()
            assert again.text() == 'Hide'
            assert again.isChecked() is False
        finally:
            panel.deleteLater()

    def test_move_up_disabled_on_first_and_move_down_on_last(
            self, qapp, isolated_settings):
        panel = FeatureTreePanel()
        try:
            panel.load_part(_part())
            _, first = _row_for(panel, 'profile')
            first_menu = QMenu(panel)
            first_actions = panel._fill_tree_menu(
                first_menu, panel._context_menu_sections(first), first)
            assert first_menu.toolTipsVisible() is True
            assert _action_for(first_actions, 'move_up').isEnabled() is False
            assert _action_for(first_actions, 'move_down').isEnabled() is True
            assert _action_for(first_actions, 'move_up').toolTip() == (
                'Already the first feature')

            _, last = _row_for(panel, 'Boss1')
            last_menu = QMenu(panel)
            last_actions = panel._fill_tree_menu(
                last_menu, panel._context_menu_sections(last), last)
            assert last_menu.toolTipsVisible() is True
            assert _action_for(last_actions, 'move_up').isEnabled() is True
            assert _action_for(last_actions, 'move_down').isEnabled() is False
            assert _action_for(last_actions, 'move_down').toolTip() == (
                'Already the last feature')
        finally:
            panel.deleteLater()


SKETCH_SOURCE = '''\
from kenforma.units import inch
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree

part = Part(units=UnitSystem(length=inch, angle=degree), name='bracket',
            material=Material.aluminum())

@part.sketch(part.XY_plane, name='profile')
def profile(sk):
    sk.polyline([
        (0 * inch, 0 * inch), (2 * inch, 0 * inch),
        (2 * inch, 1 * inch), (0 * inch, 1 * inch),
    ])
    return sk
part.extrude(profile, depth=0.5 * inch, name='Boss1')
'''


def _tree_item_center(panel, name):
    item, _feature = _row_for(panel, name)
    panel.resize(280, 360)
    panel.show()
    panel._tree.show()
    QApplication.processEvents()
    rect = panel._tree.visualItemRect(item)
    x = (panel._tree.columnViewportPosition(1)
         + panel._tree.columnWidth(1) // 2)
    return item, QPoint(x, rect.center().y())


def _double_click(widget, at):
    """A real left double-click at ``at`` on ``widget``."""
    pos = QPointF(at)
    global_pos = QPointF(widget.mapToGlobal(at))
    for kind in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
            QEvent.Type.MouseButtonRelease):
        QApplication.sendEvent(widget, QMouseEvent(
            kind, pos, global_pos,
            Qt.MouseButton.LeftButton,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


def _wire_tree_edit(window, panel, part):
    window._last_part = part
    window._viewport._part = part
    window._editor.setText(SKETCH_SOURCE)
    panel.feature_edit_requested.connect(window._on_feature_edit_requested)
    return window._editor.text()


class TestEditSketchFromTheHistoryList:
    """QA2 A4 / A5: a real context-menu event and a real double-click."""

    def test_context_menu_edit_sketch_sits_and_writes_no_sketch(
            self, qapp, isolated_settings, monkeypatch):
        window = KenformaMainWindow()
        panel = FeatureTreePanel()
        try:
            part = _part()
            panel.load_part(part)
            before = _wire_tree_edit(window, panel, part)
            captured = []

            def fake_exec(self, *args, **kwargs):
                captured.append(self)
                for action in self.actions():
                    if action.text().startswith('Edit Sketch'):
                        return action
                return None

            monkeypatch.setattr(QMenu, 'exec', fake_exec)
            _item, at = _tree_item_center(panel, 'profile')
            QApplication.sendEvent(
                panel._tree.viewport(),
                QContextMenuEvent(
                    QContextMenuEvent.Reason.Mouse, at,
                    panel._tree.viewport().mapToGlobal(at)))
            if not captured:
                panel._tree.customContextMenuRequested.emit(at)
            assert captured
            assert any(
                action.text().startswith('Edit Sketch')
                for action in captured[0].actions())
            placed = window._viewport.sketch_plane
            assert placed is not None
            assert placed.identifier == 'XY'
            assert window._editor.text() == before
            assert window._editor.text().count('@part.sketch') == 1
        finally:
            panel.deleteLater()
            closing(window, destroy=True)

    def test_double_click_on_a_sketch_row_sits(
            self, qapp, isolated_settings):
        window = KenformaMainWindow()
        panel = FeatureTreePanel()
        try:
            part = _part()
            panel.load_part(part)
            before = _wire_tree_edit(window, panel, part)
            item, at = _tree_item_center(panel, 'profile')
            panel._tree.setCurrentItem(item)
            QApplication.processEvents()
            _double_click(panel._tree.viewport(), at)
            placed = window._viewport.sketch_plane
            assert placed is not None
            assert placed.identifier == 'XY'
            assert window._editor.text() == before
            assert window._editor.text().count('@part.sketch') == 1
        finally:
            panel.deleteLater()
            closing(window, destroy=True)
