"""Live OCC B-Rep inherent-strain welding distortion & shrinkage predictor.

Extracts weldment plate thickness and joint span from a live OCC B-Rep solid
and predicts angular distortion (Okerblom/Ueda inherent-strain model),
transverse shrinkage, longitudinal tendon-force shrinkage, and weld-heat-input
mitigation margin. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class WeldMaterialSpec:
    name: str
    youngs_modulus_mpa: float
    alpha_per_k: float
    rho_cp_j_m3_k: float
    yield_strength_mpa: float


STEEL_A36 = WeldMaterialSpec(
    name="Steel-A36",
    youngs_modulus_mpa=200000.0,
    alpha_per_k=1.2e-5,
    rho_cp_j_m3_k=3.8e6,
    yield_strength_mpa=250.0,
)

AL_6061_WELD = WeldMaterialSpec(
    name="Al-6061",
    youngs_modulus_mpa=68900.0,
    alpha_per_k=2.36e-5,
    rho_cp_j_m3_k=2.42e6,
    yield_strength_mpa=240.0,
)


def resolve_weld_material(material: Any) -> WeldMaterialSpec:
    """Map a Kenforma Part Material to a weld-distortion material specification."""
    name = str(getattr(material, "name", "") or "").lower()
    if "al" in name or "6061" in name or "7075" in name or "aluminum" in name or "aluminium" in name:
        return AL_6061_WELD
    return STEEL_A36


@dataclass(frozen=True)
class WeldProcessSpec:
    voltage_v: float = 24.0
    current_a: float = 180.0
    travel_speed_mm_s: float = 6.0
    arc_efficiency: float = 0.80
    n_passes: int = 1


@dataclass(frozen=True)
class WeldDistortionResult:
    material_name: str
    plate_thickness_mm: float
    weld_length_mm: float
    cross_section_area_mm2: float
    heat_input_j_mm: float
    tendon_force_kn: float
    angular_distortion_deg: float
    transverse_shrinkage_mm: float
    longitudinal_shrinkage_mm: float
    bowing_deflection_mm: float
    within_iso_13920_b: bool


def predict_weld_distortion(
    plate_thickness_mm: float,
    weld_length_mm: float,
    cross_section_area_mm2: float,
    process: WeldProcessSpec | None = None,
    material: WeldMaterialSpec = STEEL_A36,
    neutral_axis_offset_mm: float | None = None,
) -> WeldDistortionResult:
    """Predict inherent-strain angular distortion & shrinkage for a welded joint."""
    if plate_thickness_mm <= 0.0 or weld_length_mm <= 0.0 or cross_section_area_mm2 <= 0.0:
        raise ValueError("plate_thickness_mm, weld_length_mm, and cross_section_area_mm2 must be positive")
    proc = process or WeldProcessSpec()
    if proc.travel_speed_mm_s <= 0.0:
        raise ValueError("travel_speed_mm_s must be positive")

    # Net heat input per unit weld length (J/mm)
    q_net_j_mm = proc.arc_efficiency * proc.voltage_v * proc.current_a / proc.travel_speed_mm_s
    q_total_j_mm = q_net_j_mm * max(proc.n_passes, 1)

    # Inherent thermal parameter (alpha / (rho * cp)) in m^3 / J -> mm^3 / J
    kappa_mm3_per_j = (material.alpha_per_k / material.rho_cp_j_m3_k) * 1.0e9

    # Tendon force F_t = 0.2 * E * (alpha / rho_cp) * Q_net (in N -> kN)
    # Q_net in J/mm -> J/m = Q_net * 1e3; E in MPa = N/mm^2
    f_tendon_n = 0.2 * material.youngs_modulus_mpa * kappa_mm3_per_j * q_total_j_mm
    f_tendon_kn = f_tendon_n * 1e-3

    # Transverse shrinkage (mm): ~ 0.18 * kappa * Q / t
    delta_trans_mm = 0.18 * kappa_mm3_per_j * q_total_j_mm / plate_thickness_mm

    # Angular distortion (rad -> deg): ~ 0.13 * kappa * Q / t^2
    theta_rad = 0.13 * kappa_mm3_per_j * q_total_j_mm / (plate_thickness_mm ** 2)
    theta_deg = math.degrees(theta_rad)

    # Longitudinal shrinkage (mm): F_t * L / (E * A)
    delta_long_mm = (f_tendon_n * weld_length_mm) / (material.youngs_modulus_mpa * cross_section_area_mm2)

    # Longitudinal bowing deflection (mm) for eccentric weld: (F_t * e * L^2) / (8 * E * I)
    ecc = (0.5 * plate_thickness_mm) if neutral_axis_offset_mm is None else abs(neutral_axis_offset_mm)
    width_eff = max(cross_section_area_mm2 / plate_thickness_mm, plate_thickness_mm)
    i_mm4 = (width_eff * (plate_thickness_mm ** 3)) / 12.0
    bow_mm = (f_tendon_n * ecc * (weld_length_mm ** 2)) / (8.0 * material.youngs_modulus_mpa * max(i_mm4, 1.0))

    # ISO 13920 Class B angular tolerance ~ 1.0 deg for typical short flanges
    within_tol = theta_deg <= 1.5 and bow_mm <= max(2.0, 0.003 * weld_length_mm)
    return WeldDistortionResult(
        material_name=material.name,
        plate_thickness_mm=plate_thickness_mm,
        weld_length_mm=weld_length_mm,
        cross_section_area_mm2=cross_section_area_mm2,
        heat_input_j_mm=q_total_j_mm,
        tendon_force_kn=f_tendon_kn,
        angular_distortion_deg=theta_deg,
        transverse_shrinkage_mm=delta_trans_mm,
        longitudinal_shrinkage_mm=delta_long_mm,
        bowing_deflection_mm=bow_mm,
        within_iso_13920_b=within_tol,
    )


def analyze_brep_weld_distortion(
    shape: Any,
    process: WeldProcessSpec | None = None,
    material: WeldMaterialSpec = STEEL_A36,
) -> WeldDistortionResult:
    """Extract joint thickness, weld span, and cross-section from OCC B-Rep."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([xmax - xmin, ymax - ymin, zmax - zmin])
    t_mm = max(float(dims[0]), 1.0)
    span_mm = max(float(dims[2]), 10.0)

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    vol_mm3 = max(float(vprops.Mass()), 1.0)
    area_mm2 = max(vol_mm3 / span_mm, t_mm * t_mm)

    return predict_weld_distortion(
        plate_thickness_mm=t_mm,
        weld_length_mm=span_mm,
        cross_section_area_mm2=area_mm2,
        process=process,
        material=material,
    )
