# SPDX-License-Identifier: AGPL-3.0-only
"""L2 off-sheet flags sit on their own line and pair up across sheets.

Per visible flag (data-role offsheet-flag) on a process sheet:
  count       a flag row end (letter, a|b) has != 1 visible flag on its sheet, or a flag is drawn
              on a sheet that is not in its row
  port-open   no visible line stroke ends within EPS_PORT of the port (middle of the flat end)
  wrong-line  the stroke at the port carries a data-line other than the row's line
  port-angle  the port stroke's last segment is not parallel to the flag axis (+-2 deg)
  tip-far     the tip is farther than D_EDGE from the flag's view clip edge
  body-over   another line stroke runs through the flag body
  caption     the captions do not name the mate sheet (its id as a whole word)
  caption-far (placed.py) a caption line whose ink is more than 14 pt from its flag
  crossing-noflag / crossing-flag-off   a visible line stroke cut by its view clip while the
              routed polyline continues (the line leaves the view) must end at the port of exactly
              one flag. flag-off: a flag is within D_EDGE but its port is not at the cut; noflag:
              none. The mate sheet is read from the cut connection (data-edge -> Context.edges
              'sheet' a>b); when the mate draws no stroke of that line there, 'why' says so.
  crossing-view  advisory: the cut is between two views of the same sheet; no flag pair is due.
"""

from __future__ import annotations

import re

from shapely.geometry import Point

from kenforma.pid.layoutopt.lrules.geom import hit
from kenforma.pid.layoutopt.lrules.util import Index, ang_between, angle_deg, endpoints

EPS_PORT, ANG_TOL, D_EDGE, DELTA = 1.0, 2.0, 36.0, 1.5
LINE_ROLES = {'pipe', 'impulse', 'signal', 'hop'}
NOT_PIPE_ROLES = ('label-leader', 'leader', 'junction', 'rule', 'box', 'offsheet-flag', 'symbol',
                  'notes-box', 'title-block', 'tag', 'tag-part', 'label')


def is_hop(s) -> bool:
    return s['role'] == 'hop' or s['kind'] == 'hop'


def pipe_strokes(g):
    """Line strokes: pipes, impulse lines, signals and hops (data-role), or any stroke without
    a role that carries a data-line."""
    out = []
    for s in g.strokes:
        if s['border'] or s['role'] in NOT_PIPE_ROLES:
            continue
        if s['role'] in LINE_ROLES or (not s['role'] and s['line']):
            out.append(s)
    return out


def _inv(M):
    a, b, c, d, e, f = M
    det = a * d - b * c
    return (d / det, -b / det, -c / det, a / det, (c * f - d * e) / det, (b * e - a * f) / det)


def _ap(M, x, y):
    a, b, c, d, e, f = M
    return (a * x + c * y + e, b * x + d * y + f)


def edge_sheets(ctx, edge_ids):
    """Sheets of the connections named in a data-edge value (';'-joined), from Context.edges."""
    out = set()
    if ctx is None:
        return out
    want = {e.strip() for e in (edge_ids or '').split(';') if e.strip()}
    for e in ctx.edges:
        if e.get('edge_id') in want:
            out |= {x for x in (e.get('sheet') or '').split('>') if x}
            for k in ('from_tag', 'to_tag'):
                sh = ctx.sheet_of_tag(e.get(k) or '')
                if sh:
                    out.add(sh)
    return out


def mate_geom(g, sheet):
    """SheetGeom of another sheet of the same run (cached on the run's geometry map)."""
    run = getattr(g, 'run', None)
    if run is None or not sheet:
        return None
    return run.get(sheet)


def _mate_draws(g, mate, src, line, color):
    """Does the mate sheet draw a visible stroke of the same line (or colour) within 3 pt of the
    source point? None when unknown."""
    m = mate_geom(g, mate)
    if m is None or not m.process or src is None:
        return None
    for v, M in sorted(m.view_M.items()):
        clip = m.views.get(v)
        if clip is None:
            continue
        q = Point(_ap(M, *src))
        if clip.distance(q) > 3.0:
            continue
        for t in m.strokes:
            if t['border'] or t['geom'] is None or not t['visible']:
                continue
            same = (line and t['line'] == line) or (not line and t['color'] == color)
            if same and t['geom'].distance(q) <= 3.0:
                return True
    return False


def crossings(g, ctx):
    """Clip cuts of routed strokes on g: [(page point, stroke, mate sheet or None, source point)]."""
    out, seen = [], set()
    for s in pipe_strokes(g):
        if not s['visible'] or s['geom'] is None or s['clip'] is None or s['closed']:
            continue
        if 'legend' in (s['view'] or '') or is_hop(s):
            continue
        full, clip = s['full'], s['clip']
        ends = [Point(s['pts'][0]), Point(s['pts'][-1])]
        for (e, _nb, _part, _i) in endpoints(s['geom']):
            P = Point(e)
            if P.distance(clip.boundary) > 0.8 or min(P.distance(q) for q in ends) < 0.05:
                continue
            key = (s['line'] or s['color'], round(e[0]), round(e[1]))
            if key in seen:
                continue
            seen.add(key)
            t = full.project(P)
            out_pt = None
            for dt in (3.0, -3.0):
                q = full.interpolate(min(max(t + dt, 0), full.length))
                if not clip.buffer(0.5).contains(q):
                    out_pt = q
                    break
            src = _ap(_inv(s['M']), out_pt.x, out_pt.y) if out_pt is not None and s.get('M') else None
            others = sorted(edge_sheets(ctx, s['edge']) - {g.sheet})
            mate = others[0] if len(others) == 1 else None
            if out_pt is not None and not others and s['edge'] and ctx is not None:
                mate = g.sheet  # the connection lives on this sheet only: a cut between its views
            out.append((e, s, mate, src))
    return out


def captions_of(g, f):
    """Captions of a flag: texts with role offsheet-caption and the flag's data-flag letter, else
    the captions painted right after the flag polygon."""
    caps = [t for t in g.texts if t['role'] == 'offsheet-caption' and t['data'].get('flag') == f['letter']]
    if caps:
        return caps
    return [t for t in g.texts if t['role'] == 'offsheet-caption' and f['order'] < t['order'] <= f['order'] + 3]



def check(g, ctx):
    hits = []
    if not g.process:
        return hits
    flags = g.visible_flags()
    pipes = pipe_strokes(g)
    pidx = Index(pipes, lambda s: s['geom'])
    allidx = Index(pipes, lambda s: s['geom'])
    # count per register end
    seen = {}
    for f in flags:
        seen.setdefault(f['letter'], []).append(f)
    for r in ctx.rows:
        for end in ('a', 'b'):
            if r[end] != g.sheet:
                continue
            n = len(seen.get(r['letter'], []))
            if n != 1:
                b = seen[r['letter']][0]['poly'].bounds if n else (0, 0, 0, 0)
                hits.append(hit('L2', g.sheet, 'count', b, r['letter'], n, f'{n} flags drawn for end {end}', r['line']))
    for f in flags:
        r = ctx.by_letter.get(f['letter'])
        fb = f['poly'].bounds
        if r is None or g.sheet not in (r['a'], r['b']):
            hits.append(hit('L2', g.sheet, 'count', fb, f['letter'], None, 'flag on a sheet not in its register row', ''))
        port = Point(f['port'])
        # port contact
        best = None
        for s in pidx.near(port, 6.0):
            for (e, nb, part, _i) in endpoints(s['geom']):
                d = port.distance(Point(e))
                if best is None or d < best[0]:
                    best = (d, s, e, nb)
        if best is None or best[0] > EPS_PORT:
            # a line passing under/through the port, or nothing at all
            passing = [s for s in pidx.near(port, EPS_PORT)]
            why = 'line passes the port without ending' if passing else 'no pipe stroke at the port'
            hits.append(hit('L2', g.sheet, 'port-open', fb, f['letter'], None if best is None else best[0], why,
                            r['line'] if r else ''))
        else:
            d, s, e, nb = best
            if r and s['line'] and s['line'] != r['line']:
                hits.append(hit('L2', g.sheet, 'wrong-line', fb, f['letter'], d, f"port stroke line {s['line']}", r['line']))
            axis = angle_deg(f['port'], f['tip'])
            seg = angle_deg(nb, e)
            if ang_between(axis, seg) > ANG_TOL:
                hits.append(hit('L2', g.sheet, 'port-angle', fb, f['letter'], ang_between(axis, seg),
                                'port stroke not along the flag axis', ''))
        # pointing
        if f['clip'] is not None:
            dt = Point(f['tip']).distance(f['clip'].boundary)
            if dt > D_EDGE:
                hits.append(hit('L2', g.sheet, 'tip-far', fb, f['letter'], dt, 'tip far from the view edge', ''))
        # foreign line under the body
        body = f['poly'].buffer(-0.5)
        for s in allidx.hit(body):
            if s['order'] == f['order']:
                continue
            inside = s['geom'].intersection(body)
            if inside.length > 1.0:
                hits.append(hit('L2', g.sheet, 'body-over', fb, f['letter'], -inside.length,
                                'stroke runs under/through the flag body', f"{s['kind']} {s['color']} {s['line']}"))
                break
        # caption names the mate sheet
        if r:
            mate = r['b'] if g.sheet == r['a'] else r['a']
            caps = ' '.join(t['text'] for t in captions_of(g, f))
            if not re.search(r'(?<![\w-])' + re.escape(mate) + r'(?![\w-])', caps, re.I):
                hits.append(hit('L2', g.sheet, 'caption', fb, f['letter'], None, f'caption does not name {mate}', caps[:50]))
    # attachment completeness from routed strokes
    for (e, s, mate, src) in crossings(g, ctx):
        P = Point(e)
        at = [f for f in flags if Point(f['port']).distance(P) <= EPS_PORT]
        if len(at) == 1:
            continue
        label = s['line'] or f"{s['kind'] or s['elem']} {s['color']}"
        if mate == g.sheet:
            # the cut is between two views of the same sheet: no off-sheet pair is due, but the line is
            # broken on the page; reported separately so it can be judged (advisory)
            hits.append(hit('L2', g.sheet, 'crossing-view', P.buffer(6).bounds, label, None,
                            'line cut between two views of the same sheet', f"{s['elem']}#{s['nth']}"))
            continue
        draws = _mate_draws(g, mate, src, s['line'], s['color']) if (mate and src and mate != g.sheet) else None
        tail = f' -> {mate}' if mate else ''
        if draws is False:
            tail += f" (mate {mate} draws no {s['line'] or 'such'} line there)"
        if len(at) > 1:
            hits.append(hit('L2', g.sheet, 'crossing-noflag', P.buffer(6).bounds, label, None,
                            f'{len(at)} flags share this crossing port{tail}', f"{s['elem']}#{s['nth']}"))
            continue
        near = sorted((Point(f['port']).distance(P), f['letter']) for f in flags
                      if Point(f['port']).distance(P) <= D_EDGE)
        if near:
            hits.append(hit('L2', g.sheet, 'crossing-flag-off', P.buffer(6).bounds, label, near[0][0],
                            f'line leaves the sheet here; nearest flag {near[0][1]} port {near[0][0]:.1f} pt away{tail}',
                            f"{s['elem']}#{s['nth']}"))
        else:
            hits.append(hit('L2', g.sheet, 'crossing-noflag', P.buffer(6).bounds, label, None,
                            f'line leaves the sheet here with no flag{tail}', f"{s['elem']}#{s['nth']}"))
    from .placed import caption_far
    hits += caption_far(g, captions_of)
    return hits
