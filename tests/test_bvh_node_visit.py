"""
tests/test_bvh_node_visit.py
============================
Per-visit cost on the shipping ``near`` path.

Handoff 2026-09-09c: after ``near`` flattened the *count*, the frame is
the cost of a visit — two texel fetches plus a box distance, and
``near`` added two more box distances per internal node for the order
test. Those child boxes were fetched, compared, then fetched again when
the child came off the stack.

This file pins the cheaper visit: comparisons in squared space (a
rejected node never takes ``sqrt`` / ``length``), and the child boxes
the order already paid are reused (nearer leaf applied in place; a
child farther than ``d`` is not pushed). The answer is the same
lower bound; the image is not an LOD.
"""

from __future__ import annotations

import math
import random
import time

import pytest

from kenforma.bvh import (
    AABB,
    BVHBuilder,
    BVHGlslEmitter,
    BVH_EXACT_K,
    TraverseProfile,
    scene_distance,
    set_child_order,
)


def _legacy_scene_distance(nodes, leaf_sdf, p, exact_k=BVH_EXACT_K,
                           near_first=False):
    """The traversal that shipped before this slice. Kept here so the
    cheaper visit is compared against a real baseline, not against
    itself."""
    if not nodes:
        return 1e9
    d = 1e9
    stack = [0]
    visits = sqrts = child_extra = 0
    while stack:
        nd = nodes[stack.pop()]
        visits += 1
        sqrts += 1
        bd = nd.bbox.distance_to(p)
        if bd > d:
            continue
        if nd.part_idx >= 0:
            if bd > nd.bbox.radius() * exact_k:
                d = min(d, bd)
            else:
                d = min(d, leaf_sdf(nd.part_idx, p))
        else:
            kids = [k for k in (nd.left, nd.right) if k >= 0]
            if near_first and len(kids) == 2:
                child_extra += 2
                sqrts += 2
                kids.sort(key=lambda k: -nodes[k].bbox.distance_to(p))
            stack.extend(kids)
    return d, visits, sqrts, child_extra


def _sphere_scene(n, seed=3, spread=None):
    rng = random.Random(seed)
    if spread is None:
        spread = max(2.0, (n ** (1 / 3)) * 0.35)
    spheres = {}
    parts = []
    for i in range(n):
        c = [rng.uniform(-spread, spread) for _ in range(3)]
        r = rng.uniform(0.05, 0.12)
        spheres[i] = (c, r)
        parts.append((i, AABB(min=[c[j] - r for j in range(3)],
                              max=[c[j] + r for j in range(3)])))
    nodes = BVHBuilder().build(parts)

    def leaf_sdf(idx, p):
        c, r = spheres[idx]
        return math.dist(c, p) - r

    return nodes, leaf_sdf


class TestCheaperVisitAgreesWithTheLegacyTraversal:
    """Same bound, including the order-dependent substitution. A
    cheaper visit that loosened the field would let the march overstep."""

    @pytest.mark.parametrize('near_first', [False, True])
    @pytest.mark.parametrize('n', [24, 128, 1000])
    def test_it_matches_the_legacy_answer(self, n, near_first):
        nodes, leaf_sdf = _sphere_scene(n, seed=3)
        rng = random.Random(6)
        for _ in range(80 if n >= 1000 else 200):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            got = scene_distance(nodes, leaf_sdf, p, near_first=near_first)
            want, *_ = _legacy_scene_distance(
                nodes, leaf_sdf, p, near_first=near_first)
            assert got == pytest.approx(want, abs=1e-12)

    def test_it_is_bit_exact_with_the_leaf_substitution_off(self):
        nodes, leaf_sdf = _sphere_scene(64, seed=3)
        rng = random.Random(5)
        for _ in range(200):
            p = [rng.uniform(-6, 6) for _ in range(3)]
            got = scene_distance(nodes, leaf_sdf, p, exact_k=1e30,
                                 near_first=True)
            want, *_ = _legacy_scene_distance(
                nodes, leaf_sdf, p, exact_k=1e30, near_first=True)
            assert got == pytest.approx(want, abs=1e-12)


class TestCheaperVisitDoesLessWork:
    """The reason the slice exists. Correctness alone would pass if we
    still paid every sqrt and every child re-walk."""

    def test_a_rejected_node_does_not_take_a_square_root(self):
        """A far miss still substitutes one box (that is a sqrt) and
        then culls the rest in squared space. The claim is ``sqrts <
        visits``, which the legacy path cannot make: every visit there
        took ``length``.
        """
        nodes, leaf_sdf = _sphere_scene(16, seed=1)
        prof = TraverseProfile()
        scene_distance(nodes, leaf_sdf, [40.0, 40.0, 40.0],
                       near_first=True, profile=prof)
        assert prof.leaf_evals == 0
        assert prof.visits >= 1
        assert prof.box_sqrts < prof.visits

    def test_near_reuses_child_boxes_at_one_thousand(self):
        """1 000 leaves, shipping near. The legacy path pays two extra
        sqrts per internal visit for the order test, then pays them
        again when the child is popped. The new path queries the child
        boxes once (squared) and applies a nearer leaf in place."""
        nodes, leaf_sdf = _sphere_scene(1000, seed=3)
        rng = random.Random(6)
        points = [[rng.uniform(-6, 6) for _ in range(3)]
                  for _ in range(400)]

        legacy = dict(visits=0, sqrts=0, child_extra=0)
        t0 = time.perf_counter()
        for p in points:
            _d, v, s, c = _legacy_scene_distance(
                nodes, leaf_sdf, p, near_first=True)
            legacy['visits'] += v
            legacy['sqrts'] += s
            legacy['child_extra'] += c
        legacy_ms = (time.perf_counter() - t0) * 1000

        prof = TraverseProfile()
        t0 = time.perf_counter()
        for p in points:
            scene_distance(nodes, leaf_sdf, p, near_first=True, profile=prof)
        new_ms = (time.perf_counter() - t0) * 1000

        n = len(points)
        print(
            f'\n1k-near CPU harness, {n} queries:\n'
            f'  legacy  {legacy_ms:7.2f} ms  '
            f'visits/q={legacy["visits"]/n:.2f}  '
            f'sqrts/q={legacy["sqrts"]/n:.2f}  '
            f'child_extra/q={legacy["child_extra"]/n:.2f}\n'
            f'  cheap   {new_ms:7.2f} ms  '
            f'visits/q={prof.visits/n:.2f}  '
            f'sqrts/q={prof.box_sqrts/n:.2f}  '
            f'child_q/q={prof.child_box_queries/n:.2f}  '
            f'inlined/q={prof.inlined_leaves/n:.2f}  '
            f'early_out/q={prof.child_early_outs/n:.2f}',
            flush=True,
        )

        assert prof.visits < legacy['visits']
        assert prof.box_sqrts * 4 < legacy['sqrts']
        # The order still looks at both children; it just does not sqrt.
        # A handful of ``bd > d`` vs ``bd² > d²`` ties can disagree, so
        # this is a ratio, not a bit count.
        assert prof.child_box_queries == pytest.approx(
            legacy['child_extra'], rel=0.02)
        assert prof.inlined_leaves > 0
        assert prof.child_early_outs > 0
        # CPython wall time is dominated by the interpreter; the
        # published number is the work count. Time is reported, not
        # gated — a noisy box has flipped an 8 % gap before.

    def test_the_emitted_near_path_carries_the_cheaper_visit(self):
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
        assert 'float _bd2 = dot(_q, _q);' in scene
        assert 'if (_bd2 > d * d) continue;' in scene
        assert 'length(_q)' not in scene
        assert '_ld2' in scene and '_rd2' in scene
        assert '_farPushed' in scene
        assert '_bvh_leaf_or_box(_cpi,' in scene
        ident = BVHGlslEmitter(
            BVHBuilder().build(parts),
            ['return 1.0;'] * 8).emit_instance_id()
        assert 'dot(_q, _q) > d * d' in ident
        assert 'length(_q)' not in ident
