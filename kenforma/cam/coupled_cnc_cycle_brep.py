"""Live OCC B-Rep CNC cycle time, Taylor tool wear & shop-rate cost estimator.

Extracts billet-minus-part material removal volume (MRR volume), finished
surface area, and internal bore/pocket counts from a live OCC B-Rep solid and
computes roughing/finishing/drilling cycle time, Taylor tool-life fraction, and
shop-rate manufacturing cost. All OCC imports are strictly lazy.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class MachiningParams:
    material_name: str = "Al-6061-T6"
    roughing_mrr_cm3_per_min: float = 35.0
    finishing_area_cm2_per_min: float = 45.0
    drill_cycle_min_per_hole: float = 0.35
    tool_change_min: float = 0.25
    taylor_tool_life_min: float = 600.0
    tool_cost_usd: float = 42.0
    shop_rate_usd_per_hr: float = 110.0
    setup_time_min: float = 30.0
    stock_allowance_mm: float = 4.0


def resolve_machining_params(material: Any) -> MachiningParams:
    """Resolve material-specific CNC machining parameters from a Part.material or name."""
    if material is None:
        return MachiningParams()
    if isinstance(material, MachiningParams):
        return material
    raw = str(getattr(material, "name", material)).strip()
    low = raw.lower()
    if "inconel" in low or "718" in low:
        return MachiningParams(
            material_name=raw or "Inconel-718",
            roughing_mrr_cm3_per_min=4.5,
            finishing_area_cm2_per_min=8.0,
            drill_cycle_min_per_hole=1.10,
            taylor_tool_life_min=35.0,
            tool_cost_usd=78.0,
        )
    if "titanium" in low or "ti-6al" in low or "ti6al" in low or "ti64" in low:
        return MachiningParams(
            material_name=raw or "Ti-6Al-4V",
            roughing_mrr_cm3_per_min=8.0,
            finishing_area_cm2_per_min=14.0,
            drill_cycle_min_per_hole=0.85,
            taylor_tool_life_min=60.0,
            tool_cost_usd=68.0,
        )
    if "stainless" in low or "304" in low or "316" in low:
        return MachiningParams(
            material_name=raw or "Stainless-304",
            roughing_mrr_cm3_per_min=10.0,
            finishing_area_cm2_per_min=18.0,
            drill_cycle_min_per_hole=0.70,
            taylor_tool_life_min=75.0,
            tool_cost_usd=58.0,
        )
    if "steel" in low or "4130" in low or "4140" in low or "1018" in low:
        return MachiningParams(
            material_name=raw or "Steel-4130",
            roughing_mrr_cm3_per_min=14.0,
            finishing_area_cm2_per_min=22.0,
            drill_cycle_min_per_hole=0.60,
            taylor_tool_life_min=120.0,
            tool_cost_usd=52.0,
        )
    if "cfrp" in low or "carbon" in low:
        return MachiningParams(
            material_name=raw or "CFRP",
            roughing_mrr_cm3_per_min=24.0,
            finishing_area_cm2_per_min=32.0,
            drill_cycle_min_per_hole=0.45,
            taylor_tool_life_min=180.0,
            tool_cost_usd=95.0,
        )
    if "7075" in low:
        return MachiningParams(
            material_name=raw or "Al-7075-T6",
            roughing_mrr_cm3_per_min=30.0,
            finishing_area_cm2_per_min=42.0,
            taylor_tool_life_min=480.0,
        )
    return MachiningParams(material_name=raw or "Al-6061-T6")


@dataclass(frozen=True)
class CNCCycleCostResult:
    material_name: str
    part_volume_cm3: float
    removed_volume_cm3: float
    surface_area_cm2: float
    hole_count: int
    roughing_min: float
    finishing_min: float
    drilling_min: float
    total_cycle_min: float
    tool_wear_fraction: float
    tool_wear_cost_usd: float
    machining_cost_usd: float
    total_unit_cost_usd: float


def estimate_cnc_cycle_cost(
    part_volume_mm3: float,
    billet_volume_mm3: float,
    surface_area_mm2: float,
    hole_count: int,
    *,
    batch_size: int = 10,
    params: MachiningParams | None = None,
) -> CNCCycleCostResult:
    """Compute roughing/finishing/drilling cycle time, Taylor tool wear & cost."""
    if part_volume_mm3 <= 0.0 or billet_volume_mm3 < part_volume_mm3 or surface_area_mm2 <= 0.0:
        raise ValueError("Invalid part/billet volume or surface area")
    cfg = params or MachiningParams()
    qty = max(int(batch_size), 1)

    part_cm3 = part_volume_mm3 * 1e-3
    removed_cm3 = max((billet_volume_mm3 - part_volume_mm3) * 1e-3, 0.5)
    area_cm2 = surface_area_mm2 * 1e-2

    rough_min = removed_cm3 / cfg.roughing_mrr_cm3_per_min
    finish_min = area_cm2 / cfg.finishing_area_cm2_per_min
    drill_min = max(hole_count, 0) * cfg.drill_cycle_min_per_hole
    n_tools = 2 + (1 if hole_count > 0 else 0)
    total_min = rough_min + finish_min + drill_min + n_tools * cfg.tool_change_min

    wear_frac = (rough_min + 0.5 * finish_min) / max(cfg.taylor_tool_life_min, 1.0)
    wear_usd = wear_frac * cfg.tool_cost_usd
    mach_usd = (total_min / 60.0) * cfg.shop_rate_usd_per_hr
    setup_amort_usd = ((cfg.setup_time_min / 60.0) * cfg.shop_rate_usd_per_hr) / qty
    total_usd = mach_usd + wear_usd + setup_amort_usd

    return CNCCycleCostResult(
        material_name=cfg.material_name,
        part_volume_cm3=part_cm3,
        removed_volume_cm3=removed_cm3,
        surface_area_cm2=area_cm2,
        hole_count=hole_count,
        roughing_min=rough_min,
        finishing_min=finish_min,
        drilling_min=drill_min,
        total_cycle_min=total_min,
        tool_wear_fraction=wear_frac,
        tool_wear_cost_usd=wear_usd,
        machining_cost_usd=mach_usd,
        total_unit_cost_usd=total_usd,
    )


def analyze_brep_cnc_cycle_cost(
    shape: Any,
    *,
    batch_size: int = 10,
    params: MachiningParams | None = None,
) -> CNCCycleCostResult:
    """Extract MRR volume, surface area, and bore count from OCC B-Rep -> cycle cost."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    cfg = params or MachiningParams()
    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    billet_vol = (
        (xmax - xmin + cfg.stock_allowance_mm)
        * (ymax - ymin + cfg.stock_allowance_mm)
        * (zmax - zmin + cfg.stock_allowance_mm)
    )

    seen_holes: set[tuple[float, float]] = set()
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Cylinder and face.Orientation() == TopAbs_REVERSED:
            loc = surf.Cylinder().Location()
            seen_holes.add((round(float(loc.X()), 2), round(float(loc.Y()), 2)))
        exp.Next()

    return estimate_cnc_cycle_cost(
        part_volume_mm3=float(vprops.Mass()),
        billet_volume_mm3=float(billet_vol),
        surface_area_mm2=float(sprops.Mass()),
        hole_count=len(seen_holes),
        batch_size=batch_size,
        params=cfg,
    )
