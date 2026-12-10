"""
tests/test_gpu_1m_fill_polish.py
================================
1M first-paint / refill host polish after #694 / #702.

Host path only. The card number of record stays Lead #684
217.069 ms / 4.6 fps. This file does not invent a fps.
``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS parked. Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect

import numpy as np
import pytest

from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    first_paint_grid_nodes,
    live_count_from_ids,
)
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_boxes,
    instance_boxes_from_index,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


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


class TestBoxesFromTheWalkIndex:
    def test_index_boxes_match_the_node_walk(self):
        nodes = _TEN_K_GRID()
        index = TlasWalkIndex.from_nodes(nodes)
        walk = instance_boxes(nodes)
        packed = instance_boxes_from_index(index)
        assert walk[0].shape == packed[0].shape
        assert np.allclose(walk[0], packed[0], equal_nan=True)
        assert np.allclose(walk[1], packed[1], equal_nan=True)

    def test_bind_uses_the_index_gather(self):
        src = inspect.getsource(HostFillCache.bind)
        assert 'instance_boxes_from_index' in src
        assert 'self.boxes = instance_boxes(nodes)' not in src


class TestCompactLodPackOnRefill:
    def test_ten_thousand_packs_the_compact_tree(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, report.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert cache.compact is not None and cache.compact.used
        assert cache.rows is not None
        assert cache.rows.shape[-1] == 4
        # Compact ~2k nodes fit in one 2-D-or-array layer, not eight.
        assert cache.rows.size < 50_000

    def test_upload_does_not_repack_compact(self):
        src = inspect.getsource(KenformaGLViewport._upload_lod_cut)
        assert "stamp = stamp + ('compact', id(compact.nodes))" in src
        assert 'rows = pack_lod_cut(' not in src
