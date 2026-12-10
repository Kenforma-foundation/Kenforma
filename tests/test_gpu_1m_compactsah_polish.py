"""
tests/test_gpu_1m_compactsah_polish.py
=====================================
1M unused compact-SAH of the all-live AABB pad / skip after #901.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused compact-box list. Card-paint still SAHed every
instance AABB before the used gate. Named live boxes
already exist as numpy — shipping compact SAHs those live
rows and skips that unused pad. ``_compact_sah_list(True)``
stays the A/B. Live counts stay numpy-safe. The handle
stays unpack-safe for card-paint. The card number of
record stays Lead #684 217.069 ms / 4.6 fps. This file
does not invent a fps. ``DEFAULT_COH_BUDGET`` and the
4 px / grid-8 gate are not retuned. DualBrep / CADFS
parked. Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from kenforma.bvh import AABB, BVH_EXACT_K, BVHBuilder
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
    _compact_box_list,
    _compact_id_list,
    _compact_sah_list,
    _empty_skip_ids,
    _named_pack_ids,
    build_compact_live_tlas,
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


class TestEmptyMatchesTheCompactSah:
    @pytest.mark.parametrize('n', [1, 2, 8])
    def test_named_sah_is_not_the_all_live_pad(self, n):
        keep = np.arange(0, n, 5, dtype=np.int64)
        mins = np.arange(n * 3, dtype=np.float64).reshape(n, 3)
        maxs = mins + 0.1
        filled = _compact_sah_list(True, mins, maxs)
        assert len(filled) == (2 * n - 1 if n >= 1 else 0)
        assert {nd.part_idx for nd in filled if nd.part_idx >= 0} == set(
            range(n))
        assert _compact_sah_list(False, mins, maxs) == []
        named = _named_pack_ids(keep, n)
        named_tree = _compact_sah_list(True, mins, maxs, named)
        assert {nd.part_idx for nd in named_tree if nd.part_idx >= 0} == set(
            int(i) for i in named)
        assert live_count_from_ids(n, keep) == int(keep.size)
        assert live_count_from_ids(n, keep) != n or n <= 1

    def test_empty_helper_skips_the_sah(self):
        mins = np.arange(9, dtype=np.float64).reshape(3, 3)
        maxs = mins + 1.0
        assert _compact_sah_list(False, mins, maxs) == []
        filled = _compact_sah_list(True, mins, maxs)
        assert len(filled) == 5
        assert {nd.part_idx for nd in filled if nd.part_idx >= 0} == {0, 1, 2}

    def test_empty_skip_sah_is_all_live(self):
        handle = first_paint_leaf_grid(4)
        mins, maxs = handle.leaf_pack.mins, handle.leaf_pack.maxs
        filled = _compact_sah_list(True, mins, maxs)
        assert len(filled) == 7
        hist = count_tiers_from_skip(np.zeros(0, dtype=bool), 4)
        assert hist['traced'] == 4
        assert hist['skipped'] == 0

    def test_named_ids_clip_to_n(self):
        keep = np.array([-1, 1, 3, 8], dtype=np.int64)
        mins = np.zeros((4, 3), dtype=np.float64)
        maxs = mins + 1.0
        named = _named_pack_ids(keep, 4)
        tree = _compact_sah_list(True, mins, maxs, keep)
        assert np.array_equal(named, np.array([1, 3], dtype=np.int64))
        assert {nd.part_idx for nd in tree if nd.part_idx >= 0} == {1, 3}
        assert live_count_from_ids(4, keep) == 2
        hist = count_tiers_from_live(4, keep)
        assert hist['traced'] == 4
        assert hist['skipped'] == 0


class TestShippingOrbitSkipsTheCompactSah:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_compact_sah_list)
        compact = inspect.getsource(build_compact_live_tlas)
        builder = inspect.getsource(BVHBuilder.build_from_arrays)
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
        assert 'build_from_arrays' in helper
        assert 'np.arange(n, dtype=np.int64)' in helper
        assert 'build_from_arrays' in compact
        assert 'mins[i].tolist()' not in compact
        assert 'named live boxes stay numpy' in builder.lower() or (
            'skips that unused list' in builder)
        assert '_compact_sah_list' in builder
        assert 'ids[(ids >= 0) & (ids < n)]' in named
        assert 'ids >= 0) & (ids < n)' in count
        assert '_compact_sah_list' in cut
        assert '_compact_box_list' in cut
        assert 'live_count_from_ids' in cut
        assert 'full_cut=False' in orbit
        assert 'live_count_from_ids' in hist
        assert '_lod_live_ids' in tiers
        assert 'named is None' in mat
        assert 'named is None' in xform
        assert 'object.__getattribute__' in opt
        assert 'RuntimeError' in opt
        assert '_lod_live_ids' in pack_ids

    def test_ten_thousand_orbit_uses_named_sah_not_all_live(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert int(np.asarray(cache.skip_arr, dtype=bool).reshape(-1).size) == 0
        mins, maxs = cache.boxes
        empty = _compact_sah_list(False, mins, maxs)
        assert empty == []
        filled = _compact_sah_list(True, mins, maxs)
        assert len(filled) == 19_999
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
        named_tree = _compact_sah_list(True, mins, maxs, report.live_ids)
        assert {nd.part_idx for nd in compact.nodes if nd.part_idx >= 0} == {
            nd.part_idx for nd in named_tree if nd.part_idx >= 0}
        assert cache.live_ids is not None
        assert np.array_equal(cache.live_ids, report.live_ids)
        ro = np.asarray(view.cam_pos, dtype=np.float64)
        aim_i = int(cache.live_ids[0])
        centre = 0.5 * (mins[aim_i] + maxs[aim_i])
        rd = centre - ro
        rd = rd / max(float(np.linalg.norm(rd)), 1e-12)
        hit = pick_instance_along_ray(
            handle, ro, rd, skipped=skip, boxes=cache.boxes, cache=cache)
        assert int(hit) >= 0

    def test_first_paint_large_n_skips_the_unused_sah(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        mins, maxs = handle.leaf_pack.mins, handle.leaf_pack.maxs
        assert _compact_sah_list(False, mins, maxs) == []
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_compact_sah_list' in src
        assert '_compact_box_list' in src
        assert '_compact_id_list' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src

    def test_public_none_skip_stays_all_live(self):
        mins = np.zeros((5, 3), dtype=np.float64)
        maxs = mins + 1.0
        filled = _compact_sah_list(True, mins, maxs)
        assert {nd.part_idx for nd in filled if nd.part_idx >= 0} == {
            0, 1, 2, 3, 4}
        assert _compact_id_list(True, None, 5) == [0, 1, 2, 3, 4]
        assert [int(i) for i, _box in _compact_box_list(True, mins, maxs)] == (
            [0, 1, 2, 3, 4])
        assert live_count_from_ids(5, None) == 0

    def test_compact_empty_skip_without_named_ids_stays_unused(self):
        handle = first_paint_leaf_grid(64)
        empty = np.zeros(0, dtype=bool)
        compact = build_compact_live_tlas(handle, empty)
        assert compact.used is False
        assert compact.n_live == 64
        mins, maxs = handle.leaf_pack.mins, handle.leaf_pack.maxs
        assert len(_compact_sah_list(True, mins, maxs)) == 127


class TestSahArraysMatchTheBoxedList:
    def test_build_from_arrays_keeps_part_idx(self):
        mins = np.array(
            [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0], [0.0, 1.0, 0.0]],
            dtype=np.float64)
        maxs = mins + 0.2
        ids = np.array([4, 7, 9], dtype=np.int64)
        boxed = [
            (int(i), AABB(min=mins[k].tolist(), max=maxs[k].tolist()))
            for k, i in enumerate(ids)
        ]
        from_list = BVHBuilder().build(boxed)
        from_arr = BVHBuilder().build_from_arrays(mins, maxs, ids)
        pad_mins = np.zeros((10, 3), dtype=np.float64)
        pad_maxs = pad_mins + 0.2
        pad_mins[ids] = mins
        pad_maxs[ids] = maxs
        from_helper = _compact_sah_list(True, pad_mins, pad_maxs, ids)
        assert {nd.part_idx for nd in from_list if nd.part_idx >= 0} == {
            4, 7, 9}
        assert {nd.part_idx for nd in from_arr if nd.part_idx >= 0} == {
            4, 7, 9}
        assert {nd.part_idx for nd in from_helper if nd.part_idx >= 0} == {
            4, 7, 9}
        assert len(from_list) == len(from_arr) == len(from_helper)
