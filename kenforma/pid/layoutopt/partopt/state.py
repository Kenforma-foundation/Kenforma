# SPDX-License-Identifier: AGPL-3.0-only
"""Incremental objective state for the partition problem (deterministic, ordered containers)."""

from __future__ import annotations

from collections import defaultdict
from typing import Any


class State:
    """``a``: supernode -> sheet index. Maintains crossing counters, cut cost, loads, move and locality cost."""

    def __init__(self, pb, assign):
        self.pb = pb
        self.K = len(pb.sheets)
        self.a = list(assign)
        self.pair: dict[tuple[int, int, int], int] = defaultdict(int)  # (line, s, t), s < t -> cut edges
        self.pairs = 0  # distinct (line, sheet pair): the off-sheet flags the assignment issues
        self.ev: dict[int, int] = defaultdict(int)  # crossing key id -> edges producing it
        self.flags = 0  # physical boundary crossings, the objective's flag term
        self.cut_cost = 0.0
        self.cut_edges = 0
        self.sig_cut = 0
        self.cut_len = 0.0
        self.load = [0.0] * self.K
        self.moves = 0.0
        self.nmoved = 0
        self.loc = 0.0
        for i, s in enumerate(self.a):
            self.load[s] += pb.area[i]
            self.loc += pb.loc_cost[i][s]
            if s != pb.cur[i]:
                self.moves += pb.move_cost[i]
                self.nmoved += 1
        for k in range(len(pb.eu)):
            self._add_edge(k, +1)

    def _add_edge(self, k: int, sign: int) -> None:
        pb = self.pb
        s, t = self.a[pb.eu[k]], self.a[pb.ev[k]]
        for kid in pb.events(k, s, t):
            c = self.ev[kid]
            if sign > 0:
                if c == 0:
                    self.flags += 1
                self.ev[kid] = c + 1
            else:
                if c == 1:
                    self.flags -= 1
                    del self.ev[kid]
                else:
                    self.ev[kid] = c - 1
        if s == t:
            return
        self.cut_cost += sign * pb.ecost[k]
        edge = pb.graph.edges[pb.eidx[k]]
        if edge.cls == 'signal':
            self.sig_cut += sign
        self.cut_edges += sign
        self.cut_len += sign * edge.length
        key = (pb.eline[k], s, t) if s < t else (pb.eline[k], t, s)
        c = self.pair[key]
        if sign > 0:
            if c == 0:
                self.pairs += 1
            self.pair[key] = c + 1
        else:
            if c == 1:
                self.pairs -= 1
                del self.pair[key]
            else:
                self.pair[key] = c - 1

    def move(self, i: int, s: int) -> None:
        pb = self.pb
        old = self.a[i]
        if old == s:
            return
        for k in pb.adj[i]:
            self._add_edge(k, -1)
        self.a[i] = s
        for k in pb.adj[i]:
            self._add_edge(k, +1)
        ar = pb.area[i]
        self.load[old] -= ar
        self.load[s] += ar
        self.loc += pb.loc_cost[i][s] - pb.loc_cost[i][old]
        if old == pb.cur[i]:
            self.moves += pb.move_cost[i]
            self.nmoved += 1
        elif s == pb.cur[i]:
            self.moves -= pb.move_cost[i]
            self.nmoved -= 1

    # ---- objective ----
    def objective(self) -> float:
        """flag weight * physical crossings + cut cost + move cost + locality cost. Capacity is a constraint."""
        w = self.pb.cfg['weights']
        return w['flag'] * self.flags + self.cut_cost + self.moves + self.loc

    def search_obj(self) -> float:
        """Objective plus a capacity penalty (weight ``violation`` per pt^2 over or under)."""
        return self.objective() + float(self.pb.cfg['weights'].get('violation', 10.0)) * self.violation()

    def feasible(self) -> bool:
        return all(self.pb.floor[k] - 1e-9 <= self.load[k] <= self.pb.cap[k] + 1e-9 for k in range(self.K))

    def violation(self) -> float:
        return sum(max(0.0, self.load[k] - self.pb.cap[k]) + max(0.0, self.pb.floor[k] - self.load[k])
                   for k in range(self.K))

    def breakdown(self) -> dict[str, Any]:
        return {
            'crossings': self.flags,
            'flag_pairs': self.pairs,
            'cut_edges': self.cut_edges,
            'cut_signals': self.sig_cut,
            'cut_cost': round(self.cut_cost, 6),
            'cut_len_pt': round(self.cut_len, 1),
            'load_pt2': [round(x, 1) for x in self.load],
            'fill': [round(self.load[k] / self.pb.cap_pages[k], 6) if self.pb.cap_pages[k] else 0.0
                     for k in range(self.K)],
            'moved_supernodes': self.nmoved,
            'move_cost': round(self.moves, 6),
            'locality_cost': round(self.loc, 6) + 0.0,
            'objective': round(self.objective(), 6),
            'feasible': self.feasible(),
        }
