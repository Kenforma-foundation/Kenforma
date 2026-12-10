"""Drawing v5: XY Hole-Chart Coordinate Table & ASME Y14.5 Datum-Target Map SVG.

Pure Python drafting annotation engine (zero OCC, PyQt6, or OpenGL):
- Automatic hole grouping by (diameter, depth/thru, callout) into tags A1..An,
  B1..Bn sorted deterministically by (X, Y) from datum origin
- XML-valid SVG `<g id="hole-chart-table">` and Markdown hole table
- ASME Y14.5 datum-target map (point, line, circular_area, rectangular_area)
  with 3-2-1 completeness & primary collinearity check, XML-valid SVG
  `<g id="datum-target-symbols">`, Markdown table, and `.to_dict()`
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence
from xml.sax.saxutils import escape as _xml_escape

from kenforma.units import mm

_VALID_TARGET_KINDS = frozenset({'point', 'line', 'circular_area', 'rectangular_area'})


def _length_mm(value: Any, name: str, *, allow_nonpositive: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm):
        raise ValueError(f'{name} must be finite, got {val_mm}.')
    if not allow_nonpositive and val_mm <= 0.0:
        raise ValueError(f'{name} must be > 0 mm, got {val_mm:.4f} mm.')
    return val_mm


def _group_label(index: int) -> str:
    """Convert 0-based group index to Excel-style uppercase tag (A..Z, AA..)."""
    chars: list[str] = []
    n = index
    while True:
        chars.append(chr(ord('A') + (n % 26)))
        n = (n // 26) - 1
        if n < 0:
            break
    return ''.join(reversed(chars))


@dataclass(frozen=True)
class HoleFeatureInput:
    """Single hole feature for XY hole-chart generation (Pint lengths)."""

    x: Any
    y: Any
    diameter: Any
    depth: Any = None
    callout: str = ''
    feature_id: str = ''


@dataclass(frozen=True)
class HoleChartEntry:
    """One labeled row in the XY hole-chart coordinate table."""

    tag: str
    group: str
    x_mm: float
    y_mm: float
    diameter_mm: float
    is_through: bool
    depth_mm: float | None
    callout: str
    feature_id: str


@dataclass(frozen=True)
class HoleGroupSummary:
    """Grouped hole specification summary (A, B, ...)."""

    group: str
    count: int
    diameter_mm: float
    is_through: bool
    depth_mm: float | None
    callout: str


@dataclass(frozen=True)
class HoleChartResult:
    """Complete XY hole-chart table with Markdown and XML-valid SVG."""

    title: str
    origin_x_mm: float
    origin_y_mm: float
    total_holes: int
    groups: tuple[HoleGroupSummary, ...]
    entries: tuple[HoleChartEntry, ...]
    markdown: str
    svg: str

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['groups'] = [asdict(g) for g in self.groups]
        data['entries'] = [asdict(e) for e in self.entries]
        return data


def _format_hole_size(
    diameter_mm: float, is_through: bool, depth_mm: float | None, callout: str, precision: int
) -> str:
    if callout:
        return callout
    base = f'Ø{diameter_mm:.{precision}f}'
    return f'{base} THRU' if (is_through or depth_mm is None) else f'{base} ↧{depth_mm:.{precision}f}'


def _render_hole_chart_svg(title: str, entries: Sequence[HoleChartEntry], precision: int) -> str:
    col_widths = (56.0, 74.0, 74.0, 176.0)
    headers = ('TAG', 'X (mm)', 'Y (mm)', 'SIZE / CALLOUT')
    total_w, row_h, title_h = sum(col_widths), 20.0, 22.0
    total_h = title_h + row_h * (len(entries) + 1)

    parts = [
        f'<g id="hole-chart-table" data-rows="{len(entries)}">',
        f'  <rect x="0" y="0" width="{total_w:.1f}" height="{total_h:.1f}" fill="#ffffff" stroke="#111111" stroke-width="1.2"/>',
        f'  <rect x="0" y="0" width="{total_w:.1f}" height="{title_h:.1f}" fill="#eef2f6" stroke="#111111" stroke-width="1.0"/>',
        f'  <text x="{total_w / 2.0:.1f}" y="15.0" text-anchor="middle" font-family="monospace" font-size="11" font-weight="bold">{_xml_escape(title)}</text>',
        f'  <rect x="0" y="{title_h:.1f}" width="{total_w:.1f}" height="{row_h:.1f}" fill="#f7f9fb" stroke="#111111" stroke-width="0.9"/>',
    ]
    x_pos = 0.0
    for hdr, cw in zip(headers, col_widths):
        parts.append(
            f'  <text x="{x_pos + cw / 2.0:.1f}" y="{title_h + 14.0:.1f}" text-anchor="middle" '
            f'font-family="monospace" font-size="10" font-weight="bold">{_xml_escape(hdr)}</text>'
        )
        x_pos += cw

    for row_idx, entry in enumerate(entries):
        y_row = title_h + row_h * (row_idx + 1)
        parts.append(
            f'  <line x1="0" y1="{y_row:.1f}" x2="{total_w:.1f}" y2="{y_row:.1f}" stroke="#444444" stroke-width="0.6"/>'
        )
        size_txt = _format_hole_size(
            entry.diameter_mm, entry.is_through, entry.depth_mm, entry.callout, precision
        )
        cells = (entry.tag, f'{entry.x_mm:.{precision}f}', f'{entry.y_mm:.{precision}f}', size_txt)
        cx = 0.0
        for col_idx, (val, cw) in enumerate(zip(cells, col_widths)):
            anchor = 'start' if col_idx == 3 else 'middle'
            tx = (cx + 6.0) if col_idx == 3 else (cx + cw / 2.0)
            parts.append(
                f'  <text x="{tx:.1f}" y="{y_row + 14.0:.1f}" text-anchor="{anchor}" '
                f'font-family="monospace" font-size="9.5">{_xml_escape(val)}</text>'
            )
            cx += cw

    x_div = 0.0
    for cw in col_widths[:-1]:
        x_div += cw
        parts.append(
            f'  <line x1="{x_div:.1f}" y1="{title_h:.1f}" x2="{x_div:.1f}" y2="{total_h:.1f}" stroke="#444444" stroke-width="0.6"/>'
        )
    parts.append('</g>')
    return '\n'.join(parts)


def build_hole_chart_table(
    holes: Sequence[HoleFeatureInput],
    *,
    origin_x: Any = 0.0 * mm,
    origin_y: Any = 0.0 * mm,
    precision: int = 2,
    title: str = 'HOLE TABLE',
) -> HoleChartResult:
    """Group holes by spec, assign A1..An / B1..Bn tags, and render SVG + Markdown."""
    if not holes:
        raise ValueError('holes must be a non-empty sequence.')
    if not isinstance(precision, int) or isinstance(precision, bool) or not (0 <= precision <= 6):
        raise ValueError(f'precision must be an int in [0, 6], got {precision!r}.')

    ox = _length_mm(origin_x, 'origin_x', allow_nonpositive=True)
    oy = _length_mm(origin_y, 'origin_y', allow_nonpositive=True)

    buckets: dict[tuple[float, bool, float, str], list[tuple[float, float, float, bool, float | None, str, str]]] = {}
    for idx, h in enumerate(holes):
        if not isinstance(h, HoleFeatureInput):
            raise TypeError(f'holes[{idx}] must be HoleFeatureInput, got {type(h).__name__}.')
        x_rel = _length_mm(h.x, f'holes[{idx}].x', allow_nonpositive=True) - ox
        y_rel = _length_mm(h.y, f'holes[{idx}].y', allow_nonpositive=True) - oy
        dia = _length_mm(h.diameter, f'holes[{idx}].diameter')
        is_thru = h.depth is None
        depth_val = None if is_thru else _length_mm(h.depth, f'holes[{idx}].depth')
        callout = h.callout.strip()
        key = (round(dia, 4), is_thru, -1.0 if depth_val is None else round(depth_val, 4), callout)
        buckets.setdefault(key, []).append((x_rel, y_rel, dia, is_thru, depth_val, callout, h.feature_id.strip()))

    entries: list[HoleChartEntry] = []
    groups: list[HoleGroupSummary] = []
    for g_idx, key in enumerate(sorted(buckets)):
        grp = _group_label(g_idx)
        rows = sorted(buckets[key])
        rep = rows[0]
        groups.append(HoleGroupSummary(grp, len(rows), rep[2], rep[3], rep[4], rep[5]))
        for h_idx, item in enumerate(rows, start=1):
            entries.append(
                HoleChartEntry(f'{grp}{h_idx}', grp, item[0], item[1], item[2], item[3], item[4], item[5], item[6])
            )

    md_lines = [
        f'### {title}',
        '| TAG | X (mm) | Y (mm) | SIZE / CALLOUT |',
        '| --- | ---: | ---: | --- |',
    ]
    for e in entries:
        size_txt = _format_hole_size(e.diameter_mm, e.is_through, e.depth_mm, e.callout, precision)
        md_lines.append(f'| {e.tag} | {e.x_mm:.{precision}f} | {e.y_mm:.{precision}f} | {size_txt} |')

    return HoleChartResult(
        title=title,
        origin_x_mm=ox,
        origin_y_mm=oy,
        total_holes=len(entries),
        groups=tuple(groups),
        entries=tuple(entries),
        markdown='\n'.join(md_lines),
        svg=_render_hole_chart_svg(title, entries, precision),
    )


@dataclass(frozen=True)
class DatumTargetInput:
    """ASME Y14.5 datum target specification (Pint length Quantities)."""

    datum_letter: str
    target_index: int
    kind: str
    x: Any
    y: Any
    z: Any = 0.0 * mm
    diameter: Any = None
    width: Any = None
    height: Any = None
    line_length: Any = None
    note: str = ''


@dataclass(frozen=True)
class DatumTargetEntry:
    """Validated ASME Y14.5 datum target entry."""

    label: str
    datum_letter: str
    target_index: int
    kind: str
    x_mm: float
    y_mm: float
    z_mm: float
    size_label: str
    note: str


@dataclass(frozen=True)
class DatumTargetMapResult:
    """ASME Y14.5 datum-target map with 3-2-1 completeness & SVG renderer."""

    targets: tuple[DatumTargetEntry, ...]
    counts_by_datum: dict[str, int]
    is_321_complete: bool
    missing_321_items: tuple[str, ...]
    markdown: str
    svg: str
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['targets'] = [asdict(t) for t in self.targets]
        data['missing_321_items'] = list(self.missing_321_items)
        data['warnings'] = list(self.warnings)
        return data


def _render_datum_targets_svg(targets: Sequence[DatumTargetEntry]) -> str:
    parts = [f'<g id="datum-target-symbols" data-count="{len(targets)}">']
    r_sym = 14.0
    for t in targets:
        cx, cy, sx, sy = t.x_mm, t.y_mm, t.x_mm + 26.0, t.y_mm - 26.0
        parts.append(f'  <g id="datum-target-{_xml_escape(t.label)}">')
        if t.kind == 'point':
            parts.append(f'    <line x1="{cx - 4.0:.2f}" y1="{cy - 4.0:.2f}" x2="{cx + 4.0:.2f}" y2="{cy + 4.0:.2f}" stroke="#111111" stroke-width="1.0"/>')
            parts.append(f'    <line x1="{cx - 4.0:.2f}" y1="{cy + 4.0:.2f}" x2="{cx + 4.0:.2f}" y2="{cy - 4.0:.2f}" stroke="#111111" stroke-width="1.0"/>')
        elif t.kind == 'line':
            parts.append(f'    <line x1="{cx - 6.0:.2f}" y1="{cy:.2f}" x2="{cx + 6.0:.2f}" y2="{cy:.2f}" stroke="#111111" stroke-width="1.2" stroke-dasharray="3,2"/>')
        elif t.kind == 'circular_area':
            parts.append(f'    <circle cx="{cx:.2f}" cy="{cy:.2f}" r="5.0" fill="none" stroke="#111111" stroke-width="1.0" stroke-dasharray="2,1.5"/>')
        else:
            parts.append(f'    <rect x="{cx - 5.0:.2f}" y="{cy - 4.0:.2f}" width="10.0" height="8.0" fill="none" stroke="#111111" stroke-width="1.0" stroke-dasharray="2,1.5"/>')
        parts.append(f'    <line x1="{cx:.2f}" y1="{cy:.2f}" x2="{sx - r_sym * 0.7:.2f}" y2="{sy + r_sym * 0.7:.2f}" stroke="#111111" stroke-width="0.9"/>')
        parts.append(f'    <circle cx="{sx:.2f}" cy="{sy:.2f}" r="{r_sym:.1f}" fill="#ffffff" stroke="#111111" stroke-width="1.1"/>')
        parts.append(f'    <line x1="{sx - r_sym:.2f}" y1="{sy:.2f}" x2="{sx + r_sym:.2f}" y2="{sy:.2f}" stroke="#111111" stroke-width="0.9"/>')
        if t.size_label:
            parts.append(f'    <text x="{sx:.2f}" y="{sy - 3.5:.2f}" text-anchor="middle" font-family="monospace" font-size="7.5">{_xml_escape(t.size_label)}</text>')
        parts.append(f'    <text x="{sx:.2f}" y="{sy + 9.5:.2f}" text-anchor="middle" font-family="monospace" font-size="9" font-weight="bold">{_xml_escape(t.label)}</text>')
        parts.append('  </g>')
    parts.append('</g>')
    return '\n'.join(parts)


def build_datum_target_map(
    targets: Sequence[DatumTargetInput],
    *,
    datum_order: tuple[str, str, str] = ('A', 'B', 'C'),
    precision: int = 2,
) -> DatumTargetMapResult:
    """Validate ASME Y14.5 datum targets, check 3-2-1 completeness, and render SVG."""
    if not targets:
        raise ValueError('targets must be a non-empty sequence.')
    if len(datum_order) != 3:
        raise ValueError('datum_order must have exactly 3 datum letters (primary, secondary, tertiary).')

    seen_labels: set[str] = set()
    parsed: list[tuple[str, int, DatumTargetEntry]] = []
    counts: dict[str, int] = {}
    for idx, t in enumerate(targets):
        if not isinstance(t, DatumTargetInput):
            raise TypeError(f'targets[{idx}] must be DatumTargetInput, got {type(t).__name__}.')
        letter = t.datum_letter.strip().upper()
        if len(letter) != 1 or not ('A' <= letter <= 'Z'):
            raise ValueError(f'datum_letter must be A-Z, got {t.datum_letter!r}.')
        if not isinstance(t.target_index, int) or isinstance(t.target_index, bool) or t.target_index < 1:
            raise ValueError(f'target_index must be an int >= 1, got {t.target_index!r}.')
        kind = t.kind.strip().lower()
        if kind not in _VALID_TARGET_KINDS:
            raise ValueError(f'Unknown target kind {t.kind!r}. Use {sorted(_VALID_TARGET_KINDS)}.')
        label = f'{letter}{t.target_index}'
        if label in seen_labels:
            raise ValueError(f'Duplicate datum target label {label!r}.')
        seen_labels.add(label)

        x_mm = _length_mm(t.x, f'targets[{idx}].x', allow_nonpositive=True)
        y_mm = _length_mm(t.y, f'targets[{idx}].y', allow_nonpositive=True)
        z_mm = _length_mm(t.z, f'targets[{idx}].z', allow_nonpositive=True)
        if kind == 'point':
            size_label = ''
        elif kind == 'line':
            size_label = f'L{_length_mm(t.line_length, f"targets[{idx}].line_length"):.1f}'
        elif kind == 'circular_area':
            size_label = f'Ø{_length_mm(t.diameter, f"targets[{idx}].diameter"):.1f}'
        else:
            w = _length_mm(t.width, f'targets[{idx}].width')
            h = _length_mm(t.height, f'targets[{idx}].height')
            size_label = f'{w:.1f}x{h:.1f}'

        entry = DatumTargetEntry(label, letter, t.target_index, kind, x_mm, y_mm, z_mm, size_label, t.note.strip())
        parsed.append((letter, t.target_index, entry))
        counts[letter] = counts.get(letter, 0) + 1

    ordered = tuple(item[2] for item in sorted(parsed))
    required = ((datum_order[0].upper(), 3), (datum_order[1].upper(), 2), (datum_order[2].upper(), 1))
    missing = [
        f'Datum {d_let} requires >= {req_n} target(s), got {counts.get(d_let, 0)}.'
        for d_let, req_n in required
        if counts.get(d_let, 0) < req_n
    ]
    warnings: list[str] = list(missing)
    prim_pts = [(e.x_mm, e.y_mm) for e in ordered if e.datum_letter == datum_order[0].upper()]
    if len(prim_pts) >= 3:
        (x1, y1), (x2, y2), (x3, y3) = prim_pts[0], prim_pts[1], prim_pts[2]
        if abs((x2 - x1) * (y3 - y1) - (x3 - x1) * (y2 - y1)) < 1e-3:
            warnings.append(f'Primary datum {datum_order[0].upper()} targets are collinear in XY; plane unconstrained.')

    md_lines = [
        '### ASME Y14.5 DATUM TARGETS',
        '| TARGET | KIND | X (mm) | Y (mm) | Z (mm) | SIZE |',
        '| --- | --- | ---: | ---: | ---: | --- |',
    ]
    for e in ordered:
        md_lines.append(
            f'| {e.label} | {e.kind} | {e.x_mm:.{precision}f} | {e.y_mm:.{precision}f} | '
            f'{e.z_mm:.{precision}f} | {e.size_label or "-"} |'
        )

    return DatumTargetMapResult(
        targets=ordered,
        counts_by_datum=dict(sorted(counts.items())),
        is_321_complete=len(missing) == 0,
        missing_321_items=tuple(missing),
        markdown='\n'.join(md_lines),
        svg=_render_datum_targets_svg(ordered),
        warnings=tuple(warnings),
    )
