"""
tests/test_gpu_compile_stats.py
================================
``compile_assembly`` now reports instance count and CPU rebuild clocks.

The 1k-bracket ladder step is a measurement, not a renderer rewrite.
Frame time still needs the card; these hooks are the half the laptop
runner (and this file) can run without a GL context. Not marked
``gpu``: they compile GLSL text and do not need CUDA. The laptop
command for the *frame* half is ``--suite synthetic``.
"""

from __future__ import annotations

import functools
import types
from pathlib import Path

import numpy as np

from kenforma.bvh import child_order
from kenforma.ui.gl.compiler import AssemblyCompileStats, GlslSdfCompiler
from kenforma.ui.gl import compiler as gl_compiler


@functools.lru_cache(maxsize=1)
def _bracket():
    from kenforma.runner import KenformaRunner
    path = Path(__file__).resolve().parents[1] / 'examples' / 'bracket.kenforma'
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


def _compile(assembly):
    compiler = GlslSdfCompiler()
    src = compiler.compile_assembly(assembly)
    return src, compiler


class TestTheHookContract:

    def test_stats_are_none_before_any_assembly_compile(self):
        assert GlslSdfCompiler().last_compile_stats is None

    def test_an_empty_assembly_is_zero_instances(self):
        empty = types.SimpleNamespace(instances=[], name='empty')
        _, compiler = _compile(empty)
        s = compiler.last_compile_stats
        assert isinstance(s, AssemblyCompileStats)
        assert s.instance_count == 0
        assert s.distinct_shapes == 0
        assert s.bvh_node_count == 0
        assert s.bvh_build_ms == 0.0
        assert s.compile_ms >= 0.0
        assert s.dispatch == gl_compiler.dispatch()
        assert s.child_order == child_order()
        assert s.update == 'rebuild'
        assert s.emitted is True
        assert s.rebuilt_shapes == 0

    def test_below_the_bvh_threshold_there_is_no_build_clock(self):
        """Four or fewer instances use the flat union. A 0.0 rebuild
        clock there is a fact, not a missing measurement."""
        _, compiler = _compile(_grid(_bracket(), 3))
        s = compiler.last_compile_stats
        assert s.instance_count == 3
        assert s.distinct_shapes == 1
        assert s.bvh_node_count == 0
        assert s.bvh_build_ms == 0.0
        assert compiler.last_bvh_nodes is None

    def test_a_small_bvh_scene_times_the_build(self):
        src, compiler = _compile(_grid(_bracket(), 8))
        s = compiler.last_compile_stats
        assert s.instance_count == 8
        assert s.distinct_shapes == 1
        assert s.bvh_node_count == 2 * 8 - 1
        assert s.bvh_build_ms > 0.0
        assert s.compile_ms >= s.bvh_build_ms
        assert s.sdf_chars == len(src)
        assert s.dispatch == 'shape'
        assert s.child_order == 'near'
        assert s.update == 'rebuild'
        assert s.emitted is True
        assert s.rebuilt_shapes == 1


class TestOneThousandBrackets:
    """The ladder's first rung, on the shipping path.

    Not a frame time. The card number of record (2,084.7 ms / 0.48 fps)
    is ``fixed``-order and stale; this file records the CPU half on
    shipping ``shape`` / ``near`` so a laptop run has a compile number
    to sit next to.
    """

    def test_one_thousand_brackets_share_one_shape(self):
        src, compiler = _compile(_grid(_bracket(), 1000))
        s = compiler.last_compile_stats
        assert s.instance_count == 1000
        assert s.distinct_shapes == 1
        assert s.bvh_node_count == 2 * 1000 - 1
        assert s.compile_ms > 0.0
        assert s.bvh_build_ms > 0.0
        assert s.dispatch == 'shape'
        assert s.child_order == 'near'
        assert s.update == 'rebuild'
        assert s.emitted is True
        assert s.rebuilt_shapes == 1
        # Shape dispatch: a thousand instances emit roughly what thirteen
        # do. The instance path was 312 KB; this must stay far below that.
        assert s.sdf_chars < 20_000
        assert s.sdf_chars == len(src)
        print(
            f'\n1k brackets (CPU, shipping shape/near): '
            f'compile {s.compile_ms:.3f} ms, '
            f'bvh {s.bvh_build_ms:.3f} ms, '
            f'{s.sdf_chars} chars, {s.bvh_node_count} nodes',
            flush=True,
        )


class TestWorldBboxesMatchPerInstance:
    """Batch world AABBs are the same boxes as ``_part_world_bbox``.

    The feature walk is per distinct Part; the 8-corner transform is
    numpy for a shared solid. SDF answers stay the same only if the
    SAH sees the same (or allclose) leaves.
    """

    def test_a_bracket_grid_matches_the_scalar_boxes(self):
        part = _bracket()
        assembly = _grid(part, 64)
        compiler = GlslSdfCompiler()
        jobs = []
        scalar = []
        for i, inst in enumerate(assembly.instances):
            jobs.append((i, inst.part, inst.transform))
            scalar.append((i, compiler._part_world_bbox(
                inst.part, inst.transform)))
        batched = compiler._world_bboxes_for_instances(jobs)
        assert [slot for slot, _ in batched] == [slot for slot, _ in scalar]
        for (_i, a), (_j, b) in zip(batched, scalar):
            assert np.allclose(a.min, b.min, atol=1e-12)
            assert np.allclose(a.max, b.max, atol=1e-12)

    def test_compile_assembly_still_always_rebuilds(self):
        assembly = _grid(_bracket(), 32)
        compiler = GlslSdfCompiler()
        src_a = compiler.compile_assembly(assembly)
        src_b = compiler.compile_assembly(assembly)
        assert src_a == src_b
        assert compiler.last_compile_stats.update == 'rebuild'
        assert compiler.last_compile_stats.emitted is True
        assert 'uLodCut' not in src_a

    def test_default_emit_has_no_lod_cut(self):
        src, _compiler = _compile(_grid(_bracket(), 8))
        assert 'uLodCut' not in src
