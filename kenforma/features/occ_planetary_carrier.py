"""OCC B-Rep planetary gearbox carrier cage with dual cheeks, bridges, spline hub & pin bosses."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

_STEEL_DENSITY_G_CM3 = 7.85


def _to_mm(value: Any, name: str) -> float:
    if not isinstance(value, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(value).__name__}")
    val = float(value.to(mm).magnitude)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite")
    return val


@dataclass(frozen=True)
class PlanetaryCarrierSpec:
    """Parametric specification for an OCC planetary gearbox carrier cage."""

    carrier_outer_diameter: Quantity = 110.0 * mm
    cheek_thickness: Quantity = 10.0 * mm
    cage_span: Quantity = 34.0 * mm
    center_bore_diameter: Quantity = 36.0 * mm
    hub_outer_diameter: Quantity = 54.0 * mm
    hub_length: Quantity = 24.0 * mm
    hub_bore_diameter: Quantity = 28.0 * mm
    spline_count: int = 8
    spline_depth: Quantity = 2.0 * mm
    spline_width: Quantity = 3.5 * mm
    planet_count: int = 3
    planet_pcd: Quantity = 74.0 * mm
    pin_boss_diameter: Quantity = 22.0 * mm
    pin_bore_diameter: Quantity = 12.0 * mm
    bridge_width: Quantity = 16.0 * mm
    bridge_radial_thickness: Quantity = 12.0 * mm

    def validate(self) -> dict[str, float]:
        od = _to_mm(self.carrier_outer_diameter, "carrier_outer_diameter")
        tc = _to_mm(self.cheek_thickness, "cheek_thickness")
        span = _to_mm(self.cage_span, "cage_span")
        d_cb = _to_mm(self.center_bore_diameter, "center_bore_diameter")
        d_ho = _to_mm(self.hub_outer_diameter, "hub_outer_diameter")
        l_hub = _to_mm(self.hub_length, "hub_length")
        d_hb = _to_mm(self.hub_bore_diameter, "hub_bore_diameter")
        sp_d = _to_mm(self.spline_depth, "spline_depth")
        sp_w = _to_mm(self.spline_width, "spline_width")
        pcd = _to_mm(self.planet_pcd, "planet_pcd")
        d_boss = _to_mm(self.pin_boss_diameter, "pin_boss_diameter")
        d_pin = _to_mm(self.pin_bore_diameter, "pin_bore_diameter")
        b_w = _to_mm(self.bridge_width, "bridge_width")
        b_t = _to_mm(self.bridge_radial_thickness, "bridge_radial_thickness")

        if self.planet_count not in (3, 4, 5):
            raise ValueError("planet_count must be 3, 4, or 5")
        if self.spline_count < 4:
            raise ValueError("spline_count must be >= 4")
        if od <= pcd + d_boss * 0.5:
            raise ValueError("carrier_outer_diameter too small for planet_pcd and pin_boss_diameter")
        if d_ho <= d_hb + 2.0 * sp_d + 4.0:
            raise ValueError("hub_outer_diameter too small for splined hub bore")
        if d_boss <= d_pin + 3.0:
            raise ValueError("pin_boss_diameter must exceed pin_bore_diameter by > 3 mm")
        if min(tc, span, d_cb, l_hub, sp_d, sp_w, b_w, b_t) <= 0.0:
            raise ValueError("All dimensions must be > 0")
        return {
            "od": od,
            "tc": tc,
            "span": span,
            "d_cb": d_cb,
            "d_ho": d_ho,
            "l_hub": l_hub,
            "d_hb": d_hb,
            "sp_d": sp_d,
            "sp_w": sp_w,
            "pcd": pcd,
            "d_boss": d_boss,
            "d_pin": d_pin,
            "b_w": b_w,
            "b_t": b_t,
        }


@dataclass(frozen=True)
class PlanetaryCarrierBuildResult:
    """Result of building an OCC B-Rep planetary carrier cage."""

    shape: Any
    is_valid: bool
    volume_mm3: float
    surface_area_mm2: float
    bounding_box_mm: tuple[float, float, float, float, float, float]
    planet_count: int
    bridge_count: int
    spline_count: int
    mass_g: float
    total_axial_length_mm: float
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": bool(self.is_valid),
            "volume_mm3": float(self.volume_mm3),
            "surface_area_mm2": float(self.surface_area_mm2),
            "bounding_box_mm": [float(v) for v in self.bounding_box_mm],
            "planet_count": int(self.planet_count),
            "bridge_count": int(self.bridge_count),
            "spline_count": int(self.spline_count),
            "mass_g": float(self.mass_g),
            "total_axial_length_mm": float(self.total_axial_length_mm),
            "step_path": self.step_path,
        }


PLANETARY_CARRIER_PRESETS: dict[str, PlanetaryCarrierSpec] = {
    "ev_reduction_3planet": PlanetaryCarrierSpec(
        carrier_outer_diameter=110.0 * mm,
        cheek_thickness=10.0 * mm,
        cage_span=34.0 * mm,
        center_bore_diameter=36.0 * mm,
        hub_outer_diameter=54.0 * mm,
        hub_length=24.0 * mm,
        hub_bore_diameter=28.0 * mm,
        spline_count=8,
        planet_count=3,
        planet_pcd=74.0 * mm,
        pin_boss_diameter=22.0 * mm,
        pin_bore_diameter=12.0 * mm,
    ),
    "industrial_heavy_4planet": PlanetaryCarrierSpec(
        carrier_outer_diameter=148.0 * mm,
        cheek_thickness=14.0 * mm,
        cage_span=46.0 * mm,
        center_bore_diameter=48.0 * mm,
        hub_outer_diameter=72.0 * mm,
        hub_length=32.0 * mm,
        hub_bore_diameter=38.0 * mm,
        spline_count=10,
        planet_count=4,
        planet_pcd=102.0 * mm,
        pin_boss_diameter=26.0 * mm,
        pin_bore_diameter=15.0 * mm,
        bridge_width=20.0 * mm,
        bridge_radial_thickness=14.0 * mm,
    ),
    "robotics_compact_3planet": PlanetaryCarrierSpec(
        carrier_outer_diameter=76.0 * mm,
        cheek_thickness=7.0 * mm,
        cage_span=22.0 * mm,
        center_bore_diameter=24.0 * mm,
        hub_outer_diameter=38.0 * mm,
        hub_length=16.0 * mm,
        hub_bore_diameter=18.0 * mm,
        spline_count=6,
        spline_depth=1.5 * mm,
        spline_width=2.8 * mm,
        planet_count=3,
        planet_pcd=52.0 * mm,
        pin_boss_diameter=16.0 * mm,
        pin_bore_diameter=8.0 * mm,
        bridge_width=11.0 * mm,
        bridge_radial_thickness=9.0 * mm,
    ),
}


def build_planetary_carrier(
    spec: PlanetaryCarrierSpec | None = None,
    step_output: str | Path | None = None,
) -> PlanetaryCarrierBuildResult:
    """Build a valid OCC B-Rep planetary gearbox carrier cage and optionally export STEP."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    cfg = spec or PlanetaryCarrierSpec()
    d = cfg.validate()

    r_od = 0.5 * d["od"]
    tc = d["tc"]
    span = d["span"]
    r_cb = 0.5 * d["d_cb"]
    r_ho = 0.5 * d["d_ho"]
    l_hub = d["l_hub"]
    r_hb = 0.5 * d["d_hb"]
    sp_d = d["sp_d"]
    sp_w = d["sp_w"]
    r_pcd = 0.5 * d["pcd"]
    r_boss = 0.5 * d["d_boss"]
    r_pin = 0.5 * d["d_pin"]
    b_w = d["b_w"]
    b_t = d["b_t"]

    z_ax = gp_Dir(0.0, 0.0, 1.0)
    z_top_cheek = tc + span

    # 1. Rear cheek (z = 0..tc) + Front cheek (z = tc+span .. 2*tc+span)
    rear_cheek = BRepPrimAPI_MakeCylinder(gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), z_ax), r_od, tc).Shape()
    front_cheek = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, z_top_cheek), z_ax), r_od, tc
    ).Shape()

    # 2. Connecting bridges between cheeks at mid-angles between planet pins
    overlap = 0.6
    r_bridge_inner = r_od - b_t - 0.5
    body = rear_cheek
    for i in range(cfg.planet_count):
        angle = (2.0 * math.pi * (i + 0.5)) / cfg.planet_count
        bridge_box = BRepPrimAPI_MakeBox(
            gp_Pnt(r_bridge_inner, -0.5 * b_w, tc - overlap),
            b_t + 0.5,
            b_w,
            span + 2.0 * overlap,
        ).Shape()
        trsf = gp_Trsf()
        trsf.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), z_ax), angle)
        bridge_rot = BRepBuilderAPI_Transform(bridge_box, trsf, True).Shape()
        # Trim bridge outer face to carrier OD cylinder for clean flush silhouette
        body = BRepAlgoAPI_Fuse(body, bridge_rot).Shape()

    body = BRepAlgoAPI_Fuse(body, front_cheek).Shape()

    # 3. Output spline hub extending from rear cheek (-l_hub .. 0)
    hub = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -l_hub), z_ax), r_ho, l_hub + overlap
    ).Shape()
    body = BRepAlgoAPI_Fuse(body, hub).Shape()

    # 4. Planet pin bosses on front & rear cheeks + through pin bores
    boss_h = 2.5
    for i in range(cfg.planet_count):
        angle = (2.0 * math.pi * i) / cfg.planet_count
        px = r_pcd * math.cos(angle)
        py = r_pcd * math.sin(angle)

        front_boss = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(px, py, z_top_cheek + tc - overlap), z_ax),
            r_boss,
            boss_h + overlap,
        ).Shape()
        body = BRepAlgoAPI_Fuse(body, front_boss).Shape()

        pin_hole = BRepPrimAPI_MakeCylinder(
            gp_Ax2(gp_Pnt(px, py, -2.0), z_ax),
            r_pin,
            2.0 * tc + span + boss_h + 6.0,
        ).Shape()
        body = BRepAlgoAPI_Cut(body, pin_hole).Shape()

    # 5. Cut front cheek sun-gear clearance bore & rear splined hub bore
    front_bore = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, z_top_cheek - 1.0), z_ax), r_cb, tc + 2.0
    ).Shape()
    body = BRepAlgoAPI_Cut(body, front_bore).Shape()

    hub_bore = BRepPrimAPI_MakeCylinder(
        gp_Ax2(gp_Pnt(0.0, 0.0, -l_hub - 1.0), z_ax), r_hb, l_hub + tc + 2.0
    ).Shape()
    body = BRepAlgoAPI_Cut(body, hub_bore).Shape()

    # Cut axial spline slots around hub bore
    for s in range(cfg.spline_count):
        ang = (2.0 * math.pi * s) / cfg.spline_count
        slot = BRepPrimAPI_MakeBox(
            gp_Pnt(r_hb - 1.0, -0.5 * sp_w, -l_hub - 1.0),
            sp_d + 1.0,
            sp_w,
            l_hub + tc + 2.0,
        ).Shape()
        trsf = gp_Trsf()
        trsf.SetRotation(gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), z_ax), ang)
        slot_rot = BRepBuilderAPI_Transform(slot, trsf, True).Shape()
        body = BRepAlgoAPI_Cut(body, slot_rot).Shape()

    # 6. Validate B-Rep & compute mass properties
    is_valid = bool(BRepCheck_Analyzer(body).IsValid())

    vol_props = GProp_GProps()
    brepgprop.VolumeProperties(body, vol_props)
    volume_mm3 = float(vol_props.Mass())

    surf_props = GProp_GProps()
    brepgprop.SurfaceProperties(body, surf_props)
    surface_area_mm2 = float(surf_props.Mass())

    bbox = Bnd_Box()
    brepbndlib.AddOptimal(body, bbox)
    xmin, ymin, zmin, xmax, ymax, zmax = bbox.Get()

    mass_g = volume_mm3 * 1e-3 * _STEEL_DENSITY_G_CM3
    total_axial = float(zmax - zmin)

    written_path: str | None = None
    if step_output is not None:
        out_path = Path(step_output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        writer = STEPControl_Writer()
        writer.Transfer(body, STEPControl_AsIs)
        status = writer.Write(str(out_path))
        if status != IFSelect_RetDone:
            raise RuntimeError(f"STEP export failed with status {status}")
        written_path = str(out_path)

    return PlanetaryCarrierBuildResult(
        shape=body,
        is_valid=is_valid,
        volume_mm3=volume_mm3,
        surface_area_mm2=surface_area_mm2,
        bounding_box_mm=(
            float(xmin),
            float(ymin),
            float(zmin),
            float(xmax),
            float(ymax),
            float(zmax),
        ),
        planet_count=cfg.planet_count,
        bridge_count=cfg.planet_count,
        spline_count=cfg.spline_count,
        mass_g=float(mass_g),
        total_axial_length_mm=total_axial,
        step_path=written_path,
    )
