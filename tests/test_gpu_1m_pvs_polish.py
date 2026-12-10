"""
tests/test_gpu_1m_pvs_polish.py
===============================
1M unused PVS centre-scatter / lattice mark after #750.

The 1M orbit / paint path already reuses id-ordered leaf
boxes. The gate still scattered 1M AABB centres into 8³
cells the cheap-grid lattice already is. Near-leaf pin
walked 1M distances to find the one fitted near leaf.
Live counts stay numpy-safe. The handle stays unpack-safe
for card-paint. The card number of record stays Lead #684
217.069 ms / 4.6 fps. This file does not invent a fps.
``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS parked. Decision 9 is not this
file.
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
    cut_skip_for_first_paint,
    first_paint_grid,
    first_paint_leaf_grid,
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
    cheap_grid_side,
    host_gate,
    instance_count,
    pvs_skip_from_cheap_grid,
    view_from_tlas,
    visible_cells,
    _origin_span,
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


class TestTheConstantsAreUntouched:
    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000
        assert BVH_EXACT_K == 2.0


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


class TestLatticePvsMatchesScatter:
    @pytest.mark.parametrize('n', [1, 2, 3, 4, 5, 8, 17, 64, 256])
    def test_lattice_skip_matches_scatter(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        lattice = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox)
        scatter = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, scatter=True)
        assert np.array_equal(lattice.skipped_arr, scatter.skipped_arr)
        assert lattice.n_pvs == scatter.n_pvs
        assert cheap_grid_side(n) == leaf.side

    def test_ten_thousand_lattice_matches_scatter(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        lattice = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox)
        scatter = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, scatter=True)
        assert np.array_equal(lattice.skipped_arr, scatter.skipped_arr)
        assert lattice.n_pvs == scatter.n_pvs

    def test_copied_boxes_stay_on_the_scatter(self):
        handle = first_paint_leaf_grid(64)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        copied = (leaf.mins.copy(), leaf.maxs.copy())
        src = inspect.getsource(host_gate)
        assert 'pvs_skip_from_cheap_grid' in src
        assert 'scatter' in src
        gate = host_gate(
            handle, view, min_px=0.0, boxes=copied,
            root_bbox=leaf.root_bbox)
        scatter = host_gate(
            handle, view, min_px=0.0, boxes=copied,
            root_bbox=leaf.root_bbox, scatter=True)
        assert np.array_equal(gate.skipped_arr, scatter.skipped_arr)

    def test_occupancy_stays_on_the_scatter(self):
        src = inspect.getsource(host_gate)
        assert 'occupancy is not None' in src
        assert 'pvs_skip_from_cheap_grid' in src


class TestLatticePinMatchesScatter:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256])
    def test_lattice_near_matches_scatter(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        index = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=True,
            pitch=leaf.pitch, half=leaf.half)
        assert index.pitch == leaf.pitch
        lattice = index.leaves_near(view.cam_pos)
        scatter = index.leaves_near(view.cam_pos, scatter=True)
        assert np.array_equal(lattice, scatter)

    def test_ten_thousand_pin_matches_scatter(self):
        handle = _TEN_K_LEAF()
        view, cam = _fit_view(handle)
        leaf = handle.leaf_pack
        index = TlasWalkIndex.from_leaves(
            leaf.mins, leaf.maxs, lean=True,
            pitch=leaf.pitch, half=leaf.half)
        mid = 0.5 * (leaf.root_min + leaf.root_max)
        for p in (view.cam_pos, tuple(float(c) for c in mid)):
            assert np.array_equal(
                index.leaves_near(p),
                index.leaves_near(p, scatter=True))
        cam.orbit(20.0, 0.0)
        moved = tuple(float(c) for c in cam.position())
        assert np.array_equal(
            index.leaves_near(moved),
            index.leaves_near(moved, scatter=True))


class TestShippingBindUsesTheLattice:
    def test_bind_passes_pitch_and_half(self):
        handle = first_paint_leaf_grid(64)
        cache = HostFillCache()
        cache.bind(handle)
        assert cache.index is not None
        assert cache.index.pitch == handle.leaf_pack.pitch
        assert cache.index.half == handle.leaf_pack.half
        assert cache.boxes[0] is handle.leaf_pack.mins

    def test_shipping_bind_prefers_lattice(self):
        src = inspect.getsource(HostFillCache.bind)
        assert 'pitch=leaf.pitch' in src
        assert 'half=leaf.half' in src
        src_fill = inspect.getsource(cut_skip_for_first_paint)
        assert 'pitch=leaf.pitch' in src_fill
        assert 'half=leaf.half' in src_fill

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

    def test_ten_thousand_orbit_stays_lean(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.index.pitch == handle.leaf_pack.pitch
        assert cache.index.query_packed is False
        assert cache.compact is not None and cache.compact.used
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

    def test_helper_matches_visible_cells(self):
        handle = first_paint_leaf_grid(64)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        origin, span = _origin_span(handle, root_bbox=leaf.root_bbox)
        vis = visible_cells(handle, view, DEFAULT_GRID,
                            root_bbox=leaf.root_bbox)
        helper = pvs_skip_from_cheap_grid(
            leaf.n_instances, leaf.pitch, origin, span, vis, DEFAULT_GRID)
        gate = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, scatter=True)
        assert np.array_equal(helper, gate.skipped_arr)
