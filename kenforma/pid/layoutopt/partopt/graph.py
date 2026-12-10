# SPDX-License-Identifier: AGPL-3.0-only
"""Partition graph: live tags as nodes, connections as edges. Plain data, no I/O."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

Point = tuple[float, float]

# Cut-cost weight per connection class. Signals are cheap to cut but still
# need an off-sheet flag pair when they are cut.
W_CLASS: dict[str, float] = {
    'process': 1.0,
    'tap': 1.0,
    'direct': 1.5,
    'relief_inlet': 0.8,
    'vent': 0.8,
    'utility': 0.5,
    'signal': 0.15,
}

# Footprint used when the source drawing has none for a tag (pt x pt).
DEFAULT_FOOTPRINT = (36.0, 36.0)


@dataclass
class Node:
    tag: str
    kind: str = 'tag'  # model type
    cur: str | None = None  # starting sheet: the pin, else the zone the tag is drawn in
    pin: str | None = None  # process sheet id, or None (auto)
    pos: Point = (0.0, 0.0)  # centre in the source drawing (pt)
    area: float = 0.0  # footprint area (pt^2)
    area_hint: str = ''  # TagInfo.area locality hint
    classes: set[str] = field(default_factory=set)  # classes of the connections that touch it


@dataclass
class Edge:
    eid: str  # connection id
    line: str  # line number
    u: str  # from tag
    v: str  # to tag
    cls: str  # connection class
    w: float  # class weight
    length: float = 0.0  # distance between the end positions (pt)


@dataclass
class Graph:
    nodes: dict[str, Node]
    edges: list[Edge]
    order: list[str]  # sorted node tags
    lines: dict[str, list[int]]  # line -> edge indexes
    sheets: list[str]  # process sheet ids, in set order
    zones: list[tuple[str, Point]] = field(default_factory=list)  # (sheet, seed point): nearest seed wins
    routes: dict[str, list[Point]] = field(default_factory=dict)  # edge id -> polyline (pt)
    meta: dict[str, Any] = field(default_factory=dict)


def zone_of(zones: list[tuple[str, Point]], x: float, y: float) -> str | None:
    """Sheet whose nearest seed is closest to (x, y); ties go to the earlier seed."""
    best = None
    for sheet, (sx, sy) in zones:
        d = (sx - x) ** 2 + (sy - y) ** 2
        if best is None or d < best[0]:
            best = (d, sheet)
    return best[1] if best else None


def make_graph(
    sheets: list[str],
    nodes: dict[str, Node],
    edges: list[Edge],
    zones: list[tuple[str, Point]] | None = None,
    routes: dict[str, list[Point]] | None = None,
) -> Graph:
    """Assemble a Graph: fills node classes, edge lengths and the line index (deterministic)."""
    for e in edges:
        a, b = nodes[e.u].pos, nodes[e.v].pos
        e.length = ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5
        nodes[e.u].classes.add(e.cls)
        nodes[e.v].classes.add(e.cls)
    lines: dict[str, list[int]] = {}
    for i, e in enumerate(edges):
        lines.setdefault(e.line, []).append(i)
    zones = list(zones or [])
    for t in sorted(nodes):
        n = nodes[t]
        if n.cur is None:
            n.cur = n.pin or zone_of(zones, *n.pos) or sheets[0]
    return Graph(nodes=nodes, edges=edges, order=sorted(nodes), lines=lines, sheets=list(sheets),
                 zones=zones, routes=dict(routes or {}))
