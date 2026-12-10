"""ASME Y14.5-2018 3-2-1 Datum Reference Frame (DRF) 6-DOF validator.

Constructs the exact 6-DOF rigid-body infinitesimal twist constraint Jacobian
for primary, secondary, and tertiary datum features (planes, cylinders, spheres,
slots, lines) and checks 6-DOF completeness, redundancy, and over-constraint.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import Enum

import numpy as np

Vec3 = tuple[float, float, float]


class DatumFeatureKind(str, Enum):
    """ASME Y14.5 datum feature geometry primitives."""

    PLANE = "plane"
    CYLINDER_AXIS = "cylinder_axis"
    SPHERE_POINT = "sphere_point"
    SLOT_MIDPLANE = "slot_midplane"
    LINE_AXIS = "line_axis"


class MaterialCondition(str, Enum):
    """ASME Y14.5 datum material boundary modifiers."""

    RFS = "RFS"
    MMC = "MMC"
    LMC = "LMC"


@dataclass(frozen=True)
class DatumFeatureSpec:
    """Single datum feature contributing kinematic constraints to a DRF."""

    label: str
    kind: DatumFeatureKind
    origin_mm: Vec3 = (0.0, 0.0, 0.0)
    normal_or_axis: Vec3 = (0.0, 0.0, 1.0)
    material_condition: MaterialCondition = MaterialCondition.RFS

    def __post_init__(self) -> None:
        if not self.label or not self.label.strip():
            raise ValueError("Datum label must be non-empty.")
        norm = math.sqrt(sum(c * c for c in self.normal_or_axis))
        if norm <= 1e-9:
            raise ValueError("normal_or_axis must be a non-zero vector.")


@dataclass(frozen=True)
class DatumReferenceFrame:
    """Ordered ASME Y14.5 Datum Reference Frame (Primary | Secondary | Tertiary)."""

    primary: DatumFeatureSpec
    secondary: DatumFeatureSpec | None = None
    tertiary: DatumFeatureSpec | None = None

    def ordered_datums(self) -> tuple[DatumFeatureSpec, ...]:
        items: list[DatumFeatureSpec] = [self.primary]
        if self.secondary is not None:
            items.append(self.secondary)
        if self.tertiary is not None:
            items.append(self.tertiary)
        return tuple(items)

    def drf_code(self) -> str:
        parts = []
        for d in self.ordered_datums():
            mod = f"({d.material_condition.value})" if d.material_condition != MaterialCondition.RFS else ""
            parts.append(f"{d.label}{mod}")
        return "|" + "|".join(parts) + "|"


@dataclass(frozen=True)
class DRFIssue:
    """Diagnostic issue detected while validating a Datum Reference Frame."""

    code: str
    datum_label: str
    severity: str
    message: str


@dataclass(frozen=True)
class DRFValidationResult:
    """Result of ASME Y14.5 6-DOF Datum Reference Frame validation."""

    drf_code: str
    total_dof_locked: int
    remaining_dof_count: int
    dof_locked_by_stage: tuple[int, ...]
    free_dof_directions: tuple[str, ...]
    is_fully_constrained: bool
    is_overconstrained: bool
    has_mobility_bonus: bool
    issues: tuple[DRFIssue, ...]
    sha256: str


def _unit_vec(v: Vec3) -> np.ndarray:
    arr = np.asarray(v, dtype=np.float64)
    return arr / float(np.linalg.norm(arr))


def _orthonormal_basis(axis: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    ref = np.array([1.0, 0.0, 0.0]) if abs(axis[0]) < 0.8 else np.array([0.0, 1.0, 0.0])
    u = np.cross(axis, ref)
    u = u / float(np.linalg.norm(u))
    v = np.cross(axis, u)
    v = v / float(np.linalg.norm(v))
    return u, v


def _datum_constraint_rows(datum: DatumFeatureSpec) -> np.ndarray:
    """Return (k x 6) twist constraint rows [v_x, v_y, v_z, w_x, w_y, w_z] for datum."""
    n = _unit_vec(datum.normal_or_axis)
    p = np.asarray(datum.origin_mm, dtype=np.float64)
    u, v = _orthonormal_basis(n)
    rows: list[np.ndarray] = []

    def _trans_row(dir_vec: np.ndarray) -> np.ndarray:
        # Local point velocity along dir_vec: dir . (v + w x p) = dir . v + (p x dir) . w
        return np.concatenate([dir_vec, np.cross(p, dir_vec)])

    def _rot_row(rot_axis: np.ndarray) -> np.ndarray:
        return np.concatenate([np.zeros(3, dtype=np.float64), rot_axis])

    if datum.kind == DatumFeatureKind.PLANE:
        # Locks 1 translation along n + 2 rotations perpendicular to n (3 DOF)
        rows.append(_trans_row(n))
        rows.append(_rot_row(u))
        rows.append(_rot_row(v))
    elif datum.kind in (DatumFeatureKind.CYLINDER_AXIS, DatumFeatureKind.LINE_AXIS):
        # Locks 2 translations perp to axis + 2 rotations perp to axis (4 DOF)
        rows.append(_trans_row(u))
        rows.append(_trans_row(v))
        rows.append(_rot_row(u))
        rows.append(_rot_row(v))
    elif datum.kind == DatumFeatureKind.SPHERE_POINT:
        # Locks all 3 translations at sphere center (3 DOF)
        rows.append(_trans_row(np.array([1.0, 0.0, 0.0])))
        rows.append(_trans_row(np.array([0.0, 1.0, 0.0])))
        rows.append(_trans_row(np.array([0.0, 0.0, 1.0])))
    elif datum.kind == DatumFeatureKind.SLOT_MIDPLANE:
        # Midplane locks translation along normal + 2 rotations perp to normal (3 DOF)
        rows.append(_trans_row(n))
        rows.append(_rot_row(u))
        rows.append(_rot_row(v))

    return np.vstack(rows)


def _matrix_rank(mat: np.ndarray, tol: float = 1e-6) -> int:
    if mat.size == 0:
        return 0
    s = np.linalg.svd(mat, compute_uv=False)
    return int(np.sum(s > tol))


def _describe_free_dofs(mat: np.ndarray, tol: float = 1e-6) -> tuple[str, ...]:
    """Identify principal free rigid-body motion axes in the nullspace of mat."""
    labels = ("Tx", "Ty", "Tz", "Rx", "Ry", "Rz")
    _, s, vt = np.linalg.svd(mat, full_matrices=True)
    rank = int(np.sum(s > tol))
    null_basis = vt[rank:, :]
    free: list[str] = []
    for row in null_basis:
        dom_idx = int(np.argmax(np.abs(row)))
        free.append(labels[dom_idx])
    return tuple(sorted(set(free)))


def validate_datum_scheme(drf: DatumReferenceFrame) -> DRFValidationResult:
    """Validate an ASME Y14.5 DRF for 6-DOF lock completeness and over-constraint."""
    datums = drf.ordered_datums()
    issues: list[DRFIssue] = []
    seen_labels: set[str] = set()

    for d in datums:
        if d.label in seen_labels:
            issues.append(
                DRFIssue(
                    code="DUPLICATE_DATUM_LABEL",
                    datum_label=d.label,
                    severity="error",
                    message=f"Datum label '{d.label}' appears more than once in DRF.",
                )
            )
        seen_labels.add(d.label)

    # Check primary/secondary plane orthogonality advisory
    if drf.secondary is not None:
        if (
            drf.primary.kind == DatumFeatureKind.PLANE
            and drf.secondary.kind == DatumFeatureKind.PLANE
        ):
            n1 = _unit_vec(drf.primary.normal_or_axis)
            n2 = _unit_vec(drf.secondary.normal_or_axis)
            cos_ang = abs(float(np.dot(n1, n2)))
            if cos_ang > 0.999:
                issues.append(
                    DRFIssue(
                        code="PARALLEL_DATUM_PLANES",
                        datum_label=drf.secondary.label,
                        severity="error",
                        message="Secondary datum plane is parallel to primary datum plane.",
                    )
                )
            elif cos_ang > 0.15:
                issues.append(
                    DRFIssue(
                        code="NON_ORTHOGONAL_PLANES",
                        datum_label=drf.secondary.label,
                        severity="warning",
                        message="Secondary plane is not orthogonal to primary plane.",
                    )
                )

    accum_rows: list[np.ndarray] = []
    dof_by_stage: list[int] = []
    prev_rank = 0
    overconstrained = False

    for d in datums:
        rows = _datum_constraint_rows(d)
        accum_rows.append(rows)
        mat = np.vstack(accum_rows)
        new_rank = _matrix_rank(mat)
        added = new_rank - prev_rank
        dof_by_stage.append(added)
        if added == 0:
            overconstrained = True
            issues.append(
                DRFIssue(
                    code="REDUNDANT_DATUM",
                    datum_label=d.label,
                    severity="error",
                    message=f"Datum '{d.label}' locks 0 additional DOFs (redundant/overconstrained).",
                )
            )
        prev_rank = new_rank

    full_mat = np.vstack(accum_rows)
    free_dirs = _describe_free_dofs(full_mat)
    remaining = 6 - prev_rank
    if remaining > 0:
        issues.append(
            DRFIssue(
                code="INCOMPLETE_DRF",
                datum_label=datums[-1].label,
                severity="warning",
                message=f"DRF locks {prev_rank}/6 DOFs; {remaining} DOF(s) remain free ({', '.join(free_dirs)}).",
            )
        )

    has_bonus = any(d.material_condition != MaterialCondition.RFS for d in datums)
    code = drf.drf_code()
    payload = {
        "drf_code": code,
        "total_dof_locked": prev_rank,
        "dof_by_stage": dof_by_stage,
        "issues": [i.__dict__ for i in issues],
    }
    digest = hashlib.sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    ).hexdigest()

    return DRFValidationResult(
        drf_code=code,
        total_dof_locked=prev_rank,
        remaining_dof_count=remaining,
        dof_locked_by_stage=tuple(dof_by_stage),
        free_dof_directions=free_dirs,
        is_fully_constrained=(prev_rank == 6),
        is_overconstrained=overconstrained,
        has_mobility_bonus=has_bonus,
        issues=tuple(issues),
        sha256=digest,
    )
