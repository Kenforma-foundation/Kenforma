"""
tests/test_gpu_1m_packids_polish.py
===================================
1M unused pack-id invert / skip after #848.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused live-id gather. Card-paint still ``flatnonzero(~skip)``
a 1M pack-id invert material / transform pack never fetches.
Budget + pin already named the live set — shipping pack
reuses those ids and skips that unused invert. Scatter /
``gather=True`` stays the A/B. Live counts stay numpy-safe.
The handle stays unpack-safe for card-paint. The card
number of record stays Lead #684 217.069 ms / 4.6 fps.
This file does not invent a fps. ``DEFAULT_COH_BUDGET``
and the 4 px / grid-8 gate are not retuned. DualBrep /
CADFS parked. Decision 9 is not this file.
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
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    live_count_from_skip,
)
from kenforma.gpu.live_tlas import (
    _named_pack_ids,
    _pack_ids_from_skip,
    build_compact_live_tlas,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.material_texture import pack_materials, unpack_material
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import (
    DEFAULT_GRID,
    DEFAULT_MIN_PX,
    View,
    instance_count,
)
from kenforma.gpu.transform_texture import pack_transforms, unpack_transform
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


class TestEmptyMatchesThePackIdInvert:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_named_ids_match_the_1m_invert(self, n):
        skip = np.zeros(n, dtype=bool)
        skip[::3] = True
        if np.all(skip):
            skip[0] = False
        gathered = _pack_ids_from_skip(True, skip, n)
        assert np.array_equal(_named_pack_ids(gathered, n), gathered)
        assert int(_pack_ids_from_skip(False, skip, n).size) == 0
        assert int(gathered.size) == int(live_count_from_skip(skip, n))

    def test_empty_helper_skips_the_invert(self):
        skip = np.array([True, False, True], dtype=bool)
        assert int(_pack_ids_from_skip(False, skip, 3).size) == 0
        gathered = _pack_ids_from_skip(True, skip, 3)
        assert np.array_equal(gathered, np.array([1], dtype=np.int64))

    def test_short_skip_still_uses_the_gather(self):
        skip = np.array([True, False], dtype=bool)
        gathered = _pack_ids_from_skip(True, skip, 4)
        assert np.array_equal(gathered, np.array([1, 2, 3], dtype=np.int64))

    def test_named_ids_clip_to_n(self):
        ids = np.array([-1, 1, 3, 8], dtype=np.int64)
        assert np.array_equal(
            _named_pack_ids(ids, 4),
            np.array([1, 3], dtype=np.int64))


class TestShippingPackSkipsThePackIdInvert:
    def test_pack_and_viewport_are_the_ab(self):
        mat_src = inspect.getsource(pack_materials)
        xform_src = inspect.getsource(pack_transforms)
        helper = inspect.getsource(_pack_ids_from_skip)
        named = inspect.getsource(_named_pack_ids)
        mat_rows = inspect.getsource(KenformaGLViewport._material_rows)
        xform_rows = inspect.getsource(KenformaGLViewport._transform_rows)
        pack_ids = inspect.getsource(_pack_live_ids_from_viewport)
        opt = inspect.getsource(_optional_instance_attr)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        lod = inspect.getsource(KenformaGLViewport._lod_cut_pack)
        assert 'live_ids' in mat_src
        assert 'gather: bool | None = None' in mat_src
        assert 'live_ids' in xform_src
        assert 'gather: bool | None = None' in xform_src
        assert 'if not want or n < 1:' in helper
        assert 'np.zeros(n, dtype=bool)' in helper
        assert 'flatnonzero' in helper
        assert 'ids[(ids >= 0) & (ids < n)]' in named
        assert 'live_ids=live' in mat_rows
        assert '_pack_live_ids_from_viewport' in mat_rows
        assert 'live_ids=live' in xform_rows
        assert '_pack_live_ids_from_viewport' in xform_rows
        assert '_lod_live_ids' in pack_ids
        assert 'object.__getattribute__' in opt
        assert 'RuntimeError' in opt
        assert "self._lod_live_ids = getattr(cache, 'live_ids', None)" in lod
        assert 'live_ids=getattr(report, \'live_ids\', None)' in orbit
        assert 'gather=True)' not in cut
        assert 'gather=True,' not in cut

    def test_ten_thousand_orbit_pack_matches_the_invert(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        skip_a = _live_skip_table(True, 10_000, report.live_ids)
        gathered = _pack_ids_from_skip(True, skip_a, 10_000)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert np.array_equal(report.live_ids, gathered)
        assert np.array_equal(cache.live_ids, gathered)
        assert int(report.n_live) == int(gathered.size)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        proto = ((0.5, 0.5, 0.5), 0.4, 0.0)
        filled = pack_materials(
            proto, 0.0, skipped=skip_a, n_instances=10_000,
            stamp=False, zeros=False, gather=True)
        empty = pack_materials(
            proto, 0.0, skipped=skip_a, n_instances=10_000,
            stamp=False, zeros=False, live_ids=report.live_ids)
        first = int(gathered[0])
        assert unpack_material(filled, first)[:5] == (
            unpack_material(empty, first)[:5])
        assert unpack_material(empty, first)[4] == TIER_TRACE
        eye = np.eye(3, dtype=np.float64)
        xform = (eye, np.zeros(3, dtype=np.float64), 0)
        filled_x = pack_transforms(
            xform, skipped=skip_a, n_instances=10_000,
            stamp=False, zeros=False, gather=True)
        empty_x = pack_transforms(
            xform, skipped=skip_a, n_instances=10_000,
            stamp=False, zeros=False, live_ids=report.live_ids)
        a_r, a_t, a_k = unpack_transform(filled_x, first)
        b_r, b_t, b_k = unpack_transform(empty_x, first)
        assert a_r == pytest.approx(b_r, abs=1e-6)
        assert a_t == pytest.approx(b_t, abs=1e-6)
        assert int(a_k) == int(b_k)
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True

    def test_viewport_named_ids_skip_the_unused_invert(self):
        class _Part:
            def __init__(self, name):
                self.name = name

        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        live = np.array([0, 1, 2, 3], dtype=np.int64)
        parts = [_Part('bracket')] * n

        class _Stub:
            def __init__(self):
                self._lod_skip_instances = skip
                self._lod_live_ids = live
                self._assembly_materials = parts

        rows = KenformaGLViewport._material_rows(
            _Stub(), parts, [1.0] * n)
        assert unpack_material(rows, 0)[4] == TIER_TRACE
        src = inspect.getsource(KenformaGLViewport._material_rows)
        assert '_pack_live_ids_from_viewport' in src
        assert 'live_ids=live' in src
        assert 'np.flatnonzero(~skip_a)' not in src

    def test_transform_rows_accepts_an_uninitialised_qobject_stub(self):
        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        proto = (np.eye(3), (0.13, 0.0, 0.0), 0)
        entries = [proto] * n
        stub = KenformaGLViewport.__new__(KenformaGLViewport)
        stub._lod_skip_instances = skip
        rows = KenformaGLViewport._transform_rows(stub, entries)
        _r, t, k = unpack_transform(rows, 0)
        assert k == 0
        assert t == pytest.approx([0.13, 0.0, 0.0], abs=1e-6)
        assert live_count_from_skip(skip, n) == 4
        assert _optional_instance_attr(stub, '_lod_live_ids') is None

    def test_optional_attr_swallows_uninitialised_qobject_runtimeerror(self):
        class _SipLike:
            def __getattribute__(self, name):
                try:
                    return object.__getattribute__(self, name)
                except AttributeError:
                    raise RuntimeError(
                        'super-class __init__() of type '
                        'KenformaGLViewport was never called') from None

        stub = _SipLike()
        stub._lod_skip_instances = np.ones(4, dtype=bool)
        with pytest.raises(RuntimeError, match='never called'):
            getattr(stub, '_lod_live_ids', None)
        assert _optional_instance_attr(stub, '_lod_skip_instances') is stub._lod_skip_instances
        assert _optional_instance_attr(stub, '_lod_live_ids') is None
        live = _pack_live_ids_from_viewport(
            stub, 4, stub._lod_skip_instances)
        assert int(live.size) == 0

    def test_first_paint_large_n_still_names_live_ids(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        gathered = _pack_ids_from_skip(
            True, _live_skip_table(True, 10_000, report.live_ids), 10_000)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert np.array_equal(report.live_ids, gathered)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_apply_live_budget_with_ids' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src
