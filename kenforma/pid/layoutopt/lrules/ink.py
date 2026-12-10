# SPDX-License-Identifier: AGPL-3.0-only
"""Exact glyph-ink geometry of text records (bundled DejaVu outlines via fontTools), page pt.

``ink_geom(T)`` is the union of the flattened glyph outlines of T's string, laid
out with the same advances and anchor rule as ``scene.textmetrics.ink_box`` and
mapped by T's CTM. L1 (clearance) and L5 (straddle) use it, so a touch means
real ink, not the font-box ascent and descent. Deterministic and cached.
"""

from __future__ import annotations

from functools import lru_cache

from fontTools.pens.basePen import BasePen
from shapely import affinity
from shapely.geometry import Polygon
from shapely.ops import unary_union

_SEG = 6  # points per quadratic/cubic piece


class _FlatPen(BasePen):
    def __init__(self, gs):
        super().__init__(gs)
        self.contours, self.cur = [], []

    def _moveTo(self, p):
        self.cur = [p]

    def _lineTo(self, p):
        self.cur.append(p)

    def _curveToOne(self, p1, p2, p3):
        p0 = self.cur[-1]
        for i in range(1, _SEG + 1):
            t = i / _SEG; u = 1 - t
            self.cur.append((u ** 3 * p0[0] + 3 * u * u * t * p1[0] + 3 * u * t * t * p2[0] + t ** 3 * p3[0],
                             u ** 3 * p0[1] + 3 * u * u * t * p1[1] + 3 * u * t * t * p2[1] + t ** 3 * p3[1]))

    def _qCurveToOne(self, p1, p2):
        p0 = self.cur[-1]
        for i in range(1, _SEG + 1):
            t = i / _SEG; u = 1 - t
            self.cur.append((u * u * p0[0] + 2 * u * t * p1[0] + t * t * p2[0],
                             u * u * p0[1] + 2 * u * t * p1[1] + t * t * p2[1]))

    def _closePath(self):
        if len(self.cur) >= 3:
            self.contours.append(self.cur)
        self.cur = []

    _endPath = _closePath


@lru_cache(maxsize=None)
def _font(bold):
    from fontTools.ttLib import TTFont
    from kenforma.pid.layoutopt.scene.textmetrics import _font_path

    f = TTFont(str(_font_path(bold)))
    return f, f.getGlyphSet(), f.getBestCmap(), f['hmtx'], f['head'].unitsPerEm


@lru_cache(maxsize=None)
def _glyph(ch, bold):
    """(advance, Polygon|None) in font units, y up."""
    f, gs, cmap, hmtx, _u = _font(bold)
    name = cmap.get(ord(ch), '.notdef')
    adv = hmtx[name][0]
    pen = _FlatPen(gs)
    gs[name].draw(pen)
    geom = None
    for c in pen.contours:
        p = Polygon(c).buffer(0)
        if p.is_empty:
            continue
        geom = p if geom is None else geom.symmetric_difference(p)   # even-odd = nonzero for sane fonts
    return adv, geom


@lru_cache(maxsize=None)
def _string(s, bold):
    """Union of glyph outlines for s at 1 unit = 1 font unit, origin at the start-anchor baseline, y DOWN."""
    x, parts = 0, []
    for ch in s:
        adv, g = _glyph(ch, bold)
        if g is not None:
            parts.append(affinity.translate(g, xoff=x))
        x += adv
    geom = unary_union(parts) if parts else None
    if geom is not None:
        geom = affinity.scale(geom, xfact=1, yfact=-1, origin=(0, 0))
    return x, geom


def ink_geom(T):
    s = T['text'] or ''
    adv, g = _string(s, bool(T['bold']))
    if g is None:
        return Polygon()
    units = _font(bool(T['bold']))[4]
    k = float(T['raw_size']) / units
    ox = float(T['x'])
    if T['anchor'] == 'middle':
        ox -= adv * k / 2.0
    elif T['anchor'] in ('end', 'right'):
        ox -= adv * k
    g = affinity.affine_transform(g, [k, 0, 0, k, ox, float(T['y'])])
    a, b, c, d, e, f = T['M']
    return affinity.affine_transform(g, [a, c, b, d, e, f])


def ink_vis(T):
    """Ink clipped to the text's clip (what is printed)."""
    g = T.get('_ink')
    if g is None:
        g = ink_geom(T)
        T['_ink'] = g
    v = T.get('_inkvis')
    if v is None:
        v = g if T['clip'] is None else g.intersection(T['clip'])
        T['_inkvis'] = v
    return v
