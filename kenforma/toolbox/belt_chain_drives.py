"""Mechanical Toolbox v3: Belt & Roller Chain Drive Sizing (Sprint 23 Track 3).

Pure Python (zero OCC, PyQt6, or OpenGL imports) providing:
1. :func:`design_belt_drive` — open-belt exact pitch length, wrap angles,
   Euler-Eytelwein / Capstan tight & slack tensions (flat, V-belt with
   ``mu / sin(groove/2)``, and synchronous timing belt), shaft radial load,
   and ``< 120 deg`` low-wrap warning with strict Pint length validation.
2. :func:`design_roller_chain` — ANSI B29.1 roller chain pitch diameters,
   even-integer chain length rounding, adjusted center distance, chordal
   action speed variation ``(1 - cos(pi / z1)) * 100%``, linear speed, and
   working tension.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

VALID_BELT_TYPES = ('v_belt', 'flat', 'timing')


def _req_len_mm(val: Any, name: str) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 100.0 * mm), got {type(val).__name__}.')
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


# ---------------------------------------------------------------------------
# 1. Belt Drive (Flat, V-Belt, Timing)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BeltDriveResult:
    """Open-belt geometry, Capstan tensions, shaft radial load, and wrap warning."""

    belt_type: str
    driver_pitch_dia_mm: float
    driven_pitch_dia_mm: float
    center_distance_mm: float
    driver_rpm: float
    driven_rpm: float
    speed_ratio: float
    belt_speed_m_s: float
    pitch_length_mm: float
    driver_wrap_angle_deg: float
    driven_wrap_angle_deg: float
    low_wrap_warning: bool
    effective_friction: float
    tension_ratio: float
    tight_tension_n: float
    slack_tension_n: float
    effective_tension_n: float
    shaft_radial_load_n: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'belt_type': self.belt_type,
            'driver_pitch_dia_mm': round(self.driver_pitch_dia_mm, 4),
            'driven_pitch_dia_mm': round(self.driven_pitch_dia_mm, 4),
            'center_distance_mm': round(self.center_distance_mm, 4),
            'speed_ratio': round(self.speed_ratio, 4),
            'driven_rpm': round(self.driven_rpm, 2),
            'belt_speed_m_s': round(self.belt_speed_m_s, 4),
            'pitch_length_mm': round(self.pitch_length_mm, 4),
            'driver_wrap_angle_deg': round(self.driver_wrap_angle_deg, 3),
            'driven_wrap_angle_deg': round(self.driven_wrap_angle_deg, 3),
            'low_wrap_warning': self.low_wrap_warning,
            'tight_tension_n': round(self.tight_tension_n, 2),
            'slack_tension_n': round(self.slack_tension_n, 2),
            'shaft_radial_load_n': round(self.shaft_radial_load_n, 2),
        }


def design_belt_drive(
    driver_pitch_dia: Any,
    driven_pitch_dia: Any,
    center_distance: Any,
    driver_rpm: float,
    power_kw: float,
    *,
    friction_coeff: float = 0.30,
    groove_angle_deg: float = 38.0,
    belt_type: str = 'v_belt',
) -> BeltDriveResult:
    """Design an open belt drive using exact pitch length & Capstan tension equations."""
    d1 = _req_len_mm(driver_pitch_dia, 'driver_pitch_dia')
    d2 = _req_len_mm(driven_pitch_dia, 'driven_pitch_dia')
    c = _req_len_mm(center_distance, 'center_distance')
    bt = str(belt_type).lower()
    if bt not in VALID_BELT_TYPES:
        raise ValueError(f'belt_type must be one of {VALID_BELT_TYPES}, got {belt_type!r}.')
    if c <= 0.5 * (d1 + d2):
        raise ValueError(f'center_distance ({c:.2f} mm) must exceed (d1 + d2) / 2 ({0.5 * (d1 + d2):.2f} mm).')
    if driver_rpm <= 0.0 or power_kw <= 0.0 or friction_coeff <= 0.0:
        raise ValueError('driver_rpm, power_kw, and friction_coeff must be > 0.')
    if not (10.0 <= groove_angle_deg <= 90.0):
        raise ValueError('groove_angle_deg must be in [10, 90].')

    ratio = d2 / d1
    n2 = float(driver_rpm) / ratio
    v_mps = (math.pi * d1 * float(driver_rpm)) / 60_000.0

    diff = abs(d2 - d1)
    phi = math.asin(diff / (2.0 * c))
    pitch_len = 2.0 * c * math.cos(phi) + 0.5 * math.pi * (d1 + d2) + phi * diff

    theta_small = math.pi - 2.0 * phi
    theta_large = math.pi + 2.0 * phi
    if d1 <= d2:
        wrap_driver_deg = math.degrees(theta_small)
        wrap_driven_deg = math.degrees(theta_large)
    else:
        wrap_driver_deg = math.degrees(theta_large)
        wrap_driven_deg = math.degrees(theta_small)
    low_wrap = min(wrap_driver_deg, wrap_driven_deg) < 120.0

    delta_t = (1000.0 * float(power_kw)) / v_mps
    if bt == 'timing':
        mu_eff = float(friction_coeff)
        t2 = 0.15 * delta_t
        t1 = t2 + delta_t
        t_ratio = t1 / t2
    else:
        mu_eff = (
            float(friction_coeff) / math.sin(math.radians(0.5 * groove_angle_deg))
            if bt == 'v_belt'
            else float(friction_coeff)
        )
        t_ratio = math.exp(mu_eff * theta_small)
        t2 = delta_t / (t_ratio - 1.0)
        t1 = t2 + delta_t

    shaft_load = math.sqrt(t1 * t1 + t2 * t2 + 2.0 * t1 * t2 * math.cos(2.0 * phi))

    return BeltDriveResult(
        belt_type=bt,
        driver_pitch_dia_mm=d1,
        driven_pitch_dia_mm=d2,
        center_distance_mm=c,
        driver_rpm=float(driver_rpm),
        driven_rpm=n2,
        speed_ratio=ratio,
        belt_speed_m_s=v_mps,
        pitch_length_mm=pitch_len,
        driver_wrap_angle_deg=wrap_driver_deg,
        driven_wrap_angle_deg=wrap_driven_deg,
        low_wrap_warning=low_wrap,
        effective_friction=mu_eff,
        tension_ratio=t_ratio,
        tight_tension_n=t1,
        slack_tension_n=t2,
        effective_tension_n=delta_t,
        shaft_radial_load_n=shaft_load,
    )


# ---------------------------------------------------------------------------
# 2. Roller Chain Drive (ANSI B29.1)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ChainDriveResult:
    """Roller chain geometry, even-pitch length, adjusted center distance & chordal action."""

    pitch_mm: float
    z1: int
    z2: int
    speed_ratio: float
    driver_rpm: float
    driven_rpm: float
    driver_pitch_dia_mm: float
    driven_pitch_dia_mm: float
    nominal_center_distance_mm: float
    chain_length_pitches: int
    chain_length_mm: float
    adjusted_center_distance_mm: float
    chain_speed_m_s: float
    working_tension_n: float
    chordal_variation_pct: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'pitch_mm': round(self.pitch_mm, 4),
            'z1': self.z1,
            'z2': self.z2,
            'speed_ratio': round(self.speed_ratio, 4),
            'driven_rpm': round(self.driven_rpm, 2),
            'chain_length_pitches': self.chain_length_pitches,
            'chain_length_mm': round(self.chain_length_mm, 3),
            'adjusted_center_distance_mm': round(self.adjusted_center_distance_mm, 4),
            'chain_speed_m_s': round(self.chain_speed_m_s, 4),
            'working_tension_n': round(self.working_tension_n, 2),
            'chordal_variation_pct': round(self.chordal_variation_pct, 4),
        }


def design_roller_chain(
    pitch: Any,
    z1: int,
    z2: int,
    center_distance: Any,
    driver_rpm: float,
    power_kw: float,
) -> ChainDriveResult:
    """Size a roller chain drive with even-pitch rounding and chordal variation analysis."""
    p = _req_len_mm(pitch, 'pitch')
    c_nom = _req_len_mm(center_distance, 'center_distance')
    if int(z1) < 7 or int(z2) < 7:
        raise ValueError('Sprocket tooth counts z1 and z2 must be >= 7.')
    if driver_rpm <= 0.0 or power_kw <= 0.0:
        raise ValueError('driver_rpm and power_kw must be > 0.')

    d1 = p / math.sin(math.pi / float(z1))
    d2 = p / math.sin(math.pi / float(z2))
    if c_nom <= 0.5 * (d1 + d2):
        raise ValueError(f'center_distance ({c_nom:.2f} mm) must exceed (d1 + d2) / 2 ({0.5 * (d1 + d2):.2f} mm).')

    c_p = c_nom / p
    lp_nom = 2.0 * c_p + 0.5 * (z1 + z2) + ((z2 - z1) ** 2) / (4.0 * math.pi * math.pi * c_p)
    lp_even = int(math.ceil(lp_nom))
    if lp_even % 2 != 0:
        lp_even += 1

    a_term = float(lp_even) - 0.5 * (z1 + z2)
    disc = max(0.0, a_term * a_term - (2.0 * ((z2 - z1) ** 2)) / (math.pi * math.pi))
    c_adj = 0.25 * p * (a_term + math.sqrt(disc))

    ratio = float(z2) / float(z1)
    n2 = float(driver_rpm) / ratio
    v_mps = (float(z1) * p * float(driver_rpm)) / 60_000.0
    ft = (1000.0 * float(power_kw)) / v_mps
    chordal_pct = (1.0 - math.cos(math.pi / float(z1))) * 100.0

    return ChainDriveResult(
        pitch_mm=p,
        z1=int(z1),
        z2=int(z2),
        speed_ratio=ratio,
        driver_rpm=float(driver_rpm),
        driven_rpm=n2,
        driver_pitch_dia_mm=d1,
        driven_pitch_dia_mm=d2,
        nominal_center_distance_mm=c_nom,
        chain_length_pitches=lp_even,
        chain_length_mm=float(lp_even) * p,
        adjusted_center_distance_mm=c_adj,
        chain_speed_m_s=v_mps,
        working_tension_n=ft,
        chordal_variation_pct=chordal_pct,
    )
