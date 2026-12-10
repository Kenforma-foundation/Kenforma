"""Sheet metal Insert Bends & Corner Rip converter (Sprint 93 Track 1).

Converts a 5-sided open-top shelled enclosure solid into a bendable, unfoldable
sheet-metal tray by applying corner rips (gap / overlap / mitre), corner bend
reliefs (rectangular / obround / tear), and K-factor bend tables, plus an OCC
B-Rep ripped-tray solid builder.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm

_VALID_RIP_TYPES = frozenset({'gap', 'overlap', 'mitre'})
_VALID_RELIEF_TYPES = frozenset({'rectangular', 'obround', 'tear'})


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class InsertBendsRipSpec:
    """Specification for converting a shelled box solid via Rip + Insert Bends."""

    box_width: Quantity = 140.0 * mm
    box_depth: Quantity = 100.0 * mm
    wall_height: Quantity = 35.0 * mm
    thickness: Quantity = 2.0 * mm
    bend_radius: Quantity = 3.0 * mm
    k_factor: float = 0.44
    rip_type: str = 'gap'
    rip_gap: Quantity = 1.0 * mm
    relief_type: str = 'rectangular'
    relief_width: Quantity = 2.5 * mm
    relief_depth: Quantity = 3.0 * mm
    density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class CornerRipSpec:
    """One vertical corner rip generated during shell-to-sheet-metal conversion."""

    corner_id: str
    position_xy_mm: tuple[float, float]
    rip_type: str
    gap_mm: float
    relief_type: str
    relief_cutout_area_mm2: float


@dataclass(frozen=True)
class InsertBendsRipResult:
    """Unfolded flat-pattern, corner rips, and bend table for converted shell."""

    n_bends: int
    n_corner_rips: int
    rip_type: str
    relief_type: str
    bend_allowance_mm: float
    bend_deduction_mm: float
    flat_width_mm: float
    flat_depth_mm: float
    flat_net_area_mm2: float
    flat_bbox_area_mm2: float
    blank_utilization_pct: float
    estimated_mass_kg: float
    rips: tuple[CornerRipSpec, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class RippedEnclosureBRepResult:
    """OCC B-Rep solid build result for the converted ripped sheet-metal tray."""

    shape: Any
    is_valid: bool
    n_solids: int
    volume_mm3: float
    surface_area_mm2: float
    bbox_mm: tuple[float, float, float, float, float, float]
    mass_kg: float
    conversion: InsertBendsRipResult


def convert_shell_to_sheet_metal(spec: InsertBendsRipSpec) -> InsertBendsRipResult:
    """Convert a shelled box to sheet metal with corner rips, reliefs, and flat unfold."""
    w = _to_mm(spec.box_width, 'box_width')
    d = _to_mm(spec.box_depth, 'box_depth')
    h = _to_mm(spec.wall_height, 'wall_height')
    t = _to_mm(spec.thickness, 'thickness')
    r_b = _to_mm(spec.bend_radius, 'bend_radius')
    gap = _to_mm(spec.rip_gap, 'rip_gap')
    rel_w = _to_mm(spec.relief_width, 'relief_width')
    rel_d = _to_mm(spec.relief_depth, 'relief_depth')

    if spec.rip_type not in _VALID_RIP_TYPES:
        raise ValueError(f'rip_type must be one of {sorted(_VALID_RIP_TYPES)}, got {spec.rip_type!r}')
    if spec.relief_type not in _VALID_RELIEF_TYPES:
        raise ValueError(f'relief_type must be one of {sorted(_VALID_RELIEF_TYPES)}, got {spec.relief_type!r}')
    if w <= 2.0 * (r_b + t + rel_w) or d <= 2.0 * (r_b + t + rel_w):
        raise ValueError('box_width and box_depth must exceed 2*(bend_radius + thickness + relief_width)')
    if h <= r_b + t or t <= 0.0 or r_b <= 0.0 or gap < 0.0:
        raise ValueError('Invalid wall_height, thickness, bend_radius, or rip_gap')

    # 90-degree bends at all 4 base edges
    ba = 0.5 * math.pi * (r_b + spec.k_factor * t)
    bd = 2.0 * (r_b + t) - ba

    flat_w = w + 2.0 * (h - bd)
    flat_d = d + 2.0 * (h - bd)

    # Net unfolded cross-shaped blank area (base + 4 unfolded walls - 4 corner reliefs)
    wall_ext = h - bd
    flange_trim = gap if spec.rip_type == 'gap' else (0.5 * gap if spec.rip_type == 'mitre' else 0.0)
    relief_area = 0.0 if spec.relief_type == 'tear' else (
        rel_w * rel_d if spec.relief_type == 'rectangular' else rel_w * rel_d + 0.125 * math.pi * (rel_w ** 2)
    )
    net_area = (
        w * d
        + 2.0 * max(0.0, w - 2.0 * flange_trim) * wall_ext
        + 2.0 * max(0.0, d - 2.0 * flange_trim) * wall_ext
        - 4.0 * relief_area
    )
    bbox_area = flat_w * flat_d
    util_pct = 100.0 * net_area / max(bbox_area, 1e-9)
    mass_kg = (net_area * t) * 1e-9 * spec.density_kg_m3

    hw, hd = 0.5 * w, 0.5 * d
    rips = tuple(
        CornerRipSpec(
            corner_id=cid,
            position_xy_mm=pos,
            rip_type=spec.rip_type,
            gap_mm=gap,
            relief_type=spec.relief_type,
            relief_cutout_area_mm2=relief_area,
        )
        for cid, pos in (
            ('C1_SW', (-hw, -hd)),
            ('C2_SE', (hw, -hd)),
            ('C3_NE', (hw, hd)),
            ('C4_NW', (-hw, hd)),
        )
    )

    warnings: list[str] = []
    if spec.rip_type == 'gap' and gap < 0.25 * t:
        warnings.append(f'Tight corner rip gap ({gap:.2f} mm < 0.25*t) risks laser dross welding')
    if spec.relief_type == 'tear' and t > 2.5:
        warnings.append('Tear relief on thickness > 2.5 mm may cause corner tearing during press brake')

    return InsertBendsRipResult(
        n_bends=4,
        n_corner_rips=4,
        rip_type=spec.rip_type,
        relief_type=spec.relief_type,
        bend_allowance_mm=ba,
        bend_deduction_mm=bd,
        flat_width_mm=flat_w,
        flat_depth_mm=flat_d,
        flat_net_area_mm2=net_area,
        flat_bbox_area_mm2=bbox_area,
        blank_utilization_pct=util_pct,
        estimated_mass_kg=mass_kg,
        rips=rips,
        warnings=tuple(warnings),
    )


def build_ripped_enclosure_brep(spec: InsertBendsRipSpec) -> RippedEnclosureBRepResult:
    """Build a valid OCC B-Rep 3D ripped sheet-metal tray solid."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_ListOfShape

    conv = convert_shell_to_sheet_metal(spec)
    w = _to_mm(spec.box_width, 'box_width')
    d = _to_mm(spec.box_depth, 'box_depth')
    h = _to_mm(spec.wall_height, 'wall_height')
    t = _to_mm(spec.thickness, 'thickness')
    gap = _to_mm(spec.rip_gap, 'rip_gap')
    hw, hd = 0.5 * w, 0.5 * d

    # Corner setback per wall based on rip type so all 4 vertical seams are cleanly ripped
    if spec.rip_type == 'gap':
        trim_x = t + gap
        trim_y = t + gap
    elif spec.rip_type == 'overlap':
        trim_x = t + gap
        trim_y = 0.0
    else:  # mitre
        trim_x = t + 0.5 * gap
        trim_y = t + 0.5 * gap

    base = BRepPrimAPI_MakeBox(gp_Pnt(-hw, -hd, 0.0), w, d, t).Shape()
    w_south = BRepPrimAPI_MakeBox(gp_Pnt(-hw + trim_x, -hd, t), w - 2.0 * trim_x, t, h - t).Shape()
    w_north = BRepPrimAPI_MakeBox(gp_Pnt(-hw + trim_x, hd - t, t), w - 2.0 * trim_x, t, h - t).Shape()
    w_west = BRepPrimAPI_MakeBox(gp_Pnt(-hw, -hd + trim_y, t), t, d - 2.0 * trim_y, h - t).Shape()
    w_east = BRepPrimAPI_MakeBox(gp_Pnt(hw - t, -hd + trim_y, t), t, d - 2.0 * trim_y, h - t).Shape()

    fuse = BRepAlgoAPI_Fuse()
    args = TopTools_ListOfShape()
    args.Append(base)
    tools = TopTools_ListOfShape()
    for wall in (w_south, w_north, w_west, w_east):
        tools.Append(wall)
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

    return RippedEnclosureBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        volume_mm3=vol_mm3,
        surface_area_mm2=area_mm2,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        mass_kg=vol_mm3 * 1e-9 * spec.density_kg_m3,
        conversion=conv,
    )


def export_ripped_enclosure_step(result: RippedEnclosureBRepResult, out_path: str | Path) -> Path:
    """Export ripped sheet-metal tray B-Rep solid to AP214 STEP."""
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
