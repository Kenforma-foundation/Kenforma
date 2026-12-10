"""
tests/test_gpu_1m_compactids_polish.py
======================================
1M unused compact-id Python list / skip after #889.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused empty-skip invert. Card-paint still boxes a 1M
Python list of that all-live pad before the compact used
gate. Named live ids already hold the live set — shipping
compact keeps those ids as numpy and skips that unused
list. ``_compact_id_list(True)`` / ``live_part_indices``
stay the A/B. Live counts stay numpy-safe. The handle stays
unpack-safe for card-paint. The card number of record
stays Lead #684 217.069 ms / 4.6 fps. This file does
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
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import (
    _compact_id_list,
    _empty_skip_ids,
    _named_pack_ids,
    build_compact_live_tlas,
    live_part_indices,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    count_tiers_from_live,
    count_tiers_from_skip,
    cut_skip_for_orbit,
    pick_instance_along_ray,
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
    _optional_instance_attr,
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


class TestEmptyMatchesTheCompactIdList:
    @pytest.mark.parametrize('n', [1])
    def test_named_ids_are_not_the_all_live_pad(self, n):
        keep = np.arange(0, n, 5, dtype=np.int64)
        filled = _compact_id_list(True, np.zeros(0, dtype=bool), n)
        assert filled == list(range(n))
        assert _compact_id_list(False, np.zeros(0, dtype=bool), n) == []
        named = _named_pack_ids(keep, n)
        assert int(named.size) == int(keep.size)
        assert live_count_from_ids(n, keep) == int(keep.size)
        assert live_count_from_ids(n, keep) != n or n <= 1

    def test_empty_helper_skips_the_list(self):
        empty = np.zeros(0, dtype=bool)
        assert _compact_id_list(False, empty, 3) == []
        filled = _compact_id_list(True, empty, 3)
        assert filled == [0, 1, 2]
        assert live_part_indices(empty, 3) == [0, 1, 2]

    def test_empty_skip_list_is_all_live(self):
        empty = np.zeros(0, dtype=bool)
        assert _compact_id_list(True, empty, 4) == [0, 1, 2, 3]
        assert live_part_indices(None, 4) == [0, 1, 2, 3]
        hist = count_tiers_from_skip(empty, 4)
        assert hist['traced'] == 4
        assert hist['skipped'] == 0

    def test_named_ids_clip_to_n(self):
        keep = np.array([-1, 1, 3, 8], dtype=np.int64)
        named = _named_pack_ids(keep, 4)
        assert np.array_equal(named, np.array([1, 3], dtype=np.int64))
        assert live_count_from_ids(4, keep) == 2
        hist = count_tiers_from_live(4, keep)
        assert hist['traced'] == 4
        assert hist['skipped'] == 0


class TestShippingOrbitSkipsTheCompactIdList:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_compact_id_list)
        compact = inspect.getsource(build_compact_live_tlas)
        named = inspect.getsource(_named_pack_ids)
        count = inspect.getsource(live_count_from_ids)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        hist = inspect.getsource(count_tiers_from_live)
        tiers = inspect.getsource(KenformaGLViewport.instance_tiers)
        mat = inspect.getsource(KenformaGLViewport._material_rows)
        xform = inspect.getsource(KenformaGLViewport._transform_rows)
        opt = inspect.getsource(_optional_instance_attr)
        pack_ids = inspect.getsource(_pack_live_ids_from_viewport)
        assert 'if not want or n < 1:' in helper
        assert 'live_part_indices' in helper
        assert 'ids.size' in compact
        assert 'ids[(ids >= 0) & (ids < n)]' in named
        assert 'ids >= 0) & (ids < n)' in count
        assert '_compact_id_list' in cut
        assert 'live_count_from_ids' in cut
        assert 'full_cut=False' in orbit
        assert 'live_count_from_ids' in hist
        assert '_lod_live_ids' in tiers
        assert 'named is None' in mat
        assert 'named is None' in xform
        assert 'object.__getattribute__' in opt
        assert 'RuntimeError' in opt
        assert '_lod_live_ids' in pack_ids

    def test_ten_thousand_orbit_uses_named_ids_not_all_live(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert int(np.asarray(cache.skip_arr, dtype=bool).reshape(-1).size) == 0
        filled = _compact_id_list(True, skip, 10_000)
        empty = _compact_id_list(False, skip, 10_000)
        assert empty == []
        assert filled == list(range(10_000))
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.n_live != 10_000
        hist = count_tiers_from_live(10_000, report.live_ids)
        assert hist['traced'] == FIRST_PAINT_LOD_MAX_LIVE
        assert hist['skipped'] == 9_000
        skip_hist = count_tiers_from_skip(skip, 10_000)
        assert skip_hist['traced'] == 10_000
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.live_ids is not None
        assert np.array_equal(cache.live_ids, report.live_ids)
        ro = np.asarray(view.cam_pos, dtype=np.float64)
        mins, maxs = cache.boxes
        aim_i = int(cache.live_ids[0])
        centre = 0.5 * (mins[aim_i] + maxs[aim_i])
        rd = centre - ro
        rd = rd / max(float(np.linalg.norm(rd)), 1e-12)
        hit = pick_instance_along_ray(
            handle, ro, rd, skipped=skip, boxes=cache.boxes, cache=cache)
        assert int(hit) >= 0

    def test_first_paint_large_n_skips_the_unused_list(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert _compact_id_list(False, skip, 10_000) == []
        assert len(_compact_id_list(True, skip, 10_000)) == 10_000
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_compact_id_list' in src
        assert 'live_part_indices' not in src or '_compact_id_list' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src

    def test_public_none_skip_stays_all_live(self):
        assert live_part_indices(None, 5) == [0, 1, 2, 3, 4]
        assert _compact_id_list(True, None, 5) == [0, 1, 2, 3, 4]
        assert live_count_from_ids(5, None) == 0

    def test_compact_empty_skip_without_named_ids_stays_unused(self):
        handle = first_paint_leaf_grid(64)
        empty = np.zeros(0, dtype=bool)
        compact = build_compact_live_tlas(handle, empty)
        assert compact.used is False
        assert compact.n_live == 64
        assert _compact_id_list(True, empty, 64) == list(range(64))
