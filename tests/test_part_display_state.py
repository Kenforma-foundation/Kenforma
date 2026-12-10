"""Part.display_state: named visibility/color maps, save/load."""

from __future__ import annotations

import pickle

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import DisplayState, Material, Part
from kenforma.part._display_state import (
    DISPLAY_STATE_FORMAT,
    DISPLAY_STATE_UNKNOWN,
)
from kenforma.part.feature_names import FeatureNameError
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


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


class TestDisplayStateApi:
    def test_unknown_state_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match=DISPLAY_STATE_UNKNOWN.format(
                name='Exploded', shown='none')):
            part.display_state('Exploded')

    def test_define_and_activate(self):
        part = _part()
        _box(part)
        created = part.add_display_state(
            'Exploded',
            visibility={'Pad': False},
            color={'Pad': (1.0, 0.0, 0.0)},
        )
        assert isinstance(created, DisplayState)
        assert part.display_states == ('Exploded',)
        assert part.active_display_state is None
        state = part.display_state('Exploded')
        assert state.name == 'Exploded'
        assert state.visibility == {'Pad': False}
        assert state.color == {'Pad': (1.0, 0.0, 0.0)}
        assert part.active_display_state == 'Exploded'

    def test_display_state_defines_when_maps_given(self):
        part = _part()
        _box(part)
        state = part.display_state(
            'Exploded',
            visibility={'Pad': True},
            color={'Pad': (0.0, 1.0, 0.0)},
        )
        assert part.active_display_state == 'Exploded'
        assert state.visibility['Pad'] is True
        assert state.color['Pad'] == (0.0, 1.0, 0.0)

    def test_unknown_feature_in_visibility_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(FeatureNameError, match='was not found'):
            part.add_display_state('Exploded', visibility={'Nope': False})


class TestDisplayStateSaveLoad:
    def test_to_dict_omitted_when_empty(self):
        part = _part()
        _box(part)
        assert 'display_states' not in part.to_dict()

    def test_round_trip(self):
        part = _part()
        _box(part)
        part.display_state(
            'Exploded',
            visibility={'Pad': False},
            color={'Pad': (1.0, 0.25, 0.0)},
        )
        dumped = part.to_dict()
        table = dumped['display_states']
        assert table['version'] == DISPLAY_STATE_FORMAT
        assert table['active'] == 'Exploded'
        assert table['states'][0]['name'] == 'Exploded'
        assert table['states'][0]['visibility'] == {'Pad': False}
        other = _part('clone')
        _box(other)
        other.apply_display_state_table(dumped)
        assert other.display_states == ('Exploded',)
        assert other.active_display_state == 'Exploded'
        state = other.display_state('Exploded')
        assert state.visibility == {'Pad': False}
        assert state.color == {'Pad': (1.0, 0.25, 0.0)}

    def test_old_payload_is_noop(self):
        part = _part()
        _box(part)
        part.apply_display_state_table(None)
        part.apply_display_state_table({})
        assert part.display_states == ()
        assert part.active_display_state is None

    def test_format_greater_than_one_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='not supported'):
            part.apply_display_state_table({
                'version': DISPLAY_STATE_FORMAT + 1,
                'states': [{'name': 'Exploded'}],
            })
        assert part.display_states == ()

    def test_unknown_active_in_table_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='was not found'):
            part.apply_display_state_table({
                'version': 1,
                'active': 'Ghost',
                'states': [{'name': 'Exploded'}],
            })

    def test_pickle_round_trip(self):
        part = _part()
        _box(part)
        part.display_state(
            'Exploded', visibility={'Pad': False}, color={'Pad': (0, 0, 1)})
        loaded = pickle.loads(pickle.dumps(part))
        assert loaded.display_states == ('Exploded',)
        assert loaded.active_display_state == 'Exploded'
        assert loaded.display_state('Exploded').color['Pad'] == (0.0, 0.0, 1.0)

    def test_old_pickle_without_display_fields_loads(self):
        part = _part()
        _box(part)
        state = part.__dict__.copy()
        state.pop('_display_states', None)
        state.pop('_active_display_state', None)
        clone = Part.__new__(Part)
        clone.__setstate__(state)
        assert clone.display_states == ()
        assert clone.active_display_state is None

    def test_display_state_does_not_move_geometry_hash(self):
        part = _part()
        _box(part)
        before = part_geometry_hash(part)
        part.display_state(
            'Exploded', visibility={'Pad': False}, color={'Pad': (1, 0, 0)})
        assert part_geometry_hash(part) == before

    def test_kenforma_file_round_trip(self, tmp_path):
        source = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='block',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 10.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='outline',
    )
    return sk

part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
part.display_state(
    'Exploded',
    visibility={'Pad': False},
    color={'Pad': (1.0, 0.0, 0.0)},
)
"""
        path = tmp_path / 'states.kenforma'
        path.write_text(source, encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.part is not None
        assert first.part.active_display_state == 'Exploded'
        second = KenformaRunner().run(str(path))
        assert second.success and second.part is not None
        assert second.part.display_state('Exploded').visibility == {'Pad': False}
        assert part_geometry_hash(first.part) == part_geometry_hash(second.part)
