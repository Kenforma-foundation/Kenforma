# SPDX-License-Identifier: AGPL-3.0-only
"""Assign live tags to process sheets and derive the off-sheet flags. Owner: KP-4.

The partition graph is built from the drawing set: one node per live tag
(pin and locality hint from ``TagInfo``, centre and footprint from the
unsplit ``SourceDrawing``), one edge per connection. Tees are port fan-out,
so no junction nodes are needed. Pinned tags seed the drawn zones: a point of
the source drawing belongs to the sheet of the nearest pinned tag, which
gives auto tags their locality.

The solver (:mod:`kenforma.pid.layoutopt.partopt`) minimises
``flag weight x physical crossings + cut cost + move cost + locality cost``
subject to the per-sheet capacity: the seeded heuristic always runs, and
when few supernodes are free the exact ILP polishes it (an optimal ILP
result replaces the heuristic only when it is strictly better). Every cut line gets one flag per sheet
pair. Results are data only; writing ``offsheet_flags.yaml`` is
:func:`kenforma.pid.drawing_set.write_offsheet_flags`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from kenforma.pid.drawing_set import FLAG_LETTERS, DrawingSet, Flag
from kenforma.pid.emit.types import SourceDrawing
from kenforma.pid.errors import PidError
from kenforma.pid.layoutopt.partopt.graph import DEFAULT_FOOTPRINT, W_CLASS, Edge, Graph, Node, make_graph
from kenforma.pid.layoutopt.partopt.ilp import solve_ilp
from kenforma.pid.layoutopt.partopt.problem import build_problem, config_from
from kenforma.pid.layoutopt.partopt.propose import crossings, cut_edges, heuristic, tag_assignment
from kenforma.pid.layoutopt.partopt.state import State

ILS_ITERS = 40
ILS_KICKS = 3
ILP_MAX_FREE = 40  # exact polish when at most this many supernodes are free
ILP_TIME_LIMIT = 30.0  # s; a non-optimal ILP result is never used


@dataclass
class PartitionResult:
    assignment: dict[str, str]  # live tag -> process sheet id (every live tag)
    flags: list[Flag]  # one per line cut between two sheets, sorted by letter
    stats: dict[str, Any] = field(default_factory=dict)  # objective, cut counts, per-sheet fill


def _natural(ident: str) -> tuple:
    return tuple(int(p) if p.isdigit() else p for p in re.split(r'(\d+)', ident))


def graph_from_drawing_set(ds: DrawingSet, source: SourceDrawing) -> Graph:
    """Partition graph: nodes = live tags with footprints and positions, edges = connections."""
    project = ds.project
    sheets = ds.sheets.ids()
    nodes: dict[str, Node] = {}
    for name in sorted(project.tags):
        info = ds.tags.get(name)
        pos = source.positions.get(name)
        box = source.footprints.get(name)
        area = box.w * box.h if box is not None else DEFAULT_FOOTPRINT[0] * DEFAULT_FOOTPRINT[1]
        nodes[name] = Node(
            tag=name,
            kind=str(project.tags[name].type),
            pin=info.pin if info is not None else None,
            pos=(float(pos[0]), float(pos[1])) if pos is not None else (0.0, 0.0),
            area=float(area),
            area_hint=info.area if info is not None else '',
        )
    zones = [(nodes[t].pin, nodes[t].pos) for t in sorted(nodes)
             if nodes[t].pin is not None and t in source.positions]
    edges: list[Edge] = []
    for info in ds.connections:
        conn = project.connections[info.index]
        u, v = conn.from_ref.tag, conn.to_ref.tag
        if u == v or u not in nodes or v not in nodes:
            continue
        edges.append(Edge(eid=info.id, line=conn.line_number or info.id, u=u, v=v, cls=info.cls,
                          w=W_CLASS.get(info.cls, 1.0)))
    routes = {eid: [(float(x), float(y)) for x, y in pts] for eid, pts in sorted(source.routes.items())}
    return make_graph(sheets, nodes, edges, zones=zones, routes=routes)


def _flags(ds: DrawingSet, graph: Graph, tagmap: dict[str, str]) -> list[Flag]:
    """One flag per (line, sheet pair) that the assignment cuts."""
    groups: dict[tuple[str, frozenset], list[Edge]] = {}
    for i in cut_edges(graph, tagmap):
        e = graph.edges[i]
        groups.setdefault((e.line, frozenset((tagmap[e.u], tagmap[e.v]))), []).append(e)
    rows = []
    for (line, _), edges in groups.items():
        edges = sorted(edges, key=lambda e: _natural(e.eid))
        rows.append((_natural(edges[0].eid), line, edges))
    rows.sort(key=lambda r: r[0])
    reserved = set(ds.flag_pins.values())
    used: set[str] = set()
    service = {info.id: ds.project.connections[info.index].service for info in ds.connections}
    out: list[Flag] = []
    for _, line, edges in rows:
        letter = ds.flag_pins.get(line)
        if letter is None or letter in used:
            free = [x for x in FLAG_LETTERS if x not in reserved and x not in used]
            if not free:
                raise PidError(f'no free off-sheet flag letter for line {line}')
            letter = free[0]
        used.add(letter)
        first = edges[0]
        out.append(Flag(
            letter=letter,
            line=line,
            phrase=service.get(first.eid, ''),
            edges=tuple(e.eid for e in edges),
            a=tagmap[first.u],
            b=tagmap[first.v],
        ))
    rank = {x: i for i, x in enumerate(FLAG_LETTERS)}
    return sorted(out, key=lambda f: (rank.get(f.letter, len(rank)), f.letter))


def partition(ds: DrawingSet, source: SourceDrawing) -> PartitionResult:
    """Honour tag pins and ds.sheets.partition; deterministic (fixed seed).
    Letters come from ds.flag_pins first, then the first free FLAG_LETTERS entry,
    lines ordered by their lowest connection id."""
    graph = graph_from_drawing_set(ds, source)
    cfg = config_from(ds.sheets.partition, ds.sheets.ids(), ds.sheets.paper_pt)
    pb = build_problem(graph, cfg)
    (name, st), records = heuristic(pb, ils_iters=ILS_ITERS, kicks=ILS_KICKS, seed=cfg['seed'])
    n_free = sum(1 for a in pb.allowed if len(a) > 1)
    if 0 < n_free <= ILP_MAX_FREE:
        exact = solve_ilp(pb, time_limit=ILP_TIME_LIMIT)
        if exact['status'] == 0 and exact.get('assign') is not None:
            ex = State(pb, exact['assign'])
            records.append({'name': 'exact ilp', **ex.breakdown()})
            if ex.feasible() and ex.objective() < st.objective() - 1e-9:
                name, st = 'exact ilp', ex
    tagmap = tag_assignment(pb, st.a)
    flags = _flags(ds, graph, tagmap)
    per_sheet = {s: sorted(t for t, v in tagmap.items() if v == s) for s in pb.sheets}
    stats: dict[str, Any] = {
        'method': name,
        **st.breakdown(),
        'capacity_pt2': [round(c, 1) if c < 1e17 else None for c in pb.cap],
        'tags_per_sheet': {s: len(v) for s, v in per_sheet.items()},
        'supernodes': len(pb.sn_members),
        'free_supernodes': n_free,
        'crossing_keys': len(crossings(pb, st.a)),
        'candidates': records,
        'notes': list(pb.notes),
    }
    return PartitionResult(assignment=dict(sorted(tagmap.items())), flags=flags, stats=stats)
