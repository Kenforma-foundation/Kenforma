"""Pipe-routing M4: ``route_lines`` routes several lines that clear each other.

Planner l39_620 (pipe-routing plan Stage 3, multi-line sequencing). The
clearance check here does not use the router's boxes: it samples each
filleted centerline (straight legs between tangent points plus a
quarter-circle arc at every bend) and measures point distances.
"""

import itertools
import math
import random

import pytest

import kenforma.routing.router as router
from kenforma.routing.router import LineSpec, route_line, route_lines
from kenforma.routing.weldment import RouteError

DIRS = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1)]


def _samples(route, step=0.005):
    """Points along the filleted centerline (independent of the router)."""
    pts, r = route.points_si, route.radius_si
    ends = [(pts[0], pts[0])]
    out = []
    for a, c, b in zip(pts, pts[1:], pts[2:]):
        ui = [(c[k] - a[k]) / math.dist(a, c) for k in range(3)]
        uo = [(b[k] - c[k]) / math.dist(c, b) for k in range(3)]
        ctr = [c[k] - r * ui[k] + r * uo[k] for k in range(3)]
        n = max(8, int(r * math.pi / 2 / step))
        for j in range(n + 1):
            t = j / n * math.pi / 2
            out.append(tuple(ctr[k] + r * (-math.cos(t) * uo[k]
                                           + math.sin(t) * ui[k])
                             for k in range(3)))
        ends.append((tuple(c[k] - r * ui[k] for k in range(3)),
                     tuple(c[k] + r * uo[k] for k in range(3))))
    ends.append((pts[-1], pts[-1]))
    for (_s0, a), (b, _e1) in zip(ends, ends[1:]):
        n = max(1, int(math.dist(a, b) / step))
        out += [tuple(a[k] + (b[k] - a[k]) * j / n for k in range(3))
                for j in range(n + 1)]
    return out


def _min_gap(ra, rb):
    sa, sb = _samples(ra), _samples(rb)
    return min(math.dist(p, q) for p in sa for q in sb)


def _crossing():
    big = LineSpec((0, 0, 0), (1, 0, 0), (2, 0, 0), (-1, 0, 0), 0.1, 0.1)
    small = LineSpec((1, -1, 0), (0, 1, 0), (1, 1, 0), (0, -1, 0), 0.1, 0.05)
    return big, small


def test_samples_follow_the_arc():
    """Guard: the sampler puts a 90-degree bend on its fillet circle."""
    r = route_line((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, -1, 0), radius_si=0.2)
    assert r.bends == 1
    corner = r.points_si[1]
    centre = (corner[0] - 0.2, corner[1] + 0.2, 0.0)
    near = [p for p in _samples(r)
            if p[0] > corner[0] - 0.2 + 1e-6 and p[1] < corner[1] + 0.2 - 1e-6]
    assert near and all(math.dist(p, centre) == pytest.approx(0.2, abs=1e-9)
                        for p in near)


def test_largest_od_routes_straight_and_results_come_back_in_input_order():
    big, small = _crossing()
    for lines in ([big, small], [small, big]):
        got = dict(zip(lines, route_lines(lines)))
        assert got[big].bends == 0
        assert got[big].length_si == pytest.approx(2.0)
        assert got[small].bends > 0
        assert _min_gap(got[big], got[small]) >= 0.075 - 1e-9


def test_priority_breaks_an_od_tie_then_input_order():
    big, small = _crossing()
    a = big
    b = small._replace(od_si=0.1)
    plain = route_lines([a, b])
    assert plain[0].bends == 0 and plain[1].bends > 0
    favoured = route_lines([a, b._replace(priority=1.0)])
    assert favoured[1].bends == 0 and favoured[0].bends > 0
    swapped = route_lines([b, a])
    assert swapped[0].bends == 0 and swapped[1].bends > 0


def test_gap_widens_the_pipe_to_pipe_clearance():
    big, small = _crossing()
    for gap in (0.0, 0.03, 0.1):
        r_big, r_small = route_lines([big, small], gap_si=gap)
        assert _min_gap(r_big, r_small) >= 0.075 + gap - 1e-9


def test_one_line_equals_route_line_with_half_od_plus_gap():
    box = ((0.8, -0.3, -0.3), (1.2, 0.3, 0.3))
    big, _small = _crossing()
    (got,) = route_lines([big], obstacles_si=[box], gap_si=0.02)
    want = route_line(big.start_si, big.start_dir, big.end_si, big.end_dir,
                      radius_si=0.1, obstacles_si=[box], clearance_si=0.07)
    assert got == want


def test_empty_input_routes_nothing():
    assert route_lines([]) == ()


def test_envelope_holds_the_whole_pipe():
    """Every sampled point of a bent pipe, grown by its radius, is boxed."""
    r = route_line((0, 0, 0), (1, 0, 0), (1, 1, 1), (0, 0, -1),
                   radius_si=0.2)
    assert r.bends >= 2
    half = 0.01
    boxes = router._envelope(r, half)
    for p in _samples(r, 0.002):
        assert any(all(lo[k] + half - 1e-12 <= p[k] <= hi[k] - half + 1e-12
                       for k in range(3)) for lo, hi in boxes), p



def test_envelope_follows_the_arc_not_the_corner():
    """Andrew (2026-11-29): "Use a tighter envelope that follows the actual
    bend arc". One box per leg between tangent points, two per bend; the
    sharp corner is outside every box and each arc box stays near the arc."""
    r = route_line((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, -1, 0), radius_si=0.3)
    assert r.bends == 1
    half = 0.01
    boxes = router._envelope(r, half)
    assert len(boxes) == 2 + 2
    corner = r.points_si[1]
    assert not any(all(lo[k] <= corner[k] <= hi[k] for k in range(3))
                   for lo, hi in boxes)
    centre = (0.7, 0.3, 0.0)
    arcs = [(lo, hi) for lo, hi in boxes
            if lo[0] >= 0.7 - half - 1e-12 and hi[1] <= 0.3 + half + 1e-12]
    assert len(arcs) == 2
    for lo, hi in arcs:
        for far in itertools.product(*zip(lo, hi)):
            assert math.dist(far, centre) <= 0.3 * 1.225 + half * math.sqrt(3)


def _square_envelope(route, half):
    """The superseded cover: legs to the corner plus the bend's square."""
    pts, radius = route.points_si, route.radius_si
    out = [(tuple(min(a[k], b[k]) - half for k in range(3)),
            tuple(max(a[k], b[k]) + half for k in range(3)))
           for a, b in zip(pts, pts[1:])]
    for a, c, b in zip(pts, pts[1:], pts[2:]):
        ends = [tuple(c[k] + (o[k] - c[k]) * radius / math.dist(c, o)
                      for k in range(3)) for o in (a, b)]
        out.append((tuple(min(c[k], *(e[k] for e in ends)) - half
                          for k in range(3)),
                    tuple(max(c[k], *(e[k] for e in ends)) + half
                          for k in range(3))))
    return out


def _tight_pair():
    """Line 1 turns inside line 0's corner square but outside its arc.

    The boxes leave line 0 one way round (out +x, up into its end port) and
    line 1 one channel (in from +x at y = 0, down a slot at x = 0.99)."""
    big = LineSpec((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, -1, 0), 0.3, 0.06)
    small = LineSpec((2.3, 0, 0), (-1, 0, 0), (0.99, -1, 0), (0, 1, 0),
                     0.05, 0.04)
    boxes = [((-1, 1.1, -0.2), (3, 1.5, 0.2)),
             ((-1, -1.5, -0.2), (3, -1.1, 0.2)),
             ((-1, -1.5, -0.2), (-0.4, 1.5, 0.2)),
             ((2.4, -1.5, -0.2), (3, 1.5, 0.2)),
             ((1.06, 0.05, -0.2), (2.5, 1.5, 0.2)),
             ((-0.5, 0.05, -0.2), (0.6, 1.5, 0.2)),
             ((-0.5, -1.5, -0.2), (0.5, -0.05, 0.2)),
             ((0.5, -1, -0.2), (0.96, -0.1, 0.2)),
             ((1.07, -1, -0.2), (2.5, -0.03, 0.2)),
             ((-0.5, -1.5, 0.06), (2.5, 1.5, 1)),
             ((-0.5, -1.5, -1), (2.5, 1.5, -0.06))]
    return [big, small], boxes


def test_tight_pair_the_square_refused_now_routes(monkeypatch):
    lines, boxes = _tight_pair()
    big, small = route_lines(lines, obstacles_si=boxes)
    assert big.bends == 1 and small.bends == 1
    assert _min_gap(big, small) >= 0.05 - 1e-9
    square = big.points_si[1]
    assert abs(small.points_si[1][0] - square[0]) < 0.3
    assert abs(small.points_si[1][1] - square[1]) < 0.3
    monkeypatch.setattr(router, '_envelope', _square_envelope)
    with pytest.raises(RouteError) as err:
        route_lines(lines, obstacles_si=boxes)
    assert err.value.code == 'no_route'


def test_ports_too_close_are_refused_up_front():
    a = LineSpec((0, 0, 0), (1, 0, 0), (2, 0, 0), (-1, 0, 0), 0.1, 0.1)
    b = LineSpec((0.05, 0, 0.04), (0, 0, 1), (1, 1, 1), (0, 0, 1), 0.1, 0.05)
    with pytest.raises(RouteError) as err:
        route_lines([a, b])
    assert err.value.code == 'point'
    assert str(err.value).startswith("route_lines: line 0: a port sits within line 1's")


@pytest.mark.parametrize('od, code', [(0.0, 'length'), (-0.1, 'length'),
                                      (float('nan'), 'length')])
def test_bad_od_names_the_line(od, code):
    big, small = _crossing()
    with pytest.raises(RouteError) as err:
        route_lines([big, small._replace(od_si=od)])
    assert err.value.code == code
    assert 'line 1' in str(err.value)


def test_bad_gap_and_priority_are_refused():
    big, small = _crossing()
    with pytest.raises(RouteError) as err:
        route_lines([big, small], gap_si=-0.01)
    assert err.value.code == 'length'
    with pytest.raises(RouteError) as err:
        route_lines([big, small._replace(priority='high')])
    assert 'line 1' in str(err.value)


def test_a_line_with_no_route_is_named_after_one_retry(monkeypatch):
    big, small = _crossing()
    calls = []
    real = route_line

    def fake(*args, **kw):
        calls.append(kw['clearance_si'])
        if kw['clearance_si'] == pytest.approx(0.025):
            raise RouteError('route_line: no route.', code='no_route')
        return real(*args, **kw)

    monkeypatch.setattr(router, 'route_line', fake)
    with pytest.raises(RouteError) as err:
        route_lines([big, small])
    assert err.value.code == 'no_route'
    assert str(err.value).startswith('route_lines: line 1: ')
    # big, small (fails), then small first again (fails): no third try.
    assert calls == [pytest.approx(0.05), pytest.approx(0.025),
                     pytest.approx(0.025)]


def test_rip_up_routes_the_failed_line_first(monkeypatch):
    big, small = _crossing()
    seen = []
    real = route_line

    def fake(*args, **kw):
        seen.append(kw['clearance_si'])
        if len(seen) == 2:          # small, routed after big
            raise RouteError('route_line: no route.', code='no_route')
        return real(*args, **kw)

    monkeypatch.setattr(router, 'route_line', fake)
    r_big, r_small = route_lines([big, small])
    assert seen == [pytest.approx(0.05), pytest.approx(0.025),
                    pytest.approx(0.025), pytest.approx(0.05)]
    assert r_small.bends == 0 and r_big.bends > 0
    assert _min_gap(r_big, r_small) >= 0.075 - 1e-9


def test_search_limit_is_not_retried(monkeypatch):
    big, small = _crossing()
    calls = []

    def fake(*args, **kw):
        calls.append(1)
        raise RouteError('route_line: limit.', code='search_limit')

    monkeypatch.setattr(router, 'route_line', fake)
    with pytest.raises(RouteError) as err:
        route_lines([big, small])
    assert err.value.code == 'search_limit' and len(calls) == 1
    assert 'line 0' in str(err.value)


def _scene(seed, n_lines):
    rng = random.Random(seed)

    def c():
        return tuple(rng.randint(0, 6) * 0.1 for _ in range(3))

    boxes = []
    for _ in range(rng.randint(0, 3)):
        lo = [rng.randint(0, 5) for _ in range(3)]
        hi = [x + rng.randint(1, 2) for x in lo]
        boxes.append((tuple(x * 0.1 for x in lo), tuple(x * 0.1 for x in hi)))
    ods = (0.1, 0.04, 0.06)[:n_lines]
    lines = [LineSpec(c(), rng.choice(DIRS), c(), rng.choice(DIRS), 0.1, od)
             for od in ods]
    return lines, boxes, rng.choice([0.0, 0.02])


# Seeds 51, 68 and 79 put a port where an earlier pipe would run without
# the port-stub reservations.
@pytest.mark.parametrize('seed', [*range(40), 51, 68, 79])
def test_random_scenes_keep_every_pair_apart(seed):
    lines, boxes, gap = _scene(seed, 2)
    if any(line.start_si == line.end_si for line in lines):
        pytest.skip('a line starts on its end')
    try:
        routes = route_lines(lines, obstacles_si=boxes, gap_si=gap,
                             max_states=20_000)
    except RouteError as err:
        assert err.code in ('no_route', 'search_limit', 'point')
        return
    for i, j in itertools.combinations(range(len(lines)), 2):
        need = (lines[i].od_si + lines[j].od_si) / 2 + gap
        assert _min_gap(routes[i], routes[j]) >= need - 0.006


def test_random_scenes_mostly_route():
    """Guard: the sweep above is not passing on refusals alone."""
    ok = 0
    for seed in range(40):
        lines, boxes, gap = _scene(seed, 2)
        try:
            route_lines(lines, obstacles_si=boxes, gap_si=gap,
                        max_states=20_000)
        except RouteError:
            continue
        ok += 1
    assert ok >= 25
