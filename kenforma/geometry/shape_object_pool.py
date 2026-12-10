"""Thread-Safe Ref-Counted B-Rep & Mesh Buffer Pool with Byte-Budget Watermarks.

Pure-Python thread-safe object pool for heavy OCC B-Rep shapes and NumPy mesh
buffers:
- Reference-counted handles (``with pool.acquire(key, factory, byte_size) as h:``)
  guaranteeing live handles (``refcount > 0``) are never evicted while in use.
- High/low byte-budget watermarks: exceeding ``high_watermark_bytes`` triggers
  LRU eviction of idle (``refcount == 0``) entries down to ``low_watermark_bytes``.
- Zero-leak diagnostics & optional release destructor callbacks.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass
import threading
from typing import Any, Callable, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class PoolStats:
    live_handles: int
    idle_handles: int
    live_bytes: int
    idle_bytes: int
    total_bytes: int
    high_watermark_bytes: int
    low_watermark_bytes: int
    hits: int
    misses: int
    evictions: int


@dataclass
class _PoolEntry:
    key: str
    value: Any
    byte_size: int
    refcount: int = 0
    on_evict: Optional[Callable[[Any], None]] = None


class PooledHandle:
    """RAII reference-counted handle into ``ShapeObjectPool``."""

    def __init__(self, pool: "ShapeObjectPool", key: str, value: Any) -> None:
        self._pool = pool
        self.key = key
        self.value = value
        self._released = False

    def release(self) -> None:
        if not self._released:
            self._released = True
            self._pool._release(self.key)

    def __enter__(self) -> "PooledHandle":
        return self

    def __exit__(self, _exc_type: Any, _exc: Any, _tb: Any) -> None:
        self.release()


class ShapeObjectPool:
    """Thread-safe ref-counted LRU object pool with high/low byte watermarks."""

    def __init__(
        self,
        *,
        high_watermark_bytes: int = 128 * 1024 * 1024,
        low_watermark_bytes: Optional[int] = None,
    ) -> None:
        if high_watermark_bytes < 1:
            raise ValueError("high_watermark_bytes must be >= 1")
        low = int(high_watermark_bytes * 0.75) if low_watermark_bytes is None else int(low_watermark_bytes)
        if not (0 <= low <= high_watermark_bytes):
            raise ValueError("low_watermark_bytes must satisfy 0 <= low <= high_watermark_bytes")
        self._high = int(high_watermark_bytes)
        self._low = low
        self._lock = threading.Lock()
        self._entries: Dict[str, _PoolEntry] = {}
        self._idle_lru: OrderedDict[str, None] = OrderedDict()
        self._total_bytes: int = 0
        self.hits: int = 0
        self.misses: int = 0
        self.evictions: int = 0

    def acquire(
        self,
        key: str,
        factory: Callable[[], Any],
        byte_size: int,
        *,
        on_evict: Optional[Callable[[Any], None]] = None,
    ) -> PooledHandle:
        if byte_size < 0:
            raise ValueError("byte_size must be non-negative")
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                entry.refcount += 1
                self._idle_lru.pop(key, None)
                self.hits += 1
                return PooledHandle(self, key, entry.value)

        # Build outside lock to allow concurrent factory construction
        val = factory()
        with self._lock:
            entry = self._entries.get(key)
            if entry is not None:
                entry.refcount += 1
                self._idle_lru.pop(key, None)
                self.hits += 1
                return PooledHandle(self, key, entry.value)

            entry = _PoolEntry(key=key, value=val, byte_size=int(byte_size), refcount=1, on_evict=on_evict)
            self._entries[key] = entry
            self._total_bytes += entry.byte_size
            self.misses += 1
            self._evict_if_needed_locked()
            return PooledHandle(self, key, entry.value)

    def _release(self, key: str) -> None:
        with self._lock:
            entry = self._entries.get(key)
            if entry is None:
                return
            entry.refcount = max(0, entry.refcount - 1)
            if entry.refcount == 0:
                self._idle_lru[key] = None
                self._idle_lru.move_to_end(key)
                self._evict_if_needed_locked()

    def _evict_if_needed_locked(self) -> List[str]:
        evicted: List[str] = []
        if self._total_bytes <= self._high:
            return evicted
        while self._total_bytes > self._low and self._idle_lru:
            k, _ = self._idle_lru.popitem(last=False)
            entry = self._entries.pop(k, None)
            if entry is None:
                continue
            self._total_bytes -= entry.byte_size
            self.evictions += 1
            evicted.append(k)
            if entry.on_evict is not None:
                entry.on_evict(entry.value)
        return evicted

    def active_keys(self) -> Tuple[str, ...]:
        with self._lock:
            return tuple(sorted(k for k, e in self._entries.items() if e.refcount > 0))

    def stats(self) -> PoolStats:
        with self._lock:
            live_h = sum(1 for e in self._entries.values() if e.refcount > 0)
            idle_h = len(self._entries) - live_h
            live_b = sum(e.byte_size for e in self._entries.values() if e.refcount > 0)
            idle_b = self._total_bytes - live_b
            return PoolStats(
                live_handles=live_h,
                idle_handles=idle_h,
                live_bytes=live_b,
                idle_bytes=idle_b,
                total_bytes=self._total_bytes,
                high_watermark_bytes=self._high,
                low_watermark_bytes=self._low,
                hits=self.hits,
                misses=self.misses,
                evictions=self.evictions,
            )
