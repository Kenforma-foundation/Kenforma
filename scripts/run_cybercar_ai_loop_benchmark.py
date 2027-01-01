#!/usr/bin/env python3
"""Closed-loop AI engineering & CyberCar subsystem benchmark runner.

Supports two modes:
- ``--mode part`` (default): runs ``kenforma.optimize.run_design_loop`` on a
  parameterized ``.kenforma`` part (default:
  ``docs/examples/ai_design_loop_suspension_bracket.kenforma``) with optional
  ``--export-step <path>`` and ``--render-png <dir>`` for the optimal candidate.
- ``--mode assembly``: loads an assembly ``.kenforma`` file, runs ``sparse_se3``
  mate solving, and runs the C++20/OpenMP AABB clash broadphase (with NumPy
  fallback), emitting a single clean JSON timing and count report.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from kenforma.optimize import DesignConstraint, run_design_loop
from kenforma.optimize.design_loop import (
    _discover_param_units,
    _instance_world_aabb,
    _wrap_params_with_units,
)

DEFAULT_SOURCE = REPO_ROOT / 'docs' / 'examples' / 'ai_design_loop_suspension_bracket.kenforma'


def _parse_bounds(raw_bounds: list[str]) -> dict[str, tuple[float, float]]:
    bounds: dict[str, tuple[float, float]] = {}
    for item in raw_bounds:
        name, span = item.split('=', 1)
        lo_s, hi_s = span.split(':', 1)
        bounds[name.strip()] = (float(lo_s), float(hi_s))
    return bounds


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding='utf-8')


def _find_assembly(run_result: Any) -> Any | None:
    assembly = getattr(run_result, 'assembly', None)
    if assembly is not None:
        return assembly
    ns = getattr(run_result, 'namespace', None)
    if isinstance(ns, dict):
        for key in ('assembly', 'asm'):
            cand = ns.get(key)
            if cand is not None and (hasattr(cand, 'instances') or hasattr(cand, 'subassemblies')):
                return cand
        for val in ns.values():
            if hasattr(val, 'instances') and hasattr(val, 'solve') and callable(val.solve):
                return val
    return None


def run_part_benchmark(
    source: Path,
    *,
    objective: str = 'mass_kg',
    bounds: dict[str, tuple[float, float]] | None = None,
    max_evals: int = 16,
    method: str = 'nelder_mead',
    workers: int = 1,
    min_volume_mm3: float | None = None,
    export_step_path: Path | None = None,
    render_png_dir: Path | None = None,
    out_json: Path | None = None,
) -> dict[str, Any]:
    """Run closed-loop part optimization and optional STEP export / PNG rendering."""
    eff_bounds = bounds or {
        'flange_thickness': (3.5, 10.0),
        'rib_height': (12.0, 30.0),
        'hole_spacing': (40.0, 65.0),
    }
    constraints: list[DesignConstraint] = []
    if min_volume_mm3 is not None:
        constraints.append(
            DesignConstraint('min_volume', 'volume_mm3', kind='ge', limit=float(min_volume_mm3)),
        )

    res = run_design_loop(
        source,
        objective=objective,
        param_bounds=eff_bounds,
        constraints=constraints,
        max_evals=max_evals,
        method=method,
        check_clashes=True,
        workers=workers,
    )
    payload: dict[str, Any] = {
        'mode': 'part',
        'workers': int(workers),
        **res.as_dict(),
    }

    if (export_step_path is not None or render_png_dir is not None) and res.best_params:
        from kenforma.runner import KenformaRunner

        param_units = _discover_param_units(source)
        wrapped = _wrap_params_with_units(res.best_params, param_units)
        best_run = KenformaRunner().run(str(source), params=wrapped)
        best_part = getattr(best_run, 'part', None)

        if export_step_path is not None:
            if best_part is None:
                payload['exported_step'] = {'ok': False, 'error': 'best candidate produced no Part'}
            else:
                from kenforma.export import export_step

                export_step_path.parent.mkdir(parents=True, exist_ok=True)
                exp_res = export_step(best_part, str(export_step_path))
                payload['exported_step'] = {
                    'ok': bool(getattr(exp_res, 'success', False)),
                    'path': str(export_step_path),
                    'errors': list(getattr(exp_res, 'errors', ()) or ()),
                }

        if render_png_dir is not None:
            if best_part is None:
                payload['rendered_pngs'] = {'ok': False, 'files': [], 'error': 'best candidate produced no Part'}
            else:
                from kenforma.render import render_annotated_views

                render_png_dir.mkdir(parents=True, exist_ok=True)
                png_by_view, _labels, bbox_mm, used_occ = render_annotated_views(best_part)
                written: list[str] = []
                for view_name, png_bytes in png_by_view.items():
                    out_file = render_png_dir / f'{view_name}.png'
                    out_file.write_bytes(png_bytes)
                    written.append(str(out_file))
                payload['rendered_pngs'] = {
                    'ok': True,
                    'used_occ': bool(used_occ),
                    'bbox_mm': bbox_mm,
                    'files': written,
                }

    if out_json is not None:
        _write_json(out_json, payload)
    return payload


def run_assembly_benchmark(
    source: Path,
    *,
    out_json: Path | None = None,
) -> dict[str, Any]:
    """Benchmark full assembly load, ``sparse_se3`` mate solve, and AABB clash broadphase."""
    from kenforma.assembly.subassembly import iter_subassemblies, iter_world_leaves
    from kenforma.runner import KenformaRunner

    t_total_start = time.perf_counter()
    errors: list[str] = []

    t_load_start = time.perf_counter()
    run_res = KenformaRunner().run(str(source))
    load_ms = (time.perf_counter() - t_load_start) * 1000.0

    errors.extend(list(getattr(run_res, 'errors', ()) or ()))
    assembly = _find_assembly(run_res)
    if assembly is None:
        errors.append(f'No Assembly object found in {source}')
        payload: dict[str, Any] = {
            'mode': 'assembly',
            'source_path': str(source),
            'ok': False,
            'load_ms': round(load_ms, 3),
            'solve_ms': 0.0,
            'clash_ms': 0.0,
            'total_ms': round((time.perf_counter() - t_total_start) * 1000.0, 3),
            'errors': errors,
        }
        if out_json is not None:
            _write_json(out_json, payload)
        return payload

    subassemblies = list(iter_subassemblies(assembly))
    n_mates = len(getattr(assembly, 'mates', ()) or ())

    t_solve_start = time.perf_counter()
    solve_ok = True
    solve_info: dict[str, Any] = {'backend': 'sparse_se3', 'n_mates': n_mates}
    try:
        solve_ret = assembly.solve(backend='sparse_se3')
        if hasattr(solve_ret, 'converged'):
            solve_ok = bool(solve_ret.converged)
            solve_info['converged'] = solve_ok
        if hasattr(solve_ret, 'max_residual'):
            solve_info['max_residual'] = float(solve_ret.max_residual)
    except Exception as exc:
        solve_ok = False
        errors.append(f'sparse_se3 solve failed: {exc}')
    solve_ms = (time.perf_counter() - t_solve_start) * 1000.0

    leaves = list(iter_world_leaves(assembly))
    mins_list: list[np.ndarray] = []
    maxs_list: list[np.ndarray] = []
    for inst in leaves:
        if not getattr(inst, 'visible', True):
            continue
        box = _instance_world_aabb(inst)
        if box is not None:
            mins_list.append(box[0])
            maxs_list.append(box[1])

    t_clash_start = time.perf_counter()
    clash_backend = 'none'
    clash_pair_count = 0
    if len(mins_list) >= 2:
        mins = np.ascontiguousarray(np.vstack(mins_list), dtype=np.float64)
        maxs = np.ascontiguousarray(np.vstack(maxs_list), dtype=np.float64)
        pairs = None
        try:
            from kenforma._native import aabb_overlap_pairs_native

            pairs = aabb_overlap_pairs_native(mins, maxs, margin=0.0)
        except Exception:
            pairs = None
        if pairs is not None:
            clash_backend = 'cpp_openmp'
            clash_pair_count = int(len(pairs))
        else:
            clash_backend = 'numpy_fallback'
            n = len(mins_list)
            overlap = np.all(mins[:, None, :] < maxs[None, :, :], axis=2) & np.all(
                mins[None, :, :] < maxs[:, None, :], axis=2,
            )
            iu, ju = np.triu_indices(n, k=1)
            clash_pair_count = int(np.count_nonzero(overlap[iu, ju]))
    clash_ms = (time.perf_counter() - t_clash_start) * 1000.0

    total_ms = (time.perf_counter() - t_total_start) * 1000.0
    payload = {
        'mode': 'assembly',
        'source_path': str(source),
        'assembly_name': str(getattr(assembly, 'name', '')),
        'ok': bool(solve_ok and not errors),
        'n_top_instances': len(getattr(assembly, 'instances', ()) or ()),
        'n_subassemblies': len(subassemblies),
        'n_leaf_instances': len(leaves),
        'n_aabb_boxes': len(mins_list),
        'n_mates': n_mates,
        'load_ms': round(load_ms, 3),
        'solve_ms': round(solve_ms, 3),
        'solve': solve_info,
        'clash_ms': round(clash_ms, 3),
        'clash_backend': clash_backend,
        'clash_pair_count': clash_pair_count,
        'total_ms': round(total_ms, 3),
        'errors': errors,
    }
    if out_json is not None:
        _write_json(out_json, payload)
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Run Kenforma closed-loop AI design & assembly benchmark.')
    parser.add_argument(
        '--mode',
        default='part',
        choices=['part', 'assembly'],
        help="Benchmark mode: 'part' (run_design_loop) or 'assembly' (load + sparse_se3 + AABB clash).",
    )
    parser.add_argument('--source', type=Path, default=DEFAULT_SOURCE, help='Path to .kenforma part or assembly.')
    parser.add_argument('--objective', default='mass_kg', help='Objective metric (mass_kg, volume_mm3, clash_count).')
    parser.add_argument('--bound', action='append', default=[], help='Parameter bound KEY=LO:HI (repeatable).')
    parser.add_argument('--max-evals', type=int, default=16, help='Maximum candidate evaluations (--mode part).')
    parser.add_argument('--method', default='nelder_mead', choices=['nelder_mead', 'coordinate', 'grid'])
    parser.add_argument('--workers', type=int, default=1, help='Parallel worker threads for batch evaluation.')
    parser.add_argument('--min-volume-mm3', type=float, default=None, help='Optional minimum volume constraint.')
    parser.add_argument('--export-step', type=Path, default=None, help='Optional STEP output path for optimal part.')
    parser.add_argument('--render-png', type=Path, default=None, help='Optional directory for optimal part PNG views.')
    parser.add_argument('--out-json', type=Path, default=None, help='Optional output JSON path.')
    args = parser.parse_args(argv)

    if args.mode == 'assembly':
        payload = run_assembly_benchmark(args.source, out_json=args.out_json)
        print(json.dumps(payload, indent=2))
        return 0 if payload.get('ok') else 1

    bounds = _parse_bounds(args.bound) if args.bound else None
    payload = run_part_benchmark(
        args.source,
        objective=args.objective,
        bounds=bounds,
        max_evals=args.max_evals,
        method=args.method,
        workers=args.workers,
        min_volume_mm3=args.min_volume_mm3,
        export_step_path=args.export_step,
        render_png_dir=args.render_png,
        out_json=args.out_json,
    )
    print(json.dumps(payload, indent=2))
    return 0 if payload.get('feasible') else 1


if __name__ == '__main__':
    raise SystemExit(main())
