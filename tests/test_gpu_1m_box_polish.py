"""
tests/test_gpu_1m_box_polish.py
===============================
1M unused first-of-gather / leaf-box reuse after #746.

The 1M orbit / paint path already binds a leaf-only handle.
The bind still gathered instance boxes with a 1M first-of
scatter the leaf rows already are. Live counts stay
numpy-safe. The handle stays unpack-safe for card-paint.
The card number of record stays Lead #684 217.069 ms /
4.6 fps. This file does not invent a fps.
``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS parked. Decision 9 is not this
file.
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
    instance_boxes_from_index,
    instance_count,
    view_from_tlas,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex
from kenforma.ui.gl.camera import OrbitCamera


@functools.lru_cache(maxsize=1)
def _TEN_K_LEAF():
    return first_paint_leaf_grid(10_000)


@functools.lru_cache(maxsize=1)
def _TEN_K_FULL():
    return first_paint_grid(10_000)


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


class TestNumpySafeLiveCount:
    def test_empty_skip_is_all_live(self):
        assert live_count_from_skip(np.zeros(0, dtype=bool), 8) == 8
        assert live_count_from_skip([], 8) == 8

    def test_numpy_mask_matches_list(self):
        skip = [False, True, False, True, False]
        arr = np.asarray(skip, dtype=bool)
        assert live_count_from_skip(arr, 5) == 3


class TestHandleContractStaysIntact:
    def test_leaf_handle_is_still_unpack_safe(self):
        handle = first_paint_leaf_grid(64)
        assert isinstance(handle, FirstPaintGridHandle)
        assert not isinstance(handle, list)
        assert len(handle) == 127
        assert instance_count(handle) == 64
        assert handle.leaf_pack is not None
        assert handle.grid_pack is None
        with pytest.raises(TypeError):
            iter(handle)
        with pytest.raises(TypeError):
            handle[0]
        with pytest.raises(TypeError):
            _a, _b = handle
        with pytest.raises(TypeError):
            pack_lod_cut(handle)

    def test_grid_handle_still_exposes_pack_columns(self):
        handle = first_paint_grid(64)
        assert isinstance(handle, FirstPaintGridHandle)
        assert handle.grid_pack is not None
        assert handle.leaf_pack is None
        assert len(handle) == 127
        assert instance_count(handle) == 64


class TestLeafBoxesSkipTheGather:
    @pytest.mark.parametrize('n', [1, 5, 17])
    def test_reuse_matches_gather(self, n):
        leaf = first_paint_leaf_pack(n)
        index = TlasWalkIndex.from_leaves(leaf.mins, leaf.maxs, lean=True)
        assert index.id_ordered_leaves is True
        reuse = instance_boxes_from_index(index)
        gather = instance_boxes_from_index(index, gather=True)
        assert np.allclose(reuse[0], gather[0], equal_nan=True)
        assert np.allclose(reuse[1], gather[1], equal_nan=True)
        assert np.allclose(reuse[0], leaf.mins)
        assert np.allclose(reuse[1], leaf.maxs)

    def test_ten_thousand_reuse_matches_gather(self):
        handle = _TEN_K_LEAF()
        index = TlasWalkIndex.from_leaves(
            handle.leaf_pack.mins, handle.leaf_pack.maxs, lean=True)
        reuse = instance_boxes_from_index(index)
        gather = instance_boxes_from_index(index, gather=True)
        assert reuse[0].shape == (10_000, 3)
        assert np.allclose(reuse[0], gather[0], equal_nan=True)
        assert np.allclose(reuse[1], gather[1], equal_nan=True)

    def test_custom_part_idx_still_gathers_first_leaf(self):
        mins = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0],
                         [2.0, 2.0, 2.0]], dtype=np.float64)
        maxs = mins + 0.1
        parts = np.array([2, 0, 2], dtype=np.int32)
        index = TlasWalkIndex.from_leaves(mins, maxs, parts, lean=True)
        assert index.id_ordered_leaves is False
        reuse = instance_boxes_from_index(index)
        gather = instance_boxes_from_index(index, gather=True)
        assert np.allclose(reuse[0], gather[0], equal_nan=True)
        assert np.allclose(reuse[1], gather[1], equal_nan=True)
        assert np.isnan(reuse[0][1, 0])
        assert np.allclose(reuse[0][0], mins[1])
        assert np.allclose(reuse[0][2], mins[0])


class TestShippingBindReusesLeafRows:
    def test_bind_boxes_are_the_leaf_rows(self):
        handle = first_paint_leaf_grid(64)
        cache = HostFillCache()
        cache.bind(handle)
        assert cache.boxes is not None
        assert cache.boxes[0] is handle.leaf_pack.mins
        assert cache.boxes[1] is handle.leaf_pack.maxs
        assert cache.index is not None
        assert cache.index.id_ordered_leaves is True

    def test_shipping_bind_prefers_leaf_rows(self):
        src = inspect.getsource(HostFillCache.bind)
        assert 'leaf.mins' in src
        assert 'leaf.maxs' in src
        assert 'from_leaves' in src
        assert 'instance_boxes_from_index' in src
        assert 'self.boxes = instance_boxes(nodes)' not in src

    def test_ten_thousand_same_live_skip(self):
        handle = _TEN_K_LEAF()
        full = _TEN_K_FULL()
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

    def test_ten_thousand_orbit_reuses_leaf_boxes(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.boxes[0] is handle.leaf_pack.mins
        assert cache.index.query_packed is False
        assert cache.compact is not None and cache.compact.used
        assert cache.compact.n_full_nodes == len(handle)
        assert cut is None or cache.compact.used
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_full_nodes == 19_999

    def test_view_from_tlas_still_uses_the_leaf_root(self):
        handle = first_paint_leaf_grid(64)
        full = first_paint_grid(64)
        view_h = view_from_tlas(handle)
        view_n = view_from_tlas(full)
        assert view_h.cam_pos == view_n.cam_pos
        assert view_h.cam_target == view_n.cam_target
