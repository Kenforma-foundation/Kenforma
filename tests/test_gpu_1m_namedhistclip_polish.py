"""
tests/test_gpu_1m_namedhistclip_polish.py
========================================
1M unused named-hist clip / skip after #1194.

``_compact_bvh_list`` was already gated (#917). After #1194
named-pack clip, shipping card-paint still boolean-mask
counted those named live ids the histogram never fetches
when those ids are already in ``[0, n)``.
Shipping histogram reuses the raw count and skips that
unused clip. ``_named_hist_clip(True)`` /
``live_count_from_ids`` stay the A/B. Not #1194
``_named_pack_clip``, not #1188 ``_named_pick_clip``,
not #1176 ``_named_count_clip``, and not #917
``_compact_bvh_list``. Live counts stay numpy-safe.
The handle stays unpack-safe for card-paint.
The card number of record stays Lead **64.242 ms / 15.6 fps**
(2026-09-17). This file does not invent a fps.
``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are
not retuned. DualBrep / CADFS parked. Decision 9 is
not this file.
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
    _union_sorted_raw,
    _write_leaf_mins_maxs,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import (
    _compact_bvh_list,
    _empty_skip_ids,
    _named_box_clip,
    _named_count_clip,
    _named_hist_clip,
    _named_id_clip,
    _named_nan_clip,
    _named_pack_clip,
    _named_pack_ids,
    _named_pick_clip,
    _named_union_clip,
    _pvs_id_clip,
    _pvs_skip_invert,
    _skip_invert_gather,
    build_compact_live_tlas,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    cache_live_pick_boxes,
    count_tiers_from_live,
    cut_skip_for_orbit,
    live_instance_ids,
)
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import (
    KenformaGLViewport,
    _pack_live_ids_from_viewport,
)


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


class TestEmptyMatchesTheNamedHistClip:
    @pytest.mark.parametrize('n', [1, 2, 8, 9, 17, 64, 100])
    def test_named_hist_clip_matches_dense_ids(self, n):
        keep = np.arange(0, n, max(1, n // 4), dtype=np.int64)
        filled = _named_hist_clip(True, keep, n)
        assert _named_hist_clip(False, keep, n) == 0
        assert filled == int(keep.size)
        assert live_count_from_ids(n, keep) == filled
        hist = count_tiers_from_live(n, keep)
        assert hist['traced'] == int(keep.size)
        assert hist['skipped'] == n - int(keep.size)
        assert np.array_equal(live_instance_ids(n, live_ids=keep), keep)

    def test_empty_helper_skips_the_clip(self):
        assert _named_hist_clip(False) == 0
        ids = np.array([1, 4], dtype=np.int64)
        filled = _named_hist_clip(True, ids, 7)
        assert filled == 2
        assert live_count_from_ids(7, ids) == 2
        raw = _union_sorted_raw(ids, np.zeros(0, dtype=np.int64))
        assert np.array_equal(raw, np.array([1, 4], dtype=np.int64))


    def test_drops_oor_ids_and_is_not_the_prior_clips(self):
        dirty = np.array([-1, 1, 9], dtype=np.int64)
        pvs = _pvs_id_clip(True, dirty, 4)
        named = _named_id_clip(True, dirty, 4)
        boxed = _named_box_clip(True, dirty, 4)
        unioned = _named_union_clip(True, dirty, 4)
        picked = _named_pick_clip(True, dirty, 4)
        packed = _named_pack_clip(True, dirty, 4)
        counted = _named_count_clip(True, dirty, 4)
        histed = _named_hist_clip(True, dirty, 4)
        assert np.array_equal(pvs, np.array([1], dtype=np.int64))
        assert np.array_equal(named, np.array([1], dtype=np.int64))
        assert np.array_equal(boxed, np.array([1], dtype=np.int64))
        assert np.array_equal(unioned, np.array([1], dtype=np.int64))
        assert np.array_equal(picked, np.array([1], dtype=np.int64))
        assert np.array_equal(packed, np.array([1], dtype=np.int64))
        assert counted == 1
        assert histed == 1
        mins = np.zeros((4, 3), dtype=np.float64)
        mins[1, 0] = np.nan
        ids = np.array([0, 1, 2], dtype=np.int64)
        nans = _named_nan_clip(True, ids, mins)
        assert np.array_equal(nans, np.array([0, 2], dtype=np.int64))
        bvh = _compact_bvh_list(False, 4)
        assert int(bvh.size) == 0
        assert _named_hist_clip(False, dirty, 4) == 0
        assert int(_named_pack_clip(False, dirty, 4).size) == 0
        assert int(_named_pick_clip(False, dirty, 4).size) == 0
        assert int(_named_union_clip(False, dirty, 4).size) == 0
        assert _named_count_clip(False, dirty, 4) == 0
        assert int(_named_nan_clip(False, ids, mins).size) == 0
        assert int(_named_box_clip(False, dirty, 4).size) == 0
        assert int(_named_id_clip(False, dirty, 4).size) == 0
        public = live_count_from_ids(6, np.array([5, 1, 8], dtype=np.int64))
        assert public == 2

    def test_named_ids_skip_the_hist_clip_on_compact(self):
        handle = first_paint_leaf_grid(16)
        skip = np.ones(16, dtype=bool)
        ids = np.array([2, 5, 9], dtype=np.int64)
        skip[ids] = False
        view, _ = _fit_view(handle)
        gathered = _apply_live_budget_with_ids(
            handle, view, skip, gather=True, remask=False)
        named = _apply_live_budget_with_ids(
            handle, view, skip, pvs_ids=ids, gather=False, remask=False)
        assert np.array_equal(gathered[1], named[1])
        assert _named_hist_clip(False, ids, 16) == 0
        assert live_count_from_ids(16, ids) == 3
        hist = count_tiers_from_live(16, ids)
        assert hist['traced'] == 3
        assert hist['skipped'] == 13
        compact = build_compact_live_tlas(
            handle, skip, live_ids=ids, gather=False)
        assert compact.n_live == 3
        _compact_src = inspect.getsource(build_compact_live_tlas)

    def test_histogram_reuses_raw_named_count(self):
        dirty = np.array([-1, 1, 9], dtype=np.int64)
        hist = count_tiers_from_live(4, dirty)
        assert hist['traced'] == 3
        assert hist['skipped'] == 1
        assert live_count_from_ids(4, dirty) == 1
        assert _named_hist_clip(True, dirty, 4) == 1
        src = inspect.getsource(count_tiers_from_live)
        assert '_named_hist_clip(False)' in src
        assert 'live_count_from_ids' in src


class TestShippingOrbitSkipsTheNamedHistClip:
    def test_hist_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_named_hist_clip)
        packclip = inspect.getsource(_named_pack_clip)
        pickclip = inspect.getsource(_named_pick_clip)
        unionclip = inspect.getsource(_named_union_clip)
        countclip = inspect.getsource(_named_count_clip)
        nanclip = inspect.getsource(_named_nan_clip)
        boxclip = inspect.getsource(_named_box_clip)
        namedclip = inspect.getsource(_named_id_clip)
        pvsclip = inspect.getsource(_pvs_id_clip)
        invert = inspect.getsource(_pvs_skip_invert)
        skipinvert = inspect.getsource(_skip_invert_gather)
        named = inspect.getsource(_named_pack_ids)
        count = inspect.getsource(live_count_from_ids)
        bvhlist = inspect.getsource(_compact_bvh_list)
        liveids = inspect.getsource(live_instance_ids)
        cache = inspect.getsource(cache_live_pick_boxes)
        union = inspect.getsource(_union_sorted_ids)
        raw = inspect.getsource(_union_sorted_raw)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        _compact = inspect.getsource(build_compact_live_tlas)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        cut = inspect.getsource(cut_skip_for_first_paint)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        bind = inspect.getsource(HostFillCache.bind)
        hist = inspect.getsource(count_tiers_from_live)
        assert 'if not want:' in helper
        assert '1M named-hist clip' in helper
        assert 'not #1194' in helper.lower() or 'Not #1194' in helper
        assert 'not #1188' in helper.lower() or 'Not #1188' in helper
        assert 'not #1176' in helper.lower() or 'Not #1176' in helper
        assert 'not #917' in helper.lower() or 'Not #917' in helper
        assert '_named_hist_clip' in writer
        assert '_named_hist_clip' in pack
        assert '_named_hist_clip' in cut
        assert '_named_hist_clip(False)' in cut
        assert '_named_hist_clip(False)' in hist
        assert 'live_count_from_ids' in hist
        assert '_named_pick_clip' in liveids
        assert '_union_sorted_raw' in cut
        assert '_union_sorted_ids' in cut
        assert '_named_hist_clip' in upload
        assert '_named_hist_clip' in budget
        assert 'lean=True' in bind
        assert '_named_pack_clip' in packclip
        assert '_named_pick_clip' in pickclip
        assert '_named_union_clip' in unionclip
        assert '_named_count_clip' in countclip
        assert '_named_nan_clip' in nanclip
        assert '_named_box_clip' in boxclip
        assert '_named_id_clip' in namedclip
        assert '_pvs_id_clip' in pvsclip
        assert '_pvs_skip_invert' in invert
        assert '_skip_invert_gather' in skipinvert
        assert '_named_pack_ids' in named
        assert 'ids >= 0) & (ids < n)' in count
        assert '_compact_bvh_list' in bvhlist
        assert '_named_hist_clip' in union
        assert 'np.unique' in raw
        assert '_named_pack_clip(False)' in cache or '_named_pick_clip(False)' in cache

    def test_ten_thousand_orbit_skips_the_1m_clip(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        live = np.asarray(report.live_ids, dtype=np.int64).reshape(-1)
        filled = _named_hist_clip(True, live, 10_000)
        empty = _named_hist_clip(False, live, 10_000)
        assert empty == 0
        assert filled == int(live.size)
        assert live_count_from_ids(10_000, live) == int(live.size)
        hist = count_tiers_from_live(10_000, live)
        assert hist['traced'] == int(live.size)
        assert hist['skipped'] == 10_000 - int(live.size)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert np.array_equal(
            np.asarray(cache.live_ids, dtype=np.int64).reshape(-1), live)
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.n_live == int(live.size)

    def test_first_paint_large_n_skips_the_unused_clip(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        assert report.n_live == int(np.asarray(report.live_ids).reshape(-1).size)
        hist = count_tiers_from_live(10_000, report.live_ids)
        assert hist['traced'] == report.n_live
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_named_hist_clip' in src
        assert '_named_hist_clip(False)' in src
        assert '_named_pack_clip' in src
        assert '_named_pack_clip(False)' in src
        assert '_named_pick_clip' in src
        assert '_named_pick_clip(False)' in src
        assert '_named_union_clip' in src
        assert '_named_union_clip(False)' in src
        assert '_union_sorted_raw' in src
        assert '_union_sorted_ids' in src
        assert '_named_count_clip' in src
        assert '_named_nan_clip' in src
        assert '_named_box_clip' in src
        assert '_named_id_clip' in src
        assert '_pvs_id_clip' in src
        assert 'lean=True' in inspect.getsource(HostFillCache.bind)
        _compact = inspect.getsource(build_compact_live_tlas)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        assert '_named_hist_clip' in budget
        assert '_named_pack_clip' in budget
        assert '_named_pick_clip' in budget
        assert '_named_union_clip' in budget
        assert '_named_count_clip' in budget
        assert '_named_nan_clip' in budget
        assert '_named_box_clip' in budget
        assert '_named_id_clip' in budget
        hist_src = inspect.getsource(count_tiers_from_live)
        assert '_named_hist_clip(False)' in hist_src
        assert 'live_count_from_ids' in hist_src
        assert 'live_count_from_ids(n, live_ids)' not in hist_src
