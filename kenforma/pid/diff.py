"""Visual per-pass diff overlay (PDF and PNG)."""

from __future__ import annotations

import struct
import zlib
from pathlib import Path

from kenforma.pid.layout import CANVAS_H, CANVAS_W, Layout, build_layout
from kenforma.pid.model import PidProject

PNG_SCALE = 0.45


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    return (
        struct.pack('>I', len(data))
        + tag
        + data
        + struct.pack('>I', zlib.crc32(tag + data) & 0xffffffff)
    )


def write_png_rgb(path: Path, width: int, height: int, pixels: bytearray) -> None:
    raw = b''.join(
        b'\x00' + bytes(pixels[y * width * 3:(y + 1) * width * 3])
        for y in range(height)
    )
    ihdr = struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0)
    path.write_bytes(
        b'\x89PNG\r\n\x1a\n'
        + _png_chunk(b'IHDR', ihdr)
        + _png_chunk(b'IDAT', zlib.compress(raw, 9))
        + _png_chunk(b'IEND', b'')
    )


def _put(pixels: bytearray, width: int, height: int, x: int, y: int, rgb: tuple[int, int, int]) -> None:
    if x < 0 or y < 0 or x >= width or y >= height:
        return
    # PNG y grows down; layout y grows up.
    row = height - 1 - y
    index = (row * width + x) * 3
    pixels[index:index + 3] = bytes(rgb)


def _line(pixels, width, height, x0, y0, x1, y1, rgb) -> None:
    x0, y0, x1, y1 = int(x0), int(y0), int(x1), int(y1)
    dx = abs(x1 - x0)
    dy = -abs(y1 - y0)
    sx = 1 if x0 < x1 else -1
    sy = 1 if y0 < y1 else -1
    err = dx + dy
    while True:
        _put(pixels, width, height, x0, y0, rgb)
        if x0 == x1 and y0 == y1:
            break
        twice = 2 * err
        if twice >= dy:
            err += dy
            x0 += sx
        if twice <= dx:
            err += dx
            y0 += sy


def _rect(pixels, width, height, x, y, w, h, rgb) -> None:
    x0, y0, x1, y1 = int(x), int(y), int(x + w), int(y + h)
    for px in range(x0, x1 + 1):
        _put(pixels, width, height, px, y0, rgb)
        _put(pixels, width, height, px, y1, rgb)
    for py in range(y0, y1 + 1):
        _put(pixels, width, height, x0, py, rgb)
        _put(pixels, width, height, x1, py, rgb)


def _draw_layout_png(pixels, width, height, layout: Layout, rgb, scale: float) -> None:
    for seg in layout.segments:
        _line(
            pixels, width, height,
            seg.a.x * scale, seg.a.y * scale,
            seg.b.x * scale, seg.b.y * scale,
            rgb,
        )
    for symbol in layout.symbols:
        _rect(
            pixels, width, height,
            symbol.x * scale, symbol.y * scale,
            symbol.w * scale, symbol.h * scale,
            rgb,
        )


def _changed_symbols(old: Layout, new: Layout):
    old_tags = {symbol.tag: symbol for symbol in old.symbols}
    new_tags = {symbol.tag: symbol for symbol in new.symbols}
    added = [symbol for tag, symbol in new_tags.items() if tag not in old_tags]
    removed = [symbol for tag, symbol in old_tags.items() if tag not in new_tags]
    kept = [symbol for tag, symbol in old_tags.items() if tag in new_tags]
    return kept, added, removed


def write_diff_png(old: Layout, new: Layout, path: Path) -> None:
    width = max(1, int(CANVAS_W * PNG_SCALE))
    height = max(1, int(CANVAS_H * PNG_SCALE))
    kept, added, removed = _changed_symbols(old, new)
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        pixels = bytearray(b'\xff' * (width * height * 3))
        _draw_layout_png(pixels, width, height, Layout(kept, old.segments, [], [], old.engine), (160, 160, 160), PNG_SCALE)
        _draw_layout_png(pixels, width, height, Layout(removed, old.segments, [], [], old.engine), (180, 32, 32), PNG_SCALE)
        _draw_layout_png(pixels, width, height, Layout(added, new.segments, [], [], new.engine), (16, 128, 48), PNG_SCALE)
        write_png_rgb(path, width, height, pixels)
        return

    image = Image.new('RGB', (width, height), 'white')
    draw = ImageDraw.Draw(image)
    try:
        font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 11)
        legend_font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 12)
    except OSError:
        font = ImageFont.load_default()
        legend_font = font

    def to_px(x, y):
        return x * PNG_SCALE, height - y * PNG_SCALE

    def draw_layout(layout: Layout, rgb, segments=True) -> None:
        if segments:
            for seg in layout.segments:
                xy = [to_px(seg.a.x, seg.a.y), to_px(seg.b.x, seg.b.y)]
                draw.line(xy, fill=rgb, width=2)
        for symbol in layout.symbols:
            x0, y1 = to_px(symbol.x, symbol.y)
            x1, y0 = to_px(symbol.x + symbol.w, symbol.y + symbol.h)
            draw.rectangle([x0, y0, x1, y1], outline=rgb, width=2)

    def tag_label(symbol, rgb, prefix) -> None:
        x, y = to_px(symbol.x + symbol.w + 4, symbol.y + symbol.h + 4)
        draw.text((x, y), f'{prefix}{symbol.tag}', fill=rgb, font=font, anchor='lb')

    draw_layout(Layout(kept, old.segments, [], [], old.engine), (160, 160, 160))
    draw_layout(Layout(removed, [], [], [], old.engine), (180, 32, 32), segments=False)
    draw_layout(Layout(added, new.segments, [], [], new.engine), (16, 128, 48), segments=False)
    for symbol in added:
        tag_label(symbol, (16, 128, 48), '+ ')
    for symbol in removed:
        tag_label(symbol, (180, 32, 32), '− ')

    legend_y = 18
    draw.text((16, legend_y), 'Legend', fill=(0, 0, 0), font=legend_font)
    draw.text((16, legend_y + 16), 'green +TAG  added this pass', fill=(16, 128, 48), font=font)
    draw.text((16, legend_y + 30), 'red  −TAG  retired / removed', fill=(180, 32, 32), font=font)
    draw.text((16, legend_y + 44), 'grey      unchanged', fill=(120, 120, 120), font=font)
    added_names = ', '.join(symbol.tag for symbol in added) or '(none)'
    removed_names = ', '.join(symbol.tag for symbol in removed) or '(none)'
    draw.text((16, legend_y + 62), f'Added: {added_names}', fill=(16, 128, 48), font=font)
    draw.text((16, legend_y + 76), f'Retired: {removed_names}', fill=(180, 32, 32), font=font)
    image.save(path)


def write_diff_pdf(project_old: PidProject, project_new: PidProject, old: Layout, new: Layout, path: Path) -> None:
    from reportlab.pdfgen.canvas import Canvas

    from kenforma.pid.sheet import FIXED_DATE, _draw_symbol

    canvas = Canvas(str(path), pagesize=(CANVAS_W, CANVAS_H))
    canvas.setTitle(f'Diff {project_old.pass_id} → {project_new.pass_id}')
    canvas.setProducer('kenforma.pid')
    canvas._doc.info.creationDate = FIXED_DATE
    canvas._doc.info.modDate = FIXED_DATE
    canvas.setFont('Helvetica-Bold', 12)
    canvas.drawString(36, CANVAS_H - 40, f'Diff overlay  {project_old.pass_id} → {project_new.pass_id}')
    canvas.setFont('Helvetica', 9)
    canvas.drawString(36, CANVAS_H - 56, 'Legend: grey = unchanged, green +TAG = added, red −TAG = retired/removed')

    def draw_layout(layout: Layout, r, g, b, width=1.0) -> None:
        canvas.setStrokeColorRGB(r, g, b)
        canvas.setFillColorRGB(r, g, b)
        canvas.setLineWidth(width)
        for seg in layout.segments:
            canvas.line(seg.a.x, seg.a.y, seg.b.x, seg.b.y)
        canvas.setFillColorRGB(1, 1, 1)
        for symbol in layout.symbols:
            canvas.setStrokeColorRGB(r, g, b)
            _draw_symbol(canvas, symbol)

    old_tags = {symbol.tag for symbol in old.symbols}
    new_tags = {symbol.tag for symbol in new.symbols}
    draw_layout(old, 0.55, 0.55, 0.55, 0.8)
    removed = Layout(
        symbols=[s for s in old.symbols if s.tag not in new_tags],
        segments=[],
        labels=[],
        off_sheet_flags=[],
        engine=old.engine,
    )
    added = Layout(
        symbols=[s for s in new.symbols if s.tag not in old_tags],
        segments=new.segments,
        labels=[],
        off_sheet_flags=[],
        engine=new.engine,
    )
    draw_layout(removed, 0.75, 0.1, 0.1, 1.6)
    draw_layout(added, 0.05, 0.45, 0.18, 1.4)
    canvas.setFont('Helvetica-Bold', 8)
    canvas.setFillColorRGB(0.05, 0.45, 0.18)
    added_names = []
    for symbol in new.symbols:
        if symbol.tag in old_tags:
            continue
        added_names.append(symbol.tag)
        canvas.drawString(symbol.x + symbol.w + 4, symbol.y + symbol.h + 4, f'+ {symbol.tag}')
    canvas.setFillColorRGB(0.75, 0.1, 0.1)
    removed_names = []
    for symbol in old.symbols:
        if symbol.tag in new_tags:
            continue
        removed_names.append(symbol.tag)
        canvas.drawString(symbol.x + symbol.w + 4, symbol.y + symbol.h + 4, f'− {symbol.tag}')
    canvas.setFillColorRGB(0.05, 0.45, 0.18)
    canvas.setFont('Helvetica', 8)
    canvas.drawString(36, CANVAS_H - 72, 'Added: ' + (', '.join(added_names) or '(none)'))
    canvas.setFillColorRGB(0.75, 0.1, 0.1)
    canvas.drawString(36, CANVAS_H - 86, 'Retired: ' + (', '.join(removed_names) or '(none)'))
    canvas.setFillColorRGB(0, 0, 0)
    canvas.setFont('Helvetica', 8)
    canvas.drawString(36, 28, 'Generated overlay — not a hand-edited sheet.')
    canvas.save()


def write_diff(old_project: PidProject, new_project: PidProject, dest_stem: Path) -> list[Path]:
    dest_stem = Path(dest_stem)
    dest_stem.parent.mkdir(parents=True, exist_ok=True)
    old_layout = build_layout(old_project)
    new_layout = build_layout(new_project)
    pdf = dest_stem.with_suffix('.pdf')
    png = dest_stem.with_suffix('.png')
    write_diff_pdf(old_project, new_project, old_layout, new_layout, pdf)
    write_diff_png(old_layout, new_layout, png)
    return [pdf, png]
