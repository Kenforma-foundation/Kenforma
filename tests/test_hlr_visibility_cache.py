"""Tests for View-Direction & B-Rep Content-Hash HLR Visibility Cache."""

from __future__ import annotations

from typing import List, Tuple
import pytest

from kenforma.drawing.hlr_visibility_cache import (
    BodyHlrSpec,
    HlrVisibilityCache,
    canonical_view_key,
    hash_body_descriptor,
)


def test_incremental_dirty_body_reprojection_reuses_unchanged_bodies() -> None:
    cache = HlrVisibilityCache(max_entries=128)
    calls: List[str] = []

    def _proj(spec: BodyHlrSpec, _dir: Tuple[float, float, float]):
        calls.append(spec.body_id)
        return ((0.0, 0.0, 1.0, 1.0), (1.0, 1.0, 2.0, 0.0))

    bodies1 = [
        BodyHlrSpec(f"Body_{i}", hash_body_descriptor(f"Body_{i}", {"depth": 10.0 + i}))
        for i in range(10)
    ]
    r1 = cache.project_assembly_view(bodies1, (0.0, 0.0, 1.0), _proj)
    assert r1.hit_rate == pytest.approx(0.0)
    assert len(calls) == 10
    assert r1.total_edges == 20

    # Modify only Body_4 -> 9/10 hit rate, only Body_4 re-projected!
    calls.clear()
    bodies2 = list(bodies1)
    bodies2[4] = BodyHlrSpec("Body_4", hash_body_descriptor("Body_4", {"depth": 25.0}))
    r2 = cache.project_assembly_view(bodies2, (0.0, 0.0, 2.0), _proj)  # scaled direction normalizes to same view_key
    assert r2.view_key == r1.view_key
    assert r2.hit_rate == pytest.approx(0.9)
    assert calls == ["Body_4"]
    assert r2.miss_body_ids == ("Body_4",)


def test_view_key_invariance_and_invalidation() -> None:
    k1 = canonical_view_key((1.0, 1.0, 1.0))
    k2 = canonical_view_key((5.0, 5.0, 5.0))
    k3 = canonical_view_key((1.0, 0.0, 0.0))
    assert k1 == k2
    assert k1 != k3

    cache = HlrVisibilityCache(max_entries=4)
    with pytest.raises(ValueError, match="non-zero"):
        canonical_view_key((0.0, 0.0, 0.0))
    assert cache.invalidate_body("missing") == 0
