"""Drawing v6: Harness Wire/Tube Cut-List, From-To Netlist & Revision-Cloud SVG.

Pure Python drafting & harness documentation engine (zero OCC, PyQt6, or OpenGL):
- Wire/tube cut-list compiler: route length + bend slack + strip/termination
  allowances, AWG/mm^2/color rollup, copper & insulation mass accounting
- Deterministic from-to connection schedule with Markdown and XML-valid SVG
  `<g id="wire-cutlist-table">` renderer
- ASME Y14.3 scalloped revision-cloud callout `<g id="revision-cloud">` with
  revision triangle marker

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

from kenforma.units import mm

_COPPER_DENSITY_G_CM3 = 8.96
_INSUL_DENSITY_G_CM3 = 1.45

# AWG -> (conductor_area_mm2, copper_g_per_m, insulation_g_per_m, outer_dia_mm)
AWG_TABLE: dict[int, tuple[float, float, float, float]] = {
    26: (0.129, 1.16, 0.90, 0.95),
    24: (0.205, 1.84, 1.15, 1.12),
    22: (0.326, 2.92, 1.45, 1.32),
    20: (0.518, 4.64, 1.85, 1.55),
    18: (0.823, 7.37, 2.40, 1.88),
    16: (1.309, 11.73, 3.20, 2.24),
    14: (2.081, 18.65, 4.30, 2.68),
    12: (3.309, 29.65, 5.90, 3.25),
    10: (5.261, 47.14, 8.20, 3.98),
    8: (8.367, 74.97, 11.80, 4.95),
    6: (13.30, 119.17, 16.90, 6.15),
    4: (21.15, 189.50, 24.50, 7.60),
}


def _length_mm(value: Any, name: str, *, allow_zero: bool = False, allow_negative: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm}.')
    if not allow_negative:
        if allow_zero and val_mm < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {val_mm:.4f} mm.')
        if not allow_zero and val_mm <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {val_mm:.4f} mm.')
    return val_mm


@dataclass(frozen=True)
class WireConnectionInput:
    """Single harness wire/tube connection for cut-list & from-to netlist."""

    wire_id: str
    from_ref: str
    to_ref: str
    route_length: Any
    awg: int | None = 18
    area_mm2: float | None = None
    color: str = 'BLK'
    signal_name: str = ''
    strip_from: Any = 6.0 * mm
    strip_to: Any = 6.0 * mm
    bend_slack_pct: float = 5.0
    termination_from: str = 'CRIMP'
    termination_to: str = 'CRIMP'


@dataclass(frozen=True)
class WireCutListRow:
    """Computed cut-list & from-to schedule row for one wire."""

    wire_id: str
    from_ref: str
    to_ref: str
    signal_name: str
    awg: int | None
    area_mm2: float
    color: str
    route_length_mm: float
    strip_from_mm: float
    strip_to_mm: float
    cut_length_mm: float
    copper_mass_g: float
    insulation_mass_g: float
    total_mass_g: float
    termination_from: str
    termination_to: str


@dataclass(frozen=True)
class WireRollupGroup:
    """Material procurement rollup by (AWG/area, color)."""

    awg: int | None
    area_mm2: float
    color: str
    wire_count: int
    total_cut_length_m: float
    total_mass_g: float


@dataclass(frozen=True)
class WireCutListResult:
    """Complete harness wire cut-list, from-to netlist, Markdown & SVG."""

    title: str
    total_wires: int
    total_cut_length_m: float
    total_copper_mass_g: float
    total_insulation_mass_g: float
    total_mass_g: float
    rows: tuple[WireCutListRow, ...]
    gauge_color_rollup: tuple[WireRollupGroup, ...]
    markdown: str
    svg: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['rows'] = [asdict(r) for r in self.rows]
        data['gauge_color_rollup'] = [asdict(g) for g in self.gauge_color_rollup]
        return data


@dataclass(frozen=True)
class RevisionCloudSpec:
    """ASME Y14.3 scalloped revision-cloud callout specification (Pint lengths)."""

    x: Any
    y: Any
    width: Any
    height: Any
    rev_label: str = 'B'
    note: str = ''
    arc_pitch: Any = 10.0 * mm
    stroke_color: str = '#cc0000'


@dataclass(frozen=True)
class RevisionCloudResult:
    """XML-valid SVG scalloped revision-cloud & revision triangle callout."""

    rev_label: str
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    scallop_count: int
    svg: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _render_cutlist_svg(title: str, rows: Sequence[WireCutListRow]) -> str:
    col_w = (58.0, 68.0, 68.0, 56.0, 48.0, 74.0, 70.0)
    headers = ('WIRE', 'FROM', 'TO', 'GAUGE', 'COL', 'CUT (mm)', 'SIGNAL')
    tot_w, row_h, title_h = sum(col_w), 20.0, 22.0
    tot_h = title_h + row_h * (len(rows) + 1)

    parts = [
        f'<g id="wire-cutlist-table" data-wires="{len(rows)}">',
        f'  <rect x="0" y="0" width="{tot_w:.1f}" height="{tot_h:.1f}" fill="#ffffff" stroke="#111111" stroke-width="1.2"/>',
        f'  <rect x="0" y="0" width="{tot_w:.1f}" height="{title_h:.1f}" fill="#eef2f6" stroke="#111111" stroke-width="1.0"/>',
        f'  <text x="{tot_w / 2.0:.1f}" y="15.0" text-anchor="middle" font-family="monospace" font-size="11" font-weight="bold">{_xml_escape(title)}</text>',
        f'  <rect x="0" y="{title_h:.1f}" width="{tot_w:.1f}" height="{row_h:.1f}" fill="#f7f9fb" stroke="#111111" stroke-width="0.9"/>',
    ]
    xp = 0.0
    for hdr, cw in zip(headers, col_w):
        parts.append(
            f'  <text x="{xp + cw / 2.0:.1f}" y="{title_h + 14.0:.1f}" text-anchor="middle" '
            f'font-family="monospace" font-size="9.5" font-weight="bold">{_xml_escape(hdr)}</text>'
        )
        xp += cw

    for idx, r in enumerate(rows):
        yr = title_h + row_h * (idx + 1)
        parts.append(
            f'  <line x1="0" y1="{yr:.1f}" x2="{tot_w:.1f}" y2="{yr:.1f}" stroke="#444444" stroke-width="0.6"/>'
        )
        gauge_txt = f'{r.awg}AWG' if r.awg is not None else f'{r.area_mm2:.2f}mm2'
        cells = (r.wire_id, r.from_ref, r.to_ref, gauge_txt, r.color, f'{r.cut_length_mm:.1f}', r.signal_name or '-')
        cx = 0.0
        for val, cw in zip(cells, col_w):
            parts.append(
                f'  <text x="{cx + cw / 2.0:.1f}" y="{yr + 14.0:.1f}" text-anchor="middle" '
                f'font-family="monospace" font-size="9">{_xml_escape(val)}</text>'
            )
            cx += cw

    xd = 0.0
    for cw in col_w[:-1]:
        xd += cw
        parts.append(
            f'  <line x1="{xd:.1f}" y1="{title_h:.1f}" x2="{xd:.1f}" y2="{tot_h:.1f}" stroke="#444444" stroke-width="0.6"/>'
        )
    parts.append('</g>')
    return '\n'.join(parts)


def compile_wire_cutlist(
    connections: Sequence[WireConnectionInput],
    *,
    title: str = 'HARNESS WIRE CUT-LIST & FROM-TO NETLIST',
) -> WireCutListResult:
    """Compile wire/tube cut-list, AWG/color rollup, Markdown & SVG table."""
    if not connections:
        raise ValueError('connections must be a non-empty sequence.')

    seen_ids: set[str] = set()
    parsed: list[tuple[str, WireCutListRow]] = []
    for idx, w in enumerate(connections):
        if not isinstance(w, WireConnectionInput):
            raise TypeError(f'connections[{idx}] must be WireConnectionInput, got {type(w).__name__}.')
        wid = w.wire_id.strip()
        if not wid:
            raise ValueError(f'connections[{idx}].wire_id must be non-empty.')
        if wid in seen_ids:
            raise ValueError(f'Duplicate wire_id {wid!r}.')
        seen_ids.add(wid)
        f_ref, t_ref = w.from_ref.strip(), w.to_ref.strip()
        if not f_ref or not t_ref:
            raise ValueError(f'Wire {wid!r} requires non-empty from_ref and to_ref.')

        route_mm = _length_mm(w.route_length, f'connections[{idx}].route_length')
        s_from = _length_mm(w.strip_from, f'connections[{idx}].strip_from', allow_zero=True)
        s_to = _length_mm(w.strip_to, f'connections[{idx}].strip_to', allow_zero=True)
        slack = float(w.bend_slack_pct)
        if not math.isfinite(slack) or slack < 0.0:
            raise ValueError(f'bend_slack_pct must be finite and >= 0, got {slack}.')

        if w.awg is not None:
            if w.awg not in AWG_TABLE:
                raise ValueError(f'Unsupported AWG {w.awg!r}. Supported: {sorted(AWG_TABLE)}.')
            area_mm2, cu_g_m, ins_g_m, _od = AWG_TABLE[w.awg]
        elif w.area_mm2 is not None:
            area_mm2 = float(w.area_mm2)
            if not math.isfinite(area_mm2) or area_mm2 <= 0.0:
                raise ValueError(f'area_mm2 must be finite and > 0, got {area_mm2}.')
            cu_g_m = area_mm2 * _COPPER_DENSITY_G_CM3
            ins_g_m = 0.35 * area_mm2 * _INSUL_DENSITY_G_CM3 + 0.6
        else:
            raise ValueError(f'Wire {wid!r} must specify awg or area_mm2.')

        cut_mm = route_mm * (1.0 + slack / 100.0) + s_from + s_to
        cut_m = cut_mm / 1000.0
        cu_g = cu_g_m * cut_m
        ins_g = ins_g_m * cut_m
        row = WireCutListRow(
            wire_id=wid,
            from_ref=f_ref,
            to_ref=t_ref,
            signal_name=w.signal_name.strip(),
            awg=w.awg,
            area_mm2=area_mm2,
            color=w.color.strip().upper() or 'BLK',
            route_length_mm=route_mm,
            strip_from_mm=s_from,
            strip_to_mm=s_to,
            cut_length_mm=cut_mm,
            copper_mass_g=cu_g,
            insulation_mass_g=ins_g,
            total_mass_g=cu_g + ins_g,
            termination_from=w.termination_from.strip(),
            termination_to=w.termination_to.strip(),
        )
        parsed.append((wid, row))

    ordered_rows = tuple(item[1] for item in sorted(parsed))
    buckets: dict[tuple[int, float, str], list[WireCutListRow]] = {}
    for r in ordered_rows:
        bkey = (-1 if r.awg is None else r.awg, round(r.area_mm2, 4), r.color)
        buckets.setdefault(bkey, []).append(r)

    rollups: list[WireRollupGroup] = []
    for bkey in sorted(buckets):
        grp = buckets[bkey]
        rollups.append(
            WireRollupGroup(
                awg=grp[0].awg,
                area_mm2=grp[0].area_mm2,
                color=grp[0].color,
                wire_count=len(grp),
                total_cut_length_m=sum(x.cut_length_mm for x in grp) / 1000.0,
                total_mass_g=sum(x.total_mass_g for x in grp),
            )
        )

    tot_cut_m = sum(r.cut_length_mm for r in ordered_rows) / 1000.0
    tot_cu_g = sum(r.copper_mass_g for r in ordered_rows)
    tot_ins_g = sum(r.insulation_mass_g for r in ordered_rows)

    md_lines = [
        f'### {title}',
        '| WIRE | FROM | TO | GAUGE | COLOR | CUT (mm) | MASS (g) | SIGNAL |',
        '| --- | --- | --- | --- | --- | ---: | ---: | --- |',
    ]
    for r in ordered_rows:
        g_txt = f'{r.awg} AWG' if r.awg is not None else f'{r.area_mm2:.2f} mm2'
        md_lines.append(
            f'| {r.wire_id} | {r.from_ref} | {r.to_ref} | {g_txt} | {r.color} | '
            f'{r.cut_length_mm:.1f} | {r.total_mass_g:.2f} | {r.signal_name or "-"} |'
        )

    return WireCutListResult(
        title=title,
        total_wires=len(ordered_rows),
        total_cut_length_m=tot_cut_m,
        total_copper_mass_g=tot_cu_g,
        total_insulation_mass_g=tot_ins_g,
        total_mass_g=tot_cu_g + tot_ins_g,
        rows=ordered_rows,
        gauge_color_rollup=tuple(rollups),
        markdown='\n'.join(md_lines),
        svg=_render_cutlist_svg(title, ordered_rows),
    )


def render_revision_cloud_svg(spec: RevisionCloudSpec) -> RevisionCloudResult:
    """Render an ASME Y14.3 scalloped revision-cloud callout as XML-valid SVG."""
    if not isinstance(spec, RevisionCloudSpec):
        raise TypeError(f'spec must be RevisionCloudSpec, got {type(spec).__name__}.')

    x0 = _length_mm(spec.x, 'x', allow_zero=True, allow_negative=True)
    y0 = _length_mm(spec.y, 'y', allow_zero=True, allow_negative=True)
    w = _length_mm(spec.width, 'width')
    h = _length_mm(spec.height, 'height')
    pitch = _length_mm(spec.arc_pitch, 'arc_pitch')
    rev = spec.rev_label.strip()
    if not rev:
        raise ValueError('rev_label must be non-empty.')

    nx = max(2, int(round(w / pitch)))
    ny = max(2, int(round(h / pitch)))
    dx, dy = w / float(nx), h / float(ny)

    pts: list[tuple[float, float, float]] = []
    # Walk clockwise around rectangle: top -> right -> bottom -> left
    for i in range(nx):
        pts.append((x0 + i * dx, y0, 0.55 * dx))
    for j in range(ny):
        pts.append((x0 + w, y0 + j * dy, 0.55 * dy))
    for i in range(nx):
        pts.append((x0 + w - i * dx, y0 + h, 0.55 * dx))
    for j in range(ny):
        pts.append((x0, y0 + h - j * dy, 0.55 * dy))

    path_cmds = [f'M {pts[0][0]:.2f} {pts[0][1]:.2f}']
    n_pts = len(pts)
    for k in range(n_pts):
        x_next, y_next, _ = pts[(k + 1) % n_pts]
        r_arc = pts[k][2]
        path_cmds.append(f'A {r_arc:.2f} {r_arc:.2f} 0 0 1 {x_next:.2f} {y_next:.2f}')
    path_cmds.append('Z')

    # Equilateral revision triangle positioned at top-right corner
    tx, ty, ts = x0 + w + 8.0, y0 - 2.0, 12.0
    tri_pts = f'{tx:.2f},{ty - ts * 0.6:.2f} {tx - ts * 0.55:.2f},{ty + ts * 0.4:.2f} {tx + ts * 0.55:.2f},{ty + ts * 0.4:.2f}'

    stroke = _xml_escape(spec.stroke_color.strip() or '#cc0000')
    parts = [
        f'<g id="revision-cloud" data-rev="{_xml_escape(rev)}" data-scallops="{n_pts}">',
        f'  <path d="{" ".join(path_cmds)}" fill="none" stroke="{stroke}" stroke-width="1.2"/>',
        f'  <polygon points="{tri_pts}" fill="#ffffff" stroke="{stroke}" stroke-width="1.1"/>',
        f'  <text x="{tx:.2f}" y="{ty + 2.5:.2f}" text-anchor="middle" font-family="monospace" '
        f'font-size="7.5" font-weight="bold" fill="{stroke}">{_xml_escape(rev)}</text>',
    ]
    if spec.note.strip():
        parts.append(
            f'  <text x="{tx + 10.0:.2f}" y="{ty + 2.5:.2f}" text-anchor="start" font-family="monospace" '
            f'font-size="8" fill="{stroke}">{_xml_escape(spec.note.strip())}</text>'
        )
    parts.append('</g>')

    return RevisionCloudResult(
        rev_label=rev,
        x_mm=x0,
        y_mm=y0,
        width_mm=w,
        height_mm=h,
        scallop_count=n_pts,
        svg='\n'.join(parts),
    )
