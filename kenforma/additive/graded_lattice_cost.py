"""Additive v6: Functionally Graded Lattice Sizing & Metal Powder-Bed Cost/Recycling.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`LatticeTopologySpec` & :data:`LATTICE_TOPOLOGIES`:
  Gibson-Ashby cellular scaling constants ``E*/E_s = C_1 * (rho*/rho_s)^n`` and
  ``sigma*/sigma_s = C_2 * (rho*/rho_s)^m`` for stretch-dominated
  (``octet_truss``), bending-dominated (``bcc``), and TPMS (``gyroid``,
  ``diamond``) unit cells.
- :class:`GradedLatticeZone`, :class:`GradedLatticeResult`, &
  :func:`analyze_graded_lattice`:
  multi-zone functionally graded ``rho(z)`` sizing with series-spring effective
  modulus, mass savings vs. solid, axial deflection, and governing safety factor.
- :class:`PowderBedCostSpec`, :class:`PowderBedCostResult`, &
  :func:`estimate_powder_bed_cost`:
  LPBF metal powder-bed economics with virgin/recycled powder blend ratio,
  sieve loss %, build-chamber cake volume, argon/energy/machine-hour
  amortization, and unit part cost vs. batch size.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

from kenforma.units import mm


@dataclass(frozen=True)
class LatticeTopologySpec:
    """Gibson-Ashby scaling law parameters for a cellular lattice topology."""

    name: str
    deformation_mode: str  # 'stretch' | 'bending' | 'mixed_tpms'
    c1_modulus: float
    n_modulus: float
    c2_strength: float
    m_strength: float


LATTICE_TOPOLOGIES: dict[str, LatticeTopologySpec] = {
    'octet_truss': LatticeTopologySpec(
        name='octet_truss',
        deformation_mode='stretch',
        c1_modulus=0.35,
        n_modulus=1.0,
        c2_strength=0.30,
        m_strength=1.0,
    ),
    'bcc': LatticeTopologySpec(
        name='bcc',
        deformation_mode='bending',
        c1_modulus=0.60,
        n_modulus=2.0,
        c2_strength=0.30,
        m_strength=1.5,
    ),
    'gyroid': LatticeTopologySpec(
        name='gyroid',
        deformation_mode='mixed_tpms',
        c1_modulus=0.65,
        n_modulus=1.65,
        c2_strength=0.45,
        m_strength=1.40,
    ),
    'diamond': LatticeTopologySpec(
        name='diamond',
        deformation_mode='mixed_tpms',
        c1_modulus=0.75,
        n_modulus=1.60,
        c2_strength=0.50,
        m_strength=1.35,
    ),
}


def _require_length_mm(value: Any, name: str) -> float:
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 10.0 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if val < 0.0:
            raise ValueError(f'{name} must be >= 0, got {val!r}.')
    elif val <= 0.0:
        raise ValueError(f'{name} must be > 0, got {val!r}.')
    return val


@dataclass(frozen=True)
class GradedLatticeZone:
    """Evaluated cellular properties for one graded density zone ``rho(z)``."""

    zone_index: int
    height_mm: float
    relative_density: float
    effective_modulus_gpa: float
    effective_yield_mpa: float
    zone_mass_g: float
    zone_safety_factor: float


@dataclass(frozen=True)
class GradedLatticeResult:
    """Multi-zone functionally graded lattice mechanical and mass summary."""

    topology: str
    deformation_mode: str
    total_height_mm: float
    cross_section_area_mm2: float
    mean_relative_density: float
    effective_column_modulus_gpa: float
    axial_deflection_mm: float
    total_mass_g: float
    solid_reference_mass_g: float
    mass_savings_pct: float
    min_safety_factor: float
    zones: tuple[GradedLatticeZone, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'topology': self.topology,
            'deformation_mode': self.deformation_mode,
            'total_height_mm': self.total_height_mm,
            'cross_section_area_mm2': self.cross_section_area_mm2,
            'mean_relative_density': self.mean_relative_density,
            'effective_column_modulus_gpa': self.effective_column_modulus_gpa,
            'axial_deflection_mm': self.axial_deflection_mm,
            'total_mass_g': self.total_mass_g,
            'solid_reference_mass_g': self.solid_reference_mass_g,
            'mass_savings_pct': self.mass_savings_pct,
            'min_safety_factor': self.min_safety_factor,
            'zones': [
                {
                    'zone_index': z.zone_index,
                    'height_mm': z.height_mm,
                    'relative_density': z.relative_density,
                    'effective_modulus_gpa': z.effective_modulus_gpa,
                    'effective_yield_mpa': z.effective_yield_mpa,
                    'zone_mass_g': z.zone_mass_g,
                    'zone_safety_factor': z.zone_safety_factor,
                }
                for z in self.zones
            ],
        }


def analyze_graded_lattice(
    zones: Sequence[tuple[Any, float]],
    *,
    topology: str | LatticeTopologySpec = 'gyroid',
    solid_modulus_gpa: float = 110.0,
    solid_yield_mpa: float = 880.0,
    solid_density_g_cm3: float = 4.43,
    cross_section_area_mm2: float = 400.0,
    axial_load_n: float = 10_000.0,
) -> GradedLatticeResult:
    """Evaluate a functionally graded cellular lattice stack using Gibson-Ashby scaling."""
    if not zones:
        raise ValueError('zones must contain at least one (height, relative_density) pair.')
    if isinstance(topology, LatticeTopologySpec):
        topo = topology
    else:
        key = str(topology).strip().lower()
        if key not in LATTICE_TOPOLOGIES:
            known = ', '.join(sorted(LATTICE_TOPOLOGIES))
            raise ValueError(f'Unknown lattice topology {topology!r}. Known: {known}.')
        topo = LATTICE_TOPOLOGIES[key]

    e_s = _require_positive_float(solid_modulus_gpa, 'solid_modulus_gpa')
    sy_s = _require_positive_float(solid_yield_mpa, 'solid_yield_mpa')
    rho_s = _require_positive_float(solid_density_g_cm3, 'solid_density_g_cm3')
    area_mm2 = _require_positive_float(cross_section_area_mm2, 'cross_section_area_mm2')
    load_n = _require_positive_float(axial_load_n, 'axial_load_n')

    applied_stress_mpa = load_n / area_mm2
    zone_results: list[GradedLatticeZone] = []
    total_h_mm = 0.0
    weighted_rho = 0.0
    total_mass_g = 0.0
    compliance_sum = 0.0  # sum(h_i / E_i_mpa)
    min_sf = float('inf')

    for idx, item in enumerate(zones, start=1):
        if len(item) != 2:
            raise ValueError(f'Zone {idx} must be a (height, relative_density) 2-tuple.')
        h_mm = _require_length_mm(item[0], f'zones[{idx - 1}].height')
        rho_rel = _require_positive_float(item[1], f'zones[{idx - 1}].relative_density')
        if rho_rel > 1.0:
            raise ValueError(
                f'zones[{idx - 1}].relative_density must be in (0, 1], got {rho_rel}.'
            )

        e_eff_gpa = e_s * topo.c1_modulus * (rho_rel ** topo.n_modulus)
        sy_eff_mpa = sy_s * topo.c2_strength * (rho_rel ** topo.m_strength)
        sf_zone = sy_eff_mpa / applied_stress_mpa
        # Volume in cm^3 = area_mm2 * h_mm / 1000.0
        mass_g = (area_mm2 * h_mm / 1000.0) * rho_s * rho_rel

        total_h_mm += h_mm
        weighted_rho += h_mm * rho_rel
        total_mass_g += mass_g
        compliance_sum += h_mm / (e_eff_gpa * 1000.0)  # mm / MPa
        min_sf = min(min_sf, sf_zone)

        zone_results.append(GradedLatticeZone(
            zone_index=idx,
            height_mm=h_mm,
            relative_density=rho_rel,
            effective_modulus_gpa=e_eff_gpa,
            effective_yield_mpa=sy_eff_mpa,
            zone_mass_g=mass_g,
            zone_safety_factor=sf_zone,
        ))

    mean_rho = weighted_rho / total_h_mm
    eff_col_modulus_gpa = (total_h_mm / compliance_sum) / 1000.0
    axial_deflection_mm = applied_stress_mpa * compliance_sum
    solid_mass_g = (area_mm2 * total_h_mm / 1000.0) * rho_s
    mass_savings_pct = 100.0 * (1.0 - total_mass_g / solid_mass_g)

    return GradedLatticeResult(
        topology=topo.name,
        deformation_mode=topo.deformation_mode,
        total_height_mm=total_h_mm,
        cross_section_area_mm2=area_mm2,
        mean_relative_density=mean_rho,
        effective_column_modulus_gpa=eff_col_modulus_gpa,
        axial_deflection_mm=axial_deflection_mm,
        total_mass_g=total_mass_g,
        solid_reference_mass_g=solid_mass_g,
        mass_savings_pct=mass_savings_pct,
        min_safety_factor=min_sf,
        zones=tuple(zone_results),
    )


@dataclass(frozen=True)
class PowderBedCostSpec:
    """Inputs for metal LPBF powder-bed economics and recycling cost model."""

    part_volume_cm3: float
    support_volume_cm3: float
    build_height: Any
    build_plate_area_cm2: float = 625.0  # 250 x 250 mm plate
    batch_size: int = 1
    powder_density_g_cm3: float = 4.43
    packing_density_fraction: float = 0.55
    virgin_powder_cost_usd_per_kg: float = 280.0
    recycled_powder_cost_usd_per_kg: float = 45.0
    recycle_blend_ratio: float = 0.70
    sieve_loss_pct: float = 4.0
    build_rate_cm3_hr: float = 18.0
    recoating_overhead_hr: float = 1.5
    machine_rate_usd_hr: float = 95.0
    argon_cost_usd_hr: float = 8.0
    energy_cost_usd_hr: float = 3.5
    setup_and_post_usd: float = 220.0


@dataclass(frozen=True)
class PowderBedCostResult:
    """Metal LPBF batch & unit-part cost breakdown with powder recycling."""

    batch_size: int
    cake_volume_cm3: float
    sintered_volume_cm3: float
    powder_utilization_pct: float
    consumed_powder_kg: float
    sieve_loss_kg: float
    powder_cost_usd: float
    build_time_hr: float
    machine_and_utilities_cost_usd: float
    setup_and_post_cost_usd: float
    total_batch_cost_usd: float
    unit_part_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'batch_size': self.batch_size,
            'cake_volume_cm3': self.cake_volume_cm3,
            'sintered_volume_cm3': self.sintered_volume_cm3,
            'powder_utilization_pct': self.powder_utilization_pct,
            'consumed_powder_kg': self.consumed_powder_kg,
            'sieve_loss_kg': self.sieve_loss_kg,
            'powder_cost_usd': self.powder_cost_usd,
            'build_time_hr': self.build_time_hr,
            'machine_and_utilities_cost_usd': self.machine_and_utilities_cost_usd,
            'setup_and_post_cost_usd': self.setup_and_post_cost_usd,
            'total_batch_cost_usd': self.total_batch_cost_usd,
            'unit_part_cost_usd': self.unit_part_cost_usd,
        }


def estimate_powder_bed_cost(spec: PowderBedCostSpec) -> PowderBedCostResult:
    """Estimate metal LPBF batch and unit cost with powder recycling & sieve loss."""
    part_v = _require_positive_float(spec.part_volume_cm3, 'part_volume_cm3')
    supp_v = _require_positive_float(spec.support_volume_cm3, 'support_volume_cm3', allow_zero=True)
    h_mm = _require_length_mm(spec.build_height, 'build_height')
    plate_a = _require_positive_float(spec.build_plate_area_cm2, 'build_plate_area_cm2')
    if isinstance(spec.batch_size, bool) or not isinstance(spec.batch_size, int) or spec.batch_size < 1:
        raise ValueError(f'batch_size must be an integer >= 1, got {spec.batch_size!r}.')
    rho_g_cm3 = _require_positive_float(spec.powder_density_g_cm3, 'powder_density_g_cm3')
    pack = _require_positive_float(spec.packing_density_fraction, 'packing_density_fraction')
    if pack > 1.0:
        raise ValueError(f'packing_density_fraction must be in (0, 1], got {pack}.')
    virgin_cost = _require_positive_float(spec.virgin_powder_cost_usd_per_kg, 'virgin_powder_cost_usd_per_kg')
    rec_cost = _require_positive_float(spec.recycled_powder_cost_usd_per_kg, 'recycled_powder_cost_usd_per_kg', allow_zero=True)
    blend = _require_positive_float(spec.recycle_blend_ratio, 'recycle_blend_ratio', allow_zero=True)
    if blend > 1.0:
        raise ValueError(f'recycle_blend_ratio must be in [0, 1], got {blend}.')
    sieve_pct = _require_positive_float(spec.sieve_loss_pct, 'sieve_loss_pct', allow_zero=True)
    if sieve_pct >= 100.0:
        raise ValueError(f'sieve_loss_pct must be < 100, got {sieve_pct}.')
    rate = _require_positive_float(spec.build_rate_cm3_hr, 'build_rate_cm3_hr')
    recoat_hr = _require_positive_float(spec.recoating_overhead_hr, 'recoating_overhead_hr', allow_zero=True)
    mach_rate = _require_positive_float(spec.machine_rate_usd_hr, 'machine_rate_usd_hr')
    argon_rate = _require_positive_float(spec.argon_cost_usd_hr, 'argon_cost_usd_hr', allow_zero=True)
    energy_rate = _require_positive_float(spec.energy_cost_usd_hr, 'energy_cost_usd_hr', allow_zero=True)
    setup_usd = _require_positive_float(spec.setup_and_post_usd, 'setup_and_post_usd', allow_zero=True)

    cake_vol_cm3 = plate_a * (h_mm / 10.0)
    sintered_vol_cm3 = spec.batch_size * (part_v + supp_v)
    if sintered_vol_cm3 > cake_vol_cm3:
        raise ValueError(
            f'Total sintered volume ({sintered_vol_cm3:.1f} cm^3) exceeds '
            f'build-chamber cake volume ({cake_vol_cm3:.1f} cm^3).'
        )

    sintered_mass_kg = (sintered_vol_cm3 * rho_g_cm3) / 1000.0
    unfused_cake_vol_cm3 = cake_vol_cm3 - sintered_vol_cm3
    unfused_powder_kg = (unfused_cake_vol_cm3 * rho_g_cm3 * pack) / 1000.0
    sieve_loss_kg = unfused_powder_kg * (sieve_pct / 100.0)
    consumed_kg = sintered_mass_kg + sieve_loss_kg

    effective_powder_rate = (1.0 - blend) * virgin_cost + blend * rec_cost
    powder_cost = consumed_kg * effective_powder_rate

    build_time_hr = (sintered_vol_cm3 / rate) + recoat_hr
    mach_util_cost = build_time_hr * (mach_rate + argon_rate + energy_rate)
    total_cost = powder_cost + mach_util_cost + setup_usd
    unit_cost = total_cost / spec.batch_size
    utilization_pct = 100.0 * (sintered_vol_cm3 / cake_vol_cm3)

    return PowderBedCostResult(
        batch_size=spec.batch_size,
        cake_volume_cm3=cake_vol_cm3,
        sintered_volume_cm3=sintered_vol_cm3,
        powder_utilization_pct=utilization_pct,
        consumed_powder_kg=consumed_kg,
        sieve_loss_kg=sieve_loss_kg,
        powder_cost_usd=powder_cost,
        build_time_hr=build_time_hr,
        machine_and_utilities_cost_usd=mach_util_cost,
        setup_and_post_cost_usd=setup_usd,
        total_batch_cost_usd=total_cost,
        unit_part_cost_usd=unit_cost,
    )
