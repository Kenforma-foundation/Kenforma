"""
tests/test_gpu_1m_pinids_polish.py
==================================
1M unused pin remask / skip after #853.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused pack-id invert. Card-paint still zeros + copies a 1M
pin remask ``pin_near_arr`` never fetches.
``leaves_near_ids`` already named the pin set — shipping
applies those ids and skips that unused remask. Scatter /
``_pin_skip_table(True)`` stays the A/B. Live counts stay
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
    instance_count,
)
from kenforma.gpu.tlas_walk import (
    TlasWalkIndex,
    _apply_pin_ids,
    _pin_skip_table,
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


def _index_for(handle):
    leaf = handle.leaf_pack
    return TlasWalkIndex.from_leaves(
        leaf.mins, leaf.maxs, lean=True,
        pitch=leaf.pitch, half=leaf.half)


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


class TestEmptyMatchesThePinRemask:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_named_ids_match_the_1m_remask(self, n):
        skip = np.ones(n, dtype=bool)
        skip[::5] = False
        ids = np.flatnonzero(skip)[: max(1, n // 8)]
        filled = _pin_skip_table(True, skip, n, ids)
        assert np.array_equal(_apply_pin_ids(skip.copy(), ids, n), filled)
        assert int(_pin_skip_table(False, skip, n, ids).size) == 0
        assert int(np.count_nonzero(~filled)) == int(
            live_count_from_skip(filled, n))

    def test_empty_helper_skips_the_remask(self):
        skip = np.array([True, False, True], dtype=bool)
        ids = np.array([0], dtype=np.int64)
        assert int(_pin_skip_table(False, skip, 3, ids).size) == 0
        filled = _pin_skip_table(True, skip, 3, ids)
        assert np.array_equal(filled, np.array([False, False, True]))

    def test_short_skip_still_uses_the_remask(self):
        skip = np.array([True, True], dtype=bool)
        ids = np.array([0, 3], dtype=np.int64)
        filled = _pin_skip_table(True, skip, 4, ids)
        assert np.array_equal(
            filled, np.array([False, True, False, False]))

    def test_named_ids_clip_to_n(self):
        skip = np.ones(4, dtype=bool)
        ids = np.array([-1, 1, 3, 8], dtype=np.int64)
        filled = _pin_skip_table(True, skip, 4, ids)
        assert np.array_equal(
            filled, np.array([True, False, True, False]))


class TestShippingFirstPaintSkipsThePinRemask:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_pin_skip_table)
        apply = inspect.getsource(_apply_pin_ids)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        pin = inspect.getsource(TlasWalkIndex.pin_near_arr)
        assert 'if not want or n < 1:' in helper
        assert 'np.zeros(n, dtype=bool)' in helper
        assert 'out[ids_a[ok]] = False' in apply
        assert '_apply_pin_ids' in cut
        assert 'leaves_near_ids' in cut
        assert 'pin_near_arr(skip, p)' not in cut
        assert 'live_ids=getattr(report, \'live_ids\', None)' in orbit
        assert 'scatter=True' in pin

    def test_ten_thousand_orbit_skip_matches_the_remask(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        index = _index_for(handle)
        pin_ids = index.leaves_near_ids(view.cam_pos)
        skip_a = np.asarray(cache.skip_arr, dtype=bool)
        remasked = index.pin_near_arr(skip_a.copy(), view.cam_pos)
        assert np.array_equal(skip_a, remasked)
        named = _apply_pin_ids(skip_a.copy(), pin_ids, 10_000)
        assert np.array_equal(named, remasked)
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
        index = _index_for(handle)
        pin_ids = index.leaves_near_ids(view.cam_pos)
        remasked = index.pin_near_arr(
            np.asarray(skip, dtype=bool).copy(), view.cam_pos)
        assert np.array_equal(np.asarray(skip, dtype=bool), remasked)
        named = _apply_pin_ids(
            np.asarray(skip, dtype=bool).copy(), pin_ids, 10_000)
        assert np.array_equal(named, remasked)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_apply_pin_ids' in src
        assert 'pin_near_arr(skip, p)' not in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src
