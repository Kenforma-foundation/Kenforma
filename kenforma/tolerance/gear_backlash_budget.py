"""Multi-Stage Gear-Train Mesh Backlash & Indexing Error Budget (AGMA / ISO 1328).

Pure-Python + NumPy precision gear-train tolerance budget (zero OCC, PyQt6, or
OpenGL dependencies):
  - Per-stage mesh backlash contributors: center-distance tolerance
    ``2 * dC * tan(alpha)``, pinion/gear tooth-thickness thinning, pitch-circle
    runout (TIR), bearing radial clearance, and differential housing-vs-gear
    thermal expansion.
  - Reflection through downstream stage gear ratios to the final output shaft
    in arcminutes (worst-case & RSS).
  - Ranked variance-contribution Pareto and thermal binding-risk audit.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import asdict, dataclass
import math
from typing import Any

import numpy as np

__all__ = [
    'BacklashContributor',
    'GearStageBacklashResult',
    'GearStageBacklashSpec',
    'GearTrainBacklashBudgetResult',
    'analyze_gear_train_backlash_budget',
]

_RAD_TO_ARCMIN = (180.0 / math.pi) * 60.0


def _req_len_mm(val: Any, name: str, *, allow_zero: bool = True) -> float:
    if isinstance(val, (int, float, bool)) or not hasattr(val, 'to'):
        raise TypeError(f'{name} requires a length Quantity (e.g. 0.02 * mm), got {type(val).__name__}.')
    try:
        mag = float(val.to('mm').magnitude)
    except Exception as exc:
        raise TypeError(f'{name} must be a length Quantity: {exc}') from exc
    if not math.isfinite(mag) or (mag < 0.0 if allow_zero else mag <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound} mm, got {val!r}.')
    return mag


def _req_float(val: Any, name: str, *, min_val: float | None = None, strict_min: bool = False) -> float:
    if isinstance(val, bool) or not isinstance(val, (int, float, np.floating, np.integer)):
        raise TypeError(f'{name} must be a real number, got {type(val).__name__}.')
    f = float(val)
    if not math.isfinite(f):
        raise ValueError(f'{name} must be finite, got {val!r}.')
    if min_val is not None:
        if strict_min and f <= min_val:
            raise ValueError(f'{name} must be > {min_val}, got {f}.')
        if not strict_min and f < min_val:
            raise ValueError(f'{name} must be >= {min_val}, got {f}.')
    return f


def _req_int(val: Any, name: str, *, min_val: int) -> int:
    if isinstance(val, bool) or not isinstance(val, (int, np.integer)):
        raise TypeError(f'{name} must be an integer, got {type(val).__name__}.')
    iv = int(val)
    if iv < min_val:
        raise ValueError(f'{name} must be >= {min_val}, got {iv}.')
    return iv


def _pareto_sort_key(item: BacklashContributor) -> tuple[float, str, str]:
    return (-item.variance_pct, item.stage_name, item.source)


@dataclass(frozen=True)
class GearStageBacklashSpec:
    """Single spur/helical gear-mesh stage backlash specification."""

    name: str
    module: Any
    z_pinion: int
    z_gear: int
    center_distance_tol: Any
    pinion_tooth_thinning: Any
    gear_tooth_thinning: Any
    pinion_runout: Any
    gear_runout: Any
    bearing_radial_clearance: Any
    pressure_angle_deg: float = 20.0
    housing_cte_per_k: float = 23.6e-6
    gear_cte_per_k: float = 11.5e-6
    delta_temp_c: float = 0.0


@dataclass(frozen=True)
class BacklashContributor:
    """Individual backlash tolerance contributor reflected to output shaft."""

    stage_name: str
    source: str
    linear_mm: float
    stage_arcmin: float
    output_arcmin: float
    variance_pct: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GearStageBacklashResult:
    """Per-stage backlash breakdown before and after reflection to output shaft."""

    name: str
    stage_ratio: float
    downstream_ratio: float
    center_distance_mm: float
    gear_pitch_radius_mm: float
    linear_cd_mm: float
    linear_tooth_mm: float
    linear_runout_mm: float
    linear_bearing_mm: float
    linear_thermal_mm: float
    stage_wc_arcmin: float
    stage_rss_arcmin: float
    output_wc_arcmin: float
    output_rss_arcmin: float
    output_thermal_arcmin: float
    thermal_binding_risk: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class GearTrainBacklashBudgetResult:
    """Multi-stage gear-train output backlash budget (WC, RSS, Pareto & audit)."""

    n_stages: int
    total_gear_ratio: float
    stages: tuple[GearStageBacklashResult, ...]
    pareto_contributors: tuple[BacklashContributor, ...]
    thermal_shift_output_arcmin: float
    tolerance_wc_output_arcmin: float
    tolerance_rss_output_arcmin: float
    total_wc_output_arcmin: float
    total_rss_output_arcmin: float
    thermal_binding_risk: bool
    max_allowed_arcmin: float | None
    passes_wc: bool
    passes_rss: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_stages': self.n_stages,
            'total_gear_ratio': self.total_gear_ratio,
            'stages': [s.to_dict() for s in self.stages],
            'pareto_contributors': [c.to_dict() for c in self.pareto_contributors],
            'thermal_shift_output_arcmin': self.thermal_shift_output_arcmin,
            'tolerance_wc_output_arcmin': self.tolerance_wc_output_arcmin,
            'tolerance_rss_output_arcmin': self.tolerance_rss_output_arcmin,
            'total_wc_output_arcmin': self.total_wc_output_arcmin,
            'total_rss_output_arcmin': self.total_rss_output_arcmin,
            'thermal_binding_risk': self.thermal_binding_risk,
            'max_allowed_arcmin': self.max_allowed_arcmin,
            'passes_wc': self.passes_wc,
            'passes_rss': self.passes_rss,
        }


def analyze_gear_train_backlash_budget(
    stages: Sequence[GearStageBacklashSpec],
    *,
    max_allowed_backlash_arcmin: float | None = None,
) -> GearTrainBacklashBudgetResult:
    """Compute multi-stage gear-train mesh backlash & output indexing error budget."""
    if not stages:
        raise ValueError('stages must contain at least one GearStageBacklashSpec.')
    max_allow: float | None = None
    if max_allowed_backlash_arcmin is not None:
        max_allow = _req_float(max_allowed_backlash_arcmin, 'max_allowed_backlash_arcmin', min_val=0.0, strict_min=True)

    # Pre-validate stage ratios to compute downstream reflection denominators.
    ratios: list[float] = []
    for st in stages:
        z_p = _req_int(st.z_pinion, f'{st.name}.z_pinion', min_val=6)
        z_g = _req_int(st.z_gear, f'{st.name}.z_gear', min_val=6)
        ratios.append(float(z_g) / float(z_p))

    n_st = len(stages)
    downstream_ratios: list[float] = [1.0] * n_st
    running = 1.0
    for idx in range(n_st - 1, -1, -1):
        downstream_ratios[idx] = running
        running *= ratios[idx]
    total_ratio = running

    stage_results: list[GearStageBacklashResult] = []
    raw_contributors: list[tuple[str, str, float, float, float]] = []
    total_thermal_out = 0.0
    any_binding = False

    for idx, st in enumerate(stages):
        mod_mm = _req_len_mm(st.module, f'{st.name}.module', allow_zero=False)
        dc_mm = _req_len_mm(st.center_distance_tol, f'{st.name}.center_distance_tol')
        ds_p = _req_len_mm(st.pinion_tooth_thinning, f'{st.name}.pinion_tooth_thinning')
        ds_g = _req_len_mm(st.gear_tooth_thinning, f'{st.name}.gear_tooth_thinning')
        e_p = _req_len_mm(st.pinion_runout, f'{st.name}.pinion_runout')
        e_g = _req_len_mm(st.gear_runout, f'{st.name}.gear_runout')
        c_brg = _req_len_mm(st.bearing_radial_clearance, f'{st.name}.bearing_radial_clearance')
        alpha_deg = _req_float(st.pressure_angle_deg, f'{st.name}.pressure_angle_deg', min_val=10.0)
        if alpha_deg >= 35.0:
            raise ValueError(f'{st.name}.pressure_angle_deg must be < 35.0 deg, got {alpha_deg}.')
        cte_h = _req_float(st.housing_cte_per_k, f'{st.name}.housing_cte_per_k', min_val=0.0)
        cte_g = _req_float(st.gear_cte_per_k, f'{st.name}.gear_cte_per_k', min_val=0.0)
        dt_c = _req_float(st.delta_temp_c, f'{st.name}.delta_temp_c')

        tan_a = math.tan(math.radians(alpha_deg))
        d_p = mod_mm * st.z_pinion
        d_g = mod_mm * st.z_gear
        r_g = 0.5 * d_g
        c_nom = 0.5 * (d_p + d_g)
        r_down = downstream_ratios[idx]

        # Linear circumferential backlash components at pitch circle (mm).
        b_cd = 2.0 * dc_mm * tan_a
        b_tooth = ds_p + ds_g
        b_runout = (e_p + e_g) * tan_a
        b_brg = 2.0 * c_brg * tan_a
        b_therm = 2.0 * c_nom * (cte_h - cte_g) * dt_c * tan_a

        binding = bool(b_tooth + b_therm < 0.0)
        any_binding = any_binding or binding

        comps = (
            ('center_distance', b_cd),
            ('tooth_thinning', b_tooth),
            ('pitch_runout', b_runout),
            ('bearing_clearance', b_brg),
        )
        stage_arc_vals: list[float] = []
        out_arc_vals: list[float] = []
        for src_name, lin_mm in comps:
            st_arc = (lin_mm / r_g) * _RAD_TO_ARCMIN
            out_arc = st_arc / r_down
            stage_arc_vals.append(st_arc)
            out_arc_vals.append(out_arc)
            raw_contributors.append((st.name, src_name, lin_mm, st_arc, out_arc))

        st_therm_arc = (b_therm / r_g) * _RAD_TO_ARCMIN
        out_therm_arc = st_therm_arc / r_down
        total_thermal_out += out_therm_arc

        st_wc = sum(stage_arc_vals) + st_therm_arc
        st_rss = math.sqrt(sum(v * v for v in stage_arc_vals)) + st_therm_arc
        out_wc = sum(out_arc_vals) + out_therm_arc
        out_rss = math.sqrt(sum(v * v for v in out_arc_vals)) + out_therm_arc

        stage_results.append(GearStageBacklashResult(
            st.name, float(ratios[idx]), float(r_down), float(c_nom), float(r_g),
            float(b_cd), float(b_tooth), float(b_runout), float(b_brg), float(b_therm),
            float(st_wc), float(st_rss), float(out_wc), float(out_rss), float(out_therm_arc),
            binding,
        ))

    tol_wc_out = sum(item[4] for item in raw_contributors)
    sum_sq = sum(item[4] * item[4] for item in raw_contributors)
    tol_rss_out = math.sqrt(sum_sq)
    total_wc = max(0.0, tol_wc_out + total_thermal_out)
    total_rss = max(0.0, tol_rss_out + total_thermal_out)

    pareto_list: list[BacklashContributor] = []
    for st_name, src_name, lin_mm, st_arc, out_arc in raw_contributors:
        var_pct = (100.0 * (out_arc * out_arc) / sum_sq) if sum_sq > 1e-18 else 0.0
        pareto_list.append(BacklashContributor(
            st_name, src_name, float(lin_mm), float(st_arc), float(out_arc), float(var_pct),
        ))
    pareto_list.sort(key=_pareto_sort_key)

    passes_wc = bool((not any_binding) and (max_allow is None or total_wc <= max_allow))
    passes_rss = bool((not any_binding) and (max_allow is None or total_rss <= max_allow))

    return GearTrainBacklashBudgetResult(
        n_stages=n_st,
        total_gear_ratio=float(total_ratio),
        stages=tuple(stage_results),
        pareto_contributors=tuple(pareto_list),
        thermal_shift_output_arcmin=float(total_thermal_out),
        tolerance_wc_output_arcmin=float(tol_wc_out),
        tolerance_rss_output_arcmin=float(tol_rss_out),
        total_wc_output_arcmin=float(total_wc),
        total_rss_output_arcmin=float(total_rss),
        thermal_binding_risk=any_binding,
        max_allowed_arcmin=max_allow,
        passes_wc=passes_wc,
        passes_rss=passes_rss,
    )
