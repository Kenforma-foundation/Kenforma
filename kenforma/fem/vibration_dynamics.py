"""
kenforma.fem.vibration_dynamics
===============================
Mechanical vibration SDOF harmonic response, base-isolation
transmissibility, and Dunkerley shaft whirling critical speed analysis.

Pure Python + NumPy — zero OCC, PyQt6, or gmsh imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Sequence

import pint

from kenforma.units import meter


def _require_length_m(val, name: str) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 500.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(meter).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _require_pos_float(val, name: str) -> float:
    f = float(val)
    if not math.isfinite(f) or f <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return f


def _require_nonneg_float(val, name: str) -> float:
    f = float(val)
    if not math.isfinite(f) or f < 0.0:
        raise ValueError(f'{name} must be finite and >= 0, got {val!r}.')
    return f


@dataclass(frozen=True)
class SDOFResponseResult:
    """Single-degree-of-freedom harmonic vibration & transmissibility result."""

    mass_kg: float
    stiffness_n_m: float
    damping_ratio: float
    regime: str  # 'underdamped' | 'critically_damped' | 'overdamped'
    fn_hz: float
    fd_hz: float
    excitation_freq_hz: float
    frequency_ratio_r: float
    dynamic_magnification_factor: float
    phase_lag_deg: float
    static_deflection_m: float
    displacement_amplitude_m: float
    velocity_amplitude_m_s: float
    acceleration_amplitude_m_s2: float
    transmissibility: float

    def to_dict(self) -> dict:
        return {
            'mass_kg': self.mass_kg,
            'stiffness_n_m': self.stiffness_n_m,
            'damping_ratio': self.damping_ratio,
            'regime': self.regime,
            'fn_hz': self.fn_hz,
            'fd_hz': self.fd_hz,
            'excitation_freq_hz': self.excitation_freq_hz,
            'frequency_ratio_r': self.frequency_ratio_r,
            'dynamic_magnification_factor': self.dynamic_magnification_factor,
            'phase_lag_deg': self.phase_lag_deg,
            'static_deflection_m': self.static_deflection_m,
            'displacement_amplitude_m': self.displacement_amplitude_m,
            'velocity_amplitude_m_s': self.velocity_amplitude_m_s,
            'acceleration_amplitude_m_s2': self.acceleration_amplitude_m_s2,
            'transmissibility': self.transmissibility,
        }


def analyze_sdof_vibration(
    mass_kg: float,
    stiffness_n_m: float,
    damping_ratio: float,
    excitation_freq_hz: float,
    *,
    force_amplitude_n: float = 1.0,
) -> SDOFResponseResult:
    """Analyze damped SDOF harmonic forced response and base-isolation transmissibility."""
    m = _require_pos_float(mass_kg, 'mass_kg')
    k = _require_pos_float(stiffness_n_m, 'stiffness_n_m')
    zeta = _require_nonneg_float(damping_ratio, 'damping_ratio')
    f_ex = _require_nonneg_float(excitation_freq_hz, 'excitation_freq_hz')
    f0 = _require_nonneg_float(force_amplitude_n, 'force_amplitude_n')

    wn = math.sqrt(k / m)
    fn_hz = wn / (2.0 * math.pi)
    if zeta < 1.0 - 1e-9:
        regime = 'underdamped'
        fd_hz = fn_hz * math.sqrt(1.0 - zeta * zeta)
    elif abs(zeta - 1.0) <= 1e-9:
        regime = 'critically_damped'
        fd_hz = 0.0
    else:
        regime = 'overdamped'
        fd_hz = 0.0

    r = f_ex / fn_hz
    denom = math.hypot(1.0 - r * r, 2.0 * zeta * r)
    if denom <= 1e-15:
        raise ValueError(
            'Undamped resonance (damping_ratio=0 and excitation_freq_hz==fn_hz) '
            'produces unbounded steady-state response.'
        )

    dmf = 1.0 / denom
    phase_deg = math.degrees(math.atan2(2.0 * zeta * r, 1.0 - r * r))
    if phase_deg < 0.0:
        phase_deg += 180.0

    x_stat = f0 / k
    x_amp = x_stat * dmf
    w_ex = 2.0 * math.pi * f_ex
    v_amp = w_ex * x_amp
    a_amp = (w_ex * w_ex) * x_amp
    tr = math.hypot(1.0, 2.0 * zeta * r) / denom

    return SDOFResponseResult(
        mass_kg=m,
        stiffness_n_m=k,
        damping_ratio=zeta,
        regime=regime,
        fn_hz=fn_hz,
        fd_hz=fd_hz,
        excitation_freq_hz=f_ex,
        frequency_ratio_r=r,
        dynamic_magnification_factor=dmf,
        phase_lag_deg=phase_deg,
        static_deflection_m=x_stat,
        displacement_amplitude_m=x_amp,
        velocity_amplitude_m_s=v_amp,
        acceleration_amplitude_m_s2=a_amp,
        transmissibility=tr,
    )


@dataclass(frozen=True)
class CriticalSpeedResult:
    """Dunkerley first whirling critical speed analysis for a simply-supported shaft."""

    span_mm: float
    shaft_diameter_mm: float
    shaft_mass_kg: float
    shaft_only_critical_rpm: float
    disk_critical_rpms: tuple[float, ...]
    critical_speed_rpm: float
    critical_freq_hz: float
    operating_rpm: float
    separation_margin_pct: float
    resonance_warning: bool

    def to_dict(self) -> dict:
        return {
            'span_mm': self.span_mm,
            'shaft_diameter_mm': self.shaft_diameter_mm,
            'shaft_mass_kg': self.shaft_mass_kg,
            'shaft_only_critical_rpm': self.shaft_only_critical_rpm,
            'disk_critical_rpms': list(self.disk_critical_rpms),
            'critical_speed_rpm': self.critical_speed_rpm,
            'critical_freq_hz': self.critical_freq_hz,
            'operating_rpm': self.operating_rpm,
            'separation_margin_pct': self.separation_margin_pct,
            'resonance_warning': self.resonance_warning,
        }


def analyze_shaft_critical_speed(
    span: pint.Quantity,
    shaft_diameter: pint.Quantity,
    elastic_modulus_gpa: float,
    disk_masses_kg: Sequence[float],
    disk_positions: Sequence[pint.Quantity],
    operating_rpm: float,
    *,
    density_kg_m3: float = 7850.0,
    separation_threshold: float = 0.20,
) -> CriticalSpeedResult:
    """Compute first whirling critical speed (RPM) via Dunkerley's formula."""
    length_m = _require_length_m(span, 'span')
    diam_m = _require_length_m(shaft_diameter, 'shaft_diameter')
    e_pa = _require_pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1e9
    rho = _require_pos_float(density_kg_m3, 'density_kg_m3')
    op_rpm = _require_nonneg_float(operating_rpm, 'operating_rpm')
    sep_thresh = _require_nonneg_float(separation_threshold, 'separation_threshold')

    masses = [float(m) for m in disk_masses_kg]
    pos_list = list(disk_positions)
    if len(masses) != len(pos_list):
        raise ValueError(
            f'disk_masses_kg ({len(masses)}) and disk_positions ({len(pos_list)}) '
            'must have the same length.'
        )

    area_m2 = 0.25 * math.pi * diam_m * diam_m
    ixx_m4 = (math.pi / 64.0) * (diam_m ** 4)
    ei = e_pa * ixx_m4
    mu = rho * area_m2  # kg/m
    shaft_mass = mu * length_m

    # Simply-supported uniform shaft first natural frequency: w_s = (pi/L)^2 * sqrt(EI/mu)
    w_shaft = ((math.pi / length_m) ** 2) * math.sqrt(ei / mu)
    shaft_rpm = w_shaft * (30.0 / math.pi)
    inv_w2_sum = 1.0 / (w_shaft * w_shaft)

    disk_rpms: list[float] = []
    for idx, (m_disk, pos_qty) in enumerate(zip(masses, pos_list)):
        if not math.isfinite(m_disk) or m_disk <= 0.0:
            raise ValueError(f'disk_masses_kg[{idx}] must be finite and > 0, got {m_disk!r}.')
        a_m = _require_length_m(pos_qty, f'disk_positions[{idx}]')
        if a_m >= length_m:
            raise ValueError(
                f'disk_positions[{idx}] ({a_m * 1000.0:g} mm) must be strictly inside '
                f'span (0, {length_m * 1000.0:g} mm).'
            )
        b_m = length_m - a_m
        # Simply-supported influence coefficient alpha_ii = a^2 * b^2 / (3 * EI * L)
        alpha_ii = (a_m * a_m * b_m * b_m) / (3.0 * ei * length_m)
        inv_wi2 = m_disk * alpha_ii
        w_i = 1.0 / math.sqrt(inv_wi2)
        disk_rpms.append(w_i * (30.0 / math.pi))
        inv_w2_sum += inv_wi2

    w_crit = 1.0 / math.sqrt(inv_w2_sum)
    crit_rpm = w_crit * (30.0 / math.pi)
    crit_hz = w_crit / (2.0 * math.pi)
    sep_frac = abs(op_rpm - crit_rpm) / crit_rpm
    warning = sep_frac < sep_thresh

    return CriticalSpeedResult(
        span_mm=length_m * 1000.0,
        shaft_diameter_mm=diam_m * 1000.0,
        shaft_mass_kg=shaft_mass,
        shaft_only_critical_rpm=shaft_rpm,
        disk_critical_rpms=tuple(disk_rpms),
        critical_speed_rpm=crit_rpm,
        critical_freq_hz=crit_hz,
        operating_rpm=op_rpm,
        separation_margin_pct=sep_frac * 100.0,
        resonance_warning=warning,
    )
