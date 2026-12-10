"""Typed Connection Points (C-Points) & Routing Points (R-Points) for CAD routing."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np

_VALID_DISCIPLINES = frozenset({"pipe", "tube", "electrical", "hvac"})
_VALID_GENDERS = frozenset({"male", "female", "neutral"})


def _normalize3(vec: tuple[float, float, float]) -> tuple[float, float, float]:
    arr = np.asarray(vec, dtype=float)
    norm = float(np.linalg.norm(arr))
    if norm <= 1e-12:
        raise ValueError("Direction vector must be non-zero")
    u = arr / norm
    return (float(u[0]), float(u[1]), float(u[2]))


@dataclass(frozen=True)
class ConnectionPoint:
    """Typed routing connection point (C-Point) with stub vector & port properties."""

    cp_id: str
    component_id: str
    discipline: str
    origin_mm: tuple[float, float, float]
    axis_dir: tuple[float, float, float]
    nominal_diameter_mm: float
    stub_length_mm: float = 25.0
    gender: str = "neutral"
    pin_count: int = 0
    schedule: str = "SCH40"
    pressure_class_psi: int = 300

    def __post_init__(self) -> None:
        if self.discipline not in _VALID_DISCIPLINES:
            raise ValueError(f"Unsupported discipline {self.discipline!r}")
        if self.gender not in _VALID_GENDERS:
            raise ValueError(f"Unsupported gender {self.gender!r}")
        if self.nominal_diameter_mm <= 0.0:
            raise ValueError("nominal_diameter_mm must be > 0")
        if self.stub_length_mm < 0.0:
            raise ValueError("stub_length_mm must be >= 0")
        if self.discipline == "electrical" and self.pin_count < 1:
            raise ValueError("Electrical C-Point requires pin_count >= 1")
        object.__setattr__(self, "axis_dir", _normalize3(self.axis_dir))

    @property
    def stub_end_mm(self) -> tuple[float, float, float]:
        return (
            float(self.origin_mm[0] + self.stub_length_mm * self.axis_dir[0]),
            float(self.origin_mm[1] + self.stub_length_mm * self.axis_dir[1]),
            float(self.origin_mm[2] + self.stub_length_mm * self.axis_dir[2]),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "cp_id": self.cp_id,
            "component_id": self.component_id,
            "discipline": self.discipline,
            "origin_mm": [float(v) for v in self.origin_mm],
            "axis_dir": [float(v) for v in self.axis_dir],
            "stub_end_mm": [float(v) for v in self.stub_end_mm],
            "nominal_diameter_mm": float(self.nominal_diameter_mm),
            "stub_length_mm": float(self.stub_length_mm),
            "gender": self.gender,
            "pin_count": int(self.pin_count),
            "schedule": self.schedule,
            "pressure_class_psi": int(self.pressure_class_psi),
        }


@dataclass(frozen=True)
class RoutingPoint:
    """Routing clip/hanger/junction reference point (R-Point)."""

    rp_id: str
    component_id: str
    origin_mm: tuple[float, float, float]
    normal_dir: tuple[float, float, float] = (0.0, 0.0, 1.0)
    max_bundle_od_mm: float = 50.0
    allow_pass_through: bool = True

    def __post_init__(self) -> None:
        if self.max_bundle_od_mm <= 0.0:
            raise ValueError("max_bundle_od_mm must be > 0")
        object.__setattr__(self, "normal_dir", _normalize3(self.normal_dir))

    def to_dict(self) -> dict[str, Any]:
        return {
            "rp_id": self.rp_id,
            "component_id": self.component_id,
            "origin_mm": [float(v) for v in self.origin_mm],
            "normal_dir": [float(v) for v in self.normal_dir],
            "max_bundle_od_mm": float(self.max_bundle_od_mm),
            "allow_pass_through": bool(self.allow_pass_through),
        }


@dataclass(frozen=True)
class PortMatchResult:
    """Compatibility and rigid snap transform between two C-Points."""

    cp_a_id: str
    cp_b_id: str
    compatible: bool
    reasons: tuple[str, ...]
    distance_mm: float
    angular_misalignment_deg: float
    snap_translation_mm: tuple[float, float, float]
    snap_rotation_axis: tuple[float, float, float]
    snap_rotation_deg: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "cp_a_id": self.cp_a_id,
            "cp_b_id": self.cp_b_id,
            "compatible": bool(self.compatible),
            "reasons": list(self.reasons),
            "distance_mm": float(self.distance_mm),
            "angular_misalignment_deg": float(self.angular_misalignment_deg),
            "snap_translation_mm": [float(v) for v in self.snap_translation_mm],
            "snap_rotation_axis": [float(v) for v in self.snap_rotation_axis],
            "snap_rotation_deg": float(self.snap_rotation_deg),
        }


def check_cpoint_compatibility(
    cp_a: ConnectionPoint,
    cp_b: ConnectionPoint,
    *,
    diameter_tol_mm: float = 0.5,
) -> tuple[bool, tuple[str, ...]]:
    """Verify discipline, gender, diameter, pin count & pressure class compatibility."""
    reasons: list[str] = []
    if cp_a.discipline != cp_b.discipline:
        reasons.append(f"Discipline mismatch: {cp_a.discipline} vs {cp_b.discipline}")
    if cp_a.gender != "neutral" and cp_b.gender != "neutral" and cp_a.gender == cp_b.gender:
        reasons.append(f"Gender conflict: both ports are {cp_a.gender}")
    if cp_a.discipline == "electrical":
        if cp_a.pin_count != cp_b.pin_count:
            reasons.append(f"Pin count mismatch: {cp_a.pin_count} vs {cp_b.pin_count}")
    else:
        if abs(cp_a.nominal_diameter_mm - cp_b.nominal_diameter_mm) > diameter_tol_mm:
            reasons.append(
                f"Diameter mismatch: {cp_a.nominal_diameter_mm:.2f} vs {cp_b.nominal_diameter_mm:.2f} mm"
            )
        if cp_a.pressure_class_psi != cp_b.pressure_class_psi:
            reasons.append(
                f"Pressure class mismatch: {cp_a.pressure_class_psi} vs {cp_b.pressure_class_psi} psi"
            )
    return (len(reasons) == 0, tuple(reasons))


def compute_cpoint_snap_transform(
    moving_cp: ConnectionPoint,
    target_cp: ConnectionPoint,
    *,
    diameter_tol_mm: float = 0.5,
) -> PortMatchResult:
    """Compute rigid snap transform aligning moving_cp to oppose target_cp."""
    compatible, reasons = check_cpoint_compatibility(
        moving_cp, target_cp, diameter_tol_mm=diameter_tol_mm
    )
    p_m = np.asarray(moving_cp.origin_mm, dtype=float)
    p_t = np.asarray(target_cp.origin_mm, dtype=float)
    dist_mm = float(np.linalg.norm(p_t - p_m))

    u_m = np.asarray(moving_cp.axis_dir, dtype=float)
    # Mated C-Points face each other (moving axis aligns with -target axis)
    u_desired = -np.asarray(target_cp.axis_dir, dtype=float)
    dot = max(-1.0, min(1.0, float(np.dot(u_m, u_desired))))
    angle_deg = math.degrees(math.acos(dot))

    cross = np.cross(u_m, u_desired)
    cross_norm = float(np.linalg.norm(cross))
    if cross_norm > 1e-9:
        rot_axis = tuple(float(v) for v in (cross / cross_norm))
    elif dot < 0.0:
        # 180-deg flip around any orthogonal axis
        ref = np.array([1.0, 0.0, 0.0]) if abs(u_m[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
        ortho = np.cross(u_m, ref)
        rot_axis = tuple(float(v) for v in (ortho / np.linalg.norm(ortho)))
    else:
        rot_axis = (0.0, 0.0, 1.0)

    trans = p_t - p_m
    return PortMatchResult(
        cp_a_id=moving_cp.cp_id,
        cp_b_id=target_cp.cp_id,
        compatible=compatible,
        reasons=reasons,
        distance_mm=dist_mm,
        angular_misalignment_deg=angle_deg,
        snap_translation_mm=(float(trans[0]), float(trans[1]), float(trans[2])),
        snap_rotation_axis=rot_axis,
        snap_rotation_deg=float(angle_deg),
    )


def auto_pair_cpoints(
    cpoints_a: list[ConnectionPoint],
    cpoints_b: list[ConnectionPoint],
    *,
    max_distance_mm: float = 150.0,
) -> list[PortMatchResult]:
    """Greedily pair compatible C-Points between two components by nearest distance."""
    candidates: list[PortMatchResult] = []
    for a in cpoints_a:
        for b in cpoints_b:
            match = compute_cpoint_snap_transform(a, b)
            if match.compatible and match.distance_mm <= max_distance_mm:
                candidates.append(match)

    candidates.sort(key=_match_sort_key)
    used_a: set[str] = set()
    used_b: set[str] = set()
    paired: list[PortMatchResult] = []
    for cand in candidates:
        if cand.cp_a_id in used_a or cand.cp_b_id in used_b:
            continue
        used_a.add(cand.cp_a_id)
        used_b.add(cand.cp_b_id)
        paired.append(cand)
    return paired


def _match_sort_key(m: PortMatchResult) -> tuple[float, float, str, str]:
    return (m.distance_mm, m.angular_misalignment_deg, m.cp_a_id, m.cp_b_id)
