"""Cam-Follower Synthesis (Cycloidal / 3-4-5 / 4-5-6-7), Undercut, Jump & Fatigue.

Pure-Python + NumPy cam-follower mechanism engine covering:
- Rise motion laws: ``cycloidal``, ``poly_345``, and ``poly_4567`` displacement,
  velocity, acceleration & jerk profiles.
- Translating roller-follower peak pressure angle ``phi_max`` vs 30 deg limit.
- Minimum pitch-curve radius of curvature & roller undercut feasibility check.
- Follower jump speed (return-spring preload + stiffness vs peak negative inertia).
- Hertzian roller-cam line contact stress & Lundberg-Palmgren fatigue life.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np

VALID_MOTION_LAWS = ('cycloidal', 'poly_345', 'poly_4567')


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


@dataclass(frozen=True)
class CamFollowerSpec:
    """Plate cam + translating roller follower geometry, spring & load spec."""

    motion_law: str = 'cycloidal'
    base_circle_radius_mm: float = 40.0
    roller_radius_mm: float = 10.0
    roller_width_mm: float = 12.0
    lift_mm: float = 15.0
    rise_angle_deg: float = 90.0
    cam_rpm: float = 600.0
    follower_mass_kg: float = 0.65
    spring_preload_n: float = 80.0
    spring_rate_n_per_mm: float = 6.0
    external_load_n: float = 40.0
    cam_modulus_mpa: float = 207_000.0
    cam_poisson: float = 0.30
    contact_fatigue_limit_mpa: float = 1250.0


@dataclass(frozen=True)
class CamFollowerResult:
    """Cam-follower kinematics, pressure angle, undercut, jump speed & Hertzian life."""

    motion_law: str
    prime_circle_radius_mm: float
    peak_velocity_m_s: float
    peak_accel_m_s2: float
    peak_decel_m_s2: float
    max_pressure_angle_deg: float
    pressure_angle_ok: bool
    min_pitch_curvature_radius_mm: float
    undercut_margin_mm: float
    undercut_ok: bool
    jump_speed_rpm: float
    jump_speed_sf: float
    jump_ok: bool
    peak_contact_force_n: float
    hertz_contact_stress_mpa: float
    hertz_fatigue_sf: float
    estimated_life_hours: float
    passes_design: bool
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'motion_law': self.motion_law,
            'prime_circle_radius_mm': round(self.prime_circle_radius_mm, 3),
            'peak_velocity_m_s': round(self.peak_velocity_m_s, 4),
            'peak_accel_m_s2': round(self.peak_accel_m_s2, 2),
            'peak_decel_m_s2': round(self.peak_decel_m_s2, 2),
            'max_pressure_angle_deg': round(self.max_pressure_angle_deg, 3),
            'pressure_angle_ok': self.pressure_angle_ok,
            'min_pitch_curvature_radius_mm': round(self.min_pitch_curvature_radius_mm, 3),
            'undercut_margin_mm': round(self.undercut_margin_mm, 3),
            'undercut_ok': self.undercut_ok,
            'jump_speed_rpm': round(self.jump_speed_rpm, 1),
            'jump_speed_sf': round(self.jump_speed_sf, 3),
            'jump_ok': self.jump_ok,
            'peak_contact_force_n': round(self.peak_contact_force_n, 2),
            'hertz_contact_stress_mpa': round(self.hertz_contact_stress_mpa, 2),
            'hertz_fatigue_sf': round(self.hertz_fatigue_sf, 3),
            'estimated_life_hours': round(self.estimated_life_hours, 1),
            'passes_design': self.passes_design, 'warnings': list(self.warnings),
        }


def evaluate_cam_motion_law(law: str, u: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Evaluate normalized displacement s(u), s'(u), s''(u) on u in [0, 1]."""
    if law == 'cycloidal':
        two_pi = 2.0 * math.pi
        s = u - np.sin(two_pi * u) / two_pi
        sp = 1.0 - np.cos(two_pi * u)
        spp = two_pi * np.sin(two_pi * u)
        return s, sp, spp
    if law == 'poly_345':
        s = 10.0 * u ** 3 - 15.0 * u ** 4 + 6.0 * u ** 5
        sp = 30.0 * u ** 2 - 60.0 * u ** 3 + 30.0 * u ** 4
        spp = 60.0 * u - 180.0 * u ** 2 + 120.0 * u ** 3
        return s, sp, spp
    if law == 'poly_4567':
        s = 35.0 * u ** 4 - 84.0 * u ** 5 + 70.0 * u ** 6 - 20.0 * u ** 7
        sp = 140.0 * u ** 3 - 420.0 * u ** 4 + 420.0 * u ** 5 - 140.0 * u ** 6
        spp = 420.0 * u ** 2 - 1680.0 * u ** 3 + 2100.0 * u ** 4 - 840.0 * u ** 5
        return s, sp, spp
    raise ValueError(f'motion_law must be one of {VALID_MOTION_LAWS}, got {law!r}.')


def analyze_cam_follower(spec: CamFollowerSpec, *, n_samples: int = 181) -> CamFollowerResult:
    """Evaluate cam-follower kinematics, pressure angle, undercut, jump & Hertzian life."""
    if spec.motion_law not in VALID_MOTION_LAWS:
        raise ValueError(f'motion_law must be one of {VALID_MOTION_LAWS}, got {spec.motion_law!r}.')
    rb = _pos(spec.base_circle_radius_mm, 'base_circle_radius_mm')
    rf = _pos(spec.roller_radius_mm, 'roller_radius_mm')
    w_rol = _pos(spec.roller_width_mm, 'roller_width_mm')
    lift = _pos(spec.lift_mm, 'lift_mm')
    beta_deg = _pos(spec.rise_angle_deg, 'rise_angle_deg')
    if beta_deg >= 360.0:
        raise ValueError('rise_angle_deg must be < 360 deg.')
    rpm = _pos(spec.cam_rpm, 'cam_rpm')
    m_fol = _pos(spec.follower_mass_kg, 'follower_mass_kg')
    f_pre = _pos(spec.spring_preload_n, 'spring_preload_n', allow_zero=True)
    k_spr = _pos(spec.spring_rate_n_per_mm, 'spring_rate_n_per_mm', allow_zero=True)
    f_ext = _pos(spec.external_load_n, 'external_load_n', allow_zero=True)
    e_mpa = _pos(spec.cam_modulus_mpa, 'cam_modulus_mpa')
    nu = _pos(spec.cam_poisson, 'cam_poisson')
    s_lim = _pos(spec.contact_fatigue_limit_mpa, 'contact_fatigue_limit_mpa')

    rp = rb + rf
    beta_rad = math.radians(beta_deg)
    omega = rpm * 2.0 * math.pi / 60.0

    u = np.linspace(0.0, 1.0, max(int(n_samples), 51))
    s_n, sp_n, spp_n = evaluate_cam_motion_law(spec.motion_law, u)
    s_mm = lift * s_n
    ds_dth = lift * sp_n / beta_rad  # mm / rad
    d2s_dth2 = lift * spp_n / (beta_rad ** 2)  # mm / rad^2

    v_m_s = (ds_dth * omega) * 1e-3
    a_m_s2 = (d2s_dth2 * (omega ** 2)) * 1e-3
    v_peak = float(np.max(np.abs(v_m_s)))
    a_peak = float(np.max(a_m_s2))
    a_min = float(np.min(a_m_s2))

    # Translating roller follower pressure angle: tan(phi) = (ds/dtheta) / (R_p + s)
    r_pitch = rp + s_mm
    phi_rad = np.arctan2(np.abs(ds_dth), r_pitch)
    phi_max_deg = float(np.degrees(np.max(phi_rad)))
    phi_ok = phi_max_deg <= 30.0

    # Pitch-curve radius of curvature rho_p = (R^2 + R'^2)^(3/2) / (R^2 + 2*R'^2 - R*R'')
    num = (r_pitch ** 2 + ds_dth ** 2) ** 1.5
    den = r_pitch ** 2 + 2.0 * (ds_dth ** 2) - r_pitch * d2s_dth2
    rho_p = np.where(den > 1e-6, num / np.maximum(den, 1e-6), 1e6)
    rho_min = float(np.min(rho_p))
    undercut_margin = rho_min - rf
    undercut_ok = undercut_margin > 0.0

    # Follower jump speed: spring + external load must keep contact when d2s/dth2 < 0
    neg_mask = d2s_dth2 < -1e-9
    f_hold = f_pre + k_spr * s_mm + f_ext
    if np.any(neg_mask):
        omega_jump_sq = np.min(f_hold[neg_mask] / (m_fol * np.abs(d2s_dth2[neg_mask]) * 1e-3))
        jump_rpm = math.sqrt(max(float(omega_jump_sq), 0.0)) * 60.0 / (2.0 * math.pi)
    else:
        jump_rpm = math.inf
    jump_sf = jump_rpm / rpm
    jump_ok = jump_sf >= 1.5

    # Hertzian line contact stress on cam-roller interface at peak normal load
    f_normal = (f_hold + m_fol * a_m_s2) / np.maximum(np.cos(phi_rad), 0.2)
    f_peak = float(np.max(f_normal))
    e_star = e_mpa / (2.0 * (1.0 - nu ** 2))
    r_cam_min = max(rho_min - rf, 1.0)
    r_eq = (rf * r_cam_min) / (rf + r_cam_min)
    sigma_h = math.sqrt((f_peak * e_star) / (math.pi * w_rol * r_eq))
    hertz_sf = s_lim / sigma_h
    # Bearing-style 9th-power contact fatigue life relative to 1e7 cycles at s_lim
    cycles_life = 1.0e7 * ((s_lim / sigma_h) ** 9.0)
    life_hr = min(cycles_life / (60.0 * rpm), 1.0e6)

    warnings: list[str] = []
    if not phi_ok:
        warnings.append(f'Max pressure angle ({phi_max_deg:.1f} deg) > 30 deg limit; increase base circle.')
    if not undercut_ok:
        warnings.append(f'Cam undercut: min pitch curvature ({rho_min:.2f} mm) <= roller radius ({rf:.2f} mm).')
    if not jump_ok:
        warnings.append(f'Follower jump margin low ({jump_sf:.2f}x < 1.5x); stiffen return spring.')
    if hertz_sf < 1.0:
        warnings.append(f'Hertz contact stress ({sigma_h:.0f} MPa) > fatigue limit ({s_lim:.0f} MPa).')

    return CamFollowerResult(
        motion_law=spec.motion_law, prime_circle_radius_mm=rp, peak_velocity_m_s=v_peak,
        peak_accel_m_s2=a_peak, peak_decel_m_s2=a_min, max_pressure_angle_deg=phi_max_deg,
        pressure_angle_ok=phi_ok, min_pitch_curvature_radius_mm=rho_min,
        undercut_margin_mm=undercut_margin, undercut_ok=undercut_ok,
        jump_speed_rpm=jump_rpm, jump_speed_sf=jump_sf, jump_ok=jump_ok,
        peak_contact_force_n=f_peak, hertz_contact_stress_mpa=sigma_h,
        hertz_fatigue_sf=hertz_sf, estimated_life_hours=life_hr,
        passes_design=(phi_ok and undercut_ok and jump_ok and hertz_sf >= 1.0),
        warnings=tuple(warnings),
    )


__all__ = [
    'CamFollowerResult', 'CamFollowerSpec', 'VALID_MOTION_LAWS',
    'analyze_cam_follower', 'evaluate_cam_motion_law',
]
