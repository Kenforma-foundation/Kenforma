# SPDX-License-Identifier: AGPL-3.0-only
"""Overview sheet: the whole source scaled onto one page. Owner: KP-2."""

from __future__ import annotations

from kenforma.pid.drawing_set import DrawingSet, Flag
from kenforma.pid.emit import p0
from kenforma.pid.emit.frame import page_geometry, sheet_document, view_geometry
from kenforma.pid.emit.grid import build_grid
from kenforma.pid.emit.plan import realize
from kenforma.pid.emit.svgw import Rect, Text, Transform, inflate
from kenforma.pid.emit.types import SourceDrawing

REGION_PAD = 10.0  # pt on the page around a sheet region


def infer_assignment(ds: DrawingSet, gp, flags: list[Flag]) -> dict[str, str]:
    """Tag -> process sheet from pins, then the flags' cut edges, then connectivity.

    Every connection that is not a flagged cut joins two tags on one sheet.
    """
    home = {t: s for t, s in ds.pinned().items() if t in gp.tags}
    cut_ids = {e for f in flags for e in f.edges}
    by_id = {c.id: c for c in gp.conns}
    for f in flags:
        for e in f.edges:
            c = by_id.get(e)
            if c is None:
                continue
            home.setdefault(c.a, f.a)
            home.setdefault(c.b, f.b)
    changed = True
    while changed:
        changed = False
        for c in gp.conns:
            if c.id in cut_ids:
                continue
            if c.a in home and c.b not in home:
                home[c.b] = home[c.a]
                changed = True
            elif c.b in home and c.a not in home:
                home[c.a] = home[c.b]
                changed = True
    return home


def _regions(boxes: list[tuple[float, float, float, float]], gap: float):
    """Merge boxes closer than ``gap`` into clusters; return the cluster boxes in a fixed order."""
    clusters = [list(b) for b in sorted(boxes)]
    merged = True
    while merged:
        merged = False
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                a, b = clusters[i], clusters[j]
                if a[0] - gap < b[2] and b[0] - gap < a[2] and a[1] - gap < b[3] and b[1] - gap < a[3]:
                    clusters[i] = [min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3])]
                    del clusters[j]
                    merged = True
                    break
            if merged:
                break
    return sorted(tuple(c) for c in clusters)


def emit_overview(ds: DrawingSet, sheet_id: str, source: SourceDrawing, flags: list[Flag],
                  assignment: dict[str, str] | None = None) -> str:
    """Return SVG text for the overview sheet. Scale is the sheet's ``scale``;
    text may go down to ``ds.sheets.overview_min_pt``. Each detail sheet's region
    is outlined and labelled with its sheet id.

    ``assignment`` is the partition's tag -> sheet map (``build_set`` always
    passes it). Without it the regions are inferred from pins, flags and
    connectivity."""
    return render_overview(ds, sheet_id, source, flags, assignment)[0]


def render_overview(ds, sheet_id, source, flags, assignment=None):
    style = source.style
    gp = build_grid(ds)
    geo = realize(ds, gp, style)
    _page, frame, tb = page_geometry(ds)
    view = view_geometry(frame, tb)
    problems: list[str] = list(geo.warnings)
    spec = ds.sheets.spec(sheet_id)
    min_text = min([style.tag_pt, style.label_pt, 8.0])
    scale = spec.scale
    floor = ds.sheets.overview_min_pt / min_text
    top = view.rects[0]
    bw = geo.bbox[2] - geo.bbox[0] + 2 * REGION_PAD
    bh = geo.bbox[3] - geo.bbox[1] + 2 * REGION_PAD
    room_w = top[2] - top[0] - 48.0
    room_h = top[3] - top[1] - 48.0
    fit = min(room_w / bw, room_h / bh)
    if fit < scale:
        if fit >= floor:
            problems.append(f'overview scale {scale} reduced to {fit:.3f} to fit the view')
            scale = fit
        else:
            problems.append(f'overview at scale {scale} does not fit the view (fit {fit:.3f} < text floor {floor:.3f})')
    dx = top[0] + (top[2] - top[0] - (geo.bbox[2] - geo.bbox[0]) * scale) / 2.0 - geo.bbox[0] * scale
    dy = top[1] + (top[3] - top[1] - (geo.bbox[3] - geo.bbox[1]) * scale) / 2.0 - geo.bbox[1] * scale
    tr = Transform(scale, round(dx, 2), round(dy, 2))

    # sheet regions, drawn at page scale on top of the scaled source
    if assignment is None:
        home = infer_assignment(ds, gp, flags)
    else:
        from kenforma.pid.emit.sheet import full_assignment
        home = full_assignment(ds, gp, assignment)
    extra: list = []
    for sid in ds.sheets.ids():
        boxes = []
        for t, s in home.items():
            if s != sid or t not in geo.footprints:
                continue
            b = geo.footprints[t]
            boxes.append((b[0] * scale + dx, b[1] * scale + dy, b[2] * scale + dx, b[3] * scale + dy))
        if not boxes:
            continue
        for k, rb in enumerate(_regions([inflate(b, REGION_PAD) for b in boxes], 90.0)):
            extra.append(Rect(rb[0], rb[1], rb[2] - rb[0], rb[3] - rb[1], p0.ROLE_BOX, (), 0.8))
            label = f'SHEET {ds.sheets.number(sid)}: {ds.sheets.title(sid)}' if k == 0 else \
                f'SHEET {ds.sheets.number(sid)}'
            extra.append(Text(rb[0] + 2.0, rb[1] - 5.0, label, 8.0, p0.ROLE_LABEL, (), 'start', bold=True))
    svg = sheet_document(ds, sheet_id, geo.items() + _scaled(extra, tr), tr, view, style.font_family)
    return svg, geo, problems, tr


def _scaled(items, tr):
    """Region items are in page pt already: pre-invert the view transform so they render unscaled."""
    from dataclasses import replace

    out = []
    s = tr.scale
    for it in items:
        if isinstance(it, Rect):
            out.append(replace(it, x=(it.x - tr.dx) / s, y=(it.y - tr.dy) / s, w=it.w / s, h=it.h / s,
                               width=it.width / s))
        elif isinstance(it, Text):
            out.append(replace(it, x=(it.x - tr.dx) / s, y=(it.y - tr.dy) / s, size=it.size / s))
    return out
