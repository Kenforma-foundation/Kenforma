"""
#2801 — Sketch-mode Undo/Redo steps sketch ops, not whole features.

Edit ▸ Undo always popped ``Part._undo_stack`` (``KenformaMainWindow._undo``
→ ``apply_program_undo``). A line / constraint / dimension write goes
through ``_write_sketch_source_edit`` / ``replace_spans`` (one QScintilla step)
per write), so the menu rewound the last feature instead of the last
sketch op. These tests drive the same emit a click uses and assert the
source buffer and the overlay move together.
"""

from __future__ import annotations

import pytest

from ._qt import require_editor_qt
from ._ui_window import closing, focus_for_keys, present_active

require_editor_qt()

from PyQt6.QtCore import Qt                                  # noqa: E402
from PyQt6.QtTest import QTest                               # noqa: E402
from PyQt6.QtWidgets import QApplication, QWidget            # noqa: E402

from kenforma.ui.mainwindow import KenformaMainWindow        # noqa: E402
from kenforma.ui.sketch_constraint import OverlayLine        # noqa: E402

pytestmark = pytest.mark.display

BLANK = """\
from kenforma.units import mm
from kenforma.part import Part

part = Part(name='blank')
"""

NAMED = """\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(1.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, 0.5 * inch, name='C')
    L1 = sk.line(A, B)
    L2 = sk.line(B, C)
    return sk
"""

PLATE = """\
from kenforma.units import mm, degree
from kenforma.part import Part
part = Part(name="plate")
@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * mm, 0.0 * mm, name="A")
    B = sk.point(50.0 * mm, 0.0 * mm, name="B")
    L1 = sk.line(A, B, name="L1")
    return sk
"""


class RecordingOverlay:
    """The GL overlay the window talks to after a draw or an undo."""

    def __init__(self):
        self.frames = []
        self.committed = []
        self.selected = []

    def set_sketch_frame(self, frame, label='', feature=None):
        self.frames.append((frame, label))

    def clear_sketch_frame(self):
        self.frames.append(None)
        self.committed = []
        self.selected = []

    def set_selected_names(self, names):
        self.selected = list(names)

    def set_committed_entities(self, entities):
        self.committed = list(entities or ())

    def set_dynamic_mirror_axis(self, axis):
        return None

    def load_part(self, part):
        return None

    def update(self):
        return None


class StubGL(QWidget):
    def __init__(self):
        super().__init__()
        self._overlay = RecordingOverlay()


class FeaturePart:
    """Stand-in whose stack is the feature-level Part history."""

    def __init__(self, can_undo=False, can_redo=False):
        self.can_undo = can_undo
        self.can_redo = can_redo
        self.calls = []

    def undo(self):
        self.calls.append('undo')

    def redo(self):
        self.calls.append('redo')


@pytest.fixture(scope='module')
def qapp():
    yield QApplication.instance() or QApplication([])


@pytest.fixture
def window(qapp):
    w = KenformaMainWindow()
    w._viewport._gl_widget = StubGL()
    yield w
    closing(w, destroy=True)


def _overlay(window):
    return window._viewport._gl_widget._overlay


def _line_segments(window):
    overlay = _overlay(window)
    committed = list(getattr(overlay, 'committed', ()) or ())
    lines = [item for item in committed if isinstance(item, OverlayLine)]
    if lines:
        return lines
    sketch = window._sitting_live_sketch()
    if sketch is None:
        return []
    return list((getattr(sketch, '_lines', {}) or {}).values())


def _draw_line(window, start, end):
    """The same commit a left-button release uses: session + ``sketchDrawn``."""
    session = window._viewport._draw_session
    assert session is not None
    session.press(start, (0.0, 0.0))
    session.move(end, (80.0, 60.0))
    stroke = session.release(end, (80.0, 60.0))
    assert stroke is not None and stroke.kind == 'line'
    window._viewport.sketchDrawn.emit(stroke)
    return stroke


def _enter_sketch(window, source=BLANK):
    window._editor.setText(source)
    window._sketch_on_standard('xy')
    assert window._viewport.sketch_draw_mode is True
    window._viewport.setFocus()


def _pre_entry_span(window, extra: str, *, record=False):
    """One ``replace_spans`` write. Not ``setText`` — that clears history."""
    from kenforma.ui.sketch_plane_command import text_change_span

    before = window._editor.text()
    after = before.rstrip() + extra
    span = text_change_span(before, after)
    assert span is not None
    stack = window._source_undo if record else None
    refused = window._editor.replace_spans(
        [span], label='Fillet', source_undo=stack)
    assert refused is None
    return window._editor.text()


def _ctrl_z(window, qapp):
    present_active(window)
    QTest.keyClick(window, Qt.Key.Key_Z, Qt.KeyboardModifier.ControlModifier)
    qapp.processEvents()


class TestSketchModeLineUndoRedo:
    """1. Two drawn lines: Undo drops the second; Redo restores it."""

    def test_undo_removes_only_the_second_line(self, window):
        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        assert window._editor.text().count('sk.line(') == 2
        assert len(_line_segments(window)) == 2

        window._undo()

        assert window._editor.text().count('sk.line(') == 1
        assert len(_line_segments(window)) == 1
        assert window._viewport.sketch_draw_mode is True

    def test_redo_restores_the_second_line(self, window):
        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        window._undo()
        assert window._editor.text().count('sk.line(') == 1

        window._redo()

        assert window._editor.text().count('sk.line(') == 2
        assert len(_line_segments(window)) == 2


class TestSketchModeConstraintAndDimensionUndo:
    """2. A constraint or a dimension undoes only that step."""

    def test_undo_of_a_constraint_removes_only_that_step(
            self, window, monkeypatch):
        from kenforma.ui.sketch_constraint import (
            KIND_HORIZONTAL, overlay_lines,
        )

        monkeypatch.setattr(window, '_run_now', lambda: None)
        _enter_sketch(window, NAMED)
        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        window._viewport.set_selected_overlay_lines(lines[:1])
        window._set_sketch_constraint_kind(KIND_HORIZONTAL)
        assert 'sk.constrain(sk.horizontal(L1))' in window._editor.text()
        assert window._editor.text().count('sk.line(') == 2

        window._undo()

        assert 'sk.constrain' not in window._editor.text()
        assert window._editor.text().count('sk.line(') == 2

    def test_undo_of_a_dimension_removes_only_that_step(self, window, monkeypatch):
        from kenforma.ui.sketch_emit import SourceEdit
        from kenforma.ui.sketch_plane_command import text_change_span

        monkeypatch.setattr(window, '_run_now', lambda: None)
        _enter_sketch(window, PLATE)
        before = window._editor.text()
        after = before.replace(
            '    return sk\n',
            '    sk.constrain(sk.length(L1) == 50.0 * mm)\n    return sk\n',
        )
        span = text_change_span(before, after)
        assert span is not None
        window._apply_dimension_source(SourceEdit(
            text=after, call_line=1, summary='Dimensioned.',
            edits=(span,), base=before,
        ))
        assert 'sk.constrain(sk.length(L1)' in window._editor.text()
        assert window._editor.text().count('sk.line(') == 1

        window._undo()

        assert 'sk.constrain' not in window._editor.text()
        assert window._editor.text().count('sk.line(') == 1


class TestUndoOutsideSketchStaysFeatureLevel:
    """3. Outside Sketch mode, Edit ▸ Undo still pops the Part."""

    def test_undo_calls_the_part_not_the_editor(self, window, monkeypatch):
        part = FeaturePart(can_undo=True)
        buffer_calls = []
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)
        window._last_part = part
        assert window._viewport.sketch_draw_mode is False
        real_undo = window._editor.undo

        def counting_undo():
            buffer_calls.append('undo')
            return real_undo()

        window._editor.undo = counting_undo
        window._undo()
        assert part.calls == ['undo']
        assert buffer_calls == []

    def test_a_sitting_sketch_does_not_pop_the_part(
            self, window, monkeypatch):
        part = FeaturePart(can_undo=True)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        window._last_part = part
        window._undo()
        assert part.calls == []
        assert window._editor.text().count('sk.line(') == 1


class TestToolbarUndoRedoShareRouting:
    """4. Toolbar Undo/Redo exist, share Ctrl+Z routing, track the stack."""

    def test_toolbar_actions_exist_and_share_keyboard_routing(
            self, window, monkeypatch):
        assert window._undo_action is not None
        assert window._redo_action is not None
        calls = []

        def record(*, redo=False):
            calls.append('redo' if redo else 'undo')
            return True

        monkeypatch.setattr(window, '_undo_newest_history', record, raising=False)
        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        # Floor disables the menu at depth 0; QAction.trigger() does
        # not emit on a disabled action. Re-arm only for this routing
        # probe. The Redo key follows the menu, so re-arm it too.
        window._undo_action.setEnabled(True)
        window._redo_action.setEnabled(True)
        window._redo_key_action.setEnabled(True)
        window._undo_action.trigger()
        window._undo_key_action.trigger()
        window._redo_action.trigger()
        window._redo_key_action.trigger()
        assert calls == ['undo', 'undo', 'redo', 'redo']

    def test_enabled_state_follows_the_active_stack(
            self, window, monkeypatch):
        part = FeaturePart(can_undo=True, can_redo=False)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        assert window._viewport.sketch_draw_mode is False
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

        _enter_sketch(window)
        window._last_part = part
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()

        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        window._last_part = part
        part.can_undo = False
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

        window._undo()
        window._last_part = part
        window._refresh_undo_redo_actions()
        assert window._redo_action.isEnabled()


class TestSketchUndoFloorAndFocusSplit:
    """#2809 C1–C4. Floor, refresh, #2772 split, mid-stroke cancel."""

    def test_sketch_undo_stops_at_the_sketch_entry_state(self, window):
        from kenforma.ui.undo_scope import SKETCH_UNDO_FLOOR

        pre_entry = _pre_entry_span(window, '\n# Fillet R3\n')
        assert '# Fillet R3' in pre_entry
        window._sketch_on_standard('xy')
        assert window._viewport.sketch_draw_mode is True
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        assert window._editor.text().count('sk.line(') == 1
        assert '# Fillet R3' in window._editor.text()

        window._undo()
        assert window._editor.text() == pre_entry

        window._undo()
        assert window._editor.text() == pre_entry
        assert not window._undo_action.isEnabled()
        assert window._statusbar._msg_label.text() == SKETCH_UNDO_FLOOR

    def test_undo_enabled_state_refreshes_on_sketch_enter_and_exit(
            self, window, monkeypatch):
        part = FeaturePart(can_undo=True, can_redo=False)
        monkeypatch.setattr(
            window._viewport, 'load_part', lambda part, **kwargs: None)
        window._last_part = part
        window._undo_action.setEnabled(True)
        window._redo_action.setEnabled(False)

        _enter_sketch(window)
        window._last_part = part
        assert not window._undo_action.isEnabled()

        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        window._last_part = part
        part.can_undo = False
        assert window._undo_action.isEnabled()

        window._exit_sketch()
        window._last_part = part
        window._refresh_undo_redo_actions()
        # A session that changed the source is one shared undo step.
        assert window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()
        window._undo()
        window._last_part = part
        window._refresh_undo_redo_actions()
        assert window._editor.text().count('sk.line(') == 0
        assert window._redo_action.isEnabled()

    def test_ctrl_z_with_tree_focused_undoes_the_newest_source_step(
            self, window, monkeypatch):
        """Lead B7: newest step wins, even with the tree focused.

        A hide is recorded first, then a source write. Ctrl+Z undoes
        the write. Tree focus no longer prefers chrome (#2772 split).
        """
        tree = window._viewport._feature_tree_widget
        hidden = {'on': False}

        tree.chrome_undo.push(
            'visibility',
            undo=lambda: hidden.__setitem__('on', True),
            redo=lambda: hidden.__setitem__('on', False),
        )
        window._sketch_on_standard('xy')
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        assert window._editor.text().count('sk.line(') == 1

        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: True)

        window._undo_from_keyboard()
        assert hidden['on'] is False
        assert window._editor.text().count('sk.line(') == 0

    def test_ctrl_z_undoes_a_hide_newer_than_a_source_command(
            self, window, monkeypatch):
        """Lead B7 / QA2 A1: a newer hide is undone before an older write."""
        tree = window._viewport._feature_tree_widget
        hidden = {'on': True}

        window._sketch_on_standard('xy')
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        assert window._editor.text().count('sk.line(') == 1
        tree.chrome_undo.push(
            'visibility',
            undo=lambda: hidden.__setitem__('on', False),
            redo=lambda: hidden.__setitem__('on', True),
        )

        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)

        window._undo_from_keyboard()
        assert hidden['on'] is False
        assert window._editor.text().count('sk.line(') == 1

    def test_ctrl_z_in_sketch_mode_with_the_viewport_focused_steps_one_sketch_op(
            self, window, monkeypatch):
        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        assert window._editor.text().count('sk.line(') == 2

        monkeypatch.setattr(window, '_editor_is_focused', lambda: False)
        monkeypatch.setattr(window, '_chrome_is_focused', lambda: False)

        window._undo_from_keyboard()
        assert window._editor.text().count('sk.line(') == 1
        assert window._viewport.sketch_draw_mode is True

    def test_undo_mid_chain_cancels_the_pending_stroke_before_stepping(
            self, window):
        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        assert window._editor.text().count('sk.line(') == 1
        session = window._viewport._draw_session
        session.press((0.02, 0.0), (80.0, 60.0))
        session.move((0.04, 0.02), (120.0, 80.0))
        assert session.pending
        before = window._editor.text()

        window._undo()

        assert window._viewport._draw_session.pending is False
        assert window._editor.text() == before
        assert window._editor.text().count('sk.line(') == 1

        window._undo()
        assert window._editor.text().count('sk.line(') == 0


class TestSketchDeleteTrimAndDimensionUndo:
    """#2809 C1 (round 3): delete / trim / dimension-drag go through
    ``_write_sketch_source_edit``, so Undo does not hit the floor."""

    def test_undo_after_deleting_a_sketch_entity_restores_it(self, window):
        from kenforma.ui.sketch_constraint import OverlayLine, overlay_entities

        _enter_sketch(window)
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _draw_line(window, (0.02, 0.0), (0.02, 0.02))
        assert window._editor.text().count('sk.line(') == 2
        entities = overlay_entities(
            window._editor.text(), window._viewport.sketch_plane)
        lines = [item for item in entities if isinstance(item, OverlayLine)]
        assert len(lines) == 2
        window._viewport._last_menu_overlay = lines[-1]

        window._delete_sketch_entity()
        assert window._editor.text().count('sk.line(') == 1

        window._undo()
        assert window._editor.text().count('sk.line(') == 2
        assert window._undo_action.isEnabled()

        window._undo()
        assert window._editor.text().count('sk.line(') == 1

    def test_undo_after_a_trim_restores_the_untrimmed_line(
            self, window, monkeypatch):
        from kenforma.ui.sketch_constraint import overlay_lines

        monkeypatch.setattr(window, '_run_now', lambda: None)
        crossing = """\
from kenforma.units import inch
from kenforma.part import Part

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    A = sk.point(0.0 * inch, 0.0 * inch, name='A')
    B = sk.point(2.0 * inch, 0.0 * inch, name='B')
    C = sk.point(1.0 * inch, -1.0 * inch, name='C')
    D = sk.point(1.0 * inch, 1.0 * inch, name='D')
    L1 = sk.line(A, B)
    L2 = sk.line(C, D)
    return sk
"""
        _enter_sketch(window, crossing)
        lines = overlay_lines(
            window._editor.text(), window._viewport.sketch_plane)
        line = next(
            item for item in lines
            if item.name == 'L1' or item.write_name == 'L1')
        assert 'sk.line(A, B)' in window._editor.text()

        window._write_sketch_trim('trim', line, (1.5 * 0.0254, 0.0))
        assert 'sk.line(A, B)' not in window._editor.text()
        assert 'sk.line(A, ' in window._editor.text()

        window._undo()
        assert 'sk.line(A, B)' in window._editor.text()

    def test_undo_after_dragging_a_sketch_dimension_restores_the_value(
            self, window, monkeypatch):
        monkeypatch.setattr(window, '_run_now', lambda: None)
        source = """\
from kenforma.units import inch
from kenforma.part import Part

WIDTH = 6.0 * inch

part = Part(name='plate')

@part.sketch(part.XY_plane)
def sketch(sk):
    return sk
"""
        _enter_sketch(window, source)
        assert 'WIDTH = 6.0 * inch' in window._editor.text()

        window._on_sketch_dimension_resized(152.4, 158.75, 'BOTTOM')
        assert 'WIDTH = 6.25 * inch' in window._editor.text()

        window._undo()
        assert 'WIDTH = 6.0 * inch' in window._editor.text()


class TestSharedHistoryRound3:
    """Lead 2 GO round 3: B1 reopen, B7a redo, B7b typing, B7c floor."""

    def test_reopening_the_same_path_clears_shared_history_and_disables_undo(
            self, window, tmp_path):
        path = tmp_path / 'plate.kenforma'
        path.write_text(BLANK, encoding='utf-8')
        window._load_file(path)
        _pre_entry_span(window, '\n# edit\n', record=True)
        window._refresh_undo_redo_actions()
        assert window._source_undo.peek_undo() is not None
        assert window._undo_action.isEnabled()
        window._load_file(path)
        window._refresh_undo_redo_actions()
        assert window._source_undo.peek_undo() is None
        assert not window._undo_action.isEnabled()
        assert not window._redo_action.isEnabled()

    def test_new_and_open_clear_the_stack_and_disable_undo(
            self, window, tmp_path, monkeypatch):
        monkeypatch.setattr(window, '_confirm_discard', lambda: True)
        _pre_entry_span(window, '\n# edit\n', record=True)
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled()
        window.new_document()
        window._refresh_undo_redo_actions()
        assert window._source_undo.peek_undo() is None
        assert not window._undo_action.isEnabled()
        path = tmp_path / 'other.kenforma'
        path.write_text(BLANK, encoding='utf-8')
        _pre_entry_span(window, '\n# again\n', record=True)
        window._load_file(path)
        window._refresh_undo_redo_actions()
        assert window._source_undo.peek_undo() is None
        assert not window._undo_action.isEnabled()

    def test_redo_restores_the_last_undone_step(self, window):
        tree = window._viewport._feature_tree_widget
        hidden = {'on': False}
        tree.chrome_undo.push(
            'visibility',
            undo=lambda: hidden.__setitem__('on', True),
            redo=lambda: hidden.__setitem__('on', False),
        )
        before = window._editor.text()
        after = _pre_entry_span(window, '\n# write\n', record=True)
        window._undo()
        assert window._editor.text() == before
        assert hidden['on'] is False
        window._undo()
        assert hidden['on'] is True
        assert window._editor.text() == before
        window._redo()
        assert hidden['on'] is False
        assert window._editor.text() == before
        window._redo()
        assert window._editor.text() == after
        assert hidden['on'] is False

    def test_a_new_source_step_clears_chrome_redo(self, window):
        tree = window._viewport._feature_tree_widget
        hidden = {'on': False}
        tree.chrome_undo.push(
            'visibility',
            undo=lambda: hidden.__setitem__('on', True),
            redo=lambda: hidden.__setitem__('on', False),
        )
        window._undo()
        assert hidden['on'] is True
        _pre_entry_span(window, '\n# write\n', record=True)
        window._redo()
        assert hidden['on'] is True

    def test_sketch_floor_blocks_a_recorded_pre_entry_write_on_the_menu(
            self, window):
        from kenforma.ui.undo_scope import SKETCH_UNDO_FLOOR

        pre = _pre_entry_span(window, '\n# Fillet R3\n', record=True)
        window._sketch_on_standard('xy')
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        window._undo()
        assert window._editor.text() == pre
        window._undo()
        assert window._editor.text() == pre
        assert window._statusbar._msg_label.text() == SKETCH_UNDO_FLOOR
        assert window._sketch_undo_depth == 0

    @pytest.mark.xdist_group('real_display_focus')
    def test_ctrl_z_undoes_typing_before_an_older_hide(
            self, window, qapp):
        tree = window._viewport._feature_tree_widget
        hidden = {'on': False}
        tree.chrome_undo.push(
            'visibility',
            undo=lambda: hidden.__setitem__('on', True),
            redo=lambda: hidden.__setitem__('on', False),
        )
        present_active(window)
        focus_for_keys(window, window._editor)
        window._editor.insert('typed')
        qapp.processEvents()
        assert 'typed' in window._editor.text()
        assert window._typed_seq
        _ctrl_z(window, qapp)
        assert 'typed' not in window._editor.text()
        assert hidden['on'] is False
        _ctrl_z(window, qapp)
        assert hidden['on'] is True

    @pytest.mark.xdist_group('real_display_focus')
    def test_ctrl_z_undoes_a_hide_newer_than_typing(self, window, qapp):
        present_active(window)
        focus_for_keys(window, window._editor)
        window._editor.insert('typed')
        qapp.processEvents()
        assert window._typed_seq
        tree = window._viewport._feature_tree_widget
        hidden = {'on': False}
        tree.chrome_undo.push(
            'visibility',
            undo=lambda: hidden.__setitem__('on', True),
            redo=lambda: hidden.__setitem__('on', False),
        )
        _ctrl_z(window, qapp)
        assert hidden['on'] is True
        assert 'typed' in window._editor.text()

    @pytest.mark.xdist_group('real_display_focus')
    def test_ctrl_z_sketch_floor_blocks_a_recorded_pre_entry_write(
            self, window, qapp):
        pre = _pre_entry_span(window, '\n# Fillet R3\n', record=True)
        window._sketch_on_standard('xy')
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        present_active(window)
        _ctrl_z(window, qapp)
        assert window._editor.text() == pre
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()
        assert not window._undo_key_action.isEnabled()
        _ctrl_z(window, qapp)
        assert window._editor.text() == pre
        assert window._sketch_undo_depth == 0


def _hide(window, hidden):
    tree = window._viewport._feature_tree_widget
    tree.chrome_undo.push(
        'visibility',
        undo=lambda: hidden.__setitem__('on', True),
        redo=lambda: hidden.__setitem__('on', False),
    )


def _type(window, qapp, text):
    editor = window._editor
    line = max(0, editor.lines() - 1)
    editor.setCursorPosition(line, editor.lineLength(line))
    editor.beginUndoAction()
    editor.insert(text)
    editor.endUndoAction()
    qapp.processEvents()


class TestSharedHistoryRound4:
    """Lead 2 GO round 4: typed guard, restamp, floor, no-op Undo."""

    def test_typed_undo_redo_does_not_clear_chrome_redo(self, window, qapp):
        """B7a: type, hide, Undo×2, Redo×2 — hide comes back with the text."""
        hidden = {'on': False}
        _type(window, qapp, 'keep')
        _type(window, qapp, 'typed')
        assert 'keeptyped' in window._editor.text().replace('\n', '')
        _hide(window, hidden)
        window._undo()
        qapp.processEvents()
        window._undo()
        qapp.processEvents()
        window._redo()
        qapp.processEvents()
        window._redo()
        qapp.processEvents()
        assert 'keeptyped' in window._editor.text().replace('\n', '')
        assert hidden['on'] is False

    def test_two_typing_groups_menu_undo_then_redo(self, window, qapp):
        """QA2 extra: two QScintilla groups, Edit ▸ Undo then Redo."""
        _type(window, qapp, 'one')
        _type(window, qapp, 'two')
        assert 'onetwo' in window._editor.text().replace('\n', '')
        window._undo()
        qapp.processEvents()
        assert 'two' not in window._editor.text()
        assert 'one' in window._editor.text()
        window._redo()
        qapp.processEvents()
        assert 'onetwo' in window._editor.text().replace('\n', '')

    def test_retyping_after_a_hide_is_undone_first(self, window, qapp):
        """B7b: type, hide, type, Ctrl+Z undoes the second typing."""
        hidden = {'on': False}
        _type(window, qapp, 'one')
        _hide(window, hidden)
        _type(window, qapp, 'two')
        window._undo_from_keyboard()
        qapp.processEvents()
        assert 'two' not in window._editor.text()
        assert 'one' in window._editor.text()
        assert hidden['on'] is False

    def test_retyping_after_a_later_step_stays_newest_first(self, window, qapp):
        """Missing pin 1: type, hide, type, repeated Undo is newest-first."""
        hidden = {'on': False}
        _type(window, qapp, 'one')
        _hide(window, hidden)
        _type(window, qapp, 'two')
        window._undo()
        qapp.processEvents()
        assert 'two' not in window._editor.text()
        assert hidden['on'] is False
        window._undo()
        qapp.processEvents()
        assert hidden['on'] is True
        assert 'one' in window._editor.text()
        window._undo()
        qapp.processEvents()
        assert 'one' not in window._editor.text()

    def test_typed_redo_leaves_chrome_redo_intact(self, window, qapp):
        """Missing pin 2: undo typing, redo restores it; chrome untouched."""
        hidden = {'on': False}
        _type(window, qapp, 'typed')
        _hide(window, hidden)
        window._undo()
        qapp.processEvents()
        assert hidden['on'] is True
        assert 'typed' in window._editor.text()
        window._undo()
        qapp.processEvents()
        assert 'typed' not in window._editor.text()
        window._redo()
        qapp.processEvents()
        assert 'typed' in window._editor.text()
        assert hidden['on'] is True
        chrome = window._chrome_undo_stack()
        assert chrome.can_redo is True

    def test_a_hide_clears_typed_redo(self, window, qapp):
        """Missing pin 3: a chrome step clears typed redo."""
        _type(window, qapp, 'typed')
        window._undo()
        assert 'typed' not in window._editor.text()
        hidden = {'on': False}
        _hide(window, hidden)
        window._redo()
        assert 'typed' not in window._editor.text()
        assert hidden['on'] is False

    def test_typed_character_does_not_cross_the_sketch_floor(
            self, window, qapp):
        """A3: one typed character before the Undos; pre-entry stays."""
        from kenforma.ui.undo_scope import SKETCH_UNDO_FLOOR

        pre = _pre_entry_span(window, '\n# Fillet R3\n', record=True)
        window._sketch_on_standard('xy')
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        _type(window, qapp, 'x')
        window._undo()
        qapp.processEvents()
        window._undo()
        qapp.processEvents()
        window._undo()
        qapp.processEvents()
        window._undo()
        qapp.processEvents()
        assert window._editor.text() == pre
        assert window._sketch_undo_depth == 0
        assert not window._undo_action.isEnabled()
        assert not window._undo_key_action.isEnabled()
        assert window._statusbar._msg_label.text() == SKETCH_UNDO_FLOOR

    def test_sketch_floor_disables_undo_actions(self, window):
        """Lead N1: floor is a disabled action, not an enabled no-op."""
        from kenforma.ui.undo_scope import SKETCH_UNDO_FLOOR

        pre = _pre_entry_span(window, '\n# Fillet R3\n', record=True)
        window._sketch_on_standard('xy')
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()
        assert not window._undo_key_action.isEnabled()
        _draw_line(window, (0.0, 0.0), (0.02, 0.0))
        window._refresh_undo_redo_actions()
        assert window._undo_action.isEnabled()
        window._undo()
        assert window._editor.text() == pre
        window._refresh_undo_redo_actions()
        assert not window._undo_action.isEnabled()
        assert not window._undo_key_action.isEnabled()
        window._undo()
        assert window._editor.text() == pre
        assert window._statusbar._msg_label.text() == SKETCH_UNDO_FLOOR
