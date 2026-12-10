"""Composite Overwrapped Pressure Vessel (COPV Netting Theory & Autofrettage).

Pure-Python + NumPy filament-wound pressure vessel engine (zero OCC, PyQt6, or
OpenGL dependencies):
  1. Fiber presets (``t1000g_carbon``, ``t700s_carbon``, ``kevlar_49``,
     ``s2_glass``) and Type III/IV liner presets.
  2. Geodesic dome wind angle ``alpha_0 = asin(r_boss / R)`` and netting-theory
     helical + hoop ply thickness sizing.
  3. Metallic-liner autofrettage compressive residual stress & MEOP load sharing.
  4. Burst pressure, burst safety factor, vessel mass, and gravimetric ``PV/W``
     performance factor (km).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'COPV_FIBER_PRESETS',
    'COPV_LINER_PRESETS',
    'COPVResult',
    'COPVSpec',
    'analyze_copv_vessel',
]

_G = 9.80665

COPV_FIBER_PRESETS: dict[str, dict[str, float]] = {
    't1000g_carbon': {'uts_fiber_mpa': 6370.0, 'e_fiber_gpa': 294.0, 'rho_kg_m3': 1800.0, 'translation_eff': 0.78},
    't700s_carbon': {'uts_fiber_mpa': 4900.0, 'e_fiber_gpa': 230.0, 'rho_kg_m3': 1800.0, 'translation_eff': 0.80},
    'kevlar_49': {'uts_fiber_mpa': 3000.0, 'e_fiber_gpa': 112.0, 'rho_kg_m3': 1440.0, 'translation_eff': 0.75},
    's2_glass': {'uts_fiber_mpa': 4585.0, 'e_fiber_gpa': 86.9, 'rho_kg_m3': 2460.0, 'translation_eff': 0.72},
}

COPV_LINER_PRESETS: dict[str, dict[str, float]] = {
    'type_iii_al6061': {'e_gpa': 68.9, 'sy_mpa': 276.0, 'rho_kg_m3': 2700.0, 'is_metallic': 1.0},
    'type_iii_ti6al4v': {'e_gpa': 113.8, 'sy_mpa': 880.0, 'rho_kg_m3': 4430.0, 'is_metallic': 1.0},
    'type_iv_hdpe': {'e_gpa': 1.1, 'sy_mpa': 25.0, 'rho_kg_m3': 955.0, 'is_metallic': 0.0},
}


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 150.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or (mag < 0.0 if allow_zero else mag <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound} mm, got {val!r}.')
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
class COPVSpec:
    """Composite Overwrapped Pressure Vessel (COPV) specification."""

    fiber_preset: str
    inner_radius: Any
    cyl_length: Any
    polar_boss_radius: Any
    meop_mpa: float
    burst_factor: float = 2.0
    fiber_volume_fraction: float = 0.60
    resin_density_kg_m3: float = 1200.0
    liner_type: str = 'type_iii_al6061'
    liner_thickness: Any = None
    helical_thickness_override: Any = None
    hoop_thickness_override: Any = None


@dataclass(frozen=True)
class COPVResult:
    """COPV geodesic wind angle, netting ply sizing, autofrettage & PV/W result."""

    fiber_preset: str
    liner_type: str
    inner_radius_mm: float
    cyl_length_mm: float
    polar_boss_radius_mm: float
    geodesic_wind_angle_deg: float
    meop_mpa: float
    required_burst_mpa: float
    helical_thickness_mm: float
    hoop_thickness_mm: float
    total_composite_thickness_mm: float
    liner_thickness_mm: float
    predicted_burst_mpa: float
    burst_safety_factor: float
    autofrettage_pressure_mpa: float
    liner_load_share_fraction: float
    liner_residual_stress_mpa: float
    liner_meop_stress_mpa: float
    internal_volume_l: float
    composite_mass_kg: float
    liner_mass_kg: float
    total_mass_kg: float
    pv_over_w_km: float
    passes_burst: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_copv_vessel(spec: COPVSpec) -> COPVResult:
    """Size and audit a filament-wound COPV using geodesic netting theory."""
    if spec.fiber_preset not in COPV_FIBER_PRESETS:
        raise ValueError(f'fiber_preset must be one of {sorted(COPV_FIBER_PRESETS)}, got {spec.fiber_preset!r}.')
    if spec.liner_type not in COPV_LINER_PRESETS:
        raise ValueError(f'liner_type must be one of {sorted(COPV_LINER_PRESETS)}, got {spec.liner_type!r}.')

    r_mm = _req_len_mm(spec.inner_radius, 'inner_radius')
    l_cyl_mm = _req_len_mm(spec.cyl_length, 'cyl_length', allow_zero=True)
    r_boss_mm = _req_len_mm(spec.polar_boss_radius, 'polar_boss_radius')
    if r_boss_mm >= 0.70 * r_mm:
        raise ValueError(f'polar_boss_radius ({r_boss_mm} mm) must be < 70% of inner_radius ({r_mm} mm).')

    meop = _req_float(spec.meop_mpa, 'meop_mpa', min_val=0.0, strict_min=True)
    bf = _req_float(spec.burst_factor, 'burst_factor', min_val=1.0, strict_min=True)
    vf = _req_float(spec.fiber_volume_fraction, 'fiber_volume_fraction', min_val=0.3)
    if vf > 0.75:
        raise ValueError(f'fiber_volume_fraction must be <= 0.75, got {vf}.')
    rho_resin = _req_float(spec.resin_density_kg_m3, 'resin_density_kg_m3', min_val=500.0)
    t_liner_mm = _req_len_mm(spec.liner_thickness, 'liner_thickness') if spec.liner_thickness is not None else 2.5

    fib = COPV_FIBER_PRESETS[spec.fiber_preset]
    lin = COPV_LINER_PRESETS[spec.liner_type]
    sigma_f_allow = fib['uts_fiber_mpa'] * fib['translation_eff']

    # Geodesic dome wind angle alpha_0 = asin(r_boss / R).
    alpha0 = math.asin(r_boss_mm / r_mm)
    alpha0_deg = math.degrees(alpha0)
    cos_a = math.cos(alpha0)
    tan_a = math.tan(alpha0)

    p_burst_req = bf * meop
    # Netting-theory minimum helical & hoop composite thicknesses (mm).
    t_hel_req = (p_burst_req * r_mm) / (2.0 * vf * sigma_f_allow * cos_a * cos_a)
    n_hoop_rem = max(0.0, p_burst_req * r_mm * (1.0 - 0.5 * tan_a * tan_a))
    t_hoop_req = n_hoop_rem / (vf * sigma_f_allow)

    t_hel = _req_len_mm(spec.helical_thickness_override, 'helical_thickness_override') if spec.helical_thickness_override is not None else t_hel_req
    t_hoop = _req_len_mm(spec.hoop_thickness_override, 'hoop_thickness_override', allow_zero=True) if spec.hoop_thickness_override is not None else t_hoop_req
    t_comp = t_hel + t_hoop

    # Predicted burst pressure from actual helical & hoop plies.
    p_burst_axial = (2.0 * vf * sigma_f_allow * t_hel * cos_a * cos_a) / r_mm
    hoop_cap_n_mm = vf * sigma_f_allow * (t_hoop + t_hel * math.sin(alpha0) * math.sin(alpha0))
    p_burst_hoop = hoop_cap_n_mm / r_mm
    p_burst_pred = min(p_burst_axial, p_burst_hoop)
    burst_sf = p_burst_pred / meop

    # Type III metallic liner autofrettage vs Type IV polymer liner.
    e_comp_hoop_gpa = vf * fib['e_fiber_gpa'] * ((t_hoop + t_hel * (math.sin(alpha0) ** 4)) / max(t_comp, 1e-9))
    k_comp = e_comp_hoop_gpa * t_comp
    k_liner = lin['e_gpa'] * t_liner_mm
    f_liner = k_liner / max(k_liner + k_comp, 1e-9)

    if lin['is_metallic'] > 0.5:
        p_auto = 1.25 * meop
        hoop_auto_elastic = (p_auto * r_mm / t_liner_mm) * f_liner
        sigma_res = -min(0.65 * lin['sy_mpa'], 0.5 * hoop_auto_elastic)
        sigma_meop_lin = sigma_res + (meop * r_mm / t_liner_mm) * f_liner
    else:
        p_auto = 0.0
        sigma_res = 0.0
        sigma_meop_lin = (meop * r_mm / t_liner_mm) * f_liner

    # Volume, mass & aerospace gravimetric performance factor PV/W (km).
    r_m = r_mm * 1e-3
    l_m = l_cyl_mm * 1e-3
    dome_h_m = 0.70 * r_m
    vol_m3 = math.pi * r_m * r_m * l_m + (4.0 / 3.0) * math.pi * r_m * r_m * dome_h_m

    area_cyl_m2 = 2.0 * math.pi * r_m * l_m
    area_domes_m2 = 2.0 * 2.0 * math.pi * r_m * r_m * 0.85
    rho_comp = vf * fib['rho_kg_m3'] + (1.0 - vf) * rho_resin

    comp_mass = rho_comp * (area_cyl_m2 * (t_comp * 1e-3) + area_domes_m2 * (t_hel * 1.15 * 1e-3))
    liner_mass = lin['rho_kg_m3'] * ((area_cyl_m2 + area_domes_m2) * (t_liner_mm * 1e-3))
    boss_mass = 0.08 * (comp_mass + liner_mass)
    total_mass = comp_mass + liner_mass + boss_mass

    pv_j = (p_burst_pred * 1e6) * vol_m3
    pv_over_w_km = (pv_j / (total_mass * _G)) * 1e-3

    return COPVResult(
        spec.fiber_preset, spec.liner_type, r_mm, l_cyl_mm, r_boss_mm,
        float(alpha0_deg), float(meop), float(p_burst_req),
        float(t_hel), float(t_hoop), float(t_comp), float(t_liner_mm),
        float(p_burst_pred), float(burst_sf), float(p_auto),
        float(f_liner), float(sigma_res), float(sigma_meop_lin),
        float(vol_m3 * 1000.0), float(comp_mass), float(liner_mass),
        float(total_mass), float(pv_over_w_km), bool(burst_sf >= bf - 1e-6),
    )
