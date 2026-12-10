"""Tests for Content-Addressed On-Disk B-Rep & Tessellation Cache."""

from __future__ import annotations

from pathlib import Path
import numpy as np
import pytest

from kenforma.geometry.persistent_brep_cache import (
    PersistentBRepDiskCache,
    compute_cache_key,
)


def test_disk_cache_mesh_roundtrip_and_persistence(tmp_path: Path) -> None:
    cache_dir = tmp_path / "brep_cache"
    c1 = PersistentBRepDiskCache(cache_dir, max_bytes=1024 * 1024)
    key = compute_cache_key("mesh", {"part": "Flange", "rev": 2})

    verts = np.array([[0, 0, 0], [10, 0, 0], [10, 10, 0]], dtype=np.float32)
    idx = np.array([[0, 1, 2]], dtype=np.uint32)
    norms = np.array([[0, 0, 1], [0, 0, 1], [0, 0, 1]], dtype=np.float32)

    disk_sz = c1.put_mesh(key, verts, idx, norms, metadata={"faces": 1})
    assert disk_sz > 0

    # Re-open fresh instance against the same directory to verify persistence
    c2 = PersistentBRepDiskCache(cache_dir, max_bytes=1024 * 1024)
    loaded = c2.get_mesh(key)
    assert loaded is not None
    assert np.allclose(loaded.vertices, verts)
    assert np.array_equal(loaded.indices, idx)
    assert loaded.metadata == {"faces": 1}
    assert c2.stats().hits == 1


def test_disk_cache_lru_byte_cap_eviction_and_corruption_detection(tmp_path: Path) -> None:
    cache = PersistentBRepDiskCache(tmp_path / "lru", max_bytes=140, compression_level=0)
    k1 = compute_cache_key("brep", {"id": 1})
    k2 = compute_cache_key("brep", {"id": 2})
    k3 = compute_cache_key("brep", {"id": 3})

    cache.put_bytes(k1, b"A" * 50)
    cache.put_bytes(k2, b"B" * 50)
    # Touch k1 so k2 becomes LRU
    assert cache.get_bytes(k1) is not None
    cache.put_bytes(k3, b"C" * 50)

    assert cache.stats().total_disk_bytes <= 140
    assert cache.stats().evictions >= 1
    assert cache.get_bytes(k2) is None
    assert cache.get_bytes(k3) is not None

    # Corrupt k3 blob on disk -> get_bytes returns None and purges corrupted entry
    blob = tmp_path / "lru" / "blobs" / f"{k3}.zlib"
    blob.write_bytes(b"corrupted-not-zlib")
    assert cache.get_bytes(k3) is None


def test_validation_errors(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="max_bytes"):
        PersistentBRepDiskCache(tmp_path, max_bytes=0)
    with pytest.raises(ValueError, match="compression_level"):
        PersistentBRepDiskCache(tmp_path, compression_level=12)
