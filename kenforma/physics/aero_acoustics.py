"""Pure-Python + NumPy aerodynamics (NACA 4-digit polar) & acoustics engine.

Provides:
1. :class:`NACA4ProfileResult` & :func:`naca4_coordinates` — exact NACA 4-digit
   camber line, closed-TE thickness distribution, upper/lower coordinates, and
   thin-airfoil zero-lift angle of attack with strict Pint chord validation.
2. :class:`AirfoilPolarResult` & :func:`analyze_airfoil_polar` — finite-wing
   Prandtl lift-curve slope, induced + parasitic drag, lift/drag forces, L/D,
   Reynolds number, and aerodynamic drag power.
3. :class:`AcousticResult`, :func:`analyze_acoustic_attenuation`, and
   :func:`combine_decibels` — spherical spreading loss, mass-law transmission
   loss (TL), receiver SPL, and incoherent dB addition.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm

_AIR_DYNAMIC_VISCOSITY_PA_S = 1.81e-5


def _req_len_mm(val: Any, name: str) -> float:
    if not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 100.0 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0 mm, got {val!r}')
    return mag


def _req_pos_float(val: Any, name: str) -> float:
    mag = float(val)
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}')
    return mag


def _parse_naca4(code: str) -> tuple[str, float, float, float]:
    s = str(code).strip()
    if len(s) != 4 or not s.isdigit():
        raise ValueError(f'NACA 4-digit code must be exactly 4 digits (e.g. "2412"), got {code!r}.')
    m = int(s[0]) / 100.0
    p = int(s[1]) / 10.0
    t = int(s[2:]) / 100.0
    if t <= 0.0:
        raise ValueError(f'NACA thickness digits must be > 00, got {code!r}.')
    if m > 0.0 and not (0.0 < p < 1.0):
        raise ValueError(f'NACA cambered airfoil requires 1 <= P <= 9, got {code!r}.')
    return s, m, p, t


def _zero_lift_aoa_deg(m: float, p: float) -> float:
    """Thin-airfoil integral: alpha_L0 = -(1/pi) * int_0^pi (dy_c/dx) * (cos(theta) - 1) dtheta."""
    if m <= 0.0 or p <= 0.0:
        return 0.0
    theta = np.linspace(0.0, math.pi, 401, dtype=np.float64)
    x = 0.5 * (1.0 - np.cos(theta))
    dyc_dx = np.where(
        x < p,
        (2.0 * m / (p * p)) * (p - x),
        (2.0 * m / ((1.0 - p) ** 2)) * (p - x),
    )
    integrand = dyc_dx * (np.cos(theta) - 1.0)
    alpha_rad = -float(np.trapezoid(integrand, theta)) / math.pi
    return math.degrees(alpha_rad)


@dataclass(frozen=True)
class NACA4ProfileResult:
    """NACA 4-digit airfoil geometry coordinates (mm) and camber parameters."""

    code: str
    chord_mm: float
    max_camber_pct: float
    max_camber_pos_pct: float
    max_thickness_pct: float
    zero_lift_aoa_deg: float
    upper_xy_mm: tuple[tuple[float, float], ...]
    lower_xy_mm: tuple[tuple[float, float], ...]
    camber_xy_mm: tuple[tuple[float, float], ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'code': self.code,
            'chord_mm': round(self.chord_mm, 6),
            'max_camber_pct': round(self.max_camber_pct, 6),
            'max_camber_pos_pct': round(self.max_camber_pos_pct, 6),
            'max_thickness_pct': round(self.max_thickness_pct, 6),
            'zero_lift_aoa_deg': round(self.zero_lift_aoa_deg, 6),
            'n_points': len(self.upper_xy_mm),
            'upper_xy_mm': [[round(x, 6), round(y, 6)] for x, y in self.upper_xy_mm],
            'lower_xy_mm': [[round(x, 6), round(y, 6)] for x, y in self.lower_xy_mm],
        }


def naca4_coordinates(
    code: str = '2412',
    chord: Any = 100.0 * mm,
    n_points: int = 41,
) -> NACA4ProfileResult:
    """Generate exact cosine-spaced NACA 4-digit upper, lower, and camber coordinates (mm)."""
    s_code, m, p, t = _parse_naca4(code)
    c_mm = _req_len_mm(chord, 'chord')
    if not isinstance(n_points, int) or isinstance(n_points, bool) or n_points < 5:
        raise ValueError(f'n_points must be an integer >= 5, got {n_points!r}')

    beta = np.linspace(0.0, math.pi, n_points, dtype=np.float64)
    x = 0.5 * (1.0 - np.cos(beta))

    # Closed trailing-edge NACA 4-digit thickness half-profile
    yt = 5.0 * t * (
        0.2969 * np.sqrt(x)
        - 0.1260 * x
        - 0.3516 * x**2
        + 0.2843 * x**3
        - 0.1036 * x**4
    )

    if m > 0.0 and p > 0.0:
        yc = np.where(
            x < p,
            (m / (p * p)) * (2.0 * p * x - x**2),
            (m / ((1.0 - p) ** 2)) * ((1.0 - 2.0 * p) + 2.0 * p * x - x**2),
        )
        dyc_dx = np.where(
            x < p,
            (2.0 * m / (p * p)) * (p - x),
            (2.0 * m / ((1.0 - p) ** 2)) * (p - x),
        )
        theta = np.arctan(dyc_dx)
    else:
        yc = np.zeros_like(x)
        theta = np.zeros_like(x)

    xu = (x - yt * np.sin(theta)) * c_mm
    yu = (yc + yt * np.cos(theta)) * c_mm
    xl = (x + yt * np.sin(theta)) * c_mm
    yl = (yc - yt * np.cos(theta)) * c_mm

    return NACA4ProfileResult(
        code=s_code,
        chord_mm=c_mm,
        max_camber_pct=m * 100.0,
        max_camber_pos_pct=p * 100.0,
        max_thickness_pct=t * 100.0,
        zero_lift_aoa_deg=_zero_lift_aoa_deg(m, p),
        upper_xy_mm=tuple((float(a), float(b)) for a, b in zip(xu, yu)),
        lower_xy_mm=tuple((float(a), float(b)) for a, b in zip(xl, yl)),
        camber_xy_mm=tuple((float(a * c_mm), float(b * c_mm)) for a, b in zip(x, yc)),
    )


@dataclass(frozen=True)
class AirfoilPolarResult:
    """Finite-wing aerodynamic lift, drag, L/D, Reynolds number, and drag power report."""

    naca_code: str
    angle_of_attack_deg: float
    zero_lift_aoa_deg: float
    airspeed_m_s: float
    chord_mm: float
    span_mm: float
    aspect_ratio: float
    wing_area_m2: float
    cl: float
    cd_induced: float
    cd_total: float
    lift_n: float
    drag_n: float
    lift_to_drag: float
    reynolds_number: float
    drag_power_w: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'naca_code': self.naca_code,
            'angle_of_attack_deg': round(self.angle_of_attack_deg, 6),
            'zero_lift_aoa_deg': round(self.zero_lift_aoa_deg, 6),
            'airspeed_m_s': round(self.airspeed_m_s, 6),
            'chord_mm': round(self.chord_mm, 6),
            'span_mm': round(self.span_mm, 6),
            'aspect_ratio': round(self.aspect_ratio, 6),
            'wing_area_m2': round(self.wing_area_m2, 6),
            'cl': round(self.cl, 6),
            'cd_induced': round(self.cd_induced, 6),
            'cd_total': round(self.cd_total, 6),
            'lift_n': round(self.lift_n, 6),
            'drag_n': round(self.drag_n, 6),
            'lift_to_drag': round(self.lift_to_drag, 6),
            'reynolds_number': round(self.reynolds_number, 2),
            'drag_power_w': round(self.drag_power_w, 6),
        }


def analyze_airfoil_polar(
    naca_code: str,
    angle_of_attack_deg: float,
    airspeed_m_s: float,
    chord: Any,
    span: Any,
    air_density_kg_m3: float = 1.225,
    cd0: float = 0.012,
    oswald_e: float = 0.85,
) -> AirfoilPolarResult:
    """Compute finite-wing NACA 4-digit lift, induced/total drag, L/D, Re, and drag power."""
    s_code, m, p, _ = _parse_naca4(naca_code)
    c_mm = _req_len_mm(chord, 'chord')
    b_mm = _req_len_mm(span, 'span')
    v_ms = _req_pos_float(airspeed_m_s, 'airspeed_m_s')
    rho = _req_pos_float(air_density_kg_m3, 'air_density_kg_m3')
    cd0_val = float(cd0)
    if not math.isfinite(cd0_val) or cd0_val < 0.0:
        raise ValueError(f'cd0 must be finite and >= 0, got {cd0!r}')
    e_val = float(oswald_e)
    if not math.isfinite(e_val) or not (0.0 < e_val <= 1.0):
        raise ValueError(f'oswald_e must be in (0, 1], got {oswald_e!r}')
    aoa_deg = float(angle_of_attack_deg)
    if not math.isfinite(aoa_deg):
        raise ValueError(f'angle_of_attack_deg must be finite, got {angle_of_attack_deg!r}')

    c_m, b_m = c_mm * 1e-3, b_mm * 1e-3
    ar = b_m / c_m
    area_m2 = b_m * c_m
    aoa0_deg = _zero_lift_aoa_deg(m, p)

    # Prandtl finite-wing lift-curve slope
    a_3d = (2.0 * math.pi) / (1.0 + 2.0 / (e_val * ar))
    cl = a_3d * math.radians(aoa_deg - aoa0_deg)
    cdi = (cl * cl) / (math.pi * e_val * ar)
    cd = cd0_val + cdi

    q_dyn = 0.5 * rho * v_ms * v_ms
    lift_n = q_dyn * area_m2 * cl
    drag_n = q_dyn * area_m2 * cd
    l_over_d = cl / cd if cd > 0.0 else 0.0
    re_num = (rho * v_ms * c_m) / _AIR_DYNAMIC_VISCOSITY_PA_S

    return AirfoilPolarResult(
        naca_code=s_code,
        angle_of_attack_deg=aoa_deg,
        zero_lift_aoa_deg=aoa0_deg,
        airspeed_m_s=v_ms,
        chord_mm=c_mm,
        span_mm=b_mm,
        aspect_ratio=ar,
        wing_area_m2=area_m2,
        cl=cl,
        cd_induced=cdi,
        cd_total=cd,
        lift_n=lift_n,
        drag_n=drag_n,
        lift_to_drag=l_over_d,
        reynolds_number=re_num,
        drag_power_w=drag_n * v_ms,
    )


@dataclass(frozen=True)
class AcousticResult:
    """Spherical spreading + mass-law transmission loss acoustic attenuation report."""

    source_spl_db: float
    distance_m: float
    ref_distance_m: float
    wall_mass_kg_m2: float
    freq_hz: float
    spreading_loss_db: float
    transmission_loss_db: float
    receiver_spl_db: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'source_spl_db': round(self.source_spl_db, 6),
            'distance_m': round(self.distance_m, 6),
            'ref_distance_m': round(self.ref_distance_m, 6),
            'wall_mass_kg_m2': round(self.wall_mass_kg_m2, 6),
            'freq_hz': round(self.freq_hz, 6),
            'spreading_loss_db': round(self.spreading_loss_db, 6),
            'transmission_loss_db': round(self.transmission_loss_db, 6),
            'receiver_spl_db': round(self.receiver_spl_db, 6),
        }


def analyze_acoustic_attenuation(
    source_spl_db: float,
    distance_m: float,
    wall_mass_kg_m2: float,
    freq_hz: float,
    ref_distance_m: float = 1.0,
) -> AcousticResult:
    """Compute spherical spreading loss, mass-law TL, and attenuated receiver SPL (dB)."""
    spl_src = float(source_spl_db)
    if not math.isfinite(spl_src):
        raise ValueError(f'source_spl_db must be finite, got {source_spl_db!r}')
    dist = _req_pos_float(distance_m, 'distance_m')
    ref_d = _req_pos_float(ref_distance_m, 'ref_distance_m')
    freq = _req_pos_float(freq_hz, 'freq_hz')
    mass = float(wall_mass_kg_m2)
    if not math.isfinite(mass) or mass < 0.0:
        raise ValueError(f'wall_mass_kg_m2 must be finite and >= 0, got {wall_mass_kg_m2!r}')

    spread_db = 20.0 * math.log10(dist / ref_d)
    tl_db = max(0.0, 20.0 * math.log10(mass * freq) - 47.3) if mass > 0.0 else 0.0
    rx_db = spl_src - spread_db - tl_db

    return AcousticResult(
        source_spl_db=spl_src,
        distance_m=dist,
        ref_distance_m=ref_d,
        wall_mass_kg_m2=mass,
        freq_hz=freq,
        spreading_loss_db=spread_db,
        transmission_loss_db=tl_db,
        receiver_spl_db=rx_db,
    )


def combine_decibels(levels_db: Sequence[float]) -> float:
    """Incoherent acoustic power addition of sound pressure levels (dB)."""
    if not levels_db:
        raise ValueError('levels_db must be non-empty.')
    arr = np.asarray(levels_db, dtype=np.float64)
    if not np.all(np.isfinite(arr)):
        raise ValueError('levels_db contains non-finite values.')
    return float(10.0 * np.log10(np.sum(np.power(10.0, arr / 10.0))))
