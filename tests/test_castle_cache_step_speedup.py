"""Tests for PersistentBRepDiskCache warm-hit priority and STEP output caching."""
from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step.evaluator import FeatureEvaluator
from kenforma.export.step import (
    _STEP_OUTPUT_CACHE,
    StepExportConfig,
    _step_output_cache_key,
    clear_step_output_cache,
    export_step,
)
from kenforma.geometry.persistent_brep_cache import PersistentBRepDiskCache
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_sample_part(name: str = "cache_step_box", depth_mm: float = 15.0) -> Part:
    part = Part(
        name=name,
        units=UnitSystem("mm", "degree"),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm
    w = 35.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (w, z), (w, w), (z, w)], name="rect")
        return sk

    part.extrude(base_sk, depth=depth_mm * mm, name="Pad")
    return part


def test_zero_occ_step_cache_key_and_mixin_binding(monkeypatch: pytest.MonkeyPatch) -> None:
    p1 = _make_sample_part("kbox", depth_mm=15.0)
    p2 = _make_sample_part("kbox", depth_mm=25.0)
    cfg = StepExportConfig()
    k1 = _step_output_cache_key(p1, cfg)
    k2 = _step_output_cache_key(p2, cfg)
    assert k1 is not None and k2 is not None and k1 != k2

    monkeypatch.setenv("KENFORMA_STEP_CACHE", "0")
    assert _step_output_cache_key(p1, cfg) is None

    # Verify Round 2 extracted loft mixins remain bound on FeatureEvaluator
    for attr in (
        "_loft",
        "_loft_wrapped",
        "_loft_guide_precheck",
        "_chord_frame",
        "_multi_guide_loft_solid",
        "_refuse_crossing_guides",
        "_guided_loft_solid",
    ):
        assert hasattr(FeatureEvaluator, attr), f"Missing mixin method {attr}"


@pytest.mark.occ
def test_occ_persistent_cache_warm_hit_and_step_output_cache(tmp_path: Path) -> None:
    pytest.importorskip("OCC.Core.BRepPrimAPI", reason="pythonocc-core required")
    clear_step_output_cache()
    part = _make_sample_part("occ_cache_box", depth_mm=18.0)
    pcache = PersistentBRepDiskCache(tmp_path / "pbrep")

    # 1. Cold evaluate populates persistent cache (both disk + hot shape)
    ev1 = FeatureEvaluator(part, persistent_cache=pcache)
    _c1, s1 = ev1.evaluate(use_cache=True)
    assert ev1._last_persistent_cache_hit is False
    assert len(s1) == 1
    assert pcache.stats().entry_count == 1

    # 2. Warm evaluate hits persistent cache FIRST (in-memory hot shape)
    ev2 = FeatureEvaluator(part, persistent_cache=pcache)
    _c2, s2 = ev2.evaluate(use_cache=True)
    assert ev2._last_persistent_cache_hit is True
    assert len(s2) == 1
    assert pcache.stats().hits >= 1

    # 3. Cross-process disk deserialize hit (after dropping in-memory hot shapes)
    pcache._hot_brep_shapes.clear()
    ev3 = FeatureEvaluator(part, persistent_cache=pcache)
    _c3, s3 = ev3.evaluate(use_cache=True)
    assert ev3._last_persistent_cache_hit is True
    assert len(s3) == 1
    assert pcache.stats().hits >= 2

    # 4. STEP export cold vs warm: deterministic cache population & byte-identical AP214 output
    cold_step = tmp_path / "cold.step"
    warm_step = tmp_path / "warm.step"
    res_cold = export_step(part, cold_step)
    assert len(_STEP_OUTPUT_CACHE) == 1
    res_warm = export_step(part, warm_step)

    assert res_cold.success and res_warm.success
    assert res_warm.file_size_bytes == res_cold.file_size_bytes > 500
    assert cold_step.read_bytes() == warm_step.read_bytes()
