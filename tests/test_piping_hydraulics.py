"""Tests for Sprint 19 Track 2: Piping & Fluid Routing Hydraulic Engine.

Covers:
- Exact laminar Hagen-Poiseuille pressure drop (``f = 64 / Re``)
- Turbulent Haaland / Darcy-Weisbach pressure drop & Crane TP-410 K-factor minor losses
- Static elevation head, pump hydraulic power, and erosion-velocity warning
- Mixed ``mm`` / ``inch`` / ``m`` Pint units & ``.to_dict()`` JSON summary
- Pint ``TypeError`` refusals & unknown fitting/preset validation
- Fresh-subprocess zero-OCC and zero-PyQt6 import probe.
"""

from __future__ import annotations

import math
import subprocess
import sys

import pytest

from kenforma.routing.hydraulics import (
    CRANE_K_FACTORS,
    FLUID_PRESETS,
    FluidSpec,
    PipeSegment,
    analyze_pipe_run,
)
from kenforma.units import inch, meter, mm


class TestPipingHydraulics:
    """Darcy-Weisbach, Reynolds, Crane K-factors, and pump power tests."""

    def test_laminar_hagen_poiseuille_exact(self):
        # ISO 46 hydraulic oil in a 20 mm ID, 10 m pipe at 5 L/min -> laminar (Re << 2300)
        oil = FluidSpec.preset('hydraulic_oil_iso46')
        seg = PipeSegment(
            name='return_line',
            length=10.0 * meter,
            inner_diameter=20.0 * mm,
            roughness=0.0 * mm,
        )
        res = analyze_pipe_run([seg], flow_rate_lpm=5.0, fluid=oil)
        s0 = res.segments[0]
        assert s0.regime == 'laminar'
        assert s0.reynolds < 2300.0
        assert math.isclose(s0.friction_factor, 64.0 / s0.reynolds, rel_tol=1e-12)

        # Exact Hagen-Poiseuille: dP = 128 * mu * L * Q / (pi * D^4)
        q = 5.0 / 60000.0
        d = 0.020
        expected_dp_kpa = (128.0 * oil.dynamic_viscosity_pa_s * 10.0 * q / (math.pi * d ** 4)) * 1e-3
        assert math.isclose(res.total_pressure_drop_kpa, expected_dp_kpa, rel_tol=1e-9)
        assert math.isclose(res.total_pressure_drop_bar, expected_dp_kpa / 100.0, rel_tol=1e-9)
        assert math.isclose(res.total_pressure_drop_psi, expected_dp_kpa / 6.894757293168, rel_tol=1e-9)

    def test_turbulent_haaland_fittings_static_head_and_pump_power(self):
        # Water at 20 C, 100 L/min through 1-inch pipe, 15 m long, +5 m elevation, 2 elbows + ball valve
        seg = PipeSegment(
            name='riser',
            length=15.0 * meter,
            inner_diameter=1.0 * inch,
            roughness=0.045 * mm,
            elevation_change=5.0 * meter,
            fittings=('elbow_90', 'elbow_90', 'ball_valve', 'check_valve'),
        )
        res = analyze_pipe_run([seg], flow_rate_lpm=100.0, fluid='water_20c', pump_efficiency=0.8)
        s0 = res.segments[0]
        assert s0.regime == 'turbulent'
        assert s0.reynolds > 4000.0
        assert res.major_loss_kpa > 0.0
        assert res.minor_loss_kpa > 0.0
        # Static head: rho * g * 5 m ~= 48.94 kPa
        expected_static = 998.2 * 9.80665 * 5.0 * 1e-3
        assert math.isclose(res.static_head_kpa, expected_static, rel_tol=1e-6)
        assert math.isclose(
            res.total_pressure_drop_kpa,
            res.major_loss_kpa + res.minor_loss_kpa + res.static_head_kpa,
            rel_tol=1e-12,
        )
        # Pump power P = (dP * Q) / eta
        expected_power = (res.total_pressure_drop_kpa * 1000.0 * res.flow_rate_m3_s) / 0.8
        assert math.isclose(res.hydraulic_power_w, expected_power, rel_tol=1e-9)
        # Velocity in 1-inch pipe at 100 L/min is ~3.29 m/s > 3.0 m/s erosion limit
        assert s0.erosion_warning is True
        assert len(res.erosion_warnings) == 1
        assert res.to_dict()['fluid_name'] == 'water_20c'

    def test_presets_fittings_and_pint_refusals(self):
        assert set(FLUID_PRESETS.keys()) == {'water_20c', 'air_20c', 'hydraulic_oil_iso46', 'glycol_50pct'}
        assert len(CRANE_K_FACTORS) == 9

        # Bare floats refused with TypeError
        with pytest.raises(TypeError):
            PipeSegment('bad', 10.0, 25.0 * mm)
        with pytest.raises(TypeError):
            PipeSegment('bad', 10.0 * meter, 25.0)
        with pytest.raises(TypeError):
            PipeSegment('bad', 10.0 * meter, 25.0 * mm, elevation_change=2.0)

        # Unknown fitting / preset / bad flow rate refused
        with pytest.raises(ValueError, match='Unknown fitting'):
            PipeSegment('bad', 1.0 * meter, 25.0 * mm, fittings=('magic_valve',))
        with pytest.raises(KeyError):
            analyze_pipe_run([PipeSegment('s', 1.0 * meter, 25.0 * mm)], 10.0, 'lava')
        with pytest.raises(ValueError):
            analyze_pipe_run([PipeSegment('s', 1.0 * meter, 25.0 * mm)], -5.0, 'water_20c')


def test_fresh_subprocess_zero_occ_and_zero_qt_import_probe():
    code = (
        'import sys\n'
        'import kenforma.routing.hydraulics\n'
        'bad = [m for m in sys.modules if m == "OCC" or m.startswith("OCC.") '
        'or m == "PyQt6" or m.startswith("PyQt6.")]\n'
        'assert not bad, f"Unexpected OCC/PyQt6 imports: {bad}"\n'
        'print("ZERO_OCC_QT_OK")\n'
    )
    proc = subprocess.run(
        [sys.executable, '-c', code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    assert 'ZERO_OCC_QT_OK' in proc.stdout
