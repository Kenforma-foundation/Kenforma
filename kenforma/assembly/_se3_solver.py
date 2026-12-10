"""
kenforma.assembly._se3_solver
=============================
Lie-group SE(3) tangent-space sparse Levenberg-Marquardt assembly mate
solver with rigid-body connected-component cluster partitioning.

Pose updates live on the SE(3) manifold via exact Rodrigues ``exp_so3`` /
``exp_se3`` maps, eliminating Euler gimbal lock and quaternion drift.
Independent sub-assemblies solve in decoupled connected components.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
import math
from typing import Callable, Optional, Sequence

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve


# ── Exact Lie-group SO(3) / SE(3) primitives ─────────────────────────────────

def skew(v: np.ndarray) -> np.ndarray:
    """3×3 skew-symmetric matrix ``[v]_x``."""
    vx, vy, vz = float(v[0]), float(v[1]), float(v[2])
    return np.array(
        [[0.0, -vz, vy], [vz, 0.0, -vx], [-vy, vx, 0.0]], dtype=np.float64)


def _rodrigues_abc(theta2: float) -> tuple[float, float, float]:
    if theta2 < 1e-16:
        t4 = theta2 * theta2
        return (1.0 - theta2 / 6.0 + t4 / 120.0,
                0.5 - theta2 / 24.0 + t4 / 720.0,
                (1.0 / 6.0) - theta2 / 120.0 + t4 / 5040.0)
    theta = math.sqrt(theta2)
    A = math.sin(theta) / theta
    return A, (1.0 - math.cos(theta)) / theta2, (1.0 - A) / theta2


def exp_so3(omega: np.ndarray) -> np.ndarray:
    """Exact Rodrigues exponential map ``so(3) -> SO(3)``."""
    w = np.asarray(omega, dtype=np.float64)
    A, B, _ = _rodrigues_abc(float(np.dot(w, w)))
    K = skew(w)
    return np.eye(3, dtype=np.float64) + A * K + B * (K @ K)


def log_so3(R: np.ndarray) -> np.ndarray:
    """Exact logarithmic map ``SO(3) -> so(3)`` (full precision at 0 and pi)."""
    R = np.asarray(R, dtype=np.float64)
    vee = np.array(
        [R[2, 1] - R[1, 2], R[0, 2] - R[2, 0], R[1, 0] - R[0, 1]],
        dtype=np.float64,
    )
    norm_vee = float(np.linalg.norm(vee))
    theta = math.atan2(norm_vee, float(np.trace(R)) - 1.0)
    if theta < 1e-7:
        return 0.5 * (1.0 + (theta * theta) / 6.0) * vee
    if theta > math.pi - 1e-5:
        M = 0.5 * (R + np.eye(3, dtype=np.float64))
        idx = int(np.argmax(np.diag(M)))
        axis = np.zeros(3, dtype=np.float64)
        axis[idx] = math.sqrt(max(0.0, float(M[idx, idx])))
        if axis[idx] > 1e-12:
            for j in range(3):
                if j != idx:
                    axis[j] = float(M[idx, j]) / axis[idx]
        n = float(np.linalg.norm(axis))
        if n > 1e-12:
            axis /= n
        return (-theta if float(np.dot(axis, vee)) < 0.0 else theta) * axis
    return (theta / norm_vee) * vee


def exp_se3(xi: np.ndarray) -> np.ndarray:
    """Exact exponential map ``se(3) -> SE(3)`` for ``xi = [v (3), w (3)]``."""
    xi = np.asarray(xi, dtype=np.float64)
    v, w = xi[:3], xi[3:6]
    A, B, C = _rodrigues_abc(float(np.dot(w, w)))
    K = skew(w)
    K2 = K @ K
    I3 = np.eye(3, dtype=np.float64)
    T = np.eye(4, dtype=np.float64)
    T[:3, :3] = I3 + A * K + B * K2
    T[:3, 3] = (I3 + B * K + C * K2) @ v
    return T


def log_se3(T: np.ndarray) -> np.ndarray:
    """Exact logarithmic map ``SE(3) -> se(3)`` returning ``[v (3), w (3)]``."""
    T = np.asarray(T, dtype=np.float64)
    w = log_so3(T[:3, :3])
    theta2 = float(np.dot(w, w))
    K = skew(w)
    D = ((1.0 / 12.0) + theta2 / 720.0 if theta2 < 1e-12
         else (1.0 - (0.5 * math.sqrt(theta2)) / math.tan(0.5 * math.sqrt(theta2))) / theta2)
    v = (np.eye(3, dtype=np.float64) - 0.5 * K + D * (K @ K)) @ T[:3, 3]
    return np.concatenate([v, w])


def _reorthogonalize(R: np.ndarray) -> np.ndarray:
    if float(np.max(np.abs(R.T @ R - np.eye(3)))) < 1e-12:
        return R
    U, _, Vt = np.linalg.svd(R)
    R_clean = U @ Vt
    if np.linalg.det(R_clean) < 0.0:
        U[:, -1] *= -1.0
        R_clean = U @ Vt
    return R_clean


# ── Cluster decomposition ────────────────────────────────────────────────────

def _mate_instance_names(mc) -> list[str]:
    from kenforma.assembly import MateType

    kind = mc.kind
    if kind == MateType.FIXED:
        return []
    if kind == MateType.SYMMETRIC:
        from kenforma.assembly import _symmetric_entities
        ents = _symmetric_entities(mc)
    elif kind == MateType.PATH:
        from kenforma.assembly import _path_entities
        ents = _path_entities(mc)
    else:
        ents = (getattr(mc, 'entity_a', None), getattr(mc, 'entity_b', None))
    return [
        ent.instance.name for ent in ents
        if ent is not None and getattr(ent, 'instance', None) is not None
    ]


@dataclass(frozen=True)
class MateCluster:
    """One decoupled connected component of free instances and their mates."""

    inst_indices: tuple[int, ...]
    mates: tuple


def decompose_clusters(
    free_insts: Sequence, mates: Sequence,
) -> list[MateCluster]:
    """Partition free instances into connected components via mate edges."""
    n_free = len(free_insts)
    name_to_idx = {inst.name: i for i, inst in enumerate(free_insts)}
    adj: list[set[int]] = [set() for _ in range(n_free)]
    mate_free_idxs: list[list[int]] = []

    for mc in mates:
        touched = sorted({
            name_to_idx[n] for n in _mate_instance_names(mc) if n in name_to_idx
        })
        mate_free_idxs.append(touched)
        for a in range(len(touched)):
            for b in range(a + 1, len(touched)):
                adj[touched[a]].add(touched[b])
                adj[touched[b]].add(touched[a])

    visited = [False] * n_free
    comp_of = [-1] * n_free
    components: list[list[int]] = []
    for start in range(n_free):
        if visited[start]:
            continue
        cid = len(components)
        q, visited[start], nodes = deque([start]), True, []
        while q:
            u = q.popleft()
            comp_of[u] = cid
            nodes.append(u)
            for v in adj[u]:
                if not visited[v]:
                    visited[v] = True
                    q.append(v)
        nodes.sort()
        components.append(nodes)

    comp_mates: list[list] = [[] for _ in range(len(components))]
    for mc, touched in zip(mates, mate_free_idxs):
        if touched:
            comp_mates[comp_of[touched[0]]].append(mc)

    return [
        MateCluster(inst_indices=tuple(nodes), mates=tuple(mlist))
        for nodes, mlist in zip(components, comp_mates) if mlist
    ]


# ── Tangent-space analytic residual & sparse Jacobian ────────────────────────

def _add_block(
    jr: list[int], jc: list[int], jv: list[float],
    row_start: int, col_start: int, mat: np.ndarray,
) -> None:
    arr = np.atleast_2d(mat)
    rr, cc = np.nonzero(arr)
    for r, c in zip(rr.tolist(), cc.tolist()):
        jr.append(row_start + r)
        jc.append(col_start + c)
        jv.append(float(arr[r, c]))


def _add_mech_fd_jac(mc, transforms, cluster_insts, local_idx, r0, jr, jc, jv) -> None:
    from kenforma.assembly.mechanical import mechanical_rows

    eps = 1e-7

    def lookup(inst):
        return transforms.get(inst.name, inst.transform)
    for li in sorted({local_idx[n] for n in _mate_instance_names(mc) if n in local_idx}):
        iname = cluster_insts[li].name
        T0 = transforms[iname]
        for d in range(6):
            dxi = np.zeros(6, dtype=np.float64)
            dxi[d] = eps
            transforms[iname] = exp_se3(dxi) @ T0
            rp = np.asarray(mechanical_rows(mc, lookup))
            transforms[iname] = exp_se3(-dxi) @ T0
            rm = np.asarray(mechanical_rows(mc, lookup))
            transforms[iname] = T0
            _add_block(jr, jc, jv, r0, li * 6 + d, ((rp - rm) / (2.0 * eps)).reshape(-1, 1))


def _eval_cluster_residuals_and_jacobian(
    transforms: dict[str, np.ndarray],
    cluster_insts: Sequence,
    mates: Sequence,
    *,
    need_jacobian: bool = True,
) -> tuple[np.ndarray, Optional[sparse.csr_matrix]]:
    """Evaluate residuals and analytic SE(3) left-perturbation Jacobian."""
    from kenforma.assembly import (
        AxisRef, FaceRef, FrameRef, MateType, _angle_direction_local,
        _midplane_pair_faces, _path_entities, _path_parameter,
        _path_residual_vector, _path_validate, _symmetric_entities,
        angle_residual_components,
    )
    from kenforma.assembly.mechanical import is_mechanical, mechanical_rows

    local_idx = {inst.name: i for i, inst in enumerate(cluster_insts)}
    res: list[float] = []
    jr: list[int] = []
    jc: list[int] = []
    jv: list[float] = []

    def pt(T, p):
        return T[:3, :3] @ p + T[:3, 3]

    def emit(idx: Optional[int], r0: int, col_off: int, mat: np.ndarray) -> None:
        if need_jacobian and idx is not None:
            _add_block(jr, jc, jv, r0, idx * 6 + col_off, mat)

    for mc in mates:
        kind = mc.kind
        if kind == MateType.FIXED:
            continue
        if is_mechanical(mc):
            r_base = np.asarray(mechanical_rows(
                mc, lambda inst: transforms.get(inst.name, inst.transform)),
                dtype=np.float64)
            r0 = len(res)
            res.extend(r_base.tolist())
            if need_jacobian and len(r_base) > 0:
                _add_mech_fd_jac(mc, transforms, cluster_insts, local_idx, r0, jr, jc, jv)
            continue
        if kind == MateType.SYMMETRIC:
            fa, fb, plane = _symmetric_entities(mc)
            Ta = transforms.get(fa.instance.name, fa.instance.transform)
            Tb = transforms.get(fb.instance.name, fb.instance.transform)
            Tp = transforms.get(plane.instance.name, plane.instance.transform)
            n = Tp[:3, :3] @ plane.normal_local
            r0 = len(res)
            res.append(float(np.dot(0.5 * (pt(Ta, fa.point_local) + pt(Tb, fb.point_local)) - pt(Tp, plane.point_local), n)))
            emit(local_idx.get(fa.instance.name), r0, 0, 0.5 * n)
            emit(local_idx.get(fb.instance.name), r0, 0, 0.5 * n)
            emit(local_idx.get(plane.instance.name), r0, 0, -n)
            continue
        if kind == MateType.PATH:
            pts = _path_validate(mc)
            point, path = _path_entities(mc)
            Ta = transforms.get(point.instance.name, point.instance.transform)
            Tb = transforms.get(path.instance.name, path.instance.transform)
            p, p0, p1 = pt(Ta, point.point_local), pt(Tb, pts[0]), pt(Tb, pts[1])
            lock, target = _path_parameter(mc)
            r0 = len(res)
            res.extend(_path_residual_vector(p, p0, p1, lock, target).tolist())
            J_tr = -skew(p1 - p0) if lock == 'free' else np.eye(3)
            emit(local_idx.get(point.instance.name), r0, 0, J_tr)
            emit(local_idx.get(path.instance.name), r0, 0, -J_tr)
            continue

        ea, eb = mc.entity_a, mc.entity_b
        if ea is None or eb is None:
            continue
        Ta = transforms.get(ea.instance.name, ea.instance.transform)
        Tb = transforms.get(eb.instance.name, eb.instance.transform)
        ia, ib = local_idx.get(ea.instance.name), local_idx.get(eb.instance.name)

        if kind in (MateType.COINCIDENT, MateType.OFFSET, MateType.HINGE):
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                na, pa, pb = Ta[:3, :3] @ ea.normal_local, pt(Ta, ea.point_local), pt(Tb, eb.point_local)
                val = float(np.dot(pb - pa, na)) - (0.0 if kind == MateType.COINCIDENT else mc.offset_si)
                r0 = len(res)
                if kind == MateType.HINGE and val <= 0.0:
                    res.append(0.0)
                    continue
                res.append(val)
                if need_jacobian:
                    na_x_pb = np.cross(na, pb)
                    emit(ia, r0, 0, np.concatenate([-na, na_x_pb]))
                    emit(ib, r0, 0, np.concatenate([na, -na_x_pb]))
                if kind == MateType.COINCIDENT:
                    nb = Tb[:3, :3] @ eb.normal_local
                    sense = getattr(mc, 'sense', None)
                    r1 = len(res)
                    if sense is None:
                        res.extend(np.cross(na, nb).tolist())
                        if need_jacobian:
                            Ka, Kb = skew(na), skew(nb)
                            emit(ia, r1, 3, Kb @ Ka)
                            emit(ib, r1, 3, -(Ka @ Kb))
                    else:
                        s = float(sense)
                        res.extend((na - s * nb).tolist())
                        if need_jacobian:
                            emit(ia, r1, 3, -skew(na))
                            emit(ib, r1, 3, s * skew(nb))
        elif kind in (MateType.ALIGNED, MateType.PARALLEL):
            is_ax = kind == MateType.ALIGNED and isinstance(ea, AxisRef) and isinstance(eb, AxisRef)
            is_fc = kind == MateType.PARALLEL and isinstance(ea, FaceRef) and isinstance(eb, FaceRef)
            if is_ax or is_fc:
                da = Ta[:3, :3] @ (ea.direction_local if is_ax else ea.normal_local)
                db = Tb[:3, :3] @ (eb.direction_local if is_ax else eb.normal_local)
                sense = getattr(mc, 'sense', None) if is_ax else None
                r0 = len(res)
                if sense is not None:
                    s = float(sense)
                    res.extend((da - s * db).tolist())
                    if need_jacobian:
                        emit(ia, r0, 3, -skew(da))
                        emit(ib, r0, 3, s * skew(db))
                else:
                    res.extend(np.cross(da, db).tolist())
                    if need_jacobian:
                        Ka, Kb = skew(da), skew(db)
                        emit(ia, r0, 3, Kb @ Ka)
                        emit(ib, r0, 3, -(Ka @ Kb))
        elif kind == MateType.CONCENTRIC:
            if isinstance(ea, AxisRef) and isinstance(eb, AxisRef):
                da, db = Ta[:3, :3] @ ea.direction_local, Tb[:3, :3] @ eb.direction_local
                pa, pb = pt(Ta, ea.point_local), pt(Tb, eb.point_local)
                r0 = len(res)
                res.extend(np.cross(da, db).tolist())
                res.extend(np.cross(pb - pa, da).tolist())
                if need_jacobian:
                    Ka, Kb = skew(da), skew(db)
                    emit(ia, r0, 3, Kb @ Ka)
                    emit(ia, r0 + 3, 0, Ka)
                    emit(ia, r0 + 3, 3, -(Ka @ skew(pa)) - (skew(pb - pa) @ Ka))
                    emit(ib, r0, 3, -(Ka @ Kb))
                    emit(ib, r0 + 3, 0, -Ka)
                    emit(ib, r0 + 3, 3, Ka @ skew(pb))
                sense = getattr(mc, 'sense', None)
                if sense is not None:
                    s = float(sense)
                    r1 = len(res)
                    res.extend((da - s * db).tolist())
                    if need_jacobian:
                        emit(ia, r1, 3, -skew(da))
                        emit(ib, r1, 3, s * skew(db))
        elif kind == MateType.FRAME:
            if isinstance(ea, FrameRef) and isinstance(eb, FrameRef):
                oa, ob = pt(Ta, ea.origin_local), pt(Tb, eb.origin_local)
                xa = Ta[:3, :3] @ ea.x_dir_local
                ya = Ta[:3, :3] @ ea.y_dir_local
                za = Ta[:3, :3] @ ea.z_dir_local
                xb = Tb[:3, :3] @ eb.x_dir_local
                yb = Tb[:3, :3] @ eb.y_dir_local
                for axis_w in (xa, ya, za):
                    rk = len(res)
                    res.append(float(np.dot(ob - oa, axis_w)))
                    if need_jacobian:
                        ax_x_ob = np.cross(axis_w, ob)
                        emit(ia, rk, 0, np.concatenate([-axis_w, ax_x_ob]))
                        emit(ib, rk, 0, np.concatenate([axis_w, -ax_x_ob]))
                for va, vb in ((xa, xb), (ya, yb)):
                    rk = len(res)
                    res.extend((va - vb).tolist())
                    if need_jacobian:
                        emit(ia, rk, 3, -skew(va))
                        emit(ib, rk, 3, skew(vb))
        elif kind == MateType.PERPENDICULAR:
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                na, nb = Ta[:3, :3] @ ea.normal_local, Tb[:3, :3] @ eb.normal_local
                r0 = len(res)
                res.append(float(np.dot(na, nb)))
                if need_jacobian:
                    axb = np.cross(na, nb)
                    emit(ia, r0, 3, axb)
                    emit(ib, r0, 3, -axb)
        elif kind == MateType.ANGLE:
            da_loc, db_loc = _angle_direction_local(ea), _angle_direction_local(eb)
            if da_loc is not None and db_loc is not None:
                na, nb = Ta[:3, :3] @ da_loc, Tb[:3, :3] @ db_loc
                rc = angle_residual_components(na, nb, mc.angle_rad)
                r0 = len(res)
                res.extend(rc.tolist())
                if need_jacobian:
                    if len(rc) == 3:
                        s = 1.0 if abs(mc.angle_rad) < 1e-6 else -1.0
                        emit(ia, r0, 3, -skew(na))
                        emit(ib, r0, 3, s * skew(nb))
                    else:
                        axb = np.cross(na, nb)
                        emit(ia, r0, 3, axb)
                        emit(ib, r0, 3, -axb)
        elif kind == MateType.TANGENT:
            if isinstance(ea, FaceRef) and isinstance(eb, AxisRef):
                na, db = Ta[:3, :3] @ ea.normal_local, Tb[:3, :3] @ eb.direction_local
                pa, pb = pt(Ta, ea.point_local), pt(Tb, eb.point_local)
                r0 = len(res)
                res.append(float(np.dot(db, na)))
                res.append(float(np.dot(pb - pa, na)) - mc.radius_si)
                if need_jacobian:
                    axb, na_x_pb = np.cross(na, db), np.cross(na, pb)
                    emit(ia, r0, 3, axb)
                    emit(ia, r0 + 1, 0, np.concatenate([-na, na_x_pb]))
                    emit(ib, r0, 3, -axb)
                    emit(ib, r0 + 1, 0, np.concatenate([na, -na_x_pb]))
        elif kind in (MateType.MIDPLANE, MateType.WIDTH):
            if isinstance(ea, FaceRef) and isinstance(eb, FaceRef):
                faces = _midplane_pair_faces(mc)
                if faces is not None:
                    pa1, pa2, pb1, pb2 = faces
                    na = Ta[:3, :3] @ pa1.normal_local
                    ma = pt(Ta, 0.5 * (pa1.point_local + pa2.point_local))
                    mb = pt(Tb, 0.5 * (pb1.point_local + pb2.point_local))
                    r0 = len(res)
                    res.append(float(np.dot(mb - ma, na)))
                    emit(ia, r0, 0, -na)
                    emit(ib, r0, 0, na)

    r_arr = np.asarray(res, dtype=np.float64)
    if not need_jacobian:
        return r_arr, None
    J = sparse.coo_matrix(
        (jv, (jr, jc)), shape=(len(r_arr), 6 * len(cluster_insts)), dtype=np.float64,
    ).tocsr()
    return r_arr, J


# ── Tangent-space Levenberg-Marquardt solver ─────────────────────────────────

@dataclass
class SE3SolveOutput:
    """Output returned by :func:`minimize_se3`."""

    x: np.ndarray
    transforms: dict[str, np.ndarray]
    nit: int
    cancelled: bool
    n_clusters: int
    message: str


def _solve_cluster_lm(
    transforms: dict[str, np.ndarray],
    cluster_insts: Sequence,
    cluster_mates: Sequence,
    *,
    tol: float,
    max_iter: int,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> tuple[int, bool]:
    use_dense = 6 * len(cluster_insts) <= 48
    lam, n_iter, cancelled = 1e-4, 0, False
    r, J = _eval_cluster_residuals_and_jacobian(
        transforms, cluster_insts, cluster_mates, need_jacobian=True)
    m = len(r)
    if m == 0:
        return 0, False
    cost = 0.5 * float(np.dot(r, r))
    rms = math.sqrt((2.0 * cost) / m)
    if rms < tol:
        return 0, False

    for _ in range(max_iter):
        if should_cancel is not None:
            try:
                if should_cancel():
                    cancelled = True
                    break
            except Exception:  # noqa: BLE001
                pass
        n_iter += 1
        g = np.asarray(J.T @ r, dtype=np.float64)
        if float(np.max(np.abs(g))) < tol * 1e-3 and rms < tol * 10.0:
            break
        if use_dense:
            Jd = J.toarray()
            H = Jd.T @ Jd
            diag_scale = np.maximum(np.diag(H), 1.0)
        else:
            H = (J.T @ J).tocsc()
            diag_scale = np.maximum(H.diagonal(), 1.0)

        accepted = False
        for _inner in range(12):
            if use_dense:
                A = H + np.diag(lam * diag_scale)
                try:
                    dxi = np.linalg.solve(A, -g)
                except np.linalg.LinAlgError:
                    dxi, *_ = np.linalg.lstsq(A, -g, rcond=None)
            else:
                dxi = np.asarray(
                    spsolve(H + sparse.diags(lam * diag_scale, format='csc'), -g),
                    dtype=np.float64)
            if not np.all(np.isfinite(dxi)):
                lam = min(lam * 10.0, 1e10)
                continue
            if float(np.max(np.abs(dxi))) < 1e-14:
                break
            saved = {inst.name: transforms[inst.name] for inst in cluster_insts}
            for li, inst in enumerate(cluster_insts):
                T_new = exp_se3(dxi[li * 6: li * 6 + 6]) @ saved[inst.name]
                T_new[:3, :3] = _reorthogonalize(T_new[:3, :3])
                transforms[inst.name] = T_new
            r_try, _ = _eval_cluster_residuals_and_jacobian(
                transforms, cluster_insts, cluster_mates, need_jacobian=False)
            cost_try = 0.5 * float(np.dot(r_try, r_try))
            if cost_try < cost:
                cost, rms = cost_try, math.sqrt((2.0 * cost_try) / m)
                lam, accepted = max(lam / 3.0, 1e-12), True
                break
            transforms.update(saved)
            lam = min(lam * 5.0, 1e10)
        if not accepted or (rms < tol and float(np.max(np.abs(r_try))) < tol):
            break
        r, J = _eval_cluster_residuals_and_jacobian(
            transforms, cluster_insts, cluster_mates, need_jacobian=True)
    return n_iter, cancelled


def minimize_se3(
    x0: np.ndarray,
    free_insts: Sequence,
    all_transforms: dict[str, np.ndarray],
    mates: Sequence,
    *,
    initial_transforms: Optional[dict[str, np.ndarray]] = None,
    tol: float = 1e-8,
    max_iter: int = 500,
    should_cancel: Optional[Callable[[], bool]] = None,
) -> SE3SolveOutput:
    """Solve all decoupled rigid-body clusters on SE(3) and return poses."""
    from kenforma.assembly.solver import _pack_transform, _unpack_pose

    transforms = dict(all_transforms)
    if initial_transforms is not None:
        for inst in free_insts:
            transforms[inst.name] = initial_transforms[inst.name].copy()
    else:
        for i, inst in enumerate(free_insts):
            transforms[inst.name] = _unpack_pose(x0[i * 6: i * 6 + 6])

    clusters = decompose_clusters(free_insts, mates)
    total_iter, was_cancelled = 0, False
    for cluster in clusters:
        c_insts = [free_insts[i] for i in cluster.inst_indices]
        nit, cancelled = _solve_cluster_lm(
            transforms, c_insts, cluster.mates,
            tol=tol, max_iter=max_iter, should_cancel=should_cancel,
        )
        total_iter += nit
        if cancelled:
            was_cancelled = True
            break

    x_out = np.concatenate([
        _pack_transform(transforms[inst.name]) for inst in free_insts
    ]) if free_insts else np.zeros(0, dtype=np.float64)
    free_T = {inst.name: transforms[inst.name] for inst in free_insts}
    msg = (
        'cancelled by user' if was_cancelled
        else f'SE(3) LM converged across {len(clusters)} cluster(s)'
    )
    return SE3SolveOutput(
        x=x_out, transforms=free_T, nit=total_iter,
        cancelled=was_cancelled, n_clusters=len(clusters), message=msg,
    )
