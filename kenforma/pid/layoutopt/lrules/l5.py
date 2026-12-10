# SPDX-License-Identifier: AGPL-3.0-only
"""L5 no symbol or label straddles a view edge; no orphans.

  text-straddle    0 < visible ink fraction < 1 (overflow > CLIP_TOL) for a text in a view
  symbol-straddle  the same for a closed symbol shape (area <= 40000 pt^2) or a circle
  leader-cut       a leader with one end inside and one outside the view
  frame-straddle   unclipped text (glyph ink) not wholly inside the frame (``Context.frame``)
  caption-outside  an off-sheet caption of a visible flag is not wholly drawn
  view-gap         (placed.py) two views closer than 18 pt; a view outside the frame; a view
                   closer than 18 pt to the title block
  orphan           a label or leader drawn whole while its owner symbol is not drawn whole on
                   the sheet (owner = data-owner / data-tag; an owner with no symbol anywhere in
                   the sheet is unknown and skipped)
  orphan-segment   (placed.py) a visible line stroke whose connection is not live, or whose
                   ends are neither drawn on the sheet nor flagged
Area tests use exact glyph ink for text (``ink.py``), not the font box; CLIP_TOL = 1.0 pt.
"""
from __future__ import annotations
from shapely.geometry import Point, Polygon
from kenforma.pid.layoutopt.lrules.geom import LEADER_ROLES, hit
from .l2 import captions_of
from kenforma.pid.layoutopt.lrules.ink import ink_geom

CLIP_TOL = 1.0
LABEL_ROLES = {'label', 'tag-part'}


def _overflow(full, clip):
    out = full.difference(clip)
    if out.is_empty:
        return 0.0
    b = out.bounds
    return min(b[2] - b[0], b[3] - b[1]) if out.area > 0 else 0.0


def check(g, ctx=None):
    hits = []
    from .placed import view_gap, orphan_segment
    hits += view_gap(g)
    if not g.process:
        return hits
    for T in g.texts:
        if T['border'] or T['in_tb'] or T['clip'] is None:
            continue
        full = ink_geom(T)          # glyph ink, not the font box
        if full.is_empty or full.area <= 0:
            continue
        frac = full.intersection(T['clip']).area / full.area
        if 0 < frac < 0.999:
            ov = _overflow(full, T['clip'])
            if ov > CLIP_TOL or (1 - frac) * (full.bounds[2] - full.bounds[0]) > CLIP_TOL:
                hits.append(hit('L5', g.sheet, 'text-straddle', full.bounds, T['text'], round(frac, 3),
                                'text partly outside its view', T['view']))
    for sh in g.shapes:
        if sh['clip'] is None or len(sh['outline']) < 3:
            continue
        full = Polygon(sh['outline']).buffer(0)
        if full.is_empty or full.area > 40000 or full.area < 4:
            continue
        if sh['role'] in ('box', 'notes-box', 'title-block'):
            continue        # group and note boxes are not symbols; text in them is still checked
        frac = sh['poly'].area / full.area
        if 0 < frac < 0.999 and _overflow(full, sh['clip']) > CLIP_TOL:
            hits.append(hit('L5', g.sheet, 'symbol-straddle', full.bounds,
                            sh['tag'] or ('circle' if sh.get('circle') else sh['elem']), round(frac, 3),
                            'symbol partly outside its view', sh['view']))
    for s in g.sc.strokes:
        if not (s['role'] in LEADER_ROLES or s['kind'] == 'label-leader') or s['clip'] is None:
            continue
        a, b = Point(s['pts'][0]), Point(s['pts'][-1])
        ia, ib = s['clip'].buffer(-CLIP_TOL).contains(a), s['clip'].buffer(-CLIP_TOL).contains(b)
        if ia != ib and s['full'].intersects(s['clip']):
            hits.append(hit('L5', g.sheet, 'leader-cut', s['full'].bounds, s['tag'] or s['role'], None,
                            'leader cut by the view edge', ''))
    fr = g.frame
    for T in g.vtexts:
        # any unclipped text not wholly inside the frame fails, including text wholly outside it
        if T['clip'] is None and not T['in_tb'] and not fr.contains(ink_geom(T)):
            ig = ink_geom(T)
            if len(T['text'].strip()) <= 2 and not ig.intersects(fr.boundary):
                continue        # border zone letters / numbers (A-F, 1-8) between the border and the frame
            if (T['role'] or '').startswith('offsheet') and ig.intersects(fr) and \
                    any(f['poly'].intersects(fr.boundary) for f in g.flags if f['letter'] == T['text'].strip()):
                continue        # letters of a flag drawn on the frame edge
            why = 'text wholly outside the drawn frame' if not ig.intersects(fr) else 'text crosses the frame'
            hits.append(hit('L5', g.sheet, 'frame-straddle', T['shp'].bounds, T['text'], None, why, ''))
    # captions of visible flags
    for f in g.visible_flags():
        for t in captions_of(g, f):
            if t['shp'].area <= 0:
                continue
            frac = (t['vis'].area / t['shp'].area) if t['vis'] is not None else 0
            if frac < 0.999 and not any(h.label == t['text'][:80] and h.kind == 'text-straddle' for h in hits):
                hits.append(hit('L5', g.sheet, 'caption-outside', t['shp'].union(f['poly']).bounds, t['text'],
                                round(frac, 3), 'flag caption not drawn inside the view', f['letter']))
    # orphans
    sym_any, sym_vis = {}, {}
    for sh in g.shapes:
        t = sh['tag']
        if not t or sh['role'] == 'offsheet-flag':
            continue
        sym_any[t] = True
        full = Polygon(sh['outline']).buffer(0) if len(sh['outline']) >= 3 else sh['poly']
        if not sh['poly'].is_empty and full.area > 0 and sh['poly'].area >= 0.99 * full.area:
            sym_vis[t] = True
    for s in g.strokes:
        t = s['tag']
        if t and s['role'] not in LEADER_ROLES:
            sym_any[t] = True
            if s['geom'] is not None and s['geom'].length >= 0.99 * s['full'].length:
                sym_vis[t] = True
    for T in g.vtexts:
        own = T['owner'] or (T['tag'] if T['role'] in LABEL_ROLES else '')
        if not own or '…' in own:
            continue
        if sym_any.get(own) and not sym_vis.get(own):
            hits.append(hit('L5', g.sheet, 'orphan', T['vis'].bounds, T['text'], None,
                            f'owner {own} not drawn whole on this sheet', own))
    for s in g.strokes:
        lt = s['owner'] or s['tag']
        if s['role'] in LEADER_ROLES and lt and sym_any.get(lt) and not sym_vis.get(lt):
            hits.append(hit('L5', g.sheet, 'orphan', s['geom'].bounds, lt, None,
                            f'leader owner {lt} not drawn whole on this sheet', s['role']))

    hits += orphan_segment(g, ctx)
    return hits
