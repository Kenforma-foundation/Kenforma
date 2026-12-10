"""Hidden and skipped instances leave the ray march.

Lead's micro_turbojet run stamped 6 skipped in the tier line and then
marched the same 12,504,081 leaf evals as the unhidden frame. The
counter increments inside ``_bvh_leaf``, which the walk calls only
after ``matSkipped`` returns false, so those two totals match only
when the hide never reached a leaf the march evaluated. Product hide
(``instance_is_drawn``) was not an input to the tiers, the material
texture, or the TLAS. These tests pin the three repairs: the node
cull is the default, a hide rebuilds the node texture over the
visible instances without a shader compile, and the flat union tests
``matSkipped``.
"""

from __future__ import annotations

import re
from types import SimpleNamespace

import numpy as np
import pytest

from kenforma.bvh import (
    AABB, BVHBuilder, SUBTREE_CULLED, TraverseProfile, cull_mode,
    instance_id, scene_distance, set_cull_mode, tlas_sah_cost,
)
from kenforma.gpu.bvh_texture import pack_bvh_nodes, unpack_node
from kenforma.gpu.culling import TIER_BRICK, TIER_SKIP, TIER_TRACE
from kenforma.gpu.live_tlas import build_visible_tlas
from kenforma.gpu.orbit_select import (
    INSTANCE_PICK_WALK_CROSSOVER_N,
    HostFillCache,
    bind_pick_node_table,
    cache_live_pick_boxes,
    pick_instance_along_ray,
)
from kenforma.gpu.pvs_lod import instance_count
from kenforma.ui.gl.viewport import KenformaGLViewport


def _grid(n=8, pitch=0.2):
    return BVHBuilder().build(
        [(i, AABB(min=[i * pitch, 0.0, 0.0],
                  max=[i * pitch + 0.1, 0.1, 0.1]))
         for i in range(n)])


def _centers(nodes):
    out = []
    for nd in nodes:
        if nd.part_idx < 0:
            continue
        c = [(nd.bbox.min[a] + nd.bbox.max[a]) * 0.5 for a in range(3)]
        out.append((nd.part_idx, c))
    return out


def _march(nodes, points):
    """CPU reference of the traversal. Counts SDF calls, not visits."""
    prof = TraverseProfile()

    def leaf_sdf(idx, _p):
        return 0.0

    for p in points:
        scene_distance(nodes, leaf_sdf, p, profile=prof, near_first=True)
    return prof


def _view(nodes, instances):
    return SimpleNamespace(
        _assembly_instances=instances,
        _bvh_nodes_pending=nodes,
        _hidden_tlas_nodes=None,
        _hidden_tlas_key=None,
        _node_texture_builds=0,
        _bvh_uploaded='resident',
        _shader_builds=3,
        _orbit_fill_cache=None,
    )


def _inst(hidden=False, transparency=1.0, visible=True):
    return SimpleNamespace(
        part=object(), hidden=hidden, transparency=transparency,
        visible=visible)


def _grid_ids(ids, pitch=3.0):
    return BVHBuilder().build(
        [(i, AABB(min=[i * pitch, 0.0, 0.0],
                  max=[i * pitch + 0.1, 0.1, 0.1]))
         for i in ids])


def _watched(n):
    """Real PartInstances on an assembly clock, already loaded."""
    from pathlib import Path
    from kenforma.assembly import Assembly, PartInstance
    assembly = Assembly(name='hide')
    instances = []
    for i in range(n):
        inst = PartInstance(
            name=f'p{i}', source_path=Path(f'p{i}.kenforma'),
            part=object(), units=None)
        assembly._bind_visibility_clock(inst)
        instances.append(inst)
    view = _view(_grid(n), instances)
    view._assembly = assembly
    return assembly, instances, view


class _EyeHost:
    """Enough of FeatureTreePanel for the eye slot to run unbound."""

    def __init__(self):
        self.visibility_changed = SimpleNamespace(
            emit=lambda *_a, **_k: None)
        self._chrome = SimpleNamespace(push=lambda *_a, **_k: None)

    def _visibility_of(self, target):
        from kenforma.ui.feature_tree import FeatureTreePanel
        return FeatureTreePanel._visibility_of(self, target)

    def _apply_visibility(self, target, visible, btn=None, *,
                          record=False, kind='visibility'):
        from kenforma.ui.feature_tree import FeatureTreePanel
        return FeatureTreePanel._apply_visibility(
            self, target, visible, btn=btn, record=record, kind=kind)

    def _eye_button_for(self, _target):
        return None


class TestHiddenLeavesAreNotEvaluated:

    def test_a_hidden_instance_contributes_zero_leaf_evals(self):
        # Pitched far enough that a query in one box is outside every
        # other box's exact band, so a neighbor cannot replace the
        # hidden leaf's eval and keep the total flat.
        full = _grid(8, pitch=3.0)
        hidden = {1, 2, 5}
        drawn = [i not in hidden for i in range(8)]
        report = build_visible_tlas(full, drawn)
        assert report.used is True
        points = [c for _i, c in _centers(full)]
        full_prof = _march(full, points)
        vis_prof = _march(report.nodes, points)
        assert hidden & set(full_prof.leaf_ids)
        assert hidden.isdisjoint(vis_prof.leaf_ids)
        assert vis_prof.leaf_evals == full_prof.leaf_evals - len(hidden)
        assert vis_prof.leaf_evals > 0

    def test_hiding_every_instance_evaluates_nothing(self):
        full = _grid(4)
        report = build_visible_tlas(full, [False] * 4)
        assert report.used is True
        assert len(report.nodes) == 1
        assert report.nodes[0].part_idx == SUBTREE_CULLED
        prof = _march(report.nodes, [[0.0, 0.0, 0.0], [1.0, 0.0, 0.0]])
        assert prof.leaf_evals == 0
        # A field of 1e9 is a march miss, so the pick shader returns
        # the miss sentinel before it asks for an id.
        assert scene_distance(
            report.nodes, lambda i, p: 0.0, [0.05, 0.05, 0.05]) >= 1e8

    def test_nothing_hidden_keeps_the_shipping_tree(self):
        full = _grid(8)
        report = build_visible_tlas(full, [True] * 8)
        assert report.used is False
        assert report.nodes == []
        plain = pack_bvh_nodes(full)
        masked = pack_bvh_nodes(full, [False] * len(full))
        assert plain.tobytes() == masked.tobytes()

    def test_node_cull_is_the_default(self):
        assert cull_mode() == 'node'


class TestHideRebuildsTheNodeTexture:

    def test_hide_and_unhide_do_not_recompile(self):
        nodes = _grid(6)
        instances = [_inst() for _ in range(6)]
        view = _view(nodes, instances)
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert view._node_texture_builds == 0
        assert view._shader_builds == 3
        assert view._hidden_tlas_nodes is None

        instances[0].hidden = True
        instances[4].transparency = 0.0
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert view._node_texture_builds == 1
        assert view._shader_builds == 3
        assert view._bvh_uploaded is None
        leaves = [n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0]
        assert set(leaves) == {1, 2, 3, 5}

        view._bvh_uploaded = 'resident'
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert view._node_texture_builds == 1

        instances[0].hidden = False
        instances[4].transparency = 1.0
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert view._node_texture_builds == 2
        assert view._hidden_tlas_nodes is None
        assert view._shader_builds == 3
        assert KenformaGLViewport.node_texture_build_count(view) == 2

    def test_nothing_hidden_does_not_copy_the_tier_list(self):
        view = _view(_grid(3), [_inst() for _ in range(3)])
        tiers = [TIER_TRACE, TIER_TRACE, TIER_TRACE]
        assert KenformaGLViewport._stamp_product_hide(view, tiers) is tiers

    def test_a_hide_stamps_skip_on_the_small_path(self):
        instances = [_inst(), _inst(hidden=True), _inst(visible=False)]
        view = _view(_grid(3), instances)
        stamped = KenformaGLViewport._stamp_product_hide(
            view, [TIER_TRACE, TIER_TRACE, TIER_TRACE])
        assert stamped[0] == TIER_TRACE
        assert stamped[1] == TIER_SKIP
        assert stamped[2] == TIER_SKIP

    def test_flat_path_keeps_an_offscreen_visible_instance(self):
        # N=3 is the flat union. Slot 0 is outside the frustum
        # (TIER_SKIP) and still visible; slot 1 is the eye button.
        # Shadow and AO march sdf_scene, so the off-screen part has
        # to stay TIER_TRACE or its shadow pops while panning.
        instances = [_inst(), _inst(hidden=True), _inst()]
        view = _view(_grid(3), instances)
        stamped = KenformaGLViewport._stamp_product_hide(
            view, [TIER_SKIP, TIER_TRACE, TIER_BRICK])
        assert stamped[0] == TIER_TRACE
        assert stamped[1] == TIER_SKIP
        assert stamped[2] == TIER_TRACE

    def test_above_the_flat_threshold_a_frustum_skip_stays(self):
        # Primary rays still skip. Shadow / AO ignore this column.
        from kenforma.ui.gl.compiler import BVH_THRESHOLD
        n = BVH_THRESHOLD + 1
        instances = [_inst() for _ in range(n)]
        instances[1].hidden = True
        view = _view(_grid(n), instances)
        incoming = [TIER_SKIP] + [TIER_TRACE] * (n - 1)
        stamped = KenformaGLViewport._stamp_product_hide(view, incoming)
        assert stamped[0] == TIER_SKIP
        assert stamped[1] == TIER_SKIP
        assert stamped[2] == TIER_TRACE

    def test_an_unchanged_generation_does_not_walk_instances(self):
        class Counting(list):
            walks = 0

            def __iter__(self):
                type(self).walks += 1
                return super().__iter__()

        Counting.walks = 0
        instances = Counting([_inst() for _ in range(4)])
        view = _view(_grid(4), instances)
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert Counting.walks == 1
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert Counting.walks == 1
        instances[0].hidden = True
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert Counting.walks == 1
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert Counting.walks == 2

    def test_a_refit_moves_a_box_the_hidden_tree_picks_up(self):
        nodes = _grid(6)
        instances = [_inst() for _ in range(6)]
        instances[0].hidden = True
        view = _view(nodes, instances)
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True

        def box(tree, idx):
            for nd in tree:
                if nd.part_idx == idx:
                    return (list(nd.bbox.min), list(nd.bbox.max))
            raise AssertionError(idx)

        before = box(view._hidden_tlas_nodes, 1)
        for nd in nodes:
            if nd.part_idx == 1:
                nd.bbox = AABB(min=[10.0, 0.0, 0.0], max=[10.2, 0.1, 0.1])
        # Same list object and the same mask. Without a generation
        # bump the cache key would still hit.
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert box(view._hidden_tlas_nodes, 1) == before
        KenformaGLViewport.note_tlas_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        after = box(view._hidden_tlas_nodes, 1)
        assert before[0][0] < 1.0
        assert after[0][0] > 5.0

    def test_a_large_empty_tier_list_stays_empty(self):
        instances = [_inst(hidden=(i == 0)) for i in range(10_000)]
        view = _view([], instances)
        empty = []
        assert KenformaGLViewport._stamp_product_hide(view, empty) is empty

    def test_stamp_reads_the_cache_on_an_unchanged_paint(self, monkeypatch):
        # The paint calls sync, then stamp. The instance walk happens
        # once when the hide lands, and not on the next paint.
        calls = {'n': 0}
        real = KenformaGLViewport._product_hide_drawn

        def counting(self):
            calls['n'] += 1
            return real(self)

        monkeypatch.setattr(
            KenformaGLViewport, '_product_hide_drawn', counting)
        instances = [_inst() for _ in range(4)]
        view = _view(_grid(4), instances)
        tiers = [TIER_TRACE] * 4
        KenformaGLViewport.sync_product_hide(view)
        KenformaGLViewport._stamp_product_hide(view, tiers)
        calls['n'] = 0
        instances[1].hidden = True
        KenformaGLViewport.note_visibility_changed(view)
        KenformaGLViewport.sync_product_hide(view)
        stamped = KenformaGLViewport._stamp_product_hide(view, tiers)
        assert calls['n'] == 1
        assert stamped[1] == TIER_SKIP
        KenformaGLViewport.sync_product_hide(view)
        KenformaGLViewport._stamp_product_hide(view, tiers)
        assert calls['n'] == 1

    def test_the_eye_button_rebuilds_the_hidden_tree(self):
        from kenforma.ui.feature_tree import FeatureTreePanel
        assembly, instances, view = _watched(4)
        KenformaGLViewport.sync_product_hide(view)
        assert view._hidden_tlas_nodes is None
        host = _EyeHost()
        FeatureTreePanel._toggle_visibility(host, instances[1], None)
        assert instances[1].visible is False
        assert KenformaGLViewport.sync_product_hide(view) is True
        leaves = [n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0]
        assert 1 not in leaves
        assert 0 in leaves

    def test_transparency_zero_rebuilds_the_hidden_tree(self):
        _assembly, instances, view = _watched(4)
        KenformaGLViewport.sync_product_hide(view)
        assert view._hidden_tlas_nodes is None
        # See-through is still drawn. It must not rebuild.
        instances[2].set_transparency(0.3)
        assert KenformaGLViewport.sync_product_hide(view) is False
        assert view._hidden_tlas_nodes is None
        instances[2].set_transparency(0)
        assert KenformaGLViewport.sync_product_hide(view) is True
        leaves = [n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0]
        assert 2 not in leaves
        assert 0 in leaves

    def test_a_hidden_flip_rebuilds_without_a_hand_bump(self):
        _assembly, instances, view = _watched(4)
        KenformaGLViewport.sync_product_hide(view)
        instances[0].hidden = True
        assert KenformaGLViewport.sync_product_hide(view) is True
        leaves = [n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0]
        assert 0 not in leaves

    def test_an_orbit_swap_rebuilds_the_hidden_tree(self):
        # Compact A is the orbit's live set. Compact B is the next
        # orbit, which brings instance 2 back. The hide on 0 stays.
        pitch = 3.0
        nodes_a = _grid_ids((0, 1), pitch)
        nodes_b = _grid_ids((0, 1, 2), pitch)
        instances = [_inst(hidden=True), _inst(), _inst(), _inst()]
        view = _view(nodes_a, instances)
        compact = SimpleNamespace(used=True, nodes=nodes_a)
        view._orbit_fill_cache = SimpleNamespace(compact=compact)
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        leaves = {n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0}
        assert leaves == {1}

        def ray(i):
            cx = i * pitch + 0.05
            return (np.array([cx, -1.0, 0.05]), np.array([0.0, 1.0, 0.0]))

        ro, rd = ray(2)
        assert pick_instance_along_ray(
            view._hidden_tlas_nodes, ro, rd) == -1
        compact.nodes = nodes_b
        assert KenformaGLViewport.sync_product_hide(view) is True
        leaves = [n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0]
        assert 2 in leaves
        assert 0 not in leaves
        assert pick_instance_along_ray(
            view._hidden_tlas_nodes, ro, rd) == 2

    def test_a_recycled_compact_list_address_still_rebuilds(self):
        # id(A) is not a gate. Once the orbit drops A, CPython may
        # hand that address to C. The sync keeps A and compares with
        # ``is``, so C cannot look like the list already built.
        import gc
        pitch = 3.0
        full = _grid_ids((0, 1, 2, 3), pitch)
        orbit_a = _grid_ids((0, 1), pitch)
        ident = id(orbit_a)
        instances = [_inst(hidden=True), _inst(), _inst(), _inst()]
        view = _view(full, instances)
        compact = SimpleNamespace(used=True, nodes=orbit_a)
        view._orbit_fill_cache = SimpleNamespace(compact=compact)
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert view._hidden_source is orbit_a
        stale = view._hidden_tlas_nodes
        compact.nodes = None
        del orbit_a
        gc.collect()
        # The held list is still that object, so its address stays taken.
        assert view._hidden_source is not None
        assert id(view._hidden_source) == ident
        recycled = None
        for _ in range(200):
            cand = _grid_ids((0, 1, 2), pitch)
            if (id(cand) == ident
                    and cand is not view._hidden_source):
                recycled = cand
                break
        if recycled is None:
            recycled = _grid_ids((0, 1, 2), pitch)
            assert recycled is not view._hidden_source
        else:
            # A is no longer held, which is the bug. C reused the
            # address and must still rebuild.
            assert recycled is not view._hidden_source
        compact.nodes = recycled
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert view._hidden_source is recycled
        assert view._hidden_tlas_nodes is not stale
        leaves = {n.part_idx for n in view._hidden_tlas_nodes
                  if n.part_idx >= 0}
        assert 2 in leaves
        assert 0 not in leaves
        ro = np.array([2 * pitch + 0.05, -1.0, 0.05])
        rd = np.array([0.0, 1.0, 0.0])
        assert pick_instance_along_ray(
            view._hidden_tlas_nodes, ro, rd) == 2


def _fastener_scene():
    """24 body parts and 6 screws sitting inside the first six.

    The screws are small next to the bodies, and they do not extend
    the root. Hiding them is the laptop's fastener case: 6 of 30.
    """
    parts = []
    idx = 0
    body = 0.04
    pitch = 0.05
    screw = 0.006
    bodies = []
    for z in range(2):
        for y in range(3):
            for x in range(4):
                origin = [x * pitch, y * pitch, z * pitch]
                box = AABB(
                    min=origin,
                    max=[origin[0] + body, origin[1] + body,
                         origin[2] + body])
                parts.append((idx, box))
                bodies.append(box)
                idx += 1
    hidden = []
    half = screw * 0.5
    for k in range(6):
        box = bodies[k]
        centre = [(box.min[a] + box.max[a]) * 0.5 for a in range(3)]
        parts.append((idx, AABB(
            min=[centre[a] - half for a in range(3)],
            max=[centre[a] + half for a in range(3)])))
        hidden.append(idx)
        idx += 1
    return BVHBuilder().build(parts), hidden


class TestHidingFastenersDoesNotRaiseTheTreeCost:

    def test_six_of_thirty_hidden_does_not_raise_cost_or_leaf_evals(self):
        # The 7992a3ba rebuild SAH'd already-padded leaf boxes and
        # padded them again. On this scene that tree's SAH cost was
        # 11.495 and this 10³ probe took 1584 leaf evals, against
        # 10.840 and 1108 with every instance drawn. The refit has
        # to stay at or under the all-visible tree on both.
        full, hidden = _fastener_scene()
        drawn = [i not in set(hidden) for i in range(30)]
        report = build_visible_tlas(full, drawn)
        assert report.used is True
        leaves = [n.part_idx for n in report.nodes if n.part_idx >= 0]
        assert set(leaves) == set(range(24))
        assert set(hidden).isdisjoint(leaves)
        full_boxes = {
            n.part_idx: (list(n.bbox.min), list(n.bbox.max))
            for n in full if n.part_idx >= 0 and n.part_idx not in hidden
        }
        hide_boxes = {
            n.part_idx: (list(n.bbox.min), list(n.bbox.max))
            for n in report.nodes if n.part_idx >= 0
        }
        assert hide_boxes == full_boxes

        full_cost = tlas_sah_cost(full)
        hide_cost = tlas_sah_cost(report.nodes)
        assert hide_cost <= full_cost

        root = full[0].bbox
        points = []
        n = 10
        for iz in range(n):
            for iy in range(n):
                for ix in range(n):
                    t = [(ix + 0.5) / n, (iy + 0.5) / n, (iz + 0.5) / n]
                    points.append([
                        root.min[a] + t[a] * (root.max[a] - root.min[a])
                        for a in range(3)
                    ])
        full_prof = _march(full, points)
        hide_prof = _march(report.nodes, points)
        assert hide_prof.leaf_evals <= full_prof.leaf_evals
        assert set(hidden).isdisjoint(hide_prof.leaf_ids)
        assert hide_prof.leaf_evals > 0


class TestFlatPathSkipsHidden:

    @staticmethod
    def _bracket():
        from pathlib import Path
        from kenforma.runner import KenformaRunner
        path = (Path(__file__).resolve().parents[1]
                / 'examples' / 'bracket.kenforma')
        result = KenformaRunner().run(str(path))
        assert result.part is not None, result.errors
        return result.part

    @staticmethod
    def _assembly(part, n, hidden_at=()):
        insts = []
        for k in range(n):
            T = np.eye(4)
            T[0, 3] = 0.3 * k
            insts.append(SimpleNamespace(
                part=part, transform=T, hidden=(k in hidden_at),
                transparency=1.0, visible=True))
        return SimpleNamespace(instances=insts, name='grid')

    def test_the_flat_union_and_the_id_walk_test_skip(self):
        from kenforma.ui.gl.compiler import GlslSdfCompiler
        part = self._bracket()
        compiler = GlslSdfCompiler()
        glsl = compiler.compile_assembly(self._assembly(part, 3))
        scene = glsl.split('int sdf_instance_id', 1)
        assert len(scene) == 2
        body, ident = scene
        for i in range(3):
            guard = f'matSkipped({i}) ? 1e9 :'
            assert guard in body
            assert guard in ident
        assert 'int _id = -1;' in ident
        # Original slot, so a later hide cannot rename instance 2 to 1.
        assert '_id = 2;' in ident
        hidden = compiler.compile_assembly(
            self._assembly(part, 3, hidden_at=(0, 2)))
        assert hidden == glsl

    def test_the_flat_reference_does_not_evaluate_a_hidden_slot(self):
        distances = [0.4, 0.1, 0.2]
        hidden = [True, False, True]
        evaluated = []

        def slot(i):
            evaluated.append(i)
            return distances[i]

        best = 1e9
        ident = -1
        for i in range(3):
            if hidden[i]:
                continue
            d = slot(i)
            if d < best:
                best, ident = d, i
        assert evaluated == [1]
        assert ident == 1
        assert 0 not in evaluated and 2 not in evaluated

        # Instance 0 hidden must not win by being the old default id.
        assert ident != 0
        all_hidden = [True, True, True]
        best = 1e9
        ident = -1
        for i in range(3):
            if all_hidden[i]:
                continue
            if distances[i] < best:
                best, ident = distances[i], i
        assert ident == -1

    def test_the_bvh_glsl_does_not_name_the_instance_count(self):
        from kenforma.ui.gl.compiler import BVH_THRESHOLD, GlslSdfCompiler
        part = self._bracket()
        n = BVH_THRESHOLD + 2
        compiler = GlslSdfCompiler()
        glsl = compiler.compile_assembly(self._assembly(part, n))
        found = re.search(r'const int _BVH_N\s+=\s+(\d+);', glsl)
        assert found is not None
        assert int(found.group(1)) != n
        assert int(found.group(1)) == len(compiler.last_bvh_nodes)


class TestPickingNeverReturnsAHiddenId:

    def test_a_ray_through_a_hidden_box_misses(self):
        nodes = _grid(4)

        def ray(i):
            cx = i * 0.2 + 0.05
            ro = np.array([cx, -1.0, 0.05])
            rd = np.array([0.0, 1.0, 0.0])
            return ro, rd

        ro, rd = ray(1)
        assert pick_instance_along_ray(nodes, ro, rd) == 1
        skip = np.zeros(4, dtype=bool)
        skip[1] = True
        assert pick_instance_along_ray(nodes, ro, rd, skipped=skip) == -1
        ro0, rd0 = ray(0)
        assert pick_instance_along_ray(nodes, ro0, rd0, skipped=skip) == 0
        skip[:] = True
        assert pick_instance_along_ray(nodes, ro, rd, skipped=skip) == -1

    def test_the_visible_tree_cannot_name_a_hidden_leaf(self):
        full = _grid(6)
        hidden = {0, 4}
        report = build_visible_tlas(full, [i not in hidden for i in range(6)])
        centers = dict(_centers(full))

        def leaf_sdf(idx, p):
            return float(np.linalg.norm(np.asarray(p) - centers[idx]))

        for i, c in centers.items():
            got = instance_id(report.nodes, leaf_sdf, c)
            assert got not in hidden
            if i not in hidden:
                assert got == i

    def test_host_pick_ors_the_hide_mask(self, monkeypatch):
        captured = {}

        def fake(nodes, ro, rd, skipped=None, boxes=None, cache=None, **_kw):
            captured['nodes'] = nodes
            captured['skipped'] = None if skipped is None else np.asarray(skipped)
            captured['cache'] = cache
            return -1

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_along_ray', fake)
        instances = [_inst(), _inst(hidden=True), _inst(), _inst()]
        nodes = _grid(4)
        view = _view(nodes, instances)
        KenformaGLViewport.sync_product_hide(view)
        view._camera = SimpleNamespace(
            target=np.zeros(3), fov=45.0,
            position=lambda: np.array([0.0, -1.0, 0.5]))
        view.devicePixelRatioF = lambda: 1.0
        view.framebuffer_size = lambda: (80, 60)
        view.height = lambda: 60
        assert KenformaGLViewport.pick_instance_host(view, 10, 10) == -1
        assert captured['cache'] is None
        assert captured['skipped'] is not None
        assert bool(captured['skipped'][1]) is True
        assert bool(captured['skipped'][0]) is False
        leaves = [n.part_idx for n in captured['nodes'] if n.part_idx >= 0]
        assert 1 not in leaves

    def _aim_host_camera(self, view, *, width=40, height=30):
        # Same look as test_host_pick_ors_the_hide_mask: instance 1
        # (x=0.2..0.3) is the nearest box on a slice of the grid.
        view._camera = SimpleNamespace(
            target=np.zeros(3), fov=45.0,
            position=lambda: np.array([0.0, -1.0, 0.5]))
        view.devicePixelRatioF = lambda: 1.0
        view.framebuffer_size = lambda: (width, height)
        view.height = lambda: height
        return width, height

    def _spy_host_pick(self, monkeypatch):
        import kenforma.gpu.orbit_select as orbit

        captured = {'caches': [], 'walks': 0, 'calls': []}
        real_along = orbit.pick_instance_along_ray
        real_walk = orbit.pick_instance_walk

        def along(nodes, ro, rd, skipped=None, boxes=None, cache=None,
                  **kwargs):
            captured['caches'].append(cache)
            captured['calls'].append((nodes, ro, rd, skipped, boxes, cache))
            return real_along(
                nodes, ro, rd, skipped=skipped, boxes=boxes,
                cache=cache, **kwargs)

        def walk(*args, **kwargs):
            captured['walks'] += 1
            return real_walk(*args, **kwargs)

        monkeypatch.setattr(orbit, 'pick_instance_along_ray', along)
        monkeypatch.setattr(orbit, 'pick_instance_walk', walk)
        return captured, real_along

    def _assert_bound_cache_drops_under_hide(
            self, view, full_nodes, hide, captured, real_along,
            *, hidden_id=1):
        width, height = self._aim_host_camera(view)
        unmasked_hidden = 0
        hits = 0
        for my in range(height):
            for mx in range(width):
                got = KenformaGLViewport.pick_instance_host(view, mx, my)
                assert got != hidden_id
                _nodes, ro, rd, skipped, _boxes, cache = captured['calls'][-1]
                assert cache is None
                want = real_along(
                    full_nodes, ro, rd, skipped=hide, cache=None)
                assert got == want
                assert skipped is not None
                assert bool(np.asarray(skipped).reshape(-1)[hidden_id])
                if real_along(full_nodes, ro, rd, cache=None) == hidden_id:
                    unmasked_hidden += 1
                if got >= 0:
                    hits += 1
        # Hide drops the orbit cache; the scan arm now walks the
        # node-list table (G25) instead of a linear slab. Identity
        # checks below also walk, so walks >= host picks.
        assert captured['walks'] >= len(captured['calls'])
        assert captured['walks'] > 0
        assert all(cache is None for cache in captured['caches'])
        assert unmasked_hidden > 0
        assert hits > 0
        return hits, unmasked_hidden

    def test_bound_live_ids_cache_never_returns_a_hidden_id(
            self, monkeypatch):
        nodes = _grid(4)
        instances = [_inst() for _ in range(4)]
        cache = HostFillCache()
        cache.bind(nodes)
        cache.skip_arr = np.zeros(4, dtype=bool)
        cache_live_pick_boxes(cache)
        assert cache.live_ids is not None
        assert 1 in np.asarray(cache.live_ids).tolist()
        instances[1].hidden = True
        view = _view(nodes, instances)
        view._orbit_fill_cache = cache
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        assert view._orbit_fill_cache is cache
        hide = KenformaGLViewport._product_hide_skip(view)
        assert hide is not None
        assert bool(hide[1]) is True
        captured, real_along = self._spy_host_pick(monkeypatch)
        self._assert_bound_cache_drops_under_hide(
            view, nodes, hide, captured, real_along)

    def test_bound_pick_table_never_returns_a_hidden_id(self, monkeypatch):
        nodes = _grid(4)
        instances = [_inst() for _ in range(4)]
        instances[1].hidden = True
        view = _view(nodes, instances)
        KenformaGLViewport.note_visibility_changed(view)
        assert KenformaGLViewport.sync_product_hide(view) is True
        host_nodes = view._hidden_tlas_nodes
        n = instance_count(host_nodes)
        assert INSTANCE_PICK_WALK_CROSSOVER_N is not None
        assert n >= int(INSTANCE_PICK_WALK_CROSSOVER_N)
        cache = HostFillCache()
        cache.bind(host_nodes)
        table = bind_pick_node_table(host_nodes, cache=cache)
        assert cache.pick_table is table
        assert cache.live_ids is None
        view._orbit_fill_cache = cache
        hide = KenformaGLViewport._product_hide_skip(view)
        assert hide is not None
        assert bool(hide[1]) is True
        captured, real_along = self._spy_host_pick(monkeypatch)
        self._assert_bound_cache_drops_under_hide(
            view, nodes, hide, captured, real_along)


class TestLeafCullHidesWithoutNegativeChildren:
    """``--bvh-cull leaf`` has no culled test. A hidden node written
    as ``part_idx == -2`` with child ``-1`` is fetched out of range
    and can hang the GPU. Leaf mode keeps the ids and the children.
    """

    def _packed(self, report):
        rows = pack_bvh_nodes(report.nodes)
        return [unpack_node(rows, i) for i in range(len(report.nodes))]

    def test_no_packed_internal_node_has_a_child_below_zero(self):
        full = _grid(8, pitch=3.0)
        previous = set_cull_mode('leaf')
        try:
            for hidden in ({3}, set(range(8))):
                drawn = [i not in hidden for i in range(8)]
                report = build_visible_tlas(full, drawn)
                assert report.used is True
                packed = self._packed(report)
                internals = [n for n in packed if n['part_idx'] < 0]
                assert internals, 'the assertion needs an internal node'
                for node in internals:
                    assert node['left'] >= 0
                    assert node['right'] >= 0
                kept = {n['part_idx'] for n in packed}
                assert hidden <= kept
                for node in packed:
                    if node['part_idx'] in hidden:
                        assert np.allclose(node['min'], node['max'])
                visible = {
                    n.part_idx: (list(n.bbox.min), list(n.bbox.max))
                    for n in full if n.part_idx >= 0 and n.part_idx not in hidden
                }
                for node in packed:
                    pid = node['part_idx']
                    if pid in visible:
                        assert np.allclose(node['min'], visible[pid][0])
                        assert np.allclose(node['max'], visible[pid][1])
        finally:
            set_cull_mode(previous)

    def test_the_cull_mode_is_in_the_product_hide_cache_key(self):
        nodes = _grid(6)
        instances = [_inst() for _ in range(6)]
        instances[1].hidden = True
        view = _view(nodes, instances)
        previous = set_cull_mode('node')
        try:
            KenformaGLViewport.note_visibility_changed(view)
            assert KenformaGLViewport.sync_product_hide(view) is True
            assert view._hidden_tlas_key[-1] == 'node'
            assert view._hidden_sync_gen[-1] == 'node'
            assert any(
                n.part_idx == SUBTREE_CULLED and n.left < 0 and n.right < 0
                for n in view._hidden_tlas_nodes)
            set_cull_mode('leaf')
            assert KenformaGLViewport.sync_product_hide(view) is True
            assert view._hidden_tlas_key[-1] == 'leaf'
            assert view._hidden_sync_gen[-1] == 'leaf'
            packed = self._packed(SimpleNamespace(nodes=view._hidden_tlas_nodes))
            internals = [n for n in packed if n['part_idx'] < 0]
            assert internals
            for node in internals:
                assert node['left'] >= 0
                assert node['right'] >= 0
            assert any(n['part_idx'] == 1 for n in packed)
            set_cull_mode('node')
            assert KenformaGLViewport.sync_product_hide(view) is True
            assert view._hidden_tlas_key[-1] == 'node'
            assert any(
                n.part_idx == SUBTREE_CULLED
                for n in view._hidden_tlas_nodes)
        finally:
            set_cull_mode(previous)
