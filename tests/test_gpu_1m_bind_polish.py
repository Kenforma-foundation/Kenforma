"""
tests/test_gpu_1m_bind_polish.py
================================
1M bind / skip-arr host polish after #723.

The 1M ``TlasWalkIndex`` bind no longer pays a 2M-node Python
post-order. Reachable-from-root is a numpy flood. The live skip
stays a numpy mask through the first-paint / orbit refill.
The card number of record stays Lead #684 217.069 ms / 4.6 fps.
This file does not invent a fps. ``DEFAULT_COH_BUDGET`` and the
4 px / grid-8 gate are not retuned. DualBrep / CADFS parked.
Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np

from kenforma.bvh import BVHBuilder, AABB
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    apply_live_budget,
    apply_live_budget_arr,
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
    live_count_from_ids,
)
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View, host_gate
from kenforma.gpu.tlas_walk import (
    TlasWalkIndex,
    _postorder_from_arrays,
    _reachable_from_root,
)
from kenforma.ui.gl.camera import OrbitCamera


@functools.lru_cache(maxsize=1)
def _TEN_K_GRID():
    return first_paint_grid_nodes(10_000)


def _fit_view(nodes, width=1854, height=1131):
    bb = nodes[0].bbox
    cam = OrbitCamera()
    cam.fit(bb.min, bb.max, margin=2.0, min_distance=0.05)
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


class TestRootReachableMatchesPostorder:
    def test_ten_thousand_same_reachable_set(self):
        nodes = _TEN_K_GRID()
        index_post = TlasWalkIndex.from_nodes(nodes, use_postorder=True)
        index_root = TlasWalkIndex.from_nodes(nodes)
        post_reach = np.zeros(index_post.n, dtype=bool)
        post_reach[index_post.postorder] = True
        root_reach = _reachable_from_root(
            index_root.left, index_root.right, index_root.n)
        assert np.array_equal(post_reach, root_reach)
        assert np.array_equal(
            np.sort(index_post.reachable_leaves),
            np.sort(index_root.reachable_leaves))

    def test_sah_tree_same_reachable_set(self):
        parts = [
            (i, AABB(min=[float(i), 0.0, 0.0],
                     max=[float(i) + 0.4, 0.4, 0.4]))
            for i in range(16)
        ]
        nodes = BVHBuilder().build(parts)
        left = np.fromiter((nd.left for nd in nodes), dtype=np.int32)
        right = np.fromiter((nd.right for nd in nodes), dtype=np.int32)
        part_idx = np.fromiter((nd.part_idx for nd in nodes), dtype=np.int32)
        post = np.zeros(len(nodes), dtype=bool)
        post[_postorder_from_arrays(left, right, part_idx)] = True
        root = _reachable_from_root(left, right, len(nodes))
        assert np.array_equal(post, root)

    def test_from_nodes_defaults_off_the_python_postorder(self):
        src = inspect.getsource(TlasWalkIndex)
        assert '_reachable_from_root' in src
        assert 'use_postorder' in inspect.getsource(TlasWalkIndex.from_nodes)
        assert '_finish_query_pack' in inspect.getsource(TlasWalkIndex.from_nodes)


class TestSkipStaysNumpy:
    def test_array_budget_matches_the_list(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cache.bind(nodes)
        gate = host_gate(nodes, view, min_px=0.0, boxes=cache.boxes)
        listed = apply_live_budget(
            nodes, view, gate.skipped, boxes=cache.boxes)
        arr = apply_live_budget_arr(
            nodes, view, gate.skipped_arr, boxes=cache.boxes)
        assert np.array_equal(
            np.asarray(listed, dtype=bool),
            np.asarray(arr, dtype=bool))
        assert int(np.count_nonzero(~arr)) == FIRST_PAINT_LOD_MAX_LIVE

    def test_first_paint_uses_the_array_path(self):
        src = inspect.getsource(cut_skip_for_first_paint)
        assert 'apply_live_budget_arr' in src
        assert 'gate.skipped_arr' in src
        assert 'gate.skipped)' not in src

    def test_ten_thousand_same_live_skip(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cache.bind(nodes)
        _cut_post, skip_post, report_post = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, index=cache.index,
            boxes=cache.boxes, full_cut=False)
        index_post = TlasWalkIndex.from_nodes(nodes, use_postorder=True)
        _cut_old, skip_old, report_old = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, index=index_post,
            boxes=cache.boxes, full_cut=False)
        assert report_post.used is True
        assert report_old.used is True
        assert report_post.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report_old.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert np.array_equal(
            np.asarray(skip_post, dtype=bool),
            np.asarray(skip_old, dtype=bool))


class TestOrbitRefillKeepsTheLiveBudget:
    def test_ten_thousand_orbit_keeps_the_live_budget(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, report.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert cache.compact is not None and cache.compact.used
        assert cut is None or cache.compact.used
        assert cache.rows is not None
        assert cache.rows.size < 50_000
        assert cache.skip_arr is not None
        assert cache.skip_arr.dtype == bool
