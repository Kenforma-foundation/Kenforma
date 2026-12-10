"""
tests/test_gpu_first_paint_lod.py
=================================
Item 33: 10k first-paint emit.

The orbit 4 px / PVS cut does not cheapen a *fitted* 10k first
paint — that skip is a camera-inside-the-scene walk, not a load.
This file pins the replacement: N ≥ 10 000 turns ``uLodCut`` on
and keeps ≤ 1 000 largest-on-screen instances. Smaller first loads
stay the shipping emit. The 4 px / grid-8 constants are not
retuned. Cloud-tier: no card, no paint. Item 33 stays open.
"""

from __future__ import annotations

import functools
import time
import types

import numpy as np
import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    TraverseProfile,
    lod_cut_enabled,
    scene_distance,
    set_lod_cut,
)
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_1M_INSTANCES,
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    apply_live_budget,
    assembly_instance_count,
    cut_skip_for_first_paint,
    first_paint_lod_wanted,
    live_count_from_ids,
)
from kenforma.gpu.lod_cut_texture import cut_skip_for_view, unpack_lod_cut
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View, host_gate
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.viewport import KenformaGLViewport


@pytest.fixture
def restore_lod():
    previous = set_lod_cut(False)
    yield
    set_lod_cut(previous)


@functools.lru_cache(maxsize=1)
def _TEN_K_NODES():
    return _cube_grid(10_000)


def _cube_grid(n, pitch=0.35, half=0.05):
    side = max(1, int(round(n ** (1 / 3))))
    parts = []
    for k in range(n):
        i, j, m = k % side, (k // side) % side, k // (side * side)
        c = ((i - side / 2) * pitch,
             (j - side / 2) * pitch,
             (m - side / 2) * pitch)
        parts.append((k, AABB(min=[c[a] - half for a in range(3)],
                              max=[c[a] + half for a in range(3)])))
    return BVHBuilder().build(parts)


def _fit_view(nodes, width=1854, height=1131):
    bb = nodes[0].bbox
    cam = OrbitCamera()
    cam.fit(bb.min, bb.max, margin=2.0, min_distance=0.05)
    pos = tuple(float(c) for c in cam.position())
    tgt = tuple(float(c) for c in cam.target)
    return View(pos, tgt, float(cam.fov), int(width), int(height)), cam


def _assembly(n, part=object()):
    insts = [types.SimpleNamespace(part=part) for _ in range(n)]
    return types.SimpleNamespace(instances=insts, name=f'grid-{n}')


class TestTheConstantsAreTheCardNumberOfRecord:
    def test_the_gate_is_the_item_33_count(self):
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000

    def test_the_budget_is_the_1k_that_painted(self):
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000

    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8


class TestTheGateIsInstanceCount:
    def test_one_thousand_stays_off(self):
        assert first_paint_lod_wanted(1_000) is False
        assert first_paint_lod_wanted(9_999) is False

    def test_ten_thousand_turns_on(self):
        assert first_paint_lod_wanted(10_000) is True
        assert first_paint_lod_wanted(10_001) is True

    def test_one_million_is_above_the_gate(self):
        assert FIRST_PAINT_1M_INSTANCES == 1_000_000
        assert first_paint_lod_wanted(FIRST_PAINT_1M_INSTANCES) is True
        assert FIRST_PAINT_1M_INSTANCES > FIRST_PAINT_LOD_MIN_INSTANCES

    def test_empty_parts_do_not_count(self):
        insts = [types.SimpleNamespace(part=None) for _ in range(10_000)]
        assert assembly_instance_count(
            types.SimpleNamespace(instances=insts)) == 0
        filled = _assembly(10_000)
        assert assembly_instance_count(filled) == 10_000


class TestLiveBudgetKeepsTheLargest:
    def test_already_under_the_cap_is_unchanged(self):
        nodes = _cube_grid(8)
        view, _cam = _fit_view(nodes)
        skipped = [False] * 8
        out = apply_live_budget(nodes, view, skipped, max_live=8)
        assert out == skipped

    def test_the_smallest_on_screen_are_dropped(self):
        # Two leaves: a large one at the origin, a tiny one far +X.
        parts = [
            (0, AABB(min=[-1, -1, -1], max=[1, 1, 1])),
            (1, AABB(min=[80, -0.001, -0.001],
                     max=[80.002, 0.001, 0.001])),
        ]
        nodes = BVHBuilder().build(parts)
        view = View((0.0, 0.0, 6.0), (0.0, 0.0, 0.0), 45.0, 1854, 1131)
        out = apply_live_budget(nodes, view, [False, False], max_live=1)
        assert out[0] is False
        assert out[1] is True

    def test_max_live_negative_is_refused(self):
        nodes = _cube_grid(4)
        view, _cam = _fit_view(nodes)
        with pytest.raises(ValueError, match='max_live'):
            apply_live_budget(nodes, view, [False] * 4, max_live=-1)


class TestTenThousandFitKeepsOneThousandAtAnyResolution:
    """The pre-flight lie the 4 px floor would tell: at 58×35 every
    10k bracket is ~1 px, so a pixel gate empties the probe. Ranking
    keeps the same 1 000 at probe size and at the target.
    """

    @pytest.fixture
    def nodes(self):
        return _TEN_K_NODES()

    def test_shipping_4px_does_not_cheapen_the_fit(self, nodes):
        view, _cam = _fit_view(nodes, 1854, 1131)
        gate = host_gate(nodes, view)
        live = gate.n_instances - gate.n_skipped
        # Fitted 10k: PVS drops a handful, the 4 px floor drops none.
        # If this is ever ~1 000, the orbit cut became the first-paint
        # tool and this slice is the wrong shape.
        assert live > 8_000
        assert gate.n_px == 0

    def test_the_budget_caps_live_at_one_thousand(self, nodes):
        view, _cam = _fit_view(nodes, 1854, 1131)
        cut, skip, report = cut_skip_for_first_paint(nodes, view)
        assert report.used is True
        assert report.n_instances == 10_000
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert sum(1 for s in skip if not s) == FIRST_PAINT_LOD_MAX_LIVE
        assert len(cut) == len(nodes)

    def test_probe_and_target_keep_the_same_instances(self, nodes):
        hi, _ = _fit_view(nodes, 1854, 1131)
        lo, _ = _fit_view(nodes, 58, 35)
        _c0, skip_hi, r_hi = cut_skip_for_first_paint(nodes, hi)
        _c1, skip_lo, r_lo = cut_skip_for_first_paint(nodes, lo)
        assert r_hi.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert r_lo.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert skip_hi == skip_lo
        # And the 4 px floor at the probe *would* empty the scene.
        emptied = host_gate(nodes, lo)
        assert emptied.n_skipped == 10_000


class TestSmallSceneIsTheShippingCut:
    def test_eight_instances_match_cut_skip_for_view(self):
        nodes = _cube_grid(8)
        view, _cam = _fit_view(nodes)
        a_cut, a_skip, report = cut_skip_for_first_paint(nodes, view)
        b_cut, b_skip, _gate = cut_skip_for_view(nodes, view)
        assert report.used is False
        assert a_cut == b_cut
        assert a_skip == b_skip


class TestViewportFirstLoadGate:
    def test_one_thousand_first_load_stays_off(self, restore_lod):
        assembly = _assembly(1_000)
        stub = types.SimpleNamespace(_compiler=GlslSdfCompiler())
        assert KenformaGLViewport._first_paint_lod_wanted(
            stub, assembly) is False
        assert lod_cut_enabled() is False

    def test_ten_thousand_first_load_wants_the_cut(self, restore_lod):
        assembly = _assembly(10_000)
        stub = types.SimpleNamespace(_compiler=GlslSdfCompiler())
        assert KenformaGLViewport._first_paint_lod_wanted(
            stub, assembly) is True

    def test_pack_uses_the_first_paint_helper(self):
        src = __import__('inspect').getsource(
            KenformaGLViewport._lod_cut_pack)
        # Orbit reuses by view key; a refill still goes through
        # cut_skip_for_first_paint inside that helper.
        assert 'cut_skip_for_orbit' in src
        from kenforma.gpu.orbit_select import cut_skip_for_orbit as impl
        body = __import__('inspect').getsource(impl)
        assert 'cut_skip_for_first_paint' in body

    def test_ten_thousand_pack_keeps_one_thousand(self, restore_lod):
        nodes = _cube_grid(10_000)
        view, cam = _fit_view(nodes)
        set_lod_cut(True)
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=cam,
            framebuffer_size=lambda: (view.width, view.height),
        )
        packed = KenformaGLViewport._lod_cut_pack(stub)
        assert packed is not None
        rows, _cut, skip, _stamp = packed
        assert live_count_from_ids(10_000, stub._lod_live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert int(np.asarray(skip).reshape(-1).size) == 0
        cache = getattr(stub, '_orbit_fill_cache', None)
        compact = getattr(cache, 'compact', None) if cache is not None else None
        if compact is not None and compact.used:
            _decoded, dead = unpack_lod_cut(rows, compact.n_compact)
            assert not any(dead)
        else:
            _decoded, dead = unpack_lod_cut(rows, len(nodes))
            assert any(dead)

    def test_default_compile_assembly_still_has_no_ulodcut(self, restore_lod):
        # Character-identical shipping emit is the /50 contract.
        # A 10k *viewport* load flips the flag; compile_assembly
        # itself does not call set_lod_cut. Large-N emit is
        # lod_cut_wanted in the emitter, not this method.
        from kenforma.ui.gl import compiler as gl_compiler
        previous = gl_compiler.set_dispatch('shape')
        try:
            src = __import__('inspect').getsource(
                GlslSdfCompiler.compile_assembly)
            assert 'set_lod_cut' not in src
            assert 'first_paint_lod' not in src
        finally:
            gl_compiler.set_dispatch(previous)
        assert lod_cut_enabled() is False


class TestTenThousandWalkUnderTheBudget:
    """CPU walk of a fitted 10k grid. Not a frame time.

    Interior vis/q is the wrong proxy: the budget keeps the
    camera-facing 1 000, so a query in the grid centre walks *more*
    to find a live leaf. First-paint rays start at the camera.
    The honest number is live instance count (1 000 — the card
    count that has painted) versus the orbit 4 px fit (thousands
    still live). Item 33 stays open.
    """

    def test_budget_skips_are_honoured_and_prints_the_number(self):
        nodes = _TEN_K_NODES()
        view, _cam = _fit_view(nodes)
        _cut, skip, report = cut_skip_for_first_paint(nodes, view)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        live = {i for i, s in enumerate(skip) if not s}
        assert len(live) == FIRST_PAINT_LOD_MAX_LIVE

        leaves = {n.part_idx: n for n in nodes if n.part_idx >= 0}

        def leaf_sdf(idx, p):
            return leaves[idx].bbox.distance_to(p)

        cam = list(view.cam_pos)
        tgt = list(view.cam_target)
        points = [
            [cam[a] + t * (tgt[a] - cam[a]) for a in range(3)]
            for t in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]
        gated = TraverseProfile()
        t0 = time.perf_counter()
        for p in points:
            scene_distance(nodes, leaf_sdf, p, near_first=True,
                           profile=gated, skipped=skip)
        gate_ms = (time.perf_counter() - t0) * 1e3
        assert set(gated.leaf_ids) <= live
        four = host_gate(nodes, view)
        four_live = four.n_instances - four.n_skipped
        print(
            f'\n10k fit-camera first-paint skip (not a paint; '
            f'item 33 stays open): live '
            f'{report.n_live}/{report.n_instances} '
            f'(pvs {report.n_pvs}, budget {report.n_budget}); '
            f'orbit 4 px/PVS would leave {four_live} live; '
            f'along-view walk {gate_ms:.3f} ms / '
            f'{gated.visits / len(points):.1f} vis/q, '
            f'leaves only in the live set '
            f'({len(set(gated.leaf_ids))} distinct)',
            flush=True,
        )
