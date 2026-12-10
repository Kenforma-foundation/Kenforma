"""CAM v15: Grinding Wheel Specific-Energy, Thermal Burn Limit & Dressing Planner.

Pure-Python + NumPy abrasive-grinding process engine covering:
- Workpiece presets (52100 bearing steel, M2 tool steel, Inconel 718, Ti-6Al-4V,
  gray cast iron) & wheel presets (Al2O3, SG ceramic, vitrified CBN, diamond).
- Malkin specific grinding energy, equivalent chip thickness ``h_eq``, contact
  length ``l_c``, tangential/normal forces & spindle power.
- Malkin / Jaeger moving-heat-source peak workpiece surface temperature vs
  metallurgical temper-burn threshold.
- G-ratio wheel wear & single-point diamond dresser overlap ratio ``U_d``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

COOLANT_PARTITION_FACTOR: dict[str, float] = {
    'dry': 1.00,
    'flood_emulsion': 0.72,
    'high_pressure_oil': 0.58,
    'cryogenic_mql': 0.50,
}


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


@dataclass(frozen=True)
class GrindingMaterialPreset:
    """Workpiece thermal & Malkin specific-energy parameters."""

    name: str
    burn_threshold_c: float
    thermal_k_w_m_k: float
    volumetric_heat_cap_j_m3_k: float
    chip_energy_j_mm3: float
    size_effect_coeff: float


@dataclass(frozen=True)
class GrindingWheelPreset:
    """Abrasive wheel heat-partition & wear G-ratio preset."""

    name: str
    workpiece_heat_partition: float
    g_ratio: float
    force_ratio_fn_over_ft: float


GRINDING_MATERIALS: dict[str, GrindingMaterialPreset] = {
    'bearing_steel_52100': GrindingMaterialPreset('bearing_steel_52100', 480.0, 46.6, 3.60e6, 13.8, 4.5),
    'tool_steel_m2': GrindingMaterialPreset('tool_steel_m2', 550.0, 24.0, 3.75e6, 15.5, 5.2),
    'inconel_718': GrindingMaterialPreset('inconel_718', 650.0, 11.4, 3.56e6, 22.0, 7.0),
    'ti_6al_4v': GrindingMaterialPreset('ti_6al_4v', 500.0, 6.7, 2.33e6, 18.0, 6.0),
    'cast_iron_gray': GrindingMaterialPreset('cast_iron_gray', 600.0, 50.0, 3.30e6, 10.5, 3.2),
}

GRINDING_WHEELS: dict[str, GrindingWheelPreset] = {
    'alumina_a60': GrindingWheelPreset('alumina_a60', 0.75, 35.0, 2.2),
    'sg_ceramic': GrindingWheelPreset('sg_ceramic', 0.65, 80.0, 2.0),
    'cbn_vitrified': GrindingWheelPreset('cbn_vitrified', 0.25, 1500.0, 1.8),
    'diamond_resin': GrindingWheelPreset('diamond_resin', 0.22, 1200.0, 1.9),
}


def get_grinding_material(name: str) -> GrindingMaterialPreset:
    if name not in GRINDING_MATERIALS:
        raise KeyError(f'Unknown material {name!r}; expected one of {sorted(GRINDING_MATERIALS)}.')
    return GRINDING_MATERIALS[name]


def get_grinding_wheel(name: str) -> GrindingWheelPreset:
    if name not in GRINDING_WHEELS:
        raise KeyError(f'Unknown wheel {name!r}; expected one of {sorted(GRINDING_WHEELS)}.')
    return GRINDING_WHEELS[name]


@dataclass(frozen=True)
class GrindingThermalSpec:
    """Grinding pass kinematics, wheel/workpiece selection & dressing spec."""

    material: str
    wheel: str
    wheel_diameter_mm: float
    wheel_speed_m_s: float
    work_speed_m_min: float
    depth_of_cut_mm: float
    grinding_width_mm: float
    mode: str = 'surface'
    workpiece_diameter_mm: float | None = None
    coolant: str = 'flood_emulsion'
    ambient_temp_c: float = 22.0
    pass_length_mm: float = 150.0
    dresser_tip_radius_mm: float = 0.5
    dressing_depth_mm: float = 0.025
    dressing_feed_mm_min: float = 180.0


@dataclass(frozen=True)
class GrindingThermalResult:
    """Malkin specific-energy, peak burn temperature, G-ratio wear & dressing result."""

    material_name: str
    wheel_name: str
    mode: str
    equiv_diameter_mm: float
    contact_length_mm: float
    specific_mrr_mm2_s: float
    equiv_chip_thickness_um: float
    specific_energy_j_mm3: float
    grinding_power_kw: float
    tangential_force_n: float
    normal_force_n: float
    net_heat_partition: float
    heat_flux_w_mm2: float
    peak_temp_rise_c: float
    peak_surface_temp_c: float
    burn_threshold_c: float
    burn_margin_c: float
    thermal_burn_risk: bool
    wheel_radial_wear_um_per_pass: float
    dresser_active_width_mm: float
    dressing_lead_mm_rev: float
    dresser_overlap_ratio_ud: float
    dressing_regime: str
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_name': self.material_name, 'wheel_name': self.wheel_name, 'mode': self.mode,
            'equiv_diameter_mm': round(self.equiv_diameter_mm, 3),
            'contact_length_mm': round(self.contact_length_mm, 4),
            'specific_mrr_mm2_s': round(self.specific_mrr_mm2_s, 4),
            'equiv_chip_thickness_um': round(self.equiv_chip_thickness_um, 4),
            'specific_energy_j_mm3': round(self.specific_energy_j_mm3, 3),
            'grinding_power_kw': round(self.grinding_power_kw, 4),
            'tangential_force_n': round(self.tangential_force_n, 2),
            'normal_force_n': round(self.normal_force_n, 2),
            'net_heat_partition': round(self.net_heat_partition, 4),
            'heat_flux_w_mm2': round(self.heat_flux_w_mm2, 3),
            'peak_temp_rise_c': round(self.peak_temp_rise_c, 2),
            'peak_surface_temp_c': round(self.peak_surface_temp_c, 2),
            'burn_threshold_c': self.burn_threshold_c, 'burn_margin_c': round(self.burn_margin_c, 2),
            'thermal_burn_risk': self.thermal_burn_risk,
            'wheel_radial_wear_um_per_pass': round(self.wheel_radial_wear_um_per_pass, 4),
            'dresser_active_width_mm': round(self.dresser_active_width_mm, 4),
            'dressing_lead_mm_rev': round(self.dressing_lead_mm_rev, 4),
            'dresser_overlap_ratio_ud': round(self.dresser_overlap_ratio_ud, 3),
            'dressing_regime': self.dressing_regime, 'warnings': list(self.warnings),
        }


def analyze_grinding_thermal(spec: GrindingThermalSpec) -> GrindingThermalResult:
    """Evaluate Malkin specific energy, Jaeger/Malkin burn temp, wear & dressing U_d."""
    mat = get_grinding_material(spec.material)
    wheel = get_grinding_wheel(spec.wheel)
    ds = _pos(spec.wheel_diameter_mm, 'wheel_diameter_mm')
    vs_m_s = _pos(spec.wheel_speed_m_s, 'wheel_speed_m_s')
    vw_m_min = _pos(spec.work_speed_m_min, 'work_speed_m_min')
    ae = _pos(spec.depth_of_cut_mm, 'depth_of_cut_mm')
    bw = _pos(spec.grinding_width_mm, 'grinding_width_mm')
    pass_len = _pos(spec.pass_length_mm, 'pass_length_mm')
    r_d = _pos(spec.dresser_tip_radius_mm, 'dresser_tip_radius_mm')
    a_d = _pos(spec.dressing_depth_mm, 'dressing_depth_mm')
    if a_d >= r_d:
        raise ValueError(f'dressing_depth_mm ({a_d}) must be < dresser_tip_radius_mm ({r_d}).')
    v_d = _pos(spec.dressing_feed_mm_min, 'dressing_feed_mm_min')
    if spec.coolant not in COOLANT_PARTITION_FACTOR:
        raise ValueError(f'coolant must be one of {sorted(COOLANT_PARTITION_FACTOR)}, got {spec.coolant!r}.')

    if spec.mode == 'surface':
        de = ds
    elif spec.mode in ('cylindrical_external', 'cylindrical_internal'):
        dw = _pos(spec.workpiece_diameter_mm, 'workpiece_diameter_mm')
        if spec.mode == 'cylindrical_external':
            de = (ds * dw) / (dw + ds)
        else:
            if dw <= ds:
                raise ValueError('For cylindrical_internal grinding, workpiece_diameter_mm must exceed wheel_diameter_mm.')
            de = (ds * dw) / (dw - ds)
    else:
        raise ValueError(f'mode must be surface, cylindrical_external, or cylindrical_internal, got {spec.mode!r}.')

    vs_mm_s = vs_m_s * 1000.0
    vw_mm_s = vw_m_min * 1000.0 / 60.0
    lc_mm = math.sqrt(ae * de)
    q_prime = ae * vw_mm_s  # mm^2 / s
    h_eq_mm = q_prime / vs_mm_s
    h_eq_um = h_eq_mm * 1000.0

    # Malkin specific energy: chip formation + size-effect sliding/plowing
    u_j_mm3 = mat.chip_energy_j_mm3 + mat.size_effect_coeff / (max(h_eq_um, 1e-3) ** 0.45)
    power_w = u_j_mm3 * q_prime * bw
    power_kw = power_w * 1e-3
    ft_n = power_w / vs_m_s
    fn_n = ft_n * wheel.force_ratio_fn_over_ft

    # Jaeger/Malkin triangular moving heat-source peak temperature rise
    eps_net = float(np.clip(wheel.workpiece_heat_partition * COOLANT_PARTITION_FACTOR[spec.coolant], 0.05, 0.95))
    q_w_mm2 = (eps_net * power_w) / (bw * lc_mm)
    q_w_m2 = q_w_mm2 * 1.0e6
    beta_w = math.sqrt(mat.thermal_k_w_m_k * mat.volumetric_heat_cap_j_m3_k)
    dt_max = 1.13 * q_w_m2 * math.sqrt((lc_mm * 1e-3) / (vw_mm_s * 1e-3)) / beta_w
    t_peak = float(spec.ambient_temp_c) + dt_max
    burn_margin = mat.burn_threshold_c - t_peak
    burn_risk = t_peak >= mat.burn_threshold_c

    # G-ratio radial wheel wear per pass
    vol_removed_mm3 = ae * bw * pass_len
    vol_wheel_wear_mm3 = vol_removed_mm3 / wheel.g_ratio
    radial_wear_um = (vol_wheel_wear_mm3 / (math.pi * ds * bw)) * 1000.0

    # Single-point diamond dresser overlap ratio U_d = b_d / s_d
    b_d = 2.0 * math.sqrt(2.0 * r_d * a_d - a_d * a_d)
    wheel_rpm = (vs_m_s * 60_000.0) / (math.pi * ds)
    s_d = v_d / wheel_rpm
    u_d = b_d / s_d
    if u_d < 1.5:
        d_regime = 'coarse_chatter_risk'
    elif u_d <= 4.0:
        d_regime = 'roughing'
    elif u_d <= 10.0:
        d_regime = 'finishing'
    else:
        d_regime = 'glazing_risk'

    warnings: list[str] = []
    if burn_risk:
        warnings.append(f'Thermal burn risk: peak {t_peak:.1f} C >= threshold {mat.burn_threshold_c:.1f} C.')
    if d_regime in ('coarse_chatter_risk', 'glazing_risk'):
        warnings.append(f'Dresser overlap U_d={u_d:.2f} in {d_regime}; target U_d in [2, 8].')

    return GrindingThermalResult(
        material_name=mat.name, wheel_name=wheel.name, mode=spec.mode,
        equiv_diameter_mm=de, contact_length_mm=lc_mm, specific_mrr_mm2_s=q_prime,
        equiv_chip_thickness_um=h_eq_um, specific_energy_j_mm3=u_j_mm3,
        grinding_power_kw=power_kw, tangential_force_n=ft_n, normal_force_n=fn_n,
        net_heat_partition=eps_net, heat_flux_w_mm2=q_w_mm2, peak_temp_rise_c=dt_max,
        peak_surface_temp_c=t_peak, burn_threshold_c=mat.burn_threshold_c,
        burn_margin_c=burn_margin, thermal_burn_risk=burn_risk,
        wheel_radial_wear_um_per_pass=radial_wear_um, dresser_active_width_mm=b_d,
        dressing_lead_mm_rev=s_d, dresser_overlap_ratio_ud=u_d,
        dressing_regime=d_regime, warnings=tuple(warnings),
    )


__all__ = [
    'COOLANT_PARTITION_FACTOR', 'GRINDING_MATERIALS', 'GRINDING_WHEELS',
    'GrindingMaterialPreset', 'GrindingThermalResult', 'GrindingThermalSpec',
    'GrindingWheelPreset', 'analyze_grinding_thermal',
    'get_grinding_material', 'get_grinding_wheel',
]
