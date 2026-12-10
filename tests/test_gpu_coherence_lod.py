"""
tests/test_gpu_coherence_lod.py
===============================
UltraMesh-style coherence-budget LOD on the shipping ``near`` TLAS.

Not a mesh viewport. Near instances keep the same leaf set as the
shipping walk. Far visits coarsen (fewer ``vis/q`` / ``sqrts/q``).
The Δ-stream of newly selected far nodes stays inside the coherence
budget. STATUS item 33 is not this file.
"""

from __future__ import annotations

import math
import random

import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    BVHGlslEmitter,
    TraverseProfile,
    scene_distance,
    set_child_order,
)
from kenforma.gpu.coherence_lod import (
    DEFAULT_COH_BUDGET,
    DENSE_PLATE_FEATURES,
    DENSE_PLATE_HOLES,
    DENSE_PLATE_SDF_CHARS,
    CoherenceLod,
    all_leaves_selected,
    desired_selection,
    force_near_leaves,
    is_valid_cut,
    leaf_is_near,
    newly_selected,
    subtree_has_near,
)
from kenforma.gpu.tlas_walk import TlasWalkIndex


def _sphere_leaf(spheres):
    def leaf_sdf(idx, p):
        c, r = spheres[idx]
        return math.dist(c, p) - r
    return leaf_sdf


def _two_cluster(n_each=48, gap=40.0, radius=0.12, seed=3):
    """Two well-separated clusters. A query at the origin is near A
    and far from B, so the desired cut keeps A's leaves and coarsens
    B to an ancestor box."""
    rng = random.Random(seed)
    spheres = {}
    parts = []
    for cluster, cx in enumerate((0.0, gap)):
        for _ in range(n_each):
            c = [cx + rng.uniform(-0.8, 0.8),
                 rng.uniform(-0.8, 0.8),
                 rng.uniform(-0.8, 0.8)]
            i = len(parts)
            spheres[i] = (c, radius)
            parts.append((i, AABB(min=[c[j] - radius for j in range(3)],
                                  max=[c[j] + radius for j in range(3)])))
    return BVHBuilder().build(parts), _sphere_leaf(spheres), n_each


def _exact_union(leaf_sdf, n, p):
    return min(leaf_sdf(i, p) for i in range(n))


class TestTheBudgetIsGrounded:
    """The constant is a measured visit count, not a guess."""

    def test_it_is_the_scale_walk_visit_count(self):
        assert DEFAULT_COH_BUDGET == 19

    def test_the_dense_plate_numbers_are_the_503_record(self):
        """#503's CPU half. A 1-leaf tree cannot spend the budget;
        the numbers sit here so nobody invents a third figure."""
        assert DENSE_PLATE_FEATURES == 130
        assert DENSE_PLATE_HOLES == 64
        assert DENSE_PLATE_SDF_CHARS == 9157
        assert DENSE_PLATE_FEATURES == 2 + 2 * DENSE_PLATE_HOLES

    def test_a_negative_budget_is_refused(self):
        nodes, _, _ = _two_cluster(n_each=4)
        with pytest.raises(ValueError):
            CoherenceLod(nodes, budget=-1)


class TestTheWalkIndexMatchesTheScalarCut:
    """100k host fills reuse one packed index. Same cut, not a
    different policy. Budget / 4 px / grid-8 are not this class."""

    def test_desired_cut_agrees_on_both_clusters(self):
        nodes, _, _ = _two_cluster(n_each=32)
        index = TlasWalkIndex.from_nodes(nodes)
        for p in ([0.0, 0.0, 0.0], [40.0, 0.0, 0.0], [200.0, 200.0, 200.0]):
            assert desired_selection(nodes, p) == desired_selection(
                nodes, p, index=index)
            assert subtree_has_near(nodes, p) == subtree_has_near(
                nodes, p, index=index)

    def test_a_near_query_still_hits_the_same_leaves(self):
        nodes, leaf_sdf, n_each = _two_cluster()
        p = [0.0, 0.0, 0.0]
        cut = desired_selection(nodes, p, index=TlasWalkIndex.from_nodes(nodes))
        ship = TraverseProfile()
        lod = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=lod,
                       lod_cut=cut)
        assert set(ship.leaf_ids) == set(lod.leaf_ids)
        assert ship.leaf_ids
        assert all(i < n_each for i in ship.leaf_ids)

    def test_radius_squared_is_radius_squared(self):
        nodes, _, _ = _two_cluster(n_each=4)
        for nd in nodes:
            assert nd.bbox.radius_squared() == pytest.approx(
                nd.bbox.radius() ** 2, rel=1e-12, abs=1e-15)


class TestDesiredCutKeepsNearLeaves:
    def test_it_is_a_valid_partition(self):
        nodes, leaf_sdf, n_each = _two_cluster()
        p = [0.0, 0.0, 0.0]
        cut = desired_selection(nodes, p)
        assert is_valid_cut(nodes, cut)
        assert any(cut)

    def test_a_near_query_hits_the_same_leaves(self):
        """The done-when. Query sits in cluster A. Shipping ``near``
        and the desired cut must call ``leaf_sdf`` on the same ids."""
        nodes, leaf_sdf, n_each = _two_cluster()
        p = [0.0, 0.0, 0.0]
        cut = desired_selection(nodes, p)
        ship = TraverseProfile()
        lod = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=lod,
                       lod_cut=cut)
        assert set(ship.leaf_ids) == set(lod.leaf_ids)
        assert ship.leaf_evals == lod.leaf_evals
        # Those exact hits are in the near cluster, not the far one.
        assert ship.leaf_ids
        assert all(i < n_each for i in ship.leaf_ids)

    def test_all_leaves_matches_the_shipping_walk(self):
        nodes, leaf_sdf, _ = _two_cluster(n_each=16)
        p = [0.2, 0.1, -0.1]
        cut = all_leaves_selected(nodes)
        ship = TraverseProfile()
        lod = TraverseProfile()
        d0 = scene_distance(nodes, leaf_sdf, p, near_first=True,
                            profile=ship)
        d1 = scene_distance(nodes, leaf_sdf, p, near_first=True,
                            profile=lod, lod_cut=cut)
        assert d0 == pytest.approx(d1, abs=1e-12)
        assert ship.visits == lod.visits
        assert ship.leaf_evals == lod.leaf_evals
        assert lod.lod_stops == 0


class TestFarIsCheaper:
    """The other done-when. Far cluster is an ancestor box, not a
    walk of its leaves."""

    def test_far_cluster_costs_fewer_visits(self):
        """Mid-range miss: no leaf is near, so shipping still walks
        to box-substitute leaves. The desired cut is the root box.
        A query sitting in cluster A is the other test — near-first
        already culls B once a tight ``d`` exists, so that query
        cannot show a visit drop."""
        nodes, leaf_sdf, n_each = _two_cluster()
        p = [20.0, 6.0, 6.0]
        cut = desired_selection(nodes, p)
        assert cut[0] and cut.count(True) == 1
        ship = TraverseProfile()
        lod = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=lod,
                       lod_cut=cut)
        assert ship.leaf_evals == 0
        assert lod.leaf_evals == 0
        assert lod.visits < ship.visits
        assert lod.lod_stops > 0
        assert lod.visits == 1

    def test_a_far_miss_is_one_box(self):
        nodes, leaf_sdf, n_each = _two_cluster()
        p = [200.0, 200.0, 200.0]
        cut = desired_selection(nodes, p)
        assert cut[0] and cut.count(True) == 1
        lod = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=lod,
                       lod_cut=cut)
        ship = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        assert lod.visits < ship.visits
        assert lod.leaf_evals == 0
        assert lod.lod_stops == 1
        assert lod.visits == 1

    def test_the_bound_stays_one_sided(self):
        nodes, leaf_sdf, n_each = _two_cluster(n_each=24)
        rng = random.Random(11)
        n = 2 * n_each
        for _ in range(80):
            p = [rng.uniform(-8, 48) for _ in range(3)]
            cut = desired_selection(nodes, p)
            got = scene_distance(nodes, leaf_sdf, p, near_first=True,
                                 lod_cut=cut)
            assert got <= _exact_union(leaf_sdf, n, p) + 1e-9
            # Never looser than the shipping lower bound either —
            # coarsening can only lose information.
            base = scene_distance(nodes, leaf_sdf, p, near_first=True)
            assert got <= base + 1e-12


class TestDeltaStreamRespectsTheBudget:
    def test_each_step_transfers_at_most_the_budget(self):
        nodes, leaf_sdf, _ = _two_cluster(n_each=64)
        lod = CoherenceLod(nodes, budget=DEFAULT_COH_BUDGET)
        # Far-from-everything: desired is the root. Many merges.
        p = [200.0, 0.0, 0.0]
        desired = lod.desired(p)
        for _ in range(32):
            cut = lod.step(p)
            assert cut.budget_used <= DEFAULT_COH_BUDGET
            assert is_valid_cut(nodes, cut.selected)
            assert len(newly_selected(
                all_leaves_selected(nodes), cut.selected)
            ) >= 0
        assert lod.selected == desired
        assert lod.selected[0] is True
        assert lod.selected.count(True) == 1

    def test_near_leaves_are_forced_even_when_the_budget_is_zero(self):
        nodes, leaf_sdf, n_each = _two_cluster()
        # Start at the root (fully coarsened), then query near A.
        root_cut = [i == 0 for i in range(len(nodes))]
        assert is_valid_cut(nodes, root_cut)
        lod = CoherenceLod(nodes, budget=0, selected=root_cut)
        p = [0.0, 0.0, 0.0]
        cut = lod.step(p)
        assert cut.budget_used == 0
        assert cut.forced_near > 0
        ship = TraverseProfile()
        got = TraverseProfile()
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=ship)
        scene_distance(nodes, leaf_sdf, p, near_first=True, profile=got,
                       lod_cut=cut.selected)
        assert set(ship.leaf_ids) == set(got.leaf_ids)

    def test_force_near_preserves_a_valid_cut(self):
        nodes, _, _ = _two_cluster(n_each=16)
        root = [i == 0 for i in range(len(nodes))]
        p = [0.0, 0.0, 0.0]
        forced = force_near_leaves(nodes, root, p)
        assert is_valid_cut(nodes, forced)
        for i, nd in enumerate(nodes):
            if nd.part_idx >= 0 and i < 16:
                # Cluster A leaves that are near must be on the cut.
                if leaf_is_near(nd, p):
                    assert forced[i]


class TestShippingEmitIsUnchanged:
    """Off in the shader. A cut texture is a later slice."""

    def test_the_emitted_near_path_has_no_cut_test(self):
        parts = [(i, AABB(min=[i * 0.2, 0, 0],
                          max=[i * 0.2 + 0.1, 0.1, 0.1]))
                 for i in range(8)]
        previous = set_child_order('near')
        try:
            _, scene = BVHGlslEmitter(
                BVHBuilder().build(parts),
                ['return 1.0;'] * 8).emit()
        finally:
            set_child_order(previous)
        assert 'lod_cut' not in scene
        assert '_lodCut' not in scene
        assert 'coherence' not in scene
        # The cheaper-visit shipping path is still what shipped.
        assert 'float _bd2 = dot(_q, _q);' in scene
        assert '_bvh_leaf_or_box(_cpi,' in scene


class TestWrongCutLengthIsRefused:
    def test_it_names_the_lengths(self):
        nodes, leaf_sdf, _ = _two_cluster(n_each=4)
        with pytest.raises(ValueError, match='lod_cut'):
            scene_distance(nodes, leaf_sdf, [0, 0, 0],
                           lod_cut=[True])
