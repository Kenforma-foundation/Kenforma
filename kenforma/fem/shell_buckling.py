"""Thin-Walled Cylinder Buckling & Stiffened Aerospace Skin Panel (NASA SP-8007).

Pure-Python + NumPy structural stability engine (zero OCC, PyQt6, or OpenGL
dependencies):
  1. NASA SP-8007 cylindrical shell axial compression knockdown
     ``gamma = 1 - 0.901 * (1 - exp(-phi))``, bending knockdown, external
     pressure (Windenburg-Trilling / Batdorf), torsional buckling, and
     combined axial + bending + torsion + external-pressure interaction.
  2. Flat and curved stiffened aerospace skin-stringer panel buckling (``k_c``),
     von Karman effective skin width, Needham/Gerard crippling (``F_cc``), and
     Euler-Johnson column-crippling interaction.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'CylinderShellResult',
    'CylinderShellSpec',
    'StiffenedPanelResult',
    'StiffenedPanelSpec',
    'analyze_cylindrical_shell_buckling',
    'analyze_stiffened_skin_panel',
    'nasa_sp8007_axial_knockdown',
]

_SKIN_EDGE_KC: dict[str, float] = {
    'simply_supported': 4.0,
    'clamped': 6.97,
    'one_free': 0.425,
}

_CRIPPLING_CE: dict[str, float] = {
    'one_free': 0.56,
    'no_free': 0.67,
}


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.')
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


def nasa_sp8007_axial_knockdown(r_over_t: float) -> float:
    """NASA SP-8007 empirical axial compression knockdown factor gamma(R/t)."""
    rt = _req_float(r_over_t, 'r_over_t', min_val=0.0, strict_min=True)
    phi = (1.0 / 16.0) * math.sqrt(rt)
    return float(1.0 - 0.901 * (1.0 - math.exp(-phi)))


@dataclass(frozen=True)
class CylinderShellSpec:
    """Thin-walled isotropic cylindrical shell specification (strict Pint lengths)."""

    radius: Any
    thickness: Any
    length: Any
    youngs_modulus_mpa: float = 71000.0
    poissons_ratio: float = 0.33
    yield_strength_mpa: float = 450.0
    axial_load_n: float = 0.0
    bending_moment_nm: float = 0.0
    torque_nm: float = 0.0
    external_pressure_mpa: float = 0.0


@dataclass(frozen=True)
class CylinderShellResult:
    """NASA SP-8007 cylindrical shell buckling allowables and interaction audit."""

    radius_mm: float
    thickness_mm: float
    length_mm: float
    r_over_t: float
    batdorf_z: float
    classical_axial_stress_mpa: float
    gamma_axial: float
    gamma_bending: float
    gamma_torsion: float
    gamma_ext_pressure: float
    critical_axial_stress_mpa: float
    critical_bending_stress_mpa: float
    critical_torsion_stress_mpa: float
    critical_ext_pressure_mpa: float
    applied_axial_stress_mpa: float
    applied_bending_stress_mpa: float
    applied_torsion_stress_mpa: float
    applied_ext_pressure_mpa: float
    ratio_axial: float
    ratio_bending: float
    ratio_torsion: float
    ratio_ext_pressure: float
    interaction_index: float
    reserve_factor: float
    margin_of_safety: float
    passes_buckling: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class StiffenedPanelSpec:
    """Flat or curved stiffened aerospace skin-stringer panel specification."""

    panel_length: Any
    stringer_spacing: Any
    skin_thickness: Any
    stringer_flange_width: Any
    stringer_thickness: Any
    stringer_area_mm2: float
    stringer_radius_gyration: Any
    running_load_nx_n_per_mm: float
    youngs_modulus_mpa: float = 71000.0
    poissons_ratio: float = 0.33
    comp_yield_strength_mpa: float = 450.0
    curvature_radius: Any = None
    skin_edge_condition: str = 'simply_supported'
    stringer_edge_type: str = 'one_free'
    end_fixity_c: float = 1.0


@dataclass(frozen=True)
class StiffenedPanelResult:
    """Aerospace stiffened skin-panel buckling, crippling & Euler-Johnson result."""

    panel_length_mm: float
    stringer_spacing_mm: float
    skin_thickness_mm: float
    is_curved: bool
    skin_kc: float
    flat_skin_buckling_mpa: float
    skin_buckling_mpa: float
    effective_skin_width_mm: float
    effective_area_mm2: float
    crippling_stress_fcc_mpa: float
    slenderness_ratio: float
    transition_slenderness: float
    column_regime: str
    column_allowable_mpa: float
    applied_stress_mpa: float
    margin_of_safety: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _solve_interaction_rf(linear_term: float, quad_term: float) -> float:
    """Solve lambda * linear_term + (lambda^2) * quad_term = 1 for positive RF."""
    if linear_term <= 0.0 and quad_term <= 0.0:
        return float('inf')
    if quad_term <= 0.0:
        return 1.0 / linear_term
    disc = linear_term * linear_term + 4.0 * quad_term
    return (-linear_term + math.sqrt(disc)) / (2.0 * quad_term)


def analyze_cylindrical_shell_buckling(spec: CylinderShellSpec) -> CylinderShellResult:
    """Evaluate NASA SP-8007 thin-walled cylindrical shell buckling under combined loads."""
    r_mm = _req_len_mm(spec.radius, 'radius')
    t_mm = _req_len_mm(spec.thickness, 'thickness')
    l_mm = _req_len_mm(spec.length, 'length')
    e_mpa = _req_float(spec.youngs_modulus_mpa, 'youngs_modulus_mpa', min_val=0.0, strict_min=True)
    nu = _req_float(spec.poissons_ratio, 'poissons_ratio', min_val=0.0, strict_min=True)
    if nu >= 0.5:
        raise ValueError(f'poissons_ratio must be < 0.5, got {nu}.')
    _req_float(spec.yield_strength_mpa, 'yield_strength_mpa', min_val=0.0, strict_min=True)
    f_ax = _req_float(spec.axial_load_n, 'axial_load_n', min_val=0.0)
    m_bend = _req_float(spec.bending_moment_nm, 'bending_moment_nm', min_val=0.0)
    t_torq = _req_float(spec.torque_nm, 'torque_nm', min_val=0.0)
    p_ext = _req_float(spec.external_pressure_mpa, 'external_pressure_mpa', min_val=0.0)

    r_over_t = r_mm / t_mm
    if r_over_t < 5.0:
        raise ValueError(f'Thin-walled shell analysis requires R/t >= 5.0, got {r_over_t:.2f}.')

    one_m_nu2 = 1.0 - nu * nu
    batdorf_z = (l_mm * l_mm / (r_mm * t_mm)) * math.sqrt(one_m_nu2)
    phi = (1.0 / 16.0) * math.sqrt(r_over_t)

    sigma_cl = (e_mpa / math.sqrt(3.0 * one_m_nu2)) * (t_mm / r_mm)
    gamma_ax = 1.0 - 0.901 * (1.0 - math.exp(-phi))
    gamma_bend = 1.0 - 0.731 * (1.0 - math.exp(-phi))
    gamma_tors = 0.67
    gamma_ext = 0.75

    sigma_cr_ax = gamma_ax * sigma_cl
    sigma_cr_bend = gamma_bend * sigma_cl

    # Moderate-length torsional buckling (Batdorf / NASA SP-8007).
    tau_cl = 0.747 * e_mpa / (one_m_nu2 ** 0.75) * ((t_mm / r_mm) ** 1.25) * math.sqrt(r_mm / l_mm)
    tau_cr = gamma_tors * tau_cl

    # External pressure buckling: Windenburg-Trilling moderate-length + Levy long-cylinder floor.
    d_mm = 2.0 * r_mm
    t_over_d = t_mm / d_mm
    l_over_d = l_mm / d_mm
    p_long = (e_mpa / (4.0 * one_m_nu2)) * ((t_mm / r_mm) ** 3)
    denom_wt = l_over_d - 0.45 * math.sqrt(t_over_d)
    if denom_wt > 1e-4:
        p_wt = (2.42 * e_mpa * (t_over_d ** 2.5)) / ((one_m_nu2 ** 0.75) * denom_wt)
        p_cl_ext = max(p_wt, p_long)
    else:
        p_cl_ext = p_long
    p_cr_ext = gamma_ext * p_cl_ext

    # Applied membrane stresses (N / mm^2 == MPa; N*m * 1000 == N*mm).
    sigma_a = f_ax / (2.0 * math.pi * r_mm * t_mm)
    sigma_b = (m_bend * 1000.0) / (math.pi * r_mm * r_mm * t_mm)
    tau_t = (t_torq * 1000.0) / (2.0 * math.pi * r_mm * r_mm * t_mm)

    r_c = sigma_a / sigma_cr_ax
    r_b = sigma_b / sigma_cr_bend
    r_t = tau_t / tau_cr
    r_p = p_ext / p_cr_ext

    linear_term = r_c + r_b + r_p
    quad_term = r_t * r_t
    interaction_idx = linear_term + quad_term
    rf = _solve_interaction_rf(linear_term, quad_term)
    ms = rf - 1.0 if math.isfinite(rf) else float('inf')
    passes = bool(interaction_idx <= 1.0)

    return CylinderShellResult(
        r_mm, t_mm, l_mm, float(r_over_t), float(batdorf_z), float(sigma_cl),
        float(gamma_ax), float(gamma_bend), float(gamma_tors), float(gamma_ext),
        float(sigma_cr_ax), float(sigma_cr_bend), float(tau_cr), float(p_cr_ext),
        float(sigma_a), float(sigma_b), float(tau_t), float(p_ext),
        float(r_c), float(r_b), float(r_t), float(r_p),
        float(interaction_idx), float(rf), float(ms), passes,
    )


def analyze_stiffened_skin_panel(spec: StiffenedPanelSpec) -> StiffenedPanelResult:
    """Evaluate aerospace stiffened skin-panel buckling, Needham crippling & Euler-Johnson column."""
    l_mm = _req_len_mm(spec.panel_length, 'panel_length')
    b_mm = _req_len_mm(spec.stringer_spacing, 'stringer_spacing')
    t_skin = _req_len_mm(spec.skin_thickness, 'skin_thickness')
    b_flange = _req_len_mm(spec.stringer_flange_width, 'stringer_flange_width')
    t_str = _req_len_mm(spec.stringer_thickness, 'stringer_thickness')
    a_str = _req_float(spec.stringer_area_mm2, 'stringer_area_mm2', min_val=0.0, strict_min=True)
    rho_mm = _req_len_mm(spec.stringer_radius_gyration, 'stringer_radius_gyration')
    nx = _req_float(spec.running_load_nx_n_per_mm, 'running_load_nx_n_per_mm', min_val=0.0, strict_min=True)
    e_mpa = _req_float(spec.youngs_modulus_mpa, 'youngs_modulus_mpa', min_val=0.0, strict_min=True)
    nu = _req_float(spec.poissons_ratio, 'poissons_ratio', min_val=0.0, strict_min=True)
    f_cy = _req_float(spec.comp_yield_strength_mpa, 'comp_yield_strength_mpa', min_val=0.0, strict_min=True)
    c_fix = _req_float(spec.end_fixity_c, 'end_fixity_c', min_val=0.0, strict_min=True)

    if spec.skin_edge_condition not in _SKIN_EDGE_KC:
        raise ValueError(f'skin_edge_condition must be one of {sorted(_SKIN_EDGE_KC)}, got {spec.skin_edge_condition!r}.')
    if spec.stringer_edge_type not in _CRIPPLING_CE:
        raise ValueError(f'stringer_edge_type must be one of {sorted(_CRIPPLING_CE)}, got {spec.stringer_edge_type!r}.')

    kc = _SKIN_EDGE_KC[spec.skin_edge_condition]
    flat_sigma_cr = (kc * math.pi * math.pi * e_mpa) / (12.0 * (1.0 - nu * nu)) * ((t_skin / b_mm) ** 2)

    is_curved = spec.curvature_radius is not None
    if is_curved:
        r_curve = _req_len_mm(spec.curvature_radius, 'curvature_radius')
        curve_term = 0.3 * e_mpa * (t_skin / r_curve)
        skin_sigma_cr = math.hypot(flat_sigma_cr, curve_term)
    else:
        skin_sigma_cr = flat_sigma_cr

    # Needham / Gerard local flange crippling stress F_cc.
    c_e = _CRIPPLING_CE[spec.stringer_edge_type]
    fcc_raw = f_cy * c_e * (((t_str / b_flange) * math.sqrt(e_mpa / f_cy)) ** 0.75)
    f_cc = min(f_cy, float(fcc_raw))

    # Euler-Johnson column-crippling interaction.
    l_eff = l_mm / math.sqrt(c_fix)
    slenderness = l_eff / rho_mm
    lambda_c = math.pi * math.sqrt(2.0 * e_mpa / f_cc)
    if slenderness <= lambda_c:
        regime = 'johnson'
        f_col = f_cc * (1.0 - (f_cc * slenderness * slenderness) / (4.0 * math.pi * math.pi * e_mpa))
    else:
        regime = 'euler'
        f_col = (math.pi * math.pi * e_mpa) / (slenderness * slenderness)

    # von Karman effective skin width at column allowable stress.
    b_eff = min(b_mm, 1.9 * t_skin * math.sqrt(e_mpa / max(f_col, 1e-6)))
    a_eff = a_str + b_eff * t_skin
    sigma_app = (nx * b_mm) / a_eff
    ms = (f_col / sigma_app) - 1.0
    passes = bool(ms >= 0.0)

    return StiffenedPanelResult(
        l_mm, b_mm, t_skin, is_curved, float(kc), float(flat_sigma_cr), float(skin_sigma_cr),
        float(b_eff), float(a_eff), float(f_cc), float(slenderness), float(lambda_c),
        regime, float(f_col), float(sigma_app), float(ms), passes,
    )
