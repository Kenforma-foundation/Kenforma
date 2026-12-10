"""Routing v11: Pneumatic Conveying, Rizk Saltation Velocity & Cyclone Separator.

Pure Python + NumPy bulk-solids conveying & gas-solid separation engine:
- Dilute/medium/dense-phase pneumatic conveying with Rizk saltation velocity,
  solids-to-air loading ratio (SLR), air + solids acceleration/friction/
  elevation pressure drop & blower shaft power
- Lapple / Stairmand / Swift cyclone separator cut-size diameter d_50,
  Lapple fractional collection efficiency curve & pressure drop

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import meter

_G0 = 9.80665


def _length_m(value: Any, name: str, *, allow_zero: bool = False) -> float:
    """Validate a Pint length Quantity and return its magnitude in meters."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_m = float(value.to(meter).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_m):
        raise ValueError(f'{name} must be finite, got {val_m}.')
    if allow_zero:
        if val_m < 0.0:
            raise ValueError(f'{name} must be >= 0 m, got {val_m}.')
    elif val_m <= 0.0:
        raise ValueError(f'{name} must be > 0 m, got {val_m}.')
    return val_m


@dataclass(frozen=True)
class BulkSolidMaterial:
    """Bulk granular/powder solid properties for pneumatic conveying."""

    name: str
    particle_density_kg_m3: float
    mean_particle_um: float
    solids_friction_factor: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


BULK_SOLIDS_PRESETS: dict[str, BulkSolidMaterial] = {
    'plastic_pellets_hdpe': BulkSolidMaterial('HDPE Plastic Pellets', 950.0, 3000.0, 0.008),
    'cement_powder': BulkSolidMaterial('Portland Cement', 3150.0, 40.0, 0.015),
    'wheat_grain': BulkSolidMaterial('Wheat Grain', 1350.0, 3500.0, 0.010),
    'silica_sand': BulkSolidMaterial('Silica Sand', 2650.0, 250.0, 0.018),
    'metal_powder_316l': BulkSolidMaterial('316L Metal Powder', 7950.0, 45.0, 0.020),
}

# Cyclone design -> (label, w_in/D, h_in/D, n_turns, k_dp)
CYCLONE_DESIGNS: dict[str, tuple[str, float, float, float, float]] = {
    'stairmand_he': ('Stairmand High-Efficiency', 0.20, 0.50, 5.5, 6.4),
    'lapple_gp': ('Lapple General-Purpose', 0.25, 0.50, 5.0, 8.0),
    'swift_ht': ('Swift High-Throughput', 0.35, 0.75, 3.5, 7.5),
}


def _resolve_solid(material: BulkSolidMaterial | str) -> BulkSolidMaterial:
    if isinstance(material, BulkSolidMaterial):
        return material
    if isinstance(material, str):
        key = material.strip().lower()
        if key in BULK_SOLIDS_PRESETS:
            return BULK_SOLIDS_PRESETS[key]
        raise ValueError(
            f'Unknown material {material!r}. Available: {", ".join(sorted(BULK_SOLIDS_PRESETS))}.'
        )
    raise TypeError(f'material must be BulkSolidMaterial or str, got {type(material).__name__}.')


@dataclass(frozen=True)
class PneumaticConveyingSpec:
    """Pneumatic conveying line specification (Pint length Quantities)."""

    pipe_diameter: Any
    horizontal_length: Any
    vertical_lift: Any
    solids_mass_flow_kg_s: float
    air_velocity_m_s: float = 22.0
    n_elbows: int = 2
    air_density_kg_m3: float = 1.2
    air_viscosity_pa_s: float = 1.81e-5
    pipe_roughness_mm: float = 0.045
    blower_efficiency: float = 0.68
    material: BulkSolidMaterial | str = 'plastic_pellets_hdpe'


@dataclass(frozen=True)
class PneumaticConveyingResult:
    """Pneumatic conveying flow regime, Rizk saltation & pressure-drop result."""

    material_name: str
    phase_regime: str
    pipe_diameter_mm: float
    airflow_m3_s: float
    air_mass_flow_kg_s: float
    solids_loading_ratio_mu: float
    air_velocity_m_s: float
    rizk_saltation_velocity_m_s: float
    saltation_safety_ratio: float
    dp_air_only_kpa: float
    dp_solids_accel_kpa: float
    dp_solids_friction_kpa: float
    dp_solids_elevation_kpa: float
    total_pressure_drop_kpa: float
    blower_shaft_power_kw: float
    is_above_saltation: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['warnings'] = list(self.warnings)
        return data


@dataclass(frozen=True)
class CycloneSeparatorSpec:
    """Lapple/Stairmand/Swift cyclone separator specification."""

    body_diameter: Any
    airflow_m3_s: float
    design: str = 'stairmand_he'
    particle_density_kg_m3: float = 2650.0
    gas_density_kg_m3: float = 1.2
    gas_viscosity_pa_s: float = 1.81e-5
    eval_diameters_um: Sequence[float] = (1.0, 2.5, 5.0, 10.0, 20.0, 50.0)


@dataclass(frozen=True)
class CycloneSeparatorResult:
    """Cyclone cut-size d_50, fractional efficiency curve & pressure drop."""

    design_name: str
    body_diameter_mm: float
    inlet_width_mm: float
    inlet_height_mm: float
    inlet_velocity_m_s: float
    cut_size_d50_um: float
    pressure_drop_pa: float
    eval_diameters_um: tuple[float, ...]
    fractional_efficiencies: tuple[float, ...]
    inlet_velocity_ok: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['eval_diameters_um'] = list(self.eval_diameters_um)
        data['fractional_efficiencies'] = list(self.fractional_efficiencies)
        data['warnings'] = list(self.warnings)
        return data


def _haaland_friction(re_num: float, rel_rough: float) -> float:
    if re_num < 2300.0:
        return 64.0 / max(re_num, 1.0)
    inv_sqrt_f = -1.8 * math.log10((rel_rough / 3.7) ** 1.11 + 6.9 / re_num)
    return 1.0 / (inv_sqrt_f ** 2)


def analyze_pneumatic_conveying(spec: PneumaticConveyingSpec) -> PneumaticConveyingResult:
    """Compute Rizk saltation velocity, phase regime, pressure drop & blower power."""
    if not isinstance(spec, PneumaticConveyingSpec):
        raise TypeError(f'spec must be PneumaticConveyingSpec, got {type(spec).__name__}.')

    solid = _resolve_solid(spec.material)
    d_m = _length_m(spec.pipe_diameter, 'pipe_diameter')
    l_h = _length_m(spec.horizontal_length, 'horizontal_length', allow_zero=True)
    l_v = _length_m(spec.vertical_lift, 'vertical_lift', allow_zero=True)
    if l_h + l_v <= 0.0:
        raise ValueError('Total conveying length (horizontal_length + vertical_lift) must be > 0.')

    m_s = float(spec.solids_mass_flow_kg_s)
    v_g = float(spec.air_velocity_m_s)
    rho_g = float(spec.air_density_kg_m3)
    mu_g = float(spec.air_viscosity_pa_s)
    eta_b = float(spec.blower_efficiency)
    if not (m_s > 0.0 and v_g > 0.0 and rho_g > 0.0 and mu_g > 0.0):
        raise ValueError('solids_mass_flow_kg_s, air_velocity_m_s, air_density, and viscosity must be > 0.')
    if not (0.1 <= eta_b <= 1.0):
        raise ValueError('blower_efficiency must be in [0.1, 1.0].')
    if not isinstance(spec.n_elbows, int) or isinstance(spec.n_elbows, bool) or spec.n_elbows < 0:
        raise ValueError('n_elbows must be an int >= 0.')

    area_m2 = 0.25 * math.pi * (d_m ** 2)
    q_g = area_m2 * v_g
    m_g = rho_g * q_g
    mu_slr = m_s / m_g

    if mu_slr < 15.0:
        regime = 'dilute'
    elif mu_slr <= 40.0:
        regime = 'medium'
    else:
        regime = 'dense'

    # Rizk (1973) saltation velocity correlation
    dp_mm = solid.mean_particle_um / 1000.0
    delta = 1.44 * dp_mm + 1.96
    chi = 1.1 * dp_mm + 2.5
    v_salt = math.sqrt(_G0 * d_m) * ((mu_slr * (10.0 ** delta)) ** (1.0 / chi))
    salt_ratio = v_g / v_salt

    re_g = (rho_g * v_g * d_m) / mu_g
    f_g = _haaland_friction(re_g, (spec.pipe_roughness_mm * 1e-3) / d_m)
    q_dyn = 0.5 * rho_g * (v_g ** 2)
    l_tot = l_h + l_v

    dp_air_pa = f_g * (l_tot / d_m) * q_dyn
    dp_accel_pa = mu_slr * q_dyn * (1.0 + 0.5 * spec.n_elbows)
    dp_sfric_pa = mu_slr * (2.0 * solid.solids_friction_factor) * (l_tot / d_m) * q_dyn
    dp_elev_pa = mu_slr * rho_g * _G0 * l_v
    dp_tot_pa = dp_air_pa + dp_accel_pa + dp_sfric_pa + dp_elev_pa
    blower_kw = (q_g * dp_tot_pa) / (eta_b * 1000.0)

    above_salt = salt_ratio >= 1.2
    warnings: list[str] = []
    if not above_salt:
        warnings.append(
            f'Air velocity ({v_g:.1f} m/s) below 1.2x Rizk saltation ({1.2 * v_salt:.1f} m/s); '
            f'horizontal line plugging risk.'
        )
    if v_g > 35.0:
        warnings.append(f'High conveying velocity ({v_g:.1f} m/s > 35 m/s); elbow erosion & attrition risk.')

    return PneumaticConveyingResult(
        material_name=solid.name,
        phase_regime=regime,
        pipe_diameter_mm=d_m * 1000.0,
        airflow_m3_s=q_g,
        air_mass_flow_kg_s=m_g,
        solids_loading_ratio_mu=mu_slr,
        air_velocity_m_s=v_g,
        rizk_saltation_velocity_m_s=v_salt,
        saltation_safety_ratio=salt_ratio,
        dp_air_only_kpa=dp_air_pa / 1000.0,
        dp_solids_accel_kpa=dp_accel_pa / 1000.0,
        dp_solids_friction_kpa=dp_sfric_pa / 1000.0,
        dp_solids_elevation_kpa=dp_elev_pa / 1000.0,
        total_pressure_drop_kpa=dp_tot_pa / 1000.0,
        blower_shaft_power_kw=blower_kw,
        is_above_saltation=above_salt,
        warnings=tuple(warnings),
    )


def analyze_cyclone_separator(spec: CycloneSeparatorSpec) -> CycloneSeparatorResult:
    """Compute Lapple/Stairmand cyclone d_50 cut-size, efficiency curve & delta-P."""
    if not isinstance(spec, CycloneSeparatorSpec):
        raise TypeError(f'spec must be CycloneSeparatorSpec, got {type(spec).__name__}.')

    d_c = _length_m(spec.body_diameter, 'body_diameter')
    q = float(spec.airflow_m3_s)
    rho_p = float(spec.particle_density_kg_m3)
    rho_g = float(spec.gas_density_kg_m3)
    mu_g = float(spec.gas_viscosity_pa_s)
    if not (q > 0.0 and rho_p > rho_g > 0.0 and mu_g > 0.0):
        raise ValueError('airflow, particle_density > gas_density > 0, and gas_viscosity > 0 required.')
    if not spec.eval_diameters_um:
        raise ValueError('eval_diameters_um must be non-empty.')

    key = spec.design.strip().lower()
    if key not in CYCLONE_DESIGNS:
        raise ValueError(f'Unknown cyclone design {spec.design!r}. Available: {sorted(CYCLONE_DESIGNS)}.')
    label, r_w, r_h, n_turns, k_dp = CYCLONE_DESIGNS[key]

    w_in = r_w * d_c
    h_in = r_h * d_c
    v_in = q / (w_in * h_in)

    # Lapple cut-size diameter d_50 (meters -> um)
    d50_m = math.sqrt((9.0 * mu_g * w_in) / (2.0 * math.pi * n_turns * v_in * (rho_p - rho_g)))
    d50_um = d50_m * 1e6

    d_arr = np.asarray(spec.eval_diameters_um, dtype=float)
    if np.any(d_arr <= 0.0) or not np.all(np.isfinite(d_arr)):
        raise ValueError('eval_diameters_um must contain finite values > 0.')
    eta_arr = 1.0 / (1.0 + (d50_um / d_arr) ** 2)
    dp_pa = 0.5 * rho_g * (v_in ** 2) * k_dp

    v_ok = 12.0 <= v_in <= 30.0
    warnings: list[str] = []
    if v_in < 12.0:
        warnings.append(f'Low cyclone inlet velocity ({v_in:.1f} m/s < 12 m/s); degraded collection efficiency.')
    elif v_in > 30.0:
        warnings.append(f'High cyclone inlet velocity ({v_in:.1f} m/s > 30 m/s); re-entrainment & erosion risk.')

    return CycloneSeparatorResult(
        design_name=label,
        body_diameter_mm=d_c * 1000.0,
        inlet_width_mm=w_in * 1000.0,
        inlet_height_mm=h_in * 1000.0,
        inlet_velocity_m_s=v_in,
        cut_size_d50_um=d50_um,
        pressure_drop_pa=dp_pa,
        eval_diameters_um=tuple(float(d) for d in d_arr),
        fractional_efficiencies=tuple(float(e) for e in eta_arr),
        inlet_velocity_ok=v_ok,
        warnings=tuple(warnings),
    )
