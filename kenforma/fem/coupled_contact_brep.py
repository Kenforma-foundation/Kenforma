"""Live OCC B-Rep Hertzian contact pressure, subsurface shear & wear margin.

Extracts mating cylindrical/spherical/planar curvatures directly from live OCC
B-Rep faces and computes analytical Hertzian contact pressure ``p_max``, contact
half-width/radius, maximum subsurface shear ``tau_max``, and Archard wear
margin. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ContactMaterialSpec:
    name: str
    youngs_modulus_mpa: float
    poisson_ratio: float
    allowable_contact_mpa: float
    yield_strength_mpa: float
    archard_k: float = 1e-6
    hardness_mpa: float = 3500.0


STEEL_4340 = ContactMaterialSpec(
    name="Steel-4340",
    youngs_modulus_mpa=205000.0,
    poisson_ratio=0.29,
    allowable_contact_mpa=1650.0,
    yield_strength_mpa=900.0,
    archard_k=2e-6,
    hardness_mpa=3800.0,
)

TI_6AL_4V = ContactMaterialSpec(
    name="Ti-6Al-4V",
    youngs_modulus_mpa=113800.0,
    poisson_ratio=0.34,
    allowable_contact_mpa=1100.0,
    yield_strength_mpa=880.0,
    archard_k=5e-6,
    hardness_mpa=3400.0,
)


@dataclass(frozen=True)
class HertzContactResult:
    contact_mode: str
    effective_modulus_mpa: float
    effective_radius_mm: float
    contact_half_width_mm: float
    max_pressure_mpa: float
    max_subsurface_shear_mpa: float
    shear_depth_mm: float
    contact_safety_factor: float
    subsurface_yield_sf: float
    wear_depth_um_per_km: float
    passed: bool


def effective_elastic_modulus(
    mat_a: ContactMaterialSpec,
    mat_b: ContactMaterialSpec,
) -> float:
    """Combined Hertzian elastic modulus E* (MPa)."""
    inv = (
        (1.0 - mat_a.poisson_ratio ** 2) / mat_a.youngs_modulus_mpa
        + (1.0 - mat_b.poisson_ratio ** 2) / mat_b.youngs_modulus_mpa
    )
    return 1.0 / inv


def solve_hertz_line_contact(
    normal_force_n: float,
    contact_length_mm: float,
    radius_a_mm: float,
    radius_b_mm: float | None,
    mat_a: ContactMaterialSpec = STEEL_4340,
    mat_b: ContactMaterialSpec = STEEL_4340,
) -> HertzContactResult:
    """Analytical Hertzian line contact (cylinder-on-cylinder or cylinder-on-flat)."""
    if normal_force_n <= 0.0 or contact_length_mm <= 0.0 or radius_a_mm <= 0.0:
        raise ValueError("normal_force_n, contact_length_mm, and radius_a_mm must be positive")
    inv_r = (1.0 / radius_a_mm) + (0.0 if radius_b_mm is None else 1.0 / radius_b_mm)
    if inv_r <= 0.0:
        raise ValueError("Effective curvature must be positive")
    r_eff = 1.0 / inv_r
    e_star = effective_elastic_modulus(mat_a, mat_b)
    w_n_per_mm = normal_force_n / contact_length_mm
    b_mm = math.sqrt((4.0 * w_n_per_mm * r_eff) / (math.pi * e_star))
    p_max = math.sqrt((w_n_per_mm * e_star) / (math.pi * r_eff))
    tau_max = 0.304 * p_max
    z_shear = 0.786 * b_mm
    allow_p = min(mat_a.allowable_contact_mpa, mat_b.allowable_contact_mpa)
    allow_tau = 0.577 * min(mat_a.yield_strength_mpa, mat_b.yield_strength_mpa)
    sf_contact = allow_p / max(p_max, 1e-9)
    sf_shear = allow_tau / max(tau_max, 1e-9)
    # Archard wear depth per 1 km sliding (um): k * p_max * 1e6 mm / H -> um
    k_wear = max(mat_a.archard_k, mat_b.archard_k)
    h_min = min(mat_a.hardness_mpa, mat_b.hardness_mpa)
    wear_um = k_wear * (p_max / h_min) * 1.0e9
    return HertzContactResult(
        contact_mode="line_cylinder",
        effective_modulus_mpa=e_star,
        effective_radius_mm=r_eff,
        contact_half_width_mm=b_mm,
        max_pressure_mpa=p_max,
        max_subsurface_shear_mpa=tau_max,
        shear_depth_mm=z_shear,
        contact_safety_factor=sf_contact,
        subsurface_yield_sf=sf_shear,
        wear_depth_um_per_km=wear_um,
        passed=(sf_contact >= 1.2 and sf_shear >= 1.2),
    )


def solve_hertz_point_contact(
    normal_force_n: float,
    radius_a_mm: float,
    radius_b_mm: float | None,
    mat_a: ContactMaterialSpec = STEEL_4340,
    mat_b: ContactMaterialSpec = STEEL_4340,
) -> HertzContactResult:
    """Analytical Hertzian point contact (sphere-on-sphere or sphere-on-flat)."""
    if normal_force_n <= 0.0 or radius_a_mm <= 0.0:
        raise ValueError("normal_force_n and radius_a_mm must be positive")
    inv_r = (1.0 / radius_a_mm) + (0.0 if radius_b_mm is None else 1.0 / radius_b_mm)
    if inv_r <= 0.0:
        raise ValueError("Effective curvature must be positive")
    r_eff = 1.0 / inv_r
    e_star = effective_elastic_modulus(mat_a, mat_b)
    a_mm = ((3.0 * normal_force_n * r_eff) / (4.0 * e_star)) ** (1.0 / 3.0)
    p_max = (3.0 * normal_force_n) / (2.0 * math.pi * a_mm * a_mm)
    tau_max = 0.31 * p_max
    z_shear = 0.48 * a_mm
    allow_p = min(mat_a.allowable_contact_mpa, mat_b.allowable_contact_mpa)
    allow_tau = 0.577 * min(mat_a.yield_strength_mpa, mat_b.yield_strength_mpa)
    sf_contact = allow_p / max(p_max, 1e-9)
    sf_shear = allow_tau / max(tau_max, 1e-9)
    k_wear = max(mat_a.archard_k, mat_b.archard_k)
    h_min = min(mat_a.hardness_mpa, mat_b.hardness_mpa)
    wear_um = k_wear * (p_max / h_min) * 1.0e9
    return HertzContactResult(
        contact_mode="point_sphere",
        effective_modulus_mpa=e_star,
        effective_radius_mm=r_eff,
        contact_half_width_mm=a_mm,
        max_pressure_mpa=p_max,
        max_subsurface_shear_mpa=tau_max,
        shear_depth_mm=z_shear,
        contact_safety_factor=sf_contact,
        subsurface_yield_sf=sf_shear,
        wear_depth_um_per_km=wear_um,
        passed=(sf_contact >= 1.2 and sf_shear >= 1.2),
    )


def _extract_primary_curvature(shape: Any) -> tuple[str, float, float]:
    """Extract primary cylindrical/spherical radius and axial length from OCC shape."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Sphere
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    exp = TopExp_Explorer(shape, TopAbs_FACE)
    best_cyl: tuple[float, float] | None = None
    best_sph: float | None = None
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()
        if stype == GeomAbs_Cylinder:
            r = float(surf.Cylinder().Radius())
            _umin, _umax, vmin, vmax = breptools.UVBounds(face)
            length = abs(float(vmax) - float(vmin))
            if best_cyl is None or length > best_cyl[1]:
                best_cyl = (r, max(length, 1.0))
        elif stype == GeomAbs_Sphere:
            r = float(surf.Sphere().Radius())
            if best_sph is None or r > best_sph:
                best_sph = r
        exp.Next()

    if best_cyl is not None:
        return ("cylinder", best_cyl[0], best_cyl[1])
    if best_sph is not None:
        return ("sphere", best_sph, 0.0)
    return ("plane", 0.0, 0.0)


def analyze_brep_hertz_contact(
    shape_a: Any,
    shape_b: Any,
    normal_force_n: float,
    mat_a: ContactMaterialSpec = STEEL_4340,
    mat_b: ContactMaterialSpec = STEEL_4340,
) -> HertzContactResult:
    """Extract mating curvatures from two OCC solids and run Hertzian contact analysis."""
    kind_a, r_a, len_a = _extract_primary_curvature(shape_a)
    kind_b, r_b, len_b = _extract_primary_curvature(shape_b)

    if kind_a == "sphere" or kind_b == "sphere":
        ra = r_a if kind_a == "sphere" else r_b
        rb = r_b if (kind_a == "sphere" and kind_b == "sphere") else None
        return solve_hertz_point_contact(normal_force_n, ra, rb, mat_a, mat_b)

    if kind_a == "cylinder" and kind_b == "cylinder":
        length = min(len_a, len_b)
        return solve_hertz_line_contact(normal_force_n, length, r_a, r_b, mat_a, mat_b)

    if kind_a == "cylinder":
        return solve_hertz_line_contact(normal_force_n, len_a, r_a, None, mat_a, mat_b)
    if kind_b == "cylinder":
        return solve_hertz_line_contact(normal_force_n, len_b, r_b, None, mat_a, mat_b)

    raise ValueError("At least one mating OCC solid must have a cylindrical or spherical face")
