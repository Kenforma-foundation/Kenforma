"""Live OCC Assembly SE(3) Trajectory Sweep: Dynamic Clash, Clearance Curves & Swept Envelopes.

Sweeps a moving OCC solid along a deterministic sequence of SE(3) rigid poses
(translation + ZYX Euler rotation) relative to a static obstacle solid:
  - Computes exact OCC ``BRepExtrema_DistShapeShape`` minimum surface clearance
    at every timestamp
  - Detects dynamic clash intervals & first clash timestamp via ``BRepAlgoAPI_Common``
    intersection volume
  - Computes the axis-aligned swept envelope bounding box across the full trajectory
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Sequence


@dataclass(frozen=True)
class SE3PoseSample:
    """Rigid SE(3) pose sample at timestamp ``t_s``."""

    t_s: float
    tx_mm: float = 0.0
    ty_mm: float = 0.0
    tz_mm: float = 0.0
    rx_deg: float = 0.0
    ry_deg: float = 0.0
    rz_deg: float = 0.0


@dataclass(frozen=True)
class TrajectoryClearancePoint:
    """Evaluated clearance & interference volume at a single trajectory step."""

    t_s: float
    min_clearance_mm: float
    clash_volume_mm3: float
    is_clashing: bool

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CoupledClashKinematicsResult:
    """Full trajectory clearance curve, dynamic clash report & swept envelope."""

    trajectory_name: str
    sample_count: int
    min_clearance_mm: float
    min_clearance_time_s: float
    clash_detected: bool
    first_clash_time_s: float | None
    peak_clash_volume_mm3: float
    swept_bbox_min_mm: tuple[float, float, float]
    swept_bbox_max_mm: tuple[float, float, float]
    swept_envelope_volume_mm3: float
    samples: tuple[TrajectoryClearancePoint, ...]

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data['swept_bbox_min_mm'] = list(self.swept_bbox_min_mm)
        data['swept_bbox_max_mm'] = list(self.swept_bbox_max_mm)
        data['samples'] = [s.to_dict() for s in self.samples]
        return data


def generate_linear_rotary_trajectory(
    *,
    n_steps: int = 11,
    duration_s: float = 1.0,
    start_xyz_mm: tuple[float, float, float] = (0.0, 0.0, 0.0),
    end_xyz_mm: tuple[float, float, float] = (50.0, 0.0, 0.0),
    start_rz_deg: float = 0.0,
    end_rz_deg: float = 0.0,
) -> tuple[SE3PoseSample, ...]:
    """Generate a deterministic SE(3) trajectory interpolating translation and Z-rotation."""
    if n_steps < 2:
        raise ValueError('n_steps must be >= 2.')
    if duration_s <= 0.0:
        raise ValueError('duration_s must be > 0.')
    out: list[SE3PoseSample] = []
    for i in range(n_steps):
        u = i / (n_steps - 1)
        out.append(
            SE3PoseSample(
                t_s=round(u * duration_s, 6),
                tx_mm=start_xyz_mm[0] + u * (end_xyz_mm[0] - start_xyz_mm[0]),
                ty_mm=start_xyz_mm[1] + u * (end_xyz_mm[1] - start_xyz_mm[1]),
                tz_mm=start_xyz_mm[2] + u * (end_xyz_mm[2] - start_xyz_mm[2]),
                rz_deg=start_rz_deg + u * (end_rz_deg - start_rz_deg),
            )
        )
    return tuple(out)


def _apply_se3_pose(shape: Any, pose: SE3PoseSample) -> Any:
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Ax1, gp_Dir, gp_Pnt, gp_Trsf, gp_Vec

    origin = gp_Pnt(0.0, 0.0, 0.0)
    trsf = gp_Trsf()
    if pose.tx_mm or pose.ty_mm or pose.tz_mm:
        trsf.SetTranslation(gp_Vec(pose.tx_mm, pose.ty_mm, pose.tz_mm))
    if pose.rz_deg:
        rz = gp_Trsf()
        rz.SetRotation(gp_Ax1(origin, gp_Dir(0.0, 0.0, 1.0)), math.radians(pose.rz_deg))
        trsf.Multiply(rz)
    if pose.ry_deg:
        ry = gp_Trsf()
        ry.SetRotation(gp_Ax1(origin, gp_Dir(0.0, 1.0, 0.0)), math.radians(pose.ry_deg))
        trsf.Multiply(ry)
    if pose.rx_deg:
        rx = gp_Trsf()
        rx.SetRotation(gp_Ax1(origin, gp_Dir(1.0, 0.0, 0.0)), math.radians(pose.rx_deg))
        trsf.Multiply(rx)
    return BRepBuilderAPI_Transform(shape, trsf, True).Shape()


def _intersection_volume_mm3(shape_a: Any, shape_b: Any) -> float:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    common = BRepAlgoAPI_Common(shape_a, shape_b)
    common.Build()
    if not common.IsDone():
        return 0.0
    vp = GProp_GProps()
    brepgprop.VolumeProperties(common.Shape(), vp)
    return max(float(vp.Mass()), 0.0)


def sweep_assembly_clash_kinematics(
    moving_shape: Any,
    static_shape: Any,
    trajectory: Sequence[SE3PoseSample],
    *,
    trajectory_name: str = 'SE3Sweep',
    clash_volume_tol_mm3: float = 1e-3,
) -> CoupledClashKinematicsResult:
    """Sweep ``moving_shape`` along ``trajectory`` against ``static_shape``."""
    if len(trajectory) < 2:
        raise ValueError('trajectory must contain at least 2 pose samples.')

    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape

    env_box = Bnd_Box()
    points: list[TrajectoryClearancePoint] = []
    min_clr = float('inf')
    min_clr_t = trajectory[0].t_s
    first_clash_t: float | None = None
    peak_clash_vol = 0.0

    for pose in trajectory:
        posed = _apply_se3_pose(moving_shape, pose)
        brepbndlib.AddOptimal(posed, env_box, True, False)

        dist_calc = BRepExtrema_DistShapeShape(posed, static_shape)
        dist_calc.Perform()
        clr = float(dist_calc.Value()) if dist_calc.IsDone() else 0.0

        clash_vol = 0.0
        if clr <= 1e-4:
            clash_vol = _intersection_volume_mm3(posed, static_shape)
        is_clash = clash_vol > clash_volume_tol_mm3

        if clr < min_clr:
            min_clr = clr
            min_clr_t = pose.t_s
        if is_clash and first_clash_t is None:
            first_clash_t = pose.t_s
        if clash_vol > peak_clash_vol:
            peak_clash_vol = clash_vol

        points.append(
            TrajectoryClearancePoint(
                t_s=pose.t_s,
                min_clearance_mm=round(clr, 5),
                clash_volume_mm3=round(clash_vol, 4),
                is_clashing=is_clash,
            )
        )

    xmin, ymin, zmin, xmax, ymax, zmax = env_box.Get()
    env_vol = max(xmax - xmin, 0.0) * max(ymax - ymin, 0.0) * max(zmax - zmin, 0.0)
    return CoupledClashKinematicsResult(
        trajectory_name=trajectory_name,
        sample_count=len(points),
        min_clearance_mm=round(min_clr, 5),
        min_clearance_time_s=min_clr_t,
        clash_detected=(first_clash_t is not None),
        first_clash_time_s=first_clash_t,
        peak_clash_volume_mm3=round(peak_clash_vol, 4),
        swept_bbox_min_mm=(round(xmin, 4), round(ymin, 4), round(zmin, 4)),
        swept_bbox_max_mm=(round(xmax, 4), round(ymax, 4), round(zmax, 4)),
        swept_envelope_volume_mm3=round(env_vol, 3),
        samples=tuple(points),
    )
