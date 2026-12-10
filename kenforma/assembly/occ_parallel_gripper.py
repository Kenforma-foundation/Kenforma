"""OCC Robotic Gripper Parallel-Jaw Mechanism & Pinch-Force Builder.

Pure-Python sizing (zero OCC/PyQt6/OpenGL at import):
- Pneumatic or servo actuator pinch force per jaw.
- Friction-grasp payload holding capacity & safety factor under combined
  gravity + vertical + lateral acceleration.
- Jaw finger cantilever bending stress, safety factor & tip deflection.
- Aperture / stroke envelope and exact analytical solid volume & mass.

Lazy OCC B-Rep builder (`build_parallel_gripper_occ`):
- Parametric actuator body + twin stepped parallel jaw fingers positioned at
  configurable `opening_frac` in [0, 1], validated with `BRepCheck_Analyzer`.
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


def _non_negative(val: float, name: str) -> float:
    out = float(val)
    if not math.isfinite(out) or out < 0.0:
        raise ValueError(f"{name} must be finite and >= 0, got {val!r}")
    return out


@dataclass(frozen=True)
class ParallelGripperSpec:
    """Parametric parallel-jaw robotic gripper specification."""

    body_width: Quantity = 90.0 * mm
    body_depth: Quantity = 42.0 * mm
    body_height: Quantity = 48.0 * mm
    stroke_per_jaw: Quantity = 16.0 * mm
    min_aperture: Quantity = 10.0 * mm
    finger_length: Quantity = 65.0 * mm
    finger_thickness: Quantity = 12.0 * mm
    finger_width: Quantity = 22.0 * mm
    step_length: Quantity = 18.0 * mm
    step_extra_thickness: Quantity = 6.0 * mm
    actuator_mode: str = "pneumatic"
    pneumatic_bore: Quantity = 32.0 * mm
    supply_pressure_kpa: float = 600.0
    servo_force_n: float = 180.0
    mech_efficiency: float = 0.85
    payload_mass_kg: float = 2.0
    vertical_accel_m_s2: float = 5.0
    lateral_accel_m_s2: float = 4.0
    friction_coeff: float = 0.25
    finger_youngs_gpa: float = 70.0
    finger_yield_mpa: float = 275.0
    density_kg_m3: float = 2700.0


@dataclass(frozen=True)
class ParallelGripperResult:
    """Pinch-force, grasp safety, cantilever stress/deflection & envelope summary."""

    actuator_mode: str
    pinch_force_per_jaw_n: float
    payload_inertia_load_n: float
    friction_hold_capacity_n: float
    required_pinch_force_n: float
    grasp_safety_factor: float
    finger_bending_moment_n_mm: float
    finger_bending_stress_mpa: float
    finger_bending_sf: float
    finger_tip_deflection_mm: float
    min_aperture_mm: float
    max_aperture_mm: float
    total_stroke_mm: float
    analytical_body_volume_mm3: float
    analytical_finger_volume_mm3: float
    analytical_total_volume_mm3: float
    estimated_mass_kg: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_gripper(spec: ParallelGripperSpec) -> dict[str, float]:
    b_w = _length_mm(spec.body_width, "body_width")
    b_d = _length_mm(spec.body_depth, "body_depth")
    b_h = _length_mm(spec.body_height, "body_height")
    stroke = _length_mm(spec.stroke_per_jaw, "stroke_per_jaw")
    min_ap = _length_mm(spec.min_aperture, "min_aperture")
    f_len = _length_mm(spec.finger_length, "finger_length")
    f_thk = _length_mm(spec.finger_thickness, "finger_thickness")
    f_wid = _length_mm(spec.finger_width, "finger_width")
    s_len = _length_mm(spec.step_length, "step_length")
    s_ext = _length_mm(spec.step_extra_thickness, "step_extra_thickness")
    bore = _length_mm(spec.pneumatic_bore, "pneumatic_bore")

    if s_len >= f_len:
        raise ValueError("step_length must be strictly less than finger_length")
    if f_wid > b_d:
        raise ValueError("finger_width must not exceed body_depth")
    mode = spec.actuator_mode.strip().lower()
    if mode not in ("pneumatic", "servo"):
        raise ValueError(f"actuator_mode must be 'pneumatic' or 'servo', got {spec.actuator_mode!r}")

    eff = _positive(spec.mech_efficiency, "mech_efficiency")
    if eff > 1.0:
        raise ValueError(f"mech_efficiency must be <= 1.0, got {eff!r}")

    return {
        "b_w": b_w,
        "b_d": b_d,
        "b_h": b_h,
        "stroke": stroke,
        "min_ap": min_ap,
        "f_len": f_len,
        "f_thk": f_thk,
        "f_wid": f_wid,
        "s_len": s_len,
        "s_ext": s_ext,
        "bore": bore,
        "p_kpa": _positive(spec.supply_pressure_kpa, "supply_pressure_kpa"),
        "servo_n": _positive(spec.servo_force_n, "servo_force_n"),
        "eff": eff,
        "m_pay": _positive(spec.payload_mass_kg, "payload_mass_kg"),
        "a_z": _non_negative(spec.vertical_accel_m_s2, "vertical_accel_m_s2"),
        "a_x": _non_negative(spec.lateral_accel_m_s2, "lateral_accel_m_s2"),
        "mu": _positive(spec.friction_coeff, "friction_coeff"),
        "e_gpa": _positive(spec.finger_youngs_gpa, "finger_youngs_gpa"),
        "sy_mpa": _positive(spec.finger_yield_mpa, "finger_yield_mpa"),
        "rho": _positive(spec.density_kg_m3, "density_kg_m3"),
    }


def analyze_parallel_gripper(spec: ParallelGripperSpec) -> ParallelGripperResult:
    """Evaluate pinch force, friction grasp SF, finger bending/deflection & volumes."""
    d = _validate_gripper(spec)
    mode = spec.actuator_mode.strip().lower()

    if mode == "pneumatic":
        p_mpa = d["p_kpa"] * 1e-3
        area_mm2 = 0.25 * math.pi * (d["bore"] ** 2)
        f_pinch = d["eff"] * p_mpa * area_mm2
    else:
        f_pinch = d["eff"] * d["servo_n"]

    f_inertia = d["m_pay"] * math.hypot(GRAVITY_M_S2 + d["a_z"], d["a_x"])
    f_hold = 2.0 * d["mu"] * f_pinch
    req_pinch = f_inertia / (2.0 * d["mu"])
    grasp_sf = f_hold / f_inertia

    # Cantilever finger bending & tip deflection under f_pinch at tip
    moment_n_mm = f_pinch * d["f_len"]
    sec_mod_mm3 = (d["f_wid"] * (d["f_thk"] ** 2)) / 6.0
    inertia_mm4 = (d["f_wid"] * (d["f_thk"] ** 3)) / 12.0
    sigma_b_mpa = moment_n_mm / sec_mod_mm3
    bend_sf = d["sy_mpa"] / sigma_b_mpa
    e_mpa = d["e_gpa"] * 1000.0
    tip_defl_mm = (f_pinch * (d["f_len"] ** 3)) / (3.0 * e_mpa * inertia_mm4)

    max_ap = d["min_ap"] + 2.0 * d["stroke"]
    v_body = d["b_w"] * d["b_d"] * d["b_h"]
    v_finger = d["f_wid"] * (d["f_thk"] * d["f_len"] + d["s_ext"] * d["s_len"])
    v_total = v_body + 2.0 * v_finger
    mass_kg = (v_total * 1e-9) * d["rho"]
    passes = bool(grasp_sf >= 2.0 and bend_sf >= 2.0 and tip_defl_mm <= 0.5)

    return ParallelGripperResult(
        actuator_mode=mode,
        pinch_force_per_jaw_n=f_pinch,
        payload_inertia_load_n=f_inertia,
        friction_hold_capacity_n=f_hold,
        required_pinch_force_n=req_pinch,
        grasp_safety_factor=grasp_sf,
        finger_bending_moment_n_mm=moment_n_mm,
        finger_bending_stress_mpa=sigma_b_mpa,
        finger_bending_sf=bend_sf,
        finger_tip_deflection_mm=tip_defl_mm,
        min_aperture_mm=d["min_ap"],
        max_aperture_mm=max_ap,
        total_stroke_mm=2.0 * d["stroke"],
        analytical_body_volume_mm3=v_body,
        analytical_finger_volume_mm3=v_finger,
        analytical_total_volume_mm3=v_total,
        estimated_mass_kg=mass_kg,
        passes_design=passes,
    )


@dataclass(frozen=True)
class OCCParallelGripperResult:
    """Result of lazy OCC B-Rep parallel-jaw gripper compound construction."""

    shape: Any
    valid: bool
    solid_count: int
    opening_frac: float
    aperture_mm: float
    part_volumes_mm3: dict[str, float]
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    analysis: ParallelGripperResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_count": self.solid_count,
            "opening_frac": self.opening_frac,
            "aperture_mm": self.aperture_mm,
            "part_volumes_mm3": dict(self.part_volumes_mm3),
            "total_volume_mm3": self.total_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "analysis": self.analysis.to_dict(),
        }


def build_parallel_gripper_occ(
    spec: ParallelGripperSpec,
    *,
    opening_frac: float = 0.5,
    step_out: str | Path | None = None,
) -> OCCParallelGripperResult:
    """Build parametric OCC compound of actuator body + twin stepped jaw fingers."""
    frac = float(opening_frac)
    if not math.isfinite(frac) or not (0.0 <= frac <= 1.0):
        raise ValueError(f"opening_frac must be in [0, 1], got {opening_frac!r}")
    analysis = analyze_parallel_gripper(spec)
    d = _validate_gripper(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    b_w, b_d, b_h = d["b_w"], d["b_d"], d["b_h"]
    f_len, f_thk, f_wid = d["f_len"], d["f_thk"], d["f_wid"]
    s_len, s_ext = d["s_len"], d["s_ext"]
    aperture = d["min_ap"] + frac * 2.0 * d["stroke"]
    half_ap = 0.5 * aperture
    y0 = -0.5 * f_wid

    body_solid = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * b_w, -0.5 * b_d, 0.0), b_w, b_d, b_h).Shape()

    def _make_stepped_finger(sign: float) -> Any:
        # sign = +1 for right jaw (+X), -1 for left jaw (-X)
        x_in = sign * half_ap
        x_mid = sign * (half_ap + f_thk)
        x_out = sign * (half_ap + f_thk + s_ext)
        pts = (
            (x_in, b_h),
            (x_out, b_h),
            (x_out, b_h + s_len),
            (x_mid, b_h + s_len),
            (x_mid, b_h + f_len),
            (x_in, b_h + f_len),
        )
        poly = BRepBuilderAPI_MakePolygon()
        for xp, zp in pts:
            poly.Add(gp_Pnt(xp, y0, zp))
        poly.Close()
        face = BRepBuilderAPI_MakeFace(poly.Wire()).Face()
        return BRepPrimAPI_MakePrism(face, gp_Vec(0.0, f_wid, 0.0)).Shape()

    parts = {
        "actuator_body": body_solid,
        "left_jaw_finger": _make_stepped_finger(-1.0),
        "right_jaw_finger": _make_stepped_finger(1.0),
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

    return OCCParallelGripperResult(
        shape=compound,
        valid=all_valid,
        solid_count=len(parts),
        opening_frac=frac,
        aperture_mm=aperture,
        part_volumes_mm3=part_vols,
        total_volume_mm3=float(sum(part_vols.values())),
        bbox_mm=bbox,
        analysis=analysis,
        step_path=written_step,
    )
