"""Mold v3: High-Pressure Die-Casting (HPDC) Gate Velocity & NADCA P-Q^2 Window.

Pure Python + NumPy HPDC process & die-sizing engine:
- Alloy presets (A380 Al, A360 Al, AZ91D Mg, Zamak 3 Zn, C85700 Brass)
- NADCA thermal cavity fill-time target vs wall thickness
- Shot-sleeve fill percentage (air-entrapment vs spillage bounds)
- Exact NADCA P-Q^2 machine-capability vs die-resistance intersection
  (operating metal pressure, flow rate, gate velocity & actual fill time)
- Parting-line projected-area intensification locking tonnage check

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

from kenforma.units import mm


def _length_mm(value: Any, name: str) -> float:
    """Validate a Pint length Quantity and return its magnitude in mm."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(f'{name} requires a Pint length Quantity, got {type(value).__name__}.')
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val_mm}.')
    return val_mm


@dataclass(frozen=True)
class HPDCAlloy:
    """High-pressure die-casting alloy thermal & NADCA process window."""

    name: str
    density_kg_m3: float
    pour_temp_c: float
    min_flow_temp_c: float
    die_temp_c: float
    nadca_k_ms_per_mm: float
    gate_vel_min_m_s: float
    gate_vel_max_m_s: float
    intensification_pressure_mpa: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


HPDC_ALLOYS: dict[str, HPDCAlloy] = {
    'a380_al': HPDCAlloy('Aluminum A380', 2710.0, 660.0, 565.0, 220.0, 34.6, 30.0, 55.0, 70.0),
    'a360_al': HPDCAlloy('Aluminum A360', 2630.0, 670.0, 575.0, 230.0, 34.6, 30.0, 55.0, 70.0),
    'az91d_mg': HPDCAlloy('Magnesium AZ91D', 1810.0, 650.0, 555.0, 240.0, 25.2, 40.0, 80.0, 60.0),
    'zamak_3_zn': HPDCAlloy('Zinc Zamak 3', 6600.0, 425.0, 385.0, 180.0, 34.6, 25.0, 50.0, 35.0),
    'c85700_brass': HPDCAlloy('Die-Cast Brass C85700', 8400.0, 950.0, 890.0, 320.0, 30.0, 20.0, 40.0, 80.0),
}


def _resolve_alloy(alloy: HPDCAlloy | str) -> HPDCAlloy:
    if isinstance(alloy, HPDCAlloy):
        return alloy
    if isinstance(alloy, str):
        key = alloy.strip().lower()
        if key in HPDC_ALLOYS:
            return HPDC_ALLOYS[key]
        raise ValueError(f'Unknown alloy {alloy!r}. Available: {", ".join(sorted(HPDC_ALLOYS))}.')
    raise TypeError(f'alloy must be HPDCAlloy or str, got {type(alloy).__name__}.')


@dataclass(frozen=True)
class DieCastingPQ2Spec:
    """HPDC casting, gate, shot-sleeve & machine P-Q^2 specification."""

    wall_thickness: Any
    cavity_volume_cm3: float
    projected_area_cm2: float
    plunger_diameter: Any
    shot_sleeve_length: Any
    machine_static_pressure_mpa: float = 85.0
    machine_dry_shot_speed_m_s: float = 4.5
    machine_clamp_tonnes: float = 450.0
    gate_area_mm2: float | None = None
    gate_discharge_coeff: float = 0.50
    runner_biscuit_fraction: float = 0.45
    runner_projected_fraction: float = 0.35
    clamp_safety_factor: float = 1.15
    alloy: HPDCAlloy | str = 'a380_al'


@dataclass(frozen=True)
class DieCastingPQ2Result:
    """Complete HPDC fill-time, NADCA P-Q^2 operating point & clamp tonnage result."""

    alloy_name: str
    wall_thickness_mm: float
    cavity_volume_cm3: float
    total_shot_volume_cm3: float
    part_mass_kg: float
    shot_sleeve_fill_pct: float
    target_fill_time_ms: float
    gate_area_mm2: float
    machine_static_pressure_mpa: float
    machine_dry_flow_l_s: float
    operating_pressure_mpa: float
    operating_flow_l_s: float
    operating_gate_velocity_m_s: float
    actual_fill_time_ms: float
    plunger_speed_during_fill_m_s: float
    pq2_curve_flow_l_s: tuple[float, ...]
    pq2_machine_pressure_mpa: tuple[float, ...]
    pq2_die_pressure_mpa: tuple[float, ...]
    required_clamp_tonnes: float
    machine_clamp_tonnes: float
    clamp_margin_tonnes: float
    in_gate_velocity_window: bool
    in_fill_time_window: bool
    in_sleeve_fill_window: bool
    is_clamp_sufficient: bool
    is_in_nadca_window: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['pq2_curve_flow_l_s'] = list(self.pq2_curve_flow_l_s)
        data['pq2_machine_pressure_mpa'] = list(self.pq2_machine_pressure_mpa)
        data['pq2_die_pressure_mpa'] = list(self.pq2_die_pressure_mpa)
        data['warnings'] = list(self.warnings)
        return data


def analyze_die_casting_pq2(spec: DieCastingPQ2Spec) -> DieCastingPQ2Result:
    """Solve NADCA P-Q^2 operating point, gate velocity, sleeve fill & locking tonnage."""
    if not isinstance(spec, DieCastingPQ2Spec):
        raise TypeError(f'spec must be DieCastingPQ2Spec, got {type(spec).__name__}.')

    alloy = _resolve_alloy(spec.alloy)
    t_wall_mm = _length_mm(spec.wall_thickness, 'wall_thickness')
    d_plunger_mm = _length_mm(spec.plunger_diameter, 'plunger_diameter')
    l_sleeve_mm = _length_mm(spec.shot_sleeve_length, 'shot_sleeve_length')

    v_cav_cm3 = float(spec.cavity_volume_cm3)
    a_proj_cm2 = float(spec.projected_area_cm2)
    p_stat_mpa = float(spec.machine_static_pressure_mpa)
    v_dry_m_s = float(spec.machine_dry_shot_speed_m_s)
    clamp_cap = float(spec.machine_clamp_tonnes)
    cd = float(spec.gate_discharge_coeff)
    r_vol_f = float(spec.runner_biscuit_fraction)
    r_proj_f = float(spec.runner_projected_fraction)
    sf_clamp = float(spec.clamp_safety_factor)

    for nm, val in (
        ('cavity_volume_cm3', v_cav_cm3),
        ('projected_area_cm2', a_proj_cm2),
        ('machine_static_pressure_mpa', p_stat_mpa),
        ('machine_dry_shot_speed_m_s', v_dry_m_s),
        ('machine_clamp_tonnes', clamp_cap),
    ):
        if not math.isfinite(val) or val <= 0.0:
            raise ValueError(f'{nm} must be finite and > 0, got {val}.')
    if not (0.15 <= cd <= 0.95):
        raise ValueError(f'gate_discharge_coeff must be in [0.15, 0.95], got {cd}.')
    if not (0.0 <= r_vol_f <= 2.0 and 0.0 <= r_proj_f <= 2.0):
        raise ValueError('runner fractions must be in [0.0, 2.0].')
    if not math.isfinite(sf_clamp) or sf_clamp < 1.0:
        raise ValueError('clamp_safety_factor must be >= 1.0.')

    # 1. NADCA target cavity fill time (ms)
    therm_fac = (
        alloy.pour_temp_c - alloy.min_flow_temp_c + 0.15 * (alloy.min_flow_temp_c - alloy.die_temp_c)
    ) / (alloy.min_flow_temp_c - alloy.die_temp_c)
    t_fill_target_ms = alloy.nadca_k_ms_per_mm * therm_fac * t_wall_mm
    t_fill_target_s = t_fill_target_ms / 1000.0

    v_cav_m3 = v_cav_cm3 * 1e-6
    part_mass_kg = v_cav_m3 * alloy.density_kg_m3
    v_shot_cm3 = v_cav_cm3 * (1.0 + r_vol_f)

    # Shot-sleeve fill percentage
    a_plunger_mm2 = 0.25 * math.pi * (d_plunger_mm ** 2)
    a_plunger_m2 = a_plunger_mm2 * 1e-6
    v_sleeve_cm3 = (a_plunger_mm2 * l_sleeve_mm) / 1000.0
    sleeve_fill_pct = (v_shot_cm3 / v_sleeve_cm3) * 100.0

    # Gate area: user-provided or auto-sized at midpoint of alloy gate velocity window
    if spec.gate_area_mm2 is None:
        v_g_nom = 0.5 * (alloy.gate_vel_min_m_s + alloy.gate_vel_max_m_s)
        a_gate_m2 = (v_cav_m3 / t_fill_target_s) / v_g_nom
        a_gate_mm2 = a_gate_m2 * 1e6
    else:
        a_gate_mm2 = float(spec.gate_area_mm2)
        if not math.isfinite(a_gate_mm2) or a_gate_mm2 <= 0.0:
            raise ValueError(f'gate_area_mm2 must be finite and > 0, got {a_gate_mm2}.')
        a_gate_m2 = a_gate_mm2 * 1e-6

    # 2. Exact NADCA P-Q^2 intersection
    q_dry_m3_s = a_plunger_m2 * v_dry_m_s
    p_stat_pa = p_stat_mpa * 1e6
    k_die_pa_per_q2 = alloy.density_kg_m3 / (2.0 * ((cd * a_gate_m2) ** 2))

    q_op_sq = p_stat_pa / (k_die_pa_per_q2 + p_stat_pa / (q_dry_m3_s ** 2))
    q_op_m3_s = math.sqrt(q_op_sq)
    p_op_pa = k_die_pa_per_q2 * q_op_sq
    p_op_mpa = p_op_pa / 1e6

    v_gate_op = q_op_m3_s / a_gate_m2
    v_plunger_fill = q_op_m3_s / a_plunger_m2
    t_fill_actual_ms = (v_cav_m3 / q_op_m3_s) * 1000.0

    # 6-point P-Q^2 curve from 0 to Q_dry
    q_grid = np.linspace(0.0, q_dry_m3_s, 6)
    p_mach_grid = p_stat_mpa * (1.0 - (q_grid / q_dry_m3_s) ** 2)
    p_die_grid = (k_die_pa_per_q2 * (q_grid ** 2)) / 1e6

    # 3. Projected-area intensification locking tonnage (metric tonnes)
    a_proj_tot_m2 = a_proj_cm2 * (1.0 + r_proj_f) * 1e-4
    f_clamp_n = (alloy.intensification_pressure_mpa * 1e6) * a_proj_tot_m2 * sf_clamp
    req_clamp_t = f_clamp_n / 9806.65
    clamp_margin_t = clamp_cap - req_clamp_t

    in_vg = alloy.gate_vel_min_m_s <= v_gate_op <= alloy.gate_vel_max_m_s
    in_tf = t_fill_actual_ms <= 1.15 * t_fill_target_ms
    in_sleeve = 25.0 <= sleeve_fill_pct <= 75.0
    clamp_ok = clamp_margin_t >= 0.0

    warnings: list[str] = []
    if v_gate_op < alloy.gate_vel_min_m_s:
        warnings.append(
            f'Gate velocity ({v_gate_op:.1f} m/s) below {alloy.name} min ({alloy.gate_vel_min_m_s:.1f} m/s); '
            f'cold-shut risk.'
        )
    elif v_gate_op > alloy.gate_vel_max_m_s:
        warnings.append(
            f'Gate velocity ({v_gate_op:.1f} m/s) above {alloy.name} max ({alloy.gate_vel_max_m_s:.1f} m/s); '
            f'die soldering / erosion risk.'
        )
    if not in_tf:
        warnings.append(
            f'Actual fill time ({t_fill_actual_ms:.1f} ms) exceeds NADCA target ({t_fill_target_ms:.1f} ms).'
        )
    if sleeve_fill_pct < 25.0:
        warnings.append(
            f'Low shot-sleeve fill ({sleeve_fill_pct:.1f}% < 25%); air entrapment & oxide risk.'
        )
    elif sleeve_fill_pct > 75.0:
        warnings.append(
            f'High shot-sleeve fill ({sleeve_fill_pct:.1f}% > 75%); pour-hole spillage risk.'
        )
    if not clamp_ok:
        warnings.append(
            f'Required locking force ({req_clamp_t:.1f} t) exceeds machine clamp ({clamp_cap:.1f} t); flashing risk.'
        )

    return DieCastingPQ2Result(
        alloy_name=alloy.name,
        wall_thickness_mm=t_wall_mm,
        cavity_volume_cm3=v_cav_cm3,
        total_shot_volume_cm3=v_shot_cm3,
        part_mass_kg=part_mass_kg,
        shot_sleeve_fill_pct=sleeve_fill_pct,
        target_fill_time_ms=t_fill_target_ms,
        gate_area_mm2=a_gate_mm2,
        machine_static_pressure_mpa=p_stat_mpa,
        machine_dry_flow_l_s=q_dry_m3_s * 1000.0,
        operating_pressure_mpa=p_op_mpa,
        operating_flow_l_s=q_op_m3_s * 1000.0,
        operating_gate_velocity_m_s=v_gate_op,
        actual_fill_time_ms=t_fill_actual_ms,
        plunger_speed_during_fill_m_s=v_plunger_fill,
        pq2_curve_flow_l_s=tuple(float(q * 1000.0) for q in q_grid),
        pq2_machine_pressure_mpa=tuple(float(p) for p in p_mach_grid),
        pq2_die_pressure_mpa=tuple(float(p) for p in p_die_grid),
        required_clamp_tonnes=req_clamp_t,
        machine_clamp_tonnes=clamp_cap,
        clamp_margin_tonnes=clamp_margin_t,
        in_gate_velocity_window=in_vg,
        in_fill_time_window=in_tf,
        in_sleeve_fill_window=in_sleeve,
        is_clamp_sufficient=clamp_ok,
        is_in_nadca_window=(in_vg and in_tf and in_sleeve and clamp_ok),
        warnings=tuple(warnings),
    )
