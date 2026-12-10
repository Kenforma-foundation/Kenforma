"""OCC Planetary Gearbox Housing & Bolt-Circle Flange Assembly Builder.

Pure-Python sizing (zero OCC/PyQt6/OpenGL at import):
- Torque-reaction bolt-circle shear force, bolt shear stress & flange bearing stress.
- Cylindrical housing torsional shear stress, safety factor & angular twist.
- Oil-sump internal volume, exact analytical solid volume/mass, and convective
  thermal dissipation area vs gearbox power loss.

Lazy OCC B-Rep builder (`build_gearbox_housing_occ`):
- Parametric revolved stepped-bore dual-flange cylindrical housing with cut
  bolt-circle through-holes on both flanges, `BRepCheck_Analyzer` validation,
  exact volume & bounding box checks, and optional STEP export.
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


@dataclass(frozen=True)
class GearboxHousingSpec:
    """Parametric planetary gearbox housing & bolt-circle flange specification."""

    body_od: Quantity = 140.0 * mm
    body_id: Quantity = 116.0 * mm
    body_length: Quantity = 120.0 * mm
    flange_od: Quantity = 190.0 * mm
    flange_thickness: Quantity = 16.0 * mm
    bolt_circle_diameter: Quantity = 165.0 * mm
    bolt_hole_diameter: Quantity = 11.0 * mm
    num_bolts: int = 8
    bearing_bore_id: Quantity = 72.0 * mm
    reaction_torque_nm: float = 450.0
    input_power_kw: float = 12.0
    gearbox_efficiency: float = 0.94
    ambient_temp_c: float = 25.0
    convection_h_w_m2k: float = 18.0
    material_density_kg_m3: float = 2700.0
    material_shear_modulus_gpa: float = 26.0
    material_yield_mpa: float = 275.0
    bolt_shear_allow_mpa: float = 240.0


@dataclass(frozen=True)
class GearboxHousingResult:
    """Structural, volumetric, and thermal sizing summary for the gearbox housing."""

    body_od_mm: float
    body_id_mm: float
    body_length_mm: float
    flange_od_mm: float
    flange_thickness_mm: float
    bolt_circle_diameter_mm: float
    bolt_hole_diameter_mm: float
    num_bolts: int
    bearing_bore_id_mm: float
    bolt_shear_force_n: float
    bolt_shear_stress_mpa: float
    bolt_shear_sf: float
    flange_bearing_stress_mpa: float
    flange_bearing_sf: float
    body_polar_inertia_mm4: float
    body_torsional_stress_mpa: float
    body_torsional_sf: float
    body_twist_deg: float
    oil_sump_volume_liters: float
    analytical_solid_volume_mm3: float
    housing_mass_kg: float
    power_loss_w: float
    external_surface_area_m2: float
    equilibrium_housing_temp_c: float
    passes_design: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_housing(spec: GearboxHousingSpec) -> dict[str, float]:
    b_od = _length_mm(spec.body_od, "body_od")
    b_id = _length_mm(spec.body_id, "body_id")
    b_len = _length_mm(spec.body_length, "body_length")
    f_od = _length_mm(spec.flange_od, "flange_od")
    f_thk = _length_mm(spec.flange_thickness, "flange_thickness")
    bcd = _length_mm(spec.bolt_circle_diameter, "bolt_circle_diameter")
    h_dia = _length_mm(spec.bolt_hole_diameter, "bolt_hole_diameter")
    bore_id = _length_mm(spec.bearing_bore_id, "bearing_bore_id")

    if isinstance(spec.num_bolts, bool) or not isinstance(spec.num_bolts, int) or spec.num_bolts < 3:
        raise ValueError(f"num_bolts must be an integer >= 3, got {spec.num_bolts!r}")
    if b_od <= b_id:
        raise ValueError("body_od must exceed body_id")
    if bore_id >= b_id:
        raise ValueError("bearing_bore_id must be smaller than body_id for stepped bearing seat")
    if f_od <= b_od:
        raise ValueError("flange_od must exceed body_od")
    if b_len <= 2.0 * f_thk:
        raise ValueError("body_length must exceed 2 * flange_thickness")
    if not (b_od + h_dia < bcd < f_od - h_dia):
        raise ValueError("bolt_circle_diameter must keep bolt holes strictly between body_od and flange_od")
    chord_spacing = bcd * math.sin(math.pi / spec.num_bolts)
    if chord_spacing <= h_dia * 1.2:
        raise ValueError("Adjacent bolt holes overlap or lack ligament clearance on bolt circle")

    torque = _positive(spec.reaction_torque_nm, "reaction_torque_nm")
    power_kw = _positive(spec.input_power_kw, "input_power_kw")
    eff = _positive(spec.gearbox_efficiency, "gearbox_efficiency")
    if eff >= 1.0:
        raise ValueError(f"gearbox_efficiency must be < 1.0, got {eff!r}")
    h_conv = _positive(spec.convection_h_w_m2k, "convection_h_w_m2k")
    rho = _positive(spec.material_density_kg_m3, "material_density_kg_m3")
    g_gpa = _positive(spec.material_shear_modulus_gpa, "material_shear_modulus_gpa")
    sy_mpa = _positive(spec.material_yield_mpa, "material_yield_mpa")
    tau_allow = _positive(spec.bolt_shear_allow_mpa, "bolt_shear_allow_mpa")

    return {
        "b_od": b_od,
        "b_id": b_id,
        "b_len": b_len,
        "f_od": f_od,
        "f_thk": f_thk,
        "bcd": bcd,
        "h_dia": h_dia,
        "bore_id": bore_id,
        "mid_len": b_len - 2.0 * f_thk,
        "torque": torque,
        "power_kw": power_kw,
        "eff": eff,
        "h_conv": h_conv,
        "rho": rho,
        "g_gpa": g_gpa,
        "sy_mpa": sy_mpa,
        "tau_allow": tau_allow,
    }


def analyze_gearbox_housing(spec: GearboxHousingSpec) -> GearboxHousingResult:
    """Evaluate bolt-circle shear, housing torsion, oil sump, solid mass & thermal rise."""
    d = _validate_housing(spec)
    n_b = spec.num_bolts

    # Bolt-circle torque reaction
    r_bcd_m = 0.5 * d["bcd"] * 1e-3
    f_bolt_n = d["torque"] / (n_b * r_bcd_m)
    a_bolt_mm2 = 0.25 * math.pi * (d["h_dia"] ** 2)
    tau_bolt_mpa = f_bolt_n / a_bolt_mm2
    bolt_sf = d["tau_allow"] / tau_bolt_mpa

    sigma_bear_mpa = f_bolt_n / (d["h_dia"] * d["f_thk"])
    bear_sf = d["sy_mpa"] / sigma_bear_mpa

    # Cylindrical barrel torsion
    j_mm4 = (math.pi / 32.0) * (d["b_od"] ** 4 - d["b_id"] ** 4)
    torque_n_mm = d["torque"] * 1000.0
    tau_body_mpa = (torque_n_mm * (0.5 * d["b_od"])) / j_mm4
    torsion_sf = (0.577 * d["sy_mpa"]) / tau_body_mpa
    g_mpa = d["g_gpa"] * 1000.0
    twist_deg = math.degrees((torque_n_mm * d["mid_len"]) / (g_mpa * j_mm4))

    # Oil sump internal volume & exact solid metal volume
    v_sump_mm3 = (
        0.25 * math.pi * (d["b_id"] ** 2) * d["mid_len"]
        + 2.0 * 0.25 * math.pi * (d["bore_id"] ** 2) * d["f_thk"]
    )
    v_mid_metal = 0.25 * math.pi * (d["b_od"] ** 2 - d["b_id"] ** 2) * d["mid_len"]
    v_flange_one = (
        0.25 * math.pi * (d["f_od"] ** 2 - d["bore_id"] ** 2)
        - n_b * 0.25 * math.pi * (d["h_dia"] ** 2)
    ) * d["f_thk"]
    v_solid_mm3 = v_mid_metal + 2.0 * v_flange_one
    mass_kg = (v_solid_mm3 * 1e-9) * d["rho"]

    # External convective surface area (barrel + flange outer rims + front/rear/stepped faces)
    a_barrel = math.pi * d["b_od"] * d["mid_len"]
    a_rims = 2.0 * math.pi * d["f_od"] * d["f_thk"]
    a_outer_faces = 2.0 * (0.25 * math.pi * (d["f_od"] ** 2 - d["bore_id"] ** 2) - n_b * a_bolt_mm2)
    a_inner_step = 2.0 * (0.25 * math.pi * (d["f_od"] ** 2 - d["b_od"] ** 2) - n_b * a_bolt_mm2)
    a_ext_m2 = (a_barrel + a_rims + a_outer_faces + a_inner_step) * 1e-6

    q_loss_w = d["power_kw"] * (1.0 - d["eff"]) * 1000.0
    t_eq_c = float(spec.ambient_temp_c) + q_loss_w / (d["h_conv"] * a_ext_m2)

    passes = bool(bolt_sf >= 2.0 and bear_sf >= 2.0 and torsion_sf >= 2.0 and t_eq_c <= 95.0)

    return GearboxHousingResult(
        body_od_mm=d["b_od"],
        body_id_mm=d["b_id"],
        body_length_mm=d["b_len"],
        flange_od_mm=d["f_od"],
        flange_thickness_mm=d["f_thk"],
        bolt_circle_diameter_mm=d["bcd"],
        bolt_hole_diameter_mm=d["h_dia"],
        num_bolts=n_b,
        bearing_bore_id_mm=d["bore_id"],
        bolt_shear_force_n=f_bolt_n,
        bolt_shear_stress_mpa=tau_bolt_mpa,
        bolt_shear_sf=bolt_sf,
        flange_bearing_stress_mpa=sigma_bear_mpa,
        flange_bearing_sf=bear_sf,
        body_polar_inertia_mm4=j_mm4,
        body_torsional_stress_mpa=tau_body_mpa,
        body_torsional_sf=torsion_sf,
        body_twist_deg=twist_deg,
        oil_sump_volume_liters=v_sump_mm3 * 1e-6,
        analytical_solid_volume_mm3=v_solid_mm3,
        housing_mass_kg=mass_kg,
        power_loss_w=q_loss_w,
        external_surface_area_m2=a_ext_m2,
        equilibrium_housing_temp_c=t_eq_c,
        passes_design=passes,
    )


@dataclass(frozen=True)
class OCCGearboxHousingResult:
    """Result of lazy OCC B-Rep gearbox housing solid construction."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    total_bolt_holes: int
    analysis: GearboxHousingResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_volume_mm3": self.solid_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "total_bolt_holes": self.total_bolt_holes,
            "step_path": self.step_path,
            "analysis": self.analysis.to_dict(),
        }


def build_gearbox_housing_occ(
    spec: GearboxHousingSpec,
    *,
    step_out: str | Path | None = None,
) -> OCCGearboxHousingResult:
    """Build revolved stepped-bore dual-flange housing with cut bolt-circle holes."""
    analysis = analyze_gearbox_housing(spec)
    d = _validate_housing(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder, BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    r_bo, r_bi = 0.5 * d["b_od"], 0.5 * d["b_id"]
    r_fo, r_bore = 0.5 * d["f_od"], 0.5 * d["bore_id"]
    t_f, l_tot = d["f_thk"], d["b_len"]

    # Axisymmetric cross-section in XZ plane: front flange -> barrel -> rear flange -> inner steps
    pts = (
        (r_bore, 0.0),
        (r_fo, 0.0),
        (r_fo, t_f),
        (r_bo, t_f),
        (r_bo, l_tot - t_f),
        (r_fo, l_tot - t_f),
        (r_fo, l_tot),
        (r_bore, l_tot),
        (r_bore, l_tot - t_f),
        (r_bi, l_tot - t_f),
        (r_bi, t_f),
        (r_bore, t_f),
    )
    poly = BRepBuilderAPI_MakePolygon()
    for x_p, z_p in pts:
        poly.Add(gp_Pnt(x_p, 0.0, z_p))
    poly.Close()

    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    base_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(poly.Wire()).Face(), z_axis).Shape()

    # Cut bolt-circle through-holes in both flanges
    holes_comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(holes_comp)
    r_bcd = 0.5 * d["bcd"]
    r_hole = 0.5 * d["h_dia"]
    z_dir = gp_Dir(0.0, 0.0, 1.0)
    for i in range(spec.num_bolts):
        ang = (2.0 * math.pi * i) / spec.num_bolts
        hx = r_bcd * math.cos(ang)
        hy = r_bcd * math.sin(ang)
        c_front = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hx, hy, -1.0), z_dir), r_hole, t_f + 2.0).Shape()
        c_rear = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(hx, hy, l_tot - t_f - 1.0), z_dir), r_hole, t_f + 2.0
        ).Shape()
        builder.Add(holes_comp, c_front)
        builder.Add(holes_comp, c_rear)

    cut_op = BRepAlgoAPI_Cut(base_solid, holes_comp)
    cut_op.Build()
    if not cut_op.IsDone():
        raise RuntimeError("BRepAlgoAPI_Cut failed for gearbox housing bolt holes")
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

    return OCCGearboxHousingResult(
        shape=shape,
        valid=valid,
        solid_volume_mm3=vol_mm3,
        bbox_mm=bbox,
        total_bolt_holes=2 * spec.num_bolts,
        analysis=analysis,
        step_path=written_step,
    )
