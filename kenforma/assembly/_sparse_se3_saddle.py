"""Collinear 0°/180° saddle-point escape helpers for ``sparse_se3_solver``.

For ``angle`` and ``limit_angle`` constraints whose residual is
``dot(a1, a2) - cos(theta)``, the analytic rotational Jacobian is proportional
to ``cross(a1, a2)``, which vanishes identically when ``a1`` and ``a2`` are
collinear (``0°`` or ``180°``). These helpers detect collinear saddles, prefer
the body pair's coaxial/parallel hinge axis when present, apply a small
deterministic rotational seed before LM, and provide a non-zero fallback
tangent if an intermediate iterate lands on a collinear saddle.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""
from __future__ import annotations

import math
from typing import Dict, List, Sequence, Tuple
import numpy as np


def _unit_vec(v: np.ndarray) -> np.ndarray:
    return v / max(float(np.linalg.norm(v)), 1e-12)


def _perp_unit_vec(a: np.ndarray) -> np.ndarray:
    ref = np.array([0.0, 0.0, 1.0], dtype=np.float64) if abs(float(a[2])) < 0.9 else np.array([1.0, 0.0, 0.0], dtype=np.float64)
    return _unit_vec(np.cross(a, ref))


def collect_hinge_axes(mates: Sequence) -> Dict[Tuple[int, int], Tuple[int, Tuple[float, float, float]]]:
    """Map unordered body pairs ``(min(b1,b2), max(b1,b2))`` to ``(owner_body, local_axis)``."""
    hinges: Dict[Tuple[int, int], Tuple[int, Tuple[float, float, float]]] = {}
    for m in mates:
        if m.kind in ("coaxial", "parallel_axis", "screw") and m.body2 >= 0:
            key = (min(m.body1, m.body2), max(m.body1, m.body2))
            if key not in hinges or m.kind == "coaxial":
                hinges[key] = (m.body1, m.axis1)
    return hinges


def saddle_rotation_axis(
    a1: np.ndarray,
    b1: int,
    b2: int,
    poses: Sequence,
    hinges: Dict[Tuple[int, int], Tuple[int, Tuple[float, float, float]]],
) -> np.ndarray:
    """Return a unit rotation axis orthogonal to ``a1`` (preferring the pair's hinge axis)."""
    key = (min(b1, b2), max(b1, b2))
    if key in hinges:
        owner, ax_local = hinges[key]
        h = _unit_vec(poses[owner].rotation @ np.asarray(ax_local, dtype=np.float64))
        h_perp = h - float(np.dot(h, a1)) * a1
        if float(np.linalg.norm(h_perp)) > 0.2:
            return _unit_vec(h_perp)
    return _perp_unit_vec(a1)


def seed_angle_saddles(
    poses: List,
    mates: Sequence,
    hinges: Dict[Tuple[int, int], Tuple[int, Tuple[float, float, float]]],
    tol: float,
    so3_exp_fn,
    pose_cls,
    eps_rad: float = 0.05,
) -> List:
    """Break exact 0°/180° collinear saddles on violated angle/limit_angle mates."""
    grounded = {m.body1 for m in mates if m.kind == "ground"}
    seeded: set[int] = set()
    out = list(poses)
    for m in mates:
        if m.kind not in ("angle", "limit_angle") or m.body2 < 0:
            continue
        b1, b2 = m.body1, m.body2
        a1 = _unit_vec(out[b1].rotation @ np.asarray(m.axis1, dtype=np.float64))
        a2 = _unit_vec(out[b2].rotation @ np.asarray(m.axis2, dtype=np.float64))
        if float(np.linalg.norm(np.cross(a1, a2))) >= 1e-6:
            continue
        dot_val = max(-1.0, min(1.0, float(np.dot(a1, a2))))
        if m.kind == "angle":
            violated = abs(dot_val - math.cos(float(m.value))) > max(tol, 1e-9)
        else:
            theta = math.acos(dot_val)
            lo = 0.0 if m.min_limit < 0.0 else float(m.min_limit)
            hi = max(abs(float(m.min_limit)), abs(float(m.max_limit))) if m.min_limit < 0.0 else float(m.max_limit)
            violated = (theta < lo - 1e-7) or (theta > hi + 1e-7)
        if not violated:
            continue
        target = b2 if b2 not in grounded else (b1 if b1 not in grounded else -1)
        if target < 0 or target in seeded:
            continue
        axis = saddle_rotation_axis(a1, b1, b2, out, hinges)
        sign = 1.0 if target == b2 else -1.0
        drot = so3_exp_fn(sign * eps_rad * axis)
        out[target] = pose_cls(drot @ out[target].rotation, out[target].translation)
        seeded.add(target)
    return out
