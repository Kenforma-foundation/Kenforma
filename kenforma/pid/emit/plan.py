# SPDX-License-Identifier: AGPL-3.0-only
"""Realize a grid plan (or a subset of it) as placed, routed and labelled geometry.

One function, :func:`realize`, serves the whole-system source and every
detail sheet: a sheet is the subset of tags assigned to it, with empty grid
columns and rows removed (relative placement is kept), plus an off-sheet
flag at the view edge for every cut connection.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from kenforma.pid.emit import p0
from kenforma.pid.emit.grid import Conn, GridPlan
from kenforma.pid.emit.metrics import CAP, text_box, text_width
from kenforma.pid.emit.route import SIDE_INDEX, Router, simplify
from kenforma.pid.emit.svgw import Arc, Circle, Poly, Text, boxes_touch, inflate, seg_hits_box, union_box
from kenforma.pid.emit.symbols import (
    ALL_EQUIPMENT,
    ALL_INSTRUMENTS,
    SIDE_DIR,
    Symbol,
    build_symbol,
    shift,
)
from kenforma.pid.emit.types import EmitStyle

GAP_X = 96.0  # clear space between the widest symbols of neighbouring columns
GAP_Y = 60.0  # clear space between neighbouring row bands
SAT_DY = 72.0  # satellite centre above (below) the tallest item of its row
SAT_DX = 84.0  # satellite beside the satellite it hangs off
MARGIN = 48.0
LINE_GAP = 1.25  # text line pitch / size
FLAG_BODY = 44.0
FLAG_TIP = 16.0
FLAG_H = 24.0
FLAG_INSET = 10.0  # tip to view edge
LABEL_PAD = 2.5
PIPE_CLASSES = frozenset({'process', 'utility', 'relief_inlet', 'vent'})
LABELLED_CLASSES = PIPE_CLASSES
ROLE_OF_CLASS = {'tap': p0.ROLE_IMPULSE, 'signal': p0.ROLE_SIGNAL}
CLASS_ORDER = {'process': 0, 'utility': 0, 'relief_inlet': 1, 'vent': 1, 'tap': 2, 'direct': 2, 'signal': 3}


def snap(v: float, g: float) -> float:
    return round(v / g) * g


def snap_up(v: float, g: float) -> float:
    return math.ceil(v / g - 1e-9) * g


@dataclass
class Placed:
    tag: str
    kind: str
    x: float
    y: float
    sym: Symbol
    sat: bool = False

    def port(self, name: str) -> tuple[float, float, str]:
        p = self.sym.ports[name]
        return (self.x + p.dx, self.y + p.dy, p.side)

    def body(self) -> tuple[float, float, float, float]:
        b = self.sym.box
        return (self.x + b[0], self.y + b[1], self.x + b[2], self.y + b[3])


@dataclass(frozen=True)
class Cut:
    """One end of a cut connection drawn on this sheet."""

    conn: Conn
    tag: str  # on-sheet tag
    port: str
    letter: str
    end: str  # 'a' or 'b' (the flag's register end on this sheet)
    mate: str  # sheet at the other end
    flag_role: str  # 'src' or 'dst'
    phrase: str
    edges: str  # ';'-joined connection ids of the flag


@dataclass
class ViewGeom:
    rects: tuple[tuple[float, float, float, float], ...]  # union = the process view (page pt)
    keepouts: tuple[tuple[float, float, float, float], ...] = ()

    def bounds(self) -> tuple[float, float, float, float]:
        return union_box(self.rects)

    def inside(self, box, pad: float = 0.0) -> bool:
        return any(box[0] >= r[0] + pad and box[1] >= r[1] + pad and box[2] <= r[2] - pad and box[3] <= r[3] - pad
                   for r in self.rects)


@dataclass
class Realized:
    pipes: list = field(default_factory=list)
    hops: list = field(default_factory=list)
    symbols: list = field(default_factory=list)
    junctions: list = field(default_factory=list)
    flags: list = field(default_factory=list)
    texts: list = field(default_factory=list)
    positions: dict[str, tuple[float, float]] = field(default_factory=dict)
    footprints: dict[str, tuple[float, float, float, float]] = field(default_factory=dict)
    routes: dict[str, list[tuple[float, float]]] = field(default_factory=dict)
    bbox: tuple[float, float, float, float] = (0.0, 0.0, 0.0, 0.0)
    warnings: list[str] = field(default_factory=list)
    stats: dict[str, int] = field(default_factory=dict)

    def items(self) -> list:
        return self.pipes + self.hops + self.symbols + self.junctions + self.flags + self.texts


# --- spatial index for label placement ------------------------------------------
class BoxIndex:
    def __init__(self, cell: float = 64.0) -> None:
        self.cell = cell
        self.buckets: dict[tuple[int, int], list[int]] = {}
        self.boxes: list[tuple[tuple[float, float, float, float], str]] = []

    def add(self, box, owner: str = '') -> None:
        k = len(self.boxes)
        self.boxes.append((box, owner))
        c = self.cell
        for i in range(math.floor(box[0] / c), math.floor(box[2] / c) + 1):
            for j in range(math.floor(box[1] / c), math.floor(box[3] / c) + 1):
                self.buckets.setdefault((i, j), []).append(k)

    def add_segment(self, a, b, width: float, owner: str = '') -> None:
        h = width / 2.0
        self.add((min(a[0], b[0]) - h, min(a[1], b[1]) - h, max(a[0], b[0]) + h, max(a[1], b[1]) + h), owner)

    def hits(self, box, ignore: str = '') -> int:
        c = self.cell
        seen: set[int] = set()
        n = 0
        for i in range(math.floor(box[0] / c), math.floor(box[2] / c) + 1):
            for j in range(math.floor(box[1] / c), math.floor(box[3] / c) + 1):
                for k in self.buckets.get((i, j), ()):
                    if k in seen:
                        continue
                    seen.add(k)
                    other, owner = self.boxes[k]
                    if ignore and owner == ignore:
                        continue
                    if boxes_touch(box, other):
                        n += 1
        return n


def describe(ds, tag: str) -> str:
    """Short description written under equipment and battery-limit symbols."""
    t = ds.project.tags[tag]
    text = (t.description or '').strip().rstrip('.')
    if '(' in text:
        text = text.split('(', 1)[0].strip()
    if not text or len(text) > 26:
        text = (t.service or '').strip()
    if len(text) > 26:
        text = text[:26].rsplit(' ', 1)[0]
    return text[:1].upper() + text[1:] if text else ''


def _is_bubble(kind: str) -> bool:
    return kind in ALL_INSTRUMENTS and kind != 'flow_element'


def _bubble_sides(gp: GridPlan, tag: str, host_conn: int | None, host_side: str | None) -> dict[str, str]:
    """Port sides for an ISA bubble from how its ports are used."""
    sides: dict[str, str] = {}
    taken: set[str] = set()
    conns = gp.conns_of(tag)
    if host_conn is not None and host_side is not None:
        for c in conns:
            if c.index == host_conn:
                port = c.ap if c.a == tag else c.bp
                sides[port] = host_side
                taken.add(host_side)
    for c in conns:
        port = c.ap if c.a == tag else c.bp
        if port in sides or port.lower() in ('hi', 'lo'):
            continue
        if c.cls == 'signal':
            prefs = ['W', 'E', 'N', 'S'] if c.b == tag else ['E', 'W', 'N', 'S']
        else:
            prefs = ['S', 'W', 'E', 'N'] if c.b == tag else ['E', 'W', 'N', 'S']
        side = next((s for s in prefs if s not in taken), prefs[0])
        sides[port] = side
        taken.add(side)
    return sides


def realize(ds, gp: GridPlan, style: EmitStyle, subset: set[str] | None = None,
            view: ViewGeom | None = None, cuts: tuple[Cut, ...] = ()) -> Realized:
    out = Realized()
    g = style.grid * 2.0  # routing grid
    keep = set(gp.tags) if subset is None else set(subset) & set(gp.tags)
    mains = [t for t in gp.mains if t in keep]
    sats = [s for s in gp.sat_order if s in keep]
    cell = dict(gp.cell)
    # satellites whose host is not drawn here become main items in an extra row
    loose = [s for s in sats if not gp.host[s][0] or gp.host[s][0] not in keep]
    sats = [s for s in sats if s not in loose]
    if loose:
        extra_row = max((cell[t][1] for t in mains), default=-1) + 1
        for k, s in enumerate(loose):
            cell[s] = (k, extra_row)
        mains = mains + loose

    # --- symbols for main items ----------------------------------------------------
    syms: dict[str, Symbol] = {}
    for t in mains:
        kind = gp.types[t]
        sides = _bubble_sides(gp, t, None, None) if _is_bubble(kind) else None
        syms[t] = build_symbol(t, kind, gp.ports[t], 1.0, sides)

    cols = sorted({cell[t][0] for t in mains})
    rows = sorted({cell[t][1] for t in mains})
    ci = {c: k for k, c in enumerate(cols)}
    ri = {r: k for k, r in enumerate(rows)}
    col_w = [0.0] * len(cols)
    for t in mains:
        k = ci[cell[t][0]]
        col_w[k] = max(col_w[k], syms[t].w, text_width(t, style.tag_pt) + 12.0)
    xs: list[float] = []
    for k, w in enumerate(col_w):
        xs.append(0.0 if k == 0 else snap_up(xs[-1] + col_w[k - 1] / 2.0 + GAP_X + w / 2.0, g))

    placed: dict[str, Placed] = {}
    for t in mains:
        placed[t] = Placed(t, gp.types[t], xs[ci[cell[t][0]]], 0.0, syms[t])
    row_of: dict[str, int] = {t: ri[cell[t][1]] for t in mains}
    up_main = [0.0] * len(rows)
    down_main = [0.0] * len(rows)
    for t in mains:
        r = row_of[t]
        up_main[r] = max(up_main[r], -syms[t].box[1])
        down_main[r] = max(down_main[r], syms[t].box[3])

    def label_reserve(p: Placed) -> tuple[float, float, float, float] | None:
        """Where the tag text (and description) of a symbol goes by default."""
        if p.sym.bubble:
            return None
        b = p.body()
        lines = [p.tag]
        if p.sym.equipment:
            d = describe(ds, p.tag)
            if d:
                lines.append(d)
        w = max(text_width(s, style.tag_pt) for s in lines)
        if p.sat:
            return (b[2] + 3.0, (b[1] + b[3]) / 2.0 - 6.0, b[2] + 3.0 + w, (b[1] + b[3]) / 2.0 + 6.0)
        cx = (b[0] + b[2]) / 2.0
        return (cx - w / 2.0, b[3] + 3.0, cx + w / 2.0, b[3] + 3.0 + LINE_GAP * style.tag_pt * len(lines))

    # --- satellites (row-relative y) -----------------------------------------------
    sat_row: dict[str, int] = {}
    occupied: dict[int, list[tuple[float, float, float, float]]] = {r: [] for r in range(len(rows))}
    for t in mains:
        r = row_of[t]
        occupied[r].append(inflate(placed[t].body(), 8.0))
        res = label_reserve(placed[t])
        if res:
            occupied[r].append(inflate(res, 3.0))
    for s in sats:
        host, hidx = gp.host[s]
        hp = placed[host]
        conn = next(c for c in gp.conns if c.index == hidx)
        hport = conn.ap if conn.a == host else conn.bp
        hx, hy, hside = hp.port(hport)
        kind = gp.types[s]
        if not hp.sat:
            below = hside == 'S'
            my_side = 'N' if below else 'S'
        else:
            below = False
            my_side = {'E': 'W', 'W': 'E', 'N': 'S', 'S': 'N'}[hside]
        sides = _bubble_sides(gp, s, hidx, my_side) if _is_bubble(kind) else None
        sym = build_symbol(s, kind, gp.ports[s], 1.0, sides)
        r = row_of[host] if host in row_of else sat_row[host]
        if not hp.sat:
            anchors = []
            for c in gp.conns_of(s):
                other = c.b if c.a == s else c.a
                if other in placed and not placed[other].sat and row_of.get(other) == r:
                    ox, oy, oside = placed[other].port(c.bp if c.b == other else c.ap)
                    if oside in ('E', 'W'):
                        ox += SIDE_DIR[oside][0] * 24.0
                    anchors.append(ox)
            x0 = snap(sum(anchors) / len(anchors), g) if anchors else hx
            y0 = (down_main[r] + SAT_DY) if below else -(up_main[r] + SAT_DY)
            y0 = snap(y0, g)
            dys = [0.0, -48.0, -96.0] if not below else [0.0, 48.0, 96.0]
        else:
            if kind == 'vent' and hside in ('E', 'W'):
                x0 = snap_up(hx + SIDE_DIR[hside][0] * 36.0, g) if hside == 'E' else snap(hx - 36.0, g)
                y0 = hp.y - 48.0
            else:
                dx, dy = SIDE_DIR[hside]
                x0 = hp.x + dx * SAT_DX
                y0 = hp.y + dy * SAT_DX
            dys = [0.0, -48.0, 48.0, -96.0]
        p = Placed(s, kind, x0, y0, sym, sat=True)
        best = None
        for ddy in dys:
            for k in range(41):
                off = (k + 1) // 2 * g * (1 if k % 2 else -1) if k else 0.0
                p.x, p.y = x0 + off, y0 + ddy
                fp = [inflate(p.body(), 8.0)]
                res = label_reserve(p)
                if res:
                    fp.append(inflate(res, 3.0))
                if not any(boxes_touch(a, b) for a in fp for b in occupied[r]):
                    best = (p.x, p.y, fp)
                    break
            if best:
                break
        if best is None:
            out.warnings.append(f'satellite {s}: no free slot')
            p.x, p.y = x0, y0
            fp = [inflate(p.body(), 8.0)]
        else:
            p.x, p.y, fp = best
        occupied[r].extend(fp)
        placed[s] = p
        sat_row[s] = r

    # --- rows -----------------------------------------------------------------------
    up = list(up_main)
    down = [d + LINE_GAP * style.tag_pt * 2 + 6.0 for d in down_main]
    for s in sats:
        r = sat_row[s]
        b = placed[s].body()
        res = label_reserve(placed[s])
        bb = union_box([b, res]) if res else b
        up[r] = max(up[r], -bb[1] + 6.0)
        down[r] = max(down[r], bb[3] + 6.0)
    ys: list[float] = []
    for r in range(len(rows)):
        ys.append(snap_up(up[0], g) if r == 0 else snap_up(ys[-1] + down[r - 1] + GAP_Y + up[r], g))
    for t, p in placed.items():
        r = row_of[t] if t in row_of else sat_row[t]
        p.y += ys[r]

    # --- normalise into the target area -------------------------------------------
    def all_boxes():
        for p in placed.values():
            yield p.body()
            res = label_reserve(p)
            if res:
                yield res

    bb = union_box(list(all_boxes())) if placed else (0.0, 0.0, 0.0, 0.0)
    if view is None:
        ox = snap_up(MARGIN - bb[0], g)
        oy = snap_up(MARGIN - bb[1], g)
    else:
        area = _content_area(view)
        cw, ch = bb[2] - bb[0], bb[3] - bb[1]
        ox = snap(area[0] + max(0.0, (area[2] - area[0] - cw) / 2.0) - bb[0], g)
        oy = snap(area[1] + max(0.0, (area[3] - area[1] - ch) / 2.0) - bb[1], g)
        if cw > area[2] - area[0] or ch > area[3] - area[1]:
            out.warnings.append(f'content {cw:.0f}x{ch:.0f} pt exceeds the view area '
                                f'{area[2] - area[0]:.0f}x{area[3] - area[1]:.0f} pt')
    for p in placed.values():
        p.x += ox
        p.y += oy

    # --- router set-up ----------------------------------------------------------------
    if view is None:
        bb = union_box(list(all_boxes())) if placed else (0.0, 0.0, 0.0, 0.0)
        rb = (bb[0] - 120.0, bb[1] - 120.0, bb[2] + 120.0, bb[3] + 120.0)
    else:
        rb = view.bounds()
    router = Router(rb, g)
    if view is not None:
        vb = view.bounds()
        # cells outside the view polygon (the title-block corner) and inside keep-outs are blocked
        for i in range(router.i0, router.i1 + 1):
            for j in range(router.j0, router.j1 + 1):
                pt = (i * g, j * g)
                if not view.inside((pt[0], pt[1], pt[0], pt[1]), 6.0):
                    router.blocked.add((i, j))
        del vb
    for p in placed.values():
        router.block(p.body(), 3.0)
        res = label_reserve(p)
        if res:
            router.add_soft(inflate(res, 2.0), 4.0)

    conns = [c for c in gp.conns if c.a in placed and c.b in placed]
    cut_by_conn = {cut.conn.index: cut for cut in cuts if cut.tag in placed}
    # nets: connections that share a port
    parent: dict[str, str] = {}

    def find(k: str) -> str:
        while parent.setdefault(k, k) != k:
            parent[k] = parent[parent[k]]
            k = parent[k]
        return k

    def union(a: str, b: str) -> None:
        parent[find(a)] = find(b)

    for c in conns:
        union(f'{c.a}/{c.ap}', f'{c.b}/{c.bp}')
    for cut in cut_by_conn.values():
        find(f'{cut.tag}/{cut.port}')
    net_ids: dict[str, int] = {}

    def net_of(key: str) -> int:
        root = find(key)
        if root not in net_ids:
            net_ids[root] = len(net_ids) + 1
        return net_ids[root]

    def stub(px: float, py: float, side: str) -> tuple[float, float]:
        dx, dy = SIDE_DIR[side]
        if dx:
            ax = px + dx * style.min_straight
            ax = snap_up(ax, g) if dx > 0 else -snap_up(-ax, g)
            return (ax, snap(py, g))
        ay = py + dy * style.min_straight
        ay = snap_up(ay, g) if dy > 0 else -snap_up(-ay, g)
        return (snap(px, g), ay)

    # --- flags (sheets) ------------------------------------------------------------------
    flag_geo: dict[int, dict] = {}
    if view is not None:
        reserved: list[tuple[float, float, float, float]] = [inflate(p.body(), 6.0) for p in placed.values()]
        reserved += [inflate(r, 2.0) for p in placed.values() if (r := label_reserve(p))]
        for idx in sorted(cut_by_conn):
            cut = cut_by_conn[idx]
            px, py, pside = placed[cut.tag].port(cut.port)
            geo = _place_flag(view, (px, py), pside, cut, reserved, style, g)
            if geo is None:
                out.warnings.append(f'flag {cut.letter}: no free slot on the view edge')
                continue
            flag_geo[idx] = geo
            reserved.append(inflate(geo['box'], 4.0))
            reserved.extend(inflate(b, 2.0) for b in geo['cap_boxes'])
            router.block(geo['box'], 4.0)
            for b in geo['cap_boxes']:
                router.block(b, 2.0)

    # pre-commit stubs so no route runs over a port's stub
    stubs: dict[str, tuple[float, float]] = {}
    for c in conns:
        for tag, port in ((c.a, c.ap), (c.b, c.bp)):
            key = f'{tag}/{port}'
            if key not in stubs:
                px, py, side = placed[tag].port(port)
                stubs[key] = stub(px, py, side)
                router.commit([(snap(px, g) if side in 'NS' else px, snap(py, g) if side in 'EW' else py),
                               stubs[key]], net_of(key), c.cls == 'signal')
    for idx, cut in cut_by_conn.items():
        key = f'{cut.tag}/{cut.port}'
        if key not in stubs:
            px, py, side = placed[cut.tag].port(cut.port)
            stubs[key] = stub(px, py, side)
            router.commit([(px, py), stubs[key]], net_of(key), cut.conn.cls == 'signal')

    # --- routing ------------------------------------------------------------------------------
    def route_between(pa, sa, sidea, pb, sb, sideb, net, signal):
        # facing ports on one line, closer than two stubs: straight
        if sidea in ('E', 'W') and sideb in ('E', 'W') and abs(pa[1] - pb[1]) < 1e-6 and sidea != sideb:
            if (pb[0] - pa[0]) * SIDE_DIR[sidea][0] > 0 and abs(pb[0] - pa[0]) <= 2 * style.min_straight + 2 * g:
                return [pa, pb]
        if sidea in ('N', 'S') and sideb in ('N', 'S') and abs(pa[0] - pb[0]) < 1e-6 and sidea != sideb:
            if (pb[1] - pa[1]) * SIDE_DIR[sidea][1] > 0 and abs(pb[1] - pa[1]) <= 2 * style.min_straight + 2 * g:
                return [pa, pb]
        path = router.route(sa, sidea, sb, sideb, net, signal)
        if path is None:
            out.warnings.append('route failed: straight fallback')
            path = [sa, (sb[0], sa[1]), sb]
        return simplify([pa] + path + [pb])

    order = sorted(conns, key=lambda c: (CLASS_ORDER.get(c.cls, 2), c.index in cut_by_conn,
                                         _manhattan(placed, c), c.index))
    drawn: list[tuple[Conn, list[tuple[float, float]]]] = []
    for c in order:
        if c.cls == 'direct':
            pa = placed[c.a].port(c.ap)
            pb = placed[c.b].port(c.bp)
            out.routes[c.id] = [(pa[0], pa[1]), (pb[0], pb[1])]
            continue
        ka, kb = f'{c.a}/{c.ap}', f'{c.b}/{c.bp}'
        pa = placed[c.a].port(c.ap)
        pb = placed[c.b].port(c.bp)
        net = net_of(ka)
        pts = route_between((pa[0], pa[1]), stubs[ka], pa[2], (pb[0], pb[1]), stubs[kb], pb[2],
                            net, c.cls == 'signal')
        router.commit(pts[1:-1] if len(pts) > 2 else pts, net, c.cls == 'signal')
        out.routes[c.id] = pts
        drawn.append((c, pts))
    for idx in sorted(flag_geo):
        cut = cut_by_conn[idx]
        geo = flag_geo[idx]
        key = f'{cut.tag}/{cut.port}'
        px, py, pside = placed[cut.tag].port(cut.port)
        fport = geo['port']
        fside = geo['in_side']
        router.unblock_point(geo['stub'])
        pts = route_between((px, py), stubs[key], pside, fport, geo['stub'], fside, net_of(key),
                            cut.conn.cls == 'signal')
        if cut.end == 'b' and cut.conn.b == cut.tag:
            pass
        router.commit(pts[1:-1] if len(pts) > 2 else pts, net_of(key), cut.conn.cls == 'signal')
        out.routes[cut.conn.id] = pts
        drawn.append((cut.conn, pts))

    # --- hops ------------------------------------------------------------------------------------
    hops = _find_hops(drawn, style.hop_radius)
    out.stats['hops'] = sum(len(v) for v in hops.values())
    for c, pts in drawn:
        role = ROLE_OF_CLASS.get(c.cls, p0.ROLE_PIPE)
        attrs = ((p0.ATTR_LINE, c.line), (p0.ATTR_EDGE, c.id), (p0.ATTR_KIND, c.cls))
        width = style.signal_width if c.cls in ('signal', 'tap') else style.pipe_width
        dash = style.signal_dash if c.cls == 'signal' else ''
        for piece in _split_at_hops(pts, hops.get(c.id, []), style.hop_radius):
            out.pipes.append(Poly(tuple(piece), role, attrs, width, dash))
        for (hx, hy, vertical) in hops.get(c.id, []):
            r = style.hop_radius
            if vertical:
                out.hops.append(Arc(hx, hy - r, hx, hy + r, r, 1, p0.ROLE_HOP, attrs, width))
            else:
                out.hops.append(Arc(hx - r, hy, hx + r, hy, r, 1, p0.ROLE_HOP, attrs, width))

    # --- symbols -----------------------------------------------------------------------------------
    for t in sorted(placed, key=lambda t: gp.tags.index(t)):
        p = placed[t]
        for part in p.sym.parts:
            out.symbols.append(shift(part, p.x, p.y))

    # --- junctions ---------------------------------------------------------------------------------
    by_port: dict[str, list[tuple[Conn, list]]] = {}
    for c, pts in drawn:
        by_port.setdefault(f'{c.a}/{c.ap}', []).append((c, pts))
        if c.index not in cut_by_conn or cut_by_conn[c.index].tag == c.b:
            by_port.setdefault(f'{c.b}/{c.bp}', []).append((c, pts[::-1]))
    dots: dict[tuple[float, float], list[Conn]] = {}
    for key in sorted(by_port):
        group = by_port[key]
        if len(group) < 2:
            continue
        for pt, members in _branch_points(group, g):
            dots.setdefault(pt, [])
            for m in members:
                if m not in dots[pt]:
                    dots[pt].append(m)
    for pt in sorted(dots):
        members = sorted(dots[pt], key=lambda c: c.index)
        attrs = ((p0.ATTR_LINE, members[0].line), (p0.ATTR_EDGE, ';'.join(m.id for m in members)),
                 (p0.ATTR_KIND, members[0].cls))
        out.junctions.append(Circle(pt[0], pt[1], style.junction_radius, p0.ROLE_JUNCTION, attrs, 0.5, fill='#000000'))

    # --- flags -----------------------------------------------------------------------------------------
    for idx in sorted(flag_geo):
        cut = cut_by_conn[idx]
        geo = flag_geo[idx]
        fa = ((p0.ATTR_FLAG, cut.letter), (p0.ATTR_FLAG_END, cut.end), (p0.ATTR_FLAG_MATE, cut.mate),
              (p0.ATTR_FLAG_ROLE, cut.flag_role), (p0.ATTR_LINE, cut.conn.line), (p0.ATTR_EDGE, cut.edges))
        out.flags.append(Poly(tuple(geo['poly']), p0.ROLE_FLAG, fa, 1.0, closed=True))
        lx, ly = geo['letter']
        out.texts.append(Text(lx, ly, cut.letter, 10.0, p0.ROLE_FLAG_LETTER, ((p0.ATTR_FLAG, cut.letter),),
                              'middle', bold=True))
        for (tx, ty, s, anchor) in geo['captions']:
            out.texts.append(Text(tx, ty, s, style.label_pt, p0.ROLE_FLAG_CAPTION, ((p0.ATTR_FLAG, cut.letter),),
                                  anchor))

    # --- labels ------------------------------------------------------------------------------------------
    index = BoxIndex()
    for c, pts in drawn:
        w = style.pipe_width if c.cls not in ('signal', 'tap') else style.signal_width
        for k in range(len(pts) - 1):
            index.add_segment(pts[k], pts[k + 1], w, f'line:{c.line}')
    for p in placed.values():
        index.add(p.body(), f'tag:{p.tag}')
        for part in p.sym.parts:
            if isinstance(part, Text):
                index.add(shift(part, p.x, p.y).bbox(), f'tag:{p.tag}')
    for f in out.flags:
        index.add(f.bbox(), 'flag')
    for t in out.texts:
        index.add(t.bbox(), 'flag')
    for j in out.junctions:
        index.add(j.bbox(), 'junction')
    dirty = 0
    for t in sorted(placed, key=lambda t: gp.tags.index(t)):
        p = placed[t]
        if p.sym.bubble:
            continue
        lines = [(t, p0.ROLE_TAG, ((p0.ATTR_TAG, t),))]
        if p.sym.equipment:
            d = describe(ds, t)
            if d:
                lines.append((d, p0.ROLE_LABEL, ((p0.ATTR_OWNER, t),)))
        texts, clean = _place_stack(p.body(), lines, style.tag_pt, index, view, prefer_side=p.sat)
        dirty += 0 if clean else 1
        for tx in texts:
            index.add(inflate(tx.bbox(), 0.5), f'text:{t}')
        out.texts.extend(texts)
    # line numbers, one per line on this drawing
    line_segs: dict[str, list[tuple[tuple[float, float], tuple[float, float]]]] = {}
    line_first: dict[str, int] = {}
    for c, pts in drawn:
        if c.cls not in LABELLED_CLASSES:
            continue
        line_first.setdefault(c.line, c.index)
        line_first[c.line] = min(line_first[c.line], c.index)
        for k in range(len(pts) - 1):
            line_segs.setdefault(c.line, []).append((pts[k], pts[k + 1]))
    for line in sorted(line_segs, key=lambda ln: line_first[ln]):
        tx, clean = _place_line_label(line, line_segs[line], style.label_pt, index, view)
        if tx is None:
            out.warnings.append(f'line label {line}: no room')
            continue
        dirty += 0 if clean else 1
        index.add(inflate(tx.bbox(), 0.5), f'text:{line}')
        out.texts.append(tx)
    out.stats['labels_dirty'] = dirty

    # --- outputs -------------------------------------------------------------------------------------------
    for t, p in placed.items():
        out.positions[t] = (p.x, p.y)
        boxes = [p.body()]
        boxes += [tx.bbox() for tx in out.texts
                  if dict(tx.attrs).get(p0.ATTR_TAG) == t or dict(tx.attrs).get(p0.ATTR_OWNER) == t]
        out.footprints[t] = union_box(boxes)
    allb = [i.bbox() for i in out.items()]
    out.bbox = union_box(allb) if allb else (0.0, 0.0, 0.0, 0.0)
    out.stats['routes'] = len(drawn)
    return out


def _manhattan(placed, c: Conn) -> float:
    a = placed[c.a]
    b = placed[c.b]
    return abs(a.x - b.x) + abs(a.y - b.y)


def _content_area(view: ViewGeom) -> tuple[float, float, float, float]:
    """Area for symbols: the view's top band inset by room for flags and captions."""
    r = view.rects[0]
    return (r[0] + 150.0, r[1] + 110.0, r[2] - 150.0, r[3] - 90.0)


def _place_flag(view: ViewGeom, port, pside: str, cut: Cut, reserved, style: EmitStyle, g: float):
    """Flag at the view edge: tip FLAG_INSET inside the edge, axis normal to the edge, line from the port."""
    vb = view.bounds()
    px, py = port
    # edge order: the port's own direction first, then the nearest others
    dist = {
        'E': vb[2] - px, 'W': px - vb[0], 'N': py - vb[1], 'S': vb[3] - py,
    }
    order = [pside] + sorted((s for s in 'NESW' if s != pside), key=lambda s: (dist[s], 'ESWN'.index(s)))
    length = FLAG_BODY + FLAG_TIP
    phrase = cut.phrase
    direction = f'to sheet {cut.mate}' if cut.flag_role == 'src' else f'from sheet {cut.mate}'
    pt = style.label_pt
    for side in order:
        ax, ay = SIDE_DIR[side]
        horizontal = side in ('E', 'W')
        base = py if horizontal else px
        for k in range(61):
            off = (k + 1) // 2 * g * (1 if k % 2 else -1) if k else 0.0
            t = snap(base, g) + off
            if horizontal:
                edge = _edge_at(view, side, t, horizontal=True)
                if edge is None:
                    continue
                tip = (edge - ax * FLAG_INSET, t)
            else:
                edge = _edge_at(view, side, t, horizontal=False)
                if edge is None:
                    continue
                tip = (t, edge - ay * FLAG_INSET)
            fport = (tip[0] - ax * length, tip[1] - ay * length)
            qx, qy = -ay, ax  # transverse unit
            h = FLAG_H / 2.0
            bx, by = fport[0] + ax * FLAG_BODY, fport[1] + ay * FLAG_BODY
            poly = [
                (fport[0] + qx * h, fport[1] + qy * h),
                (bx + qx * h, by + qy * h),
                tip,
                (bx - qx * h, by - qy * h),
                (fport[0] - qx * h, fport[1] - qy * h),
            ]
            poly = [(round(x, 2), round(y, 2)) for x, y in poly]
            box = union_box([(x, y, x, y) for x, y in poly])
            cx, cy = fport[0] + ax * FLAG_BODY / 2.0, fport[1] + ay * FLAG_BODY / 2.0
            letter = (cx, cy + 3.6)
            caps = []
            if horizontal:
                anchor = 'end' if side == 'E' else 'start'
                x_text = tip[0]
                y_dir = box[3] + 3.5 + CAP * pt
                caps = [(x_text, y_dir, direction, anchor)]
                if phrase:
                    caps.insert(0, (x_text, box[1] - 3.5 - 0.24 * pt, phrase, anchor))
            else:
                x_text = box[2] + 4.0
                yc = (box[1] + box[3]) / 2.0
                caps = [(x_text, yc - 2.0, phrase, 'start'), (x_text, yc - 2.0 + LINE_GAP * pt, direction, 'start')] \
                    if phrase else [(x_text, yc + 3.0, direction, 'start')]
            cap_boxes = [text_box(s, x, y, pt, a) for (x, y, s, a) in caps]
            allb = [box] + cap_boxes
            if not all(view.inside(b, 2.0) for b in allb):
                continue
            if any(boxes_touch(inflate(b, 3.0), r) for b in allb for r in reserved):
                continue
            stub_end = (fport[0] - ax * style.min_straight, fport[1] - ay * style.min_straight)
            if horizontal:
                sx = stub_end[0]
                sx = -snap_up(-sx, g) if ax > 0 else snap_up(sx, g)
                stub_end = (sx, fport[1])
            else:
                sy = stub_end[1]
                sy = -snap_up(-sy, g) if ay > 0 else snap_up(sy, g)
                stub_end = (fport[0], sy)
            in_side = {'E': 'W', 'W': 'E', 'N': 'S', 'S': 'N'}[side]
            return {'poly': poly, 'box': box, 'port': fport, 'stub': stub_end, 'in_side': in_side,
                    'letter': letter, 'captions': caps, 'cap_boxes': cap_boxes, 'side': side}
    return None


def _edge_at(view: ViewGeom, side: str, t: float, horizontal: bool) -> float | None:
    """Coordinate of the view edge on ``side`` at transverse coordinate ``t``."""
    best = None
    for r in view.rects:
        if horizontal:
            if not (r[1] + 30.0 <= t <= r[3] - 30.0):
                continue
            v = r[2] if side == 'E' else r[0]
            best = v if best is None else (max(best, v) if side == 'E' else min(best, v))
        else:
            if not (r[0] + 30.0 <= t <= r[2] - 30.0):
                continue
            v = r[3] if side == 'S' else r[1]
            best = v if best is None else (max(best, v) if side == 'S' else min(best, v))
    return best


def _find_hops(drawn, r: float) -> dict[str, list[tuple[float, float, bool]]]:
    """Crossings between pipes (not signals). The horizontal run hops; near its ends the vertical one does."""
    segs = []
    for c, pts in drawn:
        if c.cls == 'signal':
            continue
        for k in range(len(pts) - 1):
            a, b = pts[k], pts[k + 1]
            segs.append((c, a, b))
    hs = [(c, a, b) for c, a, b in segs if abs(a[1] - b[1]) < 1e-6 and abs(a[0] - b[0]) > 1e-6]
    vs = [(c, a, b) for c, a, b in segs if abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) > 1e-6]
    out: dict[str, list[tuple[float, float, bool]]] = {}
    for ch, ha, hb in hs:
        y = ha[1]
        x0, x1 = sorted((ha[0], hb[0]))
        for cv, va, vb in vs:
            if cv.id == ch.id:
                continue
            x = va[0]
            y0, y1 = sorted((va[1], vb[1]))
            if not (x0 < x < x1 and y0 < y < y1):
                continue
            if x - x0 > r + 1.0 and x1 - x > r + 1.0:
                out.setdefault(ch.id, []).append((x, y, False))
            elif y - y0 > r + 1.0 and y1 - y > r + 1.0:
                out.setdefault(cv.id, []).append((x, y, True))
    for k in out:
        out[k] = sorted(set(out[k]))
    return out


def _split_at_hops(pts, hops, r: float):
    if not hops:
        return [pts]
    pieces = []
    cur = [pts[0]]
    for k in range(len(pts) - 1):
        a, b = pts[k], pts[k + 1]
        here = []
        for (hx, hy, vertical) in hops:
            if vertical and abs(a[0] - hx) < 1e-6 and abs(b[0] - hx) < 1e-6 and min(a[1], b[1]) < hy < max(a[1], b[1]):
                here.append((abs(hy - a[1]), hx, hy, vertical))
            if not vertical and abs(a[1] - hy) < 1e-6 and abs(b[1] - hy) < 1e-6 and min(a[0], b[0]) < hx < max(a[0], b[0]):
                here.append((abs(hx - a[0]), hx, hy, vertical))
        for _d, hx, hy, vertical in sorted(here):
            if vertical:
                sgn = 1.0 if b[1] > a[1] else -1.0
                cur.append((hx, hy - sgn * r))
                pieces.append(cur)
                cur = [(hx, hy + sgn * r)]
            else:
                sgn = 1.0 if b[0] > a[0] else -1.0
                cur.append((hx - sgn * r, hy))
                pieces.append(cur)
                cur = [(hx + sgn * r, hy)]
        cur.append(b)
    pieces.append(cur)
    return [simplify(pc) for pc in pieces if len(pc) >= 2]


def _densify(pts, g: float, extra=()) -> list[tuple[float, float]]:
    """Points along an orthogonal route: every absolute ``g`` grid line it crosses and every
    ``extra`` point on it (the other routes' bends), so routes sharing a run share points."""
    out = [(round(pts[0][0], 2), round(pts[0][1], 2))]
    for k in range(len(pts) - 1):
        (x0, y0), (x1, y1) = pts[k], pts[k + 1]
        length = abs(x1 - x0) + abs(y1 - y0)
        if length < 1e-9:
            continue
        ts = {1.0}
        if abs(y1 - y0) < 1e-9 or abs(x1 - x0) < 1e-9:
            a0, a1 = (x0, x1) if abs(y1 - y0) < 1e-9 else (y0, y1)
            lo, hi = min(a0, a1), max(a0, a1)
            v = math.ceil(lo / g) * g
            while v < hi:
                if v > lo:
                    ts.add((v - a0) / (a1 - a0))
                v += g
            for ex, ey in extra:
                if abs(y1 - y0) < 1e-9 and abs(ey - y0) < 0.01 and lo < ex < hi:
                    ts.add((ex - x0) / (x1 - x0))
                if abs(x1 - x0) < 1e-9 and abs(ex - x0) < 0.01 and lo < ey < hi:
                    ts.add((ey - y0) / (y1 - y0))
        for t in sorted(ts):
            out.append((round(x0 + (x1 - x0) * t, 2), round(y0 + (y1 - y0) * t, 2)))
    return out


def _branch_points(group, g: float):
    """Points where routes leaving one port part ways (tee dots)."""
    bends = {(round(x, 2), round(y, 2)) for _c, pts in group for x, y in pts}
    seqs = [(c, _densify(pts, g, bends)) for c, pts in group]
    out = []

    def walk(members, k):
        while True:
            nxt: dict[tuple[float, float], list] = {}
            ended = []
            for c, seq in members:
                if k + 1 < len(seq):
                    nxt.setdefault(seq[k + 1], []).append((c, seq))
                else:
                    ended.append((c, seq))
            if len(nxt) == 1 and not ended:
                members = next(iter(nxt.values()))
                k += 1
                continue
            if k > 0 and (len(nxt) > 1 or (ended and nxt)):
                out.append((members[0][1][k], [c for c, _s in members]))
            for key in sorted(nxt):
                if len(nxt[key]) > 1:
                    walk(nxt[key], k + 1)
            return

    walk(seqs, 0)
    return out


def _clean(box, index: BoxIndex, view: ViewGeom | None, ignore: str = '') -> int:
    n = index.hits(inflate(box, LABEL_PAD), ignore)
    if view is not None and not view.inside(box, 4.0):
        n += 100
    return n


def _place_stack(body, lines, size: float, index: BoxIndex, view, prefer_side: bool = False):
    """Tag text (and description) next to a symbol: first clean candidate wins."""
    pitch = LINE_GAP * size
    hgt = pitch * (len(lines) - 1) + CAP * size + 0.24 * size
    cx = (body[0] + body[2]) / 2.0
    cy = (body[1] + body[3]) / 2.0
    cands = []
    for extra in (0.0, 8.0, 16.0, 28.0):
        cands.append(('middle', cx, body[3] + 4.0 + extra + CAP * size))  # below
        cands.append(('middle', cx, body[1] - 4.0 - extra - hgt + CAP * size))  # above
    side_c = []
    for extra in (0.0, 8.0):
        side_c.append(('start', body[2] + 4.5 + extra, cy - 4.0 - hgt + CAP * size))  # right, above the centre line
        side_c.append(('start', body[2] + 4.5 + extra, cy + 4.0 + CAP * size))  # right, below
        side_c.append(('end', body[0] - 4.5 - extra, cy - 4.0 - hgt + CAP * size))
        side_c.append(('end', body[0] - 4.5 - extra, cy + 4.0 + CAP * size))
        side_c.append(('start', body[2] + 4.5 + extra, cy - hgt / 2.0 + CAP * size))
        side_c.append(('end', body[0] - 4.5 - extra, cy - hgt / 2.0 + CAP * size))
    cands = side_c + cands if prefer_side else cands + side_c
    for dx in (24.0, -24.0, 48.0, -48.0):
        cands.append(('middle', cx + dx, body[3] + 6.0 + CAP * size))
        cands.append(('middle', cx + dx, body[1] - 6.0 - hgt + CAP * size))
    best = None
    for anchor, x, y in cands:
        texts = [Text(x, y + k * pitch, s, size, role, attrs, anchor) for k, (s, role, attrs) in enumerate(lines)]
        score = sum(_clean(t.bbox(), index, view) for t in texts)
        if score == 0:
            return texts, True
        if best is None or score < best[0]:
            best = (score, texts)
    return best[1], False


def _place_line_label(line: str, segs, size: float, index: BoxIndex, view):
    w = text_width(line, size)
    cands = []
    ordered = sorted(segs, key=lambda s: (-(abs(s[1][0] - s[0][0]) + abs(s[1][1] - s[0][1])), s))
    for a, b in ordered:
        if abs(a[1] - b[1]) < 1e-6:
            length = abs(b[0] - a[0])
            if length < w + 12.0:
                continue
            x0 = min(a[0], b[0])
            for frac in (0.5, 0.4, 0.6, 0.3, 0.7, 0.2, 0.8):
                x = x0 + length * frac
                if x - w / 2.0 < x0 + 5.0 or x + w / 2.0 > x0 + length - 5.0:
                    continue
                for gap in (4.0, 9.0):
                    cands.append(('middle', x, a[1] - gap - 0.24 * size))
                    cands.append(('middle', x, a[1] + gap + CAP * size))
        else:
            length = abs(b[1] - a[1])
            if length < 24.0:
                continue
            y0 = min(a[1], b[1])
            for frac in (0.5, 0.3, 0.7):
                y = y0 + length * frac + CAP * size / 2.0
                for gap in (4.0, 9.0):
                    cands.append(('start', a[0] + gap, y))
                    cands.append(('end', a[0] - gap, y))
    # fallback: free spots around the line's segments (short lines)
    for a, b in ordered:
        mx, my = (a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0
        for r in (12.0, 20.0, 30.0, 42.0):
            cands.append(('start', mx + r * 0.5, my - r))
            cands.append(('start', mx + r * 0.5, my + r + CAP * size))
            cands.append(('end', mx - r * 0.5, my - r))
            cands.append(('end', mx - r * 0.5, my + r + CAP * size))
            cands.append(('start', mx + r, my + CAP * size / 2.0))
            cands.append(('end', mx - r, my + CAP * size / 2.0))
    best = None
    for anchor, x, y in cands:
        t = Text(x, y, line, size, p0.ROLE_LABEL, ((p0.ATTR_OWNER, line),), anchor)
        score = _clean(t.bbox(), index, view)
        if score == 0:
            return t, True
        if best is None or score < best[0]:
            best = (score, t)
    if best is None:
        return None, False
    return best[1], False


def side_index(side: str) -> int:
    return SIDE_INDEX[side]


def seg_box_hit(a, b, box) -> bool:
    return seg_hits_box(a, b, box)
