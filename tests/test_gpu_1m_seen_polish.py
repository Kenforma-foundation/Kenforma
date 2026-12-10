"""
tests/test_gpu_1m_seen_polish.py
================================
1M unused NaN-seen gather / skip after #835.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused parts fill. Card-paint still ``isnan``-gathered a 1M
first-column hole mask the compact live TLAS never fetches.
Cheap-grid boxes are dense — shipping live budget skips
that unused gather. Scatter / ``seen=True`` stays the A/B.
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
    _cheap_grid_boxes_are_dense,
    _seen_slots,
    apply_live_budget_arr,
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
        assert _cheap_grid_boxes_are_dense(handle) is True
        with pytest.raises(TypeError):
            iter(handle)
        with pytest.raises(TypeError):
            handle[0]
        with pytest.raises(TypeError):
            pack_lod_cut(handle)


class TestEmptyMatchesTheSeenGather:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_empty_matches_the_1m_gather(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        boxes = (handle.leaf_pack.mins, handle.leaf_pack.maxs)
        skip = np.zeros(n, dtype=bool)
        filled = apply_live_budget_arr(
            handle, view, skip, boxes=boxes, seen=True)
        empty = apply_live_budget_arr(
            handle, view, skip, boxes=boxes, seen=False)
        assert np.array_equal(filled, empty)
        assert int(live_count_from_skip(empty, n)) == min(
            n, FIRST_PAINT_LOD_MAX_LIVE)

    def test_empty_seen_helper_skips_the_mask(self):
        mins = np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]], dtype=np.float64)
        assert int(_seen_slots(False, mins).size) == 0
        seen = _seen_slots(True, mins)
        assert int(seen.size) == 2
        assert bool(np.all(seen))

    def test_general_nan_holes_still_use_the_gather(self):
        mins = np.array(
            [[0.0, 0.0, 0.0], [np.nan, np.nan, np.nan], [2.0, 2.0, 2.0]],
            dtype=np.float64)
        maxs = mins + 0.5
        maxs[1] = np.nan
        seen = _seen_slots(True, mins)
        assert np.array_equal(seen, np.array([True, False, True]))
        ids = np.array([0, 1], dtype=np.int64)
        assert np.array_equal(
            _seen_slots(True, mins, ids), np.array([True, False]))


class TestShippingFirstPaintSkipsTheSeenGather:
    def test_apply_live_budget_is_the_ab(self):
        src = inspect.getsource(apply_live_budget_arr)
        helper = inspect.getsource(_seen_slots)
        cut = inspect.getsource(cut_skip_for_first_paint)
        assert 'seen: bool | None = None' in src
        assert '_seen_slots' in src
        assert 'if not want:' in helper
        assert 'seen=not (leaf is not None or pack is not None)' in cut
        assert 'seen=True)' not in cut
        assert 'seen=True,' not in cut

    def test_ten_thousand_orbit_skip_mask_matches_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        boxes = (handle.leaf_pack.mins, handle.leaf_pack.maxs)
        skip_in = np.zeros(10_000, dtype=bool)
        assert np.array_equal(
            apply_live_budget_arr(
                handle, view, skip_in, boxes=boxes, seen=True),
            apply_live_budget_arr(
                handle, view, skip_in, boxes=boxes, seen=False))
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        assert cache.compact is not None and cache.compact.used
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert live_count_from_ids(10_000, report.live_ids) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_large_n_skips_the_unused_gather(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_seen_slots' in inspect.getsource(apply_live_budget_arr)
        assert 'seen=True)' not in src
        assert 'seen=True,' not in src
        assert 'seen=not (leaf is not None or pack is not None)' in src
