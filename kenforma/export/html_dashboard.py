"""Export v10: Self-Contained Interactive HTML5 Engineering Dashboard & KPI Rollup.

Pure Python multi-discipline HTML5 dashboard compiler (zero OCC, PyQt6, or OpenGL):
- Multi-discipline KPI cards (mass, cost, min safety factor, thermal, CO2e, status)
- Inline XML-valid SVG bar charts for safety-factor margins & cost breakdown
- Client-side filterable BOM / requirements table (zero external CDN dependencies)
- Embedded deterministic JSON payload & canonical SHA-256 digest
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import hashlib
import html
import json
import math
from typing import Any, Sequence

_VALID_STATUSES = frozenset({'PASS', 'WARN', 'FAIL'})
_STATUS_RANK = {'PASS': 0, 'WARN': 1, 'FAIL': 2}
_STATUS_COLOR = {'PASS': '#198754', 'WARN': '#d97706', 'FAIL': '#dc3545'}


def _check_status(status: str, field_name: str) -> str:
    s = status.strip().upper()
    if s not in _VALID_STATUSES:
        raise ValueError(f'{field_name} must be PASS, WARN, or FAIL, got {status!r}.')
    return s


@dataclass(frozen=True)
class DashboardKPI:
    """Single top-level KPI card on the engineering dashboard."""

    kpi_id: str
    label: str
    value: Any
    units: str = ''
    target: str = ''
    status: str = 'PASS'

    def __post_init__(self) -> None:
        if not self.kpi_id.strip() or not self.label.strip():
            raise ValueError('DashboardKPI.kpi_id and label must be non-empty.')
        _check_status(self.status, 'DashboardKPI.status')


@dataclass(frozen=True)
class MarginBarItem:
    """Safety-factor bar entry for inline SVG margin chart."""

    name: str
    discipline: str
    safety_factor: float
    min_required_sf: float = 1.5

    def __post_init__(self) -> None:
        if not self.name.strip():
            raise ValueError('MarginBarItem.name must be non-empty.')
        if not (math.isfinite(self.safety_factor) and self.safety_factor >= 0.0):
            raise ValueError('safety_factor must be finite and >= 0.')
        if not (math.isfinite(self.min_required_sf) and self.min_required_sf > 0.0):
            raise ValueError('min_required_sf must be finite and > 0.')


@dataclass(frozen=True)
class CostBreakdownItem:
    """Cost, mass, and embodied CO2e breakdown item."""

    category: str
    cost_usd: float
    mass_kg: float = 0.0
    co2e_kg: float = 0.0

    def __post_init__(self) -> None:
        if not self.category.strip():
            raise ValueError('CostBreakdownItem.category must be non-empty.')
        for fname in ('cost_usd', 'mass_kg', 'co2e_kg'):
            val = getattr(self, fname)
            if not math.isfinite(val) or val < 0.0:
                raise ValueError(f'{fname} must be finite and >= 0.')


@dataclass(frozen=True)
class DashboardTableRow:
    """Filterable BOM / requirement verification row."""

    item_id: str
    name: str
    discipline: str
    metric: str
    status: str = 'PASS'
    notes: str = ''

    def __post_init__(self) -> None:
        if not self.item_id.strip() or not self.name.strip():
            raise ValueError('DashboardTableRow.item_id and name must be non-empty.')
        _check_status(self.status, 'DashboardTableRow.status')


@dataclass(frozen=True)
class EngineeringDashboardSpec:
    """Input specification for compiling a self-contained HTML5 dashboard."""

    project_name: str
    part_number: str
    revision: str
    kpis: tuple[DashboardKPI, ...]
    margins: tuple[MarginBarItem, ...] = ()
    cost_items: tuple[CostBreakdownItem, ...] = ()
    rows: tuple[DashboardTableRow, ...] = ()
    classification: str = 'UNCONTROLLED'

    def __post_init__(self) -> None:
        for fname in ('project_name', 'part_number', 'revision'):
            if not getattr(self, fname).strip():
                raise ValueError(f'{fname} must be non-empty.')
        if not self.kpis:
            raise ValueError('EngineeringDashboardSpec.kpis must be non-empty.')


@dataclass(frozen=True)
class CompiledHtmlDashboard:
    """Compiled self-contained HTML5 dashboard, SVG charts & SHA-256 digest."""

    project_name: str
    part_number: str
    revision: str
    classification: str
    overall_status: str
    counts_by_status: dict[str, int]
    total_cost_usd: float
    total_mass_kg: float
    total_co2e_kg: float
    min_safety_factor: float | None
    governing_margin_name: str | None
    margins_svg: str
    cost_svg: str
    content_sha256: str
    html5: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'project_name': self.project_name,
            'part_number': self.part_number,
            'revision': self.revision,
            'classification': self.classification,
            'overall_status': self.overall_status,
            'counts_by_status': dict(self.counts_by_status),
            'total_cost_usd': self.total_cost_usd,
            'total_mass_kg': self.total_mass_kg,
            'total_co2e_kg': self.total_co2e_kg,
            'min_safety_factor': self.min_safety_factor,
            'governing_margin_name': self.governing_margin_name,
            'content_sha256': self.content_sha256,
        }

    def to_json(self, *, indent: int = 2) -> str:
        return json.dumps(self.to_dict(), indent=indent, sort_keys=True)


def _render_margins_svg(margins: Sequence[MarginBarItem]) -> str:
    esc = html.escape
    if not margins:
        return '<svg id="margin-bar-chart" width="420" height="40" xmlns="http://www.w3.org/2000/svg"><text x="10" y="24" font-family="monospace" font-size="11">No margin items</text></svg>'

    label_w, bar_w, right_pad, row_h = 165.0, 210.0, 55.0, 26.0
    total_w = label_w + bar_w + right_pad
    total_h = 34.0 + row_h * len(margins)
    max_sf = max(max(m.safety_factor, m.min_required_sf) for m in margins) * 1.15
    max_sf = max(max_sf, 2.0)

    parts = [
        f'<svg id="margin-bar-chart" width="{total_w:.0f}" height="{total_h:.0f}" '
        f'viewBox="0 0 {total_w:.0f} {total_h:.0f}" xmlns="http://www.w3.org/2000/svg">',
        '  <text x="8" y="18" font-family="sans-serif" font-size="12" font-weight="bold">Safety Factor Margins</text>',
    ]
    for idx, m in enumerate(margins):
        y = 28.0 + idx * row_h
        if m.safety_factor < m.min_required_sf:
            color = _STATUS_COLOR['FAIL']
        elif m.safety_factor < 1.15 * m.min_required_sf:
            color = _STATUS_COLOR['WARN']
        else:
            color = _STATUS_COLOR['PASS']
        bw = (m.safety_factor / max_sf) * bar_w
        req_x = label_w + (m.min_required_sf / max_sf) * bar_w
        parts.append(
            f'  <text x="{label_w - 6.0:.1f}" y="{y + 14.0:.1f}" text-anchor="end" '
            f'font-family="monospace" font-size="10">{esc(m.name[:24])}</text>'
        )
        parts.append(
            f'  <rect x="{label_w:.1f}" y="{y + 3.0:.1f}" width="{bar_w:.1f}" height="15.0" fill="#eef1f5" rx="2"/>'
        )
        parts.append(
            f'  <rect x="{label_w:.1f}" y="{y + 3.0:.1f}" width="{bw:.1f}" height="15.0" fill="{color}" rx="2"/>'
        )
        parts.append(
            f'  <line x1="{req_x:.1f}" y1="{y + 1.0:.1f}" x2="{req_x:.1f}" y2="{y + 20.0:.1f}" '
            f'stroke="#111111" stroke-width="1.2" stroke-dasharray="2,2"/>'
        )
        parts.append(
            f'  <text x="{label_w + bar_w + 6.0:.1f}" y="{y + 14.0:.1f}" font-family="monospace" '
            f'font-size="10">{m.safety_factor:.2f}x</text>'
        )
    parts.append('</svg>')
    return '\n'.join(parts)


def _render_cost_svg(items: Sequence[CostBreakdownItem]) -> str:
    esc = html.escape
    if not items:
        return '<svg id="cost-breakdown-chart" width="420" height="40" xmlns="http://www.w3.org/2000/svg"><text x="10" y="24" font-family="monospace" font-size="11">No cost items</text></svg>'

    label_w, bar_w, right_pad, row_h = 155.0, 200.0, 75.0, 26.0
    total_w = label_w + bar_w + right_pad
    total_h = 34.0 + row_h * len(items)
    total_cost = sum(c.cost_usd for c in items) or 1.0
    palette = ('#2563eb', '#0891b2', '#7c3aed', '#059669', '#d97706', '#dc2626')

    parts = [
        f'<svg id="cost-breakdown-chart" width="{total_w:.0f}" height="{total_h:.0f}" '
        f'viewBox="0 0 {total_w:.0f} {total_h:.0f}" xmlns="http://www.w3.org/2000/svg">',
        '  <text x="8" y="18" font-family="sans-serif" font-size="12" font-weight="bold">Cost Breakdown (USD)</text>',
    ]
    for idx, item in enumerate(items):
        y = 28.0 + idx * row_h
        frac = item.cost_usd / total_cost
        bw = frac * bar_w
        color = palette[idx % len(palette)]
        parts.append(
            f'  <text x="{label_w - 6.0:.1f}" y="{y + 14.0:.1f}" text-anchor="end" '
            f'font-family="monospace" font-size="10">{esc(item.category[:22])}</text>'
        )
        parts.append(
            f'  <rect x="{label_w:.1f}" y="{y + 3.0:.1f}" width="{bar_w:.1f}" height="15.0" fill="#eef1f5" rx="2"/>'
        )
        parts.append(
            f'  <rect x="{label_w:.1f}" y="{y + 3.0:.1f}" width="{bw:.1f}" height="15.0" fill="{color}" rx="2"/>'
        )
        parts.append(
            f'  <text x="{label_w + bar_w + 6.0:.1f}" y="{y + 14.0:.1f}" font-family="monospace" '
            f'font-size="10">${item.cost_usd:.0f} ({frac * 100.0:.0f}%)</text>'
        )
    parts.append('</svg>')
    return '\n'.join(parts)


def compile_html_dashboard(spec: EngineeringDashboardSpec) -> CompiledHtmlDashboard:
    """Compile a self-contained interactive HTML5 engineering dashboard."""
    if not isinstance(spec, EngineeringDashboardSpec):
        raise TypeError(f'spec must be EngineeringDashboardSpec, got {type(spec).__name__}.')

    counts = {'PASS': 0, 'WARN': 0, 'FAIL': 0}
    overall = 'PASS'
    for kpi in spec.kpis:
        st = kpi.status.strip().upper()
        counts[st] += 1
        if _STATUS_RANK[st] > _STATUS_RANK[overall]:
            overall = st
    for row in spec.rows:
        st = row.status.strip().upper()
        counts[st] += 1
        if _STATUS_RANK[st] > _STATUS_RANK[overall]:
            overall = st

    min_sf: float | None = None
    gov_name: str | None = None
    for m in spec.margins:
        if min_sf is None or m.safety_factor < min_sf:
            min_sf = m.safety_factor
            gov_name = m.name
        if m.safety_factor < m.min_required_sf and _STATUS_RANK['FAIL'] > _STATUS_RANK[overall]:
            overall = 'FAIL'

    total_cost = sum(c.cost_usd for c in spec.cost_items)
    total_mass = sum(c.mass_kg for c in spec.cost_items)
    total_co2e = sum(c.co2e_kg for c in spec.cost_items)

    margins_svg = _render_margins_svg(spec.margins)
    cost_svg = _render_cost_svg(spec.cost_items)

    embedded_payload = {
        'project_name': spec.project_name,
        'part_number': spec.part_number,
        'revision': spec.revision,
        'classification': spec.classification,
        'overall_status': overall,
        'counts_by_status': counts,
        'total_cost_usd': total_cost,
        'total_mass_kg': total_mass,
        'total_co2e_kg': total_co2e,
        'min_safety_factor': min_sf,
        'governing_margin_name': gov_name,
        'kpis': [asdict(k) for k in spec.kpis],
        'margins': [asdict(m) for m in spec.margins],
        'cost_items': [asdict(c) for c in spec.cost_items],
        'rows': [asdict(r) for r in spec.rows],
    }
    canon_json = json.dumps(embedded_payload, sort_keys=True, separators=(',', ':'))
    sha256_hex = hashlib.sha256(canon_json.encode('utf-8')).hexdigest()

    esc = html.escape
    kpi_cards = []
    for k in spec.kpis:
        st = k.status.strip().upper()
        kpi_cards.append(
            f'<div class="kpi kpi-{st}"><div class="kpi-label">{esc(k.label)}</div>'
            f'<div class="kpi-val">{esc(str(k.value))} <span class="kpi-unit">{esc(k.units)}</span></div>'
            f'<div class="kpi-tgt">{esc(k.target or st)}</div></div>'
        )

    table_rows = []
    for r in spec.rows:
        st = r.status.strip().upper()
        table_rows.append(
            f'<tr data-status="{st}"><td>{esc(r.item_id)}</td><td>{esc(r.name)}</td>'
            f'<td>{esc(r.discipline)}</td><td>{esc(r.metric)}</td>'
            f'<td><span class="badge badge-{st}">{st}</span></td><td>{esc(r.notes or "-")}</td></tr>'
        )

    safe_json = canon_json.replace('</', '<\\/')
    html_parts = [
        '<!DOCTYPE html><html lang="en"><head><meta charset="utf-8">',
        f'<title>{esc(spec.project_name)} — Engineering Dashboard</title>',
        '<style>',
        'body{font-family:system-ui,sans-serif;margin:24px;color:#111;background:#fafbfc;max-width:1060px}',
        '.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:14px 0}',
        '.kpi{background:#fff;border:1px solid #d0d7de;border-left:4px solid #198754;border-radius:6px;padding:10px 12px}',
        '.kpi-WARN{border-left-color:#d97706}.kpi-FAIL{border-left-color:#dc3545}',
        '.kpi-label{font-size:12px;color:#555}.kpi-val{font-size:20px;font-weight:700;margin:4px 0}',
        '.kpi-unit{font-size:12px;font-weight:400;color:#666}.kpi-tgt{font-size:11px;color:#666}',
        '.charts{display:flex;flex-wrap:wrap;gap:16px;margin:16px 0}',
        '.card{background:#fff;border:1px solid #d0d7de;border-radius:6px;padding:12px}',
        'table{border-collapse:collapse;width:100%;background:#fff}th,td{border:1px solid #d0d7de;padding:6px 8px;font-size:13px;text-align:left}',
        'th{background:#f2f5f9}.badge{padding:2px 6px;border-radius:4px;font-weight:700;font-size:11px}',
        '.badge-PASS{background:#d4f4dd;color:#0b5d1e}.badge-WARN{background:#fff3cd;color:#7a4f01}.badge-FAIL{background:#f8d7da;color:#842029}',
        '.controls{display:flex;gap:8px;margin:10px 0}input,select{padding:5px 8px;border:1px solid #bbb;border-radius:4px}',
        '</style></head><body>',
        f'<h1>{esc(spec.project_name)} <span class="badge badge-{overall}">{overall}</span></h1>',
        f'<p>Part: <strong>{esc(spec.part_number)}</strong> Rev <strong>{esc(spec.revision)}</strong> | '
        f'Total Cost: <strong>${total_cost:,.2f}</strong> | Mass: <strong>{total_mass:.2f} kg</strong> | '
        f'CO2e: <strong>{total_co2e:.1f} kg</strong> | Classification: {esc(spec.classification)}</p>',
        '<div class="grid">' + ''.join(kpi_cards) + '</div>',
        f'<div class="charts"><div class="card">{margins_svg}</div><div class="card">{cost_svg}</div></div>',
        '<div class="card"><h2>Requirements &amp; BOM Verification</h2>',
        '<div class="controls"><input id="row-filter" type="search" placeholder="Filter rows..." oninput="filterRows()">'
        '<select id="status-filter" onchange="filterRows()"><option value="">All Statuses</option>'
        '<option value="PASS">PASS</option><option value="WARN">WARN</option><option value="FAIL">FAIL</option></select></div>',
        '<table id="dashboard-table"><thead><tr><th>ID</th><th>Item</th><th>Discipline</th><th>Metric</th><th>Status</th><th>Notes</th></tr></thead><tbody>',
        ''.join(table_rows),
        '</tbody></table></div>',
        f'<script id="kenforma-dashboard-data" type="application/json">{safe_json}</script>',
        '<script>function filterRows(){var q=document.getElementById("row-filter").value.toLowerCase();'
        'var s=document.getElementById("status-filter").value;var trs=document.querySelectorAll("#dashboard-table tbody tr");'
        'for(var i=0;i<trs.length;i++){var t=trs[i].textContent.toLowerCase();var rs=trs[i].getAttribute("data-status");'
        'trs[i].style.display=(t.indexOf(q)!==-1&&(!s||rs===s))?"":"none";}}</script>',
        f'<footer style="margin-top:16px;font-size:12px;color:#555">SHA-256: <code>{sha256_hex}</code></footer>',
        '</body></html>',
    ]

    return CompiledHtmlDashboard(
        project_name=spec.project_name,
        part_number=spec.part_number,
        revision=spec.revision,
        classification=spec.classification,
        overall_status=overall,
        counts_by_status=counts,
        total_cost_usd=total_cost,
        total_mass_kg=total_mass,
        total_co2e_kg=total_co2e,
        min_safety_factor=min_sf,
        governing_margin_name=gov_name,
        margins_svg=margins_svg,
        cost_svg=cost_svg,
        content_sha256=sha256_hex,
        html5='\n'.join(html_parts),
    )
