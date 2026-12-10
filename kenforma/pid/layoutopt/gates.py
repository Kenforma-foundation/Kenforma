# SPDX-License-Identifier: AGPL-3.0-only
"""Per-sheet gates: C17 (text crossing), C24 (z-order cover) and the L-rule counts. Owner: KP-3.

Both gates read the sheet through ``layoutopt.scene.Scene``, so geometry is page pt after the
full transform stack, clipped to each element's view, with DejaVu Sans ink boxes (cap height
0.72 x size above the baseline to 0.16 x size below). The title block (any element inside a
``data-role="title-block"`` group) and the sheet frame are exempt from both gates.

C17 kinds (each finding is one pair, counted once):
  dup         the same string twice at the same origin (0.1 pt)
  text-text   two text ink boxes overlap by more than TOL
  text-line   a visible open stroke crosses a text ink box (inset by INSET)
  text-box    a closed outline (box, polygon symbol, flag) crosses a text ink box
  text-circle a circle or ellipse outline (instrument bubble, pump) crosses a text ink box
Exemptions, read from the P0 attributes rather than guessed from geometry:
  * a text's own leader (data-owner equal to the text's owner or tag, or an end within 3 pt);
  * the outline of the container the text sits in (>= 60 % of its box inside a small closed
    shape: bubble, flag, hexagon) - padding there is L8's;
  * a symbol's own parts against its own tag-part text (same data-tag / data-owner);
  * stroke ink hidden by an opaque fill painted after the stroke (a flag body or a label
    backing over its line);
  * zero-area halo copies.
C24 kinds (one finding per text or element):
  clip-text    text ink partly inside, partly outside its view clip
  clip-symbol  a small closed shape partly clipped by its view
  clip-leader  a leader with one end cut off by the view clip
  text-stroke  a visible stroke crosses the text ink
  text-fill    an opaque fill painted over the text, or dark text on a dark fill under it
  cover        a symbol or junction dot painted over by a later opaque shape of another item
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kenforma.pid.layoutopt.context import Context

TOL = 0.4            # pt; text-text overlap depth below this is a kiss, not a hit
INSET = 0.4          # pt; a stroke must reach this far into the ink box
ATTACH = 3.0         # pt; a leader end this close to a text is that text's leader
INSIDE_FRAC = 0.6    # share of a text box inside a small closed shape: the text is in it
CONTAINER_MAX = 2500.0
C24_INSET = 0.5
CLIP_TOL = 1.0
LEADER_ROLES = {'leader', 'label-leader'}
SYMBOL_ROLES = {'symbol', 'junction'}


@dataclass
class GateResult:
    sheet: str
    c17: int | None  # None = the sheet could not be inspected
    c24: int
    rules: dict[str, int]  # 'L1'..'L9' -> hit count
    hits: list[dict[str, Any]] = field(default_factory=list)

    @property
    def clean(self) -> bool:
        return self.c17 == 0 and self.c24 == 0 and not any(self.rules.values())


@dataclass
class Finding:
    """Minimal gate finding (sheet, check id, message), for callers that report findings."""

    sheet: str
    check: str
    message: str
    key: str = ''


def list_svg_sheets(sheets_dir: Path, stem: str = '') -> list[tuple[str, Path]]:
    """(sheet id, path) of every ``{stem}_sheet{id}.svg`` in a folder, sorted by id."""
    out = []
    for p in sorted(Path(sheets_dir).glob(f'{stem}*_sheet*.svg')):
        out.append((p.stem.rsplit('_sheet', 1)[1], p))
    return sorted(out)


def _scene(svg: str, sheet_id: str):
    from kenforma.pid.layoutopt.scene import Scene

    return Scene(svg, sheet_id)


def _r(b) -> list[float]:
    return [round(float(v), 1) for v in b]


def _frame_stroke(s, page_w: float) -> bool:
    """The sheet frame and border rectangles (unclipped closed strokes spanning the page)."""
    if s['clip'] is not None:
        return False
    b = s['full'].bounds
    return s['closed'] and (b[2] - b[0]) > 0.8 * page_w


def _texts(sc):
    """Drawn (non-halo) texts outside the title block with a visible ink box."""
    out = []
    for t in sc.texts:
        if t['halo'] or t.get('tb'):
            continue
        v = t['vis']
        if v is None or v.is_empty or v.area <= 0.05:
            continue
        out.append(t)
    return out


def _keys(rec) -> set[str]:
    return {k for k in (rec.get('tag'), rec.get('owner')) if k}


def _containers(sc):
    """Small stroked closed shapes that can hold text: (order, polygon, record)."""
    stroked = {s['order'] for s in sc.strokes}
    out = []
    for sh in sc.shapes:
        if sh['order'] not in stroked or sh['role'] in ('box', 'title-block', 'notes-box') or sh.get('tb'):
            continue
        p = sh['poly']
        if p.is_empty or p.area > CONTAINER_MAX:
            continue
        out.append(sh)
    return out


def _hidden_by_later_fill(inter, stroke, fills, fill_tree, skip_order):
    """``inter`` minus the opaque fills painted after ``stroke`` (excluding ``skip_order``)."""
    if fill_tree is None:
        return inter
    for j in fill_tree.query(inter):
        f = fills[int(j)]
        if f['order'] > stroke['order'] and f['order'] != skip_order:
            inter = inter.difference(f['poly'])
            if inter.is_empty:
                break
    return inter


def _own_leader(s, t) -> bool:
    if s['role'] not in LEADER_ROLES:
        return False
    if s['owner'] and s['owner'] in _keys(t):
        return True
    from shapely.geometry import Point

    zone = t['shp'].buffer(ATTACH)
    return Point(s['pts'][0]).within(zone) or Point(s['pts'][-1]).within(zone)


def c17_count(svg: str, sheet_id: str = '') -> tuple[int | None, dict[str, Any]]:
    """C17 count and detail for one sheet SVG. The label placer guards on this.

    Returns ``(count, details)``; ``count`` is None when the SVG cannot be parsed, and then
    ``details['error']`` holds the parser message. ``details`` keys:
      pairs   list of {'a', 'b', 'bbox', 'kind', 'a_order', 'b_order', 'a_owner', 'b_owner',
              'a_ref', 'b_ref'}: a = the text, b = the other text or element (its text or
              '<elem> <role> <tag>'), bbox = [x0, y0, x1, y1] page pt of the overlap pair,
              *_order = paint order, *_ref = (element name, nth) of the start tag in the SVG
              (the svgedit address), *_owner = data-owner or data-tag; sorted by
              (kind, a_order, b_order)
      by      {kind: count} over dup, text-text, text-line, text-box, text-circle
      n_text  number of drawn texts inspected
    The count is ``len(pairs)``.
    """
    from shapely.strtree import STRtree

    import xml.etree.ElementTree as ET

    try:
        sc = _scene(svg, sheet_id)
    except (ET.ParseError, ValueError) as e:
        return None, {'error': str(e), 'pairs': [], 'by': {}, 'n_text': 0}
    texts = _texts(sc)
    pairs: list[dict[str, Any]] = []

    def ref(rec):
        return (rec['elem'], rec['nth'])

    def add(kind, a, b, bounds, b_label=None):
        pairs.append({
            'a': a['text'][:80], 'b': (b_label if b_label is not None else b.get('text', ''))[:80],
            'bbox': _r(bounds), 'kind': kind, 'a_order': a['order'], 'b_order': b['order'],
            'a_owner': a['owner'] or a['tag'], 'b_owner': b.get('owner') or b.get('tag') or '',
            'a_ref': ref(a), 'b_ref': ref(b),
        })

    seen = {}
    for t in texts:
        k = (round(t['px'], 1), round(t['py'], 1), t['text'])
        if k in seen:
            add('dup', seen[k], t, seen[k]['vis'].union(t['vis']).bounds)
        else:
            seen[k] = t
    ttree = STRtree([t['vis'] for t in texts]) if texts else None
    for i, a in enumerate(texts):
        if ttree is None:
            break
        for j in sorted(int(x) for x in ttree.query(a['vis'])):
            if j <= i:
                continue
            b = texts[j]
            if a['text'] == b['text'] and abs(a['px'] - b['px']) < 0.6 and abs(a['py'] - b['py']) < 0.6:
                continue
            inter = a['vis'].intersection(b['vis'])
            if inter.is_empty:
                continue
            x0, y0, x1, y1 = inter.bounds
            if min(x1 - x0, y1 - y0) > TOL:
                add('text-text', a, b, a['vis'].union(b['vis']).bounds)
    strokes = [s for s in sc.strokes if s['visible'] and not s.get('tb') and not _frame_stroke(s, sc.page_w)
               and s['role'] not in ('hop',)]
    stree = STRtree([s['ink'] for s in strokes]) if strokes else None
    fills = list(sc.fills)
    ftree = STRtree([f['poly'] for f in fills]) if fills else None
    conts = _containers(sc)
    for t in texts:
        if stree is None:
            break
        ink = t['vis'].buffer(-INSET)
        if ink.is_empty:
            continue
        holders = {c['order'] for c in conts
                   if c['poly'].intersection(t['shp']).area >= INSIDE_FRAC * t['shp'].area}
        tk = _keys(t)
        for j in sorted(int(x) for x in stree.query(ink)):
            s = strokes[j]
            if s['order'] == t['order'] or s['order'] in holders:
                continue
            if _own_leader(s, t):
                continue
            if tk and s['role'] in SYMBOL_ROLES and _keys(s) & tk:
                continue
            inter = s['ink'].intersection(ink)
            if inter.is_empty or inter.area < 0.05:
                continue
            inter = _hidden_by_later_fill(inter, s, fills, ftree, t['order'])
            if inter.is_empty or inter.area < 0.05:
                continue
            kind = 'text-circle' if s['circle'] else ('text-box' if s['closed'] else 'text-line')
            add(kind, t, s, t['vis'].union(s['ink'].intersection(t['vis'].buffer(2.0))).bounds,
                f"{s['elem']} {s['role']} {s['tag'] or s['line']}".strip())
            break
    pairs.sort(key=lambda p: (p['kind'], p['a_order'], p['b_order']))
    by = {k: 0 for k in ('dup', 'text-text', 'text-line', 'text-box', 'text-circle')}
    for p in pairs:
        by[p['kind']] += 1
    return len(pairs), {'pairs': pairs, 'by': by, 'n_text': len(texts)}


def c24_inspect(svg: str, sheet_id: str = '') -> list[dict[str, Any]]:
    """C24 findings (text or symbol painted over by a later opaque shape).

    Each finding is {'sheet', 'kind', 'text', 'why', 'x', 'y', 'bbox', 'view', 'order', 'key'}
    (plus 'other_order' / 'other_role' when another element is involved), sorted by key;
    the kinds are listed in the module docstring. An unparsable SVG gives one 'parse' finding.
    """
    import xml.etree.ElementTree as ET

    from shapely.geometry import Point, Polygon
    from shapely.strtree import STRtree

    try:
        sc = _scene(svg, sheet_id)
    except (ET.ParseError, ValueError) as e:
        return [{'sheet': sheet_id, 'kind': 'parse', 'text': '', 'why': str(e), 'x': 0.0, 'y': 0.0,
                 'bbox': [0.0, 0.0, 0.0, 0.0], 'view': '', 'order': 0, 'key': f'{sheet_id}||parse'}]
    hits: list[dict[str, Any]] = []

    def mk(kind, rec, text, why, bounds, other=None):
        d = {'sheet': sheet_id, 'kind': kind, 'text': text[:80], 'why': why,
             'x': round(rec.get('px', (bounds[0] + bounds[2]) / 2), 1),
             'y': round(rec.get('py', (bounds[1] + bounds[3]) / 2), 1),
             'bbox': _r(bounds), 'view': rec['view'], 'order': rec['order'],
             'key': f'{sheet_id}|{text[:80]}|{kind}|{rec["order"]}'}
        if other is not None:
            d['other_order'] = other['order']
            d['other_role'] = other['role']
        hits.append(d)

    texts = _texts(sc)
    for t in texts:
        cg = t['clip']
        if cg is None:
            continue
        out = t['shp'].difference(cg)
        if not out.is_empty:
            x0, y0, x1, y1 = out.bounds
            if (x1 - x0) > CLIP_TOL and (y1 - y0) > CLIP_TOL and out.area > 1.0:
                mk('clip-text', t, t['text'], 'view clip edge', t['shp'].bounds)
    strokes = [s for s in sc.strokes if s['visible'] and not s.get('tb') and not _frame_stroke(s, sc.page_w)]
    stree = STRtree([s['ink'] for s in strokes]) if strokes else None
    fills = list(sc.fills)
    ftree = STRtree([f['poly'] for f in fills]) if fills else None
    from kenforma.pid.layoutopt.scene._impl import color_dark

    for t in texts:
        ink = t['vis'].buffer(-C24_INSET) if t['vis'].area > 0 else t['vis']
        if ink.is_empty:
            continue
        zone = t['shp'].buffer(ATTACH)
        if stree is not None:
            for i in sorted(int(x) for x in stree.query(ink)):
                s = strokes[i]
                if s['order'] == t['order'] or not s['ink'].intersects(ink):
                    continue
                if s['role'] in LEADER_ROLES and (Point(s['pts'][0]).within(zone) or Point(s['pts'][-1]).within(zone)):
                    continue
                inter = s['ink'].intersection(ink)
                if inter.area < 0.25:
                    continue
                inter = _hidden_by_later_fill(inter, s, fills, ftree, t['order'])
                if inter.is_empty or inter.area < 0.25:
                    continue
                mk('text-stroke', t, t['text'], s['elem'] + (':' + s['role'] if s['role'] else ''), t['shp'].bounds, s)
                break
        if ftree is not None:
            for i in sorted(int(x) for x in ftree.query(ink)):
                f = fills[i]
                if f['order'] == t['order'] or f.get('tb'):
                    continue
                inter = f['poly'].intersection(ink)
                if inter.is_empty or inter.area < 0.5:
                    continue
                if f['order'] > t['order']:
                    mk('text-fill', t, t['text'], 'occluded by ' + f['elem'], t['shp'].bounds, f)
                    break
                if color_dark(f['color']) and color_dark(t['fill']):
                    mk('text-fill', t, t['text'], 'dark fill ' + f['color'], t['shp'].bounds, f)
                    break
    for sh in sc.shapes:
        if sh['clip'] is None or sh.get('tb') or sh['role'] in ('box', 'notes-box', 'title-block'):
            continue
        p = Polygon(sh['outline']).buffer(0) if len(sh['outline']) >= 3 else sh['poly']
        minx, miny, maxx, maxy = p.bounds
        if not (6 <= maxx - minx <= 90 and 6 <= maxy - miny <= 90):
            continue
        inside = p.intersection(sh['clip'])
        out = p.difference(sh['clip'])
        if inside.is_empty or inside.area < 2.0 or out.is_empty or out.area < 2.0:
            continue
        ob = out.bounds
        if (ob[2] - ob[0]) <= CLIP_TOL or (ob[3] - ob[1]) <= CLIP_TOL:
            continue
        label = f"{sh['tag'] or ('circle' if sh.get('circle') else sh['elem'])}@{0.5 * (minx + maxx):.0f},{0.5 * (miny + maxy):.0f}"
        mk('clip-symbol', sh, label, 'view clip edge', p.bounds)
    for s in sc.strokes:
        if s['role'] not in LEADER_ROLES or s['clip'] is None:
            continue
        a_in = Point(s['pts'][0]).buffer(CLIP_TOL).intersects(s['clip'])
        b_in = Point(s['pts'][-1]).buffer(CLIP_TOL).intersects(s['clip'])
        if a_in != b_in and s['full'].intersects(s['clip']):
            mk('clip-leader', s, f"{s['owner'] or s['role']}@{s['pts'][0][0]:.0f},{s['pts'][0][1]:.0f}",
               'view clip edge', s['full'].bounds)
    # symbols and junction dots painted over by a later opaque shape of another item
    for sh in sc.shapes:
        if sh['role'] not in SYMBOL_ROLES or sh['poly'].is_empty or sh['poly'].area < 0.5 or ftree is None:
            continue
        mine = _keys(sh)
        covered = None
        for i in sorted(int(x) for x in ftree.query(sh['poly'])):
            f = fills[i]
            if f['order'] <= sh['order'] or f.get('tb') or (mine and _keys(f) & mine):
                continue
            inter = f['poly'].intersection(sh['poly'])
            if not inter.is_empty and inter.area > max(0.5, 0.05 * sh['poly'].area):
                covered = f
                break
        if covered is not None:
            label = f"{sh['tag'] or sh['role']}@{sh['poly'].centroid.x:.0f},{sh['poly'].centroid.y:.0f}"
            mk('cover', sh, label, f"painted over by {covered['elem']} {covered['role']}".strip(), sh['poly'].bounds, covered)
    return sorted(hits, key=lambda h: h['key'])


def text_sizes(svg: str, sheet_id: str = '') -> list[tuple[float, str]]:
    """(page pt size, text) of every drawn text, for the minimum-size check."""
    sc = _scene(svg, sheet_id)
    return [(round(t['size'], 3), t['text']) for t in sc.texts if not t['halo']]


def font_min(svg: str, min_pt: float, sheet_id: str = '') -> list[dict[str, Any]]:
    """Texts drawn smaller than ``min_pt`` page pt (title block included)."""
    return [{'sheet': sheet_id, 'text': s, 'size': z, 'min_pt': min_pt}
            for z, s in text_sizes(svg, sheet_id) if z + 1e-6 < min_pt]


def run_gates(svg_path: Path, sheet_id: str, ctx: Context) -> GateResult:
    """C17, C24 and the L1-L9 hit counts of one sheet SVG. L4 uses the other process sheets
    of ``ctx`` (``ctx.sheet_svg``) for the flag pairs but counts only this sheet's hits."""
    from kenforma.pid.layoutopt.lrules.geom import SheetGeom
    from kenforma.pid.layoutopt.lrules.run import RULES, check_geoms

    svg_path = Path(svg_path)
    svg = svg_path.read_text(encoding='utf-8')
    c17, _det = c17_count(svg, sheet_id)
    if c17 is None:
        return GateResult(sheet=sheet_id, c17=None, c24=0, rules={r: 0 for r in RULES}, hits=[])
    c24 = c24_inspect(svg, sheet_id)
    geom = SheetGeom(svg, sheet_id, ctx, svg_path)
    hits = check_geoms(ctx, {sheet_id: geom}, RULES)
    rules = {r: 0 for r in RULES}
    for h in hits:
        rules[h.rule] = rules.get(h.rule, 0) + 1
    rows = [{'rule': h.rule, 'sheet': h.sheet, 'kind': h.kind, 'bbox': list(h.bbox), 'label': h.label,
             'dist': h.dist, 'why': h.why, 'other': h.other, 'key': h.key} for h in hits]
    return GateResult(sheet=sheet_id, c17=c17, c24=len(c24), rules=rules, hits=rows)


__all__ = ['GateResult', 'Finding', 'c17_count', 'c24_inspect', 'font_min', 'list_svg_sheets', 'run_gates',
           'text_sizes']
