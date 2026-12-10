"""
tests/test_part_undo_group.py
=============================
Part.undo_group: one labelled undo entry per block.

Every group is atomic. A nested exception that the outer block
catches rolls back only that nested group.

Plain tier. No OpenCASCADE. Existing undo tests are not modified.
"""

import copy

import pytest

from kenforma.part import FeatureNode, Part
from kenforma.units import UnitSystem, degree, inch, mm


_SQUARE = [
    (0 * inch, 0 * inch),
    (1 * inch, 0 * inch),
    (1 * inch, 1 * inch),
    (0 * inch, 1 * inch),
]

_HISTORY_EDIT = 'undo/redo inside an open undo_group'


def _picture(part) -> dict:
    """The fields a rollback must move together, or not at all."""
    registry = part._face_registry
    return {
        'features': tuple(
            (f.name, f.kind, f.suppressed) for f in part._features),
        'features_id': id(part._features),
        'registry_id': id(registry),
        'faces': tuple(sorted(
            face.identifier for face in registry.all_faces())),
        'aliases': tuple(sorted(part.aliases().items())),
        'colours': tuple(sorted(registry.colors().items())),
        'rollback_index': part.rollback_index,
        'datums': tuple(sorted(
            (letter, datum.face_id)
            for letter, datum in part.datums.items())),
        'undo_labels': part.undo_history,
        'redo_labels': part.redo_history,
        'undo_ids': tuple(id(snap) for snap in part._undo_stack),
        'redo_ids': tuple(id(snap) for snap in part._redo_stack),
        'undo_list_id': id(part._undo_stack),
        'redo_list_id': id(part._redo_stack),
    }


def _traceback_text(caught) -> str:
    """Source lines pytest recorded for ``caught``."""
    return '\n'.join(str(entry.statement) for entry in caught.traceback)


def _part():
    return Part(
        units=UnitSystem(length=inch, angle=degree),
        name='undo_group',
    )


def _add_sketch(part, name):
    """Register one sketch feature. Returns the live node."""
    @part.sketch(part.XY_plane, name=name)
    def profile(sk):
        sk.polyline(_SQUARE)
        return sk
    profile()
    return part.get_feature(name)


def _add_extrude(part, sketch_name, feature_name=None):
    """Sketch plus extrude. Omit ``feature_name`` to bump the Boss counter."""
    @part.sketch(part.XY_plane, name=sketch_name)
    def profile(sk):
        sk.polyline(_SQUARE)
        return sk
    if feature_name is None:
        return part.extrude(profile, depth=0.5 * inch)
    return part.extrude(profile, depth=0.5 * inch, name=feature_name)


def _tree(part):
    return tuple((f.name, f.kind, f.suppressed) for f in part._features)


def _content(part):
    """Logical history state. Stack ids are the snapshot objects themselves."""
    return (
        part.geometry_hash,
        _tree(part),
        dict(part._counters),
        part.undo_history,
        tuple(part._redo_labels),
        tuple(id(s) for s in part._undo_stack),
        tuple(id(s) for s in part._redo_stack),
        part.rollback_index,
    )


class TestUndoGroup:
    """Contract for Part.undo_group."""

    def test_group_is_one_undo_entry(self):
        part = _part()
        before = len(part._undo_stack)
        with part.undo_group('three'):
            _add_sketch(part, 'A')
            _add_sketch(part, 'B')
            _add_sketch(part, 'C')
        assert len(part._features) == 3
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == ('three',)
        assert part.undo() is True
        assert part._features == []
        assert len(part._undo_stack) == before

    def test_outside_group_each_mutation_is_its_own_entry(self):
        part = _part()
        _add_sketch(part, 'A')
        _add_sketch(part, 'B')
        _add_sketch(part, 'C')
        assert len(part._undo_stack) == 3
        assert part.undo_history == (None, None, None)
        assert part.undo() is True
        assert [f.name for f in part._features] == ['A', 'B']

    def test_nested_groups_fold_into_outer_label(self):
        part = _part()
        before = len(part._undo_stack)
        with part.undo_group('outer'):
            _add_sketch(part, 'A')
            with part.undo_group('inner'):
                _add_sketch(part, 'B')
                _add_sketch(part, 'C')
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == ('outer',)
        assert 'inner' not in part.undo_history
        assert [f.name for f in part._features] == ['A', 'B', 'C']
        assert part.undo() is True
        assert part.get_feature('A') is None
        assert part.get_feature('B') is None
        assert part.get_feature('C') is None

    def test_empty_group_pushes_nothing_and_keeps_redo(self):
        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        assert part.can_redo
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        history = part.undo_history
        redo_labels = tuple(part._redo_labels)
        with part.undo_group('empty'):
            pass
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.can_redo
        assert part.undo_history == history
        assert tuple(part._redo_labels) == redo_labels

    def test_exception_restores_entry_state_and_reraises(self):
        part = _part()
        _add_sketch(part, 'Keep')
        entry_hash = part.geometry_hash
        entry_tree = _tree(part)
        entry_counters = dict(part._counters)
        undo_ids = [id(s) for s in part._undo_stack]
        redo_ids = [id(s) for s in part._redo_stack]
        history = part.undo_history
        redo_labels = tuple(part._redo_labels)
        stored_lists = [snap['features'] for snap in part._undo_stack]
        err = RuntimeError('rollback')
        with pytest.raises(RuntimeError) as caught:
            with part.undo_group('doomed'):
                _add_sketch(part, 'Temp')
                _add_extrude(part, 'sk_boss')
                assert part.geometry_hash != entry_hash
                assert part._counters != entry_counters
                assert part.get_feature('Temp') is not None
                raise err
        assert caught.value is err
        assert 'raise err' in _traceback_text(caught)
        assert part.geometry_hash == entry_hash
        assert _tree(part) == entry_tree
        assert part._counters == entry_counters
        assert [id(s) for s in part._undo_stack] == undo_ids
        assert [id(s) for s in part._redo_stack] == redo_ids
        assert part.undo_history == history
        assert tuple(part._redo_labels) == redo_labels
        assert part.get_feature('Temp') is None
        assert part.get_feature('Keep') is not None
        # Rollback adopted a private feature list, not a stack entry's.
        assert all(
            part._features is not snap['features']
            for snap in part._undo_stack + part._redo_stack
        )
        assert part._undo_stack[0]['features'] is stored_lists[0]
        names_in_entry = [f.name for f in stored_lists[0]]
        _add_sketch(part, 'After')
        assert [f.name for f in stored_lists[0]] == names_in_entry
        assert part._features is not stored_lists[0]

    def test_redo_cleared_only_when_nonempty_group_commits(self):
        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        redo_len = len(part._redo_stack)
        with part.undo_group('empty'):
            pass
        assert len(part._redo_stack) == redo_len
        assert part.can_redo

        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        err = RuntimeError('no')
        with pytest.raises(RuntimeError) as caught:
            with part.undo_group('fails'):
                _add_sketch(part, 'B')
                raise err
        assert caught.value is err
        assert part.can_redo
        assert len(part._redo_stack) == 1
        assert part.get_feature('B') is None

        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        assert part.can_redo
        with part.undo_group('ok'):
            _add_sketch(part, 'B')
        assert part.can_redo is False
        assert part._redo_stack == []
        assert part._redo_labels == []
        assert part.undo_history[-1] == 'ok'

    def test_undo_then_redo_round_trip(self):
        part = _part()
        _add_sketch(part, 'Base')
        before = part.geometry_hash
        with part.undo_group('boss'):
            _add_sketch(part, 'A')
            _add_sketch(part, 'B')
        after = part.geometry_hash
        assert after != before
        assert len(part._undo_stack) == 2
        assert part.undo() is True
        assert part.geometry_hash == before
        assert part.get_feature('A') is None
        assert part.get_feature('B') is None
        assert part.get_feature('Base') is not None
        assert part.redo() is True
        assert part.geometry_hash == after
        assert part.get_feature('A') is not None
        assert part.get_feature('B') is not None
        assert part.undo_history[-1] == 'boss'

    def test_label_in_undo_history_survives_undo_redo(self):
        part = _part()
        _add_sketch(part, 'Base')
        assert part.undo_history == (None,)
        with part.undo_group('drill'):
            _add_sketch(part, 'Hole')
        assert part.undo_history == (None, 'drill')
        assert part.undo() is True
        assert part.undo_history == (None,)
        assert part.redo() is True
        assert part.undo_history == (None, 'drill')
        with pytest.raises(AttributeError):
            part.undo_history = ('nope',)

        twin = _part()
        _add_sketch(twin, 'Base')
        _add_sketch(twin, 'Hole')
        assert part.geometry_hash == twin.geometry_hash
        from kenforma.geometry import (
            feature_geometry_hash,
            geometry_hash_components,
        )
        assert geometry_hash_components(part) == geometry_hash_components(twin)
        for node in part._features:
            other = twin.get_feature(node.name)
            assert feature_geometry_hash(node, part) == (
                feature_geometry_hash(other, twin)
            )
        for snap in part._undo_stack + part._redo_stack:
            assert 'label' not in snap
            assert 'undo_label' not in snap

    def test_base_exception_rolls_back_and_reraises(self):
        """An escaping BaseException is the same rollback as Exception.

        Depth must return to zero so a later mutation is not stuck
        inside a group that never closed.
        """
        class _Boom(BaseException):
            pass

        part = _part()
        _add_sketch(part, 'Keep')
        entry = _content(part)
        err = _Boom('stop')
        with pytest.raises(_Boom) as caught:
            with part.undo_group('g'):
                _add_sketch(part, 'Temp')
                raise err
        assert caught.value is err
        assert _content(part) == entry
        assert part._undo_group_depth == 0
        assert part.get_feature('Temp') is None
        _add_sketch(part, 'After')
        assert len(part._undo_stack) == len(entry[5]) + 1
        assert part.undo_history[-1] is None

    def test_inner_exception_rolls_back_the_whole_outer_group(self):
        part = _part()
        _add_sketch(part, 'Keep')
        entry_hash = part.geometry_hash
        entry_tree = _tree(part)
        undo_ids = [id(s) for s in part._undo_stack]
        err = ValueError('inner')
        with pytest.raises(ValueError) as caught:
            with part.undo_group('outer'):
                _add_sketch(part, 'Gone')
                with part.undo_group('inner'):
                    _add_sketch(part, 'AlsoGone')
                    raise err
        assert caught.value is err
        assert part.geometry_hash == entry_hash
        assert _tree(part) == entry_tree
        assert [id(s) for s in part._undo_stack] == undo_ids
        assert part.get_feature('Gone') is None
        assert part.get_feature('AlsoGone') is None
        assert part.undo_history == (None,)

    def test_s2_caught_inner_rolls_inner_edit_back(self):
        """A caught inner exception rolls that group back.

        The outer edit A survives, the inner edit B does not, and the
        outer group still commits one entry under the outer label.
        """
        part = _part()
        before = len(part._undo_stack)
        with part.undo_group('outer'):
            _add_sketch(part, 'A')
            try:
                with part.undo_group('inner'):
                    _add_sketch(part, 'B')
                    raise ValueError('inner')
            except ValueError as exc:
                assert str(exc) == 'inner'
                assert part.get_feature('B') is None
                assert part.get_feature('A') is not None
            _add_sketch(part, 'C')
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == ('outer',)
        assert 'inner' not in part.undo_history
        assert [f.name for f in part._features] == ['A', 'C']
        assert part.undo() is True
        assert part._features == []

    def test_two_suppresses_undo_as_one(self):
        """U5 #2626 item 12: two suppress calls, one undo."""
        part = _part()
        _add_sketch(part, 'N1')
        _add_sketch(part, 'N2')
        n1 = part.get_feature('N1')
        n2 = part.get_feature('N2')
        before = len(part._undo_stack)
        with part.undo_group('x'):
            part.suppress(n1)
            part.suppress(n2)
        assert len(part._undo_stack) == before + 1
        assert part.undo_history[-1] == 'x'
        assert part.get_feature('N1').suppressed is True
        assert part.get_feature('N2').suppressed is True
        assert part.undo() is True
        assert part.get_feature('N1').suppressed is False
        assert part.get_feature('N2').suppressed is False
        assert len(part._undo_stack) == before

    def test_undo_and_redo_inside_open_group_raise(self):
        part = _part()
        with part.undo_group('g'):
            with pytest.raises(RuntimeError) as caught:
                part.undo()
            assert str(caught.value) == _HISTORY_EDIT
            with pytest.raises(RuntimeError) as caught:
                part.redo()
            assert str(caught.value) == _HISTORY_EDIT
        assert part.undo_history == ()
        assert part.can_undo is False
        assert part.can_redo is False

        part = _part()
        _add_sketch(part, 'Base')
        assert part.undo() is True
        assert part.can_redo
        with part.undo_group('g'):
            _add_sketch(part, 'In')
            features_id = id(part._features)
            undo_id = id(part._undo_stack)
            redo_id = id(part._redo_stack)
            view = _content(part)
            with pytest.raises(RuntimeError) as caught:
                part.undo()
            assert str(caught.value) == _HISTORY_EDIT
            assert _content(part) == view
            assert id(part._features) == features_id
            assert id(part._undo_stack) == undo_id
            assert id(part._redo_stack) == redo_id
            with pytest.raises(RuntimeError) as caught:
                part.redo()
            assert str(caught.value) == _HISTORY_EDIT
            assert _content(part) == view
            assert id(part._features) == features_id
        assert part.get_feature('In') is not None
        assert part.can_redo is False
        assert part.undo_history[-1] == 'g'

        part = _part()
        _add_sketch(part, 'Base')
        entry = _content(part)
        with pytest.raises(RuntimeError) as caught:
            with part.undo_group('g'):
                _add_sketch(part, 'In')
                part.undo()
        assert str(caught.value) == _HISTORY_EDIT
        assert _content(part) == entry
        assert part.get_feature('In') is None
        assert part.get_feature('Base') is not None

    def test_labels_stay_aligned_when_stack_trims(self):
        part = _part()
        part._UNDO_MAX_DEPTH = 2
        with part.undo_group('A'):
            _add_sketch(part, 'A')
        with part.undo_group('B'):
            _add_sketch(part, 'B')
        with part.undo_group('C'):
            _add_sketch(part, 'C')
        assert part.undo_history == ('B', 'C')
        assert len(part._undo_labels) == len(part._undo_stack)
        assert part.undo() is True
        assert part.undo_history == ('B',)
        assert len(part._redo_labels) == len(part._redo_stack)
        assert part.redo() is True
        assert part.undo_history == ('B', 'C')
        assert len(part._undo_labels) == len(part._undo_stack)
        assert len(part._redo_labels) == len(part._redo_stack)

    def test_rollback_copy_is_not_a_stack_entry(self):
        """Exception rollback must not adopt a feature list the stack owns.

        ``_restore_state`` takes ``snapshot['features']`` as the live
        list. The copy used on the exception path is therefore not an
        object stored on either stack.
        """
        part = _part()
        _add_sketch(part, 'Keep')
        stack_lists = {id(snap['features']) for snap in part._undo_stack}
        with pytest.raises(RuntimeError):
            with part.undo_group('g'):
                _add_sketch(part, 'Temp')
                raise RuntimeError('x')
        assert id(part._features) not in stack_lists
        with part.undo_group('ok'):
            _add_sketch(part, 'More')
        assert part._features is not part._undo_stack[-1]['features']

    def test_s1_outermost_group_snapshots_once(self, monkeypatch):
        """One ``_snapshot_state`` per group entry, including an abort.

        A nested group takes its own snapshot. The outer entry is not
        copied a second time.
        """
        part = _part()
        calls = {'n': 0}
        real = part._snapshot_state

        def counting():
            calls['n'] += 1
            return real()

        monkeypatch.setattr(part, '_snapshot_state', counting)

        with part.undo_group('once'):
            assert calls['n'] == 1
            _add_sketch(part, 'A')
            _add_sketch(part, 'B')
            assert calls['n'] == 1
        assert calls['n'] == 1

        calls['n'] = 0
        with pytest.raises(RuntimeError):
            with part.undo_group('abort'):
                assert calls['n'] == 1
                _add_sketch(part, 'Temp')
                raise RuntimeError('x')
        assert calls['n'] == 1

        calls['n'] = 0
        with part.undo_group('outer'):
            assert calls['n'] == 1
            with part.undo_group('inner'):
                assert calls['n'] == 2
                _add_sketch(part, 'C')
            assert calls['n'] == 2
        assert calls['n'] == 2

    def test_s3_failed_rollback_is_all_or_nothing(self, monkeypatch):
        """A validator that raises does not leave a mixed part.

        The caller sees a new RuntimeError chained to the original.
        Depth is 0. The documented end state is the pre-abort
        picture: features, registry, stacks, labels, rollback,
        aliases and datums match that picture, not the entry one.
        """
        part = _part()
        _add_sketch(part, 'Keep')
        entry = _picture(part)
        from kenforma.geometry import datum as datum_mod
        real_validate = datum_mod.validate_datum_table

        def boom(subject):
            if subject.__class__.__name__ == '_RestoreCandidate':
                raise RuntimeError('validator broke')
            return real_validate(subject)

        monkeypatch.setattr(datum_mod, 'validate_datum_table', boom)
        err = ValueError('original')
        pre = {}
        with pytest.raises(RuntimeError) as caught:
            with part.undo_group('g'):
                _add_sketch(part, 'Temp')
                pre.update(_picture(part))
                assert pre != entry
                raise err
        assert type(caught.value) is RuntimeError
        assert str(caught.value) == (
            "undo_group rollback failed: RuntimeError('validator broke')"
        )
        assert caught.value.__cause__ is err
        assert part._undo_group_depth == 0
        assert part.in_undo_group is False
        assert part._undo_group_tokens == []
        assert part._undo_group_savepoints == []
        after = _picture(part)
        assert after == pre
        assert after != entry

    def test_s3_normal_abort_reraises_original(self):
        """A rollback that succeeds re-raises the original object."""
        part = _part()
        _add_sketch(part, 'Keep')
        err = RuntimeError('rollback')
        with pytest.raises(RuntimeError) as caught:
            with part.undo_group('doomed'):
                _add_sketch(part, 'Temp')
                raise err
        assert caught.value is err
        assert caught.value.__cause__ is None
        assert 'raise err' in _traceback_text(caught)
        assert part._undo_group_depth == 0
        assert part.get_feature('Temp') is None
        assert part.get_feature('Keep') is not None

    def test_s4_can_undo_false_inside_group(self):
        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        assert part.can_redo is True
        assert part.in_undo_group is False
        with part.undo_group('g'):
            assert part.in_undo_group is True
            assert part.can_undo is False
            assert part.can_redo is False
            _add_sketch(part, 'B')
            assert part.can_undo is False
            assert part.can_redo is False
            with pytest.raises(RuntimeError, match=_HISTORY_EDIT):
                part.undo()
            with pytest.raises(RuntimeError, match=_HISTORY_EDIT):
                part.redo()
        assert part.in_undo_group is False
        assert part.can_undo is True
        assert part.can_redo is False
        with pytest.raises(AttributeError):
            part.in_undo_group = False

    def test_s5_clone_inside_group_records_undo(self):
        part = _part()
        _add_sketch(part, 'Base')
        with part.undo_group('open'):
            _add_sketch(part, 'InGroup')
            clone = part.independent_copy()
            assert part.in_undo_group is True
            assert clone.in_undo_group is False
            assert clone._undo_group_depth == 0
            assert clone._undo_group_label is None
            assert clone._undo_group_dirty is False
            assert clone._undo_group_tokens == []
            assert clone._undo_group_savepoints == []
            assert clone.undo() is True
            assert part.get_feature('InGroup') is not None
            before = len(clone._undo_stack)
            _add_sketch(clone, 'CloneSketch')
            assert len(clone._undo_stack) == before + 1
            assert clone.undo_history[-1] is None
            assert clone.get_feature('CloneSketch') is not None

            copied = part.__deepcopy__({})
            assert copied._undo_group_depth == 0
            assert copied._undo_group_label is None
            assert copied._undo_group_dirty is False
            assert copied._undo_group_tokens == []
            assert copied._undo_group_savepoints == []
            assert copied.undo() is True
        assert part.in_undo_group is False
        assert part.get_feature('InGroup') is not None

    def test_s6_exit_out_of_order(self):
        part = _part()
        _add_sketch(part, 'Keep')
        outer = part.undo_group('outer')
        inner = part.undo_group('inner')
        outer.__enter__()
        inner.__enter__()
        _add_sketch(part, 'During')
        names = [f.name for f in part._features]
        undo_len = len(part._undo_stack)
        with pytest.raises(RuntimeError, match='undo_group exited out of order'):
            outer.__exit__(None, None, None)
        assert part._undo_group_depth == 2
        assert part.in_undo_group is True
        assert [f.name for f in part._features] == names
        assert len(part._undo_stack) == undo_len
        assert part.get_feature('During') is not None
        inner.__exit__(None, None, None)
        assert part._undo_group_depth == 1
        assert part.get_feature('During') is not None
        outer.__exit__(None, None, None)
        assert part._undo_group_depth == 0
        assert part.in_undo_group is False
        assert part.undo_history == (None, 'outer')
        assert [f.name for f in part._features] == ['Keep', 'During']
        assert part.undo() is True
        assert part.get_feature('During') is None
        assert part.get_feature('Keep') is not None

    def test_label_must_be_nonempty_str(self):
        part = _part()
        _add_sketch(part, 'Keep')
        undo_len = len(part._undo_stack)
        with pytest.raises(TypeError):
            with part.undo_group(None):
                pass
        with pytest.raises(TypeError):
            with part.undo_group(1):
                pass
        with pytest.raises(ValueError):
            with part.undo_group(''):
                pass
        assert part._undo_group_depth == 0
        assert part.undo_history == (None,)
        assert len(part._undo_stack) == undo_len
        assert part.get_feature('Keep') is not None

    def test_redo_history_mirrors_undone_labels(self):
        part = _part()
        _add_sketch(part, 'A')
        with part.undo_group('drill'):
            _add_sketch(part, 'B')
        assert part.undo_history == (None, 'drill')
        assert part.redo_history == ()
        assert part.undo() is True
        assert part.undo_history == (None,)
        assert part.redo_history == ('drill',)
        assert part.undo() is True
        assert part.undo_history == ()
        assert part.redo_history == ('drill', None)
        assert part.redo() is True
        assert part.undo_history == (None,)
        assert part.redo_history == ('drill',)
        assert part.redo() is True
        assert part.undo_history == (None, 'drill')
        assert part.redo_history == ()
        with pytest.raises(AttributeError):
            part.redo_history = ('nope',)
        for snap in part._undo_stack + part._redo_stack:
            assert 'label' not in snap
            assert 'undo_label' not in snap

    def test_s7_stale_feature_handle_refused(self):
        part = _part()
        stale = _add_sketch(part, 'Keep')
        undo_len = len(part._undo_stack)
        with pytest.raises(RuntimeError):
            with part.undo_group('g'):
                _add_sketch(part, 'Temp')
                raise RuntimeError('abort')
        assert len(part._undo_stack) == undo_len
        assert part.get_feature('Temp') is None
        with pytest.raises(
            ValueError,
            match='feature handle is stale; re-resolve it by name '
                  'after undo or rollback',
        ):
            part.suppress(stale)
        assert len(part._undo_stack) == undo_len
        assert stale.suppressed is False
        resolved = part.get_feature('Keep')
        assert resolved is not None
        assert resolved is not stale
        assert resolved.suppressed is False
        with pytest.raises(ValueError, match='feature handle is stale'):
            part.unsuppress(stale)
        assert len(part._undo_stack) == undo_len
        part.suppress(resolved)
        assert resolved.suppressed is True
        assert len(part._undo_stack) == undo_len + 1

    def test_aborted_group_restores_aliases_colours_datums_and_rollback(self):
        part = _part()
        _add_extrude(part, 'sk_box', 'Box')
        _add_extrude(part, 'sk_lid', 'Lid')
        part.rename_face('Box.top', 'mounting')
        part.named_face('Box.top').set_color((0.1, 0.2, 0.3))
        part.named_face('Box.top').as_datum('A')
        aliases = part.aliases()
        colours = part._face_registry.colors()
        datum_faces = {
            letter: datum.face_id for letter, datum in part.datums.items()
        }
        assert part.rollback_index is None
        assert aliases == {'mounting': 'Box.top'}
        assert colours['Box.top'] == (0.1, 0.2, 0.3)
        assert datum_faces == {'A': 'Box.top'}

        with pytest.raises(RuntimeError):
            with part.undo_group('edit'):
                part.rollback_to('Box')
                assert part.rollback_index is not None
                part.clear_datum('A')
                part.named_face('Box.bottom').as_datum('B')
                part.rename_face('Box.top', 'moved')
                part.named_face('Box.top').set_color((0.9, 0.8, 0.7))
                assert part.aliases() == {'moved': 'Box.top'}
                assert 'A' not in part.datums
                assert part.datums['B'].face_id == 'Box.bottom'
                assert part._face_registry.colors()['Box.top'] == (
                    0.9, 0.8, 0.7,
                )
                raise RuntimeError('abort')

        assert part.rollback_index is None
        assert part.aliases() == aliases
        assert part._face_registry.colors() == colours
        assert {
            letter: datum.face_id for letter, datum in part.datums.items()
        } == datum_faces
        assert part.get_feature('Lid') is not None
        assert part.get_feature('Box') is not None

    def test_ka_caught_failed_mutator_in_group_pushes_nothing_and_keeps_redo(self):
        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        assert part.can_redo
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        history = part.undo_history
        redo = part.redo_history
        tree = _tree(part)
        with part.undo_group('miss'):
            with pytest.raises(ValueError, match="Feature name 'nope' was not found"):
                part.rollback_to('nope')
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo
        assert _tree(part) == tree
        assert part.rollback_index is None
        assert part.in_undo_group is False

    def test_ka_rollback_to_bad_name_ungrouped_pushes_nothing(self):
        part = _part()
        _add_sketch(part, 'A')
        assert part.undo() is True
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        history = part.undo_history
        redo = part.redo_history
        with pytest.raises(ValueError, match="Feature name 'nope' was not found"):
            part.rollback_to('nope')
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.rollback_index is None
        assert part.can_redo

    def test_kb_rename_face_only_group_pushes_one_entry_and_undo_restores_aliases(self):
        part = _part()
        _add_extrude(part, 'sk_box', 'Box')
        before = len(part._undo_stack)
        assert part.aliases() == {}
        with part.undo_group('alias'):
            part.rename_face('Box.top', 'mounting')
        assert part.aliases() == {'mounting': 'Box.top'}
        assert len(part._undo_stack) == before + 1
        assert part.undo_history[-1] == 'alias'
        assert part.undo() is True
        assert part.aliases() == {}
        assert len(part._undo_stack) == before
        # Ungrouped rename_face still does not record its own entry.
        part.rename_face('Box.top', 'later')
        assert part.aliases() == {'later': 'Box.top'}
        assert len(part._undo_stack) == before

    def test_b1_group_exit_hash_calls_are_linear(self, monkeypatch):
        """An empty exit hashes each feature once per list.

        ``feature_geometry_hash(node, view)`` used to re-walk the
        list, so ``_feature_digest`` ran about 2·n² times. Both
        counters have to stay within a constant times n.
        """
        import kenforma.geometry.hashing as hashing

        calls = {'hash': 0, 'digest': 0}
        real_hash = hashing.feature_geometry_hash
        real_digest = hashing._feature_digest

        def counted_hash(node, part=None, *, resolved=None):
            calls['hash'] += 1
            return real_hash(node, part, resolved=resolved)

        def counted_digest(node, resolved):
            calls['digest'] += 1
            return real_digest(node, resolved)

        monkeypatch.setattr(hashing, 'feature_geometry_hash', counted_hash)
        monkeypatch.setattr(hashing, '_feature_digest', counted_digest)
        for n in (10, 100, 400):
            calls['hash'] = 0
            calls['digest'] = 0
            part = _part()
            for i in range(n):
                node = FeatureNode(
                    name=f'F{i}',
                    kind='extrude',
                    params={'depth_si': float(i)},
                )
                part._features.append(node)
                part._feature_index[node.name] = node
            with part.undo_group('empty'):
                pass
            # Two lists, one call each. 4·n rejects the n² re-walk.
            assert calls['hash'] <= 4 * n, (n, calls['hash'])
            assert calls['digest'] <= 4 * n, (n, calls['digest'])
            assert calls['hash'] == 2 * n
            assert part.undo_history == ()

        # A new feature fails the cheap compare, so the hash is skipped.
        calls['hash'] = 0
        calls['digest'] = 0
        part = _part()
        with part.undo_group('add'):
            _add_sketch(part, 'A')
        assert calls['hash'] == 0
        assert calls['digest'] == 0

    def test_s8_caught_failing_extrude_keeps_history(self):
        part = _part()
        sketch = _add_sketch(part, 'profile')
        _add_sketch(part, 'Other')
        assert part.undo() is True
        assert part.can_redo
        history = part.undo_history
        redo = part.redo_history
        sk = sketch.params['sketch']
        with part.undo_group('boss'):
            with pytest.raises(TypeError):
                part.extrude(sk, depth=1.0)
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo
        assert part.get_feature('Boss1') is None
        assert part._counters.get('Boss') == 1

    def test_kb1_curve_points_empty_group_and_unsuppress(self):
        """A curve_points sketch must not make the exit check raise.

        An empty group pushes nothing. Unsuppress pushes one entry
        and undo puts the feature back to suppressed.
        """
        import numpy as np

        part = _part()

        @part.sketch(part.XY_plane, name='cv')
        def cv(sk):
            sk.curve_points(
                np.array([[0, 0], [1, 0], [1, 1], [0, 1]]) * inch,
                closed=True,
            )
            return sk

        cv()
        keep = _add_sketch(part, 'A')
        part.suppress(keep)
        _add_sketch(part, 'Later')
        assert part.undo() is True
        assert part.can_redo
        history = part.undo_history
        redo = part.redo_history
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        with part.undo_group('empty'):
            pass
        assert part.in_undo_group is False
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo

        live = part.get_feature('A')
        assert live is not None and live.suppressed is True
        with part.undo_group('show'):
            part.unsuppress(live)
        assert live.suppressed is False
        assert len(part._undo_stack) == undo_len + 1
        assert part.undo_history == history + ('show',)
        assert part.redo_history == ()
        assert part.undo() is True
        restored = part.get_feature('A')
        assert restored is not None
        assert restored.suppressed is True
        assert part.get_feature('cv') is not None

    def test_kb2_caught_failing_revolve_keeps_redo(self):
        part = _part()
        sketch = _add_sketch(part, 'profile')
        _add_sketch(part, 'Other')
        assert part.undo() is True
        assert part.can_redo
        history = part.undo_history
        redo = part.redo_history
        sk = sketch.params['sketch']
        with part.undo_group('rev'):
            with pytest.raises(TypeError):
                part.revolve(sk, angle=90)
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo
        assert part.get_feature('Revolve1') is None
        assert part._counters.get('Revolve') == 1

    def test_s11_curve_explicit_length_range_empty_and_noop(self):
        """An explicit curve whose x range carries length units.

        Empty and no-op groups push nothing and keep redo. The
        range used to raise inside the digest, and the S9 fallback
        then committed every exit.
        """
        part = _part()

        def y(x):
            return 0.0

        @part.sketch(part.XY_plane, name='cv')
        def cv(sk):
            sk.curve_explicit(y, x=(0 * inch, 2 * inch))
            return sk

        cv()
        keep = _add_sketch(part, 'Keep')
        part.suppress(keep)
        _add_sketch(part, 'Later')
        assert part.undo() is True
        assert part.can_redo
        history = part.undo_history
        redo = part.redo_history
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        with part.undo_group('empty'):
            pass
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo

        live = part.get_feature('Keep')
        assert live is not None and live.suppressed is True
        with part.undo_group('noop'):
            part.suppress(live)
        assert live.suppressed is True
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo

    def test_s11_curve_explicit_bare_float_follows_part_unit(self):
        """A bare x float is the part's length unit, then millimetres.

        On an inch part ``(0*inch, 2*inch)`` matches ``(0.0, 2.0)``
        and differs from ``(0.0, 50.8)``. On a millimetre part
        ``(0*inch, 2*inch)`` matches ``(0.0, 50.8)``. A grouped
        change between the unequal pair pushes one entry, and undo
        restores the range.
        """
        def y(x):
            return 0.0

        def _line(part, x):
            @part.sketch(part.XY_plane, name='cv')
            def cv(sk):
                sk.curve_explicit(y, x=x, name='E')
                return sk
            cv()
            curve = part.get_feature('cv').params['sketch']._curves['E']
            return Part._curve_entity_line(curve, where='curve range')

        inch_qty = _line(_part(), (0 * inch, 2 * inch))
        inch_two = _line(_part(), (0.0, 2.0))
        inch_fifty = _line(_part(), (0.0, 50.8))
        assert inch_qty == inch_two
        assert inch_qty != inch_fifty

        def _mm_part():
            return Part(
                units=UnitSystem(length=mm, angle=degree),
                name='undo_group_mm',
            )

        assert _line(_mm_part(), (0 * inch, 2 * inch)) == _line(
            _mm_part(), (0.0, 50.8))

        part = _part()

        @part.sketch(part.XY_plane, name='cv')
        def cv(sk):
            sk.curve_explicit(y, x=(0 * inch, 2 * inch), name='E')
            return sk
        cv()
        before = len(part._undo_stack)
        history = part.undo_history
        curve = part.get_feature('cv').params['sketch']._curves['E']
        with part.undo_group('range'):
            curve._x_range = (0.0, 50.8)
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == history + ('range',)
        assert part.undo() is True
        restored = part.get_feature('cv').params['sketch']._curves['E']
        assert restored._x_range == (0 * inch, 2 * inch)

    def test_n12_same_qualname_lambdas_differ_and_swap_undoes(self):
        """Two lambdas from one scope are different undo digests.

        A grouped swap of the callable pushes one entry, and undo
        puts the original function object back.
        """
        def pair():
            return (lambda x: 0.1 * x), (lambda x: 0.9 * x)

        lo, hi = pair()
        assert lo.__qualname__ == hi.__qualname__

        def make(k):
            return lambda x: k * x

        closed_lo, closed_hi = make(0.1), make(0.9)
        assert closed_lo.__qualname__ == closed_hi.__qualname__

        def _line(fn):
            part = _part()

            @part.sketch(part.XY_plane, name='cv')
            def cv(sk):
                sk.curve_explicit(fn, x=(0 * inch, 2 * inch), name='E')
                return sk
            cv()
            curve = part.get_feature('cv').params['sketch']._curves['E']
            return Part._curve_entity_line(curve, where='curve')

        assert _line(lo) != _line(hi)
        assert _line(closed_lo) != _line(closed_hi)

        part = _part()

        @part.sketch(part.XY_plane, name='cv')
        def cv(sk):
            sk.curve_explicit(lo, x=(0 * inch, 2 * inch), name='E')
            return sk
        cv()
        before = len(part._undo_stack)
        history = part.undo_history
        curve = part.get_feature('cv').params['sketch']._curves['E']
        with part.undo_group('swap'):
            curve._f_func = hi
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == history + ('swap',)
        assert part.undo() is True
        restored = part.get_feature('cv').params['sketch']._curves['E']
        assert restored._f_func is lo

    def test_s9_hash_error_pushes_the_entry(self, monkeypatch):
        import kenforma.geometry.hashing as hashing

        part = _part()
        _add_sketch(part, 'A')
        before = len(part._undo_stack)
        history = part.undo_history

        def boom(node, part=None, *, resolved=None):
            raise hashing.GeometryHashError('unhashable')

        monkeypatch.setattr(hashing, 'feature_geometry_hash', boom)
        with part.undo_group('kept'):
            pass
        assert part.in_undo_group is False
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == history + ('kept',)
        assert part.get_feature('A') is not None

    def test_n7_failed_undo_prepare_leaves_stacks(self, monkeypatch):
        part = _part()
        _add_sketch(part, 'A')
        _add_sketch(part, 'B')
        assert part.undo() is True
        history = part.undo_history
        redo = part.redo_history
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        names = [f.name for f in part._features]

        def boom(self, snapshot):
            raise RuntimeError('prepare broke')

        monkeypatch.setattr(Part, '_prepare_restored_state', boom)
        with pytest.raises(RuntimeError, match='prepare broke'):
            part.undo()
        assert part.undo_history == history
        assert part.redo_history == redo
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert [f.name for f in part._features] == names
        with pytest.raises(RuntimeError, match='prepare broke'):
            part.redo()
        assert part.undo_history == history
        assert part.redo_history == redo
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert [f.name for f in part._features] == names

    def test_n8_failed_outer_rollback_has_no_undo_entry(self, monkeypatch):
        part = _part()
        _add_sketch(part, 'Keep')
        history = part.undo_history
        from kenforma.geometry import datum as datum_mod
        real_validate = datum_mod.validate_datum_table

        def boom(subject):
            if subject.__class__.__name__ == '_RestoreCandidate':
                raise RuntimeError('validator broke')
            return real_validate(subject)

        monkeypatch.setattr(datum_mod, 'validate_datum_table', boom)
        with pytest.raises(RuntimeError):
            with part.undo_group('g'):
                _add_sketch(part, 'Temp')
                raise ValueError('original')
        assert [f.name for f in part._features] == ['Keep', 'Temp']
        assert part.undo_history == history
        stacked = [
            [f.name for f in snap['features']] for snap in part._undo_stack
        ]
        assert ['Keep'] not in stacked

    def test_n9_deepcopy_skips_open_group_savepoints(self, monkeypatch):
        part = _part()
        _add_sketch(part, 'A')
        group = part.undo_group('open')
        group.__enter__()
        try:
            assert part._undo_group_savepoints
            real = copy.deepcopy

            def spy(obj, memo=None):
                if obj is part._undo_group_savepoints:
                    raise AssertionError('savepoints were copied')
                if memo is None:
                    return real(obj)
                return real(obj, memo)

            monkeypatch.setattr(copy, 'deepcopy', spy)
            clone = copy.deepcopy(part)
            assert clone.in_undo_group is False
            assert clone._undo_group_depth == 0
            assert clone._undo_group_savepoints == []
            assert clone._undo_group_tokens == []
            assert clone.undo_history == part.undo_history
            assert [f.name for f in clone._features] == ['A']
        finally:
            group.__exit__(None, None, None)

    def test_n10_out_of_order_exit_leaves_undo_unusable(self):
        part = _part()
        _add_sketch(part, 'A')
        outer = part.undo_group('outer')
        inner = part.undo_group('inner')
        outer.__enter__()
        inner.__enter__()
        with pytest.raises(RuntimeError, match='undo_group exited out of order'):
            outer.__exit__(None, None, None)
        assert part.in_undo_group is True
        assert part.can_undo is False
        assert part.can_redo is False
        with pytest.raises(RuntimeError, match=_HISTORY_EDIT):
            part.undo()
        assert part._undo_group_depth == 2
        inner.__exit__(None, None, None)
        outer.__exit__(None, None, None)
        assert part.in_undo_group is False
        assert part.can_undo is True

    def test_n11_noop_suppress_pushes_nothing_and_keeps_redo(self):
        part = _part()
        keep = _add_sketch(part, 'Keep')
        part.suppress(keep)
        _add_sketch(part, 'Later')
        assert part.undo() is True
        keep = part.get_feature('Keep')
        assert keep is not None
        assert keep.suppressed is True
        assert part.can_redo
        history = part.undo_history
        redo = part.redo_history
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        with part.undo_group('noop'):
            part.suppress(keep)
        assert keep.suppressed is True
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.undo_history == history
        assert part.redo_history == redo
        assert part.can_redo

    def test_n11_parameter_only_change_pushes_one_entry(self):
        part = _part()
        boss = _add_extrude(part, 'sk', 'Box')
        before = len(part._undo_stack)
        history = part.undo_history
        identity = [
            (f.name, f.kind, f.suppressed) for f in part._features
        ]
        depth = boss.params['depth_si']
        with part.undo_group('depth'):
            boss.params['depth_si'] = depth + 0.01
        assert [
            (f.name, f.kind, f.suppressed) for f in part._features
        ] == identity
        assert len(part._undo_stack) == before + 1
        assert part.undo_history == history + ('depth',)
        assert part.undo() is True
        restored = part.get_feature('Box')
        assert restored is not None
        assert restored.params['depth_si'] == depth
