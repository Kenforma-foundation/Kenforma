"""Tests for Tolerance v6: Monte-Carlo & RSS Statistical Optimizer + Cp/Cpk."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.tolerance.statistical_cpk import (
    ToleranceContributor,
    analyze_statistical_stackup,
    optimize_tolerance_allocation,
)
from kenforma.units import degree, inch, mm


def test_import_has_zero_occ_pyqt_opengl_footprint() -> None:
    """Importing statistical_cpk in a fresh interpreter pulls zero OCC/Qt/GL."""
    code = (
        'import sys\n'
        'import kenforma.tolerance.statistical_cpk\n'
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_statistical_stackup_rss_bender_cpk_and_deterministic_mc() -> None:
    """Verify exact RSS/Bender/Cp/Cpk, Pareto ranking, and deterministic Monte-Carlo."""
    chain = [
        ToleranceContributor('housing', 50.0 * mm, 0.12 * mm, sensitivity=1.0, distribution='normal'),
        ToleranceContributor('shaft', 49.0 * mm, 0.06 * mm, sensitivity=-1.0, distribution='normal'),
        ToleranceContributor('shim', 0.2 * mm, 0.03 * mm, sensitivity=-1.0, distribution='uniform'),
    ]
    r1 = analyze_statistical_stackup(chain, lsl=0.55 * mm, usl=1.05 * mm, n_samples=25000, seed=123)
    r2 = analyze_statistical_stackup(chain, lsl=0.55 * mm, usl=1.05 * mm, n_samples=25000, seed=123)

    # Exact determinism with identical seed
    assert r1.mc_mean_mm == r2.mc_mean_mm
    assert r1.mc_sigma_mm == r2.mc_sigma_mm
    assert r1.mc_dpmo == r2.mc_dpmo

    # Analytical checks
    assert r1.nominal_mean_mm == pytest.approx(0.8, rel=1e-9)
    assert r1.worst_case_half_mm == pytest.approx(0.21, rel=1e-9)
    expected_rss_sig = math.sqrt((0.12 / 3.0) ** 2 + (0.06 / 3.0) ** 2 + (0.03 / math.sqrt(3.0)) ** 2)
    assert r1.rss_sigma_mm == pytest.approx(expected_rss_sig, rel=1e-9)
    assert r1.cp == pytest.approx(0.5 / (6.0 * expected_rss_sig), rel=1e-9)
    assert r1.cpk == pytest.approx(r1.cp, rel=1e-9)
    assert r1.bender_half_mm == pytest.approx(1.5 * math.sqrt(0.12**2 + 0.06**2 + 0.03**2), rel=1e-9)

    # Monte-Carlo agrees closely with analytical moments
    assert r1.mc_mean_mm == pytest.approx(0.8, abs=0.005)
    assert r1.mc_sigma_mm == pytest.approx(expected_rss_sig, rel=0.03)
    assert r1.pp == pytest.approx(r1.cp, rel=0.04)
    assert r1.mc_yield_pct > 99.9

    # Pareto sorted descending and sums to 100%
    assert r1.variance_pareto[0][0] == 'housing'
    assert sum(pct for _, pct in r1.variance_pareto) == pytest.approx(100.0, rel=1e-9)

    payload = json.loads(json.dumps(r1.to_dict()))
    assert payload['mc_samples'] == 25000
    assert payload['variance_pareto'][0][0] == 'housing'


def test_mean_shift_and_triangular_distribution_cpk_degradation() -> None:
    """Mean shift lowers Cpk below Cp while keeping Cp unchanged."""
    c_shifted = [
        ToleranceContributor('a', 10.0 * mm, 0.10 * mm, distribution='normal', mean_shift_sigma=1.5),
        ToleranceContributor('b', 5.0 * mm, 0.08 * mm, distribution='triangular'),
    ]
    res = analyze_statistical_stackup(c_shifted, lsl=14.80 * mm, usl=15.20 * mm, n_samples=15000, seed=7)
    assert res.cpk < res.cp
    assert res.ppk < res.pp
    assert res.mc_mean_mm > res.nominal_mean_mm


def test_inch_mm_pint_parity() -> None:
    """Equivalent inch and mm tolerance chains yield identical Cp/Cpk and Pareto."""
    c_mm = [
        ToleranceContributor('p1', 25.4 * mm, 0.254 * mm, sensitivity=1.0),
        ToleranceContributor('p2', 20.32 * mm, 0.127 * mm, sensitivity=-1.0),
    ]
    c_in = [
        ToleranceContributor('p1', 1.0 * inch, 0.01 * inch, sensitivity=1.0),
        ToleranceContributor('p2', 0.8 * inch, 0.005 * inch, sensitivity=-1.0),
    ]
    r_mm = analyze_statistical_stackup(c_mm, lsl=4.572 * mm, usl=5.588 * mm, n_samples=5000, seed=9)
    r_in = analyze_statistical_stackup(c_in, lsl=0.18 * inch, usl=0.22 * inch, n_samples=5000, seed=9)
    assert r_in.cp == pytest.approx(r_mm.cp, rel=1e-9)
    assert r_in.cpk == pytest.approx(r_mm.cpk, rel=1e-9)
    assert r_in.variance_pareto[0][1] == pytest.approx(r_mm.variance_pareto[0][1], rel=1e-9)


def test_lagrange_tolerance_allocation_optimizer_reduces_cost() -> None:
    """Cost-weighted optimizer loosens expensive part and tightens cheap part."""
    cheap = ToleranceContributor('cheap_turn', 20.0 * mm, 0.05 * mm, cost_a=2.0, cost_b=1.0, cost_k=1.0)
    expensive = ToleranceContributor('grind_bore', 20.0 * mm, 0.05 * mm, cost_a=10.0, cost_b=12.0, cost_k=1.0)

    # Equal baseline tolerances give RSS half-tol = sqrt(0.05^2 + 0.05^2)
    target_rss = math.sqrt(0.05**2 + 0.05**2) * mm
    opt = optimize_tolerance_allocation([cheap, expensive], target_rss)

    assert opt.feasible is True
    assert opt.achieved_rss_half_tol_mm == pytest.approx(target_rss.magnitude, rel=1e-5)
    assert opt.allocated_tolerances_mm['grind_bore'] > opt.allocated_tolerances_mm['cheap_turn']
    assert opt.optimized_cost < opt.baseline_cost
    assert opt.cost_savings_pct > 0.0

    # Infeasible when min_tol bounds cannot meet target
    tight_box = [
        ToleranceContributor('x', 10.0 * mm, 0.05 * mm, min_tol=0.04 * mm, max_tol=0.10 * mm),
        ToleranceContributor('y', 10.0 * mm, 0.05 * mm, min_tol=0.04 * mm, max_tol=0.10 * mm),
    ]
    infeas = optimize_tolerance_allocation(tight_box, 0.02 * mm)
    assert infeas.feasible is False

    payload = json.loads(json.dumps(opt.to_dict()))
    assert payload['feasible'] is True


def test_refusals_pint_types_and_invalid_inputs() -> None:
    """Verify strict Pint TypeError and ValueError refusals."""
    with pytest.raises(TypeError):
        ToleranceContributor('a', 10.0, 0.05 * mm)  # bare float nominal
    with pytest.raises(TypeError):
        ToleranceContributor('a', 10.0 * mm, 0.05)  # bare float tol
    with pytest.raises(TypeError):
        ToleranceContributor('a', 10.0 * degree, 0.05 * mm)
    with pytest.raises(ValueError, match='distribution'):
        ToleranceContributor('a', 10.0 * mm, 0.05 * mm, distribution='weibull')
    with pytest.raises(ValueError, match='sensitivity'):
        ToleranceContributor('a', 10.0 * mm, 0.05 * mm, sensitivity=0.0)

    c = [ToleranceContributor('a', 10.0 * mm, 0.05 * mm)]
    with pytest.raises(ValueError, match='usl'):
        analyze_statistical_stackup(c, lsl=10.5 * mm, usl=9.5 * mm)
    with pytest.raises(TypeError):
        analyze_statistical_stackup(c, lsl=9.5, usl=10.5 * mm)
    with pytest.raises(ValueError, match='lsl and usl'):
        optimize_tolerance_allocation(c, 0.1 * mm, target_cpk=1.33)
