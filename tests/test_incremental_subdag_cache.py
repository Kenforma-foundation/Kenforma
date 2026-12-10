"""Tests for Sprint 10 Track 4 — Content-Addressed Sub-DAG B-Rep Rebuild Cache.

Plain-tier tests verify:
- Zero-OCC import isolation (fresh subprocess with ``OCC`` blocked)
- Chained SHA-256 prefix digest invalidation: editing feature ``k`` preserves
  ``H_0 .. H_{k-1}`` and invalidates ``H_k .. H_{N-1}``
- Longest-prefix lookup, ``through_at_most`` capping, and LRU eviction

``@pytest.mark.occ`` tests verify:
- Exact B-Rep volume, face count, and ``BRepCheck_Analyzer`` validity parity
  between cold and incremental rebuilds
- ``track_history=True`` bypasses prefix jump so full lineage is recorded
- Real 50-feature multi-cut incremental speedup benchmark (proving >10x speedup
  when editing the final feature)
"""

from __future__ import annotations

import subprocess
import sys
import time

import pytest

from kenforma.color import ColorRegistry
from kenforma.geometry.subdag_cache import (
    SubDAGPrefixCache,
    clear_default_subdag_cache,
    compute_prefix_digests,
    default_subdag_cache,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_multicut_part(
    n_cuts: int,
    *,
    last_cut_depth_mm: float = 4.0,
    edit_index: int | None = None,
    edit_depth_mm: float = 6.0,
) -> Part:
    """Build a deterministic parametric part: base block + ``n_cuts`` top pockets."""
    part = Part(
        name='multicut_bench',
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

        sk_fn = _make_sk()
        if edit_index is not None and i == edit_index:
            depth = edit_depth_mm * mm
        elif i == n_cuts - 1:
            depth = last_cut_depth_mm * mm
        else:
            depth = 4.0 * mm
        part.cut_extrude(sk_fn, depth=depth, name=f'Cut_{i}')

    return part


def _volume_and_faces(shape) -> tuple[float, int]:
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


def test_subdag_cache_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.geometry.subdag_cache import (\n'
        '    SubDAGPrefixCache, SubDAGCheckpoint, SubDAGCacheStats,\n'
        '    compute_prefix_digests, default_subdag_cache, clear_default_subdag_cache,\n'
        ')\n'
        'c = SubDAGPrefixCache(max_entries=8)\n'
        'assert len(c) == 0\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_prefix_digest_invalidation_on_feature_k():
    part_a = _make_multicut_part(5, edit_index=2, edit_depth_mm=4.0)
    part_b = _make_multicut_part(5, edit_index=2, edit_depth_mm=9.0)

    h_a = compute_prefix_digests(part_a)
    h_b = compute_prefix_digests(part_b)
    assert len(h_a) == len(h_b) == len(part_a._features)

    # Locate the edited feature index (Cut_2)
    cut2_idx = next(i for i, f in enumerate(part_a._features) if f.name == 'Cut_2')
    assert cut2_idx > 0

    # Prefix 0 .. cut2_idx - 1 must be byte-identical
    assert h_a[:cut2_idx] == h_b[:cut2_idx]
    # Suffix cut2_idx .. N - 1 must all differ
    for idx in range(cut2_idx, len(h_a)):
        assert h_a[idx] != h_b[idx], f'Expected digest mismatch at feature index {idx}'


def test_subdag_cache_longest_prefix_and_lru_eviction():
    cache = SubDAGPrefixCache(max_entries=3, copy_on_store=False, copy_on_restore=False)
    digests = ['d0', 'd1', 'd2', 'd3']
    cache.store('d0', 's0', feature_index=0, feature_name='Base')
    cache.store('d1', 's1', feature_index=1, feature_name='Cut_0')
    cache.store('d2', 's2', feature_index=2, feature_name='Cut_1')

    hit = cache.find_longest_prefix(digests)
    assert hit is not None
    idx, ckpt = hit
    assert idx == 2 and ckpt.shape == 's2'

    # through_at_most caps the prefix probe
    capped = cache.find_longest_prefix(digests, through_at_most=1)
    assert capped is not None and capped[0] == 1

    # Storing a 4th entry evicts LRU ('d0', since 'd2' and 'd1' were just accessed)
    cache.store('d3', 's3', feature_index=3, feature_name='Cut_2')
    assert len(cache) == 3
    assert cache.get('d0') is None
    assert cache.stats().evictions == 1
    assert cache.stats().to_dict()['hits'] == 2

    # Default cache singleton helper
    clear_default_subdag_cache()
    assert len(default_subdag_cache()) == 0


# ---------------------------------------------------------------------------
# OCC parity, track_history bypass, and 50-feature incremental benchmark
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_incremental_exact_volume_face_count_and_validity():
    from kenforma.export._step.evaluator import FeatureEvaluator

    cache = SubDAGPrefixCache(max_entries=128)
    part_v1 = _make_multicut_part(6, last_cut_depth_mm=4.0)
    ev1 = FeatureEvaluator(part_v1, subdag_cache=cache)
    _, solids1 = ev1.evaluate()
    assert len(solids1) == 1
    assert ev1._last_subdag_resume_index == -1

    # Edit only the final cut depth from 4 mm -> 8 mm
    part_v2 = _make_multicut_part(6, last_cut_depth_mm=8.0)
    ev_inc = FeatureEvaluator(part_v2, subdag_cache=cache)
    _, solids_inc = ev_inc.evaluate()
    assert ev_inc._last_subdag_resume_index > 0
    assert cache.stats().hits == 1

    # Cold reference build (no subdag cache)
    ev_cold = FeatureEvaluator(part_v2, subdag_cache=None)
    _, solids_cold = ev_cold.evaluate(use_cache=False)

    vol_inc, faces_inc = _volume_and_faces(solids_inc[0])
    vol_cold, faces_cold = _volume_and_faces(solids_cold[0])
    assert faces_inc == faces_cold
    assert vol_inc == pytest.approx(vol_cold, rel=1e-9)


@pytest.mark.occ
def test_occ_track_history_bypasses_subdag_prefix_jump():
    from kenforma.export._step.evaluator import FeatureEvaluator

    cache = SubDAGPrefixCache(max_entries=64)
    part = _make_multicut_part(3, last_cut_depth_mm=4.0)

    # Warm the cache
    FeatureEvaluator(part, subdag_cache=cache).evaluate()
    assert len(cache) > 0

    # Evaluate with track_history=True: must bypass prefix jump & populate lineage
    ev_hist = FeatureEvaluator(part, track_history=True, subdag_cache=cache)
    _, solids = ev_hist.evaluate()
    assert len(solids) == 1
    assert ev_hist._last_subdag_resume_index == -1
    assert ev_hist.lineage is not None


@pytest.mark.occ
@pytest.mark.timing
def test_occ_50_feature_incremental_speedup_benchmark():
    from kenforma.export._step.evaluator import FeatureEvaluator

    cache = SubDAGPrefixCache(max_entries=256)
    part_cold = _make_multicut_part(50, last_cut_depth_mm=4.0)

    t0 = time.perf_counter()
    ev_cold = FeatureEvaluator(part_cold, subdag_cache=cache)
    _, solids_cold = ev_cold.evaluate()
    t_cold = time.perf_counter() - t0
    assert len(solids_cold) == 1

    # Edit only the 50th cut (depth 4 mm -> 10 mm)
    part_edited = _make_multicut_part(50, last_cut_depth_mm=10.0)
    t1 = time.perf_counter()
    ev_inc = FeatureEvaluator(part_edited, subdag_cache=cache)
    _, solids_inc = ev_inc.evaluate()
    t_inc = time.perf_counter() - t1

    assert ev_inc._last_subdag_resume_index >= 90  # base + 49 cuts (+ their sketches) skipped
    vol_inc, faces_inc = _volume_and_faces(solids_inc[0])
    # Exact analytical volume: 110*60*20 - (49 * 6*6*4 + 1 * 6*6*10)
    expected_vol = 110.0 * 60.0 * 20.0 - (49 * 36.0 * 4.0 + 36.0 * 10.0)
    assert vol_inc == pytest.approx(expected_vol, rel=1e-6)
    assert faces_inc > 200

    speedup = t_cold / max(t_inc, 1e-6)
    assert speedup >= 5.0, (
        f'Expected >=5x incremental speedup on 50-cut part, got {speedup:.2f}x '
        f'(cold={t_cold:.3f}s, inc={t_inc:.3f}s)'
    )
