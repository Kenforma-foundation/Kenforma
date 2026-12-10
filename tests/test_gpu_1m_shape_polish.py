"""
tests/test_gpu_1m_shape_polish.py
=================================
1M unused NO_SHAPE stamp / live-only pack after #779.

The 1M orbit / paint path already writes live material and
transform rows and skips the unused TIER_SKIP stamp. Live
transform pack still stamped NO_SHAPE across the whole 1M
table the compact live TLAS never fetches. Shipping pack
writes live rows and skips that unused stamp. Live counts
stay numpy-safe. The handle stays unpack-safe for
card-paint. The card number of record stays Lead #684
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
from kenforma.gpu.transform_texture import (
    NO_SHAPE,
    pack_transforms,
    unpack_transform,
)
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


@functools.lru_cache(maxsize=1)
def _TEN_K_LEAF():
    return first_paint_leaf_grid(10_000)


def _rotation(angle, axis=2):
    c, s = np.cos(angle), np.sin(angle)
    r = np.eye(3)
    i, j = [k for k in range(3) if k != axis]
    r[i, i] = c
    r[i, j] = -s
    r[j, i] = s
    r[j, j] = c
    return r


def _entry(i=0):
    return (_rotation(0.3 * (i + 1)), (float(i), 0.5, -0.25), i % 4)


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


class TestNoStampMatchesStampOnLiveRows:
    @pytest.mark.parametrize('n', [1, 2, 8, 17, 64, 256, 1025])
    def test_live_rows_match_the_stamp(self, n):
        skip = np.zeros(n, dtype=bool)
        skip[::3] = True
        if np.all(skip):
            skip[0] = False
        proto = (np.eye(3), (0.0, 0.0, 0.0), 0)
        stamped = pack_transforms(
            proto, skipped=skip, n_instances=n, stamp=True)
        live = pack_transforms(
            proto, skipped=skip, n_instances=n, stamp=False)
        live_ids = np.flatnonzero(~skip)
        for i in live_ids:
            a_r, a_t, a_k = unpack_transform(stamped, int(i))
            b_r, b_t, b_k = unpack_transform(live, int(i))
            assert a_r == pytest.approx(b_r, abs=1e-6)
            assert a_t == pytest.approx(b_t, abs=1e-6)
            assert int(a_k) == int(b_k)
            assert int(a_k) == 0
        for i in np.flatnonzero(skip):
            assert unpack_transform(stamped, int(i))[2] == int(NO_SHAPE)
            assert unpack_transform(live, int(i))[2] == 0

    def test_stamp_default_keeps_the_775_sentinel(self):
        skip = np.array([True, False, True])
        default = pack_transforms(
            (np.eye(3), (0.0, 0.0, 0.0), 0), skipped=skip)
        assert unpack_transform(default, 0)[2] == int(NO_SHAPE)
        assert unpack_transform(default, 1)[2] == 0

    def test_heterogeneous_live_rows_keep_their_values(self):
        entries = [_entry(i) for i in range(8)]
        skip = np.array([True, False, True, False, False, True, False, True])
        stamped = pack_transforms(entries, skipped=skip, stamp=True)
        live = pack_transforms(entries, skipped=skip, stamp=False)
        for i in (1, 3, 4, 6):
            a_r, a_t, a_k = unpack_transform(stamped, i)
            b_r, b_t, b_k = unpack_transform(live, i)
            assert a_r == pytest.approx(b_r, abs=1e-6)
            assert a_t == pytest.approx(b_t, abs=1e-6)
            assert int(a_k) == int(b_k)
        for i in (0, 2, 5, 7):
            assert unpack_transform(stamped, i)[2] == int(NO_SHAPE)
            assert unpack_transform(live, i)[2] == 0

    def test_empty_skip_writes_every_row_either_way(self):
        proto = (np.eye(3), (1.0, 2.0, 3.0), 2)
        skip = np.zeros(4, dtype=bool)
        stamped = pack_transforms(
            proto, skipped=skip, n_instances=4, stamp=True)
        live = pack_transforms(
            proto, skipped=skip, n_instances=4, stamp=False)
        for i in range(4):
            a_r, a_t, a_k = unpack_transform(stamped, i)
            b_r, b_t, b_k = unpack_transform(live, i)
            assert a_r == pytest.approx(b_r, abs=1e-6)
            assert a_t == pytest.approx(b_t, abs=1e-6)
            assert int(a_k) == int(b_k)


class TestShippingCardPaintSkipsTheStamp:
    def test_pack_transforms_source_keeps_the_ab(self):
        import kenforma.gpu.transform_texture as tt
        src = inspect.getsource(pack_transforms)
        mod = inspect.getsource(tt)
        assert 'stamp' in src
        assert '_fill_transform_texels_live' in src
        assert '_stamp_transform_sentinels' in mod

    def test_viewport_adaptor_skips_the_stamp_on_large_n(self):
        src = inspect.getsource(KenformaGLViewport._transform_rows)
        assert 'first_paint_lod_wanted' in src
        assert 'stamp=False' in src
        assert 'skipped=skip_a' in src

    def test_ten_thousand_orbit_no_stamp_matches_stamp_on_live(self):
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
        proto = (np.eye(3), (0.0, 0.0, 0.0), 0)
        skip_a = _live_skip_table(True, 10_000, report.live_ids)
        stamped = pack_transforms(
            proto, skipped=skip_a, n_instances=10_000, stamp=True)
        live = pack_transforms(
            proto, skipped=skip_a, n_instances=10_000, stamp=False)
        live_ids = np.flatnonzero(~skip_a)
        assert live_ids.size == FIRST_PAINT_LOD_MAX_LIVE
        for i in live_ids[:8]:
            a_r, a_t, a_k = unpack_transform(stamped, int(i))
            b_r, b_t, b_k = unpack_transform(live, int(i))
            assert a_r == pytest.approx(b_r, abs=1e-6)
            assert a_t == pytest.approx(b_t, abs=1e-6)
            assert int(a_k) == int(b_k)
        skipped = np.flatnonzero(skip_a)
        assert unpack_transform(stamped, int(skipped[0]))[2] == int(NO_SHAPE)
        assert unpack_transform(live, int(skipped[0]))[2] == 0

    def test_viewport_large_n_skips_the_unused_stamp(self):
        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        proto = (np.eye(3), (0.13, 0.0, 0.0), 0)
        entries = [proto] * n
        stub = KenformaGLViewport.__new__(KenformaGLViewport)
        stub._lod_skip_instances = skip
        rows = KenformaGLViewport._transform_rows(stub, entries)
        r, t, k = unpack_transform(rows, 0)
        assert k == 0
        assert t == pytest.approx([0.13, 0.0, 0.0], abs=1e-6)
        # Shipping large-N pack skips the unused zeros fill.
        # Compact live TLAS never fetches a skipped row.
        assert live_count_from_skip(skip, n) == 4
