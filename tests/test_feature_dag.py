"""Tests for Feature Dependency DAG, rollback/suppression & dirty-subtree invalidation."""

from __future__ import annotations

import json

import pytest

from kenforma.part.feature_dag import FeatureDAG


def _build_sample_dag() -> FeatureDAG:
    dag = FeatureDAG()
    dag.add_feature("Sketch1", "sketch", params={"w": 40.0})
    dag.add_feature("Pad1", "extrude", parents=("Sketch1",), params={"depth": 10.0})
    dag.add_feature("Hole1", "hole", parents=("Pad1",), params={"dia": 6.0})
    dag.add_feature("Fillet1", "fillet", parents=("Pad1",), params={"r": 2.0})
    dag.add_feature("Chamfer1", "chamfer", parents=("Hole1",), params={"d": 0.5})
    for f in ("Sketch1", "Pad1", "Hole1", "Fillet1", "Chamfer1"):
        dag.mark_clean(f)
    return dag


def test_dirty_subtree_invalidation_and_rebuild_plan() -> None:
    dag = _build_sample_dag()
    assert dag.topological_rebuild_plan(dirty_only=True) == []

    # Updating Hole1 dirties only Hole1 and Chamfer1 (not Sketch1, Pad1, Fillet1)
    dirty = dag.update_params("Hole1", {"dia": 8.0})
    assert dirty == ["Hole1", "Chamfer1"]
    assert dag.topological_rebuild_plan(dirty_only=True) == ["Hole1", "Chamfer1"]
    assert dag.ancestors_of("Chamfer1") == ["Sketch1", "Pad1", "Hole1"]
    assert '"dirty_active_features": 2' in json.dumps(dag.to_dict())


def test_suppression_cascade_and_rollback_bar() -> None:
    dag = _build_sample_dag()
    sup = dag.suppress("Hole1", cascade_children=True)
    assert sup == ["Hole1", "Chamfer1"]
    assert dag.get("Hole1").is_active is False
    assert dag.get("Chamfer1").is_active is False

    unsup = dag.unsuppress("Chamfer1", unsuppress_parents=True)
    assert "Hole1" in unsup and "Chamfer1" in unsup
    assert dag.get("Hole1").is_active is True

    active_after_rb = dag.rollback_to("Pad1")
    assert active_after_rb == ["Sketch1", "Pad1"]
    assert dag.get("Hole1").rolled_back is True
    assert dag.get("Fillet1").rolled_back is True

    dag.rollback_to(None)
    assert dag.get("Chamfer1").is_active is True


def test_dag_validation_rejects_duplicates_and_unknown_parents() -> None:
    dag = _build_sample_dag()
    with pytest.raises(ValueError):
        dag.add_feature("Pad1", "extrude")
    with pytest.raises(KeyError):
        dag.add_feature("Rib1", "rib", parents=("NonExistent",))
