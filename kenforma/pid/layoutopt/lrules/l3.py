# SPDX-License-Identifier: AGPL-3.0-only
"""L3 every line end terminates (process strokes, hops as continuations).

Each visible end of a pipe stroke must be within EPS_TERM of a terminal:
another stroke (joint / tee / symbol outline / hop), a closed symbol shape,
an off-sheet flag port, or a vent label ('to atm', 'stack', ...); a thin (sw <= 1.2) stroke with
no data-line ending within 3 pt of a text is a leader/dimension line and is left to L7.
An end created by the view clip (a cut end) must have an off-sheet flag on the
line within CUT_FLAG_R, else 'cut-noflag'.
Kinds: open-end, cut-noflag.
"""
from __future__ import annotations
import re
from shapely.geometry import Point
from kenforma.pid.layoutopt.lrules.geom import hit
from .util import Index, endpoints
from .l2 import is_hop, pipe_strokes

EPS_TERM, EPS_CUT, CUT_FLAG_R = 1.0, 0.8, 45.0
VENT_RX = re.compile(r'\b(to atm|atm|atmosphere|vent|stack|outdoors|drain|exhaust|plug|cap(ped)?)\b', re.I)


def check(g, ctx=None):
    hits = []
    if not g.process:
        return hits
    pipes = pipe_strokes(g)
    others = [s for s in g.strokes if not s['border']]
    oidx = Index(others, lambda s: s['geom'])
    from shapely.geometry import LineString as _LS
    syms = []
    for sh in g.shapes:
        if sh['poly'].is_empty or len(sh['outline']) < 3:
            continue
        if sh['poly'].area > 40000:          # page / band / panel backgrounds are not terminals
            continue
        syms.append(dict(sh, ring=_LS(list(sh['outline']) + [sh['outline'][0]])))
    sidx = Index(syms, lambda sh: sh['poly'])
    vt = Index([t for t in g.vtexts if VENT_RX.search(t['text'])], lambda t: t['vis'])
    allt = Index(list(g.vtexts), lambda t: t['vis'])
    flags = g.visible_flags()
    fports = Index([dict(p=Point(f['port']), f=f) for f in flags], lambda d: d['p'])
    fbodies = Index(flags, lambda f: f['poly'])
    for s in pipes:
        if 'legend' in (s['view'] or ''):
            continue              # legend samples are open by design
        for (e, nb, part, i) in endpoints(s['geom']):
            P = Point(e)
            # cut end?
            cut = s['clip'] is not None and P.distance(s['clip'].boundary) <= EPS_CUT and \
                not Point(s['pts'][0 if i == 0 else -1]).distance(P) < 0.05
            if cut and is_hop(s):

                continue          # a hop arc cut by the view edge: the cut of its parent line is reported (L2 / here)
            if cut:
                ok = any(f['poly'].buffer(2.0).intersects(part) and Point(f['port']).distance(P) <= CUT_FLAG_R
                         for f in fbodies.near(P, CUT_FLAG_R))
                if not ok:
                    hits.append(hit('L3', g.sheet, 'cut-noflag', P.buffer(4).bounds,
                                    s['line'] or s['color'], None, 'line cut by the view edge, no flag on it',
                                    f"{s['elem']}#{s['nth']}"))
                continue
            if fports.near(P, EPS_TERM):
                continue
            ok = False
            for o in oidx.near(P, EPS_TERM):
                if o['order'] == s['order']:
                    # own polyline: only a closing/self tee counts, not the adjacent vertex
                    continue
                ok = True
                break
            if not ok:
                for sh in sidx.near(P, EPS_TERM):
                    if sh['order'] != s['order'] and (sh['ring'].distance(P) <= EPS_TERM or sh['poly'].contains(P)):
                        ok = True
                        break
            if not ok and vt.near(P, 8.0):
                ok = True
            if not ok and not s['line'] and s['sw'] <= 1.2 and allt.near(P, 3.0):
                ok = True         # thin unlabelled stroke ending on a text = a leader / dimension line (L7 owns it)
            if not ok:
                hits.append(hit('L3', g.sheet, 'open-end', P.buffer(4).bounds, s['line'] or s['color'], None,
                                'line end touches no terminal', f"{s['elem']}#{s['nth']}"))
    return hits
