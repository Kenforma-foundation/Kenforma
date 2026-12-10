"""Live OCC B-Rep Supplier RFQ package: billet weight, buy-to-fly & cost breaks.

Extracts finished part volume, surface area, and bounding billet envelope from
a live OCC B-Rep solid, computes buy-to-fly ratio, recommends CNC/sheet-metal
routing, generates quantity cost breaks, and emits a SHA-256 signed JSON +
Markdown Supplier RFQ package. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class BilletMaterialSpec:
    name: str
    density_kg_m3: float
    raw_cost_usd_per_kg: float
    machinability_factor: float = 1.0  # >1.0 = slower to machine (e.g., Ti, Inconel)


AL_6061_BILLET = BilletMaterialSpec("Al-6061-T6", 2700.0, 9.5, 1.0)
TI_64_BILLET = BilletMaterialSpec("Ti-6Al-4V", 4430.0, 68.0, 2.8)


@dataclass(frozen=True)
class QtyCostBreak:
    quantity: int
    unit_material_usd: float
    unit_machining_usd: float
    unit_setup_amortized_usd: float
    unit_total_usd: float
    extended_total_usd: float


@dataclass(frozen=True)
class SupplierRFQPackage:
    part_number: str
    revision: str
    material_name: str
    bbox_mm: tuple[float, float, float]
    billet_mm: tuple[float, float, float]
    finished_mass_kg: float
    billet_mass_kg: float
    buy_to_fly_ratio: float
    recommended_process: str
    lead_time_days: int
    cost_breaks: tuple[QtyCostBreak, ...]
    package_sha256: str
    markdown_summary: str


def build_rfq_package_from_metrics(
    part_number: str,
    volume_mm3: float,
    surface_area_mm2: float,
    bbox_dims_mm: tuple[float, float, float],
    *,
    revision: str = "A",
    material: BilletMaterialSpec = AL_6061_BILLET,
    stock_allowance_mm: float = 4.0,
    shop_rate_usd_per_hr: float = 115.0,
    quantities: Sequence[int] = (1, 10, 50, 250),
) -> SupplierRFQPackage:
    """Compute billet sizing, buy-to-fly, routing, qty breaks & signed RFQ."""
    if volume_mm3 <= 0.0 or surface_area_mm2 <= 0.0:
        raise ValueError("volume_mm3 and surface_area_mm2 must be positive")
    lx, ly, lz = (max(float(d), 0.5) for d in bbox_dims_mm)
    billet = (lx + stock_allowance_mm, ly + stock_allowance_mm, lz + stock_allowance_mm)
    billet_vol_mm3 = billet[0] * billet[1] * billet[2]

    finished_mass = volume_mm3 * 1e-9 * material.density_kg_m3
    billet_mass = billet_vol_mm3 * 1e-9 * material.density_kg_m3
    btf = billet_mass / max(finished_mass, 1e-9)

    min_dim = min(lx, ly, lz)
    if min_dim <= 3.5 and btf < 2.2:
        process = "Laser-Cut + CNC Press Brake Sheet Metal"
        setup_usd = 180.0
        lead_days = 7
    elif btf >= 4.0:
        process = "5-Axis Simultaneous CNC Hog-Out"
        setup_usd = 650.0
        lead_days = 15
    else:
        process = "3-Axis + Indexed 4th-Axis CNC Milling"
        setup_usd = 350.0
        lead_days = 10

    removed_cm3 = max((billet_vol_mm3 - volume_mm3) * 1e-3, 1.0)
    mrr_cm3_per_min = 18.0 / material.machinability_factor
    rough_hr = (removed_cm3 / mrr_cm3_per_min) / 60.0
    finish_hr = (surface_area_mm2 * 1e-4) * 0.03 * material.machinability_factor
    base_mach_usd = (rough_hr + finish_hr + 0.15) * shop_rate_usd_per_hr
    base_mat_usd = billet_mass * material.raw_cost_usd_per_kg

    breaks: list[QtyCostBreak] = []
    for qty in quantities:
        q = max(int(qty), 1)
        # Learning-curve & batch-material discount
        discount = max(0.62, 1.0 - 0.06 * (q ** 0.35 - 1.0))
        u_mat = round(base_mat_usd * (0.92 if q >= 50 else 1.0), 2)
        u_mach = round(base_mach_usd * discount, 2)
        u_setup = round(setup_usd / q, 2)
        u_tot = round(u_mat + u_mach + u_setup, 2)
        breaks.append(
            QtyCostBreak(
                quantity=q,
                unit_material_usd=u_mat,
                unit_machining_usd=u_mach,
                unit_setup_amortized_usd=u_setup,
                unit_total_usd=u_tot,
                extended_total_usd=round(u_tot * q, 2),
            )
        )

    canonical = {
        "part_number": part_number,
        "revision": revision,
        "material": material.name,
        "bbox_mm": [round(lx, 3), round(ly, 3), round(lz, 3)],
        "finished_mass_kg": round(finished_mass, 5),
        "billet_mass_kg": round(billet_mass, 5),
        "buy_to_fly_ratio": round(btf, 3),
        "process": process,
        "breaks": [(b.quantity, b.unit_total_usd) for b in breaks],
    }
    sha = hashlib.sha256(
        json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    lines = [
        f"# Supplier RFQ Package — {part_number} Rev {revision}",
        f"- **Material:** {material.name}",
        f"- **Recommended Process:** {process} (Lead time: {lead_days} days)",
        f"- **Finished Mass:** {finished_mass:.3f} kg | **Billet Mass:** {billet_mass:.3f} kg | **Buy-to-Fly:** {btf:.2f}x",
        f"- **Package SHA-256:** `{sha}`",
        "",
        "| Qty | Unit USD | Extended USD |",
        "|---:|---:|---:|",
    ]
    for br in breaks:
        lines.append(f"| {br.quantity} | ${br.unit_total_usd:.2f} | ${br.extended_total_usd:.2f} |")

    return SupplierRFQPackage(
        part_number=part_number,
        revision=revision,
        material_name=material.name,
        bbox_mm=(lx, ly, lz),
        billet_mm=billet,
        finished_mass_kg=finished_mass,
        billet_mass_kg=billet_mass,
        buy_to_fly_ratio=btf,
        recommended_process=process,
        lead_time_days=lead_days,
        cost_breaks=tuple(breaks),
        package_sha256=sha,
        markdown_summary="\n".join(lines),
    )


def generate_brep_supplier_rfq(
    shape: Any,
    part_number: str,
    *,
    revision: str = "A",
    material: BilletMaterialSpec = AL_6061_BILLET,
    quantities: Sequence[int] = (1, 10, 50, 250),
) -> SupplierRFQPackage:
    """Extract live OCC B-Rep volume, area, and envelope -> signed Supplier RFQ."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    return build_rfq_package_from_metrics(
        part_number=part_number,
        volume_mm3=float(vprops.Mass()),
        surface_area_mm2=float(sprops.Mass()),
        bbox_dims_mm=(float(xmax - xmin), float(ymax - ymin), float(zmax - zmin)),
        revision=revision,
        material=material,
        quantities=quantities,
    )
