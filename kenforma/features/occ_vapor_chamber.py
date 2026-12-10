"""OCC B-Rep vapor-chamber and finned cold-plate heat spreader builder."""

from __future__ import annotations

from dataclasses import dataclass
import math
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

_COPPER_DENSITY_G_CM3 = 8.96
_ALUMINUM_DENSITY_G_CM3 = 2.70


def _to_mm(value: Any, name: str) -> float:
    if not isinstance(value, Quantity):
        raise TypeError(f"{name} must be a Pint length Quantity, got {type(value).__name__}")
    val = float(value.to(mm).magnitude)
    if not math.isfinite(val):
        raise ValueError(f"{name} must be finite")
    return val


@dataclass(frozen=True)
class VaporChamberSpec:
    """Parametric specification for an OCC vapor-chamber finned cold plate."""

    length_x: Quantity = 120.0 * mm
    width_y: Quantity = 80.0 * mm
    base_thickness: Quantity = 8.0 * mm
    wall_thickness: Quantity = 4.0 * mm
    cavity_height: Quantity = 4.0 * mm
    fin_count: int = 12
    fin_height: Quantity = 18.0 * mm
    fin_thickness: Quantity = 2.0 * mm
    pillar_rows: int = 2
    pillar_cols: int = 3
    pillar_diameter: Quantity = 4.0 * mm
    standoff_diameter: Quantity = 10.0 * mm
    standoff_height: Quantity = 6.0 * mm
    bolt_hole_diameter: Quantity = 4.2 * mm
    material: str = "copper"

    def validate(self) -> dict[str, float]:
        lx = _to_mm(self.length_x, "length_x")
        wy = _to_mm(self.width_y, "width_y")
        tb = _to_mm(self.base_thickness, "base_thickness")
        tw = _to_mm(self.wall_thickness, "wall_thickness")
        hc = _to_mm(self.cavity_height, "cavity_height")
        hf = _to_mm(self.fin_height, "fin_height")
        tf = _to_mm(self.fin_thickness, "fin_thickness")
        dp = _to_mm(self.pillar_diameter, "pillar_diameter")
        ds = _to_mm(self.standoff_diameter, "standoff_diameter")
        hs = _to_mm(self.standoff_height, "standoff_height")
        db = _to_mm(self.bolt_hole_diameter, "bolt_hole_diameter")

        if lx <= 2.0 * tw + 10.0 or wy <= 2.0 * tw + 10.0:
            raise ValueError("Plate dimensions too small for wall_thickness")
        if tb <= hc + 1.0:
            raise ValueError("base_thickness must exceed cavity_height by at least 1 mm")
        if self.fin_count < 2:
            raise ValueError("fin_count must be >= 2")
        if tf <= 0.0 or hf <= 0.0:
            raise ValueError("fin_thickness and fin_height must be > 0")
        if self.fin_count * tf >= lx - 2.0 * tw:
            raise ValueError("Fins exceed available plate length")
        if self.pillar_rows < 1 or self.pillar_cols < 1:
            raise ValueError("pillar_rows and pillar_cols must be >= 1")
        if dp <= 0.0 or ds <= db + 1.0 or db <= 0.0 or hs <= 0.0:
            raise ValueError("Invalid pillar or standoff dimensions")
        if self.material not in ("copper", "aluminum"):
            raise ValueError("material must be 'copper' or 'aluminum'")

        return {
            "lx": lx,
            "wy": wy,
            "tb": tb,
            "tw": tw,
            "hc": hc,
            "hf": hf,
            "tf": tf,
            "dp": dp,
            "ds": ds,
            "hs": hs,
            "db": db,
        }


@dataclass(frozen=True)
class VaporChamberBuildResult:
    """Result of building an OCC B-Rep vapor-chamber cold plate."""

    shape: Any
    is_valid: bool
    volume_mm3: float
    surface_area_mm2: float
    bounding_box_mm: tuple[float, float, float, float, float, float]
    fin_count: int
    pillar_count: int
    standoff_count: int
    mass_g: float
    fin_surface_area_mm2: float
    cavity_volume_mm3: float
    step_path: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": bool(self.is_valid),
            "volume_mm3": float(self.volume_mm3),
            "surface_area_mm2": float(self.surface_area_mm2),
            "bounding_box_mm": [float(v) for v in self.bounding_box_mm],
            "fin_count": int(self.fin_count),
            "pillar_count": int(self.pillar_count),
            "standoff_count": int(self.standoff_count),
            "mass_g": float(self.mass_g),
            "fin_surface_area_mm2": float(self.fin_surface_area_mm2),
            "cavity_volume_mm3": float(self.cavity_volume_mm3),
            "step_path": self.step_path,
        }


VAPOR_CHAMBER_PRESETS: dict[str, VaporChamberSpec] = {
    "gpu_cold_plate": VaporChamberSpec(
        length_x=120.0 * mm,
        width_y=80.0 * mm,
        base_thickness=8.0 * mm,
        wall_thickness=4.0 * mm,
        cavity_height=4.0 * mm,
        fin_count=12,
        fin_height=18.0 * mm,
        fin_thickness=2.0 * mm,
        pillar_rows=2,
        pillar_cols=3,
        pillar_diameter=4.0 * mm,
        standoff_diameter=10.0 * mm,
        standoff_height=6.0 * mm,
        bolt_hole_diameter=4.2 * mm,
        material="copper",
    ),
    "aerospace_avionics": VaporChamberSpec(
        length_x=150.0 * mm,
        width_y=100.0 * mm,
        base_thickness=10.0 * mm,
        wall_thickness=5.0 * mm,
        cavity_height=5.0 * mm,
        fin_count=14,
        fin_height=22.0 * mm,
        fin_thickness=2.2 * mm,
        pillar_rows=3,
        pillar_cols=4,
        pillar_diameter=4.5 * mm,
        standoff_diameter=12.0 * mm,
        standoff_height=8.0 * mm,
        bolt_hole_diameter=5.2 * mm,
        material="aluminum",
    ),
    "compact_soc": VaporChamberSpec(
        length_x=70.0 * mm,
        width_y=60.0 * mm,
        base_thickness=6.0 * mm,
        wall_thickness=3.5 * mm,
        cavity_height=3.0 * mm,
        fin_count=8,
        fin_height=12.0 * mm,
        fin_thickness=1.8 * mm,
        pillar_rows=2,
        pillar_cols=2,
        pillar_diameter=3.5 * mm,
        standoff_diameter=8.0 * mm,
        standoff_height=4.5 * mm,
        bolt_hole_diameter=3.2 * mm,
        material="copper",
    ),
}


def build_vapor_chamber(
    spec: VaporChamberSpec | None = None,
    step_output: str | Path | None = None,
) -> VaporChamberBuildResult:
    """Build a valid OCC B-Rep vapor-chamber cold plate with fins, cavity, pillars & standoffs."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    cfg = spec or VaporChamberSpec()
    d = cfg.validate()

    lx = d["lx"]
    wy = d["wy"]
    tb = d["tb"]
    tw = d["tw"]
    hc = d["hc"]
    hf = d["hf"]
    tf = d["tf"]
    dp = d["dp"]
    ds = d["ds"]
    hs = d["hs"]
    db = d["db"]

    # 1. Base cold plate
    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), lx, wy, tb).Shape()

    # 2. Internal vapor cavity (hollowed pocket centered vertically in base)
    z_cav = 0.5 * (tb - hc)
    cav_lx = lx - 2.0 * tw
    cav_wy = wy - 2.0 * tw
    cavity_box = BRepPrimAPI_MakeBox(gp_Pnt(tw, tw, z_cav), cav_lx, cav_wy, hc).Shape()
    body = BRepAlgoAPI_Cut(base, cavity_box).Shape()

    # 3. Internal wick/support pillars spanning the cavity (overlap 0.5 mm into roof & floor)
    pillar_overlap = 0.4
    pillar_h = hc + 2.0 * pillar_overlap
    pillar_z = z_cav - pillar_overlap
    pillar_count = cfg.pillar_rows * cfg.pillar_cols
    for r in range(cfg.pillar_rows):
        py = tw + cav_wy * (r + 1.0) / (cfg.pillar_rows + 1.0)
        for c in range(cfg.pillar_cols):
            px = tw + cav_lx * (c + 1.0) / (cfg.pillar_cols + 1.0)
            ax = gp_Ax2(gp_Pnt(px, py, pillar_z), gp_Dir(0.0, 0.0, 1.0))
            cyl = BRepPrimAPI_MakeCylinder(ax, 0.5 * dp, pillar_h).Shape()
            body = BRepAlgoAPI_Fuse(body, cyl).Shape()

    # 4. Top fin array along X, spanning Y inside standoff margins
    fin_margin_x = tw + 0.5 * ds + 2.0
    if fin_margin_x * 2.0 >= lx - cfg.fin_count * tf:
        fin_margin_x = tw
    usable_x = lx - 2.0 * fin_margin_x - tf
    pitch_x = usable_x / max(1, cfg.fin_count - 1)
    fin_overlap = 0.5
    for i in range(cfg.fin_count):
        fx = fin_margin_x + i * pitch_x
        fin = BRepPrimAPI_MakeBox(
            gp_Pnt(fx, tw, tb - fin_overlap),
            tf,
            wy - 2.0 * tw,
            hf + fin_overlap,
        ).Shape()
        body = BRepAlgoAPI_Fuse(body, fin).Shape()

    # 5. Four corner mounting standoffs on underside (-Z) with through-bolt holes
    offset_xy = 0.5 * ds + 1.5
    corners = [
        (offset_xy, offset_xy),
        (lx - offset_xy, offset_xy),
        (offset_xy, wy - offset_xy),
        (lx - offset_xy, wy - offset_xy),
    ]
    for cx, cy in corners:
        boss_ax = gp_Ax2(gp_Pnt(cx, cy, -hs), gp_Dir(0.0, 0.0, 1.0))
        boss = BRepPrimAPI_MakeCylinder(boss_ax, 0.5 * ds, hs + 0.5).Shape()
        body = BRepAlgoAPI_Fuse(body, boss).Shape()

        hole_ax = gp_Ax2(gp_Pnt(cx, cy, -hs - 1.0), gp_Dir(0.0, 0.0, 1.0))
        hole = BRepPrimAPI_MakeCylinder(hole_ax, 0.5 * db, hs + tb + 2.0).Shape()
        body = BRepAlgoAPI_Cut(body, hole).Shape()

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

    density = _COPPER_DENSITY_G_CM3 if cfg.material == "copper" else _ALUMINUM_DENSITY_G_CM3
    mass_g = volume_mm3 * 1e-3 * density
    fin_len_y = wy - 2.0 * tw
    fin_surface_area_mm2 = cfg.fin_count * (2.0 * fin_len_y * hf + fin_len_y * tf + 2.0 * tf * hf)
    pillars_vol = pillar_count * (math.pi * (0.5 * dp) ** 2 * hc)
    cavity_volume_mm3 = max(0.0, cav_lx * cav_wy * hc - pillars_vol)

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

    return VaporChamberBuildResult(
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
        fin_count=cfg.fin_count,
        pillar_count=pillar_count,
        standoff_count=len(corners),
        mass_g=float(mass_g),
        fin_surface_area_mm2=float(fin_surface_area_mm2),
        cavity_volume_mm3=float(cavity_volume_mm3),
        step_path=written_path,
    )
