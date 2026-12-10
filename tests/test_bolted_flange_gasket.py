"""Tests for ASME PCC-1 / EN 1591 Bolted Flange & Gasket Joint Integrity."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.fem.bolted_flange_gasket import (
    BoltedFlangeGasketSpec,
    GASKET_PRESETS,
    analyze_bolted_flange_gasket,
    get_gasket_preset,
)


def test_pcc1_seating_operating_relaxation_and_torque():
    assert len(GASKET_PRESETS) == 4
    spec = BoltedFlangeGasketSpec(
        gasket='spiral_wound_ss_graphite', gasket_od_mm=150.0, gasket_id_mm=120.0,
        bolt_circle_dia_mm=190.0, flange_od_mm=230.0, flange_thickness_mm=42.0,
        num_bolts=8, bolt_nominal_dia_mm=20.0, bolt_root_area_mm2=245.0,
        design_pressure_mpa=5.0, target_bolt_stress_frac=0.55,
    )
    res = analyze_bolted_flange_gasket(spec)
    assert res.seating_ok is True
    assert res.crush_ok is True
    assert res.operating_seal_ok is True
    assert res.rotation_ok is True
    assert res.passes_pcc1 is True
    assert res.operating_gasket_stress_mpa < res.seating_gasket_stress_mpa
    assert res.torque_passes_nm[0] < res.torque_passes_nm[1] < res.torque_passes_nm[2]
    assert json.dumps(res.to_dict())

    # Thin flange with over-pressurized bolt load fails crush / rotation
    bad = analyze_bolted_flange_gasket(
        BoltedFlangeGasketSpec(
            gasket='ptfe_filled', gasket_od_mm=150.0, gasket_id_mm=130.0,
            bolt_circle_dia_mm=210.0, flange_od_mm=240.0, flange_thickness_mm=8.0,
            num_bolts=8, bolt_nominal_dia_mm=20.0, bolt_root_area_mm2=245.0,
            design_pressure_mpa=5.0, target_bolt_stress_frac=0.75,
        )
    )
    assert bad.passes_pcc1 is False
    assert len(bad.warnings) >= 1


def test_validation_and_import_hygiene():
    with pytest.raises(KeyError, match='Unknown gasket'):
        get_gasket_preset('asbestos')
    with pytest.raises(ValueError, match='gasket_od_mm'):
        analyze_bolted_flange_gasket(
            BoltedFlangeGasketSpec('kammprofile', 100.0, 110.0, 150.0, 200.0, 20.0, 8, 16.0, 157.0)
        )
    code = (
        'import sys, kenforma.fem.bolted_flange_gasket; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
