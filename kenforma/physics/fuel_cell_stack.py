"""PEM Fuel-Cell Stack Polarization Curve, BoP Stoichiometry & Thermal Rejection.

Pure-Python + NumPy PEMFC electrochemistry & balance-of-plant engine (zero OCC,
PyQt6, or OpenGL dependencies) following O'Hayre *Fuel Cell Fundamentals* and
Larminie & Dicks *Fuel Cell Systems Explained*:
  1. Nernst open-circuit voltage ``E_ocv(T, P_H2, P_O2)``, Tafel activation,
     membrane ohmic, and mass-transport concentration overpotentials.
  2. Full polarization & power-density curve ``V(j)`` with peak power lookup.
  3. Faraday's law H2/air/water stoichiometry mass flows (g/s), net electrical
     power, LHV/HHV efficiency, and waste-heat radiator rejection (kW).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'PEMFuelCellResult',
    'PEMFuelCellSpec',
    'PolarizationPoint',
    'analyze_pem_fuel_cell_stack',
    'generate_polarization_curve',
]

_R_GAS = 8.314462618
_FARADAY = 96485.33212
_V_LHV = 1.253
_V_HHV = 1.481
_M_H2 = 2.01588
_M_O2 = 31.9988
_M_H2O = 18.01528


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
class PEMFuelCellSpec:
    """PEM fuel-cell stack electrochemistry & BoP operating specification."""

    n_cells: int
    active_area_cm2: float
    current_density_a_cm2: float = 0.80
    operating_temp_c: float = 80.0
    p_h2_bar: float = 2.0
    p_air_bar: float = 2.0
    h2_stoich: float = 1.20
    air_stoich: float = 2.00
    area_specific_resistance_ohm_cm2: float = 0.12
    exchange_current_j0_a_cm2: float = 1.0e-4
    limiting_current_jl_a_cm2: float = 1.80
    alpha_charge_transfer: float = 0.50
    concentration_coeff_b_v: float = 0.06
    bop_parasitic_fraction: float = 0.08
    coolant_delta_t_c: float = 10.0


@dataclass(frozen=True)
class PolarizationPoint:
    """Single point on a PEMFC polarization and power-density curve."""

    current_density_a_cm2: float
    cell_voltage_v: float
    activation_loss_v: float
    ohmic_loss_v: float
    concentration_loss_v: float
    power_density_w_cm2: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PEMFuelCellResult:
    """PEMFC stack voltage, power, efficiencies, BoP flows & waste-heat rejection."""

    n_cells: int
    active_area_cm2: float
    current_density_a_cm2: float
    nernst_ocv_v: float
    activation_loss_v: float
    ohmic_loss_v: float
    concentration_loss_v: float
    cell_voltage_v: float
    stack_voltage_v: float
    stack_current_a: float
    power_density_w_cm2: float
    gross_power_kw: float
    net_power_kw: float
    efficiency_lhv: float
    efficiency_hhv: float
    h2_consumed_g_s: float
    h2_supplied_g_s: float
    air_supplied_g_s: float
    water_produced_g_s: float
    waste_heat_lhv_kw: float
    coolant_flow_lpm: float
    peak_power_density_w_cm2: float
    j_at_peak_power_a_cm2: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _nernst_ocv(temp_c: float, p_h2_bar: float, p_air_bar: float) -> float:
    t_k = temp_c + 273.15
    p_o2_bar = 0.21 * p_air_bar
    return float(
        1.229 - 0.85e-3 * (t_k - 298.15)
        + ((_R_GAS * t_k) / (2.0 * _FARADAY)) * math.log(p_h2_bar * math.sqrt(p_o2_bar))
    )


def _eval_point(spec: PEMFuelCellSpec, j_val: float, e_ocv: float) -> PolarizationPoint:
    t_k = spec.operating_temp_c + 273.15
    b_tafel = (_R_GAS * t_k) / (2.0 * spec.alpha_charge_transfer * _FARADAY)
    eta_act = b_tafel * math.log(j_val / spec.exchange_current_j0_a_cm2) if j_val > spec.exchange_current_j0_a_cm2 else 0.0
    eta_ohm = j_val * spec.area_specific_resistance_ohm_cm2
    ratio = max(1.0 - (j_val / spec.limiting_current_jl_a_cm2), 1e-4)
    eta_conc = -spec.concentration_coeff_b_v * math.log(ratio)
    v_cell = max(0.0, e_ocv - eta_act - eta_ohm - eta_conc)
    return PolarizationPoint(
        float(j_val), float(v_cell), float(eta_act), float(eta_ohm),
        float(eta_conc), float(v_cell * j_val),
    )


def _validate_spec(spec: PEMFuelCellSpec) -> None:
    _req_int(spec.n_cells, 'n_cells', min_val=1)
    _req_float(spec.active_area_cm2, 'active_area_cm2', min_val=0.0, strict_min=True)
    jl = _req_float(spec.limiting_current_jl_a_cm2, 'limiting_current_jl_a_cm2', min_val=0.05, strict_min=True)
    j = _req_float(spec.current_density_a_cm2, 'current_density_a_cm2', min_val=0.0, strict_min=True)
    if j >= jl:
        raise ValueError(f'current_density_a_cm2 ({j}) must be < limiting_current_jl_a_cm2 ({jl}).')
    _req_float(spec.operating_temp_c, 'operating_temp_c', min_val=20.0)
    _req_float(spec.p_h2_bar, 'p_h2_bar', min_val=0.1, strict_min=True)
    _req_float(spec.p_air_bar, 'p_air_bar', min_val=0.1, strict_min=True)
    _req_float(spec.h2_stoich, 'h2_stoich', min_val=1.0)
    _req_float(spec.air_stoich, 'air_stoich', min_val=1.0)
    _req_float(spec.area_specific_resistance_ohm_cm2, 'area_specific_resistance_ohm_cm2', min_val=0.0, strict_min=True)
    _req_float(spec.exchange_current_j0_a_cm2, 'exchange_current_j0_a_cm2', min_val=0.0, strict_min=True)
    _req_float(spec.alpha_charge_transfer, 'alpha_charge_transfer', min_val=0.05, strict_min=True)
    _req_float(spec.concentration_coeff_b_v, 'concentration_coeff_b_v', min_val=0.0)
    bop = _req_float(spec.bop_parasitic_fraction, 'bop_parasitic_fraction', min_val=0.0)
    if bop >= 0.5:
        raise ValueError(f'bop_parasitic_fraction must be < 0.5, got {bop}.')
    _req_float(spec.coolant_delta_t_c, 'coolant_delta_t_c', min_val=0.0, strict_min=True)


def generate_polarization_curve(spec: PEMFuelCellSpec, *, n_points: int = 25) -> tuple[PolarizationPoint, ...]:
    """Generate a PEMFC V(j) polarization and power-density sweep up to 96% of j_L."""
    _validate_spec(spec)
    n_pts = _req_int(n_points, 'n_points', min_val=5)
    e_ocv = _nernst_ocv(spec.operating_temp_c, spec.p_h2_bar, spec.p_air_bar)
    j_grid = np.linspace(0.02 * spec.limiting_current_jl_a_cm2, 0.96 * spec.limiting_current_jl_a_cm2, n_pts)
    return tuple(_eval_point(spec, float(jv), e_ocv) for jv in j_grid)


def analyze_pem_fuel_cell_stack(spec: PEMFuelCellSpec) -> PEMFuelCellResult:
    """Analyze a PEM fuel-cell stack operating point, BoP stoichiometry & thermal rejection."""
    _validate_spec(spec)
    e_ocv = _nernst_ocv(spec.operating_temp_c, spec.p_h2_bar, spec.p_air_bar)
    pt = _eval_point(spec, spec.current_density_a_cm2, e_ocv)
    curve = generate_polarization_curve(spec, n_points=40)

    peak_pt = curve[0]
    for item in curve[1:]:
        if item.power_density_w_cm2 > peak_pt.power_density_w_cm2:
            peak_pt = item

    v_stack = spec.n_cells * pt.cell_voltage_v
    i_stack = spec.current_density_a_cm2 * spec.active_area_cm2
    p_gross_kw = (v_stack * i_stack) / 1000.0
    p_net_kw = p_gross_kw * (1.0 - spec.bop_parasitic_fraction)

    eta_lhv = (pt.cell_voltage_v / _V_LHV) * (1.0 - spec.bop_parasitic_fraction)
    eta_hhv = (pt.cell_voltage_v / _V_HHV) * (1.0 - spec.bop_parasitic_fraction)

    # Faraday's law reactant & product mass flows (g/s).
    m_h2_cons = (spec.n_cells * i_stack * _M_H2) / (2.0 * _FARADAY)
    m_h2_sup = m_h2_cons * spec.h2_stoich
    m_o2_cons = (spec.n_cells * i_stack * _M_O2) / (4.0 * _FARADAY)
    m_air_sup = (m_o2_cons / 0.232) * spec.air_stoich
    m_h2o_prod = (spec.n_cells * i_stack * _M_H2O) / (2.0 * _FARADAY)

    # Waste-heat rejection (LHV basis) & glycol-water coolant flow (cp ~ 3.6 kJ/(kg*K)).
    q_heat_kw = (spec.n_cells * i_stack * max(0.0, _V_LHV - pt.cell_voltage_v)) / 1000.0
    coolant_lpm = (q_heat_kw / (3.6 * spec.coolant_delta_t_c)) * 60.0

    return PEMFuelCellResult(
        spec.n_cells, float(spec.active_area_cm2), float(spec.current_density_a_cm2),
        float(e_ocv), pt.activation_loss_v, pt.ohmic_loss_v, pt.concentration_loss_v,
        pt.cell_voltage_v, float(v_stack), float(i_stack), pt.power_density_w_cm2,
        float(p_gross_kw), float(p_net_kw), float(eta_lhv), float(eta_hhv),
        float(m_h2_cons), float(m_h2_sup), float(m_air_sup), float(m_h2o_prod),
        float(q_heat_kw), float(coolant_lpm),
        peak_pt.power_density_w_cm2, peak_pt.current_density_a_cm2,
    )
