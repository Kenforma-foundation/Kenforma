"""
tests/test_gpu_1m_livetiers_polish.py
=====================================
1M unused live-tiers fill / skip-mask histogram after #797.

The 1M orbit / paint path already writes live material and
transform rows and skips the unused zeros fill. Card-paint
still np.fulls a 1M TIER_TRACE table the compact live TLAS
never fetches. Shipping paint histograms from the skip mask
and skips that unused allocation fill. Live counts stay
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
from kenforma.gpu.culling import TIER_TRACE
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    FirstPaintGridHandle,
    _live_skip_table,
    first_paint_leaf_grid,
    live_count_from_ids,
    live_count_from_skip,
)
from kenforma.gpu.live_tlas import build_compact_live_tlas
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.material_texture import pack_materials, unpack_material
from kenforma.gpu.orbit_select import (
    HostFillCache,
    count_tiers,
    count_tiers_from_live,
    count_tiers_from_skip,
    cut_skip_for_orbit,
    live_tiers_from_skip,
)
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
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


class TestSkipMaskMatchesTheLiveTiersFill:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_histogram_matches_the_1m_fill(self, n):
        skip = np.zeros(n, dtype=bool)
        skip[::3] = True
        if np.all(skip):
            skip[0] = False
        filled = live_tiers_from_skip(skip, n)
        assert count_tiers_from_skip(skip, n) == count_tiers(filled)

    def test_none_skip_is_all_live(self):
        assert count_tiers_from_skip(None, 4) == {
            'traced': 4, 'bricked': 0, 'skipped': 0, 'other': 0}
        assert count_tiers_from_skip(None, 0) == {
            'traced': 0, 'bricked': 0, 'skipped': 0, 'other': 0}

    def test_short_skip_pads_live(self):
        skip = np.array([True, False])
        assert count_tiers_from_skip(skip, 4) == count_tiers(
            live_tiers_from_skip(skip, 4))

    def test_empty_pack_matches_filled_tiers_on_live_rows(self):
        skip = np.array([True, False, True, False, False])
        proto = ((0.5, 0.5, 0.5), 0.4, 0.0)
        filled = pack_materials(
            proto, 0.0, live_tiers_from_skip(skip, 5),
            skipped=skip, n_instances=5, stamp=False, zeros=False)
        empty = pack_materials(
            proto, 0.0, skipped=skip, n_instances=5,
            stamp=False, zeros=False)
        for i in (1, 3, 4):
            a = unpack_material(filled, i)
            b = unpack_material(empty, i)
            assert a[:5] == b[:5]
            assert a[4] == TIER_TRACE


class TestShippingCardPaintSkipsTheLiveTiersFill:
    def test_count_tiers_from_skip_is_the_ab(self):
        src = inspect.getsource(count_tiers_from_skip)
        fill = inspect.getsource(live_tiers_from_skip)
        assert 'np.count_nonzero' in src
        assert 'np.full' not in src
        assert 'np.full' in fill

    def test_viewport_adaptor_skips_the_fill_on_large_n(self):
        src = inspect.getsource(KenformaGLViewport.instance_tiers)
        assert 'first_paint_lod_wanted' in src
        assert '_lod_skip_instances' in src
        assert 'count_tiers_from_skip' not in src
        assert 'return []' in src
        paint = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert 'count_tiers_from_skip' in paint

    def test_ten_thousand_orbit_skip_mask_matches_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.n_live == live_count_from_ids(10_000, report.live_ids)
        assert cache.compact is not None and cache.compact.used
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        skip_a = _live_skip_table(True, 10_000, report.live_ids)
        filled = live_tiers_from_skip(skip_a, 10_000)
        hist = count_tiers_from_skip(skip_a, 10_000)
        assert hist == count_tiers(filled)
        assert hist == count_tiers_from_live(10_000, report.live_ids)
        assert hist['traced'] == FIRST_PAINT_LOD_MAX_LIVE
        assert int(np.asarray(cache.skip_arr, dtype=bool).reshape(-1).size) == 0
        proto = ((0.5, 0.5, 0.5), 0.4, 0.0)
        with_tiers = pack_materials(
            proto, 0.0, filled, skipped=skip_a, n_instances=10_000,
            stamp=False, zeros=False)
        without = pack_materials(
            proto, 0.0, skipped=skip_a, n_instances=10_000,
            stamp=False, zeros=False)
        live_ids = np.flatnonzero(~skip_a)
        assert live_ids.size == FIRST_PAINT_LOD_MAX_LIVE
        for i in live_ids[:8]:
            a = unpack_material(with_tiers, int(i))
            b = unpack_material(without, int(i))
            assert a[:5] == b[:5]
            assert a[4] == TIER_TRACE

    def test_viewport_large_n_skips_the_unused_fill(self):
        class _Part:
            def __init__(self, name):
                self.name = name

        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        parts = [_Part('bracket')] * n
        stub = type('Stub', (), {
            '_lod_skip_instances': skip,
            '_assembly_bounds': [(None, None)] * n,
            '_brick_cache': None,
            '_camera': None,
        })()
        tiers = KenformaGLViewport.instance_tiers(stub, 1854, 1131)
        assert tiers == []
        assert live_count_from_skip(skip, n) == 4
        hist = count_tiers_from_skip(skip, n)
        assert hist['traced'] == 4
        assert hist['skipped'] == n - 4
        rows = KenformaGLViewport._material_rows(
            stub, parts, [1.0] * n)
        for i in (0, 1, 2, 3):
            assert unpack_material(rows, i)[4] == TIER_TRACE
