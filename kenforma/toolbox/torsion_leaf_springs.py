"""Helical Torsion & Multi-Leaf Spring Design Engine.

Pure-Python (zero OCC/Qt imports) Shigley / SAE spring analysis:

- :func:`design_torsion_spring`: helical torsion spring index ``C``, Wahl
  inner-fiber bending stress factor ``K_i``, equivalent coils ``N_e``
  including end-arm compliance, angular spring rate ``k_theta`` (N*m/deg),
  angular deflection (deg), max bending stress (MPa), coil diameter reduction
  under wind-up, and static yield safety factor.
- :func:`design_multi_leaf_spring`: semi-elliptic multi-leaf spring with
  ``n_full_leaves`` full-length and ``n_graduated_leaves`` graduated leaves,
  computing bending stress, central deflection, spring rate (N/mm), and
  safety factor.

All dimensional inputs enforce strict Pint length Quantities (``mm``, ``inch``).
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

__all__ = [
    'TorsionSpringResult',
    'design_torsion_spring',
    'LeafSpringResult',
    'design_multi_leaf_spring',
]


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = False) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(
            f'{name} must be a length Quantity (e.g. 2.5 * mm), got {type(val).__name__}.'
        )
    if not val.check('[length]'):
        raise TypeError(
            f'{name} must have [length] dimensionality, got {val.dimensionality}.'
        )
    mag = float(val.to('mm').magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if allow_zero:
        if mag < 0.0:
            raise ValueError(f'{name} must be >= 0 mm, got {mag!r}.')
    else:
        if mag <= 0.0:
            raise ValueError(f'{name} must be > 0 mm, got {mag!r}.')
    return mag


def _req_pos_float(val: Any, name: str) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(val).__name__}.')
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


def _req_int(val: Any, name: str, minimum: int) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class TorsionSpringResult:
    """Helical torsion spring rate, deflection, inner-fiber stress, and wind-up result."""

    wire_diameter_mm: float
    mean_diameter_mm: float
    active_coils: float
    equivalent_coils: float
    spring_index_c: float
    wahl_factor_ki: float
    angular_rate_nm_per_deg: float
    angular_deflection_deg: float
    max_bending_stress_mpa: float
    loaded_mean_diameter_mm: float
    coil_diameter_reduction_mm: float
    safety_factor: float
    passes: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'wire_diameter_mm': round(self.wire_diameter_mm, 4),
            'mean_diameter_mm': round(self.mean_diameter_mm, 4),
            'active_coils': round(self.active_coils, 4),
            'equivalent_coils': round(self.equivalent_coils, 4),
            'spring_index_c': round(self.spring_index_c, 4),
            'wahl_factor_ki': round(self.wahl_factor_ki, 6),
            'angular_rate_nm_per_deg': round(self.angular_rate_nm_per_deg, 6),
            'angular_deflection_deg': round(self.angular_deflection_deg, 4),
            'max_bending_stress_mpa': round(self.max_bending_stress_mpa, 4),
            'loaded_mean_diameter_mm': round(self.loaded_mean_diameter_mm, 4),
            'coil_diameter_reduction_mm': round(self.coil_diameter_reduction_mm, 6),
            'safety_factor': round(self.safety_factor, 4),
            'passes': self.passes,
        }


def design_torsion_spring(
    wire_diameter: Any,
    mean_diameter: Any,
    active_coils: float,
    torque_nm: float,
    elastic_modulus_gpa: float = 207.0,
    yield_mpa: float = 1200.0,
    arm1_length: Any = None,
    arm2_length: Any = None,
) -> TorsionSpringResult:
    """Design and analyze a round-wire helical torsion spring under closing torque."""
    d_mm = _req_len_mm(wire_diameter, 'wire_diameter')
    d_mean = _req_len_mm(mean_diameter, 'mean_diameter')
    n_a = _req_pos_float(active_coils, 'active_coils')
    t_nm = _req_pos_float(torque_nm, 'torque_nm')
    e_mpa = _req_pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1000.0
    sy_mpa = _req_pos_float(yield_mpa, 'yield_mpa')
    l1_mm = 0.0 if arm1_length is None else _req_len_mm(arm1_length, 'arm1_length', allow_zero=True)
    l2_mm = 0.0 if arm2_length is None else _req_len_mm(arm2_length, 'arm2_length', allow_zero=True)

    c_idx = d_mean / d_mm
    if c_idx <= 1.5:
        raise ValueError(f'Spring index C = D/d ({c_idx:.3f}) must be > 1.5.')

    # Shigley Eq. 10-43 inner-fiber curvature factor
    k_i = (4.0 * c_idx * c_idx - c_idx - 1.0) / (4.0 * c_idx * (c_idx - 1.0))
    # Equivalent coils including straight end arms (Shigley Eq. 10-46)
    n_e = n_a + (l1_mm + l2_mm) / (3.0 * math.pi * d_mean)

    m_nmm = t_nm * 1000.0
    theta_rad = (64.0 * m_nmm * d_mean * n_e) / (e_mpa * (d_mm ** 4))
    theta_deg = math.degrees(theta_rad)
    theta_rev = theta_rad / (2.0 * math.pi)

    k_theta_nm_deg = t_nm / theta_deg
    sigma_max = k_i * (32.0 * m_nmm) / (math.pi * (d_mm ** 3))

    d_loaded = d_mean * (n_a / (n_a + theta_rev))
    d_red = d_mean - d_loaded
    sf = sy_mpa / sigma_max

    return TorsionSpringResult(
        wire_diameter_mm=d_mm,
        mean_diameter_mm=d_mean,
        active_coils=n_a,
        equivalent_coils=n_e,
        spring_index_c=c_idx,
        wahl_factor_ki=k_i,
        angular_rate_nm_per_deg=k_theta_nm_deg,
        angular_deflection_deg=theta_deg,
        max_bending_stress_mpa=sigma_max,
        loaded_mean_diameter_mm=d_loaded,
        coil_diameter_reduction_mm=d_red,
        safety_factor=sf,
        passes=sigma_max <= sy_mpa,
    )


@dataclass(frozen=True)
class LeafSpringResult:
    """Semi-elliptic multi-leaf spring stress, central deflection, and rate result."""

    span_mm: float
    leaf_width_mm: float
    leaf_thickness_mm: float
    n_full_leaves: int
    n_graduated_leaves: int
    total_leaves: int
    central_load_n: float
    max_bending_stress_mpa: float
    central_deflection_mm: float
    spring_rate_n_per_mm: float
    safety_factor: float
    passes: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'span_mm': round(self.span_mm, 4),
            'leaf_width_mm': round(self.leaf_width_mm, 4),
            'leaf_thickness_mm': round(self.leaf_thickness_mm, 4),
            'n_full_leaves': self.n_full_leaves,
            'n_graduated_leaves': self.n_graduated_leaves,
            'total_leaves': self.total_leaves,
            'central_load_n': round(self.central_load_n, 4),
            'max_bending_stress_mpa': round(self.max_bending_stress_mpa, 4),
            'central_deflection_mm': round(self.central_deflection_mm, 4),
            'spring_rate_n_per_mm': round(self.spring_rate_n_per_mm, 4),
            'safety_factor': round(self.safety_factor, 4),
            'passes': self.passes,
        }


def design_multi_leaf_spring(
    span: Any,
    leaf_width: Any,
    leaf_thickness: Any,
    n_full_leaves: int,
    n_graduated_leaves: int,
    central_load_n: float,
    elastic_modulus_gpa: float = 207.0,
    yield_mpa: float = 1100.0,
) -> LeafSpringResult:
    """Design and analyze a semi-elliptic multi-leaf spring under central load."""
    span_mm = _req_len_mm(span, 'span')
    b_mm = _req_len_mm(leaf_width, 'leaf_width')
    t_mm = _req_len_mm(leaf_thickness, 'leaf_thickness')
    n_f = _req_int(n_full_leaves, 'n_full_leaves', 1)
    n_g = _req_int(n_graduated_leaves, 'n_graduated_leaves', 0)
    f_n = _req_pos_float(central_load_n, 'central_load_n')
    e_mpa = _req_pos_float(elastic_modulus_gpa, 'elastic_modulus_gpa') * 1000.0
    sy_mpa = _req_pos_float(yield_mpa, 'yield_mpa')

    half_span = 0.5 * span_mm
    half_load = 0.5 * f_n
    eff_denom = float(3 * n_f + 2 * n_g)

    sigma_max = (18.0 * half_load * half_span) / (b_mm * (t_mm ** 2) * eff_denom)
    delta_mm = (12.0 * half_load * (half_span ** 3)) / (e_mpa * b_mm * (t_mm ** 3) * eff_denom)
    rate_n_mm = f_n / delta_mm
    sf = sy_mpa / sigma_max

    return LeafSpringResult(
        span_mm=span_mm,
        leaf_width_mm=b_mm,
        leaf_thickness_mm=t_mm,
        n_full_leaves=n_f,
        n_graduated_leaves=n_g,
        total_leaves=n_f + n_g,
        central_load_n=f_n,
        max_bending_stress_mpa=sigma_max,
        central_deflection_mm=delta_mm,
        spring_rate_n_per_mm=rate_n_mm,
        safety_factor=sf,
        passes=sigma_max <= sy_mpa,
    )
