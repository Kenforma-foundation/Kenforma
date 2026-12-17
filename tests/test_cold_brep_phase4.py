"""Tests for Cold-Path B-Rep Phase 4: analytic occ_attrs fast-path, plane pre-filter & normal pruning."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time

import pytest

from kenforma.drawing.binding.match import _build_candidate_index, _finite_scores
from kenforma.export._step._batch_boolean import prefilter_faces_for_expected


def test_prefilter_faces_plain_fallbacks():
    dummy = [object() for _ in range(10)]
    assert prefilter_faces_for_expected(dummy, {'kind': 'plane', 'normal': (0, 0, 1), 'point': (0, 0, 0)}) == dummy
    big = [object() for _ in range(40)]
    assert prefilter_faces_for_expected(big, None) == big
    assert prefilter_faces_for_expected(big, {'kind': 'cylinder', 'radius': 5.0}) == big


def test_candidate_index_vectorized_normal_pruning_parity():
    candidates = []
    for i in range(20):
        # Mix parallel (+Z), anti-parallel (-Z), perpendicular (+X, +Y), and normal-less planes
        nrm = [(0.0, 0.0, 1.0), (0.0, 0.0, -1.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), None][i % 5]
        attrs = {
            'kind': 'plane',
            'point': (0.0, 0.0, float(i % 4)),
            'bbox': (-5.0, -5.0, float(i % 4), 5.0, 5.0, float(i % 4)),
        }
        if nrm is not None:
            attrs['normal'] = nrm
        candidates.append(((f'f{i}',), attrs))

    expected = {'kind': 'plane', 'normal': (0.0, 0.0, 1.0), 'point': (0.0, 0.0, 0.0)}
    idx = _build_candidate_index(candidates)
    assert idx is not None and idx['plane_bb_arr'] is not None
    ref = _finite_scores(expected, candidates, span_term=False, limit=15.0)
    fast = _finite_scores(expected, candidates, span_term=False, limit=15.0, _index=idx)
    assert [(round(s, 6), f) for s, f, _ in fast] == [(round(s, 6), f) for s, f, _ in ref]


def test_zero_occ_import_hygiene_phase4():
    code = (
        'import sys, kenforma.export._step._batch_boolean, kenforma.drawing.binding.match; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


@pytest.mark.occ
def test_occ_canonical_analytic_faces_fast_path_parity():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeSphere,
        BRepPrimAPI_MakeTorus,
    )
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    from kenforma.drawing.binding.occ_attrs import occ_face_attrs

    shapes = [
        (BRepPrimAPI_MakeBox(20.0, 20.0, 10.0).Shape(), 'plane'),
        (BRepPrimAPI_MakeCylinder(10.0, 20.0).Shape(), 'cylinder'),
        (BRepPrimAPI_MakeCone(10.0, 4.0, 20.0).Shape(), 'cone'),
        (BRepPrimAPI_MakeSphere(12.0).Shape(), 'sphere'),
        (BRepPrimAPI_MakeTorus(20.0, 5.0).Shape(), 'torus'),
    ]
    for shape, expected_kind in shapes:
        kinds = set()
        exp = TopExp_Explorer(shape, TopAbs_FACE)
        while exp.More():
            attrs = occ_face_attrs(topods.Face(exp.Current()))
            kinds.add(attrs['kind'])
            assert attrs.get('bbox') is not None
            exp.Next()
        assert expected_kind in kinds


@pytest.mark.occ
def test_occ_prefilter_faces_for_expected_narrows_large_solid():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    solid = BRepPrimAPI_MakeBox(gp_Pnt(0, 0, 0), 200.0, 100.0, 10.0).Shape()
    for i in range(35):
        x = 10.0 + (i % 7) * 28.0
        y = 10.0 + (i // 7) * 20.0
        hole = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(x, y, -2.0), gp_Dir(0, 0, 1)), 3.0, 14.0).Shape()
        solid = BRepAlgoAPI_Cut(solid, hole).Shape()

    faces = []
    exp = TopExp_Explorer(solid, TopAbs_FACE)
    while exp.More():
        faces.append(topods.Face(exp.Current()))
        exp.Next()
    assert len(faces) > 35

    filtered = prefilter_faces_for_expected(
        faces,
        {'kind': 'plane', 'normal': (0.0, 0.0, 1.0), 'point': (100.0, 50.0, 10.0)},
    )
    assert 1 <= len(filtered) <= 4


@pytest.mark.occ
def test_occ_castle_dice_tower_phase4_exact_parity():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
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

    t0 = time.perf_counter()
    ev_uncached = FeatureEvaluator(part)
    compound, solids = ev_uncached.evaluate(use_cache=False)
    uncached_ms = (time.perf_counter() - t0) * 1000.0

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
    assert not TopExp_Explorer(fb.GetOpenWires(), TopAbs_EDGE).More()
    assert ev_uncached._last_batched_cut_count == 158
    assert ev_uncached._last_batched_feature_count == 173
    print(f'castle_dice_tower Phase 4: uncached={uncached_ms:.1f} ms, cold_cached={cold_ms:.1f} ms')
