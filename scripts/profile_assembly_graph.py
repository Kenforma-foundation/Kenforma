#!/usr/bin/env python3
"""
Profile the assembly-solver compile, old graph against the bucketed one.

Sandbox numbers only. This script runs on CPU (``JAX_PLATFORMS=cpu``)
in this process's machine. Nothing it prints is a laptop measurement
or a CUDA measurement. Every figure in the table is labelled sandbox.

What is measured, per assembly and per solver
----------------------------------------------
cold_compile_s (sandbox)
    Fresh process, persistent compilation cache directory empty.
    Wall time of the JIT warmup inside ``solve_assembly`` — trace plus
    XLA compile, including the write into that cache directory.
    NumPy and sparse have no JIT; this is 0.

warm_compile_s (sandbox)
    Fresh process, same cache directory already populated by the cold
    run. Same warmup. ``jax_persistent_cache_min_compile_time_secs`` is
    0 so a sub-second compile is stored and can be loaded. This repo
    does not implement that cache; unit A does. The bench only turns
    JAX's own cache on, which is what a shape-stable HLO is meant to
    hit.

solve_after_compile_s (sandbox)
    Wall time of the multi-start L-BFGS-B (or the sparse LM) *after*
    the warmup above, in the cold process. Iterations, not the compile.

lowered_ops (sandbox)
    HLO instruction count in ``compile().as_text()`` (lines
    ``%name = ...``). 0 when there is no XLA program.

peak_rss_mb (sandbox)
    ``ru_maxrss`` of the cold process, in MiB. Linux reports that
    counter in kilobytes. Includes importing JAX and building the
    assembly, so it is a process high-water mark, not a heap delta.

Assemblies
----------
* ``starfighter`` — ``examples/starfighter.kenforma``.
* ``synthetic`` — ``scripts/run_benchmark.py``'s grouped generator,
  501 instances (500 junctions: concentric + a face mate, plus an
  aligned tie every 10). That is 1000+ mates.
* ``micro_turbojet`` — reported as absent when the file is not in
  this tree. It is not on main at fb2f245.

Solvers
-------
* ``unrolled`` — ``solve_assembly(graph='unrolled')``, the per-mate graph.
* ``batched`` — ``solve_assembly(graph='batched')``, the default.
* ``numpy`` — ``solve_assembly(backend='numpy')``, analytic gradient.
* ``sparse`` — ``solve_assembly(backend='sparse')``, existing LM.

Usage
-----
    python scripts/profile_assembly_graph.py
    python scripts/profile_assembly_graph.py --only batched,numpy
    python scripts/profile_assembly_graph.py --skip-unrolled-synthetic
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import resource
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

_REPO = Path(__file__).resolve().parent.parent
if str(_REPO) not in sys.path:
    sys.path.insert(0, str(_REPO))

_ROW = 'PROFILE_ROW '

# 501 plates: 1 fixed + 500 concentric + 500 face mates + 50 aligned.
SYNTHETIC_N = 501


def _rss_mb() -> float:
    """Peak resident set of this process, MiB. Linux ru_maxrss is kB."""
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _load_benchmark_module():
    path = _REPO / 'scripts' / 'run_benchmark.py'
    spec = importlib.util.spec_from_file_location('kenforma_run_benchmark', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def load_assembly(name: str):
    """Build one of the profiled assemblies. Does not solve it."""
    if name == 'micro_turbojet':
        path = _REPO / 'examples' / 'micro_turbojet.kenforma'
        if not path.exists():
            raise FileNotFoundError(str(path))
        return _run_example(path)

    if name == 'starfighter':
        return _load_starfighter()

    if name == 'synthetic':
        bench = _load_benchmark_module()
        asm = bench.build_synthetic_assembly(SYNTHETIC_N, topology='grouped')
        return asm

    raise ValueError(name)


def _run_example(path: Path):
    from kenforma.runner import KenformaRunner
    result = KenformaRunner(solve_assembly=False).run(str(path))
    if result.errors:
        raise RuntimeError('\n'.join(result.errors))
    return result.assembly


def _load_starfighter():
    """Authored placement, without the file's own ``solve(backend='sparse')``.

    The parts are copied beside a rewritten assembly because inserts
    resolve relative to the assembly file. The solve block is dropped so
    the timed call is the one this bench makes.
    """
    import tempfile as _tf
    src = (_REPO / 'examples' / 'starfighter.kenforma').read_text(encoding='utf-8')
    cut = src.find('# ── Solve')
    if cut == -1:
        raise RuntimeError('starfighter.kenforma: solve section not found')
    src = src[:cut]
    tmp = Path(_tf.mkdtemp(prefix='starfighter-profile-'))
    for stem in ('starfighter_fuselage', 'starfighter_wing',
                 'starfighter_engine', 'starfighter_cannon'):
        (tmp / f'{stem}.kenforma').write_text(
            (_REPO / 'examples' / f'{stem}.kenforma').read_text(encoding='utf-8'), encoding='utf-8')
    path = tmp / 'starfighter.kenforma'
    path.write_text(src, encoding='utf-8')
    return _run_example(path)


def _solve_kwargs(solver: str) -> dict:
    if solver == 'batched':
        return {'graph': 'batched'}
    if solver == 'unrolled':
        return {'graph': 'unrolled'}
    if solver == 'numpy':
        return {'backend': 'numpy'}
    if solver == 'sparse':
        return {'backend': 'sparse'}
    raise ValueError(solver)


def worker(spec: dict) -> dict:
    """One process. ``spec`` selects the assembly, the solver, the cache."""
    os.environ['JAX_PLATFORMS'] = 'cpu'
    cache_dir = spec.get('cache_dir')
    if cache_dir:
        # Before the first JIT. JAX's cache, not one this repo owns.
        import jax
        from jax.experimental.compilation_cache import compilation_cache as cc
        jax.config.update('jax_persistent_cache_min_compile_time_secs', 0)
        cc.set_cache_dir(cache_dir)

    asm = load_assembly(spec['assembly'])
    from kenforma.assembly.solver import solve_assembly, _GLOBAL_CACHE
    _GLOBAL_CACHE.clear(asm)

    timings: dict = {}
    kwargs = _solve_kwargs(spec['solver'])
    # Synthetic is large. Cap iterations so a dense solve that is still
    # iterating at a few hundred steps does not dominate the compile
    # number we came here to measure. Starfighter finishes well under this.
    max_iter = 80 if spec['assembly'] == 'synthetic' else 500
    result = solve_assembly(asm, timings=timings, max_iter=max_iter, **kwargs)
    return {
        'assembly': spec['assembly'],
        'solver': spec['solver'],
        'phase': spec.get('phase', 'cold'),
        'n_instances': asm.n_instances,
        'n_mates': asm.n_mates,
        'n_free': result.n_free_instances,
        'n_constraints': result.n_constraints,
        'n_iter': result.n_iter,
        'converged': bool(result.converged),
        'residual': result.residual,
        'gradient_backend': result.gradient_backend,
        'compile_s': timings.get('compile_s', 0.0),
        'minimize_s': timings.get('minimize_s', 0.0),
        'lowered_ops': timings.get('lowered_ops', 0),
        'peak_rss_mb': _rss_mb(),
        'error': '',
        'sandbox': True,
    }


def _run_worker(spec: dict, timeout_s: int) -> dict:
    cmd = [sys.executable, str(Path(__file__).resolve()),
           '--worker', json.dumps(spec)]
    env = os.environ.copy()
    env['JAX_PLATFORMS'] = 'cpu'
    env['PYTHONPATH'] = str(_REPO) + os.pathsep + env.get('PYTHONPATH', '')
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, timeout=timeout_s, env=env,
            cwd=str(_REPO))
    except subprocess.TimeoutExpired:
        row = {
            'assembly': spec['assembly'],
            'solver': spec['solver'],
            'phase': spec.get('phase', 'cold'),
            'error': f'timed out after {timeout_s}s',
            'sandbox': True,
        }
        return row
    for line in proc.stdout.splitlines():
        if line.startswith(_ROW):
            return json.loads(line[len(_ROW):])
    return {
        'assembly': spec['assembly'],
        'solver': spec['solver'],
        'phase': spec.get('phase', 'cold'),
        'error': (proc.stderr or 'no row')[-500:],
        'sandbox': True,
    }


def _fmt(row: dict, key: str, digits: int = 3) -> str:
    if row.get('error') and key not in row:
        return 'timeout' if 'timed out' in row['error'] else 'error'
    value = row.get(key)
    if value is None:
        return '—'
    if isinstance(value, float):
        return f'{value:.{digits}f}'
    return str(value)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--worker', default=None,
                        help='JSON spec. Internal: one measurement process.')
    parser.add_argument('--only', default='',
                        help='Comma-separated solvers to run.')
    parser.add_argument('--skip-unrolled-synthetic', action='store_true',
                        help='Skip the unrolled graph on the 501-instance model.')
    parser.add_argument('--timeout', type=int, default=900,
                        help='Per-process seconds. Default 900.')
    args = parser.parse_args(argv)

    if args.worker:
        try:
            row = worker(json.loads(args.worker))
        except Exception:  # noqa: BLE001 — the parent reports the traceback
            traceback.print_exc()
            return 1
        print(_ROW + json.dumps(row))
        return 0

    solvers = ['unrolled', 'batched', 'numpy', 'sparse']
    if args.only:
        solvers = [s.strip() for s in args.only.split(',') if s.strip()]
    assemblies = ['starfighter', 'synthetic', 'micro_turbojet']

    import jax
    print('SANDBOX profile. Every number below is a sandbox measurement.')
    print(f'SANDBOX machine: JAX {jax.__version__}, JAX_PLATFORMS=cpu, '
          f'persistent compilation cache on for the warm column.')
    print('SANDBOX lowered_ops = HLO instruction count '
          '(compile().as_text(), lines of the form %name = ...).')
    print('SANDBOX peak_rss_mb = ru_maxrss of the cold process, MiB.')
    print()

    rows = []
    for assembly in assemblies:
        if assembly == 'micro_turbojet':
            path = _REPO / 'examples' / 'micro_turbojet.kenforma'
            if not path.exists():
                rows.append({
                    'assembly': 'micro_turbojet',
                    'solver': '—',
                    'cold_compile_s': None,
                    'warm_compile_s': None,
                    'solve_after_compile_s': None,
                    'lowered_ops': None,
                    'peak_rss_mb': None,
                    'note': 'not in this tree (main fb2f245); no sandbox figure',
                    'sandbox': True,
                })
                print('micro_turbojet: not in this tree (main fb2f245). '
                      'No sandbox figure.')
                continue

        for solver in solvers:
            if (args.skip_unrolled_synthetic and assembly == 'synthetic'
                    and solver == 'unrolled'):
                rows.append({
                    'assembly': assembly, 'solver': solver,
                    'note': 'skipped', 'sandbox': True,
                })
                continue

            print(f'— {assembly} / {solver}', flush=True)
            cache = tempfile.mkdtemp(prefix=f'jaxcache-{assembly}-{solver}-')
            cold = _run_worker({
                'assembly': assembly, 'solver': solver,
                'phase': 'cold', 'cache_dir': cache,
            }, args.timeout)
            if cold.get('error'):
                print(f'  cold error: {cold["error"][:300]}', flush=True)
                rows.append({**cold, 'note': cold['error'][:200]})
                continue
            warm = _run_worker({
                'assembly': assembly, 'solver': solver,
                'phase': 'warm', 'cache_dir': cache,
            }, args.timeout)
            row = {
                'assembly': assembly,
                'solver': solver,
                'n_instances': cold.get('n_instances'),
                'n_mates': cold.get('n_mates'),
                'n_free': cold.get('n_free'),
                'n_constraints': cold.get('n_constraints'),
                'n_iter': cold.get('n_iter'),
                'converged': cold.get('converged'),
                'residual': cold.get('residual'),
                'gradient_backend': cold.get('gradient_backend'),
                'cold_compile_s': cold.get('compile_s'),
                'warm_compile_s': warm.get('compile_s') if not warm.get('error')
                                  else None,
                'solve_after_compile_s': cold.get('minimize_s'),
                'lowered_ops': cold.get('lowered_ops'),
                'peak_rss_mb': cold.get('peak_rss_mb'),
                'warm_error': warm.get('error', ''),
                'sandbox': True,
            }
            rows.append(row)
            print(
                f"  sandbox cold_compile_s={row['cold_compile_s']:.3f}  "
                f"warm_compile_s={row['warm_compile_s']}  "
                f"solve_after_compile_s={row['solve_after_compile_s']:.3f}  "
                f"lowered_ops={row['lowered_ops']}  "
                f"peak_rss_mb={row['peak_rss_mb']:.1f}  "
                f"iters={row['n_iter']} conv={row['converged']}",
                flush=True,
            )

    print()
    print('SANDBOX table. All figures are sandbox numbers (this VM, CPU).')
    header = (
        f"{'assembly':<16} {'solver':<10} {'inst':>5} {'mates':>6} "
        f"{'cold compile s (sandbox)':>24} {'warm compile s (sandbox)':>24} "
        f"{'solve after compile s (sandbox)':>31} "
        f"{'lowered ops (sandbox)':>22} {'peak RSS MiB (sandbox)':>23}"
    )
    print(header)
    print('-' * len(header))
    for row in rows:
        if row.get('note') and 'cold_compile_s' not in row:
            print(f"{row['assembly']:<16} {row.get('solver', '—'):<10} "
                  f"{row['note']}")
            continue
        if row.get('error') and 'cold_compile_s' not in row:
            print(f"{row['assembly']:<16} {row['solver']:<10} "
                  f"SANDBOX {row['error'][:80]}")
            continue
        cold = _fmt(row, 'cold_compile_s')
        warm = _fmt(row, 'warm_compile_s')
        solve = _fmt(row, 'solve_after_compile_s')
        ops = _fmt(row, 'lowered_ops', 0)
        rss = _fmt(row, 'peak_rss_mb', 1)
        inst = row.get('n_instances', '—')
        mates = row.get('n_mates', '—')
        print(f"{row['assembly']:<16} {row['solver']:<10} {inst:>5} {mates:>6} "
              f"{cold:>24} {warm:>24} {solve:>31} {ops:>22} {rss:>23}")

    out = Path(tempfile.gettempdir()) / 'assembly_graph_profile.json'
    out.write_text(json.dumps(rows, indent=2), encoding='utf-8')
    print()
    print(f'SANDBOX raw rows: {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
