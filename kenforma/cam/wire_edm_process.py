"""Wire-EDM multi-pass rough/skim offset, spark gap, taper UV, wire-break & Ra planner."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(value: Any, name: str) -> float:
    if not isinstance(value, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(value).__name__}")
    val = float(value.to(mm).magnitude)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite")
    return val


@dataclass(frozen=True)
class WireEdmSpec:
    """Wire-EDM workpiece, electrode wire, taper & pass-count specification."""

    workpiece_material: str = "D2_tool_steel"  # D2_tool_steel, WC_carbide, Ti6Al4V, Al6061
    workpiece_height: Quantity = 40.0 * mm
    wire_diameter: Quantity = 0.25 * mm
    wire_material: str = "brass"  # brass, zinc_coated, molybdenum
    wire_tension_n: float = 12.0
    n_skim_passes: int = 3
    taper_angle_deg: float = 1.5
    upper_guide_height: Quantity = 55.0 * mm
    lower_guide_depth: Quantity = 10.0 * mm
    flushing_pressure_bar: float = 8.0
    cut_perimeter_length: Quantity = 120.0 * mm

    def validate(self) -> dict[str, float]:
        h_wp = _to_mm(self.workpiece_height, "workpiece_height")
        d_w = _to_mm(self.wire_diameter, "wire_diameter")
        z_u = _to_mm(self.upper_guide_height, "upper_guide_height")
        z_l = _to_mm(self.lower_guide_depth, "lower_guide_depth")
        perim = _to_mm(self.cut_perimeter_length, "cut_perimeter_length")
        if h_wp <= 0.0 or d_w <= 0.0 or perim <= 0.0:
            raise ValueError("workpiece_height, wire_diameter, and cut_perimeter_length must be > 0")
        if z_u <= h_wp or z_l <= 0.0:
            raise ValueError("upper_guide_height must exceed workpiece_height and lower_guide_depth > 0")
        if self.wire_tension_n <= 0.0 or self.flushing_pressure_bar <= 0.0:
            raise ValueError("wire_tension_n and flushing_pressure_bar must be > 0")
        if not (0 <= self.n_skim_passes <= 5):
            raise ValueError("n_skim_passes must be in [0, 5]")
        if not (0.0 <= self.taper_angle_deg <= 30.0):
            raise ValueError("taper_angle_deg must be in [0, 30]")
        if self.workpiece_material not in _MATERIAL_TABLE:
            raise ValueError(f"Unsupported workpiece_material: {self.workpiece_material}")
        if self.wire_material not in _WIRE_TABLE:
            raise ValueError(f"Unsupported wire_material: {self.wire_material}")
        return {"h_wp": h_wp, "d_w": d_w, "z_u": z_u, "z_l": z_l, "perim": perim}


# (base_area_rate_mm2_min, rough_spark_gap_mm, rough_ra_um, break_sensitivity)
_MATERIAL_TABLE: dict[str, tuple[float, float, float, float]] = {
    "D2_tool_steel": (180.0, 0.032, 3.2, 1.00),
    "WC_carbide": (95.0, 0.022, 1.8, 1.35),
    "Ti6Al4V": (120.0, 0.028, 2.8, 1.25),
    "Al6061": (260.0, 0.038, 3.8, 0.90),
}

# (uts_mpa, speed_multiplier)
_WIRE_TABLE: dict[str, tuple[float, float]] = {
    "brass": (950.0, 1.00),
    "zinc_coated": (980.0, 1.22),
    "molybdenum": (1850.0, 0.92),
}


@dataclass(frozen=True)
class WireEdmPass:
    """Single Wire-EDM rough or skim pass offset and cutting parameters."""

    pass_index: int
    pass_type: str
    spark_gap_mm: float
    stock_remaining_mm: float
    total_offset_mm: float
    linear_speed_mm_min: float
    predicted_ra_um: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "pass_index": int(self.pass_index),
            "pass_type": self.pass_type,
            "spark_gap_mm": float(self.spark_gap_mm),
            "stock_remaining_mm": float(self.stock_remaining_mm),
            "total_offset_mm": float(self.total_offset_mm),
            "linear_speed_mm_min": float(self.linear_speed_mm_min),
            "predicted_ra_um": float(self.predicted_ra_um),
        }


@dataclass(frozen=True)
class WireEdmResult:
    """Complete Wire-EDM multi-pass schedule, taper UV offset & wire-break risk."""

    workpiece_material: str
    wire_material: str
    total_passes: int
    rough_area_rate_mm2_min: float
    final_ra_um: float
    total_cycle_time_min: float
    upper_guide_uv_offset_mm: float
    lower_guide_uv_offset_mm: float
    wire_tensile_utilization: float
    wire_break_risk_index: float
    wire_break_safe: bool
    passes: tuple[WireEdmPass, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "workpiece_material": self.workpiece_material,
            "wire_material": self.wire_material,
            "total_passes": int(self.total_passes),
            "rough_area_rate_mm2_min": float(self.rough_area_rate_mm2_min),
            "final_ra_um": float(self.final_ra_um),
            "total_cycle_time_min": float(self.total_cycle_time_min),
            "upper_guide_uv_offset_mm": float(self.upper_guide_uv_offset_mm),
            "lower_guide_uv_offset_mm": float(self.lower_guide_uv_offset_mm),
            "wire_tensile_utilization": float(self.wire_tensile_utilization),
            "wire_break_risk_index": float(self.wire_break_risk_index),
            "wire_break_safe": bool(self.wire_break_safe),
            "passes": [p.to_dict() for p in self.passes],
        }


WIRE_EDM_PRESETS: dict[str, WireEdmSpec] = {
    "d2_punch_die_high_precision": WireEdmSpec(
        workpiece_material="D2_tool_steel",
        workpiece_height=40.0 * mm,
        wire_diameter=0.25 * mm,
        wire_material="zinc_coated",
        wire_tension_n=12.0,
        n_skim_passes=3,
        taper_angle_deg=0.75,
        upper_guide_height=55.0 * mm,
        lower_guide_depth=10.0 * mm,
        flushing_pressure_bar=9.0,
        cut_perimeter_length=140.0 * mm,
    ),
    "carbide_extrusion_die": WireEdmSpec(
        workpiece_material="WC_carbide",
        workpiece_height=28.0 * mm,
        wire_diameter=0.20 * mm,
        wire_material="brass",
        wire_tension_n=8.5,
        n_skim_passes=4,
        taper_angle_deg=2.0,
        upper_guide_height=42.0 * mm,
        lower_guide_depth=8.0 * mm,
        flushing_pressure_bar=10.0,
        cut_perimeter_length=90.0 * mm,
    ),
    "ti64_fir_tree_root": WireEdmSpec(
        workpiece_material="Ti6Al4V",
        workpiece_height=50.0 * mm,
        wire_diameter=0.25 * mm,
        wire_material="zinc_coated",
        wire_tension_n=13.0,
        n_skim_passes=2,
        taper_angle_deg=0.0,
        upper_guide_height=65.0 * mm,
        lower_guide_depth=10.0 * mm,
        flushing_pressure_bar=11.0,
        cut_perimeter_length=110.0 * mm,
    ),
}


def plan_wire_edm_process(spec: WireEdmSpec) -> WireEdmResult:
    """Compute multi-pass Wire-EDM offsets, taper UV shift, cycle time, Ra & wire-break risk."""
    d = spec.validate()
    h_wp = d["h_wp"]
    d_w = d["d_w"]
    z_u = d["z_u"]
    z_l = d["z_l"]
    perim = d["perim"]

    base_rate, rough_gap, rough_ra, break_sens = _MATERIAL_TABLE[spec.workpiece_material]
    wire_uts_mpa, wire_speed_mult = _WIRE_TABLE[spec.wire_material]

    # Effective rough area cutting rate scales with wire diameter and flushing
    diam_scale = (d_w / 0.25) ** 0.75
    flush_scale = min(1.15, (spec.flushing_pressure_bar / 8.0) ** 0.25)
    taper_penalty = max(0.70, 1.0 - 0.012 * spec.taper_angle_deg)
    rough_area_rate = base_rate * wire_speed_mult * diam_scale * flush_scale * taper_penalty
    rough_linear_speed = rough_area_rate / h_wp

    # Stock allowance schedule before each skim pass (mm)
    skim_stock_steps = [0.025, 0.012, 0.006, 0.003, 0.0015]
    active_skims = skim_stock_steps[: spec.n_skim_passes]
    r_wire = 0.5 * d_w

    passes: list[WireEdmPass] = []
    total_time_min = 0.0

    # Rough pass (pass 0)
    rough_stock = sum(active_skims)
    rough_offset = r_wire + rough_gap + rough_stock
    passes.append(
        WireEdmPass(
            pass_index=0,
            pass_type="rough",
            spark_gap_mm=float(rough_gap),
            stock_remaining_mm=float(rough_stock),
            total_offset_mm=float(rough_offset),
            linear_speed_mm_min=float(rough_linear_speed),
            predicted_ra_um=float(rough_ra),
        )
    )
    total_time_min += perim / max(1e-4, rough_linear_speed)

    # Skim passes (1..n_skim_passes)
    remaining = rough_stock
    cur_ra = rough_ra
    for idx, cut_allowance in enumerate(active_skims, start=1):
        remaining = max(0.0, remaining - cut_allowance)
        gap_i = rough_gap * (0.58 ** idx)
        offset_i = r_wire + gap_i + remaining
        # Skim passes run faster linearly than rough cut
        skim_speed = rough_linear_speed * (1.55 + 0.35 * idx)
        cur_ra = rough_ra * (0.48 ** idx)
        passes.append(
            WireEdmPass(
                pass_index=idx,
                pass_type=f"skim_{idx}",
                spark_gap_mm=float(gap_i),
                stock_remaining_mm=float(remaining),
                total_offset_mm=float(offset_i),
                linear_speed_mm_min=float(skim_speed),
                predicted_ra_um=float(cur_ra),
            )
        )
        total_time_min += perim / max(1e-4, skim_speed)

    # Taper UV guide offsets relative to workpiece mid-plane (program Z = 0 at bottom of workpiece)
    tan_theta = math.tan(math.radians(spec.taper_angle_deg))
    upper_uv_mm = z_u * tan_theta
    lower_uv_mm = -z_l * tan_theta

    # Wire-break risk index (< 1.0 safe)
    wire_area_mm2 = math.pi * (r_wire ** 2)
    wire_break_force_n = wire_uts_mpa * wire_area_mm2
    tension_util = spec.wire_tension_n / max(1e-6, wire_break_force_n)
    height_flush_factor = (h_wp / 45.0) / max(0.4, (spec.flushing_pressure_bar / 8.0) ** 0.5)
    wire_break_risk = (tension_util / 0.55) * (0.55 + 0.45 * height_flush_factor) * break_sens
    wire_break_safe = wire_break_risk < 1.0 and tension_util < 0.70

    return WireEdmResult(
        workpiece_material=spec.workpiece_material,
        wire_material=spec.wire_material,
        total_passes=len(passes),
        rough_area_rate_mm2_min=float(rough_area_rate),
        final_ra_um=float(passes[-1].predicted_ra_um),
        total_cycle_time_min=float(total_time_min),
        upper_guide_uv_offset_mm=float(upper_uv_mm),
        lower_guide_uv_offset_mm=float(lower_uv_mm),
        wire_tensile_utilization=float(tension_util),
        wire_break_risk_index=float(wire_break_risk),
        wire_break_safe=bool(wire_break_safe),
        passes=tuple(passes),
    )
