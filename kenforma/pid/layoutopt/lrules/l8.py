# SPDX-License-Identifier: AGPL-3.0-only
"""L8 glyph padding inside symbols: T inside erode(shape interior, p); centroid offset <= c.

Containers: off-sheet flag pentagons, hexagons, instrument bubbles (circles) and other small
stroked closed shapes (area <= MAX_AREA) whose interior holds >= 60 % of the text box.
p = 1.5 pt, c = 1.0 pt. The centroid offset is tested for single-text containers (flags,
hexagons); for bubbles (letters over a number) only the horizontal offset is tested.
Kinds: pad-<container kind>, offcentre-flag, offcentre-hex, offcentre-bubble, plus
hex-number-out and hex-tag-out (placed.py).
"""

from __future__ import annotations

from shapely.geometry import Polygon

from kenforma.pid.layoutopt.lrules.geom import hit
from kenforma.pid.layoutopt.lrules.util import Index

P_PAD, C_OFF = 1.5, 1.0
PAD_TOL, SMALL_BOX_PAD = 0.15, 0.75
INSIDE_FRAC = 0.6      # share of the text box inside the shape for it to count as inside text (L1 still tests a crossing)
MAX_AREA = 2500.0


def _vink(s, size, bold):
    from kenforma.pid.layoutopt.scene.textmetrics import _load

    cmap, _h, units, glyf = _load(bold)
    lo = hi = None
    for ch in s:
        name = cmap.get(ord(ch), '.notdef')
        if glyf is not None and name in glyf:
            gl = glyf[name]
            try:
                a, b = gl.yMin, gl.yMax
            except Exception:
                continue
            if a == b == 0:
                continue
            lo = a if lo is None else min(lo, a)
            hi = b if hi is None else max(hi, b)
    if lo is None:
        return -0.72 * size, 0.16 * size
    return -hi / units * size, -lo / units * size     # SVG y down: top offset, bottom offset


def ink_poly(T):
    """Exact glyph ink box (x from hmtx/glyf, y from glyf yMin/yMax) in page space."""
    from kenforma.pid.layoutopt.scene.svgutil import _apply
    from kenforma.pid.layoutopt.scene.textmetrics import ink_box

    l, r = ink_box(T['text'], T['x'], T['raw_size'], T['bold'], T['anchor'])
    t0, t1 = _vink(T['text'], T['raw_size'], T['bold'])
    M = T['M']; y = T['y']
    return Polygon([_apply(M, l, y + t0), _apply(M, r, y + t0), _apply(M, r, y + t1), _apply(M, l, y + t1)])


def margin(ink, poly):
    """Signed min distance of the ink box corners to the shape boundary (>0 inside)."""
    from shapely.geometry import Point as _P
    m = None
    bd = poly.exterior if hasattr(poly, 'exterior') else poly.boundary
    for c in list(ink.exterior.coords)[:-1]:
        p = _P(c)
        d = p.distance(bd) * (1 if poly.contains(p) else -1)
        m = d if m is None else min(m, d)
    return m if m is not None else 0.0


def containers(g):
    out = []
    stroked = {s['order'] for s in g.strokes}
    for sh in g.shapes:
        if sh['order'] not in stroked:
            continue          # unstroked fill (backing, band): not a container
        poly = sh['poly']
        if poly.is_empty:
            continue
        full = Polygon(sh['outline']) if len(sh['outline']) >= 3 else poly
        if not full.is_valid:
            full = full.buffer(0)
        a = full.area
        role = sh['data'].get('role', '')
        if role == 'offsheet-flag' or (20 < a <= MAX_AREA and role not in ('title-block', 'box')):
            kind = 'flag' if role == 'offsheet-flag' else ('bubble' if sh.get('circle') else
                                                         ('hex' if len(sh['outline']) == 6 else 'shape'))
            out.append(dict(order=sh['order'], poly=full, kind=kind, tag=sh['tag'], role=role, outline=sh['outline']))
    return Index(out, lambda c: c['poly'])


def container_of(T, cidx):
    res = []
    shp = T['shp']
    if shp.area <= 0:
        return res
    for c in cidx.hit(shp):
        if c['poly'].intersection(shp).area >= INSIDE_FRAC * shp.area:
            res.append(c)
    return res


def label_point(c):
    if c['kind'] == 'flag':
        from kenforma.pid.layoutopt.scene._impl import _flag_geom

        P = list(c['outline'])
        if len(P) == 5:
            # body rectangle = the four vertices other than the tip
            tip = _flag_geom(P)[0]
            body = [q for q in P if q != tip]
            xs = [q[0] for q in body]; ys = [q[1] for q in body]
            return ((min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2)

    q = c['poly'].centroid
    return (q.x, q.y)


def check(g, ctx=None):
    hits = []
    cidx = containers(g)
    by_cont = {}
    for T in g.vtexts:
        if T['in_tb']:
            continue
        cs = container_of(T, cidx)
        if not cs:
            continue
        c = min(cs, key=lambda c: c['poly'].area)       # innermost
        by_cont.setdefault(c['order'], (c, []))[1].append(T)
    for _o, (c, ts) in sorted(by_cont.items()):
        for T in ts:

            T['ink'] = ink_poly(T)
        for T in ts:
            m = margin(T['ink'], c['poly'])
            # tolerance PAD_TOL pt on the padding; one- or two-letter boxes (actuator letters) need SMALL_BOX_PAD pt
            lim = P_PAD - PAD_TOL
            if len((T['text'] or '').strip()) <= 2 and c['kind'] == 'shape' and c['poly'].area < 400:
                lim = SMALL_BOX_PAD
            if m < lim:
                hits.append(hit('L8', g.sheet, f"pad-{c['kind']}", c['poly'].bounds, T['text'],
                                m, f'text not inside shape eroded by {P_PAD}', c['tag'] or c['kind']))
        if c['kind'] in ('flag', 'hex') and len(ts) == 1:
            T = ts[0]
            lp = label_point(c)
            q = T['ink'].envelope.centroid
            off = ((q.x - lp[0]) ** 2 + (q.y - lp[1]) ** 2) ** 0.5
            if off > C_OFF:
                hits.append(hit('L8', g.sheet, f"offcentre-{c['kind']}", c['poly'].bounds, T['text'], off,
                                'centroid offset > c', c['tag'] or c['kind']))
        elif c['kind'] == 'bubble':
            lp = label_point(c)
            for T in ts:
                q = T['ink'].envelope.centroid
                if abs(q.x - lp[0]) > C_OFF + 0.5:
                    hits.append(hit('L8', g.sheet, 'offcentre-bubble', c['poly'].bounds, T['text'],
                                    abs(q.x - lp[0]), 'horizontal centroid offset', c['tag']))
    from .placed import hex_number_out, hex_tag_out
    hits += hex_number_out(g, containers)
    hits += hex_tag_out(g, containers, ctx)
    return hits
