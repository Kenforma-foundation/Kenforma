"""
tests/test_gpu_live_tlas.py
==========================
Compact TLAS over the live-budget set.

#684 measured 1M × bracket at 1854×1131 on Lead's laptop:
217.069 ms / 4.6 fps. That number is not re-measured here and
is not invented. This file pins the host path: a SAH tree over
the live AABBs keeps original part_idx, walks only the live
union, and visits fewer nodes than the shipping 2N−1 + skip
walk.

Cloud-tier: no card, no paint. ``DEFAULT_COH_BUDGET`` and the
4 px / grid-8 gate are not retuned. DualBrep / CADFS out.
Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import types

import pytest

from kenforma.bvh import TraverseProfile, scene_distance
from kenforma.gpu import bvh_texture as bt
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
)
from kenforma.gpu.live_tlas import (
    build_compact_live_tlas,
    compact_live_tlas_wanted,
    compiled_emit_needs_array,
    live_part_indices,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut, unpack_lod_cut
from kenforma.gpu.orbit_select import HostFillCache, cut_skip_for_orbit
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View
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


class TestTheGateIsTheLiveBudget:
    def test_below_ten_thousand_stays_off(self):
        assert compact_live_tlas_wanted(1_000, 500) is False
        assert compact_live_tlas_wanted(9_999, 1_000) is False

    def test_ten_thousand_with_a_subset_turns_on(self):
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000
        assert compact_live_tlas_wanted(10_000, 1_000) is True

    def test_all_live_keeps_the_shipping_tree(self):
        assert compact_live_tlas_wanted(10_000, 10_000) is False

    def test_empty_live_is_off(self):
        assert compact_live_tlas_wanted(10_000, 0) is False

    def test_negative_live_is_refused(self):
        with pytest.raises(ValueError, match='n_live'):
            compact_live_tlas_wanted(10_000, -1)

    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000


class TestCompactTreeKeepsInstanceIds:
    def test_leaves_are_the_live_part_indices(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        _cut, skip, report = cut_skip_for_first_paint(nodes, view)
        compact = build_compact_live_tlas(nodes, skip)
        assert compact.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        live = set(live_part_indices(skip, report.n_instances))
        got = {nd.part_idx for nd in compact.nodes if nd.part_idx >= 0}
        assert got == live
        assert compact.n_compact == 2 * len(live) - 1
        assert compact.n_full_nodes == len(nodes)

    def test_below_the_gate_returns_unused(self):
        nodes = first_paint_grid_nodes(64)
        skip = [False] * 64
        compact = build_compact_live_tlas(nodes, skip)
        assert compact.used is False
        assert compact.nodes == []


class TestCompactWalkIsTheLiveUnion:
    def test_fewer_visits_same_live_leaves(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        _cut, skip, report = cut_skip_for_first_paint(nodes, view)
        compact = build_compact_live_tlas(nodes, skip)
        live = {i for i, s in enumerate(skip) if not s}
        leaves = {nd.part_idx: nd for nd in nodes if nd.part_idx >= 0}

        def leaf_sdf(idx, p):
            return leaves[idx].bbox.distance_to(p)

        cam = list(view.cam_pos)
        tgt = list(view.cam_target)
        points = [
            [cam[a] + t * (tgt[a] - cam[a]) for a in range(3)]
            for t in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]
        full = TraverseProfile()
        cpt = TraverseProfile()
        for p in points:
            scene_distance(nodes, leaf_sdf, p, near_first=True,
                           profile=full, skipped=skip, dead=report.dead)
            scene_distance(compact.nodes, leaf_sdf, p, near_first=True,
                           profile=cpt)
        assert set(full.leaf_ids) <= live
        assert set(cpt.leaf_ids) <= live
        assert set(full.leaf_ids) == set(cpt.leaf_ids)
        assert cpt.visits < full.visits
        print(
            f'\n10k compact-live-TLAS host walk (not a paint; '
            f'Lead 1M card fps stays 217.069 ms / 4.6 fps): '
            f'live {report.n_live}/{report.n_instances}; '
            f'full {full.visits / len(points):.1f} vis/q → '
            f'compact {cpt.visits / len(points):.1f} vis/q',
            flush=True,
        )


class TestForceArrayPackMatchesATiledEmit:
    def test_compact_pack_is_a_one_layer_array(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        _cut, skip, _report = cut_skip_for_first_paint(nodes, view)
        compact = build_compact_live_tlas(nodes, skip)
        packed = bt.pack_bvh_nodes(compact.nodes, force_array=True)
        spec = bt.upload_spec(packed)
        assert spec['target'] == '2d_array'
        assert spec['layers'] == 1
        assert packed.nbytes < 200_000
        default = bt.pack_bvh_nodes(compact.nodes)
        assert bt.upload_spec(default)['target'] == '2d'

    def test_lod_cut_force_array_is_all_live(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        _cut, skip, _report = cut_skip_for_first_paint(nodes, view)
        compact = build_compact_live_tlas(nodes, skip)
        rows = pack_lod_cut(compact.nodes, force_array=True)
        assert bt.upload_spec(rows)['target'] == '2d_array'
        _cut, dead = unpack_lod_cut(rows, compact.n_compact)
        assert not any(dead)

    def test_one_million_nodes_still_need_the_array_emit(self):
        assert compiled_emit_needs_array(1_999_999) is True
        assert compiled_emit_needs_array(1_999) is False


class TestOrbitCacheStoresTheCompactTree:
    def test_a_refill_builds_compact_and_a_reuse_keeps_it(self):
        nodes = _TEN_K_GRID()
        view, _ = _fit_view(nodes)
        cache = HostFillCache()
        cut_skip_for_orbit(nodes, view, cache=cache)
        assert cache.compact is not None
        assert cache.compact.used is True
        first = cache.compact
        cut_skip_for_orbit(nodes, view, cache=cache)
        assert cache.reused is True
        assert cache.compact is first


class TestViewportUploadsTheCompactTree:
    def test_upload_bvh_prefers_compact_nodes(self):
        nodes = _TEN_K_GRID()
        view, cam = _fit_view(nodes)
        cache = HostFillCache()
        cut_skip_for_orbit(nodes, view, cache=cache)
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _orbit_fill_cache=cache,
            _bvh_uploaded=None,
            _bvh_tex=None,
            _bvh_tex_target=None,
            _camera=cam,
            framebuffer_size=lambda: (view.width, view.height),
            BVH_NODE_UNIT=0,
        )
        seen = {}

        def fake_pack(upload, culled=None, *, force_array=False):
            seen['n'] = len(upload)
            seen['force_array'] = force_array
            seen['culled'] = culled
            return object()

        def fake_upload(self, rows, tex_attr, target_attr, unit):
            seen['uploaded'] = True

        import kenforma.gpu.bvh_texture as bvh_tex
        orig_pack = bvh_tex.pack_bvh_nodes
        try:
            bvh_tex.pack_bvh_nodes = fake_pack
            stub._upload_rgba32_table = types.MethodType(fake_upload, stub)
            assert KenformaGLViewport._upload_bvh_nodes(stub) is True
        finally:
            bvh_tex.pack_bvh_nodes = orig_pack
        assert seen['n'] == cache.compact.n_compact
        assert seen['force_array'] is False
        assert seen['uploaded'] is True
        assert stub._bvh_uploaded[1] == id(cache.compact.nodes)
