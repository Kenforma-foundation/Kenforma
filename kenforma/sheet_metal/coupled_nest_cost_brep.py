"""Live OCC Sheet-Metal 2D Bottom-Left-Fill Nesting & Laser-Cut Unit Cost Engine.

Extracts flat blank rectangles directly from live OCC sheet-metal bodies (or
explicit blank specs), packs them onto standard stock sheets using deterministic
shelf/bottom-left-fill nesting with kerf & margin clearances, and computes:
  - Sheet count, material utilization %, scrap %
  - Total laser cut perimeter, pierce count & cycle time (min)
  - Material + laser cutting unit cost ($/part)
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class SheetBlankItem:
    """Single 2D unfolded sheet-metal blank to be nested."""

    part_id: str
    width_mm: float
    height_mm: float
    quantity: int = 1
    thickness_mm: float = 2.0
    perimeter_mm: float | None = None
    pierce_count: int = 1

    def __post_init__(self) -> None:
        if self.width_mm <= 0.0 or self.height_mm <= 0.0 or self.quantity < 1:
            raise ValueError('Blank width, height must be > 0 and quantity >= 1.')
        if self.thickness_mm <= 0.0:
            raise ValueError('thickness_mm must be > 0.')

    @property
    def effective_perimeter_mm(self) -> float:
        return self.perimeter_mm if self.perimeter_mm is not None else 2.0 * (self.width_mm + self.height_mm)


@dataclass(frozen=True)
class SheetNestCostSpec:
    """Stock sheet dimensions, kerf clearance & laser shop-rate parameters."""

    sheet_width_mm: float = 1220.0
    sheet_height_mm: float = 2440.0
    edge_margin_mm: float = 10.0
    part_gap_kerf_mm: float = 3.0
    allow_90deg_rotation: bool = True
    sheet_cost_usd: float = 85.0
    laser_speed_mm_per_s: float = 65.0
    pierce_time_s: float = 0.6
    laser_rate_usd_per_hr: float = 120.0

    def __post_init__(self) -> None:
        if self.sheet_width_mm <= 2.0 * self.edge_margin_mm or self.sheet_height_mm <= 2.0 * self.edge_margin_mm:
            raise ValueError('Stock sheet dimensions must exceed 2 * edge_margin_mm.')
        if self.laser_speed_mm_per_s <= 0.0:
            raise ValueError('laser_speed_mm_per_s must be > 0.')


@dataclass(frozen=True)
class PlacedBlank:
    """Single placed blank instance on a stock sheet."""

    part_id: str
    sheet_index: int
    x_mm: float
    y_mm: float
    width_mm: float
    height_mm: float
    rotated_90: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CoupledNestCostResult:
    """2D nesting layout, utilization %, laser cycle time & unit cost report."""

    total_parts: int
    sheets_used: int
    utilization_pct: float
    scrap_pct: float
    total_cut_length_m: float
    total_pierces: int
    laser_time_min: float
    material_cost_usd: float
    cutting_cost_usd: float
    total_cost_usd: float
    unit_cost_usd: float
    placements: tuple[PlacedBlank, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['placements'] = [p.to_dict() for p in self.placements]
        return data


def extract_blank_from_occ_sheet_body(
    shape: Any,
    *,
    part_id: str = 'SM-Part',
    quantity: int = 1,
) -> SheetBlankItem:
    """Extract flat blank bounding rectangle, thickness & cut perimeter from OCC solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([max(xmax - xmin, 1e-3), max(ymax - ymin, 1e-3), max(zmax - zmin, 1e-3)])
    thickness, width, height = dims[0], dims[1], dims[2]

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    # Approximate total outer + inner cut perimeter from edge area / thickness
    edge_area = max(float(sp.Mass()) - 2.0 * width * height, 2.0 * (width + height) * thickness)
    perim = max(edge_area / max(thickness, 1e-3), 2.0 * (width + height))

    return SheetBlankItem(
        part_id=part_id,
        width_mm=round(width, 3),
        height_mm=round(height, 3),
        quantity=quantity,
        thickness_mm=round(thickness, 3),
        perimeter_mm=round(perim, 3),
    )


def _blank_sort_key(item: tuple[SheetBlankItem, float, float]) -> tuple[float, float, str]:
    return (-max(item[1], item[2]), -item[1] * item[2], item[0].part_id)


def nest_and_cost_blanks(
    blanks: Sequence[SheetBlankItem],
    spec: SheetNestCostSpec | None = None,
) -> CoupledNestCostResult:
    """Nest 2D sheet-metal blanks via shelf bottom-left-fill & compute laser cost."""
    if not blanks:
        raise ValueError('blanks must be non-empty.')
    cfg = spec or SheetNestCostSpec()
    usable_w = cfg.sheet_width_mm - 2.0 * cfg.edge_margin_mm
    usable_h = cfg.sheet_height_mm - 2.0 * cfg.edge_margin_mm
    gap = cfg.part_gap_kerf_mm

    expanded: list[tuple[SheetBlankItem, float, float]] = []
    for b in blanks:
        for _ in range(b.quantity):
            expanded.append((b, b.width_mm, b.height_mm))
    expanded.sort(key=_blank_sort_key)

    placements: list[PlacedBlank] = []
    sheet_idx = 0
    cursor_x = cfg.edge_margin_mm
    cursor_y = cfg.edge_margin_mm
    shelf_h = 0.0

    for item, bw, bh in expanded:
        w, h, rot = bw, bh, False
        if cfg.allow_90deg_rotation and h > w and h <= usable_w and w <= usable_h:
            w, h, rot = bh, bw, True
        if w > usable_w or h > usable_h:
            if cfg.allow_90deg_rotation and bh <= usable_w and bw <= usable_h:
                w, h, rot = bh, bw, not rot
            else:
                raise ValueError(f'Blank {item.part_id!r} ({bw}x{bh} mm) exceeds usable sheet size.')

        if cursor_x + w > cfg.sheet_width_mm - cfg.edge_margin_mm + 1e-6:
            cursor_x = cfg.edge_margin_mm
            cursor_y += shelf_h + gap
            shelf_h = 0.0
        if cursor_y + h > cfg.sheet_height_mm - cfg.edge_margin_mm + 1e-6:
            sheet_idx += 1
            cursor_x = cfg.edge_margin_mm
            cursor_y = cfg.edge_margin_mm
            shelf_h = 0.0

        placements.append(
            PlacedBlank(
                part_id=item.part_id,
                sheet_index=sheet_idx,
                x_mm=round(cursor_x, 3),
                y_mm=round(cursor_y, 3),
                width_mm=round(w, 3),
                height_mm=round(h, 3),
                rotated_90=rot,
            )
        )
        cursor_x += w + gap
        shelf_h = max(shelf_h, h)

    sheets_used = sheet_idx + 1
    total_part_area = sum(p.width_mm * p.height_mm for p in placements)
    total_sheet_area = sheets_used * cfg.sheet_width_mm * cfg.sheet_height_mm
    util_pct = 100.0 * total_part_area / max(total_sheet_area, 1e-6)

    total_cut_mm = sum(b.effective_perimeter_mm * b.quantity for b in blanks)
    total_pierces = sum(b.pierce_count * b.quantity for b in blanks)
    laser_time_s = total_cut_mm / cfg.laser_speed_mm_per_s + total_pierces * cfg.pierce_time_s
    laser_time_min = laser_time_s / 60.0

    mat_cost = sheets_used * cfg.sheet_cost_usd
    cut_cost = (laser_time_min / 60.0) * cfg.laser_rate_usd_per_hr
    tot_cost = mat_cost + cut_cost
    n_parts = len(placements)

    return CoupledNestCostResult(
        total_parts=n_parts,
        sheets_used=sheets_used,
        utilization_pct=round(util_pct, 2),
        scrap_pct=round(max(0.0, 100.0 - util_pct), 2),
        total_cut_length_m=round(total_cut_mm * 1e-3, 3),
        total_pierces=total_pierces,
        laser_time_min=round(laser_time_min, 3),
        material_cost_usd=round(mat_cost, 2),
        cutting_cost_usd=round(cut_cost, 2),
        total_cost_usd=round(tot_cost, 2),
        unit_cost_usd=round(tot_cost / max(n_parts, 1), 2),
        placements=tuple(placements),
    )
