"""Tests for Routing Library Manager & Component Wizard."""

from __future__ import annotations

import pytest

from kenforma.routing.library_wizard import (
    RoutingCatalogItem,
    RoutingLibraryWizard,
    create_default_routing_library,
    lookup_nps_dimensions,
    validate_catalog_item,
)


def test_default_library_query_and_json_roundtrip(tmp_path) -> None:
    wiz = create_default_routing_library()
    all_items = wiz.query()
    assert len(all_items) == 17
    elbows = wiz.query(kind="elbow_90", nps_in=2.0)
    assert len(elbows) == 1
    assert elbows[0].dn_mm == 50
    assert elbows[0].od_mm == pytest.approx(60.3)

    json_path = tmp_path / "routing_catalog.json"
    wiz.save_json(json_path)
    reloaded = RoutingLibraryWizard.load_json(json_path)
    assert len(reloaded.query()) == len(all_items)
    assert reloaded.query(kind="connector")[0].pin_count >= 6


def test_nps_lookup_and_validation_catches_bad_items() -> None:
    dn, od, wall = lookup_nps_dimensions(4.0, "SCH80")
    assert dn == 100
    assert od == pytest.approx(114.3)
    assert wall == pytest.approx(8.56)

    bad = RoutingCatalogItem(
        part_number="BAD-TEE",
        kind="tee",
        standard="ASME B16.9",
        nps_in=2.0,
        dn_mm=50,
        schedule="SCH40",
        od_mm=60.3,
        wall_mm=3.91,
        id_mm=40.0,  # inconsistent with od - 2*wall
        bend_radius_mm=0.0,
        pressure_class_psi=300,
        material="ss_316l",
        port_count=2,  # tee must have 3 ports
        unit_weight_kg=1.2,
    )
    rep = validate_catalog_item(bad)
    assert rep.valid is False
    assert len(rep.errors) >= 2

    with pytest.raises(ValueError):
        lookup_nps_dimensions(99.0)
    with pytest.raises(ValueError):
        RoutingLibraryWizard().register(bad)
