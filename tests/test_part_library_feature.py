"""Part.insert_library_feature: refusals and save/load (no OCC)."""

from __future__ import annotations

import pickle

import pytest

from kenforma.export._step.errors import FeatureBuildError
from kenforma.geometry.hashing import part_geometry_hash
from kenforma.part import FeatureNode, Material, Part, ReferencePlane
from kenforma.part._library import (
    LIBRARY_FEATURE_FORMAT,
    LIBRARY_INVALID,
    LIBRARY_MISSING,
    LIBRARY_NOT_PLANAR,
    LIBRARY_UNMAPPED_REF,
    _remap_library_nodes,
)
from kenforma.sketch import SketchPlane
from kenforma.units import UnitSystem, degree, mm


def _part(name='host'):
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


def _library_source():
    return """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='lib_boss',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=5.0 * mm, name='LibBoss')
"""


class TestLibraryRefusals:
    def test_missing_file(self, tmp_path):
        part = _part()
        _box(part)
        missing = tmp_path / 'nope.kenforma'
        with pytest.raises(FileNotFoundError, match=LIBRARY_MISSING.format(
                path=str(missing))):
            part.insert_library_feature(missing, at='Pad.top')

    def test_invalid_fragment(self, tmp_path):
        part = _part()
        _box(part)
        bad = tmp_path / 'empty.kenforma'
        bad.write_text('x = 1\n', encoding='utf-8')
        with pytest.raises(ValueError, match=LIBRARY_INVALID.format(
                path=str(bad))):
            part.insert_library_feature(bad, at='Pad.top')

    def test_face_not_planar(self, tmp_path, monkeypatch):
        part = _part()
        _box(part)
        lib = tmp_path / 'boss.kenforma'
        lib.write_text(_library_source(), encoding='utf-8')

        def _boom(*_a, **_k):
            raise FeatureBuildError('not a plane')

        monkeypatch.setattr(part, 'plane_from_face', _boom)
        with pytest.raises(ValueError, match=LIBRARY_NOT_PLANAR.format(
                face='Pad.top')):
            part.insert_library_feature(lib, at='Pad.top')


class TestLibraryInsertAndSave:
    def test_insert_adds_features(self, tmp_path):
        part = _part()
        _box(part)
        lib = tmp_path / 'boss.kenforma'
        lib.write_text(_library_source(), encoding='utf-8')
        inserted = part.insert_library_feature(lib, at='Pad.top')
        names = [node.name for node in inserted]
        assert 'LibBoss' in names or any('LibBoss' in n for n in names)
        assert part.library_feature_table()['version'] == LIBRARY_FEATURE_FORMAT
        assert part.library_feature_table()['inserts'][0]['at'] == 'Pad.top'

    def test_to_dict_omitted_when_empty(self):
        part = _part()
        _box(part)
        assert 'library_features' not in part.to_dict()

    def test_table_round_trip(self, tmp_path):
        part = _part()
        _box(part)
        lib = tmp_path / 'boss.kenforma'
        lib.write_text(_library_source(), encoding='utf-8')
        part.insert_library_feature(lib, at='Pad.top')
        dumped = part.to_dict()
        other = _part('clone')
        _box(other)
        other.apply_library_feature_table(dumped)
        assert other.library_feature_table()['inserts'][0]['at'] == 'Pad.top'

    def test_old_payload_is_noop(self):
        part = _part()
        _box(part)
        part.apply_library_feature_table(None)
        part.apply_library_feature_table({})
        assert part.library_feature_table() == {}

    def test_format_greater_than_one_refuses(self):
        part = _part()
        _box(part)
        with pytest.raises(ValueError, match='not supported'):
            part.apply_library_feature_table({
                'version': LIBRARY_FEATURE_FORMAT + 1,
                'inserts': [],
            })

    def test_pickle_round_trip(self, tmp_path):
        part = _part()
        _box(part)
        lib = tmp_path / 'boss.kenforma'
        lib.write_text(_library_source(), encoding='utf-8')
        part.insert_library_feature(lib, at='Pad.top')
        loaded = pickle.loads(pickle.dumps(part))
        assert loaded.library_feature_table()['inserts'][0]['at'] == 'Pad.top'
        assert loaded.get_feature('LibBoss') is not None or any(
            'LibBoss' in getattr(n, 'name', '') for n in loaded._features)

    def test_old_pickle_without_library_fields_loads(self):
        part = _part()
        _box(part)
        state = part.__dict__.copy()
        state.pop('_library_inserts', None)
        clone = Part.__new__(Part)
        clone.__setstate__(state)
        assert clone.library_feature_table() == {}
        assert clone.get_feature('Pad') is not None


def _library_with_fillet():
    return """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='lib_boss',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=5.0 * mm, name='Boss')
part.fillet(part.named_face('Boss.top'), radius=0.5 * mm, name='TopRound')
"""


def _library_with_ghost_ref():
    return """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm

part = Part(
    name='lib_boss',
    units=UnitSystem('mm', 'degree'),
    material=Material.aluminum(),
    registry=ColorRegistry(),
)
side = 5.0 * mm
zero = 0.0 * mm

@part.sketch(part.XY_plane, name='boss_profile')
def boss_profile(sk):
    sk.polyline(
        [(zero, zero), (side, zero), (side, side), (zero, side)],
        name='boss_outline',
    )
    return sk

part.extrude(boss_profile, depth=5.0 * mm, name='LibBoss')
part.fillet(part.named_face('LibBoss.top'), radius=0.5 * mm, name='TopRound')
part.get_feature('TopRound').params['selector'] = 'Ghost.top'
"""


class TestLibraryNameRefRemap:
    def test_clash_remaps_inserted_refs_and_leaves_host(self, tmp_path):
        part = _part()
        host_boss = _box(part, name='Boss')
        host_depth = host_boss.params.get('depth_si')
        host_ids = {id(node) for node in part._features}
        lib = tmp_path / 'boss.kenforma'
        lib.write_text(_library_with_fillet(), encoding='utf-8')
        inserted = part.insert_library_feature(
            lib, at='Boss.top', name='Lib')
        assert part.get_feature('Boss') is host_boss
        assert host_boss.params.get('depth_si') == host_depth
        assert {id(node) for node in part._features if id(node) in host_ids} == host_ids
        inserted_names = {node.name for node in inserted}
        assert 'Boss' not in inserted_names
        fillet = next(node for node in inserted if node.kind == 'fillet')
        selector = (fillet.params or {}).get('selector')
        assert selector != 'Boss.top'
        assert isinstance(selector, str) and selector.endswith('.top')
        stem = selector[: -len('.top')]
        inserted_boss = next(
            node for node in inserted if node.name == stem)
        assert inserted_boss is not host_boss
        assert inserted_boss.kind == 'extrude'
        sketch = next(node for node in inserted if node.kind == 'extrude')
        sketch_ref = (sketch.params or {}).get('sketch')
        sketch_name = getattr(sketch_ref, 'name', sketch_ref)
        assert sketch_name != 'boss_profile'
        assert any(node.name == sketch_name for node in inserted)

    def test_unmapped_ref_refuses(self):
        host_names = {'HostPad'}
        nodes = [
            FeatureNode(name='lib_profile', kind='sketch', params={}),
            FeatureNode(
                name='LibBoss', kind='extrude',
                params={'sketch': 'lib_profile'},
            ),
            FeatureNode(
                name='TopRound', kind='fillet',
                params={'selector': 'HostPad.top', 'selector_kind': 'face'},
            ),
        ]
        with pytest.raises(ValueError, match='cannot be remapped'):
            _remap_library_nodes(
                nodes, None, 'Lib', set(host_names),
                allowed_refs={'Other.top'},
            )
        assert LIBRARY_UNMAPPED_REF.format(ref='HostPad.top')

    def test_unmatched_ref_refuses(self):
        nodes = [
            FeatureNode(name='lib_profile', kind='sketch', params={}),
            FeatureNode(
                name='LibBoss', kind='extrude',
                params={'sketch': 'lib_profile'},
            ),
            FeatureNode(
                name='TopRound', kind='fillet',
                params={'selector': 'Ghost.top', 'selector_kind': 'face'},
            ),
        ]
        with pytest.raises(ValueError, match='cannot be remapped'):
            _remap_library_nodes(
                nodes, None, 'Lib', {'Pad'}, allowed_refs={'Pad.top'},
            )
        assert LIBRARY_UNMAPPED_REF.format(ref='Ghost.top')

    def test_insert_unmapped_ref_leaves_host(self, tmp_path):
        part = _part()
        host = _box(part)
        before = {
            'names': [node.name for node in part._features],
            'ids': [id(node) for node in part._features],
            'params': [dict(node.params) for node in part._features],
            'hash': part_geometry_hash(part),
            'counters': dict(part._counters),
            'inserts': list(part._library_inserts),
        }
        lib = tmp_path / 'ghost.kenforma'
        lib.write_text(_library_with_ghost_ref(), encoding='utf-8')
        with pytest.raises(ValueError, match='cannot be remapped'):
            part.insert_library_feature(lib, at='Pad.top')
        assert [node.name for node in part._features] == before['names']
        assert [id(node) for node in part._features] == before['ids']
        assert [dict(node.params) for node in part._features] == before['params']
        assert part.get_feature('Pad') is host
        assert part_geometry_hash(part) == before['hash']
        assert dict(part._counters) == before['counters']
        assert list(part._library_inserts) == before['inserts']
        assert part.library_feature_table() == {}

    def test_reference_plane_source_face_remapped(self):
        plane = ReferencePlane(
            'on_boss', SketchPlane.XY, source_face='Boss.top')
        nodes = [
            FeatureNode(name='boss_profile', kind='sketch', params={}),
            FeatureNode(
                name='Boss', kind='extrude',
                params={'sketch': 'boss_profile'},
            ),
            FeatureNode(
                name='OnTop', kind='sketch',
                params={'plane_obj': plane, 'plane': 'XY_plane'},
            ),
        ]
        out = _remap_library_nodes(
            nodes, None, 'Lib', {'Boss'}, allowed_refs=set())
        sketch = next(node for node in out if 'OnTop' in node.name)
        placed = (sketch.params or {}).get('plane_obj')
        assert getattr(placed, 'source_face', None) == 'Lib_Boss.top'
        assert placed is not plane

    def test_reference_plane_unmapped_source_face_refuses(self):
        plane = ReferencePlane(
            'on_ghost', SketchPlane.XY, source_face='Ghost.top')
        nodes = [
            FeatureNode(name='boss_profile', kind='sketch', params={}),
            FeatureNode(
                name='LibBoss', kind='extrude',
                params={'sketch': 'boss_profile'},
            ),
            FeatureNode(
                name='OnTop', kind='sketch',
                params={'plane_obj': plane, 'plane': 'XY_plane'},
            ),
        ]
        with pytest.raises(ValueError, match='cannot be remapped'):
            _remap_library_nodes(
                nodes, None, 'Lib', {'Pad'}, allowed_refs={'Pad.top'},
            )
