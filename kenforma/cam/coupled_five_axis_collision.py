"""Live OCC B-Rep 5-axis tool-holder/shank collision clearance & lead/tilt solver.

Evaluates tool-assembly (flute, shank, holder cone) clearance against a live
OCC B-Rep workpiece using ``BRepExtrema_DistShapeShape`` and automatically
searches lead/tilt orientation angles to achieve collision-free clearance.
All OCC imports are strictly lazy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class FiveAxisToolSpec:
    tool_radius_mm: float = 4.0
    flute_length_mm: float = 20.0
    shank_radius_mm: float = 5.0
    shank_length_mm: float = 25.0
    holder_radius_mm: float = 22.0
    holder_length_mm: float = 45.0
    min_clearance_mm: float = 1.5


@dataclass(frozen=True)
class ToolPosePoint:
    point_id: str
    tip_xyz_mm: tuple[float, float, float]
    axis_ijk: tuple[float, float, float] = (0.0, 0.0, 1.0)


@dataclass(frozen=True)
class PoseClearanceResult:
    point_id: str
    original_clearance_mm: float
    resolved_clearance_mm: float
    lead_deg: float
    tilt_deg: float
    resolved_axis_ijk: tuple[float, float, float]
    collision_free: bool


@dataclass(frozen=True)
class FiveAxisCollisionReport:
    pose_count: int
    initial_collisions: int
    resolved_collisions: int
    min_clearance_mm: float
    all_collision_free: bool
    poses: tuple[PoseClearanceResult, ...]
    remaining_collisions: int = 0


def tilt_tool_axis(
    base_axis: tuple[float, float, float],
    lead_deg: float,
    tilt_deg: float,
) -> tuple[float, float, float]:
    """Rotate a unit tool axis by (lead_deg about Y, tilt_deg about X)."""
    ax, ay, az = base_axis
    norm = math.sqrt(ax * ax + ay * ay + az * az)
    if norm <= 1e-12:
        raise ValueError("base_axis must be non-zero")
    x, y, z = ax / norm, ay / norm, az / norm

    # Rotate about Y (lead)
    rl = math.radians(lead_deg)
    cl, sl = math.cos(rl), math.sin(rl)
    x1 = x * cl + z * sl
    y1 = y
    z1 = -x * sl + z * cl

    # Rotate about X (tilt)
    rt = math.radians(tilt_deg)
    ct, st = math.cos(rt), math.sin(rt)
    x2 = x1
    y2 = y1 * ct - z1 * st
    z2 = y1 * st + z1 * ct

    n2 = math.sqrt(x2 * x2 + y2 * y2 + z2 * z2)
    return (x2 / n2, y2 / n2, z2 / n2)


def _point_to_aabb_distance(
    pt: tuple[float, float, float],
    bmin: tuple[float, float, float],
    bmax: tuple[float, float, float],
) -> float:
    dx = max(bmin[0] - pt[0], 0.0, pt[0] - bmax[0])
    dy = max(bmin[1] - pt[1], 0.0, pt[1] - bmax[1])
    dz = max(bmin[2] - pt[2], 0.0, pt[2] - bmax[2])
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def check_analytic_holder_clearance(
    pose: ToolPosePoint,
    obstacle_aabb: tuple[tuple[float, float, float], tuple[float, float, float]],
    spec: FiveAxisToolSpec,
    axis_override: tuple[float, float, float] | None = None,
) -> float:
    """Fast pure-Python shank/holder clearance against an AABB obstacle."""
    axis = axis_override or pose.axis_ijk
    bmin, bmax = obstacle_aabb
    min_clr = float("inf")
    # Sample along shank and holder centerline
    samples = (
        (spec.flute_length_mm + 0.5 * spec.shank_length_mm, spec.shank_radius_mm),
        (spec.flute_length_mm + spec.shank_length_mm, spec.shank_radius_mm),
        (spec.flute_length_mm + spec.shank_length_mm + 0.5 * spec.holder_length_mm, spec.holder_radius_mm),
    )
    for dist_along, rad in samples:
        px = pose.tip_xyz_mm[0] + axis[0] * dist_along
        py = pose.tip_xyz_mm[1] + axis[1] * dist_along
        pz = pose.tip_xyz_mm[2] + axis[2] * dist_along
        clr = _point_to_aabb_distance((px, py, pz), bmin, bmax) - rad
        if clr < min_clr:
            min_clr = clr
    return min_clr


def _build_occ_holder_shape(
    tip: tuple[float, float, float],
    axis: tuple[float, float, float],
    spec: FiveAxisToolSpec,
) -> Any:
    """Build an OCC compound of the shank + holder cylinders above the flute."""
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt
    from OCC.Core.TopoDS import TopoDS_Compound

    d = gp_Dir(axis[0], axis[1], axis[2])
    shank_base = gp_Pnt(
        tip[0] + axis[0] * spec.flute_length_mm,
        tip[1] + axis[1] * spec.flute_length_mm,
        tip[2] + axis[2] * spec.flute_length_mm,
    )
    shank = BRepPrimAPI_MakeCylinder(
        gp_Ax2(shank_base, d),
        spec.shank_radius_mm,
        spec.shank_length_mm,
    ).Shape()

    holder_offset = spec.flute_length_mm + spec.shank_length_mm
    holder_base = gp_Pnt(
        tip[0] + axis[0] * holder_offset,
        tip[1] + axis[1] * holder_offset,
        tip[2] + axis[2] * holder_offset,
    )
    holder = BRepPrimAPI_MakeCylinder(
        gp_Ax2(holder_base, d),
        spec.holder_radius_mm,
        spec.holder_length_mm,
    ).Shape()

    builder = BRep_Builder()
    comp = TopoDS_Compound()
    builder.MakeCompound(comp)
    builder.Add(comp, shank)
    builder.Add(comp, holder)
    return comp


def check_brep_five_axis_collisions(
    workpiece_shape: Any,
    poses: Sequence[ToolPosePoint],
    spec: FiveAxisToolSpec | None = None,
    candidate_angles_deg: Sequence[tuple[float, float]] = (
        (0.0, 0.0),
        (15.0, 0.0),
        (-15.0, 0.0),
        (0.0, 15.0),
        (0.0, -15.0),
        (25.0, 0.0),
        (-25.0, 0.0),
        (0.0, 25.0),
        (0.0, -25.0),
    ),
) -> FiveAxisCollisionReport:
    """Check shank/holder collision against OCC B-Rep and solve lead/tilt avoidance."""
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    cfg = spec or FiveAxisToolSpec()
    results: list[PoseClearanceResult] = []
    init_collisions = 0
    remaining_collisions = 0

    for pose in poses:
        base_holder = _build_occ_holder_shape(pose.tip_xyz_mm, pose.axis_ijk, cfg)
        dist_init = BRepExtrema_DistShapeShape(workpiece_shape, base_holder)
        clr_init = float(dist_init.Value()) if dist_init.IsDone() else 0.0
        if clr_init < cfg.min_clearance_mm:
            init_collisions += 1

        best_clr = clr_init
        best_lead, best_tilt = 0.0, 0.0
        best_axis = pose.axis_ijk

        if clr_init < cfg.min_clearance_mm:
            for lead_d, tilt_d in candidate_angles_deg:
                if lead_d == 0.0 and tilt_d == 0.0:
                    continue
                cand_axis = tilt_tool_axis(pose.axis_ijk, lead_d, tilt_d)
                cand_holder = _build_occ_holder_shape(pose.tip_xyz_mm, cand_axis, cfg)
                dist_cand = BRepExtrema_DistShapeShape(workpiece_shape, cand_holder)
                clr = float(dist_cand.Value()) if dist_cand.IsDone() else 0.0
                if clr > best_clr:
                    best_clr = clr
                    best_lead, best_tilt = lead_d, tilt_d
                    best_axis = cand_axis
                if best_clr >= cfg.min_clearance_mm:
                    break

        free = best_clr >= cfg.min_clearance_mm
        if not free:
            remaining_collisions += 1
        results.append(
            PoseClearanceResult(
                point_id=pose.point_id,
                original_clearance_mm=clr_init,
                resolved_clearance_mm=best_clr,
                lead_deg=best_lead,
                tilt_deg=best_tilt,
                resolved_axis_ijk=best_axis,
                collision_free=free,
            )
        )

    min_clr = min((r.resolved_clearance_mm for r in results), default=0.0)
    resolved_collisions = max(0, init_collisions - remaining_collisions)
    return FiveAxisCollisionReport(
        pose_count=len(results),
        initial_collisions=init_collisions,
        resolved_collisions=resolved_collisions,
        min_clearance_mm=min_clr,
        all_collision_free=(remaining_collisions == 0),
        poses=tuple(results),
        remaining_collisions=remaining_collisions,
    )
