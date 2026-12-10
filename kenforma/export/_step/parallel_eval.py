"""Thread-safe parallel OCC evaluation helper for independent bodies & pattern instances.

Zero OCC imports at module load: OpenCASCADE classes are imported lazily only
when copying, transforming, or fusing live ``TopoDS_Shape`` instances.

Uses :class:`concurrent.futures.ThreadPoolExecutor` (OpenCASCADE C++ kernels
release the GIL during geometry construction and booleans) with strict
index-keyed deterministic result ordering and an automatic sequential fallback
when ``max_workers <= 1`` or ``len(tasks) <= 1``.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import os
import time
from typing import Any, Callable, Sequence


@dataclass(frozen=True)
class ParallelEvalResult:
    """Deterministic output and timing summary for parallel shape evaluation."""

    shapes: tuple[Any, ...]
    elapsed_s: float
    workers_used: int
    mode: str

    def to_dict(self) -> dict[str, Any]:
        return {
            'n_shapes': len(self.shapes),
            'elapsed_s': round(self.elapsed_s, 6),
            'workers_used': self.workers_used,
            'mode': self.mode,
        }


def _copy_shape_if_occ(shape: Any) -> Any:
    if shape is None or not hasattr(shape, 'ShapeType'):
        return shape
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Copy

    return BRepBuilderAPI_Copy(shape, True).Shape()


def _resolve_workers(n_tasks: int, max_workers: int | None) -> int:
    if n_tasks <= 1:
        return 1
    if max_workers is None:
        return min(n_tasks, max(1, os.cpu_count() or 1))
    if max_workers <= 1:
        return 1
    return min(n_tasks, int(max_workers))


def evaluate_shapes_parallel_with_stats(
    tasks: Sequence[Callable[[], Any]],
    *,
    max_workers: int | None = None,
    copy_shapes: bool = False,
) -> ParallelEvalResult:
    """Execute independent shape-builder *tasks* and return deterministic results.

    Parameters
    ----------
    tasks : Sequence[Callable[[], Any]]
        Zero-argument callables each producing an independent shape or value.
    max_workers : int | None
        Maximum worker threads. Values ``<= 1`` (or ``len(tasks) <= 1``) run
        sequentially on the calling thread without spawning a pool.
    copy_shapes : bool, default False
        When True, lazily deep-copy any returned OCC ``TopoDS_Shape`` via
        ``BRepBuilderAPI_Copy(..., True)`` so downstream booleans are isolated.
    """
    task_list = list(tasks)
    t0 = time.perf_counter()
    if not task_list:
        return ParallelEvalResult(shapes=(), elapsed_s=0.0, workers_used=0, mode='sequential')

    workers = _resolve_workers(len(task_list), max_workers)

    def _run_one(fn: Callable[[], Any]) -> Any:
        out = fn()
        return _copy_shape_if_occ(out) if copy_shapes else out

    if workers <= 1:
        results = [_run_one(fn) for fn in task_list]
        return ParallelEvalResult(
            shapes=tuple(results),
            elapsed_s=time.perf_counter() - t0,
            workers_used=1,
            mode='sequential',
        )

    results: list[Any] = [None] * len(task_list)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_run_one, fn) for fn in task_list]
        for idx, fut in enumerate(futures):
            results[idx] = fut.result()

    return ParallelEvalResult(
        shapes=tuple(results),
        elapsed_s=time.perf_counter() - t0,
        workers_used=workers,
        mode='parallel',
    )


def evaluate_shapes_parallel(
    tasks: Sequence[Callable[[], Any]],
    *,
    max_workers: int | None = None,
    copy_shapes: bool = False,
) -> list[Any]:
    """Run independent *tasks* in parallel (or sequentially if ``max_workers <= 1``).

    Always returns a ``list`` in the exact same order as *tasks*.
    """
    res = evaluate_shapes_parallel_with_stats(
        tasks, max_workers=max_workers, copy_shapes=copy_shapes
    )
    return list(res.shapes)


def build_pattern_instances_parallel(
    base_shape: Any,
    offsets_mm: Sequence[tuple[float, float, float]],
    *,
    max_workers: int | None = None,
) -> list[Any]:
    """Build translated copies of an OCC ``base_shape`` at *offsets_mm* in parallel."""
    from OCC.Core.BRepBuilderAPI import BRepBuilderAPI_Transform
    from OCC.Core.gp import gp_Trsf, gp_Vec

    offsets = [(float(x), float(y), float(z)) for x, y, z in offsets_mm]
    if not offsets:
        return []

    def _make_task(dx: float, dy: float, dz: float) -> Callable[[], Any]:
        def _build() -> Any:
            trsf = gp_Trsf()
            trsf.SetTranslation(gp_Vec(dx, dy, dz))
            return BRepBuilderAPI_Transform(base_shape, trsf, True).Shape()
        return _build

    tasks = [_make_task(dx, dy, dz) for dx, dy, dz in offsets]
    return evaluate_shapes_parallel(tasks, max_workers=max_workers)


def fuse_shapes_deterministic(shapes: Sequence[Any]) -> Any:
    """Deterministically fuse *shapes* via balanced binary reduction."""
    current = list(shapes)
    if not current:
        return None
    if len(current) == 1:
        return current[0]
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Fuse

    while len(current) > 1:
        nxt: list[Any] = []
        for i in range(0, len(current), 2):
            if i + 1 < len(current):
                nxt.append(BRepAlgoAPI_Fuse(current[i], current[i + 1]).Shape())
            else:
                nxt.append(current[i])
        current = nxt
    return current[0]
