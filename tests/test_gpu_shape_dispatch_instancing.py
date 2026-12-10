"""
tests/test_gpu_shape_dispatch_instancing.py
==========================================
Pin the shape-dispatch instancing that already ships. CPU only: compile
GLSL text and walk the host TLAS. No GL context, no ``gpu`` marker, so
the cpu CI runners collect this file.

What ships (main, cited below)
------------------------------
* ``dispatch()`` defaults to ``'shape'``
  (``kenforma/ui/gl/compiler.py:771``). ``compile_assembly`` then emits
  one GLSL branch per distinct shape and reads the instance transform
  as data (``compiler.py:4032`` / ``:4043``,
  ``_shape_dispatch_glsl`` ``:4258-4293``).
* The TLAS is ``BVHBuilder.build`` over instance world AABBs
  (``compiler.py:4143``, ``kenforma/bvh.py:1411``) only when
  ``N > BVH_THRESHOLD`` (``compiler.py:805``, value 4). Below that
  the emit is a flat union and ``bvh_node_count`` is 0. A full
  binary SAH with N leaves is 2N-1 nodes.
* ``update_assembly`` on a transform-only edit is ``REFIT``: same
  GLSL, new transform rows (``compiler.py:3358-3360``, ``:3419-3426``).
* A one-part solid edit under ``'shape'`` splices that ``sdf_partdef``
  only (``_try_partdef_rebuild`` ``compiler.py:3594-3668``).

This is not a two-level BVH and not ``build_instanced``. Pattern
copies stay unrolled inside one ``sdf_partdef``
(``_emit_pattern_circular`` ``compiler.py:2083``).
"""

from __future__ import annotations

import functools
import re
import types
from pathlib import Path

import numpy as np

from kenforma.bvh import AABB, BVHBuilder
from kenforma.gpu.shape_match import REBUILD, REFIT
from kenforma.ui.gl import compiler as gl_compiler
from kenforma.ui.gl.compiler import BVH_THRESHOLD, GlslSdfCompiler


EXAMPLES = Path(__file__).resolve().parents[1] / 'examples'

# One line per shape in sdf_instance; see compiler.py:4291-4293.
_SHAPE_BRANCH = re.compile(
    r'(?:else )?if \(_k == (\d+)\) \{ _d = sdf_partdef_\1\(_lp\); \}'
)


@functools.lru_cache(maxsize=8)
def _example(name: str):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner().run(str(EXAMPLES / f'{name}.kenforma'))
    assert result.part is not None, result.errors
    return result.part


def _grid(part, n, *, origin=(0.0, 0.0, 0.0)):
    insts = []
    ox, oy, oz = origin
    for k in range(n):
        T = np.eye(4)
        T[0, 3] = ox + k * 0.4
        T[1, 3] = oy
        T[2, 3] = oz
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return insts


def _assembly(*groups, name='asm'):
    insts = []
    for group in groups:
        insts.extend(group)
    return types.SimpleNamespace(instances=insts, name=name)


def _shape_branches(src: str) -> list[str]:
    """The ``if (_k == k)`` lines ``_shape_dispatch_glsl`` emits."""
    start = src.find('float sdf_instance(int _id, vec3 p)')
    assert start >= 0, 'shape dispatch missing sdf_instance'
    end = src.find('\n}', start)
    body = src[start:end]
    return _SHAPE_BRANCH.findall(body)


def _translate(assembly, slot=0, dx=0.25):
    insts = []
    for i, inst in enumerate(assembly.instances):
        T = np.array(inst.transform, dtype=float, copy=True)
        if i == slot:
            T[0, 3] += dx
        insts.append(types.SimpleNamespace(part=inst.part, transform=T))
    return types.SimpleNamespace(instances=insts, name=assembly.name)


def _edit_first_extrude_depth(part, factor=2.0):
    """A new Part whose first extrude/cut depth changed. Source untouched."""
    clone = part.independent_copy()
    for feat in clone.features:
        if feat.kind in ('extrude', 'cut_extrude') and 'depth_si' in feat.params:
            feat.params['depth_si'] = float(feat.params['depth_si']) * factor
            return clone
    raise AssertionError(f'{part.name} has no extrude depth to edit')


def _replace_part(assembly, old, new):
    insts = []
    for inst in assembly.instances:
        part = new if inst.part is old else inst.part
        insts.append(types.SimpleNamespace(
            part=part, transform=np.array(inst.transform, dtype=float, copy=True)))
    return types.SimpleNamespace(instances=insts, name=assembly.name + '-edited')


class TestShapeBranchCount:
    """N instances of K shapes emit K branches, not N.

    ``compiler.py:4032`` / ``:4043``: ``shape_mode`` takes
    ``_shape_dispatch_glsl(len(defs_by_text), ...)``.
    """

    def test_default_dispatch_is_shape(self):
        assert gl_compiler.dispatch() == 'shape'
        assert gl_compiler.DISPATCH_MODES == ('instance', 'shape')

    def test_n_copies_of_one_part_are_one_branch(self):
        n = BVH_THRESHOLD + 4
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(_assembly(_grid(_example('bracket'), n)))
        ks = _shape_branches(src)
        assert ks == ['0']
        assert compiler.last_compile_stats.distinct_shapes == 1
        assert compiler.last_compile_stats.instance_count == n
        assert src.count('sdf_partdef_0(_lp)') == 1
        assert 'sdf_partdef_1(_lp)' not in src

    def test_identical_parts_plus_a_pattern_are_k_branches_not_n(self):
        """Five patterned plates (linear hole pattern) and three brackets.

        Pattern copies unroll inside one ``sdf_partdef``
        (``compiler.py:2083``); they do not add dispatch branches.
        """
        plate = _example('patterned_plate')
        bracket = _example('bracket')
        n_plate, n_bracket = 5, 3
        n = n_plate + n_bracket
        assert n > BVH_THRESHOLD
        asm = _assembly(
            _grid(plate, n_plate),
            _grid(bracket, n_bracket, origin=(0.0, 2.0, 0.0)),
            name='plates+brackets',
        )
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(asm)
        ks = _shape_branches(src)
        assert ks == ['0', '1'], ks
        s = compiler.last_compile_stats
        assert s.distinct_shapes == 2
        assert s.instance_count == n
        assert src.count('sdf_partdef_0(_lp)') == 1
        assert src.count('sdf_partdef_1(_lp)') == 1
        assert 'sdf_partdef_2(_lp)' not in src
        # Instance-mode would grow wrappers with N. Shape mode must not.
        for i in range(n):
            assert f'float sdf_part_{i}(vec3 p)' not in src


class TestTlasIsTwoNMinusOne:
    """The shipping TLAS is one SAH over N instance AABBs.

    ``BVHBuilder.build`` (``bvh.py:1411``) called at
    ``compiler.py:4143`` only when ``N > BVH_THRESHOLD``
    (``compiler.py:805``). Full binary tree: N leaves → 2N-1 nodes.
    """

    def test_builder_node_count_is_two_n_minus_one(self):
        for n in (1, 2, 5, 8, 16):
            parts = [
                (i, AABB(min=[float(i), 0.0, 0.0],
                         max=[float(i) + 0.1, 0.1, 0.1]))
                for i in range(n)
            ]
            nodes = BVHBuilder().build(parts)
            assert len(nodes) == 2 * n - 1, (n, len(nodes))
            leaves = [nd for nd in nodes if nd.part_idx >= 0]
            assert len(leaves) == n

    def test_at_or_below_bvh_threshold_there_is_no_tlas(self):
        """``BVH_THRESHOLD`` (``compiler.py:805``) is the flat-union cut."""
        assert BVH_THRESHOLD == 4
        compiler = GlslSdfCompiler()
        compiler.compile_assembly(
            _assembly(_grid(_example('bracket'), BVH_THRESHOLD)))
        s = compiler.last_compile_stats
        assert s.instance_count == BVH_THRESHOLD
        assert s.bvh_node_count == 0
        assert compiler.last_bvh_nodes is None

    def test_compiled_tlas_is_two_n_minus_one(self):
        n = BVH_THRESHOLD + 4
        assert n > BVH_THRESHOLD
        compiler = GlslSdfCompiler()
        compiler.compile_assembly(_assembly(_grid(_example('bracket'), n)))
        s = compiler.last_compile_stats
        assert s.bvh_node_count == 2 * n - 1
        assert len(compiler.last_bvh_nodes) == 2 * n - 1
        leaves = [nd for nd in compiler.last_bvh_nodes if nd.part_idx >= 0]
        assert len(leaves) == n
        assert {nd.part_idx for nd in leaves} == set(range(n))


class TestTransformOnlyReuse:
    """A move changes transform rows only. GLSL and branches stay.

    ``update_assembly`` ``compiler.py:3358-3360`` / ``:3419-3426``.
    Rows are ``last_instance_transforms`` (``compiler.py:3295``).
    """

    def test_a_move_keeps_glsl_and_branches_byte_identical(self):
        n = 8
        compiler = GlslSdfCompiler()
        first = _assembly(_grid(_example('bracket'), n))
        src = compiler.compile_assembly(first)
        branches = _shape_branches(src)
        rows_before = compiler.last_instance_transforms
        assert rows_before is not None

        moved = _translate(first, slot=2, dx=1.0)
        src2 = compiler.update_assembly(moved)
        s = compiler.last_compile_stats
        assert s.update == REFIT
        assert s.emitted is False
        assert s.rebuilt_shapes == 0
        assert src2 == src
        assert compiler.last_sdf_glsl == src
        assert _shape_branches(src2) == branches
        rows_after = compiler.last_instance_transforms
        assert rows_after is not None
        assert len(rows_after) == len(rows_before)
        # Shape index is data. Only the moved slot's inverse translation
        # changes (``compiler.py:3502-3515``). Rotation stays.
        for i, (before, after) in enumerate(zip(rows_before, rows_after)):
            assert after[2] == before[2]
            if i == 2:
                assert np.allclose(after[0], before[0])
                assert not np.allclose(after[1], before[1])
            else:
                assert np.allclose(after[0], before[0])
                assert np.allclose(after[1], before[1])


class TestOneShapeRebuild:
    """Editing one shape's parameters rebuilds that branch only.

    ``_try_partdef_rebuild`` ``compiler.py:3594-3668``.
    """

    def test_editing_one_shape_leaves_the_other_branch_byte_identical(self):
        plate = _example('patterned_plate')
        bracket = _example('bracket')
        asm = _assembly(
            _grid(plate, 5),
            _grid(bracket, 3, origin=(0.0, 2.0, 0.0)),
            name='plates+brackets',
        )
        compiler = GlslSdfCompiler()
        src = compiler.compile_assembly(asm)
        assert compiler.last_compile_stats.distinct_shapes == 2
        plate_body = compiler._last_blas_bodies[0]
        bracket_body = compiler._last_blas_bodies[1]
        assert plate_body and bracket_body
        assert plate_body != bracket_body
        assert plate_body in src
        assert bracket_body in src

        edited_bracket = _edit_first_extrude_depth(bracket, factor=2.0)
        src2 = compiler.update_assembly(_replace_part(asm, bracket, edited_bracket))
        s = compiler.last_compile_stats
        assert s.update == REBUILD
        assert s.emitted is True
        assert s.rebuilt_shapes == 1
        assert s.distinct_shapes == 2
        assert compiler._last_blas_bodies[0] == plate_body
        assert compiler._last_blas_bodies[1] != bracket_body
        assert plate_body in src2
        assert bracket_body not in src2
        assert _shape_branches(src2) == ['0', '1']
