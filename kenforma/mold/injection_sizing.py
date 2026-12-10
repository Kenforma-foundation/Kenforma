"""Pure-Python + NumPy injection mold cooling, runner/gate & clamping tonnage engine.

Zero OpenCASCADE, PyQt6, or OpenGL imports at import time.

Provides:
- :class:`ThermoplasticSpec`, :data:`POLYMER_PRESETS`, :func:`resolve_polymer`
- :class:`CoolingTimeResult`, :func:`compute_cooling_time_s` (exact 1D Fourier slab)
- :class:`ClampTonnageResult`, :func:`compute_clamp_tonnage`
- :class:`InjectionSizingResult`, :func:`size_injection_mold`
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

STANDARD_GRAVITY_M_S2 = 9.80665


def _req_length_mm(val: Any, name: str) -> float:
    """Validate a strict Pint length Quantity and return its positive value in mm."""
    if isinstance(val, (bool, int, float)) or not hasattr(val, 'to'):
        raise TypeError(
            f'{name} requires a length Quantity (e.g. 2.5 * mm), '
            f'got {type(val).__name__}.'
        )
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or mag <= 0.0:
        raise ValueError(f'{name} must be finite and > 0, got {val!r}.')
    return mag


def _req_area_mm2(val: Any, name: str) -> float:
    """Validate projected area as positive mm^2 float or Pint area Quantity."""
    if isinstance(val, bool):
        raise TypeError(f'{name} must be a positive number or area Quantity, got bool.')
    if hasattr(val, 'to'):
        try:
            mag = float(val.to('mm**2').magnitude)
        except Exception as exc:
            raise TypeError(f'{name} must be an area Quantity: {exc}') from exc
    elif isinstance(val, (int, float, np.floating, np.integer)):
        mag = float(val)
    else:
        raise TypeError(
            f'{name} must be a positive float (mm^2) or area Quantity, '
            f'got {type(val).__name__}.'
        )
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


def _req_pos_int(val: Any, name: str) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
        raise TypeError(f'{name} must be a positive integer, got {type(val).__name__}.')
    ival = int(val)
    if ival < 1:
        raise ValueError(f'{name} must be >= 1, got {val!r}.')
    return ival


@dataclass(frozen=True)
class ThermoplasticSpec:
    """Thermal and processing properties for an injection-molding thermoplastic."""

    key: str
    name: str
    melt_temp_c: float
    mold_temp_c: float
    ejection_temp_c: float
    thermal_diffusivity_mm2_s: float
    cavity_pressure_mpa: float
    density_g_cm3: float
    shrinkage_pct: float
    gate_thickness_ratio: float = 0.70

    def __post_init__(self) -> None:
        if not (self.melt_temp_c > self.ejection_temp_c > self.mold_temp_c):
            raise ValueError(
                f'{self.key}: require melt_temp_c ({self.melt_temp_c}) > '
                f'ejection_temp_c ({self.ejection_temp_c}) > '
                f'mold_temp_c ({self.mold_temp_c}).'
            )
        if self.thermal_diffusivity_mm2_s <= 0.0:
            raise ValueError(f'{self.key}: thermal_diffusivity_mm2_s must be > 0.')
        if self.cavity_pressure_mpa <= 0.0:
            raise ValueError(f'{self.key}: cavity_pressure_mpa must be > 0.')
        if self.density_g_cm3 <= 0.0:
            raise ValueError(f'{self.key}: density_g_cm3 must be > 0.')
        if self.shrinkage_pct < 0.0:
            raise ValueError(f'{self.key}: shrinkage_pct must be >= 0.')
        if not (0.6 <= self.gate_thickness_ratio <= 0.8):
            raise ValueError(
                f'{self.key}: gate_thickness_ratio must be in [0.6, 0.8], '
                f'got {self.gate_thickness_ratio}.'
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            'key': self.key, 'name': self.name,
            'melt_temp_c': round(self.melt_temp_c, 3),
            'mold_temp_c': round(self.mold_temp_c, 3),
            'ejection_temp_c': round(self.ejection_temp_c, 3),
            'thermal_diffusivity_mm2_s': round(self.thermal_diffusivity_mm2_s, 6),
            'cavity_pressure_mpa': round(self.cavity_pressure_mpa, 3),
            'density_g_cm3': round(self.density_g_cm3, 4),
            'shrinkage_pct': round(self.shrinkage_pct, 4),
            'gate_thickness_ratio': round(self.gate_thickness_ratio, 4),
        }


POLYMER_PRESETS: dict[str, ThermoplasticSpec] = {
    'abs': ThermoplasticSpec(
        'abs', 'ABS (Acrylonitrile Butadiene Styrene)',
        melt_temp_c=230.0, mold_temp_c=60.0, ejection_temp_c=90.0,
        thermal_diffusivity_mm2_s=0.105, cavity_pressure_mpa=45.0,
        density_g_cm3=1.05, shrinkage_pct=0.55, gate_thickness_ratio=0.70,
    ),
    'polycarbonate': ThermoplasticSpec(
        'polycarbonate', 'Polycarbonate (PC)',
        melt_temp_c=295.0, mold_temp_c=95.0, ejection_temp_c=130.0,
        thermal_diffusivity_mm2_s=0.110, cavity_pressure_mpa=65.0,
        density_g_cm3=1.20, shrinkage_pct=0.60, gate_thickness_ratio=0.75,
    ),
    'nylon_66': ThermoplasticSpec(
        'nylon_66', 'Nylon 6,6 (PA66)',
        melt_temp_c=280.0, mold_temp_c=85.0, ejection_temp_c=135.0,
        thermal_diffusivity_mm2_s=0.100, cavity_pressure_mpa=55.0,
        density_g_cm3=1.14, shrinkage_pct=1.50, gate_thickness_ratio=0.65,
    ),
    'polypropylene': ThermoplasticSpec(
        'polypropylene', 'Polypropylene (PP)',
        melt_temp_c=225.0, mold_temp_c=45.0, ejection_temp_c=85.0,
        thermal_diffusivity_mm2_s=0.095, cavity_pressure_mpa=35.0,
        density_g_cm3=0.91, shrinkage_pct=1.60, gate_thickness_ratio=0.65,
    ),
    'pom_acetal': ThermoplasticSpec(
        'pom_acetal', 'POM Acetal (Polyoxymethylene)',
        melt_temp_c=205.0, mold_temp_c=90.0, ejection_temp_c=125.0,
        thermal_diffusivity_mm2_s=0.115, cavity_pressure_mpa=60.0,
        density_g_cm3=1.41, shrinkage_pct=2.00, gate_thickness_ratio=0.70,
    ),
    'peek': ThermoplasticSpec(
        'peek', 'PEEK (Polyether Ether Ketone)',
        melt_temp_c=385.0, mold_temp_c=175.0, ejection_temp_c=220.0,
        thermal_diffusivity_mm2_s=0.145, cavity_pressure_mpa=85.0,
        density_g_cm3=1.30, shrinkage_pct=1.20, gate_thickness_ratio=0.75,
    ),
}


def resolve_polymer(polymer: str | ThermoplasticSpec) -> ThermoplasticSpec:
    """Resolve a preset name or :class:`ThermoplasticSpec` instance."""
    if isinstance(polymer, ThermoplasticSpec):
        return polymer
    if not isinstance(polymer, str):
        raise TypeError(
            f'polymer must be a preset name (str) or ThermoplasticSpec, '
            f'got {type(polymer).__name__}.'
        )
    norm = polymer.strip().lower().replace('-', '_').replace(' ', '_')
    if norm not in POLYMER_PRESETS:
        known = ', '.join(sorted(POLYMER_PRESETS))
        raise KeyError(f'Unknown polymer preset {polymer!r}. Available: {known}.')
    return POLYMER_PRESETS[norm]


@dataclass(frozen=True)
class CoolingTimeResult:
    """Result of 1D Fourier slab conduction cooling-time calculation."""

    polymer_key: str
    wall_thickness_mm: float
    cooling_time_s: float
    thermal_diffusivity_mm2_s: float
    melt_temp_c: float
    mold_temp_c: float
    ejection_temp_c: float
    fourier_temp_ratio: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'polymer_key': self.polymer_key,
            'wall_thickness_mm': round(self.wall_thickness_mm, 6),
            'cooling_time_s': round(self.cooling_time_s, 6),
            'thermal_diffusivity_mm2_s': round(self.thermal_diffusivity_mm2_s, 6),
            'melt_temp_c': round(self.melt_temp_c, 3), 'mold_temp_c': round(self.mold_temp_c, 3),
            'ejection_temp_c': round(self.ejection_temp_c, 3),
            'fourier_temp_ratio': round(self.fourier_temp_ratio, 6),
        }


def compute_cooling_time_s(
    wall_thickness: Any,
    polymer: str | ThermoplasticSpec = 'abs',
) -> CoolingTimeResult:
    """Compute injection-mold cooling time using the exact 1D Fourier slab equation.

    .. math::

        t_c = \\frac{s^2}{\\pi^2 \\alpha} \\ln\\left(\\frac{4}{\\pi}
              \\frac{T_m - T_w}{T_e - T_w}\\right)

    Parameters
    ----------
    wall_thickness:
        Nominal maximum part wall thickness as a Pint length Quantity (e.g. ``2.5 * mm``
        or ``0.1 * inch``). Bare numbers raise :class:`TypeError`.
    polymer:
        Preset key from :data:`POLYMER_PRESETS` or a :class:`ThermoplasticSpec`.
    """
    s_mm = _req_length_mm(wall_thickness, 'wall_thickness')
    spec = resolve_polymer(polymer)

    temp_ratio = (4.0 / np.pi) * (
        (spec.melt_temp_c - spec.mold_temp_c) / (spec.ejection_temp_c - spec.mold_temp_c)
    )
    cooling_s = float(
        (s_mm ** 2 / (np.pi ** 2 * spec.thermal_diffusivity_mm2_s)) * np.log(temp_ratio)
    )
    return CoolingTimeResult(
        polymer_key=spec.key,
        wall_thickness_mm=s_mm,
        cooling_time_s=cooling_s,
        thermal_diffusivity_mm2_s=spec.thermal_diffusivity_mm2_s,
        melt_temp_c=spec.melt_temp_c,
        mold_temp_c=spec.mold_temp_c,
        ejection_temp_c=spec.ejection_temp_c,
        fourier_temp_ratio=float(temp_ratio),
    )


@dataclass(frozen=True)
class ClampTonnageResult:
    """Clamping force and metric tonnage required to hold mold halves closed."""

    polymer_key: str
    num_cavities: int
    cavity_projected_area_mm2: float
    total_projected_area_mm2: float
    cavity_pressure_mpa: float
    safety_factor: float
    force_kn: float
    tonnage_metric: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'polymer_key': self.polymer_key,
            'num_cavities': self.num_cavities,
            'cavity_projected_area_mm2': round(self.cavity_projected_area_mm2, 4),
            'total_projected_area_mm2': round(self.total_projected_area_mm2, 4),
            'cavity_pressure_mpa': round(self.cavity_pressure_mpa, 3),
            'safety_factor': round(self.safety_factor, 4),
            'force_kn': round(self.force_kn, 6),
            'tonnage_metric': round(self.tonnage_metric, 6),
        }


def compute_clamp_tonnage(
    projected_area_mm2: float | Any,
    polymer: str | ThermoplasticSpec = 'abs',
    num_cavities: int = 1,
    safety_factor: float = 1.15,
) -> ClampTonnageResult:
    """Compute required press clamping force (kN) and metric tonnage.

    Since ``1 MPa == 1 N/mm^2``, ``F_kN = (A_total_mm2 * P_MPa * SF) / 1000``
    and ``tonnage_metric = F_kN / 9.80665``.
    """
    area_mm2 = _req_area_mm2(projected_area_mm2, 'projected_area_mm2')
    spec = resolve_polymer(polymer)
    cavities = _req_pos_int(num_cavities, 'num_cavities')
    sf = _req_pos_float(safety_factor, 'safety_factor')
    if sf < 1.0:
        raise ValueError(f'safety_factor must be >= 1.0, got {sf!r}.')

    total_area_mm2 = area_mm2 * cavities
    force_kn = (total_area_mm2 * spec.cavity_pressure_mpa * sf) / 1000.0
    tonnage_metric = force_kn / STANDARD_GRAVITY_M_S2

    return ClampTonnageResult(
        polymer_key=spec.key,
        num_cavities=cavities,
        cavity_projected_area_mm2=area_mm2,
        total_projected_area_mm2=total_area_mm2,
        cavity_pressure_mpa=spec.cavity_pressure_mpa,
        safety_factor=sf,
        force_kn=force_kn,
        tonnage_metric=tonnage_metric,
    )


@dataclass(frozen=True)
class InjectionSizingResult:
    """Complete injection mold sizing summary (cooling, runner/gate, shot, clamp)."""

    polymer_key: str
    polymer_name: str
    num_cavities: int
    part_mass_g: float
    wall_thickness_mm: float
    projected_area_mm2: float
    part_volume_cm3: float
    runner_diameter_mm: float
    gate_thickness_mm: float
    gate_thickness_min_mm: float
    gate_thickness_max_mm: float
    shot_volume_cm3: float
    shot_mass_g: float
    cooling: CoolingTimeResult
    cooling_time_s: float
    fill_pack_time_s: float
    mold_open_close_s: float
    estimated_cycle_time_s: float
    clamp: ClampTonnageResult
    clamp_force_kn: float
    clamp_tonnage_metric: float
    shrinkage_pct: float
    shrinkage_scale_factor: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'polymer_key': self.polymer_key, 'polymer_name': self.polymer_name,
            'num_cavities': self.num_cavities, 'part_mass_g': round(self.part_mass_g, 4),
            'wall_thickness_mm': round(self.wall_thickness_mm, 6),
            'projected_area_mm2': round(self.projected_area_mm2, 4),
            'part_volume_cm3': round(self.part_volume_cm3, 6),
            'runner_diameter_mm': round(self.runner_diameter_mm, 4),
            'gate_thickness_mm': round(self.gate_thickness_mm, 4),
            'gate_thickness_min_mm': round(self.gate_thickness_min_mm, 4),
            'gate_thickness_max_mm': round(self.gate_thickness_max_mm, 4),
            'shot_volume_cm3': round(self.shot_volume_cm3, 6),
            'shot_mass_g': round(self.shot_mass_g, 4),
            'cooling_time_s': round(self.cooling_time_s, 6),
            'fill_pack_time_s': round(self.fill_pack_time_s, 6),
            'mold_open_close_s': round(self.mold_open_close_s, 6),
            'estimated_cycle_time_s': round(self.estimated_cycle_time_s, 6),
            'clamp_force_kn': round(self.clamp_force_kn, 6),
            'clamp_tonnage_metric': round(self.clamp_tonnage_metric, 6),
            'shrinkage_pct': round(self.shrinkage_pct, 4),
            'shrinkage_scale_factor': round(self.shrinkage_scale_factor, 6),
            'cooling': self.cooling.to_dict(), 'clamp': self.clamp.to_dict(),
        }


def size_injection_mold(
    part_mass_g: float,
    projected_area_mm2: float | Any,
    wall_thickness: Any,
    polymer: str | ThermoplasticSpec = 'abs',
    num_cavities: int = 1,
    safety_factor: float = 1.15,
    runner_length_mm: float = 50.0,
) -> InjectionSizingResult:
    """Size cold runner, gate thickness, shot volume, cooling, cycle time & clamp tonnage."""
    mass_g = _req_pos_float(part_mass_g, 'part_mass_g')
    run_len_mm = _req_pos_float(runner_length_mm, 'runner_length_mm')
    spec = resolve_polymer(polymer)
    cavities = _req_pos_int(num_cavities, 'num_cavities')

    cooling = compute_cooling_time_s(wall_thickness, spec)
    clamp = compute_clamp_tonnage(
        projected_area_mm2, spec, num_cavities=cavities, safety_factor=safety_factor,
    )

    s_mm = cooling.wall_thickness_mm
    gate_min_mm = 0.6 * s_mm
    gate_max_mm = 0.8 * s_mm
    gate_mm = spec.gate_thickness_ratio * s_mm

    # Empirical cold-runner diameter (Menges/Shoemaker): D = sqrt(W_g) * L_mm^0.25 / 3.7,
    # scaled slightly for multi-cavity main runner and bounded against wall thickness.
    raw_runner_mm = (math.sqrt(mass_g) * (run_len_mm ** 0.25)) / 3.7
    cavity_scale = cavities ** 0.15
    runner_dia_mm = float(
        np.clip(max(1.5 * s_mm, raw_runner_mm * cavity_scale), 2.5, 14.0)
    )

    part_vol_cm3 = mass_g / spec.density_g_cm3
    eff_runner_len_mm = run_len_mm * (1.0 + 0.5 * (cavities - 1))
    runner_vol_cm3 = float(
        (np.pi / 4.0) * ((runner_dia_mm / 10.0) ** 2) * (eff_runner_len_mm / 10.0)
    )
    shot_vol_cm3 = cavities * part_vol_cm3 + runner_vol_cm3
    shot_mass_g = shot_vol_cm3 * spec.density_g_cm3

    fill_pack_s = max(1.0, 0.35 * math.sqrt(cooling.cooling_time_s) + 0.02 * shot_vol_cm3)
    mold_open_close_s = 3.5 + 0.008 * clamp.tonnage_metric
    cycle_s = cooling.cooling_time_s + fill_pack_s + mold_open_close_s
    shrink_scale = 1.0 + spec.shrinkage_pct / 100.0

    return InjectionSizingResult(
        polymer_key=spec.key,
        polymer_name=spec.name,
        num_cavities=cavities,
        part_mass_g=mass_g,
        wall_thickness_mm=s_mm,
        projected_area_mm2=clamp.cavity_projected_area_mm2,
        part_volume_cm3=part_vol_cm3,
        runner_diameter_mm=runner_dia_mm,
        gate_thickness_mm=gate_mm,
        gate_thickness_min_mm=gate_min_mm,
        gate_thickness_max_mm=gate_max_mm,
        shot_volume_cm3=shot_vol_cm3,
        shot_mass_g=shot_mass_g,
        cooling=cooling,
        cooling_time_s=cooling.cooling_time_s,
        fill_pack_time_s=fill_pack_s,
        mold_open_close_s=mold_open_close_s,
        estimated_cycle_time_s=cycle_s,
        clamp=clamp,
        clamp_force_kn=clamp.force_kn,
        clamp_tonnage_metric=clamp.tonnage_metric,
        shrinkage_pct=spec.shrinkage_pct,
        shrinkage_scale_factor=shrink_scale,
    )


__all__ = [
    'STANDARD_GRAVITY_M_S2',
    'ThermoplasticSpec',
    'POLYMER_PRESETS',
    'resolve_polymer',
    'CoolingTimeResult',
    'compute_cooling_time_s',
    'ClampTonnageResult',
    'compute_clamp_tonnage',
    'InjectionSizingResult',
    'size_injection_mold',
]
