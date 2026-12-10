"""Hero Assembly v10: 7-solid OCC articulated eVTOL tilt-rotor hub & swashplate.

Builds seven individually BRepCheck-validated OCC solids assembled into a
``TopoDS_Compound``:
  1. ``ti_hub_yoke`` — central Ti-6Al-4V 3-arm rotor hub yoke
  2. ``blade_grip_1`` — 0 deg radial Ti-6Al-4V blade grip clevis
  3. ``blade_grip_2`` — 120 deg radial Ti-6Al-4V blade grip clevis
  4. ``blade_grip_3`` — 240 deg radial Ti-6Al-4V blade grip clevis
  5. ``swashplate_stationary`` — lower stationary Al-7075 swashplate ring
  6. ``swashplate_rotating`` — upper rotating Al-7075 swashplate ring
  7. ``main_rotor_mast`` — central hollow 4340 steel drive mast

Includes analytical centrifugal blade-load / pitch-link sizing and STEP export.
All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DENSITY_TI64_KG_M3 = 4430.0
DENSITY_AL7075_KG_M3 = 2810.0
DENSITY_STEEL4340_KG_M3 = 7850.0


@dataclass(frozen=True)
class RotorHubSpec:
    mast_outer_radius_mm: float = 18.0
    mast_inner_radius_mm: float = 11.0
    mast_height_mm: float = 140.0
    hub_radius_mm: float = 42.0
    hub_height_mm: float = 34.0
    hub_z_base_mm: float = 88.0
    grip_inner_radius_mm: float = 48.0
    grip_length_mm: float = 46.0
    grip_width_mm: float = 28.0
    grip_height_mm: float = 24.0
    swash_outer_radius_mm: float = 54.0
    swash_inner_radius_mm: float = 24.0
    swash_thickness_mm: float = 12.0
    swash_stat_z_mm: float = 28.0
    swash_rot_z_mm: float = 44.0
    blade_mass_kg: float = 3.8
    blade_cg_radius_mm: float = 620.0
    rotor_rpm: float = 950.0
    grip_pin_diameter_mm: float = 14.0
    pitch_moment_nm: float = 28.0
    pitch_horn_arm_mm: float = 45.0


@dataclass(frozen=True)
class RotorHubLoadReport:
    omega_rad_s: float
    centrifugal_force_per_blade_n: float
    total_radial_centrifugal_n: float
    grip_pin_double_shear_mpa: float
    pitch_link_axial_load_n: float
    tip_mach_estimate: float


@dataclass(frozen=True)
class SolidMassSummary:
    name: str
    material: str
    density_kg_m3: float
    volume_mm3: float
    mass_kg: float
    com_mm: tuple[float, float, float]
    brep_valid: bool


@dataclass(frozen=True)
class HeroRotorHubAssembly:
    spec: RotorHubSpec
    compound: Any
    solids: tuple[SolidMassSummary, ...]
    n_solids: int
    all_valid: bool
    total_volume_mm3: float
    total_mass_kg: float
    center_of_mass_mm: tuple[float, float, float]
    loads: RotorHubLoadReport


def compute_rotor_hub_centrifugal_loads(spec: RotorHubSpec) -> RotorHubLoadReport:
    """Compute analytical centrifugal load, pin shear, and pitch-link force."""
    if spec.rotor_rpm <= 0.0 or spec.blade_mass_kg <= 0.0:
        raise ValueError("rotor_rpm and blade_mass_kg must be positive")
    omega = 2.0 * math.pi * spec.rotor_rpm / 60.0
    r_cg_m = spec.blade_cg_radius_mm * 1e-3
    f_cf = spec.blade_mass_kg * (omega ** 2) * r_cg_m
    total_cf = 3.0 * f_cf
    pin_area_mm2 = 0.25 * math.pi * (spec.grip_pin_diameter_mm ** 2)
    pin_shear_mpa = f_cf / (2.0 * pin_area_mm2)
    pitch_link_n = spec.pitch_moment_nm / (spec.pitch_horn_arm_mm * 1e-3)
    tip_speed_m_s = omega * (r_cg_m * 1.9)
    tip_mach = tip_speed_m_s / 340.3
    return RotorHubLoadReport(
        omega_rad_s=omega,
        centrifugal_force_per_blade_n=f_cf,
        total_radial_centrifugal_n=total_cf,
        grip_pin_double_shear_mpa=pin_shear_mpa,
        pitch_link_axial_load_n=pitch_link_n,
        tip_mach_estimate=tip_mach,
    )


def _make_annular_cylinder(
    outer_r: float,
    inner_r: float,
    height: float,
    z_base: float,
) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    ax_outer = gp_Ax2(gp_Pnt(0.0, 0.0, z_base), gp_Dir(0.0, 0.0, 1.0))
    outer = BRepPrimAPI_MakeCylinder(ax_outer, outer_r, height).Shape()
    ax_inner = gp_Ax2(gp_Pnt(0.0, 0.0, z_base - 1.0), gp_Dir(0.0, 0.0, 1.0))
    inner = BRepPrimAPI_MakeCylinder(ax_inner, inner_r, height + 2.0).Shape()
    return BRepAlgoAPI_Cut(outer, inner).Shape()


def _rotate_z(shape: Any, angle_deg: float) -> Any:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), math.radians(angle_deg))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _measure_solid(name: str, material: str, density_kg_m3: float, shape: Any) -> SolidMassSummary:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol_mm3 = float(props.Mass())
    com = props.CentreOfMass()
    mass_kg = vol_mm3 * 1e-9 * density_kg_m3
    return SolidMassSummary(
        name=name,
        material=material,
        density_kg_m3=density_kg_m3,
        volume_mm3=vol_mm3,
        mass_kg=mass_kg,
        com_mm=(float(com.X()), float(com.Y()), float(com.Z())),
        brep_valid=valid,
    )


def build_hero_rotor_hub_assembly(spec: RotorHubSpec | None = None) -> HeroRotorHubAssembly:
    """Build the 7-solid OCC eVTOL tilt-rotor hub & swashplate compound."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.TopoDS import TopoDS_Compound

    cfg = spec or RotorHubSpec()
    loads = compute_rotor_hub_centrifugal_loads(cfg)

    # 1. Central Ti-6Al-4V 3-arm hub yoke (fused into 1 valid solid)
    hub_core = _make_annular_cylinder(
        cfg.hub_radius_mm,
        cfg.mast_outer_radius_mm + 1.0,
        cfg.hub_height_mm,
        cfg.hub_z_base_mm,
    )
    yoke = hub_core
    arm_z = cfg.hub_z_base_mm + 5.0
    arm_h = cfg.hub_height_mm - 10.0
    for deg in (0.0, 120.0, 240.0):
        arm = BRepPrimAPI_MakeBox(
            gp_Pnt(cfg.hub_radius_mm - 8.0, -9.0, arm_z),
            gp_Pnt(cfg.hub_radius_mm + 4.0, 9.0, arm_z + arm_h),
        ).Shape()
        yoke = BRepAlgoAPI_Fuse(yoke, _rotate_z(arm, deg)).Shape()

    # 2-4. Three radial Ti-6Al-4V blade grips at 0/120/240 deg (with pitch pin bore)
    grip_z = cfg.hub_z_base_mm + 0.5 * (cfg.hub_height_mm - cfg.grip_height_mm)
    grip_base = BRepPrimAPI_MakeBox(
        gp_Pnt(cfg.grip_inner_radius_mm, -0.5 * cfg.grip_width_mm, grip_z),
        gp_Pnt(
            cfg.grip_inner_radius_mm + cfg.grip_length_mm,
            0.5 * cfg.grip_width_mm,
            grip_z + cfg.grip_height_mm,
        ),
    ).Shape()
    pin_ax = gp_Ax2(
        gp_Pnt(cfg.grip_inner_radius_mm + 0.35 * cfg.grip_length_mm, 0.0, grip_z - 1.0),
        gp_Dir(0.0, 0.0, 1.0),
    )
    pin_hole = BRepPrimAPI_MakeCylinder(
        pin_ax,
        0.5 * cfg.grip_pin_diameter_mm,
        cfg.grip_height_mm + 2.0,
    ).Shape()
    grip_proto = BRepAlgoAPI_Cut(grip_base, pin_hole).Shape()
    grip_1 = _rotate_z(grip_proto, 0.0)
    grip_2 = _rotate_z(grip_proto, 120.0)
    grip_3 = _rotate_z(grip_proto, 240.0)

    # 5-6. Stationary and rotating Al-7075 swashplate rings
    swash_stat = _make_annular_cylinder(
        cfg.swash_outer_radius_mm,
        cfg.swash_inner_radius_mm,
        cfg.swash_thickness_mm,
        cfg.swash_stat_z_mm,
    )
    swash_rot = _make_annular_cylinder(
        cfg.swash_outer_radius_mm - 2.0,
        cfg.swash_inner_radius_mm,
        cfg.swash_thickness_mm,
        cfg.swash_rot_z_mm,
    )

    # 7. Central hollow 4340 steel main rotor mast
    mast = _make_annular_cylinder(
        cfg.mast_outer_radius_mm,
        cfg.mast_inner_radius_mm,
        cfg.mast_height_mm,
        0.0,
    )

    parts = (
        ("ti_hub_yoke", "Ti-6Al-4V", DENSITY_TI64_KG_M3, yoke),
        ("blade_grip_1", "Ti-6Al-4V", DENSITY_TI64_KG_M3, grip_1),
        ("blade_grip_2", "Ti-6Al-4V", DENSITY_TI64_KG_M3, grip_2),
        ("blade_grip_3", "Ti-6Al-4V", DENSITY_TI64_KG_M3, grip_3),
        ("swashplate_stationary", "Al-7075-T6", DENSITY_AL7075_KG_M3, swash_stat),
        ("swashplate_rotating", "Al-7075-T6", DENSITY_AL7075_KG_M3, swash_rot),
        ("main_rotor_mast", "Steel-4340", DENSITY_STEEL4340_KG_M3, mast),
    )

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)

    summaries: list[SolidMassSummary] = []
    for name, mat, rho, shp in parts:
        builder.Add(compound, shp)
        summaries.append(_measure_solid(name, mat, rho, shp))

    total_vol = sum(s.volume_mm3 for s in summaries)
    total_mass = sum(s.mass_kg for s in summaries)
    if total_mass > 0.0:
        cx = sum(s.mass_kg * s.com_mm[0] for s in summaries) / total_mass
        cy = sum(s.mass_kg * s.com_mm[1] for s in summaries) / total_mass
        cz = sum(s.mass_kg * s.com_mm[2] for s in summaries) / total_mass
    else:
        cx, cy, cz = 0.0, 0.0, 0.0

    return HeroRotorHubAssembly(
        spec=cfg,
        compound=compound,
        solids=tuple(summaries),
        n_solids=len(summaries),
        all_valid=all(s.brep_valid for s in summaries),
        total_volume_mm3=total_vol,
        total_mass_kg=total_mass,
        center_of_mass_mm=(cx, cy, cz),
        loads=loads,
    )


def export_hero_rotor_hub_step(assembly: HeroRotorHubAssembly, output_path: Path | str) -> Path:
    """Write the 7-solid hero rotor hub compound to a STEP AP214 file."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(assembly.compound, STEPControl_AsIs)
    status = writer.Write(str(out))
    if status != IFSelect_RetDone:
        raise RuntimeError(f"STEP export failed with status {status}")
    return out
