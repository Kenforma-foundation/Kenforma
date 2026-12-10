"""Same-session timing helper for the TJ-T8 phase-2 ratio gate.

One discarded warm-up ``clashes()`` call (process-wide ``brep_cache``,
LRU ``BREP_CACHE_LIMIT = 32``), then head and the restored main path
interleaved in one process, N >= 5 pairs. Pair *i* even is head then
base; pair *i* odd is base then head, so base is not always the warmer
heap. The gate is the median of those per-run ``head/base`` ratios,
not a single sample and not ``min(head)/min(base)``.
"""

from __future__ import annotations

import os
import statistics
import time
from dataclasses import dataclass

from kenforma.assembly.clash import main_clash_path


PHASE2_MAX_RATIO = 0.60
PHASE2_REPEATS = 5
REPEATS = PHASE2_REPEATS


def _now():
    """Clock hook. Tests patch this, not ``time.perf_counter``."""
    return time.perf_counter()


@dataclass(frozen=True)
class ClashTiming:
    head_times: tuple
    base_times: tuple
    ratios: tuple
    head_min: float
    base_min: float
    ratio: float
    loadavg: tuple
    cpu_count: int | None
    occ_version: str
    head_hits: tuple
    base_hits: tuple


def _hit_pairs(hits) -> tuple:
    return tuple(sorted((hit.a, hit.b, hit.distance_si) for hit in hits))


def _occ_version() -> str:
    try:
        import OCC
        return str(getattr(OCC, 'VERSION', '?'))
    except ImportError:
        return 'unavailable'


def _time_one(assembly, *, thin: bool, restore_main: bool):
    started = _now()
    if restore_main:
        with main_clash_path():
            hits = assembly.clashes(thin=thin)
    else:
        hits = assembly.clashes(thin=thin)
    return hits, _now() - started


def time_clashes(assembly, *, thin: bool = True, repeats: int = REPEATS
                 ) -> ClashTiming:
    """Warm once, then interleave head and the restored main path."""
    if repeats < 5:
        raise ValueError(f'repeats must be >= 5, got {repeats}')
    assembly.clashes(thin=thin)

    head_times = []
    base_times = []
    ratios = []
    head_hits = None
    base_hits = None
    for pair in range(repeats):
        if pair % 2 == 0:
            head_hits, head_elapsed = _time_one(
                assembly, thin=thin, restore_main=False)
            base_hits, base_elapsed = _time_one(
                assembly, thin=thin, restore_main=True)
        else:
            base_hits, base_elapsed = _time_one(
                assembly, thin=thin, restore_main=True)
            head_hits, head_elapsed = _time_one(
                assembly, thin=thin, restore_main=False)
        head_times.append(head_elapsed)
        base_times.append(base_elapsed)
        ratios.append(head_elapsed / base_elapsed if base_elapsed else float('inf'))

    head_min = min(head_times)
    base_min = min(base_times)
    median_ratio = statistics.median(ratios)
    try:
        loadavg = tuple(os.getloadavg())
    except OSError:
        loadavg = ()
    return ClashTiming(
        head_times=tuple(head_times),
        base_times=tuple(base_times),
        ratios=tuple(ratios),
        head_min=head_min,
        base_min=base_min,
        ratio=median_ratio,
        loadavg=loadavg,
        cpu_count=os.cpu_count(),
        occ_version=_occ_version(),
        head_hits=_hit_pairs(head_hits or ()),
        base_hits=_hit_pairs(base_hits or ()),
    )
