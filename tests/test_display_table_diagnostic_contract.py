"""Display-state table structural diagnostics and no-write pins.

``Part.apply_display_state_table`` already parses every row before
pushing undo or replacing the live table. Existing
``tests/test_part_display_state.py`` covers ordinary roundtrip/load;
``tests/test_display_state_rejection_atomicity.py`` covers wrong RGB
length, non-numeric components, unknown active, version, and
successful returned-copy isolation.

This module pins the remaining structural TypeError/ValueError
sentences at the public table boundary, including a malformed later
row after a valid replacement row. None/{} and other falsey fields
are not treated as equivalent to the chosen truthy malformed inputs.
CPython ``float()`` diagnostics, RGB finite/range rules, and renderer
behaviour are out of scope.
"""

from __future__ import annotations

import copy
import pickle

import pytest

from kenforma.part import DisplayState, Material, Part
from kenforma.units import UnitSystem, degree, mm


SHOWN_VIS = {'Pad': True, 'Boss': True}
SHOWN_COLOR = {'Pad': (1.0, 0.0, 0.0), 'Boss': (0.0, 1.0, 0.0)}
HIDDEN_VIS = {'Pad': False, 'Boss': False}
HIDDEN_COLOR = {'Pad': (0.0, 0.0, 1.0), 'Boss': (1.0, 1.0, 0.0)}

LIST_PAYLOAD_REFUSAL = (
    'Part.apply_display_state_table requires a dict, got list.'
)
STATES_TYPE_REFUSAL = (
    'Display-state table states must be a list or dict, got str.'
)
ROW_TYPE_REFUSAL = 'Display-state row must be a dict, got int.'
MISSING_NAME_REFUSAL = 'Display-state row is missing a name.'
VISIBILITY_TYPE_REFUSAL = (
    'Display-state visibility must be a dict, got list.'
)
COLOR_TYPE_REFUSAL = 'Display-state color must be a dict, got list.'


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, name='Pad'):
    zero = 0.0 * mm
    side = 10.0 * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part.extrude(profile, depth=10.0 * mm, name=name)


def _state_maps(table, name):
    for row in table['states']:
        if row['name'] == name:
            return (
                dict(row['visibility']),
                {key: tuple(value) for key, value in row['color'].items()},
            )
    raise AssertionError(f'state {name!r} missing from {table!r}')


def _counters_blob(counters):
    """Pickled ``dict`` of auto-name counters. Equality is the bytes."""
    return pickle.dumps(dict(counters or {}), protocol=4)


def _stack_counter_blobs(stack):
    return tuple(_counters_blob(snap.get('counters')) for snap in stack)


def _picture(part):
    table = part.display_state_table()
    states = {}
    for row in table.get('states') or ():
        states[row['name']] = {
            'visibility': dict(row['visibility']),
            'color': {
                key: tuple(value) for key, value in row['color'].items()
            },
        }
    return {
        'names': part.display_states,
        'active': part.active_display_state,
        'states': states,
        'undo': part.undo_history,
        'redo': part.redo_history,
        'can_undo': part.can_undo,
        'can_redo': part.can_redo,
        'undo_n': len(part._undo_stack),
        'redo_n': len(part._redo_stack),
        'counters': _counters_blob(part._counters),
        'undo_counters': _stack_counter_blobs(part._undo_stack),
        'redo_counters': _stack_counter_blobs(part._redo_stack),
        'features': tuple(
            (node.name, node.kind, node.params.get('depth'))
            for node in part.features
        ),
        'feature_ids': tuple(id(node) for node in part.features),
    }


def _assert_one_undo_push_of_pre_apply(part, before):
    """Successful apply pushes exactly one undo of the pre-apply image."""
    assert len(part._undo_stack) == before['undo_n'] + 1
    assert len(part.undo_history) == len(before['undo']) + 1
    assert part.undo_history == before['undo'] + (None,)
    top = part._undo_stack[-1]
    states = top.get('display_states') or {}
    pictured = {}
    for name, state in states.items():
        pictured[name] = {
            'visibility': dict(state.visibility),
            'color': {
                key: tuple(value) for key, value in state.color.items()
            },
        }
    assert tuple(states) == before['names']
    assert top.get('active_display_state') == before['active']
    assert pictured == before['states']
    assert _counters_blob(top.get('counters')) == before['counters']


def _seed_two_states(part):
    _box(part, name='Pad')
    _box(part, name='Boss')
    shown = part.add_display_state(
        'Shown', visibility=dict(SHOWN_VIS), color=dict(SHOWN_COLOR))
    hidden = part.add_display_state(
        'Hidden', visibility=dict(HIDDEN_VIS), color=dict(HIDDEN_COLOR))
    assert isinstance(shown, DisplayState)
    assert isinstance(hidden, DisplayState)
    part.display_state('Shown')
    part.display_state('Hidden')
    assert part.undo() is True
    assert part.active_display_state == 'Shown'
    assert part.redo_history != ()
    return _picture(part)


def _assert_seed_intact(part, before):
    after = _picture(part)
    assert after == before
    table = part.display_state_table()
    vis, color = _state_maps(table, 'Shown')
    assert vis == SHOWN_VIS
    assert color == SHOWN_COLOR
    vis, color = _state_maps(table, 'Hidden')
    assert vis == HIDDEN_VIS
    assert color == HIDDEN_COLOR
    assert 'Replacement' not in part.display_states


def _assert_redo_restores_hidden(part, before):
    _assert_seed_intact(part, before)
    assert part.redo() is True
    assert part.active_display_state == 'Hidden'
    vis, color = _state_maps(part.display_state_table(), 'Hidden')
    assert vis == HIDDEN_VIS
    assert color == HIDDEN_COLOR
    vis, color = _state_maps(part.display_state_table(), 'Shown')
    assert vis == SHOWN_VIS
    assert color == SHOWN_COLOR
    assert part.display_states == ('Shown', 'Hidden')


def _row_envelope(states):
    return {
        'version': 1,
        'active': 'Replacement',
        'states': states,
    }


def _valid_replacement_row():
    return {
        'name': 'Replacement',
        'visibility': {'Pad': False, 'Boss': True},
        'color': {
            'Pad': [0.1, 0.2, 0.3],
            'Boss': [0.4, 0.5, 0.6],
        },
    }


def _later_bad_envelope(bad_row):
    return _row_envelope([_valid_replacement_row(), bad_row])


def _valid_correction():
    return {
        'version': 1,
        'active': 'Alpha',
        'states': [
            {
                'name': 'Alpha',
                'visibility': {'Pad': False, 'Boss': True},
                'color': {
                    'Pad': [0.5, 0.0, 0.0],
                    'Boss': [0.0, 0.5, 0.0],
                },
            },
            {
                'name': 'Beta',
                'visibility': {'Pad': True, 'Boss': False},
                'color': {
                    'Pad': [0.0, 0.0, 0.5],
                    'Boss': [0.5, 0.5, 0.0],
                },
            },
        ],
    }


def _owned_container_ids(obj):
    found = []

    def walk(value):
        if isinstance(value, dict):
            found.append(id(value))
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            found.append(id(value))
            for item in value:
                walk(item)

    walk(obj)
    return found


def _refuse_table(part, payload, before, exc_type, message):
    with pytest.raises(exc_type) as caught:
        part.apply_display_state_table(payload)
    assert type(caught.value) is exc_type
    assert str(caught.value) == message
    _assert_seed_intact(part, before)
    return caught


def _structural_cases():
    return (
        pytest.param(
            lambda: [1],
            TypeError,
            LIST_PAYLOAD_REFUSAL,
            id='nonempty-list-payload',
        ),
        pytest.param(
            lambda: {'version': 1, 'states': 'bad'},
            TypeError,
            STATES_TYPE_REFUSAL,
            id='states-str',
        ),
        pytest.param(
            lambda: _row_envelope([3]),
            TypeError,
            ROW_TYPE_REFUSAL,
            id='row-int',
        ),
        pytest.param(
            lambda: _row_envelope([{}]),
            ValueError,
            MISSING_NAME_REFUSAL,
            id='row-missing-name',
        ),
        pytest.param(
            lambda: _row_envelope([{'name': 'Bad', 'visibility': [1]}]),
            TypeError,
            VISIBILITY_TYPE_REFUSAL,
            id='visibility-list',
        ),
        pytest.param(
            lambda: _row_envelope([{'name': 'Bad', 'color': [1]}]),
            TypeError,
            COLOR_TYPE_REFUSAL,
            id='color-list',
        ),
    )


def _later_row_cases():
    return (
        pytest.param(
            lambda: _later_bad_envelope(3),
            TypeError,
            ROW_TYPE_REFUSAL,
            id='later-row-int',
        ),
        pytest.param(
            lambda: _later_bad_envelope({}),
            ValueError,
            MISSING_NAME_REFUSAL,
            id='later-row-missing-name',
        ),
        pytest.param(
            lambda: _later_bad_envelope(
                {'name': 'Bad', 'visibility': [1]}),
            TypeError,
            VISIBILITY_TYPE_REFUSAL,
            id='later-visibility-list',
        ),
        pytest.param(
            lambda: _later_bad_envelope({'name': 'Bad', 'color': [1]}),
            TypeError,
            COLOR_TYPE_REFUSAL,
            id='later-color-list',
        ),
    )


def _all_malformed_cases():
    return _structural_cases() + _later_row_cases()


@pytest.mark.parametrize('factory, exc_type, message', _structural_cases())
def test_structural_diagnostics_are_exact(factory, exc_type, message):
    part = _part()
    before = _seed_two_states(part)
    payload = factory()
    _refuse_table(part, payload, before, exc_type, message)
    _assert_redo_restores_hidden(part, before)


@pytest.mark.parametrize('factory, exc_type, message', _later_row_cases())
def test_later_bad_row_preserves_live_table_and_history(
        factory, exc_type, message):
    part = _part()
    before = _seed_two_states(part)
    payload = factory()
    _refuse_table(part, payload, before, exc_type, message)
    table = part.display_state_table()
    vis, color = _state_maps(table, 'Shown')
    assert vis != payload['states'][0]['visibility']
    assert color['Pad'] != tuple(payload['states'][0]['color']['Pad'])
    _assert_redo_restores_hidden(part, before)


@pytest.mark.parametrize('factory, exc_type, message', _all_malformed_cases())
def test_refusal_does_not_mutate_caller_payload(factory, exc_type, message):
    part = _part()
    before = _seed_two_states(part)
    payload = factory()
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)
    _refuse_table(part, payload, before, exc_type, message)
    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids


def test_valid_correction_still_undoes_once():
    part = _part()
    before = _seed_two_states(part)
    payload = _valid_correction()
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)

    part.apply_display_state_table(payload)

    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids
    assert part.display_states == ('Alpha', 'Beta')
    assert part.active_display_state == 'Alpha'
    vis, color = _state_maps(part.display_state_table(), 'Alpha')
    assert vis == {'Pad': False, 'Boss': True}
    assert color == {
        'Pad': (0.5, 0.0, 0.0),
        'Boss': (0.0, 0.5, 0.0),
    }
    vis, color = _state_maps(part.display_state_table(), 'Beta')
    assert vis == {'Pad': True, 'Boss': False}
    assert color == {
        'Pad': (0.0, 0.0, 0.5),
        'Boss': (0.5, 0.5, 0.0),
    }
    assert part.can_undo is True
    _assert_one_undo_push_of_pre_apply(part, before)
    features = _picture(part)['features']
    assert features == before['features']
    assert _picture(part)['feature_ids'] == before['feature_ids']

    assert part.undo() is True
    after_undo = _picture(part)
    assert after_undo['names'] == before['names']
    assert after_undo['active'] == before['active']
    assert after_undo['states'] == before['states']
    assert after_undo['features'] == before['features']
    # Undo restores a snapshot of the tree, so FeatureNode identities
    # may change. Values above are the public contract.
    vis, color = _state_maps(part.display_state_table(), 'Shown')
    assert vis == SHOWN_VIS
    assert color == SHOWN_COLOR
    vis, color = _state_maps(part.display_state_table(), 'Hidden')
    assert vis == HIDDEN_VIS
    assert color == HIDDEN_COLOR
    assert after_undo['redo'] != ()
    assert after_undo['can_redo'] is True

    assert part.redo() is True
    assert part.display_states == ('Alpha', 'Beta')
    assert part.active_display_state == 'Alpha'
    vis, color = _state_maps(part.display_state_table(), 'Alpha')
    assert vis == {'Pad': False, 'Boss': True}
    assert color == {
        'Pad': (0.5, 0.0, 0.0),
        'Boss': (0.0, 0.5, 0.0),
    }
