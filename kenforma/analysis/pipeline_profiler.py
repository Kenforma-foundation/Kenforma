"""Lightweight Hierarchical Span Profiler & Chrome-Trace JSON Exporter.

Pure-Python zero-dependency CAD pipeline profiler providing:
- Nested context-manager spans (``with profiler.span("tessellate", cat="geom"):``)
  tracking inclusive duration, exclusive (self) duration, parent linkage & depth.
- Deterministic injectable monotonic clock for reproducible telemetry tests.
- Rolled-up per-span aggregate statistics (count, total_us, self_us, max_us).
- Chrome Trace Event Format (``chrome://tracing`` / Perfetto) ``traceEvents``
  JSON exporter.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
import json
import threading
import time
from typing import Any, Callable, Dict, Iterator, List, Mapping, Optional, Tuple


@dataclass(frozen=True)
class ProfileSpan:
    span_id: int
    parent_id: Optional[int]
    name: str
    category: str
    depth: int
    start_us: float
    dur_us: float
    self_us: float
    tid: int
    args: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class SpanSummary:
    name: str
    call_count: int
    total_us: float
    self_us: float
    max_us: float
    mean_us: float


class PipelineProfiler:
    """Thread-safe hierarchical span profiler with Chrome-trace export."""

    def __init__(
        self,
        *,
        clock_ns: Optional[Callable[[], int]] = None,
        pid: int = 1,
    ) -> None:
        self._clock_ns = clock_ns or time.perf_counter_ns
        self._pid = int(pid)
        self._t0_ns = int(self._clock_ns())
        self._lock = threading.Lock()
        self._local = threading.local()
        self._next_id = 1
        self._spans: List[ProfileSpan] = []

    def _stack(self) -> List[Tuple[int, float]]:
        # Stack items: (span_id, child_dur_acc_us)
        st = getattr(self._local, "stack", None)
        if st is None:
            st = []
            self._local.stack = st
        return st

    @contextmanager
    def span(
        self,
        name: str,
        *,
        cat: str = "cad",
        args: Optional[Mapping[str, Any]] = None,
    ) -> Iterator[int]:
        stack = self._stack()
        parent_id = stack[-1][0] if stack else None
        depth = len(stack)
        with self._lock:
            sid = self._next_id
            self._next_id += 1

        start_ns = int(self._clock_ns())
        stack.append((sid, 0.0))
        try:
            yield sid
        finally:
            end_ns = int(self._clock_ns())
            _, child_us = stack.pop()
            dur_us = max(0.0, (end_ns - start_ns) / 1000.0)
            self_us = max(0.0, dur_us - child_us)
            start_us = max(0.0, (start_ns - self._t0_ns) / 1000.0)

            if stack:
                p_id, p_child = stack[-1]
                stack[-1] = (p_id, p_child + dur_us)

            rec = ProfileSpan(
                span_id=sid,
                parent_id=parent_id,
                name=name,
                category=cat,
                depth=depth,
                start_us=start_us,
                dur_us=dur_us,
                self_us=self_us,
                tid=threading.get_ident() & 0xFFFF,
                args=dict(args) if args else {},
            )
            with self._lock:
                self._spans.append(rec)

    @property
    def spans(self) -> Tuple[ProfileSpan, ...]:
        with self._lock:
            return tuple(self._spans)

    def summarize(self) -> Tuple[SpanSummary, ...]:
        grouped: Dict[str, List[ProfileSpan]] = {}
        for sp in self.spans:
            grouped.setdefault(sp.name, []).append(sp)
        out: List[SpanSummary] = []
        for name, items in grouped.items():
            tot = sum(s.dur_us for s in items)
            slf = sum(s.self_us for s in items)
            mx = max(s.dur_us for s in items)
            out.append(SpanSummary(name, len(items), tot, slf, mx, tot / float(len(items))))

        def _by_total_desc(sm: SpanSummary) -> Tuple[float, str]:
            return (-sm.total_us, sm.name)

        return tuple(sorted(out, key=_by_total_desc))

    def to_chrome_trace_dict(self) -> Dict[str, Any]:
        events = [
            {
                "name": s.name,
                "cat": s.category,
                "ph": "X",
                "ts": round(s.start_us, 3),
                "dur": round(s.dur_us, 3),
                "pid": self._pid,
                "tid": s.tid,
                "args": s.args,
            }
            for s in self.spans
        ]
        return {"traceEvents": events, "displayTimeUnit": "ms"}

    def export_chrome_trace_json(self) -> str:
        return json.dumps(self.to_chrome_trace_dict(), indent=2, sort_keys=True)
