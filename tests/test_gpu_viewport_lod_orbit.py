"""
tests/test_gpu_viewport_lod_orbit.py
====================================
#520's cut/skip buffer exists but default emit is off, so the card
never reads it. Interactive orbit and mate-drag call
``set_lod_cut(True)``. First load of a *small* scene / ``--suite gl``
first-paint of one stay off so ``/50`` and the 319.6 ms number of
record are not silently invalidated. A 10k first load is the
:mod:`kenforma.gpu.first_paint_lod` gate, not this file.

Display/cloud: methods are called unbound against a stand-in. A
display-marked test is not a pre-merge gate.

``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not retuned.
"""

from __future__ import annotations

import functools
import inspect
import math
import types
from pathlib import Path

import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    scene_distance,
    TraverseProfile,
    lod_cut_enabled,
    set_lod_cut,
)
from kenforma.gpu.coherence_lod import DEFAULT_COH_BUDGET
from kenforma.gpu.lod_cut_texture import unpack_lod_cut
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX
from kenforma.ui.gl import compiler as gl_compiler
from kenforma.ui.gl.camera import OrbitCamera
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


def _translate(assembly, slot=0, dx=0.15):
    insts = []
    for i, inst in enumerate(assembly.instances):
        T = __import__('numpy').array(inst.transform, dtype=float, copy=True)
        if i == slot:
            T[0, 3] += dx
        insts.append(types.SimpleNamespace(part=inst.part, transform=T))
    return types.SimpleNamespace(instances=insts, name=assembly.name)


def _two_named():
    """``keep`` fills the view; ``drop`` is a millimetre far +X."""
    spheres = {
        0: ([0.0, 0.0, 0.0], 1.0),
        1: ([80.0, 0.0, 0.0], 0.001),
    }
    parts = []
    for i, (c, r) in spheres.items():
        parts.append((i, AABB(min=[c[j] - r for j in range(3)],
                              max=[c[j] + r for j in range(3)])))
    return BVHBuilder().build(parts), spheres


def _front_cam():
    class _Cam:
        def __init__(self):
            self.target = (0.0, 0.0, 0.0)
            self.fov = 45.0

        def position(self):
            return (0.0, 0.0, 6.0)

    return _Cam()


def _bench():
    import importlib.util
    path = Path(__file__).resolve().parents[1] / 'scripts' \
        / 'run_render_benchmark.py'
    spec = importlib.util.spec_from_file_location(
        'run_render_benchmark_orbit_lod', path)
    bench = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(bench)
    return bench


class TestTheConstantsAreUntouched:
    def test_the_509_budget_is_still_the_scale_walk(self):
        assert DEFAULT_COH_BUDGET == 19

    def test_the_515_gate_is_still_four_px_grid_eight(self):
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8


class TestDefaultCompileAssemblyEmitIsUnchanged:
    """Done-when 1. Character-identical shipping emit; no ``uLodCut``
    unless asked.
    """

    def test_two_default_compiles_match_and_have_no_ulodcut(self):
        previous = gl_compiler.set_dispatch('shape')
        try:
            assembly = _grid(_bracket(), 8)
            src_a = GlslSdfCompiler().compile_assembly(assembly)
            src_b = GlslSdfCompiler().compile_assembly(assembly)
        finally:
            gl_compiler.set_dispatch(previous)
        assert src_a == src_b
        assert 'uLodCut' not in src_a
        assert '_lodCut' not in src_a
        assert '_lodSkip' not in src_a

    def test_compile_assembly_does_not_flip_the_flag(self, restore_lod):
        src = inspect.getsource(GlslSdfCompiler.compile_assembly)
        assert 'set_lod_cut' not in src
        assert 'begin_interactive_lod' not in src
        previous = gl_compiler.set_dispatch('shape')
        try:
            GlslSdfCompiler().compile_assembly(_grid(_bracket(), 8))
        finally:
            gl_compiler.set_dispatch(previous)
        assert lod_cut_enabled() is False

    def test_asking_for_it_emits_the_sampler(self, restore_lod):
        previous = gl_compiler.set_dispatch('shape')
        try:
            assembly = _grid(_bracket(), 8)
            off = GlslSdfCompiler().compile_assembly(assembly)
            set_lod_cut(True)
            on = GlslSdfCompiler().compile_assembly(assembly)
        finally:
            gl_compiler.set_dispatch(previous)
        assert 'uLodCut' not in off
        assert 'uLodCut' in on
        assert off != on


class TestSetLodCutUploadsAFarSkip:
    """Done-when 2. After ``set_lod_cut(True)`` the viewport packs the
    buffer and a far skip is honoured.
    """

    def test_pack_is_none_while_the_flag_is_off(self, restore_lod):
        nodes, _spheres = _two_named()
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=_front_cam(),
            framebuffer_size=lambda: (1854, 1131),
        )
        assert KenformaGLViewport._lod_cut_pack(stub) is None

    def test_after_the_flag_the_viewport_packs_a_far_skip(self, restore_lod):
        nodes, spheres = _two_named()
        set_lod_cut(True)
        stub = types.SimpleNamespace(
            _bvh_nodes_pending=nodes,
            _camera=_front_cam(),
            framebuffer_size=lambda: (1854, 1131),
        )
        packed = KenformaGLViewport._lod_cut_pack(stub)
        assert packed is not None
        rows, _cut, skip, stamp = packed
        assert stamp[0] == id(nodes)
        # ``skip`` is per-instance (#515). The texture is per-node.
        _decoded_cut, dead = unpack_lod_cut(rows, len(nodes))
        assert skip[1] is True
        assert skip[0] is False
        assert any(dead)
        for i, nd in enumerate(nodes):
            if nd.part_idx == 1:
                assert dead[i] is True
            if nd.part_idx == 0:
                assert dead[i] is False

        def leaf_sdf(idx, p):
            c, r = spheres[idx]
            return math.dist(c, p) - r

        # Far-miss query: same walk #515 pins. The camera-facing pack
        # still refuses the tiny +X leaf.
        p = [200.0, 200.0, 200.0]
        ship = TraverseProfile()
        gated = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=gated, skipped=skip)
        assert 1 not in gated.leaf_ids
        assert gated.gate_skips >= 1
        assert ship.gate_skips == 0

    def test_upload_writes_the_packed_buffer(self):
        src = inspect.getsource(KenformaGLViewport._upload_lod_cut)
        assert '_lod_cut_pack' in src
        assert '_upload_rgba32_table' in src
        assert 'LOD_CUT_UNIT' in src
        helper = inspect.getsource(KenformaGLViewport._upload_rgba32_table)
        assert 'glTexImage2D' in helper
        assert 'glTexImage3D' in helper
        assert '2d_array' in helper


class TestSmallFirstPaintDoesNotFlipTheFlag:
    """Done-when 3. Small first load / ``--suite gl`` first-paint
    stay off. The 10k gate lives on ``load_assembly``, not paint.
    """

    def test_paint_does_not_touch_the_switch(self):
        paint = inspect.getsource(KenformaGLViewport._paint_frame)
        gl = inspect.getsource(KenformaGLViewport.paintGL)
        assert 'begin_interactive_lod' not in paint
        assert 'set_lod_cut' not in paint
        assert 'begin_interactive_lod' not in gl
        assert 'set_lod_cut' not in gl

    def test_wait_for_first_paint_does_not_touch_the_switch(self):
        bench = _bench()
        src = inspect.getsource(bench.wait_for_first_paint)
        assert 'set_lod_cut' not in src
        assert 'begin_interactive_lod' not in src
        assert 'lod_cut' not in src

    def test_suite_gl_first_paint_does_not_touch_the_switch(self):
        bench = _bench()
        for name in ('run_gl_suite', '_scene_view'):
            src = inspect.getsource(getattr(bench, name))
            assert 'set_lod_cut' not in src, name
            assert 'begin_interactive_lod' not in src, name

    def test_a_small_first_load_is_not_a_refit(self, restore_lod):
        assembly = _grid(_bracket(), 8)
        stub = types.SimpleNamespace(_compiler=GlslSdfCompiler())
        assert KenformaGLViewport._would_refit(stub, assembly) is False
        assert KenformaGLViewport._first_paint_lod_wanted(
            stub, assembly) is False
        assert lod_cut_enabled() is False

    def test_load_assembly_enables_on_a_refit_or_a_10k_first_load(self):
        src = inspect.getsource(KenformaGLViewport.load_assembly)
        assert '_would_refit' in src
        assert '_first_paint_lod_wanted' in src
        gate = 'if self._would_refit(assembly):'
        assert gate in src
        _before, after = src.split(gate, 1)
        body = after.split('compiler', 1)[0]
        assert 'begin_interactive_lod' in body
        assert 'relink=False' in body
        assert '_first_paint_lod_wanted' in body
        # First-load path is the ``update_assembly`` that follows, not
        # an unconditional flip.
        assert 'self._sdf_glsl  = compiler.update_assembly(assembly)' in src


class TestOrbitTurnsTheBufferOn:
    def test_orbit_flips_the_flag_once_an_assembly_is_loaded(
            self, restore_lod):
        cam = OrbitCamera()
        stub = types.SimpleNamespace(
            _camera=cam,
            _assembly=object(),
            _compiler=None,
            _lod_uploaded='dirty',
        )
        KenformaGLViewport._install_orbit_lod(stub)
        assert lod_cut_enabled() is False
        cam.orbit(12.0, 0.0)
        assert lod_cut_enabled() is True
        assert stub._lod_uploaded is None
        cam.orbit(8.0, 0.0)
        assert lod_cut_enabled() is True

    def test_orbit_without_an_assembly_leaves_the_flag_off(
            self, restore_lod):
        cam = OrbitCamera()
        stub = types.SimpleNamespace(
            _camera=cam,
            _assembly=None,
            _compiler=None,
        )
        KenformaGLViewport._install_orbit_lod(stub)
        cam.orbit(20.0, 0.0)
        assert lod_cut_enabled() is False

    def test_fit_does_not_go_through_orbit(self):
        src = inspect.getsource(OrbitCamera.fit)
        assert 'orbit(' not in src
        init = inspect.getsource(KenformaGLViewport.__init__)
        assert '_install_orbit_lod' in init
        mouse = inspect.getsource(KenformaGLViewport.mouseMoveEvent)
        assert '_camera.orbit' in mouse

    def test_the_ui_wrapper_forwards(self):
        # The wrapper module imports Qt at import time. Read the
        # source so a cloud box without PyQt6 still pins the method.
        text = (Path(__file__).resolve().parents[1]
                / 'kenforma' / 'ui' / 'viewport.py').read_text(encoding='utf-8')
        assert 'def begin_interactive_lod' in text
        assert 'gl.begin_interactive_lod' in text


class TestMateDragTurnsTheBufferOn:
    def test_a_transform_only_edit_is_a_refit(self, restore_lod):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        previous = gl_compiler.set_dispatch('shape')
        try:
            src0 = compiler.compile_assembly(first)
            assert 'uLodCut' not in src0
            stub = types.SimpleNamespace(_compiler=compiler,
                                         _assembly=first)
            assert KenformaGLViewport._would_refit(stub, first) is False
            moved = _translate(first)
            assert KenformaGLViewport._would_refit(stub, moved) is True
            assert KenformaGLViewport.begin_interactive_lod(
                stub, relink=False) is True
            assert lod_cut_enabled() is True
            src1 = compiler.update_assembly(moved)
            first_on = compiler.last_compile_stats
            # A later mate-drag, flag already on: still a refit.
            moved2 = _translate(moved, dx=0.2)
            src2 = compiler.update_assembly(moved2)
            later = compiler.last_compile_stats
        finally:
            gl_compiler.set_dispatch(previous)
        assert 'uLodCut' in src1
        assert first_on.emitted is True
        assert later.update == 'refit'
        assert later.emitted is False
        assert 'uLodCut' in src2

    def test_begin_without_an_assembly_is_a_no_op(self, restore_lod):
        stub = types.SimpleNamespace(_assembly=None, _compiler=None)
        assert KenformaGLViewport.begin_interactive_lod(stub) is False
        assert lod_cut_enabled() is False
