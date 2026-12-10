"""Tests for Thread-Safe Ref-Counted B-Rep & Mesh Buffer Pool."""

from __future__ import annotations

from typing import List
import pytest

from kenforma.geometry.shape_object_pool import ShapeObjectPool


def test_pool_protects_live_handles_and_evicts_idle_on_watermark() -> None:
    evicted: List[str] = []

    def _on_evict(val: str) -> None:
        evicted.append(val)

    pool = ShapeObjectPool(high_watermark_bytes=100, low_watermark_bytes=60)

    # Acquire h1 (40B) and keep it live; acquire & release h2 (40B) -> becomes idle
    h1 = pool.acquire("solid_1", lambda_free_factory := _const("S1"), 40, on_evict=_on_evict)
    with pool.acquire("solid_2", _const("S2"), 40, on_evict=_on_evict) as h2:
        assert h2.value == "S2"

    # Acquiring h3 (40B) pushes total to 120 > 100 -> evicts idle solid_2, keeps live solid_1!
    h3 = pool.acquire("solid_3", _const("S3"), 40, on_evict=_on_evict)
    assert evicted == ["S2"]
    assert pool.active_keys() == ("solid_1", "solid_3")

    # Cache hit on live solid_1 increments refcount
    with pool.acquire("solid_1", _const("UNUSED"), 40) as h1_dup:
        assert h1_dup.value == "S1"
    assert pool.stats().hits == 1

    h1.release()
    h3.release()
    assert pool.stats().live_handles == 0
    assert pool.active_keys() == ()
    assert lambda_free_factory() == "S1"


def _const(value: str):
    def _make() -> str:
        return value

    return _make


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="high_watermark_bytes"):
        ShapeObjectPool(high_watermark_bytes=0)
    with pytest.raises(ValueError, match="low_watermark_bytes"):
        ShapeObjectPool(high_watermark_bytes=100, low_watermark_bytes=120)
