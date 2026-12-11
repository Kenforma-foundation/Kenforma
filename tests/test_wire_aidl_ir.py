"""Integration tests for Wave 2 AIDL IR wiring and monolith shrink in `kenforma.solver.aidl`."""

from __future__ import annotations

from kenforma.sketch import Sketch
from kenforma.solver.aidl import (
    AidlGraph,
    NormalizedAidlResult,
    aidl_ir_from_json,
    normalize_sketch_aidl_ir,
    sketch_to_aidl_ir,
    sketch_to_aidl_json,
)
from kenforma.units import mm


def _make_rect_sketch(*, duplicate_symmetric: bool = False) -> Sketch:
    sk = Sketch("plate_profile")
    a = sk.point(0.0 * mm, 0.0 * mm)
    b = sk.point(40.0 * mm, 0.0 * mm)
    c = sk.point(40.0 * mm, 25.0 * mm)
    d = sk.point(0.0 * mm, 25.0 * mm)
    l1 = sk.line(a, b)
    l2 = sk.line(b, c)
    l3 = sk.line(c, d)
    l4 = sk.line(d, a)
    sk.constrain(
        sk.coincident(a, sk.origin),
        sk.horizontal(l1),
        sk.horizontal(l3),
        sk.vertical(l2),
        sk.vertical(l4),
        sk.length(l1) == 40.0 * mm,
        sk.length(l2) == 25.0 * mm,
        sk.parallel(l1, l3),
    )
    if duplicate_symmetric:
        # Reversed symmetric binary constraint should be deduplicated by aidl_ir!
        sk.constrain(sk.parallel(l3, l1))
    return sk


def test_sketch_to_aidl_ir_and_normalization_deduplicates_symmetric() -> None:
    sk_clean = _make_rect_sketch(duplicate_symmetric=False)
    sk_dup = _make_rect_sketch(duplicate_symmetric=True)

    ir = sketch_to_aidl_ir(sk_clean, graph_id="plate_profile")
    assert isinstance(ir, AidlGraph)
    assert ir.graph_id == "plate_profile"
    assert len(ir.entities) >= 8
    assert len(ir.constraints) == 8

    norm_clean = normalize_sketch_aidl_ir(sk_clean, graph_id="plate_profile")
    norm_dup = normalize_sketch_aidl_ir(sk_dup, graph_id="plate_profile")
    assert isinstance(norm_clean, NormalizedAidlResult)
    assert norm_clean.duplicates_removed == 0
    assert norm_dup.duplicates_removed == 1
    assert norm_clean.canonical_sha256 == norm_dup.canonical_sha256


def test_sketch_to_aidl_json_roundtrip() -> None:
    sk = _make_rect_sketch()
    raw = sketch_to_aidl_json(sk, graph_id="plate_profile")
    restored = aidl_ir_from_json(raw)
    assert restored.graph_id == "plate_profile"
    assert len(restored.entities) == len(normalize_sketch_aidl_ir(sk, graph_id="plate_profile").graph.entities)
    assert len(restored.constraints) == len(normalize_sketch_aidl_ir(sk, graph_id="plate_profile").graph.constraints)
