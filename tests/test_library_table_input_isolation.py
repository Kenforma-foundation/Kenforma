"""Inbound library-feature table rows must detach from caller containers.

``apply_library_feature_table`` used to shallow-copy each insert record
and push undo before converting every row. Nested ``names`` lists then
aliased the caller's input, and a later-row ``dict()`` failure consumed
undo/redo even though the assignment never completed.
"""

from __future__ import annotations

import pytest

from kenforma.part import Material, Part
from kenforma.part._library import LIBRARY_FEATURE_FORMAT
from kenforma.units import UnitSystem, degree, mm


def _part(name='host'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _record(path, at, names, **extra):
    row = {'path': path, 'at': at, 'names': names}
    row.update(extra)
    return row


def _table(*records):
    return {
        'version': LIBRARY_FEATURE_FORMAT,
        'inserts': list(records),
    }


class _Uncopyable:
    """Accepted by ``dict()``; ``copy.deepcopy`` raises."""

    def __deepcopy__(self, memo):
        raise RuntimeError('uncopyable')


class TestInboundNamesDetach:
    def test_mutating_caller_names_does_not_change_stored_rows(self):
        part = _part()
        names_a = ['Boss', 'Cut']
        names_b = ['Rib']
        row_a = _record('a.kenforma', 'Pad.top', names_a)
        row_b = _record('b.kenforma', 'Pad.side_0', names_b)
        payload = _table(row_a, row_b)

        expected_a = ['Boss', 'Cut']
        expected_b = ['Rib']
        assert names_a == expected_a
        assert names_b == expected_b
        assert row_a['at'] == 'Pad.top'
        part.apply_library_feature_table(payload)
        stored = part.library_feature_table()
        assert stored['version'] == LIBRARY_FEATURE_FORMAT
        assert stored['inserts'][0]['names'] == expected_a
        assert stored['inserts'][0]['path'] == 'a.kenforma'
        assert stored['inserts'][0]['at'] == 'Pad.top'
        assert stored['inserts'][1]['names'] == expected_b
        assert stored['inserts'][1]['path'] == 'b.kenforma'
        assert stored['inserts'][1]['at'] == 'Pad.side_0'
        assert names_a is not part._library_inserts[0]['names']
        assert names_b is not part._library_inserts[1]['names']
        assert row_a is not part._library_inserts[0]

        names_a.append('MUTATED')
        names_b.append('OTHER')
        row_a['at'] = 'mutated-face'
        row_a['names'] = ['replaced']
        stored_after = part.library_feature_table()
        assert stored_after['inserts'][0]['names'] == expected_a
        assert stored_after['inserts'][0]['at'] == 'Pad.top'
        assert stored_after['inserts'][1]['names'] == expected_b
        assert stored_after['inserts'][1]['at'] == 'Pad.side_0'


class TestOutboundAndHistoryCopies:
    def test_outbound_undo_redo_and_snapshot_keep_detached_names(self):
        part = _part('iso')
        names_a = ['Boss', 'Cut']
        names_b = ['Rib']
        part.apply_library_feature_table(_table(
            _record('a.kenforma', 'Pad.top', names_a),
            _record('b.kenforma', 'Pad.side_0', names_b),
        ))
        expected_a = ['Boss', 'Cut']
        expected_b = ['Rib']
        assert part.library_feature_table()['inserts'][0]['names'] == expected_a
        assert part.library_feature_table()['inserts'][1]['names'] == expected_b

        outbound = part.library_feature_table()
        outbound['inserts'][0]['names'].append('OUT')
        outbound['inserts'][1]['at'] = 'mutated'
        again = part.library_feature_table()
        assert again['inserts'][0]['names'] == expected_a
        assert again['inserts'][1]['names'] == expected_b
        assert again['inserts'][1]['at'] == 'Pad.side_0'

        snap = part._snapshot_library_features()
        assert snap['library_inserts'][0]['names'] == expected_a
        assert snap['library_inserts'][0]['names'] is not (
            part._library_inserts[0]['names'])
        snap['library_inserts'][0]['names'].append('SNAP')
        snap['library_inserts'][1]['names'].append('SNAP-B')
        assert part.library_feature_table()['inserts'][0]['names'] == expected_a
        assert part.library_feature_table()['inserts'][1]['names'] == expected_b

        names_a.append('CALLER')
        assert part.can_undo
        assert part.undo() is True
        assert part.library_feature_table() == {}
        assert part.can_redo
        assert part.redo() is True
        restored = part.library_feature_table()
        assert restored['inserts'][0]['names'] == expected_a
        assert restored['inserts'][1]['names'] == expected_b
        restored['inserts'][0]['names'].append('AFTER-REDO')
        names_b.append('CALLER-B')
        final = part.library_feature_table()
        assert final['inserts'][0]['names'] == expected_a
        assert final['inserts'][1]['names'] == expected_b


class TestFailedRowPreservesHistory:
    def _seed_with_redo(self):
        part = _part('hist')
        part.apply_library_feature_table(_table(
            _record('seed.kenforma', 'Pad.top', ['Seed']),
        ))
        part.apply_library_feature_table(_table(
            _record('second.kenforma', 'Pad.top', ['Second']),
        ))
        assert part.undo() is True
        expected = {
            'version': LIBRARY_FEATURE_FORMAT,
            'inserts': [
                {'path': 'seed.kenforma', 'at': 'Pad.top', 'names': ['Seed']},
            ],
        }
        assert part.library_feature_table() == expected
        assert part.can_undo
        assert part.can_redo
        return part, expected

    def test_later_row_dict_failure_leaves_metadata_and_history(self):
        part, expected = self._seed_with_redo()
        undo_ids = [id(item) for item in part._undo_stack]
        redo_ids = [id(item) for item in part._redo_stack]
        undo_len = len(part._undo_stack)
        redo_len = len(part._redo_stack)
        good = _record('good.kenforma', 'Pad.top', ['Good'])

        with pytest.raises(TypeError) as caught:
            part.apply_library_feature_table(_table(good, object()))
        assert str(caught.value) == "'object' object is not iterable"

        assert part.library_feature_table() == expected
        assert [id(item) for item in part._undo_stack] == undo_ids
        assert [id(item) for item in part._redo_stack] == redo_ids
        assert len(part._undo_stack) == undo_len
        assert len(part._redo_stack) == redo_len
        assert part.can_undo is True
        assert part.can_redo is True

    def test_later_row_deepcopy_failure_leaves_metadata_and_history(self):
        part, expected = self._seed_with_redo()
        undo_ids = [id(item) for item in part._undo_stack]
        redo_ids = [id(item) for item in part._redo_stack]
        good = _record('good.kenforma', 'Pad.top', ['Good'])
        bad = _record(
            'bad.kenforma', 'Pad.top', ['Bad'], marker=_Uncopyable())

        with pytest.raises(RuntimeError) as caught:
            part.apply_library_feature_table(_table(good, bad))
        assert str(caught.value) == 'uncopyable'

        assert part.library_feature_table() == expected
        assert [id(item) for item in part._undo_stack] == undo_ids
        assert [id(item) for item in part._redo_stack] == redo_ids
        assert part.can_undo is True
        assert part.can_redo is True
