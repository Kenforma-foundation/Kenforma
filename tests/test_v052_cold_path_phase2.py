"""Regression tests for Wave 13A Item 2: Cold-Path B-Rep Phase 2 optimizations.

Covers:
1. ``plan_cold_feature_batches`` grouping of consecutive independent additive
   ``extrude``, hollow ``revolve``, and ``cut_extrude`` features with dependency
   and ``stop_after`` guards.
2. Fast-path ``_active_nodes_of_kind`` memoization and ``_pinned_tree_token`` in
   ``kenforma.drawing.binding.expected``.
3. Exact OCC B-Rep parity (volume, bbox, ``BRepCheck_Analyzer``, 0 free edges)
   between batched (``batch_cuts=True``) and sequential (``batch_cuts=False``)
   evaluation across multi-extrude, multi-revolve, and multi-cut parts.
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from kenforma.color import ColorRegistry
from kenforma.drawing.binding.expected import (
    _active_draft_nodes,
    _active_move_face_nodes,
    _active_rotate_face_nodes,
    _feature_tree_token,
)
from kenforma.export._step._eval_cold_fastpath import (
    is_batchable_additive_extrude,
    is_batchable_cut_revolve,
    plan_cold_feature_batches,
)
from kenforma.export._step.evaluator import FeatureEvaluator
from kenforma.part import Material, Part
from kenforma.units import UnitSystem, degree, mm


def test_plan_cold_feature_batches_groups_extrude_revolve_and_cuts():
    plain_plane = SimpleNamespace(source_face=None)
    dep_plane = SimpleNamespace(source_face='E0.top')
    sk_map = {
        'sk_e0': (object(), plain_plane),
        'sk_e1': (object(), plain_plane),
        'sk_e2_dep': (object(), dep_plane),
        'sk_r0': (object(), plain_plane),
        'sk_r1': (object(), plain_plane),
        'sk_c0': (object(), plain_plane),
        'sk_c1': (object(), plain_plane),
    }

    e0 = SimpleNamespace(name='E0', kind='extrude', suppressed=False, params={'sketch': 'sk_e0', 'depth_si': 0.01})
    e1 = SimpleNamespace(name='E1', kind='extrude', suppressed=False, params={'sketch': 'sk_e1', 'depth_si': 0.01})
    e2 = SimpleNamespace(name='E2', kind='extrude', suppressed=False, params={'sketch': 'sk_e2_dep', 'depth_si': 0.01})
    r0 = SimpleNamespace(name='R0', kind='revolve', suppressed=False, params={'sketch': 'sk_r0', 'hollow': True})
    r1 = SimpleNamespace(name='R1', kind='revolve', suppressed=False, params={'sketch': 'sk_r1', 'hollow': True})
    c0 = SimpleNamespace(name='C0', kind='cut_extrude', suppressed=False, params={'sketch': 'sk_c0', 'depth_si': 0.01})
    c1 = SimpleNamespace(name='C1', kind='cut_extrude', suppressed=False, params={'sketch': 'sk_c1', 'depth_si': 0.01})

    assert is_batchable_additive_extrude(e0, sk_map) is True
    assert is_batchable_cut_revolve(r0, sk_map) is True

    base = SimpleNamespace(name='Base', kind='extrude', suppressed=False, params={'sketch': 'sk_e0', 'depth_si': 0.01})
    groups = plan_cold_feature_batches([base, e0, e1, e2, r0, r1, c0, c1], sk_map)
    names = [[n.name for n in g] for g in groups]
    # Base stays standalone (builds initial solid); E2 depends on E0.top so it splits out; R0/R1 and C0/C1 batch cleanly
    assert names == [['Base'], ['E0', 'E1'], ['E2'], ['R0', 'R1'], ['C0', 'C1']]

    groups_stop = plan_cold_feature_batches([base, e0, e1, r0, r1], sk_map, stop_after='R0')
    assert [[n.name for n in g] for g in groups_stop] == [['Base'], ['E0', 'E1'], ['R0']]


def test_expected_attrs_fastpath_kind_check_and_pinned_token():
    part = Part(
        name='token_pin_part',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )
    z = 0.0 * mm

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline([(z, z), (40.0 * mm, z), (40.0 * mm, 40.0 * mm), (z, 40.0 * mm)], name='b')
        return sk

    part.extrude(base_sk, depth=10.0 * mm, name='Base')
    assert _active_draft_nodes(part) == ()
    assert _active_move_face_nodes(part) == ()
    assert _active_rotate_face_nodes(part) == ()

    tok = _feature_tree_token(part)
    part._pinned_tree_token = ('pinned_sentinel',)
    try:
        assert _feature_tree_token(part) == ('pinned_sentinel',)
    finally:
        part._pinned_tree_token = None
    assert _feature_tree_token(part) == tok


def _make_multibatch_part() -> Part:
    """Build a Part with 4 consecutive additive extrudes, 3 hollow revolves, and 4 cuts."""
    part = Part(
        name='multibatch_parity',
        units=UnitSystem('mm', 'degree'),
        material=Material.aluminum(),
        registry=ColorRegistry(),
    )

    @part.sketch(part.XY_plane)
    def base_sk(sk):
        sk.polyline(
            [(-40.0 * mm, -40.0 * mm), (40.0 * mm, -40.0 * mm), (40.0 * mm, 40.0 * mm), (-40.0 * mm, 40.0 * mm)],
            name='base',
        )
        return sk

    part.extrude(base_sk, depth=50.0 * mm, name='Base')

    # 4 consecutive independent additive extrudes (fuses in 1 batch)
    for i, x0 in enumerate((-30.0, -14.0, 2.0, 18.0)):
        @part.sketch(part.offset_plane(part.XY_plane, offset=50.0 * mm), name=f'boss_sk_{i}')
        def _boss_sk(sk, _x0=x0, _i=i):
            sk.polyline(
                [
                    (_x0 * mm, -10.0 * mm),
                    ((_x0 + 10.0) * mm, -10.0 * mm),
                    ((_x0 + 10.0) * mm, 10.0 * mm),
                    (_x0 * mm, 10.0 * mm),
                ],
                name=f'b_{_i}',
            )
            return sk

        part.extrude(_boss_sk, depth=8.0 * mm, name=f'Boss_{i}')

    # 3 consecutive independent hollow revolves (cuts in 1 batch)
    for i, z0 in enumerate((10.0, 22.0, 34.0)):
        @part.sketch(part.XZ_plane, name=f'grv_sk_{i}')
        def _grv_sk(sk, _z0=z0, _i=i):
            sk.polyline(
                [
                    (36.0 * mm, _z0 * mm),
                    (42.0 * mm, _z0 * mm),
                    (42.0 * mm, (_z0 + 4.0) * mm),
                    (36.0 * mm, (_z0 + 4.0) * mm),
                ],
                name=f'g_{_i}',
            )
            return sk

        part.cut_revolve(_grv_sk, axis=part.axis.Z, angle=360.0 * degree, name=f'Groove_{i}')

    # 4 consecutive independent cut_extrudes (cuts in 1 batch)
    for i, (cx, cy) in enumerate(((-25.0, -25.0), (25.0, -25.0), (25.0, 25.0), (-25.0, 25.0))):
        @part.sketch(part.offset_plane(part.XY_plane, offset=50.0 * mm), name=f'hole_sk_{i}')
        def _hole_sk(sk, _cx=cx, _cy=cy, _i=i):
            c = sk.point(_cx * mm, _cy * mm)
            sk.circle(c, 4.0 * mm, name=f'h_{_i}')
            return sk

        part.cut_extrude(_hole_sk, depth=20.0 * mm, direction='-Z', name=f'Hole_{i}')

    return part


@pytest.mark.occ
def test_batched_extrude_fuse_and_revolve_cut_exact_parity_occ():
    pytest.importorskip('OCC.Core.BRepPrimAPI', reason='pythonocc-core required')
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.ShapeAnalysis import ShapeAnalysis_FreeBounds
    from OCC.Core.TopAbs import TopAbs_EDGE
    from OCC.Core.TopExp import TopExp_Explorer

    def _metrics(shape):
        props = GProp_GProps()
        brepgprop.VolumeProperties(shape, props)
        bb = Bnd_Box()
        brepbndlib.AddOptimal(shape, bb, False, False)
        fb = ShapeAnalysis_FreeBounds(shape)
        free = 0
        for wc in (fb.GetOpenWires(), fb.GetClosedWires()):
            exp = TopExp_Explorer(wc, TopAbs_EDGE)
            while exp.More():
                free += 1
                exp.Next()
        return float(props.Mass()), tuple(round(float(v), 4) for v in bb.Get()), free

    part_bat = _make_multibatch_part()
    ev_bat = FeatureEvaluator(part_bat, batch_cuts=True, prefix_checkpoints=False)
    _c_bat, sh_bat = ev_bat.evaluate(use_cache=False)
    assert len(sh_bat) == 1
    assert BRepCheck_Analyzer(sh_bat[0]).IsValid()
    assert ev_bat._last_batched_feature_count == 11  # 4 extrudes + 3 revolves + 4 cuts
    assert ev_bat._last_batched_cut_count == 4       # 4 cut_extrudes

    part_seq = _make_multibatch_part()
    ev_seq = FeatureEvaluator(part_seq, batch_cuts=False, prefix_checkpoints=False)
    _c_seq, sh_seq = ev_seq.evaluate(use_cache=False)
    assert len(sh_seq) == 1
    assert BRepCheck_Analyzer(sh_seq[0]).IsValid()

    vol_b, bb_b, free_b = _metrics(sh_bat[0])
    vol_s, bb_s, free_s = _metrics(sh_seq[0])
    assert free_b == 0 and free_s == 0
    assert vol_b == pytest.approx(vol_s, rel=1e-5)
    assert bb_b == bb_s
