"""Multi-body sheet metal container with independent gauges, K-factors & cut-list (Sprint 95 Track 1).

Supports SolidWorks/NX-style multi-body sheet-metal parts where each body has
its own material, gauge thickness, bend radius, K-factor, and flange definitions,
producing per-body flat patterns and an aggregated manufacturing cut-list.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import csv
import io
import json
import math
from dataclasses import dataclass
from typing import Any, Sequence

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class BodyFlangeDef:
    """Single edge flange belonging to one sheet-metal body."""

    edge_name: str
    flange_length: Quantity
    bend_angle_deg: float = 90.0
    bend_radius_override: Quantity | None = None
    k_factor_override: float | None = None


@dataclass(frozen=True)
class SheetMetalBodySpec:
    """Independent sheet-metal body with its own gauge, material, and K-factor."""

    body_id: str
    material: str = 'CRS_1008'
    thickness: Quantity = 2.0 * mm
    bend_radius: Quantity = 3.0 * mm
    k_factor: float = 0.44
    base_width: Quantity = 120.0 * mm
    base_depth: Quantity = 80.0 * mm
    density_kg_m3: float = 7850.0
    quantity: int = 1
    flanges: tuple[BodyFlangeDef, ...] = ()


@dataclass(frozen=True)
class BodyFlatPattern:
    """Unfolded flat-pattern result for one sheet-metal body."""

    body_id: str
    material: str
    thickness_mm: float
    k_factor: float
    n_bends: int
    flat_bbox_width_mm: float
    flat_bbox_depth_mm: float
    flat_net_area_mm2: float
    unit_mass_kg: float
    total_mass_kg: float
    quantity: int


@dataclass(frozen=True)
class CutListItem:
    """Aggregated sheet-metal cut-list row grouped by body/material/gauge."""

    item_no: int
    body_ids: tuple[str, ...]
    material: str
    thickness_mm: float
    blank_width_mm: float
    blank_depth_mm: float
    n_bends_each: int
    quantity: int
    unit_mass_kg: float
    total_mass_kg: float


@dataclass(frozen=True)
class MultiBodySheetMetalReport:
    """Complete multi-body sheet-metal flat patterns and manufacturing cut-list."""

    part_name: str
    n_bodies: int
    total_quantity: int
    total_bends: int
    total_blank_area_mm2: float
    total_mass_kg: float
    distinct_gauges_mm: tuple[float, ...]
    distinct_materials: tuple[str, ...]
    flat_patterns: tuple[BodyFlatPattern, ...]
    cut_list: tuple[CutListItem, ...]


def unfold_sheet_metal_body(body: SheetMetalBodySpec) -> BodyFlatPattern:
    """Compute flat-pattern blank dimensions and mass for a single sheet-metal body."""
    t = _to_mm(body.thickness, 'thickness')
    r_def = _to_mm(body.bend_radius, 'bend_radius')
    w = _to_mm(body.base_width, 'base_width')
    d = _to_mm(body.base_depth, 'base_depth')

    if t <= 0.0 or r_def <= 0.0 or w <= 0.0 or d <= 0.0:
        raise ValueError(f'{body.body_id}: thickness, bend_radius, base_width, and base_depth must be positive')
    if not (0.1 <= body.k_factor <= 0.9):
        raise ValueError(f'{body.body_id}: k_factor must be in [0.1, 0.9]')
    if body.quantity < 1:
        raise ValueError(f'{body.body_id}: quantity must be >= 1')

    ext_left = 0.0
    ext_right = 0.0
    ext_front = 0.0
    ext_back = 0.0
    flange_area = 0.0

    for fl in body.flanges:
        fl_len = _to_mm(fl.flange_length, 'flange_length')
        r_b = _to_mm(fl.bend_radius_override, 'bend_radius_override') if fl.bend_radius_override is not None else r_def
        kf = fl.k_factor_override if fl.k_factor_override is not None else body.k_factor
        if fl_len <= 0.0 or not (5.0 <= fl.bend_angle_deg <= 175.0):
            raise ValueError(f'{body.body_id}/{fl.edge_name}: invalid flange_length or bend_angle_deg')
        ang = math.radians(fl.bend_angle_deg)
        ba = ang * (r_b + kf * t)
        bd = 2.0 * (r_b + t) * math.tan(0.5 * ang) - ba
        flat_ext = max(0.0, fl_len - bd)
        edge_key = fl.edge_name.lower()
        if 'left' in edge_key:
            ext_left = max(ext_left, flat_ext)
            flange_area += flat_ext * d
        elif 'right' in edge_key:
            ext_right = max(ext_right, flat_ext)
            flange_area += flat_ext * d
        elif 'front' in edge_key or 'south' in edge_key:
            ext_front = max(ext_front, flat_ext)
            flange_area += flat_ext * w
        else:
            ext_back = max(ext_back, flat_ext)
            flange_area += flat_ext * w

    flat_w = w + ext_left + ext_right
    flat_d = d + ext_front + ext_back
    net_area = w * d + flange_area
    unit_mass = (net_area * t) * 1e-9 * body.density_kg_m3

    return BodyFlatPattern(
        body_id=body.body_id,
        material=body.material,
        thickness_mm=t,
        k_factor=body.k_factor,
        n_bends=len(body.flanges),
        flat_bbox_width_mm=flat_w,
        flat_bbox_depth_mm=flat_d,
        flat_net_area_mm2=net_area,
        unit_mass_kg=unit_mass,
        total_mass_kg=unit_mass * body.quantity,
        quantity=body.quantity,
    )


def build_multibody_sheet_metal_report(
    part_name: str,
    bodies: Sequence[SheetMetalBodySpec],
) -> MultiBodySheetMetalReport:
    """Evaluate all independent sheet-metal bodies and generate a grouped cut-list."""
    if not bodies:
        raise ValueError('At least one SheetMetalBodySpec is required')

    seen_ids: set[str] = set()
    flats: list[BodyFlatPattern] = []
    for b in bodies:
        if b.body_id in seen_ids:
            raise ValueError(f'Duplicate body_id {b.body_id!r}')
        seen_ids.add(b.body_id)
        flats.append(unfold_sheet_metal_body(b))

    # Group identical blank geometry + material + gauge into cut-list rows
    groups: dict[tuple[Any, ...], list[BodyFlatPattern]] = {}
    for fp in flats:
        key = (
            fp.material,
            round(fp.thickness_mm, 3),
            round(fp.flat_bbox_width_mm, 2),
            round(fp.flat_bbox_depth_mm, 2),
            fp.n_bends,
        )
        groups.setdefault(key, []).append(fp)

    cut_list: list[CutListItem] = []
    for idx, (_, grp) in enumerate(groups.items(), start=1):
        first = grp[0]
        qty = sum(g.quantity for g in grp)
        cut_list.append(
            CutListItem(
                item_no=idx,
                body_ids=tuple(g.body_id for g in grp),
                material=first.material,
                thickness_mm=first.thickness_mm,
                blank_width_mm=first.flat_bbox_width_mm,
                blank_depth_mm=first.flat_bbox_depth_mm,
                n_bends_each=first.n_bends,
                quantity=qty,
                unit_mass_kg=first.unit_mass_kg,
                total_mass_kg=sum(g.total_mass_kg for g in grp),
            )
        )

    return MultiBodySheetMetalReport(
        part_name=part_name,
        n_bodies=len(flats),
        total_quantity=sum(f.quantity for f in flats),
        total_bends=sum(f.n_bends * f.quantity for f in flats),
        total_blank_area_mm2=sum(f.flat_net_area_mm2 * f.quantity for f in flats),
        total_mass_kg=sum(f.total_mass_kg for f in flats),
        distinct_gauges_mm=tuple(sorted({round(f.thickness_mm, 4) for f in flats})),
        distinct_materials=tuple(sorted({f.material for f in flats})),
        flat_patterns=tuple(flats),
        cut_list=tuple(cut_list),
    )


def export_cut_list_csv(report: MultiBodySheetMetalReport) -> str:
    """Serialize multi-body sheet-metal cut-list as RFC-4180 CSV."""
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator='\n')
    writer.writerow([
        'item_no', 'body_ids', 'material', 'thickness_mm',
        'blank_width_mm', 'blank_depth_mm', 'n_bends_each',
        'quantity', 'unit_mass_kg', 'total_mass_kg',
    ])
    for item in report.cut_list:
        writer.writerow([
            item.item_no, ';'.join(item.body_ids), item.material,
            f'{item.thickness_mm:.3f}', f'{item.blank_width_mm:.2f}',
            f'{item.blank_depth_mm:.2f}', item.n_bends_each,
            item.quantity, f'{item.unit_mass_kg:.4f}', f'{item.total_mass_kg:.4f}',
        ])
    return buf.getvalue()


def export_cut_list_json(report: MultiBodySheetMetalReport) -> str:
    """Serialize multi-body sheet-metal report as canonical JSON."""
    payload = {
        'part_name': report.part_name,
        'n_bodies': report.n_bodies,
        'total_quantity': report.total_quantity,
        'total_bends': report.total_bends,
        'total_mass_kg': round(report.total_mass_kg, 4),
        'distinct_gauges_mm': list(report.distinct_gauges_mm),
        'distinct_materials': list(report.distinct_materials),
        'cut_list': [
            {
                'item_no': c.item_no,
                'body_ids': list(c.body_ids),
                'material': c.material,
                'thickness_mm': c.thickness_mm,
                'blank_width_mm': round(c.blank_width_mm, 3),
                'blank_depth_mm': round(c.blank_depth_mm, 3),
                'n_bends_each': c.n_bends_each,
                'quantity': c.quantity,
                'total_mass_kg': round(c.total_mass_kg, 4),
            }
            for c in report.cut_list
        ],
    }
    return json.dumps(payload, indent=2, sort_keys=True) + '\n'
