"""Two-Phase Boiling/Condensation Heat Transfer & Vapor-Chamber Thermal Spreader.

Pure-Python + NumPy two-phase thermal management engine (zero OCC, PyQt6, or
OpenGL dependencies):
  1. Working fluid presets (``water_100c``, ``r134a``, ``fc72_dielectric``,
     ``ammonia``).
  2. Rohsenow nucleate pool-boiling heat flux & Zuber Critical Heat Flux (CHF).
  3. Nusselt laminar film condensation HTC (vertical plate & horizontal tube).
  4. Thin vapor-chamber spreader thermal network, effective conductivity, and
     spreading resistance comparison against a solid copper plate (Song-Lee-Au).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'TWO_PHASE_FLUIDS',
    'FilmCondensationResult',
    'FilmCondensationSpec',
    'PoolBoilingResult',
    'PoolBoilingSpec',
    'VaporChamberResult',
    'VaporChamberSpec',
    'analyze_film_condensation',
    'analyze_pool_boiling',
    'analyze_vapor_chamber_spreader',
]

_G = 9.80665

TWO_PHASE_FLUIDS: dict[str, dict[str, float]] = {
    'water_100c': {
        't_sat_c': 100.0, 'h_fg': 2.257e6, 'rho_l': 958.0, 'rho_v': 0.598,
        'mu_l': 2.82e-4, 'cp_l': 4216.0, 'k_l': 0.679, 'sigma': 0.0589,
        'pr_l': 1.75, 'c_sf': 0.0130, 'n_exp': 1.0,
    },
    'r134a': {
        't_sat_c': 25.0, 'h_fg': 1.778e5, 'rho_l': 1207.0, 'rho_v': 32.4,
        'mu_l': 1.95e-4, 'cp_l': 1425.0, 'k_l': 0.081, 'sigma': 0.0080,
        'pr_l': 3.43, 'c_sf': 0.0130, 'n_exp': 1.7,
    },
    'fc72_dielectric': {
        't_sat_c': 56.0, 'h_fg': 8.80e4, 'rho_l': 1600.0, 'rho_v': 13.4,
        'mu_l': 4.50e-4, 'cp_l': 1100.0, 'k_l': 0.054, 'sigma': 0.0084,
        'pr_l': 9.17, 'c_sf': 0.0068, 'n_exp': 1.7,
    },
    'ammonia': {
        't_sat_c': 20.0, 'h_fg': 1.187e6, 'rho_l': 610.0, 'rho_v': 6.68,
        'mu_l': 1.38e-4, 'cp_l': 4740.0, 'k_l': 0.490, 'sigma': 0.0214,
        'pr_l': 1.34, 'c_sf': 0.0130, 'n_exp': 1.7,
    },
}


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


def _get_fluid(name: str) -> dict[str, float]:
    if name not in TWO_PHASE_FLUIDS:
        raise ValueError(f'fluid must be one of {sorted(TWO_PHASE_FLUIDS)}, got {name!r}.')
    return TWO_PHASE_FLUIDS[name]


@dataclass(frozen=True)
class PoolBoilingSpec:
    """Nucleate pool-boiling specification."""

    fluid: str = 'water_100c'
    excess_temp_c: float = 10.0
    c_sf_override: float | None = None


@dataclass(frozen=True)
class PoolBoilingResult:
    """Rohsenow nucleate boiling heat flux & Zuber CHF result."""

    fluid: str
    t_sat_c: float
    excess_temp_c: float
    heat_flux_w_m2: float
    heat_flux_w_cm2: float
    boiling_htc_w_m2k: float
    zuber_chf_w_m2: float
    zuber_chf_w_cm2: float
    chf_safety_factor: float
    below_chf: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FilmCondensationSpec:
    """Nusselt laminar film condensation specification."""

    characteristic_length: Any
    wall_subcooling_c: float
    fluid: str = 'water_100c'
    geometry: str = 'vertical_plate'


@dataclass(frozen=True)
class FilmCondensationResult:
    """Nusselt laminar film condensation HTC & condensate rate result."""

    fluid: str
    geometry: str
    characteristic_length_mm: float
    wall_subcooling_c: float
    modified_h_fg_j_kg: float
    condensation_htc_w_m2k: float
    heat_flux_w_m2: float
    condensate_flux_kg_m2s: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VaporChamberSpec:
    """Thin vapor-chamber heat spreader vs solid copper comparison spec."""

    spreader_length: Any
    spreader_width: Any
    spreader_thickness: Any
    source_length: Any
    source_width: Any
    heat_load_w: float
    sink_htc_w_m2k: float = 1200.0
    fluid: str = 'water_100c'
    wall_thickness: Any = None
    wick_thickness: Any = None
    wick_k_eff_w_mk: float = 25.0
    copper_k_w_mk: float = 390.0


@dataclass(frozen=True)
class VaporChamberResult:
    """Vapor-chamber vs solid copper spreading resistance & effective conductivity."""

    fluid: str
    heat_load_w: float
    source_area_cm2: float
    spreader_area_cm2: float
    evaporator_flux_w_cm2: float
    zuber_chf_w_cm2: float
    chf_safety_factor: float
    copper_spreading_r_k_w: float
    copper_total_r_k_w: float
    vapor_chamber_internal_r_k_w: float
    vapor_chamber_total_r_k_w: float
    effective_conductivity_w_mk: float
    copper_delta_t_c: float
    vapor_chamber_delta_t_c: float
    temp_reduction_c: float
    outperforms_copper: bool
    passes_chf: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _zuber_chf_w_m2(fl: dict[str, float]) -> float:
    return float(
        0.131 * fl['h_fg'] * fl['rho_v']
        * ((fl['sigma'] * _G * (fl['rho_l'] - fl['rho_v'])) / (fl['rho_v'] ** 2)) ** 0.25
    )


def analyze_pool_boiling(spec: PoolBoilingSpec) -> PoolBoilingResult:
    """Compute Rohsenow nucleate pool-boiling heat flux and Zuber CHF."""
    fl = _get_fluid(spec.fluid)
    dt_e = _req_float(spec.excess_temp_c, 'excess_temp_c', min_val=0.0, strict_min=True)
    c_sf = _req_float(spec.c_sf_override, 'c_sf_override', min_val=0.0, strict_min=True) if spec.c_sf_override is not None else fl['c_sf']

    cap_term = math.sqrt(_G * (fl['rho_l'] - fl['rho_v']) / fl['sigma'])
    ja_term = (fl['cp_l'] * dt_e) / (c_sf * fl['h_fg'] * (fl['pr_l'] ** fl['n_exp']))
    q_flux = fl['mu_l'] * fl['h_fg'] * cap_term * (ja_term ** 3)
    h_boil = q_flux / dt_e
    q_chf = _zuber_chf_w_m2(fl)
    chf_sf = q_chf / max(q_flux, 1e-12)

    return PoolBoilingResult(
        spec.fluid, float(fl['t_sat_c']), float(dt_e),
        float(q_flux), float(q_flux * 1e-4), float(h_boil),
        float(q_chf), float(q_chf * 1e-4), float(chf_sf), bool(q_flux < q_chf),
    )


def analyze_film_condensation(spec: FilmCondensationSpec) -> FilmCondensationResult:
    """Compute Nusselt laminar film condensation HTC on vertical plate or horizontal tube."""
    fl = _get_fluid(spec.fluid)
    if spec.geometry not in ('vertical_plate', 'horizontal_tube'):
        raise ValueError(f"geometry must be 'vertical_plate' or 'horizontal_tube', got {spec.geometry!r}.")
    l_mm = _req_len_mm(spec.characteristic_length, 'characteristic_length')
    dt_sub = _req_float(spec.wall_subcooling_c, 'wall_subcooling_c', min_val=0.0, strict_min=True)

    l_m = l_mm * 1e-3
    h_fg_prime = fl['h_fg'] + 0.68 * fl['cp_l'] * dt_sub
    coeff = 0.943 if spec.geometry == 'vertical_plate' else 0.729
    num = _G * fl['rho_l'] * (fl['rho_l'] - fl['rho_v']) * (fl['k_l'] ** 3) * h_fg_prime
    den = fl['mu_l'] * dt_sub * l_m
    h_cond = coeff * ((num / den) ** 0.25)
    q_flux = h_cond * dt_sub
    m_dot = q_flux / h_fg_prime

    return FilmCondensationResult(
        spec.fluid, spec.geometry, l_mm, float(dt_sub),
        float(h_fg_prime), float(h_cond), float(q_flux), float(m_dot),
    )


def analyze_vapor_chamber_spreader(spec: VaporChamberSpec) -> VaporChamberResult:
    """Compare a thin two-phase vapor-chamber spreader against a solid copper plate."""
    fl = _get_fluid(spec.fluid)
    l_spr = _req_len_mm(spec.spreader_length, 'spreader_length')
    w_spr = _req_len_mm(spec.spreader_width, 'spreader_width')
    t_spr = _req_len_mm(spec.spreader_thickness, 'spreader_thickness')
    l_src = _req_len_mm(spec.source_length, 'source_length')
    w_src = _req_len_mm(spec.source_width, 'source_width')
    if l_src > l_spr or w_src > w_spr:
        raise ValueError('Heat source dimensions must fit inside the spreader footprint.')

    q_w = _req_float(spec.heat_load_w, 'heat_load_w', min_val=0.0, strict_min=True)
    h_sink = _req_float(spec.sink_htc_w_m2k, 'sink_htc_w_m2k', min_val=0.0, strict_min=True)
    k_wick = _req_float(spec.wick_k_eff_w_mk, 'wick_k_eff_w_mk', min_val=0.0, strict_min=True)
    k_cu = _req_float(spec.copper_k_w_mk, 'copper_k_w_mk', min_val=0.0, strict_min=True)
    t_wall = _req_len_mm(spec.wall_thickness, 'wall_thickness') if spec.wall_thickness is not None else min(0.5, 0.2 * t_spr)
    t_wick = _req_len_mm(spec.wick_thickness, 'wick_thickness') if spec.wick_thickness is not None else min(0.4, 0.15 * t_spr)
    if 2.0 * (t_wall + t_wick) >= t_spr:
        raise ValueError('2 * (wall_thickness + wick_thickness) must be < spreader_thickness to leave vapor core.')

    a_src_m2 = (l_src * w_src) * 1e-6
    a_spr_m2 = (l_spr * w_spr) * 1e-6
    t_spr_m = t_spr * 1e-3
    t_wall_m = t_wall * 1e-3
    t_wick_m = t_wick * 1e-3

    # Solid copper baseline via Song-Lee-Au spreading resistance.
    r_sink = 1.0 / (h_sink * a_spr_m2)
    r_1d_cu = t_spr_m / (k_cu * a_spr_m2)
    a_eq = math.sqrt(a_src_m2 / math.pi)
    b_eq = math.sqrt(a_spr_m2 / math.pi)
    eps = min(a_eq / b_eq, 0.999)
    tau = t_spr_m / b_eq
    bi = h_sink * b_eq / k_cu
    lam_c = math.pi + 1.0 / (math.sqrt(math.pi) * eps)
    th = math.tanh(min(lam_c * tau, 20.0))
    phi = (th + lam_c / bi) / (1.0 + (lam_c / bi) * th)
    psi = ((1.0 - eps) * phi) / math.sqrt(math.pi)
    r_sp_cu = psi / (k_cu * math.sqrt(a_src_m2))
    r_cu_internal = r_1d_cu + r_sp_cu
    r_cu_total = r_cu_internal + r_sink

    # Vapor chamber thermal network (evaporator wall+wick -> near-isothermal vapor core -> condenser wall+wick).
    r_evap = (t_wall_m / k_cu + t_wick_m / k_wick) / a_src_m2
    r_vapor = 1.0 / (100_000.0 * a_src_m2)
    r_cond_wall = (t_wall_m / k_cu + t_wick_m / k_wick) / a_spr_m2
    r_vc_internal = r_evap + r_vapor + r_cond_wall
    r_vc_total = r_vc_internal + r_sink

    k_eff_vc = k_cu * (r_cu_internal / max(r_vc_internal, 1e-9))

    q_flux_cm2 = q_w / (a_src_m2 * 1e4)
    q_chf_cm2 = _zuber_chf_w_m2(fl) * 1e-4
    chf_sf = q_chf_cm2 / max(q_flux_cm2, 1e-12)

    dt_cu = q_w * r_cu_total
    dt_vc = q_w * r_vc_total

    return VaporChamberResult(
        spec.fluid, float(q_w), float(a_src_m2 * 1e4), float(a_spr_m2 * 1e4),
        float(q_flux_cm2), float(q_chf_cm2), float(chf_sf),
        float(r_sp_cu), float(r_cu_total), float(r_vc_internal), float(r_vc_total),
        float(k_eff_vc), float(dt_cu), float(dt_vc), float(dt_cu - dt_vc),
        bool(r_vc_total < r_cu_total), bool(q_flux_cm2 < q_chf_cm2),
    )
