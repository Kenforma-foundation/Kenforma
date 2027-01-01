"""Closed-loop AI engineering design-loop pipeline (``kenforma.optimize.design_loop``).

Connects parameterized ``.kenforma`` builds (``Part.param``), sketch/feature
diagnostics, assembly ``sparse_se3`` solving, and C++20/OpenMP AABB clash
screening into a deterministic JSON-serializable optimization loop.

Zero eager OCC, PyQt6, JAX, or PyTorch imports at module load.
"""

from __future__ import annotations

import json
import math
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Sequence

import numpy as np


@dataclass(frozen=True)
class DesignConstraint:
    """Scalar inequality/equality constraint on a design-loop evaluation.

    ``metric`` may be a built-in context key (``'clash_count'``, ``'mass_kg'``,
    ``'volume_mm3'``, ``'bbox_max_mm'``, ``'error_count'``) or a callable
    ``fn(ctx: dict[str, Any]) -> float``.
    """

    name: str
    metric: str | Callable[[dict[str, Any]], float]
    kind: str = 'le'  # 'le' (val <= limit), 'ge' (val >= limit), 'eq' (val == limit)
    limit: float = 0.0
    weight: float = 1e4

    def violation(self, ctx: dict[str, Any]) -> float:
        val = float(self.metric(ctx)) if callable(self.metric) else float(ctx.get(self.metric, 0.0))
        if not math.isfinite(val):
            return 1e6
        if self.kind == 'le':
            return max(0.0, val - float(self.limit))
        if self.kind == 'ge':
            return max(0.0, float(self.limit) - val)
        if self.kind == 'eq':
            return abs(val - float(self.limit))
        raise ValueError(f'Unsupported constraint kind: {self.kind!r}')


@dataclass
class DesignLoopResult:
    """JSON-serializable summary of a closed-loop parametric design run."""

    source_path: str
    method: str
    best_params: dict[str, float]
    best_objective: float
    feasible: bool
    clash_count: int
    n_evals: int
    wall_ms: float
    history: list[dict[str, Any]] = field(default_factory=list)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            'source_path': self.source_path,
            'method': self.method,
            'best_params': {str(k): float(v) for k, v in self.best_params.items()},
            'best_objective': float(self.best_objective),
            'feasible': bool(self.feasible),
            'clash_count': int(self.clash_count),
            'n_evals': int(self.n_evals),
            'wall_ms': float(self.wall_ms),
            'history': list(self.history),
            'diagnostics': list(self.diagnostics),
        }


def _polygon_area_m2(pts: Sequence[tuple[float, float]]) -> float:
    n = len(pts)
    if n < 3:
        return 0.0
    acc = 0.0
    for i in range(n):
        x0, y0 = float(pts[i][0]), float(pts[i][1])
        x1, y1 = float(pts[(i + 1) % n][0]), float(pts[(i + 1) % n][1])
        acc += x0 * y1 - x1 * y0
    return 0.5 * abs(acc)


def _sketch_profile_area_m2(sk: Any) -> float:
    area = 0.0
    for poly in getattr(sk, '_polylines', {}).values():
        pts = getattr(poly, 'points', None) or ()
        xy = [(float(p.x), float(p.y)) for p in pts if hasattr(p, 'x') and hasattr(p, 'y')]
        area += _polygon_area_m2(xy)
    for circ in getattr(sk, '_circles', {}).values():
        r = float(getattr(circ, 'radius', 0.0))
        if r > 0.0:
            area += math.pi * r * r
    return area


def _estimate_part_volume_mm3(part: Any) -> float:
    """Fast pure-Python analytic volume proxy (mm^3) with zero OCC imports."""
    if part is None:
        return 0.0
    sketches = getattr(part, '_sketches', None) or {}
    vol_m3 = 0.0
    used_features = False
    for feat in getattr(part, 'active_features', None) or getattr(part, 'features', None) or ():
        kind = str(getattr(feat, 'kind', ''))
        params = getattr(feat, 'params', None) or {}
        if kind in ('extrude', 'cut_extrude'):
            depth = abs(float(params.get('depth_si', 0.0)))
            sk = params.get('sketch')
            if isinstance(sk, str):
                sk = sketches.get(sk)
            area = _sketch_profile_area_m2(sk) if sk is not None else 0.0
            if area > 0.0 and depth > 0.0:
                used_features = True
                vol_m3 += (area * depth) if kind == 'extrude' else -(area * depth)
        elif kind == 'hole':
            dia = abs(float(params.get('diameter_si', 0.0)))
            depth = abs(float(params.get('depth_si', 0.0)))
            if dia > 0.0 and depth > 0.0:
                used_features = True
                vol_m3 -= math.pi * (0.5 * dia) ** 2 * depth
    if used_features and vol_m3 > 0.0:
        return vol_m3 * 1e9
    if hasattr(part, 'bbox_si'):
        bb = part.bbox_si()
        if bb is not None and len(bb) == 2:
            dx = max(0.0, float(bb[1][0]) - float(bb[0][0]))
            dy = max(0.0, float(bb[1][1]) - float(bb[0][1]))
            dz = max(0.0, float(bb[1][2]) - float(bb[0][2]))
            return dx * dy * dz * 1e9
    return 0.0


def _part_density_kg_m3(part: Any) -> float:
    mat = getattr(part, 'material', None)
    density = getattr(mat, 'density', None)
    if density is not None:
        try:
            return float(density)
        except (TypeError, ValueError):
            pass
    return 2700.0  # Aluminum 6061-T6 default


def _instance_world_aabb(inst: Any) -> Optional[tuple[np.ndarray, np.ndarray]]:
    part = getattr(inst, 'part', None)
    if part is None or not hasattr(part, 'bbox_si'):
        return None
    bb = part.bbox_si()
    if bb is None or len(bb) != 2:
        return None
    lo = np.asarray(bb[0], dtype=np.float64)
    hi = np.asarray(bb[1], dtype=np.float64)
    corners = np.array(
        [[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])],
        dtype=np.float64,
    )
    xform = getattr(inst, 'transform', None)
    if xform is not None:
        T = np.asarray(xform, dtype=np.float64)
        if T.shape == (4, 4):
            corners = corners @ T[:3, :3].T + T[:3, 3]
    return corners.min(axis=0), corners.max(axis=0)


def _assembly_aabb_clash_count(assembly: Any) -> int:
    """Count overlapping instance AABB pairs via C++20/OpenMP broadphase or NumPy fallback."""
    if assembly is None:
        return 0
    instances = list(getattr(assembly, 'instances', ()) or ())
    if len(instances) < 2:
        return 0
    mins_list: list[np.ndarray] = []
    maxs_list: list[np.ndarray] = []
    for inst in instances:
        if not getattr(inst, 'visible', True):
            continue
        box = _instance_world_aabb(inst)
        if box is not None:
            mins_list.append(box[0])
            maxs_list.append(box[1])
    n = len(mins_list)
    if n < 2:
        return 0
    mins = np.ascontiguousarray(np.vstack(mins_list), dtype=np.float64)
    maxs = np.ascontiguousarray(np.vstack(maxs_list), dtype=np.float64)
    try:
        from kenforma._native import aabb_overlap_pairs_native
        pairs = aabb_overlap_pairs_native(mins, maxs, margin=0.0)
        if pairs is not None:
            return int(len(pairs))
    except Exception:
        pass
    # Pure-NumPy vectorized fallback (strict interior overlap: min_i < max_j and min_j < max_i)
    overlap = np.all(mins[:, None, :] < maxs[None, :, :], axis=2) & np.all(
        mins[None, :, :] < maxs[:, None, :], axis=2,
    )
    iu, ju = np.triu_indices(n, k=1)
    return int(np.count_nonzero(overlap[iu, ju]))


def _discover_param_units(source_path: Path) -> dict[str, Any]:
    """Run one baseline build to discover Pint Quantity units of declared Part.param entries."""
    from kenforma.runner import KenformaRunner

    units_map: dict[str, Any] = {}
    try:
        res = KenformaRunner().run(str(source_path))
    except Exception:
        return units_map
    parts: list[Any] = []
    if getattr(res, 'part', None) is not None:
        parts.append(res.part)
    ns = getattr(res, 'namespace', None)
    if isinstance(ns, dict):
        for val in ns.values():
            if hasattr(val, 'design_params') and callable(val.design_params):
                parts.append(val)
    for part in parts:
        try:
            dparams = part.design_params()
        except Exception:
            continue
        for name, dp in (dparams or {}).items():
            default = getattr(dp, 'default', None)
            if hasattr(default, 'units') and hasattr(default, 'magnitude'):
                units_map[str(name)] = default.units
    return units_map


def _wrap_params_with_units(params: dict[str, float], param_units: dict[str, Any]) -> dict[str, Any]:
    if not param_units:
        return dict(params)
    from kenforma.units import Q_

    return {
        k: (Q_(float(v), param_units[k]) if k in param_units else float(v))
        for k, v in params.items()
    }


def _evaluate_candidate(
    source_path: Path,
    params: dict[str, float],
    *,
    param_units: dict[str, Any],
    objective: str | Callable[[dict[str, Any]], float],
    constraints: Sequence[DesignConstraint],
    check_clashes: bool,
    solve_assembly: bool,
) -> dict[str, Any]:
    from kenforma.runner import KenformaRunner

    runner_params = _wrap_params_with_units(params, param_units)
    res = KenformaRunner().run(str(source_path), params=runner_params)
    errors: list[str] = list(getattr(res, 'errors', None) or ())
    warnings: list[str] = list(getattr(res, 'warnings', None) or ())

    part = getattr(res, 'part', None)
    assembly = getattr(res, 'assembly', None)
    if assembly is None and isinstance(getattr(res, 'namespace', None), dict):
        ns = res.namespace
        for cand_key in ('assembly', 'asm'):
            cand = ns.get(cand_key)
            if cand is not None and hasattr(cand, 'instances'):
                assembly = cand
                break

    clash_count = 0
    if assembly is not None:
        if solve_assembly and getattr(assembly, 'mates', None):
            try:
                assembly.solve(backend='sparse_se3')
            except Exception as exc:
                errors.append(f'assembly.solve failed: {exc}')
        if check_clashes:
            clash_count = _assembly_aabb_clash_count(assembly)

    if part is not None:
        vol_mm3 = _estimate_part_volume_mm3(part)
        mass_kg = (vol_mm3 * 1e-9) * _part_density_kg_m3(part)
        bb = part.bbox_si() if hasattr(part, 'bbox_si') else None
    elif assembly is not None:
        vol_mm3 = sum(_estimate_part_volume_mm3(getattr(i, 'part', None)) for i in (assembly.instances or ()))
        mass_kg = sum(
            (_estimate_part_volume_mm3(getattr(i, 'part', None)) * 1e-9)
            * _part_density_kg_m3(getattr(i, 'part', None))
            for i in (assembly.instances or ())
        )
        bb = None
    else:
        vol_mm3 = 0.0
        mass_kg = 0.0
        bb = None

    bbox_max_mm = 0.0
    bbox_vol_mm3 = 0.0
    if bb is not None and len(bb) == 2:
        dims = [max(0.0, (float(bb[1][k]) - float(bb[0][k])) * 1000.0) for k in range(3)]
        bbox_max_mm = max(dims)
        bbox_vol_mm3 = dims[0] * dims[1] * dims[2]

    ctx: dict[str, Any] = {
        'params': dict(params),
        'part': part,
        'assembly': assembly,
        'result': res,
        'volume_mm3': float(vol_mm3),
        'bbox_volume_mm3': float(bbox_vol_mm3),
        'bbox_max_mm': float(bbox_max_mm),
        'mass_kg': float(mass_kg),
        'clash_count': int(clash_count),
        'error_count': len(errors),
        'warning_count': len(warnings),
    }

    if not getattr(res, 'success', False) or errors:
        raw_obj = 1e9
        feasible = False
        penalty = 1e9 + 1e6 * len(errors)
    else:
        raw_obj = float(objective(ctx)) if callable(objective) else float(ctx.get(str(objective), mass_kg))
        if not math.isfinite(raw_obj):
            raw_obj = 1e9
        penalty = 0.0
        feasible = True
        if assembly is not None and check_clashes and clash_count > 0:
            feasible = False
            penalty += 1e4 * float(clash_count)
        for con in constraints:
            viol = con.violation(ctx)
            if viol > 1e-9:
                feasible = False
                penalty += float(con.weight) * viol

    return {
        'params': {str(k): float(v) for k, v in params.items()},
        'objective': float(raw_obj),
        'penalized': float(raw_obj + penalty),
        'feasible': bool(feasible),
        'clash_count': int(clash_count),
        'volume_mm3': float(vol_mm3),
        'mass_kg': float(mass_kg),
        'errors': errors,
        'warnings': warnings,
    }


def run_design_loop(
    source_path: str | Path,
    *,
    objective: str | Callable[[dict[str, Any]], float] = 'mass_kg',
    param_bounds: dict[str, tuple[float, float]],
    constraints: Optional[Sequence[DesignConstraint]] = None,
    max_evals: int = 24,
    method: str = 'nelder_mead',
    check_clashes: bool = True,
    solve_assembly: bool = True,
    workers: int = 1,
    out_json: Optional[str | Path] = None,
) -> DesignLoopResult:
    """Run a closed-loop parametric design optimization over a ``.kenforma`` file."""
    t0 = time.perf_counter()
    path = Path(source_path).resolve()
    if not path.is_file():
        raise FileNotFoundError(f'Design-loop source not found: {path}')
    if not param_bounds:
        raise ValueError('param_bounds must contain at least one parameter')

    keys = list(param_bounds.keys())
    lo = np.array([float(param_bounds[k][0]) for k in keys], dtype=np.float64)
    hi = np.array([float(param_bounds[k][1]) for k in keys], dtype=np.float64)
    if np.any(lo > hi):
        raise ValueError('Each parameter bound must satisfy lo <= hi')
    budget = max(1, int(max_evals))
    n_workers = max(1, int(workers))
    cons = list(constraints or ())
    param_units = _discover_param_units(path)

    history: list[dict[str, Any]] = []
    diagnostics: list[dict[str, Any]] = []

    def _record_result(rec: dict[str, Any]) -> float:
        rec['eval'] = len(history)
        history.append({
            'eval': rec['eval'],
            'params': rec['params'],
            'objective': rec['objective'],
            'feasible': rec['feasible'],
            'clash_count': rec['clash_count'],
            'volume_mm3': rec['volume_mm3'],
            'mass_kg': rec['mass_kg'],
        })
        if rec['errors'] or rec['warnings']:
            diagnostics.append({
                'eval': rec['eval'],
                'errors': rec['errors'],
                'warnings': rec['warnings'],
            })
        return float(rec['penalized'])

    def _run_one(pdict: dict[str, float]) -> dict[str, Any]:
        return _evaluate_candidate(
            path,
            pdict,
            param_units=param_units,
            objective=objective,
            constraints=cons,
            check_clashes=check_clashes,
            solve_assembly=solve_assembly,
        )

    def _eval_batch(vecs: Sequence[np.ndarray]) -> list[float]:
        if not vecs:
            return []
        pdicts = [
            {keys[i]: float(c[i]) for i in range(len(keys))}
            for c in (np.clip(np.asarray(v, dtype=np.float64), lo, hi) for v in vecs)
        ]
        if n_workers > 1 and len(pdicts) > 1:
            from concurrent.futures import ThreadPoolExecutor

            with ThreadPoolExecutor(max_workers=min(n_workers, len(pdicts))) as pool:
                recs = list(pool.map(_run_one, pdicts))
        else:
            recs = [_run_one(p) for p in pdicts]
        return [_record_result(rec) for rec in recs]

    def _eval_vec(vec: np.ndarray) -> float:
        return _eval_batch([vec])[0]

    x0 = 0.5 * (lo + hi)
    mode = str(method).strip().lower()
    if mode == 'grid':
        n_per = max(2, int(round(budget ** (1.0 / len(keys)))))
        axes = [np.linspace(lo[i], hi[i], n_per) for i in range(len(keys))]
        mesh = np.meshgrid(*axes, indexing='ij')
        pts = np.stack([m.ravel() for m in mesh], axis=1)
        _eval_batch([pts[idx_pt] for idx_pt in range(min(budget, len(pts)))])
    elif mode == 'coordinate':
        best_x = x0.copy()
        best_val = _eval_vec(best_x)
        step = 0.25 * (hi - lo)
        while len(history) < budget:
            probes: list[np.ndarray] = []
            for d in range(len(keys)):
                for sgn in (-1.0, 1.0):
                    if len(history) + len(probes) >= budget:
                        break
                    cand = best_x.copy()
                    cand[d] = np.clip(cand[d] + sgn * step[d], lo[d], hi[d])
                    probes.append(cand)
            if not probes:
                break
            vals = _eval_batch(probes)
            best_idx = int(np.argmin(vals))
            if vals[best_idx] < best_val:
                best_val = vals[best_idx]
                best_x = probes[best_idx].copy()
            else:
                step *= 0.5
                if float(np.max(step)) <= 1e-6:
                    break
    else:
        from scipy.optimize import minimize

        span = np.maximum(hi - lo, 1e-6)
        init_simplex = np.vstack([x0] + [np.clip(x0 + 0.25 * span[i] * np.eye(len(keys))[i], lo, hi) for i in range(len(keys))])
        minimize(
            _eval_vec,
            x0,
            method='Nelder-Mead',
            options={'initial_simplex': init_simplex, 'maxfev': budget, 'xatol': 1e-4, 'fatol': 1e-6},
        )

    feasible_recs = [h for h in history if h['feasible']]
    if feasible_recs:
        best = min(feasible_recs, key=lambda h: h['objective'])
    else:
        best = min(history, key=lambda h: (h['clash_count'], h['objective']))

    result = DesignLoopResult(
        source_path=str(path),
        method=mode,
        best_params=dict(best['params']),
        best_objective=float(best['objective']),
        feasible=bool(best['feasible']),
        clash_count=int(best['clash_count']),
        n_evals=len(history),
        wall_ms=round((time.perf_counter() - t0) * 1000.0, 3),
        history=history,
        diagnostics=diagnostics,
    )
    if out_json is not None:
        out_p = Path(out_json)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(result.as_dict(), indent=2), encoding='utf-8')
    return result


__all__ = ['DesignConstraint', 'DesignLoopResult', 'run_design_loop']
