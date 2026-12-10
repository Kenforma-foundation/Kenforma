"""Rejected display-state writes must not mutate live state or history.

Updating an existing named state used to write visibility before
parsing colors, and loading a table used to replace rows before
checking that ``active`` exists. Both paths must refuse with the
existing messages and leave names, maps, the active selection, and
undo/redo exactly as they were.
"""

from __future__ import annotations

import pytest

from kenforma.part import DisplayState, Material, Part
from kenforma.units import UnitSystem, degree, mm


SHOWN_VIS = {'Pad': True, 'Boss': True}
SHOWN_COLOR = {'Pad': (1.0, 0.0, 0.0), 'Boss': (0.0, 1.0, 0.0)}
HIDDEN_VIS = {'Pad': False, 'Boss': False}
HIDDEN_COLOR = {'Pad': (0.0, 0.0, 1.0), 'Boss': (1.0, 1.0, 0.0)}
# Distinct from SHOWN_VIS so a progressive visibility write cannot
# pass the post-refusal assertions vacuously.
UPDATE_VIS = {'Pad': False, 'Boss': True}
UPDATE_COLOR = {'Pad': (0.2, 0.4, 0.6), 'Boss': (0.0, 0.5, 1.0)}
BAD_RGB = (1.0, 0.0)
RGB_REFUSAL = "Display color must be an RGB triple, got (1.0, 0.0)."
UNKNOWN_ACTIVE_REFUSAL = (
    "Display state 'Ghost' was not found. States that resolve: Alpha, Beta."
)
VERSION_REFUSAL = (
    'Display-state table version 2 is not supported (expected 1).'
)
REPLACEMENT_TABLE = {
    'version': 1,
    'active': 'Ghost',
    'states': [
        {
            'name': 'Alpha',
            'visibility': {'Pad': False},
            'color': {'Pad': [0.0, 1.0, 0.0]},
        },
        {
            'name': 'Beta',
            'visibility': {'Boss': False},
            'color': {'Boss': [0.0, 0.0, 1.0]},
        },
    ],
}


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
    }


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


class TestInvalidColorDoesNotCommitVisibility:
    def test_wrong_rgb_length_keeps_maps_and_history(self):
        part = _part()
        before = _seed_two_states(part)
        assert SHOWN_VIS != UPDATE_VIS

        with pytest.raises(ValueError) as caught:
            part.display_state(
                'Shown',
                visibility=dict(UPDATE_VIS),
                color={'Pad': BAD_RGB},
            )
        assert str(caught.value) == RGB_REFUSAL
        _assert_seed_intact(part, before)

        assert part.redo() is True
        assert part.active_display_state == 'Hidden'
        vis, color = _state_maps(part.display_state_table(), 'Shown')
        assert vis == SHOWN_VIS
        assert color == SHOWN_COLOR

    @pytest.mark.parametrize(
        'bad_rgb',
        (
            (1.0, 0.0, 'red'),
            (1.0, 'blue', 0.0),
        ),
    )
    def test_nonnumeric_component_keeps_maps_and_history(self, bad_rgb):
        part = _part()
        before = _seed_two_states(part)

        with pytest.raises(ValueError):
            part.display_state(
                'Shown',
                visibility=dict(UPDATE_VIS),
                color={'Pad': bad_rgb},
            )
        _assert_seed_intact(part, before)


class TestUnknownActiveDoesNotReplaceTable:
    def test_missing_active_keeps_old_states_and_history(self):
        part = _part()
        before = _seed_two_states(part)

        with pytest.raises(ValueError) as caught:
            part.apply_display_state_table(dict(REPLACEMENT_TABLE))
        assert str(caught.value) == UNKNOWN_ACTIVE_REFUSAL
        _assert_seed_intact(part, before)

        hidden = part.display_state('Hidden')
        assert hidden.name == 'Hidden'
        assert hidden.visibility == HIDDEN_VIS
        assert hidden.color == HIDDEN_COLOR
        shown = part.display_state('Shown')
        assert shown.name == 'Shown'
        assert shown.visibility == SHOWN_VIS
        assert shown.color == SHOWN_COLOR


class TestSuccessfulDisplayStatePaths:
    def test_valid_update_undo_redo_and_copy_isolation(self):
        part = _part()
        _seed_two_states(part)

        returned = part.display_state(
            'Shown',
            visibility=dict(UPDATE_VIS),
            color=dict(UPDATE_COLOR),
        )
        assert isinstance(returned, DisplayState)
        assert returned.visibility == UPDATE_VIS
        assert returned.color == UPDATE_COLOR
        vis, color = _state_maps(part.display_state_table(), 'Shown')
        assert vis == UPDATE_VIS
        assert color == UPDATE_COLOR
        assert part.active_display_state == 'Shown'

        returned.visibility['Pad'] = True
        returned.color['Pad'] = (9.0, 9.0, 9.0)
        vis, color = _state_maps(part.display_state_table(), 'Shown')
        assert vis == UPDATE_VIS
        assert color == UPDATE_COLOR

        assert part.undo() is True
        vis, color = _state_maps(part.display_state_table(), 'Shown')
        assert vis == SHOWN_VIS
        assert color == SHOWN_COLOR
        assert part.active_display_state == 'Shown'

        assert part.redo() is True
        vis, color = _state_maps(part.display_state_table(), 'Shown')
        assert vis == UPDATE_VIS
        assert color == UPDATE_COLOR
        hidden_vis, hidden_color = _state_maps(
            part.display_state_table(), 'Hidden')
        assert hidden_vis == HIDDEN_VIS
        assert hidden_color == HIDDEN_COLOR

    def test_valid_table_replacement_and_default_active(self):
        part = _part()
        _seed_two_states(part)
        explicit = {
            'version': 1,
            'active': 'Beta',
            'states': [
                {
                    'name': 'Alpha',
                    'visibility': {'Pad': False},
                    'color': {'Pad': [0.5, 0.0, 0.0]},
                },
                {
                    'name': 'Beta',
                    'visibility': {'Boss': False},
                    'color': {'Boss': [0.0, 0.5, 0.0]},
                },
            ],
        }
        part.apply_display_state_table(explicit)
        assert part.display_states == ('Alpha', 'Beta')
        assert part.active_display_state == 'Beta'
        vis, color = _state_maps(part.display_state_table(), 'Beta')
        assert vis == {'Boss': False}
        assert color == {'Boss': (0.0, 0.5, 0.0)}

        other = _part('clone')
        _box(other, name='Pad')
        _box(other, name='Boss')
        other.add_display_state(
            'Shown', visibility=dict(SHOWN_VIS), color=dict(SHOWN_COLOR))
        defaulted = {
            'version': 1,
            'states': [
                {
                    'name': 'First',
                    'visibility': {'Pad': False},
                    'color': {'Pad': [0.1, 0.2, 0.3]},
                },
                {
                    'name': 'Second',
                    'visibility': {'Boss': True},
                    'color': {'Boss': [0.3, 0.2, 0.1]},
                },
            ],
        }
        other.apply_display_state_table(defaulted)
        assert other.display_states == ('First', 'Second')
        assert other.active_display_state == 'First'
        vis, color = _state_maps(other.display_state_table(), 'First')
        assert vis == {'Pad': False}
        assert color == {'Pad': (0.1, 0.2, 0.3)}

        assert other.undo() is True
        assert other.display_states == ('Shown',)
        assert other.active_display_state is None
        vis, color = _state_maps(other.display_state_table(), 'Shown')
        assert vis == SHOWN_VIS
        assert color == SHOWN_COLOR
        assert other.redo() is True
        assert other.display_states == ('First', 'Second')
        assert other.active_display_state == 'First'

    def test_empty_payload_is_noop_and_version_refusal_keeps_state(self):
        part = _part()
        before = _seed_two_states(part)

        part.apply_display_state_table(None)
        part.apply_display_state_table({})
        _assert_seed_intact(part, before)

        with pytest.raises(ValueError) as caught:
            part.apply_display_state_table({
                'version': 2,
                'active': 'Ghost',
                'states': [{'name': 'Exploded'}],
            })
        assert str(caught.value) == VERSION_REFUSAL
        _assert_seed_intact(part, before)

    def test_malformed_later_color_does_not_leak_earlier_entry(self):
        part = _part()
        before = _seed_two_states(part)

        with pytest.raises(ValueError) as caught:
            part.display_state(
                'Shown',
                visibility=dict(UPDATE_VIS),
                color={
                    'Pad': (0.1, 0.2, 0.3),
                    'Boss': BAD_RGB,
                },
            )
        assert str(caught.value) == (
            "Display color must be an RGB triple, got (1.0, 0.0)."
        )
        _assert_seed_intact(part, before)
        vis, color = _state_maps(part.display_state_table(), 'Shown')
        assert vis != UPDATE_VIS
        assert color['Pad'] == SHOWN_COLOR['Pad']
        assert color['Boss'] == SHOWN_COLOR['Boss']
