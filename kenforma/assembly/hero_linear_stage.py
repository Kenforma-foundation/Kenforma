"""Hero Assembly v4: OCC Electric Actuator / Ball-Screw Linear Stage Package.

Pure-Python mechatronic sizing (zero OCC/PyQt6/OpenGL at module import):
- Payload + carriage acceleration, friction, gravity, and external thrust balance.
- Ball-screw lead torque, motor RPM, peak mechanical power.
- Euler column buckling and critical whirling speed safety margins.
- Dual linear-rail 4-block L10 bearing life (km and hours).
- Structured 6-part BOM with mass/cost rollup and Markdown engineering dossier.

Lazy OCC B-Rep builder (`build_linear_stage_occ`):
- Parametric compound of base extrusion, twin guide rails, central ball-screw
  shaft, sliding carriage block, and fixed/floating end-support bearing blocks.
- Validates with `BRepCheck_Analyzer` and reports exact volumes and bounding box.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

GRAVITY_M_S2: float = 9.80665

# (Euler buckling C_end, whirling eigenvalue lambda_1)
END_FIXITY_FACTORS: dict[str, tuple[float, float]] = {
    "simple_simple": (1.0, math.pi ** 2),
    "fixed_simple": (2.0, 15.42),
    "fixed_fixed": (4.0, 22.37),
}


def _length_mm(val: Quantity, name: str) -> float:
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


def _non_negative(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {val!r}")
    return out


@dataclass(frozen=True)
class LinearStageSpec:
    """Parametric mechatronic specification for a ball-screw linear stage."""

    stroke: Quantity
    screw_diameter: Quantity
    screw_lead: Quantity
    carriage_length: Quantity
    base_width: Quantity
    base_thickness: Quantity
    rail_width: Quantity = 15.0 * mm
    rail_height: Quantity = 15.0 * mm
    end_block_length: Quantity = 30.0 * mm
    carriage_height: Quantity = 24.0 * mm
    payload_mass_kg: float = 25.0
    carriage_mass_kg: float = 2.5
    max_velocity_m_s: float = 0.25
    max_accel_m_s2: float = 2.0
    external_thrust_n: float = 0.0
    incline_deg: float = 0.0
    rail_friction_coeff: float = 0.005
    screw_efficiency: float = 0.90
    preload_torque_nm: float = 0.05
    rail_dynamic_capacity_n: float = 12_000.0
    end_fixity: str = "fixed_simple"
    screw_youngs_gpa: float = 205.0
    screw_density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class LinearStageBomItem:
    """Single line item in the 6-part linear-stage BOM."""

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
class LinearStageSizingResult:
    """Mechatronic sizing, margins, and 6-part BOM for a ball-screw linear stage."""

    stroke_mm: float
    unsupported_length_mm: float
    base_length_mm: float
    screw_diameter_mm: float
    screw_root_diameter_mm: float
    screw_lead_mm: float
    accel_force_n: float
    friction_force_n: float
    gravity_force_n: float
    total_axial_thrust_n: float
    drive_torque_nm: float
    motor_rpm: float
    peak_power_w: float
    euler_buckling_load_n: float
    buckling_safety_factor: float
    critical_whirl_rpm: float
    whirl_speed_margin: float
    rail_l10_km: float
    rail_l10_hours: float
    total_assembly_mass_kg: float
    total_bom_cost_usd: float
    end_fixity: str
    warnings: tuple[str, ...]
    bom: tuple[LinearStageBomItem, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["warnings"] = list(self.warnings)
        data["bom"] = [item.to_dict() for item in self.bom]
        return data

    def to_markdown(self) -> str:
        lines = [
            f"### Ball-Screw Linear Stage Engineering Dossier ({self.stroke_mm:.0f} mm Stroke)",
            "",
            f"- **Envelope:** Base {self.base_length_mm:.1f} mm | Unsupported Span {self.unsupported_length_mm:.1f} mm",
            f"- **Screw:** OD {self.screw_diameter_mm:.1f} mm (Root {self.screw_root_diameter_mm:.2f} mm), Lead {self.screw_lead_mm:.1f} mm ({self.end_fixity})",
            f"- **Peak Axial Thrust:** {self.total_axial_thrust_n:.2f} N (Accel {self.accel_force_n:.2f} N, Friction {self.friction_force_n:.2f} N, Gravity {self.gravity_force_n:.2f} N)",
            f"- **Drive:** Torque {self.drive_torque_nm:.4f} N-m | Speed {self.motor_rpm:.1f} RPM | Peak Power {self.peak_power_w:.2f} W",
            f"- **Buckling Margin:** {self.buckling_safety_factor:.2f}x (P_cr = {self.euler_buckling_load_n:.1f} N)",
            f"- **Critical Whirling Margin:** {self.whirl_speed_margin:.2f}x (N_cr = {self.critical_whirl_rpm:.1f} RPM)",
            f"- **Dual Linear-Rail L10 Life:** {self.rail_l10_km:.1f} km ({self.rail_l10_hours:.0f} h)",
            f"- **Assembly Mass / BOM Cost:** {self.total_assembly_mass_kg:.2f} kg / ${self.total_bom_cost_usd:.2f}",
            "",
            "| # | Part Number | Description | Material | Qty | Ext Mass (kg) | Ext Cost ($) |",
            "|---:|---|---|---|---:|---:|---:|",
        ]
        for b in self.bom:
            lines.append(
                f"| {b.item_no} | {b.part_number} | {b.description} | {b.material} | "
                f"{b.qty} | {b.extended_mass_kg:.3f} | {b.extended_cost_usd:.2f} |"
            )
        if self.warnings:
            lines.append("")
            lines.append("**Warnings:** " + "; ".join(self.warnings))
        return "\n".join(lines)


def _validate_dims(spec: LinearStageSpec) -> dict[str, float]:
    keys = (
        ("stroke_mm", spec.stroke, "stroke"),
        ("screw_d_mm", spec.screw_diameter, "screw_diameter"),
        ("screw_lead_mm", spec.screw_lead, "screw_lead"),
        ("car_len_mm", spec.carriage_length, "carriage_length"),
        ("base_w_mm", spec.base_width, "base_width"),
        ("base_h_mm", spec.base_thickness, "base_thickness"),
        ("rail_w_mm", spec.rail_width, "rail_width"),
        ("rail_h_mm", spec.rail_height, "rail_height"),
        ("end_l_mm", spec.end_block_length, "end_block_length"),
        ("car_h_mm", spec.carriage_height, "carriage_height"),
    )
    d = {k: _length_mm(v, label) for k, v, label in keys}
    if d["base_w_mm"] <= 2.0 * d["rail_w_mm"] + d["screw_d_mm"]:
        raise ValueError("base_width must exceed 2*rail_width + screw_diameter to clear twin rails and screw")
    d["unsup_len_mm"] = d["stroke_mm"] + d["car_len_mm"]
    d["base_len_mm"] = d["unsup_len_mm"] + 2.0 * d["end_l_mm"]
    return d


def analyze_linear_stage(spec: LinearStageSpec) -> LinearStageSizingResult:
    """Run pure-Python mechatronic sizing and generate a 6-part BOM."""
    d = _validate_dims(spec)
    if spec.end_fixity not in END_FIXITY_FACTORS:
        raise ValueError(
            f"end_fixity must be one of {sorted(END_FIXITY_FACTORS)}, got {spec.end_fixity!r}"
        )
    payload_kg = _non_negative(spec.payload_mass_kg, "payload_mass_kg")
    carriage_kg = _positive(spec.carriage_mass_kg, "carriage_mass_kg")
    v_max = _positive(spec.max_velocity_m_s, "max_velocity_m_s")
    a_max = _non_negative(spec.max_accel_m_s2, "max_accel_m_s2")
    f_ext = _non_negative(spec.external_thrust_n, "external_thrust_n")
    mu = _non_negative(spec.rail_friction_coeff, "rail_friction_coeff")
    eta = _positive(spec.screw_efficiency, "screw_efficiency")
    if eta > 1.0:
        raise ValueError(f"screw_efficiency must be <= 1.0, got {eta!r}")
    t_pre = _non_negative(spec.preload_torque_nm, "preload_torque_nm")
    c_dyn = _positive(spec.rail_dynamic_capacity_n, "rail_dynamic_capacity_n")
    e_pa = _positive(spec.screw_youngs_gpa, "screw_youngs_gpa") * 1e9
    rho_steel = _positive(spec.screw_density_kg_m3, "screw_density_kg_m3")

    m_total = payload_kg + carriage_kg
    theta_rad = math.radians(float(spec.incline_deg))
    f_accel = m_total * a_max
    f_fric = mu * m_total * GRAVITY_M_S2 * abs(math.cos(theta_rad))
    f_grav = m_total * GRAVITY_M_S2 * abs(math.sin(theta_rad))
    f_total = f_accel + f_fric + f_grav + f_ext

    lead_m = d["screw_lead_mm"] * 1e-3
    drive_torque_nm = (f_total * lead_m) / (2.0 * math.pi * eta) + t_pre
    motor_rpm = (v_max / lead_m) * 60.0
    peak_power_w = drive_torque_nm * (motor_rpm * 2.0 * math.pi / 60.0)

    c_end, lam_whirl = END_FIXITY_FACTORS[spec.end_fixity]
    d_root_mm = 0.85 * d["screw_d_mm"]
    d_root_m = d_root_mm * 1e-3
    i_root = math.pi * (d_root_m ** 4) / 64.0
    a_root = math.pi * (d_root_m ** 2) / 4.0
    l_m = d["unsup_len_mm"] * 1e-3

    p_buck = c_end * (math.pi ** 2) * e_pa * i_root / (l_m ** 2)
    buck_sf = p_buck / max(f_total, 1e-9)
    n_cr = (60.0 * lam_whirl / (2.0 * math.pi * (l_m ** 2))) * math.sqrt(
        (e_pa * i_root) / (rho_steel * a_root)
    )
    whirl_sf = n_cr / max(motor_rpm, 1e-9)

    normal_load = max(m_total * GRAVITY_M_S2 * abs(math.cos(theta_rad)), 1.0)
    l10_km = 50.0 * ((c_dyn / (normal_load / 4.0)) ** 3)
    l10_hours = (l10_km * 1000.0) / (v_max * 3600.0)

    # 6-part BOM mass (kg) & cost (USD) estimates
    rho_al = 2700.0
    m_base = (d["base_len_mm"] * d["base_w_mm"] * d["base_h_mm"] * 1e-9) * rho_al
    m_rail = (d["unsup_len_mm"] * d["rail_w_mm"] * d["rail_h_mm"] * 1e-9) * rho_steel
    m_screw = (math.pi * ((d["screw_d_mm"] * 0.5) ** 2) * d["base_len_mm"] * 1e-9) * rho_steel
    m_car = (d["car_len_mm"] * (0.9 * d["base_w_mm"]) * d["car_h_mm"] * 1e-9) * rho_al
    end_h_mm = max(d["rail_h_mm"] + d["car_h_mm"], d["screw_d_mm"] + 16.0)
    m_end = (d["end_l_mm"] * d["base_w_mm"] * end_h_mm * 1e-9) * rho_al
    m_mount = 0.65

    bom_rows = (
        (1, "KF-LS-100", "Extruded Aluminum Base Plate", "Al 6061-T6", 1, m_base, 85.0 + 0.12 * d["base_len_mm"]),
        (2, "KF-LS-200", "Precision Linear Profile Guide Rail", "Hardened 52100 Steel", 2, m_rail, 65.0 + 0.10 * d["unsup_len_mm"]),
        (3, "KF-LS-300", "Rolled Ball-Screw Shaft & Nut", "Alloy Steel 4140", 1, m_screw, 120.0 + 0.18 * d["base_len_mm"]),
        (4, "KF-LS-400", "Machined Sliding Carriage Block", "Al 6061-T6", 1, m_car, 95.0),
        (5, "KF-LS-500", "End-Support Bearing Housing Block", "Al 6061-T6 / 52100", 2, m_end, 48.0),
        (6, "KF-LS-600", "NEMA/Servo Motor Mount & Zero-Backlash Coupler", "Al 6061-T6 / PU", 1, m_mount, 54.0),
    )
    bom = tuple(
        LinearStageBomItem(
            item_no=idx,
            part_number=pn,
            description=desc,
            material=mat,
            qty=qty,
            unit_mass_kg=u_mass,
            extended_mass_kg=u_mass * qty,
            unit_cost_usd=u_cost,
            extended_cost_usd=u_cost * qty,
        )
        for idx, pn, desc, mat, qty, u_mass, u_cost in bom_rows
    )

    warnings: list[str] = []
    if buck_sf < 2.0:
        warnings.append(f"Low Euler buckling safety factor ({buck_sf:.2f} < 2.0)")
    if whirl_sf < 1.25:
        warnings.append(f"Operating speed near critical whirling speed ({whirl_sf:.2f} < 1.25)")
    if l10_hours < 5000.0:
        warnings.append(f"Linear rail L10 life below 5000 h ({l10_hours:.0f} h)")

    return LinearStageSizingResult(
        stroke_mm=d["stroke_mm"],
        unsupported_length_mm=d["unsup_len_mm"],
        base_length_mm=d["base_len_mm"],
        screw_diameter_mm=d["screw_d_mm"],
        screw_root_diameter_mm=d_root_mm,
        screw_lead_mm=d["screw_lead_mm"],
        accel_force_n=f_accel,
        friction_force_n=f_fric,
        gravity_force_n=f_grav,
        total_axial_thrust_n=f_total,
        drive_torque_nm=drive_torque_nm,
        motor_rpm=motor_rpm,
        peak_power_w=peak_power_w,
        euler_buckling_load_n=p_buck,
        buckling_safety_factor=buck_sf,
        critical_whirl_rpm=n_cr,
        whirl_speed_margin=whirl_sf,
        rail_l10_km=l10_km,
        rail_l10_hours=l10_hours,
        total_assembly_mass_kg=sum(b.extended_mass_kg for b in bom),
        total_bom_cost_usd=sum(b.extended_cost_usd for b in bom),
        end_fixity=spec.end_fixity,
        warnings=tuple(warnings),
        bom=bom,
    )


@dataclass(frozen=True)
class LinearStageOccResult:
    """Result of lazy OCC B-Rep linear-stage compound construction."""

    shape: Any
    is_valid: bool
    solid_count: int
    total_volume_mm3: float
    part_volumes_mm3: dict[str, float]
    bbox_mm: tuple[float, float, float, float, float, float]
    carriage_x_range_mm: tuple[float, float]
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "solid_count": self.solid_count,
            "total_volume_mm3": self.total_volume_mm3,
            "part_volumes_mm3": dict(self.part_volumes_mm3),
            "bbox_mm": list(self.bbox_mm),
            "carriage_x_range_mm": list(self.carriage_x_range_mm),
            "step_path": self.step_path,
        }


def build_linear_stage_occ(
    spec: LinearStageSpec,
    *,
    carriage_position_frac: float = 0.5,
    step_out: str | Path | None = None,
) -> LinearStageOccResult:
    """Build parametric OCC B-Rep compound for the ball-screw linear stage."""
    frac = float(carriage_position_frac)
    if not math.isfinite(frac) or not (0.0 <= frac <= 1.0):
        raise ValueError(f"carriage_position_frac must be in [0, 1], got {carriage_position_frac!r}")
    d = _validate_dims(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    base_l, base_w, base_h = d["base_len_mm"], d["base_w_mm"], d["base_h_mm"]
    end_l, unsup_l = d["end_l_mm"], d["unsup_len_mm"]
    rail_w, rail_h = d["rail_w_mm"], d["rail_h_mm"]
    screw_r = 0.5 * d["screw_d_mm"]
    car_l, car_h, car_w = d["car_len_mm"], d["car_h_mm"], 0.9 * base_w
    y_rail = max(0.5 * base_w - 0.5 * rail_w - 4.0, 0.5 * base_w - 0.5 * rail_w if (0.5 * base_w - 0.5 * rail_w - 4.0) <= screw_r + 0.5 * rail_w else 0.0)
    end_h = max(rail_h + car_h, d["screw_d_mm"] + 16.0)
    z_screw = base_h + 0.5 * end_h
    x_car = end_l + frac * d["stroke_mm"]

    parts: dict[str, Any] = {
        "base_extrusion": BRepPrimAPI_MakeBox(gp_Pnt(0.0, -0.5 * base_w, 0.0), base_l, base_w, base_h).Shape(),
        "rail_left": BRepPrimAPI_MakeBox(gp_Pnt(end_l, -y_rail - 0.5 * rail_w, base_h), unsup_l, rail_w, rail_h).Shape(),
        "rail_right": BRepPrimAPI_MakeBox(gp_Pnt(end_l, y_rail - 0.5 * rail_w, base_h), unsup_l, rail_w, rail_h).Shape(),
        "ball_screw_shaft": BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, z_screw), gp_Dir(1.0, 0.0, 0.0)), screw_r, base_l).Shape(),
        "carriage_block": BRepPrimAPI_MakeBox(gp_Pnt(x_car, -0.5 * car_w, base_h + rail_h), car_l, car_w, car_h).Shape(),
        "fixed_end_block": BRepPrimAPI_MakeBox(gp_Pnt(0.0, -0.5 * base_w, base_h), end_l, base_w, end_h).Shape(),
        "floating_end_block": BRepPrimAPI_MakeBox(gp_Pnt(base_l - end_l, -0.5 * base_w, base_h), end_l, base_w, end_h).Shape(),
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

    return LinearStageOccResult(
        shape=compound,
        is_valid=all_valid,
        solid_count=len(parts),
        total_volume_mm3=float(sum(part_vols.values())),
        part_volumes_mm3=part_vols,
        bbox_mm=bbox,
        carriage_x_range_mm=(x_car, x_car + car_l),
        step_path=written_step,
    )
