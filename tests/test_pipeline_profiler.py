"""Tests for Hierarchical Span Profiler & Chrome-Trace JSON Exporter."""

from __future__ import annotations

import json
import pytest

from kenforma.analysis.pipeline_profiler import PipelineProfiler


def test_hierarchical_profiler_inclusive_self_times_and_chrome_trace() -> None:
    # Deterministic synthetic clock advancing in explicit microsecond steps
    t_ns = [0]

    def _clock() -> int:
        return t_ns[0]

    prof = PipelineProfiler(clock_ns=_clock, pid=7)
    with prof.span("rebuild_part", cat="kernel", args={"part": "Bracket"}):
        t_ns[0] += 100_000  # 100 us self work before child
        with prof.span("boolean_cut", cat="occ"):
            t_ns[0] += 300_000  # 300 us child work
        with prof.span("tessellate", cat="mesh"):
            t_ns[0] += 200_000  # 200 us child work
        t_ns[0] += 50_000  # 50 us self work after children

    spans = prof.spans
    assert len(spans) == 3
    root = [s for s in spans if s.name == "rebuild_part"][0]
    assert root.depth == 0
    assert root.dur_us == pytest.approx(650.0)
    assert root.self_us == pytest.approx(150.0)

    summary = prof.summarize()
    assert summary[0].name == "rebuild_part"
    assert summary[0].call_count == 1
    assert summary[0].total_us == pytest.approx(650.0)

    doc = json.loads(prof.export_chrome_trace_json())
    assert "traceEvents" in doc
    assert len(doc["traceEvents"]) == 3
    assert all(ev["ph"] == "X" and ev["pid"] == 7 for ev in doc["traceEvents"])
