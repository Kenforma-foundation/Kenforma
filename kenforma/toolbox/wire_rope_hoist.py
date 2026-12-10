"""ASME B30 Wire-Rope Hoist, Sheave Fleet-Angle & Crane Drum Sizing Engine.

Pure-Python + NumPy mechanical hoisting engine covering:
- 6x19 / 6x37 / 8x19 IWRC & FC wire-rope breaking strength presets.
- Multi-part reeving mechanical efficiency & fast-line tension.
- ``D/d`` bending-over-sheave equivalent stress, Drucker-Tachau fatigue SF &
  combined static+bending safety factor.
- Drum fleet-angle check (``<= 1.5 deg`` smooth / ``<= 2.0 deg`` grooved).
- Multi-layer helical drum rope capacity (with 3 ASME B30 dead wraps), drum
  torque & hoist motor power.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

SHEAVE_EFFICIENCY: dict[str, float] = {
    'roller': 0.98,
    'bronze_bushing': 0.955,
}
FLEET_ANGLE_LIMIT_DEG: dict[str, float] = {
    'smooth': 1.5,
    'grooved': 2.0,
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
class WireRopeConstruction:
    """Wire-rope construction geometry, strength & bending fatigue parameters."""

    name: str
    metallic_area_coeff: float
    outer_wire_ratio: float
    breaking_strength_kn_per_mm2: float
    wire_uts_mpa: float
    rope_modulus_mpa: float
    min_d_over_d: float
    fatigue_pressure_ratio: float


WIRE_ROPE_CONSTRUCTIONS: dict[str, WireRopeConstruction] = {
    '6x19_iwrc_eips': WireRopeConstruction('6x19_iwrc_eips', 0.40, 1.0 / 15.0, 0.625, 1960.0, 83_000.0, 24.0, 0.0018),
    '6x37_iwrc_eips': WireRopeConstruction('6x37_iwrc_eips', 0.40, 1.0 / 22.0, 0.610, 1960.0, 83_000.0, 18.0, 0.0018),
    '6x19_fc_ips': WireRopeConstruction('6x19_fc_ips', 0.36, 1.0 / 15.0, 0.510, 1770.0, 70_000.0, 24.0, 0.0016),
    '8x19_iwrc_eeips': WireRopeConstruction('8x19_iwrc_eeips', 0.41, 1.0 / 19.0, 0.680, 2160.0, 83_000.0, 20.0, 0.0019),
}


def get_wire_rope_construction(name: str) -> WireRopeConstruction:
    """Return a named wire-rope construction preset."""
    if name not in WIRE_ROPE_CONSTRUCTIONS:
        raise KeyError(f'Unknown construction {name!r}; expected one of {sorted(WIRE_ROPE_CONSTRUCTIONS)}.')
    return WIRE_ROPE_CONSTRUCTIONS[name]


@dataclass(frozen=True)
class WireRopeHoistSpec:
    """ASME B30 wire-rope hoist, reeving, sheave & drum specification."""

    construction: str
    rope_diameter_mm: float
    hook_load_kn: float
    n_parts_line: int = 4
    sheave_pitch_diameter_mm: float = 400.0
    drum_root_diameter_mm: float = 400.0
    drum_width_mm: float = 350.0
    lead_distance_mm: float = 5500.0
    drum_type: str = 'grooved'
    n_drum_layers: int = 2
    lift_height_m: float = 12.0
    hook_speed_m_min: float = 6.0
    sheave_bearing: str = 'roller'
    n_lead_sheaves: int = 1
    min_static_sf: float = 5.0
    gearbox_efficiency: float = 0.90


@dataclass(frozen=True)
class WireRopeHoistResult:
    """ASME B30 hoist line pull, bending/fatigue SFs, fleet angle & drum capacity."""

    construction_name: str
    rope_diameter_mm: float
    metallic_area_mm2: float
    min_breaking_strength_kn: float
    reeving_efficiency: float
    fast_line_tension_kn: float
    d_over_d_ratio: float
    d_over_d_ok: bool
    direct_tensile_stress_mpa: float
    bending_equiv_stress_mpa: float
    bending_equiv_load_kn: float
    static_safety_factor: float
    combined_safety_factor: float
    fatigue_safety_factor: float
    fleet_angle_deg: float
    fleet_angle_limit_deg: float
    fleet_angle_ok: bool
    wraps_per_layer: int
    usable_rope_capacity_m: float
    required_rope_length_m: float
    drum_capacity_ok: bool
    drum_torque_nm: float
    line_speed_m_min: float
    motor_power_kw: float
    passes_asme_b30: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'construction_name': self.construction_name, 'rope_diameter_mm': self.rope_diameter_mm,
            'metallic_area_mm2': round(self.metallic_area_mm2, 3),
            'min_breaking_strength_kn': round(self.min_breaking_strength_kn, 3),
            'reeving_efficiency': round(self.reeving_efficiency, 4),
            'fast_line_tension_kn': round(self.fast_line_tension_kn, 3),
            'd_over_d_ratio': round(self.d_over_d_ratio, 2), 'd_over_d_ok': self.d_over_d_ok,
            'direct_tensile_stress_mpa': round(self.direct_tensile_stress_mpa, 2),
            'bending_equiv_stress_mpa': round(self.bending_equiv_stress_mpa, 2),
            'bending_equiv_load_kn': round(self.bending_equiv_load_kn, 3),
            'static_safety_factor': round(self.static_safety_factor, 3),
            'combined_safety_factor': round(self.combined_safety_factor, 3),
            'fatigue_safety_factor': round(self.fatigue_safety_factor, 3),
            'fleet_angle_deg': round(self.fleet_angle_deg, 3),
            'fleet_angle_limit_deg': self.fleet_angle_limit_deg, 'fleet_angle_ok': self.fleet_angle_ok,
            'wraps_per_layer': self.wraps_per_layer,
            'usable_rope_capacity_m': round(self.usable_rope_capacity_m, 2),
            'required_rope_length_m': round(self.required_rope_length_m, 2),
            'drum_capacity_ok': self.drum_capacity_ok,
            'drum_torque_nm': round(self.drum_torque_nm, 2),
            'line_speed_m_min': round(self.line_speed_m_min, 3),
            'motor_power_kw': round(self.motor_power_kw, 3),
            'passes_asme_b30': self.passes_asme_b30, 'warnings': list(self.warnings),
        }


def analyze_wire_rope_hoist(spec: WireRopeHoistSpec) -> WireRopeHoistResult:
    """Evaluate ASME B30 wire-rope hoist strength, bending, fleet angle & drum capacity."""
    rope = get_wire_rope_construction(spec.construction)
    d_mm = _pos(spec.rope_diameter_mm, 'rope_diameter_mm')
    hook_kn = _pos(spec.hook_load_kn, 'hook_load_kn')
    n_parts = _pos_int(spec.n_parts_line, 'n_parts_line', minimum=1)
    d_sheave = _pos(spec.sheave_pitch_diameter_mm, 'sheave_pitch_diameter_mm')
    d_drum = _pos(spec.drum_root_diameter_mm, 'drum_root_diameter_mm')
    w_drum = _pos(spec.drum_width_mm, 'drum_width_mm')
    l_lead = _pos(spec.lead_distance_mm, 'lead_distance_mm')
    if spec.drum_type not in FLEET_ANGLE_LIMIT_DEG:
        raise ValueError(f'drum_type must be one of {sorted(FLEET_ANGLE_LIMIT_DEG)}, got {spec.drum_type!r}.')
    n_layers = _pos_int(spec.n_drum_layers, 'n_drum_layers', minimum=1)
    lift_m = _pos(spec.lift_height_m, 'lift_height_m')
    v_hook = _pos(spec.hook_speed_m_min, 'hook_speed_m_min')
    if spec.sheave_bearing not in SHEAVE_EFFICIENCY:
        raise ValueError(f'sheave_bearing must be one of {sorted(SHEAVE_EFFICIENCY)}, got {spec.sheave_bearing!r}.')
    n_lead = _pos_int(spec.n_lead_sheaves, 'n_lead_sheaves', minimum=0)
    min_sf = _pos(spec.min_static_sf, 'min_static_sf')
    eta_gbx = _pos(spec.gearbox_efficiency, 'gearbox_efficiency')
    if eta_gbx > 1.0:
        raise ValueError(f'gearbox_efficiency must be in (0, 1], got {eta_gbx}.')

    # Wire-rope area & breaking strength
    a_m = rope.metallic_area_coeff * (d_mm ** 2)
    f_break_kn = rope.breaking_strength_kn_per_mm2 * (d_mm ** 2)

    # Multi-part reeving mechanical efficiency
    eta_s = SHEAVE_EFFICIENCY[spec.sheave_bearing]
    reev_eff = ((1.0 - eta_s ** n_parts) / (n_parts * (1.0 - eta_s))) * (eta_s ** n_lead)
    f_line_kn = hook_kn / (n_parts * reev_eff)

    # D/d bending-over-sheave equivalent stress & Drucker-Tachau fatigue SF
    d_min = min(d_sheave, d_drum)
    d_over_d = d_min / d_mm
    d_over_d_ok = d_over_d >= rope.min_d_over_d
    sigma_t = (f_line_kn * 1e3) / a_m
    dw_mm = d_mm * rope.outer_wire_ratio
    sigma_b = rope.rope_modulus_mpa * (dw_mm / d_min)
    f_b_kn = (sigma_b * a_m) * 1e-3

    static_sf = f_break_kn / f_line_kn
    combined_sf = f_break_kn / (f_line_kn + f_b_kn)
    # Drucker-Tachau fatigue capacity F_f = (p/Su)_allow * Su * d * D / 2
    f_fatigue_kn = 0.5 * rope.fatigue_pressure_ratio * rope.wire_uts_mpa * d_mm * d_min * 1e-3
    fatigue_sf = f_fatigue_kn / f_line_kn

    # Drum fleet angle
    fleet_deg = math.degrees(math.atan((0.5 * w_drum) / l_lead))
    fleet_lim = FLEET_ANGLE_LIMIT_DEG[spec.drum_type]
    fleet_ok = fleet_deg <= fleet_lim

    # Multi-layer helical drum rope capacity (reserving 3 ASME B30 dead wraps)
    pitch_g = (1.06 if spec.drum_type == 'grooved' else 1.03) * d_mm
    wraps_per_layer = int(math.floor(w_drum / pitch_g))
    if wraps_per_layer < 4:
        raise ValueError(f'Drum width ({w_drum} mm) too narrow for rope diameter ({d_mm} mm).')
    layer_idx = np.arange(n_layers, dtype=float)
    layer_dias = d_drum + d_mm + 2.0 * layer_idx * (0.866 * d_mm)
    total_len_m = float(np.sum(math.pi * layer_dias * wraps_per_layer)) * 1e-3
    dead_wraps_m = 3.0 * math.pi * float(layer_dias[0]) * 1e-3
    usable_cap_m = max(total_len_m - dead_wraps_m, 0.0)
    req_len_m = lift_m * n_parts
    cap_ok = usable_cap_m >= req_len_m

    # Drum torque & hoist motor power
    outer_dia_m = float(layer_dias[-1]) * 1e-3
    drum_torque_nm = (f_line_kn * 1e3) * (0.5 * outer_dia_m)
    v_line_m_min = v_hook * n_parts
    motor_kw = (f_line_kn * (v_line_m_min / 60.0)) / eta_gbx

    warnings: list[str] = []
    if static_sf < min_sf:
        warnings.append(f'Static SF ({static_sf:.2f}) < ASME B30 minimum ({min_sf:.1f}).')
    if not d_over_d_ok:
        warnings.append(f'D/d ratio ({d_over_d:.1f}) < recommended minimum ({rope.min_d_over_d:.1f}).')
    if not fleet_ok:
        warnings.append(f'Fleet angle ({fleet_deg:.2f} deg) > {spec.drum_type} limit ({fleet_lim:.1f} deg).')
    if not cap_ok:
        warnings.append(f'Usable drum rope capacity ({usable_cap_m:.1f} m) < required ({req_len_m:.1f} m).')

    return WireRopeHoistResult(
        construction_name=rope.name, rope_diameter_mm=d_mm, metallic_area_mm2=a_m,
        min_breaking_strength_kn=f_break_kn, reeving_efficiency=reev_eff,
        fast_line_tension_kn=f_line_kn, d_over_d_ratio=d_over_d, d_over_d_ok=d_over_d_ok,
        direct_tensile_stress_mpa=sigma_t, bending_equiv_stress_mpa=sigma_b,
        bending_equiv_load_kn=f_b_kn, static_safety_factor=static_sf,
        combined_safety_factor=combined_sf, fatigue_safety_factor=fatigue_sf,
        fleet_angle_deg=fleet_deg, fleet_angle_limit_deg=fleet_lim, fleet_angle_ok=fleet_ok,
        wraps_per_layer=wraps_per_layer, usable_rope_capacity_m=usable_cap_m,
        required_rope_length_m=req_len_m, drum_capacity_ok=cap_ok,
        drum_torque_nm=drum_torque_nm, line_speed_m_min=v_line_m_min,
        motor_power_kw=motor_kw,
        passes_asme_b30=(static_sf >= min_sf and d_over_d_ok and fleet_ok and cap_ok),
        warnings=tuple(warnings),
    )


__all__ = [
    'FLEET_ANGLE_LIMIT_DEG', 'SHEAVE_EFFICIENCY', 'WIRE_ROPE_CONSTRUCTIONS',
    'WireRopeConstruction', 'WireRopeHoistResult', 'WireRopeHoistSpec',
    'analyze_wire_rope_hoist', 'get_wire_rope_construction',
]
