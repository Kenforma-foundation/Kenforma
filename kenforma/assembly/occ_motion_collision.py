"""OpenCASCADE B-Rep assembly motion clearance and collision verifier.

Evaluates exact pairwise B-Rep minimum distances along a time-stepped SE(3)
trajectory produced by :class:`kenforma.assembly.motion_kinematics.MotionStudyEngine`,
using ``gp_Trsf``, ``BRepBuilderAPI_Transform``, and ``BRepExtrema_DistShapeShape``.

All ``OCC.Core`` imports are deferred inside :func:`_load_occ` so importing
this module in plain-tier / headless environments pulls zero OCC, PyQt6, or
OpenGL dependencies.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from types import SimpleNamespace
from typing import Any, Mapping

import numpy as np

__all__ = [
    'OCCMotionStepClearance',
    'OCCMotionCollisionResult',
    'evaluate_occ_motion_clearance',
]


def _load_occ() -> SimpleNamespace:
    """Lazily import required OpenCASCADE symbols."""
    try:
        from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
        from OCC.Core.BRepExtrema import BRepExtrema_DistShapeShape
        from OCC.Core.gp import gp_Trsf
    except ImportError as exc:
        raise RuntimeError(
            'pythonocc-core is required for OCC B-Rep motion clearance verification.'
        ) from exc

    return SimpleNamespace(
        BRepBuilderAPI_Transform=BRepBuilderAPI_Transform,
        BRepExtrema_DistShapeShape=BRepExtrema_DistShapeShape,
        gp_Trsf=gp_Trsf,
    )


def _se3_m_to_gp_trsf_mm(occ: SimpleNamespace, mat: Any) -> Any:
    """Convert a 4x4 SE(3) rigid transform (SI metres) to an OCC ``gp_Trsf`` (mm)."""
    arr = np.asarray(mat, dtype=np.float64)
    if arr.shape != (4, 4) or not np.isfinite(arr).all():
        raise ValueError(f'SE(3) transform must be a finite 4x4 matrix, got shape {arr.shape}.')
    trsf = occ.gp_Trsf()
    trsf.SetValues(
        float(arr[0, 0]), float(arr[0, 1]), float(arr[0, 2]), float(arr[0, 3]) * 1000.0,
        float(arr[1, 0]), float(arr[1, 1]), float(arr[1, 2]), float(arr[1, 3]) * 1000.0,
        float(arr[2, 0]), float(arr[2, 1]), float(arr[2, 2]), float(arr[2, 3]) * 1000.0,
    )
    return trsf


@dataclass(frozen=True)
class OCCMotionStepClearance:
    """Exact B-Rep minimum distance between one pair of solids at one time step."""

    time_s: float
    pair: tuple[str, str]
    min_distance_mm: float
    is_colliding: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'time_s': round(self.time_s, 6),
            'pair': [self.pair[0], self.pair[1]],
            'min_distance_mm': round(self.min_distance_mm, 6),
            'is_colliding': self.is_colliding,
        }


@dataclass(frozen=True)
class OCCMotionCollisionResult:
    """Full B-Rep motion clearance and collision report across all evaluated steps."""

    step_clearances: tuple[OCCMotionStepClearance, ...]
    min_brep_clearance_mm: float
    has_brep_collision: bool
    first_collision_time_s: float | None
    colliding_pair: tuple[str, str] | None
    steps_evaluated: int

    def to_dict(self) -> dict[str, Any]:
        return {
            'steps_evaluated': self.steps_evaluated,
            'min_brep_clearance_mm': (
                round(self.min_brep_clearance_mm, 6)
                if math.isfinite(self.min_brep_clearance_mm)
                else None
            ),
            'has_brep_collision': self.has_brep_collision,
            'first_collision_time_s': (
                round(self.first_collision_time_s, 6)
                if self.first_collision_time_s is not None
                else None
            ),
            'colliding_pair': (
                [self.colliding_pair[0], self.colliding_pair[1]]
                if self.colliding_pair is not None
                else None
            ),
            'step_clearances': [s.to_dict() for s in self.step_clearances],
        }


def evaluate_occ_motion_clearance(
    shapes_by_name: Mapping[str, Any],
    trajectory_result: Any,
    collision_tol_mm: float = 1e-3,
) -> OCCMotionCollisionResult:
    """Evaluate exact pairwise OCC B-Rep minimum distance along a motion trajectory.

    Parameters
    ----------
    shapes_by_name:
        Mapping from assembly instance name to its local-frame ``TopoDS_Shape`` (mm).
    trajectory_result:
        :class:`MotionTrajectoryResult` from :class:`MotionStudyEngine.run` containing
        ``times_s`` and ``trajectories`` (4x4 SE(3) transforms in SI metres).
    collision_tol_mm:
        Non-negative distance threshold in millimetres at or below which two solids
        are flagged as colliding / in contact.
    """
    if isinstance(collision_tol_mm, bool) or not isinstance(collision_tol_mm, (int, float)):
        raise TypeError(
            f'collision_tol_mm must be a non-negative number, got {type(collision_tol_mm).__name__}.'
        )
    tol_mm = float(collision_tol_mm)
    if not math.isfinite(tol_mm) or tol_mm < 0.0:
        raise ValueError(f'collision_tol_mm must be finite and >= 0, got {collision_tol_mm!r}.')

    if trajectory_result is None or not hasattr(trajectory_result, 'times_s') or not hasattr(trajectory_result, 'trajectories'):
        raise TypeError('trajectory_result must expose times_s and trajectories.')

    times_s = tuple(float(t) for t in trajectory_result.times_s)
    trajectories: Mapping[str, Any] = trajectory_result.trajectories
    names = sorted(trajectories.keys())

    # Validate every trajectory instance has a non-None shape before loading OCC.
    for name in names:
        if name not in shapes_by_name or shapes_by_name[name] is None:
            raise ValueError(f'Missing OCC shape for assembly instance {name!r}.')
        if len(trajectories[name]) != len(times_s):
            raise ValueError(
                f'Trajectory length for {name!r} ({len(trajectories[name])}) does not match '
                f'times_s length ({len(times_s)}).'
            )

    if len(names) < 2 or not times_s:
        return OCCMotionCollisionResult(
            step_clearances=(),
            min_brep_clearance_mm=math.inf,
            has_brep_collision=False,
            first_collision_time_s=None,
            colliding_pair=None,
            steps_evaluated=len(times_s),
        )

    occ = _load_occ()

    for name in names:
        shape = shapes_by_name[name]
        if hasattr(shape, 'IsNull') and shape.IsNull():
            raise ValueError(f'OCC shape for assembly instance {name!r} is null.')

    eye4 = np.eye(4, dtype=np.float64)
    records: list[OCCMotionStepClearance] = []
    min_clearance = math.inf
    first_coll_time: float | None = None
    first_coll_pair: tuple[str, str] | None = None

    for step_idx, t_s in enumerate(times_s):
        world_shapes: dict[str, Any] = {}
        for name in names:
            T_k = np.asarray(trajectories[name][step_idx], dtype=np.float64)
            base_shape = shapes_by_name[name]
            if np.allclose(T_k, eye4, atol=1e-12):
                world_shapes[name] = base_shape
            else:
                trsf = _se3_m_to_gp_trsf_mm(occ, T_k)
                world_shapes[name] = occ.BRepBuilderAPI_Transform(base_shape, trsf, True).Shape()

        for i in range(len(names)):
            for j in range(i + 1, len(names)):
                a, b = names[i], names[j]
                pair = (a, b)
                extrema = occ.BRepExtrema_DistShapeShape(world_shapes[a], world_shapes[b])
                extrema.Perform()
                if not extrema.IsDone():
                    raise RuntimeError(
                        f'BRepExtrema_DistShapeShape failed for pair {pair!r} at t={t_s}s.'
                    )
                dist_mm = float(extrema.Value())
                colliding = dist_mm <= tol_mm
                min_clearance = min(min_clearance, dist_mm)
                if colliding and first_coll_time is None:
                    first_coll_time = t_s
                    first_coll_pair = pair
                records.append(
                    OCCMotionStepClearance(
                        time_s=t_s,
                        pair=pair,
                        min_distance_mm=dist_mm,
                        is_colliding=colliding,
                    )
                )

    return OCCMotionCollisionResult(
        step_clearances=tuple(records),
        min_brep_clearance_mm=min_clearance,
        has_brep_collision=first_coll_time is not None,
        first_collision_time_s=first_coll_time,
        colliding_pair=first_coll_pair,
        steps_evaluated=len(times_s),
    )
