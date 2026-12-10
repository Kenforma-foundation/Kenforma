#!/usr/bin/env python3
"""
Kenforma benchmark harness.

Two independent benchmarks live here:

  gpu        The original GPU benchmark — sketch constraint solver
             (scipy vs JAX) and the CuPy SDF evaluator. Needs a CUDA
             box to say anything interesting; runs on CPU regardless.

  assembly   The assembly mate solver, on synthetic assemblies of N
             part instances with a realistic mate mix. Pure CPU work —
             the mate solve has no CUDA path, so this number is
             meaningful on any machine and comparable across them.

Usage:
    python scripts/run_benchmark.py                    # both suites
    python scripts/run_benchmark.py --suite assembly   # mate solver only
    python scripts/run_benchmark.py --suite gpu        # GPU only
    python scripts/run_benchmark.py --sdf-res 128 --solver-pts 12
    python scripts/run_benchmark.py --suite assembly --assembly-n 10 100 1000
    python scripts/run_benchmark.py --suite assembly --ci   # N=100 smoke

The assembly benchmark builds its assemblies in memory rather than from
`.kenforma` files: at N=1000 the file-backed path would spend all its
time in the runner resolving 1000 identical parts, which is not what is
being measured. `PartInstance(part=None)` is enough, because every mate
residual depends only on instance transforms and the face/axis frames
declared on the mate — the same shortcut `tests/test_assembly_properties.py`
takes.
"""

import argparse
import math
import sys
import time
from pathlib import Path

# Run from a bare checkout without `pip install -e .` — sys.path[0] is
# scripts/, not the repo root, so kenforma would not import otherwise.
# Same bootstrap scripts/generate_step_round1.py uses.
_REPO_ROOT = Path(__file__).resolve().parent.parent
if str(_REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(_REPO_ROOT))

# ── Synthetic assembly generator ─────────────────────────────────────────────
#
# Two topologies, because the answer depends on which one you mean and a
# single number would hide that.
#
#   grouped (default)  Sub-assemblies of `group_size` parts, each group's
#                      first part bolted to a fixed base plate and the rest
#                      chained to their predecessor. Depth from the base is
#                      bounded by the group size. This is what real CAD
#                      assemblies look like: a frame, and runs of parts
#                      hung off it.
#
#   chain              One serial chain N parts deep. Not what an assembly
#                      looks like; it is the stress case, the same shape as
#                      a 1000-link robot arm, and its Jacobian is as
#                      ill-conditioned as this problem class gets. Kept so
#                      the numbers on the realistic topology are not read
#                      as a claim about the worst case.
#
# Either way every mate touches exactly two instances, so a Jacobian row
# has at most 12 non-zeros out of 6N columns.
#
# Mates per junction:
#
#   CONCENTRIC on the bolt axis     6 residuals — 3 for the two axes being
#                                   parallel, 3 for them being the same line
#   COINCIDENT or OFFSET on +Z      1 residual, alternating
#
# Seven residuals against six DOF, of which five are independent: the
# concentric mate pins two rotations and the two translations perpendicular
# to the bolt, the face mate pins the third translation, and rotation about
# the bolt axis stays free. That is exactly what a bolted joint leaves free.
# The solver has to cope with a rank-deficient system, and a benchmark that
# pretended otherwise would be measuring the wrong problem.
#
# This used to carry a third mate per junction — a COINCIDENT on the ±X
# faces, registering against a datum — because MateType.CONCENTRIC only
# constrained *one component* of the perpendicular offset and a stack of
# concentric mates was free to slide sideways (measured at 915 m of drift at
# N=1000). Andrew approved fixing the mate itself, so that register is not
# only unnecessary now, it is contradictory: the concentric pins the two
# plates coaxial and the register pinned their ±X faces a plate-thickness
# apart, which is a different answer to the same question. With both in
# place the N=100 model had 819 residual rows against 594 DOF and no
# solution at all, bottoming out at RMS 3.9e-04. Removed with the defect
# that motivated it.

TOPOLOGIES     = ('grouped', 'chain')
GROUP_SIZE     = 10          # parts per sub-assembly in the grouped topology
PLATE_HALF_T   = 0.005       # 10 mm plate, half-thickness in metres
PLATE_PITCH    = 0.012       # nominal spacing along +Z, metres
BOLT_RADIUS    = 0.020       # bolt circle radius for the concentric axes
GAP            = 0.002       # target gap for the distance mates, metres


def build_synthetic_assembly(n_instances: int, topology: str = 'grouped',
                             group_size: int = GROUP_SIZE,
                             perturb: float = 0.004):
    """
    Build an in-memory Assembly of ``n_instances`` plates.

    Parameters
    ----------
    n_instances : int
        Number of PartInstances, including the fixed base.
    topology : {'grouped', 'chain'}
        See the module comment above.
    group_size : int
        Parts per sub-assembly in the grouped topology.
    perturb : float
        Metres of deterministic misplacement applied to every free
        instance, so the solver has real work to do rather than
        converging on the first residual evaluation.

    Returns
    -------
    Assembly
    """
    import numpy as np
    from kenforma.assembly import Assembly, PartInstance
    from kenforma.units import UnitSystem, inch, degree, meter

    if topology not in TOPOLOGIES:
        raise ValueError(f"topology must be one of {TOPOLOGIES}, got {topology!r}")

    units = UnitSystem(length=inch, angle=degree)
    asm   = Assembly(f'bench_{topology}_{n_instances}', units,
                     base_path=Path('.'))

    insts = []
    for i in range(n_instances):
        inst = PartInstance(
            name        = f'plate_{i}',
            source_path = Path(f'plate_{i}.kenforma'),
            part        = None,
            units       = units,
        )
        asm._instances.append(inst)
        insts.append(inst)

    # Base is fixed at the origin. mate_fixed() resets its transform to
    # identity, which is what we want here.
    asm.mate_fixed(insts[0], name='anchor')

    for i in range(1, n_instances):
        # Deterministic starting pose: roughly right, deliberately wrong.
        # The sine terms keep the perturbation reproducible without dragging
        # a PRNG (and its seed) into a benchmark.
        #
        # "Roughly right" has to respect the topology, or the benchmark stops
        # measuring a solve and starts measuring an assemble-from-scratch: in
        # the grouped topology each sub-assembly stacks up from the base, so
        # a part's nominal height is its slot within its group, not its index
        # in the whole model. Getting this wrong put the far end of a
        # 1000-plate model 12 m from its answer.
        depth = i if topology == 'chain' else ((i - 1) % group_size) + 1
        T = np.eye(4)
        T[0, 3] = perturb * math.sin(i * 0.7)
        T[1, 3] = perturb * math.cos(i * 1.3)
        T[2, 3] = depth * PLATE_PITCH + perturb * math.sin(i * 0.31)
        insts[i].set_transform(T)

    for i in range(1, n_instances):
        cur = insts[i]
        if topology == 'chain':
            parent = insts[i - 1]
            bolt_a = np.array([BOLT_RADIUS, 0.0, 0.0])
        else:
            slot = (i - 1) % group_size
            if slot == 0:
                # First part of a sub-assembly bolts straight to the base,
                # at its own place on the base's bolt circle.
                parent = insts[0]
                theta  = 2.0 * math.pi * ((i - 1) // group_size) / 16.0
                bolt_a = np.array([BOLT_RADIUS * math.cos(theta),
                                   BOLT_RADIUS * math.sin(theta), 0.0])
            else:
                parent = insts[i - 1]
                bolt_a = np.array([BOLT_RADIUS, 0.0, 0.0])

        # Concentric: the bolt axis through both plates. The axis point is
        # off the part origin so the point-on-axis residual is live.
        asm.mate_concentric(
            parent.axis('Z', point=bolt_a),
            cur.axis('Z',    point=np.array([BOLT_RADIUS, 0.0, 0.0])),
            name=f'bolt_{i}',
        )

        # Face mate: coincident on even junctions, a held gap on odd ones.
        top    = parent.face('+Z', point=np.array([0.0, 0.0,  PLATE_HALF_T]))
        bottom = cur.face('-Z',    point=np.array([0.0, 0.0, -PLATE_HALF_T]))
        if i % 2 == 0:
            asm.mate_coincident(top, bottom, name=f'flush_{i}')
        else:
            asm.mate_distance(top, bottom, distance=GAP * meter,
                              name=f'gap_{i}')

        # Squareness tie back to the fixed base — the frame every real
        # assembly hangs off, and the mate kind (ALIGNED) the two per-junction
        # mates do not otherwise exercise.
        if i % group_size == 0:
            asm.mate_aligned(
                insts[0].axis('X'), cur.axis('X'), name=f'square_{i}',
            )

    return asm


# ── Assembly solve benchmark ─────────────────────────────────────────────────

def _run_isolated(spec: dict, timeout_s: int) -> dict:
    """
    Run one benchmark configuration in a child process, with a hard timeout.

    A signal-based timeout is not enough here: the dense backend spends most
    of the largest cases inside XLA's C++ compiler, where a Python signal
    handler never gets to run. A child process can be killed. Isolation also
    keeps one configuration's JIT cache and memory out of the next one's
    measurement.

    Returns the child's row, or a row marked ``timed_out`` when the budget
    is spent. ``timeout_s <= 0`` runs in-process with no limit.
    """
    import json
    import subprocess

    if timeout_s <= 0:
        return benchmark_assembly_solve(**spec)

    cmd = [sys.executable, str(Path(__file__).resolve()),
           '--one-shot', json.dumps(spec)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              timeout=timeout_s)
    except subprocess.TimeoutExpired:
        return _timed_out_row(spec, timeout_s)

    for line in proc.stdout.splitlines():
        if line.startswith(_ONE_SHOT_PREFIX):
            return json.loads(line[len(_ONE_SHOT_PREFIX):])

    # The child died without reporting. Its stderr is the interesting part.
    row = _timed_out_row(spec, timeout_s)
    row['timed_out'] = False
    row['gradient_backend'] = 'error'
    row['error'] = (proc.stderr or 'child produced no result').strip()[-400:]
    return row


def _timed_out_row(spec: dict, timeout_s: int) -> dict:
    """The row a configuration reports when it does not finish."""
    n = spec['n_instances']
    return {
        'n_instances':      n,
        'topology':         spec.get('topology', 'grouped'),
        'backend':          spec.get('backend', 'dense'),
        'n_mates':          0,
        'n_constraints':    0,
        'n_free_dof':       6 * (n - 1),
        'build_ms':         0.0,
        'solve_ms':         timeout_s * 1000.0,
        'n_iter':           0,
        'residual':         float('nan'),
        'converged':        False,
        'timed_out':        True,
        'error':            '',
        # Never the requested name: this row did not finish, so it
        # did not run a backend. The conv column already prints T/O;
        # this cell must not read 'dense' / 'auto' / 'sparse' as if
        # that path produced a gradient.
        'gradient_backend': 'timeout',
    }


_ONE_SHOT_PREFIX = 'BENCHMARK_ROW '


def benchmark_assembly_solve(n_instances: int, backend: str = 'dense',
                             topology: str = 'grouped',
                             tol: float = 1e-8, max_iter: int = 500) -> dict:
    """
    Time one cold solve of a synthetic assembly of ``n_instances`` plates.

    Cold, not warm: the warm-start cache is cleared first, so the number
    is the worst case a user sees — opening a file, or the first solve
    after an edit that invalidates the cache.

    Returns the row this benchmark reports.
    """
    from kenforma.assembly.solver import solve_assembly, _GLOBAL_CACHE

    # One throwaway solve of a tiny assembly, so the timed row does not
    # carry this process's import and first-call cost. It does not hide
    # anything the measurement is about: the dense backend traces and
    # compiles per mate graph, so a 4-instance warm-up compiles a different
    # graph and the real compile still lands in the timed solve.
    if n_instances > 4:
        warm = build_synthetic_assembly(4, topology=topology)
        _GLOBAL_CACHE.clear(warm)
        solve_assembly(warm, tol=tol, max_iter=max_iter, backend=backend)

    t0  = time.perf_counter()
    asm = build_synthetic_assembly(n_instances, topology=topology)
    build_ms = (time.perf_counter() - t0) * 1000

    _GLOBAL_CACHE.clear(asm)

    t0  = time.perf_counter()
    res = solve_assembly(asm, tol=tol, max_iter=max_iter, backend=backend)
    solve_ms = (time.perf_counter() - t0) * 1000

    return {
        'n_instances':      n_instances,
        'topology':         topology,
        'backend':          backend,
        'n_mates':          asm.n_mates,
        'n_constraints':    res.n_constraints,
        'n_free_dof':       res.n_free_instances * 6,
        'build_ms':         build_ms,
        'solve_ms':         solve_ms,
        'reported_ms':      res.solve_time_ms,
        'n_iter':           res.n_iter,
        'residual':         res.residual,
        'converged':        res.converged,
        'timed_out':        False,
        'error':            '',
        'gradient_backend': res.gradient_backend,
    }


def _print_assembly_table(rows: list[dict]) -> None:
    header = (f"{'topology':>9}  {'N':>6}  {'mates':>7}  {'rows':>7}  "
              f"{'free DOF':>9}  {'solve ms':>11}  {'iters':>6}  "
              f"{'RMS residual':>13}  conv  gradient_backend")
    print(header)
    print('-' * len(header))
    for r in rows:
        if r['timed_out']:
            solve = f">{r['solve_ms'] / 1000:.0f} s"
            conv  = 'T/O'
        elif r.get('error'):
            solve = 'error'
            conv  = 'ERR'
        else:
            solve = f"{r['solve_ms']:.1f}"
            conv  = 'yes' if r['converged'] else 'NO'
        print(f"{r['topology']:>9}  {r['n_instances']:>6}  {r['n_mates']:>7}  "
              f"{r['n_constraints']:>7}  {r['n_free_dof']:>9}  "
              f"{solve:>11}  {r['n_iter']:>6}  "
              f"{r['residual']:>13.3e}  {conv:>4}  "
              f"{r['gradient_backend']}")
        if r.get('error'):
            print(f"    ! {r['error'].splitlines()[-1]}")


def run_assembly_suite(sizes: list[int], backends: list[str],
                       topologies: list[str] = ('grouped',),
                       tol: float = 1e-8, max_iter: int = 500,
                       timeout_s: int = 0) -> list[dict]:
    """Run the assembly benchmark over every (topology, backend, size) triple."""
    print("\n--- Assembly mate solver ---")
    print("Synthetic assemblies: one concentric plus one face mate per "
          "junction, an aligned tie\nback to the fixed base every "
          f"{GROUP_SIZE}. Cold solve (warm-start cache cleared).")
    if timeout_s:
        print(f"Per-solve budget: {timeout_s} s; a solve that blows it is "
              f"reported T/O rather than waited out.")
    print()

    rows = []
    for topology in topologies:
        for backend in backends:
            for n in sizes:
                spec = {'n_instances': n, 'backend': backend,
                        'topology': topology, 'tol': tol,
                        'max_iter': max_iter}
                rows.append(_run_isolated(spec, timeout_s))
    _print_assembly_table(rows)
    return rows


# ── GPU suite (unchanged) ────────────────────────────────────────────────────

def run_gpu_suite(sdf_res: int, solver_pts: int) -> None:
    from kenforma.gpu.solver import benchmark_solver, gpu_solver_info
    from kenforma.gpu.sdf_cupy import benchmark_sdf, CUPY_AVAILABLE
    from kenforma.solver.pcg import JAX_AVAILABLE, JAX_GPU  # noqa: F401

    # Device info
    info = gpu_solver_info()
    print(f"\nDevice:       {info.backend} / {info.device_str}")
    print(f"JAX version:  {info.jax_version}")
    print(f"CUDA version: {info.cuda_version}")
    if info.vram_gb > 0:
        print(f"VRAM:         {info.vram_gb:.1f} GB")
    print(f"JAX GPU:      {JAX_GPU}")
    print(f"CuPy:         {CUPY_AVAILABLE}")

    # Solver benchmark
    print(f"\n--- Constraint Solver ({solver_pts}-point polygon) ---")
    result = benchmark_solver(n_points=solver_pts)
    print(result.summary())

    # SDF benchmark
    print(f"\n--- SDF Evaluator ({sdf_res}^3 = {sdf_res**3:,} points) ---")
    try:
        sdf = benchmark_sdf(resolution=sdf_res)
        print(f"  numpy:          {sdf['numpy_ms']:.2f} ms")
        if sdf['cupy_ms'] is not None:
            print(f"  cupy (GPU):     {sdf['cupy_ms']:.2f} ms")
            print(f"  speedup:        {sdf['speedup']:.1f}x")
            print(f"  device:         {sdf['device']}")
        else:
            print("  cupy:           not available (CPU only)")
        # A speedup is not a result on its own. benchmark_sdf checks the
        # numpy field against the analytic sphere and, where CuPy is
        # present, the two fields against each other.
        print(f"  vs analytic:    {sdf['analytic_max_error']:.2e} max error")
        if sdf['cupy_max_error'] is not None:
            print(f"  cupy vs numpy:  {sdf['cupy_max_error']:.2e} max error")
        print(f"  correct:        {'yes' if sdf['correct'] else 'NO'}")
        if not sdf['correct']:
            print("  ** the SDF values are wrong; the timings above mean "
                  "nothing **")
    except Exception as e:
        # CuPy may load but fail kernel compilation (e.g. CUDA 12.6 + cupy-cuda12x
        # incompatibility with __nv_fp8_e8m0). Report gracefully.
        from kenforma.gpu.sdf_cupy import CUPY_AVAILABLE
        if not CUPY_AVAILABLE:
            print("  cupy:           detected but kernel compilation failed")
            print("                  (known issue: cupy-cuda12x + CUDA 12.6)")
            print("                  fix: pip install cupy-cuda12x>=14.0 when available")
        else:
            print(f"  cupy:           error — {e}")


# ── Entry point ──────────────────────────────────────────────────────────────

def main(argv=None):
    p = argparse.ArgumentParser(description='Kenforma benchmark harness')
    p.add_argument('--suite', choices=['all', 'gpu', 'assembly'], default='all',
                   help='which benchmark suite to run (default all)')
    p.add_argument('--sdf-res',    type=int, default=64,
                   help='SDF grid resolution per axis (default 64)')
    p.add_argument('--solver-pts', type=int, default=8,
                   help='Polygon points for the sketch solver benchmark (default 8)')
    p.add_argument('--assembly-n', type=int, nargs='+', default=[10, 100, 1000],
                   metavar='N',
                   help='instance counts for the assembly benchmark '
                        '(default 10 100 1000)')
    p.add_argument('--assembly-backend', nargs='+', default=['dense'],
                   metavar='BACKEND',
                   help="mate solver backends to time (default: dense)")
    p.add_argument('--assembly-topology', nargs='+', default=['grouped'],
                   choices=list(TOPOLOGIES), metavar='TOPOLOGY',
                   help='assembly shapes to build: grouped (realistic, the '
                        'default) and/or chain (the stress case)')
    p.add_argument('--assembly-timeout', type=int, default=0, metavar='SECONDS',
                   help='per-solve budget; a solve that blows it is reported '
                        'T/O instead of being waited out (0 = no limit)')
    p.add_argument('--ci', action='store_true',
                   help='CI smoke mode: assembly suite at N=100 only, '
                        'nonzero exit if it does not converge')
    p.add_argument('--one-shot', metavar='JSON', default=None,
                   help=argparse.SUPPRESS)   # internal: the child of
                                             # --assembly-timeout runs one
                                             # configuration and prints its
                                             # row as JSON.
    args = p.parse_args(argv)

    if args.one_shot is not None:
        import json
        row = benchmark_assembly_solve(**json.loads(args.one_shot))
        print(_ONE_SHOT_PREFIX + json.dumps(row))
        return 0

    print("=" * 78)
    print("Kenforma benchmark")
    print("=" * 78)

    if args.ci:
        rows = run_assembly_suite([100], args.assembly_backend,
                                  topologies=args.assembly_topology,
                                  timeout_s=args.assembly_timeout)
        bad = [r for r in rows if not r['converged']]
        if bad:
            print(f"\nFAIL: {len(bad)} configuration(s) did not converge")
            return 1
        print("\nOK")
        return 0

    if args.suite in ('all', 'gpu'):
        run_gpu_suite(args.sdf_res, args.solver_pts)

    if args.suite in ('all', 'assembly'):
        run_assembly_suite(args.assembly_n, args.assembly_backend,
                           topologies=args.assembly_topology,
                           timeout_s=args.assembly_timeout)

    print("\n" + "=" * 78)
    print("Run 'python -m pytest tests -q' to verify the suite")
    print("=" * 78)
    return 0


if __name__ == '__main__':
    sys.exit(main())
