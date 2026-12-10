"""Structural Adhesive Bonded Lap-Joint Analysis (Volkersen & Goland-Reissner).

Pure-Python + NumPy adhesive joint mechanics engine (zero OCC, PyQt6, or OpenGL
dependencies):
  1. Structural adhesive presets (``epoxy_structural``, ``acrylic_toughened``,
     ``polyurethane_flex``, ``silicone_rtv``).
  2. Volkersen (1938) shear-lag peak vs average shear stress & stress-concentration
     factor (balanced and imbalanced adherends, single-lap and double-lap).
  3. Goland-Reissner (1944) eccentric bending-moment factor ``k``, peak shear,
     and peak transverse peel stress at the overlap edges.
  4. Scarf-joint uniform shear/normal stress reduction and governing failure-mode
     safety factor audit.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'ADHESIVE_PRESETS',
    'AdhesiveLapJointResult',
    'AdhesiveLapJointSpec',
    'ScarfJointResult',
    'ScarfJointSpec',
    'analyze_adhesive_lap_joint',
    'analyze_scarf_joint',
]

ADHESIVE_PRESETS: dict[str, dict[str, float]] = {
    'epoxy_structural': {
        'shear_modulus_mpa': 1100.0,
        'youngs_modulus_mpa': 3000.0,
        'poissons_ratio': 0.36,
        'shear_strength_mpa': 28.0,
        'peel_strength_mpa': 22.0,
    },
    'acrylic_toughened': {
        'shear_modulus_mpa': 650.0,
        'youngs_modulus_mpa': 1800.0,
        'poissons_ratio': 0.38,
        'shear_strength_mpa': 22.0,
        'peel_strength_mpa': 18.0,
    },
    'polyurethane_flex': {
        'shear_modulus_mpa': 45.0,
        'youngs_modulus_mpa': 130.0,
        'poissons_ratio': 0.44,
        'shear_strength_mpa': 9.0,
        'peel_strength_mpa': 8.0,
    },
    'silicone_rtv': {
        'shear_modulus_mpa': 2.0,
        'youngs_modulus_mpa': 6.0,
        'poissons_ratio': 0.48,
        'shear_strength_mpa': 2.2,
        'peel_strength_mpa': 2.0,
    },
}


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 25.0 * mm), got {type(val).__name__}.')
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


def _safe_coth(x: float) -> float:
    """Overflow-safe coth(x) for x > 0."""
    if x > 20.0:
        return 1.0
    if x < 1e-6:
        return 1.0 / max(x, 1e-12)
    return 1.0 / math.tanh(x)


@dataclass(frozen=True)
class AdhesiveLapJointSpec:
    """Single-lap or double-lap structural adhesive joint specification."""

    overlap_length: Any
    bond_width: Any
    adherend1_thickness: Any
    adhesive_thickness: Any
    applied_load_n: float
    adhesive_preset: str = 'epoxy_structural'
    adherend1_modulus_mpa: float = 70000.0
    adherend2_thickness: Any = None
    adherend2_modulus_mpa: float | None = None
    adherend_yield_mpa: float = 276.0
    adherend_poissons_ratio: float = 0.33
    joint_type: str = 'single_lap'


@dataclass(frozen=True)
class AdhesiveLapJointResult:
    """Volkersen shear-lag & Goland-Reissner peel/shear audit result."""

    joint_type: str
    adhesive_preset: str
    overlap_length_mm: float
    bond_width_mm: float
    bond_area_mm2: float
    applied_load_n: float
    average_shear_stress_mpa: float
    volkersen_omega_per_mm: float
    volkersen_peak_shear_mpa: float
    volkersen_scf: float
    goland_reissner_k: float
    goland_reissner_peak_shear_mpa: float
    goland_reissner_peak_peel_mpa: float
    adherend_peak_stress_mpa: float
    sf_adhesive_shear: float
    sf_adhesive_peel: float
    sf_adherend_yield: float
    governing_sf: float
    governing_mode: str
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScarfJointSpec:
    """Bonded scarf-joint specification (eliminates shear-lag & peel eccentricity)."""

    adherend_thickness: Any
    bond_width: Any
    scarf_angle_deg: float
    applied_load_n: float
    adhesive_preset: str = 'epoxy_structural'
    adherend_yield_mpa: float = 276.0


@dataclass(frozen=True)
class ScarfJointResult:
    """Scarf-joint uniform shear & normal stress reduction result."""

    adhesive_preset: str
    scarf_angle_deg: float
    scarf_bond_length_mm: float
    scarf_bond_area_mm2: float
    adherend_nominal_stress_mpa: float
    uniform_shear_stress_mpa: float
    uniform_normal_stress_mpa: float
    sf_adhesive_shear: float
    sf_adhesive_peel: float
    sf_adherend_yield: float
    governing_sf: float
    governing_mode: str
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _goland_reissner_peel_edge(p_bar: float, t_mm: float, c_mm: float, g_param: float, k_bend: float, k_shear: float) -> float:
    """Overflow-safe Goland-Reissner peak transverse peel stress at overlap edge (x = c)."""
    if g_param > 15.0:
        ratio_bend = 1.0
        ratio_shear = 1.0
    else:
        s2 = math.sinh(2.0 * g_param)
        c2 = math.cosh(2.0 * g_param)
        sin2 = math.sin(2.0 * g_param)
        cos2 = math.cos(2.0 * g_param)
        denom = max(s2 + sin2, 1e-12)
        ratio_bend = (s2 - sin2) / denom
        ratio_shear = (c2 + cos2) / denom
    term = 0.5 * g_param * g_param * k_bend * ratio_bend + g_param * k_shear * ratio_shear
    return max(0.0, (p_bar * t_mm / (c_mm * c_mm)) * term)


def analyze_adhesive_lap_joint(spec: AdhesiveLapJointSpec) -> AdhesiveLapJointResult:
    """Evaluate Volkersen shear-lag and Goland-Reissner peel/shear for a bonded lap joint."""
    if spec.adhesive_preset not in ADHESIVE_PRESETS:
        raise ValueError(f'adhesive_preset must be one of {sorted(ADHESIVE_PRESETS)}, got {spec.adhesive_preset!r}.')
    if spec.joint_type not in ('single_lap', 'double_lap'):
        raise ValueError(f"joint_type must be 'single_lap' or 'double_lap', got {spec.joint_type!r}.")

    l_mm = _req_len_mm(spec.overlap_length, 'overlap_length')
    b_mm = _req_len_mm(spec.bond_width, 'bond_width')
    t1 = _req_len_mm(spec.adherend1_thickness, 'adherend1_thickness')
    t_a = _req_len_mm(spec.adhesive_thickness, 'adhesive_thickness')
    f_n = _req_float(spec.applied_load_n, 'applied_load_n', min_val=0.0, strict_min=True)
    e1 = _req_float(spec.adherend1_modulus_mpa, 'adherend1_modulus_mpa', min_val=0.0, strict_min=True)
    t2 = _req_len_mm(spec.adherend2_thickness, 'adherend2_thickness') if spec.adherend2_thickness is not None else t1
    e2 = _req_float(spec.adherend2_modulus_mpa, 'adherend2_modulus_mpa', min_val=0.0, strict_min=True) if spec.adherend2_modulus_mpa is not None else e1
    sy = _req_float(spec.adherend_yield_mpa, 'adherend_yield_mpa', min_val=0.0, strict_min=True)
    nu = _req_float(spec.adherend_poissons_ratio, 'adherend_poissons_ratio', min_val=0.0, strict_min=True)

    adh = ADHESIVE_PRESETS[spec.adhesive_preset]
    g_a = adh['shear_modulus_mpa']
    e_a = adh['youngs_modulus_mpa']
    tau_allow = adh['shear_strength_mpa']
    peel_allow = adh['peel_strength_mpa']

    n_planes = 2.0 if spec.joint_type == 'double_lap' else 1.0
    bond_area = n_planes * b_mm * l_mm
    tau_avg = f_n / bond_area

    # Volkersen (1938) shear-lag model.
    omega = math.sqrt((g_a / t_a) * (1.0 / (e1 * t1) + 1.0 / (e2 * t2)))
    u_v = omega * l_mm
    w_ratio = (e1 * t1) / (e2 * t2)
    if u_v > 20.0:
        # Asymptotic limit as sinh(u) ~ cosh(u) >> 1.
        scf1 = u_v / (1.0 + w_ratio)
        scf2 = (u_v * w_ratio) / (1.0 + w_ratio)
    else:
        sinh_u = max(math.sinh(u_v), 1e-12)
        cosh_u = math.cosh(u_v)
        scf1 = (u_v / sinh_u) * (cosh_u + w_ratio) / (1.0 + w_ratio)
        scf2 = (u_v / sinh_u) * (w_ratio * cosh_u + 1.0) / (1.0 + w_ratio)
    volk_scf = max(1.0, scf1, scf2)
    tau_volk_peak = tau_avg * volk_scf

    # Goland-Reissner (1944) bending-moment factor k, peak shear, and peak peel.
    p_bar = f_n / b_mm
    if spec.joint_type == 'single_lap':
        c_mm = 0.5 * l_mm
        t_avg = 0.5 * (t1 + t2)
        e_avg = 0.5 * (e1 + e2)
        u2 = math.sqrt(1.5 * (1.0 - nu * nu)) * (c_mm / t_avg) * math.sqrt(p_bar / (e_avg * t_avg))
        k_bend = 1.0 / (1.0 + 2.0 * math.sqrt(2.0) * math.tanh(min(u2, 20.0)))
        beta_c = math.sqrt((8.0 * g_a * t_avg) / (e_avg * t_a)) * (c_mm / t_avg)
        tau_gr = (p_bar / (8.0 * c_mm)) * (beta_c * (1.0 + 3.0 * k_bend) * _safe_coth(beta_c) + 3.0 * (1.0 - k_bend))
        gamma_c = (c_mm / t_avg) * (((6.0 * e_a * t_avg) / (e_avg * t_a)) ** 0.25)
        k_prime = k_bend * (c_mm / t_avg) * math.sqrt(3.0 * (1.0 - nu * nu) * p_bar / (e_avg * t_avg))
        peel_gr = _goland_reissner_peel_edge(p_bar, t_avg, c_mm, gamma_c, k_bend, k_prime)
        sigma_adh = (f_n / (b_mm * min(t1, t2))) * (1.0 + 3.0 * k_bend)
    else:
        k_bend = 0.0
        tau_gr = tau_volk_peak
        peel_gr = 0.0
        sigma_adh = f_n / (b_mm * min(t1, t2))

    tau_gov = max(tau_volk_peak, tau_gr)
    sf_shear = tau_allow / max(tau_gov, 1e-12)
    sf_peel = peel_allow / peel_gr if peel_gr > 1e-12 else float('inf')
    sf_adh = sy / max(sigma_adh, 1e-12)

    gov_mode, gov_sf = _min_mode(sf_shear, sf_peel, sf_adh)
    return AdhesiveLapJointResult(
        spec.joint_type, spec.adhesive_preset, l_mm, b_mm, float(bond_area), float(f_n),
        float(tau_avg), float(omega), float(tau_volk_peak), float(volk_scf),
        float(k_bend), float(tau_gr), float(peel_gr), float(sigma_adh),
        float(sf_shear), float(sf_peel), float(sf_adh),
        float(gov_sf), gov_mode, bool(gov_sf >= 1.0),
    )


def _min_mode(sf_shear: float, sf_peel: float, sf_adh: float) -> tuple[str, float]:
    best_mode = 'adhesive_shear'
    best_sf = sf_shear
    if sf_peel < best_sf:
        best_mode = 'adhesive_peel'
        best_sf = sf_peel
    if sf_adh < best_sf:
        best_mode = 'adherend_yield'
        best_sf = sf_adh
    return best_mode, best_sf


def analyze_scarf_joint(spec: ScarfJointSpec) -> ScarfJointResult:
    """Evaluate uniform shear and normal stresses in a bonded scarf joint."""
    if spec.adhesive_preset not in ADHESIVE_PRESETS:
        raise ValueError(f'adhesive_preset must be one of {sorted(ADHESIVE_PRESETS)}, got {spec.adhesive_preset!r}.')
    t_mm = _req_len_mm(spec.adherend_thickness, 'adherend_thickness')
    b_mm = _req_len_mm(spec.bond_width, 'bond_width')
    theta_deg = _req_float(spec.scarf_angle_deg, 'scarf_angle_deg', min_val=0.5)
    if theta_deg >= 60.0:
        raise ValueError(f'scarf_angle_deg must be < 60.0 deg, got {theta_deg}.')
    f_n = _req_float(spec.applied_load_n, 'applied_load_n', min_val=0.0, strict_min=True)
    sy = _req_float(spec.adherend_yield_mpa, 'adherend_yield_mpa', min_val=0.0, strict_min=True)

    adh = ADHESIVE_PRESETS[spec.adhesive_preset]
    theta = math.radians(theta_deg)
    sin_t = math.sin(theta)
    cos_t = math.cos(theta)
    l_scarf = t_mm / sin_t
    area_scarf = b_mm * l_scarf
    sigma_0 = f_n / (b_mm * t_mm)

    tau_scarf = sigma_0 * sin_t * cos_t
    sigma_scarf = sigma_0 * sin_t * sin_t

    sf_shear = adh['shear_strength_mpa'] / max(tau_scarf, 1e-12)
    sf_peel = adh['peel_strength_mpa'] / max(sigma_scarf, 1e-12)
    sf_adh = sy / max(sigma_0, 1e-12)
    gov_mode, gov_sf = _min_mode(sf_shear, sf_peel, sf_adh)

    return ScarfJointResult(
        spec.adhesive_preset, float(theta_deg), float(l_scarf), float(area_scarf),
        float(sigma_0), float(tau_scarf), float(sigma_scarf),
        float(sf_shear), float(sf_peel), float(sf_adh),
        float(gov_sf), gov_mode, bool(gov_sf >= 1.0),
    )
