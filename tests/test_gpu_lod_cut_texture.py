"""
tests/test_gpu_lod_cut_texture.py
================================
Cut / skip buffer the shipping ``near`` walk reads when ``--lod`` is on.

Default emit is still the main shader: no ``pvs`` / ``lod_cut`` /
``min_px``, and the shape-path ``/50`` cannot regress.
``--lod`` honours a named-instance skip and a far cut (fewer visits
or a golden ray). A #509 near-pinned leaf is still evaluated.

``DEFAULT_COH_BUDGET`` and the 4 px / grid-8 gate are not retuned.
STATUS item 33 is not this file.
"""

from __future__ import annotations

import functools
import math
import random
import types
from pathlib import Path

import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    BVHGlslEmitter,
    TraverseProfile,
    lod_cut_enabled,
    scene_distance,
    set_child_order,
    set_lod_cut,
)
from kenforma.gpu.coherence_lod import (
    DEFAULT_COH_BUDGET,
    desired_selection,
    leaf_is_near,
)
from kenforma.gpu.lod_cut_texture import (
    LOD_NODES_PER_ROW,
    cut_skip_for_view,
    pack_lod_cut,
    skipped_by_name,
    unpack_lod_cut,
)
from kenforma.gpu.pvs_lod import DEFAULT_GRID, DEFAULT_MIN_PX, View
from kenforma.ui.gl import compiler as gl_compiler
from kenforma.ui.gl.compiler import GlslSdfCompiler


@pytest.fixture
def restore_lod():
    previous = set_lod_cut(False)
    yield
    set_lod_cut(previous)


def _sphere_leaf(spheres):
    def leaf_sdf(idx, p):
        c, r = spheres[idx]
        return math.dist(c, p) - r
    return leaf_sdf


def _two_named():
    """``keep`` is a large near sphere; ``drop`` is a millimetre far +X."""
    names = ('keep', 'drop')
    spheres = {
        0: ([0.0, 0.0, 0.0], 1.0),
        1: ([80.0, 0.0, 0.0], 0.001),
    }
    parts = []
    for i, (c, r) in spheres.items():
        parts.append((i, AABB(min=[c[j] - r for j in range(3)],
                              max=[c[j] + r for j in range(3)])))
    return BVHBuilder().build(parts), _sphere_leaf(spheres), names, spheres


def _two_cluster(n_each=48, gap=40.0, radius=0.12, seed=3):
    rng = random.Random(seed)
    spheres = {}
    parts = []
    for _cluster, cx in enumerate((0.0, gap)):
        for _ in range(n_each):
            c = [cx + rng.uniform(-0.8, 0.8),
                 rng.uniform(-0.8, 0.8),
                 rng.uniform(-0.8, 0.8)]
            i = len(parts)
            spheres[i] = (c, radius)
            parts.append((i, AABB(min=[c[j] - radius for j in range(3)],
                                  max=[c[j] + radius for j in range(3)])))
    return BVHBuilder().build(parts), _sphere_leaf(spheres), n_each


def _emit(n=8, order='near'):
    parts = [(i, AABB(min=[i * 0.2, 0, 0],
                      max=[i * 0.2 + 0.1, 0.1, 0.1]))
             for i in range(n)]
    previous = set_child_order(order)
    try:
        emitter = BVHGlslEmitter(
            BVHBuilder().build(parts),
            ['return 1.0;'] * n)
        pre, scene = emitter.emit()
        return pre, scene, emitter.emit_instance_id()
    finally:
        set_child_order(previous)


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


class TestTheConstantsAreUntouched:
    def test_the_509_budget_is_still_the_scale_walk(self):
        assert DEFAULT_COH_BUDGET == 19

    def test_the_515_gate_is_still_four_px_grid_eight(self):
        assert DEFAULT_MIN_PX == 4.0
        assert DEFAULT_GRID == 8

    def test_the_row_width_matches_the_node_table(self):
        from kenforma.gpu.bvh_texture import NODES_PER_ROW
        assert LOD_NODES_PER_ROW == NODES_PER_ROW


class TestTheSwitch:
    def test_it_is_off_by_default(self):
        assert lod_cut_enabled() is False

    def test_setting_it_returns_the_previous_value(self, restore_lod):
        assert set_lod_cut(True) is False
        assert lod_cut_enabled() is True
        assert set_lod_cut(False) is True


class TestDefaultEmitIsUnchanged:
    """Done-when 1. Same GLSL as main so /50 cannot regress."""

    def test_the_emitted_near_path_has_no_cut_or_gate_words(self):
        pre, scene, ident = _emit()
        for src in (pre, scene, ident):
            assert 'lod_cut' not in src
            assert 'pvs' not in src
            assert 'min_px' not in src
            assert '_lodCut' not in src
            assert '_lodSkip' not in src
            assert 'uLodCut' not in src
        assert 'float _bd2 = dot(_q, _q);' in scene
        assert '_bvh_leaf_or_box(_cpi,' in scene

    def test_the_shape_path_emit_has_no_cut_or_gate_words(self):
        previous = gl_compiler.set_dispatch('shape')
        try:
            src = GlslSdfCompiler().compile_assembly(_grid(_bracket(), 8))
        finally:
            gl_compiler.set_dispatch(previous)
        assert 'lod_cut' not in src
        assert 'pvs' not in src
        assert 'min_px' not in src
        assert '_lodCut' not in src
        assert 'uLodCut' not in src


class TestLodEmitHonoursANamedSkip:
    """Done-when 2. ``--lod`` emit + a skip of a named instance."""

    def test_the_emitted_walk_reads_the_buffer(self, restore_lod):
        set_lod_cut(True)
        pre, scene, ident = _emit()
        assert 'uLodCut' in pre
        assert '_lodCut' in pre
        assert '_lodSkip' in pre
        assert 'if (_lodSkip(_nd)) continue;' in scene
        assert 'if (_cullPrimary != 0 && _lodSkip(_nd)) continue;' not in scene
        assert 'else if (_lodCut(_nd))' in scene
        assert '_lodCut(_near)' in scene
        assert '_lodSkip(_near)' in scene
        assert 'if (_lodSkip(_nd)) continue;' in ident

    def test_a_named_instance_is_not_visited(self, restore_lod):
        nodes, leaf_sdf, names, _ = _two_named()
        skip = skipped_by_name(names, 'drop')
        assert skip == [False, True]
        packed = pack_lod_cut(nodes, skipped=skip)
        cut, dead = unpack_lod_cut(packed, len(nodes))
        assert any(dead)
        for i, nd in enumerate(nodes):
            if nd.part_idx == 1:
                assert dead[i] is True
            if nd.part_idx == 0:
                assert dead[i] is False
        p = [200.0, 200.0, 200.0]
        ship = TraverseProfile()
        gated = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=gated, skipped=skip)
        assert 1 not in gated.leaf_ids
        assert gated.gate_skips >= 1
        set_lod_cut(True)
        _pre, scene, _ = _emit()
        assert '_lodSkip' in scene

    def test_an_unknown_name_is_refused(self):
        with pytest.raises(ValueError, match='unknown instance'):
            skipped_by_name(('keep', 'drop'), 'missing')


class TestLodEmitHonoursAFarCut:
    """Done-when 2. Far internals box-and-stop: fewer visits + a golden ray."""

    def test_a_far_cut_is_one_box(self, restore_lod):
        nodes, leaf_sdf, _n_each = _two_cluster()
        p = [200.0, 200.0, 200.0]
        selected = desired_selection(nodes, p)
        assert selected[0] and selected.count(True) == 1
        packed = pack_lod_cut(nodes, selected=selected)
        cut, skip = unpack_lod_cut(packed, len(nodes))
        assert cut[0] is True
        assert not any(skip)
        # Only internals carry the cut bit — the root is one.
        assert cut.count(True) == 1
        ship = TraverseProfile()
        lod = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        got = scene_distance(nodes, leaf_sdf, p, near_first=True,
                             profile=lod, lod_cut=selected)
        assert lod.visits < ship.visits
        assert lod.visits == 1
        assert lod.lod_stops == 1
        assert lod.leaf_evals == 0
        golden = nodes[0].bbox.distance_to(p)
        assert got == pytest.approx(golden, abs=1e-12)
        set_lod_cut(True)
        _pre, scene, _ = _emit()
        assert 'else if (_lodCut(_nd))' in scene
        assert 'd = min(d, sqrt(_bd2));' in scene


class TestANearPinnedLeafIsStillEvaluated:
    """Done-when 3. #509 near leaves stay exact through the buffer."""

    def test_the_near_leaf_set_matches_shipping(self):
        nodes, leaf_sdf, n_each = _two_cluster()
        p = [0.0, 0.0, 0.0]
        selected = desired_selection(nodes, p)
        packed = pack_lod_cut(nodes, selected=selected)
        cut, skip = unpack_lod_cut(packed, len(nodes))
        assert not any(skip)
        for i, nd in enumerate(nodes):
            if nd.part_idx >= 0 and leaf_is_near(nd, p):
                assert cut[i] is False, 'a leaf is not a cut bit'
        ship = TraverseProfile()
        lod = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=lod, lod_cut=selected)
        assert set(ship.leaf_ids) == set(lod.leaf_ids)
        assert ship.leaf_ids
        assert all(i < n_each for i in ship.leaf_ids)
        assert ship.leaf_evals == lod.leaf_evals

    def test_a_pin_unskips_the_near_named_leaf(self):
        nodes, leaf_sdf, names, _ = _two_named()
        p = [0.0, 0.0, 0.0]
        skip = skipped_by_name(names, 'keep', 'drop')
        view = View(cam_pos=(0.0, 0.0, 6.0), cam_target=(0.0, 0.0, 0.0))
        cut, pinned, _gate = cut_skip_for_view(nodes, view, p=p)
        packed = pack_lod_cut(nodes, selected=cut, skipped=pinned)
        _cut_bits, dead = unpack_lod_cut(packed, len(nodes))
        for i, nd in enumerate(nodes):
            if nd.part_idx == 0 and leaf_is_near(nd, p):
                assert dead[i] is False
        got = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True,
                       profile=got, lod_cut=cut, skipped=pinned)
        assert 0 in got.leaf_ids
        assert skip[0] is True  # the raw name-mask would have dropped it


class TestPackerRefusesAWrongCutLength:
    def test_it_names_the_lengths(self):
        nodes, *_rest = _two_named()
        with pytest.raises(ValueError, match='lod_cut'):
            pack_lod_cut(nodes, selected=[True])


class TestTheViewportFlag:
    def test_the_gl_widget_forwards_the_emit_switch(self, restore_lod):
        from kenforma.ui.gl.viewport import KenformaGLViewport
        stub = types.SimpleNamespace(_lod_uploaded='dirty')
        previous = KenformaGLViewport.set_lod_cut(stub, True)
        assert previous is False
        assert lod_cut_enabled() is True
        assert stub._lod_uploaded is None
        assert KenformaGLViewport.lod_cut(stub) is True

    def test_the_texture_unit_is_distinct(self):
        from kenforma.ui.gl.viewport import KenformaGLViewport
        units = {
            KenformaGLViewport.MATERIAL_TEXTURE_UNIT,
            KenformaGLViewport.BRICK_ATLAS_UNIT,
            KenformaGLViewport.BRICK_INDEX_UNIT,
            KenformaGLViewport.BRICK_PARAM_UNIT,
            KenformaGLViewport.BVH_NODE_UNIT,
            KenformaGLViewport.INSTANCE_XF_UNIT,
            KenformaGLViewport.LOD_CUT_UNIT,
        }
        assert len(units) == 7
        assert KenformaGLViewport.LOD_CUT_UNIT < 16


class TestTheCompilerRebuildsWhenTheFlagFlips:
    def test_update_assembly_emits_the_buffer_after_lod_on(self, restore_lod):
        assembly = _grid(_bracket(), 8)
        previous = gl_compiler.set_dispatch('shape')
        try:
            compiler = GlslSdfCompiler()
            src0 = compiler.compile_assembly(assembly)
            assert '_lodCut' not in src0
            set_lod_cut(True)
            src1 = compiler.update_assembly(assembly)
            assert '_lodCut' in src1
            assert 'uLodCut' in src1
        finally:
            gl_compiler.set_dispatch(previous)


class TestTheBenchmarkOffersIt:
    def test_the_flag_is_offered(self, capsys):
        import importlib.util
        path = Path(__file__).resolve().parents[1] / 'scripts' \
            / 'run_render_benchmark.py'
        spec = importlib.util.spec_from_file_location(
            'run_render_benchmark_lod', path)
        bench = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(bench)
        with pytest.raises(SystemExit):
            bench.main(['--help'])
        out = capsys.readouterr().out
        assert '--lod' in out
        assert 'near-pinned' in out
        assert '/50' in out
