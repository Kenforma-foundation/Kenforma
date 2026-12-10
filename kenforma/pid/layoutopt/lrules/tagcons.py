# SPDX-License-Identifier: AGPL-3.0-only
"""Tag-consistency kinds, reported under L4.

  equip-home          an equipment tag (``Context.equipment_tags``) drawn on a process sheet
                      other than its assigned sheet; or an equipment copy (its tagged symbol or
                      its tag text) cut by the frame or by its view edge
  equip-home-missing  the equipment is drawn on some process sheet but not on its assigned one
  label-tag           a text naming register tag X carries data-tag or data-owner Y != X
  tag-mismatch        a tag text X sits within NEAR_SYM pt of a small symbol tagged Y != X, and no
                      symbol on the sheet carries X
  edge-undrawn        advisory: a live connection (class not direct) whose two end tags are both
                      drawn on the sheet, but no stroke carries its data-edge
  flag-letter-owner   a flag letter carrying a data-owner other than its own letter
"""

from __future__ import annotations

import re

from kenforma.pid.layoutopt.lrules.geom import hit

TAG_RX = re.compile(r'^([A-Z]{1,5}-\d{2,5}[A-Z]?)(?![\w-])')
NEAR_SYM = 45.0
NO_STROKE_CLASSES = ('direct',)


def edge_class(e) -> str:
    return (e.get('class') or e.get('kind') or '').strip().lower()


def _label_tag(t, reg):
    if (t['role'] or '').startswith('offsheet') or t['text'].lstrip().startswith(('→', '←')):
        return None
    if t['role'] == 'tag' and t['tag'] in reg:
        return t['tag']
    m = TAG_RX.match(t['text'].strip())
    return m.group(1) if m and m.group(1) in reg else None


def _is_equipment_text(t, eq):
    return t['tag'] in eq or t['owner'] in eq


def check_all(ctx, geoms):
    hits = []
    reg = set(ctx.register_tags) or set(ctx.assignment)
    eq = set(ctx.equipment_tags)
    proc = {s: g for s, g in sorted(geoms.items()) if g.process}
    # ---- equip-home: equipment drawn off its assigned sheet
    seen = {}  # tag -> {sheet: [records]}
    for s_, g in proc.items():
        for t in g.vtexts:
            tg = _label_tag(t, reg)
            if tg:
                seen.setdefault(tg, {}).setdefault(s_, []).append(t)
        for x in g.shapes:
            if x['tag'] in eq and x['role'] in ('symbol', 'box') and \
                    (x['clip'] is None or x['clip'].intersects(x['poly'])):
                seen.setdefault(x['tag'], {}).setdefault(s_, []).append(x)
    for tg, by in sorted(seen.items()):
        if tg not in eq:
            continue
        exp = ctx.sheet_of_tag(tg)
        if not exp or exp not in proc:
            continue
        for s_, els in sorted(by.items()):
            if s_ == exp:
                continue
            t = ([e for e in els if 'text' in e] or els)[0]
            bb = t['shp'].bounds if 'shp' in t else t['poly'].bounds
            hits.append(hit('L4', s_, 'equip-home', bb, tg, None, f'{tg} drawn on {s_}; assigned sheet {exp}', exp))
        if exp not in by:
            hits.append(hit('L4', exp, 'equip-home-missing', tuple(proc[exp].frame.bounds), tg, None,
                            f"{tg}: assigned sheet {exp}, but it is drawn only on {','.join(sorted(by))}",
                            ','.join(sorted(by))))
    # ---- equipment copies cut by the frame or the view edge
    for s_, g in proc.items():
        fr = g.frame
        cands = []
        for x in g.shapes:
            if x['poly'].is_empty or x['role'] == 'offsheet-flag' or x['tag'] not in eq:
                continue
            cands.append((x['tag'], x['poly'], x['clip'], x['outline']))
        for t in g.vtexts:
            tg = _label_tag(t, reg)
            if tg in eq:
                cands.append((tg, t['shp'], t['clip'], None))
        done = set()
        from shapely.geometry import Polygon

        for tg, geom_, clip, outline in cands:
            if tg in done:
                continue
            full = Polygon(outline).buffer(0) if outline and len(outline) >= 3 else geom_
            cut_by = None
            if clip is not None and not clip.buffer(0.3).contains(full) and full.intersects(clip):
                cut_by = 'view edge'
            elif not fr.contains(full) and full.intersects(fr):
                cut_by = 'frame'
            if cut_by:
                done.add(tg)
                hits.append(hit('L4', s_, 'equip-home', full.bounds, tg, None,
                                f'{tg} copy cut by the {cut_by} (must be fully clipped out or fully inside)', cut_by))
    # ---- label-tag / tag-mismatch / edge-undrawn
    for s_, g in proc.items():
        syms = [x for x in g.shapes if x['tag'] and x['role'] == 'symbol']
        small = [x for x in syms if x['poly'].area <= 2500]
        symtags = {x['tag'] for x in syms}
        for t in g.vtexts:
            X = _label_tag(t, reg)
            if not X:
                continue
            Y = next((v for v in (t['tag'], t['owner']) if v and v in reg), '')
            rest = t['text'].strip()[len(X):].split()
            fam = lambda v: v.split('-')[0]  # noqa: E731
            if Y and Y != X and (not rest or (len(rest) == 1 and fam(Y) == fam(X))):
                # a bare tag text (or tag plus one word of the same family) owned by another item;
                # longer annotations that mention another tag are legitimate
                hits.append(hit('L4', s_, 'label-tag', t['shp'].bounds, X, None,
                                f"text '{t['text'][:24]}' carries data-tag/owner {Y}", Y))
                continue
            if t['role'] != 'tag' or X in symtags or X in eq:
                continue
            near = sorted(((x['poly'].distance(t['vis']), x['order'], x) for x in small), key=lambda d: d[:2])
            if near and near[0][0] <= NEAR_SYM and near[0][2]['tag'] != X and near[0][2]['tag'] in reg:
                Y = near[0][2]['tag']
                hits.append(hit('L4', s_, 'tag-mismatch', near[0][2]['poly'].bounds, X, near[0][0],
                                f'tag {X}: its symbol carries data-tag {Y}; no symbol on {s_} is tagged {X}', Y))
        carried = {e for st in g.strokes for e in (st['edge'] or '').split(';') if e}
        if not carried:
            continue  # a sheet with no data-edge at all: nothing to test
        drawn = symtags | {X for X in (_label_tag(t, reg) for t in g.vtexts) if X}
        for e in ctx.edges:
            if edge_class(e) in NO_STROKE_CLASSES or e['edge_id'] in carried:
                continue
            a, b = ctx.sheet_of_tag(e['from_tag']), ctx.sheet_of_tag(e['to_tag'])
            if a == b == s_ and e['from_tag'] in drawn and e['to_tag'] in drawn:
                xs = [x for x in syms if x['tag'] in (e['from_tag'], e['to_tag'])]
                bb = xs[0]['poly'].bounds if xs else (0, 0, 0, 0)
                hits.append(hit('L4', s_, 'edge-undrawn', bb, e['edge_id'], None,
                                f"{e['from_tag']} -> {e['to_tag']} both drawn on {s_}; no stroke carries {e['edge_id']}",
                                e.get('line_no', '')))
    # ---- flag-letter-owner
    for sh, g in sorted(geoms.items()):
        for t in g.texts:
            if t['role'] != 'offsheet-letter':
                continue
            own = t['owner'] or ''
            letter = (t['text'] or '').strip()
            if own and own != letter:
                hits.append(hit('L4', sh, 'flag-letter-owner', t['shp'].bounds, letter, None,
                                f'flag letter {letter} carries data-owner {own}', own))
    return hits
