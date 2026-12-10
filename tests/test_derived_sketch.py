"""Derived / shared sketch: API, refusals, save/load, hashes."""

from __future__ import annotations

import json
import pickle
import struct
import zlib
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.hashing import GEOMETRY_HASH_VERSION, part_geometry_hash
from kenforma.geometry.reference import ReferenceGeometryError
from kenforma.part import (
    PART_READER_DERIVED_SKETCH,
    PART_READER_PICTURE,
    PART_READER_REPLACE,
    PART_READER_VERSION,
    Material,
    Part,
    dump_min_reader,
    require_min_reader,
)
from kenforma.export._step.errors import FeatureBuildError
from kenforma.part.feature_names import OccurrenceFeatureIndex
from kenforma.part._derived_sketch import (
    CANNOT_DELETE_SOURCE,
    CANNOT_DERIVE_3D,
    CHAIN_CYCLE,
    DUPLICATE_NAME,
    NEEDS_ON,
    NEEDS_SKETCH,
    SELF_CYCLE,
    SKETCH_NOT_FOUND,
    SOURCE_GONE,
    sync_derived_sketches,
)
from kenforma.part.active import skipped_dependents
from kenforma.sketch import Sketch
from kenforma.units import UnitSystem, degree, mm


def _part(name: str = 'derived') -> Part:
    return Part(
        name=name,
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )


def _square(part, plane, name: str, side=10.0):
    @part.sketch(plane, name=name)
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (side * mm, 0 * mm),
            (side * mm, side * mm),
            (0 * mm, side * mm),
        ], name='outline')
        return sk
    return profile()


def test_derived_sketch_copies_onto_other_plane():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    assert isinstance(derived, Sketch)
    assert derived.name == 'OnXZ'
    assert derived.plane.value == 'XZ'
    node = part.features[-1]
    assert node.kind == 'derived_sketch'
    assert node.name == 'OnXZ'
    assert node.params['derived_from'] == 'PadProfile'
    assert 'on' not in node.params
    assert node.params['plane'] == 'XZ_plane'
    assert len(derived._polylines) == 1
    outline = next(iter(derived._polylines.values()))
    src_outline = next(iter(src._polylines.values()))
    assert list(outline._points_si) == list(src_outline._points_si)


def test_derived_sketch_accepts_name_and_wrapper():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    by_name = part.derived_sketch('PadProfile', on=part.YZ_plane, name='ByName')
    assert by_name.name == 'ByName'
    by_wrapper = part.derived_sketch(src, on=part.XZ_plane, name='ByWrapper')
    assert by_wrapper.name == 'ByWrapper'
    node = next(f for f in part.features if f.name == 'PadProfile')
    by_node = part.derived_sketch(node, on=part.XY_plane, name='ByNode')
    assert by_node.name == 'ByNode'


def test_derived_onto_named_face_stores_on():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile', side=40.0)
    part.extrude(src, depth=8 * mm, name='Pad')
    derived = part.derived_sketch(
        src, on='Pad.top', name='OnTop',
    )
    node = next(f for f in part.features if f.name == 'OnTop')
    assert node.params['on'] == 'Pad.top'
    assert node.params['derived_from'] == 'PadProfile'
    assert derived.name == 'OnTop'
    face = part.named_face('Pad.top')
    again = part.derived_sketch(src, on=face, name='OnTopFace')
    face_node = next(f for f in part.features if f.name == 'OnTopFace')
    assert face_node.params['on'] == 'Pad.top'
    assert again.name == 'OnTopFace'


def test_refusal_messages_are_exact():
    part = _part()
    _square(part, part.XY_plane, 'PadProfile')
    with pytest.raises(TypeError) as caught:
        part.derived_sketch(1, on=part.XZ_plane)
    assert str(caught.value) == NEEDS_SKETCH.format(got='int')

    with pytest.raises(ValueError) as caught:
        part.derived_sketch('Missing', on=part.XZ_plane)
    assert str(caught.value) == SKETCH_NOT_FOUND.format(name='Missing')

    with pytest.raises(TypeError) as caught:
        part.derived_sketch('PadProfile', on=None)
    assert str(caught.value) == NEEDS_ON.format(got='NoneType')

    with pytest.raises(TypeError) as caught:
        part.derived_sketch('PadProfile', on=12)
    assert str(caught.value) == NEEDS_ON.format(got='int')

    part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')
    with pytest.raises(ValueError) as caught:
        part.derived_sketch('PadProfile', on=part.YZ_plane, name='OnXZ')
    assert str(caught.value) == DUPLICATE_NAME.format(name='OnXZ')


def test_cannot_derive_from_3d_sketch():
    part = _part()
    sk3 = part.sketch_3d(name='Path3D')
    with pytest.raises(TypeError) as caught:
        part.derived_sketch(sk3, on=part.XY_plane)
    assert str(caught.value) == CANNOT_DERIVE_3D.format(name='Path3D')
    with pytest.raises(TypeError) as caught:
        part.derived_sketch('Path3D', on=part.XY_plane)
    assert str(caught.value) == CANNOT_DERIVE_3D.format(name='Path3D')
    node = next(f for f in part.features if f.kind == 'sketch_3d')
    with pytest.raises(TypeError) as caught:
        part.derived_sketch(node, on=part.XY_plane)
    assert str(caught.value) == CANNOT_DERIVE_3D.format(name='Path3D')


def test_stock_plane_omits_on_key():
    part = _part()
    _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')
    node = next(f for f in part.features if f.name == 'OnXZ')
    assert 'on' not in node.params
    assert set(node.params) == {
        'derived_from', 'plane', 'plane_offset', 'plane_obj', 'sketch',
    }


def test_sketch_dict_and_part_pickle_not_a_part_json_reload():
    part = _part('save')
    src = _square(part, part.XY_plane, 'PadProfile')
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    payload = derived.to_dict()
    restored = Sketch.from_dict(payload, units=part._units)
    assert restored.name == 'OnXZ'
    assert restored.plane.value == 'XZ'
    assert len(restored._polylines) == 1

    dumped = part.to_dict()
    text = json.dumps(dumped)
    loaded = json.loads(text)
    assert loaded['min_reader'] == PART_READER_DERIVED_SKETCH
    node = next(row for row in loaded['features'] if row['kind'] == 'derived_sketch')
    sketch = node['params']['sketch']
    assert isinstance(sketch, dict)
    assert sketch['name'] == 'OnXZ'
    assert node['params']['derived_from'] == 'PadProfile'
    require_min_reader(dumped)
    again = Sketch.from_dict(sketch, units=part._units)
    assert again.name == 'OnXZ'

    pickled = pickle.loads(pickle.dumps(part))
    loaded_node = next(f for f in pickled.features if f.kind == 'derived_sketch')
    sk_loaded = loaded_node.params['sketch']
    assert sk_loaded.name == 'OnXZ'
    assert loaded_node.params['derived_from'] == 'PadProfile'
    assert part_geometry_hash(part) == part_geometry_hash(pickled)


def test_old_save_without_derived_sketch_loads():
    part = _part('legacy')
    src = _square(part, part.XY_plane, 'box')
    part.extrude(src, depth=5 * mm, name='Block')
    blob = pickle.dumps(part)
    loaded = pickle.loads(blob)
    assert loaded.n_features == 2
    assert all(f.kind != 'derived_sketch' for f in loaded.features)
    assert dump_min_reader(part) is None
    assert 'min_reader' not in part.to_dict()
    assert GEOMETRY_HASH_VERSION == 1
    assert part_geometry_hash(part) == part_geometry_hash(loaded)


def test_existing_example_hash_unchanged():
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run('examples/filleted_block.kenforma')
    assert result.success
    digest = part_geometry_hash(result.part)
    assert digest == (
        'sha256:13add38db0dd1e9705be4ea89378816b1cda5730c748d081d87b0eb3472945a1'
    )
    assert GEOMETRY_HASH_VERSION == 1


def test_derived_sketch_hash_only_when_present():
    empty = _part('plain')
    src = _square(empty, empty.XY_plane, 'box', side=8.0)
    empty.extrude(src, depth=4 * mm, name='Block')
    plain_hash = part_geometry_hash(empty)

    with_derived = _part('with_derived')
    src2 = _square(with_derived, with_derived.XY_plane, 'box', side=8.0)
    with_derived.extrude(src2, depth=4 * mm, name='Block')
    with_derived.derived_sketch(src2, on=with_derived.XZ_plane, name='OnXZ')
    digest = part_geometry_hash(with_derived)
    assert digest != plain_hash
    assert digest.startswith('sha256:')
    assert dump_min_reader(empty) is None
    assert dump_min_reader(with_derived) == PART_READER_DERIVED_SKETCH


def test_old_reader_refuses_derived_sketch_dump(monkeypatch):
    part = _part('save')
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    payload = part.to_dict()
    assert payload['min_reader'] == PART_READER_DERIVED_SKETCH
    require_min_reader(payload)
    import kenforma.part as part_mod
    monkeypatch.setattr(part_mod, 'PART_READER_VERSION', 2)
    with pytest.raises(ReferenceGeometryError) as caught:
        require_min_reader(payload)
    assert caught.value.code == 'min_reader'


def test_part_reader_feature_constants_are_distinct_and_dump_is_max():
    """QA2 6630641581 A1."""
    import kenforma.part as part_mod

    feature_readers = {
        name: getattr(part_mod, name)
        for name in dir(part_mod)
        if name.startswith('PART_READER_') and name != 'PART_READER_VERSION'
    }
    values = list(feature_readers.values())
    assert len(values) == len(set(values))
    assert PART_READER_DERIVED_SKETCH > 3
    assert PART_READER_VERSION > 3
    assert PART_READER_DERIVED_SKETCH != PART_READER_REPLACE
    assert PART_READER_VERSION == max(values)
    assert feature_readers['PART_READER_PICTURE'] == PART_READER_PICTURE == 4
    assert {3, 4, 5} <= set(values)

    part = _part('qa2')

    @part.sketch(part.XY_plane, name='PadProfile')
    def profile(sk):
        a = sk.point(0 * mm, 0 * mm)
        b = sk.point(10 * mm, 0 * mm)
        c = sk.point(10 * mm, 10 * mm)
        d = sk.point(0 * mm, 10 * mm)
        ab = sk.line(a, b)
        extra = sk.line(a, b, name='AB2')
        sk.line(b, c)
        sk.line(c, d)
        sk.line(d, a)
        sk.replace_entity(ab, extra)
        return sk

    profile()
    part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')
    used = (PART_READER_REPLACE, PART_READER_DERIVED_SKETCH)
    assert dump_min_reader(part) == max(used)


def _write_png(path: Path, width: int = 2, height: int = 2, rgb=(255, 0, 0)):
    """Filter-0 8-bit RGB PNG."""
    row = bytes(rgb) * width
    raw = b''.join(b'\x00' + row for _ in range(height))

    def chunk(tag, data):
        crc = zlib.crc32(tag + data) & 0xffffffff
        return struct.pack('>I', len(data)) + tag + data + struct.pack('>I', crc)

    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n'
        + chunk(b'IHDR', ihdr)
        + chunk(b'IDAT', zlib.compress(raw, 9))
        + chunk(b'IEND', b'')
    )
    return path


def test_picture_plus_derived_sketch_dumps_min_reader_5(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    _write_png(tmp_path / 'sq.png')
    part = _part('pictured')

    @part.sketch(part.XY_plane, name='PadProfile')
    def profile(sk):
        sk.polyline([
            (0 * mm, 0 * mm),
            (10 * mm, 0 * mm),
            (10 * mm, 10 * mm),
            (0 * mm, 10 * mm),
        ], name='outline')
        sk.picture('sq.png', (0 * mm, 0 * mm), 10 * mm, 0, name='Scan')
        return sk

    src = profile()
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    assert dump_min_reader(part) == PART_READER_DERIVED_SKETCH == 5
    assert dump_min_reader(part) == max(
        PART_READER_PICTURE, PART_READER_DERIVED_SKETCH,
    )
    dumped = part.to_dict()
    assert dumped['min_reader'] == 5


def test_derived_sketch_syncs_replace_ops():
    """Kernel blocker 5768997960: ``_replace_ops`` is copied on sync."""
    part = _part('replace_ops')

    @part.sketch(part.XY_plane, name='PadProfile')
    def profile(sk):
        a = sk.point(0 * mm, 0 * mm, name='A')
        b = sk.point(10 * mm, 0 * mm, name='B')
        c = sk.point(10 * mm, 10 * mm, name='C')
        d = sk.point(0 * mm, 10 * mm, name='D')
        sk.line(a, b, name='AB')
        sk.line(b, c, name='BC')
        sk.line(c, d, name='CD')
        sk.line(d, a, name='DA')
        return sk

    src = profile()
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    a = src.get_entity('A')
    b = src.get_entity('B')
    ab = src.get_entity('AB')
    ab2 = src.line(a, b, name='AB2')
    src.replace_entity(ab, ab2)
    ab3 = src.line(a, b, name='AB3')
    src.replace_entity(ab2, ab3)
    assert src.get_entity('AB') is ab3
    assert src.get_entity('AB2') is ab3

    sync_derived_sketches(part)

    replacement = derived.get_entity('AB3')
    assert replacement is not None
    assert derived.get_entity('AB') is replacement
    assert derived.get_entity('AB2') is replacement

    dumped = json.loads(json.dumps(derived.to_dict()))
    loaded = Sketch.from_dict(dumped, units=part._units)
    end = loaded.get_entity('AB3')
    assert end is not None
    assert loaded.get_entity('AB') is end
    assert loaded.get_entity('AB2') is end
    assert dumped['replacements'] == [
        {'old': 'AB', 'new': 'AB2'},
        {'old': 'AB2', 'new': 'AB3'},
    ]


def test_suppress_source_skips_derived():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    part.suppress('PadProfile')
    skipped = {node.name: why for node, why in skipped_dependents(part)}
    assert 'OnXZ' in skipped


def test_derived_of_derived():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    mid = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    end = part.derived_sketch(mid, on=part.YZ_plane, name='OnYZ')
    node = next(f for f in part.features if f.name == 'OnYZ')
    assert node.params['derived_from'] == 'OnXZ'
    assert end.plane.value == 'YZ'


def _assert_refusal_leaves_part(part, exc_type, message, call):
    before = part.to_dict()
    counters = dict(part._counters)
    names = [feature.name for feature in part.features]
    with pytest.raises(exc_type) as caught:
        call()
    assert str(caught.value) == message
    assert part.to_dict() == before
    assert part._counters == counters
    assert [feature.name for feature in part.features] == names


def test_each_refusal_leaves_part_unchanged():
    part = _part()
    _square(part, part.XY_plane, 'PadProfile')
    _assert_refusal_leaves_part(
        part, TypeError, NEEDS_SKETCH.format(got='int'),
        lambda: part.derived_sketch(1, on=part.XZ_plane),
    )
    _assert_refusal_leaves_part(
        part, ValueError, SKETCH_NOT_FOUND.format(name='Missing'),
        lambda: part.derived_sketch('Missing', on=part.XZ_plane),
    )
    _assert_refusal_leaves_part(
        part, TypeError, NEEDS_ON.format(got='NoneType'),
        lambda: part.derived_sketch('PadProfile', on=None),
    )
    _assert_refusal_leaves_part(
        part, TypeError, NEEDS_ON.format(got='int'),
        lambda: part.derived_sketch('PadProfile', on=12),
    )
    part.derived_sketch('PadProfile', on=part.XZ_plane, name='OnXZ')
    _assert_refusal_leaves_part(
        part, ValueError, DUPLICATE_NAME.format(name='OnXZ'),
        lambda: part.derived_sketch('PadProfile', on=part.YZ_plane, name='OnXZ'),
    )
    sk3 = part.sketch_3d(name='Path3D')
    _assert_refusal_leaves_part(
        part, TypeError, CANNOT_DERIVE_3D.format(name='Path3D'),
        lambda: part.derived_sketch(sk3, on=part.XY_plane),
    )


def test_bad_face_string_leaves_part_unchanged():
    part = _part()
    _square(part, part.XY_plane, 'PadProfile')
    before = part.to_dict()
    counters = dict(part._counters)
    with pytest.raises(KeyError):
        part.derived_sketch('PadProfile', on='NoSuchFace')
    assert part.to_dict() == before
    assert part._counters == counters


def test_foreign_part_sketch_is_refused():
    other = _part('other')
    foreign = _square(other, other.XY_plane, 'PadProfile')
    part = _part()
    _assert_refusal_leaves_part(
        part, ValueError, SKETCH_NOT_FOUND.format(name='PadProfile'),
        lambda: part.derived_sketch(foreign, on=part.XZ_plane, name='OnXZ'),
    )
    orphan = Sketch(name='Orphan')
    _assert_refusal_leaves_part(
        part, ValueError, SKETCH_NOT_FOUND.format(name='Orphan'),
        lambda: part.derived_sketch(orphan, on=part.XZ_plane, name='OnXZ'),
    )
    foreign_node = next(f for f in other.features if f.name == 'PadProfile')
    _assert_refusal_leaves_part(
        part, ValueError, SKETCH_NOT_FOUND.format(name='PadProfile'),
        lambda: part.derived_sketch(foreign_node, on=part.XZ_plane, name='OnXZ'),
    )


def test_source_edit_propagates_on_rebuild():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile', side=10.0)
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    outline = next(iter(src._polylines.values()))
    outline._points_si = [
        (0.0, 0.0), (0.02, 0.0), (0.02, 0.02), (0.0, 0.02),
    ]
    stale = next(iter(derived._polylines.values()))
    assert stale._points_si[1][0] == pytest.approx(0.01)
    before_hash = part_geometry_hash(part)
    sync_derived_sketches(part)
    assert derived is next(
        f for f in part.features if f.name == 'OnXZ'
    ).params['sketch']
    fresh = next(iter(derived._polylines.values()))
    assert fresh._points_si[1][0] == pytest.approx(0.02)
    assert part_geometry_hash(part) != before_hash


def test_renaming_source_updates_derived_from():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    src_node = next(f for f in part.features if f.name == 'PadProfile')
    src_node.name = 'Renamed'
    src._name = 'Renamed'
    node = next(f for f in part.features if f.name == 'OnXZ')
    assert node.params['derived_from'] == 'Renamed'
    sync_derived_sketches(part)
    fresh = next(iter(node.params['sketch']._polylines.values()))
    assert len(fresh._points_si) == 4


def test_dangling_derived_from_refuses_rebuild():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    node = next(f for f in part.features if f.name == 'OnXZ')
    node.params['derived_from'] = 'Gone'
    with pytest.raises(FeatureBuildError) as caught:
        sync_derived_sketches(part)
    assert str(caught.value) == SOURCE_GONE.format(name='OnXZ', source='Gone')


def test_fail_closed_sync_records_dangling_without_raising():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    node = next(f for f in part.features if f.name == 'OnXZ')
    node.params['derived_from'] = 'Gone'
    failures = sync_derived_sketches(part, fail_closed=True)
    assert len(failures) == 1
    assert failures[0][0].name == 'OnXZ'
    assert str(failures[0][1]) == SOURCE_GONE.format(name='OnXZ', source='Gone')


def test_delete_source_is_refused():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    _assert_refusal_leaves_part(
        part, FeatureBuildError,
        CANNOT_DELETE_SOURCE.format(name='PadProfile', derived='OnXZ'),
        lambda: part.delete_feature('PadProfile'),
    )


def test_missing_source_on_rebuild_and_load_refuses():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    src_node = next(f for f in part.features if f.name == 'PadProfile')
    part._features.remove(src_node)
    part._feature_index = OccurrenceFeatureIndex(part._features)
    with pytest.raises(FeatureBuildError) as caught:
        sync_derived_sketches(part)
    assert str(caught.value) == SOURCE_GONE.format(
        name='OnXZ', source='PadProfile',
    )
    blob = pickle.dumps(part)
    with pytest.raises(FeatureBuildError) as caught:
        pickle.loads(blob)
    assert str(caught.value) == SOURCE_GONE.format(
        name='OnXZ', source='PadProfile',
    )


def test_derived_cannot_reference_itself():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    node = next(f for f in part.features if f.name == 'OnXZ')
    node.params['derived_from'] = 'OnXZ'
    with pytest.raises(FeatureBuildError) as caught:
        sync_derived_sketches(part)
    assert str(caught.value) == SELF_CYCLE.format(name='OnXZ')


def test_derived_chain_cycle_is_refused():
    part = _part()
    src = _square(part, part.XY_plane, 'PadProfile')
    mid = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    part.derived_sketch(mid, on=part.YZ_plane, name='OnYZ')
    on_xz = next(f for f in part.features if f.name == 'OnXZ')
    on_xz.params['derived_from'] = 'OnYZ'
    with pytest.raises(FeatureBuildError) as caught:
        sync_derived_sketches(part)
    assert str(caught.value) == CHAIN_CYCLE.format(name='OnXZ', source='OnYZ')


def _xz_square_extrude(name: str, *, derived: bool):
    part = _part(name)
    if derived:
        src = _square(part, part.XY_plane, 'PadProfile', side=10.0)
        profile = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    else:
        profile = _square(part, part.XZ_plane, 'OnXZ', side=10.0)
    part.extrude(profile, depth=5 * mm, name='Wall')
    return part


def test_derived_sketch_extrude_matches_regular_xz_glsl():
    import numpy as np
    from kenforma.gpu.glsl_eval import compile_part_field
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    derived_part = _xz_square_extrude('glsl_derived', derived=True)
    regular_part = _xz_square_extrude('glsl_regular', derived=False)
    derived_compiler = GlslSdfCompiler()
    regular_compiler = GlslSdfCompiler()
    derived_compiler.compile(derived_part)
    regular_compiler.compile(regular_part)
    assert derived_compiler.last_undrawn == []
    assert regular_compiler.last_undrawn == []
    field_d = compile_part_field(derived_part)
    field_r = compile_part_field(regular_part)
    pts = np.array([
        [0.005, 0.0025, 0.005],
        [0.005, 0.0200, 0.005],
        [0.005, -0.0025, 0.005],
        [0.015, 0.0025, 0.005],
        [0.005, 0.0025, 0.015],
        [0.005, 0.0025, -0.005],
        [0.005, 0.0040, 0.005],
    ], dtype=float)
    np.testing.assert_allclose(field_d(pts), field_r(pts), atol=1e-6)


def _break_derived_from(part, name: str, source: str):
    node = next(feature for feature in part.features if feature.name == name)
    node.params['derived_from'] = source
    return node


@pytest.mark.parametrize('source,message', [
    ('Gone', SOURCE_GONE.format(name='OnXZ', source='Gone')),
    ('OnXZ', SELF_CYCLE.format(name='OnXZ')),
])
def test_missing_or_cyclic_derived_from_fails_closed_in_glsl_compile(
        source, message):
    import numpy as np
    from kenforma.gpu.glsl_eval import compile_part_field
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    part = _part(f'glsl_fail_{source}')
    src = _square(part, part.XY_plane, 'PadProfile', side=10.0)
    part.extrude(src, depth=8 * mm, name='Pad')
    derived = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    part.extrude(derived, depth=5 * mm, name='Wall')
    _break_derived_from(part, 'OnXZ', source)
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert 'float sdf_scene' in glsl
    names = [item[0] for item in compiler.last_undrawn]
    assert 'OnXZ' in names
    assert 'Wall' in names
    assert any(item[2] == message for item in compiler.last_undrawn)
    field = compile_part_field(part)
    inside_pad = np.array([[0.005, 0.008, 0.004]])
    stale_wall = np.array([[0.005, 0.0025, 0.009]])
    assert float(field(inside_pad)[0]) < 0.0
    assert float(field(stale_wall)[0]) > 0.0


def test_chain_cycle_fails_closed_in_glsl_compile():
    from kenforma.ui.gl.compiler import GlslSdfCompiler

    part = _part('glsl_chain')
    src = _square(part, part.XY_plane, 'PadProfile')
    mid = part.derived_sketch(src, on=part.XZ_plane, name='OnXZ')
    part.derived_sketch(mid, on=part.YZ_plane, name='OnYZ')
    _break_derived_from(part, 'OnXZ', 'OnYZ')
    compiler = GlslSdfCompiler()
    glsl = compiler.compile(part)
    assert 'float sdf_scene' in glsl
    names = [item[0] for item in compiler.last_undrawn]
    assert 'OnXZ' in names
    assert any(
        item[2] == CHAIN_CYCLE.format(name='OnXZ', source='OnYZ')
        for item in compiler.last_undrawn
    )
