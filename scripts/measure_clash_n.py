"""Measure clash+report wall time (chunk B A5 / Lead 6053655132).

``KENFORMA_ROOT`` is the checkout to import (this script's parent if
unset). ``KenformaRunner.run`` of ``gen_scale_assembly`` ``distinct``
is **not** in the clash timer. Then one ``report_clashes(thin=True)``.

Each leg does one warm-up plus ``--repeats`` timed runs (default 3)
and prints the median and the min/max spread.

Hash form (same as the #3330 body)::

    sha256(json.dumps(payload, separators=(',', ':'), ensure_ascii=True))

    hits = sorted((str(a), str(b), round(float(distance_si), 12)))
    rows = sorted((str(a), str(b), str(note)))

``note`` is ``''`` or ``'nested · {mm:.3g} mm'``.

::

    KENFORMA_ROOT=/path python scripts/measure_clash_n.py 1000
    python scripts/measure_clash_n.py --cutover
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import statistics
import sys
import tempfile
import time
from pathlib import Path


def _root() -> Path:
    raw = os.environ.get('KENFORMA_ROOT')
    if raw:
        return Path(raw).resolve()
    return Path(__file__).resolve().parents[1]


def _prepare_path(root: Path) -> None:
    # Drop the empty cwd entry and a foreign checkout so this script
    # imports the tree KENFORMA_ROOT names.
    cleaned = []
    for item in sys.path:
        if item in ('', str(Path.cwd()), '/workspace') and item != str(root):
            continue
        cleaned.append(item)
    sys.path[:] = [str(root), str(root / 'scripts'), *cleaned]


def _hits_payload(report) -> list:
    return sorted(
        (str(c.a), str(c.b), round(float(c.distance_si), 12))
        for c in report.clashes
    )


def _rows_payload(rows) -> list:
    return sorted((str(a), str(b), str(note)) for a, b, note in rows)


def _digest(payload) -> str:
    blob = json.dumps(payload, separators=(',', ':'), ensure_ascii=True)
    return hashlib.sha256(blob.encode('utf-8')).hexdigest()


def _time_report(assembly):
    from kenforma.assembly.clash import last_clash_work, reset_clash_work
    from kenforma.ui.interference import clash_rows, report_clashes

    reset_clash_work()
    t0 = time.perf_counter()
    report = report_clashes(assembly, thin=True)
    wall = time.perf_counter() - t0
    work = last_clash_work()
    return wall, report, work


def _summarize(samples: list[float]) -> dict:
    ordered = sorted(samples)
    return {
        'n': len(ordered),
        'median': statistics.median(ordered),
        'min': ordered[0],
        'max': ordered[-1],
        'spread': ordered[-1] - ordered[0],
        'samples': ordered,
    }


def measure_n(n: int, *, repeats: int, seed: int, out_dir: Path) -> dict:
    import gen_scale_assembly as gen
    from kenforma.runner import KenformaRunner

    manifest = gen.generate(
        'distinct', n, out_dir, seed=seed, mates_per_instance=2,
    )
    result = KenformaRunner().run(manifest['forms']['explicit']['path'])
    if not result.success or result.assembly is None:
        raise SystemExit(result.errors or 'assembly did not build')
    assembly = result.assembly
    _time_report(assembly)  # warm-up
    walls = []
    report = None
    work = None
    for _ in range(repeats):
        wall, report, work = _time_report(assembly)
        walls.append(wall)
    from kenforma.ui.interference import clash_rows
    return {
        'n': n,
        'repeats': repeats,
        'timing': _summarize(walls),
        'hits': len(report.clashes),
        'hits_sha256': _digest(_hits_payload(report)),
        'clash_rows_sha256': _digest(_rows_payload(clash_rows(report))),
        'exact_pairs': work['exact_pairs'],
        'extrema': work['extrema'],
        'broad_pairs': work['broad_pairs'],
    }


def measure_cutover(*, repeats: int) -> list[dict]:
    """Serial vs forced pool around the 500-pair floor."""
    import importlib

    from kenforma.assembly.clash import find_clashes, reset_clash_work
    from kenforma.runner import KenformaRunner

    sys.path.insert(0, str(_root()))
    speed = importlib.import_module('tests.test_clash_report_speed')
    examples = _root() / 'examples'

    def _shipped(name):
        result = KenformaRunner().run(str(examples / name))
        if not result.success or result.assembly is None:
            raise SystemExit(name)
        return result.assembly

    with tempfile.TemporaryDirectory() as tmp:
        import gen_scale_assembly as gen
        manifest = gen.generate(
            'distinct', 40, Path(tmp), seed=0, mates_per_instance=2,
        )
        result = KenformaRunner().run(manifest['forms']['explicit']['path'])
        n40 = result.assembly
        factories = [
            ('starfighter', lambda: _shipped('starfighter.kenforma')),
            ('bolt_stack', lambda: _shipped('bolt_stack.kenforma')),
            ('n40_distinct', lambda: n40),
            ('five_hundred_cubes', speed._case_five_hundred_pairs),
        ]
        clash_mod = importlib.import_module('kenforma.assembly.clash')
        rows = []
        for name, factory in factories:
            assembly = factory()
            row = {'name': name}
            for label, workers, floor in (
                ('serial', '1', clash_mod._POOL_MIN_PAIRS),
                ('pool', '2', 1),
            ):
                os.environ['KENFORMA_CLASH_WORKERS'] = workers
                clash_mod._POOL_MIN_PAIRS = floor
                clash_mod._POOL_FALLBACK_LOGGED = False
                reset_clash_work()
                find_clashes(assembly)
                walls = []
                work = None
                for _ in range(repeats):
                    reset_clash_work()
                    t0 = time.perf_counter()
                    find_clashes(assembly)
                    walls.append(time.perf_counter() - t0)
                    work = clash_mod.last_clash_work()
                row[label] = {
                    'timing': _summarize(walls),
                    'exact_pairs': work['exact_pairs'],
                    'workers': workers,
                }
            rows.append(row)
    return rows


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument('n', nargs='?', type=int, default=1000)
    parser.add_argument('--repeats', type=int, default=3)
    parser.add_argument('--seed', type=int, default=0)
    parser.add_argument('--cutover', action='store_true')
    args = parser.parse_args(argv)
    root = _root()
    _prepare_path(root)
    os.environ.setdefault('KENFORMA_ROOT', str(root))
    if args.cutover:
        rows = measure_cutover(repeats=args.repeats)
        print(json.dumps(rows, indent=2))
        return 0
    with tempfile.TemporaryDirectory() as tmp:
        record = measure_n(
            args.n, repeats=args.repeats, seed=args.seed, out_dir=Path(tmp),
        )
    print(json.dumps(record, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
