"""Tests for Canonical Engineering Engine Registry & Deduplication Facade."""

from __future__ import annotations

import pytest

from kenforma.analysis.canonical_registry import (
    CANONICAL_REGISTRY,
    list_canonical_engines,
    load_engine_callable,
    resolve_engine,
)


def test_registry_audits_all_canonical_engines_cleanly() -> None:
    audit = CANONICAL_REGISTRY.audit_registry()
    assert audit["ok"] is True
    assert audit["failures"] == []
    assert audit["total_engines"] >= 28
    assert audit["resolved"] == audit["total_engines"]
    assert "physics" in audit["disciplines"]
    assert "export" in audit["disciplines"]
    assert "plm" in audit["disciplines"]


def test_alias_and_legacy_module_deduplication_resolution() -> None:
    # Aliases resolve to canonical entries
    assert resolve_engine("lca").canonical_name == "lifecycle_lca"
    assert resolve_engine("fmea").canonical_name == "fmea_fta"
    assert resolve_engine("swarf").canonical_name == "five_axis_swarf"
    assert resolve_engine("busbar").canonical_name == "hv_busbar"
    assert resolve_engine("fair").canonical_name == "as9102_fair_export"
    assert resolve_engine("pdr_cdr_prr").canonical_name == "design_review_pack"

    # Legacy module paths redirect cleanly to canonical replacements
    assert resolve_engine("kenforma.plm.embodied_carbon_lca").canonical_name == "lifecycle_lca"
    assert resolve_engine("kenforma.plm.fmea_fault_tree").canonical_name == "fmea_fta"
    assert resolve_engine("kenforma.routing.cleanroom_hvac_fan").canonical_name == "cleanroom_hvac"


def test_load_callable_search_and_catalog_serialization() -> None:
    fn = load_engine_callable("rotordynamics")
    assert callable(fn)
    assert fn.__name__ == "analyze_rotordynamics_campbell"

    physics_engines = list_canonical_engines("physics")
    assert len(physics_engines) >= 4
    assert any(e.canonical_name == "acoustics_muffler" for e in physics_engines)

    hits = CANONICAL_REGISTRY.search("cbam")
    assert len(hits) == 1
    assert hits[0].canonical_name == "lifecycle_lca"

    catalog = CANONICAL_REGISTRY.to_catalog_dict()
    assert catalog["schema"] == "kenforma.canonical_engine_registry.v1"
    assert catalog["total_engines"] == len(catalog["engines"])


def test_unknown_engine_raises_key_error() -> None:
    with pytest.raises(KeyError, match="Unknown canonical engine"):
        resolve_engine("nonexistent_engine_xyz")
