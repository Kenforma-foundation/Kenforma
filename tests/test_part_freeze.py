"""Part.freeze / unfreeze: rebuild counter, refusals, save/load."""

from __future__ import annotations

import pickle

import pytest

from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import FeatureStatus, Material, Part
from kenforma.part._freeze import (
    FREEZE_BROKEN,
    FREEZE_EDIT,
    FREEZE_FORMAT,
    FREEZE_TABLE_BAD_VERSION,
)
from kenforma.part.feature_names import FeatureNameError, occurrence_of
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


def _part(name='block'):
    return Part(
        units=UnitSystem(length=mm, angle=degree),
        name=name,
        material=Material.aluminum(),
    )


def _box(part, *, size=10.0, depth=10.0, name='Pad', fillet=False):
    zero = 0.0 * mm
    side = size * mm

    @part.sketch(part.XY_plane, name=f'{name}_profile')
    def profile(sk, zero=zero, side=side):
        sk.polyline(
            [(zero, zero), (side, zero), (side, side), (zero, side)],
            name='outline',
        )
        return sk

    pad = part.extrude(profile, depth=depth * mm, name=name)
    fillet_feat = None
    if fillet:
        fillet_feat = part.fillet(
            part.named_face(f'{name}.top'),
            radius=1.0 * mm,
            name='Fillet3',
        )
    return pad, fillet_feat


class TestFreezeRebuildCounter:
    def test_freeze_skips_rebuild_counter(self):
        part = _part()
        _box(part)
        part.rebuild()
        assert part.get_feature('Pad').rebuild_count == 1
        part.freeze(after='Pad')
        part.rebuild()
        assert part.get_feature('Pad').rebuild_count == 1

    def test_unfreeze_rebuilds(self):
        part = _part()
        _box(part)
        part.rebuild()
        part.freeze(after='Pad')
        part.rebuild()
        assert part.get_feature('Pad').rebuild_count == 1
        part.unfreeze()
        part.rebuild()
        assert part.get_feature('Pad').rebuild_count == 2

    def test_later_feature_still_rebuilds(self):
        part = _part()
        _box(part, fillet=True)
        part.rebuild()
        part.freeze(after='Pad')
        before_pad = part.get_feature('Pad').rebuild_count
        before_fillet = part.get_feature('Fillet3').rebuild_count
        part.rebuild()
        assert part.get_feature('Pad').rebuild_count == before_pad
        assert part.get_feature('Fillet3').rebuild_count == before_fillet + 1


class TestFreezeRefusals:
    def test_unknown_feature_name(self):
        part = _part()
        _box(part)
        with pytest.raises(FeatureNameError, match='was not found'):
            part.freeze(after='NoSuchFeature')
        assert part.freeze_after is None

    def test_freezing_past_a_broken_feature(self):
        part = _part()
        _box(part, fillet=True)
        part.get_feature('Pad').status = FeatureStatus.ERROR
        with pytest.raises(ValueError, match=FREEZE_BROKEN.format(
                name='Fillet3', broken='Pad')):
            part.freeze(after='Fillet3')
        assert part.freeze_after is None

    def test_edit_frozen_feature_refuses_exactly(self):
        part = _part()
        _box(part, fillet=True)
        part.freeze(after='Pad')
        node = part.get_feature('Pad')
        with pytest.raises(ValueError, match=FREEZE_EDIT.format(name='Pad')):
            node.params['depth_si'] = 0.004
        assert node.params['depth_si'] == pytest.approx(0.010)

    def test_delete_frozen_feature_refuses(self):
        part = _part()
        _box(part)
        part.freeze(after='Pad')
        with pytest.raises(ValueError, match=FREEZE_EDIT.format(name='Pad')):
            part.delete_feature('Pad')


class TestFreezeSaveLoad:
    def test_to_dict_omitted_when_bar_is_down(self):
        part = _part()
        _box(part)
        dumped = part.to_dict()
        assert 'freeze' not in dumped

    def test_to_dict_round_trip(self):
        part = _part()
        _box(part, fillet=True)
        part.freeze(after='Fillet3')
        dumped = part.to_dict()
        assert dumped['freeze'] == {
            'version': FREEZE_FORMAT,
            'after': 'Fillet3',
        }
        other = _part('clone')
        _box(other, fillet=True)
        other.apply_freeze_table(dumped)
        assert other.freeze_after == 'Fillet3'
        node = other.get_feature('Pad')
        with pytest.raises(ValueError, match=FREEZE_EDIT.format(name='Pad')):
            node.params['depth_si'] = 0.001

    def test_old_payload_is_noop(self):
        part = _part()
        _box(part)
        part.apply_freeze_table(None)
        part.apply_freeze_table({})
        assert part.freeze_after is None

    def test_format_greater_than_one_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='not supported'):
            part.apply_freeze_table({'version': FREEZE_FORMAT + 1, 'after': 'Pad'})
        assert part.freeze_after is None
        assert FREEZE_FORMAT == 1
        assert 'expected 1' in FREEZE_TABLE_BAD_VERSION

    def test_pickle_round_trip(self):
        part = _part()
        _box(part, fillet=True)
        part.freeze(after='Fillet3')
        loaded = pickle.loads(pickle.dumps(part))
        assert loaded.freeze_after == 'Fillet3'
        with pytest.raises(ValueError, match=FREEZE_EDIT.format(name='Pad')):
            loaded.get_feature('Pad').params['depth_si'] = 0.001

    def test_old_pickle_without_freeze_fields_loads(self):
        part = _part()
        _box(part)
        state = part.__dict__.copy()
        state.pop('_freeze_after', None)
        state.pop('_frozen_geometry_ready', None)
        clone = Part.__new__(Part)
        clone.__setstate__(state)
        assert clone.freeze_after is None
        clone.get_feature('Pad').params['depth_si'] = 0.004
        assert clone.get_feature('Pad').params['depth_si'] == pytest.approx(0.004)

    def test_freeze_does_not_move_geometry_hash(self):
        part = _part()
        _box(part)
        before = part_geometry_hash(part)
        part.freeze(after='Pad')
        assert part_geometry_hash(part) == before

    def test_rebuild_count_stays_out_of_to_dict_and_hashes(self):
        part = _part()
        _box(part)
        part.rebuild()
        node = part.get_feature('Pad')
        assert node.rebuild_count >= 1
        dumped = part.to_dict()
        assert 'rebuild_count' not in dumped
        for feat in dumped['features']:
            assert 'rebuild_count' not in feat
            assert 'rebuild_count' not in (feat.get('params') or {})
        before = part_geometry_hash(part)
        node.rebuild_count = node.rebuild_count + 17
        assert part_geometry_hash(part) == before


class TestFreezeThroughIndexNumbering:
    def test_freeze_through_matches_occurrence_with_suppressed_prefix(self):
        part = _part()
        _box(part, name='Pad')
        _box(part, name='Mid')
        _box(part, name='Cap')
        part.suppress('Mid')
        part.freeze(after='Cap')
        cap = part.get_feature('Cap')
        mid = part.get_feature('Mid')
        through = part._freeze_through_index()
        assert through == occurrence_of(part, cap)
        assert occurrence_of(part, mid) < through


class TestFreezeCacheInvalidation:
    def test_prefix_hash_mismatch_drops_cache(self):
        from kenforma.part._freeze import _FROZEN_SOLIDS

        part = _part()
        _box(part)
        part.freeze(after='Pad')
        through = part._freeze_through_index()
        _FROZEN_SOLIDS[part] = (through, 'stale-prefix-hash', object())
        assert part._frozen_solid() is None
        assert part not in _FROZEN_SOLIDS

    def test_bar_move_drops_cache(self):
        from kenforma.part._freeze import _FROZEN_SOLIDS

        part = _part()
        _box(part, fillet=True)
        part.freeze(after='Fillet3')
        _FROZEN_SOLIDS[part] = (0, 'dummy', object())
        part.freeze(after='Pad')
        assert part not in _FROZEN_SOLIDS

    def test_invalidate_hook_on_frozen_feature(self):
        from kenforma.part._freeze import _FROZEN_SOLIDS

        part = _part()
        _box(part)
        part.freeze(after='Pad')
        _FROZEN_SOLIDS[part] = (0, 'dummy', object())
        part._invalidate_frozen_if_feature(part.get_feature('Pad'))
        assert part not in _FROZEN_SOLIDS


class TestFreezeKenformaRoundTrip:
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
part.freeze(after='Pad')
"""
        path = tmp_path / 'frozen.kenforma'
        path.write_text(source, encoding='utf-8')
        first = KenformaRunner().run(str(path))
        assert first.success and first.part is not None
        assert first.part.freeze_after == 'Pad'
        second = KenformaRunner().run(str(path))
        assert second.success and second.part is not None
        assert second.part.freeze_after == 'Pad'
        assert part_geometry_hash(first.part) == part_geometry_hash(second.part)
