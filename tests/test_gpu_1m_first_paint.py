"""
tests/test_gpu_1m_first_paint.py
================================
N ≥ 1M first-paint: tiled BVH (#603) + the #545 live budget.

#545 turns ``uLodCut`` on for a first load of N ≥ 10 000 and keeps
≤ 1 000 largest-on-screen. #603 tiles the node table past 262 144
nodes so 1M instances (1 999 999 nodes, eight layers) can be packed.
This file pins the two together on the host path.

Cloud-tier: no card, no paint, no invented 1M laptop fps. Small-scene
emit stays ``sampler2D``. The 4 px / grid-8 constants are not retuned.
"""

from __future__ import annotations

import functools
import types

import pytest

from kenforma.bvh import lod_cut_enabled, set_lod_cut
from kenforma.gpu import bvh_texture as bt
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_1M_INSTANCES,
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    apply_live_budget,
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
    first_paint_lod_wanted,
)
from kenforma.gpu.lod_cut_texture import (
    lod_cut_fetch_glsl,
    pack_lod_cut,
    unpack_lod_cut,
)
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.viewport import KenformaGLViewport


@pytest.fixture
def restore_lod():
    previous = set_lod_cut(False)
    yield
    set_lod_cut(previous)


@functools.lru_cache(maxsize=1)
def _TEN_K_GRID():
    return first_paint_grid_nodes(10_000)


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


class TestThe1mRungUsesThe545Gate:
    def test_one_million_is_above_the_10k_gate(self):
        assert FIRST_PAINT_1M_INSTANCES == 1_000_000
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000
        assert first_paint_lod_wanted(FIRST_PAINT_1M_INSTANCES) is True

    def test_a_million_instances_need_eight_tiled_layers(self):
        n = 2 * FIRST_PAINT_1M_INSTANCES - 1
        assert n == 1_999_999
        assert bt.needs_tiles(n) is True
        assert bt.tile_count(n) == 8
        assert n < bt.MAX_TILED_NODES

    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8


class TestSmallEmitIsUnchanged:
    def test_default_bvh_fetch_is_still_sampler2d(self):
        src = bt.node_fetch_glsl()
        assert 'uniform sampler2D uBvhNodes;' in src
        assert 'sampler2DArray' not in src

    def test_default_lod_fetch_is_still_sampler2d(self):
        src = lod_cut_fetch_glsl()
        assert 'uniform sampler2D uLodCut;' in src
        assert 'sampler2DArray' not in src

    def test_eight_instances_do_not_use_the_budget(self):
        nodes = first_paint_grid_nodes(8)
        view, _cam = _fit_view(nodes)
        _cut, skip, report = cut_skip_for_first_paint(nodes, view)
        assert report.used is False
        assert report.n_budget == 0
        assert report.n_live <= 8
        assert sum(1 for s in skip if not s) == report.n_live


class TestTiledEmitAtOneMillion:
    def test_a_million_instances_emit_sampler2darray(self):
        src = bt.node_fetch_glsl(n_nodes=2 * FIRST_PAINT_1M_INSTANCES - 1)
        assert 'uniform sampler2DArray uBvhNodes;' in src
        assert 'const int _BVH_TILES = 8;' in src
        assert 'vec4 _bvhMin(int node)' in src

    def test_lod_cut_tiles_with_the_same_layer_count(self):
        src = lod_cut_fetch_glsl(n_nodes=2 * FIRST_PAINT_1M_INSTANCES - 1)
        assert 'uniform sampler2DArray uLodCut;' in src
        assert 'const int _LOD_TILES = 8;' in src or '_LOD_TILE' in src


class TestTiledFirstPaintKeepsTheLiveBudget:
    """Monkeypatched tiles so a 10k fit is tiled without a 100 MB table."""

    def test_a_10k_tiled_fit_keeps_one_thousand(self, monkeypatch):
        monkeypatch.setattr(bt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(bt, 'NODES_PER_TILE', bt.NODES_PER_ROW * 4)
        monkeypatch.setattr(bt, 'MAX_NODES', bt.NODES_PER_ROW * 4)
        nodes = _TEN_K_GRID()
        assert bt.needs_tiles(len(nodes)) is True
        view, _cam = _fit_view(nodes)
        cut, skip, report = cut_skip_for_first_paint(nodes, view)
        assert report.used is True
        assert report.n_instances == 10_000
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert sum(1 for s in skip if not s) == FIRST_PAINT_LOD_MAX_LIVE
        packed = bt.pack_bvh_nodes(nodes)
        assert packed.ndim == 4
        assert bt.upload_spec(packed)['target'] == '2d_array'
        lod = pack_lod_cut(nodes, selected=cut, skipped=skip, dead=report.dead)
        assert lod.ndim == 4
        assert bt.upload_spec(lod)['target'] == '2d_array'
        _decoded, dead = unpack_lod_cut(lod, len(nodes))
        assert any(dead)

    def test_probe_and_target_keep_the_same_instances(self):
        nodes = _TEN_K_GRID()
        hi, _ = _fit_view(nodes, 1854, 1131)
        lo, _ = _fit_view(nodes, 58, 35)
        _c0, skip_hi, r_hi = cut_skip_for_first_paint(nodes, hi)
        _c1, skip_lo, r_lo = cut_skip_for_first_paint(nodes, lo)
        assert r_hi.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert r_lo.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert skip_hi == skip_lo


class TestViewportFirstLoadAtOneMillion:
    def test_one_million_first_load_wants_the_cut(self, restore_lod):
        assembly = _assembly(FIRST_PAINT_1M_INSTANCES)
        stub = types.SimpleNamespace(_compiler=GlslSdfCompiler())
        assert KenformaGLViewport._first_paint_lod_wanted(
            stub, assembly) is True

    def test_one_thousand_first_load_stays_off(self, restore_lod):
        assembly = _assembly(1_000)
        stub = types.SimpleNamespace(_compiler=GlslSdfCompiler())
        assert KenformaGLViewport._first_paint_lod_wanted(
            stub, assembly) is False
        assert lod_cut_enabled() is False

    def test_pack_uses_the_first_paint_helper(self):
        src = __import__('inspect').getsource(
            KenformaGLViewport._lod_cut_pack)
        assert 'cut_skip_for_orbit' in src
        from kenforma.gpu.orbit_select import cut_skip_for_orbit as impl
        body = __import__('inspect').getsource(impl)
        assert 'cut_skip_for_first_paint' in body
        assert 'pack_lod_cut' in body


class TestGridBuilder:
    def test_a_power_of_two_is_a_full_binary_tree(self):
        nodes = first_paint_grid_nodes(8)
        assert len(nodes) == 15
        assert nodes[0].part_idx == -1
        assert nodes[0].left == 1 and nodes[0].right == 2
        leaves = [nd for nd in nodes if nd.part_idx >= 0]
        assert len(leaves) == 8
        assert {nd.part_idx for nd in leaves} == set(range(8))

    def test_one_instance_is_a_single_leaf(self):
        nodes = first_paint_grid_nodes(1)
        assert len(nodes) == 1
        assert nodes[0].part_idx == 0
        assert nodes[0].left == -1

    def test_n_less_than_one_is_refused(self):
        with pytest.raises(ValueError, match='instances'):
            first_paint_grid_nodes(0)

    def test_apply_live_budget_on_the_grid_keeps_the_largest(self):
        nodes = first_paint_grid_nodes(16)
        view, _cam = _fit_view(nodes)
        out = apply_live_budget(nodes, view, [False] * 16, max_live=4)
        assert sum(1 for s in out if not s) == 4
