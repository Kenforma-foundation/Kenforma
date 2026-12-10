"""
tests/test_gpu_1m_walkpack_polish.py
====================================
1M unused parent / reachable / layer pack / skip after #1118.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused cheap-grid inverse-* family through #1118.
Card-paint still packed parent / reachable / layer columns
the compact live TLAS never uploads. Lean ``tlas_walk``
bind skips that unused pack. ``_query_pack_list(True)``
stays the A/B. Not #746 parent AABB columns and not #1118
inverse-perimeter temps. Live counts stay numpy-safe. The
handle stays unpack-safe for card-paint. The card number of
record stays Lead **64.242 ms / 15.6 fps** (2026-09-17).
This file does not invent a fps. ``DEFAULT_COH_BUDGET`` and
the 4 px / grid-8 gate are not retuned. DualBrep / CADFS
parked. Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from kenforma.bvh import BVHBuilder, AABB, BVH_EXACT_K
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    FirstPaintGridHandle,
    _write_leaf_mins_maxs,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import build_compact_live_tlas
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
    instance_boxes_from_index,
)
from kenforma.gpu.tlas_walk import (
    TlasWalkIndex,
    _complete_binary_child_columns,
    _query_pack_list,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


@functools.lru_cache(maxsize=1)
def _TEN_K_LEAF():
    return first_paint_leaf_grid(10_000)


def _fit_view(nodes, width=1854, height=1131):
    leaf = getattr(nodes, 'leaf_pack', None)
    pack = None if leaf is not None else getattr(nodes, 'grid_pack', None)
    root = (leaf.root_bbox if leaf is not None
            else pack.root_bbox if pack is not None else None)
    if root is not None:
        mn, mx = root
        bb_min = [float(c) for c in mn]
        bb_max = [float(c) for c in mx]
    else:
        bb = nodes[0].bbox
        bb_min, bb_max = bb.min, bb.max
    cam = OrbitCamera()
    cam.fit(bb_min, bb_max, margin=2.0, min_distance=0.05)
    pos = tuple(float(c) for c in cam.position())
    tgt = tuple(float(c) for c in cam.target)
    return View(pos, tgt, float(cam.fov), int(width), int(height)), cam


class TestHandleContractStaysIntact:
    def test_leaf_handle_is_still_unpack_safe(self):
        handle = first_paint_leaf_grid(64)
        assert isinstance(handle, FirstPaintGridHandle)
        assert not isinstance(handle, list)
        assert len(handle) == 127
        assert instance_count(handle) == 64
        assert handle.leaf_pack is not None
        with pytest.raises(TypeError):
            iter(handle)
        with pytest.raises(TypeError):
            handle[0]
        with pytest.raises(TypeError):
            pack_lod_cut(handle)


class TestEmptyMatchesTheQueryPack:
    @pytest.mark.parametrize('n', [1, 2, 8, 9, 17, 64, 100])
    def test_named_pack_matches_finish_query_pack(self, n):
        left, right, part_idx = _complete_binary_child_columns(n)
        filled = _query_pack_list(True, left, right, part_idx)
        assert _query_pack_list(False, left, right, part_idx) == []
        assert len(filled) == 5
        parents, postorder, internals, reach_leaves, layers = filled
        n_nodes = int(part_idx.size)
        assert int(parents.size) == n_nodes
        assert int(postorder.size) == n_nodes
        assert int(reach_leaves.size) == n
        if n > 1:
            assert layers
        else:
            assert layers == ()
        index = TlasWalkIndex.from_arrays(
            left, right, part_idx,
            np.zeros((n_nodes, 3), dtype=np.float64),
            np.ones((n_nodes, 3), dtype=np.float64),
            lean=False)
        assert index.query_packed is True
        assert np.array_equal(index.parents, parents)
        assert np.array_equal(index.postorder, postorder)
        assert np.array_equal(index.postorder_internals, internals)
        assert np.array_equal(index.reachable_leaves, reach_leaves)
        assert len(index.layers) == len(layers)
        for got, want in zip(index.layers, layers):
            assert np.array_equal(got, want)

    def test_empty_helper_skips_the_pack(self):
        assert _query_pack_list(False) == []
        left, right, part_idx = _complete_binary_child_columns(7)
        filled = _query_pack_list(True, left, right, part_idx)
        assert len(filled) == 5
        assert int(filled[0].size) == 13
        assert int(filled[3].size) == 7

    def test_lean_from_leaves_stays_unpacked(self):
        handle = first_paint_leaf_grid(16)
        leaf = handle.leaf_pack
        index = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=True,
            pitch=leaf.pitch, half=leaf.half)
        assert index.query_packed is False
        assert int(index.parents.size) == 0
        assert index.layers == ()
        assert _query_pack_list(False) == []


class TestLeanQueryPackMatchesFull:
    def test_ten_thousand_same_leaf_boxes(self):
        handle = _TEN_K_LEAF()
        leaf = handle.leaf_pack
        index_full = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=False,
            pitch=leaf.pitch, half=leaf.half)
        index_lean = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=True,
            pitch=leaf.pitch, half=leaf.half)
        assert index_lean.query_packed is False
        boxes_full = instance_boxes_from_index(index_full, 10_000)
        boxes_lean = instance_boxes_from_index(index_lean, 10_000)
        assert np.allclose(boxes_full[0], boxes_lean[0], equal_nan=True)
        assert np.allclose(boxes_full[1], boxes_lean[1], equal_nan=True)

    def test_lean_query_pack_matches_full(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        index_full = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=False,
            pitch=leaf.pitch, half=leaf.half)
        index_lean = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=True,
            pitch=leaf.pitch, half=leaf.half)
        assert index_lean.query_packed is False
        skip = np.zeros(10_000, dtype=bool)
        skip[::3] = True
        cut_full = index_full.desired_selection_arr(view.cam_pos)
        cut_lean = index_lean.desired_selection_arr(view.cam_pos)
        dead_full = index_full.subtree_culled_arr(skip)
        dead_lean = index_lean.subtree_culled_arr(skip)
        assert index_lean.query_packed is True
        assert np.array_equal(cut_full, cut_lean)
        assert np.array_equal(dead_full, dead_lean)

    def test_sah_tree_from_nodes_lean_still_answers(self):
        parts = [
            (i, AABB(min=[float(i), 0.0, 0.0],
                     max=[float(i) + 0.4, 0.4, 0.4]))
            for i in range(16)
        ]
        nodes = BVHBuilder().build(parts)
        index = TlasWalkIndex.from_nodes(nodes, lean=True)
        assert getattr(nodes, 'grid_pack', None) is None
        assert index.query_packed is False
        cut = index.desired_selection_arr((0.2, 0.2, 0.2))
        assert cut.shape == (index.n,)
        assert index.query_packed is True


class TestShippingOrbitSkipsTheQueryPack:
    def test_hist_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_query_pack_list)
        arrays = inspect.getsource(TlasWalkIndex.from_arrays)
        leaves = inspect.getsource(TlasWalkIndex.from_leaves)
        nodes = inspect.getsource(TlasWalkIndex.from_nodes)
        finish = inspect.getsource(TlasWalkIndex._finish_query_pack)
        bind = inspect.getsource(HostFillCache.bind)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        _compact = inspect.getsource(build_compact_live_tlas)
        cut = inspect.getsource(cut_skip_for_first_paint)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        assert 'if not want:' in helper
        assert 'parent / reachable / layer' in helper
        assert 'not #746' in helper.lower() or 'Not #746' in helper
        assert '_query_pack_list' in arrays
        assert 'lean=True' in bind
        assert '_query_pack_list' in leaves
        assert '_query_pack_list' in nodes
        assert '_query_pack_list' in finish
        assert '_query_pack_list' in writer
        assert '_query_pack_list' in pack
        assert '_query_pack_list' in cut
        assert '_query_pack_list' in upload
        assert '_distance_walk' in writer
        assert '_distance_walk' in pack
        assert '_distance_walk' in cut
        assert '_distance_walk' in upload

    def test_ten_thousand_orbit_stays_lean(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        assert cache.index is not None
        assert cache.index.query_packed is False
        assert int(cache.index.parents.size) == 0
        assert cache.index.layers == ()
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        empty = _query_pack_list(False)
        assert empty == []
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert live_count_from_ids(10_000, report.live_ids) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_large_n_skips_the_unused_pack(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_query_pack_list' in src
        assert 'lean=not full_cut' in src
        assert 'lean=True' in inspect.getsource(HostFillCache.bind)
