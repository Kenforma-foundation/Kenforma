"""Tests for Cold-Path B-Rep Phase 3: unified multi-tool boolean batching & binding speedups."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from types import SimpleNamespace

import pytest

from kenforma.drawing.binding.match import _build_candidate_index, _finite_scores
from kenforma.export._step._batch_boolean import (
    DEFAULT_PHASE3_CHUNK_SIZE,
    plan_phase3_cold_batches,
    validate_solid_fast,
)
from kenforma.part.feature_names import (
    OccurrenceFeatureIndex,
    lookup_face_source,
    lookup_sketch,
)


@dataclass
class _StubNode:
    name: str
    kind: str
    params: dict
    suppressed: bool = False


def test_plan_phase3_coalesces_subtractive_cut_extrude_and_revolve():
    sk_map = {
        'sk_base': (object(), None),
        'sk_cut': (object(), None),
        'sk_rev': (object(), None),
        'sk_add': (object(), None),
        'sk_dep': (object(), SimpleNamespace(source_face='C1.top')),
    }
    nodes = [
        _StubNode('Base', 'extrude', {'sketch': 'sk_base', 'depth_si': 0.02}),
        _StubNode('Add1', 'extrude', {'sketch': 'sk_add', 'depth_si': 0.01}),
        _StubNode('Add2', 'extrude', {'sketch': 'sk_add', 'depth_si': 0.01}),
        _StubNode('G1', 'revolve', {'sketch': 'sk_rev', 'hollow': True}),
        _StubNode('C1', 'cut_extrude', {'sketch': 'sk_cut', 'depth_si': 0.01}),
        _StubNode('C2', 'cut_extrude', {'sketch': 'sk_dep', 'depth_si': 0.01}),
    ]
    groups = plan_phase3_cold_batches(nodes, sk_map)
    assert [[n.name for n in g] for g in groups] == [
        ['Base'],
        ['Add1', 'Add2'],
        ['G1', 'C1'],
        ['C2'],
    ]
    stopped = plan_phase3_cold_batches(nodes, sk_map, stop_after='C1')
    assert [[n.name for n in g] for g in stopped] == [
        ['Base'],
        ['Add1', 'Add2'],
        ['G1', 'C1'],
    ]
    assert DEFAULT_PHASE3_CHUNK_SIZE >= 128
    assert validate_solid_fast(None) is False


def test_pinned_feature_names_lookup_and_candidate_index_parity():
    sk1 = _StubNode('SkA', 'sketch', {})
    ex1 = _StubNode('Pad', 'extrude', {})
    ex2 = _StubNode('Pad', 'extrude', {})
    feats = [sk1, ex1, ex2]

    class _MockPart:
        def __init__(self):
            self._features = feats
            self._feature_index = OccurrenceFeatureIndex(feats)
            self._pinned_tree_token = ('tok', 1)

    part = _MockPart()
    assert lookup_sketch(part, 'SkA') is sk1
    assert lookup_sketch(part, 'SkA') is sk1
    assert lookup_sketch(part, 'Missing') is None
    assert lookup_face_source(part, 'Pad') is ex1
    assert lookup_face_source(part, 'Pad.occ_2') is ex2
    assert lookup_face_source(part, 'Missing') is None

    # Candidate index must match unindexed _finite_scores exactly
    candidates = [
        ((f'p{i}',), {
            'kind': 'plane',
            'normal': (0.0, 0.0, 1.0),
            'point': (float(i * 20), 0.0, 0.0),
            'bbox': (float(i * 20 - 5), -5.0, 0.0, float(i * 20 + 5), 5.0, 0.0),
        })
        for i in range(15)
    ]
    expected = {'kind': 'plane', 'normal': (0.0, 0.0, 1.0), 'point': (60.0, 0.0, 0.0)}
    idx = _build_candidate_index(candidates)
    assert idx is not None
    ref = _finite_scores(expected, candidates, span_term=False, limit=15.0)
    fast = _finite_scores(expected, candidates, span_term=False, limit=15.0, _index=idx)
    assert [(round(s, 6), f) for s, f, _ in fast] == [(round(s, 6), f) for s, f, _ in ref]


def test_zero_occ_import_hygiene_phase3_module():
    code = (
        'import sys, kenforma.export._step._batch_boolean; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_castle_dice_tower_phase3_exact_parity():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE, TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.runner import KenformaRunner

    res = KenformaRunner().run('examples/castle_dice_tower.kenforma')
    assert res.success and res.part is not None
    part = res.part

    # Pure uncached cold evaluation (Phase 3)
    t0 = time.perf_counter()
    ev_uncached = FeatureEvaluator(part)
    compound, solids = ev_uncached.evaluate(use_cache=False)
    uncached_ms = (time.perf_counter() - t0) * 1000.0

    # Empty disk-cache cold evaluation (Phase 3 + store_evaluated)
    prev_dir = os.environ.get('KENFORMA_BREP_CACHE_DIR')
    prev_pc = os.environ.get('KENFORMA_PREFIX_CACHE')
    try:
        with tempfile.TemporaryDirectory() as td:
            os.environ['KENFORMA_BREP_CACHE_DIR'] = td
            os.environ['KENFORMA_PREFIX_CACHE'] = '0'
            t1 = time.perf_counter()
            ev_cold = FeatureEvaluator(part)
            compound_cached, _ = ev_cold.evaluate()
            cold_ms = (time.perf_counter() - t1) * 1000.0
    finally:
        if prev_dir is None:
            os.environ.pop('KENFORMA_BREP_CACHE_DIR', None)
        else:
            os.environ['KENFORMA_BREP_CACHE_DIR'] = prev_dir
        if prev_pc is None:
            os.environ.pop('KENFORMA_PREFIX_CACHE', None)
        else:
            os.environ['KENFORMA_PREFIX_CACHE'] = prev_pc

    assert solids and len(solids) == 1
    assert BRepCheck_Analyzer(compound).IsValid() is True
    assert BRepCheck_Analyzer(compound_cached).IsValid() is True

    vp = GProp_GProps()
    brepgprop.VolumeProperties(compound, vp)
    assert vp.Mass() == pytest.approx(548886.54, abs=0.5)

    vp_c = GProp_GProps()
    brepgprop.VolumeProperties(compound_cached, vp_c)
    assert vp_c.Mass() == pytest.approx(vp.Mass(), abs=1e-3)

    exp = TopExp_Explorer(compound, TopAbs_FACE)
    n_faces = 0
    while exp.More():
        n_faces += 1
        exp.Next()
    assert n_faces == 1272

    fb = ShapeAnalysis_FreeBounds(compound)
    free_exp = TopExp_Explorer(fb.GetOpenWires(), TopAbs_EDGE)
    assert not free_exp.More()

    bb = Bnd_Box()
    brepbndlib.AddOptimal(compound, bb, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bb.Get()
    assert (xmax - xmin) > 80.0 and (ymax - ymin) > 80.0 and (zmax - zmin) > 150.0

    assert ev_uncached._last_batched_cut_count == 158
    assert ev_uncached._last_batched_feature_count == 173
    # Record timings for diagnostic visibility without timing assertions
    print(f'castle_dice_tower Phase 3: uncached={uncached_ms:.1f} ms, cold_cached={cold_ms:.1f} ms')


@pytest.mark.occ
def test_occ_mixed_subtractive_batch_matches_sequential_and_disjoint_fallback():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    from kenforma.color import ColorRegistry
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.part import Material, Part
    from kenforma.units import UnitSystem, mm

    def _build_part(include_disjoint: bool = False) -> Part:
        p = Part(
            name='mixed_sub_test',
            units=UnitSystem('mm', 'degree'),
            material=Material.aluminum(),
            registry=ColorRegistry(),
        )

        @p.sketch(p.XY_plane)
        def base_sk(sk):
            sk.polyline([(0 * mm, 0 * mm), (60 * mm, 0 * mm), (60 * mm, 60 * mm), (0 * mm, 60 * mm)])
            return sk

        p.extrude(base_sk, depth=30 * mm, name='Block')

        @p.sketch(p.XY_plane)
        def cut1_sk(sk):
            sk.polyline([(10 * mm, 10 * mm), (20 * mm, 10 * mm), (20 * mm, 20 * mm), (10 * mm, 20 * mm)])
            return sk

        p.cut_extrude(cut1_sk, depth=30 * mm, name='Cut1')

        @p.sketch(p.XY_plane)
        def cut2_sk(sk):
            if include_disjoint:
                sk.polyline([(200 * mm, 200 * mm), (210 * mm, 200 * mm), (210 * mm, 210 * mm), (200 * mm, 210 * mm)])
            else:
                sk.polyline([(35 * mm, 35 * mm), (45 * mm, 35 * mm), (45 * mm, 45 * mm), (35 * mm, 45 * mm)])
            return sk

        p.cut_extrude(cut2_sk, depth=30 * mm, name='Cut2')
        return p

    p_ok = _build_part(include_disjoint=False)
    c_batched, _ = FeatureEvaluator(p_ok, batch_cuts=True).evaluate(use_cache=False)
    c_seq, _ = FeatureEvaluator(p_ok, batch_cuts=False).evaluate(use_cache=False)
    assert BRepCheck_Analyzer(c_batched).IsValid() is True
    vp_b, vp_s = GProp_GProps(), GProp_GProps()
    brepgprop.VolumeProperties(c_batched, vp_b)
    brepgprop.VolumeProperties(c_seq, vp_s)
    assert vp_b.Mass() == pytest.approx(vp_s.Mass(), abs=1e-3)

    # Disjoint tool must fall back to sequential and emit zero-removal warning
    p_disjoint = _build_part(include_disjoint=True)
    ev_disj = FeatureEvaluator(p_disjoint, batch_cuts=True)
    c_disj, _ = ev_disj.evaluate(use_cache=False)
    assert BRepCheck_Analyzer(c_disj).IsValid() is True
    assert any('removed no material' in w for w in ev_disj.warnings)
