"""Tests for per-face B-Rep content-hash & TNP incremental tessellation cache."""

from __future__ import annotations

from typing import List
import numpy as np
import pytest

from kenforma.geometry.incremental_tess_cache import (
    FaceMeshBuffer,
    FaceTessSpec,
    IncrementalTessCache,
    compute_face_content_hash,
)


def _quad_tessellator(calls: List[str]):
    def _tess(spec: FaceTessSpec, chash: str) -> FaceMeshBuffer:
        calls.append(spec.face_id)
        z = float(spec.geometry_signature.get("z", 0.0))
        verts = np.array([[0, 0, z], [1, 0, z], [1, 1, z], [0, 1, z]], dtype=np.float32)
        idx = np.array([[0, 1, 2], [0, 2, 3]], dtype=np.uint32)
        norms = np.tile(np.array([[0, 0, 1]], dtype=np.float32), (4, 1))
        return FaceMeshBuffer(spec.face_id, chash, verts, idx, norms)

    return _tess


def test_incremental_rebuild_reuses_unchanged_faces() -> None:
    cache = IncrementalTessCache(max_entries=128)
    calls: List[str] = []
    tess = _quad_tessellator(calls)

    gen1 = [FaceTessSpec(f"Pad.face_{i}", "plane", {"z": float(i)}) for i in range(10)]
    m1 = cache.rebuild_mesh(gen1, tess)
    assert m1.cache_hits == 0
    assert m1.cache_misses == 10
    assert m1.hit_rate == pytest.approx(0.0)
    assert m1.vertices.shape == (40, 3)
    assert m1.indices.shape == (20, 3)
    assert len(calls) == 10

    # Mutate only 1 face, add 1 face, remove 1 face
    calls.clear()
    gen2 = [FaceTessSpec(f"Pad.face_{i}", "plane", {"z": float(i)}) for i in range(9)]
    gen2[3] = FaceTessSpec("Pad.face_3", "plane", {"z": 3.5})  # modified
    gen2.append(FaceTessSpec("Fillet.face_0", "torus", {"z": 10.0}))  # added

    m2 = cache.rebuild_mesh(gen2, tess)
    assert m2.cache_hits == 8
    assert m2.cache_misses == 2
    assert m2.hit_rate == pytest.approx(0.8)
    assert calls == ["Pad.face_3", "Fillet.face_0"]
    assert m2.diff.modified == ("Pad.face_3",)
    assert m2.diff.added == ("Fillet.face_0",)
    assert m2.diff.removed == ("Pad.face_9",)
    assert len(m2.diff.unchanged) == 8
    # Combined index offsets stay strictly in bounds
    assert int(m2.indices.max()) < m2.vertices.shape[0]


def test_deflection_change_invalidates_face_hash() -> None:
    s1 = FaceTessSpec("Boss.top", "plane", {"z": 5.0}, linear_deflection_mm=0.1)
    s2 = FaceTessSpec("Boss.top", "plane", {"z": 5.0}, linear_deflection_mm=0.05)
    assert compute_face_content_hash(s1) != compute_face_content_hash(s2)


def test_lru_eviction_and_explicit_invalidation() -> None:
    cache = IncrementalTessCache(max_entries=3)
    calls: List[str] = []
    tess = _quad_tessellator(calls)
    specs = [FaceTessSpec(f"F{i}", "plane", {"z": float(i)}) for i in range(5)]
    cache.rebuild_mesh(specs, tess)
    assert cache.size == 3
    assert cache.total_evictions == 2

    removed = cache.invalidate_face("F4")
    assert removed == 1
    assert cache.size == 2


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="max_entries"):
        IncrementalTessCache(max_entries=0)
    with pytest.raises(ValueError, match="Deflection"):
        compute_face_content_hash(FaceTessSpec("F", "plane", {}, linear_deflection_mm=0.0))
