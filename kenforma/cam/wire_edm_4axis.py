"""CAM v13: 4-Axis Wire-EDM Taper (XY/UV), Multi-Skim Finish & Flushing Estimator.

Pure-Python + NumPy wire-EDM process planning engine covering:
- Workpiece material presets (D2 tool steel, Al 6061-T6, Ti-6Al-4V, Inconel 718,
  tungsten carbide, Cu C110).
- Rough + 1..4 skim-cut spark-gap offset & Ra surface-finish progression schedule.
- 4-axis upper/lower guide UV taper kinematics (``u = H_guide * tan(theta)``),
  diagonal cut height, and UV travel / taper-angle envelope checks.
- Flushing-height wire-break risk estimator, cutting area rate cycle time &
  brass-wire consumption/cost rollup.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np


def _pos(val: Any, name: str, *, allow_zero: bool = False) -> float:
    fval = float(val)
    if not math.isfinite(fval) or (fval < 0.0 if allow_zero else fval <= 0.0):
        bound = '>= 0' if allow_zero else '> 0'
        raise ValueError(f'{name} must be finite and {bound}, got {val!r}.')
    return fval


def _pos_int(val: Any, name: str, *, minimum: int = 0, maximum: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise TypeError(f'{name} must be an int, got {type(val).__name__}.')
    if val < minimum or (maximum is not None and val > maximum):
        raise ValueError(f'{name} must be in [{minimum}, {maximum}], got {val}.')
    return val


@dataclass(frozen=True)
class WEDMMaterialSpec:
    """Wire-EDM workpiece machinability preset (0.25 mm brass wire reference)."""

    name: str
    rough_area_rate_mm2_min: float
    rough_ra_um: float
    rough_spark_gap_mm: float
    wire_tension_n: float
    wire_feed_m_min: float


WEDM_MATERIALS: dict[str, WEDMMaterialSpec] = {
    'd2_tool_steel': WEDMMaterialSpec('d2_tool_steel', 140.0, 3.2, 0.030, 12.0, 10.0),
    'al_6061_t6': WEDMMaterialSpec('al_6061_t6', 220.0, 3.6, 0.034, 10.0, 11.0),
    'ti_6al_4v': WEDMMaterialSpec('ti_6al_4v', 85.0, 2.8, 0.026, 11.0, 10.0),
    'inconel_718': WEDMMaterialSpec('inconel_718', 75.0, 2.6, 0.025, 11.0, 9.5),
    'tungsten_carbide': WEDMMaterialSpec('tungsten_carbide', 45.0, 1.8, 0.020, 10.0, 8.5),
    'copper_c110': WEDMMaterialSpec('copper_c110', 190.0, 3.0, 0.032, 10.0, 10.5),
}


def get_wedm_material(name: str) -> WEDMMaterialSpec:
    """Return a named wire-EDM material preset."""
    if name not in WEDM_MATERIALS:
        raise KeyError(f'Unknown material {name!r}; expected one of {sorted(WEDM_MATERIALS)}.')
    return WEDM_MATERIALS[name]


# Skim pass multipliers: (spark_gap_ratio, stock_allowance_mm, ra_ratio, speed_mult, wire_feed_mult)
_SKIM_SCHEDULE: tuple[tuple[float, float, float, float, float], ...] = (
    (1.00, 0.000, 1.00, 1.00, 1.00),  # Pass 0: rough
    (0.55, 0.018, 0.44, 1.65, 0.85),  # Pass 1: skim 1
    (0.32, 0.008, 0.22, 2.20, 0.70),  # Pass 2: skim 2
    (0.20, 0.003, 0.11, 2.60, 0.60),  # Pass 3: skim 3
    (0.14, 0.001, 0.06, 2.90, 0.55),  # Pass 4: skim 4
)


@dataclass(frozen=True)
class UVTaperKinematicsResult:
    """4-axis upper/lower guide UV taper kinematics and envelope check."""

    taper_angle_deg: float
    workpiece_height_mm: float
    guide_span_mm: float
    effective_cut_height_mm: float
    u_upper_mm: float
    u_lower_mm: float
    uv_total_offset_mm: float
    within_uv_travel: bool
    within_taper_limit: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'taper_angle_deg': round(self.taper_angle_deg, 4),
            'workpiece_height_mm': round(self.workpiece_height_mm, 3),
            'guide_span_mm': round(self.guide_span_mm, 3),
            'effective_cut_height_mm': round(self.effective_cut_height_mm, 3),
            'u_upper_mm': round(self.u_upper_mm, 4), 'u_lower_mm': round(self.u_lower_mm, 4),
            'uv_total_offset_mm': round(self.uv_total_offset_mm, 4),
            'within_uv_travel': self.within_uv_travel, 'within_taper_limit': self.within_taper_limit,
        }


@dataclass(frozen=True)
class WEDMPassResult:
    """Single rough or skim wire-EDM pass parameters and timing."""

    pass_index: int
    pass_kind: str
    spark_gap_mm: float
    wire_offset_mm: float
    area_rate_mm2_min: float
    linear_feed_mm_min: float
    surface_finish_ra_um: float
    pass_time_min: float
    wire_consumed_m: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'pass_index': self.pass_index, 'pass_kind': self.pass_kind,
            'spark_gap_mm': round(self.spark_gap_mm, 5),
            'wire_offset_mm': round(self.wire_offset_mm, 5),
            'area_rate_mm2_min': round(self.area_rate_mm2_min, 2),
            'linear_feed_mm_min': round(self.linear_feed_mm_min, 4),
            'surface_finish_ra_um': round(self.surface_finish_ra_um, 4),
            'pass_time_min': round(self.pass_time_min, 3),
            'wire_consumed_m': round(self.wire_consumed_m, 3),
        }


@dataclass(frozen=True)
class WireEDM4AxisSpec:
    """4-axis wire-EDM job and machine configuration."""

    material: str
    workpiece_height_mm: float
    contour_length_mm: float
    wire_diameter_mm: float = 0.25
    n_skim_passes: int = 2
    taper_angle_deg: float = 0.0
    lower_guide_gap_mm: float = 0.2
    upper_guide_gap_mm: float = 0.2
    program_plane_z_mm: float = 0.0
    max_uv_travel_mm: float = 80.0
    max_taper_deg: float = 30.0
    target_ra_um: float = 0.8
    wire_cost_usd_per_kg: float = 18.0


@dataclass(frozen=True)
class WireEDM4AxisResult:
    """Complete 4-axis wire-EDM pass schedule, taper kinematics & wire-break audit."""

    material_name: str
    wire_diameter_mm: float
    n_total_passes: int
    taper: UVTaperKinematicsResult
    passes: tuple[WEDMPassResult, ...]
    flushing_efficiency: float
    wire_break_risk_index: float
    wire_break_risk_tier: str
    achieved_ra_um: float
    meets_ra_target: bool
    total_cycle_time_min: float
    total_wire_consumed_m: float
    wire_mass_kg: float
    wire_cost_usd: float
    warnings: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            'material_name': self.material_name, 'wire_diameter_mm': round(self.wire_diameter_mm, 4),
            'n_total_passes': self.n_total_passes, 'taper': self.taper.to_dict(),
            'passes': [p.to_dict() for p in self.passes],
            'flushing_efficiency': round(self.flushing_efficiency, 4),
            'wire_break_risk_index': round(self.wire_break_risk_index, 4),
            'wire_break_risk_tier': self.wire_break_risk_tier,
            'achieved_ra_um': round(self.achieved_ra_um, 4),
            'meets_ra_target': self.meets_ra_target,
            'total_cycle_time_min': round(self.total_cycle_time_min, 3),
            'total_wire_consumed_m': round(self.total_wire_consumed_m, 3),
            'wire_mass_kg': round(self.wire_mass_kg, 4),
            'wire_cost_usd': round(self.wire_cost_usd, 3),
            'warnings': list(self.warnings),
        }


def compute_4axis_uv_taper(
    workpiece_height_mm: float,
    taper_angle_deg: float,
    *,
    lower_guide_gap_mm: float = 0.2,
    upper_guide_gap_mm: float = 0.2,
    program_plane_z_mm: float = 0.0,
    max_uv_travel_mm: float = 80.0,
    max_taper_deg: float = 30.0,
) -> UVTaperKinematicsResult:
    """Compute 4-axis upper/lower guide UV taper offsets and travel limits."""
    hw = _pos(workpiece_height_mm, 'workpiece_height_mm')
    theta = _pos(taper_angle_deg, 'taper_angle_deg', allow_zero=True)
    if theta >= 60.0:
        raise ValueError(f'taper_angle_deg must be < 60 deg, got {theta}.')
    g_lo = _pos(lower_guide_gap_mm, 'lower_guide_gap_mm', allow_zero=True)
    g_up = _pos(upper_guide_gap_mm, 'upper_guide_gap_mm', allow_zero=True)
    z_prog = _pos(program_plane_z_mm, 'program_plane_z_mm', allow_zero=True)
    if z_prog > hw:
        raise ValueError(f'program_plane_z_mm ({z_prog}) cannot exceed workpiece_height_mm ({hw}).')
    max_uv = _pos(max_uv_travel_mm, 'max_uv_travel_mm')
    max_ang = _pos(max_taper_deg, 'max_taper_deg')

    rad = math.radians(theta)
    tan_t = math.tan(rad)
    h_guide = hw + g_lo + g_up
    u_up = (hw + g_up - z_prog) * tan_t
    u_lo = -(z_prog + g_lo) * tan_t
    uv_tot = h_guide * tan_t
    eff_h = hw / math.cos(rad)

    return UVTaperKinematicsResult(
        taper_angle_deg=theta, workpiece_height_mm=hw, guide_span_mm=h_guide,
        effective_cut_height_mm=eff_h, u_upper_mm=u_up, u_lower_mm=u_lo,
        uv_total_offset_mm=uv_tot, within_uv_travel=(uv_tot <= max_uv),
        within_taper_limit=(theta <= max_ang),
    )


def analyze_wire_edm_4axis(spec: WireEDM4AxisSpec) -> WireEDM4AxisResult:
    """Plan rough + 1..4 skim passes, 4-axis UV taper, flushing risk & wire cost."""
    mat = get_wedm_material(spec.material)
    contour = _pos(spec.contour_length_mm, 'contour_length_mm')
    d_wire = _pos(spec.wire_diameter_mm, 'wire_diameter_mm')
    if not (0.05 <= d_wire <= 0.35):
        raise ValueError(f'wire_diameter_mm must be in [0.05, 0.35], got {d_wire}.')
    n_skims = _pos_int(spec.n_skim_passes, 'n_skim_passes', minimum=0, maximum=4)
    target_ra = _pos(spec.target_ra_um, 'target_ra_um')
    wire_cost_kg = _pos(spec.wire_cost_usd_per_kg, 'wire_cost_usd_per_kg', allow_zero=True)

    taper = compute_4axis_uv_taper(
        spec.workpiece_height_mm, spec.taper_angle_deg,
        lower_guide_gap_mm=spec.lower_guide_gap_mm, upper_guide_gap_mm=spec.upper_guide_gap_mm,
        program_plane_z_mm=spec.program_plane_z_mm, max_uv_travel_mm=spec.max_uv_travel_mm,
        max_taper_deg=spec.max_taper_deg,
    )

    # Flushing efficiency degrades with open nozzle standoff, tall parts & steep taper
    excess_gap = max(spec.upper_guide_gap_mm - 0.5, 0.0) + max(spec.lower_guide_gap_mm - 0.5, 0.0)
    gap_factor = 1.0 / (1.0 + 0.04 * excess_gap)
    height_factor = 1.0 / (1.0 + 0.002 * max(taper.effective_cut_height_mm - 80.0, 0.0))
    taper_factor = 1.0 / (1.0 + 0.015 * max(spec.taper_angle_deg - 10.0, 0.0))
    flush_eff = float(np.clip(gap_factor * height_factor * taper_factor, 0.25, 1.0))

    # Wire-break risk index (0 = benign, > 0.65 = HIGH)
    thin_wire_pen = max((0.25 - d_wire) / 0.20, 0.0) * 0.35
    risk_idx = float(np.clip((1.0 - flush_eff) * 1.35 + thin_wire_pen, 0.0, 1.5))
    risk_tier = 'HIGH' if risk_idx >= 0.65 else ('MODERATE' if risk_idx >= 0.30 else 'LOW')

    # Wire-diameter scaling relative to 0.25 mm reference brass wire
    wire_scale = (d_wire / 0.25) ** 0.75
    base_rate = mat.rough_area_rate_mm2_min * wire_scale * flush_eff

    # Cumulative remaining stock allowances for each pass
    stock_after = [0.0] * (n_skims + 1)
    for idx in range(n_skims - 1, -1, -1):
        stock_after[idx] = stock_after[idx + 1] + _SKIM_SCHEDULE[idx + 1][1]

    passes: list[WEDMPassResult] = []
    for idx in range(n_skims + 1):
        gap_ratio, _, ra_ratio, speed_mult, wfeed_mult = _SKIM_SCHEDULE[idx]
        spark_gap = mat.rough_spark_gap_mm * gap_ratio
        offset = 0.5 * d_wire + spark_gap + stock_after[idx]
        area_rate = base_rate * speed_mult
        feed = area_rate / taper.effective_cut_height_mm
        ra_um = mat.rough_ra_um * ra_ratio
        t_min = contour / feed
        w_m = mat.wire_feed_m_min * wfeed_mult * t_min
        passes.append(WEDMPassResult(
            pass_index=idx, pass_kind=('rough' if idx == 0 else f'skim_{idx}'),
            spark_gap_mm=spark_gap, wire_offset_mm=offset, area_rate_mm2_min=area_rate,
            linear_feed_mm_min=feed, surface_finish_ra_um=ra_um,
            pass_time_min=t_min, wire_consumed_m=w_m,
        ))

    total_time = float(sum(p.pass_time_min for p in passes))
    total_wire_m = float(sum(p.wire_consumed_m for p in passes))
    # Brass wire density 8500 kg/m^3
    wire_area_m2 = 0.25 * math.pi * ((d_wire * 1e-3) ** 2)
    wire_mass_kg = wire_area_m2 * total_wire_m * 8500.0
    achieved_ra = passes[-1].surface_finish_ra_um
    meets_ra = achieved_ra <= target_ra

    warnings: list[str] = []
    if not taper.within_uv_travel:
        warnings.append(f'UV offset ({taper.uv_total_offset_mm:.2f} mm) exceeds max_uv_travel_mm ({spec.max_uv_travel_mm:.2f}).')
    if not taper.within_taper_limit:
        warnings.append(f'taper_angle ({spec.taper_angle_deg:.1f} deg) exceeds max_taper_deg ({spec.max_taper_deg:.1f}).')
    if risk_tier == 'HIGH':
        warnings.append(f'HIGH wire-break risk ({risk_idx:.2f}); reduce nozzle standoff gap or derate roughing power.')
    if not meets_ra:
        warnings.append(f'achieved Ra ({achieved_ra:.2f} um) > target ({target_ra:.2f} um); add skim passes.')

    return WireEDM4AxisResult(
        material_name=mat.name, wire_diameter_mm=d_wire, n_total_passes=len(passes),
        taper=taper, passes=tuple(passes), flushing_efficiency=flush_eff,
        wire_break_risk_index=risk_idx, wire_break_risk_tier=risk_tier,
        achieved_ra_um=achieved_ra, meets_ra_target=meets_ra,
        total_cycle_time_min=total_time, total_wire_consumed_m=total_wire_m,
        wire_mass_kg=wire_mass_kg, wire_cost_usd=wire_mass_kg * wire_cost_kg,
        warnings=tuple(warnings),
    )


__all__ = [
    'UVTaperKinematicsResult', 'WEDMMaterialSpec', 'WEDM_MATERIALS',
    'WEDMPassResult', 'WireEDM4AxisResult', 'WireEDM4AxisSpec',
    'analyze_wire_edm_4axis', 'compute_4axis_uv_taper', 'get_wedm_material',
]
