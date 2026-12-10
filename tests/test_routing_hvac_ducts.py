"""Tests for kenforma.routing.hvac_ducts (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import math
import subprocess
import sys

import pytest

from kenforma.routing.hvac_ducts import (
    PA_TO_IN_WC,
    DuctSegment,
    HVACDuctRunResult,
    air_density_kg_m3,
    analyze_hvac_duct_run,
    equivalent_circular_diameter,
    haaland_friction_factor,
)
from kenforma.units import degree, inch, meter, mm


class TestHuebscherEquivalentDiameter:
    def test_square_vs_aspect_ratio_equivalence(self) -> None:
        # Exact formula for square duct a x a: De = 1.30 * a / 2^0.25
        a = 300.0
        de_sq = equivalent_circular_diameter(a * mm, a * mm)
        expected_sq = 1.30 * ((a * a) ** 0.625) / ((2.0 * a) ** 0.25)
        assert math.isclose(de_sq.to(mm).magnitude, expected_sq, rel_tol=1e-12)

        # Same cross-sectional area (90000 mm^2) at 4:1 aspect ratio (600 x 150)
        de_rect = equivalent_circular_diameter(600.0 * mm, 150.0 * mm)
        expected_rect = 1.30 * ((600.0 * 150.0) ** 0.625) / ((600.0 + 150.0) ** 0.25)
        assert math.isclose(de_rect.to(mm).magnitude, expected_rect, rel_tol=1e-12)
        # Higher aspect ratio of same area has smaller equivalent diameter
        assert de_rect.to(mm).magnitude < de_sq.to(mm).magnitude

    def test_inch_vs_mm_conversion(self) -> None:
        de_in = equivalent_circular_diameter(12.0 * inch, 8.0 * inch)
        de_mm = equivalent_circular_diameter(304.8 * mm, 203.2 * mm)
        assert math.isclose(de_in.to(mm).magnitude, de_mm.to(mm).magnitude, rel_tol=1e-12)

    def test_pint_refusals(self) -> None:
        for bad in (300.0, 300, True, '300mm', None):
            with pytest.raises(TypeError, match='length Quantity'):
                equivalent_circular_diameter(bad, 200.0 * mm)
        with pytest.raises(TypeError, match='length Quantity'):
            equivalent_circular_diameter(300.0 * mm, 45.0 * degree)
        with pytest.raises(ValueError, match='finite and > 0'):
            equivalent_circular_diameter(0.0 * mm, 200.0 * mm)
        with pytest.raises(ValueError, match='finite and > 0'):
            equivalent_circular_diameter(-100.0 * mm, 200.0 * mm)


class TestHVACDuctRun:
    def test_round_vs_rectangular_equal_area_pressure_drop(self) -> None:
        # Equal cross-sectional area: 0.09 m^2
        # Round diameter = sqrt(4 * 0.09 / pi) = 338.51375 mm
        d_round_mm = math.sqrt(4.0 * 90000.0 / math.pi)
        seg_round = DuctSegment('main_round', 15.0 * meter, 'round', d_round_mm * mm)
        seg_rect = DuctSegment(
            'main_rect', 15.0 * meter, 'rectangular', 600.0 * mm, height=150.0 * mm,
        )
        res_round = analyze_hvac_duct_run([seg_round], airflow_cfm=1000.0)
        res_rect = analyze_hvac_duct_run([seg_rect], airflow_cfm=1000.0)

        assert isinstance(res_round, HVACDuctRunResult)
        assert math.isclose(
            res_round.segments[0].velocity_m_s,
            res_rect.segments[0].velocity_m_s,
            rel_tol=1e-9,
        )
        # Round duct has larger hydraulic diameter -> strictly lower pressure drop
        assert res_round.total_static_pressure_pa < res_rect.total_static_pressure_pa
        assert math.isclose(
            res_round.total_static_pressure_in_wc,
            res_round.total_static_pressure_pa * PA_TO_IN_WC,
            rel_tol=1e-12,
        )

    def test_quadratic_velocity_pressure_and_fan_power(self) -> None:
        seg = DuctSegment(
            'trunk', 10.0 * meter, 'round', 300.0 * mm,
            fitting_loss_coeffs=(0.35, 0.25, 0.50),
        )
        r1 = analyze_hvac_duct_run([seg], airflow_cfm=600.0, fan_efficiency=0.70)
        r2 = analyze_hvac_duct_run([seg], airflow_cfm=1200.0, fan_efficiency=0.70)

        # Doubling CFM doubles velocity -> exactly 4x velocity pressure and 4x minor loss
        assert math.isclose(
            r2.segments[0].velocity_pressure_pa / r1.segments[0].velocity_pressure_pa,
            4.0,
            rel_tol=1e-12,
        )
        assert math.isclose(r2.total_minor_loss_pa / r1.total_minor_loss_pa, 4.0, rel_tol=1e-12)
        # Major loss scales ~quadratically (slightly <4x as Re rises and f drops slightly)
        major_ratio = r2.total_major_loss_pa / r1.total_major_loss_pa
        assert 3.4 < major_ratio < 4.1

        # Exact fan shaft power check: P_shaft = Q * dP / eta
        expected_shaft = (r2.airflow_m3_s * r2.total_static_pressure_pa) / 0.70
        assert math.isclose(r2.fan_shaft_power_w, expected_shaft, rel_tol=1e-12)
        assert math.isclose(r2.fan_air_power_w, r2.airflow_m3_s * r2.total_static_pressure_pa, rel_tol=1e-12)

        payload = r2.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_acoustic_high_velocity_warning_and_air_density(self) -> None:
        assert 1.19 < air_density_kg_m3(20.0) < 1.22
        assert air_density_kg_m3(40.0) < air_density_kg_m3(0.0)
        assert math.isclose(haaland_friction_factor(1000.0, 0.001), 64.0 / 1000.0, rel_tol=1e-12)

        small_duct = DuctSegment('branch', 5.0 * meter, 'round', 6.0 * inch)
        fast_run = analyze_hvac_duct_run(
            [small_duct], airflow_cfm=500.0, max_velocity_fpm=1500.0,
        )
        assert fast_run.segments[0].high_velocity_warning is True
        assert len(fast_run.warnings) == 1
        assert 'exceeds acoustic limit' in fast_run.warnings[0]

        quiet_run = analyze_hvac_duct_run(
            [small_duct], airflow_cfm=150.0, max_velocity_fpm=1500.0,
        )
        assert quiet_run.segments[0].high_velocity_warning is False
        assert quiet_run.warnings == ()

    def test_invalid_segments_and_params_refused(self) -> None:
        with pytest.raises(ValueError, match='round'):
            DuctSegment('bad', 5.0 * meter, 'oval', 300.0 * mm)
        with pytest.raises(ValueError, match='height'):
            DuctSegment('rect_no_h', 5.0 * meter, 'rectangular', 300.0 * mm)
        with pytest.raises(ValueError, match='must not specify'):
            DuctSegment('round_h', 5.0 * meter, 'round', 300.0 * mm, height=200.0 * mm)
        with pytest.raises(TypeError, match='length Quantity'):
            DuctSegment('bare_len', 5.0, 'round', 300.0 * mm)

        seg = DuctSegment('ok', 5.0 * meter, 'round', 300.0 * mm)
        with pytest.raises(ValueError, match='non-empty'):
            analyze_hvac_duct_run([], airflow_cfm=500.0)
        with pytest.raises(ValueError, match='fan_efficiency'):
            analyze_hvac_duct_run([seg], airflow_cfm=500.0, fan_efficiency=1.2)
        with pytest.raises(ValueError, match='finite and > 0'):
            analyze_hvac_duct_run([seg], airflow_cfm=0.0)


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "import kenforma.routing.hvac_ducts as hd; "
            "from kenforma.units import mm, meter; "
            "seg = hd.DuctSegment('s1', 10 * meter, 'rectangular', 400 * mm, height=200 * mm); "
            "r = hd.analyze_hvac_duct_run([seg], airflow_cfm=800.0); "
            "assert r.total_static_pressure_pa > 0 and r.fan_shaft_power_w > 0; "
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
