"""Imported-face lookups read the STEP once per file bytes (#4538).

The disk cache binds every imported face through
``occ_face_for_import_suffix``. Each call used to re-read, heal and
S1-sort the whole STEP, so an 842-face vendor file took 15.6 min in
``evaluate()``. The face map is now memoised per (resolved path,
content hash, feature name, S1 version); the path policy and the
hash are still checked on every call.

Mutants (Planner r1272_): K1 no memo (always re-read) -> 2 fail; K2
key without the content hash -> 1 fail; K3 key without the feature
name -> 2 fail; K4 no LRU bound -> 1 fail; K6 clear_import_face_cache
a no-op -> 2 fail. On main 96c92dc4 the box evaluate reads 7 times.
"""

from __future__ import annotations

import warnings
from pathlib import Path

import pytest

import kenforma.geometry.step_import as si
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm

pytestmark = pytest.mark.occ


@pytest.fixture(autouse=True)
def _occ_and_clean_cache():
    pytest.importorskip('OCC.Core', reason='pythonocc-core required')
    si.clear_import_face_cache()
    yield
    si.clear_import_face_cache()


def _part(name):
    return Part(units=UnitSystem(length=mm, angle=degree),
                name=name, material=Material.aluminum())


def _box_step(path: Path, length_mm: float = 20.0) -> Path:
    from kenforma.export.step import export_step
    part = _part('box_src')

    @part.sketch(part.XY_plane, name='sk')
    def sk_(sk):
        sk.polyline([(0 * mm, 0 * mm), (length_mm * mm, 0 * mm),
                     (length_mm * mm, 10 * mm), (0 * mm, 10 * mm)])
        return sk

    part.extrude(sk_, depth=5.0 * mm, name='Box')
    export_step(part, path)
    return path


def _imported(step: Path, names=('Housing',)):
    part = _part('host')
    for name in names:
        part.import_step(str(step), name=name)
    return part


def _count_reads(monkeypatch):
    seen = {'reads': 0}
    real = si.read_step_compound

    def counted(*args, **kwargs):
        seen['reads'] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(si, 'read_step_compound', counted)
    return seen


def _area_mm2(face) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    props = GProp_GProps()
    brepgprop.SurfaceProperties(face, props)
    return props.Mass()


def _suffixes(part, node):
    shape, _n, _p, _d = si.read_step_for_node(part, node)
    return [name.split('.', 1)[1]
            for name, _f in si.named_import_face_pairs(
                shape, node.name, node=node)]


def test_every_face_of_one_import_costs_one_read(tmp_path, monkeypatch):
    part = _imported(_box_step(tmp_path / 'box.step'))
    node = part.get_feature('Housing')
    suffixes = _suffixes(part, node)
    assert len(suffixes) == 6
    seen = _count_reads(monkeypatch)
    faces = [si.occ_face_for_import_suffix(part, node, s) for s in suffixes]
    assert seen['reads'] == 1
    assert all(face is not None for face in faces)
    assert si.occ_face_for_import_suffix(part, node, 'plane_99') is None
    assert seen['reads'] == 1


def test_memoised_faces_match_a_fresh_read(tmp_path):
    part = _imported(_box_step(tmp_path / 'box.step'))
    node = part.get_feature('Housing')
    shape, _n, _p, _d = si.read_step_for_node(part, node)
    fresh = dict(si.named_import_face_pairs(shape, node.name, node=node))
    for name, face in fresh.items():
        suffix = name.split('.', 1)[1]
        got = si.occ_face_for_import_suffix(part, node, suffix)
        assert _area_mm2(got) == pytest.approx(_area_mm2(face), rel=1e-12)


def test_changed_bytes_miss_and_read_again(tmp_path, monkeypatch):
    step = _box_step(tmp_path / 'box.step', 20.0)
    part = _imported(step)
    node = part.get_feature('Housing')
    seen = _count_reads(monkeypatch)
    before = _area_mm2(si.occ_face_for_import_suffix(part, node, 'plane_5'))
    _box_step(step, 30.0)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', si.StepContentChangedWarning)
        after = _area_mm2(
            si.occ_face_for_import_suffix(part, node, 'plane_5'))
    assert seen['reads'] == 2
    assert after != pytest.approx(before, rel=1e-6)


def test_two_features_on_one_file_keep_their_own_names(tmp_path):
    part = _imported(_box_step(tmp_path / 'box.step'),
                     names=('Left', 'Right'))
    left = part.get_feature('Left')
    right = part.get_feature('Right')
    assert si.occ_face_for_import_suffix(part, left, 'plane_0') is not None
    assert si.occ_face_for_import_suffix(part, right, 'plane_0') is not None
    assert len(si._IMPORT_FACE_MAPS) == 2


def test_the_memo_is_bounded(tmp_path):
    names = tuple(f'H{i}' for i in range(si._IMPORT_FACE_MAPS_MAX + 2))
    part = _imported(_box_step(tmp_path / 'box.step'), names=names)
    for name in names:
        si.occ_face_for_import_suffix(part, part.get_feature(name), 'plane_0')
    assert len(si._IMPORT_FACE_MAPS) == si._IMPORT_FACE_MAPS_MAX
    assert si._IMPORT_FACE_MAPS_MAX == 4


def test_policy_and_hash_are_checked_on_every_call(tmp_path, monkeypatch):
    part = _imported(_box_step(tmp_path / 'box.step'))
    node = part.get_feature('Housing')
    calls = {'policy': 0}
    real = si.assert_step_location_allowed

    def counted(*args, **kwargs):
        calls['policy'] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(si, 'assert_step_location_allowed', counted)
    si.occ_face_for_import_suffix(part, node, 'plane_0')
    si.occ_face_for_import_suffix(part, node, 'plane_1')
    assert calls['policy'] == 2


def test_clear_forgets_the_maps(tmp_path, monkeypatch):
    part = _imported(_box_step(tmp_path / 'box.step'))
    node = part.get_feature('Housing')
    seen = _count_reads(monkeypatch)
    si.occ_face_for_import_suffix(part, node, 'plane_0')
    si.clear_import_face_cache()
    si.occ_face_for_import_suffix(part, node, 'plane_0')
    assert seen['reads'] == 2


def test_disk_cached_evaluate_reads_a_box_import_at_most_three_times(
        tmp_path, monkeypatch):
    from kenforma.export._step.evaluator import FeatureEvaluator
    monkeypatch.setenv('KENFORMA_BREP_CACHE_DIR', str(tmp_path / 'cache'))
    monkeypatch.delenv('KENFORMA_NO_CACHE', raising=False)
    part = _imported(_box_step(tmp_path / 'box.step'))
    seen = _count_reads(monkeypatch)
    FeatureEvaluator(part).evaluate()
    # 6-face box: 2 reads with the memo, 7 on main 96c92dc4
    # (one evaluate read plus one per face).
    assert seen['reads'] <= 3, seen
