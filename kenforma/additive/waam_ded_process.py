"""Additive v12: Direct Energy Deposition (WAAM/DED) Bead, Rosenthal t_8/5 & Cost.

Pure-Python + NumPy WAAM / Laser-DED process planning engine covering:
- Alloy presets (``er70s6_steel``, ``ti_6al_4v``, ``al_4043``, ``in625``).
- Linear heat input (J/mm), mass-conserving parabolic bead width/height &
  optimal Ding/Suryakumar stepover overlap (``0.667 * w``).
- EN 1011-2 / Rosenthal 2D thin-wall & 3D thick-plate ``t_8/5`` cooling time
  with automatic transition thickness selection.
- Deposition rate (kg/hr), buy-to-fly ratio & WAAM vs billet CNC cost comparison.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


@dataclass(frozen=True)
class WAAMAlloyPreset:
    """WAAM / DED alloy thermophysical properties and economics."""

    name: str
    density_g_cm3: float
    thermal_k_w_m_k: float
    specific_heat_j_kg_k: float
    arc_efficiency: float
    wire_cost_usd_per_kg: float
    billet_cost_usd_per_kg: float
    t85_min_s: float
    t85_max_s: float


WAAM_ALLOYS: dict[str, WAAMAlloyPreset] = {
    'er70s6_steel': WAAMAlloyPreset('er70s6_steel', 7.85, 42.0, 520.0, 0.80, 6.0, 4.0, 5.0, 25.0),
    'ti_6al_4v': WAAMAlloyPreset('ti_6al_4v', 4.43, 13.0, 610.0, 0.78, 190.0, 95.0, 3.0, 40.0),
    'al_4043': WAAMAlloyPreset('al_4043', 2.68, 160.0, 900.0, 0.75, 28.0, 12.0, 1.0, 15.0),
    'in625': WAAMAlloyPreset('in625', 8.44, 18.0, 500.0, 0.78, 95.0, 70.0, 4.0, 35.0),
}


def get_waam_alloy(name: str) -> WAAMAlloyPreset:
    """Return a named WAAM/DED alloy preset."""
    if name not in WAAM_ALLOYS:
        raise KeyError(f'Unknown alloy {name!r}; expected one of {sorted(WAAM_ALLOYS)}.')
    return WAAM_ALLOYS[name]


@dataclass(frozen=True)
class WAAMProcessSpec:
    """WAAM/DED welding parameters, wall geometry & billet CNC comparison spec."""

    alloy: str
    arc_voltage_v: float = 22.0
    arc_current_a: float = 180.0
    travel_speed_mm_s: float = 8.0
    wire_diameter_mm: float = 1.2
    wire_feed_speed_m_min: float = 6.5
    preheat_interpass_temp_c: float = 120.0
    wall_thickness_mm: float = 10.0
    bead_aspect_ratio: float | None = None
    duty_cycle_fraction: float = 0.65
    final_part_mass_kg: float = 12.0
    cnc_billet_mass_kg: float = 60.0
    waam_machining_allowance_frac: float = 0.25
    waam_cell_rate_usd_hr: float = 140.0
    cnc_machine_rate_usd_hr: float = 110.0
    cnc_removal_rate_kg_hr: float = 4.0


@dataclass(frozen=True)
class WAAMProcessResult:
    """WAAM/DED heat input, bead geometry, Rosenthal t_8/5 & buy-to-fly economics."""

    alloy_name: str
    effective_power_w: float
    linear_heat_input_j_mm: float
    deposition_rate_kg_hr: float
    bead_area_mm2: float
    bead_width_mm: float
    bead_height_mm: float
    optimal_stepover_mm: float
    rosenthal_regime: str
    transition_thickness_mm: float
    t85_2d_s: float
    t85_3d_s: float
    governing_t85_s: float
    t85_within_window: bool
    waam_buy_to_fly: float
    cnc_buy_to_fly: float
    waam_deposited_mass_kg: float
    waam_build_time_hr: float
    waam_total_cost_usd: float
    cnc_total_cost_usd: float
    material_savings_kg: float
    cost_savings_usd: float
    waam_cheaper_than_cnc: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'alloy_name': self.alloy_name, 'effective_power_w': round(self.effective_power_w, 1),
            'linear_heat_input_j_mm': round(self.linear_heat_input_j_mm, 2),
            'deposition_rate_kg_hr': round(self.deposition_rate_kg_hr, 3),
            'bead_area_mm2': round(self.bead_area_mm2, 3),
            'bead_width_mm': round(self.bead_width_mm, 3), 'bead_height_mm': round(self.bead_height_mm, 3),
            'optimal_stepover_mm': round(self.optimal_stepover_mm, 3),
            'rosenthal_regime': self.rosenthal_regime,
            'transition_thickness_mm': round(self.transition_thickness_mm, 2),
            't85_2d_s': round(self.t85_2d_s, 3), 't85_3d_s': round(self.t85_3d_s, 3),
            'governing_t85_s': round(self.governing_t85_s, 3), 't85_within_window': self.t85_within_window,
            'waam_buy_to_fly': round(self.waam_buy_to_fly, 3), 'cnc_buy_to_fly': round(self.cnc_buy_to_fly, 3),
            'waam_deposited_mass_kg': round(self.waam_deposited_mass_kg, 3),
            'waam_build_time_hr': round(self.waam_build_time_hr, 3),
            'waam_total_cost_usd': round(self.waam_total_cost_usd, 2),
            'cnc_total_cost_usd': round(self.cnc_total_cost_usd, 2),
            'material_savings_kg': round(self.material_savings_kg, 3),
            'cost_savings_usd': round(self.cost_savings_usd, 2),
            'waam_cheaper_than_cnc': self.waam_cheaper_than_cnc, 'warnings': list(self.warnings),
        }


def analyze_waam_ded_process(spec: WAAMProcessSpec) -> WAAMProcessResult:
    """Evaluate WAAM/DED bead geometry, Rosenthal t_8/5 cooling & CNC buy-to-fly cost."""
    mat = get_waam_alloy(spec.alloy)
    v_arc = _pos(spec.arc_voltage_v, 'arc_voltage_v')
    i_arc = _pos(spec.arc_current_a, 'arc_current_a')
    v_trav = _pos(spec.travel_speed_mm_s, 'travel_speed_mm_s')
    d_wire = _pos(spec.wire_diameter_mm, 'wire_diameter_mm')
    wfs_m_min = _pos(spec.wire_feed_speed_m_min, 'wire_feed_speed_m_min')
    t0 = float(spec.preheat_interpass_temp_c)
    if not math.isfinite(t0) or t0 >= 450.0:
        raise ValueError(f'preheat_interpass_temp_c must be finite and < 450 C, got {t0!r}.')
    wall_mm = _pos(spec.wall_thickness_mm, 'wall_thickness_mm')
    duty = _pos(spec.duty_cycle_fraction, 'duty_cycle_fraction')
    if duty > 1.0:
        raise ValueError(f'duty_cycle_fraction must be in (0, 1], got {duty}.')
    m_final = _pos(spec.final_part_mass_kg, 'final_part_mass_kg')
    m_billet = _pos(spec.cnc_billet_mass_kg, 'cnc_billet_mass_kg')
    if m_billet < m_final:
        raise ValueError('cnc_billet_mass_kg must be >= final_part_mass_kg.')
    allow_frac = _pos(spec.waam_machining_allowance_frac, 'waam_machining_allowance_frac', allow_zero=True)
    waam_rate = _pos(spec.waam_cell_rate_usd_hr, 'waam_cell_rate_usd_hr', allow_zero=True)
    cnc_rate = _pos(spec.cnc_machine_rate_usd_hr, 'cnc_machine_rate_usd_hr', allow_zero=True)
    cnc_mrr = _pos(spec.cnc_removal_rate_kg_hr, 'cnc_removal_rate_kg_hr')

    # Effective power & linear heat input
    p_eff_w = mat.arc_efficiency * v_arc * i_arc
    q_lin_j_mm = p_eff_w / v_trav
    q_lin_j_m = q_lin_j_mm * 1000.0

    # Mass-conserving parabolic bead geometry (A_bead = 2/3 * w * h)
    wfs_mm_s = wfs_m_min * 1000.0 / 60.0
    vol_rate_mm3_s = 0.25 * math.pi * (d_wire ** 2) * wfs_mm_s
    dep_rate_kg_hr = (vol_rate_mm3_s * mat.density_g_cm3 * 1e-6) * 3600.0
    a_bead_mm2 = vol_rate_mm3_s / v_trav
    aspect = (
        float(np.clip(1.8 + 0.0025 * q_lin_j_mm, 1.5, 4.5))
        if spec.bead_aspect_ratio is None
        else _pos(spec.bead_aspect_ratio, 'bead_aspect_ratio')
    )
    bead_h = math.sqrt(1.5 * a_bead_mm2 / aspect)
    bead_w = aspect * bead_h
    stepover = (2.0 / 3.0) * bead_w

    # EN 1011-2 / Rosenthal 2D vs 3D t_8/5 cooling time
    rho_kg_m3 = mat.density_g_cm3 * 1000.0
    dt500 = 500.0 - t0
    dt800 = 800.0 - t0
    h_trans_m = math.sqrt((q_lin_j_m / (2.0 * rho_kg_m3 * mat.specific_heat_j_kg_k)) * (1.0 / dt500 + 1.0 / dt800))
    h_trans_mm = h_trans_m * 1000.0

    t85_3d = (q_lin_j_m / (2.0 * math.pi * mat.thermal_k_w_m_k)) * (1.0 / dt500 - 1.0 / dt800)
    wall_m = wall_mm * 1e-3
    t85_2d = (
        (q_lin_j_m ** 2)
        / (4.0 * math.pi * mat.thermal_k_w_m_k * rho_kg_m3 * mat.specific_heat_j_kg_k * (wall_m ** 2))
        * (1.0 / (dt500 ** 2) - 1.0 / (dt800 ** 2))
    )
    if wall_mm < h_trans_mm:
        regime, t85_gov = 'thin_wall_2d', t85_2d
    else:
        regime, t85_gov = 'thick_plate_3d', t85_3d
    t85_ok = (mat.t85_min_s <= t85_gov <= mat.t85_max_s)

    # Buy-to-fly mass & cost vs billet CNC
    waam_btf = 1.0 + allow_frac
    cnc_btf = m_billet / m_final
    m_waam = m_final * waam_btf
    waam_build_hr = m_waam / (dep_rate_kg_hr * duty)
    waam_finish_hr = (m_waam - m_final) / cnc_mrr
    waam_cost = m_waam * mat.wire_cost_usd_per_kg + waam_build_hr * waam_rate + waam_finish_hr * cnc_rate

    cnc_mach_hr = (m_billet - m_final) / cnc_mrr
    cnc_cost = m_billet * mat.billet_cost_usd_per_kg + cnc_mach_hr * cnc_rate
    mat_savings = m_billet - m_waam
    cost_savings = cnc_cost - waam_cost

    warnings: list[str] = []
    if t85_gov < mat.t85_min_s:
        warnings.append(f'Fast cooling t_8/5 ({t85_gov:.2f} s < {mat.t85_min_s:.1f} s); raise preheat or heat input.')
    elif t85_gov > mat.t85_max_s:
        warnings.append(f'Slow cooling t_8/5 ({t85_gov:.2f} s > {mat.t85_max_s:.1f} s); grain coarsening/slumping risk.')

    return WAAMProcessResult(
        alloy_name=mat.name, effective_power_w=p_eff_w, linear_heat_input_j_mm=q_lin_j_mm,
        deposition_rate_kg_hr=dep_rate_kg_hr, bead_area_mm2=a_bead_mm2, bead_width_mm=bead_w,
        bead_height_mm=bead_h, optimal_stepover_mm=stepover, rosenthal_regime=regime,
        transition_thickness_mm=h_trans_mm, t85_2d_s=t85_2d, t85_3d_s=t85_3d,
        governing_t85_s=t85_gov, t85_within_window=t85_ok, waam_buy_to_fly=waam_btf,
        cnc_buy_to_fly=cnc_btf, waam_deposited_mass_kg=m_waam, waam_build_time_hr=waam_build_hr,
        waam_total_cost_usd=waam_cost, cnc_total_cost_usd=cnc_cost,
        material_savings_kg=mat_savings, cost_savings_usd=cost_savings,
        waam_cheaper_than_cnc=(waam_cost < cnc_cost), warnings=tuple(warnings),
    )


__all__ = [
    'WAAMAlloyPreset', 'WAAMProcessResult', 'WAAMProcessSpec',
    'WAAM_ALLOYS', 'analyze_waam_ded_process', 'get_waam_alloy',
]
