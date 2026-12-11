"""Parallel branch/tool evaluation & streaming STEP export helpers.

Provides deterministic parallel execution of independent solid/tool builders
via ``ThreadPoolExecutor`` and streaming multi-solid STEP AP214 export backed
by ``kenforma.export.parallel_step_writer``. All OCC imports are strictly lazy.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
from pathlib import Path
import time
from typing import Any, Callable, Sequence


@dataclass(frozen=True)
class ParallelToolBuildResult:
    tool_count: int
    succeeded: int
    elapsed_ms: float
    shapes: tuple[Any, ...]


@dataclass(frozen=True)
class StreamingStepExportResult:
    path: Path
    solid_count: int
    entity_count: int
    file_size_bytes: int
    elapsed_ms: float
    sha256_hex: str


def evaluate_independent_tools_parallel(
    tool_builders: Sequence[Callable[[], Any]],
    *,
    max_workers: int = 4,
) -> ParallelToolBuildResult:
    """Evaluate independent tool/branch builders concurrently in deterministic order."""
    t0 = time.perf_counter()
    n = len(tool_builders)
    if n == 0:
        return ParallelToolBuildResult(0, 0, 0.0, ())
    if n == 1 or max_workers <= 1:
        shapes = tuple(fn() for fn in tool_builders)
        dt = (time.perf_counter() - t0) * 1000.0
        ok = sum(1 for s in shapes if s is not None)
        return ParallelToolBuildResult(n, ok, dt, shapes)

    workers = min(max(int(max_workers), 1), n)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fn) for fn in tool_builders]
        shapes = tuple(f.result() for f in futures)
    dt = (time.perf_counter() - t0) * 1000.0
    ok = sum(1 for s in shapes if s is not None)
    return ParallelToolBuildResult(n, ok, dt, shapes)


def export_solids_streaming_step(
    solids: Sequence[Any],
    output_path: Path | str,
    *,
    max_workers: int = 4,
) -> StreamingStepExportResult:
    """Serialize one or more OCC solids to a STEP AP214 file with SHA-256 digest."""
    if not solids:
        raise ValueError('solids must be non-empty')
    out = Path(output_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()

    if len(solids) >= 2:
        from kenforma.export.parallel_step_writer import export_occ_solids_parallel_step

        res = export_occ_solids_parallel_step(list(solids), out, max_workers=max_workers)
        raw = out.read_bytes()
        dt = (time.perf_counter() - t0) * 1000.0
        return StreamingStepExportResult(
            path=out,
            solid_count=len(solids),
            entity_count=res.total_entities,
            file_size_bytes=len(raw),
            elapsed_ms=dt,
            sha256_hex=hashlib.sha256(raw).hexdigest(),
        )

    from OCC.Core.IFSelect import IFSelect_RetDone
    from OCC.Core.STEPControl import STEPControl_AsIs, STEPControl_Writer

    writer = STEPControl_Writer()
    writer.Transfer(solids[0], STEPControl_AsIs)
    status = writer.Write(str(out))
    if status != IFSelect_RetDone:
        raise RuntimeError(f'STEPControl_Writer.Write returned status {status}')
    raw = out.read_bytes()
    entity_count = sum(1 for ln in raw.splitlines() if ln.startswith(b'#'))
    dt = (time.perf_counter() - t0) * 1000.0
    return StreamingStepExportResult(
        path=out,
        solid_count=1,
        entity_count=entity_count,
        file_size_bytes=len(raw),
        elapsed_ms=dt,
        sha256_hex=hashlib.sha256(raw).hexdigest(),
    )
