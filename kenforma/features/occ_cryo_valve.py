"""OCC B-Rep cryogenic globe valve body & extended thermal-break bonnet (Sprint 83 Track 1).

Builds a parametrically sized BS 6364 / ASME B16.34 cryogenic globe valve with:
- Horizontal inlet/outlet nozzles and central globe chamber
- Raised-face flanged ends with circularly patterned bolt holes
- Extended thin-walled thermal-break bonnet column & top packing-gland flange

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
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
    raise TypeError(f'{name} must be a length Quantity (e.g. 25 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class CryoValveSpec:
    """Parametric specification for a cryogenic globe valve with extended bonnet."""

    nominal_bore: Quantity = 25.0 * mm
    body_outer_radius: Quantity = 34.0 * mm
    face_to_face: Quantity = 160.0 * mm
    flange_od: Quantity = 115.0 * mm
    flange_thickness: Quantity = 18.0 * mm
    bolt_circle: Quantity = 85.0 * mm
    n_bolts: int = 4
    bolt_hole_diameter: Quantity = 14.0 * mm
    bonnet_length: Quantity = 260.0 * mm
    bonnet_od: Quantity = 42.0 * mm
    bonnet_wall: Quantity = 3.0 * mm
    gland_flange_od: Quantity = 76.0 * mm
    gland_flange_thickness: Quantity = 12.0 * mm
    fluid_temp_k: float = 77.0
    ambient_temp_k: float = 293.15
    design_pressure_mpa: float = 4.0
    allowable_stress_mpa: float = 137.0
    thermal_conductivity_w_mk: float = 13.5
    ambient_h_w_m2k: float = 12.0
    density_kg_m3: float = 8000.0


@dataclass(frozen=True)
class CryoValveAnalysis:
    """ASME B16.34 wall margin, BS 6364 thermal break & Cv flow sizing."""

    nominal_bore_mm: float
    min_required_wall_mm: float
    actual_body_wall_mm: float
    wall_safety_factor: float
    bonnet_heat_leak_w: float
    packing_gland_temp_k: float
    packing_above_freezing: bool
    valve_cv_gpm_sqrt_psi: float
    estimated_mass_kg: float
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class CryoValveBRepResult:
    """OCC B-Rep build result for a cryogenic globe valve."""

    shape: Any
    is_valid: bool
    n_solids: int
    volume_mm3: float
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]
    mass_kg: float
    analysis: CryoValveAnalysis


def analyze_cryo_valve(spec: CryoValveSpec) -> CryoValveAnalysis:
    """Pure-Python ASME B16.34 pressure wall, BS 6364 thermal-break, and Cv sizing."""
    dn = _to_mm(spec.nominal_bore, 'nominal_bore')
    r_body = _to_mm(spec.body_outer_radius, 'body_outer_radius')
    l_ftf = _to_mm(spec.face_to_face, 'face_to_face')
    d_flg = _to_mm(spec.flange_od, 'flange_od')
    t_flg = _to_mm(spec.flange_thickness, 'flange_thickness')
    d_bc = _to_mm(spec.bolt_circle, 'bolt_circle')
    d_bolt = _to_mm(spec.bolt_hole_diameter, 'bolt_hole_diameter')
    l_bon = _to_mm(spec.bonnet_length, 'bonnet_length')
    d_bon = _to_mm(spec.bonnet_od, 'bonnet_od')
    t_bon = _to_mm(spec.bonnet_wall, 'bonnet_wall')

    if dn <= 0.0 or r_body <= 0.5 * dn:
        raise ValueError('Require body_outer_radius > nominal_bore / 2 > 0')
    if l_ftf <= 2.0 * (t_flg + r_body * 0.5):
        raise ValueError('face_to_face too short for body + flanges')
    if d_bc + d_bolt >= d_flg or d_bc - d_bolt <= dn:
        raise ValueError('bolt_circle and bolt_hole_diameter must fit inside flange ring')
    if t_bon <= 0.0 or 2.0 * t_bon >= d_bon or l_bon <= 0.0:
        raise ValueError('Invalid bonnet geometry')
    if spec.fluid_temp_k >= spec.ambient_temp_k:
        raise ValueError('fluid_temp_k must be lower than ambient_temp_k for cryogenic service')

    # ASME B16.34 cylindrical shell wall thickness (with 1.5 mm corrosion/casting allowance)
    p = spec.design_pressure_mpa
    s = spec.allowable_stress_mpa
    t_min = (p * dn) / max(2.0 * s - 1.2 * p, 1e-6) + 1.5
    t_act = r_body - 0.5 * dn
    sf_wall = t_act / max(t_min, 1e-9)

    # 1D extended-bonnet conduction + natural convection fin model
    r_o = 0.5 * d_bon * 1e-3
    r_i = r_o - t_bon * 1e-3
    a_wall = math.pi * (r_o ** 2 - r_i ** 2)
    perim = 2.0 * math.pi * r_o
    l_m = l_bon * 1e-3
    m_fin = math.sqrt(spec.ambient_h_w_m2k * perim / max(spec.thermal_conductivity_w_mk * a_wall, 1e-12))
    delta_t = spec.ambient_temp_k - spec.fluid_temp_k
    # Tip temperature (insulated tip approximation at packing gland): T_tip = T_amb - dT / cosh(m*L)
    t_packing = spec.ambient_temp_k - delta_t / math.cosh(m_fin * l_m)
    q_leak = math.sqrt(spec.ambient_h_w_m2k * perim * spec.thermal_conductivity_w_mk * a_wall) * delta_t * math.tanh(m_fin * l_m)

    # Globe valve Cv correlation (approx 0.016 * DN_mm^2 for standard globe pattern)
    cv = 0.016 * (dn ** 2)

    # Approximate metallic volume for mass estimate
    v_body = (4.0 / 3.0) * math.pi * (r_body * 1e-3) ** 3 + math.pi * ((0.5 * dn + 6.0) * 1e-3) ** 2 * (l_ftf * 1e-3)
    v_flgs = 2.0 * math.pi * ((0.5 * d_flg * 1e-3) ** 2 - (0.5 * dn * 1e-3) ** 2) * (t_flg * 1e-3)
    v_bon = a_wall * l_m
    mass_kg = spec.density_kg_m3 * (v_body + v_flgs + v_bon)

    warnings: list[str] = []
    if t_packing < 273.15:
        warnings.append(f'Packing gland below freezing ({t_packing:.1f} K < 273.15 K); extend bonnet_length')
    if sf_wall < 1.5:
        warnings.append(f'Low body wall safety factor ({sf_wall:.2f} < 1.50)')

    return CryoValveAnalysis(
        nominal_bore_mm=dn,
        min_required_wall_mm=t_min,
        actual_body_wall_mm=t_act,
        wall_safety_factor=sf_wall,
        bonnet_heat_leak_w=q_leak,
        packing_gland_temp_k=t_packing,
        packing_above_freezing=(t_packing >= 273.15),
        valve_cv_gpm_sqrt_psi=cv,
        estimated_mass_kg=mass_kg,
        warnings=tuple(warnings),
    )


def build_cryo_valve_brep(spec: CryoValveSpec) -> CryoValveBRepResult:
    """Build a valid OCC B-Rep cryogenic globe valve with extended bonnet and flanges."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeSphere
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_ListOfShape

    analysis = analyze_cryo_valve(spec)
    dn = analysis.nominal_bore_mm
    r_bore = 0.5 * dn
    r_body = _to_mm(spec.body_outer_radius, 'body_outer_radius')
    l_ftf = _to_mm(spec.face_to_face, 'face_to_face')
    r_flg = 0.5 * _to_mm(spec.flange_od, 'flange_od')
    t_flg = _to_mm(spec.flange_thickness, 'flange_thickness')
    r_bc = 0.5 * _to_mm(spec.bolt_circle, 'bolt_circle')
    r_bolt = 0.5 * _to_mm(spec.bolt_hole_diameter, 'bolt_hole_diameter')
    l_bon = _to_mm(spec.bonnet_length, 'bonnet_length')
    r_bon_o = 0.5 * _to_mm(spec.bonnet_od, 'bonnet_od')
    t_bon = _to_mm(spec.bonnet_wall, 'bonnet_wall')
    r_bon_i = r_bon_o - t_bon
    r_gland = 0.5 * _to_mm(spec.gland_flange_od, 'gland_flange_od')
    t_gland = _to_mm(spec.gland_flange_thickness, 'gland_flange_thickness')

    # 1. Outer solid parts: central globe sphere, horizontal pipe barrel, 2 flanges, extended bonnet + gland flange
    globe = BRepPrimAPI_MakeSphere(gp_Pnt(0.0, 0.0, 0.0), r_body).Shape()
    r_nozzle = min(r_body * 0.78, r_bore + max(7.0, 0.35 * dn))
    ax_x_start = gp_Ax2(gp_Pnt(-0.5 * l_ftf, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    barrel = BRepPrimAPI_MakeCylinder(ax_x_start, r_nozzle, l_ftf).Shape()

    flg_in = BRepPrimAPI_MakeCylinder(ax_x_start, r_flg, t_flg).Shape()
    ax_x_out = gp_Ax2(gp_Pnt(0.5 * l_ftf - t_flg, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    flg_out = BRepPrimAPI_MakeCylinder(ax_x_out, r_flg, t_flg).Shape()

    ax_z0 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    bonnet_outer = BRepPrimAPI_MakeCylinder(ax_z0, r_bon_o, l_bon).Shape()
    ax_gland = gp_Ax2(gp_Pnt(0.0, 0.0, l_bon - t_gland), gp_Dir(0.0, 0.0, 1.0))
    gland_flg = BRepPrimAPI_MakeCylinder(ax_gland, r_gland, t_gland).Shape()

    fuse = BRepAlgoAPI_Fuse()
    args = TopTools_ListOfShape()
    args.Append(globe)
    tools = TopTools_ListOfShape()
    for part_shape in (barrel, flg_in, flg_out, bonnet_outer, gland_flg):
        tools.Append(part_shape)
    fuse.SetArguments(args)
    fuse.SetTools(tools)
    fuse.Build()
    outer_solid = fuse.Shape()

    # 2. Cut internal flow bore, internal bonnet bore, and flange bolt holes
    ax_bore_x = gp_Ax2(gp_Pnt(-0.5 * l_ftf - 2.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0))
    flow_bore = BRepPrimAPI_MakeCylinder(ax_bore_x, r_bore, l_ftf + 4.0).Shape()
    bonnet_bore = BRepPrimAPI_MakeCylinder(ax_z0, r_bon_i, l_bon + 2.0).Shape()

    cut_tools = TopTools_ListOfShape()
    cut_tools.Append(flow_bore)
    cut_tools.Append(bonnet_bore)
    for k in range(spec.n_bolts):
        ang = 2.0 * math.pi * k / spec.n_bolts + math.pi / spec.n_bolts
        by = r_bc * math.cos(ang)
        bz = r_bc * math.sin(ang)
        ax_b_in = gp_Ax2(gp_Pnt(-0.5 * l_ftf - 2.0, by, bz), gp_Dir(1.0, 0.0, 0.0))
        ax_b_out = gp_Ax2(gp_Pnt(0.5 * l_ftf - t_flg - 2.0, by, bz), gp_Dir(1.0, 0.0, 0.0))
        cut_tools.Append(BRepPrimAPI_MakeCylinder(ax_b_in, r_bolt, t_flg + 4.0).Shape())
        cut_tools.Append(BRepPrimAPI_MakeCylinder(ax_b_out, r_bolt, t_flg + 4.0).Shape())

    cut = BRepAlgoAPI_Cut()
    cut_args = TopTools_ListOfShape()
    cut_args.Append(outer_solid)
    cut.SetArguments(cut_args)
    cut.SetTools(cut_tools)
    cut.Build()
    shape = cut.Shape()

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vprops = GProp_GProps()
    brepgprop.VolumeProperties(shape, vprops)
    vol_mm3 = float(vprops.Mass())

    sprops = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sprops)
    area_mm2 = float(sprops.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    mass_kg = vol_mm3 * 1e-9 * spec.density_kg_m3
    return CryoValveBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        mass_kg=mass_kg,
        analysis=analysis,
    )


def export_cryo_valve_step(result: CryoValveBRepResult, out_path: str | Path) -> Path:
    """Export a cryogenic globe valve B-Rep to AP214 STEP."""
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
