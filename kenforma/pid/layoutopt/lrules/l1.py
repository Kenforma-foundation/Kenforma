# SPDX-License-Identifier: AGPL-3.0-only
"""L1 text clearance: text vs strokes, fills, symbols, other text, and frame / view containment.

delta = 1.5 pt (strokes, fills, symbols, frame) and delta_tt = 1.0 pt (text-text), measured on
exact glyph ink (``ink.py``: flattened DejaVu outlines), not on the font box.
One hit per (text, class); dist is signed (negative = overlap).
Kinds:
  text-stroke / text-stroke-touch   a stroke within delta of the ink
  text-fill-dark / text-fill-over   a dark fill, or a later opaque fill over the ink
  text-text / text-text-touch       two texts within delta_tt
  word-gap        two texts on one line with a clear ink gap in [delta_tt, 4 pt)
  text-frame      text not inside the view and frame eroded by delta
  dup-text        the same string rendered twice (ink inside its clip, halos excluded) within 3 pt
  symbol-overlap  two small stroked symbol bodies overlap
  annotation-touch  a hexagon or off-sheet flag within delta of another symbol
  stack-split     (placed.py) a wrapped label whose lines moved apart, against a reference
Exemptions: the text's own leader (attach end); a flag letter against its own line ending in the
flag body; white text on the dark fill it sits in (reverse lettering); text inside a small closed
shape (bubble, flag, hexagon) against that shape, which is L8's.
"""
from __future__ import annotations
from shapely.geometry import Point
from kenforma.pid.layoutopt.lrules.geom import LEADER_ROLES, hit
from .util import Index, signed_dist, endpoints
from . import l8
from kenforma.pid.layoutopt.lrules.ink import ink_vis, ink_geom

DELTA, DELTA_TT = 1.5, 1.0
WORD_GAP = 4.0        # word-gap: minimum clear ink gap between two texts on one line
DUP_DIFF = 1.5        # dup-text when the two copies name different targets / owners
DUP_D = 3.0           # dup-text: same string, rendered ink within 3 pt
SYM_OVER = 2.0
LIGHT = {'#fff', '#ffffff', 'white'}


def _is_leader(s):
    """Leader roles, or the inferred thin black leader L7 uses for strokes without a role."""
    if s['role'] in LEADER_ROLES or s['kind'] == 'label-leader':
        return True
    return (not s['role'] and not s['kind'] and not s['closed'] and s['elem'] in ('line', 'polyline') and s['sw'] <= 0.6
            and s['color'] in ('#000', '#000000', 'black') and not s['dash'] and s['full'] is not None
            and s['full'].length < 150)


def _own_leader_exempt(s, T):
    if not _is_leader(s):
        return False
    for (e, _n, _p, _i) in endpoints(s['geom']):
        if Point(e).distance(T['shp']) <= 3.0:
            rest = s['geom'].difference(Point(e).buffer(3.0 + DELTA + 0.5))
            if rest.is_empty or rest.distance(T['shp']) >= DELTA:
                return True
    return False


def _own_line_in_flag(g, s, T):
    """A flag letter against its own line where that line ends inside the flag body.
    The line touching its flag is L2's business (port), not a text clearance defect."""
    if not (T.get('role') or '').startswith('offsheet') or not s['line'] or s['closed']:
        return False
    fl = [f for f in g.flags if f['letter'] == (T['text'] or '').strip()]
    if not fl:
        return False
    P = fl[0]['poly'].buffer(1.0)
    own = any(x['role'] == 'offsheet-flag' and x['line'] == s['line'] and x['geom'] is not None and
              x['geom'].intersects(P) for x in g.strokes)
    if not own or s['geom'] is None:
        return False
    from shapely.geometry import Point as _P
    from .util import parts as _parts
    # the visible (page, clipped) line ends inside the flag body: the run that strikes the letters is its stub end
    return any(P.contains(_P(q.coords[0])) or P.contains(_P(q.coords[-1])) for q in _parts(s['geom']))


def check(g, ctx=None):
    hits = []
    texts = [t for t in g.vtexts if not t['in_tb']]
    strokes = [s for s in g.strokes if not s['border']]
    sidx = Index(strokes, lambda s: s['ink'])
    fidx = Index(g.fills, lambda f: f['poly'])
    tidx = Index(texts, lambda t: t['vis'])
    cont = l8.containers(g)
    area = g.content_area() if g.process else None
    for T in texts:
        # clearance is measured on the exact glyph ink, not the font box
        shp = ink_vis(T)
        if shp.is_empty:
            continue
        # a text inside its bubble/flag/hex is L8's; one that crosses the outline is struck by it (L1 too)
        own_cont = [c for c in l8.container_of(T, cont) if l8.margin(T['shp'], c['poly']) >= 0]
        oc_orders = {c['order'] for c in own_cont}
        # strokes
        best = None
        for s in sidx.near(shp, DELTA):
            if s['order'] in oc_orders:
                continue
            if _own_leader_exempt(s, T):
                continue
            if _own_line_in_flag(g, s, T):
                continue
            d = signed_dist(shp, s['ink'])
            if d < DELTA and (best is None or d < best[0]):
                best = (d, s)
        if best:
            s = best[1]
            desc = f"{s['elem']} {s['kind'] or s['role'] or s['color']} {s['tag']}".strip()
            hits.append(hit('L1', g.sheet, 'text-stroke' if best[0] < 0 else 'text-stroke-touch',
                            shp.bounds, T['text'], best[0], 'stroke within delta', desc))
        # fills
        best = None
        for f in fidx.near(shp, DELTA):
            if f['order'] in oc_orders or f['order'] == T['order']:
                continue
            later = f['order'] > T['order']
            if not (f['dark'] or later):
                continue
            if f['dark'] and not later and T['fill'] in LIGHT and f['poly'].buffer(0.5).contains(shp):
                continue          # reverse lettering on its band
            own = T['owner'] or T['tag']
            if own and (f['owner'] == own or f['tag'] == own) and not f['dark']:
                continue          # own backing
            if not f['dark'] and later and f['poly'].distance(shp) > 0:
                continue          # a later light fill only matters if it covers ink
            d = signed_dist(shp, f['poly'])
            if d < DELTA and (best is None or d < best[0]):
                best = (d, f)
        if best:
            f = best[1]
            hits.append(hit('L1', g.sheet, 'text-fill-dark' if f['dark'] else 'text-fill-over',
                            shp.bounds, T['text'], best[0], 'fill within delta', f"{f['elem']} {f['color']} {f['tag']}"))
        # text-text (report once per pair)
        for U in tidx.near(shp, DELTA_TT):
            if U['order'] <= T['order']:
                continue
            uv = ink_vis(U)
            if uv.is_empty:
                continue
            d = signed_dist(shp, uv)
            if d < DELTA_TT:
                b = shp.union(uv).bounds
                hits.append(hit('L1', g.sheet, 'text-text' if d < 0 else 'text-text-touch', b,
                                T['text'], d, 'text within delta_tt', U['text']))
        # word-gap: two texts on one line (baselines within a quarter of the smaller
        # size, ink overlapping vertically) need >= WORD_GAP pt of clear ink between them; below DELTA_TT is text-text
        for U in tidx.near(shp, WORD_GAP):
            if U['order'] <= T['order']:
                continue
            uv = ink_vis(U)
            if uv.is_empty:
                continue
            d = shp.distance(uv)
            if not (DELTA_TT <= d < WORD_GAP):
                continue
            if abs(T['py'] - U['py']) > 0.25 * min(T['size'], U['size']):
                continue
            a, b = shp.bounds, uv.bounds
            if min(a[3], b[3]) - max(a[1], b[1]) <= 0.5 * min(a[3] - a[1], b[3] - b[1]):
                continue
            if max(a[0], b[0]) - min(a[2], b[2]) < DELTA_TT:
                continue        # gap not horizontal (stacked / overlapping x): not a word gap
            hits.append(hit('L1', g.sheet, 'word-gap', shp.union(uv).bounds, T['text'], d,
                            f'words on one line {d:.2f} pt apart (< {WORD_GAP} pt)', U['text']))
        # containment in view ∩ frame (eroded by delta)
        if area is not None and T['clip'] is not None:
            full = ink_geom(T) if T.get('_ink') is None else T['_ink']
            inner = area.buffer(-DELTA)
            if not inner.contains(full) and full.intersection(area).area > 0.05:
                out = full.difference(inner)
                ob = out.bounds
                if max(ob[2] - ob[0], ob[3] - ob[1]) > 0.3:
                    hits.append(hit('L1', g.sheet, 'text-frame', full.bounds, T['text'],
                                    -max(ob[2] - ob[0], ob[3] - ob[1]), 'outside eroded view/frame', ''))
    # duplicate text: the same string rendered twice within DUP_D pt on one sheet. Only
    # rendered ink counts (ink clipped to the view); white halo copies are the label's own backing, not duplicates.
    rend = [t for t in g.sc.texts if not t['halo'] and not t.get('in_tb')]
    by_txt = {}
    for t in rend:
        if t['text'].strip():
            by_txt.setdefault(t['text'], []).append(t)
    for txt, ts in sorted(by_txt.items()):
        if len(ts) < 2:
            continue
        vs = [(t, ink_vis(t)) for t in ts]
        vs = [(t, v) for t, v in vs if not v.is_empty and v.area > 0.05]
        for i in range(len(vs)):
            for j in range(i + 1, len(vs)):
                (a, va), (b, vb) = vs[i], vs[j]
                d = va.distance(vb)
                # data-tag first, then the target, then the owner
                ta = a.get('tag') or a.get('target') or a['data'].get('target') or a.get('owner') or ''
                tb = b.get('tag') or b.get('target') or b['data'].get('target') or b.get('owner') or ''
                lim = DUP_D
                if ta and tb and ta != tb:
                    # two labels for different targets stay as two labels: only too close if under
                    # DUP_DIFF pt on ink; lying on a line is text-stroke
                    lim = DUP_DIFF
                if not g.process and abs(a['py'] - b['py']) >= 0.8 * min(a['size'], b['size']):
                    continue    # table sheets: the same value in adjacent rows is two cells, not a duplicate

                if d < lim:
                    hits.append(hit('L1', g.sheet, 'dup-text', va.union(vb).bounds, txt, d,
                                    f'same string rendered twice within {DUP_D} pt', f"orders {a['order']},{b['order']}"))
    # symbol vs symbol (for example a hexagon over a valve): interiors of two small stroked
    # closed shapes overlap by more than SYM_OVER pt^2, neither nests inside the other
    if g.process:
        stroked = {s['order'] for s in g.strokes}
        syms = []
        for sh in g.shapes:
            if sh['order'] not in stroked or len(sh['outline']) < 3 or sh['role'] in ('offsheet-letter', 'box', 'title-block'):

                continue
            p = sh['poly']
            if p.is_empty or not (4 < p.area <= 2500):
                continue
            syms.append(dict(order=sh['order'], poly=p, tag=sh['tag'], elem=sh['elem'], role=sh['data'].get('role', ''),
                             nv=len(sh['outline'])))
        yidx = Index(syms, lambda y: y['poly'])
        for A in syms:
            for B in yidx.hit(A['poly']):
                if B['order'] <= A['order'] or (A['tag'] and A['tag'] == B['tag']):
                    continue
                inter = A['poly'].intersection(B['poly']).area
                small = min(A['poly'].area, B['poly'].area)
                if inter > SYM_OVER and inter < 0.9 * small:
                    hits.append(hit('L1', g.sheet, 'symbol-overlap', A['poly'].union(B['poly']).bounds,
                                    A['tag'] or A['role'] or A['elem'], -inter, 'two symbol bodies overlap',
                                    B['tag'] or B['role'] or B['elem']))
        # annotation symbols (keyed-note hexes, off-sheet flags) must clear every other symbol by delta
        for A in syms:
            if not (A['role'] == 'offsheet-flag' or A['nv'] == 6):
                continue
            for B in yidx.near(A['poly'], DELTA):
                if B['order'] == A['order'] or (A['tag'] and A['tag'] == B['tag']):
                    continue
                if B['poly'].contains(A['poly']) or A['poly'].contains(B['poly']):
                    continue
                d = signed_dist(A['poly'].exterior, B['poly'].exterior)
                if d < DELTA and A['poly'].intersection(B['poly']).area < 0.9 * min(A['poly'].area, B['poly'].area):
                    hits.append(hit('L1', g.sheet, 'annotation-touch', A['poly'].union(B['poly']).bounds,
                                    A['tag'] or ('hex' if A['nv'] == 6 else A['role']), d, 'hex / flag within delta of another symbol',
                                    B['tag'] or B['role'] or B['elem']))
    if g.process:
        from .placed import stack_split
        hits += stack_split(g, ctx)
    return hits
