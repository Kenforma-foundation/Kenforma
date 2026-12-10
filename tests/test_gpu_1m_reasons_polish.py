"""
tests/test_gpu_1m_reasons_polish.py
===================================
1M unused gate-reason fill / skip-mask after #804.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused live-tiers fill. Card-paint still copied two 1M PVS
/ px reason masks the compact live TLAS never fetches.
Shipping first-paint / orbit passes reasons=False and skips
that unused allocation fill. Live counts stay numpy-safe.
The handle stays unpack-safe for card-paint. The card
number of record stays Lead #684 217.069 ms / 4.6 fps.
This file does not invent a fps. ``DEFAULT_COH_BUDGET`` and
the 4 px / grid-8 gate are not retuned. DualBrep / CADFS
parked. Decision 9 is not this file.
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
    _gate_reason_tables,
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


class TestSkipMaskMatchesTheReasonFill:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_no_reasons_matches_the_1m_fill(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        filled = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=True)
        empty = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=False)
        assert np.array_equal(filled.skipped_arr, empty.skipped_arr)
        assert filled.n_pvs == empty.n_pvs
        assert filled.n_px == empty.n_px
        assert filled.n_skipped == empty.n_skipped
        assert list(empty.reasons) == []
        assert len(filled.reasons) == n

    def test_empty_reasons_helper_skips_the_tables(self):
        assert _gate_reason_tables(False, 4) == []
        tables = _gate_reason_tables(True, 4)
        assert len(tables) == 4
        assert tables[0] == ''

    def test_short_skip_still_pads_live(self):
        handle = first_paint_leaf_grid(4)
        view, _ = _fit_view(handle)
        filled = host_gate(handle, view, min_px=0.0, reasons=True)
        empty = host_gate(handle, view, min_px=0.0, reasons=False)
        assert np.array_equal(filled.skipped_arr, empty.skipped_arr)


class TestShippingFirstPaintSkipsTheReasonFill:
    def test_host_gate_reasons_false_is_the_ab(self):
        src = inspect.getsource(host_gate)
        helper = inspect.getsource(_gate_reason_tables)
        fill = inspect.getsource(cut_skip_for_first_paint)
        assert 'reasons=False' in fill
        assert 'reasons: bool = True' in src
        assert 'if not want:' in helper
        assert 'return []' in helper
        assert 'skipped.copy()' in src

    def test_ten_thousand_orbit_skip_mask_matches_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        leaf = handle.leaf_pack
        filled = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=True)
        empty = host_gate(
            handle, view, min_px=0.0, boxes=(leaf.mins, leaf.maxs),
            root_bbox=leaf.root_bbox, reasons=False)
        assert np.array_equal(filled.skipped_arr, empty.skipped_arr)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        assert cache.compact is not None and cache.compact.used
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        after = empty.skipped_arr
        assert live_count_from_skip(after, 10_000) >= FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, report.live_ids) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_large_n_skips_the_unused_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert 'reasons=False' in src
