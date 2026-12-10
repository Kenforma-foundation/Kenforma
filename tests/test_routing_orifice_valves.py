"""Tests for kenforma.routing.orifice_valves (zero OCC/PyQt6/OpenGL/scipy/networkx)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.routing.orifice_valves import (
    API_526_ORIFICES,
    FLUID_PRESETS,
    OrificeMeterResult,
    ReliefValveResult,
    analyze_orifice_meter,
    size_pressure_relief_valve,
)
from kenforma.units import degree, inch, mm


class TestISO5167OrificeMeter:
    def test_sqrt_dp_scaling_and_permanent_loss_bounds(self) -> None:
        r1 = analyze_orifice_meter(100.0 * mm, 50.0 * mm, pressure_drop_kpa=25.0, fluid='water_20c')
        r4 = analyze_orifice_meter(100.0 * mm, 50.0 * mm, pressure_drop_kpa=100.0, fluid='water_20c')
        assert isinstance(r1, OrificeMeterResult)
        assert math.isclose(r1.beta_ratio, 0.5, rel_tol=1e-12)
        assert math.isclose(r1.velocity_of_approach_factor, 1.0 / math.sqrt(1.0 - 0.5 ** 4), rel_tol=1e-12)
        # 4x pressure drop -> exactly 2x volumetric & mass flow
        assert math.isclose(r4.volumetric_flow_lpm / r1.volumetric_flow_lpm, 2.0, rel_tol=1e-12)
        assert math.isclose(r4.mass_flow_kg_s / r1.mass_flow_kg_s, 2.0, rel_tol=1e-12)
        # Permanent pressure loss is strictly between 0 and dP
        assert 0.0 < r1.permanent_pressure_loss_kpa < r1.pressure_drop_kpa
        assert math.isclose(
            r1.permanent_pressure_loss_kpa,
            (1.0 - 0.5 ** 1.9) * 25.0,
            rel_tol=1e-12,
        )
        assert r1.pipe_reynolds > 0.0
        payload = r1.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_inch_mm_equivalence_and_refusals(self) -> None:
        r_in = analyze_orifice_meter(4.0 * inch, 2.0 * inch, 40.0)
        r_mm = analyze_orifice_meter(101.6 * mm, 50.8 * mm, 40.0)
        assert math.isclose(r_in.volumetric_flow_lpm, r_mm.volumetric_flow_lpm, rel_tol=1e-12)

        with pytest.raises(TypeError, match='length Quantity'):
            analyze_orifice_meter(100.0, 50.0 * mm, 25.0)
        with pytest.raises(TypeError, match='length Quantity'):
            analyze_orifice_meter(100.0 * mm, 45.0 * degree, 25.0)
        with pytest.raises(ValueError, match='beta ratio'):
            analyze_orifice_meter(100.0 * mm, 80.0 * mm, 25.0)
        with pytest.raises(ValueError, match='beta ratio'):
            analyze_orifice_meter(100.0 * mm, 5.0 * mm, 25.0)
        with pytest.raises(KeyError, match='Unknown fluid'):
            analyze_orifice_meter(100.0 * mm, 50.0 * mm, 25.0, fluid='mercury')


class TestAPI520ReliefValveSizing:
    def test_api526_letter_selection_monotonicity(self) -> None:
        assert list(API_526_ORIFICES.keys())[0] == 'D'
        assert list(API_526_ORIFICES.keys())[-1] == 'T'
        assert 'water_20c' in FLUID_PRESETS

        low = size_pressure_relief_valve(1000.0, 100.0, required_flow_lpm=100.0)
        med = size_pressure_relief_valve(1000.0, 100.0, required_flow_lpm=600.0)
        high = size_pressure_relief_valve(1000.0, 100.0, required_flow_lpm=3000.0)

        assert isinstance(low, ReliefValveResult)
        assert math.isclose(low.relieving_pressure_kpa, 1100.0, rel_tol=1e-12)
        assert math.isclose(low.differential_pressure_kpa, 1000.0, rel_tol=1e-12)
        assert low.selected_orifice_area_mm2 >= low.required_area_mm2
        assert low.actual_capacity_lpm >= low.required_flow_lpm
        assert low.capacity_margin_pct >= 0.0

        assert low.selected_orifice_area_mm2 < med.selected_orifice_area_mm2 < high.selected_orifice_area_mm2
        letters = list(API_526_ORIFICES.keys())
        assert letters.index(low.selected_orifice_letter) < letters.index(med.selected_orifice_letter)
        assert letters.index(med.selected_orifice_letter) < letters.index(high.selected_orifice_letter)

        payload = med.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_back_pressure_and_oversized_flow_refused(self) -> None:
        with pytest.raises(ValueError, match='back_pressure_kpa'):
            size_pressure_relief_valve(1000.0, 1100.0, required_flow_lpm=200.0, overpressure_pct=10.0)
        with pytest.raises(ValueError, match='back_pressure_kpa'):
            size_pressure_relief_valve(1000.0, 1200.0, required_flow_lpm=200.0, overpressure_pct=10.0)
        with pytest.raises(ValueError, match='exceeds largest API 526'):
            size_pressure_relief_valve(200.0, 100.0, required_flow_lpm=500_000.0)
        with pytest.raises(ValueError, match='kd must be'):
            size_pressure_relief_valve(1000.0, 100.0, required_flow_lpm=200.0, kd=1.5)


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.routing.orifice_valves import analyze_orifice_meter, size_pressure_relief_valve; "
            "from kenforma.units import mm; "
            "r1 = analyze_orifice_meter(100*mm, 50*mm, 25.0); "
            "r2 = size_pressure_relief_valve(1000.0, 100.0, 500.0); "
            "assert r1.volumetric_flow_lpm > 0 and r2.selected_orifice_letter in 'DEFGHJKLMNPQRT'; "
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
