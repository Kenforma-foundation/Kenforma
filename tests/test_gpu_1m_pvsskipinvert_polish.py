"""
tests/test_gpu_1m_pvsskipinvert_polish.py
========================================
1M unused PVS-skip invert / skip after #1137.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused 1M skip-invert gather through #1137. Card-paint
still ``flatnonzero(~skip)`` a 1M PVS-skip invert the
``live_tlas`` budget never fetches when lattice-visible
ids are already named. Shipping budget reuses those ids
and skips that unused invert. ``_pvs_skip_invert(True)``
stays the A/B. Not #1137 ``_skip_invert_gather``, not
#865 ``_pvs_ids_from_skip``, and not #878
``_pvs_skip_table``. Live counts stay numpy-safe. The
handle stays unpack-safe for card-paint. The card number
of record stays Lead **64.242 ms / 15.6 fps**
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
    _write_leaf_mins_maxs,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import (
    _empty_skip_ids,
    _named_pack_ids,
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


class TestEmptyMatchesThePvsSkipInvert:
    @pytest.mark.parametrize('n', [1, 2, 8, 9, 17, 64, 100])
    def test_named_invert_matches_flatnonzero(self, n):
        skip = np.ones(n, dtype=bool)
        keep = np.arange(0, n, max(1, n // 4), dtype=np.int64)
        skip[keep] = False
        filled = _pvs_skip_invert(True, skip, n)
        assert int(_pvs_skip_invert(False, skip, n).size) == 0
        assert np.array_equal(filled, np.flatnonzero(~skip))
        assert np.array_equal(filled, keep)

    def test_empty_helper_skips_the_invert(self):
        assert int(_pvs_skip_invert(False).size) == 0
        skip = np.ones(7, dtype=bool)
        skip[[1, 4]] = False
        filled = _pvs_skip_invert(True, skip, 7)
        assert int(filled.size) == 2
        assert filled.dtype == np.int64
        assert np.array_equal(filled, np.array([1, 4], dtype=np.int64))

    def test_empty_or_missing_skip_is_not_the_889_pad(self):
        assert int(_pvs_skip_invert(True, None, 8).size) == 0
        assert int(_pvs_skip_invert(True, np.zeros(0, dtype=bool), 8).size) == 0
        empty = _empty_skip_ids(True, 8)
        assert int(empty.size) == 8

    def test_is_not_the_865_short_skip_pad(self):
        skip = np.array([True, False], dtype=bool)
        padded = _pvs_ids_from_skip(True, skip, 4)
        assert np.array_equal(padded, np.array([1, 2, 3], dtype=np.int64))
        named = _pvs_skip_invert(True, skip, 4)
        assert np.array_equal(named, np.array([1, 2, 3], dtype=np.int64))
        assert int(_pvs_skip_invert(False, skip, 4).size) == 0

    def test_named_ids_skip_the_invert_on_budget(self):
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
        assert int(_pvs_skip_invert(False, skip, 16).size) == 0
        compact = build_compact_live_tlas(
            handle, skip, live_ids=ids, gather=False)
        assert compact.n_live == 3


class TestShippingOrbitSkipsThePvsSkipInvert:
    def test_hist_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_pvs_skip_invert)
        skipinvert = inspect.getsource(_skip_invert_gather)
        pvsids = inspect.getsource(_pvs_ids_from_skip)
        named = inspect.getsource(_named_pack_ids)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        _compact = inspect.getsource(build_compact_live_tlas)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        cut = inspect.getsource(cut_skip_for_first_paint)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        bind = inspect.getsource(HostFillCache.bind)
        assert 'if not want:' in helper
        assert '1M PVS-skip invert' in helper
        assert 'not #1137' in helper.lower() or 'Not #1137' in helper
        assert 'not #865' in helper.lower() or 'Not #865' in helper
        assert 'not #878' in helper.lower() or 'Not #878' in helper
        assert '_pvs_skip_invert' in budget
        assert '_pvs_skip_invert(False)' in budget
        assert '_named_pack_ids' in budget
        assert '_pvs_ids_from_skip' in budget
        assert '_pvs_skip_invert' in writer
        assert '_pvs_skip_invert' in pack
        assert '_pvs_skip_invert' in cut
        assert '_pvs_skip_invert' in upload
        assert 'lean=True' in bind
        assert '_skip_invert_gather' in skipinvert
        assert '_pvs_ids_from_skip' in pvsids
        assert '_named_pack_ids' in named

    def test_ten_thousand_orbit_skips_the_1m_invert(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.live_ids is not None
        live = _named_pack_ids(report.live_ids, 10_000)
        skip_a = np.ones(10_000, dtype=bool)
        skip_a[live] = False
        filled = _pvs_skip_invert(True, skip_a, 10_000)
        empty = _pvs_skip_invert(False, skip_a, 10_000)
        assert int(empty.size) == 0
        assert np.array_equal(filled, live)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert live_count_from_ids(10_000, report.live_ids) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_large_n_skips_the_unused_invert(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_pvs_skip_invert' in src
        assert '_skip_invert_gather' in src
        assert 'lean=True' in inspect.getsource(HostFillCache.bind)
        budget = inspect.getsource(_apply_live_budget_with_ids)
        assert '_pvs_skip_invert(False)' in budget
        assert '_named_pack_ids' in budget
        assert '_pvs_ids_from_skip(True' in budget
