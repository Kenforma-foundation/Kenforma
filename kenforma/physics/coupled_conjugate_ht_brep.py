"""Live OCC B-Rep conjugate heat transfer (CHT) for liquid-cooled cold plates.

Extracts solid conduction thickness and internal cylindrical cooling channels
from a live OCC B-Rep cold-plate solid, computes Reynolds/Nusselt numbers via
Gnielinski (turbulent) or Shah-London laminar correlations, and evaluates total
thermal resistance, junction temperature, and coolant pressure drop. All OCC
imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class CoolantSpec:
    name: str
    density_kg_m3: float
    cp_j_kg_k: float
    viscosity_pa_s: float
    k_fluid_w_m_k: float
    inlet_temp_c: float = 25.0


WATER_25C = CoolantSpec(
    name="Water-25C",
    density_kg_m3=997.0,
    cp_j_kg_k=4182.0,
    viscosity_pa_s=8.9e-4,
    k_fluid_w_m_k=0.607,
    inlet_temp_c=25.0,
)


def resolve_solid_conductivity_w_m_k(material: Any) -> float:
    """Map a Kenforma Part Material to thermal conductivity (W/(m*K))."""
    name = str(getattr(material, "name", "") or "").lower()
    if "copper" in name or "cu" in name:
        return 385.0
    if "titanium" in name or "ti-" in name or "ti6" in name:
        return 7.0
    if "inconel" in name or "nickel" in name:
        return 11.4
    if "steel" in name or "4140" in name or "304" in name or "316" in name or "iron" in name:
        return 50.0
    return 167.0


@dataclass(frozen=True)
class ConjugateHTResult:
    channel_count: int
    channel_diameter_mm: float
    channel_length_mm: float
    conduction_thickness_mm: float
    reynolds_number: float
    prandtl_number: float
    nusselt_number: float
    h_conv_w_m2_k: float
    r_cond_k_w: float
    r_conv_k_w: float
    r_fluid_k_w: float
    r_total_k_w: float
    outlet_temp_c: float
    max_surface_temp_c: float
    pressure_drop_kpa: float


def compute_conjugate_coldplate_ht(
    heat_load_w: float,
    total_flow_lpm: float,
    channel_count: int,
    channel_diameter_mm: float,
    channel_length_mm: float,
    conduction_thickness_mm: float,
    footprint_area_mm2: float,
    k_solid_w_m_k: float = 167.0,
    coolant: CoolantSpec = WATER_25C,
) -> ConjugateHTResult:
    """Coupled 1D solid conduction + Gnielinski/Dittus-Boelter internal convection."""
    if heat_load_w <= 0.0 or total_flow_lpm <= 0.0 or channel_count <= 0:
        raise ValueError("heat_load_w, total_flow_lpm, and channel_count must be positive")
    if channel_diameter_mm <= 0.0 or channel_length_mm <= 0.0:
        raise ValueError("channel dimensions must be positive")

    d_m = channel_diameter_mm * 1e-3
    l_m = channel_length_mm * 1e-3
    t_m = max(conduction_thickness_mm * 1e-3, 1e-4)
    a_foot_m2 = max(footprint_area_mm2 * 1e-6, 1e-5)

    vol_flow_m3_s = total_flow_lpm / 60000.0
    m_dot_total = vol_flow_m3_s * coolant.density_kg_m3
    a_ch = 0.25 * math.pi * d_m * d_m
    vel = (vol_flow_m3_s / channel_count) / a_ch

    re = coolant.density_kg_m3 * vel * d_m / coolant.viscosity_pa_s
    pr = coolant.cp_j_kg_k * coolant.viscosity_pa_s / coolant.k_fluid_w_m_k

    if re >= 3000.0:
        # Petukhov friction factor + Gnielinski Nusselt correlation
        f_darcy = (0.790 * math.log(re) - 1.64) ** (-2)
        nu = ((f_darcy / 8.0) * (re - 1000.0) * pr) / (
            1.0 + 12.7 * math.sqrt(f_darcy / 8.0) * (pr ** (2.0 / 3.0) - 1.0)
        )
    elif re >= 2300.0:
        # Dittus-Boelter transition blend
        f_darcy = 0.3164 * (re ** (-0.25))
        nu = 0.023 * (re ** 0.8) * (pr ** 0.4)
    else:
        f_darcy = 64.0 / max(re, 1.0)
        nu = 4.36

    h_conv = nu * coolant.k_fluid_w_m_k / d_m
    wetted_area_m2 = channel_count * math.pi * d_m * l_m
    r_cond = t_m / (k_solid_w_m_k * a_foot_m2)
    r_conv = 1.0 / (h_conv * wetted_area_m2)
    r_fluid = 0.5 / (m_dot_total * coolant.cp_j_kg_k)
    r_total = r_cond + r_conv + r_fluid

    dt_fluid = heat_load_w / (m_dot_total * coolant.cp_j_kg_k)
    t_out = coolant.inlet_temp_c + dt_fluid
    t_max = coolant.inlet_temp_c + heat_load_w * r_total
    dp_pa = f_darcy * (l_m / d_m) * 0.5 * coolant.density_kg_m3 * vel * vel
    return ConjugateHTResult(
        channel_count=channel_count,
        channel_diameter_mm=channel_diameter_mm,
        channel_length_mm=channel_length_mm,
        conduction_thickness_mm=conduction_thickness_mm,
        reynolds_number=re,
        prandtl_number=pr,
        nusselt_number=nu,
        h_conv_w_m2_k=h_conv,
        r_cond_k_w=r_cond,
        r_conv_k_w=r_conv,
        r_fluid_k_w=r_fluid,
        r_total_k_w=r_total,
        outlet_temp_c=t_out,
        max_surface_temp_c=t_max,
        pressure_drop_kpa=dp_pa * 1e-3,
    )


def _canonical_axis(dx: float, dy: float, dz: float) -> tuple[float, float, float]:
    norm = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    ux, uy, uz = dx / norm, dy / norm, dz / norm
    for comp in (ux, uy, uz):
        if abs(comp) > 1e-3:
            if comp < 0.0:
                ux, uy, uz = -ux, -uy, -uz
            break
    return (round(ux, 2), round(uy, 2), round(uz, 2))


def select_fluid_channel_group(
    bores: list[tuple[tuple[float, float, float], float, float]],
) -> tuple[int, float, float]:
    """Group internal bores by (axis, diameter, length) and pick dominant fluid channels.

    Each bore is ``(canonical_axis, diameter_mm, length_mm)``. Grouping by axis
    and dimensions separates long parallel cooling channels from short mounting
    bolt holes; ranking by total wetted surface area selects the fluid channels.
    """
    groups: dict[tuple[tuple[float, float, float], int, int], list[tuple[float, float]]] = {}
    for axis, d_mm, l_mm in bores:
        key = (axis, int(round(d_mm * 2.0)), int(round(l_mm / 2.0)))
        groups.setdefault(key, []).append((d_mm, l_mm))

    def _group_score(items: list[tuple[float, float]]) -> tuple[float, float, int]:
        wetted = sum(math.pi * d * ln for d, ln in items)
        avg_l = sum(ln for _, ln in items) / len(items)
        return (wetted, avg_l, len(items))

    best = max(groups.values(), key=_group_score)
    n_ch = len(best)
    return (
        n_ch,
        sum(c[0] for c in best) / n_ch,
        sum(c[1] for c in best) / n_ch,
    )


def analyze_brep_conjugate_ht(
    shape: Any,
    heat_load_w: float,
    total_flow_lpm: float,
    k_solid_w_m_k: float = 167.0,
    coolant: CoolantSpec = WATER_25C,
) -> ConjugateHTResult:
    """Extract cooling channels & plate geometry from OCC cold-plate -> CHT result."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAdaptor import BRepAdaptor_Surface
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepTools import breptools
    from OCC.Core.GeomAbs import GeomAbs_Cylinder
    from OCC.Core.TopAbs import TopAbs_FACE, TopAbs_REVERSED
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import topods

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(shape, bbox, True, False)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()
    lx = max(float(xmax - xmin), 1.0)
    ly = max(float(ymax - ymin), 1.0)
    lz = max(float(zmax - zmin), 1.0)

    # Deduplicate split cylindrical faces belonging to the same physical bore
    unique_bores: dict[tuple[Any, ...], tuple[tuple[float, float, float], float, float]] = {}
    exp = TopExp_Explorer(shape, TopAbs_FACE)
    while exp.More():
        face = topods.Face(exp.Current())
        surf = BRepAdaptor_Surface(face)
        if surf.GetType() == GeomAbs_Cylinder:
            cyl = surf.Cylinder()
            is_internal = (face.Orientation() == TopAbs_REVERSED) == bool(cyl.Direct())
            if is_internal:
                d_mm = 2.0 * float(cyl.Radius())
                _umin, _umax, vmin, vmax = breptools.UVBounds(face)
                length_mm = abs(float(vmax) - float(vmin))
                if length_mm > 5.0 and d_mm > 1.0:
                    ad = cyl.Axis().Direction()
                    axis = _canonical_axis(ad.X(), ad.Y(), ad.Z())
                    loc = cyl.Location()
                    proj = loc.X() * axis[0] + loc.Y() * axis[1] + loc.Z() * axis[2]
                    px = round(loc.X() - proj * axis[0], 1)
                    py = round(loc.Y() - proj * axis[1], 1)
                    pz = round(loc.Z() - proj * axis[2], 1)
                    bkey = (axis, px, py, pz, round(d_mm, 1))
                    prev = unique_bores.get(bkey)
                    if prev is None or length_mm > prev[2]:
                        unique_bores[bkey] = (axis, d_mm, length_mm)
        exp.Next()

    plate_t = min(lx, ly, lz)
    footprint = (lx * ly * lz) / plate_t
    if unique_bores:
        n_ch, avg_d, avg_l = select_fluid_channel_group(list(unique_bores.values()))
    else:
        n_ch = 1
        avg_d = max(0.3 * plate_t, 4.0)
        avg_l = max(lx, ly, lz)

    t_cond = max(0.5 * (plate_t - avg_d), 1.5)
    return compute_conjugate_coldplate_ht(
        heat_load_w=heat_load_w,
        total_flow_lpm=total_flow_lpm,
        channel_count=n_ch,
        channel_diameter_mm=avg_d,
        channel_length_mm=avg_l,
        conduction_thickness_mm=t_cond,
        footprint_area_mm2=footprint,
        k_solid_w_m_k=k_solid_w_m_k,
        coolant=coolant,
    )
