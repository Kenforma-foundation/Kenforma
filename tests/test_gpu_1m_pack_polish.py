"""
tests/test_gpu_1m_pack_polish.py
================================
1M pack / skip-walk host polish after #729.

The 1M cheap-grid already has numpy left / right / part_idx /
AABB columns before it materialises 2M Python BVHNode objects.
The bind uses those columns and skips that unused walk plus
the unused parent / reachable / layer pack. The card number
of record stays Lead #684 217.069 ms / 4.6 fps. This file
does not invent a fps. ``DEFAULT_COH_BUDGET`` and the 4 px /
grid-8 gate are not retuned. DualBrep / CADFS parked.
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
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
    first_paint_grid_pack,
)
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_boxes_from_index,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex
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


class TestPackMatchesPythonNodes:
    def test_ten_thousand_same_columns(self):
        nodes = _TEN_K_GRID()
        pack = nodes.grid_pack
        assert pack is not None
        assert pack.n_instances == 10_000
        assert pack.n_nodes == len(nodes)
        left = np.fromiter((nd.left for nd in nodes), dtype=np.int32)
        right = np.fromiter((nd.right for nd in nodes), dtype=np.int32)
        part_idx = np.fromiter((nd.part_idx for nd in nodes), dtype=np.int32)
        assert np.array_equal(pack.left, left)
        assert np.array_equal(pack.right, right)
        assert np.array_equal(pack.part_idx, part_idx)
        mins = np.asarray([nd.bbox.min for nd in nodes], dtype=np.float64)
        maxs = np.asarray([nd.bbox.max for nd in nodes], dtype=np.float64)
        assert np.allclose(pack.mins, mins)
        assert np.allclose(pack.maxs, maxs)

    def test_grid_pack_builder_matches_attached_pack(self):
        pack = first_paint_grid_pack(256)
        nodes = first_paint_grid_nodes(256)
        assert np.array_equal(pack.left, nodes.grid_pack.left)
        assert np.array_equal(pack.part_idx, nodes.grid_pack.part_idx)
        assert np.allclose(pack.mins, nodes.grid_pack.mins)
        assert np.allclose(pack.maxs, nodes.grid_pack.maxs)


class TestFromArraysMatchesFromNodes:
    def test_ten_thousand_same_leaf_boxes(self):
        nodes = _TEN_K_GRID()
        pack = nodes.grid_pack
        index_py = TlasWalkIndex.from_nodes(
            nodes, prefer_pack=False, lean=False)
        index_pack = TlasWalkIndex.from_arrays(
            pack.left, pack.right, pack.part_idx,
            pack.mins, pack.maxs, lean=True)
        assert index_pack.query_packed is False
        boxes_py = instance_boxes_from_index(index_py, 10_000)
        boxes_pack = instance_boxes_from_index(index_pack, 10_000)
        assert np.allclose(boxes_py[0], boxes_pack[0], equal_nan=True)
        assert np.allclose(boxes_py[1], boxes_pack[1], equal_nan=True)
        assert np.array_equal(index_py.leaf_parts, index_pack.leaf_parts)

    def test_lean_query_pack_matches_full(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        index_full = TlasWalkIndex.from_nodes(
            nodes, prefer_pack=False, lean=False)
        index_lean = TlasWalkIndex.from_nodes(nodes, lean=True)
        assert index_lean.query_packed is False
        skip = np.zeros(10_000, dtype=bool)
        skip[::3] = True
        cut_full = index_full.desired_selection_arr(view.cam_pos)
        cut_lean = index_lean.desired_selection_arr(view.cam_pos)
        dead_full = index_full.subtree_culled_arr(skip)
        dead_lean = index_lean.subtree_culled_arr(skip)
        assert index_lean.query_packed is True
        assert np.array_equal(cut_full, cut_lean)
        assert np.array_equal(dead_full, dead_lean)

    def test_sah_tree_from_nodes_lean_still_answers(self):
        parts = [
            (i, AABB(min=[float(i), 0.0, 0.0],
                     max=[float(i) + 0.4, 0.4, 0.4]))
            for i in range(16)
        ]
        nodes = BVHBuilder().build(parts)
        index = TlasWalkIndex.from_nodes(nodes, lean=True)
        assert getattr(nodes, 'grid_pack', None) is None
        assert index.query_packed is False
        cut = index.desired_selection_arr((0.2, 0.2, 0.2))
        assert cut.shape == (index.n,)
        assert index.query_packed is True


class TestOrbitBindStaysLean:
    def test_ten_thousand_orbit_uses_the_pack(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.index is not None
        assert cache.index.query_packed is False
        assert cache.compact is not None and cache.compact.used
        assert cut is None or cache.compact.used
        src = inspect.getsource(HostFillCache.bind)
        assert 'from_arrays' in src
        assert 'lean=True' in src


class TestFirstPaintPrefersThePack:
    def test_ten_thousand_same_live_skip(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        _cut_pack, skip_pack, report_pack = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, full_cut=False)
        index_py = TlasWalkIndex.from_nodes(
            nodes, prefer_pack=False, lean=False)
        boxes = instance_boxes_from_index(index_py, 10_000)
        _cut_py, skip_py, report_py = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, index=index_py,
            boxes=boxes, full_cut=False)
        assert report_pack.used is True
        assert report_py.used is True
        assert report_pack.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report_py.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert np.array_equal(
            np.asarray(skip_pack, dtype=bool),
            np.asarray(skip_py, dtype=bool))

    def test_first_paint_uses_from_arrays(self):
        src = inspect.getsource(cut_skip_for_first_paint)
        assert 'from_arrays' in src
        assert 'grid_pack' in src
        assert 'lean=not full_cut' in src
