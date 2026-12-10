"""Live OCC B-Rep composite laminate CLT (ABD stiffness), Tsai-Wu FPF & ILSS engine.

Extracts thin-shell surface area and minimum curvature radius from a live OCC
B-Rep shell/solid and computes Classical Lamination Theory (CLT) in-plane ``A``
and flexural ``D`` stiffness matrices, ply-by-ply Tsai-Wu first-ply failure
(FPF) reserve factor, and interlaminar shear stress (ILSS) margin. All OCC
imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class OrthotropicPlyMaterial:
    name: str
    e1_mpa: float
    e2_mpa: float
    g12_mpa: float
    nu12: float
    xt_mpa: float
    xc_mpa: float
    yt_mpa: float
    yc_mpa: float
    s12_mpa: float
    ilss_allow_mpa: float
    ply_thickness_mm: float = 0.15
    density_kg_m3: float = 1580.0


IM7_8552_CFRP = OrthotropicPlyMaterial(
    name="IM7/8552-CFRP",
    e1_mpa=161000.0,
    e2_mpa=11380.0,
    g12_mpa=5170.0,
    nu12=0.32,
    xt_mpa=2500.0,
    xc_mpa=1690.0,
    yt_mpa=64.0,
    yc_mpa=285.0,
    s12_mpa=92.0,
    ilss_allow_mpa=110.0,
    ply_thickness_mm=0.15,
    density_kg_m3=1580.0,
)


@dataclass(frozen=True)
class CompositeShellResult:
    material_name: str
    ply_angles_deg: tuple[float, ...]
    total_thickness_mm: float
    shell_area_mm2: float
    min_curvature_radius_mm: float | None
    laminate_mass_kg: float
    a11_n_per_mm: float
    a22_n_per_mm: float
    d11_n_mm: float
    d22_n_mm: float
    ex_eff_mpa: float
    max_tsai_wu_index: float
    fpf_reserve_factor: float
    ilss_mpa: float
    ilss_sf: float
    passed: bool


def _qbar_matrix(mat: OrthotropicPlyMaterial, angle_deg: float) -> tuple[float, float, float, float]:
    """Return (Qbar11, Qbar22, Qbar12, Qbar66) in MPa for ply angle_deg."""
    nu21 = mat.nu12 * mat.e2_mpa / mat.e1_mpa
    denom = 1.0 - mat.nu12 * nu21
    q11 = mat.e1_mpa / denom
    q22 = mat.e2_mpa / denom
    q12 = mat.nu12 * mat.e2_mpa / denom
    q66 = mat.g12_mpa

    th = math.radians(angle_deg)
    c, s = math.cos(th), math.sin(th)
    c2, s2 = c * c, s * s
    c4, s4 = c2 * c2, s2 * s2
    qb11 = q11 * c4 + 2.0 * (q12 + 2.0 * q66) * s2 * c2 + q22 * s4
    qb22 = q11 * s4 + 2.0 * (q12 + 2.0 * q66) * s2 * c2 + q22 * c4
    qb12 = (q11 + q22 - 4.0 * q66) * s2 * c2 + q12 * (c4 + s4)
    qb66 = (q11 + q22 - 2.0 * q12 - 2.0 * q66) * s2 * c2 + q66 * (c4 + s4)
    return qb11, qb22, qb12, qb66


def evaluate_composite_layup(
    ply_angles_deg: Sequence[float],
    nx_n_per_mm: float,
    shear_v_n_per_mm: float = 0.0,
    shell_area_mm2: float = 10000.0,
    min_curvature_radius_mm: float | None = None,
    material: OrthotropicPlyMaterial = IM7_8552_CFRP,
) -> CompositeShellResult:
    """Compute CLT A/D stiffness, ply-by-ply Tsai-Wu index & ILSS margin."""
    if not ply_angles_deg:
        raise ValueError("ply_angles_deg must be non-empty")
    t_ply = material.ply_thickness_mm
    h = len(ply_angles_deg) * t_ply

    a11 = a22 = a12 = d11 = d22 = 0.0
    z_curr = -0.5 * h
    for ang in ply_angles_deg:
        z_next = z_curr + t_ply
        qb11, qb22, qb12, _qb66 = _qbar_matrix(material, float(ang))
        a11 += qb11 * t_ply
        a22 += qb22 * t_ply
        a12 += qb12 * t_ply
        dz3 = (z_next ** 3 - z_curr ** 3) / 3.0
        d11 += qb11 * dz3
        d22 += qb22 * dz3
        z_curr = z_next

    # Effective in-plane laminate modulus & global strains under uniaxial Nx
    det_a = max(a11 * a22 - a12 * a12, 1e-6)
    ex_eff = det_a / (a22 * h)
    eps_x = (a22 * nx_n_per_mm) / det_a
    eps_y = (-a12 * nx_n_per_mm) / det_a

    # Tsai-Wu strength coefficients
    f1 = (1.0 / material.xt_mpa) - (1.0 / material.xc_mpa)
    f2 = (1.0 / material.yt_mpa) - (1.0 / material.yc_mpa)
    f11 = 1.0 / (material.xt_mpa * material.xc_mpa)
    f22 = 1.0 / (material.yt_mpa * material.yc_mpa)
    f66 = 1.0 / (material.s12_mpa ** 2)
    f12 = -0.5 * math.sqrt(f11 * f22)

    nu21 = material.nu12 * material.e2_mpa / material.e1_mpa
    denom = 1.0 - material.nu12 * nu21
    q11 = material.e1_mpa / denom
    q22 = material.e2_mpa / denom
    q12 = material.nu12 * material.e2_mpa / denom
    q66 = material.g12_mpa

    max_tw = 0.0
    for ang in ply_angles_deg:
        th = math.radians(float(ang))
        c, s = math.cos(th), math.sin(th)
        e1 = eps_x * c * c + eps_y * s * s
        e2 = eps_x * s * s + eps_y * c * c
        g12 = 2.0 * (eps_y - eps_x) * s * c
        s1 = q11 * e1 + q12 * e2
        s2 = q12 * e1 + q22 * e2
        t12 = q66 * g12
        tw = (
            f1 * s1
            + f2 * s2
            + f11 * s1 * s1
            + f22 * s2 * s2
            + f66 * t12 * t12
            + 2.0 * f12 * s1 * s2
        )
        if tw > max_tw:
            max_tw = tw

    rf = 1.0 / math.sqrt(max(max_tw, 1e-12))
    # Parabolic interlaminar shear stress tau_max = 1.5 * V / h
    ilss_mpa = 1.5 * abs(shear_v_n_per_mm) / h
    ilss_sf = material.ilss_allow_mpa / max(ilss_mpa, 1e-6)
    mass_kg = (shell_area_mm2 * h) * 1e-9 * material.density_kg_m3

    return CompositeShellResult(
        material_name=material.name,
        ply_angles_deg=tuple(float(a) for a in ply_angles_deg),
        total_thickness_mm=h,
        shell_area_mm2=shell_area_mm2,
        min_curvature_radius_mm=min_curvature_radius_mm,
        laminate_mass_kg=mass_kg,
        a11_n_per_mm=a11,
        a22_n_per_mm=a22,
        d11_n_mm=d11,
        d22_n_mm=d22,
        ex_eff_mpa=ex_eff,
        max_tsai_wu_index=max_tw,
        fpf_reserve_factor=rf,
        ilss_mpa=ilss_mpa,
        ilss_sf=ilss_sf,
        passed=(rf >= 1.5 and ilss_sf >= 1.5),
    )


def analyze_brep_composite_shell(
    shape: Any,
    ply_angles_deg: Sequence[float],
    nx_n_per_mm: float,
    shear_v_n_per_mm: float = 0.0,
    material: OrthotropicPlyMaterial = IM7_8552_CFRP,
) -> CompositeShellResult:
    """Extract shell surface area & min cylinder/sphere radius from OCC B-Rep -> CLT report."""
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Sphere
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_FACE
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    area_mm2 = max(float(sprops.Mass()), 1.0)

    min_r: float | None = None
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        surf = BRepAdaptor_Surface(topods.Face(exp.Current()))
        stype = surf.GetType()
        r: float | None = None
        if stype == GeomAbs_Cylinder:
            r = float(surf.Cylinder().Radius())
        elif stype == GeomAbs_Sphere:
            r = float(surf.Sphere().Radius())
        if r is not None and r > 0.0 and (min_r is None or r < min_r):
            min_r = r
        exp.Next()

    return evaluate_composite_layup(
        ply_angles_deg=ply_angles_deg,
        nx_n_per_mm=nx_n_per_mm,
        shear_v_n_per_mm=shear_v_n_per_mm,
        shell_area_mm2=area_mm2,
        min_curvature_radius_mm=min_r,
        material=material,
    )
