"""Tests for kenforma.routing.hv_creepage_crosstalk (zero OCC/PyQt6/OpenGL)."""

from __future__ import annotations

import json
import subprocess
import sys

import pytest

from kenforma.routing.hv_creepage_crosstalk import (
    analyze_harness_crosstalk,
    analyze_iec60664_insulation,
)
from kenforma.units import degree, inch, mm


class TestIEC60664Insulation:
    def test_altitude_derating_pollution_degree_and_compliance(self) -> None:
        # 800 V RMS EV bus, 6 kV impulse, PD2, Material Group II at 2000 m vs 4000 m
        sea = analyze_iec60664_insulation(
            800.0, 6.0, pollution_degree=2, material_group='II', altitude_m=2000.0,
        )
        high = analyze_iec60664_insulation(
            800.0, 6.0, pollution_degree=2, material_group='II', altitude_m=4000.0,
        )
        reinf = analyze_iec60664_insulation(
            800.0, 6.0, pollution_degree=2, material_group='II', altitude_m=2000.0,
            insulation_type='reinforced',
        )
        pd3 = analyze_iec60664_insulation(
            800.0, 6.0, pollution_degree=3, material_group='IIIa', altitude_m=2000.0,
        )
        assert sea.altitude_factor == pytest.approx(1.0, rel=1e-9)
        assert high.altitude_factor == pytest.approx(1.29, rel=1e-9)
        assert high.min_clearance_mm == pytest.approx(sea.min_clearance_mm * 1.29, rel=1e-9)
        assert reinf.min_clearance_mm == pytest.approx(2.0 * sea.min_clearance_mm, rel=1e-9)
        assert pd3.min_creepage_mm > sea.min_creepage_mm
        assert sea.min_creepage_mm >= sea.min_clearance_mm

        # Actual geometry compliance pass vs fail
        fail = analyze_iec60664_insulation(
            800.0, 6.0, actual_clearance=3.0 * mm, actual_creepage=4.0 * mm,
        )
        assert fail.compliant is False
        assert fail.clearance_ok is False and fail.creepage_ok is False
        assert len(fail.warnings) == 2

        ok = analyze_iec60664_insulation(
            800.0, 6.0, actual_clearance=8.0 * mm, actual_creepage=12.0 * mm,
        )
        assert ok.compliant is True
        assert ok.warnings == ()

        payload = ok.to_dict()
        assert json.loads(json.dumps(payload)) == payload

    def test_iec60664_refusals(self) -> None:
        with pytest.raises(ValueError, match='altitude_m'):
            analyze_iec60664_insulation(400.0, 4.0, altitude_m=6000.0)
        with pytest.raises(ValueError, match='pollution_degree'):
            analyze_iec60664_insulation(400.0, 4.0, pollution_degree=4)
        with pytest.raises(ValueError, match='material_group'):
            analyze_iec60664_insulation(400.0, 4.0, material_group='IV')
        with pytest.raises(TypeError, match='Pint length Quantity'):
            analyze_iec60664_insulation(400.0, 4.0, actual_clearance=5.0)


class TestHarnessCrosstalk:
    def test_spacing_height_shielding_and_pint_parity(self) -> None:
        tight = analyze_harness_crosstalk(
            wire_diameter=1.0 * mm,
            wire_spacing=2.0 * mm,
            height_above_ground=10.0 * mm,
            coupled_length=500.0 * mm,
            aggressor_voltage_v=24.0,
            rise_time_ns=50.0,
        )
        wide = analyze_harness_crosstalk(
            wire_diameter=1.0 * mm,
            wire_spacing=10.0 * mm,
            height_above_ground=10.0 * mm,
            coupled_length=500.0 * mm,
            aggressor_voltage_v=24.0,
            rise_time_ns=50.0,
        )
        low_gnd = analyze_harness_crosstalk(
            wire_diameter=1.0 * mm,
            wire_spacing=2.0 * mm,
            height_above_ground=2.0 * mm,
            coupled_length=500.0 * mm,
            aggressor_voltage_v=24.0,
            rise_time_ns=50.0,
        )
        shielded = analyze_harness_crosstalk(
            wire_diameter=1.0 * mm,
            wire_spacing=2.0 * mm,
            height_above_ground=10.0 * mm,
            coupled_length=500.0 * mm,
            aggressor_voltage_v=24.0,
            rise_time_ns=50.0,
            shield_attenuation_db=20.0,
        )
        # Wider spacing & closer ground plane reduce crosstalk; 20 dB shield cuts noise 10x
        assert wide.next_peak_v < tight.next_peak_v
        assert low_gnd.next_peak_v < tight.next_peak_v
        assert shielded.next_peak_v == pytest.approx(tight.next_peak_v / 10.0, rel=1e-9)
        assert tight.next_coupling_db < 0.0

        # Inch/mm Pint parity
        c_in = analyze_harness_crosstalk(0.04 * inch, 0.2 * inch, 0.5 * inch, 20.0 * inch, 12.0, 20.0)
        c_mm = analyze_harness_crosstalk(1.016 * mm, 5.08 * mm, 12.7 * mm, 508.0 * mm, 12.0, 20.0)
        assert c_in.next_peak_v == pytest.approx(c_mm.next_peak_v, rel=1e-9)

        with pytest.raises(ValueError, match='must exceed wire_diameter'):
            analyze_harness_crosstalk(2.0 * mm, 1.5 * mm, 10.0 * mm, 100.0 * mm, 12.0, 20.0)
        with pytest.raises(TypeError, match='length dimensionality'):
            analyze_harness_crosstalk(1.0 * degree, 5.0 * mm, 10.0 * mm, 100.0 * mm, 12.0, 20.0)

        payload = tight.to_dict()
        assert json.loads(json.dumps(payload)) == payload


class TestZeroHeavyImports:
    def test_fresh_subprocess_zero_occ_pyqt_opengl(self) -> None:
        code = (
            "import sys; "
            "from kenforma.routing.hv_creepage_crosstalk import "
            "analyze_iec60664_insulation, analyze_harness_crosstalk; "
            "assert analyze_iec60664_insulation(400.0, 4.0).min_clearance_mm > 0; "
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
