"""Shared SourceUndoStack for editor-applied feature writes. No Qt."""

from kenforma.ui.source_undo import (
    SourceUndoCommand, SourceUndoStack, apply_replace_spans,
)


def test_push_then_undo_then_redo_restores_the_buffers():
    stack = SourceUndoStack()
    assert stack.peek_undo() is None
    assert stack.can_undo is False
    stack.push('Extruded Boss/Base', 'before', 'after')
    command = stack.peek_undo()
    assert isinstance(command, SourceUndoCommand)
    assert command.label == 'Extruded Boss/Base'
    assert command.before == 'before'
    assert command.after == 'after'
    assert command.seq > 0
    assert stack.can_undo is True
    taken = stack.undo()
    assert taken is command
    assert stack.peek_undo() is None
    assert stack.peek_redo() is command
    assert stack.can_redo is True
    restored = stack.redo()
    assert restored is command
    assert stack.peek_undo() is command
    assert stack.peek_redo() is None


def test_a_new_push_clears_redo():
    stack = SourceUndoStack()
    stack.push('first', 'a', 'b')
    stack.undo()
    stack.push('second', 'b', 'c')
    assert stack.peek_redo() is None
    assert stack.peek_undo().label == 'second'


def test_push_stamps_shared_seq_and_calls_on_push():
    """Lead B7: source commands share the chronological clock."""
    seen = []
    stack = SourceUndoStack()
    stack.on_push = lambda: seen.append(True)
    stack.push('noop', 'same', 'same')
    assert stack.peek_undo() is None
    assert seen == []
    stack.push('first', 'a', 'b')
    first = stack.peek_undo()
    stack.push('second', 'b', 'c')
    second = stack.peek_undo()
    assert first.seq > 0
    assert second.seq > first.seq
    assert seen == [True, True]
    stack.undo()
    stack.clear()
    assert stack.peek_undo() is None
    assert stack.peek_redo() is None


def test_as_feature_marks_only_that_push():
    stack = SourceUndoStack()
    stack.push('stroke', 'a', 'b')
    assert stack.peek_undo().feature is False
    stack.as_feature().push('Extruded Boss/Base', 'b', 'c')
    command = stack.peek_undo()
    assert command.feature is True
    assert command.label == 'Extruded Boss/Base'
    unmarked = stack.undo()
    assert unmarked.feature is True
    assert stack.peek_undo().feature is False


def test_apply_replace_spans_skips_source_undo_when_the_writer_omits_it():
    """The hardware-quick suppress stub has no ``source_undo`` keyword."""
    seen = []

    def legacy(edits, label='Suppress feature'):
        seen.append((list(edits), label))
        return None

    stack = SourceUndoStack()
    assert apply_replace_spans(
        legacy, [(0, 1, 'a', 'b')],
        label='Suppress feature', source_undo=stack,
    ) is None
    assert seen == [([(0, 1, 'a', 'b')], 'Suppress feature')]


def test_apply_replace_spans_forwards_source_undo_when_accepted():
    seen = []

    def current(edits, *, label, source_undo=None):
        seen.append((list(edits), label, source_undo))
        return None

    stack = SourceUndoStack()
    assert apply_replace_spans(
        current, [(0, 1, 'a', 'b')],
        label='Suppress feature', source_undo=stack,
    ) is None
    assert seen == [([(0, 1, 'a', 'b')], 'Suppress feature', stack)]
