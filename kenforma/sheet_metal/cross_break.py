"""Sheet metal cross-break stiffening creases & OCC geometry builder (Sprint 92 Track 1).

Computes diagonal X-crease stiffening geometry, apex height, flat-pattern bend
lines, and out-of-plane folded-plate stiffness gain for rectangular HVAC /
enclosure panels, plus a valid OCC B-Rep 4-facet cross-broken sheet solid.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 200 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class CrossBreakSpec:
    """Parametric specification for a sheet-metal cross-broken stiffening panel."""

    panel_width: Quantity = 300.0 * mm
    panel_length: Quantity = 400.0 * mm
    thickness: Quantity = 1.5 * mm
    break_angle_deg: float = 3.0
    break_radius: Quantity = 3.0 * mm
    k_factor: float = 0.44
    density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class CrossBreakBendLine:
    """Flat-pattern diagonal crease bend line."""

    name: str
    start_xy_mm: tuple[float, float]
    end_xy_mm: tuple[float, float]
    length_mm: float
    break_angle_deg: float
    break_radius_mm: float


@dataclass(frozen=True)
class CrossBreakAnalysis:
    """Geometric, flat-pattern, and folded-plate stiffening metrics."""

    panel_width_mm: float
    panel_length_mm: float
    thickness_mm: float
    apex_height_mm: float
    diagonal_length_mm: float
    flat_area_mm2: float
    formed_area_mm2: float
    area_stretch_pct: float
    stiffness_gain_factor: float
    estimated_mass_kg: float
    bend_lines: tuple[CrossBreakBendLine, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class CrossBreakBRepResult:
    """OCC B-Rep solid build result for a cross-broken sheet panel."""

    shape: Any
    is_valid: bool
    n_solids: int
    volume_mm3: float
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]
    mass_kg: float
    analysis: CrossBreakAnalysis


def analyze_cross_break(spec: CrossBreakSpec) -> CrossBreakAnalysis:
    """Compute cross-break apex rise, diagonal bend lines, and stiffening gain."""
    w = _to_mm(spec.panel_width, 'panel_width')
    length = _to_mm(spec.panel_length, 'panel_length')
    t = _to_mm(spec.thickness, 'thickness')
    r_b = _to_mm(spec.break_radius, 'break_radius')

    if w <= 0.0 or length <= 0.0 or t <= 0.0 or r_b <= 0.0:
        raise ValueError('panel_width, panel_length, thickness, and break_radius must be positive')
    if not (0.5 <= spec.break_angle_deg <= 20.0):
        raise ValueError(f'break_angle_deg must be in [0.5, 20.0], got {spec.break_angle_deg}')

    ang_rad = math.radians(spec.break_angle_deg)
    # Apex rise based on shorter half-span inclined by break_angle_deg
    h_apex = 0.5 * min(w, length) * math.tan(ang_rad)
    diag_len = math.hypot(w, length)
    flat_area = w * length

    # Exact surface area of the 4 triangular pyramid facets
    slant_w = math.hypot(0.5 * length, h_apex)
    slant_l = math.hypot(0.5 * w, h_apex)
    formed_area = w * slant_w + length * slant_l
    stretch_pct = 100.0 * (formed_area - flat_area) / flat_area

    # Effective out-of-plane bending stiffness gain from shallow pyramid depth
    stiffness_gain = 1.0 + 0.65 * ((h_apex / t) ** 2)
    mass_kg = (formed_area * t) * 1e-9 * spec.density_kg_m3

    hw, hl = 0.5 * w, 0.5 * length
    bend_lines = (
        CrossBreakBendLine(
            name='Diag_1',
            start_xy_mm=(-hw, -hl),
            end_xy_mm=(hw, hl),
            length_mm=diag_len,
            break_angle_deg=spec.break_angle_deg,
            break_radius_mm=r_b,
        ),
        CrossBreakBendLine(
            name='Diag_2',
            start_xy_mm=(-hw, hl),
            end_xy_mm=(hw, -hl),
            length_mm=diag_len,
            break_angle_deg=spec.break_angle_deg,
            break_radius_mm=r_b,
        ),
    )

    warnings: list[str] = []
    if spec.break_angle_deg > 10.0:
        warnings.append(f'Large cross-break angle ({spec.break_angle_deg:.1f} deg) may cause corner wrinkling')

    return CrossBreakAnalysis(
        panel_width_mm=w,
        panel_length_mm=length,
        thickness_mm=t,
        apex_height_mm=h_apex,
        diagonal_length_mm=diag_len,
        flat_area_mm2=flat_area,
        formed_area_mm2=formed_area,
        area_stretch_pct=stretch_pct,
        stiffness_gain_factor=stiffness_gain,
        estimated_mass_kg=mass_kg,
        bend_lines=bend_lines,
        warnings=tuple(warnings),
    )


def build_cross_break_brep(spec: CrossBreakSpec) -> CrossBreakBRepResult:
    """Build a valid OCC B-Rep 4-facet cross-broken sheet-metal solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_MakeFace, BRepBuilderAPI_MakePolygon
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCC.Core.gp import gp_Pnt, gp_Vec
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_ListOfShape

    ana = analyze_cross_break(spec)
    hw = 0.5 * ana.panel_width_mm
    hl = 0.5 * ana.panel_length_mm
    h = ana.apex_height_mm
    t = ana.thickness_mm

    apex = gp_Pnt(0.0, 0.0, h)
    c0 = gp_Pnt(-hw, -hl, 0.0)
    c1 = gp_Pnt(hw, -hl, 0.0)
    c2 = gp_Pnt(hw, hl, 0.0)
    c3 = gp_Pnt(-hw, hl, 0.0)

    # Extrude each of the 4 planar triangular pyramid facets vertically by -t and fuse
    facets = [
        (c0, c1, apex),
        (c1, c2, apex),
        (c2, c3, apex),
        (c3, c0, apex),
    ]
    prisms = []
    extrude_vec = gp_Vec(0.0, 0.0, -t)
    for p_a, p_b, p_c in facets:
        poly = BRepBuilderAPI_MakePolygon(p_a, p_b, p_c, True)
        face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
        prisms.append(BRepPrimAPI_MakePrism(face, extrude_vec).Shape())

    fuse = BRepAlgoAPI_Fuse()
    args = TopTools_ListOfShape()
    args.Append(prisms[0])
    tools = TopTools_ListOfShape()
    for pr in prisms[1:]:
        tools.Append(pr)
    fuse.SetArguments(args)
    fuse.SetTools(tools)
    fuse.Build()
    shape = fuse.Shape()

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol_mm3 = float(vp.Mass())

    sp = GProp_GProps()
    brepgprop.SurfaceProperties(shape, sp)
    area_mm2 = float(sp.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return CrossBreakBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        mass_kg=vol_mm3 * 1e-9 * spec.density_kg_m3,
        analysis=ana,
    )


def export_cross_break_step(result: CrossBreakBRepResult, out_path: str | Path) -> Path:
    """Export cross-broken sheet panel B-Rep solid to AP214 STEP."""
    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    dest = Path(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    writer = STEPControl_Writer()
    writer.Transfer(result.shape, STEPControl_AsIs)
    status = writer.Write(str(dest))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEP export failed with status {status}')
    return dest
