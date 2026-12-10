# SPDX-License-Identifier: AGPL-3.0-only
"""Physical sheet-boundary crossings of each edge's routed stroke (pass-through aware).

The route of an edge is its polyline in the unsplit source drawing
(``Graph.routes``). It is sampled every ``STEP`` pt. The sheet along the
route is the zone at each interior sample (nearest zone seed); the two ends
carry the *assigned* sheets of the end tags. Every change of sheet along
``[a_u] + interior + [a_v]`` is one boundary crossing, keyed
``(line, sheet a, sheet b, grid x, grid y)`` with ``a < b``. Edges of one line
that share a trunk produce the same key, so a shared stroke crossing a cut is
one flag pair, while a line that crosses the same pair of sheets at two
places counts twice.

An edge with no route, or a graph with no zones, gives the plain key
``(line, a, b, None, None)`` when its ends sit on different sheets.
"""

from __future__ import annotations

import math

from kenforma.pid.layoutopt.partopt.graph import Edge, Graph, zone_of

STEP = 8.0  # sample pitch along a route (pt)
GRID = 20.0  # crossing-point grid cell (pt)
BISECT = 14  # bisection steps to the exact boundary point

Key = tuple


class Router:
    def __init__(self, graph: Graph):
        self.graph = graph
        self.zones = graph.zones
        self.cache: dict[str, tuple] = {}

    def route(self, e: Edge) -> tuple[list[tuple[float, float]], bool]:
        a, b = self.graph.nodes[e.u].pos, self.graph.nodes[e.v].pos
        pts = self.graph.routes.get(e.eid) if self.zones else None
        if pts and len(pts) >= 2:
            return [tuple(p) for p in pts], True
        return [tuple(a), tuple(b)], False

    def interior(self, e: Edge) -> tuple:
        """([(zone, (x, y))] zone changes along the route, first point, last point, routed)."""
        if e.eid in self.cache:
            return self.cache[e.eid]
        pts, routed = self.route(e)
        seq: list[tuple[str, tuple[float, float]]] = []
        prev = None
        if routed:
            for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
                length = math.hypot(x1 - x0, y1 - y0)
                n = max(1, int(math.ceil(length / STEP)))
                for i in range(0 if not seq else 1, n + 1):
                    x, y = x0 + (x1 - x0) * i / n, y0 + (y1 - y0) * i / n
                    z = zone_of(self.zones, x, y)
                    if z is None:
                        continue
                    if prev is not None and prev[0] != z and (not seq or seq[-1][0] != z):
                        lo, hi = prev[1], (x, y)
                        for _ in range(BISECT):
                            m = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2)
                            if zone_of(self.zones, *m) == prev[0]:
                                lo = m
                            else:
                                hi = m
                        seq.append((z, hi))
                    elif not seq:
                        seq.append((z, (x, y)))
                    prev = (z, (x, y))
        out = (seq, pts[0], pts[-1], routed)
        self.cache[e.eid] = out
        return out

    def events(self, e: Edge, su: str, sv: str) -> tuple[Key, ...]:
        """Crossing keys of edge e when tag u is on sheet su and tag v on sheet sv."""
        seq, p0, pn, routed = self.interior(e)
        if not routed:
            if su != sv:
                a, b = sorted((su, sv))
                return ((e.line, a, b, None, None),)
            return ()
        inner = list(seq)
        # the zones at the two end positions are replaced by the assigned sheets
        if inner and inner[0][1] == p0:
            inner = inner[1:]
        if inner and inner[-1][0] == zone_of(self.zones, *pn) and \
                math.hypot(inner[-1][1][0] - pn[0], inner[-1][1][1] - pn[1]) < 1e-6:
            inner = inner[:-1]
        chain = [(su, p0)] + inner + [(sv, pn)]
        ev = set()
        for (s0, _), (s1, loc) in zip(chain, chain[1:]):
            if s0 != s1:
                a, b = sorted((s0, s1))
                ev.add((e.line, a, b, int(round(loc[0] / 10.0) * 10 // GRID),
                        int(round(loc[1] / 10.0) * 10 // GRID)))
        return tuple(sorted(ev))
