"""Sheet metal vent cutout analyzer & OCC B-Rep builder (Sprint 94 Track 1).

Models SolidWorks/NX-style sheet-metal vents with circular boundary, concentric
ribs, radial spars, and central fill-in hub:
- Exact open-area percentage, slot hydraulic diameter, Idelchik pressure drop dP,
  face velocity, and acoustic noise warning.
- Valid OCC B-Rep sheet-metal plate with the patterned vent geometry cut through.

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
    raise TypeError(f'{name} must be a length Quantity (e.g. 40 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class SheetMetalVentSpec:
    """Parametric specification for a circular sheet-metal vent with ribs, spars & fill-in."""

    plate_width: Quantity = 140.0 * mm
    plate_height: Quantity = 140.0 * mm
    thickness: Quantity = 2.0 * mm
    outer_radius: Quantity = 50.0 * mm
    fill_in_radius: Quantity = 12.0 * mm
    n_ribs: int = 2
    rib_width: Quantity = 3.0 * mm
    n_spars: int = 6
    spar_width: Quantity = 3.5 * mm
    airflow_m3_s: float = 0.04
    air_density_kg_m3: float = 1.204
    plate_density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class SheetMetalVentAnalysis:
    """Vent open-area, pressure-drop, and airflow metrics."""

    boundary_area_mm2: float
    open_area_mm2: float
    open_area_pct: float
    rib_radii_mm: tuple[float, ...]
    face_velocity_m_s: float
    slot_velocity_m_s: float
    loss_coeff_k: float
    pressure_drop_pa: float
    removed_mass_kg: float
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class SheetMetalVentBRepResult:
    """OCC B-Rep solid build result for a sheet-metal vent plate."""

    shape: Any
    is_valid: bool
    n_solids: int
    volume_mm3: float
    actual_open_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]
    mass_kg: float
    analysis: SheetMetalVentAnalysis


def analyze_sheet_metal_vent(spec: SheetMetalVentSpec) -> SheetMetalVentAnalysis:
    """Compute exact vent open area %, Idelchik pressure drop, and velocity metrics."""
    pw = _to_mm(spec.plate_width, 'plate_width')
    ph = _to_mm(spec.plate_height, 'plate_height')
    t = _to_mm(spec.thickness, 'thickness')
    r_out = _to_mm(spec.outer_radius, 'outer_radius')
    r_hub = _to_mm(spec.fill_in_radius, 'fill_in_radius')
    w_rib = _to_mm(spec.rib_width, 'rib_width')
    w_spar = _to_mm(spec.spar_width, 'spar_width')

    if pw <= 2.0 * r_out + 4.0 or ph <= 2.0 * r_out + 4.0:
        raise ValueError('plate_width and plate_height must exceed 2*outer_radius + 4 mm')
    if t <= 0.0 or r_out <= r_hub or r_hub < 0.0:
        raise ValueError('Require thickness > 0 and outer_radius > fill_in_radius >= 0')
    if spec.n_ribs < 0 or spec.n_spars < 2 or w_rib <= 0.0 or w_spar <= 0.0:
        raise ValueError('Require n_ribs >= 0, n_spars >= 2, and positive rib/spar widths')
    if spec.airflow_m3_s < 0.0:
        raise ValueError('airflow_m3_s must be non-negative')

    # Evenly spaced concentric ribs between fill_in_radius and outer_radius
    dr = (r_out - r_hub) / (spec.n_ribs + 1)
    if spec.n_ribs > 0 and w_rib >= 0.8 * dr:
        raise ValueError('rib_width too wide for radial spacing between fill_in_radius and outer_radius')
    rib_radii = tuple(r_hub + (i + 1) * dr for i in range(spec.n_ribs))

    boundary_area = math.pi * (r_out ** 2)
    hub_area = math.pi * (r_hub ** 2)
    rib_area = sum(math.pi * ((r + 0.5 * w_rib) ** 2 - (r - 0.5 * w_rib) ** 2) for r in rib_radii)
    # Net radial spar length excluding intersections with concentric ribs
    net_radial_len = (r_out - r_hub) - spec.n_ribs * w_rib
    spar_area = spec.n_spars * w_spar * max(0.0, net_radial_len)

    open_area = max(0.0, boundary_area - hub_area - rib_area - spar_area)
    beta = open_area / max(boundary_area, 1e-9)
    open_pct = 100.0 * beta

    a_face_m2 = boundary_area * 1e-6
    v_face = spec.airflow_m3_s / max(a_face_m2, 1e-9)
    v_slot = v_face / max(beta, 1e-6)
    # Idelchik sharp-edged perforated grille loss coefficient
    k_loss = ((1.0 - beta) ** 2 + 0.5 * (1.0 - beta)) / max(beta ** 2, 1e-6)
    dp_pa = 0.5 * spec.air_density_kg_m3 * (v_face ** 2) * k_loss
    removed_mass = (open_area * t) * 1e-9 * spec.plate_density_kg_m3

    warnings: list[str] = []
    if open_pct < 45.0:
        warnings.append(f'Low vent open area ({open_pct:.1f}% < 45%) increases fan static pressure')
    if v_slot > 12.0:
        warnings.append(f'High vent slot velocity ({v_slot:.1f} m/s > 12 m/s) risks acoustic whistle')

    return SheetMetalVentAnalysis(
        boundary_area_mm2=boundary_area,
        open_area_mm2=open_area,
        open_area_pct=open_pct,
        rib_radii_mm=rib_radii,
        face_velocity_m_s=v_face,
        slot_velocity_m_s=v_slot,
        loss_coeff_k=k_loss,
        pressure_drop_pa=dp_pa,
        removed_mass_kg=removed_mass,
        warnings=tuple(warnings),
    )


def build_sheet_metal_vent_brep(spec: SheetMetalVentSpec) -> SheetMetalVentBRepResult:
    """Build a valid OCC B-Rep sheet-metal plate with circular vent, ribs, spars & fill-in."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax1, gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_ListOfShape

    ana = analyze_sheet_metal_vent(spec)
    pw = _to_mm(spec.plate_width, 'plate_width')
    ph = _to_mm(spec.plate_height, 'plate_height')
    t = _to_mm(spec.thickness, 'thickness')
    r_out = _to_mm(spec.outer_radius, 'outer_radius')
    r_hub = _to_mm(spec.fill_in_radius, 'fill_in_radius')
    w_rib = _to_mm(spec.rib_width, 'rib_width')
    w_spar = _to_mm(spec.spar_width, 'spar_width')

    # 1. Base plate with outer circular vent boundary cut out
    plate = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * pw, -0.5 * ph, 0.0), pw, ph, t).Shape()
    ax_cut = gp_Ax2(gp_Pnt(0.0, 0.0, -1.0), gp_Dir(0.0, 0.0, 1.0))
    boundary_cut = BRepPrimAPI_MakeCylinder(ax_cut, r_out, t + 2.0).Shape()
    cut_op = BRepAlgoAPI_Cut(plate, boundary_cut)
    cut_op.Build()
    holed_plate = cut_op.Shape()

    # 2. Build concentric ribs, radial spars, and central fill-in hub, then fuse into plate
    ax_z = gp_Ax2(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    z_axis = gp_Ax1(gp_Pnt(0.0, 0.0, 0.0), gp_Dir(0.0, 0.0, 1.0))
    add_tools = TopTools_ListOfShape()

    if r_hub > 0.0:
        add_tools.Append(BRepPrimAPI_MakeCylinder(ax_z, r_hub, t).Shape())

    for r_mid in ana.rib_radii_mm:
        r_o = r_mid + 0.5 * w_rib
        r_i = r_mid - 0.5 * w_rib
        ring_o = BRepPrimAPI_MakeCylinder(ax_z, r_o, t).Shape()
        ring_i = BRepPrimAPI_MakeCylinder(ax_cut, r_i, t + 2.0).Shape()
        ring_cut = BRepAlgoAPI_Cut(ring_o, ring_i)
        ring_cut.Build()
        add_tools.Append(ring_cut.Shape())

    # Radial spars extend slightly into outer plate (+1 mm) for clean boolean fusion
    spar_len = r_out + 1.0
    spar_base = BRepPrimAPI_MakeBox(gp_Pnt(0.0, -0.5 * w_spar, 0.0), spar_len, w_spar, t).Shape()
    for k in range(spec.n_spars):
        ang = 2.0 * math.pi * k / spec.n_spars
        trsf = gp_Trsf()
        trsf.SetRotation(z_axis, ang)
        add_tools.Append(BRepBuilderAPI_Transform(spar_base, trsf, True).Shape())

    fuse = BRepAlgoAPI_Fuse()
    args = TopTools_ListOfShape()
    args.Append(holed_plate)
    fuse.SetArguments(args)
    fuse.SetTools(add_tools)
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
    plate_full_vol = pw * ph * t
    actual_open_area = max(0.0, (plate_full_vol - vol_mm3) / t)

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return SheetMetalVentBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        volume_mm3=vol_mm3,
        actual_open_area_mm2=actual_open_area,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        mass_kg=vol_mm3 * 1e-9 * spec.plate_density_kg_m3,
        analysis=ana,
    )


def export_sheet_metal_vent_step(result: SheetMetalVentBRepResult, out_path: str | Path) -> Path:
    """Export sheet-metal vent plate B-Rep solid to AP214 STEP."""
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
