"""Same-session timing helper for the #3381 inclusion-clip ratio gate.

One discarded warm-up of each arm, then N >= 5 interleaved pairs.
Pair *i* even is head (clipped Common) then the restored unclipped
Common; pair *i* odd is the reverse, so the unclipped path is not
always the warmer heap. The gate is the median of those per-run
``head/base`` ratios, not a single sample and not
``min(head)/min(base)``.
"""

from __future__ import annotations

import os
import statistics
import time
from dataclasses import dataclass


CLIP_MAX_RATIO = 0.60
CLIP_REPEATS = 5
REPEATS = CLIP_REPEATS


def _now():
    """Clock hook. Tests patch this, not ``time.perf_counter``."""
    return time.perf_counter()


@dataclass(frozen=True)
class ClipTiming:
    head_times: tuple
    base_times: tuple
    ratios: tuple
    head_min: float
    base_min: float
    ratio: float
    loadavg: tuple
    cpu_count: int | None
    occ_version: str


def _occ_version() -> str:
    try:
        import OCC
        return str(getattr(OCC, 'VERSION', '?'))
    except ImportError:
        return 'unavailable'


def _time_one(validate):
    started = _now()
    validate()
    return _now() - started


def time_inclusion_clip(validate_head, validate_base, *, repeats: int = REPEATS
                        ) -> ClipTiming:
    """Warm once, then interleave clipped head and unclipped Common."""
    if repeats < 5:
        raise ValueError(f'repeats must be >= 5, got {repeats}')
    validate_head()
    validate_base()

    head_times = []
    base_times = []
    ratios = []
    for pair in range(repeats):
        if pair % 2 == 0:
            head_elapsed = _time_one(validate_head)
            base_elapsed = _time_one(validate_base)
        else:
            base_elapsed = _time_one(validate_base)
            head_elapsed = _time_one(validate_head)
        head_times.append(head_elapsed)
        base_times.append(base_elapsed)
        ratios.append(
            head_elapsed / base_elapsed if base_elapsed else float('inf'))

    try:
        loadavg = tuple(os.getloadavg())
    except OSError:
        loadavg = ()
    return ClipTiming(
        head_times=tuple(head_times),
        base_times=tuple(base_times),
        ratios=tuple(ratios),
        head_min=min(head_times),
        base_min=min(base_times),
        ratio=statistics.median(ratios),
        loadavg=loadavg,
        cpu_count=os.cpu_count(),
        occ_version=_occ_version(),
    )
