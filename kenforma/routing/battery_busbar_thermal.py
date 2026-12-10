"""Electrical v5: EV Battery-Pack Busbar Ampacity, Short-Circuit I^2t & Runaway Spacing.

Pure-Python engineering module (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`analyze_busbar_steady_state` — laminated/solid Cu & Al busbar DC/AC
   skin-depth resistance, convective + radiative steady-state temperature rise,
   and rated ampacity.
2. :func:`analyze_busbar_short_circuit` — adiabatic short-circuit ``I^2 t``
   temperature rise, fusing time, and peak electromagnetic Lorentz force between
   parallel busbars.
3. :func:`analyze_thermal_runaway_barrier` — 1D transient conduction thermal
   runaway propagation delay through aerogel/mica/ceramic barriers and minimum
   barrier thickness for a target delay (e.g. UN GTR 20 / GB 38031 300 s).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'BUSBAR_MATERIALS',
    'THERMAL_BARRIER_PRESETS',
    'BusbarSpec',
    'BusbarSteadyStateResult',
    'BusbarShortCircuitResult',
    'ThermalBarrierSpec',
    'ThermalBarrierResult',
    'analyze_busbar_steady_state',
    'analyze_busbar_short_circuit',
    'analyze_thermal_runaway_barrier',
]

_MU_0 = 4.0e-7 * math.pi  # H/m
_SIGMA_SB = 5.670374419e-8  # W/(m^2*K^4)

# name -> (rho_20_ohm_m, alpha_per_k, density_kg_m3, cp_j_kg_k, melt_c, default_emissivity)
BUSBAR_MATERIALS: dict[str, tuple[float, float, float, float, float, float]] = {
    'copper_c110': (1.724e-8, 0.00393, 8960.0, 385.0, 1085.0, 0.35),
    'aluminum_6101': (2.99e-8, 0.00403, 2700.0, 897.0, 650.0, 0.25),
    'aluminum_1100': (2.82e-8, 0.00403, 2710.0, 900.0, 645.0, 0.25),
}

# name -> (k_w_mk, density_kg_m3, cp_j_kg_k)
THERMAL_BARRIER_PRESETS: dict[str, tuple[float, float, float]] = {
    'aerogel': (0.018, 180.0, 1000.0),
    'mica': (0.25, 2100.0, 880.0),
    'ceramic_fiber': (0.08, 260.0, 1050.0),
    'silicone_foam': (0.06, 320.0, 1200.0),
}


def _req_len_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have [length] dimensionality, got {val.dimensionality}.')
    out = float(val.to('mm').magnitude)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {out!r}.')
    return out


def _req_num(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or (out < 0.0 if allow_zero else out <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return out


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


def _to_rounded_dict(obj: Any, digits: int = 6) -> dict[str, Any]:
    return {
        k: (round(v, digits) if isinstance(v, float) else v)
        for k, v in obj.__dict__.items()
    }


# ---------------------------------------------------------------------------
# 1. Busbar DC/AC Resistance, Steady-State Temp Rise & Ampacity
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BusbarSpec:
    """Specification for a solid or laminated Cu/Al battery-pack busbar."""

    material: str
    width: Any
    thickness: Any
    length: Any
    num_laminations: int = 1
    ambient_temp_c: float = 40.0
    max_temp_c: float = 105.0
    h_conv_w_m2k: float = 10.0
    frequency_hz: float = 0.0
    emissivity: float | None = None

    def __post_init__(self) -> None:
        if self.material not in BUSBAR_MATERIALS:
            raise ValueError(f'Unknown material {self.material!r}; choose from {tuple(BUSBAR_MATERIALS.keys())}.')
        _req_len_mm(self.width, 'width')
        _req_len_mm(self.thickness, 'thickness')
        _req_len_mm(self.length, 'length')
        _req_int(self.num_laminations, 'num_laminations', 1)
        t_amb = _req_num(self.ambient_temp_c, 'ambient_temp_c', allow_zero=True)
        t_max = _req_num(self.max_temp_c, 'max_temp_c')
        if t_max <= t_amb:
            raise ValueError(f'max_temp_c ({t_max} C) must exceed ambient_temp_c ({t_amb} C).')
        _req_num(self.h_conv_w_m2k, 'h_conv_w_m2k')
        _req_num(self.frequency_hz, 'frequency_hz', allow_zero=True)
        if self.emissivity is not None:
            eps = _req_num(self.emissivity, 'emissivity', allow_zero=True)
            if eps > 1.0:
                raise ValueError(f'emissivity must be in [0, 1], got {eps}.')

    def _geom_m(self) -> tuple[float, float, float, float, float]:
        w = _req_len_mm(self.width, 'width') * 1e-3
        t = _req_len_mm(self.thickness, 'thickness') * 1e-3
        length = _req_len_mm(self.length, 'length') * 1e-3
        area = self.num_laminations * w * t
        # Exposed outer surface area (laminations share outer perimeter; 1.0x perimeter per lamination if spaced)
        surf = 2.0 * (w + self.num_laminations * t) * length
        return w, t, length, area, surf


def _busbar_resistance_ohm(spec: BusbarSpec, temp_c: float) -> tuple[float, float, float | None]:
    rho_20, alpha, _, _, _, _ = BUSBAR_MATERIALS[spec.material]
    _, t_m, l_m, area_m2, _ = spec._geom_m()
    rho_t = rho_20 * (1.0 + alpha * (temp_c - 20.0))
    r_dc = (rho_t * l_m) / area_m2
    if spec.frequency_hz <= 0.0:
        return r_dc, r_dc, None
    delta_m = math.sqrt(rho_t / (math.pi * float(spec.frequency_hz) * _MU_0))
    k_ac = max(1.0, t_m / (2.0 * delta_m))
    return r_dc, r_dc * k_ac, delta_m * 1000.0


def _heat_rejection_w(spec: BusbarSpec, temp_c: float) -> float:
    _, _, _, _, _, def_eps = BUSBAR_MATERIALS[spec.material]
    eps = def_eps if spec.emissivity is None else float(spec.emissivity)
    _, _, _, _, surf_m2 = spec._geom_m()
    t_k = temp_c + 273.15
    t_amb_k = float(spec.ambient_temp_c) + 273.15
    q_conv = float(spec.h_conv_w_m2k) * (temp_c - float(spec.ambient_temp_c))
    q_rad = eps * _SIGMA_SB * (t_k ** 4 - t_amb_k ** 4)
    return surf_m2 * (q_conv + q_rad)


@dataclass(frozen=True)
class BusbarSteadyStateResult:
    """Busbar DC/AC resistance, steady-state temperature rise, and ampacity report."""

    material: str
    cross_section_mm2: float
    dc_resistance_mohm: float
    ac_resistance_mohm: float
    skin_depth_mm: float | None
    current_a: float
    voltage_drop_mv: float
    power_loss_w: float
    steady_state_temp_c: float
    temp_rise_c: float
    rated_ampacity_a: float
    within_temp_limit: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_busbar_steady_state(spec: BusbarSpec, current_a: float) -> BusbarSteadyStateResult:
    """Solve steady-state convective + radiative busbar temperature and ampacity."""
    if not isinstance(spec, BusbarSpec):
        raise TypeError(f'spec must be BusbarSpec, got {type(spec).__name__}.')
    i_amp = _req_num(current_a, 'current_a', allow_zero=True)
    _, _, _, area_m2, _ = spec._geom_m()
    _, _, _, _, melt_c, _ = BUSBAR_MATERIALS[spec.material]

    # Rated ampacity at max_temp_c
    _, r_ac_max, _ = _busbar_resistance_ohm(spec, float(spec.max_temp_c))
    q_max = _heat_rejection_w(spec, float(spec.max_temp_c))
    ampacity_a = math.sqrt(q_max / r_ac_max)

    # Bisection for steady-state temperature T where I^2 * R_ac(T) == Q_rej(T)
    t_lo = float(spec.ambient_temp_c)
    t_hi = melt_c
    if i_amp == 0.0:
        t_ss = t_lo
    else:
        for _ in range(80):
            t_mid = 0.5 * (t_lo + t_hi)
            _, r_mid, _ = _busbar_resistance_ohm(spec, t_mid)
            if (i_amp * i_amp * r_mid) > _heat_rejection_w(spec, t_mid):
                t_lo = t_mid
            else:
                t_hi = t_mid
        t_ss = 0.5 * (t_lo + t_hi)

    r_dc, r_ac, skin_mm = _busbar_resistance_ohm(spec, t_ss)
    p_loss = i_amp * i_amp * r_ac
    v_drop_mv = i_amp * r_ac * 1000.0
    return BusbarSteadyStateResult(
        material=spec.material, cross_section_mm2=area_m2 * 1e6,
        dc_resistance_mohm=r_dc * 1000.0, ac_resistance_mohm=r_ac * 1000.0,
        skin_depth_mm=skin_mm, current_a=i_amp, voltage_drop_mv=v_drop_mv,
        power_loss_w=p_loss, steady_state_temp_c=t_ss,
        temp_rise_c=t_ss - float(spec.ambient_temp_c),
        rated_ampacity_a=ampacity_a, within_temp_limit=bool(t_ss <= float(spec.max_temp_c)),
    )


# ---------------------------------------------------------------------------
# 2. Adiabatic Short-Circuit I^2t Heating & Lorentz Force
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BusbarShortCircuitResult:
    """Adiabatic short-circuit I^2t heating, fusing time, and Lorentz force report."""

    fault_current_a: float
    fault_duration_s: float
    applied_i2t_a2s: float
    final_temp_c: float
    fusing_time_s: float
    fusing_i2t_a2s: float
    lorentz_force_n_per_m: float
    total_lorentz_force_n: float
    survived_without_melting: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_busbar_short_circuit(
    spec: BusbarSpec,
    fault_current_a: float,
    fault_duration_s: float,
    busbar_center_spacing: Any,
    *,
    operating_temp_c: float = 85.0,
) -> BusbarShortCircuitResult:
    """Evaluate IEC 60949 adiabatic I^2t heating, fusing time, and parallel Lorentz force."""
    if not isinstance(spec, BusbarSpec):
        raise TypeError(f'spec must be BusbarSpec, got {type(spec).__name__}.')
    i_f = _req_num(fault_current_a, 'fault_current_a')
    t_f = _req_num(fault_duration_s, 'fault_duration_s')
    spacing_m = _req_len_mm(busbar_center_spacing, 'busbar_center_spacing') * 1e-3
    t_0 = _req_num(operating_temp_c, 'operating_temp_c', allow_zero=True)

    rho_20, alpha, rho_m, cp, melt_c, _ = BUSBAR_MATERIALS[spec.material]
    if t_0 >= melt_c:
        raise ValueError(f'operating_temp_c ({t_0} C) must be < melting temp ({melt_c} C).')
    _, _, l_m, area_m2, _ = spec._geom_m()

    beta = (1.0 / alpha) - 20.0  # reciprocal temperature coeff offset (C)
    k_coeff = (alpha * rho_20) / (rho_m * cp * area_m2 * area_m2)
    i2t_applied = i_f * i_f * t_f

    # Exact adiabatic integral: ln((T_f + beta)/(T_0 + beta)) = k_coeff * I^2 * t
    fusing_i2t = math.log((melt_c + beta) / (t_0 + beta)) / k_coeff
    fusing_time = fusing_i2t / (i_f * i_f)
    exp_arg = min(k_coeff * i2t_applied, 50.0)
    t_final = (t_0 + beta) * math.exp(exp_arg) - beta

    f_per_m = (_MU_0 / (2.0 * math.pi)) * (i_f * i_f) / spacing_m
    return BusbarShortCircuitResult(
        fault_current_a=i_f, fault_duration_s=t_f, applied_i2t_a2s=i2t_applied,
        final_temp_c=min(t_final, melt_c), fusing_time_s=fusing_time,
        fusing_i2t_a2s=fusing_i2t, lorentz_force_n_per_m=f_per_m,
        total_lorentz_force_n=f_per_m * l_m,
        survived_without_melting=bool(t_final < melt_c),
    )


# ---------------------------------------------------------------------------
# 3. Cell-to-Cell Thermal Runaway Propagation Barrier Sizing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ThermalBarrierSpec:
    """1D transient conduction specification for an EV cell-to-cell thermal barrier."""

    barrier_material: str
    barrier_thickness: Any
    cell_contact_area_mm2: float
    adjacent_cell_mass_kg: float
    adjacent_cell_cp_j_kg_k: float = 1000.0
    runaway_temp_c: float = 650.0
    initial_temp_c: float = 45.0
    trigger_temp_c: float = 130.0

    def __post_init__(self) -> None:
        if self.barrier_material not in THERMAL_BARRIER_PRESETS:
            raise ValueError(
                f'Unknown barrier_material {self.barrier_material!r}; '
                f'choose from {tuple(THERMAL_BARRIER_PRESETS.keys())}.'
            )
        _req_len_mm(self.barrier_thickness, 'barrier_thickness')
        _req_num(self.cell_contact_area_mm2, 'cell_contact_area_mm2')
        _req_num(self.adjacent_cell_mass_kg, 'adjacent_cell_mass_kg')
        _req_num(self.adjacent_cell_cp_j_kg_k, 'adjacent_cell_cp_j_kg_k')
        t_init = _req_num(self.initial_temp_c, 'initial_temp_c', allow_zero=True)
        t_trig = _req_num(self.trigger_temp_c, 'trigger_temp_c')
        t_hot = _req_num(self.runaway_temp_c, 'runaway_temp_c')
        if not (t_init < t_trig < t_hot):
            raise ValueError(
                f'Temperatures must satisfy initial ({t_init}) < trigger ({t_trig}) < runaway ({t_hot}).'
            )


@dataclass(frozen=True)
class ThermalBarrierResult:
    """Propagation delay, heat flux, and minimum barrier thickness for target delay."""

    barrier_material: str
    barrier_thickness_mm: float
    thermal_diffusivity_mm2_s: float
    breakthrough_lag_s: float
    cell_heating_time_s: float
    time_to_trigger_s: float
    steady_heat_flux_w: float
    target_delay_s: float
    min_barrier_thickness_mm: float
    meets_target_delay: bool

    def to_dict(self) -> dict[str, Any]:
        return _to_rounded_dict(self)


def analyze_thermal_runaway_barrier(
    spec: ThermalBarrierSpec,
    *,
    target_delay_s: float = 300.0,
) -> ThermalBarrierResult:
    """Compute 1D transient propagation delay and required minimum barrier thickness."""
    if not isinstance(spec, ThermalBarrierSpec):
        raise TypeError(f'spec must be ThermalBarrierSpec, got {type(spec).__name__}.')
    t_target = _req_num(target_delay_s, 'target_delay_s')
    k_b, rho_b, cp_b = THERMAL_BARRIER_PRESETS[spec.barrier_material]

    l_m = _req_len_mm(spec.barrier_thickness, 'barrier_thickness') * 1e-3
    area_m2 = float(spec.cell_contact_area_mm2) * 1e-6
    c_cell = float(spec.adjacent_cell_mass_kg) * float(spec.adjacent_cell_cp_j_kg_k)
    dt_cell = float(spec.trigger_temp_c) - float(spec.initial_temp_c)
    dt_drive = float(spec.runaway_temp_c) - 0.5 * (float(spec.initial_temp_c) + float(spec.trigger_temp_c))

    alpha_b = k_b / (rho_b * cp_b)  # m^2/s
    t_lag = (l_m * l_m) / (6.0 * alpha_b)
    q_steady = (k_b * area_m2 * dt_drive) / l_m
    t_heat = (c_cell * dt_cell) / q_steady
    t_total = t_lag + t_heat

    # Solve quadratic: a_q * L^2 + b_q * L - t_target = 0 for min L (m)
    a_q = 1.0 / (6.0 * alpha_b)
    b_q = (c_cell * dt_cell) / (k_b * area_m2 * dt_drive)
    l_min_m = (-b_q + math.sqrt(b_q * b_q + 4.0 * a_q * t_target)) / (2.0 * a_q)

    return ThermalBarrierResult(
        barrier_material=spec.barrier_material,
        barrier_thickness_mm=l_m * 1000.0,
        thermal_diffusivity_mm2_s=alpha_b * 1e6,
        breakthrough_lag_s=t_lag,
        cell_heating_time_s=t_heat,
        time_to_trigger_s=t_total,
        steady_heat_flux_w=q_steady,
        target_delay_s=t_target,
        min_barrier_thickness_mm=l_min_m * 1000.0,
        meets_target_delay=bool(t_total >= t_target),
    )
