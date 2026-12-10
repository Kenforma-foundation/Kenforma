"""Sketch continuity relations: pierce, equal_curve_length, G2 curvature & G3 torsion."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

# 5-point Gauss-Legendre quadrature nodes and weights on [0, 1]
_GL5_NODES = np.array(
    [0.0469100770306680, 0.2307653449471585, 0.5000000000000000, 0.7692346550528415, 0.9530899229693320],
    dtype=float,
)
_GL5_WEIGHTS = np.array(
    [0.1184634425280945, 0.2393143352496832, 0.2844444444444444, 0.2393143352496832, 0.1184634425280945],
    dtype=float,
)


@dataclass(frozen=True)
class ContinuityResidualResult:
    """Residual vector, Jacobian matrix & pass status for a geometric continuity relation."""

    relation: str
    residuals: tuple[float, ...]
    max_abs_residual: float
    jacobian_shape: tuple[int, int]
    jacobian: tuple[tuple[float, ...], ...]
    satisfied: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "relation": self.relation,
            "residuals": [float(r) for r in self.residuals],
            "max_abs_residual": float(self.max_abs_residual),
            "jacobian_shape": [int(self.jacobian_shape[0]), int(self.jacobian_shape[1])],
            "satisfied": bool(self.satisfied),
        }


def _bezier_eval_derivs(ctrl: np.ndarray, t: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Return (C(t), C'(t), C''(t), C'''(t)) for a cubic Bezier with 4 control points."""
    p0, p1, p2, p3 = ctrl[0], ctrl[1], ctrl[2], ctrl[3]
    u = 1.0 - t
    c0 = (u ** 3) * p0 + 3.0 * (u ** 2) * t * p1 + 3.0 * u * (t ** 2) * p2 + (t ** 3) * p3
    c1 = 3.0 * (u ** 2) * (p1 - p0) + 6.0 * u * t * (p2 - p1) + 3.0 * (t ** 2) * (p3 - p2)
    c2 = 6.0 * u * (p2 - 2.0 * p1 + p0) + 6.0 * t * (p3 - 2.0 * p2 + p1)
    c3 = 6.0 * (p3 - 3.0 * p2 + 3.0 * p1 - p0)
    return c0, c1, c2, c3


def cubic_bezier_arc_length(ctrl: np.ndarray) -> float:
    """Compute cubic Bezier arc length via 5-point Gauss-Legendre quadrature."""
    pts = np.asarray(ctrl, dtype=float)
    if pts.shape[0] != 4:
        raise ValueError("Cubic Bezier requires 4 control points")
    total = 0.0
    for node, weight in zip(_GL5_NODES, _GL5_WEIGHTS):
        _, c1, _, _ = _bezier_eval_derivs(pts, float(node))
        total += float(weight) * float(np.linalg.norm(c1))
    return total


def _signed_curvature_2d(c1: np.ndarray, c2: np.ndarray) -> float:
    speed = float(np.linalg.norm(c1))
    if speed <= 1e-12:
        return 0.0
    cross = float(c1[0] * c2[1] - c1[1] * c2[0])
    return cross / (speed ** 3)


def _curvature_and_torsion_3d(
    c1: np.ndarray, c2: np.ndarray, c3: np.ndarray
) -> tuple[float, float, float]:
    """Return (kappa, d_kappa_ds, torsion_tau) for a 3D space curve."""
    speed = float(np.linalg.norm(c1))
    if speed <= 1e-12:
        return 0.0, 0.0, 0.0
    c1_x_c2 = np.cross(c1, c2)
    norm_cross = float(np.linalg.norm(c1_x_c2))
    kappa = norm_cross / (speed ** 3)
    if norm_cross <= 1e-12:
        return kappa, 0.0, 0.0
    # Torsion tau = det([c1, c2, c3]) / ||c1 x c2||^2
    tau = float(np.dot(c1_x_c2, c3)) / (norm_cross ** 2)
    # d(kappa)/dt via chain rule, then divide by speed for d(kappa)/ds
    d_cross_dt = np.cross(c1, c3)
    d_norm_cross_dt = float(np.dot(c1_x_c2, d_cross_dt)) / norm_cross
    d_speed_dt = float(np.dot(c1, c2)) / speed
    d_kappa_dt = (d_norm_cross_dt * speed - 3.0 * norm_cross * d_speed_dt) / (speed ** 4)
    d_kappa_ds = d_kappa_dt / speed
    return kappa, d_kappa_ds, tau


def _fd_jacobian(func: Any, x: np.ndarray, eps: float = 1e-6) -> np.ndarray:
    """Central finite-difference Jacobian for deterministic solver verification."""
    r0 = np.asarray(func(x), dtype=float)
    jac = np.zeros((r0.size, x.size), dtype=float)
    for j in range(x.size):
        xp = x.copy()
        xm = x.copy()
        xp[j] += eps
        xm[j] -= eps
        rp = np.asarray(func(xp), dtype=float)
        rm = np.asarray(func(xm), dtype=float)
        jac[:, j] = (rp - rm) / (2.0 * eps)
    return jac


def pierce_residual_and_jacobian(
    pt_2d: tuple[float, float],
    curve_3d_pts: tuple[tuple[float, float, float], ...],
    plane_origin: tuple[float, float, float] = (0.0, 0.0, 0.0),
    plane_u: tuple[float, float, float] = (1.0, 0.0, 0.0),
    plane_v: tuple[float, float, float] = (0.0, 1.0, 0.0),
    plane_n: tuple[float, float, float] = (0.0, 0.0, 1.0),
    *,
    tol: float = 1e-4,
) -> ContinuityResidualResult:
    """Compute 2D pierce residual & 2x2 Jacobian for a point piercing a 3D curve."""
    if len(curve_3d_pts) < 2:
        raise ValueError("curve_3d_pts needs at least 2 points")
    o = np.asarray(plane_origin, dtype=float)
    u_vec = np.asarray(plane_u, dtype=float)
    v_vec = np.asarray(plane_v, dtype=float)
    n_vec = np.asarray(plane_n, dtype=float)
    n_vec = n_vec / max(1e-12, float(np.linalg.norm(n_vec)))

    # Find first segment crossing the sketch plane
    hit_3d: np.ndarray | None = None
    pts3 = [np.asarray(p, dtype=float) for p in curve_3d_pts]
    for i in range(len(pts3) - 1):
        d0 = float(np.dot(pts3[i] - o, n_vec))
        d1 = float(np.dot(pts3[i + 1] - o, n_vec))
        if abs(d0) <= 1e-12:
            hit_3d = pts3[i]
            break
        if (d0 < 0.0 <= d1) or (d1 < 0.0 <= d0):
            t = d0 / (d0 - d1)
            hit_3d = pts3[i] + t * (pts3[i + 1] - pts3[i])
            break
    if hit_3d is None:
        raise ValueError("3D curve does not pierce the sketch plane")

    rel = hit_3d - o
    target_u = float(np.dot(rel, u_vec))
    target_v = float(np.dot(rel, v_vec))
    rx = float(pt_2d[0]) - target_u
    ry = float(pt_2d[1]) - target_v
    jac = ((1.0, 0.0), (0.0, 1.0))
    max_r = max(abs(rx), abs(ry))
    return ContinuityResidualResult(
        relation="pierce",
        residuals=(rx, ry),
        max_abs_residual=max_r,
        jacobian_shape=(2, 2),
        jacobian=jac,
        satisfied=max_r <= tol,
    )


def equal_curve_length_residual_and_jacobian(
    ctrl_a: np.ndarray,
    ctrl_b: np.ndarray,
    *,
    tol: float = 1e-3,
) -> ContinuityResidualResult:
    """Compute equal_curve_length residual L(A) - L(B) and 1x16 Jacobian."""
    a = np.asarray(ctrl_a, dtype=float)
    b = np.asarray(ctrl_b, dtype=float)
    if a.shape != (4, 2) or b.shape != (4, 2):
        raise ValueError("ctrl_a and ctrl_b must both have shape (4, 2)")

    x0 = np.concatenate([a.ravel(), b.ravel()])

    def _eval(x: np.ndarray) -> np.ndarray:
        la = cubic_bezier_arc_length(x[:8].reshape(4, 2))
        lb = cubic_bezier_arc_length(x[8:].reshape(4, 2))
        return np.array([la - lb], dtype=float)

    res = _eval(x0)
    jac = _fd_jacobian(_eval, x0)
    max_r = float(np.max(np.abs(res)))
    return ContinuityResidualResult(
        relation="equal_curve_length",
        residuals=(float(res[0]),),
        max_abs_residual=max_r,
        jacobian_shape=(int(jac.shape[0]), int(jac.shape[1])),
        jacobian=tuple(tuple(float(v) for v in row) for row in jac),
        satisfied=max_r <= tol,
    )


def g2_curvature_continuity_residual(
    ctrl_a: np.ndarray,
    ctrl_b: np.ndarray,
    *,
    tol: float = 1e-4,
) -> ContinuityResidualResult:
    """Compute G0 position, G1 unit-tangent & G2 signed-curvature continuity residuals + Jacobian."""
    a = np.asarray(ctrl_a, dtype=float)
    b = np.asarray(ctrl_b, dtype=float)
    if a.shape != (4, 2) or b.shape != (4, 2):
        raise ValueError("ctrl_a and ctrl_b must both have shape (4, 2)")

    x0 = np.concatenate([a.ravel(), b.ravel()])

    def _eval(x: np.ndarray) -> np.ndarray:
        ca, c1a, c2a, _ = _bezier_eval_derivs(x[:8].reshape(4, 2), 1.0)
        cb, c1b, c2b, _ = _bezier_eval_derivs(x[8:].reshape(4, 2), 0.0)
        ta = c1a / max(1e-12, float(np.linalg.norm(c1a)))
        tb = c1b / max(1e-12, float(np.linalg.norm(c1b)))
        g1_cross = float(ta[0] * tb[1] - ta[1] * tb[0])
        ka = _signed_curvature_2d(c1a, c2a)
        kb = _signed_curvature_2d(c1b, c2b)
        return np.array([ca[0] - cb[0], ca[1] - cb[1], g1_cross, ka - kb], dtype=float)

    res = _eval(x0)
    jac = _fd_jacobian(_eval, x0)
    max_r = float(np.max(np.abs(res)))
    return ContinuityResidualResult(
        relation="g2_curvature_continuity",
        residuals=tuple(float(v) for v in res),
        max_abs_residual=max_r,
        jacobian_shape=(int(jac.shape[0]), int(jac.shape[1])),
        jacobian=tuple(tuple(float(v) for v in row) for row in jac),
        satisfied=max_r <= tol,
    )


def g3_torsion_continuity_residual(
    ctrl_a_3d: np.ndarray,
    ctrl_b_3d: np.ndarray,
    *,
    tol: float = 1e-3,
) -> ContinuityResidualResult:
    """Compute G2 curvature + G3 d(kappa)/ds & torsion continuity residuals + Jacobian in 3D."""
    a = np.asarray(ctrl_a_3d, dtype=float)
    b = np.asarray(ctrl_b_3d, dtype=float)
    if a.shape != (4, 3) or b.shape != (4, 3):
        raise ValueError("ctrl_a_3d and ctrl_b_3d must both have shape (4, 3)")

    x0 = np.concatenate([a.ravel(), b.ravel()])

    def _eval(x: np.ndarray) -> np.ndarray:
        ca, c1a, c2a, c3a = _bezier_eval_derivs(x[:12].reshape(4, 3), 1.0)
        cb, c1b, c2b, c3b = _bezier_eval_derivs(x[12:].reshape(4, 3), 0.0)
        ka, dka, tau_a = _curvature_and_torsion_3d(c1a, c2a, c3a)
        kb, dkb, tau_b = _curvature_and_torsion_3d(c1b, c2b, c3b)
        g0_err = float(np.linalg.norm(ca - cb))
        return np.array([g0_err, ka - kb, dka - dkb, tau_a - tau_b], dtype=float)

    res = _eval(x0)
    jac = _fd_jacobian(_eval, x0)
    max_r = float(np.max(np.abs(res)))
    return ContinuityResidualResult(
        relation="g3_torsion_continuity",
        residuals=tuple(float(v) for v in res),
        max_abs_residual=max_r,
        jacobian_shape=(int(jac.shape[0]), int(jac.shape[1])),
        jacobian=tuple(tuple(float(v) for v in row) for row in jac),
        satisfied=max_r <= tol,
    )
