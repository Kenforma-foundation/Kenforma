"""Tests for PLM v6 supplier RFQ / AVL quote comparison & should-cost sensitivity."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.plm.supplier_rfq import (
    PriceBreakTier,
    RFQComparisonReport,
    SupplierQuote,
    analyze_should_cost_sensitivity,
    evaluate_rfq_quotes,
)


def test_zero_occ_qt_opengl_import_probe():
    code = (
        'import sys\n'
        'from kenforma.plm.supplier_rfq import SupplierQuote, evaluate_rfq_quotes, analyze_should_cost_sensitivity\n'
        'assert callable(evaluate_rfq_quotes)\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout


def test_multi_vendor_rfq_tiers_nre_amortization_and_scorecard():
    q_proto = SupplierQuote(
        vendor_id='V-PROTO',
        vendor_name='FastCNC Shop',
        part_number='HSG-500',
        tiers=(PriceBreakTier(1, 55.0), PriceBreakTier(50, 42.0), PriceBreakTier(500, 36.0)),
        nre_tooling_usd=200.0,
        lead_time_days=7.0,
        freight_pct=2.0,
        quality_ppm=100.0,
        avl_status='preferred',
    )
    q_prod = SupplierQuote(
        vendor_id='V-PROD',
        vendor_name='HighVol Cast',
        part_number='HSG-500',
        tiers=(PriceBreakTier(10, 48.0), PriceBreakTier(100, 22.0), PriceBreakTier(500, 14.0)),
        nre_tooling_usd=4000.0,
        lead_time_days=28.0,
        freight_pct=5.0,
        quality_ppm=250.0,
        avl_status='approved',
    )
    q_unapp = SupplierQuote(
        vendor_id='V-NEW',
        vendor_name='Unvetted Inc',
        part_number='HSG-500',
        tiers=(PriceBreakTier(1, 18.0),),
        nre_tooling_usd=0.0,
        lead_time_days=35.0,
        quality_ppm=1200.0,
        avl_status='unapproved',
    )

    # At prototype qty 10: FastCNC wins due to low NRE & fast lead time
    rep_proto = evaluate_rfq_quotes([q_proto, q_prod, q_unapp], order_qty=10, should_cost_usd=50.0)
    assert isinstance(rep_proto, RFQComparisonReport)
    assert rep_proto.winner_vendor_id == 'V-PROTO'

    # At production qty 1000 with AVL filter: HighVol Cast wins on landed unit cost
    rep_prod = evaluate_rfq_quotes(
        [q_proto, q_prod, q_unapp],
        order_qty=1000,
        target_lead_time_days=21.0,
        late_penalty_usd_per_day_per_unit=0.10,
        should_cost_usd=20.0,
        require_avl_approved=True,
    )
    assert len(rep_prod.ranked_quotes) == 2
    assert rep_prod.winner_vendor_id == 'V-PROD'
    winner = rep_prod.ranked_quotes[0]
    # 14.0 + 4000/1000 (4.0) + 14*0.05 (0.7) + 7*0.10 (0.7) = 19.40
    assert winner.landed_unit_cost_usd == pytest.approx(19.40)
    assert winner.should_cost_variance_pct == pytest.approx(-3.0)

    md = rep_prod.to_markdown()
    assert 'HSG-500' in md and 'HighVol Cast' in md
    assert json.loads(json.dumps(rep_prod.to_dict()))['winner_vendor_id'] == 'V-PROD'


def test_should_cost_sensitivity_and_validation_refusals():
    sens = analyze_should_cost_sensitivity(base_material_usd=20.0, base_labor_usd=15.0, base_overhead_usd=5.0)
    assert sens.base_should_cost_usd == pytest.approx(40.0)
    assert sens.material_share_pct == pytest.approx(50.0)
    assert len(sens.scenarios) == 16
    assert sens.min_unit_cost_usd < 40.0 < sens.max_unit_cost_usd
    assert sens.to_dict()['base_should_cost_usd'] == pytest.approx(40.0)

    q = SupplierQuote('V1', 'Shop', 'P-1', (PriceBreakTier(10, 25.0),))
    with pytest.raises(ValueError, match='MOQ'):
        evaluate_rfq_quotes([q], order_qty=5)
    with pytest.raises(ValueError, match='avl_status'):
        SupplierQuote('V2', 'Shop', 'P-1', (PriceBreakTier(1, 10.0),), avl_status='blacklisted')
    with pytest.raises(ValueError, match='No eligible'):
        evaluate_rfq_quotes([], order_qty=10)
