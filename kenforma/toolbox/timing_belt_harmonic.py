"""Synchronous Timing-Belt Drive (GT2/HTD) & Harmonic-Drive Strain-Wave Reducer.

Pure-Python + NumPy mechanical power-transmission engine covering:
- Synchronous timing belt (GT2-2M, HTD-3M, HTD-5M, HTD-8M): exact pitch-length
  & center-distance solver, teeth-in-mesh (``TIM >= 6``), tooth shear & tensile
  cord safety factors, installation tension & span natural vibration frequency.
- Harmonic-drive strain-wave reducer: gear ratio ``N = Z_f / (Z_c - Z_f)``,
  flexspline alternating bending fatigue margin, wave-generator ``L10h`` life,
  piecewise torsional stiffness (``k_1``, ``k_2``, ``k_3``) & lost-motion
  hysteresis (arcmin).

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


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class TimingBeltProfile:
    """Synchronous timing-belt tooth profile ratings per mm of belt width."""

    name: str
    pitch_mm: float
    tooth_shear_n_per_mm_width: float
    tensile_cord_n_per_mm_width: float
    mass_kg_per_m_per_mm_width: float


TIMING_BELT_PROFILES: dict[str, TimingBeltProfile] = {
    'GT2_2M': TimingBeltProfile('GT2_2M', 2.0, 6.5, 45.0, 0.0014),
    'HTD_3M': TimingBeltProfile('HTD_3M', 3.0, 12.0, 75.0, 0.0024),
    'HTD_5M': TimingBeltProfile('HTD_5M', 5.0, 24.0, 140.0, 0.0038),
    'HTD_8M': TimingBeltProfile('HTD_8M', 8.0, 48.0, 260.0, 0.0058),
}


def get_timing_belt_profile(name: str) -> TimingBeltProfile:
    """Return a named synchronous timing-belt profile."""
    if name not in TIMING_BELT_PROFILES:
        raise KeyError(f'Unknown profile {name!r}; expected one of {sorted(TIMING_BELT_PROFILES)}.')
    return TIMING_BELT_PROFILES[name]


@dataclass(frozen=True)
class TimingBeltSpec:
    """Synchronous timing-belt drive geometry and operating load spec."""

    profile: str
    driver_teeth: int
    driven_teeth: int
    belt_width_mm: float
    driver_rpm: float
    driver_torque_nm: float
    target_center_distance_mm: float | None = None
    belt_teeth: int | None = None
    preload_ratio: float = 0.25
    service_factor: float = 1.3


@dataclass(frozen=True)
class TimingBeltResult:
    """Synchronous timing-belt geometry, TIM, safety factors & span vibration."""

    profile_name: str
    pitch_mm: float
    driver_pitch_dia_mm: float
    driven_pitch_dia_mm: float
    gear_ratio: float
    belt_teeth: int
    belt_pitch_length_mm: float
    center_distance_mm: float
    span_length_mm: float
    small_pulley_wrap_deg: float
    teeth_in_mesh: int
    tim_adequate: bool
    belt_speed_m_s: float
    tangential_force_n: float
    centrifugal_tension_n: float
    installation_tension_n: float
    tight_side_tension_n: float
    tooth_shear_sf: float
    tensile_cord_sf: float
    span_natural_freq_hz: float
    passes_design: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'profile_name': self.profile_name, 'pitch_mm': self.pitch_mm,
            'driver_pitch_dia_mm': round(self.driver_pitch_dia_mm, 3),
            'driven_pitch_dia_mm': round(self.driven_pitch_dia_mm, 3),
            'gear_ratio': round(self.gear_ratio, 4), 'belt_teeth': self.belt_teeth,
            'belt_pitch_length_mm': round(self.belt_pitch_length_mm, 3),
            'center_distance_mm': round(self.center_distance_mm, 3),
            'span_length_mm': round(self.span_length_mm, 3),
            'small_pulley_wrap_deg': round(self.small_pulley_wrap_deg, 2),
            'teeth_in_mesh': self.teeth_in_mesh, 'tim_adequate': self.tim_adequate,
            'belt_speed_m_s': round(self.belt_speed_m_s, 3),
            'tangential_force_n': round(self.tangential_force_n, 2),
            'centrifugal_tension_n': round(self.centrifugal_tension_n, 2),
            'installation_tension_n': round(self.installation_tension_n, 2),
            'tight_side_tension_n': round(self.tight_side_tension_n, 2),
            'tooth_shear_sf': round(self.tooth_shear_sf, 3),
            'tensile_cord_sf': round(self.tensile_cord_sf, 3),
            'span_natural_freq_hz': round(self.span_natural_freq_hz, 2),
            'passes_design': self.passes_design, 'warnings': list(self.warnings),
        }


def _belt_length_for_cd(cd: float, d_big: float, d_small: float) -> float:
    sin_b = (d_big - d_small) / (2.0 * cd)
    beta = math.asin(float(np.clip(sin_b, 0.0, 1.0)))
    return 2.0 * cd * math.cos(beta) + 0.5 * math.pi * (d_big + d_small) + beta * (d_big - d_small)


def _solve_center_distance(lp: float, d_big: float, d_small: float) -> float:
    c_min = 0.5 * (d_big + d_small) + 1e-3
    if lp <= _belt_length_for_cd(c_min, d_big, d_small):
        raise ValueError(f'Belt pitch length ({lp:.2f} mm) is too short for pulleys ({d_small:.1f}, {d_big:.1f} mm).')
    lo, hi = c_min, lp
    for _ in range(60):
        mid = 0.5 * (lo + hi)
        if _belt_length_for_cd(mid, d_big, d_small) < lp:
            lo = mid
        else:
            hi = mid
    return 0.5 * (lo + hi)


def analyze_timing_belt_drive(spec: TimingBeltSpec) -> TimingBeltResult:
    """Solve synchronous timing-belt geometry, TIM, safety factors & span frequency."""
    prof = get_timing_belt_profile(spec.profile)
    z1 = _pos_int(spec.driver_teeth, 'driver_teeth', minimum=10)
    z2 = _pos_int(spec.driven_teeth, 'driven_teeth', minimum=10)
    w_mm = _pos(spec.belt_width_mm, 'belt_width_mm')
    rpm = _pos(spec.driver_rpm, 'driver_rpm')
    t1_nm = _pos(spec.driver_torque_nm, 'driver_torque_nm')
    pre_r = _pos(spec.preload_ratio, 'preload_ratio')
    sf_req = _pos(spec.service_factor, 'service_factor')

    d1 = z1 * prof.pitch_mm / math.pi
    d2 = z2 * prof.pitch_mm / math.pi
    d_big, d_small = max(d1, d2), min(d1, d2)
    z_small = min(z1, z2)

    if spec.belt_teeth is not None:
        z_belt = _pos_int(spec.belt_teeth, 'belt_teeth', minimum=z1 + z2)
        lp = z_belt * prof.pitch_mm
        cd = _solve_center_distance(lp, d_big, d_small)
    elif spec.target_center_distance_mm is not None:
        cd_tgt = _pos(spec.target_center_distance_mm, 'target_center_distance_mm')
        if cd_tgt <= 0.5 * (d_big + d_small):
            raise ValueError('target_center_distance_mm must exceed sum of pulley pitch radii.')
        lp_raw = _belt_length_for_cd(cd_tgt, d_big, d_small)
        z_belt = int(round(lp_raw / prof.pitch_mm))
        lp = z_belt * prof.pitch_mm
        cd = _solve_center_distance(lp, d_big, d_small)
    else:
        raise ValueError('Specify either target_center_distance_mm or belt_teeth.')

    sin_b = (d_big - d_small) / (2.0 * cd)
    beta = math.asin(float(np.clip(sin_b, 0.0, 1.0)))
    wrap_rad = math.pi - 2.0 * beta
    tim = int(math.floor(z_small * wrap_rad / (2.0 * math.pi)))
    tim_ok = tim >= 6
    k_tim = 1.0 if tim >= 6 else max(0.2, tim / 6.0)

    v_m_s = math.pi * d1 * rpm / 60_000.0
    f_t = (2.0 * t1_nm * 1000.0) / d1
    m_per_m = prof.mass_kg_per_m_per_mm_width * w_mm
    f_c = m_per_m * (v_m_s ** 2)
    t_install = max(pre_r * f_t, 0.5 * f_t * pre_r + f_c)
    f_tight = f_t + t_install + f_c

    # Effective load-sharing teeth capped at 12 per ISO 5296 / Gates practice
    eff_tim = min(tim, 12) * k_tim
    cap_shear = eff_tim * prof.tooth_shear_n_per_mm_width * w_mm
    cap_cord = prof.tensile_cord_n_per_mm_width * w_mm
    sf_shear = cap_shear / (f_t * sf_req)
    sf_cord = cap_cord / (f_tight * sf_req)

    span_mm = math.sqrt(max(cd ** 2 - (0.5 * (d_big - d_small)) ** 2, 1e-6))
    span_m = span_mm * 1e-3
    fn_hz = (1.0 / (2.0 * span_m)) * math.sqrt(t_install / m_per_m)

    warnings: list[str] = []
    if not tim_ok:
        warnings.append(f'Teeth in mesh ({tim}) < 6 minimum; risk of tooth ratcheting.')
    if sf_shear < 1.0:
        warnings.append(f'Tooth shear SF ({sf_shear:.2f}) < 1.0; widen belt or upgrade profile.')
    if sf_cord < 1.0:
        warnings.append(f'Tensile cord SF ({sf_cord:.2f}) < 1.0; widen belt.')

    return TimingBeltResult(
        profile_name=prof.name, pitch_mm=prof.pitch_mm, driver_pitch_dia_mm=d1,
        driven_pitch_dia_mm=d2, gear_ratio=z2 / z1, belt_teeth=z_belt,
        belt_pitch_length_mm=lp, center_distance_mm=cd, span_length_mm=span_mm,
        small_pulley_wrap_deg=math.degrees(wrap_rad), teeth_in_mesh=tim,
        tim_adequate=tim_ok, belt_speed_m_s=v_m_s, tangential_force_n=f_t,
        centrifugal_tension_n=f_c, installation_tension_n=t_install,
        tight_side_tension_n=f_tight, tooth_shear_sf=sf_shear, tensile_cord_sf=sf_cord,
        span_natural_freq_hz=fn_hz, passes_design=(tim_ok and sf_shear >= 1.0 and sf_cord >= 1.0),
        warnings=tuple(warnings),
    )


@dataclass(frozen=True)
class HarmonicDriveSpec:
    """Harmonic-drive strain-wave reducer geometry, stiffness & life spec."""

    flexspline_teeth: int = 200
    circular_spline_teeth: int = 202
    input_rpm: float = 2000.0
    output_torque_nm: float = 25.0
    rated_torque_nm: float = 40.0
    peak_torque_nm: float = 98.0
    rated_life_hours_at_2000rpm: float = 7000.0
    k1_nm_per_arcmin: float = 4.7
    k2_nm_per_arcmin: float = 6.1
    k3_nm_per_arcmin: float = 7.1
    t1_nm: float = 7.0
    t2_nm: float = 25.0
    lost_motion_arcmin: float = 1.0
    efficiency: float = 0.85


@dataclass(frozen=True)
class HarmonicDriveResult:
    """Harmonic-drive gear ratio, fatigue, L10h bearing life & torsional error."""

    gear_ratio: float
    output_rpm: float
    input_torque_nm: float
    flexspline_fatigue_sf: float
    peak_torque_sf: float
    flexspline_cycles_per_hr: float
    wave_gen_l10h_hours: float
    windup_angle_arcmin: float
    half_lost_motion_arcmin: float
    total_positioning_error_arcmin: float
    tangent_stiffness_nm_per_arcmin: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'gear_ratio': round(self.gear_ratio, 3), 'output_rpm': round(self.output_rpm, 3),
            'input_torque_nm': round(self.input_torque_nm, 4),
            'flexspline_fatigue_sf': round(self.flexspline_fatigue_sf, 3),
            'peak_torque_sf': round(self.peak_torque_sf, 3),
            'flexspline_cycles_per_hr': round(self.flexspline_cycles_per_hr, 1),
            'wave_gen_l10h_hours': round(self.wave_gen_l10h_hours, 1),
            'windup_angle_arcmin': round(self.windup_angle_arcmin, 4),
            'half_lost_motion_arcmin': round(self.half_lost_motion_arcmin, 4),
            'total_positioning_error_arcmin': round(self.total_positioning_error_arcmin, 4),
            'tangent_stiffness_nm_per_arcmin': round(self.tangent_stiffness_nm_per_arcmin, 3),
            'passes_design': self.passes_design,
        }


def analyze_harmonic_drive(spec: HarmonicDriveSpec) -> HarmonicDriveResult:
    """Evaluate harmonic-drive ratio, flexspline fatigue, L10h life & piecewise wind-up."""
    zf = _pos_int(spec.flexspline_teeth, 'flexspline_teeth', minimum=40)
    zc = _pos_int(spec.circular_spline_teeth, 'circular_spline_teeth', minimum=42)
    if zc <= zf or ((zc - zf) % 2 != 0):
        raise ValueError(f'circular_spline_teeth ({zc}) must exceed flexspline_teeth ({zf}) by a positive even integer.')
    rpm_in = _pos(spec.input_rpm, 'input_rpm')
    t_out = _pos(spec.output_torque_nm, 'output_torque_nm')
    t_rated = _pos(spec.rated_torque_nm, 'rated_torque_nm')
    t_peak = _pos(spec.peak_torque_nm, 'peak_torque_nm')
    l10_ref = _pos(spec.rated_life_hours_at_2000rpm, 'rated_life_hours_at_2000rpm')
    k1, k2, k3 = _pos(spec.k1_nm_per_arcmin, 'k1'), _pos(spec.k2_nm_per_arcmin, 'k2'), _pos(spec.k3_nm_per_arcmin, 'k3')
    t1, t2 = _pos(spec.t1_nm, 't1_nm'), _pos(spec.t2_nm, 't2_nm')
    if t2 <= t1:
        raise ValueError(f't2_nm ({t2}) must exceed t1_nm ({t1}).')
    lm = _pos(spec.lost_motion_arcmin, 'lost_motion_arcmin', allow_zero=True)
    eta = _pos(spec.efficiency, 'efficiency')
    if eta > 1.0:
        raise ValueError(f'efficiency must be in (0, 1], got {eta}.')

    ratio = zf / (zc - zf)
    rpm_out = rpm_in / ratio
    t_in = t_out / (ratio * eta)
    sf_fat = t_rated / t_out
    sf_peak = t_peak / t_out
    cycles_hr = 2.0 * rpm_in * 60.0  # 2 wave-generator stress reversals per input rev

    # ISO 281 cubic load-life scaling for wave-generator elliptical ball bearing
    l10h = l10_ref * (2000.0 / rpm_in) * ((t_rated / t_out) ** 3.0)

    # 3-segment piecewise torsional wind-up integration
    if t_out <= t1:
        windup = t_out / k1
        k_tan = k1
    elif t_out <= t2:
        windup = (t1 / k1) + (t_out - t1) / k2
        k_tan = k2
    else:
        windup = (t1 / k1) + ((t2 - t1) / k2) + (t_out - t2) / k3
        k_tan = k3

    half_lm = 0.5 * lm
    return HarmonicDriveResult(
        gear_ratio=ratio, output_rpm=rpm_out, input_torque_nm=t_in,
        flexspline_fatigue_sf=sf_fat, peak_torque_sf=sf_peak,
        flexspline_cycles_per_hr=cycles_hr, wave_gen_l10h_hours=l10h,
        windup_angle_arcmin=windup, half_lost_motion_arcmin=half_lm,
        total_positioning_error_arcmin=windup + half_lm,
        tangent_stiffness_nm_per_arcmin=k_tan,
        passes_design=(sf_fat >= 1.0 and sf_peak >= 1.0),
    )


__all__ = [
    'HarmonicDriveResult', 'HarmonicDriveSpec', 'TIMING_BELT_PROFILES',
    'TimingBeltProfile', 'TimingBeltResult', 'TimingBeltSpec',
    'analyze_harmonic_drive', 'analyze_timing_belt_drive', 'get_timing_belt_profile',
]
