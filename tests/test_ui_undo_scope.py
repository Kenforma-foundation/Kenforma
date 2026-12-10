"""
Program undo is not chrome undo — cloud tier, no Qt.

DeCAD's finding: a linear stack that mixes hide/camera with edits
makes “undo the edit” rewind the view. ``kenforma.ui.undo_scope`` is
the contract that keeps Kenforma from collapsing three histories.
Chrome (visibility / tree_toggle / tree_suppress / tree_rollback /
selection) has its own stack; viewport Ctrl+Z stays on the Part.
"""

from __future__ import annotations

from types import SimpleNamespace

from kenforma.ui.undo_scope import (
    CHROME_KINDS,
    CHROME_STACK_KINDS,
    EDITOR_KINDS,
    PROGRAM_KINDS,
    SKETCH_UNDO_FLOOR,
    ChromeUndoStack,
    UndoScope,
    apply_chrome_redo,
    apply_chrome_undo,
    apply_editor_redo,
    apply_editor_undo,
    apply_program_redo,
    apply_program_undo,
    dispatch_keyboard_redo,
    dispatch_keyboard_undo,
    scope_for,
    shares_program_stack,
    undo_target,
)


class TestSketchUndoFloorString:
    """Decision 5. Sketch-mode Undo at the entry buffer, not QScintilla."""

    def test_the_floor_string_is_stable(self):
        assert SKETCH_UNDO_FLOOR == 'Nothing more to undo in this sketch.'


class TestScopesDoNotOverlap:

    def test_the_three_sets_are_disjoint(self):
        assert not (CHROME_KINDS & PROGRAM_KINDS)
        assert not (CHROME_KINDS & EDITOR_KINDS)
        assert not (PROGRAM_KINDS & EDITOR_KINDS)

    def test_every_chrome_kind_is_chrome(self):
        for kind in CHROME_KINDS:
            assert scope_for(kind) is UndoScope.CHROME
            assert shares_program_stack(kind) is False

    def test_every_program_kind_shares_the_part_stack(self):
        for kind in PROGRAM_KINDS:
            assert scope_for(kind) is UndoScope.PROGRAM
            assert shares_program_stack(kind) is True

    def test_editor_kinds_are_not_on_the_part_stack(self):
        for kind in EDITOR_KINDS:
            assert scope_for(kind) is UndoScope.EDITOR
            assert shares_program_stack(kind) is False

    def test_an_unknown_kind_is_chrome_not_program(self):
        """Refuse the stack rather than guess. A new gesture that was
        forgotten here must not start pushing Part snapshots."""
        assert scope_for('fit_scene') is UndoScope.CHROME
        assert shares_program_stack('fit_scene') is False
        assert scope_for('home_scene') is UndoScope.CHROME
        assert shares_program_stack('home_scene') is False

    def test_a_tree_toggle_is_chrome_not_program(self):
        """Scratchpad ✓/✗ and the eye. Part.suppress stays program;
        the tree click must not share that stack."""
        for kind in ('tree_toggle', 'tree_suppress', 'tree_rollback',
                     'visibility', 'selection'):
            assert kind in CHROME_KINDS
            assert kind in CHROME_STACK_KINDS
            assert scope_for(kind) is UndoScope.CHROME
            assert shares_program_stack(kind) is False
        assert shares_program_stack('suppress') is True
        assert shares_program_stack('unsuppress') is True

    def test_a_mate_drag_is_editor_not_program_or_chrome(self):
        """The triad writes the assembly buffer via setText. Part.undo
        and ChromeUndoStack must not see it — that is the existing
        write path, not a fourth stack."""
        assert 'mate_drag' in EDITOR_KINDS
        assert scope_for('mate_drag') is UndoScope.EDITOR
        assert shares_program_stack('mate_drag') is False
        assert 'mate_drag' not in CHROME_KINDS
        assert 'mate_drag' not in CHROME_STACK_KINDS


class TestKeyboardDispatchExcludesChrome:

    def test_editor_focus_is_the_buffer(self):
        assert undo_target(editor_focused=True) is UndoScope.EDITOR

    def test_viewport_focus_is_the_part(self):
        assert undo_target(editor_focused=False) is UndoScope.PROGRAM
        assert undo_target(
            editor_focused=False, chrome_focused=False) is UndoScope.PROGRAM

    def test_chrome_focus_is_chrome_not_the_part(self):
        assert undo_target(
            editor_focused=False, chrome_focused=True) is UndoScope.CHROME

    def test_editor_wins_over_chrome(self):
        assert undo_target(
            editor_focused=True, chrome_focused=True) is UndoScope.EDITOR


class TestApplyEditorUndo:

    def test_none_is_a_no_op(self):
        assert apply_editor_undo(None) is False
        assert apply_editor_redo(None) is False

    def test_empty_stack_does_not_call_undo(self):
        editor = SimpleNamespace(calls=[])
        editor.isUndoAvailable = lambda: False
        editor.isRedoAvailable = lambda: False
        editor.undo = lambda: editor.calls.append('undo') or True
        editor.redo = lambda: editor.calls.append('redo') or True
        assert apply_editor_undo(editor) is False
        assert apply_editor_redo(editor) is False
        assert editor.calls == []

    def test_a_buffer_with_history_is_undone(self):
        editor = SimpleNamespace(calls=[])
        editor.isUndoAvailable = lambda: True
        editor.undo = lambda: editor.calls.append('undo') or True
        assert apply_editor_undo(editor) is True
        assert editor.calls == ['undo']

    def test_redo_is_symmetric(self):
        editor = SimpleNamespace(calls=[])
        editor.isRedoAvailable = lambda: True
        editor.redo = lambda: editor.calls.append('redo') or True
        assert apply_editor_redo(editor) is True
        assert editor.calls == ['redo']


class TestKeyboardDispatchAppliesTheRightStack:

    def _part(self, *, can_undo=True, can_redo=True):
        part = SimpleNamespace(can_undo=can_undo, can_redo=can_redo, calls=[])
        part.undo = lambda: part.calls.append('undo') or True
        part.redo = lambda: part.calls.append('redo') or True
        return part

    def _editor(self, *, can_undo=True, can_redo=True):
        editor = SimpleNamespace(calls=[])
        editor.isUndoAvailable = lambda: can_undo
        editor.isRedoAvailable = lambda: can_redo
        editor.undo = lambda: editor.calls.append('undo') or True
        editor.redo = lambda: editor.calls.append('redo') or True
        return editor

    def _chrome(self, *, can_undo=True, can_redo=True):
        chrome = SimpleNamespace(can_undo=can_undo, can_redo=can_redo, calls=[])
        chrome.undo = lambda: chrome.calls.append('undo') or True
        chrome.redo = lambda: chrome.calls.append('redo') or True
        return chrome

    def test_editor_focus_undoes_the_buffer_not_the_part(self):
        part = self._part()
        editor = self._editor()
        assert dispatch_keyboard_undo(
            editor_focused=True, part=part, editor=editor) is True
        assert editor.calls == ['undo']
        assert part.calls == []

    def test_viewport_focus_undoes_the_part_not_the_buffer(self):
        part = self._part()
        editor = self._editor()
        assert dispatch_keyboard_undo(
            editor_focused=False, part=part, editor=editor) is True
        assert part.calls == ['undo']
        assert editor.calls == []

    def test_chrome_focus_is_still_the_part(self):
        """Without chrome_focused, dispatch stays on the Part.

        That is the viewport default: a hide must not steal Ctrl+Z
        from the last program edit. Pass chrome_focused=True to hit
        the chrome stack.
        """
        part = self._part()
        editor = self._editor()
        assert dispatch_keyboard_undo(
            editor_focused=False, part=part, editor=editor) is True
        assert part.calls == ['undo']
        assert editor.calls == []

    def test_chrome_focus_undoes_chrome_not_the_part(self):
        part = self._part()
        editor = self._editor()
        chrome = self._chrome()
        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=True,
            part=part, editor=editor, chrome=chrome) is True
        assert chrome.calls == ['undo']
        assert part.calls == []
        assert editor.calls == []

    def test_viewport_focus_ignores_a_pending_chrome_hide(self):
        """Program edit then a hide: viewport Ctrl+Z is still the Part."""
        part = self._part()
        chrome = self._chrome()
        assert dispatch_keyboard_undo(
            editor_focused=False, chrome_focused=False,
            part=part, editor=None, chrome=chrome) is True
        assert part.calls == ['undo']
        assert chrome.calls == []

    def test_redo_follows_the_same_split(self):
        part = self._part()
        editor = self._editor()
        assert dispatch_keyboard_redo(
            editor_focused=True, part=part, editor=editor) is True
        assert dispatch_keyboard_redo(
            editor_focused=False, part=part, editor=editor) is True
        chrome = self._chrome()
        assert dispatch_keyboard_redo(
            editor_focused=False, chrome_focused=True,
            part=part, editor=editor, chrome=chrome) is True
        assert editor.calls == ['redo']
        assert part.calls == ['redo']
        assert chrome.calls == ['redo']


class TestApplyProgramUndo:

    def test_none_is_a_no_op(self):
        assert apply_program_undo(None) is False
        assert apply_program_redo(None) is False

    def test_empty_stack_does_not_call_undo(self):
        part = SimpleNamespace(can_undo=False, can_redo=False, calls=[])
        part.undo = lambda: part.calls.append('undo') or True
        part.redo = lambda: part.calls.append('redo') or True
        assert apply_program_undo(part) is False
        assert apply_program_redo(part) is False
        assert part.calls == []

    def test_a_part_with_history_is_undone(self):
        part = SimpleNamespace(can_undo=True, can_redo=False, calls=[])
        part.undo = lambda: part.calls.append('undo') or True
        assert apply_program_undo(part) is True
        assert part.calls == ['undo']

    def test_redo_is_symmetric(self):
        part = SimpleNamespace(can_undo=False, can_redo=True, calls=[])
        part.redo = lambda: part.calls.append('redo') or True
        assert apply_program_redo(part) is True
        assert part.calls == ['redo']


class TestChromeUndoStack:

    def test_empty_is_a_no_op(self):
        stack = ChromeUndoStack()
        assert stack.can_undo is False
        assert stack.can_redo is False
        assert stack.undo() is False
        assert stack.redo() is False

    def test_a_hide_is_undone_without_touching_a_part(self):
        visible = {'v': False}
        part_calls = []
        stack = ChromeUndoStack()
        stack.push(
            'visibility',
            undo=lambda: visible.__setitem__('v', True),
            redo=lambda: visible.__setitem__('v', False),
        )
        assert stack.kinds == ('visibility',)
        assert apply_chrome_undo(stack) is True
        assert visible['v'] is True
        assert part_calls == []
        assert stack.can_undo is False
        assert stack.can_redo is True

    def test_redo_is_symmetric(self):
        visible = {'v': True}
        stack = ChromeUndoStack()
        stack.push(
            'tree_toggle',
            undo=lambda: visible.__setitem__('v', True),
            redo=lambda: visible.__setitem__('v', False),
        )
        assert apply_chrome_undo(stack) is True
        assert apply_chrome_redo(stack) is True
        assert visible['v'] is False

    def test_tree_suppress_is_a_recorded_kind(self):
        stack = ChromeUndoStack()
        stack.push('tree_suppress', undo=lambda: None, redo=lambda: None)
        assert stack.kinds == ('tree_suppress',)

    def test_tree_rollback_is_a_recorded_kind(self):
        """Feature-tree ⏸ markers explore the bar; that is chrome."""
        stack = ChromeUndoStack()
        stack.push('tree_rollback', undo=lambda: None, redo=lambda: None)
        assert stack.kinds == ('tree_rollback',)
        assert 'tree_rollback' in CHROME_STACK_KINDS
        assert shares_program_stack('tree_rollback') is False
        assert shares_program_stack('rollback') is True

    def test_selection_is_a_recorded_kind(self):
        """A box-select is chrome history, one command for the drag."""
        stack = ChromeUndoStack()
        stack.push('selection', undo=lambda: None, redo=lambda: None)
        assert stack.kinds == ('selection',)
        assert 'selection' in CHROME_STACK_KINDS

    def test_program_kinds_are_refused(self):
        stack = ChromeUndoStack()
        try:
            stack.push('suppress', undo=lambda: None, redo=lambda: None)
        except ValueError as exc:
            assert 'suppress' in str(exc)
        else:
            raise AssertionError('program kind must not record on chrome')
        assert stack.can_undo is False

    def test_empty_apply_does_not_invent_a_part_fallback(self):
        part = SimpleNamespace(can_undo=True, calls=[])
        part.undo = lambda: part.calls.append('undo') or True
        assert apply_chrome_undo(None) is False
        assert apply_chrome_redo(None) is False
        assert apply_chrome_undo(ChromeUndoStack()) is False
        assert part.calls == []

    def test_depth_is_bounded(self):
        stack = ChromeUndoStack()
        for i in range(60):
            stack.push('visibility', undo=lambda: None, redo=lambda: None)
        assert len(stack.kinds) == 50
