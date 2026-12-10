# SPDX-License-Identifier: AGPL-3.0-only
"""Read one sheet SVG into page-space geometry for the label placer.

Every drawn element becomes an :class:`Item` with its element name and nth
(the ``svgedit`` key), its ``data-*`` attributes, its accumulated transform
and a shapely geometry in page pt. Text boxes use the DejaVu Sans advance
table that the drawing backends measure with. Nothing here edits the SVG.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field

from shapely.affinity import affine_transform
from shapely.geometry import LineString, Point, Polygon, box
from shapely.geometry.base import BaseGeometry

from kenforma.drawing.layout._dejavu_advances import REGULAR_ADVANCES, UNITS_PER_EM
from kenforma.pid.emit import p0

Matrix = tuple[float, float, float, float, float, float]  # a b c d e f (SVG order)
IDENTITY: Matrix = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)

ASCENT = 0.76  # text box top above the baseline, em
DESCENT = 0.24  # text box bottom below the baseline, em
DEFAULT_PT = 8.0

SKIP = frozenset({'defs', 'clipPath', 'mask', 'symbol', 'marker', 'style', 'title', 'desc', 'metadata',
                  'pattern', 'linearGradient', 'radialGradient', 'filter', 'script'})
INHERITED = ('font-size', 'text-anchor', 'fill', 'stroke', 'stroke-width', 'font-family')
_NUM = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')
_TF = re.compile(r'(matrix|translate|scale|rotate|skewX|skewY)\s*\(([^)]*)\)')


def local(tag: str) -> str:
    return tag.rsplit('}', 1)[-1] if isinstance(tag, str) else ''


def mul(m: Matrix, n: Matrix) -> Matrix:
    """m then n applied inside: page = m * (n * p)."""
    a, b, c, d, e, f = m
    a2, b2, c2, d2, e2, f2 = n
    return (a * a2 + c * b2, b * a2 + d * b2, a * c2 + c * d2, b * c2 + d * d2,
            a * e2 + c * f2 + e, b * e2 + d * f2 + f)


def parse_transform(text: str | None) -> Matrix:
    m = IDENTITY
    for name, args in _TF.findall(text or ''):
        v = [float(x) for x in _NUM.findall(args)]
        if name == 'matrix' and len(v) == 6:
            t = tuple(v)
        elif name == 'translate':
            t = (1.0, 0.0, 0.0, 1.0, v[0] if v else 0.0, v[1] if len(v) > 1 else 0.0)
        elif name == 'scale':
            sx = v[0] if v else 1.0
            t = (sx, 0.0, 0.0, v[1] if len(v) > 1 else sx, 0.0, 0.0)
        elif name == 'rotate':
            r = math.radians(v[0] if v else 0.0)
            cs, sn = math.cos(r), math.sin(r)
            t = (cs, sn, -sn, cs, 0.0, 0.0)
            if len(v) == 3:
                t = mul(mul((1.0, 0.0, 0.0, 1.0, v[1], v[2]), t), (1.0, 0.0, 0.0, 1.0, -v[1], -v[2]))
        elif name == 'skewX':
            t = (1.0, 0.0, math.tan(math.radians(v[0] if v else 0.0)), 1.0, 0.0, 0.0)
        elif name == 'skewY':
            t = (1.0, math.tan(math.radians(v[0] if v else 0.0)), 0.0, 1.0, 0.0, 0.0)
        else:
            continue
        m = mul(m, t)
    return m


def local_delta(m: Matrix, dx: float, dy: float) -> tuple[float, float]:
    """Page shift (dx, dy) expressed in the element's own coordinates."""
    a, b, c, d, _, _ = m
    det = a * d - b * c
    if abs(det) < 1e-12:
        return dx, dy
    return (d * dx - c * dy) / det, (-b * dx + a * dy) / det


def apply_matrix(g: BaseGeometry, m: Matrix) -> BaseGeometry:
    if m == IDENTITY:
        return g
    a, b, c, d, e, f = m
    return affine_transform(g, [a, c, b, d, e, f])


def num(v: str | None, default: float = 0.0) -> float:
    if v is None:
        return default
    found = _NUM.search(v)
    return float(found.group(0)) if found else default


def style_map(el: ET.Element) -> dict[str, str]:
    out = {}
    for part in (el.get('style') or '').split(';'):
        if ':' in part:
            k, v = part.split(':', 1)
            out[k.strip()] = v.strip()
    return out


def text_width(text: str, size: float) -> float:
    units = sum(REGULAR_ADVANCES.get(ord(ch), UNITS_PER_EM) for ch in text)
    return units / UNITS_PER_EM * size


def text_box(x: float, y: float, text: str, size: float, anchor: str) -> Polygon:
    w = text_width(text, size)
    x0 = x - (w / 2 if anchor == 'middle' else w if anchor == 'end' else 0.0)
    return box(x0, y - ASCENT * size, x0 + w, y + DESCENT * size)


def _path_polylines(d: str) -> tuple[list[list[tuple[float, float]]], bool]:
    """Path data -> polylines (curves sampled) and whether every subpath is closed."""
    toks = re.findall(r'[MmLlHhVvZzCcSsQqTtAa]|' + _NUM.pattern, d or '')
    polys: list[list[tuple[float, float]]] = []
    cur: list[tuple[float, float]] = []
    x = y = sx = sy = 0.0
    closed_all = True
    cmd = ''
    i = 0

    def take(n):
        nonlocal i
        vals = [float(t) for t in toks[i:i + n]]
        i += n
        return vals

    while i < len(toks):
        t = toks[i]
        if re.match(r'[A-Za-z]', t):
            cmd = t
            i += 1
            if cmd in 'Zz':
                if cur:
                    cur.append((sx, sy))
                    polys.append(cur)
                cur = []
                x, y = sx, sy
                continue
        elif not cmd:
            break
        rel = cmd.islower()
        c = cmd.upper()
        ox, oy = (x, y) if rel else (0.0, 0.0)
        try:
            if c == 'M':
                if cur:
                    polys.append(cur)
                    closed_all = False
                px, py = take(2)
                x, y = ox + px, oy + py
                sx, sy = x, y
                cur = [(x, y)]
                cmd = 'l' if rel else 'L'
            elif c == 'L' or c == 'T':
                px, py = take(2)
                x, y = ox + px, oy + py
                cur.append((x, y))
            elif c == 'H':
                (px,) = take(1)
                x = ox + px
                cur.append((x, y))
            elif c == 'V':
                (py,) = take(1)
                y = (y if rel else 0.0) + py
                cur.append((x, y))
            elif c in 'CSQ':
                n = {'C': 6, 'S': 4, 'Q': 4}[c]
                v = take(n)
                pts = [(ox + v[j], oy + v[j + 1]) for j in range(0, n, 2)]
                p_start = (x, y)
                ctrl = pts[:-1]
                end = pts[-1]
                for k in range(1, 9):
                    s = k / 8.0
                    if len(ctrl) == 2:
                        (c1x, c1y), (c2x, c2y) = ctrl
                        bx = (1 - s) ** 3 * p_start[0] + 3 * (1 - s) ** 2 * s * c1x + 3 * (1 - s) * s * s * c2x \
                            + s ** 3 * end[0]
                        by = (1 - s) ** 3 * p_start[1] + 3 * (1 - s) ** 2 * s * c1y + 3 * (1 - s) * s * s * c2y \
                            + s ** 3 * end[1]
                    else:
                        (c1x, c1y), = ctrl
                        bx = (1 - s) ** 2 * p_start[0] + 2 * (1 - s) * s * c1x + s * s * end[0]
                        by = (1 - s) ** 2 * p_start[1] + 2 * (1 - s) * s * c1y + s * s * end[1]
                    cur.append((bx, by))
                x, y = end
            elif c == 'A':
                v = take(7)
                ex, ey = ox + v[5], oy + v[6]
                # chord midpoint pushed out by the radius gives a fair box for small arcs
                mx, my = (x + ex) / 2, (y + ey) / 2
                ln = math.hypot(ex - x, ey - y) or 1.0
                r = min(abs(v[0]), abs(v[1]))
                h = max(0.0, r - math.sqrt(max(0.0, r * r - (ln / 2) ** 2))) if r >= ln / 2 else r
                sgn = 1.0 if int(v[4]) else -1.0
                cur.append((mx + sgn * (ey - y) / ln * h * -1, my + sgn * (ex - x) / ln * h))
                cur.append((ex, ey))
                x, y = ex, ey
            else:
                i += 1
        except ValueError:
            break
    if cur:
        polys.append(cur)
        if len(cur) < 2 or cur[0] != cur[-1]:
            closed_all = False
    return [p for p in polys if len(p) >= 2], closed_all and bool(polys)


@dataclass
class Item:
    name: str
    nth: int
    attrs: dict[str, str]
    m: Matrix
    geom: BaseGeometry | None  # page-space geometry: text box, stroke line, outline ring or solid area
    kind: str  # 'text', 'stroke', 'solid' or 'outline'
    order: int  # paint order
    role: str = ''
    text: str = ''
    size: float = DEFAULT_PT
    anchor: str = 'start'
    x: float = 0.0
    y: float = 0.0
    halo: bool = False
    view: str = ''  # nearest ancestor data-view
    clip: BaseGeometry | None = None  # ancestor clip rectangle, page space
    tspans: list[tuple[str, int]] = field(default_factory=list)  # (name, nth) of child tspans with x/y
    ends: tuple[tuple[float, float], tuple[float, float]] | None = None  # page-space ends of a line / polyline

    @property
    def owner(self) -> str:
        return self.attrs.get(p0.ATTR_OWNER) or self.attrs.get(p0.ATTR_TAG) or ''


@dataclass
class Sheet:
    items: list[Item]
    width: float
    height: float
    counts: dict[str, int]  # element name -> start tags seen


def _paint(el: ET.Element, inh: dict[str, str], name: str) -> tuple[bool, bool]:
    """(has fill, has stroke) with SVG defaults (fill black, no stroke)."""
    st = style_map(el)
    fill = st.get('fill', el.get('fill', inh.get('fill', 'black')))
    stroke = st.get('stroke', el.get('stroke', inh.get('stroke', 'none')))
    has_fill = fill not in ('none', 'transparent') and name not in ('line', 'polyline')
    return has_fill, stroke not in ('none', 'transparent', '')


def read(svg: str) -> Sheet:
    root = ET.fromstring(svg)
    vb = [float(v) for v in _NUM.findall(root.get('viewBox') or '')]
    width = vb[2] if len(vb) == 4 else num(root.get('width'), 0.0)
    height = vb[3] if len(vb) == 4 else num(root.get('height'), 0.0)
    clips: dict[str, BaseGeometry] = {}
    for cp in root.iter():
        if local(cp.tag) != 'clipPath' or not cp.get('id'):
            continue
        cm = parse_transform(cp.get('transform'))
        parts = []
        for ch in cp:
            if local(ch.tag) == 'rect':
                g = box(num(ch.get('x')), num(ch.get('y')), num(ch.get('x')) + num(ch.get('width')),
                        num(ch.get('y')) + num(ch.get('height')))
                parts.append(apply_matrix(g, mul(cm, parse_transform(ch.get('transform')))))
            elif local(ch.tag) == 'polygon':
                v = [float(t) for t in _NUM.findall(ch.get('points') or '')]
                if len(v) >= 6:
                    parts.append(apply_matrix(Polygon(list(zip(v[0::2], v[1::2]))), cm))
        if parts:
            g = parts[0]
            for p in parts[1:]:
                g = g.union(p)
            clips[cp.get('id')] = g

    items: list[Item] = []
    counts: dict[str, int] = {}
    order = [0]

    def nth_of(name: str) -> int:
        n = counts.get(name, 0)
        counts[name] = n + 1
        return n

    def walk(el, m, inh, skip, view, clip, role):
        name = local(el.tag)
        n = nth_of(name)
        if name in SKIP:
            skip = True
        em = mul(m, parse_transform(el.get('transform')))
        st = style_map(el)
        inh2 = dict(inh)
        for k in INHERITED:
            v = st.get(k, el.get(k))
            if v is not None:
                inh2[k] = v
        view2 = el.get(p0.ATTR_VIEW) or view
        cref = el.get('clip-path') or st.get('clip-path')
        clip2 = clip
        if cref:
            found = re.search(r'#([^)\s]+)', cref)
            if found and found.group(1) in clips:
                clip2 = apply_matrix(clips[found.group(1)], m)
        role2 = el.get(p0.ATTR_ROLE) or role
        if not skip:
            item = _item(el, name, n, em, inh2, role2)
            if item is not None:
                order[0] += 1
                item.order = order[0]
                item.view = view2 or ''
                item.clip = clip2
                items.append(item)
                if name == 'text':
                    for ch in el.iter():
                        if ch is el:
                            continue
                        cn = local(ch.tag)
                        cnth = nth_of(cn)
                        if cn == 'tspan' and (ch.get('x') is not None or ch.get('y') is not None):
                            item.tspans.append((cn, cnth))
                    return
        for ch in el:
            walk(ch, em, inh2, skip, view2, clip2, role2)

    def _item(el, name, n, em, inh, role):
        attrs = {k: v for k, v in el.attrib.items() if k.startswith('data-')}
        own_role = el.get(p0.ATTR_ROLE) or ''
        if own_role:
            attrs[p0.ATTR_ROLE] = own_role
        has_fill, has_stroke = _paint(el, inh, name)
        if name == 'text':
            txt = ''.join(el.itertext()).strip()
            if not txt:
                return None
            size = num(inh.get('font-size'), DEFAULT_PT)
            anchor = inh.get('text-anchor', 'start')
            x, y = num(el.get('x')), num(el.get('y'))
            g = apply_matrix(text_box(x, y, txt, size, anchor), em)
            halo = has_stroke and num(inh.get('stroke-width'), 1.0) >= 1.0
            return Item(name, n, attrs, em, g, 'text', 0, role=own_role or role, text=txt, size=size, anchor=anchor,
                        x=x, y=y, halo=halo)
        g: BaseGeometry | None = None
        kind = 'stroke'
        ends = None
        if name == 'line':
            a = (num(el.get('x1')), num(el.get('y1')))
            b = (num(el.get('x2')), num(el.get('y2')))
            g = LineString([a, b]) if a != b else Point(a)
            ends = (a, b)
        elif name in ('polyline', 'polygon'):
            v = [float(t) for t in _NUM.findall(el.get('points') or '')]
            pts = list(zip(v[0::2], v[1::2]))
            if len(pts) < 2:
                return None
            if name == 'polygon' and len(pts) >= 3:
                poly = Polygon(pts)
                g, kind = (poly, 'solid') if has_fill else (poly.exterior, 'outline')
            else:
                g = LineString(pts)
                ends = (pts[0], pts[-1])
        elif name == 'rect':
            x, y = num(el.get('x')), num(el.get('y'))
            w, h = num(el.get('width')), num(el.get('height'))
            if w <= 0 or h <= 0:
                return None
            r = box(x, y, x + w, y + h)
            g, kind = (r, 'solid') if has_fill else (r.exterior, 'outline')
        elif name in ('circle', 'ellipse'):
            cx, cy = num(el.get('cx')), num(el.get('cy'))
            rx = num(el.get('r')) if name == 'circle' else num(el.get('rx'))
            ry = num(el.get('r')) if name == 'circle' else num(el.get('ry'))
            if rx <= 0 or ry <= 0:
                return None
            c = Point(cx, cy).buffer(1.0, 16)
            c = affine_transform(c, [rx, 0, 0, ry, cx - cx * rx, cy - cy * ry])
            g, kind = (c, 'solid') if has_fill else (c.exterior, 'outline')
        elif name == 'path':
            polys, closed = _path_polylines(el.get('d') or '')
            if not polys:
                return None
            if closed and has_fill:
                parts = [Polygon(p) for p in polys if len(p) >= 3]
                if not parts:
                    return None
                g = parts[0]
                for p in parts[1:]:
                    g = g.union(p)
                kind = 'solid'
            else:
                lines = [LineString(p) for p in polys]
                g = lines[0]
                for p in lines[1:]:
                    g = g.union(p)
                if len(polys) == 1:
                    ends = (polys[0][0], polys[0][-1])
        else:
            return None
        if role == p0.ROLE_BOX and kind == 'solid':
            g = g.boundary
            kind = 'outline'
        g = apply_matrix(g, em)
        if ends is not None:
            ends = tuple(apply_matrix(Point(p), em).coords[0] for p in ends)
        return Item(name, n, attrs, em, g, kind, 0, role=own_role or role, ends=ends)

    walk(root, IDENTITY, {}, False, '', None, '')
    return Sheet(items=items, width=width, height=height, counts=dict(sorted(counts.items())))
