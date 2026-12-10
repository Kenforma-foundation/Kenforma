"""Tests for PLM v11: Spare-Parts Provisioning (Poisson) & 10-Year NPV TCO."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.plm.spares_tco import (
    SparePartSpec,
    TCOSpec,
    analyze_fleet_spares_and_tco,
    optimize_spare_stock,
    poisson_cdf,
)


def test_zero_occ_qt_gl_import_probe() -> None:
    """Module must import cleanly with zero OCC, PyQt6, or OpenGL loaded."""
    code = (
        "import sys; "
        "import kenforma.plm.spares_tco as st; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_poisson_cdf_and_optimal_spare_stock() -> None:
    """Exact Poisson CDF identities and S* monotonicity with fill-rate and fleet size."""
    assert poisson_cdf(0, 0.0) == 1.0
    assert poisson_cdf(0, 2.5) == pytest.approx(math.exp(-2.5), rel=1e-12)
    assert poisson_cdf(1, 2.5) == pytest.approx(math.exp(-2.5) * 3.5, rel=1e-12)

    lru = SparePartSpec(
        part_number="LRU-100",
        name="Servo Drive",
        qty_per_unit=2,
        mtbf_hours=20_000.0,
        lead_time_days=45.0,
        unit_cost_usd=1200.0,
    )
    r95 = optimize_spare_stock(lru, fleet_size=25, annual_duty_hours=4000.0, target_fill_rate=0.95)
    r99 = optimize_spare_stock(lru, fleet_size=25, annual_duty_hours=4000.0, target_fill_rate=0.99)

    exp_annual = (25 * 2 * 4000.0) / 20_000.0
    exp_lam = exp_annual * (45.0 / 365.0)
    assert r95.expected_annual_failures == pytest.approx(exp_annual, rel=1e-12)
    assert r95.lead_time_demand_lambda == pytest.approx(exp_lam, rel=1e-12)
    assert r95.achieved_fill_rate >= 0.95
    assert r99.achieved_fill_rate >= 0.99
    assert r99.optimal_stock >= r95.optimal_stock
    if r95.optimal_stock > 0:
        assert poisson_cdf(r95.optimal_stock - 1, exp_lam) < 0.95


def test_10yr_npv_tco_discounting_and_dossier() -> None:
    """10-year NPV TCO matches undiscounted at r=0, drops with r>0, and emits Markdown."""
    spares = [
        SparePartSpec(part_number="SP-01", name="Bearing Kit", qty_per_unit=2, mtbf_hours=15_000.0, lead_time_days=30.0, unit_cost_usd=350.0),
        SparePartSpec(part_number="SP-02", name="Optical Sensor", qty_per_unit=1, mtbf_hours=40_000.0, lead_time_days=60.0, unit_cost_usd=900.0),
    ]
    r0 = analyze_fleet_spares_and_tco(TCOSpec(system_name="CNC Cell", discount_rate=0.0), spares)
    r8 = analyze_fleet_spares_and_tco(TCOSpec(system_name="CNC Cell", discount_rate=0.08), spares)

    assert r0.npv_tco_usd == pytest.approx(r0.undiscounted_tco_usd, rel=1e-12)
    assert r8.npv_tco_usd < r8.undiscounted_tco_usd
    assert len(r8.cash_flows) == 11
    assert r8.equivalent_annual_cost_usd > 0.0
    assert r8.cost_per_operating_hour_usd > 0.0

    payload = json.loads(json.dumps(r8.to_dict()))
    assert len(payload["spares"]) == 2
    assert len(payload["cash_flows"]) == 11
    md = r8.to_markdown()
    assert "10-Year NPV TCO Dossier" in md and "SP-01" in md and "SP-02" in md


def test_validation_refusals() -> None:
    """Invalid parameters raise clear ValueError diagnostics."""
    with pytest.raises(ValueError, match="k must be"):
        poisson_cdf(-1, 1.0)
    with pytest.raises(ValueError, match="target_fill_rate"):
        optimize_spare_stock(SparePartSpec(part_number="X", name="X"), fleet_size=5, annual_duty_hours=1000.0, target_fill_rate=1.0)
    with pytest.raises(ValueError, match="mtbf_hours"):
        optimize_spare_stock(SparePartSpec(part_number="X", name="X", mtbf_hours=0.0), fleet_size=5, annual_duty_hours=1000.0)
    with pytest.raises(ValueError, match="spares must be non-empty"):
        analyze_fleet_spares_and_tco(TCOSpec(system_name="Sys"), [])
    with pytest.raises(ValueError, match="horizon_years"):
        analyze_fleet_spares_and_tco(TCOSpec(system_name="Sys", horizon_years=0), [SparePartSpec(part_number="X", name="X")])
