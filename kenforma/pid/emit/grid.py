# SPDX-License-Identifier: AGPL-3.0-only
"""Abstract layout: main items on a (column, row) grid, instruments as satellites.

Deterministic and model-driven:

* A tag is a *satellite* when every connection touching it is a tap, signal,
  relief inlet or vent; it is drawn next to the item it serves. Every other
  live tag is a *main* item on the grid.
* Cycles among main items are broken by a depth-first search that starts from
  the source with the smallest reach first, so a loop that returns to its own
  source (a recirculation) is cut at the return.
* Columns are longest-path layers in flow direction (left to right).
* Rows come from tracks: from each source the main track follows the
  successor with the longest remaining path; other successors start branch
  tracks below, longest first, each in the first row whose cells (with one
  column of margin) are free. Each source starts a new block below the last.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass, field

from kenforma.pid.drawing_set import DrawingSet

SATELLITE_CLASSES = frozenset({'tap', 'signal', 'relief_inlet', 'vent'})


@dataclass(frozen=True)
class Conn:
    index: int
    id: str
    cls: str
    kind: str
    line: str
    a: str  # from tag
    ap: str  # from port
    b: str  # to tag
    bp: str  # to port
    service: str


@dataclass
class GridPlan:
    tags: list[str]  # live tags in file order
    types: dict[str, str]
    ports: dict[str, tuple[str, ...]]
    conns: list[Conn]  # connections between live tags, file order
    mains: list[str]
    sats: list[str]
    cell: dict[str, tuple[int, int]]  # main tag -> (col, row)
    host: dict[str, tuple[str, int]] = field(default_factory=dict)  # sat -> (host tag, conn index)
    sat_order: list[str] = field(default_factory=list)  # hosts before the satellites they carry
    reversed_edges: set[int] = field(default_factory=set)

    def conns_of(self, tag: str) -> list[Conn]:
        return [c for c in self.conns if tag in (c.a, c.b)]


def live_connections(ds: DrawingSet) -> list[Conn]:
    project = ds.project
    out: list[Conn] = []
    for info in ds.connections:
        edge = project.connections[info.index]
        ta = project.tag(edge.from_ref.tag)
        tb = project.tag(edge.to_ref.tag)
        if ta is None or tb is None or not ta.live or not tb.live:
            continue
        out.append(Conn(info.index, info.id, info.cls, edge.kind, edge.line_number,
                        edge.from_ref.tag, edge.from_ref.port, edge.to_ref.tag, edge.to_ref.port, edge.service))
    return out


def build_grid(ds: DrawingSet) -> GridPlan:
    project = ds.project
    tags = [t.tag for t in project.tags.values() if t.live]
    types = {t: project.tags[t].type for t in tags}
    ports = {t: tuple(project.tags[t].ports) for t in tags}
    conns = live_connections(ds)
    touching: dict[str, list[Conn]] = {t: [] for t in tags}
    for c in conns:
        touching[c.a].append(c)
        if c.b != c.a:
            touching[c.b].append(c)
    sats = [t for t in tags if touching[t] and all(c.cls in SATELLITE_CLASSES for c in touching[t])]
    sat_set = set(sats)
    mains = [t for t in tags if t not in sat_set]
    main_set = set(mains)

    first_seen: dict[str, int] = {}
    for c in conns:
        for t in (c.a, c.b):
            first_seen.setdefault(t, c.index)
    order_key = {t: (first_seen.get(t, 10**9), i) for i, t in enumerate(tags)}

    edges = [c for c in conns if c.a in main_set and c.b in main_set and c.a != c.b]
    succ: dict[str, list[Conn]] = {t: [] for t in mains}
    pred: dict[str, list[Conn]] = {t: [] for t in mains}
    for c in edges:
        succ[c.a].append(c)
        pred[c.b].append(c)

    # --- cycle breaking -------------------------------------------------
    def reach(start: str) -> int:
        seen = {start}
        stack = [start]
        while stack:
            n = stack.pop()
            for c in succ[n]:
                if c.b not in seen:
                    seen.add(c.b)
                    stack.append(c.b)
        return len(seen)

    sources = [t for t in mains if not pred[t]]
    starts = sorted(sources, key=lambda t: (reach(t), order_key[t]))
    starts += sorted((t for t in mains if pred[t]), key=lambda t: order_key[t])
    state: dict[str, int] = {}  # 1 on stack, 2 done
    back: set[int] = set()
    found_by: dict[str, str] = {}
    for s in starts:
        if s in state:
            continue
        state[s] = 1
        found_by[s] = s
        stack = [(s, iter(sorted(succ[s], key=lambda c: c.index)))]
        while stack:
            node, it = stack[-1]
            nxt = next(it, None)
            if nxt is None:
                state[node] = 2
                stack.pop()
                continue
            st = state.get(nxt.b)
            if st == 1:
                back.add(nxt.index)
            elif st is None:
                state[nxt.b] = 1
                found_by[nxt.b] = s
                stack.append((nxt.b, iter(sorted(succ[nxt.b], key=lambda c: c.index))))

    dag_succ: dict[str, list[tuple[str, Conn]]] = {t: [] for t in mains}
    dag_pred: dict[str, list[str]] = {t: [] for t in mains}
    for c in edges:
        a, b = (c.b, c.a) if c.index in back else (c.a, c.b)
        dag_succ[a].append((b, c))
        dag_pred[b].append(a)

    # --- topological order, columns, heights -------------------------------
    indeg = {t: len(dag_pred[t]) for t in mains}
    heap = [(order_key[t], t) for t in mains if indeg[t] == 0]
    heapq.heapify(heap)
    topo: list[str] = []
    while heap:
        _, n = heapq.heappop(heap)
        topo.append(n)
        for m, _c in dag_succ[n]:
            indeg[m] -= 1
            if indeg[m] == 0:
                heapq.heappush(heap, (order_key[m], m))
    col = {t: 0 for t in mains}
    for n in topo:
        for m, _c in dag_succ[n]:
            col[m] = max(col[m], col[n] + 1)
    height = {t: 0 for t in mains}
    for n in reversed(topo):
        for m, _c in dag_succ[n]:
            height[n] = max(height[n], height[m] + 1)

    # --- tracks and rows ---------------------------------------------------
    cell: dict[str, tuple[int, int]] = {}
    used: set[tuple[int, int]] = set()
    placed: set[str] = set()

    def succ_sorted(n: str) -> list[str]:
        out = [(-height[m], c.index, m) for m, c in dag_succ[n] if m not in placed]
        return [m for _h, _i, m in sorted(out)]

    def trace(start: str) -> list[str]:
        path = [start]
        placed.add(start)
        cur = start
        while True:
            nxt = succ_sorted(cur)
            if not nxt:
                return path
            cur = nxt[0]
            placed.add(cur)
            path.append(cur)

    def free_row(path: list[str], first: int, margin: int) -> int:
        cols = [col[n] for n in path]
        lo, hi = min(cols) - margin, max(cols) + margin
        row = first
        while any((c, row) in used for c in range(lo, hi + 1)):
            row += 1
        return row

    def put(path: list[str], row: int) -> None:
        for n in path:
            cell[n] = (col[n], row)
            used.add((col[n], row))

    seq = 0
    max_row = -1
    block_starts = [t for t in sorted(mains, key=lambda t: order_key[t]) if not dag_pred[t]]
    pending_starts = block_starts + sorted(mains, key=lambda t: order_key[t])
    for s in pending_starts:
        if s in placed:
            continue
        path = trace(s)
        row = free_row(path, max_row + 1, 0)
        put(path, row)
        max_row = max(max_row, row)
        queue: list[tuple[int, int, str, str]] = []

        def push_branches(path: list[str]) -> None:
            nonlocal seq
            for n in path:
                for m in succ_sorted(n):
                    seq += 1
                    heapq.heappush(queue, (-height[m], seq, m, n))

        push_branches(path)
        while queue:
            _h, _s, m, parent = heapq.heappop(queue)
            if m in placed:
                continue
            branch = trace(m)
            row = free_row(branch, cell[parent][1] + 1, 1)
            put(branch, row)
            max_row = max(max_row, row)
            push_branches(branch)
    # isolated mains (no connections) end up as their own one-node tracks above
    _pull_auto_tags(ds, mains, edges, cell, found_by, order_key)

    # --- satellites ----------------------------------------------------------
    host: dict[str, tuple[str, int]] = {}
    sat_order: list[str] = []
    remaining = sorted(sats, key=lambda t: order_key[t])
    progress = True
    while remaining and progress:
        progress = False
        for s in list(remaining):
            cands = []
            for c in touching[s]:
                other = c.b if c.a == s else c.a
                if other == s:
                    continue
                if other in main_set:
                    cands.append((0, c.index, other))
                elif other in host:
                    cands.append((1, c.index, other))
            if cands:
                _lvl, idx, other = min(cands)
                host[s] = (other, idx)
                sat_order.append(s)
                remaining.remove(s)
                progress = True
    for s in remaining:  # satellites of satellites in a closed loop: hang them off the first one
        host[s] = ('', -1)
        sat_order.append(s)

    return GridPlan(tags=tags, types=types, ports=ports, conns=conns, mains=mains, sats=sats,
                    cell=cell, host=host, sat_order=sat_order, reversed_edges=back)


def _pull_auto_tags(ds, mains, edges, cell, found_by, order_key) -> None:
    """Move an unpinned item next to the items of the sheet it most likely belongs to.

    The preferred sheet is the one its pinned neighbours agree on; on a tie, the
    sheet most of the items found by the same cycle-breaking search are pinned
    to. If the nearest pinned item on the grid is pinned elsewhere, the item gets
    a new row directly above its nearest pinned neighbour on the preferred
    sheet. Keeps the source drawing local, which the partitioner relies on.
    """
    pin = {t: ds.tags[t].pin for t in mains if t in ds.tags and ds.tags[t].pin is not None}
    nbrs: dict[str, list[str]] = {t: [] for t in mains}
    for c in edges:
        nbrs[c.a].append(c.b)
        nbrs[c.b].append(c.a)
    for n in sorted((t for t in mains if t not in pin), key=lambda t: order_key[t]):
        votes: dict[str, int] = {}
        for m in nbrs[n]:
            if m in pin:
                votes[pin[m]] = votes.get(pin[m], 0) + 1
        if not votes:
            continue
        top = max(votes.values())
        best = sorted(k for k, v in votes.items() if v == top)
        if len(best) > 1:
            owner = found_by.get(n)
            tally: dict[str, int] = {}
            for t, f in found_by.items():
                if f == owner and t in pin and pin[t] in best:
                    tally[pin[t]] = tally.get(pin[t], 0) + 1
            if not tally:
                continue
            top = max(tally.values())
            best = sorted(k for k, v in tally.items() if v == top)
            if len(best) > 1:
                continue
        want = best[0]
        c0, r0 = cell[n]

        def gdist(t: str) -> tuple[int, int]:
            c, r = cell[t]
            return (abs(c - c0) + 2 * abs(r - r0), order_key[t][0])

        nearest = min((t for t in pin if t in cell), key=gdist, default=None)
        if nearest is None or pin[nearest] == want:
            continue
        anchors = [m for m in nbrs[n] if pin.get(m) == want and m in cell]
        if not anchors:
            continue
        anchor = min(anchors, key=lambda t: (order_key[t][0], t))
        ac, ar = cell[anchor]
        for t, (c, r) in list(cell.items()):
            if r >= ar and t != n:
                cell[t] = (c, r + 1)
        cell[n] = (ac, ar)
