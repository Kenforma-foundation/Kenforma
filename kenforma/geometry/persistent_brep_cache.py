"""Content-Addressed On-Disk B-Rep & Tessellation Cache with Zlib & LRU Eviction.

Pure-Python + NumPy persistent disk cache providing:
- Deterministic SHA-256 content addressing for B-Rep payloads and indexed
  triangle meshes (vertices, indices, normals).
- Zlib payload compression with SHA-256 integrity verification on load.
- Crash-safe atomic writes via temporary file + ``os.replace``.
- Persistent JSON manifest with monotonic LRU eviction under a configurable
  on-disk byte cap.

Zero OCC, PyQt6, or OpenGL imports at module load.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
from typing import Any, Dict, List, Mapping, Optional, Tuple
import zlib
import numpy as np


@dataclass(frozen=True)
class PersistentCacheStats:
    entry_count: int
    total_disk_bytes: int
    max_bytes: int
    hits: int
    misses: int
    evictions: int


@dataclass(frozen=True)
class CachedMeshPayload:
    key: str
    vertices: np.ndarray  # (V, 3) float32
    indices: np.ndarray   # (T, 3) uint32
    normals: np.ndarray   # (V, 3) float32
    metadata: Dict[str, Any]


def compute_cache_key(namespace: str, descriptor: Mapping[str, Any]) -> str:
    """Compute canonical SHA-256 cache key from namespace + JSON-serializable descriptor."""
    raw = json.dumps({"ns": namespace, "desc": descriptor}, sort_keys=True, separators=(",", ":"), ensure_ascii=True, default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _atomic_write_bytes(target: Path, data: bytes) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=".tmp_", suffix=".kfcache")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


class PersistentBRepDiskCache:
    """Content-addressed zlib-compressed on-disk cache with atomic writes & LRU cap."""

    def __init__(self, cache_dir: str | Path, *, max_bytes: int = 256 * 1024 * 1024, compression_level: int = 6) -> None:
        if max_bytes < 1:
            raise ValueError("max_bytes must be positive")
        if not (0 <= compression_level <= 9):
            raise ValueError("compression_level must be in [0, 9]")
        self._root = Path(cache_dir)
        self._blobs = self._root / "blobs"
        self._manifest_path = self._root / "manifest.json"
        self._max_bytes = int(max_bytes)
        self._level = int(compression_level)
        self._root.mkdir(parents=True, exist_ok=True)
        self._blobs.mkdir(parents=True, exist_ok=True)

        self._entries: Dict[str, Dict[str, Any]] = {}
        self._clock: int = 0
        self.hits: int = 0
        self.misses: int = 0
        self.evictions: int = 0
        self._load_manifest()

    def _load_manifest(self) -> None:
        if not self._manifest_path.exists():
            return
        try:
            doc = json.loads(self._manifest_path.read_text(encoding="utf-8"))
            self._entries = dict(doc.get("entries", {}))
            self._clock = int(doc.get("clock", 0))
        except Exception:
            self._entries = {}
            self._clock = 0

    def _save_manifest(self) -> None:
        doc = {"version": 1, "clock": self._clock, "entries": self._entries}
        raw = json.dumps(doc, sort_keys=True, separators=(",", ":")).encode("utf-8")
        _atomic_write_bytes(self._manifest_path, raw)

    def _blob_path(self, key: str) -> Path:
        return self._blobs / f"{key}.zlib"

    def _total_disk_bytes(self) -> int:
        return sum(int(e["disk_bytes"]) for e in self._entries.values())

    def _evict_lru(self) -> List[str]:
        evicted: List[str] = []
        total = self._total_disk_bytes()
        if total <= self._max_bytes:
            return evicted

        def _lru_order(item: Tuple[str, Dict[str, Any]]) -> Tuple[int, str]:
            return (int(item[1].get("last_used", 0)), item[0])

        for k, meta in sorted(self._entries.items(), key=_lru_order):
            if total <= self._max_bytes:
                break
            bp = self._blob_path(k)
            if bp.exists():
                bp.unlink()
            total -= int(meta["disk_bytes"])
            del self._entries[k]
            self.evictions += 1
            evicted.append(k)
        return evicted

    def put_bytes(self, key: str, payload: bytes, *, metadata: Optional[Mapping[str, Any]] = None) -> int:
        raw_sha = hashlib.sha256(payload).hexdigest()
        compressed = zlib.compress(payload, level=self._level)
        _atomic_write_bytes(self._blob_path(key), compressed)
        self._clock += 1
        self._entries[key] = {
            "disk_bytes": len(compressed),
            "raw_bytes": len(payload),
            "raw_sha256": raw_sha,
            "last_used": self._clock,
            "metadata": dict(metadata) if metadata else {},
        }
        self._evict_lru()
        self._save_manifest()
        return len(compressed)

    def get_bytes(self, key: str) -> Optional[Tuple[bytes, Dict[str, Any]]]:
        meta = self._entries.get(key)
        if meta is None:
            self.misses += 1
            return None
        bp = self._blob_path(key)
        if not bp.exists():
            del self._entries[key]
            self._save_manifest()
            self.misses += 1
            return None
        try:
            payload = zlib.decompress(bp.read_bytes())
        except Exception:
            bp.unlink(missing_ok=True)
            del self._entries[key]
            self._save_manifest()
            self.misses += 1
            return None
        if hashlib.sha256(payload).hexdigest() != meta["raw_sha256"]:
            bp.unlink(missing_ok=True)
            del self._entries[key]
            self._save_manifest()
            self.misses += 1
            return None

        self._clock += 1
        meta["last_used"] = self._clock
        self._save_manifest()
        self.hits += 1
        return payload, dict(meta.get("metadata", {}))

    def put_mesh(
        self,
        key: str,
        vertices: np.ndarray,
        indices: np.ndarray,
        normals: np.ndarray,
        *,
        metadata: Optional[Mapping[str, Any]] = None,
    ) -> int:
        buf = io.BytesIO()
        np.savez(
            buf,
            vertices=np.asarray(vertices, dtype=np.float32),
            indices=np.asarray(indices, dtype=np.uint32),
            normals=np.asarray(normals, dtype=np.float32),
        )
        return self.put_bytes(key, buf.getvalue(), metadata=metadata)

    def get_mesh(self, key: str) -> Optional[CachedMeshPayload]:
        res = self.get_bytes(key)
        if res is None:
            return None
        raw, meta = res
        with np.load(io.BytesIO(raw)) as data:
            return CachedMeshPayload(
                key=key,
                vertices=np.array(data["vertices"], dtype=np.float32),
                indices=np.array(data["indices"], dtype=np.uint32),
                normals=np.array(data["normals"], dtype=np.float32),
                metadata=meta,
            )

    def stats(self) -> PersistentCacheStats:
        return PersistentCacheStats(
            entry_count=len(self._entries),
            total_disk_bytes=self._total_disk_bytes(),
            max_bytes=self._max_bytes,
            hits=self.hits,
            misses=self.misses,
            evictions=self.evictions,
        )
