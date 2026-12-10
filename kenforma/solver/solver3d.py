"""
3D sketch solver.

A new dimension: 3 DOF per point (world XYZ, SI metres). This module
does not import ``kenforma.solver.solver`` or ``kenforma.solver.constraints``.
The 2D residual graph is untouched.
"""

from __future__ import annotations

import time

import numpy as np

from kenforma.solver.config import (
    ConstraintSystemStatus,
    EntityDof,
    EntityDofReport,
    SolveResult,
    SolveStatus,
    apply_fully_defined,
    unknown_arc_entities,
)
from kenforma.units import meter

_SUPPORTED = frozenset({
    'coincident', 'fixed', 'fixed_point', 'distance', 'length',
    'parallel_to_axis',
})

_FD_STEP = 1e-8
_ANGLE_TOL = 1e-9

_REMEDY = (
    " Pass an angle Quantity (e.g. 45 * degree) that matches the drawn "
    "arc, or drop the lock."
)
ARC_LOCK_MISMATCH = (
    "3D arc '{arc}': the {kind} lock is {lock:g} deg but the arc is drawn "
    "at {drawn:g} deg. The 3D solver does not move arcs yet, so the arc "
    "stays as drawn and the sketch is not fully defined."
) + _REMEDY
ARC_LOCK_CONFLICT = (
    "3D arc '{arc}': {kind} has conflicting locks ({values}). The arc "
    "stays as drawn at {drawn:g} deg and the sketch is not fully defined."
) + _REMEDY
ARC_LOCK_UNREADABLE = (
    "3D arc '{arc}': the {kind} lock is not an angle. The 3D solver does "
    "not move arcs yet, so the arc stays as drawn and the sketch is not "
    "fully defined."
) + _REMEDY
_LOCK_LABEL = {'start_angle': 'start angle', 'sweep_angle': 'sweep'}
_RANK_TOL = 1e-8
_RES_TOL = 1e-9


def _kind(expr) -> str:
    return 'fixed' if expr.kind == 'fixed_point' else expr.kind


def _length_si(value) -> float:
    if value is None:
        raise TypeError(
            "sk3.distance / sk3.length requires a positive length Quantity "
            "(e.g. 10 * mm)."
        )
    if hasattr(value, 'to'):
        return float(value.to(meter).magnitude)
    return float(value)


def _point_index(sketch) -> dict:
    return {pt: i for i, pt in enumerate(sketch._points.values())}


def _residual_rows(expr, pos: np.ndarray, index: dict) -> list[float]:
    kind = _kind(expr)
    if kind == 'coincident':
        a = pos[index[expr.lhs]]
        b = pos[index[expr.rhs]]
        return [float(a[0] - b[0]), float(a[1] - b[1]), float(a[2] - b[2])]
    if kind == 'fixed':
        a = pos[index[expr.lhs]]
        xyz = expr.params.get('xyz_si') or expr.lhs.xyz
        return [
            float(a[0] - xyz[0]),
            float(a[1] - xyz[1]),
            float(a[2] - xyz[2]),
        ]
    if kind == 'distance':
        a = pos[index[expr.lhs]]
        b = pos[index[expr.rhs]]
        target = _length_si(expr.value if expr.value is not None else expr.rhs)
        delta = a - b
        return [float(np.linalg.norm(delta) - target)]
    if kind == 'length':
        line = expr.lhs
        a = pos[index[line.start]]
        b = pos[index[line.end]]
        target = _length_si(expr.value if expr.value is not None else expr.rhs)
        delta = a - b
        return [float(np.linalg.norm(delta) - target)]
    if kind == 'parallel_to_axis':
        line = expr.lhs
        a = pos[index[line.start]]
        b = pos[index[line.end]]
        d = b - a
        axis = (expr.params or {}).get('axis', 'X')
        if axis == 'X':
            return [float(d[1]), float(d[2])]
        if axis == 'Y':
            return [float(d[0]), float(d[2])]
        return [float(d[0]), float(d[1])]
    return []


def _active_constraints(sketch) -> list:
    rows = []
    for expr in sketch._constraints:
        if expr.is_reference:
            continue
        if _kind(expr) not in _SUPPORTED:
            continue
        rows.append(expr)
    return rows


def _pack(sketch) -> np.ndarray:
    pts = list(sketch._points.values())
    if not pts:
        return np.zeros(0)
    return np.array([pt.xyz for pt in pts], dtype=float).ravel()


def _unpack_into(sketch, x: np.ndarray) -> None:
    pts = list(sketch._points.values())
    pos = x.reshape((-1, 3))
    for i, pt in enumerate(pts):
        pt.set_si(float(pos[i, 0]), float(pos[i, 1]), float(pos[i, 2]))


def _residuals(x: np.ndarray, sketch, index: dict, exprs: list) -> np.ndarray:
    if x.size == 0:
        return np.zeros(0)
    pos = x.reshape((-1, 3))
    rows: list[float] = []
    for expr in exprs:
        rows.extend(_residual_rows(expr, pos, index))
    return np.asarray(rows, dtype=float)


def _jacobian(x: np.ndarray, sketch, index: dict, exprs: list) -> np.ndarray:
    r0 = _residuals(x, sketch, index, exprs)
    n_res = int(r0.size)
    n_var = int(x.size)
    if n_res == 0 or n_var == 0:
        return np.zeros((n_res, n_var))
    jac = np.zeros((n_res, n_var))
    for j in range(n_var):
        xp = x.copy()
        xp[j] += _FD_STEP
        jac[:, j] = (_residuals(xp, sketch, index, exprs) - r0) / _FD_STEP
    return jac


def _rank(jac: np.ndarray) -> int:
    if jac.size == 0:
        return 0
    try:
        return int(np.linalg.matrix_rank(jac, tol=_RANK_TOL))
    except np.linalg.LinAlgError:
        return -1


def _status(n_free: int, n_res: int, rank: int, residual: float) -> tuple:
    if rank < 0:
        return SolveStatus.SINGULAR, ConstraintSystemStatus.UNKNOWN
    leftover = n_free - rank if n_free >= 0 else -1
    over = n_res > rank
    under = leftover > 0
    if over:
        return SolveStatus.OVERCONSTRAINED, ConstraintSystemStatus.OVERCONSTRAINED
    if under:
        return SolveStatus.UNDERCONSTRAINED, ConstraintSystemStatus.UNDERCONSTRAINED
    if n_free == 0 and n_res == 0:
        return SolveStatus.TRIVIAL, ConstraintSystemStatus.WELL_CONSTRAINED
    if residual <= _RES_TOL:
        return SolveStatus.CONVERGED, ConstraintSystemStatus.WELL_CONSTRAINED
    return SolveStatus.MAX_ITER, ConstraintSystemStatus.WELL_CONSTRAINED


def _solve_numeric(x0: np.ndarray, sketch, index, exprs) -> tuple[np.ndarray, int, float]:
    r0 = _residuals(x0, sketch, index, exprs)
    if r0.size == 0 or x0.size == 0:
        return x0, 0, 0.0
    try:
        from scipy.optimize import least_squares
    except ImportError:
        return _newton(x0, sketch, index, exprs)
    result = least_squares(
        lambda x: _residuals(x, sketch, index, exprs),
        x0,
        method='lm' if r0.size >= x0.size else 'trf',
        ftol=1e-12,
        xtol=1e-12,
        gtol=1e-12,
        max_nfev=200,
    )
    residual = float(np.sqrt(np.mean(result.fun ** 2))) if result.fun.size else 0.0
    return np.asarray(result.x, dtype=float), int(result.nfev), residual


def _newton(x0, sketch, index, exprs):
    x = x0.copy()
    residual = float('inf')
    for i in range(40):
        r = _residuals(x, sketch, index, exprs)
        if r.size == 0:
            return x, i, 0.0
        residual = float(np.sqrt(np.mean(r ** 2)))
        if residual < _RES_TOL:
            return x, i + 1, residual
        jac = _jacobian(x, sketch, index, exprs)
        try:
            step, *_ = np.linalg.lstsq(jac, r, rcond=None)
        except np.linalg.LinAlgError:
            return x, i + 1, residual
        x = x - step
    r = _residuals(x, sketch, index, exprs)
    residual = float(np.sqrt(np.mean(r ** 2))) if r.size else 0.0
    return x, 40, residual


def solve_sketch3d(sketch) -> SolveResult:
    """Solve a ``Sketch3D``. Writes solved SI coordinates onto its points."""
    t0 = time.perf_counter()
    points = list(sketch._points.values())
    exprs = _active_constraints(sketch)
    index = _point_index(sketch)
    x0 = _pack(sketch)
    n_free = int(x0.size)
    n_res = 0
    for expr in exprs:
        n_res += {
            'coincident': 3,
            'fixed': 3,
            'distance': 1,
            'length': 1,
            'parallel_to_axis': 2,
        }[_kind(expr)]

    errors: list[str] = []
    warnings: list[str] = []
    if n_free == 0:
        result = SolveResult(
            status=SolveStatus.TRIVIAL,
            converged=True,
            residual=0.0,
            iterations=0,
            solve_time=time.perf_counter() - t0,
            dof_before=0,
            dof_after=0,
            n_constraints=len(exprs),
            n_reduced=0,
            positions={},
            system_status=ConstraintSystemStatus.WELL_CONSTRAINED,
            jacobian_rank=0,
        )
        result._has_unknown_entities = False
        return _flag_arc_locks(apply_fully_defined(result, sketch), sketch)

    x, iterations, residual = _solve_numeric(x0, sketch, index, exprs)
    _unpack_into(sketch, x)
    jac = _jacobian(x, sketch, index, exprs)
    rank = _rank(jac)
    leftover = n_free - rank if rank >= 0 else n_free
    status, system = _status(n_free, n_res, rank, residual)
    converged = residual <= _RES_TOL and system is not ConstraintSystemStatus.OVERCONSTRAINED
    if system is ConstraintSystemStatus.OVERCONSTRAINED and residual > _RES_TOL:
        errors.append(
            'Sketch may be overconstrained — conflicting constraints detected.'
        )
    positions = {
        pt.name: (float(pt.x), float(pt.y), float(pt.z)) for pt in points
    }
    result = SolveResult(
        status=status,
        converged=converged,
        residual=residual,
        iterations=iterations,
        solve_time=time.perf_counter() - t0,
        dof_before=n_free,
        dof_after=max(0, leftover),
        n_constraints=len(exprs),
        n_reduced=0,
        positions=positions,
        warnings=warnings,
        errors=errors,
        system_status=system,
        jacobian_rank=rank,
    )
    # Lines and splines have no solver columns; they inherit WELL when
    # the sketch-wide leftover is 0. ``apply_fully_defined`` is the
    # same read as 2D (free-angle arcs stay not fully defined).
    result._has_unknown_entities = False
    return _flag_arc_locks(apply_fully_defined(result, sketch), sketch)


def _lock_rad(arc, rhs):
    """SI radians of an angle lock, or None when ``rhs`` is not an angle.

    A length Quantity or a string used to raise from ``solve``,
    ``entity_dof``, and ``path_points_si`` (#4651 A3). Andrew's
    option B is warn only: unreadable locks are not comparable.
    """
    try:
        return float(arc._to_si_angle(rhs))
    except (TypeError, ValueError):
        return None


def _angle_gap(kind: str, a: float, b: float) -> float:
    """|a - b|, with start angles compared modulo one turn."""
    gap = a - b
    if kind == 'start_angle':
        gap = (gap + np.pi) % (2.0 * np.pi) - np.pi
    return abs(float(gap))


def arc_lock_problems(sketch) -> list:
    """``(arc, message)`` for each 3D arc whose angle locks disagree (#3671).

    The 3D solver has no rows for arc angles, so a lock that differs
    from the drawn angle, two locks of one kind that differ, or a
    lock that is not an angle, cannot hold. Reported, not enforced:
    nothing moves and nothing raises (Andrew, 2026-11-30, option B).
    """
    found = []
    for arc in getattr(sketch, '_arcs', {}).values():
        drawn = {
            'start_angle': float(getattr(arc, '_start_rad', 0.0)),
            'sweep_angle': float(getattr(arc, '_sweep_rad', 0.0)),
        }
        for kind in ('start_angle', 'sweep_angle'):
            locks = []
            unreadable = False
            for expr in getattr(sketch, '_constraints', ()):
                if expr.kind != kind or getattr(expr, 'is_reference', False):
                    continue
                if expr.lhs is not arc or expr.rhs is None:
                    continue
                rad = _lock_rad(arc, expr.rhs)
                if rad is None:
                    unreadable = True
                    continue
                locks.append(rad)
            if unreadable:
                found.append((arc, ARC_LOCK_UNREADABLE.format(
                    arc=arc.name, kind=_LOCK_LABEL[kind])))
            if not locks:
                continue
            drawn_deg = float(np.degrees(drawn[kind]))
            if any(_angle_gap(kind, v, locks[0]) > _ANGLE_TOL for v in locks):
                values = ', '.join(
                    f'{float(np.degrees(v)):g} deg' for v in locks)
                found.append((arc, ARC_LOCK_CONFLICT.format(
                    arc=arc.name, kind=_LOCK_LABEL[kind], values=values,
                    drawn=drawn_deg)))
            elif _angle_gap(kind, locks[0], drawn[kind]) > _ANGLE_TOL:
                found.append((arc, ARC_LOCK_MISMATCH.format(
                    arc=arc.name, kind=_LOCK_LABEL[kind],
                    lock=float(np.degrees(locks[0])), drawn=drawn_deg)))
    return found


def _flag_arc_locks(result: SolveResult, sketch) -> SolveResult:
    problems = arc_lock_problems(sketch)
    if problems:
        result.warnings.extend(msg for _, msg in problems)
        result.fully_defined = False
    return result


def entity_dof_3d(sketch) -> EntityDofReport:
    """Jacobian-projected per-point DOF. Lines/splines inherit point state."""
    exprs = _active_constraints(sketch)
    index = _point_index(sketch)
    x = _pack(sketch)
    jac = _jacobian(x, sketch, index, exprs)
    rank = _rank(jac)
    n_free = int(x.size)
    n_res = int(jac.shape[0]) if jac.ndim == 2 else 0
    leftover = n_free - rank if rank >= 0 else -1
    _, system = _status(
        n_free, n_res, rank,
        float(np.sqrt(np.mean(_residuals(x, sketch, index, exprs) ** 2)))
        if n_res else 0.0,
    )
    if rank < 0:
        by_id = {
            pt.id: EntityDof(dof=0, state=ConstraintSystemStatus.UNKNOWN)
            for pt in sketch._points.values()
        }
        return EntityDofReport(
            by_id=by_id,
            total_dof=-1,
            status=ConstraintSystemStatus.UNKNOWN,
        )

    # Nullspace of J: columns of Vh with singular value ~ 0.
    by_id = {}
    if jac.size == 0:
        for pt in sketch._points.values():
            by_id[pt.id] = EntityDof(
                dof=3, state=ConstraintSystemStatus.UNDERCONSTRAINED)
    else:
        _, s, vt = np.linalg.svd(jac, full_matrices=True)
        null_mask = np.concatenate([
            s <= _RANK_TOL,
            np.ones(max(0, vt.shape[0] - s.size), dtype=bool),
        ])
        null = vt[null_mask]
        for pt, col0 in zip(sketch._points.values(), range(0, n_free, 3)):
            if null.size == 0:
                dof = 0
            else:
                block = null[:, col0:col0 + 3]
                dof = int(np.linalg.matrix_rank(block, tol=_RANK_TOL))
            if system is ConstraintSystemStatus.OVERCONSTRAINED:
                state = ConstraintSystemStatus.OVERCONSTRAINED
            elif dof > 0:
                state = ConstraintSystemStatus.UNDERCONSTRAINED
            else:
                state = ConstraintSystemStatus.WELL_CONSTRAINED
            by_id[pt.id] = EntityDof(dof=dof, state=state)

    point_state = {
        pt: by_id[pt.id].state for pt in sketch._points.values()
    }

    def _inherit(points):
        states = [point_state[p] for p in points]
        if ConstraintSystemStatus.OVERCONSTRAINED in states:
            return EntityDof(dof=0, state=ConstraintSystemStatus.OVERCONSTRAINED)
        if ConstraintSystemStatus.UNDERCONSTRAINED in states:
            leftover_pts = sum(by_id[p.id].dof for p in points)
            return EntityDof(
                dof=leftover_pts,
                state=ConstraintSystemStatus.UNDERCONSTRAINED,
            )
        return EntityDof(dof=0, state=ConstraintSystemStatus.WELL_CONSTRAINED)

    for line in sketch._lines.values():
        by_id[line.id] = _inherit((line.start, line.end))
    for spline in sketch._splines.values():
        by_id[spline.id] = _inherit(tuple(spline.points))
    for entity in unknown_arc_entities(sketch, leftover_zero=leftover == 0):
        by_id[entity.id] = EntityDof(
            dof=0, state=ConstraintSystemStatus.UNKNOWN)
    for entity, _ in arc_lock_problems(sketch):
        by_id[entity.id] = EntityDof(
            dof=0, state=ConstraintSystemStatus.UNKNOWN)

    return EntityDofReport(
        by_id=by_id,
        total_dof=max(0, leftover),
        status=system,
        complete=True,
        constraints_processed=len(exprs),
    )
