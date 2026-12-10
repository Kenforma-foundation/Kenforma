# SPDX-License-Identifier: AGPL-3.0-only
"""Small synthetic graphs and configs for unit tests (generic, made-up tags)."""

from __future__ import annotations

import random

from kenforma.pid.layoutopt.partopt.graph import W_CLASS, Edge, Graph, Node, make_graph


def graph(sheets, nodes, edges, zones=None, routes=None) -> Graph:
    """nodes: {tag: dict(pin=..., cur=..., area=..., pos=(x, y), kind='tag')}; edges: [(eid, line, u, v, cls)]."""
    N = {}
    for t, d in nodes.items():
        N[t] = Node(t, kind=d.get('kind', 'tag'), cur=d.get('cur'), pin=d.get('pin'),
                    pos=tuple(d.get('pos', (0.0, 0.0))), area=float(d.get('area', 100.0)))
    E = [Edge(eid, line, u, v, cls, W_CLASS.get(cls, 1.0)) for eid, line, u, v, cls in edges]
    return make_graph(list(sheets), N, E, zones=zones, routes=routes)


def cfg(sheets, cap=None, fill=1.0, move=0.0, flag=10.0, floor=0.0, groups=None, pins=None,
        locality=0.0, radius=None, gamma_len=0.0, seed=12345) -> dict:
    weights = {'flag': flag, 'gamma_len': gamma_len, 'len_ref_units': 200.0, 'move': move, 'locality': locality,
               'violation': 10.0}
    if radius is not None:
        weights['locality_radius_pt'] = radius
    capacity = {'page_pt': [2448.0, 1584.0], 'margin_pt': 36.0, 'title_block_pt': [0.0, 0.0],
                'mode': 'area', 'fill': fill, 'floor_frac': floor}
    if cap is not None:
        capacity['cap_pt2'] = cap
    return {'sheets': list(sheets), 'weights': weights, 'capacity': capacity,
            'pins': dict(pins or {}), 'groups': list(groups or []), 'seed': seed}


def random_graph(seed: int, n: int = 24, sheets=('1', '2', '3'), p_extra: float = 0.08, n_pins: int = 2):
    """A connected random graph: a spanning chain plus random chords, a few pins per sheet."""
    rng = random.Random(seed)
    tags = [f'XV-{1101 + i}' for i in range(n)]
    nodes = {t: {'area': float(rng.randint(50, 400)), 'pos': (float(rng.randint(0, 2000)), float(rng.randint(0, 1200)))}
             for t in tags}
    for si, s in enumerate(sheets):
        for j in range(n_pins):
            nodes[tags[(si * n // len(sheets) + j) % n]]['pin'] = s
    edges = []
    classes = ('process', 'process', 'tap', 'utility', 'signal')
    for i in range(1, n):
        j = rng.randrange(0, i)
        edges.append((f'C-{len(edges) + 1:04d}', f'L-{1100 + i // 3}', tags[j], tags[i], rng.choice(classes)))
    for i in range(n):
        for j in range(i + 1, n):
            if rng.random() < p_extra:
                edges.append((f'C-{len(edges) + 1:04d}', f'L-{1200 + len(edges)}', tags[i], tags[j],
                              rng.choice(classes)))
    return graph(sheets, nodes, edges)
