"""Physics: Orbital Spacecraft Thermal Balance & Cryogenic MLI Boil-Off Calculator.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :data:`COATING_PRESETS` & :data:`CRYOGEN_PRESETS` — standard spacecraft
   optical coatings and ``LH2``/``LOX``/``LN2``/``LHe`` cryogens.
2. :func:`analyze_orbital_thermal_balance` & :func:`size_spacecraft_radiator_area`
   — steady-state hot-case & cold-case equilibrium temperatures (solar, albedo,
   planetary IR, internal dissipation, heater power) and radiator area sizing.
3. :func:`analyze_cryo_tank_boiloff` — Lockheed Modified MLI heat leak +
   conductive strut leak -> daily boil-off mass & %/day with strict Pint lengths.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'COATING_PRESETS',
    'CRYOGEN_PRESETS',
    'CryoBoilOffResult',
    'CryoTankSpec',
    'CryogenSpec',
    'SpacecraftThermalResult',
    'SpacecraftThermalSpec',
    'ThermalCoatingSpec',
    'analyze_cryo_tank_boiloff',
    'analyze_orbital_thermal_balance',
    'size_spacecraft_radiator_area',
]

_SIGMA_SB = 5.670374419e-8
_T_SPACE_K = 3.0


@dataclass(frozen=True)
class ThermalCoatingSpec:
    """Spacecraft exterior optical coating (solar absorptivity & IR emissivity)."""

    name: str
    absorptivity_alpha: float
    emissivity_epsilon: float


COATING_PRESETS: dict[str, ThermalCoatingSpec] = {
    'white_paint_z93': ThermalCoatingSpec('white_paint_z93', 0.17, 0.92),
    'osr_silver_teflon': ThermalCoatingSpec('osr_silver_teflon', 0.08, 0.80),
    'black_anodize': ThermalCoatingSpec('black_anodize', 0.88, 0.88),
    'polished_aluminum': ThermalCoatingSpec('polished_aluminum', 0.15, 0.05),
    'gold_kapton': ThermalCoatingSpec('gold_kapton', 0.35, 0.04),
}


@dataclass(frozen=True)
class CryogenSpec:
    """Cryogenic fluid normal boiling point, latent heat, and liquid density."""

    name: str
    boiling_temp_k: float
    latent_heat_kj_kg: float
    liquid_density_kg_m3: float


CRYOGEN_PRESETS: dict[str, CryogenSpec] = {
    'lh2': CryogenSpec('LH2', 20.28, 445.6, 70.85),
    'lox': CryogenSpec('LOX', 90.19, 213.1, 1141.0),
    'ln2': CryogenSpec('LN2', 77.36, 199.2, 807.0),
    'lhe': CryogenSpec('LHe', 4.22, 20.7, 124.9),
}


def _req_len_m(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 1000.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 m, got {mag}.')
    elif mag <= 0.0:
        raise ValueError(f'{name} must be > 0 m, got {mag}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _resolve_coating(coating: str | ThermalCoatingSpec) -> ThermalCoatingSpec:
    if isinstance(coating, ThermalCoatingSpec):
        if not (0.0 < coating.absorptivity_alpha <= 1.0) or not (0.0 < coating.emissivity_epsilon <= 1.0):
            raise ValueError(f'Invalid ThermalCoatingSpec: {coating!r}.')
        return coating
    key = str(coating).strip().lower().replace('-', '_')
    if key not in COATING_PRESETS:
        raise ValueError(f'Unknown coating preset {coating!r}; valid presets: {sorted(COATING_PRESETS)}.')
    return COATING_PRESETS[key]


def _resolve_cryogen(cryogen: str | CryogenSpec) -> CryogenSpec:
    if isinstance(cryogen, CryogenSpec):
        if cryogen.boiling_temp_k <= 0.0 or cryogen.latent_heat_kj_kg <= 0.0 or cryogen.liquid_density_kg_m3 <= 0.0:
            raise ValueError(f'Invalid CryogenSpec: {cryogen!r}.')
        return cryogen
    key = str(cryogen).strip().lower()
    if key not in CRYOGEN_PRESETS:
        raise ValueError(f'Unknown cryogen preset {cryogen!r}; valid presets: {sorted(CRYOGEN_PRESETS)}.')
    return CRYOGEN_PRESETS[key]


@dataclass(frozen=True)
class SpacecraftThermalSpec:
    """Orbital spacecraft steady-state hot-case / cold-case thermal specification."""

    radiating_area_m2: float
    solar_projected_area_m2: float
    earth_projected_area_m2: float
    coating: str | ThermalCoatingSpec = 'white_paint_z93'
    solar_flux_hot_w_m2: float = 1414.0
    albedo_factor: float = 0.30
    earth_view_factor: float = 0.25
    earth_ir_hot_w_m2: float = 250.0
    earth_ir_cold_w_m2: float = 215.0
    internal_power_hot_w: float = 250.0
    internal_power_cold_w: float = 50.0
    min_allowable_temp_c: float = -20.0
    max_allowable_temp_c: float = 60.0


@dataclass(frozen=True)
class SpacecraftThermalResult:
    """Orbital spacecraft hot-case and cold-case equilibrium thermal balance."""

    coating_name: str
    alpha_over_epsilon: float
    q_solar_hot_w: float
    q_albedo_hot_w: float
    q_earth_ir_hot_w: float
    q_total_hot_w: float
    q_total_cold_w: float
    hot_case_temp_k: float
    hot_case_temp_c: float
    cold_case_temp_k: float
    cold_case_temp_c: float
    survival_heater_power_w: float
    hot_case_ok: bool
    cold_case_ok: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_orbital_thermal_balance(spec: SpacecraftThermalSpec) -> SpacecraftThermalResult:
    """Compute steady-state orbital hot-case (sunlit) & cold-case (eclipse) temperatures."""
    a_rad = _req_float(spec.radiating_area_m2, 'radiating_area_m2', min_val=0.0, strict_min=True)
    a_sun = _req_float(spec.solar_projected_area_m2, 'solar_projected_area_m2', min_val=0.0)
    a_earth = _req_float(spec.earth_projected_area_m2, 'earth_projected_area_m2', min_val=0.0)
    s_hot = _req_float(spec.solar_flux_hot_w_m2, 'solar_flux_hot_w_m2', min_val=0.0)
    alb = _req_float(spec.albedo_factor, 'albedo_factor', min_val=0.0)
    f_e = _req_float(spec.earth_view_factor, 'earth_view_factor', min_val=0.0)
    ir_hot = _req_float(spec.earth_ir_hot_w_m2, 'earth_ir_hot_w_m2', min_val=0.0)
    ir_cold = _req_float(spec.earth_ir_cold_w_m2, 'earth_ir_cold_w_m2', min_val=0.0)
    p_hot = _req_float(spec.internal_power_hot_w, 'internal_power_hot_w', min_val=0.0)
    p_cold = _req_float(spec.internal_power_cold_w, 'internal_power_cold_w', min_val=0.0)
    if alb > 1.0 or f_e > 1.0:
        raise ValueError('albedo_factor and earth_view_factor must be in [0, 1].')

    coat = _resolve_coating(spec.coating)
    alpha, eps = coat.absorptivity_alpha, coat.emissivity_epsilon
    q_sun = alpha * a_sun * s_hot
    q_alb = alpha * a_earth * alb * f_e * s_hot
    q_ir_hot = eps * a_earth * ir_hot * f_e
    q_ir_cold = eps * a_earth * ir_cold * f_e

    q_tot_hot = q_sun + q_alb + q_ir_hot + p_hot
    q_tot_cold = q_ir_cold + p_cold

    denom = eps * _SIGMA_SB * a_rad
    t_hot_k = (q_tot_hot / denom + (_T_SPACE_K ** 4)) ** 0.25
    t_cold_k = (q_tot_cold / denom + (_T_SPACE_K ** 4)) ** 0.25
    t_hot_c = t_hot_k - 273.15
    t_cold_c = t_cold_k - 273.15

    t_min_k = spec.min_allowable_temp_c + 273.15
    q_req_min = denom * max(0.0, (t_min_k ** 4) - (_T_SPACE_K ** 4))
    heater_w = max(0.0, q_req_min - q_tot_cold)

    return SpacecraftThermalResult(
        coating_name=coat.name, alpha_over_epsilon=alpha / eps,
        q_solar_hot_w=q_sun, q_albedo_hot_w=q_alb, q_earth_ir_hot_w=q_ir_hot,
        q_total_hot_w=q_tot_hot, q_total_cold_w=q_tot_cold,
        hot_case_temp_k=t_hot_k, hot_case_temp_c=t_hot_c,
        cold_case_temp_k=t_cold_k, cold_case_temp_c=t_cold_c,
        survival_heater_power_w=heater_w,
        hot_case_ok=(t_hot_c <= spec.max_allowable_temp_c),
        cold_case_ok=(t_cold_c >= spec.min_allowable_temp_c),
    )


def size_spacecraft_radiator_area(
    q_reject_w: float,
    max_temp_c: float,
    coating: str | ThermalCoatingSpec = 'white_paint_z93',
    absorbed_env_flux_w_m2: float = 0.0,
) -> float:
    """Solve required spacecraft radiator area (m^2) to reject ``q_reject_w`` at ``max_temp_c``."""
    q_rej = _req_float(q_reject_w, 'q_reject_w', min_val=0.0, strict_min=True)
    t_k = _req_float(max_temp_c, 'max_temp_c', min_val=-270.0, strict_min=True) + 273.15
    q_env = _req_float(absorbed_env_flux_w_m2, 'absorbed_env_flux_w_m2', min_val=0.0)
    coat = _resolve_coating(coating)
    net_flux = coat.emissivity_epsilon * _SIGMA_SB * ((t_k ** 4) - (_T_SPACE_K ** 4)) - q_env
    if net_flux <= 0.0:
        raise ValueError('Radiator cannot reject heat: absorbed environment flux exceeds radiative emission.')
    return q_rej / net_flux


@dataclass(frozen=True)
class CryoTankSpec:
    """Cryogenic propellant/fluid storage tank with MLI & support struts (Pint lengths)."""

    tank_diameter: Any
    tank_cyl_length: Any
    cryogen: str | CryogenSpec = 'lh2'
    hot_boundary_temp_k: float = 250.0
    mli_layers: int = 40
    mli_layer_density_per_cm: float = 20.0
    mli_foil_emissivity: float = 0.031
    fill_fraction: float = 0.90
    n_struts: int = 6
    strut_diameter: Any = None
    strut_length: Any = None
    strut_conductivity_w_mk: float = 0.45


@dataclass(frozen=True)
class CryoBoilOffResult:
    """Lockheed Modified MLI + conductive strut heat leak and daily cryogen boil-off."""

    cryogen_name: str
    cold_temp_k: float
    hot_temp_k: float
    tank_surface_area_m2: float
    tank_volume_m3: float
    initial_cryogen_mass_kg: float
    mli_heat_flux_w_m2: float
    mli_heat_leak_w: float
    strut_heat_leak_w: float
    total_heat_leak_w: float
    boiloff_rate_kg_s: float
    daily_boiloff_kg: float
    daily_boiloff_pct: float
    days_to_empty: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_cryo_tank_boiloff(spec: CryoTankSpec) -> CryoBoilOffResult:
    """Compute Lockheed Modified MLI + strut conductive heat leak and daily boil-off."""
    d_m = _req_len_m(spec.tank_diameter, 'tank_diameter')
    l_cyl = _req_len_m(spec.tank_cyl_length, 'tank_cyl_length', allow_zero=True)
    cryo = _resolve_cryogen(spec.cryogen)
    t_h = _req_float(spec.hot_boundary_temp_k, 'hot_boundary_temp_k', min_val=cryo.boiling_temp_k, strict_min=True)
    if isinstance(spec.mli_layers, bool) or not isinstance(spec.mli_layers, int) or spec.mli_layers < 1:
        raise ValueError(f'mli_layers must be an integer >= 1, got {spec.mli_layers!r}.')
    n_bar = _req_float(spec.mli_layer_density_per_cm, 'mli_layer_density_per_cm', min_val=1.0)
    eps_f = _req_float(spec.mli_foil_emissivity, 'mli_foil_emissivity', min_val=0.0, strict_min=True)
    fill = _req_float(spec.fill_fraction, 'fill_fraction', min_val=0.0, strict_min=True)
    if fill > 1.0 or eps_f > 1.0:
        raise ValueError('fill_fraction and mli_foil_emissivity must be in (0, 1].')

    t_c = cryo.boiling_temp_k
    t_m = 0.5 * (t_h + t_c)
    area_m2 = math.pi * d_m * d_m + math.pi * d_m * l_cyl
    vol_m3 = (math.pi / 6.0) * (d_m ** 3) + 0.25 * math.pi * (d_m ** 2) * l_cyl
    m0_kg = cryo.liquid_density_kg_m3 * vol_m3 * fill

    # Lockheed Modified MLI correlation (NASA SP-8047, W/m^2)
    q_cond = (8.95e-8 * (n_bar ** 2.63) * t_m * (t_h - t_c)) / (spec.mli_layers + 1.0)
    q_rad = (5.39e-10 * eps_f * ((t_h ** 4.67) - (t_c ** 4.67))) / spec.mli_layers
    q_mli_flux = q_cond + q_rad
    q_mli_w = q_mli_flux * area_m2

    q_strut_w = 0.0
    if spec.n_struts > 0 and spec.strut_diameter is not None and spec.strut_length is not None:
        d_s = _req_len_m(spec.strut_diameter, 'strut_diameter')
        l_s = _req_len_m(spec.strut_length, 'strut_length')
        k_s = _req_float(spec.strut_conductivity_w_mk, 'strut_conductivity_w_mk', min_val=0.0, strict_min=True)
        q_strut_w = spec.n_struts * k_s * (0.25 * math.pi * d_s * d_s) * (t_h - t_c) / l_s

    q_tot_w = q_mli_w + q_strut_w
    mdot = q_tot_w / (cryo.latent_heat_kj_kg * 1000.0)
    daily_kg = mdot * 86400.0
    daily_pct = 100.0 * daily_kg / m0_kg
    days_empty = m0_kg / daily_kg if daily_kg > 0.0 else float('inf')

    return CryoBoilOffResult(
        cryogen_name=cryo.name, cold_temp_k=t_c, hot_temp_k=t_h,
        tank_surface_area_m2=area_m2, tank_volume_m3=vol_m3, initial_cryogen_mass_kg=m0_kg,
        mli_heat_flux_w_m2=q_mli_flux, mli_heat_leak_w=q_mli_w, strut_heat_leak_w=q_strut_w,
        total_heat_leak_w=q_tot_w, boiloff_rate_kg_s=mdot,
        daily_boiloff_kg=daily_kg, daily_boiloff_pct=daily_pct, days_to_empty=days_empty,
    )
