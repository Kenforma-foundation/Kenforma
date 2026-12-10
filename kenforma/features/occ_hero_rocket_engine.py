"""Hero Assembly v7 — OCC 5-solid liquid rocket engine thrust chamber (Sprint 85 Track 1).

Builds a valid 5-solid OCC B-Rep compound of a regeneratively cooled liquid
rocket engine assembly:
1. ``regen_bell_nozzle`` — Revolved chamber + converging throat + parabolic bell nozzle
2. ``pintle_injector_head`` — Pressure dome, flange & central pintle injector post
3. ``propellant_manifold_ring`` — Annular upper propellant collector manifold with inlet port
4. ``gimbal_mount_yoke`` — Thrust-takeout upper collar with orthogonal gimbal trunnions
5. ``throat_cooling_jacket`` — External structural regenerative cooling jacket around throat

Includes pure-Python propulsion/structural sizing, per-solid mass/CoM report,
and AP214 STEP export. Zero OCC/PyQt6/OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 50 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class RocketEngineSpec:
    """Parametric specification for Hero Assembly v7 liquid rocket engine."""

    chamber_radius: Quantity = 55.0 * mm
    throat_radius: Quantity = 30.0 * mm
    exit_radius: Quantity = 95.0 * mm
    chamber_length: Quantity = 140.0 * mm
    converge_length: Quantity = 55.0 * mm
    nozzle_length: Quantity = 190.0 * mm
    wall_thickness: Quantity = 4.5 * mm
    injector_thickness: Quantity = 24.0 * mm
    pintle_radius: Quantity = 14.0 * mm
    pintle_length: Quantity = 42.0 * mm
    manifold_tube_radius: Quantity = 14.0 * mm
    gimbal_height: Quantity = 65.0 * mm
    trunnion_radius: Quantity = 12.0 * mm
    trunnion_span: Quantity = 150.0 * mm
    jacket_thickness: Quantity = 5.0 * mm
    chamber_pressure_mpa: float = 6.5
    gamma: float = 1.22
    c_star_m_s: float = 1720.0
    ambient_pressure_mpa: float = 0.101325
    chamber_density_kg_m3: float = 8900.0
    structural_density_kg_m3: float = 8190.0
    yield_strength_mpa: float = 480.0


@dataclass(frozen=True)
class RocketComponentMass:
    """Mass properties for one solid component of the rocket engine."""

    name: str
    volume_mm3: float
    mass_kg: float
    com_mm: tuple[float, float, float]
    is_valid: bool


@dataclass(frozen=True)
class RocketEngineAnalysis:
    """Propulsion, expansion ratio, thrust, Isp, and chamber wall margin metrics."""

    expansion_ratio: float
    contraction_ratio: float
    throat_area_m2: float
    chamber_volume_l: float
    l_star_m: float
    mass_flow_kg_s: float
    thrust_vac_kn: float
    thrust_sl_kn: float
    isp_vac_s: float
    chamber_hoop_stress_mpa: float
    chamber_wall_sf: float


@dataclass(frozen=True)
class RocketEngineBRepResult:
    """OCC 5-solid compound build result + mass/CoM report."""

    shape: Any
    is_valid: bool
    n_solids: int
    components: tuple[RocketComponentMass, ...]
    total_volume_mm3: float
    total_mass_kg: float
    overall_com_mm: tuple[float, float, float]
    bbox_mm: tuple[float, float, float, float, float, float]
    analysis: RocketEngineAnalysis


def analyze_hero_rocket_engine(spec: RocketEngineSpec) -> RocketEngineAnalysis:
    """Pure-Python 1D rocket propulsion & chamber structural sizing."""
    r_c = _to_mm(spec.chamber_radius, 'chamber_radius')
    r_t = _to_mm(spec.throat_radius, 'throat_radius')
    r_e = _to_mm(spec.exit_radius, 'exit_radius')
    l_c = _to_mm(spec.chamber_length, 'chamber_length')
    l_conv = _to_mm(spec.converge_length, 'converge_length')
    l_noz = _to_mm(spec.nozzle_length, 'nozzle_length')
    t_w = _to_mm(spec.wall_thickness, 'wall_thickness')

    if r_t <= 0.0 or r_c <= r_t or r_e <= r_t:
        raise ValueError('Require 0 < throat_radius < chamber_radius and throat_radius < exit_radius')
    if l_c <= 0.0 or l_conv <= 0.0 or l_noz <= 0.0 or t_w <= 0.0:
        raise ValueError('All lengths and wall_thickness must be positive')

    eps = (r_e / r_t) ** 2
    cr = (r_c / r_t) ** 2
    a_t = math.pi * (r_t * 1e-3) ** 2
    a_e = math.pi * (r_e * 1e-3) ** 2

    # Chamber + converging frustum volume
    v_cyl = math.pi * (r_c * 1e-3) ** 2 * (l_c * 1e-3)
    v_conv = (math.pi * (l_conv * 1e-3) / 3.0) * (
        (r_c * 1e-3) ** 2 + (r_c * 1e-3) * (r_t * 1e-3) + (r_t * 1e-3) ** 2
    )
    v_ch = v_cyl + v_conv
    l_star = v_ch / a_t

    p_c_pa = spec.chamber_pressure_mpa * 1e6
    p_a_pa = spec.ambient_pressure_mpa * 1e6
    mdot = p_c_pa * a_t / spec.c_star_m_s

    # Isentropic exit Mach approximation via bisection on area-Mach relation
    g = spec.gamma
    gp1 = g + 1.0
    gm1 = g - 1.0
    lo, hi = 1.05, 10.0
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        ar = (1.0 / mid) * ((2.0 / gp1) * (1.0 + 0.5 * gm1 * mid * mid)) ** (gp1 / (2.0 * gm1))
        if ar < eps:
            lo = mid
        else:
            hi = mid
    m_e = 0.5 * (lo + hi)
    p_e_over_pc = (1.0 + 0.5 * gm1 * m_e * m_e) ** (-g / gm1)

    cf_ideal = math.sqrt(
        (2.0 * g * g / gm1) * ((2.0 / gp1) ** (gp1 / gm1)) * (1.0 - p_e_over_pc ** (gm1 / g))
    )
    cf_vac = 0.98 * (cf_ideal + p_e_over_pc * eps)
    f_vac = cf_vac * p_c_pa * a_t
    f_sl = f_vac - p_a_pa * a_e
    isp_vac = f_vac / (mdot * 9.80665)

    hoop_mpa = spec.chamber_pressure_mpa * r_c / t_w
    sf = spec.yield_strength_mpa / max(hoop_mpa, 1e-9)

    return RocketEngineAnalysis(
        expansion_ratio=eps,
        contraction_ratio=cr,
        throat_area_m2=a_t,
        chamber_volume_l=v_ch * 1000.0,
        l_star_m=l_star,
        mass_flow_kg_s=mdot,
        thrust_vac_kn=f_vac * 1e-3,
        thrust_sl_kn=f_sl * 1e-3,
        isp_vac_s=isp_vac,
        chamber_hoop_stress_mpa=hoop_mpa,
        chamber_wall_sf=sf,
    )


def _measure_solid(shape: Any, name: str, density_kg_m3: float) -> RocketComponentMass:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol = float(props.Mass())
    com = props.CentreOfMass()
    return RocketComponentMass(
        name=name,
        volume_mm3=vol,
        mass_kg=vol * 1e-9 * density_kg_m3,
        com_mm=(float(com.X()), float(com.Y()), float(com.Z())),
        is_valid=bool(BRepCheck_Analyzer(shape).IsValid()),
    )


def build_hero_rocket_engine_brep(spec: RocketEngineSpec) -> RocketEngineBRepResult:
    """Build Hero Assembly v7: 5-solid valid OCC B-Rep liquid rocket engine compound."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeRevol,
        BRepPrimAPI_MakeTorus,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound

    analysis = analyze_hero_rocket_engine(spec)
    r_c = _to_mm(spec.chamber_radius, 'chamber_radius')
    r_t = _to_mm(spec.throat_radius, 'throat_radius')
    r_e = _to_mm(spec.exit_radius, 'exit_radius')
    l_c = _to_mm(spec.chamber_length, 'chamber_length')
    l_conv = _to_mm(spec.converge_length, 'converge_length')
    l_noz = _to_mm(spec.nozzle_length, 'nozzle_length')
    t_w = _to_mm(spec.wall_thickness, 'wall_thickness')
    t_inj = _to_mm(spec.injector_thickness, 'injector_thickness')
    r_pin = _to_mm(spec.pintle_radius, 'pintle_radius')
    l_pin = _to_mm(spec.pintle_length, 'pintle_length')
    r_man = _to_mm(spec.manifold_tube_radius, 'manifold_tube_radius')
    h_gim = _to_mm(spec.gimbal_height, 'gimbal_height')
    r_trun = _to_mm(spec.trunnion_radius, 'trunnion_radius')
    span_trun = _to_mm(spec.trunnion_span, 'trunnion_span')
    t_jkt = _to_mm(spec.jacket_thickness, 'jacket_thickness')

    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    z_throat = -(l_c + l_conv)

    # 1. Solid 1: Regenerative Bell Nozzle & Combustion Chamber (revolved in XZ plane around Z)
    inner_pts: list[tuple[float, float]] = [
        (r_c, 0.0),
        (r_c, -l_c),
        (r_t, z_throat),
    ]
    n_bell = 8
    for i in range(1, n_bell + 1):
        u = i / n_bell
        # Parabolic Rao-like bell contour: steep near throat, shallower at exit
        r_b = r_t + (r_e - r_t) * (1.35 * u - 0.35 * u * u)
        z_b = z_throat - u * l_noz
        inner_pts.append((r_b, z_b))
    outer_pts = [(r + t_w, z) for r, z in reversed(inner_pts)]

    poly_noz = BRepBuilderAPI_MakePolygon()
    for r_val, z_val in inner_pts + outer_pts:
        poly_noz.Add(gp_Pnt(r_val, 0.0, z_val))
    poly_noz.Close()
    face_noz = BRepBuilderAPI_MakeFace(poly_noz.Wire(), True).Face()
    s1_nozzle = BRepPrimAPI_MakeRevol(face_noz, z_axis, 2.0 * math.pi).Shape()

    # 2. Solid 2: Pintle Injector Head (dome flange + central pintle post extending into -Z)
    ax_inj = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    inj_plate = BRepPrimAPI_MakeCylinder(ax_inj, r_c + t_w + 12.0, t_inj).Shape()
    ax_pin = gp_Ax2(gp_Pnt(0.0, 0.0, -l_pin), gp_Dir(0.0, 0.0, 1.0))
    pintle = BRepPrimAPI_MakeCylinder(ax_pin, r_pin, l_pin + t_inj).Shape()
    fuse_inj = BRepAlgoAPI_Fuse(inj_plate, pintle)
    fuse_inj.Build()
    s2_injector = fuse_inj.Shape()

    # 3. Solid 3: Propellant Manifold Ring (torus around upper chamber + radial inlet boss)
    z_man = -0.35 * l_c
    r_man_maj = r_c + t_w + r_man + 2.0
    ax_man = gp_Ax2(gp_Pnt(0.0, 0.0, z_man), gp_Dir(0.0, 0.0, 1.0))
    torus = BRepPrimAPI_MakeTorus(ax_man, r_man_maj, r_man).Shape()
    ax_port = gp_Ax2(gp_Pnt(r_man_maj, 0.0, z_man), gp_Dir(1.0, 0.0, 0.0))
    inlet_port = BRepPrimAPI_MakeCylinder(ax_port, 0.7 * r_man, 32.0).Shape()
    fuse_man = BRepAlgoAPI_Fuse(torus, inlet_port)
    fuse_man.Build()
    s3_manifold = fuse_man.Shape()

    # 4. Solid 4: Gimbal Mount Yoke (upper thrust collar + dual orthogonal trunnions)
    ax_gim = gp_Ax2(gp_Pnt(0.0, 0.0, t_inj), gp_Dir(0.0, 0.0, 1.0))
    gim_outer = BRepPrimAPI_MakeCylinder(ax_gim, 0.62 * r_c, h_gim).Shape()
    gim_bore = BRepPrimAPI_MakeCylinder(ax_gim, 0.38 * r_c, h_gim + 1.0).Shape()
    gim_collar = BRepAlgoAPI_Cut(gim_outer, gim_bore)
    gim_collar.Build()
    z_trun = t_inj + 0.65 * h_gim
    ax_tx = gp_Ax2(gp_Pnt(-0.5 * span_trun, 0.0, z_trun), gp_Dir(1.0, 0.0, 0.0))
    trun_x = BRepPrimAPI_MakeCylinder(ax_tx, r_trun, span_trun).Shape()
    fuse_gim = BRepAlgoAPI_Fuse(gim_collar.Shape(), trun_x)
    fuse_gim.Build()
    s4_gimbal = fuse_gim.Shape()

    # 5. Solid 5: Throat Cooling Jacket (structural sleeve around converging/throat region)
    z_j_top = -0.70 * l_c
    z_j_bot = z_throat - 0.30 * l_noz
    r_j_in = r_c + t_w + 4.0
    r_j_out = r_j_in + t_jkt
    ax_j = gp_Ax2(gp_Pnt(0.0, 0.0, z_j_bot), gp_Dir(0.0, 0.0, 1.0))
    j_outer = BRepPrimAPI_MakeCylinder(ax_j, r_j_out, z_j_top - z_j_bot).Shape()
    j_inner = BRepPrimAPI_MakeCylinder(ax_j, r_j_in, z_j_top - z_j_bot + 1.0).Shape()
    cut_j = BRepAlgoAPI_Cut(j_outer, j_inner)
    cut_j.Build()
    s5_jacket = cut_j.Shape()

    # Assemble 5-solid compound & measure mass/CoM
    parts = [
        ('regen_bell_nozzle', s1_nozzle, spec.chamber_density_kg_m3),
        ('pintle_injector_head', s2_injector, spec.structural_density_kg_m3),
        ('propellant_manifold_ring', s3_manifold, spec.structural_density_kg_m3),
        ('gimbal_mount_yoke', s4_gimbal, spec.structural_density_kg_m3),
        ('throat_cooling_jacket', s5_jacket, spec.structural_density_kg_m3),
    ]
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    comp_masses: list[RocketComponentMass] = []
    for name, s_obj, rho in parts:
        builder.Add(comp, s_obj)
        comp_masses.append(_measure_solid(s_obj, name, rho))

    is_valid = all(c.is_valid for c in comp_masses) and bool(BRepCheck_Analyzer(comp).IsValid())
    exp = TopExp_Explorer(comp, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    tot_vol = sum(c.volume_mm3 for c in comp_masses)
    tot_mass = sum(c.mass_kg for c in comp_masses)
    cx = sum(c.mass_kg * c.com_mm[0] for c in comp_masses) / max(tot_mass, 1e-12)
    cy = sum(c.mass_kg * c.com_mm[1] for c in comp_masses) / max(tot_mass, 1e-12)
    cz = sum(c.mass_kg * c.com_mm[2] for c in comp_masses) / max(tot_mass, 1e-12)

    box = Bnd_Box()
    brepbndlib.Add(comp, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return RocketEngineBRepResult(
        shape=comp,
        is_valid=is_valid,
        n_solids=n_solids,
        components=tuple(comp_masses),
        total_volume_mm3=tot_vol,
        total_mass_kg=tot_mass,
        overall_com_mm=(cx, cy, cz),
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        analysis=analysis,
    )


def export_hero_rocket_engine_step(result: RocketEngineBRepResult, out_path: str | Path) -> Path:
    """Export Hero Assembly v7 5-solid rocket engine compound to AP214 STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(dest))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}')
    return dest
