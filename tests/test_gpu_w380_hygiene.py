"""
tests/test_gpu_w380_hygiene.py
=============================
Wave 380 GPU hygiene pins.

The named-clip gates used to run, and be discarded, inside
``KenformaGLViewport.instance_tiers`` (about 3,620 ``(False)``
calls on the frame path). They are gone. ``live_tlas`` keeps
the same runtime results in a data table, under 50 MiB.

Vectors below were checked against the executable bodies at
main ``e4e530889408035c92ad97d54d4a5cbebc3644b3``. The card
record stays **64.242 ms / 15.6 fps**. This file does not
measure a frame.
"""

from __future__ import annotations

import hashlib
import importlib.util
import inspect
from pathlib import Path

import numpy as np

from kenforma.gpu.culling import TIER_SKIP, TIER_TRACE, select_tiers
from kenforma.gpu.first_paint_lod import (
    cut_skip_for_first_paint,
    first_paint_grid_nodes,
    first_paint_lod_wanted,
)
from kenforma.gpu.live_tlas import (
    _NAMED_CLIP_CHAIN,
    _named_excess_clip,
    _named_kurt_clip,
    _named_ozaku_w379_double_clip,
    _named_pick_clip,
    _named_tier_clip,
    _named_union_clip,
    build_compact_live_tlas,
    compact_live_tlas_wanted,
    compiled_emit_needs_array,
)
from kenforma.gpu.orbit_select import live_tiers_from_skip
from kenforma.gpu.pvs_lod import View
from kenforma.ui.gl.camera import OrbitCamera
from kenforma.ui.gl.viewport import KenformaGLViewport

import kenforma.gpu.live_tlas as live_tlas

REPO_ROOT = Path(__file__).resolve().parent.parent
_BLOB_LIMIT = 50 * 1024 * 1024
# 10k first-paint compact tree at the Z-up Front-Right-Top home.
# The skip set follows OrbitCamera's launch angles, so this pin
# moves when Home does. It is not a geometry hash.
_COMPACT_PART_SHA256 = (
    "d6aeb32eafe62f6706c8d2d13ddceabe3e93a1659671dd3ac84abca850194a0e"
)


def _ten_k_skip():
    nodes = first_paint_grid_nodes(10_000)
    bb = nodes[0].bbox
    cam = OrbitCamera()
    cam.fit(bb.min, bb.max, margin=2.0, min_distance=0.05)
    view = View(
        tuple(float(c) for c in cam.position()),
        tuple(float(c) for c in cam.target),
        float(cam.fov),
        1854,
        1131,
    )
    _cut, skip, report = cut_skip_for_first_paint(nodes, view)
    return nodes, skip, report


class TestFramePathDoesNotRunNamedPads:
    def test_instance_tiers_source_has_no_pad_calls(self):
        src = inspect.getsource(KenformaGLViewport.instance_tiers)
        assert "import " not in src
        assert "_named_" not in src
        assert "_compact_" not in src
        assert "(False)" not in src

    def test_calling_instance_tiers_does_not_enter_live_tlas_gates(self):
        called = []
        saved = {}
        for name, fn in list(vars(live_tlas).items()):
            if not callable(fn):
                continue
            if not (
                name.startswith("_named_")
                or name.startswith("_compact_")
                or name.startswith("_pvs_")
                or name.startswith("_empty_")
                or name.startswith("_skip_")
                or name.startswith("_live_")
                or name.startswith("_pack_")
            ):
                continue
            saved[name] = fn

            def _wrap(nm=name, inner=fn):
                def _wrapped(*args, **kwargs):
                    called.append(nm)
                    return inner(*args, **kwargs)
                return _wrapped

            setattr(live_tlas, name, _wrap())
        try:
            cam = OrbitCamera()
            bounds = [
                ((0.0, 0.0, 0.0), (0.02, 0.02, 0.02)),
                None,
                ((1.0, 1.0, 1.0), (1.1, 1.2, 1.3)),
            ]
            small = type("S", (), {
                "_assembly_bounds": bounds,
                "_lod_skip_instances": None,
                "_lod_live_ids": None,
                "_brick_cache": None,
                "_camera": cam,
            })()
            KenformaGLViewport.instance_tiers(small, 1854, 1131)
            n = 10_000
            skip = np.ones(n, dtype=bool)
            skip[:4] = False
            large = type("S", (), {
                "_assembly_bounds": [(None, None)] * n,
                "_lod_skip_instances": skip,
                "_lod_live_ids": None,
                "_brick_cache": None,
                "_camera": cam,
            })()
            KenformaGLViewport.instance_tiers(large, 1854, 1131)
            brick = type("S", (), {
                "_assembly_bounds": [(None, None)] * n,
                "_lod_skip_instances": skip,
                "_lod_live_ids": np.array([1, 2, 3]),
                "_brick_cache": object(),
                "_camera": cam,
            })()
            KenformaGLViewport.instance_tiers(brick, 800, 600)
        finally:
            for name, fn in saved.items():
                setattr(live_tlas, name, fn)
        assert called == []


class TestInstanceTierOutputsMatchThePreHygienePath:
    """Same selection the frame path returned before the pad calls
    were removed. Those calls were ``(False)`` and discarded.
    """

    def _select(self, bounds, cam, width, height):
        try:
            pos = cam.position()
        except TypeError:
            pos = cam.position
        tiers = select_tiers(
            bounds, pos, cam.target, float(cam.fov), int(width), int(height))
        return [TIER_TRACE if b is None else t for b, t in zip(bounds, tiers)]

    def test_small_scene_matches_select_tiers(self):
        cam = OrbitCamera()
        bounds = [
            ((0.0, 0.0, 0.0), (0.02, 0.02, 0.02)),
            None,
            ((1.0, 1.0, 1.0), (1.1, 1.2, 1.3)),
        ]
        stub = type("S", (), {
            "_assembly_bounds": bounds,
            "_lod_skip_instances": None,
            "_lod_live_ids": None,
            "_brick_cache": None,
            "_camera": cam,
        })()
        got = KenformaGLViewport.instance_tiers(stub, 1854, 1131)
        assert got == self._select(bounds, cam, 1854, 1131)
        assert got == [TIER_TRACE, TIER_TRACE, TIER_TRACE]

    def test_property_camera_matches_select_tiers(self):
        class Cam:
            position = (0.0, 0.0, 3.0)
            target = (0.0, 0.0, 0.0)
            fov = 45.0

        bounds = [
            ((0.0, 0.0, 0.0), (0.02, 0.02, 0.02)),
            None,
            ((1.0, 1.0, 1.0), (1.1, 1.2, 1.3)),
        ]
        stub = type("S", (), {
            "_assembly_bounds": bounds,
            "_lod_skip_instances": None,
            "_lod_live_ids": None,
            "_brick_cache": None,
            "_camera": Cam(),
        })()
        got = KenformaGLViewport.instance_tiers(stub, 320, 240)
        assert got == self._select(bounds, Cam(), 320, 240)
        assert got == [TIER_TRACE, TIER_TRACE, TIER_TRACE]

    def test_empty_bounds_stay_empty(self):
        cam = OrbitCamera()
        for bounds in (None, []):
            stub = type("S", (), {
                "_assembly_bounds": bounds,
                "_camera": cam,
            })()
            assert KenformaGLViewport.instance_tiers(stub, 100, 100) == []

    def test_large_n_without_a_brick_cache_stays_empty(self):
        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        assert first_paint_lod_wanted(n) is True
        stub = type("S", (), {
            "_assembly_bounds": [(None, None)] * n,
            "_lod_skip_instances": skip,
            "_lod_live_ids": None,
            "_brick_cache": None,
            "_camera": OrbitCamera(),
        })()
        assert KenformaGLViewport.instance_tiers(stub, 1854, 1131) == []

    def test_brick_named_ids_match_the_skip_fill(self):
        n = 10_000
        ids = np.array([1, 2, 3])
        stub = type("S", (), {
            "_assembly_bounds": [(None, None)] * n,
            "_lod_skip_instances": np.ones(n, dtype=bool),
            "_lod_live_ids": ids,
            "_brick_cache": object(),
            "_camera": OrbitCamera(),
        })()
        got = np.asarray(KenformaGLViewport.instance_tiers(stub, 800, 600))
        expect = np.full(n, TIER_SKIP, dtype=np.int8)
        expect[ids] = TIER_TRACE
        assert np.array_equal(got, expect)

    def test_brick_skip_mask_matches_live_tiers_from_skip(self):
        n = 10_000
        skip = np.ones(n, dtype=bool)
        skip[:4] = False
        stub = type("S", (), {
            "_assembly_bounds": [(None, None)] * n,
            "_lod_skip_instances": skip,
            "_lod_live_ids": None,
            "_brick_cache": object(),
            "_camera": OrbitCamera(),
        })()
        got = KenformaGLViewport.instance_tiers(stub, 800, 600)
        assert np.array_equal(got, live_tiers_from_skip(skip, n))
        assert np.asarray(got)[:4].tolist() == [TIER_TRACE] * 4
        assert np.asarray(got)[4] == TIER_SKIP


class TestLiveTlasRuntimeMatchesThePreCollapseBodies:
    def test_file_is_compact_not_truncated(self):
        path = Path(live_tlas.__file__)
        size = path.stat().st_size
        assert size < _BLOB_LIMIT
        # The real prefix (compact builder, helpers, chain table)
        # is still here. A truncated stub would be far smaller.
        assert size > 100_000
        text = path.read_text(encoding="utf-8")
        assert "def build_compact_live_tlas(" in text
        assert "def compact_live_tlas_wanted(" in text
        assert "64.242 ms" in text
        assert "15.6 fps" in text
        assert len(_NAMED_CLIP_CHAIN) == 177
        for name in _NAMED_CLIP_CHAIN:
            assert callable(getattr(live_tlas, name))

    def test_named_clip_outputs_match_the_old_cascade(self):
        # Checked against e4e53088 bodies: False is empty, True
        # with n nodes is n copies of n, a primary list of length
        # L is [L], an empty primary is empty, n_queries divides,
        # and the first fallback is one hop so a length-2 list
        # becomes [1.0].
        for name, (_pred, primary, fallbacks) in _NAMED_CLIP_CHAIN.items():
            fn = getattr(live_tlas, name)
            assert fn(False, 7) == []
            assert fn(True, 0) == []
            assert fn(True, 3) == [3.0, 3.0, 3.0]
            assert fn(True, **{primary: [1, 2, 3]}) == [3.0]
            assert fn(True, **{primary: []}) == []
            assert fn(True, n_queries=2, **{primary: [1, 2, 3, 4]}) == [2.0]
            assert fn(True, **{fallbacks[0]: [9, 9]}) == [1.0]
        assert _named_kurt_clip(True, kurt=[1, 2, 3]) == [3.0]
        assert _named_excess_clip(True, named_kurt=[1, 2, 3]) == [3.0]
        assert _named_excess_clip(True, kurt=[1, 2, 3]) == [1.0]
        assert _named_ozaku_w379_double_clip(True, 7) == [7.0] * 7
        assert _named_ozaku_w379_double_clip(True, nodes=[]) == []

    def test_live_id_clips_match(self):
        ids = np.array([1, 4, 4, -1, 2])
        assert _named_pick_clip(False, ids, 8).size == 0
        assert _named_union_clip(False, ids, 8).size == 0
        assert np.array_equal(_named_pick_clip(True, ids, 8), np.array([1, 4, 4, 2]))
        assert np.array_equal(_named_union_clip(True, ids, 8), np.array([1, 4, 4, 2]))
        tiers = _named_tier_clip(True, np.array([0, 2, 5]), 8)
        assert tiers.tolist() == [
            TIER_TRACE, TIER_SKIP, TIER_TRACE, TIER_SKIP,
            TIER_SKIP, TIER_TRACE, TIER_SKIP, TIER_SKIP,
        ]
        assert np.asarray(_named_tier_clip(False, ids, 8)).size == 0

    def test_compact_tree_matches_the_pre_collapse_fingerprint(self):
        nodes, skip, report = _ten_k_skip()
        compact = build_compact_live_tlas(nodes, skip)
        assert compact.used is True
        assert compact.n_live == 1000
        assert compact.n_live == report.n_live
        assert compact.n_full_instances == 10_000
        assert compact.n_full_nodes == 19_999
        assert compact.n_compact == 1_999
        idx = np.array([nd.part_idx for nd in compact.nodes], dtype=np.int64)
        digest = hashlib.sha256(idx.tobytes()).hexdigest()
        assert digest == _COMPACT_PART_SHA256
        via_ids = build_compact_live_tlas(
            nodes, skip, live_ids=report.live_ids)
        idx_ids = np.array(
            [nd.part_idx for nd in via_ids.nodes], dtype=np.int64)
        assert hashlib.sha256(idx_ids.tobytes()).hexdigest() == digest
        assert compact_live_tlas_wanted(10_000, 1000) is True
        assert compact_live_tlas_wanted(1_000, 100) is False
        assert compiled_emit_needs_array(10) is False
        assert compiled_emit_needs_array(1_999_999) is True


class TestBenchmarkSuitesStillImport:
    def test_1m_fps_and_dense_castle_entry_points_import(self):
        script = REPO_ROOT / "scripts" / "run_render_benchmark.py"
        spec = importlib.util.spec_from_file_location(
            "run_render_benchmark_w380", script)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        assert bench.LAPTOP_1M_FPS_SUITE == "1m-fps"
        assert callable(bench.run_1m_laptop_fps_suite)
        assert callable(bench.run_dense_suite)
        # Record of card fps. Not re-measured here.
        assert bench.LEAD_1M_FPS_MS_W148 == 64.242
        assert bench.LEAD_1M_FPS_W148 == 15.6
        choices = inspect.getsource(bench.main)
        assert "'1m-fps'" in choices
        assert "'dense'" in choices
        assert "'dense-paint'" in choices
        # The dense suite loads ``examples/<name>.kenforma``.
        # castle_dice_tower is the shipped dense part.
        castle = bench._REPO_ROOT / "examples" / "castle_dice_tower.kenforma"
        assert castle.is_file()
        assert bench._load_part.__name__ == "_load_part"
