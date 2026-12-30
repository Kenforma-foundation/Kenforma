"""Tests for Wave 31 PR 2/3: in-process content/stat-keyed STEP import cache."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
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


def test_step_import_cache_env_opt_out_and_hash_invalidation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    step_import.clear_step_import_cache()
    monkeypatch.delenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', raising=False)
    assert step_import._step_import_cache_enabled() is True

    f = tmp_path / 'sample.step'
    f.write_text('ISO-10303-21;\n/* v1 */\nEND-ISO-10303-21;\n', encoding='utf-8')
    d1 = step_import.hash_step_file(f)
    assert d1 == step_import.hash_step_file(f)

    # Modify file content -> hash changes even when size and mtime are identical
    f.write_text('ISO-10303-21;\n/* v2 */\nEND-ISO-10303-21;\n', encoding='utf-8')
    d2 = step_import.hash_step_file(f)
    assert d2 != d1

    # Clear empties all internal caches
    step_import.clear_step_import_cache()
    assert len(step_import._STEP_COMPOUND_CACHE) == 0

    # Env opt-out disables caching
    monkeypatch.setenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', '1')
    assert step_import._step_import_cache_enabled() is False
    assert step_import.hash_step_file(f) == d2
    assert len(step_import._STEP_COMPOUND_CACHE) == 0


@pytest.mark.occ
def test_occ_step_import_cache_hits_once_invalidates_on_change_and_clears(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    pytest.importorskip('OCC.Core.STEPControl', reason='pythonocc-core required')
    from kenforma.export import export_step

    monkeypatch.delenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', raising=False)
    step_import.clear_step_import_cache()

    step_path = tmp_path / 'box.step'
    res1 = export_step(_make_box_part('Box40', 40.0), str(step_path))
    assert res1.success

    reader_creations = 0
    real_reader_call = step_import._reader_call

    def _counting_reader_call(context: str, fn):
        nonlocal reader_creations
        if context.startswith('STEPControl_Reader failed for'):
            reader_creations += 1
        return real_reader_call(context, fn)

    monkeypatch.setattr(step_import, '_reader_call', _counting_reader_call)

    # Repeated read_step_compound calls (with and without content_hash) hit cache
    digest = step_import.hash_step_file(step_path)
    shape1, n1 = step_import.read_step_compound(step_path)
    shape2, n2 = step_import.read_step_compound(step_path, content_hash=digest)
    shape3, n3 = step_import.read_step_compound(step_path)
    assert reader_creations == 1
    assert n1 == n2 == n3 >= 1
    assert shape1 is not shape2 and shape2 is not shape3

    # Multiple Parts importing the same STEP file reuse compound, bbox & face-suffix caches
    p1 = Part(name='Imp1', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    p2 = Part(name='Imp2', units=UnitSystem('mm', 'degree'), material=Material.aluminum(), registry=ColorRegistry())
    n_p1 = p1.import_step(str(step_path), name='Body')
    n_p2 = p2.import_step(str(step_path), name='Body')
    assert reader_creations == 1
    assert p1.named_faces() == p2.named_faces()
    bb1 = step_import.imported_node_bbox_si(p1, n_p1)
    bb2 = step_import.imported_node_bbox_si(p2, n_p2)
    assert bb1 == bb2 and bb1 is not None
    assert (bb1[1][0] - bb1[0][0]) * 1000.0 == pytest.approx(40.0, abs=0.5)

    # Overwriting STEP file with new geometry invalidates cache automatically
    res2 = export_step(_make_box_part('Box80', 80.0), str(step_path))
    assert res2.success
    st = os.stat(step_path)
    os.utime(step_path, ns=(st.st_atime_ns, st.st_mtime_ns + 1_000_000))
    shape4, _ = step_import.read_step_compound(step_path)
    assert reader_creations == 2
    bb4 = step_import.shape_bbox_si(shape4)
    assert bb4 is not None and (bb4[1][0] - bb4[0][0]) * 1000.0 == pytest.approx(80.0, abs=0.5)

    # clear_step_import_cache() forces a fresh read
    step_import.clear_step_import_cache()
    step_import.read_step_compound(step_path)
    assert reader_creations == 3

    # KENFORMA_DISABLE_STEP_IMPORT_CACHE=1 bypasses cache on every call
    monkeypatch.setenv('KENFORMA_DISABLE_STEP_IMPORT_CACHE', '1')
    step_import.read_step_compound(step_path)
    step_import.read_step_compound(step_path)
    assert reader_creations == 5
