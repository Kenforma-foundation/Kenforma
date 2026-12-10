"""
tests/test_gpu_refit.py
=======================
Transform-only edits take the Bauer/Li ``refit`` path; a one-part
solid change rebuilds that ``sdf_partdef`` only.

``list_update_kind`` names reuse / refit / rebuild, including spawn
/ delete / shrink when the shape set is stable. This file pins the
live compile / upload honouring of that: ``update_assembly`` skips
GLSL emit on a move or a list edit of existing solids, refreshes
the TLAS, and the viewport skips ``_rebuild_shader``. A changed
solid emits, with ``rebuilt_shapes == 1`` when the other BLAS can
stay. No GPU. See
``docs/performance-hybrid-bvh-instancing-2026-09-13.md``.
"""

from __future__ import annotations

import functools
import inspect
import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu import shape_match as sm
from kenforma.ui.gl import compiler as gl_compiler
from kenforma.ui.gl.compiler import GlslSdfCompiler
from kenforma.ui.gl.viewport import KenformaGLViewport


@functools.lru_cache(maxsize=1)
def _bracket():
    from kenforma.runner import KenformaRunner
    path = Path(__file__).resolve().parents[1] / 'examples' / 'bracket.kenforma'
    result = KenformaRunner().run(str(path))
    assert result.part is not None, result.errors
    return result.part


@functools.lru_cache(maxsize=1)
def _bolt():
    from kenforma.runner import KenformaRunner
    path = Path(__file__).resolve().parents[1] / 'examples' / 'bolt.kenforma'
    result = KenformaRunner().run(str(path))
    assert result.part is not None, result.errors
    return result.part


def _grid(part, n):
    insts = []
    side = max(1, int(round(n ** (1 / 3))))
    for k in range(n):
        i, j, m = k % side, (k // side) % side, k // (side * side)
        T = np.eye(4)
        T[0, 3] = (i - side / 2) * 0.35
        T[1, 3] = (j - side / 2) * 0.35
        T[2, 3] = (m - side / 2) * 0.35
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return types.SimpleNamespace(instances=insts, name=f'grid-{n}')


def _translate(assembly, slot=0, dx=0.15):
    """Return a new assembly with one instance translated. Same parts."""
    insts = []
    for i, inst in enumerate(assembly.instances):
        T = np.array(inst.transform, dtype=float, copy=True)
        if i == slot:
            T[0, 3] += dx
        insts.append(types.SimpleNamespace(part=inst.part, transform=T))
    return types.SimpleNamespace(instances=insts, name=assembly.name)


class TestUpdateAssemblyHonoursRefit:
    """The compiler method the viewport actually calls."""

    def test_a_transform_only_edit_skips_emit(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        src = compiler.compile_assembly(first)
        assert compiler.last_compile_stats.update == sm.REBUILD
        assert compiler.last_compile_stats.emitted is True

        moved = _translate(first)
        src2 = compiler.update_assembly(moved)
        s = compiler.last_compile_stats
        assert s.update == sm.REFIT
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert src2 == src
        assert compiler.last_sdf_glsl == src
        assert s.sdf_chars == len(src)
        assert s.bvh_node_count == 2 * 8 - 1
        assert s.instance_count == 8
        assert s.distinct_shapes == 1

    def test_the_moved_leaf_aabb_and_transform_row_change(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        compiler.compile_assembly(first)
        leaf0 = next(n for n in compiler.last_bvh_nodes if n.part_idx == 0)
        old_box = (tuple(leaf0.bbox.min), tuple(leaf0.bbox.max))
        old_row = compiler.last_instance_transforms[0]

        compiler.update_assembly(_translate(first, dx=1.0))
        assert compiler.last_compile_stats.update == sm.REFIT
        leaf0 = next(n for n in compiler.last_bvh_nodes if n.part_idx == 0)
        new_box = (tuple(leaf0.bbox.min), tuple(leaf0.bbox.max))
        assert new_box != old_box
        assert leaf0.bbox.min[0] > old_box[0][0]
        new_row = compiler.last_instance_transforms[0]
        assert new_row is not None and old_row is not None
        # Inverse translation moves when the instance does.
        assert not np.allclose(new_row[1], old_row[1])
        # Shape index is the BLAS share — unchanged.
        assert new_row[2] == old_row[2]

    def test_an_unchanged_reload_is_reuse(self):
        compiler = GlslSdfCompiler()
        scene = _grid(_bracket(), 8)
        src = compiler.compile_assembly(scene)
        src2 = compiler.update_assembly(scene)
        s = compiler.last_compile_stats
        assert s.update == sm.REUSE
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert src2 == src
        assert s.bvh_build_ms == 0.0

    def test_a_changed_solid_rebuilds(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        src = compiler.compile_assembly(first)
        other = types.SimpleNamespace(
            geometry_hash='not-the-bracket',
            features=[],
            active_features=[],
        )
        swapped = types.SimpleNamespace(
            instances=[
                types.SimpleNamespace(
                    part=other if i == 0 else inst.part,
                    transform=np.array(inst.transform, copy=True),
                )
                for i, inst in enumerate(first.instances)
            ],
            name='swapped',
        )
        kept = compiler._last_blas_bodies[0]
        src2 = compiler.update_assembly(swapped)
        s = compiler.last_compile_stats
        assert s.update == sm.REBUILD
        assert s.emitted is True
        assert s.rebuilt_shapes == 1
        assert src2 != src
        # The eight brackets shared one BLAS. Slot 0 left it; that
        # body is still sdf_partdef_0, and a new sdf_partdef_1 appeared.
        assert compiler._last_blas_bodies[0] == kept
        assert len(compiler._last_blas_bodies) == 2
        assert s.distinct_shapes == 2

    def test_a_spawned_instance_is_refit(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        src = compiler.compile_assembly(first)
        grown = _grid(_bracket(), 9)
        src2 = compiler.update_assembly(grown)
        s = compiler.last_compile_stats
        assert s.update == sm.REFIT
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert s.instance_count == 9
        assert src2 == src
        leaves = {n.part_idx for n in compiler.last_bvh_nodes
                  if n.part_idx >= 0}
        assert 8 in leaves
        assert compiler.last_instance_transforms[8][2] == 0

    def test_a_deleted_instance_is_refit(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        src = compiler.compile_assembly(first)
        shrunk = _grid(_bracket(), 7)
        src2 = compiler.update_assembly(shrunk)
        s = compiler.last_compile_stats
        assert s.update == sm.REFIT
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert s.instance_count == 7
        assert src2 == src
        live = []

        def _walk(i):
            n = compiler.last_bvh_nodes[i]
            if n.part_idx >= 0:
                live.append(n.part_idx)
                return
            if n.left >= 0:
                _walk(n.left)
            if n.right >= 0:
                _walk(n.right)

        _walk(0)
        assert 7 not in live
        assert len(compiler.last_instance_transforms) == 7

    def test_shrinking_the_last_copy_of_a_shape_skips_emit(self):
        """Unused sdf_partdef stays. No compile_assembly."""
        compiler = GlslSdfCompiler()
        bracket = _bracket()
        bolt = _bolt()
        insts = []
        for k in range(6):
            T = np.eye(4)
            T[0, 3] = k * 0.4
            insts.append(types.SimpleNamespace(part=bracket, transform=T))
        T = np.eye(4)
        T[1, 3] = 2.0
        insts.append(types.SimpleNamespace(part=bolt, transform=T))
        mixed = types.SimpleNamespace(instances=insts, name='mixed')
        src = compiler.compile_assembly(mixed)
        assert compiler.last_compile_stats.distinct_shapes == 2
        kept = compiler._last_blas_bodies[:]
        only_brackets = types.SimpleNamespace(
            instances=insts[:-1], name='brackets')
        src2 = compiler.update_assembly(only_brackets)
        s = compiler.last_compile_stats
        assert s.update == sm.REFIT
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert s.instance_count == 6
        assert src2 == src
        assert compiler._last_blas_bodies == kept

    def test_a_first_load_still_rebuilds(self):
        compiler = GlslSdfCompiler()
        src = compiler.update_assembly(_grid(_bracket(), 8))
        s = compiler.last_compile_stats
        assert s.update == sm.REBUILD
        assert s.emitted is True
        assert 'sdf_partdef_0' in src

    def test_crossing_the_bvh_threshold_still_rebuilds(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 4)
        src = compiler.compile_assembly(first)
        assert compiler.last_bvh_nodes is None
        grown = _grid(_bracket(), 5)
        src2 = compiler.update_assembly(grown)
        s = compiler.last_compile_stats
        assert s.update == sm.REBUILD
        assert s.emitted is True
        assert src2 != src
        assert compiler.last_bvh_nodes is not None

    def test_spawning_a_new_solid_rebuilds_that_partdef_only(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        src = compiler.compile_assembly(first)
        kept = compiler._last_blas_bodies[0]
        stub = types.SimpleNamespace(
            geometry_hash='spawned-solid',
            features=[],
            active_features=[],
        )
        T = np.eye(4)
        T[0, 3] = 4.0
        grown = types.SimpleNamespace(
            instances=list(first.instances) + [
                types.SimpleNamespace(part=stub, transform=T)],
            name='grown-new',
        )
        src2 = compiler.update_assembly(grown)
        s = compiler.last_compile_stats
        assert s.update == sm.REBUILD
        assert s.emitted is True
        assert s.rebuilt_shapes == 1
        assert s.distinct_shapes == 2
        assert s.instance_count == 9
        assert src2 != src
        assert compiler._last_blas_bodies[0] == kept
        assert compiler.last_instance_transforms[8][2] == 1

    def test_instance_dispatch_cannot_skip_emit_on_spawn(self):
        """Wrappers are per slot. A longer list is a GLSL change."""
        previous = gl_compiler.set_dispatch('instance')
        try:
            compiler = GlslSdfCompiler()
            first = _grid(_bracket(), 8)
            src = compiler.compile_assembly(first)
            src2 = compiler.update_assembly(_grid(_bracket(), 9))
            s = compiler.last_compile_stats
            assert s.update == sm.REBUILD
            assert s.emitted is True
            assert src2 != src
        finally:
            gl_compiler.set_dispatch(previous)

    def test_instance_dispatch_cannot_skip_emit_on_a_move(self):
        """Wrappers bake the transform. A move there is a GLSL change."""
        previous = gl_compiler.set_dispatch('instance')
        try:
            compiler = GlslSdfCompiler()
            first = _grid(_bracket(), 8)
            src = compiler.compile_assembly(first)
            src2 = compiler.update_assembly(_translate(first))
            s = compiler.last_compile_stats
            assert s.update == sm.REBUILD
            assert s.emitted is True
            assert src2 != src
        finally:
            gl_compiler.set_dispatch(previous)

    def test_compile_assembly_still_always_rebuilds(self):
        """The scale suite times a rebuild. Incremental is update_assembly."""
        compiler = GlslSdfCompiler()
        scene = _grid(_bracket(), 8)
        compiler.compile_assembly(scene)
        compiler.compile_assembly(scene)
        assert compiler.last_compile_stats.update == sm.REBUILD
        assert compiler.last_compile_stats.emitted is True
        assert compiler.last_compile_stats.rebuilt_shapes == 1


class TestAOnePartSolidRebuildsThatBlasOnly:
    """The next rung after TLAS refit: edit one solid, keep the rest."""

    def _mixed(self, n_each=4):
        """n brackets then n bolts — two BLAS, one scene."""
        bracket = _bracket()
        bolt = _bolt()
        insts = []
        for k in range(n_each):
            T = np.eye(4)
            T[0, 3] = k * 0.4
            insts.append(types.SimpleNamespace(part=bracket, transform=T))
        for k in range(n_each):
            T = np.eye(4)
            T[1, 3] = k * 0.4
            insts.append(types.SimpleNamespace(part=bolt, transform=T))
        return types.SimpleNamespace(instances=insts, name='mixed')

    @staticmethod
    def _replace_part(assembly, start, new_part):
        insts = []
        for i, inst in enumerate(assembly.instances):
            part = new_part if i >= start else inst.part
            insts.append(types.SimpleNamespace(
                part=part,
                transform=np.array(inst.transform, copy=True),
            ))
        return types.SimpleNamespace(instances=insts, name='edited')

    @staticmethod
    def _count_compiles(compiler, fn):
        calls = []
        orig = compiler.compile

        def wrapped(part):
            calls.append(id(part))
            return orig(part)

        compiler.compile = wrapped
        try:
            fn()
        finally:
            compiler.compile = orig
        return calls

    def test_replacing_one_shape_recompiles_only_that_partdef(self):
        compiler = GlslSdfCompiler()
        scene = self._mixed(4)
        compiler.compile_assembly(scene)
        assert compiler.last_compile_stats.rebuilt_shapes == 2
        kept = compiler._last_blas_bodies[0]
        other = compiler._last_blas_bodies[1]
        stub = types.SimpleNamespace(
            geometry_hash='not-the-bolt',
            features=[],
            active_features=[],
        )
        edited = self._replace_part(scene, 4, stub)
        calls = self._count_compiles(
            compiler, lambda: compiler.update_assembly(edited))
        s = compiler.last_compile_stats
        assert s.update == sm.REBUILD
        assert s.emitted is True
        assert s.rebuilt_shapes == 1
        assert s.distinct_shapes == 2
        assert len(calls) == 1
        assert calls[0] == id(stub)
        assert compiler._last_blas_bodies[0] == kept
        assert compiler._last_blas_bodies[1] != other

    def test_a_transform_only_edit_on_a_mixed_scene_is_still_refit(self):
        compiler = GlslSdfCompiler()
        scene = self._mixed(4)
        src = compiler.compile_assembly(scene)
        calls = self._count_compiles(
            compiler, lambda: compiler.update_assembly(_translate(scene)))
        s = compiler.last_compile_stats
        assert s.update == sm.REFIT
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert calls == []
        assert compiler.last_sdf_glsl == src

    def test_the_untouched_partdef_stays_byte_identical(self):
        """Spliced GLSL, not a fresh emit of every body."""
        compiler = GlslSdfCompiler()
        scene = self._mixed(4)
        compiler.compile_assembly(scene)
        before = compiler.last_sdf_glsl
        stub = types.SimpleNamespace(
            geometry_hash='not-the-bolt',
            features=[],
            active_features=[],
        )
        compiler.update_assembly(self._replace_part(scene, 4, stub))
        after = compiler.last_sdf_glsl
        assert compiler.last_compile_stats.update == sm.REBUILD
        assert 'float sdf_partdef_0(vec3 p)' in after
        assert 'float sdf_partdef_1(vec3 p)' in after
        # The bracket body is a substring of both shaders.
        assert compiler._last_blas_bodies[0] in before
        assert compiler._last_blas_bodies[0] in after

    def test_splitting_a_shared_blas_appends_a_partdef(self):
        """One of eight identical instances becomes a new solid."""
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        compiler.compile_assembly(first)
        assert compiler.last_compile_stats.rebuilt_shapes == 1
        stub = types.SimpleNamespace(
            geometry_hash='split-off',
            features=[],
            active_features=[],
        )
        swapped = types.SimpleNamespace(
            instances=[
                types.SimpleNamespace(
                    part=stub if i == 0 else inst.part,
                    transform=np.array(inst.transform, copy=True),
                )
                for i, inst in enumerate(first.instances)
            ],
            name='split',
        )
        calls = self._count_compiles(
            compiler, lambda: compiler.update_assembly(swapped))
        s = compiler.last_compile_stats
        assert s.update == sm.REBUILD
        assert s.emitted is True
        assert s.rebuilt_shapes == 1
        assert s.distinct_shapes == 2
        assert len(calls) == 1
        rows = compiler.last_instance_transforms
        assert rows[0][2] == 1
        assert all(row[2] == 0 for row in rows[1:])


class TestTheViewportTakesThePlan:
    """load_assembly is the live path. No GL context required."""

    def test_load_assembly_calls_update_assembly(self):
        src = inspect.getsource(KenformaGLViewport.load_assembly)
        assert 'update_assembly' in src
        assert 'compile_assembly' not in src
        assert 'plan_for_kind' in src
        assert 'plan.rebuild_shader' in src
        assert 'if plan.rebuild_shader:' in src
        assert 'self._rebuild_shader()' in src

    def test_shader_rebuild_is_gated_on_the_plan(self):
        """A refit must not compile a new program. Count the ungated
        calls: only the rebuild-shader branch may invoke it."""
        src = inspect.getsource(KenformaGLViewport.load_assembly)
        # The only _rebuild_shader in this method sits under the plan.
        body = src.split('if plan.rebuild_shader:')[-1]
        assert 'self._rebuild_shader()' in body
        before = src.split('if plan.rebuild_shader:')[0]
        assert 'self._rebuild_shader()' not in before

    def test_refit_marks_textures_dirty(self):
        src = inspect.getsource(KenformaGLViewport.load_assembly)
        assert 'plan.upload_bvh' in src
        assert 'plan.upload_transforms' in src
        assert 'self._bvh_uploaded = None' in src
        assert 'self._transforms_uploaded = None' in src

    def test_the_widget_keeps_one_compiler(self):
        src = inspect.getsource(KenformaGLViewport.__init__)
        assert 'self._compiler' in src
        assert 'GlslSdfCompiler()' in src

    def test_a_spawn_is_not_the_mate_drag_lod_path(self):
        compiler = GlslSdfCompiler()
        first = _grid(_bracket(), 8)
        compiler.compile_assembly(first)
        stub = types.SimpleNamespace(_compiler=compiler)
        assert KenformaGLViewport._would_refit(
            stub, _grid(_bracket(), 9)) is False
        assert KenformaGLViewport._would_refit(
            stub, _translate(first)) is True

    def test_classification_to_upload_matches_the_plan(self):
        """The regression the brief asked for: classify → upload."""
        kinds = sm.classify_edits(
            ['hash:a', 'hash:a', 'hash:a'],
            ['hash:a', 'hash:a', 'hash:a'],
            [False, True, False],
        )
        assert kinds == (sm.REUSE, sm.REFIT, sm.REUSE)
        plan = sm.plan_gpu_upload(kinds)
        assert plan.kind == sm.REFIT
        assert plan.emit_glsl is False
        assert plan.rebuild_shader is False
        assert plan.upload_transforms is True
        assert plan.upload_bvh is True
        # And that is the gate load_assembly uses.
        vp_src = inspect.getsource(KenformaGLViewport.load_assembly)
        assert 'if plan.rebuild_shader:' in vp_src
        assert 'if plan.upload_transforms:' in vp_src
        assert 'if plan.upload_bvh:' in vp_src
