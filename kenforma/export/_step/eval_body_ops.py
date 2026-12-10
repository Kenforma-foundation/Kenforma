"""Modular OCC move/rotate/scale/split/delete/keep-body & rigid set_pose evaluator.

Pure-Python SE(3) rigid-matrix validation (R = Rx·Ry·Rz) and body keep/delete
filtering run without OpenCASCADE. Live OCC transforms and planar solid splits
lazy-import ``pythonocc-core`` only when operating on ``TopoDS_Shape`` solids.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Mapping, Sequence

Vec3 = tuple[float, float, float]
Mat4 = tuple[tuple[float, float, float, float], ...]


@dataclass(frozen=True)
class RigidPoseSpec:
    """Rigid SE(3) placement: translation (mm) + intrinsic Rx·Ry·Rz Euler angles (deg)."""

    tx_mm: float = 0.0
    ty_mm: float = 0.0
    tz_mm: float = 0.0
    rx_deg: float = 0.0
    ry_deg: float = 0.0
    rz_deg: float = 0.0

    def to_matrix_4x4(self) -> Mat4:
        """Return 4x4 homogeneous rigid transform matrix with R = Rx · Ry · Rz."""
        rx = math.radians(self.rx_deg)
        ry = math.radians(self.ry_deg)
        rz = math.radians(self.rz_deg)
        cx, sx = math.cos(rx), math.sin(rx)
        cy, sy = math.cos(ry), math.sin(ry)
        cz, sz = math.cos(rz), math.sin(rz)

        # R = Rx @ Ry @ Rz
        r00 = cy * cz
        r01 = -cy * sz
        r02 = sy
        r10 = cx * sz + sx * sy * cz
        r11 = cx * cz - sx * sy * sz
        r12 = -sx * cy
        r20 = sx * sz - cx * sy * cz
        r21 = sx * cz + cx * sy * sz
        r22 = cx * cy
        return (
            (r00, r01, r02, float(self.tx_mm)),
            (r10, r11, r12, float(self.ty_mm)),
            (r20, r21, r22, float(self.tz_mm)),
            (0.0, 0.0, 0.0, 1.0),
        )


def validate_rigid_matrix_4x4(matrix: Sequence[Sequence[float]], *, tol: float = 1e-6) -> Mat4:
    """Validate that a 4x4 matrix is a proper rigid SE(3) transform (det(R) = +1)."""
    if len(matrix) != 4 or any(len(row) != 4 for row in matrix):
        raise ValueError("Transform matrix must be 4x4")
    mat = tuple(tuple(float(v) for v in row) for row in matrix)
    if (
        abs(mat[3][0]) > tol
        or abs(mat[3][1]) > tol
        or abs(mat[3][2]) > tol
        or abs(mat[3][3] - 1.0) > tol
    ):
        raise ValueError("Bottom row of rigid 4x4 matrix must be [0, 0, 0, 1]")

    # Check R^T R == I (rejects scale or shear)
    for i in range(3):
        for j in range(3):
            dot = sum(mat[k][i] * mat[k][j] for k in range(3))
            expected = 1.0 if i == j else 0.0
            if abs(dot - expected) > tol:
                raise ValueError(
                    f"Matrix rotation block is not orthonormal (scale/shear detected at ({i},{j}): {dot:.6f})"
                )

    # Check det(R) == +1 (rejects reflection)
    det = (
        mat[0][0] * (mat[1][1] * mat[2][2] - mat[1][2] * mat[2][1])
        - mat[0][1] * (mat[1][0] * mat[2][2] - mat[1][2] * mat[2][0])
        + mat[0][2] * (mat[1][0] * mat[2][1] - mat[1][1] * mat[2][0])
    )
    if abs(det - 1.0) > tol:
        raise ValueError(f"Rigid rotation determinant must be +1, got {det:.6f}")
    return mat


def transform_point_4x4(point_mm: Vec3, mat: Mat4) -> Vec3:
    x, y, z = point_mm
    return (
        mat[0][0] * x + mat[0][1] * y + mat[0][2] * z + mat[0][3],
        mat[1][0] * x + mat[1][1] * y + mat[1][2] * z + mat[1][3],
        mat[2][0] * x + mat[2][1] * y + mat[2][2] * z + mat[2][3],
    )


@dataclass(frozen=True)
class BodyFilterSpec:
    """Declarative keep-body or delete-body selection filter."""

    mode: str  # "keep" | "delete"
    body_ids: tuple[str, ...]


def apply_body_filter(
    bodies: Mapping[str, Any],
    spec: BodyFilterSpec,
) -> tuple[dict[str, Any], tuple[str, ...]]:
    """Filter a body dictionary according to keep/delete rules; returns (remaining, removed)."""
    mode = spec.mode.strip().lower()
    if mode not in ("keep", "delete"):
        raise ValueError(f"Unsupported body filter mode {spec.mode!r}")
    targets = set(spec.body_ids)
    missing = sorted(targets - set(bodies.keys()))
    if missing:
        raise KeyError(f"Unknown body IDs in filter: {missing}")

    remaining: dict[str, Any] = {}
    removed: list[str] = []
    for bid, shape in bodies.items():
        keep_it = (bid in targets) if mode == "keep" else (bid not in targets)
        if keep_it:
            remaining[bid] = shape
        else:
            removed.append(bid)
    return remaining, tuple(removed)


@dataclass(frozen=True)
class BodyOpResult:
    """Result of an OCC body transform, scale, or split operation."""

    operation: str
    valid: bool
    volume_mm3: float
    shape: Any
    secondary_shape: Any = None
    secondary_volume_mm3: float = 0.0


def _occ_volume_mm3(shape: Any) -> float:
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.GProp import GProp_GProps

    props = GProp_GProps()
    brepgprop.VolumeProperties(shape, props)
    return abs(float(props.Mass()))


def apply_occ_rigid_pose(
    shape: Any,
    pose: RigidPoseSpec | Sequence[Sequence[float]],
    *,
    copy: bool = True,
) -> BodyOpResult:
    """Apply a validated SE(3) rigid placement to a live OCC TopoDS_Shape."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.gp import gp_Trsf

    mat = (
        pose.to_matrix_4x4()
        if isinstance(pose, RigidPoseSpec)
        else validate_rigid_matrix_4x4(pose)
    )
    trsf = gp_Trsf()
    trsf.SetValues(
        mat[0][0], mat[0][1], mat[0][2], mat[0][3],
        mat[1][0], mat[1][1], mat[1][2], mat[1][3],
        mat[2][0], mat[2][1], mat[2][2], mat[2][3],
    )
    builder = BRepBuilderAPI_Transform(shape, trsf, copy)
    out = builder.Shape()
    return BodyOpResult(
        operation="rigid_pose",
        valid=bool(BRepCheck_Analyzer(out).IsValid()),
        volume_mm3=_occ_volume_mm3(out),
        shape=out,
    )


def apply_occ_uniform_scale(
    shape: Any,
    factor: float,
    *,
    center_mm: Vec3 = (0.0, 0.0, 0.0),
) -> BodyOpResult:
    """Apply positive uniform scaling around center_mm to a live OCC shape."""
    if factor <= 0.0:
        raise ValueError(f"Scale factor must be positive, got {factor}")
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.gp import gp_Pnt, gp_Trsf

    trsf = gp_Trsf()
    trsf.SetScale(gp_Pnt(*center_mm), float(factor))
    out = BRepBuilderAPI_Transform(shape, trsf, True).Shape()
    return BodyOpResult(
        operation="scale",
        valid=bool(BRepCheck_Analyzer(out).IsValid()),
        volume_mm3=_occ_volume_mm3(out),
        shape=out,
    )


def split_occ_body_by_plane(
    shape: Any,
    *,
    origin_mm: Vec3 = (0.0, 0.0, 0.0),
    normal: Vec3 = (0.0, 0.0, 1.0),
    half_extent_mm: float = 5000.0,
) -> BodyOpResult:
    """Split a live OCC solid into positive and negative half-space solids."""
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Common, BRepAlgoAPI_Cut
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    nx, ny, nz = normal
    nlen = math.sqrt(nx * nx + ny * ny + nz * nz)
    if nlen <= 1e-12:
        raise ValueError("Split plane normal must be non-zero")
    ax = gp_Ax2(gp_Pnt(*origin_mm), gp_Dir(nx / nlen, ny / nlen, nz / nlen))
    # Box spanning [-E, +E] x [-E, +E] x [0, +E] in the plane frame
    e = float(half_extent_mm)
    pos_origin = gp_Pnt(
        origin_mm[0] - e * ax.XDirection().X() - e * ax.YDirection().X(),
        origin_mm[1] - e * ax.XDirection().Y() - e * ax.YDirection().Y(),
        origin_mm[2] - e * ax.XDirection().Z() - e * ax.YDirection().Z(),
    )
    pos_ax = gp_Ax2(pos_origin, ax.Direction(), ax.XDirection())
    pos_half = BRepPrimAPI_MakeBox(pos_ax, 2.0 * e, 2.0 * e, e).Shape()

    pos_op = BRepAlgoAPI_Common(shape, pos_half)
    pos_op.Build()
    neg_op = BRepAlgoAPI_Cut(shape, pos_half)
    neg_op.Build()
    if not pos_op.IsDone() or not neg_op.IsDone():
        raise RuntimeError("Planar split boolean failed")

    pos_shape = pos_op.Shape()
    neg_shape = neg_op.Shape()
    valid = bool(
        BRepCheck_Analyzer(pos_shape).IsValid()
        and BRepCheck_Analyzer(neg_shape).IsValid()
    )
    return BodyOpResult(
        operation="split_plane",
        valid=valid,
        volume_mm3=_occ_volume_mm3(pos_shape),
        shape=pos_shape,
        secondary_shape=neg_shape,
        secondary_volume_mm3=_occ_volume_mm3(neg_shape),
    )


__all__ = [
    "BodyFilterSpec",
    "BodyOpResult",
    "Mat4",
    "RigidPoseSpec",
    "Vec3",
    "apply_body_filter",
    "apply_occ_rigid_pose",
    "apply_occ_uniform_scale",
    "split_occ_body_by_plane",
    "transform_point_4x4",
    "validate_rigid_matrix_4x4",
]
