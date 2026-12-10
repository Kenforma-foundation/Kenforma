"""Unit tests for multi-sheet concurrent SVG/DXF drawing batch renderer."""

from __future__ import annotations

import pytest

from kenforma.drawing.parallel_sheet_renderer import (
    SheetRenderJob,
    render_drawing_batch_parallel,
    render_sheet_artifact,
)


def test_parallel_batch_matches_serial_deterministically() -> None:
    jobs = [
        SheetRenderJob(
            sheet_id=f"SH-{i:03d}",
            title=f"Bracket Sheet {i}",
            output_format="svg" if i % 2 == 0 else "dxf",
            lines=((10.0, 10.0, 100.0 + i, 50.0), (10.0, 50.0, 100.0 + i, 10.0)),
        )
        for i in range(12)
    ]

    serial = render_drawing_batch_parallel(jobs, max_workers=1)
    parallel = render_drawing_batch_parallel(jobs, max_workers=4)

    assert parallel.sheet_count == 12
    assert parallel.workers_used == 4
    assert parallel.total_bytes == serial.total_bytes
    assert [a.sheet_id for a in parallel.artifacts] == [j.sheet_id for j in jobs]
    assert [a.sha256_hex for a in parallel.artifacts] == [a.sha256_hex for a in serial.artifacts]
    assert "<svg" in parallel.artifacts[0].content
    assert "ENTITIES" in parallel.artifacts[1].content


def test_parallel_batch_empty_and_validation() -> None:
    empty = render_drawing_batch_parallel([], max_workers=4)
    assert empty.sheet_count == 0
    assert empty.artifacts == ()

    with pytest.raises(ValueError):
        render_drawing_batch_parallel([], max_workers=0)
    with pytest.raises(ValueError):
        render_sheet_artifact(SheetRenderJob("S1", "Bad", output_format="pdf"))
