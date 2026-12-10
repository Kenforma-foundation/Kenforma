"""
tests/test_gpu_lod_default_large.py
===================================
Default-on LOD cut for large assemblies.

#545 turns ``uLodCut`` on for a *viewport* first load of N ≥ 10 000
(1k live budget). #525 turns it on during orbit / mate-drag.
Default ``compile_assembly`` of a small scene stays the shipping
emit so ``/50`` cannot regress.

This file pins the next ladder slice: the same N is enough for
default compile / walk to emit and honour the cut, without
``--lod`` and without flipping ``set_lod_cut``. Spawn that crosses
the gate re-emits once (spawn-refit cannot splice the sampler
into a small-scene shader). Below the gate, spawn stays refit.

Cloud-tier: no card, no paint. ``DEFAULT_COH_BUDGET`` and the
4 px / grid-8 gate are not retuned.
"""

from __future__ import annotations

import functools
import inspect
import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    BVHGlslEmitter,
    DEFAULT_LOD_MIN_INSTANCES,
    lod_cut_enabled,
    lod_cut_wanted,
    set_lod_cut,
)
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.first_paint_lod import FIRST_PAINT_LOD_MIN_INSTANCES
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX
from kenforma.ui.gl import compiler as gl_compiler
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.viewport import KenformaGLViewport


@pytest.fixture
def restore_lod():
    previous = set_lod_cut(False)
    yield
    set_lod_cut(previous)


@functools.lru_cache(maxsize=1)
def _bracket():
    from kenforma.runner import KenformaRunner
    path = Path(__file__).resolve().parents[1] / 'examples' / 'bracket.kenforma'
    result = KenformaRunner().run(str(path))
    assert result.part is not None, result.errors
    return result.part


def _grid(part, n):
    insts = []
    for k in range(n):
        T = __import__('numpy').eye(4)
        T[0, 3] = 0.13 * k
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return types.SimpleNamespace(instances=insts, name=f'grid-{n}')


def _emit(n, order='near'):
    from kenforma.bvh import set_child_order
    parts = [(i, AABB(min=[i * 0.2, 0, 0],
                      max=[i * 0.2 + 0.1, 0.1, 0.1]))
             for i in range(n)]
    previous = set_child_order(order)
    try:
        emitter = BVHGlslEmitter(
            BVHBuilder().build(parts),
            ['return 1.0;'] * n,
            dispatch_body='return 1.0;')
        pre, scene = emitter.emit()
        return pre, scene, emitter.emit_instance_id()
    finally:
        set_child_order(previous)


class TestTheGateIsTheFirstPaintCount:
    def test_the_compile_gate_matches_item_33(self):
        assert DEFAULT_LOD_MIN_INSTANCES == 10_000
        assert FIRST_PAINT_LOD_MIN_INSTANCES == DEFAULT_LOD_MIN_INSTANCES

    def test_the_509_and_515_constants_are_untouched(self):
        assert DEFAULT_COH_BUDGET == 19
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8


class TestLodCutWanted:
    def test_small_stays_off_without_the_flag(self, restore_lod):
        assert lod_cut_enabled() is False
        assert lod_cut_wanted(1_000) is False
        assert lod_cut_wanted(9_999) is False

    def test_ten_thousand_is_on_without_the_flag(self, restore_lod):
        assert lod_cut_enabled() is False
        assert lod_cut_wanted(10_000) is True
        assert lod_cut_wanted(10_001) is True

    def test_the_flag_wins_on_a_small_scene(self, restore_lod):
        set_lod_cut(True)
        assert lod_cut_wanted(8) is True


class TestDefaultEmit:
    def test_eight_instances_still_have_no_ulodcut(self, restore_lod):
        pre, scene, ident = _emit(8)
        for src in (pre, scene, ident):
            assert 'uLodCut' not in src
            assert '_lodCut' not in src
            assert '_lodSkip' not in src

    def test_nine_thousand_nine_hundred_ninety_nine_stays_off(self, restore_lod):
        pre, scene, ident = _emit(9_999)
        assert 'uLodCut' not in pre
        assert 'uLodCut' not in scene
        assert 'uLodCut' not in ident

    def test_ten_thousand_emits_ulodcut_without_the_flag(self, restore_lod):
        assert lod_cut_enabled() is False
        pre, scene, ident = _emit(10_000)
        assert 'uLodCut' in pre
        assert '_lodCut' in pre
        assert '_lodSkip' in pre
        assert 'if (_lodSkip(_nd)) continue;' in scene
        assert 'if (_cullPrimary != 0 && _lodSkip(_nd)) continue;' not in scene
        assert 'if (_lodSkip(_nd)) continue;' in ident
        assert lod_cut_enabled() is False

    def test_compile_assembly_of_eight_still_has_no_ulodcut(self, restore_lod):
        previous = gl_compiler.set_dispatch('shape')
        try:
            src = GlslSdfCompiler().compile_assembly(_grid(_bracket(), 8))
        finally:
            gl_compiler.set_dispatch(previous)
        assert 'uLodCut' not in src
        assert lod_cut_enabled() is False

    def test_compile_assembly_does_not_flip_the_flag(self, restore_lod):
        src = inspect.getsource(GlslSdfCompiler.compile_assembly)
        assert 'set_lod_cut' not in src
        previous = gl_compiler.set_dispatch('shape')
        try:
            GlslSdfCompiler().compile_assembly(_grid(_bracket(), 8))
        finally:
            gl_compiler.set_dispatch(previous)
        assert lod_cut_enabled() is False

    def test_compile_assembly_of_a_large_grid_emits_without_the_flag(
            self, restore_lod, monkeypatch):
        monkeypatch.setattr(
            'kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES', 8)
        previous = gl_compiler.set_dispatch('shape')
        try:
            src = GlslSdfCompiler().compile_assembly(_grid(_bracket(), 8))
        finally:
            gl_compiler.set_dispatch(previous)
        assert 'uLodCut' in src
        assert lod_cut_enabled() is False


class TestSpawnAcrossTheGateReEmits:
    """#543 spawn-refit cannot grow ``uLodCut`` into a small emit."""

    def test_spawn_below_the_gate_stays_refit(self, restore_lod, monkeypatch):
        monkeypatch.setattr(
            'kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES', 8)
        previous = gl_compiler.set_dispatch('shape')
        try:
            compiler = GlslSdfCompiler()
            src0 = compiler.compile_assembly(_grid(_bracket(), 6))
            assert 'uLodCut' not in src0
            src1 = compiler.update_assembly(_grid(_bracket(), 7))
        finally:
            gl_compiler.set_dispatch(previous)
        assert compiler.last_compile_stats.update == 'refit'
        assert compiler.last_compile_stats.emitted is False
        assert src1 == src0
        assert 'uLodCut' not in src1

    def test_spawn_across_the_gate_re_emits(self, restore_lod, monkeypatch):
        monkeypatch.setattr(
            'kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES', 8)
        previous = gl_compiler.set_dispatch('shape')
        try:
            compiler = GlslSdfCompiler()
            src0 = compiler.compile_assembly(_grid(_bracket(), 7))
            assert 'uLodCut' not in src0
            src1 = compiler.update_assembly(_grid(_bracket(), 8))
        finally:
            gl_compiler.set_dispatch(previous)
        assert compiler.last_compile_stats.update == 'rebuild'
        assert compiler.last_compile_stats.emitted is True
        assert 'uLodCut' in src1
        assert src1 != src0
        assert lod_cut_enabled() is False

    def test_spawn_inside_a_large_scene_stays_refit(
            self, restore_lod, monkeypatch):
        monkeypatch.setattr(
            'kenforma.bvh.DEFAULT_LOD_MIN_INSTANCES', 8)
        previous = gl_compiler.set_dispatch('shape')
        try:
            compiler = GlslSdfCompiler()
            src0 = compiler.compile_assembly(_grid(_bracket(), 8))
            assert 'uLodCut' in src0
            src1 = compiler.update_assembly(_grid(_bracket(), 9))
        finally:
            gl_compiler.set_dispatch(previous)
        assert compiler.last_compile_stats.update == 'refit'
        assert compiler.last_compile_stats.emitted is False
        assert src1 == src0
        assert 'uLodCut' in src1


class TestViewportPackHonoursTheGate:
    def test_ten_thousand_pack_works_without_the_flag(self, restore_lod):
        from kenforma.gpu.first_paint_lod import FIRST_PAINT_LOD_MAX_LIVE
        from kenforma.ui.gl.camera import OrbitCamera

        parts = []
        side = 22
        half = 0.05
        pitch = 0.35
        for k in range(10_000):
            i, j, m = k % side, (k // side) % side, k // (side * side)
            c = ((i - side / 2) * pitch,
                 (j - side / 2) * pitch,
                 (m - side / 2) * pitch)
            parts.append((k, AABB(min=[c[a] - half for a in range(3)],
                                  max=[c[a] + half for a in range(3)])))
        nodes = BVHBuilder().build(parts)
        cam = OrbitCamera()
        cam.fit(nodes[0].bbox.min, nodes[0].bbox.max,
                margin=2.0, min_distance=0.05)
        assert lod_cut_enabled() is False
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=cam,
            framebuffer_size=lambda: (1854, 1131),
        )
        packed = KenformaGLViewport._lod_cut_pack(stub)
        assert packed is not None
        _rows, _cut, skip, _stamp = packed
        # Shipping orbit keeps named live ids and skips the unused
        # 1M live-skip fill. Empty skip is all-live — count ids.
        from kenforma.gpu.first_paint_lod import live_count_from_ids
        live = live_count_from_ids(10_000, stub._lod_live_ids)
        assert live == FIRST_PAINT_LOD_MAX_LIVE
        assert int(np.asarray(skip, dtype=bool).reshape(-1).size) == 0

    def test_eight_pack_stays_off_without_the_flag(self, restore_lod):
        parts = [(i, AABB(min=[i * 0.2, 0, 0],
                          max=[i * 0.2 + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        nodes = BVHBuilder().build(parts)
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=types.SimpleNamespace(
                position=lambda: (0.0, 0.0, 6.0),
                target=(0.0, 0.0, 0.0),
                fov=45.0,
            ),
            framebuffer_size=lambda: (640, 480),
        )
        assert KenformaGLViewport._lod_cut_pack(stub) is None


class TestScaleWalkAuto:
    def test_auto_is_off_at_one_thousand(self):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / 'scripts' \
            / 'run_render_benchmark.py'
        spec = importlib.util.spec_from_file_location(
            'run_render_benchmark_lod_default', path)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        assert bench.scale_lod_walk(1_000, None) is False
        assert bench.scale_lod_walk(9_999, None) is False
        assert bench.scale_lod_walk(10_000, None) is True
        assert bench.scale_lod_walk(10_000, False) is False
        assert bench.scale_lod_walk(8, True) is True
