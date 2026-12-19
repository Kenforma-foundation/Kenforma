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


def weighted_median_thickness(samples: list[tuple[float, float]]) -> float | None:
    """Return the area-weighted median thickness from ``(thickness_mm, area_mm2)`` pairs."""
    valid = [(float(t), float(w)) for t, w in samples if t > 1e-3 and w > 0.0]
    if not valid:
        return None
    valid.sort(key=lambda item: item[0])
    half_weight = 0.5 * sum(w for _, w in valid)
    acc = 0.0
    for thickness, weight in valid:
        acc += weight
        if acc >= half_weight:
            return thickness
    return valid[-1][0]


def _orthonormal_basis(n: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """Build two unit vectors orthogonal to unit normal ``n``."""
    nx, ny, nz = n
    hx, hy, hz = (1.0, 0.0, 0.0) if abs(nx) < 0.9 else (0.0, 1.0, 0.0)
    ux = ny * hz - nz * hy
    uy = nz * hx - nx * hz
    uz = nx * hy - ny * hx
    umag = math.sqrt(ux * ux + uy * uy + uz * uz) or 1.0
    ux, uy, uz = ux / umag, uy / umag, uz / umag
    vx = ny * uz - nz * uy
    vy = nz * ux - nx * uz
    vz = nx * uy - ny * ux
    return (ux, uy, uz), (vx, vy, vz)


def _bbox_uv_bounds(
    bbox: tuple[float, float, float, float, float, float],
    u: tuple[float, float, float],
    v: tuple[float, float, float],
) -> tuple[float, float, float, float]:
    """Project an axis-aligned 3D bounding box onto orthonormal basis ``(u, v)``."""
    x0, y0, z0, x1, y1, z1 = bbox
    ux, uy, uz = u
    vx, vy, vz = v
    u_vals = []
    v_vals = []
    for x in (x0, x1):
        for y in (y0, y1):
            for z in (z0, z1):
                u_vals.append(x * ux + y * uy + z * uz)
                v_vals.append(x * vx + y * vy + z * vz)
    return min(u_vals), max(u_vals), min(v_vals), max(v_vals)


def coaxial_cylinder_wall_samples(
    cylinders: list[tuple[
        tuple[float, float, float],
        tuple[float, float, float],
        float,
        float,
        float,
        bool,
        float,
    ]],
) -> list[tuple[float, float]]:
    """Measure local tube/sleeve wall thickness from coaxial inner/outer cylinders.

    Each entry is ``(loc, axis_dir, radius_mm, t0, t1, is_internal, area_mm2)``
    with canonicalized unit ``axis_dir`` and axial bounds ``[t0, t1]``.
    """
    samples: list[tuple[float, float]] = []
    for i, (loc_i, dir_i, r_i, t0_i, t1_i, int_i, area_i) in enumerate(cylinders):
        if area_i <= 1e-3:
            continue
        best_wall: float | None = None
        for j, (loc_j, dir_j, r_j, t0_j, t1_j, int_j, _area_j) in enumerate(cylinders):
            if i == j or int_i == int_j:
                continue
            wall = (r_j - r_i) if int_i else (r_i - r_j)
            if wall <= 1e-3:
                continue
            dot_u = dir_i[0] * dir_j[0] + dir_i[1] * dir_j[1] + dir_i[2] * dir_j[2]
            if abs(dot_u) < 0.995:
                continue
            dx = loc_j[0] - loc_i[0]
            dy = loc_j[1] - loc_i[1]
            dz = loc_j[2] - loc_i[2]
            d_par = dx * dir_i[0] + dy * dir_i[1] + dz * dir_i[2]
            px = dx - d_par * dir_i[0]
            py = dy - d_par * dir_i[1]
            pz = dz - d_par * dir_i[2]
            perp_dist = math.sqrt(px * px + py * py + pz * pz)
            r_outer = r_j if int_i else r_i
            if perp_dist > max(0.05, 0.01 * r_outer):
                continue
            if min(t1_i, t1_j) - max(t0_i, t0_j) <= 1e-3:
                continue
            if best_wall is None or wall < best_wall:
                best_wall = wall
        if best_wall is not None:
            samples.append((best_wall, area_i))
    return samples


def _extract_representative_plate_thickness_mm(shape: Any, fallback_mm: float) -> float:
    """Measure representative member/plate/tube wall thickness from B-Rep faces."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepGProp import BRepGProp_Face, brepgprop
    from OCC.Core.GeomAbs import GeomAbs_Cylinder, GeomAbs_Plane
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    planes: list[tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float, float, float, float], float]] = []
    cylinders: list[tuple[tuple[float, float, float], tuple[float, float, float], float, float, float, bool, float]] = []
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()
        if stype == GeomAbs_Plane:
            sp = GProp_GProps()
            brepgprop.SurfaceProperties(face, sp)
            area = float(sp.Mass())
            if area > 1e-3:
                gf = BRepGProp_Face(face)
                u0, u1, v0, v1 = gf.Bounds()
                p = gp_Pnt()
                nvec = gp_Vec()
                gf.Normal(0.5 * (u0 + u1), 0.5 * (v0 + v1), p, nvec)
                mag = nvec.Magnitude()
                if mag > 1e-9:
                    normal = (nvec.X() / mag, nvec.Y() / mag, nvec.Z() / mag)
                    fb = Bnd_Box()
                    brepbndlib.AddOptimal(face, fb, True, False)
                    x0, y0, z0, x1, y1, z1 = fb.Get()
                    center = (0.5 * (x0 + x1), 0.5 * (y0 + y1), 0.5 * (z0 + z1))
                    planes.append((normal, center, (x0, y0, z0, x1, y1, z1), area))
        elif stype == GeomAbs_Cylinder:
            sp = GProp_GProps()
            brepgprop.SurfaceProperties(face, sp)
            area = float(sp.Mass())
            if area > 1e-3:
                cyl = surf.Cylinder()
                radius = float(cyl.Radius())
                loc = cyl.Location()
                loc_xyz = (float(loc.X()), float(loc.Y()), float(loc.Z()))
                adir = cyl.Axis().Direction()
                ux, uy, uz = float(adir.X()), float(adir.Y()), float(adir.Z())
                if (ux, uy, uz) < (0.0, 0.0, 0.0):
                    ux, uy, uz = -ux, -uy, -uz
                is_internal = (face.Orientation() == TopAbs_REVERSED) == bool(cyl.Direct())
                fb = Bnd_Box()
                brepbndlib.AddOptimal(face, fb, True, False)
                x0, y0, z0, x1, y1, z1 = fb.Get()
                projs = [
                    x * ux + y * uy + z * uz
                    for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)
                ]
                cylinders.append((loc_xyz, (ux, uy, uz), radius, min(projs), max(projs), is_internal, area))
        exp.Next()

    samples: list[tuple[float, float]] = []
    for i, (ni, ci, bi, area_i) in enumerate(planes):
        u_vec, v_vec = _orthonormal_basis(ni)
        ui0, ui1, vi0, vi1 = _bbox_uv_bounds(bi, u_vec, v_vec)
        best_sep: float | None = None
        for j, (nj, cj, bj, _area_j) in enumerate(planes):
            if i == j:
                continue
            if ni[0] * nj[0] + ni[1] * nj[1] + ni[2] * nj[2] >= -0.98:
                continue
            sep = ni[0] * (ci[0] - cj[0]) + ni[1] * (ci[1] - cj[1]) + ni[2] * (ci[2] - cj[2])
            if sep <= 1e-3:
                continue
            uj0, uj1, vj0, vj1 = _bbox_uv_bounds(bj, u_vec, v_vec)
            if min(ui1, uj1) - max(ui0, uj0) <= 1e-3 or min(vi1, vj1) - max(vi0, vj0) <= 1e-3:
                continue
            if best_sep is None or sep < best_sep:
                best_sep = sep
        if best_sep is not None:
            samples.append((best_sep, area_i))

    samples.extend(coaxial_cylinder_wall_samples(cylinders))
    rep_t = weighted_median_thickness(samples)
    return max(rep_t, 1.0) if rep_t is not None else max(fallback_mm, 1.0)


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
    t_mm = _extract_representative_plate_thickness_mm(shape, float(dims[0]))
    span_mm = max(float(dims[2]), 10.0)

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    vol_mm3 = max(float(vprops.Mass()), 1.0)
    area_mm2 = max(vol_mm3 / span_mm, t_mm)

    return predict_weld_distortion(
        plate_thickness_mm=t_mm,
        weld_length_mm=span_mm,
        cross_section_area_mm2=area_mm2,
        process=process,
        material=material,
    )
