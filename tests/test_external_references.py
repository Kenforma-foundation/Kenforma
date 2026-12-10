from __future__ import annotations

import copy
import json
import pickle
from pathlib import Path

import numpy as np
import pytest

from kenforma.assembly import (
    ASSEMBLY_READER_VERSION, Assembly, ExternalReference,
    ExternalReferenceError, PartInstance,
)
from kenforma.assembly.external import (
    CODE_INVALID_ASSEMBLY, CODE_INVALID_COMPONENT, CODE_INVALID_ENTITY,
    CODE_MALFORMED, CODE_MIN_READER, CODE_NESTED_INSTANCE,
    CODE_SELF_REFERENCE, CODE_UNKNOWN_COMPONENT, CODE_UNKNOWN_ENTITY,
    dump_assembly_external_references, load_assembly_external_references,
    load_part_external_references, require_assembly_min_reader,
)
from kenforma.color import ColorRegistry
from kenforma.geometry.face_frame import named_face_frame
from kenforma.geometry.reference import ReferenceGeometryError
from kenforma.part import (
    PART_READER_EXTERNAL, PART_READER_VERSION, Material, Part,
    dump_min_reader, require_min_reader,
)
from kenforma.sketch import Sketch, SketchPlane
from kenforma.units import UnitSystem, degree, mm

_BOX = """\
from kenforma.color import ColorRegistry
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm
part = Part(name='{name}', units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(), registry=ColorRegistry())
z, s = 0.0 * mm, 10.0 * mm
@part.sketch(part.XY_plane, name='pad_profile')
def pad_profile(sk):
    sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='outline')
    return sk
part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
"""


def _units():
    return UnitSystem(length=mm, angle=degree)


def _box_part(name='block'):
    part = Part(name=name, units=_units(), material=Material.aluminum(),
                registry=ColorRegistry())
    z, s = 0.0 * mm, 10.0 * mm

    @part.sketch(part.XY_plane, name='pad_profile')
    def pad_profile(sk):
        sk.polyline([(z, z), (s, z), (s, s), (z, s)], name='outline')
        return sk

    part.extrude(pad_profile, depth=10.0 * mm, name='Pad')
    return part


def _bind(asm, part, name):
    inst = PartInstance(name, Path(f'{name}.kenforma'), part, asm._units)
    inst._assembly = asm
    inst._slot_index = len(asm._instances)
    asm._instances.append(inst)
    return inst


@pytest.fixture
def pair():
    asm = Assembly(name='asm', units=_units())
    host = _bind(asm, _box_part('host'), 'host_1')
    child = _bind(asm, _box_part('child'), 'child_1')
    sk = Sketch(plane=SketchPlane.XY, units=_units(), name='in_ctx')
    sk.owning_part = child.part
    return asm, host, child, sk


def test_public_api_and_stable_triple(pair):
    assert hasattr(Sketch, 'convert_external')
    assert PART_READER_VERSION >= PART_READER_EXTERNAL
    asm, host, child, _sk = pair

    @child.part.sketch(child.part.XY_plane, name='in_ctx')
    def in_ctx(sk):
        return sk.convert_external(asm, host, 'Pad.top')

    ref = in_ctx()
    assert isinstance(ref, ExternalReference)
    assert (ref.component_instance_id, ref.persistent_entity_id,
            ref.entity_kind) == (host.instance_id, 'Pad.top', 'face')
    assert ref.in_context and not ref.locked and not ref.broken
    np.testing.assert_allclose(ref.capture_transform, host.transform, atol=1e-12)
    assert child.part.external_references == (ref,)
    assert dump_min_reader(child.part) == PART_READER_EXTERNAL
    assert 'external_references' not in _box_part('plain').to_dict()


def test_refused_call_leaves_state_unchanged(pair):
    asm, host, child, sk = pair
    good = sk.convert_external(asm, host, 'Pad.top')
    before = child.part.external_references
    cases = (
        (CODE_UNKNOWN_ENTITY, (asm, host, 'NoSuch.face')),
        (CODE_UNKNOWN_COMPONENT, (asm, 'ghost_1', 'Pad.top')),
        (CODE_INVALID_ASSEMBLY, (object(), host, 'Pad.top')),
        (CODE_INVALID_COMPONENT, (asm, None, 'Pad.top')),
        (CODE_SELF_REFERENCE, (asm, child, 'Pad.top')),
    )
    for code, args in cases:
        with pytest.raises(ExternalReferenceError) as caught:
            sk.convert_external(*args)
        assert caught.value.code == code
        assert child.part.external_references == before
    assert child.part.external_references == (good,)


def test_rebuild_broken_locked_and_never_rebind(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    before = list(ref.last_geometry['world']['point'])
    host.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.rebuild_external_references()
    assert ref.in_context
    assert ref.last_geometry['world']['point'][0] == pytest.approx(before[0] + 0.010)
    kept = copy.deepcopy(ref.last_geometry)
    kept_T = copy.deepcopy(ref.capture_transform)
    ref.lock()
    host.translate(4.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.rebuild_external_references()
    assert ref.locked and ref.last_geometry == kept
    assert ref.capture_transform == kept_T
    ref.unlock()
    asm.rebuild_external_references()
    assert ref.in_context
    assert ref.last_geometry['world']['point'][0] == pytest.approx(
        kept['world']['point'][0] + 0.004)
    host_id = host.instance_id
    asm._instances.remove(host)
    _bind(asm, _box_part('other'), 'host_2')
    asm.rebuild_external_references()
    assert ref.broken and ref.component_instance_id == host_id


def test_kenpart_and_kenasm_round_trip(tmp_path, pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    dumped = child.part.to_dict()
    assert dumped['min_reader'] == PART_READER_EXTERNAL
    kenpart = tmp_path / 'child.kenpart'
    kenpart.write_text(json.dumps(dumped), encoding='utf-8')
    loaded = json.loads(kenpart.read_text(encoding='utf-8'))
    require_min_reader(loaded)
    fresh = _box_part('fresh')
    fresh.load_external_references(loaded)
    got = fresh.external_references[0]
    assert got.ref_id == ref.ref_id and got.persistent_entity_id == 'Pad.top'
    blank = _box_part('old')
    blank.load_external_references({'name': 'legacy', 'features': []})
    assert blank.external_references == ()
    with pytest.raises(ReferenceGeometryError) as caught:
        require_min_reader({'min_reader': PART_READER_VERSION + 1})
    assert caught.value.code == 'min_reader'
    before = child.part.external_references
    with pytest.raises(ExternalReferenceError) as err:
        child.part.load_external_references(
            {'external_references': [{'persistent_entity_id': 'Pad.top'}]})
    assert err.value.code == CODE_MALFORMED
    assert child.part.external_references == before

    for name in ('host', 'child'):
        (tmp_path / f'{name}.kenforma').write_text(
            _BOX.format(name=name), encoding='utf-8')
    file_asm = Assembly(name='pair', units=_units(), base_path=tmp_path)
    file_host = file_asm.insert('host.kenforma', name='host_1')
    file_child = file_asm.insert('child.kenforma', name='child_1')
    @file_child.part.sketch(file_child.part.XY_plane, name='in_ctx')
    def in_ctx(sk):
        return sk.convert_external(file_asm, file_host, 'Pad.top')

    file_ref = in_ctx()
    asm_dump = file_asm.to_dict()
    assert asm_dump['min_reader'] == ASSEMBLY_READER_VERSION
    kenasm = tmp_path / 'pair.kenasm'
    kenasm.write_text(json.dumps(asm_dump), encoding='utf-8')
    restored = Assembly.from_dict(
        json.loads(kenasm.read_text(encoding='utf-8')),
        units=_units(), base_path=tmp_path)
    child_inst = next(i for i in restored.instances if i.name == 'child_1')
    assert child_inst.part.external_references[0].ref_id == file_ref.ref_id
    legacy = Assembly.from_dict(
        {'name': 'legacy', 'instances': [], 'mates': []},
        units=_units(), base_path=tmp_path)
    assert getattr(legacy, '_external_references', []) == []
    with pytest.raises(ExternalReferenceError) as caught:
        require_assembly_min_reader({'min_reader': ASSEMBLY_READER_VERSION + 4})
    assert caught.value.code == CODE_MIN_READER


def test_sketch_dump_copy_pickle_and_solve(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    restored = Sketch.from_dict(sk.to_dict(), units=_units())
    assert restored._external_references[0].persistent_entity_id == 'Pad.top'
    assert copy.deepcopy(child.part).external_references[0].ref_id == ref.ref_id
    assert pickle.loads(pickle.dumps(child.part)).external_references[
        0].component_instance_id == host.instance_id
    host.fixed()
    before = list(ref.last_geometry['world']['point'])
    host.translate(8.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.solve()
    assert ref.last_geometry['world']['point'][0] == pytest.approx(before[0] + 0.008)


@pytest.mark.occ
def test_convert_edge_vertex_brepcheck_and_missing(pair):
    pytest.importorskip('OCC.Core.BRepCheck')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator
    asm, host, child, sk = pair

    def valid(part):
        _compound, shapes = FeatureEvaluator(part).evaluate()
        assert shapes and all(
            BRepCheck_Analyzer(shape).IsValid() for shape in shapes)

    assert valid(host.part) is None and valid(child.part) is None
    edge = sk.convert_external(asm, host, 'Pad.top.edge_0')
    vertex = sk.convert_external(asm, host, 'Pad.top.edge_0.start')
    assert edge.entity_kind == 'edge' and vertex.entity_kind == 'vertex'
    host.translate(12.0 * mm, 0.0 * mm, 0.0 * mm)
    before = list(edge.last_geometry['world']['start'])
    asm.rebuild_external_references()
    assert edge.last_geometry['world']['start'][0] == pytest.approx(
        before[0] + 0.012)
    kept = dict(edge.last_geometry)
    with pytest.raises(ExternalReferenceError) as caught:
        sk.convert_external(asm, host, 'Pad.top.edge_99')
    assert caught.value.code == CODE_UNKNOWN_ENTITY
    asm._instances.remove(host)
    asm.rebuild_external_references()
    assert edge.broken and edge.last_geometry == kept
    assert valid(host.part) is None and valid(child.part) is None


def test_delete_and_readd_same_name_stays_broken(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    host_id = host.instance_id
    kept = copy.deepcopy(ref.last_geometry)
    kept_T = copy.deepcopy(ref.capture_transform)
    asm._instances.remove(host)
    replacement = _bind(asm, _box_part('host'), 'host_1')
    assert replacement.name == 'host_1'
    assert replacement.instance_id != host_id
    asm.rebuild_external_references()
    assert ref.broken and not ref.in_context
    assert ref.component_instance_id == host_id
    assert ref.last_geometry == kept
    assert ref.capture_transform == kept_T


def test_missing_owner_instance_refuses_load(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    row = ref.to_dict()
    row['owner_instance'] = 'ghost_owner'
    row['owner_instance_id'] = 'ghost_owner'
    row['ref_id'] = 'new-missing-owner'
    before = list(child.part.external_references)
    asm_before = list(getattr(asm, '_external_references', []))
    with pytest.raises(ExternalReferenceError) as caught:
        load_assembly_external_references(
            asm, {'external_references': [row]})
    assert caught.value.code == CODE_UNKNOWN_COMPONENT
    assert list(child.part.external_references) == before
    assert list(getattr(asm, '_external_references', [])) == asm_before


def test_missing_sketch_marks_broken_on_owner(pair):
    asm, host, child, sk = pair
    live = sk.convert_external(asm, host, 'Pad.top')
    row = live.to_dict()
    row['owner_instance'] = child.instance_id
    row['owner_instance_id'] = child.instance_id
    row['owner_kind'] = 'sketch'
    row['owner_name'] = 'ghost_sketch'
    row['ref_id'] = 'new-missing-sketch'
    asm_before = list(getattr(asm, '_external_references', []))
    load_assembly_external_references(asm, {'external_references': [row]})
    loaded = next(
        item for item in child.part.external_references
        if item.ref_id == 'new-missing-sketch')
    assert loaded.broken and not loaded.in_context
    assert 'ghost_sketch' in loaded.last_geometry.get('error', '')
    assert loaded.owner_instance_id == child.instance_id
    assert live.in_context
    assert list(getattr(asm, '_external_references', [])) == asm_before
    error = loaded.last_geometry.get('error')
    host.fixed()
    asm.rebuild_external_references()
    assert loaded.broken and not loaded.in_context
    assert loaded.last_geometry.get('error') == error
    asm.solve()
    assert loaded.broken and not loaded.in_context
    assert loaded.last_geometry.get('error') == error


def test_uncapturable_target_becomes_broken(pair, monkeypatch):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    kept = copy.deepcopy(ref.last_geometry)
    kept_T = copy.deepcopy(ref.capture_transform)
    monkeypatch.setattr(
        'kenforma.geometry.face_frame.named_face_frame',
        lambda *args, **kwargs: None)
    host.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.rebuild_external_references()
    assert ref.broken and not ref.in_context
    assert ref.last_geometry == kept
    assert ref.capture_transform == kept_T


def test_sketch_body_raises_rolls_back_ref(pair):
    asm, host, child, _sk = pair
    before = child.part.external_references
    assert dump_min_reader(child.part) is None

    @child.part.sketch(child.part.XY_plane, name='will_fail')
    def will_fail(sk):
        sk.convert_external(asm, host, 'Pad.top')
        raise RuntimeError('boom')

    with pytest.raises(RuntimeError, match='boom'):
        will_fail()
    assert child.part.external_references == before
    assert dump_min_reader(child.part) is None
    assert all(node.name != 'will_fail' for node in child.part._features)


def test_world_geometry_applies_owner_transform(pair):
    asm, host, child, sk = pair
    host.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    child.translate(6.0 * mm, 0.0 * mm, 0.0 * mm)
    ref = sk.convert_external(asm, host, 'Pad.top')
    local = np.asarray(named_face_frame(host.part, 'Pad.top').point)
    expected_world = (host.transform @ np.append(local, 1.0))[:3]
    expected_owner = (
        np.linalg.inv(child.transform) @ host.transform
        @ np.append(local, 1.0))[:3]
    np.testing.assert_allclose(
        ref.last_geometry['world']['point'], expected_world, atol=1e-9)
    np.testing.assert_allclose(
        ref.last_geometry['owner']['point'], expected_owner, atol=1e-9)
    child.translate(5.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.rebuild_external_references()
    assert ref.in_context
    expected_owner = (
        np.linalg.inv(child.transform) @ host.transform
        @ np.append(local, 1.0))[:3]
    np.testing.assert_allclose(
        ref.last_geometry['world']['point'], expected_world, atol=1e-9)
    np.testing.assert_allclose(
        ref.last_geometry['owner']['point'], expected_owner, atol=1e-9)


def test_nested_instance_is_refused(pair):
    asm, host, child, sk = pair
    host._subassembly = object()
    before = child.part.external_references
    with pytest.raises(ExternalReferenceError) as caught:
        sk.convert_external(asm, host, 'Pad.top')
    assert caught.value.code == CODE_NESTED_INSTANCE
    assert child.part.external_references == before


def test_repeated_convert_returns_same_ref(pair):
    asm, host, child, sk = pair
    first = sk.convert_external(asm, host, 'Pad.top')
    second = sk.convert_external(asm, host, 'Pad.top')
    assert first is second
    assert child.part.external_references == (first,)


def test_world_points_face_si_metres(pair):
    asm, host, child, sk = pair
    host.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    ref = sk.convert_external(asm, host, 'Pad.top')
    frame = named_face_frame(host.part, 'Pad.top')
    local = np.asarray(frame.point)
    expected = (host.transform @ np.append(local, 1.0))[:3]
    np.testing.assert_allclose(
        ref.last_geometry['local']['point'], local, atol=1e-9)
    np.testing.assert_allclose(
        ref.last_geometry['world']['point'], expected, atol=1e-9)
    assert ref.last_geometry['world']['point'][0] == pytest.approx(
        local[0] + 0.010, abs=1e-9)


def test_face_vertex_refused_at_classify(pair):
    asm, host, child, sk = pair
    before = child.part.external_references
    with pytest.raises(ExternalReferenceError) as caught:
        sk.convert_external(asm, host, 'Pad.top.vertex_0')
    assert caught.value.code == CODE_INVALID_ENTITY
    assert child.part.external_references == before


def test_dual_load_dedupes_by_ref_id(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    part_dump = child.part.to_dict()
    asm_dump = {
        'external_references': dump_assembly_external_references(asm),
    }
    load_part_external_references(child.part, part_dump)
    load_assembly_external_references(asm, asm_dump)
    ids = [item.ref_id for item in child.part.external_references]
    assert ids.count(ref.ref_id) == 1


def test_dump_min_reader_uses_part_constant(pair):
    asm, host, child, sk = pair
    assert dump_min_reader(child.part) is None
    sk.convert_external(asm, host, 'Pad.top')
    assert dump_min_reader(child.part) == PART_READER_EXTERNAL
    import inspect
    source = inspect.getsource(dump_min_reader)
    assert 'return 3' not in source
    assert 'PART_READER_EXTERNAL' in source


@pytest.mark.occ
def test_uncapturable_edge_is_broken_not_stale(pair, monkeypatch):
    pytest.importorskip('OCC.Core.BRepCheck')
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top.edge_0')
    kept = copy.deepcopy(ref.last_geometry)
    kept_T = copy.deepcopy(ref.capture_transform)

    def boom(identifier):
        raise RuntimeError('no OCC')

    monkeypatch.setattr(host.part, 'named_edge', boom)
    host.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    asm.rebuild_external_references()
    assert ref.broken and not ref.in_context
    assert ref.last_geometry == kept
    assert ref.capture_transform == kept_T


@pytest.mark.occ
def test_fillet_upstream_marks_edge_broken(pair):
    pytest.importorskip('OCC.Core.BRepCheck')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from kenforma.export.step import FeatureEvaluator
    asm, host, child, sk = pair
    edge = sk.convert_external(asm, host, 'Pad.top.edge_0')
    kept = copy.deepcopy(edge.last_geometry)
    kept_T = copy.deepcopy(edge.capture_transform)
    host.part.fillet(
        host.part.named_face('Pad.top'), radius=1.0 * mm, name='TopRound')
    _compound, shapes = FeatureEvaluator(host.part).evaluate()
    assert shapes and all(
        BRepCheck_Analyzer(shape).IsValid() for shape in shapes)
    asm.rebuild_external_references()
    assert edge.broken and not edge.in_context
    assert edge.last_geometry == kept
    assert edge.capture_transform == kept_T


@pytest.mark.occ
def test_world_points_edge_si_metres(pair):
    pytest.importorskip('OCC.Core.BRepCheck')
    asm, host, child, sk = pair
    host.translate(10.0 * mm, 0.0 * mm, 0.0 * mm)
    child.translate(4.0 * mm, 0.0 * mm, 0.0 * mm)
    edge = sk.convert_external(asm, host, 'Pad.top.edge_0')
    occ_edge = host.part.named_edge('Pad.top.edge_0')
    local_start = np.asarray(occ_edge.start, dtype=float) * 1e-3
    expected_world = (host.transform @ np.append(local_start, 1.0))[:3]
    expected_owner = (
        np.linalg.inv(child.transform) @ host.transform
        @ np.append(local_start, 1.0))[:3]
    np.testing.assert_allclose(
        edge.last_geometry['local']['start'], local_start, atol=1e-9)
    np.testing.assert_allclose(
        edge.last_geometry['world']['start'], expected_world, atol=1e-9)
    np.testing.assert_allclose(
        edge.last_geometry['owner']['start'], expected_owner, atol=1e-9)
    assert edge.last_geometry['world']['start'][0] == pytest.approx(
        local_start[0] + 0.010, abs=1e-9)


def test_convert_removed_instance_refuses_name_rebind(pair):
    asm, host, child, sk = pair
    first = sk.convert_external(asm, host, 'Pad.top')
    before = child.part.external_references
    removed = host
    asm._instances.remove(host)
    replacement = _bind(asm, _box_part('host'), 'host_1')
    assert replacement.name == 'host_1'
    with pytest.raises(ExternalReferenceError) as caught:
        sk.convert_external(asm, removed, 'Pad.top')
    assert caught.value.code == CODE_UNKNOWN_COMPONENT
    assert child.part.external_references == before
    assert first.component_instance_id == removed.instance_id
    assert first.component_instance_id != replacement.instance_id


def test_bad_or_singular_transform_marks_ref_broken(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    kept = copy.deepcopy(ref.last_geometry)
    kept_T = copy.deepcopy(ref.capture_transform)
    host.transform = np.eye(3)
    asm.rebuild_external_references()
    assert ref.broken and not ref.in_context
    assert ref.last_geometry == kept
    assert ref.capture_transform == kept_T
    host.transform = np.eye(4)
    child.transform = np.zeros((4, 4))
    asm.rebuild_external_references()
    assert ref.broken and not ref.in_context
    assert ref.last_geometry == kept
    assert ref.capture_transform == kept_T


def test_instance_id_stable_across_dump_load(tmp_path, pair):
    asm, host, child, sk = pair
    from kenforma.assembly.external import _instance_key
    state = {key: value for key, value in host.__dict__.items()
             if key != 'instance_id'}
    restored = PartInstance.__new__(PartInstance)
    restored.__setstate__(state)
    assigned = restored.instance_id
    assert isinstance(assigned, str) and assigned
    assert _instance_key(restored) == assigned
    assert restored.instance_id == assigned
    idx = asm._instances.index(host)
    asm._instances[idx] = restored
    restored._assembly = asm
    sk.convert_external(asm, restored, 'Pad.top')
    dumped = asm.to_dict()
    again = asm.to_dict()
    row = next(item for item in dumped['instances'] if item['name'] == 'host_1')
    row_again = next(
        item for item in again['instances'] if item['name'] == 'host_1')
    assert row['instance_id'] == row_again['instance_id'] == assigned
    ref_row = dumped['external_references'][0]
    assert ref_row['component_instance_id'] == assigned
    pickled = pickle.loads(pickle.dumps(restored))
    assert pickled.instance_id == assigned

    for name in ('host', 'child'):
        (tmp_path / f'{name}.kenforma').write_text(
            _BOX.format(name=name), encoding='utf-8')
    file_asm = Assembly(name='pair', units=_units(), base_path=tmp_path)
    file_host = file_asm.insert('host.kenforma', name='host_1')
    file_child = file_asm.insert('child.kenforma', name='child_1')

    @file_child.part.sketch(file_child.part.XY_plane, name='in_ctx')
    def in_ctx(sk):
        return sk.convert_external(file_asm, file_host, 'Pad.top')

    file_ref = in_ctx()
    dump1 = file_asm.to_dict()
    dump2 = file_asm.to_dict()
    host_id = next(
        item['instance_id'] for item in dump1['instances']
        if item['name'] == 'host_1')
    child_id = next(
        item['instance_id'] for item in dump1['instances']
        if item['name'] == 'child_1')
    assert host_id == next(
        item['instance_id'] for item in dump2['instances']
        if item['name'] == 'host_1')
    assert host_id == file_host.instance_id
    assert dump1['external_references'][0]['component_instance_id'] == host_id
    assert dump1['external_references'][0]['owner_instance_id'] == child_id
    loaded = Assembly.from_dict(dump1, units=_units(), base_path=tmp_path)
    loaded_host = next(inst for inst in loaded.instances if inst.name == 'host_1')
    loaded_child = next(
        inst for inst in loaded.instances if inst.name == 'child_1')
    assert loaded_host.instance_id == host_id
    assert loaded_child.part.external_references[0].ref_id == file_ref.ref_id
    assert (loaded_child.part.external_references[0].component_instance_id
            == host_id)


def test_pad_resize_1mm_marks_ref_broken(pair):
    asm, host, child, sk = pair
    ref = sk.convert_external(asm, host, 'Pad.top')
    kept = copy.deepcopy(ref.last_geometry)
    kept_T = copy.deepcopy(ref.capture_transform)
    pad = host.part.get_feature('Pad')
    pad.params['depth_si'] = float(pad.params['depth_si']) + 0.001
    asm.rebuild_external_references()
    assert ref.broken and not ref.in_context
    assert ref.last_geometry == kept
    assert ref.capture_transform == kept_T

