"""Sheet PDF from a generated layout. Imperial units first, SI in parentheses."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from kenforma.pid.geom import CENTERED_KINDS, font_ascent_descent, font_for
from kenforma.pid.layout import CANVAS_H, CANVAS_W, HOP_RADIUS, LabelBox, Layout, Segment, Symbol
from kenforma.pid.model import PidProject

FIXED_DATE = datetime(2026, 1, 1, tzinfo=timezone.utc)


def _arc_hop(canvas, seg: Segment) -> None:
    for hop in seg.hops:
        # Semicircle hop on the later-drawn line. Horizontal hops go up.
        horizontal = abs(seg.a.y - seg.b.y) < 1e-6
        canvas.saveState()
        canvas.setStrokeColorRGB(0, 0, 0)
        canvas.setLineWidth(1.1)
        if horizontal:
            p = canvas.beginPath()
            p.moveTo(hop.x - HOP_RADIUS, hop.y)
            p.arcTo(
                hop.x - HOP_RADIUS,
                hop.y,
                hop.x + HOP_RADIUS,
                hop.y + 2 * HOP_RADIUS,
                180,
                -180,
            )
            canvas.drawPath(p, stroke=1, fill=0)
        else:
            p = canvas.beginPath()
            p.moveTo(hop.x, hop.y - HOP_RADIUS)
            p.arcTo(
                hop.x,
                hop.y - HOP_RADIUS,
                hop.x + 2 * HOP_RADIUS,
                hop.y + HOP_RADIUS,
                270,
                -180,
            )
            canvas.drawPath(p, stroke=1, fill=0)
        canvas.restoreState()


def _draw_symbol(canvas, symbol: Symbol) -> None:
    x, y, w, h = symbol.x, symbol.y, symbol.w, symbol.h
    cx, cy = x + w / 2.0, y + h / 2.0
    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setFillColorRGB(1, 1, 1)
    canvas.setLineWidth(1.2)
    kind = symbol.kind
    if kind in {'tank', 'vessel'}:
        canvas.roundRect(x, y, w, h, 8, stroke=1, fill=1)
    elif kind == 'pump':
        canvas.circle(cx, cy, min(w, h) / 2.0, stroke=1, fill=1)
        canvas.line(x, cy, x + w, cy)
    elif kind in {'heat_exchanger', 'exchanger'}:
        canvas.rect(x, y, w, h, stroke=1, fill=1)
        canvas.line(x + 8, y + 8, x + w - 8, y + h - 8)
        canvas.line(x + 8, y + h - 8, x + w - 8, y + 8)
    elif kind in {'isolation_valve', 'valve', 'check_valve', 'control_valve', 'relief'}:
        canvas.line(x, cy, x + w, cy)
        path = canvas.beginPath()
        path.moveTo(x + 4, cy)
        path.lineTo(cx, cy + h / 2.0 - 2)
        path.lineTo(x + w - 4, cy)
        path.lineTo(cx, cy - h / 2.0 + 2)
        path.close()
        canvas.drawPath(path, stroke=1, fill=1)
        if kind == 'relief':
            canvas.line(cx, cy + h / 2.0, cx, cy + h / 2.0 + 10)
    elif kind in {'flow_element'}:
        canvas.rect(x, y, w, h, stroke=1, fill=1)
        canvas.line(cx, y, cx, y + h)
    elif symbol.is_vent or kind == 'vent':
        path = canvas.beginPath()
        path.moveTo(cx - w / 2.0, y)
        path.lineTo(cx + w / 2.0, y)
        path.lineTo(cx, y + h)
        path.close()
        canvas.setFillColorRGB(1, 1, 1)
        canvas.drawPath(path, stroke=1, fill=1)
        canvas.line(cx, y + h, cx, y + h + 8)
    elif symbol.is_off_sheet or kind == 'off_sheet':
        path = canvas.beginPath()
        path.moveTo(x, cy)
        path.lineTo(x + w - 10, cy)
        canvas.drawPath(path, stroke=1, fill=0)
        flag = canvas.beginPath()
        flag.moveTo(x + w - 10, cy - 8)
        flag.lineTo(x + w, cy)
        flag.lineTo(x + w - 10, cy + 8)
        flag.close()
        canvas.drawPath(flag, stroke=1, fill=1)
    else:
        # ISA instrument bubble.
        canvas.circle(cx, cy, min(w, h) / 2.0, stroke=1, fill=1)
        canvas.line(x, cy - 4, x + w, cy - 4)


def _draw_label(canvas, label: LabelBox) -> None:
    font, size = font_for(label.kind, label.font_name, label.font_size)
    canvas.setFont(font, size)
    _ascent, descent = font_ascent_descent(font, size)
    baseline = label.y - descent
    align = label.align or ('center' if label.kind in CENTERED_KINDS else 'left')
    if align == 'center':
        canvas.drawCentredString(label.x + label.w / 2.0, baseline, label.text)
    elif align == 'right':
        canvas.drawRightString(label.x + label.w, baseline, label.text)
    else:
        canvas.drawString(label.x, baseline, label.text)


def write_sheet_pdf(project: PidProject, layout: Layout, path: Path) -> None:
    from reportlab.pdfgen.canvas import Canvas

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    canvas = Canvas(str(path), pagesize=(CANVAS_W, CANVAS_H))
    canvas.setTitle(project.title)
    canvas.setAuthor('kenforma.pid')
    canvas.setProducer('kenforma.pid')
    info = canvas._doc.info
    info.creationDate = FIXED_DATE
    info.modDate = FIXED_DATE

    canvas.setStrokeColorRGB(0, 0, 0)
    canvas.setLineWidth(1.5)
    canvas.rect(18, 18, CANVAS_W - 36, CANVAS_H - 36, stroke=1, fill=0)

    for seg in layout.segments:
        if seg.kind == 'signal':
            canvas.setDash(3, 3)
            canvas.setLineWidth(0.8)
        else:
            canvas.setDash()
            canvas.setLineWidth(1.15)
        canvas.setStrokeColorRGB(0, 0, 0)
        # Draw the run, leaving a gap at each hop.
        if not seg.hops:
            canvas.line(seg.a.x, seg.a.y, seg.b.x, seg.b.y)
        else:
            canvas.line(seg.a.x, seg.a.y, seg.b.x, seg.b.y)
        _arc_hop(canvas, seg)
    canvas.setDash()

    for symbol in layout.symbols:
        _draw_symbol(canvas, symbol)

    canvas.setFillColorRGB(0, 0, 0)
    for label in layout.labels:
        _draw_label(canvas, label)
    canvas.save()


def write_sheet_png(project: PidProject, layout: Layout, path: Path, scale: float = 1.25) -> None:
    """Raster of the sheet for review. Uses the same boxes the PDF and checks use."""
    from PIL import Image, ImageDraw, ImageFont

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    width = max(1, int(CANVAS_W * scale))
    height = max(1, int(CANVAS_H * scale))
    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    try:
        font_path = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
        fonts = {
            'title': ImageFont.truetype(font_path, max(10, int(14 * scale))),
            'body': ImageFont.truetype(font_path, max(8, int(9 * scale))),
            'small': ImageFont.truetype(font_path, max(7, int(8 * scale))),
        }
    except OSError:
        fonts = {'title': ImageFont.load_default(), 'body': ImageFont.load_default(), 'small': ImageFont.load_default()}

    def px(x: float, y: float) -> tuple[float, float]:
        return x * scale, height - y * scale

    draw.rectangle([18 * scale, 18 * scale, (CANVAS_W - 18) * scale, (CANVAS_H - 18) * scale], outline='black', width=2)
    for seg in layout.segments:
        xy = [px(seg.a.x, seg.a.y), px(seg.b.x, seg.b.y)]
        draw.line(xy, fill='black', width=2 if seg.kind != 'signal' else 1)
    for symbol in layout.symbols:
        x0, y1 = px(symbol.x, symbol.y)
        x1, y0 = px(symbol.x + symbol.w, symbol.y + symbol.h)
        draw.rectangle([x0, y0, x1, y1], outline='black', width=2)
    for label in layout.labels:
        kind = label.kind
        font = fonts['title'] if kind == 'title' else fonts['body'] if kind in {'subtitle', 'banner'} else fonts['small']
        x, y = px(label.x, label.y)
        draw.text((x, y), label.text, fill='black', font=font, anchor='lb')
    image.save(path)
