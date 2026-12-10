"""API 579-1 / BS 7910 Failure Assessment Diagram (FAD) & Leak-Before-Break (LBB).

Pure-Python + NumPy Fitness-for-Service fracture mechanics engine (zero OCC,
PyQt6, or OpenGL dependencies):
  1. API 579-1 / BS 7910 Option-1 general FAD locus
     ``K_r(L_r) = (1 - 0.14 * L_r^2) * (0.3 + 0.7 * exp(-0.65 * L_r^6))``
     with flow-stress plastic collapse cutoff ``L_r_max``.
  2. Through-wall (with Folias cylinder bulging ``M_t``) and semi-elliptical
     surface crack ``K_I``, reference stress ``sigma_ref``, assessment point
     ``(L_r, K_r)``, and exact radial Reserve Factor.
  3. Pressurized pipe/vessel Leak-Before-Break (LBB) audit comparing critical
     through-wall crack length ``2c_crit`` to detectable leakage crack length
     ``2c_leak`` (NUREG-1061 / API 579 margin >= 2.0).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'FADAssessmentResult',
    'FADAssessmentSpec',
    'LBBResult',
    'LBBSpec',
    'analyze_api579_fad',
    'analyze_leak_before_break',
    'api579_option1_kr_limit',
]


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 12.0 * mm), got {type(val).__name__}.')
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


def api579_option1_kr_limit(l_r: float, l_r_max: float = 1.25) -> float:
    """API 579-1 / BS 7910 Option-1 general FAD boundary K_r(L_r)."""
    lr = _req_float(l_r, 'l_r', min_val=0.0)
    lrm = _req_float(l_r_max, 'l_r_max', min_val=1.0)
    if lr > lrm:
        return 0.0
    val = (1.0 - 0.14 * lr * lr) * (0.3 + 0.7 * math.exp(-0.65 * (lr ** 6)))
    return float(max(0.0, val))


@dataclass(frozen=True)
class FADAssessmentSpec:
    """API 579-1 Option-1 FAD crack assessment specification."""

    crack_type: str
    wall_thickness: Any
    crack_half_length: Any
    primary_membrane_mpa: float
    yield_strength_mpa: float
    uts_mpa: float
    fracture_toughness_mpa_sqrt_m: float
    crack_depth: Any = None
    primary_bending_mpa: float = 0.0
    secondary_stress_mpa: float = 0.0
    cylinder_radius: Any = None


@dataclass(frozen=True)
class FADAssessmentResult:
    """API 579-1 Option-1 FAD assessment point, locus boundary & reserve factor."""

    crack_type: str
    wall_thickness_mm: float
    crack_half_length_mm: float
    crack_depth_mm: float | None
    folias_bulging_mt: float
    k_i_primary_mpa_sqrt_m: float
    k_i_secondary_mpa_sqrt_m: float
    k_i_total_mpa_sqrt_m: float
    sigma_ref_mpa: float
    l_r: float
    l_r_max: float
    k_r: float
    k_r_limit: float
    reserve_factor: float
    governing_regime: str
    is_acceptable: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LBBSpec:
    """Pressurized cylinder/pipe Leak-Before-Break (LBB) specification."""

    cylinder_radius: Any
    wall_thickness: Any
    internal_pressure_mpa: float
    yield_strength_mpa: float
    uts_mpa: float
    fracture_toughness_mpa_sqrt_m: float
    youngs_modulus_mpa: float = 200_000.0
    detectable_leak_rate_lpm: float = 3.8
    fluid_density_kg_m3: float = 998.0
    discharge_coeff: float = 0.61
    min_lbb_length_ratio: float = 2.0


@dataclass(frozen=True)
class LBBResult:
    """Leak-Before-Break critical vs detectable through-wall crack audit."""

    hoop_stress_mpa: float
    detectable_leak_rate_lpm: float
    detectable_crack_length_2c_mm: float
    critical_crack_length_2c_mm: float
    lbb_length_ratio: float
    min_required_ratio: float
    critical_crack_fad_lr: float
    critical_crack_fad_kr: float
    passes_lbb: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _solve_fad_rf(l_r: float, k_r_p: float, k_r_s: float, l_r_max: float) -> float:
    """Bisection for exact primary-load Reserve Factor intersecting the FAD locus."""
    if l_r <= 1e-12 and k_r_p <= 1e-12:
        return float('inf')
    if k_r_s >= api579_option1_kr_limit(0.0, l_r_max):
        return 0.0

    def _inside(scale: float) -> bool:
        lr_s = scale * l_r
        if lr_s > l_r_max:
            return False
        kr_s = scale * k_r_p + k_r_s
        return kr_s <= api579_option1_kr_limit(lr_s, l_r_max)

    hi = (l_r_max / l_r) if l_r > 1e-12 else 100.0
    if k_r_p > 1e-12:
        hi = min(hi, (1.1 - k_r_s) / k_r_p)
    hi = max(hi, 1e-6)
    while _inside(hi) and hi < 1e4:
        hi *= 2.0
    lo = 0.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        if _inside(mid):
            lo = mid
        else:
            hi = mid
    return float(lo)


def analyze_api579_fad(spec: FADAssessmentSpec) -> FADAssessmentResult:
    """Evaluate an API 579-1 / BS 7910 Option-1 Failure Assessment Diagram point."""
    if spec.crack_type not in ('through_wall', 'surface_semi_elliptical'):
        raise ValueError(f"crack_type must be 'through_wall' or 'surface_semi_elliptical', got {spec.crack_type!r}.")
    t_mm = _req_len_mm(spec.wall_thickness, 'wall_thickness')
    c_mm = _req_len_mm(spec.crack_half_length, 'crack_half_length')
    p_m = _req_float(spec.primary_membrane_mpa, 'primary_membrane_mpa', min_val=0.0)
    p_b = _req_float(spec.primary_bending_mpa, 'primary_bending_mpa', min_val=0.0)
    q_s = _req_float(spec.secondary_stress_mpa, 'secondary_stress_mpa', min_val=0.0)
    sy = _req_float(spec.yield_strength_mpa, 'yield_strength_mpa', min_val=0.0, strict_min=True)
    su = _req_float(spec.uts_mpa, 'uts_mpa', min_val=sy)
    k_mat = _req_float(spec.fracture_toughness_mpa_sqrt_m, 'fracture_toughness_mpa_sqrt_m', min_val=0.0, strict_min=True)

    r_cyl_mm = _req_len_mm(spec.cylinder_radius, 'cylinder_radius') if spec.cylinder_radius is not None else None
    m_t = math.sqrt(1.0 + 1.61 * (c_mm * c_mm) / (r_cyl_mm * t_mm)) if r_cyl_mm is not None else 1.0

    a_mm: float | None = None
    if spec.crack_type == 'through_wall':
        c_m = c_mm * 1e-3
        root_pi_c = math.sqrt(math.pi * c_m)
        k_p = m_t * (p_m + p_b) * root_pi_c
        k_s = m_t * q_s * root_pi_c
        sigma_ref = (p_b + math.sqrt(p_b * p_b + 9.0 * ((m_t * p_m) ** 2))) / 3.0
    else:
        if spec.crack_depth is None:
            raise ValueError("crack_depth is required for crack_type='surface_semi_elliptical'.")
        a_mm = _req_len_mm(spec.crack_depth, 'crack_depth')
        if a_mm >= t_mm:
            raise ValueError(f'crack_depth ({a_mm} mm) must be < wall_thickness ({t_mm} mm).')
        a_m = a_mm * 1e-3
        aspect = a_mm / c_mm
        q_shape = 1.0 + 1.464 * (min(aspect, 1.0 / aspect) ** 1.65)
        m_m = (1.13 - 0.09 * min(aspect, 1.0)) + (-0.54 + 0.89 / (0.2 + min(aspect, 1.0))) * ((a_mm / t_mm) ** 2)
        m_m = max(1.0, min(2.5, m_m))
        m_b = m_m * max(0.3, 1.0 - 0.65 * (a_mm / t_mm))
        root_pi_a = math.sqrt(math.pi * a_m / q_shape)
        k_p = (m_m * p_m + m_b * p_b) * root_pi_a
        k_s = m_m * q_s * root_pi_a
        alpha_lig = (a_mm / t_mm) / (1.0 + t_mm / c_mm)
        p_m_eff = p_m / max(1.0 - alpha_lig, 0.05)
        sigma_ref = (p_b + math.sqrt(p_b * p_b + 9.0 * p_m_eff * p_m_eff)) / 3.0

    l_r_max = 0.5 * (sy + su) / sy
    l_r = sigma_ref / sy
    k_r_p = k_p / k_mat
    rho_sec = min(0.10, 0.05 * (k_s / k_mat)) if q_s > 0.0 else 0.0
    k_r_s = (k_s / k_mat) + rho_sec
    k_r = k_r_p + k_r_s
    k_r_lim = api579_option1_kr_limit(l_r, l_r_max)
    is_acc = bool(l_r <= l_r_max and k_r <= k_r_lim)
    rf = _solve_fad_rf(l_r, k_r_p, k_r_s, l_r_max)

    if l_r > 0.8 * l_r_max:
        regime = 'plastic_collapse'
    elif k_r > 0.8 * max(k_r_lim, 1e-6):
        regime = 'brittle_fracture'
    else:
        regime = 'elastic_plastic'

    return FADAssessmentResult(
        spec.crack_type, t_mm, c_mm, a_mm, float(m_t),
        float(k_p), float(k_s), float(k_p + k_s), float(sigma_ref),
        float(l_r), float(l_r_max), float(k_r), float(k_r_lim),
        float(rf), regime, is_acc,
    )


def analyze_leak_before_break(spec: LBBSpec) -> LBBResult:
    """Perform a pressurized-cylinder Leak-Before-Break (LBB) margin audit."""
    from kenforma.units import mm

    r_mm = _req_len_mm(spec.cylinder_radius, 'cylinder_radius')
    t_mm = _req_len_mm(spec.wall_thickness, 'wall_thickness')
    p_mpa = _req_float(spec.internal_pressure_mpa, 'internal_pressure_mpa', min_val=0.0, strict_min=True)
    sy = _req_float(spec.yield_strength_mpa, 'yield_strength_mpa', min_val=0.0, strict_min=True)
    su = _req_float(spec.uts_mpa, 'uts_mpa', min_val=sy)
    k_mat = _req_float(spec.fracture_toughness_mpa_sqrt_m, 'fracture_toughness_mpa_sqrt_m', min_val=0.0, strict_min=True)
    e_mpa = _req_float(spec.youngs_modulus_mpa, 'youngs_modulus_mpa', min_val=0.0, strict_min=True)
    q_det_lpm = _req_float(spec.detectable_leak_rate_lpm, 'detectable_leak_rate_lpm', min_val=0.0, strict_min=True)
    rho = _req_float(spec.fluid_density_kg_m3, 'fluid_density_kg_m3', min_val=0.0, strict_min=True)
    cd = _req_float(spec.discharge_coeff, 'discharge_coeff', min_val=0.1)
    min_ratio = _req_float(spec.min_lbb_length_ratio, 'min_lbb_length_ratio', min_val=1.0)

    sigma_h = p_mpa * r_mm / t_mm

    # 1. Solve critical through-wall crack half-length c_crit via FAD bisection.
    def _fad_at_c(c_half_mm: float) -> FADAssessmentResult:
        return analyze_api579_fad(FADAssessmentSpec(
            crack_type='through_wall',
            wall_thickness=t_mm * mm,
            crack_half_length=c_half_mm * mm,
            primary_membrane_mpa=sigma_h,
            yield_strength_mpa=sy,
            uts_mpa=su,
            fracture_toughness_mpa_sqrt_m=k_mat,
            cylinder_radius=r_mm * mm,
        ))

    lo_c, hi_c = 0.5, max(50.0, 2.0 * r_mm)
    while _fad_at_c(hi_c).is_acceptable and hi_c < 20_000.0:
        hi_c *= 2.0
    for _ in range(45):
        mid_c = 0.5 * (lo_c + hi_c)
        if _fad_at_c(mid_c).is_acceptable:
            lo_c = mid_c
        else:
            hi_c = mid_c
    c_crit_mm = lo_c
    crit_fad = _fad_at_c(c_crit_mm)

    # 2. Solve detectable leakage crack half-length c_leak from elastic COA + orifice flow.
    q_target_m3_s = q_det_lpm / 60_000.0
    v_jet = math.sqrt(2.0 * (p_mpa * 1e6) / rho)

    def _leak_q(c_half_mm: float) -> float:
        c_m = c_half_mm * 1e-3
        mt = math.sqrt(1.0 + 1.61 * (c_half_mm * c_half_mm) / (r_mm * t_mm))
        coa_m2 = 2.0 * math.pi * c_m * c_m * (sigma_h / e_mpa) * mt * mt
        return cd * coa_m2 * v_jet

    lo_l, hi_l = 0.5, max(50.0, r_mm)
    while _leak_q(hi_l) < q_target_m3_s and hi_l < 20_000.0:
        hi_l *= 2.0
    for _ in range(45):
        mid_l = 0.5 * (lo_l + hi_l)
        if _leak_q(mid_l) < q_target_m3_s:
            lo_l = mid_l
        else:
            hi_l = mid_l
    c_leak_mm = hi_l

    ratio = (2.0 * c_crit_mm) / max(2.0 * c_leak_mm, 1e-9)
    return LBBResult(
        float(sigma_h), float(q_det_lpm), float(2.0 * c_leak_mm), float(2.0 * c_crit_mm),
        float(ratio), float(min_ratio), float(crit_fad.l_r), float(crit_fad.k_r),
        bool(ratio >= min_ratio),
    )
