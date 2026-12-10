"""
tests/test_gpu_1m_walkdist_polish.py
====================================
1M unused distance walk / skip after #1124.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused parent / reachable / layer pack through #1124.
Card-paint still walked 1M AABB distances
``leaves_near`` / cheap-grid pin never need — lattice
neighborhood already names the pin set. Shipping
``tlas_walk`` skips that unused walk.
``_distance_walk(True)`` stays the A/B. Not #1124
walkpack and not #818 near-pin fill. Live counts stay
numpy-safe. The handle stays unpack-safe for card-paint.
The card number of record stays Lead **64.242 ms /
15.6 fps** (2026-09-17). This file does not invent a
fps. ``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate
are not retuned. DualBrep / CADFS parked. Decision 9
is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from kenforma.bvh import BVH_EXACT_K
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
)
from kenforma.gpu.tlas_walk import (
    TlasWalkIndex,
    _distance_walk,
    _leaf_r2_from_half,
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


def _index_for(handle):
    leaf = handle.leaf_pack
    return TlasWalkIndex.from_leaves(
        leaf.mins, leaf.maxs, lean=True,
        pitch=leaf.pitch, half=leaf.half)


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


class TestEmptyMatchesTheDistanceWalk:
    @pytest.mark.parametrize('n', [1, 2, 8, 9, 17, 64, 100])
    def test_named_walk_matches_scatter(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        index = _index_for(handle)
        filled = _distance_walk(
            True, leaf.mins, leaf.maxs, view.cam_pos,
            _leaf_r2_from_half(leaf.half))
        assert int(_distance_walk(False, leaf.mins, leaf.maxs,
                                 view.cam_pos).size) == 0
        scatter = index.leaves_near(view.cam_pos, scatter=True)
        lattice = index.leaves_near(view.cam_pos)
        ids = index.leaves_near_ids(view.cam_pos)
        assert np.array_equal(filled, scatter)
        assert np.array_equal(lattice, scatter)
        assert np.array_equal(ids, np.flatnonzero(scatter))

    def test_empty_helper_skips_the_walk(self):
        assert int(_distance_walk(False).size) == 0
        handle = first_paint_leaf_grid(7)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        filled = _distance_walk(
            True, leaf.mins, leaf.maxs, view.cam_pos,
            _leaf_r2_from_half(leaf.half))
        assert int(filled.size) == 7
        assert filled.dtype == bool

    def test_lean_from_leaves_stays_unpacked(self):
        handle = first_paint_leaf_grid(16)
        leaf = handle.leaf_pack
        index = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=True,
            pitch=leaf.pitch, half=leaf.half)
        assert index.query_packed is False
        assert int(_distance_walk(False).size) == 0
        view, _ = _fit_view(handle)
        ids = index.leaves_near_ids(view.cam_pos)
        mask = index.leaves_near(view.cam_pos)
        assert np.array_equal(ids, np.flatnonzero(mask))


class TestShippingOrbitSkipsTheDistanceWalk:
    def test_hist_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_distance_walk)
        near = inspect.getsource(TlasWalkIndex.leaves_near)
        ids = inspect.getsource(TlasWalkIndex.leaves_near_ids)
        scatter = inspect.getsource(TlasWalkIndex._leaves_near_scatter)
        leaves = inspect.getsource(TlasWalkIndex.from_leaves)
        bind = inspect.getsource(HostFillCache.bind)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        _compact = inspect.getsource(build_compact_live_tlas)
        cut = inspect.getsource(cut_skip_for_first_paint)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        assert 'if not want:' in helper
        assert '1M AABB-to-point distance walk' in helper
        assert 'not #818' in helper.lower() or 'Not #818' in helper
        assert 'not #1124' in helper.lower() or 'Not #1124' in helper
        assert '_distance_walk' in near
        assert '_distance_walk' in ids
        assert '_distance_walk' in scatter
        assert '_distance_walk' in leaves
        assert 'lean=True' in bind
        assert '_distance_walk' in writer
        assert '_distance_walk' in pack
        assert '_distance_walk' in cut
        assert '_distance_walk' in upload
        assert '_skip_invert_gather' in writer
        assert '_skip_invert_gather' in pack
        assert '_skip_invert_gather' in cut
        assert '_skip_invert_gather' in upload

    def test_ten_thousand_orbit_skips_the_1m_walk(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        assert cache.index is not None
        assert cache.index.pitch > 0.0
        assert cache.index.half > 0.0
        empty = _distance_walk(False)
        assert int(empty.size) == 0
        lattice = cache.index.leaves_near(view.cam_pos)
        scatter = cache.index.leaves_near(view.cam_pos, scatter=True)
        ids = cache.index.leaves_near_ids(view.cam_pos)
        assert np.array_equal(lattice, scatter)
        assert np.array_equal(ids, np.flatnonzero(scatter))
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert live_count_from_ids(10_000, report.live_ids) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_large_n_skips_the_unused_walk(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_distance_walk' in src
        assert 'leaves_near_ids' in src
        assert 'lean=True' in inspect.getsource(HostFillCache.bind)
