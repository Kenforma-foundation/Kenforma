"""Tests for Aeroelastic Torsional Divergence, 2-DOF Flutter & Control Reversal."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.aeroelastic_flutter import (
    AeroelasticWingSpec,
    analyze_aeroelastic_flutter,
)


def test_divergence_flutter_reversal_and_15pct_margin():
    stiff = AeroelasticWingSpec(
        semi_span_m=4.5, mean_chord_m=1.1, torsional_stiffness_gj_nm2=2.2e5,
        bending_freq_hz=4.5, torsion_freq_hz=28.0, ea_offset_from_ac_chord_frac=0.14,
        cg_offset_from_ea_chord_frac=0.05, mass_per_span_kg_m=14.0, dive_speed_eas_m_s=85.0,
    )
    res = analyze_aeroelastic_flutter(stiff)
    assert res.divergence_speed_m_s > 0.0
    assert res.flutter_speed_m_s > 0.0
    assert res.control_reversal_speed_m_s > 0.0
    assert res.passes_15pct_margin is True
    assert res.velocity_margin_pct >= 15.0
    assert json.dumps(res.to_dict())

    # Aft CG & closely spaced bending/torsion lowers flutter speed below 1.15 * V_dive
    aft_cg = AeroelasticWingSpec(
        semi_span_m=4.5, mean_chord_m=1.1, torsional_stiffness_gj_nm2=2.2e5,
        bending_freq_hz=14.0, torsion_freq_hz=16.0, ea_offset_from_ac_chord_frac=0.14,
        cg_offset_from_ea_chord_frac=0.22, mass_per_span_kg_m=14.0, dive_speed_eas_m_s=120.0,
    )
    res_bad = analyze_aeroelastic_flutter(aft_cg)
    assert res_bad.flutter_speed_m_s < res.flutter_speed_m_s
    assert res_bad.passes_15pct_margin is False
    assert len(res_bad.warnings) >= 2


def test_validation_and_import_hygiene():
    with pytest.raises(ValueError, match='control_moment_slope_cm_delta'):
        analyze_aeroelastic_flutter(
            AeroelasticWingSpec(4.0, 1.0, 1e5, 5.0, 15.0, control_moment_slope_cm_delta=0.2)
        )
    code = (
        'import sys, kenforma.physics.aeroelastic_flutter; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
