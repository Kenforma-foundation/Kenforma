#!/usr/bin/env python3
"""Frame profile for micro_turbojet, for a laptop GPU.

The sandbox cannot measure Lead's GPU. This script is what to run on
the laptop. It drives the real viewport: one full-screen SDF march per
frame and ``enable_gpu_timing('timer_query')``. Section timing is
off unless ``--sections`` is passed. That flag sets
``KENFORMA_GL_DEBUG=1``. The default leaves the variable alone.

What it records, per frame
--------------------------
``_frame_times_ms`` (CPU time inside ``paintGL``, before the timer-query
read), ``_gpu_times_ms`` (``GL_TIME_ELAPSED`` around the march),
``wait_ms`` (the blocking read of that query), the framebuffer size in
device pixels, and ``last_tier_counts`` (traced, bricked, skipped).

With ``--sections`` it also records the CPU submit split of
``paintGL``: culling and tiering, uniform and table uploads, rebind
(program, VAO, and the per-frame sampler bind), and the imported-mesh
draw (``imported_mesh_ms``). Those sections attribute whichever call
blocked; they are not the frame cost. A driver stall often lands in
``glClear`` or a texture upload. The sketch-label overlay is a
separate widget; its paint is ``label_overlay_ms``. The flag is
debug-only. Unset, paint is unchanged.

The run
-------
1. Orbit about 240 frames at the widget's framebuffer.
2. The same orbit at 50% width and 50% height (about 4x fewer pixels).
   ``select_tiers`` and the brick tiers depend on width and height, so
   the half run is a fragment test only when it traces the same
   instances. A tier-count mismatch is ``inconclusive``.
3. One step-count frame and one leaf-count frame at the framed pose.
4. The full-size orbit again with fastener instances forced off-camera
   so the CPU cull can stamp them ``TIER_SKIP``. Names matching screw,
   nut, bolt, washer, fastener, or rivet. Bearings stay traced. The
   first-paint LOD branch ignores ``_assembly_bounds``, so the hide is
   checked against the renderer's skipped count. The BVH node boxes
   are not edited: the GPU delta is SDF cost, not traversal.

``wall_ms`` is this harness's wait from its own ``update()`` until the
paint. It is not the app's repaint rate. On the current viewport
``wait_ms`` is the blocking ``GL_QUERY_RESULT`` read inside
``_read_query_ns``, not a swap wait: the read does not return until
the GPU finishes, so a stalled previous swap is charged here. A GPU
median at least twice ``cpu_ms`` is GPU-bound: ``fragment`` when
``f >= 0.8``, otherwise ``mixed``. ``f = (1 - 1/r) / (1 - 1/p)``.
Cadence is reported only when every frame was an ``update()``, nothing
timed out, and ``wall_ms`` is more than twice ``cpu_ms + wait_ms``.

The default request is ``sustained``. That calls
``run_sustained(n, warmup_s)``: ``paintGL`` back to back with no
swap, after at least two seconds of discarded frames. A viewport
without that method is an error. The harness does not switch to
``update()`` on its own. An update-driven run withholds its verdict
when the window is not exposed or the effective swap interval is not
0: a vsync'd swap of a window that cannot be scanned out is paced at
about 1 Hz and leaves the GPU at P8. It also withholds when that
blocking query-read wait exceeds five times the GPU time.
A sustained run does not use the late-result count: under
``run_sustained`` almost every timer result arrives on a later paint,
so ``gpu_query_accounting()['late']`` is about two per frame (the
elapsed query and the draw query). The sustained gate is
``dropped == 0`` and ``wall_ms_per_frame`` within 5% of the median
``paint_ms``. ``throttle_ms`` is the per-frame blocking read of the
oldest in-flight query, printed next to ``paint_ms``. A missing
``gpu_query_accounting``, ``wall_ms_per_frame``, or ``throttle_ms``
is an error on this drive.
``--sections`` turns that debug paint on. A sustained verdict is
withheld while it is on, including when ``KENFORMA_GL_DEBUG`` was
already set outside the harness: the resident-binding check issues
three ``glGetIntegerv`` calls per frame, which Lead's baseline did
not measure. ``--novsync`` sets ``__GL_SYNC_TO_VBLANK=0`` and requests
swap interval 0 before ``QApplication`` starts.

Clocks come from NVML when ``pynvml`` imports, otherwise from one
background ``nvidia-smi -lms 100`` process, joined to frames by
timestamp. A subprocess per frame is not used. The query also asks
for ``clocks_event_reasons`` (or ``clocks_throttle_reasons`` when
that is the name the driver has). A driver with neither still
records clocks. ``gpu_idle`` and ``hw_slowdown`` are bad.
``sw_power_cap`` is the laptop power limit and is not. If the
graphics clock is below 60% of ``clocks.max.gr`` on more than 20%
of the frames that have a usable clock, or fewer than half the
recorded frames have one, the numbers are not a bottleneck verdict.
P-state is recorded and is not that gate: a 50 W laptop holds P4
under load, around 77–90% of the boost max.

Try these first on the laptop:
  __GL_SYNC_TO_VBLANK=0
  the window in the foreground and unoccluded
  AC power

Offscreen, llvmpipe, softpipe, and ``LIBGL_ALWAYS_SOFTWARE`` are written
with ``representative: false``. Those numbers are not the laptop's.

Usage
-----
::

    python scripts/profile_micro_turbojet_frame.py \\
        /path/to/micro_turbojet.kenforma \\
        --width 1280 --height 720 --frames 240 \\
        --out micro_turbojet_frame.json

The example is not in this repo. Pass the path, or set
``KENFORMA_MICRO_TURBOJET``.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
import threading
import time
from pathlib import Path

# Set in ``main`` before the viewport module is imported, so the
# process-cached debug flag sees it. Importing this module for the
# verdict helpers must not turn the flag on.

_FASTENER = re.compile(
    r'(screw|nut|bolt|washer|fastener|rivet)', re.IGNORECASE)
# Far enough that an orbit around a metre-scale engine never sees it.
# ``select_tiers`` then stamps TIER_SKIP and the leaf returns before
# the part SDF. This is a measurement-only edit of the loaded bounds.
_HIDDEN_BOUNDS = (
    (1.0e6, 1.0e6, 1.0e6),
    (1.0e6 + 1.0e-3, 1.0e6 + 1.0e-3, 1.0e6 + 1.0e-3),
)

_SOFTWARE_RENDERERS = ('llvmpipe', 'softpipe', 'swrast', 'lavapipe')
_HEADLESS_PLATFORMS = ('offscreen', 'minimal', 'vnc', 'linuxfb')

# GPU time at least twice the paintGL CPU time is a GPU-bound frame.
# ``f`` is the share of that GPU time that scales with pixels. At or
# above this, the frame is fragment work; below it, mixed.
_GPU_OVER_CPU = 2.0
_FRAGMENT_F = 0.8
_DRIVES = ('sustained', 'update')
# Discarded back-to-back frames before a sustained recording. Long
# enough for a downclocked GPU to leave P8.
_SUSTAINED_WARMUP_S = 2.0
# A recorded frame is off the sustained clocks when graphics clocks
# are under this fraction of clocks.max.gr, or when the driver
# reports gpu_idle or hw_slowdown. sw_power_cap is not a failure.
# P-state is not a gate. More than this share of usable frames
# withholds the bottleneck verdict. Usable under half of recorded
# frames withholds it as clocks unknown. A sample with no max clock
# and no idle or hw-slowdown reason cannot say, and is not bad.
_CLOCK_GR_FLOOR = 0.60
_CLOCK_BAD_FRACTION = 0.20
_CLOCK_MIN_COVERAGE = 0.50
_CLOCK_NOTE = 'clocks not sustained: numbers not trustworthy'
_CLOCK_REASON_NAMES = ('gpu_idle', 'hw_slowdown', 'sw_power_cap')
_SMI_BASE_FIELDS = (
    'pstate', 'clocks.gr', 'clocks.mem', 'clocks.max.gr', 'clocks.max.mem',
)
# clocks_event_reasons is the current nvidia-smi name.
# clocks_throttle_reasons is the older one. None keeps clocks only.
_SMI_REASON_PREFIXES = ('clocks_event_reasons', 'clocks_throttle_reasons')
_REASON_BITS = (
    ('gpu_idle', (
        'nvmlClocksEventReasonGpuIdle',
        'nvmlClocksThrottleReasonGpuIdle',
    ), 0x1),
    ('hw_slowdown', (
        'nvmlClocksEventReasonHwSlowdown',
        'nvmlClocksThrottleReasonHwSlowdown',
    ), 0x8),
    ('sw_power_cap', (
        'nvmlClocksEventReasonSwPowerCap',
        'nvmlClocksThrottleReasonSwPowerCap',
    ), 0x4),
)
_VERDICT_WITHHELD = 'verdict withheld'
_TIMING_KEYS = (
    'swapInterval', 'effectiveSwapInterval', 'windowState',
    'isActiveWindow', 'isVisible', 'isExposed', 'refreshRate', 'screen',
)
# Names #2583 may use for the same fields. The JSON stores the
# canonical key on the left.
_TIMING_ALIASES = {
    'effectiveSwapInterval': (
        'effectiveSwapInterval', 'swapIntervalEffective',
        'effective_swap_interval',
    ),
    'windowState': ('windowState', 'window_state'),
    'isActiveWindow': ('isActiveWindow', 'is_active_window'),
}
_RUN_CONDITIONS = (
    'Try these first on the laptop:\n'
    '  __GL_SYNC_TO_VBLANK=0   (or pass --novsync)\n'
    '  the window in the foreground and unoccluded\n'
    '  AC power'
)
# A blocking GL_QUERY_RESULT read this many times the GPU median is
# the instrument stalling, not a frame the verdict can use.
_QUERY_WAIT_FACTOR = 5.0
_BLOCKING_WAIT_LABEL = 'blocking query-read wait'
# Sustained throughput: wall_ms_per_frame against the median paint_ms.
# Exactly 5% still matches. The late-result count is not this gate.
_SUSTAINED_WALL_TOL = 0.05
_THROTTLE_LABEL = 'blocking read of the oldest query slot'
_SECTIONS_REASON = 'sections/debug paint is on'
_MISSING = object()
_NVML_INTERVAL_S = 0.05
# A GPU median within this of k * (1000/Hz) can be a swap quantised to
# that many vblanks. 66.7 ms is four 60 Hz vblanks.
_VBLANK_TOL_MS = 0.5
_TIER_KEYS = ('traced', 'bricked', 'skipped', 'other')


def _repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


def resolve_assembly_path(explicit: str | None) -> Path | None:
    """The micro_turbojet file, or None when this machine has no copy."""
    candidates = []
    if explicit:
        candidates.append(Path(explicit))
    env = os.environ.get('KENFORMA_MICRO_TURBOJET')
    if env:
        candidates.append(Path(env))
    candidates.append(
        Path('/tmp/kenforma-profile/examples/micro_turbojet.kenforma'))
    candidates.append(_repo_root() / 'examples' / 'micro_turbojet.kenforma')
    for path in candidates:
        if path.is_file():
            return path
    return None


def _median(values: list[float]) -> float | None:
    nums = [float(v) for v in values if v is not None and math.isfinite(v)]
    if not nums:
        return None
    return float(statistics.median(nums))


def _p10(values) -> float | None:
    """10th percentile of finite numbers. One sample is that sample."""
    nums = [
        float(v) for v in values
        if isinstance(v, (int, float)) and math.isfinite(v)
    ]
    if not nums:
        return None
    if len(nums) == 1:
        return nums[0]
    return float(statistics.quantiles(nums, n=10, method='inclusive')[0])


def _summarise(values: list[float]) -> dict:
    nums = [float(v) for v in values if v is not None and math.isfinite(v)]
    if not nums:
        return {}
    ordered = sorted(nums)
    n = len(ordered)

    def pct(q: float) -> float:
        return ordered[min(n - 1, max(0, int(round(q * (n - 1)))))]

    return {
        'n': n,
        'mean': sum(ordered) / n,
        'median': pct(0.50),
        'p95': pct(0.95),
        'min': ordered[0],
        'max': ordered[-1],
    }


def pixel_scale_fraction(gpu_ratio, pixel_ratio) -> float | None:
    """Share of GPU time that scales with pixels.

    Two points, ``gpu = fixed + k * pixels``. With ``r`` the GPU ratio
    and ``p`` the pixel ratio, that share is ``(1 - 1/r) / (1 - 1/p)``.
    """
    if gpu_ratio is None or pixel_ratio is None:
        return None
    r = float(gpu_ratio)
    p = float(pixel_ratio)
    if not math.isfinite(r) or not math.isfinite(p) or r <= 0 or p <= 1:
        return None
    return (1.0 - 1.0 / r) / (1.0 - 1.0 / p)


def tier_signature(counts: dict | None) -> tuple | None:
    """``(traced, bricked, skipped, other)`` or None when there is no histogram."""
    if not counts:
        return None
    return tuple(int(counts.get(key, 0)) for key in _TIER_KEYS)


def instance_count(counts: dict | None) -> int | None:
    sig = tier_signature(counts)
    if sig is None:
        return None
    return int(sum(sig))


def frames_trace_same(full_rows, half_rows) -> dict:
    """Whether paired frames culled the same instances.

    ``select_tiers`` and the brick tiers take width and height, so a
    half-resolution orbit can drop instances the full orbit traced.
    That inflates the GPU ratio. No paired frames means the comparison
    was not made (the half pass did not run).
    """
    pairs = 0
    mismatches = 0
    for full, half in zip(full_rows or [], half_rows or []):
        if full.get('timeout') or half.get('timeout'):
            continue
        sig_full = tier_signature(full.get('tiers'))
        sig_half = tier_signature(half.get('tiers'))
        if sig_full is None or sig_half is None:
            continue
        pairs += 1
        if sig_full != sig_half:
            mismatches += 1
    return {
        'paired_frames': pairs,
        'tier_mismatches': mismatches,
        'same': (pairs > 0 and mismatches == 0),
        'compared': pairs > 0,
    }


def median_paired_gpu_ratio(full_rows, half_rows) -> float | None:
    """Median of per-frame ``gpu_full / gpu_half`` at the same orbit step.

    Less noisy than the ratio of the two medians over a long orbit.
    """
    ratios = []
    for full, half in zip(full_rows or [], half_rows or []):
        if full.get('timeout') or half.get('timeout'):
            continue
        gpu_full = full.get('gpu_ms')
        gpu_half = half.get('gpu_ms')
        if gpu_full is None or gpu_half is None:
            continue
        if not math.isfinite(gpu_full) or not math.isfinite(gpu_half):
            continue
        if gpu_half <= 0:
            continue
        ratios.append(float(gpu_full) / float(gpu_half))
    return _median(ratios)


def harness_cadence_measurable(run: dict | None) -> bool:
    """``wall_ms`` is this script's wait, and only then.

    ``drive_one_frame`` times from its own ``update()`` until the paint.
    A ``grabFramebuffer`` fallback includes a readback, and a timeout is
    the script giving up. Neither is the app's repaint rate.
    """
    if not run:
        return False
    if int(run.get('timeouts') or 0) > 0:
        return False
    rows = [row for row in (run.get('rows') or []) if not row.get('timeout')]
    if not rows:
        return False
    return all(row.get('drive') == 'update' for row in rows)


def hide_effect(full_counts, hidden_counts, applied: int) -> dict:
    """Whether the renderer actually skipped the fasteners we moved.

    The first-paint LOD branch ignores ``_assembly_bounds``, so a bounds
    edit can be a silent no-op. The check is the skipped count the
    viewport recorded, not the GPU time. The BVH node boxes are
    unchanged, so rays still enter those leaves: a GPU delta is SDF
    cost only, not traversal.
    """
    full_skipped = None if not full_counts else int(full_counts.get('skipped') or 0)
    hidden_skipped = (
        None if not hidden_counts else int(hidden_counts.get('skipped') or 0)
    )
    asked = int(applied or 0)
    took = (
        asked > 0
        and full_skipped is not None
        and hidden_skipped is not None
        and hidden_skipped >= full_skipped + asked
    )
    if asked <= 0:
        plain = 'hide not applied: no fastener bounds were edited'
    elif took:
        plain = (
            f'hide took effect: skipped {hidden_skipped} '
            f'(full pass skipped {full_skipped}, plus {asked} fasteners)'
        )
    else:
        plain = (
            f'hide not applied: renderer skipped {hidden_skipped}, '
            f'full pass skipped {full_skipped}, bounds edit asked for '
            f'{asked} more. The first-paint LOD branch ignores '
            f'_assembly_bounds.'
        )
    return {
        'full_skipped': full_skipped,
        'hidden_skipped': hidden_skipped,
        'hidden_applied': asked,
        'hide_took_effect': took,
        'plain': plain,
        'delta_measures': (
            'SDF cost of the hidden fasteners only. The BVH node boxes '
            'are unchanged, so rays still enter those leaves. The '
            'hidden-minus-full GPU delta is not traversal cost.'
        ),
    }


def vblank_hit(ms, refresh_hz, tol_ms: float = _VBLANK_TOL_MS) -> dict | None:
    """How close ``ms`` is to a whole number of vblanks."""
    if ms is None or refresh_hz is None:
        return None
    hz = float(refresh_hz)
    sample = float(ms)
    if not math.isfinite(hz) or not math.isfinite(sample) or hz <= 0:
        return None
    period = 1000.0 / hz
    k = int(round(sample / period))
    delta = abs(sample - k * period) if k >= 1 else None
    return {
        'k': k,
        'period_ms': period,
        'delta_ms': delta,
        'near': k >= 1 and delta is not None and delta <= tol_ms,
    }


def possible_vsync_quantisation(gpu_full, gpu_half, refresh_hz) -> bool:
    """Both medians sit on a vblank multiple.

    A fragment-bound 66.7 ms frame falls toward a quarter of that at
    half resolution. A swap quantised to 60 Hz steps between multiples
    of 16.7 ms and does not show that drop. 66.7 ms is four 60 Hz
    vblanks.
    """
    full = vblank_hit(gpu_full, refresh_hz)
    half = vblank_hit(gpu_half, refresh_hz)
    return bool(full and half and full['near'] and half['near'])


def gpu_time_split(gpu_ms, fraction) -> tuple[float | None, float | None]:
    """Resolution-independent milliseconds, then the per-pixel share.

    ``gpu_ms * (1 - f)`` does not scale with the framebuffer.
    ``gpu_ms * f`` does.
    """
    if gpu_ms is None or fraction is None:
        return None, None
    gpu = float(gpu_ms)
    share = float(fraction)
    if not math.isfinite(gpu) or not math.isfinite(share):
        return None, None
    return gpu * (1.0 - share), gpu * share


def cadence_applies(*, drive, timeouts, wall_ms, cpu_ms, wait_ms) -> bool:
    """Whether the harness wait is the thing being measured.

    ``wall_ms`` is this script's time from ``update()`` to the paint.
    It says nothing about the app unless the drive really was
    ``update``, nothing timed out, and that wait exceeds twice the
    CPU paint plus the timer-query read.
    """
    if drive != 'update':
        return False
    if int(timeouts or 0) != 0:
        return False
    if wall_ms is None:
        return False
    wall = float(wall_ms)
    cpu = float(cpu_ms or 0.0)
    wait = float(wait_ms or 0.0)
    if not (math.isfinite(wall) and math.isfinite(cpu) and math.isfinite(wait)):
        return False
    return wall > 2.0 * (cpu + wait)


def classify_bottleneck(*, gpu_full, gpu_half, pixel_ratio,
                        cpu_ms, wall_ms=None, wait_ms=None,
                        gpu_ratio=None, tiers_differ=False,
                        drive=None, timeouts=0) -> dict:
    """Name the bottleneck from one scale sweep.

    ``cpu_ms`` is the whole ``paintGL`` before the timer-query read,
    not the debug section sum. The section sum leaves out ``clear_ms``
    and ``draw_submit_ms``, which is where a driver stall lands.

    ``inconclusive`` when the half-resolution run did not trace the
    same instances. The ratio is then not a pixel test.

    GPU-bound when ``gpu_ms >= 2 * cpu_ms``. ``f = (1 - 1/r) / (1 - 1/p)``
    is the fraction of that GPU time that scales with pixels.
    ``fragment`` when ``f >= 0.8``, otherwise ``mixed``. ``gpu_ms * (1 - f)``
    is the resolution-independent part. ``gpu_ms * f`` is the per-pixel part.

    ``CPU paint path`` when that CPU time is at least the GPU median
    and the frame is not already GPU-bound.

    ``cadence`` only when ``drive == 'update'``, there are zero
    timeouts, and ``wall_ms > 2 * (cpu_ms + wait_ms)``. ``wall_ms`` is
    the harness wait, not the app's repaint rate.
    """
    if gpu_ratio is None and gpu_full and gpu_half and gpu_half > 0:
        gpu_ratio = float(gpu_full) / float(gpu_half)
    elif gpu_ratio is not None:
        gpu_ratio = float(gpu_ratio)
    pixels = float(pixel_ratio) if pixel_ratio else None
    cpu = float(cpu_ms) if cpu_ms else 0.0
    gpu = float(gpu_full) if gpu_full else 0.0
    fraction = pixel_scale_fraction(gpu_ratio, pixels)
    fixed_ms, scaled_ms = gpu_time_split(gpu_full, fraction)

    verdict = 'unmeasured'
    reason = ''
    if tiers_differ:
        verdict = 'inconclusive'
        reason = 'tiers changed with resolution'
    elif gpu > 0 and gpu >= _GPU_OVER_CPU * cpu:
        if fraction is not None and fraction >= _FRAGMENT_F:
            verdict = 'fragment'
            reason = (
                f'gpu_ms >= {_GPU_OVER_CPU:g}*cpu_ms and '
                f'f >= {_FRAGMENT_F}'
            )
        else:
            verdict = 'mixed'
            reason = (
                f'gpu_ms >= {_GPU_OVER_CPU:g}*cpu_ms and '
                f'f < {_FRAGMENT_F}'
            )
    elif gpu > 0 and cpu >= gpu:
        verdict = 'CPU paint path'
        reason = 'cpu_ms is the whole paintGL, and it is at least the GPU median'
    elif gpu <= 0 and cpu > 0:
        verdict = 'CPU paint path'
        reason = 'no GPU time; cpu_ms is the whole paintGL'
    elif cadence_applies(
            drive=drive, timeouts=timeouts, wall_ms=wall_ms,
            cpu_ms=cpu_ms, wait_ms=wait_ms):
        verdict = 'cadence'
        reason = (
            'harness update-to-paint wait, not the app repaint rate'
        )

    return {
        'verdict': verdict,
        'reason': reason,
        'gpu_ratio_full_over_half': gpu_ratio,
        'pixel_ratio_full_over_half': pixels,
        'pixel_scale_fraction': fraction,
        'resolution_independent_ms': fixed_ms,
        'per_pixel_ms': scaled_ms,
        'cpu_paint_ms': cpu_ms,
        'gpu_full_ms': gpu_full,
        'gpu_half_ms': gpu_half,
        'wall_ms': wall_ms,
        'wait_ms': wait_ms,
        'drive': drive,
        'timeouts': int(timeouts or 0),
        'tiers_differ': bool(tiers_differ),
        'rule': (
            'GPU-bound when gpu_ms >= '
            f'{_GPU_OVER_CPU:g}*cpu_ms; '
            'f = (1 - 1/r) / (1 - 1/p); '
            f'fragment when f >= {_FRAGMENT_F}, otherwise mixed; '
            'resolution-independent ms is gpu_ms*(1-f); '
            'per-pixel ms is gpu_ms*f; '
            'CPU paint path when cpu_ms (all of paintGL) >= GPU ms '
            'and the frame is not GPU-bound; '
            'inconclusive when the half run traces different instances; '
            "cadence only when drive == 'update', timeouts == 0, and "
            'wall_ms > 2*(cpu_ms + wait_ms). wall_ms is the harness wait'
        ),
    }


def fps_readout() -> dict:
    """What a displayed 15.0 is, and where that number is computed.

    There is no fps widget in ``kenforma/ui``. The render benchmark's
    fps is ``1000 / gpu_median_ms``, not paints per second.
    """
    return {
        'ui_widget': False,
        'counts': '1000 / gpu_median_ms',
        'not': 'paints per second',
        'references': [
            'scripts/run_render_benchmark.py fps_from_gpu_median_ms '
            'returns 1000.0 / median_ms',
            'scripts/run_render_benchmark.py orbit helper sets '
            'fps = 1000.0 / gpu_ms from gpu_frame_time_stats median',
            'kenforma/ui/gl/viewport.py paintGL: _frame_times_ms is CPU '
            'time around _paint_frame; _gpu_times_ms is GL_TIME_ELAPSED',
        ],
        'cadence_timers_in_ui': (
            'No 15 Hz repaint timer. The chip flash is 180 ms '
            '(kenforma/ui/viewport.py flash_mode_chip) and the recovery '
            'and run timers are 500 ms (kenforma/ui/mainwindow.py). '
            'QOpenGLWidget paints when update() is called.'
        ),
        'reading_of_15': (
            'A displayed 15.0 from 1000/gpu_ms is a GPU median of '
            '66.7 ms, not a 15 Hz timer and not a count of paints. '
            '66.7 ms is also four 60 Hz vblanks, so the same number '
            'can be swap quantisation. Dividing 1000 by _frame_times_ms '
            'would report the CPU submit rate, which the viewport '
            'comment warns is not the frame (0.10 ms of submit is a '
            'fake ~9900 fps).'
        ),
    }


def _last(series, before: int):
    if len(series) > before:
        return series[-1]
    return None


def _pump_until(app, predicate, timeout_s: float) -> bool:
    deadline = time.perf_counter() + timeout_s
    while not predicate():
        app.processEvents()
        if time.perf_counter() >= deadline:
            return False
    return True


def resolve_drive(name: str | None) -> str:
    """``sustained`` is the default. ``update`` is the paced harness."""
    if name is None or name == '':
        return 'sustained'
    if name not in _DRIVES:
        raise ValueError(
            f'drive must be one of {", ".join(_DRIVES)}, not {name!r}')
    return name


def orbit_plan(drive: str | None, frames: int, warmup_s: float = 0.0) -> dict:
    """How an orbit is driven, and whether a warmup is discarded.

    Sustained requests the next frame as soon as the previous paint's
    timer query resolves. At least two seconds of those frames are
    thrown away so the recording does not include the downclock.
    """
    chosen = resolve_drive(drive)
    if chosen == 'sustained':
        return {
            'drive': 'sustained',
            'record_frames': int(frames),
            'discard_warmup_s': max(_SUSTAINED_WARMUP_S, float(warmup_s or 0.0)),
            'back_to_back': True,
        }
    return {
        'drive': 'update',
        'record_frames': int(frames),
        'discard_warmup_s': 0.0,
        'back_to_back': False,
    }


def read_timing_environment(view):
    """Viewport ``timing_environment()``, or ``'unavailable'``.

    A missing method or a failed call records the string
    ``unavailable`` rather than guessing.
    """
    fn = getattr(view, 'timing_environment', None) if view is not None else None
    if not callable(fn):
        return 'unavailable'
    try:
        raw = fn()
    except Exception:
        return 'unavailable'
    if not isinstance(raw, dict):
        return 'unavailable'
    out = {key: _timing_value(raw, key) for key in _TIMING_KEYS}
    # #2583's ``swapInterval`` is the interval the context is using
    # (context format, else the widget format), not a separate key.
    if (out.get('effectiveSwapInterval') == 'unavailable'
            and 'swapInterval' in raw):
        out['effectiveSwapInterval'] = raw['swapInterval']
        out['effectiveSwapIntervalSource'] = 'timing_environment.swapInterval'
    return out


def _timing_value(raw: dict, key: str):
    """One timing field, accepting the aliases #2583 may emit."""
    for name in _TIMING_ALIASES.get(key, (key,)):
        if name in raw:
            return raw[name]
    return 'unavailable'


def select_orbit_drive(view, requested: str | None) -> dict:
    """Use ``run_sustained`` (no swap), or the requested update drive.

    ``run_sustained(n, warmup_s)`` calls ``paintGL`` back to back.
    The update() path still swaps, so it is not called sustained.
    Sustained with no ``run_sustained`` raises. It does not fall
    back to ``update()``.
    """
    chosen = resolve_drive(requested)
    if chosen == 'update':
        return {
            'drive': 'update',
            'label': 'update',
            'uses_run_sustained': False,
            'reason': 'update selected',
        }
    runner = getattr(view, 'run_sustained', None) if view is not None else None
    if not callable(runner):
        raise RuntimeError(
            'viewport.run_sustained is missing; the sustained drive '
            'will not fall back to update()'
        )
    return {
        'drive': 'sustained',
        'label': 'sustained: paintGL back to back, no swap',
        'uses_run_sustained': True,
        'reason': '',
    }


def swap_paced_reason(drive, environment) -> str | None:
    """Why an update-driven run must not emit a bottleneck verdict.

    None when the drive is not ``update``, or the window is exposed
    and the swap interval is 0. A missing timing environment cannot
    show either of those, so it withholds too.
    """
    if drive != 'update':
        return None
    if not isinstance(environment, dict):
        return 'timing environment unavailable'
    reasons = []
    if environment.get('isExposed') is not True:
        reasons.append('window is not exposed')
    interval, label = _swap_interval_for_gate(environment)
    if interval != 0:
        reasons.append(f"{label} is {interval!r}, not 0")
    if not reasons:
        return None
    return '; '.join(reasons)


def _swap_interval_for_gate(environment: dict) -> tuple:
    """Effective interval when the viewport named one, else the format value."""
    effective = environment.get('effectiveSwapInterval', 'unavailable')
    if effective != 'unavailable':
        return effective, 'effective swapInterval'
    return environment.get('swapInterval', 'unavailable'), 'swapInterval'


def _view_value(view, name: str):
    """Attribute, or the result of calling it. Missing stays missing."""
    if view is None:
        return _MISSING
    value = getattr(view, name, _MISSING)
    if value is _MISSING:
        return _MISSING
    if not callable(value):
        return value
    try:
        return value()
    except TypeError:
        return _MISSING
    except Exception:
        return 'unavailable'


def query_read_accounting(view) -> dict:
    """Whether ``wait_ms`` is a blocking query read, and the late counts.

    This branch's ``_read_query_ns`` blocks on ``GL_QUERY_RESULT``.
    #2583 polls ``GL_QUERY_RESULT_AVAILABLE`` and publishes
    ``gpu_query_accounting()`` with ``late`` and ``dropped``. That
    method means the paint does not block, so the wait is not labeled
    a blocking query read. Until the viewport has it, the label is
    ``blocking query-read wait``.
    """
    flag = _view_value(view, 'queries_nonblocking')
    late = _view_value(view, 'late_query_count')
    dropped = _view_value(view, 'dropped_query_count')
    accounting = _view_value(view, 'gpu_query_accounting')
    stats = _view_value(view, 'query_read_stats')
    if isinstance(accounting, dict):
        if flag is _MISSING:
            flag = True
        if late is _MISSING and 'late' in accounting:
            late = accounting['late']
        if dropped is _MISSING and 'dropped' in accounting:
            dropped = accounting['dropped']
    if isinstance(stats, dict):
        if flag is _MISSING and 'nonblocking' in stats:
            flag = bool(stats['nonblocking'])
        if late is _MISSING and 'late' in stats:
            late = stats['late']
        if dropped is _MISSING and 'dropped' in stats:
            dropped = stats['dropped']
    if flag is True:
        mode = 'nonblocking'
    elif flag is False:
        mode = 'blocking'
    elif late is not _MISSING or dropped is not _MISSING:
        mode = 'nonblocking'
    else:
        mode = 'blocking'

    def count(value):
        if value is _MISSING:
            return None if mode == 'blocking' else 'unavailable'
        return value

    return {
        'mode': mode,
        'wait_label': _BLOCKING_WAIT_LABEL if mode == 'blocking' else None,
        'late': count(late),
        'dropped': count(dropped),
    }


def sustained_query_reads(view) -> dict:
    """``gpu_query_accounting()`` for a sustained run.

    The method is called directly. A missing method, or a return
    without ``late`` and ``dropped``, is an error. This drive does
    not treat that as a blocking query read.
    """
    fn = getattr(view, 'gpu_query_accounting', None) if view is not None else None
    if not callable(fn):
        raise RuntimeError(
            'viewport.gpu_query_accounting is missing; the sustained '
            'drive will not assume a blocking query read'
        )
    got = fn()
    if (not isinstance(got, dict) or 'late' not in got
            or 'dropped' not in got):
        raise RuntimeError(
            'gpu_query_accounting() must return late and dropped '
            f'counts (got {got!r})'
        )
    return {
        'mode': 'nonblocking',
        'wait_label': None,
        'late': got['late'],
        'dropped': got['dropped'],
    }


def apply_section_debug(sections: bool, environ=None) -> bool:
    """Set ``KENFORMA_GL_DEBUG`` only when ``--sections`` was passed.

    The default does not write the variable, so an externally set
    value stays. Returns whether the debug paint will run.
    """
    env = os.environ if environ is None else environ
    if sections:
        env['KENFORMA_GL_DEBUG'] = '1'
    return env.get('KENFORMA_GL_DEBUG') == '1'


def sections_debug_reason(drive, gl_debug) -> str | None:
    """Withhold a sustained verdict while the debug paint is on.

    The section clock and the resident-binding check are not in
    Lead's baseline. An update-driven run may still record sections.
    """
    if drive != 'sustained' or not gl_debug:
        return None
    return _SECTIONS_REASON


def sustained_measurement_reason(drive, query_reads, wall_ms_per_frame,
                                 paint_ms) -> str | None:
    """Why a ``run_sustained`` orbit must not emit a bottleneck verdict.

    None unless the drive is ``sustained``. The gate is ``dropped == 0``
    and ``wall_ms_per_frame`` within 5% of the median ``paint_ms``.
    ``late`` is not read: the viewport counts results, and both the
    elapsed query and the draw query arrive on a later paint, so late
    is about ``2n`` by design. That count is for the swap-paced path
    only. A caller that omits ``dropped`` or the two times still
    fails this gate.
    """
    if drive != 'sustained':
        return None
    reasons = []
    dropped = None
    if isinstance(query_reads, dict) and 'dropped' in query_reads:
        dropped = query_reads.get('dropped')
    if dropped is None or dropped == 'unavailable':
        reasons.append('gpu_query_accounting unavailable')
    elif dropped != 0:
        reasons.append(f'query results dropped ({dropped})')
    try:
        wall = float(wall_ms_per_frame)
        paint = float(paint_ms)
        comparable = math.isfinite(wall) and math.isfinite(paint) and paint > 0
    except (TypeError, ValueError):
        wall = paint = None
        comparable = False
    if not comparable:
        reasons.append('wall_ms_per_frame or paint_ms unavailable')
    elif abs(wall - paint) > _SUSTAINED_WALL_TOL * paint:
        reasons.append(
            'wall_ms_per_frame is not within 5% of median paint_ms '
            f'({wall:g} ms vs {paint:g} ms)'
        )
    if not reasons:
        return None
    return '; '.join(reasons)


def blocking_query_wait_reason(query_reads, wait_ms, gpu_ms) -> str | None:
    """Withhold when a blocking query read dwarfs the GPU time.

    None unless the viewport still blocks on the query and ``wait_ms``
    is more than five times ``gpu_ms``. Exactly five times does not trip.
    """
    if (query_reads or {}).get('mode') != 'blocking':
        return None
    if wait_ms is None or gpu_ms is None:
        return None
    try:
        wait_v = float(wait_ms)
        gpu_v = float(gpu_ms)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(wait_v) or not math.isfinite(gpu_v):
        return None
    if wait_v > _QUERY_WAIT_FACTOR * gpu_v:
        return (
            'blocking query-read wait exceeds 5× the GPU time '
            f'({wait_v:g} ms vs {gpu_v:g} ms)'
        )
    return None


def novsync_request(enabled: bool, environ=None) -> dict:
    """Set ``__GL_SYNC_TO_VBLANK=0`` when ``--novsync`` was passed.

    Call before ``QApplication``. The swap-interval request is separate:
    the default surface format is installed later, and this must not
    lose to that.
    """
    env = os.environ if environ is None else environ
    if enabled:
        env['__GL_SYNC_TO_VBLANK'] = '0'
    return {
        '__GL_SYNC_TO_VBLANK': env.get('__GL_SYNC_TO_VBLANK'),
        'requested_swap_interval': 0 if enabled else None,
        'novsync': bool(enabled),
    }


def arm_viewport_swap_interval(view_cls, enabled: bool) -> str:
    """Tell a #2583 viewport to request interval 0 in its constructor.

    The class flag is read before the widget format is installed.
    This branch's viewport has no such flag; the widget format is
    set after construction instead.
    """
    if not enabled:
        return 'not requested'
    if view_cls is None or not hasattr(view_cls, '_measurement_swap_interval'):
        return 'no measurement interval on this viewport'
    view_cls._measurement_swap_interval = 0
    return 'class default 0'


def request_widget_swap_interval(view, enabled: bool) -> str:
    """Ask the widget for swap interval 0 before it is shown.

    ``request_measurement_swap_interval`` is #2583. Otherwise the
    harness sets the interval on the widget format, which Qt reads
    when the context is created.
    """
    if not enabled or view is None:
        return 'not requested'
    requester = getattr(view, 'request_measurement_swap_interval', None)
    if callable(requester):
        try:
            requester()
        except Exception as exc:
            return f'failed: {type(exc).__name__}'
        return 'request_measurement_swap_interval'
    setter = getattr(view, 'setFormat', None)
    if not callable(setter):
        return 'no setFormat'
    try:
        setter(_widget_format_with_swap_interval(view, 0))
    except Exception as exc:
        return f'failed: {type(exc).__name__}'
    return 'widget format'


def _widget_format_with_swap_interval(view, value: int):
    current = view.format()
    current.setSwapInterval(int(value))
    return current


def apply_requested_swap_interval(enabled: bool, *,
                                  application_exists: bool,
                                  set_swap_interval) -> str:
    """Ask Qt for swap interval 0. No-op unless ``--novsync``.

    ``setDefaultFormat`` is ignored once ``QApplication`` exists, so
    this reports that instead of pretending the request landed.
    """
    if not enabled:
        return 'not requested'
    if application_exists:
        return 'too late: QApplication already exists'
    set_swap_interval(0)
    return 'requested'


def normalize_pstate(value) -> str | None:
    if value is None:
        return None
    if isinstance(value, int):
        return f'P{value}'
    text = str(value).strip().upper()
    if not text or text in ('[N/A]', 'N/A', '[NOT SUPPORTED]'):
        return None
    if text.isdigit():
        return f'P{text}'
    return text


def _mhz(token: str) -> float | None:
    text = str(token).strip()
    if text.upper() in ('', '[N/A]', 'N/A', '[NOT SUPPORTED]'):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _reason_flag(token: str) -> bool | None:
    """nvidia-smi prints ``Active`` or ``Not Active`` for a reason bit."""
    text = ' '.join(str(token).strip().lower().replace('_', ' ').split())
    if text in ('', '[n/a]', 'n/a', '[not supported]', 'not supported'):
        return None
    if text in ('active', '1', 'yes', 'true'):
        return True
    if text in ('not active', '0', 'no', 'false', 'inactive'):
        return False
    return None


def _empty_clock_reasons() -> dict:
    return {name: None for name in _CLOCK_REASON_NAMES}


def parse_nvidia_smi_line(text: str) -> dict:
    """One ``nvidia-smi --query-gpu`` CSV row, nounits.

    Fields, in order: pstate, clocks.gr, clocks.mem, clocks.max.gr,
    clocks.max.mem, then optional gpu_idle, hw_slowdown, sw_power_cap.
    A shorter row leaves the missing reasons unset.
    """
    line = ''
    for raw in (text or '').splitlines():
        if raw.strip():
            line = raw.strip()
            break
    if not line:
        return {'status': 'unavailable', 'backend': 'nvidia-smi'}
    parts = [part.strip() for part in line.split(',')]
    while len(parts) < 5:
        parts.append('')
    reasons = _empty_clock_reasons()
    for offset, name in enumerate(_CLOCK_REASON_NAMES):
        index = 5 + offset
        if index < len(parts) and parts[index] != '':
            reasons[name] = _reason_flag(parts[index])
    return {
        'status': 'ok',
        'backend': 'nvidia-smi',
        'pstate': normalize_pstate(parts[0]),
        'clocks_gr_mhz': _mhz(parts[1]),
        'clocks_mem_mhz': _mhz(parts[2]),
        'clocks_gr_max_mhz': _mhz(parts[3]),
        'clocks_mem_max_mhz': _mhz(parts[4]),
        'clock_reasons': reasons,
    }


def clock_reasons_from_mask(mask, module) -> dict:
    """Map an NVML reason bitmask onto the three flags this guard reads.

    Event-reason names are preferred. Throttle-reason names are the
    older spelling of the same bits. A missing name uses the stable
    bit (idle 0x1, power cap 0x4, hw slowdown 0x8).
    """
    reasons = {}
    value = int(mask)
    for key, names, fallback in _REASON_BITS:
        bit = fallback
        for name in names:
            found = getattr(module, name, None)
            if found is not None:
                bit = found
                break
        reasons[key] = bool(value & int(bit))
    return reasons


def graphics_clock_ratio(clock: dict | None) -> float | None:
    """``clocks.gr / clocks.max.gr``, or None when this sample cannot say."""
    if not clock or clock.get('status') == 'unavailable':
        return None
    gr = clock.get('clocks_gr_mhz')
    max_gr = clock.get('clocks_gr_max_mhz')
    if gr is None or max_gr is None:
        return None
    try:
        gr_v = float(gr)
        max_v = float(max_gr)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(gr_v) or not math.isfinite(max_v) or max_v <= 0:
        return None
    return gr_v / max_v


def frame_at_full_clocks(clock: dict | None) -> bool | None:
    """True when this sample is a sustained graphics clock.

    False when ``gpu_idle`` or ``hw_slowdown`` is active, or when
    ``clocks.gr`` is strictly below 60% of ``clocks.max.gr``.
    ``sw_power_cap`` is a normal power limit and is not bad. Any
    pstate qualifies. A 50 W laptop sits at P4, around 77–90% of
    the boost max, which stays above the floor. Exactly 60% still
    counts. None when the row is unavailable, or the ratio cannot
    be computed and neither idle nor hw slowdown is reported.
    """
    if not clock or clock.get('status') == 'unavailable':
        return None
    reasons = clock.get('clock_reasons')
    if not isinstance(reasons, dict):
        reasons = {}
    if reasons.get('gpu_idle') is True or reasons.get('hw_slowdown') is True:
        return False
    ratio = graphics_clock_ratio(clock)
    if ratio is None:
        return None
    if ratio < _CLOCK_GR_FLOOR:
        return False
    return True


def _clocks_unknown_line(usable: int, recorded: int) -> str:
    return (
        f'clocks unknown: {usable}/{recorded} usable, verdict withheld'
    )


def clock_guard(rows) -> dict:
    """Withhold a verdict when recorded clocks were not sustained.

    Unavailable samples are not counted as bad or as usable. The
    guard trips when bad frames are more than 20% of the usable
    frames. When usable frames are under half of the recorded
    frames, including when every max is missing, the verdict is
    withheld as clocks unknown instead of passing on an empty
    denominator.
    """
    recorded = [row for row in (rows or []) if not row.get('timeout')]
    n = len(recorded)
    bad = 0
    usable = 0
    ratios = []
    for row in recorded:
        clock = row.get('clock')
        state = frame_at_full_clocks(clock)
        if state is None:
            continue
        usable += 1
        ratio = graphics_clock_ratio(clock)
        if ratio is not None:
            ratios.append(ratio)
        if not state:
            bad += 1
    fraction = (bad / usable) if usable else 0.0
    thin = n > 0 and usable < _CLOCK_MIN_COVERAGE * n
    tripped = (not thin) and usable > 0 and fraction > _CLOCK_BAD_FRACTION
    if thin:
        line = _clocks_unknown_line(usable, n)
    elif tripped:
        line = _CLOCK_NOTE
    else:
        line = None
    return {
        'trustworthy': line is None,
        'bad_frames': bad,
        'usable_frames': usable,
        'recorded_frames': n,
        'bad_fraction': fraction,
        'gr_over_max_median': _median(ratios),
        'gr_over_max_p10': _p10(ratios),
        'line': line,
    }


def emit_bottleneck(verdict, rows, *, drive=None, environment=None,
                    query_reads=None, wait_ms=None, gpu_ms=None,
                    wall_ms_per_frame=None, paint_ms=None,
                    gl_debug=False) -> dict:
    """Drop the verdict when the run cannot be trusted.

    An update-driven window that is not exposed, or whose effective
    swap interval is not 0, prints ``verdict withheld``. So does a
    blocking query-read wait more than five times the GPU time. A
    sustained run instead requires ``dropped == 0`` and
    ``wall_ms_per_frame`` within 5% of median ``paint_ms``, and it
    withholds when the debug paint is on. It does not look at
    ``late``. The clock guard still applies to every drive.
    """
    guard = clock_guard(rows)
    reasons = []
    debug = sections_debug_reason(drive, gl_debug)
    if debug:
        reasons.append(debug)
    paced = swap_paced_reason(drive, environment)
    if paced:
        reasons.append(paced)
    stalled = blocking_query_wait_reason(query_reads, wait_ms, gpu_ms)
    if stalled:
        reasons.append(stalled)
    sustained = sustained_measurement_reason(
        drive, query_reads, wall_ms_per_frame, paint_ms)
    if sustained:
        reasons.append(sustained)
    if reasons:
        return {
            'bottleneck': None,
            'clock_guard': guard,
            'verdict_line': _VERDICT_WITHHELD,
            'verdict_reason': '; '.join(reasons),
        }
    if guard['line']:
        return {
            'bottleneck': None,
            'clock_guard': guard,
            'verdict_line': guard['line'],
            'verdict_reason': None,
        }
    return {
        'bottleneck': verdict,
        'clock_guard': guard,
        'verdict_line': None,
        'verdict_reason': None,
    }


_NVML = None
_NVML_TRIED = False


def _nvml_pair():
    """``(pynvml, handle)`` or None. One try per process."""
    global _NVML, _NVML_TRIED
    if _NVML_TRIED:
        return _NVML
    _NVML_TRIED = True
    try:
        import pynvml
        pynvml.nvmlInit()
        handle = pynvml.nvmlDeviceGetHandleByIndex(0)
        _NVML = (pynvml, handle)
    except Exception:
        _NVML = None
    return _NVML


def _read_nvml_reasons(pynvml, handle) -> dict:
    """Idle, hw slowdown, and the software power cap, or all unset.

    Current event reasons first, then the older throttle-reason call.
    A missing symbol or a driver error leaves the flags unset so the
    ratio floor still runs.
    """
    for name in (
        'nvmlDeviceGetCurrentClocksEventReasons',
        'nvmlDeviceGetCurrentClocksThrottleReasons',
    ):
        getter = getattr(pynvml, name, None)
        if getter is None:
            continue
        try:
            mask = getter(handle)
        except Exception:
            continue
        try:
            return clock_reasons_from_mask(mask, pynvml)
        except (TypeError, ValueError):
            continue
    return _empty_clock_reasons()


def _read_nvml() -> dict:
    pynvml, handle = _nvml_pair()
    pstate = pynvml.nvmlDeviceGetPerformanceState(handle)
    gr = pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_GRAPHICS)
    mem = pynvml.nvmlDeviceGetClockInfo(handle, pynvml.NVML_CLOCK_MEM)
    try:
        max_gr = pynvml.nvmlDeviceGetMaxClockInfo(
            handle, pynvml.NVML_CLOCK_GRAPHICS)
    except Exception:
        max_gr = None
    try:
        max_mem = pynvml.nvmlDeviceGetMaxClockInfo(
            handle, pynvml.NVML_CLOCK_MEM)
    except Exception:
        max_mem = None
    return {
        'status': 'ok',
        'backend': 'nvml',
        'pstate': normalize_pstate(pstate),
        'clocks_gr_mhz': float(gr),
        'clocks_mem_mhz': float(mem),
        'clocks_gr_max_mhz': None if max_gr is None else float(max_gr),
        'clocks_mem_max_mhz': None if max_mem is None else float(max_mem),
        'clock_reasons': _read_nvml_reasons(pynvml, handle),
    }


def smi_query_gpu(reason_prefix: str | None) -> str:
    """Comma-separated ``--query-gpu`` fields, reasons last when asked."""
    fields = list(_SMI_BASE_FIELDS)
    if reason_prefix:
        fields.extend(
            f'{reason_prefix}.{name}' for name in _CLOCK_REASON_NAMES)
    return ','.join(fields)


def smi_loop_command(reason_prefix: str | None = 'clocks_event_reasons') -> list[str]:
    """One long-running query. Never one process per frame.

    ``-lms 100`` prints a CSV row about every 100 ms. Field order is
    the order :func:`parse_nvidia_smi_line` reads: pstate, clocks.gr,
    clocks.mem, clocks.max.gr, clocks.max.mem, then the three reason
    flags when ``reason_prefix`` is set. The max clocks are required
    so the 60% floor can run. Without them the parser stores
    ``clocks_gr_max_mhz`` as None and the sample cannot say, unless
    an idle or hw-slowdown reason is active.
    """
    return [
        'nvidia-smi',
        f'--query-gpu={smi_query_gpu(reason_prefix)}',
        '--format=csv,noheader,nounits',
        '-lms', '100',
    ]


def probe_smi_reason_prefix(run=None) -> str | None:
    """Which reason field family this driver accepts.

    ``clocks_event_reasons`` first, then ``clocks_throttle_reasons``.
    A non-zero exit, an exception, or a row that is not a clock sample
    means that family is unsupported. None leaves the loop on clocks
    alone.
    """
    if run is None:
        run = subprocess.run
    for prefix in _SMI_REASON_PREFIXES:
        try:
            done = run(
                [
                    'nvidia-smi',
                    f'--query-gpu={smi_query_gpu(prefix)}',
                    '--format=csv,noheader,nounits',
                ],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except Exception:
            continue
        if getattr(done, 'returncode', 1) != 0:
            continue
        parsed = parse_nvidia_smi_line(getattr(done, 'stdout', '') or '')
        if parsed.get('status') != 'ok':
            continue
        return prefix
    return None


def join_clocks_by_time(frame_times, samples, *, slack_s: float = 0.15) -> list[dict]:
    """Latest clock sample at or before each frame time.

    A frame earlier than every sample stays ``unavailable`` unless the
    first sample is within ``slack_s`` after it. Samples with no
    timestamp, or status ``unavailable``, are ignored.
    """
    usable = []
    for sample in samples or []:
        if not isinstance(sample, dict):
            continue
        if sample.get('status') == 'unavailable' or sample.get('t') is None:
            continue
        try:
            stamp = float(sample['t'])
        except (TypeError, ValueError):
            continue
        if not math.isfinite(stamp):
            continue
        usable.append((stamp, sample))
    usable.sort(key=lambda item: item[0])
    joined = []
    for raw in frame_times:
        try:
            frame_t = float(raw)
        except (TypeError, ValueError):
            joined.append({'status': 'unavailable'})
            continue
        if not math.isfinite(frame_t):
            joined.append({'status': 'unavailable'})
            continue
        chosen = None
        for stamp, sample in usable:
            if stamp <= frame_t + 1e-9:
                chosen = sample
            else:
                break
        if (chosen is None and usable
                and 0 <= usable[0][0] - frame_t <= slack_s):
            chosen = usable[0][1]
        if chosen is None:
            joined.append({'status': 'unavailable'})
            continue
        stamped = dict(chosen)
        stamped['joined_dt_s'] = frame_t - float(chosen['t'])
        joined.append(stamped)
    return joined


def stamp_rows_with_clocks(rows, samples) -> None:
    """Replace each row's clock with the sample joined by ``row['t']``."""
    indexed = []
    times = []
    for index, row in enumerate(rows or []):
        if row.get('t') is None:
            continue
        indexed.append(index)
        times.append(row['t'])
    if not indexed:
        return
    for index, clock in zip(indexed, join_clocks_by_time(times, samples)):
        rows[index]['clock'] = clock


class GpuClockSampler:
    """Clocks off the frame loop. One NVML poll, or one ``nvidia-smi``.

    NVML when ``pynvml`` imports. Otherwise a single background
    ``nvidia-smi -lms 100`` process, not a subprocess per frame.
    Non-NVIDIA hardware stays ``unavailable``. Frames join the samples
    by timestamp after the orbit.
    """

    def __init__(self, popen=None, force_backend: str | None = None,
                 reason_prefix=_MISSING):
        self._popen = popen or subprocess.Popen
        self.samples: list[dict] = []
        self._latest = {'status': 'unavailable'}
        self._stop = False
        self._thread = None
        self._proc = None
        self._lock = threading.Lock()
        self._reason_prefix = reason_prefix
        if force_backend in ('nvml', 'nvidia-smi', 'unavailable'):
            self.backend = force_backend
            return
        if _nvml_pair() is not None:
            self.backend = 'nvml'
        elif shutil.which('nvidia-smi'):
            self.backend = 'nvidia-smi'
        else:
            self.backend = 'unavailable'

    def start(self) -> None:
        if self.backend == 'unavailable':
            return
        self._stop = False
        if self.backend == 'nvidia-smi':
            prefix = self._reason_prefix
            if prefix is _MISSING:
                # An injected popen is a test double that feeds rows.
                # The real process probes which reason name the driver
                # has, and drops the reason columns if neither works.
                if self._popen is subprocess.Popen:
                    prefix = probe_smi_reason_prefix()
                else:
                    prefix = 'clocks_event_reasons'
            self._proc = self._popen(
                smi_loop_command(prefix),
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                text=True,
            )
            target = self._read_smi_stream
        else:
            target = self._poll_nvml
        self._thread = threading.Thread(
            target=target, name='gpu-clocks', daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop = True
        proc = self._proc
        if proc is not None:
            try:
                proc.terminate()
            except Exception:
                pass
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None
        if proc is not None:
            try:
                proc.wait(timeout=1.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
            self._proc = None

    def _remember(self, reading: dict) -> None:
        reading = dict(reading)
        reading.setdefault('status', 'ok')
        reading.setdefault('t', time.time())
        with self._lock:
            self._latest = reading
            self.samples.append(dict(reading))

    def _read_smi_stream(self) -> None:
        stream = self._proc.stdout if self._proc is not None else None
        if stream is None:
            return
        for line in stream:
            if self._stop:
                break
            parsed = parse_nvidia_smi_line(line)
            if parsed.get('status') != 'ok':
                continue
            parsed['backend'] = 'nvidia-smi'
            self._remember(parsed)

    def _poll_nvml(self) -> None:
        while not self._stop:
            try:
                reading = _read_nvml()
            except Exception as exc:
                reading = {
                    'status': 'unavailable',
                    'error': f'{type(exc).__name__}: {exc}',
                }
            self._remember(reading)
            end = time.perf_counter() + _NVML_INTERVAL_S
            while not self._stop and time.perf_counter() < end:
                time.sleep(0.01)

    def sample(self) -> dict:
        with self._lock:
            return dict(self._latest)


def drive_one_frame(view, app, timeout_s: float,
                    mode: str = 'update') -> tuple[str, float]:
    """One paint. Returns ``(method, wall_ms)``.

    ``update`` then pump, matching an interactive redraw. ``sustained``
    requests the frame and returns as soon as that paint's timer query
    has resolved, with no extra event-loop turn before the next
    request. If ``update`` does not arrive, one ``grabFramebuffer``.
    """
    if mode not in _DRIVES:
        mode = 'update'
    before = view.paint_count()
    if mode != 'sustained':
        overlay = getattr(view, '_overlay', None)
        if overlay is not None:
            overlay.update()
    t0 = time.perf_counter()
    view.update()
    if _pump_until(app, lambda: view.paint_count() > before, timeout_s):
        # The query read blocks inside paintGL, before this returns.
        # Another processEvents is a gap before the next request.
        if mode != 'sustained':
            app.processEvents()
        return mode, (time.perf_counter() - t0) * 1000.0
    try:
        view.grabFramebuffer()
    except Exception:
        pass
    app.processEvents()
    wall = (time.perf_counter() - t0) * 1000.0
    if view.paint_count() > before:
        return 'grab', wall
    return 'timeout', wall


_PAINT_SECTION_KEYS = (
    'cull_tier_ms', 'upload_ms', 'rebind_ms', 'imported_mesh_ms',
    'label_overlay_ms', 'draw_submit_ms', 'clear_ms',
)


def _read_view_measurement(view) -> dict:
    """Tiers, framebuffer, and section times from the viewport.

    The update path reads these after each paint. A sustained burst
    paints back to back and returns records that do not carry them,
    so the same reads are applied to those rows afterwards. Section
    times are whatever ``debug_paint_ms()`` last stored (empty unless
    ``--sections`` turned the debug paint on).
    """
    extra = {}
    if view is None:
        return extra
    try:
        size = view.framebuffer_size()
        extra['framebuffer'] = [int(size[0]), int(size[1])]
    except Exception:
        pass
    try:
        tiers = view.last_tier_counts
        if callable(tiers):
            tiers = tiers()
        if isinstance(tiers, dict):
            extra['tiers'] = dict(tiers)
    except Exception:
        pass
    try:
        sections = view.debug_paint_ms()
    except Exception:
        sections = None
    if isinstance(sections, dict):
        for key in _PAINT_SECTION_KEYS:
            if key in sections:
                extra[key] = sections[key]
    return extra


def _row_from_frame(view) -> dict:
    cpu = view._frame_times_ms[-1] if view._frame_times_ms else None
    gpu = view._gpu_times_ms[-1] if view._gpu_times_ms else None
    wait = view._gpu_wait_ms[-1] if view._gpu_wait_ms else None
    row = {
        'cpu_ms': cpu,
        'gpu_ms': gpu,
        'wait_ms': wait,
    }
    row.update(_read_view_measurement(view))
    return row


def _as_sustained_row(row) -> dict:
    """One #2583 frame record, with ``paint_ms`` also stored as ``gpu_ms``.

    ``throttle_ms`` is the blocking read of the oldest in-flight query
    before this paint. It stays None when the record does not carry it.
    """
    if not isinstance(row, dict):
        return {'drive': 'sustained'}
    out = dict(row)
    if out.get('paint_ms') is None and out.get('gpu_ms') is not None:
        out['paint_ms'] = out['gpu_ms']
    if out.get('gpu_ms') is None and out.get('paint_ms') is not None:
        out['gpu_ms'] = out['paint_ms']
    # The overlay paints on its own. A label time from another paint
    # is not this frame. Keep it only when the stamp matches.
    stamp = out.get('label_overlay_paint_count')
    paint = out.get('paint_index', out.get('paint_count'))
    if stamp is None or paint is None or stamp != paint:
        out.pop('label_overlay_ms', None)
    return out


def _sustained_wall_ms(result, view):
    """``wall_ms_per_frame`` on the ``run_sustained`` return.

    ``SustainedFrames`` carries the attribute. If that attribute is
    absent, ``view.wall_ms_per_frame()`` is called directly. Neither
    one is replaced with a guessed median.
    """
    if hasattr(result, 'wall_ms_per_frame'):
        return result.wall_ms_per_frame
    fn = getattr(view, 'wall_ms_per_frame', None) if view is not None else None
    if callable(fn):
        return fn()
    raise RuntimeError(
        'run_sustained result has no wall_ms_per_frame, and the '
        'viewport has no wall_ms_per_frame(); refusing to invent one'
    )


def _bind_sustained_rows(result) -> list[dict]:
    """Frame records from ``run_sustained``, each with ``throttle_ms``."""
    if not isinstance(result, list):
        raise RuntimeError(
            'run_sustained did not return frame records '
            f'(got {type(result).__name__}); refusing to rebuild them '
            'from paintGL side lists'
        )
    rows = []
    for row in result:
        if not isinstance(row, dict) or 'throttle_ms' not in row:
            raise RuntimeError(
                'sustained frame record has no throttle_ms; '
                'refusing to drop the oldest-slot read'
            )
        rows.append(_as_sustained_row(row))
    return rows


def _stamp_sustained_frame_times(rows, t1: float, wall_ms) -> None:
    """Give each sustained frame its own timestamp.

    The pass returns once, at ``t1``. Stamping every row with that end
    time makes all of them join one nvidia-smi sample, so the median
    ratio equals p10. Spacing backward by ``wall_ms_per_frame`` puts
    each frame on the sample taken while it was painting. A row that
    already carries ``t`` keeps it.
    """
    n = len(rows)
    if n == 0:
        return
    step_s = 0.0
    if wall_ms is not None:
        try:
            step_s = float(wall_ms) / 1000.0
        except (TypeError, ValueError):
            step_s = 0.0
    if not math.isfinite(step_s) or step_s < 0.0:
        step_s = 0.0
    if step_s == 0.0 and n > 1:
        step_s = 0.001
    for index, row in enumerate(rows):
        frame_t = t1 - (n - 1 - index) * step_s
        row.setdefault('t', frame_t)


def _orbit_via_run_sustained(view, frames: int, warmup_s: float,
                             choice: dict) -> dict:
    """``paintGL`` back to back. The method discards its own warmup."""
    if hasattr(view, 'reset_frame_times'):
        view.reset_frame_times()
    result = view.run_sustained(int(frames), float(warmup_s))
    t1 = time.time()
    rows = _bind_sustained_rows(result)
    wall_ms = _sustained_wall_ms(result, view)
    measured = _read_view_measurement(view)
    _stamp_sustained_frame_times(rows, t1, wall_ms)
    for row in rows:
        row['drive'] = 'sustained'
        # Tiers and the framebuffer are constant across one sustained
        # burst at one size. debug_paint_ms is the last paint; under
        # --sections that is the section split the summary reports.
        for key, value in measured.items():
            row.setdefault(key, value)
    timeouts = sum(1 for row in rows if row.get('timeout'))
    return {
        'frames_requested': int(frames),
        'drive': 'sustained',
        'drive_mode': 'sustained',
        'drive_label': choice['label'],
        'timeouts': timeouts,
        'rows': rows,
        'wall_ms_per_frame': wall_ms,
        'discarded_warmup': {
            'seconds': float(warmup_s),
            'discarded': True,
            'via': 'run_sustained',
        },
    }


def orbit_frames(view, app, frames: int, timeout_s: float, *,
                 drive: str = 'sustained', warmup_s: float = _SUSTAINED_WARMUP_S,
                 sampler=None) -> dict:
    """Orbit ``frames`` steps via ``run_sustained``, or via ``update``.

    ``run_sustained`` paints with no swap and discards its warmup.
    Requesting sustained when that method is missing raises.
    Clock samples are joined by timestamp.
    """
    choice = select_orbit_drive(view, drive)
    if choice['uses_run_sustained']:
        warmed = max(_SUSTAINED_WARMUP_S, float(warmup_s or 0.0))
        result = _orbit_via_run_sustained(view, frames, warmed, choice)
        if sampler is not None:
            stamp_rows_with_clocks(result['rows'], sampler.samples)
        return result
    view.reset_frame_times()
    step = 360.0 / max(int(frames), 1)
    rows = []
    timeouts = 0
    method = 'update'
    for _i in range(int(frames)):
        view._camera.orbit(step, 0.0)
        used, wall = drive_one_frame(view, app, timeout_s, mode='update')
        method = used
        if used == 'timeout':
            timeouts += 1
            rows.append({
                'timeout': True,
                'wall_ms': wall,
                'drive': 'update',
                't': time.time(),
            })
            continue
        row = _row_from_frame(view)
        row['wall_ms'] = wall
        row['drive'] = 'update' if used == 'update' else used
        row['t'] = time.time()
        rows.append(row)
    if sampler is not None:
        stamp_rows_with_clocks(rows, sampler.samples)
    return {
        'frames_requested': int(frames),
        'drive': 'update' if method == 'update' else method,
        'drive_mode': 'update',
        'drive_label': choice['label'],
        'timeouts': timeouts,
        'rows': rows,
        'discarded_warmup': None,
    }


def _series(run: dict, key: str) -> list[float]:
    out = []
    for row in run.get('rows') or []:
        if row.get('timeout'):
            continue
        if key in row and row[key] is not None:
            out.append(row[key])
    return out


def run_summary(run: dict) -> dict:
    rows = [r for r in run.get('rows') or [] if not r.get('timeout')]
    tiers = rows[-1]['tiers'] if rows and rows[-1].get('tiers') else {}
    fb = rows[-1]['framebuffer'] if rows and rows[-1].get('framebuffer') else None
    pixels = None
    if fb and len(fb) == 2:
        pixels = int(fb[0]) * int(fb[1])
    return {
        'n': len(rows),
        'timeouts': run.get('timeouts', 0),
        'drive': run.get('drive'),
        'framebuffer': fb,
        'pixels': pixels,
        'cpu_ms': _summarise(_series(run, 'cpu_ms')),
        'gpu_ms': _summarise(_series(run, 'gpu_ms')),
        'paint_ms': _summarise(_series(run, 'paint_ms')),
        'throttle_ms': _summarise(_series(run, 'throttle_ms')),
        'wait_ms': _summarise(_series(run, 'wait_ms')),
        'wall_ms': _summarise(_series(run, 'wall_ms')),
        'wall_ms_per_frame': run.get('wall_ms_per_frame'),
        'cull_tier_ms': _summarise(_series(run, 'cull_tier_ms')),
        'upload_ms': _summarise(_series(run, 'upload_ms')),
        'rebind_ms': _summarise(_series(run, 'rebind_ms')),
        'imported_mesh_ms': _summarise(_series(run, 'imported_mesh_ms')),
        'clear_ms': _summarise(_series(run, 'clear_ms')),
        'draw_submit_ms': _summarise(_series(run, 'draw_submit_ms')),
        'label_overlay_ms': _summarise(_series(run, 'label_overlay_ms')),
        'last_tier_counts': tiers,
        'instances': instance_count(tiers),
    }


def _stats_public(stats) -> dict | None:
    if stats is None:
        return None
    out = {}
    for key in ('rays', 'hits', 'misses', 'mean', 'median', 'p95', 'max',
                'at_cap', 'total', 'hit_mean', 'miss_mean'):
        if hasattr(stats, key):
            value = getattr(stats, key)
            if isinstance(value, float) and not math.isfinite(value):
                value = None
            out[key] = value
    return out


def capture_march(view) -> dict:
    """One step histogram and one leaf histogram at the current pose.

    Each is an extra ``paintGL`` with ``uDebugMode`` set, then a
    readback. They are not part of the orbit rows.
    """
    out = {'steps': None, 'leaves': None, 'error': None}
    try:
        out['steps'] = _stats_public(view.step_count_stats())
        out['leaves'] = _stats_public(view.leaf_count_stats())
    except Exception as exc:
        out['error'] = f'{type(exc).__name__}: {exc}'
    return out


def fastener_hits(view) -> list[dict]:
    """Instances whose name, file, or part name looks like a fastener."""
    hits = []
    instances = getattr(view, '_assembly_instances', None) or []
    for index, inst in enumerate(instances):
        if inst is None:
            continue
        name = inst.name or ''
        source = ''
        path = getattr(inst, 'source_path', None)
        if path is not None:
            source = Path(path).stem
        part_name = ''
        part = getattr(inst, 'part', None)
        if part is not None:
            part_name = getattr(part, 'name', '') or ''
        blob = ' '.join((name, source, part_name))
        if _FASTENER.search(blob):
            hits.append({
                'index': index,
                'name': name,
                'source': source,
                'part': part_name,
            })
    return hits


def hide_fasteners(view, hits: list[dict]) -> int:
    """Push fastener bounds off camera so the next frames skip them.

    Does not rebuild the shader and does not change product hide
    behaviour. The bounds list is the one ``instance_tiers`` reads.
    """
    bounds = list(getattr(view, '_assembly_bounds', None) or [])
    n = 0
    for hit in hits:
        index = hit['index']
        if 0 <= index < len(bounds):
            bounds[index] = _HIDDEN_BOUNDS
            n += 1
    view._assembly_bounds = bounds
    return n


def gl_identity(view) -> dict:
    view.makeCurrent()
    try:
        from OpenGL.GL import GL_RENDERER, GL_VENDOR, GL_VERSION, glGetString

        def text(enum) -> str:
            raw = glGetString(enum)
            if raw is None:
                return ''
            if isinstance(raw, bytes):
                return raw.decode('utf-8', 'replace')
            return str(raw)

        return {
            'vendor': text(GL_VENDOR),
            'renderer': text(GL_RENDERER),
            'version': text(GL_VERSION),
        }
    except Exception as exc:
        return {'error': f'{type(exc).__name__}: {exc}'}
    finally:
        view.doneCurrent()


def representative(platform: str, identity: dict) -> bool:
    blob = f"{identity.get('renderer', '')} {identity.get('vendor', '')}".lower()
    if any(name in blob for name in _SOFTWARE_RENDERERS):
        return False
    if (platform or '').lower() in _HEADLESS_PLATFORMS:
        return False
    if os.environ.get('LIBGL_ALWAYS_SOFTWARE') == '1':
        return False
    if identity.get('error'):
        return False
    return True


def _fmt_ms(summary: dict) -> str:
    if not summary or summary.get('median') is None:
        return 'n/a'
    return f"{summary['median']:.3f} ms median (n={summary.get('n', 0)})"


def _fmt_gpu(summary: dict) -> str:
    """min, median, and p95 of a GPU-time summary."""
    if not summary or summary.get('median') is None:
        return 'n/a'

    def one(key: str) -> str:
        value = summary.get(key)
        if value is None:
            return 'n/a'
        return f'{float(value):.3f} ms'

    return (
        f"min {one('min')}, median {one('median')}, "
        f"p95 {one('p95')} (n={summary.get('n', 0)})"
    )


def _fmt_num(value) -> str:
    if value is None:
        return 'n/a'
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 'n/a'
    if not math.isfinite(number):
        return 'n/a'
    return f'{number:.3f}'


def _query_read_line(reads, drive) -> str:
    """Late and dropped counts on the swap-paced path only.

    A sustained run's late count is about two per frame by design
    (elapsed plus draw) and is not printed as a gate.
    """
    if drive != 'update':
        return ''
    if not isinstance(reads, dict) or reads.get('mode') != 'nonblocking':
        return ''
    return (
        f"query reads on the swap-paced path  late {reads.get('late')}  "
        f"dropped {reads.get('dropped')}"
    )


def _sustained_gate_line(report: dict) -> str:
    """dropped and wall against paint_ms. Late is named as not a gate."""
    full = report.get('full') or {}
    drive = report.get('drive_mode') or full.get('drive')
    if drive != 'sustained':
        return ''
    reads = report.get('query_reads') or {}
    paint = (full.get('paint_ms') or {}).get('median')
    return (
        f"sustained gate  dropped {reads.get('dropped')}  "
        f"wall_ms_per_frame {_fmt_num(full.get('wall_ms_per_frame'))}  "
        f"median paint_ms {_fmt_num(paint)}  "
        f"(late is not a gate)"
    )


def _throttle_line(report: dict) -> str:
    """``throttle_ms`` beside ``paint_ms``, labeled as the oldest-slot read."""
    full = report.get('full') or {}
    drive = report.get('drive_mode') or full.get('drive')
    throttle = full.get('throttle_ms') or {}
    paint = full.get('paint_ms') or {}
    if drive != 'sustained' and throttle.get('median') is None and not paint.get('n'):
        return ''
    return (
        f"paint_ms {_fmt_ms(paint)}   "
        f"throttle_ms {_fmt_ms(throttle)} ({_THROTTLE_LABEL})"
    )


def _novsync_line(record) -> str:
    if not isinstance(record, dict):
        return ''
    return (
        f"novsync {record.get('novsync')}  "
        f"__GL_SYNC_TO_VBLANK {record.get('__GL_SYNC_TO_VBLANK')!r}  "
        f"requested swap interval {record.get('requested_swap_interval')!r}  "
        f"{record.get('swap_interval_request') or ''}  "
        f"widget {record.get('widget_swap_interval_request') or ''}"
    ).rstrip()


def _timing_environment_line(environment) -> str:
    """One summary line for the viewport timing environment."""
    if not isinstance(environment, dict):
        shown = 'unavailable' if environment is None else environment
        return f'timing environment {shown}'
    parts = '  '.join(f'{key} {environment.get(key)}' for key in _TIMING_KEYS)
    return f'timing environment {parts}'


def one_screen(report: dict) -> str:
    """The page Lead reads. The JSON next to it has every frame."""
    full = report.get('full') or {}
    half = report.get('half') or {}
    hidden = report.get('hidden') or {}
    verdict = report.get('bottleneck') or {}
    march = report.get('march') or {}
    steps = (march.get('steps') or {}) if march else {}
    leaves = (march.get('leaves') or {}) if march else {}
    hidden_march = report.get('march_hidden') or {}
    hsteps = hidden_march.get('steps') or {}
    hleaves = hidden_march.get('leaves') or {}
    rep = report.get('representative')
    lines = [
        'micro_turbojet frame',
        f"representative: {'yes' if rep else 'no — not the laptop GPU'}",
        f"painted: {report.get('painted')}   "
        f"platform: {report.get('platform')}   "
        f"renderer: {report.get('gl', {}).get('renderer') or report.get('gl', {}).get('error')}",
        f"timing: {report.get('gpu_timing_method')}   "
        f"fallback: {report.get('gpu_fallback_reason')}",
        f"full  {full.get('framebuffer')}  GPU {_fmt_gpu(full.get('gpu_ms') or {})}   "
        f"{_fmt_ms(full.get('cpu_ms') or {})} CPU (paintGL)   "
        f"{_fmt_ms(full.get('wait_ms') or {})} "
        f"{(report.get('query_reads') or {}).get('wait_label') or 'wait'}",
        _throttle_line(report),
        f"       CPU submit (not the frame): "
        f"clear {_fmt_ms(full.get('clear_ms') or {})}, "
        f"cull {_fmt_ms(full.get('cull_tier_ms') or {})}, "
        f"upload {_fmt_ms(full.get('upload_ms') or {})}, "
        f"rebind {_fmt_ms(full.get('rebind_ms') or {})}, "
        f"draw {_fmt_ms(full.get('draw_submit_ms') or {})}, "
        f"imported meshes {_fmt_ms(full.get('imported_mesh_ms') or {})}, "
        f"labels {_fmt_ms(full.get('label_overlay_ms') or {})}",
        f"       tiers {full.get('last_tier_counts')}  "
        f"instances {full.get('instances')}",
        f"half  {half.get('framebuffer')}  GPU {_fmt_gpu(half.get('gpu_ms') or {})}   "
        f"pixel ratio {verdict.get('pixel_ratio_full_over_half')}   "
        f"GPU ratio {verdict.get('gpu_ratio_full_over_half')}",
        f"f {_fmt_num(verdict.get('pixel_scale_fraction'))}   "
        f"resolution-independent {_fmt_num(verdict.get('resolution_independent_ms'))} ms   "
        f"per-pixel {_fmt_num(verdict.get('per_pixel_ms'))} ms",
        f"harness drive {full.get('drive')}   "
        f"{report.get('drive_label') or ''}   "
        f"timeouts {full.get('timeouts')}   "
        f"wall {_fmt_ms(full.get('wall_ms') or {})}   "
        f"{(report.get('query_reads') or {}).get('wait_label') or 'wait'} "
        f"{_fmt_ms(full.get('wait_ms') or {})}",
        _timing_environment_line(report.get('timing_environment')),
    ]
    lines = [line for line in lines if line]
    drive = report.get('drive_mode') or full.get('drive')
    query_line = _query_read_line(report.get('query_reads'), drive)
    if query_line:
        lines.append(query_line)
    sustained_line = _sustained_gate_line(report)
    if sustained_line:
        lines.append(sustained_line)
    novsync_line = _novsync_line(report.get('novsync'))
    if novsync_line:
        lines.append(novsync_line)
    lines += [
        f"       tiers {half.get('last_tier_counts')}  "
        f"instances {half.get('instances')}",
        f"hidden fasteners {report.get('hidden_names')}   "
        f"GPU {_fmt_gpu(hidden.get('gpu_ms') or {})}   "
        f"tiers {hidden.get('last_tier_counts')}",
    ]
    hide = report.get('hide') or {}
    if hide.get('plain'):
        lines.append(hide['plain'])
        lines.append(hide.get('delta_measures') or '')
    vsync = report.get('vsync') or {}
    display = report.get('display') or {}
    if display:
        lines.append(
            f"display refresh {display.get('refresh_hz')} Hz   "
            f"swap interval {display.get('swap_interval')}"
        )
    if vsync.get('possible_vsync_quantisation'):
        lines.append(
            'possible vsync quantisation: full and half GPU medians '
            'both sit within 0.5 ms of a whole number of vblanks. '
            'A fragment-bound frame drops with the pixel count; a '
            'quantised one steps between multiples of the vblank. '
            'Rerun with swap interval 0 '
            '(__GL_SYNC_TO_VBLANK=0 on Linux NVIDIA).'
        )
    if steps:
        lines.append(
            f"march  mean steps {steps.get('mean')}  max {steps.get('max')}  "
            f"mean leaf SDF/pixel {leaves.get('mean')}  max {leaves.get('max')}"
        )
    if hsteps or hleaves:
        lines.append(
            f"march hidden  mean steps {hsteps.get('mean')}  max {hsteps.get('max')}  "
            f"mean leaf SDF/pixel {hleaves.get('mean')}"
        )
        same = (
            steps.get('mean') is not None
            and hsteps.get('mean') == steps.get('mean')
            and hleaves.get('mean') == leaves.get('mean')
        )
        if same:
            lines.append(
                'hidden march matches the framed pose. Those instances '
                'were stamped skipped; this pose\'s debug image did not change.'
            )
    if march.get('error'):
        lines.append(f"march error: {march['error']}")
    clocks = report.get('clocks') or {}
    guard = report.get('clock_guard') or {}
    if clocks.get('backend'):
        last = None
        for row in reversed(report.get('full_rows') or []):
            if row.get('clock'):
                last = row['clock']
                break
        if last and last.get('status') != 'unavailable':
            usable = guard.get('usable_frames')
            recorded = guard.get('recorded_frames')
            if usable is None or recorded is None:
                coverage = 'n/a'
            else:
                coverage = f'{usable}/{recorded}'
            lines.append(
                f"clocks {clocks.get('backend')}  "
                f"pstate {last.get('pstate')}  "
                f"gr {last.get('clocks_gr_mhz')} / "
                f"{last.get('clocks_gr_max_mhz')} MHz  "
                f"mem {last.get('clocks_mem_mhz')} MHz  "
                f"gr/max median {_fmt_num(guard.get('gr_over_max_median'))} "
                f"p10 {_fmt_num(guard.get('gr_over_max_p10'))}  "
                f"usable {coverage}"
            )
        else:
            lines.append('clocks unavailable')
    if report.get('verdict_line') == _VERDICT_WITHHELD:
        lines.append(_VERDICT_WITHHELD)
        if report.get('verdict_reason'):
            lines.append(report['verdict_reason'])
    elif guard.get('line'):
        lines.append(guard['line'])
    elif verdict:
        reason = verdict.get('reason') or ''
        if reason:
            lines.append(f"bottleneck: {verdict.get('verdict')} ({reason})")
        else:
            lines.append(f"bottleneck: {verdict.get('verdict')}")
    if not rep:
        lines.append(
            'These timings are not representative. Re-run on the laptop GPU.'
        )
    read = report.get('fps_readout') or {}
    lines.append(
        'fps readout: no UI widget. The benchmark fps is '
        f"{read.get('counts')} ({read.get('references', ['', ''])[0]}). "
        f"{read.get('reading_of_15')}"
    )
    return '\n'.join(lines)


def _build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description=__doc__.split('\n', 1)[0],
        epilog=_RUN_CONDITIONS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument('path', nargs='?', help='micro_turbojet.kenforma')
    p.add_argument('--frames', type=int, default=240,
                   help='orbit frames per pass (default 240)')
    p.add_argument('--width', type=int, default=1280)
    p.add_argument('--height', type=int, default=720)
    p.add_argument('--warmup', type=int, default=2)
    p.add_argument(
        '--drive', choices=_DRIVES, default='sustained',
        help='sustained (default) calls viewport.run_sustained: '
             'paintGL back to back, no swap. A viewport without that '
             'method is an error. update is the swap-paced harness.')
    p.add_argument(
        '--novsync', action='store_true',
        help='before QApplication: set __GL_SYNC_TO_VBLANK=0 and '
             'request swap interval 0')
    p.add_argument(
        '--sections', action='store_true',
        help='opt in to KENFORMA_GL_DEBUG section times. Off by '
             'default. A sustained verdict is withheld while the '
             'debug paint is on.')
    p.add_argument(
        '--sustained-warmup', type=float, default=_SUSTAINED_WARMUP_S,
        help='discarded sustained seconds before each recorded orbit '
             '(at least 2)')
    p.add_argument('--frame-budget', type=float, default=60.0,
                   help='seconds to wait for one paint')
    p.add_argument('--out', type=Path, default=Path('micro_turbojet_frame.json'))
    p.add_argument('--skip-march', action='store_true')
    p.add_argument('--skip-half', action='store_true')
    p.add_argument('--skip-hide', action='store_true')
    return p


def _camera_pose(view) -> dict:
    cam = view._camera
    return {
        'azimuth': float(cam.azimuth),
        'elevation': float(cam.elevation),
        'distance': float(cam.distance),
        'target': [float(v) for v in cam.target],
    }


def _restore_pose(view, pose: dict) -> None:
    """Put the camera back without calling ``orbit``.

    Assigning the angles is not an orbit, so it does not re-enter the
    lod-cut relink. The timed orbit then starts from the framed pose.
    """
    import numpy as np
    cam = view._camera
    cam.azimuth = pose['azimuth']
    cam.elevation = pose['elevation']
    cam.distance = pose['distance']
    cam.target = np.array(pose['target'], dtype=np.float64)


def _settle(view, app, n: int, timeout_s: float, pose: dict) -> None:
    """A few orbits so the lod relink and the first compile stay out of
    the timed window, then the camera returns to ``pose``."""
    for _ in range(max(1, int(n))):
        view._camera.orbit(0.4, 0.0)
        drive_one_frame(view, app, timeout_s)
    _restore_pose(view, pose)


def _resize(view, app, width: int, height: int) -> None:
    """Lock the widget to this logical size.

    The viewport's own minimum is 400×300. A plain ``resize`` below
    that, or a half-height that falls under it, stays 400×300 and the
    scale sweep compares a framebuffer to itself. ``setFixedSize``
    is the measurement window only.
    """
    w, h = max(1, int(width)), max(1, int(height))
    view.setMinimumSize(1, 1)
    view.setFixedSize(w, h)
    app.processEvents()
    # resizeGL runs on the next paint. One explicit update settles the
    # framebuffer size before the timed orbit.
    view.update()
    app.processEvents()


def _qt_set_swap_interval(value: int) -> None:
    """Replace the default surface format's swap interval.

    Called only before ``QApplication`` exists. ``configure_opengl``
    has already installed the 3.3 core format; this keeps that format
    and sets the interval on it.
    """
    from PyQt6.QtGui import QSurfaceFormat
    fmt = QSurfaceFormat.defaultFormat()
    fmt.setSwapInterval(int(value))
    QSurfaceFormat.setDefaultFormat(fmt)


def read_display_timing(view, app) -> dict:
    """Refresh rate and the context swap interval, when Qt has them."""
    refresh = None
    screen = None
    if view is not None:
        screen = view.screen()
    if screen is None and app is not None:
        screen = app.primaryScreen()
    if screen is not None:
        try:
            refresh = float(screen.refreshRate())
        except (TypeError, ValueError):
            refresh = None
    swap = None
    ctx = view.context() if view is not None else None
    if ctx is not None:
        try:
            swap = int(ctx.format().swapInterval())
        except (AttributeError, TypeError, ValueError):
            swap = None
    return {'refresh_hz': refresh, 'swap_interval': swap}


def main(argv: list[str] | None = None) -> int:
    # Before any viewport import. ``_gl_debug_enabled`` caches the flag
    # the first time paint asks. The default does not set it.
    args = _build_parser().parse_args(argv)
    gl_debug = apply_section_debug(args.sections)
    # The driver reads this when the context is created. Set it before
    # any Qt object, including the runner's imports below.
    vsync_request = novsync_request(args.novsync)
    print(_RUN_CONDITIONS, flush=True)
    path = resolve_assembly_path(args.path)
    if path is None:
        print(
            'micro_turbojet.kenforma was not found. Pass the path or set '
            'KENFORMA_MICRO_TURBOJET. The example is not in this repo.',
            file=sys.stderr,
        )
        return 2

    from kenforma.runner import KenformaRunner
    t_build = time.perf_counter()
    result = KenformaRunner().run(str(path))
    assembly = result.assembly
    print(
        f'built {path.name} in {time.perf_counter() - t_build:.1f}s '
        f'({getattr(assembly, "n_instances", "?")} instances)',
        flush=True,
    )
    if assembly is None or not result.success:
        print(
            f'could not build {path}: {result.errors or result.exception}',
            file=sys.stderr,
        )
        return 2

    from kenforma.ui.gl import (
        configure_opengl_for_application,
        platform_supports_opengl_widget,
    )
    configure_opengl_for_application()
    from PyQt6.QtWidgets import QApplication
    # configure_opengl installs the default format. Request interval 0
    # after that, and before QApplication reads the format.
    vsync_request['swap_interval_request'] = apply_requested_swap_interval(
        args.novsync,
        application_exists=QApplication.instance() is not None,
        set_swap_interval=_qt_set_swap_interval,
    )
    app = QApplication.instance() or QApplication(sys.argv[:1])
    platform = (app.platformName() or '').strip().lower()

    report = {
        'assembly': str(path),
        'assembly_name': getattr(assembly, 'name', None),
        'n_instances': getattr(assembly, 'n_instances', None),
        'platform': platform,
        'platform_supports_opengl_widget': platform_supports_opengl_widget(),
        'representative': False,
        'painted': False,
        'fps_readout': fps_readout(),
        'novsync': vsync_request,
        'gl_debug': gl_debug,
        'note': (
            'Section times require --sections (KENFORMA_GL_DEBUG=1). '
            'They are off by default. Offscreen and software GL '
            'numbers are not the laptop GPU.'
        ),
    }

    if not platform_supports_opengl_widget():
        report['error'] = (
            f'QOpenGLWidget is not supported on platform {platform!r}. '
            'No frame was painted. On the laptop, run under the desktop '
            'GL platform (do not set QT_QPA_PLATFORM=offscreen).'
        )
        _emit(report, args.out)
        return 0

    from kenforma.ui.gl.viewport import KenformaGLViewport
    vsync_request['measurement_swap_interval'] = arm_viewport_swap_interval(
        KenformaGLViewport, args.novsync)
    view = KenformaGLViewport()
    vsync_request['widget_swap_interval_request'] = request_widget_swap_interval(
        view, args.novsync)
    _resize(view, app, args.width, args.height)
    view.show()
    _resize(view, app, args.width, args.height)
    if not _pump_until(app, view.isValid, 5.0):
        report['error'] = 'the GL context did not become valid'
        _emit(report, args.out)
        return 0

    identity = gl_identity(view)
    report['gl'] = identity
    report['representative'] = representative(platform, identity)

    view.load_assembly(assembly)
    # First paints compile the shader. They are not the orbit.
    if not _pump_until(app, lambda: view.paint_count() > 0, args.frame_budget):
        # grabFramebuffer forces the paint on some platforms.
        try:
            view.grabFramebuffer()
        except Exception as exc:
            report['error'] = f'no paint: {type(exc).__name__}: {exc}'
            _emit(report, args.out)
            return 0
        app.processEvents()
    if view.paint_count() < 1:
        report['error'] = 'load_assembly produced no paint'
        _emit(report, args.out)
        return 0

    report['painted'] = True
    pose = _camera_pose(view)
    report['pose'] = pose
    view.enable_gpu_timing('timer_query')
    # One orbit turns on the shipping lod-cut relink. Do that, and any
    # shader compile, before the timed window, then come back to the
    # framed pose so the three passes share it.
    print('settling: the first orbit relinks the lod-cut shader', flush=True)
    _settle(view, app, args.warmup, args.frame_budget, pose)
    report['gpu_timing_method'] = view.gpu_timing_method()
    report['gpu_fallback_reason'] = view.gpu_fallback_reason()

    if not args.skip_march:
        report['march'] = capture_march(view)
        app.processEvents()
        _restore_pose(view, pose)

    drive = resolve_drive(args.drive)
    report['drive_mode'] = drive
    sampler = GpuClockSampler()
    sampler.start()
    print(
        f'orbit full: {args.frames} frames, drive {drive}',
        flush=True,
    )
    full = orbit_frames(
        view, app, args.frames, args.frame_budget,
        drive=drive, warmup_s=args.sustained_warmup, sampler=sampler,
    )
    report['full_rows'] = full['rows']
    report['full'] = run_summary(full)
    report['full']['discarded_warmup'] = full.get('discarded_warmup')
    report['drive_label'] = full.get('drive_label')
    # Path mode (sustained or the selected update drive), not the
    # last frame's method. A grab on the update path is still ``update``.
    report['drive_mode'] = full.get('drive_mode') or drive
    print(f'  full timeouts {full["timeouts"]}', flush=True)

    if not args.skip_half:
        _resize(view, app, max(1, args.width // 2), max(1, args.height // 2))
        _restore_pose(view, pose)
        _settle(view, app, args.warmup, args.frame_budget, pose)
        print(f'orbit half: {args.frames} frames, drive {drive}', flush=True)
        half = orbit_frames(
            view, app, args.frames, args.frame_budget,
            drive=drive, warmup_s=args.sustained_warmup, sampler=sampler,
        )
        report['half_rows'] = half['rows']
        report['half'] = run_summary(half)
        report['half']['discarded_warmup'] = half.get('discarded_warmup')
        _resize(view, app, args.width, args.height)
        _restore_pose(view, pose)
    else:
        report['half'] = {}

    hits = fastener_hits(view)
    report['hidden_names'] = [h['name'] for h in hits]
    report['hidden_instances'] = hits
    if not args.skip_hide and hits:
        report['hidden_applied'] = hide_fasteners(view, hits)
        _restore_pose(view, pose)
        _settle(view, app, 1, args.frame_budget, pose)
        print(f'orbit hidden: {args.frames} frames, {len(hits)} fasteners',
              flush=True)
        if not args.skip_march:
            report['march_hidden'] = capture_march(view)
            app.processEvents()
            _restore_pose(view, pose)
        hidden = orbit_frames(
            view, app, args.frames, args.frame_budget,
            drive=drive, warmup_s=args.sustained_warmup, sampler=sampler,
        )
        report['hidden_rows'] = hidden['rows']
        report['hidden'] = run_summary(hidden)
        report['hidden']['discarded_warmup'] = hidden.get('discarded_warmup')
    else:
        report['hidden_applied'] = 0
        report['hidden'] = {}

    full_s = report['full']
    half_s = report.get('half') or {}
    pixels_full = full_s.get('pixels') or 0
    pixels_half = half_s.get('pixels') or 0
    pixel_ratio = (pixels_full / pixels_half) if pixels_half else None
    tier_compare = frames_trace_same(
        full.get('rows'), (half.get('rows') if not args.skip_half else []))
    report['tier_compare'] = tier_compare
    paired = median_paired_gpu_ratio(
        full.get('rows'), (half.get('rows') if not args.skip_half else []))
    gpu_full = (full_s.get('gpu_ms') or {}).get('median')
    gpu_half = (half_s.get('gpu_ms') or {}).get('median')
    report['display'] = read_display_timing(view, app)
    report['vsync'] = {
        'possible_vsync_quantisation': possible_vsync_quantisation(
            gpu_full, gpu_half, report['display'].get('refresh_hz')),
        'full': vblank_hit(gpu_full, report['display'].get('refresh_hz')),
        'half': vblank_hit(gpu_half, report['display'].get('refresh_hz')),
    }
    report['hide'] = hide_effect(
        full_s.get('last_tier_counts'),
        (report.get('hidden') or {}).get('last_tier_counts'),
        report.get('hidden_applied') or 0,
    )
    cpu_median = (full_s.get('cpu_ms') or {}).get('median')
    wait_median = (full_s.get('wait_ms') or {}).get('median')
    wall_median = (full_s.get('wall_ms') or {}).get('median')
    # Cadence may use wall_ms only for an all-update run with no timeout.
    # The printed drive is still the last frame's method.
    cadence_drive = full.get('drive') if harness_cadence_measurable(full) else None
    report['harness'] = {
        'wait_ms': wait_median,
        'wall_ms': wall_median,
        'drive': full.get('drive'),
        'timeouts': full.get('timeouts', 0),
        'platform': report.get('platform'),
        'refresh_hz': report['display'].get('refresh_hz'),
        'swap_interval': report['display'].get('swap_interval'),
    }
    verdict = classify_bottleneck(
        gpu_full=gpu_full,
        gpu_half=gpu_half,
        pixel_ratio=pixel_ratio,
        cpu_ms=cpu_median,
        wait_ms=wait_median,
        wall_ms=wall_median,
        gpu_ratio=paired,
        tiers_differ=tier_compare.get('compared') and not tier_compare.get('same'),
        drive=cadence_drive,
        timeouts=full.get('timeouts') or 0,
    )
    report['timing_environment'] = read_timing_environment(view)
    # Late is recorded either way. The sustained gate does not read it.
    # The swap-paced summary is where that count is printed.
    if (full.get('drive_mode') or drive) == 'sustained':
        report['query_reads'] = sustained_query_reads(view)
        report['query_reads']['late_scope'] = 'not a sustained gate'
    else:
        report['query_reads'] = query_read_accounting(view)
        report['query_reads']['late_scope'] = 'update'
    paint_median = (full_s.get('paint_ms') or {}).get('median')
    if paint_median is None:
        paint_median = gpu_full
    emitted = emit_bottleneck(
        verdict, full.get('rows'),
        drive=full.get('drive_mode') or full.get('drive'),
        environment=report['timing_environment'],
        query_reads=report['query_reads'],
        wait_ms=wait_median,
        gpu_ms=gpu_full,
        wall_ms_per_frame=full.get('wall_ms_per_frame'),
        paint_ms=paint_median,
        gl_debug=gl_debug,
    )
    sampler.stop()
    report['verdict_line'] = emitted['verdict_line']
    report['verdict_reason'] = emitted['verdict_reason']
    report['clock_guard'] = emitted['clock_guard']
    report['clocks'] = {
        'backend': sampler.backend,
        'samples': sampler.samples,
        'guard': emitted['clock_guard'],
    }
    report['bottleneck'] = emitted['bottleneck']
    text = one_screen(report)
    report['summary'] = text
    _emit(report, args.out)
    print(text, flush=True)
    return 0


def _emit(report: dict, path: Path) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, default=_json_default),
                    encoding='utf-8')
    print(f'wrote {path}', flush=True)


def _json_default(value):
    if isinstance(value, Path):
        return str(value)
    raise TypeError(f'not JSON serialisable: {type(value).__name__}')


if __name__ == '__main__':
    try:
        code = main()
    except Exception:
        import traceback
        traceback.print_exc()
        code = 1
    # A Kenforma window teardown has segfaulted on offscreen after the
    # report was already flushed. Exit without Qt destruction so the
    # JSON survives.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(code)
