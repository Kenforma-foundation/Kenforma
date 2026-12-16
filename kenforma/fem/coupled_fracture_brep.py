"""Live OCC B-Rep fracture mechanics, Paris-law crack growth & leak-before-break.

Extracts minimum section wall thickness from a live OCC B-Rep solid and
evaluates Mode-I stress intensity ``K_I``, critical crack size ``a_c``,
Paris-law fatigue crack-growth cycles from ``a_0`` to ``a_c``, and
leak-before-break (LBB) margin. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class FractureMaterialSpec:
    name: str
    k_ic_mpa_sqrt_m: float
    yield_strength_mpa: float
    paris_c: float  # (m/cycle) / (MPa*sqrt(m))^m
    paris_m: float
    delta_k_th_mpa_sqrt_m: float = 3.0


AL_6061_T6 = FractureMaterialSpec(
    name="Al-6061-T6",
    k_ic_mpa_sqrt_m=29.0,
    yield_strength_mpa=276.0,
    paris_c=1.5e-11,
    paris_m=3.1,
    delta_k_th_mpa_sqrt_m=3.0,
)

AL_7075_T6 = FractureMaterialSpec(
    name="Al-7075-T6",
    k_ic_mpa_sqrt_m=29.0,
    yield_strength_mpa=503.0,
    paris_c=2.5e-11,
    paris_m=3.1,
    delta_k_th_mpa_sqrt_m=2.8,
)

STEEL_4140 = FractureMaterialSpec(
    name="Steel-4140",
    k_ic_mpa_sqrt_m=65.0,
    yield_strength_mpa=655.0,
    paris_c=6.9e-12,
    paris_m=3.0,
    delta_k_th_mpa_sqrt_m=6.0,
)

TI_6AL_4V = FractureMaterialSpec(
    name="Ti-6Al-4V",
    k_ic_mpa_sqrt_m=75.0,
    yield_strength_mpa=880.0,
    paris_c=1.0e-11,
    paris_m=3.2,
    delta_k_th_mpa_sqrt_m=4.5,
)

INCONEL_718 = FractureMaterialSpec(
    name="Inconel-718",
    k_ic_mpa_sqrt_m=96.0,
    yield_strength_mpa=1035.0,
    paris_c=1.8e-12,
    paris_m=3.2,
    delta_k_th_mpa_sqrt_m=5.5,
)


def resolve_fracture_material(material: Any) -> FractureMaterialSpec:
    """Map a ``kenforma.part.Material`` or material name string to a fracture spec."""
    if isinstance(material, FractureMaterialSpec):
        return material
    raw = str(getattr(material, "name", material) or "").strip().lower()
    if "7075" in raw:
        return AL_7075_T6
    if "inconel" in raw or "718" in raw:
        return INCONEL_718
    if "titanium" in raw or "ti-6" in raw or "ti6" in raw:
        return TI_6AL_4V
    if "steel" in raw or "4140" in raw or "304" in raw or "316" in raw:
        return STEEL_4140
    if "alumin" in raw or "6061" in raw or "al-" in raw:
        return AL_6061_T6
    return AL_6061_T6


@dataclass(frozen=True)
class FractureGrowthReport:
    material_name: str
    section_thickness_mm: float
    initial_crack_mm: float
    critical_crack_mm: float
    k_i_initial_mpa_sqrt_m: float
    delta_k_initial_mpa_sqrt_m: float
    cycles_to_failure: float
    fracture_safety_factor: float
    leak_before_break_ok: bool
    lbb_ratio: float
    above_threshold: bool


def mode_i_stress_intensity(
    stress_mpa: float,
    crack_depth_mm: float,
    geometry_factor_y: float = 1.12,
) -> float:
    """Compute K_I = Y * sigma * sqrt(pi * a) in MPa*sqrt(m)."""
    if crack_depth_mm <= 0.0:
        raise ValueError("crack_depth_mm must be positive")
    a_m = crack_depth_mm * 1e-3
    return geometry_factor_y * stress_mpa * math.sqrt(math.pi * a_m)


def evaluate_paris_crack_growth(
    section_thickness_mm: float,
    sigma_max_mpa: float,
    sigma_min_mpa: float = 0.0,
    initial_crack_mm: float = 0.5,
    geometry_factor_y: float = 1.12,
    material: FractureMaterialSpec = AL_7075_T6,
    n_steps: int = 200,
) -> FractureGrowthReport:
    """Integrate Paris law da/dN = C * (DeltaK)^m from a_0 to a_c."""
    if section_thickness_mm <= 0.0 or initial_crack_mm <= 0.0:
        raise ValueError("section_thickness_mm and initial_crack_mm must be positive")
    if sigma_max_mpa <= 0.0 or sigma_max_mpa <= sigma_min_mpa:
        raise ValueError("sigma_max_mpa must exceed sigma_min_mpa and be positive")

    k_i_init = mode_i_stress_intensity(sigma_max_mpa, initial_crack_mm, geometry_factor_y)
    delta_sigma = sigma_max_mpa - max(sigma_min_mpa, 0.0)
    dk_init = mode_i_stress_intensity(delta_sigma, initial_crack_mm, geometry_factor_y)

    # Critical crack size a_c where K_I = K_Ic (in mm)
    a_c_m = (material.k_ic_mpa_sqrt_m / (geometry_factor_y * sigma_max_mpa)) ** 2 / math.pi
    a_c_mm = a_c_m * 1e3
    fos = material.k_ic_mpa_sqrt_m / max(k_i_init, 1e-9)

    # Leak-before-break: critical through-wall crack must exceed wall thickness
    lbb_ratio = a_c_mm / section_thickness_mm
    lbb_ok = a_c_mm > section_thickness_mm

    if dk_init <= material.delta_k_th_mpa_sqrt_m:
        return FractureGrowthReport(
            material_name=material.name,
            section_thickness_mm=section_thickness_mm,
            initial_crack_mm=initial_crack_mm,
            critical_crack_mm=a_c_mm,
            k_i_initial_mpa_sqrt_m=k_i_init,
            delta_k_initial_mpa_sqrt_m=dk_init,
            cycles_to_failure=float("inf"),
            fracture_safety_factor=fos,
            leak_before_break_ok=lbb_ok,
            lbb_ratio=lbb_ratio,
            above_threshold=False,
        )

    a_end_mm = min(a_c_mm, section_thickness_mm * 2.0)
    if a_end_mm <= initial_crack_mm:
        cycles = 0.0
    else:
        da_m = ((a_end_mm - initial_crack_mm) * 1e-3) / n_steps
        cycles = 0.0
        for idx in range(n_steps):
            a_mid_mm = initial_crack_mm + (idx + 0.5) * ((a_end_mm - initial_crack_mm) / n_steps)
            dk = mode_i_stress_intensity(delta_sigma, a_mid_mm, geometry_factor_y)
            da_dn = material.paris_c * (dk ** material.paris_m)
            cycles += da_m / max(da_dn, 1e-30)

    return FractureGrowthReport(
        material_name=material.name,
        section_thickness_mm=section_thickness_mm,
        initial_crack_mm=initial_crack_mm,
        critical_crack_mm=a_c_mm,
        k_i_initial_mpa_sqrt_m=k_i_init,
        delta_k_initial_mpa_sqrt_m=dk_init,
        cycles_to_failure=cycles,
        fracture_safety_factor=fos,
        leak_before_break_ok=lbb_ok,
        lbb_ratio=lbb_ratio,
        above_threshold=True,
    )


def analyze_brep_fracture_lbb(
    shape: Any,
    sigma_max_mpa: float,
    sigma_min_mpa: float = 0.0,
    initial_crack_mm: float = 0.5,
    material: FractureMaterialSpec = AL_7075_T6,
) -> FractureGrowthReport:
    """Extract minimum bounding section thickness from OCC B-Rep -> fracture/LBB report."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    dims = sorted([xmax - xmin, ymax - ymin, zmax - zmin])
    min_dim = max(float(dims[0]), 0.5)

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    vol = max(float(vprops.Mass()), 1e-6)
    area = max(float(sprops.Mass()), 1e-6)
    # Characteristic wall thickness for thin shells: 2*V/A bounded by min bbox dim
    est_wall = min(min_dim, max(2.0 * vol / area, 0.5))

    return evaluate_paris_crack_growth(
        section_thickness_mm=est_wall,
        sigma_max_mpa=sigma_max_mpa,
        sigma_min_mpa=sigma_min_mpa,
        initial_crack_mm=initial_crack_mm,
        material=material,
    )
