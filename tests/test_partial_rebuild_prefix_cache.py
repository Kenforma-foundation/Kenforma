"""Tests for Track 1 (prefix checkpoint partial rebuild + parallel STEP export)
and Track 4 (FeatureEvaluator mixin decomposition < 5,000 LOC).
"""
from __future__ import annotations

from pathlib import Path

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step._eval_prefix_checkpoint import (
    PartialRebuildTelemetry,
    PrefixCheckpointStore,
)
from kenforma.export._step._parallel_step_export import (
    evaluate_independent_tools_parallel,
    export_solids_streaming_step,
)
from kenforma.export._step.evaluator import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_multifeature_part(*, top_boss_depth_mm: float = 12.0) -> Part:
    """Build a deterministic 6-feature Part (3 sketches + 3 solid ops)."""
    part = Part(
        name='prefix_ckpt_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_profile(sk):
        sk.polyline(
            [(z, z), (50.0 * mm, z), (50.0 * mm, 40.0 * mm), (z, 40.0 * mm)],
            name='base_outline',
        )
        return sk

    part.extrude(base_profile, depth=10.0 * mm, name='BasePad')

    @part.sketch(part.plane_from_face('BasePad.top'))
    def mid_profile(sk):
        sk.polyline(
            [
                (5.0 * mm, 5.0 * mm),
                (45.0 * mm, 5.0 * mm),
                (45.0 * mm, 35.0 * mm),
                (5.0 * mm, 35.0 * mm),
            ],
            name='mid_outline',
        )
        return sk

    part.extrude(mid_profile, depth=8.0 * mm, name='MidBoss')

    @part.sketch(part.plane_from_face('MidBoss.top'))
    def top_profile(sk):
        sk.polyline(
            [
                (12.0 * mm, 10.0 * mm),
                (38.0 * mm, 10.0 * mm),
                (38.0 * mm, 30.0 * mm),
                (12.0 * mm, 30.0 * mm),
            ],
            name='top_outline',
        )
        return sk

    part.extrude(top_profile, depth=top_boss_depth_mm * mm, name='TopBoss')
    return part


def _shape_metrics(shape) -> tuple[float, tuple[float, ...], int]:
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = float(props.Mass())

    bb = Bnd_Box()
    brepbndlib.AddOptimal(shape, bb, False, False)
    bbox = tuple(round(float(v), 4) for v in bb.Get())

    n_faces = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        n_faces += 1
        exp.Next()
    return vol, bbox, n_faces


def test_prefix_checkpoint_store_longest_prefix_and_eviction():
    store = PrefixCheckpointStore(max_entries=2)
    digests = ['h0', 'h1', 'h2']
    assert store.find_longest_prefix(digests) is None
    assert store.misses == 1

    store.store('h0', 'shape0', feature_index=0, feature_name='F0', warnings=('w0',))
    store.store('h1', 'shape1', feature_index=1, feature_name='F1')
    assert store.size == 2
    assert store.stores == 2

    hit = store.find_longest_prefix(digests)
    assert hit is not None
    idx, entry = hit
    assert idx == 1
    assert entry.shape == 'shape1'
    assert store.hits == 1

    capped = store.find_longest_prefix(digests, through_at_most=0)
    assert capped is not None
    assert capped[0] == 0
    assert capped[1].warnings == ('w0',)

    # Adding a 3rd entry evicts the LRU entry ('h1' was touched before 'h0')
    store.store('h2', 'shape2', feature_index=2, feature_name='F2')
    assert store.size == 2
    assert store.evictions == 1
    assert store.find_longest_prefix(['h1']) is None

    store.clear()
    assert store.size == 0


def test_evaluate_independent_tools_parallel_order_and_edge_cases():
    empty = evaluate_independent_tools_parallel([])
    assert empty.tool_count == 0
    assert empty.succeeded == 0
    assert empty.shapes == ()

    single = evaluate_independent_tools_parallel([lambda: 'only'])
    assert single.tool_count == 1
    assert single.succeeded == 1
    assert single.shapes == ('only',)

    builders = [(lambda i=i: f'tool_{i}') for i in range(6)]
    res = evaluate_independent_tools_parallel(builders, max_workers=3)
    assert res.tool_count == 6
    assert res.succeeded == 6
    assert res.shapes == tuple(f'tool_{i}' for i in range(6))


def test_evaluator_v040_mixins_bound_and_under_5000_loc():
    for attr in (
        'partial_rebuild_telemetry',
        '_try_resume_prefix_checkpoint',
        '_record_prefix_checkpoint',
        '_boolean_op',
        '_extrude',
        '_revolve',
        '_sweep',
        '_loft',
        '_occ_wire',
        '_sketch_to_face',
    ):
        assert hasattr(FeatureEvaluator, attr), f'Missing {attr} on FeatureEvaluator'

    eval_path = (
        Path(__file__).resolve().parents[1]
        / 'kenforma' / 'export' / '_step' / 'evaluator.py'
    )
    loc = len(eval_path.read_text(encoding='utf-8').splitlines())
    assert loc < 5000, f'evaluator.py must be < 5000 LOC, got {loc}'


@pytest.mark.occ
def test_partial_rebuild_resumes_from_prefix_checkpoint_and_matches_cold():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')

    store = PrefixCheckpointStore(max_entries=64)

    # 1. Cold build populates per-feature prefix checkpoints
    part_cold = _make_multifeature_part(top_boss_depth_mm=12.0)
    ev_cold = FeatureEvaluator(part_cold, prefix_checkpoints=store)
    _compound_cold, shapes_cold = ev_cold.evaluate(use_cache=True)
    assert len(shapes_cold) == 1
    tel_cold = ev_cold.partial_rebuild_telemetry
    assert isinstance(tel_cold, PartialRebuildTelemetry)
    assert tel_cold.resumed_from_index == -1
    assert tel_cold.features_skipped == 0
    assert tel_cold.checkpoints_stored >= 3
    assert store.size >= 3

    # 2. Edit only the last feature (TopBoss depth: 12 mm -> 20 mm)
    part_edited = _make_multifeature_part(top_boss_depth_mm=20.0)
    ev_partial = FeatureEvaluator(part_edited, prefix_checkpoints=store)
    _compound_partial, shapes_partial = ev_partial.evaluate(use_cache=True)
    assert len(shapes_partial) == 1
    tel_partial = ev_partial.partial_rebuild_telemetry
    assert isinstance(tel_partial, PartialRebuildTelemetry)
    # 6 features total: 0:base_profile, 1:BasePad, 2:mid_profile, 3:MidBoss,
    # 4:top_profile (sketch), 5:TopBoss (edited). Resumes from index 3 (MidBoss),
    # skips 0..3, registers top_profile, and rebuilds only TopBoss.
    assert tel_partial.resumed_from_index == 3
    assert tel_partial.features_skipped == 4
    assert tel_partial.features_rebuilt == 1
    assert tel_partial.checkpoints_stored == 1
    assert store.hits >= 1

    # 3. Verify exact geometric equivalence against a fresh uncached cold build
    ev_ref = FeatureEvaluator(_make_multifeature_part(top_boss_depth_mm=20.0))
    _compound_ref, shapes_ref = ev_ref.evaluate(use_cache=False)
    assert len(shapes_ref) == 1

    vol_p, bbox_p, faces_p = _shape_metrics(shapes_partial[0])
    vol_r, bbox_r, faces_r = _shape_metrics(shapes_ref[0])
    assert vol_p == pytest.approx(vol_r, rel=1e-6, abs=1e-4)
    assert bbox_p == bbox_r
    assert faces_p == faces_r


@pytest.mark.occ
def test_parallel_tools_and_streaming_step_export_occ(tmp_path):
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    res = evaluate_independent_tools_parallel(
        [
            lambda: BRepPrimAPI_MakeBox(20.0, 20.0, 10.0).Shape(),
            lambda: BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(40.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
                8.0,
                15.0,
            ).Shape(),
        ],
        max_workers=2,
    )
    assert res.tool_count == 2
    assert res.succeeded == 2
    assert len(res.shapes) == 2

    out_pair = tmp_path / 'streaming_pair.step'
    step_pair = export_solids_streaming_step(res.shapes, out_pair, max_workers=2)
    assert step_pair.path == out_pair
    assert step_pair.solid_count == 2
    assert step_pair.entity_count > 100
    assert step_pair.file_size_bytes > 500
    assert len(step_pair.sha256_hex) == 64
    assert b'ISO-10303-21;' in out_pair.read_bytes()

    out_single = tmp_path / 'streaming_single.step'
    step_single = export_solids_streaming_step([res.shapes[0]], out_single)
    assert step_single.solid_count == 1
    assert step_single.entity_count > 50
    assert step_single.file_size_bytes > 300
    assert len(step_single.sha256_hex) == 64
