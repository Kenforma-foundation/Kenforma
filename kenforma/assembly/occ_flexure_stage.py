"""OCC Monolithic Compliant Flexure Hinge & Nanopositioning Stage Builder.

Pure-Python compliant-mechanism sizing (zero OCC/PyQt6/OpenGL at import):
- Parallel 4-leaf guided flexure translational stiffness k_x, actuation force,
  parasitic cross-axis foreshortening shift, root bending stress, static/fatigue
  safety factors, and first resonant frequency f_n.
- Paros-Weisbord right-circular notch hinge rotational stiffness k_theta.
- Exact analytical monolithic block volume minus wire-EDM relief pockets.

Lazy OCC B-Rep builder (`build_flexure_stage_occ`):
- Monolithic parallel-guiding flexure stage solid with 4 disjoint wire-EDM
  cutout reliefs and central moving shuttle, validated with `BRepCheck_Analyzer`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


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
class FlexureStageSpec:
    """Parametric monolithic compliant flexure nanopositioning stage specification."""

    stage_length: Quantity = 104.0 * mm
    stage_width: Quantity = 80.0 * mm
    stage_thickness: Quantity = 16.0 * mm
    shuttle_length: Quantity = 36.0 * mm
    shuttle_width: Quantity = 40.0 * mm
    leaf_length: Quantity = 22.0 * mm
    leaf_thickness: Quantity = 1.0 * mm
    clearance_gap: Quantity = 6.0 * mm
    notch_radius: Quantity = 4.0 * mm
    notch_min_thickness: Quantity = 0.8 * mm
    target_stroke: Quantity = 0.20 * mm
    payload_mass_kg: float = 0.15
    youngs_modulus_gpa: float = 71.7
    yield_strength_mpa: float = 503.0
    endurance_limit_mpa: float = 160.0
    density_kg_m3: float = 2810.0


@dataclass(frozen=True)
class FlexureStageResult:
    """Stiffness, parasitic shift, stress/fatigue, resonance & volume summary."""

    stage_length_mm: float
    stage_width_mm: float
    stage_thickness_mm: float
    leaf_length_mm: float
    leaf_thickness_mm: float
    target_stroke_um: float
    translational_stiffness_n_per_mm: float
    translational_stiffness_n_per_um: float
    paros_weisbord_k_theta_nm_per_rad: float
    actuation_force_n: float
    parasitic_shift_um: float
    max_bending_stress_mpa: float
    static_yield_sf: float
    fatigue_endurance_sf: float
    effective_moving_mass_kg: float
    first_resonant_freq_hz: float
    analytical_solid_volume_mm3: float
    stage_mass_kg: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_flexure(spec: FlexureStageSpec) -> dict[str, float]:
    keys = (
        ("l_s", spec.stage_length, "stage_length"),
        ("w_s", spec.stage_width, "stage_width"),
        ("b", spec.stage_thickness, "stage_thickness"),
        ("l_sh", spec.shuttle_length, "shuttle_length"),
        ("w_sh", spec.shuttle_width, "shuttle_width"),
        ("l_f", spec.leaf_length, "leaf_length"),
        ("t_f", spec.leaf_thickness, "leaf_thickness"),
        ("gap", spec.clearance_gap, "clearance_gap"),
        ("r_n", spec.notch_radius, "notch_radius"),
        ("t_n", spec.notch_min_thickness, "notch_min_thickness"),
        ("stroke", spec.target_stroke, "target_stroke"),
    )
    d = {k: _length_mm(v, label) for k, v, label in keys}
    if d["l_s"] <= d["l_sh"] + 2.0 * d["l_f"] + 4.0:
        raise ValueError("stage_length must exceed shuttle_length + 2*leaf_length + 4 mm for frame walls")
    if d["w_s"] <= d["w_sh"] + 2.0 * d["gap"] + 4.0:
        raise ValueError("stage_width must exceed shuttle_width + 2*clearance_gap + 4 mm for frame walls")
    if d["w_sh"] <= 2.0 * d["t_f"] + 2.0:
        raise ValueError("shuttle_width must exceed 2*leaf_thickness + 2 mm for inner relief pocket")

    d["m_pay"] = _non_negative(spec.payload_mass_kg, "payload_mass_kg")
    d["e_gpa"] = _positive(spec.youngs_modulus_gpa, "youngs_modulus_gpa")
    d["sy"] = _positive(spec.yield_strength_mpa, "yield_strength_mpa")
    d["se"] = _positive(spec.endurance_limit_mpa, "endurance_limit_mpa")
    d["rho"] = _positive(spec.density_kg_m3, "density_kg_m3")
    return d


def analyze_flexure_stage(spec: FlexureStageSpec) -> FlexureStageResult:
    """Compute Paros-Weisbord & parallel leaf-spring stiffness, stress, resonance & volume."""
    d = _validate_flexure(spec)
    e_mpa = d["e_gpa"] * 1000.0
    b, l_f, t_f, stroke = d["b"], d["l_f"], d["t_f"], d["stroke"]

    # 4 parallel guided-cantilever leaf flexures: k_beam = 12*E*I / L^3 = E*b*t^3 / L^3
    k_beam_n_mm = (e_mpa * b * (t_f ** 3)) / (l_f ** 3)
    k_x_n_mm = 4.0 * k_beam_n_mm
    f_act_n = k_x_n_mm * stroke

    # Parasitic cross-axis shift of guided parallel leaf spring: dy = 3 * dx^2 / (5 * L)
    parasitic_mm = (3.0 * stroke * stroke) / (5.0 * l_f)

    # Max root bending stress in guided beam: sigma = 3 * E * t * dx / L^2
    sigma_max = (3.0 * e_mpa * t_f * stroke) / (l_f * l_f)
    sf_yield = d["sy"] / sigma_max
    sf_fatigue = d["se"] / sigma_max

    # Paros-Weisbord right-circular notch hinge rotational stiffness (N*mm/rad -> N*m/rad)
    k_theta_n_mm = (2.0 * e_mpa * b * (d["t_n"] ** 2.5)) / (9.0 * math.pi * math.sqrt(d["r_n"]))
    k_theta_nm = k_theta_n_mm * 1e-3

    # Exact monolithic volume = outer block minus 4 disjoint wire-EDM relief pockets
    span_x = d["l_sh"] + 2.0 * l_f
    v_outer = d["l_s"] * d["w_s"] * b
    v_top_bot = 2.0 * (span_x * d["gap"] * b)
    v_inner_lr = 2.0 * (l_f * (d["w_sh"] - 2.0 * t_f) * b)
    v_solid = v_outer - v_top_bot - v_inner_lr
    stage_mass_kg = (v_solid * 1e-9) * d["rho"]

    m_shuttle = (d["l_sh"] * d["w_sh"] * b * 1e-9) * d["rho"]
    m_leaves = (4.0 * l_f * t_f * b * 1e-9) * d["rho"]
    m_eff = d["m_pay"] + m_shuttle + 0.3714 * m_leaves
    f_n_hz = (1.0 / (2.0 * math.pi)) * math.sqrt((k_x_n_mm * 1000.0) / m_eff)

    passes = bool(sf_yield >= 2.0 and sf_fatigue >= 1.5 and f_n_hz >= 50.0)

    return FlexureStageResult(
        stage_length_mm=d["l_s"],
        stage_width_mm=d["w_s"],
        stage_thickness_mm=b,
        leaf_length_mm=l_f,
        leaf_thickness_mm=t_f,
        target_stroke_um=stroke * 1000.0,
        translational_stiffness_n_per_mm=k_x_n_mm,
        translational_stiffness_n_per_um=k_x_n_mm * 1e-3,
        paros_weisbord_k_theta_nm_per_rad=k_theta_nm,
        actuation_force_n=f_act_n,
        parasitic_shift_um=parasitic_mm * 1000.0,
        max_bending_stress_mpa=sigma_max,
        static_yield_sf=sf_yield,
        fatigue_endurance_sf=sf_fatigue,
        effective_moving_mass_kg=m_eff,
        first_resonant_freq_hz=f_n_hz,
        analytical_solid_volume_mm3=v_solid,
        stage_mass_kg=stage_mass_kg,
        passes_design=passes,
    )


@dataclass(frozen=True)
class OCCFlexureStageResult:
    """Result of lazy OCC B-Rep monolithic flexure stage solid construction."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    cutout_count: int
    analysis: FlexureStageResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_volume_mm3": self.solid_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "cutout_count": self.cutout_count,
            "step_path": self.step_path,
            "analysis": self.analysis.to_dict(),
        }


def build_flexure_stage_occ(
    spec: FlexureStageSpec,
    *,
    step_out: str | Path | None = None,
) -> OCCFlexureStageResult:
    """Build monolithic parallel-guiding flexure stage solid with 4 wire-EDM pockets."""
    analysis = analyze_flexure_stage(spec)
    d = _validate_flexure(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    l_s, w_s, b = d["l_s"], d["w_s"], d["b"]
    l_sh, w_sh, l_f, t_f, gap = d["l_sh"], d["w_sh"], d["l_f"], d["t_f"], d["gap"]
    span_x = l_sh + 2.0 * l_f
    inner_h = w_sh - 2.0 * t_f

    outer = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * l_s, -0.5 * w_s, 0.0), l_s, w_s, b).Shape()
    cutouts = (
        BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * span_x, 0.5 * w_sh, -1.0), span_x, gap, b + 2.0).Shape(),
        BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * span_x, -0.5 * w_sh - gap, -1.0), span_x, gap, b + 2.0).Shape(),
        BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * l_sh - l_f, -0.5 * inner_h, -1.0), l_f, inner_h, b + 2.0).Shape(),
        BRepPrimAPI_MakeBox(gp_Pnt(0.5 * l_sh, -0.5 * inner_h, -1.0), l_f, inner_h, b + 2.0).Shape(),
    )

    cut_comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(cut_comp)
    for c in cutouts:
        builder.Add(cut_comp, c)

    cut_op = BRepAlgoAPI_Cut(outer, cut_comp)
    cut_op.Build()
    if not cut_op.IsDone():
        raise RuntimeError("BRepAlgoAPI_Cut failed for flexure stage wire-EDM pockets")
    shape = cut_op.Shape()
    valid = bool(BRepCheck_Analyzer(shape).IsValid())

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    vol_mm3 = float(props.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    bbox = tuple(float(v) for v in box.Get())

    written_step: str | None = None
    if step_out is not None:
        out_path = Path(step_out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(shape, STEPControl_AsIs)
        status = writer.Write(str(out_path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f"STEP export failed with status {status}")
        written_step = str(out_path)

    return OCCFlexureStageResult(
        shape=shape,
        valid=valid,
        solid_volume_mm3=vol_mm3,
        bbox_mm=bbox,
        cutout_count=len(cutouts),
        analysis=analysis,
        step_path=written_step,
    )
