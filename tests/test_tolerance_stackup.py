"""Tests for pure-Python + NumPy GD&T & tolerance stack-up engine (kenforma.tolerance)."""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.tolerance import (
    BonusToleranceResult,
    DimensionContribution,
    StackupResult,
    ToleranceDimension,
    analyze_stackup,
    compute_bonus_tolerance,
)
from kenforma.units import degree, inch, mm


def test_stackup_worst_case_rss_and_monte_carlo():
    # Classic 3-part gap: Housing (+50.0 ±0.15) - Gear1 (24.0 ±0.08) - Gear2 (24.0 ±0.08) = 2.0 nominal
    dims = [
        ToleranceDimension('housing', 50.0 * mm, 0.15 * mm, 0.15 * mm, sign=1),
        ToleranceDimension('gear_1', 24.0 * mm, 0.08 * mm, 0.08 * mm, sign=-1),
        ToleranceDimension('gear_2', 24.0 * mm, 0.08 * mm, 0.08 * mm, sign=-1),
    ]
    res = analyze_stackup(dims, spec_min=1.75 * mm, spec_max=2.25 * mm, seed=42, samples=20000)

    assert isinstance(res, StackupResult)
    assert res.nominal_gap_mm == pytest.approx(2.0, abs=1e-9)
    assert res.mean_gap_mm == pytest.approx(2.0, abs=1e-9)

    # Worst-case: ±(0.15 + 0.08 + 0.08) = ±0.31 -> [1.69, 2.31] fails [1.75, 2.25]
    assert res.wc_min_mm == pytest.approx(1.69, abs=1e-9)
    assert res.wc_max_mm == pytest.approx(2.31, abs=1e-9)
    assert res.wc_pass is False

    # RSS: 3*sigma = sqrt(0.15^2 + 0.08^2 + 0.08^2) = sqrt(0.0353) = 0.1878829 mm -> passes [1.75, 2.25]
    expected_3sig = math.sqrt(0.15**2 + 0.08**2 + 0.08**2)
    assert res.rss_sigma_mm == pytest.approx(expected_3sig / 3.0, abs=1e-9)
    assert res.rss_min_mm == pytest.approx(2.0 - expected_3sig, abs=1e-9)
    assert res.rss_max_mm == pytest.approx(2.0 + expected_3sig, abs=1e-9)
    assert res.rss_pass is True
    assert res.cp == pytest.approx(0.50 / (2.0 * expected_3sig), abs=1e-6)
    assert res.cpk == pytest.approx(res.cp, abs=1e-6)

    # % variance contributions sum to 100% and housing is #1 contributor
    assert len(res.contributions) == 3
    assert isinstance(res.contributions[0], DimensionContribution)
    assert res.contributions[0].name == 'housing'
    assert sum(c.variance_pct for c in res.contributions) == pytest.approx(100.0, abs=1e-9)

    # Monte Carlo matches analytical mean/std and is deterministic for same seed
    assert res.mc_mean_mm == pytest.approx(2.0, abs=0.005)
    assert res.mc_std_mm == pytest.approx(res.rss_sigma_mm, rel=0.05)
    assert res.mc_yield_pct > 99.5
    assert res.mc_ppm_defects == pytest.approx((100.0 - res.mc_yield_pct) * 10000.0, abs=1e-6)

    res_repeat = analyze_stackup(dims, spec_min=1.75 * mm, spec_max=2.25 * mm, seed=42, samples=20000)
    assert res_repeat.to_dict() == res.to_dict()


def test_stackup_mixed_mm_inch_asymmetric_and_uniform():
    dims = [
        ToleranceDimension('housing_in', 2.0 * inch, 0.010 * inch, 0.002 * inch, sign=1, distribution='uniform'),
        ToleranceDimension('insert_mm', 50.0 * mm, 0.05 * mm, 0.05 * mm, sign=-1, distribution='normal'),
    ]
    res = analyze_stackup(dims, spec_min=0.0 * mm, spec_max=2.0 * mm, seed=7, samples=5000)

    # 2.0 inch = 50.8 mm -> nominal gap = 0.8 mm
    assert res.nominal_gap_mm == pytest.approx(0.8, abs=1e-9)
    # Asymmetric housing mean shifts +0.004 inch (+0.1016 mm)
    assert res.mean_gap_mm == pytest.approx(0.8 + 0.004 * 25.4, abs=1e-6)
    assert sum(c.variance_pct for c in res.contributions) == pytest.approx(100.0, abs=1e-9)
    assert res.wc_pass is True
    assert res.mc_yield_pct == pytest.approx(100.0)


def test_bonus_tolerance_and_virtual_condition_hole_and_shaft():
    # Internal hole: Ø10.00 (MMC) to Ø10.20 (LMC), position tol Ø0.10 @ MMC, measured Ø10.12
    hole_mmc = compute_bonus_tolerance('hole', 'MMC', 10.12 * mm, 10.00 * mm, 10.20 * mm, 0.10 * mm)
    assert isinstance(hole_mmc, BonusToleranceResult)
    assert hole_mmc.bonus_tol_mm == pytest.approx(0.12, abs=1e-9)
    assert hole_mmc.total_tol_mm == pytest.approx(0.22, abs=1e-9)
    assert hole_mmc.virtual_condition_mm == pytest.approx(9.90, abs=1e-9)  # MMC - gtol

    # Internal hole @ LMC: measured Ø10.12 -> departure from LMC (10.20) = 0.08
    hole_lmc = compute_bonus_tolerance('hole', 'LMC', 10.12 * mm, 10.00 * mm, 10.20 * mm, 0.10 * mm)
    assert hole_lmc.bonus_tol_mm == pytest.approx(0.08, abs=1e-9)
    assert hole_lmc.total_tol_mm == pytest.approx(0.18, abs=1e-9)
    assert hole_lmc.virtual_condition_mm == pytest.approx(10.30, abs=1e-9)  # LMC + gtol

    # External shaft: Ø10.00 (MMC) to Ø9.80 (LMC), position tol Ø0.10 @ MMC, measured Ø9.92
    shaft_mmc = compute_bonus_tolerance('shaft', 'MMC', 9.92 * mm, 10.00 * mm, 9.80 * mm, 0.10 * mm)
    assert shaft_mmc.bonus_tol_mm == pytest.approx(0.08, abs=1e-9)
    assert shaft_mmc.total_tol_mm == pytest.approx(0.18, abs=1e-9)
    assert shaft_mmc.virtual_condition_mm == pytest.approx(10.10, abs=1e-9)  # MMC + gtol

    # External shaft @ LMC: measured Ø9.92 -> departure from LMC (9.80) = 0.12
    shaft_lmc = compute_bonus_tolerance('shaft', 'LMC', 9.92 * mm, 10.00 * mm, 9.80 * mm, 0.10 * mm)
    assert shaft_lmc.bonus_tol_mm == pytest.approx(0.12, abs=1e-9)
    assert shaft_lmc.total_tol_mm == pytest.approx(0.22, abs=1e-9)
    assert shaft_lmc.virtual_condition_mm == pytest.approx(9.70, abs=1e-9)  # LMC - gtol
    assert shaft_lmc.to_dict()['virtual_condition_mm'] == pytest.approx(9.70)

    # Refusals on inverted MMC/LMC or out-of-limits size
    with pytest.raises(ValueError, match='must be < lmc_size'):
        compute_bonus_tolerance('hole', 'MMC', 10.0 * mm, 10.2 * mm, 10.0 * mm, 0.1 * mm)
    with pytest.raises(ValueError, match='outside size limits'):
        compute_bonus_tolerance('shaft', 'MMC', 10.05 * mm, 10.0 * mm, 9.8 * mm, 0.1 * mm)


def test_pint_typeerror_refusals():
    with pytest.raises(TypeError, match='length Quantity'):
        ToleranceDimension('a', 10.0, 0.1 * mm, 0.1 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        ToleranceDimension('a', 10.0 * mm, 0.1, 0.1 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        ToleranceDimension('a', 10.0 * mm, 0.1 * mm, 0.1 * degree)

    d = ToleranceDimension('a', 10.0 * mm, 0.1 * mm, 0.1 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        analyze_stackup([d], spec_min=9.5, spec_max=10.5 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_bonus_tolerance('hole', 'MMC', 10.1, 10.0 * mm, 10.2 * mm, 0.1 * mm)
    with pytest.raises(TypeError, match='length Quantity'):
        compute_bonus_tolerance('hole', 'MMC', 10.1 * mm, 10.0 * mm, 10.2 * mm, 0.1 * degree)


def test_zero_occ_qt_import_probe():
    code = (
        'import sys\n'
        'from kenforma.tolerance import ToleranceDimension, analyze_stackup, compute_bonus_tolerance\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith(("OCC.", "PyQt6", "OpenGL"))]\n'
        'assert not bad, f"Unexpected heavy imports: {bad}"\n'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr + proc.stdout
