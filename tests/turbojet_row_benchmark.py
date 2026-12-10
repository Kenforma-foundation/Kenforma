"""Same-session four-row evaluate timing (#3402 harness style).

Times ``FeatureEvaluator.evaluate`` on the four micro-turbojet blade
rows. Reported time is the median of interleaved head / main pairs
when ``--main-tree`` is set. The bar is head ≤ 1.15 × main
(Lead 2, #3351 ruling 6069791399). Lead 12 Oct 2026 on #3410:
"Accept the slower build on #3410 and send it to review."
The harness still prints the ratio; the merge waiver is on the PR.

Measure under OCC 8.0.1 (``ci/occ-gate/occ-8.0.1.lock``)::

    python tests/turbojet_row_benchmark.py
    python tests/turbojet_row_benchmark.py --main-tree /path/to/main

Each trial is a fresh load plus evaluate. Pair *i* even: head then
main. Pair *i* odd: main then head. One untimed warm-up of each
tree runs first. BRepCheck is ``IsValid()`` only; the self-intersection
pin lives in ``test_micro_turbojet_airfoils_occ.py``.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.fixtures.micro_turbojet.airfoils import BLADE_ROW_FILES
from tests.pattern_benchmark import (
    OCC_LOCK,
    brepcheck_valid,
    host_info,
    measure_shape,
)

DEFAULT_REPEATS = 3
MAX_RATIO = 1.15
HEAD_LABEL = 'head'
MAIN_LABEL = 'main'


@dataclass(frozen=True)
class TreeTiming:
    label: str
    directory: Path
    median_s: float
    trials_s: tuple[float, ...]
    volume_mm3: float
    n_faces: int
    n_solids: int
    valid: bool
    self_intersection: int


def _load_four(directory: Path):
    from kenforma.runner import KenformaRunner

    runner = KenformaRunner(verbose=False)
    parts = []
    for name in BLADE_ROW_FILES:
        result = runner.run(str(directory / name))
        if not result.success or result.part is None:
            raise RuntimeError(
                f'{directory / name}: {getattr(result, "errors", None)}')
        parts.append(result.part)
    return parts


def _evaluate_four(parts):
    from kenforma.export.step import FeatureEvaluator

    shapes = []
    for part in parts:
        _, found = FeatureEvaluator(part).evaluate()
        if len(found) != 1:
            raise RuntimeError(f'{part.name}: {len(found)} solids')
        shapes.append(found[0])
    return shapes


def _self_intersection_count(shape) -> int:
    from OCC.Core.BOPAlgo import BOPAlgo_ArgumentAnalyzer

    analyzer = BOPAlgo_ArgumentAnalyzer()
    setter = getattr(analyzer, 'SetShape1', None) or analyzer.SetShape
    setter(shape)
    analyzer.SetSelfInterMode(True)
    analyzer.Perform()
    result = analyzer.GetCheckResult()
    if hasattr(result, 'Size'):
        return int(result.Size())
    return int(bool(analyzer.HasFaulty()))


def _time_tree(directory: Path, *, self_intersection: bool = False):
    started = time.perf_counter()
    parts = _load_four(directory)
    shapes = _evaluate_four(parts)
    elapsed = time.perf_counter() - started
    volume = 0.0
    n_faces = 0
    n_solids = 0
    valid = True
    crossings = 0
    for shape in shapes:
        vol, faces, solids, ok = measure_shape(shape)
        volume += vol
        n_faces += faces
        n_solids += solids
        valid = valid and ok and brepcheck_valid(shape)
        if self_intersection:
            crossings += _self_intersection_count(shape)
    return elapsed, volume, n_faces, n_solids, valid, crossings


def run_same_session(
    head_dir: Path,
    main_dir: Path | None,
    *,
    repeats: int = DEFAULT_REPEATS,
    warmup: bool = True,
) -> list[TreeTiming]:
    if repeats < 1:
        raise ValueError(f'repeats must be >= 1, got {repeats}')
    trees = [(HEAD_LABEL, Path(head_dir))]
    if main_dir is not None:
        trees.append((MAIN_LABEL, Path(main_dir)))
    if warmup:
        for _label, directory in trees:
            _time_tree(directory)
    samples = {label: [] for label, _directory in trees}
    metrics = {}
    if main_dir is None:
        order = [(HEAD_LABEL, Path(head_dir))]
        for _repeat in range(repeats):
            for label, directory in order:
                timed = _time_tree(directory)
                samples[label].append(timed[0])
                metrics[label] = timed[1:]
    else:
        head = Path(head_dir)
        main = Path(main_dir)
        for repeat in range(repeats):
            pair = (
                ((HEAD_LABEL, head), (MAIN_LABEL, main))
                if repeat % 2 == 0
                else ((MAIN_LABEL, main), (HEAD_LABEL, head))
            )
            for label, directory in pair:
                timed = _time_tree(directory)
                samples[label].append(timed[0])
                metrics[label] = timed[1:]
    rows = []
    for label, directory in trees:
        times = tuple(samples[label])
        volume, n_faces, n_solids, valid, crossings = metrics[label]
        rows.append(TreeTiming(
            label=label,
            directory=directory,
            median_s=statistics.median(times),
            trials_s=times,
            volume_mm3=volume,
            n_faces=n_faces,
            n_solids=n_solids,
            valid=valid,
            self_intersection=crossings,
        ))
    return rows


def format_markdown(rows: list[TreeTiming], *, repeats: int = DEFAULT_REPEATS) -> str:
    info = host_info()
    cpus = 'unknown' if info.cpu_count is None else str(info.cpu_count)
    lines = [
        '# Micro-turbojet four-row evaluate benchmark',
        '',
        f'OCC.VERSION: {info.occ_version}',
        f'cpu_count: {cpus}',
        f'Machine: {info.hostname} ({info.machine})',
        f'Lock: `{OCC_LOCK.as_posix()}`',
        f'Repeats: {repeats} (median). Pair order alternates when main '
        'is present. Warm-up is untimed.',
        'Clock is load + ``FeatureEvaluator.evaluate`` of the four '
        'fixture blade rows. BRepCheck is `IsValid()` only.',
        f'Bar: head median ≤ {MAX_RATIO:.2f} × same-session main '
        '(#3351 ruling 6069791399).',
        '',
        '| Tree | Time (s) | Trials (s) | Volume (mm³) | Faces | '
        'Solids | BRepCheck | Self-x |',
        '|------|----------|------------|--------------|-------|'
        '--------|-----------|--------|',
    ]
    for row in rows:
        trials = ' / '.join(f'{t:.4f}' for t in row.trials_s)
        valid = 'valid' if row.valid else 'invalid'
        lines.append(
            f'| `{row.label}` | {row.median_s:.4f} | {trials} | '
            f'{row.volume_mm3:.6f} | {row.n_faces} | {row.n_solids} | '
            f'{valid} | {row.self_intersection} |'
        )
    by_label = {row.label: row for row in rows}
    if HEAD_LABEL in by_label and MAIN_LABEL in by_label:
        head = by_label[HEAD_LABEL].median_s
        main = by_label[MAIN_LABEL].median_s
        ratio = head / main if main > 0.0 else float('inf')
        bar = MAX_RATIO * main
        lines.extend([
            '',
            f'head/main = {ratio:.4f}  (bar {MAX_RATIO:.2f}, '
            f'+15% wall {bar:.4f} s)',
        ])
    return '\n'.join(lines) + '\n'


def ratio_ok(rows: list[TreeTiming]) -> bool:
    by_label = {row.label: row for row in rows}
    if HEAD_LABEL not in by_label or MAIN_LABEL not in by_label:
        return True
    head = by_label[HEAD_LABEL].median_s
    main = by_label[MAIN_LABEL].median_s
    if main <= 0.0:
        return False
    return head <= MAX_RATIO * main


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description='Time the four turbojet blade rows against main.')
    parser.add_argument(
        '--head-tree', type=Path,
        default=REPO_ROOT / 'tests' / 'fixtures' / 'micro_turbojet',
        help='Directory with the four head blade-row files.')
    parser.add_argument(
        '--main-tree', type=Path, default=None,
        help='Directory with main\'s four blade-row files (same session).')
    parser.add_argument(
        '--repeats', type=int, default=DEFAULT_REPEATS,
        help='Trials per tree; reported time is the median (default: 3).')
    return parser.parse_args(argv)


def main(argv=None) -> int:
    args = _parse_args(argv)
    try:
        info = host_info()
    except Exception as exc:
        print(f'pythonocc-core is required: {exc}', file=sys.stderr)
        return 2
    print(f'OCC.VERSION={info.occ_version}', file=sys.stderr)
    rows = run_same_session(
        args.head_tree, args.main_tree, repeats=args.repeats)
    sys.stdout.write(format_markdown(rows, repeats=args.repeats))
    if not ratio_ok(rows):
        print('FAIL: head is over +15% of same-session main', file=sys.stderr)
        return 1
    for row in rows:
        if not row.valid or row.self_intersection:
            print(
                f'FAIL: {row.label} valid={row.valid} '
                f'self-x={row.self_intersection}',
                file=sys.stderr)
            return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
