"""Tests for Sprint 11 Track 1 — Parallel OCC Eval + Default-On Sub-DAG Cache.

Covers:
- Fresh-subprocess zero-OCC import probe for ``parallel_eval`` and ``semantic_graph``
- Deterministic ordering, sequential fallback (``max_workers <= 1``), and error
  propagation in ``evaluate_shapes_parallel``
- ``@pytest.mark.occ`` parity between sequential and parallel pattern builds
- ``to_semantic_graph(with_occ=True)`` & ``verify_part_brep`` default-on
  ``default_subdag_cache()`` incremental hit + ``track_history=True`` bypass
- ``@pytest.mark.occ`` + ``@pytest.mark.timing`` 100-feature incremental rebuild
  benchmark measuring cold vs late-feature edit speedup
"""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step.parallel_eval import (
    ParallelEvalResult,
    evaluate_shapes_parallel,
    evaluate_shapes_parallel_with_stats,
)
from kenforma.geometry.semantic_graph import to_semantic_graph, verify_part_brep
from kenforma.geometry.subdag_cache import SubDAGPrefixCache, clear_default_subdag_cache
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_grid_cut_part(n_cuts: int, *, last_depth_mm: float = 4.0) -> Part:
    """Build a base block with ``n_cuts`` top pockets (2*n_cuts + 2 features)."""
    part = Part(
        name='grid_cut_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    cols = 10
    rows = max(1, (n_cuts + cols - 1) // cols)
    w = (cols * 10.0 + 10.0) * mm
    d = (rows * 10.0 + 10.0) * mm
    h = 20.0 * mm
    z0 = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z0, z0), (w, z0), (w, d), (z0, d)], name='base_outline')
        return sk

    part.extrude(base_sk, depth=h, name='Base')
    top_plane = part.offset_plane(part.XY_plane, h)

    for i in range(n_cuts):
        cx = (i % cols) * 10.0 + 6.0
        cy = (i // cols) * 10.0 + 6.0
        x0, x1 = cx * mm, (cx + 6.0) * mm
        y0, y1 = cy * mm, (cy + 6.0) * mm

        def _make_sk(x0=x0, x1=x1, y0=y0, y1=y1, i=i):
            @part.sketch(top_plane, name=f'cut_sk_{i}')
            def _sk(sk):
                sk.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], name=f'rect_{i}')
                return sk
            return _sk

        depth = (last_depth_mm if i == n_cuts - 1 else 4.0) * mm
        part.cut_extrude(_make_sk(), depth=depth, name=f'Cut_{i}')
    return part


def _shape_volume_and_faces(shape) -> tuple[float, int]:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer

    assert shape is not None and not shape.IsNull()
    assert BRepCheck_Analyzer(shape).IsValid()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    n_faces = 0
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        n_faces += 1
        exp.Next()
    return float(props.Mass()), n_faces


# ---------------------------------------------------------------------------
# Plain-tier tests
# ---------------------------------------------------------------------------


def test_parallel_eval_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.export._step.parallel_eval import (\n'
        '    evaluate_shapes_parallel, evaluate_shapes_parallel_with_stats,\n'
        '    build_pattern_instances_parallel, fuse_shapes_deterministic,\n'
        ')\n'
        'from kenforma.geometry.semantic_graph import to_semantic_graph, verify_part_brep\n'
        'assert evaluate_shapes_parallel([lambda: 1, lambda: 2], max_workers=2) == [1, 2]\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_evaluate_shapes_parallel_ordering_and_sequential_fallback():
    assert evaluate_shapes_parallel([]) == []

    # Sequential fallback when max_workers <= 1
    tasks = [lambda i=i: i * i for i in range(16)]
    seq = evaluate_shapes_parallel_with_stats(tasks, max_workers=1)
    assert isinstance(seq, ParallelEvalResult)
    assert seq.mode == 'sequential'
    assert seq.workers_used == 1
    assert list(seq.shapes) == [i * i for i in range(16)]

    # Parallel execution preserves exact deterministic index ordering
    par = evaluate_shapes_parallel_with_stats(tasks, max_workers=4)
    assert par.mode == 'parallel'
    assert par.workers_used == 4
    assert par.shapes == seq.shapes
    assert par.to_dict()['n_shapes'] == 16

    # Worker exceptions propagate cleanly
    def _boom():
        raise ValueError('bad_task')

    with pytest.raises(ValueError, match='bad_task'):
        evaluate_shapes_parallel([lambda: 1, _boom, lambda: 3], max_workers=2)


# ---------------------------------------------------------------------------
# OCC parity, semantic_graph default sub-DAG cache, and 100-feature benchmark
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_parallel_vs_sequential_shape_parity():
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from kenforma.export._step.parallel_eval import (
        build_pattern_instances_parallel,
        fuse_shapes_deterministic,
    )

    base_box = BRepPrimAPI_MakeBox(10.0, 10.0, 10.0).Shape()
    # Overlapping chain of 12 boxes along X so they fuse into one watertight bar
    offsets = [(i * 8.0, 0.0, 0.0) for i in range(12)]

    seq_shapes = build_pattern_instances_parallel(base_box, offsets, max_workers=1)
    par_shapes = build_pattern_instances_parallel(base_box, offsets, max_workers=4)
    assert len(seq_shapes) == len(par_shapes) == 12

    fused_seq = fuse_shapes_deterministic(seq_shapes)
    fused_par = fuse_shapes_deterministic(par_shapes)
    v_seq, f_seq = _shape_volume_and_faces(fused_seq)
    v_par, f_par = _shape_volume_and_faces(fused_par)

    assert f_par == f_seq
    assert v_par == pytest.approx(v_seq, rel=1e-9)
    # 12 boxes of 10x10x10 shifted by 8 mm -> length 11*8 + 10 = 98 mm -> vol = 9800 mm^3
    assert v_par == pytest.approx(9800.0, rel=1e-6)


@pytest.mark.occ
def test_occ_semantic_graph_uses_default_subdag_cache():
    clear_default_subdag_cache()
    p1 = _make_grid_cut_part(5, last_depth_mm=4.0)
    g1 = to_semantic_graph(p1, with_occ=True)
    b1 = g1['geometry']['brep_invariants']
    assert b1['ok'] is True
    assert b1['subdag_resumed_at'] == -1

    # Edit only the final cut -> default_subdag_cache hits automatically!
    p2 = _make_grid_cut_part(5, last_depth_mm=9.0)
    g2 = to_semantic_graph(p2, with_occ=True)
    b2 = g2['geometry']['brep_invariants']
    assert b2['ok'] is True
    assert b2['subdag_resumed_at'] > 0
    assert b2['volume_mm3'] == pytest.approx(b1['volume_mm3'] - 36.0 * 5.0, rel=1e-6)

    # track_history=True bypasses prefix jump cleanly
    b_hist = verify_part_brep(p2, track_history=True)
    assert b_hist['ok'] is True
    assert b_hist['subdag_resumed_at'] == -1
    clear_default_subdag_cache()


@pytest.mark.occ
@pytest.mark.timing
def test_occ_100_feature_incremental_rebuild_benchmark():
    from kenforma.export._step.evaluator import FeatureEvaluator

    cache = SubDAGPrefixCache(max_entries=512)
    # 100 cuts + base + sketches = 202 feature nodes
    p_cold = _make_grid_cut_part(100, last_depth_mm=4.0)
    t0 = time.perf_counter()
    ev_cold = FeatureEvaluator(p_cold, subdag_cache=cache)
    _, solids_cold = ev_cold.evaluate()
    t_cold = time.perf_counter() - t0
    assert len(solids_cold) == 1

    # Edit only the 100th cut (4 mm -> 10 mm)
    p_edit = _make_grid_cut_part(100, last_depth_mm=10.0)
    t1 = time.perf_counter()
    ev_inc = FeatureEvaluator(p_edit, subdag_cache=cache)
    _, solids_inc = ev_inc.evaluate()
    t_inc = time.perf_counter() - t1

    assert ev_inc._last_subdag_resume_index >= 190
    vol_inc, n_faces = _shape_volume_and_faces(solids_inc[0])
    # 110 * 110 * 20 - (99 * 36 * 4 + 36 * 10)
    expected_vol = 110.0 * 110.0 * 20.0 - (99 * 36.0 * 4.0 + 36.0 * 10.0)
    assert vol_inc == pytest.approx(expected_vol, rel=1e-6)
    assert n_faces > 400

    speedup = t_cold / max(t_inc, 1e-6)
    assert speedup >= 5.0, (
        f'Expected >=5x incremental speedup on 100-cut part, got {speedup:.2f}x '
        f'(cold={t_cold:.3f}s, inc={t_inc:.3f}s)'
    )
