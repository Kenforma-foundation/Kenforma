"""
kenforma.tolerance.iso286_fits
==============================
ISO 286-1 limits & fits engine (diameter steps 3..500 mm, IT5..IT11,
standard hole/shaft fundamental deviations) and Lamé interference
press-fit interface pressure / torque calculator.

Pure Python — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

import pint

from kenforma.units import mm

# ISO 286-1 standard diameter steps (d_min_excl, d_max_incl) in mm
_DIAMETER_STEPS: tuple[tuple[float, float], ...] = (
    (3.0, 6.0),
    (6.0, 10.0),
    (10.0, 18.0),
    (18.0, 30.0),
    (30.0, 50.0),
    (50.0, 80.0),
    (80.0, 120.0),
    (120.0, 180.0),
    (180.0, 250.0),
    (250.0, 315.0),
    (315.0, 400.0),
    (400.0, 500.0),
)

# Exact ISO 286-1 standard IT grade values (um) per diameter step
_IT_TABLE_UM: dict[int, tuple[int, ...]] = {
    5: (5, 6, 8, 9, 11, 13, 15, 18, 20, 23, 25, 27),
    6: (8, 9, 11, 13, 16, 19, 22, 25, 29, 32, 36, 40),
    7: (12, 15, 18, 21, 25, 30, 35, 40, 46, 52, 57, 63),
    8: (18, 22, 27, 33, 39, 46, 54, 63, 72, 81, 89, 97),
    9: (30, 36, 43, 52, 62, 74, 87, 100, 115, 130, 140, 155),
    10: (48, 58, 70, 84, 100, 120, 140, 160, 185, 210, 230, 250),
    11: (75, 90, 110, 130, 160, 190, 220, 250, 290, 320, 360, 400),
}

# Shaft fundamental deviations (um): upper deviation `es` for e/f/g/h, lower `ei` for k/m/n/p/s
_SHAFT_ES_UM: dict[str, tuple[int, ...]] = {
    'e': (-20, -25, -32, -40, -50, -60, -72, -85, -100, -110, -125, -135),
    'f': (-10, -13, -16, -20, -25, -30, -36, -43, -50, -56, -62, -68),
    'g': (-4, -5, -6, -7, -9, -10, -12, -14, -15, -17, -18, -20),
    'h': (0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
}

_SHAFT_EI_UM: dict[str, tuple[int, ...]] = {
    'k': (1, 1, 1, 2, 2, 2, 3, 3, 4, 4, 4, 5),
    'm': (4, 6, 7, 8, 9, 11, 13, 15, 17, 20, 21, 23),
    'n': (8, 10, 12, 15, 17, 20, 23, 27, 31, 34, 37, 40),
    'p': (12, 15, 18, 22, 26, 32, 37, 43, 50, 56, 62, 68),
    's': (19, 23, 28, 35, 43, 53, 71, 85, 113, 140, 170, 210),
}

_HOLE_SYMBOLS = frozenset({'H', 'G', 'F', 'JS', 'K', 'N', 'P'})
_SHAFT_SYMBOLS = frozenset({'h', 'g', 'f', 'e', 'js', 'k', 'm', 'n', 'p', 's'})
_SPEC_RE = re.compile(r'^([A-Za-z]+)(\d+)$')


def _require_length_mm(val, name: str) -> float:
    if not isinstance(val, pint.Quantity):
        raise TypeError(
            f'{name} requires a Pint length Quantity (e.g. 25.0 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to(mm).magnitude)
    except pint.DimensionalityError as exc:
        raise TypeError(f'{name} requires a length Quantity, got {val.dimensionality}.') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _diameter_step_index(d_mm: float) -> tuple[int, float]:
    """Return ``(step_index, geometric_mean_D_mm)`` for ``d_mm`` in ``(3, 500]``."""
    if d_mm < 3.0 or d_mm > 500.0:
        raise ValueError(
            f'nominal_diameter ({d_mm:g} mm) outside ISO 286-1 range [3, 500] mm.'
        )
    for idx, (lo, hi) in enumerate(_DIAMETER_STEPS):
        if (idx == 0 and d_mm <= hi) or (lo < d_mm <= hi):
            return idx, math.sqrt(lo * hi)
    raise ValueError(f'nominal_diameter ({d_mm:g} mm) outside ISO 286-1 range.')


def standard_tolerance_factor_um(d_mm: float) -> float:
    """ISO 286-1 standard tolerance unit ``i = 0.45 * D^(1/3) + 0.001 * D`` (um)."""
    _, d_geom = _diameter_step_index(d_mm)
    return 0.45 * (d_geom ** (1.0 / 3.0)) + 0.001 * d_geom


def _parse_spec(spec: str, *, is_hole: bool) -> tuple[str, int]:
    m = _SPEC_RE.match(str(spec).strip())
    if not m:
        raise ValueError(f'Invalid ISO 286 tolerance specification: {spec!r}.')
    sym, grade_s = m.group(1), m.group(2)
    grade = int(grade_s)
    if grade not in _IT_TABLE_UM:
        raise ValueError(
            f'Unsupported IT grade IT{grade} in {spec!r}; supported: IT5..IT11.'
        )
    if is_hole:
        if sym not in _HOLE_SYMBOLS:
            raise ValueError(
                f'Unsupported hole symbol {sym!r} in {spec!r}; '
                f'expected one of {sorted(_HOLE_SYMBOLS)}.'
            )
    else:
        if sym not in _SHAFT_SYMBOLS:
            raise ValueError(
                f'Unsupported shaft symbol {sym!r} in {spec!r}; '
                f'expected one of {sorted(_SHAFT_SYMBOLS)}.'
            )
    return sym, grade


def _hole_deviations_um(step_idx: int, sym: str, grade: int) -> tuple[float, float]:
    """Return ``(upper_ES_um, lower_EI_um)`` for a hole tolerance class."""
    it = float(_IT_TABLE_UM[grade][step_idx])
    if sym == 'H':
        return (it, 0.0)
    if sym == 'JS':
        return (0.5 * it, -0.5 * it)
    if sym in ('G', 'F'):
        ei = float(-_SHAFT_ES_UM[sym.lower()][step_idx])
        return (ei + it, ei)
    # K, N, P: upper deviation ES = -ei_shaft
    es = float(-_SHAFT_EI_UM[sym.lower()][step_idx])
    return (es, es - it)


def _shaft_deviations_um(step_idx: int, sym: str, grade: int) -> tuple[float, float]:
    """Return ``(upper_es_um, lower_ei_um)`` for a shaft tolerance class."""
    it = float(_IT_TABLE_UM[grade][step_idx])
    if sym == 'js':
        return (0.5 * it, -0.5 * it)
    if sym in _SHAFT_ES_UM:
        es = float(_SHAFT_ES_UM[sym][step_idx])
        return (es, es - it)
    ei = float(_SHAFT_EI_UM[sym][step_idx])
    return (ei + it, ei)


@dataclass(frozen=True)
class ISO286FitResult:
    """ISO 286-1 hole-shaft fit calculation summary."""

    nominal_diameter_mm: float
    hole_spec: str
    shaft_spec: str
    tolerance_factor_i_um: float
    hole_upper_um: float
    hole_lower_um: float
    shaft_upper_um: float
    shaft_lower_um: float
    hole_min_mm: float
    hole_max_mm: float
    shaft_min_mm: float
    shaft_max_mm: float
    min_clearance_mm: float
    max_clearance_mm: float
    fit_type: str  # 'clearance' | 'transition' | 'interference'

    def to_dict(self) -> dict:
        return {
            'nominal_diameter_mm': self.nominal_diameter_mm,
            'hole_spec': self.hole_spec,
            'shaft_spec': self.shaft_spec,
            'tolerance_factor_i_um': self.tolerance_factor_i_um,
            'hole_upper_um': self.hole_upper_um,
            'hole_lower_um': self.hole_lower_um,
            'shaft_upper_um': self.shaft_upper_um,
            'shaft_lower_um': self.shaft_lower_um,
            'hole_min_mm': self.hole_min_mm,
            'hole_max_mm': self.hole_max_mm,
            'shaft_min_mm': self.shaft_min_mm,
            'shaft_max_mm': self.shaft_max_mm,
            'min_clearance_mm': self.min_clearance_mm,
            'max_clearance_mm': self.max_clearance_mm,
            'fit_type': self.fit_type,
        }


def compute_iso286_fit(
    nominal_diameter: pint.Quantity,
    hole_spec: str = 'H7',
    shaft_spec: str = 'g6',
) -> ISO286FitResult:
    """Compute ISO 286-1 limits, clearances, and fit classification."""
    d_mm = _require_length_mm(nominal_diameter, 'nominal_diameter')
    step_idx, d_geom = _diameter_step_index(d_mm)
    i_um = 0.45 * (d_geom ** (1.0 / 3.0)) + 0.001 * d_geom

    h_sym, h_grade = _parse_spec(hole_spec, is_hole=True)
    s_sym, s_grade = _parse_spec(shaft_spec, is_hole=False)

    h_up, h_lo = _hole_deviations_um(step_idx, h_sym, h_grade)
    s_up, s_lo = _shaft_deviations_um(step_idx, s_sym, s_grade)

    h_min = d_mm + h_lo * 1e-3
    h_max = d_mm + h_up * 1e-3
    s_min = d_mm + s_lo * 1e-3
    s_max = d_mm + s_up * 1e-3

    min_clr = h_min - s_max
    max_clr = h_max - s_min
    if min_clr >= -1e-12:
        fit_type = 'clearance'
    elif max_clr <= 1e-12:
        fit_type = 'interference'
    else:
        fit_type = 'transition'

    return ISO286FitResult(
        nominal_diameter_mm=d_mm,
        hole_spec=f'{h_sym}{h_grade}',
        shaft_spec=f'{s_sym}{s_grade}',
        tolerance_factor_i_um=i_um,
        hole_upper_um=h_up,
        hole_lower_um=h_lo,
        shaft_upper_um=s_up,
        shaft_lower_um=s_lo,
        hole_min_mm=h_min,
        hole_max_mm=h_max,
        shaft_min_mm=s_min,
        shaft_max_mm=s_max,
        min_clearance_mm=min_clr,
        max_clearance_mm=max_clr,
        fit_type=fit_type,
    )


@dataclass(frozen=True)
class PressFitResult:
    """Lamé interference press-fit pressure, push-off force, and torque result."""

    nominal_diameter_mm: float
    hub_outer_diameter_mm: float
    engagement_length_mm: float
    radial_interference_mm: float
    interface_pressure_mpa: float
    axial_push_off_force_n: float
    max_torque_nm: float
    hub_inner_hoop_stress_mpa: float

    def to_dict(self) -> dict:
        return {
            'nominal_diameter_mm': self.nominal_diameter_mm,
            'hub_outer_diameter_mm': self.hub_outer_diameter_mm,
            'engagement_length_mm': self.engagement_length_mm,
            'radial_interference_mm': self.radial_interference_mm,
            'interface_pressure_mpa': self.interface_pressure_mpa,
            'axial_push_off_force_n': self.axial_push_off_force_n,
            'max_torque_nm': self.max_torque_nm,
            'hub_inner_hoop_stress_mpa': self.hub_inner_hoop_stress_mpa,
        }


def compute_press_fit_torque(
    nominal_diameter: pint.Quantity,
    hub_outer_diameter: pint.Quantity,
    engagement_length: pint.Quantity,
    radial_interference: pint.Quantity,
    *,
    elastic_modulus_gpa: float = 207.0,
    poisson_ratio: float = 0.3,
    friction_coeff: float = 0.15,
) -> PressFitResult:
    """Compute Lamé interference press-fit pressure, axial force, and max torque."""
    d = _require_length_mm(nominal_diameter, 'nominal_diameter')
    d_hub = _require_length_mm(hub_outer_diameter, 'hub_outer_diameter')
    length = _require_length_mm(engagement_length, 'engagement_length')
    delta = _require_length_mm(radial_interference, 'radial_interference')
    if d_hub <= d:
        raise ValueError(
            f'hub_outer_diameter ({d_hub:g} mm) must exceed nominal_diameter ({d:g} mm).'
        )

    e_mpa = float(elastic_modulus_gpa) * 1000.0
    nu = float(poisson_ratio)
    mu = float(friction_coeff)
    if e_mpa <= 0.0 or not math.isfinite(e_mpa):
        raise ValueError('elastic_modulus_gpa must be finite and > 0.')
    if not (0.0 <= nu < 0.5):
        raise ValueError('poisson_ratio must be in [0, 0.5).')
    if mu <= 0.0 or not math.isfinite(mu):
        raise ValueError('friction_coeff must be finite and > 0.')

    r = 0.5 * d
    ro = 0.5 * d_hub
    ratio2 = (r / ro) ** 2
    # Lamé matched-material solid shaft + hollow hub interface pressure (MPa)
    p_mpa = (e_mpa * delta / (2.0 * r)) * (1.0 - ratio2)
    contact_area_mm2 = math.pi * d * length
    axial_n = mu * p_mpa * contact_area_mm2
    torque_nm = axial_n * (r * 1e-3)
    hoop_mpa = p_mpa * ((ro * ro + r * r) / (ro * ro - r * r))

    return PressFitResult(
        nominal_diameter_mm=d,
        hub_outer_diameter_mm=d_hub,
        engagement_length_mm=length,
        radial_interference_mm=delta,
        interface_pressure_mpa=p_mpa,
        axial_push_off_force_n=axial_n,
        max_torque_nm=torque_nm,
        hub_inner_hoop_stress_mpa=hoop_mpa,
    )
