"""
Grouped right-click menus — cloud tier, no Qt.

``kenforma.ui.grouped_menu`` partitions existing actions into
SolidWorks-style groups and omits empty groups. The window and the
feature tree share this helper; they do not invent commands.
"""

from __future__ import annotations

import logging

from kenforma.ui.grouped_menu import (
    GROUP_COMMON,
    GROUP_DESTRUCTIVE,
    GROUP_OTHER,
    GROUP_SELECTION,
    GROUP_VIEW,
    TREE_GROUPS,
    flatten_sections,
    group_menu_items,
    group_of_tree_action,
    item_key,
    sections_from_entries,
)
from kenforma.ui.context_menu import (
    FACE_IN_PART,
    KEY_COLOR,
    KEY_COPY_ID,
    KEY_FIT,
    KEY_HOME,
    KEY_INSERT_ID,
    KEY_MOVE_TRIAD,
    KEY_PROPERTIES,
    KEY_SKETCH_ON_FACE,
    MenuGroup,
    MenuState,
    Target,
    entries_for,
)
from kenforma.ui.radial_menu_model import RadialItem


def _keys(sections):
    return [item_key(item) for section in sections for item in section.items]


class TestGroupBuilder:
    """Order, separators, and empty-group omission."""

    def test_common_then_selection_then_view_then_destructive(self):
        rows = [
            ('delete', 'Delete'),
            ('edit', 'Edit Feature'),
            ('fit', 'Fit to view'),
            ('copy_id', 'Copy id'),
            ('suppress', 'Suppress'),
        ]
        groups = {
            'edit': GROUP_COMMON,
            'suppress': GROUP_COMMON,
            'copy_id': GROUP_SELECTION,
            'fit': GROUP_VIEW,
            'delete': GROUP_DESTRUCTIVE,
        }
        sections = group_menu_items(rows, lambda row: groups[row[0]])
        assert [section.group for section in sections] == [
            GROUP_COMMON, GROUP_SELECTION, GROUP_VIEW, GROUP_DESTRUCTIVE,
        ]
        assert _keys(sections) == [
            'edit', 'suppress', 'copy_id', 'fit', 'delete',
        ]
        assert flatten_sections(sections) == [
            'edit', 'suppress',
            'separator', 'Selection', 'copy_id',
            'separator', 'View', 'fit',
            'separator', 'delete',
        ]
        assert sections[0].separator_before is False
        assert all(section.separator_before for section in sections[1:])
        assert sections[-1].group == GROUP_DESTRUCTIVE

    def test_empty_groups_are_omitted(self):
        rows = [('edit', 'Edit'), ('delete', 'Delete')]
        groups = {'edit': GROUP_COMMON, 'delete': GROUP_DESTRUCTIVE}
        sections = group_menu_items(rows, lambda row: groups[row[0]])
        assert [section.group for section in sections] == [
            GROUP_COMMON, GROUP_DESTRUCTIVE,
        ]
        assert GROUP_SELECTION not in [section.group for section in sections]
        assert GROUP_VIEW not in [section.group for section in sections]

    def test_unknown_keys_go_to_other(self, caplog):
        rows = [('edit', 'Edit'), ('invented', 'Nope')]
        with caplog.at_level(
                logging.WARNING, logger='kenforma.ui.grouped_menu'):
            sections = group_menu_items(rows, group_of_tree_action)
        assert _keys(sections) == ['edit', 'invented']
        assert sections[-1].group == GROUP_OTHER
        assert sections[-1].separator_before is True
        assert "unknown feature-tree menu key 'invented'" in caplog.text

    def test_a_none_group_drops_the_row(self):
        rows = [('edit', 'Edit'), ('skip', 'Skip')]
        sections = group_menu_items(
            rows, lambda row: GROUP_COMMON if row[0] == 'edit' else None)
        assert _keys(sections) == ['edit']


class TestTreeGrouping:
    """Feature-tree keys: common, then order, then rebuild."""

    def test_edit_suppress_then_move_then_rollback(self):
        rows = [
            ('edit', 'Edit extrude "Boss1"…'),
            ('hide', 'Hide'),
            ('suppress', 'Suppress "Boss1"'),
            ('rename', 'Rename "Boss1"…'),
            ('move_up', 'Move "Boss1" up'),
            ('move_down', 'Move "Boss1" down'),
            ('rollback', 'Rebuild from "Boss1"'),
            ('clear', 'Rebuild all'),
        ]
        sections = group_menu_items(rows, group_of_tree_action)
        assert [section.group for section in sections] == [
            GROUP_COMMON, GROUP_OTHER, GROUP_VIEW,
        ]
        assert _keys(sections) == [
            'edit', 'hide', 'suppress', 'rename',
            'move_up', 'move_down',
            'rollback', 'clear',
        ]

    def test_hide_sits_with_edit_on_a_sketch(self):
        from kenforma.ui.feature_tree_menu import order_tree_actions
        rows = order_tree_actions([
            ('rename', 'Rename "profile"…'),
            ('hide', 'Hide'),
            ('suppress', 'Suppress "profile"'),
            ('edit', 'Edit Sketch "profile"'),
            ('rollback', 'Rebuild from "profile"'),
        ])
        sections = group_menu_items(rows, group_of_tree_action)
        assert _keys(sections)[:4] == ['edit', 'hide', 'suppress', 'rename']
        assert sections[0].group == GROUP_COMMON

    def test_every_tree_group_key_is_known(self):
        assert set(TREE_GROUPS) == {
            'edit', 'rename', 'hide', 'suppress', 'import_dxf', 'move_triad',
            'flexible', 'move_up', 'move_down', 'rollback', 'clear',
        }


class TestSectionsFromEntries:
    """The viewport fill path: existing nest and sketch separators."""

    def test_a_part_face_keeps_one_separator_above_the_submenus(self):
        entries = entries_for(
            Target(FACE_IN_PART, None, 'Plate.top'),
            MenuState(has_part=True))
        sections = sections_from_entries(entries)
        assert [item_key(item) for item in sections[0].items] == [
            KEY_SKETCH_ON_FACE,
        ]
        titles = [item.title for item in sections[1].items]
        assert titles == ['Features', 'View', 'Appearance', 'Notes']
        assert flatten_sections(sections) == [
            KEY_SKETCH_ON_FACE, 'separator',
            'Features', 'View', 'Appearance', 'Notes',
            'separator', KEY_PROPERTIES,
        ]

    def test_sketch_canvas_separators_become_sections(self):
        line = RadialItem(key='sketch_line', label='Line')
        dim = RadialItem(
            key='sketch_smart_dimension', label='Smart Dimension',
            separator_before=True)
        exit_row = RadialItem(
            key='sketch_exit', label='Exit Sketch', separator_before=True)
        sections = sections_from_entries([line, dim, exit_row])
        assert flatten_sections(sections) == [
            'sketch_line',
            'separator', 'sketch_smart_dimension',
            'separator', 'sketch_exit',
        ]

    def test_a_submenu_cluster_does_not_split(self):
        rows = [
            RadialItem(key='a', label='A'),
            MenuGroup(title='Modify', entries=(
                RadialItem(key=KEY_COLOR, label='Paint'),
            )),
            MenuGroup(title='View', entries=(
                RadialItem(key=KEY_FIT, label='Fit'),
                RadialItem(key=KEY_HOME, label='Home'),
            )),
        ]
        sections = sections_from_entries(rows)
        assert len(sections) == 2
        assert [item.title for item in sections[1].items] == ['Modify', 'View']
