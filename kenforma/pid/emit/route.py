# SPDX-License-Identifier: AGPL-3.0-only
"""Orthogonal routing on a grid (A*), with bend, crossing and overlap costs.

Routes run from a port's stub end to the other port's stub end, so every
route leaves and enters a symbol straight for at least the stub length.
Cells inside symbol bodies are blocked; cells in reserved label zones cost
extra; running along another net's line costs a lot; crossing it costs a
little (signals less). Search order and tie-breaks are fixed, so the result
is deterministic.
"""

from __future__ import annotations

import heapq
import math

DIRS = ((1, 0), (0, 1), (-1, 0), (0, -1))  # E S W N
SIDE_INDEX = {'E': 0, 'S': 1, 'W': 2, 'N': 3}
BEND = 6.0
CROSS = 10.0
CROSS_SIGNAL = 3.0
OVERLAP = 120.0
SAME_NET = 0.3


def simplify(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    out: list[tuple[float, float]] = []
    for p in points:
        if out and abs(out[-1][0] - p[0]) < 1e-6 and abs(out[-1][1] - p[1]) < 1e-6:
            continue
        if len(out) >= 2:
            a, b = out[-2], out[-1]
            if (abs(a[0] - b[0]) < 1e-6 and abs(b[0] - p[0]) < 1e-6) or (
                abs(a[1] - b[1]) < 1e-6 and abs(b[1] - p[1]) < 1e-6
            ):
                out[-1] = p
                continue
        out.append(p)
    return out


class Router:
    def __init__(self, bounds: tuple[float, float, float, float], grid: float = 12.0) -> None:
        self.g = grid
        self.i0 = math.floor(bounds[0] / grid)
        self.j0 = math.floor(bounds[1] / grid)
        self.i1 = math.ceil(bounds[2] / grid)
        self.j1 = math.ceil(bounds[3] / grid)
        self.blocked: set[tuple[int, int]] = set()
        self.soft: dict[tuple[int, int], float] = {}
        self.occ: dict[tuple[int, int], list[tuple[int, str, bool]]] = {}

    # --- set-up ------------------------------------------------------------
    def _cells(self, box, pad: float = 0.0):
        g = self.g
        for i in range(math.ceil((box[0] - pad) / g), math.floor((box[2] + pad) / g) + 1):
            for j in range(math.ceil((box[1] - pad) / g), math.floor((box[3] + pad) / g) + 1):
                yield (i, j)

    def block(self, box, pad: float = 4.0) -> None:
        self.blocked.update(self._cells(box, pad))

    def unblock_point(self, pt) -> None:
        self.blocked.discard(self.cell(pt))

    def add_soft(self, box, cost: float) -> None:
        for c in self._cells(box, 0.0):
            self.soft[c] = self.soft.get(c, 0.0) + cost

    def cell(self, pt) -> tuple[int, int]:
        return (round(pt[0] / self.g), round(pt[1] / self.g))

    def point(self, c) -> tuple[float, float]:
        return (c[0] * self.g, c[1] * self.g)

    def commit(self, points, net: int, signal: bool) -> None:
        """Mark the cells along an orthogonal polyline (points on grid lines)."""
        g = self.g
        cells: dict[tuple[int, int], str] = {}
        for k in range(len(points) - 1):
            (x0, y0), (x1, y1) = points[k], points[k + 1]
            if abs(y0 - y1) < 1e-6:
                j = round(y0 / g)
                a, b = sorted((x0, x1))
                for i in range(math.ceil(a / g - 1e-6), math.floor(b / g + 1e-6) + 1):
                    cells[(i, j)] = 'h' if cells.get((i, j), 'h') == 'h' else 'c'
            elif abs(x0 - x1) < 1e-6:
                i = round(x0 / g)
                a, b = sorted((y0, y1))
                for j in range(math.ceil(a / g - 1e-6), math.floor(b / g + 1e-6) + 1):
                    cells[(i, j)] = 'v' if cells.get((i, j), 'v') == 'v' else 'c'
        for p in points[1:-1]:
            cells[(round(p[0] / g), round(p[1] / g))] = 'c'
        for c, axis in cells.items():
            self.occ.setdefault(c, []).append((net, axis, signal))

    # --- search --------------------------------------------------------------
    def route(self, start, sside: str, end, eside: str, net: int, signal: bool = False):
        """Grid path from ``start`` (leaving along ``sside``) to ``end`` (entering against ``eside``).

        Returns the list of grid points, or None.
        """
        s = self.cell(start)
        e = self.cell(end)
        sd = SIDE_INDEX[sside]
        ed = SIDE_INDEX[eside]
        need_in = (ed + 2) % 4
        for pad in (16, 48, None):
            if pad is None:
                win = (self.i0, self.j0, self.i1, self.j1)
            else:
                win = (max(self.i0, min(s[0], e[0]) - pad), max(self.j0, min(s[1], e[1]) - pad),
                       min(self.i1, max(s[0], e[0]) + pad), min(self.j1, max(s[1], e[1]) + pad))
            path = self._astar(s, sd, e, need_in, ed, net, signal, win)
            if path is not None:
                return [self.point(c) for c in path]
        return None

    def _astar(self, s, sd, e, need_in, ed, net, signal, win):
        if s == e:
            return [s]
        i0, j0, i1, j1 = win
        blocked = self.blocked
        soft = self.soft
        occ = self.occ
        cross = CROSS_SIGNAL if signal else CROSS
        start = (s[0], s[1], sd)
        gbest = {start: 0.0}
        parent: dict = {start: None}
        h0 = abs(s[0] - e[0]) + abs(s[1] - e[1])
        heap = [(h0, 0.0, 0, start)]
        tick = 0
        while heap:
            f, gcost, _t, st = heapq.heappop(heap)
            if gcost > gbest.get(st, math.inf) + 1e-9:
                continue
            ci, cj, cd = st
            if (ci, cj) == e:
                path = []
                node = st
                while node is not None:
                    path.append((node[0], node[1]))
                    node = parent[node]
                return path[::-1]
            for nd in range(4):
                if nd == (cd + 2) % 4:
                    continue
                dx, dy = DIRS[nd]
                ni, nj = ci + dx, cj + dy
                if ni < i0 or ni > i1 or nj < j0 or nj > j1:
                    continue
                c = (ni, nj)
                if c in blocked and c != e:
                    continue
                cost = 1.0
                if nd != cd:
                    cost += BEND
                cost += soft.get(c, 0.0)
                axis = 'h' if nd in (0, 2) else 'v'
                for onet, oaxis, osig in occ.get(c, ()):
                    if onet == net:
                        cost += SAME_NET
                    elif oaxis == axis or oaxis == 'c':
                        cost += OVERLAP
                    else:
                        cost += CROSS_SIGNAL if osig else cross
                if c == e:
                    if nd == ed:
                        continue
                    if nd != need_in:
                        cost += BEND
                ng = gcost + cost
                nst = (ni, nj, nd)
                if ng < gbest.get(nst, math.inf) - 1e-9:
                    gbest[nst] = ng
                    parent[nst] = st
                    tick += 1
                    h = abs(ni - e[0]) + abs(nj - e[1])
                    heapq.heappush(heap, (ng + h, ng, tick, nst))
        return None
