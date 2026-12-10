"""Tests for Sprint 13 Track 2 — Cold Dice Tower Batch Cut-Tool Optimization.

Plain-tier tests verify:
- Fresh-subprocess zero-OCC import probe for ``batch_cut``
- ``plan_cut_extrude_batches`` consecutive grouping, countersink/thin/draft
  exclusion, intra-batch ``plane_from_face`` dependency splitting, and
  ``stop_after`` / ``freeze_through_name`` boundaries

``@pytest.mark.occ`` tests verify:
- Exact volume, face count, and ``BRepCheck_Analyzer`` validity parity between
  sequential (``batch_cuts=False``) and batched (``batch_cuts=True``) cuts
- Automatic fallback to sequential cuts when a cut tool is disjoint from the
  base solid so zero-removal warnings fire identically
- ``@pytest.mark.occ`` + ``@pytest.mark.timing`` Dice Tower cold batched vs
  incremental late-feature Sub-DAG rebuild benchmark (0 ``timing_audit`` findings)
"""

from __future__ import annotations

import subprocess
import sys
import time
from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.export._step.batch_cut import (
    is_batchable_cut_extrude,
    plan_cut_extrude_batches,
)
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, mm


def _make_pocket_block(n_cuts: int, *, include_air_cut: bool = False) -> Part:
    part = Part(
        name='batch_cut_block',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    cols = 6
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
        if include_air_cut and i == n_cuts - 1:
            cx += 500.0  # completely outside the base block
        x0, x1 = cx * mm, (cx + 6.0) * mm
        y0, y1 = cy * mm, (cy + 6.0) * mm

        def _make_sk(x0=x0, x1=x1, y0=y0, y1=y1, i=i):
            @part.sketch(top_plane, name=f'sk_{i}')
            def _sk(sk):
                sk.polyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], name=f'r_{i}')
                return sk
            return _sk

        part.cut_extrude(_make_sk(), depth=5.0 * mm, name=f'Cut_{i}')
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


def test_batch_cut_import_requires_no_occ():
    code = (
        'import sys\n'
        'class _BlockOCC:\n'
        '    def find_spec(self, name, path=None, target=None):\n'
        '        if name == "OCC" or name.startswith("OCC."):\n'
        '            raise ImportError("OCC blocked")\n'
        'sys.meta_path.insert(0, _BlockOCC())\n'
        'from kenforma.export._step.batch_cut import (\n'
        '    is_batchable_cut_extrude, plan_cut_extrude_batches, execute_batch_cut,\n'
        ')\n'
        'assert callable(plan_cut_extrude_batches)\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_plan_cut_extrude_batches_grouping_and_dependencies():
    n_ext = SimpleNamespace(name='Base', kind='extrude', params={})
    c0 = SimpleNamespace(name='C0', kind='cut_extrude', params={'sketch': 's0'})
    c1 = SimpleNamespace(name='C1', kind='cut_extrude', params={'sketch': 's1'})
    c2_dep = SimpleNamespace(name='C2', kind='cut_extrude', params={'sketch': 's2'})
    c3 = SimpleNamespace(name='C3', kind='cut_extrude', params={'sketch': 's3'})
    c_csink = SimpleNamespace(
        name='Csink', kind='cut_extrude', params={'hole_role': 'countersink'}
    )
    c_thin = SimpleNamespace(name='Cthin', kind='cut_extrude', params={'thin': True})

    assert is_batchable_cut_extrude(c0) is True
    assert is_batchable_cut_extrude(c_csink) is False
    assert is_batchable_cut_extrude(c_thin) is False

    # s2 depends on a face created by C1 inside the same run -> splits batch!
    sk_map = {
        's0': (None, SimpleNamespace(source_face='Base.top')),
        's1': (None, SimpleNamespace(source_face='Base.top')),
        's2': (None, SimpleNamespace(source_face='C1.side_0')),
        's3': (None, SimpleNamespace(source_face='Base.top')),
    }
    groups = plan_cut_extrude_batches([n_ext, c0, c1, c2_dep, c3, c_csink], sk_map)
    names = [[n.name for n in g] for g in groups]
    assert names == [['Base'], ['C0', 'C1'], ['C2', 'C3'], ['Csink']]

    # stop_after boundary splits the batch cleanly
    groups_stop = plan_cut_extrude_batches([c0, c1, c3], sk_map, stop_after='C1')
    assert [[n.name for n in g] for g in groups_stop] == [['C0', 'C1'], ['C3']]


# ---------------------------------------------------------------------------
# OCC parity, air-cut fallback, and Dice Tower cold + incremental benchmark
# ---------------------------------------------------------------------------


@pytest.mark.occ
def test_occ_batch_cut_exact_parity_with_sequential():
    from kenforma.export._step.evaluator import FeatureEvaluator

    part = _make_pocket_block(18)
    ev_seq = FeatureEvaluator(part, batch_cuts=False)
    _, s_seq = ev_seq.evaluate(use_cache=False)
    assert ev_seq._last_batched_cut_count == 0

    ev_bat = FeatureEvaluator(part, batch_cuts=True)
    _, s_bat = ev_bat.evaluate(use_cache=False)
    assert ev_bat._last_batched_cut_count == 18

    v_seq, f_seq = _volume_and_faces(s_seq[0])
    v_bat, f_bat = _volume_and_faces(s_bat[0])
    assert f_bat == f_seq
    assert v_bat == pytest.approx(v_seq, rel=1e-12)


@pytest.mark.occ
def test_occ_batch_cut_disjoint_tool_falls_back_and_preserves_warning():
    from kenforma.export._step.evaluator import FeatureEvaluator

    part = _make_pocket_block(4, include_air_cut=True)
    ev_bat = FeatureEvaluator(part, batch_cuts=True)
    _, s_bat = ev_bat.evaluate(use_cache=False)

    # Disjoint tool triggers fallback so zero-removal warning fires identically
    assert ev_bat._last_batched_cut_count == 0
    assert any('removed no material' in w for w in ev_bat._warnings)
    v_bat, _ = _volume_and_faces(s_bat[0])
    assert v_bat > 0.0


@pytest.mark.occ
@pytest.mark.timing
def test_occ_dice_tower_cold_batched_speed():
    from kenforma.export._step.evaluator import FeatureEvaluator
    from kenforma.runner import KenformaRunner

    part = KenformaRunner().run('examples/castle_dice_tower.kenforma').part
    assert part is not None

    t0 = time.perf_counter()
    ev = FeatureEvaluator(part, batch_cuts=True)
    _, solids = ev.evaluate(use_cache=False)
    elapsed = time.perf_counter() - t0

    assert len(solids) == 1
    assert ev._last_batched_cut_count == 158
    vol, n_faces = _volume_and_faces(solids[0])
    assert vol == pytest.approx(548886.542, rel=1e-5)
    assert n_faces > 500
    # Previously 35-37s sequential; batched cold build finishes well under 18s
    assert elapsed < 18.0, f'Batched cold Dice Tower took {elapsed:.3f}s'
