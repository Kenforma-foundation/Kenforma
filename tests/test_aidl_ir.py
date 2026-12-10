"""Tests for typed AIDL IR, constraint-graph normalizer & deterministic serializer."""

from __future__ import annotations

import pytest

from kenforma.solver.aidl_ir import (
    AidlConstraint,
    AidlEntity,
    AidlGraph,
    AidlParameter,
    AidlValidationError,
    deserialize_aidl_json,
    normalize_aidl_graph,
    serialize_aidl_json,
)


def test_aidl_normalize_deduplicates_symmetric_constraints_and_roundtrips() -> None:
    g = AidlGraph(
        graph_id="flange_sketch_v1",
        parameters=(
            AidlParameter("width", 80.0, "mm", min_value=10.0, max_value=500.0),
            AidlParameter("height", 40.0, "mm"),
        ),
        entities=(
            AidlEntity("P1", "point", (80.0, 0.0)),
            AidlEntity("P0", "point", (0.0, 0.0)),
            AidlEntity("L0", "line", refs=("P0", "P1")),
        ),
        constraints=(
            AidlConstraint("C1", "distance", ("P0", "P1"), target_param="width"),
            AidlConstraint("C2_DUP", "distance", ("P1", "P0"), target_param="width"),
            AidlConstraint("C3", "horizontal", ("L0",)),
        ),
    )

    res = normalize_aidl_graph(g)
    assert res.duplicates_removed == 1
    assert len(res.graph.constraints) == 2
    assert len(res.canonical_sha256) == 64

    text = serialize_aidl_json(res.graph)
    reloaded = deserialize_aidl_json(text)
    res2 = normalize_aidl_graph(reloaded)
    assert res2.canonical_sha256 == res.canonical_sha256
    assert res2.duplicates_removed == 0


def test_aidl_validation_catches_dangling_refs_and_bounds() -> None:
    bad_ref = AidlGraph(
        graph_id="bad",
        entities=(AidlEntity("P0", "point", (0.0, 0.0)),),
        constraints=(AidlConstraint("C1", "coincident", ("P0", "MISSING")),),
    )
    with pytest.raises(AidlValidationError, match="missing entity"):
        normalize_aidl_graph(bad_ref)

    bad_bound = AidlGraph(
        graph_id="bad_param",
        parameters=(AidlParameter("r", 2.0, "mm", min_value=5.0),),
    )
    with pytest.raises(AidlValidationError, match="below min_value"):
        normalize_aidl_graph(bad_bound)
