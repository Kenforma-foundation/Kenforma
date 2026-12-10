# SPDX-License-Identifier: AGPL-3.0-only
"""Run the partition heuristic and report crossings and cut lines. Returns data only."""

from __future__ import annotations

from collections import defaultdict

from kenforma.pid.layoutopt.partopt.search import ils, refine, repair_capacity, sheet_tree, spectral_partition, tree_alt
from kenforma.pid.layoutopt.partopt.state import State


def heuristic(pb, ils_iters: int = 40, kicks: int = 3, seed: int = 12345):
    """Candidates: (1) warm start from the starting sheets + refinement; (2, 3) cold spectral recursive
    bisection on the two best sheet trees + refinement; then a seeded ILS from the best.
    Returns ((name, best State), [candidate records])."""
    cands = []
    w = State(pb, pb.cur)
    refine(w)
    cands.append(('warm start + refine', w))
    tree0, _ = sheet_tree(pb, pb.cur)
    for rank in (0, 1):
        tr = tree0 if rank == 0 else tree_alt(pb, pb.cur, 1)
        try:
            a = spectral_partition(pb, tr)
        except ValueError:
            continue
        st = State(pb, a)
        refine(st)
        cands.append((f'spectral tree {rank} + refine', st))
    best = min(cands, key=lambda c: (c[1].search_obj(), c[0]))
    rec = [{'name': n, **s.breakdown()} for n, s in cands]
    if ils_iters:
        b2, hist = ils(best[1], iters=ils_iters, kick=kicks, seed=seed)
        rec.append({'name': f'ils {ils_iters}x{kicks} seed {seed}', 'improvements': hist, **b2.breakdown()})
        if b2.search_obj() < best[1].search_obj() - 1e-9:
            best = (rec[-1]['name'], b2)
    if not best[1].feasible():
        st = State(pb, repair_capacity(pb, best[1].a))
        rec.append({'name': 'capacity repair', **st.breakdown()})
        best = ('capacity repair', st)
    return best, rec


def tag_assignment(pb, assign) -> dict[str, str]:
    return {t: pb.sheets[assign[pb.sn_of[t]]] for t in pb.graph.order}


def crossings(pb, assign) -> dict[tuple, list[str]]:
    """{(line, a, b, gx, gy): [edge ids]} physical boundary crossings for an assignment."""
    g = pb.graph
    out: dict[tuple, list[str]] = defaultdict(list)
    inv = {v: k for k, v in pb.keyid.items()}
    for k in range(len(pb.eu)):
        for kid in pb.events(k, assign[pb.eu[k]], assign[pb.ev[k]]):
            out[inv[kid]].append(g.edges[pb.eidx[k]].eid)
    return dict(out)


def cut_edges(graph, tagmap: dict[str, str]) -> list[int]:
    """Indexes of graph edges whose end tags sit on different sheets, in edge order."""
    return [i for i, e in enumerate(graph.edges) if tagmap[e.u] != tagmap[e.v]]
