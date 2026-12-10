"""Edit-the-last-feature timing against a kenforma tree on sys.path.

Works on main (whole-part cache only) and on head. Does not import
checkpoint APIs. Fresh cache dir per trial. Invoked by
``tests/pattern_benchmark.py --edit-last --compare-tree DIR``.
"""
from __future__ import annotations

import os
import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(sys.argv[1] if len(sys.argv) > 1 else '.').resolve()
sys.path.insert(0, str(ROOT))

from kenforma.export.step import FeatureEvaluator
from kenforma.runner import KenformaRunner

EXAMPLES = [
    Path(item) for item in sys.argv[2:]
] or [
    ROOT / 'examples' / 'micro_turbojet' / 'micro_turbojet_compressor.kenforma',
    ROOT / 'examples' / 'filleted_block.kenforma',
    ROOT / 'examples' / 'open_box.kenforma',
]
SI_KEYS = ('radius_si', 'depth_si', 'distance_si')
NON_SOLID = frozenset({
    'sketch', 'plane', 'datum', 'datum_plane', 'axis', 'point',
    'helix', 'polyline_path', 'wrapped_section',
})
REPEATS = 3


def last_nudgeable(part):
    for feature in reversed(list(part._features)):
        if feature.kind in NON_SOLID:
            continue
        params = feature.params or {}
        if any(params.get(key) for key in SI_KEYS):
            return feature
    raise SystemExit(f'no nudgeable feature on {part.name}')


def nudge(node, factor=1.05):
    params = node.params
    for key in SI_KEYS:
        value = params.get(key)
        if value:
            params[key] = float(value) * factor
            return key, params[key]
    raise SystemExit(f'no SI key on {node.name}')


def measure(path: Path) -> tuple[float, ...]:
    from kenforma.geometry.disk_cache import CACHE_DIR_ENV, reset_stats

    times = []
    for _ in range(REPEATS):
        tmp = tempfile.TemporaryDirectory(prefix='edit-last-main-')
        previous = os.environ.get(CACHE_DIR_ENV)
        os.environ[CACHE_DIR_ENV] = tmp.name
        try:
            reset_stats()
            result = KenformaRunner(solve_sketches=False).run(str(path))
            if not result.success or result.part is None:
                raise SystemExit(f'{path} did not build')
            part = result.part
            FeatureEvaluator(part).evaluate()
            node = last_nudgeable(part)
            nudge(node)
            reset_stats()
            started = time.perf_counter()
            FeatureEvaluator(part).evaluate()
            times.append(time.perf_counter() - started)
        finally:
            if previous is None:
                os.environ.pop(CACHE_DIR_ENV, None)
            else:
                os.environ[CACHE_DIR_ENV] = previous
            tmp.cleanup()
    return tuple(times)


def main() -> int:
    import OCC
    print(f'kenforma={__import__("kenforma").__file__}', file=sys.stderr)
    print(f'OCC.VERSION={OCC.VERSION}', file=sys.stderr)
    print('| Example | Tree | Time (s) | Trials (s) |')
    print('|---|---|---|---|')
    for path in EXAMPLES:
        path = Path(path)
        if not path.is_file():
            path = ROOT / path
        times = measure(path)
        median = statistics.median(times)
        trials = ' / '.join(f'{t:.4f}' for t in times)
        rel = path.relative_to(ROOT) if path.is_relative_to(ROOT) else path
        print(f'| `{rel}` | main | {median:.4f} | {trials} |')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
