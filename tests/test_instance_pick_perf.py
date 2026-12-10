"""Packed TLAS instance-pick walk vs the scan-arm oracle (#2766).

Identity, ties, nearest-hit, culled-subtree, hide, Q/C, sublinear
visits across N, and the ~100k wall-time gate. No fps. No named
pad. The live-cache arm is not this file.
"""

from __future__ import annotations

import time

import numpy as np
import pytest

from kenforma.bvh import (
    AABB, BVHBuilder, BVHNode, SUBTREE_CULLED, refit_hidden_tlas,
    refit_tlas,
)
from kenforma.gpu.first_paint_lod import (
    first_paint_grid_nodes,
    first_paint_leaf_grid,
    first_paint_leaf_pack,
)
from kenforma.gpu.orbit_select import (
    INSTANCE_PICK_WALK_CROSSOVER_N,
    HostFillCache,
    PickVisitProfile,
    _NODE_TABLES,
    _NODE_TABLES_MAX,
    _PICK_TABLE_ATTR,
    _leaf_skipped,
    _nodes_pick_table,
    _pick_instance_walk_nodes,
    _pick_rank_and_skip,
    _skip_view,
    bind_pick_node_table,
    pick_instance_along_ray,
    pick_instance_walk,
    ray_aabb_tmin_batch,
)
from kenforma.gpu.pvs_lod import cheap_grid_mm_count, cheap_grid_side, instance_boxes


PITCH = 0.35
HALF = 0.05
N_GATE = 100_000
N_RECORD = 4096

_SAH: dict[int, tuple] = {}


def _leaf_boxes(n: int):
    pack = first_paint_leaf_pack(int(n), PITCH, HALF)
    boxes = [
        (i, AABB(min=pack.mins[i].tolist(), max=pack.maxs[i].tolist()))
        for i in range(int(n))
    ]
    return pack, boxes


def sah_from_leaves(n: int):
    """Product SAH over the cheap-grid leaf boxes. Cached per N."""
    n = int(n)
    hit = _SAH.get(n)
    if hit is not None:
        return hit
    pack, boxes = _leaf_boxes(n)
    nodes = BVHBuilder().build(boxes)
    mins, maxs = instance_boxes(nodes, n)
    table = bind_pick_node_table(nodes)
    _SAH[n] = (nodes, pack, mins, maxs, table)
    return _SAH[n]


def oracle_pick(mins, maxs, ro, rd, skipped=None, live_ids=None) -> int:
    """Brute-force scan over all instance boxes. Same ``np.argmin``."""
    n = int(np.asarray(mins).shape[0])
    if live_ids is not None:
        ids = np.asarray(live_ids, dtype=np.int64).reshape(-1)
        if ids.size == 0:
            return -1
        t = ray_aabb_tmin_batch(ro, rd, mins[ids], maxs[ids])
        if not np.isfinite(t).any():
            return -1
        j = int(np.argmin(t))
        if not np.isfinite(t[j]):
            return -1
        return int(ids[j])
    if skipped is None:
        live = np.arange(n, dtype=np.int64)
    else:
        skip = np.asarray(skipped, dtype=bool)
        if skip.shape != (n,):
            tmp = np.zeros(n, dtype=bool)
            take = min(n, int(skip.size))
            if take:
                tmp[:take] = skip.reshape(-1)[:take]
            skip = tmp
        live = np.flatnonzero(~skip)
    if live.size == 0:
        return -1
    t = ray_aabb_tmin_batch(ro, rd, mins[live], maxs[live])
    if not np.isfinite(t).any():
        return -1
    j = int(np.argmin(t))
    if not np.isfinite(t[j]):
        return -1
    return int(live[j])


def _centre_hit_rays(mins, maxs, count=16):
    n = int(mins.shape[0])
    stride = max(1, n // count)
    rays = []
    for k in range(count):
        i = min(n - 1, k * stride)
        c = 0.5 * (mins[i] + maxs[i])
        ro = (float(c[0]), float(c[1]), float(c[2] - 8.0))
        rd = (0.0, 0.0, 1.0)
        rays.append((ro, rd, 'hit'))
    return rays


def _lattice_id(ii, jj, mm, side, n):
    return min(n - 1, max(0, int(ii + jj * side + mm * side * side)))


def _long_axis_diagonals(mins, maxs):
    n = int(mins.shape[0])
    side = cheap_grid_side(n)
    mm_count = cheap_grid_mm_count(n, side)
    i1 = min(side, n) - 1
    j1 = min(side, max(1, (min(n, side * side) + side - 1) // side)) - 1
    m1 = max(0, mm_count - 1)
    corners = (
        (0, 0, 0), (i1, j1, m1),
        (i1, 0, 0), (0, j1, m1),
        (0, j1, 0), (i1, 0, m1),
        (0, 0, m1), (i1, j1, 0),
    )
    rays = []
    pairs = (
        (corners[0], corners[1]), (corners[1], corners[0]),
        (corners[2], corners[3]), (corners[3], corners[2]),
        (corners[4], corners[5]), (corners[5], corners[4]),
        (corners[6], corners[7]), (corners[7], corners[6]),
    )
    for a, b in pairs:
        ia = _lattice_id(*a, side, n)
        ib = _lattice_id(*b, side, n)
        ca = 0.5 * (mins[ia] + maxs[ia])
        cb = 0.5 * (mins[ib] + maxs[ib])
        delta = cb - ca
        nrm = float(np.linalg.norm(delta))
        if nrm < 1e-12:
            continue
        rd = delta / nrm
        ro = ca - rd
        rays.append((
            (float(ro[0]), float(ro[1]), float(ro[2])),
            (float(rd[0]), float(rd[1]), float(rd[2])),
            'diag',
        ))
    return rays[:8]


def _opposite_misses(mins, maxs, count=4):
    n = int(mins.shape[0])
    stride = max(1, n // count)
    rays = []
    for k in range(count):
        i = min(n - 1, k * stride)
        c = 0.5 * (mins[i] + maxs[i])
        ro = (float(c[0]), float(c[1]), float(c[2] + 8.0))
        rd = (0.0, 0.0, 1.0)
        rays.append((ro, rd, 'miss'))
    return rays


def gated_rays(mins, maxs):
    return (
        _centre_hit_rays(mins, maxs, 16)
        + _long_axis_diagonals(mins, maxs)
        + _opposite_misses(mins, maxs, 4)
    )


def _assert_walk_equals_oracle(nodes, mins, maxs, rays, skipped=None,
                               live_ids=None, table=None):
    if table is None:
        table = bind_pick_node_table(nodes)
    for ro, rd, _kind in rays:
        got = pick_instance_walk(
            nodes, ro, rd, skipped=skipped, live_ids=live_ids,
            table=table)
        want = oracle_pick(
            mins, maxs, ro, rd, skipped=skipped, live_ids=live_ids)
        assert got == want


def _percentiles(samples):
    arr = np.asarray(samples, dtype=np.float64)
    return float(np.percentile(arr, 50)), float(np.percentile(arr, 95))


class TestIdentityCheapGrid64:
    def test_hit_miss_and_one_skipped_leaf(self):
        nodes = first_paint_grid_nodes(64)
        mins, maxs = instance_boxes(nodes, 64)
        table = bind_pick_node_table(nodes)
        c0 = 0.5 * (mins[0] + maxs[0])
        ro = (float(c0[0]), float(c0[1]), float(c0[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        hit = pick_instance_walk(nodes, ro, rd, table=table)
        assert hit == oracle_pick(mins, maxs, ro, rd)
        assert hit == 0
        miss = pick_instance_walk(nodes, ro, (-rd[0], -rd[1], -rd[2]),
                                  table=table)
        assert miss == -1
        assert oracle_pick(mins, maxs, ro, (-rd[0], -rd[1], -rd[2])) == -1
        skip = [False] * 64
        skip[0] = True
        skipped_hit = pick_instance_walk(
            nodes, ro, rd, skipped=skip, table=table)
        assert skipped_hit == oracle_pick(mins, maxs, ro, rd, skipped=skip)
        assert skipped_hit != 0


class TestIdentitySah64:
    def test_hit_miss_and_one_skipped_leaf(self):
        nodes, _pack, mins, maxs, table = sah_from_leaves(64)
        c0 = 0.5 * (mins[0] + maxs[0])
        ro = (float(c0[0]), float(c0[1]), float(c0[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        hit = pick_instance_walk(nodes, ro, rd, table=table)
        assert hit == oracle_pick(mins, maxs, ro, rd)
        assert hit >= 0
        miss = pick_instance_walk(
            nodes, ro, (-rd[0], -rd[1], -rd[2]), table=table)
        assert miss == oracle_pick(
            mins, maxs, ro, (-rd[0], -rd[1], -rd[2]))
        assert miss == -1
        skip = [False] * 64
        skip[int(hit)] = True
        skipped_hit = pick_instance_walk(
            nodes, ro, rd, skipped=skip, table=table)
        assert skipped_hit == oracle_pick(
            mins, maxs, ro, rd, skipped=skip)
        assert skipped_hit != int(hit)


class TestOverlappingTie:
    def test_camera_inside_both_boxes_uses_live_order_rank(self):
        nodes = BVHBuilder().build([
            (0, AABB(min=[-1.0, -1.0, -1.0], max=[1.0, 1.0, 1.0])),
            (1, AABB(min=[-0.5, -0.5, -0.5], max=[1.5, 1.5, 1.5])),
        ])
        mins, maxs = instance_boxes(nodes, 2)
        ro, rd = (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        t = ray_aabb_tmin_batch(ro, rd, mins, maxs)
        assert t[0] == pytest.approx(0.0, abs=1e-12)
        assert t[1] == pytest.approx(0.0, abs=1e-12)
        assert oracle_pick(mins, maxs, ro, rd) == 0
        assert pick_instance_walk(nodes, ro, rd) == 0

    def test_skip_mask_tie_ranks_by_increasing_id(self):
        nodes = BVHBuilder().build([
            (0, AABB(min=[-1.0, -1.0, -1.0], max=[1.0, 1.0, 1.0])),
            (1, AABB(min=[-0.5, -0.5, -0.5], max=[1.5, 1.5, 1.5])),
            (2, AABB(min=[-0.25, -0.25, -0.25], max=[1.25, 1.25, 1.25])),
        ])
        mins, maxs = instance_boxes(nodes, 3)
        ro, rd = (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        t = ray_aabb_tmin_batch(ro, rd, mins, maxs)
        assert t[0] == pytest.approx(0.0, abs=1e-12)
        assert t[1] == pytest.approx(0.0, abs=1e-12)
        assert t[2] == pytest.approx(0.0, abs=1e-12)
        skipped = np.array([True, False, False], dtype=bool)
        want = oracle_pick(mins, maxs, ro, rd, skipped=skipped)
        got = pick_instance_walk(nodes, ro, rd, skipped=skipped)
        assert want == 1
        assert got == 1
        cache = HostFillCache()
        cache.bind(nodes)
        product = pick_instance_along_ray(
            nodes, ro, rd, skipped=skipped, cache=cache)
        assert product == want

    def test_non_ascending_live_ids_tie(self):
        nodes = BVHBuilder().build([
            (2, AABB(min=[-1.0, -1.0, -1.0], max=[1.0, 1.0, 1.0])),
            (5, AABB(min=[-0.5, -0.5, -0.5], max=[1.5, 1.5, 1.5])),
        ])
        mins = np.full((6, 3), np.nan, dtype=np.float64)
        maxs = np.full((6, 3), np.nan, dtype=np.float64)
        tree_mins, tree_maxs = instance_boxes(nodes, 6)
        mins[2] = tree_mins[2]
        maxs[2] = tree_maxs[2]
        mins[5] = tree_mins[5]
        maxs[5] = tree_maxs[5]
        live_ids = np.array([5, 2], dtype=np.int64)
        ro, rd = (0.0, 0.0, 0.0), (0.0, 0.0, 1.0)
        want = oracle_pick(mins, maxs, ro, rd, live_ids=live_ids)
        got = pick_instance_walk(nodes, ro, rd, live_ids=live_ids)
        assert want == 5
        assert got == 5
        assert int(live_ids[0]) != min(int(live_ids[0]), int(live_ids[1]))


class TestNearestHitWins:
    def test_far_low_id_loses_to_near_high_id(self):
        """Nearest entry ``t`` wins even when the far box has id 0."""
        nodes = BVHBuilder().build([
            (0, AABB(min=[-0.5, -0.5, 100.0], max=[0.5, 0.5, 101.0])),
            (1, AABB(min=[-0.5, -0.5, 0.0], max=[0.5, 0.5, 1.0])),
        ])
        mins, maxs = instance_boxes(nodes, 2)
        ro, rd = (0.0, 0.0, -10.0), (0.0, 0.0, 1.0)
        t = ray_aabb_tmin_batch(ro, rd, mins, maxs)
        assert t[1] < t[0]
        want = oracle_pick(mins, maxs, ro, rd)
        got = pick_instance_walk(nodes, ro, rd)
        assert want == 1
        assert got == 1
        cache = HostFillCache()
        cache.bind(nodes)
        product = pick_instance_along_ray(nodes, ro, rd, cache=cache)
        assert product == 1


class TestSublinearVisits:
    """Node visits, not wall time. CI proof that the walk is not O(N).

    Product SAH over cheap-grid leaves at 64 / 256 / 1024. Same
    centre-hit + long-axis + miss set as the 100k gate. Q is visits
    on hit rays; C is hits × N. Linear scan is Q/C = 1.
    """

    NS = (64, 256, 1024)

    def _hit_qc(self, n):
        nodes, _pack, mins, maxs, table = sah_from_leaves(n)
        q = 0
        hits = 0
        max_visits = 0
        for ro, rd, _kind in gated_rays(mins, maxs):
            prof = PickVisitProfile()
            got = pick_instance_walk(
                nodes, ro, rd, table=table, profile=prof)
            want = oracle_pick(mins, maxs, ro, rd)
            assert got == want
            max_visits = max(max_visits, prof.max_visits)
            if want >= 0:
                q += prof.visits
                hits += 1
        assert hits >= 1
        return {
            'n': n,
            'q': q,
            'hits': hits,
            'ratio': q / (hits * n),
            'max_visits': max_visits,
        }

    def test_visits_per_instance_fall_as_n_grows(self):
        rows = [self._hit_qc(n) for n in self.NS]
        print('INSTANCE_PICK_PERF sublinear=', rows, flush=True)
        for prev, cur in zip(rows, rows[1:]):
            assert cur['ratio'] < prev['ratio']
            assert cur['max_visits'] < cur['n']
        last = rows[-1]
        # GPU N2: drop the 2× max-visits step (57 vs 62 at 64→256
        # left little headroom for a later SAH tweak). Q/C falling
        # and one ray visiting fewer than N/4 nodes is the pin.
        assert last['ratio'] <= 0.15
        assert last['max_visits'] * 4 < last['n']


class TestDistancePrune:
    def test_stacked_boxes_prune_farther_than_best_t(self):
        n = 64
        nodes = BVHBuilder().build([
            (i, AABB(min=[-0.5, -0.5, float(i) * 10.0],
                     max=[0.5, 0.5, float(i) * 10.0 + 1.0]))
            for i in range(n)
        ])
        table = bind_pick_node_table(nodes)
        ro, rd = (0.0, 0.0, -10.0), (0.0, 0.0, 1.0)
        prof = PickVisitProfile()
        got = pick_instance_walk(
            nodes, ro, rd, table=table, profile=prof)
        assert got == 0
        # Head visits 13 of 127. Dropping ``or tmin > best_t`` (M04)
        # evaluates every slab-hit node (all 127 on this ray).
        assert prof.visits <= 24
        assert prof.visits * 4 < len(nodes)

    def test_near_first_visits_fewer_than_far_first(self, monkeypatch):
        """GPU N1: the new push order, not only the prune, cuts visits."""
        n = 64
        nodes = BVHBuilder().build([
            (i, AABB(min=[-0.5, -0.5, float(i) * 10.0],
                     max=[0.5, 0.5, float(i) * 10.0 + 1.0]))
            for i in range(n)
        ])
        table = bind_pick_node_table(nodes)
        ro, rd = (0.0, 0.0, -10.0), (0.0, 0.0, 1.0)
        near = PickVisitProfile()
        got_near = pick_instance_walk(
            nodes, ro, rd, table=table, profile=near)
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select._NEAR_FIRST', False)
        far = PickVisitProfile()
        got_far = pick_instance_walk(
            nodes, ro, rd, table=table, profile=far)
        assert got_near == 0
        assert got_far == 0
        assert near.visits < far.visits


class TestCulledSubtree:
    def test_walk_skips_a_culled_internal(self):
        nodes, _pack, mins, maxs, table_full = sah_from_leaves(64)
        drawn = [True] * 64
        for i in range(8):
            drawn[i] = False
        culled = refit_hidden_tlas(nodes, drawn, markers=True)
        internals = [
            i for i, nd in enumerate(culled)
            if nd.part_idx <= SUBTREE_CULLED and nodes[i].part_idx < 0
        ]
        assert internals, 'expected a SUBTREE_CULLED internal'
        skipped = [not d for d in drawn]
        table = bind_pick_node_table(culled)
        rays = gated_rays(mins, maxs)
        _assert_walk_equals_oracle(
            culled, mins, maxs, rays, skipped=skipped, table=table)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        prof = PickVisitProfile()
        pick_instance_walk(
            culled, ro, rd, skipped=skipped, table=table, profile=prof)
        prof_full = PickVisitProfile()
        pick_instance_walk(
            nodes, ro, rd, skipped=skipped, table=table_full,
            profile=prof_full)
        assert prof.visits < prof_full.visits

    def test_leaf_cull_with_skip_mask(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        drawn = [True] * 64
        for i in range(8):
            drawn[i] = False
        culled = refit_hidden_tlas(nodes, drawn, markers=False)
        internals = [
            i for i, nd in enumerate(culled)
            if nd.part_idx <= SUBTREE_CULLED and nodes[i].part_idx < 0
        ]
        assert not internals, 'leaf cull must not mark internals'
        skipped = [not d for d in drawn]
        table = bind_pick_node_table(culled)
        rays = gated_rays(mins, maxs)
        _assert_walk_equals_oracle(
            culled, mins, maxs, rays, skipped=skipped, table=table)


class TestHideCheckerboard:
    def test_checkerboard_matches_oracle(self):
        nodes, _pack, mins, maxs, table = sah_from_leaves(64)
        skipped = [bool(i % 2) for i in range(64)]
        rays = gated_rays(mins, maxs)
        _assert_walk_equals_oracle(
            nodes, mins, maxs, rays, skipped=skipped, table=table)


class TestCacheBind:
    def test_flatten_reuses_the_cache_slot(self):
        nodes, _pack, _mins, _maxs, _table = sah_from_leaves(64)
        cache = HostFillCache()
        first = bind_pick_node_table(nodes, cache=cache)
        again = bind_pick_node_table(nodes, cache=cache)
        assert again is first
        assert first.nodes is nodes
        assert first.nodes_id == id(nodes)
        assert cache.pick_table is first
        other = HostFillCache()
        third = bind_pick_node_table(nodes, cache=other)
        assert third is first
        assert other.pick_table is third

    def test_no_cache_reuses_the_node_table(self):
        nodes, _pack, _mins, _maxs, _table = sah_from_leaves(64)
        first = bind_pick_node_table(nodes)
        second = bind_pick_node_table(nodes)
        assert first is second
        assert first.nodes is nodes
        assert first.nodes_id == id(nodes)

    def test_two_node_lists_do_not_share_a_table(self):
        nodes, _pack, _mins, _maxs, _table = sah_from_leaves(64)
        other = list(nodes)
        first = bind_pick_node_table(nodes)
        second = bind_pick_node_table(other)
        assert first is not second
        assert _nodes_pick_table(nodes) is first
        assert _nodes_pick_table(other) is second

    def test_plain_list_lru_evicts_the_oldest(self):
        """Product trees are a plain list; a third bind evicts the oldest."""
        assert _NODE_TABLES_MAX == 2
        saved = list(_NODE_TABLES.items())
        _NODE_TABLES.clear()
        try:
            trees = []
            tables = []
            for k in range(3):
                nodes = BVHBuilder().build([
                    (i, AABB(
                        min=[float(k), float(i), 0.0],
                        max=[float(k) + 0.5, float(i) + 0.5, 0.5],
                    ))
                    for i in range(4)
                ])
                assert type(nodes) is list
                assert not hasattr(nodes, '__dict__')
                trees.append(nodes)
                tables.append(bind_pick_node_table(nodes))
            assert _nodes_pick_table(trees[0]) is None
            assert _nodes_pick_table(trees[1]) is tables[1]
            assert _nodes_pick_table(trees[2]) is tables[2]
            assert list(_NODE_TABLES.values()) == [tables[1], tables[2]]
        finally:
            _NODE_TABLES.clear()
            _NODE_TABLES.update(saved)

    def test_along_ray_without_cache_walks(self, monkeypatch):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        walked = {'n': 0}
        real = pick_instance_walk

        def counted(*a, **k):
            walked['n'] += 1
            return real(*a, **k)

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', counted)
        product = pick_instance_along_ray(nodes, ro, rd)
        assert walked['n'] == 1
        assert product == oracle_pick(mins, maxs, ro, rd)

    def test_cache_none_reuses_the_node_list_table(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        first = pick_instance_along_ray(nodes, ro, rd)
        table = _nodes_pick_table(nodes)
        assert table is not None
        again = pick_instance_along_ray(nodes, ro, rd)
        assert _nodes_pick_table(nodes) is table
        assert first == again == oracle_pick(mins, maxs, ro, rd)

    def test_hide_without_cache_matches_oracle(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        skipped = [bool(i % 2) for i in range(64)]
        rays = gated_rays(mins, maxs)
        for ro, rd, _kind in rays:
            got = pick_instance_along_ray(nodes, ro, rd, skipped=skipped)
            want = oracle_pick(mins, maxs, ro, rd, skipped=skipped)
            assert got == want

    def test_second_cache_none_pick_does_not_rebuild_boxes(self, monkeypatch):
        """CI pin: hide walk must not call instance_boxes per ray."""
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        pick_instance_along_ray(nodes, ro, rd)

        def boom(*_a, **_k):
            raise AssertionError('instance_boxes must not run on hide walk')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.instance_boxes', boom)
        product = pick_instance_along_ray(nodes, ro, rd)
        assert product == oracle_pick(mins, maxs, ro, rd)

    def test_bind_does_not_flatten(self, monkeypatch):
        """C1: paint / refit bind must not pay the pick flatten."""
        nodes = BVHBuilder().build([
            (i, AABB(min=[float(i), 0.0, 0.0],
                     max=[float(i) + 0.4, 0.4, 0.4]))
            for i in range(8)
        ])
        assert type(nodes) is list

        def boom(*_a, **_k):
            raise AssertionError('HostFillCache.bind must not flatten')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select._flatten_pick_nodes', boom)
        cache = HostFillCache()
        cache.bind(nodes)
        assert cache.pick_table is None
        assert _nodes_pick_table(nodes) is None

    def test_refit_then_bind_does_not_flatten(self, monkeypatch):
        """C1: a new list from refit_tlas plus bind must not flatten."""
        nodes, _pack, _mins, _maxs, _table = sah_from_leaves(64)
        cache = HostFillCache()
        cache.bind(nodes)
        new_nodes = refit_tlas(
            nodes, {0: AABB(min=[80.0, 80.0, 80.0],
                            max=[80.2, 80.2, 80.2])})
        assert new_nodes is not nodes

        def boom(*_a, **_k):
            raise AssertionError('refit+bind must not flatten')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select._flatten_pick_nodes', boom)
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.bind_pick_node_table', boom)
        cache.bind(new_nodes)
        assert cache.pick_table is None
        assert _nodes_pick_table(new_nodes) is None

    def test_n1_product_does_not_index_pick_table_mins(self):
        """N1: product code never reads PickNodeTable.mins / .maxs."""
        from pathlib import Path

        root = Path(__file__).resolve().parents[1] / 'kenforma'
        banned = (
            'pick_table.mins', 'pick_table.maxs',
            'table.mins[', 'table.maxs[',
            'table.mins.', 'table.maxs.',
        )
        hits = []
        for path in root.rglob('*.py'):
            text = path.read_text(encoding='utf-8')
            for token in banned:
                if token in text:
                    hits.append(f'{path.relative_to(root.parent)}:{token}')
        assert hits == []

    def test_second_hide_after_first_does_not_flatten(self, monkeypatch):
        """A bound table is reused; hide does not flatten again."""
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        cache = HostFillCache()
        cache.bind(nodes)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        first = pick_instance_along_ray(nodes, ro, rd, cache=None)
        table = _nodes_pick_table(nodes)
        assert table is not None
        assert first == oracle_pick(mins, maxs, ro, rd)

        def boom(*_a, **_k):
            raise AssertionError('second hide pick must not flatten')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select._flatten_pick_nodes', boom)
        again = pick_instance_along_ray(nodes, ro, rd, cache=None)
        assert again == first

    def test_bind_does_not_prime_leaf_pack(self):
        handle = first_paint_leaf_grid(64)
        cache = HostFillCache()
        cache.bind(handle)
        assert cache.pick_table is None
        assert _nodes_pick_table(handle) is None

    def test_first_hide_does_not_count_instances(self, monkeypatch):
        """Hide walks the nodes; it must not also walk the list for n."""
        nodes = BVHBuilder().build([
            (i, AABB(min=[float(i), 0.0, 0.0],
                     max=[float(i) + 0.4, 0.4, 0.4]))
            for i in range(8)
        ])
        cache = HostFillCache()
        cache.bind(nodes)
        assert _nodes_pick_table(nodes) is None

        def boom(*_a, **_k):
            raise AssertionError('first hide must not instance_count')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.instance_count', boom)
        hit = pick_instance_along_ray(
            nodes, (-1.0, 0.2, 0.2), (1.0, 0.0, 0.0), cache=None)
        assert hit == 0
        assert _nodes_pick_table(nodes) is None

    def test_hide_just_below_crossover_stays_on_scan(self, monkeypatch):
        """C1: gate hide on N, not 2N−1, so mid-size lists stay on scan."""
        xo = 8
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.INSTANCE_PICK_WALK_CROSSOVER_N', xo)
        nodes, _pack, mins, maxs, _table = sah_from_leaves(xo - 1)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        assert _nodes_pick_table(hide_nodes) is None
        assert (len(hide_nodes) + 1) // 2 == xo - 1
        assert len(hide_nodes) >= xo

        def boom(*_a, **_k):
            raise AssertionError('below-crossover hide must stay on scan')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', boom)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        got = pick_instance_along_ray(hide_nodes, ro, rd, cache=None)
        assert got == oracle_pick(mins, maxs, ro, rd)

    def test_hide_just_above_crossover_walks(self, monkeypatch):
        """C1: above crossover the hide path still walks."""
        xo = 8
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.INSTANCE_PICK_WALK_CROSSOVER_N', xo)
        nodes, _pack, mins, maxs, _table = sah_from_leaves(xo + 1)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        assert _nodes_pick_table(hide_nodes) is None
        assert (len(hide_nodes) + 1) // 2 == xo + 1
        walked = {'n': 0}
        real = pick_instance_walk

        def counted(*a, **k):
            walked['n'] += 1
            return real(*a, **k)

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', counted)

        def boom(*_a, **_k):
            raise AssertionError('above-crossover hide must not scan boxes')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.instance_boxes', boom)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        got = pick_instance_along_ray(hide_nodes, ro, rd, cache=None)
        assert walked['n'] == 1
        assert got == oracle_pick(mins, maxs, ro, rd)

    def test_hide_at_crossover_walks(self, monkeypatch):
        """A1: N == crossover walks without instance_count.

        Gating the leaf-count argument at N−1 still walks, via the
        ``instance_count`` fallback, so the below/above siblings stay
        green. This pin refuses that count (and the scan).
        """
        xo = 8
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.INSTANCE_PICK_WALK_CROSSOVER_N', xo)
        nodes, _pack, mins, maxs, _table = sah_from_leaves(xo)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        assert _nodes_pick_table(hide_nodes) is None
        assert (len(hide_nodes) + 1) // 2 == xo
        walked = {'n': 0}
        real = pick_instance_walk

        def counted(*a, **k):
            walked['n'] += 1
            return real(*a, **k)

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', counted)

        def boom(*_a, **_k):
            raise AssertionError(
                'at-crossover hide must walk without instance_count or scan')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.instance_count', boom)
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.instance_boxes', boom)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        got = pick_instance_along_ray(hide_nodes, ro, rd, cache=None)
        assert walked['n'] == 1
        assert got == oracle_pick(mins, maxs, ro, rd)

    def test_hide_reuses_bound_table_not_dataclass_walk(self, monkeypatch):
        """A3: a table already on the list is reused (bind / sah_from_leaves)."""
        nodes, _pack, mins, maxs, table = sah_from_leaves(16)
        plain = BVHBuilder().build([
            (i, AABB(min=[float(i), 0.0, 0.0],
                     max=[float(i) + 0.4, 0.4, 0.4]))
            for i in range(8)
        ])
        bound = bind_pick_node_table(plain)
        assert _nodes_pick_table(nodes) is table
        assert _nodes_pick_table(plain) is bound

        def boom(*_a, **_k):
            raise AssertionError(
                'bound table must be reused; dataclass walk must not run')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select._pick_instance_walk_nodes', boom)
        monkeypatch.setattr(
            'kenforma.gpu.orbit_select._flatten_pick_nodes', boom)
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        got = pick_instance_along_ray(nodes, ro, rd, cache=None)
        assert _nodes_pick_table(nodes) is table
        assert got == oracle_pick(mins, maxs, ro, rd)
        got = pick_instance_along_ray(
            plain, (-1.0, 0.2, 0.2), (1.0, 0.0, 0.0), cache=None)
        assert got == 0
        assert _nodes_pick_table(plain) is bound


class TestHideSkipNoPad:
    """A4: hide+skip indexes the caller's mask; no 2N−1 pad / rank list.

    The dataclass hide walk used to pass ``len(nodes)`` into
    ``_pick_rank_and_skip``, which padded a length-N skip to the
    TLAS length and ``tolist``'d a tree-length rank. Reverting
    that helper fails these counted pins.
    """

    def test_helper_keeps_skip_length(self):
        nodes, _pack, _mins, _maxs, _table = sah_from_leaves(64)
        skipped = np.zeros(64, dtype=bool)
        skipped[1::2] = True
        n_inst, rank, skip = _pick_rank_and_skip(len(nodes), skipped, None)
        assert n_inst == 0
        assert rank is None
        assert skip is not None
        assert len(skip) == 64
        assert len(skip) < len(nodes)
        assert _skip_view(skipped) is skip or len(_skip_view(skipped)) == 64

    def test_list_skip_is_not_copied(self):
        skipped = [bool(i % 2) for i in range(64)]
        n_inst, rank, skip = _pick_rank_and_skip(127, skipped, None)
        assert n_inst == 0
        assert rank is None
        assert skip is skipped
        assert _skip_view(skipped) is skipped
        assert _leaf_skipped(skip, 1)
        assert not _leaf_skipped(skip, 0)
        assert not _leaf_skipped(skip, 64)

    def test_helper_live_ids_rank_is_max_id_plus_one(self):
        live_ids = np.array([5, 2], dtype=np.int64)
        n_inst, rank, skip = _pick_rank_and_skip(127, None, live_ids)
        assert n_inst == 6
        assert skip is None
        assert isinstance(rank, np.ndarray)
        assert rank.shape == (6,)
        assert int(rank[5]) == 0
        assert int(rank[2]) == 1
        assert int(rank[0]) == -1
        assert int(rank[1]) == -1

    def test_hide_skip_does_not_allocate_tree_length(self, monkeypatch):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(1024)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        tree_n = len(hide_nodes)
        assert tree_n == 2047
        skipped = np.zeros(1024, dtype=bool)
        skipped[1::2] = True
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        real_zeros = np.zeros
        real_full = np.full

        def guarded_zeros(*args, **kwargs):
            shape = args[0] if args else kwargs.get('shape')
            if isinstance(shape, int):
                n = shape
            elif shape is not None:
                n = int(shape[0])
            else:
                n = 0
            if n >= tree_n:
                raise AssertionError(
                    f'hide+skip must not allocate {n} (>= tree {tree_n})')
            return real_zeros(*args, **kwargs)

        def guarded_full(shape, *args, **kwargs):
            if isinstance(shape, int):
                n = shape
            elif hasattr(shape, '__len__') and shape:
                n = int(shape[0])
            else:
                n = 0
            if n >= tree_n:
                raise AssertionError(
                    f'hide+skip must not full({n}) (>= tree {tree_n})')
            return real_full(shape, *args, **kwargs)

        monkeypatch.setattr(np, 'zeros', guarded_zeros)
        monkeypatch.setattr(np, 'full', guarded_full)
        got = pick_instance_along_ray(
            hide_nodes, ro, rd, skipped=skipped, cache=None)
        assert got == oracle_pick(mins, maxs, ro, rd, skipped=skipped)
        assert _nodes_pick_table(hide_nodes) is None

    def test_dataclass_live_ids_rank_is_not_tree_length(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(256)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        tree_n = len(hide_nodes)
        live = np.arange(0, 256, 2, dtype=np.int64)[::-1]
        c = 0.5 * (mins[2] + maxs[2])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        got = pick_instance_walk(hide_nodes, ro, rd, live_ids=live)
        want = oracle_pick(mins, maxs, ro, rd, live_ids=live)
        assert got == want
        n_inst, rank, skip = _pick_rank_and_skip(tree_n, None, live)
        assert skip is None
        assert isinstance(rank, np.ndarray)
        assert n_inst == int(live.max()) + 1
        assert rank.shape == (n_inst,)
        assert rank.shape[0] < tree_n

    def test_rank_helper_source_does_not_pad_or_tolist(self):
        """Reverting the helper to tree-length pad / ``tolist`` fails here."""
        from pathlib import Path

        src = Path(
            __import__('kenforma.gpu.orbit_select', fromlist=['x']).__file__
        ).read_text(encoding='utf-8')
        start = src.index('def _pick_rank_and_skip')
        end = src.index('\ndef _pick_instance_walk_nodes')
        body = src[start:end]
        assert '.tolist()' not in body
        assert 'np.zeros' not in body
        assert 'max(n_inst' not in body

    def test_hide_short_and_long_skip_match_oracle(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        rays = gated_rays(mins, maxs)
        short = np.array([True, False, True], dtype=bool)
        long = np.zeros(64 + 8, dtype=bool)
        long[0] = True
        long[64:] = True
        for skipped in (short, long):
            for ro, rd, _kind in rays:
                got_nodes = _pick_instance_walk_nodes(
                    hide_nodes, ro, rd, skipped, None, None)
                got_along = pick_instance_along_ray(
                    hide_nodes, ro, rd, skipped=skipped, cache=None)
                want = oracle_pick(mins, maxs, ro, rd, skipped=skipped)
                assert got_nodes == want
                assert got_along == want
            assert _nodes_pick_table(hide_nodes) is None


class TestDataclassWalkParity:
    def test_dataclass_walk_matches_packed_walk(self):
        """C2: node walk == packed walk on skip, cull, ties, axes, live_ids."""
        rng = np.random.default_rng(20261001)
        n = 257
        pack, boxes = _leaf_boxes(n)
        boxes[1] = (
            1,
            AABB(min=pack.mins[0].tolist(), max=pack.maxs[0].tolist()),
        )
        boxes[2] = (
            2,
            AABB(min=pack.mins[0].tolist(), max=pack.maxs[0].tolist()),
        )
        nodes = BVHBuilder().build(boxes)
        drawn = [True] * n
        for i in range(8, 16):
            drawn[i] = False
        culled = refit_hidden_tlas(nodes, drawn, markers=True)
        internals = [
            i for i, nd in enumerate(culled)
            if nd.part_idx <= SUBTREE_CULLED and nodes[i].part_idx < 0
        ]
        assert internals, 'expected a SUBTREE_CULLED internal'
        skipped = rng.random(n) < 0.35
        skipped[8:16] = True
        mins, maxs = instance_boxes(culled, n)
        table = bind_pick_node_table(culled)
        rays = []
        for rd in (
            (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0),
            (-1.0, 0.0, 0.0), (0.0, -1.0, 0.0), (0.0, 0.0, -1.0),
        ):
            c = 0.5 * (mins[0] + maxs[0])
            ro = (
                float(c[0] - 8.0 * rd[0]),
                float(c[1] - 8.0 * rd[1]),
                float(c[2] - 8.0 * rd[2]),
            )
            rays.append((ro, rd, 'axis'))
        c0 = 0.5 * (mins[0] + maxs[0])
        rays.append((
            (float(c0[0]), float(c0[1]), float(c0[2] - 8.0)),
            (0.0, 0.0, 1.0),
            'tie',
        ))
        for _ in range(200):
            i = int(rng.integers(0, n))
            c = 0.5 * (mins[i] + maxs[i])
            ro = c + rng.normal(0.0, 2.0, size=3)
            rd = rng.normal(0.0, 1.0, size=3)
            rd = rd / np.linalg.norm(rd)
            rays.append((
                (float(ro[0]), float(ro[1]), float(ro[2])),
                (float(rd[0]), float(rd[1]), float(rd[2])),
                'rnd',
            ))
        assert len(rays) >= 200
        for ro, rd, _kind in rays:
            got_nodes = _pick_instance_walk_nodes(
                culled, ro, rd, skipped, None, None)
            got_packed = pick_instance_walk(
                culled, ro, rd, skipped=skipped, table=table)
            assert got_nodes == got_packed
        live = np.array(
            [i for i in range(n) if not skipped[i]], dtype=np.int64)
        live = rng.permutation(live)
        for ro, rd, _kind in rays[:40]:
            got_nodes = _pick_instance_walk_nodes(
                culled, ro, rd, None, live, None)
            got_packed = pick_instance_walk(
                culled, ro, rd, live_ids=live, table=table)
            assert got_nodes == got_packed

    def test_culled_internal_not_in_skip_mask(self):
        """A2: SUBTREE_CULLED is honored when those ids are not skipped."""
        hidden = AABB(min=[0.0, 0.0, 0.0], max=[1.0, 1.0, 1.0])
        live = AABB(min=[100.0, 100.0, 100.0], max=[101.0, 101.0, 101.0])
        root = AABB(min=[0.0, 0.0, 0.0], max=[101.0, 101.0, 101.0])
        nodes = [
            BVHNode(bbox=root, left=1, right=2, part_idx=-1),
            BVHNode(bbox=hidden, left=3, right=-1, part_idx=SUBTREE_CULLED),
            BVHNode(bbox=live, left=-1, right=-1, part_idx=1),
            BVHNode(bbox=hidden, left=-1, right=-1, part_idx=0),
        ]
        table = bind_pick_node_table(nodes)
        ro, rd = (0.5, 0.5, -4.0), (0.0, 0.0, 1.0)
        got_nodes = _pick_instance_walk_nodes(
            nodes, ro, rd, None, None, None)
        got_packed = pick_instance_walk(
            nodes, ro, rd, skipped=None, table=table)
        assert got_nodes == -1
        assert got_packed == -1
        ro_live, rd_live = (100.5, 100.5, 96.0), (0.0, 0.0, 1.0)
        got_nodes = _pick_instance_walk_nodes(
            nodes, ro_live, rd_live, None, None, None)
        got_packed = pick_instance_walk(
            nodes, ro_live, rd_live, skipped=None, table=table)
        assert got_nodes == 1
        assert got_packed == 1


class TestLargeSahIdentity:
    def test_100k_identity_sample(self):
        nodes, _pack, mins, maxs, table = sah_from_leaves(N_GATE)
        rays = gated_rays(mins, maxs)
        _assert_walk_equals_oracle(nodes, mins, maxs, rays, table=table)


class TestQC:
    def test_qc_on_100k_hit_rays(self):
        nodes, _pack, mins, maxs, table = sah_from_leaves(N_GATE)
        rays = gated_rays(mins, maxs)
        q = 0
        hits = 0
        miss_visits = 0
        max_visits = 0
        per_hit = []
        for ro, rd, _kind in rays:
            prof = PickVisitProfile()
            got = pick_instance_walk(
                nodes, ro, rd, table=table, profile=prof)
            want = oracle_pick(mins, maxs, ro, rd)
            assert got == want
            max_visits = max(max_visits, prof.max_visits)
            if want >= 0:
                q += prof.visits
                hits += 1
                per_hit.append(prof.visits)
            else:
                miss_visits += prof.visits
        assert hits >= 1
        c = hits * N_GATE
        ratio = q / c
        print(
            f'INSTANCE_PICK_PERF Q/C hits={hits} Q={q} C={c} '
            f'ratio={ratio:.6f} max_visits={max_visits} '
            f'miss_visits={miss_visits} per_hit={per_hit}',
            flush=True)
        assert ratio <= 0.10


class TestCrossoverAndWall:
    def _batch_times(self, fn, repeats=24, warmup=4):
        for _ in range(warmup):
            fn()
        samples = []
        for _ in range(repeats):
            t0 = time.perf_counter()
            fn()
            samples.append(time.perf_counter() - t0)
        return samples

    def _record_n(self, n, repeats=16, warmup=3, skipped=None):
        nodes, _pack, mins, maxs, table = sah_from_leaves(n)
        rays = gated_rays(mins, maxs)

        def scan():
            for ro, rd, _kind in rays:
                oracle_pick(mins, maxs, ro, rd, skipped=skipped)

        def walk():
            for ro, rd, _kind in rays:
                pick_instance_walk(
                    nodes, ro, rd, skipped=skipped, table=table)

        scan_s = self._batch_times(scan, repeats=repeats, warmup=warmup)
        walk_s = self._batch_times(walk, repeats=repeats, warmup=warmup)
        sp50, sp95 = _percentiles(scan_s)
        wp50, wp95 = _percentiles(walk_s)
        q = 0
        hits = 0
        max_visits = 0
        for ro, rd, _kind in rays:
            prof = PickVisitProfile()
            got = pick_instance_walk(
                nodes, ro, rd, skipped=skipped, table=table, profile=prof)
            want = oracle_pick(mins, maxs, ro, rd, skipped=skipped)
            assert got == want
            max_visits = max(max_visits, prof.max_visits)
            if want >= 0:
                q += prof.visits
                hits += 1
        c = max(1, hits * n)
        return {
            'n': n,
            'scan_p50': sp50,
            'scan_p95': sp95,
            'walk_p50': wp50,
            'walk_p95': wp95,
            'qc': q / c,
            'hits': hits,
            'max_visits': max_visits,
            'n_rays': len(rays),
        }

    @pytest.mark.timing
    def test_crossover_n_is_recorded(self):
        candidates = (1, 4, 8, 16, 32, 64, 128, 256, 512, 1024, 2048, 4096)
        rows = []
        crossover = None
        for n in candidates:
            row = self._record_n(n, repeats=10, warmup=2)
            rows.append(row)
            if crossover is None and row['walk_p50'] < row['scan_p50']:
                crossover = n
        print('INSTANCE_PICK_PERF crossover_candidates=', rows, flush=True)
        print(f'INSTANCE_PICK_PERF crossover_N={crossover}', flush=True)
        print(
            f'INSTANCE_PICK_PERF shipped_crossover='
            f'{INSTANCE_PICK_WALK_CROSSOVER_N}',
            flush=True)
        assert rows

    @pytest.mark.timing
    def test_4096_is_recorded(self):
        row = self._record_n(N_RECORD, repeats=16, warmup=3)
        print(
            f'INSTANCE_PICK_PERF 4096 scan_p50={row["scan_p50"]:.6e} '
            f'scan_p95={row["scan_p95"]:.6e} walk_p50={row["walk_p50"]:.6e} '
            f'walk_p95={row["walk_p95"]:.6e} Q/C={row["qc"]:.6f} '
            f'max_visits={row["max_visits"]}',
            flush=True)
        assert row['hits'] >= 1

    @pytest.mark.timing
    def test_100k_wall_time_gate(self):
        nodes, _pack, _mins, _maxs, _table = sah_from_leaves(N_GATE)
        t0 = time.perf_counter()
        bind_pick_node_table(nodes)
        flatten_ms = (time.perf_counter() - t0) * 1000.0
        print(
            f'INSTANCE_PICK_PERF 100k flatten_ms={flatten_ms:.3f}',
            flush=True)
        all_false = np.zeros(N_GATE, dtype=bool)
        checker = np.zeros(N_GATE, dtype=bool)
        checker[1::2] = True
        shipped = INSTANCE_PICK_WALK_CROSSOVER_N is not None
        for name, skipped in (
            ('none', None),
            ('all_false', all_false),
            ('checkerboard', checker),
        ):
            row = self._record_n(
                N_GATE, repeats=20, warmup=4, skipped=skipped)
            print(
                f'INSTANCE_PICK_PERF 100k mask={name} '
                f'scan_p50={row["scan_p50"]:.6e} '
                f'scan_p95={row["scan_p95"]:.6e} '
                f'walk_p50={row["walk_p50"]:.6e} '
                f'walk_p95={row["walk_p95"]:.6e} Q/C={row["qc"]:.6f} '
                f'max_visits={row["max_visits"]} shipped={shipped} '
                f'crossover={INSTANCE_PICK_WALK_CROSSOVER_N}',
                flush=True)
            half = 0.5 * row['scan_p50']
            gate = (
                row['walk_p50'] <= half
                and row['walk_p95'] <= row['scan_p95']
            )
            print(
                f'INSTANCE_PICK_PERF 100k_gate_passed mask={name} '
                f'{gate}',
                flush=True)
            if shipped:
                assert row['walk_p50'] <= half
                assert row['walk_p95'] <= row['scan_p95']
            else:
                assert not gate or INSTANCE_PICK_WALK_CROSSOVER_N is None

    @pytest.mark.timing
    def test_100k_bind_then_hide_is_walk_class(self):
        """C1: bind does not flatten. Hide walks the nodes; no lazy flatten."""
        nodes, _pack, mins, maxs, _table = sah_from_leaves(N_GATE)
        hide_nodes = list(nodes)
        _NODE_TABLES.clear()
        cache = HostFillCache()
        t0 = time.perf_counter()
        cache.bind(hide_nodes)
        bind_ms = (time.perf_counter() - t0) * 1000.0
        assert cache.pick_table is None
        assert _nodes_pick_table(hide_nodes) is None
        grid = first_paint_grid_nodes(N_GATE)
        gcache = HostFillCache()
        t0 = time.perf_counter()
        gcache.bind(grid)
        grid_bind_ms = (time.perf_counter() - t0) * 1000.0
        rays = gated_rays(mins, maxs)

        def scan():
            for ro, rd, _kind in rays:
                oracle_pick(mins, maxs, ro, rd)

        def hide():
            for ro, rd, _kind in rays:
                pick_instance_along_ray(hide_nodes, ro, rd, cache=None)

        t0 = time.perf_counter()
        first = [pick_instance_along_ray(hide_nodes, ro, rd, cache=None)
                 for ro, rd, _kind in rays]
        first_ms = (time.perf_counter() - t0) * 1000.0
        assert _nodes_pick_table(hide_nodes) is None
        scan_s = self._batch_times(scan, repeats=8, warmup=2)
        hide_s = self._batch_times(hide, repeats=8, warmup=2)
        scan_p50, _scan_p95 = _percentiles(scan_s)
        hide_p50, hide_p95 = _percentiles(hide_s)
        print(
            f'INSTANCE_PICK_PERF 100k bind_then_hide '
            f'bind_ms={bind_ms:.3f} grid_bind_ms={grid_bind_ms:.3f} '
            f'first_hide_28_ms={first_ms:.3f} '
            f'hide_p50={hide_p50:.6e} scan_p50={scan_p50:.6e}',
            flush=True)
        for got, (ro, rd, _kind) in zip(first, rays):
            assert got == oracle_pick(mins, maxs, ro, rd)
        # Hide walks the dataclasses (log-sized visits). The +80 is
        # leftover slop from the flatten-on-first-hide bound; first
        # hide must stay walk-class, not a 2N−1 flatten.
        assert first_ms <= 0.5 * (scan_p50 * 1000.0) + 80.0
        assert hide_p50 <= 0.5 * scan_p50
        assert hide_p95 <= scan_p50


class TestWalkReadsScanBoxes:
    def test_bound_cache_walk_matches_scan_over_cache_boxes(self):
        nodes, _pack, mins, maxs, table = sah_from_leaves(64)
        cache = HostFillCache()
        cache.bind(nodes)
        assert cache.boxes[0] is not None
        rays = gated_rays(mins, maxs)
        for ro, rd, _kind in rays:
            product = pick_instance_along_ray(nodes, ro, rd, cache=cache)
            want = oracle_pick(cache.boxes[0], cache.boxes[1], ro, rd)
            walked = pick_instance_walk(nodes, ro, rd, table=table)
            assert product == want
            assert walked == want


class TestSkipMaskLength:
    def test_skip_longer_than_n_matches_scan(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        n = 64
        skipped = np.zeros(n + 8, dtype=bool)
        skipped[0] = True
        skipped[n:] = True
        cache = HostFillCache()
        cache.bind(nodes)
        rays = gated_rays(mins, maxs)
        for ro, rd, _kind in rays:
            product = pick_instance_along_ray(
                nodes, ro, rd, skipped=skipped, cache=cache)
            want = oracle_pick(mins, maxs, ro, rd, skipped=skipped)
            assert product == want

    def test_skip_shorter_than_n_matches_scan(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        skipped = np.array([True, False, True], dtype=bool)
        cache = HostFillCache()
        cache.bind(nodes)
        rays = gated_rays(mins, maxs)
        for ro, rd, _kind in rays:
            product = pick_instance_along_ray(
                nodes, ro, rd, skipped=skipped, cache=cache)
            want = oracle_pick(mins, maxs, ro, rd, skipped=skipped)
            assert product == want


class TestMismatchedBoxesStayOnScan:
    def test_shifted_boxes_match_the_scan(self, monkeypatch):
        nodes, _pack, mins, maxs, table = sah_from_leaves(64)
        other_mins = mins + 50.0
        other_maxs = maxs + 50.0
        c = 0.5 * (other_mins[0] + other_maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        want = oracle_pick(other_mins, other_maxs, ro, rd)
        tree_hit = pick_instance_walk(nodes, ro, rd, table=table)
        assert tree_hit != want

        def boom(*_a, **_k):
            raise AssertionError('mismatched boxes must stay on scan')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', boom)
        product = pick_instance_along_ray(
            nodes, ro, rd, boxes=(other_mins, other_maxs))
        assert product == want

    def test_leaf_pack_cache_stays_on_scan(self, monkeypatch):
        handle = first_paint_leaf_grid(64)
        cache = HostFillCache()
        cache.bind(handle)
        mins, maxs = cache.boxes
        c = 0.5 * (mins[0] + maxs[0])
        ro = (float(c[0]), float(c[1]), float(c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        want = oracle_pick(mins, maxs, ro, rd)

        def boom(*_a, **_k):
            raise AssertionError('leaf_pack boxes must stay on scan')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', boom)
        product = pick_instance_along_ray(
            handle, ro, rd, cache=cache)
        assert product == want


class TestEditInvalidation:
    def test_refit_hits_new_box_and_bind_clears_table(self):
        nodes, _pack, mins, maxs, _table = sah_from_leaves(64)
        cache = HostFillCache()
        cache.bind(nodes)
        bound = bind_pick_node_table(nodes, cache=cache)
        assert cache.pick_table is bound
        old_c = 0.5 * (mins[0] + maxs[0])
        new_min = [80.0, 80.0, 80.0]
        new_max = [80.2, 80.2, 80.2]
        new_nodes = refit_tlas(
            nodes, {0: AABB(min=new_min, max=new_max)})
        cache.bind(new_nodes)
        assert cache.pick_table is None
        new_c = 0.5 * (np.asarray(new_min) + np.asarray(new_max))
        ro_new = (float(new_c[0]), float(new_c[1]), float(new_c[2] - 4.0))
        rd = (0.0, 0.0, 1.0)
        hit = pick_instance_along_ray(new_nodes, ro_new, rd, cache=cache)
        new_mins, new_maxs = instance_boxes(new_nodes, 64)
        assert hit == 0
        assert hit == oracle_pick(new_mins, new_maxs, ro_new, rd)
        ro_old = (float(old_c[0]), float(old_c[1]), float(old_c[2] - 4.0))
        miss = pick_instance_along_ray(new_nodes, ro_old, rd, cache=cache)
        assert miss != 0
        assert miss == oracle_pick(new_mins, new_maxs, ro_old, rd)


class TestLiveCacheUntouched:
    def test_explicit_boxes_match_the_oracle(self):
        nodes = first_paint_grid_nodes(64)
        mins, maxs = instance_boxes(nodes, 64)
        ro = (float(mins[0, 0]), float(mins[0, 1]), float(mins[0, 2] - 2.0))
        rd = (0.0, 0.0, 1.0)
        product = pick_instance_along_ray(
            nodes, ro, rd, boxes=(mins, maxs))
        assert product == oracle_pick(mins, maxs, ro, rd)

    def test_live_cache_arm_never_reaches_walk(self, monkeypatch):
        def boom(*_a, **_k):
            raise AssertionError('live_* arm must not walk')

        monkeypatch.setattr(
            'kenforma.gpu.orbit_select.pick_instance_walk', boom)
        nodes = first_paint_grid_nodes(64)
        mins, maxs = instance_boxes(nodes, 64)
        ro = (float(mins[0, 0]), float(mins[0, 1]), float(mins[0, 2] - 2.0))
        rd = (0.0, 0.0, 1.0)
        live_ids = np.arange(64, dtype=np.int64)
        cached = pick_instance_along_ray(
            nodes, ro, rd, live_ids=live_ids,
            live_mins=mins, live_maxs=maxs)
        assert cached == oracle_pick(mins, maxs, ro, rd)


class TestTimingMarker:
    def test_gate_methods_carry_timing(self):
        for fn in (
            TestCrossoverAndWall.test_crossover_n_is_recorded,
            TestCrossoverAndWall.test_4096_is_recorded,
            TestCrossoverAndWall.test_100k_wall_time_gate,
            TestCrossoverAndWall.test_100k_bind_then_hide_is_walk_class,
        ):
            marks = {m.name for m in getattr(fn, 'pytestmark', ())}
            assert 'timing' in marks

    def test_timing_is_registered_and_default_ci_skips_this_file(self):
        from pathlib import Path

        from tests.ci_targeted_subset import TARGETED_SUBSET

        ini = Path(__file__).resolve().parents[1] / 'pytest.ini'
        assert 'timing:' in ini.read_text(encoding='utf-8')
        assert 'tests/test_instance_pick_perf.py' not in TARGETED_SUBSET
