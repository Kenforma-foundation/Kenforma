"""Tests for kenforma.sheet_metal.strip_layout (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.sheet_metal.strip_layout import (
    ProgressiveStationSpec,
    analyze_progressive_die_tonnage,
    optimize_progressive_strip_layout,
)
from kenforma.units import degree, inch, mm


class TestProgressiveStripLayout:
    def test_orientation_sweep_utilization_and_pint_parity(self) -> None:
        # 60 x 20 mm rectangular blank: 90 deg puts long side across strip (saves carrier web)
        rect = [(0.0, 0.0), (60.0, 0.0), (60.0, 20.0), (0.0, 20.0)]
        res = optimize_progressive_strip_layout(
            rect,
            thickness=2.0 * mm,
            bridge_width=2.5 * mm,
            carrier_web_width=4.0 * mm,
            angle_step_deg=5.0,
        )
        assert res.blank_area_mm2 == pytest.approx(1200.0, rel=1e-9)
        assert res.optimal_angle_deg == pytest.approx(90.0, abs=1e-6)
        assert res.feed_pitch_mm == pytest.approx(22.5, rel=1e-6)
        assert res.strip_width_mm == pytest.approx(68.0, rel=1e-6)
        assert res.utilization_pct == pytest.approx(100.0 * 1200.0 / (22.5 * 68.0), rel=1e-6)
        assert res.utilization_pct + res.scrap_pct == pytest.approx(100.0, rel=1e-9)
        assert res.coil_mass_per_1000_kg > 0.0

        # Inch/mm Pint parity
        r_in = optimize_progressive_strip_layout(rect, 0.08 * inch, bridge_width=0.1 * inch, carrier_web_width=0.15 * inch)
        r_mm = optimize_progressive_strip_layout(rect, 2.032 * mm, bridge_width=2.54 * mm, carrier_web_width=3.81 * mm)
        assert r_in.utilization_pct == pytest.approx(r_mm.utilization_pct, rel=1e-9)

        payload = res.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_strip_layout_refusals(self) -> None:
        rect = [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
        with pytest.raises(TypeError, match='Pint length Quantity'):
            optimize_progressive_strip_layout(rect, 2.0)
        with pytest.raises(TypeError, match='length dimensionality'):
            optimize_progressive_strip_layout(rect, 2.0 * degree)
        with pytest.raises(ValueError, match='N >= 3'):
            optimize_progressive_strip_layout([(0.0, 0.0), (10.0, 0.0)], 2.0 * mm)


class TestProgressiveDieTonnageAndCoP:
    def test_multi_station_tonnage_cop_and_eccentricity_warning(self) -> None:
        # Balanced symmetric stations -> CoP at (100, 0), eccentricity == 0
        balanced = analyze_progressive_die_tonnage(
            [
                ProgressiveStationSpec(1, 'Pierce', 'pierce', 0.0, 0.0, cut_perimeter=100.0 * mm),
                ProgressiveStationSpec(2, 'Form', 'form', 100.0, 0.0, force_kn=40.0),
                ProgressiveStationSpec(3, 'Blank', 'blank', 200.0, 0.0, cut_perimeter=100.0 * mm),
            ],
            thickness=2.0 * mm,
            shear_strength_mpa=330.0,
            press_capacity_tonnes=50.0,
        )
        # Pierce & Blank each: 100 * 2 * 330 / 1000 = 66 kN; Form = 40 kN -> work = 172 kN, strip = 17.2 kN -> 189.2 kN
        assert balanced.cutting_and_forming_force_kn == pytest.approx(172.0, rel=1e-9)
        assert balanced.total_press_force_kn == pytest.approx(189.2, rel=1e-9)
        assert balanced.press_capacity_ok is True
        assert balanced.cop_x_mm == pytest.approx(100.0, abs=1e-6)
        assert balanced.cop_y_mm == pytest.approx(0.0, abs=1e-6)
        assert balanced.cop_eccentricity_mm == pytest.approx(0.0, abs=1e-6)
        assert balanced.cop_balanced is True
        assert balanced.warnings == ()

        # Heavily skewed final blanking station + undersized press -> both warnings
        skewed = analyze_progressive_die_tonnage(
            [
                ProgressiveStationSpec(1, 'Pilot', 'pierce', 0.0, 0.0, force_kn=10.0),
                ProgressiveStationSpec(2, 'HeavyBlank', 'blank', 200.0, 0.0, force_kn=300.0),
            ],
            press_capacity_tonnes=20.0,
            max_cop_eccentricity_mm=20.0,
        )
        assert skewed.press_capacity_ok is False
        assert skewed.cop_balanced is False
        assert len(skewed.warnings) == 2

        payload = balanced.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.sheet_metal.strip_layout import "
            "optimize_progressive_strip_layout, analyze_progressive_die_tonnage; "
            "from kenforma.units import mm; "
            "r = optimize_progressive_strip_layout([(0,0),(40,0),(40,20),(0,20)], 1.5*mm); "
            "assert r.utilization_pct > 50.0; "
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
