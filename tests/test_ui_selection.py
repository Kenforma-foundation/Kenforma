"""
What is selected — cloud tier, no Qt.

``kenforma.ui.selection.FaceSelection`` is the list behind U2's
mouse-model table: a plain click replaces, Ctrl+Left toggles, Esc
clears. The window half (which gesture calls which, and what the 3D
view marks) is in ``tests/test_ui_u2_emphasis.py``.

Two things here are decisions rather than mechanics, and each gets its
own test so a later reader can see they were chosen:

* **Ctrl-click toggles**, it does not append. That is SolidWorks' and
  NX's behaviour and it is the only way to take a face back out of a
  selection without starting over.
* **A face is (instance, identifier)**, not an identifier. The same
  named face on two instances of the same part is two different faces,
  and a mate between them is a real mate.
"""

from __future__ import annotations

from kenforma.ui.selection import (
    MSG_CLEAR, MSG_SET, BoxApply, FaceSelection, InstanceSelection,
    SelectionCoalesce, SelectionState, apply_box,
)
from kenforma.ui.undo_scope import ChromeUndoStack


class TestAPlainClick:

    def test_it_selects_one_face(self):
        sel = FaceSelection()
        assert sel.replace('arm', 'Boss.top')
        assert list(sel) == [('arm', 'Boss.top')]

    def test_it_replaces_whatever_was_there(self):
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        sel.add('arm', 'Boss.side')
        sel.replace('base', 'Plate.bottom')
        assert list(sel) == [('base', 'Plate.bottom')]

    def test_re_clicking_the_only_selected_face_changes_nothing(self):
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        assert sel.replace('arm', 'Boss.top') is False

    def test_but_re_clicking_one_of_two_does(self):
        """It is a narrowing, not a no-op: two selected became one."""
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        sel.add('base', 'Plate.bottom')
        assert sel.replace('arm', 'Boss.top') is True
        assert len(sel) == 1


class TestCtrlClick:

    def test_it_adds(self):
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        sel.add('base', 'Plate.bottom')
        assert list(sel) == [('arm', 'Boss.top'), ('base', 'Plate.bottom')]

    def test_it_toggles_a_face_already_in(self):
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        sel.add('base', 'Plate.bottom')
        sel.add('arm', 'Boss.top')
        assert list(sel) == [('base', 'Plate.bottom')]

    def test_toggling_the_last_one_out_empties_it(self):
        """Which is where Esc lands too, and that agreement is the
        point: there is one empty state, not two."""
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        sel.add('arm', 'Boss.top')
        assert len(sel) == 0
        assert sel.latest is None

    def test_a_re_added_face_goes_on_the_end(self):
        """The order is "what I picked, in the order I picked it", and
        the face just clicked is the most recent thing picked. It also
        decides which face a mate would move, so putting it back where
        it was would silently change what the next mate does."""
        sel = FaceSelection()
        sel.replace('a', 'One')
        sel.add('b', 'Two')
        sel.add('a', 'One')       # out
        sel.add('a', 'One')       # and back in
        assert list(sel) == [('b', 'Two'), ('a', 'One')]

    def test_it_can_start_a_selection_from_nothing(self):
        sel = FaceSelection()
        assert sel.add('arm', 'Boss.top')
        assert len(sel) == 1


class TestIdentity:

    def test_the_same_id_on_two_instances_is_two_faces(self):
        sel = FaceSelection()
        sel.replace('left', 'Boss.top')
        sel.add('right', 'Boss.top')
        assert len(sel) == 2
        assert sel.pair is not None

    def test_a_part_run_has_no_instance_and_that_is_an_answer(self):
        """None is "one body, no instance table" — the same distinction
        the window's ``_highlight_index`` makes — not a missing value."""
        sel = FaceSelection()
        sel.replace(None, 'Boss.top')
        assert list(sel) == [(None, 'Boss.top')]
        assert sel.add(None, 'Boss.top') and len(sel) == 0

    def test_identifiers_are_compared_as_text(self):
        sel = FaceSelection()
        sel.replace('arm', 'Boss.top')
        sel.add('arm', 'Boss.top')
        assert len(sel) == 0


class TestWhatTheRestOfTheUiReads:

    def test_latest_is_the_face_the_view_marks(self):
        sel = FaceSelection()
        sel.replace('a', 'One')
        sel.add('b', 'Two')
        assert sel.latest == ('b', 'Two')

    def test_pair_is_none_below_two(self):
        sel = FaceSelection()
        assert sel.pair is None
        sel.replace('a', 'One')
        assert sel.pair is None

    def test_pair_is_none_above_two(self):
        """Three faces is not a mate, and quick mates asking for a pair
        should get the same "no" it gets for one."""
        sel = FaceSelection()
        sel.replace('a', 'One')
        sel.add('b', 'Two')
        sel.add('c', 'Three')
        assert sel.pair is None

    def test_pair_is_in_pick_order(self):
        """A mate is not symmetric in the UI — the first face picked is
        the one that moves."""
        sel = FaceSelection()
        sel.replace('a', 'One')
        sel.add('b', 'Two')
        assert sel.pair == (('a', 'One'), ('b', 'Two'))

    def test_membership(self):
        sel = FaceSelection()
        sel.replace('a', 'One')
        assert ('a', 'One') in sel
        assert ('b', 'One') not in sel


class TestBoxSelectOnTheList:
    """A box writes many faces at once. Ctrl+box unions; it does not
    toggle, because toggling would drop every already-selected face
    that happened to land in a larger box."""

    def test_replace_all_is_the_new_list(self):
        sel = FaceSelection()
        sel.replace('a', 'One')
        assert sel.replace_all((('b', 'Two'), ('c', 'Three')))
        assert list(sel) == [('b', 'Two'), ('c', 'Three')]

    def test_replace_all_empty_clears(self):
        sel = FaceSelection()
        sel.replace('a', 'One')
        assert sel.replace_all(()) is True
        assert len(sel) == 0

    def test_add_all_unions(self):
        sel = FaceSelection()
        sel.replace('a', 'One')
        sel.add('b', 'Two')
        assert sel.add_all((('b', 'Two'), ('c', 'Three')))
        assert list(sel) == [('a', 'One'), ('b', 'Two'), ('c', 'Three')]

    def test_add_all_of_what_is_already_there_changes_nothing(self):
        sel = FaceSelection()
        sel.replace_all((('a', 'One'), ('b', 'Two')))
        assert sel.add_all((('a', 'One'),)) is False


class TestInstanceSelection:

    def test_replace_all_keeps_order_and_drops_blanks(self):
        sel = InstanceSelection()
        assert sel.replace_all(('arm', None, 'base', 'arm', ''))
        assert list(sel) == ['arm', 'base']

    def test_add_all_unions(self):
        sel = InstanceSelection()
        sel.replace_all(('arm',))
        sel.add_all(('base', 'arm'))
        assert list(sel) == ['arm', 'base']
        assert sel.latest == 'base'

    def test_clear_says_when_it_did_nothing(self):
        assert InstanceSelection().clear() is False


class TestClear:

    def test_it_empties(self):
        sel = FaceSelection()
        sel.replace('a', 'One')
        assert sel.clear() is True
        assert len(sel) == 0

    def test_clearing_an_empty_selection_says_it_did_nothing(self):
        """Esc has to know, or it eats a keystroke the editor wanted."""
        assert FaceSelection().clear() is False


class TestBoxSelectCoalesce:
    """A box of N hits is one message and one undo step, not N.

    FreeCAD's per-object AddSelection is the chatter this stops.
    ``apply_box`` is the drag-up; ``SelectionCoalesce`` is what a
    naive per-hit loop still has to go through.
    """

    def _faces(self, n):
        return [(None, f'F{i}') for i in range(n)]

    def test_per_hit_notifies_flush_as_one_set(self):
        bus = SelectionCoalesce()
        faces = FaceSelection()
        inst = InstanceSelection()
        keys = self._faces(200)
        with bus:
            for key in keys:
                faces.add(*key)
                bus.notify('add', SelectionState.capture(faces, inst),
                           hits=1)
        assert [m.kind for m in bus.messages] == [MSG_SET]
        assert bus.messages[0].n_hits == 200
        assert len(bus.messages[0].state.faces) == 200
        assert list(faces) == keys

    def test_apply_box_is_one_message_at_large_n(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        keys = self._faces(80)
        result = apply_box(faces, inst, faces=keys)
        assert isinstance(result, BoxApply)
        assert result.changed is True
        assert result.message is not None
        assert result.message.kind == MSG_SET
        assert result.message.n_hits == 80
        assert len(result.after.faces) == 80
        assert list(faces) == keys

    def test_apply_box_on_a_shared_bus_still_flushes_once(self):
        """The window opens the bus for the drag-up; apply_box nests."""
        bus = SelectionCoalesce()
        faces = FaceSelection()
        inst = InstanceSelection()
        keys = self._faces(50)
        with bus:
            result = apply_box(faces, inst, faces=keys, bus=bus)
        assert result.changed
        assert result.message.n_hits == 50
        assert len(bus.messages) == 1
        assert bus.messages[0].kind == MSG_SET

    def test_an_empty_box_is_one_clear(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        faces.replace('a', 'One')
        result = apply_box(faces, inst)
        assert result.changed
        assert result.message.kind == MSG_CLEAR
        assert result.message.n_hits == 0
        assert result.after.empty
        assert len(faces) == 0

    def test_ctrl_empty_box_is_a_no_op(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        faces.replace('a', 'One')
        result = apply_box(faces, inst, add=True)
        assert result.changed is False
        assert result.message is None
        assert list(faces) == [('a', 'One')]

    def test_ctrl_box_unions_as_one_message(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        faces.replace('a', 'One')
        result = apply_box(
            faces, inst, faces=(('a', 'One'), ('b', 'Two')), add=True)
        assert result.message.kind == MSG_SET
        assert result.message.n_hits == 2
        assert list(faces) == [('a', 'One'), ('b', 'Two')]

    def test_instances_accept_index_name_rows(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        result = apply_box(
            faces, inst, instances=((0, 'arm'), (1, 'base')))
        assert result.message.n_hits == 2
        assert list(inst) == ['arm', 'base']
        assert list(faces) == []

    def test_a_large_box_is_one_chrome_undo_step(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        keys = self._faces(80)
        result = apply_box(faces, inst, faces=keys)
        stack = ChromeUndoStack()
        stack.push(
            'selection',
            undo=lambda: result.before.restore(faces, inst),
            redo=lambda: result.after.restore(faces, inst),
        )
        assert stack.kinds == ('selection',)
        assert stack.undo()
        assert len(faces) == 0
        assert stack.redo()
        assert list(faces) == keys

    def test_state_restore_writes_both_lists(self):
        faces = FaceSelection()
        inst = InstanceSelection()
        faces.replace_all((('a', 'One'),))
        inst.replace_all(('arm',))
        empty = SelectionState()
        assert empty.restore(faces, inst)
        assert len(faces) == 0
        assert len(inst) == 0
