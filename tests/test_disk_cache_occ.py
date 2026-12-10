"""OCC proofs for the on-disk B-rep reload cache."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path

import pytest

pytestmark = pytest.mark.occ

pytest.importorskip('OCC.Core', reason='pythonocc-core required')

from kenforma.color import ColorRegistry
from kenforma.export.step import FeatureEvaluator
from kenforma.geometry.disk_cache import (
    CACHE_DIR_ENV,
    disk_cache_key,
    entry_paths,
    hits,
    misses,
    reset_identity,
    reset_stats,
    stores,
)
from kenforma.part import Material, Part
from kenforma.runner import KenformaRunner
from kenforma.units import UnitSystem, degree, mm


REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def cache_dir(tmp_path, monkeypatch):
    root = tmp_path / 'brep'
    monkeypatch.setenv(CACHE_DIR_ENV, str(root))
    reset_stats()
    return root


def _block(depth=5.0) -> Part:
    part = Part(
        name='block',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='outline')
    def outline(sk):
        sk.polyline(
            [
                (0 * mm, 0 * mm),
                (20 * mm, 0 * mm),
                (20 * mm, 10 * mm),
                (0 * mm, 10 * mm),
            ],
            name='outline',
        )
        return sk

    part.extrude(outline, depth=depth * mm, name='Boss1')
    return part


def _evaluate(part):
    return FeatureEvaluator(part).evaluate()


def test_failed_write_warns_but_returns_the_shape(cache_dir, monkeypatch, caplog):
    part = _block()

    def boom(*_args, **_kwargs):
        raise OSError('forced cache write failure')

    monkeypatch.setattr(
        'kenforma.geometry.disk_cache._bintools_write', boom,
    )
    with caplog.at_level(
        logging.WARNING, logger='kenforma.geometry.disk_cache',
    ):
        compound, shapes = _evaluate(part)
    assert shapes
    assert compound is not None
    assert stores() == 0
    messages = [record.getMessage() for record in caplog.records]
    assert any('cache write failed' in message for message in messages)
    caplog.clear()
    compound, shapes = _evaluate(part)
    assert shapes
    assert stores() == 0
    assert not [
        record for record in caplog.records
        if record.name == 'kenforma.geometry.disk_cache'
        and record.levelno >= logging.WARNING
    ]


def test_second_evaluate_is_a_hit(cache_dir):
    part = _block()
    _evaluate(part)
    assert stores() == 1
    assert misses() == 1
    assert hits() == 0
    _evaluate(part)
    assert hits() == 1
    assert stores() == 1
    assert misses() == 1


def test_source_edit_misses(cache_dir):
    first = _block(depth=5.0)
    _evaluate(first)
    reset_stats()
    second = _block(depth=8.0)
    assert disk_cache_key(first) != disk_cache_key(second)
    _evaluate(second)
    assert misses() == 1
    assert hits() == 0
    assert stores() == 1


def test_version_change_misses(cache_dir, monkeypatch):
    part = _block()
    _evaluate(part)
    reset_stats()
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.CACHE_FORMAT_VERSION', 99,
    )
    _evaluate(part)
    assert misses() == 1
    assert hits() == 0


def test_fingerprint_mismatch_rebuilds(cache_dir):
    part = _block()
    _evaluate(part)
    key = disk_cache_key(part)
    _kbc, sidecar_path = entry_paths(key, part)
    payload = json.loads(sidecar_path.read_text(encoding='utf-8'))
    assert payload['faces']
    payload['faces'][0]['centroid'] = [0.0, 0.0, 0.0]
    sidecar_path.write_text(json.dumps(payload), encoding='utf-8')
    reset_stats()
    _evaluate(part)
    assert misses() == 1
    assert hits() == 0
    assert stores() == 1


def test_names_identical_after_reload(cache_dir):
    part = _block()
    _evaluate(part)
    names = [face.identifier for face in part.named_faces()]
    assert names
    reset_stats()
    _evaluate(part)
    assert hits() == 1
    again = [face.identifier for face in part.named_faces()]
    assert again == names
    bound = part.named_face(names[0]).occ_face()
    assert bound is not None


def test_corrupt_file_rebuilds(cache_dir):
    part = _block()
    _evaluate(part)
    key = disk_cache_key(part)
    kbc, _sidecar = entry_paths(key, part)
    kbc.write_bytes(b'this is not a BinTools body')
    reset_stats()
    compound, shapes = _evaluate(part)
    assert misses() == 1
    assert hits() == 0
    assert stores() == 1
    assert shapes


def test_cap_evicts_the_older_entry(cache_dir, monkeypatch):
    first = _block(depth=5.0)
    _evaluate(first)
    first_key = disk_cache_key(first)
    first_kbc, _ = entry_paths(first_key, first)
    assert first_kbc.is_file()
    monkeypatch.setenv('KENFORMA_BREP_CACHE_BYTES', '1')
    second = _block(depth=9.0)
    _evaluate(second)
    second_key = disk_cache_key(second)
    second_kbc, _ = entry_paths(second_key, second)
    assert second_kbc.is_file()
    assert not first_kbc.is_file()


def _time_evaluate(path: Path) -> tuple[float, float]:
    runner = KenformaRunner(solve_sketches=False)
    result = runner.run(str(path))
    assert result.success and result.part is not None
    part = result.part
    reset_stats()
    start = time.perf_counter()
    FeatureEvaluator(part).evaluate()
    cold = time.perf_counter() - start
    start = time.perf_counter()
    FeatureEvaluator(part).evaluate()
    warm = time.perf_counter() - start
    return cold, warm


def test_itar_evaluate_writes_no_kbc(cache_dir):
    from kenforma.runner import Classification

    part = _block()
    part._classification = Classification.ITAR
    compound, shapes = _evaluate(part)
    assert shapes
    assert compound is not None
    assert stores() == 0
    assert list(cache_dir.rglob('*.kbc')) == []


def test_source_identity_change_misses(cache_dir, monkeypatch):
    part = _block()
    _evaluate(part)
    assert stores() == 1
    reset_stats()
    reset_identity()
    monkeypatch.setattr(
        'kenforma.geometry.disk_cache.source_identity',
        lambda: 'py=' + ('0' * 64),
    )
    _evaluate(part)
    assert misses() == 1
    assert hits() == 0
    reset_identity()


def test_sidecar_without_kbc_is_a_miss(cache_dir):
    part = _block()
    _evaluate(part)
    key = disk_cache_key(part)
    kbc, _sidecar = entry_paths(key, part)
    kbc.unlink()
    reset_stats()
    _evaluate(part)
    assert misses() == 1
    assert hits() == 0
    assert stores() == 1


def test_truncated_kbc_rebuilds(cache_dir):
    part = _block()
    _evaluate(part)
    key = disk_cache_key(part)
    kbc, sidecar = entry_paths(key, part)
    payload = json.loads(sidecar.read_text(encoding='utf-8'))
    assert payload.get('kbc_sha256')
    data = kbc.read_bytes()
    assert len(data) > 8
    kbc.write_bytes(data[: len(data) // 2])
    reset_stats()
    compound, shapes = _evaluate(part)
    assert misses() == 1
    assert hits() == 0
    assert stores() == 1
    assert shapes


def test_hit_restores_warnings(cache_dir):
    part = _block()
    _evaluate(part)
    key = disk_cache_key(part)
    _kbc, sidecar_path = entry_paths(key, part)
    payload = json.loads(sidecar_path.read_text(encoding='utf-8'))
    payload['warnings'] = ['from sidecar']
    sidecar_path.write_text(json.dumps(payload), encoding='utf-8')
    reset_stats()
    evaluator = FeatureEvaluator(part)
    evaluator.evaluate()
    assert hits() == 1
    assert evaluator.warnings == ['from sidecar']


def _shape_type(shape):
    return int(shape.ShapeType())


def _n_faces(shape) -> int:
    from kenforma.geometry.step_import import iter_faces
    return len(iter_faces(shape))


def _volume(shape) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return props.Mass()


def _import_box_with_fillet(tmp_path) -> Part:
    native = _block(depth=5.0)
    from kenforma.export.step import export_step

    fixture = tmp_path / 'box.step'
    written = export_step(native, fixture)
    assert written.success
    reset_stats()
    part = Part(
        name='imported',
        units=UnitSystem(length=mm, angle=degree),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    part.import_step(fixture, name='Housing')
    planes = [
        face for face in part.named_faces() if '.plane_' in face.identifier
    ]
    assert planes
    part.fillet(planes[-1], radius=1.0 * mm, name='R1')
    return part


def test_import_fillet_cold_vs_warm_matches_overlay(cache_dir, tmp_path):
    part = _import_box_with_fillet(tmp_path)
    cold = FeatureEvaluator(part)
    compound, shapes = cold.evaluate()
    assert stores() == 1
    assert misses() == 1
    imported_cold = list(cold._imported_shapes)
    assert imported_cold
    assert None not in imported_cold
    assert len(shapes) == 1
    reset_stats()
    warm = FeatureEvaluator(part)
    compound2, shapes2 = warm.evaluate()
    assert hits() == 1
    assert stores() == 0
    imported_warm = list(warm._imported_shapes)
    assert len(shapes2) == len(shapes) == 1
    assert _shape_type(shapes2[0]) == _shape_type(shapes[0])
    assert _shape_type(compound2) == _shape_type(compound)
    assert imported_warm
    assert len(imported_warm) == len(imported_cold)
    assert [_shape_type(shape) for shape in imported_warm] == [
        _shape_type(shape) for shape in imported_cold
    ]
    assert _n_faces(shapes2[0]) == _n_faces(shapes[0])
    assert _volume(shapes2[0]) == pytest.approx(_volume(shapes[0]), abs=1e-6)
    assert _n_faces(imported_warm[0]) == _n_faces(imported_cold[0])
    assert _volume(imported_warm[0]) == pytest.approx(
        _volume(imported_cold[0]), abs=1e-6,
    )


@pytest.mark.timing
def test_cold_vs_warm_reload_times(cache_dir, capsys):
    """Report cold vs warm evaluate on a shipped example.

    ``micro_turbojet`` is preferred when the file builds quickly enough
    for the occ timeout. ``filleted_block`` is the fallback.
    """
    candidates = [
        REPO / 'examples' / 'micro_turbojet' / 'micro_turbojet_bearing.kenforma',
        REPO / 'examples' / 'filleted_block.kenforma',
        REPO / 'examples' / 'first_hour.kenforma',
    ]
    path = next((item for item in candidates if item.is_file()), None)
    if path is None:
        pytest.skip('no shipped example to time')
    cold, warm = _time_evaluate(path)
    print(f'\nreload {path.name}: cold={cold:.4f}s warm={warm:.4f}s')
    assert cold > 0
    assert warm > 0
    assert hits() >= 1
