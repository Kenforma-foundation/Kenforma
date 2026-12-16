"""Tests for Wave 9A Item 3: Cold-path batched booleans & default-on prefix checkpointing."""
from __future__ import annotations

import math

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step._eval_cold_fastpath import (
    DEFAULT_PREFIX_CACHE_MAX_ENTRIES,
    batched_boolean_cut_tools,
    batched_boolean_fuse_tools,
    clear_default_prefix_checkpoint_store,
    evaluate_batched_pattern_tools,
    get_default_prefix_checkpoint_store,
    prefix_cache_enabled,
    resolve_prefix_checkpoint_store,
)
from kenforma.export._step._eval_prefix_checkpoint import (
    PartialRebuildTelemetry,
    PrefixCheckpointStore,
)
from kenforma.export._step.evaluator import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_stacked_part(*, top_depth_mm: float = 10.0) -> Part:
    part = Part(
        name='default_prefix_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (50.0 * mm, z), (50.0 * mm, 40.0 * mm), (z, 40.0 * mm)], name='b0')
        return sk

    part.extrude(base_sk, depth=10.0 * mm, name='BasePad')

    @part.sketch(part.plane_from_face('BasePad.top'))
    def mid_sk(sk):
        sk.polyline(
            [(6.0 * mm, 6.0 * mm), (44.0 * mm, 6.0 * mm), (44.0 * mm, 34.0 * mm), (6.0 * mm, 34.0 * mm)],
            name='b1',
        )
        return sk

    part.extrude(mid_sk, depth=8.0 * mm, name='MidBoss')

    @part.sketch(part.plane_from_face('MidBoss.top'))
    def top_sk(sk):
        sk.polyline(
            [(14.0 * mm, 12.0 * mm), (36.0 * mm, 12.0 * mm), (36.0 * mm, 28.0 * mm), (14.0 * mm, 28.0 * mm)],
            name='b2',
        )
        return sk

    part.extrude(top_sk, depth=top_depth_mm * mm, name='TopBoss')
    return part


def _occ_volume_and_bbox(shape) -> tuple[float, tuple[float, ...]]:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    bb = Bnd_Box()
    brepbndlib.AddOptimal(shape, bb, False, False)
    return float(props.Mass()), tuple(round(float(v), 4) for v in bb.Get())


def test_prefix_cache_enabled_env_toggle(monkeypatch):
    monkeypatch.delenv('KENFORMA_PREFIX_CACHE', raising=False)
    assert prefix_cache_enabled() is True
    store, explicit = resolve_prefix_checkpoint_store(None)
    assert store is get_default_prefix_checkpoint_store()
    assert explicit is False

    for val in ('0', 'false', 'False', 'no', 'off'):
        monkeypatch.setenv('KENFORMA_PREFIX_CACHE', val)
        assert prefix_cache_enabled() is False
        s_off, exp_off = resolve_prefix_checkpoint_store(None)
        assert s_off is None and exp_off is False

    monkeypatch.setenv('KENFORMA_PREFIX_CACHE', '1')
    assert prefix_cache_enabled() is True

    # Explicit overrides always take precedence
    custom = PrefixCheckpointStore(max_entries=16)
    s_custom, exp_custom = resolve_prefix_checkpoint_store(custom)
    assert s_custom is custom and exp_custom is True

    s_false, exp_false = resolve_prefix_checkpoint_store(False)
    assert s_false is None and exp_false is False

    s_true, exp_true = resolve_prefix_checkpoint_store(True)
    assert isinstance(s_true, PrefixCheckpointStore) and exp_true is True


def test_default_prefix_store_singleton_and_clear():
    s1 = get_default_prefix_checkpoint_store()
    s2 = get_default_prefix_checkpoint_store()
    assert s1 is s2
    assert s1._max_entries == DEFAULT_PREFIX_CACHE_MAX_ENTRIES
    s1.store('k_test', 'dummy_shape', feature_index=0, feature_name='F0')
    assert s1.size >= 1
    clear_default_prefix_checkpoint_store()
    assert s1.size == 0


@pytest.mark.occ
def test_default_on_prefix_checkpointing_resumes_on_late_edit(monkeypatch):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer

    monkeypatch.delenv('KENFORMA_PREFIX_CACHE', raising=False)
    clear_default_prefix_checkpoint_store()

    # 1. Cold build with default FeatureEvaluator(part) (no manual prefix_checkpoints arg)
    part_a = _make_stacked_part(top_depth_mm=10.0)
    ev_a = FeatureEvaluator(part_a)
    _comp_a, shapes_a = ev_a.evaluate(use_cache=True)
    assert len(shapes_a) == 1
    assert BRepCheck_Analyzer(shapes_a[0]).IsValid()

    # 2. Edit only the final feature -> default-on prefix cache automatically resumes!
    part_b = _make_stacked_part(top_depth_mm=18.0)
    ev_b = FeatureEvaluator(part_b)
    _comp_b, shapes_b = ev_b.evaluate(use_cache=True)
    assert len(shapes_b) == 1
    assert BRepCheck_Analyzer(shapes_b[0]).IsValid()

    tel = ev_b.partial_rebuild_telemetry
    assert isinstance(tel, PartialRebuildTelemetry)
    assert tel.resumed_from_index == 3
    assert tel.features_skipped == 4
    assert tel.features_rebuilt == 1

    # 3. Exact parity against uncached cold reference
    ev_ref = FeatureEvaluator(_make_stacked_part(top_depth_mm=18.0), prefix_checkpoints=False)
    _comp_ref, shapes_ref = ev_ref.evaluate(use_cache=False)
    vol_b, bbox_b = _occ_volume_and_bbox(shapes_b[0])
    vol_r, bbox_r = _occ_volume_and_bbox(shapes_ref[0])
    assert vol_b == pytest.approx(vol_r, rel=1e-6, abs=1e-4)
    assert bbox_b == bbox_r


@pytest.mark.occ
def test_batched_boolean_cut_and_fuse_parity_occ():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    plate = BRepPrimAPI_MakeBox(100.0, 60.0, 10.0).Shape()
    hole_r = 4.0
    hole_tools = [
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(15.0 + i * 14.0, 30.0, -2.0), gp_Dir(0.0, 0.0, 1.0)),
            hole_r,
            14.0,
        ).Shape()
        for i in range(6)
    ]

    cut_res = batched_boolean_cut_tools(plate, hole_tools, run_parallel=True)
    assert cut_res.used_batched is True
    assert cut_res.is_valid is True
    assert cut_res.tool_count == 6
    assert BRepCheck_Analyzer(cut_res.shape).IsValid()

    expected_cut_vol = 100.0 * 60.0 * 10.0 - 6.0 * (math.pi * hole_r * hole_r * 10.0)
    cut_vol, _cut_bb = _occ_volume_and_bbox(cut_res.shape)
    assert cut_vol == pytest.approx(expected_cut_vol, rel=1e-4)

    boss_r = 3.0
    boss_h = 8.0
    boss_tools = [
        BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(15.0 + i * 14.0, 12.0, 10.0), gp_Dir(0.0, 0.0, 1.0)),
            boss_r,
            boss_h,
        ).Shape()
        for i in range(6)
    ]
    fuse_res = batched_boolean_fuse_tools(plate, boss_tools, run_parallel=True)
    assert fuse_res.used_batched is True
    assert fuse_res.is_valid is True
    assert fuse_res.tool_count == 6
    assert BRepCheck_Analyzer(fuse_res.shape).IsValid()

    expected_fuse_vol = 100.0 * 60.0 * 10.0 + 6.0 * (math.pi * boss_r * boss_r * boss_h)
    fuse_vol, _fuse_bb = _occ_volume_and_bbox(fuse_res.shape)
    assert fuse_vol == pytest.approx(expected_fuse_vol, rel=1e-4)


@pytest.mark.occ
def test_evaluate_batched_pattern_tools_linear_occ():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    plate = BRepPrimAPI_MakeBox(120.0, 40.0, 10.0).Shape()
    seed = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(15.0, 20.0, -2.0), gp_Dir(0.0, 0.0, 1.0)),
        3.5,
        14.0,
    ).Shape()

    placements = []
    for i in range(5):
        t = gp_Trsf()
        t.SetTranslation(gp_Vec(i * 22.0, 0.0, 0.0))
        placements.append(t)

    pat_res = evaluate_batched_pattern_tools(
        seed, placements, additive=False, base_shape=plate, run_parallel=True,
    )
    assert pat_res.used_batched is True
    assert pat_res.is_valid is True
    assert pat_res.tool_count == 5
    assert BRepCheck_Analyzer(pat_res.shape).IsValid()

    expected_vol = 120.0 * 40.0 * 10.0 - 5.0 * (math.pi * 3.5 * 3.5 * 10.0)
    vol, _bb = _occ_volume_and_bbox(pat_res.shape)
    assert vol == pytest.approx(expected_vol, rel=1e-4)
