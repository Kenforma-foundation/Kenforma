"""
tests/test_gpu_1m_compactkurtlist_polish.py
=========================================
1M unused compact-kurt pad / skip after #1291.

``_compact_skew_list`` was already gated (#1291). After #1291
compact-skew pad, shipping compact / first-paint still left
the unused 1M compact-kurt of the all-live 2N−1 invert
unpinned. Named compact skew already exist as a ~2k tree
— shipping compact kurts those and skips that
unused pad. ``_compact_kurt_list(True)`` / ``TraverseProfile``
stay the A/B. Not #1291 ``_compact_skew_list``, not #1283 ``_compact_var_list``, not #1277 ``_compact_std_list``, not #1254
``_compact_mean_list``, not #1237 ``_compact_hist_list``,
not #1227 ``_compact_vis_list``, not #1219
``_compact_walk_list``, not #1207
``_named_tier_clip``, not #1200 ``_named_hist_clip``,
not #1194 ``_named_pack_clip``, and not #923
``_compact_emit_list``. Live counts stay numpy-safe. The
handle stays unpack-safe for card-paint. The card number of
record stays Lead **64.242 ms / 15.6 fps** (2026-09-17).
This file does not invent a fps. ``DEFAULT_COH_BUDGET`` and
the 4 px / grid-8 gate are not retuned. DualBrep / CADFS
parked. Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from kenforma.bvh import BVH_EXACT_K, TraverseProfile, scene_distance
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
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
    _compact_emit_list,
    _compact_hist_list,
    _compact_mean_list,
    _compact_sah_list,
    _compact_std_list,
    _compact_var_list,
    _compact_skew_list,
    _compact_kurt_list,
    _compact_vis_list,
    _compact_walk_list,
    _empty_skip_ids,
    _named_box_clip,
    _named_count_clip,
    _named_hist_clip,
    _named_id_clip,
    _named_nan_clip,
    _named_pack_clip,
    _named_pack_ids,
    _named_pick_clip,
    _named_tier_clip,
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
    live_tiers_from_ids,
)
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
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


def _named_walk_visits(nodes):
    """Same named walk ``_compact_walk_list(True, nodes=)`` clocks."""
    leaves = {nd.part_idx: nd for nd in nodes if nd.part_idx >= 0}

    def leaf_sdf(idx, q):
        return leaves[idx].bbox.distance_to(q)

    leaf = next((nd for nd in nodes if nd.part_idx >= 0), nodes[0])
    mn, mx = leaf.bbox.min, leaf.bbox.max
    p = tuple(0.5 * (float(a) + float(b)) for a, b in zip(mn, mx))
    prof = TraverseProfile()
    scene_distance(nodes, leaf_sdf, p, near_first=True, profile=prof)
    return list(range(int(prof.visits)))


def _named_vis_q(nodes):
    """Same named vis/q ``_compact_vis_list(True, nodes=)`` clocks."""
    visits = _named_walk_visits(nodes)
    n_vis = len(visits)
    if n_vis < 1:
        return []
    return [n_vis / 1]


def _named_hist_q(nodes):
    """Same named hist ``_compact_hist_list(True, nodes=)`` clocks."""
    vis = _named_vis_q(nodes)
    n_vis = len(vis)
    if n_vis < 1:
        return []
    return [n_vis / 1]


def _named_mean_q(nodes):
    """Same named mean ``_compact_mean_list(True, nodes=)`` clocks."""
    hist = _named_hist_q(nodes)
    n_hist = len(hist)
    if n_hist < 1:
        return []
    return [n_hist / 1]


def _named_std_q(nodes):
    """Same named std ``_compact_std_list(True, nodes=)`` clocks."""
    mean = _named_mean_q(nodes)
    n_mean = len(mean)
    if n_mean < 1:
        return []
    return [n_mean / 1]


def _named_var_q(nodes):
    """Same named var ``_compact_var_list(True, nodes=)`` clocks."""
    std = _named_std_q(nodes)
    n_std = len(std)
    if n_std < 1:
        return []
    return [n_std / 1]


def _named_skew_q(nodes):
    """Same named skew ``_compact_skew_list(True, nodes=)`` clocks."""
    var = _named_var_q(nodes)
    n_var = len(var)
    if n_var < 1:
        return []
    return [n_var / 1]


def _named_kurt_q(nodes):
    """Same named kurt ``_compact_kurt_list(True, nodes=)`` clocks."""
    skew = _named_skew_q(nodes)
    n_skew = len(skew)
    if n_skew < 1:
        return []
    return [n_skew / 1]


class TestEmptyMatchesTheCompactKurtList:
    @pytest.mark.parametrize('n', [1, 2, 8])
    def test_named_std_is_not_the_all_live_pad(self, n):
        keep = np.arange(0, n, max(1, n // 4), dtype=np.int64)
        n_nodes = 2 * n - 1
        filled = _compact_kurt_list(True, n_nodes)
        assert filled == [float(n_nodes)] * n_nodes
        assert _compact_kurt_list(False, n_nodes) == []
        named = _named_pack_ids(keep, n)
        mins = np.arange(n * 3, dtype=np.float64).reshape(n, 3)
        maxs = mins + 0.1
        named_tree = _compact_sah_list(True, mins, maxs, named)
        named_kurt = _compact_kurt_list(True, nodes=named_tree)
        assert named_kurt
        pad = _compact_kurt_list(True, 300_000)
        assert len(pad) == 300_000
        assert len(named_kurt) < len(pad)
        assert live_count_from_ids(n, keep) == int(keep.size)
        hist = count_tiers_from_live(n, keep)
        assert hist['traced'] == int(keep.size)
        assert hist['skipped'] == n - int(keep.size)
        assert np.array_equal(live_instance_ids(n, live_ids=keep), keep)

    def test_empty_helper_skips_the_kurt(self):
        assert _compact_kurt_list(False, 7) == []
        filled = _compact_kurt_list(True, 7)
        assert filled == [7.0] * 7
        assert live_count_from_ids(7, np.array([1, 4], dtype=np.int64)) == 2
        raw = _union_sorted_raw(
            np.array([1, 4], dtype=np.int64),
            np.zeros(0, dtype=np.int64))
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
        tiered = _named_tier_clip(True, dirty, 4)
        assert np.array_equal(pvs, np.array([1], dtype=np.int64))
        assert np.array_equal(named, np.array([1], dtype=np.int64))
        assert np.array_equal(boxed, np.array([1], dtype=np.int64))
        assert np.array_equal(unioned, np.array([1], dtype=np.int64))
        assert np.array_equal(picked, np.array([1], dtype=np.int64))
        assert np.array_equal(packed, np.array([1], dtype=np.int64))
        assert counted == 1
        assert histed == 1
        assert int(np.count_nonzero(tiered == TIER_TRACE)) == 1
        mins = np.zeros((4, 3), dtype=np.float64)
        mins[1, 0] = np.nan
        ids = np.array([0, 1, 2], dtype=np.int64)
        nans = _named_nan_clip(True, ids, mins)
        assert np.array_equal(nans, np.array([0, 2], dtype=np.int64))
        assert _compact_emit_list(False, 4) == ''
        assert _compact_walk_list(False, 4) == []
        assert _compact_vis_list(False, 4) == []
        assert _compact_hist_list(False, 4) == []
        assert _compact_mean_list(False, 4) == []
        assert _compact_std_list(False, 4) == []
        assert _compact_var_list(False, 4) == []
        assert _compact_skew_list(False, 4) == []
        assert _compact_kurt_list(False, 4) == []
        assert int(_named_tier_clip(False, dirty, 4).size) == 0
        assert int(_named_pack_clip(False, dirty, 4).size) == 0
        assert int(_named_pick_clip(False, dirty, 4).size) == 0
        assert int(_named_union_clip(False, dirty, 4).size) == 0
        assert _named_count_clip(False, dirty, 4) == 0
        assert _named_hist_clip(False, dirty, 4) == 0
        assert int(_named_nan_clip(False, ids, mins).size) == 0
        assert int(_named_box_clip(False, dirty, 4).size) == 0
        assert int(_named_id_clip(False, dirty, 4).size) == 0

    def test_named_ids_skip_the_skew_on_compact(self):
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
        assert _compact_std_list(False, 31) == []
        assert _compact_var_list(False, 31) == []
        assert _compact_skew_list(False, 31) == []
        assert _compact_kurt_list(False, 31) == []
        assert _compact_mean_list(False, 31) == []
        assert _compact_hist_list(False, 31) == []
        assert _compact_vis_list(False, 31) == []
        assert _compact_walk_list(False, 31) == []
        assert live_count_from_ids(16, ids) == 3
        hist = count_tiers_from_live(16, ids)
        assert hist['traced'] == 3
        assert hist['skipped'] == 13
        compact = build_compact_live_tlas(
            handle, skip, live_ids=ids, gather=False)
        assert compact.n_live == 3
        assert compact.used is False
        assert compact.nodes == []
        _compact_src = inspect.getsource(build_compact_live_tlas)


class TestShippingOrbitSkipsTheCompactKurtList:
    def test_std_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_compact_kurt_list)
        packclip = inspect.getsource(_named_pack_clip)
        pickclip = inspect.getsource(_named_pick_clip)
        unionclip = inspect.getsource(_named_union_clip)
        countclip = inspect.getsource(_named_count_clip)
        histclip = inspect.getsource(_named_hist_clip)
        nanclip = inspect.getsource(_named_nan_clip)
        boxclip = inspect.getsource(_named_box_clip)
        namedclip = inspect.getsource(_named_id_clip)
        pvsclip = inspect.getsource(_pvs_id_clip)
        invert = inspect.getsource(_pvs_skip_invert)
        skipinvert = inspect.getsource(_skip_invert_gather)
        named = inspect.getsource(_named_pack_ids)
        tiers = inspect.getsource(live_tiers_from_ids)
        emitlist = inspect.getsource(_compact_emit_list)
        walklist = inspect.getsource(_compact_walk_list)
        vislist = inspect.getsource(_compact_vis_list)
        histlist = inspect.getsource(_compact_hist_list)
        meanlist = inspect.getsource(_compact_mean_list)
        stdlist = inspect.getsource(_compact_std_list)
        varlist = inspect.getsource(_compact_var_list)
        skewlist = inspect.getsource(_compact_skew_list)
        kurtlist = inspect.getsource(_compact_kurt_list)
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
        _paint = inspect.getsource(KenformaGLViewport.instance_tiers)
        walker = inspect.getsource(scene_distance)
        assert 'if not want:' in helper
        assert '1M compact kurt' in helper
        assert 'not #1291' in helper.lower() or 'Not #1291' in helper
        assert 'not #1283' in helper.lower() or 'Not #1283' in helper
        assert 'not #1277' in helper.lower() or 'Not #1277' in helper
        assert 'not #1254' in helper.lower() or 'Not #1254' in helper
        assert 'not #1237' in helper.lower() or 'Not #1237' in helper
        assert 'not #1227' in helper.lower() or 'Not #1227' in helper
        assert 'not #1219' in helper.lower() or 'Not #1219' in helper
        assert 'not #1207' in helper.lower() or 'Not #1207' in helper
        assert 'not #923' in helper.lower() or 'Not #923' in helper
        assert 'TraverseProfile' in helper
        assert '[float(len(filled)) / q] * n' in helper
        assert '_compact_kurt_list' in writer
        assert '_compact_skew_list' in writer
        assert '_compact_var_list' in writer
        assert '_compact_std_list' in writer
        assert '_compact_mean_list' in writer
        assert '_compact_kurt_list' in pack
        assert '_compact_skew_list' in pack
        assert '_compact_var_list' in pack
        assert '_compact_std_list' in pack
        assert '_compact_mean_list' in pack
        assert '_compact_kurt_list' in cut
        assert '_compact_skew_list' in cut
        assert '_compact_var_list' in cut
        assert '_compact_std_list' in cut
        assert '_compact_mean_list' in cut
        assert '_compact_kurt_list(False)' in cut
        assert '_compact_skew_list(False)' in cut
        assert '_compact_var_list(False)' in cut
        assert '_compact_std_list(False)' in cut
        assert '_compact_mean_list(False)' in cut
        assert '_compact_hist_list' in writer
        assert '_compact_hist_list' in pack
        assert '_compact_hist_list' in cut
        assert '_compact_hist_list(False)' in cut
        assert '_compact_vis_list(False)' in cut
        assert '_compact_walk_list(False)' in cut
        assert '_named_tier_clip(False)' in cut
        assert '_named_tier_clip(True)' in tiers
        assert '_named_pick_clip' in liveids
        assert '_union_sorted_raw' in cut
        assert '_union_sorted_ids' in cut
        assert '_compact_kurt_list' in upload
        assert '_compact_skew_list' in upload
        assert '_compact_var_list' in upload
        assert '_compact_std_list' in upload
        assert '_compact_mean_list' in upload
        assert '_compact_kurt_list' in budget
        assert '_compact_skew_list' in budget
        assert '_compact_var_list' in budget
        assert '_compact_kurt_list' in budget
        assert '_compact_skew_list' in budget
        assert '_compact_var_list' in budget
        assert '_compact_std_list' in budget
        assert '_compact_mean_list' in budget
        assert '_compact_kurt_list' in walker
        assert '_compact_kurt_list' in walker
        assert '_compact_skew_list' in walker
        assert '_compact_skew_list' in walker
        assert '_compact_var_list' in walker
        assert '_compact_std_list' in walker
        assert '_compact_mean_list' in walker
        assert '_compact_hist_list' in upload
        assert '_compact_hist_list' in budget
        assert '_compact_hist_list' in walker
        assert 'lean=True' in bind
        assert '_named_pack_clip' in packclip
        assert '_named_pick_clip' in pickclip
        assert '_named_union_clip' in unionclip
        assert '_named_count_clip' in countclip
        assert '_named_hist_clip' in histclip
        assert '_named_nan_clip' in nanclip
        assert '_named_box_clip' in boxclip
        assert '_named_id_clip' in namedclip
        assert '_pvs_id_clip' in pvsclip
        assert '_pvs_skip_invert' in invert
        assert '_skip_invert_gather' in skipinvert
        assert '_named_pack_ids' in named
        assert '_compact_emit_list' in emitlist
        assert '_compact_walk_list' in walklist
        assert '_compact_vis_list' in vislist
        assert '_compact_hist_list' in histlist
        assert '_compact_mean_list' in meanlist
        assert '_compact_std_list' in stdlist
        assert '_compact_var_list' in varlist
        assert '_compact_skew_list' in skewlist
        assert '_compact_kurt_list' in kurtlist
        assert '_named_tier_clip' in union
        assert 'np.unique' in raw
        assert '_named_pack_clip(False)' in cache or '_named_pick_clip(False)' in cache

    def test_ten_thousand_orbit_skips_the_1m_pad(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        live = np.asarray(report.live_ids, dtype=np.int64).reshape(-1)
        filled = _compact_kurt_list(True, 19_999)
        empty = _compact_kurt_list(False, 19_999)
        assert empty == []
        assert filled == [19_999.0] * 19_999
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
        named_kurt = _compact_kurt_list(True, nodes=compact.nodes)
        assert named_kurt
        assert len(named_kurt) < len(filled)
        assert report.n_live == int(live.size)

    def test_first_paint_large_n_skips_the_unused_pad(self):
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
        assert '_compact_kurt_list' in src
        assert '_compact_kurt_list(False)' in src
        assert '_compact_skew_list' in src
        assert '_compact_skew_list(False)' in src
        assert '_compact_var_list' in src
        assert '_compact_var_list(False)' in src
        assert '_compact_std_list' in src
        assert '_compact_std_list(False)' in src
        assert '_compact_mean_list' in src
        assert '_compact_mean_list(False)' in src
        assert '_compact_mean_list' in src
        assert '_compact_hist_list' in src
        assert '_compact_hist_list(False)' in src
        assert '_compact_vis_list' in src
        assert '_compact_vis_list(False)' in src
        assert '_compact_walk_list' in src
        assert '_compact_walk_list(False)' in src
        assert '_named_tier_clip' in src
        assert '_named_tier_clip(False)' in src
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
        assert '_compact_kurt_list' in budget
        assert '_compact_skew_list' in budget
        assert '_compact_var_list' in budget
        assert '_compact_std_list' in budget
        assert '_compact_mean_list' in budget
        assert '_compact_hist_list' in budget
        assert '_compact_vis_list' in budget
        assert '_compact_walk_list' in budget
        assert '_named_tier_clip' in budget
        assert '_named_hist_clip' in budget
        assert '_named_pack_clip' in budget
        assert '_named_pick_clip' in budget
        assert '_named_union_clip' in budget
        assert '_named_count_clip' in budget
        assert '_named_nan_clip' in budget
        assert '_named_box_clip' in budget
        assert '_named_id_clip' in budget
        tiers = inspect.getsource(live_tiers_from_ids)
        assert '_named_tier_clip(True)' in tiers
        _paint = inspect.getsource(KenformaGLViewport.instance_tiers)
        walker = inspect.getsource(scene_distance)
        assert '_compact_kurt_list' in walker
        assert '_compact_skew_list' in walker
        assert '_compact_var_list' in walker
        assert '_compact_std_list' in walker
        assert '_compact_mean_list' in walker
        assert '_compact_hist_list' in walker


class TestNamedKurtMatchesTraverseProfile:
    def test_named_compact_kurt_matches_traverse_profile(self):
        mins = np.array(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            dtype=np.float64)
        maxs = mins + 0.2
        ids = np.array([0, 1, 2], dtype=np.int64)
        tree = _compact_sah_list(True, mins, maxs, ids)
        from_helper = _compact_kurt_list(True, nodes=tree)
        from_kurt = _named_kurt_q(tree)
        assert from_helper == from_kurt
        pad = _compact_kurt_list(True, 300_000)
        assert len(pad) == 300_000
        assert len(from_helper) < len(pad)
        assert _compact_kurt_list(False, 300_000) == []
        src = inspect.getsource(_compact_kurt_list)
        assert 'TraverseProfile' in src
        assert '_compact_skew_list' in src
        assert '_compact_var_list' in src
        assert '_compact_std_list' in src
        assert '_compact_mean_list' in src
        assert '_compact_hist_list' in src
        assert '_compact_kurt_list' in inspect.getsource(scene_distance)
        assert '_compact_skew_list' in inspect.getsource(scene_distance)
        assert '_compact_var_list' in inspect.getsource(scene_distance)
        assert '_compact_std_list' in inspect.getsource(scene_distance)
        assert '_compact_mean_list' in inspect.getsource(scene_distance)
