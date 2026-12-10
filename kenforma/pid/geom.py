"""Rendered geometry: Helvetica extents, boxes, and segment hits."""

from __future__ import annotations

from dataclasses import dataclass

CLEARANCE = 4.0
DEFAULT_FONT = 'Helvetica'
DEFAULT_SIZE = 7.5

KIND_FONT = {
    'title': ('Helvetica-Bold', 14.0),
    'subtitle': ('Helvetica', 9.0),
    'banner': ('Helvetica', 9.0),
    'note': ('Helvetica', 8.0),
    'note_header': ('Helvetica-Bold', 8.0),
    'footer': ('Helvetica', 8.0),
    'tag': ('Helvetica', 7.5),
    'size': ('Helvetica', 7.5),
    'line': ('Helvetica', 7.5),
    'diff': ('Helvetica', 8.0),
    'legend': ('Helvetica', 9.0),
}

CENTERED_KINDS = frozenset({'tag', 'size', 'line'})


def font_for(kind: str, font_name: str | None = None, font_size: float | None = None) -> tuple[str, float]:
    default_name, default_size = KIND_FONT.get(kind, (DEFAULT_FONT, DEFAULT_SIZE))
    return font_name or default_name, float(font_size if font_size is not None else default_size)


def string_width(text: str, font: str = DEFAULT_FONT, size: float = DEFAULT_SIZE) -> float:
    try:
        from reportlab.pdfbase.pdfmetrics import stringWidth as sw
        return float(sw(text, font, size))
    except Exception:
        return max(4.0, 0.5 * size * len(text))


def font_ascent_descent(font: str, size: float) -> tuple[float, float]:
    try:
        from reportlab.pdfbase.pdfmetrics import getAscent, getDescent
        return getAscent(font) / 1000.0 * size, getDescent(font) / 1000.0 * size
    except Exception:
        return 0.8 * size, -0.2 * size


def text_height(font: str = DEFAULT_FONT, size: float = DEFAULT_SIZE) -> float:
    ascent, descent = font_ascent_descent(font, size)
    return ascent - descent


def wrap_text(
    text: str,
    max_width: float,
    font: str = DEFAULT_FONT,
    size: float = DEFAULT_SIZE,
) -> list[str]:
    text = (text or '').replace('\n', ' ').strip()
    if not text:
        return ['']
    if string_width(text, font, size) <= max_width:
        return [text]
    words = text.split()
    lines: list[str] = []
    current = ''
    for word in words:
        trial = word if not current else f'{current} {word}'
        if string_width(trial, font, size) <= max_width or not current:
            current = trial
        else:
            lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or ['']


@dataclass(frozen=True)
class Box:
    x: float
    y: float
    w: float
    h: float
    name: str = ''

    @property
    def x2(self) -> float:
        return self.x + self.w

    @property
    def y2(self) -> float:
        return self.y + self.h


def boxes_overlap(a: Box, b: Box, clearance: float = CLEARANCE) -> bool:
    if a.w <= 0 or a.h <= 0 or b.w <= 0 or b.h <= 0:
        return False
    return not (
        a.x2 + clearance <= b.x
        or b.x2 + clearance <= a.x
        or a.y2 + clearance <= b.y
        or b.y2 + clearance <= a.y
    )


def measured_label_box(label) -> Box:
    """Ink box from the real Helvetica (or stated font) extents.

    Centered kinds keep the stored box's center; left-aligned kinds keep
    the stored lower-left and replace width/height with the measured ink.
    """
    font, size = font_for(
        getattr(label, 'kind', 'tag'),
        getattr(label, 'font_name', None),
        getattr(label, 'font_size', None),
    )
    w = string_width(label.text, font, size)
    h = text_height(font, size)
    kind = getattr(label, 'kind', 'tag')
    align = getattr(label, 'align', None)
    centered = (align == 'center') if align else kind in CENTERED_KINDS
    if centered:
        cx = label.x + label.w / 2.0
        cy = label.y + label.h / 2.0
        return Box(cx - w / 2.0, cy - h / 2.0, w, h, name=label.text)
    return Box(label.x, label.y, w, h, name=label.text)


def symbol_box(symbol) -> Box:
    return Box(symbol.x, symbol.y, symbol.w, symbol.h, name=getattr(symbol, 'tag', ''))


def point_in_box(x: float, y: float, box: Box, pad: float = 0.0) -> bool:
    return (
        box.x - pad <= x <= box.x2 + pad
        and box.y - pad <= y <= box.y2 + pad
    )


def _segments_intersect(ax, ay, bx, by, cx, cy, dx, dy) -> bool:
    def orient(px, py, qx, qy, rx, ry):
        value = (qy - py) * (rx - qx) - (qx - px) * (ry - qy)
        if abs(value) < 1e-9:
            return 0
        return 1 if value > 0 else 2

    o1 = orient(ax, ay, bx, by, cx, cy)
    o2 = orient(ax, ay, bx, by, dx, dy)
    o3 = orient(cx, cy, dx, dy, ax, ay)
    o4 = orient(cx, cy, dx, dy, bx, by)
    return o1 != o2 and o3 != o4


def segment_hits_box(seg, box: Box, clearance: float = CLEARANCE) -> bool:
    expanded = Box(
        box.x - clearance,
        box.y - clearance,
        box.w + 2 * clearance,
        box.h + 2 * clearance,
        name=box.name,
    )
    ax, ay, bx, by = seg.a.x, seg.a.y, seg.b.x, seg.b.y
    if abs(ax - bx) < 1e-12 and abs(ay - by) < 1e-12:
        return point_in_box(ax, ay, expanded)
    if point_in_box(ax, ay, expanded) or point_in_box(bx, by, expanded):
        return True
    x0, y0, x1, y1 = expanded.x, expanded.y, expanded.x2, expanded.y2
    for ex0, ey0, ex1, ey1 in (
        (x0, y0, x1, y0),
        (x1, y0, x1, y1),
        (x1, y1, x0, y1),
        (x0, y1, x0, y0),
    ):
        if _segments_intersect(ax, ay, bx, by, ex0, ey0, ex1, ey1):
            return True
    return False
