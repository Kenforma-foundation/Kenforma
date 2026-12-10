"""Tests for Hydraulic Manifold Orifice Flow, Cavitation, Water-Hammer & Burst."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.toolbox.hydraulic_manifold import (
    HydraulicManifoldSpec,
    analyze_hydraulic_manifold,
)


def test_manifold_orifice_cavitation_joukowsky_and_wall_burst():
    spec = HydraulicManifoldSpec(
        inlet_pressure_mpa=21.0, outlet_pressure_mpa=14.0,
        orifice_diameter_mm=4.0, gallery_diameter_mm=12.0,
        min_cross_drill_wall_mm=6.0,
    )
    res = analyze_hydraulic_manifold(spec)
    assert res.orifice_dp_mpa == pytest.approx(7.0, rel=1e-9)
    assert res.orifice_flow_lpm > 10.0
    assert res.cavitation_sigma == pytest.approx((14.0 - 0.005) / 7.0, rel=1e-6)
    assert res.cavitation_ok is True
    assert res.wave_speed_m_s > 900.0
    assert res.peak_surge_pressure_mpa > 21.0
    assert res.wall_burst_ok is True
    assert res.accumulator_gas_volume_l > 0.0
    assert res.passes_design is True
    assert json.dumps(res.to_dict())

    # Low backpressure & thin cross-drill wall triggers cavitation & wall warnings
    bad = analyze_hydraulic_manifold(
        HydraulicManifoldSpec(
            inlet_pressure_mpa=25.0, outlet_pressure_mpa=1.0,
            orifice_diameter_mm=6.0, gallery_diameter_mm=14.0,
            min_cross_drill_wall_mm=1.2,
        )
    )
    assert bad.cavitation_ok is False
    assert bad.wall_burst_ok is False
    assert bad.passes_design is False
    assert len(bad.warnings) == 2


def test_validation_and_import_hygiene():
    with pytest.raises(ValueError, match='inlet_pressure_mpa'):
        analyze_hydraulic_manifold(HydraulicManifoldSpec(10.0, 15.0, 4.0, 10.0, 5.0))
    code = (
        'import sys, kenforma.toolbox.hydraulic_manifold; '
        'bad = [m for m in sys.modules if m.startswith(("OCC", "PyQt6", "OpenGL"))]; '
        'assert not bad, f"Forbidden eager imports: {bad}"'
    )
    proc = subprocess.run([sys.executable, '-c', code], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
