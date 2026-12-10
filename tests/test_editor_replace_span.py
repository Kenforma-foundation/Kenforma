"""
tests/test_editor_replace_span.py
=================================
``KenformaEditor.replace_spans`` writes a batch inside one undo action.

Qt cases run offscreen (``pytest.mark.display``). The plain tier skips
this module.
"""

from __future__ import annotations

import os

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest

from ._qt import require_editor_qt

require_editor_qt()

from PyQt6.QtCore import Qt  # noqa: E402
from PyQt6.QtTest import QTest  # noqa: E402
from PyQt6.QtWidgets import QApplication  # noqa: E402
from PyQt6.Qsci import QsciScintilla  # noqa: E402

from kenforma.ui.editor import (  # noqa: E402
    KenformaEditor,
    source_undo_step,
)

pytestmark = pytest.mark.display

_CHANGED = 'The code at that span changed. Nothing was written.'
_OVERLAP = 'Span edits overlap.'


class _Command:
    def __init__(self, label, before, after):
        self.label = label
        self.before = before
        self.after = after


class _Stack:
    """Duck-typed stand-in. ``SourceUndoStack`` is not on this base."""

    def __init__(self):
        self.undo_items = []
        self.redo_items = []

    def push(self, label, before, after):
        self.undo_items.append(_Command(label, before, after))
        self.redo_items.clear()

    def peek_undo(self):
        return self.undo_items[-1] if self.undo_items else None

    def peek_redo(self):
        return self.redo_items[-1] if self.redo_items else None

    def undo(self):
        if not self.undo_items:
            return None
        command = self.undo_items.pop()
        self.redo_items.append(command)
        return command

    def redo(self):
        if not self.redo_items:
            return None
        command = self.redo_items.pop()
        self.undo_items.append(command)
        return command


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


_LIVE = []


@pytest.fixture
def editor(qapp):
    """Keep the widget alive for the process.

    Destroying a QScintilla editor segfaults this offscreen build during
    teardown. The widget stays parented until the process exits.
    """
    widget = KenformaEditor()
    widget.resize(480, 320)
    _LIVE.append(widget)
    yield widget


def _freeze(editor, text):
    editor.setText(text)
    editor.setModified(False)
    return text


def _trap_set_text(editor):
    written = []
    real = editor.setText

    def trap(text):
        written.append(text)
        return real(text)

    editor.setText = trap
    return written


def test_constructor_sets_utf8_code_page(editor):
    page = int(editor.SendScintilla(QsciScintilla.SCI_GETCODEPAGE))
    assert page == QsciScintilla.SC_CP_UTF8


def test_replace_does_not_set_code_page_again(editor):
    _freeze(editor, 'hello')
    sets = []
    real = editor.SendScintilla

    def wrapped(*args):
        if args and args[0] == QsciScintilla.SCI_SETCODEPAGE:
            sets.append(args)
        return real(*args)

    editor.SendScintilla = wrapped
    assert editor.replace_span(0, 5, 'hello', 'HELLO', label='edit') is None
    assert sets == []
    assert editor.text() == 'HELLO'


def _ctrl_z(editor, qapp):
    """Ctrl+Z, then let go of Ctrl.

    QTest.keyClick with a modifier leaves QApplication.keyboardModifiers()
    at Ctrl, and the next test on the worker reads it: orbit_bind's Alt
    drags became Alt|Ctrl selection (main hw 44026484388).
    """
    try:
        QTest.keyClick(editor, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    finally:
        QTest.keyRelease(editor, Qt.Key.Key_Control)
        qapp.processEvents()
    assert QApplication.keyboardModifiers() == Qt.KeyboardModifier.NoModifier


@pytest.mark.xdist_group('real_display_focus')
def test_three_edits_are_one_ctrl_z(editor, qapp):
    original = _freeze(editor, 'aaa\nbbb\nccc\n')
    result = editor.replace_spans(
        [
            (0, 3, 'aaa', 'AAA'),
            (4, 7, 'bbb', 'BBB'),
            (8, 11, 'ccc', 'CCC'),
        ],
        label='move',
    )
    assert result is None
    assert editor.text() == 'AAA\nBBB\nCCC\n'
    assert editor.is_modified() is True
    editor.show()
    editor.setFocus()
    qapp.processEvents()
    _ctrl_z(editor, qapp)
    qapp.processEvents()
    assert editor.text() == original


def test_two_calls_are_two_undo_entries(editor):
    _freeze(editor, 'aaa bbb')
    editor.replace_span(0, 3, 'aaa', 'AAA', label='first')
    editor.replace_span(4, 7, 'bbb', 'BBB', label='second')
    assert editor.text() == 'AAA BBB'
    editor.undo()
    assert editor.text() == 'AAA bbb'
    editor.undo()
    assert editor.text() == 'aaa bbb'


def test_descending_offsets_stay_valid(editor):
    _freeze(editor, 'abcdef')
    assert editor.replace_spans(
        [(0, 3, 'abc', 'AB'), (3, 6, 'def', 'DEFGH')],
        label='edit',
    ) is None
    assert editor.text() == 'ABDEFGH'
    pos = int(editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS))
    assert pos == 0


def test_cursor_on_earliest_edit_and_scroll_stays_off_top(editor, qapp):
    lines = [f'line {i:03d} xxxx' for i in range(80)]
    original = _freeze(editor, '\n'.join(lines) + '\n')
    editor.show()
    qapp.processEvents()
    editor.setFirstVisibleLine(40)
    # 'xxxx' on line 50. Each line is 'line NNN xxxx' (13) plus newline.
    start = original.index('line 050') + len('line 050 ')
    assert editor.replace_span(
        start, start + 4, 'xxxx', 'YYYY', label='edit') is None
    assert editor.firstVisibleLine() != 0
    assert editor.firstVisibleLine() <= 50
    caret = int(editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS))
    assert caret == len(original[:start].encode('utf-8'))


def test_degree_before_span_lands_replacement_and_caret(editor):
    original = _freeze(editor, '# 90° angle\nlength = 10\n')
    start = original.index('10')
    assert editor.replace_span(start, start + 2, '10', '12', label='edit') is None
    assert editor.text() == '# 90° angle\nlength = 12\n'
    caret = int(editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS))
    assert caret == len(original[:start].encode('utf-8'))
    assert caret == start + 1  # U+00B0 is two UTF-8 bytes, one code point


def test_overlapping_edits_raise_and_leave_the_buffer(editor):
    original = _freeze(editor, 'abcdefghij')
    editor.setFirstVisibleLine(0)
    editor.SendScintilla(QsciScintilla.SCI_GOTOPOS, 4)
    before_pos = int(editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS))
    with pytest.raises(ValueError) as caught:
        editor.replace_spans(
            [(0, 4, 'abcd', 'AB'), (2, 6, 'cdef', 'CD')],
            label='edit',
        )
    assert str(caught.value) == _OVERLAP
    assert editor.text() == original
    assert editor.is_modified() is False
    assert editor.isUndoAvailable() is False
    assert int(editor.SendScintilla(QsciScintilla.SCI_GETCURRENTPOS)) == before_pos


def test_same_start_inserts_overlap(editor):
    original = _freeze(editor, 'hello')
    with pytest.raises(ValueError) as caught:
        editor.replace_spans(
            [(5, 5, '', 'A'), (5, 5, '', 'B')],
            label='edit',
        )
    assert str(caught.value) == _OVERLAP
    assert editor.text() == original
    assert editor.isUndoAvailable() is False


def test_adjacent_edits_are_allowed(editor):
    _freeze(editor, 'abcdef')
    assert editor.replace_spans(
        [(0, 3, 'abc', 'ABC'), (3, 6, 'def', 'DEF')],
        label='edit',
    ) is None
    assert editor.text() == 'ABCDEF'


def test_mismatch_writes_nothing(editor):
    original = _freeze(editor, 'aaa\nbbb\n')
    result = editor.replace_spans(
        [(0, 3, 'aaa', 'AAA'), (4, 7, 'zzz', 'BBB')],
        label='edit',
    )
    assert result == _CHANGED
    assert editor.text() == original
    assert editor.is_modified() is False
    assert editor.isUndoAvailable() is False


def test_negative_start_end_before_start_and_past_end_refuse(editor):
    original = _freeze(editor, 'hello')
    cases = [
        (-1, 0, '', 'A'),
        (4, 2, '', 'A'),
        (6, 6, '', 'A'),
        (0, 8, 'hello', 'HELLO'),
    ]
    for start, end, expected, replacement in cases:
        result = editor.replace_span(
            start, end, expected, replacement, label='edit')
        assert result == _CHANGED
        assert editor.text() == original
        assert editor.isUndoAvailable() is False


def test_empty_and_noop_write_nothing_and_do_not_push(editor):
    original = _freeze(editor, 'hello')
    stack = _Stack()
    assert editor.replace_spans([], label='edit', source_undo=stack) is None
    assert editor.replace_spans(
        [(0, 5, 'hello', 'hello')],
        label='edit',
        source_undo=stack,
    ) is None
    assert editor.text() == original
    assert editor.is_modified() is False
    assert editor.isUndoAvailable() is False
    assert stack.undo_items == []


def test_source_undo_push_is_one_full_buffer_command(editor):
    original = _freeze(editor, 'aaa bbb')
    stack = _Stack()
    assert editor.replace_spans(
        [(0, 3, 'aaa', 'AAA'), (4, 7, 'bbb', 'BBB')],
        label='move',
        source_undo=stack,
    ) is None
    assert len(stack.undo_items) == 1
    command = stack.peek_undo()
    assert command.label == 'move'
    assert command.before == original
    assert command.after == 'AAA BBB'
    assert editor.text() == command.after


def test_window_undo_then_redo_round_trips_bytes(editor):
    original = _freeze(editor, 'aaa bbb')
    stack = _Stack()
    editor.replace_spans(
        [(0, 3, 'aaa', 'AAA'), (4, 7, 'bbb', 'BBB')],
        label='move',
        source_undo=stack,
    )
    after = editor.text()
    written = _trap_set_text(editor)
    assert source_undo_step(editor, stack) is True
    assert editor.text() == original
    assert stack.peek_undo() is None
    assert source_undo_step(editor, stack, redo=True) is True
    assert editor.text() == after
    assert written == []
    assert stack.peek_undo().before == original
    assert stack.peek_undo().after == after


def test_source_undo_step_no_op_puts_the_command_back(editor):
    original = _freeze(editor, 'hello')
    stack = _Stack()
    editor.replace_span(0, 5, 'hello', 'HELLO', label='move', source_undo=stack)
    editor.setText(editor.text())
    assert editor.text() == stack.peek_undo().after
    assert source_undo_step(editor, stack) is False
    assert stack.peek_undo() is not None
    assert stack.peek_undo().before == original
    assert stack.peek_undo().after == 'HELLO'
    assert editor.text() == 'HELLO'


def test_typing_then_window_undo_removes_only_the_typing(editor):
    _freeze(editor, 'hello')
    stack = _Stack()
    editor.replace_span(0, 5, 'hello', 'HELLO', label='move', source_undo=stack)
    after = editor.text()
    editor.insert('x')
    assert editor.text() == 'xHELLO'
    written = _trap_set_text(editor)
    assert source_undo_step(editor, stack) is False
    assert written == []
    assert stack.peek_undo() is not None
    assert stack.peek_undo().after == after
    # Fall through: plain editor undo drops the typed character only.
    editor.undo()
    assert editor.text() == after
    assert stack.peek_undo().after == after


def test_non_ascii_inside_the_replacement_and_expected(editor):
    _freeze(editor, 'width = 10\n')
    assert editor.replace_span(8, 10, '10', '12°', label='edit') is None
    assert editor.text() == 'width = 12°\n'
    assert editor.replace_span(8, 11, '12°', '15°', label='edit') is None
    assert editor.text() == 'width = 15°\n'


@pytest.mark.xdist_group('real_display_focus')
def test_degree_between_two_edits_is_one_undo(editor, qapp):
    original = _freeze(editor, 'a = 1\n# 90°\nb = 2\n')
    editor.show()
    editor.setFocus()
    qapp.processEvents()
    assert editor.replace_spans(
        [(4, 5, '1', '8'), (16, 17, '2', '9')],
        label='edit',
    ) is None
    assert editor.text() == 'a = 8\n# 90°\nb = 9\n'
    _ctrl_z(editor, qapp)
    qapp.processEvents()
    assert editor.text() == original


@pytest.mark.xdist_group('real_display_focus')
def test_stale_command_after_editor_undo_does_not_write(editor, qapp):
    original = _freeze(editor, 'alpha beta')
    stack = _Stack()
    editor.replace_span(0, 5, 'alpha', 'ALPHA', label='move', source_undo=stack)
    after = editor.text()
    editor.show()
    editor.setFocus()
    qapp.processEvents()
    _ctrl_z(editor, qapp)
    qapp.processEvents()
    assert editor.text() == original
    assert stack.peek_undo() is not None
    assert stack.peek_undo().after == after
    written = _trap_set_text(editor)
    undo_calls = []
    real_undo = editor.undo

    def counting_undo():
        undo_calls.append('undo')
        return real_undo()

    editor.undo = counting_undo
    assert source_undo_step(editor, stack) is False
    assert written == []
    assert undo_calls == []
    assert editor.text() == original
    assert stack.peek_undo().before == original
    assert stack.peek_undo().after == after
