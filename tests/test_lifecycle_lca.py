"""Tests for ISO 14040 lifecycle embodied carbon LCA, disassembly & CBAM sensitivity."""

from __future__ import annotations

import pytest

from kenforma.plm.lifecycle_lca import (
    BomLcaItem,
    evaluate_bom_item,
    evaluate_cbam_sensitivity,
    evaluate_lifecycle_lca,
)


def test_recycled_content_reduces_embodied_carbon() -> None:
    virgin = evaluate_bom_item(
        BomLcaItem("P1", "Housing", "aluminum_6061", mass_kg=10.0, recycled_content_frac=0.0),
        include_module_d=False,
    )
    recycled = evaluate_bom_item(
        BomLcaItem("P1", "Housing", "aluminum_6061", mass_kg=10.0, recycled_content_frac=0.8),
        include_module_d=False,
    )
    assert virgin.raw_material_kgco2e == pytest.approx(115.0)
    assert recycled.raw_material_kgco2e == pytest.approx(10.0 * (0.2 * 11.5 + 0.8 * 1.4))
    assert recycled.recycled_credit_kgco2e == pytest.approx(virgin.raw_material_kgco2e - recycled.raw_material_kgco2e)
    assert recycled.cradle_to_gate_kgco2e < virgin.cradle_to_gate_kgco2e


def test_module_d_credit_and_separability() -> None:
    sep = evaluate_bom_item(
        BomLcaItem("S1", "Bracket", "steel_carbon", mass_kg=5.0, recycled_content_frac=0.2, separable=True),
        include_module_d=True,
    )
    bonded = evaluate_bom_item(
        BomLcaItem("S2", "BondedBracket", "steel_carbon", mass_kg=5.0, recycled_content_frac=0.2, separable=False),
        include_module_d=True,
    )
    assert sep.module_d_credit_kgco2e < 0.0
    assert sep.recoverable_mass_kg == pytest.approx(5.0 * 0.88)
    assert bonded.module_d_credit_kgco2e == pytest.approx(0.0)
    assert bonded.recoverable_mass_kg == pytest.approx(0.0)
    assert sep.net_lifecycle_kgco2e < bonded.net_lifecycle_kgco2e


def test_full_lca_report_disassembly_and_cbam() -> None:
    items = [
        BomLcaItem(
            "A1",
            "Chassis",
            "aluminum_6061",
            mass_kg=20.0,
            recycled_content_frac=0.5,
            process_energy_kwh=25.0,
            transport_km=800.0,
            transport_mode="truck",
            fastener_count=8,
            disassembly_time_min=4.0,
        ),
        BomLcaItem(
            "A2",
            "Shaft",
            "steel_carbon",
            mass_kg=10.0,
            recycled_content_frac=0.3,
            process_energy_kwh=10.0,
            transport_km=1200.0,
            transport_mode="rail",
            fastener_count=4,
            disassembly_time_min=2.0,
        ),
        BomLcaItem(
            "A3",
            "Cover",
            "abs_plastic",
            mass_kg=2.0,
            recycled_content_frac=0.0,
            process_energy_kwh=4.0,
            transport_km=500.0,
            transport_mode="sea",
            fastener_count=4,
            disassembly_time_min=1.5,
        ),
    ]
    report = evaluate_lifecycle_lca(
        "Actuator Assembly",
        items,
        cbam_prices_eur_per_t=(50.0, 100.0, 150.0),
        domestic_carbon_price_eur_per_t=20.0,
        free_allocation_frac=0.1,
    )
    assert report.total_mass_kg == pytest.approx(32.0)
    assert report.recycled_savings_pct > 30.0
    assert report.disassembly.recyclability_rate > 0.80
    assert report.disassembly.grade in ("A", "B")
    assert len(report.cbam_sensitivity) == 3
    # Liability increases monotonically with CBAM carbon price
    liabs = [row.cbam_liability_eur for row in report.cbam_sensitivity]
    assert liabs[0] < liabs[1] < liabs[2]
    # ABS is not CBAM-covered, only aluminum + steel are
    covered_expected = (report.items[0].cradle_to_gate_kgco2e + report.items[1].cradle_to_gate_kgco2e) / 1000.0
    assert report.cbam_sensitivity[0].covered_emissions_tco2e == pytest.approx(covered_expected)
    assert report.cbam_sensitivity[0].cbam_liability_eur == pytest.approx(covered_expected * 0.9 * (50.0 - 20.0))
    assert "Actuator Assembly" in report.to_markdown()
    assert report.to_dict()["cbam_scenarios"] == 3


def test_validation_errors() -> None:
    with pytest.raises(ValueError, match="mass_kg"):
        evaluate_bom_item(BomLcaItem("X", "Bad", "steel_carbon", mass_kg=0.0))
    with pytest.raises(KeyError, match="Unknown material_key"):
        evaluate_bom_item(BomLcaItem("X", "Bad", "unobtainium", mass_kg=1.0))
    with pytest.raises(ValueError, match="free_allocation_frac"):
        evaluate_cbam_sensitivity(100.0, 10.0, free_allocation_frac=1.5)
