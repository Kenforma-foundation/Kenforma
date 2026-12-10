# SPDX-License-Identifier: AGPL-3.0-only
"""Label-candidate generation for the label placer.

A ``Label`` is what has to be placed; a ``Candidate`` is one possible placement.
The placer picks at most one candidate per label. Generators are pure and
deterministic, and their output order is the tie-break order.

    Label(id, lines, size, bold=False, leading=None, owner='', role='label',
          current=None, prefs=())
    Candidate(label_id, k, gen, x, y, anchor, box, poly, leader, features)

Hooks:
    register(name, fn)          add a generator fn(label, ctx) -> iterable of dicts
                                {gen, x, y, anchor, leader?, features?}
    generate(label, ctx, gens)  run generators in order, numbering candidates k = 0..n-1
    label_poly(label, x, y, anchor, measure=None)
                                ink box Polygon of the whole stack
    prune_fixed(cands, scene, clearance, ignore, frame=None, view=None)
                                drop candidates within ``clearance`` of fixed ink
                                (visible strokes, dark opaque fills, texts) or outside
                                frame and view eroded by ``clearance``; returns
                                (kept, [(cand, reason)]). ``ignore(rec)`` must exclude
                                the label's own records.
    conflicts(cands, delta)     sorted pairs (i, j), i < j, of different labels whose
                                boxes are within delta
ctx keys: owner_geom (shapely geom, page pt, required), pipe (LineString or None),
          frame (Polygon or None), view (Polygon or None), measure (ink fn),
          steps (default 8..56 pt), max_leader (default 72 pt).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from shapely.geometry import LineString, Point, Polygon
from shapely.geometry import box as sbox

from kenforma.pid.layoutopt.scene import textmetrics as TM
from kenforma.pid.layoutopt.scene._impl import CAP, DESC

STEPS = (8.0, 16.0, 24.0, 32.0, 40.0, 48.0, 56.0)
MAX_LEADER = 72.0
COMPASS = (('E', 1, 0), ('NE', 1, -1), ('N', 0, -1), ('NW', -1, -1),
           ('W', -1, 0), ('SW', -1, 1), ('S', 0, 1), ('SE', 1, 1))


@dataclass(frozen=True)
class Label:
    id: str
    lines: tuple
    size: float
    bold: bool = False
    leading: float | None = None
    owner: str = ''
    role: str = 'label'
    current: tuple | None = None      # (x, y, anchor) of the first line now
    prefs: tuple = ()                 # preferred compass names, best first


@dataclass
class Candidate:
    label_id: str
    k: int
    gen: str
    x: float
    y: float
    anchor: str
    box: tuple
    poly: Polygon
    leader: tuple | None = None
    features: dict = field(default_factory=dict)


def label_poly(label, x, y, anchor, measure=None):
    """Ink box (page pt) of a label whose first baseline origin is (x, y)."""
    measure = measure or TM.ink_box
    lead = label.leading or label.size * 1.2
    l = r = None
    for i, s in enumerate(label.lines):
        a, b = measure(s, x, label.size, label.bold, anchor)
        l = a if l is None else min(l, a)
        r = b if r is None else max(r, b)
    y0 = y - CAP * label.size
    y1 = y + (len(label.lines) - 1) * lead + DESC * label.size
    return sbox(l, y0, r, y1)


def _place(label, ox, oy, dx, dy, measure):
    """Origin so that the box sits at offset direction (dx, dy) from point (ox, oy)."""
    anchor = 'start' if dx > 0 else ('end' if dx < 0 else 'middle')
    p0 = label_poly(label, 0.0, 0.0, anchor, measure)
    h0, h1 = p0.bounds[1], p0.bounds[3]
    if dy < 0:
        y = oy - h1
    elif dy > 0:
        y = oy - h0
    else:
        y = oy - (h0 + h1) / 2.0
    return ox, y, anchor


def gen_compass(label, ctx):
    g = ctx['owner_geom']
    measure = ctx.get('measure')
    x0, y0, x1, y1 = g.bounds
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    for step in ctx.get('steps', STEPS):
        for name, dx, dy in COMPASS:
            ox = cx if dx == 0 else (x1 + step if dx > 0 else x0 - step)
            oy = cy if dy == 0 else (y1 + step if dy > 0 else y0 - step)
            x, y, anc = _place(label, ox, oy, dx, dy, measure)
            yield {'gen': f'compass:{name}:{step:g}', 'x': x, 'y': y, 'anchor': anc,
                   'features': {'dir': name, 'step': step}}


def gen_along_pipe(label, ctx, offsets=(4.0, 8.0), slots=7):
    pipe = ctx.get('pipe')
    if pipe is None or pipe.length <= 0:
        return
    measure = ctx.get('measure')
    for i in range(slots):
        t = (i + 1) / (slots + 1)
        p = pipe.interpolate(t, normalized=True)
        q = pipe.interpolate(min(1.0, t + 0.01), normalized=True)
        horiz = abs(q.x - p.x) >= abs(q.y - p.y)
        for off in offsets:
            for side in (-1, 1):
                if horiz:
                    x, y, anc = _place(label, p.x, p.y + side * off, 0, side, measure)
                else:
                    x, y, anc = _place(label, p.x + side * off, p.y, side, 0, measure)
                yield {'gen': f'pipe:{i}:{side:+d}:{off:g}', 'x': x, 'y': y, 'anchor': anc,
                       'features': {'slot': i, 'side': side}}


def gen_leader(label, ctx, radii=(32.0, 48.0, 64.0)):
    g = ctx['owner_geom']
    measure = ctx.get('measure')
    c = g.centroid
    mx = ctx.get('max_leader', MAX_LEADER)
    for r in radii:
        for name, dx, dy in COMPASS:
            n = math.hypot(dx, dy)
            ex, ey = c.x + dx / n * r, c.y + dy / n * r
            x, y, anc = _place(label, ex, ey, dx, dy, measure)
            tip = g.exterior.interpolate(g.exterior.project(Point(ex, ey))) if hasattr(g, 'exterior') else c
            lead = ((tip.x, tip.y), (ex, ey))
            L = math.hypot(ex - tip.x, ey - tip.y)
            if L > mx:
                continue
            yield {'gen': f'leader:{name}:{r:g}', 'x': x, 'y': y, 'anchor': anc, 'leader': lead,
                   'features': {'dir': name, 'leader_len': L}}


def gen_current(label, ctx):
    if label.current:
        x, y, anc = label.current
        yield {'gen': 'current', 'x': x, 'y': y, 'anchor': anc, 'features': {'current': True}}


GENERATORS = {'current': gen_current, 'compass': gen_compass,
              'along_pipe': gen_along_pipe, 'leader': gen_leader}


def register(name, fn):
    GENERATORS[name] = fn


def generate(label, ctx, gens=('current', 'compass', 'along_pipe', 'leader')):
    out = []
    measure = ctx.get('measure')
    owner = ctx.get('owner_geom')
    for gname in gens:
        for d in GENERATORS[gname](label, ctx) or ():
            poly = label_poly(label, d['x'], d['y'], d['anchor'], measure)
            f = dict(d.get('features') or {})
            if owner is not None:
                f.setdefault('owner_dist', poly.distance(owner))
            if label.current:
                cx, cy, _ = label.current
                f.setdefault('moved', math.hypot(d['x'] - cx, d['y'] - cy))
            f.setdefault('leader_len', 0.0)
            out.append(Candidate(label.id, len(out), d['gen'], round(d['x'], 3), round(d['y'], 3),
                                 d['anchor'], tuple(round(v, 3) for v in poly.bounds), poly,
                                 d.get('leader'), f))
    return out


def prune_fixed(cands, scene, clearance=1.5, ignore=lambda rec: False, frame=None, view=None):
    """Split candidates into (kept, dropped[(cand, reason)]) against fixed ink.

    Fixed ink = visible strokes (symbol outlines are strokes), dark opaque fills
    and texts of the scene (white backings / page background do not block), minus records for which ignore(rec) is true (the label itself, its own
    halo, its own leader...). A candidate also fails if it is not inside
    frame ∩ view eroded by `clearance`.
    """
    kept, dropped = [], []
    region = None
    if frame is not None or view is not None:
        region = frame if view is None else (view if frame is None else frame.intersection(view))
        region = region.buffer(-clearance)
    for c in cands:
        if region is not None and not region.contains(c.poly):
            dropped.append((c, 'outside frame/view')); continue
        why = None
        for which in ('strokes', 'fills', 'texts'):
            for rec in scene.near(which, c.poly, clearance):
                if ignore(rec) or (which == 'fills' and not rec['dark']):
                    continue
                why = f"{which[:-1]} z{rec['order']} {rec.get('text', rec.get('tag', ''))[:30]}"
                break
            if why:
                break
        if c.leader:
            ls = LineString(c.leader)
            for rec in scene.near('texts', ls, clearance):
                if not ignore(rec):
                    why = why or f"leader crosses text z{rec['order']}"
                    break
        (dropped.append((c, why)) if why else kept.append(c))
    return kept, dropped


def conflicts(cands, delta=1.0):
    from shapely.strtree import STRtree
    if not cands:
        return []
    polys = [c.poly for c in cands]
    tree = STRtree(polys)
    pairs = set()
    for i, c in enumerate(cands):
        for j in tree.query(c.poly.buffer(delta)):
            j = int(j)
            if j <= i or cands[j].label_id == c.label_id:
                continue
            if polys[j].distance(c.poly) < delta:
                pairs.add((i, j))
    return sorted(pairs)
