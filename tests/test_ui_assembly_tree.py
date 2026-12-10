"""
tests/test_ui_assembly_tree.py
==============================
Assembly-tree expand / select — the feature-tree's ``select_feature``
for instances.

Wave 116 chrome. Not a redo of #737 history-player scrub, #733 feature
reorder, #726 timeline strip, or #719 rollback bar.

Offscreen Qt. The 3D pick and F5 restore wiring lives in
``test_ui_mainwindow.TestPartSelection``; this file is the widget:
select expands and scrolls, unknown names are False, a second select
is quiet, ``*`` / ``-`` expand and collapse every instance, and a
child-row current item still names its parent.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_qt

require_qt()

from PyQt6.QtCore import QEvent, Qt                          # noqa: E402
from PyQt6.QtGui import QKeyEvent                            # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly import Assembly                       # noqa: E402
from kenforma.ui.assembly_view import AssemblyView           # noqa: E402

pytestmark = pytest.mark.display

REPO_ROOT = Path(__file__).parent.parent


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def assembly():
    """Two instances of the repo's own bracket part."""
    asm = Assembly(name='test_asm', base_path=REPO_ROOT / 'examples')
    asm.insert('bracket.kenforma')
    asm.insert('bracket.kenforma')
    return asm


@pytest.fixture
def view(qapp, assembly):
    v = AssemblyView()
    v.load_assembly(assembly)
    yield v
    v.deleteLater()


def _names(assembly):
    return [inst.name for inst in assembly.instances]


# ── select_instance ───────────────────────────────────────────────────────────

class TestSelectInstance:

    def test_it_selects_the_named_row(self, view, assembly):
        first, second = _names(assembly)
        assert view.select_instance(second) is True
        assert view.selected_instance_name() == second
        assert view.selected_instance() is assembly.instances[1]

    def test_it_expands_the_row(self, view, assembly):
        first, second = _names(assembly)
        item = view._item_for_instance(second)
        item.setExpanded(False)
        assert view.select_instance(second) is True
        assert item.isExpanded()

    def test_unknown_is_false(self, view):
        before = view.selected_instance_name()
        assert view.select_instance('no-such-instance') is False
        assert view.select_instance('') is False
        assert view.selected_instance_name() == before

    def test_a_second_select_is_quiet(self, view, assembly):
        first, second = _names(assembly)
        seen = []
        view.instance_selected.connect(seen.append)
        view.select_instance(second, announce=True)
        view.select_instance(second, announce=True)
        assert [inst.name for inst in seen] == [second]

    def test_default_select_does_not_announce(self, view, assembly):
        """A 3D pick and an F5 restore must not loop through the window."""
        first, second = _names(assembly)
        seen = []
        view.instance_selected.connect(seen.append)
        view.select_instance(second)
        assert seen == []
        assert view.selected_instance_name() == second

    def test_a_child_row_still_names_the_instance(self, view, assembly):
        first, _second = _names(assembly)
        parent = view._item_for_instance(first)
        child = parent.child(0)
        assert child is not None
        view._tree.setCurrentItem(child)
        assert view.selected_instance_name() == first
        assert view.selected_instance() is assembly.instances[0]

    def test_select_promotes_a_child_to_the_instance_row(self, view, assembly):
        first, _second = _names(assembly)
        parent = view._item_for_instance(first)
        view._tree.setCurrentItem(parent.child(0))
        view.select_instance(first)
        assert view._tree.currentItem() is parent


class TestClearInstanceSelection:

    def test_it_drops_the_current_row(self, view):
        view.clear_instance_selection()
        assert view.selected_instance_name() is None
        assert view._tree.currentItem() is None


class TestLoadDoesNotAnnounce:

    def test_load_does_not_emit_the_first_instance(self, qapp, assembly):
        """A load is not a user click. Emitting here would overwrite
        the run's solve line on the status bar every F5."""
        v = AssemblyView()
        seen = []
        v.instance_selected.connect(seen.append)
        try:
            v.load_assembly(assembly)
            assert seen == []
            assert v.selected_instance_name() == _names(assembly)[0]
        finally:
            v.deleteLater()


# ── expand / collapse ─────────────────────────────────────────────────────────

class TestExpandCollapse:

    def test_collapse_then_expand_one(self, view, assembly):
        first, _second = _names(assembly)
        assert view.collapse_instance(first) is True
        assert not view._item_for_instance(first).isExpanded()
        assert view.expand_instance(first) is True
        assert view._item_for_instance(first).isExpanded()

    def test_unknown_expand_is_false(self, view):
        assert view.expand_instance('no-such') is False
        assert view.collapse_instance('no-such') is False

    def test_collapse_all_returns_how_many_were_open(self, view, assembly):
        n = view.collapse_all_instances()
        assert n == len(assembly.instances)
        assert all(not item.isExpanded() for item, _ in view._instance_items())
        assert view.collapse_all_instances() == 0

    def test_expand_all_returns_how_many_were_closed(self, view, assembly):
        view.collapse_all_instances()
        n = view.expand_all_instances()
        assert n == len(assembly.instances)
        assert all(item.isExpanded() for item, _ in view._instance_items())
        assert view.expand_all_instances() == 0

    def test_collapse_all_promotes_a_child_selection(self, view, assembly):
        first, _second = _names(assembly)
        parent = view._item_for_instance(first)
        view._tree.setCurrentItem(parent.child(0))
        view.collapse_all_instances()
        assert view._tree.currentItem() is parent
        assert view.selected_instance_name() == first

    def test_collapse_one_promotes_its_child(self, view, assembly):
        first, _second = _names(assembly)
        parent = view._item_for_instance(first)
        view._tree.setCurrentItem(parent.child(0))
        view.collapse_instance(first)
        assert view._tree.currentItem() is parent
        assert not parent.isExpanded()


# ── keyboard ──────────────────────────────────────────────────────────────────

class TestTreeKeys:

    def test_asterisk_expands_every_instance(self, view, assembly):
        view.collapse_all_instances()
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Asterisk,
                          Qt.KeyboardModifier.NoModifier)
        assert view._on_tree_key(event) is True
        assert all(item.isExpanded() for item, _ in view._instance_items())

    def test_minus_collapses_every_instance(self, view, assembly):
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Minus,
                          Qt.KeyboardModifier.NoModifier)
        assert view._on_tree_key(event) is True
        assert all(not item.isExpanded() for item, _ in view._instance_items())

    def test_other_keys_are_left_to_the_tree(self, view):
        event = QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Left,
                          Qt.KeyboardModifier.NoModifier)
        assert view._on_tree_key(event) is False
