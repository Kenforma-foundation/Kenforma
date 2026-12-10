"""
kenforma.ui.source_undo
=======================
One stack of editor-applied feature writes.

``KenformaEditor.replace_spans`` pushes a before/after buffer when the
caller passes this stack. Window Undo / viewport Ctrl+Z consult it
before ``Part._undo_stack``, then rebuild so the file and the model
move together. This is not a second copy of QScintilla history:
``source_undo_step`` consumes a matching command and calls
``editor.undo()`` once.
"""

from __future__ import annotations

import inspect
from dataclasses import dataclass

#: Match ``Part._UNDO_MAX_DEPTH`` / chrome so the histories age together.
_SOURCE_UNDO_MAX_DEPTH = 50


def apply_replace_spans(writer, edits, *, label, source_undo=None):
    """Call ``replace_spans`` and pass ``source_undo`` only if accepted.

    ``KenformaEditor.replace_spans`` takes the keyword. Hardware stubs
    and other ducks may omit it; a TypeError there is this helper's
    job, not the feature-write path's.
    """
    if writer is None:
        return None
    if _accepts_source_undo(writer):
        return writer(edits, label=label, source_undo=source_undo)
    return writer(edits, label=label)


def _accepts_source_undo(writer) -> bool:
    try:
        params = inspect.signature(writer).parameters
    except (TypeError, ValueError):
        return False
    if 'source_undo' in params:
        return True
    return any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    )


@dataclass(frozen=True)
class SourceUndoCommand:
    """One replace_spans write: label plus the buffers around it.

    ``feature`` is True for Extrude / Sweep / DXF / other editor-applied
    feature writes. Those are what Edit ▸ Undo and viewport Ctrl+Z
    consume outside a sitting sketch. Sketch strokes stay unmarked so
    the sitting-sketch floor still owns them. ``seq`` is the shared
    chronological clock (Lead B7).
    """

    label: str
    before: str
    after: str
    feature: bool = False
    seq: int = 0


class _FeaturePush:
    """``replace_spans`` duck: marks the command as a feature write."""

    def __init__(self, stack: 'SourceUndoStack') -> None:
        self._stack = stack

    def push(self, label, before, after) -> None:
        self._stack.push(label, before, after, feature=True)


class SourceUndoStack:
    """Full-buffer undo/redo for editor-applied feature writes.

    Duck-typed for :func:`kenforma.ui.editor.source_undo_step`
    (``push`` / ``peek_undo`` / ``peek_redo`` / ``undo`` / ``redo``).
    """

    def __init__(self) -> None:
        self._undo: list[SourceUndoCommand] = []
        self._redo: list[SourceUndoCommand] = []

    def as_feature(self) -> _FeaturePush:
        return _FeaturePush(self)

    def push(self, label, before, after, *, feature: bool = False) -> None:
        from kenforma.ui.undo_scope import next_history_seq

        if before == after:
            return
        self._undo.append(SourceUndoCommand(
            label=str(label or ''),
            before=before,
            after=after,
            feature=bool(feature),
            seq=next_history_seq(),
        ))
        overflow = len(self._undo) - _SOURCE_UNDO_MAX_DEPTH
        if overflow > 0:
            del self._undo[:overflow]
        self._redo.clear()
        hook = getattr(self, 'on_push', None)
        if callable(hook):
            hook()

    def clear_redo(self) -> None:
        self._redo.clear()

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()

    def peek_undo(self):
        return self._undo[-1] if self._undo else None

    def peek_redo(self):
        return self._redo[-1] if self._redo else None

    def undo(self):
        if not self._undo:
            return None
        command = self._undo.pop()
        self._redo.append(command)
        return command

    def redo(self):
        if not self._redo:
            return None
        command = self._redo.pop()
        self._undo.append(command)
        return command

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)
