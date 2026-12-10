"""Modular OCC surface (extrude/revolve/offset/knit) & sheet-metal flange/bend evaluator."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class SurfaceSheetEvalResult:
    """Result of an OCC surface or sheet-metal flange/bend evaluation."""

    op_kind: str
    shape: Any
    is_valid: bool
    surface_area_mm2: float
    volume_mm3: float
    metadata: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_kind": self.op_kind,
            "is_valid": bool(self.is_valid),
            "surface_area_mm2": float(self.surface_area_mm2),
            "volume_mm3": float(self.volume_mm3),
            "metadata": dict(self.metadata),
        }


def compute_bend_allowance_mm(
    thickness_mm: float,
    inner_radius_mm: float,
    bend_angle_deg: float,
    k_factor: float = 0.44,
) -> float:
    """Compute sheet-metal bend allowance BA = theta * (R_in + K * t)."""
    if thickness_mm <= 0.0 or inner_radius_mm < 0.0 or not (0.0 < bend_angle_deg <= 180.0):
        raise ValueError("Invalid sheet-metal bend parameters")
    if not (0.0 <= k_factor <= 1.0):
        raise ValueError("k_factor must be in [0, 1]")
    return math.radians(bend_angle_deg) * (inner_radius_mm + k_factor * thickness_mm)


def _measure_surface_or_solid(
    op_kind: str, shape: Any, *, measure_volume: bool, meta: dict[str, Any]
) -> SurfaceSheetEvalResult:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    area = float(sp.Mass())
    vol = 0.0
    if measure_volume:
        vp = GProp_GProps()
        brepgprop.VolumeProperties(shape, vp)
        vol = float(vp.Mass())
    return SurfaceSheetEvalResult(
        op_kind=op_kind,
        shape=shape,
        is_valid=valid,
        surface_area_mm2=area,
        volume_mm3=vol,
        metadata=meta,
    )


def eval_surface_extrude_occ(
    path_2d_mm: Sequence[tuple[float, float]],
    depth_mm: float,
) -> SurfaceSheetEvalResult:
    """Extrude an open 2D polyline wire along +Z into an open OCC surface shell."""
    if len(path_2d_mm) < 2 or depth_mm <= 0.0:
        raise ValueError("surface_extrude requires >= 2 points and depth_mm > 0")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec

    poly = BRepBuilderAPI_MakePolygon()
    for x, y in path_2d_mm:
        poly.Add(gp_Pnt(float(x), float(y), 0.0))
    surf = BRepPrimAPI_MakePrism(poly.Wire(), gp_Vec(0.0, 0.0, float(depth_mm))).Shape()
    return _measure_surface_or_solid("surface_extrude", surf, measure_volume=False, meta={"depth_mm": depth_mm})


def eval_surface_revolve_occ(
    path_rz_mm: Sequence[tuple[float, float]],
    angle_deg: float = 180.0,
) -> SurfaceSheetEvalResult:
    """Revolve an open (r, z) polyline wire around +Z into a surface of revolution."""
    if len(path_rz_mm) < 2 or not (0.0 < angle_deg <= 360.0):
        raise ValueError("surface_revolve requires >= 2 points and angle_deg in (0, 360]")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeRevol
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt

    poly = BRepBuilderAPI_MakePolygon()
    for r, z in path_rz_mm:
        poly.Add(gp_Pnt(float(r), 0.0, float(z)))
    axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    surf = BRepPrimAPI_MakeRevol(poly.Wire(), axis, math.radians(angle_deg)).Shape()
    return _measure_surface_or_solid("surface_revolve", surf, measure_volume=False, meta={"angle_deg": angle_deg})


def eval_surface_offset_occ(face: Any, offset_mm: float) -> SurfaceSheetEvalResult:
    """Offset a surface face along its normal by offset_mm."""
    if abs(offset_mm) <= 1e-9:
        raise ValueError("offset_mm must be non-zero")

    from OCC.Core.BRep import BRep_Tool
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace
    from OCC.Core.BRepTools import breptools
    from OCC.Core.Geom import Geom_OffsetSurface

    base_surf = BRep_Tool.Surface(face)
    off_surf = Geom_OffsetSurface(base_surf, float(offset_mm))
    u1, u2, v1, v2 = breptools.UVBounds(face)
    off_face = BRepBuilderAPI_MakeFace(off_surf, u1, u2, v1, v2, 1e-6).Face()
    return _measure_surface_or_solid("surface_offset", off_face, measure_volume=False, meta={"offset_mm": offset_mm})


def eval_surface_knit_occ(faces: Sequence[Any], *, tolerance_mm: float = 1e-2) -> SurfaceSheetEvalResult:
    """Knit/sew adjacent OCC faces into a connected shell."""
    if len(faces) < 2:
        raise ValueError("surface_knit requires at least 2 faces")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Sewing

    sewer = BRepBuilderAPI_Sewing(float(tolerance_mm))
    for f in faces:
        sewer.Add(f)
    sewer.Perform()
    sewed = sewer.SewedShape()
    return _measure_surface_or_solid(
        "surface_knit", sewed, measure_volume=False, meta={"input_faces": len(faces)}
    )


def eval_sheet_flange_bend_occ(
    base_length_mm: float,
    width_mm: float,
    flange_height_mm: float,
    thickness_mm: float,
    inner_bend_radius_mm: float,
    *,
    k_factor: float = 0.44,
) -> SurfaceSheetEvalResult:
    """Build a valid 90-deg sheet-metal L-flange solid with bend allowance metadata."""
    if min(base_length_mm, width_mm, flange_height_mm, thickness_mm) <= 0.0:
        raise ValueError("Sheet flange dimensions must be > 0")
    ba_mm = compute_bend_allowance_mm(thickness_mm, inner_bend_radius_mm, 90.0, k_factor)

    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    t = float(thickness_mm)
    base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), float(base_length_mm), float(width_mm), t).Shape()
    flange = BRepPrimAPI_MakeBox(
        gp_Pnt(float(base_length_mm) - t, 0.0, 0.0), t, float(width_mm), float(flange_height_mm)
    ).Shape()
    solid = BRepAlgoAPI_Fuse(base, flange).Shape()

    flat_len = (base_length_mm - inner_bend_radius_mm - t) + ba_mm + (flange_height_mm - inner_bend_radius_mm - t)
    return _measure_surface_or_solid(
        "sheet_flange_bend",
        solid,
        measure_volume=True,
        meta={
            "bend_allowance_mm": round(ba_mm, 4),
            "flat_length_mm": round(flat_len, 4),
            "thickness_mm": t,
        },
    )
