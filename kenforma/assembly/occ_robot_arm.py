"""OCC 6-DOF robotic arm Denavit-Hartenberg FK/IK, Jacobian, statics & B-Rep builder.

Pure-Python + NumPy kinematics & statics:
- Standard Denavit-Hartenberg (``a, alpha, d, theta``) 4x4 SE(3) forward kinematics.
- 6xN geometric Jacobian, Yoshikawa manipulability & singularity index.
- Static joint torque calculation (``tau = -J^T * W_ext + tau_gravity``).
- Damped-least-squares (DLS) positional inverse kinematics solver.

OCC B-Rep builder (``build_robot_arm_occ``, lazy OCC imports only):
- Parametric cylindrical joint housings and link arms placed along the FK chain
  with ``BRepCheck_Analyzer`` validity & volume checks.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Sequence

import numpy as np
from pint import Quantity

from kenforma.units import mm


def _length_mm(val: Any, name: str, *, allow_zero: bool = True) -> float:
    if not isinstance(val, Quantity):
        raise TypeError(f'{name} must be a Pint length Quantity (e.g. 300 * mm), got {type(val).__name__}.')
    if not val.check('[length]'):
        raise TypeError(f'{name} must have length dimensions, got {val.dimensionality}.')
    mag = float(val.to(mm).magnitude)
    if not math.isfinite(mag):
        raise ValueError(f'{name} must be finite, got {mag!r}.')
    if not allow_zero and mag <= 0.0:
        raise ValueError(f'{name} must be > 0, got {mag}.')
    return mag


@dataclass(frozen=True)
class DHLinkSpec:
    """Standard Denavit-Hartenberg link specification."""

    name: str
    a_length: Any
    alpha_deg: float
    d_offset: Any
    theta_offset_deg: float = 0.0
    link_mass_kg: float = 1.5
    joint_radius: Any = 32.0 * mm
    joint_length: Any = 55.0 * mm
    link_radius: Any = 18.0 * mm

    def __post_init__(self) -> None:
        if not str(self.name).strip():
            raise ValueError('name must be a non-empty string.')
        _length_mm(self.a_length, 'a_length', allow_zero=True)
        _length_mm(self.d_offset, 'd_offset', allow_zero=True)
        _length_mm(self.joint_radius, 'joint_radius', allow_zero=False)
        _length_mm(self.joint_length, 'joint_length', allow_zero=False)
        _length_mm(self.link_radius, 'link_radius', allow_zero=False)
        if not math.isfinite(float(self.alpha_deg)) or not math.isfinite(float(self.theta_offset_deg)):
            raise ValueError('alpha_deg and theta_offset_deg must be finite.')
        if not math.isfinite(float(self.link_mass_kg)) or float(self.link_mass_kg) < 0.0:
            raise ValueError(f'link_mass_kg must be finite and >= 0, got {self.link_mass_kg!r}.')


def default_6dof_industrial_arm() -> tuple[DHLinkSpec, ...]:
    """Return a standard 6-DOF articulated industrial robot arm DH chain."""
    return (
        DHLinkSpec('J1_base', 0.0 * mm, 90.0, 300.0 * mm, 0.0, 3.0, 42.0 * mm, 70.0 * mm, 24.0 * mm),
        DHLinkSpec('J2_shoulder', 420.0 * mm, 0.0, 0.0 * mm, 0.0, 4.0, 38.0 * mm, 64.0 * mm, 22.0 * mm),
        DHLinkSpec('J3_elbow', 350.0 * mm, 0.0, 0.0 * mm, 0.0, 2.8, 32.0 * mm, 56.0 * mm, 18.0 * mm),
        DHLinkSpec('J4_wrist1', 0.0 * mm, 90.0, 120.0 * mm, 0.0, 1.2, 26.0 * mm, 46.0 * mm, 14.0 * mm),
        DHLinkSpec('J5_wrist2', 0.0 * mm, -90.0, 100.0 * mm, 0.0, 0.9, 24.0 * mm, 42.0 * mm, 13.0 * mm),
        DHLinkSpec('J6_flange', 0.0 * mm, 0.0, 80.0 * mm, 0.0, 0.5, 22.0 * mm, 36.0 * mm, 12.0 * mm),
    )


def dh_transform(a_mm: float, alpha_rad: float, d_mm: float, theta_rad: float) -> np.ndarray:
    """Compute standard 4x4 Denavit-Hartenberg homogeneous transformation matrix (mm)."""
    ct, st = math.cos(theta_rad), math.sin(theta_rad)
    ca, sa = math.cos(alpha_rad), math.sin(alpha_rad)
    return np.array([
        [ct, -st * ca, st * sa, a_mm * ct],
        [st, ct * ca, -ct * sa, a_mm * st],
        [0.0, sa, ca, d_mm],
        [0.0, 0.0, 0.0, 1.0],
    ], dtype=float)


@dataclass(frozen=True)
class RobotFKResult:
    """Forward kinematics, 6xN geometric Jacobian, and manipulability metrics."""

    joint_angles_deg: tuple[float, ...]
    joint_positions_mm: tuple[tuple[float, float, float], ...]
    joint_axes: tuple[tuple[float, float, float], ...]
    end_effector_pos_mm: tuple[float, float, float]
    end_effector_rot_3x3: tuple[tuple[float, float, float], ...]
    jacobian_6xn: tuple[tuple[float, ...], ...]
    manipulability: float
    min_singular_value: float
    condition_number: float
    near_singularity: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'joint_angles_deg': [round(a, 4) for a in self.joint_angles_deg],
            'end_effector_pos_mm': [round(v, 4) for v in self.end_effector_pos_mm],
            'manipulability': round(self.manipulability, 6),
            'min_singular_value': round(self.min_singular_value, 6),
            'condition_number': round(self.condition_number, 4),
            'near_singularity': self.near_singularity,
        }


@dataclass(frozen=True)
class StaticTorqueResult:
    """Static joint holding torques under external payload wrench and link gravity."""

    payload_torques_nm: tuple[float, ...]
    gravity_torques_nm: tuple[float, ...]
    total_torques_nm: tuple[float, ...]
    max_abs_torque_nm: float

    def to_dict(self) -> dict[str, Any]:
        return {
            'payload_torques_nm': [round(v, 4) for v in self.payload_torques_nm],
            'gravity_torques_nm': [round(v, 4) for v in self.gravity_torques_nm],
            'total_torques_nm': [round(v, 4) for v in self.total_torques_nm],
            'max_abs_torque_nm': round(self.max_abs_torque_nm, 4),
        }


@dataclass(frozen=True)
class RobotIKResult:
    """Damped-least-squares positional inverse kinematics solution."""

    joint_angles_deg: tuple[float, ...]
    achieved_pos_mm: tuple[float, float, float]
    position_error_mm: float
    iterations: int
    converged: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            'joint_angles_deg': [round(a, 4) for a in self.joint_angles_deg],
            'achieved_pos_mm': [round(v, 4) for v in self.achieved_pos_mm],
            'position_error_mm': round(self.position_error_mm, 6),
            'iterations': self.iterations,
            'converged': self.converged,
        }


@dataclass(frozen=True)
class OCCRobotArmResult:
    """OCC B-Rep compound of cylindrical joints & links positioned along FK chain."""

    compound: Any
    valid: bool
    part_count: int
    total_volume_mm3: float
    bbox_mm: tuple[float, float, float, float, float, float]
    fk_result: RobotFKResult

    def to_dict(self) -> dict[str, Any]:
        return {
            'valid': self.valid,
            'part_count': self.part_count,
            'total_volume_mm3': round(self.total_volume_mm3, 4),
            'bbox_mm': [round(v, 4) for v in self.bbox_mm],
            'fk_result': self.fk_result.to_dict(),
        }


def _chain_transforms(links: Sequence[DHLinkSpec], joint_angles_deg: Sequence[float]) -> list[np.ndarray]:
    if not links:
        raise ValueError('links must be non-empty.')
    if len(joint_angles_deg) != len(links):
        raise ValueError(f'Expected {len(links)} joint angles, got {len(joint_angles_deg)}.')
    t_curr = np.eye(4, dtype=float)
    transforms = [t_curr.copy()]
    for lk, q_deg in zip(links, joint_angles_deg):
        q = float(q_deg)
        if not math.isfinite(q):
            raise ValueError(f'Joint angle must be finite, got {q_deg!r}.')
        a_mm = _length_mm(lk.a_length, 'a_length')
        d_mm = _length_mm(lk.d_offset, 'd_offset')
        t_step = dh_transform(a_mm, math.radians(lk.alpha_deg), d_mm, math.radians(q + lk.theta_offset_deg))
        t_curr = t_curr @ t_step
        transforms.append(t_curr.copy())
    return transforms


def forward_kinematics(
    links: Sequence[DHLinkSpec],
    joint_angles_deg: Sequence[float],
) -> RobotFKResult:
    """Evaluate DH forward kinematics, 6xN geometric Jacobian (SI m), and manipulability."""
    transforms = _chain_transforms(links, joint_angles_deg)
    n = len(links)
    positions_mm = [tuple(float(v) for v in t[:3, 3]) for t in transforms]
    axes = [tuple(float(v) for v in t[:3, 2]) for t in transforms[:-1]]

    p_e_m = transforms[-1][:3, 3] * 1e-3
    jac = np.zeros((6, n), dtype=float)
    for i in range(n):
        z_i = transforms[i][:3, 2]
        p_i_m = transforms[i][:3, 3] * 1e-3
        jac[:3, i] = np.cross(z_i, p_e_m - p_i_m)
        jac[3:, i] = z_i

    sv = np.linalg.svd(jac, compute_uv=False)
    s_min = float(sv[-1]) if len(sv) > 0 else 0.0
    s_max = float(sv[0]) if len(sv) > 0 else 0.0
    jjt = jac @ jac.T
    det_val = max(0.0, float(np.linalg.det(jjt)))
    manip = math.sqrt(det_val)
    cond = (s_max / s_min) if s_min > 1e-12 else float('inf')

    rot = tuple(tuple(float(v) for v in row) for row in transforms[-1][:3, :3])
    jac_tup = tuple(tuple(float(v) for v in row) for row in jac)
    return RobotFKResult(
        joint_angles_deg=tuple(float(a) for a in joint_angles_deg),
        joint_positions_mm=tuple(positions_mm),
        joint_axes=tuple(axes),
        end_effector_pos_mm=positions_mm[-1],
        end_effector_rot_3x3=rot,
        jacobian_6xn=jac_tup,
        manipulability=manip,
        min_singular_value=s_min,
        condition_number=cond,
        near_singularity=s_min < 1e-3,
    )


def compute_static_joint_torques(
    links: Sequence[DHLinkSpec],
    joint_angles_deg: Sequence[float],
    payload_wrench_n_nm: Sequence[float] = (0.0, 0.0, -50.0, 0.0, 0.0, 0.0),
    gravity_m_s2: float = 9.80665,
) -> StaticTorqueResult:
    """Compute static motor holding torques required to resist external wrench and gravity."""
    wrench = np.asarray(payload_wrench_n_nm, dtype=float)
    if wrench.shape != (6,) or not np.all(np.isfinite(wrench)):
        raise ValueError('payload_wrench_n_nm must be a 6-element finite wrench [Fx, Fy, Fz, Mx, My, Mz].')
    fk = forward_kinematics(links, joint_angles_deg)
    jac = np.asarray(fk.jacobian_6xn, dtype=float)
    # Motor torque to resist external wrench applied to EE: tau_payload = -J^T * W_ext
    tau_payload = -(jac.T @ wrench)

    n = len(links)
    g_vec = np.array([0.0, 0.0, -float(gravity_m_s2)], dtype=float)
    pts_m = [np.asarray(p, dtype=float) * 1e-3 for p in fk.joint_positions_mm]
    axes = [np.asarray(z, dtype=float) for z in fk.joint_axes]
    tau_grav = np.zeros(n, dtype=float)
    for i, lk in enumerate(links):
        f_g = float(lk.link_mass_kg) * g_vec
        p_com = 0.5 * (pts_m[i] + pts_m[i + 1])
        for j in range(i + 1):
            j_com_col = np.cross(axes[j], p_com - pts_m[j])
            tau_grav[j] -= float(np.dot(j_com_col, f_g))

    tau_tot = tau_payload + tau_grav
    return StaticTorqueResult(
        payload_torques_nm=tuple(float(v) for v in tau_payload),
        gravity_torques_nm=tuple(float(v) for v in tau_grav),
        total_torques_nm=tuple(float(v) for v in tau_tot),
        max_abs_torque_nm=float(np.max(np.abs(tau_tot))),
    )


def solve_inverse_kinematics_dls(
    links: Sequence[DHLinkSpec],
    target_pos_mm: Sequence[float],
    initial_angles_deg: Sequence[float] | None = None,
    *,
    max_iter: int = 80,
    tol_mm: float = 0.1,
    damping: float = 0.05,
) -> RobotIKResult:
    """Solve positional IK via damped least-squares (Levenberg-Marquardt) Jacobian iteration."""
    target = np.asarray(target_pos_mm, dtype=float)
    if target.shape != (3,) or not np.all(np.isfinite(target)):
        raise ValueError('target_pos_mm must be a 3-element finite position vector.')
    n = len(links)
    q = np.zeros(n, dtype=float) if initial_angles_deg is None else np.asarray(initial_angles_deg, dtype=float).copy()
    if len(q) != n:
        raise ValueError(f'initial_angles_deg must have length {n}.')

    lam2 = float(damping) ** 2
    iters = 0
    err_mm = float('inf')
    achieved = np.zeros(3, dtype=float)
    for iters in range(1, int(max_iter) + 1):
        fk = forward_kinematics(links, q.tolist())
        achieved = np.asarray(fk.end_effector_pos_mm, dtype=float)
        err_vec_m = (target - achieved) * 1e-3
        err_mm = float(np.linalg.norm(target - achieved))
        if err_mm <= float(tol_mm):
            return RobotIKResult(tuple(float(a) for a in q), tuple(float(v) for v in achieved), err_mm, iters, True)
        jv = np.asarray(fk.jacobian_6xn, dtype=float)[:3, :]
        dq_rad = jv.T @ np.linalg.solve(jv @ jv.T + lam2 * np.eye(3), err_vec_m)
        q += np.degrees(dq_rad)

    fk_end = forward_kinematics(links, q.tolist())
    achieved = np.asarray(fk_end.end_effector_pos_mm, dtype=float)
    err_mm = float(np.linalg.norm(target - achieved))
    return RobotIKResult(tuple(float(a) for a in q), tuple(float(v) for v in achieved), err_mm, iters, err_mm <= float(tol_mm))


def build_robot_arm_occ(
    links: Sequence[DHLinkSpec] | None = None,
    joint_angles_deg: Sequence[float] = (0.0, 35.0, -45.0, 0.0, 30.0, 0.0),
) -> OCCRobotArmResult:
    """Build a valid OCC B-Rep compound of cylindrical joints and links along the FK chain."""
    chain = default_6dof_industrial_arm() if links is None else tuple(links)
    fk = forward_kinematics(chain, joint_angles_deg)

    # Lazy OCC imports — never imported at module load time.
    from OCC.Core.Bnd import Bnd_Box
    from OCC.Core.BRep import BRep_Builder
    from OCC.Core.BRepBndLib import brepbndlib
    from OCC.Core.BRepCheck import BRepCheck_Analyzer
    from OCC.Core.BRepGProp import brepgprop
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeCylinder
    from OCC.Core.GProp import GProp_GProps
    from OCC.Core.TopoDS import TopoDS_Compound
    from OCC.Core.gp import gp_Ax2, gp_Dir, gp_Pnt

    builder = BRep_Builder()
    compound = TopoDS_Compound()
    builder.MakeCompound(compound)
    part_count = 0

    for i, lk in enumerate(chain):
        p0 = np.asarray(fk.joint_positions_mm[i], dtype=float)
        p1 = np.asarray(fk.joint_positions_mm[i + 1], dtype=float)
        z_dir = np.asarray(fk.joint_axes[i], dtype=float)
        jr = _length_mm(lk.joint_radius, 'joint_radius', allow_zero=False)
        jl = _length_mm(lk.joint_length, 'joint_length', allow_zero=False)
        lr = _length_mm(lk.link_radius, 'link_radius', allow_zero=False)

        # Joint housing cylinder centered at p0 along z_dir
        j_start = p0 - 0.5 * jl * z_dir
        j_ax2 = gp_Ax2(gp_Pnt(*j_start), gp_Dir(*z_dir))
        builder.Add(compound, BRepPrimAPI_MakeCylinder(j_ax2, jr, jl).Shape())
        part_count += 1

        # Link arm cylinder from p0 to p1
        vec = p1 - p0
        vlen = float(np.linalg.norm(vec))
        if vlen > 2.0:
            l_dir = vec / vlen
            l_ax2 = gp_Ax2(gp_Pnt(*p0), gp_Dir(*l_dir))
            builder.Add(compound, BRepPrimAPI_MakeCylinder(l_ax2, lr, vlen).Shape())
            part_count += 1

    valid = bool(BRepCheck_Analyzer(compound).IsValid())
    props = GProp_GProps()
    brepgprop.VolumeProperties(compound, props)
    total_vol = float(props.Mass())

    box = Bnd_Box()
    brepbndlib.Add(compound, box)
    xmin, ymin, zmin, xmax, ymax, zmax = box.Get()
    return OCCRobotArmResult(
        compound=compound,
        valid=valid,
        part_count=part_count,
        total_volume_mm3=total_vol,
        bbox_mm=(float(xmin), float(ymin), float(zmin), float(xmax), float(ymax), float(zmax)),
        fk_result=fk,
    )
