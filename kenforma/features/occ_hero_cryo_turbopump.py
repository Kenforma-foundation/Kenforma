"""Hero Assembly v11: 7-solid OCC cryogenic LOX/RP-1 rocket turbopump.

Builds seven individually BRepCheck-validated OCC solids assembled into a
``TopoDS_Compound``:
  1. ``suction_bellmouth`` — Inconel-718 flared cryogenic suction inlet bellmouth
  2. ``inducer_impeller`` — Inconel-718 shrouded centrifugal impeller + inducer hub
  3. ``volute_casing`` — Inconel-718 annular pump discharge volute housing
  4. ``dual_seal_purge_housing`` — Ti-6Al-4V inter-propellant helium purge housing
  5. ``turbine_nozzle_ring`` — Inconel-718 stator nozzle shroud ring
  6. ``axial_impulse_turbine`` — Inconel-718 axial impulse turbine rotor disc
  7. ``central_drive_shaft`` — Steel-4340 hollow high-speed rotor drive shaft

Includes analytical cryogenic NPSH, suction specific speed, pump specific
speed, shaft power, OCC density-weighted mass/CoM, and STEP AP214 export.
All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DENSITY_IN718_KG_M3 = 8190.0
DENSITY_TI64_KG_M3 = 4430.0
DENSITY_STEEL4340_KG_M3 = 7850.0


@dataclass(frozen=True)
class CryoTurbopumpSpec:
    shaft_outer_radius_mm: float = 16.0
    shaft_inner_radius_mm: float = 8.0
    shaft_length_mm: float = 220.0
    impeller_outer_radius_mm: float = 68.0
    impeller_width_mm: float = 28.0
    impeller_z_mm: float = 34.0
    volute_outer_radius_mm: float = 92.0
    volute_inner_radius_mm: float = 72.0
    volute_width_mm: float = 38.0
    volute_z_mm: float = 29.0
    bellmouth_outer_radius_mm: float = 52.0
    bellmouth_inner_radius_mm: float = 34.0
    bellmouth_length_mm: float = 26.0
    purge_outer_radius_mm: float = 46.0
    purge_inner_radius_mm: float = 20.0
    purge_length_mm: float = 44.0
    purge_z_mm: float = 82.0
    nozzle_outer_radius_mm: float = 82.0
    nozzle_inner_radius_mm: float = 62.0
    nozzle_length_mm: float = 22.0
    nozzle_z_mm: float = 136.0
    turbine_outer_radius_mm: float = 74.0
    turbine_width_mm: float = 26.0
    turbine_z_mm: float = 164.0
    shaft_rpm: float = 28000.0
    mass_flow_kg_s: float = 42.0
    fluid_density_kg_m3: float = 1141.0  # LOX at 90 K
    discharge_pressure_mpa: float = 18.5
    inlet_pressure_mpa: float = 0.45
    vapor_pressure_mpa: float = 0.10
    pump_efficiency: float = 0.78


@dataclass(frozen=True)
class TurbopumpHydraulicReport:
    omega_rad_s: float
    volumetric_flow_m3_s: float
    head_rise_m: float
    npsh_available_m: float
    npsh_required_m: float
    cavitation_margin_ratio: float
    specific_speed_ns: float
    suction_specific_speed_nss: float
    shaft_power_kw: float
    tip_speed_m_s: float


@dataclass(frozen=True)
class TurbopumpSolidSummary:
    name: str
    material: str
    density_kg_m3: float
    volume_mm3: float
    mass_kg: float
    com_mm: tuple[float, float, float]
    brep_valid: bool


@dataclass(frozen=True)
class HeroCryoTurbopumpAssembly:
    spec: CryoTurbopumpSpec
    compound: Any
    solids: tuple[TurbopumpSolidSummary, ...]
    n_solids: int
    all_valid: bool
    total_volume_mm3: float
    total_mass_kg: float
    center_of_mass_mm: tuple[float, float, float]
    hydraulics: TurbopumpHydraulicReport


def compute_turbopump_hydraulics(spec: CryoTurbopumpSpec) -> TurbopumpHydraulicReport:
    """Compute cryogenic pump head, NPSH margin, specific speeds & shaft power."""
    if spec.shaft_rpm <= 0.0 or spec.mass_flow_kg_s <= 0.0:
        raise ValueError("shaft_rpm and mass_flow_kg_s must be positive")
    g = 9.80665
    omega = 2.0 * math.pi * spec.shaft_rpm / 60.0
    q_m3_s = spec.mass_flow_kg_s / spec.fluid_density_kg_m3
    dp_pa = (spec.discharge_pressure_mpa - spec.inlet_pressure_mpa) * 1e6
    head_m = dp_pa / (spec.fluid_density_kg_m3 * g)
    npsh_a = ((spec.inlet_pressure_mpa - spec.vapor_pressure_mpa) * 1e6) / (
        spec.fluid_density_kg_m3 * g
    )
    # Thoma cavitation estimate for an inducer-equipped cryo pump (N_ss_target ~ 4.5 rad-SI)
    npsh_r = ((omega * math.sqrt(q_m3_s)) / 4.5) ** (4.0 / 3.0) / g
    n_s = omega * math.sqrt(q_m3_s) / ((g * head_m) ** 0.75)
    n_ss = omega * math.sqrt(q_m3_s) / ((g * max(npsh_a, 1e-3)) ** 0.75)
    power_kw = (q_m3_s * dp_pa) / (spec.pump_efficiency * 1e3)
    tip_speed = omega * (spec.impeller_outer_radius_mm * 1e-3)
    return TurbopumpHydraulicReport(
        omega_rad_s=omega,
        volumetric_flow_m3_s=q_m3_s,
        head_rise_m=head_m,
        npsh_available_m=npsh_a,
        npsh_required_m=npsh_r,
        cavitation_margin_ratio=npsh_a / max(npsh_r, 1e-6),
        specific_speed_ns=n_s,
        suction_specific_speed_nss=n_ss,
        shaft_power_kw=power_kw,
        tip_speed_m_s=tip_speed,
    )


def _make_annulus(outer_r: float, inner_r: float, length: float, z_base: float) -> Any:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    outer = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, z_base), gp_Dir(0.0, 0.0, 1.0)),
        outer_r,
        length,
    ).Shape()
    inner = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, z_base - 1.0), gp_Dir(0.0, 0.0, 1.0)),
        inner_r,
        length + 2.0,
    ).Shape()
    return BRepAlgoAPI_Cut(outer, inner).Shape()


def _measure_solid(name: str, material: str, density: float, shape: Any) -> TurbopumpSolidSummary:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol_mm3 = float(props.Mass())
    com = props.CentreOfMass()
    return TurbopumpSolidSummary(
        name=name,
        material=material,
        density_kg_m3=density,
        volume_mm3=vol_mm3,
        mass_kg=vol_mm3 * 1e-9 * density,
        com_mm=(float(com.X()), float(com.Y()), float(com.Z())),
        brep_valid=valid,
    )


def build_hero_cryo_turbopump_assembly(
    spec: CryoTurbopumpSpec | None = None,
) -> HeroCryoTurbopumpAssembly:
    """Build the 7-solid OCC cryogenic rocket turbopump compound."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCone, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.TopoDS import TopoDS_Compound

    cfg = spec or CryoTurbopumpSpec()
    hyd = compute_turbopump_hydraulics(cfg)

    # 1. Flared suction bellmouth (cone annulus)
    bell_out = BRepPrimAPI_MakeCone(
        gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0)),
        cfg.bellmouth_outer_radius_mm,
        cfg.bellmouth_outer_radius_mm - 10.0,
        cfg.bellmouth_length_mm,
    ).Shape()
    bell_in = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0)),
        cfg.bellmouth_inner_radius_mm,
        cfg.bellmouth_length_mm + 2.0,
    ).Shape()
    bellmouth = BRepAlgoAPI_Cut(bell_out, bell_in).Shape()

    # 2. Inducer + shrouded centrifugal impeller
    imp_disc = _make_annulus(
        cfg.impeller_outer_radius_mm,
        cfg.shaft_outer_radius_mm + 1.0,
        cfg.impeller_width_mm,
        cfg.impeller_z_mm,
    )
    inducer_nose = _make_annulus(
        30.0,
        cfg.shaft_outer_radius_mm + 1.0,
        14.0,
        cfg.impeller_z_mm - 12.0,
    )
    impeller = BRepAlgoAPI_Fuse(imp_disc, inducer_nose).Shape()

    # 3. Discharge volute casing
    volute = _make_annulus(
        cfg.volute_outer_radius_mm,
        cfg.volute_inner_radius_mm,
        cfg.volute_width_mm,
        cfg.volute_z_mm,
    )

    # 4. Dual-seal helium purge housing
    purge = _make_annulus(
        cfg.purge_outer_radius_mm,
        cfg.purge_inner_radius_mm,
        cfg.purge_length_mm,
        cfg.purge_z_mm,
    )

    # 5. Axial turbine stator nozzle ring
    nozzle = _make_annulus(
        cfg.nozzle_outer_radius_mm,
        cfg.nozzle_inner_radius_mm,
        cfg.nozzle_length_mm,
        cfg.nozzle_z_mm,
    )

    # 6. Axial impulse turbine rotor disc
    turbine = _make_annulus(
        cfg.turbine_outer_radius_mm,
        cfg.shaft_outer_radius_mm + 1.0,
        cfg.turbine_width_mm,
        cfg.turbine_z_mm,
    )

    # 7. Central hollow high-speed rotor shaft
    shaft = _make_annulus(
        cfg.shaft_outer_radius_mm,
        cfg.shaft_inner_radius_mm,
        cfg.shaft_length_mm,
        0.0,
    )

    parts = (
        ("suction_bellmouth", "Inconel-718", DENSITY_IN718_KG_M3, bellmouth),
        ("inducer_impeller", "Inconel-718", DENSITY_IN718_KG_M3, impeller),
        ("volute_casing", "Inconel-718", DENSITY_IN718_KG_M3, volute),
        ("dual_seal_purge_housing", "Ti-6Al-4V", DENSITY_TI64_KG_M3, purge),
        ("turbine_nozzle_ring", "Inconel-718", DENSITY_IN718_KG_M3, nozzle),
        ("axial_impulse_turbine", "Inconel-718", DENSITY_IN718_KG_M3, turbine),
        ("central_drive_shaft", "Steel-4340", DENSITY_STEEL4340_KG_M3, shaft),
    )

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)

    summaries: list[TurbopumpSolidSummary] = []
    for name, mat, rho, shp in parts:
        builder.Add(compound, shp)
        summaries.append(_measure_solid(name, mat, rho, shp))

    total_vol = sum(s.volume_mm3 for s in summaries)
    total_mass = sum(s.mass_kg for s in summaries)
    cx = sum(s.mass_kg * s.com_mm[0] for s in summaries) / max(total_mass, 1e-9)
    cy = sum(s.mass_kg * s.com_mm[1] for s in summaries) / max(total_mass, 1e-9)
    cz = sum(s.mass_kg * s.com_mm[2] for s in summaries) / max(total_mass, 1e-9)

    return HeroCryoTurbopumpAssembly(
        spec=cfg,
        compound=compound,
        solids=tuple(summaries),
        n_solids=len(summaries),
        all_valid=all(s.brep_valid for s in summaries),
        total_volume_mm3=total_vol,
        total_mass_kg=total_mass,
        center_of_mass_mm=(cx, cy, cz),
        hydraulics=hyd,
    )


def export_hero_cryo_turbopump_step(
    assembly: HeroCryoTurbopumpAssembly,
    output_path: Path | str,
) -> Path:
    """Write the 7-solid cryogenic turbopump compound to STEP AP214."""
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
