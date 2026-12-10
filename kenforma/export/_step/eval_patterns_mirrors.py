"""Modular OCC linear/circular/curve/table/fill pattern & mirror body/feature evaluator."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any, Sequence


@dataclass(frozen=True)
class PatternMirrorResult:
    """Result of an OCC pattern or mirror evaluation."""

    op_kind: str
    shape: Any
    is_valid: bool
    instance_count: int
    skipped_count: int
    volume_mm3: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "op_kind": self.op_kind,
            "is_valid": bool(self.is_valid),
            "instance_count": int(self.instance_count),
            "skipped_count": int(self.skipped_count),
            "volume_mm3": float(self.volume_mm3),
        }


def plan_linear_pattern_offsets(
    count_x: int,
    pitch_x_mm: float,
    *,
    count_y: int = 1,
    pitch_y_mm: float = 0.0,
    skip_indices: Sequence[int] = (),
) -> tuple[list[tuple[float, float, float]], int]:
    """Return active (dx, dy, 0) offsets and skipped count for a 1D/2D linear pattern."""
    if count_x < 1 or count_y < 1:
        raise ValueError("count_x and count_y must be >= 1")
    skip_set = set(skip_indices)
    offsets: list[tuple[float, float, float]] = []
    skipped = 0
    idx = 0
    for j in range(count_y):
        for i in range(count_x):
            if idx in skip_set:
                skipped += 1
            else:
                offsets.append((float(i * pitch_x_mm), float(j * pitch_y_mm), 0.0))
            idx += 1
    return offsets, skipped


def plan_circular_pattern_angles(
    count: int,
    *,
    total_angle_deg: float = 360.0,
    skip_indices: Sequence[int] = (),
) -> tuple[list[float], int]:
    """Return active rotation angles in degrees for a circular pattern."""
    if count < 1:
        raise ValueError("count must be >= 1")
    if total_angle_deg <= 0.0:
        raise ValueError("total_angle_deg must be > 0")
    skip_set = set(skip_indices)
    step = total_angle_deg / float(count) if abs(total_angle_deg - 360.0) < 1e-6 else total_angle_deg / max(1, count - 1)
    angles: list[float] = []
    skipped = 0
    for i in range(count):
        if i in skip_set:
            skipped += 1
        else:
            angles.append(float(i * step))
    return angles, skipped


def plan_fill_pattern_points(
    width_mm: float,
    height_mm: float,
    pitch_x_mm: float,
    pitch_y_mm: float,
    *,
    margin_mm: float = 0.0,
    staggered: bool = False,
) -> list[tuple[float, float, float]]:
    """Generate deterministic 2D fill-pattern instance centers inside a rectangular boundary."""
    if width_mm <= 2.0 * margin_mm or height_mm <= 2.0 * margin_mm:
        raise ValueError("Fill boundary too small for margin_mm")
    if pitch_x_mm <= 0.0 or pitch_y_mm <= 0.0:
        raise ValueError("pitch_x_mm and pitch_y_mm must be > 0")

    pts: list[tuple[float, float, float]] = []
    row = 0
    y = margin_mm
    while y <= height_mm - margin_mm + 1e-9:
        x_start = margin_mm + (0.5 * pitch_x_mm if (staggered and row % 2 == 1) else 0.0)
        x = x_start
        while x <= width_mm - margin_mm + 1e-9:
            pts.append((float(x), float(y), 0.0))
            x += pitch_x_mm
        y += pitch_y_mm
        row += 1
    return pts


def _combine_shapes(shapes: Sequence[Any], *, fuse: bool) -> Any:
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse
    from OCC.Core.TopoDS import TopoDS_Compound

    if not shapes:
        raise ValueError("No shapes to combine")
    if fuse:
        cur = shapes[0]
        for nxt in shapes[1:]:
            cur = BRepAlgoAPI_Fuse(cur, nxt).Shape()
        return cur
    comp = TopoDS_Compound()
    builder = BRep_Builder()
    builder.MakeCompound(comp)
    for s in shapes:
        builder.Add(comp, s)
    return comp


def _measure_pattern(op_kind: str, shape: Any, inst_count: int, skipped: int) -> PatternMirrorResult:
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    valid = bool(BRepCheck_Analyzer(shape).IsValid())
    vp = GProp_GProps()
    brepgprop.VolumeProperties(shape, vp)
    return PatternMirrorResult(
        op_kind=op_kind,
        shape=shape,
        is_valid=valid,
        instance_count=inst_count,
        skipped_count=skipped,
        volume_mm3=float(vp.Mass()),
    )


def eval_linear_pattern_occ(
    seed_shape: Any,
    count_x: int,
    pitch_x_mm: float,
    *,
    count_y: int = 1,
    pitch_y_mm: float = 0.0,
    skip_indices: Sequence[int] = (),
    fuse: bool = False,
) -> PatternMirrorResult:
    """Create a 1D/2D linear pattern of an OCC shape."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    offsets, skipped = plan_linear_pattern_offsets(
        count_x, pitch_x_mm, count_y=count_y, pitch_y_mm=pitch_y_mm, skip_indices=skip_indices
    )
    instances: list[Any] = []
    for dx, dy, dz in offsets:
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(dx, dy, dz))
        instances.append(BRepBuilderAPI_Transform(seed_shape, trsf, True).Shape())
    combined = _combine_shapes(instances, fuse=fuse)
    return _measure_pattern("pattern_linear", combined, len(instances), skipped)


def eval_circular_pattern_occ(
    seed_shape: Any,
    count: int,
    *,
    axis_origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
    axis_dir: tuple[float, float, float] = (0.0, 0.0, 1.0),
    total_angle_deg: float = 360.0,
    skip_indices: Sequence[int] = (),
    fuse: bool = False,
) -> PatternMirrorResult:
    """Create a circular pattern of an OCC shape around an arbitrary 3D axis."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf

    angles, skipped = plan_circular_pattern_angles(
        count, total_angle_deg=total_angle_deg, skip_indices=skip_indices
    )
    ax = gp_Ax1(
        gp_Pnt(axis_origin_mm[0], axis_origin_mm[1], axis_origin_mm[2]),
        gp_Dir(axis_dir[0], axis_dir[1], axis_dir[2]),
    )
    instances: list[Any] = []
    for ang in angles:
        trsf = gp_Trsf()
        trsf.SetRotation(ax, math.radians(ang))
        instances.append(BRepBuilderAPI_Transform(seed_shape, trsf, True).Shape())
    combined = _combine_shapes(instances, fuse=fuse)
    return _measure_pattern("pattern_circular", combined, len(instances), skipped)


def eval_table_pattern_occ(
    seed_shape: Any,
    offsets_xyz_mm: Sequence[tuple[float, float, float]],
    *,
    fuse: bool = False,
) -> PatternMirrorResult:
    """Create a table/sketch/curve-driven pattern from explicit 3D translation offsets."""
    if not offsets_xyz_mm:
        raise ValueError("offsets_xyz_mm must be non-empty")

    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    instances: list[Any] = []
    for dx, dy, dz in offsets_xyz_mm:
        trsf = gp_Trsf()
        trsf.SetTranslation(gp_Vec(float(dx), float(dy), float(dz)))
        instances.append(BRepBuilderAPI_Transform(seed_shape, trsf, True).Shape())
    combined = _combine_shapes(instances, fuse=fuse)
    return _measure_pattern("pattern_table", combined, len(instances), 0)


def eval_mirror_body_occ(
    shape: Any,
    *,
    plane_origin_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
    plane_normal: tuple[float, float, float] = (1.0, 0.0, 0.0),
    merge_with_original: bool = True,
) -> PatternMirrorResult:
    """Mirror an OCC body across a plane and optionally merge/compound with original."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetMirror(
        gp_Ax2(
            gp_Pnt(plane_origin_mm[0], plane_origin_mm[1], plane_origin_mm[2]),
            gp_Dir(plane_normal[0], plane_normal[1], plane_normal[2]),
        )
    )
    mirrored = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
    if merge_with_original:
        combined = _combine_shapes([shape, mirrored], fuse=True)
        return _measure_pattern("mirror_merged", combined, 2, 0)
    return _measure_pattern("mirror_only", mirrored, 1, 0)
