"""Tests for live OCC B-Rep Supplier RFQ package & buy-to-fly cost engine."""
from __future__ import annotations

import pytest

from kenforma.plm.coupled_rfq_package_brep import (
    AL_6061_BILLET,
    TI_64_BILLET,
    build_rfq_package_from_metrics,
    generate_brep_supplier_rfq,
)


def test_zero_occ_rfq_buy_to_fly_and_cost_breaks() -> None:
    rfq = build_rfq_package_from_metrics(
        part_number="KF-PUMP-011",
        volume_mm3=45000.0,
        surface_area_mm2=18000.0,
        bbox_dims_mm=(100.0, 80.0, 40.0),
        material=TI_64_BILLET,
    )
    assert rfq.buy_to_fly_ratio > 6.0
    assert "5-Axis" in rfq.recommended_process
    assert len(rfq.package_sha256) == 64
    assert rfq.cost_breaks[0].unit_total_usd > rfq.cost_breaks[-1].unit_total_usd
    assert "KF-PUMP-011" in rfq.markdown_summary


@pytest.mark.occ
def test_live_occ_pocketed_housing_rfq() -> None:
    from OCC.Core.BRepAlgoAPI import BRepAlgoAPI_Cut
    from OCC.Core.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCC.Core.gp import gp_Pnt

    block = BRepPrimAPI_MakeBox(90.0, 70.0, 35.0).Shape()
    pocket = BRepPrimAPI_MakeBox(gp_Pnt(10.0, 10.0, 8.0), gp_Pnt(80.0, 60.0, 40.0)).Shape()
    housing = BRepAlgoAPI_Cut(block, pocket).Shape()

    rfq = generate_brep_supplier_rfq(housing, "KF-HSG-137", material=AL_6061_BILLET)
    assert rfq.finished_mass_kg > 0.2
    assert rfq.billet_mass_kg > rfq.finished_mass_kg
    assert rfq.buy_to_fly_ratio > 1.5
    assert len(rfq.cost_breaks) == 4
