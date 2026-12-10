"""
tests/test_gpu_1m_pvsids_polish.py
==================================
1M unused PVS-visible invert / skip after #860.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused pin remask. Card-paint still ``flatnonzero(~skip)`` a
1M PVS-visible invert the live budget never fetches.
Lattice ranges already named the visible set — shipping
budget reuses those ids and skips that unused invert.
``gather=True`` / ``_pvs_ids_from_skip(True)`` stays the
A/B. Live counts stay numpy-safe. The handle stays
unpack-safe for card-paint. The card number of record
stays Lead #684 217.069 ms / 4.6 fps. This file does not
invent a fps. ``DEFAULT_COH_BUDGET`` and the 4 px /
grid-8 gate are not retuned. DualBrep / CADFS parked.
Decision 9 is not this file.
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
    _pvs_ids_from_skip,
    host_gate,
    instance_count,
    pvs_live_ids_from_cheap_grid,
    pvs_skip_and_ids_from_cheap_grid,
    pvs_skip_from_cheap_grid,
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


class TestEmptyMatchesThePvsInvert:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_named_ids_match_the_1m_invert(self, n):
        skip = np.ones(n, dtype=bool)
        skip[::5] = False
        filled = _pvs_ids_from_skip(True, skip, n)
        assert np.array_equal(filled, np.flatnonzero(~skip))
        assert int(_pvs_ids_from_skip(False, skip, n).size) == 0
        assert int(filled.size) == int(live_count_from_skip(skip, n))

    def test_empty_helper_skips_the_invert(self):
        skip = np.array([True, False, True], dtype=bool)
        assert int(_pvs_ids_from_skip(False, skip, 3).size) == 0
        filled = _pvs_ids_from_skip(True, skip, 3)
        assert np.array_equal(filled, np.array([1], dtype=np.int64))

    def test_short_skip_still_uses_the_invert(self):
        skip = np.array([True, False], dtype=bool)
        filled = _pvs_ids_from_skip(True, skip, 4)
        assert np.array_equal(filled, np.array([1, 2, 3], dtype=np.int64))

    def test_range_ids_match_the_skip_invert(self):
        n = 64
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        gate = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=False)
        skip = np.asarray(gate.skipped_arr, dtype=bool)
        gathered = _pvs_ids_from_skip(True, skip, n)
        assert gate.pvs_ids is not None
        assert np.array_equal(gate.pvs_ids, gathered)


def _origin_span(handle):
    from kenforma.gpu.pvs_lod import _origin_span as origin_span
    return origin_span(handle, root_bbox=handle.leaf_pack.root_bbox)


def view_vis(handle, view):
    from kenforma.gpu.pvs_lod import visible_cells
    return visible_cells(handle, view, root_bbox=handle.leaf_pack.root_bbox)


class TestShippingFirstPaintSkipsThePvsInvert:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_pvs_ids_from_skip)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        cut = inspect.getsource(cut_skip_for_first_paint)
        gate = inspect.getsource(host_gate)
        assert 'if not want or n < 1:' in helper
        assert 'np.flatnonzero(~skip)' in helper
        assert 'pvs_ids' in budget
        assert '_pvs_ids_from_skip' in budget
        assert 'pvs_ids=getattr(gate, \'pvs_ids\', None)' in cut
        assert 'pvs_skip_and_ids_from_cheap_grid' in gate
        assert 'gather=False' in gate

    def test_ten_thousand_orbit_skip_matches_the_invert(self):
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
        gathered = _pvs_ids_from_skip(True, gate.skipped_arr, 10_000)
        assert gate.pvs_ids is not None
        assert np.array_equal(gate.pvs_ids, gathered)
        skip_a, live = _apply_live_budget_with_ids(
            handle, view, gate.skipped_arr, boxes=cache.boxes,
            seen=False, pvs_ids=gate.pvs_ids)
        skip_b, live_b = _apply_live_budget_with_ids(
            handle, view, gate.skipped_arr, boxes=cache.boxes,
            seen=False, gather=True)
        assert np.array_equal(skip_a, skip_b)
        assert np.array_equal(live, live_b)
        assert int(report.n_live) == live_count_from_ids(10_000, report.live_ids)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True

    def test_first_paint_large_n_skips_the_unused_invert(self):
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
        gathered = _pvs_ids_from_skip(True, gate.skipped_arr, 10_000)
        assert np.array_equal(gate.pvs_ids, gathered)
        named = _apply_live_budget_with_ids(
            handle, view, gate.skipped_arr, boxes=(leaf.mins, leaf.maxs),
            seen=False, pvs_ids=gate.pvs_ids)
        inverted = _apply_live_budget_with_ids(
            handle, view, gate.skipped_arr, boxes=(leaf.mins, leaf.maxs),
            seen=False, gather=True)
        assert np.array_equal(named[0], inverted[0])
        assert np.array_equal(named[1], inverted[1])
        src = inspect.getsource(cut_skip_for_first_paint)
        assert 'pvs_ids=getattr(gate, \'pvs_ids\', None)' in src
        assert 'np.flatnonzero(~out)' not in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src

    def test_range_helper_matches_combined_walk(self):
        n = 64
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        origin, span = _origin_span(handle)
        vis = view_vis(handle, view)
        skip = pvs_skip_from_cheap_grid(n, leaf.pitch, origin, span, vis)
        ids = pvs_live_ids_from_cheap_grid(n, leaf.pitch, origin, span, vis)
        both_skip, both_ids = pvs_skip_and_ids_from_cheap_grid(
            n, leaf.pitch, origin, span, vis, gather=False)
        gathered = _pvs_ids_from_skip(True, skip, n)
        assert np.array_equal(skip, both_skip)
        assert np.array_equal(ids, both_ids)
        assert np.array_equal(ids, gathered)
        empty = _pvs_ids_from_skip(False, skip, n)
        assert int(empty.size) == 0
