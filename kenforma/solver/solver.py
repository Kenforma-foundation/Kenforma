"""
kenforma.solver.solver
======================
Main constraint solver orchestrator.

Coordinates the full pipeline:
    1. Build variable registry from sketch entities
    2. Build constraint residuals (ConstraintBuilder)
    3. Hierarchical loop (SolveSpace groups + AIDL post-order layers)
    4. Symbolic reduction (SympyReducer)
    5. Variational energy formulation (VariationalSystem)
    6. Numerical optimization (PCGSolver)
    7. Apply substitution chains to update all variable values
    8. Return SolveResult with solved positions and diagnostics

Usage
-----
    from kenforma.solver import ConstraintSolver, SolverConfig

    solver = ConstraintSolver()
    result = solver.solve(sketch)

    if result.converged:
        for name, (x, y) in result.positions.items():
            print(f"{name}: ({x:.4f}, {y:.4f}) m")
    else:
        print(result.summary())
"""

from __future__ import annotations

import logging
import math
import time
import uuid
import weakref
from collections import Counter
from dataclasses import dataclass, field, replace
from typing import Optional, TYPE_CHECKING

import numpy as np

from kenforma.solver.config import (
    SolverConfig, SolveStatus, SolveResult, ConstraintSystemStatus,
    EntityDof, EntityDofFinding, EntityDofReport,
    apply_fully_defined,
)
from kenforma.solver.variables import VariableRegistry
from kenforma.solver.constraints import (
    ConstraintBuilder,
    _point_mentioned_by_user,
    _unwrap_sketch_geom,
    collinear_involves_zero_length,
    collinear_zero_length_line_ids,
    derived_end_angle_hold_count,
    oriented_arc_sweep,
)
from kenforma.solver.reduction import SympyReducer
from kenforma.solver.variational import VariationalSystem
from kenforma.solver.pcg import PCGSolver
from kenforma.solver.scaling import (
    row_equilibration_weights,
    symbolic_meets_tol,
)
from kenforma.solver.hierarchical import (
    ConstraintItem,
    DiagnosisStopped,
    HierarchicalLoop,
    apply_substitutions,
    ranked_aliased_status,
    _regularized_diagnosis_jacobian,
    diagnose_constraint_status,
    _factor_jacobian,
    _fast_subs,
    pin_eliminated_variables,
    _projected_nullspace_rank,
    _redundant_row_indices,
    _single_thread_blas,
    residual_is_trivial,
)

if TYPE_CHECKING:
    from kenforma.sketch import Sketch


# ── Warm-start cache ──────────────────────────────────────────────────────────

class _SketchSolveCache:
    """
    Module-level warm-start cache for the sketch constraint solver.

    Keyed by (sketch_token, sketch_name, n_free_vars, tuple_of_free_var_names).
    The token is a per-sketch uuid, not id(sketch): CPython may reuse an
    address after GC, and an id() key then hits a dead sketch's vector
    (#3489). A weakref finalizer evicts every entry for that token when
    the sketch is collected.

    The rest of the key changes if the sketch topology changes (new
    points/constraints), which correctly invalidates the cache and
    forces a cold start. Changing a dimension value on the same
    sketch object deliberately keeps the cache so the next solve
    can warm-start.

    Survives repeated runner calls within one process — the common case
    when editing a file and running every 500ms.
    """

    def __init__(self):
        # Single-threaded runner: no lock. GC eviction snapshots the dict.
        self._cache: dict[tuple, np.ndarray] = {}

    def token(self, sketch: 'Sketch') -> uuid.UUID:
        """Stable id for ``sketch`` for the object's lifetime."""
        token = getattr(sketch, '_solve_cache_id', None)
        if token is None:
            token = uuid.uuid4()
            sketch._solve_cache_id = token
            finalizer = weakref.finalize(sketch, self._evict, token)
            finalizer.atexit = False
        return token

    def _evict(self, token: uuid.UUID) -> None:
        for key in list(self._cache):
            if key[0] == token:
                self._cache.pop(key, None)

    def belongs(self, key: tuple, sketch: 'Sketch') -> bool:
        """True when ``key`` is an entry this live ``sketch`` owns."""
        token = getattr(sketch, '_solve_cache_id', None)
        return token is not None and bool(key) and key[0] == token

    def key(self, sketch: 'Sketch', var_reg: 'VariableRegistry') -> tuple:
        free_names = tuple(v.name for v in var_reg.free_vars)
        # Token, not id(sketch): different objects never share a slot,
        # even when CPython reuses a collected address (#3489).
        return (self.token(sketch), sketch.name, len(free_names), free_names)

    def get(self, sketch: 'Sketch', var_reg: 'VariableRegistry'):
        return self._cache.get(self.key(sketch, var_reg))

    def set(self, sketch: 'Sketch', var_reg: 'VariableRegistry',
            x_sol: np.ndarray) -> None:
        self._cache[self.key(sketch, var_reg)] = x_sol.copy()

    def clear(self, sketch: 'Sketch', var_reg: 'VariableRegistry') -> None:
        self._cache.pop(self.key(sketch, var_reg), None)

    def has_sketch(self, sketch: 'Sketch') -> bool:
        """True when ``sketch`` already owns at least one warm-start row."""
        token = getattr(sketch, '_solve_cache_id', None)
        if token is None:
            return False
        return any(bool(k) and k[0] == token for k in self._cache)


_SKETCH_CACHE = _SketchSolveCache()


# ── Cluster memoization, sparse CSC LM & conflict explainer bridges (Wave 1) ─

def _sketch_cluster_descs(sketch: 'Sketch'):
    """Build deterministic ``ClusterConstraintDesc`` tuples + point list for memoization."""
    from kenforma.solver.cluster_memo_cache import ClusterConstraintDesc

    raw_pts = getattr(sketch, '_points', None)
    pts = list(raw_pts.values()) if isinstance(raw_pts, dict) else list(raw_pts or ())
    if not pts:
        return [], ()
    pt_idx = {id(p): i for i, p in enumerate(pts)}
    descs: list[ClusterConstraintDesc] = []
    for expr in getattr(sketch, 'constraints', ()) or ():
        if getattr(expr, 'is_reference', False):
            continue
        kind = str(getattr(expr, 'kind', 'unknown'))
        pids: list[int] = []
        for attr in ('lhs', 'rhs', 'entity', 'entity1', 'entity2', 'a', 'b', 'p1', 'p2'):
            obj = getattr(expr, attr, None)
            if obj is None:
                continue
            unwrapped = _unwrap_sketch_geom(obj)
            if id(unwrapped) in pt_idx:
                pids.append(pt_idx[id(unwrapped)])
            else:
                for end_attr in ('start', 'end', 'center'):
                    end_obj = getattr(unwrapped, end_attr, None)
                    if end_obj is not None:
                        u_end = _unwrap_sketch_geom(end_obj)
                        if id(u_end) in pt_idx:
                            pids.append(pt_idx[id(u_end)])
        # Extract numeric parameter values (converted to SI where pint Quantity)
        params: list[float] = []
        for val_attr in ('rhs', 'value', 'angle', 'distance'):
            raw = getattr(expr, val_attr, None)
            if raw is None:
                continue
            if hasattr(raw, 'to_base_units'):
                try:
                    params.append(round(float(raw.to_base_units().magnitude), 9))
                except (TypeError, ValueError, AttributeError):
                    pass
            elif isinstance(raw, (int, float)) and not isinstance(raw, bool):
                params.append(round(float(raw), 9))
        if pids:
            descs.append(
                ClusterConstraintDesc(
                    kind=kind,
                    point_ids=tuple(sorted(set(pids))),
                    params=tuple(params),
                )
            )
    return pts, tuple(descs)


class _ClusterMemoBridge:
    """Content-addressed cluster memoization bridge backed by ``SketchClusterMemoCache``."""

    def __init__(self, max_entries: int = 4096) -> None:
        self._max_entries = max_entries
        self._cache = None
        self._meta: dict[str, tuple] = {}
        self._hits = 0
        self._misses = 0

    def _ensure_cache(self):
        if self._cache is None:
            from kenforma.solver.cluster_memo_cache import SketchClusterMemoCache
            self._cache = SketchClusterMemoCache(max_entries=self._max_entries)
        return self._cache

    def stats(self) -> dict[str, int]:
        size = self._cache.size if self._cache is not None else 0
        return {'hits': self._hits, 'misses': self._misses, 'entries': size}

    def clear(self) -> None:
        if self._cache is not None:
            self._cache.clear()
        self._meta.clear()
        self._hits = 0
        self._misses = 0

    def _cluster_key(self, sketch: 'Sketch', var_reg: 'VariableRegistry'):
        from kenforma.solver.cluster_memo_cache import partition_sketch_clusters

        if (
            getattr(sketch, '_arcs', None)
            or getattr(sketch, '_circles', None)
            or getattr(sketch, '_parabolas', None)
            or getattr(sketch, '_ellipses', None)
            or getattr(sketch, '_splines', None)
        ):
            return None
        # Never bypass angle/hinge-lock flip semantics (#3280 / F4 / F5)
        for expr in getattr(sketch, 'constraints', ()) or ():
            if str(getattr(expr, 'kind', '')) in ('angle', 'perpendicular', 'parallel', 'tangent', 'symmetric'):
                return None
        pts, descs = _sketch_cluster_descs(sketch)
        if not pts or not descs or len(descs) != len([
            e for e in (getattr(sketch, 'constraints', ()) or ())
            if not getattr(e, 'is_reference', False)
        ]):
            return None
        clusters = partition_sketch_clusters(len(pts), descs)
        if not clusters:
            return None
        # Scope key by per-sketch lifetime token so fresh/copied sketches cold-start (#3489)
        sk_tok = str(_SKETCH_CACHE.token(sketch))
        init_sig = tuple(
            (v.name, round(float(v.value), 9), bool(v.fixed))
            for v in var_reg.all_vars
        )
        chash = '|'.join(c.content_hash for c in clusters)
        return (f'{sk_tok}:{chash}', init_sig, len(clusters))

    def lookup(self, sketch: 'Sketch', var_reg: 'VariableRegistry'):
        key_info = self._cluster_key(sketch, var_reg)
        if key_info is None:
            return None, None, 0
        chash, init_sig, n_clusters = key_info
        cache = self._ensure_cache()
        full_hash = f'{chash}:{hash(init_sig)}'
        cached = cache._store.get(full_hash)
        meta = self._meta.get(full_hash)
        if cached is not None and meta is not None and len(cached) == len(var_reg.all_vars):
            cache._store.move_to_end(full_hash)
            cache.total_hits += 1
            self._hits += 1
            return cached.copy(), meta, n_clusters
        cache.total_misses += 1
        self._misses += 1
        return None, None, n_clusters

    def store(
        self,
        sketch: 'Sketch',
        var_reg: 'VariableRegistry',
        initial_sig_values: dict[str, float],
        *,
        system_status,
        jacobian_rank: int,
        dof_after: int,
        residual: float,
    ) -> None:
        from kenforma.solver.cluster_memo_cache import partition_sketch_clusters

        if (
            getattr(sketch, '_arcs', None)
            or getattr(sketch, '_circles', None)
            or getattr(sketch, '_parabolas', None)
            or getattr(sketch, '_ellipses', None)
            or getattr(sketch, '_splines', None)
        ):
            return
        pts, descs = _sketch_cluster_descs(sketch)
        if not pts or not descs or len(descs) != len([
            e for e in (getattr(sketch, 'constraints', ()) or ())
            if not getattr(e, 'is_reference', False)
        ]):
            return
        clusters = partition_sketch_clusters(len(pts), descs)
        if not clusters:
            return
        sk_tok = str(_SKETCH_CACHE.token(sketch))
        init_sig = tuple(
            (v.name, round(float(initial_sig_values[v.name][0]), 9), bool(initial_sig_values[v.name][1]))
            for v in var_reg.all_vars
        )
        chash = '|'.join(c.content_hash for c in clusters)
        full_hash = f'{sk_tok}:{chash}:{hash(init_sig)}'
        sol_vec = np.array([float(v.value) for v in var_reg.all_vars], dtype=np.float64)
        cache = self._ensure_cache()
        cache._store[full_hash] = sol_vec
        cache._store.move_to_end(full_hash)
        while len(cache._store) > cache._max_entries:
            evicted_key, _ = cache._store.popitem(last=False)
            self._meta.pop(evicted_key, None)
        self._meta[full_hash] = (system_status, int(jacobian_rank), int(dof_after), float(residual))


_CLUSTER_MEMO_BRIDGE = _ClusterMemoBridge(max_entries=4096)


def _try_sparse_lm_sketch(sketch: 'Sketch', var_reg: 'VariableRegistry', config: SolverConfig):
    """Attempt fast sparse CSC LM solve on large point-and-line sketches."""
    from kenforma.solver.sparse_lm_solver import SketchConstraint2D, solve_sparse_sketch_lm

    if getattr(sketch, '_arcs', None) or getattr(sketch, '_circles', None) or getattr(sketch, '_parabolas', None):
        return None
    raw_pts = getattr(sketch, '_points', None)
    pts = list(raw_pts.values()) if isinstance(raw_pts, dict) else list(raw_pts or ())
    if not pts:
        return None
    pt_idx = {id(p): i for i, p in enumerate(pts)}
    origin = getattr(sketch, 'origin', None)
    if origin is not None and id(origin) not in pt_idx:
        pts.append(origin)
        pt_idx[id(origin)] = len(pts) - 1

    sparse_cs: list[SketchConstraint2D] = []
    for expr in getattr(sketch, 'constraints', ()) or ():
        if getattr(expr, 'is_reference', False):
            continue
        kind = str(getattr(expr, 'kind', ''))
        if kind == 'fixed_point':
            p = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
            if id(p) not in pt_idx:
                return None
            idx = pt_idx[id(p)]
            xy = _point_xy(var_reg, p) or (0.0, 0.0)
            sparse_cs.append(SketchConstraint2D('fix_x', idx, value=xy[0]))
            sparse_cs.append(SketchConstraint2D('fix_y', idx, value=xy[1]))
        elif kind == 'coincident':
            a = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
            b = _unwrap_sketch_geom(getattr(expr, 'rhs', None))
            if id(a) not in pt_idx or id(b) not in pt_idx:
                return None
            sparse_cs.append(SketchConstraint2D('coincident', pt_idx[id(a)], pt_idx[id(b)]))
        elif kind == 'horizontal':
            ln = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
            s = _unwrap_sketch_geom(getattr(ln, 'start', None))
            e = _unwrap_sketch_geom(getattr(ln, 'end', None))
            if id(s) not in pt_idx or id(e) not in pt_idx:
                return None
            sparse_cs.append(SketchConstraint2D('horizontal', pt_idx[id(s)], pt_idx[id(e)]))
        elif kind == 'vertical':
            ln = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
            s = _unwrap_sketch_geom(getattr(ln, 'start', None))
            e = _unwrap_sketch_geom(getattr(ln, 'end', None))
            if id(s) not in pt_idx or id(e) not in pt_idx:
                return None
            sparse_cs.append(SketchConstraint2D('vertical', pt_idx[id(s)], pt_idx[id(e)]))
        elif kind == 'length':
            ln = _unwrap_sketch_geom(getattr(expr, 'lhs', None))
            s = _unwrap_sketch_geom(getattr(ln, 'start', None))
            e = _unwrap_sketch_geom(getattr(ln, 'end', None))
            raw = getattr(expr, 'rhs', None)
            if id(s) not in pt_idx or id(e) not in pt_idx or raw is None or not hasattr(raw, 'to'):
                return None
            dist_m = float(raw.to('meter').magnitude)
            sparse_cs.append(SketchConstraint2D('distance', pt_idx[id(s)], pt_idx[id(e)], value=dist_m))
        else:
            return None

    if not sparse_cs:
        return None
    # Pin any fixed point vars (e.g. sketch.origin)
    init_pos = np.zeros((len(pts), 2), dtype=np.float64)
    for i, p in enumerate(pts):
        xy = _point_xy(var_reg, p)
        if xy is not None:
            init_pos[i, 0], init_pos[i, 1] = xy[0], xy[1]
        if p is origin or getattr(p, 'fixed', False):
            sparse_cs.append(SketchConstraint2D('fix_x', i, value=float(init_pos[i, 0])))
            sparse_cs.append(SketchConstraint2D('fix_y', i, value=float(init_pos[i, 1])))

    res = solve_sparse_sketch_lm(init_pos, sparse_cs, tol=min(float(config.tol), 1e-7))
    if not res.converged:
        return None
    for i, p in enumerate(pts):
        name = getattr(p, 'name', None)
        if not name:
            continue
        vx, vy = var_reg.get(f'{name}_x'), var_reg.get(f'{name}_y')
        if vx is not None and not vx.fixed:
            vx.value = float(res.positions[i, 0])
        if vy is not None and not vy.fixed:
            vy.value = float(res.positions[i, 1])
    return res


def _enrich_conflict_diagnostics(labeled, var_reg: 'VariableRegistry'):
    """Run ``diagnose_constraint_conflicts`` on labeled residuals & current var_reg."""
    from kenforma.solver.conflict_explainer import diagnose_constraint_conflicts

    if not labeled:
        return None
    free_vars = list(var_reg.free_vars)
    if not free_vars:
        return None
    n_rows = len(labeled)
    n_cols = len(free_vars)
    x_vec = np.array([float(v.value) for v in free_vars], dtype=np.float64)
    c_ids = [
        str(lbl[0] if isinstance(lbl, tuple) and len(lbl) > 1 else getattr(lbl, 'label', f'c_{i}'))
        for i, lbl in enumerate(labeled)
    ]

    def _eval_vec(xv: np.ndarray) -> np.ndarray:
        saved = [float(v.value) for v in free_vars]
        try:
            for v, val in zip(free_vars, xv):
                v.value = float(val)
            subs = {
                v.sym: float(v.value)
                for v in var_reg.all_vars
                if getattr(v, 'sym', None) is not None
            }
            out = np.zeros(n_rows, dtype=np.float64)
            for idx, lbl in enumerate(labeled):
                expr = lbl[1] if isinstance(lbl, tuple) and len(lbl) > 1 else getattr(lbl, 'expr', lbl)
                try:
                    out[idx] = float(expr.evalf(subs=subs))
                except Exception:
                    out[idx] = 0.0
            return out
        finally:
            for v, val in zip(free_vars, saved):
                v.value = val

    r0 = _eval_vec(x_vec)
    jac = np.zeros((n_rows, n_cols), dtype=np.float64)
    eps = 1e-6
    for j in range(n_cols):
        xp = x_vec.copy()
        xp[j] += eps
        jac[:, j] = (_eval_vec(xp) - r0) / eps
    return diagnose_constraint_conflicts(jac, r0, c_ids)


_PULL_RESIDUAL_FLOOR = 1e-12
#: F1: accept a flip only when its rms is this many times smaller.
_FLIP_ERROR_MARGIN = 10.0
#: F1: unitless |sin(θ − target)| (orientation row / |a||b|).
_FLIP_UNITLESS = 1e-3
#: F6: non-converged stop; authored values restored (Lead 2).
#: KR-B S-b: "without flipping" only when F1 refused a converged flip.
_SIDE_ROW_OVER_TOL = (
    'Side row {label} is over tolerance; sketch left as drawn '
    'because it could not be solved.'
)
_SIDE_ROW_OVER_TOL_FLIP = (
    'Side row {label} is over tolerance; sketch left as drawn '
    'because it could not be solved without flipping.'
)
#: KR-B S-3: restore happened but no side row is over tol at the
#: returned (authored) points.
_F6_GENERIC_AS_DRAWN = 'could not be solved; sketch left as drawn'


def _geom_var_names(geom) -> set[str]:
    """Solver variable names for a point, line, circle, or arc."""
    geom = _unwrap_sketch_geom(geom)
    name = getattr(geom, 'name', None)
    kind = type(geom).__name__
    if kind == 'SketchPoint' and name:
        return {f'{name}_x', f'{name}_y'}
    if kind == 'SketchLine':
        names: set[str] = set()
        names.update(_geom_var_names(getattr(geom, 'start', None)))
        names.update(_geom_var_names(getattr(geom, 'end', None)))
        return names
    if kind == 'SketchCircle' and name:
        names = {f'{name}_r'}
        names.update(_geom_var_names(getattr(geom, 'center', None)))
        return names
    if kind == 'SketchArc':
        names: set[str] = set()
        for end in ('start', 'end', 'center', 'centre'):
            names.update(_geom_var_names(getattr(geom, end, None)))
        return names
    return set()


def _point_xy(var_reg, point) -> tuple[float, float] | None:
    """Current ``(x, y)`` in ``var_reg`` for a named point, or None."""
    names = _geom_var_names(point)
    stem = None
    for name in names:
        if name.endswith('_x'):
            stem = name[:-2]
            break
    if stem is None:
        return None
    vx, vy = var_reg.get(f'{stem}_x'), var_reg.get(f'{stem}_y')
    if vx is None or vy is None:
        return None
    return float(vx.value), float(vy.value)


def _arc_length_si_from_vars(var_reg, arc) -> float | None:
    """Solved ``radius × |sweep|`` in metres, or None if unevaluable."""
    start = _point_xy(var_reg, getattr(arc, 'start', None))
    end = _point_xy(var_reg, getattr(arc, 'end', None))
    centre = _point_xy(var_reg, getattr(arc, 'center', None))
    if start is None or end is None or centre is None:
        return None
    vx, vy = start[0] - centre[0], start[1] - centre[1]
    wx, wy = end[0] - centre[0], end[1] - centre[1]
    radius = math.hypot(vx, vy)
    authored = float(getattr(arc, 'sweep_angle', 0.0) or 0.0)
    sweep = oriented_arc_sweep(
        vx * wy - vy * wx, vx * wx + vy * wy, authored >= 0.0,
    )
    return radius * abs(sweep)


def _segment_length_si(var_reg, entity) -> float | None:
    from kenforma.sketch._base import measured_line_ends
    from kenforma.sketch._entities_geom import SketchArc, SketchLine
    geom = _unwrap_sketch_geom(entity)
    if isinstance(geom, SketchLine):
        start, end = measured_line_ends(geom)
        p0, p1 = _point_xy(var_reg, start), _point_xy(var_reg, end)
        if p0 is None or p1 is None:
            return None
        return math.hypot(p1[0] - p0[0], p1[1] - p0[1])
    if isinstance(geom, SketchArc):
        return _arc_length_si_from_vars(var_reg, geom)
    return None


def _path_dim_si(var_reg, expr) -> float | None:
    """Solved path / arc length in metres, or None if unevaluable."""
    kind = getattr(expr, 'kind', None)
    if kind == 'arc_length':
        return _segment_length_si(var_reg, expr.lhs)
    items = expr.lhs
    if isinstance(items, (list, tuple)):
        seq = items
    else:
        seq = (items,)
    total = 0.0
    for item in seq:
        length = _segment_length_si(var_reg, item)
        if length is None:
            return None
        total += length
    return total


def _length_constraints_meet_tol(sketch, var_reg, tol: float) -> bool:
    """Refuse a length/distance miss on that constraint's own entities.

    Whole-sketch L hides a 1 mm row next to a 1 m datum (KR-A).
    Angle / hinge rows stay on the existing residual gate.
    Reference dimensions do not drive. A filleted or chamfered
    length is sharp-to-sharp (``measured_line_ends``), the same
    pair the residual uses — the visible trim is not the miss.
    """
    from kenforma.sketch._base import measured_line_ends
    from kenforma.solver.scaling import _LENGTH_FLOOR_M, _RELATIVE_ROW_TOL
    for expr in getattr(sketch, 'constraints', ()):
        if getattr(expr, 'is_reference', False):
            continue
        kind = getattr(expr, 'kind', None)
        if kind not in ('length', 'distance', 'path_length', 'arc_length'):
            continue
        target = None
        raw = expr.rhs if kind in (
            'length', 'path_length', 'arc_length',
        ) else getattr(expr, 'value', None)
        if raw is not None and hasattr(raw, 'to'):
            try:
                target = abs(float(raw.to('meter').magnitude))
            except (TypeError, ValueError, AttributeError):
                target = None
        if kind in ('path_length', 'arc_length'):
            actual = _path_dim_si(var_reg, expr)
            if actual is None:
                if target is not None:
                    return False
                continue
            if target is None:
                continue
            L = max(target, actual, _LENGTH_FLOOR_M)
            miss = abs(actual - target)
            if miss >= float(tol) or miss / L >= _RELATIVE_ROW_TOL:
                return False
            continue
        if kind == 'length':
            start, end = measured_line_ends(_unwrap_sketch_geom(expr.lhs))
        else:
            start, end = expr.lhs, expr.rhs
        p0, p1 = _point_xy(var_reg, start), _point_xy(var_reg, end)
        if p0 is None or p1 is None:
            # A driving length/distance whose endpoints are in
            # the registry but missing values is unevaluable —
            # not satisfied (KR-A N1). A non-point pair is not
            # this check.
            if target is not None and (
                _geom_var_names(start) or _geom_var_names(end)
            ):
                return False
            continue
        actual = math.hypot(p1[0] - p0[0], p1[1] - p0[1])
        if target is None:
            continue
        L = max(target, actual, _LENGTH_FLOOR_M)
        r = actual * actual - target * target
        metre = abs(r) / L
        rel = abs(r) / (L * L)
        if metre >= float(tol) or rel >= _RELATIVE_ROW_TOL:
            return False
    return True


def _unsubstituted_residuals(sketch, var_reg, hinge_lock=None) -> list:
    """Constraint residuals with fixed-point symbols still present.

    Tests use this so a held 1 mm row keeps its own L. The live
    gate does not rebuild after pin (hinge detection would
    change); all-held misses are refused by
    ``_length_constraints_meet_tol`` instead.
    """
    if hinge_lock is None:
        hinge_lock = _hinge_lock_for(sketch, 'drawn')
    builder = ConstraintBuilder(
        var_reg, sketch, hinge_lock=hinge_lock,
    )
    rows = []
    for expr in sketch.constraints:
        if (getattr(expr, 'is_reference', False)
                and expr.measured_value() is not None):
            continue
        rows.extend(builder.build(expr))
    return rows


def _residuals_meet_tol_at(
    residuals, var_reg, system, x, substitutions, tol: float,
    sketch=None,
) -> bool:
    """Apply ``x``, then judge pre-reduction rows (#3311)."""
    # Warm-start accept: unscaled RMS first. Scale-aware only
    # when RMS already looks solved — the #3311 false-positive.
    if float(system.rms_residual(x)) >= float(tol):
        return False
    saved = {var.name: float(var.value) for var in var_reg.all_vars}
    try:
        var_reg.update_from_vector(x)
        apply_substitutions(var_reg, substitutions)
        ok = symbolic_meets_tol(residuals, var_reg, tol)
        if ok and sketch is not None:
            ok = _length_constraints_meet_tol(sketch, var_reg, tol)
        return ok
    finally:
        for var in var_reg.all_vars:
            if var.name in saved:
                var.value = saved[var.name]


def _pull_residual_worsened(r_before, r_after, rms_before, rms_after) -> bool:
    """True if the as-drawn pull made rms or any row worse.

    No ``tol`` allowance: a satisfied row at 1e-16 must not rise
    toward the solve tolerance (#3280 QA2 A3).
    """
    floor = _PULL_RESIDUAL_FLOOR
    rms0 = float(rms_before)
    if float(rms_after) > rms0 + floor * max(1.0, abs(rms0)):
        return True
    before = np.abs(np.asarray(r_before, dtype=float))
    after = np.abs(np.asarray(r_after, dtype=float))
    if before.shape != after.shape:
        return True
    return bool(np.any(after > before + floor * np.maximum(1.0, before)))


def _fingerprint_scalar(val) -> object:
    """Stable fingerprint for a quantity, flag, or entity ref."""
    if val is None or isinstance(val, (bool, str, int)):
        return val
    if hasattr(val, 'to_base_units'):
        try:
            qty = val.to_base_units()
            return (round(float(qty.magnitude), 12), str(qty.units))
        except (TypeError, ValueError, AttributeError):
            pass
    entity_id = getattr(val, 'id', None)
    if isinstance(entity_id, str):
        return ('entity', entity_id)
    try:
        return round(float(val), 12)
    except (TypeError, ValueError):
        return repr(val)


def _constraint_value_key(expr) -> object:
    """Fingerprint one constraint's ``expr.value`` (N1/A5)."""
    return _fingerprint_scalar(getattr(expr, 'value', None))


def _constraint_params_key(expr) -> tuple:
    """Fingerprint ``expr.params`` (gap / reference toggle, KR-B N-4)."""
    params = getattr(expr, 'params', None)
    if not params:
        return ()
    return tuple(
        (key, _fingerprint_scalar(params[key])) for key in sorted(params)
    )


def _hinge_fingerprint(sketch) -> tuple:
    """Drawn registry seeds plus constraint identities and values (N1/A5).

    Matches ``ConstraintSolver._build_variable_registry``: point
    coordinates, circle radii, arc end coordinates (radius is
    derived), and curve ``_t`` seeds, plus each constraint's
    ``id()``, ``expr.value``, and ``expr.params`` (gap / reference
    toggle). A radius edit, a curve ``_t`` edit, an in-place value
    edit, or a params edit must miss.
    """
    seeds = []
    for name, point in getattr(sketch, '_points', {}).items():
        seeds.append((f'{name}_x', round(float(point.x), 12)))
        seeds.append((f'{name}_y', round(float(point.y), 12)))
    for name, entity in getattr(sketch, '_circles', {}).items():
        seeds.append((f'{name}_r', round(float(entity.radius), 12)))
    for name, entity in getattr(sketch, '_arcs', {}).items():
        seeds.append((f'{name}_r', round(float(entity.radius), 12)))
        for point in (getattr(entity, 'start', None), getattr(entity, 'end', None)):
            if point is None or not getattr(point, 'name', None):
                continue
            seeds.append((f'{point.name}_x', round(float(point.x), 12)))
            seeds.append((f'{point.name}_y', round(float(point.y), 12)))
    for name, curve in getattr(sketch, '_curves', {}).items():
        _t0, _t1, t_init = _curve_parameter_seed(curve)
        seeds.append((f'{name}_t', round(float(t_init), 12)))
    cons = tuple(
        (id(item), _constraint_value_key(item), _constraint_params_key(item))
        for item in getattr(sketch, '_constraints', ())
    )
    return (tuple(sorted(seeds)), cons)


def _store_hinge_lock(sketch, lock, values=None) -> None:
    """Remember per-angle signs (F5) and the solved point (F4)."""
    try:
        sketch._hinge_lock_used = lock
        sketch._hinge_lock_fp = _hinge_fingerprint(sketch)
        if values is not None:
            sketch._hinge_lock_values = dict(values)
    except (AttributeError, TypeError):
        pass


def _apply_stored_solve_values(sketch, var_reg) -> bool:
    """Copy the last solve onto ``var_reg``. False after an edit (F5).

    All-or-nothing (KR-B N-3): any non-finite stored value falls
    back to the full drawn point set. A partial apply would hand
    ``diagnose()`` a mixed authored/solved point.
    """
    if getattr(sketch, '_hinge_lock_fp', None) != _hinge_fingerprint(sketch):
        return False
    values = getattr(sketch, '_hinge_lock_values', None)
    if not values:
        return False
    pending = []
    for var in var_reg.all_vars:
        if var.name not in values:
            continue
        stored = values[var.name]
        try:
            number = float(stored)
        except (TypeError, ValueError):
            return False
        if not math.isfinite(number):
            return False
        pending.append((var, stored))
    for var, stored in pending:
        var.value = stored
    return bool(pending)


def _hinge_lock_for(sketch, default='drawn'):
    """Chosen signs for this sketch, or ``default`` after an edit (F5)."""
    lock = getattr(sketch, '_hinge_lock_used', default)
    stored = getattr(sketch, '_hinge_lock_fp', None)
    if stored is not None and stored != _hinge_fingerprint(sketch):
        return default
    return default if lock is None else lock


def _store_system_status(sketch, status: ConstraintSystemStatus) -> None:
    """Remember the last rank-based status on the sketch object.

    Overlay chrome reads ``sketch._system_status``. Sketch stays
    unaware of the enum type so the entity module does not import
    the solver. A frozen / slotted stand-in is ignored.
    """
    try:
        sketch._system_status = status
    except (AttributeError, TypeError):
        pass


def diagnose_sketch(sketch) -> ConstraintSystemStatus:
    """Jacobian-rank ``ConstraintSystemStatus`` for a sketch. No numeric solve."""
    return ConstraintSolver().diagnose(sketch)


def entity_dof(sketch, *, should_stop=None) -> EntityDofReport:
    """Public entry point for per-entity sketch DOF.

    Call ``kenforma.solver.entity_dof(sketch)``.
    ``ConstraintSystemStatus.entity_dof`` delegates here. The sketch's
    stored status is left alone.

    When the numeric solve returns finite positions, the residual
    Jacobian is evaluated there. ``provisional`` is true when that
    solve did not converge. A non-finite solve stays at the authored
    positions and is provisional. :func:`diagnose_sketch` does not
    solve. Each entity's free DOF is the rank of the nullspace basis
    restricted to that entity's parameter columns, with an absolute
    tolerance because the basis is orthonormal.

    A line's columns are its endpoints. A circle owns its
    center and ``{name}_r``. An arc owns its centre, start and
    end (radius is derived). An ellipse owns its center only
    (semi-axes and rotation are not solver variables), so a fixed
    center reads as fully defined.     A ``SketchCurve``, a polyline,
    and any other type with no solver columns is ``UNKNOWN`` rather
    than under-defined. A style spline owns its control points
    (2 per pole).

    An arc's start and end are solver columns; radius is derived.
    :func:`_angles_unmodelled` still reports ``UNKNOWN`` at a
    projected nullity of 0 when start or sweep is free (A3 will
    colour that WELL). Both ends mentioned by user constraints
    make those angles determined, so that arc is WELL.
    ``total_dof`` still matches :func:`diagnose_sketch`.
    :attr:`EntityDofReport.fully_defined` is the fully-defined
    read and stays false while any entity is ``UNKNOWN``.

    Singular authored geometry is regularised on this report
    (Hessian factors, plus a converge-gated nudge only when the
    authored Jacobian is singular).
    :func:`diagnose_sketch` expands the Hessian only and does not
    perturb. ``solve`` ranks the unregularised point. Rank can
    therefore differ across those three paths:

    - Two coincident points with ``distance == 0`` have total 2
      (the coincident variety). A vanished squared-form row is
      expanded to its Hessian factors, not dropped as an inactive
      hinge. ``distance == 0`` plus ``coincident`` on the same pair
      is OVER.
    - Those points with ``distance == 3 mm`` are under-defined,
      total 3, when a re-solve from a nudged seed converges.
    - A collinear 3-4-5 triangle (one point fixed, one horizontal,
      three lengths) is fully defined here when that re-solve
      converges. ``diagnose_sketch`` at the flat authored point
      may stay OVER.
    - A zero-length line with one endpoint fixed, ``length == 4 mm``
      and a horizontal is fully defined here when the re-solve
      converges.

    Redundant rows and conflicting rows both paint touched entities
    ``OVERCONSTRAINED``. The split is ``report.findings``: each later
    constraint is ``conflicting`` or ``redundant``. ``solve`` does not
    call this. ``total_dof`` is the Jacobian nullity of this
    regularised reading, which may differ from
    :func:`diagnose_sketch`.

    ``should_stop`` is checked between Jacobian rows and between
    findings constraints. A true result returns a partial report
    (``complete`` false, ``constraints_processed`` set) and does not
    raise. A started solve and a started SVD both finish.
    """
    return ConstraintSolver().entity_dof(sketch, should_stop=should_stop)


def redundant_constraints(sketch, *, should_stop=None) -> tuple[EntityDofFinding, ...]:
    """Public K6 query: the extra constraint(s) that are redundant.

    Call ``kenforma.solver.redundant_constraints(sketch)``. Returns
    the :class:`EntityDofFinding` objects whose 9d ``code`` is
    ``redundant``. That is the later, extra constraint of a
    dependent set — not the well-constrained first row, and not a
    ``conflicting`` finding. A reference dimension adds no residual
    and is never named.

    The dependent residual rows are the indices
    ``_redundant_row_indices`` already computes on the diagnosis
    Jacobian. This function does not reimplement that SVD or the
    9d split: it reads :func:`entity_dof` and keeps the
    ``redundant`` findings. Each call still runs a full
    ``entity_dof`` (solve / nudge plus SVD); QA measured about
    1.5 s at 85 constraints. A UI that already paints DOF from
    that report should filter ``report.findings`` itself rather
    than calling this again. No cache is added here.

    The diagnosis point and regularisation are
    :func:`entity_dof`'s, so on singular geometry this query can
    disagree with :func:`diagnose_sketch`. ``should_stop`` is the
    same clock. A cut-off (``report.complete`` false) raises
    :class:`DiagnosisStopped` with the redundant findings seen so
    far — it does not return ``()`` as if the sketch were clean.
    """
    return ConstraintSolver().redundant_constraints(
        sketch, should_stop=should_stop,
    )


def _fd_residual_jacobian(
    system: VariationalSystem, x: np.ndarray, *,
    eps: float = 1e-7, central: bool = False,
) -> np.ndarray:
    """Finite-difference residual Jacobian (or exact analytic when available)."""
    analytic_fn = getattr(system, 'analytic_residuals_and_jacobian', None)
    if callable(analytic_fn):
        _r, jac = analytic_fn(x)
        if jac.ndim == 2 and jac.shape[1] == x.size and np.isfinite(jac).all():
            return jac
    r0 = system.residual_vector(x)
    jac = np.empty((r0.size, x.size), dtype=float)
    if not central:
        for i in range(x.size):
            xp = np.array(x, copy=True)
            xp[i] += eps
            jac[:, i] = (system.residual_vector(xp) - r0) / eps
        return jac
    two_eps = 2.0 * eps
    for i in range(x.size):
        xp = np.array(x, copy=True)
        xm = np.array(x, copy=True)
        xp[i] += eps
        xm[i] -= eps
        jac[:, i] = (system.residual_vector(xp) - system.residual_vector(xm)) / two_eps
    return jac


def _project_toward_seed(
    system: VariationalSystem,
    x_sol: np.ndarray,
    x_seed: np.ndarray,
    tol: float,
) -> np.ndarray:
    """Walk the residual nullspace toward the authored seed (#3266).

    L-BFGS may wander along a positive-dimensional solution set.
    The free coordinates are parameterized in the right kernel so
    a WELL 90° does not move. A short least-squares pull, repeated
    as the kernel is re-linearized, walks slack to the drawn side
    of any active inequality.
    """
    x = np.asarray(x_sol, dtype=float)
    seed = np.asarray(x_seed, dtype=float)
    if x.size == 0 or x.shape != seed.shape:
        return x
    delta = seed - x
    if float(np.dot(delta, delta)) <= 1e-24:
        return x
    rms0 = system.rms_residual(x)
    try:
        jac = _fd_residual_jacobian(system, x)
        _u, singular, vt = np.linalg.svd(jac, full_matrices=True)
    except (ValueError, np.linalg.LinAlgError):
        return x
    cutoff = 1e-8 * max(float(singular[0]), 1.0) if singular.size else 0.0
    rank = int(np.sum(singular > cutoff)) if singular.size else 0
    if rank >= x.size:
        return x
    null = np.array(vt[rank:].T, dtype=float, copy=True)
    if null.size == 0:
        return x
    from scipy.optimize import least_squares
    pull = 1e-3
    current = x
    for _ in range(4):
        def residual(z, x0=current, basis=null):
            vec = x0 + basis @ z
            return np.concatenate([
                system.residual_vector(vec),
                pull * (vec - seed),
            ])
        try:
            fit = least_squares(
                residual,
                np.zeros(null.shape[1]),
                method='trf',
                xtol=1e-12,
                ftol=1e-12,
                gtol=1e-12,
                max_nfev=80 * (null.shape[1] + 1),
            )
        except (ValueError, np.linalg.LinAlgError):
            break
        trial = current + null @ np.asarray(fit.x, dtype=float)
        rms = system.rms_residual(trial)
        # Stay inside the solve tolerance. A 1e-17 → 1e-16 bump is
        # noise and was aborting the walk on already-converged
        # UNDER solves (#3280 B1).
        if rms > max(rms0, tol):
            break
        current = trial
        try:
            jac = _fd_residual_jacobian(system, current)
            _u, singular, vt = np.linalg.svd(jac, full_matrices=True)
        except (ValueError, np.linalg.LinAlgError):
            break
        cutoff = 1e-8 * max(float(singular[0]), 1.0) if singular.size else 0.0
        rank = int(np.sum(singular > cutoff)) if singular.size else 0
        if rank >= current.size:
            break
        null = np.array(vt[rank:].T, dtype=float, copy=True)
        if null.size == 0:
            break
    return current


_REPOLISH_MOVE_SCALE = 1e-3
_REPOLISH_MOVE_FLOOR = 1e-9
#: Scale GN rows when max|J_i| / min|J_i| exceeds this (m vs m⁴).
_REPOLISH_ROW_SPREAD = 1e4


def _repolish_coord_groups(system, n: int):
    """Point (x, y) pairs from ``free_vars``, or one scalar per coordinate."""
    var_reg = getattr(system, '_var_reg', None)
    free = getattr(var_reg, 'free_vars', None) if var_reg is not None else None
    if not free or len(free) != n:
        return [(i,) for i in range(n)]
    index = {var.name: i for i, var in enumerate(free)}
    used = set()
    groups = []
    for i, var in enumerate(free):
        if i in used:
            continue
        name = var.name
        if name.endswith('_x'):
            j = index.get(f'{name[:-2]}_y')
            if j is not None:
                groups.append((i, j))
                used.add(i)
                used.add(j)
                continue
        elif name.endswith('_y'):
            j = index.get(f'{name[:-2]}_x')
            if j is not None:
                groups.append((j, i))
                used.add(i)
                used.add(j)
                continue
        groups.append((i,))
        used.add(i)
    return groups


def _repolish_sketch_cap(sketch) -> float:
    """1e-3 × own AABB (origin excluded, A9); inclusive fallback; 1e-9 floor."""
    own = _bbox_diagonal_excluding_origin(sketch)
    if own <= 0.0:
        own = _bbox_diagonal(sketch)
    return max(_REPOLISH_MOVE_SCALE * own, _REPOLISH_MOVE_FLOOR)


def _repolish_registry_extent(var_reg) -> float:
    """AABB diagonal of point coords in ``var_reg``, origin excluded."""
    xs: list[float] = []
    ys: list[float] = []
    for var in var_reg.all_vars:
        name = var.name
        if name in ('origin_x', 'origin_y'):
            continue
        if name.endswith('_x'):
            xs.append(float(var.value))
        elif name.endswith('_y'):
            ys.append(float(var.value))
    if not xs:
        return 0.0
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _repolish_move_cap(x_pulled: np.ndarray, groups, system=None) -> float:
    """Fallback cap: held registry points, then free groups (N1)."""
    var_reg = getattr(system, '_var_reg', None) if system is not None else None
    if var_reg is not None:
        diag = _repolish_registry_extent(var_reg)
        if diag > 0.0:
            return max(_REPOLISH_MOVE_SCALE * diag, _REPOLISH_MOVE_FLOOR)
    xs = []
    ys = []
    scalars = []
    for group in groups:
        if len(group) == 2:
            xs.append(float(x_pulled[group[0]]))
            ys.append(float(x_pulled[group[1]]))
        else:
            scalars.append(float(x_pulled[group[0]]))
    if xs:
        diag = math.hypot(max(xs) - min(xs), max(ys) - min(ys))
    elif scalars:
        diag = max(abs(v) for v in scalars)
    else:
        diag = 0.0
    return max(_REPOLISH_MOVE_SCALE * diag, _REPOLISH_MOVE_FLOOR)


def _repolish_scalar_cap(name: str, cap: float) -> float:
    """Metres cap for ``_r``; a unitless cap for ``_t`` (N2)."""
    if name.endswith('_t'):
        return max(_REPOLISH_MOVE_SCALE, _REPOLISH_MOVE_FLOOR)
    return cap


def _incident_line_scale(sketch, point_name: str) -> float:
    """Longest incident sketch-line length at ``point_name``, or 0 (S4).

    Unused in product code; kept only for S4 pins (KR-A N4).
    """
    from kenforma.sketch import SketchLine

    best = 0.0
    for line in getattr(sketch, '_lines', {}).values():
        if not isinstance(line, SketchLine):
            continue
        start = getattr(line.start, 'name', None)
        end = getattr(line.end, 'name', None)
        if point_name not in (start, end):
            continue
        best = max(best, math.hypot(
            float(line.end.x) - float(line.start.x),
            float(line.end.y) - float(line.start.y),
        ))
    return best


def _repolish_group_cap(group, cap: float, free_vars, sketch) -> float:
    """Sketch-extent cap. S4 local-line tightening is not a trip.

    ``free_vars`` and ``sketch`` are unused in product code; kept
    only for S4 pins (KR-A N4).
    """
    return cap


def _repolish_exceeds_cap(
    x_pulled, trial, groups, cap: float,
    free_vars=None, sketch=None,
) -> bool:
    """True if any point (or scalar) moved more than its cap from the pull."""
    for group in groups:
        group_cap = _repolish_group_cap(group, cap, free_vars, sketch)
        if len(group) == 2:
            move = math.hypot(
                float(trial[group[0]] - x_pulled[group[0]]),
                float(trial[group[1]] - x_pulled[group[1]]),
            )
            if move > group_cap:
                return True
            continue
        i = group[0]
        move = abs(float(trial[i] - x_pulled[i]))
        name = ''
        if free_vars is not None and i < len(free_vars):
            name = free_vars[i].name
        if move > _repolish_scalar_cap(name, group_cap):
            return True
    return False


def _repolish_backtrack_to_cap(
    x_pulled, trial, groups, cap: float,
    free_vars=None, sketch=None,
) -> np.ndarray:
    """Scale ``trial − pull`` so every group sits on or under its cap."""
    pulled = np.asarray(x_pulled, dtype=float)
    dest = np.asarray(trial, dtype=float)
    alpha = 1.0
    for group in groups:
        group_cap = _repolish_group_cap(group, cap, free_vars, sketch)
        if len(group) == 2:
            move = math.hypot(
                float(dest[group[0]] - pulled[group[0]]),
                float(dest[group[1]] - pulled[group[1]]),
            )
            limit = group_cap
        else:
            i = group[0]
            move = abs(float(dest[i] - pulled[i]))
            name = ''
            if free_vars is not None and i < len(free_vars):
                name = free_vars[i].name
            limit = _repolish_scalar_cap(name, group_cap)
        if move > 0.0:
            alpha = min(alpha, limit / move)
    if not np.isfinite(alpha) or alpha >= 1.0:
        return dest
    return pulled + alpha * (dest - pulled)


def _repolish_clamp_bounds(trial, bounds) -> np.ndarray:
    """Clamp ``trial`` to ``var_reg.bounds()`` (S2). Copy only if needed."""
    if not bounds:
        return trial
    out = None
    for i, pair in enumerate(bounds):
        if pair is None or i >= trial.size:
            continue
        lo, hi = pair
        val = float(trial[i])
        if lo is not None and val < lo:
            if out is None:
                out = np.array(trial, dtype=float, copy=True)
            out[i] = lo
        elif hi is not None and val > hi:
            if out is None:
                out = np.array(trial, dtype=float, copy=True)
            out[i] = hi
    return trial if out is None else out


def _repolish_try_step(
    system, current, dx, bounds, residual, best_max,
) -> tuple[np.ndarray | None, np.ndarray | None, float]:
    """One GN trial. None if unscaled max or any row worsens (A3)."""
    trial = _repolish_clamp_bounds(current - dx, bounds)
    try:
        trial_residual = system.residual_vector(trial)
    except (ValueError, np.linalg.LinAlgError):
        return None, None, 0.0
    trial_max = (
        float(np.max(np.abs(trial_residual))) if trial_residual.size else 0.0
    )
    if not np.isfinite(trial_max) or trial_max >= best_max:
        return None, None, 0.0
    rms0 = float(np.sqrt(np.mean(np.square(residual)))) if residual.size else 0.0
    rms1 = (
        float(np.sqrt(np.mean(np.square(trial_residual))))
        if trial_residual.size else 0.0
    )
    if _pull_residual_worsened(residual, trial_residual, rms0, rms1):
        return None, None, 0.0
    return trial, trial_residual, trial_max


def _repolish_residuals(
    system: VariationalSystem, x: np.ndarray, *,
    cap: float | None = None,
    bounds=None,
    sketch=None,
) -> np.ndarray:
    """Residual-only minimum-norm Gauss-Newton after an as-drawn pull.

    The pull minimises ``|r|² + (1e-3·|x−seed|)²``. Re-projecting
    onto ``r = 0`` restores constraint accuracy so closeness to the
    drawing cannot trade away a satisfied residual (#3280 B1).

    TRF at 1e-12 left rows above the 1e-12 A3 floor; a longer TRF
    then walked the nullspace (#3295). Each step is the
    minimum-norm ``lstsq`` correction, so free directions stay put.
    FD uses ``eps=1e-8`` (the helper default stays ``1e-7``).
    ``rcond=1e-8`` keeps a real ``atan2`` / ``equal_angle``
    direction at 15–30 mm (KR-A S1); FD noise at this eps is
    about 3e-9 relative. Each residual row is scaled by
    1 / L^{k-1} (Jacobian row size) before ``lstsq`` so a
    0.5 mm ``equal_angle`` in a 100 mm sketch is not cut by
    that rcond (#3310). Same-unit rows (spread ≤ 1e4) stay
    unscaled. A3 still judges the unscaled max. A scaled
    step that raises any unscaled row falls back to the
    unscaled ``lstsq``; if that also worsens, the pull is
    kept (#3280 A3 / sweep 149).
    A step that would move a point farther than ``cap``
    (1e-3 × the sketch's own AABB diagonal, origin excluded,
    floor 1e-9 m) is scaled back toward the pull onto the
    cap (#3438 R6). If that clipped trial still improves the
    unscaled residual vs the current iterate, it is accepted
    and the loop continues; otherwise the last accepted
    polish is returned (#3438 R5). If none was accepted that
    is the unpolished pull (#3298 S1 / S3, #3292 A9). No
    unbounded clip of an under-cap step. A bound violation
    is clamped after the step (S2) and the A3 gate still
    judges the result. When both the scaled and unscaled
    trials improve, the unscaled min-norm is kept if its
    weighted residual is no worse (#3438 R7: CUDA jax
    sweep 149 scaled overshoot; #3310 still takes scaled
    when the small-feature row stays worse).
    """
    vec = np.asarray(x, dtype=float)
    if vec.size == 0:
        return vec
    current = np.array(vec, dtype=float, copy=True)
    groups = _repolish_coord_groups(system, current.size)
    var_reg = getattr(system, '_var_reg', None)
    free_vars = getattr(var_reg, 'free_vars', None) if var_reg is not None else None
    if cap is None:
        cap = _repolish_move_cap(vec, groups, system)
    if bounds is None and var_reg is not None:
        bounds = var_reg.bounds()
    central = float(cap) < 1e-6  # S5: central J when cap is sub-mm
    try:
        residual = system.residual_vector(current)
    except (ValueError, np.linalg.LinAlgError):
        return vec
    best = current
    best_max = float(np.max(np.abs(residual))) if residual.size else 0.0
    a3_floor = _PULL_RESIDUAL_FLOOR * max(1.0, best_max)
    if best_max <= a3_floor:
        return best
    for _ in range(10):
        try:
            jac = _fd_residual_jacobian(system, current, eps=1e-8, central=central)
            # rcond=1e-8 keeps a real atan2 / equal_angle
            # direction (KR-A S1). FD noise at eps=1e-8 is
            # about 3e-9 relative. When Jacobian row sizes
            # span more than 1e4 (m vs m⁴), scale by 1/L^{k-1}
            # so that cut keeps the small-feature mode (#3310).
            # Same-unit redundant length rows stay unscaled so
            # A3 and the true-null walk pins do not move.
            row_max = np.max(np.abs(jac), axis=1) if jac.size else np.array([])
            positive = row_max[row_max > 1e-16]
            spread = (
                float(positive.max() / positive.min())
                if positive.size else 1.0
            )
            scaled = spread > _REPOLISH_ROW_SPREAD
            weights = None
            if scaled:
                weights = row_equilibration_weights(jac, residual)
                dx = np.linalg.lstsq(
                    jac * weights[:, None], residual * weights, rcond=1e-8,
                )[0]
            else:
                dx = np.linalg.lstsq(jac, residual, rcond=1e-8)[0]
        except (ValueError, np.linalg.LinAlgError):
            break
        if not np.all(np.isfinite(dx)):
            break
        trial, trial_residual, trial_max = _repolish_try_step(
            system, current, dx, bounds, residual, best_max,
        )
        # Scaled lstsq can cut a small-feature mode (#3310) and
        # still raise an unscaled near-zero row (A3 / sweep 149
        # on JAX). Fall back to the unscaled step; keep the
        # incoming pull if that also worsens.
        if trial is None and scaled:
            try:
                dx = np.linalg.lstsq(jac, residual, rcond=1e-8)[0]
            except (ValueError, np.linalg.LinAlgError):
                break
            if not np.all(np.isfinite(dx)):
                break
            trial, trial_residual, trial_max = _repolish_try_step(
                system, current, dx, bounds, residual, best_max,
            )
        elif (
            trial is not None and scaled and weights is not None
        ):
            # CUDA jax L-BFGS can trip row spread on sweep 149
            # so scaled GN walks extra kernel vs the unscaled
            # min-norm the 1.5× pin measures. Keep unscaled
            # when it also improves and the weighted residual
            # is no worse; #3310 keeps scaled because the
            # small-feature weighted row stays larger.
            try:
                dx_u = np.linalg.lstsq(jac, residual, rcond=1e-8)[0]
            except (ValueError, np.linalg.LinAlgError):
                dx_u = None
            if dx_u is not None and np.all(np.isfinite(dx_u)):
                alt, alt_residual, alt_max = _repolish_try_step(
                    system, current, dx_u, bounds, residual, best_max,
                )
                if alt is not None and alt_residual is not None:
                    w_max_s = float(np.max(np.abs(
                        weights * trial_residual,
                    ))) if trial_residual.size else 0.0
                    w_max_u = float(np.max(np.abs(
                        weights * alt_residual,
                    ))) if alt_residual.size else 0.0
                    # Same mixed-unit residual → min-norm. Both
                    # already at 1e-8 → scaled is extra kernel
                    # (CUDA jax sweep 149), not a #3310 miss.
                    already_polished = (
                        alt_max <= 1e-8 and trial_max <= 1e-8
                    )
                    if w_max_u <= w_max_s or already_polished:
                        trial, trial_residual, trial_max = (
                            alt, alt_residual, alt_max,
                        )
        if trial is None:
            break
        if _repolish_exceeds_cap(
            vec, trial, groups, cap, free_vars=free_vars, sketch=sketch,
        ):
            clipped = _repolish_backtrack_to_cap(
                vec, trial, groups, cap,
                free_vars=free_vars, sketch=sketch,
            )
            clipped = _repolish_clamp_bounds(clipped, bounds)
            retrial, retrial_residual, retrial_max = _repolish_try_step(
                system, current, current - clipped, bounds, residual, best_max,
            )
            if retrial is None:
                return best
            trial, trial_residual, trial_max = (
                retrial, retrial_residual, retrial_max,
            )
        current = trial
        residual = trial_residual
        best = current
        best_max = trial_max
        a3_floor = _PULL_RESIDUAL_FLOOR * max(1.0, best_max)
        if best_max <= a3_floor:
            break
    return best


def _line_lengths_m(sketch, var_reg, values: dict) -> list[float]:
    """Current sketch-line lengths from a name→value map."""
    from kenforma.sketch import SketchLine

    lengths = []
    for line in getattr(sketch, '_lines', {}).values():
        if not isinstance(line, SketchLine):
            continue
        start, end = line.start, line.end

        def coord(point, axis):
            name = f'{point.name}_{axis}'
            if name in values:
                return float(values[name])
            var = var_reg.get(name)
            if var is not None:
                return float(var.value)
            return float(point.x if axis == 'x' else point.y)

        lengths.append(math.hypot(
            coord(start, 'x') - coord(end, 'x'),
            coord(start, 'y') - coord(end, 'y'),
        ))
    return lengths


def _residual_jacobian_has_nullspace(
    system: VariationalSystem,
    x: np.ndarray,
    rel: float = 1e-8,
) -> bool:
    """True when the residual Jacobian at ``x`` has a right kernel.

    Symbolic reduction can report WELL while an inactive hinge
    leaves a free direction; the as-drawn pull must still run
    (#3266 slack).
    """
    x = np.asarray(x, dtype=float)
    if x.size == 0:
        return False
    try:
        jac = _fd_residual_jacobian(system, x)
        singular = np.linalg.svd(jac, compute_uv=False)
    except (ValueError, np.linalg.LinAlgError):
        return False
    if singular.size == 0:
        return True
    # 1e-8·σ_max treats a WELL pattern's 1e-10 mode as free and the
    # pull then drifts microns (#3280 B1 / variable_scaling).
    # A true inactive-inequality kernel is a hard zero.
    return float(singular[-1]) <= 1e-12


@dataclass
class _Polish:
    """One reduction + numeric pass. Hierarchical metadata is applied later."""
    reduction:           object
    residual:            float
    iterations:          int
    history:             list[float] = field(default_factory=list)
    warm_start:          bool        = False
    dof_after:           int         = 0
    extra_warnings:      list[str]   = field(default_factory=list)
    extra_errors:        list[str]   = field(default_factory=list)
    done:                bool        = False   # symbolic or empty-x0, no more work
    status:              SolveStatus = SolveStatus.CONVERGED
    converged:           bool        = True


def _curve_parameter_seed(curve) -> tuple[float, float, float]:
    """``(lo, hi, start)`` for a SketchCurve's free parameter ``t``.

    Parametric curves use their ``t`` range. Explicit curves use the
    domain in ``x``, so ``t`` *is* the abscissa. Implicit and point
    curves still get a ``[0, 1]`` slot so the registry always emits
    ``{name}_t``; only parametric / explicit residuals consume it.
    """
    if curve.form == 'parametric' and curve._t_range is not None:
        t0, t1 = (float(v) for v in curve._t_range)
        return t0, t1, 0.5 * (t0 + t1)
    if curve.form == 'explicit' and curve._x_range is not None:
        raw = []
        for v in curve._x_range:
            raw.append(float(v.magnitude) if hasattr(v, 'magnitude') else float(v))
        x0, x1 = raw
        return x0, x1, 0.5 * (x0 + x1)
    return 0.0, 1.0, 0.5


class ConstraintSolver:
    """
    Main constraint solver for Kenforma parametric sketches.

    Orchestrates the full symbolic + numeric pipeline. Produces a
    SolveResult with solved point positions and convergence diagnostics.

    Parameters
    ----------
    config : SolverConfig, optional
        Solver settings. Defaults to SolverConfig() if not provided.
    """

    def __init__(self, config: Optional[SolverConfig] = None):
        self._config = config or SolverConfig()
        self._last_cluster_memo_stats: dict[str, int] = {'hits': 0, 'misses': 0, 'n_clusters': 0}
        self._last_conflict_diagnostics = None
        self._last_used_sparse_lm: bool = False

    @staticmethod
    def cluster_memo_stats() -> dict[str, int]:
        """Return cumulative hit/miss/entry telemetry for the cluster memo cache."""
        return _CLUSTER_MEMO_BRIDGE.stats()

    @staticmethod
    def clear_cluster_memo_cache() -> None:
        """Clear the content-addressed sketch cluster memoization cache."""
        _CLUSTER_MEMO_BRIDGE.clear()

    def solve_sparse_2d(self, initial_positions: np.ndarray, constraints, **kwargs):
        """Solve a 2D point-constraint system directly with the sparse CSC LM solver."""
        from kenforma.solver.sparse_lm_solver import solve_sparse_sketch_lm

        self._last_used_sparse_lm = True
        return solve_sparse_sketch_lm(initial_positions, constraints, **kwargs)

    def explain_conflicts(self, sketch: 'Sketch'):
        """Run SVD conflict-explainer diagnostics on a sketch's constraints."""
        var_reg = self._build_variable_registry(sketch)
        _res, _warn, _items, labeled = self._constraint_residuals(
            var_reg, sketch, hinge_lock='drawn',
        )
        report = _enrich_conflict_diagnostics(labeled, var_reg)
        self._last_conflict_diagnostics = report
        try:
            sketch._last_conflict_diagnostics = report
        except (AttributeError, TypeError):
            pass
        return report

    def solve(self, sketch: 'Sketch') -> SolveResult:
        """Solve all constraints in a sketch. See :meth:`_solve_to_registry`."""
        result, _registry = self._solve_to_registry(sketch)
        return result

    def _solve_to_registry(
        self,
        sketch: 'Sketch',
        *,
        publish: bool = True,
        use_cache: bool = True,
        write_cache: bool = True,
        use_disk_cache: Optional[bool] = None,
    ):
        """
        Solve all constraints in a sketch.

        Parameters
        ----------
        sketch : Sketch
            Sketch containing entities and constraints.

        Returns
        -------
        result, registry
            The :class:`SolveResult`, and the registry whose values
            are the solved ones. ``publish`` writes
            ``sketch._system_status``. Diagnosis passes
            ``publish=False`` so a DOF report does not change what
            ``solve`` stores, and ``write_cache=False`` so it does
            not warm the next ``solve``.
        """
        t_start    = time.perf_counter()
        dof_before = sketch.degrees_of_freedom()
        # Token even when polish skips get/set (fully reduced / no free
        # vars), so a later belongs() check is not vacuously true.
        _SKETCH_CACHE.token(sketch)

        # ── 1. Build variable registry ────────────────────────────────────────
        var_reg = self._build_variable_registry(sketch)
        initial_var_snapshot = {v.name: (float(v.value), bool(v.fixed)) for v in var_reg.all_vars}
        self._last_used_sparse_lm = False
        self._last_conflict_diagnostics = None

        # ── 2. Trivial — no user constraints and no implicit arc rows ─────────
        if (not sketch.constraints
                and not getattr(sketch, '_arcs', None)
                and not getattr(sketch, '_parabolas', None)):
            # KR-A N1: a later empty solve must not keep stale values.
            try:
                sketch._hinge_lock_values = {}
                sketch._hinge_lock_used = 'drawn'
                sketch._hinge_lock_fp = _hinge_fingerprint(sketch)
            except (AttributeError, TypeError):
                pass
            n_free = len(var_reg.free_vars)
            return self._emit_solve(sketch, SolveResult(
                status         = SolveStatus.TRIVIAL,
                converged      = True,
                residual       = 0.0,
                iterations     = 0,
                solve_time     = time.perf_counter() - t_start,
                dof_before     = dof_before,
                dof_after      = dof_before,
                n_constraints  = 0,
                n_reduced      = 0,
                positions      = self._extract_positions(var_reg, sketch),
                system_status  = diagnose_constraint_status(n_free, 0, rank=0),
                jacobian_rank  = 0,
            ), var_reg, publish)

        # ── 2a. Content-addressed cluster memoization cache (Wave 1) ─────────
        # Keyed by per-sketch lifetime token (_SKETCH_CACHE.token) so fresh/copied
        # sketches always cold-start (#3489) while repeat solves of the same live
        # sketch hit the cluster memo cache in O(1).
        if use_cache:
            memo_vec, memo_meta, n_memo_clusters = _CLUSTER_MEMO_BRIDGE.lookup(sketch, var_reg)
            if memo_vec is not None and memo_meta is not None:
                m_sys_status, m_rank, m_dof_after, m_res = memo_meta
                saved_memo = {v.name: float(v.value) for v in var_reg.all_vars}
                for v, val in zip(var_reg.all_vars, memo_vec):
                    v.value = float(val)
                if _length_constraints_meet_tol(sketch, var_reg, self._config.tol):
                    self._last_cluster_memo_stats = {
                        'hits': _CLUSTER_MEMO_BRIDGE.stats()['hits'],
                        'misses': _CLUSTER_MEMO_BRIDGE.stats()['misses'],
                        'n_clusters': n_memo_clusters,
                    }
                    _store_hinge_lock(
                        sketch,
                        _hinge_lock_for(sketch),
                        {v.name: v.value for v in var_reg.all_vars},
                    )
                    return self._emit_solve(sketch, SolveResult(
                        status        = SolveStatus.CONVERGED,
                        converged     = True,
                        residual      = m_res,
                        iterations    = 0,
                        solve_time    = time.perf_counter() - t_start,
                        dof_before    = dof_before,
                        dof_after     = m_dof_after,
                        n_constraints = len(sketch.constraints),
                        n_reduced     = 0,
                        positions     = self._extract_positions(var_reg, sketch),
                        warm_start    = True,
                        system_status = m_sys_status,
                        jacobian_rank = m_rank,
                        hierarchical  = bool(self._config.hierarchical),
                        n_groups      = n_memo_clusters,
                    ), var_reg, publish)
                for v in var_reg.all_vars:
                    v.value = saved_memo[v.name]

        # ── 2a-disk. Content-addressed solved-sketch disk cache ──────────────
        # Active inside KenformaRunner.run() (via sketch_disk_cache_scope) or
        # when explicitly enabled via use_disk_cache=True. Skipped when this
        # live sketch already owns a warm-start entry so repeat solves of the
        # same object preserve warm_start=True semantics.
        from kenforma.solver._sketch_solve_cache import (
            lookup_sketch_solve,
            sketch_disk_cache_active,
            sketch_solve_cache_key,
            store_sketch_solve,
        )
        disk_active = (
            sketch_disk_cache_active()
            if use_disk_cache is None else bool(use_disk_cache)
        )
        disk_cache_key = None
        if disk_active and (use_cache or write_cache):
            disk_cache_key = sketch_solve_cache_key(
                sketch, var_reg, self._config,
            )
        if (disk_active and use_cache and disk_cache_key is not None
                and not _SKETCH_CACHE.has_sketch(sketch)):
            var_names = [v.name for v in var_reg.all_vars]
            cached = lookup_sketch_solve(disk_cache_key, var_names)
            if cached is not None:
                saved_disk = {v.name: float(v.value) for v in var_reg.all_vars}
                try:
                    c_sys_status = ConstraintSystemStatus(
                        cached['system_status'],
                    )
                except (KeyError, ValueError):
                    c_sys_status = None
                if c_sys_status is not None:
                    for v, val in zip(var_reg.all_vars, cached['values']):
                        v.value = float(val)
                    if _length_constraints_meet_tol(
                        sketch, var_reg, self._config.tol,
                    ):
                        if write_cache:
                            free_vec = np.asarray(
                                [float(v.value) for v in var_reg.free_vars],
                                dtype=np.float64,
                            )
                            _SKETCH_CACHE.set(sketch, var_reg, free_vec)
                            _CLUSTER_MEMO_BRIDGE.store(
                                sketch,
                                var_reg,
                                initial_var_snapshot,
                                system_status=c_sys_status,
                                jacobian_rank=int(cached['jacobian_rank']),
                                dof_after=int(cached['dof_after']),
                                residual=float(cached['residual']),
                            )
                        _store_hinge_lock(
                            sketch,
                            str(cached.get('hinge_lock', 'drawn')),
                            {v.name: v.value for v in var_reg.all_vars},
                        )
                        return self._emit_solve(sketch, SolveResult(
                            status        = SolveStatus.CONVERGED,
                            converged     = True,
                            residual      = float(cached['residual']),
                            iterations    = 0,
                            solve_time    = time.perf_counter() - t_start,
                            dof_before    = dof_before,
                            dof_after     = int(cached['dof_after']),
                            n_constraints = len(sketch.constraints),
                            n_reduced     = 0,
                            positions     = self._extract_positions(
                                var_reg, sketch,
                            ),
                            warnings      = list(cached.get('warnings', ())),
                            warm_start    = False,
                            system_status = c_sys_status,
                            jacobian_rank = int(cached['jacobian_rank']),
                            hierarchical  = bool(self._config.hierarchical),
                            n_groups      = int(cached.get('n_groups', 0)),
                            layers_solved = tuple(cached.get('layers_solved', ())),
                        ), var_reg, publish)
                for v in var_reg.all_vars:
                    v.value = saved_disk[v.name]

        # ── 2b. Fast cluster-decomposed analytic path (Track B) ──────────────
        # Engage automatically on large sketches (>= 24 constraints) or when
        # explicitly enabled via ``SolverConfig(analytic_clusters=True)``,
        # preserving HierarchicalLoop contracts on small sketches.
        use_analytic = self._config.analytic_clusters
        if use_analytic is None:
            use_analytic = (
                bool(self._config.hierarchical)
                and len(sketch.constraints) >= 24
            )
        if use_analytic:
            from kenforma.solver._analytic_cluster import (
                try_solve_analytic_clusters,
            )
            saved_analytic = {v.name: v.value for v in var_reg.all_vars}
            analytic = try_solve_analytic_clusters(
                sketch,
                var_reg,
                self._config,
                use_cache=use_cache,
                write_cache=write_cache,
                cache=_SKETCH_CACHE,
            )
            if analytic is not None:
                length_ok = (
                    _length_constraints_meet_tol(
                        sketch, var_reg, self._config.tol
                    )
                    if analytic.converged else False
                )
                if analytic.converged and length_ok:
                    if (write_cache and disk_cache_key is not None
                            and analytic.status == SolveStatus.CONVERGED
                            and analytic.system_status != ConstraintSystemStatus.OVERCONSTRAINED
                            and not analytic.errors):
                        store_sketch_solve(
                            disk_cache_key,
                            [v.name for v in var_reg.all_vars],
                            [float(v.value) for v in var_reg.all_vars],
                            system_status_value=analytic.system_status.value,
                            jacobian_rank=int(analytic.jacobian_rank),
                            dof_after=int(analytic.dof_after),
                            residual=float(analytic.residual),
                            hinge_lock='drawn',
                            n_groups=int(analytic.n_clusters),
                        )
                    _store_hinge_lock(
                        sketch,
                        'drawn',
                        {v.name: v.value for v in var_reg.all_vars},
                    )
                    return self._emit_solve(sketch, SolveResult(
                        status        = analytic.status,
                        converged     = analytic.converged,
                        residual      = analytic.residual,
                        iterations    = analytic.iterations,
                        solve_time    = time.perf_counter() - t_start,
                        dof_before    = dof_before,
                        dof_after     = analytic.dof_after,
                        n_constraints = len(sketch.constraints),
                        n_reduced     = 0,
                        positions     = self._extract_positions(var_reg, sketch),
                        errors        = analytic.errors,
                        warm_start    = analytic.warm_start,
                        system_status = analytic.system_status,
                        jacobian_rank = analytic.jacobian_rank,
                        hierarchical  = True,
                        n_groups      = analytic.n_clusters,
                    ), var_reg, publish)
                for var in var_reg.all_vars:
                    if var.name in saved_analytic:
                        var.value = saved_analytic[var.name]

        # ── 3. Build residuals ────────────────────────────────────────────────
        # Drawn-root hinge first (#3280). Flip only the angles whose
        # drawn-side hinge row is still active after a failed polish.
        residuals, warnings, items, labeled = self._constraint_residuals(
            var_reg, sketch, hinge_lock='drawn',
        )
        prev_lock = getattr(sketch, '_hinge_lock_used', 'drawn')
        if isinstance(prev_lock, (set, frozenset)):
            # F5: a prior flip must not warm-start the next call.
            _SKETCH_CACHE.clear(sketch, var_reg)
        _store_hinge_lock(sketch, 'drawn')
        # KR-A N1: refresh must not keep stale solved values. A
        # trivial return or a raise after this point would otherwise
        # let diagnose() apply the previous solve.
        try:
            sketch._hinge_lock_values = {}
        except (AttributeError, TypeError):
            pass
        errors    = []

        if not residuals:
            n_free = len(var_reg.free_vars)
            return self._emit_solve(sketch, SolveResult(
                status         = SolveStatus.TRIVIAL,
                converged      = True,
                residual       = 0.0,
                iterations     = 0,
                solve_time     = time.perf_counter() - t_start,
                dof_before     = dof_before,
                dof_after      = dof_before,
                n_constraints  = len(sketch.constraints),
                n_reduced      = 0,
                positions      = self._extract_positions(var_reg, sketch),
                warnings       = warnings,
                hierarchical   = bool(self._config.hierarchical and items),
                n_groups       = 0,
                system_status  = diagnose_constraint_status(n_free, 0, rank=0),
                jacobian_rank  = 0,
            ), var_reg, publish)

        # ── 3b. Hierarchical loop (AIDL Appendix B / SolveSpace groups) ───────
        # Groups + post-order layers + iterative deepening mutate var_reg
        # toward a solution. Pins taken here are released before the
        # existing variational polish so the warm-start cache key
        # (free-var names) stays the same as the flat path.
        #
        # A hierarchical guess that lands a few microns short of the
        # root trips L-BFGS ``gtol`` with residual just over ``tol``
        # (angle / squared-length sketches). If the polish misses, we
        # restore the pre-loop seed and retry the flat numeric path.
        hier_report = None
        originally_fixed = {v.name for v in var_reg.all_vars if v.fixed}
        pre_hier_values = {v.name: v.value for v in var_reg.all_vars}
        self._nudge_inequality_seeds(sketch, var_reg)
        if self._config.hierarchical and items:
            # Rank at the polished point below. The loop's own rank
            # would re-lambdify the same residuals at the pre-polish
            # seed and is unused by ``_hierarchical_fields``.
            hier_report = HierarchicalLoop(self._config).run(
                items, var_reg, diagnose=False,
            )
            warnings.extend(hier_report.warnings)
            for var in var_reg.all_vars:
                if var.name not in originally_fixed:
                    var.fixed = False

        polish = self._polish(
            residuals, var_reg, sketch,
            use_cache=use_cache, write_cache=write_cache,
            seed_values=pre_hier_values,
        )
        if hier_report is not None and not polish.converged:
            for var in var_reg.all_vars:
                if var.name in pre_hier_values:
                    var.value = pre_hier_values[var.name]
                if var.name not in originally_fixed:
                    var.fixed = False
            # Do not warm-start from the near-miss hierarchical guess —
            # that is what tripped gtol just over tol.
            polish = self._polish(
                residuals, var_reg, sketch,
                use_cache=False, write_cache=write_cache,
                seed_values=pre_hier_values,
            )

        flip_refused_by_f1 = False
        if not polish.converged:
            active = self._active_drawn_angle_hinges(
                var_reg, labeled, self._config.tol,
                seed_values=pre_hier_values,
            )
            if active:
                drawn_values = {v.name: v.value for v in var_reg.all_vars}
                drawn_fixed = {v.name: v.fixed for v in var_reg.all_vars}
                drawn_items = items
                drawn_labeled = labeled
                drawn_residuals = residuals
                drawn_hier = hier_report
                drawn_polish = polish
                drawn_warn_n = len(warnings)

                def _restore_drawn_polish():
                    for var in var_reg.all_vars:
                        if var.name in drawn_values:
                            var.value = drawn_values[var.name]
                        # F3: re-apply the pins the drawn polish set.
                        var.fixed = drawn_fixed.get(
                            var.name, var.name in originally_fixed,
                        )
                    return drawn_items, drawn_labeled, drawn_residuals, drawn_hier, drawn_polish

                for var in var_reg.all_vars:
                    if var.name in pre_hier_values:
                        var.value = pre_hier_values[var.name]
                    if var.name not in originally_fixed:
                        var.fixed = False
                flip_res, flip_warn, flip_items, flip_labeled = (
                    self._constraint_residuals(
                        var_reg, sketch, hinge_lock=active,
                    )
                )
                warnings.extend(flip_warn)
                if flip_res:
                    items = flip_items
                    labeled = flip_labeled
                    residuals = flip_res
                    if self._config.hierarchical and items:
                        flip_hier = HierarchicalLoop(self._config).run(
                            items, var_reg, diagnose=False,
                        )
                        warnings.extend(flip_hier.warnings)
                        for var in var_reg.all_vars:
                            if var.name not in originally_fixed:
                                var.fixed = False
                        hier_report = flip_hier
                    flipped = self._polish(
                        residuals, var_reg, sketch,
                        use_cache=False, write_cache=write_cache,
                        seed_values=pre_hier_values,
                    )
                    if self._flip_clearly_better(drawn_polish, flipped):
                        polish = flipped
                        _store_hinge_lock(sketch, active)
                    else:
                        items, labeled, residuals, hier_report, polish = (
                            _restore_drawn_polish()
                        )
                        del warnings[drawn_warn_n:]
                        # KR-B S-b: "without flipping" only when F1
                        # refused a converged flip (ratio gate).
                        flip_refused_by_f1 = bool(flipped.converged)
                else:
                    items, labeled, residuals, hier_report, polish = (
                        _restore_drawn_polish()
                    )
                    del warnings[drawn_warn_n:]

        if not polish.converged:
            # F6 (Lead 2): non-converged + side row at the failed
            # polish → restore authored. KR-A B1: drop hide_side;
            # build side-row text AFTER restore at the returned
            # points. A length/side trade at the polish hid the
            # sentence on cases main still named (above(X,Q), Q free).
            side_at_polish = self._side_row_over_tol_messages(
                var_reg, labeled, self._config.tol,
                without_flipping=flip_refused_by_f1,
            )
            if side_at_polish:
                for var in var_reg.all_vars:
                    if var.name in pre_hier_values:
                        var.value = pre_hier_values[var.name]
                side_msgs = self._side_row_over_tol_messages(
                    var_reg, labeled, self._config.tol,
                    without_flipping=flip_refused_by_f1,
                )
                if side_msgs:
                    errors.extend(side_msgs)
                else:
                    # KR-B S-3: never leave an unmoved sketch silent.
                    errors.append(_F6_GENERIC_AS_DRAWN)
                # QA2 A3: same RMS metric as _polish, so residual<tol
                # never coexists with converged=False.
                # KR-A (b) / KR-B N-a: residual describes the restored
                # point. convergence_history stays the failed trajectory.
                polish.residual = self._polish_metric_rms(residuals, var_reg)
                polish.converged = False
                if polish.status is SolveStatus.CONVERGED:
                    polish.status = SolveStatus.OVERCONSTRAINED
        warnings.extend(polish.extra_warnings)
        errors.extend(polish.extra_errors)
        reduction = polish.reduction
        # Rank at the solved state against originally-free vars —
        # reducer pins are a solve tactic, not leftover DOF.
        status, rank, _, _ = ranked_aliased_status(
            labeled, var_reg, originally_fixed=originally_fixed,
        )
        if collinear_involves_zero_length(sketch):
            status = ConstraintSystemStatus.OVERCONSTRAINED
        if polish.converged and write_cache and status != ConstraintSystemStatus.OVERCONSTRAINED:
            dof_after_final = max(
                0, polish.dof_after - derived_end_angle_hold_count(sketch),
            )
            _CLUSTER_MEMO_BRIDGE.store(
                sketch,
                var_reg,
                initial_var_snapshot,
                system_status=status,
                jacobian_rank=rank,
                dof_after=dof_after_final,
                residual=polish.residual,
            )
            solved_layers = tuple(
                getattr(hier_report, 'layers_solved', ()) or ()
            )
            if (disk_active and disk_cache_key is not None
                    and polish.status == SolveStatus.CONVERGED
                    and not errors):
                store_sketch_solve(
                    disk_cache_key,
                    [v.name for v in var_reg.all_vars],
                    [float(v.value) for v in var_reg.all_vars],
                    system_status_value=status.value,
                    jacobian_rank=int(rank),
                    dof_after=int(dof_after_final),
                    residual=float(polish.residual),
                    hinge_lock=_hinge_lock_for(sketch),
                    n_groups=int(getattr(hier_report, 'n_groups', 0)),
                    layers_solved=solved_layers,
                    warnings=tuple(warnings),
                )
        if (
            status == ConstraintSystemStatus.OVERCONSTRAINED
            or polish.status == SolveStatus.OVERCONSTRAINED
        ):
            try:
                diag = _enrich_conflict_diagnostics(labeled, var_reg)
            except Exception:
                diag = None
            self._last_conflict_diagnostics = diag
            try:
                sketch._last_conflict_diagnostics = diag
            except (AttributeError, TypeError):
                pass
        _store_hinge_lock(
            sketch, _hinge_lock_for(sketch),
            {v.name: v.value for v in var_reg.all_vars},
        )
        return self._emit_solve(sketch, SolveResult(
            status               = polish.status,
            converged            = polish.converged,
            residual             = polish.residual,
            iterations           = polish.iterations,
            solve_time           = time.perf_counter() - t_start,
            dof_before           = dof_before,
            dof_after            = max(
                0, polish.dof_after - derived_end_angle_hold_count(sketch),
            ),
            n_constraints        = len(sketch.constraints),
            n_reduced            = reduction.n_eliminated if reduction is not None else 0,
            positions            = self._extract_positions(var_reg, sketch),
            convergence_history  = polish.history,
            warnings             = warnings,
            errors               = errors,
            warm_start           = polish.warm_start,
            jacobian_rank        = rank,
            **self._hierarchical_fields(hier_report, status),
        ), var_reg, publish)

    def _emit_solve(self, sketch, result, var_reg, publish: bool):
        """Publish ``system_status`` only on the public solve path."""
        if publish:
            result = self._finish_solve(sketch, result)
        # After ``_finish_solve`` may flip an empty-length collinear to
        # OVER. Unknown / unmodelled (free-angle arc) stays False even
        # when leftover DOF is 0. Does not rewrite status fields.
        apply_fully_defined(result, sketch)
        return result, var_reg

    def diagnose(self, sketch: 'Sketch') -> ConstraintSystemStatus:
        """Jacobian-rank ``ConstraintSystemStatus`` — no numeric solve.

        Builds the same variable registry and residual list ``solve``
        uses, then ranks the residual Jacobian at the stored solve
        point when the hinge fingerprint still matches (F4), else
        at the drawn seeds. Overlay chrome reads the same
        ``ConstraintSystemStatus`` enum. Does not run the
        hierarchical loop, the variational polish, or emit AIDL.
        Singular authored geometry expands a vanished PSD
        squared-form row to its Hessian factors (#2530). This path
        does not perturb. ``entity_dof`` may re-rank after a
        converging nudge, so rank can differ from this method and
        from ``solve``.
        """
        var_reg = self._build_variable_registry(sketch)
        lock = _hinge_lock_for(sketch)
        _apply_stored_solve_values(sketch, var_reg)
        labeled = self._labeled_residuals(
            sketch, var_reg, hinge_lock=lock,
        )
        # F4 signs/point. Regularise stays on (#2530 / singular UNDER).
        status, _rank, _, _ = ranked_aliased_status(
            labeled, var_reg, regularize=True, perturb=False,
        )
        if collinear_involves_zero_length(sketch):
            status = ConstraintSystemStatus.OVERCONSTRAINED
        _store_system_status(sketch, status)
        return status

    def entity_dof(
        self,
        sketch: 'Sketch',
        *,
        should_stop=None,
    ) -> EntityDofReport:
        """Per-entity free DOF. See :func:`entity_dof`.

        ``_labeled_residuals`` has no clock inside it. The per-row
        Jacobian and the findings walk both check ``should_stop``.
        A true result returns a partial report and does not raise.
        A started solve and a started SVD both finish.

        The registry from :meth:`_diagnosis_point` is the only place
        the diagnosis reads positions.
        """
        if should_stop is not None and should_stop():
            return _incomplete_entity_report(
                sketch.entities, provisional=False, constraints_processed=0,
            )
        var_reg, provisional = self._diagnosis_point(sketch)
        labeled = self._labeled_residuals(
            sketch, var_reg,
            hinge_lock=_hinge_lock_for(sketch),
        )
        # Scale from labelled build indices before the inactive
        # filter. Inside's dropped hinge must not renumber the
        # squared row from 1 to 0.
        labeled_scales = {
            (id(expr), row_index): _row_scale(expr, row_index)
            for expr, _residual, row_index in labeled
        }
        # One compile serves the inactive filter and the Jacobian.
        # Vanished squared-form equalities are not dropped as hinges.
        try:
            triples, jacobian, active_values = _regularized_diagnosis_jacobian(
                labeled, var_reg, should_stop=should_stop,
                regularize=True, perturb=True,
            )
        except DiagnosisStopped as stopped:
            return _incomplete_entity_report(
                sketch.entities,
                provisional=provisional,
                constraints_processed=_constraints_in_prefix(
                    labeled, stopped.rows_finished,
                ),
                n_free=len(var_reg.free_vars),
            )
        active = [(expr, residual) for expr, residual, _index in triples]
        active_scales = [
            labeled_scales.get(
                (id(expr), row_index), _row_scale(expr, row_index),
            )
            for expr, _residual, row_index in triples
        ]
        n_free = len(var_reg.free_vars)
        with _single_thread_blas():
            report = _entity_dof_report(
                sketch.entities, active, jacobian,
                n_free,
                [var.name for var in var_reg.free_vars],
                sketch=sketch,
                row_values=np.asarray(active_values, dtype=float),
                row_scales=np.asarray(active_scales, dtype=float),
                should_stop=should_stop,
                provisional=provisional,
            )
        if not collinear_involves_zero_length(sketch):
            return report
        over = ConstraintSystemStatus.OVERCONSTRAINED
        degenerate = collinear_zero_length_line_ids(sketch)
        by_id = {}
        for entity_id, entry in report.by_id.items():
            if entity_id in degenerate:
                by_id[entity_id] = EntityDof(dof=entry.dof, state=over)
            else:
                by_id[entity_id] = entry
        return EntityDofReport(
            by_id=by_id,
            total_dof=report.total_dof,
            status=over,
            findings=report.findings,
            provisional=report.provisional,
            complete=report.complete,
            constraints_processed=report.constraints_processed,
        )

    def redundant_constraints(
        self,
        sketch: 'Sketch',
        *,
        should_stop=None,
    ) -> tuple[EntityDofFinding, ...]:
        """Extra redundant constraints. See :func:`redundant_constraints`.

        Filters :meth:`entity_dof` findings to the 9d ``redundant``
        code. Does not reimplement the left-nullspace walk or the
        conflicting / redundant split. An incomplete diagnosis
        raises :class:`DiagnosisStopped`.
        """
        report = self.entity_dof(sketch, should_stop=should_stop)
        named = tuple(
            finding for finding in report.findings
            if finding.code == 'redundant'
        )
        if not report.complete:
            raise DiagnosisStopped(
                report.constraints_processed,
                findings=named,
                constraints_processed=report.constraints_processed,
            )
        return named

    def _diagnosis_point(self, sketch: 'Sketch'):
        """Registry at the diagnosis point, and whether it is provisional.

        Finite solved values are copied onto a fresh registry so
        reducer pins stay off the free set. A consistent extra can
        stop just over ``tol`` and still be redundant at those
        values; the drawn point reads it as a conflict, so the
        diagnosis keeps the solved point. ``provisional`` is true
        when ``SolveResult.converged`` is false. A non-finite solve
        falls back to the authored geometry and is provisional.
        This does not publish ``sketch._system_status``. The inner
        ``solve`` does not write the warm-start cache
        (``write_cache=False``); a prior flip may still clear it
        (F5). ``solve`` itself is unchanged.
        """
        result, solved = self._solve_to_registry(
            sketch, publish=False, use_cache=False, write_cache=False,
        )
        residual = result.residual
        if residual is None or not math.isfinite(float(residual)):
            return self._build_variable_registry(sketch), True
        fresh = self._build_variable_registry(sketch)
        for var in fresh.all_vars:
            other = solved.get(var.name)
            if other is None or not math.isfinite(float(other.value)):
                return self._build_variable_registry(sketch), True
            var.value = other.value
        return fresh, not bool(result.converged)

    def _constraint_residuals(
        self,
        var_reg: VariableRegistry,
        sketch: 'Sketch',
        *,
        hinge_lock: str | frozenset | set | None = None,
    ):
        """Build substituted residuals and labeled rows for one hinge lock."""
        from kenforma.sketch._unresolved import (
            constraint_has_unresolved_operand,
            dangling_operand_warning,
            unresolved_operand_names,
        )
        builder = ConstraintBuilder(
            var_reg, sketch, hinge_lock=hinge_lock,
        )
        residuals = []
        warnings = []
        items: list[ConstraintItem] = []
        log = logging.getLogger('kenforma.solver')
        self._extend_implicit_arc_items(builder, residuals, items)
        self._extend_implicit_parabola_items(builder, residuals, items)
        for expr in sketch.constraints:
            if constraint_has_unresolved_operand(expr):
                for name in unresolved_operand_names(expr):
                    msg = dangling_operand_warning(name)
                    warnings.append(msg)
                    log.warning(msg)
                continue
            built = builder.build(expr)
            if not built:
                if (getattr(expr, 'is_reference', False)
                        and expr.measured_value() is not None):
                    continue
                warnings.append(
                    f"Constraint '{expr.kind}' produced no residuals "
                    f"(unimplemented or wrong entity types)"
                )
            else:
                items.append(ConstraintItem(expr, built))
            residuals.extend(built)
        fixed_subs = var_reg.substitution_dict()
        residuals = [_fast_subs(r, fixed_subs) for r in residuals]
        residuals = [r for r in residuals if not residual_is_trivial(r)]
        labeled = []
        rank_builder = None
        for item in items:
            rows = item.residuals
            if item.expr.kind == 'tangent':
                # Rank-only contact row for a line–arc tangent at a
                # shared end; solve rows above stay dist² − R².
                if rank_builder is None:
                    rank_builder = ConstraintBuilder(
                        var_reg, sketch, hinge_lock=hinge_lock,
                        rank_rows=True,
                    )
                rows = rank_builder.build(item.expr) or rows
            for residual in rows:
                residual = _fast_subs(residual, fixed_subs)
                if residual_is_trivial(residual):
                    continue
                labeled.append((item.expr, residual))
        # Angle-rays are diagnosis-only: they colour fillet / split
        # leftover 0 without entering the numeric residual list.
        for expr, residual in self._implicit_arc_angle_labeled(builder):
            residual = _fast_subs(residual, fixed_subs)
            if residual_is_trivial(residual):
                continue
            labeled.append((expr, residual))
        return residuals, warnings, items, labeled

    def _eval_labeled_row(self, residual, subs):
        """Abs numeric value of a labeled residual, or 0 if not a float."""
        try:
            raw = _fast_subs(residual, subs)
        except (TypeError, ValueError):
            return 0.0
        try:
            return abs(float(raw))
        except (TypeError, ValueError):
            try:
                return abs(float(raw.evalf()))
            except (TypeError, ValueError, AttributeError):
                return 0.0

    def _labeled_rms(self, var_reg, labeled) -> float:
        """RMS of labeled residual rows at the current registry."""
        subs = var_reg.full_substitution_dict()
        vals = [
            self._eval_labeled_row(pair[1], subs) for pair in labeled
        ]
        if not vals:
            return 0.0
        return math.sqrt(sum(v * v for v in vals) / len(vals))

    def _polish_metric_rms(self, residuals, var_reg) -> float:
        """RMS ``_polish`` reports: VariationalSystem after reduction.

        Restore-path only (QA2 A3). Does not pin or mutate ``var_reg``.
        """
        reduction = SympyReducer(self._config).reduce(residuals, var_reg)
        if not reduction.residuals:
            return 0.0
        system = VariationalSystem(
            residuals=reduction.residuals,
            var_reg=var_reg,
            substitutions=reduction.substitutions,
            config=self._config,
        )
        x = np.array(
            [float(var.value) for var in var_reg.free_vars], dtype=float,
        )
        return float(system.rms_residual(x))

    def _angle_line_collapsed(self, expr, var_reg, seed_values):
        """True when an angle's line shrank to < 50 % of the authored seed."""
        from kenforma.sketch import SketchLine

        if not seed_values:
            return False

        def _xy(point, values=None):
            xname, yname = f'{point.name}_x', f'{point.name}_y'
            if values is not None and xname in values and yname in values:
                return float(values[xname]), float(values[yname])
            vx, vy = var_reg.get(xname), var_reg.get(yname)
            if vx is None or vy is None:
                return float(point.x), float(point.y)
            return float(vx.value), float(vy.value)

        for operand in (expr.lhs, expr.rhs):
            geom = _unwrap_sketch_geom(operand)
            if not isinstance(geom, SketchLine):
                continue
            sx, sy = _xy(geom.start, seed_values)
            ex, ey = _xy(geom.end, seed_values)
            seed_len = math.hypot(ex - sx, ey - sy)
            nx, ny = _xy(geom.start)
            mx, my = _xy(geom.end)
            now_len = math.hypot(mx - nx, my - ny)
            if seed_len > 1e-9 and now_len < 0.5 * seed_len:
                return True
        return False

    def _active_drawn_angle_hinges(
        self, var_reg, labeled, tol, seed_values=None,
    ):
        """Angle exprs whose drawn-side unitless miss is still active.

        Evaluated at the failed drawn polish. An angle is selected
        when ``max(own rows) / |a||b|`` exceeds ``_FLIP_UNITLESS``
        (1e-3), or one of its lines collapsed against the authored
        seed. Sharing a point with a violated ``above`` / ``left_of``
        is not enough — that flipped a still-feasible neighbour
        (#3280 r4 / KR-A B5). Empty when there is no angle, or when
        every drawn-side unitless miss is already below the gate.
        ``tol`` is accepted for the call-site signature; the gate
        is unitless, not ``worst > tol``.
        """
        rows_by_id: dict[int, list] = {}
        exprs: dict[int, object] = {}
        for pair in labeled:
            expr, residual = pair[0], pair[1]
            if getattr(expr, 'kind', None) != 'angle':
                continue
            rows_by_id.setdefault(id(expr), []).append(residual)
            exprs[id(expr)] = expr
        if not rows_by_id:
            return frozenset()
        subs = var_reg.full_substitution_dict()
        active = []
        for eid, residuals in rows_by_id.items():
            expr = exprs[eid]
            worst = 0.0
            for residual in residuals:
                val = self._eval_labeled_row(residual, subs)
                if val > worst:
                    worst = val
            if worst / self._angle_scale(expr, var_reg) > _FLIP_UNITLESS:  # F1 unitless
                active.append(eid)
                continue
            if self._angle_line_collapsed(expr, var_reg, seed_values):
                active.append(eid)
        return frozenset(active)

    def _angle_scale(self, expr, var_reg) -> float:
        """|a||b| at the current registry, or 1 when a line is missing."""
        def _len(line):
            geom = _unwrap_sketch_geom(line)
            if geom is None or not hasattr(geom, 'start'):
                return 1.0
            def _xy(point):
                vx, vy = var_reg.get(f'{point.name}_x'), var_reg.get(f'{point.name}_y')
                if vx is None or vy is None:
                    return float(point.x), float(point.y)
                return float(vx.value), float(vy.value)
            x0, y0 = _xy(geom.start); x1, y1 = _xy(geom.end)
            return math.hypot(x1 - x0, y1 - y0)
        return max(_len(expr.lhs) * _len(getattr(expr, 'rhs', None)), 1e-30)

    def _flip_clearly_better(self, drawn, flipped) -> bool:
        """True when the flipped polish is clearly lower-error (F1)."""
        if not flipped.converged:
            return False
        drawn_r = float(drawn.residual)
        flip_r = float(flipped.residual)
        return flip_r * _FLIP_ERROR_MARGIN < drawn_r

    def _side_row_over_tol_messages(
        self, var_reg, labeled, tol, *, without_flipping: bool = False,
    ) -> list[str]:
        """F6: one message per over-tol ``above`` / ``left_of`` row."""
        template = (
            _SIDE_ROW_OVER_TOL_FLIP if without_flipping else _SIDE_ROW_OVER_TOL
        )
        subs = var_reg.full_substitution_dict()
        cutoff = float(tol)
        seen: set[int] = set()
        messages: list[str] = []
        for pair in labeled:
            expr, residual = pair[0], pair[1]
            if getattr(expr, 'kind', None) not in ('above', 'left_of'):
                continue
            if id(expr) in seen:
                continue
            if self._eval_labeled_row(residual, subs) <= cutoff:
                continue
            seen.add(id(expr))
            messages.append(template.format(label=_base_label(expr)))
        return messages

    def _labeled_residuals(
        self,
        sketch:  'Sketch',
        var_reg: VariableRegistry,
        hinge_lock=None,
    ) -> list:
        """``(constraint, residual)`` after fixed substitution.

        Trivial residuals are dropped. Each kept row remembers its
        index in ``ConstraintBuilder.build`` order, so a dropped
        sibling does not renumber the scale. Order matches
        :meth:`_collect_residuals`. Inactive inequalities stay in
        the list; :func:`diagnose_residuals` filters those, and so
        does :meth:`entity_dof`. ``hinge_lock`` defaults to drawn
        so diagnosis uses the same signs as the first solve.
        Implicit arc equal-radius rows are included even when the
        sketch has no user constraints.
        """
        if hinge_lock is None:
            hinge_lock = 'drawn'
        from kenforma.sketch._unresolved import constraint_has_unresolved_operand
        builder = ConstraintBuilder(
            var_reg, sketch, hinge_lock=hinge_lock, rank_rows=True,
        )
        fixed_subs = var_reg.substitution_dict()
        labeled = []
        for expr, residual in self._implicit_arc_labeled(builder):
            residual = _fast_subs(residual, fixed_subs)
            if residual_is_trivial(residual):
                continue
            labeled.append((expr, residual, 0))
        for expr, residual in self._implicit_parabola_labeled(builder):
            residual = _fast_subs(residual, fixed_subs)
            if residual_is_trivial(residual):
                continue
            labeled.append((expr, residual, 0))
        for expr in sketch.constraints:
            if constraint_has_unresolved_operand(expr):
                continue
            for row_index, residual in enumerate(builder.build(expr)):
                residual = _fast_subs(residual, fixed_subs)
                if residual_is_trivial(residual):
                    continue
                labeled.append((expr, residual, row_index))
        return labeled

    def _collect_residuals(
        self,
        sketch:  'Sketch',
        var_reg: VariableRegistry,
    ) -> list:
        """Non-trivial residuals after fixed-variable substitution."""
        return [residual for _expr, residual, _index in
                self._labeled_residuals(sketch, var_reg)]

    def _finish_solve(
        self,
        sketch: 'Sketch',
        result: SolveResult,
    ) -> SolveResult:
        """Hang ``system_status`` on the sketch for overlay chrome."""
        if collinear_involves_zero_length(sketch):
            result.system_status = ConstraintSystemStatus.OVERCONSTRAINED
        _store_system_status(sketch, result.system_status)
        return result

    # ── Private helpers ───────────────────────────────────────────────────────

    def _nudge_inequality_seeds(self, sketch, var_reg: VariableRegistry) -> None:
        """Shift a free point onto a violated ``above`` / ``left_of``.

        Only when the other operand is held. The authored seed used
        for the #3266 as-drawn projection is captured before this
        runs, so slack still prefers the drawn position after the
        inequality is met.
        """
        from kenforma.sketch import SketchPoint

        from kenforma.sketch._unresolved import constraint_has_unresolved_operand
        builder = ConstraintBuilder(var_reg, sketch)
        for expr in sketch.constraints:
            if constraint_has_unresolved_operand(expr):
                continue
            if expr.kind not in ('above', 'left_of'):
                continue
            if getattr(expr, 'is_reference', False):
                continue
            a = _unwrap_sketch_geom(expr.lhs)
            b = _unwrap_sketch_geom(expr.rhs)
            if not (isinstance(a, SketchPoint) and isinstance(b, SketchPoint)):
                continue
            gap = builder._min_gap_si(expr)
            a_held = builder._point_is_fixed(a)
            b_held = builder._point_is_fixed(b)
            if expr.kind == 'above':
                if float(a.y) + 1e-15 >= float(b.y) + gap:
                    continue
                if a_held and not b_held:
                    var = var_reg.get(f'{b.name}_y')
                    if var is not None and not var.fixed:
                        var.value = float(a.y) - gap
                elif b_held and not a_held:
                    var = var_reg.get(f'{a.name}_y')
                    if var is not None and not var.fixed:
                        var.value = float(b.y) + gap
            else:
                if float(a.x) + gap <= float(b.x) + 1e-15:
                    continue
                if a_held and not b_held:
                    var = var_reg.get(f'{b.name}_x')
                    if var is not None and not var.fixed:
                        var.value = float(a.x) + gap
                elif b_held and not a_held:
                    var = var_reg.get(f'{a.name}_x')
                    if var is not None and not var.fixed:
                        var.value = float(b.x) - gap

    def _register_point(self, reg: VariableRegistry, point) -> None:
        """Register a SketchPoint if it is not already in ``reg``."""
        name = getattr(point, 'name', None)
        if not name or reg.get(f'{name}_x') is not None:
            return
        reg.add_point(name, point.x, point.y, fixed=False)

    def _implicit_arc_labeled(self, builder: ConstraintBuilder):
        """``(expr, residual)`` pairs for each arc's implicit rows."""
        labeled = []
        for expr, residuals in builder.implicit_arc_residuals():
            labeled.extend((expr, residual) for residual in residuals)
        return labeled

    def _implicit_arc_angle_labeled(self, builder: ConstraintBuilder):
        """Diagnosis angle-ray pairs. Not added to the numeric solve."""
        labeled = []
        for expr, residuals in builder.implicit_arc_angle_residuals():
            labeled.extend((expr, residual) for residual in residuals)
        return labeled

    def _extend_implicit_arc_items(self, builder, residuals, items) -> None:
        """Append implicit equal-radius rows to the solve residual list."""
        for expr, built in builder.implicit_arc_equal_radius_residuals():
            residuals.extend(built)
            items.append(ConstraintItem(expr, built))

    def _implicit_parabola_labeled(self, builder: ConstraintBuilder):
        """``(expr, residual)`` pairs for each parabola end-on-curve row."""
        labeled = []
        for expr, residuals in builder.implicit_parabola_end_residuals():
            labeled.extend((expr, residual) for residual in residuals)
        return labeled

    def _extend_implicit_parabola_items(self, builder, residuals, items) -> None:
        """Append implicit start/end-on-parabola rows to the solve list."""
        for expr, built in builder.implicit_parabola_end_residuals():
            residuals.extend(built)
            items.append(ConstraintItem(expr, built))

    def _build_variable_registry(self, sketch: 'Sketch') -> VariableRegistry:
        """Create solver variables for points, radii, and curve parameters.

        Circle radii are free SI scalars named ``{name}_r``. An arc
        is centre + start + end (6 variables); radius is derived and
        the equal-radius row is an implicit residual. Equation-driven
        ``SketchCurve`` entities get a free parameter ``{name}_t`` so
        ``on_curve`` can write a residual against them.
        """
        reg = VariableRegistry()
        # Origin is always fixed
        reg.add_point('origin', 0.0, 0.0, fixed=True)
        # All other points are free by default
        for name, point in sketch._points.items():
            if name == 'origin':
                continue
            reg.add_point(name, point.x, point.y, fixed=False)
        for name, entity in sketch._circles.items():
            # lo=0 keeps the symbol positive; the stored SI radius
            # is the start, not a constant the residual is stuck with.
            reg.add_scalar(f'{name}_r', entity.radius, lo=0.0)
        for entity in sketch._arcs.values():
            self._register_point(reg, entity.start)
            self._register_point(reg, entity.end)
        for name, curve in sketch._curves.items():
            t0, t1, t_init = _curve_parameter_seed(curve)
            reg.add_scalar(f'{name}_t', t_init, lo=t0, hi=t1)
        return reg

    def _polish(
        self,
        residuals: list,
        var_reg:   VariableRegistry,
        sketch:      'Sketch',
        use_cache:   bool = True,
        write_cache: bool = True,
        seed_values: dict | None = None,
    ) -> _Polish:
        """Symbolic reduction + variational / L-BFGS pass. Mutates ``var_reg``.

        ``seed_values`` is the authored (pre-hierarchical) map from
        variable name to SI value. After L-BFGS the remaining free
        coordinates walk the residual nullspace toward that seed
        so an under-defined sketch stays as drawn (#3266).
        """
        extra_warnings: list[str] = []
        extra_errors:   list[str] = []

        reducer   = SympyReducer(self._config)
        reduction = reducer.reduce(residuals, var_reg)
        extra_warnings.extend(reduction.warnings)
        dof_after = reduction.remaining_dof

        if reduction.is_overconstrained:
            extra_errors.append(
                "Sketch may be overconstrained — conflicting constraints detected."
            )

        # Variables the reducer solved (a radius dimension is linear
        # in ``{name}_r``) stay in ``free_vars`` unless we pin them.
        # L-BFGS then sees a flat direction and trips ``gtol`` with
        # the geometry a few tens of microns short of the root.
        self._pin_eliminated_variables(var_reg, reduction.substitutions)

        if not reduction.residuals:
            return _Polish(
                reduction=reduction, residual=0.0, iterations=0,
                dof_after=0, extra_warnings=extra_warnings,
                extra_errors=extra_errors, done=True,
                status=SolveStatus.CONVERGED, converged=True,
            )

        system = None
        if (
            not getattr(sketch, '_parabolas', None)
            and not any(
                getattr(v, 'free_symbols', None)
                for v in reduction.substitutions.values()
            )
        ):
            from kenforma.sketch._base import ConstraintExpr
            from kenforma.sketch._unresolved import constraint_has_unresolved_operand
            from kenforma.solver._analytic_numpy_jacobian import (
                AnalyticVariationalSystem,
                try_build_analytic_system,
            )
            if not any(constraint_has_unresolved_operand(e) for e in sketch.constraints):
                arc_exprs = [
                    ConstraintExpr(kind='arc_equal_radius', lhs=arc)
                    for arc in getattr(sketch, '_arcs', {}).values()
                ]
                analytic = try_build_analytic_system(
                    arc_exprs + list(sketch.constraints),
                    var_reg,
                    sketch,
                    drop_trivial=True,
                )
                if analytic is not None and analytic.n_rows == len(reduction.residuals):
                    system = AnalyticVariationalSystem(analytic, var_reg, self._config)
        if system is None:
            system = VariationalSystem(
                residuals     = reduction.residuals,
                var_reg       = var_reg,
                substitutions = reduction.substitutions,
                config        = self._config,
            )

        x0_cold = var_reg.initial_values()

        if len(x0_cold) == 0:
            rms = system.rms_residual(x0_cold)
            ok  = (
                symbolic_meets_tol(residuals, var_reg, self._config.tol)
                and _length_constraints_meet_tol(sketch, var_reg, self._config.tol)
            )
            return _Polish(
                reduction=reduction, residual=rms, iterations=0,
                dof_after=0, extra_warnings=extra_warnings,
                extra_errors=extra_errors, done=True,
                status=SolveStatus.CONVERGED if ok else SolveStatus.OVERCONSTRAINED,
                converged=ok,
            )

        cached_x = _SKETCH_CACHE.get(sketch, var_reg) if use_cache else None

        if self._config.verbose:
            n_vars = len(x0_cold)
            print(f"Solving {len(reduction.residuals)} residuals "
                  f"with {n_vars} free variables  "
                  f"({'warm' if cached_x is not None else 'cold'} start)...")

        pcg_solver = PCGSolver(system, self._config)

        warm_start_used = False
        history: list[float] = []
        n_iter = 0
        x_sol = x0_cold
        if cached_x is not None and len(cached_x) == len(x0_cold):
            try:
                e_warm = system.energy(cached_x)
                e_cold = system.energy(x0_cold)
                if e_warm <= e_cold * 10.0:
                    x_warm_sol, h_warm, n_warm = pcg_solver.solve(cached_x)
                    rms_warm = system.rms_residual(x_warm_sol)
                    if _residuals_meet_tol_at(
                        residuals, var_reg, system, x_warm_sol,
                        reduction.substitutions, self._config.tol,
                        sketch=sketch,
                    ):
                        x_sol, history, n_iter = x_warm_sol, h_warm, n_warm
                        warm_start_used = True
                        if self._config.verbose:
                            print(f"  Warm start accepted: RMS={rms_warm:.3e} "
                                  f"in {n_warm} iter")
                    else:
                        x_cold_sol, h_cold, n_cold = pcg_solver.solve(x0_cold)
                        rms_cold = system.rms_residual(x_cold_sol)
                        if rms_warm <= rms_cold:
                            x_sol, history, n_iter = x_warm_sol, h_warm, n_warm
                            warm_start_used = True
                        else:
                            x_sol, history, n_iter = x_cold_sol, h_cold, n_cold
                        if self._config.verbose:
                            print(f"  Warm={rms_warm:.3e} Cold={rms_cold:.3e} "
                                  f"→ used {'warm' if warm_start_used else 'cold'}")
            except (ValueError, TypeError, np.linalg.LinAlgError):
                # ValueError/TypeError: dimension mismatch between cached and
                # current var_reg. LinAlgError: singular system. All fall
                # through to a fresh cold start, which is the correct fallback.
                pass

        if not warm_start_used:
            native_used = False
            analytic_obj = getattr(system, '_analytic', None)
            if analytic_obj is not None:
                import os as _os
                native_opt = _os.environ.get('KENFORMA_NATIVE_SOLVER', '1').strip().lower()
            else:
                native_opt = '0'
            if (
                analytic_obj is not None
                and native_opt not in ('0', 'false', 'no', 'off')
                and not any(b != (None, None) for b in var_reg.bounds())
            ):
                try:
                    from kenforma._native.solver_bridge import is_solver_native_available
                    if is_solver_native_available():
                        x_nat, rms_nat, it_nat, conv_nat = analytic_obj.solve_lm_fast(
                            x0_cold,
                            max_iter=self._config.max_iter,
                            tol=self._config.tol,
                        )
                        if (
                            conv_nat
                            and np.isfinite(x_nat).all()
                            and _residuals_meet_tol_at(
                                residuals, var_reg, system, x_nat,
                                reduction.substitutions, self._config.tol,
                                sketch=sketch,
                            )
                        ):
                            x_sol, history, n_iter = x_nat, [float(rms_nat)], int(it_nat)
                            native_used = True
                except Exception:
                    native_used = False
            if not native_used:
                x_sol, history, n_iter = pcg_solver.solve(x0_cold)

        # As-drawn pull: symbolic UNDER, or a numeric kernel from
        # an inactive inequality (diagnosed UNDER, reduced WELL).
        # NEVER accept a worse residual, a flipped inequality, or
        # a collapsed line — that is what broke hw-quick (#3280 B1).
        should_pull = bool(seed_values) and (
            reduction.is_underconstrained
            or _residual_jacobian_has_nullspace(system, x_sol)
        )
        if should_pull:
            x_seed = np.array(
                [seed_values.get(v.name, v.value) for v in var_reg.free_vars],
                dtype=float,
            )
            if x_seed.shape == x_sol.shape:
                rms_before = system.rms_residual(x_sol)
                r_before = system.residual_vector(x_sol)
                pulled = _project_toward_seed(
                    system, x_sol, x_seed, self._config.tol,
                )
                lo_hi = var_reg.bounds()
                for i, (lo, hi) in enumerate(lo_hi):
                    if lo is not None and pulled[i] < lo:
                        pulled[i] = lo
                    if hi is not None and pulled[i] > hi:
                        pulled[i] = hi
                if float(np.dot(pulled - x_sol, pulled - x_sol)) > 1e-24:
                    pulled = _repolish_residuals(
                        system, pulled,
                        cap=_repolish_sketch_cap(sketch),
                        bounds=lo_hi,
                        sketch=sketch,
                    )
                r_after = system.residual_vector(pulled)
                worse_row = _pull_residual_worsened(
                    r_before, r_after, rms_before,
                    system.rms_residual(pulled),
                )
                # Inequality hinges are max(0, delta) ≥ 0. A
                # satisfied hinge must stay satisfied — never trade
                # a sign flip for closeness to the drawing (#3280 B1).
                ineq_flipped = np.any(
                    (np.abs(r_before) <= self._config.tol)
                    & (r_after > self._config.tol)
                )
                pulled_values = {
                    var.name: float(pulled[i])
                    for i, var in enumerate(var_reg.free_vars)
                }
                sol_values = {
                    var.name: float(x_sol[i])
                    for i, var in enumerate(var_reg.free_vars)
                }
                seed_lens = _line_lengths_m(sketch, var_reg, seed_values)
                trial_lens = _line_lengths_m(
                    sketch, var_reg, {**seed_values, **pulled_values},
                )
                sol_lens = _line_lengths_m(
                    sketch, var_reg, {**seed_values, **sol_values},
                )
                # Reject only a pull that newly collapses a line
                # the pre-pull solve had kept (#3280 B1 collinear).
                collapsed = any(
                    seed_len > 1e-9
                    and trial_len < 0.5 * seed_len
                    and trial_len < 0.5 * sol_len
                    for seed_len, trial_len, sol_len in zip(
                        seed_lens, trial_lens, sol_lens,
                    )
                )
                if (
                    not worse_row
                    and not ineq_flipped
                    and not collapsed
                ):
                    x_sol = pulled

        var_reg.update_from_vector(x_sol)
        self._apply_substitutions(var_reg, reduction.substitutions)

        final_rms = system.rms_residual(x_sol)
        converged = (
            symbolic_meets_tol(residuals, var_reg, self._config.tol)
            and _length_constraints_meet_tol(sketch, var_reg, self._config.tol)
        )
        # Near-miss solves (status CONVERGED, residual just over
        # tol, so converged=False) do not refresh. A 50-step drag
        # bench (rectangle, flange, circle-boss, linkage; 0.1%
        # length steps and 50 µm absolute point steps; median of
        # 3) had 0 near-misses at tol=1e-8. Median iterations
        # matched a 10×-tol CONVERGED refresh; wall time was
        # noise. Method and numbers: tools/bench_near_miss_cache.py
        # and PR #3015. Pin 2: a failing OVERCONSTRAINED solve
        # must never write.
        if write_cache and converged:
            _SKETCH_CACHE.set(sketch, var_reg, x_sol)
        status = (SolveStatus.CONVERGED  if converged
                  else SolveStatus.MAX_ITER if n_iter >= self._config.max_iter
                  else SolveStatus.UNDERCONSTRAINED if reduction.is_underconstrained
                  else SolveStatus.OVERCONSTRAINED  if reduction.is_overconstrained
                  else SolveStatus.CONVERGED)
        return _Polish(
            reduction=reduction, residual=final_rms, iterations=n_iter,
            history=history, warm_start=warm_start_used, dof_after=dof_after,
            extra_warnings=extra_warnings, extra_errors=extra_errors,
            status=status, converged=converged,
        )

    def _hierarchical_fields(
        self,
        hier_report,
        system_status: ConstraintSystemStatus,
    ) -> dict:
        """SolveResult kwargs for the hierarchical loop + rank status."""
        if hier_report is None:
            return {
                'hierarchical':    False,
                'n_groups':        0,
                'layers_solved':   (),
                'deepening_stage': '',
                'system_status':   system_status,
            }
        return {
            'hierarchical':    True,
            'n_groups':        hier_report.n_groups,
            'layers_solved':   hier_report.layers_solved,
            'deepening_stage': hier_report.deepening_stage,
            'system_status':   system_status,
        }

    def _pin_eliminated_variables(
        self,
        var_reg:       VariableRegistry,
        substitutions: dict,
    ) -> None:
        """Fix variables the reducer resolved to a number.

        ``_apply_substitutions`` writes the value; this also marks the
        variable fixed so the numeric solve does not carry a dead
        coordinate. Substitutions that still depend on a remaining
        free symbol are left alone.
        """
        pin_eliminated_variables(var_reg, substitutions)

    def _apply_substitutions(
        self,
        var_reg:       VariableRegistry,
        substitutions: dict,
    ) -> None:
        """
        Apply symbolic substitution results to variable registry.

        Handles chains: if B_x = C_x and C_x = 0.1524, iterates
        until all chains resolve to numeric values.
        """
        apply_substitutions(var_reg, substitutions)

    def _extract_positions(
        self,
        var_reg: VariableRegistry,
        sketch:  'Sketch',
    ) -> dict[str, tuple[float, float]]:
        """Extract solved point positions from variable registry."""
        positions = {}
        for name, pt in sketch._points.items():
            xv = var_reg.get(f'{name}_x')
            yv = var_reg.get(f'{name}_y')
            if xv is not None and yv is not None:
                positions[name] = (xv.value, yv.value)
            else:
                positions[name] = (pt.x, pt.y)
        for arc in getattr(sketch, '_arcs', {}).values():
            for point in (getattr(arc, 'start', None), getattr(arc, 'end', None)):
                name = getattr(point, 'name', None)
                if not name or name in positions:
                    continue
                xv = var_reg.get(f'{name}_x')
                yv = var_reg.get(f'{name}_y')
                if xv is not None and yv is not None:
                    positions[name] = (xv.value, yv.value)
        return positions


def _parameter_names(entity) -> Optional[tuple[str, ...]]:
    """Solver variable names that are this entity's parameters.

    ``None`` means this entity type has no solver columns. Callers
    report ``UNKNOWN`` — a curve's ``t`` slot and a polyline's
    coordinates are not geometric DOF we colour.

    A line owns its endpoints (4). A circle owns its center
    and the ``{name}_r`` scalar the registry emits. An arc owns
    centre, start and end (6); radius is derived.     A projected
    nullity of 0 on those columns is still ``UNKNOWN`` until A3
    drops :func:`_angles_unmodelled`, unless both ends are
    mentioned by user constraints (start and sweep then follow
    the locked ends). An ellipse owns its center
    only: semi-axes and rotation are not solver variables, so a
    fixed center reads as fully defined even though the axes were
    never unknowns. A style spline owns its control points
    (2 per pole). Fixed variables (the origin) are named here
    and then dropped when they are absent from the free set, which
    is a real 0, not ``UNKNOWN``.
    """
    from kenforma.sketch._entities_curve import (
        SketchCircle, SketchConstruction, SketchCurve, SketchEllipse,
        SketchPolyline,
    )
    from kenforma.sketch._entities_geom import SketchArc, SketchLine, SketchPoint
    from kenforma.sketch._conic import SketchConic, SketchParabola
    from kenforma.sketch._style_spline import SketchStyleSpline

    if isinstance(entity, SketchConstruction):
        return _parameter_names(entity.underlying)
    if isinstance(entity, (SketchCurve, SketchPolyline)):
        return None
    if isinstance(entity, SketchStyleSpline):
        names = []
        for point in entity.control_points:
            names.extend((f'{point.name}_x', f'{point.name}_y'))
        return tuple(names)
    if isinstance(entity, SketchPoint):
        return (f'{entity.name}_x', f'{entity.name}_y')
    if isinstance(entity, SketchLine):
        return (
            f'{entity.start.name}_x', f'{entity.start.name}_y',
            f'{entity.end.name}_x', f'{entity.end.name}_y',
        )
    if isinstance(entity, SketchCircle):
        return (
            f'{entity.center.name}_x', f'{entity.center.name}_y',
            f'{entity.name}_r',
        )
    if isinstance(entity, SketchArc):
        return (
            f'{entity.center.name}_x', f'{entity.center.name}_y',
            f'{entity.start.name}_x', f'{entity.start.name}_y',
            f'{entity.end.name}_x', f'{entity.end.name}_y',
        )
    if isinstance(entity, SketchEllipse):
        return (f'{entity.center.name}_x', f'{entity.center.name}_y')
    if isinstance(entity, SketchConic):
        return (
            f'{entity.start.name}_x', f'{entity.start.name}_y',
            f'{entity.end.name}_x', f'{entity.end.name}_y',
            f'{entity.apex.name}_x', f'{entity.apex.name}_y',
        )
    if isinstance(entity, SketchParabola):
        return (
            f'{entity.focus.name}_x', f'{entity.focus.name}_y',
            f'{entity.vertex.name}_x', f'{entity.vertex.name}_y',
            f'{entity.start.name}_x', f'{entity.start.name}_y',
            f'{entity.end.name}_x', f'{entity.end.name}_y',
        )
    return None


def _angles_unmodelled(entity, sketch=None) -> bool:
    """True when angular parameters of ``entity`` are not solver columns.

    An arc's start angle and sweep are authored constants unless
    the user locked both with ``sk.start_angle`` and
    ``sk.sweep_angle``. A construction entity follows its
    underlying geometry. An ellipse's rotation is also absent
    from the columns, and a fixed ellipse centre stays fully
    defined on purpose (centre-only columns).
    """
    from kenforma.sketch._entities_curve import SketchConstruction
    from kenforma.sketch._entities_geom import SketchArc
    from kenforma.solver.constraints import _arc_has_angle_locks

    if isinstance(entity, SketchConstruction):
        return _angles_unmodelled(entity.underlying, sketch)
    if not isinstance(entity, SketchArc):
        return False
    if sketch is not None and _arc_has_angle_locks(sketch, entity):
        return False
    return True


def _arc_start_or_sweep_free(entity, sketch) -> bool:
    """True when an arc's start angle or sweep is not locked by ends.

    User constraints that mention both start and end determine the
    authored angles, so the arc is not the free-start/sweep case
    ``_angles_unmodelled`` withholds WELL for. Construction follows
    the underlying geometry. ``sketch is None`` stays free.
    """
    from kenforma.sketch._entities_curve import SketchConstruction
    from kenforma.sketch._entities_geom import SketchArc

    if isinstance(entity, SketchConstruction):
        return _arc_start_or_sweep_free(entity.underlying, sketch)
    if not isinstance(entity, SketchArc):
        return False
    if sketch is None:
        return True
    start = getattr(entity, 'start', None)
    end = getattr(entity, 'end', None)
    if start is None or end is None:
        return True
    return not (
        _point_mentioned_by_user(sketch, start)
        and _point_mentioned_by_user(sketch, end)
    )


def _unknown_arcs(sketch, *, leftover: bool) -> list:
    """Arcs ``entity_dof`` would paint ``UNKNOWN``.

    Splines, polylines, and ``SketchCurve`` are not counted. An arc
    is UNKNOWN only when modelled leftover is 0 and start or sweep
    is still free.
    """
    if not leftover:
        return []
    found = []
    for entity in getattr(sketch, 'entities', ()) or ():
        if (
            _angles_unmodelled(entity, sketch)
            and _arc_start_or_sweep_free(entity, sketch)
        ):
            found.append(entity)
    return found


def _constraint_candidates(expr) -> tuple[list, set[str]]:
    """Entities a constraint touches, and the ids it names directly.

    A line contributes its endpoints and a circle, arc, or ellipse
    contributes its center, so a horizontal row can flag the line and
    both endpoints. A second line that merely shares a point is not
    touched. Direct ids are the entities written on the constraint;
    a vanishing Jacobian row still flags those.
    """
    from kenforma.sketch._base import SketchEntity
    from kenforma.sketch._entities_curve import (
        SketchCircle, SketchConstruction, SketchEllipse,
    )
    from kenforma.sketch._entities_geom import SketchArc, SketchLine
    from kenforma.sketch._style_spline import SketchStyleSpline

    found: list = []
    seen: set[int] = set()
    direct: set[str] = set()

    def add(entity, *, direct_ref: bool) -> None:
        if not isinstance(entity, SketchEntity):
            return
        if direct_ref:
            direct.add(entity.id)
        if id(entity) in seen:
            return
        seen.add(id(entity))
        found.append(entity)
        if isinstance(entity, SketchConstruction):
            add(entity.underlying, direct_ref=False)
        if isinstance(entity, SketchLine):
            add(entity.start, direct_ref=False)
            add(entity.end, direct_ref=False)
        elif isinstance(entity, (SketchCircle, SketchEllipse)):
            add(entity.center, direct_ref=False)
        elif isinstance(entity, SketchArc):
            add(entity.center, direct_ref=False)
            add(entity.start, direct_ref=False)
            add(entity.end, direct_ref=False)
        elif isinstance(entity, SketchStyleSpline):
            for point in entity.control_points:
                add(point, direct_ref=False)

    def walk(value, *, direct_ref: bool) -> None:
        if isinstance(value, SketchEntity):
            add(value, direct_ref=direct_ref)
            return
        if isinstance(value, dict):
            for item in value.values():
                walk(item, direct_ref=direct_ref)
        elif isinstance(value, (list, tuple, set, frozenset)):
            for item in value:
                walk(item, direct_ref=direct_ref)

    walk(getattr(expr, 'lhs', None), direct_ref=True)
    walk(getattr(expr, 'rhs', None), direct_ref=True)
    walk(getattr(expr, 'params', None), direct_ref=True)
    return found, direct


def _support_columns(row: np.ndarray) -> set[int]:
    """Columns a Jacobian row actually moves. Zeros are not a touch."""
    if row.size == 0:
        return set()
    peak = float(np.max(np.abs(row)))
    if not np.isfinite(peak) or peak == 0.0:
        return set()
    cutoff = max(1e-12, peak * 1e-8)
    return {int(col) for col, value in enumerate(row) if abs(float(value)) > cutoff}


# A scale factor smaller than this (metres) is replaced by 1 m.
_SCALE_FLOOR_M = 1e-15


def _geom(entity):
    """Unwrap construction wrappers. Other values pass through."""
    from kenforma.sketch._entities_curve import SketchConstruction
    seen: set[int] = set()
    current = entity
    while isinstance(current, SketchConstruction) and id(current) not in seen:
        seen.add(id(current))
        current = current.underlying
    return current


def _is_line(entity) -> bool:
    from kenforma.sketch._entities_geom import SketchLine
    return isinstance(_geom(entity), SketchLine)


def _is_circle_like(entity) -> bool:
    from kenforma.sketch._entities_curve import SketchCircle
    from kenforma.sketch._entities_geom import SketchArc
    return isinstance(_geom(entity), (SketchCircle, SketchArc))


def _is_point(entity) -> bool:
    from kenforma.sketch._entities_geom import SketchPoint
    return isinstance(_geom(entity), SketchPoint)


def _length_factor(length: float) -> float:
    """``|length|`` in metres, or 1 m when the factor is about 0."""
    if not math.isfinite(length) or abs(length) < _SCALE_FLOOR_M:
        return 1.0
    return abs(float(length))


def _inv_two(length: float) -> float:
    """``1 / (2 · t)`` with a vanished ``t`` replaced by 1 m."""
    return 1.0 / (2.0 * _length_factor(length))


def _quantity_metres(value) -> Optional[float]:
    """SI metres of a length Quantity, or None."""
    if value is None:
        return None
    if getattr(value, 'is_part_property', False):
        resolve = getattr(value, 'resolve_for', None)
        if not callable(resolve):
            return None
        try:
            value = resolve('length')
        except (TypeError, ValueError):
            return None
    if not hasattr(value, 'to'):
        return None
    try:
        from kenforma.units import meter
        number = float(value.to(meter).magnitude)
    except (TypeError, ValueError, AttributeError):
        return None
    if not math.isfinite(number):
        return None
    return number


def _line_length(entity) -> float:
    geom = _geom(entity)
    length = getattr(geom, 'length', None)
    if length is None:
        return 0.0
    return float(length)


def _radius_of(entity) -> float:
    geom = _geom(entity)
    radius = getattr(geom, 'radius', None)
    if radius is None:
        return 0.0
    return float(radius)


def _entity_name(entity) -> Optional[str]:
    geom = _geom(entity)
    name = getattr(geom, 'name', None)
    if isinstance(name, str):
        return name
    return None


def _scales_for_rows(exprs: list) -> list[float]:
    """One scale per residual row, in row order.

    Consecutive rows of the same constraint object are that
    constraint's rows, in the order ``ConstraintBuilder`` emits
    them. :meth:`ConstraintSolver._labeled_residuals` is the path
    ``entity_dof`` uses, and it passes the original build index
    so a trivial row dropped before this list does not renumber
    the survivor. Inside's linear hinge is therefore scaled
    before its squared row.
    """
    scales: list[float] = []
    index = 0
    while index < len(exprs):
        expr = exprs[index]
        end = index + 1
        while end < len(exprs) and exprs[end] is expr:
            end += 1
        count = end - index
        for row in range(count):
            scales.append(_row_scale(expr, row))
        index = end
    return scales


def _row_scale(expr, row: int) -> float:
    """Metre scale of one residual row. See the DOF spec's scale table."""
    kind = expr.kind
    if kind in (
        'coincident', 'merge', 'horizontal', 'vertical', 'radius',
        'fixed_point', 'pierce',
        'midpoint', 'concentric', 'horizontally_symmetric',
        'vertically_symmetric', 'length_difference',
        'equal_curve_length', 'curvature', 'centered',
        'above', 'left_of', 'arc_end_angle', 'on_parabola',
    ):
        return 1.0
    if kind == 'arc_equal_radius':
        return _inv_two(_radius_of(expr.lhs))
    if kind in ('length', 'path_length', 'arc_length'):
        target = _quantity_metres(expr.rhs)
        if target is None:
            target = _quantity_metres(expr.value)
        return _inv_two(0.0 if target is None else target)
    if kind == 'distance':
        # TODO(#2688): point-line and along-line distance forms are
        # not this point-point scale. Whichever of this change and
        # #2688 merges second applies the scale for those forms.
        target = _quantity_metres(expr.value)
        return _inv_two(0.0 if target is None else target)
    if kind == 'equal':
        if _is_circle_like(expr.lhs) and _is_circle_like(expr.rhs):
            return 1.0
        return _inv_two(_line_length(expr.lhs))
    if kind == 'length_ratio':
        return _inv_two(_line_length(expr.lhs))
    if kind == 'tangent':
        if _is_circle_like(expr.lhs) and _is_circle_like(expr.rhs):
            return _inv_two(_radius_of(expr.lhs) + _radius_of(expr.rhs))
        radius = _radius_of(expr.lhs) or _radius_of(expr.rhs)
        return _inv_two(radius)
    if kind == 'inside':
        if row == 0:
            return 1.0
        clearance = _quantity_metres(expr.value) or 0.0
        target = _radius_of(expr.rhs) - _radius_of(expr.lhs) - clearance
        return _inv_two(target)
    if kind == 'taller':
        if _is_line(expr.lhs) and _is_line(expr.rhs):
            delta = _quantity_metres(expr.value) or 0.0
            if delta == 0.0:
                return _inv_two(_line_length(expr.lhs))
        return 1.0
    if kind == 'angle':
        if _is_line(expr.rhs):
            return _inv_two(_line_length(expr.lhs))
        return 1.0
    if kind in ('parallel', 'perpendicular'):
        return _inv_two(_line_length(expr.lhs))
    if kind == 'symmetric':
        about = (getattr(expr, 'params', None) or {}).get('about')
        return _inv_two(_line_length(about) if about is not None else 0.0)
    if kind == 'on_curve':
        if _is_line(expr.rhs):
            return _inv_two(_line_length(expr.rhs))
        if _is_circle_like(expr.rhs):
            return _inv_two(_radius_of(expr.rhs))
        # Parametric, explicit, and the implicit ``g(px/s, py/s)``
        # row. The implicit row is left at 1; this unit does not
        # assign it a scale.
        return 1.0
    if kind == 'equal_point_line_distance':
        params = getattr(expr, 'params', None) or {}
        return 1.0 / (
            _length_factor(_line_length(expr.rhs))
            * _length_factor(_line_length(params.get('line_b')))
        )
    if kind == 'equal_angle':
        params = getattr(expr, 'params', None) or {}
        return 1.0 / (
            _length_factor(_line_length(expr.lhs))
            * _length_factor(_line_length(expr.rhs))
            * _length_factor(_line_length(params.get('a2')))
        )
    return 1.0


def _bbox_diagonal(sketch) -> float:
    """Axis-aligned diagonal of the sketch points, in metres.

    The origin is a corner. A lone ``distance(sk.origin, P)``
    then has diagonal |P| instead of collapsing to zero, so
    the repolish cap is 1e-3 × |P| rather than the 1e-9 m
    floor (#3298 S2).
    """
    from kenforma.sketch._entities_geom import SketchPoint
    xs: list[float] = []
    ys: list[float] = []
    for entity in sketch.entities:
        if not isinstance(entity, SketchPoint):
            continue
        xs.append(float(entity.x))
        ys.append(float(entity.y))
    if not xs:
        return 0.0
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _bbox_diagonal_excluding_origin(sketch) -> float:
    """``_bbox_diagonal`` without the origin, for ``_tau``.

    A sketch drawn a kilometre from the origin must keep the
    diagonal of its own points, or a micrometre conflict is
    read as redundant.
    """
    from kenforma.sketch._entities_geom import SketchPoint
    origin = getattr(sketch, 'origin', None)
    xs: list[float] = []
    ys: list[float] = []
    for entity in sketch.entities:
        if not isinstance(entity, SketchPoint):
            continue
        if origin is not None and entity is origin:
            continue
        if getattr(entity, 'name', None) == 'origin':
            continue
        xs.append(float(entity.x))
        ys.append(float(entity.y))
    if not xs:
        return 0.0
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _tau(sketch) -> float:
    """``max(1e-9 m, 1e-9 × bounding-box diagonal)``.

    Uses the entity box without the origin so a kilometre
    offset does not inflate τ.
    """
    return max(1e-9, 1e-9 * _bbox_diagonal_excluding_origin(sketch))


def _relative_cutoff(matrix: np.ndarray) -> float:
    """``S.max() * max(m, n) * eps``, the cut ``_factor_jacobian`` uses.

    Empty or non-finite input is 0. The singular values are the
    scaled Jacobian's, so the findings rank and the status rank
    share one rule.
    """
    if matrix.size == 0 or not np.isfinite(matrix).all():
        return 0.0
    singular = np.linalg.svd(matrix, compute_uv=False)
    if singular.size == 0 or not np.isfinite(singular).all() or singular.max() == 0.0:
        return 0.0
    m, n = matrix.shape
    return float(singular.max() * max(m, n) * np.finfo(float).eps)


class _RowBasis:
    """Incremental QR of accepted scaled rows.

    Columns of ``q`` are an orthonormal basis of the row space.
    A new row is independent when the norm of its component
    orthogonal to ``q`` exceeds the relative cutoff.
    """

    def __init__(self, n_cols: int, tol: float):
        self.n = int(n_cols)
        self.tol = float(tol)
        self.q = np.zeros((self.n, 0), dtype=float)
        self.indices: list[int] = []

    def try_add(self, row: np.ndarray, index: int) -> bool:
        if row.shape != (self.n,) or not np.isfinite(row).all():
            return False
        vector = np.array(row, dtype=float, copy=True)
        if self.q.shape[1]:
            vector -= self.q @ (self.q.T @ vector)
            vector -= self.q @ (self.q.T @ vector)
        norm = float(np.linalg.norm(vector))
        if not math.isfinite(norm) or not norm > self.tol:
            return False
        column = (vector / norm).reshape(self.n, 1)
        if self.q.shape[1] == 0:
            self.q = column
        else:
            self.q = np.concatenate([self.q, column], axis=1)
        self.indices.append(int(index))
        return True


def _nullspace_norm(
    block: np.ndarray,
    residual: np.ndarray,
    tol: float,
) -> float:
    """‖Ũ₀ᵀ r‖ for one block, at the same relative cutoff as status."""
    if block.size == 0:
        return float(np.linalg.norm(residual))
    if not np.isfinite(block).all() or not np.isfinite(residual).all():
        return float('inf')
    u, singular, _vt = np.linalg.svd(block, full_matrices=False)
    if singular.size == 0 or not np.isfinite(singular).all() or singular.max() == 0.0:
        return float(np.linalg.norm(residual))
    cutoff = tol if tol > 0.0 else float(
        singular.max() * max(block.shape) * np.finfo(float).eps
    )
    rank = int(np.sum(singular > cutoff))
    if rank <= 0:
        return float(np.linalg.norm(residual))
    # Economy ``U`` has ``min(m, n)`` columns. Full column rank on a
    # tall block still leaves a left nullspace of dimension
    # ``m - rank``. Zero is correct only when the block has full
    # row rank, so the column space is all of R^m.
    if rank >= block.shape[0]:
        return 0.0
    coeff = u[:, :rank].T @ residual
    return float(np.linalg.norm(residual - u[:, :rank] @ coeff))


def _base_label(expr) -> str:
    """``kind(name,name)`` with no spaces. Values are not in this label."""
    names: list[str] = []

    def take(entity) -> None:
        if isinstance(entity, (list, tuple, set, frozenset)):
            for item in entity:
                take(item)
            return
        name = _entity_name(entity)
        if name is not None:
            names.append(name)

    take(expr.lhs)
    take(expr.rhs)
    params = getattr(expr, 'params', None) or {}
    for key in sorted(params):
        take(params[key])
    if not names:
        return str(expr.kind)
    return f"{expr.kind}({','.join(names)})"


def _value_text(expr) -> Optional[str]:
    """Pint compact form of the constraint value, when it has one."""
    value = getattr(expr, 'value', None)
    if value is None or not hasattr(value, 'to'):
        return None
    try:
        return format(value, '~')
    except (TypeError, ValueError):
        return None


def _labels_for(exprs: list) -> list[str]:
    """Append `` == {value}`` only when two findings share a base label."""
    bases = [_base_label(expr) for expr in exprs]
    counts = Counter(bases)
    labels: list[str] = []
    for expr, base in zip(exprs, bases):
        if counts[base] > 1:
            text = _value_text(expr)
            if text is not None:
                labels.append(f'{base} == {text}')
                continue
        labels.append(base)
    return labels


def _dependency_findings(
    sketch,
    active: list,
    jacobian: np.ndarray,
    row_values: np.ndarray,
    row_scales: np.ndarray,
    *,
    should_stop=None,
) -> tuple:
    """Greedy later-constraint split. One finding per constraint.

    Rows are scaled first. A row is independent when its component
    orthogonal to the accepted rows exceeds the relative cutoff
    ``_factor_jacobian`` uses on that scaled matrix. A constraint is
    later when any of its rows fails that test. Rows that do pass
    stay in the basis, so a partly dependent coincident does not
    drop the direction a later distance conflicts with.

    The code is ‖Ũ₀ᵀ (D r)‖ of the constraint against the independent
    rows registered before it, compared with τ. Strict ``>`` is
    conflicting. ``should_stop`` is checked before the cutoff SVD
    and before each constraint. This is not a smallest suffix.
    """
    groups: list[tuple] = []
    for index, (expr, _residual) in enumerate(active):
        if groups and groups[-1][0] is expr:
            groups[-1][1].append(index)
        else:
            groups.append((expr, [index]))

    scales = np.asarray(row_scales, dtype=float).reshape(-1)
    scaled = np.asarray(jacobian, dtype=float) * scales[:, None]
    scaled_residual = np.asarray(row_values, dtype=float).reshape(-1) * scales
    if should_stop is not None and should_stop():
        raise DiagnosisStopped(0, findings=(), constraints_processed=0)
    tol = _relative_cutoff(scaled)
    n_cols = scaled.shape[1] if scaled.ndim == 2 else 0
    basis = _RowBasis(n_cols, tol)
    later: list[tuple] = []
    rows_seen = 0
    constraints_done = 0
    for expr, rows in groups:
        if should_stop is not None and should_stop():
            raise DiagnosisStopped(
                rows_seen,
                findings=_findings_from_later(sketch, later),
                constraints_processed=constraints_done,
            )
        before = len(basis.indices)
        rejected = False
        for row_index in rows:
            if not basis.try_add(scaled[row_index], row_index):
                rejected = True
        if rejected:
            prior = basis.indices[:before]
            block_index = np.asarray(prior + list(rows), dtype=int)
            norm = _nullspace_norm(
                scaled[block_index], scaled_residual[block_index], tol,
            )
            later.append((expr, norm))
        rows_seen += len(rows)
        constraints_done += 1

    return _findings_from_later(sketch, later)


def _findings_from_later(sketch, later: list) -> tuple:
    """One finding per later constraint, in registration order."""
    if not later:
        return ()
    tau = _tau(sketch)
    labels = _labels_for([expr for expr, _norm in later])
    findings = []
    for (expr, norm), label in zip(later, labels):
        code = 'conflicting' if norm > tau else 'redundant'
        findings.append(EntityDofFinding(
            code=code, label=label, origin=getattr(expr, 'origin', None),
        ))
    return tuple(findings)


def _stamp_provisional(findings, provisional: bool) -> tuple:
    """Copy ``provisional`` onto every finding. The report flag matches."""
    if not provisional:
        return tuple(findings)
    return tuple(replace(finding, provisional=True) for finding in findings)


def _constraints_in_prefix(labeled, n_rows: int) -> int:
    """How many constraints own the first ``n_rows`` residual rows."""
    count = 0
    previous = None
    for expr, _residual, _index in list(labeled)[:max(0, int(n_rows))]:
        if expr is previous:
            continue
        count += 1
        previous = expr
    return count


def _active_constraint_count(active: list) -> int:
    count = 0
    previous = None
    for expr, _residual in active:
        if expr is previous:
            continue
        count += 1
        previous = expr
    return count


def _incomplete_entity_report(
    entities,
    *,
    provisional: bool,
    constraints_processed: int,
    n_free: int = 0,
    findings=(),
) -> EntityDofReport:
    """A stop before the Jacobian can be ranked."""
    unknown = {
        entity.id: EntityDof(dof=0, state=ConstraintSystemStatus.UNKNOWN)
        for entity in entities
    }
    status = diagnose_constraint_status(n_free, 0, rank=-1)
    return EntityDofReport(
        by_id=unknown,
        total_dof=-1,
        status=status,
        findings=_stamp_provisional(findings, provisional),
        provisional=provisional,
        complete=False,
        constraints_processed=int(constraints_processed),
    )


def _entity_dof_report(
    entities,
    active: list,
    jacobian: np.ndarray,
    n_free: int,
    free_names: list[str],
    *,
    sketch=None,
    row_values=None,
    row_scales=None,
    should_stop=None,
    provisional: bool = False,
) -> EntityDofReport:
    """Project one SVD of ``jacobian`` onto each entity.

    ``J`` is the residual Jacobian at the diagnosis point. Rank,
    ``N``, and ``U[:, rank:]`` come from that single factorisation.
    A row whose left-nullspace weight exceeds the absolute tolerance
    flags every entity it touches as over-defined. Both codes paint
    ``OVERCONSTRAINED``. The conflicting / redundant split is
    ``findings``, from the incremental rank test on the scaled
    Jacobian, and only when ``sketch``, ``row_values``, and
    ``row_scales`` are passed. ``should_stop`` is checked inside
    that walk.
    """
    factor = _factor_jacobian(jacobian)
    rank = factor.rank
    if rank < 0:
        status = diagnose_constraint_status(n_free, jacobian.shape[0], rank=rank)
        # Same ``dof`` sentinel as an entity with no solver columns.
        unknown = {
            entity.id: EntityDof(dof=0, state=ConstraintSystemStatus.UNKNOWN)
            for entity in entities
        }
        return EntityDofReport(
            by_id=unknown, total_dof=-1, status=status, findings=(),
            provisional=provisional, complete=True,
            constraints_processed=0,
        )

    column_of = {name: index for index, name in enumerate(free_names)}

    def columns_of(entity) -> Optional[list[int]]:
        names = _parameter_names(entity)
        if names is None:
            return None
        cols: list[int] = []
        seen: set[int] = set()
        for name in names:
            col = column_of.get(name)
            if col is None or col in seen:
                continue
            seen.add(col)
            cols.append(col)
        return cols

    over: set[str] = set()
    for row in _redundant_row_indices(factor.left_nullspace):
        expr = active[row][0]
        candidates, direct_ids = _constraint_candidates(expr)
        support = _support_columns(jacobian[row])
        for entity in candidates:
            cols = columns_of(entity)
            if cols is None:
                continue
            if set(cols) & support:
                over.add(entity.id)
            elif entity.id in direct_ids:
                # The row may keep support on the other operand
                # after the solve (#2825 collinear at the solved
                # point). Direct ids are still the entities the
                # constraint names.
                over.add(entity.id)

    by_id: dict[str, EntityDof] = {}
    for entity in entities:
        cols = columns_of(entity)
        if cols is None:
            by_id[entity.id] = EntityDof(
                dof=0, state=ConstraintSystemStatus.UNKNOWN,
            )
            continue
        dof = _projected_nullspace_rank(factor.nullspace, cols)
        if entity.id in over:
            state = ConstraintSystemStatus.OVERCONSTRAINED
        elif dof > 0:
            state = ConstraintSystemStatus.UNDERCONSTRAINED
        elif (
            _angles_unmodelled(entity, sketch)
            and _arc_start_or_sweep_free(entity, sketch)
        ):
            # Centre and radius are fixed. Start angle and sweep are
            # still free, so this is not fully defined.
            state = ConstraintSystemStatus.UNKNOWN
        else:
            state = ConstraintSystemStatus.WELL_CONSTRAINED
        by_id[entity.id] = EntityDof(dof=dof, state=state)

    status = diagnose_constraint_status(
        n_free, jacobian.shape[0], rank=rank,
    )
    findings = ()
    processed = _active_constraint_count(active)
    complete = True
    if sketch is not None and row_values is not None and row_scales is not None:
        try:
            findings = _dependency_findings(
                sketch, active, jacobian,
                np.asarray(row_values, dtype=float),
                np.asarray(row_scales, dtype=float),
                should_stop=should_stop,
            )
        except DiagnosisStopped as stopped:
            findings = stopped.findings
            processed = stopped.constraints_processed
            complete = False
    findings = _stamp_provisional(findings, provisional)
    return EntityDofReport(
        by_id=by_id, total_dof=n_free - rank, status=status,
        findings=findings, provisional=provisional, complete=complete,
        constraints_processed=processed,
    )
