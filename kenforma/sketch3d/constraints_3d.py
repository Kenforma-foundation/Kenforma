"""
kenforma.sketch3d.constraints_3d
================================
Variational 3D damped Levenberg-Marquardt constraint solver for ``Sketch3D``.

Pure Python + NumPy — zero OCC, PyQt6, or OpenGL imports.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Sequence

import numpy as np

from kenforma.sketch3d._entities import (
    Sketch3DLine,
    Sketch3DPoint,
    _to_si_length,
    xyz_si,
)

SUPPORTED_3D_CONSTRAINTS = frozenset({
    'fixed_3d',
    'coincident_3d',
    'distance_3d',
    'along_x',
    'along_y',
    'along_z',
    'parallel_3d',
    'perpendicular_3d',
    'on_plane',
    'equal_length_3d',
})


def _unit_vec3(vec: Sequence[float], what: str) -> tuple[float, float, float]:
    if isinstance(vec, (str, bytes)) or not hasattr(vec, '__iter__'):
        raise TypeError(f'{what} must be a 3-tuple of finite floats.')
    vals = [float(v) for v in vec]
    if len(vals) != 3 or not all(math.isfinite(v) for v in vals):
        raise ValueError(f'{what} must have 3 finite components.')
    norm = math.sqrt(vals[0] ** 2 + vals[1] ** 2 + vals[2] ** 2)
    if norm <= 1e-12:
        raise ValueError(f'{what} must be non-zero.')
    return (vals[0] / norm, vals[1] / norm, vals[2] / norm)


def _line_endpoints(obj, other=None) -> tuple[Sketch3DPoint, Sketch3DPoint]:
    if isinstance(obj, Sketch3DLine) and other is None:
        return (obj.start, obj.end)
    if isinstance(obj, Sketch3DPoint) and isinstance(other, Sketch3DPoint):
        return (obj, other)
    raise TypeError(
        'Expected a Sketch3DLine or two Sketch3DPoint objects.'
    )


def _ortho_basis(v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return two unit vectors orthonormal to unit vector ``v``."""
    ref = np.array([1.0, 0.0, 0.0]) if abs(v[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    e1 = np.cross(v, ref)
    e1 = e1 / max(float(np.linalg.norm(e1)), 1e-12)
    e2 = np.cross(v, e1)
    e2 = e2 / max(float(np.linalg.norm(e2)), 1e-12)
    return e1, e2


@dataclass(frozen=True)
class Sketch3DConstraint:
    """Declarative 3D variational constraint over ``Sketch3DPoint`` / ``Sketch3DLine``."""

    kind: str
    points: tuple[Sketch3DPoint, ...]
    params: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in SUPPORTED_3D_CONSTRAINTS:
            raise ValueError(
                f"Unsupported 3D constraint kind {self.kind!r}; "
                f"expected one of {sorted(SUPPORTED_3D_CONSTRAINTS)}."
            )
        for pt in self.points:
            if not isinstance(pt, Sketch3DPoint):
                raise TypeError(
                    f'Sketch3DConstraint({self.kind}) expects Sketch3DPoint '
                    f'entries, got {type(pt).__name__}.'
                )


@dataclass(frozen=True)
class Sketch3DSolveResult:
    """Summary of a variational 3D sketch constraint solve."""

    converged: bool
    status: str  # 'fully_constrained' | 'underconstrained' | 'overconstrained'
    iterations: int
    max_residual: float
    rms_residual: float
    total_variables: int
    n_equations: int
    jacobian_rank: int
    dof: int
    redundant_equations: int
    solved_points_si: dict[str, tuple[float, float, float]]


class Sketch3DConstraintSolver:
    """Variational damped Levenberg-Marquardt 3D constraint solver."""

    def __init__(self) -> None:
        self._points: list[Sketch3DPoint] = []
        self._point_ids: set[int] = set()
        self._constraints: list[Sketch3DConstraint] = []

    def add_point(self, pt: Sketch3DPoint) -> Sketch3DPoint:
        if not isinstance(pt, Sketch3DPoint):
            raise TypeError(f'add_point requires Sketch3DPoint, got {type(pt).__name__}.')
        if id(pt) not in self._point_ids:
            self._point_ids.add(id(pt))
            self._points.append(pt)
        return pt

    def _add(self, c: Sketch3DConstraint) -> Sketch3DConstraint:
        for pt in c.points:
            self.add_point(pt)
        self._constraints.append(c)
        return c

    # -- Constraint constructors ------------------------------------------------

    def fixed_3d(self, pt: Sketch3DPoint, target_xyz=None) -> Sketch3DConstraint:
        if not isinstance(pt, Sketch3DPoint):
            raise TypeError(f'fixed_3d requires Sketch3DPoint, got {type(pt).__name__}.')
        xyz = pt.xyz if target_xyz is None else xyz_si(target_xyz, what='fixed_3d.target_xyz')
        return self._add(Sketch3DConstraint('fixed_3d', (pt,), {'target_si': xyz}))

    def coincident_3d(self, p1: Sketch3DPoint, p2: Sketch3DPoint) -> Sketch3DConstraint:
        return self._add(Sketch3DConstraint('coincident_3d', (p1, p2)))

    def distance_3d(self, p1_or_line, p2_or_dist, distance=None) -> Sketch3DConstraint:
        if isinstance(p1_or_line, Sketch3DLine) and distance is None:
            p1, p2 = p1_or_line.start, p1_or_line.end
            dist_qty = p2_or_dist
        else:
            p1, p2 = p1_or_line, p2_or_dist
            dist_qty = distance
        d_si = _to_si_length(dist_qty, what='distance_3d.distance')
        if not math.isfinite(d_si) or d_si < 0.0:
            raise ValueError(f'distance_3d.distance must be finite and >= 0, got {dist_qty!r}.')
        return self._add(Sketch3DConstraint('distance_3d', (p1, p2), {'distance_si': d_si}))

    def along_x(self, line_or_p1, p2=None) -> Sketch3DConstraint:
        p1, p2_ = _line_endpoints(line_or_p1, p2)
        return self._add(Sketch3DConstraint('along_x', (p1, p2_)))

    def along_y(self, line_or_p1, p2=None) -> Sketch3DConstraint:
        p1, p2_ = _line_endpoints(line_or_p1, p2)
        return self._add(Sketch3DConstraint('along_y', (p1, p2_)))

    def along_z(self, line_or_p1, p2=None) -> Sketch3DConstraint:
        p1, p2_ = _line_endpoints(line_or_p1, p2)
        return self._add(Sketch3DConstraint('along_z', (p1, p2_)))

    def parallel_3d(self, line1: Sketch3DLine, line2: Sketch3DLine) -> Sketch3DConstraint:
        a0, a1 = _line_endpoints(line1)
        b0, b1 = _line_endpoints(line2)
        return self._add(Sketch3DConstraint('parallel_3d', (a0, a1, b0, b1)))

    def perpendicular_3d(self, line1: Sketch3DLine, line2: Sketch3DLine) -> Sketch3DConstraint:
        a0, a1 = _line_endpoints(line1)
        b0, b1 = _line_endpoints(line2)
        return self._add(Sketch3DConstraint('perpendicular_3d', (a0, a1, b0, b1)))

    def on_plane(
        self,
        pt: Sketch3DPoint,
        plane_origin,
        plane_normal: Sequence[float],
    ) -> Sketch3DConstraint:
        if not isinstance(pt, Sketch3DPoint):
            raise TypeError(f'on_plane requires Sketch3DPoint, got {type(pt).__name__}.')
        orig_si = xyz_si(plane_origin, what='on_plane.plane_origin')
        unit_n = _unit_vec3(plane_normal, 'on_plane.plane_normal')
        return self._add(
            Sketch3DConstraint('on_plane', (pt,), {'origin_si': orig_si, 'normal': unit_n})
        )

    def equal_length_3d(self, line1: Sketch3DLine, line2: Sketch3DLine) -> Sketch3DConstraint:
        a0, a1 = _line_endpoints(line1)
        b0, b1 = _line_endpoints(line2)
        return self._add(Sketch3DConstraint('equal_length_3d', (a0, a1, b0, b1)))

    # -- Residual & Jacobian evaluation -----------------------------------------

    def _residuals(self, x: np.ndarray, idx_map: dict[int, int]) -> np.ndarray:
        def _p(pt: Sketch3DPoint) -> np.ndarray:
            k = idx_map[id(pt)]
            return x[3 * k : 3 * k + 3]

        res: list[float] = []
        for c in self._constraints:
            k = c.kind
            if k == 'fixed_3d':
                p = _p(c.points[0])
                t = c.params['target_si']
                res.extend((float(p[0] - t[0]), float(p[1] - t[1]), float(p[2] - t[2])))
            elif k == 'coincident_3d':
                d = _p(c.points[0]) - _p(c.points[1])
                res.extend((float(d[0]), float(d[1]), float(d[2])))
            elif k == 'distance_3d':
                d = _p(c.points[1]) - _p(c.points[0])
                dist = float(np.linalg.norm(d))
                res.append(dist - float(c.params['distance_si']))
            elif k == 'along_x':
                d = _p(c.points[1]) - _p(c.points[0])
                res.extend((float(d[1]), float(d[2])))
            elif k == 'along_y':
                d = _p(c.points[1]) - _p(c.points[0])
                res.extend((float(d[0]), float(d[2])))
            elif k == 'along_z':
                d = _p(c.points[1]) - _p(c.points[0])
                res.extend((float(d[0]), float(d[1])))
            elif k == 'parallel_3d':
                v1 = _p(c.points[1]) - _p(c.points[0])
                v2 = _p(c.points[3]) - _p(c.points[2])
                n1 = max(float(np.linalg.norm(v1)), 1e-12)
                n2 = max(float(np.linalg.norm(v2)), 1e-12)
                u1, u2 = v1 / n1, v2 / n2
                e1, e2 = _ortho_basis(u1)
                res.extend((float(np.dot(u2, e1)), float(np.dot(u2, e2))))
            elif k == 'perpendicular_3d':
                v1 = _p(c.points[1]) - _p(c.points[0])
                v2 = _p(c.points[3]) - _p(c.points[2])
                n1 = max(float(np.linalg.norm(v1)), 1e-12)
                n2 = max(float(np.linalg.norm(v2)), 1e-12)
                res.append(float(np.dot(v1, v2) / (n1 * n2)))
            elif k == 'on_plane':
                p = _p(c.points[0])
                o = np.asarray(c.params['origin_si'], dtype=float)
                n = np.asarray(c.params['normal'], dtype=float)
                res.append(float(np.dot(p - o, n)))
            elif k == 'equal_length_3d':
                l1 = float(np.linalg.norm(_p(c.points[1]) - _p(c.points[0])))
                l2 = float(np.linalg.norm(_p(c.points[3]) - _p(c.points[2])))
                res.append(l1 - l2)
        return np.asarray(res, dtype=float)

    def _jacobian(self, x: np.ndarray, idx_map: dict[int, int], eps: float = 1e-7) -> np.ndarray:
        r0 = self._residuals(x, idx_map)
        m, n = len(r0), len(x)
        if m == 0 or n == 0:
            return np.zeros((m, n), dtype=float)
        J = np.zeros((m, n), dtype=float)
        for j in range(n):
            xp = x.copy()
            xm = x.copy()
            xp[j] += eps
            xm[j] -= eps
            J[:, j] = (self._residuals(xp, idx_map) - self._residuals(xm, idx_map)) / (2.0 * eps)
        return J

    def solve(
        self,
        *,
        tol: float = 1e-9,
        max_iter: int = 200,
        apply: bool = True,
    ) -> Sketch3DSolveResult:
        """Solve the 3D constraint system with damped Levenberg-Marquardt."""
        idx_map = {id(pt): i for i, pt in enumerate(self._points)}
        n_vars = 3 * len(self._points)
        x = np.zeros(n_vars, dtype=float)
        for i, pt in enumerate(self._points):
            x[3 * i : 3 * i + 3] = pt.xyz

        r = self._residuals(x, idx_map)
        m_eq = len(r)
        if m_eq == 0:
            solved = {pt.name: pt.xyz for pt in self._points}
            return Sketch3DSolveResult(
                converged=True,
                status='fully_constrained' if n_vars == 0 else 'underconstrained',
                iterations=0,
                max_residual=0.0,
                rms_residual=0.0,
                total_variables=n_vars,
                n_equations=0,
                jacobian_rank=0,
                dof=n_vars,
                redundant_equations=0,
                solved_points_si=solved,
            )

        lam = 1e-4
        iters = 0
        for iters in range(1, max_iter + 1):
            max_r = float(np.max(np.abs(r)))
            if max_r <= tol:
                break
            J = self._jacobian(x, idx_map)
            jtj = J.T @ J
            g = J.T @ r
            norm_r = float(np.linalg.norm(r))

            accepted = False
            for _ in range(12):
                A = jtj + lam * np.eye(n_vars)
                try:
                    dx = np.linalg.solve(A, -g)
                except np.linalg.LinAlgError:
                    dx, *_ = np.linalg.lstsq(A, -g, rcond=None)
                x_new = x + dx
                r_new = self._residuals(x_new, idx_map)
                if float(np.linalg.norm(r_new)) < norm_r:
                    x, r = x_new, r_new
                    lam = max(lam * 0.3, 1e-12)
                    accepted = True
                    break
                lam = min(lam * 5.0, 1e8)
            if not accepted:
                break

        J_final = self._jacobian(x, idx_map)
        rank = int(np.linalg.matrix_rank(J_final, tol=1e-6)) if m_eq > 0 and n_vars > 0 else 0
        max_r = float(np.max(np.abs(r)))
        rms_r = float(np.sqrt(np.mean(r * r)))
        converged = max_r <= tol
        dof = max(0, n_vars - rank)
        redundant = max(0, m_eq - rank)

        if redundant > 0 or not converged:
            status = 'overconstrained'
        elif dof == 0:
            status = 'fully_constrained'
        else:
            status = 'underconstrained'

        if apply and converged:
            for i, pt in enumerate(self._points):
                pt.set_si(float(x[3 * i]), float(x[3 * i + 1]), float(x[3 * i + 2]))

        solved = {
            pt.name: (float(x[3 * i]), float(x[3 * i + 1]), float(x[3 * i + 2]))
            for i, pt in enumerate(self._points)
        }
        return Sketch3DSolveResult(
            converged=converged,
            status=status,
            iterations=iters,
            max_residual=max_r,
            rms_residual=rms_r,
            total_variables=n_vars,
            n_equations=m_eq,
            jacobian_rank=rank,
            dof=dof,
            redundant_equations=redundant,
            solved_points_si=solved,
        )
