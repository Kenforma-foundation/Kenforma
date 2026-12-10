"""
tests/test_gpu_1m_liveskip_polish.py
====================================
1M unused live-skip fill / skip after #878.

The 1M orbit / paint path already writes live material and
transform rows, histograms from the skip mask, and skips the
unused PVS skip fill. Card-paint still ``np.ones`` a 1M
live-skip table compact live TLAS never fetches.
Budget + pin already named the live set — shipping orbit
keeps those ids and skips that unused fill.
``full_cut=True`` / ``_live_skip_table(True)`` stays the A/B.
Live counts stay numpy-safe. The handle stays unpack-safe
for card-paint. The card number of record stays Lead #684
217.069 ms / 4.6 fps. This file does not invent a fps.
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
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    FirstPaintGridHandle,
    _live_skip_table,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import build_compact_live_tlas
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    count_tiers_from_live,
    cut_skip_for_orbit,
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


class TestEmptyMatchesTheLiveSkipFill:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_named_ids_match_the_1m_fill(self, n):
        keep = np.arange(0, n, 5, dtype=np.int64)
        filled = _live_skip_table(True, n, keep)
        expect = np.ones(n, dtype=bool)
        expect[keep] = False
        assert np.array_equal(filled, expect)
        assert int(_live_skip_table(False, n, keep).size) == 0
        assert int(np.count_nonzero(~filled)) == int(keep.size)
        assert live_count_from_ids(n, keep) == int(keep.size)

    def test_empty_helper_skips_the_fill(self):
        keep = np.array([1], dtype=np.int64)
        assert int(_live_skip_table(False, 3, keep).size) == 0
        filled = _live_skip_table(True, 3, keep)
        assert np.array_equal(filled, np.array([True, False, True]))

    def test_named_ids_clip_to_n(self):
        keep = np.array([-1, 1, 3, 8], dtype=np.int64)
        filled = _live_skip_table(True, 4, keep)
        assert np.array_equal(
            filled, np.array([True, False, True, False]))
        assert live_count_from_ids(4, keep) == 2

    def test_live_count_skips_the_scan(self):
        ids = np.array([1, 3, 5], dtype=np.int64)
        assert live_count_from_ids(10, ids) == 3
        assert live_count_from_ids(4, ids) == 2
        assert live_count_from_ids(10, None) == 0
        assert live_count_from_ids(0, ids) == 0
        hist = count_tiers_from_live(10, ids)
        assert hist['traced'] == 3
        assert hist['skipped'] == 7


class TestShippingOrbitSkipsTheLiveSkipFill:
    def test_cut_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_live_skip_table)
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
        assert 'np.ones(n, dtype=bool)' in helper
        assert 'out[ids_a[ok]] = False' in helper
        assert 'ids >= 0) & (ids < n)' in count
        assert '_live_skip_table(bool(full_cut), n, live_ids)' in cut
        assert 'if (not full_cut' in cut
        assert 'live_count_from_ids' in cut
        assert 'full_cut=False' in orbit
        assert 'live_count_from_ids' in hist
        assert '_lod_live_ids' in tiers
        assert 'named is None' in mat
        assert 'named is None' in xform
        assert 'object.__getattribute__' in opt
        assert 'RuntimeError' in opt
        assert '_lod_live_ids' in pack_ids

    def test_ten_thousand_orbit_skip_stays_empty(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert int(np.asarray(cache.skip_arr, dtype=bool).reshape(-1).size) == 0
        filled = _live_skip_table(True, 10_000, report.live_ids)
        empty = _live_skip_table(False, 10_000, report.live_ids)
        assert int(empty.size) == 0
        assert int(np.count_nonzero(~filled)) == int(report.live_ids.size)
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        hist = count_tiers_from_live(10_000, report.live_ids)
        assert hist['traced'] == FIRST_PAINT_LOD_MAX_LIVE
        assert hist['skipped'] == 9_000
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert cache.live_ids is not None
        assert np.array_equal(cache.live_ids, report.live_ids)

    def test_first_paint_large_n_skips_the_unused_fill(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        filled = _live_skip_table(True, 10_000, report.live_ids)
        assert int(_live_skip_table(False, 10_000, report.live_ids).size) == 0
        assert int(np.count_nonzero(~filled)) == int(report.live_ids.size)
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_live_skip_table(bool(full_cut), n, live_ids)' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src

    def test_public_full_cut_still_fills_the_ab(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(handle, view)
        assert report.used is True
        filled = _live_skip_table(True, 10_000, report.live_ids)
        assert np.array_equal(np.asarray(skip, dtype=bool), filled)
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)

    def test_transform_rows_accepts_an_uninitialised_qobject_stub(self):
        n = 10_000
        skip = np.zeros(0, dtype=bool)
        live = np.array([0, 1, 2, 3], dtype=np.int64)
        proto = (np.eye(3), (0.13, 0.0, 0.0), 0)
        entries = [proto] * n
        stub = KenformaGLViewport.__new__(KenformaGLViewport)
        stub._lod_skip_instances = skip
        stub._lod_live_ids = live
        rows = KenformaGLViewport._transform_rows(stub, entries)
        from kenforma.gpu.transform_texture import unpack_transform
        _r, t, k = unpack_transform(rows, 0)
        assert k == 0
        assert t == pytest.approx([0.13, 0.0, 0.0], abs=1e-6)
        assert live_count_from_ids(n, live) == 4
        assert _optional_instance_attr(stub, '_lod_live_ids') is live
        packed = _pack_live_ids_from_viewport(stub, n, skip)
        assert np.array_equal(packed, live)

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
        assert _optional_instance_attr(
            stub, '_lod_skip_instances') is stub._lod_skip_instances
        assert _optional_instance_attr(stub, '_lod_live_ids') is None
        live = _pack_live_ids_from_viewport(
            stub, 4, stub._lod_skip_instances)
        assert int(live.size) == 0
