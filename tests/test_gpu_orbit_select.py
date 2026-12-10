"""
tests/test_gpu_orbit_select.py
==============================
Interactive orbit + select after the #630 pick-id ceiling.

Not an ID-width change. Pins the quantized view key, same-key
reuse, a 15° refill, host AABB pick against the live set, and
the viewport wiring. ``DEFAULT_COH_BUDGET`` and the 4 px /
grid-8 gate are not retuned. DualBrep is out.
"""

from __future__ import annotations

import inspect
import types

import numpy as np
import pytest

from kenforma.bvh import lod_cut_enabled, set_lod_cut
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import (
    FIRST_PAINT_LOD_MAX_LIVE,
    FIRST_PAINT_LOD_MIN_INSTANCES,
    first_paint_grid_nodes,
    live_count_from_ids,
)
from kenforma.gpu.lod_cut_texture import pack_lod_cut, unpack_lod_cut
from kenforma.gpu.orbit_select import (
    ONE_M_LAPTOP_INSTANCES,
    ORBIT_REFILL_DEG,
    HostFillCache,
    cache_live_pick_boxes,
    count_tiers,
    count_tiers_from_skip,
    cut_skip_for_orbit,
    live_instance_ids,
    live_tiers_from_skip,
    one_m_laptop_paint_uses_size_free_key,
    orbit_key_includes_size,
    orbit_view_key,
    pick_instance_along_ray,
    ray_aabb_tmin_batch,
)
from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport


@pytest.fixture
def restore_lod():
    previous = set_lod_cut(False)
    yield
    set_lod_cut(previous)


def _fit_view(nodes, width=1854, height=1131):
    bb = nodes[0].bbox
    cam = OrbitCamera()
    cam.fit(bb.min, bb.max, margin=2.0, min_distance=0.05)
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
        assert ORBIT_REFILL_DEG == 15.0
        assert orbit_key_includes_size(13) is True
        assert orbit_key_includes_size(10_000) is False
        assert orbit_key_includes_size(1_000_000) is False
        assert ONE_M_LAPTOP_INSTANCES == 1_000_000
        assert one_m_laptop_paint_uses_size_free_key() is True
        assert one_m_laptop_paint_uses_size_free_key(13) is False


class TestOrbitViewKey:
    def test_a_pixel_of_orbit_stays_on_the_same_key(self):
        nodes = first_paint_grid_nodes(64)
        view, cam = _fit_view(nodes)
        key0 = orbit_view_key(view)
        cam.orbit(0.4, 0.0)
        pos = tuple(float(c) for c in cam.position())
        tgt = tuple(float(c) for c in cam.target)
        key1 = orbit_view_key(View(pos, tgt, view.fov_deg,
                                   view.width, view.height))
        assert key0 == key1

    def test_a_twenty_degree_orbit_changes_the_key(self):
        nodes = first_paint_grid_nodes(64)
        view, cam = _fit_view(nodes)
        key0 = orbit_view_key(view)
        cam.orbit(20.0, 0.0)
        pos = tuple(float(c) for c in cam.position())
        tgt = tuple(float(c) for c in cam.target)
        key1 = orbit_view_key(View(pos, tgt, view.fov_deg,
                                   view.width, view.height))
        assert key0 != key1

    def test_non_positive_refill_is_refused(self):
        view = View((0.0, 0.0, 6.0), (0.0, 0.0, 0.0))
        with pytest.raises(ValueError, match='refill_deg'):
            orbit_view_key(view, refill_deg=0.0)


class TestOrbitReuse:
    def test_same_key_returns_the_same_objects(self):
        nodes = first_paint_grid_nodes(64)
        view, _cam = _fit_view(nodes)
        cache = HostFillCache()
        cut_a, skip_a, report_a = cut_skip_for_orbit(
            nodes, view, cache=cache)
        assert cache.reused is False
        cut_b, skip_b, report_b = cut_skip_for_orbit(
            nodes, view, cache=cache)
        assert cache.reused is True
        assert cut_b is cut_a
        assert skip_b is skip_a
        assert report_b is report_a
        assert cache.rows is not None

    def test_a_key_change_refills(self):
        nodes = first_paint_grid_nodes(64)
        view, cam = _fit_view(nodes)
        cache = HostFillCache()
        cut_skip_for_orbit(nodes, view, cache=cache)
        cam.orbit(20.0, 0.0)
        pos = tuple(float(c) for c in cam.position())
        tgt = tuple(float(c) for c in cam.target)
        moved = View(pos, tgt, view.fov_deg, view.width, view.height)
        cut_skip_for_orbit(nodes, moved, p=pos, cache=cache)
        assert cache.reused is False

    def test_ten_thousand_keeps_the_live_budget(self, restore_lod):
        nodes = first_paint_grid_nodes(10_000)
        view, _cam = _fit_view(nodes)
        _cut, skip, report = cut_skip_for_orbit(nodes, view)
        assert report.used is True
        assert report.n_live == FIRST_PAINT_LOD_MAX_LIVE
        assert live_count_from_ids(10_000, report.live_ids) == (
            FIRST_PAINT_LOD_MAX_LIVE)
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0

    def test_ten_thousand_probe_reuses_the_skip(self, restore_lod):
        """#644 put w×h in every key. A preflight probe then refilled."""
        nodes = first_paint_grid_nodes(10_000)
        view, _cam = _fit_view(nodes, 1854, 1131)
        cache = HostFillCache()
        _cut, skip, report = cut_skip_for_orbit(nodes, view, cache=cache)
        probe = View(view.cam_pos, view.cam_target, view.fov_deg, 231, 141)
        assert orbit_view_key(view) != orbit_view_key(probe)
        assert orbit_view_key(view, include_size=False) == \
            orbit_view_key(probe, include_size=False)
        _cut2, skip2, report2 = cut_skip_for_orbit(
            nodes, probe, cache=cache)
        assert cache.reused is True
        assert skip2 is skip
        assert report2 is report

    def test_sixty_four_probe_still_refills(self):
        nodes = first_paint_grid_nodes(64)
        view, _cam = _fit_view(nodes, 1854, 1131)
        cache = HostFillCache()
        cut_skip_for_orbit(nodes, view, cache=cache)
        probe = View(view.cam_pos, view.cam_target, view.fov_deg, 231, 141)
        cut_skip_for_orbit(nodes, probe, cache=cache)
        assert cache.reused is False


class TestHostPick:
    def test_a_ray_through_a_box_hits_it(self):
        mins = np.array([[-1.0, -1.0, -1.0]], dtype=np.float64)
        maxs = np.array([[1.0, 1.0, 1.0]], dtype=np.float64)
        t = ray_aabb_tmin_batch((0.0, 0.0, -4.0), (0.0, 0.0, 1.0),
                                mins, maxs)
        assert t.shape == (1,)
        assert t[0] == pytest.approx(3.0, abs=1e-9)

    def test_a_fitted_ray_hits_a_live_instance(self):
        nodes = first_paint_grid_nodes(64)
        view, _cam = _fit_view(nodes)
        cache = HostFillCache()
        _cut, skip, _report = cut_skip_for_orbit(nodes, view, cache=cache)
        ro = np.asarray(view.cam_pos, dtype=np.float64)
        live = [i for i, s in enumerate(skip) if not s]
        assert live
        mins, maxs = cache.boxes
        centre = 0.5 * (mins[live[0]] + maxs[live[0]])
        rd = centre - ro
        rd = rd / max(float(np.linalg.norm(rd)), 1e-12)
        hit = pick_instance_along_ray(
            nodes, ro, rd, skipped=skip, boxes=cache.boxes)
        assert hit >= 0
        assert skip[hit] is False
        miss = pick_instance_along_ray(
            nodes, ro, -rd, skipped=skip, boxes=cache.boxes)
        assert miss == -1
        assert pick_instance_along_ray(
            nodes, ro, rd, skipped=cache.skip_arr,
            boxes=cache.boxes) == hit
        assert pick_instance_along_ray(nodes, ro, rd, cache=cache) == hit
        assert cache.live_ids is not None
        assert cache.live_mins is not None
        assert cache.live_mins.shape[0] == cache.live_ids.size

    def test_cached_live_boxes_match_the_skip_scan(self):
        nodes = first_paint_grid_nodes(64)
        view, _cam = _fit_view(nodes)
        cache = HostFillCache()
        cut_skip_for_orbit(nodes, view, cache=cache)
        ro = np.asarray(view.cam_pos, dtype=np.float64)
        live = live_instance_ids(64, skipped=cache.skip_arr)
        assert np.array_equal(live, cache.live_ids)
        centre = 0.5 * (cache.boxes[0][live[0]] + cache.boxes[1][live[0]])
        rd = centre - ro
        rd = rd / max(float(np.linalg.norm(rd)), 1e-12)
        scan = pick_instance_along_ray(
            nodes, ro, rd, skipped=cache.skip_arr, boxes=cache.boxes)
        cached = pick_instance_along_ray(nodes, ro, rd, cache=cache)
        assert scan == cached
        assert scan >= 0

    def test_a_skipped_instance_is_not_picked(self):
        nodes = first_paint_grid_nodes(4)
        n = 4
        skip = [True] * n
        ro = (0.0, 0.0, 6.0)
        rd = (0.0, 0.0, -1.0)
        assert pick_instance_along_ray(nodes, ro, rd, skipped=skip) == -1


class TestLiveInstanceIds:
    def test_cached_ids_win_over_a_stale_skip(self):
        ids = live_instance_ids(8, skipped=[True] * 8,
                                live_ids=np.array([2, 5], dtype=np.int64))
        assert list(ids) == [2, 5]

    def test_empty_skip_is_all_live(self):
        assert list(live_instance_ids(3)) == [0, 1, 2]
        assert live_instance_ids(0).size == 0

    def test_cache_helper_clears_without_boxes(self):
        cache = HostFillCache()
        cache.skip_arr = np.array([False, True], dtype=bool)
        cache_live_pick_boxes(cache)
        assert cache.live_ids is None


class TestLiveTiers:
    def test_skip_becomes_trace_or_skip(self):
        tiers = live_tiers_from_skip([True, False, True], 3)
        assert list(tiers) == [TIER_SKIP, TIER_TRACE, TIER_SKIP]
        hist = count_tiers(tiers)
        assert hist == {'traced': 1, 'bricked': 0, 'skipped': 2, 'other': 0}

    def test_empty_is_empty(self):
        assert live_tiers_from_skip(None, 0).size == 0
        assert count_tiers([])['traced'] == 0

    def test_skip_mask_histogram_matches_the_fill(self):
        skip = [True, False, True]
        assert count_tiers_from_skip(skip, 3) == count_tiers(
            live_tiers_from_skip(skip, 3))
        assert count_tiers_from_skip(None, 0) == {
            'traced': 0, 'bricked': 0, 'skipped': 0, 'other': 0}


class TestVectorizedLodPack:
    def test_pack_round_trips_cut_and_skip(self):
        nodes = first_paint_grid_nodes(32)
        view, _cam = _fit_view(nodes)
        cut, skip, report = cut_skip_for_orbit(nodes, view)
        rows = pack_lod_cut(nodes, selected=cut, skipped=skip,
                            dead=report.dead)
        decoded_cut, decoded_skip = unpack_lod_cut(rows, len(nodes))
        for i, nd in enumerate(nodes):
            if nd.part_idx < 0:
                assert decoded_cut[i] is bool(cut[i])
        assert any(decoded_skip)


class TestViewportWiring:
    def test_pack_reuses_on_the_same_key(self, restore_lod):
        nodes = first_paint_grid_nodes(64)
        view, cam = _fit_view(nodes)
        set_lod_cut(True)
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=cam,
            framebuffer_size=lambda: (view.width, view.height),
        )
        a = KenformaGLViewport._lod_cut_pack(stub)
        b = KenformaGLViewport._lod_cut_pack(stub)
        assert a is not None and b is not None
        assert a[1] is b[1]
        assert a[2] is b[2]
        assert stub._lod_skip_instances is b[2]
        assert a[3][0] == id(nodes)

    def test_pick_at_does_not_fall_back_to_host(self):
        """A selection click with no buffer is a miss.

        ``pick_instance_host`` stays for the orbit suite and the
        benchmark. It is not what a click calls.
        """
        src = inspect.getsource(KenformaGLViewport.pick_at)
        assert 'pick_instance_host' not in src
        host = inspect.getsource(KenformaGLViewport.pick_instance_host)
        assert 'pick_instance_along_ray' in host
        assert 'cache=cache' in host

    def test_large_n_tiers_use_the_skip(self):
        src = inspect.getsource(KenformaGLViewport.instance_tiers)
        assert 'first_paint_lod_wanted' in src
        assert '_lod_skip_instances' in src
        assert 'live_tiers_from_skip' in src
        assert 'return []' in src
        paint = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert 'count_tiers_from_skip' in paint

    def test_paint_fills_the_skip_before_tiers(self):
        src = inspect.getsource(KenformaGLViewport._paint_frame_body)
        assert src.index('_upload_instance_gpu_state') < src.index(
            'instance_tiers')

    def test_lod_stamp_does_not_repeat_the_size(self):
        src = inspect.getsource(KenformaGLViewport._lod_cut_pack)
        assert 'stamp = (id(nodes), cache.key)' in src
        assert 'stamp = (id(nodes), cache.key, int(w), int(h))' not in src

    def test_box_targets_drop_skipped_instances(self):
        src = inspect.getsource(KenformaGLViewport._box_targets)
        assert '_lod_skip_instances' in src
        assert 'live_ids' in src
        assert 'from kenforma.gpu.orbit_select import live_instance_ids' not in src

    def test_orbit_select_exports_live_instance_ids(self):
        import kenforma.gpu.orbit_select as orbit_select
        assert 'live_instance_ids' in orbit_select.__all__
        assert callable(orbit_select.live_instance_ids)
        # Viewport must keep working if this name is imported after
        # KenformaGLViewport — the #702 laptop ImportError.
        from kenforma.ui.gl.viewport import KenformaGLViewport as _VP
        from kenforma.gpu.orbit_select import live_instance_ids as exported
        assert exported is orbit_select.live_instance_ids
        assert 'from kenforma.gpu.orbit_select import live_instance_ids' not in (
            inspect.getsource(_VP._box_targets))

    def test_pick_at_still_decodes_the_pixel_when_gl_works(self):
        src = inspect.getsource(KenformaGLViewport.pick_at)
        assert 'decode_instance_id' in src
        assert 'rgba[0]' not in src
