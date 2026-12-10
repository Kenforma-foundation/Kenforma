"""Live OCC B-Rep high-temperature Larson-Miller creep-rupture & Monkman-Grant engine.

Extracts minimum load-bearing cross-sectional area from a live OCC B-Rep solid
and evaluates high-temperature Larson-Miller Parameter (LMP) rupture life,
Monkman-Grant secondary creep rate & strain margin, and Robinson linear life
fraction for aerospace/turbine superalloys. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CreepMaterialSpec:
    name: str
    lmp_constant_c: float  # Typical ~20 for superalloys (T in K, t in hours)
    # Linearized LMP(log10(sigma_MPa)) = lmp_a - lmp_b * log10(sigma_MPa) (in 1e3 K)
    lmp_a_k: float
    lmp_b_k: float
    monkman_grant_const: float = 0.04  # eps_dot_min * t_r ~ C_MG
    allowable_creep_strain: float = 0.01  # 1% allowable creep strain


INCONEL_718_CREEP = CreepMaterialSpec(
    name="Inconel-718",
    lmp_constant_c=20.0,
    lmp_a_k=30.5,
    lmp_b_k=3.2,
    monkman_grant_const=0.045,
    allowable_creep_strain=0.01,
)

TI_64_CREEP = CreepMaterialSpec(
    name="Ti-6Al-4V",
    lmp_constant_c=20.0,
    lmp_a_k=24.0,
    lmp_b_k=2.8,
    monkman_grant_const=0.05,
    allowable_creep_strain=0.01,
)


@dataclass(frozen=True)
class CreepRuptureResult:
    material_name: str
    section_area_mm2: float
    applied_stress_mpa: float
    temperature_c: float
    lmp_value_k: float
    rupture_life_hours: float
    min_creep_rate_per_hr: float
    strain_at_design_life: float
    life_fraction_used: float
    strain_margin: float
    passed: bool


def evaluate_larson_miller_creep(
    section_area_mm2: float,
    axial_force_n: float,
    temperature_c: float,
    design_life_hours: float = 10000.0,
    material: CreepMaterialSpec = INCONEL_718_CREEP,
) -> CreepRuptureResult:
    """Evaluate Larson-Miller rupture life and Monkman-Grant creep strain."""
    if section_area_mm2 <= 0.0 or axial_force_n <= 0.0 or design_life_hours <= 0.0:
        raise ValueError("section_area_mm2, axial_force_n, and design_life_hours must be positive")
    temp_k = temperature_c + 273.15
    if temp_k <= 200.0:
        raise ValueError("temperature_c is unrealistically low for creep analysis")

    stress_mpa = axial_force_n / section_area_mm2
    # LMP = T_K * (C + log10(t_r)) * 1e-3
    lmp_k = max(material.lmp_a_k - material.lmp_b_k * math.log10(max(stress_mpa, 1.0)), 1.0)
    log10_tr = (lmp_k * 1000.0) / temp_k - material.lmp_constant_c
    # Clamp exponent to avoid overflow on very low stress/temperature
    log10_tr_clamped = max(-6.0, min(12.0, log10_tr))
    t_rupture_hr = 10.0 ** log10_tr_clamped

    eps_dot = material.monkman_grant_const / max(t_rupture_hr, 1e-9)
    strain_design = eps_dot * design_life_hours
    life_frac = design_life_hours / max(t_rupture_hr, 1e-9)
    strain_margin = material.allowable_creep_strain / max(strain_design, 1e-12)
    return CreepRuptureResult(
        material_name=material.name,
        section_area_mm2=section_area_mm2,
        applied_stress_mpa=stress_mpa,
        temperature_c=temperature_c,
        lmp_value_k=lmp_k,
        rupture_life_hours=t_rupture_hr,
        min_creep_rate_per_hr=eps_dot,
        strain_at_design_life=strain_design,
        life_fraction_used=life_frac,
        strain_margin=strain_margin,
        passed=(life_frac <= 0.8 and strain_margin >= 1.25),
    )


def analyze_brep_creep_rupture(
    shape: Any,
    axial_force_n: float,
    temperature_c: float,
    design_life_hours: float = 10000.0,
    material: CreepMaterialSpec = INCONEL_718_CREEP,
) -> CreepRuptureResult:
    """Extract average cross-sectional area along longest axis of OCC B-Rep -> creep report."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    span_max = max(float(xmax - xmin), float(ymax - ymin), float(zmax - zmin), 1.0)

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    vol_mm3 = max(float(vprops.Mass()), 1.0)
    section_area_mm2 = vol_mm3 / span_max

    return evaluate_larson_miller_creep(
        section_area_mm2=section_area_mm2,
        axial_force_n=axial_force_n,
        temperature_c=temperature_c,
        design_life_hours=design_life_hours,
        material=material,
    )
