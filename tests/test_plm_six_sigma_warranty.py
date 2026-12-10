"""Tests for PLM v12: Six-Sigma RTY, Cost of Quality (COQ) & Warranty Model."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.plm.six_sigma_warranty import (
    ProcessStepSpec,
    SixSigmaWarrantySpec,
    analyze_six_sigma_warranty,
    dpmo_to_sigma_level,
    evaluate_inspection_gate_roi,
)


def test_zero_occ_qt_gl_import_probe() -> None:
    """Module must import cleanly with zero OCC, PyQt6, or OpenGL loaded."""
    code = (
        "import sys; "
        "import kenforma.plm.six_sigma_warranty as ssw; "
        "bad = [m for m in sys.modules if m.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
        "assert not bad, f'Forbidden imports loaded: {bad}'"
    )
    proc = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr or proc.stdout


def test_dpmo_to_sigma_standard_benchmarks() -> None:
    """Standard 1.5-sigma-shifted DPMO benchmarks (3.4 -> 6.0, 66807 -> 3.0)."""
    assert dpmo_to_sigma_level(3.4) == pytest.approx(6.0, abs=0.02)
    assert dpmo_to_sigma_level(66_807.0) == pytest.approx(3.0, abs=0.02)
    assert dpmo_to_sigma_level(0.0) == 6.0
    assert dpmo_to_sigma_level(1_000_000.0) == 0.0


def test_rty_coq_weibull_warranty_and_gate_roi() -> None:
    """RTY product, PAF COQ sum, Weibull warranty reserve, gate ROI & Markdown dossier."""
    steps = [
        ProcessStepSpec(name="CNC", first_pass_yield=0.98, opportunities_per_unit=5, escape_rate=0.08),
        ProcessStepSpec(name="Anodize", first_pass_yield=0.99, opportunities_per_unit=2, escape_rate=0.05),
        ProcessStepSpec(name="FinalAsm", first_pass_yield=0.97, opportunities_per_unit=3, escape_rate=0.10),
    ]
    spec = SixSigmaWarrantySpec(
        product_name="ServoActuator",
        annual_volume=10_000,
        unit_selling_price_usd=450.0,
        warranty_hours=8760.0,
        weibull_beta=1.4,
        weibull_eta_hours=120_000.0,
        warranty_claim_cost_usd=600.0,
        gate_cost_per_unit_usd=1.50,
        gate_detection_efficiency=0.90,
        gate_internal_fix_cost_usd=35.0,
    )
    rep = analyze_six_sigma_warranty(spec, steps)

    assert rep.rolled_throughput_yield == pytest.approx(0.98 * 0.99 * 0.97, rel=1e-12)
    assert rep.total_opportunities_per_unit == 10
    exp_weibull = 1.0 - math.exp(-((8760.0 / 120_000.0) ** 1.4))
    assert rep.weibull_warranty_failure_prob == pytest.approx(exp_weibull, rel=1e-12)
    assert rep.total_coq_per_unit_usd == pytest.approx(
        rep.prevention_cost_per_unit_usd
        + rep.appraisal_cost_per_unit_usd
        + rep.internal_failure_cost_per_unit_usd
        + rep.warranty_reserve_per_unit_usd,
        rel=1e-12,
    )
    assert rep.annual_coq_usd == pytest.approx(rep.total_coq_per_unit_usd * 10_000, rel=1e-12)
    assert rep.inspection_gate_roi.is_justified is True
    assert rep.inspection_gate_roi.roi_pct > 0.0

    # Longer warranty period increases warranty reserve
    long_w = analyze_six_sigma_warranty(
        SixSigmaWarrantySpec(product_name="ServoActuator", warranty_hours=26_280.0), steps
    )
    assert long_w.warranty_reserve_per_unit_usd > rep.warranty_reserve_per_unit_usd

    payload = json.loads(json.dumps(rep.to_dict()))
    assert len(payload["steps"]) == 3
    md = rep.to_markdown()
    assert "Six-Sigma RTY, COQ & Warranty Dossier" in md and "ServoActuator" in md


def test_validation_refusals() -> None:
    """Invalid parameters raise clear ValueError diagnostics."""
    with pytest.raises(ValueError, match="dpmo"):
        dpmo_to_sigma_level(-1.0)
    with pytest.raises(ValueError, match="steps must be non-empty"):
        analyze_six_sigma_warranty(SixSigmaWarrantySpec(product_name="X"), [])
    with pytest.raises(ValueError, match="first_pass_yield"):
        analyze_six_sigma_warranty(
            SixSigmaWarrantySpec(product_name="X"),
            [ProcessStepSpec(name="S1", first_pass_yield=0.0)],
        )
    with pytest.raises(ValueError, match="detection_efficiency"):
        evaluate_inspection_gate_roi(0.01, 200.0, 20.0, 2.0, 0.0, 1000)
