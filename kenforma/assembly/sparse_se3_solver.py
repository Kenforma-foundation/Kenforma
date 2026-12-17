"""Block-Sparse Lie-Algebra SE(3) Assembly Mate Solver with active-set limits.

Scalable 3D rigid-body assembly mate solver targeting 500+ mates using
left-trivialized se(3) tangent updates (Rodrigues SO(3) exponential map),
analytic block-sparse CSC Jacobians, active-set inequality limit projection,
and pose warm-starting. Uses ``scipy.sparse`` when available with an automatic
pure-NumPy Jacobi-PCG fallback.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import List, Optional, Sequence, Tuple
import numpy as np

from kenforma.assembly._sparse_se3_saddle import collect_hinge_axes, saddle_rotation_axis, seed_angle_saddles

try:
    from scipy import sparse as _sp
    from scipy.sparse.linalg import spsolve as _spsolve
    _HAS_SCIPY = True
except Exception:
    _sp = None
    _spsolve = None
    _HAS_SCIPY = False


@dataclass(frozen=True)
class SE3Pose:
    rotation: np.ndarray     # (3, 3) float64
    translation: np.ndarray  # (3,) float64

    @staticmethod
    def identity() -> "SE3Pose":
        return SE3Pose(np.eye(3, dtype=np.float64), np.zeros((3,), dtype=np.float64))


@dataclass(frozen=True)
class MateConstraintSE3:
    kind: str
    body1: int
    body2: int = -1
    p1: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    p2: Tuple[float, float, float] = (0.0, 0.0, 0.0)
    axis1: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    axis2: Tuple[float, float, float] = (0.0, 0.0, 1.0)
    value: float = 0.0
    min_limit: float = -1e9
    max_limit: float = 1e9
    weight: float = 1.0
    target_rotation: Optional[np.ndarray] = None
    ref_axis1: Tuple[float, float, float] = (1.0, 0.0, 0.0)
    ref_axis2: Tuple[float, float, float] = (1.0, 0.0, 0.0)
    offset: float = 0.0


@dataclass(frozen=True)
class SE3SolveResult:
    converged: bool
    iterations: int
    residual_norm: float
    max_error: float
    poses: Tuple[SE3Pose, ...]
    active_limit_count: int
    num_equations: int
    used_scipy: bool


def skew3(v: np.ndarray) -> np.ndarray:
    return np.array(
        [[0.0, -v[2], v[1]], [v[2], 0.0, -v[0]], [-v[1], v[0], 0.0]],
        dtype=np.float64,
    )


def so3_exp(omega: np.ndarray) -> np.ndarray:
    theta = float(np.linalg.norm(omega))
    k = skew3(omega)
    if theta < 1e-8:
        return np.eye(3, dtype=np.float64) + k + 0.5 * (k @ k)
    s = math.sin(theta) / theta
    c = (1.0 - math.cos(theta)) / (theta * theta)
    return np.eye(3, dtype=np.float64) + s * k + c * (k @ k)


def so3_log(rot: np.ndarray) -> np.ndarray:
    tr = max(-1.0, min(1.0, 0.5 * (float(np.trace(rot)) - 1.0)))
    theta = math.acos(tr)
    w_vec = 0.5 * np.array([rot[2, 1] - rot[1, 2], rot[0, 2] - rot[2, 0], rot[1, 0] - rot[0, 1]], dtype=np.float64)
    if theta < 1e-7:
        return w_vec
    return (theta / math.sin(theta)) * w_vec


def _add_block(rows: List[int], cols: List[int], vals: List[float], r0: int, c0: int, mat: np.ndarray) -> None:
    mr, mc = mat.shape
    for dr in range(mr):
        for dc in range(mc):
            v = float(mat[dr, dc])
            if v != 0.0:
                rows.append(r0 + dr)
                cols.append(c0 + dc)
                vals.append(v)


def _unit(v: np.ndarray) -> np.ndarray:
    return v / max(float(np.linalg.norm(v)), 1e-12)


def _assemble_se3_system(poses: Sequence[SE3Pose], mates: Sequence[MateConstraintSE3], hinges: Optional[dict] = None) -> Tuple[np.ndarray, List[int], List[int], List[float], int, int]:
    rows, cols, vals, res_chunks = [], [], [], []
    r_idx, active_limits = 0, 0

    for m in mates:
        w, k, b1 = float(m.weight), m.kind, m.body1
        p1_pose = poses[b1]

        if k == "ground":
            target_t = np.asarray(m.p1, dtype=np.float64)
            err_t = w * (p1_pose.translation - target_t)
            err_r = w * so3_log(
                p1_pose.rotation @ np.asarray(m.target_rotation, dtype=np.float64).T
                if m.target_rotation is not None else p1_pose.rotation
            )
            res_chunks.extend((err_t, err_r))
            _add_block(rows, cols, vals, r_idx, 6 * b1, w * np.eye(3))
            _add_block(rows, cols, vals, r_idx + 3, 6 * b1 + 3, w * np.eye(3))
            r_idx += 6

        elif k == "coincident_point":
            b2, p2_pose = m.body2, poses[m.body2]
            q1 = p1_pose.rotation @ np.asarray(m.p1, dtype=np.float64)
            q2 = p2_pose.rotation @ np.asarray(m.p2, dtype=np.float64)
            res_chunks.append(w * ((p1_pose.translation + q1) - (p2_pose.translation + q2)))
            _add_block(rows, cols, vals, r_idx, 6 * b1, w * np.eye(3))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, -w * skew3(q1))
            _add_block(rows, cols, vals, r_idx, 6 * b2, -w * np.eye(3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, w * skew3(q2))
            r_idx += 3

        elif k == "parallel_axis":
            b2, p2_pose = m.body2, poses[m.body2]
            a1 = _unit(p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64))
            a2 = _unit(p2_pose.rotation @ np.asarray(m.axis2, dtype=np.float64))
            res_chunks.append(w * np.cross(a1, a2))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, w * (skew3(a2) @ skew3(a1)))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, -w * (skew3(a1) @ skew3(a2)))
            r_idx += 3

        elif k == "plane_distance":
            b2 = m.body2
            p2_pose = poses[b2]
            q1 = p1_pose.rotation @ np.asarray(m.p1, dtype=np.float64)
            q2 = p2_pose.rotation @ np.asarray(m.p2, dtype=np.float64)
            n1 = p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64)
            n1 = n1 / max(float(np.linalg.norm(n1)), 1e-12)
            diff = (p2_pose.translation + q2) - (p1_pose.translation + q1)
            res_chunks.append(np.array([w * (float(np.dot(diff, n1)) - float(m.value))], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1, (-w * n1).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, (w * (n1 @ skew3(q1) - diff @ skew3(n1))).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2, (w * n1).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, (-w * (n1 @ skew3(q2))).reshape(1, 3))
            r_idx += 1

        elif k == "coaxial":
            b2 = m.body2
            p2_pose = poses[b2]
            q1 = p1_pose.rotation @ np.asarray(m.p1, dtype=np.float64)
            q2 = p2_pose.rotation @ np.asarray(m.p2, dtype=np.float64)
            a1 = p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64)
            a1 = a1 / max(float(np.linalg.norm(a1)), 1e-12)
            diff = (p2_pose.translation + q2) - (p1_pose.translation + q1)
            s_a1 = skew3(a1)
            res_chunks.append(w * np.cross(diff, a1))
            _add_block(rows, cols, vals, r_idx, 6 * b1, w * s_a1)
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, w * (-s_a1 @ skew3(q1) - skew3(diff) @ s_a1))
            _add_block(rows, cols, vals, r_idx, 6 * b2, -w * s_a1)
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, w * (s_a1 @ skew3(q2)))
            r_idx += 3

        elif k == "distance_point":
            b2 = m.body2
            p2_pose = poses[b2]
            q1 = p1_pose.rotation @ np.asarray(m.p1, dtype=np.float64)
            q2 = p2_pose.rotation @ np.asarray(m.p2, dtype=np.float64)
            diff = (p1_pose.translation + q1) - (p2_pose.translation + q2)
            dist = float(np.linalg.norm(diff))
            u = diff / max(dist, 1e-12)
            res_chunks.append(np.array([w * (dist - m.value)], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1, (w * u).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, (-w * (u @ skew3(q1))).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2, (-w * u).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, (w * (u @ skew3(q2))).reshape(1, 3))
            r_idx += 1

        elif k == "axis_limit":
            b2 = m.body2
            p2_pose = poses[b2]
            q1 = p1_pose.rotation @ np.asarray(m.p1, dtype=np.float64)
            q2 = p2_pose.rotation @ np.asarray(m.p2, dtype=np.float64)
            ax = p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64)
            ax = ax / max(float(np.linalg.norm(ax)), 1e-12)
            diff = (p2_pose.translation + q2) - (p1_pose.translation + q1)
            proj = float(np.dot(ax, diff))
            if proj < m.min_limit:
                bound = m.min_limit
            elif proj > m.max_limit:
                bound = m.max_limit
            else:
                continue
            active_limits += 1
            res_chunks.append(np.array([w * (proj - bound)], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1, (-w * ax).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2, (w * ax).reshape(1, 3))
            r_idx += 1

        elif k == "angle":
            b2, p2_pose = m.body2, poses[m.body2]
            a1 = _unit(p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64))
            a2 = _unit(p2_pose.rotation @ np.asarray(m.axis2, dtype=np.float64))
            dot_val = max(-1.0, min(1.0, float(np.dot(a1, a2))))
            err = math.acos(dot_val) - abs(float(m.value))
            cross = np.cross(a1, a2)
            cnorm = float(np.linalg.norm(cross))
            u = (cross / cnorm) if cnorm >= 1e-7 else saddle_rotation_axis(a1, b1, b2, poses, hinges or {})
            res_chunks.append(np.array([w * err], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, (-w * u).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, (w * u).reshape(1, 3))
            r_idx += 1

        elif k == "limit_angle":
            b2, p2_pose = m.body2, poses[m.body2]
            a1 = _unit(p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64))
            a2 = _unit(p2_pose.rotation @ np.asarray(m.axis2, dtype=np.float64))
            dot_val = max(-1.0, min(1.0, float(np.dot(a1, a2))))
            theta = math.acos(dot_val)
            lo_eff = 0.0 if m.min_limit < 0.0 else float(m.min_limit)
            hi_eff = max(abs(float(m.min_limit)), abs(float(m.max_limit))) if m.min_limit < 0.0 else float(m.max_limit)
            if theta < lo_eff:
                bound = lo_eff
            elif theta > hi_eff:
                bound = hi_eff
            else:
                continue
            active_limits += 1
            err = theta - bound
            cross = np.cross(a1, a2)
            cnorm = float(np.linalg.norm(cross))
            u = (cross / cnorm) if cnorm >= 1e-7 else saddle_rotation_axis(a1, b1, b2, poses, hinges or {})
            res_chunks.append(np.array([w * err], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, (-w * u).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, (w * u).reshape(1, 3))
            r_idx += 1

        elif k == "gear":
            b2, p2_pose = m.body2, poses[m.body2]
            a1 = _unit(p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64))
            a2 = _unit(p2_pose.rotation @ np.asarray(m.axis2, dtype=np.float64))
            phi1 = float(np.dot(so3_log(p1_pose.rotation), a1))
            phi2 = float(np.dot(so3_log(p2_pose.rotation), a2))
            ratio = float(m.value)
            res_chunks.append(np.array([w * (phi1 - ratio * phi2)], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, (w * a1).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, (-w * ratio * a2).reshape(1, 3))
            r_idx += 1

        elif k == "screw":
            b2, p2_pose, lead = m.body2, poses[m.body2], float(m.value)
            if abs(lead) < 1e-12:
                continue
            q1 = p1_pose.rotation @ np.asarray(m.p1, dtype=np.float64)
            q2 = p2_pose.rotation @ np.asarray(m.p2, dtype=np.float64)
            a1 = p1_pose.rotation @ np.asarray(m.axis1, dtype=np.float64)
            a1 = a1 / max(float(np.linalg.norm(a1)), 1e-12)
            diff = (p2_pose.translation + q2) - (p1_pose.translation + q1)
            s = float(np.dot(diff, a1)) - float(m.offset)
            u1 = p1_pose.rotation @ np.asarray(m.ref_axis1, dtype=np.float64)
            u2 = p2_pose.rotation @ np.asarray(m.ref_axis2, dtype=np.float64)
            u1 = u1 - float(np.dot(u1, a1)) * a1
            u2 = u2 - float(np.dot(u2, a1)) * a1
            th = (
                0.0
                if float(np.linalg.norm(u1)) < 1e-12 or float(np.linalg.norm(u2)) < 1e-12
                else math.atan2(float(np.dot(a1, np.cross(u1, u2))), float(np.dot(u1, u2)))
            )
            ang = s / lead - th
            res_chunks.append(np.array([w * lead * math.atan2(math.sin(ang), math.cos(ang))], dtype=np.float64))
            _add_block(rows, cols, vals, r_idx, 6 * b1, (-w * a1).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b1 + 3, (w * (a1 @ skew3(q1) - diff @ skew3(a1) + lead * a1)).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2, (w * a1).reshape(1, 3))
            _add_block(rows, cols, vals, r_idx, 6 * b2 + 3, (-w * (a1 @ skew3(q2) + lead * a1)).reshape(1, 3))
            r_idx += 1
        else:
            raise ValueError(f"Unsupported SE(3) mate kind {k!r}")

    res = np.concatenate(res_chunks, axis=0) if res_chunks else np.zeros((0,), dtype=np.float64)
    return res, rows, cols, vals, r_idx, active_limits


def _solve_tangent_step(
    m: int,
    n: int,
    rows: Sequence[int],
    cols: Sequence[int],
    vals: Sequence[float],
    res: np.ndarray,
    damping: float,
    force_numpy: bool = False,
) -> Tuple[np.ndarray, bool]:
    if m == 0:
        return np.zeros((n,), dtype=np.float64), (_HAS_SCIPY and not force_numpy)
    if _HAS_SCIPY and not force_numpy:
        j_csc = _sp.csc_matrix((vals, (rows, cols)), shape=(m, n), dtype=np.float64)
        jtj = (j_csc.T @ j_csc).tocsc()
        diag = np.maximum(jtj.diagonal(), 1e-6)
        lhs = jtj + _sp.diags(damping * diag, format="csc")
        rhs = -(j_csc.T @ res)
        return np.asarray(_spsolve(lhs, rhs), dtype=np.float64), True

    # Pure-NumPy Jacobi-PCG fallback
    r_arr = np.asarray(rows, dtype=np.int32)
    c_arr = np.asarray(cols, dtype=np.int32)
    v_arr = np.asarray(vals, dtype=np.float64)
    diag = np.zeros((n,), dtype=np.float64)
    np.add.at(diag, c_arr, v_arr * v_arr)
    damp_d = damping * np.maximum(diag, 1e-6)
    inv_m = 1.0 / np.maximum(diag + damp_d, 1e-12)
    b = np.zeros((n,), dtype=np.float64)
    np.add.at(b, c_arr, -v_arr * res[r_arr])

    dx = np.zeros((n,), dtype=np.float64)
    r_cg = b.copy()
    z_cg = inv_m * r_cg
    p_cg = z_cg.copy()
    rz = float(np.dot(r_cg, z_cg))
    tol = 1e-10 * max(1.0, float(np.linalg.norm(b)))
    for _ in range(min(n + 10, 400)):
        if float(np.linalg.norm(r_cg)) <= tol:
            break
        jp = np.zeros((m,), dtype=np.float64)
        np.add.at(jp, r_arr, v_arr * p_cg[c_arr])
        ap = damp_d * p_cg
        np.add.at(ap, c_arr, v_arr * jp[r_arr])
        denom = float(np.dot(p_cg, ap))
        if denom <= 1e-24:
            break
        alpha = rz / denom
        dx += alpha * p_cg
        r_cg -= alpha * ap
        z_cg = inv_m * r_cg
        rz_new = float(np.dot(r_cg, z_cg))
        p_cg = z_cg + (rz_new / max(rz, 1e-24)) * p_cg
        rz = rz_new
    return dx, False


def _retract_poses(poses: Sequence[SE3Pose], dxi: np.ndarray) -> List[SE3Pose]:
    updated: List[SE3Pose] = []
    for i, pose in enumerate(poses):
        dv = dxi[6 * i : 6 * i + 3]
        dw = dxi[6 * i + 3 : 6 * i + 6]
        updated.append(SE3Pose(so3_exp(dw) @ pose.rotation, pose.translation + dv))
    return updated


def solve_sparse_se3_mates(
    initial_poses: Sequence[SE3Pose],
    mates: Sequence[MateConstraintSE3],
    *,
    max_iterations: int = 40,
    tol: float = 1e-6,
    initial_damping: float = 1e-3,
    warm_start: Optional[Sequence[SE3Pose]] = None,
    force_numpy: bool = False,
) -> SE3SolveResult:
    """Solve 3D assembly mates on SE(3) with block-sparse LM and active-set limits."""
    poses = list(warm_start if warm_start is not None else initial_poses)
    n_bodies = len(poses)
    if n_bodies < 1:
        raise ValueError("At least one rigid body pose is required")

    n_vars = 6 * n_bodies
    lam = float(initial_damping)
    used_scipy = False
    iters = 0

    hinges = collect_hinge_axes(mates)
    poses = seed_angle_saddles(poses, mates, hinges, tol, so3_exp, SE3Pose)
    res, rows, cols, vals, m, active_lim = _assemble_se3_system(poses, mates, hinges)
    cost = 0.5 * float(np.dot(res, res))

    for it in range(1, max_iterations + 1):
        max_err = float(np.max(np.abs(res))) if res.size else 0.0
        if max_err <= tol:
            return SE3SolveResult(True, iters, float(np.linalg.norm(res)), max_err, tuple(poses), active_lim, m, used_scipy)

        dxi, used_scipy = _solve_tangent_step(m, n_vars, rows, cols, vals, res, lam, force_numpy=force_numpy)
        if not np.all(np.isfinite(dxi)):
            lam = min(lam * 10.0, 1e8)
            continue

        trial_poses = _retract_poses(poses, dxi)
        res_t, rows_t, cols_t, vals_t, m_t, act_t = _assemble_se3_system(trial_poses, mates, hinges)
        cost_t = 0.5 * float(np.dot(res_t, res_t))
        iters = it

        if cost_t <= cost or act_t != active_lim:
            poses, res, rows, cols, vals, m, active_lim = trial_poses, res_t, rows_t, cols_t, vals_t, m_t, act_t
            cost = cost_t
            lam = max(lam * 0.2, 1e-12)
        else:
            lam = min(lam * 5.0, 1e8)

    max_err = float(np.max(np.abs(res))) if res.size else 0.0
    return SE3SolveResult(
        converged=(max_err <= tol),
        iterations=iters,
        residual_norm=float(np.linalg.norm(res)),
        max_error=max_err,
        poses=tuple(poses),
        active_limit_count=active_lim,
        num_equations=m,
        used_scipy=used_scipy,
    )
