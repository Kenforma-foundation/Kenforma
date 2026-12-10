"""Jeffcott / Multi-Disk Rotordynamics, Gyroscopic Whirl & ISO 1940-1 Balance.

Pure-Python + NumPy rotordynamics engine covering:
- Jeffcott & gyroscopic forward/backward whirl natural frequencies vs spin RPM.
- Campbell diagram 1X synchronous critical speed crossings & separation margin.
- Damped modal logarithmic decrement ``delta`` & stability check.
- ISO 1940-1 / ISO 21940-11 permissible residual unbalance ``U_per`` from
  balance quality grade ``G`` (e.g. G2.5 turbines, G6.3 pumps).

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
class RotorCampbellSpec:
    """Jeffcott / gyroscopic rotor geometry, stiffness, damping & ISO 1940-1 spec."""

    rotor_mass_kg: float
    shaft_stiffness_n_per_m: float
    polar_inertia_ip_kg_m2: float
    transverse_inertia_id_kg_m2: float
    angular_stiffness_n_m_per_rad: float
    operating_rpm: float
    damping_ratio_zeta: float = 0.05
    iso_balance_grade_g: float = 2.5
    correction_radius_mm: float = 80.0
    min_separation_margin_pct: float = 15.0


@dataclass(frozen=True)
class CampbellPoint:
    """Single spin-speed point on the Campbell diagram."""

    spin_rpm: float
    forward_whirl_rpm: float
    backward_whirl_rpm: float
    synchronous_1x_rpm: float


@dataclass(frozen=True)
class RotorCampbellResult:
    """Rotordynamics critical speeds, Campbell crossings, log-dec & ISO balance."""

    jeffcott_critical_rpm: float
    zero_spin_tilt_rpm: float
    forward_critical_1x_rpm: float
    backward_critical_1x_rpm: float
    operating_rpm: float
    separation_margin_pct: float
    separation_ok: bool
    log_decrement_delta: float
    is_stable: bool
    permissible_unbalance_g_mm: float
    permissible_balance_mass_g: float
    campbell_curve: tuple[CampbellPoint, ...]
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'jeffcott_critical_rpm': round(self.jeffcott_critical_rpm, 2),
            'zero_spin_tilt_rpm': round(self.zero_spin_tilt_rpm, 2),
            'forward_critical_1x_rpm': round(self.forward_critical_1x_rpm, 2),
            'backward_critical_1x_rpm': round(self.backward_critical_1x_rpm, 2),
            'operating_rpm': round(self.operating_rpm, 2),
            'separation_margin_pct': round(self.separation_margin_pct, 2),
            'separation_ok': self.separation_ok,
            'log_decrement_delta': round(self.log_decrement_delta, 4),
            'is_stable': self.is_stable,
            'permissible_unbalance_g_mm': round(self.permissible_unbalance_g_mm, 3),
            'permissible_balance_mass_g': round(self.permissible_balance_mass_g, 4),
            'n_campbell_points': len(self.campbell_curve),
            'warnings': list(self.warnings),
        }


def _gyroscopic_whirl_rad_s(omega_spin: float, ip: float, id_t: float, k_theta: float) -> tuple[float, float]:
    """Solve I_d * w^2 -/+ I_p * Omega * w - k_theta = 0 for forward (+), backward (-)."""
    half_b = 0.5 * (ip / id_t) * omega_spin
    disc = math.sqrt(half_b * half_b + k_theta / id_t)
    return disc + half_b, disc - half_b


def compute_iso1940_unbalance(
    rotor_mass_kg: float,
    operating_rpm: float,
    balance_grade_g: float,
    *,
    correction_radius_mm: float = 80.0,
) -> tuple[float, float]:
    """Compute ISO 1940-1 permissible residual unbalance U_per (g*mm) and mass (g)."""
    m = _pos(rotor_mass_kg, 'rotor_mass_kg')
    rpm = _pos(operating_rpm, 'operating_rpm')
    g_val = _pos(balance_grade_g, 'balance_grade_g')
    r_mm = _pos(correction_radius_mm, 'correction_radius_mm')
    omega = rpm * 2.0 * math.pi / 60.0
    # e_per (mm) = G (mm/s) / omega (rad/s); U_per (g*mm) = 1000 * M_kg * e_per
    u_per_g_mm = 1000.0 * m * (g_val / omega)
    return u_per_g_mm, u_per_g_mm / r_mm


def analyze_rotordynamics_campbell(
    spec: RotorCampbellSpec,
    *,
    n_campbell_points: int = 21,
) -> RotorCampbellResult:
    """Evaluate Jeffcott/gyroscopic whirl, Campbell 1X crossings, log-dec & ISO 1940-1."""
    m = _pos(spec.rotor_mass_kg, 'rotor_mass_kg')
    k_lat = _pos(spec.shaft_stiffness_n_per_m, 'shaft_stiffness_n_per_m')
    ip = _pos(spec.polar_inertia_ip_kg_m2, 'polar_inertia_ip_kg_m2')
    id_t = _pos(spec.transverse_inertia_id_kg_m2, 'transverse_inertia_id_kg_m2')
    k_th = _pos(spec.angular_stiffness_n_m_per_rad, 'angular_stiffness_n_m_per_rad')
    op_rpm = _pos(spec.operating_rpm, 'operating_rpm')
    zeta = float(spec.damping_ratio_zeta)
    if not math.isfinite(zeta) or zeta >= 1.0:
        raise ValueError(f'damping_ratio_zeta must be finite and < 1.0, got {zeta!r}.')
    sep_req = _pos(spec.min_separation_margin_pct, 'min_separation_margin_pct', allow_zero=True)

    rad_to_rpm = 60.0 / (2.0 * math.pi)
    wn_jeff = math.sqrt(k_lat / m) * rad_to_rpm
    wn_tilt0 = math.sqrt(k_th / id_t) * rad_to_rpm

    # Exact 1X synchronous crossings:
    # Backward (w = Omega): (I_d + I_p) * w^2 = k_theta
    w_bw_1x = math.sqrt(k_th / (id_t + ip)) * rad_to_rpm
    # Forward (w = Omega): (I_d - I_p) * w^2 = k_theta (exists only when I_d > I_p)
    w_fw_1x = math.sqrt(k_th / (id_t - ip)) * rad_to_rpm if id_t > ip else math.inf

    crits = [wn_jeff, w_bw_1x] + ([w_fw_1x] if math.isfinite(w_fw_1x) else [])
    sep_pct = min(abs(op_rpm - c) / c * 100.0 for c in crits)
    sep_ok = sep_pct >= sep_req

    # Logarithmic decrement delta = 2*pi*zeta / sqrt(1 - zeta^2)
    log_dec = (2.0 * math.pi * zeta) / math.sqrt(max(1.0 - zeta * zeta, 1e-12))
    is_stable = log_dec > 0.10

    u_per, m_per = compute_iso1940_unbalance(
        m, op_rpm, spec.iso_balance_grade_g, correction_radius_mm=spec.correction_radius_mm
    )

    max_rpm = max(1.5 * op_rpm, 1.3 * wn_jeff)
    grid = np.linspace(0.0, max_rpm, max(int(n_campbell_points), 5))
    curve = []
    for sp_rpm in grid:
        w_fw, w_bw = _gyroscopic_whirl_rad_s(float(sp_rpm) / rad_to_rpm, ip, id_t, k_th)
        curve.append(CampbellPoint(float(sp_rpm), w_fw * rad_to_rpm, w_bw * rad_to_rpm, float(sp_rpm)))

    warnings: list[str] = []
    if not sep_ok:
        warnings.append(f'Operating RPM ({op_rpm:.0f}) within {sep_pct:.1f}% of critical speed (< {sep_req:.1f}% margin).')
    if not is_stable:
        warnings.append(f'Low log decrement ({log_dec:.3f} <= 0.10); subsynchronous whirl instability risk.')

    return RotorCampbellResult(
        jeffcott_critical_rpm=wn_jeff, zero_spin_tilt_rpm=wn_tilt0,
        forward_critical_1x_rpm=w_fw_1x, backward_critical_1x_rpm=w_bw_1x,
        operating_rpm=op_rpm, separation_margin_pct=sep_pct, separation_ok=sep_ok,
        log_decrement_delta=log_dec, is_stable=is_stable,
        permissible_unbalance_g_mm=u_per, permissible_balance_mass_g=m_per,
        campbell_curve=tuple(curve), warnings=tuple(warnings),
    )


__all__ = [
    'CampbellPoint', 'RotorCampbellResult', 'RotorCampbellSpec',
    'analyze_rotordynamics_campbell', 'compute_iso1940_unbalance',
]
