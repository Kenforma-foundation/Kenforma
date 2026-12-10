"""
tests/test_gpu_dispatch.py
==========================
R1 stage 1b: dispatch over shapes instead of over instances.

What this has to establish
--------------------------
Two things, and the second is the one that would otherwise go unnoticed.

**That the shader stops growing with the instance count.** That is the
stage's whole purpose — a 1000-instance scene was OOM-killed inside
``glCompileShader`` at 13.9 GB before a frame existed
(``docs/gpu-1000-instance-compile-2026-09-08.md``) — and it is a property
of the emitted text, so it is checkable here.

**That the two modes compute the same field.** A transform read from a
texture instead of folded into the source can be wrong in ways that do
not fail: a transposed rotation, an offset with the wrong sign, an
instance reading its neighbour's row. Every one of those renders. So the
two are compiled against the same assembly and evaluated at the same
points through :mod:`kenforma.gpu.glsl_eval`, which runs the emitted GLSL
— including its ``texelFetch`` against the packed rows — on the CPU.
That is the technique R1 stage 3c-2 used to settle a shader without the
laptop, and it is the reason ``sdf_instance`` is written as an ``else
if`` chain rather than as early returns.

The instance path is the one that ships. Every test that touches the
module-level switch restores it, and one below asserts the default.
"""

from __future__ import annotations

import functools
import types
from pathlib import Path

import numpy as np
import pytest

from kenforma.gpu.glsl_eval import compile_field
from kenforma.gpu.transform_texture import pack_transforms
from kenforma.ui.gl import compiler as gl_compiler
from kenforma.ui.gl.compiler import GlslSdfCompiler


@pytest.fixture
def instance_dispatch():
    """Leave the module-level mode as it was found, whatever a test did."""
    previous = gl_compiler.dispatch()
    yield
    gl_compiler.set_dispatch(previous)


@functools.lru_cache(maxsize=8)
def _example(name):
    """A shipped part by name, cached: building one is the slow half of
    every test here and none of them is mutated."""
    from kenforma.runner import KenformaRunner
    path = (Path(__file__).resolve().parents[1]
            / 'examples' / f'{name}.kenforma')
    result = KenformaRunner().run(str(path))
    assert result.part is not None, result.errors
    return result.part


@functools.lru_cache(maxsize=1)
def _bracket():
    """A real shipped part, cached: building it is the slow half of
    every test here and it is never mutated."""
    from kenforma.runner import KenformaRunner
    path = Path(__file__).resolve().parents[1] / 'examples' / 'bracket.kenforma'
    result = KenformaRunner().run(str(path))
    assert result.part is not None, result.errors
    return result.part


def _grid(part, n, rotate=True):
    """``n`` instances of one part, spread and turned.

    Turned because a translation-only assembly cannot tell a rotation
    from its transpose, and that is the mistake this file exists to
    catch.
    """
    insts = []
    for k in range(n):
        T = np.eye(4)
        T[0, 3], T[1, 3] = 0.13 * k, 0.04 * k
        if rotate:
            a = 0.4 * (k + 1)
            c, s = np.cos(a), np.sin(a)
            T[:3, :3] = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
        insts.append(types.SimpleNamespace(part=part, transform=T))
    return types.SimpleNamespace(instances=insts, name=f'grid-{n}')


def _compile(assembly, mode):
    previous = gl_compiler.set_dispatch(mode)
    try:
        compiler = GlslSdfCompiler()
        return compiler.compile_assembly(assembly), compiler
    finally:
        gl_compiler.set_dispatch(previous)


class TestTheSwitch:

    def test_the_shipped_default_is_per_shape(self):
        """Flipped 2026-09-09, on the card and not before it.

        The switch existed so the change would be measurable before it
        was chosen, and the two rasterisers disagreed in *sign*: llvmpipe
        put shape 1.15x slower (3 495.7 -> 4 004.6 ms), Andrew's RTX PRO
        2000 put it 1.11x faster (159.1 -> 143.8 ms, starfighter at
        1854x1131, timer_query, n=120). The card is what ships."""
        assert gl_compiler.dispatch() == 'shape'

    def test_an_unknown_mode_is_refused(self, instance_dispatch):
        with pytest.raises(ValueError):
            gl_compiler.set_dispatch('shapes')      # the plural typo
        assert gl_compiler.dispatch() == 'shape'

    def test_set_returns_the_previous_mode(self, instance_dispatch):
        assert gl_compiler.set_dispatch('instance') == 'shape'
        assert gl_compiler.set_dispatch('shape') == 'instance'

    def test_the_instance_path_is_still_reachable(self, instance_dispatch):
        """Kept, not deleted: it is what every number of record before
        2026-09-09 was measured on, and the A/B has to stay re-runnable
        for the next card."""
        assert 'instance' in gl_compiler.DISPATCH_MODES
        gl_compiler.set_dispatch('instance')
        assert gl_compiler.dispatch() == 'instance'


class TestWhatEachModeEmits:

    def test_the_instance_path_never_mentions_the_texture(self):
        """The shipped shader is untouched by this stage. If it declared
        the sampler, the A/B would not be measuring only the dispatch."""
        src, _ = _compile(_grid(_bracket(), 13), 'instance')
        assert 'uInstanceXf' not in src
        assert 'sdf_instance(' not in src
        assert 'float sdf_part_12(vec3 p)' in src

    def test_the_shape_path_emits_no_per_instance_function(self):
        src, _ = _compile(_grid(_bracket(), 13), 'shape')
        assert 'uniform sampler2D uInstanceXf;' in src
        assert 'float sdf_part_' not in src
        assert 'float _bvh_0(vec3 p)' not in src

    def test_the_shape_chain_is_over_shapes_not_instances(self):
        """Thirteen instances of one part: one branch, not thirteen."""
        src, _ = _compile(_grid(_bracket(), 13), 'shape')
        assert src.count('sdf_partdef_0(_lp)') == 1
        assert 'sdf_partdef_1' not in src

    def test_transforms_are_returned_in_both_modes(self):
        """The viewport uploads them either way, so the mode change needs
        no second code path on the upload side."""
        for mode in ('instance', 'shape'):
            _, compiler = _compile(_grid(_bracket(), 6), mode)
            rows = compiler.last_instance_transforms
            assert len(rows) == 6
            assert all(r is not None for r in rows)
            assert {r[2] for r in rows} == {0}     # one distinct shape


class TestTheSceneShaderStopsGrowing:
    """R1 stage 1b's exit criterion, the half that is checkable without a
    GPU: a 1000-instance assembly's scene shader is within 10 % of the
    size a 13-instance one emits."""

    @staticmethod
    def _sizes(mode, counts):
        part = _bracket()
        return [len(_compile(_grid(part, n, rotate=False), mode)[0])
                for n in counts]

    def test_the_instance_path_grows_by_more_than_thirty_fold(self):
        # The measurement this stage exists because of, asserted so that
        # the comparison below cannot quietly become vacuous.
        small, large = self._sizes('instance', (13, 1000))
        assert large > 30 * small

    def test_the_shape_path_is_within_ten_percent(self):
        small, large = self._sizes('shape', (13, 1000))
        assert abs(large - small) / small < 0.10

    def test_and_it_is_far_smaller_than_the_instance_path(self):
        """The shape path is O(1) in N. Measured, 1000 × bracket:

        main (pre-slice)           shape 6 036   instance 316 216   52.4×
        this slice + helper        shape 6 742   instance 316 922   47.0×
        first emit, no helper (CI) shape 7 783   instance 317 963   40.8×

        +706 characters is the cheaper-visit block (squared cull,
        ``_bvh_leaf_or_box``, inlined child). It does not grow with N
        (13 vs 1000 is 0.03 %, already pinned above). ``/50`` was
        6 324 — 288 chars of slack on main, eaten by a constant that
        is still a 47× win vs the instance path. Pin the measured
        size and a 40× floor, not a lucky 50.
        """
        by_instance, = self._sizes('instance', (1000,))
        by_shape, = self._sizes('shape', (1000,))
        # 7495 after the preamble grew ``_cullPrimary`` + ``matHidden``.
        # Still O(1) in N; the 40× floor below is the load-bearing pin.
        assert by_shape < 7800, by_shape
        assert by_instance / by_shape > 40, (by_shape, by_instance)


class TestTheTwoModesAgree:
    """The guard against a silently misplaced part.

    Four instances or fewer, so ``sdf_scene`` is the flat union rather
    than the BVH traversal — ``glsl_eval`` has no loop, by design, and
    the BVH stack is one. The dispatch under test is the same either
    way: both paths call ``sdf_instance``.
    """

    @staticmethod
    def _fields(assembly):
        src_i, _ = _compile(assembly, 'instance')
        src_s, comp_s = _compile(assembly, 'shape')
        rows = pack_transforms(comp_s.last_instance_transforms)
        return (compile_field(src_i),
                compile_field(src_s, samplers={'uInstanceXf': rows}))

    @staticmethod
    def _points(n=2000, seed=0):
        return np.random.default_rng(seed).uniform(-0.30, 0.55, size=(n, 3))

    def test_they_agree_to_the_precision_of_the_literals(self):
        by_instance, by_shape = self._fields(_grid(_bracket(), 3))
        pts = self._points()
        a, b = by_instance(pts), by_shape(pts)
        # The `%.6f` literals the texture replaces round to 5e-7; the
        # float32 texels are finer than that. So the gap between the two
        # is the literals' own quantisation and nothing else.
        assert np.abs(a - b).max() < 5e-6
        # Not a comparison of two constants: the field has to vary.
        assert a.max() - a.min() > 0.1

    def test_a_rotation_is_not_transposed(self):
        """The failure a translation-only assembly cannot see.

        If the packer or the shader read the rotation the other way
        round, this assembly's parts land in different places and the
        fields disagree by millimetres rather than by 1e-7.
        """
        by_instance, by_shape = self._fields(_grid(_bracket(), 2))
        pts = self._points(seed=7)
        assert np.abs(by_instance(pts) - by_shape(pts)).max() < 5e-6

    def test_a_single_instance_agrees_too(self):
        by_instance, by_shape = self._fields(_grid(_bracket(), 1))
        pts = self._points(seed=3)
        assert np.abs(by_instance(pts) - by_shape(pts)).max() < 5e-6


class TestSeveralDistinctShapes:
    """The case the rest of this file did not reach.

    ``_grid`` places *n* instances of **one** part, so every agreement
    test above exercises a ``sdf_instance`` chain with a single branch.
    A chain of two or more was not merely untested — it could not be
    evaluated at all: ``glsl_eval``'s un-braced ``else`` consumed the
    rest of its enclosing block, swallowing the function's own ``return``
    and raising "return inside an else is not supported". So the shape
    path was checked against the instance path only where the branch is
    trivial, and the multi-shape chain that the starfighter and every
    real assembly emit went unchecked here.

    Four instances or fewer, so ``sdf_scene`` is the flat union rather
    than the BVH traversal.
    """

    #: Three shipped parts that compile to different definitions. Real
    #: geometry rather than variations on a box, so a shape index that
    #: resolved to the wrong definition would move a surface by
    #: centimetres rather than by a rounding error.
    NAMES = ('bracket', 'mount_plate', 'starfighter_engine')

    @staticmethod
    def _mixed():
        import types as _types
        insts = []
        for k, name in enumerate(TestSeveralDistinctShapes.NAMES):
            T = np.eye(4)
            T[0, 3], T[1, 3] = 0.16 * k, 0.05 * k
            a = 0.5 * (k + 1)
            c, s = np.cos(a), np.sin(a)
            T[:3, :3] = np.array([[c, -s, 0.0], [s, c, 0.0], [0.0, 0.0, 1.0]])
            insts.append(_types.SimpleNamespace(part=_example(name),
                                                transform=T))
        return _types.SimpleNamespace(instances=insts, name='mixed')

    def test_the_chain_has_one_branch_per_distinct_shape(self):
        src, compiler = _compile(self._mixed(), 'shape')
        assert src.count('float sdf_partdef_') == len(self.NAMES)
        for k in range(len(self.NAMES)):
            assert f'sdf_partdef_{k}(_lp)' in src
        # And each instance carries its own shape index, not shape 0.
        assert [row[2] for row in compiler.last_instance_transforms] == \
            list(range(len(self.NAMES)))

    def test_the_two_modes_agree_across_all_of_them(self):
        by_instance, by_shape = TestTheTwoModesAgree._fields(self._mixed())
        pts = np.random.default_rng(23).uniform(-0.15, 0.45, (200_000, 3))
        a, b = by_instance(pts), by_shape(pts)
        assert np.abs(a - b).max() < 5e-6
        # Near the surface is where a wrong shape index would show; far
        # from it the fields agree for reasons that are not the point.
        near = np.abs(a) < 1.0e-3
        assert near.sum() > 100, int(near.sum())
        assert np.abs(a[near] - b[near]).max() < 5e-6

    def test_a_wrong_shape_index_would_be_caught(self):
        """The assertion above is only worth something if swapping two
        shapes fails it. Repack the rows with two indices exchanged and
        check the field moves by millimetres, not by 1e-7."""
        from kenforma.gpu.glsl_eval import compile_field

        assembly = self._mixed()
        src_i, _ = _compile(assembly, 'instance')
        src_s, comp_s = _compile(assembly, 'shape')
        rows = list(comp_s.last_instance_transforms)
        rot, off, _k = rows[0]
        rows[0] = (rot, off, 1)                 # claim instance 0 is shape 1
        swapped = compile_field(
            src_s, samplers={'uInstanceXf': pack_transforms(rows)})
        pts = np.random.default_rng(23).uniform(-0.15, 0.45, (30_000, 3))
        assert np.abs(compile_field(src_i)(pts) - swapped(pts)).max() > 1e-3


class TestASlotWithNoPart:
    """A part-less instance makes the slot index and the position in the
    compacted list differ. That is what once sent every BVH leaf to the
    wrong part — geometry silently gone — so it is asserted in the new
    representation rather than assumed to have come along."""

    @staticmethod
    def _gappy():
        grid = _grid(_bracket(), 3)
        grid.instances[1].part = None
        return grid

    def test_the_slots_after_it_do_not_shift(self):
        _, compiler = _compile(self._gappy(), 'shape')
        rows = compiler.last_instance_transforms
        assert len(rows) == 3
        assert rows[1] is None
        assert rows[0][2] == rows[2][2] == 0     # both are shape 0

        # Slot 2 must still carry slot 2's transform — the inverse of the
        # placement _grid gives k=2 — and not slot 1's.
        placement = self._gappy().instances[2].transform
        rot, offset = placement[:3, :3].T, placement[:3, 3]
        assert rows[2][0] == pytest.approx(rot, abs=1e-12)
        assert rows[2][1] == pytest.approx(-rot @ offset, abs=1e-12)

    def test_the_two_modes_still_agree(self):
        """The end-to-end version: the inert row has to produce the same
        field as the instance path\'s padded ``return 1e9;`` body."""
        by_instance, by_shape = TestTheTwoModesAgree._fields(self._gappy())
        pts = TestTheTwoModesAgree._points(seed=11)
        a, b = by_instance(pts), by_shape(pts)
        assert np.abs(a - b).max() < 5e-6
        # And the scene is still the two real instances, not empty.
        assert a.min() < 0.0 and a.max() - a.min() > 0.1


class TestTheBvhEmitterSide:

    def test_one_dispatch_line_replaces_the_per_slot_chain(self):
        from kenforma.bvh import AABB, BVHBuilder, BVHGlslEmitter

        boxes = [(i, AABB(min=[i, 0, 0], max=[i + 1, 1, 1]))
                 for i in range(8)]
        nodes = BVHBuilder().build(boxes)
        bodies = [f'return sdf_part_{i}(p);' for i in range(8)]

        chained, _ = BVHGlslEmitter(nodes, bodies).emit()
        one, _ = BVHGlslEmitter(
            nodes, bodies, dispatch_body='return sdf_instance(_id, p);').emit()

        assert chained.count('if (_id ==') == 8
        assert 'float _bvh_7(vec3 p)' in chained
        assert one.count('if (_id ==') == 0
        assert 'float _bvh_0(vec3 p)' not in one
        assert 'return sdf_instance(_id, p);' in one
        # The traversal itself is untouched: only how a leaf resolves.
        assert '_bvh_dispatch(_id, p)' in chained and '_bvh_leaf' in one
