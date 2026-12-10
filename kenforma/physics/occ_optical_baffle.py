"""OCC Satellite Star-Tracker Optical Baffle & Stray-Light Vane Builder.

Pure-Python stray-light engineering (zero OCC/PyQt6/OpenGL at import):
- Sun-exclusion angle vs field-of-view half-angle direct-ray length check.
- Classic Smith/Breault iterative knife-edge vane spacing guaranteeing zero
  single-scatter wall-to-aperture sightlines without vignetting the FOV cone.
- Point Source Transmittance (PST) stray-light attenuation estimate, exact
  analytical shroud + vane volumes & baffle mass.

Lazy OCC B-Rep builder (`build_optical_baffle_occ`):
- Revolved tapered outer conical shroud + internal knife-edge baffle vane rings
  compound validated with `BRepCheck_Analyzer`, volume, bbox & STEP export.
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
class OpticalBaffleSpec:
    """Parametric star-tracker optical baffle & knife-edge vane specification."""

    aperture_diameter: Quantity = 40.0 * mm
    fov_half_angle_deg: float = 10.0
    sun_exclusion_angle_deg: float = 35.0
    baffle_length: Quantity = 140.0 * mm
    outer_wall_thickness: Quantity = 2.5 * mm
    vane_thickness: Quantity = 1.2 * mm
    outer_wall_clearance: Quantity = 12.0 * mm
    surface_reflectivity: float = 0.015
    material_density_kg_m3: float = 2700.0
    max_vanes: int = 10


@dataclass(frozen=True)
class BaffleVaneSpec:
    """Geometry of a single internal knife-edge stray-light vane."""

    index: int
    z_mm: float
    inner_aperture_diameter_mm: float
    outer_diameter_mm: float
    radial_depth_mm: float
    thickness_mm: float
    volume_mm3: float

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class OpticalBaffleResult:
    """Stray-light exclusion, vane layout, PST attenuation & mass summary."""

    aperture_diameter_mm: float
    fov_half_angle_deg: float
    sun_exclusion_angle_deg: float
    baffle_length_mm: float
    min_direct_exclusion_length_mm: float
    blocks_direct_sun: bool
    front_aperture_diameter_mm: float
    front_outer_diameter_mm: float
    rear_outer_diameter_mm: float
    vane_count: int
    vanes: tuple[BaffleVaneSpec, ...]
    min_bounces_to_aperture: int
    pst_estimate: float
    pst_log10: float
    shroud_volume_mm3: float
    vanes_volume_mm3: float
    total_volume_mm3: float
    baffle_mass_g: float

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["vanes"] = [v.to_dict() for v in self.vanes]
        return data


def _validate_baffle(spec: OpticalBaffleSpec) -> dict[str, float]:
    d0 = _length_mm(spec.aperture_diameter, "aperture_diameter")
    length = _length_mm(spec.baffle_length, "baffle_length")
    t_wall = _length_mm(spec.outer_wall_thickness, "outer_wall_thickness")
    t_vane = _length_mm(spec.vane_thickness, "vane_thickness")
    c_wall = _length_mm(spec.outer_wall_clearance, "outer_wall_clearance")

    fov = _positive(spec.fov_half_angle_deg, "fov_half_angle_deg")
    sun = _positive(spec.sun_exclusion_angle_deg, "sun_exclusion_angle_deg")
    if fov >= 75.0 or sun >= 85.0:
        raise ValueError("fov_half_angle_deg must be < 75 deg and sun_exclusion_angle_deg < 85 deg")
    if sun <= fov:
        raise ValueError(
            f"sun_exclusion_angle_deg ({sun}) must strictly exceed fov_half_angle_deg ({fov})"
        )
    refl = _positive(spec.surface_reflectivity, "surface_reflectivity")
    if refl >= 1.0:
        raise ValueError(f"surface_reflectivity must be < 1.0, got {refl!r}")
    rho = _positive(spec.material_density_kg_m3, "material_density_kg_m3")
    if isinstance(spec.max_vanes, bool) or not isinstance(spec.max_vanes, int) or spec.max_vanes < 1:
        raise ValueError(f"max_vanes must be an int >= 1, got {spec.max_vanes!r}")

    return {
        "d0": d0,
        "r0": 0.5 * d0,
        "length": length,
        "t_wall": t_wall,
        "t_vane": t_vane,
        "c_wall": c_wall,
        "fov_deg": fov,
        "sun_deg": sun,
        "tan_fov": math.tan(math.radians(fov)),
        "tan_sun": math.tan(math.radians(sun)),
        "refl": refl,
        "rho": rho,
    }


def _frustum_volume(r_bot: float, r_top: float, height: float) -> float:
    return (math.pi * height / 3.0) * (r_bot * r_bot + r_bot * r_top + r_top * r_top)


def analyze_optical_baffle(spec: OpticalBaffleSpec) -> OpticalBaffleResult:
    """Compute direct sun exclusion, Smith/Breault knife-edge vane layout, PST & mass."""
    d = _validate_baffle(spec)
    r0, length, c_wall, t_wall, t_vane = d["r0"], d["length"], d["c_wall"], d["t_wall"], d["t_vane"]
    tan_fov, tan_sun = d["tan_fov"], d["tan_sun"]

    # Minimum baffle length so a sun ray from front upper FOV lip misses opposite aperture edge
    l_direct = d["d0"] / (tan_sun - tan_fov)
    blocks_direct = bool(length >= l_direct)

    # Iterative backward knife-edge vane spacing: z_i = z_{i+1} * (2*r0 / (2*r0 + c_wall))
    ratio = (2.0 * r0) / (2.0 * r0 + c_wall)
    z_positions: list[float] = []
    z_curr = length - 0.5 * t_vane
    z_min_clear = max(2.5 * t_vane, 4.0)
    while len(z_positions) < spec.max_vanes and z_curr >= z_min_clear:
        z_positions.append(z_curr)
        z_next = z_curr * ratio
        if (z_curr - z_next) < 3.0 * t_vane:
            break
        z_curr = z_next

    z_positions.sort()
    vanes: list[BaffleVaneSpec] = []
    for idx, z_v in enumerate(z_positions, start=1):
        r_in = r0 + z_v * tan_fov
        r_out = r_in + c_wall
        vol_v = math.pi * (r_out * r_out - r_in * r_in) * t_vane
        vanes.append(
            BaffleVaneSpec(
                index=idx,
                z_mm=z_v,
                inner_aperture_diameter_mm=2.0 * r_in,
                outer_diameter_mm=2.0 * r_out,
                radial_depth_mm=c_wall,
                thickness_mm=t_vane,
                volume_mm3=vol_v,
            )
        )

    # Tapered conical outer shroud volume
    r_in_0 = r0 + c_wall
    r_in_l = r0 + length * tan_fov + c_wall
    r_out_0 = r_in_0 + t_wall
    r_out_l = r_in_l + t_wall
    v_shroud = _frustum_volume(r_out_0, r_out_l, length) - _frustum_volume(r_in_0, r_in_l, length)
    v_vanes = sum(v.volume_mm3 for v in vanes)
    v_tot = v_shroud + v_vanes
    mass_g = (v_tot * 1e-9) * d["rho"] * 1000.0

    # Stray-light Point Source Transmittance (PST) estimate
    n_bounces = 2 if (blocks_direct and len(vanes) >= 2) else 1
    pst = ((d["refl"] / math.pi) ** n_bounces) * ((r0 / length) ** 2) / (1.0 + len(vanes))

    return OpticalBaffleResult(
        aperture_diameter_mm=d["d0"],
        fov_half_angle_deg=d["fov_deg"],
        sun_exclusion_angle_deg=d["sun_deg"],
        baffle_length_mm=length,
        min_direct_exclusion_length_mm=l_direct,
        blocks_direct_sun=blocks_direct,
        front_aperture_diameter_mm=2.0 * (r0 + length * tan_fov),
        front_outer_diameter_mm=2.0 * r_out_l,
        rear_outer_diameter_mm=2.0 * r_out_0,
        vane_count=len(vanes),
        vanes=tuple(vanes),
        min_bounces_to_aperture=n_bounces,
        pst_estimate=pst,
        pst_log10=math.log10(max(pst, 1e-30)),
        shroud_volume_mm3=v_shroud,
        vanes_volume_mm3=v_vanes,
        total_volume_mm3=v_tot,
        baffle_mass_g=mass_g,
    )


@dataclass(frozen=True)
class OCCOpticalBaffleResult:
    """Result of lazy OCC B-Rep optical baffle shroud + knife-edge vanes compound."""

    shape: Any
    valid: bool
    solid_count: int
    shroud_volume_mm3: float
    vanes_volume_mm3: float
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    analysis: OpticalBaffleResult
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "solid_count": self.solid_count,
            "shroud_volume_mm3": self.shroud_volume_mm3,
            "vanes_volume_mm3": self.vanes_volume_mm3,
            "total_volume_mm3": self.total_volume_mm3,
            "bbox_mm": list(self.bbox_mm),
            "step_path": self.step_path,
            "analysis": self.analysis.to_dict(),
        }


def build_optical_baffle_occ(
    spec: OpticalBaffleSpec,
    *,
    step_out: str | Path | None = None,
) -> OCCOpticalBaffleResult:
    """Build revolved tapered outer shroud + internal knife-edge vane rings compound."""
    analysis = analyze_optical_baffle(spec)
    d = _validate_baffle(spec)

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer
    from OCC.Core.TopoDS import TopoDS_Compound

    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    r_in_0 = d["r0"] + d["c_wall"]
    r_in_l = d["r0"] + d["length"] * d["tan_fov"] + d["c_wall"]
    r_out_0 = r_in_0 + d["t_wall"]
    r_out_l = r_in_l + d["t_wall"]

    poly_shroud = BRepBuilderAPI_MakePolygon(
        gp_Pnt(r_in_0, 0.0, 0.0),
        gp_Pnt(r_out_0, 0.0, 0.0),
        gp_Pnt(r_out_l, 0.0, d["length"]),
        gp_Pnt(r_in_l, 0.0, d["length"]),
        True,
    )
    shroud_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(poly_shroud.Wire()).Face(), z_axis).Shape()

    compound = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(compound)
    builder.Add(compound, shroud_solid)

    all_valid = bool(BRepCheck_Analyzer(shroud_solid).IsValid())
    p_sh = GProp_GProps()
    brepgprop.VolumeProperties(shroud_solid, p_sh)
    v_shroud = float(p_sh.Mass())

    v_vanes = 0.0
    for vane in analysis.vanes:
        r_in = 0.5 * vane.inner_aperture_diameter_mm
        r_out = 0.5 * vane.outer_diameter_mm
        z_lo = vane.z_mm - 0.5 * vane.thickness_mm
        z_hi = vane.z_mm + 0.5 * vane.thickness_mm
        poly_v = BRepBuilderAPI_MakePolygon(
            gp_Pnt(r_in, 0.0, z_lo),
            gp_Pnt(r_out, 0.0, z_lo),
            gp_Pnt(r_out, 0.0, z_hi),
            gp_Pnt(r_in, 0.0, z_hi),
            True,
        )
        v_solid = BRepPrimAPI_MakeRevol(BRepBuilderAPI_MakeFace(poly_v.Wire()).Face(), z_axis).Shape()
        if not BRepCheck_Analyzer(v_solid).IsValid():
            all_valid = False
        pv = GProp_GProps()
        brepgprop.VolumeProperties(v_solid, pv)
        v_vanes += float(pv.Mass())
        builder.Add(compound, v_solid)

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

    return OCCOpticalBaffleResult(
        shape=compound,
        valid=all_valid,
        solid_count=1 + len(analysis.vanes),
        shroud_volume_mm3=v_shroud,
        vanes_volume_mm3=v_vanes,
        total_volume_mm3=v_shroud + v_vanes,
        bbox_mm=bbox,
        analysis=analysis,
        step_path=written_step,
    )
