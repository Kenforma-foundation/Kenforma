"""Same-session timing helper for the fixture-row lofted/extruded ratio gate.

One discarded warm-up evaluate of each arm (load + evaluate; the
warm-up is not timed), then N >= 5 interleaved pairs. Pair *i* even
is lofted (head) then extruded (base); pair *i* odd is extruded then
lofted, so base is not always the warmer heap. Each timed sample
loads first, then clocks only ``evaluate(parts)`` with ``_now``.
The gate is the median of those per-run ``head/base`` ratios, not a
single sample and not ``min(head)/min(base)``.
"""

from __future__ import annotations

import statistics
import time
from dataclasses import dataclass


FIXTURE_ROW_REPEATS = 5


def _now():
    """Clock hook. Tests patch this, not ``time.perf_counter``."""
    return time.perf_counter()


@dataclass(frozen=True)
class FixtureRowTiming:
    head_times: tuple
    base_times: tuple
    ratios: tuple
    ratio: float
    head_min: float
    base_min: float


def _time_evaluate(load_fn, evaluate_fn):
    parts = load_fn()
    started = _now()
    evaluate_fn(parts)
    return _now() - started


def time_fixture_rows(load_head, load_base, evaluate_fn,
                      *, repeats: int = FIXTURE_ROW_REPEATS) -> FixtureRowTiming:
    """Warm once, then interleave lofted and extruded four-row evaluates."""
    if repeats < 5:
        raise ValueError(f'repeats must be >= 5, got {repeats}')
    # Warm-up is a full load+evaluate of each arm; not timed.
    evaluate_fn(load_head())
    evaluate_fn(load_base())

    head_times = []
    base_times = []
    ratios = []
    for pair in range(repeats):
        if pair % 2 == 0:
            head_elapsed = _time_evaluate(load_head, evaluate_fn)
            base_elapsed = _time_evaluate(load_base, evaluate_fn)
        else:
            base_elapsed = _time_evaluate(load_base, evaluate_fn)
            head_elapsed = _time_evaluate(load_head, evaluate_fn)
        head_times.append(head_elapsed)
        base_times.append(base_elapsed)
        ratios.append(
            head_elapsed / base_elapsed if base_elapsed else float('inf'))

    return FixtureRowTiming(
        head_times=tuple(head_times),
        base_times=tuple(base_times),
        ratios=tuple(ratios),
        ratio=statistics.median(ratios),
        head_min=min(head_times),
        base_min=min(base_times),
    )
