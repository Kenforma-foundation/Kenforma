"""Hydraulic Actuator, Servo-Valve Bandwidth & Natural Frequency Calculator.

Pure-Python + NumPy hydraulic servo-control sizing engine (zero OCC, PyQt6, or
OpenGL dependencies) following Merritt (1967) *Hydraulic Control Systems*:
  1. Effective fluid bulk modulus including entrained air (polytropic compression)
     and flexible hose compliance.
  2. Double-acting hydraulic actuator oil-column spring stiffness ``K_h``,
     undamped hydraulic natural frequency ``omega_h`` / ``f_h``, and damping
     ratio ``zeta_h`` (leakage + viscous damping).
  3. Servo-valve orifice flow gain, loaded actuator velocity, closed-loop
     tracking bandwidth estimate, and gas-charged accumulator peak-flow assist.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'HYDRAULIC_OIL_PRESETS',
    'AccumulatorAssistResult',
    'AccumulatorAssistSpec',
    'EffectiveBulkModulusResult',
    'HydraulicServoResult',
    'HydraulicServoSpec',
    'analyze_hydraulic_servo_actuator',
    'compute_effective_bulk_modulus',
    'size_servo_accumulator_assist',
]

HYDRAULIC_OIL_PRESETS: dict[str, dict[str, float]] = {
    'iso_vg46': {'bulk_modulus_mpa': 1500.0, 'density_kg_m3': 870.0},
    'mil_h_5606': {'bulk_modulus_mpa': 1400.0, 'density_kg_m3': 860.0},
    'skydrol_ld4': {'bulk_modulus_mpa': 1650.0, 'density_kg_m3': 1005.0},
    'water_glycol': {'bulk_modulus_mpa': 2100.0, 'density_kg_m3': 1060.0},
}

_STANDARD_ACCUMULATOR_L = (0.5, 1.0, 2.5, 4.0, 6.0, 10.0, 20.0, 32.0, 50.0, 75.0, 100.0)


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 50.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}.')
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


@dataclass(frozen=True)
class EffectiveBulkModulusResult:
    """Effective oil-air-hose bulk modulus at operating pressure."""

    oil_preset: str
    neat_bulk_modulus_mpa: float
    operating_pressure_mpa: float
    air_fraction_atm: float
    air_fraction_at_pressure: float
    hose_volume_ratio: float
    hose_bulk_modulus_mpa: float
    effective_bulk_modulus_mpa: float
    reduction_pct: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class HydraulicServoSpec:
    """Hydraulic servo-actuator & proportional/servo-valve specification."""

    bore_diameter: Any
    rod_diameter: Any
    stroke: Any
    moving_mass_kg: float
    supply_pressure_mpa: float = 21.0
    return_pressure_mpa: float = 0.5
    load_force_n: float = 5000.0
    valve_rated_flow_lpm: float = 40.0
    valve_rated_dp_mpa: float = 7.0
    valve_bandwidth_hz: float = 80.0
    dead_volume_fraction: float = 0.15
    double_rod: bool = True
    oil_preset: str = 'iso_vg46'
    air_fraction_atm: float = 0.005
    hose_volume_ratio: float = 0.10
    hose_bulk_modulus_mpa: float = 600.0
    leakage_coeff_lpm_per_mpa: float = 0.08
    viscous_damping_n_s_per_m: float = 800.0
    target_bandwidth_hz: float = 10.0
    target_velocity_m_s: float = 0.25


@dataclass(frozen=True)
class HydraulicServoResult:
    """Hydraulic oil-column stiffness, natural frequency, damping & bandwidth audit."""

    bore_diameter_mm: float
    rod_diameter_mm: float
    stroke_mm: float
    effective_area_m2: float
    total_trapped_volume_l: float
    effective_bulk_modulus_mpa: float
    oil_column_stiffness_n_per_m: float
    natural_freq_rad_s: float
    natural_freq_hz: float
    damping_ratio_zeta: float
    valve_flow_gain_lpm_per_sqrt_mpa: float
    load_pressure_mpa: float
    available_valve_dp_mpa: float
    available_flow_lpm: float
    max_loaded_velocity_m_s: float
    estimated_closed_loop_bw_hz: float
    meets_bandwidth: bool
    meets_velocity: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AccumulatorAssistSpec:
    """Gas-charged hydraulic accumulator peak-flow assist specification."""

    peak_flow_lpm: float
    pump_flow_lpm: float
    burst_duration_s: float
    max_pressure_mpa: float
    min_pressure_mpa: float
    precharge_ratio: float = 0.90
    polytropic_n: float = 1.4


@dataclass(frozen=True)
class AccumulatorAssistResult:
    """Required and standard commercial accumulator volume for peak-flow assist."""

    deficit_flow_lpm: float
    required_oil_volume_l: float
    precharge_pressure_mpa: float
    min_gas_volume_l: float
    recommended_standard_volume_l: float
    assist_needed: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def compute_effective_bulk_modulus(
    operating_pressure_mpa: float,
    *,
    oil_preset: str = 'iso_vg46',
    air_fraction_atm: float = 0.005,
    hose_volume_ratio: float = 0.0,
    hose_bulk_modulus_mpa: float = 600.0,
    polytropic_n: float = 1.4,
) -> EffectiveBulkModulusResult:
    """Compute effective hydraulic bulk modulus with entrained air & hose compliance."""
    if oil_preset not in HYDRAULIC_OIL_PRESETS:
        raise ValueError(f'oil_preset must be one of {sorted(HYDRAULIC_OIL_PRESETS)}, got {oil_preset!r}.')
    p_op = _req_float(operating_pressure_mpa, 'operating_pressure_mpa', min_val=0.1, strict_min=True)
    alpha0 = _req_float(air_fraction_atm, 'air_fraction_atm', min_val=0.0)
    if alpha0 >= 0.25:
        raise ValueError(f'air_fraction_atm must be < 0.25, got {alpha0}.')
    h_ratio = _req_float(hose_volume_ratio, 'hose_volume_ratio', min_val=0.0)
    beta_hose = _req_float(hose_bulk_modulus_mpa, 'hose_bulk_modulus_mpa', min_val=0.0, strict_min=True)
    n_poly = _req_float(polytropic_n, 'polytropic_n', min_val=1.0)

    beta_oil = HYDRAULIC_OIL_PRESETS[oil_preset]['bulk_modulus_mpa']
    p_atm = 0.101325
    alpha_p = alpha0 * ((p_atm / p_op) ** (1.0 / n_poly))
    beta_air = n_poly * p_op

    inv_beta_fluid = (1.0 - alpha_p) / beta_oil + (alpha_p / beta_air if alpha_p > 0.0 else 0.0)
    inv_beta_eff = inv_beta_fluid + (h_ratio / beta_hose)
    beta_eff = 1.0 / inv_beta_eff
    red_pct = max(0.0, 100.0 * (1.0 - beta_eff / beta_oil))

    return EffectiveBulkModulusResult(
        oil_preset=oil_preset,
        neat_bulk_modulus_mpa=float(beta_oil),
        operating_pressure_mpa=float(p_op),
        air_fraction_atm=float(alpha0),
        air_fraction_at_pressure=float(alpha_p),
        hose_volume_ratio=float(h_ratio),
        hose_bulk_modulus_mpa=float(beta_hose),
        effective_bulk_modulus_mpa=float(beta_eff),
        reduction_pct=float(red_pct),
    )


def analyze_hydraulic_servo_actuator(spec: HydraulicServoSpec) -> HydraulicServoResult:
    """Compute hydraulic actuator stiffness, natural frequency, damping & tracking bandwidth."""
    d_bore_mm = _req_len_mm(spec.bore_diameter, 'bore_diameter')
    d_rod_mm = _req_len_mm(spec.rod_diameter, 'rod_diameter')
    if d_rod_mm >= d_bore_mm:
        raise ValueError(f'rod_diameter ({d_rod_mm} mm) must be < bore_diameter ({d_bore_mm} mm).')
    stroke_mm = _req_len_mm(spec.stroke, 'stroke')
    mass_kg = _req_float(spec.moving_mass_kg, 'moving_mass_kg', min_val=0.0, strict_min=True)
    p_sup = _req_float(spec.supply_pressure_mpa, 'supply_pressure_mpa', min_val=0.5, strict_min=True)
    p_ret = _req_float(spec.return_pressure_mpa, 'return_pressure_mpa', min_val=0.0)
    if p_ret >= p_sup:
        raise ValueError('return_pressure_mpa must be < supply_pressure_mpa.')
    f_load = _req_float(spec.load_force_n, 'load_force_n', min_val=0.0)
    q_rated = _req_float(spec.valve_rated_flow_lpm, 'valve_rated_flow_lpm', min_val=0.0, strict_min=True)
    dp_rated = _req_float(spec.valve_rated_dp_mpa, 'valve_rated_dp_mpa', min_val=0.0, strict_min=True)
    bw_valve = _req_float(spec.valve_bandwidth_hz, 'valve_bandwidth_hz', min_val=0.0, strict_min=True)
    dead_frac = _req_float(spec.dead_volume_fraction, 'dead_volume_fraction', min_val=0.0)
    c_tp_lpm = _req_float(spec.leakage_coeff_lpm_per_mpa, 'leakage_coeff_lpm_per_mpa', min_val=0.0)
    b_visc = _req_float(spec.viscous_damping_n_s_per_m, 'viscous_damping_n_s_per_m', min_val=0.0)
    bw_target = _req_float(spec.target_bandwidth_hz, 'target_bandwidth_hz', min_val=0.0, strict_min=True)
    v_target = _req_float(spec.target_velocity_m_s, 'target_velocity_m_s', min_val=0.0)

    d_bore_m = d_bore_mm * 1e-3
    d_rod_m = d_rod_mm * 1e-3
    stroke_m = stroke_mm * 1e-3
    a_cap = 0.25 * math.pi * d_bore_m * d_bore_m
    a_rod = 0.25 * math.pi * (d_bore_m * d_bore_m - d_rod_m * d_rod_m)

    if spec.double_rod:
        a1 = a_rod
        a2 = a_rod
        a_eff = a_rod
    else:
        a1 = a_cap
        a2 = a_rod
        a_eff = 0.5 * (a_cap + a_rod)

    # Mid-stroke trapped chamber volumes (worst-case minimum oil-column stiffness).
    v1 = a1 * (0.5 * stroke_m) * (1.0 + dead_frac)
    v2 = a2 * (0.5 * stroke_m) * (1.0 + dead_frac)
    v_total = v1 + v2

    p_mean_mpa = 0.5 * (p_sup + p_ret)
    bm = compute_effective_bulk_modulus(
        p_mean_mpa,
        oil_preset=spec.oil_preset,
        air_fraction_atm=spec.air_fraction_atm,
        hose_volume_ratio=spec.hose_volume_ratio,
        hose_bulk_modulus_mpa=spec.hose_bulk_modulus_mpa,
    )
    beta_eff_pa = bm.effective_bulk_modulus_mpa * 1e6

    k_h = beta_eff_pa * ((a1 * a1) / v1 + (a2 * a2) / v2)
    omega_h = math.sqrt(k_h / mass_kg)
    f_h = omega_h / (2.0 * math.pi)

    # Damping ratio from internal leakage + viscous friction (Merritt Eq. 6-52).
    k_ce_m3_s_pa = (c_tp_lpm / 60000.0) / 1e6
    zeta_leak = (k_ce_m3_s_pa / a_eff) * math.sqrt(beta_eff_pa * mass_kg / v_total)
    zeta_visc = b_visc / (2.0 * math.sqrt(k_h * mass_kg))
    zeta_h = zeta_leak + zeta_visc

    # Servo-valve flow gain & loaded velocity.
    kv_gain = q_rated / math.sqrt(dp_rated)
    p_load_mpa = (f_load / a_eff) * 1e-6
    dp_avail = max(0.0, (p_sup - p_ret) - p_load_mpa)
    q_avail_lpm = kv_gain * math.sqrt(dp_avail)
    v_max_m_s = (q_avail_lpm / 60000.0) / a_eff

    # Conservative closed-loop tracking bandwidth estimate.
    damp_factor = min(1.0, max(0.35, zeta_h / 0.25))
    est_bw_hz = min(0.33 * f_h * damp_factor, 0.50 * bw_valve)
    meets_bw = bool(est_bw_hz >= bw_target)
    meets_vel = bool(v_max_m_s >= v_target)

    return HydraulicServoResult(
        d_bore_mm, d_rod_mm, stroke_mm, float(a_eff), float(v_total * 1000.0),
        float(bm.effective_bulk_modulus_mpa), float(k_h), float(omega_h), float(f_h),
        float(zeta_h), float(kv_gain), float(p_load_mpa), float(dp_avail),
        float(q_avail_lpm), float(v_max_m_s), float(est_bw_hz),
        meets_bw, meets_vel, bool(meets_bw and meets_vel),
    )


def size_servo_accumulator_assist(spec: AccumulatorAssistSpec) -> AccumulatorAssistResult:
    """Size a gas-charged bladder/piston accumulator for peak servo-valve burst flow."""
    q_peak = _req_float(spec.peak_flow_lpm, 'peak_flow_lpm', min_val=0.0)
    q_pump = _req_float(spec.pump_flow_lpm, 'pump_flow_lpm', min_val=0.0)
    t_burst = _req_float(spec.burst_duration_s, 'burst_duration_s', min_val=0.0, strict_min=True)
    p_max = _req_float(spec.max_pressure_mpa, 'max_pressure_mpa', min_val=0.5, strict_min=True)
    p_min = _req_float(spec.min_pressure_mpa, 'min_pressure_mpa', min_val=0.1, strict_min=True)
    if p_min >= p_max:
        raise ValueError('min_pressure_mpa must be < max_pressure_mpa.')
    pre_ratio = _req_float(spec.precharge_ratio, 'precharge_ratio', min_val=0.5, strict_min=True)
    if pre_ratio >= 0.98:
        raise ValueError('precharge_ratio must be < 0.98.')
    n_poly = _req_float(spec.polytropic_n, 'polytropic_n', min_val=1.0)

    deficit_lpm = max(0.0, q_peak - q_pump)
    p0 = pre_ratio * p_min
    if deficit_lpm <= 0.0:
        return AccumulatorAssistResult(0.0, 0.0, float(p0), 0.0, 0.0, False)

    dv_l = deficit_lpm * (t_burst / 60.0)
    denom = ((p0 / p_min) ** (1.0 / n_poly)) - ((p0 / p_max) ** (1.0 / n_poly))
    v0_l = dv_l / denom

    rec_l = _STANDARD_ACCUMULATOR_L[-1]
    for std_vol in _STANDARD_ACCUMULATOR_L:
        if std_vol >= v0_l:
            rec_l = std_vol
            break
    if v0_l > _STANDARD_ACCUMULATOR_L[-1]:
        rec_l = float(math.ceil(v0_l / 25.0) * 25.0)

    return AccumulatorAssistResult(
        float(deficit_lpm), float(dv_l), float(p0), float(v0_l), float(rec_l), True,
    )
