"""Live OCC B-Rep Thermoelastic Stress & CTE-Mismatch Flange Growth Engine.

Extracts live bounding dimensions & characteristic wall span directly from an
OCC ``TopoDS_Shape`` and computes:
  - Free axial & radial thermal expansion (`delta_L = alpha * L * delta_T`)
  - Through-wall thermal-gradient bending stress (`E * alpha * dT / (2*(1-nu))`)
  - Dissimilar-material CTE-mismatch constrained joint stress (`E_eff * |d_alpha| * dT`)
  - Flange radial growth clearance check & thermoelastic yield safety factor
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


@dataclass(frozen=True)
class ThermoelasticMaterial:
    """Isotropic thermoelastic material properties."""

    name: str
    e_mpa: float
    nu: float
    cte_per_k: float
    yield_mpa: float


THERMOELASTIC_MATERIALS: dict[str, ThermoelasticMaterial] = {
    'aluminum_6061': ThermoelasticMaterial('aluminum_6061', 68_900.0, 0.33, 23.6e-6, 276.0),
    'steel_304': ThermoelasticMaterial('steel_304', 193_000.0, 0.29, 17.3e-6, 215.0),
    'titanium_ti64': ThermoelasticMaterial('titanium_ti64', 113_800.0, 0.34, 8.6e-6, 880.0),
    'invar_36': ThermoelasticMaterial('invar_36', 141_000.0, 0.29, 1.2e-6, 275.0),
}


@dataclass(frozen=True)
class ThermoelasticSpec:
    """Thermal excursion, gradient & mating-flange constraint specification."""

    material: str = 'aluminum_6061'
    mating_material: str = 'steel_304'
    delta_t_bulk_k: float = 100.0
    through_wall_gradient_k: float = 25.0
    axial_restraint_factor: float = 0.25
    radial_clearance_allowance_mm: float = 0.50
    min_yield_sf: float = 1.5

    def __post_init__(self) -> None:
        if self.material not in THERMOELASTIC_MATERIALS:
            raise KeyError(f'Unknown material {self.material!r}; expected {sorted(THERMOELASTIC_MATERIALS)}.')
        if self.mating_material not in THERMOELASTIC_MATERIALS:
            raise KeyError(f'Unknown mating_material {self.mating_material!r}.')
        if not (0.0 <= self.axial_restraint_factor <= 1.0):
            raise ValueError('axial_restraint_factor must be in [0.0, 1.0].')
        if self.radial_clearance_allowance_mm <= 0.0:
            raise ValueError('radial_clearance_allowance_mm must be > 0.')


@dataclass(frozen=True)
class ExtractedThermoelasticSpan:
    """Bounding envelope extracted from a live OCC solid."""

    length_mm: float
    outer_dia_mm: float
    thickness_mm: float
    volume_mm3: float


@dataclass(frozen=True)
class CoupledThermoelasticResult:
    """Thermoelastic expansion, CTE-mismatch stress & flange clearance report."""

    material: str
    mating_material: str
    span: ExtractedThermoelasticSpan
    free_axial_growth_mm: float
    free_radial_growth_mm: float
    differential_radial_growth_mm: float
    gradient_bending_stress_mpa: float
    cte_mismatch_stress_mpa: float
    restraint_axial_stress_mpa: float
    peak_combined_stress_mpa: float
    yield_sf: float
    passes_clearance: bool
    passes_thermoelastic_gate: bool

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['span'] = asdict(self.span)
        return data


def extract_thermoelastic_span_from_brep(shape: Any) -> ExtractedThermoelasticSpan:
    """Extract bounding length, outer diameter & thickness from a live OCC solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([max(xmax - xmin, 1e-3), max(ymax - ymin, 1e-3), max(zmax - zmin, 1e-3)])
    return ExtractedThermoelasticSpan(
        length_mm=round(dims[2], 4),
        outer_dia_mm=round(dims[1], 4),
        thickness_mm=round(dims[0], 4),
        volume_mm3=round(float(vp.Mass()), 4),
    )


def solve_coupled_thermoelastic(
    span: ExtractedThermoelasticSpan,
    spec: ThermoelasticSpec | None = None,
) -> CoupledThermoelasticResult:
    """Solve thermal growth, gradient stress, CTE mismatch stress & yield SF."""
    cfg = spec or ThermoelasticSpec()
    m1 = THERMOELASTIC_MATERIALS[cfg.material]
    m2 = THERMOELASTIC_MATERIALS[cfg.mating_material]

    d_axial = m1.cte_per_k * span.length_mm * cfg.delta_t_bulk_k
    d_radial = m1.cte_per_k * (0.5 * span.outer_dia_mm) * cfg.delta_t_bulk_k
    d_diff_rad = abs(m1.cte_per_k - m2.cte_per_k) * (0.5 * span.outer_dia_mm) * abs(cfg.delta_t_bulk_k)

    # Through-wall thermal gradient bending stress: E * alpha * dT_grad / (2 * (1 - nu))
    sigma_grad = m1.e_mpa * m1.cte_per_k * abs(cfg.through_wall_gradient_k) / (2.0 * (1.0 - m1.nu))

    # Constrained CTE mismatch interface stress (harmonic series stiffness)
    e_eff = (m1.e_mpa * m2.e_mpa) / (m1.e_mpa + m2.e_mpa)
    sigma_cte = e_eff * abs(m1.cte_per_k - m2.cte_per_k) * abs(cfg.delta_t_bulk_k) * cfg.axial_restraint_factor

    # Partially restrained bulk axial thermal stress
    sigma_ax = cfg.axial_restraint_factor * m1.e_mpa * m1.cte_per_k * abs(cfg.delta_t_bulk_k)

    peak_stress = sigma_grad + max(sigma_cte, sigma_ax)
    sf = m1.yield_mpa / max(peak_stress, 1e-6)
    clr_ok = d_diff_rad <= cfg.radial_clearance_allowance_mm

    return CoupledThermoelasticResult(
        material=cfg.material,
        mating_material=cfg.mating_material,
        span=span,
        free_axial_growth_mm=round(d_axial, 5),
        free_radial_growth_mm=round(d_radial, 5),
        differential_radial_growth_mm=round(d_diff_rad, 5),
        gradient_bending_stress_mpa=round(sigma_grad, 3),
        cte_mismatch_stress_mpa=round(sigma_cte, 3),
        restraint_axial_stress_mpa=round(sigma_ax, 3),
        peak_combined_stress_mpa=round(peak_stress, 3),
        yield_sf=round(sf, 3),
        passes_clearance=clr_ok,
        passes_thermoelastic_gate=(clr_ok and sf >= cfg.min_yield_sf),
    )


def analyze_brep_thermoelastic(shape: Any, spec: ThermoelasticSpec | None = None) -> CoupledThermoelasticResult:
    """Extract live OCC envelope & solve thermoelastic stress and flange growth."""
    span = extract_thermoelastic_span_from_brep(shape)
    return solve_coupled_thermoelastic(span, spec)
