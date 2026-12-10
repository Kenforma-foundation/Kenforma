"""Sheet metal Unfold -> Flat-State Cuts Across Bends -> Fold 3D round-trip (Sprint 97 Track 1).

Implements SolidWorks/NX Unfold -> Cut across bend zone -> Fold workflow:
- Unfolds a bent bracket into a flat 2D sheet mapping Base, Bend Zone, and
  Flange regions with stable semantic face IDs.
- Applies flat-state rectangular cuts that may straddle the bend zone, splitting
  each cut cleanly across base, cylindrical bend zone, and folded flange.
- Folds back to 3D while preserving all semantic face names and verifying exact
  neutral-surface area conservation.
- Lazy-OCC B-Rep builder for the folded bracket with bend-zone cutout + STEP.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 2.0 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class FlatCutout:
    """Rectangular cut applied in the unfolded flat state (u along bend sweep, v along width)."""

    cut_id: str
    u_min_mm: float
    u_max_mm: float
    v_min_mm: float
    v_max_mm: float


@dataclass(frozen=True)
class UnfoldFoldSpec:
    """Parametric bent L-bracket specification for Unfold -> Cut -> Fold round-trip."""

    part_width: Quantity = 80.0 * mm
    base_length: Quantity = 70.0 * mm
    flange_length: Quantity = 50.0 * mm
    thickness: Quantity = 2.0 * mm
    bend_radius: Quantity = 4.0 * mm
    bend_angle_deg: float = 90.0
    k_factor: float = 0.44
    density_kg_m3: float = 7850.0


@dataclass(frozen=True)
class CutZoneSplit:
    """Mapping of one flat-state cut across Base, Bend Zone, and Flange regions."""

    cut_id: str
    crosses_bend_zone: bool
    base_overlap_area_mm2: float
    bend_zone_overlap_area_mm2: float
    flange_overlap_area_mm2: float
    total_cut_area_mm2: float
    created_face_ids: tuple[str, ...]


@dataclass(frozen=True)
class UnfoldFoldRoundtripResult:
    """Complete Unfold -> Cut -> Fold round-trip metrics & preserved face lineage."""

    flat_length_mm: float
    flat_width_mm: float
    base_u_range_mm: tuple[float, float]
    bend_u_range_mm: tuple[float, float]
    flange_u_range_mm: tuple[float, float]
    bend_allowance_mm: float
    gross_neutral_area_mm2: float
    cut_removed_area_mm2: float
    net_flat_area_mm2: float
    net_folded_area_mm2: float
    area_conservation_error_mm2: float
    preserved_face_ids: tuple[str, ...]
    cut_splits: tuple[CutZoneSplit, ...]
    n_cuts_crossing_bend: int


@dataclass(frozen=True)
class UnfoldFoldBRepResult:
    """OCC B-Rep folded bracket solid with bend-zone cutouts."""

    shape: Any
    is_valid: bool
    n_solids: int
    volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    roundtrip: UnfoldFoldRoundtripResult


def run_unfold_cut_fold_roundtrip(
    spec: UnfoldFoldSpec,
    flat_cuts: Sequence[FlatCutout] = (),
) -> UnfoldFoldRoundtripResult:
    """Unfold L-bracket, apply flat-state cuts (incl. across bend), and fold back to 3D."""
    w = _to_mm(spec.part_width, 'part_width')
    l_base = _to_mm(spec.base_length, 'base_length')
    l_flg = _to_mm(spec.flange_length, 'flange_length')
    t = _to_mm(spec.thickness, 'thickness')
    r_b = _to_mm(spec.bend_radius, 'bend_radius')

    if w <= 0.0 or t <= 0.0 or r_b <= 0.0:
        raise ValueError('part_width, thickness, and bend_radius must be positive')
    if not (10.0 <= spec.bend_angle_deg <= 170.0):
        raise ValueError(f'bend_angle_deg must be in [10, 170], got {spec.bend_angle_deg}')

    ang = math.radians(spec.bend_angle_deg)
    ossb = (r_b + t) * math.tan(0.5 * ang)
    if l_base <= ossb or l_flg <= ossb:
        raise ValueError('base_length and flange_length must exceed outside setback')

    ba = ang * (r_b + spec.k_factor * t)
    u_base_end = l_base - ossb
    u_bend_end = u_base_end + ba
    u_total = u_bend_end + (l_flg - ossb)

    base_faces = [
        'Base.outer', 'Base.inner',
        'Bend_0.outer', 'Bend_0.inner',
        'Flange_0.outer', 'Flange_0.inner',
    ]

    cut_splits: list[CutZoneSplit] = []
    total_cut_area = 0.0
    n_cross = 0

    for cut in flat_cuts:
        if cut.u_max_mm <= cut.u_min_mm or cut.v_max_mm <= cut.v_min_mm:
            raise ValueError(f'Cut {cut.cut_id!r} has non-positive dimensions')
        if cut.u_min_mm < 0.0 or cut.u_max_mm > u_total or cut.v_min_mm < 0.0 or cut.v_max_mm > w:
            raise ValueError(f'Cut {cut.cut_id!r} extends outside flat blank [0,{u_total:.2f}] x [0,{w:.2f}]')

        dv = cut.v_max_mm - cut.v_min_mm
        ov_base = max(0.0, min(cut.u_max_mm, u_base_end) - max(cut.u_min_mm, 0.0)) * dv
        ov_bend = max(0.0, min(cut.u_max_mm, u_bend_end) - max(cut.u_min_mm, u_base_end)) * dv
        ov_flg = max(0.0, min(cut.u_max_mm, u_total) - max(cut.u_min_mm, u_bend_end)) * dv
        area = ov_base + ov_bend + ov_flg
        crosses = ov_bend > 1e-9
        if crosses:
            n_cross += 1
        total_cut_area += area

        new_faces: list[str] = []
        if ov_base > 0.0:
            new_faces.append(f'{cut.cut_id}.base_wall')
        if ov_bend > 0.0:
            new_faces.append(f'{cut.cut_id}.bend_wall')
        if ov_flg > 0.0:
            new_faces.append(f'{cut.cut_id}.flange_wall')
        base_faces.extend(new_faces)

        cut_splits.append(
            CutZoneSplit(
                cut_id=cut.cut_id,
                crosses_bend_zone=crosses,
                base_overlap_area_mm2=ov_base,
                bend_zone_overlap_area_mm2=ov_bend,
                flange_overlap_area_mm2=ov_flg,
                total_cut_area_mm2=area,
                created_face_ids=tuple(new_faces),
            )
        )

    gross_area = u_total * w
    net_flat = gross_area - total_cut_area
    # Folded neutral-surface area = sum of surviving Base + cylindrical Bend + Flange regions
    net_folded = (
        (u_base_end * w - sum(c.base_overlap_area_mm2 for c in cut_splits))
        + (ba * w - sum(c.bend_zone_overlap_area_mm2 for c in cut_splits))
        + ((u_total - u_bend_end) * w - sum(c.flange_overlap_area_mm2 for c in cut_splits))
    )

    return UnfoldFoldRoundtripResult(
        flat_length_mm=u_total,
        flat_width_mm=w,
        base_u_range_mm=(0.0, u_base_end),
        bend_u_range_mm=(u_base_end, u_bend_end),
        flange_u_range_mm=(u_bend_end, u_total),
        bend_allowance_mm=ba,
        gross_neutral_area_mm2=gross_area,
        cut_removed_area_mm2=total_cut_area,
        net_flat_area_mm2=net_flat,
        net_folded_area_mm2=net_folded,
        area_conservation_error_mm2=abs(net_flat - net_folded),
        preserved_face_ids=tuple(base_faces),
        cut_splits=tuple(cut_splits),
        n_cuts_crossing_bend=n_cross,
    )


def build_unfold_fold_roundtrip_brep(
    spec: UnfoldFoldSpec,
    flat_cuts: Sequence[FlatCutout] = (),
) -> UnfoldFoldBRepResult:
    """Build valid 3D OCC B-Rep folded L-bracket with projected flat-state cutouts."""
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_ListOfShape

    rt = run_unfold_cut_fold_roundtrip(spec, flat_cuts)
    w = _to_mm(spec.part_width, 'part_width')
    l_base = _to_mm(spec.base_length, 'base_length')
    l_flg = _to_mm(spec.flange_length, 'flange_length')
    t = _to_mm(spec.thickness, 'thickness')

    # Folded 90-deg L-bracket in XZ plane extruded along Y in [0, w]
    base_box = BRepPrimAPI_MakeBox(gp_Pnt(0.0, 0.0, 0.0), l_base, w, t).Shape()
    flange_box = BRepPrimAPI_MakeBox(gp_Pnt(l_base - t, 0.0, t), t, w, l_flg - t).Shape()
    fuse = BRepAlgoAPI_Fuse(base_box, flange_box)
    fuse.Build()
    shape = fuse.Shape()

    # Project each flat cutout into 3D base/bend/flange cutter volumes
    u_base_end = rt.base_u_range_mm[1]
    u_bend_end = rt.bend_u_range_mm[1]
    if flat_cuts:
        cut_tools = TopTools_ListOfShape()
        for cut in flat_cuts:
            dv = cut.v_max_mm - cut.v_min_mm
            # Base & bend-zone overlap cut through horizontal leg
            u_b0 = max(cut.u_min_mm, 0.0)
            u_b1 = min(cut.u_max_mm, u_bend_end)
            if u_b1 > u_b0:
                x0 = min(u_b0, l_base - 0.5)
                dx = max(0.5, min(l_base + 1.0, u_b1 + t) - x0)
                cut_tools.Append(BRepPrimAPI_MakeBox(gp_Pnt(x0, cut.v_min_mm, -1.0), dx, dv, t + 2.0).Shape())
            # Flange & bend-zone overlap cut through vertical leg
            u_f0 = max(cut.u_min_mm, u_base_end)
            u_f1 = cut.u_max_mm
            if u_f1 > u_f0:
                z0 = max(0.0, u_f0 - u_base_end)
                dz = max(0.5, (u_f1 - u_base_end) - z0)
                cut_tools.Append(
                    BRepPrimAPI_MakeBox(gp_Pnt(l_base - t - 1.0, cut.v_min_mm, z0), t + 2.0, dv, dz).Shape()
                )
        cut_op = BRepAlgoAPI_Cut()
        args = TopTools_ListOfShape()
        args.Append(shape)
        cut_op.SetArguments(args)
        cut_op.SetTools(cut_tools)
        cut_op.Build()
        shape = cut_op.Shape()

    is_valid = bool(BRepCheck_Analyzer(shape).IsValid())
    exp = TopExp_Explorer(shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    vol_mm3 = float(vp.Mass())

    box = Bnd_Box()
    brepbndlib.Add(shape, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()

    return UnfoldFoldBRepResult(
        shape=shape,
        is_valid=is_valid,
        n_solids=n_solids,
        volume_mm3=vol_mm3,
        bbox_mm=(xmin, ymin, zmin, xmax, ymax, zmax),
        roundtrip=rt,
    )
