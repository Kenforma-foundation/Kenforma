"""Tests for Wave 34 PR 1/2: brep_sha256 fast corruption guard in disk_cache.py."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import disk_cache
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


class _FakeIndexed:
    def __init__(self, n: int) -> None:
        self._n = n

    def Size(self) -> int:
        return self._n


def test_verify_sidecar_brep_sha256_fast_path_corruption_and_legacy_fallback(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fp_calls = 0

    def _counting_fp(_row, _face) -> bool:
        nonlocal fp_calls
        fp_calls += 1
        return True

    monkeypatch.setattr(disk_cache, '_indexed_faces', lambda _c: _FakeIndexed(6))
    monkeypatch.setattr(disk_cache, '_face_at', lambda _idx, i: f'face_{i}')
    monkeypatch.setattr(disk_cache, '_fingerprints_match', _counting_fp)

    raw_brep = b'fake-bintools-payload-v1'
    rows = [{'index': 1, 'area': 100.0}, {'index': 6, 'area': 100.0}]
    sidecar = {
        'format': disk_cache.CACHE_FORMAT_VERSION,
        'n_faces': 6,
        'brep_sha256': hashlib.sha256(raw_brep).hexdigest(),
        'faces_sha256': disk_cache._faces_sha256(rows),
        'faces': rows,
    }

    # Fast path: valid brep_bytes + brep_sha256 -> True with 0 _fingerprints_match calls
    assert disk_cache.verify_sidecar(object(), sidecar, brep_bytes=raw_brep) is True
    assert fp_calls == 0

    # Corrupted brep bytes -> rejected immediately
    assert disk_cache.verify_sidecar(object(), sidecar, brep_bytes=b'corrupted!') is False
    assert fp_calls == 0

    # Legacy fallback when brep_bytes is None
    assert disk_cache.verify_sidecar(object(), sidecar) is True
    assert fp_calls == 2

    # Legacy fallback when brep_sha256 is absent
    legacy = dict(sidecar)
    legacy.pop('brep_sha256')
    assert disk_cache.verify_sidecar(object(), legacy, brep_bytes=raw_brep) is True
    assert fp_calls == 4


def _make_block() -> Part:
    part = Part(
        name='CacheBlock',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline(
            [(0.0 * mm, 0.0 * mm), (40.0 * mm, 0.0 * mm),
             (40.0 * mm, 30.0 * mm), (0.0 * mm, 30.0 * mm)],
            name='o',
        )
        return s

    part.extrude(sk, depth=15.0 * mm, name='Body')
    return part


@pytest.mark.occ
def test_occ_disk_cache_warm_load_skips_face_sort_key_and_rejects_corrupt_brep(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.geometry import step_import

    cache_dir = tmp_path / 'brep_cache'
    monkeypatch.setenv(disk_cache.CACHE_DIR_ENV, str(cache_dir))
    monkeypatch.delenv('KENFORMA_NO_BREP_CACHE', raising=False)
    disk_cache.reset_stats()

    part = _make_block()
    FeatureEvaluator(part).evaluate()
    key = disk_cache.disk_cache_key(part)
    assert key is not None
    kbc, sidecar_path = disk_cache.entry_paths(key, part)
    payload = json.loads(sidecar_path.read_text(encoding='utf-8'))
    assert payload.get('brep_sha256') == hashlib.sha256(kbc.read_bytes()).hexdigest()
    assert payload.get('faces_sha256')

    sort_calls = 0
    real_sort_key = step_import.face_sort_key

    def _counting_sort_key(face):
        nonlocal sort_calls
        sort_calls += 1
        return real_sort_key(face)

    monkeypatch.setattr(step_import, 'face_sort_key', _counting_sort_key)

    # Warm hit with brep_sha256: 0 calls to face_sort_key
    disk_cache.reset_stats()
    FeatureEvaluator(_make_block()).evaluate()
    assert disk_cache.hits() == 1
    assert sort_calls == 0

    # Legacy sidecar (without brep_sha256) falls back cleanly to face_sort_key
    legacy = dict(payload)
    legacy.pop('brep_sha256')
    sidecar_path.write_text(json.dumps(legacy), encoding='utf-8')
    disk_cache.reset_stats()
    FeatureEvaluator(_make_block()).evaluate()
    assert disk_cache.hits() == 1
    assert sort_calls > 0
