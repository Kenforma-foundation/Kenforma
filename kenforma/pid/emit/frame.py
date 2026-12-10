# SPDX-License-Identifier: AGPL-3.0-only
"""Page furniture: frame, title block, and the clipped process-view group."""

from __future__ import annotations

from kenforma.pid.emit import p0
from kenforma.pid.emit.plan import ViewGeom
from kenforma.pid.emit.svgw import Group, Poly, Rect, Text, Transform, Writer, document, fmt
from kenforma.pid.sheetset import Box

FRAME_MARGIN = 36.0
TB_W, TB_H = 576.0, 144.0
VIEW_INSET = 6.0
VIEW_TB_GAP = 48.0  # clear band between the view and the title block


def page_geometry(ds) -> tuple[Box, Box, Box]:
    """(page, frame, title block) in pt for the sheet set's paper."""
    from kenforma.pid.layoutopt.context import FRAME_D, PAGE_D, TITLE_BLOCK_D

    w, h = ds.sheets.paper_pt
    if (w, h) == (PAGE_D.w, PAGE_D.h):
        return PAGE_D, FRAME_D, TITLE_BLOCK_D
    page = Box(0.0, 0.0, w, h)
    frame = Box(FRAME_MARGIN, FRAME_MARGIN, w - 2 * FRAME_MARGIN, h - 2 * FRAME_MARGIN)
    tb = Box(frame.x1 - TB_W, frame.y1 - TB_H, TB_W, TB_H)
    return page, frame, tb


def view_geometry(frame: Box, tb: Box) -> ViewGeom:
    """The process view: the frame, inset, minus the title block corner and a clear band around it."""
    top = (frame.x + VIEW_INSET, frame.y + VIEW_INSET, frame.x1 - VIEW_INSET, tb.y - VIEW_TB_GAP)
    left = (frame.x + VIEW_INSET, frame.y + VIEW_INSET, tb.x - VIEW_TB_GAP, frame.y1 - VIEW_INSET)
    tb_box = (tb.x, tb.y, tb.x1, tb.y1)
    return ViewGeom(rects=(top, left), keepouts=(tb_box,))


def title_block(ds, sheet_id: str, tb: Box) -> Group:
    """Title block group (role title-block) with the placeholders from ``sheets.yaml``."""
    info = ds.sheets.title_block
    role = p0.ROLE_TITLE_BLOCK
    x, y, w, h = tb.x, tb.y, tb.w, tb.h
    row = h / 4.0
    right_w = 168.0
    items: list = [Rect(x, y, w, h, role, (), 1.2)]
    for k in (1, 2, 3):
        items.append(Poly(((x, y + k * row), (x + w, y + k * row)), role, (), 0.6))
    xr = x + w - right_w
    items.append(Poly(((xr, y), (xr, y + row)), role, (), 0.6))
    items.append(Poly(((xr, y + 2 * row), (xr, y + 3 * row)), role, (), 0.6))

    def cell_text(cx: float, cy: float, caption: str, value: str, size: float = 9.0, bold: bool = False):
        items.append(Text(cx + 6.0, cy + 11.0, caption, 8.0, role, ()))
        items.append(Text(cx + 6.0, cy + 28.0, value, size, role, (), bold=bold))

    items.append(Text(x + 8.0, y + 23.0, info.company, 12.0, role, (), bold=True))
    cell_text(xr, y, 'DRAWING', ds.project.sheet or ds.project.pass_id)
    cell_text(x, y + row, 'PROJECT', info.project)
    cell_text(x, y + 2 * row, 'SHEET TITLE', ds.sheets.title(sheet_id), 11.0, bold=True)
    cell_text(xr, y + 2 * row, 'REVISION', info.revision)
    cells = [('DRAWN', info.drawn_by, 96.0), ('CHECKED', info.checked_by, 96.0),
             ('APPROVED', info.approved_by, 104.0), ('DATE', info.date, 96.0),
             ('SHEET', ds.sheets.label(sheet_id), w - 392.0)]
    cx = x
    for k, (caption, value, cw) in enumerate(cells):
        if k:
            items.append(Poly(((cx, y + 3 * row), (cx, y + h)), role, (), 0.6))
        bold = caption == 'SHEET'
        cell_text(cx, y + 3 * row, caption, value, 10.0 if bold else 9.0, bold)
        cx += cw
    return Group(tuple(items), (), role)


def sheet_document(ds, sheet_id: str, view_items: list, tr: Transform, view: ViewGeom,
                   font_family: str, extra_items: list | None = None) -> str:
    """Whole sheet: frame, the clipped view (``view_items`` through ``tr``), title block."""
    page, frame, tb = page_geometry(ds)
    clip_id = f'clip-view-{_safe(sheet_id)}'
    defs = [f' <clipPath id="{clip_id}">']
    defs += [f'  <rect x="{fmt(r[0])}" y="{fmt(r[1])}" width="{fmt(r[2] - r[0])}" height="{fmt(r[3] - r[1])}"/>'
             for r in view.rects]
    defs.append(' </clipPath>')
    w = Writer(font_family=font_family)
    w.write(Rect(frame.x, frame.y, frame.w, frame.h, p0.ROLE_BOX, (), 1.6), Transform())
    w.lines.append(f'<g {p0.ATTR_VIEW}="{_esc(sheet_id)}" clip-path="url(#{clip_id})">')
    for item in view_items:
        w.write(item, tr, ' ')
    w.lines.append('</g>')
    for item in extra_items or []:
        w.write(item, Transform())
    w.write(title_block(ds, sheet_id, tb), Transform())
    title = f'{ds.project.title} - {ds.sheets.label(sheet_id)} - {ds.sheets.title(sheet_id)}'
    return document(page.w, page.h, w.lines, defs, title)


def _safe(s: str) -> str:
    return ''.join(ch if ch.isalnum() or ch in '-_' else '_' for ch in s)


def _esc(s: str) -> str:
    from xml.sax.saxutils import escape

    return escape(s, {'"': '&quot;'})
