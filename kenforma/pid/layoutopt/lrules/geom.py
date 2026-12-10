# SPDX-License-Identifier: AGPL-3.0-only
"""Rule-ready geometry of one sheet SVG, built on the scene.

Every rule reads a ``SheetGeom``, never the raw SVG. The frame, the title block
and the keep-outs come from the run ``Context`` (page pt, y down); without a
context the ANSI D defaults of ``kenforma.pid.layoutopt.context`` apply.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from shapely.geometry import box as sbox
from shapely.ops import unary_union

from kenforma.pid.layoutopt.context import FRAME_D, PAGE_D, TITLE_BLOCK_D
from kenforma.pid.layoutopt.lrules.hit import Hit
from kenforma.pid.layoutopt.scene import Scene

LEADER_ROLES = {'label-leader', 'leader'}
BORDER_TEXT_MAX = 3  # zone letters / numbers between the border and the frame


def shp_box(b) -> Any:
    """shapely box of a ``sheetset.Box`` (x, y, w, h)."""
    return sbox(b.x, b.y, b.x + b.w, b.y + b.h)


def hit(rule, sheet, kind, bounds, label, dist=None, why='', other='') -> Hit:
    """A ``Hit`` with the bbox rounded to 0.1 pt and the label / other trimmed."""
    b = tuple(round(float(v), 1) for v in bounds)
    return Hit(rule=rule, sheet=sheet, kind=kind, bbox=b, label=str(label)[:80],
               dist=None if dist is None else round(float(dist), 2), why=why, other=str(other or '')[:60])


class SheetGeom:
    """Derived geometry for one sheet: visible texts, strokes, fills, views, flags."""

    def __init__(self, svg: str, sheet: str, ctx=None, path: Path | None = None) -> None:
        self.path = path
        self.sheet = sheet
        self.svg = svg
        self.ctx = ctx
        self.sc = Scene(svg, sheet)
        if ctx is not None:
            self.process = ctx.is_process(sheet)
            page, frame, tblock, keep = ctx.page, ctx.frame, ctx.title_block, ctx.keepouts
        else:
            self.process = True
            page, frame, tblock, keep = PAGE_D, FRAME_D, TITLE_BLOCK_D, (TITLE_BLOCK_D,)
        self.page_w, self.page_h = self.sc.page_w, self.sc.page_h
        self.page_box = shp_box(page)
        self.frame = shp_box(frame)
        self.title_block = shp_box(tblock) if tblock is not None else None
        self.keepouts = [shp_box(k) for k in keep]
        self.view_M = dict(self.sc.view_M)
        sc = self.sc
        self.texts = []
        for t in sc.texts:
            if t['halo']:
                continue
            vis = t['vis']
            t['visible'] = (vis is not None) and (not vis.is_empty) and vis.area > 0.05
            t['in_tb'] = bool(t.get('tb')) or self.in_keepout(t['px'], t['py'])
            t['border'] = self._is_border_text(t)
            self.texts.append(t)
        self.vtexts = [t for t in self.texts if t['visible'] and not t['border']]
        self.strokes = [s for s in sc.strokes if s['visible']]
        for s in self.strokes:
            s['border'] = self._is_border_stroke(s)
        self.fills = sc.fills
        self.shapes = sc.shapes
        self.views = dict(sc.views)
        self.view_union = unary_union(list(self.views.values())) if self.views else None
        self.flags = self._flags()

    @classmethod
    def from_path(cls, path: Path, sheet: str, ctx=None) -> SheetGeom:
        path = Path(path)
        return cls(path.read_text(encoding='utf-8'), sheet, ctx, path)

    # ------------------------------------------------------------------ helpers
    def in_keepout(self, x: float, y: float) -> bool:
        """Point inside the title block or any keep-out from the context."""
        from shapely.geometry import Point

        p = Point(x, y)
        return any(k.buffer(0.01).contains(p) for k in self.keepouts)

    def _is_border_text(self, t) -> bool:
        """Zone letters and numbers between the page edge and the frame."""
        if (t['role'] or '').startswith('offsheet'):
            return False
        x0, y0, x1, y1 = self.frame.bounds
        outside = t['px'] < x0 or t['px'] > x1 or t['py'] < y0 or t['py'] > y1
        return outside and len(t['text'].strip()) <= BORDER_TEXT_MAX

    def _is_border_stroke(self, s) -> bool:
        """The frame rectangles and the zone ticks outside the frame."""
        if s['clip'] is not None:
            return False
        if s.get('tb'):
            return True
        b = s['full'].bounds
        if s['closed'] and (b[2] - b[0]) > 0.8 * self.page_w:
            return True
        x0, y0, x1, y1 = self.frame.bounds
        outside = b[2] <= x0 + 0.5 or b[0] >= x1 - 0.5 or b[3] <= y0 + 0.5 or b[1] >= y1 - 0.5
        return outside and max(b[2] - b[0], b[3] - b[1]) <= 40

    def _flags(self):
        out = []
        for f in self.sc.flags:
            poly = f['poly']
            vis = f['shape']['poly']
            visible = (not vis.is_empty) and vis.area > 0.5 * poly.area
            out.append(dict(f, visible=visible))
        return out

    def visible_flags(self):
        return [f for f in self.flags if f['visible']]

    def content_area(self):
        """Union of the views inside the frame (process sheets); the frame otherwise."""
        fr = self.frame
        return fr if self.view_union is None else self.view_union.intersection(fr)


def bbox_of(g):
    b = g.bounds
    return [round(b[0], 1), round(b[1], 1), round(b[2], 1), round(b[3], 1)]
