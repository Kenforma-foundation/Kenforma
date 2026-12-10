"""Hero Assembly v8: 6-Solid OCC Humanoid Robot Joint Actuator & Torque-Density Engine.

Builds a parametric, BRepCheck-valid 6-solid OCC compound assembly representing
a high-torque-density humanoid robot harmonic-drive joint actuator:
  1. Finned aluminum stator housing (annular shell + radial cooling fins)
  2. Hollow steel/magnet rotor hub
  3. Cross-roller output bearing raceway ring
  4. Thin-walled harmonic-drive flexspline cup
  5. Elliptical wave-generator cam plug
  6. Encoder output flange with 6x mounting bolt holes

Also computes analytical electromagnetic/harmonic torque-density metrics and
exports the full 6-solid assembly to STEP AP214/AP242.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class RobotActuatorSpec:
    """Parametric geometry & electromechanical spec for Hero Assembly v8."""

    stator_od_mm: float = 96.0
    stator_id_mm: float = 78.0
    housing_length_mm: float = 44.0
    n_cooling_fins: int = 12
    fin_height_mm: float = 5.0
    fin_thickness_mm: float = 3.0
    rotor_od_mm: float = 72.0
    rotor_id_mm: float = 54.0
    rotor_length_mm: float = 32.0
    bearing_od_mm: float = 84.0
    bearing_id_mm: float = 64.0
    bearing_width_mm: float = 12.0
    flexspline_od_mm: float = 60.0
    flexspline_wall_mm: float = 1.6
    flexspline_length_mm: float = 26.0
    wave_gen_major_mm: float = 56.0
    wave_gen_minor_mm: float = 52.0
    wave_gen_width_mm: float = 12.0
    output_flange_od_mm: float = 76.0
    output_flange_thickness_mm: float = 8.0
    output_bolt_circle_mm: float = 60.0
    output_bolt_hole_dia_mm: float = 5.5
    reduction_ratio: float = 80.0
    motor_continuous_torque_nm: float = 1.45
    motor_peak_torque_nm: float = 3.60
    motor_rated_rpm: float = 3200.0
    gear_efficiency: float = 0.84

    def __post_init__(self) -> None:
        if self.stator_od_mm <= self.stator_id_mm or self.rotor_od_mm <= self.rotor_id_mm:
            raise ValueError('Outer diameters must exceed inner diameters.')
        if self.n_cooling_fins < 4:
            raise ValueError('n_cooling_fins must be >= 4.')
        if self.reduction_ratio <= 1.0:
            raise ValueError('reduction_ratio must be > 1.0.')
        if not (0.1 < self.gear_efficiency <= 1.0):
            raise ValueError('gear_efficiency must be in (0.1, 1.0].')


@dataclass(frozen=True)
class RobotActuatorAnalysis:
    """Analytical torque-density, speed & power report for the robot joint actuator."""

    reduction_ratio: float
    output_continuous_torque_nm: float
    output_peak_torque_nm: float
    output_rated_rpm: float
    output_mechanical_power_w: float
    estimated_mass_kg: float
    continuous_torque_density_nm_kg: float
    peak_torque_density_nm_kg: float
    outer_envelope_dia_mm: float
    axial_length_mm: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RobotActuatorBRepResult:
    """OCC 6-solid compound build result for Hero Assembly v8."""

    shape: Any
    is_valid: bool
    n_solids: int
    solid_names: tuple[str, ...]
    volumes_mm3: dict[str, float]
    total_volume_mm3: float
    total_surface_area_mm2: float
    computed_mass_kg: float
    peak_torque_density_nm_kg: float
    analysis: RobotActuatorAnalysis

    def to_dict(self) -> dict[str, Any]:
        return {
            'is_valid': self.is_valid,
            'n_solids': self.n_solids,
            'solid_names': list(self.solid_names),
            'volumes_mm3': self.volumes_mm3,
            'total_volume_mm3': self.total_volume_mm3,
            'total_surface_area_mm2': self.total_surface_area_mm2,
            'computed_mass_kg': self.computed_mass_kg,
            'peak_torque_density_nm_kg': self.peak_torque_density_nm_kg,
            'analysis': self.analysis.to_dict(),
        }


def analyze_robot_actuator(spec: RobotActuatorSpec | None = None) -> RobotActuatorAnalysis:
    """Compute analytical output torque, speed, power & torque density."""
    s = spec or RobotActuatorSpec()
    t_cont = s.motor_continuous_torque_nm * s.reduction_ratio * s.gear_efficiency
    t_peak = s.motor_peak_torque_nm * s.reduction_ratio * s.gear_efficiency
    rpm_out = s.motor_rated_rpm / s.reduction_ratio
    omega_out = 2.0 * math.pi * rpm_out / 60.0
    power_w = t_cont * omega_out

    # Analytical volume estimates by sub-component (mm3 -> kg)
    v_stator = 0.25 * math.pi * (s.stator_od_mm ** 2 - s.stator_id_mm ** 2) * s.housing_length_mm
    v_fins = s.n_cooling_fins * s.fin_height_mm * s.fin_thickness_mm * s.housing_length_mm
    v_rotor = 0.25 * math.pi * (s.rotor_od_mm ** 2 - s.rotor_id_mm ** 2) * s.rotor_length_mm
    v_bearing = 0.25 * math.pi * (s.bearing_od_mm ** 2 - s.bearing_id_mm ** 2) * s.bearing_width_mm
    v_flex = 0.25 * math.pi * (s.flexspline_od_mm ** 2 - (s.flexspline_od_mm - 2.0 * s.flexspline_wall_mm) ** 2) * s.flexspline_length_mm
    v_wave = 0.25 * math.pi * s.wave_gen_major_mm * s.wave_gen_minor_mm * s.wave_gen_width_mm * 0.45
    v_flange = 0.25 * math.pi * (s.output_flange_od_mm ** 2 - 20.0 ** 2) * s.output_flange_thickness_mm

    # Aluminum housing/flange (2700 kg/m3), steel/copper internals (7850 kg/m3)
    m_al = (v_stator + v_fins + v_flange) * 1e-9 * 2700.0
    m_st = (v_rotor + v_bearing + v_flex + v_wave) * 1e-9 * 7850.0
    mass_kg = m_al + m_st

    return RobotActuatorAnalysis(
        reduction_ratio=s.reduction_ratio,
        output_continuous_torque_nm=round(t_cont, 3),
        output_peak_torque_nm=round(t_peak, 3),
        output_rated_rpm=round(rpm_out, 3),
        output_mechanical_power_w=round(power_w, 3),
        estimated_mass_kg=round(mass_kg, 4),
        continuous_torque_density_nm_kg=round(t_cont / max(mass_kg, 1e-6), 2),
        peak_torque_density_nm_kg=round(t_peak / max(mass_kg, 1e-6), 2),
        outer_envelope_dia_mm=round(s.stator_od_mm + 2.0 * s.fin_height_mm, 2),
        axial_length_mm=round(s.housing_length_mm + s.bearing_width_mm + s.output_flange_thickness_mm, 2),
    )


def _hollow_cyl(r_out: float, r_in: float, height: float, z0: float) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    outer = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, z0), gp_Dir(0.0, 0.0, 1.0)), r_out, height).Shape()
    inner = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, z0 - 1.0), gp_Dir(0.0, 0.0, 1.0)), r_in, height + 2.0).Shape()
    return BRepAlgoAPI_Cut(outer, inner).Shape()


def _measure_vol_area(shape: Any) -> tuple[float, float]:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    return float(vp.Mass()), float(sp.Mass())


def build_hero_robot_actuator_brep(spec: RobotActuatorSpec | None = None) -> RobotActuatorBRepResult:
    """Build the 6-solid Hero Assembly v8 OCC compound and validate topology."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBuilderAPI import (
        BRepBuilderAPI_MakeEdge,
        BRepBuilderAPI_MakeFace,
        BRepBuilderAPI_MakeWire,
        BRepBuilderAPI_Transform,
    )
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Elips, gp_Pnt, gp_Trsf, gp_Vec
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound

    s = spec or RobotActuatorSpec()
    analysis = analyze_robot_actuator(s)

    # 1. Finned stator housing (z: 0 .. housing_length_mm)
    stator = _hollow_cyl(0.5 * s.stator_od_mm, 0.5 * s.stator_id_mm, s.housing_length_mm, 0.0)
    r_fin_start = 0.5 * s.stator_od_mm - 1.5
    fin_box = BRepPrimAPI_MakeBox(
        gp_Pnt(r_fin_start, -0.5 * s.fin_thickness_mm, 2.0),
        s.fin_height_mm + 1.5,
        s.fin_thickness_mm,
        s.housing_length_mm - 4.0,
    ).Shape()
    for k in range(s.n_cooling_fins):
        ang = 2.0 * math.pi * k / s.n_cooling_fins
        tr = gp_Trsf()
        tr.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), ang)
        rot_fin = BRepBuilderAPI_Transform(fin_box, tr, True).Shape()
        stator = BRepAlgoAPI_Fuse(stator, rot_fin).Shape()

    # 2. Hollow rotor hub (z: 6 .. 6 + rotor_length_mm)
    rotor = _hollow_cyl(0.5 * s.rotor_od_mm, 0.5 * s.rotor_id_mm, s.rotor_length_mm, 6.0)

    # 3. Cross-roller bearing ring (z: housing_length_mm + 1 .. + bearing_width_mm)
    z_brg = s.housing_length_mm + 1.0
    bearing = _hollow_cyl(0.5 * s.bearing_od_mm, 0.5 * s.bearing_id_mm, s.bearing_width_mm, z_brg)

    # 4. Harmonic flexspline cup (z: 16 .. 16 + flexspline_length_mm)
    flex = _hollow_cyl(0.5 * s.flexspline_od_mm, 0.5 * s.flexspline_od_mm - s.flexspline_wall_mm, s.flexspline_length_mm, 16.0)

    # 5. Elliptical wave generator cam plug with hollow shaft bore
    z_wg = 24.0
    elips = gp_Elips(gp_Ax2(gp_Pnt(0.0, 0.0, z_wg), gp_Dir(0.0, 0.0, 1.0)), 0.5 * s.wave_gen_major_mm, 0.5 * s.wave_gen_minor_mm)
    wg_wire = BRepBuilderAPI_MakeWire(BRepBuilderAPI_MakeEdge(elips).Edge()).Wire()
    wg_face = BRepBuilderAPI_MakeFace(wg_wire).Face()
    wg_outer = BRepPrimAPI_MakePrism(wg_face, gp_Vec(0.0, 0.0, s.wave_gen_width_mm)).Shape()
    wg_bore = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, z_wg - 1.0), gp_Dir(0.0, 0.0, 1.0)), 14.0, s.wave_gen_width_mm + 2.0).Shape()
    wave_gen = BRepAlgoAPI_Cut(wg_outer, wg_bore).Shape()

    # 6. Encoder output flange with 6x mounting bolt holes
    z_flg = z_brg + s.bearing_width_mm + 1.0
    flange = _hollow_cyl(0.5 * s.output_flange_od_mm, 12.0, s.output_flange_thickness_mm, z_flg)
    for k in range(6):
        ang = 2.0 * math.pi * k / 6.0
        hx = 0.5 * s.output_bolt_circle_mm * math.cos(ang)
        hy = 0.5 * s.output_bolt_circle_mm * math.sin(ang)
        hole = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(hx, hy, z_flg - 1.0), gp_Dir(0.0, 0.0, 1.0)),
            0.5 * s.output_bolt_hole_dia_mm,
            s.output_flange_thickness_mm + 2.0,
        ).Shape()
        flange = BRepAlgoAPI_Cut(flange, hole).Shape()

    solids_map = (
        ('stator_housing', stator, 2700.0),
        ('rotor_hub', rotor, 7850.0),
        ('cross_roller_bearing', bearing, 7850.0),
        ('harmonic_flexspline', flex, 7850.0),
        ('wave_generator', wave_gen, 7850.0),
        ('encoder_output_flange', flange, 2700.0),
    )

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    vols: dict[str, float] = {}
    tot_vol = 0.0
    tot_area = 0.0
    mass_kg = 0.0
    all_valid = True

    for name, shp, rho in solids_map:
        builder.Add(compound, shp)
        v, a = _measure_vol_area(shp)
        vols[name] = round(v, 3)
        tot_vol += v
        tot_area += a
        mass_kg += v * 1e-9 * rho
        if not BRepCheck_Analyzer(shp).IsValid():
            all_valid = False

    n_solids = 0
    exp = TopExp_Explorer(compound, TopAbs_SOLID)
    while exp.More():
        n_solids += 1
        exp.Next()

    peak_td = analysis.output_peak_torque_nm / max(mass_kg, 1e-6)
    return RobotActuatorBRepResult(
        shape=compound,
        is_valid=(all_valid and bool(BRepCheck_Analyzer(compound).IsValid())),
        n_solids=n_solids,
        solid_names=tuple(name for name, _, _ in solids_map),
        volumes_mm3=vols,
        total_volume_mm3=round(tot_vol, 3),
        total_surface_area_mm2=round(tot_area, 3),
        computed_mass_kg=round(mass_kg, 4),
        peak_torque_density_nm_kg=round(peak_td, 2),
        analysis=analysis,
    )


def export_hero_robot_actuator_step(result: RobotActuatorBRepResult, out_path: str | Path) -> Path:
    """Export Hero Assembly v8 6-solid robot actuator compound to STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    path = Path(out_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(path))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'Hero Assembly v8 STEP export failed with status {status}.')
    return path
