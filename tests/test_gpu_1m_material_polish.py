"""
tests/test_gpu_1m_material_polish.py
====================================
1M unused material-texel scatter / live-only pack after #758.

The 1M orbit / paint path already marks PVS from the 8³
lattice and keeps ≤ 1 000 live instances. Card-paint still
walked every instance into the material table the compact
live TLAS never fetches. Shipping pack writes live rows
and stamps TIER_SKIP on the rest. Live counts stay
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
from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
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
from kenforma.gpu.material_texture import (
    FALLBACK_ALBEDO,
    pack_materials,
    unpack_material,
)
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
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


class TestLivePackMatchesScatterOnLiveRows:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_live_rows_match_the_scatter(self, n):
        skip = np.zeros(n, dtype=bool)
        skip[::3] = True
        if np.all(skip):
            skip[0] = False
        proto = ((0.1, 0.2, 0.3), 0.4, 0.5)
        tiers = np.where(skip, TIER_SKIP, TIER_TRACE).astype(np.int8)
        scatter = pack_materials(
            [proto] * n, [0.25] * n, tiers, scatter=True)
        live = pack_materials(
            proto, 0.25, skipped=skip, n_instances=n)
        live_ids = np.flatnonzero(~skip)
        for i in live_ids:
            a = unpack_material(scatter, int(i))
            b = unpack_material(live, int(i))
            assert a[:5] == b[:5]
            assert a[4] == TIER_TRACE
        for i in np.flatnonzero(skip):
            assert unpack_material(live, int(i))[4] == TIER_SKIP
            assert unpack_material(scatter, int(i))[4] == TIER_SKIP

    def test_heterogeneous_live_rows_keep_their_values(self):
        mats = [((i / 100.0, 0.0, 0.0), i / 200.0, 0.5) for i in range(8)]
        skip = np.array([True, False, True, False, False, True, False, True])
        scatter = pack_materials(mats, scatter=True, skipped=skip)
        live = pack_materials(mats, skipped=skip)
        for i in (1, 3, 4, 6):
            assert unpack_material(scatter, i)[:4] == unpack_material(live, i)[:4]
        for i in (0, 2, 5, 7):
            assert unpack_material(live, i)[4] == TIER_SKIP

    def test_partless_live_row_still_gets_the_fallback(self):
        skip = np.array([True, False, True])
        live = pack_materials([None, None, None], skipped=skip)
        albedo, rough, metal, _a, tier, _g = unpack_material(live, 1)
        assert albedo == pytest.approx(FALLBACK_ALBEDO, abs=1e-6)
        assert rough == pytest.approx(0.28, abs=1e-6)
        assert metal == pytest.approx(0.85, abs=1e-6)
        assert tier == TIER_TRACE

    def test_empty_skip_writes_every_row(self):
        proto = ((0.2, 0.3, 0.4), 0.1, 0.9)
        skip = np.zeros(4, dtype=bool)
        live = pack_materials(proto, 1.0, skipped=skip, n_instances=4)
        scatter = pack_materials([proto] * 4, [1.0] * 4, scatter=True)
        for i in range(4):
            assert unpack_material(live, i)[:5] == unpack_material(scatter, i)[:5]


class TestShippingCardPaintUsesTheLivePack:
    def test_pack_materials_source_keeps_the_ab(self):
        src = inspect.getsource(pack_materials)
        assert 'scatter' in src
        assert 'skipped' in src
        assert '_fill_material_texels_live' in src

    def test_viewport_adaptor_skips_the_1m_list_on_large_n(self):
        src = inspect.getsource(KenformaGLViewport._material_rows)
        assert 'first_paint_lod_wanted' in src
        assert 'skipped=skip_a' in src
        assert '_part_material' in src

    def test_ten_thousand_orbit_live_pack_matches_scatter(self):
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
        proto = ((0.5, 0.5, 0.5), 0.4, 0.0)
        skip_a = _live_skip_table(True, 10_000, report.live_ids)
        scatter = pack_materials(
            [proto] * 10_000, [0.0] * 10_000, scatter=True)
        live = pack_materials(proto, 0.0, skipped=skip_a, n_instances=10_000)
        live_ids = np.flatnonzero(~skip_a)
        assert live_ids.size == FIRST_PAINT_LOD_MAX_LIVE
        for i in live_ids[:8]:
            assert unpack_material(scatter, int(i))[:5] == (
                unpack_material(live, int(i))[:5])
        skipped = np.flatnonzero(skip_a)
        assert unpack_material(live, int(skipped[0]))[4] == TIER_SKIP

    def test_viewport_large_n_uniform_parts_broadcast(self):
        class _Part:
            def __init__(self, name):
                self.name = name

        class _Stub:
            def __init__(self, parts, skip):
                self._lod_skip_instances = skip
                self._assembly_materials = parts

        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        parts = [_Part('bracket')] * n
        stub = _Stub(parts, skip)
        rows = KenformaGLViewport._material_rows(
            stub, parts, [1.0] * n)
        assert unpack_material(rows, 0)[4] == TIER_TRACE
        # Shipping large-N pack skips the unused TIER_SKIP stamp
        # and the unused zeros fill. Compact live TLAS never
        # fetches a skipped row — do not read slot 8.
        assert live_count_from_skip(skip, n) == 4
