"""
tests/test_gpu_1m_pvsskip_polish.py
===================================
1M unused PVS skip fill / skip after #871.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused budget remask. Card-paint still ``np.ones`` a 1M
PVS skip table compact live TLAS never fetches.
Lattice ranges already named the visible set — shipping
keeps those ids and skips that unused fill.
``skip=True`` / ``_pvs_skip_table(True)`` stays the A/B.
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
    _apply_live_budget_with_ids,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
)
from kenforma.gpu.live_tlas import build_compact_live_tlas
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    _pvs_count_from_visible,
    _pvs_skip_table,
    host_gate,
    instance_count,
)
from kenforma.ui.gl.camera import OrbitCamera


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
        assert BVH_EXACT_K == 2.0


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


class TestEmptyMatchesThePvsSkipFill:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_named_ids_match_the_1m_fill(self, n):
        keep = np.arange(0, n, 5, dtype=np.int64)
        filled = _pvs_skip_table(True, n, keep)
        expect = np.ones(n, dtype=bool)
        expect[keep] = False
        assert np.array_equal(filled, expect)
        assert int(_pvs_skip_table(False, n, keep).size) == 0
        assert int(np.count_nonzero(~filled)) == int(keep.size)

    def test_empty_helper_skips_the_fill(self):
        keep = np.array([1], dtype=np.int64)
        assert int(_pvs_skip_table(False, 3, keep).size) == 0
        filled = _pvs_skip_table(True, 3, keep)
        assert np.array_equal(filled, np.array([True, False, True]))

    def test_named_ids_clip_to_n(self):
        keep = np.array([-1, 1, 3, 8], dtype=np.int64)
        filled = _pvs_skip_table(True, 4, keep)
        assert np.array_equal(
            filled, np.array([True, False, True, False]))

    def test_pvs_count_skips_the_scan(self):
        assert _pvs_count_from_visible(1000, 400) == 600
        assert _pvs_count_from_visible(1000, 1000) == 0
        assert _pvs_count_from_visible(1000, 0) == 1000
        assert _pvs_count_from_visible(0, 0) == 0


class TestShippingFirstPaintSkipsThePvsSkipFill:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_pvs_skip_table)
        count = inspect.getsource(_pvs_count_from_visible)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        gate = inspect.getsource(host_gate)
        assert 'if not want or n < 1:' in helper
        assert 'np.ones(n, dtype=bool)' in helper
        assert 'out[ids_a[ok]] = False' in helper
        assert 'int(n) - int(n_visible)' in count
        assert 'int(src.size) == 0 and not remask' in budget
        assert 'skip=False' in cut
        assert '_live_skip_table(bool(full_cut), n, live_ids)' in cut
        assert '_pvs_count_from_visible' in gate
        assert 'skip=skip' in gate
        assert 'live_ids=getattr(report, \'live_ids\', None)' in orbit

    def test_ten_thousand_orbit_skip_matches_the_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        leaf = handle.leaf_pack
        filled = host_gate(
            handle, view, min_px=0.0, boxes=cache.boxes,
            root_bbox=leaf.root_bbox, reasons=False, skip=True)
        empty = host_gate(
            handle, view, min_px=0.0, boxes=cache.boxes,
            root_bbox=leaf.root_bbox, reasons=False, skip=False)
        assert int(np.asarray(empty.skipped_arr).reshape(-1).size) == 0
        assert int(np.asarray(filled.skipped_arr).reshape(-1).size) == 10_000
        assert filled.pvs_ids is not None
        assert empty.pvs_ids is not None
        assert np.array_equal(filled.pvs_ids, empty.pvs_ids)
        vis = np.asarray(filled.pvs_ids, dtype=np.int64).reshape(-1)
        vis = vis[(vis >= 0) & (vis < 10_000)]
        assert np.array_equal(
            _pvs_skip_table(True, 10_000, vis), filled.skipped_arr)
        assert int(_pvs_skip_table(False, 10_000, vis).size) == 0
        assert filled.n_pvs == _pvs_count_from_visible(10_000, int(vis.size))
        assert empty.n_pvs == filled.n_pvs
        named, live = _apply_live_budget_with_ids(
            handle, view, empty.skipped_arr, boxes=cache.boxes,
            seen=False, pvs_ids=empty.pvs_ids, remask=False)
        remasked, live_b = _apply_live_budget_with_ids(
            handle, view, filled.skipped_arr.copy(), boxes=cache.boxes,
            seen=False, pvs_ids=filled.pvs_ids, remask=True)
        assert int(np.asarray(named).reshape(-1).size) == 0
        assert np.array_equal(live, live_b)
        rebuilt = _pvs_skip_table(True, 10_000, report.live_ids)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert int(np.count_nonzero(~rebuilt)) == int(report.live_ids.size)
        assert report.n_pvs == empty.n_pvs
        assert int(report.n_live) == int(report.live_ids.size)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True

    def test_first_paint_large_n_skips_the_unused_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        leaf = handle.leaf_pack
        filled = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=False, skip=True)
        empty = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=False, skip=False)
        assert int(np.asarray(empty.skipped_arr).reshape(-1).size) == 0
        assert np.array_equal(filled.pvs_ids, empty.pvs_ids)
        rebuilt = _pvs_skip_table(True, 10_000, report.live_ids)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert int(np.count_nonzero(~rebuilt)) == int(report.live_ids.size)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert 'skip=False' in src
        assert '_live_skip_table(bool(full_cut), n, live_ids)' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src
