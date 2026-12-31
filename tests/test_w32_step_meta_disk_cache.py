"""Tests for Wave 32 PR 1/2: persistent content-addressed STEP metadata disk cache."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry import _step_meta_disk_cache as disk_cache
from kenforma.geometry import step_import
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_box_part(name: str, lx_mm: float, ly_mm: float = 30.0, lz_mm: float = 20.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane, name='sk')
    def sk(s):
        s.polyline(
            [(0.0 * mm, 0.0 * mm), (lx_mm * mm, 0.0 * mm),
             (lx_mm * mm, ly_mm * mm), (0.0 * mm, ly_mm * mm)],
            name='outline',
        )
        return s

    part.extrude(sk, depth=lz_mm * mm, name='Body')
    return part


def test_step_meta_disk_cache_roundtrip_merge_and_opt_out(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache_dir = tmp_path / 'step_meta'
    monkeypatch.setenv('KENFORMA_STEP_META_CACHE_DIR', str(cache_dir))
    monkeypatch.delenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', raising=False)

    digest = 'sha256:' + 'a' * 64
    bbox = ((0.0, 0.0, 0.0), (0.04, 0.03, 0.02))
    p_bbox = disk_cache.save_step_meta_to_disk(digest, bbox_si=bbox)
    assert p_bbox is not None and p_bbox.is_file()

    # Merging face_suffixes + boolean flags preserves bbox_si and isolates s1_ver=1 vs s1_ver=2
    disk_cache.save_step_meta_to_disk(digest, s1_ver=1, face_suffixes=('plane_0', 'plane_1'), validated=True)
    disk_cache.save_step_meta_to_disk(digest, s1_ver=2, face_suffixes=('plane_1', 'plane_0'), has_pmi=False, has_colors=False)
    loaded = disk_cache.load_step_meta_from_disk(digest)
    assert disk_cache.parse_cached_bbox_si(loaded) == bbox
    assert disk_cache.parse_cached_face_suffixes(loaded, 1) == ('plane_0', 'plane_1')
    assert disk_cache.parse_cached_face_suffixes(loaded, 2) == ('plane_1', 'plane_0')
    assert disk_cache.parse_cached_bool(loaded, 'validated') is True
    assert disk_cache.parse_cached_bool(loaded, 'has_pmi') is False
    assert disk_cache.parse_cached_bool(loaded, 'has_colors') is False

    # Env opt-out disables both reads and writes
    monkeypatch.setenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', '1')
    assert disk_cache.load_step_meta_from_disk(digest) is None
    assert disk_cache.save_step_meta_to_disk('sha256:' + 'b' * 64, bbox_si=bbox) is None


@pytest.mark.occ
def test_occ_disk_meta_cache_bypasses_step_reader_after_clear_and_invalidates_same_mtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip('OCC.Core.STEPControl', reason='pythonocc-core required')
    from kenforma.export import export_step

    cache_dir = tmp_path / 'step_meta_cache'
    monkeypatch.setenv('KENFORMA_STEP_META_CACHE_DIR', str(cache_dir))
    monkeypatch.delenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', raising=False)
    step_import.clear_step_import_cache()

    step_path = tmp_path / 'box.step'
    assert export_step(_make_box_part('Box40', 40.0), str(step_path)).success

    reader_creations = 0
    real_reader_call = step_import._reader_call

    def _counting_reader_call(context: str, fn):
        nonlocal reader_creations
        if context.startswith('STEPControl_Reader failed for'):
            reader_creations += 1
        return real_reader_call(context, fn)

    monkeypatch.setattr(step_import, '_reader_call', _counting_reader_call)

    # Cold run populates disk cache
    p1 = Part(name='Cold', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    n1 = p1.import_step(str(step_path), name='Body')
    bb1 = step_import.imported_node_bbox_si(p1, n1)
    assert reader_creations == 1
    assert bb1 is not None and len(p1.named_faces()) == 6
    assert list(cache_dir.glob('*.json'))

    # Simulate fresh process: wipe all in-memory caches
    step_import.clear_step_import_cache()

    # Warm disk hit: FULL Part.import_step() + propagate_import_faces + bbox -> ZERO STEPControl_Reader calls
    p2 = Part(name='Warm', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    n2 = p2.import_step(str(step_path), name='Body')
    bb2 = step_import.imported_node_bbox_si(p2, n2)
    assert reader_creations == 1
    assert sorted(f.identifier for f in p2.named_faces()) == sorted(f.identifier for f in p1.named_faces())
    assert bb2 == bb1

    # Same-size, same-mtime byte rewrite MUST miss disk cache (content-addressed SHA-256)
    orig_bytes = step_path.read_bytes()
    orig_stat = os.stat(step_path)
    other_path = tmp_path / 'box80.step'
    assert export_step(_make_box_part('Box80', 80.0), str(other_path)).success
    new_bytes = other_path.read_bytes()
    if len(new_bytes) < len(orig_bytes):
        new_bytes = new_bytes + b' ' * (len(orig_bytes) - len(new_bytes))
    step_path.write_bytes(new_bytes)
    os.utime(step_path, ns=(orig_stat.st_atime_ns, orig_stat.st_mtime_ns))

    step_import.clear_step_import_cache()
    p3 = Part(name='Rewritten', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    n3 = p3.import_step(str(step_path), name='Body')
    bb3 = step_import.imported_node_bbox_si(p3, n3)
    assert reader_creations == 2
    assert bb3 is not None and (bb3[1][0] - bb3[0][0]) * 1000.0 == pytest.approx(80.0, abs=0.5)

    # fast_import=True caches validated_fast=True -> 0 reader calls on warm launch,
    # while fast_import=False still validates once when only validated_fast=True is cached.
    fast_step = tmp_path / 'vendor_fast.step'
    assert export_step(_make_box_part('VendorBox', 55.0), str(fast_step)).success
    step_import.clear_step_import_cache()
    pf1 = Part(name='FastCold', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    pf1.import_step(str(fast_step), name='Vendor', fast_import=True)
    assert reader_creations == 3

    step_import.clear_step_import_cache()
    pf2 = Part(name='FastWarm', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    pf2.import_step(str(fast_step), name='Vendor', fast_import=True)
    assert reader_creations == 3

    step_import.clear_step_import_cache()
    pf3 = Part(name='FullUpgrade', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    pf3.import_step(str(fast_step), name='Vendor', fast_import=False)
    assert reader_creations == 4
