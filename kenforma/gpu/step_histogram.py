"""
kenforma.gpu.step_histogram
===========================
Turning a debug-mode framebuffer into a steps-per-ray distribution.

Why this exists
---------------
The measured frame times are 0.830 ms for the bracket and 60.454 ms for
the volute casing at 2.10 Mpx — 72.8x the time for 17.8x the operations,
so cost grows as roughly ``ops^1.49``
(docs/gpu-frame-time-2026-09-07.md).

Superlinear because complexity raises *two* factors at once: each polygon
edge costs work per step, and a field built from many ``min()`` of edge
distances is a loose lower bound near concave regions, so the tracer takes
smaller steps and more of them. Frame cost pays the product.

Which factor dominates is the largest unmeasured term in Phase R1
(docs/phase-r1-renderer-design.md), and it decides whether the next lever
is fewer operations per step (a 2-D distance texture for polygon
profiles) or fewer steps per ray (an adaptive cap and a
distance-proportional epsilon). Stage 0 measures it.

What it does and does not count
-------------------------------
Primary rays only. ``marchThroughTransparent`` runs a second loop to find
what is behind a transparent body, and the debug mode does not
instrument it, so on a scene with transparency the real step total is
higher than what is reported here. Every part and assembly the benchmark
loads today is opaque, so for those the two are the same number.

The shader writes ``steps - 1`` into red, so 1..MAX_STEPS maps onto
0..255, and 255 into green on a hit. This module turns that back into
numbers. It is pure: the GL half is a framebuffer read, and everything
that can be wrong about the interpretation lives here where it can be
tested without a GPU.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np

#: Matches MAX_STEPS in kenforma/ui/gl/shaders.py. A ray that reaches it
#: did not converge; it ran out of budget.
MAX_STEPS = 256


@dataclass(frozen=True)
class StepStats:
    """The distribution of sphere-tracing steps over one frame."""
    rays:        int
    hits:        int
    misses:      int
    mean:        float
    median:      int
    p95:         int
    max:         int
    at_cap:      int                 # rays that used the whole budget
    counts:      np.ndarray = field(repr=False, default=None)

    @property
    def hit_fraction(self) -> float:
        return self.hits / self.rays if self.rays else 0.0

    @property
    def at_cap_fraction(self) -> float:
        return self.at_cap / self.rays if self.rays else 0.0


def histogram(rgba: np.ndarray) -> np.ndarray:
    """Counts of each step value, index ``i`` meaning ``i + 1`` steps.

    ``rgba`` is the raw debug framebuffer — any shape, as long as the last
    axis is the four bytes, or a flat buffer whose length is a multiple of
    four.
    """
    a = np.asarray(rgba, dtype=np.uint8).reshape(-1, 4)
    return np.bincount(a[:, 0], minlength=256)[:256]


def summarise(rgba: np.ndarray) -> StepStats:
    """Full statistics from a debug framebuffer.

    Hits and misses are separated because they mean different things: a
    miss that ran to the cap is a ray that marched the whole budget
    through empty space, which an early exit would reclaim for free,
    while a hit at the cap is geometry the tracer failed to resolve.
    """
    a = np.asarray(rgba, dtype=np.uint8).reshape(-1, 4)
    steps = a[:, 0].astype(np.int32) + 1        # the shader wrote steps-1
    hit = a[:, 1] > 127

    rays = int(steps.size)
    if rays == 0:
        return StepStats(0, 0, 0, 0.0, 0, 0, 0, 0, np.zeros(256, dtype=int))

    return StepStats(
        rays=rays,
        hits=int(hit.sum()),
        misses=int((~hit).sum()),
        mean=float(steps.mean()),
        median=int(np.median(steps)),
        p95=int(np.percentile(steps, 95)),
        max=int(steps.max()),
        at_cap=int((steps >= MAX_STEPS).sum()),
        counts=histogram(a),
    )


def format_report(stats: StepStats, label: str = '', bins: int = 8) -> str:
    """A human-readable block, including a coarse histogram.

    Binned rather than 256 rows because the shape is the point: a
    distribution clustered near zero says the tracer converges fast and
    the cost is per-step work; a long tail towards the cap says the
    opposite, and the two imply different next steps.
    """
    lines = []
    if label:
        lines.append(f'  {label}')
    if stats.rays == 0:
        lines.append('    no rays — nothing was rendered')
        return '\n'.join(lines)

    lines.append(f'    rays        {stats.rays:,}  '
                 f'({stats.hits:,} hit, {stats.misses:,} miss)')
    lines.append(f'    steps/ray   mean {stats.mean:.1f}   '
                 f'median {stats.median}   p95 {stats.p95}   '
                 f'max {stats.max}')
    lines.append(f'    at the cap  {stats.at_cap:,} rays '
                 f'({100 * stats.at_cap_fraction:.2f}%) used all '
                 f'{MAX_STEPS} steps')

    width = max(1, MAX_STEPS // bins)
    counts = stats.counts
    peak = max(1, int(counts.reshape(bins, width).sum(axis=1).max()))
    for b in range(bins):
        n = int(counts[b * width:(b + 1) * width].sum())
        bar = '#' * int(round(40 * n / peak))
        lines.append(f'    {b * width + 1:4d}-{(b + 1) * width:<4d} '
                     f'{n:>9,}  {bar}')
    return '\n'.join(lines)
