# SPDX-License-Identifier: AGPL-3.0-only
"""L7 leaders: own label to own symbol.

Leaders: strokes with data-role leader / label-leader, plus inferred leaders (thin black open
line/polyline without a role, sw <= 0.6, length < 150 pt, one end within 3 pt of a text).
  end-label     no end within 3 pt of a text box (own label)
  end-target    the far end is not within 1.0 pt of its target: data-target names a tag (that
                symbol's outline or parts) or a line (a stroke of that line); a role leader with an
                empty target lands on nothing; untyped -> any symbol outline or pipe
  through-text  interior (3 pt trimmed each end) within 1.5 pt of a text other than its own label
  through-symbol interior crosses a closed symbol outline other than its owner / target / the label's own container
  through-flag  interior within 1.5 pt of an off-sheet flag
  shallow-cross crosses or runs along a pipe at < 30 deg
  too-long      length > 72 pt
"""
from __future__ import annotations
from shapely.geometry import Polygon, Point, LineString
from shapely.ops import substring
from kenforma.pid.layoutopt.lrules.geom import LEADER_ROLES, hit
from .util import Index, parts, angle_deg, ang_between
from .l2 import pipe_strokes

ATTACH, ON_TARGET, DELTA, MIN_ANG, MAX_LEN = 3.0, 1.0, 1.5, 30.0, 72.0
DASHED_BOX_MIN = 2500.0     # dashed closed outlines larger than this are group boxes, not symbols


DARK = ('#000', '#000000', 'black', '#111', '#111111', '#222', '#222222')


def leaders(g):
    out = []
    tidx = Index(g.vtexts, lambda t: t['vis'])
    for s in g.strokes:
        if s['border'] or s['geom'] is None:
            continue
        if s['role'] == 'leader' and not (s['full'].length < 150 and s['color'] in DARK):
            continue  # long or grey strokes with role leader are drop lines, not label leaders
        if s['role'] in LEADER_ROLES or s['kind'] == 'label-leader':
            out.append((s, 'p0'))
        elif s['role'] in ('impulse', 'symbol-part', 'pipe', 'junction', 'rule', 'symbol', 'box', 'shape') or \
                s['kind'] in ('impulse', 'tap'):
            continue
        elif (not s['role'] and not s['kind'] and not s['closed'] and s['elem'] in ('line', 'polyline') and s['sw'] <= 0.6
              and s['color'] in ('#000', '#000000', 'black') and not s['dash'] and s['full'].length < 150):
            a, b = Point(s['pts'][0]), Point(s['pts'][-1])
            if tidx.near(a, ATTACH) or tidx.near(b, ATTACH):
                out.append((s, 'inferred'))
    return out, tidx


def check(g, ctx=None):
    hits = []
    if not g.process:
        return hits
    L, tidx = leaders(g)
    g._flag_letters = {f['letter'] for f in g.flags} if hasattr(g, 'flags') else set()
    rings = []
    # dashed closed outlines are group / boundary boxes, not symbols (review FP: leader through a dashed group box,
    # end-target on a dashed boundary)
    dashed = {x['order'] for x in g.strokes if x['closed'] and x.get('dash') and x['geom'] is not None
              and Polygon(x['pts']).area > DASHED_BOX_MIN}
    for sh in g.shapes:
        if sh['order'] in dashed:
            continue
        if len(sh['outline']) >= 3 and sh['poly'].area < 40000 and sh['role'] not in ('title-block',):
            rings.append(dict(sh, ring=LineString(list(sh['outline']) + [sh['outline'][0]])))
    ridx = Index(rings, lambda r: r['ring'])
    fidx = Index(g.visible_flags(), lambda f: f['poly'])
    pidx = Index(pipe_strokes(g), lambda s: s['geom'])
    for s, src in L:
        full = s['full']
        a, b = Point(full.coords[0]), Point(full.coords[-1])
        la, lb = tidx.near(a, ATTACH), tidx.near(b, ATTACH)
        # own label end
        own = la + lb
        if s['owner']:
            # the leader's own label is the text owned by (or tagged as) its owner
            po = [t for t in la + lb if s['owner'] in (t['owner'], t['tag']) or t['text'].startswith(s['owner'])]
            own = po or own
        # a leader with a real (non-offsheet) label at either end is a label leader, not a flag stub
        real = [t for t in la + lb if not (t['role'] or '').startswith('offsheet')]
        if real and own and all((t['role'] or '').startswith('offsheet') for t in own):
            own = real
        if (own and all((t['role'] or '').startswith('offsheet') for t in own)) or \
                (s['owner'] and s['owner'] in getattr(g, '_flag_letters', ())) :
            continue        # stub from an off-sheet flag to its pipe: L2 (port-open / port-angle) owns it
        label_end, far = (a, b) if la else (b, a)
        if own and own[0] in lb and own[0] not in la:
            label_end, far = b, a
        bb = full.bounds
        nm = s['tag'] or s['owner'] or (own[0]['text'] if own else s['role'] or 'leader')
        if not own:
            hits.append(hit('L7', g.sheet, 'end-label', bb, nm, None, 'no end within 3 pt of a label', src))
        own_orders = {t['order'] for t in own}
        # far end on a symbol outline
        cands = ridx.near(far, ON_TARGET)
        tk = s['data'].get('target-kind', '')
        if s['target'] and not tk:
            on_line = any(p['line'] == s['target'] for p in pidx.items)
            tk = 'line' if on_line and not any(r['tag'] == s['target'] for r in rings) else 'tag'
        if s['target'] and tk == 'tag':
            tr = [r for r in rings if r['tag'] == s['target']]
            # the target symbol = its closed outlines plus its symbol-part strokes (valve bodies are strokes)
            parts_ = [x for x in g.strokes if s['target'] in (x['tag'], x['owner']) and x is not s and
                      x['role'] not in LEADER_ROLES]
            ds = [r['ring'].distance(far) for r in tr] + [x['geom'].distance(far) for x in parts_ if x['geom'] is not None]
            d = min(ds, default=None)
            if d is None:
                hits.append(hit('L7', g.sheet, 'end-target', bb, nm, None, f"target {s['target']} not drawn on this sheet", s['target']))
            elif d > ON_TARGET and not any(r['poly'].buffer(ON_TARGET).contains(far) for r in tr):
                hits.append(hit('L7', g.sheet, 'end-target', bb, nm, d, f"far end {d:.1f} pt from its target {s['target']}", s['target']))
        elif s['target'] and tk == 'line':
            d = min((p['geom'].distance(far) for p in pidx.near(far, 8.0) if p['line'] == s['target']), default=None)
            if d is None or d > ON_TARGET:
                hits.append(hit('L7', g.sheet, 'end-target', bb, nm, d, f"far end not on its target line {s['target']}", s['target']))
        elif s['role'] in LEADER_ROLES and 'target' in s['data_own'] and not s['target']:
            # an explicit empty data-target: the emitter found no symbol or line at the far end
            hits.append(hit('L7', g.sheet, 'end-target', bb, nm, None, 'far end lands on no symbol or line (empty target)', src))

        elif s['tag']:
            tg = [r for r in cands if r['tag'] == s['tag']]
            if not tg and any(r['tag'] == s['tag'] for r in rings):
                hits.append(hit('L7', g.sheet, 'end-target', bb, nm, None, f"far end not on {s['tag']}",
                                ','.join(sorted({r['tag'] for r in cands if r['tag']}))[:40] or src))
            elif not cands and not pidx.near(far, ON_TARGET):
                hits.append(hit('L7', g.sheet, 'end-target', bb, nm, None, 'far end on no symbol outline', src))
        elif not cands and not pidx.near(far, ON_TARGET):
            hits.append(hit('L7', g.sheet, 'end-target', bb, nm, None, 'far end on no symbol outline', src))
        # interior
        Ltot = full.length
        if Ltot > 2 * ATTACH + 0.5:
            inner = substring(full, ATTACH, Ltot - ATTACH)
            if s['clip'] is not None:
                inner = inner.intersection(s['clip'])
            if not inner.is_empty:
                for t in tidx.near(inner, DELTA):
                    if t['order'] in own_orders:
                        continue
                    hits.append(hit('L7', g.sheet, 'through-text', bb, nm, t['vis'].distance(inner),
                                    'leader interior near another text', t['text'])); break
                tgt_tag = s['tag']
                for r in ridx.hit(inner):
                    if tgt_tag and r['tag'] == tgt_tag:
                        continue
                    if r['tag'] and r['tag'] in (s['owner'], s['target']):
                        continue        # own owner or target symbol
                    if r['poly'].area <= 2500 and (r['ring'].distance(label_end) <= ATTACH + 1.0 or
                                                   r['poly'].buffer(1.0).contains(label_end)):
                        continue        # the label's own container (hex note, bubble) the leader starts from
                    if r['ring'].distance(far) <= ON_TARGET:
                        continue        # the target outline itself
                    hits.append(hit('L7', g.sheet, 'through-symbol', bb, nm, None, 'leader crosses a symbol outline',
                                    r['tag'] or r['elem'])); break
                if fidx.near(inner, DELTA):
                    hits.append(hit('L7', g.sheet, 'through-flag', bb, nm, None, 'leader touches a flag',
                                    fidx.near(inner, DELTA)[0]['letter']))
                la_ = angle_deg(full.coords[0], full.coords[-1])
                for p in pidx.hit(inner.buffer(0.3)):
                    for seg in parts(p['geom'].intersection(inner.buffer(2.0))):
                        c = list(seg.coords)
                        if len(c) >= 2 and seg.length > 0.5:
                            if min(ang_between(la_, angle_deg(c[0], c[-1])), ang_between(la_ + 180, angle_deg(c[0], c[-1]))) < MIN_ANG:
                                hits.append(hit('L7', g.sheet, 'shallow-cross', bb, nm, None, 'leader along / shallow over a pipe',
                                                p['line'] or p['color']))
                                break
                    else:
                        continue
                    break
        if Ltot > MAX_LEN:
            hits.append(hit('L7', g.sheet, 'too-long', bb, nm, Ltot, 'leader longer than 72 pt', src))
    from .placed import cross_pipe
    hits += cross_pipe(g, pipe_strokes)
    return hits
