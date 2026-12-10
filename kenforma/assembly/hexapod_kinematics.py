"""6-DOF Stewart-Gough hexapod parallel manipulator kinematics & statics (Sprint 87 Track 1).

Provides pure-Python + NumPy 6-DOF hexapod analysis:
- Closed-form inverse kinematics (leg vectors, lengths, stroke extensions,
  base/platform spherical-joint tilt angles, reachability flags).
- 6x6 inverse Jacobian, singular values, condition number, and manipulability.
- Static actuator force distribution for arbitrary 6-DOF external wrenches.
- Axis-aligned workspace reachability sweep.

Zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

import numpy as np
from pint import Quantity

from kenforma.units import mm


def _to_mm(val: Any, name: str) -> float:
    if isinstance(val, Quantity):
        return float(val.to(mm).magnitude)
    raise TypeError(f'{name} must be a length Quantity (e.g. 200 * mm), got {type(val).__name__}')


@dataclass(frozen=True)
class HexapodSpec:
    """Geometric and actuator limits for a 6-6 Stewart-Gough hexapod."""

    base_radius: Quantity = 220.0 * mm
    platform_radius: Quantity = 140.0 * mm
    nominal_height: Quantity = 260.0 * mm
    base_pair_half_angle_deg: float = 12.0
    platform_pair_half_angle_deg: float = 18.0
    min_leg_length: Quantity = 210.0 * mm
    max_leg_length: Quantity = 360.0 * mm
    max_joint_angle_deg: float = 35.0
    max_actuator_force_n: float = 5000.0


@dataclass(frozen=True)
class HexapodPose:
    """6-DOF platform pose relative to base frame (mm and degrees)."""

    tx_mm: float = 0.0
    ty_mm: float = 0.0
    tz_mm: float = 0.0
    rx_deg: float = 0.0
    ry_deg: float = 0.0
    rz_deg: float = 0.0


@dataclass(frozen=True)
class HexapodIKResult:
    """Inverse kinematics, Jacobian conditioning, and actuator force solution."""

    leg_lengths_mm: tuple[float, ...]
    stroke_extensions_mm: tuple[float, ...]
    base_joint_angles_deg: tuple[float, ...]
    platform_joint_angles_deg: tuple[float, ...]
    within_stroke: bool
    within_joint_limits: bool
    is_feasible: bool
    jacobian_condition_number: float
    min_singular_value: float
    manipulability: float
    actuator_forces_n: tuple[float, ...]
    peak_actuator_force_n: float
    actuator_force_sf: float
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class HexapodWorkspaceSummary:
    """Reachable translation & rotation envelope around nominal pose."""

    max_tx_mm: float
    max_ty_mm: float
    max_tz_up_mm: float
    max_tz_down_mm: float
    max_roll_deg: float
    max_pitch_deg: float
    max_yaw_deg: float
    nominal_condition_number: float


def _rotation_xyz(rx_deg: float, ry_deg: float, rz_deg: float) -> np.ndarray:
    rx, ry, rz = math.radians(rx_deg), math.radians(ry_deg), math.radians(rz_deg)
    cx, sx = math.cos(rx), math.sin(rx)
    cy, sy = math.cos(ry), math.sin(ry)
    cz, sz = math.cos(rz), math.sin(rz)
    rx_m = np.array([[1.0, 0.0, 0.0], [0.0, cx, -sx], [0.0, sx, cx]])
    ry_m = np.array([[cy, 0.0, sy], [0.0, 1.0, 0.0], [-sy, 0.0, cy]])
    rz_m = np.array([[cz, -sz, 0.0], [sz, cz, 0.0], [0.0, 0.0, 1.0]])
    return rz_m @ ry_m @ rx_m


def _joint_positions(spec: HexapodSpec) -> tuple[np.ndarray, np.ndarray, float]:
    """Return (6x3 base joints mm, 6x3 platform joints mm, nominal leg length mm)."""
    r_b = _to_mm(spec.base_radius, 'base_radius')
    r_p = _to_mm(spec.platform_radius, 'platform_radius')
    h_nom = _to_mm(spec.nominal_height, 'nominal_height')
    l_min = _to_mm(spec.min_leg_length, 'min_leg_length')
    l_max = _to_mm(spec.max_leg_length, 'max_leg_length')

    if r_b <= 0.0 or r_p <= 0.0 or h_nom <= 0.0:
        raise ValueError('base_radius, platform_radius, and nominal_height must be positive')
    if l_min <= 0.0 or l_max <= l_min:
        raise ValueError('Require 0 < min_leg_length < max_leg_length')

    base_pts = np.zeros((6, 3), dtype=float)
    plat_pts = np.zeros((6, 3), dtype=float)
    db = spec.base_pair_half_angle_deg
    dp = spec.platform_pair_half_angle_deg
    # Classic 3-pair symmetric 6-6 Stewart-Gough layout (60 deg offset between base/platform pairs)
    for k in range(3):
        c_b = 120.0 * k
        ang_b0 = math.radians(c_b - db)
        ang_b1 = math.radians(c_b + db)
        base_pts[2 * k] = [r_b * math.cos(ang_b0), r_b * math.sin(ang_b0), 0.0]
        base_pts[2 * k + 1] = [r_b * math.cos(ang_b1), r_b * math.sin(ang_b1), 0.0]

        c_p = 120.0 * k + 60.0
        ang_p0 = math.radians(c_p - dp)
        ang_p1 = math.radians(c_p + dp)
        # Pair platform joint 2k+1 with base 2k+1 and 2k+2 (mod 6) for triangular truss stiffness
        plat_pts[(2 * k + 1) % 6] = [r_p * math.cos(ang_p0), r_p * math.sin(ang_p0), 0.0]
        plat_pts[(2 * k + 2) % 6] = [r_p * math.cos(ang_p1), r_p * math.sin(ang_p1), 0.0]

    nom_vec = plat_pts[0] + np.array([0.0, 0.0, h_nom]) - base_pts[0]
    nom_len = float(np.linalg.norm(nom_vec))
    return base_pts, plat_pts, nom_len


def solve_hexapod_ik(
    spec: HexapodSpec,
    pose: HexapodPose,
    *,
    external_wrench_n_nm: tuple[float, float, float, float, float, float] = (0.0, 0.0, -500.0, 0.0, 0.0, 0.0),
) -> HexapodIKResult:
    """Solve 6-DOF inverse kinematics, Jacobian condition number, and actuator forces."""
    base_pts, plat_pts, nom_len = _joint_positions(spec)
    h_nom = _to_mm(spec.nominal_height, 'nominal_height')
    l_min = _to_mm(spec.min_leg_length, 'min_leg_length')
    l_max = _to_mm(spec.max_leg_length, 'max_leg_length')

    rot = _rotation_xyz(pose.rx_deg, pose.ry_deg, pose.rz_deg)
    t_vec = np.array([pose.tx_mm, pose.ty_mm, h_nom + pose.tz_mm], dtype=float)
    t_nom = np.array([0.0, 0.0, h_nom], dtype=float)

    lengths: list[float] = []
    strokes: list[float] = []
    base_angs: list[float] = []
    plat_angs: list[float] = []

    # 6x6 inverse Jacobian in SI (meters for lever arm so wrench [N, N*m] maps directly to leg forces [N])
    j_inv = np.zeros((6, 6), dtype=float)
    for i in range(6):
        nom_leg = t_nom + plat_pts[i] - base_pts[i]
        u_nom = nom_leg / float(np.linalg.norm(nom_leg))
        r_p_world = rot @ plat_pts[i]
        leg_vec = t_vec + r_p_world - base_pts[i]
        length = float(np.linalg.norm(leg_vec))
        if length < 1e-6:
            raise ValueError(f'Degenerate zero-length leg {i}')
        u_i = leg_vec / length
        lengths.append(length)
        strokes.append(length - nom_len)

        # Articulation angle of spherical/universal joints relative to their nominal mount axis
        cos_b = float(np.clip(np.dot(u_i, u_nom), -1.0, 1.0))
        cos_p = float(np.clip(np.dot(u_i, rot @ u_nom), -1.0, 1.0))
        base_angs.append(math.degrees(math.acos(cos_b)))
        plat_angs.append(math.degrees(math.acos(cos_p)))

        r_p_m = r_p_world * 1e-3
        j_inv[i, :3] = u_i
        j_inv[i, 3:] = np.cross(r_p_m, u_i)

    # Condition number on characteristic-length-scaled Jacobian for dimensionless conditioning
    r_char_m = _to_mm(spec.platform_radius, 'platform_radius') * 1e-3
    j_scaled = j_inv.copy()
    j_scaled[:, 3:] /= max(r_char_m, 1e-6)
    svals = np.linalg.svd(j_scaled, compute_uv=False)
    s_min = float(svals[-1])
    cond = float(svals[0] / s_min) if s_min > 1e-12 else float('inf')
    manip = float(abs(np.linalg.det(j_scaled)))

    # Statics: J_inv^T * f_legs = -wrench (legs resist external wrench applied to platform)
    wrench = np.asarray(external_wrench_n_nm, dtype=float)
    if s_min > 1e-10:
        f_legs = np.linalg.solve(j_inv.T, -wrench)
    else:
        f_legs = np.full(6, float('inf'))

    peak_force = float(np.max(np.abs(f_legs)))
    force_sf = spec.max_actuator_force_n / max(peak_force, 1e-9)

    within_stroke = all(l_min <= ln <= l_max for ln in lengths)
    within_joints = all(a <= spec.max_joint_angle_deg for a in base_angs + plat_angs)
    is_feasible = within_stroke and within_joints and math.isfinite(cond) and cond < 1e4

    warnings: list[str] = []
    if not within_stroke:
        warnings.append('One or more actuators exceed stroke limits')
    if not within_joints:
        warnings.append('One or more spherical joints exceed max tilt angle')
    if cond > 25.0:
        warnings.append(f'Elevated Jacobian condition number ({cond:.1f} > 25) near singularity')
    if force_sf < 1.5:
        warnings.append(f'Low actuator force safety factor ({force_sf:.2f} < 1.50)')

    return HexapodIKResult(
        leg_lengths_mm=tuple(lengths),
        stroke_extensions_mm=tuple(strokes),
        base_joint_angles_deg=tuple(base_angs),
        platform_joint_angles_deg=tuple(plat_angs),
        within_stroke=within_stroke,
        within_joint_limits=within_joints,
        is_feasible=is_feasible,
        jacobian_condition_number=cond,
        min_singular_value=s_min,
        manipulability=manip,
        actuator_forces_n=tuple(float(x) for x in f_legs),
        peak_actuator_force_n=peak_force,
        actuator_force_sf=force_sf,
        warnings=tuple(warnings),
    )


def evaluate_hexapod_workspace(spec: HexapodSpec) -> HexapodWorkspaceSummary:
    """Bisect axis-aligned translation and rotation limits from nominal pose."""
    nom = solve_hexapod_ik(spec, HexapodPose())

    def _bisect_axis(field: str, sign: float, hi_init: float) -> float:
        lo, hi = 0.0, hi_init
        for _ in range(18):
            mid = 0.5 * (lo + hi)
            pose = HexapodPose(**{field: sign * mid})
            if solve_hexapod_ik(spec, pose).is_feasible:
                lo = mid
            else:
                hi = mid
        return lo

    return HexapodWorkspaceSummary(
        max_tx_mm=_bisect_axis('tx_mm', 1.0, 250.0),
        max_ty_mm=_bisect_axis('ty_mm', 1.0, 250.0),
        max_tz_up_mm=_bisect_axis('tz_mm', 1.0, 200.0),
        max_tz_down_mm=_bisect_axis('tz_mm', -1.0, 200.0),
        max_roll_deg=_bisect_axis('rx_deg', 1.0, 45.0),
        max_pitch_deg=_bisect_axis('ry_deg', 1.0, 45.0),
        max_yaw_deg=_bisect_axis('rz_deg', 1.0, 60.0),
        nominal_condition_number=nom.jacobian_condition_number,
    )
