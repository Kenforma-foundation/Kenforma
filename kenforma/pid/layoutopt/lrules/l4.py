# SPDX-License-Identifier: AGPL-3.0-only
"""L4 every cut connection has a flag pair, checked against ``Context.assignment``.

A live connection is cut when its two end tags are assigned to different process
sheets. For each cut connection:
  no-row         no flag row lists the connection (by id, or by line on the same sheet pair)
  wrong-pair     the row that lists it joins other sheets than the assignment gives
  flag-missing   the row's flag is not drawn on one of its two sheets (by letter); the flag
                 drawn there should also carry the connection id in data-edge
Per flag row:
  extra-row      no live connection of the row is cut between the row's two sheets
Per drawn flag:
  flag-same-sheet  a flag whose data-edge names only connections that are not cut
Plus the tag-consistency kinds in ``tagcons.py`` (equip-home, equip-home-missing, label-tag,
tag-mismatch, edge-undrawn, flag-letter-owner).
"""

from __future__ import annotations

from kenforma.pid.layoutopt.lrules import tagcons
from kenforma.pid.layoutopt.lrules.geom import hit

ZERO = (0.0, 0.0, 0.0, 0.0)


def cut_edges(ctx):
    """[(edge, sheet a, sheet b)] for live connections whose ends sit on different process sheets."""
    out = []
    for e in ctx.edges:
        a, b = ctx.sheet_of_tag(e.get('from_tag', '')), ctx.sheet_of_tag(e.get('to_tag', ''))
        if a and b and a != b and ctx.is_process(a) and ctx.is_process(b):
            out.append((e, a, b))
    return out


def _flags_by_letter(geoms):
    out = {}
    for s, g in sorted(geoms.items()):
        if not g.process:
            continue
        for f in g.visible_flags():
            out.setdefault(f['letter'], {}).setdefault(s, []).append(f)
    return out


def check_all(ctx, geoms):
    """geoms: {sheet: SheetGeom} for every process sheet that was drawn. Returns hits for all sheets."""
    hits = []
    drawn = _flags_by_letter(geoms)
    cuts = cut_edges(ctx)
    cut_ids = {e['edge_id'] for e, _a, _b in cuts}
    for e, a, b in cuts:
        eid, line = e['edge_id'], e.get('line_no', '')
        pair = frozenset((a, b))
        rows = [r for r in ctx.rows if eid in (r.get('edges') or [])]
        if not rows:
            rows = [r for r in ctx.rows if r.get('line') == line and line and frozenset((r['a'], r['b'])) == pair]
        if not rows:
            for side in (a, b):
                hits.append(hit('L4', side, 'no-row', ZERO, eid, None,
                                f"{e.get('from_tag')}({a}) -> {e.get('to_tag')}({b}) is cut with no flag row", line))
            continue
        for r in rows:
            if frozenset((r['a'], r['b'])) != pair:
                hits.append(hit('L4', a, 'wrong-pair', ZERO, r['letter'], None,
                                f"row joins {r['a']}|{r['b']}; {eid} is cut between {a}|{b}", eid))
                continue
            for side in (a, b):
                if side not in geoms:
                    continue
                fl = drawn.get(r['letter'], {}).get(side, [])
                if not fl:
                    hits.append(hit('L4', side, 'flag-missing', ZERO, r['letter'], None,
                                    f'flag {r["letter"]} for cut {eid} not drawn on {side}', eid))
    for r in ctx.rows:
        pair = frozenset((r['a'], r['b']))
        ok = any(frozenset((a, b)) == pair and (e['edge_id'] in (r.get('edges') or []) or e.get('line_no') == r.get('line'))
                 for e, a, b in cuts)
        if not ok:
            for side in sorted(pair):
                fl = drawn.get(r['letter'], {}).get(side, [])
                bb = fl[0]['poly'].bounds if fl else ZERO
                hits.append(hit('L4', side, 'extra-row', bb, r['letter'], None,
                                'no live connection of this row is cut between its two sheets', r.get('line', '')))
    live = {e['edge_id'] for e in ctx.edges}
    for letter, by in sorted(drawn.items()):
        for side, fl in sorted(by.items()):
            for f in fl:
                ids = {x.strip() for x in (f['edge'] or '').split(';') if x.strip()}
                if ids and ids <= live and not (ids & cut_ids):
                    hits.append(hit('L4', side, 'flag-same-sheet', f['poly'].bounds, letter, None,
                                    'flag on a connection that is not cut', ';'.join(sorted(ids))))
    hits += tagcons.check_all(ctx, geoms)
    return hits
