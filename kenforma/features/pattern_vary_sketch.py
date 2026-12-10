"""Bidirectional linear/circular patterns with skip-instance & vary_sketch (Sprint 103 Track 1).

Implements SolidWorks/NX Pattern parity:
- Bidirectional linear & circular patterns (Dir 1 + Dir 2 / symmetric CW+CCW)
- Explicit ``skip_instances`` mask
- ``vary_sketch`` per-instance dimension re-evaluation (radius/diameter/depth
  stepping along Dir 1 and Dir 2)
- Lazy-OCC B-Rep builder executing varied hole/boss patterns on a plate + STEP

Zero OCC, PyQt6, or OpenGL imports at module load (all OCC imports are lazy).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 10 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class PatternInstanceSpec:
    """Evaluated position and varied sketch dimensions for one pattern instance."""

    index_i: int
    index_j: int
    x_mm: float
    y_mm: float
    radius_mm: float
    depth_mm: float
    skipped: bool


@dataclass(frozen=True)
class LinearPatternVarySpec:
    """Bidirectional linear pattern with optional skip mask and vary_sketch increments."""

    origin_xy_mm: tuple[float, float] = (20.0, 20.0)
    count_dir1: int = 4
    spacing_dir1: Quantity = 25.0 * mm
    count_dir2: int = 2
    spacing_dir2: Quantity = 30.0 * mm
    bidirectional_dir1: bool = False
    base_radius: Quantity = 4.0 * mm
    base_depth: Quantity = 10.0 * mm
    vary_radius_dir1: Quantity = 0.5 * mm
    vary_radius_dir2: Quantity = 0.0 * mm
    vary_depth_dir1: Quantity = 0.0 * mm
    skip_indices: tuple[tuple[int, int], ...] = ()


@dataclass(frozen=True)
class CircularPatternVarySpec:
    """Bidirectional circular pattern with skip mask and vary_sketch increments."""

    center_xy_mm: tuple[float, float] = (0.0, 0.0)
    pitch_radius: Quantity = 40.0 * mm
    count_ccw: int = 6
    step_angle_ccw_deg: float = 45.0
    count_cw: int = 0
    step_angle_cw_deg: float = 45.0
    start_angle_deg: float = 0.0
    base_radius: Quantity = 4.0 * mm
    base_depth: Quantity = 10.0 * mm
    vary_radius_per_step: Quantity = 0.3 * mm
    skip_indices: tuple[int, ...] = ()


@dataclass(frozen=True)
class PatternEvalReport:
    """Summary of evaluated pattern instances, active/skipped counts & varied ranges."""

    pattern_kind: str
    total_slots: int
    active_count: int
    skipped_count: int
    min_radius_mm: float
    max_radius_mm: float
    instances: tuple[PatternInstanceSpec, ...]


@dataclass(frozen=True)
class PatternBRepResult:
    """OCC B-Rep solid build result for a varied-sketch patterned plate."""

    shape: Any
    is_valid: bool
    n_solids: int
    active_instances: int
    volume_before_mm3: float
    volume_after_mm3: float
    volume_delta_mm3: float


def evaluate_linear_vary_pattern(spec: LinearPatternVarySpec) -> PatternEvalReport:
    """Evaluate bidirectional linear pattern with skip_instances and vary_sketch."""
    s1 = _to_mm(spec.spacing_dir1, 'spacing_dir1')
    s2 = _to_mm(spec.spacing_dir2, 'spacing_dir2')
    r0 = _to_mm(spec.base_radius, 'base_radius')
    d0 = _to_mm(spec.base_depth, 'base_depth')
    dr1 = _to_mm(spec.vary_radius_dir1, 'vary_radius_dir1')
    dr2 = _to_mm(spec.vary_radius_dir2, 'vary_radius_dir2')
    dd1 = _to_mm(spec.vary_depth_dir1, 'vary_depth_dir1')

    if spec.count_dir1 < 1 or spec.count_dir2 < 1:
        raise ValueError('count_dir1 and count_dir2 must be >= 1')
    if s1 <= 0.0 or s2 <= 0.0 or r0 <= 0.0 or d0 <= 0.0:
        raise ValueError('Spacings, base_radius, and base_depth must be positive')

    i_vals = (
        list(range(-(spec.count_dir1 - 1), spec.count_dir1))
        if spec.bidirectional_dir1
        else list(range(spec.count_dir1))
    )
    skip_set = set(spec.skip_indices)
    ox, oy = spec.origin_xy_mm

    instances: list[PatternInstanceSpec] = []
    for i in i_vals:
        for j in range(spec.count_dir2):
            r_inst = r0 + abs(i) * dr1 + j * dr2
            d_inst = d0 + abs(i) * dd1
            if r_inst <= 0.0 or d_inst <= 0.0:
                raise ValueError(f'Instance ({i}, {j}) varied to non-positive radius/depth')
            is_skip = (i, j) in skip_set
            instances.append(
                PatternInstanceSpec(
                    index_i=i,
                    index_j=j,
                    x_mm=ox + i * s1,
                    y_mm=oy + j * s2,
                    radius_mm=r_inst,
                    depth_mm=d_inst,
                    skipped=is_skip,
                )
            )

    active = [inst for inst in instances if not inst.skipped]
    return PatternEvalReport(
        pattern_kind='linear_vary',
        total_slots=len(instances),
        active_count=len(active),
        skipped_count=len(instances) - len(active),
        min_radius_mm=min((a.radius_mm for a in active), default=0.0),
        max_radius_mm=max((a.radius_mm for a in active), default=0.0),
        instances=tuple(instances),
    )


def evaluate_circular_vary_pattern(spec: CircularPatternVarySpec) -> PatternEvalReport:
    """Evaluate bidirectional circular pattern with skip_instances and vary_sketch."""
    r_p = _to_mm(spec.pitch_radius, 'pitch_radius')
    r0 = _to_mm(spec.base_radius, 'base_radius')
    d0 = _to_mm(spec.base_depth, 'base_depth')
    dr = _to_mm(spec.vary_radius_per_step, 'vary_radius_per_step')

    if spec.count_ccw < 1 or spec.count_cw < 0:
        raise ValueError('count_ccw must be >= 1 and count_cw >= 0')
    if r_p <= 0.0 or r0 <= 0.0 or d0 <= 0.0:
        raise ValueError('pitch_radius, base_radius, and base_depth must be positive')

    steps: list[int] = list(range(spec.count_ccw)) + [-k for k in range(1, spec.count_cw + 1)]
    skip_set = set(spec.skip_indices)
    cx, cy = spec.center_xy_mm

    instances: list[PatternInstanceSpec] = []
    for k in steps:
        ang_deg = (
            spec.start_angle_deg + k * spec.step_angle_ccw_deg
            if k >= 0
            else spec.start_angle_deg + k * spec.step_angle_cw_deg
        )
        ang = math.radians(ang_deg)
        r_inst = r0 + abs(k) * dr
        if r_inst <= 0.0:
            raise ValueError(f'Circular instance {k} varied to non-positive radius')
        instances.append(
            PatternInstanceSpec(
                index_i=k,
                index_j=0,
                x_mm=cx + r_p * math.cos(ang),
                y_mm=cy + r_p * math.sin(ang),
                radius_mm=r_inst,
                depth_mm=d0,
                skipped=(k in skip_set),
            )
        )

    active = [inst for inst in instances if not inst.skipped]
    return PatternEvalReport(
        pattern_kind='circular_vary',
        total_slots=len(instances),
        active_count=len(active),
        skipped_count=len(instances) - len(active),
        min_radius_mm=min((a.radius_mm for a in active), default=0.0),
        max_radius_mm=max((a.radius_mm for a in active), default=0.0),
        instances=tuple(instances),
    )


def build_vary_pattern_brep(
    plate_dims_mm: tuple[float, float, float],
    instances: Sequence[PatternInstanceSpec],
    *,
    operation: str = 'cut',
    plate_origin_mm: tuple[float, float] = (0.0, 0.0),
) -> PatternBRepResult:
    """Apply active varied-sketch pattern instances (cut holes or fuse bosses) to a plate."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut, BRepAlgoAPI_Fuse
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox, BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopAbs import TopAbs_SOLID
    from OCC.Core.TopExp import TopExp_Explorer
    from OCC.Core.TopTools import TopTools_ListOfShape

    if operation not in ('cut', 'fuse'):
        raise ValueError(f'operation must be "cut" or "fuse", got {operation!r}')
    px, py, pz = plate_dims_mm
    ox, oy = plate_origin_mm
    plate = BRepPrimAPI_MakeBox(gp_Pnt(ox, oy, 0.0), px, py, pz).Shape()

    vp0 = GProp_GProps()
    brepgprop.VolumeProperties(plate, vp0)
    vol_before = float(vp0.Mass())

    active = [inst for inst in instances if not inst.skipped]
    if active:
        tools = TopTools_ListOfShape()
        for inst in active:
            if operation == 'cut':
                ax = gp_Ax2(gp_Pnt(inst.x_mm, inst.y_mm, pz - inst.depth_mm), gp_Dir(0.0, 0.0, 1.0))
                tools.Append(BRepPrimAPI_MakeCylinder(ax, inst.radius_mm, inst.depth_mm + 2.0).Shape())
            else:
                ax = gp_Ax2(gp_Pnt(inst.x_mm, inst.y_mm, pz), gp_Dir(0.0, 0.0, 1.0))
                tools.Append(BRepPrimAPI_MakeCylinder(ax, inst.radius_mm, inst.depth_mm).Shape())
        op = BRepAlgoAPI_Cut() if operation == 'cut' else BRepAlgoAPI_Fuse()
        args = TopTools_ListOfShape()
        args.Append(plate)
        op.SetArguments(args)
        op.SetTools(tools)
        op.Build()
        result_shape = op.Shape()
    else:
        result_shape = plate

    is_valid = bool(BRepCheck_Analyzer(result_shape).IsValid())
    exp = TopExp_Explorer(result_shape, TopAbs_SOLID)
    n_solids = 0
    while exp.More():
        n_solids += 1
        exp.Next()

    vp1 = GProp_GProps()
    brepgprop.VolumeProperties(result_shape, vp1)
    vol_after = float(vp1.Mass())

    return PatternBRepResult(
        shape=result_shape,
        is_valid=is_valid,
        n_solids=n_solids,
        active_instances=len(active),
        volume_before_mm3=vol_before,
        volume_after_mm3=vol_after,
        volume_delta_mm3=vol_after - vol_before,
    )


def export_vary_pattern_step(result: PatternBRepResult, out_path: str | Path) -> Path:
    """Export varied-sketch patterned B-Rep solid to AP214 STEP."""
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
