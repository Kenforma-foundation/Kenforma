"""OCC Parabolic Dish / Cassegrain Antenna Reflector & Feed-Strut Builder.

Pure-Python RF & structural sizing (zero OCC/PyQt6/OpenGL at import):
- Parabolic focal length f = (f/D)*D, dish depth d = D^2/(16*f), rim subtended
  angle, and exact paraboloid surface area.
- Aperture gain G_dBi = 10*log10(eta*(pi*D/lambda)^2), 3 dB beamwidth, and
  Ruze surface-RMS gain degradation exp(-(4*pi*sigma/lambda)^2).
- Wind drag force & pedestal overturning moment, plus exact Cavalieri dish
  shell, feed horn, and tripod strut volumes & mass.

Lazy OCC B-Rep builder (`build_parabolic_dish_occ`):
- Parametric 5-solid compound: revolved thin-walled parabolic reflector shell,
  central feed-horn cylinder at focal point, and 3 tripod feed struts, validated
  with `BRepCheck_Analyzer`, exact volume, bounding box & optional STEP export.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

SPEED_OF_LIGHT_M_S: float = 299_792_458.0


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
class ParabolicDishSpec:
    """Parametric parabolic dish reflector, feed horn & tripod strut specification."""

    dish_diameter: Quantity = 1200.0 * mm
    f_over_d: float = 0.40
    shell_thickness: Quantity = 4.0 * mm
    feed_diameter: Quantity = 70.0 * mm
    feed_length: Quantity = 90.0 * mm
    strut_diameter: Quantity = 12.0 * mm
    frequency_ghz: float = 12.0
    aperture_efficiency: float = 0.65
    surface_rms: Quantity = 0.25 * mm
    wind_speed_m_s: float = 30.0
    air_density_kg_m3: float = 1.225
    drag_coeff: float = 1.40
    pedestal_height: Quantity = 800.0 * mm
    material_density_kg_m3: float = 2700.0


@dataclass(frozen=True)
class ParabolicDishResult:
    """RF gain, Ruze degradation, beamwidth, wind load & volume summary."""

    dish_diameter_mm: float
    f_over_d: float
    focal_length_mm: float
    dish_depth_mm: float
    rim_half_angle_deg: float
    paraboloid_surface_area_m2: float
    frequency_ghz: float
    wavelength_mm: float
    ideal_gain_dbi: float
    ruze_efficiency: float
    ruze_loss_db: float
    net_gain_dbi: float
    beamwidth_3db_deg: float
    wind_drag_force_n: float
    wind_overturning_moment_nm: float
    strut_length_mm: float
    analytical_dish_volume_mm3: float
    analytical_feed_volume_mm3: float
    analytical_struts_volume_mm3: float
    analytical_total_volume_mm3: float
    estimated_mass_kg: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _validate_dish(spec: ParabolicDishSpec) -> dict[str, float]:
    diam = _length_mm(spec.dish_diameter, "dish_diameter")
    t_sh = _length_mm(spec.shell_thickness, "shell_thickness")
    f_dia = _length_mm(spec.feed_diameter, "feed_diameter")
    f_len = _length_mm(spec.feed_length, "feed_length")
    s_dia = _length_mm(spec.strut_diameter, "strut_diameter")
    rms = _length_mm(spec.surface_rms, "surface_rms")
    ped_h = _length_mm(spec.pedestal_height, "pedestal_height")

    fd = _positive(spec.f_over_d, "f_over_d")
    if not (0.20 <= fd <= 1.20):
        raise ValueError(f"f_over_d must be in [0.20, 1.20], got {fd!r}")
    if f_dia >= 0.4 * diam:
        raise ValueError("feed_diameter must be < 0.4 * dish_diameter to avoid excessive blockage")
    eff = _positive(spec.aperture_efficiency, "aperture_efficiency")
    if eff > 1.0:
        raise ValueError(f"aperture_efficiency must be <= 1.0, got {eff!r}")

    return {
        "diam": diam,
        "radius": 0.5 * diam,
        "fd": fd,
        "focal": fd * diam,
        "t_sh": t_sh,
        "f_dia": f_dia,
        "f_len": f_len,
        "s_dia": s_dia,
        "rms": rms,
        "ped_h": ped_h,
        "freq_ghz": _positive(spec.frequency_ghz, "frequency_ghz"),
        "eff": eff,
        "v_wind": _non_negative(spec.wind_speed_m_s, "wind_speed_m_s"),
        "rho_air": _positive(spec.air_density_kg_m3, "air_density_kg_m3"),
        "cd": _positive(spec.drag_coeff, "drag_coeff"),
        "rho_mat": _positive(spec.material_density_kg_m3, "material_density_kg_m3"),
    }


def analyze_parabolic_dish(spec: ParabolicDishSpec) -> ParabolicDishResult:
    """Compute parabolic reflector RF gain, Ruze loss, beamwidth, wind load & volumes."""
    d = _validate_dish(spec)
    diam, r_dish, focal = d["diam"], d["radius"], d["focal"]
    depth = (diam * diam) / (16.0 * focal)
    rim_half_deg = math.degrees(2.0 * math.atan(diam / (4.0 * focal)))

    # Exact paraboloid surface area
    s_area_mm2 = (8.0 * math.pi * focal * focal / 3.0) * (
        ((1.0 + (diam * diam) / (16.0 * focal * focal)) ** 1.5) - 1.0
    )

    # RF gain, Ruze surface-RMS degradation & 3 dB beamwidth
    wl_mm = (SPEED_OF_LIGHT_M_S / (d["freq_ghz"] * 1e9)) * 1000.0
    g_ideal_lin = d["eff"] * ((math.pi * diam / wl_mm) ** 2)
    g_ideal_dbi = 10.0 * math.log10(g_ideal_lin)
    ruze_eff = math.exp(-((4.0 * math.pi * d["rms"] / wl_mm) ** 2))
    ruze_loss_db = -10.0 * math.log10(max(ruze_eff, 1e-30))
    g_net_dbi = g_ideal_dbi - ruze_loss_db
    bw_3db_deg = 70.0 * (wl_mm / diam)

    # Wind drag force & pedestal overturning moment
    a_proj_m2 = 0.25 * math.pi * ((diam * 1e-3) ** 2)
    f_drag_n = 0.5 * d["rho_air"] * (d["v_wind"] ** 2) * d["cd"] * a_proj_m2
    m_wind_nm = f_drag_n * (d["ped_h"] * 1e-3)

    # Exact analytical solid volumes (Cavalieri theorem for constant axial thickness shell)
    v_dish = math.pi * r_dish * r_dish * d["t_sh"]
    v_feed = 0.25 * math.pi * (d["f_dia"] ** 2) * d["f_len"]
    r_att = 0.85 * r_dish
    z_att = (r_att * r_att) / (4.0 * focal)
    r_feed_att = 0.5 * d["f_dia"]
    l_strut = math.hypot(r_att - r_feed_att, focal - z_att)
    v_struts = 3.0 * 0.25 * math.pi * (d["s_dia"] ** 2) * l_strut
    v_total = v_dish + v_feed + v_struts
    mass_kg = (v_total * 1e-9) * d["rho_mat"]

    return ParabolicDishResult(
        dish_diameter_mm=diam,
        f_over_d=d["fd"],
        focal_length_mm=focal,
        dish_depth_mm=depth,
        rim_half_angle_deg=rim_half_deg,
        paraboloid_surface_area_m2=s_area_mm2 * 1e-6,
        frequency_ghz=d["freq_ghz"],
        wavelength_mm=wl_mm,
        ideal_gain_dbi=g_ideal_dbi,
        ruze_efficiency=ruze_eff,
        ruze_loss_db=ruze_loss_db,
        net_gain_dbi=g_net_dbi,
        beamwidth_3db_deg=bw_3db_deg,
        wind_drag_force_n=f_drag_n,
        wind_overturning_moment_nm=m_wind_nm,
        strut_length_mm=l_strut,
        analytical_dish_volume_mm3=v_dish,
        analytical_feed_volume_mm3=v_feed,
        analytical_struts_volume_mm3=v_struts,
        analytical_total_volume_mm3=v_total,
        estimated_mass_kg=mass_kg,
    )


@dataclass(frozen=True)
class OCCParabolicDishResult:
    """Result of lazy OCC B-Rep parabolic dish + feed horn + tripod struts compound."""

    shape: Any
    valid: bool
    solid_count: int
    dish_volume_mm3: float
    feed_volume_mm3: float
    struts_volume_mm3: float
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    analysis: ParabolicDishResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_count": self.solid_count,
            "dish_volume_mm3": self.dish_volume_mm3,
            "feed_volume_mm3": self.feed_volume_mm3,
            "struts_volume_mm3": self.struts_volume_mm3,
            "total_volume_mm3": self.total_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "analysis": self.analysis.to_dict(),
        }


def build_parabolic_dish_occ(
    spec: ParabolicDishSpec,
    *,
    n_profile_samples: int = 24,
    step_out: str | Path | None = None,
) -> OCCParabolicDishResult:
    """Build revolved parabolic reflector shell + feed cylinder + 3 tripod struts."""
    if isinstance(n_profile_samples, bool) or not isinstance(n_profile_samples, int) or n_profile_samples < 6:
        raise ValueError(f"n_profile_samples must be an int >= 6, got {n_profile_samples!r}")
    analysis = analyze_parabolic_dish(spec)
    d = _validate_dish(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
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

    r_dish, focal, t_sh = d["radius"], d["focal"], d["t_sh"]
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))

    # 1. Revolved thin-walled parabolic dish shell (constant axial thickness t_sh)
    poly = BRepBuilderAPI_MakePolygon()
    for i in range(n_profile_samples + 1):
        r_i = r_dish * (i / n_profile_samples)
        z_i = (r_i * r_i) / (4.0 * focal)
        poly.Add(gp_Pnt(r_i, 0.0, z_i))
    for i in range(n_profile_samples, -1, -1):
        r_i = r_dish * (i / n_profile_samples)
        z_i = (r_i * r_i) / (4.0 * focal) - t_sh
        poly.Add(gp_Pnt(r_i, 0.0, z_i))
    poly.Close()
    dish_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(poly.Wire()).Face(), z_axis).Shape()

    # 2. Central feed horn cylinder at focal plane
    feed_solid = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, focal - 0.5 * d["f_len"]), gp_Dir(0.0, 0.0, 1.0)),
        0.5 * d["f_dia"],
        d["f_len"],
    ).Shape()

    # 3. Three tripod feed struts at 0, 120, 240 deg
    r_att = 0.85 * r_dish
    z_att = (r_att * r_att) / (4.0 * focal)
    r_f_att = 0.5 * d["f_dia"]
    l_strut = analysis.strut_length_mm
    strut_solids: list[Any] = []
    for k in range(3):
        ang = math.radians(120.0 * k)
        ca, sa = math.cos(ang), math.sin(ang)
        p0 = (r_att * ca, r_att * sa, z_att)
        p1 = (r_f_att * ca, r_f_att * sa, focal)
        dx, dy, dz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
        strut = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(*p0), gp_Dir(dx, dy, dz)), 0.5 * d["s_dia"], l_strut
        ).Shape()
        strut_solids.append(strut)

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    all_valid = bool(BRepCheck_Analyzer(dish_solid).IsValid() and BRepCheck_Analyzer(feed_solid).IsValid())
    builder.Add(compound, dish_solid)
    builder.Add(compound, feed_solid)

    p_d, p_f = GProp_GProps(), GProp_GProps()
    brepgprop.VolumeProperties(dish_solid, p_d)
    brepgprop.VolumeProperties(feed_solid, p_f)
    v_dish, v_feed = float(p_d.Mass()), float(p_f.Mass())

    v_struts = 0.0
    for st in strut_solids:
        if not BRepCheck_Analyzer(st).IsValid():
            all_valid = False
        ps = GProp_GProps()
        brepgprop.VolumeProperties(st, ps)
        v_struts += float(ps.Mass())
        builder.Add(compound, st)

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

    return OCCParabolicDishResult(
        shape=compound,
        valid=all_valid,
        solid_count=5,
        dish_volume_mm3=v_dish,
        feed_volume_mm3=v_feed,
        struts_volume_mm3=v_struts,
        total_volume_mm3=v_dish + v_feed + v_struts,
        bbox_mm=bbox,
        analysis=analysis,
        step_path=written_step,
    )
