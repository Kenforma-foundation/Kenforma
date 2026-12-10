"""
tests/test_gpu_bvh_tex_tile.py
==============================
BVH node table past the GL 3.3 262 144-node 2-D ceiling.

#211 put the table in one ``RGBA32F`` texture sized against the
guaranteed 1024. That is 256 × 1024 = 262 144 nodes (~131k
instances). #594 made LOD the default emit at N ≥ 10 000, so the
1M-paint ladder is now blocked by that one texture, not by a
walk that still wanted ``--lod``.

Past the 2-D size the same three texels per node live in a
``sampler2DArray``. Small emit stays the shipping ``sampler2D``
text. Cloud-tier: no card, no paint, no invented laptop fps.
"""

from __future__ import annotations

import re

import pytest

from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter, set_lod_cut
from kenforma.gpu import bvh_texture as bt
from kenforma.gpu.lod_cut_texture import (
    pack_lod_cut,
    unpack_lod_cut,
    lod_cut_fetch_glsl,
)


class _Fake:
    bbox = AABB(min=[0.0, 0.0, 0.0], max=[1.0, 1.0, 1.0])
    left = right = part_idx = -1


def _fakes(n):
    return [_Fake()] * n


def _emitter(n, *, dispatch=True):
    parts = [(i, AABB(min=[i * 0.2, 0, 0], max=[i * 0.2 + 0.1, 0.1, 0.1]))
             for i in range(n)]
    return BVHGlslEmitter(
        BVHBuilder().build(parts),
        ['return 1.0;'] * n,
        dispatch_body='return 1.0;' if dispatch else None)


class TestTheCeilings:
    def test_one_2d_texture_is_still_262144(self):
        assert bt.NODES_PER_ROW == 256
        assert bt.MAX_TEXTURE_EDGE == 1024
        assert bt.MAX_NODES == 262_144
        assert bt.MAX_INSTANCES == 131_072
        assert bt.NODES_PER_TILE == bt.MAX_NODES

    def test_one_million_instances_need_eight_layers(self):
        n = 2 * 1_000_000 - 1
        assert n == 1_999_999
        assert bt.tile_count(n) == 8
        assert bt.needs_tiles(n) is True
        assert n < bt.MAX_TILED_NODES
        assert 1_000_000 < bt.MAX_TILED_INSTANCES

    def test_just_under_the_2d_ceiling_is_one_layer(self):
        assert bt.tile_count(bt.MAX_NODES) == 1
        assert bt.needs_tiles(bt.MAX_NODES) is False
        assert bt.tile_count(bt.MAX_NODES + 1) == 2

    def test_the_tiled_ceiling_is_the_float32_index(self):
        """Child pointers travel as float32. 2^24 is tighter than
        256 layers × 262 144."""
        assert bt.MAX_TILED_NODES == 1 << 24
        assert bt.MAX_TILED_NODES < bt.NODES_PER_TILE * bt.MAX_ARRAY_LAYERS
        assert bt.tile_count(bt.MAX_TILED_NODES) <= bt.MAX_ARRAY_LAYERS


class TestSmallEmitIsUnchanged:
    def test_default_fetch_is_still_sampler2d(self):
        src = bt.node_fetch_glsl()
        assert 'uniform sampler2D uBvhNodes;' in src
        assert 'sampler2DArray' not in src
        assert 'ivec2 _bvhTexel' in src
        assert 'ivec3 _bvhTexel' not in src
        assert '_BVH_TILE' not in src

    def test_thirteen_and_a_thousand_still_emit_sampler2d(self):
        for n in (13, 1000):
            pre, scene = _emitter(n).emit()
            assert 'uniform sampler2D uBvhNodes;' in pre
            assert 'sampler2DArray' not in pre
            assert 'ivec2 _bvhTexel' in pre
            assert '_bvhMin(_nd)' in scene

    def test_lod_small_emit_is_still_sampler2d(self):
        src = lod_cut_fetch_glsl()
        assert 'uniform sampler2D uLodCut;' in src
        assert 'sampler2DArray' not in src
        assert 'ivec2 _lodTexel' in src

    def test_lod_on_a_small_tree_stays_sampler2d(self):
        previous = set_lod_cut(True)
        try:
            pre, _scene = _emitter(8).emit()
        finally:
            set_lod_cut(previous)
        assert 'uniform sampler2D uLodCut;' in pre
        assert 'sampler2DArray' not in pre


class TestTiledEmit:
    def test_past_the_2d_ceiling_emits_a_2d_array(self):
        src = bt.node_fetch_glsl(n_nodes=bt.MAX_NODES + 1)
        assert 'uniform sampler2DArray uBvhNodes;' in src
        assert 'ivec3 _bvhTexel' in src
        assert 'vec4 _bvhMin(int node)' in src
        assert 'vec4 _bvhMax(int node)' in src
        assert 'vec4 _bvhKids(int node)' in src
        assert f'const int _BVH_TILE = {bt.NODES_PER_TILE};' in src
        assert 'const int _BVH_TILES = 2;' in src

    def test_a_million_instances_emit_eight_layers(self):
        src = bt.node_fetch_glsl(n_nodes=2 * 1_000_000 - 1)
        assert 'uniform sampler2DArray uBvhNodes;' in src
        assert 'const int _BVH_TILES = 8;' in src

    def test_the_emitter_uses_the_array_past_the_ceiling(self):
        nodes = _fakes(bt.MAX_NODES + 1)
        em = BVHGlslEmitter(nodes, ['return 1.0;'],
                            dispatch_body='return 1.0;')
        pre, scene = em.emit()
        assert 'uniform sampler2DArray uBvhNodes;' in pre
        assert 'sampler2D uBvhNodes;' not in pre
        assert '_bvhMin(_nd)' in scene
        assert '_bvhKids(_nd)' in scene

    def test_lod_tiles_with_the_same_layer_math(self):
        src = lod_cut_fetch_glsl(n_nodes=bt.MAX_NODES + 1)
        assert 'uniform sampler2DArray uLodCut;' in src
        assert 'ivec3 _lodTexel' in src
        assert f'const int _LOD_TILE = {bt.NODES_PER_TILE};' in src

    def test_lod_on_a_tiled_tree_emits_both_arrays(self):
        previous = set_lod_cut(True)
        try:
            em = BVHGlslEmitter(_fakes(bt.MAX_NODES + 1), ['return 1.0;'],
                                dispatch_body='return 1.0;')
            pre, scene = em.emit()
        finally:
            set_lod_cut(previous)
        assert 'uniform sampler2DArray uBvhNodes;' in pre
        assert 'uniform sampler2DArray uLodCut;' in pre
        assert 'if (_lodSkip(_nd)) continue;' in scene
        assert 'if (_cullPrimary != 0 && _lodSkip(_nd)) continue;' not in scene


class TestThePacking:
    def test_a_monkeypatched_tile_round_trips_across_the_boundary(
            self, monkeypatch):
        """Same layout, a tile small enough to pack in the cloud tier."""
        monkeypatch.setattr(bt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(bt, 'NODES_PER_TILE', bt.NODES_PER_ROW * 4)
        monkeypatch.setattr(bt, 'MAX_NODES', bt.NODES_PER_ROW * 4)
        n = bt.NODES_PER_TILE + 3
        rows = bt.pack_bvh_nodes(_fakes(n))
        assert rows.ndim == 4
        assert rows.shape == (2, 4, bt.NODES_PER_ROW * bt.TEXELS_PER_NODE, 4)
        spec = bt.upload_spec(rows)
        assert spec['target'] == '2d_array'
        assert spec['layers'] == 2
        assert spec['height'] == 4
        assert spec['width'] == bt.NODES_PER_ROW * bt.TEXELS_PER_NODE
        for i in (0, bt.NODES_PER_TILE - 1, bt.NODES_PER_TILE, n - 1):
            got = bt.unpack_node(rows, i)
            assert got['part_idx'] == -1
            assert got['left'] == -1
            assert got['right'] == -1
            assert got['radius'] == pytest.approx(0.5 * (3.0 ** 0.5),
                                                  rel=1e-5)

    def test_small_pack_is_still_2d(self):
        rows = bt.pack_bvh_nodes(_fakes(50))
        assert rows.ndim == 3
        assert bt.upload_spec(rows)['target'] == '2d'
        assert rows.shape[1] == bt.NODES_PER_ROW * bt.TEXELS_PER_NODE

    def test_lod_cut_tiles_with_the_node_table(self, monkeypatch):
        monkeypatch.setattr(bt, 'MAX_TEXTURE_EDGE', 4)
        monkeypatch.setattr(bt, 'NODES_PER_TILE', bt.NODES_PER_ROW * 4)
        n = bt.NODES_PER_TILE + 1
        nodes = _fakes(n)
        selected = [False] * n
        selected[0] = True
        packed = pack_lod_cut(nodes, selected=selected)
        assert packed.ndim == 4
        assert packed.shape[0] == 2
        assert bt.upload_spec(packed)['target'] == '2d_array'
        cut, skip = unpack_lod_cut(packed, n)
        assert cut[0] is True
        assert cut[1] is False
        assert not any(skip)

    def test_each_layer_stays_inside_the_guaranteed_size(self):
        src = bt.node_fetch_glsl(n_nodes=2 * 1_000_000 - 1)
        assert 'sampler2DArray' in src
        # Width 768, height 1024 — both inside the guaranteed 1024.
        assert bt.NODES_PER_ROW * bt.TEXELS_PER_NODE <= bt.MAX_TEXTURE_EDGE
        spec = bt.upload_spec(bt.pack_bvh_nodes(_fakes(50)))
        assert spec['width'] <= bt.MAX_TEXTURE_EDGE
        assert spec['height'] <= bt.MAX_TEXTURE_EDGE


class TestTheTexelArithmetic:
    def test_the_tiled_formula_matches_divmod(self):
        src = bt.node_fetch_glsl(n_nodes=bt.MAX_NODES + 1)
        m = re.search(
            r'int local = \(node & (\d+)\);\s*'
            r'int layer = \(node >> (\d+)\);\s*'
            r'return ivec3\(\(local & (\d+)\) \* _BVH_TPN \+ texel, '
            r'\(local >> (\d+)\), layer\)',
            src)
        assert m, 'the tiled shader no longer indexes the way the packer lays out'
        tile_mask, tile_shift, row_mask, row_shift = (int(g) for g in m.groups())
        assert tile_mask == bt.NODES_PER_TILE - 1
        assert 1 << tile_shift == bt.NODES_PER_TILE
        assert row_mask == bt.NODES_PER_ROW - 1
        assert 1 << row_shift == bt.NODES_PER_ROW
        for node in (0, 1, 255, 256, bt.MAX_NODES - 1, bt.MAX_NODES,
                     bt.MAX_NODES + 1, 1_999_999):
            tile, local = divmod(node, bt.NODES_PER_TILE)
            r, c = divmod(local, bt.NODES_PER_ROW)
            assert (node & tile_mask, node >> tile_shift) == (local, tile)
            assert (local & row_mask, local >> row_shift) == (c, r)

    def test_lod_uses_the_same_layer_shift(self):
        src = lod_cut_fetch_glsl(n_nodes=bt.MAX_NODES + 1)
        assert f'(node & {bt.NODES_PER_TILE - 1})' in src
        assert f'(node >> {bt.NODES_PER_TILE.bit_length() - 1})' in src
