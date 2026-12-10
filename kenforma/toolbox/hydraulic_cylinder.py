"""NFPA / ISO 6020 Hydraulic Cylinder Sizing, Rod Buckling & Tie-Rod Preload.

Pure-Python + NumPy mechanical toolbox engine covering:
- Barrel thick-wall Lamé hoop/von-Mises stress & burst safety margin.
- Piston-rod Euler & Rankine-Gordon buckling with NFPA stop-tube recommendation.
- 4-tie-rod preload, tensile stress margin & elastic operating stretch.
- PTFE / nitrile / polyurethane / Viton seal breakaway & running friction.
- Extend/retract velocity, cycle time, net force & hydraulic power sizing.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

MOUNTING_K_FACTORS: dict[str, float] = {
    'fixed_free': 2.0,
    'pinned_pinned': 1.0,
    'trunnion_pinned': 1.0,
    'fixed_pinned': 0.7,
    'fixed_guided': 0.5,
}


@dataclass(frozen=True)
class SealMaterialSpec:
    """Hydraulic piston/rod seal friction parameters."""

    name: str
    mu_breakaway: float
    mu_dynamic: float
    lip_width_mm: float
    squeeze_pressure_mpa: float


SEAL_PRESETS: dict[str, SealMaterialSpec] = {
    'ptfe_bronze': SealMaterialSpec('ptfe_bronze', mu_breakaway=0.06, mu_dynamic=0.04, lip_width_mm=8.0, squeeze_pressure_mpa=0.45),
    'nitrile_nbr': SealMaterialSpec('nitrile_nbr', mu_breakaway=0.22, mu_dynamic=0.14, lip_width_mm=10.0, squeeze_pressure_mpa=0.75),
    'polyurethane': SealMaterialSpec('polyurethane', mu_breakaway=0.18, mu_dynamic=0.11, lip_width_mm=9.0, squeeze_pressure_mpa=0.65),
    'viton_fkm': SealMaterialSpec('viton_fkm', mu_breakaway=0.25, mu_dynamic=0.16, lip_width_mm=10.0, squeeze_pressure_mpa=0.80),
}


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class HydraulicCylinderSpec:
    """NFPA / ISO 6020 hydraulic tie-rod cylinder specification."""

    bore_mm: float
    rod_diameter_mm: float
    wall_thickness_mm: float
    stroke_mm: float
    operating_pressure_mpa: float
    flow_rate_lpm: float = 40.0
    mounting: str = 'pinned_pinned'
    rod_extension_dead_mm: float = 120.0
    barrel_yield_mpa: float = 355.0
    barrel_uts_mpa: float = 520.0
    rod_yield_mpa: float = 550.0
    rod_modulus_mpa: float = 205_000.0
    n_tie_rods: int = 4
    tie_rod_diameter_mm: float = 16.0
    tie_rod_yield_mpa: float = 640.0
    tie_rod_modulus_mpa: float = 205_000.0
    tie_rod_preload_factor: float = 1.25
    seal_material: str = 'ptfe_bronze'


@dataclass(frozen=True)
class HydraulicCylinderResult:
    """Comprehensive NFPA/ISO 6020 hydraulic cylinder sizing summary."""

    bore_area_mm2: float
    rod_area_mm2: float
    annulus_area_mm2: float
    gross_extend_force_kn: float
    gross_retract_force_kn: float
    seal_breakaway_friction_kn: float
    seal_dynamic_friction_kn: float
    net_extend_force_kn: float
    net_retract_force_kn: float
    mechanical_efficiency: float
    barrel_hoop_stress_mpa: float
    barrel_von_mises_mpa: float
    barrel_yield_sf: float
    barrel_burst_pressure_mpa: float
    barrel_burst_sf: float
    effective_buckling_length_mm: float
    rod_slenderness_ratio: float
    euler_critical_load_kn: float
    rankine_critical_load_kn: float
    governing_buckling_load_kn: float
    rod_buckling_sf: float
    stop_tube_recommended_mm: float
    tie_rod_operating_load_kn: float
    tie_rod_preload_kn: float
    tie_rod_stress_mpa: float
    tie_rod_yield_sf: float
    tie_rod_stretch_mm: float
    extend_velocity_mm_s: float
    retract_velocity_mm_s: float
    extend_time_s: float
    retract_time_s: float
    hydraulic_power_kw: float
    governing_mode: str
    governing_safety_factor: float
    passes_nfpa: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'bore_area_mm2': round(self.bore_area_mm2, 2), 'rod_area_mm2': round(self.rod_area_mm2, 2),
            'annulus_area_mm2': round(self.annulus_area_mm2, 2),
            'gross_extend_force_kn': round(self.gross_extend_force_kn, 3),
            'gross_retract_force_kn': round(self.gross_retract_force_kn, 3),
            'seal_breakaway_friction_kn': round(self.seal_breakaway_friction_kn, 4),
            'seal_dynamic_friction_kn': round(self.seal_dynamic_friction_kn, 4),
            'net_extend_force_kn': round(self.net_extend_force_kn, 3),
            'net_retract_force_kn': round(self.net_retract_force_kn, 3),
            'mechanical_efficiency': round(self.mechanical_efficiency, 4),
            'barrel_hoop_stress_mpa': round(self.barrel_hoop_stress_mpa, 2),
            'barrel_von_mises_mpa': round(self.barrel_von_mises_mpa, 2),
            'barrel_yield_sf': round(self.barrel_yield_sf, 3),
            'barrel_burst_pressure_mpa': round(self.barrel_burst_pressure_mpa, 2),
            'barrel_burst_sf': round(self.barrel_burst_sf, 3),
            'effective_buckling_length_mm': round(self.effective_buckling_length_mm, 2),
            'rod_slenderness_ratio': round(self.rod_slenderness_ratio, 2),
            'euler_critical_load_kn': round(self.euler_critical_load_kn, 3),
            'rankine_critical_load_kn': round(self.rankine_critical_load_kn, 3),
            'governing_buckling_load_kn': round(self.governing_buckling_load_kn, 3),
            'rod_buckling_sf': round(self.rod_buckling_sf, 3),
            'stop_tube_recommended_mm': round(self.stop_tube_recommended_mm, 1),
            'tie_rod_operating_load_kn': round(self.tie_rod_operating_load_kn, 3),
            'tie_rod_preload_kn': round(self.tie_rod_preload_kn, 3),
            'tie_rod_stress_mpa': round(self.tie_rod_stress_mpa, 2),
            'tie_rod_yield_sf': round(self.tie_rod_yield_sf, 3),
            'tie_rod_stretch_mm': round(self.tie_rod_stretch_mm, 4),
            'extend_velocity_mm_s': round(self.extend_velocity_mm_s, 3),
            'retract_velocity_mm_s': round(self.retract_velocity_mm_s, 3),
            'extend_time_s': round(self.extend_time_s, 3),
            'retract_time_s': round(self.retract_time_s, 3),
            'hydraulic_power_kw': round(self.hydraulic_power_kw, 3),
            'governing_mode': self.governing_mode,
            'governing_safety_factor': round(self.governing_safety_factor, 3),
            'passes_nfpa': self.passes_nfpa,
        }


def analyze_hydraulic_cylinder(
    spec: HydraulicCylinderSpec,
    *,
    min_yield_sf: float = 1.5,
    min_buckling_sf: float = 3.0,
    min_burst_sf: float = 4.0,
) -> HydraulicCylinderResult:
    """Run NFPA/ISO 6020 barrel, rod buckling, tie-rod, seal & flow sizing."""
    bore = _pos(spec.bore_mm, 'bore_mm')
    rod = _pos(spec.rod_diameter_mm, 'rod_diameter_mm')
    if rod >= bore:
        raise ValueError(f'rod_diameter_mm ({rod}) must be < bore_mm ({bore}).')
    wall = _pos(spec.wall_thickness_mm, 'wall_thickness_mm')
    stroke = _pos(spec.stroke_mm, 'stroke_mm')
    p_mpa = _pos(spec.operating_pressure_mpa, 'operating_pressure_mpa')
    q_lpm = _pos(spec.flow_rate_lpm, 'flow_rate_lpm')
    dead = _pos(spec.rod_extension_dead_mm, 'rod_extension_dead_mm', allow_zero=True)
    fy_bar = _pos(spec.barrel_yield_mpa, 'barrel_yield_mpa')
    fu_bar = _pos(spec.barrel_uts_mpa, 'barrel_uts_mpa')
    if fu_bar < fy_bar:
        raise ValueError(f'barrel_uts_mpa ({fu_bar}) must be >= barrel_yield_mpa ({fy_bar}).')
    fy_rod = _pos(spec.rod_yield_mpa, 'rod_yield_mpa')
    e_rod = _pos(spec.rod_modulus_mpa, 'rod_modulus_mpa')
    n_tie = _pos_int(spec.n_tie_rods, 'n_tie_rods', minimum=2)
    d_tie = _pos(spec.tie_rod_diameter_mm, 'tie_rod_diameter_mm')
    fy_tie = _pos(spec.tie_rod_yield_mpa, 'tie_rod_yield_mpa')
    e_tie = _pos(spec.tie_rod_modulus_mpa, 'tie_rod_modulus_mpa')
    k_pre = _pos(spec.tie_rod_preload_factor, 'tie_rod_preload_factor')
    if k_pre < 1.0:
        raise ValueError(f'tie_rod_preload_factor must be >= 1.0, got {k_pre}.')
    if spec.mounting not in MOUNTING_K_FACTORS:
        raise ValueError(f'Unknown mounting {spec.mounting!r}; expected one of {sorted(MOUNTING_K_FACTORS)}.')
    if spec.seal_material not in SEAL_PRESETS:
        raise ValueError(f'Unknown seal_material {spec.seal_material!r}; expected one of {sorted(SEAL_PRESETS)}.')
    _pos(min_yield_sf, 'min_yield_sf')
    _pos(min_buckling_sf, 'min_buckling_sf')
    _pos(min_burst_sf, 'min_burst_sf')

    # Areas & gross hydraulic forces
    a_bore = 0.25 * math.pi * (bore ** 2)
    a_rod = 0.25 * math.pi * (rod ** 2)
    a_ann = a_bore - a_rod
    f_ext_gross_kn = p_mpa * a_bore * 1e-3
    f_ret_gross_kn = p_mpa * a_ann * 1e-3

    # Seal breakaway & dynamic friction (piston + rod gland seals)
    seal = SEAL_PRESETS[spec.seal_material]
    contact_area = math.pi * (bore + rod) * seal.lip_width_mm
    eff_contact_p = p_mpa + seal.squeeze_pressure_mpa
    f_break_kn = seal.mu_breakaway * eff_contact_p * contact_area * 1e-3
    f_dyn_kn = seal.mu_dynamic * eff_contact_p * contact_area * 1e-3
    f_ext_net_kn = max(f_ext_gross_kn - f_dyn_kn, 0.0)
    f_ret_net_kn = max(f_ret_gross_kn - f_dyn_kn, 0.0)
    eta_mech = f_ext_net_kn / f_ext_gross_kn

    # Barrel thick-wall Lamé hoop stress & burst pressure (tie-rod barrel: sigma_z ~ 0)
    ri = 0.5 * bore
    ro = ri + wall
    k_lame = (ro ** 2 + ri ** 2) / (ro ** 2 - ri ** 2)
    sigma_theta = p_mpa * k_lame
    sigma_r = -p_mpa
    sigma_vm = math.sqrt(sigma_theta ** 2 - sigma_theta * sigma_r + sigma_r ** 2)
    barrel_yield_sf = fy_bar / sigma_vm
    p_burst = fu_bar / k_lame
    barrel_burst_sf = p_burst / p_mpa

    # Piston-rod Euler & Rankine-Gordon buckling + NFPA stop-tube rule
    k_mount = MOUNTING_K_FACTORS[spec.mounting]
    l_eff = k_mount * (stroke + dead)
    i_rod = (math.pi / 64.0) * (rod ** 4)
    slenderness = l_eff / (0.25 * rod)
    p_euler_n = (math.pi ** 2) * e_rod * i_rod / (l_eff ** 2)
    p_yield_n = fy_rod * a_rod
    p_rankine_n = p_yield_n / (1.0 + p_yield_n / p_euler_n)
    p_crit_kn = min(p_euler_n, p_rankine_n) * 1e-3
    buckling_sf = p_crit_kn / f_ext_gross_kn
    # NFPA T3.6.7 stop-tube recommendation when effective length > 1016 mm (40 in)
    stop_tube_mm = 0.0 if l_eff <= 1016.0 else float(math.ceil((l_eff - 1016.0) / 254.0) * 25.0)

    # Tie-rod preload, tensile stress & elastic stretch
    f_tie_op_kn = f_ext_gross_kn / n_tie
    f_tie_pre_kn = k_pre * f_tie_op_kn
    a_tie_gross = 0.25 * math.pi * (d_tie ** 2)
    a_tie_stress = 0.78 * a_tie_gross
    sigma_tie = (f_tie_pre_kn * 1e3) / a_tie_stress
    tie_yield_sf = fy_tie / sigma_tie
    tie_len = stroke + 2.0 * wall + 60.0
    tie_stretch_mm = (f_tie_pre_kn * 1e3 * tie_len) / (e_tie * a_tie_gross)

    # Flow, velocity, cycle time & hydraulic power
    q_mm3_s = q_lpm * 1.0e6 / 60.0
    v_ext = q_mm3_s / a_bore
    v_ret = q_mm3_s / a_ann
    t_ext = stroke / v_ext
    t_ret = stroke / v_ret
    p_hyd_kw = (p_mpa * q_lpm) / 60.0

    # Normalized margin checks against NFPA targets
    margins = np.array([
        barrel_yield_sf / min_yield_sf,
        barrel_burst_sf / min_burst_sf,
        buckling_sf / min_buckling_sf,
        tie_yield_sf / min_yield_sf,
    ], dtype=float)
    mode_names = ('barrel_yield', 'barrel_burst', 'rod_buckling', 'tie_rod_yield')
    sfs = (barrel_yield_sf, barrel_burst_sf, buckling_sf, tie_yield_sf)
    worst_idx = int(np.argmin(margins))

    return HydraulicCylinderResult(
        bore_area_mm2=a_bore, rod_area_mm2=a_rod, annulus_area_mm2=a_ann,
        gross_extend_force_kn=f_ext_gross_kn, gross_retract_force_kn=f_ret_gross_kn,
        seal_breakaway_friction_kn=f_break_kn, seal_dynamic_friction_kn=f_dyn_kn,
        net_extend_force_kn=f_ext_net_kn, net_retract_force_kn=f_ret_net_kn,
        mechanical_efficiency=eta_mech, barrel_hoop_stress_mpa=sigma_theta,
        barrel_von_mises_mpa=sigma_vm, barrel_yield_sf=barrel_yield_sf,
        barrel_burst_pressure_mpa=p_burst, barrel_burst_sf=barrel_burst_sf,
        effective_buckling_length_mm=l_eff, rod_slenderness_ratio=slenderness,
        euler_critical_load_kn=p_euler_n * 1e-3, rankine_critical_load_kn=p_rankine_n * 1e-3,
        governing_buckling_load_kn=p_crit_kn, rod_buckling_sf=buckling_sf,
        stop_tube_recommended_mm=stop_tube_mm, tie_rod_operating_load_kn=f_tie_op_kn,
        tie_rod_preload_kn=f_tie_pre_kn, tie_rod_stress_mpa=sigma_tie,
        tie_rod_yield_sf=tie_yield_sf, tie_rod_stretch_mm=tie_stretch_mm,
        extend_velocity_mm_s=v_ext, retract_velocity_mm_s=v_ret,
        extend_time_s=t_ext, retract_time_s=t_ret, hydraulic_power_kw=p_hyd_kw,
        governing_mode=mode_names[worst_idx], governing_safety_factor=sfs[worst_idx],
        passes_nfpa=bool(np.all(margins >= 1.0)),
    )


HYDRAULIC_CYLINDER_PRESETS: dict[str, HydraulicCylinderSpec] = {
    'nfpa_2h_100mm_heavy': HydraulicCylinderSpec(
        bore_mm=100.0, rod_diameter_mm=56.0, wall_thickness_mm=12.0, stroke_mm=500.0,
        operating_pressure_mpa=21.0, flow_rate_lpm=60.0, mounting='pinned_pinned',
        tie_rod_diameter_mm=18.0, seal_material='ptfe_bronze',
    ),
    'iso_6020_63mm_medium': HydraulicCylinderSpec(
        bore_mm=63.0, rod_diameter_mm=36.0, wall_thickness_mm=8.0, stroke_mm=300.0,
        operating_pressure_mpa=16.0, flow_rate_lpm=25.0, mounting='fixed_pinned',
        tie_rod_diameter_mm=12.0, seal_material='nitrile_nbr',
    ),
}


def get_hydraulic_cylinder_preset(name: str) -> HydraulicCylinderSpec:
    """Return a named NFPA/ISO 6020 hydraulic cylinder preset."""
    if name not in HYDRAULIC_CYLINDER_PRESETS:
        raise KeyError(f'Unknown preset {name!r}; expected one of {sorted(HYDRAULIC_CYLINDER_PRESETS)}.')
    return HYDRAULIC_CYLINDER_PRESETS[name]


__all__ = [
    'HYDRAULIC_CYLINDER_PRESETS', 'HydraulicCylinderResult', 'HydraulicCylinderSpec',
    'MOUNTING_K_FACTORS', 'SEAL_PRESETS', 'SealMaterialSpec',
    'analyze_hydraulic_cylinder', 'get_hydraulic_cylinder_preset',
]
