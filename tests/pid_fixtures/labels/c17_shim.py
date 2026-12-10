# SPDX-License-Identifier: AGPL-3.0-only
"""Test stand-in for ``kenforma.pid.layoutopt.gates.c17_count`` (same signature and return shape).

C17 here: a text box (0.55 em per character, 0.75 em above and 0.25 em below
the baseline, shrunk by 0.25 pt) that crosses a stroke, an outline or another
text box. A leader does not count against its own label, and nothing inside
the title-block group counts. Transforms are not supported; the label
fixtures do not use them. Tests inject it with monkeypatch.
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from shapely.geometry import LineString, Polygon, box

_NUM = re.compile(r'[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?')


def _local(tag: str) -> str:
    return tag.rsplit('}', 1)[-1]


def _f(el, k, d=0.0):
    v = el.get(k)
    return float(_NUM.search(v).group(0)) if v and _NUM.search(v) else d


def _strokes(el):
    name = _local(el.tag)
    if name == 'line':
        a, b = (_f(el, 'x1'), _f(el, 'y1')), (_f(el, 'x2'), _f(el, 'y2'))
        return LineString([a, b]) if a != b else None
    if name in ('polyline', 'polygon'):
        v = [float(t) for t in _NUM.findall(el.get('points') or '')]
        pts = list(zip(v[0::2], v[1::2]))
        if name == 'polygon' and len(pts) >= 3:
            return Polygon(pts).exterior
        return LineString(pts) if len(pts) >= 2 else None
    if name == 'rect':
        return box(_f(el, 'x'), _f(el, 'y'), _f(el, 'x') + _f(el, 'width'), _f(el, 'y') + _f(el, 'height')).exterior
    if name == 'circle':
        from shapely.geometry import Point

        return Point(_f(el, 'cx'), _f(el, 'cy')).buffer(_f(el, 'r'), 16).exterior
    if name == 'path':
        v = [float(t) for t in _NUM.findall(el.get('d') or '')]
        pts = list(zip(v[0::2], v[1::2]))
        return LineString(pts) if len(pts) >= 2 else None
    return None


def c17_count(svg: str, sheet_id: str = '') -> tuple[int | None, dict[str, Any]]:
    try:
        root = ET.fromstring(svg)
    except ET.ParseError:
        return None, {'pairs': [], 'by': {}}
    texts, others = [], []

    def walk(el, in_tb):
        role = el.get('data-role') or ''
        in_tb = in_tb or role == 'title-block'
        name = _local(el.tag)
        if name in ('defs', 'clipPath'):
            return
        if not in_tb:
            if name == 'text':
                if (el.get('stroke') or 'none') != 'none':
                    return  # halo copy
                txt = ''.join(el.itertext()).strip()
                size = _f(el, 'font-size', 8.0)
                x, y = _f(el, 'x'), _f(el, 'y')
                w = 0.55 * size * len(txt)
                anchor = el.get('text-anchor') or 'start'
                x0 = x - (w / 2 if anchor == 'middle' else w if anchor == 'end' else 0.0)
                g = box(x0, y - 0.75 * size, x0 + w, y + 0.25 * size).buffer(-0.25, join_style=2)
                texts.append((txt, el.get('data-owner') or el.get('data-tag') or '', g))
                return
            g = _strokes(el)
            if g is not None and role not in ('', 'title-block'):
                others.append((role, el.get('data-owner') or '', g))
        for ch in el:
            walk(ch, in_tb)

    walk(root, False)
    pairs = []
    for i, (txt, owner, g) in enumerate(texts):
        for role, o_owner, s in others:
            if role in ('leader', 'label-leader') and o_owner and o_owner == owner:
                continue
            if g.intersects(s):
                pairs.append({'a': txt, 'b': role, 'bbox': list(g.intersection(s).envelope.bounds)})
        for txt2, _, g2 in texts[i + 1:]:
            if g.intersects(g2):
                pairs.append({'a': txt, 'b': txt2, 'bbox': list(g.intersection(g2).envelope.bounds)})
    by: dict[str, int] = {}
    for p in pairs:
        k = 'text' if p['b'] not in ('pipe', 'impulse', 'signal', 'symbol', 'box', 'leader', 'label-leader',
                                     'hop', 'rule', 'offsheet-flag') else p['b']
        by[k] = by.get(k, 0) + 1
    return len(pairs), {'pairs': pairs, 'by': dict(sorted(by.items()))}
