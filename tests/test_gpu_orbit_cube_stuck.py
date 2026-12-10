"""
tests/test_gpu_orbit_cube_stuck.py
==================================
Fitted-orbit must not stick a multi-instance assembly on the
root AABB cube.

Middle-drag turns ``uLodCut`` on and never clears it. #509's
desired cut selects only the root when no leaf is near
(``bd > r · BVH_EXACT_K``). A fitted camera on a starfighter-
scale assembly is that query: every part fills the view, every
leaf is still "far", and ``else if (_lodCut(_nd))`` box-and-
stops at the root. The model becomes one cube and stays that
way until restart.

This file pins the host path without the starfighter asset.
A 13-instance spread (same leaf count as the ship) plus a
64-instance cluster catch the small-scene pack. A 10k cheap-
grid / live TLAS / first-paint / PVS orbit refill catches a
live-set collapse to one box. Cloud-tier: no card, no paint.

``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not
retuned. DualBrep / CADFS parked. Decision 9 is not this file.
"""

from __future__ import annotations

import functools
import inspect
import types

import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    TraverseProfile,
    scene_distance,
    set_lod_cut,
)
from kenforma.gpu.coherence_lod import (
    DEFAULT_COH_BUDGET,
    all_leaves_selected,
    desired_selection,
)
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
    first_paint_leaf_grid,
    live_count_from_ids,
)
from kenforma.gpu.lod_cut_texture import unpack_lod_cut
from kenforma.gpu.orbit_select import (
    HostFillCache,
    cut_is_root_impostor,
    cut_skip_for_orbit,
    display_cut_for_orbit,
)
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


@pytest.fixture
def restore_lod():
    previous = set_lod_cut(False)
    yield
    set_lod_cut(previous)


@functools.lru_cache(maxsize=1)
def _TEN_K_GRID():
    return first_paint_grid_nodes(10_000)


@functools.lru_cache(maxsize=1)
def _TEN_K_LEAF():
    return first_paint_leaf_grid(10_000)


def _starfighter_scale_nodes():
    """13 mixed AABBs, same leaf count as ``examples/starfighter``."""
    parts = [
        (0, AABB(min=[-0.6, -0.15, -0.15], max=[0.6, 0.15, 0.15])),
    ]
    offsets = (
        (0.2, 0.35, 0.0),
        (0.2, -0.35, 0.0),
        (0.2, 0.0, 0.35),
        (0.2, 0.0, -0.35),
    )
    for i, (x, y, z) in enumerate(offsets, 1):
        parts.append((i, AABB(min=[x - 0.26, y - 0.125, z - 0.095],
                              max=[x + 0.26, y + 0.125, z + 0.095])))
    for i, (x, y, z) in enumerate(offsets, 5):
        parts.append((i, AABB(min=[x - 0.08, y - 0.08, z - 0.12],
                              max=[x + 0.08, y + 0.08, z + 0.12])))
    for i, (x, y, z) in enumerate(offsets, 9):
        parts.append((i, AABB(min=[x + 0.2, y - 0.03, z - 0.03],
                              max=[x + 0.45, y + 0.03, z + 0.03])))
    return BVHBuilder().build(parts)


def _cluster(n=64, pitch=0.12, half=0.04):
    side = max(1, int(round(n ** (1.0 / 3.0))))
    parts = []
    for k in range(n):
        i, j, m = k % side, (k // side) % side, k // (side * side)
        c = ((i - side / 2) * pitch,
             (j - side / 2) * pitch,
             (m - side / 2) * pitch)
        parts.append((k, AABB(min=[c[a] - half for a in range(3)],
                              max=[c[a] + half for a in range(3)])))
    return BVHBuilder().build(parts)


def _fit_view(nodes, width=1854, height=1131, margin=2.2):
    leaf = getattr(nodes, 'leaf_pack', None)
    pack = None if leaf is not None else getattr(nodes, 'grid_pack', None)
    root = (leaf.root_bbox if leaf is not None
            else pack.root_bbox if pack is not None else None)
    if root is not None:
        bb_min = [float(c) for c in root[0]]
        bb_max = [float(c) for c in root[1]]
    else:
        bb = nodes[0].bbox
        bb_min, bb_max = bb.min, bb.max
    cam = OrbitCamera()
    cam.fit(bb_min, bb_max, margin=margin, min_distance=0.05)
    pos = tuple(float(c) for c in cam.position())
    tgt = tuple(float(c) for c in cam.target)
    return View(pos, tgt, float(cam.fov), int(width), int(height)), cam


def _leaf_sdf(nodes):
    leaves = {nd.part_idx: nd for nd in nodes if nd.part_idx >= 0}

    def leaf_sdf(idx, p):
        return leaves[idx].bbox.distance_to(p)

    return leaf_sdf


class TestTheConstantsAreUntouched:
    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8
        assert FIRST_PAINT_LOD_MIN_INSTANCES == 10_000
        assert FIRST_PAINT_LOD_MAX_LIVE == 1_000


class TestDesiredCutIsTheRootCubeOnAFit:
    """The bug's precondition: #509 at a fitted eye is one box."""

    def test_thirteen_instances_want_the_root(self):
        nodes = _starfighter_scale_nodes()
        view, _cam = _fit_view(nodes)
        cut = desired_selection(nodes, view.cam_pos)
        assert cut_is_root_impostor(nodes, cut)
        assert cut[0] and cut.count(True) == 1
        first = cut_skip_for_first_paint(nodes, view)[0]
        assert cut_is_root_impostor(nodes, first)

    def test_display_cut_replaces_the_root(self):
        nodes = _starfighter_scale_nodes()
        view, _cam = _fit_view(nodes)
        raw = desired_selection(nodes, view.cam_pos)
        got = display_cut_for_orbit(nodes, raw)
        assert got == all_leaves_selected(nodes)
        assert not cut_is_root_impostor(nodes, got)
        assert display_cut_for_orbit(nodes, None) is None


class TestOrbitPackDoesNotStickAsACube:
    def test_thirteen_instance_orbit_keeps_leaves(self):
        nodes = _starfighter_scale_nodes()
        view, _cam = _fit_view(nodes)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert report.n_instances == 13
        assert report.n_live == 13
        assert not any(skip)
        assert not cut_is_root_impostor(nodes, cut)
        packed_cut, packed_skip = unpack_lod_cut(cache.rows, len(nodes))
        assert packed_cut[0] is False
        assert packed_cut.count(True) == 0
        assert not any(packed_skip)
        lod = TraverseProfile()
        scene_distance(nodes, _leaf_sdf(nodes), list(view.cam_pos),
                       near_first=True, profile=lod, lod_cut=cut,
                       skipped=skip)
        assert lod.lod_stops == 0
        assert lod.visits > 1

    def test_a_second_orbit_does_not_re_collapse(self):
        nodes = _starfighter_scale_nodes()
        view, cam = _fit_view(nodes)
        cache = HostFillCache()
        cut_skip_for_orbit(nodes, view, cache=cache)
        cam.orbit(20.0, 8.0)
        pos = tuple(float(c) for c in cam.position())
        nxt = View(pos, tuple(float(c) for c in cam.target),
                   float(cam.fov), view.width, view.height)
        cut, skip, report = cut_skip_for_orbit(nodes, nxt, cache=cache)
        assert cache.reused is False
        assert report.n_live == 13
        assert not cut_is_root_impostor(nodes, cut)
        lod = TraverseProfile()
        scene_distance(nodes, _leaf_sdf(nodes), list(pos),
                       near_first=True, profile=lod, lod_cut=cut,
                       skipped=skip)
        assert lod.lod_stops == 0
        assert lod.visits > 1

    def test_dense_cluster_below_the_live_gate_stays_expanded(self):
        nodes = _cluster(64)
        view, _cam = _fit_view(nodes)
        assert cut_is_root_impostor(
            nodes, desired_selection(nodes, view.cam_pos))
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert report.n_instances == 64
        # A fitted cluster can lose a few cells to PVS. The bug is
        # n_live collapsing to one root box, not a handful of skips.
        assert report.n_live > 1
        assert report.n_live == 64 - report.n_pvs
        assert not cut_is_root_impostor(nodes, cut)
        assert cache.compact is None or cache.compact.used is False
        lod = TraverseProfile()
        scene_distance(nodes, _leaf_sdf(nodes), list(view.cam_pos),
                       near_first=True, profile=lod, lod_cut=cut,
                       skipped=skip)
        assert lod.lod_stops == 0
        assert lod.visits > 1


class TestViewportOrbitPackUsesTheDisplayCut:
    def test_lod_cut_pack_does_not_upload_the_root(self, restore_lod):
        nodes = _starfighter_scale_nodes()
        view, cam = _fit_view(nodes)
        set_lod_cut(True)
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=cam,
            framebuffer_size=lambda: (view.width, view.height),
        )
        packed = KenformaGLViewport._lod_cut_pack(stub)
        assert packed is not None
        rows, cut, skip, _stamp = packed
        assert not cut_is_root_impostor(nodes, cut)
        decoded, dead = unpack_lod_cut(rows, len(nodes))
        assert decoded[0] is False
        assert decoded.count(True) == 0
        assert not any(dead)
        assert not any(skip)

    def test_orbit_helper_calls_the_display_cut(self):
        src = inspect.getsource(cut_skip_for_orbit)
        assert 'display_cut_for_orbit' in src
        assert 'cut_skip_for_first_paint' in src
        pack = inspect.getsource(KenformaGLViewport._lod_cut_pack)
        assert 'cut_skip_for_orbit' in pack


class TestLiveTlasOrbitDoesNotCollapseToOneBox:
    """10k first-paint / PVS / compact live TLAS after a fit + orbit."""

    def test_ten_k_fit_keeps_the_live_budget(self):
        nodes = _TEN_K_GRID()
        view, cam = _fit_view(nodes, margin=2.0)
        cache = HostFillCache()
        cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        assert report.n_instances == 10_000
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert report.used is True
        assert cache.compact is not None and cache.compact.used is True
        assert cache.compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, cache.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert cut is None or not cut_is_root_impostor(nodes, cut)
        packed_cut, packed_skip = unpack_lod_cut(
            cache.rows, cache.compact.n_compact)
        assert packed_cut.count(True) == 0
        assert not any(packed_skip)
        cam.orbit(18.0, 6.0)
        nxt = View(tuple(float(c) for c in cam.position()),
                   tuple(float(c) for c in cam.target),
                   float(cam.fov), view.width, view.height)
        _cut2, _skip2, report2 = cut_skip_for_orbit(nodes, nxt, cache=cache)
        assert report2.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.compact.used is True
        assert cache.compact.n_live == FIRST_PAINT_LOD_MAX_LIVE

    def test_ten_k_leaf_handle_stays_live_after_orbit(self):
        handle = _TEN_K_LEAF()
        view, cam = _fit_view(handle, margin=2.0)
        cache = HostFillCache()
        _cut, _skip, report = cut_skip_for_orbit(handle, view, cache=cache)
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert cache.compact is not None and cache.compact.used is True
        cam.orbit(22.0, -4.0)
        nxt = View(tuple(float(c) for c in cam.position()),
                   tuple(float(c) for c in cam.target),
                   float(cam.fov), view.width, view.height)
        _cut2, _skip2, report2 = cut_skip_for_orbit(handle, nxt, cache=cache)
        assert report2.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, cache.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert cache.compact.n_live == FIRST_PAINT_LOD_MAX_LIVE
