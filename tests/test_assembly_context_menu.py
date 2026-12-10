"""
tests/test_assembly_context_menu.py
===================================
Widget-tier tests for the assembly view's right-click menu.

Qt6 required, so the file carries the ``display`` marker and the
``require_qt()`` guard; the cloud python jobs deselect it and the
hardware runner runs it. Which entries appear and what choosing one
does to a ``PartInstance`` is tested without Qt in
``tests/test_assembly_actions.py``; this file covers the widget: that
a right click finds the right instance, that dispatching an action
emits the right signals, and that the tree shows the result.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ._qt import require_editor_qt, require_qt
from ._ui_window import closing

# Guards the submodules, not just the PyQt6 package: the C extensions are
# what dlopen the system Qt libraries, and a pip PyQt6 without libEGL
# imports at the top level and then fails right here. See tests/_qt.py.
require_qt()

from PyQt6.QtCore import QPoint, Qt                          # noqa: E402
from PyQt6.QtWidgets import QApplication                     # noqa: E402

from kenforma.assembly import Assembly, PartInstance         # noqa: E402
from kenforma.ui.assembly_actions import (                   # noqa: E402
    ACTION_EXIT_ISOLATE, ACTION_HIDE, ACTION_ISOLATE, ACTION_OPEN,
    ACTION_TOGGLE_TRANSPARENCY, DEFAULT_TRANSPARENT_ALPHA,
    is_hidden, is_transparent,
)
from kenforma.ui.assembly_view import AssemblyView           # noqa: E402

pytestmark = pytest.mark.display

REPO_ROOT = Path(__file__).parent.parent


# ── Fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def assembly():
    """A real two-instance assembly over the repo's own bracket part."""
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


def _first_instance(view):
    item = view._tree.topLevelItem(0)
    return item.data(0, Qt.ItemDataRole.UserRole)


def _pos_of(view, item) -> QPoint:
    """A viewport position inside ``item``'s row."""
    rect = view._tree.visualItemRect(item)
    return rect.center()


# ── Finding the instance under the cursor ─────────────────────────────────────

class TestInstanceAt:

    def test_the_instance_row_resolves_to_its_instance(self, view):
        item = view._tree.topLevelItem(0)
        assert view.instance_at(_pos_of(view, item)) is _first_instance(view)

    def test_a_child_row_resolves_to_its_parent_instance(self, view):
        """Right-clicking the source-file or transform line should target
        the same instance as clicking the name."""
        parent = view._tree.topLevelItem(0)
        child = parent.child(0)
        assert child is not None
        assert view.instance_at(_pos_of(view, child)) is _first_instance(view)

    def test_empty_space_resolves_to_nothing(self, view):
        # Far below the last row.
        assert view.instance_at(QPoint(5, 100_000)) is None

    def test_the_second_instance_is_distinct(self, view, assembly):
        item = view._tree.topLevelItem(1)
        found = view.instance_at(_pos_of(view, item))
        assert found is assembly.instances[1]
        assert found is not assembly.instances[0]


# ── Transparency toggle ───────────────────────────────────────────────────────

class TestTransparencyToggle:

    def test_toggling_makes_the_instance_transparent(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        assert is_transparent(inst)
        assert inst.transparency == pytest.approx(DEFAULT_TRANSPARENT_ALPHA)

    def test_toggling_twice_restores_opacity(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        assert not is_transparent(inst)

    def test_it_emits_transparency_changed_with_the_new_alpha(self, view):
        seen = []
        view.transparency_changed.connect(lambda i, a: seen.append((i, a)))
        inst = _first_instance(view)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        assert seen == [(inst, pytest.approx(DEFAULT_TRANSPARENT_ALPHA))]

    def test_it_announces_the_change_on_the_status_channel(self, view):
        messages = []
        view.status_message.connect(messages.append)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, _first_instance(view))
        assert messages and 'transparent' in messages[0]

    def test_only_the_clicked_instance_changes(self, view, assembly):
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, assembly.instances[0])
        assert is_transparent(assembly.instances[0])
        assert not is_transparent(assembly.instances[1])

    def test_the_tree_row_shows_the_transparency(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        text = view._tree.topLevelItem(0).text(0)
        assert text.startswith(inst.name)
        assert '◍' in text

    def test_the_row_returns_to_a_plain_name_when_made_opaque(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, inst)
        assert view._tree.topLevelItem(0).text(0) == inst.name

    def test_toggling_keeps_the_selection(self, view):
        """Rebuilding the whole tree would lose it, which is why only the
        one row is redecorated."""
        view._tree.setCurrentItem(view._tree.topLevelItem(1))
        before = view._tree.currentItem()
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, _first_instance(view))
        assert view._tree.currentItem() is before

    def test_an_assembly_transparent_from_source_shows_it_on_load(
            self, qapp, assembly):
        """A .kenforma can call set_transparency itself; the tree should
        say so without anyone right-clicking."""
        assembly.instances[0].set_transparency(0.25)
        v = AssemblyView()
        v.load_assembly(assembly)
        try:
            assert '◍' in v._tree.topLevelItem(0).text(0)
            assert '◍' not in v._tree.topLevelItem(1).text(0)
        finally:
            v.deleteLater()


# ── Hide / Isolate ────────────────────────────────────────────────────────────

class TestHideIsolate:

    def test_hiding_sets_the_kernel_flag(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_HIDE, inst)
        assert is_hidden(inst)
        assert '◌' in view._tree.topLevelItem(0).text(0)

    def test_hiding_drops_the_instance_from_the_viewport(self, view):
        from kenforma.ui.box_select import instance_is_drawn
        inst = _first_instance(view)
        assert instance_is_drawn(inst)
        view.trigger_action(ACTION_HIDE, inst)
        assert instance_is_drawn(inst) is False

    def test_showing_clears_the_flag(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_HIDE, inst)
        view.trigger_action(ACTION_HIDE, inst)
        assert not is_hidden(inst)
        assert '◌' not in view._tree.topLevelItem(0).text(0)

    def test_isolate_hides_the_other_instance(self, view, assembly):
        keep = assembly.instances[0]
        other = assembly.instances[1]
        view.trigger_action(ACTION_ISOLATE, keep)
        assert not is_hidden(keep)
        assert is_hidden(other)
        assert view.visibility_session.isolating
        assert '◆' in view._tree.topLevelItem(0).text(0)
        assert '◌' in view._tree.topLevelItem(1).text(0)

    def test_exit_isolate_restores_visibility(self, view, assembly):
        keep = assembly.instances[0]
        other = assembly.instances[1]
        view.trigger_action(ACTION_HIDE, other)
        view.trigger_action(ACTION_ISOLATE, keep)
        view.trigger_action(ACTION_EXIT_ISOLATE, None)
        assert not view.visibility_session.isolating
        assert not is_hidden(keep)
        assert is_hidden(other)

    def test_it_emits_visibility_changed(self, view):
        seen = []
        view.visibility_changed.connect(lambda: seen.append(True))
        view.trigger_action(ACTION_HIDE, _first_instance(view))
        assert seen == [True]

    def test_it_announces_hide_on_the_status_channel(self, view):
        messages = []
        view.status_message.connect(messages.append)
        view.trigger_action(ACTION_HIDE, _first_instance(view))
        assert messages and 'hidden' in messages[0]

    def test_the_tree_offers_show_after_hide(self, view):
        inst = _first_instance(view)
        view.trigger_action(ACTION_HIDE, inst)
        entry = next(
            e for e in view.menu_entries_at(_pos_of(view, view._tree.topLevelItem(0)))
            if e.key == ACTION_HIDE)
        assert entry.label == 'Show'

    def test_empty_space_offers_exit_isolate_while_isolating(self, view):
        view.trigger_action(ACTION_ISOLATE, _first_instance(view))
        keys = [e.key for e in view.menu_entries_at(QPoint(5, 100_000))]
        assert keys[0] == ACTION_EXIT_ISOLATE

    def test_a_reload_drops_the_isolate_session(self, view, assembly):
        view.trigger_action(ACTION_ISOLATE, assembly.instances[0])
        assert view.visibility_session.isolating
        view.load_assembly(assembly)
        assert not view.visibility_session.isolating


# ── Open ──────────────────────────────────────────────────────────────────────

class TestOpen:

    def test_it_emits_the_source_path(self, view):
        seen = []
        view.open_instance_requested.connect(seen.append)
        inst = _first_instance(view)
        view.trigger_action(ACTION_OPEN, inst)
        assert seen == [Path(inst.source_path)]

    def test_the_emitted_path_is_the_bracket_part(self, view):
        seen = []
        view.open_instance_requested.connect(seen.append)
        view.trigger_action(ACTION_OPEN, _first_instance(view))
        assert seen[0].name == 'bracket.kenforma'
        assert seen[0].is_file()

    def test_it_announces_the_open_on_the_status_channel(self, view):
        messages = []
        view.status_message.connect(messages.append)
        view.trigger_action(ACTION_OPEN, _first_instance(view))
        assert messages and 'bracket.kenforma' in messages[0]

    def test_an_instance_with_no_source_emits_no_open(self, view):
        class Bare:
            name = 'ghost'
        seen = []
        messages = []
        view.open_instance_requested.connect(seen.append)
        view.status_message.connect(messages.append)
        view.trigger_action(ACTION_OPEN, Bare())
        assert seen == []
        assert messages and 'no source file' in messages[0]


# ── Dispatch guards ───────────────────────────────────────────────────────────

class TestDispatch:

    def test_a_none_key_does_nothing(self, view):
        seen = []
        view.transparency_changed.connect(lambda i, a: seen.append(a))
        view.open_instance_requested.connect(seen.append)
        view.trigger_action(None, _first_instance(view))
        assert seen == []

    def test_a_none_instance_does_nothing(self, view):
        seen = []
        view.transparency_changed.connect(lambda i, a: seen.append(a))
        view.trigger_action(ACTION_TOGGLE_TRANSPARENCY, None)
        assert seen == []

    def test_an_unknown_key_does_nothing(self, view):
        inst = _first_instance(view)
        view.trigger_action('no_such_action', inst)
        assert not is_transparent(inst)

    def test_insert_part_on_empty_space_emits(self, view):
        from kenforma.ui.assembly_actions import ACTION_INSERT_PART
        seen = []
        view.insert_part_requested.connect(lambda: seen.append(True))
        view.trigger_action(ACTION_INSERT_PART, None)
        assert seen == [True]

    def test_the_tree_offers_a_custom_context_menu(self, view):
        assert view._tree.contextMenuPolicy() == \
            Qt.ContextMenuPolicy.CustomContextMenu

    def test_right_clicking_empty_space_offers_insert(self, view):
        """Empty space is the Insert part… / Insert new part… menu.

        Do not call ``_on_context_menu`` here: ``QMenu.exec`` would
        block the test. ``menu_entries_at`` is the same decision.
        """
        from kenforma.ui.assembly_actions import (
            ACTION_INSERT_PART, ACTION_NEW_PART,
        )
        from kenforma.ui.insert_part import INSERT_TITLE, NEW_PART_TITLE

        entries = view.menu_entries_at(QPoint(5, 100_000))
        assert [e.key for e in entries] == [
            ACTION_INSERT_PART, ACTION_NEW_PART]
        assert [e.label for e in entries] == [INSERT_TITLE, NEW_PART_TITLE]
        assert entries[0].enabled is False

    def test_empty_space_insert_disabled_when_unsaved(self, view):
        from kenforma.ui.assembly_actions import ACTION_INSERT_PART
        from kenforma.ui.insert_part import UNSAVED_ASSEMBLY

        view.set_insert_gate(False, UNSAVED_ASSEMBLY)
        entries = view.menu_entries_at(QPoint(5, 100_000))
        insert = entries[0]
        assert insert.key == ACTION_INSERT_PART
        assert insert.enabled is False
        assert insert.tooltip == UNSAVED_ASSEMBLY


# ── Wiring above the view ─────────────────────────────────────────────────────

class TestExportStepSlot:
    """Executes the Export → STEP slot, which no test did before.

    The import at the top of ``_export_step`` used to raise before the
    method reached its own guard, so the whole feature was dead. Driving
    the slot with no part loaded reaches the guard and proves the
    imports resolve — the cheapest test that would have caught it.
    """

    def test_the_slot_reaches_its_guard_without_raising(self, qapp, monkeypatch):
        # KenformaMainWindow lazily imports kenforma.ui.editor, which
        # needs PyQt6-QScintilla — a *separate* distribution from PyQt6.
        # So the guard is here, not at module level: `pip install PyQt6`
        # alone satisfies the module guard above and then dies on this
        # one line. Round nine moved the module list into tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        import kenforma.ui.mainwindow as mainwindow

        shown: list = []
        monkeypatch.setattr(mainwindow.QMessageBox, 'warning',
                            staticmethod(lambda *a, **k: shown.append(a[1:3])))
        w = mainwindow.KenformaMainWindow()
        try:
            # File → New and startup land a blank Part, so a fresh
            # window is no longer "nothing loaded". The guard is the
            # state after Close (or before a run that never produced a
            # part): _last_part is None, and the slot must warn instead
            # of opening the save dialog.
            w._last_part = None
            w._export_step()
        finally:
            # close() as well as deleteLater(), which this file could not
            # do until 2026-09-08: closeEvent shelled out to git and
            # aborted the interpreter. Andrew's decision took the commit
            # out, so a window built here is now torn down the way the
            # application tears one down.
            closing(w, destroy=True)
        assert shown == [('Export', 'No part loaded. Run first.')]


class TestViewportForwarding:

    def test_the_viewport_declares_the_forwarding_signals(self):
        from kenforma.ui.viewport import KenformaViewport
        assert hasattr(KenformaViewport, 'open_instance_requested')
        assert hasattr(KenformaViewport, 'insert_part_requested')
        assert hasattr(KenformaViewport, 'insert_new_part_requested')
        assert hasattr(KenformaViewport, 'status_message')
        assert hasattr(KenformaViewport, 'instance_selected')

    def test_the_viewport_refreshes_the_gl_view_on_a_transparency_change(self):
        from kenforma.ui.viewport import KenformaViewport
        assert callable(
            getattr(KenformaViewport, '_on_instance_transparency', None))

    def test_the_viewport_refreshes_the_gl_view_on_a_visibility_change(self):
        from kenforma.ui.viewport import KenformaViewport
        assert callable(
            getattr(KenformaViewport, '_on_instance_visibility', None))

    def test_a_transparency_refresh_without_a_gl_widget_is_harmless(self, qapp):
        """The sandbox and any machine without PyOpenGL has no GL widget;
        the tree-side toggle has already taken effect and must not be
        undone by a failed render refresh."""
        from kenforma.ui.viewport import KenformaViewport
        vp = KenformaViewport()
        try:
            vp._on_instance_transparency(object(), 0.3)   # no raise
            vp._on_instance_visibility()                  # no raise
        finally:
            vp.deleteLater()

    def test_mainwindow_opens_an_instance_through_the_editor(self):
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        assert callable(getattr(KenformaMainWindow, '_open_instance', None))

    def test_mainwindow_confirms_before_discarding_an_unsaved_document(self):
        """Right-click → Open must not quietly throw away unsaved work,
        the way File → Open does not."""
        import inspect
        # KenformaMainWindow builds the editor, which needs
        # PyQt6-QScintilla -- a separate distribution. See tests/_qt.py.
        require_editor_qt(allow_module_level=False)
        from kenforma.ui.mainwindow import KenformaMainWindow
        source = inspect.getsource(KenformaMainWindow._open_instance)
        assert '_confirm_discard' in source
