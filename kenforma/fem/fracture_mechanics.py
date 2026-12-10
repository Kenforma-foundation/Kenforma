"""FEM v7: Linear Elastic Fracture Mechanics (LEFM) & Paris Law Crack-Growth Engine.

Pure Python + NumPy — ZERO OCC, PyQt6, OpenGL, or gmsh imports.
Provides:
1. :class:`FractureMaterialSpec` & :data:`FRACTURE_PRESETS`
2. :class:`SIFResult` & :func:`compute_stress_intensity_factor` — Tada/Feddersen
   finite-width geometry factor ``Y(a/W)``, Mode-I ``K_I`` (MPa·√m), fracture
   safety factor ``K_IC / K_I``, and critical crack length ``a_crit``.
3. :class:`ParisLifeResult` & :func:`integrate_paris_crack_growth` — numerical
   quadrature of ``dN = da / (C * (Delta_K)^m)`` yielding cycles to failure
   and half-life inspection crack size.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'FRACTURE_PRESETS',
    'FractureMaterialSpec',
    'ParisLifeResult',
    'SIFResult',
    'VALID_CRACK_GEOMETRIES',
    'compute_stress_intensity_factor',
    'integrate_paris_crack_growth',
]

VALID_CRACK_GEOMETRIES = ('edge_crack', 'center_crack', 'semi_elliptical')


def _req_pos_len_m(val: Any, name: str) -> float:
    """Validate a strictly positive finite Pint length Quantity and return metres."""
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}.'
        )
    try:
        out = float(val.to('m').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


@dataclass(frozen=True)
class FractureMaterialSpec:
    """LEFM fracture toughness and Paris fatigue crack-growth material constants."""

    name: str
    k_ic_mpa_sqrt_m: float
    paris_c: float  # m/cycle per (MPa*sqrt(m))^m
    paris_m: float
    yield_mpa: float

    def __post_init__(self) -> None:
        for field_name, val in (
            ('k_ic_mpa_sqrt_m', self.k_ic_mpa_sqrt_m),
            ('paris_c', self.paris_c),
            ('paris_m', self.paris_m),
            ('yield_mpa', self.yield_mpa),
        ):
            if not math.isfinite(val) or val <= 0.0:
                raise ValueError(f'{field_name} must be finite and > 0, got {val!r}.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'k_ic_mpa_sqrt_m': round(self.k_ic_mpa_sqrt_m, 4),
            'paris_c': self.paris_c,
            'paris_m': round(self.paris_m, 4),
            'yield_mpa': round(self.yield_mpa, 4),
        }


FRACTURE_PRESETS: dict[str, FractureMaterialSpec] = {
    'aluminum_7075_t6': FractureMaterialSpec(
        name='aluminum_7075_t6',
        k_ic_mpa_sqrt_m=29.0,
        paris_c=2.7e-11,
        paris_m=3.7,
        yield_mpa=503.0,
    ),
    'steel_4340': FractureMaterialSpec(
        name='steel_4340',
        k_ic_mpa_sqrt_m=50.0,
        paris_c=6.9e-12,
        paris_m=3.0,
        yield_mpa=1300.0,
    ),
    'titanium_ti6al4v': FractureMaterialSpec(
        name='titanium_ti6al4v',
        k_ic_mpa_sqrt_m=75.0,
        paris_c=1.0e-11,
        paris_m=3.2,
        yield_mpa=880.0,
    ),
}


def _resolve_material(material: str | FractureMaterialSpec) -> FractureMaterialSpec:
    if isinstance(material, FractureMaterialSpec):
        return material
    key = str(material).strip().lower()
    if key not in FRACTURE_PRESETS:
        supported = ', '.join(sorted(FRACTURE_PRESETS))
        raise ValueError(f'Unknown fracture material {material!r}. Supported: {supported}.')
    return FRACTURE_PRESETS[key]


def _max_crack_m(plate_width_m: float, geometry: str) -> float:
    return 0.475 * plate_width_m if geometry == 'center_crack' else 0.95 * plate_width_m


def _geometry_factor(a_m: float, w_m: float, geometry: str) -> float:
    """Return finite-width LEFM geometry factor ``Y(a/W)``."""
    if geometry not in VALID_CRACK_GEOMETRIES:
        raise ValueError(
            f'geometry must be one of {VALID_CRACK_GEOMETRIES}, got {geometry!r}.'
        )
    if a_m >= _max_crack_m(w_m, geometry):
        raise ValueError(
            f'crack_length ({a_m * 1000.0:.3f} mm) exceeds valid finite-width '
            f'limit for {geometry} in plate_width ({w_m * 1000.0:.3f} mm).'
        )
    xi = a_m / w_m
    if geometry == 'edge_crack':
        # Tada / Brown-Srawley single-edge-cracked plate in tension (Y(0) = 1.1215)
        return (
            1.1215
            - 0.231 * xi
            + 10.55 * (xi ** 2)
            - 21.72 * (xi ** 3)
            + 30.39 * (xi ** 4)
        )
    if geometry == 'center_crack':
        # Feddersen secant finite-width correction for half-crack a in width W (Y(0) = 1.0)
        return math.sqrt(1.0 / math.cos(math.pi * xi))
    # Semi-elliptical surface flaw (a/c = 1 circular front)
    return (1.1215 / (0.5 * math.pi)) * (1.0 + 0.12 * ((1.0 - xi) ** 2)) / math.sqrt(
        max(1.0 - xi * xi, 1e-6)
    )


def _solve_critical_crack_m(
    stress_mpa: float,
    w_m: float,
    geometry: str,
    k_ic: float,
) -> float:
    """Bisect for finite-width critical crack length ``a_crit`` where ``K_I = K_IC``."""
    a_hi = _max_crack_m(w_m, geometry) * 0.999
    k_hi = _geometry_factor(a_hi, w_m, geometry) * stress_mpa * math.sqrt(math.pi * a_hi)
    if k_hi <= k_ic:
        return a_hi
    a_lo = 1e-12
    for _ in range(80):
        a_mid = 0.5 * (a_lo + a_hi)
        k_mid = _geometry_factor(a_mid, w_m, geometry) * stress_mpa * math.sqrt(math.pi * a_mid)
        if k_mid < k_ic:
            a_lo = a_mid
        else:
            a_hi = a_mid
    return 0.5 * (a_lo + a_hi)


@dataclass(frozen=True)
class SIFResult:
    """Mode-I Stress Intensity Factor (LEFM) analysis result."""

    material: str
    geometry: str
    stress_mpa: float
    crack_length_mm: float
    plate_width_mm: float
    geometry_factor_y: float
    k_i_mpa_sqrt_m: float
    k_ic_mpa_sqrt_m: float
    safety_factor: float
    critical_crack_mm: float
    safe: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'geometry': self.geometry,
            'stress_mpa': round(self.stress_mpa, 4),
            'crack_length_mm': round(self.crack_length_mm, 4),
            'plate_width_mm': round(self.plate_width_mm, 4),
            'geometry_factor_y': round(self.geometry_factor_y, 6),
            'k_i_mpa_sqrt_m': round(self.k_i_mpa_sqrt_m, 4),
            'k_ic_mpa_sqrt_m': round(self.k_ic_mpa_sqrt_m, 4),
            'safety_factor': round(self.safety_factor, 4),
            'critical_crack_mm': round(self.critical_crack_mm, 4),
            'safe': self.safe,
        }


def compute_stress_intensity_factor(
    stress_mpa: float,
    crack_length: Any,
    plate_width: Any,
    geometry: str = 'edge_crack',
    material: str | FractureMaterialSpec = 'steel_4340',
) -> SIFResult:
    """Compute Mode-I ``K_I``, finite-width ``Y(a/W)``, safety factor, and ``a_crit``."""
    if not math.isfinite(stress_mpa) or stress_mpa <= 0.0:
        raise ValueError(f'stress_mpa must be finite and > 0, got {stress_mpa!r}.')
    a_m = _req_pos_len_m(crack_length, 'crack_length')
    w_m = _req_pos_len_m(plate_width, 'plate_width')
    mat = _resolve_material(material)

    y_val = _geometry_factor(a_m, w_m, geometry)
    k_i = y_val * float(stress_mpa) * math.sqrt(math.pi * a_m)
    sf = mat.k_ic_mpa_sqrt_m / k_i
    a_crit_m = _solve_critical_crack_m(float(stress_mpa), w_m, geometry, mat.k_ic_mpa_sqrt_m)

    return SIFResult(
        material=mat.name,
        geometry=geometry,
        stress_mpa=float(stress_mpa),
        crack_length_mm=a_m * 1000.0,
        plate_width_mm=w_m * 1000.0,
        geometry_factor_y=y_val,
        k_i_mpa_sqrt_m=k_i,
        k_ic_mpa_sqrt_m=mat.k_ic_mpa_sqrt_m,
        safety_factor=sf,
        critical_crack_mm=a_crit_m * 1000.0,
        safe=k_i < mat.k_ic_mpa_sqrt_m,
    )


@dataclass(frozen=True)
class ParisLifeResult:
    """Paris law fatigue crack-growth integration result."""

    material: str
    geometry: str
    initial_crack_mm: float
    final_crack_mm: float
    delta_stress_mpa: float
    plate_width_mm: float
    cycles_to_failure: float
    half_life_crack_mm: float
    initial_delta_k_mpa_sqrt_m: float
    final_delta_k_mpa_sqrt_m: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'geometry': self.geometry,
            'initial_crack_mm': round(self.initial_crack_mm, 4),
            'final_crack_mm': round(self.final_crack_mm, 4),
            'delta_stress_mpa': round(self.delta_stress_mpa, 4),
            'plate_width_mm': round(self.plate_width_mm, 4),
            'cycles_to_failure': round(self.cycles_to_failure, 2),
            'half_life_crack_mm': round(self.half_life_crack_mm, 4),
            'initial_delta_k_mpa_sqrt_m': round(self.initial_delta_k_mpa_sqrt_m, 4),
            'final_delta_k_mpa_sqrt_m': round(self.final_delta_k_mpa_sqrt_m, 4),
        }


def integrate_paris_crack_growth(
    initial_crack: Any,
    final_crack: Any,
    delta_stress_mpa: float,
    plate_width: Any,
    geometry: str = 'edge_crack',
    material: str | FractureMaterialSpec = 'steel_4340',
    steps: int = 200,
) -> ParisLifeResult:
    """Numerically integrate ``dN = da / (C * (Delta_K)^m)`` from ``a_i`` to ``a_f``."""
    a_i = _req_pos_len_m(initial_crack, 'initial_crack')
    a_f = _req_pos_len_m(final_crack, 'final_crack')
    w_m = _req_pos_len_m(plate_width, 'plate_width')
    if not math.isfinite(delta_stress_mpa) or delta_stress_mpa <= 0.0:
        raise ValueError(f'delta_stress_mpa must be finite and > 0, got {delta_stress_mpa!r}.')
    if a_f <= a_i:
        raise ValueError('final_crack must be strictly greater than initial_crack.')
    if isinstance(steps, bool) or not isinstance(steps, int) or steps < 4:
        raise ValueError(f'steps must be an integer >= 4, got {steps!r}.')

    mat = _resolve_material(material)
    a_grid = np.linspace(a_i, a_f, steps + 1, dtype=float)
    dk_grid = np.array(
        [
            _geometry_factor(float(a), w_m, geometry)
            * float(delta_stress_mpa)
            * math.sqrt(math.pi * float(a))
            for a in a_grid
        ],
        dtype=float,
    )
    integrand = 1.0 / (mat.paris_c * (dk_grid ** mat.paris_m))
    da = np.diff(a_grid)
    dn = 0.5 * (integrand[:-1] + integrand[1:]) * da
    cum_n = np.concatenate([[0.0], np.cumsum(dn)])
    total_n = float(cum_n[-1])
    half_a_m = float(np.interp(0.5 * total_n, cum_n, a_grid))

    return ParisLifeResult(
        material=mat.name,
        geometry=geometry,
        initial_crack_mm=a_i * 1000.0,
        final_crack_mm=a_f * 1000.0,
        delta_stress_mpa=float(delta_stress_mpa),
        plate_width_mm=w_m * 1000.0,
        cycles_to_failure=total_n,
        half_life_crack_mm=half_a_m * 1000.0,
        initial_delta_k_mpa_sqrt_m=float(dk_grid[0]),
        final_delta_k_mpa_sqrt_m=float(dk_grid[-1]),
    )
