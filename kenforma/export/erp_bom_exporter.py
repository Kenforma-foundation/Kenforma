"""Export v11 — ERP/MRP indented BOM exporter with critical-path lead time & SHA-256 manifest (Sprint 88 Track 1).

Provides deterministic, pure-Python ERP/MRP BOM processing and export:
- Hierarchical indented BOM flattening (`1`, `1.1`, `1.1.2`) with PHANTOM pass-through
- Extended quantity, make-vs-buy cost & part-count rollup, and mass rollup
- Critical-path lead-time analysis (longest cumulative manufacturing/procurement path)
- Export to CSV, JSON, and ERP XML plus SHA-256 integrity manifest

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_VALID_MAKE_BUY = frozenset({'MAKE', 'BUY', 'PHANTOM'})


@dataclass(frozen=True)
class BOMNode:
    """Single node in a hierarchical engineering/manufacturing BOM."""

    part_number: str
    description: str
    revision: str = 'A'
    quantity: int = 1
    make_or_buy: str = 'MAKE'
    unit_cost_usd: float = 0.0
    lead_time_days: int = 0
    unit_mass_kg: float = 0.0
    supplier: str = 'INTERNAL'
    material: str = 'AL-6061-T6'
    children: tuple['BOMNode', ...] = ()


@dataclass(frozen=True)
class IndentedBOMRow:
    """Flattened indented BOM line item ready for ERP/MRP import."""

    level: int
    find_number: str
    parent_part_number: str
    part_number: str
    description: str
    revision: str
    make_or_buy: str
    qty_per_parent: int
    extended_qty: int
    unit_cost_usd: float
    extended_cost_usd: float
    lead_time_days: int
    cumulative_lead_time_days: int
    unit_mass_kg: float
    extended_mass_kg: float
    supplier: str
    material: str


@dataclass(frozen=True)
class ERPBOMSummary:
    """Rollup metrics including make-vs-buy breakdown and lead-time critical path."""

    root_part_number: str
    total_line_items: int
    unique_part_count: int
    make_part_count: int
    buy_part_count: int
    phantom_part_count: int
    total_make_cost_usd: float
    total_buy_cost_usd: float
    total_bom_cost_usd: float
    total_mass_kg: float
    critical_path_days: int
    critical_path_parts: tuple[str, ...]
    rows: tuple[IndentedBOMRow, ...]


@dataclass(frozen=True)
class ERPBOMExportPackage:
    """Exported ERP/MRP file paths and SHA-256 integrity manifest."""

    csv_path: Path
    json_path: Path
    xml_path: Path
    manifest_path: Path
    sha256_by_file: dict[str, str]
    summary: ERPBOMSummary


def _validate_node(node: BOMNode) -> None:
    if not node.part_number.strip():
        raise ValueError('part_number must be non-empty')
    if node.quantity < 1:
        raise ValueError(f'{node.part_number}: quantity must be >= 1')
    if node.make_or_buy not in _VALID_MAKE_BUY:
        raise ValueError(f'{node.part_number}: make_or_buy must be one of {sorted(_VALID_MAKE_BUY)}')
    if node.unit_cost_usd < 0.0 or node.lead_time_days < 0 or node.unit_mass_kg < 0.0:
        raise ValueError(f'{node.part_number}: cost, lead_time_days, and mass must be >= 0')
    for ch in node.children:
        _validate_node(ch)


def _critical_path(node: BOMNode) -> tuple[int, tuple[str, ...]]:
    """Return (longest cumulative lead time in days, tuple of part numbers on critical path)."""
    own_lt = 0 if node.make_or_buy == 'PHANTOM' else node.lead_time_days
    if not node.children:
        return own_lt, (node.part_number,)
    best_days = -1
    best_path: tuple[str, ...] = ()
    for ch in node.children:
        ch_days, ch_path = _critical_path(ch)
        if ch_days > best_days:
            best_days = ch_days
            best_path = ch_path
    return own_lt + best_days, (node.part_number,) + best_path


def rollup_erp_bom(root: BOMNode) -> ERPBOMSummary:
    """Flatten BOM tree, compute extended quantities, make-vs-buy rollup & critical path."""
    _validate_node(root)
    rows: list[IndentedBOMRow] = []

    def _walk(
        node: BOMNode,
        level: int,
        find_num: str,
        parent_pn: str,
        parent_ext_qty: int,
        cum_lt: int,
    ) -> None:
        ext_qty = parent_ext_qty * node.quantity
        own_lt = 0 if node.make_or_buy == 'PHANTOM' else node.lead_time_days
        node_cum_lt = cum_lt + own_lt
        ext_cost = 0.0 if node.make_or_buy == 'PHANTOM' else ext_qty * node.unit_cost_usd
        ext_mass = 0.0 if node.make_or_buy == 'PHANTOM' else ext_qty * node.unit_mass_kg
        rows.append(
            IndentedBOMRow(
                level=level,
                find_number=find_num,
                parent_part_number=parent_pn,
                part_number=node.part_number,
                description=node.description,
                revision=node.revision,
                make_or_buy=node.make_or_buy,
                qty_per_parent=node.quantity,
                extended_qty=ext_qty,
                unit_cost_usd=node.unit_cost_usd,
                extended_cost_usd=ext_cost,
                lead_time_days=own_lt,
                cumulative_lead_time_days=node_cum_lt,
                unit_mass_kg=node.unit_mass_kg,
                extended_mass_kg=ext_mass,
                supplier=node.supplier,
                material=node.material,
            )
        )
        for idx, ch in enumerate(node.children, start=1):
            child_find = f'{find_num}.{idx}'
            _walk(ch, level + 1, child_find, node.part_number, ext_qty, node_cum_lt)

    _walk(root, 0, '1', '', 1, 0)

    crit_days, crit_parts = _critical_path(root)
    unique_pns = {r.part_number for r in rows}
    make_cnt = sum(1 for r in rows if r.make_or_buy == 'MAKE')
    buy_cnt = sum(1 for r in rows if r.make_or_buy == 'BUY')
    phantom_cnt = sum(1 for r in rows if r.make_or_buy == 'PHANTOM')
    make_cost = sum(r.extended_cost_usd for r in rows if r.make_or_buy == 'MAKE')
    buy_cost = sum(r.extended_cost_usd for r in rows if r.make_or_buy == 'BUY')
    tot_mass = sum(r.extended_mass_kg for r in rows)

    return ERPBOMSummary(
        root_part_number=root.part_number,
        total_line_items=len(rows),
        unique_part_count=len(unique_pns),
        make_part_count=make_cnt,
        buy_part_count=buy_cnt,
        phantom_part_count=phantom_cnt,
        total_make_cost_usd=make_cost,
        total_buy_cost_usd=buy_cost,
        total_bom_cost_usd=make_cost + buy_cost,
        total_mass_kg=tot_mass,
        critical_path_days=crit_days,
        critical_path_parts=crit_parts,
        rows=tuple(rows),
    )


def format_erp_bom_csv(summary: ERPBOMSummary) -> str:
    """Render indented BOM as RFC-4180 CSV."""
    buf = io.StringIO()
    cols = [
        'level', 'find_number', 'parent_part_number', 'part_number', 'description',
        'revision', 'make_or_buy', 'qty_per_parent', 'extended_qty',
        'unit_cost_usd', 'extended_cost_usd', 'lead_time_days',
        'cumulative_lead_time_days', 'unit_mass_kg', 'extended_mass_kg',
        'supplier', 'material',
    ]
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow(cols)
    for r in summary.rows:
        writer.writerow([
            r.level, r.find_number, r.parent_part_number, r.part_number, r.description,
            r.revision, r.make_or_buy, r.qty_per_parent, r.extended_qty,
            f'{r.unit_cost_usd:.2f}', f'{r.extended_cost_usd:.2f}', r.lead_time_days,
            r.cumulative_lead_time_days, f'{r.unit_mass_kg:.4f}', f'{r.extended_mass_kg:.4f}',
            r.supplier, r.material,
        ])
    return buf.getvalue()


def format_erp_bom_json(summary: ERPBOMSummary) -> str:
    """Render indented BOM & rollup summary as deterministic canonical JSON."""
    payload: dict[str, Any] = {
        'schema': 'kenforma.erp_bom.v11',
        'root_part_number': summary.root_part_number,
        'rollup': {
            'total_line_items': summary.total_line_items,
            'unique_part_count': summary.unique_part_count,
            'make_part_count': summary.make_part_count,
            'buy_part_count': summary.buy_part_count,
            'phantom_part_count': summary.phantom_part_count,
            'total_make_cost_usd': round(summary.total_make_cost_usd, 2),
            'total_buy_cost_usd': round(summary.total_buy_cost_usd, 2),
            'total_bom_cost_usd': round(summary.total_bom_cost_usd, 2),
            'total_mass_kg': round(summary.total_mass_kg, 4),
            'critical_path_days': summary.critical_path_days,
            'critical_path_parts': list(summary.critical_path_parts),
        },
        'rows': [
            {
                'level': r.level,
                'find_number': r.find_number,
                'parent_part_number': r.parent_part_number,
                'part_number': r.part_number,
                'description': r.description,
                'revision': r.revision,
                'make_or_buy': r.make_or_buy,
                'qty_per_parent': r.qty_per_parent,
                'extended_qty': r.extended_qty,
                'unit_cost_usd': r.unit_cost_usd,
                'extended_cost_usd': r.extended_cost_usd,
                'lead_time_days': r.lead_time_days,
                'cumulative_lead_time_days': r.cumulative_lead_time_days,
                'unit_mass_kg': r.unit_mass_kg,
                'extended_mass_kg': r.extended_mass_kg,
                'supplier': r.supplier,
                'material': r.material,
            }
            for r in summary.rows
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True) + '\n'


def format_erp_bom_xml(summary: ERPBOMSummary) -> str:
    """Render indented BOM as ERP-compatible XML."""
    el_root = ET.Element(
        'IndentedBOM',
        {
            'schema': 'kenforma.erp_bom.v11',
            'rootPartNumber': summary.root_part_number,
            'totalCostUSD': f'{summary.total_bom_cost_usd:.2f}',
            'criticalPathDays': str(summary.critical_path_days),
        },
    )
    items_el = ET.SubElement(el_root, 'Items')
    for r in summary.rows:
        ET.SubElement(
            items_el,
            'Item',
            {
                'level': str(r.level),
                'findNumber': r.find_number,
                'partNumber': r.part_number,
                'revision': r.revision,
                'makeOrBuy': r.make_or_buy,
                'extendedQty': str(r.extended_qty),
                'extendedCostUSD': f'{r.extended_cost_usd:.2f}',
                'leadTimeDays': str(r.lead_time_days),
                'supplier': r.supplier,
            },
        ).text = r.description
    return ET.tostring(el_root, encoding='unicode', xml_declaration=True) + '\n'


def export_erp_bom_package(
    root: BOMNode,
    out_dir: str | Path,
    *,
    stem: str = 'erp_bom',
) -> ERPBOMExportPackage:
    """Write CSV, JSON, XML, and SHA-256 manifest files to ``out_dir``."""
    summary = rollup_erp_bom(root)
    dest = Path(out_dir)
    dest.mkdir(parents=True, exist_ok=True)

    csv_path = dest / f'{stem}.csv'
    json_path = dest / f'{stem}.json'
    xml_path = dest / f'{stem}.xml'
    manifest_path = dest / f'{stem}_manifest.json'

    csv_text = format_erp_bom_csv(summary)
    json_text = format_erp_bom_json(summary)
    xml_text = format_erp_bom_xml(summary)

    csv_path.write_text(csv_text, encoding='utf-8')
    json_path.write_text(json_text, encoding='utf-8')
    xml_path.write_text(xml_text, encoding='utf-8')

    digests = {
        csv_path.name: hashlib.sha256(csv_text.encode('utf-8')).hexdigest(),
        json_path.name: hashlib.sha256(json_text.encode('utf-8')).hexdigest(),
        xml_path.name: hashlib.sha256(xml_text.encode('utf-8')).hexdigest(),
    }
    manifest = {
        'schema': 'kenforma.erp_bom_manifest.v11',
        'root_part_number': summary.root_part_number,
        'total_line_items': summary.total_line_items,
        'total_bom_cost_usd': round(summary.total_bom_cost_usd, 2),
        'critical_path_days': summary.critical_path_days,
        'files': digests,
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + '\n', encoding='utf-8')

    return ERPBOMExportPackage(
        csv_path=csv_path,
        json_path=json_path,
        xml_path=xml_path,
        manifest_path=manifest_path,
        sha256_by_file=digests,
        summary=summary,
    )
