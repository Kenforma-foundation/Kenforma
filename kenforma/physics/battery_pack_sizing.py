"""Li-Ion Battery Pack Architecture (NsNp), Fast-Charge Thermal Limit & Cycle-Life Fade.

Pure-Python + NumPy traction/aerospace battery-pack sizing engine (zero OCC,
PyQt6, or OpenGL dependencies):
  1. Cell presets (``cell_21700_nmc``, ``cell_lfp_prismatic``,
     ``cell_4680_high_energy``).
  2. ``NsNp`` pack voltage, capacity, energy, internal resistance, peak C-rate
     voltage sag & power, gravimetric (Wh/kg) and volumetric (Wh/L) density.
  3. Fast-charge ``I^2 R`` Joule heating vs active cooling conductance,
     equilibrium cell temperature rise, and thermally sustainable C-rate limit.
  4. Arrhenius temperature + C-rate + DoD cycle-life fade to 80% SOH.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'BATTERY_CELL_PRESETS',
    'BatteryPackResult',
    'BatteryPackSpec',
    'analyze_battery_pack',
]

_KB_EV_PER_K = 8.617333262e-5

BATTERY_CELL_PRESETS: dict[str, dict[str, float]] = {
    'cell_21700_nmc': {
        'v_nom': 3.63, 'v_max': 4.20, 'v_min': 2.50, 'cap_ah': 5.0,
        'dcir_mohm': 14.0, 'mass_g': 69.0, 'vol_ml': 24.2,
        'max_charge_c': 2.0, 'max_discharge_c': 4.0,
        'base_cycles_80soh': 1200.0, 'ea_ev': 0.35, 't_max_c': 55.0,
    },
    'cell_lfp_prismatic': {
        'v_nom': 3.20, 'v_max': 3.65, 'v_min': 2.50, 'cap_ah': 100.0,
        'dcir_mohm': 0.45, 'mass_g': 1950.0, 'vol_ml': 950.0,
        'max_charge_c': 1.5, 'max_discharge_c': 3.0,
        'base_cycles_80soh': 3500.0, 'ea_ev': 0.30, 't_max_c': 55.0,
    },
    'cell_4680_high_energy': {
        'v_nom': 3.70, 'v_max': 4.20, 'v_min': 2.80, 'cap_ah': 25.0,
        'dcir_mohm': 4.5, 'mass_g': 355.0, 'vol_ml': 133.0,
        'max_charge_c': 2.5, 'max_discharge_c': 5.0,
        'base_cycles_80soh': 1500.0, 'ea_ev': 0.35, 't_max_c': 55.0,
    },
}


def _req_int(val: Any, name: str, *, min_val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    iv = int(val)
    if iv < min_val:
        raise ValueError(f'{name} must be >= {min_val}, got {iv}.')
    return iv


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
class BatteryPackSpec:
    """NsNp Li-ion battery pack electrical, thermal & cycle-life specification."""

    cell_preset: str
    n_series: int
    n_parallel: int
    peak_discharge_c: float = 2.0
    fast_charge_c: float = 1.5
    ambient_temp_c: float = 25.0
    cooling_conductance_w_per_k: float = 150.0
    interconnect_resistance_mohm: float = 0.25
    pack_mass_overhead_ratio: float = 0.25
    pack_vol_overhead_ratio: float = 0.35
    dod_fraction: float = 0.80


@dataclass(frozen=True)
class BatteryPackResult:
    """Li-ion battery pack electrical, thermal, energy-density & cycle-life audit."""

    cell_preset: str
    configuration: str
    n_series: int
    n_parallel: int
    total_cells: int
    nominal_voltage_v: float
    max_voltage_v: float
    min_voltage_v: float
    pack_capacity_ah: float
    pack_energy_kwh: float
    pack_dcir_ohm: float
    peak_discharge_current_a: float
    peak_voltage_sag_v: float
    peak_loaded_voltage_v: float
    peak_discharge_power_kw: float
    fast_charge_current_a: float
    fast_charge_heat_w: float
    fast_charge_temp_rise_c: float
    fast_charge_cell_temp_c: float
    max_thermal_charge_c: float
    charge_time_10_to_80_min: float
    cells_mass_kg: float
    pack_mass_kg: float
    pack_volume_l: float
    gravimetric_wh_per_kg: float
    volumetric_wh_per_l: float
    arrhenius_accel_factor: float
    cycles_to_80_soh: float
    lifetime_throughput_mwh: float
    thermal_ok: bool
    voltage_sag_ok: bool
    c_rate_ok: bool
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_battery_pack(spec: BatteryPackSpec) -> BatteryPackResult:
    """Size an NsNp Li-ion battery pack for power, fast-charge thermal limit & cycle life."""
    if spec.cell_preset not in BATTERY_CELL_PRESETS:
        raise ValueError(f'cell_preset must be one of {sorted(BATTERY_CELL_PRESETS)}, got {spec.cell_preset!r}.')

    ns = _req_int(spec.n_series, 'n_series', min_val=1)
    np_par = _req_int(spec.n_parallel, 'n_parallel', min_val=1)
    c_dis = _req_float(spec.peak_discharge_c, 'peak_discharge_c', min_val=0.0, strict_min=True)
    c_chg = _req_float(spec.fast_charge_c, 'fast_charge_c', min_val=0.0, strict_min=True)
    t_amb = _req_float(spec.ambient_temp_c, 'ambient_temp_c', min_val=-40.0)
    ua_w_k = _req_float(spec.cooling_conductance_w_per_k, 'cooling_conductance_w_per_k', min_val=0.0, strict_min=True)
    r_bus_mohm = _req_float(spec.interconnect_resistance_mohm, 'interconnect_resistance_mohm', min_val=0.0)
    m_oh = _req_float(spec.pack_mass_overhead_ratio, 'pack_mass_overhead_ratio', min_val=0.0)
    v_oh = _req_float(spec.pack_vol_overhead_ratio, 'pack_vol_overhead_ratio', min_val=0.0)
    dod = _req_float(spec.dod_fraction, 'dod_fraction', min_val=0.05)
    if dod > 1.0:
        raise ValueError(f'dod_fraction must be <= 1.0, got {dod}.')

    cell = BATTERY_CELL_PRESETS[spec.cell_preset]
    n_cells = ns * np_par
    v_nom = ns * cell['v_nom']
    v_max = ns * cell['v_max']
    v_min = ns * cell['v_min']
    cap_ah = np_par * cell['cap_ah']
    energy_kwh = (v_nom * cap_ah) / 1000.0

    # Pack internal resistance: Ns groups in series, each has Np cells in parallel + busbar weld.
    r_pack_ohm = ns * ((cell['dcir_mohm'] * 1e-3) / np_par + r_bus_mohm * 1e-3)

    # Peak discharge voltage sag and power.
    i_peak = c_dis * cap_ah
    v_sag = i_peak * r_pack_ohm
    v_loaded = v_nom - v_sag
    p_peak_kw = max(0.0, v_loaded * i_peak / 1000.0)

    # Fast-charge Joule heating vs active cooling capacity.
    i_chg = c_chg * cap_ah
    q_chg_w = i_chg * i_chg * r_pack_ohm
    dt_chg = q_chg_w / ua_w_k
    t_cell_chg = t_amb + dt_chg
    q_cool_max = ua_w_k * max(cell['t_max_c'] - t_amb, 0.0)
    i_chg_max_th = math.sqrt(q_cool_max / max(r_pack_ohm, 1e-12))
    max_th_c = i_chg_max_th / cap_ah
    t_10_80_min = (0.70 / c_chg) * 60.0

    # Mass, volume & energy densities.
    cells_mass_kg = (n_cells * cell['mass_g']) / 1000.0
    pack_mass_kg = cells_mass_kg * (1.0 + m_oh)
    cells_vol_l = (n_cells * cell['vol_ml']) / 1000.0
    pack_vol_l = cells_vol_l * (1.0 + v_oh)
    wh_per_kg = (energy_kwh * 1000.0) / pack_mass_kg
    wh_per_l = (energy_kwh * 1000.0) / pack_vol_l

    # Arrhenius temperature + C-rate + DoD cycle-life fade to 80% SOH.
    t_ref_k = 298.15
    t_op_k = max(233.15, t_cell_chg + 273.15)
    af_temp = math.exp((cell['ea_ev'] / _KB_EV_PER_K) * ((1.0 / t_ref_k) - (1.0 / t_op_k)))
    af_crate = (max(c_chg, 0.25) ** 0.65)
    af_dod = (dod / 0.80) ** 1.3
    cycles_80 = cell['base_cycles_80soh'] / max(af_temp * af_crate * af_dod, 1e-9)
    throughput_mwh = (cycles_80 * dod * energy_kwh * 0.90) / 1000.0

    thermal_ok = bool(t_cell_chg <= cell['t_max_c'])
    sag_ok = bool(v_loaded >= v_min)
    c_ok = bool(c_chg <= cell['max_charge_c'] and c_dis <= cell['max_discharge_c'])
    passes = bool(thermal_ok and sag_ok and c_ok)

    return BatteryPackResult(
        spec.cell_preset, f'{ns}S{np_par}P', ns, np_par, n_cells,
        float(v_nom), float(v_max), float(v_min), float(cap_ah), float(energy_kwh),
        float(r_pack_ohm), float(i_peak), float(v_sag), float(v_loaded), float(p_peak_kw),
        float(i_chg), float(q_chg_w), float(dt_chg), float(t_cell_chg), float(max_th_c),
        float(t_10_80_min), float(cells_mass_kg), float(pack_mass_kg), float(pack_vol_l),
        float(wh_per_kg), float(wh_per_l), float(af_temp), float(cycles_80),
        float(throughput_mwh), thermal_ok, sag_ok, c_ok, passes,
    )
