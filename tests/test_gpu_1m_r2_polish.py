"""
tests/test_gpu_1m_r2_polish.py
=============================
1M unused leaf-r2 fill / scalar after #818.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused near-pin fill. Card-paint still filled a 1M leaf-r2
column the compact live TLAS never fetches. Cheap-grid
``half`` is uniform — shipping bind keeps a scalar and
skips that unused allocation fill. Live counts stay
numpy-safe. The handle stays unpack-safe for card-paint.
The card number of record stays Lead #684 217.069 ms /
4.6 fps. This file does not invent a fps.
``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS parked. Decision 9 is not
this file.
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
    _leaf_r2_from_boxes,
    _leaf_r2_from_half,
    _leaf_r2_table,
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


def _index_for(handle, *, r2=None):
    leaf = handle.leaf_pack
    return TlasWalkIndex.from_leaves(
        leaf.mins, leaf.maxs, lean=True,
        pitch=leaf.pitch, half=leaf.half, r2=r2)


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


class TestScalarMatchesTheLeafR2Fill:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_scalar_matches_the_1m_fill(self, n):
        handle = first_paint_leaf_grid(n)
        view, _ = _fit_view(handle)
        filled = _index_for(handle, r2=True)
        empty = _index_for(handle)
        assert int(empty.leaf_r2.size) == 0
        assert int(filled.leaf_r2.size) == n
        assert empty.leaf_r2_scalar == pytest.approx(_leaf_r2_from_half(handle.leaf_pack.half))
        assert float(np.max(filled.leaf_r2)) == pytest.approx(empty.leaf_r2_scalar)
        assert np.allclose(filled.leaf_r2, empty.leaf_r2_scalar)
        ids_f = filled.leaves_near_ids(view.cam_pos)
        ids_e = empty.leaves_near_ids(view.cam_pos)
        assert np.array_equal(ids_f, ids_e)
        skip = np.ones(n, dtype=bool)
        assert np.array_equal(
            filled.pin_near_arr(skip, view.cam_pos),
            empty.pin_near_arr(skip, view.cam_pos))

    def test_empty_r2_helper_skips_the_table(self):
        handle = first_paint_leaf_grid(4)
        leaf = handle.leaf_pack
        assert int(_leaf_r2_table(False, leaf.mins, leaf.maxs).size) == 0
        table = _leaf_r2_table(True, leaf.mins, leaf.maxs)
        assert int(table.size) == 4
        assert np.allclose(table, _leaf_r2_from_boxes(leaf.mins, leaf.maxs))
        assert np.allclose(table, _leaf_r2_from_half(leaf.half))

    def test_general_boxes_still_fill_r2(self):
        mins = np.array([[0.0, 0.0, 0.0], [1.0, 2.0, 3.0]], dtype=np.float64)
        maxs = np.array([[2.0, 2.0, 2.0], [2.0, 3.0, 4.0]], dtype=np.float64)
        index = TlasWalkIndex.from_leaves(mins, maxs, lean=True)
        assert int(index.leaf_r2.size) == 2
        assert index.leaf_r2_scalar == 0.0
        assert np.allclose(index.leaf_r2, _leaf_r2_from_boxes(mins, maxs))


class TestShippingFirstPaintSkipsTheLeafR2Fill:
    def test_from_leaves_is_the_ab(self):
        src = inspect.getsource(TlasWalkIndex.from_leaves)
        helper = inspect.getsource(_leaf_r2_table)
        scale = inspect.getsource(TlasWalkIndex._leaf_r2_scale)
        assert 'r2: bool | None = None' in src
        assert '_leaf_r2_table' in src
        assert '_leaf_r2_from_half' in src
        assert 'if not want:' in helper
        assert 'if self.leaf_r2.size:' in scale

    def test_ten_thousand_orbit_skip_mask_matches_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        filled = _index_for(handle, r2=True)
        empty = _index_for(handle)
        skip = np.ones(10_000, dtype=bool)
        assert np.array_equal(
            filled.pin_near_arr(skip, view.cam_pos),
            empty.pin_near_arr(skip, view.cam_pos))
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
        assert cache.index is not None
        assert int(cache.index.leaf_r2.size) == 0
        assert cache.index.leaf_r2_scalar == pytest.approx(
            _leaf_r2_from_half(handle.leaf_pack.half))

    def test_first_paint_large_n_skips_the_unused_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        src = inspect.getsource(TlasWalkIndex.from_leaves)
        assert '_leaf_r2_table' in src
        assert 'r2=True' not in inspect.getsource(cut_skip_for_first_paint)
