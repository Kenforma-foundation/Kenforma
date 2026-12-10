"""OCC B-Rep harmonic-drive flexspline cup & rigid circular spline builder (Sprint 84 Track 1).

Builds a valid 2-solid OCC B-Rep strain-wave (harmonic) gearset:
1. Thin-walled flexspline cup with external gear teeth, cylindrical shell,
   rear diaphragm, and central output hub boss with shaft bore.
2. Rigid circular spline ring with internal gear teeth and mounting bolt holes.

Includes pure-Python shell bending stress, torsional shear, stiffness, and
wave-generator deflection sizing. Zero OCC/PyQt6/OpenGL imports at module load.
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
    raise TypeError(f'{name} must be a length Quantity (e.g. 10 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class HarmonicFlexsplineSpec:
    """Parametric specification for a harmonic-drive flexspline & circular spline."""

    module: Quantity = 0.6 * mm
    z_flex: int = 80
    z_circular: int = 82
    cup_length: Quantity = 42.0 * mm
    tooth_face_width: Quantity = 14.0 * mm
    cup_wall_thickness: Quantity = 1.2 * mm
    diaphragm_thickness: Quantity = 1.8 * mm
    boss_od: Quantity = 28.0 * mm
    boss_bore: Quantity = 12.0 * mm
    boss_length: Quantity = 8.0 * mm
    circular_spline_od: Quantity = 74.0 * mm
    circular_spline_width: Quantity = 16.0 * mm
    n_mounting_bolts: int = 6
    mounting_bolt_diameter: Quantity = 4.5 * mm
    output_torque_nm: float = 80.0
    input_rpm: float = 2000.0
    youngs_modulus_gpa: float = 205.0
    yield_strength_mpa: float = 950.0
    density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class HarmonicFlexsplineAnalysis:
    """Kinematic, shell-bending, torsional shear, and stiffness metrics."""

    reduction_ratio: float
    flex_pitch_diameter_mm: float
    circular_pitch_diameter_mm: float
    radial_deflection_w0_mm: float
    output_rpm: float
    cup_bending_stress_mpa: float
    cup_torsional_shear_mpa: float
    von_mises_stress_mpa: float
    yield_safety_factor: float
    torsional_stiffness_nm_rad: float
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class HarmonicFlexsplineBRepResult:
    """OCC B-Rep 2-solid compound result for harmonic-drive gearset."""

    shape: Any
    flexspline_shape: Any
    circular_spline_shape: Any
    is_valid: bool
    n_solids: int
    flex_volume_mm3: float
    circular_volume_mm3: float
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    total_mass_kg: float
    analysis: HarmonicFlexsplineAnalysis


def analyze_harmonic_flexspline(spec: HarmonicFlexsplineSpec) -> HarmonicFlexsplineAnalysis:
    """Pure-Python strain-wave kinematics, cup bending stress & torsional stiffness."""
    m = _to_mm(spec.module, 'module')
    l_cup = _to_mm(spec.cup_length, 'cup_length')
    b_tooth = _to_mm(spec.tooth_face_width, 'tooth_face_width')
    t_wall = _to_mm(spec.cup_wall_thickness, 'cup_wall_thickness')
    t_diaph = _to_mm(spec.diaphragm_thickness, 'diaphragm_thickness')
    d_boss = _to_mm(spec.boss_od, 'boss_od')
    d_bore = _to_mm(spec.boss_bore, 'boss_bore')
    d_circ_od = _to_mm(spec.circular_spline_od, 'circular_spline_od')
    d_bolt = _to_mm(spec.mounting_bolt_diameter, 'mounting_bolt_diameter')

    if m <= 0.0 or spec.z_flex < 20 or spec.z_circular <= spec.z_flex:
        raise ValueError('Require module > 0 and z_circular > z_flex >= 20')
    if (spec.z_circular - spec.z_flex) % 2 != 0:
        raise ValueError('z_circular - z_flex must be an even integer for 2-lobe wave generator')
    if t_wall <= 0.0 or t_diaph <= 0.0 or b_tooth <= 0.0 or l_cup <= b_tooth + t_diaph:
        raise ValueError('Invalid cup_length / tooth_face_width / wall dimensions')
    if d_bore <= 0.0 or d_bore >= d_boss:
        raise ValueError('Require 0 < boss_bore < boss_od')

    d_flex = m * spec.z_flex
    d_circ = m * spec.z_circular
    if d_circ_od <= d_circ + 2.0 * d_bolt + 4.0:
        raise ValueError('circular_spline_od too small for internal teeth and mounting bolts')

    dz = spec.z_circular - spec.z_flex
    ratio = spec.z_flex / float(dz)
    w0 = 0.5 * (d_circ - d_flex)
    output_rpm = spec.input_rpm / ratio

    # Thin cylindrical shell bending stress under 2-lobe elliptical radial deflection w0
    r_f_m = 0.5 * d_flex * 1e-3
    t_m = t_wall * 1e-3
    w0_m = w0 * 1e-3
    e_pa = spec.youngs_modulus_gpa * 1e9
    sigma_b_mpa = (1.5 * e_pa * t_m * w0_m / (r_f_m ** 2)) * 1e-6

    # Torsional shear stress in cylindrical cup wall
    tau_mpa = (spec.output_torque_nm / (2.0 * math.pi * (r_f_m ** 2) * t_m)) * 1e-6
    vm_mpa = math.sqrt(sigma_b_mpa ** 2 + 3.0 * tau_mpa ** 2)
    sf = spec.yield_strength_mpa / max(vm_mpa, 1e-9)

    # Torsional stiffness of cylindrical shell K_t = G * J / L_eff
    g_pa = e_pa / (2.0 * (1.0 + 0.30))
    j_m4 = 2.0 * math.pi * (r_f_m ** 3) * t_m
    l_eff_m = max((l_cup - b_tooth) * 1e-3, 5e-3)
    k_t = g_pa * j_m4 / l_eff_m

    warnings: list[str] = []
    if sf < 1.5:
        warnings.append(f'Low flexspline von Mises safety factor {sf:.2f} < 1.50')
    if l_cup / d_flex < 0.65:
        warnings.append(f'Short cup aspect ratio L/D = {l_cup / d_flex:.2f} < 0.65 increases bending stress')

    return HarmonicFlexsplineAnalysis(
        reduction_ratio=ratio,
        flex_pitch_diameter_mm=d_flex,
        circular_pitch_diameter_mm=d_circ,
        radial_deflection_w0_mm=w0,
        output_rpm=output_rpm,
        cup_bending_stress_mpa=sigma_b_mpa,
        cup_torsional_shear_mpa=tau_mpa,
        von_mises_stress_mpa=vm_mpa,
        yield_safety_factor=sf,
        torsional_stiffness_nm_rad=k_t,
        warnings=tuple(warnings),
    )


def _make_gear_ring_polygon(
    z_teeth: int,
    r_root: float,
    r_tip: float,
    z_plane: float,
) -> Any:
    """Build a closed trapezoidal gear-tooth wire at Z=z_plane."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.gp import gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    pitch_ang = 2.0 * math.pi / z_teeth
    for k in range(z_teeth):
        a0 = k * pitch_ang
        pts = [
            (r_root, a0 + 0.00 * pitch_ang),
            (r_root, a0 + 0.22 * pitch_ang),
            (r_tip, a0 + 0.35 * pitch_ang),
            (r_tip, a0 + 0.65 * pitch_ang),
            (r_root, a0 + 0.78 * pitch_ang),
        ]
        for r_val, ang in pts:
            poly.Add(gp_Pnt(r_val * math.cos(ang), r_val * math.sin(ang), z_plane))
    poly.Close()
    return poly.Wire()


def build_harmonic_flexspline_brep(spec: HarmonicFlexsplineSpec) -> HarmonicFlexsplineBRepResult:
    """Build valid 2-solid OCC B-Rep flexspline cup + rigid circular spline ring."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.TopTools import TopTools_ListOfShape

    analysis = analyze_harmonic_flexspline(spec)
    m = _to_mm(spec.module, 'module')
    l_cup = _to_mm(spec.cup_length, 'cup_length')
    b_tooth = _to_mm(spec.tooth_face_width, 'tooth_face_width')
    t_wall = _to_mm(spec.cup_wall_thickness, 'cup_wall_thickness')
    t_diaph = _to_mm(spec.diaphragm_thickness, 'diaphragm_thickness')
    r_boss_o = 0.5 * _to_mm(spec.boss_od, 'boss_od')
    r_boss_i = 0.5 * _to_mm(spec.boss_bore, 'boss_bore')
    l_boss = _to_mm(spec.boss_length, 'boss_length')
    r_circ_o = 0.5 * _to_mm(spec.circular_spline_od, 'circular_spline_od')
    w_circ = _to_mm(spec.circular_spline_width, 'circular_spline_width')
    r_bolt = 0.5 * _to_mm(spec.mounting_bolt_diameter, 'mounting_bolt_diameter')

    r_f_pitch = 0.5 * analysis.flex_pitch_diameter_mm
    r_f_root = r_f_pitch - 0.9 * m
    r_f_tip = r_f_pitch + 0.7 * m
    r_f_inner = r_f_root - t_wall

    # 1. Flexspline cup: external toothed rim + cylindrical wall + rear diaphragm + central output boss
    z_tooth_start = l_cup - b_tooth
    flex_wire = _make_gear_ring_polygon(spec.z_flex, r_f_root, r_f_tip, z_tooth_start)
    flex_face = BRepBuilderAPI_MakeFace(flex_wire, True).Face()
    tooth_solid = BRepPrimAPI_MakePrism(flex_face, gp_Vec(0.0, 0.0, b_tooth)).Shape()

    ax_z0 = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    cup_outer = BRepPrimAPI_MakeCylinder(ax_z0, r_f_root, l_cup).Shape()
    boss_outer = BRepPrimAPI_MakeCylinder(ax_z0, r_boss_o, l_boss).Shape()

    fuse_f = BRepAlgoAPI_Fuse()
    f_args = TopTools_ListOfShape()
    f_args.Append(cup_outer)
    f_tools = TopTools_ListOfShape()
    f_tools.Append(tooth_solid)
    f_tools.Append(boss_outer)
    fuse_f.SetArguments(f_args)
    fuse_f.SetTools(f_tools)
    fuse_f.Build()
    flex_blank = fuse_f.Shape()

    ax_cavity = gp_Ax2(gp_Pnt(0.0, 0.0, t_diaph), gp_Dir(0.0, 0.0, 1.0))
    cup_cavity = BRepPrimAPI_MakeCylinder(ax_cavity, r_f_inner, l_cup + 2.0).Shape()
    ax_bore = gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0))
    hub_bore = BRepPrimAPI_MakeCylinder(ax_bore, r_boss_i, l_boss + 3.0).Shape()

    cut_f = BRepAlgoAPI_Cut()
    cf_args = TopTools_ListOfShape()
    cf_args.Append(flex_blank)
    cf_tools = TopTools_ListOfShape()
    cf_tools.Append(cup_cavity)
    cf_tools.Append(hub_bore)
    cut_f.SetArguments(cf_args)
    cut_f.SetTools(cf_tools)
    cut_f.Build()
    flexspline = cut_f.Shape()

    # 2. Rigid circular spline ring positioned coaxially around the toothed rim
    z_circ_start = z_tooth_start - 0.5 * (w_circ - b_tooth)
    ax_circ = gp_Ax2(gp_Pnt(0.0, 0.0, z_circ_start), gp_Dir(0.0, 0.0, 1.0))
    circ_outer = BRepPrimAPI_MakeCylinder(ax_circ, r_circ_o, w_circ).Shape()

    r_c_pitch = 0.5 * analysis.circular_pitch_diameter_mm
    r_c_tip = r_c_pitch - 0.7 * m
    r_c_root = r_c_pitch + 0.9 * m
    circ_wire = _make_gear_ring_polygon(spec.z_circular, r_c_root, r_c_tip, z_circ_start - 1.0)
    circ_inner_face = BRepBuilderAPI_MakeFace(circ_wire, True).Face()
    circ_bore_cutter = BRepPrimAPI_MakePrism(circ_inner_face, gp_Vec(0.0, 0.0, w_circ + 2.0)).Shape()

    r_bc = 0.5 * (r_c_root + r_circ_o)
    cc_tools = TopTools_ListOfShape()
    cc_tools.Append(circ_bore_cutter)
    for k in range(spec.n_mounting_bolts):
        ang = 2.0 * math.pi * k / spec.n_mounting_bolts
        ax_b = gp_Ax2(
            gp_Pnt(r_bc * math.cos(ang), r_bc * math.sin(ang), z_circ_start - 1.0),
            gp_Dir(0.0, 0.0, 1.0),
        )
        cc_tools.Append(BRepPrimAPI_MakeCylinder(ax_b, r_bolt, w_circ + 2.0).Shape())

    cut_c = BRepAlgoAPI_Cut()
    cc_args = TopTools_ListOfShape()
    cc_args.Append(circ_outer)
    cut_c.SetArguments(cc_args)
    cut_c.SetTools(cc_tools)
    cut_c.Build()
    circular_spline = cut_c.Shape()

    # 3. Assemble 2-solid compound
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    builder.Add(comp, flexspline)
    builder.Add(comp, circular_spline)

    is_valid = (
        bool(BRepCheck_Analyzer(flexspline).IsValid())
        and bool(BRepCheck_Analyzer(circular_spline).IsValid())
        and bool(BRepCheck_Analyzer(comp).IsValid())
    )
    exp = TopExp_Explorer(comp, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp_f = GProp_GProps()
    brepgprop.VolumeProperties(flexspline, vp_f)
    v_flex = float(vp_f.Mass())

    vp_c = GProp_GProps()
    brepgprop.VolumeProperties(circular_spline, vp_c)
    v_circ = float(vp_c.Mass())

    box = Bnd_Box()
    brepbndlib.Add(comp, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    v_tot = v_flex + v_circ
    return HarmonicFlexsplineBRepResult(
        shape=comp,
        flexspline_shape=flexspline,
        circular_spline_shape=circular_spline,
        is_valid=is_valid,
        n_solids=n_solids,
        flex_volume_mm3=v_flex,
        circular_volume_mm3=v_circ,
        total_volume_mm3=v_tot,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        total_mass_kg=v_tot * 1e-9 * spec.density_kg_m3,
        analysis=analysis,
    )


def export_harmonic_flexspline_step(result: HarmonicFlexsplineBRepResult, out_path: str | Path) -> Path:
    """Export harmonic-drive 2-solid compound to AP214 STEP."""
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
