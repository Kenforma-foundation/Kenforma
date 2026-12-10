"""
tests/test_gpu_1m_budget_polish.py
==================================
1M unused budget remask / skip after #865.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused PVS-visible invert. Card-paint still zeros + copies a
1M budget remask compact live TLAS never fetches.
Ranking already named the drop set — shipping applies
those ids and skips that unused remask.
``_budget_skip_table(True)`` stays the A/B. Live counts
stay numpy-safe. The handle stays unpack-safe for
card-paint. The card number of record stays Lead #684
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
    _apply_budget_ids,
    _apply_live_budget_with_ids,
    _budget_count_from_visible,
    _budget_skip_table,
    cut_skip_for_first_paint,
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


class TestEmptyMatchesTheBudgetRemask:
    @pytest.mark.parametrize('n', [1])
    def test_named_ids_match_the_1m_remask(self, n):
        skip = np.ones(n, dtype=bool)
        skip[::5] = False
        ids = np.flatnonzero(~skip)[: max(1, n // 8)]
        filled = _budget_skip_table(True, skip, n, ids)
        assert np.array_equal(_apply_budget_ids(skip.copy(), ids, n), filled)
        assert int(_budget_skip_table(False, skip, n, ids).size) == 0
        assert int(np.count_nonzero(~filled)) == int(
            live_count_from_skip(filled, n))

    def test_empty_helper_skips_the_remask(self):
        skip = np.array([True, False, True], dtype=bool)
        ids = np.array([1], dtype=np.int64)
        assert int(_budget_skip_table(False, skip, 3, ids).size) == 0
        filled = _budget_skip_table(True, skip, 3, ids)
        assert np.array_equal(filled, np.array([True, True, True]))

    def test_short_skip_still_uses_the_remask(self):
        skip = np.array([False, False], dtype=bool)
        ids = np.array([1, 3], dtype=np.int64)
        filled = _budget_skip_table(True, skip, 4, ids)
        assert np.array_equal(
            filled, np.array([False, True, False, True]))

    def test_named_ids_clip_to_n(self):
        skip = np.zeros(4, dtype=bool)
        ids = np.array([-1, 1, 3, 8], dtype=np.int64)
        filled = _budget_skip_table(True, skip, 4, ids)
        assert np.array_equal(
            filled, np.array([False, True, False, True]))

    def test_budget_count_skips_the_invert(self):
        assert _budget_count_from_visible(1001, 1000) == 1
        assert _budget_count_from_visible(500, 1000) == 0
        assert _budget_count_from_visible(0, 1000) == 0


class TestShippingFirstPaintSkipsTheBudgetRemask:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_budget_skip_table)
        apply = inspect.getsource(_apply_budget_ids)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        assert 'if not want or n < 1:' in helper
        assert 'np.zeros(n, dtype=bool)' in helper
        assert 'out[ids_a[ok]] = True' in apply
        assert 'remask=False' in cut
        assert '_apply_budget_ids' in budget
        assert '_budget_skip_table' in budget
        assert '_budget_count_from_visible' in cut
        assert 'np.count_nonzero((~after_a' not in cut
        assert 'live_ids=getattr(report, \'live_ids\', None)' in orbit

    def test_ten_thousand_orbit_skip_matches_the_remask(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        leaf = handle.leaf_pack
        gate = host_gate(
            handle, view, min_px=0.0, boxes=cache.boxes,
            root_bbox=leaf.root_bbox, reasons=False)
        pvs = np.asarray(gate.skipped_arr, dtype=bool).copy()
        remasked, live = _apply_live_budget_with_ids(
            handle, view, pvs.copy(), boxes=cache.boxes,
            seen=False, pvs_ids=gate.pvs_ids, remask=True)
        named, live_b = _apply_live_budget_with_ids(
            handle, view, pvs.copy(), boxes=cache.boxes,
            seen=False, pvs_ids=gate.pvs_ids, remask=False)
        assert np.array_equal(named, remasked)
        assert np.array_equal(live, live_b)
        drops = np.flatnonzero((~pvs) & remasked)
        assert np.array_equal(
            _apply_budget_ids(pvs.copy(), drops, 10_000), remasked)
        assert int(_budget_skip_table(False, pvs, 10_000, drops).size) == 0
        vis = np.asarray(gate.pvs_ids, dtype=np.int64).reshape(-1)
        vis = vis[(vis >= 0) & (vis < 10_000)]
        assert report.n_budget == _budget_count_from_visible(
            int(vis.size), FIRST_PAINT_LOD_MAX_LIVE)
        assert int(report.n_live) == live_count_from_ids(10_000, report.live_ids)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True

    def test_first_paint_large_n_skips_the_unused_remask(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        leaf = handle.leaf_pack
        gate = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=False)
        pvs = np.asarray(gate.skipped_arr, dtype=bool).copy()
        remasked, live = _apply_live_budget_with_ids(
            handle, view, pvs.copy(), boxes=(leaf.mins, leaf.maxs),
            seen=False, pvs_ids=gate.pvs_ids, remask=True)
        named, live_b = _apply_live_budget_with_ids(
            handle, view, pvs.copy(), boxes=(leaf.mins, leaf.maxs),
            seen=False, pvs_ids=gate.pvs_ids, remask=False)
        assert np.array_equal(named, remasked)
        assert np.array_equal(live, live_b)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert 'remask=False' in src
        assert '_budget_count_from_visible' in src
        assert 'np.count_nonzero((~after_a' not in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src
