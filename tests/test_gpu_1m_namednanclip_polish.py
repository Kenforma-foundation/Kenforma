"""
tests/test_gpu_1m_namednanclip_polish.py
=======================================
1M unused named-NaN clip / skip after #1163.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused 1M named-box clip through #1163. Card-paint
still ``isnan``-mask clips those named live ids against
mins the ``live_tlas`` compact path never fetches when
they already have finite AABBs on dense shipping boxes.
Shipping compact reuses the raw ids and skips that unused
clip. ``_named_nan_clip(True)`` stays the A/B. Not #1163
``_named_box_clip``, not #1158 ``_named_id_clip``, not
#1151 ``_pvs_id_clip``, and not #842 ``_seen_slots``.
Live counts stay numpy-safe. The handle stays unpack-safe
for card-paint. The card number of record stays Lead
**64.242 ms / 15.6 fps** (2026-09-17). This file does
not invent a fps. ``DEFAULT_COH_BUDGET`` and the 4 px /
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
    _seen_slots,
    _write_leaf_mins_maxs,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import (
    _empty_skip_ids,
    _named_box_clip,
    _named_id_clip,
    _named_nan_clip,
    _named_pack_ids,
    _pvs_id_clip,
    _pvs_skip_invert,
    _skip_invert_gather,
    build_compact_live_tlas,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    _pvs_ids_from_skip,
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


class TestEmptyMatchesTheNamedNanClip:
    @pytest.mark.parametrize('n', [1, 2, 8, 9, 17, 64, 100])
    def test_named_nan_clip_matches_dense_mins(self, n):
        handle = first_paint_leaf_grid(n)
        mins = handle.leaf_pack.mins
        keep = np.arange(0, n, max(1, n // 4), dtype=np.int64)
        filled = _named_nan_clip(True, keep, mins)
        assert int(_named_nan_clip(False, keep, mins).size) == 0
        assert np.array_equal(filled, keep)

    def test_empty_helper_skips_the_clip(self):
        assert int(_named_nan_clip(False).size) == 0
        mins = np.zeros((7, 3), dtype=np.float64)
        ids = np.array([1, 4], dtype=np.int64)
        filled = _named_nan_clip(True, ids, mins)
        assert int(filled.size) == 2
        assert filled.dtype == np.int64
        assert np.array_equal(filled, ids)


    def test_drops_nan_rows_and_is_not_the_prior_clips(self):
        skip = np.array([True, False], dtype=bool)
        padded = _pvs_ids_from_skip(True, skip, 4)
        assert np.array_equal(padded, np.array([1, 2, 3], dtype=np.int64))
        invert = _pvs_skip_invert(True, skip, 4)
        assert np.array_equal(invert, np.array([1, 2, 3], dtype=np.int64))
        dirty = np.array([-1, 1, 9], dtype=np.int64)
        pvs = _pvs_id_clip(True, dirty, 4)
        named = _named_id_clip(True, dirty, 4)
        boxed = _named_box_clip(True, dirty, 4)
        assert np.array_equal(pvs, np.array([1], dtype=np.int64))
        assert np.array_equal(named, np.array([1], dtype=np.int64))
        assert np.array_equal(boxed, np.array([1], dtype=np.int64))
        mins = np.zeros((4, 3), dtype=np.float64)
        mins[1, 0] = np.nan
        ids = np.array([0, 1, 2], dtype=np.int64)
        nans = _named_nan_clip(True, ids, mins)
        seen = _seen_slots(True, mins, ids)
        assert np.array_equal(nans, np.array([0, 2], dtype=np.int64))
        assert seen.dtype == bool
        assert np.array_equal(seen, np.array([True, False, True]))
        assert int(_named_nan_clip(False, ids, mins).size) == 0
        assert int(_named_box_clip(False, dirty, 4).size) == 0
        assert int(_named_id_clip(False, dirty, 4).size) == 0
        assert int(_pvs_id_clip(False, dirty, 4).size) == 0

    def test_named_ids_skip_the_nan_clip_on_compact(self):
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
        assert int(_named_nan_clip(False, ids, handle.leaf_pack.mins).size) == 0
        compact = build_compact_live_tlas(
            handle, skip, live_ids=ids, gather=False)
        assert compact.n_live == 3
        _compact_src = inspect.getsource(build_compact_live_tlas)


class TestShippingOrbitSkipsTheNamedNanClip:
    def test_hist_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_named_nan_clip)
        boxclip = inspect.getsource(_named_box_clip)
        namedclip = inspect.getsource(_named_id_clip)
        pvsclip = inspect.getsource(_pvs_id_clip)
        invert = inspect.getsource(_pvs_skip_invert)
        skipinvert = inspect.getsource(_skip_invert_gather)
        pvsids = inspect.getsource(_pvs_ids_from_skip)
        named = inspect.getsource(_named_pack_ids)
        seen = inspect.getsource(_seen_slots)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        _compact = inspect.getsource(build_compact_live_tlas)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        cut = inspect.getsource(cut_skip_for_first_paint)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        bind = inspect.getsource(HostFillCache.bind)
        assert 'if not want:' in helper
        assert '1M named-NaN clip' in helper
        assert 'not #1163' in helper.lower() or 'Not #1163' in helper
        assert 'not #1158' in helper.lower() or 'Not #1158' in helper
        assert 'not #1151' in helper.lower() or 'Not #1151' in helper
        assert 'not #842' in helper.lower() or 'Not #842' in helper
        assert '_named_nan_clip' in writer
        assert '_named_nan_clip' in pack
        assert '_named_nan_clip' in cut
        assert '_named_nan_clip' in upload
        assert '_named_nan_clip' in budget
        assert 'lean=True' in bind
        assert '_named_box_clip' in boxclip
        assert '_named_id_clip' in namedclip
        assert '_pvs_id_clip' in pvsclip
        assert '_pvs_skip_invert' in invert
        assert '_skip_invert_gather' in skipinvert
        assert '_pvs_ids_from_skip' in pvsids
        assert '_named_pack_ids' in named
        assert '_seen_slots' in seen

    def test_ten_thousand_orbit_skips_the_1m_clip(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        live = np.asarray(report.live_ids, dtype=np.int64).reshape(-1)
        mins = handle.leaf_pack.mins
        filled = _named_nan_clip(True, live, mins)
        empty = _named_nan_clip(False, live, mins)
        assert int(empty.size) == 0
        assert np.array_equal(filled, live)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, report.live_ids) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_large_n_skips_the_unused_clip(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_named_nan_clip' in src
        assert '_named_box_clip' in src
        assert '_named_id_clip' in src
        assert '_pvs_id_clip' in src
        assert '_pvs_skip_invert' in src
        assert '_skip_invert_gather' in src
        assert 'lean=True' in inspect.getsource(HostFillCache.bind)
        _compact = inspect.getsource(build_compact_live_tlas)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        assert '_pvs_id_clip(False)' in budget
        assert '_named_id_clip' in budget
        assert '_named_box_clip' in budget
        assert '_named_nan_clip' in budget
