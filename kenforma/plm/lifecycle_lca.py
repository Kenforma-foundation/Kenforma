"""ISO 14040 lifecycle embodied carbon LCA, EoL disassembly & CBAM sensitivity.

Pure-Python PLM sustainability analyzer computing cradle-to-gate (A1-A3),
transport (A4), end-of-life (C1-C4) and avoided-burden (Module D) CO2e
emissions, recycled-content credits, disassembly recyclability scoring, and
EU CBAM carbon-price sensitivity.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple


@dataclass(frozen=True)
class MaterialLciFactor:
    material_key: str
    label: str
    virgin_ef_kgco2e_per_kg: float
    recycled_ef_kgco2e_per_kg: float
    eol_recovery_rate: float
    landfill_ef_kgco2e_per_kg: float
    cbam_covered: bool


MATERIAL_LCI_DB: Dict[str, MaterialLciFactor] = {
    "aluminum_6061": MaterialLciFactor("aluminum_6061", "Aluminum 6061-T6", 11.5, 1.4, 0.90, 0.02, True),
    "steel_carbon": MaterialLciFactor("steel_carbon", "Carbon Steel (A36/1018)", 2.1, 0.45, 0.88, 0.02, True),
    "stainless_304": MaterialLciFactor("stainless_304", "Stainless Steel 304", 4.8, 1.2, 0.85, 0.02, True),
    "titanium_ti6al4v": MaterialLciFactor("titanium_ti6al4v", "Titanium Ti-6Al-4V", 36.0, 9.5, 0.65, 0.02, False),
    "copper_c110": MaterialLciFactor("copper_c110", "Copper C11000", 4.1, 0.9, 0.90, 0.02, False),
    "abs_plastic": MaterialLciFactor("abs_plastic", "ABS Thermoplastic", 3.6, 1.1, 0.40, 0.08, False),
    "pa66_gf30": MaterialLciFactor("pa66_gf30", "PA66-GF30 Nylon", 6.8, 2.5, 0.25, 0.09, False),
    "cfrp_epoxy": MaterialLciFactor("cfrp_epoxy", "CFRP Epoxy Composite", 24.0, 14.0, 0.10, 0.12, False),
    "glass_float": MaterialLciFactor("glass_float", "Float Glass", 1.1, 0.45, 0.75, 0.02, False),
}

TRANSPORT_EF_KGCO2E_PER_TONNE_KM: Dict[str, float] = {
    "sea": 0.016,
    "rail": 0.028,
    "truck": 0.096,
    "air": 0.602,
}


@dataclass(frozen=True)
class BomLcaItem:
    part_id: str
    name: str
    material_key: str
    mass_kg: float
    recycled_content_frac: float = 0.0
    process_energy_kwh: float = 0.0
    grid_ef_kg_per_kwh: float = 0.40
    transport_km: float = 500.0
    transport_mode: str = "truck"
    fastener_count: int = 2
    disassembly_time_min: float = 1.0
    separable: bool = True
    eol_pathway: str = "recycle"


@dataclass(frozen=True)
class ItemLcaResult:
    part_id: str
    name: str
    material_key: str
    mass_kg: float
    raw_material_kgco2e: float
    virgin_baseline_kgco2e: float
    recycled_credit_kgco2e: float
    manufacturing_kgco2e: float
    transport_kgco2e: float
    eol_disposal_kgco2e: float
    module_d_credit_kgco2e: float
    cradle_to_gate_kgco2e: float
    net_lifecycle_kgco2e: float
    recoverable_mass_kg: float
    cbam_covered: bool


@dataclass(frozen=True)
class DisassemblySummary:
    total_mass_kg: float
    recoverable_mass_kg: float
    recyclability_rate: float
    total_fasteners: int
    total_disassembly_time_min: float
    separable_mass_fraction: float
    grade: str


@dataclass(frozen=True)
class CbamSensitivityRow:
    carbon_price_eur_per_t: float
    domestic_price_eur_per_t: float
    free_allocation_frac: float
    covered_emissions_tco2e: float
    cbam_liability_eur: float
    cost_delta_eur_per_kg: float


@dataclass(frozen=True)
class LifecycleLcaReport:
    product_name: str
    items: Tuple[ItemLcaResult, ...]
    total_mass_kg: float
    raw_material_kgco2e: float
    manufacturing_kgco2e: float
    transport_kgco2e: float
    eol_disposal_kgco2e: float
    module_d_credit_kgco2e: float
    cradle_to_gate_kgco2e: float
    net_lifecycle_kgco2e: float
    virgin_baseline_kgco2e: float
    recycled_savings_pct: float
    disassembly: DisassemblySummary
    cbam_sensitivity: Tuple[CbamSensitivityRow, ...] = field(default_factory=tuple)

    def to_dict(self) -> Dict[str, object]:
        return {
            "product_name": self.product_name,
            "total_mass_kg": round(self.total_mass_kg, 4),
            "cradle_to_gate_kgco2e": round(self.cradle_to_gate_kgco2e, 4),
            "net_lifecycle_kgco2e": round(self.net_lifecycle_kgco2e, 4),
            "recycled_savings_pct": round(self.recycled_savings_pct, 2),
            "recyclability_rate": round(self.disassembly.recyclability_rate, 4),
            "disassembly_grade": self.disassembly.grade,
            "cbam_scenarios": len(self.cbam_sensitivity),
        }

    def to_markdown(self) -> str:
        lines = [
            f"# ISO 14040 LCA Report: {self.product_name}",
            f"- Total mass: {self.total_mass_kg:.2f} kg",
            f"- Cradle-to-gate (A1-A3): {self.cradle_to_gate_kgco2e:.2f} kg CO2e",
            f"- Net lifecycle (incl. Module D): {self.net_lifecycle_kgco2e:.2f} kg CO2e",
            f"- Recycled-content savings vs virgin: {self.recycled_savings_pct:.1f}%",
            f"- Disassembly recyclability: {self.disassembly.recyclability_rate * 100.0:.1f}% (Grade {self.disassembly.grade})",
        ]
        return "\n".join(lines)


def _lookup_material(material_key: str, custom_db: Optional[Dict[str, MaterialLciFactor]]) -> MaterialLciFactor:
    if custom_db and material_key in custom_db:
        return custom_db[material_key]
    if material_key in MATERIAL_LCI_DB:
        return MATERIAL_LCI_DB[material_key]
    raise KeyError(f"Unknown material_key {material_key!r}")


def evaluate_bom_item(
    item: BomLcaItem,
    custom_db: Optional[Dict[str, MaterialLciFactor]] = None,
    include_module_d: bool = True,
) -> ItemLcaResult:
    if item.mass_kg <= 0.0:
        raise ValueError(f"mass_kg must be positive for {item.part_id!r}")
    if not (0.0 <= item.recycled_content_frac <= 1.0):
        raise ValueError("recycled_content_frac must be in [0, 1]")
    if item.process_energy_kwh < 0.0 or item.grid_ef_kg_per_kwh < 0.0 or item.transport_km < 0.0:
        raise ValueError("energy, grid_ef, and transport_km must be non-negative")
    if item.transport_mode not in TRANSPORT_EF_KGCO2E_PER_TONNE_KM:
        raise ValueError(f"Unknown transport_mode {item.transport_mode!r}")
    if item.eol_pathway not in ("recycle", "landfill", "incinerate"):
        raise ValueError(f"Unknown eol_pathway {item.eol_pathway!r}")

    mat = _lookup_material(item.material_key, custom_db)
    r = item.recycled_content_frac
    blended_ef = (1.0 - r) * mat.virgin_ef_kgco2e_per_kg + r * mat.recycled_ef_kgco2e_per_kg
    raw_co2 = item.mass_kg * blended_ef
    virgin_co2 = item.mass_kg * mat.virgin_ef_kgco2e_per_kg
    recycled_credit = virgin_co2 - raw_co2
    mfg_co2 = item.process_energy_kwh * item.grid_ef_kg_per_kwh
    transport_co2 = (item.mass_kg / 1000.0) * item.transport_km * TRANSPORT_EF_KGCO2E_PER_TONNE_KM[item.transport_mode]

    if item.eol_pathway == "recycle" and item.separable:
        rec_mass = item.mass_kg * mat.eol_recovery_rate
        landfill_mass = item.mass_kg - rec_mass
        eol_disposal = landfill_mass * mat.landfill_ef_kgco2e_per_kg
        avoided_per_kg = max(0.0, mat.virgin_ef_kgco2e_per_kg - mat.recycled_ef_kgco2e_per_kg)
        # Avoid double-counting recycled input already credited at A1: net secondary output factor (1 - r).
        module_d = -(rec_mass * (1.0 - r) * avoided_per_kg) if include_module_d else 0.0
    elif item.eol_pathway == "incinerate":
        rec_mass = 0.0
        eol_disposal = item.mass_kg * (mat.landfill_ef_kgco2e_per_kg * 3.0)
        module_d = 0.0
    else:
        rec_mass = 0.0
        eol_disposal = item.mass_kg * mat.landfill_ef_kgco2e_per_kg
        module_d = 0.0

    c2g = raw_co2 + mfg_co2
    net = c2g + transport_co2 + eol_disposal + module_d
    return ItemLcaResult(
        part_id=item.part_id,
        name=item.name,
        material_key=item.material_key,
        mass_kg=item.mass_kg,
        raw_material_kgco2e=raw_co2,
        virgin_baseline_kgco2e=virgin_co2,
        recycled_credit_kgco2e=recycled_credit,
        manufacturing_kgco2e=mfg_co2,
        transport_kgco2e=transport_co2,
        eol_disposal_kgco2e=eol_disposal,
        module_d_credit_kgco2e=module_d,
        cradle_to_gate_kgco2e=c2g,
        net_lifecycle_kgco2e=net,
        recoverable_mass_kg=rec_mass,
        cbam_covered=mat.cbam_covered,
    )


def _grade_recyclability(rate: float, time_min: float) -> str:
    penalty = 0.05 if time_min > 30.0 else 0.0
    score = max(0.0, rate - penalty)
    if score >= 0.85:
        return "A"
    if score >= 0.70:
        return "B"
    if score >= 0.55:
        return "C"
    if score >= 0.35:
        return "D"
    return "F"


def evaluate_cbam_sensitivity(
    covered_kgco2e: float,
    total_mass_kg: float,
    carbon_prices_eur_per_t: Sequence[float] = (50.0, 90.0, 150.0),
    domestic_price_eur_per_t: float = 0.0,
    free_allocation_frac: float = 0.0,
) -> Tuple[CbamSensitivityRow, ...]:
    if not (0.0 <= free_allocation_frac <= 1.0):
        raise ValueError("free_allocation_frac must be in [0, 1]")
    covered_t = max(0.0, covered_kgco2e) / 1000.0
    rows: List[CbamSensitivityRow] = []
    for price in carbon_prices_eur_per_t:
        if price < 0.0:
            raise ValueError("carbon_price_eur_per_t must be non-negative")
        net_price = max(0.0, price - domestic_price_eur_per_t)
        liability = covered_t * (1.0 - free_allocation_frac) * net_price
        delta_per_kg = liability / total_mass_kg if total_mass_kg > 0.0 else 0.0
        rows.append(
            CbamSensitivityRow(
                carbon_price_eur_per_t=float(price),
                domestic_price_eur_per_t=float(domestic_price_eur_per_t),
                free_allocation_frac=float(free_allocation_frac),
                covered_emissions_tco2e=covered_t,
                cbam_liability_eur=liability,
                cost_delta_eur_per_kg=delta_per_kg,
            )
        )
    return tuple(rows)


def evaluate_lifecycle_lca(
    product_name: str,
    items: Sequence[BomLcaItem],
    custom_db: Optional[Dict[str, MaterialLciFactor]] = None,
    include_module_d: bool = True,
    cbam_prices_eur_per_t: Sequence[float] = (50.0, 90.0, 150.0),
    domestic_carbon_price_eur_per_t: float = 0.0,
    free_allocation_frac: float = 0.0,
) -> LifecycleLcaReport:
    if not items:
        raise ValueError("At least one BomLcaItem is required")

    results = tuple(evaluate_bom_item(it, custom_db=custom_db, include_module_d=include_module_d) for it in items)
    total_mass = sum(r.mass_kg for r in results)
    raw_total = sum(r.raw_material_kgco2e for r in results)
    mfg_total = sum(r.manufacturing_kgco2e for r in results)
    tr_total = sum(r.transport_kgco2e for r in results)
    eol_total = sum(r.eol_disposal_kgco2e for r in results)
    mod_d_total = sum(r.module_d_credit_kgco2e for r in results)
    c2g_total = raw_total + mfg_total
    net_total = sum(r.net_lifecycle_kgco2e for r in results)
    virgin_total = sum(r.virgin_baseline_kgco2e for r in results)
    savings_pct = ((virgin_total - raw_total) / virgin_total * 100.0) if virgin_total > 0.0 else 0.0

    rec_mass = sum(r.recoverable_mass_kg for r in results)
    rec_rate = rec_mass / total_mass
    sep_mass = sum(it.mass_kg for it in items if it.separable)
    total_fasteners = sum(it.fastener_count for it in items)
    total_time = sum(it.disassembly_time_min for it in items)
    disassembly = DisassemblySummary(
        total_mass_kg=total_mass,
        recoverable_mass_kg=rec_mass,
        recyclability_rate=rec_rate,
        total_fasteners=total_fasteners,
        total_disassembly_time_min=total_time,
        separable_mass_fraction=sep_mass / total_mass,
        grade=_grade_recyclability(rec_rate, total_time),
    )

    covered_kg = sum(r.cradle_to_gate_kgco2e for r in results if r.cbam_covered)
    cbam_rows = evaluate_cbam_sensitivity(
        covered_kgco2e=covered_kg,
        total_mass_kg=total_mass,
        carbon_prices_eur_per_t=cbam_prices_eur_per_t,
        domestic_price_eur_per_t=domestic_carbon_price_eur_per_t,
        free_allocation_frac=free_allocation_frac,
    )

    return LifecycleLcaReport(
        product_name=product_name,
        items=results,
        total_mass_kg=total_mass,
        raw_material_kgco2e=raw_total,
        manufacturing_kgco2e=mfg_total,
        transport_kgco2e=tr_total,
        eol_disposal_kgco2e=eol_total,
        module_d_credit_kgco2e=mod_d_total,
        cradle_to_gate_kgco2e=c2g_total,
        net_lifecycle_kgco2e=net_total,
        virgin_baseline_kgco2e=virgin_total,
        recycled_savings_pct=savings_pct,
        disassembly=disassembly,
        cbam_sensitivity=cbam_rows,
    )
