"""Tests for kenforma.physics.heatpipe_coldplate (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.physics.heatpipe_coldplate import (
    analyze_heat_pipe,
    analyze_liquid_cold_plate,
)
from kenforma.units import degree, inch, mm


class TestHeatPipeLimits:
    def test_gravity_tilt_effects_and_transport_limits(self) -> None:
        horiz = analyze_heat_pipe(
            outer_diameter=8.0 * mm,
            wall_thickness=0.5 * mm,
            wick_thickness=0.6 * mm,
            evaporator_length=40.0 * mm,
            adiabatic_length=120.0 * mm,
            condenser_length=40.0 * mm,
            pore_radius=0.05 * mm,
            tilt_angle_deg=0.0,
            preset='water_copper',
            heat_load_w=25.0,
        )
        adverse = analyze_heat_pipe(
            outer_diameter=8.0 * mm,
            wall_thickness=0.5 * mm,
            wick_thickness=0.6 * mm,
            evaporator_length=40.0 * mm,
            adiabatic_length=120.0 * mm,
            condenser_length=40.0 * mm,
            pore_radius=0.05 * mm,
            tilt_angle_deg=45.0,
            preset='water_copper',
            heat_load_w=25.0,
        )
        assisted = analyze_heat_pipe(
            outer_diameter=8.0 * mm,
            wall_thickness=0.5 * mm,
            wick_thickness=0.6 * mm,
            evaporator_length=40.0 * mm,
            adiabatic_length=120.0 * mm,
            condenser_length=40.0 * mm,
            pore_radius=0.05 * mm,
            tilt_angle_deg=-45.0,
            preset='water_copper',
            heat_load_w=25.0,
        )
        assert adverse.capillary_limit_w < horiz.capillary_limit_w < assisted.capillary_limit_w
        assert horiz.effective_length_mm == pytest.approx(160.0, rel=1e-9)
        assert horiz.q_max_w == pytest.approx(
            min(horiz.capillary_limit_w, horiz.sonic_limit_w, horiz.entrainment_limit_w, horiz.boiling_limit_w),
            rel=1e-9,
        )
        assert horiz.effective_r_th_c_per_w > 0.0

        # Inch/mm Pint parity
        hp_in = analyze_heat_pipe(0.5 * inch, 0.04 * inch, 0.04 * inch, 2.0 * inch, 4.0 * inch, 2.0 * inch, 0.002 * inch)
        hp_mm = analyze_heat_pipe(12.7 * mm, 1.016 * mm, 1.016 * mm, 50.8 * mm, 101.6 * mm, 50.8 * mm, 0.0508 * mm)
        assert hp_in.capillary_limit_w == pytest.approx(hp_mm.capillary_limit_w, rel=1e-9)

        payload = horiz.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_heat_pipe_refusals(self) -> None:
        with pytest.raises(TypeError, match='Pint length Quantity'):
            analyze_heat_pipe(8.0, 0.5 * mm, 0.5 * mm, 40 * mm, 100 * mm, 40 * mm, 0.05 * mm)
        with pytest.raises(TypeError, match='length dimensionality'):
            analyze_heat_pipe(8.0 * degree, 0.5 * mm, 0.5 * mm, 40 * mm, 100 * mm, 40 * mm, 0.05 * mm)
        with pytest.raises(ValueError, match='vapor core'):
            analyze_heat_pipe(2.0 * mm, 0.6 * mm, 0.6 * mm, 40 * mm, 100 * mm, 40 * mm, 0.05 * mm)
        with pytest.raises(ValueError, match='Unknown heat-pipe preset'):
            analyze_heat_pipe(8.0 * mm, 0.5 * mm, 0.5 * mm, 40 * mm, 100 * mm, 40 * mm, 0.05 * mm, preset='helium')


class TestLiquidColdPlate:
    def test_laminar_vs_turbulent_cooling_and_energy_balance(self) -> None:
        lam = analyze_liquid_cold_plate(
            n_channels=20,
            channel_width=1.0 * mm,
            channel_height=4.0 * mm,
            channel_length=80.0 * mm,
            base_thickness=2.0 * mm,
            flow_rate_lpm=1.5,
            heat_load_w=400.0,
            inlet_temp_c=25.0,
        )
        turb = analyze_liquid_cold_plate(
            n_channels=20,
            channel_width=1.0 * mm,
            channel_height=4.0 * mm,
            channel_length=80.0 * mm,
            base_thickness=2.0 * mm,
            flow_rate_lpm=12.0,
            heat_load_w=400.0,
            inlet_temp_c=25.0,
        )
        assert lam.flow_regime == 'laminar'
        assert turb.flow_regime == 'turbulent'
        assert turb.convective_htc_w_m2k > lam.convective_htc_w_m2k
        assert turb.junction_temp_c < lam.junction_temp_c
        assert turb.pressure_drop_kpa > lam.pressure_drop_kpa
        assert lam.outlet_temp_c == pytest.approx(25.0 + lam.coolant_delta_t_c, rel=1e-9)

        # Inch/mm Pint parity
        cp_in = analyze_liquid_cold_plate(10, 0.04 * inch, 0.16 * inch, 3.0 * inch, 0.1 * inch, 2.0, 300.0)
        cp_mm = analyze_liquid_cold_plate(10, 1.016 * mm, 4.064 * mm, 76.2 * mm, 2.54 * mm, 2.0, 300.0)
        assert cp_in.junction_temp_c == pytest.approx(cp_mm.junction_temp_c, rel=1e-9)

        payload = turb.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.physics.heatpipe_coldplate import "
            "analyze_heat_pipe, analyze_liquid_cold_plate; "
            "from kenforma.units import mm; "
            "assert analyze_liquid_cold_plate(10, 1*mm, 3*mm, 60*mm, 2*mm, 2.0, 200.0).junction_temp_c > 25.0; "
            "bad = [k for k in sys.modules if k.startswith(('OCC', 'PyQt6', 'OpenGL'))]; "
            "assert not bad, f'Heavy modules loaded: {bad}'"
        )
        proc = subprocess.run(
            [sys.executable, '-c', code],
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, proc.stderr
