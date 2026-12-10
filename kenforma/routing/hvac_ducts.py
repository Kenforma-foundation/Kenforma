"""Pure-Python + NumPy HVAC & airflow duct routing engine (zero OCC/Qt/OpenGL).

Provides:
- :func:`equivalent_circular_diameter` (exact ASHRAE Huebscher equation)
- :func:`air_density_kg_m3`, :func:`air_dynamic_viscosity_pa_s`,
  :func:`haaland_friction_factor`
- :class:`DuctSegment`, :class:`DuctSegmentResult`, :class:`HVACDuctRunResult`,
  :func:`analyze_hvac_duct_run`
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence

import numpy as np

from kenforma.units import mm

P_ATM_PA = 101325.0
R_AIR_J_KG_K = 287.058
CFM_TO_M3_S = (0.3048 ** 3) / 60.0
M_S_TO_FPM = 60.0 / 0.3048
PA_TO_IN_WC = 1.0 / 249.08890833333


def _req_length_mm(val: Any, name: str) -> float:
    """Validate a strict Pint length Quantity and return its positive magnitude in mm."""
    if isinstance(val, (bool, int, float)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 300.0 * mm or 12.0 * inch), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _req_pos_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a positive number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return fval


def _req_nonneg_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a non-negative number, got {type(val).__name__}.')
    fval = float(val)
    if not math.isfinite(fval) or fval < 0.0:
        raise ValueError(f'{name} must be finite and >= 0, got {val!r}.')
    return fval


def air_density_kg_m3(air_temp_c: float = 20.0) -> float:
    """Dry air density at 1 atm using the ideal gas law (kg/m^3)."""
    if isinstance(air_temp_c, bool) or not isinstance(air_temp_c, (int, float, np.floating, np.integer)):
        raise TypeError(f'air_temp_c must be a number, got {type(air_temp_c).__name__}.')
    t_k = float(air_temp_c) + 273.15
    if not math.isfinite(t_k) or t_k <= 50.0:
        raise ValueError(f'air_temp_c out of physical range: {air_temp_c!r}.')
    return P_ATM_PA / (R_AIR_J_KG_K * t_k)


def air_dynamic_viscosity_pa_s(air_temp_c: float = 20.0) -> float:
    """Dry air dynamic viscosity via Sutherland's law (Pa*s)."""
    t_k = float(air_temp_c) + 273.15
    if not math.isfinite(t_k) or t_k <= 50.0:
        raise ValueError(f'air_temp_c out of physical range: {air_temp_c!r}.')
    t0 = 273.15
    mu0 = 1.716e-5
    s_const = 110.4
    return mu0 * ((t_k / t0) ** 1.5) * ((t0 + s_const) / (t_k + s_const))


def haaland_friction_factor(reynolds: float, rel_roughness: float) -> float:
    """Darcy friction factor via Hagen-Poiseuille (laminar) or Haaland (turbulent)."""
    re = _req_pos_float(reynolds, 'reynolds')
    rr = _req_nonneg_float(rel_roughness, 'rel_roughness')
    if re < 2300.0:
        return 64.0 / re
    inv_sqrt_f = -1.8 * float(np.log10((rr / 3.7) ** 1.11 + 6.9 / re))
    return 1.0 / (inv_sqrt_f ** 2)


def equivalent_circular_diameter(width: Any, height: Any) -> Any:
    """ASHRAE Huebscher equivalent circular diameter for a rectangular duct.

    .. math::

        D_e = 1.30 \\frac{(a \\cdot b)^{0.625}}{(a + b)^{0.25}}

    Returns a Pint length Quantity in ``mm``.
    """
    a_mm = _req_length_mm(width, 'width')
    b_mm = _req_length_mm(height, 'height')
    de_mm = 1.30 * ((a_mm * b_mm) ** 0.625) / ((a_mm + b_mm) ** 0.25)
    return de_mm * mm


@dataclass(frozen=True)
class DuctSegment:
    """Single straight HVAC duct segment with optional minor fitting loss coefficients."""

    name: str
    length: Any
    shape: str
    diameter_or_width: Any
    height: Any = None
    roughness_mm: float = 0.09
    fitting_loss_coeffs: Sequence[float] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ValueError('DuctSegment.name must be a non-empty string.')
        if self.shape not in ('round', 'rectangular'):
            raise ValueError(
                f"DuctSegment.shape must be 'round' or 'rectangular', got {self.shape!r}."
            )
        _req_length_mm(self.length, f'{self.name}.length')
        _req_length_mm(self.diameter_or_width, f'{self.name}.diameter_or_width')
        if self.shape == 'rectangular':
            if self.height is None:
                raise ValueError(f"{self.name}: rectangular duct requires 'height'.")
            _req_length_mm(self.height, f'{self.name}.height')
        elif self.height is not None:
            raise ValueError(f"{self.name}: round duct must not specify 'height'.")
        _req_nonneg_float(self.roughness_mm, f'{self.name}.roughness_mm')
        for idx, k in enumerate(self.fitting_loss_coeffs):
            _req_nonneg_float(k, f'{self.name}.fitting_loss_coeffs[{idx}]')


@dataclass(frozen=True)
class DuctSegmentResult:
    """Computed airflow hydraulics and acoustic status for one duct segment."""

    name: str
    shape: str
    length_m: float
    area_m2: float
    hydraulic_diameter_mm: float
    equivalent_diameter_mm: float
    velocity_m_s: float
    velocity_fpm: float
    velocity_pressure_pa: float
    reynolds_number: float
    friction_factor: float
    major_loss_pa: float
    minor_loss_pa: float
    total_loss_pa: float
    total_loss_in_wc: float
    friction_rate_pa_per_m: float
    high_velocity_warning: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name, 'shape': self.shape,
            'length_m': round(self.length_m, 6), 'area_m2': round(self.area_m2, 6),
            'hydraulic_diameter_mm': round(self.hydraulic_diameter_mm, 4),
            'equivalent_diameter_mm': round(self.equivalent_diameter_mm, 4),
            'velocity_m_s': round(self.velocity_m_s, 6),
            'velocity_fpm': round(self.velocity_fpm, 4),
            'velocity_pressure_pa': round(self.velocity_pressure_pa, 6),
            'reynolds_number': round(self.reynolds_number, 2),
            'friction_factor': round(self.friction_factor, 6),
            'major_loss_pa': round(self.major_loss_pa, 6),
            'minor_loss_pa': round(self.minor_loss_pa, 6),
            'total_loss_pa': round(self.total_loss_pa, 6),
            'total_loss_in_wc': round(self.total_loss_in_wc, 6),
            'friction_rate_pa_per_m': round(self.friction_rate_pa_per_m, 6),
            'high_velocity_warning': self.high_velocity_warning,
        }


@dataclass(frozen=True)
class HVACDuctRunResult:
    """Aggregated HVAC duct run pressure drop, velocity warnings, and fan shaft power."""

    airflow_cfm: float
    airflow_m3_s: float
    air_temp_c: float
    air_density_kg_m3: float
    air_viscosity_pa_s: float
    segments: tuple[DuctSegmentResult, ...]
    total_major_loss_pa: float
    total_minor_loss_pa: float
    total_static_pressure_pa: float
    total_static_pressure_in_wc: float
    max_velocity_m_s: float
    max_velocity_fpm: float
    max_velocity_limit_fpm: float
    fan_efficiency: float
    fan_air_power_w: float
    fan_shaft_power_w: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'airflow_cfm': round(self.airflow_cfm, 4),
            'airflow_m3_s': round(self.airflow_m3_s, 6),
            'air_temp_c': round(self.air_temp_c, 3),
            'air_density_kg_m3': round(self.air_density_kg_m3, 6),
            'air_viscosity_pa_s': round(self.air_viscosity_pa_s, 9),
            'total_major_loss_pa': round(self.total_major_loss_pa, 6),
            'total_minor_loss_pa': round(self.total_minor_loss_pa, 6),
            'total_static_pressure_pa': round(self.total_static_pressure_pa, 6),
            'total_static_pressure_in_wc': round(self.total_static_pressure_in_wc, 6),
            'max_velocity_m_s': round(self.max_velocity_m_s, 6),
            'max_velocity_fpm': round(self.max_velocity_fpm, 4),
            'max_velocity_limit_fpm': round(self.max_velocity_limit_fpm, 4),
            'fan_efficiency': round(self.fan_efficiency, 4),
            'fan_air_power_w': round(self.fan_air_power_w, 6),
            'fan_shaft_power_w': round(self.fan_shaft_power_w, 6),
            'warnings': list(self.warnings),
            'segments': [s.to_dict() for s in self.segments],
        }


def analyze_hvac_duct_run(
    segments: Sequence[DuctSegment],
    airflow_cfm: float,
    air_temp_c: float = 20.0,
    fan_efficiency: float = 0.70,
    max_velocity_fpm: float = 1500.0,
) -> HVACDuctRunResult:
    """Analyze a series HVAC duct run for friction losses, acoustics, and fan power."""
    if not segments:
        raise ValueError('segments must be non-empty.')
    q_cfm = _req_pos_float(airflow_cfm, 'airflow_cfm')
    eta = _req_pos_float(fan_efficiency, 'fan_efficiency')
    if eta > 1.0:
        raise ValueError(f'fan_efficiency must be in (0, 1], got {eta!r}.')
    v_lim_fpm = _req_pos_float(max_velocity_fpm, 'max_velocity_fpm')

    rho = air_density_kg_m3(air_temp_c)
    mu = air_dynamic_viscosity_pa_s(air_temp_c)
    q_m3_s = q_cfm * CFM_TO_M3_S

    seg_results: list[DuctSegmentResult] = []
    warnings: list[str] = []

    for seg in segments:
        if not isinstance(seg, DuctSegment):
            raise TypeError(f'Expected DuctSegment, got {type(seg).__name__}.')
        l_m = _req_length_mm(seg.length, f'{seg.name}.length') / 1000.0
        d1_mm = _req_length_mm(seg.diameter_or_width, f'{seg.name}.diameter_or_width')

        if seg.shape == 'round':
            dh_mm = d1_mm
            de_mm = d1_mm
            area_m2 = float(np.pi * ((d1_mm / 1000.0) ** 2) / 4.0)
        else:
            d2_mm = _req_length_mm(seg.height, f'{seg.name}.height')
            dh_mm = (2.0 * d1_mm * d2_mm) / (d1_mm + d2_mm)
            de_mm = float(equivalent_circular_diameter(seg.diameter_or_width, seg.height).to('mm').magnitude)
            area_m2 = (d1_mm / 1000.0) * (d2_mm / 1000.0)

        dh_m = dh_mm / 1000.0
        vel_m_s = q_m3_s / area_m2
        vel_fpm = vel_m_s * M_S_TO_FPM
        vp_pa = 0.5 * rho * (vel_m_s ** 2)
        re = (rho * vel_m_s * dh_m) / mu
        f_darcy = haaland_friction_factor(re, (seg.roughness_mm / 1000.0) / dh_m)

        major_pa = f_darcy * (l_m / dh_m) * vp_pa
        k_sum = float(sum(seg.fitting_loss_coeffs))
        minor_pa = k_sum * vp_pa
        total_pa = major_pa + minor_pa
        high_v = vel_fpm > v_lim_fpm
        if high_v:
            warnings.append(
                f"Segment '{seg.name}' velocity {vel_fpm:.1f} FPM exceeds acoustic limit {v_lim_fpm:.1f} FPM."
            )

        seg_results.append(DuctSegmentResult(
            name=seg.name, shape=seg.shape, length_m=l_m, area_m2=area_m2,
            hydraulic_diameter_mm=dh_mm, equivalent_diameter_mm=de_mm,
            velocity_m_s=vel_m_s, velocity_fpm=vel_fpm, velocity_pressure_pa=vp_pa,
            reynolds_number=re, friction_factor=f_darcy,
            major_loss_pa=major_pa, minor_loss_pa=minor_pa,
            total_loss_pa=total_pa, total_loss_in_wc=total_pa * PA_TO_IN_WC,
            friction_rate_pa_per_m=major_pa / l_m, high_velocity_warning=high_v,
        ))

    tot_major = sum(s.major_loss_pa for s in seg_results)
    tot_minor = sum(s.minor_loss_pa for s in seg_results)
    tot_static = tot_major + tot_minor
    max_v_m_s = max(s.velocity_m_s for s in seg_results)
    max_v_fpm = max(s.velocity_fpm for s in seg_results)
    air_power_w = q_m3_s * tot_static
    shaft_power_w = air_power_w / eta

    return HVACDuctRunResult(
        airflow_cfm=q_cfm, airflow_m3_s=q_m3_s, air_temp_c=float(air_temp_c),
        air_density_kg_m3=rho, air_viscosity_pa_s=mu,
        segments=tuple(seg_results),
        total_major_loss_pa=tot_major, total_minor_loss_pa=tot_minor,
        total_static_pressure_pa=tot_static,
        total_static_pressure_in_wc=tot_static * PA_TO_IN_WC,
        max_velocity_m_s=max_v_m_s, max_velocity_fpm=max_v_fpm,
        max_velocity_limit_fpm=v_lim_fpm, fan_efficiency=eta,
        fan_air_power_w=air_power_w, fan_shaft_power_w=shaft_power_w,
        warnings=tuple(warnings),
    )


__all__ = [
    'P_ATM_PA',
    'R_AIR_J_KG_K',
    'CFM_TO_M3_S',
    'M_S_TO_FPM',
    'PA_TO_IN_WC',
    'air_density_kg_m3',
    'air_dynamic_viscosity_pa_s',
    'haaland_friction_factor',
    'equivalent_circular_diameter',
    'DuctSegment',
    'DuctSegmentResult',
    'HVACDuctRunResult',
    'analyze_hvac_duct_run',
]
