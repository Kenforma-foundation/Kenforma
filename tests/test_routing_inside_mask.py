"""route_line's inside mask: bisect fill == every-node _inside test.

The 2026-11-29 field report (15-line hydraulic bay) spent 1.5-3 s per
line building the mask in an n0*n1*n2*boxes Python loop before any
search. ``_inside_mask`` must mark exactly the same nodes, and
route_line must return the same route, error code and pop count.
"""
from __future__ import annotations

import heapq
import random

import pytest

import kenforma.routing.router as R
from kenforma.routing.weldment import RouteError


def _oracle(axes, boxes):
    xs, ys, zs = axes
    mask = bytearray(len(xs) * len(ys) * len(zs))
    n1, n2 = len(ys), len(zs)
    for i, x in enumerate(xs):
        for j, y in enumerate(ys):
            for k, z in enumerate(zs):
                if any(R._inside((x, y, z), b) for b in boxes):
                    mask[(i * n1 + j) * n2 + k] = 1
    return mask


def _axis(rng, edges):
    vals = {rng.uniform(-1.0, 2.0) for _ in range(rng.randint(1, 14))}
    for e in edges:            # planes on, and 1 nm either side of, faces
        for dv in (-2e-9, -R._TOL_SI, 0.0, R._TOL_SI, 2e-9):
            if rng.random() < 0.4:
                vals.add(e + dv)
    return R._merge(vals)


@pytest.mark.parametrize('seed', range(60))
def test_mask_matches_every_node_inside_test(seed):
    rng = random.Random(seed)
    boxes = []
    for _ in range(rng.randint(0, 7)):
        lo = [rng.uniform(-0.5, 1.5) for _ in range(3)]
        hi = [v + rng.choice((rng.uniform(0.0, 0.8), 0.0, 1.5e-9)) for v in lo]
        boxes.append((tuple(lo), tuple(hi)))
    axes = [_axis(rng, [b[0][k] for b in boxes] + [b[1][k] for b in boxes])
            for k in range(3)]
    assert R._inside_mask(axes, boxes) == _oracle(axes, boxes)


def test_mask_never_calls_per_node_inside(monkeypatch):
    def boom(*_a, **_k):
        raise AssertionError('per-node _inside call in _inside_mask')
    monkeypatch.setattr(R, '_inside', boom)
    axes = [[i * 0.01 for i in range(150)]] * 3
    boxes = [((0.1, 0.1, 0.1), (0.9, 0.9, 0.9)), ((1.0, 0.0, 0.0), (1.4, 1.4, 0.5))]
    mask = R._inside_mask(axes, boxes)
    assert len(mask) == 150 ** 3 and 0 < sum(mask) < 150 ** 3


# Slim copy of the synthetic field-report bay (mm, centre/size).
_COMP = {
    'PUMP-L': ((150, 110, 90), (170, 130, 150)),
    'MOTOR': ((392, 120, 80), (180, 150, 80)),
    'COOLER-S': ((392, 40, 380), (340, 60, 200)),
    'COOLER-N': ((392, 560, 380), (340, 60, 200)),
    'VALVE-L': ((140, 470, 110), (130, 100, 110)),
    'VALVE-R': ((644, 470, 110), (130, 100, 110)),
    'SPINE': ((392, 300, 147.2), (300, 80, 80)),
    'TK-101': ((140, 340, 135.7), (200, 150, 130)),
    'FL-102': ((392, 300, 380), (110, 110, 120)),
}


def _face(c, axis, sign, off=(0, 0, 0)):
    (cx, cy, cz), s = _COMP[c]
    p = [cx + off[0], cy + off[1], cz + off[2]]
    p[axis] = (cx, cy, cz)[axis] + sign * s[axis] / 2
    n = [0, 0, 0]
    n[axis] = sign
    return tuple(v / 1000 for v in p), tuple(n)


_BOXES = [tuple(tuple((v + sg * h / 2) / 1000 for v, h in zip(c, s))
                for sg in (-1, 1)) for c, s in _COMP.values()]
_LINES = [   # (src, dst, R mm, OD mm): one routes, three hit the budget, one blocked
    (_face('VALVE-L', 2, 1), _face('FL-102', 1, 1, (-30, 0, 0)), 50, 20),
    (_face('VALVE-R', 2, 1), _face('FL-102', 1, -1, (30, 0, 0)), 50, 20),
    (_face('PUMP-L', 0, 1, (0, 0, 50)), _face('SPINE', 0, -1), 65, 25),
    (_face('FL-102', 0, -1), _face('COOLER-S', 1, 1, (-120, 0, 0)), 50, 25),
    (_face('TK-101', 1, -1, (-40, 0, -20)), _face('PUMP-L', 1, 1, (0, 0, 20)),
     85, 38),
]


def _run(line):
    (p, pn), (q, qn), r, od = line
    pops = [0]
    real = heapq.heappop

    def count(h):
        pops[0] += 1
        return real(h)
    R.heapq.heappop = count
    try:
        try:
            rs = R.route_line(p, pn, q, qn, radius_si=r / 1000,
                              obstacles_si=_BOXES,
                              clearance_si=od / 2000 + 0.005, stub_si=0.03,
                              max_states=2_000)
            out = ('ok', rs)
        except RouteError as e:
            out = (e.code, str(e))
    finally:
        R.heapq.heappop = real
    return out, pops[0]


@pytest.mark.parametrize('idx', range(len(_LINES)))
def test_field_bay_routes_identical_to_oracle_mask(idx, monkeypatch):
    got = _run(_LINES[idx])
    monkeypatch.setattr(R, '_inside_mask', _oracle)
    want = _run(_LINES[idx])
    assert got == want


def test_field_bay_outcomes_pinned():
    runs = [_run(line) for line in _LINES]
    assert [out[0] for out, _ in runs] == [
        'ok', 'search_limit', 'search_limit', 'search_limit', 'no_route']
    assert runs[0][0][1].bends == 2 and runs[0][1] == 4
    assert runs[4][1] == 1        # start leg blocked: fails at the first pop


def test_route_line_masks_every_obstacle(monkeypatch):
    seen = []
    real = R._inside_mask

    def spy(axes, boxes):
        seen.append(len(boxes))
        return real(axes, boxes)
    monkeypatch.setattr(R, '_inside_mask', spy)
    _run(_LINES[0])
    assert seen == [len(_BOXES)]
