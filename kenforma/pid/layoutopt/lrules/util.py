# SPDX-License-Identifier: AGPL-3.0-only
"""Small geometry helpers shared by the layout rules."""

from __future__ import annotations
import math
from shapely.geometry import LineString
from shapely.strtree import STRtree


def signed_dist(a, b):
    """>0 clearance, <=0 contact/penetration (-depth of the overlap bbox)."""
    if a.intersects(b):
        i = a.intersection(b)
        if i.is_empty:
            return 0.0
        x0, y0, x1, y1 = i.bounds
        return -min(x1 - x0, y1 - y0)
    return a.distance(b)


def parts(g):
    if g is None or g.is_empty:
        return []
    if isinstance(g, LineString):
        return [g]
    if hasattr(g, 'geoms'):
        out = []
        for x in g.geoms:
            out.extend(parts(x))
        return out
    return []


def endpoints(g):
    out = []
    for p in parts(g):
        c = list(p.coords)
        if len(c) >= 2:
            out.append((c[0], c[1], p, 0))
            out.append((c[-1], c[-2], p, 1))
    return out


def angle_deg(p, q):
    return math.degrees(math.atan2(q[1] - p[1], q[0] - p[0]))


def ang_between(a, b):
    d = abs((a - b + 180) % 360 - 180)
    return d


class Index:
    def __init__(self, items, geomkey):
        self.items = [it for it in items if geomkey(it) is not None and not geomkey(it).is_empty]
        self.geoms = [geomkey(it) for it in self.items]
        self.tree = STRtree(self.geoms) if self.geoms else None

    def near(self, g, d):
        if self.tree is None:
            return []
        idx = self.tree.query(g, predicate='dwithin', distance=d)
        return [self.items[i] for i in sorted(idx)]

    def hit(self, g):
        if self.tree is None:
            return []
        idx = self.tree.query(g, predicate='intersects')
        return [self.items[i] for i in sorted(idx)]
