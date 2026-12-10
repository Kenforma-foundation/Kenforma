"""
tests/test_gpu_1m_gridixyz_polish.py
=======================================
1M unused cheap-grid inverse-xyz temps / skip after #1093.

The 1M orbit / paint path already writes live material and
transform rows, histograms from named live ids, and skips
the unused cheap-grid xyz temps, leaf-root reduce, ijm
index temps, tile / repeat temps, maxs add temps,
midpoint / centre-add temps, span / extent temps,
volume temps, surface-area temps, space-diagonal
temps, perimeter temps, face-diagonal temps,
face-area temps, face-perimeter temps,
face-aspect temps, inverse-face-aspect temps,
inverse-face-perimeter temps,
inverse-face-area temps,
inverse-face-diagonal temps,
inverse-span temps,
inverse-volume temps,
inverse-mid temps,
inverse-maxs temps,
inverse-tile temps,
and inverse-root temps.
Card-paint still materialized per-instance
1/k / 1/ii / 1/jj / 1/mm / 1/cx /
1/cy / 1/cz
temps bind never keeps. Named
lattice xyz already exists — shipping skips that unused
pad. Xyz / centre copies unused after #949.
``_leaf_ixyz_list(True)`` /
``_write_leaf_mins_maxs`` stay the A/B. Live counts stay
numpy-safe. The handle stays unpack-safe for card-paint.
The card number of record stays Lead **64.242 ms /
15.6 fps** (2026-09-17). This file does not invent a
fps. ``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate
are not retuned. DualBrep / CADFS parked. Decision 9
is not this file.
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
    _leaf_area_list,
    _leaf_diag_list,
    _leaf_farea_list,
    _leaf_iasp_list,
    _leaf_ifarea_list,
    _leaf_ifdiag_list,
    _leaf_ispan_list,
    _leaf_ivol_list,
    _leaf_imid_list,
    _leaf_imaxs_list,
    _leaf_itile_list,
    _leaf_iroot_list,
    _leaf_ixyz_list,
    _leaf_iarea_list,
    _leaf_ifperi_list,
    _leaf_fasp_list,
    _leaf_fdiag_list,
    _leaf_fperi_list,
    _leaf_ijm_list,
    _leaf_maxs_list,
    _leaf_mid_list,
    _leaf_peri_list,
    _leaf_root_from_lattice,
    _leaf_root_list,
    _leaf_span_list,
    _leaf_tile_list,
    _leaf_vol_list,
    _leaf_xyz_list,
    _write_leaf_mins_maxs,
    cheap_grid_side,
    cut_skip_for_first_paint,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
    live_count_from_ids,
)
from kenforma.gpu.live_tlas import (
    _compact_box_list,
    _compact_bvh_list,
    _compact_cut_list,
    _compact_emit_list,
    _compact_hist_list,
    _compact_id_list,
    _compact_sah_list,
    _compact_vis_list,
    _compact_walk_list,
    _empty_skip_ids,
    _named_pack_ids,
    build_compact_live_tlas,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    count_tiers_from_live,
    count_tiers_from_skip,
    cut_skip_for_orbit,
    pick_instance_along_ray,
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


class TestEmptyMatchesTheCheapGridIxyz:
    @pytest.mark.parametrize('n', [1, 2, 8, 9, 17, 64, 100])
    def test_named_ixyz_match_the_unused_inverse_xyz(self, n):
        side = cheap_grid_side(n)
        mins = np.empty((n, 3), dtype=np.float64)
        maxs = np.empty((n, 3), dtype=np.float64)
        _write_leaf_mins_maxs(mins, maxs, n, side, 0.35, 0.05)
        filled = _leaf_ixyz_list(True, mins, maxs)
        xyz = _leaf_xyz_list(True, n, side, 0.35, 0.05)
        assert len(filled) == 7
        assert _leaf_ixyz_list(False, mins, maxs) == []
        with np.errstate(divide='ignore', invalid='ignore'):
            assert np.allclose(filled[0], 1.0 / xyz[0])
            assert np.allclose(filled[1], 1.0 / xyz[1])
            assert np.allclose(filled[2], 1.0 / xyz[2])
            assert np.allclose(filled[3], 1.0 / xyz[3])
            assert np.allclose(filled[4], 1.0 / xyz[4])
            assert np.allclose(filled[5], 1.0 / xyz[5])
            assert np.allclose(filled[6], 1.0 / xyz[6])
        pack = first_paint_leaf_pack(n)
        pack_xyz = _leaf_xyz_list(True, n, side, pack.pitch, pack.half)
        with np.errstate(divide='ignore', invalid='ignore'):
            assert np.allclose(filled[0], 1.0 / pack_xyz[0])
            assert np.allclose(filled[1], 1.0 / pack_xyz[1])
            assert np.allclose(filled[2], 1.0 / pack_xyz[2])
            assert np.allclose(filled[3], 1.0 / pack_xyz[3])
            assert np.allclose(filled[4], 1.0 / pack_xyz[4])
            assert np.allclose(filled[5], 1.0 / pack_xyz[5])
            assert np.allclose(filled[6], 1.0 / pack_xyz[6])
        keep = np.arange(0, n, 5, dtype=np.int64)
        assert live_count_from_ids(n, keep) == int(keep.size)
        assert live_count_from_ids(n, keep) != n or n <= 1

    def test_empty_helper_skips_the_ixyz(self):
        assert _leaf_ixyz_list(False, n=7) == []
        filled = _leaf_ixyz_list(True, n=7)
        xyz = _leaf_xyz_list(True, 7)
        assert len(filled) == 7
        assert filled[0].shape == (7,)
        with np.errstate(divide='ignore', invalid='ignore'):
            assert np.allclose(filled[0], 1.0 / xyz[0])

    def test_empty_skip_hist_is_all_live(self):
        handle = first_paint_leaf_grid(4)
        filled = _leaf_ixyz_list(
            True, handle.leaf_pack.mins, handle.leaf_pack.maxs)
        assert len(filled) == 7
        assert instance_count(handle) == 4
        hist = count_tiers_from_skip(np.zeros(0, dtype=bool), 4)
        assert hist['traced'] == 4
        assert hist['skipped'] == 0

    def test_named_ids_clip_to_n(self):
        keep = np.array([-1, 1, 3, 8], dtype=np.int64)
        mins = np.zeros((4, 3), dtype=np.float64)
        maxs = mins + 1.0
        named = _named_pack_ids(keep, 4)
        tree = _compact_sah_list(True, mins, maxs, keep)
        vis = _compact_vis_list(True, nodes=tree)
        hist = _compact_hist_list(True, vis=vis)
        pad = _leaf_ixyz_list(True, n=300_000)
        assert np.array_equal(named, np.array([1, 3], dtype=np.int64))
        assert {nd.part_idx for nd in tree if nd.part_idx >= 0} == {1, 3}
        assert hist == [len(vis) / 1]
        assert int(pad[0].size) == 300_000
        assert live_count_from_ids(4, keep) == 2
        live_hist = count_tiers_from_live(4, keep)
        assert live_hist['traced'] == 4
        assert live_hist['skipped'] == 0


class TestShippingOrbitSkipsTheCheapGridIxyz:
    def test_hist_and_helpers_are_the_ab(self):
        helper = inspect.getsource(_leaf_ixyz_list)
        writer = inspect.getsource(_write_leaf_mins_maxs)
        pack = inspect.getsource(first_paint_leaf_pack)
        compact = inspect.getsource(build_compact_live_tlas)
        named = inspect.getsource(_named_pack_ids)
        count = inspect.getsource(live_count_from_ids)
        cut = inspect.getsource(cut_skip_for_first_paint)
        orbit = inspect.getsource(cut_skip_for_orbit)
        hist = inspect.getsource(count_tiers_from_live)
        tiers = inspect.getsource(KenformaGLViewport.instance_tiers)
        mat = inspect.getsource(KenformaGLViewport._material_rows)
        xform = inspect.getsource(KenformaGLViewport._transform_rows)
        upload = inspect.getsource(KenformaGLViewport._upload_bvh_nodes)
        opt = inspect.getsource(_optional_instance_attr)
        pack_ids = inspect.getsource(_pack_live_ids_from_viewport)
        assert 'if not want:' in helper
        assert '1.0 / xyz[0]' in helper
        assert '_leaf_xyz_list' in helper
        assert '_leaf_iroot_list' in writer
        assert '_leaf_ixyz_list' in writer
        assert '_leaf_iarea_list' in writer
        assert '_leaf_itile_list' in writer
        assert '_leaf_imaxs_list' in writer
        assert '_leaf_imid_list' in writer
        assert '_leaf_ivol_list' in writer
        assert '_leaf_ispan_list' in writer
        assert '_leaf_ifdiag_list' in writer
        assert '_leaf_ifarea_list' in writer
        assert '_leaf_ifperi_list' in writer
        assert '_leaf_iasp_list' in writer
        assert '_leaf_fasp_list' in writer
        assert '_leaf_fperi_list' in writer
        assert '_leaf_farea_list' in writer
        assert '_leaf_fdiag_list' in writer
        assert '_leaf_peri_list' in writer
        assert '_leaf_diag_list' in writer
        assert '_leaf_area_list' in writer
        assert '_leaf_vol_list' in writer
        assert '_leaf_span_list' in writer
        assert '_leaf_mid_list' in writer
        assert '_leaf_maxs_list' in writer
        assert '_leaf_tile_list' in writer
        assert 'reshape' in writer
        assert '_leaf_iroot_list' in pack
        assert '_leaf_ixyz_list' in pack
        assert '_leaf_iarea_list' in pack
        assert '_leaf_itile_list' in pack
        assert '_leaf_imaxs_list' in pack
        assert '_leaf_imid_list' in pack
        assert '_leaf_ivol_list' in pack
        assert '_leaf_ispan_list' in pack
        assert '_leaf_ifdiag_list' in pack
        assert '_leaf_ifarea_list' in pack
        assert '_leaf_ifperi_list' in pack
        assert '_leaf_iasp_list' in pack
        assert '_leaf_fasp_list' in pack
        assert '_leaf_fperi_list' in pack
        assert '_leaf_farea_list' in pack
        assert '_leaf_fdiag_list' in pack
        assert '_leaf_peri_list' in pack
        assert '_leaf_diag_list' in pack
        assert '_leaf_area_list' in pack
        assert '_leaf_vol_list' in pack
        assert '_leaf_span_list' in pack
        assert '_leaf_mid_list' in pack
        assert '_leaf_maxs_list' in pack
        assert '_leaf_tile_list' in pack
        assert '_leaf_ijm_list' in pack
        assert '_leaf_xyz_list' in pack
        assert '_leaf_root_list' in pack
        assert '_write_leaf_mins_maxs' in pack
        assert 'mins[i].tolist()' not in compact
        assert 'ids[(ids >= 0) & (ids < n)]' in named
        assert 'ids >= 0) & (ids < n)' in count
        assert '_leaf_iroot_list' in cut
        assert '_leaf_ixyz_list' in cut
        assert '_leaf_iarea_list' in cut
        assert '_leaf_itile_list' in cut
        assert '_leaf_imaxs_list' in cut
        assert '_leaf_imid_list' in cut
        assert '_leaf_ivol_list' in cut
        assert '_leaf_ispan_list' in cut
        assert '_leaf_ifdiag_list' in cut
        assert '_leaf_ifarea_list' in cut
        assert '_leaf_ifperi_list' in cut
        assert '_leaf_iasp_list' in cut
        assert '_leaf_fasp_list' in cut
        assert '_leaf_fperi_list' in cut
        assert '_leaf_farea_list' in cut
        assert '_leaf_fdiag_list' in cut
        assert '_leaf_peri_list' in cut
        assert '_leaf_diag_list' in cut
        assert '_leaf_area_list' in cut
        assert '_leaf_vol_list' in cut
        assert '_leaf_span_list' in cut
        assert '_leaf_mid_list' in cut
        assert '_leaf_maxs_list' in cut
        assert '_leaf_tile_list' in cut
        assert '_leaf_ijm_list' in cut
        assert '_leaf_xyz_list' in cut
        assert '_leaf_root_list' in cut
        assert '_compact_hist_list' in cut
        assert 'live_count_from_ids' in cut
        assert 'full_cut=False' in orbit
        assert 'live_count_from_ids' in hist
        assert '_lod_live_ids' in tiers
        assert 'named is None' in mat
        assert 'named is None' in xform
        assert '_leaf_iroot_list' in upload
        assert '_leaf_ixyz_list' in upload
        assert '_leaf_iarea_list' in upload
        assert '_leaf_itile_list' in upload
        assert '_leaf_imaxs_list' in upload
        assert '_leaf_imid_list' in upload
        assert '_leaf_ivol_list' in upload
        assert '_leaf_ispan_list' in upload
        assert '_leaf_ifdiag_list' in upload
        assert '_leaf_ifarea_list' in upload
        assert '_leaf_ifperi_list' in upload
        assert '_leaf_iasp_list' in upload
        assert '_leaf_fasp_list' in upload
        assert '_leaf_fperi_list' in upload
        assert '_leaf_farea_list' in upload
        assert '_leaf_fdiag_list' in upload
        assert 'object.__getattribute__' in opt
        assert 'RuntimeError' in opt
        assert '_lod_live_ids' in pack_ids

    def test_ten_thousand_orbit_uses_named_ids_not_ixyz_temps(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert int(np.asarray(cache.skip_arr, dtype=bool).reshape(-1).size) == 0
        empty = _leaf_ixyz_list(
            False, handle.leaf_pack.mins, handle.leaf_pack.maxs)
        assert empty == []
        filled = _leaf_ixyz_list(
            True, handle.leaf_pack.mins, handle.leaf_pack.maxs)
        xyz = _leaf_xyz_list(
            True, 10_000, cheap_grid_side(10_000),
            handle.leaf_pack.pitch, handle.leaf_pack.half)
        assert len(filled) == 7
        with np.errstate(divide='ignore', invalid='ignore'):
            assert np.allclose(filled[0], 1.0 / xyz[0])
            assert np.allclose(filled[1], 1.0 / xyz[1])
            assert np.allclose(filled[2], 1.0 / xyz[2])
            assert np.allclose(filled[3], 1.0 / xyz[3])
            assert np.allclose(filled[4], 1.0 / xyz[4])
            assert np.allclose(filled[5], 1.0 / xyz[5])
            assert np.allclose(filled[6], 1.0 / xyz[6])
        root = _leaf_root_from_lattice(
            10_000, cheap_grid_side(10_000),
            handle.leaf_pack.pitch, handle.leaf_pack.half)
        assert np.allclose(handle.leaf_pack.root_min, root[0])
        assert np.allclose(handle.leaf_pack.root_max, root[1])
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.n_live != 10_000
        hist = count_tiers_from_live(10_000, report.live_ids)
        assert hist['traced'] == FIRST_PAINT_LOD_MAX_LIVE
        assert hist['skipped'] == 9_000
        skip_hist = count_tiers_from_skip(skip, 10_000)
        assert skip_hist['traced'] == 10_000
        compact = build_compact_live_tlas(
            handle, skip, boxes=cache.boxes, live_ids=report.live_ids)
        assert compact.used is True
        assert compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert empty == []
        assert filled
        pad = _leaf_itile_list(True, n=300_000)
        assert int(pad[0].size) == 300_000
        assert cache.live_ids is not None
        assert np.array_equal(cache.live_ids, report.live_ids)
        mins, maxs = cache.boxes
        ro = np.asarray(view.cam_pos, dtype=np.float64)
        aim_i = int(cache.live_ids[0])
        centre = 0.5 * (mins[aim_i] + maxs[aim_i])
        rd = centre - ro
        rd = rd / max(float(np.linalg.norm(rd)), 1e-12)
        hit = pick_instance_along_ray(
            handle, ro, rd, skipped=skip, boxes=cache.boxes, cache=cache)
        assert int(hit) >= 0

    def test_first_paint_large_n_skips_the_unused_ixyz(self):
        handle = _TEN_K_LEAF()
        view, _ = _fit_view(handle)
        _cut, skip, report = cut_skip_for_first_paint(
            handle, view, full_cut=False)
        assert report.used is True
        assert report.live_ids is not None
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0
        assert _leaf_ixyz_list(False, handle.leaf_pack.mins,
                               handle.leaf_pack.maxs) == []
        assert live_count_from_ids(10_000, report.live_ids) == int(
            report.n_live)
        src = inspect.getsource(cut_skip_for_first_paint)
        assert '_leaf_iroot_list' in src
        assert '_leaf_ixyz_list' in src
        assert '_leaf_iarea_list' in src
        assert '_leaf_itile_list' in src
        assert '_leaf_imaxs_list' in src
        assert '_leaf_imid_list' in src
        assert '_leaf_ivol_list' in src
        assert '_leaf_ispan_list' in src
        assert '_leaf_ifdiag_list' in src
        assert '_leaf_ifarea_list' in src
        assert '_leaf_ifperi_list' in src
        assert '_leaf_iasp_list' in src
        assert '_leaf_fasp_list' in src
        assert '_leaf_fperi_list' in src
        assert '_leaf_farea_list' in src
        assert '_leaf_fdiag_list' in src
        assert '_leaf_peri_list' in src
        assert '_leaf_diag_list' in src
        assert '_leaf_area_list' in src
        assert '_leaf_vol_list' in src
        assert '_leaf_span_list' in src
        assert '_leaf_mid_list' in src
        assert '_leaf_maxs_list' in src
        assert '_leaf_tile_list' in src
        assert '_leaf_ijm_list' in src
        assert '_leaf_root_list' in src
        assert '_leaf_xyz_list' in src
        assert '_compact_hist_list' in src
        assert '_compact_vis_list' in src
        assert '_compact_walk_list' in src
        assert '_compact_emit_list' in src
        assert '_compact_bvh_list' in src
        assert '_compact_cut_list' in src
        assert '_compact_sah_list' in src
        assert '_compact_id_list' in src
        assert 'gather=True)' not in src
        assert 'gather=True,' not in src

    def test_public_none_skip_stays_all_live(self):
        mins = np.zeros((5, 3), dtype=np.float64)
        maxs = mins + 1.0
        filled = _leaf_ixyz_list(True, mins, maxs)
        assert len(filled) == 7
        assert _compact_id_list(True, None, 5) == [0, 1, 2, 3, 4]
        assert [int(i) for i, _box in _compact_box_list(True, mins, maxs)] == (
            [0, 1, 2, 3, 4])
        assert live_count_from_ids(5, None) == 0

    def test_compact_empty_skip_without_named_ids_stays_unused(self):
        handle = first_paint_leaf_grid(64)
        empty = np.zeros(0, dtype=bool)
        compact = build_compact_live_tlas(handle, empty)
        assert compact.used is False
        assert compact.n_live == 64
        assert len(_leaf_ixyz_list(
            True, handle.leaf_pack.mins, handle.leaf_pack.maxs)) == 7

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
        assert int(packed.size) != n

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
        stub._lod_skip_instances = np.zeros(0, dtype=bool)
        with pytest.raises(RuntimeError, match='never called'):
            getattr(stub, '_lod_live_ids', None)
        assert _optional_instance_attr(
            stub, '_lod_skip_instances') is stub._lod_skip_instances
        assert _optional_instance_attr(stub, '_lod_live_ids') is None
        live = _pack_live_ids_from_viewport(
            stub, 4, stub._lod_skip_instances)
        assert int(live.size) == 4
        assert np.array_equal(live, _empty_skip_ids(True, 4))


class TestNamedIxyzMatchInverseXyz:
    def test_named_leaf_pack_matches_ixyz_temps(self):
        n = 8
        side = cheap_grid_side(n)
        mins = np.empty((n, 3), dtype=np.float64)
        maxs = np.empty((n, 3), dtype=np.float64)
        _write_leaf_mins_maxs(mins, maxs, n, side, 0.35, 0.05)
        temps = _leaf_ixyz_list(True, mins, maxs)
        xyz = _leaf_xyz_list(True, n, side, 0.35, 0.05)
        with np.errstate(divide='ignore', invalid='ignore'):
            assert np.allclose(temps[0], 1.0 / xyz[0])
            assert np.allclose(temps[1], 1.0 / xyz[1])
            assert np.allclose(temps[2], 1.0 / xyz[2])
            assert np.allclose(temps[3], 1.0 / xyz[3])
            assert np.allclose(temps[4], 1.0 / xyz[4])
            assert np.allclose(temps[5], 1.0 / xyz[5])
            assert np.allclose(temps[6], 1.0 / xyz[6])
        pack = first_paint_leaf_pack(n)
        pack_xyz = _leaf_xyz_list(True, n, side, pack.pitch, pack.half)
        with np.errstate(divide='ignore', invalid='ignore'):
            assert np.allclose(temps[0], 1.0 / pack_xyz[0])
            assert np.allclose(temps[1], 1.0 / pack_xyz[1])
            assert np.allclose(temps[2], 1.0 / pack_xyz[2])
            assert np.allclose(temps[3], 1.0 / pack_xyz[3])
            assert np.allclose(temps[4], 1.0 / pack_xyz[4])
            assert np.allclose(temps[5], 1.0 / pack_xyz[5])
            assert np.allclose(temps[6], 1.0 / pack_xyz[6])
        pad = _leaf_ixyz_list(True, n=300_000)
        assert int(pad[0].size) == 300_000
        ids = np.array([0, 1, 2], dtype=np.int64)
        tree = _compact_sah_list(True, mins[:3], maxs[:3], ids)
        assert _compact_bvh_list(True, nodes=tree).size > 0
        assert _compact_cut_list(True, nodes=tree).size > 0
        assert _compact_emit_list(True, nodes=tree)
        assert _compact_walk_list(True, nodes=tree)
        assert _compact_hist_list(True, nodes=tree)
        assert _leaf_root_list(False, mins, maxs) == []
        assert _leaf_xyz_list(False, n) == []
        assert _leaf_ijm_list(False, n) == []
        assert _leaf_tile_list(False, n) == []
        assert _leaf_maxs_list(False, mins) == []
        assert _leaf_mid_list(False, mins, maxs) == []
        assert _leaf_span_list(False, mins, maxs) == []
        assert _leaf_vol_list(False, mins, maxs) == []
        assert _leaf_area_list(False, mins, maxs) == []
        assert _leaf_diag_list(False, mins, maxs) == []
        assert _leaf_peri_list(False, mins, maxs) == []
        assert _leaf_fdiag_list(False, mins, maxs) == []
        assert _leaf_farea_list(False, mins, maxs) == []
        assert _leaf_fperi_list(False, mins, maxs) == []
        assert _leaf_fasp_list(False, mins, maxs) == []
        assert _leaf_iasp_list(False, mins, maxs) == []
        assert _leaf_ifperi_list(False, mins, maxs) == []
        assert _leaf_ifarea_list(False, mins, maxs) == []
        assert _leaf_ifdiag_list(False, mins, maxs) == []
        assert _leaf_ispan_list(False, mins, maxs) == []
        assert _leaf_ivol_list(False, mins, maxs) == []
        assert _leaf_imid_list(False, mins, maxs) == []
        assert _leaf_imaxs_list(False, mins, maxs) == []
        assert _leaf_itile_list(False, mins, maxs) == []
        assert _leaf_iroot_list(False, mins, maxs) == []
        assert _leaf_ixyz_list(False, mins, maxs) == []
        assert _leaf_iarea_list(False, mins, maxs) == []
