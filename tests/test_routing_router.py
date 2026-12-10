"""Pipe-routing M4 first slice: ``kenforma.routing.route_line``.

Pure-Python tests check the routed centerline against hand-worked
shortest routes and an independent sampled clearance check of the
filleted path. The ``occ`` test builds the routed run with
``Part.pipe_run`` and measures the B-rep gap to the obstacle.
"""

import heapq
import itertools
import math
import random
import time

import pytest

from kenforma.part import Material, Part
from kenforma.pipe import pipe_size
from kenforma.routing import RouteError, elbow_radius, fillet_route
from kenforma.routing.router import (
    RouteSpec,
    _AXES,
    _LATTICE_MAX,
    _PERP,
    _TOL_SI,
    _axis_index,
    _boxes,
    _inside,
    _length,
    _merge,
    _paid_bends,
    _point,
    _socket,
    route_line,
)
from kenforma.units import UnitSystem, degree, mm

R = 0.05
WALL = ((0.4, -0.3, -0.3), (0.6, 0.3, 0.3))


def _grow(box, by):
    lo, hi = box
    return (tuple(c - by for c in lo), tuple(c + by for c in hi))


def _box_gap(p, box):
    lo, hi = box
    out = [max(lo[k] - p[k], 0.0, p[k] - hi[k]) for k in range(3)]
    if any(out):
        return math.sqrt(sum(o * o for o in out))
    return -min(min(p[k] - lo[k], hi[k] - p[k]) for k in range(3))


def _samples(route, n=40):
    for seg in fillet_route(route.points_si, route.radius_si):
        if seg.kind == 'line':
            for i in range(n + 1):
                t = i / n
                yield tuple(a + t * (b - a)
                            for a, b in zip(seg.start, seg.end))
        else:
            c, a0, a1 = seg.center, seg.start, seg.end
            u = [a - b for a, b in zip(a0, c)]
            v = [a - b for a, b in zip(a1, c)]
            th = seg.angle_rad
            for i in range(n + 1):
                t = th * i / n
                s0 = math.sin(th - t) / math.sin(th)
                s1 = math.sin(t) / math.sin(th)
                yield tuple(c[k] + s0 * u[k] + s1 * v[k] for k in range(3))


def _min_gap(route, box):
    return min(_box_gap(p, box) for p in _samples(route))


def _legs(route):
    pts = route.points_si
    return [math.dist(a, b) for a, b in zip(pts, pts[1:])]


def _route_cost(route, bend_cost_si):
    return route.length_si + route.bends * bend_cost_si


def _random_cube_scene(seed, *, n_max=5, cube=4.0):
    """1-5 boxes in a 4 m cube; ports in the corners, outside every box."""
    rng = random.Random(seed)
    n = rng.randint(1, n_max)
    boxes = []
    for _ in range(n):
        lo = [rng.uniform(0.4, cube - 0.8) for _ in range(3)]
        span = [rng.uniform(0.2, 0.8) for _ in range(3)]
        hi = [min(cube - 0.4, a + s) for a, s in zip(lo, span)]
        boxes.append((tuple(lo), tuple(hi)))
    start = (0.15, 0.15, 0.15)
    end = (cube - 0.15, cube - 0.15, cube - 0.15)
    radius = rng.uniform(0.05, 0.1)
    return dict(
        start_si=start, start_dir=(1, 0, 0),
        end_si=end, end_dir=(-1, 0, 0),
        radius_si=radius, obstacles_si=boxes,
        clearance_si=0.03, stub_si=0.02,
    )


def _dijkstra_route(start_si, start_dir, end_si, end_dir, *, radius_si,
                    obstacles_si=(), clearance_si=0.0, stub_si=0.0,
                    bend_cost_si=None, step_si=None, max_states=200_000,
                    bend_bound=True):
    """Small reference: Manhattan A* on the same Hanan lattice.

    ``bend_bound=False`` drops the shared ``_paid_bends`` term, so the
    reference no longer shares the production heuristic (#4587 KR-A N1).

    Same sockets, min-leg lengths and bend cost as ``route_line``. Pins
    that the bend-aware search is still optimal for that cost.
    """
    p0 = _point(start_si, 'start_si')
    q0 = _point(end_si, 'end_si')
    d_start = _axis_index(start_dir, 'start_dir')
    d_end_out = _axis_index(end_dir, 'end_dir')
    d_arrive = d_end_out ^ 1
    radius = _length(radius_si, 'radius_si', positive=True)
    grow = _length(clearance_si, 'clearance_si', positive=False)
    stub = _length(stub_si, 'stub_si', positive=False)
    bend_cost = (2.0 * radius if bend_cost_si is None
                 else _length(bend_cost_si, 'bend_cost_si', positive=False))
    step = (None if step_si is None
            else _length(step_si, 'step_si', positive=True))
    boxes = _boxes(obstacles_si, grow)
    first_min = stub + radius
    mid_min = 2.0 * radius
    last_min = stub + radius
    margin = 2.0 * (stub + 2.0 * radius)
    axes = []
    for k in range(3):
        base = {p0[k], q0[k]}
        for pt, d in ((p0, _AXES[d_start]), (q0, _AXES[d_end_out])):
            base.add(pt[k] + d[k] * first_min)
        for lo, hi in boxes:
            base.update((lo[k], hi[k]))
        vals = set(base)
        for v in base:
            vals.update((v - mid_min, v + mid_min,
                         v - first_min, v + first_min))
        low = min(base) - margin
        high = max(base) + margin
        vals = {v for v in vals if low <= v <= high}
        vals.update((low, high))
        if step is not None:
            count = int(math.floor((high - low) / step))
            vals.update(low + i * step for i in range(count + 1))
        axes.append(_merge(vals))
        if len(axes[-1]) > _LATTICE_MAX:
            raise RouteError('search_limit', code='search_limit')
    xs, ys, zs = axes
    n0, n1, n2 = len(xs), len(ys), len(zs)

    def index_of(k, value):
        coords = axes[k]
        return min(range(len(coords)), key=lambda i: abs(coords[i] - value))

    start = (index_of(0, p0[0]), index_of(1, p0[1]), index_of(2, p0[2]))
    goal = (index_of(0, q0[0]), index_of(1, q0[1]), index_of(2, q0[2]))

    def coord(node):
        return (xs[node[0]], ys[node[1]], zs[node[2]])

    p_pt, q_pt = coord(start), coord(goal)
    a_start, s_start = d_start // 2, (1 if d_start % 2 == 0 else -1)
    a_arr, s_arr = d_arrive // 2, (1 if d_arrive % 2 == 0 else -1)
    start_sock, end_sock = {}, {}
    for box in boxes:
        interval = _socket(p_pt, box, a_start, s_start)
        if interval is not None:
            start_sock[box] = interval
        interval = _socket(q_pt, box, a_arr, -s_arr)
        if interval is not None:
            end_sock[box] = interval
    interior = set()
    for i in range(n0):
        for j in range(n1):
            for k in range(n2):
                pt = (xs[i], ys[j], zs[k])
                if any(_inside(pt, b) for b in boxes):
                    interior.add((i, j, k))

    def blocked(a, b, axis, socks, extra):
        o1, o2 = [k for k in range(3) if k != axis]
        lo_u, hi_u = (a[axis], b[axis]) if a[axis] <= b[axis] else (
            b[axis], a[axis])
        for box in boxes:
            blo, bhi = box
            if not (blo[o1] + _TOL_SI < a[o1] < bhi[o1] - _TOL_SI):
                continue
            if not (blo[o2] + _TOL_SI < a[o2] < bhi[o2] - _TOL_SI):
                continue
            ov_lo = max(lo_u, blo[axis])
            ov_hi = min(hi_u, bhi[axis])
            if ov_hi - ov_lo <= _TOL_SI:
                continue
            leftover = [(ov_lo, ov_hi)]
            for sock_map in (socks, extra):
                if not sock_map or box not in sock_map:
                    continue
                elo, ehi = sock_map[box]
                nxt = []
                for u, v in leftover:
                    if v <= elo + _TOL_SI or u >= ehi - _TOL_SI:
                        nxt.append((u, v))
                        continue
                    if u < elo - _TOL_SI:
                        nxt.append((u, elo))
                    if v > ehi + _TOL_SI:
                        nxt.append((ehi, v))
                leftover = nxt
            if any(v - u > _TOL_SI for u, v in leftover):
                return True
        return False

    def corner_blocked(corner, d_in, d_out):
        a_in, a_out = d_in // 2, d_out // 2
        s_in = -radius if d_in % 2 == 0 else radius
        s_out = radius if d_out % 2 == 0 else -radius
        span = {a_in: sorted((corner[a_in], corner[a_in] + s_in)),
                a_out: sorted((corner[a_out], corner[a_out] + s_out))}
        flat = 3 - a_in - a_out
        for blo, bhi in boxes:
            if not (blo[flat] + _TOL_SI < corner[flat]
                    < bhi[flat] - _TOL_SI):
                continue
            if all(min(span[k][1], bhi[k]) - max(span[k][0], blo[k])
                   > _TOL_SI for k in (a_in, a_out)):
                return True
        return False

    def manh(node, d_in):
        pos = coord(node)
        return (abs(pos[0] - q_pt[0]) + abs(pos[1] - q_pt[1])
                + abs(pos[2] - q_pt[2])
                + (_paid_bends(pos, d_in, q_pt, d_arrive, d_start) * bend_cost
                   if bend_bound else 0.0))

    tie = itertools.count()
    frontier = [(manh(start, None), next(tie), 0.0, start, None)]
    best = {(start, None): 0.0}
    parent = {(start, None): None}
    expanded = 0
    found = None
    while frontier:
        _f, _t, cost, node, d_in = heapq.heappop(frontier)
        state = (node, d_in)
        if cost > best.get(state, math.inf) + _TOL_SI:
            continue
        if d_in is not None and node == goal and d_in == d_arrive:
            found = state
            break
        expanded += 1
        if expanded > max_states:
            raise RouteError('search_limit', code='search_limit')
        if d_in is None:
            choices, socks, leg_min, turn = (d_start,), start_sock, first_min, 0.0
        else:
            choices, socks, leg_min, turn = _PERP[d_in // 2], {}, mid_min, bend_cost
        here = coord(node)
        for d in choices:
            if d_in is not None and corner_blocked(here, d_in, d):
                continue
            axis, sign = d // 2, (1 if d % 2 == 0 else -1)
            i = node[axis]
            n_axis = (n0, n1, n2)[axis]
            while True:
                i += sign
                if i < 0 or i >= n_axis:
                    break
                nxt = list(node)
                nxt[axis] = i
                nxt = tuple(nxt)
                there = coord(nxt)
                length = abs(there[axis] - here[axis])
                arriving = nxt == goal and d == d_arrive
                extra = end_sock if arriving else None
                if blocked(here, there, axis, socks, extra):
                    break
                need = (2.0 * stub if d_in is None else last_min) if arriving else leg_min
                if length + _TOL_SI < need:
                    continue
                if not arriving and nxt in interior:
                    continue
                new_cost = cost + length + turn
                key = (nxt, d)
                if new_cost + _TOL_SI < best.get(key, math.inf):
                    best[key] = new_cost
                    parent[key] = state
                    heapq.heappush(frontier, (
                        new_cost + manh(nxt, d), next(tie), new_cost, nxt, d))
    if found is None:
        raise RouteError('no_route', code='no_route')
    chain = []
    state = found
    while state is not None:
        chain.append(coord(state[0]))
        state = parent[state]
    chain.reverse()
    chain[0], chain[-1] = p0, q0
    length = sum(math.dist(a, b) for a, b in zip(chain, chain[1:]))
    return RouteSpec(tuple(chain), radius, length, len(chain) - 2)


class TestRouteShapes:
    def test_straight_run_has_no_bends(self):
        r = route_line((0, 0, 0), (1, 0, 0), (1, 0, 0), (-1, 0, 0),
                       radius_si=R)
        assert isinstance(r, RouteSpec)
        assert r.points_si == ((0.0, 0.0, 0.0), (1.0, 0.0, 0.0))
        assert r.bends == 0 and r.length_si == pytest.approx(1.0)

    def test_l_run_takes_one_bend(self):
        r = route_line((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, -1, 0),
                       radius_si=R)
        assert r.points_si == ((0, 0, 0), (1, 0, 0), (1, 1, 0))
        assert r.bends == 1 and r.length_si == pytest.approx(2.0)

    def test_3d_run_leaves_and_arrives_along_the_port_normals(self):
        r = route_line((0, 0, 0), (0, 0, 1), (1, 1, 1), (-1, 0, 0),
                       radius_si=R)
        pts = r.points_si
        assert r.bends == 2 and r.length_si == pytest.approx(3.0)
        assert pts[1][:2] == (0.0, 0.0) and pts[1][2] > 0.0
        assert pts[-2][1:] == (1.0, 1.0) and pts[-2][0] < 1.0

    def test_detour_is_shortest_and_clears_the_grown_box(self):
        clr = 0.03
        r = route_line((0, 0, 0), (1, 0, 0), (1, 0, 0), (-1, 0, 0),
                       radius_si=R, obstacles_si=[WALL], clearance_si=clr)
        assert r.bends == 4
        assert r.length_si == pytest.approx(1.0 + 2 * (0.3 + clr))
        assert _min_gap(r, WALL) >= clr - 1e-9

    def test_tight_offset_takes_room_for_its_bends(self):
        # 0.1 of x travel fits two R=0.05 bends but not two R=0.06 ones.
        ok = route_line((0, 0, 0), (1, 0, 0), (0.1, 0.5, 0), (-1, 0, 0),
                        radius_si=0.05)
        assert ok.bends == 2 and ok.length_si == pytest.approx(0.6)
        wide = route_line((0, 0, 0), (1, 0, 0), (0.1, 0.5, 0), (-1, 0, 0),
                          radius_si=0.06)
        assert wide.length_si > 0.6 + 1e-6
        fillet_route(wide.points_si, 0.06)
        legs = _legs(wide)
        assert legs[0] >= 0.06 - 1e-12 and legs[-1] >= 0.06 - 1e-12
        assert all(leg >= 0.12 - 1e-12 for leg in legs[1:-1])

    def test_bend_arc_clears_a_box_inside_the_corner(self):
        # Both straight legs of the L miss this box; the R=0.05 arc
        # at (1, 0, 0) would cut through it.
        nub = ((0.97, 0.01, -0.1), (0.99, 0.03, 0.1))
        r = route_line((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, -1, 0),
                       radius_si=R, obstacles_si=[nub])
        assert r.points_si != ((0, 0, 0), (1, 0, 0), (1, 1, 0))
        assert _min_gap(r, nub) >= -1e-12

    def test_ports_on_equipment_faces_keep_the_stub(self):
        pump = ((-0.2, -0.2, -0.2), (0.0, 0.2, 0.2))
        tank = ((1.0, -0.5, -0.5), (1.5, 0.5, 0.5))
        clr, stub = 0.03, 0.05
        r = route_line((0, 0, 0), (1, 0, 0), (1.0, 0.3, 0), (-1, 0, 0),
                       radius_si=R, obstacles_si=[pump, tank, WALL],
                       clearance_si=clr, stub_si=stub)
        legs = _legs(r)
        assert legs[0] >= stub + R - 1e-12 and legs[-1] >= stub + R - 1e-12
        assert r.points_si[1][1:] == (0.0, 0.0)
        assert r.points_si[-2][1:] == (0.3, 0.0)
        assert _min_gap(r, WALL) >= clr - 1e-9

    def test_bend_cost_prefers_fewer_bends(self):
        # Offset in y and z: three bends is the fewest; with free bends
        # any staircase of the same 3.5 length is as good.
        args = ((0, 0, 0), (1, 0, 0), (2, 1, 0.5), (-1, 0, 0))
        free = route_line(*args, radius_si=R, bend_cost_si=0.0,
                          step_si=0.25)
        assert free.length_si == pytest.approx(3.5)
        r = route_line(*args, radius_si=R, step_si=0.25)
        assert r.bends == 3 and r.length_si == pytest.approx(3.5)

    def test_port_stub_is_straight_before_the_first_bend(self):
        args = ((0, 0, 0), (1, 0, 0), (0.3, 0.5, 0), (-1, 0, 0))
        r = route_line(*args, radius_si=R, stub_si=0.1)
        flat = [c for p in r.points_si for c in p]
        assert flat == pytest.approx([0, 0, 0, 0.15, 0, 0, 0.15, 0.5, 0,
                                      0.3, 0.5, 0], abs=1e-12)
        # 2 x (0.12 + R) no longer fits in 0.3 of x travel.
        longer = route_line(*args, radius_si=R, stub_si=0.12)
        assert longer.length_si > 0.8 + 1e-6
        legs = _legs(longer)
        assert legs[0] >= 0.17 - 1e-12 and legs[-1] >= 0.17 - 1e-12

    def test_aimed_into_equipment_does_not_cross_the_far_face(self):
        # Port strictly inside; start_dir points at the far face (x=0.2),
        # not the nearest one (x=-0.01). The first leg cannot punch
        # through; the rest of the box stays an obstacle.
        box = ((-0.01, -1, -1), (0.2, 1, 1))
        with pytest.raises(RouteError) as err:
            route_line((0, 0, 0), (1, 0, 0), (1, 0, 0), (-1, 0, 0),
                       radius_si=R, obstacles_si=[box])
        assert err.value.code == 'no_route'

    def test_own_start_box_is_not_a_tunnel(self):
        # M3: ignoring the start equipment on later legs would cut
        # through the pump. The run must leave the face and go around.
        pump = ((-0.4, -0.2, -0.2), (0.0, 0.2, 0.2))
        r = route_line((0, 0, 0), (1, 0, 0), (-0.2, 0.5, 0), (0, -1, 0),
                       radius_si=R, obstacles_si=[pump], clearance_si=0.03)
        assert r.points_si[1][1:] == (0.0, 0.0)
        assert _min_gap(r, pump) >= -1e-12
        assert _legs(r)[0] >= 0.03 + R - 1e-12

    def test_own_end_box_is_not_a_tunnel(self):
        # M6: ignoring the end equipment on non-arriving legs would
        # cross the tank at y=0.3. The run must go around (y > 0.5).
        tank = ((1.0, -0.5, -0.5), (1.5, 0.5, 0.5))
        r = route_line((1.8, 0, 0), (1, 0, 0), (1.0, 0.3, 0), (-1, 0, 0),
                       radius_si=R, obstacles_si=[tank], clearance_si=0.03)
        assert r.points_si[-2][1:] == (0.3, 0.0)
        assert _min_gap(r, tank) >= -1e-12
        assert _legs(r)[-1] >= 0.03 + R - 1e-12

    def test_coincident_ports_take_a_minimum_orthogonal_loop(self):
        aligned = route_line((0, 0, 0), (1, 0, 0), (0, 0, 0), (-1, 0, 0),
                             radius_si=R)
        assert aligned.bends == 4 and aligned.length_si == pytest.approx(0.4)
        perp = route_line((0, 0, 0), (1, 0, 0), (0, 0, 0), (0, -1, 0),
                          radius_si=R)
        assert perp.bends == 3 and perp.length_si == pytest.approx(0.4)

    def test_heap_tie_break_is_insertion_order(self):
        # Three equal-cost 3-bend staircases (XYZ / XZY / …). The
        # insertion counter as heap key 2 picks +Y before +Z after the
        # first +X leg. Reversing or dropping the counter changes this.
        args = ((0, 0, 0), (1, 0, 0), (1, 1, 1), (-1, 0, 0))
        first = route_line(*args, radius_si=R)
        again = route_line(*args, radius_si=R)
        expected = ((0.0, 0.0, 0.0), (0.95, 0.0, 0.0), (0.95, 1.0, 0.0),
                    (0.95, 1.0, 1.0), (1.0, 1.0, 1.0))
        assert first.points_si == again.points_si == expected
        assert first.bends == 3 and first.length_si == pytest.approx(3.0)


class TestRouteRefusals:
    @pytest.mark.parametrize('kwargs, code', [
        (dict(start_dir=(1, 1, 0)), 'port_dir'),
        (dict(end_dir=(0, 0, 2)), 'port_dir'),
        (dict(start_si=(0, float('nan'), 0)), 'point'),
        (dict(radius_si=0.0), 'radius'),
        (dict(clearance_si=-0.01), 'length'),
        (dict(obstacles_si=[((1, 0, 0), (0, 1, 1))]), 'obstacle'),
        (dict(obstacles_si=[((0.5, -1, -1), (0.5, 1, 1))]), 'obstacle'),
        (dict(obstacles_si=[((0.01, -9, -9), (0.02, 9, 9))]), 'no_route'),
        (dict(obstacles_si=[WALL], max_states=1), 'search_limit'),
    ])
    def test_refusals_name_the_reason(self, kwargs, code):
        args = dict(start_si=(0, 0, 0), start_dir=(1, 0, 0),
                    end_si=(1, 0, 0), end_dir=(-1, 0, 0), radius_si=R)
        args.update(kwargs)
        with pytest.raises(RouteError) as err:
            route_line(args.pop('start_si'), args.pop('start_dir'),
                       args.pop('end_si'), args.pop('end_dir'), **args)
        assert err.value.code == code


class TestRouteSearch:
    def test_ten_seeded_scenes_match_dijkstra_cost(self):
        for seed in range(10):
            kwargs = _random_cube_scene(seed)
            bend_cost = 2.0 * kwargs['radius_si']
            got = route_line(**kwargs)
            ref = _dijkstra_route(**kwargs)
            assert _route_cost(got, bend_cost) == pytest.approx(
                _route_cost(ref, bend_cost), abs=1e-9), seed

    @pytest.mark.parametrize('seed', [2, 14, 19, 28, 31, 32])
    def test_scenes_match_an_independent_manhattan_reference(self, seed):
        # #4587 KR-A N1: the reference above shares _paid_bends with
        # route_line, so a wrong bend bound would move both. This one
        # uses plain Manhattan (admissible for any bend cost); these
        # seeds finish under 100k states in well under a second.
        kwargs = _random_cube_scene(seed)
        bend_cost = 2.0 * kwargs['radius_si']
        got = route_line(**kwargs)
        ref = _dijkstra_route(**kwargs, bend_bound=False, max_states=100_000)
        assert _route_cost(got, bend_cost) == pytest.approx(
            _route_cost(ref, bend_cost), abs=1e-9)

    def test_bend_bound_never_exceeds_the_reference_remainder(self):
        # #4587 KR-A N1: along each optimal empty-space path from the
        # Manhattan-only reference, Manhattan + _paid_bends * bend_cost at
        # every waypoint is at most the cost still to pay there.
        radius = 0.05
        bend_cost = 2.0 * radius
        goals = [(1.0, 0.0, 0.0), (-1.0, 0.0, 0.0), (1.0, 1.0, 0.0),
                 (1.0, 1.0, 1.0), (-1.0, 0.5, 0.0), (0.0, 1.0, -1.0)]
        checked = 0
        for d_start in range(6):
            for d_out in range(6):
                for goal in goals:
                    ref = _dijkstra_route(
                        (0.0, 0.0, 0.0), _AXES[d_start], goal, _AXES[d_out],
                        radius_si=radius, bend_bound=False,
                        max_states=100_000)
                    pts = ref.points_si
                    legs = [math.dist(pts[k], pts[k + 1])
                            for k in range(len(pts) - 1)]
                    d_arr = d_out ^ 1
                    for k in range(len(pts) - 1):
                        turns = len(pts) - 2 if k == 0 else len(pts) - 1 - k
                        rest = sum(legs[k:]) + turns * bend_cost
                        if k == 0:
                            d_in = None
                        else:
                            vec = [b - a for a, b in zip(pts[k - 1], pts[k])]
                            ax = max(range(3), key=lambda i: abs(vec[i]))
                            d_in = 2 * ax + (vec[ax] < 0.0)
                        manh = sum(abs(a - b) for a, b in zip(pts[k], goal))
                        h = manh + _paid_bends(
                            pts[k], d_in, goal, d_arr, d_start) * bend_cost
                        assert h <= rest + 1e-9, (d_start, d_out, goal, k)
                        checked += 1
        assert checked > 300

    @pytest.mark.timing
    def test_twenty_random_scenes_each_under_one_second(self):
        times = []
        for seed in range(20):
            kwargs = _random_cube_scene(seed)
            t0 = time.perf_counter()
            route_line(**kwargs)
            times.append(time.perf_counter() - t0)
        assert max(times) < 1.0
        assert sum(times) < 20.0


@pytest.mark.occ
def test_routed_pipe_run_builds_and_clears_the_wall():
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt
    from kenforma.export.step import FeatureEvaluator

    pipe = pipe_size(2, 40)
    radius = elbow_radius(2.0) * 0.0254
    gap = 0.01
    wall = ((0.5, -0.4, -0.4), (0.6, 0.4, 0.4))
    r = route_line((0, 0, 0), (1, 0, 0), (1.2, 0.3, 0), (-1, 0, 0),
                   radius_si=radius, obstacles_si=[wall],
                   clearance_si=pipe.OD * 0.0254 / 2 + gap)
    part = Part(name='routed', material=Material.steel(),
                units=UnitSystem(length=mm, angle=degree))
    part.pipe_run([tuple(c * 1000.0 * mm for c in p) for p in r.points_si],
                  pipe, name='Run')
    _, shapes = FeatureEvaluator(part).evaluate()
    props = GProp_GProps()
    brepgprop.VolumeProperties(shapes[0], props)
    rmm = radius * 1000.0
    length = r.length_si * 1000.0 - r.bends * (2 * rmm - rmm * math.pi / 2)
    area = math.pi / 4 * ((pipe.OD * 25.4) ** 2 - (pipe.ID * 25.4) ** 2)
    assert math.isclose(props.Mass(), area * length, rel_tol=1e-6)
    box = BRepPrimAPI_MakeBox(
        gp_Pnt(*(c * 1000.0 for c in wall[0])),
        gp_Pnt(*(c * 1000.0 for c in wall[1]))).Shape()
    dist = BRepExtrema_DistShapeShape(shapes[0], box)
    assert dist.IsDone()
    assert dist.Value() >= gap * 1000.0 - 1e-6


class TestZeroSpanAwayFromZero:
    # #4587 KR-A N2: a box written 2 nm thick is refused wherever it sits,
    # not only when its subtraction lands exactly on 2e-9.
    @pytest.mark.parametrize('lo', [0.5, -0.5, 1.0, 3.9, 100.0])
    def test_two_nm_box_is_refused(self, lo):
        box = ((lo, -1.0, -1.0), (lo + 2e-9, 1.0, 1.0))
        with pytest.raises(RouteError) as err:
            route_line((0, 0, 0), (1, 0, 0), (1, 0, 0), (-1, 0, 0),
                       radius_si=R, obstacles_si=[box])
        assert err.value.code == 'obstacle'
        assert 'zero-thickness' in str(err.value)

    @pytest.mark.parametrize('lo', [0.5, 3.9])
    def test_two_and_a_half_nm_box_is_accepted(self, lo):
        box = ((lo, -1.0, -1.0), (lo + 2.5e-9, 1.0, 1.0))
        assert _boxes([box], 0.0) == [box]
