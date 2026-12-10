# SPDX-License-Identifier: AGPL-3.0-only
"""Rule kinds that guard label placement and view layout, each reported under its rule.

  L2 caption-far      a flag caption line whose ink is more than CAP_GAP pt from its flag
  L1 stack-split      a wrapped label (consecutive same-owner label lines in paint order, same
                      size) that was one stack in the pre-placement reference and whose line
                      offsets changed by more than STACK_MOVE pt; runs only with ``Context.ref_gen``
  L8 hex-number-out   a keyed-note number (1-3 digits) whose nearest hexagon (<= 40 pt) does not
                      hold it, while that hexagon holds no number
  L8 hex-tag-out      instrument hexagon text (role tag-part, owner = the hexagon's data-tag) whose
                      ink is outside its hexagon; with a reference, also text that was >= 85 %
                      inside a hexagon there and is now outside it
  L7 cross-pipe       a label leader that crosses a line stroke in its interior
  L5 view-gap         two views closer than VIEW_GAP pt; a view not wholly inside the frame; a
                      view closer than VIEW_GAP pt to the title block
  L5 orphan-segment   a visible line stroke whose data-edge is not a live connection, or whose
                      connection has an end that is neither drawn on the sheet nor flagged here
"""

from __future__ import annotations

import re
from pathlib import Path

from shapely.geometry import Point

from kenforma.pid.layoutopt.lrules.geom import hit
from kenforma.pid.layoutopt.lrules.ink import ink_vis
from kenforma.pid.layoutopt.lrules.util import Index

CAP_GAP = 14.0
STACK_DX = 4.0
STACK_MOVE = 2.0
STACK_STEP = 2.2     # reference stacks: baseline step up to 2.2 x size
VIEW_GAP = 18.0    # views stay >= 18 pt apart, and clear of the title block
HEX_OUT = 1.0      # ink more than 1 pt outside its hexagon
NUM = re.compile(r'^\d{1,3}$')
LEADER_ROLES = ('label-leader', 'leader')


def caption_far(g, captions_of):
    hits = []
    for f in g.visible_flags():
        for t in captions_of(g, f):
            v = ink_vis(t)
            if v.is_empty:
                continue
            d = v.distance(f['poly'])
            if d > CAP_GAP:
                hits.append(hit('L2', g.sheet, 'caption-far', v.union(f['poly']).bounds, t['text'], round(d, 1),
                                f"caption line {d:.1f} pt from flag {f['letter']} (> {CAP_GAP:g} pt; every line)",
                                f['letter']))
    return hits


_REF = {}


def _ref_geom(ctx, sheet):
    """SheetGeom of the pre-placement reference sheet (``Context.ref_gen``), or None."""
    ref = getattr(ctx, 'ref_gen', None) if ctx is not None else None
    if not ref:
        return None
    key = (str(ref), sheet)
    if key not in _REF:
        from kenforma.pid.layoutopt.lrules.geom import SheetGeom

        name = f'{ctx.stem}_sheet{sheet}.svg'
        found = [p for p in (Path(ref) / name, Path(ref) / 'sheets' / name) if p.is_file()]
        _REF[key] = SheetGeom.from_path(found[0], sheet, ctx) if found else None
    return _REF[key]


def _stack_pairs(g):
    T = sorted([t for t in g.vtexts if not t['in_tb'] and t['role'] == 'label' and t['owner'] and not t['halo']],
               key=lambda t: t['order'])
    out = []
    for a, b in zip(T, T[1:]):
        if b['order'] - a['order'] > 2 or a['owner'] != b['owner'] or abs(a['size'] - b['size']) > 0.05:
            continue
        if NUM.match(a['text'].strip()) or NUM.match(b['text'].strip()):
            continue
        va, vb = ink_vis(a), ink_vis(b)
        if va.is_empty or vb.is_empty:
            continue
        step = b['py'] - a['py']
        dx = max(vb.bounds[0] - va.bounds[2], va.bounds[0] - vb.bounds[2], 0.0)
        out.append((a, b, va, vb, step, dx))
    return out


def stack_split(g, ctx=None):
    """Needs the pre-placement reference (ctx.ref_gen): a pair of consecutive same-owner label lines that formed a
    stack in the reference (baseline step 0.6..STACK_STEP x size, ink gap <= STACK_DX) and whose relative offset changed by
    more than STACK_MOVE pt here. Without a reference the kind is not run (on unplaced sheets it would only guess)."""
    hits = []
    rg = _ref_geom(ctx, g.sheet)
    if rg is None:
        return hits
    ref = {}
    for a, b, va, vb, step, dx in _stack_pairs(rg):
        if 0.6 * a['size'] <= step <= STACK_STEP * a['size'] and dx <= STACK_DX:
            ref[(a['order'], a['text'], b['text'])] = (b['px'] - a['px'], step)
    for a, b, va, vb, step, dx in _stack_pairs(g):
        k = (a['order'], a['text'], b['text'])
        if k not in ref:
            continue
        rx, ry = ref[k]
        mx, my = (b['px'] - a['px']) - rx, step - ry
        if (mx * mx + my * my) ** 0.5 > STACK_MOVE:
            hits.append(hit('L1', g.sheet, 'stack-split', va.union(vb).bounds, f"{a['text']} | {b['text']}"[:80],
                            round((mx * mx + my * my) ** 0.5, 1),
                            f'wrapped label split: line 2 moved {mx:+.1f},{my:+.1f} pt relative to line 1 '
                            f"(now {step:+.1f} pt below{', reversed' if step < 0 else ''})", a['owner']))
    return hits


def hex_number_out(g, containers):
    hits = []
    hexes = [c for c in containers(g).items if c['kind'] == 'hex']
    if not hexes:
        return hits
    nums = [t for t in g.vtexts if not t['in_tb'] and NUM.match((t['text'] or '').strip()) and not t['halo']]
    held = {}
    for t in nums:
        v = ink_vis(t)
        for c in hexes:
            if not v.is_empty and c['poly'].buffer(0.5).contains(v.centroid):
                held.setdefault(c['order'], []).append(t)
    for t in nums:
        v = ink_vis(t)
        if v.is_empty or any(t in ts for ts in held.values()):
            continue
        near = sorted(((c['poly'].distance(v), c) for c in hexes), key=lambda x: x[0])
        if not near or near[0][0] > 40.0 or near[0][0] < HEX_OUT:
            continue
        d, c = near[0]
        if c['order'] in held:
            continue
        hits.append(hit('L8', g.sheet, 'hex-number-out', v.union(c['poly']).bounds, t['text'], round(d, 1),
                        f"keyed-note number {t['text']} {d:.1f} pt outside its hexagon (hexagon empty)", c['tag'] or 'hex'))
    return hits


def _ink_in_hex(v, poly):
    """True when the text ink belongs inside the hex (centroid in, or almost all ink inside)."""
    if v is None or v.is_empty or poly is None or poly.is_empty:
        return False
    if poly.buffer(0.5).contains(v.centroid) and (v.area <= 0 or poly.intersection(v).area / v.area >= 0.85):
        return True
    return poly.buffer(HEX_OUT).contains(v)


def hex_tag_out(g, containers, ctx=None):
    """Instrument hexagon text (function letters, loop number) that has left its hexagon.

    A text belongs to a hex when (a) its role is tag-part or tag and its owner or data-tag
    equals the hex's tag, or (b) a pre-placement reference (ctx.ref_gen) has the same
    (order, text) at least 85 % inside that hex. Keyed-note numbers stay under hex-number-out.
    """
    hits = []
    # Keyed-note hexes (they hold a 1-3 digit number) stay under hex-number-out.
    # Instrument hexes have role "symbol".
    def _isa(c):
        return (c.get('role') or '') == 'symbol'
    hexes = [c for c in containers(g).items if c['kind'] == 'hex']
    if not hexes:
        return hits
    flagged = set()
    # (a) tagged association: tag-part text owned by an ISA hex (not the nearby equipment tag)
    by_tag = {}
    for c in hexes:
        tg = (c.get('tag') or '').strip()
        if tg and _isa(c):
            by_tag.setdefault(tg, []).append(c)
    for t in g.vtexts:
        if t['in_tb'] or t.get('halo') or t['order'] in flagged:
            continue
        if NUM.match((t.get('text') or '').strip()):
            continue
        if (t.get('role') or '') != 'tag-part':
            continue
        owner = (t.get('owner') or '').strip()
        if not owner or owner not in by_tag:
            continue
        v = ink_vis(t)
        if v.is_empty:
            continue
        # the matching hex is the one this text is supposed to sit in (nearest of that tag)
        cands = by_tag[owner]
        c = min(cands, key=lambda h: h['poly'].distance(v))
        if _ink_in_hex(v, c['poly']):
            continue
        # a caption beside a small symbol cannot be hexagon-inner tag text: the ink must be
        # able to fit in the hexagon

        vx0, vy0, vx1, vy1 = v.bounds
        hx0, hy0, hx1, hy1 = c['poly'].bounds
        if (vx1 - vx0) > (hx1 - hx0) + 1.0 or (vy1 - vy0) > (hy1 - hy0) + 1.0:
            continue
        d = 0.0 if c['poly'].intersects(v) else c['poly'].distance(v)
        flagged.add(t['order'])
        hits.append(hit('L8', g.sheet, 'hex-tag-out', v.union(c['poly']).bounds, t['text'], round(d, 1),
                        f"hex tag text {t['text']!r} {d:.1f} pt outside its hexagon {owner}", owner))
    # (b) reference: the same (order, text) was inside a hex before placement
    rg = _ref_geom(ctx, g.sheet)
    if rg is not None:
        rhex = [c for c in containers(rg).items if c['kind'] == 'hex' and _isa(c)]
        ref_host = {}
        if rhex:
            for t in rg.vtexts:
                if t['in_tb'] or t.get('halo') or NUM.match((t.get('text') or '').strip()):
                    continue
                if (t.get('role') or '') not in ('tag-part', 'tag', ''):
                    continue
                v = ink_vis(t)
                if v.is_empty:
                    continue
                for c in rhex:
                    if _ink_in_hex(v, c['poly']):
                        ref_host[(t['order'], t['text'])] = c
                        break
            now = {(t['order'], t['text']): t for t in g.vtexts}
            for key, rc in ref_host.items():
                t = now.get(key)
                if t is None or t['order'] in flagged or t['in_tb'] or t.get('halo'):
                    continue
                v = ink_vis(t)
                if v.is_empty:
                    continue
                # still inside any current hex? then it did not leave
                if any(_ink_in_hex(v, c['poly']) for c in hexes):
                    continue
                c = min(hexes, key=lambda h: h['poly'].distance(v))
                d = 0.0 if c['poly'].intersects(v) else c['poly'].distance(v)
                flagged.add(t['order'])
                hits.append(hit('L8', g.sheet, 'hex-tag-out', v.union(c['poly']).bounds, t['text'], round(d, 1),
                                f"hex tag text {t['text']!r} {d:.1f} pt outside the hex it occupied in the reference",
                                (c.get('tag') or rc.get('tag') or 'hex')))
    return hits


def _pts(x):
    if x is None or x.is_empty:
        return []
    if x.geom_type == 'Point':
        return [x]
    if hasattr(x, 'geoms'):
        return [q for y in x.geoms for q in _pts(y)]
    return [Point(c) for c in x.coords]


def cross_pipe(g, pipe_strokes):
    hits = []
    pipes = [s for s in pipe_strokes(g) if s['visible'] and s['geom'] is not None and s['kind'] != 'hop']
    pidx = Index(pipes, lambda s: s['geom'])
    for s in g.strokes:
        if s['border'] or s['geom'] is None or s['closed']:
            continue
        if not (s['role'] in LEADER_ROLES or s['kind'] == 'label-leader'):
            continue
        ends = [Point(s['pts'][0]), Point(s['pts'][-1])]
        for p in pidx.hit(s['geom']):
            x = s['geom'].intersection(p['geom'])
            pts = _pts(x)
            pts = [q for q in pts if all(q.distance(e) > 1.5 for e in ends)]
            if pts:
                q = pts[0]
                hits.append(hit('L7', g.sheet, 'cross-pipe', s['full'].bounds, s['owner'] or s['role'], None,
                                f"leader crosses process line {p['line'] or p['edge'] or ''} at {q.x:.0f},{q.y:.0f}",
                                p['line'] or ''))
                break
    return hits


def view_gap(g, min_gap=VIEW_GAP):
    """Blocker: views closer than min_gap pt, a view outside the frame, or a view closer than min_gap to the title block."""
    hits = []
    views = [(n, p) for n, p in sorted(g.views.items()) if p is not None and not p.is_empty]
    eps = 1e-9
    for i, (na, a) in enumerate(views):
        for nb, b in views[i + 1:]:
            d = 0.0 if a.intersects(b) else a.distance(b)
            if d + eps < min_gap:
                u = a.union(b)
                hits.append(hit('L5', g.sheet, 'view-gap', u.bounds, f'{na} | {nb}', d,
                                f'views {na!r} and {nb!r} are {d:.1f} pt apart (min {min_gap:g} pt)',
                                f'{na}|{nb}'))
    frame = g.frame
    if frame is not None:
        for n, v in views:
            if not v.within(frame.buffer(eps)):
                out = v.difference(frame)
                # how far the view sticks out: min width of the overflow, or 0 if they only touch
                stick = 0.0 if out.is_empty else max((out.bounds[2] - out.bounds[0],
                                                      out.bounds[3] - out.bounds[1])) if out.area else 0.0
                hits.append(hit('L5', g.sheet, 'view-gap', v.bounds, n, stick,
                                f'view {n!r} is not wholly inside the sheet frame', 'frame'))
    tb = g.title_block
    if tb is not None:
        for n, v in views:
            d = 0.0 if v.intersects(tb) else v.distance(tb)
            if d + eps < min_gap:
                hits.append(hit('L5', g.sheet, 'view-gap', v.bounds, f'{n} | title-block', d,
                                f'view {n!r} is {d:.1f} pt from the title block (min {min_gap:g} pt)',
                                'title-block'))
    return hits
# ---- L5 orphan-segment -------------------------------------------------------------------
ORPHAN_FLAG_JOIN = 3.0   # a stroke touches a flag body or port
_SKIP_ROLES = {'hop', 'offsheet-flag', 'label-leader', 'leader', 'junction'}


def _drawn_tags(g):
    """Tags drawn on the sheet: symbols and boxes with data-tag, and tag texts."""
    out = set()
    for sh in g.shapes:
        if sh['tag'] and sh['role'] != 'offsheet-flag':
            out.add(sh['tag'])
    for st in g.strokes:
        if st['tag'] and st['role'] not in _SKIP_ROLES:
            out.add(st['tag'])
    for T in g.texts:
        if T.get('visible') and T['role'] == 'tag' and T['tag']:
            out.add(T['tag'])
    return out


def orphan_segment(g, ctx):
    """A visible line stroke that belongs to no live connection, or to one with an end that is
    not drawn on this sheet (an end homed on this sheet, or with no home) or, for an end homed
    on another sheet, not carried by a flag drawn here. One hit per connection."""
    hits = []
    if ctx is None or not g.process:
        return hits
    live = {e['edge_id']: e for e in ctx.edges}
    retired = {e['edge_id'] for e in ctx.retired_edges}
    drawn = _drawn_tags(g)
    flag_edges = set()
    for f in g.visible_flags():
        flag_edges |= {x.strip() for x in (f['edge'] or '').split(';') if x.strip()}
        r = ctx.by_letter.get(f['letter'])
        if r:
            flag_edges |= set(r.get('edges') or [])
    done = set()
    for s in g.strokes:
        if s['border'] or not s['visible'] or s['role'] in _SKIP_ROLES or s['closed']:
            continue
        if s['role'] not in ('pipe', 'impulse', 'signal') and not s['edge']:
            continue
        ids = [x.strip() for x in (s['edge'] or '').split(';') if x.strip()]
        if not ids:
            continue
        for eid in ids:
            if eid in done:
                continue
            e = live.get(eid)
            if e is None:
                done.add(eid)
                why = 'retired connection' if eid in retired else 'no live connection with this id'
                hits.append(hit('L5', g.sheet, 'orphan-segment', s['geom'].bounds, s['line'] or eid, None,
                                f'{why}: {eid}', eid))
                continue
            ends = [t for t in (e.get('from_tag', ''), e.get('to_tag', '')) if t]
            # an end homed here must be drawn; an end homed elsewhere must be carried by a flag
            missing = [t for t in ends if t not in drawn
                       and not (ctx.sheet_of_tag(t) not in (None, g.sheet) and eid in flag_edges)]
            if missing:
                done.add(eid)
                hits.append(hit('L5', g.sheet, 'orphan-segment', s['geom'].bounds, s['line'] or eid, len(missing),
                                f"{eid}: end {', '.join(missing)} not drawn on {g.sheet} and not carried by a flag", eid))
    return hits
