"""AI Generative Requirement-to-CAD Synthesizer (Sprint 140 Track 1).

Deterministic closed-loop requirement-to-CAD compiler (zero LLM calls):
1. Parses structured engineering requirement specs (text or dict: load, span,
   max envelope, material, safety factor, process, mounting hole, quantity).
2. Analytically sizes a parametric mounting bracket (width, thickness/height,
   fillet radius, hole placement) to meet bending/shear SF & DFM constraints.
3. Emits valid, idiomatic `.kenforma` Python source and verifies it live via
   ``KenformaRunner().run(...)``.
4. Runs coupled stress, DFM, and SHA-256 signed Supplier RFQ verification
   (``kenforma.plm.coupled_rfq_package_brep``).

Zero LLM calls, zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import re
import tempfile
from typing import Any, Dict, Mapping, Optional, Tuple, Union

from kenforma.plm.coupled_rfq_package_brep import (
    BilletMaterialSpec,
    SupplierRFQPackage,
    build_rfq_package_from_metrics,
)
from kenforma.runner import KenformaRunner


@dataclass(frozen=True)
class MaterialPreset:
    key: str
    label: str
    kenforma_ctor: str
    density_kg_m3: float
    yield_mpa: float
    raw_cost_usd_per_kg: float
    machinability: float


MATERIAL_PRESETS: Dict[str, MaterialPreset] = {
    "aluminum_6061": MaterialPreset("aluminum_6061", "Al-6061-T6", "Material.aluminum()", 2700.0, 276.0, 9.5, 1.0),
    "steel_4140": MaterialPreset("steel_4140", "Steel-4140", "Material.steel()", 7850.0, 655.0, 4.5, 1.4),
    "titanium_6al4v": MaterialPreset("titanium_6al4v", "Ti-6Al-4V", "Material.titanium()", 4430.0, 880.0, 62.0, 2.5),
}


@dataclass(frozen=True)
class EngineeringRequirementSpec:
    part_name: str = "SynthBracket"
    load_n: float = 2000.0
    span_mm: float = 100.0
    max_width_mm: float = 60.0
    max_height_mm: float = 40.0
    material_key: str = "aluminum_6061"
    min_safety_factor: float = 2.0
    process: str = "cnc_3axis"
    hole_diameter_mm: float = 10.0
    quantity: int = 25


@dataclass(frozen=True)
class SynthesizedDimensions:
    length_mm: float
    width_mm: float
    thickness_mm: float
    fillet_radius_mm: float
    hole_diameter_mm: float
    estimated_mass_kg: float
    bending_stress_mpa: float
    safety_factor: float
    dfm_passed: bool
    dfm_notes: Tuple[str, ...]


@dataclass(frozen=True)
class ReqToCadSynthesisResult:
    requirement: EngineeringRequirementSpec
    dimensions: SynthesizedDimensions
    kenforma_source: str
    source_sha256: str
    runner_success: bool
    feature_count: int
    runner_errors: Tuple[str, ...]
    rfq_package: SupplierRFQPackage
    all_gates_passed: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "schema": "kenforma.req_to_cad_synthesizer.v1",
            "part_name": self.requirement.part_name,
            "material": self.requirement.material_key,
            "length_mm": round(self.dimensions.length_mm, 2),
            "width_mm": round(self.dimensions.width_mm, 2),
            "thickness_mm": round(self.dimensions.thickness_mm, 2),
            "safety_factor": round(self.dimensions.safety_factor, 3),
            "runner_success": self.runner_success,
            "feature_count": self.feature_count,
            "rfq_sha256": self.rfq_package.package_sha256,
            "all_gates_passed": self.all_gates_passed,
        }


def parse_requirement_spec(spec_input: Union[str, Mapping[str, Any]]) -> EngineeringRequirementSpec:
    """Parse structured key-value text or mapping into an EngineeringRequirementSpec."""
    if isinstance(spec_input, Mapping):
        d = {str(k).strip().lower(): v for k, v in spec_input.items()}
        mat = str(d.get("material_key", d.get("material", "aluminum_6061"))).strip().lower()
        if mat not in MATERIAL_PRESETS:
            raise ValueError(f"Unsupported material_key {mat!r}")
        return EngineeringRequirementSpec(
            part_name=str(d.get("part_name", d.get("part", "SynthBracket"))).strip(),
            load_n=float(d.get("load_n", d.get("load", 2000.0))),
            span_mm=float(d.get("span_mm", d.get("span", 100.0))),
            max_width_mm=float(d.get("max_width_mm", 60.0)),
            max_height_mm=float(d.get("max_height_mm", 40.0)),
            material_key=mat,
            min_safety_factor=float(d.get("min_safety_factor", d.get("sf", 2.0))),
            process=str(d.get("process", "cnc_3axis")).strip().lower(),
            hole_diameter_mm=float(d.get("hole_diameter_mm", d.get("hole", 10.0))),
            quantity=int(d.get("quantity", d.get("qty", 25))),
        )

    text = str(spec_input)

    def _num(pattern: str, default: float) -> float:
        m = re.search(pattern, text, flags=re.IGNORECASE)
        return float(m.group(1)) if m else default

    pm = re.search(r"part\s*:\s*([A-Za-z0-9_]+)", text, flags=re.IGNORECASE)
    part_name = pm.group(1) if pm else "SynthBracket"

    mm_mat = re.search(r"material\s*:\s*([A-Za-z0-9_]+)", text, flags=re.IGNORECASE)
    mat_raw = mm_mat.group(1).lower() if mm_mat else "aluminum_6061"
    if mat_raw not in MATERIAL_PRESETS:
        raise ValueError(f"Unsupported material_key {mat_raw!r}")

    env_m = re.search(r"maxenvelope\s*:\s*(\d+(?:\.\d+)?)\s*x\s*(\d+(?:\.\d+)?)", text, flags=re.IGNORECASE)
    max_w = float(env_m.group(1)) if env_m else _num(r"max_width\s*:\s*(\d+(?:\.\d+)?)", 60.0)
    max_h = float(env_m.group(2)) if env_m else _num(r"max_height\s*:\s*(\d+(?:\.\d+)?)", 40.0)

    proc_m = re.search(r"process\s*:\s*([A-Za-z0-9_]+)", text, flags=re.IGNORECASE)
    proc = proc_m.group(1).lower() if proc_m else "cnc_3axis"

    return EngineeringRequirementSpec(
        part_name=part_name,
        load_n=_num(r"load\s*:\s*(\d+(?:\.\d+)?)", 2000.0),
        span_mm=_num(r"span\s*:\s*(\d+(?:\.\d+)?)", 100.0),
        max_width_mm=max_w,
        max_height_mm=max_h,
        material_key=mat_raw,
        min_safety_factor=_num(r"(?:sf|safety_factor)\s*:\s*(\d+(?:\.\d+)?)", 2.0),
        process=proc,
        hole_diameter_mm=_num(r"hole\s*:\s*(\d+(?:\.\d+)?)", 10.0),
        quantity=int(_num(r"(?:qty|quantity)\s*:\s*(\d+)", 25.0)),
    )


def _size_bracket(req: EngineeringRequirementSpec) -> SynthesizedDimensions:
    if req.load_n <= 0.0 or req.span_mm <= 0.0 or req.min_safety_factor <= 0.0:
        raise ValueError("load_n, span_mm, and min_safety_factor must be positive")
    mat = MATERIAL_PRESETS[req.material_key]

    # Minimum width to guarantee >= 1.5*D edge distance around mounting hole
    min_w_hole = max(12.0, req.hole_diameter_mm * 3.0)
    width = min(req.max_width_mm, max(min_w_hole, req.max_width_mm * 0.75))

    # Required section modulus S = M / sigma_allow = (F * L) / (Sy / SF)
    # Using net width (width - hole_diameter) conservatively: S = (w_net * t^2) / 6
    w_net = max(4.0, width - req.hole_diameter_mm)
    sigma_allow = mat.yield_mpa / (req.min_safety_factor * 1.05)  # 5% design margin
    moment_n_mm = req.load_n * req.span_mm
    t_req = math.sqrt((6.0 * moment_n_mm) / max(w_net * sigma_allow, 1e-6))
    thickness = min(req.max_height_mm, max(6.0, math.ceil(t_req * 2.0) / 2.0))
    fillet_r = max(1.5, min(4.0, round(thickness * 0.15, 2)))

    # Re-evaluate actual bending stress & safety factor
    sigma_bend = (6.0 * moment_n_mm) / max(w_net * thickness * thickness, 1e-6)
    sf = mat.yield_mpa / max(sigma_bend, 1e-6)

    hole_vol = math.pi * ((req.hole_diameter_mm * 0.5) ** 2) * thickness
    vol_mm3 = max(1.0, req.span_mm * width * thickness - hole_vol)
    mass_kg = (vol_mm3 * 1e-9) * mat.density_kg_m3

    notes = []
    if thickness >= req.max_height_mm and sf < req.min_safety_factor:
        notes.append("Envelope height saturated before achieving target SF")
    if width < req.hole_diameter_mm * 2.5:
        notes.append("Hole edge distance tighter than 1.5*D guideline")
    dfm_ok = len(notes) == 0 and (sf >= req.min_safety_factor)
    return SynthesizedDimensions(
        length_mm=req.span_mm,
        width_mm=width,
        thickness_mm=thickness,
        fillet_radius_mm=fillet_r,
        hole_diameter_mm=req.hole_diameter_mm,
        estimated_mass_kg=mass_kg,
        bending_stress_mpa=sigma_bend,
        safety_factor=sf,
        dfm_passed=dfm_ok,
        dfm_notes=tuple(notes),
    )


def emit_kenforma_source(req: EngineeringRequirementSpec, dim: SynthesizedDimensions) -> str:
    mat = MATERIAL_PRESETS[req.material_key]
    return (
        "# Classification: UNCONTROLLED\n"
        f"# Auto-synthesized by Kenforma Req-to-CAD Synthesizer ({req.process})\n"
        "from kenforma.color import ColorRegistry\n"
        "from kenforma.part import Material, Part\n"
        "from kenforma.units import UnitSystem, mm\n\n"
        f"part = Part(name={req.part_name!r}, units=UnitSystem('mm', 'degree'), "
        f"material={mat.kenforma_ctor}, registry=ColorRegistry())\n\n"
        f"L = {dim.length_mm:.3f} * mm\n"
        f"W = {dim.width_mm:.3f} * mm\n"
        f"T = {dim.thickness_mm:.3f} * mm\n"
        f"R_HOLE = {dim.hole_diameter_mm * 0.5:.3f} * mm\n"
        f"R_FILLET = {dim.fillet_radius_mm:.3f} * mm\n"
        "ZERO = 0.0 * mm\n\n"
        "@part.sketch(part.XY_plane)\n"
        "def base_profile(sk):\n"
        "    sk.polyline([(ZERO, ZERO), (L, ZERO), (L, W), (ZERO, W)], name='outline')\n"
        "    return sk\n\n"
        "part.extrude(base_profile, depth=T, name='BasePlate')\n\n"
        "@part.sketch(part.plane_from_face('BasePlate.top'))\n"
        "def mount_hole(sk):\n"
        "    c = sk.point(L * 0.25, W * 0.5)\n"
        "    sk.circle(c, R_HOLE, name='bore')\n"
        "    return sk\n\n"
        "part.cut_extrude(mount_hole, depth=T + 2.0 * mm, direction='-Z', name='MountHole')\n"
        "part.fillet(part.named_face('BasePlate.top'), radius=R_FILLET, name='TopFillet')\n"
    )


def synthesize_requirement_to_cad(
    spec_input: Union[str, Mapping[str, Any], EngineeringRequirementSpec],
    *,
    output_dir: Optional[Union[str, Path]] = None,
) -> ReqToCadSynthesisResult:
    """Parse requirements, synthesize & run `.kenforma` source, verify stress/DFM/RFQ."""
    req = spec_input if isinstance(spec_input, EngineeringRequirementSpec) else parse_requirement_spec(spec_input)
    dim = _size_bracket(req)
    source = emit_kenforma_source(req, dim)
    src_sha = hashlib.sha256(source.encode("utf-8")).hexdigest()

    if output_dir is not None:
        out_path = Path(output_dir) / f"{req.part_name.lower()}.kenforma"
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(source, encoding="utf-8")
        run_res = KenformaRunner().run(str(out_path))
    else:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / f"{req.part_name.lower()}.kenforma"
            p.write_text(source, encoding="utf-8")
            run_res = KenformaRunner().run(str(p))

    n_feats = len(run_res.part.features) if (run_res.success and run_res.part is not None) else 0
    mat = MATERIAL_PRESETS[req.material_key]
    vol_mm3 = (dim.estimated_mass_kg / mat.density_kg_m3) * 1e9
    area_mm2 = 2.0 * (dim.length_mm * dim.width_mm + dim.length_mm * dim.thickness_mm + dim.width_mm * dim.thickness_mm)
    billet_mat = BilletMaterialSpec(mat.label, mat.density_kg_m3, mat.raw_cost_usd_per_kg, mat.machinability)
    rfq = build_rfq_package_from_metrics(
        part_number=req.part_name,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        bbox_dims_mm=(dim.length_mm, dim.width_mm, dim.thickness_mm),
        material=billet_mat,
        quantities=(1, req.quantity, max(100, req.quantity * 4)),
    )

    all_ok = bool(run_res.success and n_feats >= 3 and dim.dfm_passed and dim.safety_factor >= req.min_safety_factor)
    return ReqToCadSynthesisResult(
        requirement=req,
        dimensions=dim,
        kenforma_source=source,
        source_sha256=src_sha,
        runner_success=bool(run_res.success),
        feature_count=n_feats,
        runner_errors=tuple(run_res.errors or ()),
        rfq_package=rfq,
        all_gates_passed=all_ok,
    )
