"""Hertzian Elastic Contact Mechanics Engine.

Pure-Python (zero OCC/Qt/gmsh imports) analytical Hertz contact solutions for:

- Spherical point contact (:func:`analyze_sphere_contact`): sphere-on-sphere,
  sphere-on-flat (``radius_2=None``), and sphere-in-concave-socket/race
  (negative ``radius_2`` with ``|radius_2| > radius_1``).
- Cylindrical line contact (:func:`analyze_cylinder_contact`): cylinder-on-cylinder,
  cylinder-on-flat (``radius_2=None``), and cylinder-in-concave-bore.

All dimensional inputs enforce strict Pint length Quantities (``mm``, ``inch``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'HertzContactResult',
    'analyze_sphere_contact',
    'analyze_cylinder_contact',
]


def _require_len_mm(val: Any, name: str, *, allow_negative: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 10.0 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_negative:
        if mag == 0.0:
            raise ValueError(f'{name} must be non-zero, got 0.0 mm.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be strictly positive, got {mag!r} mm.')
    return mag


def _require_pos_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


def _require_poisson(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a number in [0, 0.5), got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or not (0.0 <= out < 0.5):
        raise ValueError(f'{name} must lie in [0.0, 0.5), got {val!r}.')
    return out


def _effective_modulus_mpa(e1_gpa: float, nu1: float, e2_gpa: float, nu2: float) -> float:
    e1 = _require_pos_float(e1_gpa, 'e1_gpa') * 1000.0
    e2 = _require_pos_float(e2_gpa, 'e2_gpa') * 1000.0
    v1 = _require_poisson(nu1, 'nu1')
    v2 = _require_poisson(nu2, 'nu2')
    inv_e = ((1.0 - v1 * v1) / e1) + ((1.0 - v2 * v2) / e2)
    return 1.0 / inv_e


def _effective_radius_mm(r1_mm: float, r2_raw: Any, prefix: str) -> tuple[float, str]:
    if r2_raw is None:
        return r1_mm, f'{prefix}_flat'
    r2_mm = _require_len_mm(r2_raw, 'radius_2', allow_negative=True)
    if r2_mm > 0.0:
        return (r1_mm * r2_mm) / (r1_mm + r2_mm), f'{prefix}_{prefix}'
    if abs(r2_mm) <= r1_mm:
        raise ValueError(
            f'Concave |radius_2| ({abs(r2_mm):.4f} mm) must strictly exceed '
            f'radius_1 ({r1_mm:.4f} mm).'
        )
    inv_r = (1.0 / r1_mm) + (1.0 / r2_mm)
    return 1.0 / inv_r, f'{prefix}_concave'


@dataclass(frozen=True)
class HertzContactResult:
    """Analytical Hertzian contact stress, subsurface shear, and deflection result."""

    geometry: str
    effective_radius_mm: float
    effective_modulus_mpa: float
    contact_half_dimension_mm: float
    max_contact_pressure_mpa: float
    mean_contact_pressure_mpa: float
    max_subsurface_shear_mpa: float
    subsurface_shear_depth_mm: float
    approach_deflection_mm: float
    safety_factor: float | None

    def to_dict(self) -> dict[str, Any]:
        return {
            'geometry': self.geometry,
            'effective_radius_mm': round(self.effective_radius_mm, 6),
            'effective_modulus_mpa': round(self.effective_modulus_mpa, 4),
            'contact_half_dimension_mm': round(self.contact_half_dimension_mm, 6),
            'max_contact_pressure_mpa': round(self.max_contact_pressure_mpa, 4),
            'mean_contact_pressure_mpa': round(self.mean_contact_pressure_mpa, 4),
            'max_subsurface_shear_mpa': round(self.max_subsurface_shear_mpa, 4),
            'subsurface_shear_depth_mm': round(self.subsurface_shear_depth_mm, 6),
            'approach_deflection_mm': round(self.approach_deflection_mm, 6),
            'safety_factor': (
                round(self.safety_factor, 4) if self.safety_factor is not None else None
            ),
        }


def analyze_sphere_contact(
    radius_1: Any,
    radius_2: Any,
    load_n: float,
    e1_gpa: float = 207.0,
    nu1: float = 0.3,
    e2_gpa: float = 207.0,
    nu2: float = 0.3,
    allowable_contact_mpa: float | None = None,
) -> HertzContactResult:
    """Compute exact Hertzian point-contact stresses and deflection for two spheres.

    Pass ``radius_2=None`` for sphere-on-flat contact, or a negative Pint length
    Quantity with ``|radius_2| > radius_1`` for a sphere in a concave socket/race.
    """
    r1_mm = _require_len_mm(radius_1, 'radius_1', allow_negative=False)
    r_eff, geom = _effective_radius_mm(r1_mm, radius_2, 'sphere')
    f_n = _require_pos_float(load_n, 'load_n')
    e_star = _effective_modulus_mpa(e1_gpa, nu1, e2_gpa, nu2)
    allow = (
        _require_pos_float(allowable_contact_mpa, 'allowable_contact_mpa')
        if allowable_contact_mpa is not None
        else None
    )

    a_mm = ((3.0 * f_n * r_eff) / (4.0 * e_star)) ** (1.0 / 3.0)
    p_max = (3.0 * f_n) / (2.0 * math.pi * a_mm * a_mm)
    p_mean = (2.0 / 3.0) * p_max
    tau_max = 0.31 * p_max
    z_shear = 0.48 * a_mm
    delta_mm = (a_mm * a_mm) / r_eff
    sf = (allow / p_max) if allow is not None else None

    return HertzContactResult(
        geometry=geom,
        effective_radius_mm=r_eff,
        effective_modulus_mpa=e_star,
        contact_half_dimension_mm=a_mm,
        max_contact_pressure_mpa=p_max,
        mean_contact_pressure_mpa=p_mean,
        max_subsurface_shear_mpa=tau_max,
        subsurface_shear_depth_mm=z_shear,
        approach_deflection_mm=delta_mm,
        safety_factor=sf,
    )


def analyze_cylinder_contact(
    radius_1: Any,
    radius_2: Any,
    contact_length: Any,
    load_n: float,
    e1_gpa: float = 207.0,
    nu1: float = 0.3,
    e2_gpa: float = 207.0,
    nu2: float = 0.3,
    allowable_contact_mpa: float | None = None,
) -> HertzContactResult:
    """Compute exact Hertzian line-contact stresses and deflection for parallel cylinders.

    Pass ``radius_2=None`` for cylinder-on-flat contact, or a negative Pint length
    Quantity with ``|radius_2| > radius_1`` for a cylinder inside a concave bore.
    """
    r1_mm = _require_len_mm(radius_1, 'radius_1', allow_negative=False)
    r_eff, geom = _effective_radius_mm(r1_mm, radius_2, 'cylinder')
    length_mm = _require_len_mm(contact_length, 'contact_length', allow_negative=False)
    f_n = _require_pos_float(load_n, 'load_n')
    e_star = _effective_modulus_mpa(e1_gpa, nu1, e2_gpa, nu2)
    allow = (
        _require_pos_float(allowable_contact_mpa, 'allowable_contact_mpa')
        if allowable_contact_mpa is not None
        else None
    )

    b_mm = math.sqrt((4.0 * f_n * r_eff) / (math.pi * length_mm * e_star))
    p_max = (2.0 * f_n) / (math.pi * b_mm * length_mm)
    p_mean = (math.pi / 4.0) * p_max
    tau_max = 0.30 * p_max
    z_shear = 0.78 * b_mm
    ratio = max((4.0 * r_eff) / b_mm, math.e ** 0.5)
    delta_mm = ((2.0 * f_n) / (math.pi * length_mm * e_star)) * (math.log(ratio) - 0.5)
    sf = (allow / p_max) if allow is not None else None

    return HertzContactResult(
        geometry=geom,
        effective_radius_mm=r_eff,
        effective_modulus_mpa=e_star,
        contact_half_dimension_mm=b_mm,
        max_contact_pressure_mpa=p_max,
        mean_contact_pressure_mpa=p_mean,
        max_subsurface_shear_mpa=tau_max,
        subsurface_shear_depth_mm=z_shear,
        approach_deflection_mm=delta_mm,
        safety_factor=sf,
    )
