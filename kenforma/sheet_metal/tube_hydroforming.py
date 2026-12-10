"""Tube hydroforming process window, FLD thinning, wrinkling/burst & clamp tonnage."""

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
class TubeHydroformMaterial:
    """Hollomon hardening and FLD properties for tube hydroforming."""

    name: str
    yield_mpa: float
    uts_mpa: float
    strength_coeff_k_mpa: float
    strain_hardening_n: float
    r_anisotropy: float
    elastic_modulus_gpa: float
    fld0_major_strain: float


@dataclass(frozen=True)
class TubeHydroformSpec:
    """Tube and die cavity specification for internal high-pressure hydroforming."""

    outer_diameter: Quantity = 60.0 * mm
    wall_thickness: Quantity = 2.0 * mm
    tube_length: Quantity = 450.0 * mm
    expansion_zone_length: Quantity = 220.0 * mm
    target_expansion_ratio: float = 1.22
    die_corner_radius: Quantity = 8.0 * mm
    axial_feed_stroke: Quantity = 28.0 * mm
    applied_pressure_mpa: float = 120.0
    friction_coeff: float = 0.06
    material: TubeHydroformMaterial = TubeHydroformMaterial(
        name="HSLA-350",
        yield_mpa=350.0,
        uts_mpa=460.0,
        strength_coeff_k_mpa=760.0,
        strain_hardening_n=0.18,
        r_anisotropy=1.15,
        elastic_modulus_gpa=205.0,
        fld0_major_strain=0.34,
    )

    def validate(self) -> dict[str, float]:
        od = _to_mm(self.outer_diameter, "outer_diameter")
        t0 = _to_mm(self.wall_thickness, "wall_thickness")
        length = _to_mm(self.tube_length, "tube_length")
        l_exp = _to_mm(self.expansion_zone_length, "expansion_zone_length")
        r_corner = _to_mm(self.die_corner_radius, "die_corner_radius")
        feed = _to_mm(self.axial_feed_stroke, "axial_feed_stroke")
        if od <= 4.0 * t0 or t0 <= 0.0:
            raise ValueError("Invalid outer_diameter / wall_thickness ratio")
        if length <= l_exp or l_exp <= 0.0:
            raise ValueError("tube_length must exceed expansion_zone_length")
        if self.target_expansion_ratio <= 1.0 or self.target_expansion_ratio > 2.0:
            raise ValueError("target_expansion_ratio must be in (1.0, 2.0]")
        if r_corner < t0 or feed < 0.0:
            raise ValueError("die_corner_radius must be >= wall_thickness and axial_feed_stroke >= 0")
        if self.applied_pressure_mpa <= 0.0 or not (0.0 <= self.friction_coeff <= 0.4):
            raise ValueError("Invalid applied_pressure_mpa or friction_coeff")
        return {
            "od": od,
            "t0": t0,
            "length": length,
            "l_exp": l_exp,
            "r_corner": r_corner,
            "feed": feed,
        }


@dataclass(frozen=True)
class TubeHydroformResult:
    """Process window, FLD strain/thinning, wrinkling/burst margins & press tonnage."""

    material_name: str
    yield_pressure_mpa: float
    wrinkling_min_pressure_mpa: float
    burst_max_pressure_mpa: float
    corner_calibration_pressure_mpa: float
    applied_pressure_mpa: float
    optimal_axial_feed_mm: float
    hoop_strain: float
    axial_strain: float
    thinning_strain: float
    final_wall_thickness_mm: float
    thinning_pct: float
    fld_limit_strain: float
    fld_safety_factor: float
    wrinkle_safety_factor: float
    burst_safety_factor: float
    corner_fill_achieved: bool
    clamp_tonnage_kn: float
    axial_punch_force_kn: float
    in_safe_process_window: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "material_name": self.material_name,
            "yield_pressure_mpa": float(self.yield_pressure_mpa),
            "wrinkling_min_pressure_mpa": float(self.wrinkling_min_pressure_mpa),
            "burst_max_pressure_mpa": float(self.burst_max_pressure_mpa),
            "corner_calibration_pressure_mpa": float(self.corner_calibration_pressure_mpa),
            "applied_pressure_mpa": float(self.applied_pressure_mpa),
            "optimal_axial_feed_mm": float(self.optimal_axial_feed_mm),
            "hoop_strain": float(self.hoop_strain),
            "axial_strain": float(self.axial_strain),
            "thinning_strain": float(self.thinning_strain),
            "final_wall_thickness_mm": float(self.final_wall_thickness_mm),
            "thinning_pct": float(self.thinning_pct),
            "fld_limit_strain": float(self.fld_limit_strain),
            "fld_safety_factor": float(self.fld_safety_factor),
            "wrinkle_safety_factor": float(self.wrinkle_safety_factor),
            "burst_safety_factor": float(self.burst_safety_factor),
            "corner_fill_achieved": bool(self.corner_fill_achieved),
            "clamp_tonnage_kn": float(self.clamp_tonnage_kn),
            "axial_punch_force_kn": float(self.axial_punch_force_kn),
            "in_safe_process_window": bool(self.in_safe_process_window),
        }


TUBE_HYDROFORM_PRESETS: dict[str, TubeHydroformSpec] = {
    "automotive_subframe_hsla": TubeHydroformSpec(
        outer_diameter=60.0 * mm,
        wall_thickness=2.0 * mm,
        tube_length=450.0 * mm,
        expansion_zone_length=220.0 * mm,
        target_expansion_ratio=1.20,
        die_corner_radius=10.0 * mm,
        axial_feed_stroke=26.0 * mm,
        applied_pressure_mpa=55.0,
        friction_coeff=0.06,
    ),
    "aluminum_6061_frame_rail": TubeHydroformSpec(
        outer_diameter=70.0 * mm,
        wall_thickness=2.5 * mm,
        tube_length=520.0 * mm,
        expansion_zone_length=240.0 * mm,
        target_expansion_ratio=1.16,
        die_corner_radius=12.0 * mm,
        axial_feed_stroke=22.0 * mm,
        applied_pressure_mpa=24.0,
        friction_coeff=0.07,
        material=TubeHydroformMaterial(
            name="Al-6061-O",
            yield_mpa=110.0,
            uts_mpa=210.0,
            strength_coeff_k_mpa=340.0,
            strain_hardening_n=0.22,
            r_anisotropy=0.72,
            elastic_modulus_gpa=69.0,
            fld0_major_strain=0.28,
        ),
    ),
    "stainless_exhaust_header": TubeHydroformSpec(
        outer_diameter=50.0 * mm,
        wall_thickness=1.6 * mm,
        tube_length=380.0 * mm,
        expansion_zone_length=160.0 * mm,
        target_expansion_ratio=1.28,
        die_corner_radius=8.0 * mm,
        axial_feed_stroke=28.0 * mm,
        applied_pressure_mpa=68.0,
        friction_coeff=0.05,
        material=TubeHydroformMaterial(
            name="SS-304L",
            yield_mpa=240.0,
            uts_mpa=580.0,
            strength_coeff_k_mpa=1250.0,
            strain_hardening_n=0.42,
            r_anisotropy=1.05,
            elastic_modulus_gpa=193.0,
            fld0_major_strain=0.52,
        ),
    ),
}


def analyze_tube_hydroforming(spec: TubeHydroformSpec) -> TubeHydroformResult:
    """Compute hydroforming pressure window, FLD thinning, wrinkling/burst & press forces."""
    d = spec.validate()
    od = d["od"]
    t0 = d["t0"]
    l_exp = d["l_exp"]
    r_corner = d["r_corner"]
    feed = d["feed"]
    mat = spec.material

    r_mean = 0.5 * (od - t0)
    # 1. Yield onset pressure (thin-wall von Mises)
    p_yield = (2.0 / math.sqrt(3.0)) * mat.yield_mpa * (t0 / r_mean)

    # 2. Wrinkling minimum internal pressure to stabilize axial feeding
    # Scales with yield pressure and axial feed ratio
    feed_ratio = feed / l_exp
    p_wrinkle_min = p_yield * (0.55 + 1.4 * feed_ratio)

    # 3. Plastic instability / bursting pressure (Hollomon thin-wall tube)
    # p_burst = (2 * t0 / r_mean) * K * (2/sqrt(3))^(n+1) * (n/2)^n * exp(-n)
    n = mat.strain_hardening_n
    p_burst = (
        (2.0 * t0 / r_mean)
        * mat.strength_coeff_k_mpa
        * ((2.0 / math.sqrt(3.0)) ** (n + 1.0))
        * (max(0.05, n) ** n)
        * math.exp(-n)
    )
    # Ensure burst > yield for realistic tubes
    p_burst = max(p_burst, p_yield * 1.45)

    # 4. True strains from expansion ratio and axial material feed
    eps_hoop = math.log(spec.target_expansion_ratio)
    # Axial feeding supplies compressive axial strain into the expansion zone
    eps_axial = -0.85 * (feed / l_exp)
    # Volume constancy: eps_hoop + eps_axial + eps_thick = 0
    eps_thick = -(eps_hoop + eps_axial)
    t_final = t0 * math.exp(eps_thick)
    thinning_pct = max(0.0, (t0 - t_final) / t0 * 100.0)

    # Optimal axial feed to keep thinning near ~8-10%
    opt_feed = max(0.0, l_exp * (eps_hoop - 0.08) / 0.85)

    # 5. Corner-fill calibration pressure: p_cal = sigma_flow * t_final / (r_corner - 0.5*t_final)
    eps_eq = math.sqrt((2.0 / 3.0) * (eps_hoop ** 2 + eps_axial ** 2 + eps_thick ** 2))
    sigma_flow = max(mat.yield_mpa, mat.strength_coeff_k_mpa * (max(eps_eq, 0.01) ** n))
    denom_corner = max(0.5 * t_final, r_corner - 0.5 * t_final)
    p_calibration = sigma_flow * t_final / denom_corner

    # 6. Forming Limit Diagram (Keeler-Brazier approximation on draw/stretch side)
    if eps_axial < 0.0:
        fld_limit = mat.fld0_major_strain - 0.65 * eps_axial
    else:
        fld_limit = mat.fld0_major_strain + 0.35 * eps_axial
    fld_sf = fld_limit / max(1e-6, eps_hoop)

    wrinkle_sf = spec.applied_pressure_mpa / max(1e-6, p_wrinkle_min)
    burst_sf = p_burst / max(1e-6, spec.applied_pressure_mpa)
    corner_filled = spec.applied_pressure_mpa >= 0.90 * p_calibration

    # 7. Press clamping force & axial punch force
    projected_area_mm2 = (od * spec.target_expansion_ratio) * l_exp
    # Safety factor 1.25 on die separation force; N -> kN (1 MPa * mm^2 = 1 N)
    clamp_kn = 1.25 * spec.applied_pressure_mpa * projected_area_mm2 * 1e-3

    # Axial punch force = sealing force (internal pressure * bore area) + forming + friction
    r_inner = 0.5 * od - t0
    bore_area_mm2 = math.pi * (r_inner ** 2)
    wall_area_mm2 = math.pi * (od - t0) * t0
    friction_force_n = spec.friction_coeff * spec.applied_pressure_mpa * (math.pi * od * l_exp)
    axial_punch_kn = (
        spec.applied_pressure_mpa * bore_area_mm2
        + 0.6 * mat.yield_mpa * wall_area_mm2
        + friction_force_n
    ) * 1e-3

    in_window = (
        wrinkle_sf >= 1.0
        and burst_sf >= 1.05
        and fld_sf >= 1.10
        and thinning_pct <= 25.0
    )

    return TubeHydroformResult(
        material_name=mat.name,
        yield_pressure_mpa=float(p_yield),
        wrinkling_min_pressure_mpa=float(p_wrinkle_min),
        burst_max_pressure_mpa=float(p_burst),
        corner_calibration_pressure_mpa=float(p_calibration),
        applied_pressure_mpa=float(spec.applied_pressure_mpa),
        optimal_axial_feed_mm=float(opt_feed),
        hoop_strain=float(eps_hoop),
        axial_strain=float(eps_axial),
        thinning_strain=float(eps_thick),
        final_wall_thickness_mm=float(t_final),
        thinning_pct=float(thinning_pct),
        fld_limit_strain=float(fld_limit),
        fld_safety_factor=float(fld_sf),
        wrinkle_safety_factor=float(wrinkle_sf),
        burst_safety_factor=float(burst_sf),
        corner_fill_achieved=bool(corner_filled),
        clamp_tonnage_kn=float(clamp_kn),
        axial_punch_force_kn=float(axial_punch_kn),
        in_safe_process_window=bool(in_window),
    )
