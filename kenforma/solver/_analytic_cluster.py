"""Cluster-decomposed analytic 2D sketch constraint solver (Track B).

Bypasses runtime SymPy symbolic construction and lambdification for the
standard geometric constraint set:

1. Compiles active constraints directly into integer-indexed analytic
   residual/Jacobian specs over ``VariableRegistry``.
2. Partitions free variables and rows into independent connected
   components (clusters) via Union-Find on the bipartite graph so solve
   and rank cost scale with cluster size rather than total sketch size.
3. Solves each cluster with row-equilibrated Levenberg-Marquardt
   (dense NumPy for small clusters, SciPy sparse CSC for large clusters)
   and sums exact per-cluster Jacobian ranks for DOF/overconstraint
   diagnosis.

Any sketch with arcs, curves, conics, splines, or unsupported constraint
kinds returns ``None`` so :class:`ConstraintSolver` falls back cleanly
to the existing SymPy + hierarchical pipeline.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Any

import numpy as np
from scipy.sparse import csc_matrix, diags as sparse_diags
from scipy.sparse.linalg import spsolve

from kenforma.sketch._base import measured_line_ends
from kenforma.sketch._entities import SketchCircle, SketchLine, SketchPoint
from kenforma.solver.config import ConstraintSystemStatus, SolveStatus, SolverConfig
from kenforma.solver.constraints import _unwrap_sketch_geom
from kenforma.solver.hierarchical import diagnose_constraint_status
from kenforma.units import meter

SUPPORTED_ANALYTIC_KINDS = frozenset({
    'coincident', 'horizontal', 'vertical', 'length', 'distance',
    'parallel', 'perpendicular', 'equal', 'fixed_point', 'radius', 'tangent',
})

_OP_DIFF = 0         # x[a] - x[b] = 0
_OP_PIN = 1          # x[a] - c = 0
_OP_DIST2 = 2        # (bx-ax)^2 + (by-ay)^2 - target^2 = 0
_OP_PARALLEL = 3     # (bx-ax)*(dy-cy) - (by-ay)*(dx-cx) = 0
_OP_PERP = 4         # (bx-ax)*(dx-cx) + (by-ay)*(dy-cy) = 0
_OP_EQUAL_LEN2 = 5   # |b-a|^2 - |d-c|^2 = 0
_OP_TANGENT_CL = 6   # ((cx-ax)*dy - (cy-ay)*dx)^2 / (dx^2+dy^2) - r^2 = 0
_OP_TANGENT_CC = 7   # (ax-bx)^2 + (ay-by)^2 - (r1+r2)^2 = 0

_LENGTH_FLOOR_M = 1e-12
_SPARSE_THRESHOLD = 32
_CONFLICT_ERROR = 'Sketch may be overconstrained — conflicting constraints detected.'


@dataclass(frozen=True)
class _RowSpec:
    op: int
    vidx: tuple[int, ...]
    target: float
    degree: int


@dataclass(frozen=True)
class AnalyticClusterResult:
    """Outcome of a cluster-decomposed analytic solve."""

    status: SolveStatus
    converged: bool
    residual: float
    iterations: int
    dof_after: int
    n_clusters: int
    n_rows: int
    jacobian_rank: int
    system_status: ConstraintSystemStatus
    warm_start: bool
    errors: list[str]
    cluster_sizes: tuple[int, ...]


def _to_si_length(sketch: Any, val: Any) -> float | None:
    if val is None:
        return None
    resolve = getattr(val, 'resolve_for', None)
    if callable(resolve) and getattr(val, 'is_part_property', False):
        val = resolve('length')
    try:
        if hasattr(val, 'to'):
            return float(val.to(meter).magnitude)
        return float(sketch._units.wrap_float(float(val)).to(meter).magnitude)
    except (TypeError, ValueError, AttributeError):
        return None


def _pt_idx(nmap: dict[str, int], pt: Any) -> tuple[int, int] | None:
    if not isinstance(pt, SketchPoint):
        return None
    ix, iy = nmap.get(f'{pt.name}_x'), nmap.get(f'{pt.name}_y')
    return None if ix is None or iy is None else (ix, iy)


def _line_idx(nmap: dict[str, int], line: Any) -> tuple[int, int, int, int] | None:
    if not isinstance(line, SketchLine):
        return None
    s, e = measured_line_ends(line)
    p0, p1 = _pt_idx(nmap, s), _pt_idx(nmap, e)
    return None if p0 is None or p1 is None else p0 + p1


def _circ_idx(nmap: dict[str, int], circle: Any) -> tuple[int, int, int] | None:
    if not isinstance(circle, SketchCircle):
        return None
    c, ir = _pt_idx(nmap, circle.center), nmap.get(f'{circle.name}_r')
    return None if c is None or ir is None else (c[0], c[1], ir)


def compile_analytic_rows(
    sketch: Any, var_reg: Any
) -> tuple[list[_RowSpec], dict[str, int]] | None:
    """Compile active sketch constraints to analytic rows, or return None."""
    for attr in ('_arcs', '_parabolas', '_conics', '_curves', '_style_splines'):
        if getattr(sketch, attr, None):
            return None

    constraints = getattr(sketch, 'constraints', ())
    if not constraints:
        return None

    nmap = {v.name: i for i, v in enumerate(var_reg.all_vars)}
    rows: list[_RowSpec] = []

    for expr in constraints:
        if getattr(expr, 'is_reference', False):
            continue
        kind = getattr(expr, 'kind', None)
        if kind not in SUPPORTED_ANALYTIC_KINDS:
            return None
        lhs = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
        rhs = _unwrap_sketch_geom(getattr(expr, 'rhs', None))

        if kind == 'coincident':
            pa, pb = _pt_idx(nmap, lhs), _pt_idx(nmap, rhs)
            if pa is None or pb is None:
                return None
            rows.extend((_RowSpec(_OP_DIFF, (pa[0], pb[0]), 0.0, 1),
                         _RowSpec(_OP_DIFF, (pa[1], pb[1]), 0.0, 1)))
        elif kind in ('horizontal', 'vertical'):
            li = _line_idx(nmap, lhs)
            if li is None:
                return None
            rows.append(_RowSpec(_OP_DIFF, (li[1], li[3]) if kind == 'horizontal' else (li[0], li[2]), 0.0, 1))
        elif kind == 'fixed_point':
            pa = _pt_idx(nmap, lhs)
            if pa is None:
                return None
            rows.extend((_RowSpec(_OP_PIN, (pa[0],), float(lhs.x), 1),
                         _RowSpec(_OP_PIN, (pa[1],), float(lhs.y), 1)))
        elif kind == 'radius':
            ci, target = _circ_idx(nmap, lhs), _to_si_length(sketch, getattr(expr, 'rhs', None))
            if ci is None or target is None:
                return None
            rows.append(_RowSpec(_OP_PIN, (ci[2],), target, 1))
        elif kind == 'length':
            li, target = _line_idx(nmap, lhs), _to_si_length(sketch, getattr(expr, 'rhs', None))
            if li is None or target is None:
                return None
            rows.append(_RowSpec(_OP_DIST2, li, target, 2))
        elif kind == 'distance':
            pa, pb = _pt_idx(nmap, lhs), _pt_idx(nmap, rhs)
            target = _to_si_length(sketch, getattr(expr, 'value', None))
            if pa is None or pb is None or target is None:
                return None
            rows.append(_RowSpec(_OP_DIST2, pa + pb, target, 2))
        elif kind in ('parallel', 'perpendicular'):
            la, lb = _line_idx(nmap, lhs), _line_idx(nmap, rhs)
            if la is None or lb is None:
                return None
            rows.append(_RowSpec(_OP_PARALLEL if kind == 'parallel' else _OP_PERP, la + lb, 0.0, 2))
        elif kind == 'equal':
            if isinstance(lhs, SketchLine) and isinstance(rhs, SketchLine):
                la, lb = _line_idx(nmap, lhs), _line_idx(nmap, rhs)
                if la is None or lb is None:
                    return None
                rows.append(_RowSpec(_OP_EQUAL_LEN2, la + lb, 0.0, 2))
            elif isinstance(lhs, SketchCircle) and isinstance(rhs, SketchCircle):
                ca, cb = _circ_idx(nmap, lhs), _circ_idx(nmap, rhs)
                if ca is None or cb is None:
                    return None
                rows.append(_RowSpec(_OP_DIFF, (ca[2], cb[2]), 0.0, 1))
            else:
                return None
        elif kind == 'tangent':
            if isinstance(lhs, SketchCircle) and isinstance(rhs, SketchLine):
                ci, li = _circ_idx(nmap, lhs), _line_idx(nmap, rhs)
            elif isinstance(lhs, SketchLine) and isinstance(rhs, SketchCircle):
                ci, li = _circ_idx(nmap, rhs), _line_idx(nmap, lhs)
            elif isinstance(lhs, SketchCircle) and isinstance(rhs, SketchCircle):
                ca, cb = _circ_idx(nmap, lhs), _circ_idx(nmap, rhs)
                if ca is None or cb is None:
                    return None
                rows.append(_RowSpec(_OP_TANGENT_CC, ca + cb, 0.0, 2))
                continue
            else:
                return None
            if ci is None or li is None:
                return None
            rows.append(_RowSpec(_OP_TANGENT_CL, ci + li, 0.0, 2))

    return (rows, nmap) if rows else None


def partition_clusters(
    rows: list[_RowSpec],
    free_mask: np.ndarray,
) -> tuple[list[tuple[list[int], list[_RowSpec]]], list[_RowSpec]]:
    """Partition the bipartite variable-constraint graph into independent clusters."""
    parent: dict[int, int] = {}

    def find(u: int) -> int:
        while parent[u] != u:
            parent[u] = parent[parent[u]]
            u = parent[u]
        return u

    const_rows: list[_RowSpec] = []
    row_free: list[tuple[int, _RowSpec]] = []
    for row in rows:
        fvs = [v for v in row.vidx if free_mask[v]]
        if not fvs:
            const_rows.append(row)
            continue
        first = fvs[0]
        parent.setdefault(first, first)
        for v in fvs[1:]:
            parent.setdefault(v, v)
            ru, rv = find(first), find(v)
            if ru != rv:
                parent[rv] = ru
        row_free.append((first, row))

    comp_vars: dict[int, list[int]] = {}
    for v in sorted(parent):
        comp_vars.setdefault(find(v), []).append(v)
    comp_rows: dict[int, list[_RowSpec]] = {root: [] for root in comp_vars}
    for first, row in row_free:
        comp_rows[find(first)].append(row)
    return [(comp_vars[r], comp_rows[r]) for r in sorted(comp_vars)], const_rows


def _row_scale_weights(rows: list[_RowSpec], x: np.ndarray) -> np.ndarray:
    """Per-row equilibration weights bringing every row to metre scale."""
    w = np.ones(len(rows), dtype=float)
    for i, row in enumerate(rows):
        if row.degree == 1:
            continue
        op, v = row.op, row.vidx
        if op == _OP_DIST2:
            cl = max(abs(row.target), math.hypot(x[v[2]] - x[v[0]], x[v[3]] - x[v[1]]), _LENGTH_FLOOR_M)
        elif op in (_OP_PARALLEL, _OP_PERP, _OP_EQUAL_LEN2):
            la = math.hypot(x[v[2]] - x[v[0]], x[v[3]] - x[v[1]])
            lb = math.hypot(x[v[6]] - x[v[4]], x[v[7]] - x[v[5]])
            cl = max(la, lb, _LENGTH_FLOOR_M)
        elif op == _OP_TANGENT_CL:
            cl = max(abs(x[v[2]]), math.hypot(x[v[5]] - x[v[3]], x[v[6]] - x[v[4]]), _LENGTH_FLOOR_M)
        elif op == _OP_TANGENT_CC:
            cl = max(abs(x[v[2]]) + abs(x[v[5]]), _LENGTH_FLOOR_M)
        else:
            cl = 1.0
        w[i] = 1.0 / cl
    return w


def _eval_rows(
    rows: list[_RowSpec],
    x: np.ndarray,
    col_map: dict[int, int] | None,
    n_cols: int,
    *,
    need_jac: bool,
    sparse: bool,
) -> tuple[np.ndarray, Any]:
    """Evaluate exact analytic residuals and (optional) dense or sparse Jacobian."""
    m = len(rows)
    r = np.empty(m, dtype=float)
    j_rows: list[int] = []
    j_cols: list[int] = []
    j_vals: list[float] = []
    jac = None if (not need_jac or sparse) else np.zeros((m, n_cols), dtype=float)

    def _put(row_i: int, pairs: tuple[tuple[int, float], ...]) -> None:
        if not need_jac or col_map is None:
            return
        for gvar, val in pairs:
            if val == 0.0:
                continue
            col = col_map.get(gvar)
            if col is None:
                continue
            if sparse:
                j_rows.append(row_i)
                j_cols.append(col)
                j_vals.append(val)
            else:
                jac[row_i, col] += val

    for i, row in enumerate(rows):
        op, v = row.op, row.vidx
        if op == _OP_DIFF:
            r[i] = x[v[0]] - x[v[1]]
            _put(i, ((v[0], 1.0), (v[1], -1.0)))
        elif op == _OP_PIN:
            r[i] = x[v[0]] - row.target
            _put(i, ((v[0], 1.0),))
        elif op == _OP_DIST2:
            dx, dy = x[v[2]] - x[v[0]], x[v[3]] - x[v[1]]
            r[i] = dx * dx + dy * dy - row.target * row.target
            _put(i, ((v[0], -2.0 * dx), (v[1], -2.0 * dy), (v[2], 2.0 * dx), (v[3], 2.0 * dy)))
        elif op == _OP_PARALLEL:
            dax, day = x[v[2]] - x[v[0]], x[v[3]] - x[v[1]]
            dbx, dby = x[v[6]] - x[v[4]], x[v[7]] - x[v[5]]
            r[i] = dax * dby - day * dbx
            _put(i, (
                (v[0], -dby), (v[1], dbx), (v[2], dby), (v[3], -dbx),
                (v[4], day), (v[5], -dax), (v[6], -day), (v[7], dax),
            ))
        elif op == _OP_PERP:
            dax, day = x[v[2]] - x[v[0]], x[v[3]] - x[v[1]]
            dbx, dby = x[v[6]] - x[v[4]], x[v[7]] - x[v[5]]
            r[i] = dax * dbx + day * dby
            _put(i, (
                (v[0], -dbx), (v[1], -dby), (v[2], dbx), (v[3], dby),
                (v[4], -dax), (v[5], -day), (v[6], dax), (v[7], day),
            ))
        elif op == _OP_EQUAL_LEN2:
            dax, day = x[v[2]] - x[v[0]], x[v[3]] - x[v[1]]
            dbx, dby = x[v[6]] - x[v[4]], x[v[7]] - x[v[5]]
            r[i] = (dax * dax + day * day) - (dbx * dbx + dby * dby)
            _put(i, (
                (v[0], -2.0 * dax), (v[1], -2.0 * day), (v[2], 2.0 * dax), (v[3], 2.0 * day),
                (v[4], 2.0 * dbx), (v[5], 2.0 * dby), (v[6], -2.0 * dbx), (v[7], -2.0 * dby),
            ))
        elif op == _OP_TANGENT_CL:
            cx, cy, rad = x[v[0]], x[v[1]], x[v[2]]
            ax, ay, bx, by = x[v[3]], x[v[4]], x[v[5]], x[v[6]]
            dx, dy = bx - ax, by - ay
            inv_l2 = 1.0 / max(dx * dx + dy * dy, 1e-24)
            cr = (cx - ax) * dy - (cy - ay) * dx
            r[i] = cr * cr * inv_l2 - rad * rad
            dcr = 2.0 * cr * inv_l2
            dl2 = -cr * cr * inv_l2 * inv_l2
            _put(i, (
                (v[0], dcr * dy), (v[1], -dcr * dx), (v[2], -2.0 * rad),
                (v[3], dcr * (cy - by) - 2.0 * dx * dl2),
                (v[4], dcr * (bx - cx) - 2.0 * dy * dl2),
                (v[5], dcr * (ay - cy) + 2.0 * dx * dl2),
                (v[6], dcr * (cx - ax) + 2.0 * dy * dl2),
            ))
        elif op == _OP_TANGENT_CC:
            dx, dy, rs = x[v[0]] - x[v[3]], x[v[1]] - x[v[4]], x[v[2]] + x[v[5]]
            r[i] = dx * dx + dy * dy - rs * rs
            _put(i, (
                (v[0], 2.0 * dx), (v[1], 2.0 * dy), (v[2], -2.0 * rs),
                (v[3], -2.0 * dx), (v[4], -2.0 * dy), (v[5], -2.0 * rs),
            ))

    if need_jac and sparse:
        jac = csc_matrix((j_vals, (j_rows, j_cols)), shape=(m, n_cols))
    return r, jac


def _solve_one_cluster(
    c_vars: list[int], c_rows: list[_RowSpec],
    x_all: np.ndarray, tol: float, max_iter: int,
) -> tuple[bool, int, np.ndarray, int]:
    """Solve one independent cluster via row-equilibrated Levenberg-Marquardt."""
    k, m = len(c_vars), len(c_rows)
    # Fast closed-form path for 1-var single linear difference.
    if k == 1 and m == 1 and c_rows[0].op == _OP_DIFF:
        v0, v1 = c_rows[0].vidx
        x_all[v0 if c_vars[0] == v0 else v1] = x_all[v1 if c_vars[0] == v0 else v0]
        return True, 1, np.zeros(1, dtype=float), 1

    col_map = {gvar: col for col, gvar in enumerate(c_vars)}
    use_sparse = k > _SPARSE_THRESHOLD
    weights = _row_scale_weights(c_rows, x_all)

    r, jac = _eval_rows(c_rows, x_all, col_map, k, need_jac=True, sparse=use_sparse)
    rw = weights * r
    cost = 0.5 * float(np.dot(rw, rw))
    row_tol = min(1e-13, 1e-13 / float(np.max(weights)))
    lam, iters, limit = 1e-9, 0, min(max_iter, 150)
    diag_idx = None if use_sparse else np.arange(k)

    while iters < limit:
        if float(np.max(np.abs(rw))) < row_tol and float(np.sqrt(np.mean(r * r))) < tol:
            break
        iters += 1
        if use_sparse:
            jw = sparse_diags(weights) @ jac
            jtj = (jw.T @ jw).tocsc()
            g = jw.T @ rw
            diag = np.maximum(jtj.diagonal(), 1e-15)
        else:
            jw = weights[:, None] * jac
            jtj = jw.T @ jw
            g = jw.T @ rw
            diag = np.maximum(jtj[diag_idx, diag_idx], 1e-15)
        if float(np.max(np.abs(g))) < 1e-24:
            break

        accepted = False
        x_saved = x_all[c_vars].copy()
        for _ in range(14):
            try:
                if use_sparse:
                    dx = spsolve(jtj + sparse_diags(lam * diag, format='csc'), -g)
                else:
                    a_mat = jtj.copy()
                    a_mat[diag_idx, diag_idx] += lam * diag
                    dx = np.linalg.solve(a_mat, -g)
            except np.linalg.LinAlgError:
                dx = np.linalg.lstsq(jw, -rw, rcond=None)[0]
            if not np.all(np.isfinite(dx)):
                lam *= 10.0
                continue
            x_all[c_vars] = x_saved + dx
            r_try, _ = _eval_rows(c_rows, x_all, None, k, need_jac=False, sparse=False)
            rw_try = weights * r_try
            cost_try = 0.5 * float(np.dot(rw_try, rw_try))
            if cost_try < cost or (cost_try == 0.0 and cost == 0.0):
                r, rw, cost = r_try, rw_try, cost_try
                lam = max(lam * 0.2, 1e-18)
                accepted = True
                break
            x_all[c_vars] = x_saved
            lam = min(lam * 10.0, 1e10)

        if not accepted:
            break
        r, jac = _eval_rows(c_rows, x_all, col_map, k, need_jac=True, sparse=use_sparse)
        rw = weights * r
        cost = 0.5 * float(np.dot(rw, rw))
        if (float(np.max(np.abs(rw))) < row_tol and float(np.sqrt(np.mean(r * r))) < tol) or (
            float(np.linalg.norm(dx)) < 1e-16 and float(np.max(np.abs(rw))) < row_tol
        ):
            break

    converged = float(np.max(np.abs(rw))) < tol and float(np.sqrt(np.mean(r * r))) < tol
    jw_dense = (sparse_diags(weights) @ jac).toarray() if use_sparse else weights[:, None] * jac
    sv = np.linalg.svd(jw_dense, compute_uv=False)
    rank_tol = float(sv[0]) * 1e-11 if sv.size and sv[0] > 0 else 1e-12
    rank = int(np.sum(sv > max(rank_tol, 1e-15)))
    return converged, iters, r, rank


def try_solve_analytic_clusters(
    sketch: Any, var_reg: Any, config: SolverConfig,
    *, use_cache: bool = True, write_cache: bool = True, cache: Any = None,
) -> AnalyticClusterResult | None:
    """Attempt fast cluster-decomposed analytic solve; return None to fall back."""
    compiled = compile_analytic_rows(sketch, var_reg)
    if compiled is None:
        return None
    rows, _ = compiled

    all_vars = var_reg.all_vars
    x_all = np.array([float(v.value) for v in all_vars], dtype=float)
    free_mask = np.array([not v.fixed for v in all_vars], dtype=bool)
    free_idx = np.flatnonzero(free_mask)

    warm_start = False
    if use_cache and cache is not None and free_idx.size:
        x_cached = cache.get(sketch, var_reg)
        if x_cached is not None and len(x_cached) == free_idx.size:
            x_all[free_idx] = x_cached
            warm_start = True

    # Pre-pin unique OP_PIN rows (fixed_point / radius) so fixed datums
    # never drift or couple otherwise independent clusters.
    pinned_targets: dict[int, float] = {}
    remaining_rows: list[_RowSpec] = []
    for row in rows:
        if row.op == _OP_PIN:
            v = row.vidx[0]
            if free_mask[v] and v not in pinned_targets:
                pinned_targets[v] = row.target
                x_all[v] = row.target
                continue
        remaining_rows.append(row)

    eff_free_mask = free_mask.copy()
    for v in pinned_targets:
        eff_free_mask[v] = False

    clusters, const_rows = partition_clusters(remaining_rows, eff_free_mask)
    all_residuals: list[np.ndarray] = []
    all_converged, any_conflict = True, False
    total_iters = 0
    total_rank = len(pinned_targets)

    if const_rows:
        r_const, _ = _eval_rows(const_rows, x_all, None, 0, need_jac=False, sparse=False)
        all_residuals.append(r_const)
        if float(np.max(np.abs(r_const))) >= config.tol:
            all_converged = False
            any_conflict = True

    for c_vars, c_rows in clusters:
        ok, iters, r_c, rank_c = _solve_one_cluster(
            c_vars, c_rows, x_all, config.tol, config.max_iter
        )
        total_iters += iters
        total_rank += rank_c
        all_residuals.append(r_c)
        if not ok:
            all_converged = False
            if len(c_rows) > rank_c:
                any_conflict = True

    combined_r = np.concatenate(all_residuals) if all_residuals else np.zeros(0, dtype=float)
    rms = float(np.sqrt(np.mean(combined_r * combined_r))) if combined_r.size else 0.0
    n_free, n_rows = int(free_idx.size), len(rows)
    dof_after = max(0, n_free - total_rank)
    sys_status = diagnose_constraint_status(n_free, n_rows, rank=total_rank)
    errors: list[str] = []

    if not all_converged:
        if any_conflict:
            sys_status = ConstraintSystemStatus.OVERCONSTRAINED
            status = SolveStatus.OVERCONSTRAINED
            errors.append(_CONFLICT_ERROR)
        else:
            return None
    else:
        status = SolveStatus.CONVERGED

    for i, var in enumerate(all_vars):
        var.value = float(x_all[i])
    if all_converged and write_cache and cache is not None and free_idx.size:
        cache.set(sketch, var_reg, x_all[free_idx])

    return AnalyticClusterResult(
        status=status, converged=all_converged, residual=rms,
        iterations=total_iters, dof_after=dof_after, n_clusters=len(clusters),
        n_rows=n_rows, jacobian_rank=total_rank, system_status=sys_status,
        warm_start=warm_start, errors=errors,
        cluster_sizes=tuple(len(cv) for cv, _ in clusters),
    )
