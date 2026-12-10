"""Physics: Pneumatic Cylinder, ISO 6358 Orifice Flow & Air-Consumption Calculator.

Pure-Python + NumPy (zero OCC/Qt/OpenGL imports). Provides:

1. :func:`analyze_iso6358_valve_flow` — ISO 6358 choked & elliptical subsonic
   pneumatic valve flow (sonic conductance ``C``, critical pressure ratio ``b``)
   in NL/s, NL/min, SCFM, and kg/s.
2. :func:`analyze_pneumatic_cylinder` — double-acting cylinder extend/retract
   theoretical & effective forces (seal friction + back-pressure), kinetic
   energy & end-cushioning deceleration check, chamber fill/exhaust time, and
   cycle air consumption (NL/min & SCFM) with strict Pint length validation.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'ISO6358ValveFlowResult',
    'PneumaticCylinderResult',
    'PneumaticCylinderSpec',
    'analyze_iso6358_valve_flow',
    'analyze_pneumatic_cylinder',
]

_T0_ANR_K = 293.15
_RHO0_ANR_KG_M3 = 1.185
_NL_PER_SCF = 28.316846592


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
class ISO6358ValveFlowResult:
    """ISO 6358 pneumatic valve/orifice choked or subsonic flow result."""

    sonic_conductance_c_dm3_s_bar: float
    critical_pressure_ratio_b: float
    p1_abs_kpa: float
    p2_abs_kpa: float
    pressure_ratio: float
    is_choked: bool
    flow_nl_s: float
    flow_nl_min: float
    flow_scfm: float
    mass_flow_kg_s: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_iso6358_valve_flow(
    sonic_conductance_c_dm3_s_bar: float,
    critical_pressure_ratio_b: float,
    p1_abs_kpa: float,
    p2_abs_kpa: float,
    temp_c: float = 20.0,
) -> ISO6358ValveFlowResult:
    """Compute ISO 6358 pneumatic valve flow rate (NL/s, NL/min, SCFM, kg/s)."""
    c_val = _req_float(sonic_conductance_c_dm3_s_bar, 'sonic_conductance_c_dm3_s_bar', min_val=0.0, strict_min=True)
    b_val = _req_float(critical_pressure_ratio_b, 'critical_pressure_ratio_b', min_val=0.0, strict_min=True)
    if b_val >= 1.0:
        raise ValueError(f'critical_pressure_ratio_b must be in (0, 1), got {b_val}.')
    p1 = _req_float(p1_abs_kpa, 'p1_abs_kpa', min_val=0.0, strict_min=True)
    p2 = _req_float(p2_abs_kpa, 'p2_abs_kpa', min_val=0.0, strict_min=True)
    if p2 >= p1:
        raise ValueError(f'p2_abs_kpa ({p2}) must be strictly less than p1_abs_kpa ({p1}).')
    t_k = _req_float(temp_c, 'temp_c', min_val=-273.15, strict_min=True) + 273.15

    ratio = p2 / p1
    p1_bar = p1 / 100.0
    temp_factor = math.sqrt(_T0_ANR_K / t_k)
    q_choked = c_val * p1_bar * temp_factor
    is_choked = ratio <= b_val
    if is_choked:
        q_nl_s = q_choked
    else:
        sub_arg = max(0.0, 1.0 - ((ratio - b_val) / (1.0 - b_val)) ** 2)
        q_nl_s = q_choked * math.sqrt(sub_arg)

    q_nl_min = 60.0 * q_nl_s
    q_scfm = q_nl_min / _NL_PER_SCF
    mdot = (q_nl_s * 1e-3) * _RHO0_ANR_KG_M3
    return ISO6358ValveFlowResult(
        sonic_conductance_c_dm3_s_bar=c_val,
        critical_pressure_ratio_b=b_val,
        p1_abs_kpa=p1,
        p2_abs_kpa=p2,
        pressure_ratio=ratio,
        is_choked=is_choked,
        flow_nl_s=q_nl_s,
        flow_nl_min=q_nl_min,
        flow_scfm=q_scfm,
        mass_flow_kg_s=mdot,
    )


@dataclass(frozen=True)
class PneumaticCylinderSpec:
    """Double-acting pneumatic cylinder specification (strict Pint lengths)."""

    bore_diameter: Any
    rod_diameter: Any
    stroke: Any
    supply_gauge_kpa: float = 600.0
    back_pressure_gauge_kpa: float = 0.0
    ambient_abs_kpa: float = 101.325
    seal_friction_fraction: float = 0.10
    moving_mass_kg: float = 5.0
    target_velocity_m_s: float = 0.5
    cushion_length: Any = None
    max_cushion_pressure_kpa: float = 2500.0
    cycles_per_min: float = 20.0
    valve_sonic_conductance_c: float = 2.5
    valve_b_ratio: float = 0.30
    temp_c: float = 20.0


@dataclass(frozen=True)
class PneumaticCylinderResult:
    """Double-acting cylinder force, cushioning, stroke-time & air-consumption audit."""

    bore_diameter_mm: float
    rod_diameter_mm: float
    stroke_mm: float
    extend_area_mm2: float
    retract_area_mm2: float
    extend_force_theoretical_n: float
    retract_force_theoretical_n: float
    extend_force_effective_n: float
    retract_force_effective_n: float
    kinetic_energy_j: float
    cushion_length_mm: float
    cushion_deceleration_m_s2: float
    cushion_peak_pressure_kpa: float
    cushioning_ok: bool
    valve_flow_nl_s: float
    extend_fill_time_s: float
    retract_fill_time_s: float
    free_air_per_cycle_nl: float
    air_consumption_nl_min: float
    air_consumption_scfm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_pneumatic_cylinder(spec: PneumaticCylinderSpec) -> PneumaticCylinderResult:
    """Evaluate double-acting cylinder forces, end cushioning, fill times, and air consumption."""
    d_bore = _req_len_mm(spec.bore_diameter, 'bore_diameter')
    d_rod = _req_len_mm(spec.rod_diameter, 'rod_diameter')
    stroke = _req_len_mm(spec.stroke, 'stroke')
    if d_rod >= d_bore:
        raise ValueError(f'rod_diameter ({d_rod} mm) must be < bore_diameter ({d_bore} mm).')

    p_sup = _req_float(spec.supply_gauge_kpa, 'supply_gauge_kpa', min_val=0.0, strict_min=True)
    p_back = _req_float(spec.back_pressure_gauge_kpa, 'back_pressure_gauge_kpa', min_val=0.0)
    p_atm = _req_float(spec.ambient_abs_kpa, 'ambient_abs_kpa', min_val=0.0, strict_min=True)
    f_seal = _req_float(spec.seal_friction_fraction, 'seal_friction_fraction', min_val=0.0)
    if f_seal >= 0.5:
        raise ValueError(f'seal_friction_fraction must be in [0, 0.5), got {f_seal}.')
    mass_kg = _req_float(spec.moving_mass_kg, 'moving_mass_kg', min_val=0.0)
    vel = _req_float(spec.target_velocity_m_s, 'target_velocity_m_s', min_val=0.0)
    p_cush_max = _req_float(spec.max_cushion_pressure_kpa, 'max_cushion_pressure_kpa', min_val=0.0, strict_min=True)
    cpm = _req_float(spec.cycles_per_min, 'cycles_per_min', min_val=0.0)

    cush_mm = min(20.0, 0.5 * stroke) if spec.cushion_length is None else _req_len_mm(spec.cushion_length, 'cushion_length')
    if cush_mm > stroke:
        raise ValueError(f'cushion_length ({cush_mm} mm) cannot exceed stroke ({stroke} mm).')

    a_ext = 0.25 * math.pi * (d_bore ** 2)
    a_ret = 0.25 * math.pi * (d_bore ** 2 - d_rod ** 2)

    f_ext_th = (p_sup * 1e-3) * a_ext
    f_ret_th = (p_sup * 1e-3) * a_ret
    f_ext_eff = max(0.0, (1.0 - f_seal) * f_ext_th - (p_back * 1e-3) * a_ret)
    f_ret_eff = max(0.0, (1.0 - f_seal) * f_ret_th - (p_back * 1e-3) * a_ext)

    ke_j = 0.5 * mass_kg * (vel ** 2)
    cush_m = cush_mm * 1e-3
    a_decel = (vel ** 2) / (2.0 * cush_m)
    f_decel = ke_j / cush_m
    p_cush_kpa = ((f_decel + f_ext_eff) / (a_ret * 1e-6)) * 1e-3

    valve = analyze_iso6358_valve_flow(
        spec.valve_sonic_conductance_c, spec.valve_b_ratio, p_sup + p_atm, p_atm, temp_c=spec.temp_c
    )
    v_ext_l = a_ext * stroke * 1e-6
    v_ret_l = a_ret * stroke * 1e-6
    comp_ratio = (p_sup + p_atm) / p_atm

    t_ext = (v_ext_l * comp_ratio) / valve.flow_nl_s
    t_ret = (v_ret_l * comp_ratio) / valve.flow_nl_s
    free_air_cycle = (v_ext_l + v_ret_l) * comp_ratio
    nl_min = free_air_cycle * cpm
    scfm = nl_min / _NL_PER_SCF

    return PneumaticCylinderResult(
        bore_diameter_mm=d_bore, rod_diameter_mm=d_rod, stroke_mm=stroke,
        extend_area_mm2=a_ext, retract_area_mm2=a_ret,
        extend_force_theoretical_n=f_ext_th, retract_force_theoretical_n=f_ret_th,
        extend_force_effective_n=f_ext_eff, retract_force_effective_n=f_ret_eff,
        kinetic_energy_j=ke_j, cushion_length_mm=cush_mm,
        cushion_deceleration_m_s2=a_decel, cushion_peak_pressure_kpa=p_cush_kpa,
        cushioning_ok=(p_cush_kpa <= p_cush_max),
        valve_flow_nl_s=valve.flow_nl_s, extend_fill_time_s=t_ext, retract_fill_time_s=t_ret,
        free_air_per_cycle_nl=free_air_cycle, air_consumption_nl_min=nl_min,
        air_consumption_scfm=scfm,
    )
