"""PLM v7 embodied carbon footprint (CO2e LCA) & Material Circularity Indicator (MCI).

Pure-Python module with zero OCC, PyQt6, or OpenGL imports:
- Cradle-to-gate material CO2e presets (virgin & recycled Al 6061, mild/stainless
  steel, Ti-6Al-4V, CFRP, ABS, PA12).
- Manufacturing process energy CO2e (CNC, injection molding, LPBF, sheet metal,
  casting) with configurable electrical grid carbon intensity.
- Freight transport emissions (truck, sea, rail, air).
- Ellen MacArthur Material Circularity Indicator (MCI) and BOM sustainability
  JSON/Markdown dossier.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

MATERIAL_CO2E_PRESETS: dict[str, dict[str, float]] = {
    'al_6061_virgin': {'co2e_kg_per_kg': 11.5, 'default_recycled_frac': 0.0, 'max_recyclability': 0.92},
    'al_6061_recycled': {'co2e_kg_per_kg': 2.2, 'default_recycled_frac': 0.85, 'max_recyclability': 0.92},
    'steel_mild_virgin': {'co2e_kg_per_kg': 2.1, 'default_recycled_frac': 0.0, 'max_recyclability': 0.88},
    'steel_mild_recycled': {'co2e_kg_per_kg': 0.65, 'default_recycled_frac': 0.85, 'max_recyclability': 0.88},
    'stainless_304': {'co2e_kg_per_kg': 6.1, 'default_recycled_frac': 0.40, 'max_recyclability': 0.85},
    'ti6al4v': {'co2e_kg_per_kg': 36.0, 'default_recycled_frac': 0.15, 'max_recyclability': 0.70},
    'cfrp': {'co2e_kg_per_kg': 29.0, 'default_recycled_frac': 0.0, 'max_recyclability': 0.10},
    'abs': {'co2e_kg_per_kg': 3.8, 'default_recycled_frac': 0.10, 'max_recyclability': 0.40},
    'pa12': {'co2e_kg_per_kg': 7.5, 'default_recycled_frac': 0.20, 'max_recyclability': 0.35},
}

PROCESS_ENERGY_KWH_PER_KG: dict[str, float] = {
    'cnc_3axis': 6.5,
    'cnc_5axis': 8.0,
    'injection_molding': 2.4,
    'lpbf_metal': 32.0,
    'sheet_metal': 1.8,
    'casting': 4.2,
    'off_the_shelf': 0.5,
}

FREIGHT_CO2E_KG_PER_TONNE_KM: dict[str, float] = {
    'truck': 0.095,
    'sea': 0.015,
    'rail': 0.028,
    'air': 0.602,
}


def _finite_nonneg(val: Any, name: str, *, strictly_pos: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if strictly_pos:
        if fval <= 0.0:
            raise ValueError(f'{name} must be > 0, got {val!r}.')
    elif fval < 0.0:
        raise ValueError(f'{name} must be >= 0, got {val!r}.')
    return fval


def _unit_frac(val: Any, name: str) -> float:
    fval = float(val)
    if not math.isfinite(fval) or fval < 0.0 or fval > 1.0:
        raise ValueError(f'{name} must be in [0, 1], got {val!r}.')
    return fval


@dataclass(frozen=True)
class LCAPartSpec:
    """BOM part specification for cradle-to-gate LCA and circularity analysis."""

    part_number: str
    name: str
    material: str
    process: str
    finished_mass_kg: float
    qty: int = 1
    buy_to_fly_ratio: float = 1.0
    freight_mode: str = 'truck'
    freight_distance_km: float = 500.0
    recycled_content_frac: float | None = None
    eol_recycling_frac: float | None = None

    def __post_init__(self) -> None:
        if not str(self.part_number).strip():
            raise ValueError('part_number must be a non-empty string.')
        if not str(self.name).strip():
            raise ValueError('name must be a non-empty string.')
        mat = str(self.material).strip().lower()
        if mat not in MATERIAL_CO2E_PRESETS:
            raise ValueError(f'Unknown material {self.material!r}; expected one of {sorted(MATERIAL_CO2E_PRESETS)}.')
        proc = str(self.process).strip().lower()
        if proc not in PROCESS_ENERGY_KWH_PER_KG:
            raise ValueError(f'Unknown process {self.process!r}; expected one of {sorted(PROCESS_ENERGY_KWH_PER_KG)}.')
        fmode = str(self.freight_mode).strip().lower()
        if fmode not in FREIGHT_CO2E_KG_PER_TONNE_KM:
            raise ValueError(
                f'Unknown freight_mode {self.freight_mode!r}; expected one of {sorted(FREIGHT_CO2E_KG_PER_TONNE_KM)}.'
            )
        _finite_nonneg(self.finished_mass_kg, 'finished_mass_kg', strictly_pos=True)
        if int(self.qty) < 1:
            raise ValueError(f'qty must be >= 1, got {self.qty!r}.')
        btf = _finite_nonneg(self.buy_to_fly_ratio, 'buy_to_fly_ratio', strictly_pos=True)
        if btf < 1.0:
            raise ValueError(f'buy_to_fly_ratio must be >= 1.0, got {btf}.')
        _finite_nonneg(self.freight_distance_km, 'freight_distance_km')
        if self.recycled_content_frac is not None:
            _unit_frac(self.recycled_content_frac, 'recycled_content_frac')
        if self.eol_recycling_frac is not None:
            _unit_frac(self.eol_recycling_frac, 'eol_recycling_frac')
        object.__setattr__(self, 'material', mat)
        object.__setattr__(self, 'process', proc)
        object.__setattr__(self, 'freight_mode', fmode)
        object.__setattr__(self, 'qty', int(self.qty))


@dataclass(frozen=True)
class LCAPartResult:
    """Evaluated CO2e breakdown and circularity indicator for one BOM line."""

    part_number: str
    name: str
    material: str
    process: str
    qty: int
    total_finished_mass_kg: float
    total_stock_mass_kg: float
    material_co2e_kg: float
    process_co2e_kg: float
    freight_co2e_kg: float
    total_co2e_kg: float
    mci: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'part_number': self.part_number,
            'name': self.name,
            'material': self.material,
            'process': self.process,
            'qty': self.qty,
            'total_finished_mass_kg': round(self.total_finished_mass_kg, 4),
            'total_stock_mass_kg': round(self.total_stock_mass_kg, 4),
            'material_co2e_kg': round(self.material_co2e_kg, 4),
            'process_co2e_kg': round(self.process_co2e_kg, 4),
            'freight_co2e_kg': round(self.freight_co2e_kg, 4),
            'total_co2e_kg': round(self.total_co2e_kg, 4),
            'mci': round(self.mci, 4),
        }


@dataclass(frozen=True)
class BOMCarbonReport:
    """Assembly-level embodied carbon LCA and material circularity rollup."""

    assembly_name: str
    revision: str
    grid_co2e_kg_per_kwh: float
    parts: tuple[LCAPartResult, ...]
    total_finished_mass_kg: float
    total_stock_mass_kg: float
    material_co2e_kg: float
    process_co2e_kg: float
    freight_co2e_kg: float
    total_co2e_kg: float
    carbon_intensity_kg_per_kg: float
    weighted_mci: float
    hotspot_part_number: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'assembly_name': self.assembly_name,
            'revision': self.revision,
            'grid_co2e_kg_per_kwh': round(self.grid_co2e_kg_per_kwh, 4),
            'total_finished_mass_kg': round(self.total_finished_mass_kg, 4),
            'total_stock_mass_kg': round(self.total_stock_mass_kg, 4),
            'material_co2e_kg': round(self.material_co2e_kg, 4),
            'process_co2e_kg': round(self.process_co2e_kg, 4),
            'freight_co2e_kg': round(self.freight_co2e_kg, 4),
            'total_co2e_kg': round(self.total_co2e_kg, 4),
            'carbon_intensity_kg_per_kg': round(self.carbon_intensity_kg_per_kg, 4),
            'weighted_mci': round(self.weighted_mci, 4),
            'hotspot_part_number': self.hotspot_part_number,
            'parts': [p.to_dict() for p in self.parts],
        }

    def to_markdown(self) -> str:
        lines = [
            f'# Embodied Carbon & Circularity Dossier — {self.assembly_name} (Rev {self.revision})',
            '',
            f'- **Total Embodied Carbon:** {self.total_co2e_kg:.2f} kg CO2e ({self.carbon_intensity_kg_per_kg:.2f} kg CO2e/kg)',
            f'- **Breakdown:** Material {self.material_co2e_kg:.2f} kg | Process {self.process_co2e_kg:.2f} kg | Freight {self.freight_co2e_kg:.2f} kg',
            f'- **Finished / Stock Mass:** {self.total_finished_mass_kg:.2f} kg / {self.total_stock_mass_kg:.2f} kg',
            f'- **Material Circularity Indicator (MCI):** {self.weighted_mci:.3f} (0.10=linear, 1.00=circular)',
            f'- **Top Carbon Hotspot:** `{self.hotspot_part_number}`',
            '',
            '| Part No | Name | Material | Process | Mass (kg) | Total CO2e (kg) | MCI |',
            '|---|---|---|---|---:|---:|---:|',
        ]
        for p in self.parts:
            lines.append(
                f'| {p.part_number} | {p.name} | {p.material} | {p.process} | '
                f'{p.total_finished_mass_kg:.2f} | {p.total_co2e_kg:.2f} | {p.mci:.3f} |'
            )
        return '\n'.join(lines)


def _part_co2e_sort_key(part: LCAPartResult) -> float:
    return -part.total_co2e_kg


def evaluate_bom_carbon_lca(
    assembly_name: str,
    revision: str,
    parts: Sequence[LCAPartSpec],
    *,
    grid_co2e_kg_per_kwh: float = 0.40,
) -> BOMCarbonReport:
    """Evaluate cradle-to-gate CO2e footprint and Material Circularity Indicator for a BOM."""
    aname = str(assembly_name).strip()
    rev = str(revision).strip()
    if not aname or not rev:
        raise ValueError('assembly_name and revision must be non-empty strings.')
    if not parts:
        raise ValueError('parts must be a non-empty sequence.')
    grid_ef = _finite_nonneg(grid_co2e_kg_per_kwh, 'grid_co2e_kg_per_kwh')

    results: list[LCAPartResult] = []
    for spec in parts:
        if not isinstance(spec, LCAPartSpec):
            raise TypeError(f'parts entries must be LCAPartSpec, got {type(spec).__name__}.')
        mp = MATERIAL_CO2E_PRESETS[spec.material]
        fin_m = float(spec.finished_mass_kg) * spec.qty
        stock_m = fin_m * float(spec.buy_to_fly_ratio)
        mat_co2 = stock_m * mp['co2e_kg_per_kg']
        proc_co2 = stock_m * PROCESS_ENERGY_KWH_PER_KG[spec.process] * grid_ef
        freight_co2 = (fin_m / 1000.0) * float(spec.freight_distance_km) * FREIGHT_CO2E_KG_PER_TONNE_KM[spec.freight_mode]
        tot_co2 = mat_co2 + proc_co2 + freight_co2

        f_rec = mp['default_recycled_frac'] if spec.recycled_content_frac is None else float(spec.recycled_content_frac)
        c_eol = mp['max_recyclability'] if spec.eol_recycling_frac is None else float(spec.eol_recycling_frac)
        lfi = 0.5 * ((1.0 - f_rec) + (1.0 - c_eol))
        mci = max(0.0, min(1.0, 1.0 - 0.9 * lfi))

        results.append(
            LCAPartResult(
                part_number=spec.part_number,
                name=spec.name,
                material=spec.material,
                process=spec.process,
                qty=spec.qty,
                total_finished_mass_kg=fin_m,
                total_stock_mass_kg=stock_m,
                material_co2e_kg=mat_co2,
                process_co2e_kg=proc_co2,
                freight_co2e_kg=freight_co2,
                total_co2e_kg=tot_co2,
                mci=mci,
            )
        )

    tot_fin = sum(r.total_finished_mass_kg for r in results)
    tot_stock = sum(r.total_stock_mass_kg for r in results)
    tot_mat = sum(r.material_co2e_kg for r in results)
    tot_proc = sum(r.process_co2e_kg for r in results)
    tot_frt = sum(r.freight_co2e_kg for r in results)
    tot_co2 = tot_mat + tot_proc + tot_frt
    weighted_mci = sum(r.mci * r.total_finished_mass_kg for r in results) / tot_fin
    hotspot = sorted(results, key=_part_co2e_sort_key)[0].part_number

    return BOMCarbonReport(
        assembly_name=aname,
        revision=rev,
        grid_co2e_kg_per_kwh=grid_ef,
        parts=tuple(results),
        total_finished_mass_kg=tot_fin,
        total_stock_mass_kg=tot_stock,
        material_co2e_kg=tot_mat,
        process_co2e_kg=tot_proc,
        freight_co2e_kg=tot_frt,
        total_co2e_kg=tot_co2,
        carbon_intensity_kg_per_kg=tot_co2 / tot_fin,
        weighted_mci=weighted_mci,
        hotspot_part_number=hotspot,
    )
