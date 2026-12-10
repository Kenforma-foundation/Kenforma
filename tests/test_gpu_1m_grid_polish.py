"""
tests/test_gpu_1m_grid_polish.py
================================
1M unused-grid / layer-pack host polish after #734.

The 1M bind already uses numpy columns. The cheap-grid still
materialised 2M unused Python BVHNode objects and reduced
parent AABBs one internal at a time. A pack-only handle skips
that list. Layered reduce is the same tree. The card number
of record stays Lead #684 217.069 ms / 4.6 fps. This file
does not invent a fps. ``DEFAULT_COH_BUDGET`` and the 4 px /
grid-8 gate are not retuned. DualBrep / CADFS parked.
Decision 9 is not this file.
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
    FirstPaintGridHandle,
    cut_skip_for_first_paint,
    first_paint_grid,
    first_paint_grid_nodes,
    first_paint_grid_pack,
)
from kenforma.gpu.live_tlas import build_compact_live_tlas
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
    view_from_tlas,
)
from kenforma.ui.gl.camera import OrbitCamera


@functools.lru_cache(maxsize=1)
def _TEN_K_NODES():
    return first_paint_grid_nodes(10_000)


@functools.lru_cache(maxsize=1)
def _TEN_K_HANDLE():
    return first_paint_grid(10_000)


def _fit_view(nodes, width=1854, height=1131):
    pack = getattr(nodes, 'grid_pack', None)
    if pack is not None:
        mn, mx = pack.root_bbox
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


class TestLayeredPackMatchesScalar:
    @pytest.mark.parametrize('n', [1, 2, 5, 17])
    def test_same_columns(self, n):
        layered = first_paint_grid_pack(n, layer_reduce=True)
        scalar = first_paint_grid_pack(n, layer_reduce=False)
        assert layered.n_instances == n
        assert layered.n_nodes == 2 * n - 1
        assert np.array_equal(layered.left, scalar.left)
        assert np.array_equal(layered.right, scalar.right)
        assert np.array_equal(layered.part_idx, scalar.part_idx)
        assert np.allclose(layered.mins, scalar.mins)
        assert np.allclose(layered.maxs, scalar.maxs)

    def test_ten_thousand_same_root(self):
        layered = first_paint_grid_pack(10_000, layer_reduce=True)
        scalar = first_paint_grid_pack(10_000, layer_reduce=False)
        assert np.allclose(layered.mins[0], scalar.mins[0])
        assert np.allclose(layered.maxs[0], scalar.maxs[0])
        assert np.allclose(layered.mins, scalar.mins)
        assert np.allclose(layered.maxs, scalar.maxs)


class TestPackOnlyHandle:
    def test_handle_is_not_a_python_node_list(self):
        handle = first_paint_grid(64)
        assert isinstance(handle, FirstPaintGridHandle)
        assert not isinstance(handle, list)
        assert len(handle) == 127
        assert instance_count(handle) == 64
        assert handle.grid_pack is not None
        assert handle.grid_pack.n_instances == 64
        with pytest.raises(TypeError):
            iter(handle)
        with pytest.raises(TypeError):
            handle[0]

    def test_handle_matches_python_nodes(self):
        nodes = first_paint_grid_nodes(256)
        handle = first_paint_grid(256)
        assert len(handle) == len(nodes)
        assert instance_count(handle) == 256
        assert np.array_equal(handle.grid_pack.left, nodes.grid_pack.left)
        assert np.array_equal(handle.grid_pack.part_idx, nodes.grid_pack.part_idx)
        assert np.allclose(handle.grid_pack.mins, nodes.grid_pack.mins)
        assert np.allclose(handle.grid_pack.maxs, nodes.grid_pack.maxs)

    def test_view_from_tlas_uses_the_pack_root(self):
        handle = first_paint_grid(64)
        nodes = first_paint_grid_nodes(64)
        view_h = view_from_tlas(handle)
        view_n = view_from_tlas(nodes)
        assert view_h.cam_pos == view_n.cam_pos
        assert view_h.cam_target == view_n.cam_target


class TestHandleOrbitMatchesPythonNodes:
    def test_ten_thousand_same_live_skip(self):
        nodes = _TEN_K_NODES()
        handle = _TEN_K_HANDLE()
        view, _ = _fit_view(handle)
        _cut_n, skip_n, report_n = cut_skip_for_first_paint(
            nodes, view, p=view.cam_pos, full_cut=False)
        _cut_h, skip_h, report_h = cut_skip_for_first_paint(
            handle, view, p=view.cam_pos, full_cut=False)
        assert report_n.used is True
        assert report_h.used is True
        assert report_n.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report_h.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert np.array_equal(
            np.asarray(skip_n, dtype=bool),
            np.asarray(skip_h, dtype=bool))

    def test_ten_thousand_orbit_uses_the_handle(self):
        handle = _TEN_K_HANDLE()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.index is not None
        assert cache.index.query_packed is False
        assert cache.compact is not None and cache.compact.used
        assert cache.compact.n_full_nodes == len(handle)
        assert cut is None or cache.compact.used
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_full_nodes == 19_999

    def test_shipping_bind_stays_from_arrays(self):
        src = inspect.getsource(HostFillCache.bind)
        assert 'from_arrays' in src
        assert 'lean=True' in src
        assert 'grid_pack' in src
