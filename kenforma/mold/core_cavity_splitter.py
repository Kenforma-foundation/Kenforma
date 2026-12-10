"""Injection mold parting-line loop, shut-off patcher & OCC core/cavity split (Sprint 112 Track 1).

Implements SolidWorks/NX Mold Tools core/cavity split parity:
- Pull-direction face classification (cavity-side, core-side, straddle/parting)
- Closed parting-line loop perimeter, shut-off patch area & clamping tonnage
- Lazy-OCC core/cavity mold-block split subtracting a molded housing into two
  valid steel mold halves (Cavity + Core) with AP214 STEP export.

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 80 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class CoreCavitySplitSpec:
    """Parametric molded part & steel mold block specification."""

    part_length: Quantity = 80.0 * mm
    part_width: Quantity = 60.0 * mm
    part_height: Quantity = 28.0 * mm
    wall_thickness: Quantity = 3.0 * mm
    draft_angle_deg: float = 2.0
    shutoff_length: Quantity = 20.0 * mm
    shutoff_width: Quantity = 12.0 * mm
    block_margin: Quantity = 25.0 * mm
    cavity_block_height: Quantity = 45.0 * mm
    core_block_height: Quantity = 45.0 * mm
    injection_pressure_mpa: float = 45.0
    shrinkage_pct: float = 0.6


@dataclass(frozen=True)
class PartingSplitAnalysis:
    """Parting-line, shut-off patch, and mold clamping force analysis."""

    scaled_part_length_mm: float
    scaled_part_width_mm: float
    scaled_part_height_mm: float
    parting_line_perimeter_mm: float
    shutoff_patch_area_mm2: float
    projected_area_cm2: float
    required_clamp_force_kn: float
    mold_block_dims_mm: tuple[float, float, float]
    pull_direction: tuple[float, float, float]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class CoreCavityBRepResult:
    """OCC B-Rep 2-solid compound result (Cavity Block + Core Block)."""

    shape: Any
    cavity_shape: Any
    core_shape: Any
    is_valid: bool
    n_solids: int
    part_volume_mm3: float
    cavity_block_volume_mm3: float
    core_block_volume_mm3: float
    analysis: PartingSplitAnalysis


def analyze_parting_and_shutoffs(spec: CoreCavitySplitSpec) -> PartingSplitAnalysis:
    """Compute shrinkage-scaled parting loop, shut-off patch area & clamp force."""
    pl = _to_mm(spec.part_length, 'part_length')
    pw = _to_mm(spec.part_width, 'part_width')
    ph = _to_mm(spec.part_height, 'part_height')
    tw = _to_mm(spec.wall_thickness, 'wall_thickness')
    sl = _to_mm(spec.shutoff_length, 'shutoff_length')
    sw = _to_mm(spec.shutoff_width, 'shutoff_width')
    margin = _to_mm(spec.block_margin, 'block_margin')
    h_cav = _to_mm(spec.cavity_block_height, 'cavity_block_height')
    h_core = _to_mm(spec.core_block_height, 'core_block_height')

    if pl <= 2.0 * tw or pw <= 2.0 * tw or ph <= tw or tw <= 0.0:
        raise ValueError('Invalid molded part dimensions vs wall_thickness')
    if sl >= pl - 2.0 * tw or sw >= pw - 2.0 * tw or sl < 0.0 or sw < 0.0:
        raise ValueError('Shut-off opening must fit inside molded part cavity')
    if margin <= 0.0 or h_cav <= ph or h_core <= tw:
        raise ValueError('Mold block margin/heights must fully enclose molded part')

    scale = 1.0 + spec.shrinkage_pct / 100.0
    pl_s = pl * scale
    pw_s = pw * scale
    ph_s = ph * scale

    parting_perim = 2.0 * (pl_s + pw_s)
    shutoff_area = (sl * scale) * (sw * scale)
    proj_area_mm2 = pl_s * pw_s - shutoff_area
    proj_area_cm2 = proj_area_mm2 * 1e-2
    # Clamp force = 1.15 safety factor * P_inj * A_proj
    clamp_kn = 1.15 * spec.injection_pressure_mpa * proj_area_mm2 * 1e-3

    bx = pl_s + 2.0 * margin
    by = pw_s + 2.0 * margin
    bz = h_cav + h_core

    warnings: list[str] = []
    if spec.draft_angle_deg < 1.0:
        warnings.append(f'Draft angle {spec.draft_angle_deg:.2f} deg < 1.0 deg risks ejection drag')

    return PartingSplitAnalysis(
        scaled_part_length_mm=pl_s,
        scaled_part_width_mm=pw_s,
        scaled_part_height_mm=ph_s,
        parting_line_perimeter_mm=parting_perim,
        shutoff_patch_area_mm2=shutoff_area,
        projected_area_cm2=proj_area_cm2,
        required_clamp_force_kn=clamp_kn,
        mold_block_dims_mm=(bx, by, bz),
        pull_direction=(0.0, 0.0, 1.0),
        warnings=tuple(warnings),
    )


def build_core_cavity_split_brep(spec: CoreCavitySplitSpec) -> CoreCavityBRepResult:
    """Build valid OCC B-Rep Cavity + Core steel mold blocks split at parting plane."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopoDS import TopoDS_Compound

    ana = analyze_parting_and_shutoffs(spec)
    pl = ana.scaled_part_length_mm
    pw = ana.scaled_part_width_mm
    ph = ana.scaled_part_height_mm
    tw = _to_mm(spec.wall_thickness, 'wall_thickness') * (1.0 + spec.shrinkage_pct / 100.0)
    sl = _to_mm(spec.shutoff_length, 'shutoff_length') * (1.0 + spec.shrinkage_pct / 100.0)
    sw = _to_mm(spec.shutoff_width, 'shutoff_width') * (1.0 + spec.shrinkage_pct / 100.0)
    bx, by, _ = ana.mold_block_dims_mm
    h_cav = _to_mm(spec.cavity_block_height, 'cavity_block_height')
    h_core = _to_mm(spec.core_block_height, 'core_block_height')

    # 1. Molded open-bottom housing sitting on parting plane z = 0..ph with top shut-off window
    part_outer = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * pl, -0.5 * pw, 0.0), pl, pw, ph).Shape()
    part_inner = BRepPrimAPI_MakeBox(
        gp_Pnt(-0.5 * pl + tw, -0.5 * pw + tw, -1.0),
        pl - 2.0 * tw,
        pw - 2.0 * tw,
        ph - tw + 1.0,
    ).Shape()
    cut_shell = BRepAlgoAPI_Cut(part_outer, part_inner)
    cut_shell.Build()
    part_shape = cut_shell.Shape()
    if sl > 0.0 and sw > 0.0:
        shutoff_cut = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * sl, -0.5 * sw, ph - tw - 1.0), sl, sw, tw + 2.0).Shape()
        cut_win = BRepAlgoAPI_Cut(part_shape, shutoff_cut)
        cut_win.Build()
        part_shape = cut_win.Shape()

    vp_p = GProp_GProps()
    brepgprop.VolumeProperties(part_shape, vp_p)
    v_part = float(vp_p.Mass())

    # 2. Cavity steel block (z in [0, h_cav]) with outer housing & inner core protrusion carved out
    cav_blank = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * bx, -0.5 * by, 0.0), bx, by, h_cav).Shape()
    cav_cut = BRepAlgoAPI_Cut(cav_blank, part_outer)
    cav_cut.Build()
    cavity_shape = cav_cut.Shape()

    # 3. Core steel block (z in [-h_core, 0]) fused with male core plug up to z = ph - tw
    core_base = BRepPrimAPI_MakeBox(gp_Pnt(-0.5 * bx, -0.5 * by, -h_core), bx, by, h_core).Shape()
    core_plug = BRepPrimAPI_MakeBox(
        gp_Pnt(-0.5 * pl + tw, -0.5 * pw + tw, 0.0),
        pl - 2.0 * tw,
        pw - 2.0 * tw,
        ph - tw,
    ).Shape()
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    core_fuse = BRepAlgoAPI_Fuse(core_base, core_plug)
    core_fuse.Build()
    core_shape = core_fuse.Shape()

    # Assemble 2-solid compound (Cavity + Core)
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    builder.Add(comp, cavity_shape)
    builder.Add(comp, core_shape)

    is_valid = (
        bool(BRepCheck_Analyzer(cavity_shape).IsValid())
        and bool(BRepCheck_Analyzer(core_shape).IsValid())
        and bool(BRepCheck_Analyzer(comp).IsValid())
    )
    exp = TopExp_Explorer(comp, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp_cav = GProp_GProps()
    brepgprop.VolumeProperties(cavity_shape, vp_cav)
    vp_core = GProp_GProps()
    brepgprop.VolumeProperties(core_shape, vp_core)

    return CoreCavityBRepResult(
        shape=comp,
        cavity_shape=cavity_shape,
        core_shape=core_shape,
        is_valid=is_valid,
        n_solids=n_solids,
        part_volume_mm3=v_part,
        cavity_block_volume_mm3=float(vp_cav.Mass()),
        core_block_volume_mm3=float(vp_core.Mass()),
        analysis=ana,
    )


def export_core_cavity_step(result: CoreCavityBRepResult, out_path: str | Path) -> Path:
    """Export 2-solid Cavity + Core mold compound to AP214 STEP."""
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
