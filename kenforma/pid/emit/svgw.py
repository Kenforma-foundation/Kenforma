# SPDX-License-Identifier: AGPL-3.0-only
"""Drawing primitives and a deterministic SVG writer.

Every primitive carries its ``data-role`` and its other P0 attributes, so a
drawing is a flat list of primitives that can be rendered at any scale and
offset (detail sheets at 1:1, the overview scaled). Numbers are written with
at most two decimals; attribute order is fixed.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from xml.sax.saxutils import escape, quoteattr

from kenforma.pid.emit import p0

Attrs = tuple[tuple[str, str], ...]
BLACK = '#000000'


def fmt(value: float) -> str:
    text = f'{value:.2f}'.rstrip('0').rstrip('.')
    return '0' if text in ('-0', '') else text


def attrs_of(**kw: str) -> Attrs:
    """``attrs_of(tag='V-1101')`` -> ``(('data-tag', 'V-1101'),)``; keyword order kept."""
    return tuple((f'data-{k.replace("_", "-")}', str(v)) for k, v in kw.items() if v is not None)


@dataclass(frozen=True)
class Poly:
    points: tuple[tuple[float, float], ...]
    role: str
    attrs: Attrs = ()
    width: float = 1.0
    dash: str = ''
    closed: bool = False
    fill: str = 'none'
    color: str = BLACK

    def bbox(self) -> tuple[float, float, float, float]:
        xs = [p[0] for p in self.points]
        ys = [p[1] for p in self.points]
        return (min(xs), min(ys), max(xs), max(ys))


@dataclass(frozen=True)
class Circle:
    cx: float
    cy: float
    r: float
    role: str
    attrs: Attrs = ()
    width: float = 1.0
    fill: str = 'none'
    color: str = BLACK

    def bbox(self) -> tuple[float, float, float, float]:
        return (self.cx - self.r, self.cy - self.r, self.cx + self.r, self.cy + self.r)


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float
    role: str
    attrs: Attrs = ()
    width: float = 1.0
    rx: float = 0.0
    fill: str = 'none'
    color: str = BLACK

    def bbox(self) -> tuple[float, float, float, float]:
        return (self.x, self.y, self.x + self.w, self.y + self.h)


@dataclass(frozen=True)
class Arc:
    """Half-circle hop from (x0, y0) to (x1, y1)."""

    x0: float
    y0: float
    x1: float
    y1: float
    r: float
    sweep: int
    role: str
    attrs: Attrs = ()
    width: float = 1.0
    color: str = BLACK

    def bbox(self) -> tuple[float, float, float, float]:
        cx = (self.x0 + self.x1) / 2.0
        cy = (self.y0 + self.y1) / 2.0
        return (cx - self.r, cy - self.r, cx + self.r, cy + self.r)


@dataclass(frozen=True)
class Text:
    x: float
    y: float
    text: str
    size: float
    role: str
    attrs: Attrs = ()
    anchor: str = 'start'
    bold: bool = False

    def bbox(self) -> tuple[float, float, float, float]:
        from kenforma.pid.emit.metrics import text_box

        return text_box(self.text, self.x, self.y, self.size, self.anchor, self.bold)


@dataclass(frozen=True)
class Group:
    children: tuple
    attrs: Attrs = ()
    role: str = ''

    def bbox(self) -> tuple[float, float, float, float]:
        boxes = [c.bbox() for c in self.children]
        return (min(b[0] for b in boxes), min(b[1] for b in boxes),
                max(b[2] for b in boxes), max(b[3] for b in boxes))


@dataclass
class Transform:
    scale: float = 1.0
    dx: float = 0.0
    dy: float = 0.0

    def x(self, v: float) -> str:
        return fmt(v * self.scale + self.dx)

    def y(self, v: float) -> str:
        return fmt(v * self.scale + self.dy)

    def d(self, v: float) -> str:
        return fmt(v * self.scale)


@dataclass
class Writer:
    font_family: str = 'DejaVu Sans'
    lines: list[str] = field(default_factory=list)

    def _head(self, elem: str, role: str, attrs: Attrs) -> str:
        parts = [f'<{elem}']
        if role:
            parts.append(f' {p0.ATTR_ROLE}={quoteattr(role)}')
        parts.extend(f' {k}={quoteattr(v)}' for k, v in attrs)
        return ''.join(parts)

    def write(self, item, tr: Transform, indent: str = '') -> None:
        out = self.lines
        if isinstance(item, Group):
            out.append(indent + self._head('g', item.role, item.attrs) + '>')
            for child in item.children:
                self.write(child, tr, indent + ' ')
            out.append(indent + '</g>')
            return
        if isinstance(item, Text):
            weight = ' font-weight="bold"' if item.bold else ''
            out.append(
                indent + self._head('text', item.role, item.attrs)
                + f' x="{tr.x(item.x)}" y="{tr.y(item.y)}" font-family={quoteattr(self.font_family)}'
                + f' font-size="{tr.d(item.size)}"{weight} text-anchor="{item.anchor}" fill="{BLACK}">'
                + escape(item.text) + '</text>'
            )
            return
        stroke = f' fill="{getattr(item, "fill", "none")}" stroke="{item.color}" stroke-width="{tr.d(item.width)}"'
        if isinstance(item, Poly):
            elem = 'polygon' if item.closed else 'polyline'
            pts = ' '.join(f'{tr.x(x)},{tr.y(y)}' for x, y in item.points)
            dash = ''
            if item.dash:
                dash = ' stroke-dasharray="' + ' '.join(tr.d(float(v)) for v in item.dash.split()) + '"'
            out.append(indent + self._head(elem, item.role, item.attrs) + f' points="{pts}"{stroke}{dash}/>')
        elif isinstance(item, Circle):
            out.append(
                indent + self._head('circle', item.role, item.attrs)
                + f' cx="{tr.x(item.cx)}" cy="{tr.y(item.cy)}" r="{tr.d(item.r)}"{stroke}/>'
            )
        elif isinstance(item, Rect):
            rx = f' rx="{tr.d(item.rx)}"' if item.rx else ''
            out.append(
                indent + self._head('rect', item.role, item.attrs)
                + f' x="{tr.x(item.x)}" y="{tr.y(item.y)}" width="{tr.d(item.w)}" height="{tr.d(item.h)}"{rx}{stroke}/>'
            )
        elif isinstance(item, Arc):
            r = tr.d(item.r)
            d = f'M {tr.x(item.x0)} {tr.y(item.y0)} A {r} {r} 0 0 {item.sweep} {tr.x(item.x1)} {tr.y(item.y1)}'
            out.append(
                indent + self._head('path', item.role, item.attrs)
                + f' d="{d}" fill="none" stroke="{item.color}" stroke-width="{tr.d(item.width)}"/>'
            )
        else:  # pragma: no cover - programming error
            raise TypeError(type(item))


def document(width: float, height: float, body: list[str], defs: list[str] | None = None, title: str = '') -> str:
    """Wrap rendered lines in an SVG root whose user unit is 1 pt."""
    head = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(width)}pt" height="{fmt(height)}pt"'
        f' viewBox="0 0 {fmt(width)} {fmt(height)}">',
    ]
    if title:
        head.append(f'<title>{escape(title)}</title>')
    if defs:
        head.append('<defs>')
        head.extend(defs)
        head.append('</defs>')
    return '\n'.join(head + body + ['</svg>']) + '\n'


def seg_hits_box(a: tuple[float, float], b: tuple[float, float], box: tuple[float, float, float, float]) -> bool:
    """True if the axis-aligned segment ``a``-``b`` touches ``box``."""
    x0, y0, x1, y1 = box
    sx0, sx1 = sorted((a[0], b[0]))
    sy0, sy1 = sorted((a[1], b[1]))
    return sx1 >= x0 and sx0 <= x1 and sy1 >= y0 and sy0 <= y1


def boxes_touch(a, b, pad: float = 0.0) -> bool:
    return a[0] - pad < b[2] and b[0] - pad < a[2] and a[1] - pad < b[3] and b[1] - pad < a[3]


def inflate(box, pad: float):
    return (box[0] - pad, box[1] - pad, box[2] + pad, box[3] + pad)


def union_box(boxes):
    boxes = list(boxes)
    return (min(b[0] for b in boxes), min(b[1] for b in boxes), max(b[2] for b in boxes), max(b[3] for b in boxes))


def dist(a, b) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1])
