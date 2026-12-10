"""Shrink-Fit / Press-Fit Hub-Shaft Assembly & Centrifugal Spin Loosening.

Pure-Python + NumPy thick-walled Lamé & rotating-disk elasticity engine (zero
OCC, PyQt6, or OpenGL dependencies):
  1. Multi-material Lamé interface pressure ``p_0``, radial/hoop/von-Mises
     stresses in solid or hollow shafts and hubs.
  2. High-RPM centrifugal radial expansion loosening (Timoshenko rotating
     annular disk), operating pressure ``p_op``, and critical separation RPM.
  3. Required hub-heating / shaft-cryo assembly ``dT``, press-fit force,
     operating slip torque & axial force capacity, and safety margin audit.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'SHRINK_FIT_MATERIALS',
    'ShrinkFitResult',
    'ShrinkFitSpec',
    'analyze_shrink_fit_assembly',
]

SHRINK_FIT_MATERIALS: dict[str, dict[str, float]] = {
    'steel_4140': {'e_mpa': 205000.0, 'nu': 0.29, 'rho_kg_m3': 7850.0, 'alpha_per_k': 12.2e-6, 'sy_mpa': 655.0},
    'steel_1045': {'e_mpa': 205000.0, 'nu': 0.29, 'rho_kg_m3': 7850.0, 'alpha_per_k': 11.5e-6, 'sy_mpa': 530.0},
    'al_6061_t6': {'e_mpa': 68900.0, 'nu': 0.33, 'rho_kg_m3': 2700.0, 'alpha_per_k': 23.6e-6, 'sy_mpa': 276.0},
    'al_7075_t6': {'e_mpa': 71700.0, 'nu': 0.33, 'rho_kg_m3': 2810.0, 'alpha_per_k': 23.4e-6, 'sy_mpa': 503.0},
    'ti_6al_4v': {'e_mpa': 113800.0, 'nu': 0.34, 'rho_kg_m3': 4430.0, 'alpha_per_k': 8.6e-6, 'sy_mpa': 880.0},
    'cast_iron_gray': {'e_mpa': 110000.0, 'nu': 0.26, 'rho_kg_m3': 7200.0, 'alpha_per_k': 10.5e-6, 'sy_mpa': 250.0},
}


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 50.0 * mm), got {type(val).__name__}.')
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


def _von_mises_2d(s1: float, s2: float) -> float:
    return math.sqrt(max(0.0, s1 * s1 - s1 * s2 + s2 * s2))


@dataclass(frozen=True)
class ShrinkFitSpec:
    """Multi-material shrink-fit / press-fit hub-shaft assembly specification."""

    interface_diameter: Any
    hub_outer_diameter: Any
    hub_length: Any
    diametral_interference: Any
    shaft_bore_diameter: Any = None
    shaft_material: str = 'steel_4140'
    hub_material: str = 'steel_4140'
    friction_coeff: float = 0.15
    operating_rpm: float = 0.0
    applied_torque_nm: float = 0.0
    applied_axial_n: float = 0.0
    assembly_clearance: Any = None


@dataclass(frozen=True)
class ShrinkFitResult:
    """Lamé interface pressure, spin loosening, stresses, assembly dT & slip audit."""

    shaft_material: str
    hub_material: str
    interface_diameter_mm: float
    hub_outer_diameter_mm: float
    shaft_bore_diameter_mm: float
    hub_length_mm: float
    diametral_interference_mm: float
    operating_rpm: float
    static_interface_pressure_mpa: float
    spin_radial_loss_mm: float
    operating_interface_pressure_mpa: float
    critical_separation_rpm: float
    hub_bore_hoop_stress_mpa: float
    hub_bore_radial_stress_mpa: float
    hub_bore_von_mises_mpa: float
    shaft_outer_hoop_stress_mpa: float
    shaft_outer_radial_stress_mpa: float
    shaft_outer_von_mises_mpa: float
    sf_hub_yield: float
    sf_shaft_yield: float
    press_fit_force_n: float
    slip_torque_capacity_nm: float
    slip_axial_capacity_n: float
    sf_slip: float
    required_hub_heating_dt_c: float
    required_shaft_cryo_dt_c: float
    governing_sf: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_shrink_fit_assembly(spec: ShrinkFitSpec) -> ShrinkFitResult:
    """Analyze static & rotating shrink-fit/press-fit hub-shaft assembly."""
    if spec.shaft_material not in SHRINK_FIT_MATERIALS:
        raise ValueError(f'shaft_material must be one of {sorted(SHRINK_FIT_MATERIALS)}, got {spec.shaft_material!r}.')
    if spec.hub_material not in SHRINK_FIT_MATERIALS:
        raise ValueError(f'hub_material must be one of {sorted(SHRINK_FIT_MATERIALS)}, got {spec.hub_material!r}.')

    d_m = _req_len_mm(spec.interface_diameter, 'interface_diameter')
    d_o = _req_len_mm(spec.hub_outer_diameter, 'hub_outer_diameter')
    l_hub = _req_len_mm(spec.hub_length, 'hub_length')
    delta_d = _req_len_mm(spec.diametral_interference, 'diametral_interference')
    d_i = _req_len_mm(spec.shaft_bore_diameter, 'shaft_bore_diameter', allow_zero=True) if spec.shaft_bore_diameter is not None else 0.0
    clr_d = _req_len_mm(spec.assembly_clearance, 'assembly_clearance', allow_zero=True) if spec.assembly_clearance is not None else 0.02

    if d_o <= d_m:
        raise ValueError(f'hub_outer_diameter ({d_o} mm) must be > interface_diameter ({d_m} mm).')
    if d_i >= d_m:
        raise ValueError(f'shaft_bore_diameter ({d_i} mm) must be < interface_diameter ({d_m} mm).')

    mu = _req_float(spec.friction_coeff, 'friction_coeff', min_val=0.0, strict_min=True)
    rpm = _req_float(spec.operating_rpm, 'operating_rpm', min_val=0.0)
    t_app = _req_float(spec.applied_torque_nm, 'applied_torque_nm', min_val=0.0)
    f_app = _req_float(spec.applied_axial_n, 'applied_axial_n', min_val=0.0)

    s_mat = SHRINK_FIT_MATERIALS[spec.shaft_material]
    h_mat = SHRINK_FIT_MATERIALS[spec.hub_material]
    e_s, nu_s, rho_s, alpha_s, sy_s = s_mat['e_mpa'], s_mat['nu'], s_mat['rho_kg_m3'], s_mat['alpha_per_k'], s_mat['sy_mpa']
    e_h, nu_h, rho_h, alpha_h, sy_h = h_mat['e_mpa'], h_mat['nu'], h_mat['rho_kg_m3'], h_mat['alpha_per_k'], h_mat['sy_mpa']

    r_i = 0.5 * d_i
    r_m = 0.5 * d_m
    r_o = 0.5 * d_o
    delta_r = 0.5 * delta_d

    # Multi-material Lamé radial compliance (mm / MPa).
    hub_geom = (r_o * r_o + r_m * r_m) / (r_o * r_o - r_m * r_m)
    shaft_geom = (r_m * r_m + r_i * r_i) / (r_m * r_m - r_i * r_i) if r_i > 0.0 else 1.0
    c_hub = (r_m / e_h) * (hub_geom + nu_h)
    c_shaft = (r_m / e_s) * (shaft_geom - nu_s)
    k_comp = c_hub + c_shaft
    p_static = delta_r / k_comp

    # Centrifugal radial expansion per unit omega^2 (SI: meters / (rad/s)^2 -> mm / (rad/s)^2).
    r_i_m, r_m_m, r_o_m = r_i * 1e-3, r_m * 1e-3, r_o * 1e-3
    e_h_pa, e_s_pa = e_h * 1e6, e_s * 1e6
    u_hub_per_w2_mm = (rho_h * r_m_m / (4.0 * e_h_pa)) * ((1.0 - nu_h) * r_m_m * r_m_m + (3.0 + nu_h) * r_o_m * r_o_m) * 1e3
    u_shaft_per_w2_mm = (rho_s * r_m_m / (4.0 * e_s_pa)) * ((1.0 - nu_s) * r_m_m * r_m_m + (3.0 + nu_s) * r_i_m * r_i_m) * 1e3
    c_spin_mm = u_hub_per_w2_mm - u_shaft_per_w2_mm

    omega = 2.0 * math.pi * rpm / 60.0
    spin_loss_mm = c_spin_mm * omega * omega
    delta_r_eff = max(0.0, delta_r - spin_loss_mm)
    p_op = delta_r_eff / k_comp

    if c_spin_mm > 1e-18:
        omega_sep = math.sqrt(delta_r / c_spin_mm)
        rpm_sep = omega_sep * 60.0 / (2.0 * math.pi)
    else:
        rpm_sep = float('inf')

    # Combined Lamé + centrifugal hoop and radial stresses at interface (MPa).
    sigma_r_hub = -p_op
    sigma_t_hub_spin = ((rho_h * omega * omega) / 4.0) * ((1.0 - nu_h) * r_m_m * r_m_m + (3.0 + nu_h) * r_o_m * r_o_m) * 1e-6
    sigma_t_hub = p_op * hub_geom + sigma_t_hub_spin
    vm_hub = _von_mises_2d(sigma_t_hub, sigma_r_hub)

    sigma_r_shaft = -p_op
    sigma_t_shaft_spin = ((rho_s * omega * omega) / 4.0) * ((1.0 - nu_s) * r_m_m * r_m_m + (3.0 + nu_s) * r_i_m * r_i_m) * 1e-6
    sigma_t_shaft = -p_op * shaft_geom + sigma_t_shaft_spin
    vm_shaft = _von_mises_2d(sigma_t_shaft, sigma_r_shaft)

    sf_hub = sy_h / max(vm_hub, 1e-12)
    sf_shaft = sy_s / max(vm_shaft, 1e-12)

    # Assembly force, slip torque/axial capacity & combined slip safety factor.
    contact_area_mm2 = 2.0 * math.pi * r_m * l_hub
    f_press = mu * p_static * contact_area_mm2
    f_slip = mu * p_op * contact_area_mm2
    t_slip_nm = (f_slip * r_m) / 1000.0

    tau_t = (t_app * 1000.0) / (r_m * contact_area_mm2)
    tau_a = f_app / contact_area_mm2
    tau_app = math.hypot(tau_t, tau_a)
    tau_cap = mu * p_op
    sf_slip = (tau_cap / tau_app) if tau_app > 1e-12 else float('inf')

    # Thermal shrink-fit assembly dT.
    dt_hub = (delta_d + clr_d) / (d_m * alpha_h)
    dt_shaft = (delta_d + clr_d) / (d_m * alpha_s)

    gov_sf = min(sf_hub, sf_shaft, sf_slip)
    passes = bool(p_op > 0.0 and gov_sf >= 1.0)

    return ShrinkFitResult(
        spec.shaft_material, spec.hub_material, d_m, d_o, d_i, l_hub, delta_d, float(rpm),
        float(p_static), float(spin_loss_mm), float(p_op), float(rpm_sep),
        float(sigma_t_hub), float(sigma_r_hub), float(vm_hub),
        float(sigma_t_shaft), float(sigma_r_shaft), float(vm_shaft),
        float(sf_hub), float(sf_shaft), float(f_press), float(t_slip_nm), float(f_slip),
        float(sf_slip), float(dt_hub), float(dt_shaft), float(gov_sf), passes,
    )
