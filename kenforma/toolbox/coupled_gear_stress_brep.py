"""Live OCC B-Rep ISO 6336 / AGMA 2001 gear bending, pitting & rim-backup engine.

Extracts gear face width, outer/pitch diameter, and central bore diameter from
a live OCC B-Rep gear blank solid and evaluates AGMA 2001 / ISO 6336 root
bending safety factor ``S_F``, Hertzian flank pitting safety factor ``S_H``,
and rim backup ratio ``m_B = t_R / h_t`` with AGMA ``K_B`` rim-thickness factor.
All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class GearStressMaterial:
    name: str
    allowable_bending_mpa: float
    allowable_contact_mpa: float
    elastic_coeff_cp: float = 191.0  # sqrt(MPa) for steel-on-steel


CASE_HARDENED_8620 = GearStressMaterial(
    name="Steel-8620-Carburized",
    allowable_bending_mpa=450.0,
    allowable_contact_mpa=1450.0,
    elastic_coeff_cp=191.0,
)


@dataclass(frozen=True)
class GearStressReport:
    module_mm: float
    teeth: int
    face_width_mm: float
    pitch_diameter_mm: float
    bore_diameter_mm: float
    tangential_load_n: float
    rim_backup_ratio_mb: float
    rim_thickness_factor_kb: float
    bending_stress_mpa: float
    contact_stress_mpa: float
    bending_sf: float
    pitting_sf: float
    passed: bool


def evaluate_agma_gear_stress(
    torque_nm: float,
    module_mm: float,
    teeth: int,
    face_width_mm: float,
    bore_diameter_mm: float,
    *,
    gear_ratio: float = 3.0,
    pressure_angle_deg: float = 20.0,
    overload_factor_ko: float = 1.25,
    dynamic_factor_kv: float = 1.15,
    material: GearStressMaterial = CASE_HARDENED_8620,
) -> GearStressReport:
    """Evaluate AGMA 2001 / ISO 6336 root bending, flank pitting & rim backup."""
    if torque_nm <= 0.0 or module_mm <= 0.0 or teeth < 8 or face_width_mm <= 0.0:
        raise ValueError("Invalid gear geometry or torque")

    d_p = module_mm * teeth
    w_t = (2000.0 * torque_nm) / d_p  # Tangential tooth load (N)
    whole_depth_ht = 2.25 * module_mm
    root_dia = d_p - 2.5 * module_mm
    rim_thickness_tr = max(0.5 * (root_dia - bore_diameter_mm), 0.5 * module_mm)
    m_b = rim_thickness_tr / whole_depth_ht

    # AGMA 2001 rim-thickness factor K_B
    k_b = 1.6 * math.log(2.242 / m_b) if m_b < 1.2 else 1.0
    k_b = max(k_b, 1.0)

    # Approximate AGMA Lewis/geometry factor J (20 deg full-depth)
    j_geom = 0.24 + 0.004 * min(teeth, 50)
    sigma_b = (w_t * overload_factor_ko * dynamic_factor_kv * k_b) / (
        face_width_mm * module_mm * j_geom
    )

    # AGMA pitting geometry factor I
    phi = math.radians(pressure_angle_deg)
    i_geom = (math.cos(phi) * math.sin(phi) / 2.0) * (gear_ratio / (gear_ratio + 1.0))
    sigma_h = material.elastic_coeff_cp * math.sqrt(
        (w_t * overload_factor_ko * dynamic_factor_kv) / (face_width_mm * d_p * i_geom)
    )

    sf_b = material.allowable_bending_mpa / max(sigma_b, 1e-6)
    sf_h = material.allowable_contact_mpa / max(sigma_h, 1e-6)
    return GearStressReport(
        module_mm=module_mm,
        teeth=teeth,
        face_width_mm=face_width_mm,
        pitch_diameter_mm=d_p,
        bore_diameter_mm=bore_diameter_mm,
        tangential_load_n=w_t,
        rim_backup_ratio_mb=m_b,
        rim_thickness_factor_kb=k_b,
        bending_stress_mpa=sigma_b,
        contact_stress_mpa=sigma_h,
        bending_sf=sf_b,
        pitting_sf=sf_h,
        passed=(sf_b >= 1.4 and sf_h >= 1.15 and m_b >= 0.8),
    )


def analyze_brep_gear_stress(
    gear_shape: Any,
    torque_nm: float,
    teeth: int,
    *,
    gear_ratio: float = 3.0,
    material: GearStressMaterial = CASE_HARDENED_8620,
) -> GearStressReport:
    """Extract face width, tip/pitch diameter & bore diameter from OCC gear blank."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(gear_shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([xmax - xmin, ymax - ymin, zmax - zmin])
    face_width_mm = max(float(dims[0]), 2.0)
    outer_dia_mm = max(float(dims[2]), 10.0)

    # Outer tip diameter d_a = m * (z + 2) -> m = d_a / (z + 2)
    module_mm = outer_dia_mm / (teeth + 2.0)

    bore_dia = 0.0
    exp = TopExp_Explorer(gear_shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Cylinder and face.Orientation() == TopAbs_REVERSED:
            d = 2.0 * float(surf.Cylinder().Radius())
            if d > bore_dia and d < outer_dia_mm * 0.9:
                bore_dia = d
        exp.Next()

    return evaluate_agma_gear_stress(
        torque_nm=torque_nm,
        module_mm=module_mm,
        teeth=teeth,
        face_width_mm=face_width_mm,
        bore_diameter_mm=bore_dia,
        gear_ratio=gear_ratio,
        material=material,
    )
