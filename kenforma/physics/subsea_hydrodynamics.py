"""Marine / Subsea Hydrodynamics — Buoyancy, Pressure-Hull Implosion & Drag.

Pure-Python + NumPy naval architecture & deep-submergence engine (zero OCC,
PyQt6, or OpenGL dependencies):
  1. Archimedes buoyancy and metacentric height ``GM = KB + BM - KG`` stability.
  2. Deep-sea spherical (Zoelly) and cylindrical (Windenburg-Trilling/Levy)
     pressure-hull elastic buckling and yield implosion depth across Ti-6Al-4V,
     Al 7075-T6, acrylic PMMA, and HY-80 steel.
  3. ITTC-57 skin-friction + Hoerner form-factor drag & propulsion power.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'SUBSEA_HULL_MATERIALS',
    'BuoyancyStabilityResult',
    'BuoyancyStabilitySpec',
    'PressureHullResult',
    'PressureHullSpec',
    'SubseaDragResult',
    'SubseaDragSpec',
    'analyze_pressure_hull_implosion',
    'analyze_subsea_buoyancy',
    'analyze_subsea_drag',
]

_G = 9.80665
_P_ATM_PA = 101_325.0

SUBSEA_HULL_MATERIALS: dict[str, dict[str, float]] = {
    'ti_6al_4v': {'e_mpa': 113800.0, 'nu': 0.34, 'sy_mpa': 880.0, 'rho_kg_m3': 4430.0},
    'al_7075_t6': {'e_mpa': 71700.0, 'nu': 0.33, 'sy_mpa': 503.0, 'rho_kg_m3': 2810.0},
    'acrylic_pmma': {'e_mpa': 3100.0, 'nu': 0.37, 'sy_mpa': 70.0, 'rho_kg_m3': 1190.0},
    'hy_80_steel': {'e_mpa': 205000.0, 'nu': 0.29, 'sy_mpa': 550.0, 'rho_kg_m3': 7850.0},
}


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 500.0 * mm), got {type(val).__name__}.')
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


@dataclass(frozen=True)
class BuoyancyStabilitySpec:
    """Archimedes buoyancy and metacentric stability specification."""

    displaced_volume_m3: float
    dry_mass_kg: float
    kb_m: float
    kg_m: float
    waterplane_inertia_m4: float = 0.0
    seawater_density_kg_m3: float = 1025.0


@dataclass(frozen=True)
class BuoyancyStabilityResult:
    """Buoyancy balance, metacentric height GM & righting stiffness result."""

    buoyancy_force_n: float
    weight_force_n: float
    net_buoyancy_n: float
    is_positively_buoyant: bool
    bm_m: float
    gm_m: float
    is_stable: bool
    righting_moment_nm_per_deg: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class PressureHullSpec:
    """Deep-sea spherical or cylindrical pressure-hull implosion specification."""

    geometry: str
    outer_diameter: Any
    wall_thickness: Any
    material: str
    operating_depth_m: float
    hull_length: Any = None
    knockdown_factor: float = 0.70
    seawater_density_kg_m3: float = 1025.0
    min_safety_factor: float = 1.5


@dataclass(frozen=True)
class PressureHullResult:
    """Pressure-hull buckling/yield collapse pressure, crush depth & safety factor."""

    geometry: str
    material: str
    outer_diameter_mm: float
    wall_thickness_mm: float
    operating_depth_m: float
    operating_pressure_mpa: float
    buckling_collapse_mpa: float
    yield_collapse_mpa: float
    governing_collapse_mpa: float
    governing_mode: str
    crush_depth_m: float
    safety_factor: float
    hull_mass_kg: float
    displaced_mass_kg: float
    buoyancy_ratio: float
    passes_depth: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SubseaDragSpec:
    """ITTC-57 skin-friction & Hoerner form-drag propulsion specification."""

    hull_length: Any
    hull_diameter: Any
    speed_m_s: float
    wetted_surface_area_m2: float | None = None
    propulsive_efficiency: float = 0.65
    seawater_density_kg_m3: float = 1025.0
    kinematic_viscosity_m2_s: float = 1.19e-6


@dataclass(frozen=True)
class SubseaDragResult:
    """ITTC-57 hydrodynamic resistance & shaft propulsion power result."""

    reynolds_number: float
    cf_ittc57: float
    form_factor_1_plus_k: float
    ct_total: float
    wetted_surface_area_m2: float
    drag_force_n: float
    effective_power_w: float
    shaft_power_w: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def analyze_subsea_buoyancy(spec: BuoyancyStabilitySpec) -> BuoyancyStabilityResult:
    """Evaluate Archimedes buoyancy and metacentric height GM = KB + BM - KG."""
    vol = _req_float(spec.displaced_volume_m3, 'displaced_volume_m3', min_val=0.0, strict_min=True)
    mass = _req_float(spec.dry_mass_kg, 'dry_mass_kg', min_val=0.0, strict_min=True)
    kb = _req_float(spec.kb_m, 'kb_m')
    kg = _req_float(spec.kg_m, 'kg_m')
    i_wp = _req_float(spec.waterplane_inertia_m4, 'waterplane_inertia_m4', min_val=0.0)
    rho = _req_float(spec.seawater_density_kg_m3, 'seawater_density_kg_m3', min_val=900.0)

    f_b = rho * _G * vol
    w = mass * _G
    f_net = f_b - w
    bm = i_wp / vol
    gm = kb + bm - kg
    rm_deg = w * gm * math.sin(math.radians(1.0))

    return BuoyancyStabilityResult(
        float(f_b), float(w), float(f_net), bool(f_net >= 0.0),
        float(bm), float(gm), bool(gm > 0.0), float(rm_deg),
    )


def analyze_pressure_hull_implosion(spec: PressureHullSpec) -> PressureHullResult:
    """Compute deep-sea spherical/cylindrical pressure-hull implosion & crush depth."""
    if spec.geometry not in ('sphere', 'cylinder'):
        raise ValueError(f"geometry must be 'sphere' or 'cylinder', got {spec.geometry!r}.")
    if spec.material not in SUBSEA_HULL_MATERIALS:
        raise ValueError(f'material must be one of {sorted(SUBSEA_HULL_MATERIALS)}, got {spec.material!r}.')

    d_o_mm = _req_len_mm(spec.outer_diameter, 'outer_diameter')
    t_mm = _req_len_mm(spec.wall_thickness, 'wall_thickness')
    if 2.0 * t_mm >= d_o_mm:
        raise ValueError('wall_thickness must be < outer_diameter / 2.')
    depth_m = _req_float(spec.operating_depth_m, 'operating_depth_m', min_val=0.0, strict_min=True)
    kd = _req_float(spec.knockdown_factor, 'knockdown_factor', min_val=0.1)
    rho_sw = _req_float(spec.seawater_density_kg_m3, 'seawater_density_kg_m3', min_val=900.0)
    min_sf = _req_float(spec.min_safety_factor, 'min_safety_factor', min_val=1.0)

    mat = SUBSEA_HULL_MATERIALS[spec.material]
    e_mpa, nu, sy, rho_m = mat['e_mpa'], mat['nu'], mat['sy_mpa'], mat['rho_kg_m3']
    one_m_nu2 = 1.0 - nu * nu
    r_mean = 0.5 * (d_o_mm - t_mm)
    r_out_m = 0.5 * d_o_mm * 1e-3
    r_in_m = r_out_m - t_mm * 1e-3

    p_op_mpa = (rho_sw * _G * depth_m + _P_ATM_PA) * 1e-6

    if spec.geometry == 'sphere':
        p_el = (2.0 * e_mpa / math.sqrt(3.0 * one_m_nu2)) * ((t_mm / r_mean) ** 2)
        p_buck = kd * p_el
        p_yield = 2.0 * sy * (t_mm / r_mean)
        vol_ext = (4.0 / 3.0) * math.pi * (r_out_m ** 3)
        vol_int = (4.0 / 3.0) * math.pi * (r_in_m ** 3)
    else:
        if spec.hull_length is None:
            raise ValueError("hull_length is required for geometry='cylinder'.")
        l_mm = _req_len_mm(spec.hull_length, 'hull_length')
        p_long = (e_mpa / (4.0 * one_m_nu2)) * ((t_mm / r_mean) ** 3)
        t_over_d = t_mm / d_o_mm
        l_over_d = l_mm / d_o_mm
        denom = l_over_d - 0.45 * math.sqrt(t_over_d)
        if denom > 1e-4:
            p_wt = (2.42 * e_mpa * (t_over_d ** 2.5)) / ((one_m_nu2 ** 0.75) * denom)
            p_el = max(p_wt, p_long)
        else:
            p_el = p_long
        p_buck = kd * p_el
        p_yield = sy * (t_mm / r_mean)
        l_m = l_mm * 1e-3
        vol_ext = math.pi * r_out_m * r_out_m * l_m
        vol_int = math.pi * r_in_m * r_in_m * l_m

    if p_buck <= p_yield:
        p_col = p_buck
        mode = 'elastic_buckling'
    else:
        p_col = p_yield
        mode = 'material_yield'

    crush_depth = max(0.0, (p_col * 1e6 - _P_ATM_PA) / (rho_sw * _G))
    sf = p_col / p_op_mpa
    hull_mass = rho_m * (vol_ext - vol_int)
    disp_mass = rho_sw * vol_ext
    b_ratio = disp_mass / max(hull_mass, 1e-9)

    return PressureHullResult(
        spec.geometry, spec.material, d_o_mm, t_mm, float(depth_m), float(p_op_mpa),
        float(p_buck), float(p_yield), float(p_col), mode, float(crush_depth),
        float(sf), float(hull_mass), float(disp_mass), float(b_ratio), bool(sf >= min_sf),
    )


def analyze_subsea_drag(spec: SubseaDragSpec) -> SubseaDragResult:
    """Compute ITTC-57 skin-friction + Hoerner form drag & propulsion power."""
    l_mm = _req_len_mm(spec.hull_length, 'hull_length')
    d_mm = _req_len_mm(spec.hull_diameter, 'hull_diameter')
    v_ms = _req_float(spec.speed_m_s, 'speed_m_s', min_val=0.0, strict_min=True)
    eta = _req_float(spec.propulsive_efficiency, 'propulsive_efficiency', min_val=0.05)
    if eta > 1.0:
        raise ValueError(f'propulsive_efficiency must be <= 1.0, got {eta}.')
    rho_sw = _req_float(spec.seawater_density_kg_m3, 'seawater_density_kg_m3', min_val=900.0)
    nu_sw = _req_float(spec.kinematic_viscosity_m2_s, 'kinematic_viscosity_m2_s', min_val=0.0, strict_min=True)

    l_m, d_m = l_mm * 1e-3, d_mm * 1e-3
    s_wet = _req_float(spec.wetted_surface_area_m2, 'wetted_surface_area_m2', min_val=0.0, strict_min=True) if spec.wetted_surface_area_m2 is not None else 0.75 * math.pi * d_m * l_m
    re = max((v_ms * l_m) / nu_sw, 1e4)
    cf = 0.075 / ((math.log10(re) - 2.0) ** 2)
    d_over_l = d_m / l_m
    form = 1.0 + 1.5 * (d_over_l ** 1.5) + 7.0 * (d_over_l ** 3)
    ct = cf * form

    f_drag = 0.5 * rho_sw * v_ms * v_ms * s_wet * ct
    p_eff = f_drag * v_ms
    p_shaft = p_eff / eta

    return SubseaDragResult(
        float(re), float(cf), float(form), float(ct),
        float(s_wet), float(f_drag), float(p_eff), float(p_shaft),
    )
