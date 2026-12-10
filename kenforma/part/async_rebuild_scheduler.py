"""Priority-Queued Cancellable Background Rebuild Scheduler with Edit Coalescing.

Pure-Python deterministic CAD rebuild scheduler supporting:
- Priority ordering (lower integer = higher urgency, deterministic FIFO tie-break).
- Debounced edit coalescing per ``doc_id``: rapid successive parameter edits
  automatically supersede & cancel earlier pending jobs for the same document.
- Cooperative cancellation tokens for in-flight or queued rebuilds.
- Deterministic ``step_next()`` / ``drain_all()`` execution plus optional
  threaded background execution via ``ThreadPoolExecutor``.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
import heapq
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple


PRIORITY_INTERACTIVE = 0
PRIORITY_FEATURE_EDIT = 1
PRIORITY_BACKGROUND = 2


class RebuildAbortedError(RuntimeError):
    """Raised inside a rebuild task when its cooperative token is cancelled."""


class JobCancelToken:
    """Thread-safe cooperative cancellation token for a single rebuild job."""

    def __init__(self) -> None:
        self._ev = threading.Event()

    def cancel(self) -> None:
        self._ev.set()

    @property
    def cancelled(self) -> bool:
        return self._ev.is_set()

    def check(self) -> None:
        if self._ev.is_set():
            raise RebuildAbortedError("Rebuild job cancelled")


@dataclass(frozen=True)
class RebuildJobResult:
    job_id: int
    doc_id: str
    revision: int
    status: str  # "COMPLETED" | "CANCELLED" | "COALESCED" | "FAILED"
    value: Any = None
    error: str = ""


@dataclass
class _QueuedJob:
    priority: int
    seq: int
    job_id: int
    doc_id: str
    revision: int
    fn: Callable[[JobCancelToken], Any]
    token: JobCancelToken
    superseded: bool = False


class AsyncRebuildScheduler:
    """Priority-queued rebuild scheduler with per-document edit coalescing."""

    def __init__(self, *, max_workers: int = 2) -> None:
        if max_workers < 1:
            raise ValueError("max_workers must be >= 1")
        self._lock = threading.Lock()
        self._heap: List[Tuple[int, int, _QueuedJob]] = []
        self._latest_by_doc: Dict[str, _QueuedJob] = {}
        self._seq: int = 0
        self._next_job_id: int = 1
        self._history: List[RebuildJobResult] = []
        self._max_workers = int(max_workers)
        self.coalesced_count: int = 0
        self.cancelled_count: int = 0
        self.completed_count: int = 0

    def submit(
        self,
        doc_id: str,
        revision: int,
        fn: Callable[[JobCancelToken], Any],
        *,
        priority: int = PRIORITY_FEATURE_EDIT,
        coalesce: bool = True,
    ) -> Tuple[int, JobCancelToken]:
        """Enqueue a rebuild job; supersedes older queued job for same ``doc_id``."""
        with self._lock:
            if coalesce and doc_id in self._latest_by_doc:
                prev = self._latest_by_doc[doc_id]
                if not prev.superseded:
                    prev.superseded = True
                    prev.token.cancel()
                    self.coalesced_count += 1
                    self._history.append(RebuildJobResult(prev.job_id, prev.doc_id, prev.revision, "COALESCED"))

            jid = self._next_job_id
            self._next_job_id += 1
            self._seq += 1
            tok = JobCancelToken()
            job = _QueuedJob(int(priority), self._seq, jid, doc_id, int(revision), fn, tok)
            self._latest_by_doc[doc_id] = job
            heapq.heappush(self._heap, (job.priority, job.seq, job))
            return jid, tok

    def cancel_document(self, doc_id: str) -> bool:
        with self._lock:
            job = self._latest_by_doc.pop(doc_id, None)
            if job is None:
                return False
            job.superseded = True
            job.token.cancel()
            self.cancelled_count += 1
            self._history.append(RebuildJobResult(job.job_id, job.doc_id, job.revision, "CANCELLED"))
            return True

    @property
    def pending_count(self) -> int:
        with self._lock:
            return sum(1 for _, _, j in self._heap if not j.superseded and not j.token.cancelled)

    def _pop_next_runnable(self) -> Optional[_QueuedJob]:
        with self._lock:
            while self._heap:
                _, _, job = heapq.heappop(self._heap)
                if job.superseded:
                    continue
                if job.token.cancelled:
                    self.cancelled_count += 1
                    self._history.append(RebuildJobResult(job.job_id, job.doc_id, job.revision, "CANCELLED"))
                    continue
                if self._latest_by_doc.get(job.doc_id) is job:
                    del self._latest_by_doc[job.doc_id]
                return job
            return None

    def _execute_job(self, job: _QueuedJob) -> RebuildJobResult:
        try:
            job.token.check()
            val = job.fn(job.token)
            job.token.check()
            res = RebuildJobResult(job.job_id, job.doc_id, job.revision, "COMPLETED", value=val)
            with self._lock:
                self.completed_count += 1
                self._history.append(res)
            return res
        except RebuildAbortedError:
            res = RebuildJobResult(job.job_id, job.doc_id, job.revision, "CANCELLED")
            with self._lock:
                self.cancelled_count += 1
                self._history.append(res)
            return res
        except Exception as exc:
            res = RebuildJobResult(job.job_id, job.doc_id, job.revision, "FAILED", error=str(exc))
            with self._lock:
                self._history.append(res)
            return res

    def step_next(self) -> Optional[RebuildJobResult]:
        """Pop and run the highest-priority non-coalesced job synchronously."""
        job = self._pop_next_runnable()
        if job is None:
            return None
        return self._execute_job(job)

    def drain_all(self, *, parallel: bool = False) -> Tuple[RebuildJobResult, ...]:
        """Run all pending non-coalesced jobs in priority order (or threaded pool)."""
        jobs: List[_QueuedJob] = []
        while True:
            j = self._pop_next_runnable()
            if j is None:
                break
            jobs.append(j)
        if not jobs:
            return ()
        if not parallel or self._max_workers == 1 or len(jobs) == 1:
            return tuple(self._execute_job(j) for j in jobs)
        with ThreadPoolExecutor(max_workers=min(self._max_workers, len(jobs))) as pool:
            futs: List[Future[RebuildJobResult]] = [pool.submit(self._execute_job, j) for j in jobs]
            return tuple(f.result() for f in futs)

    def history(self) -> Tuple[RebuildJobResult, ...]:
        with self._lock:
            return tuple(self._history)
