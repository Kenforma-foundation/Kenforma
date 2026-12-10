# SPDX-License-Identifier: AGPL-3.0-only
"""L6 z-order visibility.

Must-show primitives: text, dots (filled circles r <= 3 pt), symbol shapes (closed, area <= 40000),
stroke segments (pipes, signals, outlines). Occluders: opaque fills and white halo texts drawn LATER (higher z) whose
owner/tag differs (a same-owner backing is exempt).
  text-hidden / dot-hidden   visible area fraction < 0.95
  line-hidden    a hidden run longer than 2 pt that does not contain the stroke's own end
                 inline bodies are exempt for open strokes: junction dots (r <= 4) and compact symbol bodies
                 (area <= 2500, aspect <= 3; rects only if <= 150 pt^2) centred on the stroke (the line runs through the symbol it joins)
                 (a line that terminates inside a body is not hidden, a line passing through is)
  outline-hidden the same for a closed outline
  halo-orphan    a white halo text left behind by its moved text

"""
from __future__ import annotations
from shapely.geometry import Point
from shapely.ops import unary_union
from kenforma.pid.layoutopt.lrules.geom import hit
from .util import Index, parts

VIS_MIN, LINE_MAX = 0.95, 2.0


def _occ(fidx, geom, order, owner_keys):
    occ = [f for f in fidx.hit(geom) if f['order'] > order and not (owner_keys and (f['tag'] in owner_keys or f['owner'] in owner_keys))]
    return occ


def _inline(f, s):
    """An inline body on an open stroke: a junction dot (circle r <= 4) on the line, or a small symbol body
    (area <= 2500, aspect <= 3, not a halo, label backing or off-sheet flag) whose centre lies on the stroke, i.e. the
    stroke runs through the symbol it connects (valve, orifice, inline instrument)."""
    if f.get('halo_occluder') or f.get('elem') == 'text':
        return False
    circ = f.get('circle')
    if circ is not None and circ[1] <= 4.0:
        return True
    role = f.get('role') or f['data'].get('role', '')
    if role == 'offsheet-flag' or f['data'].get('kind') == 'offsheet-flag' or role in ('offsheet-flag', 'backing', 'label-backing'):
        return False
    P = f['poly']
    x0, y0, x1, y1 = P.bounds
    w, h = x1 - x0, y1 - y0
    if P.area > 2500 or max(w, h) > 3 * max(min(w, h), 0.1):
        return False          # elongated white boxes are label backings, not inline symbols
    if f.get('elem') == 'rect' and P.area > 150:
        return False          # a box over a line is a defect; only tiny inline squares are exempt
    return s['geom'].distance(P.centroid) <= 1.5


def _line_label_backing(f, s, texts):
    """An in-line label with a white backing sitting on its own line is allowed.
    The occluder is a white box / backing whose text names this stroke's line (first token == line id, or the text's
    data-target / owner is the line)."""
    ln = s['line']
    if not ln or f.get('elem') == 'text' or f['data'].get('role') in ('offsheet-flag',) or \
            f['data'].get('kind') == 'offsheet-flag':
        return False
    if (f.get('color') or '').lower() not in ('#fff', '#ffffff', 'white'):
        return False
    for t in texts.hit(f['poly'].buffer(2.0)):
        tok = (t['text'] or '').split()
        if (tok and tok[0].rstrip(',:;') == ln) or ln in (t['data'].get('target'), t['owner']):
            return True
    return False


def _own_flag(f, s, ctx):
    """A flag drawn over its own line (the flag of this stroke's line) is not a z-order defect."""
    if not (f['data'].get('kind') == 'offsheet-flag' or f['data'].get('role') == 'offsheet-flag'):
        return False
    row = getattr(ctx, 'by_letter', {}).get(f['tag'] or '') if ctx is not None else None
    if row is None:
        return False
    if s['line']:
        return s['line'] == row['line']
    return bool(set((s['edge'] or '').split(';')) & set(row['edges']))


def _halo_invisible(t, g):
    """A left-behind halo over blank paper paints nothing visible."""
    H = t['vis'].buffer(1.0)
    for s in g.strokes:
        if s['geom'] is not None and s['order'] < t['order'] and s['visible'] and s['geom'].intersects(H):
            return False
    for u in g.vtexts:
        if u['order'] < t['order'] and u['vis'].intersects(H):
            return False
    return True


def check(g, ctx=None):
    hits = []
    fills = [f for f in g.fills if f['poly'].area < 0.5 * g.page_w * g.page_h]

    # white halo text (stroke-backed label) paints an opaque white box over everything drawn before it
    for t in g.sc.texts:
        if t['halo'] and t['vis'] is not None and not t['vis'].is_empty:
            fills.append(dict(t, poly=t['vis'].buffer(1.0), color='#fff', dark=False, opaque=True,
                              halo_occluder=True))
    fidx = Index(fills, lambda f: f['poly'])
    for T in g.vtexts:
        if T['in_tb']:
            continue
        v = T['vis']
        if v.area <= 0:
            continue
        keys = {k for k in (T['owner'], T['tag']) if k}
        occ = _occ(fidx, v, T['order'], keys)
        if not occ:
            continue
        U = unary_union([f['poly'] for f in occ])
        frac = 1 - v.intersection(U).area / v.area
        if frac < VIS_MIN:
            o = max(occ, key=lambda f: f['poly'].intersection(v).area)
            hits.append(hit('L6', g.sheet, 'text-hidden', v.bounds, T['text'], round(frac, 3),
                            'text covered by a later opaque fill', f"{o['elem']} {o['color']} {o['tag'] or o['data'].get('role','')}"))
    for sh in g.shapes:
        p = sh['poly']
        if p.is_empty or p.area > 40000 or p.area < 0.5:
            continue
        circ = sh.get('circle')
        is_dot = circ is not None and circ[1] <= 3.0 and sh in g.fills
        keys = {sh['tag']} if sh['tag'] else set()
        occ = _occ(fidx, p, sh['order'], keys)
        if not occ:
            continue
        U = unary_union([f['poly'] for f in occ])
        if is_dot:
            frac = 1 - p.intersection(U).area / p.area
            if frac < VIS_MIN:
                hits.append(hit('L6', g.sheet, 'dot-hidden', p.buffer(3).bounds, sh['tag'] or 'dot', round(frac, 3),
                                'junction / tee dot covered', occ[0]['data'].get('role', '') or occ[0]['tag']))
    tx = Index([t for t in g.vtexts if t['vis'] is not None and not t['vis'].is_empty], lambda t: t['vis'])
    for s in g.strokes:
        if s['border'] or s['geom'] is None:
            continue
        keys = {s['tag']} if s['tag'] else set()
        # a symbol's own fills are exempt; its own label's halo is not (a halo that notches its circle)
        occ = [f for f in _occ(fidx, s['geom'], s['order'], keys)]
        occ += [f for f in fidx.hit(s['geom']) if f['order'] > s['order'] and f.get('halo_occluder')
                and f not in occ]
        if not s['closed']:
            occ = [f for f in occ if not _inline(f, s) and not _line_label_backing(f, s, tx)
                   and not _own_flag(f, s, ctx)]
        if not occ:
            continue
        U = unary_union([f['poly'].buffer(-0.05) for f in occ])
        hid = s['geom'].intersection(U)
        ends = [Point(s['pts'][0]), Point(s['pts'][-1])] if not s['closed'] else []
        for piece in parts(hid):
            if piece.length <= LINE_MAX:
                continue
            if any(piece.distance(e) < 0.5 for e in ends):
                continue
            o = max(occ, key=lambda f: f['poly'].intersection(piece.buffer(0.5)).area)
            k = 'outline-hidden' if s['closed'] else 'line-hidden'
            hits.append(hit('L6', g.sheet, k, piece.buffer(2).bounds, s['line'] or s['tag'] or f"{s['kind'] or s['elem']} {s['color']}",
                            -piece.length, 'stroke run hidden under a later opaque body',
                            f"{o['elem']} {o['color']} {o['tag'] or o['data'].get('role','')}"))
            break
    # halo left behind: a white halo text whose foreground copy (next element, same string) is elsewhere
    T = g.sc.texts
    by_order = {t['order']: t for t in T}
    for t in T:
        if not t['halo'] or t['vis'] is None or t['vis'].is_empty:
            continue
        fg = by_order.get(t['order'] + 1)
        if fg is not None and fg['text'] == t['text'] and not fg['halo']:
            d = ((fg['px'] - t['px']) ** 2 + (fg['py'] - t['py']) ** 2) ** 0.5
            if d > 0.5 and not _halo_invisible(t, g):
                hits.append(hit('L6', g.sheet, 'halo-orphan', t['vis'].bounds, t['text'], d,
                                'white halo not under its text (moved label left its halo)', f"text at {fg['px']:.0f},{fg['py']:.0f}"))
    return hits
