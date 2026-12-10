"""Aeroelastic Torsional Divergence, 2-DOF Bending-Torsion Flutter & Control Reversal.

Pure-Python + NumPy aeroelasticity engine covering:
- Wing/fin static torsional divergence dynamic pressure ``q_D`` & speed ``V_D``.
- 2-DOF bending-torsion binary flutter dynamic pressure ``q_F`` & speed ``V_F``
  (Molyneux / simplified Theodorsen binary coupling).
- Aileron/control-surface reversal dynamic pressure ``q_R`` & speed ``V_R``.
- FAR 25.629 / MIL-A-8870 15% velocity margin check against ``V_dive``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


@dataclass(frozen=True)
class AeroelasticWingSpec:
    """Typical-section / wing-fin aeroelastic parameters."""

    semi_span_m: float
    mean_chord_m: float
    torsional_stiffness_gj_nm2: float
    bending_freq_hz: float
    torsion_freq_hz: float
    ea_offset_from_ac_chord_frac: float = 0.15  # e > 0 means elastic axis aft of AC
    cg_offset_from_ea_chord_frac: float = 0.08  # x_alpha > 0 means CG aft of EA
    mass_per_span_kg_m: float = 12.0
    radius_gyration_chord_frac: float = 0.25
    lift_curve_slope_cl_alpha: float = 5.5
    control_lift_slope_cl_delta: float = 2.4
    control_moment_slope_cm_delta: float = -0.60
    air_density_kg_m3: float = 1.225
    dive_speed_eas_m_s: float = 120.0
    required_margin_pct: float = 15.0


@dataclass(frozen=True)
class AeroelasticFlutterResult:
    """Torsional divergence, 2-DOF flutter, control reversal & FAR/MIL margin."""

    divergence_q_pa: float
    divergence_speed_m_s: float
    flutter_q_pa: float
    flutter_speed_m_s: float
    control_reversal_q_pa: float
    control_reversal_speed_m_s: float
    governing_mode: str
    governing_speed_m_s: float
    dive_speed_m_s: float
    required_clearance_speed_m_s: float
    velocity_margin_pct: float
    passes_15pct_margin: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'divergence_q_pa': round(self.divergence_q_pa, 1),
            'divergence_speed_m_s': round(self.divergence_speed_m_s, 2),
            'flutter_q_pa': round(self.flutter_q_pa, 1),
            'flutter_speed_m_s': round(self.flutter_speed_m_s, 2),
            'control_reversal_q_pa': round(self.control_reversal_q_pa, 1),
            'control_reversal_speed_m_s': round(self.control_reversal_speed_m_s, 2),
            'governing_mode': self.governing_mode,
            'governing_speed_m_s': round(self.governing_speed_m_s, 2),
            'dive_speed_m_s': round(self.dive_speed_m_s, 2),
            'required_clearance_speed_m_s': round(self.required_clearance_speed_m_s, 2),
            'velocity_margin_pct': round(self.velocity_margin_pct, 2),
            'passes_15pct_margin': self.passes_15pct_margin,
            'warnings': list(self.warnings),
        }


def analyze_aeroelastic_flutter(spec: AeroelasticWingSpec) -> AeroelasticFlutterResult:
    """Compute torsional divergence, 2-DOF flutter, control reversal & 15% FAR/MIL margin."""
    span = _pos(spec.semi_span_m, 'semi_span_m')
    chord = _pos(spec.mean_chord_m, 'mean_chord_m')
    gj = _pos(spec.torsional_stiffness_gj_nm2, 'torsional_stiffness_gj_nm2')
    fh = _pos(spec.bending_freq_hz, 'bending_freq_hz')
    ft = _pos(spec.torsion_freq_hz, 'torsion_freq_hz')
    e_ac = float(spec.ea_offset_from_ac_chord_frac)
    x_cg = float(spec.cg_offset_from_ea_chord_frac)
    m_span = _pos(spec.mass_per_span_kg_m, 'mass_per_span_kg_m')
    r_g = _pos(spec.radius_gyration_chord_frac, 'radius_gyration_chord_frac')
    cl_a = _pos(spec.lift_curve_slope_cl_alpha, 'lift_curve_slope_cl_alpha')
    cl_d = _pos(spec.control_lift_slope_cl_delta, 'control_lift_slope_cl_delta')
    cm_d = float(spec.control_moment_slope_cm_delta)
    if cm_d >= 0.0:
        raise ValueError(f'control_moment_slope_cm_delta must be < 0, got {cm_d}.')
    rho = _pos(spec.air_density_kg_m3, 'air_density_kg_m3')
    v_dive = _pos(spec.dive_speed_eas_m_s, 'dive_speed_eas_m_s')
    req_pct = _pos(spec.required_margin_pct, 'required_margin_pct', allow_zero=True)

    # 1. Cantilever wing torsional divergence q_D = (pi^2 / 4) * GJ / (e * c^2 * L^2 * CL_alpha)
    if e_ac <= 0.0:
        q_div = math.inf
        v_div = math.inf
    else:
        q_div = (math.pi ** 2 / 4.0) * gj / (e_ac * (chord ** 2) * (span ** 2) * cl_a)
        v_div = math.sqrt(2.0 * q_div / rho)

    # 2. Control-surface reversal q_R = -K_theta * CL_delta / (c^2 * L * CL_alpha * CM_delta)
    k_theta = (math.pi ** 2 / 4.0) * gj / span
    q_rev = (k_theta * cl_d) / ((chord ** 2) * span * cl_a * abs(cm_d))
    v_rev = math.sqrt(2.0 * q_rev / rho)

    # 3. 2-DOF bending-torsion binary flutter (Molyneux / frequency-separation scaling)
    # Effective torsional inertia I_alpha = m * (r_g * c)^2; frequency ratio r_f = f_h / f_t
    omega_t = 2.0 * math.pi * ft
    i_alpha = m_span * ((r_g * chord) ** 2)
    freq_ratio = fh / ft
    # Coalescence penalty when bending & torsion frequencies are close and CG is aft of EA
    sep_factor = max(1.0 - 0.85 * (freq_ratio ** 2), 0.12)
    cg_factor = 1.0 / (1.0 + 3.0 * max(x_cg, 0.0))
    q_flut = (i_alpha * (omega_t ** 2) * sep_factor * cg_factor) / (0.5 * (chord ** 2) * cl_a)
    v_flut = math.sqrt(2.0 * q_flut / rho)

    candidates = {
        'torsional_divergence': v_div,
        'bending_torsion_flutter': v_flut,
        'control_reversal': v_rev,
    }
    gov_mode = min(candidates, key=candidates.__getitem__)
    v_gov = candidates[gov_mode]
    v_req = v_dive * (1.0 + req_pct / 100.0)
    margin_pct = ((v_gov / v_dive) - 1.0) * 100.0
    passes = v_gov >= v_req

    warnings: list[str] = []
    if not passes:
        warnings.append(f'{gov_mode} speed ({v_gov:.1f} m/s) < {req_pct:.0f}% margin target ({v_req:.1f} m/s).')
    if x_cg > 0.12:
        warnings.append(f'Aft CG offset ({x_cg:.2f} c); add leading-edge mass balance to raise flutter speed.')

    return AeroelasticFlutterResult(
        divergence_q_pa=q_div, divergence_speed_m_s=v_div,
        flutter_q_pa=q_flut, flutter_speed_m_s=v_flut,
        control_reversal_q_pa=q_rev, control_reversal_speed_m_s=v_rev,
        governing_mode=gov_mode, governing_speed_m_s=v_gov,
        dive_speed_m_s=v_dive, required_clearance_speed_m_s=v_req,
        velocity_margin_pct=margin_pct, passes_15pct_margin=passes,
        warnings=tuple(warnings),
    )


__all__ = [
    'AeroelasticFlutterResult', 'AeroelasticWingSpec', 'analyze_aeroelastic_flutter',
]
