"""Double-buffered background artifact writer with atomic rename and SHA-256.

Streams serialized CAD/export artifacts asynchronously on a background worker
thread, computing incremental SHA-256 digests and committing via atomic
`os.replace` so readers never observe partial files.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import queue
import threading
import time


@dataclass(frozen=True)
class ArtifactWriteReceipt:
    """Completion receipt for a single asynchronously written artifact."""

    job_id: int
    target_path: Path
    bytes_written: int
    sha256_hex: str
    chunk_count: int
    elapsed_ms: float


@dataclass(frozen=True)
class _WriteJob:
    job_id: int
    target_path: Path
    chunks: tuple[bytes, ...]
    fsync: bool


class AsyncArtifactWriter:
    """Double-buffered background writer with atomic rename and streaming SHA-256."""

    def __init__(self, *, max_buffered_jobs: int = 2) -> None:
        if max_buffered_jobs < 1:
            raise ValueError(f"max_buffered_jobs must be >= 1, got {max_buffered_jobs}")
        self._queue: queue.Queue[_WriteJob | None] = queue.Queue(maxsize=max_buffered_jobs)
        self._receipts: dict[int, ArtifactWriteReceipt] = {}
        self._error: BaseException | None = None
        self._lock = threading.Lock()
        self._next_job_id = 0
        self._closed = False
        self._worker = threading.Thread(
            target=self._run_worker,
            name="kenforma-async-artifact-writer",
            daemon=True,
        )
        self._worker.start()

    def submit_bytes(
        self,
        target_path: str | Path,
        data: bytes,
        *,
        chunk_size: int = 65536,
        fsync: bool = False,
    ) -> int:
        """Queue a `bytes` payload split into streaming chunks."""
        if chunk_size <= 0:
            raise ValueError(f"chunk_size must be > 0, got {chunk_size}")
        mv = memoryview(data)
        chunks = tuple(bytes(mv[i : i + chunk_size]) for i in range(0, len(mv), chunk_size))
        if not chunks:
            chunks = (b"",)
        return self.submit_chunks(target_path, chunks, fsync=fsync)

    def submit_chunks(
        self,
        target_path: str | Path,
        chunks: Iterable[bytes],
        *,
        fsync: bool = False,
    ) -> int:
        """Queue an iterable of `bytes` chunks for atomic background write."""
        if self._closed:
            raise RuntimeError("Cannot submit to a closed AsyncArtifactWriter")
        self._raise_if_failed()
        materialized = tuple(bytes(c) for c in chunks)
        job_id = self._next_job_id
        self._next_job_id += 1
        job = _WriteJob(
            job_id=job_id,
            target_path=Path(target_path),
            chunks=materialized,
            fsync=fsync,
        )
        self._queue.put(job)
        return job_id

    def wait_all(self) -> tuple[ArtifactWriteReceipt, ...]:
        """Flush all queued jobs and return receipts in deterministic submission order."""
        self._queue.join()
        self._raise_if_failed()
        with self._lock:
            return tuple(self._receipts[i] for i in sorted(self._receipts))

    def close(self) -> tuple[ArtifactWriteReceipt, ...]:
        """Flush queued jobs, stop background thread, and return all receipts."""
        if not self._closed:
            self._closed = True
            self._queue.put(None)
            self._worker.join()
        self._raise_if_failed()
        with self._lock:
            return tuple(self._receipts[i] for i in sorted(self._receipts))

    def __enter__(self) -> AsyncArtifactWriter:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def _raise_if_failed(self) -> None:
        with self._lock:
            err = self._error
        if err is not None:
            raise RuntimeError(f"Background artifact write failed: {err}") from err

    def _run_worker(self) -> None:
        while True:
            job = self._queue.get()
            if job is None:
                self._queue.task_done()
                return
            try:
                receipt = self._execute_job(job)
                with self._lock:
                    self._receipts[job.job_id] = receipt
            except BaseException as exc:  # pragma: no cover - defensive capture
                with self._lock:
                    self._error = exc
            finally:
                self._queue.task_done()

    @staticmethod
    def _execute_job(job: _WriteJob) -> ArtifactWriteReceipt:
        t0 = time.perf_counter()
        target = job.target_path
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = target.parent / f".{target.name}.tmp.{os.getpid()}.{job.job_id}"
        hasher = hashlib.sha256()
        total_bytes = 0
        try:
            with tmp_path.open("wb") as fh:
                for chunk in job.chunks:
                    if chunk:
                        fh.write(chunk)
                        hasher.update(chunk)
                        total_bytes += len(chunk)
                fh.flush()
                if job.fsync:
                    os.fsync(fh.fileno())
            os.replace(tmp_path, target)
        except BaseException:
            if tmp_path.exists():
                tmp_path.unlink(missing_ok=True)
            raise
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return ArtifactWriteReceipt(
            job_id=job.job_id,
            target_path=target,
            bytes_written=total_bytes,
            sha256_hex=hasher.hexdigest(),
            chunk_count=len(job.chunks),
            elapsed_ms=elapsed_ms,
        )
