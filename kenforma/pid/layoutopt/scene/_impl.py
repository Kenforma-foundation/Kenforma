# SPDX-License-Identifier: AGPL-3.0-only
"""Scene construction: every visible primitive of one sheet SVG in page pt.

Each record carries page-space geometry (after the full CTM), its effective clip
(shapely geometry or None), its paint-order index and its data-* attributes.

Records (dicts):
  texts   : text, poly (4 page pts, rotated), shp (Polygon of the ink box), vis
            (shp clipped), size (page pt), raw_size, bold, anchor, fill, halo,
            px, py (transformed origin), x, y (raw attributes), halo_fg, halo_bg
  strokes : pts (page polyline, unclipped), closed, sw (page pt), color, dash,
            full (unclipped LineString), geom (clipped), visible, ink (geom
            buffered by sw/2, flat caps), circle
  shapes  : every closed outline (any fill): poly (clipped), outline, color,
            opaque, dark, circle
  fills   : the opaque subset of shapes
Common keys: order (paint index, unique), elem, nth (n-th element of that name
in the file), clip, view, data (data-* inherited from wrapper groups, never
role), data_own, kind, role, tag, line, edge, owner, target, id, M (CTM),
tb (inside a title-block group).

The ink box of a text runs from CAP * size above the baseline to DESC * size
below it. Imported lazily by ``Scene`` so shapely and fontTools load on first use.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

from shapely.geometry import Point as _Pt
from shapely.geometry import Polygon
from shapely.geometry import box as sbox
from shapely.geometry import LineString
from shapely.ops import unary_union
from shapely.strtree import STRtree as _STR

from kenforma.pid.layoutopt.scene.svgutil import (
    HALO_STROKES,
    NO_STROKE,
    SKIP_TAGS,
    _apply,
    _attr,
    _clip_id,
    _collect_clip_paths,
    _float,
    _inherit,
    _local_name,
    _mat_mul,
    _parse_points,
    _path_segments,
    parse_transform,
    transform_scale,
)

CAP, DESC = 0.72, 0.16
WHITE = {'#fff', '#ffffff', 'white'}


def color_dark(c):
    c = (c or '').strip().lower()
    if c in ('', 'none', 'transparent'):
        return False
    if c == 'black':
        return True
    if c in WHITE:
        return False
    m = re.fullmatch(r'#([0-9a-f]{3}|[0-9a-f]{6})', c)
    if not m:
        return True
    h = m.group(1)
    if len(h) == 3:
        h = ''.join(ch * 2 for ch in h)
    r, g, b = (int(h[i:i + 2], 16) / 255.0 for i in (0, 2, 4))
    return (0.299 * r + 0.587 * g + 0.114 * b) < 0.6


def _page_clip(rects, M):
    out = []
    for x0, y0, x1, y1 in rects or []:
        a = _apply(M, x0, y0); b = _apply(M, x1, y1)
        out.append((min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1])))
    return out


# ------------------------------------------------------------------
def viewbox_size(svg_text):
    """(width, height) from a ``viewBox="0 0 W H"`` root, default ANSI D landscape."""
    m = re.search(r'viewBox="\s*0[ ,]+0[ ,]+([\d.]+)[ ,]+([\d.]+)\s*"', svg_text)
    return (float(m.group(1)), float(m.group(2))) if m else (2448.0, 1584.0)


def clip_geom(S, clip):
    if not clip:
        return None
    k = tuple(clip)
    g = S._clipcache.get(k)
    if g is None:
        g = unary_union([sbox(*r) for r in clip])
        S._clipcache[k] = g
    return g

def _build(S):
    root = ET.fromstring(S.svg)
    clips = _collect_clip_paths(root)
    nth, cnt = {}, {}
    for el in root.iter():
        t = _local_name(el.tag) if isinstance(el.tag, str) else ''
        cnt[t] = cnt.get(t, -1) + 1
        nth[id(el)] = cnt[t]
    order = [0]

    def walk(el, M, inh, clip, fill_inh, view, data_inh, tb=False):
        t = el.get('transform')
        if t:
            M = _mat_mul(M, parse_transform(t))
        hidden, inh2 = _inherit(el, inh)
        tag = _local_name(el.tag)
        if tag in SKIP_TAGS or hidden:
            return
        if el.get('data-view'):          # before the clip, so a clip on the same element counts
            view = el.get('data-view')
            S.view_M.setdefault(view, M)
        cp = el.get('clip-path')
        if cp:
            cid = _clip_id(cp)
            if cid in clips:
                pc = _page_clip(clips[cid], M)
                clip = pc if clip is None else [
                    (max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))
                    for a in clip for b in pc
                    if min(a[2], b[2]) > max(a[0], b[0]) and min(a[3], b[3]) > max(a[1], b[1])]
                if not clip:
                    return
                if view:
                    S.views.setdefault(view, clip_geom(S, clip))
        data = dict(data_inh)
        for k, v in el.attrib.items():
            if k.startswith('data-') and k not in ('data-view', 'data-scale'):
                data[k[5:]] = v
        f = el.get('fill')
        if f is None:
            f = _attr(el, 'fill')
        fill_here = f if f is not None else fill_inh
        order[0] += 1
        cg = clip_geom(S, clip)
        own = {k[5:]: v for k, v in el.attrib.items() if k.startswith('data-')}
        tb = tb or own.get('role') == 'title-block'
        # group-level data-* (line, edge, owner, target, tag, kind; never role) inherit onto
        # child records; the element's own attribute wins. data_own = the element's own only.
        eff = dict(data_inh)
        eff.update(own)
        kind = eff.get('p0-kind') or eff.get('kind', '')
        meta = {'order': order[0], 'clip': cg, 'view': view, 'elem': tag, 'nth': nth.get(id(el), -1),
                'data': eff, 'data_own': own, 'kind': kind, 'role': own.get('role', ''),
                'tag': eff.get('tag', ''), 'line': eff.get('line', ''), 'edge': eff.get('edge', ''),
                'owner': eff.get('owner', ''), 'target': eff.get('target', ''), 'id': el.get('id') or '',
                'M': M, 'tb': tb}
        if meta['role'] == 'offsheet-flag' and not meta['tag']:
            meta['tag'] = eff.get('flag', '')  # the flag polygon is addressed by its letter
        if tag == 'text':
            _text(S, el, M, meta, fill_here)
            return
        _shape(S, el, M, inh2, meta, fill_here)
        # children of a <g> inherit group-level data-* only for g wrappers
        pass_data = data_inh
        if tag == 'g':
            pass_data = dict(data_inh)
            for k in ('line', 'edge', 'owner', 'target', 'tag', 'kind', 'p0-kind'):
                if k in own:
                    pass_data[k] = own[k]
        for ch in list(el):
            walk(ch, M, inh2, clip, fill_here, view, pass_data, tb)

    walk(root, (1, 0, 0, 1, 0, 0),
         {'display': 'inline', 'visibility': 'visible', 'opacity': 1, 'clip-path': None},
         None, None, '', {})
    _link_halos(S)

def _link_halos(S):
    """Halo texts get halo_fg (order of the drawn text they back); drawn texts get halo_bg."""
    fg = {}
    for t in S.texts:
        t.setdefault('halo_fg', None); t.setdefault('halo_bg', None)
        if not t['halo']:
            fg.setdefault((t['text'], round(t['px'], 1), round(t['py'], 1)), []).append(t)
    for t in S.texts:
        if t['halo']:
            c = [f for f in fg.get((t['text'], round(t['px'], 1), round(t['py'], 1)), []) if f['order'] > t['order']]
            if c:
                f = min(c, key=lambda r: r['order'])
                t['halo_fg'] = f['order']
                if f['halo_bg'] is None:
                    f['halo_bg'] = t['order']

# ------------------------------------------------------------------
def to_source(S, pt, view=None):
    """Page pt -> source units of `view` (default: the view whose clip holds pt).
    Returns (x, y, view) or None when the point is in no view (page-level ink)."""
    v = view or view_at(S, pt)
    M = S.view_M.get(v)
    if not M:
        return None
    a, b, c, d, e, f = M
    det = a * d - b * c
    x, y = pt
    return ((d * (x - e) - c * (y - f)) / det, (-b * (x - e) + a * (y - f)) / det, v)

def src_bbox(S, rec):
    """Bounding box of a record in its view's source units (None for page-level records)."""
    g = rec.get('shp') or rec.get('full') or rec.get('poly')
    if g is None:
        return None
    x0, y0, x1, y1 = g.bounds
    v = rec.get('view') or view_at(S, ((x0 + x1) / 2, (y0 + y1) / 2))
    a = to_source(S, (x0, y0), v); b = to_source(S, (x1, y1), v)
    if a is None or b is None:
        return None
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[0], b[0]), max(a[1], b[1]), v)

def _text(S, el, M, meta, fill_here):
    s = re.sub(r'\s+', ' ', ''.join(el.itertext())).strip()
    fill = (fill_here or '#000').lower()
    if not s or fill in NO_STROKE:
        return
    halo = fill in HALO_STROKES and (_attr(el, 'stroke') or '').lower() in HALO_STROKES
    size = _float(el.get('font-size') or _attr(el, 'font-size'))
    if size <= 0:
        return
    x, y = _float(el.get('x')), _float(el.get('y'))
    bold = 'bold' in (el.get('font-weight') or _attr(el, 'font-weight') or '').lower()
    anc = el.get('text-anchor') or _attr(el, 'text-anchor') or 'start'
    l, r = S.measure(s, x, size, bold, anc)
    y0, y1 = y - CAP * size, y + DESC * size
    poly = [_apply(M, l, y0), _apply(M, r, y0), _apply(M, r, y1), _apply(M, l, y1)]
    shp = Polygon(poly)
    if not shp.is_valid or shp.area <= 0:
        return
    cg = meta['clip']
    vis = shp if cg is None else shp.intersection(cg)
    px, py = _apply(M, x, y)
    S.texts.append(dict(meta, text=s, poly=poly, shp=shp, vis=vis, fill=fill, halo=halo,
                           size=size * transform_scale(M), bold=bold, anchor=anc, px=px, py=py,
                           x=x, y=y, raw_size=size))

def _shape(S, el, M, inh2, meta, fill_here):
    tag = meta['elem']
    stroke = (_attr(el, 'stroke') or 'none').lower()
    sw = _float(_attr(el, 'stroke-width') or 1, 1.0) * transform_scale(M)
    try:
        so = float(_attr(el, 'stroke-opacity') or 1)
    except ValueError:
        so = 1.0
    op = float(inh2.get('opacity') or 1)
    vis_stroke = stroke not in NO_STROKE and stroke not in HALO_STROKES and sw > 0 and so > 0 and op > 0
    fill = (fill_here if fill_here is not None else '#000').lower()
    dash = _attr(el, 'stroke-dasharray') or ''
    pts, closed, circle = None, False, None
    if tag == 'line':
        pts = [(_float(el.get('x1')), _float(el.get('y1'))), (_float(el.get('x2')), _float(el.get('y2')))]
        fill = 'none'
    elif tag in ('polyline', 'polygon'):
        pts = _parse_points(el.get('points') or '')
        closed = tag == 'polygon'
        if tag == 'polyline' and el.get('fill') is None and not _attr(el, 'fill'):
            fill = 'none'
    elif tag == 'rect':
        x, y = _float(el.get('x')), _float(el.get('y'))
        w, h = _float(el.get('width')), _float(el.get('height'))
        if w > 0 and h > 0:
            pts = [(x, y), (x + w, y), (x + w, y + h), (x, y + h)]
            closed = True
    elif tag in ('circle', 'ellipse'):
        cx, cy = _float(el.get('cx')), _float(el.get('cy'))
        rx = ry = _float(el.get('r')) if tag == 'circle' else None
        if tag == 'ellipse':
            rx, ry = _float(el.get('rx')), _float(el.get('ry'))
        if rx and ry and rx > 0 and ry > 0:
            n = 32
            pts = [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]
            closed = True
            circle = (_apply(M, cx, cy), rx * transform_scale(M))
    elif tag == 'path':
        segs = _path_segments(el.get('d') or '')
        if segs:
            # split into subpaths on discontinuities
            subs, cur = [], [(segs[0][0], segs[0][1])]
            for s in segs:
                if abs(s[0] - cur[-1][0]) > 1e-6 or abs(s[1] - cur[-1][1]) > 1e-6:
                    subs.append(cur); cur = [(s[0], s[1])]
                cur.append((s[2], s[3]))
            subs.append(cur)
            d = (el.get('d') or '').strip()
            for sp in subs:
                cl = bool(re.search(r'[zZ]\s*$', d)) or (len(sp) > 2 and math.hypot(sp[0][0] - sp[-1][0], sp[0][1] - sp[-1][1]) < 0.5)
                _emit(S, meta, [_apply(M, *p) for p in sp], cl, vis_stroke, sw, stroke, dash, fill, el, inh2, None)
        return
    if pts:
        _emit(S, meta, [_apply(M, *p) for p in pts], closed, vis_stroke, sw, stroke, dash, fill, el, inh2, circle)

def _emit(S, meta, pp, closed, vis_stroke, sw, stroke, dash, fill, el, inh2, circle):
    cg = meta['clip']
    if vis_stroke and len(pp) >= 2:
        ring = pp + [pp[0]] if closed else pp
        ls = LineString(ring)
        if ls.length > 0:
            g = ls if cg is None else ls.intersection(cg)
            visible = (not g.is_empty) and g.length > 0
            S.strokes.append(dict(meta, pts=pp, closed=closed, sw=sw, color=stroke, dash=dash,
                                     full=ls, geom=g if visible else None, visible=visible,
                                     ink=g.buffer(max(sw, 0.3) / 2.0, cap_style='flat') if visible else None,
                                     circle=circle))
    if closed and len(pp) >= 3:
        try:
            p = Polygon(pp).buffer(0)
        except Exception:
            return
        if p.is_empty:
            return
        if cg is not None:
            p = p.intersection(cg)
            if p.is_empty:
                return
        try:
            fo = float(_attr(el, 'fill-opacity') or 1)
        except ValueError:
            fo = 1.0
        opaque = fill not in NO_STROKE and fo * float(inh2.get('opacity') or 1) >= 0.5
        rec = dict(meta, poly=p, color=fill, dark=color_dark(fill) and opaque, opaque=opaque,
                   circle=circle, outline=pp)
        S.shapes.append(rec)
        if opaque:
            S.fills.append(rec)



# ----------------------------------------------------------------------
# Derived views (computed lazily; pure functions of the parsed records)
# ----------------------------------------------------------------------


def _flag_geom(pts):
    """(tip, port, direction) of a pentagon flag polygon (5 page points)."""
    n = len(pts)
    def ang(i):
        a, b, c = pts[i - 1], pts[i], pts[(i + 1) % n]
        v1 = (a[0] - b[0], a[1] - b[1]); v2 = (c[0] - b[0], c[1] - b[1])
        l1 = math.hypot(*v1) or 1; l2 = math.hypot(*v2) or 1
        return (v1[0] * v2[0] + v1[1] * v2[1]) / (l1 * l2)
    # tip = the most acute vertex (largest cosine)
    ti = max(range(n), key=lambda i: (ang(i), -i))
    tip = pts[ti]
    far = sorted(range(n), key=lambda i: (-math.hypot(pts[i][0] - tip[0], pts[i][1] - tip[1]), i))[:2]
    a, b = pts[far[0]], pts[far[1]]
    port = ((a[0] + b[0]) / 2.0, (a[1] + b[1]) / 2.0)
    dx, dy = tip[0] - port[0], tip[1] - port[1]
    L = math.hypot(dx, dy) or 1.0
    return tip, port, (dx / L, dy / L)


def flags(S, caption_r=60.0):
    if getattr(S, '_flags_cache', None) is not None:
        return S._flags_cache
    out = []
    for sh in S.shapes:
        if sh['role'] != 'offsheet-flag' and sh['kind'] != 'offsheet-flag':
            continue
        pts = sh['outline']
        if len(pts) < 5:
            continue
        tip, port, d = _flag_geom(pts)
        body = Polygon(pts)
        letter = None
        for t in S.texts:
            if t['role'] == 'offsheet-letter' and t['text'] == sh['tag'] and body.buffer(2).contains(_Pt(t['shp'].centroid)):
                letter = t; break
        if letter is None:
            for t in S.texts:
                if t['role'] == 'offsheet-letter' and body.contains(t['shp'].centroid):
                    letter = t; break
        caps = []
        if caption_r:
            want = sh['data'].get('flag')
            for t in S.texts:
                if t['role'] != 'offsheet-caption':
                    continue
                if want is not None:
                    if t['data'].get('flag') == want:
                        caps.append(t)
                elif t['shp'].distance(body) <= 12.0 and t['clip'] is sh['clip'] or (t['shp'].distance(body) <= 12.0):
                    caps.append(t)
        out.append({'letter': sh['tag'], 'poly': body, 'outline': pts, 'tip': tip, 'port': port, 'dir': d,
                    'line': sh['data'].get('line', ''), 'edge': sh['data'].get('edge', ''),
                    'mate': sh['data'].get('mate', ''), 'end': sh['data'].get('end', ''),
                    'order': sh['order'], 'clip': sh['clip'], 'view': sh['view'],
                    # the view the flag port sits in, and its clip (also for flags drawn
                    # outside the view groups, whose own clip/view are None/"")
                    'port_view': view_near(S, port), 'port_view_clip': S.views.get(view_near(S, port)),
                    'letter_text': letter, 'captions': caps, 'shape': sh})
    S._flags_cache = out
    return out


def symbols(S):
    """data-tag -> {'outline': union Polygon of its closed shapes, 'parts': [records], 'order': min z}."""
    if getattr(S, '_sym_cache', None) is not None:
        return S._sym_cache
    acc = {}
    for rec in S.shapes:
        t = rec['tag']
        if not t or rec['role'] == 'offsheet-flag':
            continue
        acc.setdefault(t, []).append(rec)
    out = {}
    for t in sorted(acc):
        polys = [r['poly'] for r in acc[t] if not r['poly'].is_empty]
        if not polys:
            continue
        out[t] = {'outline': unary_union(polys), 'parts': acc[t], 'order': min(r['order'] for r in acc[t])}
    S._sym_cache = out
    return out


def index(S, which):
    """STRtree over one record list ('texts' uses shp, 'strokes' ink, 'fills' poly). Returns (tree, recs)."""
    cache = S.__dict__.setdefault('_idx_cache', {})
    if which in cache:
        return cache[which]
    if which == 'texts':
        recs = [t for t in S.texts if t['vis'] is not None and not t['vis'].is_empty]
        geoms = [t['vis'] for t in recs]
    elif which == 'strokes':
        recs = [s for s in S.strokes if s.get('visible')]
        geoms = [s['ink'] for s in recs]
    elif which == 'fills':
        recs = list(S.fills); geoms = [f['poly'] for f in recs]
    elif which == 'shapes':
        recs = list(S.shapes); geoms = [f['poly'] for f in recs]
    else:
        raise KeyError(which)
    cache[which] = (_STR(geoms) if geoms else None, recs)
    return cache[which]


def near(S, which, geom, dist=0.0):
    """Records of `which` whose geometry lies within `dist` of `geom` (document order)."""
    tree, recs = index(S, which)
    if tree is None:
        return []
    g = geom.buffer(dist) if dist > 0 else geom
    key = {'texts': 'vis', 'strokes': 'ink', 'fills': 'poly', 'shapes': 'poly'}[which]
    hits = [recs[i] for i in tree.query(g)]
    hits = [r for r in hits if r[key].distance(geom) <= dist]
    return sorted(hits, key=lambda r: r['order'])


def view_at(S, pt):
    p = _Pt(pt)
    for name in sorted(S.views):
        if S.views[name].buffer(0.01).contains(p):
            return name
    return ''


def view_near(S, pt, r=40.0):
    """View holding pt, else the nearest view within r pt (flags sit on clip edges), else ""."""
    v = view_at(S, pt)
    if v:
        return v
    p = _Pt(pt)
    c = sorted((g.distance(p), n) for n, g in S.views.items())
    return c[0][1] if c and c[0][0] <= r else ''


