"""De Laval rocket nozzle isentropic propulsion & Bartz regenerative cooling (Sprint 86 Track 1).

Provides pure-Python rocket nozzle thermochemistry and regenerative cooling:
- Isentropic Mach-area relation (subsonic & supersonic branches), thrust
  coefficient C_F, vacuum & sea-level I_sp, thrust, and expansion regime.
- Bartz gas-side convective heat-transfer coefficient h_g at throat & axial stations.
- Regenerative coolant channel Dittus-Boelter h_c, 1D wall conduction (T_wg, T_wc),
  Darcy-Weisbach coolant dP, bulk coolant dT, and wall thermal/hoop margins.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pint import Quantity

from kenforma.units import mm

_G0 = 9.80665


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 30 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class RocketNozzleCoolingSpec:
    """Input specification for De Laval nozzle & regenerative cooling channel."""

    throat_radius: Quantity = 30.0 * mm
    chamber_radius: Quantity = 55.0 * mm
    exit_radius: Quantity = 95.0 * mm
    throat_curvature_radius: Quantity = 25.0 * mm
    wall_thickness: Quantity = 1.5 * mm
    n_channels: int = 48
    channel_width: Quantity = 2.0 * mm
    channel_height: Quantity = 3.0 * mm
    channel_length: Quantity = 280.0 * mm
    chamber_pressure_mpa: float = 6.5
    chamber_temp_k: float = 3450.0
    ambient_pressure_mpa: float = 0.101325
    gamma: float = 1.22
    molar_mass_kg_kmol: float = 22.0
    gas_viscosity_pa_s: float = 8.5e-5
    gas_prandtl: float = 0.72
    nozzle_efficiency: float = 0.98
    wall_k_w_mk: float = 310.0
    wall_max_temp_k: float = 900.0
    wall_yield_mpa: float = 240.0
    coolant_mass_flow_kg_s: float = 2.8
    coolant_inlet_temp_k: float = 295.0
    coolant_density_kg_m3: float = 810.0
    coolant_cp_j_kgk: float = 2200.0
    coolant_k_w_mk: float = 0.14
    coolant_viscosity_pa_s: float = 1.2e-3
    coolant_roughness_m: float = 1.5e-5


@dataclass(frozen=True)
class NozzleStationThermal:
    """Gas-side & coolant-side heat transfer metrics at one nozzle station."""

    name: str
    radius_mm: float
    area_ratio: float
    mach: float
    static_temp_k: float
    adiabatic_wall_temp_k: float
    h_gas_w_m2k: float
    heat_flux_mw_m2: float
    t_wall_hot_k: float
    t_wall_cold_k: float


@dataclass(frozen=True)
class RocketNozzleCoolingResult:
    """Combined De Laval propulsion & regenerative cooling thermal-hydraulic report."""

    expansion_ratio: float
    c_star_m_s: float
    mass_flow_kg_s: float
    exit_mach: float
    exit_pressure_mpa: float
    exit_temp_k: float
    cf_vacuum: float
    cf_sea_level: float
    thrust_vac_kn: float
    thrust_sl_kn: float
    isp_vac_s: float
    isp_sl_s: float
    expansion_regime: str
    throat_h_gas_w_m2k: float
    throat_heat_flux_mw_m2: float
    throat_t_wall_hot_k: float
    throat_t_wall_cold_k: float
    wall_temp_margin_k: float
    coolant_velocity_m_s: float
    coolant_reynolds: float
    coolant_h_c_w_m2k: float
    coolant_dp_mpa: float
    coolant_temp_rise_k: float
    wall_hoop_stress_mpa: float
    wall_stress_sf: float
    stations: tuple[NozzleStationThermal, ...]
    warnings: tuple[str, ...]


def solve_isentropic_mach(area_ratio: float, gamma: float, *, supersonic: bool = True) -> float:
    """Solve A/A* = f(M, gamma) via bisection on subsonic or supersonic branch."""
    if area_ratio < 1.0 - 1e-9:
        raise ValueError(f'area_ratio must be >= 1.0, got {area_ratio}')
    if abs(area_ratio - 1.0) < 1e-9:
        return 1.0
    gp1 = gamma + 1.0
    gm1 = gamma - 1.0
    exp_p = gp1 / (2.0 * gm1)

    def _ar(m: float) -> float:
        return (1.0 / m) * ((2.0 / gp1) * (1.0 + 0.5 * gm1 * m * m)) ** exp_p

    if supersonic:
        lo, hi = 1.0 + 1e-6, 25.0
        for _ in range(70):
            mid = 0.5 * (lo + hi)
            if _ar(mid) < area_ratio:
                lo = mid
            else:
                hi = mid
        return 0.5 * (lo + hi)
    lo, hi = 1e-5, 1.0 - 1e-6
    for _ in range(70):
        mid = 0.5 * (lo + hi)
        if _ar(mid) > area_ratio:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def analyze_rocket_nozzle_cooling(spec: RocketNozzleCoolingSpec) -> RocketNozzleCoolingResult:
    """Compute De Laval nozzle performance, Bartz heat flux, and regen coolant dP & margins."""
    r_t = _to_mm(spec.throat_radius, 'throat_radius')
    r_c = _to_mm(spec.chamber_radius, 'chamber_radius')
    r_e = _to_mm(spec.exit_radius, 'exit_radius')
    r_curv = _to_mm(spec.throat_curvature_radius, 'throat_curvature_radius')
    t_w = _to_mm(spec.wall_thickness, 'wall_thickness')
    ch_w = _to_mm(spec.channel_width, 'channel_width')
    ch_h = _to_mm(spec.channel_height, 'channel_height')
    ch_l = _to_mm(spec.channel_length, 'channel_length')

    if r_t <= 0.0 or r_c <= r_t or r_e <= r_t:
        raise ValueError('Require 0 < throat_radius < chamber_radius and throat_radius < exit_radius')
    if t_w <= 0.0 or ch_w <= 0.0 or ch_h <= 0.0 or ch_l <= 0.0 or spec.n_channels < 1:
        raise ValueError('Wall and cooling channel dimensions must be positive')
    if not (1.05 <= spec.gamma <= 1.67):
        raise ValueError(f'gamma out of range [1.05, 1.67]: {spec.gamma}')
    if spec.chamber_pressure_mpa <= 0.0 or spec.chamber_temp_k <= 300.0:
        raise ValueError('chamber_pressure_mpa and chamber_temp_k must be positive')

    g = spec.gamma
    gp1 = g + 1.0
    gm1 = g - 1.0
    r_spec = 8314.462618 / spec.molar_mass_kg_kmol
    cp_gas = g * r_spec / gm1

    a_t = math.pi * (r_t * 1e-3) ** 2
    a_e = math.pi * (r_e * 1e-3) ** 2
    eps = a_e / a_t
    cr = (r_c / r_t) ** 2

    # Characteristic velocity c* and choked mass flow rate
    big_gamma = math.sqrt(g) * (2.0 / gp1) ** (gp1 / (2.0 * gm1))
    c_star = math.sqrt(r_spec * spec.chamber_temp_k) / big_gamma
    p_c_pa = spec.chamber_pressure_mpa * 1e6
    p_a_pa = spec.ambient_pressure_mpa * 1e6
    mdot = p_c_pa * a_t / c_star

    # Exit isentropic state
    m_e = solve_isentropic_mach(eps, g, supersonic=True)
    t_e = spec.chamber_temp_k / (1.0 + 0.5 * gm1 * m_e * m_e)
    p_e_over_pc = (1.0 + 0.5 * gm1 * m_e * m_e) ** (-g / gm1)
    p_e_pa = p_c_pa * p_e_over_pc

    cf_mom = math.sqrt(
        (2.0 * g * g / gm1) * ((2.0 / gp1) ** (gp1 / gm1)) * (1.0 - p_e_over_pc ** (gm1 / g))
    )
    cf_vac = spec.nozzle_efficiency * (cf_mom + p_e_over_pc * eps)
    cf_sl = spec.nozzle_efficiency * (cf_mom + (p_e_over_pc - p_a_pa / p_c_pa) * eps)

    f_vac = cf_vac * p_c_pa * a_t
    f_sl = cf_sl * p_c_pa * a_t
    isp_vac = f_vac / (mdot * _G0)
    isp_sl = f_sl / (mdot * _G0)

    if abs(p_e_pa - p_a_pa) / max(p_a_pa, 1.0) < 0.05:
        regime = 'adapted'
    elif p_e_pa > p_a_pa:
        regime = 'underexpanded'
    else:
        regime = 'overexpanded'

    # Regenerative coolant channel hydraulics (Dittus-Boelter + Colebrook/Haaland Darcy friction)
    w_m = ch_w * 1e-3
    h_m = ch_h * 1e-3
    l_m = ch_l * 1e-3
    a_ch = w_m * h_m
    d_h = 2.0 * w_m * h_m / (w_m + h_m)
    mdot_ch = spec.coolant_mass_flow_kg_s / spec.n_channels
    v_c = mdot_ch / (spec.coolant_density_kg_m3 * a_ch)
    re_c = spec.coolant_density_kg_m3 * v_c * d_h / spec.coolant_viscosity_pa_s
    pr_c = spec.coolant_cp_j_kgk * spec.coolant_viscosity_pa_s / spec.coolant_k_w_mk
    nu_c = 0.023 * (max(re_c, 2300.0) ** 0.8) * (pr_c ** 0.4)
    h_c = nu_c * spec.coolant_k_w_mk / d_h

    # Haaland explicit approximation to Colebrook friction factor
    inv_sqrt_f = -1.8 * math.log10(
        (spec.coolant_roughness_m / (3.7 * d_h)) ** 1.11 + 6.9 / max(re_c, 2300.0)
    )
    f_darcy = 1.0 / (inv_sqrt_f ** 2)
    dp_pa = f_darcy * (l_m / d_h) * 0.5 * spec.coolant_density_kg_m3 * (v_c ** 2)

    # Bartz equation evaluated at chamber, throat, and exit stations
    d_t = 2.0 * r_t * 1e-3
    r_curv_m = r_curv * 1e-3
    t_w_m = t_w * 1e-3
    r_rec = spec.gas_prandtl ** (1.0 / 3.0)

    station_defs = [
        ('chamber', r_c, cr, False),
        ('throat', r_t, 1.0, True),
        ('exit', r_e, eps, True),
    ]
    stations: list[NozzleStationThermal] = []
    t_c_bulk = spec.coolant_inlet_temp_k
    for s_name, r_st, ar_st, is_sup in station_defs:
        m_st = solve_isentropic_mach(ar_st, g, supersonic=is_sup)
        t_st = spec.chamber_temp_k / (1.0 + 0.5 * gm1 * m_st * m_st)
        t_aw = spec.chamber_temp_k * (1.0 + r_rec * 0.5 * gm1 * m_st * m_st) / (1.0 + 0.5 * gm1 * m_st * m_st)

        # Iterate once on wall temperature for Bartz sigma factor
        t_wg = min(0.8 * spec.wall_max_temp_k, 0.5 * (t_aw + t_c_bulk))
        h_g = 0.0
        q_flux = 0.0
        t_wc = t_c_bulk
        for _ in range(4):
            term1 = 0.5 * (t_wg / spec.chamber_temp_k) * (1.0 + 0.5 * gm1 * m_st * m_st) + 0.5
            sigma = 1.0 / ((term1 ** 0.68) * ((1.0 + 0.5 * gm1 * m_st * m_st) ** 0.12))
            h_g = (
                (0.026 / (d_t ** 0.2))
                * ((spec.gas_viscosity_pa_s ** 0.2 * cp_gas) / (spec.gas_prandtl ** 0.6))
                * ((p_c_pa / c_star) ** 0.8)
                * ((d_t / r_curv_m) ** 0.1)
                * ((1.0 / ar_st) ** 0.9)
                * sigma
            )
            r_tot = (1.0 / max(h_g, 1.0)) + (t_w_m / spec.wall_k_w_mk) + (1.0 / max(h_c, 1.0))
            q_flux = (t_aw - t_c_bulk) / r_tot
            t_wg = t_aw - q_flux / max(h_g, 1.0)
            t_wc = t_c_bulk + q_flux / max(h_c, 1.0)

        stations.append(
            NozzleStationThermal(
                name=s_name,
                radius_mm=r_st,
                area_ratio=ar_st,
                mach=m_st,
                static_temp_k=t_st,
                adiabatic_wall_temp_k=t_aw,
                h_gas_w_m2k=h_g,
                heat_flux_mw_m2=q_flux * 1e-6,
                t_wall_hot_k=t_wg,
                t_wall_cold_k=t_wc,
            )
        )

    throat_st = stations[1]
    # Total heat pickup estimate across chamber + throat + bell (weighted average flux)
    avg_flux = 0.45 * stations[0].heat_flux_mw_m2 + 0.35 * throat_st.heat_flux_mw_m2 + 0.20 * stations[2].heat_flux_mw_m2
    wetted_area_m2 = 2.0 * math.pi * (0.5 * (r_c + r_t) * 1e-3) * l_m
    q_total_w = (avg_flux * 1e6) * wetted_area_m2
    dt_coolant = q_total_w / (spec.coolant_mass_flow_kg_s * spec.coolant_cp_j_kgk)

    wall_margin_k = spec.wall_max_temp_k - throat_st.t_wall_hot_k
    hoop_mpa = spec.chamber_pressure_mpa * (r_t / t_w)
    wall_sf = spec.wall_yield_mpa / max(hoop_mpa, 1e-9)

    warnings: list[str] = []
    if wall_margin_k < 0.0:
        warnings.append(f'Throat hot-wall temp {throat_st.t_wall_hot_k:.0f} K exceeds limit {spec.wall_max_temp_k:.0f} K')
    if dp_pa * 1e-6 > 0.35 * spec.chamber_pressure_mpa:
        warnings.append(f'High regenerative coolant dP ({dp_pa * 1e-6:.2f} MPa)')
    if p_e_pa < 0.4 * p_a_pa:
        warnings.append('Summerfield flow separation risk at sea level (Pe < 0.4 Pa)')

    return RocketNozzleCoolingResult(
        expansion_ratio=eps,
        c_star_m_s=c_star,
        mass_flow_kg_s=mdot,
        exit_mach=m_e,
        exit_pressure_mpa=p_e_pa * 1e-6,
        exit_temp_k=t_e,
        cf_vacuum=cf_vac,
        cf_sea_level=cf_sl,
        thrust_vac_kn=f_vac * 1e-3,
        thrust_sl_kn=f_sl * 1e-3,
        isp_vac_s=isp_vac,
        isp_sl_s=isp_sl,
        expansion_regime=regime,
        throat_h_gas_w_m2k=throat_st.h_gas_w_m2k,
        throat_heat_flux_mw_m2=throat_st.heat_flux_mw_m2,
        throat_t_wall_hot_k=throat_st.t_wall_hot_k,
        throat_t_wall_cold_k=throat_st.t_wall_cold_k,
        wall_temp_margin_k=wall_margin_k,
        coolant_velocity_m_s=v_c,
        coolant_reynolds=re_c,
        coolant_h_c_w_m2k=h_c,
        coolant_dp_mpa=dp_pa * 1e-6,
        coolant_temp_rise_k=dt_coolant,
        wall_hoop_stress_mpa=hoop_mpa,
        wall_stress_sf=wall_sf,
        stations=tuple(stations),
        warnings=tuple(warnings),
    )
