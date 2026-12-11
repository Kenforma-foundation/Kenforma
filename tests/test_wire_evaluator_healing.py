"""Live wiring tests for FeatureEvaluator boolean healing & caching hooks."""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step.errors import FeatureBuildError
from kenforma.export._step.evaluator import FeatureEvaluator
from kenforma.geometry.incremental_tess_cache import IncrementalTessCache
from kenforma.geometry.persistent_brep_cache import PersistentBRepDiskCache
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_box_part(name: str = "wire_box", size_mm: float = 30.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    s = size_mm * mm
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (s, z), (s, s), (z, s)], name="outline")
        return sk

    part.extrude(base_sk, depth=20.0 * mm, name="BasePad")
    return part


def test_zero_occ_evaluator_wires_healing_and_caches(tmp_path: Path) -> None:
    part = _make_box_part()
    cache_dir = tmp_path / "persistent_brep"
    ev = FeatureEvaluator(
        part,
        boolean_healing=True,
        tess_cache=True,
        persistent_cache=cache_dir,
    )
    assert ev._boolean_healing is True
    assert ev.boolean_healing_events == ()
    assert isinstance(ev._tess_cache, IncrementalTessCache)
    assert isinstance(ev._persistent_cache, PersistentBRepDiskCache)


def test_plain_native_boolean_falls_back_to_boolean_healing(monkeypatch: pytest.MonkeyPatch) -> None:
    part = _make_box_part()
    ev = FeatureEvaluator(part, boolean_healing=True)

    def _boom(*_args, **_kwargs):
        raise RuntimeError("simulated BOPAlgo exact/fuzzy failure")

    def _noop(*_args, **_kwargs) -> None:
        return None

    monkeypatch.setattr(ev, "_boolean_op", _boom)
    monkeypatch.setattr(ev, "_validate_boolean_result", _noop)
    monkeypatch.setattr(ev, "_warn_boolean_recovery", _noop)

    fake_res = SimpleNamespace(
        success=True,
        shape="HEALED_SOLID",
        attempts=2,
        fuzzy_used_mm=1e-5,
        unified_faces_before=10,
        unified_faces_after=6,
    )
    import kenforma.geometry.boolean_healing as bh_mod

    def _fake_heal(*_args, **_kwargs):
        return fake_res

    monkeypatch.setattr(bh_mod, "execute_healed_boolean", _fake_heal)
    out = ev._native_boolean("fuse", "A", "B")
    assert out == "HEALED_SOLID"
    assert ev._last_boolean_healing_count == 1
    assert len(ev.boolean_healing_events) == 1
    assert ev.boolean_healing_events[0]["fuzzy_used_mm"] == 1e-5

    # When boolean_healing=False, the same failure must still raise FeatureBuildError
    ev_off = FeatureEvaluator(part, boolean_healing=False)
    monkeypatch.setattr(ev_off, "_boolean_op", _boom)
    with pytest.raises(FeatureBuildError):
        ev_off._native_boolean("fuse", "A", "B")


@pytest.mark.occ
def test_live_occ_persistent_cache_incremental_tess_and_healing(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt

    part = _make_box_part("wire_occ_box", size_mm=30.0)
    cache_dir = tmp_path / "pbrep"

    # 1. Cold evaluate stores into PersistentBRepDiskCache
    ev1 = FeatureEvaluator(part, persistent_cache=cache_dir, tess_cache=True)
    _comp1, solids1 = ev1.evaluate(use_cache=True)
    assert ev1._last_persistent_cache_hit is False
    assert len(solids1) == 1
    assert BRepCheck_Analyzer(solids1[0]).IsValid()
    assert ev1._persistent_cache.stats().entry_count == 1

    # 2. Incremental tessellation: cold miss then warm 100% cache hit
    mesh1 = ev1.tessellate_solid_incremental(solids1[0])
    assert mesh1.total_faces == 6
    assert mesh1.cache_misses == 6
    assert mesh1.cache_hits == 0
    assert mesh1.indices.shape[0] > 0

    mesh2 = ev1.tessellate_solid_incremental(solids1[0])
    assert mesh2.total_faces == 6
    assert mesh2.cache_hits == 6
    assert mesh2.cache_misses == 0
    assert mesh2.hit_rate == 1.0

    # 3. Second evaluator restores from PersistentBRepDiskCache with identical volume
    ev2 = FeatureEvaluator(part, persistent_cache=cache_dir)
    _comp2, solids2 = ev2.evaluate(use_cache=True)
    assert ev2._last_persistent_cache_hit is True
    assert ev2._persistent_cache.stats().hits == 1
    p1, p2 = GProp_GProps(), GProp_GProps()
    brepgprop.VolumeProperties(solids1[0], p1)
    brepgprop.VolumeProperties(solids2[0], p2)
    assert abs(float(p1.Mass()) - float(p2.Mass())) < 1e-3

    # 4. Live OCC boolean_healing fallback recovers fused solid when _boolean_op fails
    box_a = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), gp_Pnt(20.0, 20.0, 20.0)).Shape()
    box_b = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 0.0, 0.0), gp_Pnt(30.0, 20.0, 20.0)).Shape()
    ev_heal = FeatureEvaluator(part, boolean_healing=True)

    def _fail_primary(*_args, **_kwargs):
        raise RuntimeError("forced primary BOP failure")

    monkeypatch.setattr(ev_heal, "_boolean_op", _fail_primary)
    fused = ev_heal._native_boolean("fuse", box_a, box_b)
    assert BRepCheck_Analyzer(fused).IsValid()
    assert ev_heal._last_boolean_healing_count == 1
    assert len(ev_heal.boolean_healing_events) == 1
    pf = GProp_GProps()
    brepgprop.VolumeProperties(fused, pf)
    assert abs(float(pf.Mass()) - 12000.0) < 1e-1
