"""
kenforma.ui.undo_scope
======================
Which undo stack a gesture belongs on — or that it belongs on none.

No Qt. DeCAD (Hähnlein / Bernstein / Schulz, UIST ’24) observed that
Onshape’s linear undo mixes program edits with hide, camera, and
rollback-bar exploration, so “undo the edit” also undoes the view.
Kenforma keeps three histories and must not collapse them.
Lead B7: the window walks source and chrome as ONE chronological
list (shared ``seq`` clock). Ctrl+Z undoes the newest step
regardless of focus. Redo restores the last-undone step. Any new
step (source, chrome, or typed) clears redo on both sides.

See ``docs/decad-edit-debug-2026-09-13.md``.

Scopes
------
**Program** — mutations of the live ``Part`` feature tree: adding a
feature, ``suppress`` / ``unsuppress``, ``rollback_to`` /
``clear_rollback``. Stack: ``Part._undo_stack``. The window’s Edit ▸
Undo and Ctrl+Z take the newest shared-history step first
(source, chrome, or typed). :func:`apply_program_undo` is the
leftover when that walk finds nothing.

**Editor** — the ``.kenforma`` / ``.kendraw`` buffer. Stack:
QScintilla’s own, stamped on the shared ``seq`` clock so a typed
group is a step. The file is the model; this is still *program*
in the U1 sense, but it is a different stack because the buffer
and the in-memory tree are not kept in lockstep (scratchpad
suppress is the current proof).

**Chrome** — camera, dock visibility, sketch/plane eyes, feature-tree
✓/✗ (scratchpad suppress), feature-tree rollback-bar markers,
selection, section plane, emphasis tints.
A chrome gesture that pushes ``Part._undo_stack`` is a bug. Hide,
tree-toggle, tree-suppress, tree-rollback, a box-select, and an
explode apply/clear live on
:class:`ChromeUndoStack` instead. A box of N hits is one
``selection`` command, not N. Camera and the rest of the chrome
kinds still have no history; they stay classified so they cannot
steal the Part.

The feature-tree ✓/✗ writes ``feature.suppressed`` without calling
``Part.suppress``. That is the decision, not a leftover: scratchpad
suppress is a view filter. ``Part.suppress`` / ``Part.unsuppress``
stay on the program stack. Do not "fix" the tree click to call them
— that would push the Part and collapse the shared clock. A hide
is undone when it is the newest ``seq``, not because chrome has
focus.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum


class UndoScope(str, Enum):
    PROGRAM = 'program'
    EDITOR = 'editor'
    CHROME = 'chrome'


#: Gestures that must never push ``Part._undo_stack``.
CHROME_KINDS = frozenset({
    'camera',
    'dock',
    'visibility',
    'tree_toggle',
    'tree_suppress',
    'tree_rollback',
    'selection',
    'section_plane',
    'emphasis',
    'orbit',
    'pan',
    'zoom',
    'explode',
})

#: Feature-tree and Part mutations. Edit ▸ Undo is this set only.
PROGRAM_KINDS = frozenset({
    'part',
    'feature_tree',
    'suppress',
    'unsuppress',
    'rollback',
    'feature_add',
    'viewport_model',
})

EDITOR_KINDS = frozenset({
    'editor',
    'text',
    'buffer',
    # Distance-mate drag rewrites the assembly buffer via setText,
    # the same path as a feature gizmo. It is not Part.undo and not
    # chrome — inventing a fourth stack would collapse DeCAD's split.
    'mate_drag',
})

#: Chrome gestures that record on :class:`ChromeUndoStack`. The rest of
#: ``CHROME_KINDS`` stay classified (must not push the Part) but are
#: not yet a history.
CHROME_STACK_KINDS = frozenset({
    'visibility',
    'tree_toggle',
    'tree_suppress',
    'tree_rollback',
    'selection',
    'explode',
})

#: Match ``Part._UNDO_MAX_DEPTH`` so the two histories age the same.
_CHROME_UNDO_MAX_DEPTH = 50

#: Shared clock for source and chrome steps (Lead B7 / QA2 A1).
_HISTORY_SEQ = 0


def next_history_seq() -> int:
    """Monotonic stamp shared by source writes and chrome gestures."""
    global _HISTORY_SEQ
    _HISTORY_SEQ += 1
    return _HISTORY_SEQ

#: Decision 5. Sketch-mode Undo at the entry floor — not a QScintilla
#: step, and not a Part step. Pin with ``==``.
SKETCH_UNDO_FLOOR = 'Nothing more to undo in this sketch.'


def scope_for(kind: str) -> UndoScope:
    """Classify a gesture. Unknown kinds are chrome: refuse the stack,
    do not guess they are program edits."""
    if kind in PROGRAM_KINDS:
        return UndoScope.PROGRAM
    if kind in EDITOR_KINDS:
        return UndoScope.EDITOR
    return UndoScope.CHROME


def shares_program_stack(kind: str) -> bool:
    """True only for gestures Edit ▸ Undo may rewind."""
    return scope_for(kind) is UndoScope.PROGRAM


def undo_target(*, editor_focused: bool, chrome_focused: bool = False) -> UndoScope:
    """Focus fallback used only when no shared-history step matches.

    The window's Ctrl+Z / Edit ▸ Undo take the newest source or
    chrome ``seq`` first (Lead B7). This helper is the leftover
    editor / chrome / Part split when that walk finds nothing.
    """
    if editor_focused:
        return UndoScope.EDITOR
    if chrome_focused:
        return UndoScope.CHROME
    return UndoScope.PROGRAM


@dataclass(frozen=True)
class ChromeCommand:
    """One chrome mutation. ``undo`` / ``redo`` write flags; they must
    not call ``Part.suppress`` or push ``Part._undo_stack``."""

    kind: str
    undo: Callable[[], None]
    redo: Callable[[], None]
    seq: int = 0


class ChromeUndoStack:
    """View-filter history. Visibility, tree_toggle, tree_suppress,
    tree_rollback, selection.

    Not the Part. A hide recorded here shares the window clock
    with source writes: newest step wins, any new step clears
    redo. A box of N hits is one ``selection`` command.
    """

    def __init__(self) -> None:
        self._undo_stack: list[ChromeCommand] = []
        self._redo_stack: list[ChromeCommand] = []

    def push(self, kind: str, *, undo, redo) -> None:
        """Record a chrome gesture after it has already been applied.

        Program and editor kinds are refused — this stack must not
        become a second Part history. Empty undo/redo is a no-op.
        """
        if shares_program_stack(kind) or kind in EDITOR_KINDS:
            raise ValueError(
                f'{kind!r} is not chrome; ChromeUndoStack will not record it')
        if undo is None or redo is None:
            return
        self._undo_stack.append(ChromeCommand(
            kind=kind, undo=undo, redo=redo, seq=next_history_seq()))
        if len(self._undo_stack) > _CHROME_UNDO_MAX_DEPTH:
            self._undo_stack.pop(0)
        self._redo_stack.clear()
        hook = getattr(self, 'on_push', None)
        if callable(hook):
            hook()

    def clear_redo(self) -> None:
        self._redo_stack.clear()

    @property
    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def peek_undo(self):
        return self._undo_stack[-1] if self._undo_stack else None

    def peek_redo(self):
        return self._redo_stack[-1] if self._redo_stack else None

    def undo(self) -> bool:
        if not self._undo_stack:
            return False
        cmd = self._undo_stack.pop()
        cmd.undo()
        self._redo_stack.append(cmd)
        if len(self._redo_stack) > _CHROME_UNDO_MAX_DEPTH:
            self._redo_stack.pop(0)
        return True

    def redo(self) -> bool:
        if not self._redo_stack:
            return False
        cmd = self._redo_stack.pop()
        cmd.redo()
        self._undo_stack.append(cmd)
        if len(self._undo_stack) > _CHROME_UNDO_MAX_DEPTH:
            self._undo_stack.pop(0)
        return True

    def clear(self) -> None:
        self._undo_stack.clear()
        self._redo_stack.clear()

    @property
    def kinds(self) -> tuple[str, ...]:
        """Kinds currently on the undo side, oldest first."""
        return tuple(cmd.kind for cmd in self._undo_stack)


def apply_editor_undo(editor) -> bool:
    """Undo one buffer mutation. The Part stack is not this stack.

    ``editor`` is a QsciScintilla or a test stand-in with ``undo()``.
    ``isUndoAvailable`` is honoured when present; without it, ``undo``
    is called and a void return still counts as success. None, or an
    empty stack, is a no-op and False — the window must not raise,
    and must not invent a chrome fallback.
    """
    if editor is None:
        return False
    available = getattr(editor, 'isUndoAvailable', None)
    if callable(available):
        if not available():
            return False
    elif available is False:
        return False
    result = editor.undo()
    return result is not False


def apply_editor_redo(editor) -> bool:
    """Re-apply one undone buffer mutation. Same contract as undo."""
    if editor is None:
        return False
    available = getattr(editor, 'isRedoAvailable', None)
    if callable(available):
        if not available():
            return False
    elif available is False:
        return False
    result = editor.redo()
    return result is not False


def dispatch_keyboard_undo(
        *, editor_focused: bool, part, editor,
        chrome_focused: bool = False, chrome=None) -> bool:
    """Ctrl+Z. Editor, chrome, or Part — never a mix.

    Viewport focus (``chrome_focused=False``) stays on the Part even
    after a hide. Chrome focus undoes the hide and leaves
    ``Part._undo_stack`` alone. The Edit menu does not call this; it
    calls :func:`apply_program_undo`.
    """
    target = undo_target(
        editor_focused=editor_focused, chrome_focused=chrome_focused)
    if target is UndoScope.EDITOR:
        return apply_editor_undo(editor)
    if target is UndoScope.CHROME:
        return apply_chrome_undo(chrome)
    return apply_program_undo(part)


def dispatch_keyboard_redo(
        *, editor_focused: bool, part, editor,
        chrome_focused: bool = False, chrome=None) -> bool:
    """Ctrl+Shift+Z. Same split as :func:`dispatch_keyboard_undo`."""
    target = undo_target(
        editor_focused=editor_focused, chrome_focused=chrome_focused)
    if target is UndoScope.EDITOR:
        return apply_editor_redo(editor)
    if target is UndoScope.CHROME:
        return apply_chrome_redo(chrome)
    return apply_program_redo(part)


def apply_chrome_undo(chrome) -> bool:
    """Undo one chrome mutation. The Part stack is not this stack.

    ``chrome`` is a :class:`ChromeUndoStack` or a test stand-in with
    ``can_undo`` and ``undo()``. None, or an empty stack, is a no-op
    and False — the window must not raise, and must not fall through
    to ``Part.undo``.
    """
    if chrome is None or not getattr(chrome, 'can_undo', False):
        return False
    result = chrome.undo()
    return result is not False


def apply_chrome_redo(chrome) -> bool:
    """Re-apply one undone chrome mutation. Same contract as undo."""
    if chrome is None or not getattr(chrome, 'can_redo', False):
        return False
    result = chrome.redo()
    return result is not False


def apply_program_undo(part) -> bool:
    """Undo one program mutation. Chrome is not on this stack.

    ``part`` is a ``Part`` or a test stand-in with ``can_undo`` and
    ``undo()``. None, or an empty stack, is a no-op and False — the
    window must not raise, and must not invent a chrome fallback.
    """
    if part is None or not getattr(part, 'can_undo', False):
        return False
    result = part.undo()
    # A real Part returns True. A test stand-in may return None from a
    # side-effect ``undo``; that is still a successful program undo.
    # Only an explicit False means the stack refused.
    return result is not False


def apply_program_redo(part) -> bool:
    """Re-apply one undone program mutation. Same contract as undo."""
    if part is None or not getattr(part, 'can_redo', False):
        return False
    result = part.redo()
    return result is not False
