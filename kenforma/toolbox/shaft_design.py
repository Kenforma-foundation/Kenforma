"""Mechanical Toolbox v4: ASME B106.1M / DE-Goodman Transmission Shaft Sizing Engine.

Pure Python — ZERO OCC, PyQt6, or OpenGL imports.
Provides:
1. :class:`ShaftLoadSpec`, :class:`ShaftMaterialSpec`, & :data:`SHAFT_MATERIAL_PRESETS`
2. :class:`ShaftSizingResult` & :func:`size_transmission_shaft` — exact
   Shigley/ASME DE-Goodman minimum shaft diameter ``d_min``, Langer first-cycle
   yield safety factor ``n_y``, fatigue safety factor ``n_f``, and torsional
   twist angle ``T*L / (J*G)`` with strict Pint length validation.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

__all__ = [
    'SHAFT_MATERIAL_PRESETS',
    'ShaftLoadSpec',
    'ShaftMaterialSpec',
    'ShaftSizingResult',
    'size_transmission_shaft',
]


def _req_pos_len_mm(val: Any, name: str) -> float:
    """Validate a strictly positive finite Pint length Quantity and return mm."""
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 25.0 * mm), got {type(val).__name__}.'
        )
    try:
        out = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return out


@dataclass(frozen=True)
class ShaftLoadSpec:
    """Bending & torsional loads (N·m) and fatigue stress-concentration factors."""

    bending_moment_amp_nm: float
    bending_moment_mean_nm: float = 0.0
    torque_amp_nm: float = 0.0
    torque_mean_nm: float = 0.0
    kf: float = 1.0
    kfs: float = 1.0

    def __post_init__(self) -> None:
        for fname, val in (
            ('bending_moment_amp_nm', self.bending_moment_amp_nm),
            ('bending_moment_mean_nm', self.bending_moment_mean_nm),
            ('torque_amp_nm', self.torque_amp_nm),
            ('torque_mean_nm', self.torque_mean_nm),
        ):
            if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(float(val)):
                raise ValueError(f'{fname} must be a finite number, got {val!r}.')
            if float(val) < 0.0:
                raise ValueError(f'{fname} must be >= 0, got {val!r}.')
        if not math.isfinite(self.kf) or self.kf < 1.0:
            raise ValueError(f'kf must be finite and >= 1.0, got {self.kf!r}.')
        if not math.isfinite(self.kfs) or self.kfs < 1.0:
            raise ValueError(f'kfs must be finite and >= 1.0, got {self.kfs!r}.')
        if (
            self.bending_moment_amp_nm == 0.0
            and self.bending_moment_mean_nm == 0.0
            and self.torque_amp_nm == 0.0
            and self.torque_mean_nm == 0.0
        ):
            raise ValueError('At least one bending moment or torque load must be > 0.')


@dataclass(frozen=True)
class ShaftMaterialSpec:
    """Transmission shaft steel mechanical & endurance properties."""

    sut_mpa: float
    sy_mpa: float
    se_mpa: float
    shear_modulus_gpa: float = 79.3
    name: str = 'custom'

    def __post_init__(self) -> None:
        for fname, val in (
            ('sut_mpa', self.sut_mpa),
            ('sy_mpa', self.sy_mpa),
            ('se_mpa', self.se_mpa),
            ('shear_modulus_gpa', self.shear_modulus_gpa),
        ):
            if not math.isfinite(val) or val <= 0.0:
                raise ValueError(f'{fname} must be finite and > 0, got {val!r}.')
        if self.sy_mpa > self.sut_mpa:
            raise ValueError('sy_mpa cannot exceed sut_mpa.')

    def to_dict(self) -> dict[str, Any]:
        return {
            'name': self.name,
            'sut_mpa': round(self.sut_mpa, 3),
            'sy_mpa': round(self.sy_mpa, 3),
            'se_mpa': round(self.se_mpa, 3),
            'shear_modulus_gpa': round(self.shear_modulus_gpa, 3),
        }


SHAFT_MATERIAL_PRESETS: dict[str, ShaftMaterialSpec] = {
    'steel_1045': ShaftMaterialSpec(
        name='steel_1045', sut_mpa=625.0, sy_mpa=530.0, se_mpa=250.0, shear_modulus_gpa=79.3
    ),
    'steel_4140': ShaftMaterialSpec(
        name='steel_4140', sut_mpa=1020.0, sy_mpa=655.0, se_mpa=380.0, shear_modulus_gpa=79.3
    ),
    'steel_4340': ShaftMaterialSpec(
        name='steel_4340', sut_mpa=1280.0, sy_mpa=1100.0, se_mpa=480.0, shear_modulus_gpa=80.0
    ),
}


def _resolve_material(material: str | ShaftMaterialSpec) -> ShaftMaterialSpec:
    if isinstance(material, ShaftMaterialSpec):
        return material
    key = str(material).strip().lower()
    if key not in SHAFT_MATERIAL_PRESETS:
        supported = ', '.join(sorted(SHAFT_MATERIAL_PRESETS))
        raise ValueError(f'Unknown shaft material {material!r}. Supported: {supported}.')
    return SHAFT_MATERIAL_PRESETS[key]


@dataclass(frozen=True)
class ShaftSizingResult:
    """DE-Goodman shaft sizing, Langer yield check & torsional twist summary."""

    material: str
    min_diameter_mm: float
    evaluated_diameter_mm: float
    fatigue_safety_factor: float
    langer_yield_safety_factor: float
    von_mises_amp_mpa: float
    von_mises_mean_mpa: float
    twist_deg_per_m: float
    total_twist_deg: float | None
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'material': self.material,
            'min_diameter_mm': round(self.min_diameter_mm, 4),
            'evaluated_diameter_mm': round(self.evaluated_diameter_mm, 4),
            'fatigue_safety_factor': round(self.fatigue_safety_factor, 4),
            'langer_yield_safety_factor': round(self.langer_yield_safety_factor, 4),
            'von_mises_amp_mpa': round(self.von_mises_amp_mpa, 4),
            'von_mises_mean_mpa': round(self.von_mises_mean_mpa, 4),
            'twist_deg_per_m': round(self.twist_deg_per_m, 6),
            'total_twist_deg': (
                round(self.total_twist_deg, 6) if self.total_twist_deg is not None else None
            ),
            'passes_design': self.passes_design,
        }


def size_transmission_shaft(
    loads: ShaftLoadSpec,
    material: str | ShaftMaterialSpec = 'steel_4140',
    design_safety_factor: float = 2.0,
    candidate_diameter: Any = None,
    shaft_length: Any = None,
) -> ShaftSizingResult:
    """Size a rotating transmission shaft via Shigley/ASME DE-Goodman & Langer yield."""
    if not isinstance(loads, ShaftLoadSpec):
        raise TypeError(f'loads must be a ShaftLoadSpec, got {type(loads).__name__}.')
    if not math.isfinite(design_safety_factor) or design_safety_factor <= 0.0:
        raise ValueError(
            f'design_safety_factor must be finite and > 0, got {design_safety_factor!r}.'
        )
    mat = _resolve_material(material)
    d_cand = (
        _req_pos_len_mm(candidate_diameter, 'candidate_diameter')
        if candidate_diameter is not None
        else None
    )
    l_mm = (
        _req_pos_len_mm(shaft_length, 'shaft_length')
        if shaft_length is not None
        else None
    )

    # Convert N*m -> N*mm so all stresses are directly in MPa (N/mm^2)
    ma = float(loads.bending_moment_amp_nm) * 1000.0
    mm_b = float(loads.bending_moment_mean_nm) * 1000.0
    ta = float(loads.torque_amp_nm) * 1000.0
    tm = float(loads.torque_mean_nm) * 1000.0

    term_a = math.sqrt(4.0 * ((loads.kf * ma) ** 2) + 3.0 * ((loads.kfs * ta) ** 2))
    term_b = math.sqrt(4.0 * ((loads.kf * mm_b) ** 2) + 3.0 * ((loads.kfs * tm) ** 2))

    goodman_rhs = (term_a / mat.se_mpa) + (term_b / mat.sut_mpa)
    d_min = ((16.0 * float(design_safety_factor) / math.pi) * goodman_rhs) ** (1.0 / 3.0)
    d_eval = d_cand if d_cand is not None else d_min

    factor = 16.0 / (math.pi * (d_eval ** 3))
    sigma_a = factor * term_a
    sigma_m = factor * term_b
    n_f = 1.0 / ((sigma_a / mat.se_mpa) + (sigma_m / mat.sut_mpa))
    n_y = mat.sy_mpa / (sigma_a + sigma_m)

    # Torsional twist angle under peak torque T_peak = |T_m| + |T_a|
    t_peak_nmm = abs(tm) + abs(ta)
    j_mm4 = (math.pi * (d_eval ** 4)) / 32.0
    g_mpa = mat.shear_modulus_gpa * 1000.0
    twist_rad_per_m = (t_peak_nmm * 1000.0) / (j_mm4 * g_mpa)
    twist_deg_per_m = math.degrees(twist_rad_per_m)
    total_twist_deg = twist_deg_per_m * (l_mm / 1000.0) if l_mm is not None else None

    passes = (n_f >= float(design_safety_factor) - 1e-9) and (n_y >= 1.0 - 1e-9)

    return ShaftSizingResult(
        material=mat.name,
        min_diameter_mm=d_min,
        evaluated_diameter_mm=d_eval,
        fatigue_safety_factor=n_f,
        langer_yield_safety_factor=n_y,
        von_mises_amp_mpa=sigma_a,
        von_mises_mean_mpa=sigma_m,
        twist_deg_per_m=twist_deg_per_m,
        total_twist_deg=total_twist_deg,
        passes_design=passes,
    )
