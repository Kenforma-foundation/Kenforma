"""Hero Assembly v12: 7-solid OCC 6000m deep-subsea ROV magnetically-coupled thruster.

Builds seven individually BRepCheck-validated OCC solids assembled into a
``TopoDS_Compound``:
  1. ``kort_nozzle`` — flared Al-6061-T6 hydrodynamic shroud nozzle
  2. ``kaplan_propeller`` — 4-blade Ti-6Al-4V Kaplan propeller fused to hub
  3. ``ti_motor_canister`` — 6000m pressure-rated Ti-6Al-4V pressure canister
  4. ``outer_magnetic_rotor`` — outer steel/NdFeB magnetic coupling ring
  5. ``inner_magnetic_rotor`` — inner steel/NdFeB magnetic coupling ring
  6. ``stator_strut_ring`` — hydrodynamic Ti-6Al-4V stator support ring
  7. ``rov_mount_flange`` — top Al-6061-T6 ROV structural mount flange

Includes analytical 6000m hydrostatic implosion margin (Lamé thick-wall yield
& external-pressure elastic buckling), bollard thrust, OCC density-weighted
mass/CoM, and STEP AP214 export. All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DENSITY_TI64_KG_M3 = 4430.0
DENSITY_AL6061_KG_M3 = 2700.0
DENSITY_MAGNET_ROTOR_KG_M3 = 7500.0


@dataclass(frozen=True)
class ROVThrusterSpec:
    nozzle_outer_radius_mm: float = 82.0
    nozzle_inner_radius_mm: float = 72.0
    nozzle_length_mm: float = 90.0
    prop_hub_radius_mm: float = 20.0
    prop_tip_radius_mm: float = 68.0
    prop_hub_length_mm: float = 28.0
    prop_z_mm: float = 22.0
    canister_outer_radius_mm: float = 34.0
    canister_inner_radius_mm: float = 24.0
    canister_length_mm: float = 110.0
    canister_z_mm: float = 56.0
    outer_mag_r_out_mm: float = 44.0
    outer_mag_r_in_mm: float = 36.0
    outer_mag_len_mm: float = 32.0
    outer_mag_z_mm: float = 64.0
    inner_mag_r_out_mm: float = 22.0
    inner_mag_r_in_mm: float = 14.0
    inner_mag_len_mm: float = 32.0
    inner_mag_z_mm: float = 64.0
    stator_z_mm: float = 104.0
    operating_depth_m: float = 6000.0
    seawater_density_kg_m3: float = 1025.0
    canister_yield_mpa: float = 880.0  # Ti-6Al-4V Grade 5
    canister_e_mpa: float = 113800.0
    canister_nu: float = 0.34
    prop_rpm: float = 2200.0
    jet_velocity_m_s: float = 8.5


@dataclass(frozen=True)
class ROVThrusterPerformanceReport:
    hydrostatic_pressure_mpa: float
    lame_hoop_stress_mpa: float
    implosion_yield_sf: float
    buckling_pressure_mpa: float
    implosion_buckling_sf: float
    bollard_thrust_n: float
    hydraulic_power_w: float
    rated_for_depth: bool


@dataclass(frozen=True)
class ThrusterSolidSummary:
    name: str
    material: str
    density_kg_m3: float
    volume_mm3: float
    mass_kg: float
    com_mm: tuple[float, float, float]
    brep_valid: bool


@dataclass(frozen=True)
class HeroROVThrusterAssembly:
    spec: ROVThrusterSpec
    compound: Any
    solids: tuple[ThrusterSolidSummary, ...]
    n_solids: int
    all_valid: bool
    total_volume_mm3: float
    total_mass_kg: float
    center_of_mass_mm: tuple[float, float, float]
    performance: ROVThrusterPerformanceReport


def compute_rov_thruster_performance(spec: ROVThrusterSpec) -> ROVThrusterPerformanceReport:
    """Compute 6000m hydrostatic implosion SF (Lamé + buckling) & bollard thrust."""
    if spec.operating_depth_m <= 0.0 or spec.canister_outer_radius_mm <= spec.canister_inner_radius_mm:
        raise ValueError("Invalid depth or canister radii")
    g = 9.80665
    p_mpa = (spec.seawater_density_kg_m3 * g * spec.operating_depth_m) * 1e-6

    ro = spec.canister_outer_radius_mm
    ri = spec.canister_inner_radius_mm
    # Lamé maximum compressive hoop stress at inner wall under external pressure P
    sigma_hoop = (2.0 * p_mpa * ro * ro) / (ro * ro - ri * ri)
    sf_yield = spec.canister_yield_mpa / max(sigma_hoop, 1e-6)

    # Elastic external-pressure collapse (long-cylinder Sturm/Bresse)
    t_wall = ro - ri
    r_mean = 0.5 * (ro + ri)
    p_cr = (spec.canister_e_mpa / (4.0 * (1.0 - spec.canister_nu ** 2))) * ((t_wall / r_mean) ** 3)
    sf_buckle = p_cr / max(p_mpa, 1e-6)

    # Ducted Kort-nozzle bollard thrust: T ~ 1.25 * rho * A_disc * v_jet^2
    r_disc_m = spec.prop_tip_radius_mm * 1e-3
    a_disc = math.pi * r_disc_m * r_disc_m
    thrust_n = 1.25 * spec.seawater_density_kg_m3 * a_disc * (spec.jet_velocity_m_s ** 2)
    hyd_power_w = 0.5 * thrust_n * spec.jet_velocity_m_s

    return ROVThrusterPerformanceReport(
        hydrostatic_pressure_mpa=p_mpa,
        lame_hoop_stress_mpa=sigma_hoop,
        implosion_yield_sf=sf_yield,
        buckling_pressure_mpa=p_cr,
        implosion_buckling_sf=sf_buckle,
        bollard_thrust_n=thrust_n,
        hydraulic_power_w=hyd_power_w,
        rated_for_depth=(sf_yield >= 1.5 and sf_buckle >= 2.0),
    )


def _make_annulus(r_out: float, r_in: float, length: float, z_base: float) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    outer = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, z_base), gp_Dir(0.0, 0.0, 1.0)),
        r_out,
        length,
    ).Shape()
    inner = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, z_base - 1.0), gp_Dir(0.0, 0.0, 1.0)),
        r_in,
        length + 2.0,
    ).Shape()
    return BRepAlgoAPI_Cut(outer, inner).Shape()


def _rotate_z(shape: Any, angle_deg: float) -> Any:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)), math.radians(angle_deg))
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _measure_solid(name: str, material: str, density: float, shape: Any) -> ThrusterSolidSummary:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol_mm3 = float(props.Mass())
    com = props.CentreOfMass()
    return ThrusterSolidSummary(
        name=name,
        material=material,
        density_kg_m3=density,
        volume_mm3=vol_mm3,
        mass_kg=vol_mm3 * 1e-9 * density,
        com_mm=(float(com.X()), float(com.Y()), float(com.Z())),
        brep_valid=valid,
    )


def build_hero_rov_thruster_assembly(
    spec: ROVThrusterSpec | None = None,
) -> HeroROVThrusterAssembly:
    """Build the 7-solid OCC 6000m deep-subsea ROV ducted thruster compound."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.TopoDS import TopoDS_Compound

    cfg = spec or ROVThrusterSpec()
    perf = compute_rov_thruster_performance(cfg)

    # 1. Kort nozzle shroud
    nozzle = _make_annulus(
        cfg.nozzle_outer_radius_mm,
        cfg.nozzle_inner_radius_mm,
        cfg.nozzle_length_mm,
        0.0,
    )

    # 2. 4-blade Kaplan propeller fused into 1 valid solid
    prop = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, cfg.prop_z_mm), gp_Dir(0.0, 0.0, 1.0)),
        cfg.prop_hub_radius_mm,
        cfg.prop_hub_length_mm,
    ).Shape()
    for deg in (0.0, 90.0, 180.0, 270.0):
        blade = BRepPrimAPI_MakeBox(
            gp_Pnt(cfg.prop_hub_radius_mm - 4.0, -7.0, cfg.prop_z_mm + 8.0),
            gp_Pnt(cfg.prop_tip_radius_mm, 7.0, cfg.prop_z_mm + 16.0),
        ).Shape()
        prop = BRepAlgoAPI_Fuse(prop, _rotate_z(blade, deg)).Shape()

    # 3. 6000m Ti-6Al-4V motor pressure canister (closed end-cap shell)
    can_out = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, cfg.canister_z_mm), gp_Dir(0.0, 0.0, 1.0)),
        cfg.canister_outer_radius_mm,
        cfg.canister_length_mm,
    ).Shape()
    can_cav = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, cfg.canister_z_mm + 10.0), gp_Dir(0.0, 0.0, 1.0)),
        cfg.canister_inner_radius_mm,
        cfg.canister_length_mm - 20.0,
    ).Shape()
    canister = BRepAlgoAPI_Cut(can_out, can_cav).Shape()

    # 4-5. Outer & inner magnetic coupling rotor rings
    outer_mag = _make_annulus(
        cfg.outer_mag_r_out_mm,
        cfg.outer_mag_r_in_mm,
        cfg.outer_mag_len_mm,
        cfg.outer_mag_z_mm,
    )
    inner_mag = _make_annulus(
        cfg.inner_mag_r_out_mm,
        cfg.inner_mag_r_in_mm,
        cfg.inner_mag_len_mm,
        cfg.inner_mag_z_mm,
    )

    # 6. Stator strut support ring
    stator = _make_annulus(
        cfg.nozzle_inner_radius_mm - 2.0,
        cfg.canister_outer_radius_mm + 2.0,
        14.0,
        cfg.stator_z_mm,
    )

    # 7. Top ROV structural mount flange
    mount = BRepPrimAPI_MakeBox(
        gp_Pnt(-35.0, cfg.nozzle_outer_radius_mm + 2.0, 20.0),
        gp_Pnt(35.0, cfg.nozzle_outer_radius_mm + 22.0, 70.0),
    ).Shape()

    parts = (
        ("kort_nozzle", "Al-6061-T6", DENSITY_AL6061_KG_M3, nozzle),
        ("kaplan_propeller", "Ti-6Al-4V", DENSITY_TI64_KG_M3, prop),
        ("ti_motor_canister", "Ti-6Al-4V", DENSITY_TI64_KG_M3, canister),
        ("outer_magnetic_rotor", "NdFeB-Steel", DENSITY_MAGNET_ROTOR_KG_M3, outer_mag),
        ("inner_magnetic_rotor", "NdFeB-Steel", DENSITY_MAGNET_ROTOR_KG_M3, inner_mag),
        ("stator_strut_ring", "Ti-6Al-4V", DENSITY_TI64_KG_M3, stator),
        ("rov_mount_flange", "Al-6061-T6", DENSITY_AL6061_KG_M3, mount),
    )

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)

    summaries: list[ThrusterSolidSummary] = []
    for name, mat, rho, shp in parts:
        builder.Add(compound, shp)
        summaries.append(_measure_solid(name, mat, rho, shp))

    total_vol = sum(s.volume_mm3 for s in summaries)
    total_mass = sum(s.mass_kg for s in summaries)
    cx = sum(s.mass_kg * s.com_mm[0] for s in summaries) / max(total_mass, 1e-9)
    cy = sum(s.mass_kg * s.com_mm[1] for s in summaries) / max(total_mass, 1e-9)
    cz = sum(s.mass_kg * s.com_mm[2] for s in summaries) / max(total_mass, 1e-9)

    return HeroROVThrusterAssembly(
        spec=cfg,
        compound=compound,
        solids=tuple(summaries),
        n_solids=len(summaries),
        all_valid=all(s.brep_valid for s in summaries),
        total_volume_mm3=total_vol,
        total_mass_kg=total_mass,
        center_of_mass_mm=(cx, cy, cz),
        performance=perf,
    )


def export_hero_rov_thruster_step(
    assembly: HeroROVThrusterAssembly,
    output_path: Path | str,
) -> Path:
    """Write the 7-solid ROV thruster compound to STEP AP214."""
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
