"""Hero Assembly v5: OCC eVTOL / Quadcopter Propulsion Pod & Folding-Arm Package.

Pure-Python aeromechanical sizing (zero OCC/PyQt6/OpenGL at import):
- Momentum-theory rotor disk loading & hover power P = T^(3/2)/(FM*sqrt(2*rho*A)).
- Motor + ESC electrical power & steady-state thermal margin.
- Filament-wound carbon-tube boom root bending stress, SF & tip deflection.
- Folding-hinge clevis pin double-shear stress & safety factor.
- Battery hover endurance (min), structured 7-part BOM & Markdown dossier.

Lazy OCC B-Rep builder (`build_evtol_propulsion_pod_occ`):
- Parametric 5-solid compound: cylindrical motor housing, tapered nacelle cowl,
  hollow carbon-tube boom, folding-hinge clevis lug, and rotor hub, validated
  with `BRepCheck_Analyzer` with exact volumes, bounding box & STEP export.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

GRAVITY_M_S2: float = 9.80665


def _length_mm(val: Any, name: str) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(val).__name__}")
    try:
        out = float(val.to(mm).magnitude)
    except Exception as exc:
        raise TypeError(f"{name} must have length dimensionality: {exc}") from exc
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0 mm, got {out!r}")
    return out


def _positive(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out <= 0.0:
        raise ValueError(f"{name} must be finite and > 0, got {val!r}")
    return out


@dataclass(frozen=True)
class EvtolPodSpec:
    """Parametric eVTOL / heavy-lift quadcopter propulsion pod specification."""

    rotor_diameter: Quantity = 760.0 * mm
    boom_length: Quantity = 420.0 * mm
    boom_od: Quantity = 34.0 * mm
    boom_wall: Quantity = 2.5 * mm
    motor_od: Quantity = 88.0 * mm
    motor_height: Quantity = 36.0 * mm
    nacelle_base_od: Quantity = 96.0 * mm
    nacelle_tip_od: Quantity = 64.0 * mm
    nacelle_height: Quantity = 42.0 * mm
    hub_od: Quantity = 46.0 * mm
    hub_height: Quantity = 18.0 * mm
    hinge_width: Quantity = 48.0 * mm
    hinge_length: Quantity = 52.0 * mm
    hinge_height: Quantity = 44.0 * mm
    hinge_pin_diameter: Quantity = 10.0 * mm
    num_rotors: int = 4
    vehicle_mtow_kg: float = 16.0
    max_thrust_to_weight: float = 2.2
    figure_of_merit: float = 0.72
    air_density_kg_m3: float = 1.225
    motor_efficiency: float = 0.88
    esc_efficiency: float = 0.96
    motor_thermal_r_c_w: float = 0.35
    ambient_temp_c: float = 25.0
    motor_max_temp_c: float = 130.0
    boom_youngs_gpa: float = 135.0
    boom_strength_mpa: float = 650.0
    pin_shear_allow_mpa: float = 420.0
    battery_energy_wh: float = 1100.0
    battery_usable_frac: float = 0.85
    avionics_power_w: float = 35.0


@dataclass(frozen=True)
class EvtolPodBomItem:
    """Single line item in the 7-part eVTOL propulsion pod BOM."""

    item_no: int
    part_number: str
    description: str
    material: str
    qty: int
    unit_mass_kg: float
    extended_mass_kg: float
    unit_cost_usd: float
    extended_cost_usd: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class EvtolPodSizingResult:
    """Aeromechanical, structural, thermal, endurance & 7-part BOM summary."""

    num_rotors: int
    hover_thrust_per_pod_n: float
    peak_thrust_per_pod_n: float
    rotor_disk_area_m2: float
    disk_loading_n_m2: float
    hover_shaft_power_w: float
    hover_electrical_power_w: float
    peak_electrical_power_w: float
    motor_waste_heat_w: float
    motor_equilibrium_temp_c: float
    motor_thermal_margin_c: float
    boom_root_bending_stress_mpa: float
    boom_bending_sf: float
    boom_tip_deflection_mm: float
    hinge_pin_shear_stress_mpa: float
    hinge_pin_sf: float
    battery_hover_endurance_min: float
    analytical_occ_volumes_mm3: dict[str, float]
    pod_total_mass_kg: float
    pod_bom_cost_usd: float
    passes_design: bool
    bom: tuple[EvtolPodBomItem, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["analytical_occ_volumes_mm3"] = dict(self.analytical_occ_volumes_mm3)
        data["bom"] = [b.to_dict() for b in self.bom]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### eVTOL Propulsion Pod Engineering Dossier ({self.num_rotors}-Rotor)",
            "",
            f"- **Hover / Peak Thrust per Pod:** {self.hover_thrust_per_pod_n:.1f} N / {self.peak_thrust_per_pod_n:.1f} N (Disk Loading {self.disk_loading_n_m2:.1f} N/m^2)",
            f"- **Hover Power (Shaft / Elec):** {self.hover_shaft_power_w:.1f} W / {self.hover_electrical_power_w:.1f} W (Peak Elec {self.peak_electrical_power_w:.1f} W)",
            f"- **Motor Temp / Margin:** {self.motor_equilibrium_temp_c:.1f} C (Margin {self.motor_thermal_margin_c:.1f} C)",
            f"- **Carbon Boom Root Stress / Deflection:** {self.boom_root_bending_stress_mpa:.1f} MPa (SF {self.boom_bending_sf:.2f}x) | Tip {self.boom_tip_deflection_mm:.2f} mm",
            f"- **Folding Hinge Pin Double-Shear:** {self.hinge_pin_shear_stress_mpa:.1f} MPa (SF {self.hinge_pin_sf:.2f}x)",
            f"- **Battery Hover Endurance:** {self.battery_hover_endurance_min:.1f} min",
            f"- **Pod Mass / BOM Cost:** {self.pod_total_mass_kg:.3f} kg / ${self.pod_bom_cost_usd:.2f}",
            "",
            "| # | Part Number | Description | Material | Qty | Ext Mass (kg) | Ext Cost ($) |",
            "|---:|---|---|---|---:|---:|---:|",
        ]
        for b in self.bom:
            lines.append(
                f"| {b.item_no} | {b.part_number} | {b.description} | {b.material} | "
                f"{b.qty} | {b.extended_mass_kg:.3f} | {b.extended_cost_usd:.2f} |"
            )
        return "\n".join(lines)


def _validate_pod(spec: EvtolPodSpec) -> dict[str, float]:
    keys = (
        ("rotor_d", spec.rotor_diameter, "rotor_diameter"),
        ("boom_l", spec.boom_length, "boom_length"),
        ("boom_od", spec.boom_od, "boom_od"),
        ("boom_wall", spec.boom_wall, "boom_wall"),
        ("mot_od", spec.motor_od, "motor_od"),
        ("mot_h", spec.motor_height, "motor_height"),
        ("nac_b", spec.nacelle_base_od, "nacelle_base_od"),
        ("nac_t", spec.nacelle_tip_od, "nacelle_tip_od"),
        ("nac_h", spec.nacelle_height, "nacelle_height"),
        ("hub_od", spec.hub_od, "hub_od"),
        ("hub_h", spec.hub_height, "hub_height"),
        ("h_w", spec.hinge_width, "hinge_width"),
        ("h_l", spec.hinge_length, "hinge_length"),
        ("h_h", spec.hinge_height, "hinge_height"),
        ("pin_d", spec.hinge_pin_diameter, "hinge_pin_diameter"),
    )
    d = {k: _length_mm(v, label) for k, v, label in keys}
    if d["boom_od"] <= 2.0 * d["boom_wall"]:
        raise ValueError("boom_od must exceed 2 * boom_wall")
    if isinstance(spec.num_rotors, bool) or not isinstance(spec.num_rotors, int) or spec.num_rotors < 1:
        raise ValueError(f"num_rotors must be an int >= 1, got {spec.num_rotors!r}")
    for val, name in (
        (spec.figure_of_merit, "figure_of_merit"),
        (spec.motor_efficiency, "motor_efficiency"),
        (spec.esc_efficiency, "esc_efficiency"),
        (spec.battery_usable_frac, "battery_usable_frac"),
    ):
        v = _positive(val, name)
        if v > 1.0:
            raise ValueError(f"{name} must be <= 1.0, got {v!r}")
    d["boom_id"] = d["boom_od"] - 2.0 * d["boom_wall"]
    d["mtow"] = _positive(spec.vehicle_mtow_kg, "vehicle_mtow_kg")
    d["twr"] = _positive(spec.max_thrust_to_weight, "max_thrust_to_weight")
    d["fm"] = float(spec.figure_of_merit)
    d["rho"] = _positive(spec.air_density_kg_m3, "air_density_kg_m3")
    d["eta_m"] = float(spec.motor_efficiency)
    d["eta_e"] = float(spec.esc_efficiency)
    d["r_th"] = _positive(spec.motor_thermal_r_c_w, "motor_thermal_r_c_w")
    d["e_gpa"] = _positive(spec.boom_youngs_gpa, "boom_youngs_gpa")
    d["s_boom"] = _positive(spec.boom_strength_mpa, "boom_strength_mpa")
    d["tau_pin"] = _positive(spec.pin_shear_allow_mpa, "pin_shear_allow_mpa")
    d["batt_wh"] = _positive(spec.battery_energy_wh, "battery_energy_wh")
    d["u_frac"] = float(spec.battery_usable_frac)
    d["p_av"] = max(0.0, float(spec.avionics_power_w))
    return d


def analyze_evtol_pod(spec: EvtolPodSpec) -> EvtolPodSizingResult:
    """Run momentum-theory hover sizing, structural/thermal checks, endurance & 7-part BOM."""
    d = _validate_pod(spec)
    n_rot = spec.num_rotors

    t_hover = (d["mtow"] * GRAVITY_M_S2) / n_rot
    t_peak = t_hover * d["twr"]
    disk_a = 0.25 * math.pi * ((d["rotor_d"] * 1e-3) ** 2)
    disk_load = t_hover / disk_a

    p_hover_shaft = (t_hover ** 1.5) / (d["fm"] * math.sqrt(2.0 * d["rho"] * disk_a))
    p_hover_elec = p_hover_shaft / (d["eta_m"] * d["eta_e"])
    p_peak_shaft = (t_peak ** 1.5) / (d["fm"] * math.sqrt(2.0 * d["rho"] * disk_a))
    p_peak_elec = p_peak_shaft / (d["eta_m"] * d["eta_e"])

    q_motor = p_hover_elec * d["eta_e"] * (1.0 - d["eta_m"])
    t_motor = float(spec.ambient_temp_c) + q_motor * d["r_th"]
    t_margin = float(spec.motor_max_temp_c) - t_motor

    # Carbon-tube boom cantilever bending under peak thrust
    i_boom = (math.pi / 64.0) * (d["boom_od"] ** 4 - d["boom_id"] ** 4)
    m_root = t_peak * d["boom_l"]
    sigma_boom = (m_root * 0.5 * d["boom_od"]) / i_boom
    boom_sf = d["s_boom"] / sigma_boom
    tip_defl = (t_peak * (d["boom_l"] ** 3)) / (3.0 * (d["e_gpa"] * 1000.0) * i_boom)

    # Folding-hinge clevis pin double-shear reaction
    f_pin = t_peak * (1.0 + d["boom_l"] / (0.5 * d["h_l"]))
    a_pin_dbl = 2.0 * 0.25 * math.pi * (d["pin_d"] ** 2)
    tau_pin = f_pin / a_pin_dbl
    pin_sf = d["tau_pin"] / tau_pin

    total_hover_w = n_rot * p_hover_elec + d["p_av"]
    endurance_min = 60.0 * (d["batt_wh"] * d["u_frac"]) / total_hover_w

    # Analytical OCC solid volumes (mm^3)
    v_hinge = d["h_l"] * d["h_w"] * d["h_h"]
    v_boom = 0.25 * math.pi * (d["boom_od"] ** 2 - d["boom_id"] ** 2) * d["boom_l"]
    r_nb, r_nt = 0.5 * d["nac_b"], 0.5 * d["nac_t"]
    v_nacelle = (math.pi * d["nac_h"] / 3.0) * (r_nb * r_nb + r_nb * r_nt + r_nt * r_nt)
    v_motor = 0.25 * math.pi * (d["mot_od"] ** 2) * d["mot_h"]
    v_hub = 0.25 * math.pi * (d["hub_od"] ** 2) * d["hub_h"]
    occ_vols = {
        "folding_hinge_clevis": v_hinge,
        "carbon_tube_boom": v_boom,
        "tapered_nacelle_cowl": v_nacelle,
        "motor_housing": v_motor,
        "rotor_hub": v_hub,
    }

    bom_rows = (
        (1, "KF-EV-100", "Brushless Outrunner Motor & Housing", "Al 7075-T6 / Cu", 1, 0.48, 285.0),
        (2, "KF-EV-200", "Aerodynamic Tapered Nacelle Cowl", "CFRP / PA12", 1, 0.085, 62.0),
        (3, "KF-EV-300", "Filament-Wound Carbon-Tube Boom", "CFRP T700", 1, (v_boom * 1e-9) * 1550.0, 74.0),
        (4, "KF-EV-400", "CNC Folding-Hinge Clevis Lug & Ti Pin", "Al 7075-T6 / Ti-6Al-4V", 1, (v_hinge * 1e-9) * 2810.0 * 0.55, 96.0),
        (5, "KF-EV-500", "Quick-Release Rotor Hub Assembly", "Al 7075-T6", 1, (v_hub * 1e-9) * 2810.0, 58.0),
        (6, "KF-EV-600", "High-Efficiency Carbon Propeller Pair", "CFRP", 1, 0.145, 135.0),
        (7, "KF-EV-700", "FOC Electronic Speed Controller & Harness", "PCB / Cu", 1, 0.115, 118.0),
    )
    bom = tuple(
        EvtolPodBomItem(idx, pn, desc, mat, qty, um, um * qty, uc, uc * qty)
        for idx, pn, desc, mat, qty, um, uc in bom_rows
    )
    passes = bool(t_margin >= 15.0 and boom_sf >= 2.0 and pin_sf >= 2.0 and endurance_min >= 15.0)

    return EvtolPodSizingResult(
        num_rotors=n_rot,
        hover_thrust_per_pod_n=t_hover,
        peak_thrust_per_pod_n=t_peak,
        rotor_disk_area_m2=disk_a,
        disk_loading_n_m2=disk_load,
        hover_shaft_power_w=p_hover_shaft,
        hover_electrical_power_w=p_hover_elec,
        peak_electrical_power_w=p_peak_elec,
        motor_waste_heat_w=q_motor,
        motor_equilibrium_temp_c=t_motor,
        motor_thermal_margin_c=t_margin,
        boom_root_bending_stress_mpa=sigma_boom,
        boom_bending_sf=boom_sf,
        boom_tip_deflection_mm=tip_defl,
        hinge_pin_shear_stress_mpa=tau_pin,
        hinge_pin_sf=pin_sf,
        battery_hover_endurance_min=endurance_min,
        analytical_occ_volumes_mm3=occ_vols,
        pod_total_mass_kg=sum(b.extended_mass_kg for b in bom),
        pod_bom_cost_usd=sum(b.extended_cost_usd for b in bom),
        passes_design=passes,
        bom=bom,
    )


@dataclass(frozen=True)
class OCCEvtolPodResult:
    """Result of lazy OCC B-Rep eVTOL propulsion pod compound construction."""

    shape: Any
    valid: bool
    solid_count: int
    part_volumes_mm3: dict[str, float]
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    sizing: EvtolPodSizingResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_count": self.solid_count,
            "part_volumes_mm3": dict(self.part_volumes_mm3),
            "total_volume_mm3": self.total_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "sizing": self.sizing.to_dict(),
        }


def build_evtol_propulsion_pod_occ(
    spec: EvtolPodSpec,
    *,
    step_out: str | Path | None = None,
) -> OCCEvtolPodResult:
    """Build 5-solid parametric OCC compound for the eVTOL propulsion pod."""
    sizing = analyze_evtol_pod(spec)
    d = _validate_pod(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import (
        BRepPrimAPI_MakeBox,
        BRepPrimAPI_MakeCone,
        BRepPrimAPI_MakeCylinder,
        BRepPrimAPI_MakeRevol,
    )
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    # 1. Folding hinge clevis block & 2. Hollow carbon-tube boom revolved around +X
    hinge = BRepPrimAPI_MakeBox(gp_Pnt(-d["h_l"], -0.5 * d["h_w"], -0.5 * d["h_h"]), d["h_l"], d["h_w"], d["h_h"]).Shape()
    r_bi, r_bo = 0.5 * d["boom_id"], 0.5 * d["boom_od"]
    poly_tube = BRepBuilderAPI_MakePolygon(
        gp_Pnt(0.0, 0.0, r_bi), gp_Pnt(d["boom_l"], 0.0, r_bi),
        gp_Pnt(d["boom_l"], 0.0, r_bo), gp_Pnt(0.0, 0.0, r_bo), True,
    )
    boom = BRepPrimAPI_MakeRevol(
        BRepBuilderAPI_MakeFace(poly_tube.Wire()).Face(),
        gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(1.0, 0.0, 0.0)),
    ).Shape()

    # 3. Tapered nacelle cowl, 4. Motor housing, 5. Rotor hub stacked on Z at x = boom_l
    z_dir, z_mot_bot = gp_Dir(0.0, 0.0, 1.0), -0.5 * d["mot_h"]
    nacelle = BRepPrimAPI_MakeCone(
        gp_Ax2(gp_Pnt(d["boom_l"], 0.0, z_mot_bot - d["nac_h"]), z_dir),
        0.5 * d["nac_t"], 0.5 * d["nac_b"], d["nac_h"],
    ).Shape()
    motor = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(d["boom_l"], 0.0, z_mot_bot), z_dir), 0.5 * d["mot_od"], d["mot_h"]).Shape()
    hub = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(d["boom_l"], 0.0, 0.5 * d["mot_h"]), z_dir), 0.5 * d["hub_od"], d["hub_h"]).Shape()

    parts = {
        "folding_hinge_clevis": hinge,
        "carbon_tube_boom": boom,
        "tapered_nacelle_cowl": nacelle,
        "motor_housing": motor,
        "rotor_hub": hub,
    }
    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    part_vols: dict[str, float] = {}
    all_valid = True
    for name, solid in parts.items():
        if not BRepCheck_Analyzer(solid).IsValid():
            all_valid = False
        props = GProp_GProps()
        brepgprop.VolumeProperties(solid, props)
        part_vols[name] = float(props.Mass())
        builder.Add(compound, solid)

    all_valid = all_valid and bool(BRepCheck_Analyzer(compound).IsValid())
    box = Bnd_Box()
    brepbndlib.Add(compound, box)
    bbox = tuple(float(v) for v in box.Get())

    written_step: str | None = None
    if step_out is not None:
        out_path = Path(step_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(compound, STEPControl_AsIs)
        status = writer.Write(str(out_path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f"STEP export failed with status {status}")
        written_step = str(out_path)

    return OCCEvtolPodResult(
        shape=compound,
        valid=all_valid,
        solid_count=len(parts),
        part_volumes_mm3=part_vols,
        total_volume_mm3=float(sum(part_vols.values())),
        bbox_mm=bbox,
        sizing=sizing,
        step_path=written_step,
    )
