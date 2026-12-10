"""Additive Manufacturing v5: Metal LPBF/DMLS Process-Window & Energy Density Map.

Pure Python (zero OCC, PyQt6, or OpenGL imports at module load time) providing:
- :class:`LPBFAlloyWindow` & :data:`LPBF_ALLOY_PRESETS`:
  curated metal LPBF/DMLS conduction process windows for ``ti6al4v``,
  ``inconel_718``, ``stainless_316l``, and ``alsi10mg``.
- :class:`LPBFProcessResult` & :func:`evaluate_lpbf_parameters`:
  Volumetric Energy Density ``VED = P / (v * h * t)`` (J/mm^3), linear energy
  density ``P / v`` (J/mm), volumetric build rate ``v * h * t * 3.6``
  (cm^3/hr), process-regime classification (``lack_of_fusion``,
  ``optimal_conduction``, ``keyhole_porosity``), estimated relative density %,
  warnings, and JSON-serializable ``.to_dict()``.
- :func:`recommend_lpbf_speed`: solves the optimal scan speed ``v_opt`` (mm/s)
  targeting the alloy's ``ved_opt_j_mm3`` conduction sweet spot.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from kenforma.units import mm


@dataclass(frozen=True)
class LPBFAlloyWindow:
    """Process-window bounds and thermophysical properties for an LPBF alloy."""

    name: str
    ved_min_j_mm3: float
    ved_opt_j_mm3: float
    ved_max_j_mm3: float
    melt_temp_c: float
    density_g_cm3: float
    thermal_conductivity_w_mk: float

    def __post_init__(self) -> None:
        if not self.name or not self.name.strip():
            raise ValueError('LPBFAlloyWindow.name must be non-empty.')
        for field_name in (
            'ved_min_j_mm3',
            'ved_opt_j_mm3',
            'ved_max_j_mm3',
            'melt_temp_c',
            'density_g_cm3',
            'thermal_conductivity_w_mk',
        ):
            val = getattr(self, field_name)
            if not math.isfinite(val) or val <= 0.0:
                raise ValueError(f'LPBFAlloyWindow.{field_name} must be positive and finite.')
        if not (self.ved_min_j_mm3 < self.ved_opt_j_mm3 < self.ved_max_j_mm3):
            raise ValueError(
                'LPBFAlloyWindow requires ved_min_j_mm3 < ved_opt_j_mm3 < ved_max_j_mm3.'
            )


LPBF_ALLOY_PRESETS: dict[str, LPBFAlloyWindow] = {
    'ti6al4v': LPBFAlloyWindow(
        name='ti6al4v',
        ved_min_j_mm3=40.0,
        ved_opt_j_mm3=60.0,
        ved_max_j_mm3=95.0,
        melt_temp_c=1660.0,
        density_g_cm3=4.43,
        thermal_conductivity_w_mk=6.7,
    ),
    'inconel_718': LPBFAlloyWindow(
        name='inconel_718',
        ved_min_j_mm3=50.0,
        ved_opt_j_mm3=75.0,
        ved_max_j_mm3=115.0,
        melt_temp_c=1336.0,
        density_g_cm3=8.19,
        thermal_conductivity_w_mk=11.4,
    ),
    'stainless_316l': LPBFAlloyWindow(
        name='stainless_316l',
        ved_min_j_mm3=45.0,
        ved_opt_j_mm3=70.0,
        ved_max_j_mm3=110.0,
        melt_temp_c=1400.0,
        density_g_cm3=7.99,
        thermal_conductivity_w_mk=16.3,
    ),
    'alsi10mg': LPBFAlloyWindow(
        name='alsi10mg',
        ved_min_j_mm3=35.0,
        ved_opt_j_mm3=55.0,
        ved_max_j_mm3=85.0,
        melt_temp_c=595.0,
        density_g_cm3=2.67,
        thermal_conductivity_w_mk=130.0,
    ),
}


def _require_length_mm(value: Any, name: str) -> float:
    """Validate a positive Pint length Quantity and convert it to millimetres."""
    if isinstance(value, (bool, int, float)) or not hasattr(value, 'to'):
        raise TypeError(
            f'{name} must be a Pint length Quantity (e.g. 0.03 * mm), '
            f'got {type(value).__name__}.'
        )
    try:
        val_mm = float(value.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must have length dimensionality, got {value!r}.') from exc
    if not math.isfinite(val_mm) or val_mm <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val_mm!r} mm.')
    return val_mm


def _require_positive_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f'{name} must be a positive number, got {type(value).__name__}.')
    val = float(value)
    if not math.isfinite(val) or val <= 0.0:
        raise ValueError(f'{name} must be positive and finite, got {val!r}.')
    return val


def _resolve_alloy(alloy: str | LPBFAlloyWindow) -> LPBFAlloyWindow:
    if isinstance(alloy, LPBFAlloyWindow):
        return alloy
    key = str(alloy).strip().lower()
    if key not in LPBF_ALLOY_PRESETS:
        known = ', '.join(sorted(LPBF_ALLOY_PRESETS))
        raise ValueError(f'Unknown LPBF alloy {alloy!r}. Known: {known}.')
    return LPBF_ALLOY_PRESETS[key]


@dataclass(frozen=True)
class LPBFProcessResult:
    """Evaluated LPBF/DMLS parameter set and process-regime classification."""

    alloy: str
    laser_power_w: float
    scan_speed_mm_s: float
    hatch_spacing_mm: float
    layer_thickness_mm: float
    ved_j_mm3: float
    linear_energy_j_mm: float
    build_rate_cm3_hr: float
    regime: str
    estimated_relative_density_pct: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'alloy': self.alloy,
            'laser_power_w': self.laser_power_w,
            'scan_speed_mm_s': self.scan_speed_mm_s,
            'hatch_spacing_mm': self.hatch_spacing_mm,
            'layer_thickness_mm': self.layer_thickness_mm,
            'ved_j_mm3': self.ved_j_mm3,
            'linear_energy_j_mm': self.linear_energy_j_mm,
            'build_rate_cm3_hr': self.build_rate_cm3_hr,
            'regime': self.regime,
            'estimated_relative_density_pct': self.estimated_relative_density_pct,
            'warnings': list(self.warnings),
        }


def evaluate_lpbf_parameters(
    laser_power_w: float,
    scan_speed_mm_s: float,
    hatch_spacing: Any,
    layer_thickness: Any,
    alloy: str | LPBFAlloyWindow = 'ti6al4v',
) -> LPBFProcessResult:
    """Evaluate LPBF/DMLS energy density, build rate, and defect regime.

    Computes:
    - ``VED = P / (v * h * t)`` in J/mm^3
    - ``linear_energy = P / v`` in J/mm
    - ``build_rate = v * h * t * 3.6`` in cm^3/hr
    - ``regime``: ``'lack_of_fusion'`` (``VED < ved_min``),
      ``'optimal_conduction'`` (``ved_min <= VED <= ved_max``), or
      ``'keyhole_porosity'`` (``VED > ved_max``).
    """
    p_w = _require_positive_float(laser_power_w, 'laser_power_w')
    v_mm_s = _require_positive_float(scan_speed_mm_s, 'scan_speed_mm_s')
    h_mm = _require_length_mm(hatch_spacing, 'hatch_spacing')
    t_mm = _require_length_mm(layer_thickness, 'layer_thickness')
    window = _resolve_alloy(alloy)

    vol_rate_mm3_s = v_mm_s * h_mm * t_mm
    ved = p_w / vol_rate_mm3_s
    linear_e = p_w / v_mm_s
    # 1 mm^3/s = 1e-3 cm^3/s = 3.6 cm^3/hr
    build_rate_cm3_hr = vol_rate_mm3_s * 3.6

    warnings_list: list[str] = []
    if ved < window.ved_min_j_mm3:
        regime = 'lack_of_fusion'
        deficit_ratio = (window.ved_min_j_mm3 - ved) / window.ved_min_j_mm3
        rel_density = max(80.0, 99.0 - 14.0 * deficit_ratio)
        warnings_list.append(
            f'VED {ved:.2f} J/mm^3 is below {window.name} minimum '
            f'{window.ved_min_j_mm3:.1f} J/mm^3: lack-of-fusion porosity risk.'
        )
    elif ved > window.ved_max_j_mm3:
        regime = 'keyhole_porosity'
        excess_ratio = (ved - window.ved_max_j_mm3) / window.ved_max_j_mm3
        rel_density = max(85.0, 99.0 - 8.0 * excess_ratio)
        warnings_list.append(
            f'VED {ved:.2f} J/mm^3 exceeds {window.name} maximum '
            f'{window.ved_max_j_mm3:.1f} J/mm^3: keyhole vapor-depression porosity risk.'
        )
    else:
        regime = 'optimal_conduction'
        half_span = max(
            window.ved_opt_j_mm3 - window.ved_min_j_mm3,
            window.ved_max_j_mm3 - window.ved_opt_j_mm3,
        )
        offset = abs(ved - window.ved_opt_j_mm3) / half_span
        rel_density = 99.9 - 0.5 * offset

    if t_mm > 0.12:
        warnings_list.append(
            f'Layer thickness {t_mm:.3f} mm exceeds typical LPBF ceiling (0.120 mm).'
        )

    return LPBFProcessResult(
        alloy=window.name,
        laser_power_w=p_w,
        scan_speed_mm_s=v_mm_s,
        hatch_spacing_mm=h_mm,
        layer_thickness_mm=t_mm,
        ved_j_mm3=ved,
        linear_energy_j_mm=linear_e,
        build_rate_cm3_hr=build_rate_cm3_hr,
        regime=regime,
        estimated_relative_density_pct=rel_density,
        warnings=tuple(warnings_list),
    )


def recommend_lpbf_speed(
    laser_power_w: float,
    hatch_spacing: Any,
    layer_thickness: Any,
    alloy: str | LPBFAlloyWindow = 'ti6al4v',
) -> float:
    """Return optimal LPBF scan speed (mm/s) targeting ``alloy.ved_opt_j_mm3``."""
    p_w = _require_positive_float(laser_power_w, 'laser_power_w')
    h_mm = _require_length_mm(hatch_spacing, 'hatch_spacing')
    t_mm = _require_length_mm(layer_thickness, 'layer_thickness')
    window = _resolve_alloy(alloy)
    return p_w / (window.ved_opt_j_mm3 * h_mm * t_mm)
