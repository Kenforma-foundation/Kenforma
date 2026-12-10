"""Pipe-routing M4: ``route_line`` cost equals a fine-grid brute force.

#4587 QA2 FU: every optimality probe so far shared the router's Hanan
lattice, and this reference found a hole in it: a bend's tangent square
can end on a grown box face, so the lattice also carries every grown face
+- ``radius_si`` (Andrew's ruling 10:44 CT Nov 29, with the default
``max_states`` raised to 60,000 so no scene that routed before stops). This reference does not use it. It is a plain Dijkstra over a
uniform grid (one cell per step, state = node, travel direction, leg
length so far, first-leg flag) written only from the module doc's
rules: legs run along world axes and stay out of every grown box's
inside, the first leg is at least ``stub + R`` before its first bend,
a middle leg at least ``2R`` (``R`` of each leg per bend), the last leg
at least ``stub + R``, each bend costs ``bend_cost_si`` and its
tangent-point square must clear every grown box. One rule is not in the
module doc and is taken from ``route_line`` itself: a single straight
leg with no bend needs only ``2 * stub``. Nothing from
``kenforma.routing.router`` except ``route_line`` is imported.

#4599 QA2 FU (rows ``bend_corner_clips_a_grown_box``,
``clearance_grows_the_box_in_the_way``, ``last_leg_keeps_stub_plus_radius``
and ``opposed_ports_need_the_exit_planes``): each fails if the router drops
the bend-square check, stops growing boxes by ``clearance_si``, drops the
last-leg minimum, or drops the port exit planes. Dropping the first-leg
offsets of the lattice planes or the end port's exit plane changed no
cost on 1,103 random scenes (stub and clearance up to 0.1 m, up to four
boxes), so no row here separates them.

Every scene coordinate, ``R``, ``stub`` and ``clearance`` is a whole
number of cells, so the grid holds every lattice node and the brute
force can only match or beat the router. Equal cost pins that the
lattice holds the optimum on these scenes. The grid also runs past the
router's working bounds, so a cheaper route outside them would fail.
Ports here sit outside every grown box (no own-equipment socket).
"""

import heapq
import inspect
import math
import random

import pytest

from kenforma.routing import elbow_radius
from kenforma.routing.router import RouteError, route_line

H = 0.05          # cell (m)
TOL = 1e-9

_DIRS = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def _cells(v):
    n = round(v / H)
    assert abs(n * H - v) < 1e-12, v
    return n


def _box_cells(box, grow):
    lo, hi = box
    return (tuple(_cells(c) - grow for c in lo),
            tuple(_cells(c) + grow for c in hi))


def _strict(c, lo, hi):
    return lo < c < hi


def _step_blocked(a, axis, sign, boxes):
    b = a[axis] + sign
    u0, u1 = min(a[axis], b), max(a[axis], b)
    for lo, hi in boxes:
        if all(_strict(a[k], lo[k], hi[k]) for k in range(3) if k != axis):
            if min(u1, hi[axis]) - max(u0, lo[axis]) > 0:
                return True
    return False


def _bend_blocked(c, d_in, d_out, r, boxes):
    a_in = next(k for k in range(3) if _DIRS[d_in][k])
    a_out = next(k for k in range(3) if _DIRS[d_out][k])
    flat = 3 - a_in - a_out
    s_in = _DIRS[d_in][a_in]
    s_out = _DIRS[d_out][a_out]
    span_in = sorted((c[a_in], c[a_in] - s_in * r))
    span_out = sorted((c[a_out], c[a_out] + s_out * r))
    for lo, hi in boxes:
        if not _strict(c[flat], lo[flat], hi[flat]):
            continue
        if (min(span_in[1], hi[a_in]) - max(span_in[0], lo[a_in]) > 0
                and min(span_out[1], hi[a_out]) - max(span_out[0],
                                                      lo[a_out]) > 0):
            return True
    return False


def brute_force_cost(start, start_dir, end, end_dir, *, radius, stub,
                     bend_cost, obstacles, clearance, pad):
    """Cheapest cost (m) on the cell grid, or None when there is none."""
    r, st, bc = _cells(radius), _cells(stub), _cells(bend_cost)
    g = _cells(clearance)
    boxes = [_box_cells(b, g) for b in obstacles]
    p = tuple(_cells(c) for c in start)
    q = tuple(_cells(c) for c in end)
    d0 = _DIRS.index(tuple(int(c) for c in start_dir))
    d_end = _DIRS.index(tuple(int(c) for c in end_dir))
    d_arr = d_end ^ 1
    pts = [p, q] + [c for b in boxes for c in b]
    lo_b = [min(c[k] for c in pts) - _cells(pad) for k in range(3)]
    hi_b = [max(c[k] for c in pts) + _cells(pad) for k in range(3)]
    first_min, mid_min, last_min = st + r, 2 * r, st + r
    cap = max(first_min, mid_min, last_min, 2 * st)
    start_state = (p, d0, 0, True)
    best = {start_state: 0}
    heap = [(0, 0, start_state)]
    tick = 1
    while heap:
        cost, _t, state = heapq.heappop(heap)
        if cost > best.get(state, math.inf):
            continue
        node, d, leg, first = state
        need = 2 * st if first else last_min
        if node == q and d == d_arr and leg >= need:
            return cost * H
        moves = [(d, leg, first, 0)]
        if leg >= (first_min if first else mid_min):
            for nd in range(6):
                if nd // 2 != d // 2 and not _bend_blocked(
                        node, d, nd, r, boxes):
                    moves.append((nd, 0, False, bc))
        for nd, nleg, nfirst, extra in moves:
            axis = nd // 2
            sign = _DIRS[nd][axis]
            if _step_blocked(node, axis, sign, boxes):
                continue
            nxt = list(node)
            nxt[axis] += sign
            if not lo_b[axis] <= nxt[axis] <= hi_b[axis]:
                continue
            key = (tuple(nxt), nd, min(nleg + 1, cap), nfirst)
            new = cost + extra + 1
            if new < best.get(key, math.inf):
                best[key] = new
                heapq.heappush(heap, (new, tick, key))
                tick += 1
    return None


# (name, start, start_dir, end, end_dir, radius, stub, bend_cost,
#  clearance, obstacles)
SCENES = [
    ('l_run_past_a_corner_box', (0.0, 0.0, 0.0), (1, 0, 0),
     (0.6, 0.5, 0.0), (0, 1, 0), 0.05, 0.0, 0.1, 0.0,
     [((0.2, 0.1, -0.2), (0.4, 0.3, 0.2))]),
    ('offset_through_a_gap_in_3d', (0.0, 0.0, 0.0), (0, 0, 1),
     (0.4, 0.3, 0.5), (0, 0, -1), 0.05, 0.0, 0.15, 0.05,
     [((-0.2, -0.2, 0.2), (0.15, 0.6, 0.3)),
      ((0.25, -0.2, 0.2), (0.6, 0.6, 0.3))]),
    # The four below are seeds 4, 20, 49 and 0 of the Planner r1450_
    # tiny-scene probe; each turns a lattice or bend-cost mutant red.
    ('same_way_ports_need_two_mid_legs', (0.15, 0.2, 0.05), (1, 0, 0),
     (0.3, 0.35, 0.1), (1, 0, 0), 0.05, 0.0, 0.25, 0.05, []),
    ('free_bend_cost_offset', (0.1, 0.2, 0.05), (0, -1, 0),
     (0.25, 0.1, 0.0), (0, -1, 0), 0.05, 0.0, 0.0, 0.0,
     [((0.35, 0.35, 0.3), (0.4, 0.4, 0.4)),
      ((0.25, 0.25, 0.3), (0.3, 0.4, 0.45))]),
    ('three_boxes_round_a_shelf', (0.05, 0.25, 0.3), (0, 0, 1),
     (0.05, 0.25, 0.4), (1, 0, 0), 0.05, 0.0, 0.1, 0.0,
     [((0.0, 0.15, 0.2), (0.15, 0.25, 0.3)),
      ((0.0, 0.15, 0.1), (0.05, 0.25, 0.25)),
      ((0.3, 0.25, 0.25), (0.4, 0.4, 0.35))]),
    ('u_back_under_a_box', (0.3, 0.3, 0.0), (0, -1, 0),
     (0.2, 0.4, 0.35), (0, 1, 0), 0.05, 0.05, 0.1, 0.0,
     [((0.2, 0.1, 0.05), (0.35, 0.2, 0.2))]),
    # Seed 79: the bend square ends one radius off a box face. Before the
    # face +- R planes the router paid 0.8 here.
    ('bend_square_one_radius_off_a_box_face', (0.1, 0.35, 0.25), (0, 0, -1),
     (0.1, 0.15, 0.15), (0, 0, -1), 0.05, 0.05, 0.05, 0.0,
     [((0.0, 0.15, 0.05), (0.15, 0.25, 0.2)),
      ((0.2, 0.1, 0.3), (0.3, 0.25, 0.4))]),
    # Seed 79 mirrored in z: the bend square ends one radius below a face.
    ('bend_square_one_radius_below_a_box_face', (0.1, 0.35, 0.15),
     (0, 0, 1), (0.1, 0.15, 0.25), (0, 0, 1), 0.05, 0.05, 0.05, 0.0,
     [((0.0, 0.15, 0.2), (0.15, 0.25, 0.35)),
      ((0.2, 0.1, 0.0), (0.3, 0.25, 0.1))]),
    ('u_turn_round_a_wall', (0.0, 0.0, 0.0), (1, 0, 0),
     (0.0, 0.4, 0.0), (-1, 0, 0), 0.05, 0.05, 0.1, 0.0,
     [((-0.2, 0.15, -0.15), (0.2, 0.25, 0.15))]),
    # #4599 QA2 LOW FUs: one row per router rule the rows above did not
    # reach (seeds 103, 74, 252 and 260 of the Planner r1471_ wider probe:
    # stub, clearance 0-0.1 m, 0-4 boxes). Each turns its rule's mutant
    # red: corner check dropped, clearance not grown, last leg below
    # stub + R, port exit planes dropped.
    ('bend_corner_clips_a_grown_box', (0.25, 0.25, 0.0), (0, 1, 0),
     (0.4, 0.15, 0.35), (-1, 0, 0), 0.05, 0.1, 0.25, 0.1,
     [((0.2, 0.25, 0.1), (0.35, 0.4, 0.2))]),
    ('clearance_grows_the_box_in_the_way', (0.05, 0.3, 0.15), (0, 1, 0),
     (0.05, 0.05, 0.3), (0, 0, -1), 0.05, 0.0, 0.05, 0.1,
     [((0.1, 0.15, 0.25), (0.25, 0.3, 0.35))]),
    ('last_leg_keeps_stub_plus_radius', (0.4, 0.25, 0.0), (0, 1, 0),
     (0.35, 0.15, 0.0), (-1, 0, 0), 0.05, 0.1, 0.0, 0.1, []),
    ('opposed_ports_need_the_exit_planes', (0.15, 0.3, 0.1), (0, 0, 1),
     (0.3, 0.25, 0.35), (0, 0, -1), 0.05, 0.1, 0.1, 0.0, []),
]


@pytest.mark.parametrize('scene', SCENES, ids=[s[0] for s in SCENES])
def test_route_cost_equals_fine_grid_brute_force(scene):
    _name, p, dp, q, dq, radius, stub, bc, clear, boxes = scene
    route = route_line(p, dp, q, dq, radius_si=radius, obstacles_si=boxes,
                       clearance_si=clear, stub_si=stub, bend_cost_si=bc)
    got = route.length_si + route.bends * bc
    pad = 2.0 * (stub + 2.0 * radius) + 0.3
    ref = brute_force_cost(p, dp, q, dq, radius=radius, stub=stub,
                           bend_cost=bc, obstacles=boxes, clearance=clear,
                           pad=pad)
    assert ref is not None
    assert got == pytest.approx(ref, abs=TOL)
    assert route.bends >= 1


def test_brute_force_sees_a_cheaper_route_than_a_forced_detour():
    """The reference is not vacuous: a wall makes it pay for a detour."""
    p, q = (0.0, 0.0, 0.0), (0.7, 0.0, 0.0)
    free = brute_force_cost(p, (1, 0, 0), q, (-1, 0, 0), radius=0.05,
                            stub=0.05, bend_cost=0.1, obstacles=[],
                            clearance=0.0, pad=0.3)
    walled = brute_force_cost(
        p, (1, 0, 0), q, (-1, 0, 0), radius=0.05, stub=0.05, bend_cost=0.1,
        obstacles=[((0.3, -0.1, -0.1), (0.4, 0.1, 0.1))], clearance=0.0,
        pad=0.3)
    assert free == pytest.approx(0.7, abs=TOL)
    assert walled > free + 0.1


@pytest.mark.parametrize('name', [
    'bend_square_one_radius_off_a_box_face',
    'bend_square_one_radius_below_a_box_face'])
def test_bend_square_scenes_cost_the_grid_optimum(name):
    """Seed 79 and its z mirror at the literal optimum 0.7 (was 0.8)."""
    _name, p, dp, q, dq, radius, stub, bc, clear, boxes = next(
        s for s in SCENES if s[0] == name)
    route = route_line(p, dp, q, dq, radius_si=radius, obstacles_si=boxes,
                       clearance_si=clear, stub_si=stub, bend_cost_si=bc)
    assert route.length_si + route.bends * bc == pytest.approx(0.7, abs=TOL)


# QA2 #4587 driver scenes (r1419_ evidence driver.py): seed 26 (port in
# its own equipment box, 4 m reach) and seed 40 (the scene that needs more
# than 50,000 states once the face +- R planes are in).
QA2_SEED_26 = dict(
    start_si=(0.15, 0.15, 0.15), start_dir=(0, 0, -1),
    end_si=(0.9226756652469925, 3.008032745386365, 1.0258529107661536),
    end_dir=(0, -1, 0), radius_si=0.05,
    obstacles_si=[((1.6271109423227494, 1.995247453356527,
                    0.6219791111490456),
                   (2.392930241805213, 2.42932515678193, 1.233098972888744)),
                  ((-0.05, -0.05, 0.15), (0.35, 0.35, 0.35))],
    clearance_si=0.03, stub_si=0.02)
QA2_SEED_40 = dict(
    start_si=(0.47398836163349023, 2.000370210932187, 2.374790311331686),
    start_dir=(-1, 0, 0),
    end_si=(0.15, 1.287557056159646, 0.571466110656684), end_dir=(0, 0, -1),
    radius_si=0.03,
    obstacles_si=[((0.2573236647361686, 0.7083670630768266,
                    1.931224105855645),
                   (0.8223467788543999, 0.8982277216733298,
                    2.2750965687689133)),
                  ((1.7835487733619566, 0.9933719968346792,
                    0.2515376474670565),
                   (2.4, 1.1842838482222713, 0.8004239029502984)),
                  ((1.3152437424124526, 1.0291989470259684,
                    1.9315732948162958),
                   (1.5388304682636522, 1.552520370848974,
                    2.1110959356355745)),
                  ((1.9380760191761222, 0.4606519327042202,
                    1.1234934778915229),
                   (2.4, 1.1789267330575788, 1.2917898111834294))],
    clearance_si=0.01, stub_si=0.05, bend_cost_si=0.0)


def test_qa2_seed_26_takes_the_cheaper_route():
    route = route_line(**QA2_SEED_26)
    got = route.length_si + route.bends * 2.0 * 0.05
    assert got == pytest.approx(4.966561321399511, abs=TOL)   # was 5.006561


def test_default_max_states_is_sixty_thousand():
    default = inspect.signature(route_line).parameters['max_states'].default
    assert default == 60_000


def test_qa2_seed_40_still_routes_at_the_default_limit():
    route = route_line(**QA2_SEED_40)
    assert route.length_si == pytest.approx(3.0001257170810334, abs=TOL)


def test_face_radius_planes_fall_back_when_an_axis_hits_the_cap():
    """K1: stub>0 face±R planes used to refuse a 33-box 8x8x4 m room.

    NPS 2 LR elbow, stub 0.05 m, clearance 0.04 m. On 565ea5bc the
    x-axis had 414 merged planes and ``route_line`` raised
    ``search_limit``; without the face±R extras it has 348 and the
    scene routes. 32 boxes already refused on that head; 33 is the
    smallest count in the 33–38 window.
    """
    radius = elbow_radius(2.0) * 0.0254
    n = 33
    boxes = [((0.4 + i * (7.0 / n), 6.0, 2.5),
              (0.4 + i * (7.0 / n) + 0.12, 6.6, 3.2))
             for i in range(n)]
    route = route_line(
        (0.15, 0.15, 0.15), (1, 0, 0),
        (7.85, 7.85, 3.85), (-1, 0, 0),
        radius_si=radius, obstacles_si=boxes,
        clearance_si=0.04, stub_si=0.05)
    assert route.bends >= 1
    assert route.length_si == pytest.approx(19.1, abs=TOL)


def _tiny_scene(seed):
    """Planner r1450_ probe scene: 0.4 m cube, 0-3 boxes, cell-aligned."""
    rng = random.Random(seed)

    def coord():
        return rng.randint(0, 8) * H

    p = (coord(), coord(), coord())
    q = (coord(), coord(), coord())
    if p == q:
        return None
    dp, dq = rng.choice(_DIRS), rng.choice(_DIRS)
    stub = rng.choice([0.0, 0.05])
    bc = rng.choice([0.0, 0.05, 0.1, 0.25])
    clear = rng.choice([0.0, 0.05])
    boxes = []
    for _ in range(rng.randint(0, 3)):
        lo = [rng.randint(0, 7) for _ in range(3)]
        hi = [c + rng.randint(1, 3) for c in lo]
        boxes.append((tuple(c * H for c in lo), tuple(c * H for c in hi)))

    def socket(pt):
        return any(all(lo[k] - clear + TOL < pt[k] < hi[k] + clear - TOL
                       for k in range(3)) for lo, hi in boxes)

    if socket(p) or socket(q):
        return None
    return p, dp, q, dq, stub, bc, clear, boxes


@pytest.mark.slow
@pytest.mark.parametrize('seed', range(240))
def test_tiny_scene_sweep_matches_brute_force(seed):
    scene = _tiny_scene(seed)
    if scene is None:
        pytest.skip('ports coincide or sit in a box')
    p, dp, q, dq, stub, bc, clear, boxes = scene
    ref = brute_force_cost(p, dp, q, dq, radius=0.05, stub=stub,
                           bend_cost=bc, obstacles=boxes, clearance=clear,
                           pad=0.5)
    try:
        route = route_line(p, dp, q, dq, radius_si=0.05, obstacles_si=boxes,
                           clearance_si=clear, stub_si=stub, bend_cost_si=bc)
    except RouteError as err:
        assert ref is None, (err.code, ref)
        assert err.code == 'no_route'
        return
    assert ref is not None
    got = route.length_si + route.bends * bc
    assert got == pytest.approx(ref, abs=TOL)
