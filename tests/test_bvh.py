"""
tests/test_bvh.py
=================
Tests for the BVH spatial acceleration structure.

Verifies:
  1. BVH builder produces correct node count
  2. SAH splits are better than naive midpoint for skewed distributions
  3. GLSL emitter produces valid traversal code
  4. BVH is used for assemblies above the threshold
  5. Small assemblies fall back to flat union
  6. BVH bbox pruning is correct (nodes skipped when bbox > current d)
"""

import pytest
import math
import numpy as np
from kenforma.bvh import (
    AABB, BVHBuilder, BVHGlslEmitter, drop_tlas_leaf, grow_tlas, refit_tlas,
)


# ── Helpers ───────────────────────────────────────────────────────────────────

def make_parts(n, spread=1.0):
    """Generate n non-overlapping parts along X axis."""
    parts = []
    for i in range(n):
        x = i * spread
        parts.append((i, AABB(min=[x, 0, 0], max=[x+0.1, 0.1, 0.1])))
    return parts


# ── AABB tests ────────────────────────────────────────────────────────────────

class TestAABB:
    def test_union(self):
        a = AABB(min=[0,0,0], max=[1,1,1])
        b = AABB(min=[2,2,2], max=[3,3,3])
        u = a.union(b)
        assert u.min == [0,0,0]
        assert u.max == [3,3,3]

    def test_surface_area(self):
        a = AABB(min=[0,0,0], max=[1,1,1])
        assert abs(a.surface_area() - 6.0) < 1e-9

    def test_center(self):
        a = AABB(min=[0,0,0], max=[2,4,6])
        assert a.center(0) == pytest.approx(1.0)
        assert a.center(1) == pytest.approx(2.0)
        assert a.center(2) == pytest.approx(3.0)

    def test_padded(self):
        a = AABB(min=[0,0,0], max=[0,0,0])  # degenerate flat
        p = a.padded(1e-4)
        assert p.min[0] < 0
        assert p.max[0] > 0

    def test_distance_squared_matches_distance_to(self):
        a = AABB(min=[0, 0, 0], max=[1, 1, 1])
        assert a.distance_squared_to([0.5, 0.5, 0.5]) == 0.0
        p = [3.0, 0.5, 0.5]
        assert a.distance_squared_to(p) == pytest.approx(
            a.distance_to(p) ** 2)


# ── BVH builder tests ─────────────────────────────────────────────────────────

class TestBVHBuilder:
    def test_single_part(self):
        parts = make_parts(1)
        nodes = BVHBuilder().build(parts)
        assert len(nodes) == 1
        assert nodes[0].part_idx == 0
        assert nodes[0].left == -1

    def test_two_parts(self):
        parts = make_parts(2)
        nodes = BVHBuilder().build(parts)
        assert len(nodes) == 3   # 2*N-1
        # Root should be internal
        assert nodes[0].left >= 0
        assert nodes[0].right >= 0

    def test_node_count(self):
        for n in [1, 2, 4, 8, 16, 32]:
            parts = make_parts(n)
            nodes = BVHBuilder().build(parts)
            assert len(nodes) == 2*n - 1, f"N={n}: expected {2*n-1}, got {len(nodes)}"

    def test_all_parts_in_leaves(self):
        parts = make_parts(10)
        nodes = BVHBuilder().build(parts)
        leaf_parts = {n.part_idx for n in nodes if n.part_idx >= 0}
        assert leaf_parts == set(range(10))

    def test_root_bbox_contains_all(self):
        parts = make_parts(5, spread=1.0)
        nodes = BVHBuilder().build(parts)
        root  = nodes[0]
        for i, (_, bbox) in enumerate(parts):
            assert root.bbox.min[0] <= bbox.min[0]
            assert root.bbox.max[0] >= bbox.max[0]

    def test_no_overlapping_indices(self):
        """Every node index referenced as left/right must be valid."""
        parts = make_parts(8)
        nodes = BVHBuilder().build(parts)
        n = len(nodes)
        for node in nodes:
            if node.left >= 0:
                assert node.left < n
            if node.right >= 0:
                assert node.right < n

    def test_empty(self):
        nodes = BVHBuilder().build([])
        assert nodes == []


def _scalar_build(parts):
    builder = BVHBuilder()
    builder._nodes = []
    builder._build_recursive(parts)
    return builder._nodes


def _tree_key(nodes):
    return [(n.left, n.right, n.part_idx,
             tuple(n.bbox.min), tuple(n.bbox.max)) for n in nodes]


class TestVectorizedSAHMatchesScalar:
    """The numpy sweep is the same split, not a cheaper heuristic.

    compile_assembly at 100k was ~30 s of this walk. Same tree means
    the same SDF / vis/q; only the clock changes.
    """

    def test_empty_and_single_still_match(self):
        assert BVHBuilder().build([]) == []
        parts = make_parts(1)
        assert _tree_key(BVHBuilder().build(parts)) == _tree_key(
            _scalar_build(parts))

    def test_across_the_vector_cutoff(self):
        for n in (2, 7, 8, 9, 16, 32, 64, 128):
            parts = make_parts(n, spread=0.35)
            assert _tree_key(BVHBuilder().build(parts)) == _tree_key(
                _scalar_build(parts)), n

    def test_a_jittered_grid_matches(self):
        rng = np.random.default_rng(0)
        parts = []
        for i in range(96):
            c = rng.normal(0.0, 2.0, 3)
            parts.append((
                i,
                AABB(min=list(c - 0.04), max=list(c + 0.04)),
            ))
        assert _tree_key(BVHBuilder().build(parts)) == _tree_key(
            _scalar_build(parts))


class TestTLASRefit:
    """Transform-only update: new leaf boxes, same topology."""

    def test_a_moved_leaf_updates_and_ancestors_union(self):
        parts = make_parts(4, spread=1.0)
        nodes = BVHBuilder().build(parts)
        topology = [(n.left, n.right, n.part_idx) for n in nodes]
        moved = AABB(min=[10.0, 0.0, 0.0], max=[10.1, 0.1, 0.1])
        refit = refit_tlas(nodes, {0: moved})
        assert [(n.left, n.right, n.part_idx) for n in refit] == topology
        assert len(refit) == len(nodes)
        leaf = next(n for n in refit if n.part_idx == 0)
        assert leaf.bbox.min[0] <= 10.0
        assert leaf.bbox.max[0] >= 10.1
        root = refit[0]
        assert root.bbox.min[0] <= leaf.bbox.min[0]
        assert root.bbox.max[0] >= leaf.bbox.max[0]
        # Original tree is not mutated — upload identity depends on it.
        old_leaf = next(n for n in nodes if n.part_idx == 0)
        assert old_leaf.bbox.max[0] < 1.0

    def test_empty_is_empty(self):
        assert refit_tlas([], {0: AABB()}) == []


class TestTLASGrowAndDrop:
    """Spawn / delete without a SAH rebuild."""

    def test_grow_adds_a_leaf_and_a_new_root(self):
        parts = make_parts(4, spread=1.0)
        nodes = BVHBuilder().build(parts)
        old_leaves = {n.part_idx for n in nodes if n.part_idx >= 0}
        added = AABB(min=[20.0, 0.0, 0.0], max=[20.1, 0.1, 0.1])
        grown = grow_tlas(nodes, 4, added)
        assert grown[0].left == 1
        leaves = {n.part_idx for n in grown if n.part_idx >= 0}
        assert leaves == old_leaves | {4}
        new_leaf = next(n for n in grown if n.part_idx == 4)
        assert new_leaf.bbox.min[0] <= 20.0
        assert grown[0].bbox.max[0] >= new_leaf.bbox.max[0]
        # Original table is not mutated.
        assert {n.part_idx for n in nodes if n.part_idx >= 0} == old_leaves

    def test_drop_removes_the_leaf_and_keeps_the_rest(self):
        parts = make_parts(5, spread=1.0)
        nodes = BVHBuilder().build(parts)
        dropped = drop_tlas_leaf(nodes, 4)
        live = []

        def _walk(i):
            n = dropped[i]
            if n.part_idx >= 0:
                live.append(n.part_idx)
                return
            if n.left >= 0:
                _walk(n.left)
            if n.right >= 0:
                _walk(n.right)

        _walk(0)
        assert sorted(live) == [0, 1, 2, 3]

    def test_drop_of_the_only_leaf_is_empty(self):
        nodes = BVHBuilder().build(make_parts(1))
        assert drop_tlas_leaf(nodes, 0) == []

    def test_grow_from_empty_is_one_leaf(self):
        box = AABB(min=[0, 0, 0], max=[0.1, 0.1, 0.1])
        grown = grow_tlas([], 0, box)
        assert len(grown) == 1
        assert grown[0].part_idx == 0


# ── GLSL emitter tests ────────────────────────────────────────────────────────

class TestBVHGlslEmitter:
    def _make_emitter(self, n_parts):
        parts = make_parts(n_parts)
        nodes = BVHBuilder().build(parts)
        bodies = ['return sdf_cylinder_z(p, 0.05, 0.1);'] * n_parts
        return BVHGlslEmitter(nodes, bodies)

    def test_preamble_has_per_part_fns(self):
        emitter = self._make_emitter(4)
        pre, _ = emitter.emit()
        for i in range(4):
            assert f'_bvh_{i}' in pre

    def test_preamble_has_dispatch(self):
        emitter = self._make_emitter(4)
        pre, _ = emitter.emit()
        assert '_bvh_dispatch' in pre

    def test_scene_has_traversal(self):
        emitter = self._make_emitter(4)
        _, scene = emitter.emit()
        assert 'sdf_scene' in scene
        assert '_stk' in scene        # stack variable
        assert '_bvhMax(' in scene    # part index, from the node texture
        # Leaves go through _bvh_leaf since R1 stage 3, which picks the
        # cached brick grid or falls through to _bvh_dispatch.
        assert '_bvh_leaf' in scene

    def test_both_traversals_evaluate_a_leaf_the_same_way(self):
        """sdf_scene decides where a surface is; sdf_instance_id decides
        whose it is. If they disagreed about whether an instance is
        cached, a click would name a part whose surface is not where it
        was drawn — so both go through one function, and this is what
        holds them there."""
        emitter = self._make_emitter(8)
        _, scene = emitter.emit()
        ident = emitter.emit_instance_id()
        assert '_bvh_leaf_or_box(_pi, _nmin.w, _bd2, p)' in scene
        assert '_bvh_leaf(_pi, p)' in ident
        assert '_bvh_dispatch(_pi' not in scene
        assert '_bvh_dispatch(_pi' not in ident

    def test_the_leaf_falls_through_to_the_analytic_trace(self):
        """With nothing cached every matGridRow is negative, so this is a
        fetch and a branch that always takes the old path. That is the
        cost of the mid tier when it is switched off, and the reason the
        indirection can be emitted unconditionally."""
        emitter = self._make_emitter(8)
        pre, _ = emitter.emit()
        assert 'float _bvh_leaf(int _id, vec3 p) {' in pre
        assert 'float _g = matGridRow(_id);' in pre
        assert 'if (_g >= 0.0) return brickFetch(int(_g), p);' in pre
        assert 'return _bvh_dispatch(_id, p);' in pre

    def test_scene_has_pruning(self):
        emitter = self._make_emitter(8)
        _, scene = emitter.emit()
        assert 'continue' in scene    # pruning skip

    def test_stack_depth_sufficient(self):
        """Stack must be at least log2(N) + some headroom."""
        for n in [4, 16, 64, 256]:
            parts = make_parts(n)
            nodes = BVHBuilder().build(parts)
            bodies = ['return 1e9;'] * n
            emitter = BVHGlslEmitter(nodes, bodies)
            pre, scene = emitter.emit()
            # Extract stack size from GLSL
            import re
            m = re.search(r'_stk\[(\d+)\]', scene)
            assert m, "stack declaration not found"
            stack_size = int(m.group(1))
            min_needed = math.ceil(math.log2(n)) + 4
            assert stack_size >= min_needed, \
                f"N={n}: stack {stack_size} < needed {min_needed}"

    def test_empty_parts(self):
        emitter = BVHGlslEmitter([], [])
        pre, scene = emitter.emit()
        assert 'sdf_scene' in scene


# ── Integration with assembly compiler ────────────────────────────────────────

class TestBVHAssemblyIntegration:
    def test_bolt_stack_uses_bvh(self):
        """bolt_stack.kenforma has 6 instances — should use BVH."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        ex = pathlib.Path(__file__).parent.parent / 'examples' / 'bolt_stack.kenforma'
        if not ex.exists():
            pytest.skip("bolt_stack.kenforma not found")
        r = KenformaRunner().run(str(ex))
        assert r.success
        assert r.assembly is not None
        glsl = GlslSdfCompiler().compile_assembly(r.assembly)
        assert '_stk' in glsl,   "BVH stack traversal not found"
        assert '_bvhMax(' in glsl, 'BVH node fetch not found'

    def test_small_assembly_flat_union(self):
        """Assemblies <= BVH_THRESHOLD use flat union (no BVH arrays)."""
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        # engine_mount has 2-3 instances — below threshold
        ex = pathlib.Path(__file__).parent.parent / 'examples' / 'engine_mount.kenforma'
        if not ex.exists():
            pytest.skip("engine_mount.kenforma not found")
        r = KenformaRunner().run(str(ex))
        if not r.success or r.assembly is None:
            pytest.skip("engine_mount did not produce an assembly")
        glsl = GlslSdfCompiler().compile_assembly(r.assembly)
        # Small assemblies should NOT have BVH arrays
        # (they use the flat sdf_union path)
        n_inst = len(r.assembly.instances)
        if n_inst <= 4:
            assert '_bpt' not in glsl, \
                f"Small assembly ({n_inst} parts) should use flat union"


class TestAssemblyHelperNamespacing:
    """Regression: per-instance _polyN helpers must not collide across parts."""

    def test_revolved_parts_no_poly_collision(self):
        # When two parts both use polylines (e.g. revolved bodies), each
        # part's compile() emits _poly0 starting at index 0. Without
        # namespacing, concatenating them produced duplicate function
        # definitions and the fragment shader failed to compile, so
        # nothing rendered.
        import os
        import sys
        import tempfile
        import re
        from kenforma.units import UnitSystem
        from kenforma.assembly import Assembly
        from kenforma.ui.gl_viewport import GlslSdfCompiler

        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            for name, h in [('cyl1', 30.0), ('cyl2', 50.0)]:
                path = os.path.join(tmp, f'{name}.kenforma')
                with open(path, 'w', encoding='utf-8') as f:
                    f.write(f"""
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(name='{name}', units=units, material=Material.steel(), registry=ColorRegistry())

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline([(0*mm, 0*mm), (15*mm, 0*mm), (15*mm, {h}*mm), (0*mm, {h}*mm)])
    return sk
part.revolve(profile, axis=part.axis.Z, angle=360*degree, name='Body')
""")

            from kenforma.units import mm
            assy = Assembly(name='collision_test', units=units, base_path=tmp)
            a = assy.insert('cyl1.kenforma', name='a')
            b = assy.insert('cyl2.kenforma', name='b')
            a.fixed()
            b.translate(50.0 * mm, 0.0 * mm, 0.0 * mm)

            glsl = GlslSdfCompiler().compile_assembly(assy)

            # All polyline function definitions must be unique
            defs = re.findall(r'^float (_poly\S+)\s*\(', glsl, re.MULTILINE)
            assert len(defs) == len(set(defs)), (
                f"Duplicate _poly function definitions: {defs}"
            )

            # No plain unnamespaced _polyN references should remain
            plain = re.findall(r'\b_poly\d+\b', glsl)
            assert not plain, (
                f"Unnamespaced _polyN references still present: {plain[:5]}"
            )

    def test_three_part_assembly_all_parts_render(self):
        # Regression: the flat-union loop in compile_assembly chained
        # `sdf_union(_fd{j-1}, _fd{j})` instead of `sdf_union(cur, _fd{j})`,
        # so for assemblies with 3+ parts, all but the last two were
        # dropped from the final scene. With 3 parts: the FIRST inserted
        # part disappeared from the rendered SDF entirely while remaining
        # in memory as an Assembly instance.
        #
        # Symptom for the user: "the first part renders fine alone, fine
        # in a 2-part assembly, but disappears (or partly disappears
        # if it shares features with later parts) when a 3rd part is
        # added." Particularly visible when parts have common feature
        # names — but the underlying bug is purely the union ordering.
        import os
        import sys
        import tempfile
        import re
        from kenforma.units import UnitSystem
        from kenforma.assembly import Assembly
        from kenforma.ui.gl_viewport import GlslSdfCompiler

        units = UnitSystem('mm', 'degree')
        with tempfile.TemporaryDirectory() as tmp:
            for name in ['a', 'b', 'c']:
                with open(os.path.join(tmp, f'{name}.kenforma'), 'w', encoding='utf-8') as f:
                    f.write(f"""
from kenforma.units import UnitSystem, mm, degree
from kenforma.part import Part, Material
from kenforma.color import ColorRegistry

units = UnitSystem('mm', 'degree')
part = Part(name='{name}', units=units, material=Material.steel(), registry=ColorRegistry())

@part.sketch(part.XZ_plane)
def profile(sk):
    sk.polyline([(0*mm, 0*mm), (10*mm, 0*mm), (10*mm, 20*mm), (0*mm, 20*mm)])
    return sk
part.revolve(profile, axis=part.axis.Z, angle=360*degree, name='Body')
""")

            from kenforma.units import mm
            assy = Assembly(name='three_parts', units=units, base_path=tmp)
            a = assy.insert('a.kenforma', name='a'); a.fixed()
            b = assy.insert('b.kenforma', name='b'); b.translate(50 * mm, 0 * mm, 0 * mm)
            c = assy.insert('c.kenforma', name='c'); c.translate(100 * mm, 0 * mm, 0 * mm)

            glsl = GlslSdfCompiler().compile_assembly(assy)

            # Extract the sdf_scene function body
            scene = re.search(
                r'float sdf_scene\(vec3 p\) \{(.*?)\}',
                glsl, re.DOTALL,
            )
            assert scene is not None, "sdf_scene not found"
            scene_body = scene.group(1)

            # All 3 sdf_part_N(p) calls must appear via _fd0/_fd1/_fd2
            for j in range(3):
                assert f'_fd{j}' in scene_body, (
                    f"_fd{j} (part {j}) missing from sdf_scene"
                )

            # The return statement must reach a value that transitively
            # depends on all three parts. Specifically, the last union
            # should not be `sdf_union(_fdN, _fdM)` where N is two-back
            # in the sequence (the original bug). Easier to assert: the
            # returned variable's expression chain must mention all _fd0,
            # _fd1, _fd2 as inputs.
            ret = re.search(r'return\s+(\w+);', scene_body)
            assert ret is not None
            ret_var = ret.group(1)

            # Walk the dependency chain of ret_var. Every variable in the
            # chain that resolves back to _fdN must cover all 3.
            deps = set()
            visited = set()
            stack = [ret_var]
            assignments = dict(re.findall(
                r'float\s+(\w+)\s*=\s*(.+?);', scene_body
            ))
            while stack:
                var = stack.pop()
                if var in visited:
                    continue
                visited.add(var)
                if var.startswith('_fd'):
                    deps.add(var)
                    continue
                if var in assignments:
                    expr = assignments[var]
                    # Pull out other vars referenced in this expression
                    refs = re.findall(r'\b(_f[ud]\d+)\b', expr)
                    for r in refs:
                        if r not in visited:
                            stack.append(r)

            assert deps == {'_fd0', '_fd1', '_fd2'}, (
                f"Final scene only depends on parts {sorted(deps)}, "
                f"expected all three (_fd0, _fd1, _fd2). The flat-union "
                f"chain is dropping parts."
            )


# ── R1 stage 1: the box-distance lower bound, and instance id from the tree ──
#
# Stage 0 measured where the assembly's frame time goes: on the starfighter,
# 87.0% of primary rays hit nothing and each still marched ~20 steps through
# the whole scene. The old traversal pruned only against the best distance
# found so far, and with an unordered stack the first node is always
# evaluated with d = 1e9 — so for a point far from everything, every box is
# at comparable range and nothing prunes. The BVH pruned least for exactly
# the rays that set the frame time.
#
# The fix rests on one property: a sphere trace needs a LOWER BOUND on the
# distance, not the distance. Everything below tests that property, because
# if it ever fails the tracer oversteps and geometry disappears.

import random

from kenforma.bvh import BVH_EXACT_K, instance_id, scene_distance


def _sphere_scene(n, seed=0, spread=2.0):
    """n leaf boxes, each holding a sphere that fits inside it.

    Returns (nodes, leaf_sdf, exact) where `exact` is the honest union
    distance and `leaf_sdf` counts its own calls, so a test can assert
    that work was skipped rather than only that the answer was right.
    """
    rng = random.Random(seed)
    spheres = {}
    parts   = []
    for i in range(n):
        c = [rng.uniform(-spread, spread) for _ in range(3)]
        r = rng.uniform(0.05, 0.25)
        spheres[i] = (c, r)
        parts.append((i, AABB(min=[c[j] - r for j in range(3)],
                              max=[c[j] + r for j in range(3)])))
    nodes = BVHBuilder().build(parts)

    calls = []

    def leaf_sdf(idx, p):
        calls.append(idx)
        c, r = spheres[idx]
        return math.dist(c, p) - r

    def exact(p):
        return min(math.dist(c, p) - r for c, r in spheres.values())

    return nodes, leaf_sdf, exact, calls


class TestTheBoxDistanceIsALowerBound:
    """The licence for skipping a leaf. If this fails, the tracer walks
    through geometry."""

    @pytest.mark.parametrize('seed', range(8))
    def test_it_never_overstates_the_distance(self, seed):
        nodes, leaf_sdf, exact, _ = _sphere_scene(12, seed=seed)
        rng = random.Random(seed + 100)
        for _ in range(200):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            assert scene_distance(nodes, leaf_sdf, p) <= exact(p) + 1e-9

    def test_a_generous_k_gives_the_exact_answer(self):
        """With every leaf evaluated exactly the traversal is just a
        pruned min, so it must agree with the union to the last bit."""
        nodes, leaf_sdf, exact, _ = _sphere_scene(16, seed=3)
        rng = random.Random(7)
        for _ in range(200):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            assert scene_distance(nodes, leaf_sdf, p,
                                  exact_k=float('inf')) == pytest.approx(
                                      exact(p), abs=1e-12)

    def test_pruning_alone_does_not_change_the_answer(self):
        """Separating the two mechanisms: the `bd > d` prune is exact and
        must stay exact, so any difference from the union is the box
        substitution and nothing else."""
        nodes, leaf_sdf, exact, calls = _sphere_scene(24, seed=5)
        rng = random.Random(11)
        for _ in range(100):
            p = [rng.uniform(-1, 1) for _ in range(3)]
            got = scene_distance(nodes, leaf_sdf, p, exact_k=float('inf'))
            assert got == pytest.approx(exact(p), abs=1e-12)

    def test_it_is_tight_near_the_surface(self):
        """The substitution must not blunt the field where it matters: at
        and inside the geometry every leaf is evaluated exactly, which is
        what keeps normals, AO and the hit point itself unaffected."""
        nodes, leaf_sdf, exact, _ = _sphere_scene(10, seed=2)
        rng = random.Random(21)
        for _ in range(200):
            # Points near the origin, where the spheres are
            p = [rng.uniform(-0.3, 0.3) for _ in range(3)]
            if exact(p) < 0.05:
                assert scene_distance(nodes, leaf_sdf, p) == pytest.approx(
                    exact(p), abs=1e-12)


class TestItActuallySkipsTheWork:
    """The point of the change. Correctness alone would be satisfied by
    evaluating everything."""

    def test_a_far_point_evaluates_no_leaf_at_all(self):
        nodes, leaf_sdf, exact, calls = _sphere_scene(16, seed=1)
        calls.clear()
        scene_distance(nodes, leaf_sdf, [40.0, 40.0, 40.0])
        assert calls == []

    def test_the_old_rule_evaluates_several_leaves_at_the_same_point(self):
        """The contrast, stated the way the measurement actually came out.

        Pruning only against the best distance so far is not useless — the
        first leaf sets a usable `d` and siblings behind it are pruned —
        but it is weak, and weakest for a sparse part, whose SDF inside
        its own box is much larger than the distance to that box. So `d`
        stays large and several siblings clear the bar. On the
        starfighter's own bounds that came to 6.85 of 13 leaves per step
        on miss rays. Here it need only be more than none."""
        nodes, leaf_sdf, exact, calls = _sphere_scene(16, seed=1)
        calls.clear()
        scene_distance(nodes, leaf_sdf, [40.0, 40.0, 40.0],
                       exact_k=float('inf'))
        assert len(calls) >= 1

    def test_a_point_on_a_part_still_evaluates_it(self):
        """Sampled on the surfaces rather than in the volume: a uniform
        sample of the bounding region essentially never lands within a
        hair of a small sphere, and a test that silently checks nothing is
        worse than no test."""
        rng = random.Random(4)
        spheres = [([rng.uniform(-2.0, 2.0) for _ in range(3)],
                    rng.uniform(0.05, 0.25)) for _ in range(16)]
        parts = [(i, AABB(min=[c[j] - r for j in range(3)],
                          max=[c[j] + r for j in range(3)]))
                 for i, (c, r) in enumerate(spheres)]
        nodes = BVHBuilder().build(parts)
        calls = []

        def leaf_sdf(idx, p):
            calls.append(idx)
            c, r = spheres[idx]
            return math.dist(c, p) - r

        for i, (c, r) in enumerate(spheres):
            p = [c[0] + r, c[1], c[2]]        # on the surface
            calls.clear()
            d = scene_distance(nodes, leaf_sdf, p)
            assert calls, f'sphere {i}: a point on the surface evaluated nothing'
            assert d <= 1e-9, f'sphere {i}: surface point read as {d}'

    def test_k_is_documented_where_it_is_defined(self):
        assert BVH_EXACT_K > 0
        from kenforma import bvh
        assert 'lower bound' in bvh.__dict__['scene_distance'].__doc__


class TestInstanceIdFromTheTree:
    """It replaces a linear scan that evaluated every part's full SDF per
    shaded pixel — O(N) beside an O(log N) sdf_scene."""

    @pytest.mark.parametrize('seed', range(6))
    def test_it_agrees_with_the_argmin(self, seed):
        nodes, leaf_sdf, _e, _c = _sphere_scene(14, seed=seed)
        spheres = {}
        # Rebuild the same scene to get an independent argmin
        rng = random.Random(seed)
        for i in range(14):
            c = [rng.uniform(-2.0, 2.0) for _ in range(3)]
            r = rng.uniform(0.05, 0.25)
            spheres[i] = (c, r)
        rng2 = random.Random(seed + 50)
        for _ in range(150):
            p = [rng2.uniform(-4, 4) for _ in range(3)]
            want = min(spheres, key=lambda i: math.dist(spheres[i][0], p)
                       - spheres[i][1])
            assert instance_id(nodes, leaf_sdf, p) == want

    def test_it_never_substitutes_a_box_distance(self):
        """Identity picks a material and names the part under the cursor,
        so a lower bound is not good enough here — the id traversal prunes
        but always evaluates the leaves it keeps."""
        import inspect
        src = inspect.getsource(instance_id)
        assert 'radius()' not in src

    def test_it_evaluates_fewer_leaves_than_the_scan_it_replaces(self):
        nodes, leaf_sdf, _e, calls = _sphere_scene(32, seed=9, spread=6.0)
        rng = random.Random(31)
        totals = []
        for _ in range(60):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            calls.clear()
            instance_id(nodes, leaf_sdf, p)
            totals.append(len(calls))
        assert sum(totals) / len(totals) < 32


class TestTheEmittedGlslCarriesTheSameRule:
    """The GLSL is a transcription of the two reference functions above.
    Nothing here can run it, so what is checked is that it says the same
    thing — a transcription that drifts is the failure mode."""

    def _emit(self, n=8):
        parts = make_parts(n)
        nodes = BVHBuilder().build(parts)
        bodies = ['return sdf_cylinder_z(p, 0.05, 0.1);'] * n
        return BVHGlslEmitter(nodes, bodies)

    def test_the_radius_array_is_emitted(self):
        pre, _ = self._emit().emit()
        assert '_bvhMin(' in pre        # radius rides in min.w

    def test_the_constant_matches_the_python_one(self):
        pre, _ = self._emit().emit()
        assert f'_BVH_K = {BVH_EXACT_K}' in pre

    def test_the_scene_substitutes_the_box_distance(self):
        pre, scene = self._emit().emit()
        assert '_bd2 > _rad * _rad * _BVH_K2' in pre
        assert '_bvh_leaf_or_box(_pi, _nmin.w, _bd2, p)' in scene

    def test_the_scene_still_prunes(self):
        _, scene = self._emit().emit()
        assert '_bd2 > d * d' in scene

    def test_the_instance_id_traversal_is_emitted(self):
        id_fn = self._emit().emit_instance_id()
        assert 'int sdf_instance_id(vec3 p)' in id_fn
        assert '_stk' in id_fn
        assert '_id = _pi' in id_fn

    def test_the_instance_id_never_substitutes_a_box_distance(self):
        id_fn = self._emit().emit_instance_id()
        assert '_brd' not in id_fn

    def test_an_empty_tree_still_answers(self):
        assert 'sdf_instance_id' in BVHGlslEmitter([], []).emit_instance_id()


class TestTheAssemblyCompilerUsesTheTree:
    """Compiler-side half of stage 1: one definition per distinct part,
    and identity from the tree rather than a linear scan.

    These describe the **instance** dispatch path — per-instance
    wrappers and a chain one branch long per instance — which stopped
    being the default on 2026-09-09 when the card measured shape
    dispatch 1.11x faster. It is still emitted and still reachable, so
    the tests stay and pin the mode they are about rather than relying
    on it being the default. The shape path's own structure is covered
    by tests/test_gpu_dispatch.py.
    """

    @pytest.fixture(autouse=True)
    def _instance_dispatch(self):
        from kenforma.ui.gl.compiler import set_dispatch
        previous = set_dispatch('instance')
        yield
        set_dispatch(previous)

    def _starfighter(self):
        from kenforma.runner import KenformaRunner
        import pathlib
        ex = (pathlib.Path(__file__).parent.parent / 'examples'
              / 'starfighter.kenforma')
        if not ex.exists():
            pytest.skip('starfighter.kenforma not found')
        r = KenformaRunner().run(str(ex))
        if not r.success or r.assembly is None:
            pytest.skip('starfighter did not build an assembly')
        return r.assembly

    def test_one_definition_per_distinct_part(self):
        """13 instances, 4 distinct shapes. Before this the compiler
        pasted a full copy of a part's GLSL per instance — the deck's
        'shader overflow', measured at 2.69x duplication."""
        import re
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        asm = self._starfighter()
        glsl = GlslSdfCompiler().compile_assembly(asm)
        defs = re.findall(r'float (sdf_partdef_\d+)\(vec3 p\)', glsl)
        assert len(defs) == len(set(defs)), 'a definition was emitted twice'
        n_inst = sum(1 for i in asm.instances if i.part is not None)
        assert len(defs) < n_inst, 'nothing was shared'
        assert len(defs) == 4

    def test_the_instances_are_deduplicated_by_compiled_text(self):
        """The starfighter's 13 instances are 13 distinct Part objects —
        identity alone shares nothing. Two Parts that compile to the same
        GLSL are the same definition."""
        asm = self._starfighter()
        parts = [i.part for i in asm.instances if i.part is not None]
        assert len({id(p) for p in parts}) == len(parts)

    def test_every_instance_still_has_its_own_wrapper(self):
        """Sharing a definition must not share a transform."""
        import re
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        asm = self._starfighter()
        glsl = GlslSdfCompiler().compile_assembly(asm)
        n_inst = sum(1 for i in asm.instances if i.part is not None)
        wrappers = re.findall(r'float (sdf_part_\d+)\(vec3 p\)', glsl)
        assert len(wrappers) == n_inst
        assert len(set(wrappers)) == n_inst

    def test_the_source_shrinks(self):
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        glsl = GlslSdfCompiler().compile_assembly(self._starfighter())
        assert len(glsl) < 25403, 'no smaller than the duplicated version'

    def test_the_helper_namespacing_follows_the_definition(self):
        """_polyN helpers are renamed per definition now, not per
        instance. Two definitions must not collide, and a shared
        definition must not be renamed twice."""
        import re
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        glsl = GlslSdfCompiler().compile_assembly(self._starfighter())
        assert '_polyPLACEHOLDER_' not in glsl
        assert not re.search(r'\b_poly\d+\b', glsl), 'an un-renamed helper'
        for name in set(re.findall(r'\b(_poly_d\d+_\d+)\b', glsl)):
            assert glsl.count(f'float {name}(') <= 1, f'{name} defined twice'

    def test_instance_id_comes_from_the_tree(self):
        """It used to evaluate every part's full SDF in a linear chain,
        per shaded pixel — O(N) beside an O(log N) sdf_scene."""
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        glsl = GlslSdfCompiler().compile_assembly(self._starfighter())
        i = glsl.index('int sdf_instance_id')
        body = glsl[i:]
        assert '_stk' in body, 'not a traversal'
        assert 'float _di0 = sdf_part_0(p);' not in body, 'still a linear scan'

    def test_a_small_assembly_keeps_the_flat_scan(self):
        """Below the BVH threshold there is no tree to read an id out of,
        and the flat chain is cheaper anyway."""
        import types
        import numpy as np
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        ex = (pathlib.Path(__file__).parent.parent / 'examples'
              / 'bracket.kenforma')
        part = KenformaRunner().run(str(ex)).part
        insts = []
        for k in range(2):
            T = np.eye(4); T[0, 3] = 0.3 * k
            insts.append(types.SimpleNamespace(part=part, transform=T))
        glsl = GlslSdfCompiler().compile_assembly(
            types.SimpleNamespace(instances=insts, name='pair'))
        assert '_bpt' not in glsl
        assert 'float _di0 = matSkipped(0) ? 1e9 : sdf_part_0(p);' in glsl

    def test_a_part_less_instance_does_not_shift_the_dispatch(self):
        """The BVH leaves carry the ORIGINAL instance index, and so does
        sdf_instance_id — which is what the material and transparency
        arrays are indexed by, since those are built over every instance.
        The per-part bodies were indexed by position in a list that
        skipped part-less instances, so one None shifted every leaf onto
        the wrong part or off the end of the dispatch chain to 1e9, and
        geometry vanished. No shipped example has a part-less instance,
        which is why it never showed."""
        import types
        import numpy as np
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        ex = (pathlib.Path(__file__).parent.parent / 'examples'
              / 'bracket.kenforma')
        part = KenformaRunner().run(str(ex)).part

        insts = [types.SimpleNamespace(part=None, transform=np.eye(4))]
        for k in range(6):
            T = np.eye(4); T[0, 3] = 0.3 * k
            insts.append(types.SimpleNamespace(part=part, transform=T))
        glsl = GlslSdfCompiler().compile_assembly(
            types.SimpleNamespace(instances=insts, name='gap'))

        assert '_bvhMax(' in glsl, 'expected the BVH path'
        # Instance 0 has no part; instances 1..6 do. Every leaf index in
        # the BVH must dispatch to the wrapper of the same number.
        import re
        for n in range(1, 7):
            assert re.search(rf'if \(_id == {n}\) return _bvh_{n}\(p\);', glsl)
            assert re.search(rf'float _bvh_{n}\(vec3 p\) \{{\s*'
                             rf'return sdf_part_{n}\(p\);', glsl)

    def test_a_hundred_instances_compile(self):
        """Stage 1's third exit criterion. Also the shape of the win: the
        part body is emitted once however many instances there are."""
        import re
        import types
        import numpy as np
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        ex = (pathlib.Path(__file__).parent.parent / 'examples'
              / 'bracket.kenforma')
        part = KenformaRunner().run(str(ex)).part

        insts = []
        for k in range(100):
            T = np.eye(4)
            T[0, 3] = 0.25 * (k % 10)
            T[1, 3] = 0.25 * (k // 10)
            insts.append(types.SimpleNamespace(part=part, transform=T))
        glsl = GlslSdfCompiler().compile_assembly(
            types.SimpleNamespace(instances=insts, name='hundred'))

        assert len(re.findall(r'float sdf_partdef_\d+\(vec3 p\)', glsl)) == 1
        assert len(re.findall(r'float sdf_part_\d+\(vec3 p\)', glsl)) == 100
        assert '_bvhMax(' in glsl and 'sdf_instance_id' in glsl

    def test_per_instance_source_cost_no_longer_depends_on_the_part(self):
        """The property a character threshold was standing in for.

        Before, each instance pasted in a full copy of its part, so the
        per-instance source cost WAS the part's complexity — 13 065 chars
        for the volute casing against 657 for the bracket. Now the body is
        emitted once and an instance costs a wrapper, two BVH nodes and a
        dispatch line, whatever it is an instance of. Measured at ~474
        bytes each. That is a constant, not a fix: it is still linear in
        instance count, and at R1's scale the instance data has to leave
        the shader source altogether. This pins the part that is done.
        """
        import types
        import numpy as np
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        root = pathlib.Path(__file__).parent.parent / 'examples'
        c = GlslSdfCompiler()

        def per_instance(part):
            def compile_n(n):
                insts = []
                for k in range(n):
                    T = np.eye(4); T[0, 3] = 0.25 * k
                    insts.append(types.SimpleNamespace(part=part,
                                                       transform=T))
                return len(c.compile_assembly(
                    types.SimpleNamespace(instances=insts, name=f'n{n}')))
            return (compile_n(50) - compile_n(25)) / 25

        simple  = KenformaRunner().run(str(root / 'bracket.kenforma')).part
        complex_ = KenformaRunner().run(str(root / 'volute_casing.kenforma')).part
        assert len(c.compile(complex_)) > 10 * len(c.compile(simple))

        a, b = per_instance(simple), per_instance(complex_)
        assert a == pytest.approx(b, rel=0.15), (
            f'per-instance cost still tracks the part: {a:.0f} vs {b:.0f}')
        assert max(a, b) < 600


class TestTheMeasuredReduction:
    """The number quoted in docs/phase-r1-renderer-design.md, pinned so it
    is reproducible rather than asserted."""

    def test_miss_rays_evaluate_fewer_leaves(self):
        from kenforma.runner import KenformaRunner
        from kenforma.ui.gl_viewport import GlslSdfCompiler
        import pathlib
        ex = (pathlib.Path(__file__).parent.parent / 'examples'
              / 'starfighter.kenforma')
        if not ex.exists():
            pytest.skip('starfighter.kenforma not found')
        asm = KenformaRunner().run(str(ex)).assembly
        if asm is None:
            pytest.skip('starfighter did not build an assembly')

        comp = GlslSdfCompiler()
        parts = []
        for i, inst in enumerate(asm.instances):
            if inst.part is None:
                continue
            t = getattr(inst, '_initial_transform', None)
            b = comp._part_world_bbox(
                inst.part, t if t is not None else inst.transform)
            parts.append((i, AABB(min=list(b.min), max=list(b.max))))
        nodes = BVHBuilder().build(parts)
        boxes = {i: bb for i, bb in parts}

        # Each part stood in for by a sphere at 30% of its box radius:
        # sparse, the way a thin wing is sparse inside its bounding box,
        # which is the case the old rule prunes worst.
        def leaf(i, p):
            bb = boxes[i]
            ctr = [(bb.min[j] + bb.max[j]) / 2 for j in range(3)]
            return math.dist(ctr, p) - 0.3 * bb.radius()

        counts = {'old': 0, 'new': 0}

        def counting(kind):
            def f(i, p):
                counts[kind] += 1
                return leaf(i, p)
            return f

        lo = [min(bb.min[j] for _i, bb in parts) for j in range(3)]
        hi = [max(bb.max[j] for _i, bb in parts) for j in range(3)]
        tgt = [(lo[j] + hi[j]) / 2 for j in range(3)]
        dist = max(hi[j] - lo[j] for j in range(3)) * 2.0
        eye = [tgt[0] + dist * 0.6, tgt[1] + dist * 0.4, tgt[2] + dist * 0.7]
        fwd = [tgt[j] - eye[j] for j in range(3)]
        n = math.dist([0, 0, 0], fwd)
        fwd = [f / n for f in fwd]

        rng = random.Random(0)
        steps = 0
        for _ in range(600):
            rd = [fwd[j] + rng.uniform(-0.45, 0.45) for j in range(3)]
            n2 = math.dist([0, 0, 0], rd)
            rd = [x / n2 for x in rd]
            t = 0.0
            for _s in range(256):
                p = [eye[j] + rd[j] * t for j in range(3)]
                d = scene_distance(nodes, counting('old'), p,
                                   exact_k=float('inf'))
                scene_distance(nodes, counting('new'), p)
                steps += 1
                if d < 5e-5 * (1 + t * 0.05) or t > 20.0:
                    break
                t += d * 0.75

        assert steps > 1000, 'the sample marched almost nothing'
        assert counts['new'] < counts['old'], 'no reduction at all'
        # This proxy said 2.34x. Counted in the shader on the real
        # geometry — `--leaves`, starfighter at 1854x1131 — it is
        # **2.06x**: 263 477 176 leaf evaluations with the bound off
        # against 127 659 524 with it on. The proxy runs 13% optimistic,
        # which is what a sphere at 30% of each box radius would do: it
        # makes leaves easier to prune than the real geometry is.
        #
        # Kept as a floor rather than retired, because it is the only
        # form of this measurement that runs without a GPU, and a loose
        # floor that always runs is worth more than a tight number that
        # needs a card. The tight number lives in
        # tests/test_gpu_leaf_histogram.py and in §7 of the design.
        assert counts['old'] / counts['new'] > 1.5


class TestTheThresholdCanBeOverriddenForMeasurement:
    """One run has to be comparable with another. Stage 1's exit was
    written as "the starfighter under 95 ms, from 140.039" — and between
    that measurement and the merge, the kernel seat's fidelity pass gave
    the starfighter an ogive, a canopy, a bell nozzle and a kinked wing,
    taking the compiled scene from 44 polygon edges to 62. The old number
    now describes different geometry, so the only honest comparison left
    is the same binary against the same model with the substitution on and
    off."""

    def setup_method(self):
        from kenforma.bvh import exact_k
        self._saved = exact_k()

    def teardown_method(self):
        from kenforma.bvh import set_exact_k
        set_exact_k(self._saved)

    def _emit(self, n=8):
        parts = make_parts(n)
        nodes = BVHBuilder().build(parts)
        return BVHGlslEmitter(nodes, ['return 1.0;'] * n).emit()[0]

    def test_the_default_is_the_shipped_constant(self):
        from kenforma.bvh import exact_k
        assert exact_k() == BVH_EXACT_K
        assert f'_BVH_K = {BVH_EXACT_K:.6f}' in self._emit()

    def test_the_setter_returns_the_previous_value(self):
        from kenforma.bvh import set_exact_k
        assert set_exact_k(7.0) == BVH_EXACT_K
        assert set_exact_k(3.0) == 7.0

    def test_the_emitter_reads_it_at_emit_time(self):
        """Captured at import instead, the override would silently do
        nothing and the A/B would compare a run against itself."""
        from kenforma.bvh import set_exact_k
        set_exact_k(1e9)
        assert '_BVH_K = 1000000000.000000' in self._emit()

    def test_a_large_k_still_emits_valid_glsl(self):
        """float('inf') formats as 'inf', which is not GLSL, and the
        shader would fail to compile on the one machine that runs it."""
        from kenforma.bvh import set_exact_k
        set_exact_k(1e30)
        line = [ln for ln in self._emit().splitlines() if '_BVH_K' in ln][0]
        assert 'inf' not in line.lower()
        assert 'nan' not in line.lower()
        float(line.split('=')[1].strip().rstrip(';'))   # parses as a number

    def test_the_shipping_path_does_not_call_the_setter(self):
        """A benchmark knob, not a tuning parameter."""
        import pathlib
        root = pathlib.Path(__file__).parent.parent
        callers = []
        for py in (root / 'kenforma').rglob('*.py'):
            if 'set_exact_k' in py.read_text(encoding='utf-8') and py.name != 'bvh.py':
                callers.append(py.name)
        assert callers == [], callers


# ── R1 stage 4: what a tier decision inside the traversal costs ──────────
#
# Two knobs, both off in every shipping path, added so the stage 4 design
# note could measure its own proposal rather than argue it
# (docs/gpu-stage4-plateau-2026-09-08.md).
#
#   set_node_prune_k   an *internal* node farther than K of its own box
#                      radii stands in as its box, and its subtree is
#                      never descended into. Inexact by design — it is an
#                      LOD — but still a lower bound, which is the
#                      property the sphere tracer needs.
#
#   set_child_order    descend into the nearer child first. Not an LOD:
#                      it cannot loosen the bound, and with the leaf
#                      substitution off it is bit-exact.

class TestTheSubtreePruneStaysALowerBound:
    """The prune replaces a whole subtree with its bounding box. That is
    allowed for the same reason the leaf rule is allowed and for no other
    reason: a box distance never overstates the distance to what the box
    contains, so the march cannot step through a surface."""

    @pytest.mark.parametrize('k', [0.5, 1.0, 2.0, 4.0, 32.0])
    def test_it_never_overstates_the_distance(self, k):
        nodes, leaf_sdf, exact, _ = _sphere_scene(16, seed=2)
        rng = random.Random(k)
        for _ in range(200):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            assert scene_distance(nodes, leaf_sdf, p,
                                  node_prune_k=k) <= exact(p) + 1e-9

    def test_it_is_never_tighter_than_the_unpruned_bound(self):
        """It can only lose information. A prune that came back with a
        larger number would mean the criterion had been read backwards."""
        nodes, leaf_sdf, _, _ = _sphere_scene(16, seed=4)
        rng = random.Random(9)
        for _ in range(300):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            base = scene_distance(nodes, leaf_sdf, p)
            assert scene_distance(nodes, leaf_sdf, p,
                                  node_prune_k=1.0) <= base + 1e-12

    def test_a_small_k_actually_prunes_something(self):
        """Otherwise every assertion above passes on a no-op — and the
        stage 4 note's first GPU A/B did look like a saving and was a
        no-op plus container drift. This is the assertion that says so."""
        nodes, leaf_sdf, _, _ = _sphere_scene(16, seed=4)
        rng = random.Random(10)
        loosened = 0
        for _ in range(300):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            if (scene_distance(nodes, leaf_sdf, p, node_prune_k=0.5)
                    < scene_distance(nodes, leaf_sdf, p) - 1e-9):
                loosened += 1
        assert loosened, "node_prune_k=0.5 changed no answer at all"

    def test_it_is_off_by_default(self):
        from kenforma.bvh import NODE_PRUNE_OFF, node_prune_k
        assert node_prune_k() == NODE_PRUNE_OFF == 0.0

    def test_a_negative_threshold_is_refused(self):
        from kenforma.bvh import set_node_prune_k
        with pytest.raises(ValueError):
            set_node_prune_k(-1.0)


class TestTheNearFirstOrderCannotLoosenTheBound:
    """The stage 4 note recommends this ahead of any impostor tier, on
    the grounds that it buys traversal without spending image. That is
    two claims, and both are asserted here rather than assumed:

    with the leaf substitution off it is bit-exact, and with the shipped
    substitution on it is never *looser* than the fixed order. The second
    is the weaker statement and the honest one — the substitution makes
    the traversal order-dependent, because a far leaf contributes a loose
    box distance if it is reached and nothing if the running best has
    already passed it. Reaching the near geometry first means more of
    those are skipped, so the answer comes back tighter, never looser.
    """

    def test_it_is_bit_exact_with_the_leaf_substitution_off(self):
        nodes, leaf_sdf, exact, _ = _sphere_scene(24, seed=3)
        rng = random.Random(5)
        for _ in range(300):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            assert scene_distance(nodes, leaf_sdf, p, exact_k=1e30,
                                  near_first=True) == pytest.approx(
                                      exact(p), abs=1e-12)

    def test_it_never_returns_a_looser_bound_than_the_shipped_order(self):
        nodes, leaf_sdf, exact, _ = _sphere_scene(24, seed=3)
        rng = random.Random(6)
        for _ in range(400):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            fixed = scene_distance(nodes, leaf_sdf, p)
            near = scene_distance(nodes, leaf_sdf, p, near_first=True)
            assert near >= fixed - 1e-12
            assert near <= exact(p) + 1e-9      # still a lower bound

    @pytest.mark.parametrize('n', [24, 64, 128])
    def test_it_reaches_fewer_leaves(self, n):
        """The reason to want it, and the assertion that fails if the
        ordering is emitted the wrong way round or never fires — the
        two failure modes that leave every correctness test above
        passing on a no-op."""
        nodes, leaf_sdf, _, calls = _sphere_scene(n, seed=3)
        rng = random.Random(6)
        points = [[rng.uniform(-6, 6) for _ in range(3)]
                  for _ in range(400)]
        calls.clear()
        for p in points:
            scene_distance(nodes, leaf_sdf, p)
        fixed = len(calls)
        calls.clear()
        for p in points:
            scene_distance(nodes, leaf_sdf, p, near_first=True)
        near = len(calls)
        assert near < fixed, (near, fixed)

    def test_it_is_on_by_default(self):
        """It was off by default until 2026-09-09 and the card settled it.

        3.409x on the starfighter and 2.848x at 100 instances, both arms
        interleaved on Andrew's RTX PRO 2000 at 1854x1131 —
        `docs/gpu-bvh-order-card-2026-09-09.md`. This assertion is the
        one that says the flip actually happened, so it is worth more
        than the ratio it records.
        """
        from kenforma.bvh import ORDER_MODES, child_order
        assert child_order() == 'near'
        assert ORDER_MODES[0] == 'near', (
            'the first mode is the shipped one, and the benchmark A/B '
            'reads it that way')


class TestTheStageFourKnobsLeaveTheShippedShaderAlone:
    """The prune emits nothing at all when off, so an A/B measures the
    rule and not a reshuffle of the source around it.

    **The child order no longer belongs to that sentence.** It was one
    of two knobs both off by default; on 2026-09-09 the card put it at
    3.41x and it became what ships, so the shipped shader now *contains*
    its comparison and `--bvh-order fixed` is the arm that removes it.
    The class keeps its name because the prune is still exactly this,
    and because renaming it would lose the thread from the stage-4 note.
    """

    def _emit(self, n=8):
        parts = make_parts(n)
        nodes = BVHBuilder().build(parts)
        bodies = ['return sdf_cylinder_z(p, 0.05, 0.1);'] * n
        return BVHGlslEmitter(nodes, bodies).emit()

    def test_the_prune_emits_nothing_when_it_is_off(self):
        pre, scene = self._emit()
        assert '_BVH_PK' not in pre and '_BVH_PK' not in scene

    def test_the_shipped_traversal_now_carries_the_near_comparison(self):
        """The other half of the flip: what ships is the ordered
        traversal, and the unordered push is what `fixed` restores."""
        from kenforma.bvh import set_child_order
        _, shipped = self._emit()
        assert '_lq' in shipped and '_rq' in shipped
        assert '_stk[_sp++] = int(_kids.x);' not in shipped

        previous = set_child_order('fixed')
        try:
            _, control = self._emit()
            assert '_lq' not in control and '_rq' not in control
            assert '_stk[_sp++] = int(_kids.x);' in control
        finally:
            set_child_order(previous)

    def test_the_prune_emits_its_criterion_when_asked(self):
        from kenforma.bvh import set_node_prune_k
        previous = set_node_prune_k(4.0)
        try:
            pre, scene = self._emit()
            assert '_BVH_PK = 4.0' in pre
            assert '_bd2 > _nmin.w * _nmin.w * _BVH_PK * _BVH_PK' in scene
        finally:
            set_node_prune_k(previous)

    def test_the_near_order_pushes_the_far_child_first(self):
        """The stack is LIFO, so the child pushed *second* is visited
        first. If the two pushes were the other way round the change
        would do the opposite of what it says and still look plausible."""
        from kenforma.bvh import set_child_order
        previous = set_child_order('near')
        try:
            _, scene = self._emit()
            # Internal nearer child: far is pushed first so near pops
            # first. A nearer leaf is applied in place and is not pushed.
            body = scene[scene.index('bool _ln'):]
            assert body.index('_stk[_sp++] = _far;') < \
                   body.index('_stk[_sp++] = _near;')
            assert '_nd2 <= d * d' in scene
            assert '_bvh_leaf_or_box(_cpi,' in scene
        finally:
            set_child_order(previous)

    def test_an_unknown_order_is_refused(self):
        from kenforma.bvh import set_child_order
        with pytest.raises(ValueError):
            set_child_order('nearest-ish')

    def test_neither_knob_is_touched_by_a_shipping_path(self):
        """The rule set_exact_k already lives under: a benchmark knob,
        not a tuning parameter. Only the benchmark may move these."""
        import pathlib
        root = pathlib.Path(__file__).parent.parent
        callers = []
        for py in (root / 'kenforma').rglob('*.py'):
            if py.name == 'bvh.py':
                continue
            text = py.read_text(encoding='utf-8')
            if 'set_node_prune_k' in text or 'set_child_order' in text:
                callers.append(py.name)
        assert callers == [], callers
