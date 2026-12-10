# SPDX-License-Identifier: AGPL-3.0-only
"""Contract the graph into supernodes and attach pins, capacities and cost arrays.

``Problem`` is a plain data object; every algorithm (spectral, FM, ILP,
evaluation) works on it. The configuration is a dict built from
``PartitionConfig`` (see :func:`config_from`):

* ``sheets``: process sheet ids.
* ``weights``: ``flag`` (per physical crossing), ``gamma_len`` and
  ``len_ref_units`` (cut cost grows with edge length), ``move`` (leaving the
  starting sheet), ``locality`` (per ``len_ref_units`` of distance from the
  sheet's drawn zone), optional ``locality_radius_pt`` (hard radius) and
  ``violation`` (search penalty per pt^2 of capacity overflow).
* ``capacity``: ``mode`` (``area``, ``none`` or ``explicit``), ``fill``,
  ``margin_pt``, ``title_block_pt`` ``[w, h]``, ``page_pt`` ``[w, h]``,
  ``cap_pt2`` (explicit, per sheet) and ``floor_frac``.
* ``pins``: ``{tag: sheet}`` on top of the tag pins.
* ``groups``: ``[{name, tags, pin}]``; a group always lands on one sheet.
* ``seed``: seed for the iterated local search.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Mapping

from kenforma.pid.errors import PidError
from kenforma.pid.layoutopt.partopt.graph import Graph

DEFAULT_WEIGHTS = {'flag': 10.0, 'gamma_len': 1.0, 'len_ref_units': 200.0, 'move': 0.0, 'locality': 2.0,
                   'violation': 10.0}
SMALL_AREA_PT2 = 130.0  # a supernode smaller than this costs a fifth of `move` to relocate
INF = 1e18


def config_from(partition: Any, sheets: list[str], page_pt: tuple[float, float]) -> dict[str, Any]:
    """Solver config dict from a ``PartitionConfig`` (or a mapping with the same keys)."""
    get = partition.get if isinstance(partition, Mapping) else (lambda k, d=None: getattr(partition, k, d))
    weights = dict(DEFAULT_WEIGHTS)
    weights.update({str(k): float(v) for k, v in dict(get('weights', {}) or {}).items()})
    capacity = dict(get('capacity', {}) or {})
    capacity.setdefault('page_pt', list(page_pt))
    return {
        'sheets': list(sheets),
        'weights': weights,
        'capacity': capacity,
        'pins': {str(k): str(v) for k, v in dict(get('pins', {}) or {}).items()},
        'groups': [dict(g) for g in (get('groups', ()) or ())],
        'seed': int(get('seed', 12345) or 12345),
    }


def page_area(cfg: Mapping[str, Any]) -> float:
    """Usable drawing area of one sheet (pt^2): inside the margin, minus the title block."""
    c = cfg['capacity']
    pw, ph = (float(v) for v in c.get('page_pt', (2448.0, 1584.0)))
    m = float(c.get('margin_pt', 36.0))
    tw, th = (float(v) for v in (c.get('title_block_pt') or (0.0, 0.0)))
    return max(0.0, (pw - 2 * m) * (ph - 2 * m) - tw * th)


class UF:
    def __init__(self):
        self.p: dict[str, str] = {}

    def find(self, x: str) -> str:
        self.p.setdefault(x, x)
        while self.p[x] != x:
            self.p[x] = self.p[self.p[x]]
            x = self.p[x]
        return x

    def union(self, a: str, b: str) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            if rb < ra:
                ra, rb = rb, ra
            self.p[rb] = ra


@dataclass
class Problem:
    cfg: dict
    graph: Graph
    sheets: list
    sn_members: list  # supernode -> sorted tags
    sn_of: dict  # tag -> supernode index
    area: list
    cur: list  # starting sheet index per supernode (area majority of members)
    pinned: list  # sheet index or None
    allowed: list  # frozenset of sheet indexes
    move_cost: list
    loc_cost: list  # supernode -> [cost per sheet]
    cap: list  # per sheet, pt^2
    cap_pages: list  # usable page area per sheet
    fill: float
    floor: list = field(default_factory=list)
    load_cur: list = field(default_factory=list)
    eu: list = field(default_factory=list)
    ev: list = field(default_factory=list)
    ecost: list = field(default_factory=list)  # cut cost
    eline: list = field(default_factory=list)  # line index
    eidx: list = field(default_factory=list)  # index into graph.edges
    line_names: list = field(default_factory=list)
    adj: list = field(default_factory=list)  # supernode -> [edge index]
    notes: list = field(default_factory=list)
    pin_reason: dict = field(default_factory=dict)
    router: object = None
    keyid: dict = field(default_factory=dict)
    evcache: dict = field(default_factory=dict)

    def events(self, k: int, s: int, t: int) -> tuple[int, ...]:
        """Interned crossing-key ids of supernode edge k when its end tags sit on sheets s (u) and t (v)."""
        key = (k, s, t)
        r = self.evcache.get(key)
        if r is None:
            e = self.graph.edges[self.eidx[k]]
            evs = self.router.events(e, self.sheets[s], self.sheets[t])
            r = tuple(sorted(self.keyid.setdefault(x, len(self.keyid)) for x in evs))
            self.evcache[key] = r
        return r


def _seed_distances(graph: Graph) -> dict[str, list[tuple[float, float]]]:
    out: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for sheet, p in graph.zones:
        out[sheet].append(p)
    return out


def _dist(p, seeds) -> float:
    if not seeds:
        return math.inf
    return min(math.hypot(p[0] - q[0], p[1] - q[1]) for q in seeds)


def build_problem(graph: Graph, cfg: dict, fill: float | None = None) -> Problem:
    sheets = list(cfg['sheets'])
    sidx = {s: i for i, s in enumerate(sheets)}
    notes: list[str] = []
    nodes = graph.nodes
    # ---- supernodes: explicit groups + direct-class assemblies on one starting sheet ----
    uf = UF()
    for t in graph.order:
        uf.find(t)
    for gdef in cfg.get('groups') or []:
        tags = sorted(set(gdef.get('tags') or []))
        have = [t for t in tags if t in nodes]
        miss = [t for t in tags if t not in nodes]
        if miss:
            notes.append(f"group {gdef.get('name', '')}: tags not in model skipped: {', '.join(miss)}")
        for t in have[1:]:
            uf.union(have[0], t)
    n_direct = 0
    for e in graph.edges:
        nu, nv = nodes[e.u], nodes[e.v]
        if e.cls == 'direct' and nu.cur == nv.cur and (nu.pin is None or nv.pin is None or nu.pin == nv.pin):
            uf.union(e.u, e.v)
            n_direct += 1
    notes.append(f'direct-class edges contracted: {n_direct}')
    comps: dict[str, list[str]] = defaultdict(list)
    for t in graph.order:
        comps[uf.find(t)].append(t)
    roots = sorted(comps, key=lambda r: sorted(comps[r])[0])
    sn_members = [sorted(comps[r]) for r in roots]
    sn_of = {t: i for i, ms in enumerate(sn_members) for t in ms}
    S = len(sn_members)
    area = [sum(nodes[t].area for t in ms) for ms in sn_members]
    cur = []
    for ms in sn_members:
        acc: dict[str, float] = defaultdict(float)
        for t in ms:
            acc[nodes[t].cur] += max(nodes[t].area, 1.0)
        best = sorted(acc.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]
        cur.append(sidx.get(best, 0))

    # ---- pins ----
    pinned: list[int | None] = [None] * S
    reason: dict[int, list[str]] = {}

    def pin(t: str, sheet: str, why: str) -> None:
        if sheet not in sidx:
            raise PidError(f'{t}: pin {sheet!r} is not a process sheet ({why})')
        i = sn_of[t]
        s = sidx[sheet]
        if pinned[i] is not None and pinned[i] != s:
            raise PidError(f'pin conflict in supernode {sn_members[i][0]}: '
                           f'{sheets[pinned[i]]} vs {sheet} ({why})')
        pinned[i] = s
        reason.setdefault(i, []).append(f'{t}:{why}')

    for t in graph.order:
        if nodes[t].pin is not None:
            pin(t, nodes[t].pin, 'tag pin')
    for t, sh in sorted((cfg.get('pins') or {}).items()):
        if t in nodes:
            pin(t, sh, 'partition pin')
        else:
            notes.append(f'partition pin {t} not in model, skipped')
    for gdef in cfg.get('groups') or []:
        if gdef.get('pin'):
            for t in gdef.get('tags') or []:
                if t in nodes:
                    pin(t, str(gdef['pin']), f"group pin {gdef.get('name', '')}")
    for i in range(S):
        if pinned[i] is not None:
            cur[i] = pinned[i]

    # ---- eligibility and locality ----
    w = cfg['weights']
    seeds = _seed_distances(graph)
    radius = w.get('locality_radius_pt')
    allowed = []
    loc_cost = []
    lref = float(w.get('len_ref_units', 200.0)) or 1.0
    wloc = float(w.get('locality', 0.0))
    for i in range(S):
        if pinned[i] is not None:
            allowed.append(frozenset([pinned[i]]))
            loc_cost.append([0.0] * len(sheets))
            continue
        ok = set(range(len(sheets)))
        costs = [0.0] * len(sheets)
        for t in sn_members[i]:
            p = nodes[t].pos
            ds = [_dist(p, seeds.get(s)) for s in sheets]
            finite = [d for d in ds if d < math.inf]
            if not finite:
                continue
            dmin = min(finite)
            for s, d in enumerate(ds):
                if d < math.inf:
                    costs[s] += wloc * (d - dmin) / lref
                if radius is not None and s != cur[i] and d > float(radius):
                    ok.discard(s)
        allowed.append(frozenset(ok))
        loc_cost.append([round(c, 9) for c in costs])

    # ---- capacity ----
    A = [page_area(cfg) for _ in sheets]
    load_cur = [0.0] * len(sheets)
    for i in range(S):
        load_cur[cur[i]] += area[i]
    ccfg = cfg['capacity']
    mode = str(ccfg.get('mode', 'area'))
    if ccfg.get('cap_pt2') is not None:
        raw = ccfg['cap_pt2']
        cap = [float(raw[s]) for s in sheets] if isinstance(raw, Mapping) else [float(x) for x in raw]
        fill = 0.0
    elif mode == 'none':
        cap = [INF] * len(sheets)
        fill = 0.0
    else:
        fill = float(ccfg.get('fill', 1.0)) if fill is None else fill
        cap = [a * fill for a in A]
    floor = [load_cur[k] * float(ccfg.get('floor_frac', 0.0)) for k in range(len(sheets))]

    # ---- edges (supernode level); internal edges kept only for crossings ----
    pb = Problem(cfg=cfg, graph=graph, sheets=sheets, sn_members=sn_members, sn_of=sn_of, area=area, cur=cur,
                 pinned=pinned, allowed=allowed,
                 move_cost=[float(w.get('move', 0.0)) * (0.2 if area[i] < SMALL_AREA_PT2 else 1.0)
                            for i in range(S)],
                 loc_cost=loc_cost, cap=cap, cap_pages=A, floor=floor, load_cur=load_cur, fill=fill,
                 notes=notes, pin_reason=reason)
    pb.adj = [[] for _ in range(S)]
    line_idx: dict[str, int] = {}
    for gi, e in enumerate(graph.edges):
        u, v = sn_of[e.u], sn_of[e.v]
        if u == v and not graph.zones:
            continue
        cost = e.w * (1.0 + float(w.get('gamma_len', 0.0)) * e.length / lref)
        li = line_idx.setdefault(e.line, len(line_idx))
        k = len(pb.eu)
        pb.eu.append(u)
        pb.ev.append(v)
        pb.ecost.append(cost)
        pb.eline.append(li)
        pb.eidx.append(gi)
        pb.adj[u].append(k)
        if v != u:
            pb.adj[v].append(k)
    pb.line_names = [None] * len(line_idx)
    for n, i in line_idx.items():
        pb.line_names[i] = n
    from kenforma.pid.layoutopt.partopt.crossing import Router

    pb.router = Router(graph)
    return pb
