"""Multi-sheet concurrent SVG/DXF drawing batch renderer.

Renders independent engineering drawing sheets concurrently across a thread
pool while guaranteeing deterministic output ordering, byte-exact SHA-256
digests, and zero OCC/Qt dependencies at import time.
"""

from __future__ import annotations

from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
import hashlib
import time


@dataclass(frozen=True)
class SheetRenderJob:
    """Declarative specification for a single drawing sheet render."""

    sheet_id: str
    title: str
    width_mm: float = 297.0
    height_mm: float = 210.0
    output_format: str = "svg"
    lines: tuple[tuple[float, float, float, float], ...] = ()


@dataclass(frozen=True)
class SheetRenderArtifact:
    """Rendered sheet text payload with deterministic SHA-256 telemetry."""

    sheet_id: str
    output_format: str
    content: str
    byte_size: int
    sha256_hex: str
    elapsed_ms: float


@dataclass(frozen=True)
class ParallelDrawingBatchReport:
    """Aggregate report for a concurrent multi-sheet drawing batch."""

    artifacts: tuple[SheetRenderArtifact, ...]
    sheet_count: int
    workers_used: int
    total_bytes: int
    elapsed_ms: float


def _render_svg(job: SheetRenderJob) -> str:
    w = job.width_mm
    h = job.height_mm
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w:.2f}mm" height="{h:.2f}mm" viewBox="0 0 {w:.2f} {h:.2f}">',
        f'  <title>{job.title}</title>',
        f'  <rect x="5.00" y="5.00" width="{w - 10.0:.2f}" height="{h - 10.0:.2f}" fill="none" stroke="#000" stroke-width="0.5"/>',
    ]
    for x1, y1, x2, y2 in job.lines:
        parts.append(
            f'  <line x1="{x1:.3f}" y1="{y1:.3f}" x2="{x2:.3f}" y2="{y2:.3f}" stroke="#000" stroke-width="0.35"/>'
        )
    parts.append("</svg>\n")
    return "\n".join(parts)


def _render_dxf(job: SheetRenderJob) -> str:
    lines = ["0", "SECTION", "2", "ENTITIES"]
    for x1, y1, x2, y2 in job.lines:
        lines.extend([
            "0", "LINE", "8", "0",
            "10", f"{x1:.4f}", "20", f"{y1:.4f}", "30", "0.0000",
            "11", f"{x2:.4f}", "21", f"{y2:.4f}", "31", "0.0000",
        ])
    lines.extend(["0", "ENDSEC", "0", "EOF", ""])
    return "\n".join(lines)


def render_sheet_artifact(job: SheetRenderJob) -> SheetRenderArtifact:
    """Render one `SheetRenderJob` deterministically to SVG or DXF R12."""
    t0 = time.perf_counter()
    fmt = job.output_format.lower()
    if fmt == "svg":
        content = _render_svg(job)
    elif fmt == "dxf":
        content = _render_dxf(job)
    else:
        raise ValueError(f"Unsupported output_format {job.output_format!r}; expected 'svg' or 'dxf'")
    raw = content.encode("utf-8")
    digest = hashlib.sha256(raw).hexdigest()
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return SheetRenderArtifact(
        sheet_id=job.sheet_id,
        output_format=fmt,
        content=content,
        byte_size=len(raw),
        sha256_hex=digest,
        elapsed_ms=elapsed_ms,
    )


def render_drawing_batch_parallel(
    jobs: Sequence[SheetRenderJob],
    *,
    max_workers: int = 4,
) -> ParallelDrawingBatchReport:
    """Render a sequence of drawing sheets concurrently in deterministic order."""
    if max_workers < 1:
        raise ValueError(f"max_workers must be >= 1, got {max_workers}")
    t0 = time.perf_counter()
    n = len(jobs)
    if n == 0:
        return ParallelDrawingBatchReport((), 0, 0, 0, (time.perf_counter() - t0) * 1000.0)

    workers = min(max_workers, n)
    if workers == 1:
        artifacts = tuple(render_sheet_artifact(j) for j in jobs)
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            artifacts = tuple(pool.map(render_sheet_artifact, jobs))

    total_bytes = sum(a.byte_size for a in artifacts)
    elapsed_ms = (time.perf_counter() - t0) * 1000.0
    return ParallelDrawingBatchReport(
        artifacts=artifacts,
        sheet_count=n,
        workers_used=workers,
        total_bytes=total_bytes,
        elapsed_ms=elapsed_ms,
    )
