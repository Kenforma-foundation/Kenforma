"""
tests/test_gpu_1m_liveids_polish.py
===================================
1M unused live-id gather / skip after #842.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused NaN-seen gather. Card-paint still ``flatnonzero(~skip)``
a 1M live-id invert the compact live TLAS never fetches.
Budget + pin already named the live set — shipping compact
/ pick skip that unused gather. Scatter / ``gather=True``
stays the A/B. Live counts stay numpy-safe. The handle
stays unpack-safe for card-paint. The card number of record
stays Lead #684 217.069 ms / 4.6 fps. This file does not
invent a fps. ``DEFAULT_COH_BUDGET`` and the 4 px / grid-8
gate are not retuned. DualBrep / CADFS parked. Decision 9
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
    _apply_live_budget_with_ids,
    _union_sorted_ids,
    _live_skip_table,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    live_count_from_skip,
)
from kenforma.gpu.live_tlas import (
    _live_ids_from_skip,
    build_compact_live_tlas,
    live_part_indices,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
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


class TestEmptyMatchesTheLiveIdGather:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_budget_ids_match_the_1m_invert(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        boxes = (handle.leaf_pack.mins, handle.leaf_pack.maxs)
        skip_in = np.zeros(n, dtype=bool)
        skip, live_ids = _apply_live_budget_with_ids(
            handle, view, skip_in, boxes=boxes, seen=False)
        gathered = _live_ids_from_skip(True, skip, n)
        assert np.array_equal(live_ids, gathered)
        assert int(_live_ids_from_skip(False, skip, n).size) == 0
        assert int(live_count_from_skip(skip, n)) == min(
            n, FIRST_PAINT_LOD_MAX_LIVE)

    def test_empty_helper_skips_the_invert(self):
        skip = np.array([True, False, True], dtype=bool)
        assert int(_live_ids_from_skip(False, skip, 3).size) == 0
        gathered = _live_ids_from_skip(True, skip, 3)
        assert np.array_equal(gathered, np.array([1], dtype=np.int64))

    def test_short_skip_still_uses_the_gather(self):
        skip = np.array([True, False], dtype=bool)
        gathered = _live_ids_from_skip(True, skip, 4)
        assert np.array_equal(gathered, np.array([1, 2, 3], dtype=np.int64))
        assert live_part_indices(skip, 4) == [1, 2, 3]

    def test_union_keeps_id_order(self):
        a = np.array([5, 1], dtype=np.int64)
        b = np.array([1, 3, 8], dtype=np.int64)
        assert np.array_equal(
            _union_sorted_ids(a, b, 6),
            np.array([1, 3, 5], dtype=np.int64))


class TestShippingFirstPaintSkipsTheLiveIdGather:
    def test_compact_and_orbit_are_the_ab(self):
        compact_src = inspect.getsource(build_compact_live_tlas)
        helper = inspect.getsource(_live_ids_from_skip)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        assert 'gather: bool | None = None' in compact_src
        assert 'live_ids' in compact_src
        assert '_live_ids_from_skip' in helper
        assert 'if not want or n < 1:' in helper
        assert '_apply_live_budget_with_ids' in cut
        assert '_union_sorted_ids' in cut
        assert 'live_ids=getattr(report, \'live_ids\', None)' in orbit
        assert 'gather=True)' not in orbit
        assert 'gather=True,' not in orbit

    def test_ten_thousand_orbit_ids_match_the_invert(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        skip_a = _live_skip_table(True, 10_000, report.live_ids)
        gathered = _live_ids_from_skip(True, skip_a, 10_000)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert np.array_equal(report.live_ids, gathered)
        assert np.array_equal(cache.live_ids, gathered)
        assert int(report.n_live) == int(gathered.size)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        filled = build_compact_live_tlas(
            handle, skip_a, boxes=cache.boxes, gather=True)
        empty = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert filled.used is True and empty.used is True
        assert filled.n_compact == empty.n_compact
        assert {nd.part_idx for nd in filled.nodes if nd.part_idx >= 0} == (
            {nd.part_idx for nd in empty.nodes if nd.part_idx >= 0})

    def test_first_paint_large_n_skips_the_unused_gather(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        gathered = _live_ids_from_skip(
            True, _live_skip_table(True, 10_000, report.live_ids), 10_000)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert np.array_equal(report.live_ids, gathered)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_apply_live_budget_with_ids' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src
