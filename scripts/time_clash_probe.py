#!/usr/bin/env python3
"""
Time ``find_clashes`` on one assembly, base checkout against head.

The published micro_turbojet numbers on PR #2589 were measured by
Kernel with this protocol. This script is how to run it again,
including on OCC 8.0.1. Re-measure after the rebase onto #2588.

Protocol
--------
``--rounds N`` (default 4). Odd rounds run base then head; even rounds
run head then base, so the two checkouts take turns going first.
Each turn is a fresh interpreter. It solves the assembly once, outside
the timer, then calls ``find_clashes`` ``--repeats`` times (default 2:
a cold call, then a warm call) in that same process. CPU is
``time.process_time`` and wall is ``time.perf_counter``, both around
``find_clashes`` only. Probe time is the sum of those clocks inside
``_thin_overlap``. A checkout that has no probe (main before this
change) records 0.

A sample whose 1-minute load average is above ``--load-max`` (default
20) is printed and then left out of the median. The median is
``statistics.median`` of the kept cold and warm samples together.

Usage
-----
    python scripts/time_clash_probe.py \\
        --assembly examples/micro_turbojet.kenforma \\
        --base /path/to/checkout-6374b8fa \\
        --head /path/to/checkout-c17ce7ab \\
        --rounds 4 \\
        --python /path/to/pythonocc-8.0.1/bin/python
"""

from __future__ import annotations

import argparse
import json
import os
import statistics
import subprocess
import sys
import time
from pathlib import Path


_SAMPLE_PREFIX = 'SAMPLE '


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=(
            'Interleave find_clashes timings of two checkouts and '
            'report the median CPU, wall, and thin-probe time.'
        ),
    )
    parser.add_argument(
        '--assembly', required=True,
        help='Path to the .kenforma assembly to solve and time.',
    )
    parser.add_argument(
        '--base',
        help='Checkout of the base revision (must contain kenforma/).',
    )
    parser.add_argument(
        '--head',
        help='Checkout of the head revision (must contain kenforma/).',
    )
    parser.add_argument(
        '--rounds', type=int, default=4,
        help='Interleaved rounds. Median is over the kept samples '
             'from these rounds (default 4).',
    )
    parser.add_argument(
        '--repeats', type=int, default=2,
        help='find_clashes calls per process. The first is cold, '
             'the rest warm (default 2).',
    )
    parser.add_argument(
        '--load-max', type=float, default=20.0,
        help='Drop a sample when the 1-minute load average is above '
             'this (default 20).',
    )
    parser.add_argument(
        '--python', default=sys.executable,
        help='Interpreter that has pythonocc. Default: this interpreter.',
    )
    parser.add_argument(
        '--dry-run', action='store_true',
        help='Print the schedule and exit without timing.',
    )
    parser.add_argument(
        '--worker', action='store_true',
        help=argparse.SUPPRESS,
    )
    return parser


def validate(args: argparse.Namespace) -> str | None:
    """Return an error string, or None when the arguments are usable."""
    if args.rounds < 1:
        return '--rounds must be >= 1'
    if args.repeats < 1:
        return '--repeats must be >= 1'
    if args.load_max < 0:
        return '--load-max must be >= 0'
    if args.worker:
        return None
    if not args.base or not args.head:
        return '--base and --head are required'
    return None


def check_paths(args: argparse.Namespace) -> str | None:
    assembly = Path(args.assembly)
    if not assembly.is_file():
        return f'assembly not found: {assembly}'
    for label in ('base', 'head'):
        root = Path(getattr(args, label))
        clash = root / 'kenforma' / 'assembly' / 'clash.py'
        if not clash.is_file():
            return f'{label} checkout has no kenforma/assembly/clash.py: {root}'
    return None


def schedule(rounds: int) -> list[tuple[str, str]]:
    """Who runs first in each round. Odd rounds start with base."""
    order = []
    for index in range(rounds):
        if index % 2 == 0:
            order.append(('base', 'head'))
        else:
            order.append(('head', 'base'))
    return order


def median(values: list[float]) -> float:
    return statistics.median(values)


def kept_samples(samples: list[dict], load_max: float) -> list[dict]:
    return [
        sample for sample in samples
        if not sample.get('discarded') and sample.get('load', 0.0) <= load_max
    ]


def format_schedule(args: argparse.Namespace) -> str:
    lines = [
        f'assembly: {args.assembly}',
        f'python: {args.python}',
        f'base: {args.base}',
        f'head: {args.head}',
        f'rounds: {args.rounds}',
        f'repeats: {args.repeats} (first cold, the rest warm, one process)',
        f'load-max: {args.load_max}',
        'median: statistics.median of kept cold and warm samples',
    ]
    for number, (first, second) in enumerate(schedule(args.rounds), start=1):
        lines.append(f'round {number}: {first} then {second}')
    return '\n'.join(lines)


def _load_average() -> float:
    try:
        return os.getloadavg()[0]
    except OSError:
        return 0.0


def _install_probe_timer(mod):
    totals = {'cpu': 0.0, 'wall': 0.0, 'calls': 0}
    real = getattr(mod, '_thin_overlap', None)
    if real is None:
        return totals

    def wrapped(*args, **kwargs):
        wall0 = time.perf_counter()
        cpu0 = time.process_time()
        try:
            return real(*args, **kwargs)
        finally:
            totals['wall'] += time.perf_counter() - wall0
            totals['cpu'] += time.process_time() - cpu0
            totals['calls'] += 1

    mod._thin_overlap = wrapped
    return totals


def _reset(totals: dict) -> None:
    totals['cpu'] = 0.0
    totals['wall'] = 0.0
    totals['calls'] = 0


def run_worker(args: argparse.Namespace) -> int:
    """Solve once, then time ``find_clashes``. Prints ``SAMPLE`` lines."""
    import importlib

    from kenforma.runner import KenformaRunner

    mod = importlib.import_module('kenforma.assembly.clash')
    totals = _install_probe_timer(mod)
    result = KenformaRunner(verbose=False).run(str(Path(args.assembly).resolve()))
    if not result.success or result.assembly is None:
        print(result.errors, file=sys.stderr)
        return 1
    assembly = result.assembly
    for index in range(args.repeats):
        _reset(totals)
        load = _load_average()
        cpu0 = time.process_time()
        wall0 = time.perf_counter()
        hits = mod.find_clashes(assembly)
        cpu_s = time.process_time() - cpu0
        wall_s = time.perf_counter() - wall0
        pairs = [(hit.a, hit.b) for hit in hits]
        sample = {
            'label': 'cold' if index == 0 else 'warm',
            'cpu_s': cpu_s,
            'wall_s': wall_s,
            'probe_cpu_s': totals['cpu'],
            'probe_wall_s': totals['wall'],
            'probe_calls': totals['calls'],
            'hits': len(hits),
            'pairs': pairs,
            'load': load,
            'discarded': load > args.load_max,
        }
        print(_SAMPLE_PREFIX + json.dumps(sample), flush=True)
    return 0


def _run_checkout(args: argparse.Namespace, label: str) -> list[dict]:
    checkout = Path(getattr(args, label)).resolve()
    script = Path(__file__).resolve()
    env = os.environ.copy()
    env['PYTHONPATH'] = str(checkout)
    env.pop('KENFORMA_CLASH_PRECHECK', None)
    command = [
        args.python, str(script),
        '--worker',
        '--assembly', str(Path(args.assembly).resolve()),
        '--rounds', '1',
        '--repeats', str(args.repeats),
        '--load-max', str(args.load_max),
    ]
    completed = subprocess.run(
        command, cwd=checkout, env=env,
        capture_output=True, text=True, check=False,
    )
    if completed.returncode != 0:
        sys.stderr.write(completed.stderr)
        sys.stderr.write(completed.stdout)
        raise SystemExit(
            f'{label} worker exited {completed.returncode}'
        )
    samples = []
    for line in completed.stdout.splitlines():
        if line.startswith(_SAMPLE_PREFIX):
            samples.append(json.loads(line[len(_SAMPLE_PREFIX):]))
    if len(samples) != args.repeats:
        sys.stderr.write(completed.stderr)
        raise SystemExit(
            f'{label} worker returned {len(samples)} samples, '
            f'expected {args.repeats}'
        )
    return samples


def _summarize(label: str, samples: list[dict], load_max: float) -> str:
    kept = kept_samples(samples, load_max)
    if not kept:
        return f'{label}: no samples kept ({len(samples)} discarded)'
    hits = sorted({sample['hits'] for sample in kept})
    return (
        f'{label}: kept {len(kept)}/{len(samples)}  '
        f'cpu {median([sample["cpu_s"] for sample in kept]):.2f} s  '
        f'wall {median([sample["wall_s"] for sample in kept]):.2f} s  '
        f'probe cpu {median([sample["probe_cpu_s"] for sample in kept]):.2f} s  '
        f'probe wall {median([sample["probe_wall_s"] for sample in kept]):.2f} s  '
        f'hits {hits}'
    )


def run_comparison(args: argparse.Namespace) -> int:
    problem = check_paths(args)
    if problem:
        print(problem, file=sys.stderr)
        return 2
    collected = {'base': [], 'head': []}
    for first, second in schedule(args.rounds):
        for label in (first, second):
            collected[label].extend(_run_checkout(args, label))
    for label in ('base', 'head'):
        print(_summarize(label, collected[label], args.load_max))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    problem = validate(args)
    if problem:
        parser.error(problem)
    if args.worker:
        return run_worker(args)
    if args.dry_run:
        print(format_schedule(args))
        return 0
    return run_comparison(args)


if __name__ == '__main__':
    sys.exit(main())
