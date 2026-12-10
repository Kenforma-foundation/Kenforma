# SPDX-License-Identifier: AGPL-3.0-only
"""Label placement as a 0/1 ILP on one sheet SVG.

  min  sum c_lk z_lk + M sum u_l + W_x sum w_p
  s.t. sum_k z_lk + u_l = 1                  (one position, or stay put: a reported fallback)
       z_a + z_b <= 1        for conflicting candidates of different labels
       z_a + z_b - w_p <= 1  for crossing leaders (soft, cost W_x)

A unit is one label: its text, the halo copies drawn under it, the other
lines of a multi-line block and its own leaders. Candidates that fail the
clearance test against fixed ink (strokes, solids, fixed text, the view clip,
the frame and the keep-outs) are pruned before the solve. Solved with
scipy.optimize.milp (HiGHS) under a node limit, so reruns are identical; the
wall-clock limit is only a backstop. Units are in document order, candidates
in a fixed order, and an index tie-break sits in the cost.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from scipy import sparse
from scipy.optimize import Bounds, LinearConstraint, milp
from shapely.affinity import translate
from shapely.geometry import LineString, Point, box
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.strtree import STRtree

from kenforma.pid.emit import p0
from kenforma.pid.layoutopt import svgedit
from kenforma.pid.layoutopt.labels.geom import Item, Sheet, local_delta

MOVABLE_ROLES = frozenset({p0.ROLE_TAG, p0.ROLE_LABEL})
LEADER_ROLES = frozenset({p0.ROLE_LEADER, p0.ROLE_LABEL_LEADER})
LINE_ROLES = frozenset({p0.ROLE_PIPE, p0.ROLE_IMPULSE, p0.ROLE_SIGNAL})
OWNER_SHAPE_ROLES = frozenset({p0.ROLE_SYMBOL, p0.ROLE_BOX, p0.ROLE_FLAG})

# ---- costs ----
W_MOVE = 2.0  # per pt moved
W_OWNER = 1.0  # per pt gap to the owner outline
W_LEADER = 0.5  # per pt of leader
W_PREF = 3.0  # tag not above or right of its owner
W_AMBIG = 20.0  # candidate nearer another tagged symbol than its own owner
W_CROSS = 50.0  # two leaders crossing
W_SIGCROSS = 200.0  # moved leader crossing a signal line
M_FALLBACK = 1.0e5  # stay put although blocked

# ---- clearances and limits (pt) ----
DELTA = 1.5  # text to strokes, solids, clip and frame
DELTA_TT = 1.0  # text to text
OWNER_GAP_MAX = 20.0  # a label without a leader stays this close to its owner (or its input gap)
FREE_MOVE_MAX = 30.0  # unowned label without a leader: max displacement
OWNED_MOVE_MAX = 60.0
LEADER_MAX = 72.0  # a moved leader is at most this long, or no longer than its input
LEADER_SNAP = 8.0  # a leader end this close to a label is that label's leader end
LEADER_TRIM = 3.0  # leader length ignored at its target end
LABEL_TRIM = 0.5  # and at its label end
LINE_STEP = 1.6  # em: lines of one block are at most this far apart
NEIGH = 60.0  # active set: blocked units plus units within this distance of one
RINGS = (0.0, 1.5, 3.0, 5.0, 7.0, 10.0, 13.0, 17.0, 21.0, 26.0, 32.0, 40.0, 50.0, 60.0, 72.0)
NDIR = 16
SLOT_GAPS = (2.0, 4.0, 8.0)


def _dirs(n: int) -> list[tuple[float, float]]:
    return [(round(math.cos(2 * math.pi * i / n), 6), round(math.sin(2 * math.pi * i / n), 6)) for i in range(n)]


DIRS = _dirs(NDIR)


@dataclass
class Unit:
    uid: tuple[str, int]  # svgedit key of the first member text
    members: list[Item]
    halos: list[Item] = field(default_factory=list)
    leaders: list[tuple[Item, int]] = field(default_factory=list)  # (leader item, index of the label end)
    owner: str = ''
    owner_geom: BaseGeometry | None = None
    geom0: BaseGeometry | None = None
    clip: BaseGeometry | None = None
    cands: list[dict[str, Any]] = field(default_factory=list)
    block0: list[str] = field(default_factory=list)
    active: bool = False

    @property
    def text(self) -> str:
        return '\n'.join(m.text for m in self.members)


@dataclass
class Fixed:
    """Fixed ink of one solve: strokes, solids and text, with STRtrees."""

    ink: list[BaseGeometry]
    ink_kind: list[str]
    texts: list[BaseGeometry]
    ink_tree: STRtree | None = None
    text_tree: STRtree | None = None

    def __post_init__(self):
        self.ink_tree = STRtree(self.ink) if self.ink else None
        self.text_tree = STRtree(self.texts) if self.texts else None


def _same_spot(a: Item, b: Item) -> bool:
    return a.text == b.text and abs(a.x - b.x) < 0.05 and abs(a.y - b.y) < 0.05 and \
        all(abs(p - q) < 1e-6 for p, q in zip(a.m, b.m))


def build_units(sheet: Sheet, pads: dict[str, float] | None = None) -> tuple[list[Unit], dict[int, str]]:
    """Units in document order, and locked text orders with the reason.

    ``pads`` maps a label text to extra clearance (pt) around its box: the C17 gate still reports it."""
    texts = [it for it in sheet.items if it.kind == 'text']
    halo_of: dict[int, Item] = {}
    plain = [t for t in texts if not t.halo]
    for t in texts:
        if t.halo:
            for q in plain:
                if _same_spot(t, q):
                    halo_of[t.order] = q
                    break
    owner_shapes: dict[str, list[BaseGeometry]] = {}
    line_shapes: dict[str, list[BaseGeometry]] = {}
    for it in sheet.items:
        if it.kind == 'text' or it.geom is None:
            continue
        tag = it.attrs.get(p0.ATTR_TAG)
        if tag and it.role in OWNER_SHAPE_ROLES:
            owner_shapes.setdefault(tag, []).append(it.geom)
        line = it.attrs.get(p0.ATTR_LINE)
        if line and it.role in LINE_ROLES:
            line_shapes.setdefault(line, []).append(it.geom)
    locked: dict[int, str] = {}
    movable: list[Item] = []
    for t in texts:
        if t.order in halo_of:
            continue
        if t.role not in MOVABLE_ROLES:
            locked[t.order] = t.role or 'unroled'
            continue
        if t.role == p0.ROLE_TAG and t.owner in owner_shapes:
            hull = unary_union(owner_shapes[t.owner]).convex_hull
            if hull.buffer(1.0).contains(t.geom):
                locked[t.order] = 'inside-own-symbol'
                continue
        movable.append(t)

    def block_key(t: Item):
        b = t.geom.bounds
        ax = b[0] if t.anchor == 'start' else b[2] if t.anchor == 'end' else (b[0] + b[2]) / 2
        return (t.owner, t.view, t.anchor, round(ax, 1), tuple(round(v, 6) for v in t.m[:4]))

    groups: list[list[Item]] = []
    by_key: dict[tuple, list[Item]] = {}
    for t in movable:
        by_key.setdefault(block_key(t), []).append(t)
    for key in sorted(by_key, key=lambda k: min(t.order for t in by_key[k])):
        ts = sorted(by_key[key], key=lambda t: (t.geom.bounds[1], t.order))
        cur = [ts[0]]
        for t in ts[1:]:
            prev = cur[-1]
            if key[0] and t.geom.bounds[1] - prev.geom.bounds[1] <= LINE_STEP * max(t.size, prev.size) + 1e-6:
                cur.append(t)
            else:
                groups.append(cur)
                cur = [t]
        groups.append(cur)
    groups.sort(key=lambda g: min(t.order for t in g))
    units: list[Unit] = []
    for g in groups:
        g = sorted(g, key=lambda t: t.order)
        u = Unit(uid=(g[0].name, g[0].nth), members=g, owner=g[0].owner)
        u.halos = [h for h in texts if h.order in halo_of and halo_of[h.order] in g]
        u.geom0 = unary_union([m.geom for m in g])
        u.clip = g[0].clip
        shapes = owner_shapes.get(u.owner) or line_shapes.get(u.owner)
        u.owner_geom = unary_union(shapes) if shapes else None
        units.append(u)
    # leaders: each goes to the nearest unit of its owner whose box is within LEADER_SNAP of one end
    for it in sheet.items:
        if it.role not in LEADER_ROLES or it.ends is None or it.name not in ('line', 'polyline'):
            continue
        owner = it.attrs.get(p0.ATTR_OWNER, '')
        best = None
        for u in units:
            if u.owner != owner:
                continue
            for end in (0, 1):
                d = u.geom0.distance(Point(it.ends[end]))
                if d <= LEADER_SNAP and (best is None or (d, u.uid) < best[:2]):
                    best = (d, u.uid, u, end)
        if best is not None:
            best[2].leaders.append((it, best[3]))
    for u in units:
        pad = max((pads or {}).get(m.text, 0.0) for m in u.members)
        if pad > 0:
            u.geom0 = u.geom0.buffer(pad, join_style=2)
    return units, locked


def _blocked(geoms: list[BaseGeometry], fixed: Fixed, clip, frame, keepouts) -> list[set[str]]:
    out = [set() for _ in geoms]
    if not geoms:
        return out
    arr = np.array(geoms, dtype=object)
    if fixed.ink_tree is not None:
        qi, qt = fixed.ink_tree.query(arr, predicate='dwithin', distance=DELTA)
        for i, t in zip(qi.tolist(), qt.tolist()):
            out[i].add(fixed.ink_kind[t])
    if fixed.text_tree is not None:
        qi, _ = fixed.text_tree.query(arr, predicate='dwithin', distance=DELTA_TT)
        for i in set(qi.tolist()):
            out[i].add('text')
    inner = frame.buffer(-DELTA) if frame is not None else None
    cin = clip.buffer(-DELTA) if clip is not None else None
    for i, g in enumerate(geoms):
        if inner is not None and not inner.contains(g):
            out[i].add('frame')
        if cin is not None and not cin.contains(g):
            out[i].add('clip')
        if any(k.intersects(g) for k in keepouts):
            out[i].add('keepout')
    return out


def _offsets(u: Unit) -> tuple[list[tuple[float, float]], set[tuple[float, float]]]:
    seen: set[tuple[float, float]] = set()
    out: list[tuple[float, float]] = []
    slots: set[tuple[float, float]] = set()
    lim = LEADER_MAX if u.leaders else (OWNED_MOVE_MAX if u.owner_geom is not None else FREE_MOVE_MAX)
    for r in RINGS:
        if r > lim + 1e-9:
            break
        for dx, dy in (DIRS if r > 0 else [(0.0, 0.0)]):
            o = (round(r * dx, 3), round(r * dy, 3))
            if o not in seen:
                seen.add(o)
                out.append(o)
    if u.owner_geom is not None and not u.owner_geom.is_empty:
        ox0, oy0, ox1, oy1 = u.owner_geom.bounds
        bx0, by0, bx1, by1 = u.geom0.bounds
        w, h = bx1 - bx0, by1 - by0
        ocx, ocy = 0.5 * (ox0 + ox1), 0.5 * (oy0 + oy1)
        if (ox1 - ox0) * (oy1 - oy0) < 250000.0:  # owner slots for symbols, not for long pipe runs
            for gap in SLOT_GAPS:
                for nx, ny in ((ox1 + gap, ocy - h / 2), (ox0 - gap - w, ocy - h / 2),
                               (ocx - w / 2, oy0 - gap - h), (ocx - w / 2, oy1 + gap),
                               (ox1 + gap, oy0 - gap - h), (ox0 - gap - w, oy0 - gap - h),
                               (ox1 + gap, oy1 + gap), (ox0 - gap - w, oy1 + gap)):
                    o = (round(nx - bx0, 3), round(ny - by0, 3))
                    if o not in seen and math.hypot(*o) <= lim + 1e-9:
                        seen.add(o)
                        out.append(o)
                        slots.add(o)
    return out, slots


def _leader_segs(u: Unit, dx: float, dy: float) -> list[tuple[tuple[float, float], tuple[float, float]]]:
    out = []
    for it, end in u.leaders:
        fixed_end = it.ends[1 - end]
        moved = it.ends[end]
        out.append((fixed_end, (moved[0] + dx, moved[1] + dy)))
    return out


def _trim(a, b) -> LineString | None:
    """Leader a (fixed end, on the target) -> b (label end), less LEADER_TRIM at a and LABEL_TRIM at b."""
    ls = LineString([a, b])
    if ls.length <= LEADER_TRIM + LABEL_TRIM + 0.5:
        return None
    return LineString([ls.interpolate(LEADER_TRIM).coords[0], ls.interpolate(ls.length - LABEL_TRIM).coords[0]])


def gen_candidates(u: Unit, fixed: Fixed, tagged: list[tuple[str, BaseGeometry]], frame, keepouts) -> None:
    offs, slots = _offsets(u)
    geoms = [translate(u.geom0, dx, dy) for dx, dy in offs]
    blk = _blocked(geoms, fixed, u.clip, frame, keepouts)
    gap0 = u.geom0.distance(u.owner_geom) if u.owner_geom is not None else 0.0
    u.block0 = sorted(blk[0]) if offs and offs[0] == (0.0, 0.0) else []
    u.cands = []
    segs0 = _leader_segs(u, 0.0, 0.0)
    for k, ((dx, dy), g) in enumerate(zip(offs, geoms)):
        r = set(blk[k])
        d = math.hypot(dx, dy)
        gap = g.distance(u.owner_geom) if u.owner_geom is not None else 0.0
        if u.owner_geom is not None and not u.leaders and gap > max(OWNER_GAP_MAX, gap0) + 1e-6:
            r.add('owner-gap')
        if u.owner_geom is None and not u.leaders and d > FREE_MOVE_MAX + 1e-6:
            r.add('too-far')
        segs = _leader_segs(u, dx, dy)
        llen = 0.0
        nsig = 0
        for (a, b), (a0, b0) in zip(segs, segs0):
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            llen += length
            if k > 0 and length > max(LEADER_MAX, math.hypot(b0[0] - a0[0], b0[1] - a0[1])) + 1e-6:
                r.add('leader-long')
        if segs and k > 0 and not r:
            for a, b in segs:
                li = _trim(a, b)
                if li is None:
                    continue
                if fixed.ink_tree is not None:
                    for t in fixed.ink_tree.query(li, predicate='intersects').tolist():
                        if fixed.ink_kind[t] == p0.ROLE_SIGNAL:
                            nsig += 1
                        else:
                            r.add('leader-cross')
                if fixed.text_tree is not None and len(fixed.text_tree.query(li, predicate='dwithin',
                                                                              distance=DELTA_TT)):
                    r.add('leader-text')
        cost = W_MOVE * d + W_OWNER * gap + W_LEADER * llen + W_SIGCROSS * nsig
        if u.owner_geom is not None:
            oc, gc = u.owner_geom.centroid, g.centroid
            if not (gc.x > oc.x + 1 or gc.y < oc.y - 1):
                cost += W_PREF
            if k > 0:
                for tag, shp in tagged:
                    if tag != u.owner and shp.distance(g) < gap - 1.0 and shp.distance(g) < 10.0:
                        cost += W_AMBIG
                        break
        cost += 1e-3 * k / max(len(offs), 1)
        u.cands.append({'k': k, 'dx': dx, 'dy': dy, 'geom': g, 'leaders': segs, 'cost': cost,
                        'kind': 'stay' if k == 0 else ('slot' if (dx, dy) in slots else 'move'),
                        'block': sorted(r)})


def _ink_kind(it: Item) -> str:
    if it.role == p0.ROLE_SIGNAL:
        return p0.ROLE_SIGNAL
    return 'solid' if it.kind == 'solid' else 'line'


def solve(sheet: Sheet, frame, keepouts, banned: set, settings,
          pads: dict[str, float] | None = None) -> tuple[list[Unit], list[tuple], dict]:
    """Solve one round. Returns (units, [(unit, chosen candidate or None)] for active units, stats)."""
    units, locked = build_units(sheet, pads)
    member_orders = {m.order for u in units for m in u.members + u.halos}
    tagged = []
    for it in sheet.items:
        tag = it.attrs.get(p0.ATTR_TAG)
        if tag and it.kind != 'text' and it.role in OWNER_SHAPE_ROLES and it.geom is not None:
            tagged.append((tag, it.geom))
    halo_orders = {h.order for u in units for h in u.halos}
    base_ink, base_kind = [], []
    for it in sheet.items:
        if it.kind == 'text' or it.geom is None or it.geom.is_empty:
            continue
        if it.role in (p0.ROLE_TITLE_BLOCK,):
            continue
        base_ink.append(it)
        base_kind.append(_ink_kind(it))
    fixed_texts_all = [it for it in sheet.items if it.kind == 'text' and not it.halo and
                       it.order not in member_orders and it.order not in halo_orders]
    # 1) current state of every unit against everything else
    for u in units:
        own_lead = {it.order for it, _ in u.leaders}
        ink = [(it.geom, k) for it, k in zip(base_ink, base_kind) if it.order not in own_lead]
        others = [m.geom for v in units if v is not u for m in v.members] + [t.geom for t in fixed_texts_all]
        fx = Fixed([g for g, _ in ink], [k for _, k in ink], others)
        u.block0 = sorted(_blocked([u.geom0], fx, u.clip, frame, keepouts)[0])
    bad = [u for u in units if u.block0]
    if not bad:
        return units, [], {'units': len(units), 'locked': len(locked), 'blocked': 0, 'active': 0,
                           'status': 'clean'}
    tr = STRtree([u.geom0 for u in bad])
    for u in units:
        u.active = bool(u.block0) or len(tr.query(u.geom0, predicate='dwithin', distance=settings.neigh)) > 0
    active = [u for u in units if u.active]
    act_leads = {it.order for u in active for it, _ in u.leaders}
    ink = [(it.geom, k) for it, k in zip(base_ink, base_kind) if it.order not in act_leads]
    ftexts = [m.geom for u in units if not u.active for m in u.members] + [t.geom for t in fixed_texts_all]
    fixed = Fixed([g for g, _ in ink], [k for _, k in ink], ftexts)
    for u in active:
        gen_candidates(u, fixed, tagged, frame, keepouts)
        if u.uid in banned:
            u.cands = [c for c in u.cands if c['kind'] == 'stay']
    # 2) ILP
    var: list[tuple[int, dict | None]] = []
    cost: list[float] = []
    for ui, u in enumerate(active):
        for c in u.cands:
            if not c['block']:
                var.append((ui, c))
                cost.append(c['cost'])
        var.append((ui, None))
        cost.append(M_FALLBACK)
    nz = len(var)
    geoms_v = [active[ui].geom0 if c is None else c['geom'] for ui, c in var]
    lead_v = [(_leader_segs(active[ui], 0.0, 0.0) if c is None else c['leaders']) for ui, c in var]
    pairs: set[tuple[int, int]] = set()
    arr = np.array(geoms_v, dtype=object)
    tree = STRtree(arr)
    qa, qb = tree.query(arr, predicate='dwithin', distance=DELTA_TT)
    for a, b in zip(qa.tolist(), qb.tolist()):
        if a >= b:
            continue
        (ua, ca), (ub, cb) = var[a], var[b]
        if ua == ub or (ca is None and cb is None):
            continue
        pairs.add((a, b))
    lead_items = []
    for vi, segs in enumerate(lead_v):
        for a, b in segs:
            li = _trim(a, b)
            if li is not None:
                lead_items.append((vi, li))
    if lead_items:
        la = np.array([li for _, li in lead_items], dtype=object)
        qa, qb = tree.query(la, predicate='dwithin', distance=DELTA_TT)
        for a, b in zip(qa.tolist(), qb.tolist()):
            va, vb = lead_items[a][0], b
            (ua, ca), (ub, cb) = var[va], var[vb]
            if ua == ub or (ca is None and cb is None):
                continue
            pairs.add((min(va, vb), max(va, vb)))
    cross: list[tuple[int, int]] = []
    items = [(vi, LineString([a, b])) for vi, segs in enumerate(lead_v) for a, b in segs]
    if len(items) > 1:
        la = np.array([li for _, li in items], dtype=object)
        tl = STRtree(la)
        qa, qb = tl.query(la, predicate='crosses')
        cs = set()
        for a, b in zip(qa.tolist(), qb.tolist()):
            va, vb = items[a][0], items[b][0]
            if va >= vb or var[va][0] == var[vb][0] or (va, vb) in pairs:
                continue
            cs.add((va, vb))
        cross = sorted(cs)
    pairs_l = sorted(pairs)
    n = nz + len(cross)
    c_vec = np.array(cost + [W_CROSS] * len(cross), dtype=float)
    rows, cols, vals, lb, ub = [], [], [], [], []
    r = 0
    by_unit: dict[int, list[int]] = {}
    for vi, (ui, _) in enumerate(var):
        by_unit.setdefault(ui, []).append(vi)
    for ui in sorted(by_unit):
        for vi in by_unit[ui]:
            rows.append(r)
            cols.append(vi)
            vals.append(1.0)
        lb.append(1.0)
        ub.append(1.0)
        r += 1
    for a, b in pairs_l:
        rows += [r, r]
        cols += [a, b]
        vals += [1.0, 1.0]
        lb.append(-np.inf)
        ub.append(1.0)
        r += 1
    for j, (a, b) in enumerate(cross):
        rows += [r, r, r]
        cols += [a, b, nz + j]
        vals += [1.0, 1.0, -1.0]
        lb.append(-np.inf)
        ub.append(1.0)
        r += 1
    A = sparse.csr_matrix((vals, (rows, cols)), shape=(r, n))
    res = milp(c_vec, constraints=LinearConstraint(A, lb, ub), integrality=np.ones(n), bounds=Bounds(0, 1),
               options={'time_limit': settings.time_limit, 'node_limit': settings.node_limit, 'disp': False,
                        'presolve': True, 'mip_rel_gap': 0.0})
    status = {0: 'optimal', 1: 'limit', 2: 'infeasible', 3: 'unbounded', 4: 'other'}.get(res.status, str(res.status))
    x = np.round(res.x).astype(int) if res.x is not None else np.zeros(n, dtype=int)
    if res.x is None:
        for ui in by_unit:  # no solution: everything stays
            x[by_unit[ui][-1]] = 1
    chosen: dict[int, dict | None] = {}
    for vi, (ui, c) in enumerate(var):
        if x[vi] == 1:
            chosen[ui] = c
    rows_out = [(u, chosen.get(ui)) for ui, u in enumerate(active)]
    stats = {'units': len(units), 'locked': len(locked), 'blocked': len(bad), 'active': len(active),
             'vars': nz, 'conflicts': len(pairs_l), 'cross': len(cross), 'status': status,
             'wall_cutoff': bool(res.status == 1 and 'time' in str(res.message).lower())}
    return units, rows_out, stats


def edits_for(rows_out: list[tuple]) -> dict[tuple[str, int], svgedit.Edit]:
    """Start-tag edits for the chosen offsets: member and halo text, child tspans, own leader ends."""
    edits: dict[tuple[str, int], svgedit.Edit] = {}
    for u, c in rows_out:
        if c is None or (abs(c['dx']) < 1e-9 and abs(c['dy']) < 1e-9):
            continue
        dx, dy = c['dx'], c['dy']
        for m in u.members + u.halos:
            ldx, ldy = local_delta(m.m, dx, dy)
            edits[(m.name, m.nth)] = svgedit.shift(ldx, ldy)
            for key in m.tspans:
                edits[key] = svgedit.shift(ldx, ldy)
        for it, end in u.leaders:
            ldx, ldy = local_delta(it.m, dx, dy)
            if it.name == 'line':
                k = '1' if end == 0 else '2'
                edits[(it.name, it.nth)] = svgedit.shift(ldx, ldy, 'x' + k, 'y' + k)
            else:
                edits[(it.name, it.nth)] = _shift_polyline_end(end, ldx, ldy)
    return edits


def _shift_polyline_end(end: int, dx: float, dy: float) -> svgedit.Edit:
    def fn(tag: str) -> str:
        val = svgedit.get_attr(tag, 'points') or ''
        nums = [float(v) for v in re.findall(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?', val)]
        pts = [[nums[i], nums[i + 1]] for i in range(0, len(nums) - 1, 2)]
        if not pts:
            return tag
        j = 0 if end == 0 else len(pts) - 1
        pts[j][0] += dx
        pts[j][1] += dy
        return svgedit.set_attr(tag, 'points', ' '.join(f'{svgedit.fmt(a)},{svgedit.fmt(b)}' for a, b in pts))
    return fn


def frame_box(ctx) -> BaseGeometry | None:
    f = getattr(ctx, 'frame', None)
    return box(f.x, f.y, f.x1, f.y1) if f is not None else None


def keepout_boxes(ctx) -> list[BaseGeometry]:
    return [box(k.x, k.y, k.x1, k.y1) for k in (getattr(ctx, 'keepouts', ()) or ())]
