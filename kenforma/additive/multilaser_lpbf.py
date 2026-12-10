"""Additive v10: Multi-Laser LPBF Scan-Strategy, Thermal History & Build-Rate Optimizer.

Pure-Python + NumPy LPBF multi-laser build-planning engine covering:
- Alloy presets (Ti-6Al-4V, Inconel 718, AlSi10Mg, SS 316L, CuCrZr).
- 1/2/4/8-laser hatch-zone productivity scaling with stitch-zone overlap penalty
  and plume-avoidance efficiency.
- Recoater time fraction, effective volumetric build rate (cm^3/hr), inter-layer
  cooling time & minimum layer-time overheating check.
- Part build-time, powder + machine-cost rollup & multi-laser optimizer.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from operator import attrgetter
from typing import Any, Sequence

import numpy as np

VALID_LASER_COUNTS = (1, 2, 4, 8)
_PLUME_EFFICIENCY: dict[int, float] = {1: 1.00, 2: 0.95, 4: 0.89, 8: 0.82}
_ZONE_BALANCE: dict[int, float] = {1: 1.00, 2: 0.96, 4: 0.93, 8: 0.88}
_DEFAULT_MACHINE_RATE_USD_HR: dict[int, float] = {1: 75.0, 2: 115.0, 4: 175.0, 8: 280.0}


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 1) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum:
        raise ValueError(f'{name} must be >= {minimum}, got {val}.')
    return val


@dataclass(frozen=True)
class LPBFAlloyPreset:
    """LPBF alloy scan parameters, thermal limit and powder economics."""

    name: str
    laser_power_w: float
    scan_speed_mm_s: float
    hatch_spacing_mm: float
    layer_thickness_mm: float
    min_layer_time_s: float
    density_g_cm3: float
    powder_cost_usd_per_kg: float


LPBF_ALLOY_PRESETS: dict[str, LPBFAlloyPreset] = {
    'ti_6al_4v': LPBFAlloyPreset('ti_6al_4v', 280.0, 1200.0, 0.12, 0.030, 12.0, 4.43, 220.0),
    'inconel_718': LPBFAlloyPreset('inconel_718', 285.0, 960.0, 0.11, 0.040, 15.0, 8.19, 110.0),
    'al_si10mg': LPBFAlloyPreset('al_si10mg', 370.0, 1400.0, 0.15, 0.030, 8.0, 2.67, 85.0),
    'ss_316l': LPBFAlloyPreset('ss_316l', 215.0, 1000.0, 0.10, 0.040, 10.0, 7.99, 65.0),
    'cu_cr_zr': LPBFAlloyPreset('cu_cr_zr', 400.0, 800.0, 0.10, 0.030, 7.0, 8.91, 130.0),
}


def get_lpbf_alloy_preset(name: str) -> LPBFAlloyPreset:
    """Return a named LPBF alloy preset."""
    if name not in LPBF_ALLOY_PRESETS:
        raise KeyError(f'Unknown alloy {name!r}; expected one of {sorted(LPBF_ALLOY_PRESETS)}.')
    return LPBF_ALLOY_PRESETS[name]


@dataclass(frozen=True)
class MultiLaserLPBFSpec:
    """Multi-laser LPBF build job specification."""

    alloy: str
    part_volume_cm3: float
    part_height_mm: float
    n_lasers: int = 4
    n_parts_on_plate: int = 1
    support_volume_fraction: float = 0.12
    recoater_time_s: float = 8.5
    stitch_overlap_mm: float = 2.0
    plate_span_mm: float = 250.0
    enforce_min_layer_time: bool = True
    setup_teardown_hr: float = 1.5
    powder_waste_fraction: float = 0.15
    machine_rate_usd_per_hr: float | None = None
    layer_areas_mm2: tuple[float, ...] | None = None


@dataclass(frozen=True)
class MultiLaserLPBFResult:
    """Multi-laser LPBF productivity, thermal layer-time & cost rollup."""

    alloy_name: str
    n_lasers: int
    n_parts_on_plate: int
    n_layers: int
    total_scanned_volume_cm3: float
    single_laser_rate_cm3_hr: float
    stitch_overhead_fraction: float
    parallel_efficiency: float
    scan_time_hr: float
    recoater_time_hr: float
    dwell_time_hr: float
    total_build_time_hr: float
    recoater_time_fraction: float
    effective_build_rate_cm3_hr: float
    speedup_vs_1_laser: float
    min_raw_layer_time_s: float
    mean_layer_time_s: float
    overheating_layers_count: int
    overheating_warning: bool
    powder_mass_kg: float
    powder_cost_usd: float
    machine_cost_usd: float
    total_build_cost_usd: float
    cost_per_part_usd: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'alloy_name': self.alloy_name, 'n_lasers': self.n_lasers,
            'n_parts_on_plate': self.n_parts_on_plate, 'n_layers': self.n_layers,
            'total_scanned_volume_cm3': round(self.total_scanned_volume_cm3, 3),
            'single_laser_rate_cm3_hr': round(self.single_laser_rate_cm3_hr, 3),
            'stitch_overhead_fraction': round(self.stitch_overhead_fraction, 4),
            'parallel_efficiency': round(self.parallel_efficiency, 4),
            'scan_time_hr': round(self.scan_time_hr, 3),
            'recoater_time_hr': round(self.recoater_time_hr, 3),
            'dwell_time_hr': round(self.dwell_time_hr, 3),
            'total_build_time_hr': round(self.total_build_time_hr, 3),
            'recoater_time_fraction': round(self.recoater_time_fraction, 4),
            'effective_build_rate_cm3_hr': round(self.effective_build_rate_cm3_hr, 3),
            'speedup_vs_1_laser': round(self.speedup_vs_1_laser, 3),
            'min_raw_layer_time_s': round(self.min_raw_layer_time_s, 3),
            'mean_layer_time_s': round(self.mean_layer_time_s, 3),
            'overheating_layers_count': self.overheating_layers_count,
            'overheating_warning': self.overheating_warning,
            'powder_mass_kg': round(self.powder_mass_kg, 4),
            'powder_cost_usd': round(self.powder_cost_usd, 2),
            'machine_cost_usd': round(self.machine_cost_usd, 2),
            'total_build_cost_usd': round(self.total_build_cost_usd, 2),
            'cost_per_part_usd': round(self.cost_per_part_usd, 2),
            'warnings': list(self.warnings),
        }


@dataclass(frozen=True)
class MultiLaserOptimizationResult:
    """Ranked 1/2/4/8-laser optimization result."""

    objective: str
    best_n_lasers: int
    best_result: MultiLaserLPBFResult
    candidates: tuple[MultiLaserLPBFResult, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'objective': self.objective, 'best_n_lasers': self.best_n_lasers,
            'best_result': self.best_result.to_dict(),
            'candidates': [c.to_dict() for c in self.candidates],
        }


def _evaluate_layers(
    preset: LPBFAlloyPreset,
    areas_mm2: np.ndarray,
    n_lasers: int,
    recoater_s: float,
    stitch_mm: float,
    plate_span_mm: float,
    enforce_min: bool,
) -> tuple[float, float, float, float, float, float, float, int]:
    """Compute scan/recoater/dwell times and layer-time thermal metrics."""
    n_boundaries = 0 if n_lasers == 1 else (1 if n_lasers == 2 else (2 if n_lasers == 4 else 4))
    stitch_frac = min((n_boundaries * stitch_mm) / plate_span_mm, 0.35)
    par_eff = _PLUME_EFFICIENCY[n_lasers] * _ZONE_BALANCE[n_lasers]
    area_rate_1 = preset.scan_speed_mm_s * preset.hatch_spacing_mm
    eff_area_rate = n_lasers * par_eff * area_rate_1 / (1.0 + stitch_frac)

    scan_s = areas_mm2 / eff_area_rate
    raw_layer_s = scan_s + recoater_s
    overheat_mask = raw_layer_s < preset.min_layer_time_s
    overheat_count = int(np.sum(overheat_mask))
    if enforce_min:
        dwell_s = np.maximum(preset.min_layer_time_s - raw_layer_s, 0.0)
    else:
        dwell_s = np.zeros_like(raw_layer_s)
    actual_layer_s = raw_layer_s + dwell_s

    return (
        stitch_frac,
        par_eff,
        float(np.sum(scan_s)) / 3600.0,
        float(recoater_s * len(areas_mm2)) / 3600.0,
        float(np.sum(dwell_s)) / 3600.0,
        float(np.min(raw_layer_s)),
        float(np.mean(actual_layer_s)),
        overheat_count,
    )


def analyze_multilaser_lpbf(spec: MultiLaserLPBFSpec) -> MultiLaserLPBFResult:
    """Evaluate multi-laser LPBF build rate, thermal layer time & part cost."""
    preset = get_lpbf_alloy_preset(spec.alloy)
    vol_cm3 = _pos(spec.part_volume_cm3, 'part_volume_cm3')
    height_mm = _pos(spec.part_height_mm, 'part_height_mm')
    if spec.n_lasers not in VALID_LASER_COUNTS:
        raise ValueError(f'n_lasers must be one of {VALID_LASER_COUNTS}, got {spec.n_lasers!r}.')
    n_parts = _pos_int(spec.n_parts_on_plate, 'n_parts_on_plate', minimum=1)
    supp_frac = _pos(spec.support_volume_fraction, 'support_volume_fraction', allow_zero=True)
    rec_s = _pos(spec.recoater_time_s, 'recoater_time_s', allow_zero=True)
    stitch_mm = _pos(spec.stitch_overlap_mm, 'stitch_overlap_mm', allow_zero=True)
    plate_span = _pos(spec.plate_span_mm, 'plate_span_mm')
    setup_hr = _pos(spec.setup_teardown_hr, 'setup_teardown_hr', allow_zero=True)
    waste_frac = _pos(spec.powder_waste_fraction, 'powder_waste_fraction', allow_zero=True)
    rate_usd_hr = (
        _DEFAULT_MACHINE_RATE_USD_HR[spec.n_lasers]
        if spec.machine_rate_usd_per_hr is None
        else _pos(spec.machine_rate_usd_per_hr, 'machine_rate_usd_per_hr')
    )

    total_part_vol = vol_cm3 * n_parts
    total_scan_vol = total_part_vol * (1.0 + supp_frac)
    if spec.layer_areas_mm2 is not None:
        arr = np.asarray(spec.layer_areas_mm2, dtype=float)
        if arr.ndim != 1 or arr.size == 0 or not np.all(np.isfinite(arr)) or np.any(arr <= 0.0):
            raise ValueError('layer_areas_mm2 must be a non-empty 1D sequence of positive finite values.')
        areas_mm2 = arr * n_parts * (1.0 + supp_frac)
        n_layers = int(arr.size)
        total_scan_vol = float(np.sum(areas_mm2) * preset.layer_thickness_mm * 1e-3)
    else:
        n_layers = max(1, int(math.ceil(height_mm / preset.layer_thickness_mm)))
        avg_area_mm2 = (total_scan_vol * 1e3) / (n_layers * preset.layer_thickness_mm)
        areas_mm2 = np.full(n_layers, avg_area_mm2, dtype=float)

    stitch_frac, par_eff, scan_hr, rec_hr, dwell_hr, min_raw_s, mean_s, overheat_cnt = _evaluate_layers(
        preset, areas_mm2, spec.n_lasers, rec_s, stitch_mm, plate_span, spec.enforce_min_layer_time
    )
    total_build_hr = scan_hr + rec_hr + dwell_hr

    # Reference 1-laser build time for true wall-clock speedup
    _, _, s1_hr, r1_hr, d1_hr, _, _, _ = _evaluate_layers(
        preset, areas_mm2, 1, rec_s, stitch_mm, plate_span, spec.enforce_min_layer_time
    )
    speedup = (s1_hr + r1_hr + d1_hr) / total_build_hr

    q1_cm3_hr = preset.scan_speed_mm_s * preset.hatch_spacing_mm * preset.layer_thickness_mm * 3.6
    eff_rate = total_part_vol / total_build_hr
    rec_frac = rec_hr / total_build_hr
    overheat_warn = (overheat_cnt > 0 and not spec.enforce_min_layer_time) or (dwell_hr / total_build_hr > 0.25)

    powder_kg = total_scan_vol * (1.0 + waste_frac) * preset.density_g_cm3 * 1e-3
    powder_cost = powder_kg * preset.powder_cost_usd_per_kg
    machine_cost = (total_build_hr + setup_hr) * rate_usd_hr
    total_cost = powder_cost + machine_cost

    warnings: list[str] = []
    if overheat_cnt > 0 and not spec.enforce_min_layer_time:
        warnings.append(f'{overheat_cnt} layers below min_layer_time ({preset.min_layer_time_s:.1f} s); overheating risk.')
    if dwell_hr / total_build_hr > 0.25:
        warnings.append('Inter-layer cooling dwell exceeds 25% of build time; add parts to plate to amortize.')
    if rec_frac > 0.45:
        warnings.append(f'Recoater-bound build ({rec_frac * 100:.1f}% recoater time); additional lasers give diminishing returns.')

    return MultiLaserLPBFResult(
        alloy_name=preset.name, n_lasers=spec.n_lasers, n_parts_on_plate=n_parts,
        n_layers=n_layers, total_scanned_volume_cm3=total_scan_vol,
        single_laser_rate_cm3_hr=q1_cm3_hr, stitch_overhead_fraction=stitch_frac,
        parallel_efficiency=par_eff, scan_time_hr=scan_hr, recoater_time_hr=rec_hr,
        dwell_time_hr=dwell_hr, total_build_time_hr=total_build_hr,
        recoater_time_fraction=rec_frac, effective_build_rate_cm3_hr=eff_rate,
        speedup_vs_1_laser=speedup, min_raw_layer_time_s=min_raw_s,
        mean_layer_time_s=mean_s, overheating_layers_count=overheat_cnt,
        overheating_warning=overheat_warn, powder_mass_kg=powder_kg,
        powder_cost_usd=powder_cost, machine_cost_usd=machine_cost,
        total_build_cost_usd=total_cost, cost_per_part_usd=total_cost / n_parts,
        warnings=tuple(warnings),
    )


def optimize_multilaser_count(
    spec: MultiLaserLPBFSpec,
    *,
    objective: str = 'min_cost',
    laser_counts: Sequence[int] = VALID_LASER_COUNTS,
) -> MultiLaserOptimizationResult:
    """Sweep 1/2/4/8-laser configurations and pick optimal count by cost or build rate."""
    if objective not in ('min_cost', 'max_build_rate'):
        raise ValueError(f'objective must be "min_cost" or "max_build_rate", got {objective!r}.')
    if not laser_counts:
        raise ValueError('laser_counts must be non-empty.')
    results = tuple(
        analyze_multilaser_lpbf(replace(spec, n_lasers=n_l, machine_rate_usd_per_hr=None))
        for n_l in laser_counts
    )
    if objective == 'min_cost':
        best = min(results, key=attrgetter('cost_per_part_usd'))
    else:
        best = max(results, key=attrgetter('effective_build_rate_cm3_hr'))
    return MultiLaserOptimizationResult(
        objective=objective, best_n_lasers=best.n_lasers, best_result=best, candidates=results,
    )


__all__ = [
    'LPBFAlloyPreset', 'LPBF_ALLOY_PRESETS', 'MultiLaserLPBFResult', 'MultiLaserLPBFSpec',
    'MultiLaserOptimizationResult', 'VALID_LASER_COUNTS', 'analyze_multilaser_lpbf',
    'get_lpbf_alloy_preset', 'optimize_multilaser_count',
]
