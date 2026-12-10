"""OCC Ultra-High-Vacuum (UHV) ConFlat (CF) Flange & Chamber Spool Builder.

Pure-Python vacuum physics (zero OCC/PyQt6/OpenGL at import):
- Standard ISO-3669 ConFlat flange presets (`CF35`, `CF63`, `CF100`, `CF150`).
- Molecular-flow conductance (Clausing transmission probability) & viscous
  Poiseuille tube conductance.
- Effective pumping speed S_eff = S*C/(S+C), stainless-steel outgassing load,
  ultimate base pressure (Torr & Pa), vacuum regime & pumpdown time.
- Exact analytical spool + ConFlat knife-edge + bolted flange volume & mass.

Lazy OCC B-Rep builder (`build_uhv_chamber_spool_occ`):
- Revolved cylindrical chamber spool with dual ConFlat knife-edge flanges &
  cut bolt-circle through-holes, validated with `BRepCheck_Analyzer`.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

TORR_TO_PA: float = 133.322368421
R_GAS_J_MOL_K: float = 8.314462618

CF_FLANGE_PRESETS: dict[str, dict[str, float | int]] = {
    "CF35": {
        "tube_id_mm": 38.0, "tube_wall_mm": 1.65, "flange_od_mm": 70.0,
        "flange_thickness_mm": 13.0, "bcd_mm": 58.7, "bolt_hole_mm": 6.6,
        "num_bolts": 6, "knife_edge_mm": 43.0,
    },
    "CF63": {
        "tube_id_mm": 63.0, "tube_wall_mm": 2.0, "flange_od_mm": 114.0,
        "flange_thickness_mm": 17.5, "bcd_mm": 92.1, "bolt_hole_mm": 8.4,
        "num_bolts": 8, "knife_edge_mm": 73.0,
    },
    "CF100": {
        "tube_id_mm": 100.0, "tube_wall_mm": 2.0, "flange_od_mm": 152.0,
        "flange_thickness_mm": 20.0, "bcd_mm": 130.3, "bolt_hole_mm": 8.4,
        "num_bolts": 16, "knife_edge_mm": 113.0,
    },
    "CF150": {
        "tube_id_mm": 150.0, "tube_wall_mm": 2.5, "flange_od_mm": 203.0,
        "flange_thickness_mm": 22.0, "bcd_mm": 181.0, "bolt_hole_mm": 8.4,
        "num_bolts": 20, "knife_edge_mm": 164.0,
    },
}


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
class UHVChamberSpec:
    """Parametric UHV ConFlat chamber spool and vacuum pumping specification."""

    tube_id: Quantity = 100.0 * mm
    tube_wall: Quantity = 2.0 * mm
    spool_length: Quantity = 300.0 * mm
    flange_od: Quantity = 152.0 * mm
    flange_thickness: Quantity = 20.0 * mm
    bolt_circle_diameter: Quantity = 130.3 * mm
    bolt_hole_diameter: Quantity = 8.4 * mm
    num_bolts: int = 16
    knife_edge_diameter: Quantity = 113.0 * mm
    knife_edge_height: Quantity = 1.5 * mm
    knife_edge_base_width: Quantity = 2.0 * mm
    pump_speed_l_s: float = 300.0
    outgassing_rate_torr_l_s_cm2: float = 1.0e-10
    gas_temp_k: float = 293.15
    gas_molar_mass_g_mol: float = 28.01
    gas_viscosity_pa_s: float = 1.76e-5
    viscous_mean_pressure_torr: float = 1.0
    start_pressure_torr: float = 760.0
    target_pressure_torr: float = 1.0e-7
    material_density_kg_m3: float = 8000.0


def uhv_spec_from_cf_preset(
    preset_name: str,
    *,
    spool_length: Quantity = 300.0 * mm,
    pump_speed_l_s: float = 300.0,
) -> UHVChamberSpec:
    """Construct a UHVChamberSpec from an ISO-3669 ConFlat preset."""
    if preset_name not in CF_FLANGE_PRESETS:
        raise ValueError(f"Unknown CF preset {preset_name!r}; choose from {sorted(CF_FLANGE_PRESETS)}")
    p = CF_FLANGE_PRESETS[preset_name]
    return UHVChamberSpec(
        tube_id=float(p["tube_id_mm"]) * mm,
        tube_wall=float(p["tube_wall_mm"]) * mm,
        spool_length=spool_length,
        flange_od=float(p["flange_od_mm"]) * mm,
        flange_thickness=float(p["flange_thickness_mm"]) * mm,
        bolt_circle_diameter=float(p["bcd_mm"]) * mm,
        bolt_hole_diameter=float(p["bolt_hole_mm"]) * mm,
        num_bolts=int(p["num_bolts"]),
        knife_edge_diameter=float(p["knife_edge_mm"]) * mm,
        pump_speed_l_s=pump_speed_l_s,
    )


@dataclass(frozen=True)
class UHVChamberResult:
    """Vacuum conductance, pumping, outgassing, base pressure & mass summary."""

    tube_id_mm: float
    tube_od_mm: float
    spool_length_mm: float
    flange_od_mm: float
    internal_volume_l: float
    internal_surface_area_cm2: float
    mean_thermal_speed_m_s: float
    clausing_factor: float
    molecular_conductance_l_s: float
    viscous_conductance_l_s: float
    effective_pump_speed_l_s: float
    outgassing_load_torr_l_s: float
    base_pressure_torr: float
    base_pressure_pa: float
    vacuum_regime: str
    pumpdown_time_s: float
    analytical_solid_volume_mm3: float
    spool_mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_uhv(spec: UHVChamberSpec) -> dict[str, float]:
    t_id = _length_mm(spec.tube_id, "tube_id")
    t_wall = _length_mm(spec.tube_wall, "tube_wall")
    t_od = t_id + 2.0 * t_wall
    s_len = _length_mm(spec.spool_length, "spool_length")
    f_od = _length_mm(spec.flange_od, "flange_od")
    f_thk = _length_mm(spec.flange_thickness, "flange_thickness")
    bcd = _length_mm(spec.bolt_circle_diameter, "bolt_circle_diameter")
    h_dia = _length_mm(spec.bolt_hole_diameter, "bolt_hole_diameter")
    ke_d = _length_mm(spec.knife_edge_diameter, "knife_edge_diameter")
    ke_h = _length_mm(spec.knife_edge_height, "knife_edge_height")
    ke_w = _length_mm(spec.knife_edge_base_width, "knife_edge_base_width")

    if isinstance(spec.num_bolts, bool) or not isinstance(spec.num_bolts, int) or spec.num_bolts < 4:
        raise ValueError(f"num_bolts must be an integer >= 4, got {spec.num_bolts!r}")
    if s_len <= 2.0 * f_thk:
        raise ValueError("spool_length must exceed 2 * flange_thickness")
    if f_od <= t_od:
        raise ValueError("flange_od must exceed tube_od")
    if not (t_od + h_dia < bcd < f_od - h_dia):
        raise ValueError("bolt_circle_diameter must keep bolt holes strictly between tube_od and flange_od")
    if not (t_id + ke_w < ke_d < bcd - h_dia - ke_w):
        raise ValueError("knife_edge_diameter must sit cleanly between tube_id and bolt_circle_diameter")

    return {
        "t_id": t_id, "t_wall": t_wall, "t_od": t_od, "s_len": s_len,
        "mid_len": s_len - 2.0 * f_thk, "f_od": f_od, "f_thk": f_thk,
        "bcd": bcd, "h_dia": h_dia, "ke_d": ke_d, "ke_h": ke_h, "ke_w": ke_w,
        "pump_s": _positive(spec.pump_speed_l_s, "pump_speed_l_s"),
        "q_out": _positive(spec.outgassing_rate_torr_l_s_cm2, "outgassing_rate_torr_l_s_cm2"),
        "temp_k": _positive(spec.gas_temp_k, "gas_temp_k"),
        "molar_g": _positive(spec.gas_molar_mass_g_mol, "gas_molar_mass_g_mol"),
        "visc": _positive(spec.gas_viscosity_pa_s, "gas_viscosity_pa_s"),
        "p_visc": _positive(spec.viscous_mean_pressure_torr, "viscous_mean_pressure_torr"),
        "p_start": _positive(spec.start_pressure_torr, "start_pressure_torr"),
        "p_target": _positive(spec.target_pressure_torr, "target_pressure_torr"),
        "rho": _positive(spec.material_density_kg_m3, "material_density_kg_m3"),
    }


def analyze_uhv_chamber(spec: UHVChamberSpec) -> UHVChamberResult:
    """Compute molecular/viscous conductance, base pressure, pumpdown time & solid volume."""
    d = _validate_uhv(spec)
    d_m = d["t_id"] * 1e-3
    l_m = d["s_len"] * 1e-3
    area_m2 = 0.25 * math.pi * d_m * d_m
    vol_l = area_m2 * l_m * 1000.0
    area_int_cm2 = (math.pi * d["t_id"] * d["s_len"]) / 100.0

    # Molecular conductance via thermal velocity & Clausing transmission factor
    m_kg_mol = d["molar_g"] * 1e-3
    v_mean = math.sqrt((8.0 * R_GAS_J_MOL_K * d["temp_k"]) / (math.pi * m_kg_mol))
    clausing = 1.0 / (1.0 + 0.75 * (l_m / d_m))
    c_mol = clausing * (0.25 * v_mean * area_m2) * 1000.0

    # Viscous Poiseuille conductance at viscous_mean_pressure_torr
    p_bar_pa = d["p_visc"] * TORR_TO_PA
    c_visc = ((math.pi * (d_m ** 4) * p_bar_pa) / (128.0 * d["visc"] * l_m)) * 1000.0

    s_eff = (d["pump_s"] * c_mol) / (d["pump_s"] + c_mol)
    q_load = d["q_out"] * area_int_cm2
    p_base_torr = q_load / s_eff
    p_base_pa = p_base_torr * TORR_TO_PA

    if p_base_torr < 1.0e-8:
        regime = "UHV"
    elif p_base_torr < 1.0e-3:
        regime = "HV"
    else:
        regime = "Rough/Medium"

    if d["p_target"] <= p_base_torr:
        pumpdown_s = math.inf
    elif d["p_start"] <= d["p_target"]:
        pumpdown_s = 0.0
    else:
        pumpdown_s = (vol_l / s_eff) * math.log((d["p_start"] - p_base_torr) / (d["p_target"] - p_base_torr))

    # Exact analytical metal volume (mm^3): tube barrel + 2 bolted flanges + 2 knife-edge rings
    v_mid = 0.25 * math.pi * (d["t_od"] ** 2 - d["t_id"] ** 2) * d["mid_len"]
    v_flange_one = (
        0.25 * math.pi * (d["f_od"] ** 2 - d["t_id"] ** 2)
        - spec.num_bolts * 0.25 * math.pi * (d["h_dia"] ** 2)
    ) * d["f_thk"]
    # Symmetric triangular knife-edge ring revolved at r_ke = ke_d / 2 -> Pappus centroid at r_ke
    v_ke_one = 2.0 * math.pi * (0.5 * d["ke_d"]) * (0.5 * d["ke_w"] * d["ke_h"])
    v_solid = v_mid + 2.0 * v_flange_one + 2.0 * v_ke_one
    mass_kg = (v_solid * 1e-9) * d["rho"]

    return UHVChamberResult(
        tube_id_mm=d["t_id"],
        tube_od_mm=d["t_od"],
        spool_length_mm=d["s_len"],
        flange_od_mm=d["f_od"],
        internal_volume_l=vol_l,
        internal_surface_area_cm2=area_int_cm2,
        mean_thermal_speed_m_s=v_mean,
        clausing_factor=clausing,
        molecular_conductance_l_s=c_mol,
        viscous_conductance_l_s=c_visc,
        effective_pump_speed_l_s=s_eff,
        outgassing_load_torr_l_s=q_load,
        base_pressure_torr=p_base_torr,
        base_pressure_pa=p_base_pa,
        vacuum_regime=regime,
        pumpdown_time_s=pumpdown_s,
        analytical_solid_volume_mm3=v_solid,
        spool_mass_kg=mass_kg,
    )


@dataclass(frozen=True)
class OCCUHVChamberResult:
    """Result of lazy OCC B-Rep UHV ConFlat chamber spool construction."""

    shape: Any
    valid: bool
    solid_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    total_bolt_holes: int
    analysis: UHVChamberResult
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


def build_uhv_chamber_spool_occ(
    spec: UHVChamberSpec,
    *,
    step_out: str | Path | None = None,
) -> OCCUHVChamberResult:
    """Build revolved UHV chamber spool with dual ConFlat knife-edge flanges & bolt holes."""
    analysis = analyze_uhv_chamber(spec)
    d = _validate_uhv(spec)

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

    r_i, r_o, r_f = 0.5 * d["t_id"], 0.5 * d["t_od"], 0.5 * d["f_od"]
    r_ke, hw, kh = 0.5 * d["ke_d"], 0.5 * d["ke_w"], d["ke_h"]
    t_f, l_tot = d["f_thk"], d["s_len"]

    # Axisymmetric XZ cross-section with front (z=-kh) & rear (z=l_tot+kh) ConFlat knife-edges
    pts = (
        (r_i, 0.0), (r_ke - hw, 0.0), (r_ke, -kh), (r_ke + hw, 0.0), (r_f, 0.0),
        (r_f, t_f), (r_o, t_f), (r_o, l_tot - t_f), (r_f, l_tot - t_f), (r_f, l_tot),
        (r_ke + hw, l_tot), (r_ke, l_tot + kh), (r_ke - hw, l_tot), (r_i, l_tot),
    )
    poly = BRepBuilderAPI_MakePolygon()
    for xp, zp in pts:
        poly.Add(gp_Pnt(xp, 0.0, zp))
    poly.Close()

    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    base_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(poly.Wire()).Face(), z_axis).Shape()

    # Cut bolt-circle through-holes in both ConFlat flanges
    holes_comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(holes_comp)
    r_bcd, r_hole = 0.5 * d["bcd"], 0.5 * d["h_dia"]
    z_dir = gp_Dir(0.0, 0.0, 1.0)
    for i in range(spec.num_bolts):
        ang = (2.0 * math.pi * i) / spec.num_bolts
        hx, hy = r_bcd * math.cos(ang), r_bcd * math.sin(ang)
        builder.Add(
            holes_comp,
            BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(hx, hy, -1.0), z_dir), r_hole, t_f + 2.0).Shape(),
        )
        builder.Add(
            holes_comp,
            BRepPrimAPI_MakeCylinder(
                gp_Ax2(gp_Pnt(hx, hy, l_tot - t_f - 1.0), z_dir), r_hole, t_f + 2.0
            ).Shape(),
        )

    cut_op = BRepAlgoAPI_Cut(base_solid, holes_comp)
    cut_op.Build()
    if not cut_op.IsDone():
        raise RuntimeError("BRepAlgoAPI_Cut failed for UHV flange bolt holes")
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

    return OCCUHVChamberResult(
        shape=shape,
        valid=valid,
        solid_volume_mm3=vol_mm3,
        bbox_mm=bbox,
        total_bolt_holes=2 * spec.num_bolts,
        analysis=analysis,
        step_path=written_step,
    )
