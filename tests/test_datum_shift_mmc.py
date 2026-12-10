"""Tests for ASME Y14.5 MMC/LMC Virtual Condition, Bonus Tolerance & Datum-Shift."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.tolerance.datum_shift_mmc import (
    DatumFeatureSpec,
    FeatureOfSizeSpec,
    analyze_datum_shift_mmc,
)


def test_mmc_hole_virtual_condition_bonus_datum_shift_and_frtzf():
    hole = FeatureOfSizeSpec(
        feature_kind='internal', nominal_size_mm=10.0, plus_tol_mm=0.2, minus_tol_mm=0.1,
        position_tol_mm=0.25, material_condition='MMC', actual_mating_size_mm=10.1,
        frtzf_position_tol_mm=0.10,
    )
    datum_b = DatumFeatureSpec(
        datum_letter='B', feature_kind='internal', nominal_size_mm=20.0,
        plus_tol_mm=0.15, minus_tol_mm=0.05, datum_boundary_tol_mm=0.0,
        boundary_modifier='MMB', actual_mating_size_mm=20.10,
    )
    res = analyze_datum_shift_mmc(hole, datum=datum_b, measured_position_error_mm=0.50, measured_frtzf_error_mm=0.25)

    assert res.mmc_size_mm == pytest.approx(9.9, rel=1e-9)
    assert res.lmc_size_mm == pytest.approx(10.2, rel=1e-9)
    assert res.virtual_condition_mm == pytest.approx(9.65, rel=1e-9)
    assert res.functional_gage_size_mm == pytest.approx(9.65, rel=1e-9)
    assert res.bonus_tolerance_mm == pytest.approx(0.20, rel=1e-9)
    assert res.total_position_tol_mm == pytest.approx(0.45, rel=1e-9)
    assert res.datum_shift_mm == pytest.approx(0.15, rel=1e-9)
    assert res.total_pattern_shift_budget_mm == pytest.approx(0.60, rel=1e-9)
    assert res.passes_position is True
    assert res.passes_frtzf is True
    assert json.dumps(res.to_dict())

    # External pin at MMC
    pin = FeatureOfSizeSpec('external', 10.0, 0.0, 0.2, 0.15, 'MMC', actual_mating_size_mm=9.9)
    res_pin = analyze_datum_shift_mmc(pin)
    assert res_pin.virtual_condition_mm == pytest.approx(10.15, rel=1e-9)
    assert res_pin.bonus_tolerance_mm == pytest.approx(0.10, rel=1e-9)


def test_validation_and_import_hygiene():
    with pytest.raises(ValueError, match='outside size limits'):
        analyze_datum_shift_mmc(FeatureOfSizeSpec('internal', 10.0, 0.1, 0.1, 0.2, actual_mating_size_mm=10.5))
    with pytest.raises(ValueError, match='FRTZF'):
        analyze_datum_shift_mmc(FeatureOfSizeSpec('internal', 10.0, 0.1, 0.1, 0.2, frtzf_position_tol_mm=0.3))
    code = (
        'import sys, kenforma.tolerance.datum_shift_mmc; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
