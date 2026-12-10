"""Pin display-table undo/redo *contents* and redo-lifecycle lengths.

``Part.apply_display_state_table`` already parses every row before
``_push_undo`` or a live install. Existing diagnostic and atomicity
modules picture live names/maps, stack *counters*, and
``params.get('depth')`` (always ``None`` on an extrude). They do not
project historical display maps, the active name stored in a snapshot,
or actual ``depth_si`` scalars, and a successful apply is not required
to prove redo is empty immediately or to pin exact stack lengths after
undo/redo.

This module closes those gaps against the shipped contract. Helpers stay
local. History internals are read, not wrapped in a new public API.
"""

from __future__ import annotations

import copy

import pytest

from kenforma.part import DisplayState, Material, Part
from kenforma.units import UnitSystem, degree, mm


PAD_DEPTH_SI = 0.010
BOSS_DEPTH_SI = 0.006
SHOWN_VIS = {'Pad': True, 'Boss': True}
SHOWN_COLOR = {'Pad': (1.0, 0.0, 0.0), 'Boss': (0.0, 1.0, 0.0)}
HIDDEN_VIS = {'Pad': False, 'Boss': False}
HIDDEN_COLOR = {'Pad': (0.0, 0.0, 1.0), 'Boss': (1.0, 1.0, 0.0)}
REPLACEMENT_VIS = {'Pad': False, 'Boss': True}
REPLACEMENT_COLOR = {'Pad': (0.1, 0.2, 0.3), 'Boss': (0.4, 0.5, 0.6)}
ALPHA_VIS = {'Pad': False, 'Boss': True}
ALPHA_COLOR = {'Pad': (0.5, 0.0, 0.0), 'Boss': (0.0, 0.5, 0.0)}
BETA_VIS = {'Pad': True, 'Boss': False}
BETA_COLOR = {'Pad': (0.0, 0.0, 0.5), 'Boss': (0.5, 0.5, 0.0)}

ROW_TYPE_REFUSAL = 'Display-state row must be a dict, got int.'
MISSING_NAME_REFUSAL = 'Display-state row is missing a name.'
VISIBILITY_TYPE_REFUSAL = (
    'Display-state visibility must be a dict, got list.'
)
COLOR_TYPE_REFUSAL = 'Display-state color must be a dict, got list.'
UNKNOWN_ACTIVE_REFUSAL = (
    "Display state 'Ghost' was not found. "
    "States that resolve: Replacement, Later."
)
VERSION_REFUSAL = (
    'Display-state table version 2 is not supported (expected 1).'
)

# Distinct from SHOWN_COLOR['Pad'] so a snapshot colour write cannot
# match the fixture vacuously.
MUTANT_PAD_COLOR = (0.9, 0.1, 0.2)
MUTANT_ACTIVE = 'Replacement'
MUTANT_PAD_DEPTH_SI = 0.123


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, name, depth_mm):
    zero = 0.0 * mm
    side = 10.0 * mm
    depth = depth_mm * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    return part.extrude(profile, depth=depth, name=name)


def _clone_plain(value):
    """Copy dict/list/tuple/scalars only — never a Part or OCC shape."""
    if isinstance(value, dict):
        return {key: _clone_plain(item) for key, item in value.items()}
    if isinstance(value, tuple):
        return tuple(_clone_plain(item) for item in value)
    if isinstance(value, list):
        return [_clone_plain(item) for item in value]
    return value


def _status_value(status):
    if status is None:
        return None
    return status.value if hasattr(status, 'value') else status


def _project_state_maps(states):
    pictured = {}
    items = states.items() if hasattr(states, 'items') else ()
    for name, state in items:
        if hasattr(state, 'visibility'):
            visibility = dict(state.visibility)
            color_src = dict(state.color)
        else:
            visibility = dict((state or {}).get('visibility') or {})
            color_src = dict((state or {}).get('color') or {})
        pictured[str(name)] = {
            'visibility': {
                str(key): bool(flag) for key, flag in visibility.items()
            },
            'color': {
                str(key): tuple(float(channel) for channel in value)
                for key, value in color_src.items()
            },
        }
    return pictured


def _project_features(nodes):
    projected = []
    for node in nodes or ():
        params = dict(getattr(node, 'params', None) or {})
        record = {
            'name': node.name,
            'kind': node.kind,
            'suppressed': bool(getattr(node, 'suppressed', False)),
            'status': _status_value(getattr(node, 'status', None)),
            'has_depth_si': 'depth_si' in params,
            'depth_si': params['depth_si'] if 'depth_si' in params else None,
        }
        projected.append(record)
    return tuple(projected)


def _project_snapshot(snapshot):
    states = snapshot.get('display_states') or {}
    return {
        'names': tuple(states),
        'active': snapshot.get('active_display_state'),
        'states': _project_state_maps(states),
        'features': _project_features(snapshot.get('features') or ()),
        'counters': dict(snapshot.get('counters') or {}),
    }


def _project(part):
    """Detached semantic image of live state and every history frame."""
    table = part.display_state_table()
    live_states = {}
    for row in table.get('states') or ():
        live_states[row['name']] = {
            'visibility': {
                str(key): bool(flag)
                for key, flag in dict(row['visibility']).items()
            },
            'color': {
                str(key): tuple(float(channel) for channel in value)
                for key, value in dict(row['color']).items()
            },
        }
    picture = {
        'names': tuple(part.display_states),
        'active': part.active_display_state,
        'states': live_states,
        'features': _project_features(part.features),
        'counters': dict(part._counters),
        'undo_n': len(part._undo_stack),
        'redo_n': len(part._redo_stack),
        'undo_labels': tuple(part.undo_history),
        'redo_labels': tuple(part.redo_history),
        'undo_frames': tuple(
            _project_snapshot(snap) for snap in part._undo_stack
        ),
        'redo_frames': tuple(
            _project_snapshot(snap) for snap in part._redo_stack
        ),
    }
    _assert_extrude_scalars(picture)
    return picture


def _extrude_by_name(features):
    return {
        feat['name']: feat
        for feat in features
        if feat['kind'] == 'extrude'
    }


def _assert_named_extrude_depths(features, *, require_both=False):
    historic = _extrude_by_name(features)
    if require_both:
        assert 'Pad' in historic, features
        assert 'Boss' in historic, features
    if 'Pad' in historic:
        assert historic['Pad']['has_depth_si'] is True
        assert historic['Pad']['depth_si'] == PAD_DEPTH_SI
        assert historic['Pad']['depth_si'] is not None
    if 'Boss' in historic:
        assert historic['Boss']['has_depth_si'] is True
        assert historic['Boss']['depth_si'] == BOSS_DEPTH_SI
        assert historic['Boss']['depth_si'] is not None
        if 'Pad' in historic:
            assert historic['Pad']['depth_si'] != historic['Boss']['depth_si']
    return historic


def _assert_extrude_scalars(picture):
    """Refuse a vacuous pin where every feature's depth looks like None."""
    _assert_named_extrude_depths(picture['features'], require_both=True)
    for frame in picture['undo_frames'] + picture['redo_frames']:
        _assert_named_extrude_depths(frame['features'])


def _assert_seed_history(picture):
    assert picture['undo_frames'], 'seed must have preexisting undo frames'
    assert picture['redo_frames'], 'seed must have a nonempty redo stack'
    newest = picture['undo_frames'][-1]
    _assert_named_extrude_depths(newest['features'], require_both=True)
    assert 'Shown' in newest['states']
    assert newest['states']['Shown']['color']['Pad'] == SHOWN_COLOR['Pad']
    _assert_extrude_scalars(picture)


def _newest_undo(picture):
    assert picture['undo_frames'], picture
    return picture['undo_frames'][-1]


def _shown_pad_color(frame):
    return frame['states']['Shown']['color']['Pad']


def _history_depths(picture):
    depths = []
    for frame in picture['undo_frames'] + picture['redo_frames']:
        historic = _extrude_by_name(frame['features'])
        if 'Pad' not in historic or 'Boss' not in historic:
            continue
        depths.append(
            (historic['Pad']['depth_si'], historic['Boss']['depth_si'])
        )
    return tuple(depths)


def _assert_history_contents_unchanged(before, after):
    """History maps/active/params, independent of the live table."""
    assert after == before
    newest_before = _newest_undo(before)
    newest_after = _newest_undo(after)
    assert _shown_pad_color(newest_after) == SHOWN_COLOR['Pad']
    assert _shown_pad_color(newest_after) == _shown_pad_color(newest_before)
    assert _shown_pad_color(newest_after) != MUTANT_PAD_COLOR
    assert newest_after['active'] == newest_before['active']
    assert newest_after['active'] != MUTANT_ACTIVE
    depths_after = _history_depths(after)
    assert depths_after
    assert depths_after == _history_depths(before)
    for pair in depths_after:
        assert pair == (PAD_DEPTH_SI, BOSS_DEPTH_SI)
        assert pair[0] != MUTANT_PAD_DEPTH_SI


def _seed_two_states(part):
    _box(part, name='Pad', depth_mm=10.0)
    _box(part, name='Boss', depth_mm=6.0)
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
    picture = _project(part)
    _assert_seed_history(picture)
    assert picture['redo_n'] >= 1
    assert picture['undo_n'] >= 1
    assert picture['redo_frames'] != ()
    assert picture['undo_frames'] != ()
    assert picture['names'] == ('Shown', 'Hidden')
    assert picture['states']['Shown']['visibility'] == SHOWN_VIS
    assert picture['states']['Shown']['color'] == SHOWN_COLOR
    assert picture['states']['Hidden']['visibility'] == HIDDEN_VIS
    assert picture['states']['Hidden']['color'] == HIDDEN_COLOR
    newest = _newest_undo(picture)
    assert 'Shown' in newest['states']
    assert _shown_pad_color(newest) == SHOWN_COLOR['Pad']
    return picture


def _valid_replacement_row():
    return {
        'name': 'Replacement',
        'visibility': dict(REPLACEMENT_VIS),
        'color': {
            'Pad': list(REPLACEMENT_COLOR['Pad']),
            'Boss': list(REPLACEMENT_COLOR['Boss']),
        },
    }


def _later_row():
    return {
        'name': 'Later',
        'visibility': {'Pad': True, 'Boss': False},
        'color': {
            'Pad': [0.2, 0.3, 0.4],
            'Boss': [0.5, 0.6, 0.7],
        },
    }


def _envelope(states, *, active='Replacement', version=1):
    return {
        'version': version,
        'active': active,
        'states': states,
    }


def _later_bad_envelope(bad_row):
    return _envelope([_valid_replacement_row(), bad_row])


def _valid_correction():
    return {
        'version': 1,
        'active': 'Alpha',
        'states': [
            {
                'name': 'Alpha',
                'visibility': dict(ALPHA_VIS),
                'color': {
                    'Pad': list(ALPHA_COLOR['Pad']),
                    'Boss': list(ALPHA_COLOR['Boss']),
                },
            },
            {
                'name': 'Beta',
                'visibility': dict(BETA_VIS),
                'color': {
                    'Pad': list(BETA_COLOR['Pad']),
                    'Boss': list(BETA_COLOR['Boss']),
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


def _malformed_later_cases():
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
        pytest.param(
            lambda: _envelope(
                [_valid_replacement_row(), _later_row()],
                active='Ghost',
            ),
            ValueError,
            UNKNOWN_ACTIVE_REFUSAL,
            id='later-unknown-active',
        ),
        pytest.param(
            lambda: _envelope(
                [_valid_replacement_row(), _later_row()],
                version=2,
            ),
            ValueError,
            VERSION_REFUSAL,
            id='later-version-refusal',
        ),
    )


def _plain_observer_picture():
    """Detached example used only to prove the observer sees mutations."""
    shown = {
        'visibility': dict(SHOWN_VIS),
        'color': dict(SHOWN_COLOR),
    }
    hidden = {
        'visibility': dict(HIDDEN_VIS),
        'color': dict(HIDDEN_COLOR),
    }
    features = (
        {
            'name': 'Pad_profile',
            'kind': 'sketch',
            'suppressed': False,
            'status': 'pending',
            'has_depth_si': False,
            'depth_si': None,
        },
        {
            'name': 'Pad',
            'kind': 'extrude',
            'suppressed': False,
            'status': 'pending',
            'has_depth_si': True,
            'depth_si': PAD_DEPTH_SI,
        },
        {
            'name': 'Boss_profile',
            'kind': 'sketch',
            'suppressed': False,
            'status': 'pending',
            'has_depth_si': False,
            'depth_si': None,
        },
        {
            'name': 'Boss',
            'kind': 'extrude',
            'suppressed': False,
            'status': 'pending',
            'has_depth_si': True,
            'depth_si': BOSS_DEPTH_SI,
        },
    )
    frame = {
        'names': ('Shown', 'Hidden'),
        'active': 'Shown',
        'states': {'Shown': shown, 'Hidden': hidden},
        'features': features,
        'counters': {'sketch': 2, 'extrude': 2},
    }
    return {
        'names': ('Shown', 'Hidden'),
        'active': 'Shown',
        'states': {'Shown': _clone_plain(shown), 'Hidden': _clone_plain(hidden)},
        'features': features,
        'counters': dict(frame['counters']),
        'undo_n': 1,
        'redo_n': 1,
        'undo_labels': (None,),
        'redo_labels': (None,),
        'undo_frames': (_clone_plain(frame),),
        'redo_frames': (_clone_plain(frame),),
    }


def test_observer_detects_colour_active_and_depth_mutations():
    picture = _plain_observer_picture()
    baseline = _clone_plain(picture)
    assert picture == baseline

    colour = _clone_plain(picture)
    colour['undo_frames'][-1]['states']['Shown']['color']['Pad'] = (
        MUTANT_PAD_COLOR
    )
    assert colour != picture
    assert _shown_pad_color(colour['undo_frames'][-1]) == MUTANT_PAD_COLOR
    assert _shown_pad_color(picture['undo_frames'][-1]) == SHOWN_COLOR['Pad']

    active = _clone_plain(picture)
    active['undo_frames'][-1]['active'] = MUTANT_ACTIVE
    assert active != picture
    assert active['undo_frames'][-1]['active'] == MUTANT_ACTIVE
    assert picture['undo_frames'][-1]['active'] == 'Shown'

    depth = _clone_plain(picture)
    pad = [
        feat for feat in depth['undo_frames'][-1]['features']
        if feat['name'] == 'Pad'
    ][0]
    pad['depth_si'] = MUTANT_PAD_DEPTH_SI
    assert depth != picture
    live_pad = [
        feat for feat in picture['undo_frames'][-1]['features']
        if feat['name'] == 'Pad'
    ][0]
    assert live_pad['depth_si'] == PAD_DEPTH_SI


def test_projection_copies_values_not_snapshot_containers():
    part = _part()
    before = _seed_two_states(part)
    newest_live = part._undo_stack[-1]
    pictured = _newest_undo(before)
    pictured_color = pictured['states']['Shown']['color']['Pad']
    pictured_active = pictured['active']
    pictured_depth = _extrude_by_name(pictured['features'])['Pad']['depth_si']

    newest_live['display_states']['Shown'].color['Pad'] = MUTANT_PAD_COLOR
    newest_live['active_display_state'] = MUTANT_ACTIVE
    pad_node = [
        node for node in newest_live['features'] if node.name == 'Pad'
    ][0]
    pad_node.params['depth_si'] = MUTANT_PAD_DEPTH_SI

    assert pictured['states']['Shown']['color']['Pad'] == pictured_color
    assert pictured['states']['Shown']['color']['Pad'] == SHOWN_COLOR['Pad']
    assert pictured['active'] == pictured_active
    assert pictured['active'] != MUTANT_ACTIVE
    assert (
        _extrude_by_name(pictured['features'])['Pad']['depth_si']
        == pictured_depth
    )
    assert pictured_depth == PAD_DEPTH_SI


@pytest.mark.parametrize('factory, exc_type, message', _malformed_later_cases())
def test_later_row_refusal_keeps_every_history_frame(
        factory, exc_type, message):
    part = _part()
    before = _seed_two_states(part)
    payload = factory()
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)

    with pytest.raises(exc_type) as caught:
        part.apply_display_state_table(payload)
    assert type(caught.value) is exc_type
    assert str(caught.value) == message
    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids

    after = _project(part)
    _assert_history_contents_unchanged(before, after)
    assert after['states']['Shown']['color']['Pad'] == SHOWN_COLOR['Pad']
    assert after['active'] == 'Shown'
    assert 'Replacement' not in after['names']
    newest = _newest_undo(after)
    assert newest['states']['Shown']['color']['Pad'] != tuple(
        REPLACEMENT_COLOR['Pad']
    )
    assert newest['active'] != 'Replacement'
    for frame in after['undo_frames'] + after['redo_frames']:
        historic = _assert_named_extrude_depths(frame['features'])
        if 'Pad' in historic:
            assert historic['Pad']['depth_si'] != MUTANT_PAD_DEPTH_SI


def test_valid_correction_clears_redo_and_pins_stack_lengths():
    part = _part()
    before = _seed_two_states(part)
    pre_undo_n = before['undo_n']
    pre_redo_n = before['redo_n']
    assert pre_redo_n >= 1
    payload = _valid_correction()
    snapshot = copy.deepcopy(payload)
    owned_ids = _owned_container_ids(payload)

    part.apply_display_state_table(payload)

    assert payload == snapshot
    assert _owned_container_ids(payload) == owned_ids
    after_apply = _project(part)
    assert after_apply['undo_n'] == pre_undo_n + 1
    assert after_apply['redo_n'] == 0
    assert after_apply['redo_frames'] == ()
    assert after_apply['redo_labels'] == ()
    assert len(after_apply['undo_frames']) == pre_undo_n + 1
    assert after_apply['undo_frames'][:-1] == before['undo_frames']
    newest = _newest_undo(after_apply)
    assert newest['names'] == before['names']
    assert newest['active'] == before['active']
    assert newest['states'] == before['states']
    assert newest['features'] == before['features']
    assert newest['counters'] == before['counters']
    assert newest['states']['Shown']['color']['Pad'] == SHOWN_COLOR['Pad']
    assert after_apply['names'] == ('Alpha', 'Beta')
    assert after_apply['active'] == 'Alpha'
    assert after_apply['states']['Alpha']['visibility'] == ALPHA_VIS
    assert after_apply['states']['Alpha']['color'] == ALPHA_COLOR
    assert after_apply['states']['Beta']['visibility'] == BETA_VIS
    assert after_apply['states']['Beta']['color'] == BETA_COLOR
    assert after_apply['features'] == before['features']
    assert after_apply['counters'] == before['counters']
    live = _extrude_by_name(after_apply['features'])
    assert live['Pad']['depth_si'] == PAD_DEPTH_SI
    assert live['Boss']['depth_si'] == BOSS_DEPTH_SI

    assert part.undo() is True
    after_undo = _project(part)
    assert after_undo['undo_n'] == pre_undo_n
    assert after_undo['redo_n'] == 1
    assert len(after_undo['undo_frames']) == pre_undo_n
    assert len(after_undo['redo_frames']) == 1
    assert after_undo['names'] == before['names']
    assert after_undo['active'] == before['active']
    assert after_undo['states'] == before['states']
    assert after_undo['features'] == before['features']
    assert after_undo['counters'] == before['counters']
    redone = after_undo['redo_frames'][-1]
    assert redone['names'] == ('Alpha', 'Beta')
    assert redone['active'] == 'Alpha'
    assert redone['states']['Alpha']['color'] == ALPHA_COLOR
    assert redone['features'] == before['features']

    assert part.redo() is True
    after_redo = _project(part)
    assert after_redo['undo_n'] == pre_undo_n + 1
    assert after_redo['redo_n'] == 0
    assert after_redo['redo_frames'] == ()
    assert after_redo['names'] == ('Alpha', 'Beta')
    assert after_redo['active'] == 'Alpha'
    assert after_redo['states']['Alpha']['color'] == ALPHA_COLOR
    assert after_redo['states']['Beta']['color'] == BETA_COLOR
    assert after_redo['features'] == before['features']
    assert after_redo['counters'] == before['counters']
    newest_again = _newest_undo(after_redo)
    assert newest_again['names'] == before['names']
    assert newest_again['states'] == before['states']
    assert newest_again['features'] == before['features']
