"""Deterministic tracemalloc peak-memory budget monitor and leak-regression detector.

Instruments repeated CAD rebuild loops with `tracemalloc` + explicit GC cycles
and fits an OLS memory-growth slope across post-warmup iterations to catch both
peak-budget overruns and monotonic memory leaks deterministically.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import gc
import tracemalloc
from typing import Any

import numpy as np


@dataclass(frozen=True)
class IterationMemorySample:
    """Post-GC memory snapshot for a single rebuild iteration."""

    iteration: int
    current_bytes: int
    peak_bytes: int
    delta_bytes: int


@dataclass(frozen=True)
class MemoryBudgetReport:
    """Summary of peak-memory budget compliance and leak-slope regression check."""

    samples: tuple[IterationMemorySample, ...]
    peak_bytes: int
    budget_bytes: int
    slope_bytes_per_iter: float
    max_slope_bytes_per_iter: float
    within_budget: bool
    leak_detected: bool
    passed: bool


def compute_memory_growth_slope(samples: tuple[IterationMemorySample, ...]) -> float:
    """Compute OLS linear growth slope (bytes / iteration) over memory samples."""
    if len(samples) < 2:
        return 0.0
    x = np.array([s.iteration for s in samples], dtype=np.float64)
    y = np.array([s.current_bytes for s in samples], dtype=np.float64)
    x_mean = float(np.mean(x))
    y_mean = float(np.mean(y))
    denom = float(np.sum((x - x_mean) ** 2))
    if denom <= 1e-12:
        return 0.0
    return float(np.sum((x - x_mean) * (y - y_mean)) / denom)


def run_memory_budget_guard(
    step_fn: Callable[[int], Any],
    *,
    iterations: int = 12,
    warmup: int = 3,
    budget_bytes: int = 16 * 1024 * 1024,
    max_slope_bytes_per_iter: float = 4096.0,
) -> MemoryBudgetReport:
    """Execute `step_fn(i)` repeatedly under `tracemalloc` and enforce memory budgets."""
    if iterations < 2:
        raise ValueError(f"iterations must be >= 2, got {iterations}")
    if warmup < 0:
        raise ValueError(f"warmup must be >= 0, got {warmup}")
    if budget_bytes <= 0:
        raise ValueError(f"budget_bytes must be > 0, got {budget_bytes}")

    already_tracing = tracemalloc.is_tracing()
    if not already_tracing:
        tracemalloc.start()

    samples: list[IterationMemorySample] = []
    max_peak = 0
    try:
        for i in range(warmup):
            step_fn(i)
        gc.collect()
        tracemalloc.reset_peak()
        prev_curr, _ = tracemalloc.get_traced_memory()

        for k in range(iterations):
            step_fn(warmup + k)
            gc.collect()
            curr, peak = tracemalloc.get_traced_memory()
            if peak > max_peak:
                max_peak = peak
            samples.append(
                IterationMemorySample(
                    iteration=k,
                    current_bytes=int(curr),
                    peak_bytes=int(peak),
                    delta_bytes=int(curr - prev_curr),
                )
            )
            prev_curr = curr
    finally:
        if not already_tracing:
            tracemalloc.stop()

    sample_tuple = tuple(samples)
    slope = compute_memory_growth_slope(sample_tuple)
    within_budget = max_peak <= budget_bytes
    leak_detected = slope > max_slope_bytes_per_iter
    return MemoryBudgetReport(
        samples=sample_tuple,
        peak_bytes=int(max_peak),
        budget_bytes=int(budget_bytes),
        slope_bytes_per_iter=slope,
        max_slope_bytes_per_iter=float(max_slope_bytes_per_iter),
        within_budget=within_budget,
        leak_detected=leak_detected,
        passed=within_budget and not leak_detected,
    )
