"""
tests/test_gpu_1m_leaf_polish.py
================================
1M unused-parent / leaf-pack host polish after #739.

The 1M orbit / paint path already binds a pack-only handle.
The cheap-grid still built 2M unused parent AABB / topology
columns the compact live TLAS does not upload. A leaf-only
handle skips those columns. Live counts stay numpy-safe.
The handle stays unpack-safe for card-paint. The card number
of record stays Lead #684 217.069 ms / 4.6 fps. This file
does not invent a fps. ``DEFAULT_COH_BUDGET`` and the 4 px /
grid-8 gate are not retuned. DualBrep / CADFS parked.
Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    FirstPaintGridHandle,
    cut_skip_for_first_paint,
    first_paint_grid,
    first_paint_grid_pack,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
    live_count_from_skip,
)
from kenforma.gpu.live_tlas import build_compact_live_tlas
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
    view_from_tlas,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex
from kenforma.ui.gl.camera import OrbitCamera


@functools.lru_cache(maxsize=1)
def _TEN_K_FULL():
    return first_paint_grid(10_000)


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


class TestTheConstantsAreUntouched:
    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000


class TestNumpySafeLiveCount:
    def test_empty_skip_is_all_live(self):
        assert live_count_from_skip(np.zeros(0, dtype=bool), 8) == 8
        assert live_count_from_skip([], 8) == 8

    def test_numpy_mask_matches_list(self):
        skip = [False, True, False, True, False]
        arr = np.asarray(skip, dtype=bool)
        assert live_count_from_skip(arr, 5) == 3
        assert live_count_from_skip(skip, 5) == 3

    def test_short_mask_pads_unskipped(self):
        assert live_count_from_skip(np.array([True, False]), 4) == 3


class TestLeafPackMatchesFullPack:
    @pytest.mark.parametrize('n', [1, 2, 3, 4, 5, 8, 17, 256])
    def test_same_leaves_and_root(self, n):
        full = first_paint_grid_pack(n)
        leaf = first_paint_leaf_pack(n)
        leaf0 = n - 1
        assert leaf.n_instances == n
        assert leaf.n_nodes == full.n_nodes == 2 * n - 1
        assert np.allclose(leaf.mins, full.mins[leaf0:leaf0 + n])
        assert np.allclose(leaf.maxs, full.maxs[leaf0:leaf0 + n])
        assert np.allclose(leaf.root_min, full.mins[0])
        assert np.allclose(leaf.root_max, full.maxs[0])

    def test_ten_thousand_same_root(self):
        full = first_paint_grid_pack(10_000)
        leaf = first_paint_leaf_pack(10_000)
        assert np.allclose(leaf.root_min, full.mins[0])
        assert np.allclose(leaf.root_max, full.maxs[0])


class TestLeafOnlyHandle:
    def test_handle_is_unpack_safe_and_not_a_node_list(self):
        handle = first_paint_leaf_grid(64)
        assert isinstance(handle, FirstPaintGridHandle)
        assert not isinstance(handle, list)
        assert len(handle) == 127
        assert instance_count(handle) == 64
        assert handle.leaf_pack is not None
        assert handle.grid_pack is None
        assert handle.leaf_pack.n_instances == 64
        with pytest.raises(TypeError):
            iter(handle)
        with pytest.raises(TypeError):
            handle[0]
        with pytest.raises(TypeError):
            _a, _b = handle
        with pytest.raises(TypeError):
            pack_lod_cut(handle)

    def test_handle_matches_full_pack_leaves(self):
        full = first_paint_grid(256)
        handle = first_paint_leaf_grid(256)
        assert len(handle) == len(full)
        assert instance_count(handle) == 256
        leaf0 = 256 - 1
        assert np.allclose(
            handle.leaf_pack.mins, full.grid_pack.mins[leaf0:leaf0 + 256])
        assert np.allclose(handle.leaf_pack.root_min, full.grid_pack.mins[0])

    def test_view_from_tlas_uses_the_leaf_root(self):
        handle = first_paint_leaf_grid(64)
        full = first_paint_grid(64)
        view_h = view_from_tlas(handle)
        view_n = view_from_tlas(full)
        assert view_h.cam_pos == view_n.cam_pos
        assert view_h.cam_target == view_n.cam_target


class TestLeafOrbitMatchesFullPack:
    def test_ten_thousand_same_live_skip(self):
        full = _TEN_K_FULL()
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut_f, skip_f, report_f = cut_skip_for_first_paint(
            full, view, p=view.cam_pos, full_cut=False)
        _cut_h, skip_h, report_h = cut_skip_for_first_paint(
            handle, view, p=view.cam_pos, full_cut=False)
        assert report_f.used is True
        assert report_h.used is True
        assert report_f.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report_h.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report_h.n_live == live_count_from_ids(10_000, report_h.live_ids)
        assert np.array_equal(
            np.asarray(report_f.live_ids),
            np.asarray(report_h.live_ids))
        assert int(np.asarray(skip_f, dtype=bool).reshape(-1).size) == 0
        assert int(np.asarray(skip_h, dtype=bool).reshape(-1).size) == 0

    def test_ten_thousand_orbit_uses_the_leaf_handle(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.index is not None
        assert cache.index.query_packed is False
        assert cache.compact is not None and cache.compact.used
        assert cache.compact.n_full_nodes == len(handle)
        assert cut is None or cache.compact.used
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_full_nodes == 19_999

    def test_shipping_bind_prefers_from_leaves(self):
        src = inspect.getsource(HostFillCache.bind)
        assert 'from_leaves' in src
        assert 'leaf_pack' in src
        assert 'from_arrays' in src
        assert 'lean=True' in src

    def test_from_leaves_is_lean_and_numpy_counted(self):
        leaf = first_paint_leaf_pack(64)
        index = TlasWalkIndex.from_leaves(leaf.mins, leaf.maxs, lean=True)
        assert index.query_packed is False
        assert index.n_instances == 64
        assert int(index.leaf_parts.size) == 64
        assert index.left.size == 0
